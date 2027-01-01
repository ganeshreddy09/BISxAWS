import asyncio
import json
from pathlib import Path
import time
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from mangum import Mangum
from pydantic import ValidationError
import yaml

from app.config import Settings
from app import main
from app.main import create_app


ISSUER = "https://cognito-idp.ap-south-1.amazonaws.com/ap-south-1_TestPool"
CLIENT = "TestClient123"


@pytest.fixture
def secured_app(tmp_path):
    return create_app(Settings(app_env="test", auth_enabled=True, jwt_issuer=ISSUER, jwt_audience=CLIENT,
                               data_backend="memory", ai_provider="mock", local_data_dir=str(tmp_path)))


def claims(scope="bis/read", **updates):
    return {"sub": "user-1", "iss": ISSUER, "client_id": CLIENT, "token_use": "access",
            "exp": int(time.time()) + 3600, "scope": scope,
            "cognito:groups": ["BIS-Analyst"] if scope == "bis/analyst" else [], **updates}


def event(path, method="GET", token_claims=None, body=None, headers=None):
    context = {"http": {"method": method, "path": path, "sourceIp": "127.0.0.1"}}
    if token_claims is not None:
        context["authorizer"] = {"jwt": {"claims": token_claims}}
    return {"version": "2.0", "routeKey": f"{method} {path}", "rawPath": path, "rawQueryString": "",
            "requestContext": context, "headers": headers or {}, "body": body, "isBase64Encoded": False}


@pytest.fixture
def gateway(secured_app):
    # Mangum uses the current synchronous event loop. Own and close it explicitly
    # so Windows does not leave a Proactor loop alive at interpreter shutdown.
    loop = asyncio.SelectorEventLoop()
    asyncio.set_event_loop(loop)
    adapter = Mangum(secured_app, lifespan="off")

    def invoke(path, method="GET", token_claims=None, body=None, headers=None):
        return adapter(event(path, method, token_claims, body, headers), None)

    yield invoke
    loop.close()
    asyncio.set_event_loop(None)


def test_health_is_public_and_direct_requests_are_not_authenticated_by_headers(secured_app, gateway):
    assert gateway("/health")["statusCode"] == 200
    response = TestClient(secured_app).get("/api/v1/dashboard", headers={
        "Authorization": "Bearer forged", "X-User-Id": "admin", "X-Scopes": "bis/analyst"})
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "UNAUTHENTICATED"
    assert gateway("/api/v1/dashboard", headers={"authorization": "Bearer forged"})["statusCode"] == 401
    assert TestClient(secured_app).get("/docs").status_code == 404


@pytest.mark.parametrize("updates", [
    {"sub": ""}, {"iss": "https://other.example"}, {"client_id": "OtherClient"},
    {"token_use": "id"}, {"exp": 0}, {"exp": "NaN"}, {"scope": ["bis/analyst"]},
    {"aud": "OtherClient"},
])
def test_invalid_claims_fail_closed(gateway, updates):
    response = gateway("/api/v1/dashboard", token_claims=claims(**updates))
    assert response["statusCode"] == 401


def test_invalid_context_and_missing_scope(gateway, secured_app):
    adapter = Mangum(secured_app, lifespan="off")
    malformed = event("/api/v1/dashboard")
    malformed["requestContext"]["authorizer"] = {"jwt": {"claims": []}}
    assert adapter(malformed, None)["statusCode"] == 401
    assert gateway("/api/v1/dashboard", token_claims=claims(scope="other/read"))["statusCode"] == 403


@pytest.mark.parametrize("path", ["/api/v1/dashboard", "/api/v1/manufacturers", "/api/v1/certifications",
                                   "/api/v1/manufacturers/mfr_syn_001", "/api/v1/standards", "/api/v1/trust-ledger"])
@pytest.mark.parametrize("scope", ["bis/read", "bis/analyst"])
def test_read_endpoints_accept_reader_and_analyst(gateway, path, scope):
    assert gateway(path, token_claims=claims(scope))["statusCode"] == 200


@pytest.mark.parametrize("path,body", [
    ("/api/v1/standards/compare", {"text_a": "CLAUSE 1 Scope\nFirst", "text_b": "CLAUSE 1 Scope\nSecond"}),
    ("/api/v1/compliance/query", {"question": "What marking is required?"}),
])
def test_analyst_operations_require_analyst(gateway, path, body):
    args = {"method": "POST", "body": json.dumps(body), "headers": {"content-type": "application/json"}}
    assert gateway(path, token_claims=claims("bis/read"), **args)["statusCode"] == 403
    assert gateway(path, token_claims=claims("bis/analyst"), **args)["statusCode"] == 200


