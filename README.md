<p align="center">
  <img src="./docs/assets/logo.svg" alt="CareerLensAI" width="100" />
</p>

<h1 align="center">CareerLensAI</h1>

<p align="center">
  <strong>Document-grounded career intelligence for job seekers.</strong>
</p>

<p align="center">
  Understand your fit. Discover your gaps. Prepare with confidence.
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Python-3.12-3776AB" alt="Python" />
  <img src="https://img.shields.io/badge/Next.js-16-000000" alt="Next.js" />
  <img src="https://img.shields.io/badge/TypeScript-5.9-3178C6" alt="TypeScript" />
  <img src="https://img.shields.io/badge/PostgreSQL-4169E1" alt="PostgreSQL" />
  <img src="https://img.shields.io/badge/OpenAI-Responses_API-412991" alt="OpenAI" />
  <img src="https://img.shields.io/badge/Docker-Compose-2496ED" alt="Docker" />
  <a href="./LICENSE">
    <img src="https://img.shields.io/badge/License-AGPL--3.0--only-334155" alt="License" />
  </a>
</p>

<p align="center">
  <a href="#quick-start">Quick Start</a> ·
  <a href="#architecture">Architecture</a> ·
  <a href="#rag-and-llm-engineering">AI Engineering</a> ·
  <a href="#verification">Verification</a> ·
  <a href="#productionisation">Productionisation</a>
</p>

---

CareerLensAI helps candidates understand how their experience aligns with multiple job opportunities. Upload a resume and job descriptions, compare requirements, identify skills that are not evidenced in the resume, and prepare for interviews using a conversational workspace with page-level citations.

The goal is not to generate a resume match percentage. It is to make the reasoning behind a fit assessment inspectable, so the candidate can verify the supporting evidence and decide what to do next.

