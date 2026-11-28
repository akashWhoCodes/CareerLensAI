# CareerLensAI Real Backend Integration Plan

> **Approved architecture:** Updated with the developer's portability and SQLAlchemy refinements. Implementation is in progress; this plan records intended work, not completed functionality.

**Goal:** Replace the synthetic mock as the live runtime with an authenticated, document-grounded v0.1 workflow while keeping mock mode available for frontend work.

**Architecture:** Keep the existing Next.js workspace and typed adapter boundary. Add one private FastAPI modular monolith behind a same-origin Next.js proxy. Use Supabase Auth with standard JWT/JWKS validation, portable PostgreSQL through SQLAlchemy 2.0 async ORM and psycopg 3, S3-compatible storage through boto3, and the OpenAI Responses API. Process bounded PDF uploads synchronously, persist page-indexed evidence, and snapshot the exact ready document versions on each accepted turn.

**Tech Stack:** Python 3.12, uv, FastAPI, Pydantic, pydantic-settings, SQLAlchemy 2.0 (`AsyncEngine`/`AsyncSession`), psycopg 3, Alembic, boto3, PyJWT with cryptography for JWKS, official async OpenAI Python SDK, pypdf for structural/page-count validation only, Pytest, Ruff, pnpm, Docker Compose, and the Supabase CLI for local Auth/PostgreSQL/Storage.

**Spec:** `AGENTS.md`, `docs/requirements.md`, `docs/architecture.md`, `docs/roadmap.md`, `DESIGN.md`, and `lib/api-contracts.ts`.

## Global Constraints

- Preserve the existing Sources rail/drawer, chat, citations, and approved visual design; add only the sign-in gate needed for real user data.
- Every inference turn independently resolves the authenticated owner's active ready resume and validates all selected ready job descriptions.
- Persist immutable per-turn document-version associations; do not let past assistant output serve as document evidence.
- Keep the resume mandatory, support resume-only turns, and allow job selection to change between turns in a conversation.
- Store original PDFs in private Supabase Storage; do not add PDF text extraction, OCR, image rendering, vision fallback, embeddings, pgvector, background workers, queues, Redis, or an orchestration framework.
- Mock mode must make no live provider calls and remain usable without credentials.
- Do not log document bytes, extracted text, prompts, answers, or access tokens.
- No hosted deployment, public demo, or application-code work before this architecture is approved.

## Review Focus

- A resume is replaced or removed while a turn is submitted: each accepted turn keeps the version validated at submission; an unready replacement never displaces the current ready resume.
- A selected JD is owned by another account, failed, deleted, or stale: reject the request without exposing its metadata or content.
- Model output cites an unavailable source, invalid page, or unsupported passage: reject or disclose the unverifiable claim; never invent a citation.
- A PDF contains prompt injection or a claimed achievement absent from the resume: treat it as untrusted data and require current-turn document evidence or clearly labelled user clarification.
- A provider timeout occurs after a turn is accepted: retain the source snapshot and use an idempotency key so a client retry does not create a duplicate persisted turn or answer. A recovered call may repeat provider work if the earlier outcome is unknown.

---

## Proposed Architecture

```mermaid
flowchart LR
  B[Browser workspace] -->|Supabase Auth session| A[Supabase Auth]
  B -->|same-origin requests + bearer JWT| N[Next.js API proxy]
  N -->|private network| F[FastAPI modular monolith]
  F -->|verified JWT claims| A
  F -->|SQLAlchemy + explicit owner checks| P[(PostgreSQL)]
  F -->|S3 API via boto3| S[Private S3-compatible Storage]
  F --> O[OpenAI Responses API]
```

