from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Annotated, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, Form, Request, Response, UploadFile
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import AuthenticationError, Principal
from app.models import DocumentVersion, Source, Workspace
from app.pdf_validation import PdfInspection, PdfValidationError, inspect_pdf
from app.schemas import PreviewResponse, ProcessedDocumentV1, SourceVersionResponse
from app.services.processor import ProcessorError
from app.services.storage import StorageError

router = APIRouter(prefix="/api/v1/sources", tags=["sources"])
bearer = HTTPBearer(auto_error=False)
SourceKind = Literal["resume", "job_description"]


@dataclass(frozen=True)
class ProcessingClaim:
    version_id: UUID
    source_id: UUID
    attempt_id: UUID
    object_key: str
    kind: SourceKind
    page_count: int


class ApiError(Exception):
    def __init__(self, status_code: int, code: str, message: str):
        self.status_code = status_code
        self.code = code
        self.message = message


async def current_principal(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> Principal:
    if credentials is None:
        raise ApiError(401, "authentication_required", "Sign in to manage documents.")
    try:
        return await request.app.state.authenticator.authenticate(credentials.credentials)
    except AuthenticationError as error:
        raise ApiError(
            401, "invalid_access_token", "The access token is invalid or expired."
        ) from error


async def current_session(request: Request) -> AsyncIterator[AsyncSession]:
    factory = request.app.state.session_factory
    async with factory() as session:
        yield session


def response_for(version: DocumentVersion, source: Source) -> SourceVersionResponse:
    listed = source.deleted_at is None and (
        version.is_active or version.status in {"uploading", "processing", "extracting", "failed"}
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


async def owned_version(
    session: AsyncSession,
    version_id: UUID,
    principal: Principal,
    *,
    include_deleted: bool = False,
) -> tuple[DocumentVersion, Source]:
    statement = (
        select(DocumentVersion, Source)
        .join(Source, DocumentVersion.source_id == Source.id)
        .join(Workspace, Source.workspace_id == Workspace.id)
        .where(DocumentVersion.id == version_id, Workspace.owner_user_id == principal.user_id)
    )
    if not include_deleted:
        statement = statement.where(Source.deleted_at.is_(None))
    row = (await session.execute(statement)).one_or_none()
    if row is None:
        raise ApiError(404, "source_not_found", "The source was not found.")
    return row[0], row[1]


async def validate_upload(file: UploadFile, request: Request) -> tuple[bytes, PdfInspection, str]:
    data = await file.read(request.app.state.settings.max_pdf_size_bytes + 1)
    filename = file.filename or "document.pdf"
    try:
        inspection = await asyncio.to_thread(
            inspect_pdf,
            data,
            filename,
            file.content_type or "",
            max_bytes=request.app.state.settings.max_pdf_size_bytes,
            max_pages=request.app.state.settings.max_pdf_pages,
        )
    except PdfValidationError as error:
        status_code = 413 if error.code == "file_too_large" else 422
        raise ApiError(status_code, error.code, str(error)) from error
    finally:
        await file.close()
    return data, inspection, filename


async def create_source_version(
    session: AsyncSession,
    principal: Principal,
    *,
    kind: SourceKind,
    filename: str,
    inspection: PdfInspection,
    replace_active_resume: bool,
) -> tuple[DocumentVersion, Source, str]:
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
                                    ["uploading", "processing", "extracting", "deletion_pending"]
                                ),
                            )
                        )
                        if pending is not None:
                            raise ApiError(
                                409,
                                "resume_processing",
                                "Wait for the current resume upload to finish.",
                            )
                        if active is not None and not replace_active_resume:
                            raise ApiError(
                                409,
                                "resume_replacement_required",
                                "Confirm replacing the active resume before uploading another.",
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
                    select(func.coalesce(func.max(DocumentVersion.version), 0) + 1).where(
                        DocumentVersion.source_id == source.id
                    )
                )
                version_id = uuid4()
                object_key = f"{workspace.id}/{source.id}/{version_id}.pdf"
                version = DocumentVersion(
                    id=version_id,
                    source_id=source.id,
                    version=int(next_version or 1),
                    filename=filename[:255],
                    status="uploading",
                    object_key=object_key,
                    sha256=inspection.sha256,
                    byte_size=inspection.byte_size,
                    page_count=inspection.page_count,
                    is_active=False,
                )
                session.add(version)
            return version, source, object_key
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
    *,
    uploaded: bool,
) -> tuple[SourceVersionResponse | None, str | None]:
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
                .with_for_update(of=Source)
            )
        ).one_or_none()
        if row is None:
            return None, object_key
        version, source = row
        if source.deleted_at is not None:
            version.status = "deletion_pending"
            version.processed_document = None
            version.is_active = False
            version.processing_attempt_id = None
            version.processing_started_at = None
            return None, version.object_key
        if uploaded:
            version.status = "processing"
            version.error_code = None
            version.processing_attempt_id = None
            version.processing_started_at = None
        else:
            version.status = "failed"
            version.error_code = "storage_upload_failed"
        return response_for(version, source), None


