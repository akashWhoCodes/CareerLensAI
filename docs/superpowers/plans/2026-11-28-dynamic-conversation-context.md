# Dynamic conversation context implementation plan

## Goal

Use the existing Sources rail/drawer as the only source-management interface and capture immutable document-version IDs on each submitted turn. The active ready resume remains mandatory; job descriptions remain optional and can change between turns.

## Steps

1. Replace conversation-pinning contract tests with per-turn snapshot and mandatory-resume tests; update Playwright coverage for the shared rail/drawer and changing sources in an existing conversation.
2. Simplify workspace state and controls to open/focus the existing Sources rail or drawer. Remove the duplicate source manager and all conversation-level source locks.
3. Add source version IDs to each mock turn, validate the active ready resume and selected ready jobs on every send, and retain old turn snapshots/citations.
4. Update AGENTS.md, DESIGN.md, requirements, architecture, roadmap/development log with the revised decisions.
5. Run targeted tests to green, then lint, type-check, production build and the complete Playwright suite; inspect the rendered responsive interface and update screenshots.

## Acceptance criteria

- Header and composer source controls open the existing Sources rail/drawer and move focus into its selection area; mobile dismissal restores focus to the invoking control.
- A conversation can change selected jobs at any time. Each accepted turn keeps its own source version IDs and rendered citations; subsequent turns use the newly selected set.
- A ready resume is required and cannot be deselected; resume-only chat remains available.
- No duplicate source-manager component, source-lock workflow or new dependency remains.
- Documentation and verification evidence match the implementation.
