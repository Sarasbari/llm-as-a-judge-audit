# docs - Governance, Specs, Learning, and Audits

One job: hold human-readable project rules, scientific specifications, learning logs, and point-in-time audits cleanly separated by role.

## Subfolders

| Subfolder | Role | Files |
|---|---|---|
| `governance/` | Agent behavior & learning rules | [AGENTS.md](governance/AGENTS.md), [ai_learning_rules.md](governance/ai_learning_rules.md) |
| `specs/` | Authoritative project & experimental specs | [project_context.md](specs/project_context.md), [EXPERIMENTAL_DESIGN.md](specs/EXPERIMENTAL_DESIGN.md), [ARCHITECTURE.md](specs/ARCHITECTURE.md), [DATA_FLOW.md](specs/DATA_FLOW.md), [ENGINEERING_DECISIONS.md](specs/ENGINEERING_DECISIONS.md) |
| `learning/` | Session continuity & interview prep | [learning_log.md](learning/learning_log.md), [INTERVIEW_PREP.md](learning/INTERVIEW_PREP.md) |
| `audits/` | Point-in-time readiness audits | [AUDIT_REPORT.md](audits/AUDIT_REPORT.md) |
| `assets/` | System architecture diagram images | [architecture-v1.jpg](assets/architecture-v1.jpg), [architecture-v2.jpg](assets/architecture-v2.jpg) |
| `web/` | JudgeLab v2 web specs & historical audits | [docs/web/CONTEXT.md](web/CONTEXT.md) |

## Rules
- `specs/project_context.md` and `specs/EXPERIMENTAL_DESIGN.md` are authoritative for requirements; `src/judge_audit/` is the source of truth for as-built code.
- Append new sessions to [learning_log.md](learning/learning_log.md) without overwriting prior entries.

