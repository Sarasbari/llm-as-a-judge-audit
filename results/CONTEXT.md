# results - Product Artifacts (Per-Run Outputs)

One job: hold per-run SQLite databases, generated PNG charts, and `RESULTS.md` reports produced by `judge-audit` commands.

## Inputs
- Executed run outputs produced by [cli.py](../src/judge_audit/cli.py) and [markdown.py](../src/judge_audit/reporting/markdown.py)

Do NOT load: treat `results/` as ephemeral product output, never as source-of-truth factory configuration.

## Process
1. Initialize DB via `uv run judge-audit init`.
2. Run generation, judging, bias audits, `analyze`, `gate`, and `report`.
3. Only `CONTEXT.md` in this folder is tracked in git; generated `.db`, `.png`, and `RESULTS.md` files stay gitignored.

## Outputs
- `judge_audit.db` (SQLite WAL state)
- `RESULTS.md` (run summary)
- `charts/*.png` (5 diagnostic charts)

## Check
Run `uv run judge-audit gate --run-id <run_id>` (exit `0`=PASS, `1`=FAIL, `2`=INCONCLUSIVE).

