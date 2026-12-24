# Task Packet — TASK-010

Written by the Orchestrator (Claude). Every field is required; write `["N/A"]` only where a field truly does
not apply (never for `allowed_paths`, `acceptance_criteria`, `validation_commands`, `stop_conditions`).
`task_id`, `baseline_commit`, `branch` and `worktree` were filled by `new-task`; do not change them.
The controller parses the first `yaml` block below: keep to plain scalars and lists of quoted strings, and
replace every `<FILL ...>` placeholder. Check it with `dual_agent.py check-packet TASK-010`.

```yaml
task_id: "TASK-010"
objective: "Skill Studio analysis views for S2 Ground, S3 Compose and S4 CPU check: generic adapter analysis() API with typed, sourced blocks, implemented for Packing and Toybench"
context_refs:
  - "APPROVED DESIGN, read-only, MAIN checkout (uncommitted, so absent in the worktree): /home/asus/Gits/IsaacLab-GR00T/agents/shared/skillkit/studio/design/DESIGN.md section 11 (11.1 rows S2, S3, S4; 11.2) and /home/asus/Gits/IsaacLab-GR00T/agents/shared/skillkit/studio/design/mockup_v3.src.html: functions lib() (S2), graphSvg() and graph() (S3), dots() and checks() (S4), plus their CSS. Sections 2, 9 and 10 of DESIGN.md hold tokens, language and states. Read those functions only, not the whole file"
  - "Studio code: agents/shared/skillkit/studio/studio/{adapter,model,service,http_app,media}.py, agents/shared/skillkit/studio/studio/adapters/{packing,toybench}.py, agents/shared/skillkit/studio/web/{app.js,i18n.js,icons.js,style.css} (function lifecycle() in app.js renders a stage), agents/shared/skillkit/studio/tests/ (support.service, test_conformance, test_isolation, test_web), agents/shared/skillkit/studio/ADAPTERS.md"
  - "Registry, tracked and in the worktree: agents/openarm-agentbot/registry/registry.json ({nodes: [{id, slot, version, kind, status, deployable, config, evidence: [{run, seeds, n, pass, gate, split, report, failures?}]}], edges}), registry/cards/<slot>.md (## Judging, ## Flow, ## Verified parameters, ## Common failures and fixes), registry/graph_collect_packing_v2.json ({id, start, nodes: [{id, op, component, outcomes}], edges: [{src, on, dst, verifier, gt}]}); agents/shared/commons/capability/measurements/*.json; static check reference: agents/openarm-agentbot/openarm_agent/graph/exec_graph.py check_graph()"
  - "Run data, read-only, MAIN checkout only (gitignored): /home/asus/Gits/IsaacLab-GR00T/agents/openarm-agentbot/var/runs/packing/m3_skills/pouch_rounds/analysis.json ({episodes: [{task, seed, kind, success, end, path: ['plan:planned', ...], wrong_decisions}]}), .../m2_sim_prior/failure_analysis/place_design_check.json ({'<set>/<design>': {'<seed>': {cross_mm, entry_lag_mm, ...}}}, may contain NaN) and the *_check.py docstrings beside it, .../m4_collect/collect/run/episodes/<ep>_cam/NN_<node>.npz (left_rgb uint8 HxWx3). Inspect with small python snippets, never print whole files"
baseline_commit: "240188bf346a87d3af9847f5e1d0fbd12cf3b545"
branch: "task/task-010"
worktree: "/home/asus/Gits/IsaacLab-GR00T.worktrees/TASK-010"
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
  - "Goal (Human, 2026-12-22): Studio lists the analysis of each stage: S2 every library skill with its description and schematic, S3 the execution graph with explanations, S4 the CPU check data with figures and, on failure, images. This task covers S2, S3 and S4 only. S0/S1 drawings, S5-S7 views and comments are later tasks; do not build them or show disabled controls for them."
  - "Generic core: model, adapter, service, http_app and everything in web/ stay free of robot, task and project names (test_isolation stays unchanged and passes). All project knowledge lives in the adapters. web/ renders block types, never a specific skill."
  - "Honesty: every number comes from a file and each block carries source: [{file, path}] with repository-relative files. Nothing from the mockup is hard-coded. Missing data is shown as 'not run' or 'no data', never hidden and never passed. A check without a reproduced failure reads 'not reproduced'. A pass verdict is shown only when the file states or allows computing it, and the rule used is shown."
  - "Fields starting with _diag and simulator ground truth appear only in a block marked audience: auditor."
  - "Read-only feature: no writes except the existing media cache directory. Images are served only for ids the adapter returned and only from media_roots(); path escapes are refused."
  - "Malformed files give 422 with the file and field named first; no request returns a bare 500. NaN and infinity never reach JSON (use null)."
  - "Views of S2-S4 are readable even while the stage is locked; the locked status stays visible and the gate logic is unchanged."
  - "Dependencies already in env_isaaclab only; vanilla ES modules; no CDN and no http(s) URL in web/ except the SVG namespace string. Text goes into the DOM through textContent or createElementNS, never innerHTML with data. All interface strings in web/i18n.js with en and zh keys. Do not commit. Tests use TestClient in-process and small synthetic fixtures created in the test's temp root; they never need the main checkout's data."
implementation_steps:
  - "model.py: AnalysisView {stage_id, title, summary, items: [{id, label, group, status, note}], selected, blocks} and typed blocks, each with id, type, title, note, source, audience ('all' default, or 'auditor'). Types: text; kv (rows label/value/status); table (columns with numeric flag, rows, row status); image (media id, caption, tag, status); graph (nodes id/label/role normal|recovery|end|start, components, outcomes, detail; edges src/on/dst/count/recovery; total episodes); distribution (rows label/values[{id, value, highlight}], unit, threshold {value, label, direction}); motion_path (ordered points label/detail/height_m, reference lines); checklist (items label/state passed|failed|open|not_run/note); flow (failure, reproduced, designs, verdict steps). Labels supplied by an adapter may be a string or {en, zh}. Validate block shapes in one place."
  - "adapter.py: analysis(task_id, stage_id, item=None) -> AnalysisView, default raises NotSupported; analysis_media_path(task_id, stage_id, media_id) default NotSupported. service.py and http_app.py: GET /api/tasks/{tid}/stages/{stage}/analysis?item= (409 for NotSupported like the other routes, 404 for an unknown item) and GET /api/tasks/{tid}/stages/{stage}/analysis/media/{mid}, returning JPEG or PNG. Frames stored as npz arrays are converted once to JPEG in the media cache (key from path, size, mtime, array name and index; atomic replace; per-key lock; shape and dtype checked, 422 naming file and field). Use a library already installed in env_isaaclab."
  - "Packing S2: items = the registry nodes of the task's slots plus the components of its graph, grouped by kind, with status. Selected skill (default: the task's first slot, newest admitted version): text from the card's Judging section; motion_path from config approach_dz_m, pre_target_dz_m, leave_dz_m with the card's Flow text (left out when the config has no such values); image of the skill's decision node frame when present; the card's tolerance and common failure text; evidence table (run, seeds, pass/n, gate, split); capability measurements that name one of its components, if any. Resolve [ev:run] markers to plain text."
  - "Packing S3: graph block from the task's graph file, traversal counts from the configured round's episode paths (path entry 'node:outcome' followed by the next node; the last entry goes to END), recovery role from op == 'recover'. Selecting a node (item) shows kv: op, components, outcomes with destination, count per outcome, wrong decisions of that node. Checklist: every outcome has exactly one edge, no edge to an unknown node, no ground-truth edge in a deployable graph, computed from the file with the same rules as check_graph; retry budget declared or not. The graph and round file come from adapter config with sensible defaults; with no round, counts are omitted and the view says so."
  - "Packing S4: items = *_check.json files in the configured check folder with a matching *_check.py; description = first docstring paragraph of the script (parse with ast, never import or run it). Per-check presentation comes from an adapter config table (metric, unit, threshold, direction, design order, failed seeds, sample set); place_design_check is described there (metric cross_mm, threshold 9 mm, failed seeds 2025, 2017, 2005, set real60, designs as_run, clearance, paced, carry, all). For a described check: flow block, distribution per design, per-seed reproduction table for the failed seeds, and an image block for the failure frame or 'no clip recorded'. 2017's failure is judged by entry_lag_mm > 100, so failed seeds may name their own metric. For an undescribed check: its description, its top-level keys and counts, and the state 'no verdict in the file'."
  - "Toybench: minimal deterministic analysis() for one stage that uses every block type once, from fixtures, so conformance, HTTP and web tests cover the interface; other stages raise NotSupported."
  - "web/: new module web/analysis.js with one renderer per block type, following the mockup's layout, tokens and SVG drawing: source chips on top, item list on the left when there is more than one item, blocks on the right. The graph layout is computed from the graph (main path from start left to right, recovery nodes in a second row below their source, back edges on a bus below), without node names in the code; labels never overlap boxes; wide graphs scroll inside their card. Nodes are keyboard focusable buttons and select the item. Distribution dots show id and value on hover and focus; highlighted seeds are ringed. Charts have role=img with an aria-label, and a table view is available in a fold. lifecycle() in app.js calls the endpoint for any stage and falls back to the current view on 409. Four states of DESIGN section 10; dark and light; en and zh."
  - "Docs: ADAPTERS.md section 'Analysis capability' (method, block types, sources, media, honesty rules); README and config.example.yaml entries for the new packing keys."
  - "Tests: block validation; conformance for both adapters; HTTP success, 404, 409, 422 and media escape; npz conversion and cache reuse; NaN to null; traversal counts from a small synthetic round; graph checks catching a missing edge; undescribed check never shows passed; missing run data yields 'not run'; i18n parity; web module checks in the style of test_web.py."
acceptance_criteria:
  - "All validation_commands exit 0; studio tests >= 165 and all passing; test_isolation.py unchanged."
  - "On the tracked registry with no var/ data, S2 and S3 return a valid view (no counts, no frames, stated as such) and S4 states that no checks were found; nothing returns 500."
  - "With run data, S3 counts equal the counts computed from analysis.json, and S4 place_design_check gives 0 of 60 values at or below 9 mm for design all with minimum 43.0 mm (covered by an optional test that skips when STUDIO_REAL_ROOT is unset)."
  - "Every block returned by both adapters has a non-empty source or an explicit no-data state (conformance test)."
  - "Existing S0 and S1 views, proposals, episodes and gate behaviour are unchanged."
  - "Files outside allowed_paths are byte-identical to the baseline."
validation_commands:
  - "cd agents/shared/skillkit/studio && /home/asus/miniforge3/envs/env_isaaclab/bin/python -m unittest discover -s tests -v"
  - "cd agents/shared/skillkit/studio && for f in $(find web -name '*.js'); do node --check $f || exit 1; done"
  - "! grep -rEn 'https?://' agents/shared/skillkit/studio/web | grep -v 'http://www.w3.org/2000/svg'"
  - "git diff --quiet 240188bf346a87d3af9847f5e1d0fbd12cf3b545 -- agents/shared/commons agents/shared/skillkit/tools agents/shared/skillkit/examples agents/openarm-agentbot agents/shared/skillkit/studio/design agents/shared/skillkit/studio/tests/test_isolation.py workspace.yaml paths.env"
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
- Approvals: Human in chat 2026-12-22: '核准 v3 設計並直接開 TASK-010 和 TASK-011'.
- Risk: low. Read-only views and one read-only media route; no simulator, GPU, registry or hardware change.
- TASK-011 (S5-S7 views, comment drawer, comment MCP tools, direction filter) edits the same files and starts from the merged TASK-010.