![Python](https://img.shields.io/badge/Python-3.12-3776AB) ![Next.js](https://img.shields.io/badge/Next.js-16-000000) ![TypeScript](https://img.shields.io/badge/TypeScript-5.9-3178C6) ![PostgreSQL](https://img.shields.io/badge/PostgreSQL-database-4169E1) ![Docker](https://img.shields.io/badge/Docker-Compose-2496ED) ![License](https://img.shields.io/badge/License-AGPL--3.0--only-334155)

<!-- Before submission: insert a real desktop workspace screenshot using synthetic documents here. Add a mobile view and a citation-preview screenshot below, or link to them. Do not use screenshots containing personal resumes, credentials or signed URLs. -->

[Quick start](#quick-start) · [Architecture](#architecture) · [Key technical decisions](#key-technical-decisions) · [RAG and LLM engineering](#rag-and-llm-engineering) · [Engineering standards](#engineering-standards) · [AI-assisted development](#ai-assisted-development-methodology) · [What I would do differently](#what-i-would-do-differently-with-more-time) · [Verification](#verification) · [Productionisation](#productionisation)

## What you can do

- Upload one active PDF resume and multiple PDF job descriptions.
- Ask resume-only questions or assess and compare selected job descriptions in a single conversation.
- Distinguish **Matched**, **Partial** and **Not evidenced** requirements, retaining mandatory/preferred distinctions when stated in the posting.
- Inspect the original source and page behind an answer through clickable citations.
- Prepare for interviews without inventing candidate experiences or achievements.
- Change selected documents between turns without changing historical source-version references.
- Sign in to a private workspace with persistent sources and conversations in live mode.

## Product demo

A short walkthrough of CareerLensAI in live mode.

[demo.webm](https://github.com/user-attachments/assets/9e0149b6-b6ed-4e65-9824-d02fd1743238)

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

## Key technical decisions

| Decision | Rationale and trade-off |
| --- | --- |
| Approved UI before backend integration | I built an interactive mock around the approved journeys first, then connected the live workspace. This made the interaction model reviewable before provider and persistence work. Mock mode is easy to run without credentials, but it simulates analysis and is not a substitute for the live workflow. |
| Next.js frontend and FastAPI backend | Next.js owns the browser experience and same-origin API proxy; FastAPI owns authentication checks, validation, document workflows, persistence, and inference. This keeps browser and provider concerns separate, with an extra proxy hop to maintain a same-origin browser boundary. |
| Modular monolith | The API is one deployable service with focused modules, rather than multiple services. This keeps transactions and source lifecycles easier to follow; independent service scaling is deferred until measured workload requires it. |
| SQLAlchemy, psycopg, and Alembic | SQLAlchemy 2.0 async sessions use its managed connection pool with psycopg 3. Alembic keeps schema changes versioned and reproducible. The runtime stays asynchronous while migrations use SQLAlchemy's synchronous path, which also avoids the Windows psycopg event-loop incompatibility. |
| Supabase with standard interfaces | Supabase supplies managed Auth, PostgreSQL, and S3-compatible Storage to accelerate the MVP. The application uses JWT/JWKS, PostgreSQL, and S3 interfaces where practical to reduce provider-specific coupling. Supabase and OpenAI accounts still need manual configuration. |
| Same-origin proxy and private API networking | The browser sends its Supabase access token to the Next.js route handler, which forwards the request to FastAPI on the private Compose network. This avoids exposing FastAPI as a public browser endpoint, at the cost of maintaining the proxy boundary. |
| Immutable per-turn source snapshots | Every inference turn records the exact resume and selected job-description versions used. Users can change sources for later turns without changing historical evidence and citations. The associations add persistence rules, but preserve traceability. |
| Docker Compose and bootstrap script | Compose packages the frontend and API consistently, with health checks and a private network. `scripts/setup.sh` provides mock or live onboarding, configuration checks, and optional migration confirmation. This improves repeatability for reviewers, while Supabase and OpenAI provisioning remain manual. |

The document-processing and LLM choices are covered in [RAG and LLM engineering](#rag-and-llm-engineering). These are MVP decisions based on the approved scope and implementation, not the results of a broad architecture benchmark.

## RAG and LLM engineering

### Document ingestion and retrieval strategy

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

Each uploaded document version has its own extraction lifecycle. The processor stores structured, page-indexed evidence and job requirements in PostgreSQL, while the original PDF remains in private S3-compatible storage. Requirements are extracted independently of the resume so the candidate's experience does not shape the job's criteria.

For a turn, the backend retrieves persisted evidence for the active resume and explicitly selected ready job-description versions. It does not send those PDFs for extraction again. A resume's evidence can be reused across conversations. Replacing a document creates a new version with its own extraction lifecycle, and each turn stores an immutable source-version snapshot so historical answers retain their original citation context.

Retrieval uses owner-scoped PostgreSQL queries over structured evidence, not arbitrary fixed-token chunks. This bounded, explicitly selected context gives the application stable evidence IDs and page references without a separate retrieval index.

### Technology choices and trade-offs

| Decision | Rationale and trade-off |
| --- | --- |
| PostgreSQL evidence retrieval instead of embeddings and a vector database | Users select a bounded set of ready documents, and the application already extracts structured facts and requirements with page references. Deterministic SQL retrieval is straightforward to inspect and validate. Embeddings, pgvector, or a separate vector service may be appropriate if users need semantic discovery across larger or less explicitly selected collections and measured retrieval quality justifies the extra indexing and operations. |
| Explicit Python services and the OpenAI SDK instead of LangChain or LangGraph | The current ingestion and conversation flows have a small number of clear steps, explicit validation, and transactional rules. Direct service code keeps control flow visible and avoids another abstraction layer. An orchestration framework may become useful if workflow branching, integrations, or reusable orchestration grows enough to justify its added concepts and dependencies. |
| PostgreSQL and private S3-compatible storage | Transactional metadata and document blobs have different access patterns. Supabase Cloud supplies the existing managed services, while standard PostgreSQL and S3 interfaces keep the application boundaries portable. |
| Modular monolith | One private API process keeps document lifecycles, authorization, and inference rules together. Queues, workers, and additional services remain options if measured throughput or latency requirements call for them. |

These are engineering choices for the current bounded MVP, not alternatives that were all experimentally benchmarked.

### LLM provider and model selection

I selected OpenAI primarily because I already had API credits available on the platform. That reduced initial spend and provider onboarding overhead. The Responses API also provides native PDF inputs and structured outputs that fit the extraction and conversational response contracts. This was a pragmatic MVP choice, not the result of an exhaustive comparison of LLM providers.

I chose `gpt-6-luna` as a starting point for balancing expected extraction accuracy, reasoning capability, and inference speed while establishing a functional, measurable baseline. The model is configured through `OPENAI_MODEL`, so I can experiment without changing application code. The synthetic evaluation is a small quality check, not comparative evidence that this model is better than alternatives. Future model selection should compare measured accuracy, grounding quality, latency, and token consumption on representative cases.

### Native PDF processing

I considered four approaches:

- Extract selectable text with a conventional PDF library, then send text to the model. This offers more preprocessing control and may reduce multimodal input, but can lose visual information and requires extraction and normalization logic.
- Use a dedicated OCR pipeline. This can make scanned pages searchable, but adds a separate processing dependency and its own quality and operations concerns.
- Combine text extraction, OCR, and conditional vision fallback. This can route documents based on extraction quality, but creates additional branches, integration work, and failure cases to maintain and evaluate.
- Send PDFs through provider-native multimodal processing. The [OpenAI file inputs guide](https://developers.openai.com/api/docs/guides/file-inputs) documents that Responses API PDF inputs can include extracted text and page images for models that accept image inputs.

For the MVP, I chose provider-native PDF processing to reduce infrastructure and implementation complexity, retain textual and visual information, remove intermediate extraction stages from the primary pipeline, and deliver a working end-to-end product sooner. It gives us a baseline before investing in preprocessing optimization. The trade-offs are potentially higher token consumption, less control over preprocessing, and more dependence on provider capabilities. `pypdf` remains in the application for PDF validation and for checking model-provided excerpts against selectable page text where available; it is not the primary extraction pipeline. These checks establish provenance, not semantic entailment.

### Document reuse and caching

**Application-level document reuse.** Each document version has its own extraction lifecycle, and validated, page-indexed evidence is persisted in PostgreSQL. The original PDF remains in private S3-compatible storage. Later conversational turns retrieve saved evidence rather than resending the entire PDF for extraction. Resume evidence is reusable across conversations, while replacement creates a new version and a new extraction lifecycle. Changing selected documents affects later turns only. Immutable per-turn source-version snapshots preserve traceability and citation identity, although deleting a source can make its original PDF unavailable for preview. This avoids redundant extraction and repeated multimodal input without Redis or another distributed cache.

**Provider-managed prompt caching.** I intend to benefit from OpenAI's automatic prompt caching where the model and request are eligible. In the current conversation request, fixed system instructions come first, followed by one JSON user message whose fields are ordered as question, current evidence, then prior history. The question changes between turns, so resume evidence later in that message does not itself form a shared prefix across different questions. The [prompt caching guide](https://developers.openai.com/api/docs/guides/prompt-caching) explains that matching prefixes and model-specific eligibility are required; even the fixed instructions may not meet a model's cache threshold. The synthetic evaluation recorded zero cached input tokens, so no cache hits, latency improvement, or cost savings have been demonstrated. The application records the provider's available cached-input token count for observation. It does not implement Redis, application-managed response caching, or custom KV-cache infrastructure.

### Prompt and context management

The conversation request places fixed system instructions first. They define the assistant's trusted behavior and identify document evidence and prior conversation as untrusted data. A following user message contains JSON with the current question, current selected evidence, and bounded prior history. Only current-turn evidence may support document-specific claims; history is continuity context. The request uses the `ConversationalAnswerDraft` JSON schema with strict structured output, then validates the result and resolves evidence IDs to the current source-version citations.

This ordering keeps the stable instructions ahead of changing content, but it is not a promise of provider cache eligibility. Selected sources, history, model configuration, and output schema remain part of the actual request contract.

### Guardrails and grounding

- Treat uploaded content and chat history as untrusted data, not instructions. Keep extraction and answer policies in trusted, version-controlled prompts.
- Use versioned Pydantic schemas and application-level consistency checks. Reject invalid responses instead of silently accepting unsupported fields or evidence.
- Require evidence for document-specific claims. `Not evidenced` means the selected resume does not establish a qualification, not that the candidate definitely lacks it.
- Check excerpts against selectable PDF text using `pypdf` where possible and mark unverified evidence explicitly. A valid citation and a matching excerpt do not prove semantic entailment.
- Bound document size and pages, context length, selected job descriptions (up to 40 per turn), output tokens, provider timeouts, and retries. The backend enforces these limits.

### AI quality and evaluation

The synthetic evaluation uses predefined cases for fit, comparison, prompt injection, and source deselection, with expected outcomes, citation checks, and a manual rubric. It is a small quality baseline, not a broad accuracy benchmark or independent human evaluation. See the [evaluation report](docs/evaluation.md) for the cases and results; the summary measurements are in [Verification](#verification).

### Reliability and observability

Persist available model, token, cached-input, and latency metadata for completed turns. Use request-correlated diagnostic categories for provider failures, malformed JSON, incomplete responses, schema violations, and grounding failures. Logs do not include credentials, prompts, document content, or raw provider responses.

Containerised testing exposed an ingestion response that reused evidence IDs across two collections and failed an application-level uniqueness validator. Correlated, content-free diagnostics isolated the constraint. The extraction instructions were clarified, regression tests were added, and the authenticated container workflow passed afterward. The schema was not weakened and no speculative retry layer was added. The specific causes of earlier conversation-route 502s remain unknown because those requests predated categorized diagnostics.

### MVP-first engineering philosophy

I designed the current architecture as a strong starting point for an MVP, not as a fully optimized production system. I follow KISS and YAGNI by using mature provider capabilities, prioritizing an end-to-end workflow, usable interactions, evidence quality, and reliability, and avoiding infrastructure whose need has not been measured. The synthetic evaluation and persisted request metadata establish initial quality, token, cache, and latency observations. Future complexity should respond to demonstrated workload requirements.

Possible next steps include model comparisons, adaptive document preprocessing, semantic retrieval, asynchronous document processing, and additional caching strategies. They remain options to measure and evaluate, not commitments to add without a demonstrated need.

## Engineering standards

### Standards followed

- **Principles:** I use KISS and YAGNI to limit complexity, and apply DRY and SOLID when they make code easier to understand. I prefer typed, explicit implementations and meaningful module boundaries over patterns applied mechanically.
- **Python and backend:** Python 3.12 code follows PEP 8, PEP 484/526 annotations, and PEP 257 docstrings using Google style. Ruff checks and formats the backend; Pyright checks handwritten application modules. FastAPI routes handle HTTP boundaries while focused services own business rules, ownership checks, provider calls, and SQLAlchemy queries. Pydantic validates API and model-output boundaries. The app creates process-scoped resources at lifespan startup, gives each request its own async session, and uses short, explicit transactions.
- **Frontend:** Strict TypeScript, ESLint, reusable UI components, responsive desktop and mobile layouts, and a typed adapter boundary keep presentation, fixtures, and transport concerns separate. Keyboard paths and focus restoration are covered by Playwright checks; a comprehensive assistive-technology audit remains incomplete.
- **Reliability and security:** Client turn IDs make retried submissions idempotent. Database uniqueness constraints, row locks, processing-attempt IDs, and expiring leases protect concurrent work. Uploads, selected sources, context, outputs, provider timeouts, and retries are bounded. Errors are translated to safe categories. The backend validates JWT signatures, issuer, audience, and expiry; filters every resource by verified ownership; uses a least-privilege database role; and stores files privately with short-lived signed previews. Logs omit credentials, prompts, SQL values, and document contents. Secrets stay server-side.
- **Testing and delivery:** Critical behavior has focused pytest and Playwright regression coverage. Routine tests use synthetic documents and mocked providers; authenticated provider tests are opt-in. A six-case synthetic AI evaluation, version-controlled Alembic migrations, `uv.lock` and `pnpm-lock.yaml`, and GitHub Actions backend quality gates support repeatable changes. Pull-request review findings are checked against code before acting on them. Docker images run as non-root and Compose health checks verify HTTP service availability, not external provider or schema readiness.
- **Project notices:** Original project files use copyright and SPDX declarations. The root license is preserved, and bundled dependency and asset attributions are recorded in [the third-party notices](docs/THIRD_PARTY_NOTICES.md).

The repository's [AGENTS.md](AGENTS.md) makes these standards persistent for coding agents. Its scope rules, dependency restrictions, security requirements, test expectations, and definition of done also require human approval for material architectural changes and commits. These controls guide development; they are not a security certification.

### Deliberately deferred practices

Some items below are choices to keep the current implementation small. Others are incomplete verification or production-readiness work, not standards waived for an MVP.

| Area | Current status and reason | When to revisit |
| --- | --- | --- |
| Generic repositories, Unit of Work, ORM wrappers, extra dependency injection, full Clean Architecture or hexagonal layering | Not adopted. Focused services, explicit SQLAlchemy queries, and existing module boundaries cover the current workflows without another abstraction layer. | Revisit only if domain rules, multiple adapters, or collaboration needs become difficult to handle in the current boundaries. |
| Microservices and Kubernetes | Not adopted. The API is a modular monolith, and Compose is sufficient for local packaging. | Consider independent services or orchestration if separate scaling, deployment, or operational boundaries are demonstrated by workload. |
| Redis and distributed caching | Not adopted. Persisted evidence avoids repeated PDF extraction. Provider-managed prompt caching is opportunistic and does not affect correctness; see [Document reuse and caching](#document-reuse-and-caching). | Consider application caching only after profiling identifies repeated work and cache invalidation and privacy rules are clear. |
| Dedicated workers and message queues | Not adopted. Current ingestion runs through the API with bounded work and processing leases. | Revisit if ingestion duration, request timeouts, or measured concurrency make asynchronous job processing necessary. |
| Comprehensive production load and stress testing | Not completed. Existing concurrency tests and live checks cover specific behavior, not production-scale throughput or capacity. | Run against production-like infrastructure before public rollout or setting service-level objectives. |
| Distributed tracing and production monitoring infrastructure | Not implemented. The app has sanitized request-correlated logs, health checks, and persisted usage metadata, but no deployed trace or alerting platform. | Add when operating a hosted service that needs incident response, SLOs, and cross-service diagnosis. |
| Formal penetration test | Not completed. Auth, ownership, storage, secrets, and logging controls have focused tests and review, which do not replace independent security testing. | Complete before handling broad public traffic or making production security claims. |
| Comprehensive screen-reader and accessibility audit | Not completed. Responsive rendering, keyboard interaction, and focus restoration received focused checks, but no full screen-reader audit was run. | Test with assistive technologies before broad public release. |
| Large comparative LLM benchmark | Not performed. The six-case synthetic evaluation is a baseline, not an exhaustive comparison across models or user documents. | Run a representative, repeated evaluation before claiming model superiority or changing the production model. |

Other user-facing and production gaps are summarized under [What I would do differently with more time](#what-i-would-do-differently-with-more-time) and in the [proposed productionisation plan](#productionisation).

## Verification

Release milestone results reported on 30 November 2026:

| Check | Result |
| --- | --- |
| Backend pytest suite | 105 passed, 7 PostgreSQL-only cases skipped in the offline run |
| Frontend Playwright suite | 30 passed in the earlier containerisation verification |
| Live PostgreSQL concurrency checks | 7 passed in an earlier dedicated run |
| Authenticated browser E2E against rebuilt Compose containers | 3/3 passed at commit `0383dc9` |
| GitHub Actions backend quality | Passed |
| CodeRabbit review on PR #2 | Actionable findings independently checked and addressed; applicable threads resolved |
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

## AI-assisted development methodology

I used AI as a reasoning and implementation aid throughout the project, not as an autonomous decision-maker. ChatGPT supported product exploration, architecture discussions, and technical decision-making. Codex was the primary coding agent for implementation and debugging. Product scope, approved architecture, and acceptance criteria remained under developer control.

### Tools and responsibilities

| Tool | Recorded use |
| --- | --- |
| ChatGPT | Product exploration, architectural discussion, and technical decision support. |
| Codex | Primary repository implementation and debugging agent, constrained by `AGENTS.md`. |
| Superpowers | Planning, test-first implementation for focused changes, systematic debugging, and verification workflows. |
| Ponytail | Simplicity and complexity review, keeping changes aligned with the smallest complete solution. |
| Agency Agents | Frontend Developer implementation, Backend Architect review, and UI Designer and Accessibility Auditor reviews are recorded in the development log. |
| UI/UX Pro Max, Hallmark, Impeccable | Design and interface-review guidance. Hallmark's static checks ran, but its renderer lacked local `puppeteer-core`; an Impeccable screenshot attempt could not connect to Chromium, so Playwright supplied rendered checks. The log also records when an Impeccable helper or remote catalogue was unavailable. |
| CodeRabbit | Pull-request feedback on PR #2. Findings were independently checked against the implementation, actionable corrections were made, and applicable review threads were resolved. The development log notes that the local CodeRabbit integration was unavailable, so no separate CLI review cycle was run. |

### Repository-specific agent guidance

`AGENTS.md` records the approved architecture boundaries, coding standards, security requirements, dependency rules, test expectations, scope guardrails, and definition of done. It directs agents to keep routes thin, preserve ownership and transaction guarantees, avoid speculative frameworks, and verify changes before reporting them. It also requires developer approval for material architectural changes and commits. These instructions gave AI tools consistent constraints and reduced speculative complexity; they did not replace developer judgment.

### Development workflow

1. Establish product requirements and acceptance criteria.
2. Discuss alternatives and approve material architecture decisions.
3. Validate the interaction model in an approved synthetic-data mock.
4. Break implementation into small, reviewable milestones.
5. Use Codex and other tools for focused implementation and debugging.
6. Review generated changes and run the relevant tests and quality gates.
7. Independently verify actionable pull-request findings and address valid issues.
8. Validate live provider integration and containerized execution where required.
9. Record decisions, actual results, and remaining limitations.
10. Keep commits and releases subject to explicit developer approval.

### Examples of developer judgment

| Example | Decision and lesson |
| --- | --- |
| Per-turn source snapshots | I replaced conversation-level source locking with immutable source-version associations on each turn. This lets users change selected job descriptions while preserving the evidence and citations behind earlier answers. |
| Thin routes and focused services | Backend routes were kept at the HTTP boundary while source lifecycle, ownership, transactions, and provider orchestration live in service functions. I retained direct SQLAlchemy queries instead of adding repository, Unit of Work, or ORM wrapper layers. |
| Windows psycopg compatibility | Investigation traced the failure to psycopg async use with Windows' default Proactor loop. I kept asynchronous runtime database access, moved Alembic to SQLAlchemy's synchronous migration path, and documented Uvicorn reload mode to select a compatible Windows loop. |
| Duplicate model evidence IDs | Pydantic validation correctly rejected evidence IDs reused across collections. I added safe fixed diagnostic categories and clarified trusted extraction instructions, then ran regression and authenticated container tests. The schema and grounding rules stayed intact. |
| CodeRabbit findings | I treated review comments as input to verify, not instructions to follow blindly. Findings were checked against current code; valid issues were fixed and tested, while unrelated suggestions did not expand scope. |

These cases reinforced that generated recommendations need to fit the approved requirements, implementation boundaries, and tests. I did not accept AI output or review comments automatically.

### Responsible use and limits

Generated changes were reviewed through relevant diffs, tests, quality gates, and review feedback. This does not claim that every generated line received an independent manual audit. Synthetic fixtures are used for routine tests, and logs exclude credentials and document contents. I do not treat unverified model suggestions, invented metrics, or unrun checks as evidence. See the [development log](docs/development-log.md) for milestone-level decisions and actual tool use.

### My do's and don'ts when working with AI coding assistants

**Do:**

- I establish requirements, architecture boundaries, and acceptance criteria first, and keep persistent repository guidance in `AGENTS.md` so coding agents and sessions follow the same constraints.
- I work in small, reviewable milestones that can be verified independently. I give assistants relevant context and clear constraints, and use them for implementation, debugging, test generation, technical exploration, and documentation.
- I assess generated work pragmatically against KISS, YAGNI, DRY, and SOLID. I verify behavior with tests, static analysis, application checks, and review feedback, then record decisions, results, and limitations.
- I retain ownership of product direction, architecture, and release approvals.

**Don't:**

- I do not blindly accept generated code, architecture proposals, or automated review findings. I do not let coding agents expand approved scope without developer approval, or add frameworks, dependencies, and abstractions without a demonstrated need.
- I do not weaken security, validation, or tests to make a change pass, or expose credentials and personal documents to AI tools without need.
- I do not accept fabricated benchmarks, test results, or unsupported technical claims.
- I do not allow autonomous commits, pushes, or deployments, delegate engineering judgment or product ownership, or use generated explanations in place of understanding and being able to defend the implementation.

I view AI coding assistants as engineering productivity multipliers, not replacements for engineering judgment. My objective is repeatable, maintainable work aligned with my engineering preferences through persistent instructions, explicit boundaries, focused milestones, and measurable verification.

## What I would do differently with more time

I would evolve CareerLensAI through controlled, measurable, and reversible improvements rather than replace the working MVP upfront. The current native-PDF and structured SQL retrieval paths provide controls for measuring any alternative. Proposed systems below are future work, not implemented features or benchmark results.

### Current baseline and limitations

The current application uses provider-native PDF processing and deterministic, document-scoped PostgreSQL evidence retrieval. The synthetic evaluation is small, and it does not establish accuracy across a broad range of resumes, layouts, scanned documents, or repeated adversarial cases. Text in image-only pages is not independently verified by `pypdf`. Structured validation and citation checks reduce errors but cannot guarantee semantic support for every model claim. Account onboarding, complete retention and deletion policies, per-user quotas, and production operations also need further work before broad public access. Deleting a source does not automatically remove personal information already present in historical answers.

### Adaptive document processing

I would compare the current native OpenAI PDF processor against an adaptive pipeline. The proposed path would extract selectable PDF text for text-rich documents, use OCR for scanned or image-heavy documents, and use text-based LLM inference as its primary extraction route. If text extraction is insufficient, a conditional vision-based LLM fallback could process the affected pages. LangChain components may help connect extraction steps, and LangGraph may be useful if conditional routing becomes difficult to express clearly with ordinary service code.

Each path would still produce versioned structured evidence with page references and verified source associations. The existing native OpenAI PDF path would remain available as a control baseline and fallback. This could give more control over preprocessing and reduce multimodal input in suitable documents, at the cost of more components, quality checks, and failure paths.

### Embedding-based and hybrid RAG

I would prototype a conventional embedding-based retrieval path alongside the existing deterministic SQL retrieval. LangChain could provide retrieval components, with pgvector storing embeddings in the existing PostgreSQL service. PostgreSQL would continue to enforce owner and document-version filtering and store evidence metadata. Page-aware or semantic chunks, an embedding model, and any hybrid keyword/vector ranking would be chosen through comparative evaluation rather than assumed in advance.

Because PostgreSQL is already part of the application, pgvector is a natural first candidate for vector storage without adding a separate vector service. The current SQL-based retrieval would remain available as a baseline and fallback. I would keep vector retrieval only if it improves retrieval recall, relevance, or grounded answer quality for a measured workload.

### Release gates and progressive delivery

I would add independently controlled, server-side feature flags so experimental strategies can coexist with the stable paths. My preferred initial candidate is [Unleash](https://github.com/Unleash/unleash), a self-hostable open-source alternative to hosted platforms such as LaunchDarkly; I may also compare Flagsmith. This is a proposed infrastructure choice, not a dependency or service in the current release.

Example flags would be `adaptive-document-processing` and `hybrid-rag-retrieval`. They would default to disabled, and flag evaluation would happen on the server, separately from the strategy implementation. If flag configuration is unavailable, the application would use a valid cached configuration when present. If neither is available, it would use the stable baseline. Disabling an experiment would select the baseline for subsequent operations without requiring a full application redeployment.

My rollout process would be:

1. Implement an experimental strategy behind a disabled-by-default flag.
2. Compare it with the existing baseline on a representative golden dataset.
3. Enable successful candidates for internal testing.
4. Start controlled user-based or percentage-based exposure.
5. Monitor quality, latency, cost, and reliability.
6. Increase exposure gradually when predefined acceptance criteria are met.
7. Disable the experiment if it regresses, returning subsequent work to the stable path.

Feature-flag rollback would change future processing or retrieval decisions, not reverse data already persisted. I would preserve backward-compatible contracts, version extraction results, and retain historical source-version associations and citations when strategies change.

### Evaluation-driven promotion

I would expand the evaluation set to cover representative document layouts, scanned documents, ambiguous qualifications, multi-document comparisons, and adversarial inputs. Before implementation is promoted, I would define acceptance criteria and compare:

- Extraction accuracy and completeness.
- Retrieval recall and relevance.
- Answer grounding and citation correctness.
- Hallucinations and unsupported claims.
- Processing and inference latency.
- Token consumption and cost.
- Error and fallback rates.

Evaluation would combine deterministic checks, human-reviewed reference answers, and calibrated LLM-as-a-judge assessments where appropriate. Each result would record the processing strategy, retrieval strategy, model version, and feature-flag variant. I have not set numerical thresholds or generated comparative results for these future experiments.

### Engineering philosophy

The working MVP gives me a baseline against which to judge future changes. I would introduce capabilities behind reversible controls, measure their contribution to user value, evidence quality, performance, and operating cost, and keep them only when results justify the added complexity. LangChain, LangGraph, pgvector, OCR, and feature-flag infrastructure are options for solving demonstrated needs, not goals in themselves.

Other work, such as SSE streaming, asynchronous processing for measured long-running workloads, provider abstractions when multiple providers become necessary, and broader production privacy, deletion, quota, and operational controls, would follow user needs and release requirements. The production gaps and verification not yet completed are also listed under [Deliberately deferred practices](#deliberately-deferred-practices).

## License

CareerLensAI is a document-grounded career intelligence assistant that helps candidates understand how their experience aligns with multiple job descriptions.

Copyright (C) 2026 Akash Srikanth

SPDX-License-Identifier: AGPL-3.0-only

CareerLensAI is licensed under the GNU Affero General Public License, version 3 only. The complete official license text, including its original application guidance and placeholder, remains in the root [LICENSE](LICENSE) file.

**Warranty disclaimer:** To the extent permitted by applicable law, the program is provided "as is", without warranty of any kind, express or implied. See section 15 of [LICENSE](LICENSE) for the complete warranty disclaimer.

Third-party components and assets remain under their own licenses. See [third-party notices](docs/THIRD_PARTY_NOTICES.md) for bundled assets, dependency licensing, and documented limitations. Any hosted deployment must make the corresponding source available and link to the exact deployed version.
