from __future__ import annotations

import asyncio
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from threading import Event
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from pypdf import PdfWriter
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.auth import AuthenticationError, Principal
from app.database import Base
from app.main import create_app
from app.schemas import ProcessedDocumentV1
from app.services.processor import ProcessorError
from app.services.storage import StorageError
from app.settings import Settings

ALICE = UUID("aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa")
BOB = UUID("bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb")


def pdf() -> bytes:
    writer = PdfWriter()
    writer.add_blank_page(width=612, height=792)
    output = BytesIO()
    writer.write(output)
    return output.getvalue()


def processed(kind: str = "resume") -> ProcessedDocumentV1:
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
    async def authenticate(self, token: str) -> Principal:
        if token == "alice-token":
            return Principal(user_id=ALICE)
        if token == "bob-token":
            return Principal(user_id=BOB)
        raise AuthenticationError("Invalid access token")


class FakeStorage:
    def __init__(self):
        self.objects: dict[str, bytes] = {}
        self.deleted: list[str] = []
        self.fail_put_count = 0
        self.fail_delete_count = 0

    async def put(self, key: str, data: bytes, sha256: str) -> None:
        if self.fail_put_count:
            self.fail_put_count -= 1
            raise StorageError("synthetic upload failure")
        self.objects[key] = data

    async def get(self, key: str) -> bytes:
        return self.objects[key]

    async def delete(self, key: str) -> None:
        if self.fail_delete_count:
            self.fail_delete_count -= 1
            raise StorageError("synthetic deletion failure")
        self.objects.pop(key, None)
        self.deleted.append(key)

    async def presigned_get_url(self, key: str) -> str:
        return f"https://storage.example.test/{key}?signed=1"


class FakeProcessor:
    def __init__(self):
        self.fail_next = False
        self.result: ProcessedDocumentV1 | None = None
        self.block_next = False
        self.started = Event()
        self.release = Event()

    async def process_pdf(self, data: bytes, *, kind: str, page_count: int) -> ProcessedDocumentV1:
        if self.fail_next:
            self.fail_next = False
            raise ProcessorError("synthetic processing failure")
        if self.block_next:
            self.block_next = False
            self.started.set()
            await asyncio.to_thread(self.release.wait, 5)
        return self.result or processed(kind)


@pytest.fixture
def live_client(tmp_path):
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

    async def create_tables():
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
        authenticator=TestAuthenticator(),
    )
    with TestClient(app) as client:
        yield client, storage, processor
    asyncio.run(engine.dispose())


def auth(user: str = "alice") -> dict[str, str]:
    return {"Authorization": f"Bearer {user}-token"}


def upload(client: TestClient, *, kind="resume", replace=False, user="alice"):
    return client.post(
        "/api/v1/sources",
        headers=auth(user),
        data={"kind": kind, "replaceActiveResume": str(replace).lower()},
        files={"file": (f"{kind}.pdf", pdf(), "application/pdf")},
    )


def retry_upload(client: TestClient, version_id: str, *, user="alice", data: bytes | None = None):
    return client.post(
        f"/api/v1/sources/{version_id}/retry-upload",
        headers=auth(user),
        files={"file": ("resume.pdf", data or pdf(), "application/pdf")},
    )


def test_authenticated_upload_process_and_preview_are_owner_scoped(live_client):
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
        client.get(f"/api/v1/sources/{source['id']}/preview", headers=auth("bob")).status_code
        == 404
    )
    assert client.delete(f"/api/v1/sources/{source['id']}", headers=auth("bob")).status_code == 404


def test_resume_replacement_keeps_previous_version_reference(live_client):
    client, _storage, _processor = live_client
    first = upload(client).json()
    assert client.post(f"/api/v1/sources/{first['id']}/process", headers=auth()).status_code == 200

    replacement_response = upload(client, replace=True)
    assert replacement_response.status_code == 201
    second = replacement_response.json()
    assert second["version"] == 2
    assert (
        client.post(f"/api/v1/sources/{second['id']}/process", headers=auth()).json()["status"]
        == "ready"
    )

    sources = client.get("/api/v1/sources", headers=auth()).json()
    by_id = {source["id"]: source for source in sources}
    assert by_id[first["id"]]["listed"] is False
    assert by_id[second["id"]]["listed"] is True
    assert client.get(f"/api/v1/sources/{first['id']}", headers=auth()).json()["id"] == first["id"]


def test_resume_replacement_requires_explicit_confirmation(live_client):
    client, _storage, _processor = live_client
    first = upload(client).json()
    assert client.post(f"/api/v1/sources/{first['id']}/process", headers=auth()).status_code == 200

    rejected = upload(client, replace=False)

    assert rejected.status_code == 409
    assert rejected.json()["error"]["code"] == "resume_replacement_required"


def test_anonymous_source_upload_is_rejected(live_client):
    client, _storage, _processor = live_client

    response = client.post(
        "/api/v1/sources",
        data={"kind": "resume", "replaceActiveResume": "false"},
        files={"file": ("resume.pdf", pdf(), "application/pdf")},
    )

    assert response.status_code == 401