def test_bulk_verification_requires_analyst(gateway):
    body = ("--boundary\r\nContent-Disposition: form-data; name=\"file\"; filename=\"input.csv\"\r\n"
            "Content-Type: text/csv\r\n\r\nidentifier\nCM/L-123456\n\r\n--boundary--\r\n")
    args = {"method": "POST", "body": body,
            "headers": {"content-type": "multipart/form-data; boundary=boundary"}}
    assert gateway("/api/v1/bulk-verify", token_claims=claims("bis/read"), **args)["statusCode"] == 403
    assert gateway("/api/v1/bulk-verify", token_claims=claims("bis/analyst"), **args)["statusCode"] == 200


def test_catch_all_and_forged_headers_cannot_bypass_analyst_check(gateway):
    body = json.dumps({"text_a": "one", "text_b": "two"})
    headers = {"content-type": "application/json", "x-user-scopes": "bis/analyst"}
    response = gateway("/api/v1/standards/compare", "POST", claims("bis/read"), body, headers)
    assert response["statusCode"] == 403
    assert gateway("/api/v1/dashboard", token_claims=None, headers=headers)["statusCode"] == 401


@pytest.mark.parametrize("path", ["/api/v1/bulk-verify", "/api/v1/standards/compare"])
def test_unauthorized_multipart_is_not_parsed(gateway, monkeypatch, path):
    from starlette.formparsers import MultiPartParser

    async def unexpected_parse(_self):
        pytest.fail("Multipart parsing must follow analyst authorization")

    monkeypatch.setattr(MultiPartParser, "parse", unexpected_parse)
    headers = {"content-type": "multipart/form-data; boundary=test"}
    assert gateway(path, "POST", claims("bis/read"), "invalid body", headers)["statusCode"] == 403
    assert gateway(path, "POST", None, "invalid body", headers)["statusCode"] == 401


def test_unauthorized_compliance_json_is_not_parsed(gateway, monkeypatch):
    from starlette.requests import Request

    async def unexpected_json(_self):
        pytest.fail("JSON parsing must follow analyst authorization")

    monkeypatch.setattr(Request, "json", unexpected_json)
    headers = {"content-type": "application/json"}
    assert gateway("/api/v1/compliance/query", "POST", claims("bis/read"), "{", headers)["statusCode"] == 403
    assert gateway("/api/v1/compliance/query", "POST", None, "{", headers)["statusCode"] == 401


def test_requesting_analyst_scope_does_not_assign_analyst_role(gateway):
    token = claims("bis/analyst", **{"cognito:groups": []})
    assert gateway("/api/v1/dashboard", token_claims=token)["statusCode"] == 403
    body = json.dumps({"question": "What marking is required?"})
    assert gateway("/api/v1/compliance/query", "POST", token, body,
                   {"content-type": "application/json"})["statusCode"] == 403


def test_group_claim_json_array_is_supported(gateway):
    token = claims("bis/analyst", **{"cognito:groups": '["BIS-Analyst"]'})
    assert gateway("/api/v1/dashboard", token_claims=token)["statusCode"] == 200


@pytest.mark.parametrize("field,status", [("scope", 403), ("exp", 401), ("iss", 401), ("client_id", 401)])
def test_missing_required_claims(gateway, field, status):
    token = claims()
    del token[field]
    assert gateway("/api/v1/dashboard", token_claims=token)["statusCode"] == status


@pytest.mark.parametrize("groups", ['BIS-Analyst', '{"BIS-Analyst": true}',
                                    {"BIS-Analyst": True}, ["BIS-Analyst", 1], None])
def test_malformed_groups_fail_closed(gateway, groups):
    token = claims("bis/analyst", **{"cognito:groups": groups})
    assert gateway("/api/v1/dashboard", token_claims=token)["statusCode"] == 401


def test_analyst_requires_both_scope_and_group(gateway):
    body = json.dumps({"question": "What marking is required?"})
    headers = {"content-type": "application/json"}
    for token in (claims("bis/analyst", **{"cognito:groups": []}),
                  claims("bis/read", **{"cognito:groups": ["BIS-Analyst"]})):
        assert gateway("/api/v1/compliance/query", "POST", token, body, headers)["statusCode"] == 403
    assert gateway("/api/v1/dashboard", token_claims=claims(
        "bis/read", **{"cognito:groups": ["BIS-Analyst"]}))["statusCode"] == 200


def test_direct_handler_cannot_distinguish_fabricated_gateway_event(secured_app, gateway, monkeypatch):
    # A principal with direct InvokeFunction permission can forge the whole
    # event. This test records the trust assumption, not signature verification.
    monkeypatch.setattr(main, "app", secured_app)
    monkeypatch.setattr(main, "_lambda_adapter", Mangum(secured_app, lifespan="off"))
    forged = event("/api/v1/dashboard", token_claims=claims("bis/analyst"))
    assert main.handler(forged, None)["statusCode"] == 200
    forged_analyst = event("/api/v1/compliance/query", "POST", claims("bis/analyst"),
                           json.dumps({"question": "What marking is required?"}),
                           {"content-type": "application/json"})
    assert main.handler(forged_analyst, None)["statusCode"] == 200
    assert main.handler(event("/api/v1/dashboard", headers={"x-user-scopes": "bis/analyst"}), None)["statusCode"] == 401


