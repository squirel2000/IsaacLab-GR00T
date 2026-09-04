# Evaluate Dexmal DM0.5 against GR00T N1.7 on OpenArm pour-water

## Why

A feasibility study of Dexmal's DM0.5 ([`agents/docs/eval-reports/2026-08-31-dm05-analysis-and-reproduction-feasibility.html`](../../../agents/docs/eval-reports/2026-08-31-dm05-analysis-and-reproduction-feasibility.html)) established three things that make an evaluation worth running, and one that makes the obvious version of it worthless.

**Worth running.** DM0.5 reports 24.90 score / 19.34% success on RoboDojo-Sim against GR00T N1.7's 2.85 / 1.31% — an 8.7× gap on a benchmark whose human-expert ceiling is only 76.03%, with non-overlapping Wilson intervals at n=2100. It also loses almost nothing under scene randomization on RoboTwin 2.0 (93.6 clean → 93.3 randomized, versus π0.5's 5.9 pp drop). If either result transfers to our robot, it matters.

**Cheap to try.** OpenDM pads every action to a fixed 32-dimensional internal space (`PadAction(32)` in all four training entry points), so our 26-dim OpenArm O6 layout needs no architecture change — `output_action_dim` is a mask. `Dexmal/DM05-SO101-Pick-Cube` is precedent for adapting the 14-dim base checkpoint to a 6-dim robot by LoRA. Our evalbot already dispatches policies through `utils/policy_client_factory.py`, whose own error message says to add an adapter there.

**Worthless as currently framed.** `n17_lr5e5_300k` scores **100/100 with zero truncations** on `Isaac-Can-Sorting-OpenArm-DexHand-v0`. The task is saturated: against a 100/100 incumbent at n=100, a challenger scoring 93–100% is statistically indistinguishable. Running DM0.5 on can-sorting can only ever produce "DM0.5 is worse"; it has no power to show it is better.

So this change evaluates on **pour-water** instead — and because pour-water saturates in simulation too, it builds a **randomized tier** of that task up front rather than treating randomization as a fallback. The gate is that the incumbent lands in a band with headroom to measure into, not merely that it is below 95%.

One caveat travels with the whole change: **DM0.5's pretraining contains no dexterous-hand data.** All seven robots registered in `opendm/constants/robot.py` use a single 1-D `GRIPPER` end-effector. The nearest public measurement is Dexora (arXiv:2605.18722), where under identical fine-tuning (100 demos/task, 50K steps) a gripper-pretrained π0 reached 26.7% against GR00T N1's 51.7% on dexterous tasks. That is π0, not DM0.5, and 12-DoF in-hand manipulation, not our 6-DoF pick-and-pour — but it is the reason this change is staged with an early kill gate rather than run straight through.

## What Changes

- **Track OpenDM as an engine.** Add `engines/vla/opendm` as a gitlink pinned to a verified commit, with an `opendm` key in `workspace.yaml` and `WS_OPENDM` in `paths.env`, matching how the repo's other engines are tracked.
- **Promote a `dm05-trainbot` agent** following the `rldx-trainbot` pattern: `charter.md`, `config.yaml`, `README.md`, and a `harness/` holding the dataset converter, the LoRA launcher, and the dimension/norm-stats registration.
- **Convert the pour-water dataset** from LeRobot v2 to OpenDM's JSONL frame format. Images stay as the existing MP4s, referenced per frame as `{"type":"video","url":...,"frame_idx":N}` — no frame extraction, so the 6.7 GB dataset does not multiply.
- **Add a DM0.5 policy adapter to evalbot.** DM0.5 serves over HTTP (`POST /v1/infer`, base64 images keyed `"1"`/`"2"`/`"3"`), while GR00T and RLDX-1 speak ZeroMQ. This is a transport adapter registered in `policy_client_factory.py`, not a new harness.
- **Establish a three-camera GR00T N1.7 baseline on pour-water.** Every existing N1.7 baseline is `pov_list: [head]`. DM0.5's base checkpoint expects three images, and the pour-water dataset already carries `camera_head` / `camera_wrist_L` / `camera_wrist_R`. Comparing a three-camera DM0.5 against a one-camera N1.7 would confound camera count with model identity, so the baseline is re-trained at three cameras.
- **Train the comparison pair in two phases, because N1.7 has no LoRA today.** Investigated mid-execution: N1.7's current pipeline (`launch_finetune.py`/`FinetuneConfig`) has no LoRA wiring — the repo's only working LoRA implementation is hard-bound to the N1.5 model class and does not run against N1.7. **Phase 1**: DM0.5 LoRA vs N1.7's default partial tune (backbone+visual frozen, projector+diffusion-head unfrozen — what every prior can-sorting baseline already used), same data, same three cameras, matched step budget — reported with the resulting confound stated plainly, the same resolution the RLDX-1 change used for the identical gap. **Phase 2**: port N1.7 LoRA support locally (the core PEFT logic is architecture-agnostic; only the entrypoint needs porting), smoke-test it, then run it on Pegasus and report it alongside Phase 1 rather than replacing it.
- **Run the comparison at 200 episodes per arm, not 100.** At n=100 the harness resolves only 15–20 pp differences (α=.05, power=.80); detecting 10 pp needs 199 per arm. The existing `target: 100` default is retained for other work and overridden here.
- **Report two metrics, not one:** final success rate, and **training steps to reach 90%**. The second directly measures pretraining benefit and is immune to the saturation problem that disqualified can-sorting.
- **Record the Linux gap in the Pegasus tooling.** `agents/tools/common/pegasus.py` validates TLS through `truststore` against the Windows certificate store, and `wifi_switch.py` is netsh/PowerShell-only. Both assume the Windows box. Running this change from `asus-4090` needs a documented Linux path.

