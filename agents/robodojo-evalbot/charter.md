# robodojo-evalbot — charter

## Mission

Get existing GR00T-N1.7 / OpenDM checkpoints (from `engines/vla/Isaac-GR00T` /
`engines/vla/opendm`) running through RoboDojo's own Isaac Sim tasks via their
ready-made XPolicyLab adapters (`GR00T_N17`, `OpenDM`) — no new adapter code,
configuration only. Since neither checkpoint is trained for RoboDojo's own
ARX X5/Gemini 305/Piper X embodiments (both are OpenArm O6 checkpoints), this is
scoped as a cross-embodiment wiring/API sanity check on a handful of tasks, not a
54-task capability sweep. Owns the install/asset lifecycle, the checkpoint-mount
convention (mount, never copy), and the two environment fixes RoboDojo's pilot
found: the per-adapter `websockets` split and the non-interactive Isaac Sim EULA.

Note: `engines/vla/Isaac-GR00T_n1d7` is slated for deletion — `isaac_gr00t`
(`engines/vla/Isaac-GR00T`) is the canonical N1.7 source this agent depends on.

## Engines used (resolved via workspace.yaml keys)

- `robodojo` — `engines/bench/RoboDojo`, pinned `ee67a14`. Vendors its own Isaac Sim
  5.1 / IsaacLab fork / CuRobo via submodule — does **not** attach to `isaaclab`
  (`engines/sim/IsaacLab`). A second, independent Isaac Sim install.
- `gr00t_checkpoints` (`artifacts/checkpoints/gr00t/`) — mounted by reference into
  `XPolicyLab/policy/GR00T_N17/deploy.yml`'s `model_dir`.
- `opendm` (`engines/vla/opendm/checkpoints/`) — mounted by reference into
  `XPolicyLab/policy/OpenDM/deploy.yml`'s `model_path`.

## Owns

- `harness/setup_policy_env.sh <ADAPTER_NAME>` — creates `<adapter>-xpl`, runs that
  adapter's own `install.sh`, asserts `import websockets.asyncio.server` succeeds.
- `harness/run_eval.sh` — wraps `scripts/robodojo.sh eval`/`smoke`/`benchmark`,
  always exporting `OMNI_KIT_ACCEPT_EULA=YES` and requiring explicit
  `--policy-env`/`--eval-env`.

## Boundaries

- Never installs a policy adapter's package into the `RoboDojo` sim conda env
  (`websockets>=14` vs `==12.0` — see Notes).
- Never copies checkpoint weight files into `engines/bench/RoboDojo` — mount by
  path or symlink only.
- Does not open a leaderboard PR as a side effect of a local sweep — that decision
  is recorded separately, with its own stated reason.
- Does not touch `agents/evalbot` or any existing OpenArm evaluation path. Fully
  additive.

## Notes

- `websockets>=14` (XPolicyLab policy-server code, `client_server/ws/model_server.py`)
  and `websockets==12.0` (Isaac Sim's bundled stack, re-pinned by RoboDojo's own
  `install.sh` `pin_runtime_deps()`) cannot share one conda env. Every adapter gets
  its own env; never shared with `RoboDojo`.
- Isaac Sim's first-launch EULA prompt is interactive unless
  `OMNI_KIT_ACCEPT_EULA=YES` is in the process env — it does not persist across
  shells, so every launch script exports it itself.
- Second Isaac Sim install: budget ~30–90 min and the pilot's 39GB asset bundle
  alone, on top of `engines/sim/IsaacLab`'s own footprint.

## Handoffs

- Sweep results + `_summary.md` → recorded in a report next to the research
  report's live leaderboard snapshot (see `openspec/changes/add-robodojo-xpolicylab-eval/`).
- The leaderboard-PR go/no-go decision is out of this agent's scope — deferred to
  whoever owns that call after reading the report.