def test_local_bypass_requires_explicit_opt_in_and_is_never_available_to_lambda(monkeypatch):
    monkeypatch.delenv("AWS_LAMBDA_FUNCTION_NAME", raising=False)
    with pytest.raises(ValidationError):
        Settings(app_env="local", auth_enabled=False, allow_local_unauthenticated=False)
    with pytest.raises(ValidationError):
        Settings(app_env="production", auth_enabled=False, allow_local_unauthenticated=True)
    assert not Settings(app_env="local", auth_enabled=False, allow_local_unauthenticated=True).auth_enabled
    monkeypatch.setenv("AWS_LAMBDA_FUNCTION_NAME", "test-function")
    with pytest.raises(ValidationError):
        Settings(app_env="local", auth_enabled=False, allow_local_unauthenticated=True)


def test_lambda_handler_rejects_local_bypass(monkeypatch):
    monkeypatch.setattr(main, "app", SimpleNamespace(state=SimpleNamespace(settings=SimpleNamespace(auth_enabled=False))))
    with pytest.raises(RuntimeError, match="Lambda requires authentication"):
        main.handler(event("/health"), None)


def test_default_configuration_requires_authentication(monkeypatch):
    for name in ("APP_ENV", "AUTH_ENABLED", "ALLOW_LOCAL_UNAUTHENTICATED", "JWT_ISSUER", "JWT_AUDIENCE"):
        monkeypatch.delenv(name, raising=False)
    with pytest.raises(ValidationError):
        Settings(_env_file=None)
    settings = Settings(_env_file=None, jwt_issuer=ISSUER, jwt_audience=CLIENT)
    assert settings.auth_enabled and settings.app_env == "production"


def test_configuration_fails_closed_outside_local(monkeypatch):
    with pytest.raises(ValidationError):
        Settings(app_env="aws", auth_enabled=False)
    monkeypatch.setenv("AWS_LAMBDA_FUNCTION_NAME", "test-function")
    with pytest.raises(ValidationError):
        Settings(app_env="local", auth_enabled=False)
    with pytest.raises(ValidationError):
        Settings(app_env="aws", auth_enabled=True, jwt_issuer="https://example.com", jwt_audience=CLIENT)
    with pytest.raises(ValidationError):
        Settings(app_env="aws", auth_enabled=True, jwt_issuer=ISSUER, jwt_audience="")
    with pytest.raises(ValidationError):
        Settings(app_env="test", auth_enabled=True, jwt_issuer=ISSUER, jwt_audience=CLIENT,
                 auth_read_scope="bis/analyst")


def test_sam_route_auth_configuration():
    class SamLoader(yaml.SafeLoader):
        pass

    def read_intrinsic(loader, tag, node):
        return {tag: loader.construct_scalar(node)}

    SamLoader.add_multi_constructor("!", read_intrinsic)
    template = Path(__file__).resolve().parents[1] / "template.yaml"
    config = yaml.load(template.read_text(encoding="utf-8"), Loader=SamLoader)
    resources = config["Resources"]
    auth = resources["HttpApi"]["Properties"]["Auth"]
    assert auth["DefaultAuthorizer"] == "CognitoJwt"
    assert set(auth["Authorizers"]["CognitoJwt"]["AuthorizationScopes"]) == {"bis/read", "bis/analyst"}
    events = resources["ApiFunction"]["Properties"]["Events"]
    # SAM generates API Gateway invocation permissions for these HttpApi events.
    for item in events.values():
        assert item["Type"] == "HttpApi"
        assert item["Properties"]["ApiId"] == {"Ref": "HttpApi"}
    assert not any(resource["Type"] in {"AWS::Lambda::Url", "AWS::Lambda::Permission"}
                   for resource in resources.values())
    routes = {(event["Properties"]["Method"], event["Properties"]["Path"]): event["Properties"]
              for event in events.values() if event["Type"] == "HttpApi"}
    assert routes[("GET", "/health")]["Auth"]["Authorizer"] == "NONE"
    assert [key for key, route in routes.items() if route.get("Auth", {}).get("Authorizer") == "NONE"] == [
        ("GET", "/health")]
    assert set(routes[("ANY", "/{proxy+}")]["Auth"]["AuthorizationScopes"]) == {"bis/read", "bis/analyst"}
    for path in ("/api/v1/standards/compare", "/api/v1/bulk-verify", "/api/v1/compliance/query"):
        assert routes[("POST", path)]["Auth"]["AuthorizationScopes"] == ["bis/analyst"]
    for path in ("/api/v1/dashboard", "/api/v1/manufacturers", "/api/v1/manufacturers/{manufacturer_id}",
                 "/api/v1/certifications", "/api/v1/standards", "/api/v1/trust-ledger"):
        assert routes[("GET", path)].get("Auth", {}).get("Authorizer", "CognitoJwt") == "CognitoJwt"
