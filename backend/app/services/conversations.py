# Copyright (C) 2026 Akash Srikanth
# SPDX-License-Identifier: AGPL-3.0-only
"""Owner-scoped conversation and immutable inference turn operations."""

from __future__ import annotations

import json
import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.auth import Principal
from app.errors import (
    ConversationNotFoundError,
    InferenceContextTooLargeError,
    InferenceUnavailableError,
    TurnConflictError,
    UnverifiableAnswerError,
)
from app.models import (
    Conversation,
    DocumentVersion,
    Source,
    Turn,
    TurnSource,
    Workspace,
    utcnow,
)
from app.schemas import (
    ConversationalAnswerDraft,
    ConversationResponse,
    ConversationSummaryResponse,
    ConversationTurnResponse,
    ProcessedDocumentV1,
    SendTurnApiRequest,
    WorkspaceResponse,
)
from app.services.inference import (
    SYSTEM_INSTRUCTIONS,
    ConversationInference,
    EvidenceRecord,
    InferenceError,
    InferenceRequest,
    InferenceResult,
    PriorTurnContext,
)
from app.settings import Settings

MAX_HISTORY_TURNS = 4
MAX_HISTORY_QUESTION_CHARS = 500
MAX_HISTORY_ANSWER_CHARS = 400
_WORD_PATTERN = re.compile(r"[a-z0-9+#.]{2,}")
_STOP_WORDS = {
    "about",
    "after",
    "and",
    "are",
    "can",
    "could",
    "does",
    "for",
    "from",
    "have",
    "how",
    "into",
    "job",
    "jobs",
    "look",
    "make",
    "more",
    "please",
    "role",
    "should",
    "that",
    "the",
    "their",
    "them",
    "this",
    "what",
    "when",
    "which",
    "with",
    "would",
    "your",
}


@dataclass(frozen=True)
class _PreparedTurn:
    """Turn state committed before any call to the inference provider."""

    conversation_id: UUID
    turn_id: UUID
    attempt_id: UUID
    inference_request: InferenceRequest
    selected_version_ids: tuple[UUID, ...]
    selected_job_ids: tuple[UUID, ...]


async def _workspace_for_owner(
    session: AsyncSession, principal: Principal, *, create: bool
) -> Workspace | None:
    """Find or create the one workspace that belongs to this verified subject."""
    workspace = await session.scalar(
        select(Workspace)
        .where(Workspace.owner_user_id == principal.user_id)
        .with_for_update()
    )
    if workspace is None and create:
        workspace = Workspace(owner_user_id=principal.user_id)
        try:
            async with session.begin_nested():
                session.add(workspace)
                await session.flush()
        except IntegrityError:
            workspace = await session.scalar(
                select(Workspace).where(Workspace.owner_user_id == principal.user_id)
            )
            if workspace is None:
                raise
    return workspace


async def create_conversation(
    session: AsyncSession, principal: Principal, conversation_id: UUID
) -> ConversationResponse:
    """Create an empty conversation or return an owned retry of the same ID."""
    async with session.begin():
        workspace = await _workspace_for_owner(session, principal, create=True)
        if workspace is None:
            raise RuntimeError("Workspace creation failed")
        existing = await session.get(Conversation, conversation_id)
        if existing is not None:
            if existing.workspace_id != workspace.id:
                raise ConversationNotFoundError()
            return ConversationResponse(id=existing.id, title=existing.title, turns=[])
        conversation = Conversation(id=conversation_id, workspace_id=workspace.id)
        session.add(conversation)
    return ConversationResponse(id=conversation_id, title="New conversation", turns=[])


async def list_conversations(
    session: AsyncSession, principal: Principal
) -> list[ConversationSummaryResponse]:
    """List only conversations with at least one completed turn for this owner."""
    rows = await session.execute(
        select(Conversation)
        .join(Workspace, Conversation.workspace_id == Workspace.id)
        .where(
            Workspace.owner_user_id == principal.user_id,
            select(Turn.id)
            .where(
                Turn.conversation_id == Conversation.id,
                Turn.status == "completed",
            )
            .exists(),
        )
        .order_by(Conversation.updated_at.desc(), Conversation.id)
    )
    return [
        ConversationSummaryResponse(id=row.id, title=row.title)
        for row in rows.scalars()
    ]


