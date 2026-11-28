# Development log

Record actual AI-assisted development and architectural trade-offs as they occur. This is a lightweight audit trail, not a transcript or a substitute for the developer's own README rationale. Do not fabricate interactions, test results, timings or metrics.

## Entry template
- Date / milestone:
- Task and tools or skills actually used:
- Alternatives considered:
- Developer decision and reason:
- Changes / commit reference:
- Checks actually run and results:
- Limitations / follow-up:

## Initial decisions to validate during implementation
- UI-first, NotebookLM-inspired two-pane workspace, without Studio/Notes.
- Native PDF baseline and document-scoped SQL retrieval; defer semantic/vector search and adaptive extraction until the working baseline is complete.
- Supabase private object storage and PostgreSQL; OpenAI inference; cache-aware reuse of stable resume context, subject to model and privacy validation.
- Codex primary coding agent, selected design/engineering skills where installed, optional Hermes review.

These are discussion outcomes, not evidence of implementation or completed tests. The developer should record their own reasoning and real results as work progresses.

## Mock frontend implementation
- Date / milestone: 2026-11-28 / v0.0.2.
- Task and tools or skills actually used: Implemented the approved interactive mock workspace. Used the Superpowers planning/verification workflow, Agency Agents Frontend Developer implementation, UI/UX Pro Max and Hallmark guidance, and Ponytail complexity review. Impeccable's helper was not cached and its context launcher would download it, so it was not run; installed guidance was applied manually. The mock runtime makes no external-service calls.
- Alternatives considered: MSW and a separate mock backend were not needed for the typed fixture adapter; no global state or data-fetching library was added.
- Developer decision and reason: The developer approved the two-pane light theme and the minimal frontend stack before implementation. Dark mode and backend integration remain deferred.
- Changes / commit reference: Implemented local PDF upload/preview, source lifecycle and version pins, independent conversation history, simulated fit/gap/comparison answers and citations. Updated `DESIGN.md`, `README.md`, the roadmap and this log. No commit created.
- Checks actually run and results: `corepack pnpm lint`, `corepack pnpm typecheck`, `corepack pnpm test` (12 passed against the production build), `corepack pnpm build`, `git diff --check`, and Hallmark static floor (`0 FAIL`, `0 REFLEX`, `0 WARN`). Hallmark's render tier could not run because local `puppeteer-core` is absent; Playwright captured representative desktop/mobile screenshots under `artifacts/screenshots/`.
- Limitations / follow-up: The mock keeps state in memory and does not parse or analyze user uploads. The embedded native PDF viewer is implemented; Playwright's headless Chromium screenshot showed its viewer surface without PDF page pixels, and the computer-use browser host was unavailable for a headed visual check. PDF response bytes, page URL selection/navigation and the accessible fixture text alternative were verified. Complete the focused accessibility review before backend integration.

## Focused UI/accessibility review
- Date / milestone: 2026-11-28 / v0.0.3.
- Task and tools or skills actually used: Reviewed the approved desktop and mobile workspace using Impeccable 4.11.1 and Playwright. The official launcher was already present; its context and detector commands ran. `impeccable shot` could not establish its Chromium connection, so Playwright CLI captured the 1440x900 and 390x844 views. A temporary Playwright walkthrough checked keyboard access to the sample flow, citation preview, Escape dismissal and focus restoration, plus the mobile sources drawer.
- Alternatives considered: Kept the approved implementation because this pass found no material usability or accessibility issue requiring code changes.
- Review conclusion: The existing design authority and interaction model remain suitable for the mock milestone; no new design decision was needed.
- Changes / commit reference: Updated the roadmap and this log. No UI code change or commit.
- Checks actually run and results: Impeccable detector returned `[]`. Desktop and mobile screenshots rendered; keyboard walkthrough completed with citation and drawer focus restored and no page errors. `impeccable shot` failed with a Chromium connection error; Playwright CLI worked as the fallback.
- Limitations / follow-up: The CUA browser host was unavailable, and no headed-browser or screen-reader check was possible. The dev server logged one hydration warning for an inline `caret-color: transparent` style during the Playwright walkthrough. That style is absent from the app source and fetched server HTML, so browser/tooling injection is suspected but not confirmed. The mock remains synthetic and is not connected to a backend.

## Targeted frontend refinement
- Date / milestone: 2026-11-28 / v0.0.3.
- Task and tools or skills actually used: Refined persistent source management and mobile interaction using Ponytail, Superpowers planning/test-first/verification guidance, Impeccable's installed polish playbook, and Agency Agents UI Designer and Accessibility Auditor reviews. Captured and inspected rendered Playwright screenshots at desktop and mobile sizes. No dependencies were added.
- Alternatives considered: Kept the existing source state, dialog primitive and typed fixture adapter. Used an inline GitHub SVG rather than adding a brand-icon package. Kept source changes staged for a new conversation rather than mutating historical pins.
- Developer decision and reason: The developer made the active ready resume mandatory context for inference. Job descriptions remain optional and independently selectable; resume-only conversations remain useful.
- Changes / commit reference: Added persistent desktop/mobile source management, locked resume indicators, explicit pinned-scope staging, compact mobile summaries and follow-up disclosure, GitHub/AGPL information, and a typed turn contract carrying a resume version plus optional job-description versions. The mock adapter now validates a ready active resume for new turns and holds existing conversation scope fixed. Updated `DESIGN.md`, `README.md`, `docs/requirements.md`, `docs/architecture.md` and `docs/roadmap.md`. No commit created.
- Checks actually run and results: `corepack pnpm lint`, `corepack pnpm typecheck`, `corepack pnpm build`, and `corepack pnpm test` (22 passed against the production build). A targeted rerun of five previously failing paths also passed. `git diff --check` passed, and the Impeccable local detector returned `[]`. Review captures are in `artifacts/screenshots/`.
- Limitations / follow-up: The mock still performs no real parsing, inference, persistence or backend authorization. The future backend must independently enforce resume ownership/readiness and immutable conversation pins. Screenshots and Playwright were used for visual review; no screen-reader session was run. The local Impeccable polish guidance was applied, but its remote skill-command catalogue was unavailable in the restricted-network environment.

