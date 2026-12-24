# Skill Studio v2 design spec

The reference mockup is `mockup_v2.html` in this folder. Open it through a local HTTP server, because it fetches `assets/ep0.json`.
The screens are selected by hash, and the theme and language by query:

| Screen | URL |
|---|---|
| S0 Intake, Phases section | `mockup_v2.html#intake` |
| S0 Intake, Sensors section with help | `mockup_v2.html#sensors` |
| All tasks overview, live run | `mockup_v2.html#overview` |
| Episode viewer | `mockup_v2.html#episode` |
| S7 Admit with the proposal drawer | `mockup_v2.html#admit` |
| Light theme or Traditional Chinese | append `?theme=light` or `?lang=zh` before the `#` |

Review screenshots (`*.png` in this folder) are not committed; open the mockup HTML instead. The small JPEGs in `assets/` are committed because the mockups display them.
When the implementation and this file disagree, this file wins. The mockup wins on anything this file does not cover.

## 1. Principles

- **One hue per phase, everywhere.** A task's phases take `--ph1` … `--ph5` in order. That colour appears in:
  - the Intake phase band and the phase rows;
  - the episode timeline and the strip-chart backgrounds;
  - the dots in the run log.

  Status colours are never used for phases.
- **Status is a word plus an icon plus a colour, never colour alone.** There are six states:

  | State | Icon | Colour |
  |---|---|---|
  | `pass` | check-circle | `--pass` |
  | `human` (needs you) | hand | `--human` |
  | `fail` | x-circle | `--fail` |
  | `run` | loader | `--run` |
  | `none` (no evidence) | dashed circle | `--none`, dashed border |
  | `locked` | lock | `--ink3`, dashed border |

- **The accent marks only two things:** the current selection and the primary action. There is one primary button per view.
- **Panels scroll; the page does not.** The app fills the viewport. The left list, the main column and the inspector each scroll on their own.
- **Data from task files stays in its original language.** YAML keys, values, evidence strings and task names come from the files. Only interface text is translated.

## 2. Tokens

The `:root[data-theme=dark]` and `:root[data-theme=light]` blocks in the mockup are the token source. Copy them as they are.

- **Dark is the default.**
- **Colour roles:**
  - surfaces: `--ground`, `--panel`, `--raised`, `--sunk`;
  - rules: `--line`, `--line2`;
  - ink: `--ink`, `--ink2`, `--ink3`;
  - accent: `--accent`, `--accent-ink`, `--accent-soft`;
  - status: the six states above, each with a `-soft` tint;
  - phases: `--ph1`…`--ph5`;
  - plots: `--plot-state`, `--plot-action`.
- **No other colour literals.** Components may not use colour literals outside these blocks. The one exception is `#fff` and `#0e1216` for text on the phase band.
- **Type:**
  - Sans: `"IBM Plex Sans", "Noto Sans TC", "Noto Sans CJK TC", system-ui, sans-serif`.
  - Mono: `"IBM Plex Mono", "Noto Sans Mono CJK TC", ui-monospace, monospace`.
  - No web-font download and no CDN. Local fonts are used when installed.
- **Sizes (px):**

  | Use | Size |
  |---|---|
  | Body | 14 |
  | Small text | 12.5 |
  | Labels | 12 |
  | Smallest, slot captions only | 11 |
  | Section titles | 14.5 |
  | Screen titles | 24 |

  Numbers in tables use `tabular-nums`.
- **Mono is for code only:** YAML paths, keys, file names, ids and numeric readouts. It is never used for prose labels.
- **Radii:** 6 (inputs), 8 (buttons), 10 (cards inside cards), 14 (cards).
- **Spacing:**
  - 4 / 8 / 12 / 16 / 20 / 22 px;
  - main column padding: 20 px top, 22 px sides;
  - card header: 12 × 16 px.
- **Icons:**
  - inline SVG, 24 × 24 viewBox, stroke `currentColor`, width 1.75, round caps and joins;
  - display sizes 18 / 15 / 20 px;
  - the set is the `IC` object in the mockup, kept in one module (`web/icons.js`);
  - no icon font and no external icon package.

