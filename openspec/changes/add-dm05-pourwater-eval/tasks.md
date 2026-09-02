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
- **Tuning method:** LoRA on both arms, same data, same camera set, same step budget. Full fine-tunes are reference only.
- **Episodes:** ≥200 per arm. State in every report that below ~10 pp is unresolvable at that count (α=.05, power=.80).
- **Metrics:** final success rate with 95% Wilson interval, **and** training steps to first reach 90%. Success comes from episode logs, never from video filenames.
- **Checkpoint root:** `artifacts/checkpoints/dm05/`. Never `artifacts/checkpoints/gr00t/`.
- **Paths:** resolve through `workspace.yaml` keys. Never hardcode.
- **Pegasus:** reached via `~/bin/oa-proxy` (SOCKS5 on 127.0.0.1:1080 tunnelled through `gallop-lab-server`), not SSH. Sections 5 onward are blocked until that host is reachable.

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

- [ ] 2.1 Verify the DM0.5 **weights** licence from a primary source

Open `https://huggingface.co/Dexmal/DM05` and read the model card's licence field, and check for a `LICENSE` file in the repo tree. The OpenDM *code* is Apache-2.0; the weights are a separate question. Record the finding and its URL.

- [ ] 2.2 Write `agents/dm05-trainbot/charter.md`

Follow `agents/rldx-trainbot/charter.md` in structure. It must state: the mission (research comparison of DM0.5 against the N1.7 baseline on OpenArm pour-water); the licence finding from 2.1 verbatim with its URL, and — if non-commercial — the same path boundary RLDX-1 uses; the engines used, resolved via `workspace.yaml` keys (`opendm`, `isaac_gr00t_n1d7`, `isaaclab`); what the agent owns (the converter, the LoRA launcher, the modality registration); and the measurement rules from the Global Constraints above.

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

**Interfaces:**
- Consumes: `WS_OPENDM` from task 1.
- Produces: `convert(src: Path, dst: Path) -> int` returning the frame count written; a registered OpenDM dataset name `openarm_o6_pourwater` with a 26-entry `state_desc`.

- [ ] 3.1 Write the failing test for frame-count preservation and video referencing

```python
# agents/dm05-trainbot/tests/test_convert_lerobot_to_jsonl.py
import json
from pathlib import Path
from harness.convert_lerobot_to_jsonl import convert

def test_convert_preserves_frames_and_references_video(tmp_path, tiny_lerobot_fixture):
    dst = tmp_path / "out"
    n = convert(tiny_lerobot_fixture, dst)
    files = sorted(dst.glob("*.jsonl"))
    assert len(files) == 2                      # the fixture has 2 episodes
    lines = [l for f in files for l in f.read_text().splitlines() if l.strip()]
    assert n == len(lines) == 30                # 15 frames each
    frame = json.loads(lines[0])
    assert set(frame) >= {"images_1", "images_2", "images_3", "state", "prompt"}
    assert frame["images_1"]["type"] == "video"
    assert "camera_head" in frame["images_1"]["url"]
    assert "camera_wrist_L" in frame["images_2"]["url"]
    assert "camera_wrist_R" in frame["images_3"]["url"]
    assert frame["images_1"]["frame_idx"] == 0
    assert len(frame["state"]) == 26
```

- [ ] 3.2 Run it to confirm it fails

```bash
cd /home/asus/Gits/IsaacLab-GR00T/agents/dm05-trainbot
python -m pytest tests/test_convert_lerobot_to_jsonl.py -v
```
Expected: FAIL with `ModuleNotFoundError: No module named 'harness.convert_lerobot_to_jsonl'`.

- [ ] 3.3 Implement the converter

