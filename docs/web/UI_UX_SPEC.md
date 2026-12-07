# JudgeLab Web Platform — UI/UX Specification

**Document type:** Visual and interaction design contract  
**Product:** JudgeLab — LLM Evaluation & Reliability Platform  
**Existing repository:** `Sarasbari/llm-as-a-judge-audit`  
**Status:** Proposed web-interface extension; not yet implemented  
**Design direction:** Bold Graphic / Editorial Technical  
**Primary viewport:** Desktop, 1440 × 900  
**Companion documents:** `FUNCTIONAL_SPEC.md`, `IMPLEMENTATION_PLAN.md`, `DESIGN_QA.md`

---

## 1. Purpose and authority

This document defines the visual system, layouts, interaction patterns, component behavior and responsive rules for the JudgeLab web application.

It is an implementation contract, not a loose mood board. Frontend implementation must follow these rules unless a documented design decision is approved.

The web application is an additional interface over the existing Python evaluation framework. It must not replace, duplicate or weaken the evaluation engine.

### Design priorities

1. Clear information hierarchy.
2. High-quality data presentation.
3. Strong and consistent visual identity.
4. Efficient workflows for ML engineers and researchers.
5. Accessible controls and readable dense data.
6. Honest representation of real evaluation results.
7. Consistency across all routes and states.

### Product positioning

**JudgeLab — Evaluate the evaluators.**

A technical research workspace for configuring models, building evaluation runs, collecting blind human judgments, auditing evaluator bias and inspecting reproducible results.

It is not a chatbot, marketing website, general-purpose AI assistant or generic analytics template.

---

## 2. Visual direction

### 2.1 Design concept

Use a **Bold Graphic Editorial Technical** direction:

- Swiss modernist grid discipline.
- Editorial typography and strong typographic contrast.
- Warm paper-like application canvas.
- Dark charcoal navigation rail.
- Cobalt as the primary action color.
- Signal orange reserved for important warnings and notable findings.
- Dense but calm tables and technical metadata.
- Large, carefully composed data visualizations.
- Strong alignment and deliberate negative space.

The result should feel like a serious research instrument designed by a product-design team, not a dashboard generated from a template.

### 2.2 Explicitly prohibited visual patterns

Do not use:

- Generic purple/blue AI gradients.
- Glowing card borders or neon glows.
- Glassmorphism as a default surface treatment.
- Floating orbs, AI brains, robots or decorative neural-network illustrations.
- Excessive rounded cards or pill-shaped containers.
- Emoji as interface icons.
- Random decorative charts without meaning.
- Oversized KPI cards that consume half the viewport.
- Excessive shadows.
- Different visual styles on different pages.
- Default unmodified shadcn/ui appearance.
- Placeholder controls that look interactive but do nothing.
- Fake live activity or fabricated model results.

A visual element must communicate hierarchy, status, data or action. Otherwise remove it.

---

## 3. Brand system

### 3.1 Product identity

- Product name: `JudgeLab`
- Wordmark treatment: `JUDGELAB.`
- Tagline: `Evaluate the evaluators.`
- Product category: LLM evaluation and reliability platform.

Use text wordmark for the first release. Do not invent an elaborate mascot or decorative logo.

### 3.2 Color tokens

Define colors as CSS variables in one central theme file. Do not scatter raw hex values through page components.

| Token | Hex | Usage |
|---|---|---|
| `--jl-paper` | `#F4F1E9` | Main application canvas |
| `--jl-paper-raised` | `#FBFAF6` | Primary content surfaces |
| `--jl-ink` | `#17191C` | Sidebar, primary text, dark surfaces |
| `--jl-ink-soft` | `#292C31` | Secondary dark surface |
| `--jl-cobalt` | `#3559E8` | Primary actions, active navigation, primary data series |
| `--jl-cobalt-hover` | `#2948C8` | Primary action hover |
| `--jl-signal` | `#F05A38` | Important warnings, reversals, attention states |
| `--jl-sage` | `#B7C7B2` | Secondary comparison series or quiet positive accents |
| `--jl-text` | `#202226` | Main text |
| `--jl-text-muted` | `#6C6F73` | Secondary text and labels |
| `--jl-border` | `#D8D4CA` | Main divider and border |
| `--jl-grid` | `#E7E2D8` | Chart grid lines and subtle separators |
| `--jl-success` | `#26734D` | Success state |
| `--jl-warning` | `#A96916` | Caution state |
| `--jl-danger` | `#B9382D` | Failure state |
| `--jl-info` | `#315FA8` | Informational state |

