# Backend Quality Refactor Implementation Plan

> **Execution:** Inline implementation in this session, with a focused independent Backend Architect review. Do not commit.

**Goal:** Separate source HTTP routes from lifecycle/database/provider logic and enforce documented Python style, static typing, tests, migrations, and CI.

**Architecture:** Keep `app/api/sources.py` as a thin controller and move source ownership, SQL, transactions, lifecycle, and external orchestration to plain functions in `app/services/sources.py`. Use focused application errors translated centrally by FastAPI; retain the existing model, schema, auth, validation, storage, processor, and database modules.

**Tech Stack:** Python 3.12, FastAPI, SQLAlchemy 2.0 async, psycopg 3, Alembic, Ruff, Pyright, pytest, uv, GitHub Actions.

**Spec:** User request in the 2026-11-29 backend engineering quality and architecture refactor; `docs/superpowers/plans/2026-11-28-real-backend-integration.md`; `AGENTS.md`.

## Global Constraints

- Preserve API paths, status codes, error envelope, and frontend response fields.
- Preserve owner filters, source/version locks, processing claims, active resume behavior, request limits, and tombstone cleanup.
- Do not hold SQL transactions open during S3 or OpenAI calls.
- Do not change schema, add product behavior, start live integrations, or redesign the frontend.
- Do not add repositories, ORM wrappers, Unit of Work abstractions, or DI frameworks.
- Keep PostgreSQL/psycopg, boto3, Supabase JWT/JWKS, and existing runtime dependencies unchanged.
- Do not commit or publish.

## Review Focus

- Foreign-owner reads remain indistinguishable from missing sources: existing API test plus direct service ownership test.
- Replacement and concurrent processing keep the latest-version/attempt checks: existing replacement and concurrent API tests.
- OpenAI/S3 calls stay outside transactions: service boundaries and explicit transaction scopes; preserve failure-path API tests.
- Multipart size is rejected before parsing: preserve existing oversized upload test.
- Deletion remains tombstoned and retryable across every version: preserve existing deletion API test.

## Tasks

### Task 1: Source service and domain errors

**Files:** `backend/app/api/sources.py`, new `backend/app/api/dependencies.py`, new `backend/app/services/sources.py`, new `backend/app/errors.py`, `backend/app/main.py`, new `backend/tests/test_source_service.py`, new `backend/tests/test_layer_boundaries.py`.

- [x] Add failing tests for API/service layer boundaries and direct service owner isolation.
- [x] Move SQL, transaction scopes, source lifecycle, PDF validation orchestration, and storage/processor orchestration to explicit service functions accepting `AsyncSession`, owner IDs, settings, and provider protocols.
- [x] Keep route parsing, authentication dependencies, service calls, and HTTP headers in API modules.
- [x] Map meaningful service errors centrally while preserving the current JSON envelope/status codes.
- [x] Run focused and full existing API/service tests.

### Task 2: Python standards and static typing

**Files:** handwritten Python under `backend/app`, `backend/migrations`, and `backend/tests`; `backend/pyproject.toml`, `backend/uv.lock`.

- [x] Add concise PEP 257/Google docstrings and complete parameter/return annotations.
- [x] Configure Ruff lint families E/W/F/I/D/ANN/N/UP/B/S/ASYNC/SIM/C4/RUF, Google docstrings, and the documented 88-character formatter.
- [x] Add only justified per-file/rule exceptions for tests, FastAPI, SQLAlchemy, or Alembic.
- [x] Add Pyright as a development dependency in standard mode and resolve application-module diagnostics.
- [x] Run Ruff check/format, Pyright, and `python -m pytest`.

### Task 3: CI and engineering documentation

**Files:** new `.github/workflows/backend-quality.yml`, `AGENTS.md`, `docs/architecture.md`, `docs/development-log.md`.

- [x] Add a credential-free backend workflow for locked install, Ruff, Pyright, pytest, SQLite migration consistency, PostgreSQL offline SQL generation, and lock checks.
- [x] Document module responsibilities, session lifecycle, code conventions, exceptions, safeguards, and required local checks in `AGENTS.md` and architecture docs.
- [x] Record only verified changes/checks and retain live PostgreSQL/provider limitations in the development log.
- [x] Run the complete requested quality gates and review the final diff; the independent Backend Architect review found no actionable issues.

## Done Criteria

All three tasks complete; original HTTP behavior tests remain unchanged and pass; direct service and layer-boundary tests pass; Ruff check and formatter, Pyright, `python -m pytest`, uv lock, SQLite Alembic consistency, offline PostgreSQL SQL generation, and `git diff --check` pass; CI and documentation match the actual implementation. Live PostgreSQL/provider compatibility remains explicitly unclaimed.
