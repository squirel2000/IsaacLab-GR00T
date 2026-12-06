# Tasks

## 1. Track RoboDojo as an engine

- [ ] 1.1 Gitlink `engines/bench/RoboDojo` at commit `ee67a14` (the commit this proposal's pilot validated at `~/Gits/RoboDojo`), tracked as a gitlink with no `.gitmodules` entry, matching how this repo's other engines are tracked. RoboDojo's own `XPolicyLab/`, `third_party/IsaacLab`, `third_party/curobo` submodules travel with it — do not register them separately in this repo.
- [ ] 1.2 Add a `robodojo: engines/bench/RoboDojo` key to `workspace.yaml` and a matching `WS_ROBODOJO` export to `paths.env`.
- [ ] 1.3 Verify `WS_ROBODOJO` resolves correctly when `paths.env` is sourced from a subdirectory.

## 2. Re-validate the pilot from the new path

The pilot already proved every command below works, at `~/Gits/RoboDojo` (a throwaway checkout outside this repo). This section re-runs it from `$WS_ROBODOJO` as the promotion's regression check — same bar as `add-rldx1-cansorting-eval` task 2.6.

- [ ] 2.1 From `$WS_ROBODOJO`, run `bash scripts/install.sh -i`. Builds its own `RoboDojo` conda env (Python 3.11 — cannot reuse `.venv-pegasus`), its own vendored Isaac Sim 5.1 / IsaacLab fork / CuRobo. Resumable per-step (`--from isaacsim`, etc.) if any stage fails. Confirm `cmake`/`build-essential`/`ffmpeg` are already installed system-wide first, or this step will need `sudo` interactively.
- [ ] 2.2 `bash scripts/init_assets.sh` (needs `git-lfs`), then `python utils/update_embodiment_config_path.py`. Confirm free disk before running — the pilot's asset bundle alone was 39GB.
- [ ] 2.3 Create a dedicated policy-side env, separate from `RoboDojo` (design.md Decision 3): `conda create -n demo-policy python=3.11 -y`, then `conda run -n demo-policy pip install -e $WS_ROBODOJO/XPolicyLab`. If pip resolves `websockets` down to a version below 14 (it should resolve to 17.x here, since this fresh env has no `isaacsim-kernel` pin to fight), verify with `python -c "import websockets.asyncio.server"`.
- [ ] 2.4 Run `bash scripts/robodojo.sh doctor --policy-dir XPolicyLab/policy/demo_policy` (no skip flags). Expect a clean pass (`fail=0`) once 2.1–2.3 are done — the pilot's own run reported `pass=17 warn=2 fail=0`.
- [ ] 2.5 `OMNI_KIT_ACCEPT_EULA=YES conda run -n RoboDojo bash scripts/robodojo.sh eval --policy-dir XPolicyLab/policy/demo_policy --task stack_bowls --ckpt demo --policy-env demo-policy --eval-env RoboDojo --eval-num 1`. Confirm `_result.json` (`success_rate: 0.0` is correct for the zero-action policy) plus 3 camera `episode_*.mp4` files appear under `eval_result/RoboDojo/stack_bowls/...`, matching the pilot's own result.

## 3. Stand up agents/robodojo-evalbot

- [ ] 3.1 Create `agents/robodojo-evalbot/` with `charter.md`, `config.yaml`, `README.md` following the `evalbot` pattern (see `agents/evalbot/charter.md` for the shape: Mission / Engines used / Owns / Boundaries / Handoffs). Register it in `agents/README.md`.
- [ ] 3.2 Write `agents/robodojo-evalbot/harness/setup_policy_env.sh <ADAPTER_NAME>`: creates a conda env named `<adapter>-xpl`, runs that adapter's own `install.sh`, then asserts `python -c "import websockets.asyncio.server"` succeeds in it — fail loudly if not, rather than letting a later eval hang on the import error from design.md's bug 1.
- [ ] 3.3 Write `agents/robodojo-evalbot/harness/run_eval.sh`: a thin wrapper around `scripts/robodojo.sh` that always exports `OMNI_KIT_ACCEPT_EULA=YES` and requires explicit `--policy-env` / `--eval-env` arguments (never defaults both to the same env). Comment both fixes inline with the failure they prevent, per this repo's convention (see `agents/rldx-trainbot/harness/patch_libero_venv.sh` for the pattern of one comment per defect, one defect per fix).
- [ ] 3.4 Re-run task 2.5 through the new `run_eval.sh` wrapper instead of the raw commands, to confirm the harness itself works before building on it.

## 4. Wire a real GR00T-N1.7 checkpoint through XPolicyLab

- [ ] 4.1 Pick a checkpoint from `artifacts/checkpoints/gr00t/` (see design.md's Open Questions for how to choose one). Read `XPolicyLab/utils/checkpoint_resolver.py`'s resolution precedence, then set `checkpoint_path` in `$WS_ROBODOJO/XPolicyLab/policy/GR00T_N17/deploy.yml` to the checkpoint's absolute path — do not copy the weights.
- [ ] 4.2 `bash agents/robodojo-evalbot/harness/setup_policy_env.sh GR00T_N17` (per task 3.2), creating `gr00t-n17-xpl`. Follow `XPolicyLab/policy/GR00T_N17/INSTALLATION.md` for any extra steps beyond the generic adapter install.
- [ ] 4.3 Smoke-eval one task: `run_eval.sh --policy-dir XPolicyLab/policy/GR00T_N17 --task stack_bowls --ckpt <name> --policy-env gr00t-n17-xpl --eval-env RoboDojo --eval-num 1`. Expect a low but non-zero, non-crashing score — this step validates wiring, not model quality (see design.md Risks).

## 5. Local benchmark sweep

- [ ] 5.1 Run a bounded first pass: `bash scripts/robodojo.sh benchmark --policy-dir XPolicyLab/policy/GR00T_N17 --ckpt <name> --policy-env gr00t-n17-xpl --eval-env RoboDojo --dimension generalization --eval-num native --seed 0` (one dimension, not all 54 tasks) to measure wall-clock and VRAM before committing to the full sweep.
- [ ] 5.2 Run the full sweep (`--eval-num native`, all dimensions, `--seed 0`) if 5.1's timing is acceptable; otherwise use `--gpu-ids` for a balanced multi-GPU split if more than one GPU is available.
- [ ] 5.3 `bash scripts/robodojo.sh summarize`; save `eval_result/RoboDojo/_summary.md` and record it in the report (task 6.1).
- [ ] 5.4 Repeat 4.1–5.3 for `policy/OpenDM` against a checkpoint from `engines/vla/opendm` (the same family as the live leaderboard #1, DM0.5).

## 6. Report and decide

- [ ] 6.1 Write up both checkpoints' scores next to the research report's live leaderboard snapshot (top-10 table). State explicitly that neither checkpoint was co-trained on RoboDojo's own data, so a low score reflects a training-distribution mismatch, not the training pipeline's quality.
- [ ] 6.2 Decide, per the research report's open "why" question (external credibility vs. a DM0.5 sanity check vs. something else), whether a co-training run on RoboDojo's own downloadable data — the actual Value-A bet — and/or an eventual official leaderboard PR are worth pursuing. This proposal's scope ends at "wired and producing real numbers," not at "on the leaderboard."
