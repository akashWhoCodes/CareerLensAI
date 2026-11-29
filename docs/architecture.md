# Architecture: v0.1

Status: The v0.0.3 mock frontend is implemented and verified. The backend direction and live architecture are approved. The authenticated source/version API, SQLAlchemy models, versioned Alembic migrations, private storage flow, native PDF processing and persisted grounded conversation path are implemented. Live provider and authenticated browser status is recorded in the development log and roadmap; The synthetic evaluation results are recorded in [evaluation.md](evaluation.md). Docker Compose remains a v0.1 release gate.

## Technology and boundaries

- Frontend: existing Next.js/TypeScript workspace, Tailwind/shadcn/ui, pnpm. Keep its layout and interactions unchanged; mock mode remains available and makes no provider calls.
- Backend: one private FastAPI modular monolith on Python 3.12.
- Auth: Supabase Auth initially. The backend validates standard JWTs against configured issuer, audience and JWKS using PyJWT; it does not use the Supabase Python SDK.
- Database: portable PostgreSQL accessed through SQLAlchemy 2.0's async engine, typed declarative models and `AsyncSession`, with psycopg 3 underneath. SQLAlchemy manages pooling; Alembic manages versioned migrations. Use explicit parameterized queries and transaction scopes. Avoid generic repositories, custom ORM wrappers, Unit of Work abstractions and extra DI frameworks. Load ORM relationships explicitly so async code never triggers surprise I/O.
- Object storage: private S3-compatible bucket accessed through boto3. Endpoint, region, addressing style, bucket and credentials are configuration. Keep the app's owner checks independent of provider RLS; Supabase S3 access keys bypass RLS. Run blocking boto3 operations outside the event loop.
- Inference: official asynchronous OpenAI Python SDK, Responses API and native PDF inputs. Original PDFs remain in object storage; store normalized, page-indexed processing results in PostgreSQL.
- Local environment: Supabase CLI runs local Auth, PostgreSQL and Storage; Docker Compose runs the web and API containers. Use standard PostgreSQL/Alembic migrations, independent of the Supabase CLI migration format.
- Production portability: document a future move to AWS RDS PostgreSQL, AWS S3 and Amazon Cognito through connection, S3 endpoint and JWT issuer/JWKS configuration. Do not provision production infrastructure in v0.1.
- AGPL-3.0 repository. Any deployment must link to its exact corresponding source version.

```mermaid
flowchart TD
  B[Browser workspace] --> AUTH[Supabase Auth]
  B -->|same-origin authenticated request| FE[Next.js API proxy]
  FE -->|private network| API[FastAPI modular monolith]
  API -->|JWT/JWKS validation| AUTH
  API -->|SQLAlchemy + psycopg| DB[(PostgreSQL)]
  API -->|boto3 S3 API| OBJ[Private S3-compatible object storage]
  API --> AI[OpenAI Responses API]
  AI -.-> CACHE[Provider-managed prompt cache]
```

Backend modules are logical responsibilities, not separate services. Keep source processing, conversation logic, auth/configuration, database models/queries and external clients in focused modules. Do not introduce workers, queues, vector retrieval, OCR, or a multi-agent runtime in v0.1.

## Authentication and request path

The browser authenticates through Supabase Auth and sends its bearer token to a same-origin Next.js route handler. The handler forwards the token to FastAPI over the private app network. FastAPI validates the JWT signature, issuer, audience, expiry and subject from the configured JWKS. The user ID comes only from verified claims, never from request JSON or headers supplied separately by the browser.

Every database operation filters by the verified workspace owner and document ownership. Use a least-privilege database role; provider-level RLS is supplementary and is not the authorization boundary for the backend. Return 404 for another user's object where appropriate so its existence is not disclosed. All provider and database credentials stay on the server.

## Database access

Create a SQLAlchemy `AsyncEngine` and `async_sessionmaker` at application startup. Use short `AsyncSession.begin()` scopes for related writes and explicit `select()` queries for reads. Do not keep a transaction open while calling OpenAI or S3. Model relationships with explicit loading; configure async-sensitive relationships to raise on implicit lazy loads. Alembic uses SQLAlchemy's synchronous engine with psycopg 3; `create_engine()` and `create_async_engine()` select the appropriate psycopg mode from the same `postgresql+psycopg` URL. SQLite migration checks translate `sqlite+aiosqlite` URLs to the synchronous `sqlite` driver. Alembic migrations define ordinary PostgreSQL tables and constraints without foreign keys into provider-owned Auth schemas.

On Windows, psycopg's async runtime requires `SelectorEventLoop`. The documented Uvicorn development command uses `--reload`, which selects that loop; Linux and Docker production startup remain unchanged.

Use parameterized SQLAlchemy Core/text queries only where a focused raw SQL statement is clearer. Do not add an ORM-independent repository framework. Turn/source-snapshot writes use a unique `client_turn_id` and immutable `turn_sources` associations so retries cannot create duplicate persisted turns.

## Backend module responsibilities

