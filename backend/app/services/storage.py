from __future__ import annotations

import asyncio
from typing import Protocol

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError

from app.settings import Settings


class StorageError(RuntimeError):
    pass


class DocumentStorage(Protocol):
    async def put(self, key: str, data: bytes, sha256: str) -> None: ...

    async def get(self, key: str) -> bytes: ...

    async def delete(self, key: str) -> None: ...

    async def presigned_get_url(self, key: str) -> str: ...


class S3Storage:
    def __init__(self, settings: Settings):
        self.settings = settings
        config = Config(
            connect_timeout=5,
            read_timeout=30,
            retries={"max_attempts": 3, "mode": "standard"},
            s3={"addressing_style": settings.s3_addressing_style},
        )
        client_options = {
            "region_name": settings.s3_region,
            "aws_access_key_id": settings.s3_access_key_id.get_secret_value() or "not-configured",
            "aws_secret_access_key": settings.s3_secret_access_key.get_secret_value()
            or "not-configured",
            "config": config,
        }
        self._client = boto3.client("s3", endpoint_url=settings.s3_endpoint_url, **client_options)
        public_endpoint = settings.s3_public_endpoint_url or settings.s3_endpoint_url
        self._preview_client = (
            self._client
            if public_endpoint == settings.s3_endpoint_url
            else boto3.client("s3", endpoint_url=public_endpoint, **client_options)
        )

    async def put(self, key: str, data: bytes, sha256: str) -> None:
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
        def read_and_close() -> bytes:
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
        try:
            await asyncio.to_thread(
                self._client.delete_object, Bucket=self.settings.s3_bucket, Key=key
            )
        except (BotoCoreError, ClientError) as error:
            raise StorageError("Object deletion failed") from error

    async def presigned_get_url(self, key: str) -> str:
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
        self._client.close()
        if self._preview_client is not self._client:
            self._preview_client.close()
