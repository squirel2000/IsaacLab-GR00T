# Adapter contract

Implement Adapter in studio/adapter.py and register its factory in adapters/__init__.py.
Return the model types in model.py. Stage ids are adapter-owned. Use stable task,
document and run ids. Document paths are repository-relative. Preview checks must
use proposed content in temporary files, including any companion files needed by
the checker. Return explicit evidence paths and unknown status when evidence is
unavailable. Unsupported operations raise NotSupported, with an empty runs list
when the adapter has no run support. Live adapters return ordered events with
monotonic sequence numbers and snapshots of run progress.

## RoboDojo paper mapping

Paths below refer to the main checkout's engines/bench/RoboDojo (RD) and
agents/robodojo-evalbot (EB). The adapter interface needs no change for this mapping.
Implementation would need a checked-out engine and approved evaluation execution.

| Method | Mapping |
|---|---|
| capabilities | RD/README.md describes eval-only scope; checks and results, launch only with approved evaluation. |
| list_tasks | RD/README.md lists task/RoboDojo/ as task logic and YAML; enumerate task configurations. RD/eval_result/RoboDojo/_summary.md lists task names and seed columns. |
| stages | Define configure, evaluate, report from EB/README.md evaluation workflow. |
| stage_states | Read completion cells in RD/eval_result/RoboDojo/_summary.md and per-run results. Missing cells remain unknown. |
| documents | RD/env_cfg/arx_x5.yml and env_cfg/sim/sim_config.yml, task YAML and policy deploy.yml named by RD/README.md. Shared configs require explicit ownership review. |
| check | RD/README.md mentions asset/config validation. Gap: exact offline validation command and checks for proposed text need investigation. |
| results | EB/README.md specifies per-eval _result.json, plus RD/eval_result/RoboDojo/_summary.md with seed scores and success rates. Map counts when available; leave missing gates and bounds unset. |
| runs | EB/harness/run_eval.sh wraps the evaluation process; track wrapper process ids and output directories. Gap: existing runs lack a Studio run ledger. |
| run_events | RD/eval_result/RoboDojo/_summary.md progress counts completed task-seed cells (126 total). Gap: live episode signal needs verification; poll result artifacts until a reliable signal is found. |
| launch | EB/README.md documents bash agents/robodojo-evalbot/harness/run_eval.sh eval --policy-dir XPolicyLab/policy/GR00T_N17 --task stack_bowls --ckpt NAME --policy-env gr00t-n17-xpl --eval-env RoboDojo --eval-num 1. Requires human approval and GPU budget. |
| stop | EB/harness/run_eval.sh execs conda run and scripts/robodojo.sh. Gap: safe process-group shutdown of policy server and simulator needs verification. |

No engine files are edited or evaluation jobs launched by this MVP.

Adapters advertising `Capabilities.readiness` implement `readiness(task_id)`, returning a
Readiness report with ordered sections, required and confirm counts, and items with
paths, messages, reasons and actions. A gate is ready when no required or confirm
items remain. Use the `locked` stage status for its blocked successor. Optional
`StageDef.short_title` and `StageDef.group` control the lifecycle rail.

| Method | RoboDojo mapping |
|---|---|
| readiness | Validate task/environment and policy configuration before evaluate; list missing values and assumptions requiring confirmation. |

### Episode capability

When `Capabilities.episodes` is true, implement `list_episodes(task_id, query)`
(text, task, outcome, limit and offset), `get_episode(task_id, ep_id)`, and
`media_path(task_id, ep_id, media_id)`. Declare allowed media directories with
`media_roots()`. The service resolves paths and refuses escapes. The episode
payload includes camera ids, aligned state/action samples (at most 400 per
signal, with stride), tiers with source and boundaries, graph events and metadata.
The MCP interface provides list/detail only.

| Adapter mapping | Episode source |
|---|---|
| RoboDojo | Evaluation rollouts, camera streams, policy observations/actions and annotated or recorded events |

Adapters with episode support expose `has_episodes(task_id)` for task-specific
navigation. The default checks the episode catalog with a limit of one and keeps
navigation available on catalog errors. Adapters with costly catalogs should
override `has_episodes` with a cheap task-specific availability check.
Episode summaries may include `task_short` for compact list labels.
The core HTTP media path handles codec probing and caching after validating
the adapter-provided source path.

