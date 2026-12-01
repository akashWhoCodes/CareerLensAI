# Copyright (C) 2026 Akash Srikanth
# SPDX-License-Identifier: AGPL-3.0-only
"""Opt-in PostgreSQL tests for row-lock concurrency and savepoint recovery."""

from __future__ import annotations

import asyncio
import hashlib
import os
import sys
from datetime import UTC, datetime
from io import BytesIO
from uuid import UUID, uuid4

import pytest
from pypdf import PdfWriter
from sqlalchemy import delete, func, select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.auth import Principal
from app.database import create_engine, create_session_factory
from app.errors import (
    SourceConflictError,
    SourceDeletionPendingError,
    TurnConflictError,
)
from app.models import (
    Conversation,
    DocumentVersion,
    Source,
    Turn,
    TurnSource,
    Workspace,
)
from app.schemas import ConversationResponse, SendTurnApiRequest, SourceVersionResponse
from app.services import sources as source_service
from app.services.conversations import _claim_turn, create_conversation
from app.services.sources import claim_processing, retry_source_upload
from app.services.storage import StorageError
from app.settings import Settings

pytestmark = pytest.mark.skipif(
    os.environ.get("CAREERLENS_RUN_POSTGRES_CONCURRENCY") != "1",
    reason=(
        "Set CAREERLENS_RUN_POSTGRES_CONCURRENCY=1 for live PostgreSQL locking tests"
    ),
)


@pytest.fixture(scope="module")
def event_loop_policy() -> asyncio.AbstractEventLoopPolicy:
    """Use psycopg-compatible selectors for live async PostgreSQL tests on Windows."""
    if sys.platform == "win32":
        return asyncio.WindowsSelectorEventLoopPolicy()
    return asyncio.DefaultEventLoopPolicy()


@pytest.mark.asyncio
async def test_postgres_runtime_role_has_table_grants_and_rls_policies() -> None:
    """Read the live PostgreSQL catalog to verify required grants and RLS."""
    engine = create_engine(Settings())
    try:
        async with engine.connect() as connection:
            rows = (
                await connection.execute(
                    text(
                        "SELECT expected.table_name, c.relrowsecurity, "
                        "has_table_privilege(current_user, "
                        "format('public.%I', expected.table_name), 'SELECT'), "
                        "has_table_privilege(current_user, "
                        "format('public.%I', expected.table_name), 'INSERT'), "
                        "has_table_privilege(current_user, "
                        "format('public.%I', expected.table_name), 'UPDATE'), "
                        "has_table_privilege(current_user, "
                        "format('public.%I', expected.table_name), 'DELETE'), "
                        "EXISTS (SELECT 1 FROM pg_policies p "
                        "WHERE p.schemaname = 'public' "
                        "AND p.tablename = expected.table_name "
                        "AND p.policyname = 'careerlens_runtime_access' "
                        "AND current_user::name = ANY(p.roles) "
                        "AND p.qual = 'true' AND p.with_check = 'true') "
                        "FROM unnest(CAST(:table_names AS text[])) "
                        "AS expected(table_name) "
                        "JOIN pg_class c ON c.relname = expected.table_name "
                        "JOIN pg_namespace n ON n.oid = c.relnamespace "
                        "AND n.nspname = 'public'"
                    ),
                    {
                        "table_names": [
                            "workspaces",
                            "document_sources",
                            "document_versions",
                            "conversations",
                            "turns",
                            "turn_sources",
                        ]
                    },
                )
            ).all()
        assert len(rows) == 6
        assert all(all(row[1:]) for row in rows)
    finally:
        await engine.dispose()


async def _seed_resume_workspace(
    session_factory: async_sessionmaker[AsyncSession], owner_id: UUID
) -> tuple[UUID, UUID]:
    """Create one isolated PostgreSQL workspace, resume and conversation."""
    async with session_factory() as session, session.begin():
        workspace = Workspace(owner_user_id=owner_id)
        session.add(workspace)
        await session.flush()
        source = Source(
            workspace_id=workspace.id,
            kind="resume",
            display_name="Synthetic resume",
        )
        session.add(source)
        await session.flush()
        version = DocumentVersion(
            source_id=source.id,
            version=1,
            filename="synthetic.pdf",
            status="ready",
            object_key=f"verification/{uuid4()}.pdf",
            sha256="0" * 64,
            byte_size=100,
            page_count=1,
            is_active=True,
            processed_document={
                "schema_version": "1",
                "document_kind": "resume",
                "page_count": 1,
                "pages": [
                    {"page_number": 1, "normalized_text": "Built synthetic software."}
                ],
                "evidence_items": [
                    {
                        "id": "resume-evidence",
                        "kind": "resume_fact",
                        "text": "Built synthetic software.",
                        "excerpt": "Built synthetic software.",
                        "page_number": 1,
                    }
                ],
                "requirements": [],
            },
        )
        session.add(version)
        conversation = Conversation(workspace_id=workspace.id)
        session.add(conversation)
        await session.flush()
        return version.id, conversation.id