## 3. Shell

```
┌────────────┬──────────────────────────────────────────────────────────────┐
│ sidebar    │ top bar: breadcrumb · search · EN|中文 · theme · proposals · avatar │
│ 228 px     ├──────────────────────────────────────────────────────────────┤
│ brand      │ lifecycle rail (task screens only): groups A–D, 9 stations    │
│ nav (6)    ├───────────────────────────────────────┬──────────────────────┤
│ adapter    │ main column (scrolls)                 │ inspector (scrolls)  │
│ card       │                                       │ 392 px               │
└────────────┴───────────────────────────────────────┴──────────────────────┘
```

- **Sidebar nav:** Overview, Lifecycle, Episodes, Runs, Proposals (with a count badge), Registry.
  - Items the adapter does not support are hidden.
  - The adapter card at the bottom shows the adapter title, a one-line description and the connection state.
- **Top bar:**
  - The breadcrumb reads adapter, then task, then stage. Stage titles are translated.
  - The language toggle is a segmented control. The theme toggle is an icon button.
  - Both choices are kept in `localStorage`. `?theme=` and `?lang=` override them.
- **Lifecycle rail:**
  - The stages come from the adapter. They are grouped only when the adapter gives groups; the skillkit groups are A Define S0–S1, B Build S2–S4, C Verify S5–S7 and D Distill S8.
  - Each station shows an icon tile, the stage id in `--ink3`, a short title and a status line.
  - The current station has an accent ring.
  - A station after an unpassed gate shows `locked`.

## 4. Scrolling and auto-scroll

When a screen opens, each scroll container brings its current item into view with `scrollIntoView({block: 'nearest'})`:

| Container | Current item |
|---|---|
| Intake main column | the first blocking item |
| Inspector | the first blocking question |
| Overview table | the running task row |
| Episode list | the selected episode |
| Run log | the newest line, while Follow is on |
| Proposals | the newest pending proposal |

Two rules control what happens after that:

- **Follow:**
  - Live logs have a Follow switch.
  - Scrolling up turns Follow off and shows a "Back to live" pill.
  - Clicking the pill scrolls to the end and turns Follow back on.
- **Jump:**
  - Screens with blocking items show a sticky pill at the bottom of the main column: "Next item to fill, n / N", with up and down controls.
  - The pill cycles through blocking items. When a collapsed section holds the target, the section opens first.

Long sections are collapsed by default. A section opens when it holds the current item. Each collapsed row shows its counts (required, to confirm, steps). The inspector question list shows the first five blocking items, then "Show all".

## 5. S0 Intake: readiness gate

The gate is generic. The adapter supplies readiness sections, and Studio renders them.

- **Gate banner:**
  - Shown above the content: a lock tile, "S1 Preflight stays locked", the counts of required and to-confirm items, the rule sentence, and a muted "0 errors, 0 warnings" pill.
  - When everything is filled, the banner turns `pass` and reads "Ready for S1".
- **Section tiles:**
  - One row, seven tiles: Robot, Sensors, Objects, Flow, Phases, Success, Budget.
  - Each tile shows an icon, a name, a lock-icon count of required items and a hand-icon count of items to confirm. A tile with neither shows a check and "Done".
  - The selected tile has an accent ring. Clicking a tile shows that section.
- **Continue to S1:** a primary button, disabled while any required item or item to confirm remains. Its tooltip explains why.
- **Blocking items:**
  - Shown with an amber left edge (`box-shadow: inset 3px 0 0 var(--human)`).
  - Each item shows its YAML path, why it matters (which later stage breaks without it) and one action. Actions are Answer, Read from USD, Accept or Change, or Propose.
- **Inline help card:**
  - Shown under a gap in the main column, on an accent-soft background.
  - It holds a title, why the item matters, an example in mono and a "Suggest from demo" button. The button drafts a proposal and never writes.
