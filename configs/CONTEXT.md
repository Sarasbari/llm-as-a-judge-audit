# configs - Provider and Model Registry

One job: define validated provider endpoints, model capabilities, free-tier rate/token budgets, and generator/judge role mappings.

## Inputs
- Provider endpoints: `providers.yaml`
- Model definitions and role map: `models.yaml`
- Environment template (never commit `.env`): `../.env.example`

Do NOT load: `../results/` or `../data/raw/`.

## Process
1. Edit `providers.yaml` or `models.yaml` using schema-validated keys in [config.py](../src/judge_audit/config.py).
2. Keep `generator_a`, `generator_b`, and `judge_c` across three distinct model families (`gpt-oss`, `qwen`, `gemini`).
3. Verify free-tier rate limits (`rpm_limit`, `tpm_limit`, `otpm_limit`, `max_concurrency`) against provider docs before changing quotas.

## Outputs
- Validated `AppConfig` loaded by CLI and evaluation runners.

## Check
Run `uv run judge-audit models list` and confirm all 5 roles resolve without `ConfigurationError`.