Explicitly out of scope, with reasons:

- **Reproducing DM0.5's published benchmark numbers** (LIBERO, RoboTwin 2.0, VLA-Arena, RoboDojo-Sim). LIBERO is saturated at 97–99% and needs 769 episodes/arm to resolve 2 pp; RoboTwin needs a SAPIEN stack with no overlap with ours and has no published GR00T N1.7 column to compare against; RoboDojo runs ARX X5 / Piper and so says nothing about OpenArm. None of them informs the decision this change exists to make.
- **RoboChallenge Table30 V2.** Remote real-robot evaluation on a platform Dexmal itself operates; not runnable locally at all.
- **Reproducing DM0.5's pretraining.** The 11 embodiment-CoT tasks, the data-cleaning pipeline and the training corpus are all unreleased, and OpenDM's released training path uses action supervision only (`docs/en/data.md` states the `answer` / `conversations` fields are not used).
- **A grouped MLP action projector.** Dexora's remedy for the gripper→dexterous-hand mismatch. Held back as the documented next move if the Phase-2 gate fails, so that the gate measures the plain model.

## Capabilities

### New Capabilities

- `dm05-integration`: how DM0.5 lives in this monorepo — the OpenDM engine gitlink, the LeRobot→JSONL dataset conversion, the 26-dim `state_desc` registration, and the HTTP policy adapter that lets `run_eval.py` drive it through the existing IsaacLab task.
- `dm05-pourwater-eval`: the comparison protocol — the anti-saturation gate on the task itself, the three-camera symmetry, the two-phase LoRA approach (interim N1.7 default tune now, N1.7 LoRA once ported), the staged kill gates, and the two-metric measurement with an explicitly stated statistical power.

### Modified Capabilities

None. `openspec/specs/` is empty on this branch, so both capabilities are new.

## Impact

**Repo structure**
- `.gitmodules` untouched; `engines/vla/opendm` — new gitlink
- `workspace.yaml`, `paths.env` — new `opendm` / `WS_OPENDM` entry
- `agents/dm05-trainbot/**` — new agent (charter, config, README, harness)
- `agents/README.md` — new row in the agent table
- `artifacts/checkpoints/dm05/` — new checkpoint root with a README

**Existing code touched**
- `agents/evalbot/harness/utils/policy_client_factory.py` — register `"dm05"`
- `agents/evalbot/harness/utils/dm05_client_adapter.py` — new
- `agents/evalbot/harness/run_eval.py` — `"dm05"` branch in `server_workdir_activate()` and `server_cmd()`
- `agents/evalbot/harness/configs/dm05_openarm_o6.json` — new backend config
- `agents/evalbot/harness/configs/pegasus/dm05_openarm_o6.json` — Pegasus path variant

**Prerequisite outside this repo**
- Pegasus is reachable only through `~/bin/oa-proxy`. Access was verified on 2026-09-02: both H100s idle, 388 GB free on `/data`. Two client-side gaps must be closed first — the ASUS internal CA is absent from the Linux trust store, and `pegasus.py`'s WebSocket does not honour the SOCKS proxy, which makes every remote command fail. Both are covered in section 5 of `tasks.md`.
