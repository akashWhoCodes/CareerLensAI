# Copyright (C) 2026 Akash Srikanth
# SPDX-License-Identifier: AGPL-3.0-only
"""Grounding and citation boundary tests for generated conversational answers."""

from __future__ import annotations

import json
from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.errors import UnverifiableAnswerError
from app.schemas import (
    ConversationalAnswerDraft,
    EvidenceFindingDraft,
    RoleAssessmentDraft,
)
from app.services.conversations import _evidence_cost, _resolve_answer
from app.services.inference import EvidenceRecord


def evidence(
    item_id: str,
    source_version_id: object,
    source_kind: str,
    *,
    importance: str | None = None,
) -> EvidenceRecord:
    """Build one synthetic evidence record for a focused resolver check."""
    return EvidenceRecord(
        id=item_id,
        source_version_id=source_version_id,
        source_kind=source_kind,
        page_number=1,
        text="Built an accessible React interface.",
        excerpt="Built an accessible React interface.",
        importance=importance,
        verification_status="verified_text",
    )


def text_draft(*, basis: str, evidence_ids: list[str]) -> ConversationalAnswerDraft:
    """Create a synthetic text answer with an explicit grounding basis."""
    return ConversationalAnswerDraft(
        kind="text",
        grounding_basis=basis,
        heading="Guidance",
        intro="The answer uses the requested context.",
        assessments=[],
        steps=[],
        evidence_ids=evidence_ids,
    )


def test_document_specific_text_requires_current_evidence_ids() -> None:
    """Reject a document-specific answer that has no provenance references."""
    draft = text_draft(basis="document_evidence", evidence_ids=[])

    with pytest.raises(UnverifiableAnswerError):
        _resolve_answer(draft, [], [])


def test_general_guidance_can_be_returned_without_document_citations() -> None:
    """Allow general career advice without making it appear document-grounded."""
    draft = text_draft(basis="general_guidance", evidence_ids=[])

    answer = _resolve_answer(draft, [], [])

    assert answer["groundingBasis"] == "general_guidance"
    assert "citations" not in answer


def test_evidence_budget_counts_the_actual_list_separator() -> None:
    """Include comma and following space when estimating serialized evidence."""
    item = evidence("resume-budget", uuid4(), "resume")
    serialized = {
        "id": item.id,
        "source_version_id": str(item.source_version_id),
        "source_kind": item.source_kind,
        "page": item.page_number,
        "text": item.text,
        "excerpt": item.excerpt,
        "importance": item.importance,
        "verification_status": item.verification_status,
        "verification_reason": item.verification_reason,
    }

    assert _evidence_cost(item) == len(json.dumps(serialized, ensure_ascii=False)) + 2


def test_verified_excerpt_citation_reports_provenance_without_claiming_entailment() -> (
    None
):
    """Expose text-match status while keeping semantic support outside this check."""
    resume_id = uuid4()
    item = evidence("resume-quote", resume_id, "resume")
    draft = text_draft(basis="document_evidence", evidence_ids=[item.id])

    answer = _resolve_answer(draft, [item], [])

    assert answer["citations"] == [
        {
            "sourceId": str(resume_id),
            "page": 1,
            "verificationStatus": "verified_text",
            "verificationReason": None,
        }
    ]


def test_fabricated_and_out_of_turn_evidence_ids_are_rejected() -> None:
    """Reject fabricated IDs and IDs that are absent from the current turn."""
    resume_id = uuid4()
    current = evidence("resume-current", resume_id, "resume")
    for fabricated_id in ("invented-id", "prior-turn-job-id"):
        draft = text_draft(basis="document_evidence", evidence_ids=[fabricated_id])
        with pytest.raises(UnverifiableAnswerError):
            _resolve_answer(draft, [current], [])


def test_assessment_rejects_evidence_from_another_selected_job() -> None:
    """Keep each role finding scoped to its own selected job requirement."""
    resume_id, job_one_id, job_two_id = uuid4(), uuid4(), uuid4()
    resume = evidence("resume", resume_id, "resume")
    job_one = evidence("job-one", job_one_id, "job_description", importance="mandatory")
    job_two = evidence("job-two", job_two_id, "job_description", importance="mandatory")
    draft = ConversationalAnswerDraft(
        kind="fit",
        grounding_basis="document_evidence",
        heading="Role fit",
        intro="Assessment.",
        assessments=[
            RoleAssessmentDraft(
                job_version_id=str(job_one_id),
                findings=[
                    EvidenceFindingDraft(
                        criterion="Build accessible interfaces",
                        status="Matched",
                        importance="mandatory",
                        explanation="Supported by this evidence.",
                        evidence_ids=[resume.id, job_two.id],
                    )
                ],
            )
        ],
        steps=[],
        evidence_ids=[],
    )

    with pytest.raises(UnverifiableAnswerError):
        _resolve_answer(draft, [resume, job_one, job_two], [job_one_id])