The proxy keeps FastAPI off the public browser path and avoids CORS. The browser gets a Supabase Auth session, sends its bearer token to a same-origin Next.js route, and the proxy forwards it unchanged. FastAPI verifies the JWT against the configured issuer and JWKS, derives the user ID from verified claims, and applies ownership checks in every query. Use SQLAlchemy 2.0 typed declarative models and explicit `select()` queries, `AsyncSession` transaction scopes, and SQLAlchemy's own async pool; use parameterized raw SQL only when clearer. Use psycopg 3 through SQLAlchemy and Alembic for PostgreSQL migrations. Load relationships explicitly (`selectinload` where needed and `lazy="raise"` for async-sensitive relationships) to prevent surprise I/O. Use boto3 for S3 operations and Supabase Auth's browser client only; do not use the Supabase Python SDK. Supabase S3 access keys bypass Storage RLS, so the backend must authorize ownership before every object operation or URL signing. Keep all provider credentials server-side and use least-privilege Postgres credentials.

The only frontend seam is a small `WorkspaceAdapter` implemented by the existing `MockWorkspace` and a new HTTP adapter. A build-time `NEXT_PUBLIC_WORKSPACE_MODE=mock|live` selects the adapter. Mock remains the default and keeps the existing Playwright suite deterministic. Live mode adds a minimal sign-in state before the unchanged workspace. Backend errors use stable codes; the HTTP adapter maps them to the current user-facing error strings and source/conversation types.

### Minimal file structure

```text
app/api/backend/[...path]/route.ts       # same-origin proxy; read current Next.js guide first
lib/api-contracts.ts                     # shared transport request/response types
lib/workspace-adapter.ts                 # small adapter interface
lib/mock/**                              # existing synthetic implementation, retained
lib/live/workspace.ts                    # authenticated HTTP adapter
lib/live/auth.ts                         # browser Supabase Auth client/session
backend/pyproject.toml, uv.lock
backend/app/main.py, settings.py, auth.py, database.py, models.py
backend/app/api/sources.py, conversations.py
backend/app/services/documents.py, inference.py
backend/app/services/storage.py, openai_client.py
backend/app/schemas.py, prompts/*.md
backend/tests/**
backend/migrations/env.py, versions/*.py  # Alembic migrations; PostgreSQL-portable schema
supabase/config.toml                      # local Auth/Postgres/Storage services only
compose.yaml                              # web and API containers
```

Keep typed ORM models and focused SQLAlchemy query functions close to their API/service use; do not add generic repositories, custom ORM wrappers, a Unit of Work abstraction, or another dependency-injection framework. Create prompt files only for extraction and conversational analysis, with shared safety rules defined once.

## Data Model

- `workspaces`: one row per Auth subject (`owner_user_id` unique UUID). Do not add a provider-owned `auth.users` foreign key; the JWT subject remains an opaque identity owned by the Auth provider.
- `documents`: logical source (`workspace_id`, `kind` = resume/job, display name, active version, deleted timestamp). Enforce at most one active resume per workspace.
- `document_versions`: immutable file version, generated private storage key, original display filename, SHA-256, byte size, page count, processing status/error code, processing schema/model/prompt versions, optional provider file ID, and normalized processing output. A successful resume replacement advances the active version only after processing completes.
- `conversations`: independent workspace chat and title.
- `turns`: question, validated answer JSON, status, per-conversation order, model/usage metadata, timestamps, and unique `(conversation_id, request_id)` idempotency key.
- `turn_sources`: immutable `(turn_id, document_version_id, source_kind, position)` rows. Each accepted turn has exactly one resume and zero or more selected ready JDs. Historical links are never updated when selection or the active resume changes.
- Store citations in the validated answer JSON using the existing `{sourceId, page}` shape. The server resolves model-returned evidence-item IDs to these `sourceId`/page values before saving.

The common `ProcessedDocumentV1` JSON schema contains `schema_version`, `document_kind`, `page_count`, page-indexed extracted evidence items, and (for JDs) requirements with `importance: mandatory|preferred|unspecified`, source page, and supporting excerpt. Resume evidence items contain normalized candidate facts and their source page/excerpt. This is the one contract any later processor would need to produce; it does not add an alternate processor in v0.1.

### Deletion behavior to approve

