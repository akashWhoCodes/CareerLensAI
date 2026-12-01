# Copyright (C) 2026 Akash Srikanth
# SPDX-License-Identifier: AGPL-3.0-only
"""Authenticated workspace and conversation routes."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Body

from app.api.dependencies import (
    CurrentConversationInference,
    CurrentPrincipal,
    CurrentSession,
    CurrentSettings,
)
from app.schemas import (
    ConversationResponse,
    ConversationSummaryResponse,
    CreateConversationRequest,
    SendTurnApiRequest,
    WorkspaceResponse,
)
from app.services import conversations as conversation_service

router = APIRouter(prefix="/api/v1", tags=["conversations"])


@router.get("/workspace", response_model=WorkspaceResponse)
async def get_workspace(
    principal: CurrentPrincipal, session: CurrentSession
) -> WorkspaceResponse:
    """Return the authenticated user's source state and conversation history."""
    return await conversation_service.workspace_snapshot(session, principal)


@router.post("/conversations", status_code=201, response_model=ConversationResponse)
async def create_conversation(
    request: Annotated[CreateConversationRequest, Body()],
    principal: CurrentPrincipal,
    session: CurrentSession,
) -> ConversationResponse:
    """Create one owner-scoped conversation using a client-generated ID."""
    return await conversation_service.create_conversation(
        session, principal, request.id
    )


@router.get("/conversations", response_model=list[ConversationSummaryResponse])
async def list_conversations(
    principal: CurrentPrincipal, session: CurrentSession
) -> list[ConversationSummaryResponse]:
    """List completed conversation history for the authenticated workspace."""
    return await conversation_service.list_conversations(session, principal)


@router.get("/conversations/{conversation_id}", response_model=ConversationResponse)
async def get_conversation(
    conversation_id: UUID,
    principal: CurrentPrincipal,
    session: CurrentSession,
) -> ConversationResponse:
    """Load one conversation without exposing another owner's history."""
    return await conversation_service.get_conversation(
        session, principal, conversation_id
    )


@router.post(
    "/conversations/{conversation_id}/turns",
    response_model=ConversationResponse,
)
async def send_turn(
    conversation_id: UUID,
    request: Annotated[SendTurnApiRequest, Body()],
    principal: CurrentPrincipal,
    session: CurrentSession,
    inference: CurrentConversationInference,
    settings: CurrentSettings,
) -> ConversationResponse:
    """Snapshot ready sources, generate a grounded answer, and return history."""
    return await conversation_service.send_turn(
        session,
        principal,
        inference,
        settings,
        conversation_id,
        request,
    )
