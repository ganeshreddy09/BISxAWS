"""Bounded, fail-closed AI invocation and usage accounting.

Each embedding and generation is a separately charged invocation attempt.
The store contract is synchronous and atomic. Its I/O runs inside the same
bounded worker as the provider, never on the ASGI event loop.
"""

from __future__ import annotations

import asyncio
from abc import ABC, abstractmethod
from concurrent.futures import ThreadPoolExecutor, wait
from contextvars import ContextVar
from dataclasses import dataclass, field
import math
import heapq
import os
from threading import BoundedSemaphore, Event, Lock
import time
from typing import Protocol

from app.core.auth import Principal
from app.core.errors import APIError
from app.core.quotas import QuotaIdentity
from app.ai.invocation import _issue_permit


@dataclass(frozen=True)
class TokenUsage:
    input_tokens: int | None = None
    output_tokens: int | None = None


@dataclass(frozen=True)
class UsageTicket:
    key: tuple


class AIUsageStore(Protocol):
    # reserve must atomically count attempts across instances when shared=True.
    # record must persist observed usage, including unknown provider usage.
    shared: bool

    def reserve(self, identity: QuotaIdentity, operation: str, estimated_input: int,
                max_output: int, limit: int, window: int) -> UsageTicket | None: ...

    def record(self, ticket: UsageTicket, usage: TokenUsage) -> None: ...


class SharedAIUsageStore(ABC):
    """Contract for reviewed adapters with durable, atomic cross-instance reservations.

    Implementations must use an authoritative clock, bound I/O and retention,
    fail closed on ambiguous writes, and durably record usage. Approval requires
    independent cross-instance tests and an exact type entry below.
    """

    shared = True

    @abstractmethod
    def reserve(self, identity: QuotaIdentity, operation: str, estimated_input: int,
                max_output: int, limit: int, window: int) -> UsageTicket | None: ...

    @abstractmethod
    def record(self, ticket: UsageTicket, usage: TokenUsage) -> None: ...


# Intentionally empty. Add a concrete type only after reviewing its implementation
# and testing its atomicity and persistence across independent instances.
_APPROVED_SHARED_STORE_TYPES: frozenset[type[SharedAIUsageStore]] = frozenset()


class LocalAIUsageStore:
    """Bounded fixed-window attempt counters for local/test processes only."""

    shared = False

    def __init__(self, max_entries: int, clock=time.time):
        if type(max_entries) is not int or not 1 <= max_entries <= 100000:
            raise ValueError("Local AI accounting requires a capacity between 1 and 100000.")
        self._max_entries = max_entries
        self._clock = clock
        self._lock = Lock()
        self._counts = {}
        self._expiry = []
        self._last_time = float("-inf")

    def reserve(self, identity, operation, estimated_input, max_output, limit, window):
        with self._lock:
            now = self._clock()
            if not math.isfinite(now):
                raise ValueError("Invalid clock.")
            now = self._last_time = max(now, self._last_time)
            while self._expiry and self._expiry[0][0] <= now:
                _, expired = heapq.heappop(self._expiry)
                del self._counts[expired]
            end = (math.floor(now / window) + 1) * window
            key = (identity.issuer, identity.subject, window, end)
            count = self._counts.get(key, 0)
            if count >= limit:
                return None
            if key not in self._counts and len(self._counts) >= self._max_entries:
                raise RuntimeError("AI usage store is at capacity.")
            if key not in self._counts:
                heapq.heappush(self._expiry, (end, key))
            self._counts[key] = count + 1
            return UsageTicket(key)

    def record(self, ticket, usage):
        # Local counters account for attempts only. No durable usage ledger.
        pass


