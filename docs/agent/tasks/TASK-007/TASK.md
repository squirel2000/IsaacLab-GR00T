# Task Packet — TASK-007

Written by the Orchestrator (Claude). Every field is required; write `["N/A"]` only where a field truly does
not apply (never for `allowed_paths`, `acceptance_criteria`, `validation_commands`, `stop_conditions`).
`task_id`, `baseline_commit`, `branch` and `worktree` were filled by `new-task`; do not change them.
The controller parses the first `yaml` block below: keep to plain scalars and lists of quoted strings, and
replace every `<FILL ...>` placeholder. Check it with `dual_agent.py check-packet TASK-007`.

```yaml
task_id: "TASK-007"
objective: "Skill Studio episode viewer (cameras, state/action strips, two-tier phase/step timeline, graph events) through a generic adapter capability, plus UI polish to DESIGN.md, file-and-field error responses instead of 500, and the deferred TASK-005 findings"
context_refs:
  - "DESIGN (approved), read-only, MAIN checkout: /home/asus/Gits/IsaacLab-GR00T/agents/shared/skillkit/studio/design/DESIGN.md (section 8 Episode viewer; sections 3-7 for the polish items)"
  - "Reference mockup, read-only, MAIN checkout: /home/asus/Gits/IsaacLab-GR00T/agents/shared/skillkit/studio/design/mockup_v2.html (#episode, #intake, #sensors, #overview) and v2_3_episode_dark.png, v2_6_episode_light.png, v2_1_intake_dark.png, v2_7_sensors_dark.png, v2_2_overview_dark.png in that folder"
  - "Real Packing data, read-only, MAIN checkout (gitignored, absent in the worktree): /home/asus/Gits/IsaacLab-GR00T/agents/openarm-agentbot/var/runs/packing/m4_collect/collect/dataset/packing0_agentic_m4 (LeRobot v2: meta/info.json, meta/episodes.jsonl, meta/tasks.jsonl, data/chunk-000/episode_NNNNNN.parquet with observation.state and action (26-D, names in info.json), videos/chunk-000/observation.images.{head,wrist_L,wrist_R}/episode_NNNNNN.mp4, 30 fps) and .../m4_collect/collect/run/episodes/<idx>_<seed>.json (dataset.episode_index, seed, task, success, flow, graph_run.events[] with node, outcome, step, details) and .../<idx>_<seed>.npz (right_eef_pos, pouch_pose; NOTE its action column order differs from the dataset, never read action/joint_pos from the npz)"
  - "Studio as merged from TASK-005: agents/shared/skillkit/studio/ (README.md, ADAPTERS.md, studio/*.py, adapters/*.py, web/app.js, web/i18n.js, web/icons.js, web/style.css, tests/)"
  - "TASK-005 deferred findings: docs/agent/var/TASK-005/review-r2/reviewer-a1.json (R-001 gate coverage, R-002 embodiment type guards, R-003 objects required)"
baseline_commit: "cffcae1f407f444a38de9270e82374629af67590"
branch: "task/task-007"
worktree: "/home/asus/Gits/IsaacLab-GR00T.worktrees/TASK-007"
allowed_paths:
  - "agents/shared/skillkit/studio/README.md"
  - "agents/shared/skillkit/studio/ADAPTERS.md"
  - "agents/shared/skillkit/studio/config.example.yaml"
  - "agents/shared/skillkit/studio/studio/"
  - "agents/shared/skillkit/studio/web/"
  - "agents/shared/skillkit/studio/tests/"
  - "agents/shared/skillkit/tools/skillkit.py"
  - "agents/shared/skillkit/tests/"
  - "agents/shared/skillkit/references/task_card.md"
protected_paths:
  - "agents/shared/skillkit/studio/design/"
  - "agents/shared/skillkit/examples/"
  - "agents/shared/skillkit/templates/"
  - "agents/shared/commons/"
  - "agents/openarm-agentbot/"
  - "agents/agentbot"
  - "engines/"
  - "workspace.yaml"
  - "paths.env"
constraints:
  - "Goal (Human, 2026-12-21): while building and analysing a skill, show cameras, state and action of an episode in sync (like LeRobot's dataset visualizer or Rerun) with the phase and the fine step (who does what to which object) under the playhead; and finish the TASK-005 UI so it matches DESIGN.md."
  - "Architecture unchanged: StudioService core, FastAPI + MCP front doors, platform specifics only in adapters/ and lifecycle.py; test_isolation rules unchanged (core and web/ must not name packing, isaaclab, openarm, pouch, robodojo, toybench). Read-only: the episode capability never writes data."
  - "Dependencies already in env_isaaclab only: pandas 2.2 + pyarrow 14 (parquet), numpy, PyYAML, fastapi/starlette, ffprobe/ffmpeg binaries exist at /usr/bin but tests must not need them. No pip/npm install, no CDN, no http(s) URL in web/. Video plays in a native <video> element from a same-origin media endpoint."
  - "Errors name the file and the field first; the status code is only a note in parentheses (Human, 2026-12-21). API error JSON: {error: '<plain sentence>', file: '<repo-relative path or null>', path: '<key path such as phases[1].steps or null>', status: <code>}. UI shows it as '<file> > <path>: <sentence> (<code>)', e.g. 'task_card.yaml > phases[1].steps: expected a list of steps, got text (422)'; never a bare number. A malformed or wrongly shaped user file (parses but has wrong types, e.g. steps not a list, embodiment arms not mappings) must never produce 500: return 422 with file and path. Keep 400 for bad request bodies, 403 token, 404 unknown ids, 409 conflict; 500 only for genuine bugs and still in the same JSON shape with file/path null. Add one test per document kind (task card, sensor manifest, embodiment card) and one UI-format test for the message builder."
  - "Data honesty: the steps tier of a real episode is DERIVED. Label its source in the API and UI as 'heuristic' with the rule that produced each boundary; graph events are 'recorded'. Never present derived boundaries as recorded."
  - "Do not edit outside allowed_paths; do not create studio/design/ in the worktree; do not commit. Executor TCP only 53/80/443: tests use TestClient in-process; do not start uvicorn and connect to it. Tests must not depend on the real dataset (it is absent in the worktree); a real-data smoke test may exist but must skip cleanly when the path is missing."
implementation_steps:
  - "Model + adapter interface: Capabilities.episodes. Adapter methods (NotSupported unless the capability is on): list_episodes(task_id, query: dict) -> list[EpisodeSummary{id, index, label, task, seed, frames, fps, success, attempts, tags}] (query: text, task, outcome; paging limit/offset); get_episode(task_id, ep_id) -> Episode{summary, cameras: [{id, label, media_id}], signals: {names: [...], groups: [{id, label, names}], default_group, stride, state: [[...]], action: [[...]]} (downsampled to <= 400 samples per series, stride reported), tiers: [{id, label, source: 'recorded'|'heuristic'|'annotated', segments: [{id, label, start, end, phase_index, slots: {effector, action, object} | null, rule}]}], events: [{frame, node, outcome, detail}], meta: {...}}; media_path(task_id, ep_id, media_id) -> Path (must lie under a root the adapter declares). Service, HTTP (GET /api/tasks/{tid}/episodes, /api/tasks/{tid}/episodes/{eid}, /api/tasks/{tid}/episodes/{eid}/media/{mid} with HTTP Range support: 206 + Content-Range, 416 on bad range) and MCP read-only tools list_episodes / get_episode (no media)."
  - "Packing adapter episodes: config keys episodes.dataset (default '<openarm_agentbot>/var/runs/packing/m4_collect/collect/dataset/packing0_agentic_m4') and episodes.runs (default '<openarm_agentbot>/var/runs/packing/m4_collect/collect/run/episodes'), resolved through workspace keys; capability episodes = true only when the dataset path exists. Read info.json for fps and feature names, episodes.jsonl for index/task/length, parquet for state/action, mp4 paths from info.json video_path, run json (indexed once by dataset.episode_index, cached) for seed, success, flow, attempts and graph_run.events. Tier 1 'graph' (recorded): one segment per graph node between consecutive event steps. Tier 2 'steps' (heuristic): in adapters/packing_segment.py, segment with explicit, documented rules on R thumb closure (dataset names R_thumb_cmc_pitch) and right wrist height (npz right_eef_pos z) into the task card's step ids for the pinch-pick flow (reach.approach, reach.descend, pinch.close, pinch.lift, carry.raise, carry.transport, carry.lower, release.open, retreat.clear, retreat.rest); copy effector/action/object slots from the task card steps (load the card the adapter already knows); each segment carries the rule string. Phase index = index of the task card phase that owns the step. Unit-test the segmenter on a synthetic signal with known boundaries (+-2 frames) and document the thresholds; if the npz is missing, return only the graph tier."
  - "Toybench adapter episodes: deterministic synthetic episodes from its fixtures (3 per task, fps 10, 2 cameras whose media ids map to small fixture files you create under tests/fixtures/toybench/media/ (a few KB of bytes are enough; they need not be playable), 4 signals, an 'annotated' tier) so conformance and HTTP tests cover the interface without the real dataset."
  - "Web episode viewer per DESIGN section 8 and mockup #episode: three columns (episode list with filter chips and search, main, inspector). Main: header (episode, seed, task, outcome pill, source file), cameras (one large + two small, label chips, timecode), transport (step back, play/pause, step forward, frame + time readout, speed 0.5x/1x/2x), the 'Now' box (current phase / step with effector, action, object slots and frame range), one card with a shared x axis: two tiers (phases 34 px, steps 24 px, current step outlined, source badge 'heuristic' on the steps tier), graph-event ticks, then one SVG strip per signal of the selected group (state solid in --plot-state, action dashed in --plot-action, phase tint behind, playhead, value at playhead), label column 84 px, value column 52 px. Inspector: values at the playhead (state, action, delta), graph events (current highlighted), episode metadata. Sync: one playhead drives all videos (seek videos on scrub, keep them within 1 frame of the master video while playing), the strips, the tiers and the tables; click or drag on the timeline seeks; Left/Right step one frame, Space plays. Auto-scroll the list to the selected episode. Show the Episodes nav item only when the capability is on."
  - "UI polish to DESIGN.md (from the Orchestrator's visual check of TASK-005): (a) no blank flash: render a screen off-DOM and swap once its data is ready (or keep the old view until then), and never re-fetch unchanged data on a tab click; (b) S0 Phases section = phase accordion per DESIGN 6 (colour stripe, name, intent, count pills, chevron; open phase shows the Steps block with effector/action/object slots, then field rows), never the raw nested tree; (c) rail station status line: icon and text must not overlap (flex row with gap, ellipsis on the title); (d) the Next item jump is a compact centred sticky pill, not a full-width bar; (e) Wilson bar draws the 95% interval band, point, gate line exactly as DESIGN 7; (f) overview task cell shows the task id as the name and the summary as a one-line ellipsized subtitle; (g) sensors table: depth shown as text ('depth 0.3-20 m', 'no depth', 'not declared'), channel ids and status pills do not wrap; (h) gate banner has the lock tile of DESIGN 5; (i) no ' · ' joins in UI strings: separate elements or commas; (j) a tab or section change keeps the scroll position of the other columns."
  - "Deferred TASK-005 findings: R-001 readiness also lists every check() question outside its sections under a final 'other' section (confirm) so S0 cannot pass with open questions; R-002 readiness and check type-guard every embodiment, card and manifest field they read and report a check error with the path instead of raising; R-003 task.objects must exist and be non-empty (required item). Update tests; the example's counts may change, state old and new counts in the handoff."
  - "Docs: Studio README (episode viewer, data sources, heuristic vs recorded tiers, keyboard), ADAPTERS.md (episode methods + RoboDojo mapping row), references/task_card.md one line that steps ids are used by episode segmentation."
acceptance_criteria:
  - "All validation_commands exit 0."
  - "Studio tests >= 85 and all pass (conformance covers episodes for both adapters; HTTP covers list, detail, media 200/206/416 and a path-escape refusal; MCP covers list_episodes/get_episode and still has no apply/launch tool); skillkit tests >= 40 and all pass; test_isolation unchanged and passing."
  - "No request in the test suite returns 500; each malformed-document test gets 422 with file and path, and every error response has the {error, file, path, status} shape."
  - "The Packing segmenter test recovers synthetic boundaries within +-2 frames; the steps tier is labelled heuristic in the API payload and rendered with a 'heuristic' badge."
  - "web/i18n.js en/zh key sets stay identical; no http(s) URL or colour literal outside theme blocks in web/; every JS file passes node --check."
  - "Files outside allowed_paths are byte-identical to the baseline; no test writes to the real dataset or example files."
validation_commands:
  - "cd agents/shared/skillkit/studio && /home/asus/miniforge3/envs/env_isaaclab/bin/python -m unittest discover -s tests -v"
  - "/home/asus/miniforge3/envs/env_isaaclab/bin/python -m unittest discover -s agents/shared/skillkit/tests -v"
  - "/home/asus/miniforge3/envs/env_isaaclab/bin/python agents/shared/skillkit/tools/skillkit.py check agents/shared/skillkit/examples/packing_m2_pouch"
  - "/home/asus/miniforge3/envs/env_isaaclab/bin/python agents/shared/skillkit/tools/skillkit.py ready agents/shared/skillkit/examples/packing_m2_pouch; test $? -eq 3"
  - "cd agents/shared/skillkit/studio && /home/asus/miniforge3/envs/env_isaaclab/bin/python -m studio adapters"
  - "cd agents/shared/skillkit/studio && for f in $(find web -name '*.js'); do node --check $f || exit 1; done"
  - "! grep -rEn 'https?://' agents/shared/skillkit/studio/web"
  - "git diff --quiet cffcae1f407f444a38de9270e82374629af67590 -- agents/shared/commons agents/openarm-agentbot agents/shared/skillkit/examples agents/shared/skillkit/templates workspace.yaml paths.env"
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
- Approvals: Human in chat 2026-12-21: '把 TASK-005 合入主目錄，繼續TASK-006' and '同意捨棄、重建TASK-006' (TASK-006 was created from the pre-TASK-005 commit and abandoned; this task replaces it). Error format rule: '回應除了數字，要指出是哪個檔案、哪個欄位有問題，數字用括號註記就好'.
- Polish items come from the Orchestrator's Playwright check of the TASK-005 build against the mockup screenshots.
- Next (separate task, Human asked 2026-12-21): S1 preflight template that Studio pre-fills from S0 files and commons, leaving only real gaps.
- Risk: medium-low. Read-only data access to a gitignored dataset; new media endpoint restricted to adapter-declared roots with Range support; no simulator, GPU or hardware.