async def workspace_snapshot(
    session: AsyncSession, principal: Principal
) -> WorkspaceResponse:
    """Load source versions and conversation summaries for the live workspace."""
    from app.services import sources as source_service

    source_versions = await source_service.list_source_versions(session, principal)
    conversations = await list_conversations(session, principal)
    return WorkspaceResponse(sources=source_versions, conversations=conversations)


async def get_conversation(
    session: AsyncSession, principal: Principal, conversation_id: UUID
) -> ConversationResponse:
    """Return an owned conversation with completed turns and ordered snapshots."""
    conversation = await session.scalar(
        select(Conversation)
        .join(Workspace, Conversation.workspace_id == Workspace.id)
        .where(
            Conversation.id == conversation_id,
            Workspace.owner_user_id == principal.user_id,
        )
    )
    if conversation is None:
        raise ConversationNotFoundError()
    turns = await session.scalars(
        select(Turn)
        .options(selectinload(Turn.sources))
        .where(
            Turn.conversation_id == conversation_id,
            Turn.status == "completed",
        )
        .order_by(Turn.sequence)
    )
    return _conversation_response(conversation, list(turns))


def _conversation_response(
    conversation: Conversation, turns: Sequence[Turn]
) -> ConversationResponse:
    """Map loaded ORM rows to the stable frontend conversation shape."""
    completed = []
    for turn in turns:
        if turn.answer is None:
            continue
        source_rows = sorted(turn.sources, key=lambda row: row.position)
        completed.append(
            ConversationTurnResponse(
                request_id=turn.request_id,
                question=turn.question,
                answer=turn.answer,
                source_version_ids=[row.document_version_id for row in source_rows],
                model=turn.model,
                input_tokens=turn.input_tokens,
                output_tokens=turn.output_tokens,
                cached_tokens=turn.cached_tokens,
                latency_ms=turn.latency_ms,
            )
        )
    return ConversationResponse(
        id=conversation.id, title=conversation.title, turns=completed
    )


async def send_turn(
    session: AsyncSession,
    principal: Principal,
    inference: ConversationInference,
    settings: Settings,
    conversation_id: UUID,
    request: SendTurnApiRequest,
) -> ConversationResponse:
    """Commit a turn snapshot, run inference outside the transaction, and save it."""
    prepared = await _claim_turn(session, principal, settings, conversation_id, request)
    if prepared is None:
        return await get_conversation(session, principal, conversation_id)
    try:
        result = await inference.answer(prepared.inference_request)
        answer = _resolve_answer(
            result.answer,
            prepared.inference_request.evidence,
            prepared.selected_job_ids,
        )
    except UnverifiableAnswerError:
        await _fail_turn(session, prepared, "unverifiable_answer")
        raise
    except InferenceError as error:
        await _fail_turn(session, prepared, "inference_unavailable")
        raise InferenceUnavailableError(error.failure_category) from error
    await _complete_turn(session, prepared, answer, result)
    return await get_conversation(session, principal, conversation_id)


