"""Select the memory adapter or DynamoDB. AWS clients are created only for DynamoDB mode."""

from __future__ import annotations

from app.config import Settings
from app.repositories.memory import MemoryRepository


def build_repository(settings: Settings):
    if settings.data_backend == "memory":
        return MemoryRepository()
    if settings.data_backend != "dynamodb":
        raise RuntimeError(f"Unsupported DATA_BACKEND '{settings.data_backend}'.")
    import boto3

    resource_kwargs = {"region_name": settings.aws_region}
    if settings.dynamodb_endpoint_url:
        resource_kwargs["endpoint_url"] = settings.dynamodb_endpoint_url
    table = boto3.resource("dynamodb", **resource_kwargs).Table(settings.dynamodb_table_name)
    from app.repositories.dynamodb_repo import DynamoRepository

    return DynamoRepository(
        table,
        max_query_pages=settings.dynamodb_query_max_pages,
        max_query_items=settings.dynamodb_query_max_items,
    )
