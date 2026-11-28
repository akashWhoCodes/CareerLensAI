# Interactive Mock Frontend Implementation Plan

> Historical plan for the v0.0.2 implementation. Its conversation-level source-pinning decisions were superseded by the dynamic per-turn source-snapshot policy in `docs/requirements.md` and `docs/architecture.md`.

> **For agentic workers:** Implement this approved plan task by task. The Frontend Developer specialist owns application and package files; the primary agent owns this plan and `DESIGN.md`.

**Goal:** Deliver a polished, responsive, fully interactive CareerLensAI mock workspace with source-version-pinned conversations, PDF previews, grounded synthetic answers, and Playwright verification.

**Architecture:** A Next.js App Router page uses a small typed fixture adapter and local React state. Synthetic source fixtures provide deterministic fit and comparison answers; browser `File` bytes stay local and are never sent to a backend. This milestone has no API route, live backend, or additional state/fetch library.

**Tech Stack:** Next.js App Router, strict TypeScript, Tailwind CSS, shadcn/ui components, Lucide React, Geist, pnpm, Playwright Test.

**Spec:** `AGENTS.md`, `DESIGN.md`, `docs/requirements.md`, `docs/architecture.md`, and the developer's approved Phase 0 implementation request.

## Global Constraints

- Exactly two primary workspace panes: Sources/history and conversation; no Studio, Notes, analytics dashboard, or marketing landing page.
- Light theme only; use approved tokens from `DESIGN.md` without independently changing the design system.
- Label all synthetic answers/content. Mock mode never calls a live service.
- Accept `File` objects locally. Do not parse arbitrary uploaded user PDFs or send their bytes anywhere in mock mode.
- Pin immutable source versions to each conversation and show that scope in the UI.
- Keep upload, chat, citation, preview, and recovery controls accessible and keyboard operable.
- Add no state-management, fetching, PDF-rendering, or test dependency beyond the approved stack unless a concrete requirement needs it.

## Review Focus

- Invalid or oversized files: reject with an actionable error, preserve other sources, and avoid reading/uploading bytes.
- Resume replacement and source removal: keep historical conversation scope stable and identify unavailable sources honestly.
- Failed send/retry: preserve composer text and prevent duplicate turns.
- Citation targets: link to the matching source version and page; never fabricate a page reference.
- Narrow viewports and overlays: no page-level horizontal overflow; drawers/dialogs must provide keyboard access and restore focus.

---

### Task 1: Minimal App Foundation and Failing E2E Journeys

**Files:** root package/configuration, `app/**`, `components/ui/**`, `tests/**`, `playwright.config.ts`.

**Interfaces:** one App Router workspace route; strict TypeScript; scripts for dev/build/lint/typecheck/test/e2e. Use only approved runtime dependencies and focused shadcn primitives.

- [ ] Bootstrap the smallest Next.js App Router project using pnpm and the approved stack.
- [ ] Add Playwright E2E tests for first-use, upload/select/preview, fit with citation, comparison, pinned history, failure recovery, and desktop/mobile layout.
- [ ] Run the tests to confirm the unimplemented journeys fail for the expected reasons.

### Task 2: Typed Local Mock and Interactive Workspace

**Files:** `app/**`, `components/**`, `lib/mock/**`, `public/fixtures/**`.

**Interfaces:** Promise-based mock methods for source CRUD/retry/preview, conversation list/read, and send turn; source and citation types keyed by immutable version IDs; discriminated fit and comparison results.

- [ ] Implement deterministic synthetic PDF fixtures and synthetic answer data, with a visible simulated-mode label.
- [ ] Implement two-pane desktop workspace and responsive Sources drawer.
- [ ] Implement actual `File` selection, local-only file handling, simulated processing/ready/failed states, resume replacement, job selection, remove and retry.
- [ ] Implement independent conversations, pinned scope labels, composer, suggested follow-ups, fit/gap findings, job comparisons, citation preview and source/page navigation.
- [ ] Cover loading, empty, no-source, failure, unavailable-source, and success states; preserve drafts and avoid duplicate sends.
- [ ] Run focused E2E tests and fix failures before adding further polish.

### Task 3: Refine and Verify the Deliverable

**Files:** `DESIGN.md`, app and test files, `artifacts/screenshots/**`, `README.md`.

- [ ] Review rendered desktop and mobile interfaces against the approved tokens and accessibility requirements.
- [ ] Capture representative desktop and mobile screenshots.
- [ ] Run configured lint, strict type-check, unit (if present), Playwright E2E, and production build commands.
- [ ] Document the local start command, mock limitations, verification results, and future backend integration boundary.
- [ ] Inspect the full diff for scope creep, real-service calls, personal data, and unnecessary dependencies.
