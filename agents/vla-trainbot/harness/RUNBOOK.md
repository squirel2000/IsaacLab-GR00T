# Automated Fine-tune → Eval → Deploy Pipeline

Hands-off and **resumable**: wait for a free H100 on Pegasus, fine-tune, pull the verified
checkpoint home to **asus-4090** (this box — no separate deploy hop), run the full-episode
closed-loop eval **locally** (asus-4090 has a display; the H100 doesn't), and write an
offline report — surviving any disconnect.

```
IDLE → GPU_WAIT → TRAINING → EVAL (remote smoke, off by default) → DOWNLOADING → LOCAL_EVAL → REPORTING → DONE
```

> Quickstart / entry point: **[../README.md](../README.md)**. Workspace layout:
> **[../../../README.md](../../../README.md)**. This file replaces the old
> `DEPLOYING`-stage / paramiko-SSH-to-asus-4090 description — as of the 2026-09-18
> model-plugin restructure, the orchestrator runs directly on asus-4090, so "deploying" a
> checkpoint is just placing it at its final local path.
>
> **How this differs from `../README.md`:** README.md is the 2-minute orientation —
> install, the `trainbot.py` command list, where outputs land, how to run the tests. This
> file is the deep reference — exact stage internals, real hyperparameters actually used,
> config field meanings, the ablation log, and every pitfall hit so far. Read README.md
> first; come here when you need an exact command/value or you've hit one of the
> "Known pitfalls" below. `../charter.md` covers the third angle (mission/scope/boundaries
> — why this agent exists and what's out of bounds), rarely needed day-to-day.

## One entry point

```bash
cp agents/vla-trainbot/harness/config/config.example.yaml \
   agents/vla-trainbot/harness/config/config.yaml           # edit paths/passwords (gitignored)

python agents/vla-trainbot/trainbot.py run                 # resume (or start) the full pipeline  ← default
python agents/vla-trainbot/trainbot.py run --reset         # wipe state, run from IDLE
python agents/vla-trainbot/trainbot.py run --model gr00t_n17   # pick a model (gr00t_n17 | dm05)
python agents/vla-trainbot/trainbot.py status               # print state and exit (no network)
python agents/vla-trainbot/trainbot.py stop                 # terminate the detached training/eval run
python agents/vla-trainbot/trainbot.py dashboard             # read-only live web UI at http://localhost:8770
python agents/vla-trainbot/trainbot.py finetune […]          # fine-tune-only tool (agents/shared/tools/common/run_finetune.py)
```

`agents/vla-trainbot/trainbot.py` is a thin dispatcher — one shared implementation per
behavior: `run/status/stop` → `pipeline_runner.run_cli`, `dashboard` → `dashboard.serve`,
`finetune` → `run_finetune.main`. Progress persists to `var/pipeline_state.json` after
every stage; training runs detached on Pegasus (`setsid`+`nohup`) and survives a laptop
drop. `run --reset` is the only thing that discards progress.

**Do not `export ALL_PROXY=...` in the same shell you launch the orchestrator from.**
That variable (needed for `pegasus.py`'s SOCKS5 tunnel) lives for the orchestrator's whole
process lifetime and would otherwise leak into LOCAL_EVAL's subprocess — `local_eval.py`
now strips it defensively, but keep the two uses in separate shells anyway (see "Known
pitfalls" below).

## Stages

| Stage | Module (`harness/stages/…`) | Runs on | Built on |
|---|---|---|---|
| GPU_WAIT | `gpu_monitor` | — (queries Pegasus) | `pegasus.py` → `nvidia-smi` (idle = util<10% & mem<5GB; `training.force_gpu` overrides; `gpu_priority` orders) |
| TRAINING | `training_monitor` | Pegasus H100 | `run_finetune` detached launch + log-tail → `var/logs/metrics.jsonl` |
| EVAL | `eval_runner` | Pegasus H100 | detached `agents/evalbot/harness/run_eval.py`, smoke episode count — **off by default** (`eval.enabled: false`); needs `agents/evalbot/harness` + IsaacLab/`env_isaaclab` deployed to Pegasus, which this branch hasn't done yet |
| DOWNLOADING | `downloader` | asus-4090 | `run_finetune` resumable + sha256 download, extracts to final local path, backfills `checkpoint-*/`'s missing weight symlinks |
| LOCAL_EVAL | `local_eval` | asus-4090 | full-episode-count `run_eval.py`, foreground, non-headless by default so you can watch the sim |
| REPORTING | `report_generator` | asus-4090 | offline HTML: loss curve + both eval stages' success rates |

Pegasus has **no SSH** — access is via `agents/shared/tools/common/pegasus.py`'s Jupyter
HTTP/WebSocket transport, through the `oa-proxy` SOCKS5 tunnel:

```bash
export ALL_PROXY=socks5h://127.0.0.1:1080
.venv-pegasus/bin/python3 agents/shared/tools/common/pegasus.py run \
  "nvidia-smi --query-gpu=index,utilization.gpu,memory.used --format=csv"
.venv-pegasus/bin/python3 agents/shared/tools/common/pegasus.py put ./local_file /remote/path
```
Always use `.venv-pegasus/bin/python3` (has `pysocks`) — the system `python3` fails on the
SOCKS connection outright.

## Config: key fields (`harness/config/config.yaml`, gitignored)

| Field | Meaning / current value |
|---|---|
| `active_model` | which plugin to run: `gr00t_n17` or `dm05` |
| `models.gr00t_n17.dataset_path` | Pegasus dataset path |
| `models.gr00t_n17.output_dir` | Pegasus training output dir — use a fresh name per run |
| `models.gr00t_n17.max_steps`, `.train_cmd_template` | step count + the full `finetune_openarm_o6.sh` env-var command line (learning rate, save/warmup schedule, `MODE=...`) |
| `training.force_gpu` | pin a GPU index, skip the idle check |
| `eval.enabled` | remote smoke-eval on/off (see Stages table) |
| `eval.local_headless` | `false` shows the IsaacSim window during LOCAL_EVAL (asus-4090 has a display) |
| `eval.multitask` | must be `false` for single-task scenes (e.g. pour-water) — `true` reads a can-sorting-only obs key and crashes |
| `eval.pov_list` | camera key list — must match the checkpoint's actual camera count/names or the server rejects the observation |
| `eval.local_episodes` | full-run episode target (default 200; a manual rerun can ask for fewer — see below) |

## TRAINING: what actually runs, and how it's tuned

`train_cmd_template` expands to (example, pour-water baseline):

```bash
cd /data/VLA/tingying/IsaacLab-GR00T/engines/vla/Isaac-GR00T
MODE=bimanual_pourwater NUM_GPUS=1 USE_WANDB=1 CUDA_VISIBLE_DEVICES=0 \
DATASET_PATH=<dataset> OUTPUT_DIR=<output_dir> \
MAX_STEPS=100000 SAVE_STEPS=10000 SAVE_TOTAL_LIMIT=2 LEARNING_RATE=1e-4 \
WARMUP_RATIO=0.05 DATALOADER_NUM_WORKERS=4 \
EVAL_STRATEGY=steps EVAL_STEPS=5000 EVAL_SPLIT=0.1 EVAL_MAX_SHARDS=8 \
bash examples/Openarm_LinkerHandO6/finetune_openarm_o6.sh
```

`MODE` selects the modality-config file (`examples/Openarm_LinkerHandO6/`):
- `bimanual` — can-sorting, single camera
- `bimanual_pourwater` — pour-water: `action_horizon=40`, hand `ActionType.NON_EEF`
- `bimanual_pourwater_v2` — hand `ActionType.EEF` variant; confirmed functionally inert
  for hands (see below) — no reason to prefer it over the plain `bimanual_pourwater`

**⚠ Correction (2026-09-21): `openarm_o6_n17_baseline.yaml` is NOT a validated pour-water
reference.** Every run through 2026-09-20 in this log (interim, baseline,
reference-matched, v2) was tuned to match
`/data/VLA/Isaac-GR00T-n1d7/scripts/auto_finetune/runs/openarm_o6_n17_baseline.yaml` and
its dataset (`OpenArm_O6_PourWater_Sim6_N17_Baseline_1000`), on the assumption it was a
known-good reference — it turned out to belong to a **colleague's separate work**
(~2026-09-14), never actually validated for pour-water closed-loop success rate by anyone
on this session; its low final `train_loss` was mistaken for a quality signal (exactly the
loss-decoupled-from-success trap this repo's own memory notes warn about — see
`n16-vs-n17-eval-finding.md`). The repo owner's own actually-validated result:
`OpenArm_O6_PourWater_Sim_Dataset_0519` achieved >50% success rate on **GR00T N1.6**;
N1.7 pour-water has no validated run yet. The closest validated N1.7 data point is
can-sorting, where `LEARNING_RATE=5e-5` + arm `RELATIVE` (already this repo's default)
helped. **Current run (`sim0519_lr5e5_0921`) uses the 0519 dataset + LR 5e-5** — see the
ablation table below. The `max_action_horizon=40` architectural cap (next section) is
independent of this correction and still applies regardless of dataset/reference.

**Not full fine-tuning.** `finetune_openarm_o6.sh` defaults to
`--no-tune-llm --no-tune-visual --tune-projector --tune-diffusion-model` — only the
projector and the diffusion action head train; the Cosmos-Reason2-2B LLM backbone and
visual encoder stay frozen (true regardless of the reference-vs-dataset correction above).

**Action horizon is capped by the base model, not just the modality config.**
GR00T-N1.7-3B's pretrained action head has a hard `max_action_horizon` derived from the
base model's own config (40, for this checkpoint) — asking for a modality
`action_horizon` above that raises `ValueError: Embodiment action horizon exceeds
max_action_horizon` at dataset-setup time, before any training step runs. Found live
2026-09-20 trying `action_horizon=50`. Raising the cap itself would need a base model
actually pretrained with a larger action-chunk capacity, not a config change here.

**Loss** is flow-matching's masked velocity MSE
(`gr00t/model/gr00t_n1d7/gr00t_n1d7.py:221-268`): `velocity = actions - noise`,
`loss = mse(pred_actions, velocity) * action_mask`, normalized by the mask sum. `eval_loss`
uses the exact same formula on a held-out 10% split (`EVAL_SPLIT`), computed once every
`EVAL_STEPS` steps rather than every step — that's why its curve looks sparse next to the
dense `train_loss` curve, not a bug.

100k steps ≈ **18 hours** on a single H100 (measured from a real 30k-step run's wall-clock).

### Action-representation / hyperparameter ablation log

| Variant | dataset | max_steps | horizon | hand ActionType | LR | LOCAL_EVAL success |
|---|---|---|---|---|---|---|
| interim (2026-09-18) | Sim6_N17_Baseline_1000 | 30k | 16 | NON_EEF | 1e-4 | 0/10 |
| baseline (2026-09-19) | Sim6_N17_Baseline_1000 | 100k | 40 | NON_EEF | 1e-4 | 1/10 (10%) |
| baseline, narrowed domain randomization (2026-09-21) | Sim6_N17_Baseline_1000 | 100k (reused baseline ckpt) | 40 | NON_EEF | 1e-4 | 1/10 (10%) — no improvement, ruled out DR width as the cause |
| v2 (2026-09-20) | Sim6_N17_Baseline_1000 | ~27k, **stopped early** | 40 | EEF | 5e-5 | not completed — abandoned once the dataset correction below landed |
| **sim0519 (2026-09-21, current)** | **Sim_Dataset_0519** | 100k | 40 | NON_EEF | 5e-5 | pending |

The narrowed-DR row reused the already-trained 100k baseline checkpoint (no retraining) —
`pour_water_env_cfg.py`'s bottle/mug/mug-mat reset ranges were temporarily narrowed to the
file's own previously-used values and bottle color was fixed instead of randomized, purely
to test whether eval-time domain randomization width explains the low success rate.
Result: same ~10%, so **domain randomization width is not the cause** (reverted via
`git checkout --`, not a permanent change).

Arms are `RELATIVE`/`NON_EEF` in every variant (never changed — this already matches the
one validated N1.7 finding, from can-sorting). Hands' `rep` is fixed `ABSOLUTE`;
`ActionType` was varied once (v2, abandoned) via
`build_openarm_o6_config(..., hand_action_type=ActionType.EEF)` in
`openarm_o6_modalities.py` (default stays `NON_EEF` — can-sorting and the pour-water
preset are unaffected by this parameter existing unless explicitly passed EEF).

**What `ActionType.EEF` vs `NON_EEF` actually means** (`gr00t/data/types.py:39-41`):
`NON_EEF` treats the action vector as raw joint angles (`JointPose`/`JointActionChunk` —
plain per-dimension values); `EEF` treats it as an end-effector pose
(`EndEffectorPose`/`EndEffectorActionChunk` — composed via pose math, e.g. for computing a
*relative* delta it's `reference_pose⁻¹ ∘ target_pose`, not a bare subtraction). **The
distinction only ever executes inside `_convert_to_relative_action`/
`_convert_to_absolute_action`** (`state_action_processor.py:396,516`), which is itself only
called `if action_config.rep == ActionRepresentation.RELATIVE` — i.e. only when that limb
is actually being converted between representations. **Hands use `rep=ABSOLUTE` in both
the baseline and v2 configs — that branch never runs for hands either way.** Traced this
fully (2026-09-20, in response to a direct question) after having flagged the difference
as merely "uncertain effect": it's now confirmed the v2 run's hand-EEF change was very
likely functionally inert in the live training/inference path (v2 was abandoned anyway
once the dataset correction above landed, for an unrelated reason).

## Checkpoints

- **Location**: `artifacts/checkpoints/gr00t/<run_name>/` (repo-root-anchored, regardless
  of the orchestrator's own cwd).
- **Packaging**: the download zips the **inference-ready top-level model** (`config.json`
  + `model-*.safetensors` + `experiment_cfg/` + `processor/`); `checkpoint-<N>/` (the HF
  training checkpoint — model + optimizer + scheduler, needed for *resume*, not inference)
  deliberately excludes the weight files to avoid shipping ~9GB twice. `downloader.py`
  backfills symlinks for them into `checkpoint-<N>/` post-extraction (zero extra disk) so
  evalbot's `resolve_checkpoint()` — which auto-descends into any `checkpoint-*/` it finds
  — still loads a complete model.
- **Retention (manual, not automated yet):** once a checkpoint's local `.zip` under
  `artifacts/checkpoints/gr00t/` is extracted and its sha256 verified (the DOWNLOADING
  stage does this automatically), the `.zip` itself is redundant — delete it. **The remote
  Pegasus copy (`output_dir` on the H100) should also be deleted once download is
  confirmed, UNLESS further training on that exact run is planned** (resuming to more
  steps needs the remote `checkpoint-<N>/` there to resume from). Neither cleanup is
  automated by the pipeline today — check `du -sh artifacts/checkpoints/gr00t/*.zip`
  locally and the Pegasus `output_dir` size periodically; a real check on 2026-09-20 found
  ~58GB of already-extracted `.zip` files sitting unused locally.

## Continuing training past a completed run's `max_steps` (e.g. 100k → 150k → 200k)

The orchestrator's stage machine doesn't have a built-in "train more, re-eval, train more"
loop — each `run --reset` targets one fixed `max_steps`. To extend an already-completed
run instead of starting a new one:

1. Do **not** delete that run's remote `output_dir` yet (see Retention above).
2. Bump `models.gr00t_n17.max_steps` in `config.yaml` to the new target (e.g. `150000`),
   keeping `output_dir` **identical** to the run being extended.
3. **`--resume-from-checkpoint` is required — it is NOT automatic.** Verified live
   2026-09-21 the hard way: a first attempt pointed a fresh `finetune_openarm_o6.sh`
   invocation at the same `output_dir` with a higher `MAX_STEPS` and no resume flag —
   it trained from step 0, silently, for ~6 minutes before the `Current global step: 0`
   log line gave it away. Root cause: GR00T's `resume_from_checkpoint`
   (`gr00t/configs/finetune_config.py:199`) is a plain `bool = False`; `output_dir`
   containing a checkpoint is **not** auto-detected on a normal launch —
   `get_last_checkpoint()` auto-detection only fires on an internal stability "rewind"
   retry (`gr00t/experiment/experiment.py:437-450`), a different code path. The fix: add
   a bare `--resume-from-checkpoint` as a trailing extra arg (tyro's bool-flag convention,
   same as the template's `--no-tune-llm`); `finetune_openarm_o6.sh` forwards trailing
   args verbatim to the launcher (`TRAIN_ARGS+=("$@")`, stripping an optional leading `--`
   separator). If launching through the orchestrator's normal `train_cmd_template`, append
   `--resume-from-checkpoint` there; if launching manually (e.g. because the local
   orchestrator is mid-LOCAL_EVAL and its `pipeline_state.json` shouldn't be touched —
   see below), append it to the built `train_cmd` string directly.
4. Once resumed, watch for `Resuming from checkpoint <path>/checkpoint-<N>` and
   `Current global step: <N>` (not `0`) in `run.log` to confirm it actually took.
5. **If the local orchestrator is busy with LOCAL_EVAL for the checkpoint being extended,
   do NOT do the `PipelineState` surgery yet** — it owns `pipeline_state.json` and is
   blocked inside a `subprocess.run()` call; writing to that file concurrently races it.
   Launch the remote resume manually instead: call
   `training_monitor.build_finetune_cfg(config, model_cfg, plugin, gpu_id)` directly (pure,
   side-effect-free) with the bumped `max_steps` and identical `output_dir`, append
   `--resume-from-checkpoint` to the result's `train_cmd`, then replicate `_launch()`'s
   remote-launch steps (`pg.put_file` the wrapper script, `nohup setsid bash wrapper.sh`)
   WITHOUT calling `state.record_outputs(...)` — keep the runid in your own notes instead.
   Once LOCAL_EVAL finishes and the orchestrator reaches `DONE`, do the `PipelineState`
   surgery then (load the state, set `stages["TRAINING"] = {"status": "pending", "attempts":
   0}`, `current = Stage.TRAINING`, and record the manually-launched run's
   `runid`/`state_abs`/`state_rel`/`zip_name`, save), then `trainbot.py run` (no `--reset`)
   — `start_or_reattach()` sees `status == RUNNING` and re-attaches instead of relaunching.
6. **`SAVE_TOTAL_LIMIT=2` means the trainer prunes old checkpoints as new ones accumulate**
   — a checkpoint you want to keep for eval (e.g. the 100k one) must be downloaded *before*
   resuming past it, or it may get deleted by the trainer's own housekeeping once training
   continues and newer checkpoints push it out.
7. DOWNLOADING/LOCAL_EVAL/REPORTING then run again automatically against the new
   `max_steps`'s checkpoint, same as any other run.
8. **⚠ LOCAL_EVAL will silently reuse the PRIOR checkpoint's episode log if you kept the
   same `output_dir`.** Found live 2026-09-22 extending 100k→150k: `run_eval.py`'s own
   "reuse existing log" optimization (see its module docstring) keys on `run_name`
   (`os.path.basename(output_dir)`), which this whole procedure deliberately keeps
   identical across the extension. The 150k run's LOCAL_EVAL "completed" in the same
   second it started and reported the exact same `200 episodes, 62.0%` as the 100k
   run — because `agents/evalbot/var/eval/logs/<run_name>_combined_episodes.log` from
   the 100k eval already had ≥`target` episodes logged under that tag, so it never
   launched IsaacSim at all. **Before re-triggering LOCAL_EVAL for an extended run**, move
   aside (don't just delete — keep for reference) every
   `agents/evalbot/var/eval/logs/<run_name>_*` file for that tag
   (`_combined_episodes.log`, `_server.log`, `_client_attempt*.log`), THEN do the
   `PipelineState` surgery (`stages["LOCAL_EVAL"] = {"status": "pending", "attempts": 0}`,
   `current = Stage.LOCAL_EVAL`) and resume.

## LOCAL_EVAL — manual rerun (debug / quick sanity check)

```bash
# 1) Render a one-off eval_config.yaml (adjust local_episodes as needed)
cd agents/vla-trainbot && python3 - <<'EOF'
import sys; sys.path.insert(0, "harness/core"); sys.path.insert(0, "harness/stages")
import local_eval
class Plugin:
    name = "gr00t"
    def eval_client_config(self):
        from pathlib import Path
        return Path("agents/evalbot/harness/configs/gr00t_n17_pourwater_openarm_o6.json")
cfg = {"eval": {"local_episodes": 10, "local_headless": False,
                "multitask": False, "pov_list": ["head", "wrist_L", "wrist_R"],
                "isaaclab_repo": "engines/sim/IsaacLab"}}
ckpt = "/home/asus/Gits/IsaacLab-GR00T/artifacts/checkpoints/gr00t/<run_name>"
open("/tmp/manual_local_eval.yaml", "w").write(
    local_eval.build_local_eval_config(cfg, ckpt, "<run_name>_manual", Plugin()))
EOF

# 2) Run it (DISPLAY=:0 puts IsaacSim on the real monitor, not headless)
cd ~/Gits/IsaacLab-GR00T
DISPLAY=:0 XAUTHORITY=/home/asus/.Xauthority python3 -u \
  agents/evalbot/harness/run_eval.py --config /tmp/manual_local_eval.yaml
```

Results: `agents/evalbot/var/eval/logs/<tag>_combined_episodes.log` (one line per
episode — but **only written once the whole client process exits**, not incrementally;
tail `<tag>_client_attempt1.log` for live per-episode progress) and `<tag>_server.log`
(policy-server log, check here first on a crash).

**⚠ Don't click into or type at the IsaacSim window during a run.** It has built-in debug
keyboard bindings (`R` = reset episode, `M` = switch scene) that fire on any keypress while
the window has focus; triggering one mid-run has caused a full client hang (105% CPU, no
output for 6+ minutes) — found live 2026-09-20.

## Resume & stop

- **Resume**: `run` re-enters `state.current`; completed stages skip, the interrupted one
  retries. TRAINING re-attaches to the live Pegasus job if still running (the HF Trainer
  auto-resumes from the latest `checkpoint-*`), else relaunches.
- **Stop**: `stop` (or the dashboard button) kills the detached job's local PIDs (and, for
  a still-running remote TRAINING job, the matching remote process via `pegasus.py`), and
  marks the stage `stopped` (`PipelineState.stop()`).

## Known pitfalls

1. **`ALL_PROXY` leak.** Exporting it in the orchestrator's launch shell lets it live for
   that process's entire lifetime and leak into LOCAL_EVAL's subprocess — crashing the
   policy server (`engines/vla/Isaac-GR00T/.venv` has no `pysocks`) on a `transformers`
   HTTP call that shouldn't even need network (the repo is already cached locally).
   `local_eval.py` now filters proxy env vars out defensively; still keep Pegasus-tunnel
   commands and orchestrator launches in separate shells.
2. **`checkpoint-<N>/` missing weight files** — by design (see Checkpoints above);
   `downloader.py` backfills symlinks automatically.
3. **Relative paths resolve against the wrong cwd.** `checkpoint_output_dir` and eval
   config's `config` field must be absolute — a relative path resolves against whatever
   the orchestrator's own cwd happens to be, or against `/tmp/` for a stage that writes
   its config to a tempfile.
4. **R/M keyboard reset** during LOCAL_EVAL — see above.
5. **Base-model `max_action_horizon` cap** — see the TRAINING section above.

## Dashboard

`trainbot.py dashboard` → two tabs: **Pipeline** (stage timeline, active-phase %/rate/ETA,
live train/eval loss with a log-scale toggle, lr, grad-norm, LOCAL_EVAL success rate, Stop
button) and **Pegasus** (GPU/CPU/process monitor, polled independently every 5s).

```bash
python3 -m unittest discover -s agents/vla-trainbot/tests   # CPU-only tests
python agents/vla-trainbot/trainbot.py status
```
