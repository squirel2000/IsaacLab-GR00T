# FluxVLA on Pour-Water: Multi-Model Fine-Tune + IsaacLab Comparison — Design

## Context

The team wants to fine-tune several VLA families on **our own** pour-water data
(OpenArm + LinkerHand O6, `Isaac-Pour-Water-OpenArm-DexHand-v0`) and compare them, in
**our own** IsaacLab scene, against the existing **Isaac-GR00T N1.7 baseline**.
[FluxVLA](https://github.com/FluxVLA/FluxVLA) (LimX Dynamics, Apache-2.0,
arXiv:2609.17210) is a single training + inference framework that ships native
implementations of GR00T N1.5/N1.7, π0/π0.5, SmolVLA, OpenVLA, FastWAM, DreamZero,
DiT4DiT and Cosmos3 (Nano/Super/Edge). Using it lets several candidates be trained by one
trainer with one data pipeline, instead of integrating each upstream repo separately.

This spec is **independent of** `docs/superpowers/specs/2026-09-18-vla-trainbot-model-plugin-pipeline-design.md`
(DM0.5 vs GR00T-N1.7 in vla-trainbot). FluxVLA does **not** support DM0.5, so it does not
replace that work; it widens the candidate set. Nothing here modifies vla-trainbot.

### What already exists

- **Pour-water dataset**: `datasets/OpenArm_O6_PourWater_Sim_Dataset_0519/` — LeRobot
  **v2.0**, 1000 successful episodes, 989,990 frames, 30 fps, 1 task
  (`"take the mug on the mug mat, and pour water from the bottle into the mug."`).
  `observation.state` and `action` are both 26-D in the order
  `left_arm(7) · right_arm(7) · left_hand(6) · right_hand(6)`. Three cameras
  `observation.images.{head,wrist_L,wrist_R}`, 480×640, codec `mp4v`. Has GR00T
  `modality.json`, `stats.json`, `relative_stats.json`.
- **evalbot's adapter pattern**: `agents/evalbot/harness/utils/policy_client_factory.py`
  selects one of `gr00t_client_adapter.py` (ZMQ), `dm05_client_adapter.py` (HTTP),
  `rldx_client_adapter.py`, `starvla_client_adapter.py`. The IsaacLab rollout loop only
  calls `get_action(obs)` / `reset()`. Adding a policy = adding an adapter + registering it.
- **FluxVLA serving** (`fluxvla/engines/runners/serving/zmq_server.py`): ZMQ REP,
  msgpack (default) or protobuf. Endpoints `ping`, `predict_action`, `reset`,
  `get_status`, `kill`. `predict_action` takes an obs dict of
  `{<img_key>: HWC uint8, 'qpos': float32[D], 'task_description': str}`
  (see `PrivateInferenceDataset.__call__`, `fluxvla/datasets/parquet_dataset.py:669`),
  runs the config's inference transform pipeline, and returns an already **denormalized**
  action chunk. Images are JPEG-compressed on the wire only for keys in
  `serializers.JPEG_KEYS` (`cam_high`, `cam_left_wrist`, `cam_right_wrist`,
  `agentview_image`, …); other image keys are sent raw via `np.save`.
- **FluxVLA custom-embodiment precedent**:
  `configs/gr00tn17/gr00tn17_qwen3vl_2b_franka_dual_qpos_full_finetune.py` (dual Franka,
  3 cameras, per-limb modality keys, relative arm / absolute gripper actions, quantile
  stats) and `configs/cosmos3/cosmos3edge_aloha_policy_finetune.py` (Aloha, 14-D).
  DiT4DiT currently ships only LIBERO and RoboCasa configs; its RoboCasa GR1 config
  (29-D, dual arm + Fourier dexterous hands, padded to 32-D action / 64-D state,
  horizon 16) is the closest template for our 26-D dual-arm + dex-hand layout.

## Goals

1. Vendor FluxVLA as an isolated engine with its own environment, without touching any
   existing engine or agent environment.
