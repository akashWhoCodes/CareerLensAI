# Copyright (C) 2026 Akash Srikanth
# SPDX-License-Identifier: AGPL-3.0-only
"""Private S3-compatible document storage operations using boto3."""

from __future__ import annotations

import asyncio
from typing import Protocol

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError

from app.settings import Settings


class StorageError(RuntimeError):
    """Raised when an object storage operation fails."""

    pass


class DocumentStorage(Protocol):
    """Asynchronous storage operations used by the source service."""

    async def put(self, key: str, data: bytes, sha256: str) -> None:
        """Store PDF bytes under an opaque key with a content digest."""
        ...

    async def get(self, key: str) -> bytes:
        """Read the stored object bytes for processing."""
        ...

    async def delete(self, key: str) -> None:
        """Delete one object from private storage."""
        ...

    async def presigned_get_url(self, key: str) -> str:
        """Sign a short-lived GET URL for an already-authorized object."""
        ...


class S3Storage:
    """Run synchronous S3 SDK calls off the async event loop."""

    def __init__(self, settings: Settings) -> None:
        """Create internal and browser-reachable signing clients from settings."""
        self.settings = settings
        config = Config(
            connect_timeout=5,
            read_timeout=30,
            retries={"max_attempts": 3, "mode": "standard"},
            signature_version="s3v4",
            s3={"addressing_style": settings.s3_addressing_style},
        )
        client_options = {
            "region_name": settings.s3_region,
            "aws_access_key_id": settings.s3_access_key_id.get_secret_value()
            or "not-configured",
            "aws_secret_access_key": settings.s3_secret_access_key.get_secret_value()
            or "not-configured",
            "config": config,
        }
        self._client = boto3.client(
            "s3", endpoint_url=settings.s3_endpoint_url, **client_options
        )
        public_endpoint = settings.s3_public_endpoint_url or settings.s3_endpoint_url
        self._preview_client = (
            self._client
            if public_endpoint == settings.s3_endpoint_url
            else boto3.client("s3", endpoint_url=public_endpoint, **client_options)
        )

    async def put(self, key: str, data: bytes, sha256: str) -> None:
        """Upload bytes with PDF content type and SHA-256 metadata."""
        try:
            await asyncio.to_thread(
                self._client.put_object,
                Bucket=self.settings.s3_bucket,
                Key=key,
                Body=data,
                ContentType="application/pdf",
                Metadata={"sha256": sha256},
            )
        except (BotoCoreError, ClientError) as error:
            raise StorageError("Object upload failed") from error

    async def get(self, key: str) -> bytes:
        """Download an object and close its streaming body before returning."""

        def read_and_close() -> bytes:
            """Read and close a boto3 response body in its worker thread."""
            response = self._client.get_object(Bucket=self.settings.s3_bucket, Key=key)
            body = response["Body"]
            try:
                return body.read()
            finally:
                body.close()

        try:
            return await asyncio.to_thread(read_and_close)
        except (BotoCoreError, ClientError, OSError) as error:
            raise StorageError("Object download failed") from error

    async def delete(self, key: str) -> None:
        """Delete one generated object key without blocking the event loop."""
        try:
            await asyncio.to_thread(
                self._client.delete_object, Bucket=self.settings.s3_bucket, Key=key
            )
        except (BotoCoreError, ClientError) as error:
            raise StorageError("Object deletion failed") from error

    async def presigned_get_url(self, key: str) -> str:
        """Sign an authorized object URL using the browser-facing endpoint."""
        try:
            return await asyncio.to_thread(
                self._preview_client.generate_presigned_url,
                "get_object",
                Params={"Bucket": self.settings.s3_bucket, "Key": key},
                ExpiresIn=self.settings.presigned_url_ttl_seconds,
            )
        except (BotoCoreError, ClientError, ValueError) as error:
            raise StorageError("Preview URL generation failed") from error

    def close(self) -> None:
        """Close the S3 clients when the application lifespan ends."""
        self._client.close()
        if self._preview_client is not self._client:
            self._preview_client.close()