def test_upload_request_body_limit_rejects_oversized_multipart_before_parsing(live_client):
    client, _storage, _processor = live_client
    oversized = b"x" * (100_000 + 64 * 1024)

    response = client.post(
        "/api/v1/sources",
        headers=auth(),
        data={"kind": "resume", "replaceActiveResume": "false"},
        files={"file": ("resume.pdf", oversized, "application/pdf")},
    )

    assert response.status_code == 413
    assert response.json()["error"]["code"] == "request_too_large"


def test_malformed_upload_fields_use_the_stable_error_shape(live_client):
    client, _storage, _processor = live_client

    response = client.post(
        "/api/v1/sources",
        headers=auth(),
        files={"file": ("resume.pdf", pdf(), "application/pdf")},
    )

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "invalid_request"


def test_failed_storage_upload_can_retry_the_same_version(live_client):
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
        client.post(f"/api/v1/sources/{failed_version['id']}/process", headers=auth()).json()[
            "status"
        ]
        == "ready"
    )


def test_failed_resume_replacement_does_not_displace_active_version(live_client):
    client, _storage, processor = live_client
    first = upload(client).json()
    assert client.post(f"/api/v1/sources/{first['id']}/process", headers=auth()).status_code == 200
    replacement = upload(client, replace=True).json()
    processor.fail_next = True

    failed = client.post(f"/api/v1/sources/{replacement['id']}/process", headers=auth())

    assert failed.status_code == 502
    by_id = {item["id"]: item for item in client.get("/api/v1/sources", headers=auth()).json()}
    assert by_id[first["id"]]["listed"] is True
    assert by_id[replacement["id"]]["status"] == "failed"
    assert by_id[replacement["id"]]["listed"] is True

    retried = client.post(f"/api/v1/sources/{replacement['id']}/process", headers=auth())
    assert retried.status_code == 200
    assert retried.json()["listed"] is True


def test_invalid_processor_page_count_is_not_marked_ready(live_client):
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


def test_retrying_superseded_failed_resume_does_not_make_it_active(live_client):
    client, _storage, processor = live_client
    first = upload(client).json()
    assert client.post(f"/api/v1/sources/{first['id']}/process", headers=auth()).status_code == 200

    second = upload(client, replace=True).json()
    processor.fail_next = True
    assert client.post(f"/api/v1/sources/{second['id']}/process", headers=auth()).status_code == 502

    third = upload(client, replace=True).json()
    assert client.post(f"/api/v1/sources/{third['id']}/process", headers=auth()).status_code == 200

    stale_retry = client.post(f"/api/v1/sources/{second['id']}/process", headers=auth())

    assert stale_retry.status_code == 409
    assert stale_retry.json()["error"]["code"] == "source_superseded"
    by_id = {item["id"]: item for item in client.get("/api/v1/sources", headers=auth()).json()}
    assert by_id[third["id"]]["listed"] is True
    assert by_id[second["id"]]["status"] == "failed"


def test_concurrent_processing_request_does_not_duplicate_extraction(live_client):
    client, _storage, processor = live_client
    source = upload(client).json()
    processor.block_next = True

    with ThreadPoolExecutor(max_workers=1) as executor:
        first_attempt = executor.submit(
            client.post, f"/api/v1/sources/{source['id']}/process", headers=auth()
        )
        assert processor.started.wait(timeout=5)
        second_attempt = client.post(f"/api/v1/sources/{source['id']}/process", headers=auth())
        processor.release.set()
        first_response = first_attempt.result(timeout=10)

    assert second_attempt.status_code == 409
    assert second_attempt.json()["error"]["code"] == "processing_in_progress"
    assert first_response.status_code == 200


def test_delete_during_processing_does_not_restore_the_source(live_client):
    client, storage, processor = live_client
    source = upload(client).json()
    processor.block_next = True

    with ThreadPoolExecutor(max_workers=1) as executor:
        processing = executor.submit(
            client.post, f"/api/v1/sources/{source['id']}/process", headers=auth()
        )
        assert processor.started.wait(timeout=5)
        deleted = client.delete(f"/api/v1/sources/{source['id']}", headers=auth())
        processor.release.set()
        processing_response = processing.result(timeout=10)

    assert deleted.status_code == 204
    assert processing_response.status_code == 404
    assert client.get(f"/api/v1/sources/{source['id']}", headers=auth()).status_code == 404
    assert storage.objects == {}


def test_deleting_a_source_purges_all_versions_and_retries_pending_deletes(live_client):
    client, storage, _processor = live_client
    first = upload(client).json()
    assert client.post(f"/api/v1/sources/{first['id']}/process", headers=auth()).status_code == 200
    second = upload(client, replace=True).json()
    assert client.post(f"/api/v1/sources/{second['id']}/process", headers=auth()).status_code == 200
    storage.fail_delete_count = 1

    failed_delete = client.delete(f"/api/v1/sources/{first['id']}", headers=auth())
    assert failed_delete.status_code == 503
    assert len(storage.objects) == 1
    assert client.get(f"/api/v1/sources/{second['id']}", headers=auth()).status_code == 404

    retried_delete = client.delete(f"/api/v1/sources/{second['id']}", headers=auth())

    assert retried_delete.status_code == 204
    listed = client.get("/api/v1/sources", headers=auth()).json()
    assert all(item["status"] == "deleted" and item["listed"] is False for item in listed)
