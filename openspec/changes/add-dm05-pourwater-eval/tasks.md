# DM0.5 vs GR00T N1.7 on OpenArm Pour-Water — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Determine whether Dexmal DM0.5 outperforms GR00T N1.7 on the OpenArm O6 pour-water task, with a comparison symmetric enough that any difference is attributable to the model rather than to tuning method or camera count.

**Architecture:** OpenDM joins the repo as an engine gitlink; a `dm05-trainbot` agent owns dataset conversion and LoRA launching; evalbot gains an HTTP policy adapter so `run_eval.py` can drive DM0.5 through the existing IsaacLab task exactly as it drives GR00T. Training runs on the Pegasus 2×H100 box over its Jupyter transport; evaluation runs on the local 4090 to avoid the renderer domain shift the RLDX-1 spike found on H100.

**Tech Stack:** Python 3.11, OpenDM (Apache-2.0 code), IsaacSim 5.1.0.0 + IsaacLab 2.3.2, LeRobot v2 datasets, ZeroMQ (incumbent transports) and HTTP/JSON (DM0.5), `agents/tools/common/pegasus.py` for the H100.

**Spec:** [`proposal.md`](proposal.md), [`design.md`](design.md), [`specs/dm05-integration/spec.md`](specs/dm05-integration/spec.md), [`specs/dm05-pourwater-eval/spec.md`](specs/dm05-pourwater-eval/spec.md)

## Global Constraints

- **Task:** `Isaac-Pour-Water-OpenArm-DexHand-v0`. Can-sorting is disqualified — N1.7 scores 100/100 there.
- **Dataset:** `datasets/OpenArm_O6_PourWater_Sim_Dataset_0519` — 1000 episodes, 989,990 frames, 30 fps, 6.7 GB, `robot_type: openarm_linkerhand_o6`.
- **Dimensions:** 26 (`left_arm` 0:7, `right_arm` 7:14, `left_hand` 14:20, `right_hand` 20:26). `output_action_dim: 26`, inside OpenDM's fixed 32-dim padded action space.
- **Cameras:** `pov_list: [head, wrist_L, wrist_R]` on **both** arms. Image prompt order is exactly `Head`, `Left wrist`, `Right wrist`.
- **Tuning method:** DM0.5 is LoRA. N1.7 has no LoRA on this codebase's current `develop` (confirmed by git-history investigation, design.md decision 3) — Phase 1 uses its default partial tune (`tune_projector`+`tune_diffusion_model` only) as an interim baseline, matched to DM0.5's step budget; §11 ports N1.7 LoRA in parallel and Phase 2 reports it alongside Phase 1. Full/default fine-tunes are reference only, never the sole comparison arm.
- **Episodes:** ≥200 per arm. State in every report that below ~10 pp is unresolvable at that count (α=.05, power=.80).
- **Metrics:** final success rate with 95% Wilson interval, **and** training steps to first reach 90%. Success comes from episode logs, never from video filenames.
- **Checkpoint root:** `artifacts/checkpoints/dm05/`. Never `artifacts/checkpoints/gr00t/`.
- **Paths:** resolve through `workspace.yaml` keys. Never hardcode.
- **Pegasus:** `pa-jp-v1`, 2 x H100 PCIe 80 GB (both idle as of 2026-09-02), 388 GB free on `/data`. Reached over Jupyter HTTP/WebSocket via `~/bin/oa-proxy` (SOCKS5 on `127.0.0.1:1080` through `gallop-lab-server`), never SSH. Requires `ALL_PROXY=socks5h://127.0.0.1:1080`, `insecure=True` for TLS, and the `_open_ws` proxy fix in task 5.4.
- **Transfers:** measured 6.64 MB/s single-file. The link runs over the gateway's Wi-Fi, whose driver kernel-panicked the host for 43 hours on 2026-08-31. Every transfer must be resumable and every training run detached.

---

## 1. Track OpenDM as an engine

**Files:**
- Create: `engines/vla/opendm` (gitlink)
- Modify: `workspace.yaml`, `paths.env`

**Interfaces:**
- Produces: `WS_OPENDM` env var and the `opendm` workspace key, consumed by every later task.

- [ ] 1.1 Clone OpenDM into `engines/vla/opendm` and record the HEAD commit

```bash
cd /home/asus/Gits/IsaacLab-GR00T
git clone https://github.com/dexmal/opendm.git engines/vla/opendm
git -C engines/vla/opendm rev-parse HEAD    # record this value; it goes in the agent README
```

- [ ] 1.2 Confirm it is tracked as a gitlink with no `.gitmodules` entry, matching the other engines

```bash
git ls-files -s engines/vla/opendm          # expect mode 160000
test ! -f .gitmodules && echo "no .gitmodules — consistent with the other engines"
```

- [ ] 1.3 Add the workspace key and the paths export

Add to `workspace.yaml` under the `engines` block, next to `starvla`:

```yaml
opendm: engines/vla/opendm
```

Add the matching export to `paths.env` alongside the other `WS_*` entries:

```bash
export WS_OPENDM="$WS_ROOT/engines/vla/opendm"
```

- [ ] 1.4 Verify the key resolves from a subdirectory

```bash
cd /home/asus/Gits/IsaacLab-GR00T/agents/evalbot && source ../../paths.env && echo "$WS_OPENDM"
```
Expected: the absolute path to `engines/vla/opendm`.

- [ ] 1.5 Commit

```bash
git add workspace.yaml paths.env engines/vla/opendm
git commit -m "feat: track OpenDM as an engine with a workspace key"
```

## 2. Create the dm05-trainbot agent and verify the weights licence

**Files:**
- Create: `agents/dm05-trainbot/{charter.md,config.yaml,README.md}`, `artifacts/checkpoints/dm05/README.md`
- Modify: `agents/README.md`

**Interfaces:**
- Produces: the agent directory that sections 3–9 write into; the recorded licence finding that gates section 8.

- [x] 2.1 DM0.5 **weights** licence verified from a primary source — **Gemma, not Apache-2.0**

`https://huggingface.co/Dexmal/DM05` declares `license: gemma` in its model card metadata
(confirmed via the HF API: `cardData.license == "gemma"`, tag `license:gemma`); the repo
carries no `LICENSE` file. The OpenDM *code* at `github.com/dexmal/opendm` is separately
Apache-2.0 — the two must not be conflated.

Gemma's terms permit commercial use but attach a Prohibited Use Policy whose restrictions
**pass through to derivatives**, so any checkpoint fine-tuned from DM0.5 inherits them.
Lighter than RLDX-1's non-commercial weights, but still a constraint, and the reason
`artifacts/checkpoints/dm05/` stays separate from the GR00T checkpoint path.

Side finding: the licence is vendor evidence that the backbone is Gemma-derived, which
secondary reporting had claimed and the feasibility report had declined to accept without
a primary source.

- [ ] 2.2 Write `agents/dm05-trainbot/charter.md`

Follow `agents/rldx-trainbot/charter.md` in structure. It must state: the mission (research comparison of DM0.5 against the N1.7 baseline on OpenArm pour-water); the licence finding from 2.1 verbatim with its URL, and — if non-commercial — the same path boundary RLDX-1 uses; the engines used, resolved via `workspace.yaml` keys (`opendm`, `isaac_gr00t_n1d7`, `isaaclab`); what the agent owns (the converter, the DM0.5 LoRA launcher, the modality registration); and the measurement rules from the Global Constraints above.

- [ ] 2.3 Write `agents/dm05-trainbot/config.yaml` following `agents/vla-trainbot/config.yaml`

```yaml
agent: dm05-trainbot
purpose: evaluate Dexmal DM0.5 against the GR00T N1.7 baseline on OpenArm pour-water

engines:
  - opendm
  - isaac_gr00t_n1d7
  - isaaclab

outputs:
  checkpoints: artifacts/checkpoints/dm05
  state: var/state.json
  reports: var/
```

- [ ] 2.4 Write `agents/dm05-trainbot/README.md` as the runbook

It must carry the Pegasus prerequisite in the words the spec requires: that Pegasus is reached through `~/bin/oa-proxy`, which opens a SOCKS5 listener on `127.0.0.1:1080` by tunnelling to `gallop-lab-server`; that the PAC file under `~/.config/oa-server-proxy/` is a routing rule served by `oa-pac.service`, not the tunnel; and that switching networks on Linux is `nmcli con up CJ86GJI4_5G`, because `agents/tools/common/wifi_switch.py` is netsh/PowerShell-only.

- [ ] 2.5 Create `artifacts/checkpoints/dm05/README.md` recording why DM0.5 derivatives are kept separate from the GR00T checkpoint path

- [ ] 2.6 Register the agent in `agents/README.md`'s table

```markdown
| [`dm05-trainbot/`](dm05-trainbot/) | Research evaluation of Dexmal DM0.5 vs the GR00T N1.7 baseline on pour-water | charter + harness |
```

- [ ] 2.7 Commit

```bash
git add agents/dm05-trainbot agents/README.md artifacts/checkpoints/dm05/README.md
git commit -m "feat: add dm05-trainbot agent with charter and runbook"
```

## 3. Convert the pour-water dataset to OpenDM JSONL

**Files:**
- Create: `agents/dm05-trainbot/harness/convert_lerobot_to_jsonl.py`
- Create: `agents/dm05-trainbot/harness/configs/openarm_o6_dataset.py`
- Test: `agents/dm05-trainbot/tests/test_convert_lerobot_to_jsonl.py`
- Note: this repo has no pytest; tests are `unittest` run via `python3 -m unittest discover`

**Interfaces:**
- Consumes: `WS_OPENDM` from task 1.
- Produces: `convert(src: Path, dst: Path) -> int` returning the frame count written; a registered OpenDM dataset name `openarm_o6_pourwater` with a 26-entry `state_desc`.

- [ ] 3.1 Write the failing test for frame-count preservation and video referencing

This repo has no pytest and no root test config; the one agent that declares a test command
uses `python3 -m unittest discover` with explicit `sys.path` setup (`agents/vla-trainbot/`).
Follow that, and build the fixture in the test rather than depending on a fixture framework.