Rules:

- Cobalt is the primary interaction color, not a background decoration.
- Signal orange is not a generic secondary brand color. Reserve it for warnings, detected shifts and important deltas.
- Success, warning and danger must also have text/icon labels; color alone is insufficient.
- Keep text contrast at WCAG AA or better.
- Do not use pale sage for small text on paper backgrounds.

### 3.3 Typography

Use three font roles:

| Role | Typeface | Usage |
|---|---|---|
| Display | Space Grotesk | Wordmark, page titles, selected metric numerals |
| Interface | Geist Sans | Body, navigation, labels, forms, tables |
| Technical | IBM Plex Mono | Run IDs, model IDs, timestamps, code, token counts, logs |

Prefer self-hosted or framework-supported font loading. Avoid runtime dependence on third-party font requests. Add robust system fallbacks.

Suggested type scale:

| Token | Size / line height | Weight | Usage |
|---|---|---|---|
| `display-xl` | 44 / 48 px | 600 | Overview feature headline, limited use |
| `page-title` | 34 / 40 px | 600 | Page title |
| `section-title` | 20 / 28 px | 600 | Section title |
| `subsection-title` | 16 / 24 px | 600 | Table/panel heading |
| `body` | 14 / 22 px | 400 | Main interface text |
| `body-small` | 13 / 20 px | 400 | Supporting copy |
| `label` | 12 / 16 px | 600 | Field labels, table headings |
| `micro` | 11 / 16 px | 500 | Secondary metadata only; never use for essential instructions |
| `metric` | 32–40 / 40–44 px | 600 | Primary metric values |
| `mono` | 12–13 / 18 px | 400–500 | Technical identifiers and values |

Rules:

- Do not use more than three typefaces.
- Avoid all-caps body copy. All-caps may be used for small section labels sparingly.
- Use tabular numerals for metrics and aligned numerical columns.
- Do not make every heading huge. Strong hierarchy comes from contrast and spacing, not size alone.

### 3.4 Spacing system

Use a 4 px base unit:

`4, 8, 12, 16, 20, 24, 32, 40, 48, 56, 64, 80 px`.

Common application values:

- Control gap: 8 px.
- Inline label gap: 6 px.
- Form field gap: 16 px.
- Panel padding: 20–24 px.
- Section gap: 32 px.
- Page top/bottom padding: 32 px.
- Page horizontal padding: 32 px at desktop; 20 px at tablet; 16 px at mobile.

Never use arbitrary per-page spacing values when a token fits.

### 3.5 Borders, radii and shadows

- Main panel border: 1 px `--jl-border`.
- Default radius: 6 px.
- Small control radius: 4 px.
- Larger panel radius: 8 px.
- Use square/low-radius treatments for tables and major editorial blocks.
- Shadows are rare. Use a restrained shadow only for menus, popovers and overlays that need elevation.
- Never rely on shadow to distinguish ordinary cards.

### 3.6 Iconography

Use Lucide icons consistently.

- Stroke icons, normally 1.75–2 px.
- Standard sizes: 16 px inline, 18 px controls/navigation, 20 px prominent actions.
- Keep icon labels where the meaning is not universally obvious.
- No emoji.
- No mixing outline, filled and 3D icon styles.

---

## 4. Application shell

### 4.1 Desktop layout

Target: 1440 px width.

- Persistent left navigation: 248 px.
- Main workspace: remaining width.
- Top header: 68–72 px high.
- Main content: max-width 1520 px, centered only when appropriate.
- Standard page padding: 32 px.
- Use a 12-column grid for complex pages.

The left sidebar is dark charcoal (`--jl-ink`). The content canvas is warm paper (`--jl-paper`).

### 4.2 Sidebar

