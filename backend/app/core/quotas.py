"""Atomic request quotas with a bounded local store and a shared-store contract."""

from __future__ import annotations

import asyncio
import heapq
import math
import os
import time
from dataclasses import dataclass
from threading import BoundedSemaphore, Lock
from typing import Callable, Protocol

from fastapi import Request

from app.core.auth import require_analyst, require_reader
from app.core.errors import APIError


@dataclass(frozen=True)
class QuotaIdentity:
    issuer: str
    subject: str


@dataclass(frozen=True)
class QuotaRule:
    name: str
    limit: int
    window_seconds: int


@dataclass(frozen=True)
class QuotaDecision:
    allowed: bool
    retry_after_seconds: int = 0


class QuotaStore(Protocol):
    # Shared implementations must atomically check and increment ALL rules, using
    # an authoritative clock and durable counters shared by every instance.
    shared: bool

    async def consume(self, identity: QuotaIdentity, rules: tuple[QuotaRule, ...]) -> QuotaDecision: ...


class QuotaStoreError(Exception):
    """Quota storage could not safely decide whether to admit the request."""


class QuotaStoreBusy(QuotaStoreError):
    """All local quota-store operation slots are occupied."""


class QuotaOperations:
    """Bound store tasks and decide deadlines independently of cancellation."""

    def __init__(self, capacity: int):
        self._slots = BoundedSemaphore(capacity)
        self._lock = Lock()
        self._pending: set[asyncio.Task] = set()

    async def consume(self, store: QuotaStore, identity: QuotaIdentity,
                      rules: tuple[QuotaRule, ...], timeout: float) -> QuotaDecision:
        if not self._slots.acquire(blocking=False):
            raise QuotaStoreBusy("Quota store is at capacity.")
        loop = asyncio.get_running_loop()
        deadline = loop.time() + timeout

        async def invoke():
            return await store.consume(identity, rules)

        try:
            task = loop.create_task(invoke())
        except BaseException:
            self._slots.release()
            raise
        with self._lock:
            self._pending.add(task)

        def finished(done):
            try:
                if not done.cancelled():
                    done.exception()  # Retrieve late failures without exposing store details.
            finally:
                with self._lock:
                    self._pending.discard(done)
                self._slots.release()

        task.add_done_callback(finished)
        try:
            # wait() does not wait for cancellation acknowledgement. Even if a
            # store suppresses cancellation, its result cannot admit this request.
            done, _ = await asyncio.wait({task}, timeout=max(0, deadline - loop.time()))
            if task not in done or loop.time() >= deadline:
                task.cancel()
                raise QuotaStoreError("Quota store deadline exceeded.")
            if task.cancelled():
                raise QuotaStoreError("Quota store operation was cancelled.")
            return task.result()
        except asyncio.CancelledError:
            task.cancel()
            raise


class LocalQuotaStore:
    """Fixed-window counters for one process. Never use for distributed enforcement."""

    shared = False

    def __init__(self, max_entries: int, clock: Callable[[], float] = time.time):
        if max_entries < 2:
            raise ValueError("Quota store requires at least two entries.")
        self._max_entries = max_entries
        self._clock = clock
        self._lock = Lock()
        self._counts: dict[tuple, int] = {}
        self._expiry: list[tuple[float, tuple]] = []
        self._last_time = float("-inf")

    async def consume(self, identity: QuotaIdentity, rules: tuple[QuotaRule, ...]) -> QuotaDecision:
        with self._lock:
            now = self._clock()
            if not math.isfinite(now):
                raise QuotaStoreError("Invalid quota clock.")
            now = max(now, self._last_time)
            self._last_time = now
            while self._expiry and self._expiry[0][0] <= now:
                _, key = heapq.heappop(self._expiry)
                del self._counts[key]
            buckets = []
            for rule in rules:
                start = math.floor(now / rule.window_seconds) * rule.window_seconds
                key = (identity.issuer, identity.subject, rule.name, rule.window_seconds, start)
                buckets.append((key, start + rule.window_seconds, rule.limit))
            exhausted = [end for key, end, limit in buckets if self._counts.get(key, 0) >= limit]
            if exhausted:
                return QuotaDecision(False, max(1, math.ceil(max(exhausted) - now)))
            if len(self._counts) + sum(key not in self._counts for key, _, _ in buckets) > self._max_entries:
                raise QuotaStoreError("Local quota store is at capacity.")
            for key, end, _ in buckets:
                if key not in self._counts:
                    self._counts[key] = 0
                    heapq.heappush(self._expiry, (end, key))
                self._counts[key] += 1
            return QuotaDecision(True)


def build_quota_store(settings, supplied: QuotaStore | None = None) -> QuotaStore | None:
    local = settings.app_env in {"local", "test"} and "AWS_LAMBDA_FUNCTION_NAME" not in os.environ
    if supplied is not None:
        if not local and not supplied.shared:
            raise ValueError("Nonlocal environments require a shared quota store.")
        return supplied
    return LocalQuotaStore(settings.quota_local_max_entries) if local else None


async def _authorize_and_limit(request: Request, *, analyst: bool, workload: str | None):
    principal = require_analyst(request) if analyst else require_reader(request)
    settings = request.app.state.settings
    if principal is None:
        # The auth module permits this only for explicit local development.
        identity = QuotaIdentity("local-development", "anonymous-local")
    else:
        subject = principal.subject
        if len(subject) > 256 or any(not c.isascii() or not (c.isalnum() or c in "-_") for c in subject):
            raise APIError(401, "UNAUTHENTICATED", "A valid authenticated access token is required.")
        identity = QuotaIdentity(settings.jwt_issuer, subject)
    window = settings.quota_window_seconds
    rules = [QuotaRule("general", settings.quota_general_requests, window)]
    if workload:
        limit = {"bulk": settings.quota_bulk_requests, "compliance": settings.quota_compliance_requests,
                 "documents": settings.quota_document_requests}[workload]
        rules.append(QuotaRule(workload, limit, window))
    store = request.app.state.quota_store
    try:
        if store is None:
            raise QuotaStoreError("Shared quota store is not configured.")
        decision = await request.app.state.quota_operations.consume(
            store, identity, tuple(rules), settings.quota_store_timeout_seconds)
        if (not isinstance(decision, QuotaDecision) or type(decision.allowed) is not bool
                or type(decision.retry_after_seconds) is not int
                or (not decision.allowed and not 1 <= decision.retry_after_seconds <= window)):
            raise QuotaStoreError("Invalid quota decision.")
    except QuotaStoreBusy:
        raise APIError(503, "QUOTA_STORE_BUSY", "Request quota enforcement is at capacity.") from None
    except Exception:
        raise APIError(503, "QUOTA_STORE_UNAVAILABLE", "Request quota enforcement is unavailable.") from None
    if not decision.allowed:
        raise APIError(429, "RATE_LIMIT_EXCEEDED", "Request quota exceeded. Retry later.",
                       [{"retry_after_seconds": decision.retry_after_seconds}],
                       headers={"Retry-After": str(decision.retry_after_seconds)})
    return principal


async def require_reader_quota(request: Request):
    return await _authorize_and_limit(request, analyst=False, workload=None)


async def require_bulk_quota(request: Request):
    return await _authorize_and_limit(request, analyst=True, workload="bulk")


async def require_compliance_quota(request: Request):
    return await _authorize_and_limit(request, analyst=True, workload="compliance")


async def require_document_quota(request: Request):
    return await _authorize_and_limit(request, analyst=True, workload="documents")