```python
# agents/dm05-trainbot/tests/test_convert_lerobot_to_jsonl.py
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "harness"))

import pyarrow as pa
import pyarrow.parquet as pq

from convert_lerobot_to_jsonl import convert

EPISODES, FRAMES = 2, 15


def build_fixture(root: Path) -> Path:
    """A minimal LeRobot v2 tree: 2 episodes x 15 frames, 26-dim state/action."""
    (root / "meta").mkdir(parents=True)
    (root / "meta" / "tasks.jsonl").write_text(
        json.dumps({"task_index": 0, "task": "pour the water into the mug"}) + "\n",
        encoding="utf-8")
    chunk = root / "data" / "chunk-000"
    chunk.mkdir(parents=True)
    for ep in range(EPISODES):
        pq.write_table(
            pa.table({
                "observation.state": [[float(i)] * 26 for i in range(FRAMES)],
                "action": [[float(i)] * 26 for i in range(FRAMES)],
                "task_index": [0] * FRAMES,
            }),
            chunk / f"episode_{ep:06d}.parquet")
    return root


class ConvertTest(unittest.TestCase):
    def test_preserves_frames_and_references_video(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = build_fixture(Path(tmp) / "src")
            dst = Path(tmp) / "out"
            written = convert(src, dst)

            files = sorted(dst.glob("*.jsonl"))
            self.assertEqual(len(files), EPISODES)
            lines = [l for f in files for l in f.read_text(encoding="utf-8").splitlines() if l.strip()]
            self.assertEqual(written, len(lines))
            self.assertEqual(written, EPISODES * FRAMES)

            frame = json.loads(lines[0])
            self.assertLessEqual({"images_1", "images_2", "images_3", "state", "prompt"}, set(frame))
            self.assertEqual(frame["images_1"]["type"], "video")
            self.assertIn("head", frame["images_1"]["url"])
            self.assertIn("wrist_L", frame["images_2"]["url"])
            self.assertIn("wrist_R", frame["images_3"]["url"])
            self.assertEqual(frame["images_1"]["frame_idx"], 0)
            self.assertEqual(len(frame["state"]), 26)
            self.assertEqual(frame["prompt"], "pour the water into the mug")

    def test_frame_index_increments_within_an_episode(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = build_fixture(Path(tmp) / "src")
            dst = Path(tmp) / "out"
            convert(src, dst)
            lines = sorted(dst.glob("*.jsonl"))[0].read_text(encoding="utf-8").splitlines()
            idx = [json.loads(l)["images_1"]["frame_idx"] for l in lines if l.strip()]
            self.assertEqual(idx, list(range(FRAMES)))


if __name__ == "__main__":
    unittest.main()
```

- [ ] 3.2 Run it to confirm it fails

```bash
cd /home/asus/Gits/IsaacLab-GR00T
python3 -m unittest discover -s agents/dm05-trainbot/tests -v
```
Expected: FAIL with `ModuleNotFoundError: No module named 'convert_lerobot_to_jsonl'`.

- [ ] 3.3 Implement the converter

Use `pyarrow` directly rather than pandas: pandas is absent from the system Python (pyarrow is
present), and parquet is pyarrow's own format, so the pandas round-trip buys nothing and costs
an environment constraint.

```python
# agents/dm05-trainbot/harness/convert_lerobot_to_jsonl.py
"""LeRobot v2 -> OpenDM JSONL, referencing the existing MP4s rather than
decoding them. Extracting frames would multiply the 6.7 GB dataset by roughly
the codec's inter-frame ratio for no gain: OpenDM accepts
{"type": "video", "url": ..., "frame_idx": N} per image field.

pyarrow rather than pandas on purpose -- the system Python has pyarrow but not
pandas, and parquet is pyarrow's native format.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import pyarrow.parquet as pq

# LeRobot video key -> OpenDM images_N, in the order of the service's image prompts
# ("Head", "Left wrist", "Right wrist"). The order is load-bearing: OpenDM maps
# images_1..3 positionally onto those prompts.
CAMERAS = ("head", "wrist_L", "wrist_R")


def _prompt_for(meta_dir: Path, task_index: int) -> str:
    for line in (meta_dir / "tasks.jsonl").read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        rec = json.loads(line)
        if rec["task_index"] == task_index:
            return rec["task"]
    raise KeyError(f"task_index {task_index} not found in {meta_dir / 'tasks.jsonl'}")


def convert(src: Path | str, dst: Path | str) -> int:
    """Write one .jsonl per episode into dst. Returns the total frames written."""
    src, dst = Path(src), Path(dst)
    dst.mkdir(parents=True, exist_ok=True)
    written = 0

    for parquet in sorted(src.glob("data/*/episode_*.parquet")):
        table = pq.read_table(parquet)
        cols = {name: table.column(name).to_pylist() for name in table.column_names}
        n = table.num_rows
        stem, chunk = parquet.stem, parquet.parent.name
        prompt = _prompt_for(src / "meta", cols["task_index"][0])

        with (dst / f"{stem}.jsonl").open("w", encoding="utf-8") as out:
            for i in range(n):
                frame = {
                    f"images_{k + 1}": {
                        "type": "video",
                        "url": f"../videos/{chunk}/observation.images.{cam}/{stem}.mp4",
                        "frame_idx": i,
                    }
                    for k, cam in enumerate(CAMERAS)
                }
                frame["state"] = [float(x) for x in cols["observation.state"][i]]
                frame["action"] = [float(x) for x in cols["action"][i]]
                frame["prompt"] = prompt
                out.write(json.dumps(frame, ensure_ascii=False) + "\n")
                written += 1

    return written


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--src", type=Path, required=True)
    ap.add_argument("--dst", type=Path, required=True)
    args = ap.parse_args()
    print(f"{convert(args.src, args.dst)} frames written to {args.dst}")


if __name__ == "__main__":
    main()
```

- [ ] 3.4 Run the tests to confirm they pass

```bash
python3 -m unittest discover -s agents/dm05-trainbot/tests -v
```
Expected: both tests PASS.

- [ ] 3.5 Register the dataset and its 26-dim descriptor for OpenDM

```python
# agents/dm05-trainbot/harness/configs/openarm_o6_dataset.py
"""Self-registering OpenDM dataset entry. OpenDM's loader imports this file and
the register_dataset call runs at module scope, the same mechanism
opendm/dataset/libero.py uses.

All 26 dims are tagged JOINT: RobotStateDesc offers only JOINT / EEF / GRIPPER,
and a 6-DoF LinkerHand is none of those. GRIPPER would be wrong — it means a
single 1-D open/close, and in relative action mode GRIPPER dims are kept
absolute while JOINT dims are not."""
from opendm.constants.robot import RobotStateDesc
from opendm.dataset.register import register_dataset

OPENARM_O6_STATE_DESC = [RobotStateDesc.JOINT] * 26      # left_arm 7, right_arm 7, left_hand 6, right_hand 6

register_dataset(
    {
        "openarm_o6_pourwater": {
            # Paths are relative to the OpenDM repo root. Training overrides them with
            # --data-config.jsonl-dir / --data-config.image-dir, because the data lives
            # outside the repo on both machines (locally under datasets/, on Pegasus under
            # /data/VLA/tingying/datasets/pourwater). These defaults exist so the entry is
            # self-describing, not because anything is expected at them.
            "jsonl_dir": "./data/openarm_o6_pourwater/jsonl/",
            "image_dir": "./data/openarm_o6_pourwater/",
            "image_keys": ["images_1", "images_2", "images_3"],
            "image_prompts": ["Head", "Left wrist", "Right wrist"],
            "state_desc": OPENARM_O6_STATE_DESC,
        },
    }
)
```

- [ ] 3.6 Run the converter on the real dataset and verify the frame count

```bash
cd /home/asus/Gits/IsaacLab-GR00T
D=datasets/OpenArm_O6_PourWater_OpenDM_JSONL
python3 agents/dm05-trainbot/harness/convert_lerobot_to_jsonl.py \
  --src datasets/OpenArm_O6_PourWater_Sim_Dataset_0519 --dst "$D"
find "$D" -name '*.jsonl' | wc -l    # expect 1000
cat "$D"/*.jsonl | wc -l             # expect 989990
du -sh "$D"                          # expect < 1G
```

Also confirm the video URLs a frame carries actually resolve, since nothing else checks that
the naming convention assumed by `CAMERAS` matches the dataset on disk:

```bash
python3 - <<'PY'
import json, pathlib
d = pathlib.Path("datasets/OpenArm_O6_PourWater_OpenDM_JSONL")
src = pathlib.Path("datasets/OpenArm_O6_PourWater_Sim_Dataset_0519")
frame = json.loads(sorted(d.glob("*.jsonl"))[0].read_text().splitlines()[0])
for k in ("images_1", "images_2", "images_3"):
    p = (d / frame[k]["url"]).resolve()
    print(f"{k}: {'OK ' if p.is_file() else 'MISSING'} {p}")
PY
```
Every line must read OK. If they read MISSING, the `../videos/...` prefix in `CAMERAS` does
not match the dataset layout — fix the converter, not the check.

- [ ] 3.7 Commit

```bash
git add agents/dm05-trainbot/harness agents/dm05-trainbot/tests
git commit -m "feat: convert pour-water LeRobot data to OpenDM JSONL by video reference"
```

## 4. Serve DM0.5 into the existing IsaacLab task

**Files:**
- Create: `agents/evalbot/harness/utils/dm05_client_adapter.py`
- Create: `agents/evalbot/harness/configs/dm05_openarm_o6.json`
- Create: `agents/evalbot/harness/configs/pegasus/dm05_openarm_o6.json`
- Modify: `agents/evalbot/harness/utils/policy_client_factory.py` (add a `"dm05"` branch beside `"rldx"`)
- Modify: `agents/evalbot/harness/run_eval.py:112-143` (`server_workdir_activate`, `server_cmd`)
- Test: `agents/evalbot/tests/test_dm05_client_adapter.py` (new directory — `agents/evalbot/` has none yet)

**Interfaces:**
- Consumes: `WS_OPENDM` (task 1); the image-prompt order fixed in the Global Constraints.
- Produces: `Dm05ClientAdapter(host, port, action_split, timeout_s, history_frames)` exposing `get_action(obs) -> dict[str, np.ndarray]` keyed `action.left_arm` / `action.right_arm` / `action.left_hand` / `action.right_hand`, and `reset() -> None`. `build_policy_client(args_cli)` returns it when `args_cli.policy == "dm05"`.

- [ ] 4.1 Write the failing test for request shaping and response unpacking

Same convention as task 3: `unittest`, explicit `sys.path` setup, no pytest. `agents/evalbot/`
has no `tests/` directory yet and `harness/` has no `__init__.py`, so the adapter is imported
by putting `harness/` on the path — matching `agents/vla-trainbot/tests/test_gpu_monitor.py`.