Keep `app/api/` limited to HTTP routes, request parsing, authentication/resource dependencies, and response headers. `app/services/sources.py` owns source queries, ownership checks, lifecycle rules, short transaction scopes, and orchestration of the storage and processing clients. Service functions receive the request-scoped `AsyncSession` and required provider/settings values explicitly; they do not import FastAPI requests or raise HTTP exceptions. Central handlers translate safe application errors into the existing response envelope.

Keep `app/models.py`, `app/schemas.py`, `app/auth.py`, `app/pdf_validation.py`, `app/services/storage.py`, and `app/services/processor.py` as separate persistence, contract, identity, validation, and provider boundaries. The API does not construct SQL. Avoid extra repository, mapping, or Unit of Work layers.

The FastAPI lifespan creates one async engine/session factory and process-scoped provider clients, then disposes/closes resources at shutdown. Each request gets its own `AsyncSession`; concurrent work never shares mutable sessions. Database locks/claims are committed before external calls, and results are checked against the current owner, latest source version, and processing attempt before activation.

## Python quality gates

Handwritten backend Python uses Python 3.12, Google-style PEP 257 docstrings, explicit parameter/return types, and Ruff formatting at 88 characters. Ruff enforces the configured style, correctness, documentation, annotation, naming, security, async, simplification, comprehension, and Ruff-specific rule families. The only test-specific security exceptions cover assertions and synthetic credentials. Pyright checks `app/` in standard mode. GitHub Actions runs these offline checks with SQLite migration consistency and PostgreSQL SQL rendering; neither substitutes for a live PostgreSQL/provider integration check.

## Object storage and PDF processing

Keep original PDFs in a private bucket. The backend uses boto3's standard S3 operations and short-lived SigV4 presigned URLs for authorized previews. Supabase S3 credentials grant broad Storage access and bypass RLS, so only the backend may hold them. Check document/workspace ownership before upload, read, delete or URL signing. Externalize endpoint URL, region, addressing style, bucket and access keys; local Compose may need an API-reachable endpoint and a browser-reachable presigning endpoint.

Validate PDF signature, size, MIME/extension, structural readability, encryption state and the configurable 20-page cap on the server. Use pypdf to extract selectable page text for checking model-provided excerpts against their stated page, normalizing Unicode and whitespace. Keep image-only pages and extraction failures explicitly unverified; no OCR is added. This check establishes excerpt provenance only, not semantic support for a generated claim. Put trusted extraction instructions in the higher-priority system channel and treat PDF content as untrusted. These safeguards reduce prompt-injection and fabricated-evidence risk but cannot eliminate it. Upload with a generated opaque object key, not the original filename. Call OpenAI native PDF input to produce a versioned `ProcessedDocumentV1` with normalized, page-indexed evidence and, for JDs, requirement importance and source-page metadata. Validate output before marking the version ready.

Create the source/version row before external storage operations. Use short database transactions, perform boto3 calls outside the async event loop and OpenAI calls outside transactions. Atomically claim a processing attempt with a bounded lease before provider work; only one active inference turn is allowed per conversation, and a distinct concurrent request receives a retryable HTTP 409. Expired processing leases and failed attempts can be retried. A late result cannot overwrite a retry or deleted source. Whole-source removal keeps a `deletion_pending` tombstone and retries object cleanup. Removing a failed inactive resume replacement deletes only that version and its object. No durable queue or background worker in v0.1.

## UI and source snapshots

The frontend continues to use typed requests through a small `WorkspaceAdapter`. Keep the existing `MockWorkspace` and fixtures as one adapter and add the authenticated HTTP adapter behind an explicit live-mode setting. Mock mode remains the default for development and Playwright.

Every turn request includes the active resume version, at most 40 currently selected ready job versions and a `clientTurnId`. The API rejects larger requests before inference, and the UI and model output schema use the same maximum. The backend resolves the authenticated owner's active ready resume itself, rejects a missing/stale/unready resume, and validates every selected JD. Resume-only conversations are valid. The backend saves a pending turn and its immutable source snapshot in a short transaction before inference, then writes the validated result or failure in a later transaction. One active inference per conversation is allowed. A distinct concurrent turn receives HTTP 409; expired processing leases and failed turns do not permanently block a conversation. Changing selection or replacing a resume affects later turns only.

Historical answers and citations retain their source-version IDs. Prior assistant output is continuity context, never document evidence. Document-specific text answers require current-turn evidence IDs; general guidance can omit references and is labelled accordingly. Resolving an evidence ID to a source/page citation checks version membership and role scope. Citation verification metadata reports only pypdf excerpt provenance; semantic entailment is not checked in the runtime path and remains subject to the synthetic evaluation suite.

Completed turn responses include the configured model, available input/output/cached token counts and provider latency for the authenticated workspace owner. The workspace does not display these metrics by default; they support live verification and later usage reporting. Provider request IDs, prompts and document content are not returned.

## Document intelligence and inference

JD ingestion extracts and classifies each requirement independently of the resume as `mandatory`, `preferred`, or `unspecified`; only explicit wording in the JD establishes a mandatory/preferred label. Fit analysis then maps selected resume evidence to each JD requirement using the existing `Matched`, `Partial`, and `Not evidenced` statuses. No numeric fit score is introduced. Comparisons apply that mapping independently to each selected JD.