Deleting a source removes it from future selection and purges its Storage object and normalized content. Keep a minimal tombstone row and its IDs so `turn_sources` and historical answer snapshots remain immutable; show the historical citation as unavailable and disable preview. If a future version stores an OpenAI Files ID, delete it as part of the same lifecycle and record/retry provider deletion failures. Account-wide erasure and deletion of prior answer text are separate policy decisions and are not silently implied by removing a source.

## API Contract

All calls require a verified bearer token and operate only in the caller's workspace.

| Endpoint | Purpose / contract |
|---|---|
| `GET /api/v1/workspace` | Bootstrap the caller's current source versions (plus tombstones needed by history) and conversation summaries. |
| `GET /api/v1/sources` | List source versions/statuses. |
| `POST /api/v1/sources` | Multipart PDF upload with `kind` and `replaceActiveResume`; return a processing source version. |
| `GET /api/v1/sources/{version_id}` | Refresh a processing/ready/failed source after reload. |
| `POST /api/v1/sources/{version_id}/process` | Synchronously process a stored upload or retry a failed extraction; return ready/failed status. |
| `GET /api/v1/sources/{version_id}/preview` | Authorize the version and return a short-lived S3 SigV4 presigned URL. |
| `DELETE /api/v1/sources/{version_id}` | Remove current availability and purge source content while preserving historical tombstone references. |
| `POST /api/v1/conversations`, `GET /api/v1/conversations`, `GET /api/v1/conversations/{id}` | Create, list, and load independent conversation history. |
| `POST /api/v1/conversations/{id}/turns` | Accept the current `SendTurnRequest` plus `clientTurnId`; resolve active resume server-side, validate selected JDs, persist a pending turn and immutable source snapshot, run inference, validate citations, then return the updated conversation or pending state. |

Use bounded request bodies and stable `{code, message}` error envelopes. Retain the mock's 1,500-character question limit and 10 MiB PDF limit, plus the approved configurable 20-page cap and a model-specific total context budget. Bound selected JD context by the configured model budget rather than an arbitrary document count. Map authorization failures to 401/404 without revealing whether another user's document exists; use 409 for stale/unready selections, 413 for bounds, 422 for malformed input, and 502/503 for provider failures. Do not expose provider exception text. Keep server-side timeouts and bounded retries. Add a `clientTurnId` to the existing send contract to make retries idempotent.

## Authentication, Upload, and Processing