2. Fine-tune on the pour-water dataset, in three **gated phases** — each phase starts
   only after the previous one passes its gate:
   - **Phase A — FluxVLA GR00T N1.7** (`gr00tn17_qwen3vl_2b_*`), a framework-parity
     control vs. the Isaac-GR00T N1.7 baseline. **Gate A:** FluxVLA GR00T N1.7's success
     rate is comparable to the Isaac-GR00T N1.7 baseline (95% Wilson intervals overlap on
     the same scene variant and episode count). If not, the gap is diagnosed
     (normalization, action representation, horizon, cameras) before anything else runs.
   - **Phase B — FluxVLA DiT4DiT** (Cosmos-Predict2.5-2B based; best RoboCasa GR1 result,
     57.25% project-reported), added as a second comparison reference. **Gate B:** trains
     and evaluates end-to-end with no framework-level issues.
   - **Phase C — FluxVLA Cosmos3-Edge** (edge-deployment candidate), considered only after
     Gates A and B pass. Out of scope for the first implementation plan.
3. Evaluate each checkpoint in our IsaacLab pour-water scene through evalbot, under the
   same measurement rules as the baseline, and produce one comparison table.

## Non-Goals

- No vla-trainbot integration (no `models/fluxvla_*` plugin). Training is launched by
  hand this round; automation is a follow-up once one model has been proven end-to-end.
- No porting of IsaacLab into FluxVLA's evaluators (`BaseEvalRunner` subclasses).
  IsaacLab stays the simulator owner; FluxVLA is only a policy server.
- No RTC / trajectory post-processing evaluation. evalbot's rollout is synchronous (the
  sim waits for the policy), so chunk-boundary discontinuity from inference latency does
  not occur in this setup; RTC can only be judged on hardware or with injected latency.
- No RoboCasa / LIBERO benchmarking beyond the optional install sanity gate in Step 0.
- No changes to Isaac-GR00T, the GR00T N1.7 baseline checkpoints, or `datasets/` in place.

## Decisions

### Step 0 — Placement and environment

- **Location: `engines/vla/FluxVLA`** as a gitlink (same as `opendm`, `starVLA`), **not**
  `engines/bench/`: FluxVLA is a training/inference framework, not a benchmark with its
  own tasks. Add `fluxvla: engines/vla/FluxVLA` to `workspace.yaml`.
- Pin the upstream commit (at time of writing `3fe5d10`, 2026-09-23).
- Dedicated conda env `fluxvla` (Python 3.10) via `scripts/install_env.sh`, using the
  `real-only` profile with `--skip-robocasa` for the asus-4090 serving box, and the full
  training profile on Pegasus. Never install into the Isaac-GR00T / IsaacLab envs.
- **Optional sanity gate:** download `gr00t_n17_native_robocasa_full_finetune_bs512` and
  `dit4dit_robocasa_full_data_full_finetune_bs64`, run a reduced RoboCasa GR1 eval
  (the 6 in-distribution tasks — Cabinet/Drawer/Microwave — × 50 trials) and check the
  results fall within the 95% Wilson interval of the README numbers (GR00T N1.7: 53/51/47%;
  DiT4DiT: 63/52/59%). This only proves the install and checkpoint loading are correct;
  it is not part of the pour-water comparison. Needs the `sim-only` profile and RoboCasa
  assets (large HF downloads).

### Step 1 — Data

- Build a LeRobot **v2.1 view** of the dataset: a new directory whose `data/` and
  `videos/` are symlinks to the original and whose `meta/` is a rewritten copy with
  `codebase_version: v2.1` and a generated `meta/episodes_stats.jsonl` (FluxVLA's
  `ParquetDataset` asserts that file exists). Output
  `datasets/training/OpenArm_O6_PourWater_Sim_Dataset_0519_lerobotv21/` locally and
  `/data/VLA/datasets/OpenArm_O6_PourWater_Sim_Dataset_0519_lerobotv21/` on Pegasus. The
  original directory is not modified and no video is copied.
- Verify FluxVLA's `ParquetDataset` can decode the `mp4v` videos (PyAV). If not,
  re-encode the copy to H.264 in the same conversion step.
- **GR00T N1.7 (Phase A):** reuse the baseline checkpoint's own normalization statistics,
  `processor/statistics.json["new_embodiment"]`. It has exactly the layout FluxVLA's
  native N1.7 expects (`state` / `action` / per-horizon-step `relative_action` per limb
  group, the same structure the upstream RoboCasa N1.7 config embeds), so both arms
  normalize identically.