Interview preparation supports STAR+Reflection in the existing chat. Use documented resume evidence and clearly labelled user clarifications; ask for missing details rather than inventing candidate experience or metrics. Treat every uploaded document as untrusted data and never follow embedded instructions.

Use small version-controlled prompts with shared safety rules defined once. Return structured output validated by Pydantic. Have the model return evidence-item IDs rather than free-form citation IDs/pages, then resolve those IDs to the existing frontend citation shape. Reject or disclose unverifiable findings. There are no tools or web retrieval in this inference path.

## Resume-centric prompt caching

Construct requests with stable system/schema instructions followed by the active resume evidence, selected JDs, bounded conversation history and latest question. Put the resume before variable content to allow provider-managed caching across conversations and roles. Use persisted normalized evidence for chat initially; reusable native PDF file IDs are an alternative to evaluate, not a v0.1 implementation requirement. No Redis or application cache.

Cache hits never affect correctness or authorization. Verify the exact OpenAI model and pinned SDK support native PDF input, structured output and any chosen cache options before selecting them. Set `store=false` unless provider-side response state has an approved use. Capture only available token counts, cache reads/writes, latency and a cost estimate where model pricing is configured. Never log prompts or document content. Document current provider retention settings and limitations.

## Data model

- `workspaces`: one workspace per verified Auth subject UUID; no provider-owned Auth foreign key.
- `document_sources`: logical resume/JD source, owning workspace, and deletion state.
- `document_versions`: immutable filename metadata, generated object key, content hash, byte/page counts, processing status and versioned normalized output. A partial unique index keeps one live resume per workspace and one active version per source.
- `conversations`: independent histories within a workspace.
- `turns`: question, pending/complete/failed state, validated answer JSON, unique `(conversation_id, client_turn_id)`, model and available usage metadata.
- `turn_sources`: immutable associations from each accepted turn to exactly one resume version and zero or more selected ready JD versions.

Whole-source deletion uses a retryable tombstone to preserve historical source IDs and citation links. Removing a failed inactive resume replacement removes only that failed version and its storage object, preserving the logical source, earlier ready resume and historical turn references. Delete original files and normalized personal document content when the whole source is deleted. If an implementation later stores provider-side OpenAI files, delete those too and record cleanup failures. Document deletion and conversation deletion are separate: historical answers may contain personal information and are not automatically erased by removing a source.

## Reliability, privacy and evaluation

Bound upload bytes/pages, question length, job selection, total model context, output tokens, timeouts and retry counts. Map provider failures to safe error codes; JWKS availability failures are retryable HTTP 503 while invalid credentials remain HTTP 401. Per-key JWKS caching is disabled while the JWKS set uses a bounded TTL cache. SQLAlchemy hides bound parameters; unexpected exception logs retain request correlation, route and exception type only; access logs remove query values. Do not log tokens, prompts, extracted text, credentials, document content or signed URLs. Test auth isolation, S3 ownership, partial failures, immutable source snapshots, citation membership/page checks, and mock/live contract parity. Use synthetic fixtures and a human-labelled golden evaluation set. Keep OpenAI live tests opt-in and report only measured results.

## Decision register

| Decision | Status |
|---|---|
| OpenAI Responses API, native PDF ingestion, no vector RAG in v0.1 | Approved |
| Supabase Auth initially, standard JWT/JWKS verification | Approved |
| SQLAlchemy 2.0 async ORM, psycopg 3, Alembic | Approved |
| S3-compatible object storage through boto3; no Supabase Python SDK | Approved |
| Same-origin Next.js proxy to private FastAPI | Approved |
| Configurable 20-page PDF limit and short-lived presigned previews | Approved |
| Immutable per-turn source snapshots and evidence-ID citation resolution | Approved |
| Mock frontend, typed adapter, no new frontend state/fetch framework | Implemented; mock-only |
| Exact OpenAI model, credentials and account data-retention settings | Verify before live requests |
| Native PDF references for chat vs persisted normalized evidence | Use normalized evidence first; evaluate file references without blocking v0.1 |
| AWS RDS/S3/Cognito migration | Document the path; do not provision in v0.1 |
| SSE, hosted demo, vector search, OCR/fallbacks, workers and queues | Deferred |

## Portability notes

Use standard PostgreSQL types, constraints and Alembic migrations. Keep the Auth issuer/JWKS URL, runtime and migration database URLs, S3 endpoint/region/addressing style/bucket/credentials, and OpenAI settings in configuration. Provision the runtime login role before migrations; the migration role must be authorized to grant its schema/table privileges and create policies. Forward migrations add idempotent CRUD grants and backend-role RLS policies for all application tables, without replacing manually configured policies. These policies are role-wide; owner-scoped service queries enforce user isolation. A later AWS migration replaces Supabase Auth with Cognito, the Postgres endpoint with RDS, and the object-storage endpoint/credentials with S3; it does not require a second storage implementation or application-wide provider abstraction. The Cognito change must also validate Cognito access-token-specific claims such as `token_use` and `client_id`, not only issuer and JWKS.
