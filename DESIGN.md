# CareerLensAI design direction

Status: Interaction and visual direction approved by the developer on 2026-11-28. This document is the design authority for the mock frontend.

## Product identity
A calm, professional career intelligence workspace. Use NotebookLM as an interaction reference, not a pixel-for-pixel clone. Use an original visual identity and do not copy its branding or proprietary assets. The product opens directly into the workspace, not a marketing landing page.

## Layout
- The workspace fills the dynamic viewport below a persistent global header. The Sources panel and conversation transcript own independent vertical scrolling; the composer stays anchored to the conversation bottom. Keep the page itself and source summary free of additional scrollbars. Mobile viewport metadata should resize content around the virtual keyboard and respect safe areas.
- Desktop: collapsible left Sources pane and main conversational pane. No persistent Studio/Notes pane, third column or separate analytics dashboard.
- Sources pane: Add sources, one active resume, multiple job descriptions with selection controls, status, preview, remove/replace actions, and conversation history/new chat. Keep navigation easy to scan. The active ready resume is mandatory for every submitted inference turn; it has a lock and "Always included" indicator, cannot be deselected, and can still be previewed, replaced or deleted. Ready job descriptions can be selected or deselected at any time.
- Main pane: conversation title, source control that opens the existing Sources pane, welcome/empty state, suggested questions, chronological messages, structured assessments/comparison tables, citations and anchored composer with an interactive selected-source count. Make the sources for the next message clear.
- PDF preview: a dialog or temporary drawer; clicking a citation opens the correct document and page if available. Restore focus on close.
- Mobile: the existing Sources drawer is the only source-management interface. Header and composer source controls open it and return focus to their invoking control when it closes. The selected-source summary is expandable, the composer stays compact, and suggested follow-ups live in a collapsed transcript disclosure. Avoid horizontal overflow outside intentional table scrollers.

## Styling approach
Use shadcn/ui, Tailwind and Lucide. Prefer suitable shadcn components over custom primitives; add only focused components needed for the workspace.

## Approved mock visual system
- Light theme only. Dark mode is deferred.
- Use Geist, a light neutral canvas, white conversation surface, slate actions, restrained semantic colours, modest radii, subtle dividers and minimal shadows.
- Tokens: canvas `#F7F8FA`, surface `#FFFFFF`, primary action `#334155`, primary text `#0F172A`, secondary text `#475569`, divider `#CBD5E1`, citation `#1E40AF`, focus `#1D4ED8`.
- Supporting interaction tokens: primary hover `#2B3A4E`, on-primary `#FAFCFE`, selected border `#94A3B8`, neutral hover `#E8EDF3`, and disabled text `#475569` on `#F1F5F9`.
- Use status text as well as colour. Suitable state pairs are success `#166534` on `#F0FDF4`, partial `#92400E` on `#FFFBEB`, and error `#991B1B` on `#FEF2F2`.
- Keep the Sources rail around 272–288px on desktop and the chat reading column around 720–760px. Use 16px chat gutters on narrow screens. Only comparison tables may scroll horizontally.
- Use 16/24px reading text, 14/20px controls, and an 8px spacing rhythm with 8px controls and 12px dialog corners. Prefer 44px touch targets where practical.
- The current `#64748B` secondary candidate is not used on the canvas; it falls below 4.5:1 against `#F7F8FA`. Use `#475569` for secondary text.
- Synthetic content is labelled in the workspace. Do not show simulated fit percentages or other metrics.

Avoid decorative gradients, glassmorphism, excessive cards, giant hero headings, generic AI illustrations, arbitrary job-fit percentages and needless animation. Use labels as well as colour to distinguish states. Tables should be used when they convey real comparison data.

## Interactions and states
- Upload PDF, select type (resume/JD), show progress and status; allow retry and removal. Resume replacement requires confirmation when it changes future context.
- In the mock, accept browser `File` objects and keep their bytes local. Simulate processing without sending content to a server. Use synthetic PDFs for grounded sample answers; uploaded user PDFs are previewable locally but are not analyzed by the mock.
- Always include the active ready resume; resume-only conversations are valid. Disable inference until a ready resume exists. Ready job descriptions are optional and independently selectable at any point, including during an existing conversation. Clearly display the sources for the next message as "1 resume + N job descriptions" (or that a resume is required).
- Snapshot selected source-version IDs on every accepted turn. Later selection changes affect only later requests; historical messages, findings and citations retain their original references. Include relevant conversation history for continuity, but use only documents selected for the current turn as source evidence.
- Comparison findings identify their job-description source version. Citation references use an exact page only when known, otherwise a document-level reference; unavailable sources remain visibly unavailable.
- Ask/send, receive response, follow up, start new conversation, switch conversations. Prevent accidental double sends.
- Analysis labels: Matched, Partial, Not evidenced; distinguish missing evidence from confirmed absence of ability.
- Citations should be legible and interactive; do not invent page references. Show unverified or unavailable sources honestly.
- Include loading, empty, error, no-source and retry states. Streaming may be simulated in mock mode; real streaming is optional for v0.1.
- Optional technical insights disclosure: processing strategy, latency and token/cache usage when actual values exist. Mock values must be labelled simulated.
- Accessibility: keyboard operability, visible focus, semantic controls, accessible names, dialog focus management, live status announcements, contrast, and reduced-motion support.
- PDF preview displays the original PDF where the browser supports it, with page navigation and accessible source/page metadata. Provide text alternatives for synthetic fixture evidence.

## Design workflow
Use UX Architect and UI/UX Pro Max for journeys and design tokens, Hallmark and UI Designer for visual direction, Frontend Developer for implementation, then Impeccable and accessibility/verification specialists for refinement. Use only installed and relevant skills. Propose a single coherent system for approval. After approval, do not independently redefine it for each component.

## Design acceptance
A reviewer can understand the product immediately, upload/select sources, chat, compare roles, inspect citations and recover from an error without navigating unrelated dashboards. Verify desktop and narrow mobile widths. Do not add decorative features at the cost of the live backend workflow.

## Approved mock implementation decisions
- Keep state in a typed in-memory fixture adapter; browser `File` objects stay local to the active session. No MSW, extra state management, or live API calls.
- Mark sample documents, answers and simulated processing clearly. Uploaded PDFs are previewable but not parsed or analyzed in mock mode.
- The typed turn request explicitly includes the active resume source-version ID plus optional currently selected job-description source-version IDs. The backend must independently validate the owner's active ready resume on every inference request. Store an immutable source-version association on each accepted turn; do not lock sources at conversation level. Resume-only inference is valid, but fit assessment needs a job description.
- The desktop Sources rail and existing mobile Sources drawer are the only source-management interface. Both the header source control and composer source count open that interface; there is no separate source-management popover or dialog.
- Keep a GitHub "Source code" link in the global header at all sidebar states. Show AGPL-3.0 information in the Mock mode disclosure. A deployed build must link to the matching deployed source version (tag or commit permalink), rather than an unrelated branch head.
- Provide selected-source names and versions in the conversation context area even with the Sources rail collapsed; use an expandable summary on mobile to preserve transcript space.
- Use the browser's PDF viewer for the original file where supported, with page navigation and an accessible synthetic text alternative.
- The implemented frontend stack is Next.js App Router, strict TypeScript, Tailwind CSS, shadcn/ui, Lucide, Geist, pnpm and Playwright. Dark mode remains deferred.
