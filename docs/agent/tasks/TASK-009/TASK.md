# Task Packet — TASK-009

Written by the Orchestrator (Claude). Every field is required; write `["N/A"]` only where a field truly does
not apply (never for `allowed_paths`, `acceptance_criteria`, `validation_commands`, `stop_conditions`).
`task_id`, `baseline_commit`, `branch` and `worktree` were filled by `new-task`; do not change them.
The controller parses the first `yaml` block below: keep to plain scalars and lists of quoted strings, and
replace every `<FILL ...>` placeholder. Check it with `dual_agent.py check-packet TASK-009`.

```yaml
task_id: "TASK-009"
objective: "S1 preflight template pre-filled from S0 files and commons (skillkit preflight-init + check-preflight) with a Studio S1 gate view"
context_refs:
  - "agents/shared/skillkit/references/lifecycle.md (## S1 Preflight table: predicate liveness, camera consistency, DR coverage, reset distribution, time scale, visibility, physics vs spec, conventions; results go to var/runs/<task>/s1_preflight/report.md)"
  - "agents/shared/skillkit/tools/skillkit.py (check, readiness, walk, CLI style and exit codes: 0 ok, 3 not ready, 1 errors) and agents/shared/skillkit/tests/test_skillkit.py"
  - "agents/shared/skillkit/examples/packing_m2_pouch/ (task_card.yaml: phases[].post/timeout_s/contact/required_obs/steps, success, dr.items; sensor_manifest.yaml)"
  - "Commons, read-only: agents/shared/commons/embodiments/openarm_o6.yaml (cameras, conventions, hands notes, control rates), agents/shared/commons/environments/isaaclab30_openarm_o6.yaml (conventions.quaternion_order; no episode length), agents/shared/commons/sensors/zed2i.yaml, agents/shared/commons/sensors/openarm_proprio.yaml"
  - "Studio: agents/shared/skillkit/studio/ (readiness model and S0 gate UI in web/app.js, adapters/packing.py stage_states, DESIGN at agents/shared/skillkit/studio/design/DESIGN.md sections 4-6)"
baseline_commit: "ef91502d95df8825cae6db589994db696f177a16"
branch: "task/task-009"
worktree: "/home/asus/Gits/IsaacLab-GR00T.worktrees/TASK-009"
allowed_paths:
  - "agents/shared/skillkit/tools/skillkit.py"
  - "agents/shared/skillkit/tests/"
  - "agents/shared/skillkit/templates/s1_preflight.yaml"
  - "agents/shared/skillkit/references/lifecycle.md"
  - "agents/shared/skillkit/references/s1_preflight.md"
  - "agents/shared/skillkit/examples/packing_m2_pouch/s1_preflight.yaml"
  - "agents/shared/skillkit/SKILL.md"
  - "agents/shared/skillkit/README.md"
  - "agents/shared/skillkit/studio/README.md"
  - "agents/shared/skillkit/studio/ADAPTERS.md"
  - "agents/shared/skillkit/studio/studio/"
  - "agents/shared/skillkit/studio/web/"
  - "agents/shared/skillkit/studio/tests/"
protected_paths:
  - "agents/shared/skillkit/studio/design/"
  - "agents/shared/skillkit/examples/packing_m2_pouch/task_card.yaml"
  - "agents/shared/skillkit/examples/packing_m2_pouch/sensor_manifest.yaml"
  - "agents/shared/commons/"
  - "agents/openarm-agentbot/"
  - "agents/agentbot"
  - "engines/"
  - "workspace.yaml"
  - "paths.env"
constraints:
  - "Goal (Human, 2026-12-21): an S1 preflight template that Studio fills automatically from the S0 files (task card, sensor manifest) and the shared commons (embodiment, environment, sensor rows), leaving the human only the values that are truly missing. Every carried value says where it came from (file > key path); nothing is invented."
  - "Honesty rules: a carried value keeps its source and its original src/conf when it has them; a value that no file provides is a gap {v: null, need: '<why S1 needs it>', ask: '<question for the human>'}; thresholds that lifecycle.md does not state are src: suggested with conf low and an ev saying so. S1 results are never pre-filled: every check starts status todo with result and evidence null. Do not edit the S0 example files or commons; report their gaps instead."
  - "Errors name file and field first, status code in parentheses (D-013 rule from TASK-007): skillkit messages read '<file> > <path>: <sentence>'; Studio keeps the {error, file, path, status} envelope and 422 for malformed files."
  - "Studio architecture unchanged (core + adapters; test_isolation unchanged). Writing the generated file goes through a proposal the human approves (no direct write from Studio). Dependencies already in env_isaaclab only; no install, no CDN, no http(s) URL in web/. Do not commit. Executor TCP only 53/80/443: TestClient in-process."
implementation_steps:
  - "Schema skillkit/s1_preflight@1, documented in references/s1_preflight.md and templates/s1_preflight.yaml: top keys schema, task, generated_from (list of {file, sha256}), status (draft|ready|passed), checks. One check per row of the lifecycle.md S1 table, ids predicate_liveness, camera_consistency, dr_coverage, reset_distribution, time_scale, visibility, physics_vs_spec, conventions; each check: title, learned_from (one line from lifecycle.md), inputs (list of {name, v, from, src, conf, ev} or gap {name, v: null, need, ask}), method, pass_if {v, src, conf, ev}, result {v: null, evidence: null, run: null}, status (todo|pass|fail|n/a with reason)."
  - "skillkit.py preflight-init <task_dir> [--out PATH] [--force]: builds the file from task_card.yaml, sensor_manifest.yaml, the embodiment card named by task.embodiment, the environment card (find the commons/environments card whose embodiment matches, or config key) and commons/sensors rows cited by the manifest. Rules: predicate_liveness inputs = every phases[].post and success.deploy_predicate / grader_predicate; camera_consistency = per embodiment camera: resolution, intrinsics, extrinsic, mount, plus the manifest model and depth for the matching channel (gap when null); dr_coverage = every dr.items row (param, range, perturbs_pose) plus not_randomized; reset_distribution = task.objects and the hands' rest notes; time_scale = per phase timeout_s, their sum, control/policy rates, and the env episode length (gap: 'the env card has no episode length; S1 compares it with the summed timeouts'); visibility = per phase the camera signals in required_obs; physics_vs_spec = contact phases with object size/mass and the friction rule from not_randomized; conventions = quaternion order, world frame and hand axes from embodiment/env cards (gap when null). Default output <task_dir>/s1_preflight.yaml; refuse to overwrite without --force."
  - "skillkit.py check-preflight <file> [--json]: schema and id checks (errors), lists gaps (required) and suggested thresholds (confirm), counts todo/pass/fail; exit 0 when every check is pass or n/a with evidence, 3 when gaps or todo remain, 1 on errors. Add readiness-style JSON output {ready, required, confirm, todo, sections[...]} so Studio can reuse the gate UI."
  - "Example: run preflight-init on examples/packing_m2_pouch and commit the generated examples/packing_m2_pouch/s1_preflight.yaml unchanged (all checks todo). It must show at least these gaps from the real files: episode length, camera intrinsics/extrinsics, hand axes, wrist_R model/depth."
  - "lifecycle.md S1 section: one bullet: 'Start from skillkit.py preflight-init <task>: inputs are carried from S0 and commons with their source; fill only the listed gaps; S1 passes when check-preflight exits 0.' SKILL.md / README: one line each for the two commands."
  - "Studio: S1 stage view uses the same gate pattern as S0: banner (locked while S0 is not passed; otherwise counts of gaps, to-confirm thresholds and todo checks), one tile per check (status icon + counts), the selected check as a card: inputs table (name, value, from as file > path, source badge; gaps shown with the dashed amber slot, need and ask, and an Answer action that drafts a field proposal), method, pass_if, result/evidence fields. When the task has no s1_preflight.yaml, the view shows one action 'Generate from S0 and commons' that calls a new endpoint producing a whole-text proposal of the preflight-init output (human approves to write). Generic: adapter method stage_readiness(task_id, stage_id) (default: S0 -> existing readiness, others NotSupported); Packing implements S1 via check-preflight JSON; toybench implements one simple non-S0 stage so conformance covers it. Packing S1 status: locked while S0 not passed, needs_human while gaps/todo, passed when check-preflight exits 0; S2 locked until S1 passed."
  - "i18n en/zh for all new strings; auto-scroll to the first gap; Next-item jump pill covers S1 gaps."
  - "Tests: skillkit (preflight-init carries each source with its path; gaps for each null; refuse overwrite; check-preflight exit codes 0/3/1; malformed file -> error naming file and path), studio (stage_readiness conformance for both adapters, HTTP route, generate-proposal endpoint creates a pending proposal and writes nothing, S1/S2 status logic, web i18n parity)."
acceptance_criteria:
  - "All validation_commands exit 0."
  - "skillkit tests >= 50 and studio tests >= 135, all passing; test_isolation unchanged."
  - "preflight-init on the example reproduces the committed examples/packing_m2_pouch/s1_preflight.yaml byte for byte; every non-gap input has a from path that resolves to the cited key in the cited file (test)."
  - "check-preflight on the example exits 3 and lists at least the episode-length, camera intrinsics/extrinsic, hand-axes and wrist_R gaps."
  - "Studio: S1 shows locked/needs_human correctly; the generate endpoint creates a proposal and changes no file; no request returns 500."
  - "Files outside allowed_paths are byte-identical to the baseline."
validation_commands:
  - "/home/asus/miniforge3/envs/env_isaaclab/bin/python -m unittest discover -s agents/shared/skillkit/tests -v"
  - "cd agents/shared/skillkit/studio && /home/asus/miniforge3/envs/env_isaaclab/bin/python -m unittest discover -s tests -v"
  - "/home/asus/miniforge3/envs/env_isaaclab/bin/python agents/shared/skillkit/tools/skillkit.py check agents/shared/skillkit/examples/packing_m2_pouch"
  - "/home/asus/miniforge3/envs/env_isaaclab/bin/python agents/shared/skillkit/tools/skillkit.py check-preflight agents/shared/skillkit/examples/packing_m2_pouch/s1_preflight.yaml; test $? -eq 3"
  - "cd agents/shared/skillkit/studio && for f in $(find web -name '*.js'); do node --check $f || exit 1; done"
  - "! grep -rEn 'https?://' agents/shared/skillkit/studio/web"
  - "git diff --quiet ef91502d95df8825cae6db589994db696f177a16 -- agents/shared/commons agents/openarm-agentbot agents/shared/skillkit/examples/packing_m2_pouch/task_card.yaml agents/shared/skillkit/examples/packing_m2_pouch/sensor_manifest.yaml agents/shared/skillkit/studio/design workspace.yaml paths.env"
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
- Approvals: Human in chat 2026-12-21: '之後補一份 S1 預檢範本，讓 Studio 自動從 S0 和 commons 帶入數值，只留真正缺的給你填' and '我commit後，開 TASK-009'.
- Risk: low-medium. Additive skillkit commands, a new template and example file, and a Studio stage view; no runtime, registry, simulator or hardware change.