async def _delete_owner(
    session_factory: async_sessionmaker[AsyncSession], owner_id: UUID
) -> None:
    """Remove synthetic rows before deleting versions retained by turn snapshots."""
    async with session_factory() as session, session.begin():
        workspace_ids = select(Workspace.id).where(Workspace.owner_user_id == owner_id)
        conversation_ids = select(Conversation.id).where(
            Conversation.workspace_id.in_(workspace_ids)
        )
        turn_ids = select(Turn.id).where(Turn.conversation_id.in_(conversation_ids))
        await session.execute(
            delete(TurnSource).where(TurnSource.turn_id.in_(turn_ids))
        )
        await session.execute(
            delete(Workspace).where(Workspace.owner_user_id == owner_id)
        )


def _request(request_id: UUID, resume_id: UUID) -> SendTurnApiRequest:
    """Build a resume-only synthetic turn request."""
    return SendTurnApiRequest(
        clientTurnId=request_id,
        question="Summarize the synthetic resume.",
        resumeSourceVersionId=resume_id,
        jobDescriptionSourceVersionIds=[],
    )


@pytest.mark.asyncio
async def test_postgres_conversation_lock_serializes_distinct_turn_claims() -> None:
    """Verify the service's FOR UPDATE lease allows only one active turn."""
    engine = create_engine(Settings())
    session_factory = create_session_factory(engine)
    owner_id = uuid4()
    resume_id, conversation_id = await _seed_resume_workspace(session_factory, owner_id)
    barrier = asyncio.Barrier(2)

    async def claim(request_id: UUID) -> str:
        await barrier.wait()
        async with session_factory() as session:
            try:
                await _claim_turn(
                    session,
                    Principal(user_id=owner_id),
                    Settings(),
                    conversation_id,
                    _request(request_id, resume_id),
                )
            except TurnConflictError:
                return "conflict"
            return "claimed"

    try:
        outcomes = await asyncio.gather(claim(uuid4()), claim(uuid4()))
        assert sorted(outcomes) == ["claimed", "conflict"]
        async with session_factory() as session:
            active_count = await session.scalar(
                select(func.count(Turn.id)).where(
                    Turn.conversation_id == conversation_id,
                    Turn.status == "processing",
                )
            )
        assert active_count == 1
    finally:
        await _delete_owner(session_factory, owner_id)
        await engine.dispose()


@pytest.mark.asyncio
async def test_postgres_failed_turn_retry_respects_other_active_turn() -> None:
    """Reject a failed-key retry while another request owns the conversation."""
    engine = create_engine(Settings())
    session_factory = create_session_factory(engine)
    owner_id = uuid4()
    resume_id, conversation_id = await _seed_resume_workspace(session_factory, owner_id)
    failed_request_id = uuid4()
    try:
        async with session_factory() as session, session.begin():
            failed = Turn(
                conversation_id=conversation_id,
                request_id=failed_request_id,
                sequence=1,
                question="Summarize the synthetic resume.",
                status="failed",
                error_code="inference_unavailable",
            )
            active = Turn(
                conversation_id=conversation_id,
                request_id=uuid4(),
                sequence=2,
                question="Another synthetic question.",
                status="processing",
                processing_started_at=datetime.now(UTC),
            )
            session.add_all([failed, active])
            await session.flush()
            session.add(
                TurnSource(
                    turn_id=failed.id,
                    document_version_id=resume_id,
                    source_kind="resume",
                    position=0,
                )
            )

        async with session_factory() as session:
            with pytest.raises(TurnConflictError, match="Another question"):
                await _claim_turn(
                    session,
                    Principal(user_id=owner_id),
                    Settings(),
                    conversation_id,
                    _request(failed_request_id, resume_id),
                )
    finally:
        await _delete_owner(session_factory, owner_id)
        await engine.dispose()


