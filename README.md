# CareerLensAI

**Document-grounded career intelligence for job seekers.**

CareerLensAI helps candidates understand how their experience aligns with multiple job opportunities. Upload a resume and job descriptions, compare requirements, identify skills that are not evidenced in the resume, and prepare for interviews using a conversational workspace with page-level citations.

The goal is not to generate a resume match percentage. It is to make the reasoning behind a fit assessment inspectable, so the candidate can verify the supporting evidence and decide what to do next.

![Python](https://img.shields.io/badge/Python-3.12-3776AB) ![Next.js](https://img.shields.io/badge/Next.js-16-000000) ![TypeScript](https://img.shields.io/badge/TypeScript-5.9-3178C6) ![PostgreSQL](https://img.shields.io/badge/PostgreSQL-database-4169E1) ![Docker](https://img.shields.io/badge/Docker-Compose-2496ED) ![License](https://img.shields.io/badge/License-AGPL--3.0--only-334155)

<!-- Before submission: insert a real desktop workspace screenshot using synthetic documents here. Add a mobile view and a citation-preview screenshot below, or link to them. Do not use screenshots containing personal resumes, credentials or signed URLs. -->

[Quick start](#quick-start) · [Architecture](#architecture) · [AI engineering](#ai-engineering) · [Verification](#verification) · [Productionisation](#productionisation)

## What you can do

- Upload one active PDF resume and multiple PDF job descriptions.
- Ask resume-only questions or assess and compare selected job descriptions in a single conversation.
- Distinguish **Matched**, **Partial** and **Not evidenced** requirements, retaining mandatory/preferred distinctions when stated in the posting.
- Inspect the original source and page behind an answer through clickable citations.
- Prepare for interviews without inventing candidate experiences or achievements.
- Change selected documents between turns without changing historical source-version references.
- Sign in to a private workspace with persistent sources and conversations in live mode.

## Product and design philosophy

CareerLensAI adopts a source-centric conversational interface designed to make career intelligence transparent, contextual and evidence-driven. The workspace allows users to control which documents inform each response and inspect the supporting evidence behind an assessment.

The design is centred around the specific needs of job seekers:

- **Resume-first context:** One active resume is always included as the foundation for candidate-specific questions.
- **Independent source selection:** Job descriptions can be selected or deselected between turns, enabling focused assessments and multi-role comparisons.
- **Explainable assessments:** Structured `Matched`, `Partial` and `Not evidenced` findings replace opaque numerical fit scores.
- **Inspectable evidence:** Page-level citations open the original PDF for verification when the source remains available.
- **Historical traceability:** Immutable per-turn source-version snapshots preserve the context behind previous answers.
- **Focused, responsive layout:** A two-pane desktop workspace and a dedicated source drawer on mobile separate document management from conversational analysis without unnecessary dashboards or navigation.

The design prioritises simplicity, accessibility, contextual control and explainability. The objective is to help candidates make informed career decisions through transparent, evidence-backed assessments while minimising cognitive overhead.

## Quick start

Clone the repository and run setup commands from its root. Requirements: Git and Bash; Bash is available on Linux/macOS, through Git Bash on Windows, or in WSL.

```bash
git clone https://github.com/akashWhoCodes/CareerLensAI.git
cd CareerLensAI
```

### Explore the UI without credentials (mock mode)

Requires Node.js 20.9 or newer and Corepack (or the pinned pnpm version).

```bash
bash scripts/setup.sh --mock
```

The script installs dependencies from the lockfile and starts the mock workspace at <http://localhost:3000>. Press Ctrl-C to stop it.

Mock mode is the default when no live-mode setting is provided. It uses synthetic sample documents and simulated answers; uploaded PDFs stay in the browser and are not actually analysed. No model, database or storage credentials are required.

### Run real document analysis (live mode)

Requires Docker Engine with the Compose plugin, Python 3.12 and uv, an existing Supabase project with Auth, PostgreSQL and private S3-compatible Storage, and an OpenAI API key for the configured model.

```bash
bash scripts/setup.sh --live
```

The script creates `compose.env` and `backend/.env` from their templates only when absent, then checks required settings without displaying their values. Configure any reported keys and rerun it. Before starting, it asks whether to apply database migrations with the separate migration credentials; answer `yes` to apply them or leave the schema unchanged and continue. Its container health checks confirm the frontend and API HTTP endpoints respond; they do not confirm database schema or Auth, Storage, and OpenAI readiness. Supabase roles, storage and Auth users must be provisioned separately. Keep storage versioning disabled for this release. See [the detailed setup guide](docs/development.md) for the manual provisioning steps.

The app is available at <http://localhost:3000>. Stop the services with `docker compose --env-file compose.env down`. Kiri is optional: use `bash scripts/setup.sh --live --context kiri` for <http://careerlens.kiri.local>; the script prints the matching shutdown command. Run `bash scripts/setup.sh --live --validate-only` to check configuration without Docker or migrations. Use `bash scripts/setup.sh --help` to see all options.

Live mode sends documents to the configured OpenAI API and stores documents and analysis in the configured backend services. Use synthetic documents for public demonstrations. Never commit credentials, real resumes or local environment files.

See the [detailed setup and verification guide](docs/development.md) for runtime-role provisioning, environment configuration, native development, migrations and the authenticated test workflow.

## Architecture

```mermaid
flowchart LR
    U[Browser workspace] -->|Sign in| AUTH[Supabase Auth]
    U -->|Bearer token / same origin| FE[Next.js frontend and API proxy]
    FE -->|Private application network| API[FastAPI modular monolith]
    API -->|Verify JWT via JWKS| AUTH
    API -->|SQLAlchemy + psycopg| DB[(PostgreSQL)]
    API -->|boto3 / S3 API| OBJ[(Private PDF storage)]
    API -->|Native PDF and structured inference| AI[OpenAI Responses API]
    U -.->|Short-lived signed preview URL| OBJ
```

The frontend and backend are separately packaged, non-root containers. Only the frontend publishes a host port in Compose. The backend owns provider credentials, business logic and authorization. Supabase provides the managed identity, relational database and object-storage services; application code uses standard JWT, PostgreSQL and S3 interfaces where practical.

| Layer | Technology |
| --- | --- |
| Web application | Next.js App Router, React, TypeScript, Tailwind CSS, shadcn/ui, Radix and Lucide |
| API and validation | FastAPI, Python 3.12, Pydantic |
| Persistence | PostgreSQL, SQLAlchemy 2.0 async ORM, psycopg 3, Alembic |
| Identity | Supabase Auth, JWT/JWKS verification using PyJWT |
| Document storage | Supabase Storage via S3-compatible boto3 client |
| AI and PDF | OpenAI Python SDK, Responses API, native PDF inputs, pypdf |
| Packaging and testing | pnpm, uv, Docker Compose, pytest, Playwright, Ruff, Pyright, ESLint, GitHub Actions |

See [architecture details](docs/architecture.md), the [design direction](DESIGN.md) and [product requirements](docs/requirements.md).

## AI engineering

### Document ingestion and evidence retrieval

```mermaid
flowchart TD
    A[Upload PDF] --> B[Validate size, type and page count]
    B --> C[Store private original and claim processing attempt]
    C --> D[Native PDF extraction with OpenAI]
    D --> E[Pydantic schema and cross-field validation]
    E --> F[Check excerpts against selectable page text]
    F --> G[Persist page-indexed evidence and requirements]
    G --> H[Select active resume and ready JDs]
    H --> I[Owner-scoped SQL retrieval and bounded context]
    I --> J[Structured conversational inference]
    J --> K[Validate grounding and resolve evidence IDs]
    K --> L[Persist turn and return answer with citations]
```

The document processor extracts factual evidence and JD requirements once for each document version. It stores page-indexed results in PostgreSQL and reuses them for subsequent turns rather than repeatedly submitting the entire PDF. Requirements are extracted independently of the resume to avoid biasing the job's criteria toward the candidate.

For chat, retrieval is deterministic and scoped to the active resume and selected ready JD versions. The system includes bounded prior conversation context for continuity, but only current-turn evidence is authoritative. The model returns structured answers with evidence IDs, which the backend validates and resolves to source/page citations.

The application is a retrieval-grounded assistant without embedding-based vector search. Page-level extraction and structured facts are the chosen evidence units instead of arbitrary fixed-token chunks.

### Decisions and trade-offs

| Decision | Rationale and trade-off |
| --- | --- |
| Native PDF inputs | Establish a working multimodal baseline with one provider call per processing attempt. OCR-first and adaptive vision fallback remain possible improvements if measured accuracy or cost warrants them. |
| OpenAI Responses API | Native PDF input and structured output cover both extraction and conversation. The configured model passed the small synthetic evaluation; no comparative model benchmark was conducted. |
| No embeddings or vector database | The user explicitly chooses a bounded set of documents. SQL-scoped evidence retrieval is simpler to inspect and avoids unnecessary embedding, indexing and relevance-ranking infrastructure. Semantic retrieval may become useful as document volume grows. |
| Native SDK rather than LangChain/LangGraph | The ingestion and chat workflows are predictable and fit explicit Python service functions. This reduces dependency and debugging overhead, at the cost of maintaining orchestration and having less provider portability. |
| PostgreSQL and S3-compatible storage | Separate transactional metadata from document blobs using familiar, portable interfaces. Managed Supabase services shorten setup without embedding a provider-specific database ORM in the application. |
| Modular monolith | Keep transactional lifecycle and inference rules within one API service. Avoid queues, workers and additional services until throughput or reliability requirements justify them. |
| Source-version snapshots | Changing the selected JD or replacing a resume affects later turns only. This preserves the context associated with historical answers, although a deleted original may no longer be previewable. |

### Grounding, guardrails and context management

- Treat uploaded content and chat history as untrusted data, not instructions. Keep extraction and answer policies in trusted, version-controlled prompts.
- Use a versioned Pydantic schema with additional application-level consistency checks. Reject invalid responses instead of silently accepting unsupported fields or evidence.
- Require evidence for document-specific claims. `Not evidenced` means the selected resume does not establish a qualification, not that the candidate definitely lacks it.
- Verify excerpts against selectable PDF text using pypdf. Mark unverified text explicitly; neither a valid citation nor a matching excerpt proves semantic entailment.
- Bound document size and pages, context length, selected JDs (up to 40 per turn), output tokens, provider timeouts and retries. The backend enforces these limits rather than relying on UI checks.
- Keep stable prompt/evidence context where possible for provider-managed caching. No application cache is required, and the documented evaluation recorded zero cached input tokens.

### Reliability and observability

Persist available model, token and latency metadata for completed turns. Use request-correlated diagnostic categories for provider failures, malformed JSON, incomplete responses, schema violations and grounding failures. Do not log credentials, prompts, document content or raw provider responses.

An actual ingestion failure during containerised testing illustrates this approach. A completed model response reused evidence IDs across two collections, violating an application-level uniqueness validator. Correlated, content-free diagnostics isolated the constraint. The trusted extraction prompt was revised to make global uniqueness explicit, regression tests were added, and the full authenticated container workflow passed again. The schema was not weakened and no speculative retry layer was added. The cause of earlier conversation-route 502s remains unknown because the original logs did not capture diagnostic categories.

## Security and engineering standards

- Verify JWT signature, issuer, audience and expiry; resolve workspace ownership from authenticated claims.
- Enforce owner-scoped database queries and private storage operations, with least-privilege runtime database grants and supplementary RLS policies. The backend role's RLS policy is not a substitute for owner filtering.
- Use short-lived presigned previews, bounded uploads, non-root production images and separate operator-run migrations. Keep database and provider credentials on the backend.
- Use short database transactions, row locks and processing leases. Do not hold transactions open during external model or storage calls. Turn idempotency and immutable source snapshots protect against retries and stale updates.
- Keep thin API routes, typed services and explicit transaction boundaries rather than introducing a generic repository or Unit of Work framework.
- Enforce Python type annotations, Ruff formatting and linting, Pyright, strict TypeScript and ESLint. Pin dependencies through lockfiles; run credential-free backend quality gates in CI and opt in to provider-backed tests.

The detailed engineering instructions are in [AGENTS.md](AGENTS.md). These safeguards reduce risk; they do not constitute a security certification or a formal penetration test.

## Verification

Release milestone results reported on 30 November 2026:

| Check | Result |
| --- | --- |
| Backend pytest suite | 105 passed, 7 PostgreSQL-only cases skipped in the offline run |
| Frontend Playwright suite | 30 passed in the earlier containerisation verification |
| Live PostgreSQL concurrency checks | 7 passed in an earlier dedicated run |
| Authenticated browser E2E against rebuilt Compose containers | 3/3 passed at commit `0383dc9` |
| GitHub Actions backend quality | Passed |
| CodeRabbit inline review threads on PR #2 | All five resolved |
| Synthetic AI evaluation | 6/6 deterministic checks and 6/6 rubric assessments in one documented run |

The [evaluation report](docs/evaluation.md) records predefined expected outcomes, full synthetic outputs, citation checks and a semantic rubric. The six cases cover strong fit, partial alignment, a missing mandatory requirement, multi-role comparison, a PDF prompt-injection attempt and interview preparation after source deselection.

The documented run on 29 November 2026 used 14,695 input tokens and 2,952 output tokens across six answer requests. Model-provider latency ranged from 3.241 to 5.179 seconds. These measurements describe a small synthetic run, not a production latency SLA, broad accuracy benchmark or independent human evaluation.

Run the routine checks:

```bash
corepack pnpm lint
corepack pnpm typecheck
corepack pnpm test
corepack pnpm build

cd backend
uv sync --locked
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked pyright
uv run --locked python -m pytest
uv lock --check
```

For the authenticated live browser suite, use a dedicated empty test account and the documented PowerShell runner against the Compose frontend. For live AI evaluation, configure the model and API key and run `uv run --locked python -m scripts.evaluate_ai --output evaluation-results.local.json` from `backend/`. See [development and verification](docs/development.md) for details.

## Productionisation

The local release is containerised; the following AWS design is a proposed production target, not deployed infrastructure.

```mermaid
flowchart LR
    U[Users] --> W[CloudFront / AWS WAF]
    W --> ALB[Public HTTPS ALB]
    ALB --> FE[ECS Fargate frontend]
    FE -->|Private service networking| API[ECS Fargate API]
    U --> AUTH[Amazon Cognito]
    API --> AUTH
    API --> DB[(RDS PostgreSQL)]
    API --> S3[(Private S3 bucket)]
    API --> AI[OpenAI API]
    SM[Secrets Manager] --> API
    FE --> OBS[CloudWatch / telemetry]
    API --> OBS
```

| Area | Proposed production work |
| --- | --- |
| Deployment | Build and scan images in CI, push to ECR, deploy independent frontend and API services on ECS Fargate behind HTTPS and private service networking. Run Alembic as an authorized deployment task. |
| Data and identity | Move PostgreSQL to RDS with backups and recovery procedures; use private S3 with least-privilege task roles. Adapt identity flows and access-token validation for Cognito, including its token-use and client-ID claims. |
| Scale and resilience | Autoscale based on measured load, add per-user inference quotas and rate limits, tune connection pools, and consider SQS-backed processing workers when long-running ingestion warrants asynchronous execution. |
| Security and privacy | Enforce HTTPS, restricted network access, IAM, encryption, secret rotation, retention policies and deletion workflows. Support version-aware deletion before enabling S3 versioning. Review model-provider data retention and regional requirements. |
| Observability and cost | Centralize sanitized logs, metrics and traces; alert on provider errors and processing latency; track per-user token usage, rate limits and cost. Define SLOs after load and reliability testing. |

## AI-assisted development

The development process was AI-assisted, not an unattended one-shot generation. The project started with product requirements and an approved UI direction, then moved through a mock workspace, real backend integration, live verification and container packaging.

Codex was used for implementation and debugging, with repository-specific instructions in `AGENTS.md`. Superpowers supported planning, test-first development and systematic debugging; Ponytail helped keep complexity bounded. UI/UX Pro Max, Hallmark, Impeccable and selected Agency Agents roles supported design and accessibility review. CodeRabbit provided additional pull-request review. Findings were evaluated against the actual code, corrected when valid and verified through tests before merge.

The developer retained responsibility for scope, stack selection, architecture approvals and acceptance criteria. The reproducible workflow is to inspect first, approve material changes, implement small slices, run relevant checks, review the diff and record actual limitations. Secrets and personal documents are excluded from fixtures and review artifacts. See the [development log](docs/development-log.md) for milestone-level decisions and checks.

<!-- Developer review before submission: replace or expand this section with your own account of specific decisions, what you rejected, and how you verified AI-generated code. Do not imply human review or skill usage beyond what actually happened. -->

## Limitations and next steps

- Evaluate more diverse resumes, longer postings, scanned PDFs and adversarial documents across repeated runs; compare model accuracy, latency and cost before selecting alternatives.
- Introduce OCR and adaptive text/vision processing if document-quality measurements justify them. Image-only evidence is not independently text-verified today.
- Strengthen model-output reliability and semantic evaluation. Strict validation detects invalid responses but cannot guarantee that every future response is valid or semantically supported.
- Add account onboarding/recovery, complete production privacy and deletion policies, per-user quotas, and operational monitoring before broad public access. Document deletion does not automatically erase personal information in historical answers.
- Evaluate SSE streaming, asynchronous processing, semantic or hybrid retrieval, and provider abstractions when user feedback or workload requirements justify their complexity.
- Run load testing, accessibility testing with assistive technology, security review and disaster-recovery exercises before production adoption.

## License

CareerLensAI is a document-grounded career intelligence assistant. Copyright (C) 2026 Akash Srikanth. It is licensed under **AGPL-3.0-only**. The official GNU AGPL v3.0 text, including its original application guidance and placeholder, is preserved in [LICENSE](LICENSE). See [COPYRIGHT.md](COPYRIGHT.md) for the project notice and warranty disclaimer and [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) for bundled third-party assets and dependency licensing. Any hosted deployment must make the corresponding source available and link to the exact deployed version.
