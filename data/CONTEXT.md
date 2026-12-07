# data - Benchmark Datasets, Provenance, and Web Uploads

One job: hold validated Track A and Track B benchmark slices separately from unversioned raw downloads and runtime web dataset uploads.

## Inputs
- Track A questions (100 balanced items, 25/category): `processed/track_a_questions.jsonl`
- Track A manifest and annotation status: `processed/track_a_manifest.json`
- Track B MT-Bench stratified slice (100 comparisons) & provenance: `processed/track_b_sample.jsonl`, `processed/track_b_provenance.json`

Do NOT load: `raw/` during tests or evaluation runs; raw dumps and runtime `uploads/` stay gitignored. Never merge Track A and Track B metrics.

## Process
1. Validate Track A schema (`TrackAQuestion`) and category balance (25 per category).
2. Use `to_blind_question()` in [track_a.py](../src/judge_audit/datasets/track_a.py) before baseline judging so reference fields never leak.
3. Immutable web imports validated via `web_api/routes/datasets.py` persist versioned snapshots into `uploads/` and SQLite `dataset_versions`.

## Outputs
- Validated Pydantic `TrackAQuestion` / `BlindQuestionItem` / `TrackBComparison` items.

## Check
Run `uv run judge-audit data validate --expected-per-category 25`.
