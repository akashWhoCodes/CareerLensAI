# Copyright (C) 2026 Akash Srikanth
# SPDX-License-Identifier: AGPL-3.0-only
"""Safe application errors shared by service code and HTTP exception handlers."""

from enum import StrEnum


class FailureCategory(StrEnum):
    """Safe, stable categories for provider and answer-validation failures."""

    PROVIDER_CONNECTIVITY = "provider_connectivity"
    PROVIDER_TIMEOUT = "provider_timeout"
    PROVIDER_AVAILABILITY = "provider_availability"
    PROVIDER_REJECTED_REQUEST = "provider_rejected_request"
    PROVIDER_CONFIGURATION = "provider_configuration"
    PROVIDER_FAILURE = "provider_failure"
    PROVIDER_RESPONSE_FAILED = "provider_response_failed"
    DOCUMENT_PROCESSING_FAILURE = "document_processing_failure"
    STRUCTURED_OUTPUT_PARSING = "structured_output_parsing"
    STRUCTURED_OUTPUT_VALIDATION = "structured_output_validation"
    STRUCTURED_OUTPUT_MISSING = "structured_output_missing"
    INCOMPLETE_MODEL_RESPONSE = "incomplete_model_response"
    GROUNDING_VALIDATION = "grounding_validation"


class StructuredOutputDiagnostic(StrEnum):
    """Fixed, content-free identifiers for structured-output failures."""

    INVALID_JSON = "invalid_json"
    DUPLICATE_PAGE_NUMBERS = "duplicate_page_numbers"
    DUPLICATE_EVIDENCE_IDS = "duplicate_evidence_ids"
    EVIDENCE_PAGE_REFERENCE = "evidence_page_reference"
    RESUME_HAS_REQUIREMENTS = "resume_has_requirements"
    JOB_DESCRIPTION_EVIDENCE_KIND = "job_description_evidence_kind"
    RESUME_EVIDENCE_KIND = "resume_evidence_kind"
    PAGE_COUNT_RANGE = "page_count_range"
    PAGE_NUMBER_RANGE = "page_number_range"
    PAGE_COLLECTION_SIZE = "page_collection_size"
    EVIDENCE_COLLECTION_SIZE = "evidence_collection_size"
    REQUIREMENT_COLLECTION_SIZE = "requirement_collection_size"
    PAGE_TEXT_LENGTH = "page_text_length"
    EVIDENCE_ID_LENGTH = "evidence_id_length"
    EVIDENCE_TEXT_LENGTH = "evidence_text_length"
    EVIDENCE_EXCERPT_LENGTH = "evidence_excerpt_length"
    DOCUMENT_KIND_INVALID = "document_kind_invalid"
    EVIDENCE_KIND_INVALID = "evidence_kind_invalid"
    REQUIREMENT_IMPORTANCE_INVALID = "requirement_importance_invalid"
    SCHEMA_VERSION_INVALID = "schema_version_invalid"
    REQUIRED_FIELD_MISSING = "required_field_missing"
    UNEXPECTED_FIELD = "unexpected_field"
    OTHER_SCHEMA_CONSTRAINT = "other_schema_constraint"


class ApplicationError(Exception):
    """Base class for failures that can be returned safely to an API caller."""

    code = "application_error"

    def __init__(self, message: str | None = None, *, code: str | None = None) -> None:
        """Store a stable public code and message without provider details."""
        super().__init__(message or "The request could not be completed.")
        self.code = code or type(self).code
        self.message = str(self)


class AuthenticationRequiredError(ApplicationError):
    """Raised when an API request has no bearer token."""

    code = "authentication_required"

    def __init__(self) -> None:
        """Create the safe missing-token response."""
        super().__init__("Sign in to manage documents.")


class InvalidAccessTokenError(ApplicationError):
    """Raised when a supplied bearer token is invalid or expired."""

    code = "invalid_access_token"

    def __init__(self) -> None:
        """Create the safe invalid-token response."""
        super().__init__("The access token is invalid or expired.")


