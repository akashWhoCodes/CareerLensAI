# Copyright (C) 2026 Akash Srikanth
# SPDX-License-Identifier: AGPL-3.0-only
"""Deterministic JWT verification tests using a synthetic signed key."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import uuid4

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import ec

from app.auth import AuthenticationError, JwtAuthenticator
from app.errors import IdentityProviderUnavailableError
from app.settings import Settings


@pytest.fixture
def signing_key() -> tuple[ec.EllipticCurvePrivateKey, ec.EllipticCurvePublicKey]:
    """Create a temporary P-256 key pair for local token verification."""
    private_key = ec.generate_private_key(ec.SECP256R1())
    return private_key, private_key.public_key()


def settings() -> Settings:
    """Return isolated configuration pointing at synthetic test services."""
    return Settings(
        database_url="sqlite+aiosqlite:///./test.db",
        auth_issuer_url="https://auth.example.test/auth/v1",
        auth_jwks_url="https://auth.example.test/auth/v1/.well-known/jwks.json",
        auth_audience="authenticated",
        s3_endpoint_url="http://localhost:9000",
        s3_region="local",
        s3_bucket="documents",
        s3_access_key_id="test-access",
        s3_secret_access_key="test-secret",
        openai_model="test-model",
    )


def token(
    private_key: ec.EllipticCurvePrivateKey,
    *,
    audience: str = "authenticated",
    issuer: str | None = None,
) -> str:
    """Sign a short-lived synthetic access token for a chosen audience."""
    now = datetime.now(UTC)
    return jwt.encode(
        {
            "sub": str(uuid4()),
            "iss": issuer or "https://auth.example.test/auth/v1",
            "aud": audience,
            "iat": now,
            "exp": now + timedelta(minutes=5),
        },
        private_key,
        algorithm="ES256",
        headers={"kid": "test-signing-key"},
    )


@pytest.mark.asyncio
async def test_jwt_authenticator_validates_jwks_signature_and_expected_claims(
    signing_key: tuple[ec.EllipticCurvePrivateKey, ec.EllipticCurvePublicKey],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Accept a valid signature and the configured issuer/audience claims."""
    private_key, public_key = signing_key
    authenticator = JwtAuthenticator(settings())
    monkeypatch.setattr(
        authenticator._jwks,
        "get_signing_key_from_jwt",
        lambda _token: SimpleNamespace(key=public_key, algorithm_name="ES256"),
    )

    principal = await authenticator.authenticate(token(private_key))

    assert principal.user_id


@pytest.mark.asyncio
async def test_jwt_authenticator_rejects_wrong_audience(
    signing_key: tuple[ec.EllipticCurvePrivateKey, ec.EllipticCurvePublicKey],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Reject an otherwise valid token issued for a different audience."""
    private_key, public_key = signing_key
    authenticator = JwtAuthenticator(settings())
    monkeypatch.setattr(
        authenticator._jwks,
        "get_signing_key_from_jwt",
        lambda _token: SimpleNamespace(key=public_key, algorithm_name="ES256"),
    )

    with pytest.raises(AuthenticationError):
        await authenticator.authenticate(token(private_key, audience="admin"))


@pytest.mark.asyncio
async def test_jwks_network_failure_is_distinguished_from_invalid_token(
    signing_key: tuple[ec.EllipticCurvePrivateKey, ec.EllipticCurvePublicKey],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Treat JWKS endpoint connectivity as a retryable provider outage."""
    from jwt.exceptions import PyJWKClientConnectionError

    authenticator = JwtAuthenticator(settings())

    def unavailable(_token: str) -> object:
        raise PyJWKClientConnectionError("private endpoint detail")

    monkeypatch.setattr(authenticator._jwks, "get_signing_key_from_jwt", unavailable)

    with pytest.raises(IdentityProviderUnavailableError):
        await authenticator.authenticate(token(signing_key[0]))


@pytest.mark.asyncio
async def test_jwt_authenticator_rejects_non_string_algorithm_header(
    signing_key: tuple[ec.EllipticCurvePrivateKey, ec.EllipticCurvePublicKey],
) -> None:
    """Return invalid-token handling for an unhashable JWT alg value."""
    parts = token(signing_key[0]).split(".")
    malformed_header = jwt.utils.base64url_encode(
        json.dumps({"alg": [], "kid": "test-signing-key"}).encode()
    ).decode()
    authenticator = JwtAuthenticator(settings())

    with pytest.raises(AuthenticationError):
        await authenticator.authenticate(f"{malformed_header}.{parts[1]}.{parts[2]}")


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "response_error", ["malformed_json", "invalid_utf8", "wrong_shape"]
)
async def test_malformed_jwks_response_is_provider_unavailable(
    signing_key: tuple[ec.EllipticCurvePrivateKey, ec.EllipticCurvePublicKey],
    monkeypatch: pytest.MonkeyPatch,
    response_error: str,
) -> None:
    """Treat an unusable JWKS payload as an identity-provider outage."""
    from jwt import PyJWKClient
    from jwt.exceptions import PyJWKClientError

    authenticator = JwtAuthenticator(settings())

    def malformed(_client: PyJWKClient) -> object:
        if response_error == "malformed_json":
            raise json.JSONDecodeError("invalid JWKS JSON", "{", 0)
        if response_error == "invalid_utf8":
            raise UnicodeDecodeError("utf-8", b"\xff", 0, 1, "invalid byte")
        raise PyJWKClientError("The JWKS endpoint did not return a JSON object")

    monkeypatch.setattr(PyJWKClient, "fetch_data", malformed)

    with pytest.raises(IdentityProviderUnavailableError):
        await authenticator.authenticate(token(signing_key[0]))


@pytest.mark.asyncio
async def test_unknown_jwks_key_remains_invalid_authentication(
    signing_key: tuple[ec.EllipticCurvePrivateKey, ec.EllipticCurvePublicKey],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Do not turn a token with an unknown signing key into a 503."""
    from jwt.exceptions import PyJWKClientError

    authenticator = JwtAuthenticator(settings())
    monkeypatch.setattr(
        authenticator._jwks,
        "get_signing_key_from_jwt",
        lambda _token: (_ for _ in ()).throw(
            PyJWKClientError("Unable to find a signing key that matches")
        ),
    )

    with pytest.raises(AuthenticationError):
        await authenticator.authenticate(token(signing_key[0]))


def test_jwks_keys_use_bounded_set_cache_without_per_key_cache(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Avoid indefinite per-key caching while keeping the bounded set cache."""
    from app import auth as auth_module

    client_constructor = auth_module._IdentityProviderJwksClient
    arguments: dict[str, object] = {}

    def capture_client(uri: str, **kwargs: object) -> object:
        arguments.update(kwargs)
        return client_constructor(uri, **kwargs)

    monkeypatch.setattr(auth_module, "_IdentityProviderJwksClient", capture_client)
    JwtAuthenticator(settings())

    assert arguments["cache_keys"] is False
    assert arguments["lifespan"] == 300
