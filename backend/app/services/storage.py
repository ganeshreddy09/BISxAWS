"""Object storage. Local files by default. S3 only when APP_ENV=aws and a call is made."""

from __future__ import annotations

from pathlib import Path

from app.config import Settings


class LocalObjectStore:
    def __init__(self, root: Path):
        self.root = root
        self.root.mkdir(parents=True, exist_ok=True)

    def put_bytes(self, key: str, data: bytes, content_type: str) -> str:
        path = self._path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        (path.parent / (path.name + ".content-type")).write_text(content_type, encoding="utf-8")
        return key

    def put_text(self, key: str, text: str) -> str:
        return self.put_bytes(key, text.encode("utf-8"), "text/plain; charset=utf-8")

    def get_bytes(self, key: str) -> bytes:
        return self._path(key).read_bytes()

    def _path(self, key: str) -> Path:
        safe = key.replace("\\", "/").lstrip("/")
        parts = [part for part in safe.split("/") if part not in {"", ".", ".."}]
        if not parts or len(parts) != len([part for part in safe.split("/") if part]):
            raise ValueError("Object key is not allowed.")
        return self.root.joinpath(*parts)


class S3ObjectStore:
    def __init__(self, bucket: str, region: str, endpoint_url: str | None = None):
        import boto3

        kwargs = {"region_name": region}
        if endpoint_url:
            kwargs["endpoint_url"] = endpoint_url
        self._client = boto3.client("s3", **kwargs)
        self._bucket = bucket

    def put_bytes(self, key: str, data: bytes, content_type: str) -> str:
        self._client.put_object(Bucket=self._bucket, Key=key, Body=data, ContentType=content_type)
        return key

    def put_text(self, key: str, text: str) -> str:
        return self.put_bytes(key, text.encode("utf-8"), "text/plain; charset=utf-8")

    def get_bytes(self, key: str) -> bytes:
        response = self._client.get_object(Bucket=self._bucket, Key=key)
        return response["Body"].read()


def build_store(settings: Settings):
    if settings.app_env == "aws":
        return S3ObjectStore(
            bucket=settings.s3_bucket_name,
            region=settings.aws_region,
            endpoint_url=settings.s3_endpoint_url,
        )
    return LocalObjectStore(settings.resolved_data_dir() / "objects")