async def _claim_turn(
    session: AsyncSession,
    principal: Principal,
    settings: Settings,
    conversation_id: UUID,
    request: SendTurnApiRequest,
) -> _PreparedTurn | None:
    """Validate exact owner/source selection and commit an immutable turn snapshot."""
    job_ids = request.job_description_source_version_ids
    if len(job_ids) != len(set(job_ids)):
        raise TurnConflictError(
            "invalid_source_selection", "Choose each job description only once."
        )
    if (
        len(job_ids) * 256 + len(request.question) + len(SYSTEM_INSTRUCTIONS)
        > settings.max_inference_context_chars
    ):
        raise InferenceContextTooLargeError()

    async with session.begin():
        conversation = await session.scalar(
            select(Conversation)
            .join(Workspace, Conversation.workspace_id == Workspace.id)
            .where(
                Conversation.id == conversation_id,
                Workspace.owner_user_id == principal.user_id,
            )
            .with_for_update(of=Conversation)
        )
        if conversation is None:
            raise ConversationNotFoundError()

        existing = await session.scalar(
            select(Turn)
            .where(
                Turn.conversation_id == conversation_id,
                Turn.request_id == request.request_id,
            )
            .with_for_update()
        )
        if existing is not None:
            snapshot_rows = await session.scalars(
                select(TurnSource)
                .where(TurnSource.turn_id == existing.id)
                .order_by(TurnSource.position)
            )
            snapshot = list(snapshot_rows)
            snapshot_ids = tuple(row.document_version_id for row in snapshot)
            requested_ids = (request.resume_source_version_id, *job_ids)
            if (
                existing.question != request.question
                or snapshot_ids != requested_ids
                or not snapshot
                or snapshot[0].source_kind != "resume"
            ):
                raise TurnConflictError(
                    "idempotency_conflict",
                    "This request ID is already tied to a different turn.",
                )
            if existing.status == "completed":
                return None
            now = utcnow()
            started_at = existing.processing_started_at
            if started_at is not None and started_at.tzinfo is None:
                started_at = started_at.replace(tzinfo=UTC)
            if (
                existing.status == "processing"
                and started_at is not None
                and now - started_at
                < timedelta(seconds=settings.processing_lease_seconds)
            ):
                raise TurnConflictError(
                    "turn_in_progress", "This question is still being answered."
                )
            processing_turns = await session.scalars(
                select(Turn)
                .where(
                    Turn.conversation_id == conversation_id,
                    Turn.status == "processing",
                    Turn.id != existing.id,
                )
                .with_for_update()
            )
            for active_turn in processing_turns:
                active_started = active_turn.processing_started_at
                if active_started is not None and active_started.tzinfo is None:
                    active_started = active_started.replace(tzinfo=UTC)
                if active_started is not None and now - active_started < timedelta(
                    seconds=settings.processing_lease_seconds
                ):
                    raise TurnConflictError(
                        "turn_in_progress",
                        "Another question is still being answered. Retry shortly.",
                    )
                active_turn.status = "failed"
                active_turn.error_code = "processing_lease_expired"
                active_turn.processing_attempt_id = None
                active_turn.processing_started_at = None
            versions = await _validate_current_sources(
                session,
                principal,
                request.resume_source_version_id,
                job_ids,
            )
            attempt_id = uuid4()
            existing.status = "processing"
            existing.error_code = None
            existing.processing_attempt_id = attempt_id
            existing.processing_started_at = now
            inference_request = await _make_inference_request(
                session,
                settings,
                conversation_id,
                request.question,
                versions,
            )
            return _PreparedTurn(
                conversation_id=conversation_id,
                turn_id=existing.id,
                attempt_id=attempt_id,
                inference_request=inference_request,
                selected_version_ids=snapshot_ids,
                selected_job_ids=tuple(job_ids),
            )

        processing_turns = await session.scalars(
            select(Turn)
            .where(
                Turn.conversation_id == conversation_id,
                Turn.status == "processing",
            )
            .with_for_update()
        )
        now = utcnow()
        for active_turn in processing_turns:
            started_at = active_turn.processing_started_at
            if started_at is not None and started_at.tzinfo is None:
                started_at = started_at.replace(tzinfo=UTC)
            if started_at is not None and now - started_at < timedelta(
                seconds=settings.processing_lease_seconds
            ):
                raise TurnConflictError(
                    "turn_in_progress",
                    "Another question is still being answered. Retry shortly.",
                )
            active_turn.status = "failed"
            active_turn.error_code = "processing_lease_expired"
            active_turn.processing_attempt_id = None
            active_turn.processing_started_at = None

        versions = await _validate_current_sources(
            session,
            principal,
            request.resume_source_version_id,
            job_ids,
        )
        sequence = (
            int(
                await session.scalar(
                    select(func.coalesce(func.max(Turn.sequence), 0)).where(
                        Turn.conversation_id == conversation_id
                    )
                )
                or 0
            )
            + 1
        )
        attempt_id = uuid4()
        turn = Turn(
            conversation_id=conversation_id,
            request_id=request.request_id,
            sequence=sequence,
            question=request.question,
            status="processing",
            processing_attempt_id=attempt_id,
            processing_started_at=now,
        )
        session.add(turn)
        await session.flush()
        version_ids = (request.resume_source_version_id, *job_ids)
        session.add_all(
            TurnSource(
                turn_id=turn.id,
                document_version_id=version_id,
                source_kind="resume" if position == 0 else "job_description",
                position=position,
            )
            for position, version_id in enumerate(version_ids)
        )
        inference_request = await _make_inference_request(
            session, settings, conversation_id, request.question, versions
        )
        return _PreparedTurn(
            conversation_id=conversation_id,
            turn_id=turn.id,
            attempt_id=attempt_id,
            inference_request=inference_request,
            selected_version_ids=version_ids,
            selected_job_ids=tuple(job_ids),
        )


