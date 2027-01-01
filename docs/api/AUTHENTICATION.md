# Cognito and API authorization

## Trust boundary

The SAM template expects an existing Cognito user pool and public app client in
the deployment region. It does not create either. HTTP API validates JWT
signatures, issuer, audience and token lifetime. The FastAPI application reads
the authorizer claims from Mangum's `aws.event` ASGI scope. It also checks the
issuer, client, access-token type, expiry, subject and permissions. It never
accepts identity or scope headers as proof of authentication.

The application does not independently verify JWT signatures. The trust boundary
is the Lambda invocation path. The template uses SAM `HttpApi` events with an
explicit `ApiId`, for which SAM generates Lambda invocation permissions for API
Gateway with an API execution source ARN. The template has no separate broad
permission or function URL. Inspect the transformed template and deployed
policy before exposure to confirm the actual source ARN and principal.

The Lambda resource-based permission permits the API Gateway service to invoke
the function. It does not prohibit a same-account IAM principal with an
identity-based `lambda:InvokeFunction` allow from invoking it directly. Limit
identity policies and permission boundaries to trusted operators, and use an
explicit deny or organization policy where appropriate for untrusted principals.
Review aliases, versions and other invocation paths as well. An authorized
direct invoker can fabricate the entire event, including authorizer claims.
Trusted administrative invocation therefore carries application-level trust.
API Gateway validates the JWT only on requests that actually traverse its
authorizer. No event field proves gateway origin, and local tests cannot verify
deployed IAM policies.

## Token revocation

Removing a user from `BIS-Analyst` does not necessarily invalidate an access
token already issued with that group claim. This application checks the token's
expiry, so an existing token may retain access until expiry. Choose and record
the access-token lifetime in the Cognito app client deployment configuration.
If immediate role revocation is required, add a server-side entitlement check
against an authoritative, current membership or revocation store on each
privileged request, with fail-closed behavior and an explicit cache policy.

## Scope mapping

| Method and route | Required scope |
| --- | --- |
| `GET /health` | Public |
| `GET /api/v1/dashboard` | `bis/read` or `bis/analyst` |
| `GET /api/v1/manufacturers` and `/{manufacturer_id}` | `bis/read` or `bis/analyst` |
| `GET /api/v1/certifications` | `bis/read` or `bis/analyst` |
| `GET /api/v1/standards` | `bis/read` or `bis/analyst` |
| `GET /api/v1/trust-ledger` | `bis/read` or `bis/analyst` |
| `POST /api/v1/standards/compare` | `bis/analyst` and `BIS-Analyst` group |
| `POST /api/v1/bulk-verify` | `bis/analyst` and `BIS-Analyst` group |
| `POST /api/v1/compliance/query` | `bis/analyst` and `BIS-Analyst` group |

An analyst scope grants read access only when the user belongs to the analyst
group. A read scope grants read access. Group membership prevents an ordinary
app-client user from gaining analyst privileges by requesting that scope.
Administrator privileges are reserved and no administration routes are exposed.

HTTP API selects the more specific method/path over `ANY /{proxy+}`. The
catch-all also requires JWT authorization and a read or analyst scope. FastAPI
enforces permissions on each application router, including analyst checks for
comparison. Unknown paths do not expose application data. Only `GET /health`
has an unauthenticated integration. Gateway CORS preflight may be handled by
the gateway without invoking the application. API documentation is disabled
when authentication is enabled.

## Manual setup for a later authorized deployment

1. Create or select a Cognito user pool in the deployment region. Configure
   sign-in and a hosted login domain according to the intended audience.
2. Create a resource server with identifier `bis` and scopes `read` and
   `analyst`. Create the `BIS-Analyst` user group. Assign membership only through
   trusted administration. Keep ordinary users outside that group.
3. Configure a public app client without a client secret. Enable the required
   OAuth authorization code flow with PKCE, callback/logout URLs, and the
   appropriate custom scopes. Allowing a scope on the client does not assign
   the analyst role to every user.
4. Supply the existing pool ID and app client ID through the SAM parameters
   `CognitoUserPoolId` and `CognitoAppClientId`. The template derives the issuer
   from the deployment region and pool ID. No client secret is required.
5. After separately authorized deployment, verify actual access-token claims,
   group claim representation, route selection, 401/403 behavior and CORS.
   Confirm the generated gateway authorizers and Lambda invocation policy.

## Local operation and tests

Authentication defaults to enabled and startup requires a valid Cognito issuer
and audience. For deliberate local-only development, bind to loopback and set
all three variables before starting the server, for example in PowerShell

```powershell
$env:APP_ENV = "local"
$env:AUTH_ENABLED = "false"
$env:ALLOW_LOCAL_UNAUTHENTICATED = "true"
python -m uvicorn app.main:app --host 127.0.0.1
```

Nonlocal environments reject disabled authentication even for non-Lambda ASGI
servers. Lambda also rejects it. Never set the local opt-in in a deployment.
There is no HTTP header or test-token bypass. Direct local HTTP requests cannot
authenticate by sending a bearer token because there is no gateway authorizer.

Run `python -m pytest -p no:cacheprovider tests/test_authentication.py -q` from
`backend` in the existing virtual environment. Tests feed synthetic HTTP API
v2 events through Mangum to verify claim propagation and authorization. They
do not verify signatures or contact Cognito. A fabricated direct-handler event
is accepted when it contains valid-looking claims, demonstrating the IAM trust
assumption above. Gateway signature verification and
SAM deployment behavior require separate cloud validation.
