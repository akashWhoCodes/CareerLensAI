# Copyright (C) 2026 Akash Srikanth
# SPDX-License-Identifier: AGPL-3.0-only
"""Track the upload attempt allowed to finalize a source version.

Revision ID: 0006_document_upload_attempts
Revises: 0005_runtime_access_all_tables
Create Date: 2026-11-29
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0006_document_upload_attempts"
down_revision: str | None = "0005_runtime_access_all_tables"
branch_labels: str | Sequence[str] | None = None
depends_on: str | None = None


def upgrade() -> None:
    """Add a nullable token used to reject stale upload finalization."""
    op.add_column(
        "document_versions",
        sa.Column("upload_attempt_id", sa.Uuid(as_uuid=True), nullable=True),
    )


def downgrade() -> None:
    """Remove the upload attempt token."""
    op.drop_column("document_versions", "upload_attempt_id")
