"""Configuration boundaries and offline DynamoDB client configuration."""

import math
from unittest.mock import Mock

import pytest
from pydantic import ValidationError

from app.config import Settings
from app.repositories.factory import build_repository


@pytest.mark.parametrize(("name", "minimum", "maximum"), [
    ("dynamodb_query_max_pages", 1, 1000), ("dynamodb_query_max_items", 1, 100000),
    ("retrieval_top_k", 1, 100), ("rag_max_documents", 1, 1000),
    ("rag_max_chunks", 1, 10000), ("rag_max_document_chars", 1, 1000000),
    ("dynamodb_connect_timeout_seconds", 0.1, 30), ("dynamodb_read_timeout_seconds", 0.1, 60),
    ("dynamodb_total_max_attempts", 1, 5),
])
def test_operational_configuration_bounds(name, minimum, maximum):
    for value in (minimum, maximum):
        assert getattr(Settings(**{name: value}), name) == value
    for value in (minimum - 1, maximum + 1, math.inf, -math.inf, math.nan, "invalid"):
        with pytest.raises(ValidationError):
            Settings(**{name: value})


def test_dynamo_factory_passes_explicit_sdk_limits(monkeypatch):
    import boto3

    resource = Mock()
    resource_factory = Mock(return_value=resource)
    monkeypatch.setattr(boto3, "resource", resource_factory)
    settings = Settings(data_backend="dynamodb", dynamodb_connect_timeout_seconds=2,
                        dynamodb_read_timeout_seconds=7, dynamodb_total_max_attempts=2)
    repo = build_repository(settings)
    args, kwargs = resource_factory.call_args
    assert args == ("dynamodb",)
    config = kwargs["config"]
    assert config.connect_timeout == 2 and config.read_timeout == 7
    assert config.retries == {"mode": "standard", "total_max_attempts": 2}
    resource.Table.assert_called_once_with(settings.dynamodb_table_name)
    assert repo._max_query_pages == settings.dynamodb_query_max_pages
    assert repo._max_query_items == settings.dynamodb_query_max_items


def test_retrieval_score_threshold_is_finite_and_positive():
    assert Settings(retrieval_score_threshold=1).retrieval_score_threshold == 1
    for value in (0, -1, 1.01, math.inf, -math.inf, math.nan):
        with pytest.raises(ValidationError):
            Settings(retrieval_score_threshold=value)
