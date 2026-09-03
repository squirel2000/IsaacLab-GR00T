# dm05-trainbot

Research evaluation of **Dexmal DM0.5** as a candidate VLA for OpenArm O6, compared
against our GR00T N1.7 baseline on the pour-water task
(`Isaac-Pour-Water-OpenArm-DexHand-v0`).

> **Gemma-licensed weights.** DM0.5's code (OpenDM) is Apache-2.0 but its weights are
> under the Gemma licence — commercial use permitted, but a Prohibited Use Policy passes
> through to derivatives. `artifacts/checkpoints/dm05/` stays separate from
> `artifacts/checkpoints/gr00t/` for that reason. See [charter.md](charter.md).

## What DM0.5 is

A Gemma-derived backbone fine-tuned by Dexmal, served through their OpenDM stack
(pinned at `1890b1dd59e45901c494db543dde43792117edd7` in `engines/vla/opendm`, tracked as
a gitlink and resolved via the `opendm` key in `workspace.yaml`). OpenDM's action space is
fixed at 32 dims, padded; our OpenArm O6 task uses 26 (`left_arm` 0:7, `right_arm` 7:14,
`left_hand` 14:20, `right_hand` 20:26), so `output_action_dim: 26` and the remaining 6 are
padding, not a modelling choice.

## Task and dataset

- Task: `Isaac-Pour-Water-OpenArm-DexHand-v0`. Can-sorting is disqualified — N1.7 already
  scores 100/100 there.
- Dataset: `datasets/OpenArm_O6_PourWater_Sim_Dataset_0519` — 1000 episodes, 989,990
  frames, 30 fps, 6.7 GB, `robot_type: openarm_linkerhand_o6`.
- Cameras: `pov_list: [head, wrist_L, wrist_R]` on both arms. Image prompt order is
  exactly `Head`, `Left wrist`, `Right wrist`.

## Prerequisites

Training runs on Pegasus (`pa-jp-v1`, 2x H100 PCIe 80 GB), reached over Jupyter
HTTP/WebSocket — **never SSH**:

- Pegasus is reached through `~/bin/oa-proxy`, which opens a SOCKS5 listener on
  `127.0.0.1:1080` by tunnelling to `gallop-lab-server`. Start it before any Pegasus
  command and export `ALL_PROXY=socks5h://127.0.0.1:1080`.
- The PAC file under `~/.config/oa-server-proxy/` is a routing rule served by
  `oa-pac.service` — it is **not** the tunnel itself and does not substitute for
  `oa-proxy` being up.
- TLS to Pegasus needs `insecure=True` from this machine (the server's certificate lives
  in the Windows trust store, which this host doesn't have).
- To switch networks on Linux, use `nmcli con up CJ86GJI4_5G` —
  `agents/tools/common/wifi_switch.py` is netsh/PowerShell-only and does not work here.
- The tunnel's jump host (`gallop-lab-server`) is a single point of failure: its Wi-Fi
  driver kernel-panicked the host for 43 hours on 2026-08-31. Measured transfer speed is
  6.64 MB/s single-file. Every transfer must be resumable and every training run detached.

## Launch

```bash
python agents/dm05-trainbot/harness/convert_lerobot_to_jsonl.py \
  --src datasets/OpenArm_O6_PourWater_Sim_Dataset_0519 --dst <opendm jsonl dir>

bash agents/dm05-trainbot/harness/launch_lora.sh \
  --dataset openarm_o6_pourwater --steps <N1.7's step budget> \
  --out artifacts/checkpoints/dm05/pourwater_lora_3cam
```

Not yet implemented — added incrementally by
`openspec/changes/add-dm05-pourwater-eval/tasks.md` sections 3 (converter) and 7 (LoRA
pair). This README documents the runbook as it will operate once those land.

### `--data-config.image-dir` must point at the original dataset, not the JSONL tree

The converter writes each episode's JSONL referencing its video by a `../videos/...`
relative URL (e.g. `../videos/chunk-000/observation.images.head/episode_000000.mp4`).
OpenDM's `LoadImages` transform resolves that with
`os.path.join(image_dir, url.lstrip("./"))` — `lstrip("./")` strips the leading `../`
down to `videos/...`, so `image_dir` must be a directory that itself contains a
`videos/` subdirectory in that layout. That is the **original LeRobot dataset root**,
not the JSONL output directory the converter writes to (which is a *sibling* tree with
no `videos/` folder of its own — `datasets/OpenArm_O6_PourWater_OpenDM_JSONL/` sits
next to `datasets/OpenArm_O6_PourWater_Sim_Dataset_0519/`, not inside it).

```bash
--data-config.jsonl-dir datasets/OpenArm_O6_PourWater_OpenDM_JSONL \
--data-config.image-dir datasets/OpenArm_O6_PourWater_Sim_Dataset_0519
```

Getting `image-dir` wrong doesn't raise at startup — every image load fails at the
first training/inference batch instead.

## Tuning method

LoRA on both arms, same data, same camera set, same step budget as the GR00T N1.7
baseline. Full fine-tunes are reference only, never the measured pair — this is the
correction the RLDX-1 change had to make for exactly the same reason.

## Metrics

Final success rate with a 95% Wilson interval, and training steps to first reach 90%.
Success comes from episode logs, **never** from counting video filenames (RLDX-1's Phase 0
read 94.06% by filename against a true 95.45%, because step-limit-exhausted episodes are
skipped for video recording and rollout can overshoot its per-env episode target).

≥200 episodes per arm. State in every report that below ~10 pp is unresolvable at that
count (α=.05, power=.80).

## Status

| Phase | What | Result |
|---|---|---|
| 0 | Build a randomized pour-water tier, then baseline it | not started |
| 1 | Smoke-test the OpenDM pipeline on our data | not started (**gate**) |
| 2 | The symmetric LoRA pair (DM0.5 vs GR00T N1.7) | not started (**gate**) |
| 3 | The measured comparison | not started |

Fully specified in `openspec/changes/add-dm05-pourwater-eval/`.

## Layout

```
harness/
  convert_lerobot_to_jsonl.py   # LeRobot v2 -> OpenDM JSONL (task 3)
  configs/openarm_o6_dataset.py # registers openarm_o6_pourwater + 26-dim state_desc (task 3)
  launch_lora.sh                 # detached, resumable LoRA launch wrapper (task 7.6)
tests/                           # unittest, run via `python3 -m unittest discover` (task 3)
var/                             # run state / logs (gitignored)
```

Checkpoints go to `artifacts/checkpoints/dm05/` — see
[../../artifacts/checkpoints/dm05/README.md](../../artifacts/checkpoints/dm05/README.md)
for why that path is separate from `artifacts/checkpoints/gr00t/`.
