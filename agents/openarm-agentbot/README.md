# openarm-agentbot — runbook

OpenArm + LinkerHand O6 Pour-Water skill system: execution graph, skill registry, deployable verifiers and recovery skills. Python package: `openarm_agent`. Full guide (in Traditional Chinese): `docs/README.md`.

## Prerequisites

`config.yaml` lists the Isaac Python, the frozen GR00T/harness snapshots, the dependency path and the service addresses. Workspace engine paths resolve through `workspace.yaml`; environment variables take precedence.

## Launch

1. Start FluxVLA on the 4090 (prints the PID; stop it with that PID when done): `tools/servers.sh vla`
2. Arms file, one arm per line: `NAME SEEDS ARGS...`. `tools/arms_v3_deploy.txt` is the deployed v3 configuration on seeds 4250–4299; copy it and change the seeds.
3. Run from any directory: `tools/chain_local.sh <arms file>`. `R` overrides the output directory (default `var/runs/chain`); `VLA_HOST` must match the arms' `--vla` address.

## Outputs

`registry/DEPLOYED.json` selects the deployed graph relative to this agent root. Registry evidence paths `runs/...` resolve under `var/`. Report sources live under `reports/`; heavy media and run outputs (`var/`) are excluded from git.
