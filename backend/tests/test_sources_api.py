# Copyright (C) 2026 Akash Srikanth
# SPDX-License-Identifier: AGPL-3.0-only
"""HTTP contract and lifecycle tests with synthetic PDFs and provider fakes."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from io import BytesIO
from pathlib import Path
from threading import Event
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from httpx import Response
from pydantic import ValidationError
from pypdf import PdfWriter
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.auth import AuthenticationError, Principal
from app.database import Base
from app.errors import IdentityProviderUnavailableError, SourceConflictError
from app.main import create_app
from app.models import Conversation, DocumentVersion, Turn
from app.schemas import (
    ConversationalAnswerDraft,
    EvidenceFindingDraft,
    ProcessedDocumentV1,
    RoleAssessmentDraft,
    SendTurnApiRequest,
)
from app.services.inference import (
    EvidenceRecord,
    InferenceRequest,
    InferenceResult,
)
from app.services.processor import ProcessorError
from app.services.sources import claim_processing
from app.services.storage import StorageError
from app.settings import Settings

ALICE = UUID("aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa")
BOB = UUID("bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb")


def pdf() -> bytes:
    """Build one-page synthetic PDF input for upload tests."""
    writer = PdfWriter()
    writer.add_blank_page(width=612, height=792)
    output = BytesIO()
    writer.write(output)
    return output.getvalue()


def processed(kind: str = "resume") -> ProcessedDocumentV1:
    """Create valid synthetic processor output for the chosen document kind."""
    page_text = "Designed and documented accessible React components."
    return ProcessedDocumentV1.model_validate(
        {
            "schema_version": "1",
            "document_kind": kind,
            "page_count": 1,
            "pages": [{"page_number": 1, "normalized_text": page_text}],
            "evidence_items": [
                {
                    "id": "evidence-1",
                    "kind": "resume_fact" if kind == "resume" else "job_requirement",
                    "text": page_text,
                    "excerpt": page_text,
                    "page_number": 1,
                }
            ],
            "requirements": [],
        }
    )


class TestAuthenticator:
    """Resolve test-only bearer tokens to two isolated user identities."""

    async def authenticate(self, token: str) -> Principal:
        """Return a synthetic principal for a recognized test token."""
        if token == "alice-token":
            return Principal(user_id=ALICE)
        if token == "bob-token":
            return Principal(user_id=BOB)
        raise AuthenticationError("Invalid access token")


class FakeStorage:
    """In-memory storage fake with deterministic upload/delete failure controls."""

    def __init__(self) -> None:
        """Initialize empty object state and disabled failure switches."""
        self.objects: dict[str, bytes] = {}
        self.deleted: list[str] = []
        self.fail_put_count = 0
        self.fail_delete_count = 0

    async def put(self, key: str, data: bytes, sha256: str) -> None:
        """Store bytes unless a test requested a synthetic upload failure."""
        if self.fail_put_count:
            self.fail_put_count -= 1
            raise StorageError("synthetic upload failure")
        self.objects[key] = data

    async def get(self, key: str) -> bytes:
        """Return the stored object bytes."""
        return self.objects[key]

    async def delete(self, key: str) -> None:
        """Delete an object unless a test requested a cleanup failure."""
        if self.fail_delete_count:
            self.fail_delete_count -= 1
            raise StorageError("synthetic deletion failure")
        self.objects.pop(key, None)
        self.deleted.append(key)

    async def presigned_get_url(self, key: str) -> str:
        """Return a predictable browser URL without accessing a live provider."""
        return f"https://storage.example.test/{key}?signed=1"


class FakeProcessor:
    """Configurable processor fake for failures and concurrency tests."""

    def __init__(self) -> None:
        """Initialize successful defaults and synchronization events."""
        self.fail_next = False
        self.result: ProcessedDocumentV1 | None = None
        self.block_next = False
        self.started = Event()
        self.release = Event()

    async def process_pdf(
        self, data: bytes, *, kind: str, page_count: int
    ) -> ProcessedDocumentV1:
        """Return synthetic evidence or block/fail when a test configures it."""
        if self.fail_next:
            self.fail_next = False
            raise ProcessorError("synthetic processing failure")
        if self.block_next:
            self.block_next = False
            self.started.set()
            await asyncio.to_thread(self.release.wait, 5)
        return self.result or processed(kind)


class FakeConversationInference:
    """Return deterministic answers that cite only current request evidence."""

    def __init__(self) -> None:
        """Initialize call tracking and deterministic block/failure controls."""
        self.requests: list[InferenceRequest] = []
        self.bad_next = False
        self.block_next = False
        self.started = Event()
        self.release = Event()

    async def answer(self, request: InferenceRequest) -> InferenceResult:
        """Return a valid synthetic answer or a fabricated citation on demand."""
        self.requests.append(request)
        if self.block_next:
            self.block_next = False
            self.started.set()
            await asyncio.to_thread(self.release.wait, 8)
        if self.bad_next:
            self.bad_next = False
            answer = ConversationalAnswerDraft(
                kind="text",
                grounding_basis="document_evidence",
                heading="Unverified",
                intro="This should not be returned.",
                assessments=[],
                steps=[],
                evidence_ids=["not-a-current-evidence-id"],
            )
        else:
            resume = next(
                (item for item in request.evidence if item.source_kind == "resume"),
                None,
            )
            jobs: dict[UUID, EvidenceRecord] = {}
            for item in request.evidence:
                if item.source_kind == "job_description":
                    jobs.setdefault(item.source_version_id, item)
            if jobs:
                assessments = [
                    RoleAssessmentDraft(
                        job_version_id=str(version_id),
                        findings=[
                            EvidenceFindingDraft(
                                criterion="Accessible React experience",
                                status="Matched",
                                importance=job.importance,
                                explanation=(
                                    "The selected resume evidence supports this "
                                    "requirement."
                                ),
                                evidence_ids=(
                                    [resume.id, job.id] if resume else [job.id]
                                ),
                            )
                        ],
                    )
                    for version_id, job in jobs.items()
                ]
                answer = ConversationalAnswerDraft(
                    kind="fit" if len(assessments) == 1 else "comparison",
                    grounding_basis="document_evidence",
                    heading="Evidence-based role assessment",
                    intro=(
                        "The assessment uses the selected resume and job descriptions."
                    ),
                    assessments=assessments,
                    steps=[],
                    evidence_ids=[],
                )
            else:
                answer = ConversationalAnswerDraft(
                    kind="text",
                    grounding_basis="document_evidence",
                    heading="Resume-based guidance",
                    intro="The selected resume includes this evidence.",
                    assessments=[],
                    steps=[],
                    evidence_ids=[resume.id] if resume else [],
                )
        return InferenceResult(
            answer=answer,
            model="test-model",
            provider_request_id="resp_test",
            input_tokens=123,
            output_tokens=45,
            cached_tokens=12,
            latency_ms=67,
        )


LiveClient = tuple[TestClient, FakeStorage, FakeProcessor]


@pytest.fixture
def live_client(tmp_path: Path) -> Iterator[LiveClient]:
    """Provide an isolated API app, SQLite DB, and fake external providers."""
    database_path = tmp_path / "test.db"
    settings = Settings(
        database_url=f"sqlite+aiosqlite:///{database_path}",
        auth_issuer_url="https://auth.example.test/auth/v1",
        auth_jwks_url="https://auth.example.test/auth/v1/.well-known/jwks.json",
        auth_audience="authenticated",
        s3_endpoint_url="http://localhost:9000",
        s3_region="local",
        s3_bucket="documents",
        s3_access_key_id="test-access",
        s3_secret_access_key="test-secret",
        openai_model="test-model",
        max_pdf_size_bytes=100_000,
        max_pdf_pages=20,
    )
    engine = create_async_engine(settings.database_url.get_secret_value())

    async def create_tables() -> None:
        """Create the test schema before the synchronous FastAPI client starts."""
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)

    asyncio.run(create_tables())
    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    storage = FakeStorage()
    processor = FakeProcessor()
    app = create_app(
        settings=settings,
        session_factory=session_factory,
        storage=storage,
        processor=processor,
        conversation_inference=FakeConversationInference(),
        authenticator=TestAuthenticator(),
    )
    with TestClient(app) as client:
        yield client, storage, processor
    asyncio.run(engine.dispose())


def auth(user: str = "alice") -> dict[str, str]:
    """Build a bearer header for one of the synthetic test identities."""
    return {"Authorization": f"Bearer {user}-token"}


def upload(
    client: TestClient,
    *,
    kind: str = "resume",
    replace: bool = False,
    user: str = "alice",
) -> Response:
    """Post a synthetic PDF through the public multipart API contract."""
    return client.post(
        "/api/v1/sources",
        headers=auth(user),
        data={"kind": kind, "replaceActiveResume": str(replace).lower()},
        files={"file": (f"{kind}.pdf", pdf(), "application/pdf")},
    )


def retry_upload(
    client: TestClient,
    version_id: str,
    *,
    user: str = "alice",
    data: bytes | None = None,
) -> Response:
    """Retry one version with the original or caller-supplied synthetic bytes."""
    return client.post(
        f"/api/v1/sources/{version_id}/retry-upload",
        headers=auth(user),
        files={"file": ("resume.pdf", data or pdf(), "application/pdf")},
    )


def upload_ready_source(
    client: TestClient, *, kind: str, replace: bool = False
) -> dict[str, object]:
    """Upload and process one synthetic source, asserting each API boundary."""
    response = upload(client, kind=kind, replace=replace)
    assert response.status_code == 201
    source = response.json()
    ready = client.post(f"/api/v1/sources/{source['id']}/process", headers=auth())
    assert ready.status_code == 200
    assert ready.json()["status"] == "ready"
    return ready.json()


def send_turn_payload(
    *,
    request_id: UUID,
    question: str,
    resume_id: str,
    job_ids: list[str] | None = None,
) -> dict[str, object]:
    """Build the public camel-case turn request with synthetic source IDs."""
    return {
        "clientTurnId": str(request_id),
        "question": question,
        "resumeSourceVersionId": resume_id,
        "jobDescriptionSourceVersionIds": job_ids or [],
    }


def test_authenticated_upload_process_and_preview_are_owner_scoped(
    live_client: LiveClient,
) -> None:
    """Exercise upload, processing, preview, and foreign-owner isolation."""
    client, storage, _processor = live_client

    response = upload(client)
    assert response.status_code == 201
    source = response.json()
    assert source["status"] == "processing"
    assert source["listed"] is True
    assert source["version"] == 1

    ready = client.post(f"/api/v1/sources/{source['id']}/process", headers=auth())
    assert ready.status_code == 200
    assert ready.json()["status"] == "ready"
    assert storage.objects

    preview = client.get(f"/api/v1/sources/{source['id']}/preview", headers=auth())
    assert preview.status_code == 200
    assert preview.json()["url"].startswith("https://storage.example.test/")
    assert preview.headers["cache-control"] == "no-store"

    foreign = client.get(f"/api/v1/sources/{source['id']}", headers=auth("bob"))
    assert foreign.status_code == 404
    assert (
        client.get(
            f"/api/v1/sources/{source['id']}/preview", headers=auth("bob")
        ).status_code
        == 404
    )
    assert (
        client.delete(
            f"/api/v1/sources/groups/{source['source_id']}", headers=auth("bob")
        ).status_code
        == 404
    )


def test_resume_replacement_keeps_previous_version_reference(
    live_client: LiveClient,
) -> None:
    """Preserve old version IDs while only the newest ready resume is listed."""
    client, _storage, _processor = live_client
    first = upload(client).json()
    assert (
        client.post(
            f"/api/v1/sources/{first['id']}/process", headers=auth()
        ).status_code
        == 200
    )

    replacement_response = upload(client, replace=True)
    assert replacement_response.status_code == 201
    second = replacement_response.json()
    assert second["version"] == 2
    assert (
        client.post(f"/api/v1/sources/{second['id']}/process", headers=auth()).json()[
            "status"
        ]
        == "ready"
    )

    sources = client.get("/api/v1/sources", headers=auth()).json()
    by_id = {source["id"]: source for source in sources}
    assert by_id[first["id"]]["listed"] is False
    assert by_id[second["id"]]["listed"] is True
    assert (
        client.get(f"/api/v1/sources/{first['id']}", headers=auth()).json()["id"]
        == first["id"]
    )


def test_resume_replacement_requires_explicit_confirmation(
    live_client: LiveClient,
) -> None:
    """Require the existing explicit replacement flag for an active resume."""
    client, _storage, _processor = live_client
    first = upload(client).json()
    assert (
        client.post(
            f"/api/v1/sources/{first['id']}/process", headers=auth()
        ).status_code
        == 200
    )

    rejected = upload(client, replace=False)

    assert rejected.status_code == 409
    assert rejected.json()["error"]["code"] == "resume_replacement_required"


def test_anonymous_source_upload_is_rejected(live_client: LiveClient) -> None:
    """Reject source creation when the request has no bearer token."""
    client, _storage, _processor = live_client

    response = client.post(
        "/api/v1/sources",
        data={"kind": "resume", "replaceActiveResume": "false"},
        files={"file": ("resume.pdf", pdf(), "application/pdf")},
    )

    assert response.status_code == 401


def test_identity_provider_outage_returns_retryable_sanitized_503(
    live_client: LiveClient,
) -> None:
    """Distinguish a JWKS outage from an invalid credential response."""
    client, _storage, _processor = live_client

    class UnavailableAuthenticator:
        async def authenticate(self, _token: str) -> Principal:
            raise IdentityProviderUnavailableError()

    client.app.state.authenticator = UnavailableAuthenticator()
    response = client.get("/api/v1/workspace", headers=auth())

    assert response.status_code == 503
    assert response.json() == {
        "error": {
            "code": "identity_provider_unavailable",
            "message": "Authentication is temporarily unavailable. Please retry.",
        }
    }


def test_invalid_bearer_token_remains_401(live_client: LiveClient) -> None:
    """Keep bad or expired bearer tokens distinct from provider outages."""
    client, _storage, _processor = live_client

    response = client.get(
        "/api/v1/workspace", headers={"Authorization": "Bearer unknown-token"}
    )

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "invalid_access_token"


def test_upload_request_body_limit_rejects_oversized_multipart_before_parsing(
    live_client: LiveClient,
) -> None:
    """Reject oversized streamed multipart data before endpoint parsing."""
    client, _storage, _processor = live_client
    oversized = b"x" * (100_000 + 64 * 1024)

    response = client.post(
        "/api/v1/sources",
        headers=auth(),
        data={"kind": "resume", "replaceActiveResume": "false"},
        files={"file": ("resume.pdf", oversized, "application/pdf")},
    )

    assert response.status_code == 413, response.text
    assert response.json()["error"]["code"] == "request_too_large"


def test_upload_body_limit_rejects_chunked_multipart_without_content_length(
    live_client: LiveClient,
) -> None:
    """Enforce the request size limit when clients stream without a length header."""
    client, _storage, _processor = live_client
    boundary = "synthetic-boundary"
    body = (
        (
            f'--{boundary}\r\nContent-Disposition: form-data; name="kind"\r\n\r\n'
            "resume\r\n"
            f'--{boundary}\r\nContent-Disposition: form-data; name="file"; '
            'filename="resume.pdf"\r\nContent-Type: application/pdf\r\n\r\n'
        ).encode()
        + b"x" * (100_000 + 64 * 1024)
        + f"\r\n--{boundary}--\r\n".encode()
    )

    class ChunkedBody:
        """Provide an unknown-length multipart stream to the ASGI test client."""

        def __iter__(self) -> Iterator[bytes]:
            yield body[:4096]
            yield body[4096:]

    request = client.build_request(
        "POST",
        "/api/v1/sources",
        headers={**auth(), "Content-Type": f"multipart/form-data; boundary={boundary}"},
        content=ChunkedBody(),
    )
    assert "content-length" not in request.headers

    response = client.send(request)

    assert response.status_code == 413, response.text
    assert response.json()["error"]["code"] == "request_too_large"


def test_malformed_upload_fields_use_the_stable_error_shape(
    live_client: LiveClient,
) -> None:
    """Keep malformed request errors inside the stable public error envelope."""
    client, _storage, _processor = live_client

    response = client.post(
        "/api/v1/sources",
        headers=auth(),
        files={"file": ("resume.pdf", pdf(), "application/pdf")},
    )

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "invalid_request"


def test_failed_storage_upload_can_retry_the_same_version(
    live_client: LiveClient,
) -> None:
    """Allow a failed object upload to retry against its immutable version."""
    client, storage, _processor = live_client
    storage.fail_put_count = 1

    first_attempt = upload(client)
    assert first_attempt.status_code == 503
    failed_version = client.get("/api/v1/sources", headers=auth()).json()[0]
    assert failed_version["status"] == "failed"

    retried = retry_upload(client, failed_version["id"])

    assert retried.status_code == 200
    assert retried.json()["id"] == failed_version["id"]
    assert retried.json()["status"] == "processing"
    assert (
        client.post(
            f"/api/v1/sources/{failed_version['id']}/process", headers=auth()
        ).json()["status"]
        == "ready"
    )


def test_failed_resume_replacement_does_not_displace_active_version(
    live_client: LiveClient,
) -> None:
    """Keep the last ready resume active when replacement processing fails."""
    client, _storage, processor = live_client
    first = upload(client).json()
    assert (
        client.post(
            f"/api/v1/sources/{first['id']}/process", headers=auth()
        ).status_code
        == 200
    )
    replacement = upload(client, replace=True).json()
    processor.fail_next = True

    failed = client.post(f"/api/v1/sources/{replacement['id']}/process", headers=auth())

    assert failed.status_code == 502
    by_id = {
        item["id"]: item
        for item in client.get("/api/v1/sources", headers=auth()).json()
    }
    assert by_id[first["id"]]["listed"] is True
    assert by_id[replacement["id"]]["status"] == "failed"
    assert by_id[replacement["id"]]["listed"] is True

    retried = client.post(
        f"/api/v1/sources/{replacement['id']}/process", headers=auth()
    )
    assert retried.status_code == 200
    assert retried.json()["listed"] is True


def test_removing_failed_resume_version_preserves_active_resume_and_history(
    live_client: LiveClient,
) -> None:
    """Remove a failed replacement without deleting its logical source history."""
    client, storage, processor = live_client
    active = upload_ready_source(client, kind="resume")
    conversation_id = uuid4()
    assert (
        client.post(
            "/api/v1/conversations",
            headers=auth(),
            json={"id": str(conversation_id)},
        ).status_code
        == 201
    )
    turn = client.post(
        f"/api/v1/conversations/{conversation_id}/turns",
        headers=auth(),
        json=send_turn_payload(
            request_id=uuid4(),
            question="Summarize my resume evidence.",
            resume_id=str(active["id"]),
        ),
    )
    assert turn.status_code == 200
    citation = turn.json()["turns"][0]["answer"]["citations"][0]
    assert citation["verificationStatus"] == "unverified"
    assert citation["verificationReason"] == "no_selectable_text"

    object_keys_before_replacement = set(storage.objects)
    replacement = upload(client, kind="resume", replace=True).json()
    failed_object_key = (set(storage.objects) - object_keys_before_replacement).pop()
    processor.fail_next = True
    failed = client.post(f"/api/v1/sources/{replacement['id']}/process", headers=auth())
    assert failed.status_code == 502

    removed = client.delete(
        f"/api/v1/sources/versions/{replacement['id']}", headers=auth()
    )

    assert removed.status_code == 204
    sources = client.get("/api/v1/sources", headers=auth()).json()
    assert len(sources) == 1
    assert sources[0]["id"] == str(active["id"])
    assert sources[0]["source_id"] == str(active["source_id"])
    assert sources[0]["status"] == "ready"
    assert sources[0]["listed"] is True
    assert failed_object_key not in storage.objects
    history = client.get(
        f"/api/v1/conversations/{conversation_id}", headers=auth()
    ).json()
    assert history["turns"][0]["sourceVersionIds"] == [str(active["id"])]


def test_failed_resume_cleanup_remains_retryable_after_storage_failure(
    live_client: LiveClient,
) -> None:
    """Keep a failed replacement tombstone visible for cleanup after reload."""
    client, storage, processor = live_client
    active = upload_ready_source(client, kind="resume")
    existing_keys = set(storage.objects)
    replacement = upload(client, kind="resume", replace=True).json()
    failed_key = (set(storage.objects) - existing_keys).pop()
    processor.fail_next = True
    failed = client.post(f"/api/v1/sources/{replacement['id']}/process", headers=auth())
    assert failed.status_code == 502

    storage.fail_delete_count = 1
    first_cleanup = client.delete(
        f"/api/v1/sources/versions/{replacement['id']}", headers=auth()
    )

    assert first_cleanup.status_code == 503
    sources = client.get("/api/v1/sources", headers=auth()).json()
    by_id = {source["id"]: source for source in sources}
    assert by_id[str(active["id"])]["status"] == "ready"
    assert by_id[str(active["id"])]["listed"] is True
    assert by_id[replacement["id"]]["status"] == "deletion_pending"
    assert by_id[replacement["id"]]["listed"] is False
    assert failed_key in storage.objects

    retry = client.delete(
        f"/api/v1/sources/versions/{replacement['id']}", headers=auth()
    )

    assert retry.status_code == 204
    assert failed_key not in storage.objects


def test_invalid_processor_page_count_is_not_marked_ready(
    live_client: LiveClient,
) -> None:
    """Reject processor output that omits a page from the uploaded PDF."""
    client, _storage, processor = live_client
    source = upload(client).json()
    processor.result = ProcessedDocumentV1.model_validate(
        {
            "schema_version": "1",
            "document_kind": "resume",
            "page_count": 2,
            "pages": [{"page_number": 1, "normalized_text": "Synthetic evidence."}],
            "evidence_items": [],
            "requirements": [],
        }
    )

    response = client.post(f"/api/v1/sources/{source['id']}/process", headers=auth())

    assert response.status_code == 502
    current = client.get(f"/api/v1/sources/{source['id']}", headers=auth()).json()
    assert current["status"] == "failed"


def test_retrying_superseded_failed_resume_does_not_make_it_active(
    live_client: LiveClient,
) -> None:
    """Prevent retrying an older failed resume after a newer version is ready."""
    client, _storage, processor = live_client
    first = upload(client).json()
    assert (
        client.post(
            f"/api/v1/sources/{first['id']}/process", headers=auth()
        ).status_code
        == 200
    )

    second = upload(client, replace=True).json()
    processor.fail_next = True
    assert (
        client.post(
            f"/api/v1/sources/{second['id']}/process", headers=auth()
        ).status_code
        == 502
    )

    third = upload(client, replace=True).json()
    assert (
        client.post(
            f"/api/v1/sources/{third['id']}/process", headers=auth()
        ).status_code
        == 200
    )

    stale_retry = client.post(f"/api/v1/sources/{second['id']}/process", headers=auth())

    assert stale_retry.status_code == 409
    assert stale_retry.json()["error"]["code"] == "source_superseded"
    by_id = {
        item["id"]: item
        for item in client.get("/api/v1/sources", headers=auth()).json()
    }
    assert by_id[third["id"]]["listed"] is True
    assert by_id[second["id"]]["status"] == "failed"


def test_retry_upload_rejects_superseded_version(live_client: LiveClient) -> None:
    """Do not upload bytes again after a newer version has replaced this one."""
    client, storage, processor = live_client
    first = upload_ready_source(client, kind="resume")
    stale = upload(client, replace=True).json()
    processor.fail_next = True
    assert (
        client.post(
            f"/api/v1/sources/{stale['id']}/process", headers=auth()
        ).status_code
        == 502
    )
    current = upload(client, replace=True).json()
    assert (
        client.post(
            f"/api/v1/sources/{current['id']}/process", headers=auth()
        ).status_code
        == 200
    )
    key = next(key for key in storage.objects if key.endswith(f"{stale['id']}.pdf"))
    original = storage.objects[key]

    response = retry_upload(client, stale["id"])

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "source_superseded"
    assert storage.objects[key] == original
    assert first["status"] == "ready"


def test_active_resume_cannot_be_selected_as_a_job_description(
    live_client: LiveClient,
) -> None:
    """Keep resume identity out of the selected-job lookup."""
    client, _storage, _processor = live_client
    resume = upload_ready_source(client, kind="resume")
    conversation_id = uuid4()
    client.post(
        "/api/v1/conversations", headers=auth(), json={"id": str(conversation_id)}
    )

    response = client.post(
        f"/api/v1/conversations/{conversation_id}/turns",
        headers=auth(),
        json=send_turn_payload(
            request_id=uuid4(),
            question="Compare the resume to a job.",
            resume_id=resume["id"],
            job_ids=[resume["id"]],
        ),
    )

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "stale_job_selection"
    assert client.app.state.conversation_inference.requests == []


def test_duplicate_active_evidence_ids_are_rejected_before_inference(
    live_client: LiveClient,
) -> None:
    """Reject duplicate IDs in the evidence collection used for this source."""
    client, _storage, _processor = live_client
    resume = upload(client).json()
    processed_response = client.post(
        f"/api/v1/sources/{resume['id']}/process", headers=auth()
    )
    assert processed_response.status_code == 200
    session_factory = client.app.state.session_factory

    async def corrupt_stored_evidence() -> None:
        async with session_factory() as session, session.begin():
            version = await session.get(DocumentVersion, UUID(resume["id"]))
            assert version is not None
            document = dict(version.processed_document or {})
            evidence_items = list(document["evidence_items"])
            duplicate = dict(evidence_items[0])
            duplicate["text"] = "A second synthetic fact."
            duplicate["excerpt"] = "A second synthetic fact."
            evidence_items.append(duplicate)
            document["evidence_items"] = evidence_items
            version.processed_document = document

    asyncio.run(corrupt_stored_evidence())
    conversation_id = uuid4()
    client.post(
        "/api/v1/conversations", headers=auth(), json={"id": str(conversation_id)}
    )

    response = client.post(
        f"/api/v1/conversations/{conversation_id}/turns",
        headers=auth(),
        json=send_turn_payload(
            request_id=uuid4(),
            question="Summarize this resume.",
            resume_id=resume["id"],
        ),
    )

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "source_unavailable"
    assert client.app.state.conversation_inference.requests == []


def test_failed_turn_retry_cannot_overlap_another_active_turn(
    live_client: LiveClient,
) -> None:
    """Apply the conversation lease before retrying a failed idempotency key."""
    client, _storage, _processor = live_client
    resume = upload_ready_source(client, kind="resume")
    conversation_id = uuid4()
    client.post(
        "/api/v1/conversations", headers=auth(), json={"id": str(conversation_id)}
    )
    endpoint = f"/api/v1/conversations/{conversation_id}/turns"
    inference = client.app.state.conversation_inference
    retry_payload = send_turn_payload(
        request_id=uuid4(), question="First request", resume_id=resume["id"]
    )
    inference.bad_next = True
    failed = client.post(endpoint, headers=auth(), json=retry_payload)
    assert failed.status_code == 502
    inference.block_next = True

    with ThreadPoolExecutor(max_workers=1) as executor:
        active = executor.submit(
            client.post,
            endpoint,
            headers=auth(),
            json=send_turn_payload(
                request_id=uuid4(), question="Other request", resume_id=resume["id"]
            ),
        )
        assert inference.started.wait(timeout=5)
        retry = client.post(endpoint, headers=auth(), json=retry_payload)
        inference.release.set()
        active_response = active.result(timeout=10)

    assert retry.status_code == 409
    assert retry.json()["error"]["code"] == "turn_in_progress"
    assert active_response.status_code == 200


def test_concurrent_processing_request_does_not_duplicate_extraction(
    live_client: LiveClient,
) -> None:
    """Use the attempt lease to reject a concurrent provider invocation."""
    client, _storage, processor = live_client
    source = upload(client).json()
    processor.block_next = True

    with ThreadPoolExecutor(max_workers=1) as executor:
        first_attempt = executor.submit(
            client.post, f"/api/v1/sources/{source['id']}/process", headers=auth()
        )
        assert processor.started.wait(timeout=5)
        second_attempt = client.post(
            f"/api/v1/sources/{source['id']}/process", headers=auth()
        )
        processor.release.set()
        first_response = first_attempt.result(timeout=10)

    assert second_attempt.status_code == 409
    assert second_attempt.json()["error"]["code"] == "processing_in_progress"
    assert first_response.status_code == 200


def test_processing_claim_refreshes_state_loaded_before_another_session_update(
    live_client: LiveClient,
) -> None:
    """Refresh the locked row before claiming work from a stale ORM identity."""
    client, _storage, _processor = live_client
    source = upload(client).json()
    session_factory = client.app.state.session_factory
    version_id = UUID(source["id"])

    async def assert_fresh_processing_lease() -> None:
        async with session_factory() as stale_session:
            async with stale_session.begin():
                loaded = await stale_session.get(DocumentVersion, version_id)
                assert loaded is not None
            async with session_factory() as updater, updater.begin():
                current = await updater.get(DocumentVersion, version_id)
                assert current is not None
                current.status = "extracting"
                current.processing_attempt_id = uuid4()
                current.processing_started_at = datetime.now(UTC)

            with pytest.raises(SourceConflictError) as conflict:
                await claim_processing(
                    stale_session,
                    version_id,
                    Principal(user_id=ALICE),
                    lease_seconds=300,
                )
            assert conflict.value.code == "processing_in_progress"

    asyncio.run(assert_fresh_processing_lease())


def test_delete_during_processing_does_not_restore_the_source(
    live_client: LiveClient,
) -> None:
    """Ensure a late provider response cannot restore a deleted source."""
    client, storage, processor = live_client
    source = upload(client).json()
    processor.block_next = True

    with ThreadPoolExecutor(max_workers=1) as executor:
        processing = executor.submit(
            client.post, f"/api/v1/sources/{source['id']}/process", headers=auth()
        )
        assert processor.started.wait(timeout=5)
        deleted = client.delete(
            f"/api/v1/sources/groups/{source['source_id']}", headers=auth()
        )
        processor.release.set()
        processing_response = processing.result(timeout=10)

    assert deleted.status_code == 204
    assert processing_response.status_code == 404
    assert (
        client.get(f"/api/v1/sources/{source['id']}", headers=auth()).status_code == 404
    )
    assert storage.objects == {}


def test_late_upload_cleanup_failure_keeps_source_deletion_pending(
    live_client: LiveClient,
) -> None:
    """Do not mark a late upload deleted when its second storage delete fails."""
    client, storage, _processor = live_client
    put_started = Event()
    allow_put = Event()
    delete_started = Event()
    allow_first_delete = Event()
    delete_count = 0

    async def gated_put(key: str, data: bytes, _sha256: str) -> None:
        put_started.set()
        if not await asyncio.to_thread(allow_put.wait, 5):
            raise TimeoutError("test upload release was not signaled")
        storage.objects[key] = data

    async def gated_delete(key: str) -> None:
        nonlocal delete_count
        delete_count += 1
        if delete_count == 1:
            storage.objects.pop(key, None)
            delete_started.set()
            if not await asyncio.to_thread(allow_first_delete.wait, 5):
                raise TimeoutError("test delete release was not signaled")
            return
        raise StorageError("synthetic late upload cleanup failure")

    storage.put = gated_put
    storage.delete = gated_delete

    with ThreadPoolExecutor(max_workers=2) as executor:
        upload_request = executor.submit(upload, client)
        assert put_started.wait(timeout=5)
        listed = client.get("/api/v1/sources", headers=auth()).json()
        assert len(listed) == 1
        source = listed[0]
        delete_request = executor.submit(
            client.delete,
            f"/api/v1/sources/groups/{source['source_id']}",
            headers=auth(),
        )
        assert delete_started.wait(timeout=5)

        allow_put.set()
        upload_request.result(timeout=10)
        allow_first_delete.set()
        deleted = delete_request.result(timeout=10)

    async def source_status() -> str | None:
        async with client.app.state.session_factory() as session:
            return await session.scalar(
                select(DocumentVersion.status).where(
                    DocumentVersion.id == UUID(source["id"])
                )
            )

    assert deleted.status_code == 204
    assert asyncio.run(source_status()) == "deletion_pending"
    assert len(storage.objects) == 1


def test_deleting_a_source_purges_all_versions_and_retries_pending_deletes(
    live_client: LiveClient,
) -> None:
    """Tombstone every version and retry object cleanup after partial failure."""
    client, storage, _processor = live_client
    first = upload(client).json()
    assert (
        client.post(
            f"/api/v1/sources/{first['id']}/process", headers=auth()
        ).status_code
        == 200
    )
    second = upload(client, replace=True).json()
    assert (
        client.post(
            f"/api/v1/sources/{second['id']}/process", headers=auth()
        ).status_code
        == 200
    )
    storage.fail_delete_count = 1

    failed_delete = client.delete(
        f"/api/v1/sources/groups/{first['source_id']}", headers=auth()
    )
    assert failed_delete.status_code == 503
    assert len(storage.objects) == 1
    assert (
        client.get(f"/api/v1/sources/{second['id']}", headers=auth()).status_code == 404
    )

    retried_delete = client.delete(
        f"/api/v1/sources/groups/{second['source_id']}", headers=auth()
    )

    assert retried_delete.status_code == 204
    listed = client.get("/api/v1/sources", headers=auth()).json()
    assert all(
        item["status"] == "deleted" and item["listed"] is False for item in listed
    )


def test_conversations_snapshot_current_sources_and_keep_history_immutable(
    live_client: LiveClient,
) -> None:
    """Persist resume-only and multi-JD turns without changing earlier scope."""
    client, _storage, _processor = live_client
    resume_one = upload_ready_source(client, kind="resume")
    job_one = upload_ready_source(client, kind="job_description")
    job_two = upload_ready_source(client, kind="job_description")
    conversation_id = uuid4()
    created = client.post(
        "/api/v1/conversations", headers=auth(), json={"id": str(conversation_id)}
    )
    assert created.status_code == 201

    resume_only_id = uuid4()
    resume_only = client.post(
        f"/api/v1/conversations/{conversation_id}/turns",
        headers=auth(),
        json=send_turn_payload(
            request_id=resume_only_id,
            question="What strengths are evidenced?",
            resume_id=resume_one["id"],
        ),
    )
    assert resume_only.status_code == 200
    first_turn = resume_only.json()["turns"][0]
    assert first_turn["sourceVersionIds"] == [resume_one["id"]]
    assert first_turn["answer"]["kind"] == "text"
    assert first_turn["answer"]["citations"] == [
        {
            "sourceId": resume_one["id"],
            "page": 1,
            "verificationStatus": "unverified",
            "verificationReason": "no_selectable_text",
        }
    ]
    assert first_turn["model"] == "test-model"
    assert first_turn["inputTokens"] == 123
    assert first_turn["outputTokens"] == 45
    assert first_turn["cachedTokens"] == 12
    assert first_turn["latencyMs"] == 67

    comparison_id = uuid4()
    comparison = client.post(
        f"/api/v1/conversations/{conversation_id}/turns",
        headers=auth(),
        json=send_turn_payload(
            request_id=comparison_id,
            question="Compare the selected roles.",
            resume_id=resume_one["id"],
            job_ids=[job_one["id"], job_two["id"]],
        ),
    )
    assert comparison.status_code == 200
    historical, current = comparison.json()["turns"]
    assert historical["sourceVersionIds"] == [resume_one["id"]]
    assert current["sourceVersionIds"] == [
        resume_one["id"],
        job_one["id"],
        job_two["id"],
    ]
    assert current["answer"]["kind"] == "comparison"
    assert len(current["answer"]["assessments"]) == 2

    resume_two = upload_ready_source(client, kind="resume", replace=True)
    new_turn = client.post(
        f"/api/v1/conversations/{conversation_id}/turns",
        headers=auth(),
        json=send_turn_payload(
            request_id=uuid4(),
            question="Assess my fit for the role.",
            resume_id=resume_two["id"],
            job_ids=[job_two["id"]],
        ),
    )
    assert new_turn.status_code == 200
    turns = new_turn.json()["turns"]
    assert turns[0]["sourceVersionIds"] == [resume_one["id"]]
    assert turns[1]["sourceVersionIds"] == [
        resume_one["id"],
        job_one["id"],
        job_two["id"],
    ]
    assert turns[2]["sourceVersionIds"] == [resume_two["id"], job_two["id"]]

    foreign_read = client.get(
        f"/api/v1/conversations/{conversation_id}", headers=auth("bob")
    )
    assert foreign_read.status_code == 404
    foreign_turn = client.post(
        f"/api/v1/conversations/{conversation_id}/turns",
        headers=auth("bob"),
        json=send_turn_payload(
            request_id=uuid4(),
            question="Read this conversation.",
            resume_id=resume_two["id"],
        ),
    )
    assert foreign_turn.status_code == 404


def test_invalid_evidence_is_rejected_and_retry_keeps_the_same_snapshot(
    live_client: LiveClient, caplog: pytest.LogCaptureFixture
) -> None:
    """Do not return fabricated citations, and retry the accepted turn safely."""
    client, _storage, _processor = live_client
    resume = upload_ready_source(client, kind="resume")
    conversation_id = uuid4()
    client.post(
        "/api/v1/conversations", headers=auth(), json={"id": str(conversation_id)}
    )
    inference = client.app.state.conversation_inference
    inference.bad_next = True
    request_id = uuid4()
    payload = send_turn_payload(
        request_id=request_id,
        question="What strengths are evidenced?",
        resume_id=resume["id"],
    )

    correlation_id = str(uuid4())
    with caplog.at_level(logging.WARNING, logger="app.main"):
        rejected = client.post(
            f"/api/v1/conversations/{conversation_id}/turns",
            headers={**auth(), "x-request-id": correlation_id},
            json=payload,
        )
    assert rejected.status_code == 502
    assert rejected.json()["error"]["code"] == "unverifiable_answer"
    assert rejected.headers["x-request-id"] == correlation_id
    assert f"request_id={correlation_id}" in caplog.text
    assert "error_category=grounding_validation" in caplog.text

    retried = client.post(
        f"/api/v1/conversations/{conversation_id}/turns",
        headers=auth(),
        json=payload,
    )
    assert retried.status_code == 200
    assert len(retried.json()["turns"]) == 1
    assert retried.json()["turns"][0]["sourceVersionIds"] == [resume["id"]]

    completed_retry = client.post(
        f"/api/v1/conversations/{conversation_id}/turns",
        headers=auth(),
        json=payload,
    )
    assert completed_retry.status_code == 200
    assert len(completed_retry.json()["turns"]) == 1
    assert len(inference.requests) == 2

    conflicting_retry = client.post(
        f"/api/v1/conversations/{conversation_id}/turns",
        headers=auth(),
        json={**payload, "question": "A different question."},
    )
    assert conflicting_retry.status_code == 409
    assert conflicting_retry.json()["error"]["code"] == "idempotency_conflict"

    independent_request = client.post(
        f"/api/v1/conversations/{conversation_id}/turns",
        headers=auth(),
        json=send_turn_payload(
            request_id=uuid4(),
            question="Give general career guidance.",
            resume_id=resume["id"],
        ),
    )
    assert independent_request.status_code == 200


def test_conversation_rejects_concurrent_distinct_turns_and_recovers(
    live_client: LiveClient,
) -> None:
    """Serialize inference per conversation and allow a later turn to proceed."""
    client, _storage, _processor = live_client
    resume = upload_ready_source(client, kind="resume")
    conversation_id = uuid4()
    client.post(
        "/api/v1/conversations", headers=auth(), json={"id": str(conversation_id)}
    )
    inference = client.app.state.conversation_inference
    inference.block_next = True
    endpoint = f"/api/v1/conversations/{conversation_id}/turns"

    with ThreadPoolExecutor(max_workers=1) as executor:
        first = executor.submit(
            client.post,
            endpoint,
            headers=auth(),
            json=send_turn_payload(
                request_id=uuid4(), question="First question", resume_id=resume["id"]
            ),
        )
        assert inference.started.wait(timeout=5)
        second = client.post(
            endpoint,
            headers=auth(),
            json=send_turn_payload(
                request_id=uuid4(), question="Second question", resume_id=resume["id"]
            ),
        )
        inference.release.set()
        first_response = first.result(timeout=10)

    assert second.status_code == 409
    assert second.json()["error"]["code"] == "turn_in_progress"
    assert first_response.status_code == 200
    later = client.post(
        endpoint,
        headers=auth(),
        json=send_turn_payload(
            request_id=uuid4(), question="A later question", resume_id=resume["id"]
        ),
    )
    assert later.status_code == 200
    assert len(inference.requests) == 2


def test_abandoned_conversation_turn_expires_and_allows_a_new_request(
    live_client: LiveClient,
) -> None:
    """Mark a turn with an expired processing lease failed before retrying."""
    client, _storage, _processor = live_client
    resume = upload_ready_source(client, kind="resume")
    conversation_id = uuid4()
    client.post(
        "/api/v1/conversations", headers=auth(), json={"id": str(conversation_id)}
    )
    session_factory = client.app.state.session_factory
    abandoned_request_id = uuid4()

    async def create_abandoned_turn() -> None:
        async with session_factory() as session, session.begin():
            conversation = await session.scalar(
                select(Conversation).where(Conversation.id == conversation_id)
            )
            assert conversation is not None
            session.add(
                Turn(
                    conversation_id=conversation_id,
                    request_id=abandoned_request_id,
                    sequence=1,
                    question="Abandoned request",
                    status="processing",
                    processing_started_at=datetime.now(UTC) - timedelta(hours=1),
                )
            )

    asyncio.run(create_abandoned_turn())
    response = client.post(
        f"/api/v1/conversations/{conversation_id}/turns",
        headers=auth(),
        json=send_turn_payload(
            request_id=uuid4(),
            question="Continue after the abandoned request.",
            resume_id=resume["id"],
        ),
    )

    assert response.status_code == 200
    assert len(response.json()["turns"]) == 1


def test_job_selection_limit_is_enforced_before_inference(
    live_client: LiveClient,
) -> None:
    """Accept the documented boundary and reject oversized requests at API input."""
    client, _storage, _processor = live_client
    resume = upload_ready_source(client, kind="resume")
    conversation_id = uuid4()
    client.post(
        "/api/v1/conversations", headers=auth(), json={"id": str(conversation_id)}
    )
    endpoint = f"/api/v1/conversations/{conversation_id}/turns"
    inference = client.app.state.conversation_inference
    ids = [str(uuid4()) for _ in range(40)]
    at_limit = client.post(
        endpoint,
        headers=auth(),
        json=send_turn_payload(
            request_id=uuid4(),
            question="Assess these roles.",
            resume_id=resume["id"],
            job_ids=ids,
        ),
    )
    assert at_limit.status_code == 409
    assert at_limit.json()["error"]["code"] == "stale_job_selection"
    assert inference.requests == []

    oversized = client.post(
        endpoint,
        headers=auth(),
        json=send_turn_payload(
            request_id=uuid4(),
            question="Assess these roles.",
            resume_id=resume["id"],
            job_ids=[*ids, str(uuid4())],
        ),
    )
    assert oversized.status_code == 422
    assert oversized.json()["error"]["code"] == "invalid_request"
    assert inference.requests == []

    request = SendTurnApiRequest.model_validate(
        {
            "clientTurnId": str(uuid4()),
            "question": "Assess these roles.",
            "resumeSourceVersionId": resume["id"],
            "jobDescriptionSourceVersionIds": ids,
        }
    )
    assert len(request.job_description_source_version_ids) == 40
    valid_output = ConversationalAnswerDraft(
        kind="comparison",
        grounding_basis="document_evidence",
        heading="Comparison",
        intro="Assessment",
        assessments=[
            RoleAssessmentDraft(job_version_id=str(uuid4()), findings=[])
            for _ in range(40)
        ],
        steps=[],
        evidence_ids=[],
    )
    assert len(valid_output.assessments) == 40
    with pytest.raises(ValidationError):
        ConversationalAnswerDraft(
            kind="comparison",
            grounding_basis="document_evidence",
            heading="Comparison",
            intro="Assessment",
            assessments=[
                RoleAssessmentDraft(job_version_id=str(uuid4()), findings=[])
                for _ in range(41)
            ],
            steps=[],
            evidence_ids=[],
        )


def test_stale_resume_and_foreign_job_versions_are_rejected(
    live_client: LiveClient,
) -> None:
    """Require the active resume and reject any source outside the owner scope."""
    client, _storage, _processor = live_client
    upload_ready_source(client, kind="resume")
    job = upload_ready_source(client, kind="job_description")
    conversation_id = uuid4()
    client.post(
        "/api/v1/conversations", headers=auth(), json={"id": str(conversation_id)}
    )

    stale = client.post(
        f"/api/v1/conversations/{conversation_id}/turns",
        headers=auth(),
        json=send_turn_payload(
            request_id=uuid4(),
            question="Assess my fit.",
            resume_id=str(uuid4()),
            job_ids=[job["id"]],
        ),
    )
    assert stale.status_code == 409
    assert stale.json()["error"]["code"] == "stale_resume"

    upload_ready_source(client, kind="resume", replace=True)
    bob_conversation = uuid4()
    assert (
        client.post(
            "/api/v1/conversations",
            headers=auth("bob"),
            json={"id": str(bob_conversation)},
        ).status_code
        == 201
    )
    bob_resume = upload(client, kind="resume", user="bob").json()
    assert (
        client.post(
            f"/api/v1/sources/{bob_resume['id']}/process", headers=auth("bob")
        ).status_code
        == 200
    )
    foreign_job = client.post(
        f"/api/v1/conversations/{bob_conversation}/turns",
        headers=auth("bob"),
        json=send_turn_payload(
            request_id=uuid4(),
            question="Assess my fit.",
            resume_id=bob_resume["id"],
            job_ids=[job["id"]],
        ),
    )
    assert foreign_job.status_code == 409
    assert foreign_job.json()["error"]["code"] == "stale_job_selection"
