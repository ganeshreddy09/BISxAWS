# API abuse protection

Protected routes authorize the caller before checking quotas, and check quotas
before reading request bodies or reserving expensive workload slots. `GET /health`
and CORS preflight remain outside the per-user quota. Unknown routes do not use a
quota. Gateway and ingress throttling are still needed for anonymous traffic.

Identity comes from the trusted API Gateway authorizer subject and configured
issuer. Client identity headers are ignored. The existing Reader and Analyst
scope/group checks remain in force. An Analyst uses the same general quota for
their identity, plus a separate quota for each expensive operation. Comparison
uses the document quota, bulk verification uses the bulk quota, and compliance
queries use the compliance quota. Authorized attempts count even if the body is
invalid or the workload is busy. Rejected authorization does not consume quota.

## Configuration

| Environment variable | Default | Range |
| --- | --- | --- |
| `QUOTA_WINDOW_SECONDS` | 60 | 1–3600 |
| `QUOTA_GENERAL_REQUESTS` | 600 | 1–100000 |
| `QUOTA_BULK_REQUESTS` | 60 | 1–100000 |
| `QUOTA_COMPLIANCE_REQUESTS` | 120 | 1–100000 |
| `QUOTA_DOCUMENT_REQUESTS` | 60 | 1–100000 |
| `QUOTA_LOCAL_MAX_ENTRIES` | 10000 | 2–100000 |
| `QUOTA_STORE_TIMEOUT_SECONDS` | 2 | 0.05–10 |
| `QUOTA_STORE_MAX_IN_FLIGHT` | 32 | 1–256 |

The local implementation uses fixed, epoch-aligned windows. All applicable
budgets are checked and incremented together. Rejections return 429 with
`RATE_LIMIT_EXCEEDED`, a `Retry-After` header and a retry delay in the error
details. Fixed windows allow bursts around a window boundary. Store failures,
timeouts and local store exhaustion fail closed with 503 `QUOTA_STORE_UNAVAILABLE`.
An interrupted request may already have consumed quota. There is no refund.

Store decisions are accepted only before the monotonic request deadline. A
late result is discarded even if the store suppresses cancellation. Store tasks
retain a per-process slot until they actually finish. When all slots are held,
requests fail closed with 503 `QUOTA_STORE_BUSY` without queuing. A store that
never finishes can exhaust these slots until the process restarts. Cancellation
cannot forcibly stop work or undo a remote write. Store implementations must
use nonblocking I/O and their own finite operation timeouts. A blocking store
can delay the event loop, although a decision received after the deadline is
still rejected. These limits apply separately to each process.

## Store architecture

`app.core.quotas.QuotaStore` defines an asynchronous atomic consume operation.
`LocalQuotaStore` is bounded and thread-safe, and removes expired counters. It is
selected automatically only in local/test mode outside Lambda. Separate processes
have independent counters. Local unauthenticated development uses one shared
synthetic identity for all callers and must remain bound to loopback.

Nonlocal environments require a shared implementation supplied to
`create_app(settings, quota_store=...)`. Without one, protected endpoints return
503. A nonlocal application rejects a store declaring itself nonshared. The
`shared` flag is a contract, not proof of distributed correctness. A production
adapter must use an atomic durable transaction across all applicable buckets,
an authoritative clock, bounded retention, and a bounded asynchronous I/O path.
It must fail closed on ambiguous writes or outages. No shared adapter or AWS
resources are provisioned here. Verify cross-instance behavior and invocation
permissions before enabling public traffic.
