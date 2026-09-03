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
- TLS: see "Pegasus transport, verified end-to-end" below — the CA-bundle path is
  preferred (verified TLS, no root needed), `insecure=True` is the fallback.
- To switch networks on Linux, use `nmcli con up CJ86GJI4_5G` —
  `agents/tools/common/wifi_switch.py` is netsh/PowerShell-only and does not work here.
- The tunnel's jump host (`gallop-lab-server`) is a single point of failure: its Wi-Fi
  driver kernel-panicked the host for 43 hours on 2026-08-31. Measured transfer speed is
  6.64 MB/s single-file. Every transfer must be resumable and every training run detached.

## Pegasus transport, verified end-to-end

Pegasus is never reached over SSH. All access goes through Jupyter's own HTTP/WebSocket
API, wrapped by `agents/tools/common/pegasus.py` (`connect()` opens the kernel, `run()`
executes on it). SSH is used for exactly one thing: `~/bin/oa-proxy` tunnels to
`gallop-lab-server` and opens a SOCKS5 listener on `127.0.0.1:1080` — that listener, not
an SSH session to Pegasus itself, is the transport `pegasus.py` rides on. The PAC file
under `~/.config/oa-server-proxy/` is a separate thing: it's a routing rule served by
`oa-pac.service` for Chrome's own proxying, and by itself does nothing to make Pegasus
reachable from this codebase — only `oa-proxy` being up does that.

Before calling into `pegasus.py`, export:

```bash
export ALL_PROXY=socks5h://127.0.0.1:1080
```

For TLS, prefer pointing `REQUESTS_CA_BUNDLE` and `SSL_CERT_FILE` at a bundle that
includes `agents/tools/common/asus-corpnet-ca.pem` — this gets verified TLS with no root
access needed:

```bash
cat /etc/ssl/certs/ca-certificates.crt agents/tools/common/asus-corpnet-ca.pem \
    > ~/.config/oa-server-proxy/ca-bundle-with-asus.pem
export REQUESTS_CA_BUNDLE=~/.config/oa-server-proxy/ca-bundle-with-asus.pem
export SSL_CERT_FILE=~/.config/oa-server-proxy/ca-bundle-with-asus.pem
```

`insecure=True` remains available as a fallback if no CA bundle is set up, but it's no
longer the default path.

On Linux, network switching does **not** go through `agents/tools/common/wifi_switch.py`
— that script shells out to `netsh`/PowerShell and is Windows-only. Use
`nmcli con up <SSID>` instead.

Verified against the live box (venv built from `harness/requirements-pegasus.txt`):

```
$ ALL_PROXY=socks5h://127.0.0.1:1080 REQUESTS_CA_BUNDLE=... SSL_CERT_FILE=... python - <<'PY'
import pegasus as pg
s = pg.connect(); assert s._insecure is False
pg.run(s, "hostname; nvidia-smi --query-gpu=index,utilization.gpu,memory.used --format=csv,noheader")
PY
pa-jp-v1
0, 25 %, 8398 MiB
1, 52 %, 8397 MiB
```

### Jump host reliability and what it means for later tasks

`gallop-lab-server` (`gallop-lab-dt-01`) — the box `oa-proxy` SSHes through — was
unreachable for about 43 hours, from 2026-08-31 15:13 to 2026-09-02 09:52. Per its
journal, the `mt7925e` Wi-Fi driver hung (`driver own failed`, repeated roughly 20 times
over 23 seconds), then a `chip reset failed`, and the host went down with a kernel page
fault. The host is dual-homed — wired `eno1` (172.21.18.66/23, the corpnet path to
Pegasus) and Wi-Fi `wlp7s0` (192.168.32.165/24, on `OMAP-Motion-5G`, the side this
workspace's tunnel actually uses) — so a Wi-Fi driver crash took down the only route this
workspace has. The wired side isn't reachable from `asus-4090`, so there's no bypass
today. Disabling Wi-Fi power-save on `gallop-lab-server` would help but needs an
interactive `sudo` password on that remote machine, which nothing here can supply — it
remains a manual follow-up.

That single point of failure has three consequences for every later task in this change:

1. **Every long transfer must be resumable.** `pegasus.py` provides `download_resumable`
   and a size-comparison-resumable `put` for exactly this reason. A plain copy that
   restarts from zero on a dropped connection must not replace them.
2. **Training runs must be launched detached and polled**, never babysat over an
   interactive session — the tunnel can and has died mid-session, and an interactive
   session dies with it.
3. **Link quality is marginal even while the jump host is healthy.** Measured RTT to the
   gateway over this path was min 0.996 / avg 38.6 / max 122.5 ms with 37.4 ms jitter,
   versus 0.27 / 0.41 / 0.58 ms for a wired host on the same network segment. Design
   around latency and jitter, not just outright downtime.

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
