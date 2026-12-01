# Copyright (C) 2026 Akash Srikanth
# SPDX-License-Identifier: AGPL-3.0-only
"""Run credential-safe PostgreSQL, S3, and synthetic-PDF provider checks."""

from __future__ import annotations

import asyncio
import sys
import time
from io import BytesIO
from pathlib import Path
from uuid import uuid4

from botocore.exceptions import ClientError
from pypdf import PdfReader
from sqlalchemy import create_engine as create_sync_engine
from sqlalchemy import select, text

from app.database import create_engine, create_session_factory
from app.models import Workspace
from app.services.processor import OpenAIDocumentProcessor, ProcessorError
from app.services.storage import S3Storage, StorageError
from app.settings import Settings

REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
APPLICATION_TABLES = (
    "workspaces",
    "document_sources",
    "document_versions",
    "conversations",
    "turns",
    "turn_sources",
)


async def check_postgres(settings: Settings) -> None:
    """Verify the configured runtime role can write and read in a rollback."""
    engine = create_engine(settings)
    session_factory = create_session_factory(engine)
    owner_id = uuid4()
    try:
        async with session_factory() as session:
            transaction = await session.begin()
            session.add(Workspace(owner_user_id=owner_id))
            await session.flush()
            stored_owner = await session.scalar(
                select(Workspace.owner_user_id).where(
                    Workspace.owner_user_id == owner_id
                )
            )
            if stored_owner != owner_id:
                raise RuntimeError("runtime database read-back failed")
            await transaction.rollback()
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
                    {"table_names": list(APPLICATION_TABLES)},
                )
            ).all()
            if len(rows) != len(APPLICATION_TABLES) or any(
                not all(row[1:]) for row in rows
            ):
                raise RuntimeError("runtime database grants or policies are incomplete")
    finally:
        await engine.dispose()


def check_storage_bucket_versioning(settings: Settings) -> None:
    """Require disabled object versioning for the supported deletion contract."""
    database_url = (
        settings.migration_database_url.get_secret_value()
        if settings.migration_database_url is not None
        and settings.migration_database_url.get_secret_value()
        else settings.database_url.get_secret_value()
    )
    engine = create_sync_engine(database_url, hide_parameters=True)
    try:
        with engine.connect() as connection:
            versioning_status = connection.scalar(
                text(
                    "SELECT versioning_status FROM storage.buckets "
                    "WHERE id = :bucket_id"
                ),
                {"bucket_id": settings.s3_bucket},
            )
        if versioning_status != "DISABLED":
            raise RuntimeError(
                "The configured Supabase Storage bucket must have versioning disabled."
            )
    finally:
        engine.dispose()


async def check_storage(settings: Settings) -> None:
    """Upload, retrieve, presign and remove a short-lived synthetic object."""
    storage = S3Storage(settings)
    key = f"verification/{uuid4()}.pdf"
    synthetic_pdf = b"%PDF-1.4\nCareerLensAI synthetic storage check\n%%EOF\n"
    try:
        await storage.put(key, synthetic_pdf, "synthetic-verification")
        if await storage.get(key) != synthetic_pdf:
            raise RuntimeError("S3 read-back failed")
        preview_url = await storage.presigned_get_url(key)
        if not preview_url.startswith(("http://", "https://")):
            raise RuntimeError("S3 preview signing failed")
        await storage.delete(key)
        try:
            await storage.get(key)
        except StorageError as error:
            client_error = error.__cause__
            if not isinstance(client_error, ClientError) or client_error.response.get(
                "Error", {}
            ).get("Code") not in {"NoSuchKey", "NotFound", "404"}:
                raise
        else:
            raise RuntimeError("S3 deletion left the object accessible")
    finally:
        try:
            await storage.delete(key)
        finally:
            storage.close()


async def check_openai(settings: Settings, repository_root: Path) -> tuple[int, int]:
    """Process one checked-in synthetic resume without retaining provider files."""
    pdf_path = repository_root / "public" / "fixtures" / "maya-chen-resume.pdf"
    data = pdf_path.read_bytes()
    page_count = len(PdfReader(BytesIO(data)).pages)
    processor = OpenAIDocumentProcessor(settings)
    started = time.perf_counter()
    try:
        result = await processor.process_pdf(data, kind="resume", page_count=page_count)
        elapsed_ms = max(0, round((time.perf_counter() - started) * 1000))
        if result.document_kind != "resume" or result.page_count != page_count:
            raise RuntimeError("structured PDF response failed validation")
        return elapsed_ms, page_count
    finally:
        await processor.close()


async def run() -> int:
    """Run all configured live checks and print status-only summaries."""
    settings = Settings()
    checks = (
        ("postgres_runtime_role", check_postgres(settings)),
        ("s3_private_bucket", check_storage(settings)),
    )
    failures = 0
    try:
        check_storage_bucket_versioning(settings)
    except Exception as error:
        failures += 1
        print(f"storage_bucket_versioning: failed ({type(error).__name__})")
    else:
        print("storage_bucket_versioning: passed (DISABLED)")

    for name, check in checks:
        try:
            await check
        except Exception as error:
            failures += 1
            print(f"{name}: failed ({type(error).__name__})")
        else:
            print(f"{name}: passed")

    try:
        latency_ms, pages = await check_openai(settings, REPOSITORY_ROOT)
    except (OSError, ProcessorError, ValueError, RuntimeError) as error:
        failures += 1
        print(f"openai_native_pdf: failed ({type(error).__name__})")
    else:
        print(
            "openai_native_pdf: passed "
            f"model={settings.openai_model} latency_ms={latency_ms} pages={pages}"
        )
    return failures


if __name__ == "__main__":
    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    raise SystemExit(asyncio.run(run()))
