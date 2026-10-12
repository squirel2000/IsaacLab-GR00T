# FluxVLA Pour-Water Phase A (GR00T N1.7 Framework Parity) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Train FluxVLA's native GR00T N1.7 on our pour-water data with the same recipe and the same normalization statistics as the Isaac-GR00T N1.7 baseline, evaluate both in our IsaacLab scene through evalbot, and decide Gate A: are their success rates comparable?

**Architecture:** FluxVLA is pinned, unmodified, as the gitlink `engines/vla/FluxVLA`. Our configs and tools live in an in-repo overlay directory, `engines/vla/fluxvla_openarm/`. Training runs on Pegasus H100 through `agents/tools/common/pegasus.py`. Evaluation reuses evalbot unchanged except for one new policy adapter (`fluxvla`): IsaacLab stays the simulator, and FluxVLA's own ZMQ server (`fluxvla.engines.runners.serving.serve`) is the policy server on asus-4090.

**Tech Stack:** FluxVLA @ `3fe5d10` (PyTorch, mmengine configs, FSDP), pyzmq + msgpack, pyarrow, IsaacLab/Isaac Sim (`env_isaaclab`), evalbot `run_eval.py`, Python `unittest`.

**Spec:** `docs/superpowers/specs/2026-09-24-fluxvla-pourwater-model-comparison-design.md`

## Global Constraints

- **Never `git commit`.** Stage only (`git add`). The user reviews and commits by hand. This overrides every "Commit" step below, which reads "Stage" for that reason.
- FluxVLA is pinned to upstream commit `3fe5d10`. Never edit files inside `engines/vla/FluxVLA`.
- Scope is Phase A only (FluxVLA GR00T N1.7). DiT4DiT (Phase B) gets its own plan after Gate A passes. Cosmos3-Edge (Phase C) is out of scope.
- Parity recipe, copied from the baseline checkpoint's own `finetune_params.txt` (`artifacts/checkpoints/gr00t/N1_7_pourwater_bimanual_sim0519_lr5e5_0921/`): dataset `OpenArm_O6_PourWater_Sim_Dataset_0519`, global batch 32, LR 5e-5, warmup ratio 0.05, weight decay 1e-5, state dropout 0.2, action horizon 40, arms RELATIVE / hands ABSOLUTE, LLM + vision frozen, projector + action head trained, color jitter brightness 0.3 / contrast 0.4 / saturation 0.5 / hue 0.08, embodiment projector slot 10 (`new_embodiment`). The step count matches the baseline checkpoint pinned in Task 7.
- Normalization statistics for FluxVLA come from the baseline checkpoint's `processor/statistics.json["new_embodiment"]`, never recomputed.
- Measurement rules: same three cameras (`head`, `wrist_L`, `wrist_R`), **clean tier only** (user decision 2026-09-25: the rand tier is mostly out-of-distribution / beyond the arm workspace, so it measures reachability, not framework parity; its configs are kept for later model-generalization studies), **100 episodes per model per tier** (user decision 2026-09-24; baseline and FluxVLA use the same n), success parsed from `*_combined_episodes.log` (never video filenames), 95% Wilson interval.
- **Gate A passes** when, on each tier, the FluxVLA and baseline 95% Wilson intervals overlap.
- asus-4090 has one 24 GB GPU: one policy server plus one Isaac Sim at a time. Always serve in `bf16`.
- Conda env `fluxvla` (Python 3.10) is used for FluxVLA only. The evalbot client runs in `env_isaaclab`. Never install into other envs.
- Do not start any GPU job on asus-4090 while `agents/vla-trainbot/var/pipeline_state.json` in the main checkout shows a DM0.5 run in `DOWNLOADING` or `LOCAL_EVAL`.
- Pegasus: use HTTPS git remotes only. Pegasus has no conda binary: FluxVLA's env is the uv venv `/data/VLA/tingying/IsaacLab-GR00T/engines/vla/FluxVLA/.venv` (same convention as `engines/vla/Isaac-GR00T/.venv`), and everything lives in the Pegasus repo mirror `/data/VLA/tingying/IsaacLab-GR00T/` (FluxVLA + overlay under `engines/vla/`, training outputs under `artifacts/checkpoints/fluxvla/gr00t_n17/`). Run every command via `ALL_PROXY=socks5h://127.0.0.1:1080 /home/asus/Gits/IsaacLab-GR00T/.venv-pegasus/bin/python agents/tools/common/pegasus.py ...`. Below this is written `$PEG`:
  `PEG="env ALL_PROXY=socks5h://127.0.0.1:1080 /home/asus/Gits/IsaacLab-GR00T/.venv-pegasus/bin/python agents/tools/common/pegasus.py"`
- **Where tasks run:** Tasks 1–6 (code) run in the worktree `.claude/worktrees/fluxvla-integration`. Tasks 7–11 (GPU and data) run in the main checkout `/home/asus/Gits/IsaacLab-GR00T`, because the worktree has no `engines/sim/IsaacLab` checkout, datasets, or checkpoints. Task 7 needs no new code and runs on the current branch as soon as the GPU is free. Tasks 8–11 need Tasks 1–6, which the user commits and then checks out in the main checkout.
- Pre-existing, out of scope: 4 tests in `agents/evalbot/tests/test_dm05_client_adapter.py` already fail (the fixture uses `video.camera`; the adapter expects `video.camera_head`). Test commands below run only the files this plan touches.

## Review Focus

1. **State/action key order.** The rollout emits `state.left_arm/right_arm/left_hand/right_hand`, and `qpos` must be their concatenation in exactly that order, matching the dataset column order. Pinned by Task 4's `test_qpos_is_concatenated_in_dataset_order`.
2. **Batch-dimension leakage.** Rollout frames arrive as `(1,H,W,3)` and state as `(1,7)`. A server chunk may come back as `(1,T,26)`. The adapter must strip the batch dim on the way out and on the way back. Pinned by Task 4's `test_batched_inputs_and_batched_chunk_are_squeezed`.
3. **A server that never becomes ready, or dies mid-run.** A plain REQ socket hangs forever after a lost reply. The transport must time out and rebuild the socket, not wedge the rollout. Pinned by Task 4's `test_transport_times_out_and_recovers`.
4. **Server-side error replies.** FluxVLA's server answers exceptions with `{"error": "..."}` instead of an action. The adapter must raise with that message, not `KeyError: action_data`. Pinned by Task 4's `test_server_error_reply_raises_with_message`.
5. **Checkpoint-layout coupling.** `serve.py` loads `dataset_statistics.json` from the checkpoint file's `parent.parent`. A downloaded checkpoint without that layout silently serves unnormalized actions. Pinned by Task 5's `test_fluxvla_checkpoint_layout_is_validated`.

---

### Task 1: Pin FluxVLA as an engine and create the overlay directory

**Files:**
- Create: `engines/vla/FluxVLA` (gitlink @ `3fe5d10`), updating `.gitmodules`
- Modify: `workspace.yaml` (engines block)
- Create: `engines/vla/fluxvla_openarm/README.md`
- Create: `engines/vla/fluxvla_openarm/tests/__init__.py` (empty)
- Create: `engines/vla/fluxvla_openarm/tests/test_workspace_keys.py`

**Interfaces:**
- Produces: workspace keys `fluxvla` → `engines/vla/FluxVLA` and `fluxvla_openarm` → `engines/vla/fluxvla_openarm`, readable via `agents/tools/workspace_paths.py`'s `ws_path(key)`.
- Produces: conda env `fluxvla`, whose editable `fluxvla` install points at `<checkout>/engines/vla/FluxVLA`.

- [ ] **Step 1: Write the failing test**

```python
# engines/vla/fluxvla_openarm/tests/test_workspace_keys.py
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / "agents" / "tools"))

from workspace_paths import ws_path  # noqa: E402


class WorkspaceKeysTest(unittest.TestCase):
    def test_fluxvla_key_points_at_pinned_gitlink(self):
        p = ws_path("fluxvla")
        self.assertEqual(p, ROOT / "engines" / "vla" / "FluxVLA")
        self.assertTrue((p / "fluxvla" / "engines" / "runners" / "serving" / "serve.py").is_file())

    def test_overlay_key_points_at_overlay_dir(self):
        self.assertEqual(ws_path("fluxvla_openarm"), ROOT / "engines" / "vla" / "fluxvla_openarm")


if __name__ == "__main__":
    unittest.main()
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python3 engines/vla/fluxvla_openarm/tests/test_workspace_keys.py -v`
Expected: FAIL/ERROR with an unknown-key error for `fluxvla`.

- [ ] **Step 3: Add the gitlink and workspace keys**

```bash
git submodule add https://github.com/FluxVLA/FluxVLA.git engines/vla/FluxVLA
git -C engines/vla/FluxVLA checkout 3fe5d10
git add .gitmodules engines/vla/FluxVLA
```

In `workspace.yaml`, directly after the line `opendm: engines/vla/opendm`, add:

```yaml
fluxvla: engines/vla/FluxVLA
fluxvla_openarm: engines/vla/fluxvla_openarm
```

Create `engines/vla/fluxvla_openarm/README.md`:

```markdown
# fluxvla_openarm — our overlay on FluxVLA

FluxVLA (`engines/vla/FluxVLA`, pinned upstream, never edited) is trained and served with
the configs and tools in this directory. Pass configs by path; each config's `_base_`
points into the gitlink.

- `configs/` — mmengine configs for our embodiment (OpenArm + LinkerHand O6).
- `tools/` — dataset view builder and helpers.
- `tests/` — `python -m unittest discover -s engines/vla/fluxvla_openarm/tests`
  (the dataset/config tests need the `fluxvla` conda env).

Env: `conda activate fluxvla`, then `pip install --no-deps -e engines/vla/FluxVLA`
from the checkout you are working in.
Spec: `docs/superpowers/specs/2026-09-24-fluxvla-pourwater-model-comparison-design.md`.
```

- [ ] **Step 4: Run test to verify it passes**

Run: `python3 engines/vla/fluxvla_openarm/tests/test_workspace_keys.py -v`
Expected: PASS (2 tests).

- [ ] **Step 5: Bind the conda env to this checkout** (asus-4090; env `fluxvla` already exists from the RoboCasa sanity run, installed from `/home/asus/Gits/FluxVLA`)

```bash
conda run -n fluxvla pip install --no-deps -e engines/vla/FluxVLA
conda run -n fluxvla python -c "import fluxvla, zmq, msgpack, pyarrow; print(fluxvla.__file__)"
```

Expected: the printed path ends with `engines/vla/FluxVLA/fluxvla/__init__.py` under the current checkout. If `zmq` or `msgpack` is missing, run `conda run -n fluxvla pip install pyzmq msgpack` and re-run.

- [ ] **Step 6: Stage**

```bash
git add workspace.yaml engines/vla/fluxvla_openarm/README.md engines/vla/fluxvla_openarm/tests/__init__.py engines/vla/fluxvla_openarm/tests/test_workspace_keys.py
```

---

### Task 2: LeRobot v2.1 view builder

**Files:**
- Create: `engines/vla/fluxvla_openarm/tools/__init__.py` (empty)
- Create: `engines/vla/fluxvla_openarm/tools/make_lerobot_v21_view.py`
- Test: `engines/vla/fluxvla_openarm/tests/test_make_lerobot_v21_view.py`

**Interfaces:**
- Produces: `build_view(src: Path, dst: Path) -> int` (returns the episode count) and `episode_stats(parquet_path: Path, keys: list[str]) -> dict`.
- Produces: CLI `python engines/vla/fluxvla_openarm/tools/make_lerobot_v21_view.py SRC DST`.

- [ ] **Step 1: Write the failing test**

