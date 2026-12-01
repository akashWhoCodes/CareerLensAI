# Copyright (C) 2026 Akash Srikanth
# SPDX-License-Identifier: AGPL-3.0-only
"""Create owner-scoped workspace and immutable document versions.

Revision ID: 0001_source_versions
Revises:
Create Date: 2026-11-28
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0001_source_versions"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

document_json = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def upgrade() -> None:
    """Create workspace, source, and immutable document-version tables."""
    op.create_table(
        "workspaces",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("owner_user_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_workspaces_owner_user_id", "workspaces", ["owner_user_id"], unique=True
    )

    op.create_table(
        "document_sources",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("workspace_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("kind", sa.String(length=24), nullable=False),
        sa.Column("display_name", sa.String(length=255), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "kind IN ('resume', 'job_description')", name="ck_sources_kind"
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"], ["workspaces.id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_document_sources_workspace_id", "document_sources", ["workspace_id"]
    )
    op.create_index(
        "uq_document_sources_live_resume",
        "document_sources",
        ["workspace_id"],
        unique=True,
        postgresql_where=sa.text("kind = 'resume' AND deleted_at IS NULL"),
        sqlite_where=sa.text("kind = 'resume' AND deleted_at IS NULL"),
    )

    op.create_table(
        "document_versions",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("source_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("filename", sa.String(length=255), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("processing_attempt_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("processing_started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("object_key", sa.String(length=512), nullable=False),
        sa.Column("sha256", sa.String(length=64), nullable=False),
        sa.Column("byte_size", sa.Integer(), nullable=False),
        sa.Column("page_count", sa.Integer(), nullable=False),
        sa.Column("processed_document", document_json, nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("error_code", sa.String(length=80), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ready_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("version > 0", name="ck_document_versions_positive_version"),
        sa.CheckConstraint(
            "status IN ('uploading', 'processing', 'extracting', 'ready', "
            "'failed', 'deleted', 'deletion_pending')",
            name="ck_document_versions_status",
        ),
        sa.ForeignKeyConstraint(
            ["source_id"], ["document_sources.id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("object_key", name="uq_document_versions_object_key"),
        sa.UniqueConstraint(
            "source_id", "version", name="uq_document_versions_source_version"
        ),
    )
    op.create_index(
        "ix_document_versions_source_id", "document_versions", ["source_id"]
    )
    op.create_index("ix_document_versions_status", "document_versions", ["status"])
    op.create_index(
        "uq_document_versions_active_source",
        "document_versions",
        ["source_id"],
        unique=True,
        postgresql_where=sa.text("is_active IS TRUE"),
        sqlite_where=sa.text("is_active = 1"),
    )


def downgrade() -> None:
    """Drop the source-version schema in reverse dependency order."""
    op.drop_index("uq_document_versions_active_source", table_name="document_versions")
    op.drop_index("ix_document_versions_status", table_name="document_versions")
    op.drop_index("ix_document_versions_source_id", table_name="document_versions")
    op.drop_table("document_versions")
    op.drop_index("uq_document_sources_live_resume", table_name="document_sources")
    op.drop_index("ix_document_sources_workspace_id", table_name="document_sources")
    op.drop_table("document_sources")
    op.drop_index("ix_workspaces_owner_user_id", table_name="workspaces")
    op.drop_table("workspaces")
