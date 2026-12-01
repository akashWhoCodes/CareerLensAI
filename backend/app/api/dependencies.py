# Copyright (C) 2026 Akash Srikanth
# SPDX-License-Identifier: AGPL-3.0-only
"""FastAPI dependencies for authenticated requests and application resources."""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import AuthenticationError, Principal
from app.errors import AuthenticationRequiredError, InvalidAccessTokenError
from app.services.inference import ConversationInference
from app.services.processor import DocumentProcessor
from app.services.storage import DocumentStorage
from app.settings import Settings

bearer = HTTPBearer(auto_error=False)


async def current_principal(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> Principal:
    """Authenticate a bearer token and return its verified owner identity."""
    if credentials is None:
        raise AuthenticationRequiredError()
    try:
        return await request.app.state.authenticator.authenticate(
            credentials.credentials
        )
    except AuthenticationError as error:
        raise InvalidAccessTokenError() from error


async def current_session(request: Request) -> AsyncIterator[AsyncSession]:
    """Yield one request-scoped asynchronous database session."""
    async with request.app.state.session_factory() as session:
        yield session


def current_settings(request: Request) -> Settings:
    """Return the immutable process settings used by this application."""
    return request.app.state.settings


def current_storage(request: Request) -> DocumentStorage:
    """Return the process-scoped object storage client."""
    return request.app.state.storage


def current_processor(request: Request) -> DocumentProcessor:
    """Return the process-scoped document processor."""
    return request.app.state.processor


CurrentPrincipal = Annotated[Principal, Depends(current_principal)]
CurrentSession = Annotated[AsyncSession, Depends(current_session)]
CurrentSettings = Annotated[Settings, Depends(current_settings)]
CurrentStorage = Annotated[DocumentStorage, Depends(current_storage)]
CurrentProcessor = Annotated[DocumentProcessor, Depends(current_processor)]


async def current_conversation_inference(request: Request) -> ConversationInference:
    """Return the lifespan-managed conversational inference client."""
    return request.app.state.conversation_inference


CurrentConversationInference = Annotated[
    ConversationInference, Depends(current_conversation_inference)
]
