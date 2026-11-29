"""Ensure unexpected failures and request logs do not disclose sensitive values."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from app.database import create_engine
from app.main import AccessLogQueryFilter
from app.settings import Settings


@pytest.fixture
def client() -> Iterator[TestClient]:
    """Build the application with isolated values and no external resources."""
    from app.main import create_app

    settings = Settings(
        database_url="sqlite+aiosqlite:///./unused.db",
        auth_issuer_url="https://auth.example.test",
        auth_jwks_url="https://auth.example.test/jwks",
        auth_audience="authenticated",
        s3_endpoint_url="http://localhost:9000",
        s3_region="local",
        s3_bucket="documents",
        s3_access_key_id="synthetic-key",
        s3_secret_access_key="synthetic-secret",
        openai_api_key="synthetic-openai-key",
        openai_model="test-model",
    )
    with TestClient(create_app(settings=settings)) as test_client:
        yield test_client


def test_unexpected_exception_log_excludes_exception_message_and_returns_request_id(
    client: TestClient, caplog: pytest.LogCaptureFixture
) -> None:
    """Return a generic error and log only request correlation and type."""
    secret_marker = "synthetic-token-document-sentinel"

    @client.app.get("/diagnostic-test")
    async def fail_safely() -> None:
        raise RuntimeError(secret_marker)

    with caplog.at_level(logging.ERROR, logger="app.main"):
        response = client.get(
            "/diagnostic-test?token=query-secret",
            headers={"x-request-id": "deadbeef-1234"},
        )

    assert response.status_code == 500
    assert response.headers["x-request-id"] == "deadbeef-1234"
    assert "deadbeef-1234" in caplog.text
    assert secret_marker not in caplog.text
    assert "query-secret" not in caplog.text
    assert "RuntimeError" in caplog.text


def test_access_log_filter_removes_query_values_but_keeps_path_and_status() -> None:
    """Strip query strings from Uvicorn access records without hiding the route."""
    record = logging.LogRecord(
        "uvicorn.access",
        logging.INFO,
        "",
        0,
        '%s - "%s %s HTTP/1.1" %d',
        ("127.0.0.1", "GET", "/api/v1/workspace?token=private", 200),
        None,
    )

    assert AccessLogQueryFilter().filter(record)
    rendered = record.getMessage()
    assert "/api/v1/workspace" in rendered
    assert "200" in rendered
    assert "token=private" not in rendered


def test_async_engine_hides_sql_parameters() -> None:
    """Keep bound values out of SQLAlchemy engine diagnostics."""
    settings = Settings(database_url="sqlite+aiosqlite:///:memory:")
    engine = create_engine(settings)

    assert engine.sync_engine.hide_parameters is True
    asyncio.run(engine.dispose())
