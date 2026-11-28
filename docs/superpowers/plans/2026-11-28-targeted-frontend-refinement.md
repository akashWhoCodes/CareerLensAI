# Targeted frontend refinement

> Historical plan for the earlier source-pinning refinement. Its source-management dialog and conversation-lock decisions were superseded by `docs/superpowers/plans/2026-11-28-dynamic-conversation-context.md`; follow `docs/requirements.md` and `docs/architecture.md` for current behavior.

## Goal

Keep the approved two-pane visual system while making source management persistent, pinned scope explicit, open-source attribution visible, and mobile chat less crowded.

## Acceptance criteria

- Header and composer controls open the same source manager while the desktop rail is collapsed.
- Draft source selection can be changed without opening the rail.
- Pinned sources and versions remain immutable in historical conversations. Editing for a new conversation is staged separately and only the explicit start action creates that conversation.
- Mobile source manager uses the existing accessible Radix dialog behavior and restores focus to the exact opener.
- Desktop source manager is a lightweight anchored popover; visible selected-source summary remains available without the rail.
- GitHub source link is visible by name on desktop and has an accessible name on mobile; application information names AGPL-3.0.
- Mobile composer takes less vertical space; suggestions do not remain docked above it, and the transcript can scroll fully while the composer stays visible.
- Playwright covers the requested source, pinning, GitHub, keyboard, focus, and mobile scroll paths.
- DESIGN.md and README describe the new source-management and deployed-source-link behavior.

## Files and approach

1. Extend `tests/workspace.spec.ts` first for the seven requested paths and pinned immutability.
2. Update `components/workspace.tsx` for shared source-manager state, staged next-chat selection, global source link, and follow-up placement.
3. Reuse the source-row rendering and `DialogFrame`; add only a focused source-manager component if that keeps workspace logic readable.
4. Update `app/globals.css` for the anchored popover, compact mobile source disclosure, header link and shorter composer.
5. Update `DESIGN.md`, `README.md`, and the v0.0.3 development log; capture desktop and mobile states.

## Verification

Run the new Playwright tests red before implementation, then all tests, lint, typecheck and production build. Inspect collapsed-rail desktop, source manager, mobile pinned and draft states; run Impeccable's detector once at the end. No backend, new dependencies, or design-system changes.