```python
# agents/evalbot/tests/test_dm05_client_adapter.py
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "harness"))

import numpy as np

from utils.dm05_client_adapter import Dm05ClientAdapter


class FakePost:
    """Stands in for requests.post; records the body and returns a fixed chunk."""

    def __init__(self, horizon: int = 2, dim: int = 26):
        self.body = None
        self._chunk = [[0.1 * (k + 1)] * dim for k in range(horizon)]

    def __call__(self, url, json, timeout):
        self.body = json
        chunk = self._chunk

        class Response:
            status_code = 200

            @staticmethod
            def json():
                return {"actions": chunk, "metadata": {"latency_ms": 12.3}}

            @staticmethod
            def raise_for_status():
                return None

        return Response()


def make_obs(cameras=("video.camera", "video.camera_wrist_L", "video.camera_wrist_R")):
    obs = {c: np.zeros((1, 4, 4, 3), np.uint8) for c in cameras}
    obs.update({
        "state.left_arm": np.zeros((1, 7)), "state.right_arm": np.zeros((1, 7)),
        "state.left_hand": np.zeros((1, 6)), "state.right_hand": np.zeros((1, 6)),
        "annotation.human.task_description": ["pour the water"],
    })
    return obs


class Dm05AdapterTest(unittest.TestCase):
    def test_request_keys_are_contiguous_and_state_is_ordered(self):
        post = FakePost()
        adapter = Dm05ClientAdapter(host="h", port=1, _post=post)
        adapter.get_action(make_obs())

        observation = post.body["observation"]
        self.assertEqual(list(observation["images"]), ["1", "2", "3"])
        self.assertEqual(len(observation["state"]), 26)
        self.assertEqual(observation["prompt"], "pour the water")

    def test_action_chunk_splits_into_limb_keys(self):
        adapter = Dm05ClientAdapter(host="h", port=1, _post=FakePost(horizon=2))
        out = adapter.get_action(make_obs())

        self.assertEqual(out["action.left_arm"].shape, (2, 7))
        self.assertEqual(out["action.right_arm"].shape, (2, 7))
        self.assertEqual(out["action.left_hand"].shape, (2, 6))
        self.assertEqual(out["action.right_hand"].shape, (2, 6))

    def test_camera_count_mismatch_raises_on_first_observation(self):
        # The adapter knows its image prompts at construction but only learns how many
        # cameras the rollout supplies on the first call, so this is where it must fail.
        adapter = Dm05ClientAdapter(host="h", port=1, image_prompts=["Head"], _post=FakePost())
        with self.assertRaises(ValueError) as ctx:
            adapter.get_action(make_obs())
        self.assertIn("image prompt", str(ctx.exception).lower())

    def test_action_split_wider_than_the_response_raises(self):
        adapter = Dm05ClientAdapter(host="h", port=1, _post=FakePost(dim=14))
        with self.assertRaises(ValueError):
            adapter.get_action(make_obs())


if __name__ == "__main__":
    unittest.main()
```

- [ ] 4.2 Run it to confirm it fails

The adapter imports `numpy` and `cv2`; the system Python has neither. Run these tests under
the IsaacSim client env, which is where the adapter actually executes:

```bash
cd /home/asus/Gits/IsaacLab-GR00T
/home/asus/miniforge3/envs/env_isaaclab/bin/python -m unittest discover -s agents/evalbot/tests -v
```
Expected: FAIL with `ModuleNotFoundError: No module named 'utils.dm05_client_adapter'`.

- [ ] 4.3 Implement the adapter

```python
# agents/evalbot/harness/utils/dm05_client_adapter.py
"""DM0.5 (Dexmal OpenDM) policy client.

DM0.5 serves POST /v1/infer over HTTP with base64 images, while GR00T and
RLDX-1 speak ZeroMQ — so this is a transport adapter, not a new harness. The
rollout loop only ever sees get_action(obs).

Image keys must be contiguous 1-based strings mapping IN ORDER to the service's
--inference-config.image-prompts. A silent mismatch there would feed the wrist
view where the model expects the head view, so it is checked and raised.
"""
from __future__ import annotations

import base64
from typing import Any, Callable, Sequence

import cv2
import numpy as np

DEFAULT_IMAGE_PROMPTS = ("Head", "Left wrist", "Right wrist")
# rollout-loop obs keys, in the same order as DEFAULT_IMAGE_PROMPTS
OBS_CAMERA_KEYS = ("video.camera", "video.camera_wrist_L", "video.camera_wrist_R")
DEFAULT_ACTION_SPLIT = (("left_arm", 7), ("right_arm", 7), ("left_hand", 6), ("right_hand", 6))
STATE_ORDER = ("state.left_arm", "state.right_arm", "state.left_hand", "state.right_hand")


def _b64(img: np.ndarray) -> str:
    """RGB frame -> base64 JPEG.

    cv2 rather than Pillow on purpose: utils/episode_data_saver.py already encodes
    frames with cv2, and pegasus_deploy.py's REQUIRED_PY_PACKAGES verifies cv2 on the
    remote box but says nothing about Pillow. Encoding with Pillow would work locally
    and leave an undeclared dependency on the Pegasus deploy path.

    cv2 wants BGR; the rollout loop hands us RGB, so convert -- the same way
    episode_data_saver.py does before writing video.
    """
    if img.ndim == 4:
        img = img[0]
    bgr = cv2.cvtColor(img.astype(np.uint8), cv2.COLOR_RGB2BGR)
    ok, buf = cv2.imencode(".jpg", bgr, [int(cv2.IMWRITE_JPEG_QUALITY), 95])
    if not ok:
        raise ValueError("cv2.imencode failed to encode observation frame as JPEG")
    return base64.b64encode(buf.tobytes()).decode("ascii")


class Dm05ClientAdapter:
    def __init__(
        self,
        host: str,
        port: int,
        image_prompts: Sequence[str] = DEFAULT_IMAGE_PROMPTS,
        action_split: Sequence[tuple[str, int]] = DEFAULT_ACTION_SPLIT,
        robot_type: str | None = None,
        speed: str = "0.5",
        history_frames: int = 5,   # matches the server default in run_eval.py; 0 disables history
        timeout_s: float = 60.0,
        _post: Callable[..., Any] | None = None,
    ) -> None:
        self._url = f"http://{host}:{port}/v1/infer"
        self._prompts = tuple(image_prompts)
        self._split = tuple(action_split)
        self._robot_type = robot_type
        self._speed = speed
        self._history_frames = int(history_frames)
        self._timeout = timeout_s
        self._history: list[str] = []
        if _post is not None:
            self._post = _post
        else:
            import requests
            self._post = requests.post

    def reset(self) -> None:
        self._history.clear()

    def get_action(self, obs: dict[str, Any]) -> dict[str, np.ndarray]:
        present = [k for k in OBS_CAMERA_KEYS if k in obs]
        if len(present) != len(self._prompts):
            raise ValueError(
                f"camera/image prompt count mismatch: rollout supplied {len(present)} "
                f"cameras {present} but the service was configured with "
                f"{len(self._prompts)} image prompts {list(self._prompts)}"
            )
        images = {str(i + 1): _b64(obs[k]) for i, k in enumerate(present)}

        state: list[float] = []
        for key in STATE_ORDER:
            state.extend(np.asarray(obs[key]).reshape(-1).astype(float).tolist())

        prompt = obs.get("annotation.human.task_description", [""])
        prompt = prompt[0] if isinstance(prompt, (list, tuple)) else str(prompt)

        observation: dict[str, Any] = {
            "prompt": prompt,
            "state": state,
            "images": images,
            "speed": self._speed,
        }
        if self._robot_type:
            observation["robot_type"] = self._robot_type
        if self._history_frames:
            observation["history_images"] = self._history[-self._history_frames:]

        r = self._post(self._url, json={"observation": observation}, timeout=self._timeout)
        r.raise_for_status()
        payload = r.json()

        if self._history_frames:
            self._history.append(images["1"])
            del self._history[: max(0, len(self._history) - self._history_frames)]

        chunk = np.asarray(payload["actions"], dtype=np.float64)   # (horizon, 26)
        out: dict[str, np.ndarray] = {}
        off = 0
        for name, width in self._split:
            out[f"action.{name}"] = chunk[:, off: off + width]
            off += width
        if off != chunk.shape[1]:
            raise ValueError(f"action_split covers {off} dims but the service returned {chunk.shape[1]}")
        return out
```

- [ ] 4.4 Run the test to confirm it passes

```bash
cd /home/asus/Gits/IsaacLab-GR00T
/home/asus/miniforge3/envs/env_isaaclab/bin/python -m unittest discover -s agents/evalbot/tests -v
```
Expected: all six tests PASS.

- [ ] 4.5 Register the backend in the factory

In `agents/evalbot/harness/utils/policy_client_factory.py`, add `"dm05": SCRIPT_DIR / "configs" / "dm05_openarm_o6.json"` to `DEFAULT_POLICY_CONFIGS`, and add this branch immediately before the closing `raise ValueError`:

```python
    if policy == "dm05":
        # Dexmal DM0.5 (OpenDM). HTTP /v1/infer, not ZeroMQ — see the adapter's docstring.
        from utils.dm05_client_adapter import Dm05ClientAdapter

        host = _override(args_cli.host, config.get("host", "127.0.0.1"))
        port = int(_override(args_cli.port, config.get("port", 7891)))
        return Dm05ClientAdapter(
            host=host,
            port=port,
            image_prompts=config.get("image_prompts", ["Head", "Left wrist", "Right wrist"]),
            action_split=[tuple(x) for x in config.get(
                "action_split", [["left_arm", 7], ["right_arm", 7], ["left_hand", 6], ["right_hand", 6]])],
            robot_type=config.get("robot_type"),
            history_frames=int(config.get("history_frames", 5)),
            timeout_s=float(config.get("timeout_s", 60.0)),
        )
```

- [ ] 4.6 Add the server-side branches in `run_eval.py`

In `server_workdir_activate()`, before the GR00T fallthrough:

```python
    if policy == "dm05":
        return resolve_path(cfg["opendm_repo"]), f"source {shlex.quote(conda_sh)} && conda activate {cfg.get('server_conda_env', 'opendm')}"
```

In `server_cmd()`, before the GR00T fallthrough. `--data-config.is-history` is required for the service to accept `observation.history_images` at all:

```python
    if policy == "dm05":
        return ["script/dm05_launcher.sh",
                "--exp", cfg.get("exp", "opendm/exp/dm05_exp.py"),
                "--task", "inference",
                "--model-config.model-name-or-path", str(ckpt),
                "--model-config.chunk-size", str(cfg.get("chunk_size", 50)),
                "--inference-config.output-action-dim", str(cfg.get("output_action_dim", 26)),
                "--inference-config.image-prompts", *cfg.get("image_prompts", ["Head", "Left wrist", "Right wrist"]),
                "--inference-config.port", str(cfg.get("port", 7891)),
                "--data-config.is-history",
                "--inference-config.max-history-images", str(cfg.get("history_frames", 5))]
```

- [ ] 4.7 Write the local backend config

```json
{
  "host": "127.0.0.1",
  "port": 7891,
  "task": "Isaac-Pour-Water-OpenArm-DexHand-v0",
  "policy": "dm05",
  "opendm_repo": "engines/vla/opendm",
  "server_conda_env": "opendm",
  "exp": "opendm/exp/dm05_exp.py",
  "model_path": "artifacts/checkpoints/dm05/pourwater_lora_3cam/final",
  "chunk_size": 50,
  "output_action_dim": 26,
  "image_prompts": ["Head", "Left wrist", "Right wrist"],
  "history_frames": 5,
  "timeout_s": 60.0,
  "action_split": [["left_arm", 7], ["right_arm", 7], ["left_hand", 6], ["right_hand", 6]]
}
```

Write the same file to `configs/pegasus/dm05_openarm_o6.json` with `opendm_repo` and `model_path` rewritten to the flat Pegasus layout — see `agents/evalbot/harness/PEGASUS.md`, "Path layout: Pegasus is flat, this repo is not".

- [ ] 4.8 Record the resolved policy config in the run manifest

`build_initial_manifest` captures `args_full` — every CLI argument — but `history_frames`,
`image_prompts` and `chunk_size` live in the policy config JSON, not on the command line, so
they would not be recorded. Two runs whose history length differed would then look identical
in their manifests. Add the resolved dict.

In `agents/evalbot/harness/utils/run_manifest.py`, extend the signature and the returned dict:

```python
def build_initial_manifest(args_cli, robot_type, task_description, step_dt,
                           action_joint_names, policy_config=None):
    return {
        # ... existing fields unchanged ...
        "policy_config": _jsonable(policy_config or {}),
    }
```

In `agents/evalbot/harness/gr00t_infer_agent.py`, pass the config the factory already loaded
through to that call.

- [ ] 4.9 Verify the manifest carries the history setting

```bash
cd /home/asus/Gits/IsaacLab-GR00T
/home/asus/miniforge3/envs/env_isaaclab/bin/python - <<'PY'
from harness.utils.run_manifest import build_initial_manifest
class A:
    save_dir="x"; policy="dm05"; gr00t_ver="N1.7"; host="h"; port=7891
    task="t"; num_envs=1; pov_list=["head"]; filter=True; max_eps_num=200
m = build_initial_manifest(A(), "openarm_linkerhand_o6", ["pour"], 0.1, [],
                           policy_config={"history_frames": 5})
assert m["policy_config"]["history_frames"] == 5
print("manifest records history_frames ✓")
PY
```

- [ ] 4.10 Confirm the existing backends still dispatch

```bash
cd /home/asus/Gits/IsaacLab-GR00T
P=/home/asus/miniforge3/envs/env_isaaclab/bin/python
$P -m unittest discover -s agents/evalbot/tests -v
$P -c "
import sys; sys.path.insert(0, 'agents/evalbot/harness')
from utils.policy_client_factory import DEFAULT_POLICY_CONFIGS
assert set(DEFAULT_POLICY_CONFIGS) >= {'gr00t','starvla','rldx','dm05'}, DEFAULT_POLICY_CONFIGS
print('all four backends registered')"

- [ ] 4.11 Commit

```bash
git add agents/evalbot/harness/utils/dm05_client_adapter.py \
        agents/evalbot/harness/utils/run_manifest.py \
        agents/evalbot/harness/gr00t_infer_agent.py \
        agents/evalbot/harness/utils/policy_client_factory.py \
        agents/evalbot/harness/run_eval.py \
        agents/evalbot/harness/configs/dm05_openarm_o6.json \
        agents/evalbot/harness/configs/pegasus/dm05_openarm_o6.json \
        agents/evalbot/tests/test_dm05_client_adapter.py
git commit -m "feat: serve DM0.5 into IsaacLab through an HTTP policy adapter"
```

## 5. Pegasus access — VERIFIED 2026-09-02, two code gaps remain

**Files:**
- Modify: `agents/tools/common/pegasus.py` (proxy-aware WebSocket)
- Create: `agents/dm05-trainbot/harness/requirements-pegasus.txt`
- Modify: `agents/dm05-trainbot/README.md`

**Measured state of the box (2026-09-02):**

| | |
|---|---|
| Host | `pa-jp-v1`, 64 cores, RAM 94 / 1007 GB used |
| GPU 0 | H100 PCIe, **0% util, 6 MiB / 81559 MiB** — idle |
| GPU 1 | H100 PCIe, **0% util, 6 MiB / 81559 MiB** — idle |
| Disk | `/data` 2.0 T, 1.5 T used, **388 GB free** |
| Training processes | none |
| Python / tooling | 3.12.3, `uv` at `/home/gallop/.local/bin/uv`, git |
| Datasets present | `OpenArm_CanSorting_MultiTask_dataset_O6_0403` (1.7 G) only — **pour-water is not there** |
| Upload throughput | **6.64 MB/s** measured on a single 10 MB file |

- [x] 5.1 Tunnel verified. `~/bin/oa-proxy` opens `ssh -N -D 127.0.0.1:1080 gallop-lab-server`; SOCKS5 listener confirmed, GitLab returns HTTP 302 through it.

- [x] 5.2 Pegasus reachable through the proxy — but **TLS verification fails** and must be bypassed

The certificate is issued by `DC=asus; DC=corpnet; CN=ASUSTEK 2016 Service CA1`, which is absent from the Linux trust store, so curl reports `self-signed certificate in certificate chain (19)`. With verification skipped the endpoint answers **HTTP 200 in 0.024 s**.

```bash
curl -sSk --socks5-hostname 127.0.0.1:1080 -o /dev/null -w 'HTTP %{http_code}\n' \
     https://service-cpu-bdml.asus.com/pegasus/login      # expect HTTP 200
```

- [x] 5.3 ASUS CA captured in-repo; verified TLS now works **without root**

Importing into `/etc/ssl/certs` needs sudo. It is not necessary: `requests` and Python's
`ssl` both honour an explicit bundle. The three CA certificates were exported through
`gallop-lab-server` (which has corpnet access) and committed as
`agents/tools/common/asus-corpnet-ca.pem` — `ASUSTEK 2016 Root CA`, `ASUSTEK 2016 CHAIN CA`,
`ASUSTEK 2016 Service CA1`. A CA certificate is public material, not a secret.

Build the combined bundle once per machine:

```bash
cat /etc/ssl/certs/ca-certificates.crt \
    /home/asus/Gits/IsaacLab-GR00T/agents/tools/common/asus-corpnet-ca.pem \
    > ~/.config/oa-server-proxy/ca-bundle-with-asus.pem
export REQUESTS_CA_BUNDLE=~/.config/oa-server-proxy/ca-bundle-with-asus.pem
export SSL_CERT_FILE=$REQUESTS_CA_BUNDLE
```

Verified: `curl --socks5-hostname 127.0.0.1:1080 --cacert <bundle>` returns **HTTP 200 in
0.18 s with no `-k`**.

- [x] 5.4 `pegasus.py` fixed — two defects, both blocking on Linux

**(a) The WebSocket ignored the proxy.** `_open_ws()` passed no proxy arguments to
`websocket-client`, so every `run()` / `sh()` failed with `WebSocketAddressException:
[Errno -2] Name or service not known` behind the tunnel — nothing could be executed on
Pegasus from Linux. Added `_ws_proxy_kwargs()`, which reads `ALL_PROXY` and returns
`http_proxy_host` / `http_proxy_port` / `proxy_type`, and `{}` when no proxy is set so
direct connections are untouched.

**(b) `make_session()` silently disabled TLS verification.** When `truststore` was absent
it set `insecure = True` and carried on, overriding any configured CA bundle. On Linux
`truststore` would not have helped anyway — it reads the OS store, which lacks the ASUS CA.
Preference order is now: `truststore` -> `REQUESTS_CA_BUNDLE` / `SSL_CERT_FILE` -> warn and
downgrade. Turning verification off is no longer something that happens without the caller
asking.

Both verified against the live box:

| Configuration | Result |
|---|---|
| `ALL_PROXY` + CA bundle | `_insecure = False`, `verify` = the bundle, `run()` returns `pa-jp-v1` and both GPU rows |
| `ALL_PROXY`, no bundle | warns, degrades to unverified — original behaviour preserved |
| no `ALL_PROXY` | `_ws_proxy_kwargs()` returns `{}` — direct connections unchanged |

- [x] 5.5 Client dependency set recorded — no existing environment had it

Surveyed on `asus-4090`: `rl100` has PySocks but no websocket-client; `starVLA` has
websocket-client but no PySocks; every other conda env and the system Python have neither.
`websocket-client` additionally needs **`python-socks`**, a different package from `PySocks`
— without it the connection fails with `Python Socks is needed for SOCKS proxying but is
not available`.

Write `agents/dm05-trainbot/harness/requirements-pegasus.txt`:

```text
requests>=2.32
PySocks>=1.7          # SOCKS support for requests
websocket-client>=1.8 # Jupyter kernel channel transport
python-socks>=2.4     # SOCKS support for websocket-client (NOT the same as PySocks)
```

- [ ] 5.6 Verify the whole path end to end

```bash
python -m venv .venv-pegasus && .venv-pegasus/bin/pip install -r \
  agents/dm05-trainbot/harness/requirements-pegasus.txt
cd agents/tools/common
ALL_PROXY=socks5h://127.0.0.1:1080 \
REQUESTS_CA_BUNDLE=~/.config/oa-server-proxy/ca-bundle-with-asus.pem \
SSL_CERT_FILE=~/.config/oa-server-proxy/ca-bundle-with-asus.pem \
../../../.venv-pegasus/bin/python - <<'PY'
import sys, pathlib; sys.path.insert(0, str(pathlib.Path.cwd()))
import pegasus as pg
s = pg.connect()                      # verified TLS; no insecure=True needed
assert s._insecure is False, "TLS verification did not engage — check the CA bundle path"
pg.run(s, "hostname; nvidia-smi --query-gpu=index,utilization.gpu,memory.used --format=csv,noheader")
PY
```
Expected: `pa-jp-v1` and two H100 rows. This is the gate for sections 7–9.

- [ ] 5.7 Write the transport section of `agents/dm05-trainbot/README.md`

It must state: the tunnel is `~/bin/oa-proxy`, which SSHes to `gallop-lab-server` and opens SOCKS5 on `127.0.0.1:1080`; the PAC file under `~/.config/oa-server-proxy/` is a routing rule served by `oa-pac.service` for Chrome, **not** the tunnel; `ALL_PROXY=socks5h://127.0.0.1:1080` must be set for `pegasus.py`; TLS needs either the imported CA or `insecure=True`; and `wifi_switch.py` is Windows-only — on Linux use `nmcli con up <SSID>`.

It must also carry the reliability warning from 5.8.

- [ ] 5.8 Record the jump host's failure mode, because it will happen again

`gallop-lab-server` (`gallop-lab-dt-01`) was unreachable from 2026-08-31 15:13 to 2026-09-02 09:52 — about 43 hours. The journal boot list shows no boot in that window, and the tail of the previous boot gives the cause:

```
Aug 31 15:12:58..15:13:21  mt7925e 0000:07:00.0: driver own failed   (~20x over 23 s)
Aug 31 15:13:21           mt7925e 0000:07:00.0: chip reset failed
Aug 31 15:13:21           wlp7s0: Driver requested disconnection from AP
Aug 31 15:13:21           BUG: unable to handle page fault for address: ffffd047807acff0
Aug 31 15:13:21           #PF: supervisor write access in kernel mode
```

The MediaTek MT7925 driver hung, failed to reset the chip, and took the kernel down with a page fault. The host is dual-homed — `eno1` 172.21.18.66/23 (wired, the corpnet path to Pegasus) and `wlp7s0` 192.168.32.165/24 (Wi-Fi, `OMAP-Motion-5G`, the side we tunnel through) — so a Wi-Fi driver crash removes the only route we have. `172.21.18.66` is not reachable from `asus-4090`, so there is no wired bypass today.

Consequences for this change, which the README must state:

- **Every long transfer must be resumable.** The pour-water upload is ~6.7 GB over this link; `pegasus.py` already has `download_resumable` and a size-comparison-resumable `put`, and section 7.1 must use them rather than a plain copy.
- **Training must not be babysat over an interactive session.** Launch detached on Pegasus and poll, so a tunnel death does not kill the run.
- Link quality is marginal even when healthy: RTT to the gateway measured min 0.996 / avg 38.6 / max 122.5 ms with 37.4 ms jitter, against 0.27 / 0.41 / 0.58 ms for a wired host on the same segment.