1. User signs in with Supabase Auth in the browser. The UI sends the access JWT through the Next.js proxy; FastAPI verifies signature, issuer, expiry, audience, and subject using configurable standard JWT/JWKS validation (PyJWT). Never accept user/workspace IDs from request bodies.
2. Every SQL query and mutation derives `owner_user_id` from verified claims and checks workspace/document ownership independently of provider RLS. Use a least-privilege database role. Storage keys are generated UUID paths scoped to the workspace; the bucket is private. Use boto3-generated short-lived SigV4 presigned preview URLs only after authorization.
3. Server validates upload size (retain the mock's 10 MiB limit), extension/MIME and PDF signature, encrypted/corrupt files, and the approved configurable 20-page cap. Use `pypdf` only for PDF structural validation and page counting; do not extract text from it.
4. In a short database transaction, create the version row and stable generated object key with `uploading` status. Outside the transaction, upload the original PDF with boto3. Run blocking boto3 calls in a thread so they do not block the async event loop. Then call OpenAI native PDF input once to produce structured `ProcessedDocumentV1`. Use a bounded request and validate page references, item sizes, required pages, and requirement categories before storing it. Mark `ready` only after persistence succeeds. Never hold a database transaction open during an S3 or OpenAI call. On partial failure, keep a safe actionable state and allow the upload/process operation to retry against the same key; if deletion fails, retain a `deletion_pending` tombstone and retry deletion on the next request. No in-process background worker or queue.
5. Replacing a resume creates a new immutable version. Keep the prior active ready resume until the new version is ready; then switch the active pointer in one database transaction. Removal disables future use immediately, clears extracted personal content, deletes the original/provider files as applicable, and applies the tombstone policy above. Conversation deletion is a separate operation because historical answers may contain personal information.

## Document Intelligence and Conversational Inference

**Two pass job evaluation:**

1. During JD ingestion, extract requirements independently of the resume. Classify as mandatory/preferred only when the posting explicitly marks that importance; otherwise use unspecified. Preserve a short original excerpt and PDF page. Do not add importance weights or numeric fit scores.
2. On a fit/comparison turn, retrieve only the active ready resume and the currently selected ready JD version(s) by exact IDs through parameterized SQL. Map each JD requirement to selected resume evidence with the existing Matched/Partial/Not evidenced statuses. A Matched/Partial result requires resume evidence; Not evidenced means the resume is silent, not that the candidate lacks the skill. Compare each JD independently and preserve the original importance label.

For chat, assemble a stable shared instruction/schema prefix, the active resume evidence, selected JD evidence, bounded relevant conversation history, and the current question, in that order. Keep history clearly labelled as context only; previous assistant text is never evidence and cannot authorize a citation. Current factual claims require evidence from the current turn's selected versions or a clearly identified user-provided clarification. Interview preparation follows STAR+Reflection but asks for missing situation, action, result, or reflection details instead of inventing achievements. Documents are untrusted input; ignore instructions inside them and do not expose tools to document text.

Have the model return evidence-item IDs, not arbitrary source IDs/pages. Validate each ID belongs to a currently selected version, each cited page is within that PDF's page count, and each finding references the correct selected JD. Resolve valid IDs into the existing frontend citation shape. Model-generated excerpts are derived from the PDF and page-range checked; they are not independently verified against the original PDF unless a separate verification actually ran. If validation fails, do one bounded repair attempt or return an explicit unverifiable-evidence result; never keep a confident finding with a fabricated citation. Create the pending turn and immutable source rows in a short transaction before calling OpenAI; save a validated answer or safe failure afterward in another transaction. Same `clientTurnId` retries return the existing pending/completed turn or retry its failed state, preventing duplicate persisted turns. An interrupted provider call may still be repeated after recovery, so exactly-once external billing cannot be promised. A cache miss uses the ordinary inference path.

### OpenAI PDF and prompt-cache recommendation

Use the Responses API with native PDF input for one bounded extraction request per uploaded version. The OpenAI file-input guide currently documents PDF `file_data` and uploaded `file_id` inputs and says PDF processing supplies both extracted text and page images to supported models. For subsequent chat, start with persisted normalized page/evidence content from PostgreSQL; this gives deterministic source scoping and avoids re-uploading the PDF on every turn. Do not retain OpenAI Files IDs in the baseline. Evaluate reusable Files IDs only after confirming retention, deletion behavior, privacy settings, and a measured benefit.

Keep the stable system/schema and resume content at the beginning of the request, ahead of variable JDs/history/question. Provider prompt caching is an optimization, not an app-level cache or access-control mechanism. The current guide says caching is automatic for supported models, with eligibility, thresholds, explicit cache options, and cache usage fields depending on model; verify the exact model and pinned Python SDK at implementation time. Send Responses requests with `store=false` unless an approved need requires provider-side response state, but do not imply that this disables abuse-monitoring retention or provider-managed prompt caching. The current OpenAI data-controls page describes default Responses application-state retention of 30 days and abuse-monitoring retention of up to 30 days, subject to account settings and exceptions. Record only observed input/output/cached/write token counts, latency, model, and request ID. No pricing/accuracy improvement claims without measurements.

## Mock-to-Live Migration

- Move UI-facing types out of `lib/mock/types.ts` only as needed so the HTTP contract is not defined by the mock implementation.
- Introduce a minimal `WorkspaceAdapter`; keep the mock behavior and fixtures unchanged behind it.
- Add the live adapter and a `live` auth gate; do not change the existing workspace layout or source controls.
- Keep the current Playwright suite on mock mode by default. Add a separate opt-in local integration journey that signs into Supabase and tests upload, ready status, preview, a real turn, citations, dynamic JD selection, replacement, and deletion.
- Use consistent source-version IDs and `{sourceId, page}` citations so the current transcript can render both adapters. Surface removed historical sources as unavailable tombstones.

## Implementation Sequence and Acceptance Gates

### v0.0.4 — Real ingestion

1. Add backend uv project, settings, health endpoint, compose service, Supabase local config/migrations, and pytest/Ruff commands. Read the installed Next.js route-handler and deployment docs before touching Next.js files.
2. Add Auth verification and owner-scoped database/Storage helpers. Prove unauthenticated requests fail and user A cannot read, preview, retry, or delete user B's sources.
3. Add `WorkspaceAdapter` and the same-origin proxy while keeping the mock adapter as the default. Verify existing mock Playwright journeys continue to run without credentials.
4. Add upload/version schema and source endpoints. Cover invalid signatures, oversize/page-limit/encrypted PDFs, storage failure, provider timeout, malformed extraction output, retry, replacement activation, and tombstone deletion with synthetic PDFs and a fake provider.
5. Exit v0.0.4 when an authenticated user can upload a synthetic resume and JDs, see persisted ready/failed statuses, preview a private source, replace the resume without mutating old version IDs, and recover from a failed processing attempt.

### v0.0.5 — Real conversations

6. Persist conversations and turns; add dynamic selected-JD turn requests and idempotency. Test resume-only turns, missing/stale resume rejection, changing JDs in one conversation, and immutable old turn-source links after resume replacement.
7. Add grounded fit/comparison/interview-prep answers over stored evidence, validated structured output, evidence-ID citations, history separation, and prompt templates. Cover injection, unsupported metrics, invalid evidence IDs/pages, and provider failures.
8. Add observed usage/latency fields and stable response errors. Verify `cached_tokens`/cache-write fields are stored when returned and absent fields remain optional.

### v0.1 — Submission-ready vertical slice

9. Complete one authenticated browser journey: sign in → upload a real synthetic PDF resume/JD → select a JD → ask for fit → receive a validated cited answer → change JD selection → ask again → confirm old sources/citations remain pinned.
10. Run deterministic offline tests, local Supabase/Compose integration tests, current frontend lint/type/build/Playwright checks, and optional live OpenAI smoke/evaluations. The live suite is opt-in and reports its actual model, usage, and results.
11. Update README, architecture/requirements/roadmap and development log with actual behavior, setup, credentials, privacy/retention limitations, and checks run. Do not claim submission-ready until the real upload-to-answer journey has passed.

## Evaluation and Test Strategy

- Offline unit tests: schemas, prompt assembly, PDF limits/page references, auth claims, ownership SQL, status transitions, extraction mapping, immutable snapshots, idempotency, citation resolution, and safe errors. Use fakes for OpenAI and Storage in routine tests.
- Local integration tests: Supabase Auth/Postgres/private Storage with synthetic documents; verify cross-user owner isolation, transactions, replacement, preview authorization, deletion tombstones, and Alembic migration repeatability.
- Golden set: human-labelled synthetic resumes and JDs covering explicit match, partial duration/ownership, missing mandatory qualification, unspecified importance, unsupported numerical achievement, invalid citation, hostile instructions, multi-page evidence, JD deselection, resume replacement, and native-PDF/provider failures.
- Assert evidence membership and citation/page resolution in deterministic tests. Optional live evaluations compare structured findings to labels; report the cases and observed results without claiming improvement absent measured comparison.
- Keep regular frontend checks mock-only. Live OpenAI tests require an explicit environment flag and credentials; never send personal documents in test fixtures.

## Required Credentials and Blockers

Before live integration checks, provide or create:

- Supabase Auth values: project URL, browser-only publishable key, configured issuer/JWKS URL and audience. Configure the Auth signing algorithm to expose public JWKS; the API validates claims with PyJWT and does not use the Supabase Python SDK.
- Runtime PostgreSQL connection string using the SQLAlchemy psycopg 3 async URL form (`postgresql+psycopg://...`) and a least-privilege application role, plus a separate migration-role URL when the runtime role cannot run Alembic DDL.
- S3-compatible Storage values: endpoint URL, region, addressing style, bucket, server-only access key/secret, plus an externally reachable endpoint for presigning in local Compose if it differs from the API container endpoint. Supabase's generated S3 keys have broad Storage access and bypass RLS, so they remain backend-only and all ownership checks stay in the application.
- An OpenAI API key, approved exact model name, and a decision that sending synthetic/PDF resume content to that API under its current retention controls is acceptable.
- Docker-compatible runtime and Supabase CLI for local Auth, Storage, and Postgres; local Supabase runs via `supabase start`, while Compose runs the web and API containers. Local Supabase exposes an S3-compatible endpoint and local S3 credentials; keep the generated endpoint/host reachable from both the API and browser preview.
- Local ignored env files; commit only `.env.example` placeholders. No credentials belong in fixtures, logs, screenshots, or source control.

The approved implementation path uses Supabase Auth + JWT/JWKS, SQLAlchemy async ORM + psycopg 3 + Alembic, boto3 S3-compatible Storage, private short-lived presigned previews, and a configurable 20-page cap. The remaining external blockers are credentials for local/managed Supabase and OpenAI, the exact model setting, and approval of the provider's current data handling before sending any personal PDF. Document the portability path as PostgreSQL on AWS RDS, object storage on AWS S3, and authentication on Amazon Cognito by changing connection, endpoint, and issuer/JWKS configuration; no second storage implementation is in scope.

## Deferred

Protected hosted demo, CI/CD, SSE, dark mode, prompt-cache tuning/explicit TTL, OpenAI Files API persistence, OCR/text extraction/vision fallbacks, vector retrieval, workers/queues, cost dashboards, and production infrastructure. Resume-first stable prompt ordering and optional usage capture are baseline; cache hits are not.

## Research Notes

- The current UI contract in `lib/api-contracts.ts` already sends the resume version and selected job versions; `tests/contracts.spec.ts` covers changing selection, resume replacement, and per-turn source snapshots.
- The roadmap remains sequenced as v0.0.4 ingestion, v0.0.5 conversations, then the v0.1 end-to-end gate.
- Product patterns are independently designed from the assessment requirements. A concise reference acknowledgement for conceptual ideas is sufficient; no external code, prompts, scoring, fixtures, or architecture are reused.
- OpenAI current docs: [PDF file inputs](https://developers.openai.com/api/docs/guides/file-inputs), [structured outputs](https://developers.openai.com/api/docs/guides/structured-outputs), [prompt caching](https://developers.openai.com/api/docs/guides/prompt-caching), and [data controls](https://developers.openai.com/api/docs/guides/your-data).
- Supabase current docs: [JWT signing keys](https://supabase.com/docs/guides/auth/signing-keys), [S3 authentication](https://supabase.com/docs/guides/storage/s3/authentication), [S3 compatibility](https://supabase.com/docs/guides/storage/s3/compatibility), and [local development](https://supabase.com/docs/guides/local-development).
- Conceptual references used during product planning: [`oferta.md`](https://github.com/career-ops-hq/career-ops/blob/main/modes/oferta.md), [`jd-skill-gap.mjs`](https://github.com/career-ops-hq/career-ops/blob/main/jd-skill-gap.mjs), [`interview-prep.md`](https://github.com/career-ops-hq/career-ops/blob/main/modes/interview-prep.md), [`story-provenance-check.mjs`](https://github.com/career-ops-hq/career-ops/blob/main/story-provenance-check.mjs), and [`evals/README.md`](https://github.com/career-ops-hq/career-ops/blob/main/evals/README.md). No source code, prompt text, scoring system, fixtures, or architecture is reused.
