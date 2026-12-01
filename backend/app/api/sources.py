# Copyright (C) 2026 Akash Srikanth
# SPDX-License-Identifier: AGPL-3.0-only
"""HTTP routes for authenticated source upload and lifecycle operations."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Form, Response, UploadFile

from app.api.dependencies import (
    CurrentPrincipal,
    CurrentProcessor,
    CurrentSession,
    CurrentSettings,
    CurrentStorage,
)
from app.models import SourceKind
from app.schemas import PreviewResponse, SourceVersionResponse
from app.services import sources as source_service

router = APIRouter(prefix="/api/v1/sources", tags=["sources"])


async def _read_upload(file: UploadFile, max_bytes: int) -> tuple[bytes, str, str]:
    """Read a bounded multipart file and close its temporary upload handle."""
    try:
        data = await file.read(max_bytes + 1)
        return data, file.filename or "document.pdf", file.content_type or ""
    finally:
        await file.close()


@router.get("", response_model=list[SourceVersionResponse])
async def list_sources(
    principal: CurrentPrincipal,
    session: CurrentSession,
) -> list[SourceVersionResponse]:
    """List the authenticated user's source versions."""
    return await source_service.list_source_versions(session, principal)


@router.post("", status_code=201, response_model=SourceVersionResponse)
async def upload_source(
    principal: CurrentPrincipal,
    session: CurrentSession,
    storage: CurrentStorage,
    settings: CurrentSettings,
    kind: Annotated[SourceKind, Form()],
    file: UploadFile,
    replace_active_resume: Annotated[bool, Form(alias="replaceActiveResume")] = False,
) -> SourceVersionResponse:
    """Accept a PDF upload and return its persisted processing state."""
    data, filename, content_type = await _read_upload(file, settings.max_pdf_size_bytes)
    return await source_service.upload_source(
        session,
        principal,
        storage,
        settings,
        data=data,
        filename=filename,
        content_type=content_type,
        kind=kind,
        replace_active_resume=replace_active_resume,
    )


@router.post("/{version_id}/retry-upload", response_model=SourceVersionResponse)
async def retry_upload(
    version_id: UUID,
    principal: CurrentPrincipal,
    session: CurrentSession,
    storage: CurrentStorage,
    settings: CurrentSettings,
    file: UploadFile,
) -> SourceVersionResponse:
    """Retry storage upload for an owned version using the original PDF bytes."""
    data, filename, content_type = await _read_upload(file, settings.max_pdf_size_bytes)
    return await source_service.retry_source_upload(
        session,
        principal,
        storage,
        settings,
        version_id,
        data=data,
        filename=filename,
        content_type=content_type,
    )


@router.get("/{version_id}", response_model=SourceVersionResponse)
async def get_source(
    version_id: UUID,
    principal: CurrentPrincipal,
    session: CurrentSession,
) -> SourceVersionResponse:
    """Return the status of one owned source version."""
    return await source_service.get_source_version(session, principal, version_id)


@router.post("/{version_id}/process", response_model=SourceVersionResponse)
async def process_source(
    version_id: UUID,
    principal: CurrentPrincipal,
    session: CurrentSession,
    storage: CurrentStorage,
    processor: CurrentProcessor,
    settings: CurrentSettings,
) -> SourceVersionResponse:
    """Trigger one idempotent document processing attempt."""
    return await source_service.process_source(
        session,
        principal,
        storage,
        processor,
        version_id,
        lease_seconds=settings.processing_lease_seconds,
    )


@router.get("/{version_id}/preview", response_model=PreviewResponse)
async def preview_source(
    version_id: UUID,
    response: Response,
    principal: CurrentPrincipal,
    session: CurrentSession,
    storage: CurrentStorage,
    settings: CurrentSettings,
) -> PreviewResponse:
    """Create an authorized, short-lived URL for a ready source preview."""
    preview = await source_service.create_preview(
        session, principal, storage, settings, version_id
    )
    response.headers["Cache-Control"] = "no-store"
    return preview


@router.delete("/groups/{source_id}", status_code=204)
async def delete_source(
    source_id: UUID,
    principal: CurrentPrincipal,
    session: CurrentSession,
    storage: CurrentStorage,
) -> None:
    """Hide and delete every stored version of an owned logical source."""
    await source_service.delete_source(session, principal, storage, source_id)


@router.delete("/versions/{version_id}", status_code=204)
async def delete_failed_source_version(
    version_id: UUID,
    principal: CurrentPrincipal,
    session: CurrentSession,
    storage: CurrentStorage,
) -> None:
    """Remove only one failed inactive resume version and its stored object."""
    await source_service.delete_failed_source_version(
        session, principal, storage, version_id
    )
