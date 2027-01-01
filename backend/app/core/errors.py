"""API errors and handlers. Response bodies never include stack traces or secrets."""

from __future__ import annotations

import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException

logger = logging.getLogger(__name__)
MAX_VALIDATION_DETAILS = 20


def validation_details(errors):
    """Return a bounded, input-free subset of validation errors."""
    return [{"loc": [str(part)[:80] for part in err.get("loc", [])[:8]],
             "msg": str(err.get("msg", "Invalid value."))[:200],
             "type": str(err.get("type", "value_error"))[:80]}
            for err in errors[:MAX_VALIDATION_DETAILS]]


class APIError(Exception):
    def __init__(self, status_code: int, code: str, message: str, details: list | None = None, headers: dict | None = None):
        self.status_code = status_code
        self.code = code
        self.message = message
        self.details = details or []
        self.headers = headers
        super().__init__(message)


def error_body(code: str, message: str, details: list | None = None) -> dict:
    return {"error": {"code": code, "message": message, "details": details or []}}


def register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(HTTPException)
    async def handle_http_error(_request: Request, exc: HTTPException) -> JSONResponse:
        code, message = ("REQUEST_TOO_LARGE", "Request body exceeds the configured limit.") if exc.status_code == 413 else (
            "HTTP_ERROR", "The HTTP request could not be completed.")
        return JSONResponse(status_code=exc.status_code, content=error_body(code, message), headers=exc.headers)

    @app.exception_handler(APIError)
    async def handle_api_error(_request: Request, exc: APIError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content=error_body(exc.code, exc.message, exc.details),
            headers=exc.headers,
        )

    @app.exception_handler(RequestValidationError)
    async def handle_validation(_request: Request, exc: RequestValidationError) -> JSONResponse:
        details = validation_details(exc.errors())
        return JSONResponse(
            status_code=422,
            content=error_body("VALIDATION_ERROR", "Request validation failed.", details),
        )

    @app.exception_handler(Exception)
    async def handle_unexpected(_request: Request, exc: Exception) -> JSONResponse:
        logger.exception("Unhandled error type=%s", type(exc).__name__)
        return JSONResponse(
            status_code=500,
            content=error_body(
                "INTERNAL_ERROR",
                "The request could not be completed.",
            ),
        )