- **Sensors section:**
  - A table with the columns channel, device, real stream, sim counterpart and status.
  - A missing device shows model chips (for example RealSense D405, RealSense D435i, Other…), none preselected.
  - The inspector Help tab explains the choice with a short comparison table. For the wrist camera: depth range, IMU, and whether depth is valid at the pre-grasp distance.
  - It also shows the sim-side consequence, as a warning box, and a source note.
- **Robot section:** the rows are USD, URDF, joint limits and pose constraints.
  - URDF is optional when the USD carries limits.
  - Joint limits have a "Read from USD" action.
  - Pose constraints are marked `derived`: they are computed at S4 from the limits, not typed in.

## 6. Phases and steps

- Each phase row shows a colour stripe, the name, the intent, count pills and a chevron.
- An open phase shows the **Steps** block first, then the field table.
- A step is one row:
  - its id (mono);
  - three slots: **effector**, **action** and **object**. Each slot has a caption above its value; a missing slot shows a dashed amber border and "fill in";
  - the end condition, with the caption "ends when";
  - the source (mono, amber when suggested);
  - one action.
- Example step:

  | Field | Value |
  |---|---|
  | id | `pinch.close` |
  | effector | R thumb + index |
  | action | close on |
  | object | m2_pouch edge |
  | ends when | closure plateau |
  | source | `demo_glove` |

- Field rows have the grid columns field, value, source and confidence, evidence, action.
  - A suggested row is tinted `--human-soft`.
  - An edited, unproposed row is tinted `--accent-soft`, with an inline input, the old value struck through and a Propose button.
- The confidence meter is three 14 × 4 px bars.

## 7. Overview, runs, results, proposals

- **Overview table:** task (icon tile and name), checkpoint (mono, no wrap), lifecycle, success with its 95% interval, then k/n.
  - Lifecycle is nine 20 px status tiles with gaps between the stage groups.
  - The running row is tinted accent-soft and shows a thin progress bar.
  - A legend sits under the table.
  - A "Waiting on you" card lists each task with a `human` stage: stage, one-line reason and an Open button.
- **Wilson bar:**
  - parts: a 2 px track, the interval as a 10 px rounded band at 32% of the status colour, a 14 px point with a 3 px panel ring, and the gate as a dashed vertical line;
  - an optional zoom origin `d0`;
  - sweep and budget rows are neutral; gate rows are coloured by `lower bound ≥ gate`.
- **Live run panel:**
  - header: a dot, "Live run", a Follow switch, a subtitle, and a phase band where finished phases are solid and the rest at 35% opacity;
  - log rows: time (mono), phase dot, message with bold verbs.
- **Proposal drawer:**
  - 560 px wide, on the right, over a scrim.
  - Content, top to bottom:
    1. the author block (an AI tile for `llm:*`);
    2. the note;
    3. the unified diff, with line numbers, wrapped lines, removed lines in red tint and added lines in green tint;
    4. "Check after applying" as three numbers, with the delta of open questions;
    5. an amber "Check this" box for risky edits.
  - Footer: "as <name>", Reject (ghost, red text) and **Approve and write** (primary).

## 8. Episode viewer (TASK-006)

The viewer has three columns: the episode list (252 px), the main column and the inspector (316 px).

- **Main column:**
  - Header: episode id and seed, the task string, a status pill and a file button.
  - Cameras: one large camera beside two small ones. Labels sit on dark glass chips; a timecode sits bottom right.
  - Transport: step back, play, step forward, frame and time readout, speed segment.
  - "Now" box: the current phase and step, as effector, action and object slots.
  - One card with a shared x-axis. Label column 84 px, value column 52 px.
    - Timeline, two tiers: phases (34 px band) and steps (24 px band). The current step is outlined. Graph events are ticks on top.
    - Then one strip chart per signal: state solid, action dashed, phase tint behind, playhead line, and the value at the playhead.
- **Inspector:** a values table (state, action, Δ), the graph events (the current one highlighted) and the episode metadata.

## 9. Language

