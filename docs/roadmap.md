# Implementation roadmap

Use small vertical slices. Protect the working baseline and stop adding scope if submission time is tight. Version labels are proposed milestones, not releases already completed.

| Milestone | Scope | Exit criteria |
|---|---|---|
| v0.0.1 | Design and API contract proposal | Developer approves DESIGN.md, journeys, states and minimal plan |
| v0.0.2 | Interactive mock UI | NotebookLM-inspired two-pane experience with synthetic data; upload, selection, chat, comparison, citations and error states work |
| v0.0.3 | Focused UI/accessibility review and dynamic conversation context | Desktop/mobile and keyboard paths verified; the Sources rail/drawer is the single source-management interface; job selection may change between turns; each turn retains its immutable source-version snapshot; source-code and license links visible |
| v0.0.4 | Real document ingestion | Supabase storage/database, native PDF processing and one real upload-to-ready flow |
| v0.0.5 | Real conversation | SQL retrieval, grounded responses and citations, independent chats, cache-aware prompts and observable usage |
| v0.1 | Minimum submission-ready version | Real end-to-end demo, tests/evals, Docker Compose, README and screenshots; safe access if deployed |
| v0.2 | Selective vector RAG | Semantic discovery with embeddings/pgvector if time permits; retain holistic document lookup |
| v0.3 | Adaptive PDF pipeline | Direct text extraction, text inference, vision fallback and optional OCR; benchmark against native PDF |
| v0.4 | Additional evaluations/orchestration | Comparative results; LangGraph only if justified |

## Current status
The developer approved the design, mock implementation and backend direction. The v0.0.2 interactive mock frontend is implemented and verified. The v0.0.3 frontend refinement centralizes source management in the Sources rail/drawer and lets job selection change between turns while each submitted turn retains its source-version snapshot. A ready resume remains mandatory; resume-only chat is supported; mobile summary/composer behavior is compact; and repository/license links are visible. The v0.0.4 backend now has a private authenticated source API, versioned SQLAlchemy schema and Alembic migration, S3-compatible storage client, bounded native-PDF ingestion, and retryable source lifecycle with leased processing attempts. The frontend still runs mock mode and does not call this API.

## Current next action
Complete the v0.0.4 integration gate: configure local PostgreSQL/Auth/S3-compatible Storage and OpenAI credentials, verify the API against PostgreSQL and live providers using synthetic PDFs, then add the same-origin Next.js proxy and live workspace adapter while retaining mock mode as default. Conversation persistence and immutable `turn_sources` rows remain in v0.0.5. The v0.1 exit gate still requires a verified authenticated upload-to-answer workflow.

## Delivery priority
1. Functional native PDF document-to-answer workflow and polished core UI.
2. Security, reliability, tests, reproducible local run and accurate documentation.
3. Protected hosted demo and CI/CD if feasible, measured caching optimisations.
4. Vector RAG and adaptive processing only after baseline is complete.

Do not wait for a later version to document or test the current one. Record known limitations and actual checks. Final submission may be v0.1 alone; no need to implement every later milestone or relabel an incomplete project as v1.0.