async def remove_cancelled_upload(
    session: AsyncSession, request: Request, version_id: UUID, object_key: str
) -> None:
    try:
        await request.app.state.storage.delete(object_key)
    except StorageError as error:
        raise ApiError(
            503,
            "deletion_pending",
            "The source was removed, but its stored file still needs cleanup.",
        ) from error
    async with session.begin():
        version = await session.get(DocumentVersion, version_id)
        if version is not None:
            version.status = "deleted"
            version.processed_document = None
            version.is_active = False
            version.processing_attempt_id = None
            version.processing_started_at = None


async def claim_processing(
    session: AsyncSession,
    version_id: UUID,
    principal: Principal,
    *,
    lease_seconds: int,
) -> ProcessingClaim | SourceVersionResponse:
    claim: ProcessingClaim | None = None
    superseded = False
    async with session.begin():
        version, source = await owned_version(session, version_id, principal)
        locked_source = await session.scalar(
            select(Source).where(Source.id == source.id).with_for_update()
        )
        current = await session.scalar(
            select(DocumentVersion).where(DocumentVersion.id == version_id).with_for_update()
        )
        if locked_source is None or locked_source.deleted_at is not None or current is None:
            raise ApiError(404, "source_not_found", "The source was not found.")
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
                    raise ApiError(
                        409,
                        "processing_in_progress",
                        "Document processing is already in progress.",
                    )
        elif current.status != "processing" and not (
            current.status == "failed" and current.error_code == "processing_failed"
        ):
            raise ApiError(
                409,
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
        raise ApiError(
            409,
            "source_superseded",
            "A newer document version exists; retry or select that version instead.",
        )
    if claim is None:
        raise RuntimeError("Could not claim document processing")
    return claim


async def mark_processing_failed(
    session: AsyncSession, principal: Principal, claim: ProcessingClaim
) -> None:
    async with session.begin():
        source = await session.scalar(
            select(Source)
            .join(Workspace, Source.workspace_id == Workspace.id)
            .where(Source.id == claim.source_id, Workspace.owner_user_id == principal.user_id)
            .with_for_update(of=Source)
        )
        current = await session.get(DocumentVersion, claim.version_id)
        if (
            source is not None
            and source.deleted_at is None
            and current is not None
            and current.status == "extracting"
            and current.processing_attempt_id == claim.attempt_id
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
) -> SourceVersionResponse:
    response: SourceVersionResponse | None = None
    superseded = False
    async with session.begin():
        source = await session.scalar(
            select(Source)
            .join(Workspace, Source.workspace_id == Workspace.id)
            .where(Source.id == claim.source_id, Workspace.owner_user_id == principal.user_id)
            .with_for_update(of=Source)
        )
        current = await session.scalar(
            select(DocumentVersion).where(DocumentVersion.id == claim.version_id).with_for_update()
        )
        if source is None or source.deleted_at is not None or current is None:
            raise ApiError(404, "source_not_found", "The source was not found.")
        if current.status != "extracting" or current.processing_attempt_id != claim.attempt_id:
            raise ApiError(409, "processing_attempt_stale", "A newer processing attempt is active.")
        latest_version = await session.scalar(
            select(func.max(DocumentVersion.version)).where(DocumentVersion.source_id == source.id)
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
            current.processed_document = document.model_dump(mode="json")
            current.status = "ready"
            current.error_code = None
            current.ready_at = datetime.now(UTC)
            current.processing_attempt_id = None
            current.processing_started_at = None
            current.is_active = True
            response = response_for(current, source)
    if superseded:
        raise ApiError(
            409,
            "source_superseded",
            "A newer document version exists; retry or select that version instead.",
        )
    if response is None:
        raise RuntimeError("Document processing did not produce a response")
    return response


@router.get("", response_model=list[SourceVersionResponse])
async def list_sources(
    principal: Annotated[Principal, Depends(current_principal)],
    session: Annotated[AsyncSession, Depends(current_session)],
) -> list[SourceVersionResponse]:
    rows = await session.execute(
        select(DocumentVersion, Source)
        .join(Source, DocumentVersion.source_id == Source.id)
        .join(Workspace, Source.workspace_id == Workspace.id)
        .where(Workspace.owner_user_id == principal.user_id)
        .order_by(DocumentVersion.created_at, DocumentVersion.version)
    )
    return [response_for(version, source) for version, source in rows]


@router.post("", status_code=201, response_model=SourceVersionResponse)
async def upload_source(
    request: Request,
    principal: Annotated[Principal, Depends(current_principal)],
    session: Annotated[AsyncSession, Depends(current_session)],
    kind: Annotated[SourceKind, Form()],
    file: UploadFile,
    replace_active_resume: Annotated[bool, Form(alias="replaceActiveResume")] = False,
) -> SourceVersionResponse:
    data, inspection, filename = await validate_upload(file, request)
    version, _source, object_key = await create_source_version(
        session,
        principal,
        kind=kind,
        filename=filename,
        inspection=inspection,
        replace_active_resume=replace_active_resume,
    )
    version_id = version.id

    try:
        await request.app.state.storage.put(object_key, data, inspection.sha256)
    except StorageError as error:
        _response, cancelled_key = await finish_upload_attempt(
            session, version_id, principal.user_id, object_key, uploaded=False
        )
        if cancelled_key is not None:
            await remove_cancelled_upload(session, request, version_id, cancelled_key)
            raise ApiError(404, "source_not_found", "The source was not found.") from error
        raise ApiError(
            503, "storage_unavailable", "The document could not be stored. Retry the upload."
        ) from error

    response, cancelled_key = await finish_upload_attempt(
        session, version_id, principal.user_id, object_key, uploaded=True
    )
    if cancelled_key is not None:
        await remove_cancelled_upload(session, request, version_id, cancelled_key)
        raise ApiError(404, "source_not_found", "The source was not found.")
    if response is None:
        raise ApiError(404, "source_not_found", "The source was not found.")
    return response


@router.post("/{version_id}/retry-upload", response_model=SourceVersionResponse)
async def retry_upload(
    version_id: UUID,
    request: Request,
    principal: Annotated[Principal, Depends(current_principal)],
    session: Annotated[AsyncSession, Depends(current_session)],
    file: UploadFile,
) -> SourceVersionResponse:
    data, inspection, _filename = await validate_upload(file, request)
    async with session.begin():
        version, source = await owned_version(session, version_id, principal)
        source = await session.scalar(
            select(Source).where(Source.id == source.id).with_for_update()
        )
        if source is None or source.deleted_at is not None:
            raise ApiError(404, "source_not_found", "The source was not found.")
        if version.status not in {"failed", "uploading"} or version.error_code not in {
            "storage_upload_failed",
            None,
        }:
            raise ApiError(409, "source_not_retryable", "This source upload cannot be retried.")
        if (
            inspection.sha256 != version.sha256
            or inspection.byte_size != version.byte_size
            or inspection.page_count != version.page_count
        ):
            raise ApiError(409, "upload_mismatch", "The retry must contain the original PDF.")
        object_key = version.object_key
        version.status = "uploading"
        version.error_code = None
        version.processing_attempt_id = None
        version.processing_started_at = None

    try:
        await request.app.state.storage.put(object_key, data, inspection.sha256)
    except StorageError as error:
        _response, cancelled_key = await finish_upload_attempt(
            session, version_id, principal.user_id, object_key, uploaded=False
        )
        if cancelled_key is not None:
            await remove_cancelled_upload(session, request, version_id, cancelled_key)
            raise ApiError(404, "source_not_found", "The source was not found.") from error
        raise ApiError(
            503, "storage_unavailable", "The document could not be stored. Retry the upload."
        ) from error

    response, cancelled_key = await finish_upload_attempt(
        session, version_id, principal.user_id, object_key, uploaded=True
    )
    if cancelled_key is not None:
        await remove_cancelled_upload(session, request, version_id, cancelled_key)
        raise ApiError(404, "source_not_found", "The source was not found.")
    if response is None:
        raise ApiError(404, "source_not_found", "The source was not found.")
    return response


@router.get("/{version_id}", response_model=SourceVersionResponse)
async def get_source(
    version_id: UUID,
    principal: Annotated[Principal, Depends(current_principal)],
    session: Annotated[AsyncSession, Depends(current_session)],
) -> SourceVersionResponse:
    version, source = await owned_version(session, version_id, principal)
    return response_for(version, source)


@router.post("/{version_id}/process", response_model=SourceVersionResponse)
async def process_source(
    version_id: UUID,
    request: Request,
    principal: Annotated[Principal, Depends(current_principal)],
    session: Annotated[AsyncSession, Depends(current_session)],
) -> SourceVersionResponse:
    claim = await claim_processing(
        session,
        version_id,
        principal,
        lease_seconds=request.app.state.settings.processing_lease_seconds,
    )
    if isinstance(claim, SourceVersionResponse):
        return claim

    try:
        pdf_bytes = await request.app.state.storage.get(claim.object_key)
        document = await request.app.state.processor.process_pdf(
            pdf_bytes, kind=claim.kind, page_count=claim.page_count
        )
        if document.document_kind != claim.kind or document.page_count != claim.page_count:
            raise ProcessorError("Document processor returned mismatched metadata")
        page_numbers = {page.page_number for page in document.pages}
        if page_numbers != set(range(1, claim.page_count + 1)):
            raise ProcessorError("Document processor returned incomplete pages")
    except (StorageError, ProcessorError, ValidationError) as error:
        await mark_processing_failed(session, principal, claim)
        raise ApiError(
            502, "processing_failed", "The document could not be processed. Retry it later."
        ) from error
    return await complete_processing(session, principal, claim, document)


@router.get("/{version_id}/preview", response_model=PreviewResponse)
async def preview_source(
    version_id: UUID,
    request: Request,
    response: Response,
    principal: Annotated[Principal, Depends(current_principal)],
    session: Annotated[AsyncSession, Depends(current_session)],
) -> PreviewResponse:
    version, _source = await owned_version(session, version_id, principal)
    if version.status != "ready":
        raise ApiError(409, "source_not_ready", "Only a ready source can be previewed.")
    object_key = version.object_key
    await session.rollback()
    try:
        url = await request.app.state.storage.presigned_get_url(object_key)
    except StorageError as error:
        raise ApiError(503, "storage_unavailable", "The preview could not be created.") from error
    response.headers["Cache-Control"] = "no-store"
    return PreviewResponse(url=url, expires_in=request.app.state.settings.presigned_url_ttl_seconds)


@router.delete("/{version_id}", status_code=204)
async def delete_source(
    version_id: UUID,
    request: Request,
    principal: Annotated[Principal, Depends(current_principal)],
    session: Annotated[AsyncSession, Depends(current_session)],
) -> None:
    async with session.begin():
        _selected_version, source = await owned_version(
            session, version_id, principal, include_deleted=True
        )
        locked_source = await session.scalar(
            select(Source)
            .join(Workspace, Source.workspace_id == Workspace.id)
            .where(Source.id == source.id, Workspace.owner_user_id == principal.user_id)
            .with_for_update(of=Source)
        )
        if locked_source is None:
            raise ApiError(404, "source_not_found", "The source was not found.")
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

    failed_keys = set()
    for object_key in object_keys:
        try:
            await request.app.state.storage.delete(object_key)
        except StorageError:
            failed_keys.add(object_key)
    async with session.begin():
        current_versions = await session.scalars(
            select(DocumentVersion).where(DocumentVersion.source_id == source_id)
        )
        for current in current_versions:
            current.status = "deletion_pending" if current.object_key in failed_keys else "deleted"
    if failed_keys:
        raise ApiError(
            503,
            "deletion_pending",
            "The source was hidden, but one or more stored files could not be deleted yet.",
        )
    return None
