# JudgeLab Web Platform — Design QA and Acceptance Checklist

**Document type:** Visual, functional, accessibility and integration QA  
**Status:** Required before a page or release is marked complete  
**Companion documents:** `UI_UX_SPEC.md`, `FUNCTIONAL_SPEC.md`, `IMPLEMENTATION_PLAN.md`

---

## 1. Release rule

A page is not complete because it renders without errors.

A page is complete only when its visual design, data behavior, interactions, responsive layouts, accessibility, error handling and integration tests pass.

Never mark an item complete without verifying it in the running application.

---

## 2. Visual consistency checklist

### Global shell

- [ ] Wordmark is consistently rendered as `JUDGELAB.`.
- [ ] Sidebar width, color, active state and spacing are consistent.
- [ ] Topbar height and alignment are consistent.
- [ ] Breadcrumbs use a common component.
- [ ] Page title, description and primary action align consistently.
- [ ] Main content gutters use shared spacing tokens.
- [ ] No page creates an unrelated navigation or typography system.

### Typography

- [ ] Space Grotesk is used only for display/selected headings and metrics.
- [ ] Geist Sans is used for interface text.
- [ ] IBM Plex Mono is used for IDs, logs, technical metadata and tabular technical values.
- [ ] Type scale and weights are consistent.
- [ ] Numeric metrics use tabular numerals.
- [ ] Essential text is not rendered in tiny metadata sizes.

### Color and surfaces

- [ ] Paper/ink/cobalt/signal/sage palette matches the token source.
- [ ] Cobalt is the primary action/selection color.
- [ ] Signal orange is used sparingly for meaningful warnings/deltas.
- [ ] Success/warning/failure states include labels or icons.
- [ ] Borders use shared tokens.
- [ ] Radius values are consistent and restrained.
- [ ] No unapproved gradient, glow or glass effect.
- [ ] No excessive cards or decorative backgrounds.

### Density and spacing

- [ ] 4 px spacing system is followed.
- [ ] Table density is readable.
- [ ] Page sections have consistent spacing.
- [ ] Headings do not consume excessive vertical space.
- [ ] Long content scrolls within the intended region.
- [ ] Sticky controls do not cover important content.

---

## 3. Page-by-page acceptance

### Overview

- [ ] Metrics come from API data.
- [ ] Track A and Track B are separated.
- [ ] No run state is fabricated.
- [ ] Recent runs link to the right run detail.
- [ ] New experiment action navigates to the builder.
- [ ] Empty state works with an empty DB.
- [ ] Chart axes, labels, sample size and legend are readable.

### Dataset Studio

- [ ] Built-in datasets display real metadata.
- [ ] Dataset table search/filter/pagination work.
- [ ] Record detail displays correct fields.
- [ ] Expected answer points and critical errors are not included in baseline judge API projections.
- [ ] Import validates file size, encoding and schema.
- [ ] Validation errors identify row/line and field.
- [ ] Import creates immutable version/provenance.
- [ ] Failed import leaves no partial dataset.

### Models

- [ ] Models and roles reflect `configs/models.yaml`.
- [ ] Provider state reflects backend environment/config.
- [ ] No credential value appears in DOM, API response or browser logs.
- [ ] Preflight requires explicit action.
- [ ] Preflight errors are actionable.
- [ ] Model documentation links are valid.

### Playground

- [ ] Model selection is configuration-backed.
- [ ] Parameter ranges are validated.
- [ ] Compare action makes real provider/mock calls.
- [ ] One provider failure does not erase the other response.
- [ ] Token/latency metadata is sourced, not invented.
- [ ] Copy works.
- [ ] Playground output does not silently enter benchmark data.

### Experiment Builder

- [ ] All listed experiment types map to supported use cases.
- [ ] Unsupported type/parameter combinations are blocked.
- [ ] Required fields are validated on client and server.
- [ ] Track A/B scope is displayed correctly.
- [ ] Estimate includes uncertainty when pricing is unavailable.
- [ ] Live call warning appears before launch.
- [ ] Duplicate launch clicks are idempotent.
- [ ] Run snapshot is immutable.

### Annotation Studio

- [ ] Option 1/Option 2 are randomized correctly.
- [ ] Generator/model identities never reach browser payloads.
- [ ] No `identity_mapping` in serialized session response.
- [ ] Scores only accept 0, 1 or 2.
- [ ] Justification is required and trimmed.
- [ ] Server derives canonical winner.
- [ ] Annotation is immutable.
- [ ] Re-grade is separately marked.
- [ ] Duplicate/expired session submission is rejected.
- [ ] Failed save retains typed content.
- [ ] Keyboard shortcuts do not fire while typing in text areas.

### Runs and monitor

- [ ] Runs list reflects DB.
- [ ] Run stage and progress are persisted.
- [ ] Progress denominator is shown only when known.
- [ ] SSE receives ordered events.
- [ ] Reconnect fetches a fresh snapshot.
- [ ] Cancel/pause/resume controls match actual worker capability.
- [ ] Refresh does not lose run state.
- [ ] Failures include safe, useful error details.

### Analytics

- [ ] All metrics are backend-generated or derived by the approved metrics service.
- [ ] Kappa is distinguished from raw agreement.
- [ ] Confidence intervals show method and sample size.
- [ ] Track A and Track B are never pooled.
- [ ] Position transition categories are distinct.
- [ ] Verbosity modes are separately represented.
- [ ] Source-blind and source-attributed results are distinct.
- [ ] Insufficient data is labelled; no fabricated interval.
- [ ] Cost unknown is not displayed as zero.
- [ ] Exported report corresponds to selected run.

### Failure Inspector

