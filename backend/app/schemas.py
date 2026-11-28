from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class PageEvidence(BaseModel):
    model_config = ConfigDict(extra="forbid")

    page_number: int = Field(ge=1)
    normalized_text: str = Field(max_length=12_000)


class EvidenceItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1, max_length=80)
    kind: Literal["resume_fact", "job_requirement"]
    text: str = Field(min_length=1, max_length=2_000)
    excerpt: str = Field(min_length=1, max_length=1_200)
    page_number: int = Field(ge=1)


class JobRequirement(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1, max_length=80)
    text: str = Field(min_length=1, max_length=2_000)
    importance: Literal["mandatory", "preferred", "unspecified"]
    excerpt: str = Field(min_length=1, max_length=1_200)
    page_number: int = Field(ge=1)


class ProcessedDocumentV1(BaseModel):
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
        numbers = [page.page_number for page in pages]
        if len(numbers) != len(set(numbers)):
            raise ValueError("page numbers must be unique")
        return pages

    @model_validator(mode="after")
    def evidence_pages_are_present(self) -> ProcessedDocumentV1:
        page_numbers = {page.page_number for page in self.pages}
        if any(
            item.page_number not in page_numbers for item in self.evidence_items + self.requirements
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
    id: UUID
    source_id: UUID
    kind: str
    name: str
    version: int
    status: Literal[
        "uploading", "processing", "extracting", "ready", "failed", "deleted", "deletion_pending"
    ]
    page_count: int
    listed: bool
    created_at: datetime


class PreviewResponse(BaseModel):
    url: str
    expires_in: int
