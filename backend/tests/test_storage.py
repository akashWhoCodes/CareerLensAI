# Copyright (C) 2026 Akash Srikanth
# SPDX-License-Identifier: AGPL-3.0-only
"""Storage client configuration regression tests."""

from __future__ import annotations

from urllib.parse import parse_qs, urlsplit

from app.services.storage import S3Storage
from app.settings import Settings


async def test_presigned_get_url_uses_signature_v4() -> None:
    """Use SigV4 query signing for Supabase-compatible presigned URLs."""
    settings = Settings(
        _env_file=None,
        s3_endpoint_url="https://storage.example.test/storage/v1/s3",
        s3_public_endpoint_url="https://storage.example.test/storage/v1/s3",
        s3_region="ap-northeast-1",
        s3_access_key_id="synthetic-access-key",
        s3_secret_access_key="synthetic-secret-key",
        s3_bucket="synthetic-bucket",
    )
    storage = S3Storage(settings)
    try:
        url = await storage.presigned_get_url("synthetic-object.pdf")
    finally:
        storage.close()

    query = parse_qs(urlsplit(url).query)
    assert query["X-Amz-Algorithm"] == ["AWS4-HMAC-SHA256"]
    assert "X-Amz-Signature" in query
    assert "AWSAccessKeyId" not in query
