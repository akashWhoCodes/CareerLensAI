# Copyright (C) 2026 Akash Srikanth
# SPDX-License-Identifier: AGPL-3.0-only
"""Environment-backed API, database, storage, and processing configuration."""

from __future__ import annotations

from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Validated server configuration with sensitive values kept as secrets."""

    model_config = SettingsConfigDict(
        env_file=".env", extra="ignore", case_sensitive=False
    )

    database_url: SecretStr = SecretStr(
        "postgresql+psycopg://careerlens_app:replace-me@localhost:54322/postgres"
    )
    migration_database_url: SecretStr | None = None
    auth_issuer_url: str = "http://localhost:54321/auth/v1"
    auth_jwks_url: str = "http://localhost:54321/auth/v1/.well-known/jwks.json"
    auth_audience: str = "authenticated"
    s3_endpoint_url: str = "http://localhost:54321/storage/v1/s3"
    s3_public_endpoint_url: str | None = None
    s3_region: str = "local"
    s3_addressing_style: Literal["auto", "path", "virtual"] = "path"
    s3_bucket: str = "career-documents"
    s3_access_key_id: SecretStr = SecretStr("stub")
    s3_secret_access_key: SecretStr = SecretStr("")
    openai_api_key: SecretStr = SecretStr("")
    openai_model: str = ""
    max_pdf_size_bytes: int = Field(default=10 * 1024 * 1024, ge=1, le=50 * 1024 * 1024)
    max_pdf_pages: int = Field(default=20, ge=1, le=100)
    presigned_url_ttl_seconds: int = Field(default=300, ge=30, le=3600)
    processing_lease_seconds: int = Field(default=300, ge=180, le=1800)
    max_inference_context_chars: int = Field(default=120_000, ge=10_000, le=500_000)
