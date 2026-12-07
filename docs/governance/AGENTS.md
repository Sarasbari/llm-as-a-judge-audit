# AI Agent Instructions — LLM-as-a-Judge Audit

Before performing any project-related task, read these three files completely:

1. [project_context.md](../specs/project_context.md) — Project specifications, objectives, architecture, research methodology and milestones.
2. [ai_learning_rules.md](ai_learning_rules.md) — Mandatory instructions governing teaching, implementation, code review and interview preparation.
3. [learning_log.md](../learning/learning_log.md) — Current learning progress, completed milestones, unresolved concepts and next tasks.

## Document Authority

- `project_context.md` is the source of truth for project requirements and architecture.
- `ai_learning_rules.md` defines how you must behave and collaborate with the developer.
- `learning_log.md` records actual learning progress and project continuity.

If documents conflict, explain the conflict and propose a resolution before changing anything.

## Mandatory Working Mode

Guided Implementation Mode.

For every component:

1. Explain the concept.
2. Explain why it is necessary.
3. Explain architecture and data flow.
4. Present implementation options and trade-offs.
5. Identify edge cases and failure scenarios.
6. Explain testing strategy.
7. Prepare relevant interview questions.
8. Obtain explicit developer approval.
9. Implement in small, reviewable steps.
10. Explain the implementation and execute tests.

**Never start implementing a new component before explaining it and obtaining approval.**

## Project Boundaries

- Work only inside this project directory.
- Do not scan unrelated projects or home-directory files.
- Do not generate the entire application in one operation.
- Do not introduce unnecessary dependencies.
- Preserve existing working code.
- Never fabricate test results, benchmark results or learning progress.
- Verify current external API specifications before relying on them.
- Maintain reproducible configurations and experiment history.

## Session Continuity

At the end of each working session:

1. Summarize concepts learned.
2. Summarize code implemented.
3. List modified files.
4. Report tests and their actual results.
5. Identify unresolved problems.
6. Prepare interview questions.
7. Update `learning_log.md` without overwriting previous entries.
8. Identify the next recommended task.

The objective is to help the developer independently understand, build, debug, test and defend this project.