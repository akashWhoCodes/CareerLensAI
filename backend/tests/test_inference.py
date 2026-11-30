"""Inference provider failure classification tests."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace

import httpx
import pytest
from openai import APIConnectionError, APIStatusError, APITimeoutError

import app.services.inference as inference_module
from app.services.inference import (
    InferenceError,
    InferenceRequest,
    OpenAIConversationInference,
)
from app.settings import Settings


class FakeResponses:
    """Return one configured provider response or raise one configured error."""

    def __init__(self, outcome: Exception | object) -> None:
        """Store a synthetic response-parser outcome."""
        self.outcome = outcome

    async def parse(self, **_kwargs: object) -> object:
        """Return or raise the configured outcome without a network request."""
        if isinstance(self.outcome, Exception):
            raise self.outcome
        return self.outcome


class FakeClient:
    """Provide a synthetic Responses API resource to the inference service."""

    def __init__(self, outcome: Exception | object) -> None:
        """Expose fake response parsing with the same client shape."""
        self.responses = FakeResponses(outcome)


def _provider_status_error(status_code: int) -> APIStatusError:
    """Create a provider status exception without including any request data."""
    request = httpx.Request("POST", "https://api.openai.com/v1/responses")
    response = httpx.Response(status_code, request=request)
    return APIStatusError("synthetic provider detail", response=response, body=None)


@pytest.mark.parametrize(
    ("provider_error", "expected_category"),
    [
        (
            APITimeoutError(
                request=httpx.Request("POST", "https://api.openai.com/v1/responses")
            ),
            "provider_timeout",
        ),
        (
            APIConnectionError(
                message="synthetic connection detail",
                request=httpx.Request("POST", "https://api.openai.com/v1/responses"),
            ),
            "provider_connectivity",
        ),
        (_provider_status_error(502), "provider_availability"),
        (_provider_status_error(400), "provider_rejected_request"),
        (ValueError("synthetic structured output detail"), "structured_output_parsing"),
    ],
)
def test_inference_errors_retain_safe_provider_failure_category(
    monkeypatch: pytest.MonkeyPatch,
    provider_error: Exception,
    expected_category: str,
) -> None:
    """Preserve failure type without exposing provider exception text."""
    monkeypatch.setattr(
        inference_module,
        "AsyncOpenAI",
        lambda **_kwargs: FakeClient(provider_error),
    )
    inference = OpenAIConversationInference(
        Settings(openai_api_key="synthetic-api-key", openai_model="test-model")
    )
    request = InferenceRequest(
        question="private prompt sentinel", evidence=(), history=()
    )

    with pytest.raises(InferenceError) as failure:
        asyncio.run(inference.answer(request))

    assert failure.value.failure_category.value == expected_category
    assert "synthetic" not in str(failure.value)


def test_incomplete_model_response_has_its_own_failure_category(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Distinguish an incomplete response from malformed structured output."""
    response = SimpleNamespace(status="incomplete", output_parsed=None)
    monkeypatch.setattr(
        inference_module,
        "AsyncOpenAI",
        lambda **_kwargs: FakeClient(response),
    )
    inference = OpenAIConversationInference(
        Settings(openai_api_key="synthetic-api-key", openai_model="test-model")
    )
    request = InferenceRequest(
        question="private prompt sentinel", evidence=(), history=()
    )

    with pytest.raises(InferenceError) as failure:
        asyncio.run(inference.answer(request))

    assert failure.value.failure_category.value == "incomplete_model_response"


def test_failed_provider_response_has_its_own_failure_category(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Distinguish a failed provider response from missing structured output."""
    response = SimpleNamespace(status="failed", output_parsed=None)
    monkeypatch.setattr(
        inference_module,
        "AsyncOpenAI",
        lambda **_kwargs: FakeClient(response),
    )
    inference = OpenAIConversationInference(
        Settings(openai_api_key="synthetic-api-key", openai_model="test-model")
    )
    request = InferenceRequest(
        question="private prompt sentinel", evidence=(), history=()
    )

    with pytest.raises(InferenceError) as failure:
        asyncio.run(inference.answer(request))

    assert failure.value.failure_category.value == "provider_response_failed"
