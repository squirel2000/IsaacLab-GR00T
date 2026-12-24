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
- Do **not** try to reach Pegasus by switching Wi-Fi networks (`nmcli con up CJ86GJI4_5G`) or by adding host
  routes: from asus-4090 the SOCKS5 tunnel above is the only path (the jump host `gallop-lab-server` is on the lab
  LAN, 192.168.32.x). A `ConnectTimeout` on `/pegasus/login` means the tunnel is down or `ALL_PROXY` /
  `REQUESTS_CA_BUNDLE` are not exported — run `source agents/shared/tools/common/pegasus_env.sh`.
  `agents/shared/tools/common/wifi_switch.py` is a Windows-laptop-era tool and is irrelevant for Pegasus.
  See `agents/shared/tools/common/README.md`, "Reaching Pegasus".
- The tunnel's jump host (`gallop-lab-server`) is a single point of failure: its Wi-Fi
  driver kernel-panicked the host for 43 hours on 2026-08-31. Measured transfer speed is
  6.64 MB/s single-file. Every transfer must be resumable and every training run detached.

## Pegasus transport, verified end-to-end

Pegasus is never reached over SSH. All access goes through Jupyter's own HTTP/WebSocket
API, wrapped by `agents/shared/tools/common/pegasus.py` (`connect()` opens the kernel, `run()`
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
includes `agents/shared/tools/common/asus-corpnet-ca.pem` — this gets verified TLS with no root
access needed:

```bash
cat /etc/ssl/certs/ca-certificates.crt agents/shared/tools/common/asus-corpnet-ca.pem \
    > ~/.config/oa-server-proxy/ca-bundle-with-asus.pem
export REQUESTS_CA_BUNDLE=~/.config/oa-server-proxy/ca-bundle-with-asus.pem
export SSL_CERT_FILE=~/.config/oa-server-proxy/ca-bundle-with-asus.pem
```

`insecure=True` remains available as a fallback if no CA bundle is set up, but it's no
longer the default path.

On Linux, network switching does **not** go through `agents/shared/tools/common/wifi_switch.py`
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
| 0 | Build a randomized pour-water tier, then baseline it | done |
| 1 | Smoke-test the OpenDM pipeline on our data | done (**gate passed**) |
| 2 | The symmetric LoRA pair (DM0.5 vs GR00T N1.7) | trained, 30k/30k steps; loss-curve gate passed; **rollout gate FAILED** — see below |
| 3 | The measured comparison | DM0.5 not run at n=200 (gate failed); GR00T's own numbers (section 11) stand as the final comparison |

Fully specified in `openspec/changes/add-dm05-pourwater-eval/`.

## 8.4 gate verdict: FAILED — right-hand control not learned

10 real closed-loop rollouts of the trained LoRA checkpoint (clean tier): 0/10 success, but
that count alone is not diagnostic at n=10. Analyzing the saved per-step state/action data found
a specific, reproducible deficiency: **left arm and left hand move substantially and vary with
observation (0.4-2.1 rad joint ranges) — not a frozen or degenerate policy — but the right hand
is essentially inert (0.02-0.12 rad range over a full 1495-step episode) and the right arm is
substantially suppressed (0.15-0.5 rad).** Checked against two independent ground truths — the
raw training demonstrations and real GR00T N1.7 successes on the same task — both show
symmetric, full-magnitude bimanual engagement is normal and required (right-hand range 0.85-0.95
in both). DM0.5's LoRA produces right-hand motion 7-40x smaller than its own training data
demonstrates, despite that data containing it in abundance (989,990 frames). This is the
dexterous-hand-transfer gap design.md's own text anticipated (citing Dexora's π0 result), not an
artifact of task difficulty or small n. Full evidence in `task-8-9-report.md`.

Per design.md's own instruction for this outcome: the next move is a **grouped MLP action
projector** (factorised by `left_arm`/`right_arm`/`left_hand`/`right_hand`) rather than more
LoRA training or more data — the training data already contains full right-hand motion in
effectively unlimited supply, so the gap is architectural/transfer, not data volume.