```python
# engines/vla/fluxvla_openarm/tests/test_make_lerobot_v21_view.py
import json
import sys
import tempfile
import unittest
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools.make_lerobot_v21_view import build_view  # noqa: E402

TASK = "pour the water"


def make_v20_dataset(root: Path) -> None:
    (root / "meta").mkdir(parents=True)
    (root / "data" / "chunk-000").mkdir(parents=True)
    (root / "videos" / "chunk-000" / "observation.images.head").mkdir(parents=True)
    (root / "videos" / "chunk-000" / "observation.images.head" / "episode_000000.mp4").write_bytes(b"x")
    info = {
        "codebase_version": "v2.0", "chunks_size": 1000, "fps": 30.0,
        "data_path": "data/chunk-{episode_chunk:03d}/episode_{episode_index:06d}.parquet",
        "video_path": "videos/chunk-{episode_chunk:03d}/{video_key}/episode_{episode_index:06d}.mp4",
        "features": {
            "observation.state": {"dtype": "float32", "shape": [2]},
            "action": {"dtype": "float32", "shape": [2]},
            "timestamp": {"dtype": "float32", "shape": [1]},
            "episode_index": {"dtype": "int64", "shape": [1]},
            "task_index": {"dtype": "int64", "shape": [1]},
            "observation.images.head": {"dtype": "video", "shape": [3, 4, 4]},
        },
    }
    (root / "meta" / "info.json").write_text(json.dumps(info))
    (root / "meta" / "tasks.jsonl").write_text(json.dumps({"task_index": 0, "task": TASK}) + "\n")
    (root / "meta" / "modality.json").write_text("{}")
    eps = [{"episode_index": i, "task": TASK, "length": 2} for i in range(2)]
    (root / "meta" / "episodes.jsonl").write_text("".join(json.dumps(e) + "\n" for e in eps))
    for i in range(2):
        base = 10.0 * i
        t = pa.table({
            "observation.state": [[base + 0, base + 1], [base + 2, base + 3]],
            "action": [[base + 1, base + 1], [base + 3, base + 5]],
            "timestamp": [0.0, 1 / 30],
            "episode_index": [i, i],
            "task_index": [0, 0],
        })
        pq.write_table(t, root / "data" / "chunk-000" / f"episode_{i:06d}.parquet")


class BuildViewTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        tmp = Path(self._tmp.name)
        self.src, self.dst = tmp / "src", tmp / "view"
        make_v20_dataset(self.src)
        self.src_info_before = (self.src / "meta" / "info.json").read_text()

    def tearDown(self):
        self._tmp.cleanup()

    def test_data_and_videos_are_symlinks_to_source(self):
        build_view(self.src, self.dst)
        for sub in ("data", "videos"):
            self.assertTrue((self.dst / sub).is_symlink())
            self.assertEqual((self.dst / sub).resolve(), (self.src / sub).resolve())

    def test_info_is_bumped_to_v21_and_source_is_untouched(self):
        build_view(self.src, self.dst)
        self.assertEqual(json.loads((self.dst / "meta" / "info.json").read_text())["codebase_version"], "v2.1")
        self.assertEqual((self.src / "meta" / "info.json").read_text(), self.src_info_before)
        self.assertFalse((self.src / "meta" / "episodes_stats.jsonl").exists())

    def test_episodes_get_a_tasks_list(self):
        build_view(self.src, self.dst)
        eps = [json.loads(l) for l in (self.dst / "meta" / "episodes.jsonl").read_text().splitlines()]
        self.assertEqual([e["tasks"] for e in eps], [[TASK], [TASK]])

    def test_episode_stats_are_per_episode_and_skip_video_features(self):
        n = build_view(self.src, self.dst)
        self.assertEqual(n, 2)
        rows = [json.loads(l) for l in (self.dst / "meta" / "episodes_stats.jsonl").read_text().splitlines()]
        self.assertEqual([r["episode_index"] for r in rows], [0, 1])
        s = rows[1]["stats"]["observation.state"]
        self.assertEqual(s["min"], [10.0, 11.0])
        self.assertEqual(s["max"], [12.0, 13.0])
        self.assertEqual(s["mean"], [11.0, 12.0])
        self.assertEqual(s["count"], [2])
        self.assertNotIn("observation.images.head", rows[0]["stats"])
        self.assertIn("action", rows[0]["stats"])

    def test_meta_side_files_are_copied(self):
        build_view(self.src, self.dst)
        for name in ("tasks.jsonl", "modality.json"):
            self.assertTrue((self.dst / "meta" / name).is_file())

    def test_refuses_existing_destination(self):
        self.dst.mkdir()
        with self.assertRaises(FileExistsError):
            build_view(self.src, self.dst)

    def test_rejects_unknown_codebase_version(self):
        info = json.loads((self.src / "meta" / "info.json").read_text())
        info["codebase_version"] = "v3.0"
        (self.src / "meta" / "info.json").write_text(json.dumps(info))
        with self.assertRaises(ValueError):
            build_view(self.src, self.dst)


if __name__ == "__main__":
    unittest.main()
```

- [ ] **Step 2: Run test to verify it fails**

Run: `conda run -n fluxvla python engines/vla/fluxvla_openarm/tests/test_make_lerobot_v21_view.py -v`
Expected: ERROR `ModuleNotFoundError: No module named 'tools.make_lerobot_v21_view'`.

- [ ] **Step 3: Write the implementation**

```python
#!/usr/bin/env python3
"""Build a LeRobot v2.1 *view* of a LeRobot v2.0 dataset for FluxVLA's ParquetDataset.

FluxVLA asserts ``meta/episodes_stats.jsonl`` exists (a v2.1 file); our datasets are
v2.0. The view's ``data/`` and ``videos/`` are symlinks to the source (nothing copied,
source untouched). ``meta/`` is rewritten: info.json bumped to v2.1, episodes.jsonl gains
the v2.1 ``tasks`` list, side files are copied, and episodes_stats.jsonl is generated
(per-episode min/max/mean/std/count of every numeric feature present in the parquet).

    python make_lerobot_v21_view.py SRC_DATASET_DIR DST_VIEW_DIR
"""
from __future__ import annotations

import argparse
import json
import shutil
from pathlib import Path

import numpy as np
import pyarrow.parquet as pq

COPY_META = ("tasks.jsonl", "modality.json", "stats.json", "relative_stats.json")
NUMERIC = {"float32", "float64", "int32", "int64", "bool"}


def episode_stats(parquet_path: Path, keys: list[str]) -> dict:
    table = pq.read_table(parquet_path, columns=keys)
    out = {}
    for key in keys:
        arr = np.asarray(table.column(key).to_pylist(), dtype=np.float64)
        if arr.ndim == 1:
            arr = arr[:, None]
        out[key] = {"min": arr.min(0).tolist(), "max": arr.max(0).tolist(),
                    "mean": arr.mean(0).tolist(), "std": arr.std(0).tolist(),
                    "count": [int(arr.shape[0])]}
    return out


def build_view(src: Path, dst: Path) -> int:
    src, dst = Path(src).resolve(), Path(dst)
    info = json.loads((src / "meta" / "info.json").read_text(encoding="utf-8"))
    if info.get("codebase_version") not in ("v2.0", "v2.1"):
        raise ValueError(f"expected a LeRobot v2.0/v2.1 dataset, got {info.get('codebase_version')!r}")
    if dst.exists():
        raise FileExistsError(f"{dst} already exists; remove it first")

    (dst / "meta").mkdir(parents=True)
    for sub in ("data", "videos"):
        if (src / sub).exists():
            (dst / sub).symlink_to(src / sub, target_is_directory=True)
    for name in COPY_META:
        if (src / "meta" / name).exists():
            shutil.copy2(src / "meta" / name, dst / "meta" / name)
    info["codebase_version"] = "v2.1"
    (dst / "meta" / "info.json").write_text(json.dumps(info, indent=4), encoding="utf-8")

    episodes = [json.loads(line) for line in
                (src / "meta" / "episodes.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()]
    numeric = [k for k, f in info["features"].items() if f.get("dtype") in NUMERIC]
    keys = None
    with open(dst / "meta" / "episodes.jsonl", "w", encoding="utf-8") as fe, \
         open(dst / "meta" / "episodes_stats.jsonl", "w", encoding="utf-8") as fs:
        for ep in episodes:
            idx = int(ep["episode_index"])
            ep.setdefault("tasks", [ep["task"]] if "task" in ep else [])
            fe.write(json.dumps(ep) + "\n")
            path = src / info["data_path"].format(episode_chunk=idx // int(info["chunks_size"]),
                                                  episode_index=idx)
            if keys is None:
                cols = set(pq.read_schema(path).names)
                keys = [k for k in numeric if k in cols]
            fs.write(json.dumps({"episode_index": idx, "stats": episode_stats(path, keys)}) + "\n")
    return len(episodes)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("src", type=Path)
    ap.add_argument("dst", type=Path)
    a = ap.parse_args()
    print(f"built v2.1 view with {build_view(a.src, a.dst)} episodes at {a.dst}")


if __name__ == "__main__":
    main()
```

- [ ] **Step 4: Run test to verify it passes**

Run: `conda run -n fluxvla python engines/vla/fluxvla_openarm/tests/test_make_lerobot_v21_view.py -v`
Expected: PASS (7 tests).

- [ ] **Step 5: Stage**

```bash
git add engines/vla/fluxvla_openarm/tools/__init__.py engines/vla/fluxvla_openarm/tools/make_lerobot_v21_view.py engines/vla/fluxvla_openarm/tests/test_make_lerobot_v21_view.py
```

---

### Task 3: GR00T N1.7 pour-water config with baseline statistics

**Files:**
- Create: `engines/vla/fluxvla_openarm/configs/openarm_o6_pourwater_n17_statistics.json` (extracted from the baseline checkpoint)
- Create: `engines/vla/fluxvla_openarm/configs/gr00tn17_openarm_o6_pourwater.py`
- Create: `engines/vla/fluxvla_openarm/tools/smoke_dataloader.py`
- Test: `engines/vla/fluxvla_openarm/tests/test_gr00tn17_config.py`

