# FluxVLA Pour-Water Phase B (DiT4DiT) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Fine-tune FluxVLA's DiT4DiT (Cosmos-Predict2.5-2B video-diffusion backbone + DiT action head) on our OpenArm + LinkerHand O6 pour-water data, warm-started from FluxVLA's released RoboCasa DiT4DiT checkpoint, and evaluate intermediate checkpoints (70K/80K/90K/100K) in our IsaacLab clean scene — as the second comparison reference next to Isaac-GR00T N1.7 (59/100) and FluxVLA GR00T N1.7 (Phase A).

**Architecture:** Same layout as Phase A. FluxVLA stays an unmodified gitlink; everything ours lives in the overlay `engines/vla/fluxvla_openarm/` (a new DiT4DiT config + a prompt-embedding-cache overlay + a checkpoint-slimming tool). vla-trainbot gets a second FluxVLA plugin (`fluxvla_dit4dit`) sharing a common base with `fluxvla_gr00t_n17`, so training runs through the pipeline and shows on the dashboard. evalbot reuses the `fluxvla` policy adapter unchanged. A new tool fetches and evaluates an intermediate step while Pegasus keeps training.

**Tech Stack:** FluxVLA @ `3fe5d10` (mmengine configs, FSDP), diffusers 0.37.0.dev0 (`Cosmos2_5_PredictBasePipeline`), transformers 5.3.0, torch 2.8 cu128, safetensors, Isaac Sim / IsaacLab (`env_isaaclab`), Python `unittest`.

**Spec:** `docs/superpowers/specs/2026-09-24-fluxvla-pourwater-model-comparison-design.md` (Phase B). Feasibility research: `.superpowers/sdd/2026-09-24-fluxvla-pourwater-phase-a/progress.md` (2026-09-27 entry) — facts below are copied from it.

## Global Constraints

