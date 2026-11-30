# Implementation roadmap

Use small vertical slices. Protect the working baseline and stop adding scope if submission time is tight. Version labels are proposed milestones, not releases already completed.

| Milestone | Scope | Exit criteria |
|---|---|---|
| v0.0.1 | Design and API contract proposal | Developer approves DESIGN.md, journeys, states and minimal plan |
| v0.0.2 | Interactive mock UI | NotebookLM-inspired two-pane experience with synthetic data; upload, selection, chat, comparison, citations and error states work |
| v0.0.3 | Focused UI/accessibility review and dynamic conversation context | Desktop/mobile and keyboard paths verified; the Sources rail/drawer is the single source-management interface; job selection may change between turns; each turn retains its immutable source-version snapshot; source-code and license links visible |
| v0.0.4 | Real document ingestion | Supabase storage/database, native PDF processing and one authenticated upload-to-ready flow |
| v0.0.5 | Real conversation | SQL retrieval, grounded responses and citations, independent chats, cache-aware prompts and observable usage |
| v0.1 | Minimum submission-ready version | Real end-to-end demo, tests/evals, Docker Compose, README and screenshots; safe access if deployed |
| v0.2 | Selective vector RAG | Semantic discovery with embeddings/pgvector if time permits; retain holistic document lookup |
| v0.3 | Adaptive PDF pipeline | Direct text extraction, text inference, vision fallback and optional OCR; benchmark against native PDF |
| v0.4 | Additional evaluations/orchestration | Comparative results; LangGraph only if justified |

## Current status
The developer approved the design, mock implementation and backend direction. The v0.0.2 interactive mock frontend is implemented and verified. The v0.0.3 frontend refinement centralizes source management in the Sources rail/drawer and keeps each turn's source-version snapshot immutable. A ready resume remains mandatory; resume-only chat is supported; and mobile and keyboard paths are covered. The authenticated backend and same-origin frontend implement private source storage, SQLAlchemy/Alembic persistence, native PDF processing and grounded conversations. Pre-release remediation covered all nine reviewed findings. The full authenticated workflow passed 3 Playwright tests against the empty Supabase test account, including upload, processing, private citation preview, three grounded turns, source selection/replacement and cleanup. The live migration advanced to `0005_runtime_access_all_tables`; `alembic check` reported no drift, and live catalog checks confirmed runtime grants, RLS enablement and policies on all six application tables. Backend Ruff, formatting, Pyright, 56 tests, lock verification and migration checks passed; frontend ESLint, TypeScript, production build and 27 mock Playwright tests passed. Measured live inference latency was 4.223–7.418 seconds per turn with 6,917 input and 2,372 output tokens across the three turns. Mock mode remains the default.

## Current next action
The [synthetic AI evaluation](evaluation.md) ran all six GPT-6 Luna cases with the existing services. The results include the full outputs, citation checks, manual grounding scores and per-turn usage. The v0.1 Docker Compose release gate is implemented and verified with Kiri's optional local domain routing; the final authenticated container E2E run passed all three tests. The next milestone is the comprehensive README redesign.

## Delivery priority
1. Functional native PDF document-to-answer workflow and polished core UI.
2. Security, reliability, tests, reproducible local run and accurate documentation.
3. Protected hosted demo and CI/CD if feasible, measured caching optimisations.
4. Vector RAG and adaptive processing only after baseline is complete.

Do not wait for a later version to document or test the current one. Record known limitations and actual checks. Final submission may be v0.1 alone; no need to implement every later milestone or relabel an incomplete project as v1.0.
