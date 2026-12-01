# Copyright (C) 2026 Akash Srikanth
# SPDX-License-Identifier: AGPL-3.0-only
"""Grant the runtime role access to all application tables.

Revision ID: 0005_runtime_access_all_tables
Revises: 0004_conversation_rls
Create Date: 2026-11-29
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import context, op
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.pool import NullPool

revision: str = "0005_runtime_access_all_tables"
down_revision: str | None = "0004_conversation_rls"
branch_labels: str | Sequence[str] | None = None
depends_on: str | None = None

TABLES = (
    "workspaces",
    "document_sources",
    "document_versions",
    "conversations",
    "turns",
    "turn_sources",
)
POLICY_NAME = "careerlens_runtime_access"
PRIVILEGES = "SELECT, INSERT, UPDATE, DELETE"


def _runtime_role() -> str:
    """Resolve the runtime role without logging either database URL."""
    from app.settings import Settings

    runtime_url = make_url(Settings().database_url.get_secret_value())
    if context.is_offline_mode():
        role = runtime_url.username
    else:
        connectable = create_engine(
            runtime_url, poolclass=NullPool, hide_parameters=True
        )
        try:
            with connectable.connect() as connection:
                role = connection.scalar(text("SELECT current_user"))
        finally:
            connectable.dispose()
    if not isinstance(role, str) or not role:
        raise RuntimeError("Could not determine the runtime PostgreSQL role")
    return role


def upgrade() -> None:
    """Add idempotent table grants and non-destructive runtime policies."""
    if op.get_bind().dialect.name != "postgresql":
        return
    preparer = op.get_bind().dialect.identifier_preparer
    role = preparer.quote_identifier(_runtime_role())
    op.execute(f"GRANT USAGE ON SCHEMA public TO {role}")
    for table in TABLES:
        op.execute(f"GRANT {PRIVILEGES} ON TABLE public.{table} TO {role}")
        op.execute(f"ALTER TABLE public.{table} ENABLE ROW LEVEL SECURITY")
        # These are fixed identifiers from TABLES and the quoted runtime DB role.
        op.execute(
            "DO $$ BEGIN "  # noqa: S608
            "IF NOT EXISTS (SELECT 1 FROM pg_policies "
            "WHERE schemaname = 'public' "
            f"AND tablename = '{table}' AND policyname = '{POLICY_NAME}') THEN "
            f"CREATE POLICY {POLICY_NAME} ON public.{table} TO {role} "
            "USING (true) WITH CHECK (true); "
            "END IF; END $$"
        )


def downgrade() -> None:
    """Drop only this revision's policy, leaving RLS enabled to fail closed."""
    if op.get_bind().dialect.name != "postgresql":
        return
    for table in TABLES:
        op.execute(f"DROP POLICY IF EXISTS {POLICY_NAME} ON public.{table}")
