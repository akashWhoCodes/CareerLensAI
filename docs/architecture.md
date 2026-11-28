# Architecture: v0.1

Status: The interactive mock frontend is implemented and verified. This document's backend, storage, inference, deployment and benchmark decisions remain proposals and are not implemented.

## Technology and boundaries
Next.js/TypeScript, Tailwind/shadcn/ui frontend; Python/FastAPI modular monolith backend. Supabase PostgreSQL and private Supabase Storage. OpenAI official SDK, Responses API and native PDF inputs. Docker Compose local; GitHub Actions and Fly.io preferred for protected hosted demo. AGPL-3.0 repository. Supabase Auth preferred, final access design pending. AWS ECS Fargate productionisation proposal is documentation only.

```mermaid
flowchart TD
  U[Browser] --> FE[Next.js]
  FE --> BE[FastAPI modular monolith]
  BE --> DB[(Supabase PostgreSQL)]
  BE --> OS[Supabase private object storage]
  BE --> AI[OpenAI Responses API]
  BE --> F[OpenAI Files API where enabled]
  AI --- C[Provider-managed prompt cache]
  CI[GitHub Actions] -.-> FE
  CI -.-> BE
```

Backend modules are logical responsibilities, not separate microservices: documents/ingestion, context retrieval, conversation and analysis, provider integration, auth/config and metrics. Create modules when needed. Keep two app containers and three runtime providers when hosted.

## UI-first development
Frontend components use typed request/response contracts through a small API client. Upload requests carry the browser `File` and an explicit resume-replacement flag. Every conversation-turn request names the active resume source-version ID and zero or more currently selected job-description source-version IDs; resume-only requests are valid. Each accepted turn stores the exact IDs as an immutable source snapshot. During mock mode the same contracts return synthetic fixtures, with simulated latency/failures. Choose the lightest mechanism; MSW is optional, not mandatory. No real provider calls in mock mode. In production, route browser requests through Next.js to the private backend or another approved secure transport.

The resume is mandatory context for every inference request, not an optional source. The backend must independently resolve the authenticated owner's active ready resume, reject missing/unready resume context, and verify any client-supplied version against it; a client value is never authority. Optional job descriptions must be ready and owned by the same user. Their selection may change between turns in one conversation. Persist a turn-to-source-version association for each accepted answer and its citations. For subsequent inference, include relevant conversation history for continuity, but retrieve document evidence only from source versions selected and authorised for that request; historical assistant answers and findings are not evidence from deselected documents. A resume-only turn is allowed; role-fit and multi-role comparison require the relevant job descriptions.

## Ingestion
1. Authorise workspace and validate file size/type/page limits. Use a generated storage key, not the user filename.
2. Persist original PDF in private Supabase Storage and document metadata with status.
3. Use OpenAI native PDF input to extract/normalise content and page evidence. Prefer schema validation and bounded provider timeouts. Reuse a provider file ID where supported and approved for privacy; Supabase remains canonical storage.
4. Persist content and source page references; mark ready or failed. Make retry safe and avoid orphaned provider objects where possible. Do not add a durable queue for baseline.

## Conversation and retrieval
Authorise selected document IDs within the workspace, fetch complete bounded content or original PDF references, add relevant conversation history and latest user question, then call OpenAI. Use deterministic SQL retrieval by selected IDs, not semantic search. Validate response schema/citation membership before persistence; verify exact evidence where practical and disclose unverifiable references. Keep analysis and comparisons within chat.

## Resume-centric prompt caching
Stable system instructions and the mandatory active resume version appear first in the prompt, followed by the currently selected JDs, bounded relevant conversation history and the latest question. Each turn uses the resume active at submission time and snapshots its version with the selected JD versions. This supports reuse across independent conversations or later turns that share the same resume when the model supports the relevant caching mode. Prefer reusable native resume PDF references if supported; retain extracted text as a separate retrieval representation. Do not send both by default. The final default (native PDF vs extracted text) remains to be measured. Cache keys are not file references or authorisation controls. Cache misses use normal inference. Do not assume a hit, retention interval, discount or explicit breakpoint support without checking official model/SDK docs and measuring usage. Log cached/input/output token counts, latency and actual available cache-write metrics, not raw prompts. Extended retention requires privacy review. No Redis.

## Data model (conceptual)
- workspaces: owner and metadata.
- documents: workspace, type, version, storage key, optional provider file ID, processing state, timestamps and extracted content/page references.
- conversations: independent chat history, without a conversation-level source lock.
- messages/turns and turn_sources: user question, assistant result, validated citations, usage metadata where useful, plus immutable links from each accepted assistant turn to the resume and zero or more selected ready JD source versions used for that result.
- Optional separate document_pages or analyses table only when needed; structured analyses can be stored with messages initially.

Use migrations, foreign keys and ownership constraints. Version/replace resumes without silently changing historical turn context. Backend validation must enforce mandatory-resume ownership/readiness independently of the frontend and reject every inference request without the active ready resume. Source-selection changes apply to future turns only; keep each earlier turn's source associations and citations. Define deletion semantics for dependent history and provider file IDs. Use signed URLs or authorised backend requests for previews. Service-role credentials bypass RLS and must stay server-side; enforce ownership independently.

## Quality and productionisation
Use structured logs, correlation IDs, request timeouts, bounded retries, validation, token budgets, rate limits, private storage and secret management. Uploaded documents are untrusted data. Tests should cover auth isolation, document failures, grounding/citation handling and mock-to-real API contracts. Use synthetic datasets; report measured results only. Production proposal: ECS Fargate, ALB, ECR, Secrets Manager, CloudWatch and scaling/rate controls, retaining managed data/AI providers subject to privacy requirements.

## Decision register
| Decision | Status |
|---|---|
| OpenAI provider, native PDF baseline, no vector RAG in v0.1 | Agreed |
| Supabase PostgreSQL/Storage, Docker Compose | Preferred/agreed baseline |
| NotebookLM-inspired two-pane UI, UI-first sequence | Agreed |
| Resume-centric cache-aware prompt construction | Agreed direction |
| Mock frontend: Next.js App Router, strict TypeScript, Tailwind, shadcn/ui, Lucide, Geist, pnpm, Playwright | Implemented; mock-only |
| Typed fixture adapter; local `File` previews; no MSW or global state library | Implemented; mock-only |
| Dark mode | Deferred |
| OpenAI model, Files API retention, explicit caching syntax/TTL | Validate before use |
| Default native PDF vs extracted-text chat representation | Evaluate |
| Supabase Auth vs restricted demo; storage SDK; DB client | Open |
| Real streaming, authenticated transport, package manager use for backend | Decide during integration |

Future: selective section-aware pgvector RAG for semantic discovery; text-first PDF extraction plus vision fallback for image-heavy PDFs; compare accuracy/latency/cost with native PDF; LangGraph only if conditional orchestration justifies it. No performance claims until benchmarked.