Top:

- `JUDGELAB.` wordmark.
- Small environment indicator: `LOCAL` or configured workspace name.

Primary navigation, in this order:

1. Overview
2. Datasets
3. Models
4. Playground
5. Experiments
6. Annotation
7. Runs
8. Analytics

Bottom utility group:

- Settings
- Documentation / Help
- Current user or local workspace indicator

Rules:

- Active item: cobalt background or a clear cobalt edge marker, with high-contrast text.
- Hover state: subtle lighter charcoal background.
- Keep labels visible on desktop. Do not collapse to icons unless the user explicitly toggles compact mode.
- Sidebar state should persist during navigation.
- On mobile, use a drawer with an accessible menu button.

### 4.3 Top header

- Breadcrumbs or page context on the left.
- Workspace selector only if multiple workspaces are supported; otherwise show the current local workspace as static context.
- Global run status indicator only when there is an active run.
- Notifications/activity only if backed by actual persisted events.
- Profile control only if authentication exists. For local single-user mode, use a workspace/settings menu instead.

Do not show a fake avatar, fake notification count or fake active model status.

### 4.4 Main page header pattern

Every page should follow:

1. Breadcrumb or small context line.
2. Page title.
3. One-sentence description.
4. Primary action on the right where appropriate.
5. Content area.

Titles and descriptions must use consistent baselines and spacing across routes.

---

## 5. Navigation and page inventory

Implement these application routes:

| Route | Page |
|---|---|
| `/` | Overview dashboard |
| `/datasets` | Dataset Studio |
| `/datasets/[datasetId]` | Dataset detail and records |
| `/models` | Model registry and provider status |
| `/playground` | Model Playground |
| `/experiments` | Experiment list |
| `/experiments/new` | Experiment Builder |
| `/runs` | Runs list |
| `/runs/[runId]` | Run Monitor / run detail |
| `/runs/[runId]/analytics` | Evaluation Analytics |
| `/annotation` | Annotation queue |
| `/annotation/[sessionId]` | Blind Annotation Studio |
| `/evaluations/[evaluationId]` | Failure Inspector |
| `/settings` | Local settings and provider configuration guidance |

The sidebar may use `/experiments` and `/runs` as primary entries. Detail routes must preserve the same shell.

---

## 6. Page specifications

### 6.1 Overview dashboard — `/`

**Purpose:** Provide an honest, fast summary of evaluation activity and reliability.

Header:

- Title: `Evaluation, under scrutiny.`
- Description: `Monitor judge reliability, benchmark quality and experiment performance.`
- Primary action: `New experiment`.

Primary metrics:

- Total evaluations.
- Human–judge agreement.
- Cohen's Kappa.
- Position consistency or position flip rate.

Metric block requirements:

- Clear label.
- Large value with tabular numerals.
- Dataset/run scope.
- Time or comparison context.
- Optional delta only when a valid previous comparison exists.
- Tooltip/description explaining the metric.

Main chart:

- Human–judge agreement across runs or experiment versions.
- Clearly labelled axes, legend, date range and sample count.
- Do not connect unrelated runs as a continuous time series unless the x-axis is chronological.

Secondary content:

- Recent runs table.
- Bias overview: position, verbosity and source preference.
- Recent failures or unresolved items.

Data rules:

- No hardcoded performance values.
- Empty workspace must show an empty state with `Create your first run` and `Load sample data` actions only if those actions genuinely work.
- Any sample dataset/run must be clearly marked `DEMO DATA` and stored separately from real evaluation data.
- Never mix Track A and Track B into a single aggregate metric.

### 6.2 Dataset Studio — `/datasets`

**Purpose:** Inspect, validate and manage evaluation datasets.

Header:

- Title: `Datasets.`
- Description: `Build, inspect and version evaluation benchmarks.`
- Actions: `Import dataset`, `Validate`.

Dataset list/table columns:

- Dataset name.
- Track/source.
- Version or revision.
- Items/comparisons.
- Category coverage.
- Validation state.
- Last modified/imported.

Initial built-in datasets:

- Track A — Custom Technical Benchmark.
- Track B — MT-Bench Human Judgments.

