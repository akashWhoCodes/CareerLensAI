# Copyright (C) 2026 Akash Srikanth
# SPDX-License-Identifier: AGPL-3.0-only
"""Typed SQLAlchemy persistence models for workspaces and document sources."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any, Literal
from uuid import UUID, uuid4

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
    Uuid,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

JsonDocument = JSON().with_variant(JSONB(), "postgresql")
SourceKind = Literal["resume", "job_description"]
DocumentStatus = Literal[
    "uploading",
    "processing",
    "extracting",
    "ready",
    "failed",
    "deleted",
    "deletion_pending",
]
TurnStatus = Literal["processing", "completed", "failed"]


def utcnow() -> datetime:
    """Return an aware UTC timestamp for application-managed creation times."""
    return datetime.now(UTC)


class Base(DeclarativeBase):
    """Base metadata shared by ORM models and Alembic autogeneration."""

    pass


class Workspace(Base):
    """One workspace owned by a verified authentication subject."""

    __tablename__ = "workspaces"

    id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid4
    )
    owner_user_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), unique=True, index=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow
    )
    sources: Mapped[list[Source]] = relationship(
        back_populates="workspace", lazy="raise"
    )
    conversations: Mapped[list[Conversation]] = relationship(
        back_populates="workspace", lazy="raise"
    )


class Source(Base):
    """Logical resume or job-description source with a soft-delete tombstone."""

    __tablename__ = "document_sources"
    __table_args__ = (
        CheckConstraint(
            "kind IN ('resume', 'job_description')", name="ck_sources_kind"
        ),
        Index(
            "uq_document_sources_live_resume",
            "workspace_id",
            unique=True,
            postgresql_where=text("kind = 'resume' AND deleted_at IS NULL"),
            sqlite_where=text("kind = 'resume' AND deleted_at IS NULL"),
        ),
    )

    id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid4
    )
    workspace_id: Mapped[UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), index=True
    )
    kind: Mapped[SourceKind] = mapped_column(String(24))
    display_name: Mapped[str] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow
    )
    deleted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    workspace: Mapped[Workspace] = relationship(back_populates="sources", lazy="raise")
    versions: Mapped[list[DocumentVersion]] = relationship(
        back_populates="source", lazy="raise"
    )


class DocumentVersion(Base):
    """Immutable source version and its storage and processing state."""

    __tablename__ = "document_versions"
    __table_args__ = (
        UniqueConstraint(
            "source_id", "version", name="uq_document_versions_source_version"
        ),
        UniqueConstraint("object_key", name="uq_document_versions_object_key"),
        Index(
            "uq_document_versions_active_source",
            "source_id",
            unique=True,
            postgresql_where=text("is_active IS TRUE"),
            sqlite_where=text("is_active = 1"),
        ),
        CheckConstraint("version > 0", name="ck_document_versions_positive_version"),
        CheckConstraint(
            "status IN ('uploading', 'processing', 'extracting', 'ready', "
            "'failed', 'deleted', 'deletion_pending')",
            name="ck_document_versions_status",
        ),
    )

    id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid4
    )
    source_id: Mapped[UUID] = mapped_column(
        ForeignKey("document_sources.id", ondelete="CASCADE"), index=True
    )
    version: Mapped[int] = mapped_column(Integer)
    filename: Mapped[str] = mapped_column(String(255))
    status: Mapped[DocumentStatus] = mapped_column(String(24), index=True)
    processing_attempt_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True), nullable=True
    )
    upload_attempt_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True), nullable=True
    )
    processing_started_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    object_key: Mapped[str] = mapped_column(String(512))
    sha256: Mapped[str] = mapped_column(String(64))
    byte_size: Mapped[int] = mapped_column(Integer)
    page_count: Mapped[int] = mapped_column(Integer)
    processed_document: Mapped[dict[str, Any] | None] = mapped_column(
        JsonDocument, nullable=True
    )
    is_active: Mapped[bool] = mapped_column(Boolean, default=False)
    error_code: Mapped[str | None] = mapped_column(String(80), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow
    )
    ready_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    source: Mapped[Source] = relationship(back_populates="versions", lazy="raise")


class Conversation(Base):
    """A persisted owner-scoped chat with independent document scope per turn."""

    __tablename__ = "conversations"

    id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid4
    )
    workspace_id: Mapped[UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), index=True
    )
    title: Mapped[str] = mapped_column(String(180), default="New conversation")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow
    )
    workspace: Mapped[Workspace] = relationship(
        back_populates="conversations", lazy="raise"
    )
    turns: Mapped[list[Turn]] = relationship(
        back_populates="conversation",
        cascade="all, delete-orphan",
        lazy="raise",
        order_by="Turn.sequence",
    )


class Turn(Base):
    """One idempotent inference request and its validated structured answer."""

    __tablename__ = "turns"
    __table_args__ = (
        UniqueConstraint(
            "conversation_id", "request_id", name="uq_turns_conversation_request"
        ),
        UniqueConstraint(
            "conversation_id", "sequence", name="uq_turns_conversation_sequence"
        ),
        CheckConstraint("sequence > 0", name="ck_turns_positive_sequence"),
        CheckConstraint(
            "status IN ('processing', 'completed', 'failed')", name="ck_turns_status"
        ),
    )

    id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid4
    )
    conversation_id: Mapped[UUID] = mapped_column(
        ForeignKey("conversations.id", ondelete="CASCADE"), index=True
    )
    request_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True))
    sequence: Mapped[int] = mapped_column(Integer)
    question: Mapped[str] = mapped_column(String(1500))
    status: Mapped[TurnStatus] = mapped_column(String(24), default="processing")
    answer: Mapped[dict[str, Any] | None] = mapped_column(JsonDocument, nullable=True)
    model: Mapped[str | None] = mapped_column(String(120), nullable=True)
    provider_request_id: Mapped[str | None] = mapped_column(String(120), nullable=True)
    input_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    output_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    cached_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    latency_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    processing_attempt_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True), nullable=True
    )
    processing_started_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    error_code: Mapped[str | None] = mapped_column(String(80), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow
    )
    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    conversation: Mapped[Conversation] = relationship(
        back_populates="turns", lazy="raise"
    )
    sources: Mapped[list[TurnSource]] = relationship(
        back_populates="turn", cascade="all, delete-orphan", lazy="raise"
    )


class TurnSource(Base):
    """Immutable source-version association captured when a turn is accepted."""

    __tablename__ = "turn_sources"
    __table_args__ = (
        UniqueConstraint(
            "turn_id", "document_version_id", name="uq_turn_sources_version"
        ),
        UniqueConstraint("turn_id", "position", name="uq_turn_sources_position"),
        CheckConstraint("position >= 0", name="ck_turn_sources_position"),
        CheckConstraint(
            "source_kind IN ('resume', 'job_description')",
            name="ck_turn_sources_kind",
        ),
    )

    id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid4
    )
    turn_id: Mapped[UUID] = mapped_column(
        ForeignKey("turns.id", ondelete="CASCADE"), index=True
    )
    document_version_id: Mapped[UUID] = mapped_column(
        ForeignKey("document_versions.id", ondelete="RESTRICT"), index=True
    )
    source_kind: Mapped[SourceKind] = mapped_column(String(24))
    position: Mapped[int] = mapped_column(Integer)
    turn: Mapped[Turn] = relationship(back_populates="sources", lazy="raise")
    document_version: Mapped[DocumentVersion] = relationship(lazy="raise")