- **English is the default.** The other language is Traditional Chinese, `lang="zh-Hant"`.
- All interface strings live in one dictionary module (`web/i18n.js`), with the keys `en` and `zh`, and both have the same keys.
- Stage short titles:

  | Stage | English | 中文 |
  |---|---|---|
  | S0 | Intake | 接收 |
  | S1 | Preflight | 預檢 |
  | S2 | Ground | 落地 |
  | S3 | Compose | 組裝 |
  | S4 | CPU check | CPU 檢查 |
  | S5 | Rehearse | 預演 |
  | S6 | Diagnose | 診斷 |
  | S7 | Admit | 准入 |
  | S8 | Register | 登錄 |

- The full stage titles from `lifecycle.md` stay available as tooltips.

## 10. States to cover

For every panel the implementation covers four states:

- **loading**: a skeleton line;
- **empty**: one sentence saying what to do;
- **error**: what failed and the next step;
- **not supported**: the panel is hidden, never shown as a broken panel.

Keyboard focus is visible as a 2 px accent outline. Motion is limited to the drawer slide and the spinner, and is off under `prefers-reduced-motion`.

## 11. v3: analysis views for S0–S7 and the comment drawer (approved 2026-12-22)

Mockup: `mockup_v3.html` (built by `build_mockup_v3.py` from `mockup_v3.src.html`, the v2 tokens and real Packing
data). Every number in the mockup comes from a Packing file named in the source chips at the
top of each view. S2–S4 are built (TASK-010); S5–S7, the drawer and the S0/S1 drawings are not.

### 11.1 One view per stage

| Stage | What the view answers | Blocks | Packing source |
|---|---|---|---|
| S2 Ground | What does each library skill do, and what was measured? | skill list; job text; schematic from the Flow steps; camera frame at the skill's decision node; verified tolerance; common failures; evidence runs; capability measurement | `registry/registry.json`, `registry/cards/*.md`, `commons/capability/`, `run/episodes/*_cam/NN_<node>.npz` |
| S3 Compose | Which node runs after which outcome, and how often did each edge run? | graph with outcome-labelled edges, recovery nodes in amber, edge width = traversals in the selected round; node panel (components, outcomes, inputs, wrong decisions); static checks | `registry/graph_*.json`, round `analysis.json` paths, `check_graph()` |
| S4 CPU check | Did the check reproduce the last failure before clearing the new design? | check list; failure → reproduced → designs → verdict strip; per-design distribution with the failure threshold; per-seed reproduction table; link to the failure clip if one was recorded | `failure_analysis/*_check.py` docstrings, `*_check.json` |
| S5 Rehearse | Where does the skill work, does every recovery edge recover, which directions were found? | sweep axes (effect, p, success by tercile); fault-injection matrix (fault × object); list of directions with proposer, evidence and status | `sweep.json` / tolerance `analysis.json`, `faults*.json`, round `analysis.json`, `PLAN.md` |
| S6 Diagnose | Why did each failure happen, and what one change follows? | round stats; failure signature groups with seeds and root phase; per group: camera frames, node trace, simulator values (auditor only, marked), judgment, one change, next-round result | round `analysis.json` / `SUMMARY.md`, `report/figs/`, `*_cam` frames |
| S7 Admit | Is the version admitted, and which admission checks are still open? | runs with observed rate, Wilson 95 % interval and gate; checklist (fresh seeds, frozen code, DR on, N-world paired check, every decision right, sensor-noise replay, channel ablation, paired regression); evidence on a failed seed | registry `evidence[]`, `pouch_admission*/`, `infra_multiworld/.../compare.json` |

Rules for all six views:

- A check that has no data is shown as "not run", never hidden and never shown as passed.
- Simulator truth (`_diag`, GT) appears only in a marked "auditor only" note; skill code never reads it.
- Packing's own step names differ from the lifecycle (its "S8 admission" is lifecycle S7). The adapter maps them; the
  core only knows S0–S8.

### 11.2 Adapter contract (generic core)

The core calls one new adapter method, `analysis(task_id, stage) -> AnalysisView`, and renders typed blocks:
`text`, `kv`, `table`, `image` (frame + caption + tag), `graph` (nodes, edges, outcome, counts), `distribution`
(rows of values + threshold), `matrix`, `items` (directions, signature groups), `checklist` (passed / open / not run).
Each block carries `source: [{file, path?}]`. An adapter that has nothing for a stage returns `NotSupported`; the view
is then hidden (§10). Images from `npz` frames go through the existing `MediaCache` (PNG/JPEG). Toybench gets a
minimal implementation for the isolation tests.