- [ ] 5.9 Optional mitigation worth doing once: disable Wi-Fi power save on the gateway

`802-11-wireless.powersave` is `0 (default)`, which lets NetworkManager enable power saving. Disabling it is a known workaround for `mt7925e` stability.

```bash
ssh gallop-lab-server 'sudo nmcli con mod OMAP-Motion-5G 802-11-wireless.powersave 2 && sudo nmcli con up OMAP-Motion-5G'
```

A wired connection from `gallop-lab-server` to the 192.168.32.0/24 segment would remove the failure mode entirely and is the real fix if this recurs.

- [ ] 5.10 Commit

```bash
git add agents/tools/common/pegasus.py agents/dm05-trainbot/harness/requirements-pegasus.txt \
        agents/dm05-trainbot/README.md
git commit -m "fix: make the Pegasus WebSocket transport work through a SOCKS proxy"
```

## 6. Phase 0 — build a randomized pour-water tier, then baseline it

**Files:**
- Create: `engines/sim/IsaacLab/source/isaaclab_tasks/isaaclab_tasks/manager_based/manipulation/playground_openarm/dexhand_bimanual/task_scenes/pour_water/pour_water_rand_env_cfg.py`
- Modify: `.../task_scenes/__init__.py` (register `Isaac-Pour-Water-Rand-OpenArm-DexHand-v0`)
- Create: `agents/evalbot/harness/configs/gr00t_n17_openarm_o6_pourwater_3cam.json`
- Modify: `agents/evalbot/harness/configs/eval_config.yaml`

**Interfaces:**
- Consumes: Pegasus access from section 5.
- Produces: the `Isaac-Pour-Water-Rand-OpenArm-DexHand-v0` task and the three-camera N1.7 interim baseline (default tune, not LoRA — see §11) that sections 8 and 9 compare against.

Pour-water is expected to be saturated as shipped, so randomization is built up front rather than kept as a fallback. The base task already randomizes: bottle pose x [-0.04, 0.06] / y [-0.05, 0.05], mug pose x/y [-0.05, 0.05] with yaw [0, 1.57], mug-mat pose, and bottle colour over r/g with b pinned to 0. That is evidently not enough. The randomized tier widens it and adds the lighting term the task does not currently use.

- [ ] 6.1 Create the randomized task variant

`randomize_lights` already exists in `dexhand_bimanual/mdp/events.py` but pour-water does not use it. Subclass the existing config rather than editing it, so the clean tier stays available as a reference arm:

```python
# .../task_scenes/pour_water/pour_water_rand_env_cfg.py
"""Randomized pour-water: the same task with wider scene variation.

Mirrors RoboTwin 2.0's clean/randomized split. The clean tier is retained as a
reference arm; this tier exists because the clean one saturates, and a saturated
task cannot show that one policy is better than another.
"""
from isaaclab.managers import EventTermCfg as EventTerm
from isaaclab.managers import SceneEntityCfg
from isaaclab.utils import configclass

from . import mdp
from .pour_water_env_cfg import EventCfg, PourWaterOpenArmEnvCfg


@configclass
class RandEventCfg(EventCfg):
    """Wider object placement, full mug yaw, unrestricted bottle colour, and lighting."""

    reset_bottle = EventTerm(
        func=mdp.reset_root_state_uniform,
        mode="reset",
        params={
            "pose_range": {"x": [-0.10, 0.12], "y": [-0.10, 0.10], "z": [0.0, 0.0],
                           "yaw": [-0.52, 0.52]},
            "velocity_range": {},
            "asset_cfg": SceneEntityCfg("bottle"),
        },
    )

    reset_mug = EventTerm(
        func=mdp.reset_root_state_uniform,
        mode="reset",
        params={
            "pose_range": {"x": [-0.10, 0.10], "y": [-0.10, 0.10], "z": [0.0, 0.0],
                           "yaw": [-3.14, 3.14]},
            "velocity_range": {},
            "asset_cfg": SceneEntityCfg("mug"),
        },
    )

    reset_mug_mat = EventTerm(
        func=mdp.reset_root_state_uniform,
        mode="reset",
        params={
            "pose_range": {"x": [-0.10, 0.10], "y": [-0.09, 0.11], "z": [0.0, 0.0]},
            "velocity_range": {},
            "asset_cfg": SceneEntityCfg("mug_mat"),
        },
    )

    bottle_color_randomizer = EventTerm(
        func=mdp.randomize_visual_color,
        mode="reset",
        params={
            "asset_cfg": SceneEntityCfg("bottle"),
            "colors": {"r": (0.0, 1.0), "g": (0.0, 1.0), "b": (0.0, 1.0)},
            "event_name": "bottle_color_randomizer",
        },
    )

    randomize_lights = EventTerm(
        func=mdp.randomize_lights,
        mode="reset",
        params={
            # Signature: randomize_lights(env, env_ids, intensity_range, color_range).
            # The function's own default color_range has min == max ((0.75,)*3 both ends),
            # so it varies nothing; a real range has to be given or this term is a no-op.
            "intensity_range": (700.0, 4000.0),
            "color_range": ((0.80, 0.80, 0.80), (1.00, 1.00, 1.00)),
        },
    )


@configclass
class PourWaterRandOpenArmEnvCfg(PourWaterOpenArmEnvCfg):
    events: RandEventCfg = RandEventCfg()
```

The signature was read from `mdp/events.py:37` and the parameters above match it. Widen `intensity_range` further if 6.3 shows the lighting change is too subtle to matter.

- [ ] 6.2 Register the task next to the clean one

In `.../task_scenes/__init__.py`, beside the existing `Isaac-Pour-Water-OpenArm-DexHand-v0` registration at line 73:

```python
gym.register(
    id="Isaac-Pour-Water-Rand-OpenArm-DexHand-v0",
    entry_point="isaaclab.envs:ManagerBasedRLEnv",
    kwargs={"env_cfg_entry_point": f"{__name__}.pour_water.pour_water_rand_env_cfg:PourWaterRandOpenArmEnvCfg"},
    disable_env_checker=True,
)
```

- [ ] 6.3 Verify the variant loads and actually varies

```bash
cd /home/asus/Gits/IsaacLab-GR00T
python engines/sim/IsaacLab/scripts/environments/random_agent.py   --task Isaac-Pour-Water-Rand-OpenArm-DexHand-v0 --num_envs 1 --headless
```
Then confirm across 5 resets that bottle and mug positions differ by more than the clean tier's ranges, and that the rendered frames show different lighting. A variant that registers but does not vary is worse than none — it would look like a fair harder task while being the same one.

- [ ] 6.4 Train the GR00T N1.7 three-camera interim baseline (default tune — N1.7 has no LoRA today, see §11)

Use `agents/vla-trainbot/`, which already drives N1.7 fine-tuning on Pegasus. Departures from the existing can-sorting runs: the pour-water dataset and all three cameras. **Not LoRA** — investigated mid-execution (design.md decision 3): N1.7's current pipeline (`launch_finetune.py`/`FinetuneConfig`) has no LoRA wiring, and the repo's one working LoRA implementation is hard-bound to the N1.5 model class. Use N1.7's default tune (`tune_llm=False`, `tune_visual=False`, `tune_projector=True`, `tune_diffusion_model=True` — the `n1d7` profile's own defaults, matching every prior can-sorting baseline). Record the step budget — section 8 must match it exactly. Section 11 ports N1.7 LoRA in parallel; once verified, it is trained and reported *alongside* this run, not instead of it.

The training data comes from the existing `OpenArm_O6_PourWater_Sim_Dataset_0519` demonstrations; randomization applies at evaluation time. If the baseline turns out to generalize poorly to the randomized tier, that is a finding to record, not a defect to patch — both arms face the same tier.

- [ ] 6.5 Give each tier its own backend config, then add both runs

**A per-run `task:` key is silently discarded.** `load_run()` (`run_eval.py`) builds its
result from only `tag`, `policy`, `config`, `checkpoint` and `save_id`; it never reads
`run["task"]`. The task actually reaches the client through `client_cmd()`, which does
`cfg.get("task", d["task"])` — that is the **backend JSON config**, falling back to the global
`defaults:` block. An earlier draft of this task put a distinct `task:` on each run entry while
both shared one config, which would have run **the same task twice** with no error: the clean
and randomized numbers would have come out nearly identical, and Phase 0's gate would have read
that as "randomization did not make the task harder". Same failure shape as `target`/`pov_list`
in 9.1.

So the two tiers need two configs. Copy the three-camera config once per tier and set `task`
in each:

```bash
cd /home/asus/Gits/IsaacLab-GR00T/agents/evalbot/harness/configs
python3 - <<'PY'
import json, pathlib
base = json.loads(pathlib.Path("gr00t_n17_openarm_o6_pourwater_3cam.json").read_text())
for suffix, task in (("clean", "Isaac-Pour-Water-OpenArm-DexHand-v0"),
                     ("rand",  "Isaac-Pour-Water-Rand-OpenArm-DexHand-v0")):
    cfg = dict(base, task=task)
    pathlib.Path(f"gr00t_n17_openarm_o6_pourwater_3cam_{suffix}.json").write_text(
        json.dumps(cfg, indent=2) + "\n")
    print(f"wrote gr00t_n17_openarm_o6_pourwater_3cam_{suffix}.json  task={task}")
PY
```

Then the run entries, carrying no `task`, `target` or `pov_list` — all three are ignored there:

```yaml
  - tag: n17_pourwater_lora_3cam_clean
    config: gr00t_n17_openarm_o6_pourwater_3cam_clean.json
    checkpoint: artifacts/checkpoints/gr00t/n17_pourwater_lora_3cam
    save_id: n17_pourwater_lora_3cam_clean

  - tag: n17_pourwater_lora_3cam_rand
    config: gr00t_n17_openarm_o6_pourwater_3cam_rand.json
    checkpoint: artifacts/checkpoints/gr00t/n17_pourwater_lora_3cam
    save_id: n17_pourwater_lora_3cam_rand
```

`pov_list` is global, so set `defaults.pov_list` to `[head, wrist_L, wrist_R]` in
`eval_config.yaml` for this comparison — every run in this change uses three cameras, including
the DM0.5 arm in 9.1. `target` comes from `--target 200` on the command line (6.6).

**Before running, verify the two tiers really differ**, since the whole point of this step is
that a silently-shared task would be invisible:

```bash
cd /home/asus/Gits/IsaacLab-GR00T
python3 - <<'PY'
import json, pathlib
d = pathlib.Path("agents/evalbot/harness/configs")
for f in sorted(d.glob("gr00t_n17_openarm_o6_pourwater_3cam_*.json")):
    print(f"{f.name}: task={json.loads(f.read_text())['task']}")
PY
```
The two lines must name different tasks. If they match, the gate that follows measures nothing.

- [ ] 6.6 Run both tiers on the 4090

```bash
python agents/evalbot/harness/run_eval.py --target 200
```
Budget ~2 hours per tier: 10 existing runs at n=100 averaged 60.1 min (43-74), i.e. ~36 s/episode.

