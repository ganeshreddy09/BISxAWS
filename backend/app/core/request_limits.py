"""Bound request streams and parse multipart bodies only after authorization."""

import asyncio
from contextlib import asynccontextmanager
from pydantic import ValidationError
from python_multipart.multipart import parse_options_header

from starlette.exceptions import HTTPException
from starlette.formparsers import MultiPartParser
from starlette.responses import JSONResponse
from starlette.datastructures import UploadFile

from app.core.errors import APIError, error_body, validation_details


async def parse_json_body(request, model):
    media_type = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
    if media_type and media_type != "application/json" and not (
        media_type.startswith("application/") and media_type.endswith("+json")
    ):
        raise APIError(415, "UNSUPPORTED_MEDIA_TYPE", "Use application/json.")
    try:
        raw = await asyncio.wait_for(request.json(), timeout=request.app.state.settings.request_body_read_timeout_seconds)
    except TimeoutError:
        raise APIError(408, "REQUEST_READ_TIMEOUT", "The request body exceeded its read deadline.") from None
    except (ValueError, RecursionError):
        raise APIError(400, "INVALID_JSON", "Request body is not valid JSON.") from None
    try:
        return model.model_validate(raw, context=request.app.state.settings)
    except ValidationError as exc:
        details = validation_details(exc.errors(include_input=False, include_context=False, include_url=False))
        raise APIError(422, "VALIDATION_ERROR", "Request validation failed.", details) from None


class RequestBodyLimitMiddleware:
    def __init__(self, app, max_bytes: int):
        self.app = app
        self.max_bytes = max_bytes

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        lengths = [value for key, value in scope["headers"] if key.lower() == b"content-length"]
        if lengths:
            try:
                if len(lengths) != 1 or not lengths[0].isdigit():
                    raise ValueError
                # Avoid converting an arbitrarily long decimal header.
                if len(lengths[0]) > 12 or int(lengths[0]) > self.max_bytes:
                    response = JSONResponse(error_body("REQUEST_TOO_LARGE", "Request body exceeds the configured limit."), 413)
                    return await response(scope, receive, send)
            except ValueError:
                response = JSONResponse(error_body("INVALID_REQUEST", "Invalid content length."), 400)
                return await response(scope, receive, send)
        received = 0

        async def limited_receive():
            nonlocal received
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > self.max_bytes:
                    raise HTTPException(413, "Request body exceeds the configured limit.")
            return message

        await self.app(scope, limited_receive, send)


class _CompleteMultiPartParser(MultiPartParser):
    """Track the parser's end callback, which finalize() alone does not verify."""

    complete = False

    def on_end(self) -> None:
        self.complete = True
        super().on_end()


async def _complete_multipart_stream(request):
    """Require a closing delimiter at EOF, with at most a final CRLF."""
    _, options = parse_options_header(request.headers.get("content-type", ""))
    boundary = options.get(b"boundary", b"")
    if not boundary or len(boundary) > 70 or b"\r" in boundary or b"\n" in boundary:
        raise ValueError("Invalid multipart boundary.")
    marker = b"\r\n--" + boundary + b"--"
    pending = b""
    suffix = None
    async for chunk in request.stream():
        if suffix is None:
            data = pending + chunk
            position = data.find(marker)
            if position >= 0:
                suffix = data[position + len(marker):]
            else:
                pending = data[-(len(marker) - 1):]
        else:
            suffix += chunk
        if suffix is not None and suffix not in (b"", b"\r", b"\r\n"):
            raise ValueError("Unexpected data after the closing multipart boundary.")
        yield chunk
    if suffix not in (b"", b"\r\n"):
        raise ValueError("Missing or incomplete closing multipart boundary.")


@asynccontextmanager
async def bounded_multipart(request, allowed_fields, max_files, max_fields):
    """Parse only after route dependencies have authorized the caller."""
    if request.headers.get("content-type", "").split(";", 1)[0].strip().lower() != "multipart/form-data":
        raise APIError(415, "UNSUPPORTED_MEDIA_TYPE", "Use multipart/form-data.")
    parser = _CompleteMultiPartParser(request.headers, _complete_multipart_stream(request), max_files=max_files, max_fields=max_fields)
    try:
        try:
            form = await asyncio.wait_for(parser.parse(), timeout=request.app.state.settings.request_body_read_timeout_seconds)
        except TimeoutError:
            raise APIError(408, "UPLOAD_TIMEOUT", "The multipart upload exceeded its read deadline.") from None
        except HTTPException:
            raise
        except Exception:
            raise APIError(400, "INVALID_REQUEST", "Malformed multipart body.") from None
        try:
            if not parser.complete:
                raise APIError(400, "INVALID_REQUEST", "Incomplete multipart body.")
            names = [name for name, _ in form.multi_items()]
            if len(set(names)) != len(names) or any(name not in allowed_fields for name in names):
                raise APIError(400, "INVALID_REQUEST", "Unexpected or duplicate multipart field.")
            yield form
        finally:
            await form.close()
    finally:
        # Includes partially parsed files and remains effective if async close
        # is interrupted by cancellation. Closing an already closed file is safe.
        for file in parser._files_to_close_on_error:
            file.close()


async def read_upload(value, max_bytes):
    if not isinstance(value, UploadFile):
        raise APIError(422, "VALIDATION_ERROR", "A file upload is required.")
    name = value.filename or ""
    if not name or len(name) > 255 or any(c in name for c in "/\\:") or any(ord(c) < 32 for c in name):
        raise APIError(400, "INVALID_FILE", "Invalid upload filename.")
    if value.size is not None and value.size > max_bytes:
        raise APIError(413, "FILE_TOO_LARGE", f"Each file must be at most {max_bytes} bytes.")
    content = await value.read(max_bytes + 1)
    if len(content) > max_bytes:
        raise APIError(413, "FILE_TOO_LARGE", f"Each file must be at most {max_bytes} bytes.")
    if not content:
        raise APIError(400, "INVALID_FILE", "The uploaded file is empty.")
    return name, value.content_type, content
