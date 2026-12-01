# Copyright (C) 2026 Akash Srikanth
# SPDX-License-Identifier: AGPL-3.0-only
"""Apply the backend access policy to conversation tables.

Revision ID: 0004_conversation_rls
Revises: 0003_runtime_conversation_grants
Create Date: 2026-11-29
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import context, op
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.pool import NullPool

revision: str = "0004_conversation_rls"
down_revision: str | None = "0003_runtime_conversation_grants"
branch_labels: str | Sequence[str] | None = None
depends_on: str | None = None

TABLES = ("conversations", "turns", "turn_sources")
POLICY_NAME = "careerlens_backend_access"


def _runtime_role() -> str:
    """Resolve the effective runtime role without exposing its connection URL."""
    from app.settings import Settings

    runtime_url = make_url(Settings().database_url.get_secret_value())
    if context.is_offline_mode():
        role = runtime_url.username
    else:
        connectable = create_engine(runtime_url, poolclass=NullPool)
        try:
            with connectable.connect() as connection:
                role = connection.scalar(text("SELECT current_user"))
        finally:
            connectable.dispose()
    if not isinstance(role, str) or not role:
        raise RuntimeError("Could not determine the runtime PostgreSQL role")
    return role


def upgrade() -> None:
    """Enable row-level security and allow the backend role to access rows."""
    if op.get_bind().dialect.name != "postgresql":
        return
    preparer = op.get_bind().dialect.identifier_preparer
    role = preparer.quote_identifier(_runtime_role())
    for table in TABLES:
        op.execute(f"ALTER TABLE public.{table} ENABLE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY {POLICY_NAME} ON public.{table} TO {role} "
            "USING (true) WITH CHECK (true)"
        )


def downgrade() -> None:
    """Remove backend policies while leaving RLS enabled to fail closed."""
    if op.get_bind().dialect.name != "postgresql":
        return
    for table in TABLES:
        op.execute(f"DROP POLICY {POLICY_NAME} ON public.{table}")
