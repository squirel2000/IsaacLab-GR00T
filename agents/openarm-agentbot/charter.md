# openarm-agentbot — charter

## Mission

Execute and evaluate OpenArm manipulation graphs with registered skills, deployable verifiers and controlled recovery.

## Engines used (workspace.yaml keys)

- `isaaclab`: simulator and robot task dependencies.
- `eval_harness`: VLA integration defaults; frozen snapshot selected by environment.

## Owns

`openarm_agent/`, `registry/`, `tools/`, `docs/`, `reports/` and ignored runtime outputs in `var/`.

## Boundaries

The normal path uses no LLM; an LLM is called only on failure (L3 repair) or to propose graph edits, which pass the gate and simulation admission before a person changes `registry/DEPLOYED.json`. Simulator ground truth is used for scoring only, never for decisions.
