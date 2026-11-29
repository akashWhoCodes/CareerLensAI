"""Run credential-safe PostgreSQL, S3, and synthetic-PDF provider checks."""

from __future__ import annotations

import asyncio
import sys
import time
from io import BytesIO
from pathlib import Path
from uuid import uuid4

from pypdf import PdfReader
from sqlalchemy import select

from app.database import create_engine, create_session_factory
from app.models import Workspace
from app.services.processor import OpenAIDocumentProcessor, ProcessorError
from app.services.storage import S3Storage
from app.settings import Settings

REPOSITORY_ROOT = Path(__file__).resolve().parents[2]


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
    finally:
        await engine.dispose()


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