- [ ] 6.7 Compute both success rates with 95% Wilson intervals

```bash
python - <<'PY'
import math, pathlib
base = pathlib.Path("agents/evalbot/var/eval/logs")
for tag in ("n17_pourwater_lora_3cam_clean", "n17_pourwater_lora_3cam_rand"):
    lines = [l for l in (base / f"{tag}_combined_episodes.log").read_text().splitlines() if l.strip()]
    k, n = sum("Success: True" in l for l in lines), len(lines)
    p, z = k / n, 1.96
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    print(f"{tag:38s} {k:3d}/{n}  {p:6.1%}   95% CI [{c-h:.1%}, {c+h:.1%}]")
PY
```

- [ ] 6.8 **Gate.** The randomized tier must land in a band that can resolve a difference

Target roughly **60-85%** for the N1.7 baseline on the randomized tier. Above 95% the tier is still saturated — widen the ranges further (larger pose deltas, distractor objects, table texture) and repeat. Below about 40% the task is too hard to attribute a difference to the model rather than to noise, so pull the ranges back.

Record both tiers' measured rates here, and state which tier sections 8 and 9 will use as the comparison arena. The clean tier stays as a reported reference either way, exactly as RoboTwin 2.0 reports clean and randomized side by side.

## 7. Smoke-test the OpenDM pipeline on our data — GATE

**Files:**
- Create: `agents/dm05-trainbot/harness/launch_lora.sh`

**Interfaces:**
- Consumes: the converted dataset (section 3), the registered `openarm_o6_pourwater` entry, Pegasus access (section 5).
- Produces: proof that OpenDM trains, computes norm stats and checkpoints on a 26-dim three-camera dataset it has never seen.

### What crosses the tunnel, and what does not

Pegasus has unrestricted outbound internet — measured 2026-09-02 from the box itself:

| Target | Response |
|---|---|
| `huggingface.co` | HTTP 200 in **0.28 s** |
| `asus-my.sharepoint.com` | HTTP 302 |
| `downloads.rclone.org` | HTTP 200 |

So anything that exists on a public host should be fetched **by Pegasus directly**, never relayed through the `oa-proxy` tunnel. The tunnel is a single SSH hop over the gateway's Wi-Fi, measured at 6.64 MB/s for one large file and rather less for many small ones; it is also the link whose driver took the gateway down for 43 hours. Only data that exists nowhere but `asus-4090` has any reason to travel over it.

`rclone` v1.74.3 is already installed and configured on Pegasus at `~/bin/rclone`, with two business OneDrive remotes (`onedrive:`, `onedrive_weber:`), so OneDrive-hosted datasets can be pulled the same way.

- [ ] 7.1 Get the DM0.5 base checkpoint — **on Pegasus, not through the tunnel**

The checkpoint is roughly 12 GB at 6B parameters in bf16. Pulling it to `asus-4090` and pushing it on would cost about an hour over the tunnel and gains nothing; Pegasus reaches Hugging Face in 0.28 s.

```bash
export ALL_PROXY=socks5h://127.0.0.1:1080
export REQUESTS_CA_BUNDLE=~/.config/oa-server-proxy/ca-bundle-with-asus.pem
export SSL_CERT_FILE=$REQUESTS_CA_BUNDLE
cd /home/asus/Gits/IsaacLab-GR00T/agents/tools/common
../../../.venv-pegasus/bin/python pegasus.py run \
  "cd /data/VLA/tingying/opendm && \
   uv run --with 'huggingface_hub[cli]' hf download Dexmal/DM05 --local-dir ./checkpoints/DM05"
```

`uv` is at `/home/gallop/.local/bin/uv` on the box. Verify afterwards that the download is whole rather than assuming the command's exit status — an interrupted transfer and a complete one can both exit 0:

```bash
../../../.venv-pegasus/bin/python pegasus.py run \
  "du -sh /data/VLA/tingying/opendm/checkpoints/DM05; \
   ls /data/VLA/tingying/opendm/checkpoints/DM05 | head"
```

- [ ] 7.2 Get the pour-water dataset onto Pegasus

Pegasus holds only `OpenArm_CanSorting_MultiTask_dataset_O6_0403` (1.7 G); pour-water is not there. Two routes, in order of preference.

**Route A — rclone. Verified working 2026-09-02; use this.** The transfer happens entirely
between Microsoft and Pegasus; the tunnel carries only the command.

A third remote, `onedrive_tingying:`, was added to Pegasus's `~/.config/rclone/rclone.conf`
(appended, with `rclone.conf.bak-before-tingying` kept beside it; the pre-existing `onedrive:`
and `onedrive_weber:` are untouched). It points at `tingying_wu_asus_com`'s Documents drive,
which is where the dataset actually lives — the two older remotes are other accounts, which is
why earlier attempts found nothing.

Confirmed from the box: `onedrive_tingying:[Humanoid Robot] Artifacts and Datasets/Datasets/OpenArm_O6_PourWater_Sim_Dataset_0519`
holds **4004 objects / 6.643 GiB** with `data/`, `meta/` and `videos/` intact.

```bash
export ALL_PROXY=socks5h://127.0.0.1:1080
export REQUESTS_CA_BUNDLE=~/.config/oa-server-proxy/ca-bundle-with-asus.pem
export SSL_CERT_FILE=$REQUESTS_CA_BUNDLE
cd /home/asus/Gits/IsaacLab-GR00T/agents/tools/common
../../../.venv-pegasus/bin/python pegasus.py run \
  "\$HOME/bin/rclone copy \
     'onedrive_tingying:[Humanoid Robot] Artifacts and Datasets/Datasets/OpenArm_O6_PourWater_Sim_Dataset_0519' \
     /data/VLA/tingying/datasets/pourwater --progress --transfers 8"
```

Verify the copy is whole rather than trusting the exit status:

```bash
../../../.venv-pegasus/bin/python pegasus.py run \
  "find /data/VLA/tingying/datasets/pourwater/data -name '*.parquet' | wc -l; \
   find /data/VLA/tingying/datasets/pourwater/videos -name '*.mp4' | wc -l; \
   du -sh /data/VLA/tingying/datasets/pourwater"
```
Expected: 1000, 3000, ~6.7G.

The converted JSONL is small (well under 1 GB) and exists only on `asus-4090`, so that one
tree still goes up through the tunnel with `pegasus.py put`, which skips files already present
and so resumes after a tunnel drop.

**Route B — direct upload of the whole dataset. No longer needed**, kept only as the fallback
if the OneDrive token expires. `pegasus.py put` compares sizes and resumes; do not substitute a
plain copy, since the RLDX-1 transfer measured 4005 files / 1.7 GB at an effective 2.8 MB/s
because per-file overhead dominates.

The JSONL references the MP4s by relative path, so whichever route is used, both trees must keep the relative arrangement they had locally.

- [ ] 7.3 Run OpenDM's own smoke configuration — 10 steps, one GPU

```bash
ALL_PROXY=socks5h://127.0.0.1:1080 ../../../.venv-pegasus/bin/python pegasus.py run \
  "cd /data/VLA/tingying/opendm && script/dm05_launcher.sh \
     --exp playground/dm05_sft_demo.py \
     --nproc_per_node 1 \
     --task train \
     --data-config.dataset-name openarm_o6_pourwater \
     --model-config.model-name-or-path ./checkpoints/DM05 \
     --data-config.compute-norm-stats-max-batches 1 \
     --trainer-config.num-train-steps 10 \
     --trainer-config.save-steps 10 \
     --trainer-config.output-dir ./user_checkpoints/pourwater_smoke"
```

- [ ] 7.4 **Gate.** Verify three things, all of which must hold before section 8 spends real H100 time

```bash
ALL_PROXY=socks5h://127.0.0.1:1080 ../../../.venv-pegasus/bin/python pegasus.py run \
  "ls -la /data/VLA/tingying/opendm/user_checkpoints/pourwater_smoke && \
   python -c \"import json;d=json.load(open('/data/VLA/tingying/opendm/user_checkpoints/pourwater_smoke/norm_stats.json'));\
k=list(d.get('norm_stats_by_robot',d));print('profiles:',k);print('action dim:',len(list(d['norm_stats_by_robot'].values())[0]['action']['mean']) if 'norm_stats_by_robot' in d else 'n/a')\""
```
Expected: a checkpoint directory exists; `norm_stats.json` is present and its action dimension is **26**; the training log shows a decreasing loss. An absent process is not success — OOM and completion look identical to a process scan, which is why the artefact itself is checked.

- [ ] 7.5 Measure peak VRAM for the policy server, then for IsaacSim, separately

Serve the smoke checkpoint and run a handful of rollout steps against it, sampling `nvidia-smi` on each side. The RLDX-1 spike measured IsaacSim alone at 8205 MiB with three cameras at 480×640, leaving ~15.8 GB on the 4090. Record both figures and the total, and state whether it fits 24 GB.

- [ ] 7.6 Write `agents/dm05-trainbot/harness/launch_lora.sh` wrapping the verified command shape, with the dataset name, output dir and step count as parameters

- [ ] 7.7 Commit

```bash
git add agents/dm05-trainbot/harness/launch_lora.sh
git commit -m "feat: add the verified DM0.5 LoRA launch wrapper"
```

## 8. Phase 2 — DM0.5 LoRA vs the N1.7 interim baseline — GATE

**Files:**
- Modify: `agents/dm05-trainbot/README.md` (record both runs' hyper-parameters)

**Interfaces:**
- Consumes: the N1.7 step budget recorded in 6.1; the launch wrapper from 7.6.
- Produces: two checkpoints trained under matched conditions, and the loss curves the gate is judged on.

- [x] 8.1 Train the DM0.5 LoRA, matching section 6's data, cameras and step budget

Done 2026-09-05 23:16 UTC on Pegasus: 30,000/30,000 steps, `train_runtime=59417.58s` (~16.5h),
final `train_loss=0.0169` (HF running avg), `fm_loss=0.006085` at step 30000. Checkpoint pulled
locally to `artifacts/checkpoints/dm05/pourwater_lora_3cam/` (top-level adapter files only, not
the `checkpoint-*/` resumable-training subdirs) via `pegasus.py`.

Start from OpenDM's SO101 LoRA recipe — `per_device_train_batch_size 8`, `base_lr 1e-4`, `warmup_steps 1000` — and set `--trainer-config.num-train-steps` to the value recorded in 6.1. Do **not** change `chunk_size` from the DM0.5 default of 50 unless the controller needs it; whatever is used must match at inference.

```bash
bash agents/dm05-trainbot/harness/launch_lora.sh \
  --dataset openarm_o6_pourwater \
  --steps <the value from 6.1> \
  --out artifacts/checkpoints/dm05/pourwater_lora_3cam
```

- [x] 8.2 Confirm the GR00T N1.7 arm from section 6.4 used the same step budget and camera set as DM0.5's LoRA

Confirmed: both used 30,000 steps and 3 cameras (`head`, `wrist_L`, `wrist_R`). Not a
LoRA-vs-LoRA pair — see design.md decision 3 for why (N1.7's interim arm is its default
partial-tune, not a from-scratch full fine-tune). Section 11 supplies the true LoRA-vs-LoRA pair
(GR00T N1.7 LoRA r32, already evaluated, 0% both tiers) — reported alongside this arm in the
final table, never silently dropped.

- [x] 8.3 Record both runs' hyper-parameters side by side in `agents/dm05-trainbot/README.md`

Done — see `agents/dm05-trainbot/README.md`'s "8.3 — hyper-parameters, both arms side by side"
section. Key finding, verified by reading `opendm/exp/dm05_exp.py` source directly rather than
guessing: `DM05DataConfig.action_mode` defaults to `ActionMode.RELATIVE` and was **not**
overridden by the executed training command, and `BuildAction`'s default `non_delta_ids` only
exempts `RobotStateDesc.GRIPPER`-tagged dims — our dataset's `state_desc` is all-JOINT (26
dims), so DM0.5 trained with **all 26 dims relative** (arms AND hands), vs GR00T's mixed
arms-RELATIVE/hands-ABSOLUTE (`openarm_o6_modalities.py`). A real, disclosed asymmetry on the
hands dimension. `is_history`: confirmed off during training regardless of the flag (design.md
decision 7). Open-loop chunk length: GR00T steps 16 actions (~0.5s @ 30Hz) vs DM0.5's
`chunk_size: 50` (~1.7s @ 30Hz) — recorded, not normalized away.

