"""FastAPI application factory, resource lifecycle, and exception translation."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.api.conversations import router as conversations_router
from app.api.sources import router as sources_router
from app.auth import Authenticator, JwtAuthenticator
from app.database import create_engine, create_session_factory
from app.errors import (
    ApplicationError,
    AuthenticationRequiredError,
    ConversationNotFoundError,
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
from app.request_limits import RequestBodyTooLargeError, UploadBodyLimitMiddleware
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
    app.add_middleware(
        UploadBodyLimitMiddleware,
        max_bytes=config.max_pdf_size_bytes + 64 * 1024,
    )
    app.state.settings = config
    app.include_router(sources_router)
    app.include_router(conversations_router)

    @app.exception_handler(ApplicationError)
    async def handle_application_error(
        _request: Request, error: ApplicationError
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
        return JSONResponse(
            status_code=status_code,
            content={"error": {"code": error.code, "message": error.message}},
        )

    @app.exception_handler(RequestBodyTooLargeError)
    async def handle_large_request(
        _request: Request, _error: RequestBodyTooLargeError
    ) -> JSONResponse:
        """Return the stable size-limit error from streamed multipart requests."""
        return JSONResponse(
            status_code=413,
            content={
                "error": {
                    "code": "request_too_large",
                    "message": "The upload exceeds the request limit.",
                }
            },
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
