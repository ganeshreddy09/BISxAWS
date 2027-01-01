# Upload security and workload limits

Bulk verification and document comparison reserve a slot before reading the
body. Each application instance has separate dedicated executors. The defaults
are `BULK_MAX_CONCURRENT=2`, `DOCUMENT_MAX_CONCURRENT=2` and
`COMPLIANCE_MAX_CONCURRENT=2` for compliance queries. Admission is
nonblocking and returns 503 `WORKLOAD_BUSY` when full. A slot remains occupied
until submitted work finishes, even if the client cancels. Requests that fail
before submission release their slot immediately. Slow uploads can occupy slots,
so ingress timeouts and rate limits remain important. Multipart parsing has a
cooperative `REQUEST_BODY_READ_TIMEOUT_SECONDS` deadline of 15 seconds by default.
It returns 408 `UPLOAD_TIMEOUT` and closes temporary files on expiry. This
deadline starts at application parsing and cannot limit buffering before ASGI,
interrupt synchronous parser work, or guarantee a hard wall-clock deadline.
JSON body parsing uses the same deadline and returns 408 `REQUEST_READ_TIMEOUT`.
Configure ingress limits separately. Concurrency is per application instance,
not a global limit across Lambda environments.

`MAX_BULK_LOOKUPS` defaults to 100 distinct query-eligible identifier and type
combinations. Requests exceeding it fail before repository queries. Equivalent
normalized identifiers with matching or absent type hints share an evaluation.
The DynamoDB bulk path reads the certification partition once per request,
under aggregate `MAX_BULK_QUERY_PAGES=25` and `MAX_BULK_QUERY_ITEMS=10000`
limits. Pages and evaluated items count even when they do not match the input.
Exhaustion returns 422 `BULK_QUERY_LIMIT_EXCEEDED` without partial results.
The existing repository bounds also apply. SDK retries and consumed read capacity
are not separately metered by these logical request budgets. A normalized
identifier and type lookup index could reduce reads. A future migration would
need a key design, backfill, validation and handling of index consistency and
pagination. No index is provisioned by this change.

`MAX_BULK_RESULT_ROWS=1000`, `MAX_BULK_CERTIFICATION_IDS=10000`,
`MAX_BULK_MANUFACTURER_IDS=10000` and `MAX_BULK_RESPONSE_BYTES=4194304`
bound complete results. Repeated rows count again toward emitted ID limits.
Both JSON and CSV count actual UTF-8 response bytes, including format overhead.
Exceeding a budget returns 413 `BULK_RESPONSE_LIMIT_EXCEEDED` without truncation.
Verification and response rendering share the workload slot. Unknown nonempty
type hints return 400 `INVALID_TYPE_HINT`; empty hints use format detection.

CSV uses comma delimiters, double-quoted fields, doubled quotes for escaping,
and LF, CRLF or CR record endings. Newlines inside quoted fields are accepted.
Quotes in unquoted fields and characters after a closing quote are rejected.
Exports use CRLF record endings. Embedded CR and CRLF are normalized to LF
within cells, and formula-like lines receive an apostrophe prefix, including
when preceded by whitespace. The encoded response budget includes these changes.

Multipart uploads require the parser's end-of-message callback. Incomplete
messages are rejected and all spooled files are closed on success, failure,
timeout or cancellation. The closing delimiter must be at the end of the body,
optionally followed by CRLF. Multipart epilogues are rejected. The application
read deadline remains cooperative.

## DynamoDB client limits

The DynamoDB client defaults to a 3-second connection timeout, a 10-second
read timeout and 3 total attempts in standard retry mode. Configure
`DYNAMODB_CONNECT_TIMEOUT_SECONDS`, `DYNAMODB_READ_TIMEOUT_SECONDS` and
`DYNAMODB_TOTAL_MAX_ATTEMPTS` as needed. Attempts include the initial request.
Logical page and item budgets remain in force. Retries, item sizes, consistency
and traffic affect actual capacity and cost. These limits do not establish a
hard monetary ceiling. Measure consumed capacity and retry counts in the target
environment before public exposure.

## PDF isolation

Public and production PDF processing is disabled. Local testing can explicitly
set `ALLOW_UNISOLATED_PDF_LOCAL=true` with `APP_ENV=local` or `test` outside
Lambda. Startup rejects this option in other environments. The existing PDF
deadline is cooperative and cannot interrupt decompression or extraction.
Dedicated threads do not enforce memory limits or terminate stuck work.

The lowest-cost candidate for a future Linux deployment is a separate process
per PDF inside the worker environment. The parent would send bounded input,
apply a wall-clock deadline, terminate and reap the child on expiry, and bound
output while reading it. The child would set OS resource limits before parsing,
including address-space and CPU limits where supported. Address-space limits
require platform testing and do not provide an independent container memory
boundary. Windows needs a different implementation such as Job Objects.
Process isolation also shares the hosting environment's overall memory budget.
Validate limits, termination and cleanup on the target runtime before enabling it.

The parent should start a fixed executable without a shell, pass data through
bounded IPC, drain output with a byte cap and enforce a monotonic deadline.
On expiry it should kill the process group and reap the child. The child should
set and verify supported OS limits before opening the PDF, run without cloud
credentials or network access, and return only bounded text. Fail closed if
limits cannot be applied. Test memory exhaustion, stuck parsing, cancellation,
child cleanup and concurrent jobs on the target operating system.

For stronger isolation, use a separate worker function with a configured memory
and timeout limit, private quarantine storage, restricted permissions, bounded
job concurrency and authenticated result retrieval. This adds invocation,
storage and operational overhead. Neither design has been deployed or validated.
Keep public PDF uploads disabled until an enforceable boundary is verified.
