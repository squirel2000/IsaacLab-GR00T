# skillkit

Method kit for agentic skill learning: from a demonstration and a task spec to an admitted skill. Agents start at
[`SKILL.md`](SKILL.md); humans can read the same file. It holds no task data.

| Need | File |
|---|---|
| Stages, gates and the failure behind each gate | [`references/lifecycle.md`](references/lifecycle.md) |
| Filling a Task Card from a demo, default values | [`references/task_card.md`](references/task_card.md) |
| Sensor Manifest and fidelity levels F0–F3 | [`references/sensor_manifest.md`](references/sensor_manifest.md) |
| Infeasible / SensorRequest exits | [`references/exits.md`](references/exits.md) |
| Choosing perception / IK / planner libraries | [`references/capability_registry.md`](references/capability_registry.md) |
| What every node declares (status, budget, monitor, symptoms, coupling, feedback) | [`references/skill_contract.md`](references/skill_contract.md) |
| Where every file goes | [`references/folder_layout.md`](references/folder_layout.md) |
| Templates | [`templates/`](templates/) |
| Filled example (Packing, from a human demo) | [`examples/packing_m2_pouch/`](examples/packing_m2_pouch/) |

```bash
python agents/shared/skillkit/tools/skillkit.py new agents/openarm-agentbot openarm-o6-pour-water --verb pour
python agents/shared/skillkit/tools/skillkit.py check agents/shared/skillkit/examples/packing_m2_pouch
python agents/shared/skillkit/tools/skillkit.py check-env agents/shared/commons/environments/isaaclab30_openarm_o6.yaml
python agents/shared/skillkit/tools/skillkit.py check-record agents/shared/skillkit/examples/packing_m2_pouch/reproduction_record.yaml
```

Division of labour: `SKILL.md` carries the procedure, `tools/skillkit.py` enforces the rules an agent must not skip
(schema, provenance, deploy-allowed signals, DR that moves poses, admission statistics), and the agent supplies
the judgement that depends on the specific demo (phases, boundaries, contact events, suggested values), each value
tagged with its source and confidence.

Optional UI: [Skill Studio](studio/README.md) uses the same files and skillkit.py checks as the source of truth.

Run `skillkit.py ready <task_dir>` to list required intake gaps and confirmations (exit 3 until ready).

- `skillkit.py preflight-init <task_dir>` carries S1 inputs from S0 and commons.
- `skillkit.py preflight-init <task_dir> --refresh` updates the inputs after S0 changed; confirmed thresholds stay, a human answer stays until S0 states a value (replaced answers are listed), a check with changed inputs goes back to todo.
- `skillkit.py check-preflight <file>` lists gaps, confirms and outstanding checks.