- [x] 8.4 **Gate.** Compare the two loss curves and run 10 rollouts per arm

**Loss-curve half: passed.** DM0.5's fm_loss (windowed ±100-step avg, from the locally-pulled
`trainer_state.json`) descends monotonically from 0.637 (step 1) to 0.0067 (step 30000) with no
plateau (see `agents/dm05-trainbot/README.md`'s table).

**Rollout half: FAILED — a real, specific, well-evidenced degeneracy, not a formality.** Ran 10
real closed-loop rollouts of the DM0.5 LoRA checkpoint on the clean tier (0/10 success, 10/10
timeout — not itself diagnostic at n=10, since even GR00T's real 13% baseline would show 0/10
~26% of the time by chance). Checked the gate's actual criterion instead: analyzed saved
per-episode `observation.state`/`action` data from 5 of the 10 rollouts. Left arm + left hand
show substantial, varying, non-degenerate motion (0.4-2.1 rad joint ranges) — ruling out a fully
frozen or observation-invariant policy. **Right hand is essentially inert** (0.02-0.12 rad range
over the full 1495-step episode, one joint literally ~0.0003-0.0005) and **right arm is
substantially suppressed** (0.15-0.5 rad vs. the left arm's 0.5-2.1 rad), consistently across
every episode checked. Triangulated against two independent ground truths — the raw training
demonstrations (`OpenArm_O6_PourWater_Sim_Dataset_0519`) and real GR00T N1.7 interim
*successes* (`n17_pourwater_interim_30k_clean`, saved locally from section 11) — both of which
show **symmetric, full-magnitude bimanual engagement is normal and required** for this task
(right_hand range 0.85-0.95 in both references, matching the left hand). DM0.5's LoRA produces
right-hand motion 7-40x smaller than what its own training data demonstrates in abundance
(989,990 frames). This is the dexterous-hand-transfer gap this gate exists to catch, not an
artifact of a hard task or small n. Full quantitative evidence in task-8-9-report.md.

Per the plan's own instruction: the next move is a **grouped MLP action projector** factorised
by `left_arm` / `right_arm` / `left_hand` / `right_hand`, learning the expansion from low-DoF
end-effector output to the 6-DoF hands explicitly. **Adding more demonstrations is not indicated
as a remedy** — the data already contains full right-hand motion in effectively unlimited
supply; the gap is architectural/transfer, not data volume.

- [x] 8.5 Record the gate outcome in this file with the loss curves attached

**GATE FAILED (rollout half).** See 8.4 above for the full finding and evidence. Per the task
brief's explicit instruction, section 9's 200-episode measured comparison for DM0.5 is **not
run** — the gate is a real precondition, and running it against a checkpoint with an
already-diagnosed, specific behavioral deficiency would not change this finding while costing
~2 more hours of GPU/eval time. This is a valid, useful, negative result: DM0.5's LoRA transfer
to this OpenArm-O6 dexterous-hand embodiment did not succeed within the tested configuration
(r=32 LoRA, 30k steps, fully-relative action mode), independently corroborating the same
dexterous-hand-transfer concern GR00T's own LoRA arm's 0%/0% result (section 11) already raised
from a different angle (pure success-rate absence vs. this task's direct behavioral diagnosis).
Section 9's comparison table is completed using the already-available GR00T N1.7 rows (LoRA and
interim full-tune, both from section 11) plus this gate's finding recorded in DM0.5's row as
"gate failed, not evaluated at n=200" rather than a fabricated or omitted number.

## 9. Phase 3 — the measured comparison

**Files:**
- Modify: `agents/evalbot/harness/configs/eval_config.yaml` (add the DM0.5 run)

**Interfaces:**
- Consumes: both checkpoints from section 8; the adapter and configs from section 4.
- Produces: the success-rate table and the steps-to-90% table that answer the change's question.

- [x] 9.1 Add the DM0.5 run to the eval plan at 200 episodes and three cameras

Done ahead of the 8.4 gate resolving (prep work, so section 9 could start immediately if the
gate passed): `agents/evalbot/harness/configs/pourwater_eval_config.yaml` already carries
`dm05_pourwater_lora_3cam_clean`/`_rand` run entries (added this task), and its own
`defaults.target: 200`/`defaults.pov_list: [head, wrist_L, wrist_R]` already apply file-wide,
matching this section's requirement exactly (isolated from the shared `eval_config.yaml`, same
principle as `configs/pegasus/eval_config_phase1_comparison.yaml`, so can-sorting's `pov_list:
[head]` elsewhere is unaffected). Not actually run at n=200, per 8.5's gate-failure record
below — the config is ready and correct, but 9.2 is skipped for DM0.5.

`target` and `pov_list` are read only from the config's top-level `defaults:` block
(`run_eval.py`'s `main()`/`client_cmd()`) — `load_run()` never reads them off a run
entry, so putting them there (as an earlier draft of this task did) is silently
ignored: the run would execute at whatever `defaults.target` and `defaults.pov_list`
already are (100 episodes, `[head]` in the shared `eval_config.yaml`), not the 200
episodes / three cameras this section's whole comparison depends on. The run entry
itself carries none of these two keys:

```yaml
  - tag: dm05_pourwater_lora_3cam
    config: dm05_openarm_o6.json
    policy: dm05
    checkpoint: artifacts/checkpoints/dm05/pourwater_lora_3cam
    save_id: dm05_pourwater_lora_3cam
```

`target: 200` can be supplied on the CLI instead (`--target 200`, as 9.2 already
does), but `pov_list` has no CLI override, so it must be set at `defaults:` level in
whichever eval config file this run is added to:

```yaml
defaults:
  target: 200
  pov_list: [head, wrist_L, wrist_R]
```

Setting `defaults.pov_list` in the shared `eval_config.yaml` changes every run
evaluated in the same invocation, not just this one — if `eval_config.yaml`'s
existing can-sorting runs need to stay at `pov_list: [head]`, run this comparison
from its own eval config instead (mirroring the pattern
`configs/pegasus/eval_config_phase1_comparison.yaml` already uses for exactly this
reason).

- [x] 9.2 Run both arms on the 4090

**GR00T N1.7** (both LoRA and interim full-tune arms): already run and complete, section 11 —
200 episodes x 2 tiers each, 800 episodes total, zero crashes. **DM0.5**: not run at n=200 — the
8.4 gate failed on the rollout-quality criterion (right-hand control essentially absent, see
8.4/8.5 above), and the task brief's own instruction is to stop and report plainly rather than
spend ~2 more hours confirming a checkpoint with an already-diagnosed, specific behavioral
deficiency. Evaluation stayed on the 4090 throughout, per design.md's DLSS-RR rationale.

- [x] 9.3 Compute success rates with Wilson intervals for both arms, using the script from 6.4 against each arm's episode log

GR00T N1.7's four Wilson intervals were already computed in section 11.9 (see the table in 9.5
below). DM0.5 has no n=200 log to compute a Wilson interval from (gate failed before this step).

- [x] 9.4 Compute steps-to-90% for both arms from their training logs

Neither arm reaches 90% at its final checkpoint. GR00T N1.7 LoRA: 0% at 30k steps (both tiers) —
never reaches 90%, recorded plainly per this task's own instruction rather than omitted. GR00T
N1.7 interim full-tune: 13.0%/2.0% at 30k steps — also never reaches 90%. DM0.5 LoRA: gate
failed before an n=200 (or reduced-count intermediate-checkpoint) evaluation was warranted; no
steps-to-90% is computable or meaningful for a checkpoint whose rollout behavior is
diagnosed as degenerate on one whole limb.

- [x] 9.5 Assemble the results table

| Arm | Tuning | Cameras | Tier | Final SR (n=200) | 95% CI | Steps to 90% |
|---|---|---|---|---|---|---|
| GR00T N1.7 | LoRA r32 | 3 | clean | 0.0% (0/200) | [0.0%, 1.9%] | never reaches 90% |
| GR00T N1.7 | LoRA r32 | 3 | randomized | 0.0% (0/200) | [0.0%, 1.9%] | never reaches 90% |
| DM0.5 | LoRA r32 | 3 | clean | **not evaluated at n=200 — 8.4 gate failed** (0/10 gate-check, right-hand control diagnosed absent) | n/a | n/a |
| DM0.5 | LoRA r32 | 3 | randomized | **not evaluated — gate failed before this tier was reached** | n/a | n/a |
| GR00T N1.7 interim (reference, full FT) | full FT | 3 | clean | 13.0% (26/200) | [9.0%, 18.4%] | never reaches 90% |
| GR00T N1.7 interim (reference, full FT) | full FT | 3 | randomized | 2.0% (4/200) | [0.8%, 5.0%] | never reaches 90% |

*At 200 episodes per arm (α=.05, power=.80), differences below approximately 10 percentage
points are not resolvable by this measurement.* (This caveat does not apply to DM0.5's rows,
which carry no n=200 measurement to caveat — the gate's finding there is a qualitative behavioral
diagnosis from n=10, not a success-rate estimate.)

**What this table says, plainly:** GR00T N1.7's LoRA arm (the true LoRA-vs-LoRA comparison
point) scored 0% on both tiers — statistically indistinguishable from DM0.5's own gate-check
result, but for a directly diagnosed reason in DM0.5's case (right-hand control absent) versus
an undiagnosed one in GR00T LoRA's case (section 11.9 ruled out a success-mislabeling bug but did
not diagnose *why* GR00T's LoRA scores 0%). Neither LoRA arm cleared the bar; the only
non-trivial success rate in this entire comparison belongs to GR00T's full fine-tune, itself
capped at 13%/2%. This project's overall finding: **neither tested parameter-efficient
fine-tuning approach transfers dexterous bimanual manipulation to this embodiment within the
tested budget (30k steps, r=32 LoRA)** — a real, negative, useful result for the question this
change was designed to answer.

- [x] 9.6 Commit the configs and the results

Actual changed files (not `eval_config.yaml` — this comparison used its own isolated
`pourwater_eval_config.yaml`, per 9.1's own reasoning about `defaults.pov_list` not being safe
to change file-wide):

```bash
git add \
  agents/dm05-trainbot/README.md \
  agents/evalbot/harness/run_eval.py \
  agents/evalbot/harness/utils/dm05_client_adapter.py \
  agents/evalbot/harness/utils/joint_mapper.py \
  agents/evalbot/harness/configs/dm05_openarm_o6.json \
  agents/evalbot/harness/configs/dm05_openarm_o6_rand.json \
  agents/evalbot/harness/configs/pourwater_eval_config.yaml \
  openspec/changes/add-dm05-pourwater-eval/tasks.md
git commit -m "feat: DM0.5 vs GR00T N1.7 pour-water gate + comparison (8.2-8.5, 9) -- gate fails on right-hand transfer"
```

`artifacts/checkpoints/dm05/pourwater_lora_3cam/` (the pulled LoRA checkpoint) is not committed
— `.gitignore` already excludes `artifacts/checkpoints/dm05/*`, matching every other checkpoint
in this project. The local OpenDM env build (`engines/vla/opendm/.venv/`) and base checkpoint
(`engines/vla/opendm/checkpoints/DM05/`) live inside the `opendm` submodule's own working tree
and are not part of the outer repo's commit either.

## 10. Report and archive

**Files:**
- Create: `agents/docs/eval-reports/<date>-dm05-vs-gr00t-n17-pourwater.html`
- Modify: `agents/docs/README.md` (extend the `eval-reports/` row)

- [ ] 10.1 Write the report covering: the saturation finding that moved the task off can-sorting; both arms' configurations; the results table from 9.5; peak VRAM from 7.5; and — whichever way it went — what the dexterous-hand gap turned out to cost

- [ ] 10.2 State the limits plainly: this measures one task, one embodiment, one tuning method, at a resolution of ~10 pp. It does not rank the two models in general.

- [ ] 10.3 File it under `agents/docs/eval-reports/` and extend that row in `agents/docs/README.md`, the same way the DM0.5 feasibility report was filed

- [ ] 10.4 Commit

```bash
git add agents/docs/eval-reports agents/docs/README.md
git commit -m "docs: report the DM0.5 vs GR00T N1.7 pour-water comparison"
```

## 11. Port GR00T N1.7 LoRA support (parallel track — local work, runs alongside section 6's Pegasus training)

**Files:**
- Create: `engines/vla/Isaac-GR00T/gr00t/utils/peft.py`
- Modify: `engines/vla/Isaac-GR00T/gr00t/configs/finetune_config.py` (add `lora_rank`, `lora_alpha`, `lora_dropout`, `lora_action_head_only` fields, default `lora_rank: int = 0` meaning "no LoRA", matching the revived script's own convention)
- Modify: `engines/vla/Isaac-GR00T/gr00t/experiment/launch_finetune.py` (wire LoRA in when `lora_rank > 0`)
- Test: a local, GPU-optional smoke test that the wiring constructs without error

**Interfaces:**
- Consumes: nothing from other sections — this is a pure `engines/vla/Isaac-GR00T` change, independent of the DM0.5/OpenDM work in sections 1-10.
- Produces: a `lora_rank` (and friends) config surface on `FinetuneConfig` that `agents/vla-trainbot/harness/config/config.yaml`'s `n1d7` profile can pass through, and a real N1.7 LoRA checkpoint once run.

Why this exists: `engines/vla/Isaac-GR00T`'s current `develop` (the branch this repo pins) has no LoRA path — confirmed by reading git history (design.md decision 3). A colleague's LoRA work on `feature/model_visual_interpretation` (2026-05-04, 124 commits behind `develop`) is real and functional in isolation, but its entrypoint (`scripts/gr00t_finetune.py`) hard-imports `GR00T_N1_5`, a class that does not exist on `develop` — N1.7 lives in `gr00t/model/gr00t_n1d7/`. This section ports the *reusable* half (the PEFT wiring logic) onto the *current* pipeline, rather than reviving the old N1.5-bound script.

- [ ] 11.1 Read the reference implementation without checking out the branch

```bash
cd /home/asus/Gits/IsaacLab-GR00T/engines/vla/Isaac-GR00T
git show remotes/origin/feature/model_visual_interpretation:gr00t/utils/peft.py
git show remotes/origin/feature/model_visual_interpretation:scripts/gr00t_finetune.py | sed -n '1,160p'
```

The reference `get_lora_model()` is architecture-agnostic: it walks `model.named_modules()`, collects `torch.nn.Linear` layers whose name contains `q_proj`/`v_proj`/`to_q`/`to_v`/`k_proj`/`to_k` and (when `action_head_only=True`, the default) whose parent path contains `"action_head"`, then wraps the model with `peft.LoraConfig(r=rank, lora_alpha=..., target_modules=..., modules_to_save=[...state/action encoder/decoder names if tune_projector...], lora_dropout=..., bias="none", task_type="CAUSAL_LM")` + `get_peft_model(...)`, then monkeypatches `model.forward` to call the underlying model's `prepare_input`/`backbone`/`action_head` pipeline directly (bypassing PEFT's own generate-style forward wrapping, which does not apply to a diffusion action head).

- [ ] 11.2 Find N1.7's actual Linear-layer names inside `action_head`

```bash
cd /home/asus/Gits/IsaacLab-GR00T/engines/vla/Isaac-GR00T
python3 - <<'PY'
import sys; sys.path.insert(0, ".")
# Import only the action-head module, not the full model -- avoids requiring GPU/weights for this inspection.
from gr00t.model.gr00t_n1d7.gr00t_n1d7 import Gr00tN1d7ActionHead
import inspect
print(inspect.getsource(Gr00tN1d7ActionHead.__init__)[:4000])
PY
```

The reference's `q_proj`/`v_proj`/`k_proj`/`to_q`/`to_v`/`to_k` name-matching was written for N1.5's attention module naming. Confirm N1.7's `Gr00tN1d7ActionHead` uses the same or overlapping names for its attention projections; if the names differ, list what N1.7 actually uses and update the target-module matcher's name list accordingly (do not guess — read the module tree, e.g. `for name, m in model.action_head.named_modules(): print(name, type(m))` filtered to `torch.nn.Linear`, which needs a constructed module but not loaded weights).

- [ ] 11.3 Port `get_lora_model()` verbatim into `gr00t/utils/peft.py`, adjusted per 11.2's findings

Keep the function signature and defaults matching the reference (`rank=32, lora_alpha=16, lora_dropout=0.1, action_head_only=True, tune_projector=True`) so the two implementations stay comparable in spirit. Update only the `target_modules` name-matching list and the `modules_to_save` name list if 11.2 found N1.7 uses different attribute names for its state/action encoder/decoder than the reference's `action_head.state_encoder`/`action_head.action_encoder`/`action_head.action_decoder`.

- [ ] 11.4 Add the four LoRA fields to `FinetuneConfig`

```python
    lora_rank: int = 0
    """Rank for the LoRA model. If 0, no LoRA is used (full/default tune, unchanged behaviour)."""

    lora_alpha: int = 16
    """Alpha value for the LoRA model."""

    lora_dropout: float = 0.1
    """Dropout rate for the LoRA model."""

    lora_action_head_only: bool = True
    """If True, only adapt Linear layers inside the action head. If False, adapt the full model."""
```

`lora_rank: int = 0` as the default is load-bearing: every existing call site (vla-trainbot's `n1d7` profile, any manual `finetune.sh` invocation) must keep training exactly as it does today when this field is left unset.

- [ ] 11.5 Wire LoRA into `launch_finetune.py`, gated on `lora_rank > 0`

Find where `launch_finetune.py` constructs or loads the model (trace from the `config.model.tune_diffusion_model = ft_config.tune_diffusion_model`-style field assignments already read during investigation, forward into wherever that config object is consumed to build the actual `torch.nn.Module`). Immediately after the model is constructed and before it is handed to the trainer, add:

```python
if ft_config.lora_rank > 0:
    from gr00t.utils.peft import get_lora_model
    model = get_lora_model(
        model,
        rank=ft_config.lora_rank,
        lora_alpha=ft_config.lora_alpha,
        lora_dropout=ft_config.lora_dropout,
        action_head_only=ft_config.lora_action_head_only,
        tune_projector=ft_config.tune_projector,
    )
```

When `lora_rank == 0` (the default), this branch never executes and the training path is provably unchanged — confirm this with 11.6's smoke test rather than by inspection alone.

- [ ] 11.6 Local smoke test — model construction only, no training, no GPU required if a CPU-constructible path exists

```bash
cd /home/asus/Gits/IsaacLab-GR00T/engines/vla/Isaac-GR00T
python3 -m unittest discover -s tests -v -k lora 2>&1 | tail -30
```

If no existing test harness covers model construction cheaply, write a minimal one: construct the N1.7 model config (not full pretrained weights, if a random-init path exists for this purpose — check how existing tests in `tests/` construct a model instance), call `get_lora_model()` on it with `rank=8` (small, fast), and assert `model.print_trainable_parameters()` reports a trainable fraction under, say, 5% (a real LoRA adapter, not an accidental full-unfreeze). Report the exact assertion and its output — a smoke test that never actually exercises `get_lora_model()` is worse than none.

- [ ] 11.7 Local dry-run on a tiny slice of real data (still local, still no Pegasus)

Using a handful of episodes from the already-local `OpenArm_O6_PourWater_Sim_Dataset_0519` (or `OpenArm_O6_CanSorting_dataset_0408`, whichever is faster to point at), run `finetune_openarm_o6.sh`-equivalent with `MAX_STEPS=10 lora_rank=8` and confirm training steps execute and loss is logged, without needing Pegasus. This is the local-verification gate before spending any H100 time — if it fails here, section 6's Pegasus training is unaffected and keeps running.

- [ ] 11.8 **Gate.** Only after section 6.4's interim baseline training is far enough along (or complete) that GPU-hours are not double-booked: move the ported LoRA code to Pegasus and run a real N1.7 LoRA training at the same step budget recorded in 6.4/8.1, same three cameras, same pour-water dataset.

- [ ] 11.9 Evaluate the N1.7 LoRA checkpoint the same way as section 9 (≥200 episodes, both tiers, Wilson intervals), and add its row to the results table from 9.5 — alongside, not instead of, the Phase 1 interim baseline's row.

- [ ] 11.10 Update `agents/dm05-trainbot/README.md`'s hyper-parameter table (from 8.3) with the LoRA run's rank/alpha/dropout/`lora_action_head_only`, and update the final report (section 10) to present three GR00T rows where relevant: interim default-tune baseline, LoRA (the true comparison arm against DM0.5), and the existing full/default fine-tune upper bound — never silently dropping the interim baseline once LoRA exists, since the delta between the two is itself informative about how much N1.7 benefits from parameter-efficient tuning on this task.

- [ ] 11.11 Commit (one commit per this task's actual completion point — the port, and separately the Pegasus LoRA run's results, are two different tasks' worth of work and should not be forced into one commit if they land on different days)