Dataset detail panel:

- Dataset description and provenance.
- Schema version.
- Validation summary.
- Category distribution.
- Record count.
- Track B question/turn cluster information.
- Dataset revision/hash where available.

Record browser:

- Search by item/question ID.
- Filter by category, difficulty and validation state.
- Paginated record table.
- Expand a record to inspect question, expected answer points, critical errors and reference answer.

Critical leakage rule:

- Expected answer points, critical errors and reference answers are privileged dataset fields.
- They must not be exposed to the baseline judge through the dataset preview or judge request.
- A user may inspect them in Dataset Studio, but the backend must create a leakage-safe judge projection.

Import flow:

1. Select supported format (JSONL first; CSV only with an explicit column mapping step).
2. Upload file.
3. Validate schema and size.
4. Preview errors and warnings.
5. Confirm import.
6. Assign immutable dataset version/provenance.

Do not overwrite existing dataset versions. Importing the same file should be idempotent or produce an explicitly versioned duplicate.

### 6.3 Models — `/models`

**Purpose:** Inspect configured providers, models, role mappings and preflight compatibility.

Header:

- Title: `Models & providers.`
- Description: `Inspect configured inference providers and evaluation roles.`

Provider section:

- Provider name.
- Configured/not configured state.
- Required environment variable name, never its value.
- Provider base URL/documentation link from configuration.
- Preflight state and last checked time, if stored.

Model registry table:

- Config key.
- Provider.
- Model ID.
- Model family.
- Context/output capability fields available in current config.
- JSON mode support.
- Strict schema support.
- Configured role assignments.

Role assignments:

- `generator_a`
- `generator_b`
- `judge_a`
- `judge_b`
- `judge_c`

Actions:

- Inspect model.
- Run preflight.
- View model documentation.
- Edit role mapping only through validated configuration update flow.

Never expose API key values. Show only `Configured` / `Missing` derived from server environment availability.

A preflight call is a real provider request. Show a cost/quota warning and require explicit user action before running it.

### 6.4 Model Playground — `/playground`

**Purpose:** Test model prompts and compare provider output before creating a formal benchmark run.

Header:

- Title: `Model playground.`
- Description: `Test model behavior before committing to an evaluation run.`

Layout:

- Desktop: question/prompt composer at top, two balanced response columns below.
- Optional compact settings rail.
- Do not use chat bubbles.

Controls:

- Provider/model selector for side A and side B.
- System prompt.
- User prompt/question.
- Temperature.
- Maximum output tokens.
- Structured output toggle/schema only if provider/model supports it.
- Run comparison action.

Response panels:

- Model identity.
- Response text with proper markdown and code rendering.
- Prompt/completion tokens when returned.
- Latency.
- Finish reason where available.
- Request/error metadata in a disclosure panel.

Actions:

- Copy response.
- Compare side-by-side.
- Clear prompt.
- Save prompt as a reusable template only if template persistence is implemented.
- Create evaluation pair/run only after explicit user confirmation.

The playground must not silently create benchmark candidate records or contaminate official experiment results.

### 6.5 Experiments list — `/experiments`

**Purpose:** Browse experiment definitions and runs by experiment type.

Table/list columns:

- Experiment/run name.
- Experiment type.
- Dataset and version.
- Judge/model role.
- Status.
- Created time.
- Number of evaluated items.

Filters:

- Type.
- Status.
- Dataset.
- Date range.

Actions:

- Open run.
- Duplicate configuration.
- Create new experiment.

Do not describe a run as complete if required result/metric computation has not completed.

### 6.6 Experiment Builder — `/experiments/new`

**Purpose:** Configure and launch a reproducible evaluation run.

Use a clear stepped form, not a complicated node-based workflow editor.

Steps:

1. Dataset.
2. Generator models.
3. Judge model(s).
4. Experiment type and condition.
5. Rubric/prompt versions.
6. Execution and budget.
7. Review and launch.

Experiment types must map to existing supported engine behavior:

- Candidate generation.
- Baseline judge evaluation.
- Position-bias audit.
- Verbosity/length audit.
- Self-preference/source attribution audit.
- Repeatability audit.
- Reasoning/reference ablation.
- Combined mitigation.
- Analysis and report generation.