async def _validate_current_sources(
    session: AsyncSession,
    principal: Principal,
    resume_version_id: UUID,
    job_ids: Sequence[UUID],
) -> list[DocumentVersion]:
    """Resolve only the owner's current ready resume and selected ready jobs."""
    active_resume = await session.scalar(
        select(DocumentVersion)
        .join(Source, DocumentVersion.source_id == Source.id)
        .join(Workspace, Source.workspace_id == Workspace.id)
        .where(
            Workspace.owner_user_id == principal.user_id,
            Source.kind == "resume",
            Source.deleted_at.is_(None),
            DocumentVersion.status == "ready",
            DocumentVersion.is_active.is_(True),
        )
        .with_for_update(of=DocumentVersion)
    )
    if active_resume is None:
        raise TurnConflictError(
            "active_resume_required",
            "Add and wait for a ready active resume before asking a question.",
        )
    if active_resume.id != resume_version_id:
        raise TurnConflictError(
            "stale_resume", "The active resume changed. Review Sources and retry."
        )

    jobs_by_id: dict[UUID, DocumentVersion] = {}
    if job_ids:
        selected = await session.scalars(
            select(DocumentVersion)
            .join(Source, DocumentVersion.source_id == Source.id)
            .join(Workspace, Source.workspace_id == Workspace.id)
            .where(
                DocumentVersion.id.in_(job_ids),
                Workspace.owner_user_id == principal.user_id,
                Source.kind == "job_description",
                Source.deleted_at.is_(None),
                DocumentVersion.status == "ready",
                DocumentVersion.is_active.is_(True),
            )
            .with_for_update(of=DocumentVersion)
        )
        jobs_by_id.update({version.id: version for version in selected})
    if len(jobs_by_id) != len(job_ids):
        raise TurnConflictError(
            "stale_job_selection",
            "One or more selected job descriptions are unavailable. Review Sources.",
        )
    return [active_resume, *(jobs_by_id[version_id] for version_id in job_ids)]