class IdentityProviderUnavailableError(ApplicationError):
    """Raised when the identity provider's JWKS endpoint cannot be used."""

    code = "identity_provider_unavailable"

    def __init__(self) -> None:
        """Create a retryable response without exposing provider details."""
        super().__init__("Authentication is temporarily unavailable. Please retry.")


class SourceNotFoundError(ApplicationError):
    """Raised when a source is missing or belongs to another user."""

    code = "source_not_found"

    def __init__(self) -> None:
        """Create a response that does not disclose foreign source existence."""
        super().__init__("The source was not found.")


class UploadTooLargeError(ApplicationError):
    """Raised when an uploaded PDF exceeds the configured byte limit."""

    code = "file_too_large"

    def __init__(
        self, message: str = "The PDF exceeds the configured size limit."
    ) -> None:
        """Create the safe upload-size response."""
        super().__init__(message)


class InvalidPdfUploadError(ApplicationError):
    """Raised when an uploaded file is not an accepted readable PDF."""

    code = "invalid_pdf"

    def __init__(self, code: str, message: str) -> None:
        """Preserve the existing validation code and safe message."""
        super().__init__(message, code=code)


class SourceConflictError(ApplicationError):
    """Raised when a source lifecycle operation conflicts with current state."""

    code = "source_conflict"

    def __init__(self, code: str, message: str) -> None:
        """Preserve the specific conflict code and safe message."""
        super().__init__(message, code=code)


class StorageUnavailableError(ApplicationError):
    """Raised when an object storage operation fails."""

    code = "storage_unavailable"

    def __init__(
        self, message: str = "The document could not be stored. Retry the upload."
    ) -> None:
        """Create a provider-independent storage response."""
        super().__init__(message)


class ProcessingFailedError(ApplicationError):
    """Raised when a source cannot be processed or a processing attempt is stale."""

    code = "processing_failed"

    def __init__(
        self,
        code: str,
        message: str,
        *,
        failure_category: FailureCategory = FailureCategory.DOCUMENT_PROCESSING_FAILURE,
        diagnostic_id: StructuredOutputDiagnostic | None = None,
    ) -> None:
        """Preserve the stable processing code and safe message."""
        super().__init__(message, code=code)
        self.failure_category = failure_category
        self.diagnostic_id = diagnostic_id


class SourceDeletionPendingError(ApplicationError):
    """Raised when source files need retryable object-storage cleanup."""

    code = "deletion_pending"

    def __init__(self, message: str) -> None:
        """Create the safe tombstone cleanup response."""
        super().__init__(message)


class ConversationNotFoundError(ApplicationError):
    """Raised when a conversation is missing or belongs to another account."""

    code = "conversation_not_found"

    def __init__(self) -> None:
        """Avoid disclosing whether a foreign conversation exists."""
        super().__init__("The conversation was not found.")


class TurnConflictError(ApplicationError):
    """Raised when turn sources or idempotency state are stale or conflicting."""

    code = "turn_conflict"

    def __init__(self, code: str, message: str) -> None:
        """Preserve one stable caller-safe conflict code and message."""
        super().__init__(message, code=code)


class InferenceContextTooLargeError(ApplicationError):
    """Raised when selected document evidence exceeds the configured prompt bound."""

    code = "context_too_large"

    def __init__(self) -> None:
        """Create a clear bounded-context response without provider details."""
        super().__init__("The selected documents exceed the configured context limit.")


class InferenceUnavailableError(ApplicationError):
    """Raised when inference fails without exposing a provider response."""

    code = "inference_unavailable"

    def __init__(
        self,
        failure_category: FailureCategory = (FailureCategory.PROVIDER_FAILURE),
    ) -> None:
        """Create a safe retryable provider error."""
        super().__init__("The answer could not be generated. Please retry.")
        self.failure_category = failure_category


class UnverifiableAnswerError(ApplicationError):
    """Raised when generated claims cite evidence outside the current turn."""

    code = "unverifiable_answer"

    def __init__(self) -> None:
        """Avoid returning any answer whose citation references failed validation."""
        super().__init__("The answer could not be verified. Please retry.")
