# AI cost protection

The API guards corpus embeddings, query embeddings and generation for compliance
and document comparisons. Authorization runs before the guard. Each interactive
provider attempt consumes one per-user invocation. Index embeddings use a
separate fixed system identity and finite indexing budget. Failed or interrupted
attempts are not refunded. An incomplete index is never published. Rebuilds
can exhaust the indexing budget and must then wait for the next window. Each
process may rebuild its own index. Consider a separately authorized indexing
pipeline before enabling a large corpus.

## Configuration

| Environment variable | Default | Range or behavior |
| --- | --- | --- |
| `AI_ENABLED` | `true` | Kill switch for all provider calls, including embeddings |
| `ALLOW_LIVE_AI` | `false` | Explicit live opt-in, also requires nonlocal environment and Lambda runtime |
| `ALLOW_TEST_AI_CLIENT` | `false` | Fake client injection only in pytest, with `APP_ENV=test` outside Lambda |
| `AI_PROVIDER` | `mock` | `mock` or `bedrock` |
| `AI_USER_INVOCATIONS` | 100 | 1–10000 attempts per user per window |
| `AI_BUDGET_WINDOW_SECONDS` | 3600 | 1–86400, fixed epoch-aligned windows |
| `AI_MAX_INPUT_TOKENS` | 16000 | 1–100000 estimated tokens per invocation |
| `AI_MAX_OUTPUT_TOKENS` | 800 | 1–4096, passed to Converse as `maxTokens` |
| `AI_MAX_OUTPUT_BYTES` | 32768 | 1–1048576 UTF-8 bytes, also capped at 16 bytes per output token |
| `AI_INDEX_INVOCATIONS` | 1000 | 1–10000 embedding attempts per indexing window |
| `AI_INDEX_WINDOW_SECONDS` | 86400 | 1–86400, fixed epoch-aligned windows |
| `AI_MAX_CONCURRENT` | 2 | 1–16 active accounting/provider workers per process |
| `AI_TIMEOUT_SECONDS` | 30 | 0.05–120, deadline for the guarded request work |
| `AI_LOCAL_MAX_ENTRIES` | 10000 | 1–100000 local active user windows |

Input estimates count one token per UTF-8 byte. This conservative heuristic
does not include model-specific framing and is not an exact tokenizer. The embedding adapter
also rejects inputs longer than 8000 characters. Provider-reported input and
output usage is recorded when available; missing usage remains unknown. The
local store counts attempts only and does not maintain a durable usage ledger.
Usage-aware providers must report valid, bounded integer input usage and, for
generation, output usage. Over-limit reported input is rejected after the call
has incurred cost. Local mock methods without usage metadata use an estimated
output count of three UTF-8 bytes per token. The independent byte ceiling limits
returned text even if reported token counts are inaccurate. Byte and token
limits protect different resources. These controls do not establish a monetary ceiling.

The guard uses a dedicated, non-queuing worker pool. Capacity remains occupied
until the underlying operation finishes, even after a request times out or is
cancelled. Late results are discarded. A blocked worker can exhaust the pool
until it exits or the process restarts. Cancellation cannot stop a synchronous
provider call or undo an accounting write. The live adapter uses finite SDK
timeouts and one total attempt. Non-AI comparisons remain available when AI is
disabled. AI-enabled retrieval can require embeddings even when generation is
not requested.

Runtime switch changes must use `ProtectedAI.set_enabled(bool)` on the active
guard. The switch and final admission check share a lock. A call admitted under
that lock may continue after disablement. Calls not yet admitted are rejected.
Configuration changes in another process do not update this guard. Direct
mutation of settings is not a synchronized runtime control.

## Accounting contract

`AIUsageStore` reserves an attempt atomically before the provider is called and
records observed usage afterward. Failures deny the request. A failure to record
can occur after provider cost has already been incurred. A shared implementation
must provide durable atomic reservations across instances, an authoritative clock,
bounded I/O timeouts and bounded retention. Supply it through
`create_app(ai_usage_store=...)` together with the existing shared API quota
store. Nonlocal environments deny AI calls when no store is configured.
`SharedAIUsageStore` defines the adapter contract. Nonlocal stores must also
have an exact concrete type in the code-reviewed `_APPROVED_SHARED_STORE_TYPES`
allowlist. The list is empty. A boolean, subclass, or wrapper cannot register
itself through configuration. Adding a type requires code review and tests of
atomic reservations, authoritative time, persistence, bounded I/O and retention,
including independent processes and ambiguous write failures. Structural checks
alone cannot prove distribution. No distributed implementation is included.

Both interactive and index reservations use the validated store. Each guard
checks suitability at construction and before use. Index counters use a fixed
system identity. Local stores remain independent across guard construction.
The local store expires counters using a heap and keeps at most the configured
number of entries. Expiring many windows at once still takes time under the
store lock.

Application calls use `ProtectedAI`. The configured provider accepts a single-use
permit bound to the operation, arguments, settings and output limit. Direct raw
calls cannot invoke the configured provider. The permit is an internal programming
boundary. Code executing inside the Python process remains trusted. Unconfigured
mock providers are offline unit test doubles. Fake Bedrock clients require the
explicit test flag, test environment, pytest context and absence of Lambda.

Local/test counters and concurrency limits are process-local. Separate Lambda
environments do not share them. Live calls additionally require explicit opt-in,
nonlocal configuration and a Lambda runtime; tests cannot create a live client.
Verify shared accounting, IAM, provider usage and deployment-level limits before
considering any public deployment.