@pytest.mark.asyncio
async def test_postgres_concurrent_workspace_creation_uses_unique_constraint() -> None:
    """Recover the simultaneous first-workspace unique-key race safely."""
    engine = create_engine(Settings())
    session_factory = create_session_factory(engine)
    owner_id = uuid4()
    principal = Principal(user_id=owner_id)
    barrier = asyncio.Barrier(2)

    async def create() -> ConversationResponse:
        await barrier.wait()
        async with session_factory() as session:
            return await create_conversation(session, principal, uuid4())

    try:
        results = await asyncio.gather(create(), create())
        assert len(results) == 2
        async with session_factory() as session:
            count = await session.scalar(
                select(func.count(Workspace.id)).where(
                    Workspace.owner_user_id == owner_id
                )
            )
        assert count == 1
    finally:
        await _delete_owner(session_factory, owner_id)
        await engine.dispose()


@pytest.mark.asyncio
async def test_postgres_stale_upload_attempt_cannot_finalize_newer_retry() -> None:
    """Use two database claims to ensure an older upload cannot win the row."""
    engine = create_engine(Settings())
    session_factory = create_session_factory(engine)
    owner_id = uuid4()
    resume_id, _conversation_id = await _seed_resume_workspace(
        session_factory, owner_id
    )
    output = BytesIO()
    writer = PdfWriter()
    writer.add_blank_page(width=612, height=792)
    writer.write(output)
    pdf_data = output.getvalue()
    version_id = uuid4()

    class ControlledStorage:
        """Release concurrent uploads in a test-selected order."""

        def __init__(self) -> None:
            self.started = [asyncio.Event(), asyncio.Event()]
            self.release = [asyncio.Event(), asyncio.Event()]
            self.calls = 0

        async def put(self, _key: str, _data: bytes, _sha256: str) -> None:
            index = self.calls
            self.calls += 1
            self.started[index].set()
            await self.release[index].wait()

        async def get(self, _key: str) -> bytes:
            return b""

        async def delete(self, _key: str) -> None:
            return None

        async def presigned_get_url(self, _key: str) -> str:
            return "https://storage.example.test/synthetic"

    storage = ControlledStorage()
    async with session_factory() as session:
        resume = await session.get(DocumentVersion, resume_id)
        assert resume is not None
        session.add(
            DocumentVersion(
                id=version_id,
                source_id=resume.source_id,
                version=2,
                filename="synthetic-replacement.pdf",
                status="failed",
                error_code="storage_upload_failed",
                object_key=f"verification/{version_id}.pdf",
                sha256=hashlib.sha256(pdf_data).hexdigest(),
                byte_size=len(pdf_data),
                page_count=1,
                is_active=False,
            )
        )
        await session.commit()

    async def retry() -> SourceVersionResponse:
        async with session_factory() as session:
            return await retry_source_upload(
                session,
                Principal(user_id=owner_id),
                storage,
                Settings(),
                version_id,
                data=pdf_data,
                filename="synthetic-replacement.pdf",
                content_type="application/pdf",
            )

    first = asyncio.create_task(retry())
    second: asyncio.Task[SourceVersionResponse] | None = None
    try:
        await storage.started[0].wait()
        second = asyncio.create_task(retry())
        await storage.started[1].wait()
        storage.release[0].set()
        await first
        async with session_factory() as session:
            uploading = await session.get(DocumentVersion, version_id)
            assert uploading is not None
            assert uploading.status == "uploading"
            assert uploading.upload_attempt_id is not None
        storage.release[1].set()
        result = await second
        assert result.status == "processing"
    finally:
        for release in storage.release:
            release.set()
        if second is None:
            await asyncio.gather(first, return_exceptions=True)
        else:
            await asyncio.gather(first, second, return_exceptions=True)
        await _delete_owner(session_factory, owner_id)
        await engine.dispose()


