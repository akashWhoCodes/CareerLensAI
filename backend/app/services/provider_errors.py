# Copyright (C) 2026 Akash Srikanth
# SPDX-License-Identifier: AGPL-3.0-only
"""Safe failure classification for the shared OpenAI provider integration."""

from openai import APIConnectionError, APIStatusError, APITimeoutError

from app.errors import FailureCategory


def classify_openai_failure(error: Exception) -> FailureCategory:
    """Map provider exception types and status codes to fixed diagnostic labels."""
    if isinstance(error, APITimeoutError):
        return FailureCategory.PROVIDER_TIMEOUT
    if isinstance(error, APIConnectionError):
        return FailureCategory.PROVIDER_CONNECTIVITY
    if isinstance(error, APIStatusError):
        if error.status_code in {408, 409, 429} or error.status_code >= 500:
            return FailureCategory.PROVIDER_AVAILABILITY
        return FailureCategory.PROVIDER_REJECTED_REQUEST
    if isinstance(error, ValueError):
        return FailureCategory.STRUCTURED_OUTPUT_PARSING
    return FailureCategory.PROVIDER_FAILURE