- **Never `git commit`.** Stage only (`git add`). Every "Stage" step means `git add`.
- Never edit `engines/vla/FluxVLA` (pinned `3fe5d10`) or `engines/vla/Isaac-GR00T*`. All changes go in the overlay, vla-trainbot, evalbot.
- **Warm start** from `limxdynamics/FluxVLAEngine` `dit4dit_robocasa_full_data_full_finetune_bs64/checkpoints/step-200000-epoch-01-loss=0.0678.safetensors` (25.73 GB; ungated). Do NOT use the gated `nvidia/Cosmos-Predict2.5-2B` weights (Pegasus token gets 403); only its 16 MB config+tokenizer directory is needed, copied from local `/home/asus/Gits/FluxVLA/checkpoints/Cosmos-Predict2.5-2B`.
- The warm-start config must set `name_mapping=None` (RoboCasa's mapping targets source names and silently loads nothing — `fluxvla/models/vlas/base_vla.py:567-620`).
- Embodiment: 26-D state/action `left_arm(7), right_arm(7), left_hand(6), right_hand(6)`, arms RELATIVE / hands ABSOLUTE (`_DELTA_MASK = [True]*14 + [False]*12`), cameras `camera_head, camera_wrist_L, camera_wrist_R` (parquet `observation.images.head/wrist_L/wrist_R`), 640x480 @ 30 fps. DiT4DiT dims: `action_dim=32` (padded), `ori_action_dim=26`, `state_dim=64` (sin/cos of 26 = 52, padded), `action_horizon=16`, `frame_window_size=9`, `image_frame_stride=2`, 224x224 per view.
- Action normalization stats = Phase A's `configs/openarm_o6_pourwater_n17_statistics.json` through `_build_horizon_action_statistics(horizon=16)` (per-step relative arms rows 0–15, absolute hand q01/q99); state norm type `none` (sin/cos only).
- Train on `train_episode_fraction=0.9` of `/data/VLA/datasets/OpenArm_O6_PourWater_Sim_Dataset_0519_lerobotv21` (same split rule as Phase A).
- LR schedule is set for **150,000 steps** from the start (user: run to 100K, evaluate 70K/80K/90K/100K, continue to 150K if not good enough — a 100K cosine schedule could not be extended cleanly). Checkpoint every **10,000** steps, keep the **last 4** (`max_keep_ckpts=4`).
- Serving on asus-4090 must fit next to windowed Isaac Sim (≈7.3 GB): DiT4DiT serve target ≤ 8 GB → the text encoder is never on the GPU at serve time; the served checkpoint is slimmed (no `vlm_backbone.text_encoder.*`, embedding cached as a buffer).
- Evaluation: clean tier only, `Isaac-Pour-Water-OpenArm-DexHand-v0`, 100 episodes per checkpoint, windowed (`headless: false`, `DISPLAY=:0`), success from `*_combined_episodes.log`, 95% Wilson interval via `agents/evalbot/harness/analysis/wilson_table.py --n-expected 100`.
- Pegasus: `WS=/data/VLA/tingying/IsaacLab-GR00T`, FluxVLA venv `$WS/engines/vla/FluxVLA/.venv`, overlay `$WS/engines/vla/fluxvla_openarm`, outputs `$WS/artifacts/checkpoints/fluxvla/dit4dit/<run>`. Commands via `PEG="env ALL_PROXY=socks5h://127.0.0.1:1080 /home/asus/Gits/IsaacLab-GR00T/.venv-pegasus/bin/python agents/tools/common/pegasus.py"`. Use `HF_HUB_DISABLE_XET=1` for HF downloads. Remote output crossing Jupyter must be ASCII-sanitized (`LC_ALL=C tr -cd '[:print:]\n'`).
- Config-file conventions from Phase A: no top-level `import` (uv-Python lazy-import trap); helpers `_env/_load_json/_register_overlay_transforms`; `{{ fileDirname }}`; CPU tests need the `torch.cuda.get_device_capability` shim.
- Launching training: always pass `--model fluxvla_dit4dit`; verify overlay sha256 on Pegasus == local before launch; confirm no stale `latest-checkpoint.pt` in the output dir.

## Review Focus

1. **Warm start silently loading nothing** (`name_mapping`) — a model that "trains" from random DiT weights looks normal for hours. Pinned by Task 3's `test_warm_start_loads_every_key` (key/shape diff against the RoboCasa safetensors header + `name_mapping is None`).
2. **Prompt cache returning a stale/wrong embedding** — if the tokenized prompt changes (different task string, tokenizer), a cached embedding must not be reused silently. Pinned by Task 2's `test_cache_invalidates_on_different_tokens` and the serve-time `test_missing_cache_raises`.
3. **Train/eval image preprocessing mismatch** — upstream trains with torch bilinear and evals with cv2 INTER_AREA; at our 640x480→224 (2.9x) this differs. Pinned by Task 3's `test_train_and_inference_resize_match`.
4. **Slim checkpoint not loadable by `serve.py` (`strict=True`)** — dropped text-encoder keys vs the inference model's modules. Pinned by Task 2's `test_slim_state_dict_loads_strict_into_inference_backbone`.
5. **Chunk horizon 16 vs executor** — `gr00t_infer_agent.py` executes the whole returned chunk; a `[16,26]` chunk must split correctly. Pinned by Task 3's inference-contract test (`denormalize_action.action_dim == 26`, `action_horizon == 16`) + the Task 7 serving benchmark (one real request, shape `(16, *)`).

---

### Task 1: Shared FluxVLA plugin base + `fluxvla_dit4dit` plugin

**Files:**
- Create: `agents/vla-trainbot/harness/core/fluxvla_plugin.py` (shared `FluxVLAPluginBase(TrainingPlugin)` — the current body of `models/fluxvla_gr00t_n17/plugin.py`, parameterized)
- Modify: `agents/vla-trainbot/models/fluxvla_gr00t_n17/plugin.py` (becomes a thin subclass; behaviour byte-identical)
- Create: `agents/vla-trainbot/models/fluxvla_dit4dit/{plugin.py,config.yaml}`
- Modify: `agents/vla-trainbot/harness/config/config.example.yaml` (add `models.fluxvla_dit4dit`), and the gitignored real `harness/config/config.yaml` (add the same block; do not touch other blocks or `active_model`)
- Test: `agents/vla-trainbot/tests/test_fluxvla_dit4dit_plugin.py`; existing `tests/test_fluxvla_gr00t_n17_plugin.py` must pass unchanged

**Interfaces:**
- Produces: `FluxVLAPluginBase` with class attributes `name = "fluxvla"`, `checkpoint_output_dir`, `fluxvla_config_rel` (overlay config path relative to `$WS`), `eval_client_config_rel`, and a hook `pre_package_cmd(run_dir: Path, ckpt: Path) -> str` (default `""`; DiT4DiT returns the slim command from Task 2). `package_checkpoint` runs `pre_package_cmd` before `zip_cmd`.
- `models/fluxvla_dit4dit/plugin.py`: `checkpoint_output_dir = "artifacts/checkpoints/fluxvla/dit4dit/"`, `fluxvla_config_rel = "engines/vla/fluxvla_openarm/configs/dit4dit_openarm_o6_pourwater.py"`, `eval_client_config()` → `agents/evalbot/harness/configs/fluxvla_dit4dit_openarm_o6_pourwater_clean.json`, packaging ships `<run>/checkpoints/slim-latest.safetensors` + `<run>/dataset_statistics.json`.
- Plugins are loaded as module name `plugin` (`training_plugin.py:115-126`) — the DiT4DiT plugin must import the base from `harness/core/fluxvla_plugin.py`, never from the other plugin.
- Real config block `models.fluxvla_dit4dit`: copy `models.fluxvla_gr00t_n17` and change `output_dir: $WS/artifacts/checkpoints/fluxvla/dit4dit/N1_7_dit4dit_pourwater_warm_150ksched_0927`, `max_steps: 150000`, keep `force_gpu: 0`, `auto_resume: true`, dataset keys identical.

- [ ] **Step 1: Write failing tests** — `test_fluxvla_dit4dit_plugin.py`: (a) `build_train_command` contains `--config $WS/engines/vla/fluxvla_openarm/configs/dit4dit_openarm_o6_pourwater.py` and `FLUXVLA_OPENARM_MAX_STEPS=150000`; (b) `checkpoint_output_dir == "artifacts/checkpoints/fluxvla/dit4dit/"`; (c) `package_checkpoint(...)["zip_cmd"]` is preceded by the slim command and zips `checkpoints/slim-latest.safetensors` + `dataset_statistics.json` only; (d) `eval_client_config()` path; (e) `parse_progress_line` identical to the N1.7 plugin on the real FluxVLA log line `=>> [Epoch 000] Global Step 000002 =>> LR :: 0.000050 - Loss :: 1.4323:   4%|  | 2/150000 [00:08<...`; (f) the reference `config.yaml` has `max_steps: 150000`.
- [ ] **Step 2: Run to verify RED** — `cd agents/vla-trainbot && /home/asus/Gits/IsaacLab-GR00T/.venv-pegasus/bin/python -m unittest tests.test_fluxvla_dit4dit_plugin -v` → import error.
- [ ] **Step 3: Implement** — move the N1.7 plugin body into `FluxVLAPluginBase`, parameterize the four class attributes + `pre_package_cmd`; make the N1.7 plugin a subclass (no behaviour change); add the DiT4DiT plugin/config/example block/real config block.
- [ ] **Step 4: GREEN + full suite** — `cd agents/vla-trainbot && /home/asus/Gits/IsaacLab-GR00T/.venv-pegasus/bin/python -m unittest discover -s tests` → all pass (187 + new).
- [ ] **Step 5: Stage** the created/modified files (not `config.yaml`, which is gitignored).

---

### Task 2: Prompt-embedding cache overlay + checkpoint slimming tool

**Files:**
- Create: `engines/vla/fluxvla_openarm/fluxvla_ext/dit4dit_prompt_cache.py`
- Create: `engines/vla/fluxvla_openarm/tools/slim_dit4dit_checkpoint.py`
- Modify: `engines/vla/fluxvla_openarm/configs/gr00tn17_openarm_o6_pourwater.py` → no; instead the DiT4DiT config (Task 3) imports this module via `_register_overlay_transforms` (extend that helper to import `fluxvla_ext.dit4dit_prompt_cache` too — the helper lives in each config)
- Test: `engines/vla/fluxvla_openarm/tests/test_dit4dit_prompt_cache.py`

**Interfaces:**
- `@VLM_BACKBONES.register_module() class Cosmos25BackbonePromptCache(Cosmos25Backbone)` with extra kwarg `drop_text_encoder: bool = False`. Registers persistent buffers `prompt_cache_tokens` (int64 `[1, 512]`, zeros), `prompt_cache_embeds` (bf16 `[1, 512, 28*3584]`, zeros — 28 layers × hidden 3584; verify from the loaded text encoder config and assert), `prompt_cache_valid` (uint8 scalar, 0).
  - `_encode_lang_tokens(input_ids, device, dtype)` override: normalize `input_ids` to `[B, L]`; if `prompt_cache_valid == 1` and every row equals `prompt_cache_tokens[0]` → return `prompt_cache_embeds.expand(B, -1, -1).to(device, dtype)`; else, if `self.text_encoder` exists → compute with `super()._encode_lang_tokens` on the text encoder's own device, then (only when all rows are identical) copy row 0 into the buffers and set valid=1; else (dropped encoder, cache miss) → raise `RuntimeError("DiT4DiT prompt cache miss and no text encoder: re-slim the checkpoint with the serving prompt")`.
  - `drop_text_encoder=True`: after `super().__init__`, delete `self.text_encoder` (and any pipeline reference) so the module has no text-encoder parameters; `device`/`dtype` properties read from `self.transformer`.
  - `get_fsdp_ignored_modules()` unchanged semantics (text encoder + VAE ignored during training).
- `@VLAS.register_module() class DiT4DiTVLAPromptCache(DiT4DiTVLA)` only if needed to thread `drop_text_encoder` through `vlm_backbone` config (prefer none — pass via `vlm_backbone.type='Cosmos25BackbonePromptCache'`).
- `tools/slim_dit4dit_checkpoint.py SRC.safetensors DST.safetensors [--prompt "..." --tokenizer DIR]`: loads SRC on CPU; if `vlm_backbone.prompt_cache_valid` is 0 in SRC and `--prompt` given, builds the text encoder from SRC's `vlm_backbone.text_encoder.*` weights (CPU or `--device cuda`) and fills the cache for the tokenized prompt; drops every `vlm_backbone.text_encoder.*` key; casts `vlm_backbone.transformer.*` to bf16; keeps VAE, head, cache buffers; writes DST; prints kept/dropped counts and sizes.

- [ ] **Step 1: Write failing tests** (CPU, tiny fakes — never instantiate the real 8B encoder in unit tests): build the subclass logic against a fake `text_encoder` module that returns deterministic hidden states (monkeypatch `Cosmos25Backbone.__init__` minimal state, or test the override as an unbound function on a stub object):
  - `test_cache_fills_then_hits` — first call runs the encoder once, second call with the same tokens doesn't call it and returns bit-identical tensor.
  - `test_cache_invalidates_on_different_tokens` — different tokens recompute (encoder called again) and do not return the old embedding.
  - `test_missing_cache_raises` — `drop_text_encoder=True` stub with valid=0 raises `RuntimeError` mentioning "prompt cache miss".
  - `test_embedding_equals_uncached_path` — cached output == `Cosmos25Backbone._encode_lang_tokens` output on the fake encoder (`torch.equal`).
  - `test_slim_state_dict_loads_strict_into_inference_backbone` — a toy state dict with `vlm_backbone.text_encoder.w`, `vlm_backbone.transformer.w` (fp32), cache buffers → slim → no text-encoder keys, transformer bf16, loads `strict=True` into a stub module mirroring `drop_text_encoder=True`.
  - `test_registered` — after importing `fluxvla_ext.dit4dit_prompt_cache`, `VLM_BACKBONES.get('Cosmos25BackbonePromptCache')` is the class.
- [ ] **Step 2: RED** — `PYTHONNOUSERSITE=1 CUDA_VISIBLE_DEVICES="" ~/miniforge3/envs/fluxvla/bin/python engines/vla/fluxvla_openarm/tests/test_dit4dit_prompt_cache.py -v` → import error.
- [ ] **Step 3: Implement** the overlay module and the slim tool per the interfaces (read `engines/vla/FluxVLA/fluxvla/models/backbones/vlms/cosmos25.py:84-170, 286-300, 381-398, 512-547, 905-925` first).
- [ ] **Step 4: GREEN** — same command; also re-run all overlay tests (`for f in engines/vla/fluxvla_openarm/tests/test_*.py; do ... ; done`).
- [ ] **Step 5: Stage.**

---

### Task 3: DiT4DiT pour-water config + CPU dry build

**Files:**
- Create: `engines/vla/fluxvla_openarm/configs/dit4dit_openarm_o6_pourwater.py`
- Test: `engines/vla/fluxvla_openarm/tests/test_dit4dit_config.py`

**Interfaces:**
- Consumes: Task 2 classes (`Cosmos25BackbonePromptCache`), Phase A stats JSON, Phase A helpers.
- Produces: config path above; env vars `FLUXVLA_OPENARM_DATASET`, `FLUXVLA_OPENARM_MAX_STEPS` (default `150000`), `FLUXVLA_DIT4DIT_INIT` (default `./checkpoints/dit4dit_robocasa_full_data_full_finetune_bs64/checkpoints/step-200000-epoch-01-loss=0.0678.safetensors`), `FLUXVLA_COSMOS_BASE` (default `./checkpoints/Cosmos-Predict2.5-2B`).

Build it as a standalone copy of `engines/vla/FluxVLA/configs/dit4dit/dit4dit_robocasa_full_data_full_finetune.py` with Phase A conventions (no top-level imports; `_env/_load_json/_register_overlay_transforms` importing `fluxvla_ext.no_letterbox` AND `fluxvla_ext.dit4dit_prompt_cache`; `eval = None`; drop `themis`) and these exact deltas (from the feasibility research, cfg line refs are the RoboCasa file):
- `_action_dim, _ori_action_dim, _state_dim, _HORIZON = 32, 26, 64, 16`; `_frame_window_size, _image_frame_stride, _IMG = 9, 2, 224`; `_DELTA_MASK`, `_VIDEO_KEYS`, `_STATISTIC_NAME = 'openarm_o6_pourwater'`.
- `model`: `type='DiT4DiTVLA'`, `name_mapping=None`, `pretrained_name_or_path=_DIT4DIT_INIT`, `init_empty_weights=True`, `repeated_diffusion_steps=4`, `freeze_vlm_backbone=False`; `vlm_backbone` = RoboCasa :106-132 with `type='Cosmos25BackbonePromptCache'`, `base_model=_COSMOS`, `load_pretrained_weights=False`, `drop_text_encoder=False`; `vla_head` = RoboCasa :133-159 with `action_dim=32, ori_action_dim=26, state_dim=64, action_horizon=16, future_action_window_size=15`.
- `inference_model = dict(model, pretrained_name_or_path=None, init_empty_weights=True, vlm_backbone=dict(model['vlm_backbone'], load_pretrained_weights=False, drop_text_encoder=True))`.
- Training transforms (replacing RoboCasa :175-237): `ProcessParquetInputs(video_keys=['observation.images.head','observation.images.wrist_L','observation.images.wrist_R'], …)` → `RelativeActions(mask=_DELTA_MASK)` (before SinCos) → **remove `RobocasaGR1N15Bridge`** → `SinCosKeys(keys=['states'], target_dims={'states': 64}, interleave=True, expand_axis=0, backend='torch')` → `ProcessCosmos25Prompt(tokenizer=dict(type='PretrainedTokenizer', model_path=_COSMOS + '/tokenizer', model_max_length=512), input_key='task_description', remove_input_key=True)` → `ResizeImages(height=224, width=224, output_layout='flattened_chw', <backend X>)` → `PrepareVideo(num_views=3, frame_window_size=9, tile_direction='horizontal', combine_view_masks=True)` → `NormalizeStatesAndActions(state_key='states', action_key='actions', state_dim=None, action_dim=32, state_norm_type='none', normalize_states=False, action_norm_type='min_max', norm_type='min_max', zero_constant_min_max_dims=True, clip_norm=True, preserve_input_dtype=True, valid_action_dim=26, mark_all_action_steps_valid=True, output_dtype='float16')`.
- **Resize parity:** choose ONE resize backend and use it in both train and inference (the inference path in RoboCasa uses cv2 `INTER_AREA` + `SimpleNormalizeImages`); if `ResizeImages` cannot select cv2 INTER_AREA for training, add a small overlay transform in `fluxvla_ext/` that both paths use.
- Dataset: Phase A `DistributedRepeatingDataset`/`ParquetDataset` block with `frame_window_size=9`, `frame_sample_stride=2`, `action_window_size=16`, `train_episode_fraction=0.9`, `dataset_statistics=_DATASET_STATISTICS` (Phase A JSON through `_build_horizon_action_statistics(horizon=16)`; `states` stats present but unused), collator keys = RoboCasa :312-326, `per_device_num_workers=8`.
- Runner: RoboCasa :292-352 with `per_device_batch_size=_env('FLUXVLA_DIT4DIT_BS','4')` (Task 6 decides), `max_steps=_MAX_STEPS`, warmup 2,000 (warm start), `save_iter_interval=10000`, `max_keep_ckpts=4`, `sharding_strategy='no-shard'`, `pre_fsdp_param_dtype='fp32'`, `enable_mixed_precision_training=True`, bf16, `enable_gradient_checkpointing=_env(...)=='1'` (Task 6 decides), `active_trackers=('jsonl',)`.
- `inference = dict(dataset=dict(type='PrivateInferenceDataset', inject_model_path=False, statistic_name=_STATISTIC_NAME, img_keys=_VIDEO_KEYS, transforms=[ProcessCosmos25Prompt(...), <same resize>, PrepareVideo(num_views=3, frame_window_size=1, tile_direction='horizontal'), SinCosKeys(...)]), denormalize_action=dict(type='DenormalizeDeltaAction', statistic_name=_STATISTIC_NAME, norm_type='min_max', action_dim=26, delta_action_mask=_DELTA_MASK))`.

- [ ] **Step 1: Write failing tests** (`test_dit4dit_config.py`, CPU + shim):
  - `test_recipe_values` — dims 32/26/64/16, `name_mapping is None`, backbone type `Cosmos25BackbonePromptCache`, inference `drop_text_encoder=True`, `max_steps==150000`, `save_iter_interval==10000`, `max_keep_ckpts==4`, `train_episode_fraction==0.9`, no transform of type `RobocasaGR1N15Bridge`.
  - `test_stats_shape` — `_DATASET_STATISTICS[...]['actions']['min']` is 16×26.
  - `test_train_and_inference_resize_match` — push one synthetic 480x640 frame through the train resize and the inference resize and assert `torch.allclose` (atol 1e-3 on [0,1] scale).
  - `test_warm_start_loads_every_key` — read the RoboCasa safetensors header (`safetensors.safe_open`, header only, path from `FLUXVLA_DIT4DIT_INIT` or `/home/asus/Gits/FluxVLA/checkpoints/...`); build `model` on meta with `init_empty_weights` via FluxVLA's builder (skip if building on meta is impossible on CPU and fall back to comparing the head/backbone config dims with the header shapes); assert every model key exists in the header with the same shape. `skipUnless` the file exists.
  - `test_inference_contract` — `inference.dataset.img_keys == _VIDEO_KEYS`, `denormalize_action.action_dim == 26`, `vla_head.action_horizon == 16`.
- [ ] **Step 2: RED**, **Step 3: implement config**, **Step 4: GREEN** (all overlay tests).
- [ ] **Step 5: Dataloader smoke (local CPU)** — `cd engines/vla/FluxVLA && FLUXVLA_OPENARM_DATASET=/home/asus/Gits/IsaacLab-GR00T/datasets/training/OpenArm_O6_PourWater_Sim_Dataset_0519_lerobotv21 CUDA_VISIBLE_DEVICES="" PYTHONNOUSERSITE=1 ~/miniforge3/envs/fluxvla/bin/python ../fluxvla_openarm/tools/smoke_dataloader.py ../fluxvla_openarm/configs/dit4dit_openarm_o6_pourwater.py 1` — adapt the tool's N1.7-specific asserts (actions horizon 40, embodiment id 10) into per-config expectations (DiT4DiT: `images [3,9,224,672]`, `actions [16,32]`, `action_masks[..., :26]` all true). Expected `OK: 1 samples`.
- [ ] **Step 6: Stage.**

---

### Task 4: evalbot backend JSON + eval YAML for DiT4DiT

**Files:**
- Create: `agents/evalbot/harness/configs/fluxvla_dit4dit_openarm_o6_pourwater_clean.json` (copy of `fluxvla_gr00t_n17_openarm_o6_pourwater_clean.json`, `fluxvla_config` → the DiT4DiT overlay config, `model_path` → `artifacts/checkpoints/fluxvla/dit4dit/RUN_ID/checkpoints/slim-latest.safetensors`)
- Create: `agents/evalbot/harness/configs/fluxvla_dit4dit_pourwater_eval_config.yaml` (defaults/env copied from `fluxvla_pourwater_eval_config.yaml` — `headless: false`, `display` block, `target: 100` — one clean run `fluxvla_dit4dit_pourwater_clean`)
- Test: extend `agents/evalbot/tests/test_run_eval.py` — `server_cmd("fluxvla", <dit4dit json>, ckpt)` points `--config` at the DiT4DiT overlay config.

- [ ] Steps: failing test → implement → `cd agents/evalbot && ~/miniforge3/envs/env_isaaclab/bin/python -m unittest tests/test_run_eval.py tests/test_fluxvla_client_adapter.py -v` → stage.

---

### Task 5: Intermediate-checkpoint evaluation tool

**Files:**
- Create: `agents/vla-trainbot/harness/tools/eval_intermediate.py`
- Test: `agents/vla-trainbot/tests/test_eval_intermediate.py`

**Interfaces:**
- CLI: `python agents/vla-trainbot/harness/tools/eval_intermediate.py --model fluxvla_dit4dit --step 70000 [--episodes 100] [--no-eval]` (run from the repo root, env `ALL_PROXY=socks5h://127.0.0.1:1080`, interpreter `.venv-pegasus/bin/python`).
- Behaviour: reads the plugin + real config block (`output_dir`); on Pegasus, locates `checkpoints/step-0<step>-*.safetensors` (error listing available steps if absent); runs the Task 2 slim tool there into a staging dir `<run>/eval_step<step>/checkpoints/slim-latest.safetensors` + copies `dataset_statistics.json`; tars + `pegasus.download_resumable` (sha256-verified) to `artifacts/checkpoints/fluxvla/dit4dit/<run>_step<step>/`; writes a one-run eval YAML (from Task 4's YAML, tag `fluxvla_dit4dit_step<step>_clean`, checkpoint = the local slim file) to `agents/evalbot/var/eval/intermediate/`; unless `--no-eval`, runs `run_eval.py` (windowed) and prints the Wilson line. It must not touch `pipeline_state.json` and must refuse to start if another Isaac Sim / policy server is using the local GPU (`nvidia-smi --query-compute-apps`).
- Pure helpers (unit-tested): `step_ckpt_glob(step) -> str`, `build_remote_slim_cmd(run_dir, step, ws) -> str`, `build_eval_yaml(template_text, tag, ckpt_path) -> str`.

- [ ] Steps: failing tests for the three helpers (exact strings/fields) → implement → suite → stage.

---

### Task 6 (ops, main checkout): Pegasus setup, dataloader + training smoke

- [ ] **Step 1: Weights on Pegasus** — `$PEG run "cd $WS/engines/vla/FluxVLA && source .venv/bin/activate && HF_HUB_DISABLE_XET=1 HF_HOME=/data/.cache/huggingface hf download limxdynamics/FluxVLAEngine --include 'dit4dit_robocasa_full_data_full_finetune_bs64/*' --local-dir ./checkpoints --max-workers 4"` (detached with nohup + log; poll by size); upload `/home/asus/Gits/FluxVLA/checkpoints/Cosmos-Predict2.5-2B` (config+tokenizer, 16 MB) to `$WS/engines/vla/FluxVLA/checkpoints/Cosmos-Predict2.5-2B` with `$PEG put`. Record the same in `engines/vla/fluxvla_openarm/tools/pegasus_setup.sh` (append an idempotent DiT4DiT section).
- [ ] **Step 2: Upload overlay** (`$PEG put engines/vla/fluxvla_openarm $WS/engines/vla/fluxvla_openarm`) and compare sha256 of the DiT4DiT config and all `fluxvla_ext/*.py` local vs Pegasus.
- [ ] **Step 3: Dataloader smoke on Pegasus CPU** (4 and 8 workers, 20 samples each, samples/s printed).
- [ ] **Step 4: Training smoke on GPU0** — 40 steps each, warm-started: (a) bs 4, grad-ckpt off; (b) bs 8, grad-ckpt off; (c) bs 8, grad-ckpt on. Record steady s/step (from the run jsonl, steps > 15), `max_memory_allocated`/nvidia-smi peak, and confirm the first log line shows the warm-start load (no "missing keys" / "skipped" warnings; loss at step 1 far below a random-init value — RoboCasa-tuned model starts ≈ its own loss scale). Also resume once from a step-20 save to confirm resume.
- [ ] **Step 5: Decide** — pick the fastest setting that fits with ≥10 GB headroom; set `FLUXVLA_DIT4DIT_BS` / grad-ckpt defaults in the config (re-run Task 3 tests) and record the projected wall clock for 100K and 150K steps.

### Task 7 (ops, asus-4090 when free): serving benchmark

- [ ] Slim the RoboCasa-warm-start checkpoint locally is not meaningful for our prompt — instead slim the Task 6 step-40 smoke checkpoint (downloaded) with the pour-water prompt; serve it with the DiT4DiT config (`python -m fluxvla.engines.runners.serving.serve --config <abs cfg> --ckpt-path <slim> --port 3334 --dtype bf16` in env `fluxvla`), send one request through `FluxVLAClientAdapter` (expect chunk `(16, 26)` split to `(16,7)/(16,7)/(16,6)/(16,6)`, finite), then 50 timed requests; record serve-process VRAM (target ≤ 8 GB) and latency; then repeat with windowed Isaac Sim idle-loaded to confirm the pair fits in 24 GB. Stop the server afterwards (verify its PID is gone).

### Task 8 (ops): Launch training through the pipeline

- [ ] Pre-launch checks (Global Constraints). Back up any in-flight `pipeline_state.json` (the Phase A run will have reached DONE). Launch: `cd agents/vla-trainbot && ALL_PROXY=socks5h://127.0.0.1:1080 nohup /home/asus/Gits/IsaacLab-GR00T/.venv-pegasus/bin/python trainbot.py run --model fluxvla_dit4dit --reset > var/logs/fluxvla_dit4dit_pipeline.log 2>&1 &`; capture PID; verify `[RUNNING] step N/150000` lines, Pegasus GPU0 busy, dashboard shows `fluxvla_dit4dit`.

### Task 9 (ops): Intermediate evals at 70K / 80K / 90K / 100K

- [ ] As each of step 70000/80000/90000/100000 appears on Pegasus (monitor the pipeline log), run `eval_intermediate.py --model fluxvla_dit4dit --step <N>` on asus-4090 (windowed, 100 eps clean) while training continues. Download promptly: `max_keep_ckpts=4` deletes older saves as training proceeds.
- [ ] After 100K: build the Wilson table for the four DiT4DiT checkpoints + Isaac-GR00T baseline (59/100) + FluxVLA GR00T N1.7 (Phase A result), present it to the user, and **ask** whether to stop training at 100K (keep training running until the answer) or let it continue to 150K (then evaluate the final checkpoint through the pipeline's LOCAL_EVAL).

### Task 10: Phase B report

- [ ] `var/reports/fluxvla_phase_b_dit4dit_<date>.md`: table (all arms, Wilson CIs), training recipe vs Phase A (warm start, horizon 16, 3-view tiling, batch, steps, wall clock), serving VRAM/latency, deviations, rerun commands (serve, eval_intermediate, run_eval), video/log locations.
- [ ] **Appendix (user request 2026-09-27) — technical explanations, in Traditional Chinese:** (A) what the text encoder is (Qwen2.5-VL 8.29B, all-28-layer normalized hidden states concatenated → 28×3584 = 100352-wide per token × 512 tokens, fed to the Cosmos transformer's cross-attention); (B) the prompt-embedding cache overlay — why it is exact (frozen encoder + fixed prompt), where the cache lives (persistent buffers saved in checkpoints), train vs serve behaviour (encoder kept in training to fill the cache on step 1; dropped at serve), pros (−16.6 GB serve VRAM, ~20% faster training, 5× smaller checkpoint), limitations (fixed prompts only — new instructions need a full re-encode on Pegasus; bf16 GPU vs CPU re-encode not bit-identical; tied to tokenizer + chat template; invalid if the encoder is ever fine-tuned); (C) checkpoint slimming arithmetic (25.7 GB → ~4.8 GiB table); (D) the Cosmos config/tokenizer directory (Qwen2.5 text tokenizer + component configs used to build the empty pipeline; no registration; copied because the gated repo blocks even configs); (E) gradient accumulation vs gradient checkpointing and the 1×H100 memory budget (static ~57 GB vs ~4 GB/sample activations), with the chosen effective batch and its sample count vs Phase A's 4.8M.
- [ ] Stage the report.
