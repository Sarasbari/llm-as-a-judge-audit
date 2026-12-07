# frontend - JudgeLab v2 Next.js Web Workspace

One job: provide the local-first Next.js 16 + React 19 + TypeScript UI over the FastAPI backend (`web_api/`), with zero direct database or Python coupling.

## Inputs
- Typed API fetch client & error wrapper: `src/lib/api/client.ts`
- TypeScript API contracts (must mirror `../src/judge_audit/web_api/schemas.py`): `src/lib/api/types.ts`
- TanStack Query provider & design tokens: `src/lib/query/providers.tsx`, `src/styles/tokens.css`
- Web specs & UI guidelines: `../docs/web/FUNCTIONAL_SPEC.md`, `../docs/web/UI_UX_SPEC.md`

Do NOT load: `../results/judge_audit.db`, `../.env`, or raw Track A reference fields (`expected_answer_points`) into client state. Never expose `identity_mapping` in `/annotation/[sessionId]` before submission.

## Process
1. Keep all API calls routed through `apiFetch()` (`cache: "no-store"`) against `NEXT_PUBLIC_API_BASE_URL` (default `http://127.0.0.1:8000`).
2. Keep `EventSource` SSE consumers on `/runs/[runId]` aligned with `/runs/{run_id}/events` and `Last-Event-ID` replay.
3. Mirror any Pydantic response changes in `../src/judge_audit/web_api/schemas.py` into `src/lib/api/types.ts`.

## Outputs
- App Router routes: `/`, `/analytics`, `/annotation`, `/annotation/[sessionId]`, `/datasets`, `/datasets/[datasetId]`, `/evaluations/[evaluationId]`, `/experiments`, `/experiments/new`, `/models`, `/playground`, `/runs`, `/runs/[runId]`, `/runs/[runId]/analytics`, `/settings`.
- Production build under `.next/` (gitignored).

## Check
Run `cd frontend && npm run lint && npm run build`.