Controls:

- Dataset selector with track clearly visible.
- Dataset version/revision.
- Model role selectors backed by configuration.
- Sample limit.
- Temperature and output cap only where configurable.
- Prompt/rubric version selector.
- Cache policy.
- Repeat count for repeatability.
- Verbosity mode for length experiments.
- Judge selection and `all_judges` where supported.
- Token/request/spend budget.
- Dry-run/review option.

Before launch, show an execution summary:

- Number of items.
- Number of expected provider calls (estimate).
- Selected models.
- Conditions/orders/repeats.
- Cache behavior.
- Estimated cost if provider pricing is known; otherwise show `Cost estimate unavailable`.
- Dataset leakage scope.

Require confirmation for live provider calls.

### 6.7 Blind Annotation Studio — `/annotation` and `/annotation/[sessionId]`

**Purpose:** Collect independent human labels without revealing generator identities.

Queue page:

- Run/dataset selection.
- Items awaiting annotation.
- Progress counts.
- Re-grade queue separate from first-pass annotation.
- Clear indication whether a queue is initial grading or re-grade.

Annotation page:

- Question ID may be visible if it does not reveal model identity.
- Question text in a prominent paper surface.
- Two equal answer columns labelled `OPTION 1` and `OPTION 2`.
- Render markdown, tables and code safely.
- Keep answer source/model labels and canonical A/B mapping hidden.
- Three criteria, each 0/1/2: Correctness, Completeness, Clarity.
- Short justification required.
- Optional `I cannot judge this item` only if a formally defined abstention state is added to the research schema. Do not silently map it to TIE.
- Save and next.
- Previous item only if editing is allowed; if an annotation is already committed, create a correction/version record rather than overwriting immutable data.

Privacy invariant:

- The API response to the browser must not contain `identity_mapping`, generator role, model key or canonical response identity.
- The backend stores presentation order and identity mapping in a server-side annotation session.
- Only after submission does the backend map the human winner to canonical A/B/TIE and call the existing annotation persistence logic.
- Do not serialize `BlindPair` directly because it contains `identity_mapping`.

UX requirements:

- Large readable answer column width.
- Avoid sticky controls covering the answers.
- Keyboard shortcuts must be documented and must not trigger while typing in text fields.
- Confirm navigation if an unsaved annotation exists.
- Show a clear saved state only after the API confirms persistence.
- On API failure preserve form state and allow retry.

### 6.8 Run Monitor — `/runs` and `/runs/[runId]`

**Purpose:** Track long-running model and experiment work.

Runs list:

- Run ID.
- Type/experiment.
- Dataset.
- State.
- Progress if denominator is known.
- Created/completed timestamps.
- Total tokens and cost-known state.

Run detail:

- Run overview.
- Stage timeline: validation, generation, judging, analysis, report.
- Progress counts with numerator/denominator.
- Successful/failed/retried calls.
- Model/role breakdown.
- Token usage and cost-known state.
- Latest structured events/logs.
- Links to analytics and failure inspection.

Controls:

- Cancel is available only if cooperative cancellation is implemented.
- Pause/resume is available only if durable checkpoint-aware pause/resume is implemented.
- Hide or disable unsupported actions with an explicit explanation; never present fake controls.

Use Server-Sent Events for live progress if implemented. Reconnect safely after tab refresh and use a snapshot endpoint to recover current state.

### 6.9 Evaluation Analytics — `/runs/[runId]/analytics`

**Purpose:** Present scientifically interpretable results.

Header:

- Run ID and dataset track.
- Run configuration summary.
- Export report action.

Primary metrics:

- Raw human–judge agreement.
- Cohen's Kappa.
- Confidence interval.
- Position consistency / reversal rate.
- Verbosity sensitivity.
- Source preference gap.
- JSON/Pydantic first-pass validity.
- Latency and cost.

Required chart groups:

