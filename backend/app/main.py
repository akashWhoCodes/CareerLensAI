from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.api.sources import ApiError
from app.api.sources import router as sources_router
from app.auth import Authenticator, JwtAuthenticator
from app.database import create_engine, create_session_factory
from app.request_limits import RequestBodyTooLarge, UploadBodyLimitMiddleware
from app.services.processor import DocumentProcessor, OpenAIDocumentProcessor
from app.services.storage import DocumentStorage, S3Storage
from app.settings import Settings


def create_app(
    *,
    settings: Settings | None = None,
    session_factory: async_sessionmaker[AsyncSession] | None = None,
    storage: DocumentStorage | None = None,
    processor: DocumentProcessor | None = None,
    authenticator: Authenticator | None = None,
) -> FastAPI:
    config = settings or Settings()
    if session_factory is None:
        engine = create_engine(config)
        sessions = create_session_factory(engine)
    else:
        engine = None
        sessions = session_factory

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        try:
            yield
        finally:
            if engine is not None:
                await engine.dispose()
            if isinstance(_app.state.processor, OpenAIDocumentProcessor):
                await _app.state.processor.close()
            if isinstance(_app.state.storage, S3Storage):
                _app.state.storage.close()

    app = FastAPI(title="CareerLensAI API", version="0.1.0", lifespan=lifespan)
    app.add_middleware(
        UploadBodyLimitMiddleware,
        max_bytes=config.max_pdf_size_bytes + 64 * 1024,
    )
    app.state.settings = config
    app.state.session_factory = sessions
    app.state.storage = storage if storage is not None else S3Storage(config)
    app.state.processor = processor if processor is not None else OpenAIDocumentProcessor(config)
    app.state.authenticator = (
        authenticator if authenticator is not None else JwtAuthenticator(config)
    )
    app.include_router(sources_router)

    @app.exception_handler(ApiError)
    async def handle_api_error(_request: Request, error: ApiError) -> JSONResponse:
        return JSONResponse(
            status_code=error.status_code,
            content={"error": {"code": error.code, "message": error.message}},
        )

    @app.exception_handler(RequestBodyTooLarge)
    async def handle_large_request(_request: Request, _error: RequestBodyTooLarge) -> JSONResponse:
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
        return {"status": "ok"}

    return app


app = create_app()
