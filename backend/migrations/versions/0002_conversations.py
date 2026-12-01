# Copyright (C) 2026 Akash Srikanth
# SPDX-License-Identifier: AGPL-3.0-only
"""Add persisted conversations, inference turns, and immutable source snapshots.

Revision ID: 0002_conversations
Revises: 0001_source_versions
Create Date: 2026-11-29
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0002_conversations"
down_revision: str | None = "0001_source_versions"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

document_json = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def upgrade() -> None:
    """Create additive conversation and source-snapshot tables."""
    op.create_table(
        "conversations",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("workspace_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("title", sa.String(length=180), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["workspace_id"], ["workspaces.id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_conversations_workspace_id", "conversations", ["workspace_id"])

    op.create_table(
        "turns",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("conversation_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("request_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("sequence", sa.Integer(), nullable=False),
        sa.Column("question", sa.String(length=1500), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("answer", document_json, nullable=True),
        sa.Column("model", sa.String(length=120), nullable=True),
        sa.Column("provider_request_id", sa.String(length=120), nullable=True),
        sa.Column("input_tokens", sa.Integer(), nullable=True),
        sa.Column("output_tokens", sa.Integer(), nullable=True),
        sa.Column("cached_tokens", sa.Integer(), nullable=True),
        sa.Column("latency_ms", sa.Integer(), nullable=True),
        sa.Column("processing_attempt_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("processing_started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("error_code", sa.String(length=80), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("sequence > 0", name="ck_turns_positive_sequence"),
        sa.CheckConstraint(
            "status IN ('processing', 'completed', 'failed')", name="ck_turns_status"
        ),
        sa.ForeignKeyConstraint(
            ["conversation_id"], ["conversations.id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "conversation_id", "request_id", name="uq_turns_conversation_request"
        ),
        sa.UniqueConstraint(
            "conversation_id", "sequence", name="uq_turns_conversation_sequence"
        ),
    )
    op.create_index("ix_turns_conversation_id", "turns", ["conversation_id"])

    op.create_table(
        "turn_sources",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("turn_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("document_version_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("source_kind", sa.String(length=24), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.CheckConstraint("position >= 0", name="ck_turn_sources_position"),
        sa.CheckConstraint(
            "source_kind IN ('resume', 'job_description')",
            name="ck_turn_sources_kind",
        ),
        sa.ForeignKeyConstraint(["turn_id"], ["turns.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["document_version_id"], ["document_versions.id"], ondelete="RESTRICT"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "turn_id", "document_version_id", name="uq_turn_sources_version"
        ),
        sa.UniqueConstraint("turn_id", "position", name="uq_turn_sources_position"),
    )
    op.create_index("ix_turn_sources_turn_id", "turn_sources", ["turn_id"])
    op.create_index(
        "ix_turn_sources_document_version_id",
        "turn_sources",
        ["document_version_id"],
    )


def downgrade() -> None:
    """Remove only the additive conversation tables in dependency order."""
    op.drop_index("ix_turn_sources_document_version_id", table_name="turn_sources")
    op.drop_index("ix_turn_sources_turn_id", table_name="turn_sources")
    op.drop_table("turn_sources")
    op.drop_index("ix_turns_conversation_id", table_name="turns")
    op.drop_table("turns")
    op.drop_index("ix_conversations_workspace_id", table_name="conversations")
    op.drop_table("conversations")