- [ ] Evaluation ID resolves to the correct run/item.
- [ ] Human label, judge proposed winner and Python-derived winner are separate.
- [ ] Raw output disclosure works.
- [ ] JSON/Pydantic validity states match persisted fields.
- [ ] Repair attempt details are visible where available.
- [ ] Related position/ablation results map to the same canonical item.
- [ ] Provider call details come from `model_calls`.

### Settings

- [ ] DB path is safe/read-only in the UI.
- [ ] Provider credential values are never shown.
- [ ] Environment setup guidance is accurate.
- [ ] Settings values are sourced from backend config.

---

## 4. Responsive QA

Run each major page at:

- [ ] 1440 × 900 desktop.
- [ ] 1280 × 800 laptop.
- [ ] 1024 × 768 tablet landscape.
- [ ] 768 × 1024 tablet portrait.
- [ ] 390 × 844 mobile.

Check:

- [ ] No unintended horizontal page overflow.
- [ ] Tables use intentional scroll or mobile records.
- [ ] Sidebar drawer opens/closes and restores focus.
- [ ] Forms remain usable.
- [ ] Annotation answer panels remain readable.
- [ ] Run controls remain accessible.
- [ ] Chart data remains understandable.
- [ ] Sticky footer/header does not obscure content.

---

## 5. Accessibility QA

- [ ] Keyboard-only navigation works.
- [ ] Focus order follows visual reading order.
- [ ] Focus indicator is visible.
- [ ] All icon-only controls have accessible labels.
- [ ] Dialog focus is trapped and restored.
- [ ] Inputs have labels and meaningful error associations.
- [ ] Charts have summaries or accessible data alternatives.
- [ ] Color is not the only status indicator.
- [ ] Contrast meets WCAG 2.2 AA targets.
- [ ] Reduced-motion preference is respected.
- [ ] Keyboard shortcuts avoid inputs/editors.

---

## 6. Functional QA

- [ ] Every visible button has a real handler/use case.
- [ ] Every form submits to the intended API.
- [ ] Every mutation handles pending/success/error states.
- [ ] Query invalidation refreshes the affected views.
- [ ] Browser refresh restores persisted page state where required.
- [ ] Back/forward navigation behaves correctly.
- [ ] Search and filters affect actual query results.
- [ ] Pagination uses server-side cursor/page semantics.
- [ ] Downloads return the correct artifact and filename.
- [ ] Unsupported controls are not presented as active.

---

## 7. Security and data-integrity QA

- [ ] No provider API key appears in frontend bundle or network payload.
- [ ] Local API binds to loopback by default.
- [ ] Allowed origins are explicit.
- [ ] Uploaded filenames cannot control write paths.
- [ ] Upload sizes and parse limits are enforced.
- [ ] SQL uses parameterized queries.
- [ ] Raw provider errors are sanitized before UI display.
- [ ] Annotation session identity map remains server-side.
- [ ] Demo data is clearly labelled and isolated.
- [ ] Track A/B metrics are separate.
- [ ] No existing database records were deleted or overwritten.
- [ ] Migration tested against a copy of populated DB.
- [ ] Remote deployment is blocked without auth/authorization and secret storage.

---

## 8. Performance QA

- [ ] Initial route does not fetch every dataset row.
- [ ] Data tables are paginated.
- [ ] Large response bodies are rendered without freezing the UI.
- [ ] Log viewer virtualizes or paginates large logs if necessary.
- [ ] SSE connection is scoped to active run page and cleaned up on unmount.
- [ ] Query retries do not accidentally re-launch a mutation.
- [ ] Long operations run in worker, not HTTP request handler.
- [ ] Frontend bundle does not include Python/provider secrets or unnecessary server code.

---

## 9. Automated test gates

### Backend

- [ ] Existing Python tests pass.
- [ ] Ruff checks pass.
- [ ] Ruff format check passes.
- [ ] Mypy passes according to repository config.
- [ ] API tests use temporary DB and mock providers.
- [ ] Worker tests cover interruption/resume.
- [ ] Annotation tests inspect serialized API response for identity leaks.

### Frontend

- [ ] TypeScript check passes.
- [ ] Lint/format checks pass.
- [ ] Component tests pass.
- [ ] API error/loading/empty-state tests pass.
- [ ] Playwright critical flows pass.
- [ ] No console errors on key routes.

### End-to-end mock run

- [ ] Initialize empty DB.
- [ ] Validate datasets.
- [ ] Run mock candidate generation.
- [ ] Run mock judge.
- [ ] Run position audit.
- [ ] Run repeatability audit.
- [ ] Open report and analytics.
- [ ] Complete a blind annotation session.
- [ ] Confirm identity secrecy.
- [ ] Restart worker and verify recovery behavior.

---

## 10. Visual review protocol

For each route:

1. Capture at 1440 × 900.
2. Compare with `UI_UX_SPEC.md` and any supplied reference screenshot.
3. Review hierarchy, alignment, typography, density and spacing.
4. Capture at 1024 × 768.
5. Capture at 390 × 844.
6. Test loading, empty, populated and error states.
7. Test keyboard navigation.
8. Fix shared component issues at the shared component level rather than patching every route.

Do not claim visual matching if no reference screenshot was supplied. In that case, report compliance with the written design system.

---

## 11. Final release gate

A web release is accepted only when:

- [ ] All core pages are implemented.
- [ ] No placeholder controls remain.
- [ ] API and worker paths are tested.
- [ ] Existing CLI still works.
- [ ] Existing evaluation results remain intact.
- [ ] Annotation blinding is verified.
- [ ] Analytics preserve research invariants.
- [ ] Local-mode security is documented.
- [ ] Responsive and accessibility QA completed.
- [ ] Known limitations are documented.
- [ ] README includes local run instructions.
- [ ] Public deployment is not enabled unless remote-security gate passes.
