# Copyright (C) 2026 Akash Srikanth
# SPDX-License-Identifier: AGPL-3.0-only
"""Ensure unexpected failures and request logs do not disclose sensitive values."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from app.database import create_engine
from app.errors import (
    FailureCategory,
    InferenceUnavailableError,
    ProcessingFailedError,
    StructuredOutputDiagnostic,
    UnverifiableAnswerError,
)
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


def test_grounding_failure_log_includes_category_and_request_id_without_context(
    client: TestClient, caplog: pytest.LogCaptureFixture
) -> None:
    """Correlate rejected answers without logging user or provider content."""
    sentinel = "private-prompt-document-provider-secret"

    @client.app.get("/grounding-diagnostic-test")
    async def fail_grounding() -> None:
        raise UnverifiableAnswerError() from RuntimeError(sentinel)

    request_id = "deadbeef-1234"
    with caplog.at_level(logging.WARNING, logger="app.main"):
        response = client.get(
            "/grounding-diagnostic-test",
            headers={"x-request-id": request_id},
        )

    assert response.status_code == 502
    assert response.headers["x-request-id"] == request_id
    assert f"request_id={request_id}" in caplog.text
    assert "error_category=grounding_validation" in caplog.text
    assert sentinel not in caplog.text


@pytest.mark.parametrize(
    "category",
    [
        "provider_connectivity",
        "provider_timeout",
        "provider_availability",
        "provider_rejected_request",
        "provider_configuration",
        "provider_failure",
        "provider_response_failed",
        "document_processing_failure",
        "structured_output_parsing",
        "structured_output_validation",
        "structured_output_missing",
        "incomplete_model_response",
    ],
)
def test_provider_failure_log_preserves_category_and_request_id(
    client: TestClient,
    caplog: pytest.LogCaptureFixture,
    category: str,
) -> None:
    """Log provider failure categories while excluding exception details."""
    sentinel = "private-prompt-document-provider-secret"

    @client.app.get("/provider-diagnostic-test")
    async def fail_provider() -> None:
        raise InferenceUnavailableError(FailureCategory(category)) from RuntimeError(
            sentinel
        )

    request_id = "deadbeef-5678"
    with caplog.at_level(logging.WARNING, logger="app.main"):
        response = client.get(
            "/provider-diagnostic-test",
            headers={"x-request-id": request_id},
        )

    assert response.status_code == 502
    assert response.headers["x-request-id"] == request_id
    assert f"request_id={request_id}" in caplog.text
    assert f"error_category={category}" in caplog.text
    assert sentinel not in caplog.text


def test_document_processing_failure_log_includes_provider_category(
    client: TestClient, caplog: pytest.LogCaptureFixture
) -> None:
    """Log a fixed schema diagnostic without exposing document or provider data."""
    sentinel = "private-pdf-provider-response-secret"

    @client.app.get("/processing-diagnostic-test")
    async def fail_processing() -> None:
        raise ProcessingFailedError(
            "processing_failed",
            "The document could not be processed.",
            failure_category=FailureCategory.STRUCTURED_OUTPUT_VALIDATION,
            diagnostic_id=StructuredOutputDiagnostic.DUPLICATE_PAGE_NUMBERS,
        ) from RuntimeError(sentinel)

    request_id = "deadbeef-9012"
    with caplog.at_level(logging.WARNING, logger="app.main"):
        response = client.get(
            "/processing-diagnostic-test",
            headers={"x-request-id": request_id},
        )

    assert response.status_code == 502
    assert response.headers["x-request-id"] == request_id
    assert f"request_id={request_id}" in caplog.text
    assert "error_category=structured_output_validation" in caplog.text
    assert "diagnostic_id=duplicate_page_numbers" in caplog.text
    assert sentinel not in caplog.text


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