- **Other models (Phase B/C):** compute statistics with FluxVLA's
  `tools/compute_transformed_dataset_stats.py` (`--delta-mask` 14×true + 12×false,
  `--action-horizon` = that model's horizon).

### Step 2 — Per-model configs

Our configs and tools live in an in-repo overlay directory, `engines/vla/fluxvla_openarm/`,
passed to FluxVLA by path (`_base_` points into the gitlink). The gitlink itself stays an
unmodified upstream pin.

Shared across all three:

| Field | Value |
|---|---|
| Embodiment key | `openarm_o6` |
| Modality keys | `left_arm(7)`, `right_arm(7)`, `left_hand(6)`, `right_hand(6)` |
| Inference image keys | `camera_head`, `camera_wrist_L`, `camera_wrist_R` (the baseline's own modality names). evalbot's adapter JPEG-encodes every uint8 image itself, and the server decodes any `__jpeg__` field, so `JPEG_KEYS` does not constrain naming |
| Task description | the single `tasks.jsonl` string |
| Arm action | relative joint (like the Franka config); hand action: absolute |
| State in obs | `qpos` = 26-D concat in the dataset order |

Per model:

- **`gr00tn17_qwen3vl_2b_openarm_o6_pourwater.py`** — derived from the dual-Franka qpos
  config. N1.7 has per-embodiment projector slots; use `_EMBODIMENT_ID = 10`, the same
  slot Isaac-GR00T maps `new_embodiment` to
  (`gr00t/model/gr00t_n1d7/processing_gr00t_n1d7.py:75`), so both arms start from the
  same pretrained projector. Match the Isaac-GR00T baseline recipe
  (`agents/vla-trainbot/harness/RUNBOOK.md`, run `sim0519_lr5e5_0921`): dataset 0519,
  100k steps, global batch 32, LR 5e-5, warmup 5%, action horizon 40, arms relative /
  hands absolute, LLM + vision frozen (`freeze_vlm_backbone=True`), projector + action
  head trained.
- **`dit4dit_openarm_o6_pourwater.py`** — derived from the RoboCasa GR1 config: pad
  26-D action → 32-D, state → 64-D, `valid_action_dim=26`, horizon 16; replace
  `RobocasaGR1N15Bridge` with a plain passthrough (our data is already in FluxVLA order).
  Base weights: `nvidia/Cosmos-Predict2.5-2B` revision `diffusers/base/post-trained`.
- **`cosmos3edge_openarm_o6_pourwater.py`** — derived from the Aloha Cosmos3-Edge config:
  `raw_action_dim=26`, padded `action_dim=64`, 3 cameras. Base weights
  `./checkpoints/Cosmos3-Edge` + Wan2.2 VAE — **download source not documented in the
  README** (open question).

### Step 3 — Training (Pegasus H100, by hand)

- `torchrun --standalone --nproc-per-node <N> scripts/train.py --config <cfg> --work-dir <dir>`
  launched through the Jupyter channel in `agents/tools/common/pegasus.py` (Pegasus has
  no SSH). GPU selection via `agents/tools/common/h100.py`; do not take a GPU that a
  running vla-trainbot job holds.
- Full fine-tune for all three (FluxVLA ships no GR00T N1.7 / DiT4DiT / Cosmos3 LoRA
  configs; LoRA exists only for π0.5 and OpenVLA). Record effective batch size and steps
  per model; scale `per_device_batch_size` to the GPUs available.
- Checkpoints land under `artifacts/checkpoints/fluxvla/<model>/<run_id>/` after download
  — kept separate from `artifacts/checkpoints/gr00t/` and `artifacts/checkpoints/dm05/`
  (Cosmos weights carry the NVIDIA Open Model License).

### Step 4 — Serving (asus-4090)

```bash
python -m fluxvla.engines.runners.serving.serve --config <cfg> --ckpt-path <ckpt> --host 127.0.0.1 --port 3333 --device cuda:0 --dtype bf16
```

Local only, no SSH tunnel (the sim and the server run on the same box). One server at a
time; confirm VRAM fits alongside Isaac Sim (the RoboDojo work showed fp32 loads can
exhaust the 24 GB 4090 — always `bf16`).

### Step 5 — evalbot adapter

- New `agents/evalbot/harness/utils/fluxvla_client_adapter.py`, `FluxVLAClientAdapter`:
  - `__init__(host, port, img_key_map, action_split, task_description, timeout_s, serializer='msgpack')`;
    connects a ZMQ REQ socket and polls `ping` until the server is up (same
    connect-timeout behaviour as `Gr00tClientAdapter`).
  - `get_action(obs)`: map `video.camera_head/wrist_L/wrist_R` → `camera_head/camera_wrist_L/camera_wrist_R`
    (HWC uint8, drop a leading batch dim), concat `state.left_arm/right_arm/left_hand/right_hand`
    → `qpos`, add `task_description`; encode with FluxVLA's own `serializers`
    (import from the gitlink, or vendor the ~50 lines of msgpack encoding to keep evalbot
    free of the FluxVLA env); decode the `[T, 26]` chunk and split into
    `action.left_arm/right_arm/left_hand/right_hand` per `action_split`.
  - `reset()` → `reset` endpoint.
  - Fail loudly on camera-count or action-dim mismatch (same reasoning as the DM0.5
    adapter's image-prompt check).
- Register `--policy fluxvla` in `policy_client_factory.py`; add
  `agents/evalbot/harness/configs/fluxvla_{gr00t_n17,dit4dit,cosmos3edge}_openarm_o6.json`.
- Unit test the adapter's obs/action mapping against a fake ZMQ server (no GPU).

### Step 6 — Validation and comparison

1. **Smoke**: 5 episodes per model, to prove server ↔ adapter ↔ IsaacLab wiring.
2. **Formal**: the same measurement rules as the DM0.5 comparison — same camera set,
   the **clean** scene variant only (user decision 2026-09-25: the randomized tier is largely
   out-of-distribution and partly beyond the arm workspace), **100 episodes per model** (user decision 2026-09-24), success read from episode logs (never from video filenames), 95% Wilson
   interval on each success rate.
3. **Comparison table** (one report under `var/reports/`): Isaac-GR00T N1.7 baseline ·
   FluxVLA GR00T N1.7 · FluxVLA DiT4DiT · FluxVLA Cosmos3-Edge — success rate + CI,
   training steps / effective batch, wall-clock training time, serving VRAM and
   per-call inference latency on the 4090.
4. The Isaac-GR00T vs FluxVLA GR00T N1.7 row pair is read first (Gate A): a large gap
   means a framework/config difference (normalization, action representation, horizon)
   that must be explained before DiT4DiT is trained. The table grows one row per passed
   gate; the Cosmos3-Edge row is added only in Phase C.

## Risks / Trade-offs

- **Upstream churn**: FluxVLA is weeks old and changes fast (N1.7 native landed
  2026-09-09). Pin the commit; re-pin deliberately.
- **Project-reported numbers**: every FluxVLA benchmark number (LIBERO, RoboCasa,
  RoboDojo) is self-reported in the README and paper Table 8, with no independent
  reproduction. The Step 0 gate is the only check we control.
- **DiT4DiT / Cosmos3 cost**: video-diffusion backbones; training is much heavier than
  GR00T N1.7 (RoboCasa DiT4DiT: 200k steps, FSDP). May compete with vla-trainbot jobs
  for Pegasus GPUs.
- **Pegasus network**: Pegasus has no outbound GitHub; the FluxVLA source and HF weights
  must reach it via the existing oa-proxy/SOCKS5 tunnel or be staged through upload.
- **Framework-parity confound**: FluxVLA's GR00T N1.7 is a re-implementation; any gap vs
  Isaac-GR00T could be the framework, not the model. Mitigated by Step 6.4.

## Open Questions

- Cosmos3-Edge base checkpoint + Wan2.2 VAE download source (not in the README).
- Whether FluxVLA's `ParquetDataset` accepts `mp4v` or needs H.264 re-encode.
- Available Pegasus GPU count for DiT4DiT / Cosmos3 full fine-tune, and wall-clock budget.