async def _make_inference_request(
    session: AsyncSession,
    settings: Settings,
    conversation_id: UUID,
    question: str,
    versions: Sequence[DocumentVersion],
) -> InferenceRequest:
    """Collect bounded source evidence and history without promoting old answers."""
    previous_turns = await session.scalars(
        select(Turn)
        .where(
            Turn.conversation_id == conversation_id,
            Turn.status == "completed",
        )
        .order_by(Turn.sequence.desc())
        .limit(MAX_HISTORY_TURNS)
    )
    history: list[PriorTurnContext] = []
    for turn in reversed(list(previous_turns)):
        answer = turn.answer or {}
        heading = str(answer.get("heading", ""))[:120]
        intro = str(answer.get("intro", ""))[:MAX_HISTORY_ANSWER_CHARS]
        history.append(
            PriorTurnContext(
                question=turn.question[:MAX_HISTORY_QUESTION_CHARS],
                assistant_summary=f"{heading}: {intro}".strip(": "),
            )
        )

    candidates_by_source = [_source_evidence(version) for version in versions]
    terms = {
        word
        for word in _WORD_PATTERN.findall(question.casefold())
        if word not in _STOP_WORDS
    }
    ranked_by_source = []
    for items in candidates_by_source:
        normalized = {
            item.id: f"{item.text} {item.excerpt}".casefold() for item in items
        }
        ranked_by_source.append(
            sorted(
                items,
                key=lambda item: (
                    -sum(term in normalized[item.id] for term in terms),
                    item.page_number,
                    item.id,
                ),
            )
        )
    history_payload = [
        {
            "question": item.question,
            "prior_assistant_summary_context_only": item.assistant_summary,
        }
        for item in history
    ]
    base_context = {
        "question": question,
        "current_evidence": [],
        "prior_history_context_only": history_payload,
    }
    base_size = (
        len(SYSTEM_INSTRUCTIONS)
        + len(json.dumps(base_context, ensure_ascii=False))
        + 256
    )
    budget = settings.max_inference_context_chars - base_size
    if budget < 0:
        raise InferenceContextTooLargeError()

    selected_by_source: list[list[EvidenceRecord]] = [[] for _ in ranked_by_source]
    consumed = 0
    # Keep at least one item from each source when that source has evidence.
    for source_index, ranked in enumerate(ranked_by_source):
        if ranked:
            cost = _evidence_cost(ranked[0])
            if cost > budget - consumed:
                raise InferenceContextTooLargeError()
            selected_by_source[source_index].append(ranked[0])
            consumed += cost

    positions = [1 if ranked else 0 for ranked in ranked_by_source]
    while True:
        changed = False
        for source_index, ranked in enumerate(ranked_by_source):
            position = positions[source_index]
            if position >= len(ranked):
                continue
            item = ranked[position]
            positions[source_index] += 1
            cost = _evidence_cost(item)
            if cost <= budget - consumed:
                selected_by_source[source_index].append(item)
                consumed += cost
                changed = True
        if not changed:
            break
    evidence = tuple(
        item for source_items in selected_by_source for item in source_items
    )
    return InferenceRequest(
        question=question, evidence=evidence, history=tuple(history)
    )


def _source_evidence(version: DocumentVersion) -> list[EvidenceRecord]:
    """Convert normalized stored content to version-qualified evidence IDs."""
    try:
        stored_document = version.processed_document
        verification_value = (
            stored_document.get("evidence_verification", {})
            if isinstance(stored_document, dict)
            else {}
        )
        verification = (
            verification_value if isinstance(verification_value, dict) else {}
        )
        processed = ProcessedDocumentV1.model_validate(
            {
                key: value
                for key, value in stored_document.items()
                if key != "evidence_verification"
            }
            if isinstance(stored_document, dict)
            else stored_document
        )
    except (ValidationError, TypeError) as error:
        raise TurnConflictError(
            "source_unavailable", "A selected source has no usable processed evidence."
        ) from error

    if processed.document_kind == "resume":
        items = [
            (item.id, item.text, item.excerpt, item.page_number, None)
            for item in processed.evidence_items
        ]
    elif processed.requirements:
        items = [
            (
                item.id,
                item.text,
                item.excerpt,
                item.page_number,
                item.importance,
            )
            for item in processed.requirements
        ]
    else:
        items = [
            (item.id, item.text, item.excerpt, item.page_number, None)
            for item in processed.evidence_items
        ]
    if not items:
        items = [
            (
                f"page-{page.page_number}",
                page.normalized_text[:1500],
                page.normalized_text[:800],
                page.page_number,
                None,
            )
            for page in processed.pages
            if page.normalized_text.strip()
        ]
    kind = processed.document_kind
    raw_item_statuses = verification.get("items", {})
    item_statuses = raw_item_statuses if isinstance(raw_item_statuses, dict) else {}
    raw_item_reasons = verification.get("reasons", {})
    item_reasons = raw_item_reasons if isinstance(raw_item_reasons, dict) else {}
    return [
        EvidenceRecord(
            id=f"{version.id}:{item_id}",
            source_version_id=version.id,
            source_kind=kind,
            page_number=page,
            text=text[:1500],
            excerpt=excerpt[:800],
            importance=importance,
            verification_status=(
                "verified_text"
                if item_statuses.get(item_id) == "verified_text"
                else "unverified"
            ),
            verification_reason=item_reasons.get(item_id) or "not_checked",
        )
        for item_id, text, excerpt, page, importance in items
    ]