def validate_ai_usage_store(settings, supplied):
    local = settings.app_env in {"local", "test"} and "AWS_LAMBDA_FUNCTION_NAME" not in os.environ
    if supplied is None:
        return None
    declaration = getattr(supplied, "shared", None)
    if type(declaration) is not bool:
        raise ValueError("AI accounting shared declaration must be a boolean.")
    if local and isinstance(supplied, LocalAIUsageStore) and declaration is False:
        return supplied
    if (type(supplied) in _APPROVED_SHARED_STORE_TYPES and isinstance(supplied, SharedAIUsageStore)
            and not isinstance(supplied, LocalAIUsageStore) and declaration is True):
        return supplied
    raise ValueError("Nonlocal AI accounting requires an approved shared store; local stores require local mode.")


def build_ai_usage_store(settings, supplied=None):
    local = settings.app_env in {"local", "test"} and "AWS_LAMBDA_FUNCTION_NAME" not in os.environ
    if supplied is not None:
        return validate_ai_usage_store(settings, supplied)
    return LocalAIUsageStore(settings.ai_local_max_entries) if local else None


def estimate_tokens(text: str) -> int:
    """Conservative byte-based estimate, excluding model-specific framing."""
    return len(text.encode("utf-8"))


MAX_REPORTED_TOKENS = 10_000_000
_INDEX_IDENTITY = QuotaIdentity("internal:rag-index", "corpus")


@dataclass
class _Session:
    owner: object
    identity: QuotaIdentity
    deadline: float
    stopped: Event = field(default_factory=Event)

    def check(self):
        if self.stopped.is_set() or time.monotonic() >= self.deadline:
            raise APIError(503, "AI_DEADLINE_EXCEEDED", "The AI operation exceeded its deadline.")


_session: ContextVar[_Session | None] = ContextVar("ai_session", default=None)


