# Copyright (C) 2026 Akash Srikanth
# SPDX-License-Identifier: AGPL-3.0-only
"""Pydantic schemas for processed evidence and source API responses."""

from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

MAX_SELECTED_JOB_DESCRIPTIONS = 40


class PageEvidence(BaseModel):
    """Normalized page text returned by document processing."""

    model_config = ConfigDict(extra="forbid")

    page_number: int = Field(ge=1)
    normalized_text: str = Field(max_length=12_000)


class EvidenceItem(BaseModel):
    """Resume fact or job requirement with page-level provenance."""

    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1, max_length=80)
    kind: Literal["resume_fact", "job_requirement"]
    text: str = Field(min_length=1, max_length=2_000)
    excerpt: str = Field(min_length=1, max_length=1_200)
    page_number: int = Field(ge=1)


class JobRequirement(BaseModel):
    """Job requirement whose importance is grounded in the posting wording."""

    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1, max_length=80)
    text: str = Field(min_length=1, max_length=2_000)
    importance: Literal["mandatory", "preferred", "unspecified"]
    excerpt: str = Field(min_length=1, max_length=1_200)
    page_number: int = Field(ge=1)


class ProcessedDocumentV1(BaseModel):
    """Versioned structured result accepted from the document processor."""

    model_config = ConfigDict(extra="forbid")

    schema_version: Literal["1"]
    document_kind: Literal["resume", "job_description"]
    page_count: int = Field(ge=1, le=100)
    pages: list[PageEvidence] = Field(min_length=1, max_length=100)
    evidence_items: list[EvidenceItem] = Field(max_length=300)
    requirements: list[JobRequirement] = Field(max_length=200)

    @field_validator("pages")
    @classmethod
    def pages_have_unique_numbers(cls, pages: list[PageEvidence]) -> list[PageEvidence]:
        """Reject duplicate page numbers before evidence is persisted."""
        numbers = [page.page_number for page in pages]
        if len(numbers) != len(set(numbers)):
            raise ValueError("page numbers must be unique")
        return pages

    @model_validator(mode="after")
    def evidence_pages_are_present(self) -> ProcessedDocumentV1:
        """Ensure evidence references returned pages and matches its document kind."""
        evidence_ids = [item.id for item in self.evidence_items + self.requirements]
        if len(evidence_ids) != len(set(evidence_ids)):
            raise ValueError("evidence IDs must be unique")
        page_numbers = {page.page_number for page in self.pages}
        if any(
            item.page_number not in page_numbers
            for item in self.evidence_items + self.requirements
        ):
            raise ValueError("evidence page must exist in pages")
        if self.document_kind == "resume" and self.requirements:
            raise ValueError("resume cannot contain job requirements")
        if self.document_kind == "job_description" and any(
            item.kind != "job_requirement" for item in self.evidence_items
        ):
            raise ValueError("job description evidence must be requirements")
        if self.document_kind == "resume" and any(
            item.kind != "resume_fact" for item in self.evidence_items
        ):
            raise ValueError("resume evidence must be resume facts")
        return self


class SourceVersionResponse(BaseModel):
    """Public source-version state returned to authenticated clients."""

    id: UUID
    source_id: UUID
    kind: str
    name: str
    version: int
    status: Literal[
        "uploading",
        "processing",
        "extracting",
        "ready",
        "failed",
        "deleted",
        "deletion_pending",
    ]
    page_count: int
    listed: bool
    created_at: datetime


class PreviewResponse(BaseModel):
    """Short-lived authorized URL for previewing a ready stored PDF."""

    url: str
    expires_in: int


class CreateConversationRequest(BaseModel):
    """Optional client-generated conversation ID for safe request retries."""

    model_config = ConfigDict(extra="forbid")

    id: UUID


class SendTurnApiRequest(BaseModel):
    """A question and its proposed current-turn source selection."""

    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    request_id: UUID = Field(alias="clientTurnId")
    question: str = Field(min_length=1, max_length=1500)
    resume_source_version_id: UUID = Field(alias="resumeSourceVersionId")
    job_description_source_version_ids: list[UUID] = Field(
        alias="jobDescriptionSourceVersionIds",
        max_length=MAX_SELECTED_JOB_DESCRIPTIONS,
    )

    @field_validator("question")
    @classmethod
    def question_is_not_blank(cls, question: str) -> str:
        """Reject whitespace-only prompts before database work begins."""
        if not question.strip():
            raise ValueError("question must contain text")
        return question.strip()


class EvidenceFindingDraft(BaseModel):
    """Model-created job criterion with IDs for current-turn evidence only."""

    model_config = ConfigDict(extra="forbid")

    criterion: str = Field(min_length=1, max_length=240)
    status: Literal["Matched", "Partial", "Not evidenced"]
    explanation: str = Field(min_length=1, max_length=1200)
    importance: Literal["mandatory", "preferred", "unspecified"] | None
    evidence_ids: list[str] = Field(max_length=8)


class RoleAssessmentDraft(BaseModel):
    """Structured assessment associated with one selected job version."""

    model_config = ConfigDict(extra="forbid")

    job_version_id: str
    findings: list[EvidenceFindingDraft] = Field(max_length=40)


class ConversationalAnswerDraft(BaseModel):
    """Structured answer before evidence IDs are resolved to public citations."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["fit", "comparison", "text"]
    grounding_basis: Literal["document_evidence", "general_guidance"]
    heading: str = Field(min_length=1, max_length=120)
    intro: str = Field(min_length=1, max_length=2000)
    assessments: list[RoleAssessmentDraft] = Field(
        max_length=MAX_SELECTED_JOB_DESCRIPTIONS
    )
    steps: list[str] = Field(max_length=12)
    evidence_ids: list[str] = Field(max_length=12)


class ConversationTurnResponse(BaseModel):
    """Persisted turn with citations and immutable version IDs for the UI."""

    model_config = ConfigDict(populate_by_name=True)

    request_id: UUID = Field(serialization_alias="clientTurnId")
    question: str
    answer: dict[str, object]
    source_version_ids: list[UUID] = Field(serialization_alias="sourceVersionIds")
    model: str | None
    input_tokens: int | None = Field(serialization_alias="inputTokens")
    output_tokens: int | None = Field(serialization_alias="outputTokens")
    cached_tokens: int | None = Field(serialization_alias="cachedTokens")
    latency_ms: int | None = Field(serialization_alias="latencyMs")


class ConversationResponse(BaseModel):
    """A conversation and its completed turns in sequence order."""

    model_config = ConfigDict(populate_by_name=True)

    id: UUID
    title: str
    turns: list[ConversationTurnResponse]


class ConversationSummaryResponse(BaseModel):
    """A history row without loading its turn contents."""

    id: UUID
    title: str


class WorkspaceResponse(BaseModel):
    """Authenticated workspace source versions and visible conversation history."""

    sources: list[SourceVersionResponse]
    conversations: list[ConversationSummaryResponse]