def _evidence_cost(item: EvidenceRecord) -> int:
    """Estimate serialized evidence characters, including JSON key overhead."""
    return (
        len(
            json.dumps(
                {
                    "id": item.id,
                    "source_version_id": str(item.source_version_id),
                    "source_kind": item.source_kind,
                    "page": item.page_number,
                    "text": item.text,
                    "excerpt": item.excerpt,
                    "importance": item.importance,
                    "verification_status": item.verification_status,
                    "verification_reason": item.verification_reason,
                },
                ensure_ascii=False,
            )
        )
        + 2
    )


def _resolve_answer(
    draft: ConversationalAnswerDraft,
    evidence: Sequence[EvidenceRecord],
    selected_job_ids: Sequence[UUID],
) -> dict[str, Any]:
    """Reject foreign/fabricated evidence IDs and map valid IDs to UI citations."""
    by_id = {item.id: item for item in evidence}
    resume_ids = {item.id for item in evidence if item.source_kind == "resume"}
    job_ids_by_version: dict[UUID, set[str]] = {}
    for item in evidence:
        if item.source_kind == "job_description":
            job_ids_by_version.setdefault(item.source_version_id, set()).add(item.id)

    def citations(ids: Sequence[str]) -> list[dict[str, Any]]:
        if len(ids) != len(set(ids)) or any(item_id not in by_id for item_id in ids):
            raise UnverifiableAnswerError()
        citation_indexes: dict[tuple[str, int], int] = {}
        resolved: list[dict[str, Any]] = []
        for item_id in ids:
            item = by_id[item_id]
            citation = (str(item.source_version_id), item.page_number)
            existing_index = citation_indexes.get(citation)
            if existing_index is None:
                citation_indexes[citation] = len(resolved)
                resolved.append(
                    {
                        "sourceId": citation[0],
                        "page": citation[1],
                        "verificationStatus": item.verification_status,
                        "verificationReason": item.verification_reason,
                    }
                )
            elif item.verification_status == "unverified":
                resolved[existing_index]["verificationStatus"] = "unverified"
                resolved[existing_index]["verificationReason"] = (
                    item.verification_reason
                )
        return resolved

    if draft.kind == "text":
        if (
            draft.assessments
            or (draft.grounding_basis == "document_evidence" and not draft.evidence_ids)
            or (draft.grounding_basis == "general_guidance" and draft.evidence_ids)
        ):
            raise UnverifiableAnswerError()
        answer: dict[str, Any] = {
            "kind": "text",
            "groundingBasis": draft.grounding_basis,
            "heading": draft.heading,
            "intro": draft.intro,
        }
        if draft.steps:
            answer["steps"] = draft.steps
        resolved = citations(draft.evidence_ids)
        if resolved:
            answer["citations"] = resolved
        return answer

    if (
        draft.grounding_basis != "document_evidence"
        or draft.evidence_ids
        or not selected_job_ids
    ):
        raise UnverifiableAnswerError()
    if draft.kind == "fit" and len(selected_job_ids) != 1:
        raise UnverifiableAnswerError()
    if draft.kind == "comparison" and len(selected_job_ids) < 2:
        raise UnverifiableAnswerError()
    try:
        assessment_ids = [
            UUID(assessment.job_version_id) for assessment in draft.assessments
        ]
    except ValueError as error:
        raise UnverifiableAnswerError() from error
    if len(assessment_ids) != len(set(assessment_ids)) or set(assessment_ids) != set(
        selected_job_ids
    ):
        raise UnverifiableAnswerError()

    resolved_assessments = []
    for assessment in draft.assessments:
        job_version_id = UUID(assessment.job_version_id)
        job_evidence_ids = job_ids_by_version.get(job_version_id, set())
        resolved_findings = []
        for finding in assessment.findings:
            if not finding.evidence_ids:
                raise UnverifiableAnswerError()
            ids = set(finding.evidence_ids)
            if not ids.issubset(resume_ids | job_evidence_ids):
                raise UnverifiableAnswerError()
            has_resume_evidence = bool(ids & resume_ids)
            selected_job_evidence_ids = ids & job_evidence_ids
            if len(selected_job_evidence_ids) != 1:
                raise UnverifiableAnswerError()
            job_evidence = by_id[next(iter(selected_job_evidence_ids))]
            if finding.status in {"Matched", "Partial"} and not has_resume_evidence:
                raise UnverifiableAnswerError()
            if finding.status == "Not evidenced" and has_resume_evidence:
                raise UnverifiableAnswerError()
            if finding.importance != job_evidence.importance:
                raise UnverifiableAnswerError()
            resolved_findings.append(
                {
                    "criterion": finding.criterion,
                    "status": finding.status,
                    "explanation": finding.explanation,
                    "importance": finding.importance,
                    "citations": citations(finding.evidence_ids),
                }
            )
        resolved_assessments.append(
            {
                "jobVersionId": str(job_version_id),
                "findings": resolved_findings,
            }
        )
    answer = {
        "kind": draft.kind,
        "groundingBasis": "document_evidence",
        "heading": draft.heading,
        "intro": draft.intro,
    }
    if draft.kind == "fit":
        answer["assessment"] = resolved_assessments[0]
    else:
        answer["assessments"] = resolved_assessments
    return answer