class ProtectedAI:
    def __init__(self, provider, settings, store):
        from app.ai.provider import BedrockProvider, MockProvider

        store = validate_ai_usage_store(settings, store)
        local = settings.app_env in {"local", "test"} and "AWS_LAMBDA_FUNCTION_NAME" not in os.environ
        if not local and (type(provider) not in {BedrockProvider, MockProvider}
                          or provider.settings is not settings):
            raise ValueError("Nonlocal AI requires a configured application provider.")
        self._provider = provider
        self.settings = settings
        self._store = store
        self.name = provider.name
        self.uses_bedrock = provider.uses_bedrock
        self._slots = BoundedSemaphore(settings.ai_max_concurrent)
        self._index_slot = BoundedSemaphore(1)
        self._admission_lock = Lock()
        self._executor = ThreadPoolExecutor(max_workers=settings.ai_max_concurrent, thread_name_prefix="ai")

    def set_enabled(self, enabled: bool):
        """Serialize runtime switch changes with final provider admission."""
        if type(enabled) is not bool:
            raise ValueError("AI enabled must be a boolean.")
        with self._admission_lock:
            self.settings.ai_enabled = enabled

    def _check_enabled(self):
        from app.ai.provider import BedrockProvider

        test_client = type(self._provider) is BedrockProvider and self._provider.test_client_allowed()
        if not self.settings.ai_enabled or (self.uses_bedrock and (
                not test_client and (not self.settings.allow_live_ai or self.settings.app_env in {"local", "test"}
                or "AWS_LAMBDA_FUNCTION_NAME" not in os.environ or "PYTEST_CURRENT_TEST" in os.environ))):
            raise APIError(503, "AI_DISABLED", "AI processing is disabled.")

    def _admit_provider(self, session):
        # Crossing this lock is the invocation boundary. A disable operation
        # prevents subsequent admissions; already admitted calls may complete.
        with self._admission_lock:
            session.check()
            self._check_enabled()

    async def run(self, work, principal: Principal | None, function, *args):
        if principal is None:
            # Only the explicit local authentication opt-in may produce None.
            self.settings.validate_auth_configuration()
            if self.settings.auth_enabled:
                raise APIError(401, "UNAUTHENTICATED", "A valid authenticated access token is required.")
            identity = QuotaIdentity("local-development", "anonymous-local")
        else:
            subject = principal.subject
            if (not subject or len(subject) > 256 or any(not c.isascii() or not (c.isalnum() or c in "-_")
                                                        for c in subject)):
                raise APIError(401, "UNAUTHENTICATED", "A valid authenticated access token is required.")
            identity = QuotaIdentity(self.settings.jwt_issuer, subject)
        session = _Session(self, identity, time.monotonic() + self.settings.ai_timeout_seconds)

        def execute():
            token = _session.set(session)
            try:
                return function(*args)
            finally:
                _session.reset(token)

        try:
            try:
                async with asyncio.timeout(self.settings.ai_timeout_seconds):
                    result = await work.run(execute)
            except TimeoutError:
                raise APIError(503, "AI_DEADLINE_EXCEEDED", "The AI operation exceeded its deadline.") from None
            session.check()
            return result
        finally:
            # Workload threads can outlive the HTTP caller after cancellation.
            session.stopped.set()

    def embed(self, text: str):
        return self._invoke("embed", (text,), text, 0)

    def embed_index(self, text: str):
        return self._invoke("embed", (text,), text, 0, indexing=True)

    def generate(self, system: str, user: str):
        if not system:
            from app.ai.provider import SYSTEM_PROMPT
            system = SYSTEM_PROMPT
        return self._invoke("generate", (system, user), system + user, self.settings.ai_max_output_tokens)

    def _invoke(self, operation, args, text, max_output, indexing=False):
        session = _session.get()
        if session is None or session.owner is not self:
            raise APIError(503, "AI_CONTEXT_REQUIRED", "An authorized AI context is required.")
        session.check()
        self._check_enabled()
        try:
            store = validate_ai_usage_store(self.settings, self._store)
        except ValueError:
            raise APIError(503, "AI_ACCOUNTING_UNAVAILABLE", "AI usage accounting is unavailable.") from None
        if store is None:
            raise APIError(503, "AI_ACCOUNTING_UNAVAILABLE", "AI usage accounting is unavailable.")
        # Titan accepts at most 8,000 characters in this adapter.
        if len(text) > self.settings.ai_max_input_tokens or (operation == "embed" and len(text) > 8000):
            raise APIError(422, "AI_INPUT_LIMIT_EXCEEDED", "AI input exceeds the configured limit.")
        try:
            estimated = estimate_tokens(text)
        except UnicodeError:
            raise APIError(422, "AI_INPUT_INVALID", "AI input must be valid UTF-8.") from None
        if estimated > self.settings.ai_max_input_tokens:
            raise APIError(422, "AI_INPUT_LIMIT_EXCEEDED", "AI input exceeds the configured limit.")
        if indexing and not self._index_slot.acquire(blocking=False):
            raise APIError(503, "AI_INDEX_BUSY", "AI indexing is at capacity. Retry later.")
        if not self._slots.acquire(blocking=False):
            if indexing:
                self._index_slot.release()
            raise APIError(503, "AI_BUSY", "AI processing is at capacity. Retry later.")

        def execute():
            session.check()
            from app.ai.provider import BedrockProvider, MockProvider
            method = getattr(self._provider, operation + "_with_usage", None)
            local_mock = (isinstance(self._provider, MockProvider) and not self.uses_bedrock
                          and self.settings.app_env in {"local", "test"}
                          and "AWS_LAMBDA_FUNCTION_NAME" not in os.environ)
            if not method and not local_mock:
                raise APIError(503, "AI_PROVIDER_ERROR", "The AI provider does not support usage accounting.")
            try:
                identity = _INDEX_IDENTITY if indexing else session.identity
                limit = self.settings.ai_index_invocations if indexing else self.settings.ai_user_invocations
                window = self.settings.ai_index_window_seconds if indexing else self.settings.ai_budget_window_seconds
                ticket = store.reserve(identity, "index_embed" if indexing else operation,
                                            estimated, max_output, limit, window)
            except Exception:
                raise APIError(503, "AI_ACCOUNTING_UNAVAILABLE", "AI usage accounting is unavailable.") from None
            if ticket is None:
                if indexing:
                    raise APIError(429, "AI_INDEX_BUDGET_EXCEEDED", "The AI indexing budget is exhausted.")
                raise APIError(429, "AI_BUDGET_EXCEEDED", "The AI invocation budget is exhausted.")
            if not isinstance(ticket, UsageTicket):
                raise APIError(503, "AI_ACCOUNTING_UNAVAILABLE", "AI usage accounting is unavailable.")
            self._admit_provider(session)
            try:
                permit = _issue_permit(self.settings, operation, args, max_output)
                native = type(self._provider) in {BedrockProvider, MockProvider} and self._provider.settings is self.settings
                if native and method:
                    value, usage = (method(*args, max_output, _permit=permit) if operation == "generate"
                                    else method(*args, _permit=permit))
                elif native:
                    value, usage = getattr(self._provider, operation)(*args, _permit=permit), TokenUsage()
                elif method:
                    value, usage = method(*args, max_output) if operation == "generate" else method(*args)
                else:
                    value, usage = getattr(self._provider, operation)(*args), TokenUsage()
            except Exception:
                # Attempts remain charged even when the provider fails.
                self._record(store, ticket, TokenUsage())
                raise APIError(503, "AI_PROVIDER_ERROR", "The AI provider could not complete the request.") from None
            require_usage = bool(method) or not local_mock
            if not isinstance(usage, TokenUsage) or any(
                    value is not None and (type(value) is not int or not 0 <= value <= MAX_REPORTED_TOKENS)
                    for value in (usage.input_tokens, usage.output_tokens)) or (
                    require_usage and (usage.input_tokens is None or
                                       (operation == "generate" and usage.output_tokens is None))) or (
                    isinstance(usage, TokenUsage) and ((text and usage.input_tokens == 0) or
                    (operation == "generate" and isinstance(value, str) and value and usage.output_tokens == 0))):
                self._record(store, ticket, TokenUsage())
                raise APIError(503, "AI_PROVIDER_ERROR", "The AI provider returned invalid usage data.")
            self._record(store, ticket, usage)
            if usage.input_tokens is not None and usage.input_tokens > self.settings.ai_max_input_tokens:
                raise APIError(422, "AI_INPUT_LIMIT_EXCEEDED", "AI input exceeds the configured limit.")
            if operation == "generate":
                byte_limit = min(self.settings.ai_max_output_bytes, max_output * 16)
                try:
                    size = len(value.encode("utf-8")) if isinstance(value, str) and len(value) <= byte_limit else None
                except UnicodeError:
                    size = None
                if (size is None or size > byte_limit or
                        (usage.output_tokens is not None and usage.output_tokens > max_output) or
                        (usage.output_tokens is None and isinstance(value, str) and (size + 2) // 3 > max_output)):
                    raise APIError(503, "AI_OUTPUT_LIMIT_EXCEEDED", "AI output exceeds the configured limit.")
            return value

        try:
            future = self._executor.submit(execute)
        except BaseException:
            self._slots.release()
            if indexing:
                self._index_slot.release()
            raise

        def finished(done):
            try:
                done.exception()
            finally:
                self._slots.release()
                if indexing:
                    self._index_slot.release()

        future.add_done_callback(finished)
        # No cancellation or timeout can release the slot before the worker exits.
        while True:
            session.check()
            done, _ = wait((future,), timeout=min(0.02, max(0, session.deadline - time.monotonic())))
            if done:
                session.check()
                return future.result()

    def _record(self, store, ticket, usage):
        try:
            store.record(ticket, usage)
        except Exception:
            raise APIError(503, "AI_ACCOUNTING_UNAVAILABLE", "AI usage accounting is unavailable.") from None