1. Agreement by judge/model.
2. Agreement by dataset category/difficulty where data allows.
3. Position order-1 vs order-2 outcomes.
4. Identity-level reversal transitions (winner flip, winner-to-TIE, TIE-to-winner, both TIE).
5. Verbosity transformation outcomes for each mode.
6. Source-blind and source-attributed results.
7. Mitigation comparison.
8. Reliability versus latency/cost trade-off.

Every chart needs:

- Title.
- Plain-language subtitle or metric definition.
- X/Y axis labels where applicable.
- Legend where needed.
- Sample size.
- Confidence interval where supported.
- Empty and insufficient-data states.

Keep Track A and Track B visually and statistically separate. A report may compare them side by side, but must not combine them into one pooled score.

Do not use a pie/donut chart for metrics that are better represented by a bar, dot plot or table.

### 6.10 Failure Inspector — `/evaluations/[evaluationId]`

**Purpose:** Investigate one judge decision and the surrounding evidence.

Sections:

- Evaluation ID, run ID, item ID.
- Judge role/model and condition.
- Canonical human verdict and judge verdict.
- Displayed answer order.
- Original response identities, shown only in privileged investigation context after blind annotation is closed.
- Scores for both responses.
- Deterministic application-derived winner.
- Judge-proposed winner (separate field).
- Justification/evidence.
- Raw JSON validity and Pydantic validity.
- Repair attempted/succeeded.
- Raw response disclosure.
- Provider call latency, tokens, retries, status and error.
- Related position-swapped evaluation, if available.

The page must distinguish:

- Judge proposal.
- Application-derived verdict.
- Human annotation.
- Mitigation/alternate-condition verdict.

Never label the judge's proposed winner as the official result when the Python rubric derivation differs.

### 6.11 Settings — `/settings`

Initial local-first settings:

- Active database location (read-only path display).
- Provider configuration status.
- Model configuration file path.
- API credential availability (`Configured` / `Missing` only).
- Links/instructions for environment setup.
- Data directory and result directory.
- Build/version information.

Do not display secret values. Do not implement secret write/update unless a secure encrypted secret store is designed and approved.

---

## 7. Reusable component system

Build shared components before page-specific one-offs.

### 7.1 Layout components

- `AppShell`
- `Sidebar`
- `SidebarGroup`
- `Topbar`
- `Breadcrumbs`
- `PageHeader`
- `PageContainer`
- `SectionHeader`
- `SplitPane`
- `ResponsiveDataRegion`

### 7.2 Data components

- `MetricBlock`
- `MetricDelta`
- `DataTable`
- `FilterBar`
- `SearchInput`
- `StatusBadge`
- `ConfidenceInterval`
- `EmptyState`
- `ChartFrame`
- `ChartTooltip`
- `CodeBlock`
- `JsonViewer`
- `LogViewer`
- `Pagination`

### 7.3 Workflow components

- `ExperimentStepper`
- `ModelSelector`
- `ProviderBadge`
- `RubricScoreSelector`
- `BlindAnswerPanel`
- `AnnotationProgress`
- `RunStageTimeline`
- `RunProgress`
- `BudgetSummary`
- `ConfirmActionDialog`
- `UnsavedChangesDialog`

### 7.4 Feedback components

- `Toast`
- `InlineError`
- `LoadingSkeleton`
- `RetryPanel`
- `ConnectionState`
- `JobStateBanner`

All components must use design tokens. Avoid duplicated one-off variants.

---

## 8. Interaction and state design

### 8.1 Button hierarchy

- Primary: cobalt fill, white text.
- Secondary: paper/transparent surface with ink border.
- Tertiary: text/ghost control.
- Destructive: danger text/fill only for destructive actions.

Use one primary action per visual region. Do not make every action cobalt.

### 8.2 Form behavior

- Persistent labels above fields.
- Inline validation near the field.
- Preserve entered values after server errors.
- Use explicit units for numeric settings.
- Disable submit only when appropriate; show why.
- Confirm high-cost or destructive actions.

### 8.3 Loading behavior

- Skeletons for initial content load.
- Progress indicators for known background work.
- Indeterminate progress when total work is unknown.
- Do not animate fake progress.
- Keep last known run snapshot visible during brief refresh failures, with a stale-data indicator.

### 8.4 Empty states

