# Task Packet — TASK-005

Written by the Orchestrator (Claude). Every field is required; write `["N/A"]` only where a field truly does
not apply (never for `allowed_paths`, `acceptance_criteria`, `validation_commands`, `stop_conditions`).
`task_id`, `baseline_commit`, `branch` and `worktree` were filled by `new-task`; do not change them.
The controller parses the first `yaml` block below: keep to plain scalars and lists of quoted strings, and
replace every `<FILL ...>` placeholder. Check it with `dual_agent.py check-packet TASK-005`.

```yaml
task_id: "TASK-005"
objective: "Skill Studio UI v2 to the approved design (dark/light, EN/zh-TW, icons, shell, scroll + auto-scroll) plus a generic S0 readiness gate backed by a new skillkit readiness check, phase steps and sensor model/depth fields"
context_refs:
  - "DESIGN (approved by the Human 2026-12-21), read-only, in the MAIN checkout (not in the worktree; do not copy it): /home/asus/Gits/IsaacLab-GR00T/agents/shared/skillkit/studio/design/DESIGN.md"
  - "Reference mockup, read-only, main checkout: /home/asus/Gits/IsaacLab-GR00T/agents/shared/skillkit/studio/design/mockup_v2.html (copy its token blocks, icon paths (IC object) and i18n strings; screens #intake #sensors #overview #admit; ?theme=light ?lang=zh) and the screenshots v2_1_intake_dark.png, v2_2_overview_dark.png, v2_4_admit_dark.png, v2_5_intake_light_zh.png, v2_7_sensors_dark.png in the same folder"
  - "Current Studio: agents/shared/skillkit/studio/ (README.md, ADAPTERS.md, studio/*.py, studio/adapters/*.py, web/, tests/)"
  - "agents/shared/skillkit/tools/skillkit.py (check, walk, questions), references/task_card.md, references/sensor_manifest.md, references/lifecycle.md (S0 section), templates/task_card.yaml, templates/sensor_manifest.yaml, examples/packing_m2_pouch/"
  - "Embodiment card (read-only): agents/shared/commons/embodiments/openarm_o6.yaml (urdf null, arm joint_limits_rad null, camera extrinsic null)"
  - "Deferred P3 findings from TASK-002 review: docs/agent/var/TASK-002/ (launch body validation should return 400; a '#' inside a YAML value must not be taken as a help comment; SSE stream must not block the event loop)"
baseline_commit: "18379a1e9d2065e22943228a4dd06adc6ed79bbc"
branch: "task/task-005"
worktree: "/home/asus/Gits/IsaacLab-GR00T.worktrees/TASK-005"
allowed_paths:
  - "agents/shared/skillkit/studio/README.md"
  - "agents/shared/skillkit/studio/ADAPTERS.md"
  - "agents/shared/skillkit/studio/config.example.yaml"
  - "agents/shared/skillkit/studio/studio/"
  - "agents/shared/skillkit/studio/web/"
  - "agents/shared/skillkit/studio/tests/"
  - "agents/shared/skillkit/tools/skillkit.py"
  - "agents/shared/skillkit/tests/"
  - "agents/shared/skillkit/templates/task_card.yaml"
  - "agents/shared/skillkit/templates/sensor_manifest.yaml"
  - "agents/shared/skillkit/references/task_card.md"
  - "agents/shared/skillkit/references/sensor_manifest.md"
  - "agents/shared/skillkit/references/lifecycle.md"
  - "agents/shared/skillkit/examples/packing_m2_pouch/task_card.yaml"
  - "agents/shared/skillkit/examples/packing_m2_pouch/sensor_manifest.yaml"
  - "agents/shared/skillkit/SKILL.md"
  - "agents/shared/skillkit/README.md"
protected_paths:
  - "agents/shared/skillkit/studio/design/"
  - "agents/shared/commons/"
  - "agents/openarm-agentbot/"
  - "agents/agentbot"
  - "engines/"
  - "workspace.yaml"
  - "paths.env"
constraints:
  - "Goal (Human, 2026-12-21): (1) a Studio UI that looks like the approved mockup: dark default with a light theme toggle, English default with a Traditional Chinese toggle, inline SVG icons, the sidebar + top bar + lifecycle rail + scrolling panels shell, auto-scroll to the current item; (2) S0 must not let the user move on while the task is under-described: robot (URDF/USD, joint limits, camera calibration), sensors (device model and depth, e.g. head ZED 2i, wrist RealSense D405 or D435i), objects, flow, phases and their steps (who does what to which object, e.g. 'R thumb + index | close on | m2_pouch edge'), each gap shown with why it matters and how to fill it; (3) the gate is generic: Studio renders readiness the adapter returns; skillkit.py stays the source of truth for the Packing/skillkit rules."
  - "Out of scope: the Episodes viewer (cameras, state/action strip charts, two-tier timeline) is TASK-006; hide the Episodes nav item. No Packing run launch, no GPU, no simulator."
  - "Architecture stays as built in TASK-002: one StudioService core, FastAPI HTTP app and hand-rolled MCP stdio server as thin front doors, platform specifics only in adapters/ and lifecycle.py, test_isolation rules unchanged (core and web/ must not name packing, isaaclab, openarm, pouch, robodojo, toybench). Proposals-only writes, token + loopback security, byte-preserving field edits: unchanged."
  - "Dependencies: only what env_isaaclab already has (Python 3.11 stdlib, PyYAML, fastapi 0.115, starlette, pydantic 2, uvicorn, httpx; node for --check and tests). No pip/npm/conda install, no CDN, no web-font download, no http(s) URL in web/. Fonts: CSS stacks from DESIGN.md section 2 only."
  - "Web: no-build ES modules. Required modules: web/icons.js (the IC path set from the mockup, one export function icon(name, cls)), web/i18n.js (export const STRINGS = {en: {...}, zh: {...}} with identical key sets, a t(key) helper, lang persisted in localStorage, ?lang= override, <html lang> set to en or zh-Hant), web/style.css (the two token blocks copied from the mockup; no colour literal outside :root[data-theme=...] blocks except #fff and #0e1216 for phase-band text), plus view modules as you see fit. Theme persisted in localStorage with ?theme= override; dark is the default."
  - "Translate interface text only. Values, keys, evidence, task and file names from adapters stay as returned. Stage short titles come from the adapter (StageDef.short_title, English); the UI shows the zh string for key 'stage.<id>' when i18n has it, else the adapter's short_title; the full title is the tooltip."
  - "Follow DESIGN.md exactly for tokens, status presentation (word + icon + colour; states pass, human, fail, run, none, locked), one primary button per view, panels that scroll independently, auto-scroll and Follow/Jump rules (section 4), the readiness gate UI (section 5), steps rows with effector/action/object slots (section 6), overview/Wilson bar/live log/proposal drawer (section 7), language (section 9) and states (section 10). Where DESIGN.md and the mockup are silent, match the mockup."
  - "Example data honesty: new example values you add (steps, sensor rows) must carry src/conf/ev like the rest of the card; anything not in the files is src: suggested with conf low or med and an ev that says where it came from (for steps: 'split of the phase intent; confirm against the demo'). Do not invent measured numbers. The new wrist_R row has model: null and depth: null (unknown; the Human says it is a RealSense D405 or D435i) so the gate shows it as required."
  - "Do not edit outside allowed_paths. Do not create agents/shared/skillkit/studio/design/ in the worktree. Do not commit. Landlock: executor TCP only 53/80/443, so tests use fastapi TestClient in-process and subprocess pipes; do not start uvicorn and connect to it."
implementation_steps:
  - "skillkit schema. (a) task_card phases[] gain optional 'steps': list of {id: '<phase>.<name>', effector, action, object ('none' allowed), contact (optional), end: {v, src, conf, ev}}; document in references/task_card.md and templates/task_card.yaml. (b) sensor_manifest channels gain 'model' (vendor + model string or null) and 'depth' ({has: bool, range_m: [min, max]} or null, required for camera channels); document in references/sensor_manifest.md and the template. (c) Update the Packing example: add steps to all five phases (reach: approach, descend; pinch: close, lift; carry: raise, transport, lower; release: open; retreat: clear, rest), each written as effector/action/object from the phase intent with src suggested; add model and depth to head_cam (model 'Stereolabs ZED 2i', status stays proposed) and proprio (model, depth null not required for non-camera); add a wrist_R camera channel (status proposed, real true, sim true, model null, depth null, native 'RGB 640x480 @ 30 Hz', sim_model 'pinhole f = 10 mm, RGB only', fidelity F1, deploy_allowed false, note naming the D405/D435i question). check must still return 0 errors on the example."
  - "skillkit.py readiness. Add readiness(task_dir) -> dict {ready: bool, required: int, confirm: int, sections: [{id, title, required, confirm, items: [{level: 'required'|'confirm', path, message, why, action}]}]} and CLI 'skillkit.py ready <task_dir> [--json]' (exit 0 ready, 3 not ready, 1 on check errors). Sections in order: robot, sensors, objects, flow, phases, success, budget, questions (omit none; a section with no items is complete). Rules: robot = embodiment card from task.embodiment (repo-relative; missing file is a required item): usd.path or urdf.path present (required), each arm joint_limits_rad non-null (required; why: 'S4 reach and pose checks need limits'; action 'read_from_usd'), vel_limits (confirm), each camera intrinsics and extrinsic non-null (required; why: 'perceived poses are in the camera frame until extrinsics are known'). sensors = every channel with real true and a camera-like native or depth key needs model (required) and depth declared (required); status proposed -> confirm. objects/success(+dr, fidelity_tiers, admission)/budget(+exits) = the existing open-question fields under those keys -> confirm. phases = each phase without steps -> required; each step missing effector, action, object or end -> required; open-question fields under phases -> confirm. flow = phase ids unique and each phase has start, end and post (required otherwise). questions = card.open_questions -> confirm. Every item has a one-sentence why naming the later stage that breaks. Unit tests in agents/shared/skillkit/tests cover each rule with small temp cards and the example's counts."
  - "lifecycle.md S0 section: add one bullet: 'skillkit.py ready <task> exits 0 (robot, sensors, objects, flow, phases and steps described; nothing left to confirm)'. SKILL.md / skillkit README: one line each for the ready command."
  - "Studio core: model.py adds StageDef.short_title and StageDef.group (optional), StageState status value 'locked', and Readiness/ReadinessSection/ReadinessItem models; Capabilities adds readiness: bool. adapter.py adds readiness(task_id) (NotSupported unless capability). service.py adds get_readiness; HTTP GET /api/tasks/{tid}/readiness; MCP read-only tool get_readiness. lifecycle.py adds short titles Intake, Preflight, Ground, Compose, CPU check, Rehearse, Diagnose, Admit, Register and groups A Define S0-S1, B Build S2-S4, C Verify S5-S7, D Distill S8 (test still checks full titles against lifecycle.md)."
  - "Packing adapter: readiness via skillkit.readiness; S0 status passed only when check has 0 errors AND readiness.ready, needs_human otherwise (failed on check errors); S1 status 'locked' while S0 is not passed (summary 'S0 is not complete'). Toybench adapter: its own readiness for its 'setup' stage (required: every task config key it already checks; confirm: one deliberate suggested field in one fixture) and 'evaluate' locked while setup is not ready for that task; keep toybench free of skillkit imports. Both adapters run through test_conformance including readiness."
  - "Fix the three deferred P3s: POST launch with a missing or non-object body returns 400 with {error}; the YAML help extractor ignores '#' inside quoted or flow values; the SSE endpoint does not block the event loop (run the blocking wait in a thread or use an async generator with asyncio.sleep). Add a test for each."
  - "Web UI v2 (replace web/ contents): shell per DESIGN section 3 (sidebar nav: Overview, Lifecycle, Runs (only when any task has live capability), Proposals with count, Registry hidden, Episodes hidden); top bar breadcrumb, language segmented toggle, theme icon toggle, proposals bell. Screens: Overview (all tasks of the adapter: lifecycle tiles per task, best result row as a Wilson bar, running row tint + progress, legend, Waiting on you card, live run panel with log and Follow switch when a run is active), Lifecycle (rail + per-stage view: S0 shows the gate banner, readiness section tiles, the selected section content: phases with steps slots and field rows, sensors table with model chips and an inspector Help tab, robot rows; other stages show documents (form + YAML), status/evidence, results with Wilson bars, runs), Proposals drawer per DESIGN 7 (diff, check preview with open-question delta, warning box when the adapter's check preview has more warnings or the diff lowers a timeout or a tolerance; keep this heuristic simple and generic), Ask Claude box ('nothing is written until you approve'). Auto-scroll, Follow and the Next-item jump pill per DESIGN 4. Empty/loading/error/not-supported states per DESIGN 10. Works at 1440 px; stays usable at 1024 px (inspector collapses under the main column)."
  - "Tests: keep all 53 studio tests passing (update expectations only where the example's open-question count changes because of the new suggested steps; state the old and new counts in the handoff). Add: readiness conformance for both adapters; HTTP readiness route; MCP get_readiness; S0/S1 status logic; web tests run by unittest that call node to import web/i18n.js and assert en and zh key sets are equal and non-empty, that web/icons.js exports every icon name used in web/*.js, that style.css has both theme blocks and no colour literal outside them (allow #fff and #0e1216), and that no web file contains http:// or https://."
  - "Docs: Studio README (screens, theme/language, readiness gate, how adapters supply readiness), ADAPTERS.md (readiness method, short_title/group, locked status; RoboDojo mapping row for readiness)."
acceptance_criteria:
  - "All validation_commands exit 0."
  - "Studio tests >= 65 and all pass; skillkit tests >= 32 and all pass; test_isolation unchanged and passing."
  - "skillkit.py check on the example returns 0 errors; skillkit.py ready on the example exits 3 and its JSON lists at least: robot joint limits (2 arms) and camera extrinsics as required, sensors wrist_R model and depth as required, head_cam as confirm, and the new steps as confirm (src suggested)."
  - "Packing adapter: S0 needs_human with readiness not ready, S1 locked; toybench: readiness and locked logic exercised; GET /api/tasks/{tid}/readiness returns the same counts as skillkit.py ready for the example."
  - "web/i18n.js en and zh key sets are identical; the UI defaults to dark + English and both toggles persist; no http(s) URL and no colour literal outside the theme blocks in web/; every JS file passes node --check."
  - "Files outside allowed_paths are byte-identical to the baseline; the real example files change only as described in implementation step 1 and no test writes to them."
validation_commands:
  - "cd agents/shared/skillkit/studio && /home/asus/miniforge3/envs/env_isaaclab/bin/python -m unittest discover -s tests -v"
  - "/home/asus/miniforge3/envs/env_isaaclab/bin/python -m unittest discover -s agents/shared/skillkit/tests -v"
  - "/home/asus/miniforge3/envs/env_isaaclab/bin/python agents/shared/skillkit/tools/skillkit.py check agents/shared/skillkit/examples/packing_m2_pouch"
  - "/home/asus/miniforge3/envs/env_isaaclab/bin/python agents/shared/skillkit/tools/skillkit.py ready agents/shared/skillkit/examples/packing_m2_pouch; test $? -eq 3"
  - "cd agents/shared/skillkit/studio && /home/asus/miniforge3/envs/env_isaaclab/bin/python -m studio adapters"
  - "cd agents/shared/skillkit/studio && for f in $(find web -name '*.js'); do node --check $f || exit 1; done"
  - "! grep -rEn 'https?://' agents/shared/skillkit/studio/web"
  - "git diff --quiet 18379a1e9d2065e22943228a4dd06adc6ed79bbc -- agents/shared/commons agents/openarm-agentbot workspace.yaml paths.env"
expected_artifacts:
  - "diff"
  - "test evidence"
  - "handoff report"
stop_conditions:
  - "out-of-scope change required"
  - "unsafe or destructive operation required"
  - "spec / plan conflict"
  - "unresolved blocker"
  - "a required dependency is not installed in env_isaaclab"
```

## Notes (not parsed)
- Risk level and approvals obtained:
- Simplified single-agent mode? If yes, why (record in STATUS notes as well):

## Notes (not parsed)
- Approvals: the Human approved the v2 visual direction and asked to open TASK-005 directly in chat on 2026-12-21 ('上述修改後，直接開TASK-005'), with these requirements: S0 must hold until robot/URDF (and the pose limits it implies), sensors (head ZED 2i with depth; wrist RealSense D405 or D435i), actions, flow, sub-segments and phases are described; finer step descriptions such as 'thumb + index pick xxx'; panels auto-scroll to the current item.
- Split: the Episodes viewer (cameras + state/action strips + two-tier timeline) is TASK-006 so each change stays reviewable; this task hides its nav item.
- Risk: medium-low. UI rewrite plus an additive skillkit schema/readiness check; example card gains suggested steps and a wrist_R row. No runtime, registry, simulator or hardware change.
- Visual check: the Orchestrator compares the running UI with the mockup screenshots (Playwright, outside the sandbox) during review.
