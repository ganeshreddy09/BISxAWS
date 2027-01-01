"""Authorization for API Gateway HTTP API JWT authorizers.

Mangum places the original Lambda event in the ASGI scope. Only API Gateway
authorizer claims from that event are trusted. HTTP headers are never identity
sources. The Lambda invocation permission boundary must remain restricted to
the intended API Gateway integration.
"""

from __future__ import annotations

from dataclasses import dataclass
import json
import math
import time

from fastapi import Request

from app.core.errors import APIError


@dataclass(frozen=True)
class Principal:
    subject: str
    scopes: frozenset[str]


def _unauthorized() -> APIError:
    return APIError(401, "UNAUTHENTICATED", "A valid authenticated access token is required.")


def _gateway_principal(request: Request) -> Principal:
    settings = request.app.state.settings
    event = request.scope.get("aws.event")
    if not isinstance(event, dict) or event.get("version") != "2.0":
        raise _unauthorized()
    context = event.get("requestContext")
    if not isinstance(context, dict):
        raise _unauthorized()
    http = context.get("http")
    authorizer = context.get("authorizer")
    if not isinstance(http, dict) or http.get("method") != request.method or not isinstance(authorizer, dict):
        raise _unauthorized()
    jwt = authorizer.get("jwt")
    if not isinstance(jwt, dict) or not isinstance(jwt.get("claims"), dict):
        raise _unauthorized()
    claims = jwt["claims"]
    subject = claims.get("sub")
    expiry = claims.get("exp")
    try:
        expires_at = float(expiry) if isinstance(expiry, (str, int, float)) and not isinstance(expiry, bool) else 0
    except (ValueError, OverflowError):
        raise _unauthorized() from None
    audience = claims.get("aud")
    if (not isinstance(subject, str) or not subject.strip() or claims.get("iss") != settings.jwt_issuer or
            claims.get("token_use") != "access" or claims.get("client_id") != settings.jwt_audience or
            (audience is not None and audience != settings.jwt_audience and
             not (isinstance(audience, list) and settings.jwt_audience in audience)) or
            not math.isfinite(expires_at) or expires_at <= time.time()):
        raise _unauthorized()
    scope = claims.get("scope", "")
    if not isinstance(scope, str):
        raise _unauthorized()
    groups = claims.get("cognito:groups", [])
    if isinstance(groups, str):
        try:
            groups = json.loads(groups)
        except ValueError:
            raise _unauthorized() from None
    if not isinstance(groups, list) or any(not isinstance(group, str) for group in groups):
        raise _unauthorized()
    scopes = set(scope.split())
    # App-client scope availability alone does not assign a role to a user.
    if settings.auth_analyst_group not in groups:
        scopes.discard(settings.auth_analyst_scope)
    return Principal(subject, frozenset(scopes))


def _require(request: Request, analyst_only: bool) -> Principal | None:
    settings = request.app.state.settings
    if not settings.auth_enabled:
        # Recheck at the boundary even if settings were constructed without validation.
        settings.validate_auth_configuration()
        return None
    principal = _gateway_principal(request)
    allowed = {settings.auth_analyst_scope}
    if not analyst_only:
        allowed.add(settings.auth_read_scope)
    if principal.scopes.isdisjoint(allowed):
        raise APIError(403, "FORBIDDEN", "The access token lacks the required permission.")
    return principal


def require_reader(request: Request) -> Principal | None:
    return _require(request, analyst_only=False)


def require_analyst(request: Request) -> Principal | None:
    return _require(request, analyst_only=True)
