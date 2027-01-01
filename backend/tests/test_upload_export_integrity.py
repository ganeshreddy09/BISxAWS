"""Independent CSV parsing and multipart lifecycle regressions."""

import asyncio
import csv
import io
from types import SimpleNamespace

import pytest
from starlette.requests import Request

from app.core.errors import APIError
from app.core.request_limits import bounded_multipart
from app.services.bulk_response import render_bulk_response
from app.services.bulk_verify import verify_csv


@pytest.mark.parametrize("newline", ["\r", "\r\n", "\n"])
def test_export_multiline_fields_are_single_safe_records(client, newline):
    source = io.StringIO(newline="")
    writer = csv.writer(source)
    writer.writerow(["identifier"])
    writer.writerow([f'first{newline}=SUM(1,2){newline}  @cmd{newline}last "quoted"'])
    writer.writerow(["+formula"])
    payload = verify_csv(client.app.state.repo, "x.csv", None, source.getvalue().encode(), 10)
    body = render_bulk_response(payload, csv_download=True, max_bytes=100000)
    rows = list(csv.DictReader(io.StringIO(body.decode(), newline="")))
    assert len(rows) == 2
    assert rows[0]["identifier"] == 'first\n\'=SUM(1,2)\n\'  @cmd\nlast "quoted"'
    assert rows[1]["identifier"] == "'+formula"
    assert body.endswith(b"\r\n")
    assert render_bulk_response(payload, csv_download=True, max_bytes=len(body)) == body
    with pytest.raises(APIError) as exc:
        render_bulk_response(payload, csv_download=True, max_bytes=len(body) - 1)
    assert exc.value.code == "BULK_RESPONSE_LIMIT_EXCEEDED"


@pytest.mark.parametrize("tail", [b"", b"\r\n--x\r\n", b"\r\n--x\r\nContent-Dispos",
                                   b"\r\n--x\r\nContent-Disposition: form-data; name=\"other\"",
                                   b"\r\n--x--\r\n--x\r\nContent-Dispos", b"\r\n--x--\r"])
def test_incomplete_multipart_rejected(client, tail):
    body = b'--x\r\nContent-Disposition: form-data; name="file"; filename="x.csv"\r\n\r\nidentifier\nBAD' + tail
    response = client.post("/api/v1/bulk-verify", content=body,
                           headers={"content-type": "multipart/form-data; boundary=x"})
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "INVALID_REQUEST"


def test_closing_boundary_split_across_chunks(client):
    body = b'--x\r\nContent-Disposition: form-data; name="file"; filename="x.csv"\r\n\r\nidentifier\nBAD\r\n--x--\r\n'
    response = client.post("/api/v1/bulk-verify", content=iter(body[i:i+1] for i in range(len(body))),
                           headers={"content-type": "multipart/form-data; boundary=x"})
    assert response.status_code == 200


@pytest.mark.parametrize("termination", ["disconnect", "cancel", "timeout", "parse_error", "incomplete", "complete"])
def test_multipart_closes_all_spooled_files(monkeypatch, termination):
    import starlette.formparsers as parsers

    original = parsers.SpooledTemporaryFile
    files = []

    def tracked(*args, **kwargs):
        file = original(*args, **kwargs)
        files.append(file)
        return file

    monkeypatch.setattr(parsers, "SpooledTemporaryFile", tracked)

    async def exercise():
        waiting = asyncio.Event()
        calls = 0

        async def receive():
            nonlocal calls
            calls += 1
            if calls == 1:
                return {"type": "http.request", "more_body": True, "body":
                        b'--x\r\nContent-Disposition: form-data; name="file"; filename="x.csv"\r\n\r\nabc'}
            waiting.set()
            if termination in {"cancel", "timeout"}:
                await asyncio.Event().wait()
            if termination == "disconnect":
                return {"type": "http.disconnect"}
            if termination == "parse_error":
                return {"type": "http.request", "more_body": False,
                        "body": b"\r\n--x\r\ninvalid header\r\n\r\n--x--\r\n"}
            return {"type": "http.request", "more_body": False,
                    "body": b"\r\n--x--\r\n" if termination == "complete" else b""}

        scope = {"type": "http", "method": "POST", "headers": [(b"content-type", b"multipart/form-data; boundary=x")],
                 "app": SimpleNamespace(state=SimpleNamespace(settings=SimpleNamespace(
                     request_body_read_timeout_seconds=0.05 if termination == "timeout" else 5)))}
        request = Request(scope, receive)

        async def parse():
            async with bounded_multipart(request, {"file"}, 1, 0) as form:
                assert form["file"].filename == "x.csv"

        task = asyncio.create_task(parse())
        await asyncio.wait_for(waiting.wait(), 2)
        if termination == "cancel":
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task
        elif termination == "complete":
            await task
        else:
            with pytest.raises(APIError) as exc:
                await task
            assert exc.value.code == ("UPLOAD_TIMEOUT" if termination == "timeout" else "INVALID_REQUEST")
        assert files and all(file.closed for file in files)

    asyncio.run(exercise())
