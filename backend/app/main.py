# Copyright (C) 2026 Akash Srikanth
# SPDX-License-Identifier: AGPL-3.0-only
"""FastAPI application factory, resource lifecycle, and exception translation."""

from __future__ import annotations

import logging
import re
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker
from starlette.middleware.base import RequestResponseEndpoint
from starlette.responses import Response

from app.api.conversations import router as conversations_router
from app.api.sources import router as sources_router
from app.auth import Authenticator, JwtAuthenticator
from app.database import create_engine, create_session_factory
from app.errors import (
    ApplicationError,
    AuthenticationRequiredError,
    ConversationNotFoundError,
    FailureCategory,
    IdentityProviderUnavailableError,
    InferenceContextTooLargeError,
    InferenceUnavailableError,
    InvalidAccessTokenError,
    InvalidPdfUploadError,
    ProcessingFailedError,
    SourceConflictError,
    SourceDeletionPendingError,
    SourceNotFoundError,
    StorageUnavailableError,
    TurnConflictError,
    UnverifiableAnswerError,
    UploadTooLargeError,
)
from app.request_limits import UploadBodyLimitMiddleware
from app.services.inference import (
    ConversationInference,
    OpenAIConversationInference,
)
from app.services.processor import DocumentProcessor, OpenAIDocumentProcessor
from app.services.storage import DocumentStorage, S3Storage
from app.settings import Settings

ERROR_STATUS_CODES: dict[type[ApplicationError], int] = {
    AuthenticationRequiredError: 401,
    InvalidAccessTokenError: 401,
    IdentityProviderUnavailableError: 503,
    SourceNotFoundError: 404,
    ConversationNotFoundError: 404,
    InferenceContextTooLargeError: 413,
    UploadTooLargeError: 413,
    InvalidPdfUploadError: 422,
    SourceConflictError: 409,
    StorageUnavailableError: 503,
    ProcessingFailedError: 502,
    SourceDeletionPendingError: 503,
    TurnConflictError: 409,
    InferenceUnavailableError: 502,
    UnverifiableAnswerError: 502,
}

logger = logging.getLogger(__name__)
_REQUEST_ID = re.compile(r"^[A-Fa-f0-9-]{1,64}$")


class AccessLogQueryFilter(logging.Filter):
    """Remove query values from Uvicorn access-log request targets."""

    def filter(self, record: logging.LogRecord) -> bool:
        """Keep the path while dropping all URL query values."""
        if isinstance(record.args, tuple) and len(record.args) >= 3:
            args = list(record.args)
            target = args[2]
            if isinstance(target, str):
                args[2] = target.split("?", 1)[0]
                record.args = tuple(args)
        return True


