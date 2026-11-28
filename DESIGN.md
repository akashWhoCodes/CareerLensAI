# CareerLensAI design direction

Status: Interaction direction approved in discussion; visual details proposed, pending developer approval.

## Product identity
A calm, professional career intelligence workspace. Use NotebookLM as an interaction reference, not a pixel-for-pixel clone. Use an original visual identity and do not copy its branding or proprietary assets. The product opens directly into the workspace, not a marketing landing page.

## Layout
- Desktop: collapsible left Sources pane and main conversational pane. No persistent Studio/Notes pane, third column or separate analytics dashboard.
- Sources pane: Add sources, one active resume, multiple job descriptions with selection controls, status, preview, remove/replace actions, and conversation history/new chat. Keep navigation easy to scan. The active resume is included by default for job-fit tasks.
- Main pane: conversation title, welcome/empty state, suggested questions, chronological messages, structured assessments/comparison tables, citations and anchored composer with selected-source count.
- PDF preview: a dialog or temporary drawer; clicking a citation opens the correct document and page if available. Restore focus on close.
- Mobile: sources become a collapsible drawer; chat remains primary. Avoid horizontal overflow outside intentional table scrollers.

## Proposed visual system
Use shadcn/ui, Tailwind and Lucide; avoid building custom primitives when existing ones are suitable. Proposed initial direction: light neutral canvas, white surfaces, slate primary, restrained semantic colours, Geist or Inter, modest radii, subtle borders and minimal shadows. Candidate tokens: canvas #F7F8FA, surface #FFFFFF, primary #334155, secondary #64748B, success #15803D. These are starting points, not final tokens. Check contrast for actual text/background combinations. Light theme first; dark mode if time allows and consistent.

Avoid decorative gradients, glassmorphism, excessive cards, giant hero headings, generic AI illustrations, arbitrary job-fit percentages and needless animation. Use labels as well as colour to distinguish states. Tables should be used when they convey real comparison data.

## Interactions and states
- Upload PDF, select type (resume/JD), show progress and status; allow retry and removal. Resume replacement requires confirmation when it changes future context.
- Explicit source selection per conversation; existing conversations remain associated with their source versions. Clearly display what context the answer uses.
- Ask/send, receive response, follow up, start new conversation, switch conversations. Prevent accidental double sends.
- Analysis labels: Matched, Partial, Not evidenced; distinguish missing evidence from confirmed absence of ability.
- Citations should be legible and interactive; do not invent page references. Show unverified or unavailable sources honestly.
- Include loading, empty, error, no-source and retry states. Streaming may be simulated in mock mode; real streaming is optional for v0.1.
- Optional technical insights disclosure: processing strategy, latency and token/cache usage when actual values exist. Mock values must be labelled simulated.
- Accessibility: keyboard operability, visible focus, semantic controls, accessible names, dialog focus management, live status announcements, contrast, and reduced-motion support.

## Design workflow
Use UX Architect and UI/UX Pro Max for journeys and design tokens, Hallmark and UI Designer for visual direction, Frontend Developer for implementation, then Impeccable and accessibility/verification specialists for refinement. Use only installed and relevant skills. Propose a single coherent system for approval. After approval, do not independently redefine it for each component.

## Design acceptance
A reviewer can understand the product immediately, upload/select sources, chat, compare roles, inspect citations and recover from an error without navigating unrelated dashboards. Verify desktop and narrow mobile widths. Do not add decorative features at the cost of the live backend workflow.