```python
# agents/dm05-trainbot/harness/convert_lerobot_to_jsonl.py
"""LeRobot v2 -> OpenDM JSONL, referencing the existing MP4s rather than
decoding them. Extracting frames would multiply the 6.7 GB dataset by roughly
the codec's inter-frame ratio for no gain: OpenDM accepts
{"type": "video", "url": ..., "frame_idx": N} per image field."""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

CAMERAS = ("camera_head", "camera_wrist_L", "camera_wrist_R")   # -> images_1..3, in prompt order


def _episode_prompt(meta_dir: Path, task_index: int) -> str:
    for line in (meta_dir / "tasks.jsonl").read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        rec = json.loads(line)
        if rec["task_index"] == task_index:
            return rec["task"]
    raise KeyError(f"task_index {task_index} not found in tasks.jsonl")


def convert(src: Path, dst: Path) -> int:
    """Write one .jsonl per episode into dst. Returns the total frames written."""
    src, dst = Path(src), Path(dst)
    dst.mkdir(parents=True, exist_ok=True)
    written = 0

    for parquet in sorted(src.glob("data/*/episode_*.parquet")):
        df = pd.read_parquet(parquet)
        stem = parquet.stem                                  # episode_000000
        chunk = parquet.parent.name                          # chunk-000
        prompt = _episode_prompt(src / "meta", int(df["task_index"].iloc[0]))

        with (dst / f"{stem}.jsonl").open("w", encoding="utf-8") as out:
            for i, row in enumerate(df.itertuples(index=False)):
                frame = {
                    f"images_{k + 1}": {
                        "type": "video",
                        "url": f"../videos/{chunk}/observation.images.{cam.split('_', 1)[1]}/{stem}.mp4",
                        "frame_idx": i,
                    }
                    for k, cam in enumerate(CAMERAS)
                }
                frame["state"] = [float(x) for x in row.__getattribute__("observation.state")]
                frame["action"] = [float(x) for x in row.action]
                frame["prompt"] = prompt
                out.write(json.dumps(frame, ensure_ascii=False) + "\n")
                written += 1

    return written
```

- [ ] 3.4 Run the test to confirm it passes

```bash
python -m pytest tests/test_convert_lerobot_to_jsonl.py -v
```
Expected: PASS.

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
            "jsonl_dir": "./data/openarm_o6_pourwater/",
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
python harness/convert_lerobot_to_jsonl.py \
  --src ../../datasets/OpenArm_O6_PourWater_Sim_Dataset_0519 \
  --dst ../../datasets/OpenArm_O6_PourWater_OpenDM_JSONL