def create_app(
    *,
    settings: Settings | None = None,
    session_factory: async_sessionmaker[AsyncSession] | None = None,
    storage: DocumentStorage | None = None,
    processor: DocumentProcessor | None = None,
    conversation_inference: ConversationInference | None = None,
    authenticator: Authenticator | None = None,
) -> FastAPI:
    """Build an app whose database and provider resources live with its lifespan."""
    config = settings or Settings()

    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        """Create shared process resources and dispose owned clients on shutdown."""
        engine: AsyncEngine | None = None
        active_processor: DocumentProcessor | None = processor
        active_storage: DocumentStorage | None = storage
        active_conversation_inference = conversation_inference
        try:
            if session_factory is None:
                engine = create_engine(config)
                application.state.session_factory = create_session_factory(engine)
            else:
                application.state.session_factory = session_factory
            active_storage = active_storage or S3Storage(config)
            active_processor = active_processor or OpenAIDocumentProcessor(config)
            active_conversation_inference = (
                active_conversation_inference or OpenAIConversationInference(config)
            )
            application.state.storage = active_storage
            application.state.processor = active_processor
            application.state.conversation_inference = active_conversation_inference
            application.state.authenticator = authenticator or JwtAuthenticator(config)
            yield
        finally:
            if engine is not None:
                await engine.dispose()
            if isinstance(active_processor, OpenAIDocumentProcessor):
                await active_processor.close()
            if isinstance(active_conversation_inference, OpenAIConversationInference):
                await active_conversation_inference.close()
            if isinstance(active_storage, S3Storage):
                active_storage.close()

    app = FastAPI(title="CareerLensAI API", version="0.1.0", lifespan=lifespan)
    access_logger = logging.getLogger("uvicorn.access")
    if not any(
        isinstance(item, AccessLogQueryFilter) for item in access_logger.filters
    ):
        access_logger.addFilter(AccessLogQueryFilter())

    @app.middleware("http")
    async def safe_request_diagnostics(
        request: Request, call_next: RequestResponseEndpoint
    ) -> Response:
        """Correlate requests and log unexpected failures without their contents."""
        supplied_id = request.headers.get("x-request-id", "")
        request_id = supplied_id if _REQUEST_ID.fullmatch(supplied_id) else str(uuid4())
        request.state.request_id = request_id
        try:
            response = await call_next(request)
        except Exception as error:
            route = request.scope.get("route")
            route_path = getattr(route, "path", request.url.path)
            logger.error(
                "request_failed request_id=%s route=%s error_type=%s",
                request_id,
                route_path,
                type(error).__name__,
            )
            response = JSONResponse(
                status_code=500,
                content={
                    "error": {
                        "code": "internal_error",
                        "message": "The request could not be completed.",
                    }
                },
            )
        response.headers["X-Request-ID"] = request_id
        return response

    app.add_middleware(
        UploadBodyLimitMiddleware,
        max_bytes=config.max_pdf_size_bytes + 64 * 1024,
    )
    app.state.settings = config
    app.include_router(sources_router)
    app.include_router(conversations_router)

    @app.exception_handler(ApplicationError)
    async def handle_application_error(
        request: Request, error: ApplicationError
    ) -> JSONResponse:
        """Return stable safe errors without exposing provider exceptions."""
        status_code = ERROR_STATUS_CODES.get(type(error))
        if status_code is None:
            return JSONResponse(
                status_code=500,
                content={
                    "error": {
                        "code": "internal_error",
                        "message": "The request could not be completed.",
                    }
                },
            )
        if isinstance(error, (InferenceUnavailableError, ProcessingFailedError)):
            failure_category = error.failure_category
        elif isinstance(error, UnverifiableAnswerError):
            failure_category = FailureCategory.GROUNDING_VALIDATION
        else:
            failure_category = None
        if failure_category is not None:
            route = request.scope.get("route")
            route_path = getattr(route, "path", request.url.path)
            if (
                isinstance(error, ProcessingFailedError)
                and error.diagnostic_id is not None
            ):
                logger.warning(
                    "api_request_failed request_id=%s route=%s "
                    "status_code=%s error_category=%s diagnostic_id=%s",
                    request.state.request_id,
                    route_path,
                    status_code,
                    failure_category.value,
                    error.diagnostic_id.value,
                )
            else:
                logger.warning(
                    "api_request_failed request_id=%s route=%s "
                    "status_code=%s error_category=%s",
                    request.state.request_id,
                    route_path,
                    status_code,
                    failure_category.value,
                )
        return JSONResponse(
            status_code=status_code,
            content={"error": {"code": error.code, "message": error.message}},
        )

    @app.exception_handler(RequestValidationError)
    async def handle_invalid_request(
        _request: Request, _error: RequestValidationError
    ) -> JSONResponse:
        """Hide framework validation details behind the established API error shape."""
        return JSONResponse(
            status_code=422,
            content={
                "error": {
                    "code": "invalid_request",
                    "message": "The request fields are invalid.",
                }
            },
        )

    @app.get("/healthz", tags=["health"])
    async def health() -> dict[str, str]:
        """Report process health without probing external providers."""
        return {"status": "ok"}

    return app


app = create_app()
