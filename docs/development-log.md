# Development log

Record actual AI-assisted development and architectural trade-offs as they occur. This is a lightweight audit trail, not a transcript or a substitute for the developer's own README rationale. Do not fabricate interactions, test results, timings or metrics.

## Entry template
- Date / milestone:
- Task and tools or skills actually used:
- Alternatives considered:
- Developer decision and reason:
- Changes / commit reference:
- Checks actually run and results:
- Limitations / follow-up:

## Initial decisions to validate during implementation
- UI-first, NotebookLM-inspired two-pane workspace, without Studio/Notes.
- Native PDF baseline and document-scoped SQL retrieval; defer semantic/vector search and adaptive extraction until the working baseline is complete.
- Supabase private object storage and PostgreSQL; OpenAI inference; cache-aware reuse of stable resume context, subject to model and privacy validation.
- Codex primary coding agent, selected design/engineering skills where installed, optional Hermes review.

These are discussion outcomes, not evidence of implementation or completed tests. The developer should record their own reasoning and real results as work progresses.