## Final comparison (section 9)

| Arm | Tuning | Cameras | Tier | Final SR (n=200) | 95% CI | Steps to 90% |
|---|---|---|---|---|---|---|
| GR00T N1.7 | LoRA r32 | 3 | clean | 0.0% (0/200) | [0.0%, 1.9%] | never reaches 90% |
| GR00T N1.7 | LoRA r32 | 3 | randomized | 0.0% (0/200) | [0.0%, 1.9%] | never reaches 90% |
| DM0.5 | LoRA r32 | 3 | clean | not evaluated — 8.4 gate failed | n/a | n/a |
| DM0.5 | LoRA r32 | 3 | randomized | not evaluated — gate failed before this tier | n/a | n/a |
| GR00T N1.7 interim (reference, full FT) | full FT | 3 | clean | 13.0% (26/200) | [9.0%, 18.4%] | never reaches 90% |
| GR00T N1.7 interim (reference, full FT) | full FT | 3 | randomized | 2.0% (4/200) | [0.8%, 5.0%] | never reaches 90% |

*At 200 episodes per arm (α=.05, power=.80), differences below approximately 10 percentage
points are not resolvable by this measurement* (does not apply to DM0.5's rows, which carry a
qualitative gate finding from n=10, not a success-rate estimate).

**Bottom line**: neither tested parameter-efficient fine-tuning approach (GR00T N1.7 LoRA r32,
DM0.5 LoRA r32) transfers dexterous bimanual manipulation to this embodiment within the tested
budget (30k steps). GR00T's full fine-tune reaches a modest 13%/2%; both LoRA arms fail
outright, for reasons now independently diagnosed in DM0.5's case (right-hand control absent)
and still open in GR00T LoRA's case. A real, negative, useful answer to this project's question.

## 8.3 — hyper-parameters, both arms side by side

Both trained on Pegasus (2x H100 PCIe 80GB), one GPU each, same dataset
(`OpenArm_O6_PourWater_Sim_Dataset_0519`, 1000 episodes, 989,990 frames, 30fps) and the same
three cameras (`pov_list: [head, wrist_L, wrist_R]`). Neither pair is a true LoRA-vs-LoRA
comparison against a common baseline architecture — see design.md decision 3 for why (N1.7's
"interim" arm is its default partial-tune, `tune_projector=True, tune_diffusion_model=True`,
not a from-scratch full fine-tune; the true LoRA-vs-LoRA pair is GR00T N1.7 LoRA r32, reported
separately in section 11).

