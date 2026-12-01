# Copyright (C) 2026 Akash Srikanth
# SPDX-License-Identifier: AGPL-3.0-only
"""Grant the runtime role access to conversation tables.

Revision ID: 0003_runtime_conversation_grants
Revises: 0002_conversations
Create Date: 2026-11-29
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import context, op
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.pool import NullPool

revision: str = "0003_runtime_conversation_grants"
down_revision: str | None = "0002_conversations"
branch_labels: str | Sequence[str] | None = None
depends_on: str | None = None

TABLES = "public.conversations, public.turns, public.turn_sources"
PRIVILEGES = "SELECT, INSERT, UPDATE, DELETE"


def _runtime_role() -> str:
    """Resolve the effective runtime database role without exposing its URL."""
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


def _grant(statement: str) -> None:
    """Apply SQL with the configured effective role quoted as an identifier."""
    preparer = op.get_bind().dialect.identifier_preparer
    role = preparer.quote_identifier(_runtime_role())
    op.execute(statement.format(tables=TABLES, privileges=PRIVILEGES, role=role))


def upgrade() -> None:
    """Grant only the CRUD operations used on the new conversation tables."""
    if op.get_bind().dialect.name != "postgresql":
        return
    _grant("GRANT {privileges} ON TABLE {tables} TO {role}")


def downgrade() -> None:
    """Remove the privileges introduced by this revision."""
    if op.get_bind().dialect.name != "postgresql":
        return
    _grant("REVOKE {privileges} ON TABLE {tables} FROM {role}")