Adapters may implement `stage_readiness(task_id, stage_id)` to expose a stage
gate. S0 delegates to readiness by default. `generate_stage` optionally returns
a document reference and proposed text for human approval.
When the document exists, `generate_stage` returns its refreshed text and the
service records an ordinary edit proposal. An optional third item lists the human
answers that the new text replaces; the proposal note names them. A stage readiness report may list
`stale` item ids; the page then offers to update the inputs.

`signoff_stages(task_id)` lists the stages that a person judges. The service then
owns their status: waiting, passed after a sign-off with evidence files, locked
while an earlier stage is not passed.

## Analysis capability

Adapters may implement `analysis(task_id, stage_id, item=None)` returning an
`AnalysisView`. Unsupported stages raise `NotSupported`; `analysis_stages(task_id)`
lists the supported ones so that the page does not request the others. Items identify
selectable records; blocks describe text, key/value rows, tables, images,
graphs, distributions, motion paths, checklists and flows. Each block carries
repository-relative source files and field paths, or an explicit no-data state.
Labels may be strings or bilingual mappings. Auditor-only evidence is marked
with `audience: auditor`. Missing evidence must never be treated as a pass.
Provide image paths through `analysis_media_path` only for returned media IDs
within declared analysis media roots (`analysis_media_roots(task_id, stage_id=None)`, defaulting to
`media_roots()`). The service caches NPZ RGB frames as JPEG.

### Rehearsal, diagnosis and admission

Additional analysis blocks are matrix (columns and rows of count cells), items
(directions with author and source), signatures (groups of seeds), trace (ordered
node outcomes), intervals (observed counts and Wilson bounds) and axes (effect,
p-value and tercile rates). Packing prose judgments live in
`studio/adapters/packing_notes.yaml`, with the originating PLAN heading in src.

Setup analysis may expose S0 and S1 using the same AnalysisView API. New
generic blocks are drawing (world-coordinate shapes, bounds, axes and scale),
ranges (limits and measured bands), timeline (labelled lanes, segments, points
and reference lines), media_cards (captioned stills, rows and lists), and check
(recorded state, readout, method, pass condition and lesson). A figure's group
can identify its parent check. An adapter may return a (video path, seconds)
pair from analysis_media_path to request a cached still; image paths remain
supported. Setup figures are input summaries and do not imply a check result.

An image block or a media card may carry an `overlay`, drawn over the image by
the page: `size` (image pixels), `crop` (x, y, width, height, or null), `layers`
(id, label, tone `overlay1` to `overlay4`), `shapes` (layer, points, style
`solid`, `dashed` or `open`) and `labels` (layer, at, text). Points are image
pixels. The reader can hide a layer, the labels or the crop.

### Demo annotation and physical values

Adapters may implement `annotation_source(task_id, episode_id=None)`. Return a
demo descriptor (episode IDs, fps, frame count and episode media IDs), finite
signal samples, drafted phases and steps with increasing end frames, named
anchors, a metric catalogue with comparison operator, limit, unit, signal
event and aligned episode IDs/values, plus uncovered-claim keywords and source
paths. The demo supplies `used_for` for the card. Draft phases carry
`timeout_s` (positive seconds or null), and `durations` maps source phase IDs
to per-episode seconds or null, aligned with the metric episode IDs.
Use null for an unmeasurable metric. The service stores edited annotations
in the Studio state directory and only the HTTP confirmation route can confirm
a phase.

`physical_values(task_id)` returns groups of quantity rows with id, label,
card field path, current card value, simulator value and unit, source, note,
real value and measurement guidance, and comparison state. Missing reads carry
their reason. `real_parts` declares the number of real measurement components
independently of simulator availability. An optional `dr` descriptor supplies
`param`, `dist`, `perturbs_pose` and `remove_not_randomized_prefix` for a
randomization range proposal. The default adapter methods raise NotSupported.
A row may set `entry` (`unit`, `scale`) when people type the measurement in
another unit than the card stores, for example grams for a mass in kilograms.

Names shown to people may differ from the identifiers in the data. Episode
tiers, segments, signal groups and cameras accept `display_label`, tiers accept
`display_source`, and segments accept `display_slots`, each a string or an
`{en, zh}` mapping. `label`, `source` and `slots` keep the recorded values.