def test_comparison_rejects_evidence_from_a_different_selected_job() -> None:
    """Accept correctly scoped comparison citations and reject a cross-job ID."""
    resume_id, job_one_id, job_two_id = uuid4(), uuid4(), uuid4()
    resume = evidence("resume", resume_id, "resume")
    job_one = evidence("job-one", job_one_id, "job_description", importance="mandatory")
    job_two = evidence("job-two", job_two_id, "job_description", importance="mandatory")
    draft = ConversationalAnswerDraft(
        kind="comparison",
        grounding_basis="document_evidence",
        heading="Role comparison",
        intro="Compare the synthetic roles.",
        assessments=[
            RoleAssessmentDraft(
                job_version_id=str(job_one_id),
                findings=[
                    EvidenceFindingDraft(
                        criterion="Build accessible interfaces",
                        status="Matched",
                        importance="mandatory",
                        explanation="This finding cites its own selected role.",
                        evidence_ids=[resume.id, job_one.id],
                    )
                ],
            ),
            RoleAssessmentDraft(
                job_version_id=str(job_two_id),
                findings=[
                    EvidenceFindingDraft(
                        criterion="Build accessible interfaces",
                        status="Matched",
                        importance="mandatory",
                        explanation="This finding cites its own selected role.",
                        evidence_ids=[resume.id, job_two.id],
                    )
                ],
            ),
        ],
        steps=[],
        evidence_ids=[],
    )

    resolved = _resolve_answer(
        draft,
        [resume, job_one, job_two],
        [job_one_id, job_two_id],
    )
    assert resolved["kind"] == "comparison"

    draft.assessments[0].findings[0].evidence_ids = [resume.id, job_two.id]
    with pytest.raises(UnverifiableAnswerError):
        _resolve_answer(
            draft,
            [resume, job_one, job_two],
            [job_one_id, job_two_id],
        )


def test_fit_finding_requires_its_selected_job_requirement_reference() -> None:
    """Reject a fit finding supported only by candidate evidence."""
    resume_id, job_id = uuid4(), uuid4()
    resume = evidence("resume", resume_id, "resume")
    job = evidence("job", job_id, "job_description", importance="mandatory")
    draft = ConversationalAnswerDraft(
        kind="fit",
        grounding_basis="document_evidence",
        heading="Role fit",
        intro="Assessment.",
        assessments=[
            RoleAssessmentDraft(
                job_version_id=str(job_id),
                findings=[
                    EvidenceFindingDraft(
                        criterion="Build accessible interfaces",
                        status="Matched",
                        importance="mandatory",
                        explanation="Supported by the resume.",
                        evidence_ids=[resume.id],
                    )
                ],
            )
        ],
        steps=[],
        evidence_ids=[],
    )

    with pytest.raises(UnverifiableAnswerError):
        _resolve_answer(draft, [resume, job], [job_id])


def test_not_evidenced_finding_cannot_cite_resume_support() -> None:
    """Reject a gap finding whose citation set includes resume evidence."""
    resume_id, job_id = uuid4(), uuid4()
    resume = evidence("resume", resume_id, "resume")
    job = evidence("job", job_id, "job_description", importance="preferred")
    draft = ConversationalAnswerDraft(
        kind="fit",
        grounding_basis="document_evidence",
        heading="Role fit",
        intro="Assessment.",
        assessments=[
            RoleAssessmentDraft(
                job_version_id=str(job_id),
                findings=[
                    EvidenceFindingDraft(
                        criterion="Build accessible interfaces",
                        status="Not evidenced",
                        importance="preferred",
                        explanation="No resume evidence was found.",
                        evidence_ids=[resume.id, job.id],
                    )
                ],
            )
        ],
        steps=[],
        evidence_ids=[],
    )

    with pytest.raises(UnverifiableAnswerError):
        _resolve_answer(draft, [resume, job], [job_id])


def test_grounding_basis_is_required_for_all_answer_kinds() -> None:
    """Fail closed when model output omits its document or general basis."""
    with pytest.raises(ValidationError):
        ConversationalAnswerDraft.model_validate(
            {
                "kind": "text",
                "heading": "Guidance",
                "intro": "Advice.",
                "assessments": [],
                "steps": [],
                "evidence_ids": [],
            }
        )
