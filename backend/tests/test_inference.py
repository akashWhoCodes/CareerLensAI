# Copyright (C) 2026 Akash Srikanth
# SPDX-License-Identifier: AGPL-3.0-only
"""Inference provider failure classification tests."""

from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace

import httpx
import pytest
from openai import APIConnectionError, APIStatusError, APITimeoutError, AsyncOpenAI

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

    async def create(self, **_kwargs: object) -> object:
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


def _response_body(status: str, output_text: str) -> dict[str, object]:
    """Build a complete synthetic Responses API message for SDK transport tests."""
    return {
        "id": "resp_synthetic",
        "created_at": 0,
        "model": "test-model",
        "object": "response",
        "status": status,
        "output": [
            {
                "id": "msg_synthetic",
                "content": [
                    {"annotations": [], "text": output_text, "type": "output_text"}
                ],
                "role": "assistant",
                "status": status,
                "type": "message",
            }
        ],
        "parallel_tool_calls": True,
        "tool_choice": "auto",
        "tools": [],
    }


def _install_sdk_response(
    monkeypatch: pytest.MonkeyPatch, response_body: dict[str, object]
) -> tuple[AsyncOpenAI, list[dict[str, object]]]:
    """Use the real SDK with a synthetic HTTP response at its transport boundary."""
    requests: list[dict[str, object]] = []

    def respond(request: httpx.Request) -> httpx.Response:
        requests.append(json.loads(request.content))
        return httpx.Response(200, json=response_body, request=request)

    client = AsyncOpenAI(
        api_key="synthetic-api-key",
        http_client=httpx.AsyncClient(transport=httpx.MockTransport(respond)),
    )
    monkeypatch.setattr(inference_module, "AsyncOpenAI", lambda **_kwargs: client)
    return client, requests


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


@pytest.mark.asyncio
async def test_incomplete_truncated_response_is_classified_before_parsing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Classify truncated SDK output before the structured parser sees it."""
    _client, requests = _install_sdk_response(
        monkeypatch, _response_body("incomplete", '{"kind":"text"')
    )
    inference = OpenAIConversationInference(
        Settings(openai_api_key="synthetic-api-key", openai_model="test-model")
    )
    request = InferenceRequest(
        question="private prompt sentinel", evidence=(), history=()
    )

    try:
        with pytest.raises(InferenceError) as failure:
            await inference.answer(request)
    finally:
        await inference.close()

    assert failure.value.failure_category.value == "incomplete_model_response"
    assert len(requests) == 1
    assert requests[0]["text"]["format"]["type"] == "json_schema"


@pytest.mark.asyncio
async def test_completed_malformed_response_keeps_parsing_category(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Keep malformed JSON from a completed response in the parsing category."""
    _client, _requests = _install_sdk_response(
        monkeypatch, _response_body("completed", '{"kind":"text"')
    )
    inference = OpenAIConversationInference(
        Settings(openai_api_key="synthetic-api-key", openai_model="test-model")
    )
    request = InferenceRequest(question="synthetic question", evidence=(), history=())

    try:
        with pytest.raises(InferenceError) as failure:
            await inference.answer(request)
    finally:
        await inference.close()

    assert failure.value.failure_category.value == "structured_output_parsing"


@pytest.mark.asyncio
async def test_completed_valid_json_with_invalid_schema_has_validation_category(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Classify valid JSON that violates the answer schema as validation failure."""
    _client, _requests = _install_sdk_response(
        monkeypatch, _response_body("completed", '{"kind":"text"}')
    )
    inference = OpenAIConversationInference(
        Settings(openai_api_key="synthetic-api-key", openai_model="test-model")
    )
    request = InferenceRequest(question="synthetic question", evidence=(), history=())

    try:
        with pytest.raises(InferenceError) as failure:
            await inference.answer(request)
    finally:
        await inference.close()

    assert failure.value.failure_category.value == "structured_output_validation"


@pytest.mark.asyncio
async def test_completed_structured_response_is_validated_by_schema(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Return a Pydantic-validated answer from a completed SDK response."""
    answer_json = json.dumps(
        {
            "kind": "text",
            "grounding_basis": "general_guidance",
            "heading": "Preparation",
            "intro": "Use specific examples.",
            "assessments": [],
            "steps": [],
            "evidence_ids": [],
        }
    )
    _client, requests = _install_sdk_response(
        monkeypatch, _response_body("completed", answer_json)
    )
    inference = OpenAIConversationInference(
        Settings(openai_api_key="synthetic-api-key", openai_model="test-model")
    )

    try:
        result = await inference.answer(
            InferenceRequest(question="synthetic question", evidence=(), history=())
        )
    finally:
        await inference.close()

    format_config = requests[0]["text"]["format"]
    assert format_config["name"] == "ConversationalAnswerDraft"
    assert format_config["strict"] is True
    assert result.answer.heading == "Preparation"
    assert result.provider_request_id == "resp_synthetic"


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
