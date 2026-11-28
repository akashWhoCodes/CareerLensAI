# Implementation roadmap

Use small vertical slices. Protect the working baseline and stop adding scope if submission time is tight. Version labels are proposed milestones, not releases already completed.

| Milestone | Scope | Exit criteria |
|---|---|---|
| v0.0.1 | Design and API contract proposal | Developer approves DESIGN.md, journeys, states and minimal plan |
| v0.0.2 | Interactive mock UI | NotebookLM-inspired two-pane experience with synthetic data; upload, selection, chat, comparison, citations and error states work |
| v0.0.3 | Focused UI audit | Desktop/mobile and keyboard paths verified; fix material usability problems, not cosmetic perfection |
| v0.0.4 | Real document ingestion | Supabase storage/database, native PDF processing and one real upload-to-ready flow |
| v0.0.5 | Real conversation | SQL retrieval, grounded responses and citations, independent chats, cache-aware prompts and observable usage |
| v0.1 | Minimum submission-ready version | Real end-to-end demo, tests/evals, Docker Compose, README and screenshots; safe access if deployed |
| v0.2 | Selective vector RAG | Semantic discovery with embeddings/pgvector if time permits; retain holistic document lookup |
| v0.3 | Adaptive PDF pipeline | Direct text extraction, text inference, vision fallback and optional OCR; benchmark against native PDF |
| v0.4 | Additional evaluations/orchestration | Comparative results; LangGraph only if justified |

## Current next action
Design proposal only. Inspect repository and available skills, propose a coherent visual system and frontend interaction plan, then obtain approval before implementation. No backend integration or dependency installation during this step.

## Delivery priority
1. Functional native PDF document-to-answer workflow and polished core UI.
2. Security, reliability, tests, reproducible local run and accurate documentation.
3. Protected hosted demo and CI/CD if feasible, measured caching optimisations.
4. Vector RAG and adaptive processing only after baseline is complete.

Do not wait for a later version to document or test the current one. Record known limitations and actual checks. Final submission may be v0.1 alone; no need to implement every later milestone or relabel an incomplete project as v1.0.