### 11.3 Comment drawer and AI hand-off

- A thread is anchored to a stage plus an item (skill, node, check, seed, round). Threads persist in the Studio state
  directory (`comments.jsonl`), like proposals.
- Two kinds: **comment** (free text) and **direction** (decision D7, proposed): one sentence of guidance. A
  direction that contains an amount with a unit, coordinates or a simulator-only value is held back with the reason;
  the agent chooses amounts and checks them offline.
- Hand-off is pull, not push: Studio never launches an agent. New MCP tools `list_comments(status)`,
  `reply_comment(id, text, proposal_id?)` and `resolve_comment(id)` let a Claude session that has the Studio MCP
  server pick up open threads and answer with a proposal. "Codex" means: the Orchestrator turns the thread into a
  `triage --add` finding for the next dual-agent fix round. Changes still go through proposals that a human applies.
- The drawer shows who picked a thread up, the linked proposal, and the result once applied.

### 11.4 S0 and S1 as drawings (approved 2026-12-22, not built)

The gate, the section tiles and the inline answers of §5 stay. The views add drawings computed from the same files, so
a wrong number shows up as a wrong picture.

| Stage | Block | Computed from |
|---|---|---|
| S0 | "Check these first": differences between a card and the file it describes | card values against the scene config, the disk and the collected episodes |
| S0 | workspace from above: table, tray, pouch start region and sampled starts | scene config; `objects_at_start` of each episode |
| S0 | head camera from the side: height, pitch, field of view, distance to the object | embodiment card `cameras[]` |
| S0 | joint limits against the range used, amber within 0.5° of a limit | embodiment card `arms[]`; `joint_pos` of the episodes |
| S0 | camera cards; flow strip (one frame, steps, limit and end condition per phase) | sensor manifest; task card `phases[]` |
| S1 | one card per check: a figure, one sentence on what the inputs already predict, and a fold with test, pass condition and lesson | `s1_preflight.yaml` plus the same episodes |

- A figure drawn from inputs is never a result: the check stays "not run" until its `result` is filled.
- Without collected episodes (a new task) the episode-based layers are left out and the drawing says so.
- Frames from a simulated episode are labelled as such when the demonstration video is missing.

### 11.5 S0 demo annotation and simulator values (drawn 2026-12-22, awaiting approval, not built)

Mockup: `mockup_v3.html#annotate` and `#objects`. S0 becomes four tabs in working order: annotate the demo, objects and
environment, drawings (§11.4), fill in.

| Block | Behaviour |
|---|---|
| AI draft | boundaries come from finger angle, arm speed and object height; each one names the signal event that set it |
| Timeline | drag a phase or step boundary (arrow keys move one frame), split at the playhead, merge with the next step, add a named anchor; a dashed line keeps the AI position |
| Text to condition | the operator describes a phase in words; the AI returns steps and one measurable end condition with a limit |
| Vague wording | "put it down nicely" blocks confirmation and offers measurable readings to choose from |
| Uncovered wording | a claim in the text that no condition checks is named ("without touching the tray": no contact record) |
| Check on episodes | each condition is evaluated on every collected episode; episodes that succeeded without meeting it are listed |
| Gate | moving a boundary or changing a limit clears the confirmation; the task card is written, and S1 opens, only when all phases are confirmed |
| Simulator values | read from the scene config and the object USD, with the source file; card, simulator and real-robot values are separate columns |

- Successful episodes only show that a limit is too strict. Finding one that is too loose needs failed episodes.
- The simulated finger joint limit is a solver setting, not the grip force; it never fills the real-robot column.
- Real-robot values stay "to measure" and block a real-robot run, not a simulation run.
- In the mockup the drafted text and steps are written by hand; signals, boundaries and episode counts are computed by
  `build_mockup_v3.py`. The simulator values were read from the files once and typed in. Phase count is fixed at five.
