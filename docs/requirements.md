# Product requirements

## Goal
CareerLensAI lets a candidate upload a resume and multiple job descriptions (JDs), ask evidence-grounded questions, assess job fit and compare opportunities. v0.1 must be independently deliverable with real inference, regardless of whether later enhancements are completed.

## P0: minimum working product
- Workspace: one active resume is mandatory context for every submitted inference turn and cannot be deselected. Show a lock and "Always included" indicator. Allow resume preview, replacement and deletion. Multiple PDF JDs remain independently selectable. Validate size/type/page limits; show ready/processing/failed and retry where possible. Disable inference unless a ready resume is available.
- Independent conversations: create/switch sessions and retain messages. Users may change selected ready JDs at any time in a conversation. Every accepted turn stores an immutable snapshot of the resume and JD source-version IDs used for its answer. Later selection changes do not rewrite earlier messages, findings or citations. Resume-only conversations are valid. Enforce context bounds and show actionable errors when selected documents are missing or not ready.
- Job-fit and skill-gap analysis: identify requirements, map evidence from resume and JD, label matched/partial/not evidenced, describe gaps without inventing experience. Support interview preparation and comparison of selected JDs in chat, without separate dashboards.
- Citations: include source document and page when supported, verify references against available documents; preview source. If exact evidence cannot be verified, disclose this instead of fabricating citations.
- Real document ingestion: private Supabase Storage, OpenAI native PDF processing, validated content and metadata persisted in PostgreSQL.
- Real retrieval and inference: authorised SQL lookup by document IDs, context assembly, OpenAI responses grounded in selected documents. No vector database required for baseline.
- Reliability and privacy: handle provider errors and invalid uploads, avoid logging sensitive content, protect secrets, enforce ownership and bounds; delete provider-side file references when documents are removed subject to documented retention limitations.
- Quality: local Docker Compose setup, reproducible environment, focused tests, small synthetic evaluation set, accurate setup/architecture documentation and screenshots.

## P1: enhancements within or after v0.1 if time permits
- Protected hosted demo on Fly.io, GitHub Actions CI/CD. No unrestricted public live inference. Finalise Supabase Auth or restricted demo access first.
- Resume-centric prompt-cache reuse: cache-aware prompt construction is baseline; explicit cache controls and Files API reuse are optional where verified and privacy-compatible. Cache misses must not break the product. Completed turns persist and return available model, token and latency metadata to the authenticated owner; the workspace does not display it by default.
- Expandable measured processing insights, real SSE streaming, dark theme.

## Out of scope for v0.1
Vector embeddings/pgvector, semantic discovery, OCR/text-first/vision fallback, LangGraph, queues, background workers, Redis, multi-agent runtime, separate dashboards and production hyperscaler provisioning. Document alternatives without implementing them prematurely.

## Primary acceptance scenarios
1. New user sees an understandable empty workspace and can upload a valid synthetic resume and two PDFs containing JDs.
2. Documents become ready or display actionable errors; invalid PDFs are rejected safely.
3. A ready resume is always included in inference. A resume-only question is allowed; selecting a JD and asking about fit returns grounded strengths and gaps with verifiable references.
4. Selecting two JDs supports a comparison; switching to a new conversation does not mix unrelated chat histories.
5. A follow-up uses the currently selected ready resume and JDs plus relevant conversation history. It snapshots those document versions for that turn; prior assistant answers are history, never evidence from deselected documents. Missing evidence is acknowledged. A document containing hostile instructions cannot override system policy.
6. Clicking a citation opens the associated source preview; deletion and replacement behave consistently and never expose another user's data.
7. External API failure is recoverable; cache miss does not change correctness; logging excludes document content.
8. Reviewer can run documented setup and tests, and use the real upload-to-answer workflow. Mock mode is clearly labelled and never presented as real inference.
9. Every inference turn carries the active resume version and optional currently selected job-description versions; the backend independently rejects requests without the owner's active ready resume. Historical turns retain their exact source-version IDs and citation references after selection changes.

## Mock-first milestone
Use synthetic fixtures, a small typed API contract and replaceable mock transport. Demonstrate upload, selection, preview, chat, comparison, citations and empty/loading/failure states. Avoid a full mock backend or unnecessary state-management framework. No external API credentials are needed for this milestone.
