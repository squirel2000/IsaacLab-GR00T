# Task Packet — TASK-012

Written by the Orchestrator (Claude). Every field is required; write `["N/A"]` only where a field truly does
not apply (never for `allowed_paths`, `acceptance_criteria`, `validation_commands`, `stop_conditions`).
`task_id`, `baseline_commit`, `branch` and `worktree` were filled by `new-task`; do not change them.
The controller parses the first `yaml` block below: keep to plain scalars and lists of quoted strings, and
replace every `<FILL ...>` placeholder. Check it with `dual_agent.py check-packet TASK-012`.

```yaml
task_id: "TASK-012"
objective: "Skill Studio: S0 Intake and S1 Preflight as drawings computed from the cards, the scene config and the collected episodes, next to the existing gate and answers"
context_refs:
  - "APPROVED DESIGN, read-only: agents/shared/skillkit/studio/design/DESIGN.md sections 5 and 11.4, and agents/shared/skillkit/studio/design/mockup_v3.src.html functions topView(), sideView(), limitsSvg(), intake(), timeSvg(), predSvg(), axesSvg(), preflight() plus the CSS they use (.finds, .g2e, .g3, .jl, .jb, .shot, .kv, .flow5, .f5, .readout, .how, .tbl). Read only those. Numbers and sentences in the mockup are examples, never a data source"
  - "Code to extend, not to replace: agents/shared/skillkit/studio/studio/{model,adapter,service,http_app,media}.py, studio/adapters/{packing,packing_analysis,packing_late,packing_segment,toybench}.py, web/{app,analysis,i18n}.js (app.js functions intake, preflight, lifecycle), web/style.css, tests/{support,test_analysis,test_web,test_preflight}.py, ADAPTERS.md section Analysis capability"
  - "Tracked inputs, in the worktree: agents/shared/skillkit/examples/packing_m2_pouch/{task_card,sensor_manifest,s1_preflight}.yaml, agents/shared/commons/embodiments/openarm_o6.yaml, agents/shared/commons/environments/isaaclab30_openarm_o6.yaml"
  - "Scene config, MAIN checkout only (separate repository, read-only): /home/asus/Gits/IsaacLab-GR00T/engines/sim/IsaacLab/source/isaaclab_tasks/isaaclab_tasks/manager_based/manipulation/playground_openarm/dexhand_bimanual/task_scenes/packing_scene_0/packing_scene_0_env_cfg.py. Module constants TABLE_TOP_Z, TABLE_X, TABLE_Y, PLATE_POS, PLATE_SIZE, PLATE_HEIGHT; class EventCfg terms randomize_plate (params.position_range, offsets from PLATE_POS) and randomize_pouches (params.pose_range x, y, yaw, absolute); self.episode_length_s in __post_init__"
  - "Collected episodes, MAIN checkout only (gitignored): /home/asus/Gits/IsaacLab-GR00T/agents/openarm-agentbot/var/runs/packing/m4_collect/collect/run/episodes/<task>_<seed>.json (success, steps, objects_at_start {pouch, plate: [x, y, z, quaternion]}, dataset.episode_index) with <task>_<seed>.npz (joint_pos [T, 26], first 14 = left arm j1-7 then right arm j1-7, radians) and <task>_<seed>_cam/NN_<node>.npz (left_rgb, left_pos_w, left_K). Task 0 is this task card's object: 303 successful episodes. Reading all of them takes about 0.2 s. The LeRobot dataset next to it has the videos of the wrist cameras"
baseline_commit: "646b667e2b85938c968618fcac41e61a90a4392d"
branch: "task/task-012"
worktree: "/home/asus/Gits/IsaacLab-GR00T.worktrees/TASK-012"
allowed_paths:
  - "agents/shared/skillkit/studio/studio/"
  - "agents/shared/skillkit/studio/web/"
  - "agents/shared/skillkit/studio/tests/"
  - "agents/shared/skillkit/studio/ADAPTERS.md"
  - "agents/shared/skillkit/studio/README.md"
  - "agents/shared/skillkit/studio/config.example.yaml"
protected_paths:
  - "agents/shared/skillkit/studio/design/"
  - "agents/shared/skillkit/tools/"
  - "agents/shared/skillkit/examples/"
  - "agents/shared/commons/"
  - "agents/openarm-agentbot/"
  - "agents/agentbot"
  - "engines/"
  - "workspace.yaml"
  - "paths.env"
constraints:
  - "Goal (Human, 2026-12-22): S0 and S1 should look good and give enough information or illustration to judge the setup. A wrong number in a card must show up as a wrong picture."
  - "Generic core: model, adapter, service, http_app, media and everything in web/ stay free of robot, task and project names (test_isolation.py unchanged and passing). Project knowledge lives in the adapter."
  - "Honesty: every number is computed from a file at request time and each block names its source files. Nothing is copied from the mockup. A drawing made from inputs is never a result: a check shows passed or failed only from its result and status in s1_preflight.yaml, otherwise 'not run'. Missing inputs give 'no data' with the name of the missing file; the rest of the page still works. Images from simulation carry a visible 'simulation' label."
  - "The scene config is read with ast only: literals, module constants and simple arithmetic on them. Never import, exec or eval it. A term that cannot be read is reported as 'could not read <name>', not guessed."
  - "Card text such as '+-30 mm around the demo spot' is compared with the scene only when a number and unit can be parsed; otherwise both texts are shown side by side with 'compare by hand'. Never state a difference the code did not compute."
  - "The readiness gate, section tiles, inline answers, proposals, jump control, inspector and locking of stages keep their behaviour. S2-S8 and episodes stay as they are. The comment drawer keeps working on S0 and S1."
  - "Malformed files or config give 422 with file and field named first; a broken analysis file never hides the gate or the answers; no bare 500; NaN and infinity never reach JSON. Media stays inside declared roots and the repository."
  - "Simulator ground truth: object start positions come from the simulator, so the block that plots them carries the note 'simulator positions'. They are setup statistics, not observations, and stay visible to the user."
  - "Dependencies already in env_isaaclab only; vanilla ES modules; no CDN and no http(s) URL in web/ except the SVG namespace string. Text reaches the DOM through textContent, never innerHTML. All interface strings have en and zh. Do not commit. Tests run in-process on synthetic fixtures in the test's temp root; optional real-data tests skip when STUDIO_REAL_ROOT is unset."
implementation_steps:
  - "model.py, new generic block types with shape validation where the others are validated: drawing (unit, axes names, bounds, shapes: rect | polygon | line | points | marker | label in world units, each with a tone name and optional label, scale bar); ranges (rows: group, label, lower, upper, used_lower, used_upper or null, near list of lower/upper, unit); timeline (unit, end, lanes of labelled segments {start, end, label, tone}, points and markers, reference lines with label); media_cards (cards: title, media_id or null, tag, caption, rows of label/value, list lines, state). A block may carry group = a check id. New type check (check_id, title, state not_run|passed|failed|n/a, readout text with tone info|warning, method, pass_if, threshold_to_confirm, learned_from)."
  - "Adapter: analysis() for S0 and S1 in a new module studio/adapters/packing_setup.py. Paths (scene file, episode folder, episode prefix, phase to capture-node map) come from the adapter's analysis config with defaults for the packing task and None for other tasks. Cache the episode summary on the (name, size, mtime) of the files."
  - "S0 blocks in this order. (1) findings, reuse the items block: demo source files that do not exist on disk; dr range against scene range per axis, including a scene axis the card does not list (yaw); an object the card lists as not randomized while the scene randomizes it; joints whose used range ends within 0.5 degree of a limit; each with the card path (for example dr.items[1].range). Link card items to scene terms by a small mapping in the adapter, not by guessing words. When nothing differs, say so. (2) drawing from above: table, tray outline at its default pose, pouch start region, sampled starts of pouch and tray, robot base, head camera, x/y arrows, 10 cm scale. (3) drawing from the side: table top, robot, camera at its height, viewing cone from resolution and intrinsics and the pitch from the pose quaternions (compose rig and camera; compute, do not read the note text), range of distances from the camera to the object starts. (4) ranges: both arms in degrees, limit against used range, with a heading that says which arm the task uses (phases[].steps[].effector). (5) media_cards: one per camera channel of the sensor manifest with model, simulated lens, fx and horizontal field of view, depth range, planned replacement or 'confirm on the robot' when the card says pending. (6) media_cards as the flow strip: one per phase with a frame, demo duration when the card's evidence gives start and end times (parse 't=2.6 s'; otherwise leave it out), time limit, steps as effector action object, and the end condition."
  - "Frames: head frames come from the first successful episode's capture npz through the existing prepare_frame; phase map reach=plan, pinch=hold, carry=carry, retreat=home; a phase without a capture says 'no frame'. For wrist cameras add a generic still helper in media.py that extracts one frame of a dataset video at a given second with ffmpeg into the cache, with timeout and lock like prepare(); if ffmpeg or the video is missing the card says so. The media route picks the helper from what the adapter returns; keep the existing return type (a path) working."
  - "S1 blocks: one check block per entry of s1_preflight.yaml checks[], in file order, title, method, pass_if, learned_from and state from the file, followed by its figure blocks with the same group. time_scale: timeline with demo, phase limits and measured episode durations (steps / policy rate) against the episode length, readout = sum, margin and how many episodes ran longer. dr_coverage: table card range, scene or script range, verdict (same computation as the S0 findings). visibility: table phase x object from required_obs plus the carry frame; no occlusion number. predicate_liveness: timeline of phase start and end from the demo times and the post condition per phase; readout says the demo is missing when it is. conventions: quaternion order per stack and a drawing of the measured hand axes; the hand not measured is named. camera_consistency: table camera, fx, source, extrinsic source, verified_by or 'not checked'. reset_distribution: expected values stated in the inputs, plus the spread of the start height and tilt computed from objects_at_start when present. physics_vs_spec: object size and mass with source and confidence, grip force limit, low confidence marked. A check id the adapter does not know shows its card without a figure."
  - "S1 without s1_preflight.yaml, or while locked: keep today's page. Tasks without configured scene or episodes still get every block that only needs the cards."
  - "Toybench: the deterministic fixture uses each new block type once."
  - "web/app.js: on S0 and S1, under the gate banner and the section tiles, a two-way switch 'Drawings' / 'Fill in' (en and zh), default Drawings. Drawings shows the analysis blocks; Fill in shows the current section or check exactly as today. Clicking a tile, the jump control or an item to answer switches to Fill in at that section. On S1, clicking 'open inputs' on a check card goes to that check in Fill in. The choice is kept while moving between S0 and S1. If analysis fails, show the error in the Drawings tab only. The analysis request must not delay the gate and the tiles."
  - "web/analysis.js: renderers for the new types as inline SVG or CSS grid following the mockup: colour-blind safe tones from existing tokens, text at least 12 px at 1440 px width, light and dark theme. S1: a card per check with figure, readout sentence, and a fold 'How it is tested, and why'; wide figures take the full row, small ones two per row. S0: findings first, then the two drawings side by side, then limits, cameras, flow strip with five cards in one row at 1440 px and wrapping below 1100 px."
  - "Layout rules learned from TASK-010 and TASK-011, check them before handing off: a new css class must not collide with an existing generic class (.gate, .tag, .status, .item); no label overlaps a line, a box or another label; drawings fit the card without sideways scrolling at 1100 and 1440 px, also with the comment drawer open; no raw ids such as m2_pouch or dr_coverage, enum words, None or JSON text as main text (keep the id as title attribute); one heading per page; dates and seeds not listed one by one; axis labels never cut."
  - "Docs: ADAPTERS.md (new block types, setup views), README (what the drawings read), config.example.yaml."
  - "Tests: every new block type valid and invalid; the ast reader on a synthetic scene file (constants, arithmetic, missing term, a file that would fail if imported); findings for equal, smaller, larger and unparsable ranges, missing axis and fixed-but-randomized object; joint range and near-limit detection on synthetic npz; camera pitch and field of view against values computed in the test; time-scale numbers; no passed or failed state while result is empty; view on tracked files only; malformed scene, card and episode files give 422 with file and field; media roots; the still helper without ffmpeg; the switch, tile and jump behaviour in the style of test_web.py; i18n parity."
acceptance_criteria:
  - "All validation_commands exit 0; all studio tests pass, at least 232 plus the new ones; test_isolation.py unchanged."
  - "On the tracked files with no scene file and no episodes, S0 and S1 return valid views that draw what the cards allow and name what is missing; nothing returns 500."
  - "Tests on synthetic data show that findings, joint ranges, camera pitch and field of view, and time-scale numbers equal values computed independently in the test."
  - "No check shows passed or failed unless s1_preflight.yaml records it; tests cover an empty and a filled result."
  - "Scene config is parsed without importing or executing it (a test uses a file that raises on import)."
  - "Gate, tiles, inline answers, proposals, jump control and stage locking behave as before, reachable through the Fill in switch; tests cover tile and jump switching."
  - "Files outside allowed_paths are byte-identical to the baseline."
validation_commands:
  - "cd agents/shared/skillkit/studio && /home/asus/miniforge3/envs/env_isaaclab/bin/python -m unittest discover -s tests -v"
  - "cd agents/shared/skillkit/studio && for f in $(find web -name '*.js'); do node --check $f || exit 1; done"
  - "! grep -rEn 'https?://' agents/shared/skillkit/studio/web | grep -v 'http://www.w3.org/2000/svg'"
  - "git diff --quiet 646b667e2b85938c968618fcac41e61a90a4392d -- agents/shared/commons agents/shared/skillkit/tools agents/shared/skillkit/examples agents/openarm-agentbot agents/shared/skillkit/studio/design agents/shared/skillkit/studio/tests/test_isolation.py workspace.yaml paths.env"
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
- Approvals: Human in chat 2026-12-22: '核准 S0/S1 設計', then '已commit ，開 TASK-012'.
- Risk: low. Read-only views; no simulator, GPU, registry or hardware change.
- Orchestrator decision: a Drawings / Fill in switch keeps the existing answer pages intact.