**Interfaces:**
- Consumes: the v2.1 view from Task 2 (at the path in env var `FLUXVLA_OPENARM_DATASET`).
- Produces: config path `engines/vla/fluxvla_openarm/configs/gr00tn17_openarm_o6_pourwater.py`, with `_STATISTIC_NAME = 'openarm_o6_pourwater'`, embodiment key `openarm_o6`, embodiment id `10`, inference image keys `camera_head`, `camera_wrist_L`, `camera_wrist_R`, and a 26-D `qpos` in the order left_arm(7), right_arm(7), left_hand(6), right_hand(6).
- Produces: env var `FLUXVLA_OPENARM_MAX_STEPS` (default `150000`, set from Task 7's pinned baseline).

- [ ] **Step 1: Extract the baseline statistics** (main checkout, where the checkpoint exists; copy the JSON into the worktree if you are working there)

```bash
python3 - <<'EOF'
import json
src = "artifacts/checkpoints/gr00t/N1_7_pourwater_bimanual_sim0519_lr5e5_0921/processor/statistics.json"
e = json.load(open(src))["new_embodiment"]
assert list(e["state"]) == ["left_arm", "right_arm", "left_hand", "right_hand"], list(e["state"])
assert list(e["relative_action"]) == ["left_arm", "right_arm"]
assert len(e["relative_action"]["left_arm"]["min"]) == 40
json.dump({"openarm_o6": e}, open("engines/vla/fluxvla_openarm/configs/openarm_o6_pourwater_n17_statistics.json", "w"), indent=1)
print("ok")
EOF
```

Expected: `ok`.

- [ ] **Step 2: Write the failing config test**

```python
# engines/vla/fluxvla_openarm/tests/test_gr00tn17_config.py
import unittest
from pathlib import Path

from mmengine import Config

CFG = Path(__file__).resolve().parents[1] / "configs" / "gr00tn17_openarm_o6_pourwater.py"


class Gr00tN17ConfigTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cfg = Config.fromfile(str(CFG))

    def test_recipe_matches_baseline(self):
        c = self.cfg
        self.assertEqual(c.runner.optimizer.lr, 5e-5)
        self.assertEqual(c.runner.optimizer.weight_decay, 1e-5)
        self.assertEqual(c.runner.lr_scheduler.warmup_ratio, 0.05)
        self.assertEqual(c.train_dataloader.per_device_batch_size * c.runner.grad_accumulation_steps, 32)
        self.assertTrue(c.model.freeze_vlm_backbone)
        self.assertEqual(c.model.state_dropout_prob, 0.2)

    def test_embodiment_and_statistics(self):
        pk = self.cfg.model.processor_kwargs
        self.assertEqual(pk.embodiment_id_mapping, {"openarm_o6": 10})
        rel = pk.statistics["openarm_o6"]["relative_action"]["left_arm"]["min"]
        self.assertEqual((len(rel), len(rel[0])), (40, 7))
        act = pk.modality_configs["openarm_o6"]["action"]
        self.assertEqual(act["delta_indices"], list(range(40)))
        self.assertEqual([a["rep"] for a in act["action_configs"]],
                         ["RELATIVE", "RELATIVE", "ABSOLUTE", "ABSOLUTE"])

    def test_train_dataset_reads_our_view(self):
        ds = self.cfg.train_dataloader.dataset.datasets[0]
        self.assertEqual(ds.action_key, "action")
        proc = ds.transforms[0]
        self.assertEqual(proc.video_keys, ["observation.images.head", "observation.images.wrist_L",
                                           "observation.images.wrist_R"])
        rel = [t for t in ds.transforms if t.type == "RelativeActions"][0]
        self.assertEqual(rel.mask, [True] * 14 + [False] * 12)

    def test_inference_contract_matches_adapter(self):
        inf = self.cfg.inference
        self.assertEqual(inf.dataset.img_keys, ["camera_head", "camera_wrist_L", "camera_wrist_R"])
        self.assertEqual(inf.dataset.embodiment_id, 10)
        self.assertEqual(inf.denormalize_action.action_dim, 26)
        self.assertEqual(inf.denormalize_action.delta_action_mask, [True] * 14 + [False] * 12)
        self.assertEqual(inf.denormalize_action.statistic_name, "openarm_o6_pourwater")


if __name__ == "__main__":
    unittest.main()
```

- [ ] **Step 3: Run test to verify it fails**

Run: `conda run -n fluxvla python engines/vla/fluxvla_openarm/tests/test_gr00tn17_config.py -v`
Expected: ERROR, config file not found.

- [ ] **Step 4: Write the config**

Build it from two upstream files, reading both before writing:
- `engines/vla/FluxVLA/configs/gr00tn17/gr00tn17_qwen3vl_2b_robocasa_full_finetune.py`, the official-recipe port. Use its structure: `_N17_STATISTICS` → `_flatten_group_statistics` / `_build_horizon_action_statistics`, its `train_dataloader` (an `action` column plus `NormalizeStatesAndActions`), its `runner`, and its `model` with `freeze_vlm_backbone=True`.
- `engines/vla/FluxVLA/configs/gr00tn17/gr00tn17_qwen3vl_2b_franka_dual_qpos_full_finetune.py`, for the `inference` block (`PrivateInferenceDataset` plus `DenormalizeDeltaAction`) and `inference_model`.

Write `engines/vla/fluxvla_openarm/configs/gr00tn17_openarm_o6_pourwater.py`:

```python
"""FluxVLA-native GR00T N1.7 on OpenArm + LinkerHand O6 pour-water (framework-parity arm).

Recipe and normalization statistics are copied from the Isaac-GR00T N1.7 baseline
(artifacts/checkpoints/gr00t/N1_7_pourwater_bimanual_sim0519_lr5e5_0921): stats are that
checkpoint's processor/statistics.json["new_embodiment"], and projector slot 10 is the one
Isaac-GR00T maps new_embodiment to. Structure follows the upstream RoboCasa N1.7 config
(official-recipe port); the inference block follows the upstream dual-Franka config.
"""
import json
import os

_base_ = ['../../FluxVLA/configs/gr00tn17/gr00tn17_qwen3vl_2b_libero_10_full_finetune.py']

_DATASET_ROOT = os.environ.get(
    'FLUXVLA_OPENARM_DATASET',
    '/data/VLA/datasets/OpenArm_O6_PourWater_Sim_Dataset_0519_lerobotv21')
_MAX_STEPS = int(os.environ.get('FLUXVLA_OPENARM_MAX_STEPS', '150000'))
_STATISTIC_NAME = 'openarm_o6_pourwater'
_EMBODIMENT_KEY = 'openarm_o6'
_EMBODIMENT_ID = 10
_N17_INIT_CKPT = './checkpoints/GR00T-N1.7-3B'
_QWEN_TOKENIZER_PATH = 'fluxvla/models/third_party_models/qwen3_tokenizer'
_HORIZON = 40
_TASK_DESCRIPTION = 'take the mug on the mug mat, and pour water from the bottle into the mug.'
# No `with` block: mmengine keeps every non-dunder top-level name in the config dict, and
# FluxVLA dumps the config into the work dir, so no file object may be left bound to a name.
_N17_STATISTICS = json.load(open('{{ fileDirname }}/openarm_o6_pourwater_n17_statistics.json'))

_MODALITY_KEYS = ['left_arm', 'right_arm', 'left_hand', 'right_hand']
_RELATIVE_GROUPS = ('left_arm', 'right_arm')
_DELTA_MASK = [True] * 14 + [False] * 12
_VIDEO_KEYS = ['camera_head', 'camera_wrist_L', 'camera_wrist_R']
_RELATIVE_JOINT_ACTION = dict(rep='RELATIVE', type='NON_EEF', format='DEFAULT', state_key=None)
_ABSOLUTE_JOINT_ACTION = dict(rep='ABSOLUTE', type='NON_EEF', format='DEFAULT', state_key=None)
_N17_MODALITY_CONFIGS = {
    _EMBODIMENT_KEY: dict(
        video=dict(delta_indices=[0], modality_keys=_VIDEO_KEYS),
        state=dict(delta_indices=[0], modality_keys=_MODALITY_KEYS),
        action=dict(
            delta_indices=list(range(_HORIZON)),
            modality_keys=_MODALITY_KEYS,
            action_configs=[_RELATIVE_JOINT_ACTION, _RELATIVE_JOINT_ACTION,
                            _ABSOLUTE_JOINT_ACTION, _ABSOLUTE_JOINT_ACTION]),
        language=dict(delta_indices=[0], modality_keys=['task']),
    ),
}


def _flatten_group_statistics(statistics, groups):
    fields = ('min', 'max', 'mean', 'std', 'q01', 'q99')
    return {field: [v for g in groups for v in statistics[g][field]] for field in fields}


def _build_horizon_action_statistics(statistics, horizon=_HORIZON):
    """Official N1.7 mixed bounds: per-step relative arms, absolute (q01/q99) hands."""
    result = {}
    for field, absolute_field in (('min', 'q01'), ('max', 'q99')):
        rows = []
        for step in range(horizon):
            row = []
            for group in _MODALITY_KEYS:
                if group in _RELATIVE_GROUPS:
                    row.extend(statistics['relative_action'][group][field][step])
                else:
                    row.extend(statistics['action'][group][absolute_field])
            rows.append(row)
        result[field] = rows
    return result


_STATS = _N17_STATISTICS[_EMBODIMENT_KEY]
_DATASET_STATISTICS = {
    _STATISTIC_NAME: {
        'states': _flatten_group_statistics(_STATS['state'], _MODALITY_KEYS),
        'actions': _build_horizon_action_statistics(_STATS),
    }
}
# Same as the upstream RoboCasa N1.7 _PROCESSOR_KWARGS except the three embodiment fields.
_PROCESSOR_KWARGS = dict(
    modality_configs=_N17_MODALITY_CONFIGS,
    statistics=_N17_STATISTICS,
    embodiment_id_mapping={_EMBODIMENT_KEY: _EMBODIMENT_ID},
    max_state_dim=132,
    max_action_dim=132,
    max_action_horizon=40,
    use_percentiles=True,
    clip_outliers=True,
    use_relative_action=True,
    apply_sincos_state_encoding=False,
    formalize_language=True,
    use_albumentations=True,
    shortest_image_edge=256,
    crop_fraction=0.95,
    image_target_size=(256, 256),
    image_crop_size=(230, 230),
    state_dropout_prob=0.2,
    color_jitter_params=dict(brightness=0.3, contrast=0.4, saturation=0.5, hue=0.08),
)
```

Then append these blocks, copied from the upstream files and changed only as listed:

1. `model = dict(...)`: copy the RoboCasa `model` block. Change `embodiment_tag=_EMBODIMENT_KEY` and `processor_kwargs=dict(_delete_=True, **_PROCESSOR_KWARGS)`. Keep `freeze_vlm_backbone=True`, `state_dropout_prob=0.2`, `model_path=_N17_INIT_CKPT`, and its `vlm_backbone`. Copy `_QWEN3_VL_CONFIG` verbatim above it, because `vlm_backbone` references it.
2. `inference_model = model.copy(); inference_model.update(model_path=None, load_metadata=False, load_pretrained_weights=False)`, as in the Franka file.
3. `train_dataloader = dict(...)`: copy the RoboCasa block. Change:
   - `per_device_batch_size=32`
   - `dataset.type='DistributedRepeatingDataset'` (keep)
   - `dataset_statistics=_DATASET_STATISTICS`, `statistic_name=_STATISTIC_NAME`
   - `datasets[0].data_root_path=_DATASET_ROOT`
   - `ProcessParquetInputs.embodiment_id=_EMBODIMENT_ID`
   - `video_keys=['observation.images.head', 'observation.images.wrist_L', 'observation.images.wrist_R']`
   - **delete** the `RobocasaGR1N15Bridge` transform (our columns are already in N1.7 order)
   - `RelativeActions.mask=_DELTA_MASK`
   - in `PrepareStateActionTargets`: `action_horizon=_HORIZON`, `valid_action_dim=26`
   - every `embodiment_tag=` in transforms `=_EMBODIMENT_KEY`, every `processor_kwargs=` `=_PROCESSOR_KWARGS`
   - `action_window_size=_HORIZON`
4. `runner = dict(...)`: copy the RoboCasa block. Change:
   - `max_steps=_MAX_STEPS`
   - `optimizer=dict(lr=5e-5, type='AdamW', weight_decay=1e-5)`
   - `grad_accumulation_steps=1` (and `metric.grad_accumulation_steps=1`)
   - `save_iter_interval=10000`, `max_keep_ckpts=2`
   - `lr_scheduler=dict(type='linear-warmup+cosine-decay', warmup_ratio=0.05)`
5. `inference = dict(...)`: copy the Franka `inference.dataset` and `inference.denormalize_action` only, into `inference = dict(dataset=..., denormalize_action=...)` with no runner `type` and no `operator`, since `serve.py` only reads these two keys. Change:
   - `dataset.embodiment_id=_EMBODIMENT_ID`
   - `dataset.img_keys=_VIDEO_KEYS`
   - `PrepareStateActionTargets(action_horizon=_HORIZON, valid_action_dim=26)`
   - `embodiment_tag`/`processor_kwargs` as in item 3
   - `denormalize_action=dict(type='DenormalizeDeltaAction', statistic_name=_STATISTIC_NAME, norm_type='min_max', action_dim=26, delta_action_mask=_DELTA_MASK)`

   `norm_type='min_max'` matches the RoboCasa training `action_norm_type`. Use exactly the norm type the training `NormalizeStatesAndActions` uses for actions.
6. Delete any upstream `eval = dict(...)` inherited from `_base_` by adding `eval = None` at the end. We never run FluxVLA's LIBERO evaluator.

- [ ] **Step 5: Run test to verify it passes**

Run: `conda run -n fluxvla python engines/vla/fluxvla_openarm/tests/test_gr00tn17_config.py -v`
Expected: PASS (4 tests). If `{{ fileDirname }}` is not substituted (a `FileNotFoundError` on a literal `{{ fileDirname }}` path), replace that line's path with `os.path.join(os.environ['FLUXVLA_OPENARM_CONFIG_DIR'], 'openarm_o6_pourwater_n17_statistics.json')`, and export `FLUXVLA_OPENARM_CONFIG_DIR=$(pwd)/engines/vla/fluxvla_openarm/configs` in every command that loads the config.

- [ ] **Step 6: Write the dataloader smoke tool**

```python
#!/usr/bin/env python3
"""Build a config's training dataset and fetch real samples (CPU; no training).

Catches key-name, video-decode (mp4v) and normalization-shape errors before a GPU job.
    cd engines/vla/FluxVLA && python ../fluxvla_openarm/tools/smoke_dataloader.py CONFIG [N]
"""
import sys

from mmengine import Config

from fluxvla.engines import build_dataset_from_cfg


def main() -> None:
    cfg = Config.fromfile(sys.argv[1])
    n = int(sys.argv[2]) if len(sys.argv) > 2 else 3
    ds = build_dataset_from_cfg(cfg.train_dataloader.dataset)
    it = iter(ds)
    for i in range(n):
        sample = next(it)
        shapes = {k: tuple(getattr(v, "shape", ())) for k, v in sample.items()}
        print(i, shapes)
        assert tuple(sample["actions"].shape)[-2] == 40, shapes["actions"]
        assert sample["embodiment_ids"].reshape(-1)[0] == 10
    print(f"OK: {n} samples")


if __name__ == "__main__":
    main()
```

- [ ] **Step 7: Build the local view and run the smoke** (main checkout on asus-4090, CPU only)

```bash
conda run -n fluxvla python engines/vla/fluxvla_openarm/tools/make_lerobot_v21_view.py datasets/OpenArm_O6_PourWater_Sim_Dataset_0519 datasets/training/OpenArm_O6_PourWater_Sim_Dataset_0519_lerobotv21
cd engines/vla/FluxVLA && FLUXVLA_OPENARM_DATASET=$(realpath ../../../datasets/training/OpenArm_O6_PourWater_Sim_Dataset_0519_lerobotv21) CUDA_VISIBLE_DEVICES="" conda run -n fluxvla python ../fluxvla_openarm/tools/smoke_dataloader.py ../fluxvla_openarm/configs/gr00tn17_openarm_o6_pourwater.py 3; cd -
```

Expected: `built v2.1 view with 1000 episodes`, then three sample-shape lines and `OK: 3 samples`.

- If video decode fails on `mp4v`, re-encode only inside the view: replace the `videos` symlink with an H.264 copy (`ffmpeg -i in.mp4 -c:v libx264 -pix_fmt yuv420p out.mp4` per file). Record this in the task report.
- If `build_dataset_from_cfg` rejects `DistributedRepeatingDataset` outside torchrun, run the tool under `torchrun --nproc-per-node 1`.

- [ ] **Step 8: Stage**

```bash
git add engines/vla/fluxvla_openarm/configs/ engines/vla/fluxvla_openarm/tools/smoke_dataloader.py engines/vla/fluxvla_openarm/tests/test_gr00tn17_config.py
```

---

### Task 4: evalbot FluxVLA client adapter

**Files:**
- Create: `agents/evalbot/harness/utils/fluxvla_client_adapter.py`
- Test: `agents/evalbot/tests/test_fluxvla_client_adapter.py`

**Interfaces:**
- Produces:
  - `FluxVLAClientAdapter(host: str, port: int, task_description: str | None = None, img_key_map=DEFAULT_IMG_KEY_MAP, action_split=DEFAULT_ACTION_SPLIT, timeout_s: float = 30.0, connect_timeout: float = 900.0, unnorm_key: str = "", _transport=None)`, with `.get_action(obs) -> dict[str, np.ndarray]`, `.reset() -> None`, and `.last_latency_ms: float | None`.
  - `ZmqTransport(host, port)`, with `.request(payload: bytes, timeout_s: float) -> bytes` (raises `TimeoutError`) and `.close()`.
  - `encode_obs(obs: dict) -> bytes`.
  - Constants: `DEFAULT_IMG_KEY_MAP = (("video.camera_head","camera_head"),("video.camera_wrist_L","camera_wrist_L"),("video.camera_wrist_R","camera_wrist_R"))`, `DEFAULT_ACTION_SPLIT = (("left_arm",7),("right_arm",7),("left_hand",6),("right_hand",6))`.
- Wire contract (FluxVLA `serving/serializers.py` + `zmq_server.py` @ `3fe5d10`):
  - Request: msgpack `{"endpoint": "predict_action", "data": {"obs_data": <bytes>, "unnorm_key": ""}}`. `obs_data` is msgpack of `{key: {"__jpeg__": True, "data": jpg} | {"__ndarray__": True, "data": npy} | str}`.
  - Reply: msgpack `{"action_data": <npy bytes>, "infer_time": float}` or `{"error": str}`.
  - `ping` → `{"status": "ok", ...}`.

- [ ] **Step 1: Write the failing test**

```python
# agents/evalbot/tests/test_fluxvla_client_adapter.py
import io
import sys
import threading
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "harness"))

import cv2
import msgpack
import numpy as np
import zmq

from utils.fluxvla_client_adapter import FluxVLAClientAdapter, ZmqTransport


def npy(a):
    buf = io.BytesIO()
    np.save(buf, a, allow_pickle=False)
    return buf.getvalue()


def decode_obs(obs_data):
    out = {}
    for k, v in msgpack.unpackb(obs_data, raw=False).items():
        if isinstance(v, dict) and "__jpeg__" in v:
            out[k] = cv2.imdecode(np.frombuffer(v["data"], np.uint8), cv2.IMREAD_COLOR)
        elif isinstance(v, dict) and "__ndarray__" in v:
            out[k] = np.load(io.BytesIO(v["data"]), allow_pickle=False)
        else:
            out[k] = v
    return out


class FakeTransport:
    """Decodes requests like FluxVLA's server and answers with a fixed chunk."""

    def __init__(self, chunk=None, error=None):
        self.chunk = np.zeros((40, 26), np.float32) if chunk is None else chunk
        self.error = error
        self.requests = []

    def request(self, payload, timeout_s):
        req = msgpack.unpackb(payload, raw=False)
        self.requests.append(req)
        if req["endpoint"] == "ping":
            return msgpack.packb({"status": "ok"})
        if req["endpoint"] == "reset":
            return msgpack.packb({"status": "ok"})
        if self.error:
            return msgpack.packb({"error": self.error})
        self.last_obs = decode_obs(req["data"]["obs_data"])
        return msgpack.packb({"action_data": npy(self.chunk), "infer_time": 0.0123})

    def close(self):
        pass


def make_obs(batched=True):
    def img(v):
        a = np.full((4, 4, 3), v, np.uint8)
        return a[None] if batched else a

    def st(n, base):
        a = np.arange(base, base + n, dtype=np.float64)
        return a[None] if batched else a

    return {
        "video.camera_head": img(10), "video.camera_wrist_L": img(20), "video.camera_wrist_R": img(30),
        "state.left_arm": st(7, 0), "state.right_arm": st(7, 100),
        "state.left_hand": st(6, 200), "state.right_hand": st(6, 300),
        "annotation.human.task_description": ["pour the water"],
    }


class AdapterTest(unittest.TestCase):
    def test_qpos_is_concatenated_in_dataset_order(self):
        t = FakeTransport()
        FluxVLAClientAdapter("h", 1, _transport=t).get_action(make_obs())
        qpos = t.last_obs["qpos"]
        self.assertEqual(qpos.dtype, np.float32)
        np.testing.assert_array_equal(qpos, np.concatenate([np.arange(0, 7), np.arange(100, 107),
                                                            np.arange(200, 206), np.arange(300, 306)]))

    def test_images_arrive_under_config_img_keys_unbatched(self):
        t = FakeTransport()
        FluxVLAClientAdapter("h", 1, _transport=t).get_action(make_obs())
        for key, val in (("camera_head", 10), ("camera_wrist_L", 20), ("camera_wrist_R", 30)):
            self.assertEqual(t.last_obs[key].shape, (4, 4, 3))
            self.assertLessEqual(abs(int(t.last_obs[key].mean()) - val), 2)   # JPEG round trip
        self.assertEqual(t.last_obs["task_description"], "pour the water")

    def test_batched_inputs_and_batched_chunk_are_squeezed(self):
        t = FakeTransport(chunk=np.ones((1, 40, 26), np.float32))
        out = FluxVLAClientAdapter("h", 1, _transport=t).get_action(make_obs(batched=True))
        self.assertEqual(out["action.left_arm"].shape, (40, 7))
        self.assertEqual(out["action.right_hand"].shape, (40, 6))

    def test_action_chunk_splits_in_order(self):
        chunk = np.tile(np.arange(26, dtype=np.float32), (2, 1))
        out = FluxVLAClientAdapter("h", 1, _transport=FakeTransport(chunk=chunk)).get_action(make_obs())
        np.testing.assert_array_equal(out["action.left_hand"][0], np.arange(14, 20))
        np.testing.assert_array_equal(out["action.right_hand"][0], np.arange(20, 26))

    def test_action_width_mismatch_raises(self):
        a = FluxVLAClientAdapter("h", 1, _transport=FakeTransport(chunk=np.zeros((40, 32), np.float32)))
        with self.assertRaises(ValueError):
            a.get_action(make_obs())

    def test_missing_camera_raises(self):
        obs = make_obs()
        del obs["video.camera_wrist_R"]
        with self.assertRaises(ValueError) as ctx:
            FluxVLAClientAdapter("h", 1, _transport=FakeTransport()).get_action(obs)
        self.assertIn("camera", str(ctx.exception))

    def test_server_error_reply_raises_with_message(self):
        a = FluxVLAClientAdapter("h", 1, _transport=FakeTransport(error="boom in transform"))
        with self.assertRaises(RuntimeError) as ctx:
            a.get_action(make_obs())
        self.assertIn("boom in transform", str(ctx.exception))

    def test_records_server_latency(self):
        a = FluxVLAClientAdapter("h", 1, _transport=FakeTransport())
        self.assertIsNone(a.last_latency_ms)
        a.get_action(make_obs())
        self.assertAlmostEqual(a.last_latency_ms, 12.3)

    def test_falls_back_to_configured_task_description(self):
        t = FakeTransport()
        obs = make_obs()
        del obs["annotation.human.task_description"]
        FluxVLAClientAdapter("h", 1, task_description="fallback task", _transport=t).get_action(obs)
        self.assertEqual(t.last_obs["task_description"], "fallback task")

    def test_constructor_pings_until_ready(self):
        t = FakeTransport()
        FluxVLAClientAdapter("h", 1, _transport=t)
        self.assertEqual(t.requests[0]["endpoint"], "ping")


class ZmqTransportTest(unittest.TestCase):
    def _serve(self, replies):
        ctx = zmq.Context.instance()
        sock = ctx.socket(zmq.REP)
        port = sock.bind_to_random_port("tcp://127.0.0.1")

        def loop():
            for reply in replies:
                msg = sock.recv()
                if reply is not None:
                    sock.send(reply)
                else:                           # swallow: simulate a stuck server
                    sock.close(linger=0)
                    return
            sock.close(linger=0)

        th = threading.Thread(target=loop, daemon=True)
        th.start()
        return port, th

    def test_round_trip(self):
        port, th = self._serve([b"pong"])
        t = ZmqTransport("127.0.0.1", port)
        self.assertEqual(t.request(b"ping", timeout_s=5), b"pong")
        t.close()
        th.join(5)

    def test_transport_times_out_and_recovers(self):
        port, th = self._serve([None])
        t = ZmqTransport("127.0.0.1", port)
        with self.assertRaises(TimeoutError):
            t.request(b"x", timeout_s=0.5)
        th.join(5)
        port2, th2 = self._serve([b"ok"])
        t.retarget("127.0.0.1", port2)
        self.assertEqual(t.request(b"y", timeout_s=5), b"ok")   # socket was rebuilt, not wedged
        t.close()
        th2.join(5)


if __name__ == "__main__":
    unittest.main()
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd agents/evalbot && ~/miniforge3/envs/env_isaaclab/bin/python -m unittest tests/test_fluxvla_client_adapter.py -v; cd -`
Expected: ERROR `ModuleNotFoundError: No module named 'utils.fluxvla_client_adapter'`.

- [ ] **Step 3: Write the implementation**

```python
"""FluxVLA policy client (ZeroMQ REQ + msgpack).

FluxVLA's own server (fluxvla/engines/runners/serving/zmq_server.py, pinned 3fe5d10)
takes {"endpoint": "predict_action", "data": {"obs_data": bytes, "unnorm_key": str}},
where obs_data is msgpack of {img_key: HWC uint8 (JPEG), "qpos": float32[26],
"task_description": str}, runs the config's inference transforms, and replies with an
already-denormalized npy action chunk, or {"error": str}. The encoding below mirrors
serializers.ObsSerializer.to_bytes, so evalbot needs only pyzmq + msgpack + cv2, not the
FluxVLA env. Images are sent in the rollout's RGB order: cv2's JPEG round trip preserves
channel order, and FluxVLA trains on RGB-decoded video, so (unlike the DM0.5 adapter)
there is deliberately no cvtColor here.
"""
from __future__ import annotations

import io
import time
from typing import Any, Callable, Sequence

import cv2
import msgpack
import numpy as np

DEFAULT_IMG_KEY_MAP = (("video.camera_head", "camera_head"),
                       ("video.camera_wrist_L", "camera_wrist_L"),
                       ("video.camera_wrist_R", "camera_wrist_R"))
DEFAULT_ACTION_SPLIT = (("left_arm", 7), ("right_arm", 7), ("left_hand", 6), ("right_hand", 6))
STATE_ORDER = ("state.left_arm", "state.right_arm", "state.left_hand", "state.right_hand")
JPEG_QUALITY = 95


def _npy(a: np.ndarray) -> bytes:
    buf = io.BytesIO()
    np.save(buf, a, allow_pickle=False)
    return buf.getvalue()


def encode_obs(obs: dict[str, Any]) -> bytes:
    enc: dict[str, Any] = {}
    for k, v in obs.items():
        if isinstance(v, np.ndarray) and v.ndim == 3 and v.dtype == np.uint8:
            ok, jpg = cv2.imencode(".jpg", v, [cv2.IMWRITE_JPEG_QUALITY, JPEG_QUALITY])
            if not ok:
                raise ValueError(f"cv2.imencode failed for observation key {k!r}")
            enc[k] = {"__jpeg__": True, "data": jpg.tobytes()}
        elif isinstance(v, np.ndarray):
            enc[k] = {"__ndarray__": True, "data": _npy(v)}
        elif isinstance(v, str):
            enc[k] = v
        else:
            raise TypeError(f"cannot encode observation key {k!r} of type {type(v).__name__}")
    return msgpack.packb(enc)


class ZmqTransport:
    """REQ socket that survives a lost reply: on timeout the socket is rebuilt, because a
    REQ socket that sent without receiving refuses every further send."""

    def __init__(self, host: str, port: int):
        import zmq
        self._zmq = zmq
        self._ctx = zmq.Context.instance()
        self._addr = f"tcp://{host}:{port}"
        self._sock = None
        self._open()

    def _open(self) -> None:
        self._sock = self._ctx.socket(self._zmq.REQ)
        self._sock.setsockopt(self._zmq.LINGER, 0)
        self._sock.connect(self._addr)

    def retarget(self, host: str, port: int) -> None:
        self.close()
        self._addr = f"tcp://{host}:{port}"
        self._open()

    def request(self, payload: bytes, timeout_s: float) -> bytes:
        self._sock.send(payload)
        if self._sock.poll(int(timeout_s * 1000), self._zmq.POLLIN):
            return self._sock.recv()
        self.close()
        self._open()
        raise TimeoutError(f"no reply from FluxVLA server at {self._addr} within {timeout_s}s")

    def close(self) -> None:
        if self._sock is not None:
            self._sock.close(linger=0)
            self._sock = None


class FluxVLAClientAdapter:
    def __init__(
        self,
        host: str,
        port: int,
        task_description: str | None = None,
        img_key_map: Sequence[tuple[str, str]] = DEFAULT_IMG_KEY_MAP,
        action_split: Sequence[tuple[str, int]] = DEFAULT_ACTION_SPLIT,
        timeout_s: float = 30.0,
        connect_timeout: float = 900.0,
        unnorm_key: str = "",
        _transport: Any | None = None,
    ) -> None:
        self._img_map = tuple(img_key_map)
        self._split = tuple(action_split)
        self._task = task_description
        self._timeout = float(timeout_s)
        self._unnorm_key = unnorm_key
        self._transport = _transport if _transport is not None else ZmqTransport(host, port)
        # Server-side model time (FluxVLA's own infer_time: preprocess + forward + denorm
        # excluded transport), in ms. Read back via getattr() by the rollout loop.
        self.last_latency_ms: float | None = None
        self._wait_ready(float(connect_timeout))

    def _call(self, endpoint: str, data: dict | None = None, timeout_s: float | None = None) -> dict:
        msg: dict[str, Any] = {"endpoint": endpoint}
        if data is not None:
            msg["data"] = data
        raw = self._transport.request(msgpack.packb(msg), self._timeout if timeout_s is None else timeout_s)
        reply = msgpack.unpackb(raw, raw=False)
        if isinstance(reply, dict) and "error" in reply:
            raise RuntimeError(f"FluxVLA server error on {endpoint}: {reply['error']}")
        return reply

    def _wait_ready(self, connect_timeout: float) -> None:
        # The server may still be loading weights while Isaac Sim boots; poll, don't fail.
        deadline = time.monotonic() + connect_timeout
        while True:
            try:
                if self._call("ping", timeout_s=5.0).get("status") == "ok":
                    return
            except TimeoutError:
                pass
            if time.monotonic() > deadline:
                raise TimeoutError(f"FluxVLA server not ready after {connect_timeout}s")
            time.sleep(2.0)

    def reset(self) -> None:
        self._call("reset")

    def get_action(self, obs: dict[str, Any]) -> dict[str, np.ndarray]:
        missing = [src for src, _ in self._img_map if src not in obs]
        if missing:
            raise ValueError(f"camera mismatch: rollout is missing {missing}; adapter expects "
                             f"{[src for src, _ in self._img_map]}")
        wire: dict[str, Any] = {}
        for src, dst in self._img_map:
            img = np.asarray(obs[src])
            if img.ndim == 4:
                img = img[0]
            wire[dst] = np.ascontiguousarray(img.astype(np.uint8))
        wire["qpos"] = np.concatenate(
            [np.asarray(obs[k], dtype=np.float32).reshape(-1) for k in STATE_ORDER])
        prompt = obs.get("annotation.human.task_description", self._task)
        prompt = prompt[0] if isinstance(prompt, (list, tuple)) else prompt
        if not prompt:
            raise ValueError("no task description in obs and none configured")
        wire["task_description"] = str(prompt)

        reply = self._call("predict_action", {"obs_data": encode_obs(wire), "unnorm_key": self._unnorm_key})
        self.last_latency_ms = float(reply["infer_time"]) * 1000.0 if "infer_time" in reply else None
        chunk = np.asarray(np.load(io.BytesIO(reply["action_data"]), allow_pickle=False), dtype=np.float64)
        while chunk.ndim > 2 and chunk.shape[0] == 1:
            chunk = chunk[0]
        width = sum(w for _, w in self._split)
        if chunk.ndim != 2 or chunk.shape[1] != width:
            raise ValueError(f"action_split covers {width} dims but the server returned shape {chunk.shape}")
        out: dict[str, np.ndarray] = {}
        off = 0
        for name, w in self._split:
            out[f"action.{name}"] = chunk[:, off: off + w]
            off += w
        return out
```

- [ ] **Step 4: Run test to verify it passes**

Run: `cd agents/evalbot && ~/miniforge3/envs/env_isaaclab/bin/python -m unittest tests/test_fluxvla_client_adapter.py -v; cd -`
Expected: PASS (12 tests).

- [ ] **Step 5: Stage**

```bash
git add agents/evalbot/harness/utils/fluxvla_client_adapter.py agents/evalbot/tests/test_fluxvla_client_adapter.py
```

---

### Task 5: Register `fluxvla` in the factory and `run_eval.py`

**Files:**
- Modify: `agents/evalbot/harness/utils/policy_client_factory.py` (add `DEFAULT_POLICY_CONFIGS["fluxvla"]` and a `fluxvla` branch before the final `raise`)
- Modify: `agents/evalbot/harness/run_eval.py` (`server_workdir_activate`, `server_cmd`, `load_run`)
- Create: `agents/evalbot/harness/configs/fluxvla_gr00t_n17_openarm_o6_pourwater_clean.json`
- Create: `agents/evalbot/harness/configs/fluxvla_gr00t_n17_openarm_o6_pourwater_rand.json`
- Create: `agents/evalbot/harness/configs/fluxvla_pourwater_eval_config.yaml`
- Test: `agents/evalbot/tests/test_run_eval.py` (append a class)

**Interfaces:**
- Consumes: `FluxVLAClientAdapter` (Task 4), config path from Task 3.
- Produces:
  - `run_eval.server_cmd("fluxvla", cfg, ckpt)` → `["python3", "-u", "-m", "fluxvla.engines.runners.serving.serve", "--config", <abs cfg>, "--ckpt-path", <ckpt>, "--host", host, "--port", port, "--device", "cuda:0", "--dtype", "bf16"]`.
  - `run_eval.check_fluxvla_checkpoint(ckpt: Path) -> None`, which raises `FileNotFoundError` unless `ckpt` is a file and `ckpt.parent.parent / "dataset_statistics.json"` exists.
  - Backend JSON keys: `policy`, `host`, `port`, `task`, `fluxvla_config`, `model_path`, `server_conda_env`, `openarm_hand_type`, `task_description`, `timeout_s`, `connect_timeout`.

- [ ] **Step 1: Write the failing tests** (append to `agents/evalbot/tests/test_run_eval.py` above `if __name__ == "__main__":`; add `import tempfile` at the top)

```python
class FluxVLAWiringTest(unittest.TestCase):
    CFG = {"port": 3333, "host": "127.0.0.1",
           "fluxvla_config": "engines/vla/fluxvla_openarm/configs/gr00tn17_openarm_o6_pourwater.py"}

    def test_server_cmd_uses_fluxvla_serve_in_bf16(self):
        cmd = run_eval.server_cmd("fluxvla", self.CFG, Path("/ckpt/run/checkpoints/latest.safetensors"))
        self.assertEqual(cmd[:4], ["python3", "-u", "-m", "fluxvla.engines.runners.serving.serve"])
        self.assertEqual(cmd[cmd.index("--dtype") + 1], "bf16")
        self.assertEqual(cmd[cmd.index("--port") + 1], "3333")
        self.assertTrue(Path(cmd[cmd.index("--config") + 1]).is_absolute())
        self.assertEqual(cmd[cmd.index("--ckpt-path") + 1], "/ckpt/run/checkpoints/latest.safetensors")

    def test_server_runs_from_the_fluxvla_gitlink_in_its_conda_env(self):
        workdir, activate = run_eval.server_workdir_activate("fluxvla", {"server_conda_env": "fluxvla"},
                                                             {"conda_sh": "/c/conda.sh"})
        self.assertEqual(workdir, run_eval.resolve_path("engines/vla/FluxVLA"))
        self.assertIn("conda activate fluxvla", activate)

    def test_fluxvla_checkpoint_layout_is_validated(self):
        with tempfile.TemporaryDirectory() as d:
            ck = Path(d) / "checkpoints" / "step-1.safetensors"
            ck.parent.mkdir()
            ck.write_bytes(b"x")
            with self.assertRaises(FileNotFoundError):
                run_eval.check_fluxvla_checkpoint(ck)            # no dataset_statistics.json
            (Path(d) / "dataset_statistics.json").write_text("{}")
            run_eval.check_fluxvla_checkpoint(ck)                # ok now
            with self.assertRaises(FileNotFoundError):
                run_eval.check_fluxvla_checkpoint(Path(d))       # a directory, not a file

    def test_gr00t_default_still_unchanged(self):
        cmd = run_eval.server_cmd("gr00t", {"port": 5555, "embodiment_tag": "new_embodiment"}, Path("/ckpt"))
        self.assertIn("gr00t.eval.run_gr00t_server", cmd)
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `cd agents/evalbot && ~/miniforge3/envs/env_isaaclab/bin/python -m unittest tests/test_run_eval.py -v; cd -`
Expected: the 3 new fluxvla tests FAIL or ERROR (`server_cmd` falls through to the GR00T branch; `check_fluxvla_checkpoint` is not defined). Existing tests PASS.

- [ ] **Step 3: Implement `run_eval.py` changes**

In `server_workdir_activate`, before the final GR00T fallback (`workdir = resolve_path(cfg.get("server_repo", ...`), add:

```python
    if policy == "fluxvla":
        return resolve_path("engines/vla/FluxVLA"), \
            f"source {shlex.quote(conda_sh)} && conda activate {cfg.get('server_conda_env', 'fluxvla')}"
```

In `server_cmd`, before the `# GR00T N1.6 tyro parses...` comment, add:

```python
    if policy == "fluxvla":
        # FluxVLA's own ZMQ server. Prints "Server is ready and listening", the same ready
        # string as GR00T's default, so no server_ready_string override is needed.
        return ["python3", "-u", "-m", "fluxvla.engines.runners.serving.serve",
                "--config", str(resolve_path(cfg["fluxvla_config"])),
                "--ckpt-path", str(ckpt),
                "--host", cfg.get("host", "127.0.0.1"), "--port", str(cfg["port"]),
                "--device", "cuda:0", "--dtype", cfg.get("dtype", "bf16")]
```

Add this helper after `resolve_checkpoint`:

```python
def check_fluxvla_checkpoint(ckpt: Path) -> None:
    """serve.py loads dataset_statistics.json from ckpt.parent.parent; without it the model
    serves unnormalized actions with no error, so refuse the run up front."""
    if not ckpt.is_file():
        raise FileNotFoundError(f"FluxVLA checkpoint must be a .safetensors/.pt file: {ckpt}")
    stats = ckpt.parent.parent / "dataset_statistics.json"
    if not stats.is_file():
        raise FileNotFoundError(f"missing {stats} (expected <run>/dataset_statistics.json next to <run>/checkpoints/)")
```

In `load_run`, after the returned dict is built (assign it to `r` first), add:

```python
    if r["policy"] == "fluxvla":
        check_fluxvla_checkpoint(r["ckpt"])
    return r
```

- [ ] **Step 4: Implement the factory branch**

In `DEFAULT_POLICY_CONFIGS`, add `"fluxvla": SCRIPT_DIR / "configs" / "fluxvla_gr00t_n17_openarm_o6_pourwater_clean.json",`. Before the final `raise ValueError`, add:

```python
    if policy == "fluxvla":
        # FluxVLA's native ZMQ server (engines/vla/FluxVLA serving) — see the adapter docstring.
        from utils.fluxvla_client_adapter import (DEFAULT_ACTION_SPLIT, DEFAULT_IMG_KEY_MAP,
                                                  FluxVLAClientAdapter)

        host = _override(args_cli.host, config.get("host", "127.0.0.1"))
        port = int(_override(args_cli.port, config.get("port", 3333)))
        return FluxVLAClientAdapter(
            host=host,
            port=port,
            task_description=config.get("task_description"),
            img_key_map=[tuple(x) for x in config.get("img_key_map", DEFAULT_IMG_KEY_MAP)],
            action_split=[tuple(x) for x in config.get("action_split", DEFAULT_ACTION_SPLIT)],
            timeout_s=float(config.get("timeout_s", 30.0)),
            connect_timeout=float(config.get("connect_timeout", 900.0)),
        )
```

- [ ] **Step 5: Write the backend JSONs and eval config**

`agents/evalbot/harness/configs/fluxvla_gr00t_n17_openarm_o6_pourwater_clean.json`:

```json
{
  "policy": "fluxvla",
  "host": "127.0.0.1",
  "port": 3333,
  "task": "Isaac-Pour-Water-OpenArm-DexHand-v0",
  "fluxvla_config": "engines/vla/fluxvla_openarm/configs/gr00tn17_openarm_o6_pourwater.py",
  "model_path": "artifacts/checkpoints/fluxvla/gr00t_n17/RUN_ID/checkpoints/latest-checkpoint.safetensors",
  "server_conda_env": "fluxvla",
  "openarm_hand_type": "linkerhand_o6",
  "task_description": "take the mug on the mug mat, and pour water from the bottle into the mug.",
  "timeout_s": 30.0,
  "connect_timeout": 900.0
}
```

The `_rand.json` is identical except `"task": "Isaac-Pour-Water-Rand-OpenArm-DexHand-v0"`. `RUN_ID` is literal on purpose: Task 10 replaces it with the real run id once the checkpoint exists, and `check_fluxvla_checkpoint` refuses the run until then.

`agents/evalbot/harness/configs/fluxvla_pourwater_eval_config.yaml`: copy `defaults:` and `env:` verbatim from `pourwater_eval_config.yaml` (`target: 100`, `jobs: 1`, `multitask: false`, `pov_list: [head, wrist_L, wrist_R]`, `server_ready_string: "Server is ready and listening"`), then:

```yaml
runs:
  - tag: fluxvla_n17_pourwater_clean
    config: fluxvla_gr00t_n17_openarm_o6_pourwater_clean.json
    policy: fluxvla
    save_id: fluxvla_n17_pourwater_clean
  - tag: fluxvla_n17_pourwater_rand
    config: fluxvla_gr00t_n17_openarm_o6_pourwater_rand.json
    policy: fluxvla
    save_id: fluxvla_n17_pourwater_rand
```

- [ ] **Step 6: Run tests to verify they pass**

Run: `cd agents/evalbot && ~/miniforge3/envs/env_isaaclab/bin/python -m unittest tests/test_run_eval.py tests/test_fluxvla_client_adapter.py -v; cd -`
Expected: all PASS.

- [ ] **Step 7: Stage**

```bash
git add agents/evalbot/harness/run_eval.py agents/evalbot/harness/utils/policy_client_factory.py agents/evalbot/harness/configs/fluxvla_gr00t_n17_openarm_o6_pourwater_clean.json agents/evalbot/harness/configs/fluxvla_gr00t_n17_openarm_o6_pourwater_rand.json agents/evalbot/harness/configs/fluxvla_pourwater_eval_config.yaml agents/evalbot/tests/test_run_eval.py
```

---

### Task 6: Wilson comparison table

**Files:**
- Create: `agents/evalbot/harness/analysis/wilson_table.py`
- Test: `agents/evalbot/tests/test_wilson_table.py`

**Interfaces:**
- Consumes: `analysis.aggregate.aggregate(log_path) -> {"n", "success", "rate", ...}`.
- Produces:
  - `wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]`.
  - `overlaps(a: tuple[float, float], b: tuple[float, float]) -> bool`.
  - `build_table(rows: list[tuple[str, str, Path]]) -> str` (Markdown). Each row is `(arm_label, tier, combined_log)`.
  - CLI `python analysis/wilson_table.py LABEL:TIER:LOG ...`, which prints the Markdown table plus one `Gate A (<tier>): PASS|FAIL` line per tier that has exactly two arms.

- [ ] **Step 1: Write the failing test**

```python
# agents/evalbot/tests/test_wilson_table.py
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "harness"))

from analysis.wilson_table import build_table, gate_lines, overlaps, wilson


def log_with(k, n, d):
    p = Path(d) / f"{k}_{n}.log"
    lines = [f"Episode {i} finished after 10 steps (Success: {i < k}, Terminated: tensor([False]), "
             f"Truncated: tensor([{i >= k}]))" for i in range(n)]
    p.write_text("\n".join(lines) + "\n")
    return p


class WilsonTest(unittest.TestCase):
    def test_known_interval(self):
        lo, hi = wilson(26, 200)
        self.assertAlmostEqual(lo, 0.0903, places=3)
        self.assertAlmostEqual(hi, 0.1838, places=3)

    def test_zero_successes_has_zero_lower_bound(self):
        lo, hi = wilson(0, 200)
        self.assertEqual(lo, 0.0)
        self.assertAlmostEqual(hi, 0.0188, places=3)

    def test_zero_episodes_is_rejected(self):
        with self.assertRaises(ValueError):
            wilson(0, 0)

    def test_overlap(self):
        self.assertTrue(overlaps((0.1, 0.2), (0.19, 0.3)))
        self.assertFalse(overlaps((0.1, 0.2), (0.21, 0.3)))

    def test_table_and_gate(self):
        with tempfile.TemporaryDirectory() as d:
            rows = [("Isaac-GR00T N1.7", "clean", log_with(26, 200, d)),
                    ("FluxVLA N1.7", "clean", log_with(30, 200, d))]
            md = build_table(rows)
            self.assertIn("| Isaac-GR00T N1.7 | clean | 26/200 | 13.0% |", md)
            self.assertEqual(gate_lines(rows), ["Gate A (clean): PASS"])


if __name__ == "__main__":
    unittest.main()
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd agents/evalbot && ~/miniforge3/envs/env_isaaclab/bin/python -m unittest tests/test_wilson_table.py -v; cd -`
Expected: ERROR `ModuleNotFoundError: No module named 'analysis.wilson_table'`.

- [ ] **Step 3: Write the implementation**

```python
"""Success-rate table with 95% Wilson intervals, and the Gate A overlap check.

    python analysis/wilson_table.py "Isaac-GR00T N1.7:clean:var/eval/logs/x_combined_episodes.log" ...
"""
from __future__ import annotations

import math
import sys
from collections import defaultdict
from pathlib import Path

from analysis.aggregate import aggregate


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n <= 0:
        raise ValueError("Wilson interval needs n > 0 episodes")
    p = k / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return max(0.0, centre - half), min(1.0, centre + half)


def overlaps(a: tuple[float, float], b: tuple[float, float]) -> bool:
    return a[0] <= b[1] and b[0] <= a[1]


def _stats(rows):
    out = []
    for label, tier, log in rows:
        a = aggregate(log)
        out.append((label, tier, a["success"], a["n"], wilson(a["success"], a["n"])))
    return out


def build_table(rows: list[tuple[str, str, Path]]) -> str:
    lines = ["| Arm | Tier | Success | SR | 95% Wilson CI |", "|---|---|---|---|---|"]
    for label, tier, k, n, (lo, hi) in _stats(rows):
        lines.append(f"| {label} | {tier} | {k}/{n} | {100 * k / n:.1f}% | [{100 * lo:.1f}%, {100 * hi:.1f}%] |")
    return "\n".join(lines)


def gate_lines(rows: list[tuple[str, str, Path]]) -> list[str]:
    by_tier = defaultdict(list)
    for label, tier, k, n, ci in _stats(rows):
        by_tier[tier].append(ci)
    return [f"Gate A ({tier}): {'PASS' if overlaps(*cis) else 'FAIL'}"
            for tier, cis in by_tier.items() if len(cis) == 2]


def main() -> None:
    rows = []
    for arg in sys.argv[1:]:
        label, tier, log = arg.split(":", 2)
        rows.append((label, tier, Path(log)))
    print(build_table(rows))
    print("\n".join(gate_lines(rows)))


if __name__ == "__main__":
    main()
```

- [ ] **Step 4: Run test to verify it passes**

Run: `cd agents/evalbot && ~/miniforge3/envs/env_isaaclab/bin/python -m unittest tests/test_wilson_table.py -v; cd -`
Expected: PASS (5 tests).

- [ ] **Step 5: Stage**

```bash
git add agents/evalbot/harness/analysis/wilson_table.py agents/evalbot/tests/test_wilson_table.py
```

---

### Task 7: Pin the Isaac-GR00T N1.7 baseline (n=100, both tiers)

Runs in the main checkout on asus-4090, as soon as the GPU is free (see Global Constraints). Needs no code from this plan.

**Files:**
- Create: `agents/evalbot/harness/configs/baseline_n17_sim0519_eval_config.yaml`
- Create: `agents/evalbot/harness/configs/gr00t_n17_openarm_o6_pourwater_3cam_sim0519_clean.json` and `..._rand.json`
- Report: `var/reports/fluxvla_phase_a_baseline_20260924.md`

**Interfaces:**
- Produces: two logs, `agents/evalbot/var/eval/logs/n17_sim0519_{clean,rand}_combined_episodes.log` (100 episodes each), and the pinned baseline step count `BASELINE_STEPS` (the step of the evaluated checkpoint). Task 9 sets `FLUXVLA_OPENARM_MAX_STEPS` from it.

- [ ] **Step 1: Check for existing n=100 results first**

```bash
ls agents/evalbot/var/eval/logs/ | grep -i sim0519
```

If `*_combined_episodes.log` files with 100 episodes exist for both tiers of this checkpoint (check with `python3 -c "import sys; sys.path.insert(0,'agents/evalbot/harness'); from analysis.aggregate import aggregate; print(aggregate('<log>'))"`), reuse them, record which checkpoint step they used, and skip to Step 4.

- [ ] **Step 2: Write the backend JSONs and eval config**

Build `gr00t_n17_openarm_o6_pourwater_3cam_sim0519_{clean,rand}.json` from `gr00t_n17_pourwater_openarm_o6.json` (server_repo/client_pythonpath = `engines/vla/Isaac-GR00T`, the repo that trained this checkpoint), setting `model_path` to `artifacts/checkpoints/gr00t/N1_7_pourwater_bimanual_sim0519_lr5e5_0921` and `task` to `Isaac-Pour-Water-OpenArm-DexHand-v0` / `Isaac-Pour-Water-Rand-OpenArm-DexHand-v0`. **Do NOT copy `..._3cam_{clean,rand}.json`**: those point at the deprecated `engines/vla/Isaac-GR00T_n1d7`, whose N1.7 processor (embodiment→projector map, action processing) differs; serving this checkpoint there dropped clean SR from ~67% to ~18% with the motions still looking right (found 2026-09-25). The top-level directory is the final 150k model. Its `finetune_params.txt` shows `--max-steps 150000`, so `BASELINE_STEPS=150000`.

`baseline_n17_sim0519_eval_config.yaml`: `defaults`/`env` verbatim from `pourwater_eval_config.yaml`, plus:

```yaml
runs:
  - tag: n17_sim0519_clean
    config: gr00t_n17_openarm_o6_pourwater_3cam_sim0519_clean.json
    checkpoint: artifacts/checkpoints/gr00t/N1_7_pourwater_bimanual_sim0519_lr5e5_0921
    save_id: n17_sim0519_clean
  - tag: n17_sim0519_rand
    config: gr00t_n17_openarm_o6_pourwater_3cam_sim0519_rand.json
    checkpoint: artifacts/checkpoints/gr00t/N1_7_pourwater_bimanual_sim0519_lr5e5_0921
    save_id: n17_sim0519_rand
```

- [ ] **Step 3: Run it in the background and verify it started**

```bash
nohup ~/miniforge3/envs/env_isaaclab/bin/python agents/evalbot/harness/run_eval.py --config agents/evalbot/harness/configs/baseline_n17_sim0519_eval_config.yaml --target 100 > agents/evalbot/var/eval/logs/baseline_sim0519_master.log 2>&1 &
echo $! > /tmp/claude-1000/baseline_sim0519.pid
sleep 60; ps -p "$(cat /tmp/claude-1000/baseline_sim0519.pid)" && tail -5 agents/evalbot/var/eval/logs/baseline_sim0519_master.log
```

Expected: the PID is alive, and the log shows `server ready`, then client attempt 1. Wait on the captured PID, not on pgrep patterns or file mtimes. Wall clock is several hours.

- [ ] **Step 4: Compute and record the baseline**

```bash
cd agents/evalbot/harness && ~/miniforge3/envs/env_isaaclab/bin/python analysis/wilson_table.py --n-expected 100 "Isaac-GR00T N1.7 (150k):clean:../var/eval/logs/n17_sim0519_clean_combined_episodes.log" "Isaac-GR00T N1.7 (150k):rand:../var/eval/logs/n17_sim0519_rand_combined_episodes.log"; cd -
```

Write the table, the checkpoint path, `BASELINE_STEPS`, and the date to `var/reports/fluxvla_phase_a_baseline_20260924.md`. If the clean-tier SR is below 20%, stop and tell the user before training FluxVLA. A near-floor baseline makes Gate A's overlap test uninformative, since both arms' intervals would overlap near zero.

- [ ] **Step 5: Stage**

```bash
git add agents/evalbot/harness/configs/baseline_n17_sim0519_eval_config.yaml agents/evalbot/harness/configs/gr00t_n17_openarm_o6_pourwater_3cam_sim0519_clean.json agents/evalbot/harness/configs/gr00t_n17_openarm_o6_pourwater_3cam_sim0519_rand.json var/reports/fluxvla_phase_a_baseline_20260924.md
```

---

### Task 8: Pegasus environment, data view, and training smoke

Runs in the main checkout (branch with Tasks 1–6 checked out). Uses `$PEG` from Global Constraints.

**Files:**
- Create: `engines/vla/fluxvla_openarm/tools/pegasus_setup.sh`
- Report: `var/reports/fluxvla_phase_a_pegasus_setup_20260924.md`

**Interfaces:**
- Produces, on Pegasus:
  - Repo: `/data/VLA/tingying/IsaacLab-GR00T/engines/vla/FluxVLA` @ `3fe5d10`.
  - Env: `/data/VLA/tingying/IsaacLab-GR00T/engines/vla/FluxVLA/.venv`.
  - Overlay copy: `/data/VLA/tingying/IsaacLab-GR00T/engines/vla/fluxvla_openarm/`.
  - Data view: `/data/VLA/datasets/OpenArm_O6_PourWater_Sim_Dataset_0519_lerobotv21`.
  - Init weights: `/data/VLA/tingying/IsaacLab-GR00T/engines/vla/FluxVLA/checkpoints/GR00T-N1.7-3B`.
- Produces: the confirmed work-dir layout `<work_dir>/dataset_statistics.json` + `<work_dir>/checkpoints/step-*.safetensors`.

- [ ] **Step 0: Prepare the main checkout**

Nothing initializes the `engines/vla/FluxVLA` gitlink in the main checkout automatically, yet the rest of this task (server workdir, config `_base_`, tokenizer paths) needs it populated:

```bash
git submodule update --init engines/vla/FluxVLA
git -C engines/vla/FluxVLA rev-parse --short HEAD   # expect 3fe5d10
conda activate fluxvla && PYTHONNOUSERSITE=1 pip install --no-deps --no-build-isolation -e engines/vla/FluxVLA
python -c "import fluxvla; print(fluxvla.__file__)"   # expect the main-checkout path
```

- [ ] **Step 1: Write the setup script**

```bash
#!/usr/bin/env bash
# Pegasus-side FluxVLA setup for the pour-water parity run. Idempotent; run via:
#   $PEG run --script engines/vla/fluxvla_openarm/tools/pegasus_setup.sh
set -euo pipefail
ROOT=/data/VLA/tingying
REPO=$ROOT/FluxVLA
ENV=$ROOT/conda_envs/fluxvla
CONDA_SH=$(dirname "$(dirname "$(command -v conda)")")/etc/profile.d/conda.sh
export TMPDIR=/data/tmp TMP=/data/tmp TEMP=/data/tmp XDG_CACHE_HOME=/data/.cache HF_HOME=/data/.cache/huggingface
mkdir -p "$TMPDIR" "$XDG_CACHE_HOME" "$ROOT/conda_envs"
source "$CONDA_SH"

[ -d "$REPO/.git" ] || git clone https://github.com/FluxVLA/FluxVLA.git "$REPO"
git -C "$REPO" fetch --quiet origin && git -C "$REPO" checkout --quiet 3fe5d10
[ -d "$ENV" ] || conda create -y -p "$ENV" python=3.10
conda activate "$ENV"
cd "$REPO"
python -c "import fluxvla" 2>/dev/null || bash scripts/install_env.sh real-only --skip-robocasa --skip-egl-setup --profile auto
[ -f checkpoints/GR00T-N1.7-3B/config.json ] || hf download nvidia/GR00T-N1.7-3B --local-dir checkpoints/GR00T-N1.7-3B
VIEW=/data/VLA/datasets/OpenArm_O6_PourWater_Sim_Dataset_0519_lerobotv21
[ -d "$VIEW" ] || python $ROOT/fluxvla_openarm/tools/make_lerobot_v21_view.py /data/VLA/datasets/OpenArm_O6_PourWater_Sim_Dataset_0519 "$VIEW"
python -c "import fluxvla, torch; print('fluxvla', fluxvla.__file__, 'cuda', torch.cuda.is_available(), torch.__version__)"
```

- [ ] **Step 2: Upload the overlay and run setup**

```bash
$PEG put engines/vla/fluxvla_openarm /data/VLA/tingying/IsaacLab-GR00T/engines/vla/fluxvla_openarm
$PEG run --script engines/vla/fluxvla_openarm/tools/pegasus_setup.sh
```

Expected: the last line is `fluxvla /data/VLA/tingying/IsaacLab-GR00T/engines/vla/FluxVLA/fluxvla/__init__.py cuda True 2.x`. If `command -v conda` is empty on Pegasus, locate conda with `$PEG run "ls -d /data/*/miniconda3 /data/*/miniforge3 /opt/conda 2>/dev/null"`, set `CONDA_SH` explicitly in the script, and re-run.

- [ ] **Step 3: Pick a GPU and run a 50-step training smoke**

```bash
$PEG run "nvidia-smi --query-gpu=index,utilization.gpu,memory.used --format=csv"
$PEG run "source /data/VLA/tingying/IsaacLab-GR00T/engines/vla/FluxVLA/.venv/bin/activate && cd /data/VLA/tingying/IsaacLab-GR00T/engines/vla/FluxVLA && CUDA_VISIBLE_DEVICES=<IDLE_GPU> FLUXVLA_OPENARM_MAX_STEPS=50 FLUXVLA_OPENARM_DATASET=/data/VLA/datasets/OpenArm_O6_PourWater_Sim_Dataset_0519_lerobotv21 torchrun --standalone --nproc-per-node 1 scripts/train.py --config /data/VLA/tingying/IsaacLab-GR00T/engines/vla/fluxvla_openarm/configs/gr00tn17_openarm_o6_pourwater.py --work-dir /data/VLA/tingying/IsaacLab-GR00T/artifacts/checkpoints/fluxvla/gr00t_n17/smoke_n17 --cfg-options runner.save_iter_interval=50 2>&1 | tail -40"
$PEG run "ls -la /data/VLA/tingying/IsaacLab-GR00T/artifacts/checkpoints/fluxvla/gr00t_n17/smoke_n17 /data/VLA/tingying/IsaacLab-GR00T/artifacts/checkpoints/fluxvla/gr00t_n17/smoke_n17/checkpoints"
```

`<IDLE_GPU>` is the index showing ~0% util and <5 GB used. Never take the GPU a running DM0.5/vla-trainbot job holds (`agents/tools/common/h100.py`'s `who_is_training` lists them).

Expected: the loss prints and falls, the run exits 0, and `smoke_n17/` contains `dataset_statistics.json` and `checkpoints/step-000050-*.safetensors`. Record seconds per step from the log. If `dataset_statistics.json` is absent, find where the runner writes norm stats (`grep -n dataset_statistics fluxvla/engines/runners/*.py`) and record the actual layout in the report. Task 5's `check_fluxvla_checkpoint` must then be updated to match before Task 10.

- [ ] **Step 4: Write the report and stage**

Record: the conda path, torch/CUDA versions, any install deviations, sec/step, and the projected wall clock for `BASELINE_STEPS` (sec/step × steps). Write this to `var/reports/fluxvla_phase_a_pegasus_setup_20260924.md`.

```bash
git add engines/vla/fluxvla_openarm/tools/pegasus_setup.sh var/reports/fluxvla_phase_a_pegasus_setup_20260924.md
```

---

### Task 9: Phase A training run

**Interfaces:**
- Consumes: `BASELINE_STEPS` (Task 7) and the Pegasus env (Task 8).
- Produces: `/data/VLA/tingying/IsaacLab-GR00T/artifacts/checkpoints/fluxvla/gr00t_n17/n17_pourwater_parity_<YYYYMMDD>/`, with a final checkpoint at step `BASELINE_STEPS`.

- [ ] **Step 1: Launch detached**

```bash
RUN=n17_pourwater_parity_$(date +%Y%m%d)
$PEG run "source /data/VLA/tingying/IsaacLab-GR00T/engines/vla/FluxVLA/.venv/bin/activate && cd /data/VLA/tingying/IsaacLab-GR00T/engines/vla/FluxVLA && mkdir -p /data/VLA/tingying/IsaacLab-GR00T/artifacts/checkpoints/fluxvla/gr00t_n17/$RUN && CUDA_VISIBLE_DEVICES=<IDLE_GPU> FLUXVLA_OPENARM_MAX_STEPS=<BASELINE_STEPS> FLUXVLA_OPENARM_DATASET=/data/VLA/datasets/OpenArm_O6_PourWater_Sim_Dataset_0519_lerobotv21 nohup torchrun --standalone --nproc-per-node 1 scripts/train.py --config /data/VLA/tingying/IsaacLab-GR00T/engines/vla/fluxvla_openarm/configs/gr00tn17_openarm_o6_pourwater.py --work-dir /data/VLA/tingying/IsaacLab-GR00T/artifacts/checkpoints/fluxvla/gr00t_n17/$RUN > /data/VLA/tingying/IsaacLab-GR00T/artifacts/checkpoints/fluxvla/gr00t_n17/$RUN/train.log 2>&1 & echo PID \$!"
```

Expected: `PID <n>`.

- [ ] **Step 2: Verify it really started** (60–120 s later)

```bash
$PEG run "ps -p <PID> -o pid,etime,cmd; tail -5 /data/VLA/tingying/IsaacLab-GR00T/artifacts/checkpoints/fluxvla/gr00t_n17/$RUN/train.log; nvidia-smi --query-gpu=index,utilization.gpu,memory.used --format=csv"
```

Expected: the process is alive, the log shows step/loss lines, and the chosen GPU shows high util. An absent process with no loss lines is a failed launch, not a finished one: read the log tail.

- [ ] **Step 3: Monitor to completion**

Poll every few hours with the Step 2 command. Done when the log reports the final step and `checkpoints/` contains `step-<BASELINE_STEPS>-*.safetensors` (or `latest-checkpoint.safetensors` pointing at it). Record the final loss and wall clock.

---

### Task 10: Download, serve, and closed-loop smoke

Runs in the main checkout on asus-4090, subject to the GPU constraint.

**Files:**
- Modify: `agents/evalbot/harness/configs/fluxvla_gr00t_n17_openarm_o6_pourwater_{clean,rand}.json` (replace `RUN_ID`)

**Interfaces:**
- Produces:
  - `artifacts/checkpoints/fluxvla/gr00t_n17/<RUN>/dataset_statistics.json`
  - `artifacts/checkpoints/fluxvla/gr00t_n17/<RUN>/checkpoints/latest-checkpoint.safetensors` (a real file, not a symlink)

- [ ] **Step 1: Package on Pegasus (inference files only) and download**

```bash
$PEG run "cd /data/VLA/tingying/IsaacLab-GR00T/artifacts/checkpoints/fluxvla/gr00t_n17/$RUN && mkdir -p pkg/checkpoints && cp -L checkpoints/latest-checkpoint.safetensors pkg/checkpoints/ && cp dataset_statistics.json pkg/ && cp *.py *.yaml *.json pkg/ 2>/dev/null; tar -C pkg -cf /data/VLA/tingying/IsaacLab-GR00T/artifacts/checkpoints/fluxvla/gr00t_n17/$RUN.tar . && sha256sum /data/VLA/tingying/IsaacLab-GR00T/artifacts/checkpoints/fluxvla/gr00t_n17/$RUN.tar"
$PEG get /data/VLA/tingying/IsaacLab-GR00T/artifacts/checkpoints/fluxvla/gr00t_n17/$RUN.tar artifacts/checkpoints/fluxvla/gr00t_n17/$RUN.tar
sha256sum artifacts/checkpoints/fluxvla/gr00t_n17/$RUN.tar
mkdir -p artifacts/checkpoints/fluxvla/gr00t_n17/$RUN && tar -C artifacts/checkpoints/fluxvla/gr00t_n17/$RUN -xf artifacts/checkpoints/fluxvla/gr00t_n17/$RUN.tar
```

Expected: both sha256 values match, and the extracted dir has `dataset_statistics.json` and `checkpoints/latest-checkpoint.safetensors`.

- [ ] **Step 2: Point the backend JSONs at the run**

```bash
sed -i "s#RUN_ID#$RUN#" agents/evalbot/harness/configs/fluxvla_gr00t_n17_openarm_o6_pourwater_clean.json agents/evalbot/harness/configs/fluxvla_gr00t_n17_openarm_o6_pourwater_rand.json
```

- [ ] **Step 3: Serve alone and send one real request**

```bash
cd engines/vla/FluxVLA && conda run -n fluxvla python -u -m fluxvla.engines.runners.serving.serve --config $(realpath ../fluxvla_openarm/configs/gr00tn17_openarm_o6_pourwater.py) --ckpt-path $(realpath ../../../artifacts/checkpoints/fluxvla/gr00t_n17/$RUN/checkpoints/latest-checkpoint.safetensors) --host 127.0.0.1 --port 3333 --dtype bf16 > /tmp/claude-1000/fluxvla_serve.log 2>&1 &
echo $! > /tmp/claude-1000/fluxvla_serve.pid; cd -
sleep 90; grep -m1 "Server is ready" /tmp/claude-1000/fluxvla_serve.log && nvidia-smi --query-gpu=memory.used --format=csv
cd agents/evalbot/harness && ~/miniforge3/envs/env_isaaclab/bin/python - <<'EOF'
import numpy as np
from utils.fluxvla_client_adapter import FluxVLAClientAdapter
a = FluxVLAClientAdapter("127.0.0.1", 3333, task_description="take the mug on the mug mat, and pour water from the bottle into the mug.")
obs = {k: np.zeros((1, 480, 640, 3), np.uint8) for k in ("video.camera_head", "video.camera_wrist_L", "video.camera_wrist_R")}
obs.update({"state.left_arm": np.zeros((1, 7)), "state.right_arm": np.zeros((1, 7)), "state.left_hand": np.zeros((1, 6)), "state.right_hand": np.zeros((1, 6))})
out = a.get_action(obs)
print({k: v.shape for k, v in out.items()}, "latency_ms", a.last_latency_ms, "finite", all(np.isfinite(v).all() for v in out.values()))
EOF
cd -; kill "$(cat /tmp/claude-1000/fluxvla_serve.pid)"
```

Expected: `Server is ready`, then VRAM well under 24 GB, then `{'action.left_arm': (40, 7), ..., 'action.right_hand': (40, 6)} latency_ms <n> finite True`. Confirm the server PID is gone afterwards (`ps -p`).

- [ ] **Step 4: 5-episode closed-loop smoke per tier**

```bash
~/miniforge3/envs/env_isaaclab/bin/python agents/evalbot/harness/run_eval.py --config agents/evalbot/harness/configs/fluxvla_pourwater_eval_config.yaml --target 5
```

Expected: both runs reach `DONE -- success k/5`, with no server errors in `agents/evalbot/var/eval/logs/fluxvla_n17_pourwater_*_server.log`. Watch one saved video in `engines/sim/IsaacLab/output/infer_record/fluxvla_n17_pourwater_clean/`. The arms should move smoothly toward the mug, not jitter or saturate at joint limits. Saturation points at a normalization or key-order bug, so stop and diagnose before Task 11.

- [ ] **Step 5: Stage**

```bash
git add agents/evalbot/harness/configs/fluxvla_gr00t_n17_openarm_o6_pourwater_clean.json agents/evalbot/harness/configs/fluxvla_gr00t_n17_openarm_o6_pourwater_rand.json
```

---

### Task 11: Formal evaluation, report, and Gate A decision

**Files:**
- Report: `var/reports/fluxvla_phase_a_gate_20260924.md` (date = the day it is written)

**Interfaces:**
- Consumes: the Task 7 baseline logs and the Task 10 wiring.
- Produces: Gate A verdict per tier, which decides whether a Phase B (DiT4DiT) plan is written.

- [ ] **Step 1: Run 100 episodes per tier in the background, and verify it started**

```bash
nohup ~/miniforge3/envs/env_isaaclab/bin/python agents/evalbot/harness/run_eval.py --config agents/evalbot/harness/configs/fluxvla_pourwater_eval_config.yaml --target 100 > agents/evalbot/var/eval/logs/fluxvla_phase_a_master.log 2>&1 &
echo $! > /tmp/claude-1000/fluxvla_phase_a.pid
sleep 120; ps -p "$(cat /tmp/claude-1000/fluxvla_phase_a.pid)" && tail -5 agents/evalbot/var/eval/logs/fluxvla_phase_a_master.log
```

`run_eval.py` truncates each run's combined log at start. The 5-episode smoke logs from Task 10 are replaced, which is intended.

- [ ] **Step 2: Build the table and the gate lines**

```bash
cd agents/evalbot/harness && ~/miniforge3/envs/env_isaaclab/bin/python analysis/wilson_table.py --n-expected 100 \
  "Isaac-GR00T N1.7:clean:../var/eval/logs/n17_sim0519_clean_combined_episodes.log" \
  "FluxVLA GR00T N1.7:clean:../var/eval/logs/fluxvla_n17_pourwater_clean_combined_episodes.log" \
; cd -
```

Expected: a 2-row Markdown table, then `Gate A (clean): PASS|FAIL` (clean tier only, user decision 2026-09-25).

- [ ] **Step 3: Write the report**

`var/reports/fluxvla_phase_a_gate_<date>.md` contains:
- The table and gate lines.
- Both arms' recipe side by side (steps, batch, LR, horizon, frozen modules, stats source).
- Training wall clock for each.
- Per-call latency: evalbot's `Inference:` wall-clock lines plus FluxVLA's `Server latency:`.
- Serving VRAM.
- Any deviation from this plan.

If a tier FAILS, list the parity differences still open. Known ones: Isaac-GR00T's shard/episode sampling (`--episode-sampling-rate 0.1`, `--shard-size 2048`) vs FluxVLA's uniform frame sampling, image augmentation implementation, and action-head init. The next step is then a diagnosis, not DiT4DiT.

- [ ] **Step 4: Stage and hand off**

```bash
git add var/reports/fluxvla_phase_a_gate_*.md
```

Tell the user the verdict. On PASS on both tiers, the next step is a Phase B plan (DiT4DiT on the same data, same eval), written against this plan's adapter and overlay.