@pytest.mark.asyncio
async def test_postgres_late_upload_cleanup_failure_keeps_deletion_pending() -> None:
    """Keep a tombstone if a late upload recreates an object during deletion."""
    engine = create_engine(Settings())
    session_factory = create_session_factory(engine)
    owner_id = uuid4()
    attempt_id = uuid4()
    version_id, _conversation_id = await _seed_resume_workspace(
        session_factory, owner_id
    )
    async with session_factory() as session, session.begin():
        version = await session.get(DocumentVersion, version_id)
        assert version is not None
        version.status = "uploading"
        version.upload_attempt_id = attempt_id
        source_id = version.source_id
        object_key = version.object_key

    class Storage:
        """Gate the source delete and fail the late upload cleanup."""

        def __init__(self) -> None:
            self.delete_started = asyncio.Event()
            self.allow_delete_to_finish = asyncio.Event()
            self.delete_calls = 0
            self.object_exists = True

        async def delete(self, key: str) -> None:
            assert key == object_key
            self.delete_calls += 1
            if self.delete_calls == 1:
                self.object_exists = False
                self.delete_started.set()
                await self.allow_delete_to_finish.wait()
                return
            raise StorageError("synthetic late cleanup failure")

    storage = Storage()

    async def delete_source() -> None:
        async with session_factory() as session:
            await source_service.delete_source(
                session, Principal(owner_id), storage, source_id
            )

    deletion_task: asyncio.Task[None] | None = None
    try:
        deletion_task = asyncio.create_task(delete_source())
        await asyncio.wait_for(storage.delete_started.wait(), timeout=5)
        storage.object_exists = True
        async with session_factory() as session:
            response, cleanup_key = await source_service.finish_upload_attempt(
                session,
                version_id,
                owner_id,
                object_key,
                attempt_id,
                uploaded=True,
            )
        assert response is None
        assert cleanup_key == object_key
        async with session_factory() as session:
            with pytest.raises(SourceDeletionPendingError):
                await source_service.remove_cancelled_upload(
                    session, storage, version_id, object_key
                )
        storage.allow_delete_to_finish.set()
        await deletion_task
        async with session_factory() as session:
            version = await session.get(DocumentVersion, version_id)
            assert version is not None
            assert version.status == "deletion_pending"
            assert version.upload_attempt_id == attempt_id
            assert storage.object_exists is True
    finally:
        storage.allow_delete_to_finish.set()
        if deletion_task is not None and not deletion_task.done():
            await deletion_task
        await _delete_owner(session_factory, owner_id)
        await engine.dispose()


@pytest.mark.asyncio
async def test_postgres_processing_lock_refreshes_a_stale_orm_row(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Read the committed processing lease after a competing PostgreSQL update."""
    engine = create_engine(Settings())
    session_factory = create_session_factory(engine)
    owner_id = uuid4()
    resume_id, _conversation_id = await _seed_resume_workspace(
        session_factory, owner_id
    )
    first_read = asyncio.Event()
    allow_lock = asyncio.Event()
    claimant_task: asyncio.Task[object] | None = None
    original_lookup = source_service.get_source_for_owner

    async def delayed_lookup(
        session: AsyncSession,
        version_id: UUID,
        principal: Principal,
        *,
        include_deleted: bool = False,
    ) -> tuple[DocumentVersion, Source]:
        result = await original_lookup(
            session,
            version_id,
            principal,
            include_deleted=include_deleted,
        )
        if asyncio.current_task() is claimant_task:
            first_read.set()
            await allow_lock.wait()
        return result

    monkeypatch.setattr(source_service, "get_source_for_owner", delayed_lookup)
    stale_attempt = uuid4()
    current_attempt = uuid4()
    try:
        async with session_factory() as session, session.begin():
            version = await session.get(DocumentVersion, resume_id)
            assert version is not None
            version.status = "processing"
            version.processing_attempt_id = stale_attempt
            version.processing_started_at = datetime.now(UTC)

        async def claim() -> object:
            async with session_factory() as session:
                return await claim_processing(
                    session,
                    resume_id,
                    Principal(user_id=owner_id),
                    lease_seconds=300,
                )

        claimant_task = asyncio.create_task(claim())
        await first_read.wait()
        async with session_factory() as session, session.begin():
            version = await session.get(DocumentVersion, resume_id)
            assert version is not None
            version.status = "extracting"
            version.processing_attempt_id = current_attempt
            version.processing_started_at = datetime.now(UTC)

        allow_lock.set()
        with pytest.raises(SourceConflictError, match="already in progress"):
            await claimant_task

        async with session_factory() as session:
            current = await session.get(DocumentVersion, resume_id)
            assert current is not None
            assert current.status == "extracting"
            assert current.processing_attempt_id == current_attempt
    finally:
        allow_lock.set()
        if claimant_task is not None:
            await asyncio.gather(claimant_task, return_exceptions=True)
        await _delete_owner(session_factory, owner_id)
        await engine.dispose()
