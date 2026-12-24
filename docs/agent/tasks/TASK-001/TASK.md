# Task Packet — TASK-001

Written by the Orchestrator (Claude). Every field is required; write `["N/A"]` only where a field truly does
not apply (never for `allowed_paths`, `acceptance_criteria`, `validation_commands`, `stop_conditions`).
`task_id`, `baseline_commit`, `branch` and `worktree` were filled by `new-task`; do not change them.
The controller parses the first `yaml` block below: keep to plain scalars and lists of quoted strings, and
replace every `<FILL ...>` placeholder. Check it with `dual_agent.py check-packet TASK-001`.

```yaml
task_id: "TASK-001"
objective: "D6: write the portable skill package (OpenSauce-derived) into agents/skillkit: contract applies_when, environment interface card, transfer intake, draft-at-first-success distillation, reproduction records, with checkers and tests"
context_refs:
  - "agents/skillkit/SKILL.md"
  - "agents/skillkit/references/skill_contract.md"
  - "agents/skillkit/references/lifecycle.md"
  - "agents/skillkit/tools/skillkit.py"
  - "agents/openarm-agentbot/openarm_agent/registry/cards.py"
  - "docs/research/reports/agentic-skill-system-details.html (section id=portable)"
baseline_commit: "d51db5d518384aeb8d27245bdaeec82d74a81f9c"
branch: "task/task-001"
worktree: "/home/asus/Gits/IsaacLab-GR00T.worktrees/TASK-001"
allowed_paths:
  - "agents/skillkit/"
  - "agents/commons/environments/"
  - "agents/commons/README.md"
  - "agents/openarm-agentbot/openarm_agent/registry/cards.py"
  - "agents/openarm-agentbot/openarm_agent/tests/test_cards.py"
  - "agents/openarm-agentbot/registry/cards/pick.pouch.m2_qlatch.md"
  - "agents/openarm-agentbot/registry/cards/place.tray.md"
  - "agents/openarm-agentbot/docs/SKILL_LIBRARY_RUNBOOK.md"
protected_paths:
  - "agents/openarm-agentbot/registry/registry.json"
  - "agents/openarm-agentbot/registry/graph_*.json"
  - "agents/openarm-agentbot/registry/DEPLOYED.json"
  - "agents/openarm-agentbot/openarm_agent/runtime/"
  - "agents/commons/failures/"
  - "agents/commons/recovery_taxonomy.yaml"
  - "agents/commons/embodiments/"
  - "engines/"
  - "agents/agentbot"
constraints:
  - "Background: decision D6 (report https://claude.ai/artifact/6Mdz6dus5swdyWtQn6RXpb section 6 and details section 11) adopts five ideas from OpenSauce (arXiv 2612.17072): a skill = portable task knowledge (applicability conditions, strategy, failures and fixes, reference code) + a per-platform environment interface (interface, conventions, limits, failure behaviour); transfer to a new platform or object checks applicability, decides reuse/adapt/reimplement per phase, rebinds numbers, iterates on failure codes, and leaves a reproduction record. Our existing gates (S1 preflight, S4 offline CPU check, S7 fresh seeds + DR + Wilson lower bound, leak-check) stay unchanged; OpenSauce's freeze-at-first-success is used only as the moment to write a card DRAFT, never as admission."
  - "The worktree has no engines/sim/IsaacLab checkout: before running openarm_agent tests or skill_lint, export OPENARM_GR00T_SCRIPT_ROOT=/home/asus/Gits/IsaacLab-GR00T/engines/sim/IsaacLab/scripts/gr00t_script (read-only use of the main checkout), as the validation commands do."
  - "Python: stdlib + PyYAML only (already used by skillkit.py and cards.py). No new dependencies. Run everything with /home/asus/miniforge3/envs/env_isaaclab/bin/python."
  - "Backward compatible: every existing card, contract and task card that passes today must still pass. applies_when and transfer are OPTIONAL; their absence is never an error (at most a warning where stated below)."
  - "Write English in code, YAML comments and agents/skillkit docs (match the existing style: short sentences, tables, no marketing). Do not invent facts about the robot or simulator: any value not read from a file in this repo is null, and every value read from code cites file:line in an ev/source field."
  - "Do not edit registry.json, graph files, DEPLOYED.json, runtime code, commons/failures, recovery_taxonomy or embodiment cards. Do not run any simulator or GPU job. Do not commit."
implementation_steps:
  - "Contract applies_when. In agents/skillkit/references/skill_contract.md add a row to the section 1 table for `applies_when`: design-time applicability conditions used when the skill is transferred to another platform or object (not the runtime `pre`): a list of mappings {id, cond, check, src, ev}; id unique snake_case; cond one sentence; check names the deploy-allowed signal, node, tool or spec that decides it; src from the Task Card src enum (demo_video, demo_glove, demo_tracker, demo_depth, robot_traj, script, spec, measured, prior, suggested, human). Add a new section '6. Portable package and environment interface' explaining: card sections Flow, Common failures and fixes and the contract (except binding/couples) are the portable package and state strategy in object-relative quantities; Verified parameters and contract.binding are the per-object/per-platform binding; the platform side lives in an environment interface card (agents/commons/environments/<id>.yaml); cite OpenSauce arXiv 2612.17072 once."
  - "cards.py (agents/openarm-agentbot/openarm_agent/registry/cards.py): add constant APPLIES_SRC with the src enum above; keep CONTRACT_KEYS unchanged (applies_when stays optional). In contract_errors, when 'applies_when' is present validate: it is a list; each item is a mapping with non-empty id, cond and check; ids are unique within the contract; src is in APPLIES_SRC. Error strings follow the existing pattern f'{name}: applies_when ...'. Add tests to openarm_agent/tests/test_cards.py: a valid applies_when passes; duplicate id, missing cond, missing check and unknown src each produce exactly one error naming the problem; a contract without applies_when still has no error. Keep the expected warnings of test_card_build_check_and_preserve_hand_bytes unchanged."
  - "Draft applies_when in the two draft contracts (registry/cards/pick.pouch.m2_qlatch.md and place.tray.md, inside the existing ## Contract yaml block, directly after `agent_stepped`), exactly these entries, each with ev: 'draft 2026-12-21 (D6); review with the card'. pick.pouch.m2_qlatch: (1) id flat_pouch_on_table, cond 'a flat soft pouch lies film side up on the table inside the head camera view', check 'perception.pouch_sam3 returns a mask and a fitted pouch frame', src spec; (2) id pinch_reachable, cond 'the planned pinch pose and its approach are IK-feasible for the picking arm and clear of the tray wall', check 'IK solution of the pick plan before execution', src script; (3) id two_finger_pinch, cond 'the hand closes thumb and index on the pouch edge (O6 pinch, no suction)', check 'agents/commons/embodiments/openarm_o6.yaml hands', src spec. place.tray: (1) id pouch_held, cond 'a pouch is held in a pinch at the end of carry', check 'verifier.pouch_carry reports carried', src script; (2) id tray_visible, cond 'the tray is detected in the head camera before the place plan', check 'tray detection of the place plan (tray_gate phase)', src script. Change nothing else in the cards."
  - "Environment interface card. Add agents/skillkit/templates/env_interface.yaml with schema skillkit/env_interface@1 and keys: schema, id, status (proposed|confirmed), embodiment (path to agents/commons/embodiments/<robot>.yaml), platform {kind: sim|real, stack, version}, interface (list of {name, signature, returns, frame, units, raises, source}), conventions {world_frame, units, quaternion_order, camera_convention, gripper}, limits {workspace, tcp_speed_mps, joint_vel_rad_s, grip_force_n} each {v, src, ev}, failure_behavior (list of {call, condition, result, source}), sim_only (list of channels that exist only in simulation, fidelity F0, never on the deploy path), evidence (list). Comment every key. Create agents/commons/environments/isaaclab30_openarm_o6.yaml (status proposed) for the Packing stack (Isaac Lab 3.0 / Newton, openarm_agent robo_api): fill interface from the public methods of the main robot API class in agents/openarm-agentbot/openarm_agent/runtime/robo_api.py (name, signature and returns as written there, source file:line); conventions from agents/commons/embodiments/openarm_o6.yaml (quaternion_order xyzw for Isaac Lab 3.0); failure_behavior from the exceptions raised in robo_api.py / errors.py (source file:line); limits only where a constant exists in code (cite it), else v: null; sim_only lists the simulator-truth channels you find referenced as ground truth or _diag (cite). Add a short agents/commons/environments/README.md (what the folder holds, one file per platform, who confirms) and one line about environments/ in agents/commons/README.md."
  - "skillkit.py: add subcommand `check-env <file>`: schema matches; required keys present; status in (proposed, confirmed); embodiment path exists relative to the repo root (find the root by walking up from the file to the directory containing workspace.yaml); interface non-empty and each item has name and returns; each limits entry is a mapping with key v (null allowed -> warning 'limit <k> not set'); sim_only is a list (empty -> warning). Same output format and exit codes as `check`."
  - "Transfer intake in the Task Card. In templates/task_card.yaml add an optional commented section `transfer:` (only when an admitted skill of the same verb family exists): from {skill, version, env}, to_env, applicability (list of {id, verdict: met|unmet|uncertain, ev, replacement}), phases (list of {id, decision: reuse|adapt|reimplement, why}). In skillkit.py `check`, when card['transfer'] is present: from.skill and from.version non-empty; to_env non-empty; each applicability item has id, verdict in the enum and non-empty ev; verdict unmet requires a non-empty replacement (keep the intent, new means); verdict uncertain adds an open question; phases must contain each card phase id exactly once with decision in the enum and a non-empty why. Absent transfer: no new message."
  - "Reproduction record. Add templates/reproduction_record.yaml (schema skillkit/reproduction_record@1): skill, version, verb, env, date, transfer_of (the source skill/version, or null for a same-platform rerun), applicability (as in transfer), phases (as in transfer), changes (list of {what, from, to, ev}), cost {agent_wall_h, tokens_m, sim_gpu_h, rounds} (numbers or null), outcome {split: dev|admission, seeds, success 'k/n', wilson_lb, dr}, new_failure_codes (list), evidence (list of paths or run ids). Location documented as agents/<agent>/registry/records/<slot>/<version>/<date>_<env>.yaml. Add `check-record <file>` to skillkit.py: schema and keys; outcome.success parses as k/n with 0<=k<=n; wilson_lb equals wilson_lower(k, n) within 0.005; split in enum; dr is on/true; every new_failure_codes entry exists in agents/commons/failures/<verb>.yaml (resolve the repo root as in check-env); each cost value null -> one warning 'cost not recorded: <k>'; an admission split with dr off is an error. Add a real example agents/skillkit/examples/packing_m2_pouch/reproduction_record.yaml built only from registry.json: skill pick.pouch.tie_bag, version pick.pouch.tie_bag.v1, verb pick, env isaaclab30_openarm_o6, transfer_of pick.pouch.m2_qlatch.v2, phases all reuse (the evidence says the Q-Latch M2.3c design was run as it is), changes [], outcome from evidence run packing_tie_s1 (split dev, seeds 1200-1219, success 20/20, dr on, wilson_lb computed), cost all null, evidence [packing_tie_s1, its report path]; mention in examples/packing_m2_pouch/README.md that it is a dev-split record, not admission."
  - "Docs. agents/skillkit/SKILL.md: add rows to the 'Documents, one job each' table for the environment interface card and reproduction records; add a subsection 'S0 by transfer' after 'S0: drafting the Task Card from a demo' (when an admitted same-verb skill exists: copy its applies_when, mark each met/unmet/uncertain with evidence against the target env card, decide reuse/adapt/reimplement per phase, use the demo only to confirm the phase order, then S1-S8 as usual; distilled skills from a related task help, unrelated ones hurt - OpenSauce saw 88.5 -> 74.6 %); add hard rules 13 (portable vs binding: strategy in object-relative quantities, numbers only in binding; transfers go through applicability + per-phase decisions; card draft at the first full rehearsal success, frozen only at admission; sibling tasks of one family are distilled jointly into one card) and 14 (every reuse on a new platform or object writes a reproduction record bound to the skill version, with cost; `skillkit.py check-record` 0 errors); extend 'Where files go' with agents/commons/environments/ and agents/<agent>/registry/records/. references/lifecycle.md: S0 transfer bullets; S5 bullet 'first full success -> card draft (Review: draft) with Flow, Common failures and fixes, applies_when; freeze only at S7'; S8 bullets for joint distillation and reproduction records. references/folder_layout.md and references/task_card.md: the new files and the transfer section. templates/round_report.md: a 'Cost:' line (agent wall h, tokens, sim GPU h). agents/skillkit/README.md: list the two new subcommands. agents/openarm-agentbot/docs/SKILL_LIBRARY_RUNBOOK.md: in the Appendix A card template contract example add an applies_when example entry, and one sentence in section 4.1 that reuse on another platform/object writes registry/records/... checked by skillkit.py check-record."
  - "Tests. Create agents/skillkit/tests/test_skillkit.py (unittest, stdlib + yaml, importing tools/skillkit.py via importlib from its path) covering: wilson_lower values 50/50 -> 0.929 and 20/20 -> 0.839 (3 decimals); check on examples/packing_m2_pouch still 0 errors; transfer: valid passes, bad verdict, unmet without replacement, a phase missing from phases, a duplicated phase each give an error, uncertain gives an open question; check-env on the new isaaclab30 card 0 errors and on a temp copy without interface 1 error; check-record on the example 0 errors and with a wrong wilson_lb, k>n, an unknown failure code, or admission with dr off each 1 error. Tests write only to tempfile directories."
acceptance_criteria:
  - "All validation_commands exit 0."
  - "test_skillkit.py has at least 14 test cases and all pass; test_cards.py and test_skill_lint.py pass with at least 3 new applies_when tests."
  - "`skillkit.py check agents/skillkit/examples/packing_m2_pouch` reports ERRORS: 0 (unchanged behaviour for a card without transfer)."
  - "`skillkit.py check-env agents/commons/environments/isaaclab30_openarm_o6.yaml` and `skillkit.py check-record agents/skillkit/examples/packing_m2_pouch/reproduction_record.yaml` each report ERRORS: 0; every interface and failure_behavior entry in the env card has a source file:line that exists in the worktree."
  - "skill_lint (python -m tools.skill_lint run in agents/openarm-agentbot) exits 0 and its registry/build-cards/leak-check rows show 0 errors; the two draft contracts carry the applies_when entries listed in the steps and nothing else in those cards changed."
  - "git diff touches only allowed_paths; registry.json, graph files, DEPLOYED.json and runtime code are byte-identical to the baseline."
validation_commands:
  - "/home/asus/miniforge3/envs/env_isaaclab/bin/python -m unittest discover -s agents/skillkit/tests -v"
  - "export OPENARM_GR00T_SCRIPT_ROOT=/home/asus/Gits/IsaacLab-GR00T/engines/sim/IsaacLab/scripts/gr00t_script && cd agents/openarm-agentbot && /home/asus/miniforge3/envs/env_isaaclab/bin/python -m pytest -p no:cacheprovider -q openarm_agent/tests/test_cards.py openarm_agent/tests/test_skill_lint.py"
  - "export OPENARM_GR00T_SCRIPT_ROOT=/home/asus/Gits/IsaacLab-GR00T/engines/sim/IsaacLab/scripts/gr00t_script && cd agents/openarm-agentbot && /home/asus/miniforge3/envs/env_isaaclab/bin/python -m tools.skill_lint"
  - "/home/asus/miniforge3/envs/env_isaaclab/bin/python agents/skillkit/tools/skillkit.py check agents/skillkit/examples/packing_m2_pouch"
  - "/home/asus/miniforge3/envs/env_isaaclab/bin/python agents/skillkit/tools/skillkit.py check-env agents/commons/environments/isaaclab30_openarm_o6.yaml"
  - "/home/asus/miniforge3/envs/env_isaaclab/bin/python agents/skillkit/tools/skillkit.py check-record agents/skillkit/examples/packing_m2_pouch/reproduction_record.yaml"
expected_artifacts:
  - "diff"
  - "test evidence"
  - "handoff report"
stop_conditions:
  - "out-of-scope change required"
  - "unsafe or destructive operation required"
  - "spec / plan conflict"
  - "unresolved blocker"
```

## Notes (not parsed)
- Risk level and approvals obtained: low (docs, templates, an optional contract field and new checker subcommands; no runtime, registry or simulator change). The Human asked for it in chat on 2026-12-21: 'D6 寫進 skillkit'.
- Simplified single-agent mode? No.