find ../../datasets/OpenArm_O6_PourWater_OpenDM_JSONL -name '*.jsonl' | wc -l   # expect 1000
cat ../../datasets/OpenArm_O6_PourWater_OpenDM_JSONL/*.jsonl | wc -l            # expect 989990
du -sh ../../datasets/OpenArm_O6_PourWater_OpenDM_JSONL                         # expect < 1G
```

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
- Test: `agents/evalbot/tests/test_dm05_client_adapter.py`

**Interfaces:**
- Consumes: `WS_OPENDM` (task 1); the image-prompt order fixed in the Global Constraints.
- Produces: `Dm05ClientAdapter(host, port, action_split, timeout_s, history_frames)` exposing `get_action(obs) -> dict[str, np.ndarray]` keyed `action.left_arm` / `action.right_arm` / `action.left_hand` / `action.right_hand`, and `reset() -> None`. `build_policy_client(args_cli)` returns it when `args_cli.policy == "dm05"`.

- [ ] 4.1 Write the failing test for request shaping and response unpacking

```python
# agents/evalbot/tests/test_dm05_client_adapter.py
import numpy as np
from harness.utils.dm05_client_adapter import Dm05ClientAdapter

class _FakePost:
    def __init__(self): self.body = None
    def __call__(self, url, json, timeout):
        self.body = json
        class R:
            status_code = 200
            @staticmethod
            def json():
                return {"actions": [[0.1] * 26, [0.2] * 26], "metadata": {"latency_ms": 12.3}}
            @staticmethod
            def raise_for_status(): pass
        return R()

def test_request_keys_are_contiguous_and_ordered(monkeypatch):
    post = _FakePost()
    a = Dm05ClientAdapter(host="h", port=1, _post=post)
    obs = {
        "video.camera": np.zeros((1, 4, 4, 3), np.uint8),
        "video.camera_wrist_L": np.ones((1, 4, 4, 3), np.uint8),
        "video.camera_wrist_R": np.full((1, 4, 4, 3), 2, np.uint8),
        "state.left_arm": np.zeros((1, 7)), "state.right_arm": np.zeros((1, 7)),
        "state.left_hand": np.zeros((1, 6)), "state.right_hand": np.zeros((1, 6)),
        "annotation.human.task_description": ["pour the water"],
    }
    out = a.get_action(obs)
    assert list(post.body["observation"]["images"]) == ["1", "2", "3"]
    assert len(post.body["observation"]["state"]) == 26
    assert post.body["observation"]["prompt"] == "pour the water"
    assert out["action.left_arm"].shape == (2, 7)
    assert out["action.right_hand"].shape == (2, 6)

def test_camera_count_mismatch_raises_on_first_observation():
    # The adapter knows its image prompts at construction but only learns how many
    # cameras the rollout supplies on the first call, so this is where it must fail.
    a = Dm05ClientAdapter(host="h", port=1, image_prompts=["Head"], _post=_FakePost())
    try:
        a.get_action({"video.camera": np.zeros((1, 4, 4, 3), np.uint8),
                      "video.camera_wrist_L": np.zeros((1, 4, 4, 3), np.uint8),
                      "state.left_arm": np.zeros((1, 7)), "state.right_arm": np.zeros((1, 7)),
                      "state.left_hand": np.zeros((1, 6)), "state.right_hand": np.zeros((1, 6))})
    except ValueError as e:
        assert "image prompt" in str(e).lower()
    else:
        raise AssertionError("expected a ValueError on camera/prompt count mismatch")
```

- [ ] 4.2 Run it to confirm it fails

```bash
cd /home/asus/Gits/IsaacLab-GR00T/agents/evalbot
python -m pytest tests/test_dm05_client_adapter.py -v
```
Expected: FAIL with `ModuleNotFoundError: No module named 'harness.utils.dm05_client_adapter'`.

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
import io
from typing import Any, Callable, Sequence

import numpy as np
from PIL import Image

DEFAULT_IMAGE_PROMPTS = ("Head", "Left wrist", "Right wrist")
# rollout-loop obs keys, in the same order as DEFAULT_IMAGE_PROMPTS
OBS_CAMERA_KEYS = ("video.camera", "video.camera_wrist_L", "video.camera_wrist_R")
DEFAULT_ACTION_SPLIT = (("left_arm", 7), ("right_arm", 7), ("left_hand", 6), ("right_hand", 6))
STATE_ORDER = ("state.left_arm", "state.right_arm", "state.left_hand", "state.right_hand")


def _b64(img: np.ndarray) -> str:
    if img.ndim == 4:
        img = img[0]
    buf = io.BytesIO()
    Image.fromarray(img.astype(np.uint8)).save(buf, format="JPEG", quality=95)
    return base64.b64encode(buf.getvalue()).decode("ascii")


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
python -m pytest tests/test_dm05_client_adapter.py -v
```
Expected: PASS, both tests.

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
python -m pytest tests/ -v -k manifest
python - <<'PY'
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
python -m pytest tests/ -v -k "policy_client or adapter"
```
Expected: PASS, including the pre-existing gr00t / starvla / rldx cases.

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

## 5. Restore Pegasus access and document the Linux path — BLOCKING GATE

**Files:**
- Modify: `agents/dm05-trainbot/README.md`

Everything from section 6 onward needs the H100. At the time of writing, `gallop-lab-server` (192.168.32.165) was offline: ARP resolution reported `FAILED`, a full `192.168.32.0/24` scan found SSH only on `.127`, `.136`, `.143`, `.148`, `.185`, and none of their host keys matched the three stored for `.165` — so it had not merely moved by DHCP.

- [ ] 5.1 Bring `gallop-lab-server` back online, then start the tunnel

```bash
~/bin/oa-proxy      # blocks; Ctrl+C to stop. Leave it running in its own terminal.
```

- [ ] 5.2 Verify the SOCKS5 listener and the route to Pegasus

```bash
ss -ltn | grep 1080
curl -sS --socks5-hostname 127.0.0.1:1080 -o /dev/null \
     -w 'HTTP %{http_code}\n' https://service-cpu-bdml.asus.com/pegasus/login
```
Expected: a listener on `127.0.0.1:1080`, and `HTTP 200`.

- [ ] 5.3 Establish the Linux TLS path for `pegasus.py`

`pegasus.py` injects `truststore` to validate against the OS trust store, which on Windows holds the "ASUSTEK 2016 Service CA1" certificate. On Linux that certificate is absent unless imported. Either import it into `/usr/local/share/ca-certificates/` and run `update-ca-certificates`, or call `pegasus.connect(insecure=True)`. Record which was chosen, and why, in `agents/dm05-trainbot/README.md`.

```bash
cd /home/asus/Gits/IsaacLab-GR00T/agents/tools/common
PEGASUS_PASSWORD='<password>' python -c "import pegasus; s = pegasus.connect(); print('login ok')"
```

- [ ] 5.4 Check the H100s are free and the box has room

```bash
python h100.py                                   # GPU table + which device would be picked
PEGASUS_PASSWORD='<password>' python pegasus.py run "df -h /data | tail -1"
```
Record both. `h100.py` treats a card as idle only when utilisation **and** memory are both low — a card at 0% can still hold 70 GB.

- [ ] 5.5 Record the outcome of this gate in this file before continuing

## 6. Phase 0 — prove pour-water is not saturated — GATE

**Files:**
- Create: `agents/evalbot/harness/configs/gr00t_n17_openarm_o6_pourwater_3cam.json`
- Modify: `agents/evalbot/harness/configs/eval_config.yaml` (add the run; do **not** change the global `target`)

**Interfaces:**
- Consumes: the Pegasus access proven in section 5.
- Produces: the N1.7 three-camera pour-water LoRA checkpoint and its measured success rate, which sections 8 and 9 compare against.

- [ ] 6.1 Train a GR00T N1.7 LoRA on pour-water with three cameras, using the existing vla-trainbot path

Use `agents/vla-trainbot/` as it already drives N1.7 fine-tuning on Pegasus. The only departures from the existing can-sorting runs are the dataset (`OpenArm_O6_PourWater_Sim_Dataset_0519`), the camera set (all three), and LoRA rather than full fine-tune. Record the step budget — section 8 must match it exactly.

- [ ] 6.2 Add the evaluation run, overriding the episode count to 200

```yaml
  - tag: n17_pourwater_lora_3cam
    config: gr00t_n17_openarm_o6_pourwater_3cam.json
    checkpoint: artifacts/checkpoints/gr00t/n17_pourwater_lora_3cam
    save_id: n17_pourwater_lora_3cam
    target: 200
    pov_list: [head, wrist_L, wrist_R]
```

- [ ] 6.3 Run the evaluation on the 4090

```bash
cd /home/asus/Gits/IsaacLab-GR00T
python agents/evalbot/harness/run_eval.py --target 200
```
Budget roughly 2 hours: 10 existing runs at n=100 averaged 60.1 min (range 43–74), i.e. ~36 s/episode.

- [ ] 6.4 Compute the success rate and its 95% Wilson interval from the episode log

```bash
python - <<'PY'
import math, pathlib
log = pathlib.Path("agents/evalbot/var/eval/logs/n17_pourwater_lora_3cam_combined_episodes.log")
lines = [l for l in log.read_text().splitlines() if l.strip()]
k, n = sum("Success: True" in l for l in lines), len(lines)
p, z = k / n, 1.96
d = 1 + z * z / n
c = (p + z * z / (2 * n)) / d
h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
print(f"{k}/{n} = {p:.1%}   95% CI [{c-h:.1%}, {c+h:.1%}]")
PY
```

- [ ] 6.5 **Gate.** If the success rate exceeds 95%, stop: pour-water is saturated too. Add randomization (object pose, lighting, distractors) following RoboTwin 2.0's clean/randomized split and re-run 6.1–6.4. Record the measured numbers and the decision here either way.

## 7. Smoke-test the OpenDM pipeline on our data — GATE

**Files:**
- Create: `agents/dm05-trainbot/harness/launch_lora.sh`

**Interfaces:**
- Consumes: the converted dataset (section 3), the registered `openarm_o6_pourwater` entry, Pegasus access (section 5).
- Produces: proof that OpenDM trains, computes norm stats and checkpoints on a 26-dim three-camera dataset it has never seen.

- [ ] 7.1 Mirror the converted dataset and the OpenDM checkout to Pegasus

```bash
cd /home/asus/Gits/IsaacLab-GR00T/agents/tools/common
PEGASUS_PASSWORD='<password>' python pegasus.py put \
  ../../../datasets/OpenArm_O6_PourWater_OpenDM_JSONL VLA/tingying/datasets/pourwater_opendm_jsonl
PEGASUS_PASSWORD='<password>' python pegasus.py put \
  ../../../datasets/OpenArm_O6_PourWater_Sim_Dataset_0519/videos VLA/tingying/datasets/pourwater_videos
```
The JSONL references the MP4s by relative path, so both trees must land in the same relative arrangement they had locally.

- [ ] 7.2 Download the DM0.5 base checkpoint on Pegasus

```bash
PEGASUS_PASSWORD='<password>' python pegasus.py run \
  "cd /data/VLA/tingying/opendm && hf download Dexmal/DM05 --local-dir ./checkpoints/DM05"
```

- [ ] 7.3 Run OpenDM's own smoke configuration — 10 steps, one GPU

```bash
PEGASUS_PASSWORD='<password>' python pegasus.py run \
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
PEGASUS_PASSWORD='<password>' python pegasus.py run \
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

## 8. Phase 2 — the symmetric LoRA pair — GATE

**Files:**
- Modify: `agents/dm05-trainbot/README.md` (record both runs' hyper-parameters)

**Interfaces:**
- Consumes: the N1.7 step budget recorded in 6.1; the launch wrapper from 7.6.
- Produces: two checkpoints trained under matched conditions, and the loss curves the gate is judged on.

- [ ] 8.1 Train the DM0.5 LoRA, matching section 6's data, cameras and step budget

Start from OpenDM's SO101 LoRA recipe — `per_device_train_batch_size 8`, `base_lr 1e-4`, `warmup_steps 1000` — and set `--trainer-config.num-train-steps` to the value recorded in 6.1. Do **not** change `chunk_size` from the DM0.5 default of 50 unless the controller needs it; whatever is used must match at inference.

```bash
bash agents/dm05-trainbot/harness/launch_lora.sh \
  --dataset openarm_o6_pourwater \
  --steps <the value from 6.1> \
  --out artifacts/checkpoints/dm05/pourwater_lora_3cam
```

- [ ] 8.2 Confirm the GR00T N1.7 arm from section 6 is a LoRA at the same step budget and camera set

If 6.1 produced a full fine-tune, train a LoRA now. The measured pair must be LoRA-vs-LoRA; a full fine-tune may only be reported as an upper-bound reference. This is the correction the RLDX-1 change had to make for exactly the same reason.

- [ ] 8.3 Record both runs' hyper-parameters side by side in `agents/dm05-trainbot/README.md`

Include: dataset, episode count, camera set, LoRA rank and alpha, learning rate, warmup, batch size per device, GPU count, total steps, and — for DM0.5 — `chunk_size`, `output_action_dim` and whether `action_mode` was absolute or relative. Our own logs show action mode is worth ~13 pp on can-sorting (`n17_lr1e4_150k_0614` relative 89% vs `n17_lr1e4_150k_0615` absolute 76%) and learning rate ~10 pp, so an unrecorded difference here would be indistinguishable from a model difference.

- [ ] 8.4 **Gate.** Compare the two loss curves and run 10 rollouts per arm

Stop the change here if DM0.5's loss plateaus without descending, or if its rollouts are visibly degenerate — the arm drifting to a corner, the hand never closing, the same action repeated regardless of observation. That is the dexterous-hand gap dominating, and it is the outcome Dexora's π0 result (26.7% against GR00T N1's 51.7% under identical fine-tuning) makes plausible.

If the gate fails, record that the next move is a **grouped MLP action projector** factorised by `left_arm` / `right_arm` / `left_hand` / `right_hand`, learning the expansion from low-DoF end-effector output to the 6-DoF hands. Record also that adding more demonstrations is **not** an evidence-backed remedy: the published data-scaling ablation that is often cited for this was measured on a dexterous-native model, not on a transferred gripper model.

- [ ] 8.5 Record the gate outcome in this file with the loss curves attached

## 9. Phase 3 — the measured comparison

**Files:**
- Modify: `agents/evalbot/harness/configs/eval_config.yaml` (add the DM0.5 run)

**Interfaces:**
- Consumes: both checkpoints from section 8; the adapter and configs from section 4.
- Produces: the success-rate table and the steps-to-90% table that answer the change's question.

- [ ] 9.1 Add the DM0.5 run to the eval plan at 200 episodes and three cameras

```yaml
  - tag: dm05_pourwater_lora_3cam
    config: dm05_openarm_o6.json
    policy: dm05
    checkpoint: artifacts/checkpoints/dm05/pourwater_lora_3cam/final
    save_id: dm05_pourwater_lora_3cam
    target: 200
    pov_list: [head, wrist_L, wrist_R]
```

- [ ] 9.2 Run both arms on the 4090

```bash
python agents/evalbot/harness/run_eval.py --target 200
```
Evaluation stays on the 4090 deliberately: the RLDX-1 spike found Pegasus's H100 cannot denoise ray-traced output (`DLSS-RR is not supported ... NVIDIA H100 PCIe`), so rendering there would introduce a visual domain shift that confounds the comparison. Budget ~2 hours per arm.

- [ ] 9.3 Compute success rates with Wilson intervals for both arms, using the script from 6.4 against each arm's episode log

- [ ] 9.4 Compute steps-to-90% for both arms from their training logs

For each arm, find the earliest saved checkpoint whose evaluation reaches 90% success. If intermediate checkpoints were not evaluated, evaluate the saved ones at a reduced episode count (50 is enough to locate the crossing; the final comparison stays at 200). If an arm never reaches 90%, record that rather than omitting it.

- [ ] 9.5 Assemble the results table

| Arm | Tuning | Cameras | Final SR (n=200) | 95% CI | Steps to 90% |
|---|---|---|---|---|---|
| GR00T N1.7 | LoRA | 3 | | | |
| DM0.5 | LoRA | 3 | | | |
| GR00T N1.7 full FT (reference) | full | 3 | | | |

Every reported table must carry the sentence: *at 200 episodes per arm (α=.05, power=.80) differences below approximately 10 percentage points are not resolvable by this measurement.*

- [ ] 9.6 Commit the configs and the results

```bash
git add agents/evalbot/harness/configs/eval_config.yaml openspec/changes/add-dm05-pourwater-eval/tasks.md
git commit -m "feat: run the DM0.5 vs GR00T N1.7 pour-water comparison at n=200"
```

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