async def _fail_turn(
    session: AsyncSession, prepared: _PreparedTurn, error_code: str
) -> None:
    """Record a safe failed state only if this request still owns the lease."""
    async with session.begin():
        turn = await session.scalar(
            select(Turn).where(Turn.id == prepared.turn_id).with_for_update()
        )
        if (
            turn is not None
            and turn.status == "processing"
            and turn.processing_attempt_id == prepared.attempt_id
        ):
            turn.status = "failed"
            turn.error_code = error_code
            turn.processing_attempt_id = None
            turn.processing_started_at = None


async def _complete_turn(
    session: AsyncSession,
    prepared: _PreparedTurn,
    answer: dict[str, Any],
    result: InferenceResult,
) -> None:
    """Persist validated answer and observed provider metadata in a short commit."""
    async with session.begin():
        turn = await session.scalar(
            select(Turn).where(Turn.id == prepared.turn_id).with_for_update()
        )
        if (
            turn is None
            or turn.status != "processing"
            or turn.processing_attempt_id != prepared.attempt_id
        ):
            raise TurnConflictError(
                "turn_reclaimed", "This question was retried. Refresh the conversation."
            )
        turn.answer = answer
        turn.status = "completed"
        turn.model = result.model
        turn.provider_request_id = result.provider_request_id
        turn.input_tokens = result.input_tokens
        turn.output_tokens = result.output_tokens
        turn.cached_tokens = result.cached_tokens
        turn.latency_ms = result.latency_ms
        turn.error_code = None
        turn.processing_attempt_id = None
        turn.processing_started_at = None
        turn.completed_at = utcnow()
        conversation = await session.get(Conversation, prepared.conversation_id)
        if conversation is not None:
            if conversation.title == "New conversation":
                conversation.title = prepared.inference_request.question[:180]
            conversation.updated_at = datetime.now(UTC)
