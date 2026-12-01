# Copyright (C) 2026 Akash Srikanth
# SPDX-License-Identifier: AGPL-3.0-only
"""Database-backed source lifecycle operations and provider orchestration."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import Principal
from app.errors import (
    FailureCategory,
    InvalidPdfUploadError,
    ProcessingFailedError,
    SourceConflictError,
    SourceDeletionPendingError,
    SourceNotFoundError,
    StorageUnavailableError,
    UploadTooLargeError,
)
from app.models import DocumentVersion, Source, SourceKind, TurnSource, Workspace
from app.pdf_validation import (
    PdfInspection,
    PdfValidationError,
    excerpt_matches_page_text,
    extract_pdf_page_texts,
    inspect_pdf,
)
from app.schemas import PreviewResponse, ProcessedDocumentV1, SourceVersionResponse
from app.services.processor import DocumentProcessor, ProcessorError
from app.services.storage import DocumentStorage, StorageError
from app.settings import Settings


@dataclass(frozen=True)
class ProcessingClaim:
    """Immutable token for the specific processing attempt allowed to finish."""

    version_id: UUID
    source_id: UUID
    attempt_id: UUID
    object_key: str
    kind: SourceKind
    page_count: int


def response_for(version: DocumentVersion, source: Source) -> SourceVersionResponse:
    """Map persisted source state to the stable public response shape."""
    listed = source.deleted_at is None and (
        version.is_active
        or version.status in {"uploading", "processing", "extracting", "failed"}
        if source.kind == "resume"
        else version.status not in {"deleted", "deletion_pending"}
    )
    return SourceVersionResponse(
        id=version.id,
        source_id=source.id,
        kind=source.kind,
        name=version.filename,
        version=version.version,
        status=version.status,
        page_count=version.page_count,
        listed=listed,
        created_at=version.created_at,
    )


async def get_source_for_owner(
    session: AsyncSession,
    version_id: UUID,
    principal: Principal,
    *,
    include_deleted: bool = False,
) -> tuple[DocumentVersion, Source]:
    """Load one owned version and its source without disclosing foreign IDs.

    Args:
        session: Request-scoped database session.
        version_id: Requested immutable version ID.
        principal: Identity derived from the verified bearer token.
        include_deleted: Whether a cleanup operation may load tombstones.

    Returns:
        The document version and logical source row.

    Raises:
        SourceNotFoundError: If the version is missing, foreign, or deleted.
    """
    statement = (
        select(DocumentVersion, Source)
        .join(Source, DocumentVersion.source_id == Source.id)
        .join(Workspace, Source.workspace_id == Workspace.id)
        .where(
            DocumentVersion.id == version_id,
            Workspace.owner_user_id == principal.user_id,
        )
    )
    if not include_deleted:
        statement = statement.where(Source.deleted_at.is_(None))
    row = (await session.execute(statement)).one_or_none()
    if row is None:
        raise SourceNotFoundError()
    return (row[0], row[1])


async def create_source_version(
    session: AsyncSession,
    principal: Principal,
    *,
    kind: SourceKind,
    filename: str,
    inspection: PdfInspection,
    replace_active_resume: bool,
) -> tuple[DocumentVersion, Source, str]:
    """Lock the workspace/source and persist a new immutable uploading version.

    The transaction ends before the caller performs the object-storage upload.
    """
    for attempt in range(2):
        try:
            async with session.begin():
                workspace = await session.scalar(
                    select(Workspace)
                    .where(Workspace.owner_user_id == principal.user_id)
                    .with_for_update()
                )
                if workspace is None:
                    workspace = Workspace(owner_user_id=principal.user_id)
                    session.add(workspace)
                    await session.flush()
                if kind == "resume":
                    source = await session.scalar(
                        select(Source)
                        .where(
                            Source.workspace_id == workspace.id,
                            Source.kind == "resume",
                            Source.deleted_at.is_(None),
                        )
                        .with_for_update()
                    )
                    if source is not None:
                        active = await session.scalar(
                            select(DocumentVersion).where(
                                DocumentVersion.source_id == source.id,
                                DocumentVersion.is_active.is_(True),
                                DocumentVersion.status == "ready",
                            )
                        )
                        pending = await session.scalar(
                            select(DocumentVersion).where(
                                DocumentVersion.source_id == source.id,
                                DocumentVersion.status.in_(
                                    [
                                        "uploading",
                                        "processing",
                                        "extracting",
                                        "deletion_pending",
                                    ]
                                ),
                            )
                        )
                        if pending is not None:
                            raise SourceConflictError(
                                "resume_processing",
                                "Wait for the current resume upload to finish.",
                            )
                        if active is not None and (not replace_active_resume):
                            raise SourceConflictError(
                                "resume_replacement_required",
                                "Confirm replacing the active resume before "
                                "uploading another.",
                            )
                    else:
                        source = Source(
                            workspace_id=workspace.id,
                            kind=kind,
                            display_name=filename[:255],
                        )
                        session.add(source)
                        await session.flush()
                else:
                    source = Source(
                        workspace_id=workspace.id,
                        kind=kind,
                        display_name=filename[:255],
                    )
                    session.add(source)
                    await session.flush()
                next_version = await session.scalar(
                    select(
                        func.coalesce(func.max(DocumentVersion.version), 0) + 1
                    ).where(DocumentVersion.source_id == source.id)
                )
                version_id = uuid4()
                object_key = f"{workspace.id}/{source.id}/{version_id}.pdf"
                version = DocumentVersion(
                    id=version_id,
                    source_id=source.id,
                    version=int(next_version or 1),
                    filename=filename[:255],
                    status="uploading",
                    upload_attempt_id=uuid4(),
                    object_key=object_key,
                    sha256=inspection.sha256,
                    byte_size=inspection.byte_size,
                    page_count=inspection.page_count,
                    is_active=False,
                )
                session.add(version)
            return (version, source, object_key)
        except IntegrityError:
            await session.rollback()
            if attempt == 1:
                raise
    raise RuntimeError("Could not create a document version")


async def finish_upload_attempt(
    session: AsyncSession,
    version_id: UUID,
    owner_user_id: UUID,
    object_key: str,
    attempt_id: UUID,
    *,
    uploaded: bool,
) -> tuple[SourceVersionResponse | None, str | None]:
    """Persist upload success/failure while respecting concurrent source deletion.

    Returns:
        The current response and an object key requiring cleanup, if deletion won.
    """
    async with session.begin():
        row = (
            await session.execute(
                select(DocumentVersion, Source)
                .join(Source, DocumentVersion.source_id == Source.id)
                .join(Workspace, Source.workspace_id == Workspace.id)
                .where(
                    DocumentVersion.id == version_id,
                    Workspace.owner_user_id == owner_user_id,
                )
                .with_for_update(of=(DocumentVersion, Source))
                .execution_options(populate_existing=True)
            )
        ).one_or_none()
        if row is None:
            return (None, object_key)
        version, source = row
        if source.deleted_at is not None:
            version.status = "deletion_pending"
            version.processed_document = None
            version.is_active = False
            version.upload_attempt_id = attempt_id
            version.processing_attempt_id = None
            version.processing_started_at = None
            return (None, version.object_key)
        if version.upload_attempt_id != attempt_id:
            return (response_for(version, source), None)
        if uploaded:
            version.status = "processing"
            version.error_code = None
            version.upload_attempt_id = None
            version.processing_attempt_id = None
            version.processing_started_at = None
        else:
            version.status = "failed"
            version.error_code = "storage_upload_failed"
            version.upload_attempt_id = None
        return (response_for(version, source), None)


async def remove_cancelled_upload(
    session: AsyncSession, storage: DocumentStorage, version_id: UUID, object_key: str
) -> None:
    """Delete an upload that raced with source deletion, then mark it deleted."""
    try:
        await storage.delete(object_key)
    except StorageError as error:
        raise SourceDeletionPendingError(
            "The source was removed, but its stored file still needs cleanup."
        ) from error
    async with session.begin():
        version = await session.get(DocumentVersion, version_id)
        if version is not None:
            version.status = "deleted"
            version.processed_document = None
            version.is_active = False
            version.processing_attempt_id = None
            version.processing_started_at = None
            version.upload_attempt_id = None


async def claim_processing(
    session: AsyncSession, version_id: UUID, principal: Principal, *, lease_seconds: int
) -> ProcessingClaim | SourceVersionResponse:
    """Claim one current version under row locks before making provider calls.

    A fresh lease blocks duplicate extraction. The attempt ID and latest-version
    check prevent an expired or superseded attempt from activating old content.
    """
    claim: ProcessingClaim | None = None
    superseded = False
    async with session.begin():
        _version, source = await get_source_for_owner(session, version_id, principal)
        locked_source = await session.scalar(
            select(Source)
            .where(Source.id == source.id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        current = await session.scalar(
            select(DocumentVersion)
            .where(DocumentVersion.id == version_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if (
            locked_source is None
            or locked_source.deleted_at is not None
            or current is None
        ):
            raise SourceNotFoundError()
        if current.status == "ready" and current.is_active:
            return response_for(current, locked_source)
        latest_version = await session.scalar(
            select(func.max(DocumentVersion.version)).where(
                DocumentVersion.source_id == locked_source.id
            )
        )
        if latest_version != current.version:
            if current.status != "ready":
                current.status = "failed"
                current.error_code = "source_superseded"
                current.processing_attempt_id = None
                current.processing_started_at = None
            superseded = True
        elif current.status == "failed" and current.error_code == "source_superseded":
            superseded = True
        elif current.status == "extracting":
            started_at = current.processing_started_at
            if started_at is not None:
                if started_at.tzinfo is None:
                    started_at = started_at.replace(tzinfo=UTC)
                if datetime.now(UTC) - started_at < timedelta(seconds=lease_seconds):
                    raise SourceConflictError(
                        "processing_in_progress",
                        "Document processing is already in progress.",
                    )
        elif current.status != "processing" and (
            not (
                current.status == "failed" and current.error_code == "processing_failed"
            )
        ):
            raise SourceConflictError(
                "source_not_processable",
                "This source cannot be processed in its current state.",
            )
        if not superseded:
            attempt_id = uuid4()
            current.status = "extracting"
            current.error_code = None
            current.processing_attempt_id = attempt_id
            current.processing_started_at = datetime.now(UTC)
            claim = ProcessingClaim(
                version_id=current.id,
                source_id=locked_source.id,
                attempt_id=attempt_id,
                object_key=current.object_key,
                kind=locked_source.kind,
                page_count=current.page_count,
            )
    if superseded:
        raise SourceConflictError(
            "source_superseded",
            "A newer document version exists; retry or select that version instead.",
        )
    if claim is None:
        raise RuntimeError("Could not claim document processing")
    return claim


async def mark_processing_failed(
    session: AsyncSession, principal: Principal, claim: ProcessingClaim
) -> None:
    """Mark only the still-current attempt failed; ignore stale completion paths."""
    async with session.begin():
        source = await session.scalar(
            select(Source)
            .join(Workspace, Source.workspace_id == Workspace.id)
            .where(
                Source.id == claim.source_id,
                Workspace.owner_user_id == principal.user_id,
            )
            .with_for_update(of=Source)
        )
        current = await session.get(DocumentVersion, claim.version_id)
        if (
            source is not None
            and source.deleted_at is None
            and (current is not None)
            and (current.status == "extracting")
            and (current.processing_attempt_id == claim.attempt_id)
        ):
            current.status = "failed"
            current.error_code = "processing_failed"
            current.processing_attempt_id = None
            current.processing_started_at = None


async def complete_processing(
    session: AsyncSession,
    principal: Principal,
    claim: ProcessingClaim,
    document: ProcessedDocumentV1,
    evidence_verification: dict[str, dict[str, str]],
) -> SourceVersionResponse:
    """Persist validated evidence and activate it only for the latest attempt.

    Row locks serialize resume activation and deletion; this function runs after
    the provider request has completed and opens its own short transaction.
    """
    response: SourceVersionResponse | None = None
    superseded = False
    async with session.begin():
        source = await session.scalar(
            select(Source)
            .join(Workspace, Source.workspace_id == Workspace.id)
            .where(
                Source.id == claim.source_id,
                Workspace.owner_user_id == principal.user_id,
            )
            .with_for_update(of=Source)
        )
        current = await session.scalar(
            select(DocumentVersion)
            .where(DocumentVersion.id == claim.version_id)
            .with_for_update()
        )
        if source is None or source.deleted_at is not None or current is None:
            raise SourceNotFoundError()
        if (
            current.status != "extracting"
            or current.processing_attempt_id != claim.attempt_id
        ):
            raise SourceConflictError(
                "processing_attempt_stale", "A newer processing attempt is active."
            )
        latest_version = await session.scalar(
            select(func.max(DocumentVersion.version)).where(
                DocumentVersion.source_id == source.id
            )
        )
        if latest_version != current.version:
            current.status = "failed"
            current.error_code = "source_superseded"
            current.processing_attempt_id = None
            current.processing_started_at = None
            superseded = True
        else:
            if source.kind == "resume":
                active_versions = await session.scalars(
                    select(DocumentVersion).where(
                        DocumentVersion.source_id == source.id,
                        DocumentVersion.is_active.is_(True),
                    )
                )
                for active in active_versions:
                    active.is_active = False
                await session.flush()
            processed_document = document.model_dump(mode="json")
            processed_document["evidence_verification"] = evidence_verification
            current.processed_document = processed_document
            current.status = "ready"
            current.error_code = None
            current.ready_at = datetime.now(UTC)
            current.processing_attempt_id = None
            current.processing_started_at = None
            current.is_active = True
            response = response_for(current, source)
    if superseded:
        raise SourceConflictError(
            "source_superseded",
            "A newer document version exists; retry or select that version instead.",
        )
    if response is None:
        raise RuntimeError("Document processing did not produce a response")
    return response


async def inspect_upload(
    data: bytes,
    filename: str,
    content_type: str,
    settings: Settings,
) -> PdfInspection:
    """Validate bounded PDF bytes and return structural metadata."""
    try:
        return await asyncio.to_thread(
            inspect_pdf,
            data,
            filename,
            content_type,
            max_bytes=settings.max_pdf_size_bytes,
            max_pages=settings.max_pdf_pages,
        )
    except PdfValidationError as error:
        if error.code == "file_too_large":
            raise UploadTooLargeError(str(error)) from error
        raise InvalidPdfUploadError(error.code, str(error)) from error


async def _store_uploaded_pdf(
    session: AsyncSession,
    storage: DocumentStorage,
    version_id: UUID,
    owner_user_id: UUID,
    object_key: str,
    attempt_id: UUID,
    data: bytes,
    inspection: PdfInspection,
) -> SourceVersionResponse:
    """Store bytes outside a transaction and persist the resulting upload state."""
    try:
        await storage.put(object_key, data, inspection.sha256)
    except StorageError as error:
        _response, cancelled_key = await finish_upload_attempt(
            session,
            version_id,
            owner_user_id,
            object_key,
            attempt_id,
            uploaded=False,
        )
        if cancelled_key is not None:
            await remove_cancelled_upload(session, storage, version_id, cancelled_key)
            raise SourceNotFoundError() from error
        raise StorageUnavailableError() from error

    response, cancelled_key = await finish_upload_attempt(
        session,
        version_id,
        owner_user_id,
        object_key,
        attempt_id,
        uploaded=True,
    )
    if cancelled_key is not None:
        await remove_cancelled_upload(session, storage, version_id, cancelled_key)
        raise SourceNotFoundError()
    if response is None:
        raise SourceNotFoundError()
    return response


async def list_source_versions(
    session: AsyncSession,
    principal: Principal,
) -> list[SourceVersionResponse]:
    """Return every source version owned by the authenticated principal."""
    rows = await session.execute(
        select(DocumentVersion, Source)
        .join(Source, DocumentVersion.source_id == Source.id)
        .join(Workspace, Source.workspace_id == Workspace.id)
        .where(Workspace.owner_user_id == principal.user_id)
        .order_by(DocumentVersion.created_at, DocumentVersion.version)
    )
    return [response_for(version, source) for version, source in rows]


async def upload_source(
    session: AsyncSession,
    principal: Principal,
    storage: DocumentStorage,
    settings: Settings,
    *,
    data: bytes,
    filename: str,
    content_type: str,
    kind: SourceKind,
    replace_active_resume: bool,
) -> SourceVersionResponse:
    """Validate and upload a source, leaving it ready for separate processing."""
    inspection = await inspect_upload(data, filename, content_type, settings)
    version, _source, object_key = await create_source_version(
        session,
        principal,
        kind=kind,
        filename=filename,
        inspection=inspection,
        replace_active_resume=replace_active_resume,
    )
    attempt_id = version.upload_attempt_id
    if attempt_id is None:
        raise RuntimeError("New source upload is missing its attempt identifier")
    return await _store_uploaded_pdf(
        session,
        storage,
        version.id,
        principal.user_id,
        object_key,
        attempt_id,
        data,
        inspection,
    )


async def retry_source_upload(
    session: AsyncSession,
    principal: Principal,
    storage: DocumentStorage,
    settings: Settings,
    version_id: UUID,
    *,
    data: bytes,
    filename: str,
    content_type: str,
) -> SourceVersionResponse:
    """Retry the original upload bytes for an owned source version."""
    inspection = await inspect_upload(data, filename, content_type, settings)
    async with session.begin():
        _version, source = await get_source_for_owner(session, version_id, principal)
        row = await session.execute(
            select(DocumentVersion, Source)
            .join(Source, DocumentVersion.source_id == Source.id)
            .where(DocumentVersion.id == version_id, Source.id == source.id)
            .with_for_update(of=(DocumentVersion, Source))
            .execution_options(populate_existing=True)
        )
        version, source = row.one()
        if source is None or source.deleted_at is not None:
            raise SourceNotFoundError()
        latest_version = await session.scalar(
            select(func.max(DocumentVersion.version)).where(
                DocumentVersion.source_id == source.id
            )
        )
        if latest_version != version.version:
            raise SourceConflictError(
                "source_superseded",
                "A newer document version exists; retry or select it instead.",
            )
        if version.status not in {"failed", "uploading"} or version.error_code not in {
            "storage_upload_failed",
            None,
        }:
            raise SourceConflictError(
                "source_not_retryable", "This source upload cannot be retried."
            )
        if (
            inspection.sha256 != version.sha256
            or inspection.byte_size != version.byte_size
            or inspection.page_count != version.page_count
        ):
            raise SourceConflictError(
                "upload_mismatch", "The retry must contain the original PDF."
            )
        object_key = version.object_key
        attempt_id = uuid4()
        version.status = "uploading"
        version.upload_attempt_id = attempt_id
        version.error_code = None
        version.processing_attempt_id = None
        version.processing_started_at = None

    return await _store_uploaded_pdf(
        session,
        storage,
        version_id,
        principal.user_id,
        object_key,
        attempt_id,
        data,
        inspection,
    )


async def get_source_version(
    session: AsyncSession,
    principal: Principal,
    version_id: UUID,
) -> SourceVersionResponse:
    """Return the safe response for one owned source version."""
    version, source = await get_source_for_owner(session, version_id, principal)
    return response_for(version, source)


async def process_source(
    session: AsyncSession,
    principal: Principal,
    storage: DocumentStorage,
    processor: DocumentProcessor,
    version_id: UUID,
    *,
    lease_seconds: int,
) -> SourceVersionResponse:
    """Claim and process one version without holding a transaction for provider work."""
    claim = await claim_processing(
        session,
        version_id,
        principal,
        lease_seconds=lease_seconds,
    )
    if isinstance(claim, SourceVersionResponse):
        return claim

    try:
        pdf_bytes = await storage.get(claim.object_key)
        page_texts = await asyncio.to_thread(extract_pdf_page_texts, pdf_bytes)
        document = await processor.process_pdf(
            pdf_bytes, kind=claim.kind, page_count=claim.page_count
        )
        if (
            document.document_kind != claim.kind
            or document.page_count != claim.page_count
        ):
            raise ProcessorError(
                "Document processor returned mismatched metadata",
                failure_category=FailureCategory.STRUCTURED_OUTPUT_VALIDATION,
            )
        page_numbers = {page.page_number for page in document.pages}
        if page_numbers != set(range(1, claim.page_count + 1)):
            raise ProcessorError(
                "Document processor returned incomplete pages",
                failure_category=FailureCategory.STRUCTURED_OUTPUT_VALIDATION,
            )
        evidence_verification = _build_evidence_verification(document, page_texts)
    except (StorageError, PdfValidationError, ProcessorError, ValidationError) as error:
        await mark_processing_failed(session, principal, claim)
        raise ProcessingFailedError(
            "processing_failed",
            "The document could not be processed. Retry it later.",
            failure_category=(
                error.failure_category
                if isinstance(error, ProcessorError)
                else FailureCategory.DOCUMENT_PROCESSING_FAILURE
            ),
            diagnostic_id=(
                error.diagnostic_id if isinstance(error, ProcessorError) else None
            ),
        ) from error
    return await complete_processing(
        session, principal, claim, document, evidence_verification
    )


def _build_evidence_verification(
    document: ProcessedDocumentV1, page_texts: list[str]
) -> dict[str, dict[str, str]]:
    """Mark excerpts verified only when pypdf finds them on their stated page.

    Args:
        document: Schema-validated evidence returned by document processing.
        page_texts: Native text extracted from the original PDF, page by page.

    Returns:
        Page and evidence verification status plus a safe reason for each miss.
    """
    native_text = {
        page_number: page_texts[page_number - 1]
        for page_number in range(1, document.page_count + 1)
    }
    pages: dict[str, str] = {}
    items: dict[str, str] = {}
    reasons: dict[str, str] = {}
    for page in document.pages:
        page_text = native_text[page.page_number]
        page_key = str(page.page_number)
        if not page_text.strip():
            pages[page_key] = "unverified"
            reasons[page_key] = "no_selectable_text"
        elif excerpt_matches_page_text(page.normalized_text, page_text):
            pages[page_key] = "verified_text"
        else:
            pages[page_key] = "unverified"
            reasons[page_key] = "page_text_not_found"

    for evidence in document.evidence_items + document.requirements:
        page_text = native_text[evidence.page_number]
        if not page_text.strip():
            items[evidence.id] = "unverified"
            reasons[evidence.id] = "no_selectable_text"
        elif excerpt_matches_page_text(evidence.excerpt, page_text):
            items[evidence.id] = "verified_text"
        else:
            items[evidence.id] = "unverified"
            reasons[evidence.id] = "excerpt_not_found"

    if not document.evidence_items and not document.requirements:
        for page in document.pages:
            page_id = f"page-{page.page_number}"
            items[page_id] = pages[str(page.page_number)]
            if str(page.page_number) in reasons:
                reasons[page_id] = reasons[str(page.page_number)]
    return {"pages": pages, "items": items, "reasons": reasons}


async def create_preview(
    session: AsyncSession,
    principal: Principal,
    storage: DocumentStorage,
    settings: Settings,
    version_id: UUID,
) -> PreviewResponse:
    """Authorize a ready version before signing a short-lived preview URL."""
    version, _source = await get_source_for_owner(session, version_id, principal)
    if version.status != "ready":
        raise SourceConflictError(
            "source_not_ready", "Only a ready source can be previewed."
        )
    object_key = version.object_key
    await session.rollback()
    try:
        url = await storage.presigned_get_url(object_key)
    except StorageError as error:
        raise StorageUnavailableError("The preview could not be created.") from error
    return PreviewResponse(url=url, expires_in=settings.presigned_url_ttl_seconds)


async def delete_source(
    session: AsyncSession,
    principal: Principal,
    storage: DocumentStorage,
    source_id: UUID,
) -> None:
    """Tombstone an owned logical source and retain versions for cleanup retries."""
    async with session.begin():
        locked_source = await session.scalar(
            select(Source)
            .join(Workspace, Source.workspace_id == Workspace.id)
            .where(
                Source.id == source_id,
                Workspace.owner_user_id == principal.user_id,
            )
            .with_for_update(of=Source)
        )
        if locked_source is None:
            raise SourceNotFoundError()
        source_id = locked_source.id
        versions = list(
            await session.scalars(
                select(DocumentVersion)
                .where(DocumentVersion.source_id == source_id)
                .with_for_update()
            )
        )
        locked_source.deleted_at = locked_source.deleted_at or datetime.now(UTC)
        object_keys = []
        for version in versions:
            object_keys.append(version.object_key)
            version.status = "deletion_pending"
            version.processed_document = None
            version.is_active = False
            version.error_code = None
            version.processing_attempt_id = None
            version.processing_started_at = None
            version.upload_attempt_id = None

    failed_keys = set()
    for object_key in object_keys:
        try:
            await storage.delete(object_key)
        except StorageError:
            failed_keys.add(object_key)
    async with session.begin():
        current_versions = await session.scalars(
            select(DocumentVersion)
            .where(DocumentVersion.source_id == source_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        for current in current_versions:
            if (
                current.status == "deletion_pending"
                and current.object_key not in failed_keys
                and current.upload_attempt_id is None
            ):
                current.status = "deleted"
    if failed_keys:
        raise SourceDeletionPendingError(
            "The source was hidden, but one or more stored files "
            "could not be deleted yet."
        )


async def delete_failed_source_version(
    session: AsyncSession,
    principal: Principal,
    storage: DocumentStorage,
    version_id: UUID,
) -> None:
    """Remove one failed inactive resume version without deleting its source."""
    async with session.begin():
        row = await session.execute(
            select(DocumentVersion, Source)
            .join(Source, DocumentVersion.source_id == Source.id)
            .join(Workspace, Source.workspace_id == Workspace.id)
            .where(
                DocumentVersion.id == version_id,
                Workspace.owner_user_id == principal.user_id,
            )
            .with_for_update(of=(DocumentVersion, Source))
        )
        version, source = row.one_or_none() or (None, None)
        if version is None or source is None:
            raise SourceNotFoundError()
        if (
            source.kind != "resume"
            or source.deleted_at is not None
            or version.is_active
            or version.status not in {"failed", "deletion_pending"}
        ):
            raise SourceConflictError(
                "version_not_removable",
                "Only a failed inactive resume version can be removed separately.",
            )
        referenced = await session.scalar(
            select(TurnSource.id)
            .where(TurnSource.document_version_id == version.id)
            .limit(1)
        )
        if referenced is not None:
            raise SourceConflictError(
                "version_in_use",
                "A version referenced by conversation history cannot be removed.",
            )
        object_key = version.object_key
        version.status = "deletion_pending"
        version.processed_document = None
        version.error_code = None
        version.processing_attempt_id = None
        version.processing_started_at = None
        version.upload_attempt_id = None

    try:
        await storage.delete(object_key)
    except StorageError as error:
        raise SourceDeletionPendingError(
            "The failed version is hidden, but its stored file still needs cleanup."
        ) from error

    async with session.begin():
        current = await session.scalar(
            select(DocumentVersion)
            .where(DocumentVersion.id == version_id)
            .with_for_update()
        )
        if current is not None and current.status == "deletion_pending":
            await session.delete(current)
