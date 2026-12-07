# data - Benchmark Datasets and Provenance

One job: hold validated Track A and Track B benchmark slices separately from unversioned raw downloads.

## Inputs
- Track A questions (100 balanced items, 25/category): `processed/track_a_questions.jsonl`
- Track A manifest and annotation status: `processed/track_a_manifest.json`
- Track B MT-Bench stratified slice (100 comparisons) & provenance: `processed/track_b_sample.jsonl`, `processed/track_b_provenance.json`

Do NOT load: `raw/` during tests or evaluation runs; raw dumps stay gitignored and unprocessed. Never merge Track A and Track B metrics.

## Process
1. Validate Track A schema (`TrackAQuestion`) and category balance (25 per category).
2. Use `to_blind_question()` in [track_a.py](../src/judge_audit/datasets/track_a.py) before baseline judging so reference fields never leak.

## Outputs
- Validated Pydantic `TrackAQuestion` / `BlindQuestionItem` / `TrackBComparison` items.

## Check
Run `uv run judge-audit data validate --expected-per-category 25`.