| | GR00T N1.7 interim (§6.4) | DM0.5 LoRA (§8.1) |
|---|---|---|
| Dataset | OpenArm_O6_PourWater_Sim_Dataset_0519 | same |
| Episodes | 1000 (989,990 frames) | same |
| Cameras | head, wrist_L, wrist_R (3) | same |
| Tuning method | default partial-tune (`tune_projector=True, tune_diffusion_model=True`; backbone + visual encoder frozen) | LoRA (`DM05LoraConfig` defaults) |
| LoRA rank | n/a (not a LoRA run) | r=32 |
| LoRA alpha | n/a | 16 |
| LoRA dropout | n/a | 0.0 |
| Learning rate | 1e-4 | 1e-4 (`--optimizer-config.base-lr`) |
| Warmup steps | (n1d7 profile default) | 1000 |
| Batch size / device | (n1d7 profile default) | 8 |
| GPU count | 1 (single H100) | 1 (single H100) |
| Total steps | 30,000 | 30,000 |
| Trainable params | 51.54% (see task-11-9-report.md) | 5.27% (324,281,376 / 6,153,393,584 — `lora_trainable_summary.json`'s own `trainable_ratio`) |
| Final loss | 0.0042 | 0.0169 (HF running avg) / fm_loss 0.006085 at step 30000 (see loss curve below) |

DM0.5-specific parameters (from the executed launch command, `--use-lora True
--trainer-config.fsdp1 False --model-config.precision-policy bf16_mixed
--nproc_per_node 1`):

| Parameter | Value | Source |
|---|---|---|
| `chunk_size` | 50 (OpenDM default, unchanged) | `--model-config.chunk-size` not passed at train time; serve-time config (`dm05_openarm_o6.json`) sets 50 explicitly |
| `output_action_dim` | 26 | inference-time only (`--inference-config.output-action-dim`); not a training-time parameter — OpenDM's internal action width is fixed, and the dataset's registered 26-dim all-JOINT `state_desc` (`CONVERSATION_DATA['openarm_o6_pourwater']`) is what actually drove training |
| `action_mode` | **RELATIVE, for all 26 dims** (arms AND hands) | `DM05DataConfig.action_mode` defaults to `ActionMode.RELATIVE` (`opendm/exp/dm05_exp.py` line 283) — **not overridden** by the executed training command. `BuildAction`'s `ActionRelative` step exempts only dims tagged `RobotStateDesc.GRIPPER` from delta-encoding (its own default `non_delta_ids=(GRIPPER,)`); our dataset's `state_desc` tags all 26 dims `JOINT` (`openarm_o6_dataset.py`'s own registration, and its comment: "a 6-DoF LinkerHand is none of those [EEF/GRIPPER] ... in relative action mode GRIPPER dims are kept absolute while JOINT dims are not"), so **nothing is exempted** — every dim, including both hands, is delta-from-state. Verified two ways: read `_action_transform()`'s call site directly (no override), and independently confirmed the registration file's own comment says the same thing. (An earlier pass at this check mistakenly inferred ABSOLUTE from the *raw* LeRobot parquet's `action` column looking numerically close to `observation.state` — that's a property of the raw dataset before OpenDM's own `BuildAction`/`ActionRelative` transform runs at load time, not of what the model actually trained on. Corrected before writing this table.) |
| `is_history` | trained **without** history regardless of the flag | design.md decision 7: `DM05DataConfig.build_dataset()` never passes `is_history` to `ChatTokenization` — only `--data-config.is-history` at *serve* time changes what the model sees. The LoRA is always trained history-free; serving decides separately whether to present history the fine-tune never saw. |

**Action-mode asymmetry vs GR00T, disclosed per this project's own precedent that an
unrecorded difference here is indistinguishable from a model difference** (this project's
memory: action mode was worth ~13pp on a related can-sorting ablation, `n17_lr1e4_150k_0614`
relative 89% vs `n17_lr1e4_150k_0615` absolute 76%): GR00T's `openarm_o6_modalities.py` uses a
**mixed** representation — arms RELATIVE, hands ABSOLUTE (`_ARM_ACTION`/`_HAND_ACTION` in that
file). DM0.5 (above) is **fully RELATIVE** — arms match GR00T, but hands do not. This is a real,
unresolved confound for the hands dimension specifically, not something this task normalizes
away.

**Open-loop chunk-length asymmetry (design.md decision 3's third named asymmetry), disclosed
per the plan's own instruction:** GR00T's `gr00t_infer_agent.py` steps every action of its
returned `(16, 1, 28)` tensor before the next observation — 16 actions, ~0.5s open-loop at 30Hz.
DM0.5 is configured at `chunk_size: 50` — ~1.7s open-loop at 30Hz, roughly 3x longer before its
next observation. Not equalized in this comparison; reported here so it isn't mistaken for a
model-quality difference.

### 8.4 — gate: loss curve (see task-8-9-report.md for the rollout half and the verdict)

DM0.5 LoRA's fm_loss, windowed ±100-step average from the locally-pulled `trainer_state.json`:

| Step | fm_loss (windowed avg) |
|---|---|
| 1 | 0.637 |
| 5,000 | 0.0160 |
| 10,000 | 0.0108 |
| 15,000 | 0.0090 |
| 20,000 | 0.0072 |
| 25,000 | 0.0072 |
| 30,000 | 0.0067 |

Monotonically descending (one 20k-25k flat span, not a reversal), no plateau — this half of the
gate passes. See task-8-9-report.md for the rollout-degeneracy half and the combined verdict.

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