## Dynamic conversation context refinement
- Date / milestone: 2026-11-28 / v0.0.3 follow-up.
- Task and tools or skills actually used: Updated the mock frontend with Ponytail, Superpowers planning/test-driven development/systematic debugging and Impeccable 4.11.1 refinement guidance. Read the repository's Next.js Server/Client Components guide before changing the client UI. Used Playwright for behavior checks and screenshot capture, inspected the desktop source rail and mobile drawer/composer captures, and ran Impeccable's detector directly because its hook is not wired in this harness.
- Alternatives considered: Reused the existing `selectedJobs` state and Sources panel/drawer rather than adding per-conversation source-selection state or a second management interface. Added no dependencies.
- Developer decision and reason: The developer superseded conversation-level source pins with editable job selection and immutable source-version snapshots per submitted turn; the active ready resume remains mandatory.
- Changes / commit reference: Removed `SourceManager`, conversation-level source locks and staged-new-chat flow. Header and composer source controls now open/focus the Sources rail or drawer. The mock validates the active resume and selected ready jobs on every turn; each turn records `sourceVersionIds`, and its answer/citations keep those versions after later changes. Updated `AGENTS.md`, `DESIGN.md`, requirements, architecture and roadmap. No commit created.
- Checks actually run and results: `corepack pnpm lint` passed; `corepack pnpm typecheck` passed; `corepack pnpm build` passed; `corepack pnpm test` passed (21 Playwright tests); the screenshot journey passed against the production server; Impeccable detector returned `[]`; and `git diff --check` passed. Rendered captures were inspected at 1440x1000 and 390x844.
- Limitations / follow-up: Mock answers use only the current turn's selected documents and do not call a model; conversation turns remain in memory only. Backend integration is not started. It must validate the active ready resume on every request, persist source associations per turn, include relevant history, and keep deselected historical answers out of current document evidence.

## Backend source ingestion implementation
- Date / milestone: 2026-11-28 / v0.0.4 in progress.
- Task and tools or skills actually used: Implemented the approved FastAPI source API using Superpowers test-first and verification guidance, Ponytail simplicity review, the AWS SDK for Python usage guidance, and a read-only Backend Architect review. Installed backend dependencies with uv. No Next.js files were changed.
- Alternatives considered: Used SQLAlchemy 2.0 async sessions and its managed pool with psycopg 3 and Alembic, as approved by the developer. No direct psycopg query layer, `psycopg_pool`, repository abstraction, ORM wrapper, or additional DI framework was introduced. Provider clients are replaceable in focused API tests without adding a second runtime integration layer.
- Developer decision and reason: The developer refined the backend database direction to typed SQLAlchemy ORM models, explicit queries/transactions, Alembic migrations and parameterized SQL only where appropriate. No existing backend database implementation was present, so there was no existing database code to migrate.
- Changes / commit reference: Added backend settings, database engine/session factory, typed workspace/source/version models, a portable initial Alembic migration, bounded PDF validation, standard JWT/JWKS validation, boto3 S3 operations, native PDF Responses API processing, owner-scoped upload/list/status/preview/retry/delete endpoints, and local backend instructions. Source versions retain immutable metadata; failed resume replacement leaves the last ready version active. Storage calls remain outside database transactions; tombstone deletion can retry all source-version cleanup. Added row-locking and partial unique indexes for concurrent resume/version updates, plus leased processing claims that prevent stale or concurrent extraction attempts from changing the active resume. No commit created.
- Checks actually run and results: `uv --cache-dir .uv-cache run --locked python -m pytest -q` passed (22 tests; one Starlette deprecation warning from its TestClient integration with httpx). `uv --cache-dir .uv-cache run --locked ruff check app tests migrations` passed. Alembic upgraded a temporary SQLite database and `alembic check` reported no schema differences; offline PostgreSQL migration SQL rendered successfully. A SQLAlchemy engine check reported the psycopg async dialect with `AsyncAdaptedQueuePool`. `uv lock --offline` updated the lock after pinning the verified Responses parsing API minimum. The earlier frontend baseline passed 23 Playwright tests before backend changes; no frontend files changed in this slice.
- Limitations / follow-up: Docker Desktop's engine was unavailable and no live Supabase, PostgreSQL or OpenAI credentials were configured, so the API was not exercised against live providers or PostgreSQL. The API is not yet behind the same-origin Next.js proxy and the UI remains mock-only. Conversation/turn tables, immutable persisted `turn_sources`, inference, and authenticated browser integration remain subsequent work; the v0.1 upload-to-answer acceptance gate is not met.
