# robodojo-evalbot — runbook

Gets an existing GR00T-N1.7 or OpenDM checkpoint through RoboDojo's Isaac Sim
benchmark via XPolicyLab's ready-made adapters. See `charter.md` for scope and
`../../openspec/changes/add-robodojo-xpolicylab-eval/` for the spec this
implements.

## Prerequisites

- `$WS_ROBODOJO` resolved (source `paths.env` from the workspace root)
- The `RoboDojo` conda env installed (`bash scripts/install.sh -i` from
  `$WS_ROBODOJO` — see Task 2 of the implementation plan)
- Assets downloaded (`bash scripts/init_assets.sh`)

## Set up a policy adapter environment

```bash
bash agents/robodojo-evalbot/harness/setup_policy_env.sh GR00T_N17
bash agents/robodojo-evalbot/harness/setup_policy_env.sh OpenDM
```

Creates `gr00t-n17-xpl` / `opendm-xpl` conda envs, running that adapter's own
`XPolicyLab/policy/<NAME>/install.sh`, then asserts the modern `websockets` API
imports — fails loudly before any eval is attempted if it doesn't.

## Run an eval

```bash
bash agents/robodojo-evalbot/harness/run_eval.sh eval \
  --policy-dir XPolicyLab/policy/GR00T_N17 --task stack_bowls --ckpt <name> \
  --policy-env gr00t-n17-xpl --eval-env RoboDojo --eval-num 1
```

Same arguments as `scripts/robodojo.sh eval`/`smoke`/`benchmark` — this wrapper
only adds `OMNI_KIT_ACCEPT_EULA=YES` and requires distinct `--policy-env`/
`--eval-env`.

## Outputs

- Per-eval `_result.json` + camera MP4s → `$WS_ROBODOJO/eval_result/RoboDojo/<task>/...`
- Sweep summary → `$WS_ROBODOJO/eval_result/RoboDojo/_summary.md`, copied into
  `var/reports/` for anything meant to be kept past the next sweep.

## GPU budget

One eval = one Isaac Sim instance + one policy server. Keep concurrent sweeps to
what fits in VRAM on this machine; use `--gpu-ids` for a balanced multi-GPU split
only if more than one GPU is available.
