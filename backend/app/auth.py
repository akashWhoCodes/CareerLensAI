# Copyright (C) 2026 Akash Srikanth
# SPDX-License-Identifier: AGPL-3.0-only
"""Supabase-compatible JWT verification and authenticated principal types."""

from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass
from typing import Protocol
from uuid import UUID

import jwt
from jwt import PyJWKClient, PyJWTError
from jwt.exceptions import (
    PyJWKClientConnectionError,
    PyJWKClientError,
    PyJWKSetError,
)

from app.errors import IdentityProviderUnavailableError
from app.settings import Settings


class AuthenticationError(ValueError):
    """Raised when a bearer token cannot be verified as an access token."""

    pass


@dataclass(frozen=True)
class Principal:
    """Identity derived only from a verified token subject."""

    user_id: UUID


class Authenticator(Protocol):
    """Interface for asynchronous access-token verification."""

    async def authenticate(self, encoded_token: str) -> Principal:
        """Verify an encoded token and return its subject identity."""
        ...


class _IdentityProviderJwksClient(PyJWKClient):
    """Classify malformed JWKS endpoint responses as provider failures."""

    def fetch_data(self) -> object:
        """Fetch a JSON object or raise the safe identity-provider error."""
        try:
            response = super().fetch_data()
        except (json.JSONDecodeError, UnicodeDecodeError, PyJWKClientError) as error:
            raise IdentityProviderUnavailableError() from error
        if not isinstance(response, dict):
            raise IdentityProviderUnavailableError()
        return response


class JwtAuthenticator:
    """Validate signed JWTs against the configured issuer and JWKS endpoint."""

    def __init__(self, settings: Settings) -> None:
        """Create a cached JWKS client using the configured identity provider."""
        self.settings = settings
        self._jwks = _IdentityProviderJwksClient(
            settings.auth_jwks_url,
            timeout=5,
            cache_keys=False,
            max_cached_keys=16,
            lifespan=300,
        )

    async def authenticate(self, encoded_token: str) -> Principal:
        """Return a principal if signature, issuer, audience, and claims are valid.

        Args:
            encoded_token: Bearer token supplied by the request.

        Raises:
            AuthenticationError: If the token or required claims are invalid.
        """
        try:
            header = jwt.get_unverified_header(encoded_token)
            algorithm = header.get("alg")
            if not isinstance(algorithm, str) or algorithm not in {"ES256", "RS256"}:
                raise AuthenticationError("Invalid access token")
            signing_key = await asyncio.to_thread(
                self._jwks.get_signing_key_from_jwt, encoded_token
            )
            claims = jwt.decode(
                encoded_token,
                signing_key.key,
                algorithms=[algorithm],
                issuer=self.settings.auth_issuer_url,
                audience=self.settings.auth_audience,
                options={"require": ["exp", "iat", "iss", "sub", "aud"]},
            )
            return Principal(user_id=UUID(claims["sub"]))
        except AuthenticationError:
            raise
        except (PyJWKClientConnectionError, PyJWKSetError) as error:
            raise IdentityProviderUnavailableError() from error
        except (PyJWTError, OSError, TimeoutError, ValueError, KeyError) as error:
            raise AuthenticationError("Invalid access token") from error
