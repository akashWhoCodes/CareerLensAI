# Copyright (C) 2026 Akash Srikanth
# SPDX-License-Identifier: AGPL-3.0-only
"""Migration and Uvicorn loop checks for Windows PostgreSQL support."""

from __future__ import annotations

import asyncio
import sqlite3
import sys
from io import StringIO
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from uvicorn.config import Config as UvicornConfig

from app.database import create_engine
from app.settings import Settings

BACKEND_DIRECTORY = Path(__file__).resolve().parents[1]


def test_sqlite_migration_uses_sync_engine_and_migration_url(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Run SQLite migrations synchronously using the separate migration URL."""
    database_file = tmp_path / "migrations.db"
    monkeypatch.chdir(BACKEND_DIRECTORY)
    monkeypatch.setenv("DATABASE_URL", "sqlite+aiosqlite:///:memory:")
    monkeypatch.setenv(
        "MIGRATION_DATABASE_URL",
        f"sqlite+aiosqlite:///{database_file.as_posix()}",
    )

    def reject_asyncio_run(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("Alembic migrations must not start an asyncio loop")

    monkeypatch.setattr(asyncio, "run", reject_asyncio_run)
    command.upgrade(Config(str(BACKEND_DIRECTORY / "alembic.ini")), "head")

    with sqlite3.connect(database_file) as connection:
        tables = {
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            )
        }
    assert {
        "alembic_version",
        "workspaces",
        "document_sources",
        "document_versions",
        "conversations",
        "turns",
        "turn_sources",
    } <= tables


def test_postgres_migration_grants_runtime_table_privileges(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Render least-privilege grants for the separate runtime role."""
    monkeypatch.chdir(BACKEND_DIRECTORY)
    monkeypatch.setenv(
        "DATABASE_URL", "postgresql+psycopg://runtime_app@localhost/careerlens"
    )
    monkeypatch.setenv(
        "MIGRATION_DATABASE_URL",
        "postgresql+psycopg://schema_owner@localhost/careerlens",
    )
    output = StringIO()
    config = Config(str(BACKEND_DIRECTORY / "alembic.ini"), output_buffer=output)

    command.upgrade(config, "head", sql=True)

    sql = output.getvalue()
    assert 'GRANT USAGE ON SCHEMA public TO "runtime_app"' in sql
    for table in (
        "workspaces",
        "document_sources",
        "document_versions",
        "conversations",
        "turns",
        "turn_sources",
    ):
        assert (
            f"GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.{table} "
            'TO "runtime_app"'
        ) in sql
        assert f"ALTER TABLE public.{table} ENABLE ROW LEVEL SECURITY" in sql
        assert (
            f"AND tablename = '{table}' AND policyname = 'careerlens_runtime_access'"
        ) in sql
        assert (
            f"CREATE POLICY careerlens_runtime_access ON public.{table} "
            'TO "runtime_app" USING (true) WITH CHECK (true)'
        ) in sql


def test_alembic_revision_ids_fit_version_column() -> None:
    """Keep every revision ID within Alembic's default 32-character column."""
    config = Config(str(BACKEND_DIRECTORY / "alembic.ini"))
    revisions = ScriptDirectory.from_config(config).walk_revisions()

    assert all(len(revision.revision) <= 32 for revision in revisions)


@pytest.mark.skipif(
    sys.platform != "win32", reason="Requires Windows event-loop behavior"
)
def test_windows_uvicorn_reload_supports_async_psycopg_runtime() -> None:
    """Use SelectorEventLoop with the runtime's async psycopg SQLAlchemy engine."""
    config = UvicornConfig("app.main:app", reload=True, loop="auto")
    loop_factory = config.get_loop_factory()
    assert loop_factory is not None

    loop = loop_factory()
    engine = create_engine(
        Settings(database_url="postgresql+psycopg://localhost/careerlens")
    )
    try:
        assert isinstance(loop, asyncio.SelectorEventLoop)
        assert engine.dialect.driver == "psycopg"
        assert engine.dialect.is_async
    finally:
        loop.run_until_complete(engine.dispose())
        loop.close()
