"""Deterministic JWT verification tests using a synthetic signed key."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import uuid4

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import ec

from app.auth import AuthenticationError, JwtAuthenticator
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