Every page must have designed empty, loading, error and populated states.

An empty state includes:

- What is missing.
- Why it matters.
- The next valid action.

Do not place fake sample metrics in an empty real workspace.

### 8.5 Error handling

- Inline field errors for validation.
- Page-level error panel for load failures.
- Toast for short-lived action feedback.
- Persistent run failure details on the run page.
- Retry only when retry is safe and idempotent.

### 8.6 Motion

- Use short, restrained transitions (roughly 120–180 ms for hover/focus; 160–220 ms for panel transitions).
- Respect `prefers-reduced-motion`.
- No bouncing, pulsing or decorative perpetual motion.
- Progress animation must reflect actual event updates.

---

## 9. Responsive behavior

### Desktop: ≥1280 px

- Full sidebar.
- Wide tables and two-column answer panels.
- Experiment configuration can use two-column sections.

### Laptop/tablet landscape: 1024–1279 px

- Sidebar may become narrower while retaining labels where feasible.
- Reduce main content gutters to 24 px.
- Tables may scroll horizontally inside their own region.
- Keep answer panels side-by-side if readable.

### Tablet portrait: 768–1023 px

- Sidebar becomes drawer or collapsible rail.
- Two-column panels may stack when content width is insufficient.
- Filters may wrap into rows.
- Do not shrink text below readable sizes to preserve a desktop layout.

### Mobile: ≤767 px

- Single-column content.
- Navigation drawer.
- Data tables become stacked records or intentional horizontal scroll regions.
- Annotation answers become sequential panels or a switchable segmented view; both options remain clearly labelled.
- Fixed action bars must not cover content or keyboard focus.
- Charts become scrollable or simplified with an accessible data table.

Mobile is not the primary research workflow, but core viewing, annotation and run inspection must remain usable.

---

## 10. Accessibility requirements

- WCAG 2.2 AA target for core interface.
- Full keyboard navigation.
- Visible focus state.
- Semantic landmarks and heading order.
- Labels for every form input.
- Screen-reader names for icon-only buttons.
- Accessible dialogs and focus trapping.
- Status communicated with text/icon, not color alone.
- Charts accompanied by an accessible summary or data table.
- Do not use color combinations that fail contrast.
- Respect reduced motion.
- Keyboard shortcuts must not hijack typing in inputs, textareas or editors.

---

## 11. Design implementation rules

1. Define tokens centrally before building pages.
2. Build AppShell and shared primitives first.
3. Build the Overview page as the visual calibration reference.
4. Validate annotation and analytics layouts before expanding to all routes.
5. Use actual API response types; do not design permanent UI against invented shapes.
6. Every visible control must have a defined action in `FUNCTIONAL_SPEC.md`.
7. Any unsupported control must be hidden or visibly disabled with an explanation.
8. Use real empty states when no data exists.
9. Use a clearly watermarked demo mode only for synthetic showcase records.
10. Screenshot comparisons must check spacing, hierarchy and typography—not only color.
11. Do not add new colors, fonts, radii or spacing values without updating the token system.
12. Do not rewrite backend logic to accommodate a visual-only preference.

---

## 12. Reference-image handling

Generated visual references may be supplied later. They are optional and must not block implementation.

If references are supplied:

- Store them under `docs/web/references/` or another agreed documentation-only directory.
- Inspect all supplied references before implementation.
- Map each reference to its page route.
- Treat them as visual guidance for composition and hierarchy.
- Do not use screenshots as production UI backgrounds or image assets.
- Do not transcribe illegible screenshot text as authoritative product copy.
- The written token and functionality specifications in these documents remain authoritative for behavior and semantics.

If no references are supplied, implement from this design system and page specifications. Do not invent a different visual identity.

---

## 13. Definition of visual completion

A page is visually complete only when:

- It uses the shared AppShell.
- Tokens and typography match this document.
- Populated, loading, empty and error states exist.
- Responsive layouts have been checked.
- Keyboard focus and accessible labels work.
- No fake data is presented as real.
- All visible actions map to defined behavior.
- The page has been reviewed at 1440 px, 1024 px and 390 px widths.
- Design QA checklist passes.
