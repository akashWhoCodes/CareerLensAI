# Product requirements

## Goal
CareerLensAI lets a candidate upload a resume and multiple job descriptions (JDs), ask evidence-grounded questions, assess job fit and compare opportunities. v0.1 must be independently deliverable with real inference, regardless of whether later enhancements are completed.

## P0: minimum working product
- Workspace: one active resume, multiple PDF JDs, list and select sources, preview original PDFs, delete documents and replace resume. Validate size/type/page limits; show ready/processing/failed and retry where possible.
- Independent conversations: create/switch sessions, retain messages and document versions, ask follow-up questions with explicitly selected sources. Enforce context bounds and show actionable errors when documents are missing or not ready.
- Job-fit and skill-gap analysis: identify requirements, map evidence from resume and JD, label matched/partial/not evidenced, describe gaps without inventing experience. Support interview preparation and comparison of selected JDs in chat, without separate dashboards.
- Citations: include source document and page when supported, verify references against available documents; preview source. If exact evidence cannot be verified, disclose this instead of fabricating citations.
- Real document ingestion: private Supabase Storage, OpenAI native PDF processing, validated content and metadata persisted in PostgreSQL.
- Real retrieval and inference: authorised SQL lookup by document IDs, context assembly, OpenAI responses grounded in selected documents. No vector database required for baseline.
- Reliability and privacy: handle provider errors and invalid uploads, avoid logging sensitive content, protect secrets, enforce ownership and bounds; delete provider-side file references when documents are removed subject to documented retention limitations.
- Quality: local Docker Compose setup, reproducible environment, focused tests, small synthetic evaluation set, accurate setup/architecture documentation and screenshots.

## P1: enhancements within or after v0.1 if time permits
- Protected hosted demo on Fly.io, GitHub Actions CI/CD. No unrestricted public live inference. Finalise Supabase Auth or restricted demo access first.
- Resume-centric prompt-cache reuse and usage logging: cache-aware prompt construction is baseline; explicit cache controls and Files API reuse are preferred where verified and privacy-compatible. Cache misses must not break the product.
- Expandable measured processing insights, real SSE streaming, dark theme.

## Out of scope for v0.1
Vector embeddings/pgvector, semantic discovery, OCR/text-first/vision fallback, LangGraph, queues, background workers, Redis, multi-agent runtime, separate dashboards and production hyperscaler provisioning. Document alternatives without implementing them prematurely.

## Primary acceptance scenarios
1. New user sees an understandable empty workspace and can upload a valid synthetic resume and two PDFs containing JDs.
2. Documents become ready or display actionable errors; invalid PDFs are rejected safely.
3. Selecting a JD and asking about fit returns grounded strengths and gaps with verifiable references.
4. Selecting two JDs supports a comparison; switching to a new conversation does not mix unrelated chat histories.
5. A follow-up uses the correct document versions; missing evidence is acknowledged. A document containing hostile instructions cannot override system policy.
6. Clicking a citation opens the associated source preview; deletion and replacement behave consistently and never expose another user's data.
7. External API failure is recoverable; cache miss does not change correctness; logging excludes document content.
8. Reviewer can run documented setup and tests, and use the real upload-to-answer workflow. Mock mode is clearly labelled and never presented as real inference.

## Mock-first milestone
Use synthetic fixtures, a small typed API contract and replaceable mock transport. Demonstrate upload, selection, preview, chat, comparison, citations and empty/loading/failure states. Avoid a full mock backend or unnecessary state-management framework. No external API credentials are needed for this milestone.
