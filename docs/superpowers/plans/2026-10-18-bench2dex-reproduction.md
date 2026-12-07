# Bench2Dex 官方 pipeline 重現（G1–G7）Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 在 asus-4090 與 Pegasus H100 上，把 Bench2Dex 官方的「模擬 → replay → RGB＋觸覺 → HDF5 → GR00T N1.5 Tactile Cross 訓練 → checkpoint → 閉環評估」整條管線（任務 `06_fruit_bowl_loading`）重現並逐關驗證（G1–G7）。

**Architecture:** 官方 repo 鎖在 `fd90dcc` 並放在 `engines/sim/b2d/Bench2Dex`，兄弟目錄是官方腳本預期的資料位置（symlink 到 `datasets/bench2dex/`）。我們的程式碼放在 `agents/tactilebot/b2d/`：先寫四個可單元測試的檢查工具（版本記錄、下載驗證、HDF5 audit、觸覺檢查），再由主控 session 依 Gate 順序執行環境建立、下載、模擬、訓練與評估。對官方 source 的任何改動都做成 patch 並附說明。

**Tech Stack:** Python、pytest（`env_gr00t`）、h5py、numpy、huggingface_hub；`env_b2d`（Isaac Sim 5.1.0 / Isaac Lab v2.3.2 / torch 2.7.0+cu128）；官方 `GR00T_n15_Tactile_Cross`（Python 3.10 環境）。

**Spec:** `docs/superpowers/specs/2026-10-18-bench2dex-reproduction-design.md`

## Global Constraints

- **永遠不要 `git commit`**（使用者自己審閱後提交）。每個任務結束只做 `git status` 確認變更範圍，ledger 記錄「working tree，未提交」。
- 說明文字、報告用繁體中文；程式碼、路徑、識別字用英文。
- 基準 commit：`fd90dcc625b66c2e535a8b25bcf75bc81c7b080d`；任務 `06_fruit_bowl_loading`，機器人 `multi_ur5_rh56dfx_with_flange`。
- **不修改官方 source 的受追蹤檔案**，除非是本機路徑、環境或重現必需的問題；每個改動寫成 `agents/tactilebot/b2d/patches/NNNN-*.patch` 並附說明（原本做什麼、問題、改哪個檔案與函式、為什麼、input／output shape、是否改變官方 architecture、是否影響 checkpoint 相容、訓練與推論是否都要同步修改）。只要有任何一項不是「不改架構、不影響 checkpoint 相容」，先停下來問使用者。
- 正式訓練的 base 必須是 `nvidia/GR00T-N1.5-3B`；**不使用** `setup_env.sh` 預設下載的 WaveHand 衍生版。訓練開始必須記錄 `base_model_path`、載入的 config、model type、checkpoint path。
- 第一版 tactile head 使用官方預設：`post_dit`、grid 2、dropout 0.3；不加 auxiliary loss，不改 action representation 或 horizon，不重構 data pipeline。
- 官方 README 的 conda 環境名 `env_isaaclab` 與我們現有的同名：**新環境一律叫 `env_b2d`**，不動現有環境。
- 長時間工作只用追蹤的 `run_in_background`（不用 `nohup &`），啟動後驗證確實在跑；不用 `pkill -f`／`pgrep -f` 搭配出現在自己指令列上的樣式（用 `[x]` 括號技巧或 PID／process group）。
- **串接多個步驟的腳本必須在任何警告或非零結束碼時停止，不能自動往下。**
- 下載前檢查剩餘空間（低於 100 GB 停止並回報）；下載後深度驗證（HDF5 與 safetensors 逐檔開啟）。
- 模擬在 asus-4090 上開視窗（`DISPLAY=:0`、`headless: false`）；H100 上 headless；4090 最多同時 2 個 GPU 工作。
- G 的失敗：停止，保留完整 log，回報證據，不用猜測式反覆重試。
- Pegasus 沒有 SSH，只能透過 `agents/tools/common/pegasus.py`（Jupyter 通道，密碼不進 repo）。
- 測試指令：`cd /home/asus/Gits/IsaacLab-GR00T/agents/tactilebot && conda run -n env_gr00t python -m pytest b2d/tests tests -q`（開始前 `tests/` 已有 150 個測試通過；`b2d/tests` 是本計畫新增）。
- Task 1–4 由 subagent 寫程式；Task 5–12 是操作任務，由**主控 session** 執行與監看。

## Review Focus

1. **靜默用錯 base model**：`setup_env.sh` 預設下載 WaveHand 衍生版，而且 `deploy_policy.yml` 第 21 行是作者機器路徑。→ Task 2 的 `verify_base_model` 測試釘住（路徑含 wavehand 時 raise），Task 9 在訓練開始時記錄實際載入的 config。
2. **觸覺「無接觸」的編碼被假設錯**：`b2d_tactile.contact_fraction` 假設「無接觸時距離 ≥ `d_max`」。→ Task 4 測試釘住假設；Task 8 先用官方 replay 檔實測驗證這個假設，不符就停下來。
3. **`homing_start_sim_step` 的語意**：截斷點是第一個 `time/sim_step >= marker` 的 frame（該 frame 與其後都排除）。→ Task 3 測試釘住（含 marker 之後沒有任何 frame 的情況）。
4. **單一 episode replay 會被整個資料夾覆蓋**：`batch_replay.py` 處理 `--origin-dir` 裡所有檔案。→ Task 7 先建立只含一個 symlink 的暫存資料夾。
5. **自動串接在警告下繼續跑**（OpenViTac 硬度教訓）：所有操作任務的步驟都是逐步、逐 Gate 執行，沒有一個 script 同時串接下載、環境、訓練。

---

## File Structure

| 檔案 | 責任 |
|---|---|
| `agents/tactilebot/b2d/conftest.py` | 讓 `b2d/harness` 與 `tactilebot/harness` 都在 `sys.path` 上 |
| `agents/tactilebot/b2d/harness/b2d_manifest.py`（新） | Phase 0 版本記錄 |
| `agents/tactilebot/b2d/harness/b2d_fetch.py`（新） | 選擇性下載、磁碟檢查、深度驗證、base model 驗證 |
| `agents/tactilebot/b2d/harness/b2d_audit.py`（新） | HDF5 契約 audit、`homing_start_sim_step` 截斷長度 |
| `agents/tactilebot/b2d/harness/b2d_tactile.py`（新） | 觸覺接觸統計、heatmap、與官方檔比對、對齊用的並排圖 |
| `agents/tactilebot/b2d/tests/test_b2d_*.py`（新） | 對應測試 |
| `agents/tactilebot/b2d/README.md`（新，Task 12 完成） | 每個 Gate 可直接複製的指令 |
| `agents/tactilebot/b2d/patches/`（新） | 對官方 source 的 patch 與說明 |
| `workspace.yaml`（改） | 新增 `b2d`、`b2dbot` |

---

### Task 1: 骨架、workspace key 與版本記錄

**Files:**
- Create: `agents/tactilebot/b2d/conftest.py`、`agents/tactilebot/b2d/harness/b2d_manifest.py`
- Modify: `workspace.yaml`
- Test: `agents/tactilebot/b2d/tests/test_b2d_manifest.py`

**Interfaces:**
- Consumes: `paths.resolve(key)`（`agents/tactilebot/harness/paths.py`）。
- Produces：
  - `b2d_manifest.collect(run, b2d_repo: Path, conda_env: str) -> dict`：`run(argv: list[str]) -> str` 回傳 stdout，失敗時 raise；任何單一欄位失敗時該欄位值為 `"unavailable: <錯誤>"`，不中斷。
  - 回傳的鍵：`bench2dex_commit`、`bench2dex_branch`、`bench2dex_dirty`（bool，`git status --porcelain` 非空）、`python`、`isaacsim`、`isaaclab`、`torch`、`cuda`、`numpy`、`gpu`。
  - CLI：`python b2d_manifest.py --conda-env env_b2d --out var/b2d_manifest.json`。

- [ ] **Step 1: 建立 `conftest.py` 並寫失敗測試**

```python
# agents/tactilebot/b2d/conftest.py
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "harness"))
sys.path.insert(0, str(HERE.parent / "harness"))
```

```python
# agents/tactilebot/b2d/tests/test_b2d_manifest.py
import json
from pathlib import Path

import b2d_manifest as M


def fake_run(argv):
    joined = " ".join(argv)
    if "rev-parse HEAD" in joined:
        return "fd90dcc625b66c2e535a8b25bcf75bc81c7b080d"
    if "--abbrev-ref" in joined:
        return "main"
    if "status --porcelain" in joined:
        return ""
    if "nvidia-smi" in joined:
        return "NVIDIA GeForce RTX 4090, 24564 MiB, 580.178.04"
    if "conda" in joined:
        return json.dumps({"python": "3.11.9", "isaacsim": "5.1.0.0", "isaaclab": "0.54.3",
                           "torch": "2.7.0+cu128", "cuda": "12.8", "numpy": "1.26.4"})
    raise RuntimeError("unexpected " + joined)


def test_collect_fills_all_fields():
    m = M.collect(fake_run, Path("/x/Bench2Dex"), "env_b2d")
    assert m["bench2dex_commit"].startswith("fd90dcc")
    assert m["bench2dex_branch"] == "main" and m["bench2dex_dirty"] is False
    assert m["torch"] == "2.7.0+cu128" and m["isaacsim"] == "5.1.0.0"
    assert "RTX 4090" in m["gpu"]


def test_dirty_tree_is_reported():
    def run(argv):
        if "status --porcelain" in " ".join(argv):
            return " M policy/GR00T_n15_Tactile_Cross/deploy_policy.yml"
        return fake_run(argv)
    assert M.collect(run, Path("/x"), "env_b2d")["bench2dex_dirty"] is True


def test_one_failing_command_does_not_abort_the_rest():
    def run(argv):
        if "nvidia-smi" in " ".join(argv):
            raise RuntimeError("no driver")
        return fake_run(argv)
    m = M.collect(run, Path("/x"), "env_b2d")
    assert m["gpu"].startswith("unavailable:") and m["torch"] == "2.7.0+cu128"


def test_conda_env_failure_marks_all_python_fields_unavailable():
    def run(argv):
        if "conda" in " ".join(argv):
            raise RuntimeError("env missing")
        return fake_run(argv)
    m = M.collect(run, Path("/x"), "env_b2d")
    assert all(m[k].startswith("unavailable:") for k in
               ("python", "isaacsim", "isaaclab", "torch", "cuda", "numpy"))
```

- [ ] **Step 2: 跑測試確認失敗**

Run: `cd /home/asus/Gits/IsaacLab-GR00T/agents/tactilebot && conda run -n env_gr00t python -m pytest b2d/tests/test_b2d_manifest.py -q`
Expected: FAIL（`ModuleNotFoundError: No module named 'b2d_manifest'`）

- [ ] **Step 3: 實作並更新 workspace.yaml**

```python
# agents/tactilebot/b2d/harness/b2d_manifest.py
"""Phase 0: record exactly what the Bench2Dex reference run is built from."""
from __future__ import annotations

import argparse
import json
import subprocess
from pathlib import Path
from typing import Callable

PROBE = (
    "import sys, json, importlib.metadata as m\n"
    "def v(n):\n"
    "    try: return m.version(n)\n"
    "    except Exception as e: return 'unavailable: ' + repr(e)\n"
    "import torch\n"
    "print(json.dumps({'python': sys.version.split()[0], 'isaacsim': v('isaacsim'),"
    " 'isaaclab': v('isaaclab'), 'torch': torch.__version__, 'cuda': str(torch.version.cuda),"
    " 'numpy': v('numpy')}))\n"
)
PY_FIELDS = ("python", "isaacsim", "isaaclab", "torch", "cuda", "numpy")


def _try(run: Callable[[list[str]], str], argv: list[str]) -> str:
    try:
        return run(argv).strip()
    except Exception as exc:  # any failure becomes data, never aborts the manifest
        return f"unavailable: {exc}"


def collect(run: Callable[[list[str]], str], b2d_repo: Path, conda_env: str) -> dict:
    git = ["git", "-C", str(b2d_repo)]
    out: dict = {
        "bench2dex_commit": _try(run, git + ["rev-parse", "HEAD"]),
        "bench2dex_branch": _try(run, git + ["rev-parse", "--abbrev-ref", "HEAD"]),
    }
    status = _try(run, git + ["status", "--porcelain"])
    out["bench2dex_dirty"] = bool(status) and not status.startswith("unavailable:")
    try:
        probed = json.loads(run(["conda", "run", "-n", conda_env, "--no-capture-output", "python", "-c", PROBE]))
        out.update({k: probed.get(k, "unavailable: missing") for k in PY_FIELDS})
    except Exception as exc:
        out.update({k: f"unavailable: {exc}" for k in PY_FIELDS})
    out["gpu"] = _try(run, ["nvidia-smi", "--query-gpu=name,memory.total,driver_version",
                            "--format=csv,noheader"])
    return out


def subprocess_run(argv: list[str]) -> str:
    return subprocess.run(argv, capture_output=True, text=True, check=True).stdout


def main() -> None:
    import paths
    ap = argparse.ArgumentParser()
    ap.add_argument("--conda-env", default="env_b2d")
    ap.add_argument("--out", type=Path, default=paths.resolve("b2dbot") / "var/b2d_manifest.json")
    args = ap.parse_args()
    manifest = collect(subprocess_run, paths.resolve("b2d") / "Bench2Dex", args.conda_env)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(manifest, indent=2) + "\n")
    print(args.out)


if __name__ == "__main__":
    main()
```

在 `workspace.yaml` 的 `openvitac:` 行後面加入：

```
b2d: engines/sim/b2d
b2dbot: agents/tactilebot/b2d
```

- [ ] **Step 4: 跑測試確認通過與全部測試**

Run: `cd /home/asus/Gits/IsaacLab-GR00T/agents/tactilebot && conda run -n env_gr00t python -m pytest b2d/tests tests -q`
Expected: PASS（150 + 4）

- [ ] **Step 5: 確認變更範圍（不提交）**

Run: `cd /home/asus/Gits/IsaacLab-GR00T && git status --short workspace.yaml agents/tactilebot/b2d`

---

### Task 2: 下載驗證與 base model 驗證

**Files:**
- Create: `agents/tactilebot/b2d/harness/b2d_fetch.py`
- Test: `agents/tactilebot/b2d/tests/test_b2d_fetch.py`

**Interfaces:**
- Consumes: `fetch_univtac.check_disk(path: Path, min_free_gb: float)`、`fetch_univtac.download_with_retry(fetch, rel, attempts, wait)`、`validate_h5.find_bad(dir: Path) -> list[tuple[Path, str]]`（皆在 `tactilebot/harness`）。
- Produces：
  - `REPOS: dict[str, tuple[str, str]]`：`{"assets": ("dataset", "Bench2Dex/Assets"), "teleop": ("dataset", "Bench2Dex/teleopdata"), "ckpt": ("model", "Bench2Dex/policy_ckpt"), "base": ("model", "nvidia/GR00T-N1.5-3B")}`
  - `select_files(listing: list[str], patterns: list[str]) -> list[str]`：fnmatch 任一符合，保留原順序。
  - `task_patterns(task: str) -> list[str]`：`dataset/<task>/origin-generalization/*`、`dataset/<task>/replay-generalization/*`。
  - `ckpt_patterns(task_num: str, embodiment: str) -> list[str]`：`<task_num>/<embodiment>/gr00t_n15/*`。
  - `verify_base_model(path: Path) -> dict`：路徑含 `wavehand`（不分大小寫）或缺 `config.json` 或沒有 `*.safetensors` 時 raise；回傳 `{"config": dict, "snapshot": str | None, "matches_author_snapshot": bool | None}`。
  - `AUTHOR_SNAPSHOT = "869830fc749c35f34771aa5209f923ac57e4564e"`
  - `validate_safetensors_dir(dir: Path) -> list[tuple[Path, str]]`：每個 `*.safetensors` 用 `safetensors.safe_open` 開啟並讀第一個與最後一個 tensor，失敗列為 bad。
  - CLI：`python b2d_fetch.py --what assets|teleop|ckpt|base --dest DIR [--task 06_fruit_bowl_loading] [--embodiment multi_ur5_rh56dfx_with_flange] [--min-free-gb 100]`。

- [ ] **Step 1: 寫失敗測試**

```python
# agents/tactilebot/b2d/tests/test_b2d_fetch.py
import json

import pytest

import b2d_fetch as F

LISTING = [
    "dataset/06_fruit_bowl_loading/origin-generalization/episode_000000.hdf5",
    "dataset/06_fruit_bowl_loading/replay-generalization/episode_000000.hdf5",
    "dataset/07_other/origin-generalization/episode_000000.hdf5",
    "dataset/06_fruit_bowl_loading/README.md",
]


def test_select_files_keeps_order_and_only_matching():
    got = F.select_files(LISTING, F.task_patterns("06_fruit_bowl_loading"))
    assert got == LISTING[:2]


def test_ckpt_patterns():
    assert F.ckpt_patterns("06", "multi_ur5_rh56dfx_with_flange") == [
        "06/multi_ur5_rh56dfx_with_flange/gr00t_n15/*"]


def make_model(d, with_weights=True, config=True):
    d.mkdir(parents=True, exist_ok=True)
    if config:
        (d / "config.json").write_text(json.dumps({"model_type": "gr00t_n1_5"}))
    if with_weights:
        (d / "model-00001-of-00002.safetensors").write_bytes(b"x")
    return d


def test_verify_base_model_rejects_wavehand_path(tmp_path):
    """Review focus 1: the setup_env.sh default model must never be used as the formal base."""
    d = make_model(tmp_path / "nv-community" / "GR00T-N1.5-3B-WaveHand")
    with pytest.raises(ValueError, match="(?i)wavehand"):
        F.verify_base_model(d)


def test_verify_base_model_requires_config_and_weights(tmp_path):
    with pytest.raises(ValueError):
        F.verify_base_model(make_model(tmp_path / "a", config=False))
    with pytest.raises(ValueError):
        F.verify_base_model(make_model(tmp_path / "b", with_weights=False))


def test_verify_base_model_reports_author_snapshot(tmp_path):
    same = make_model(tmp_path / "models--nvidia--GR00T-N1.5-3B" / "snapshots" / F.AUTHOR_SNAPSHOT)
    info = F.verify_base_model(same)
    assert info["snapshot"] == F.AUTHOR_SNAPSHOT and info["matches_author_snapshot"] is True
    other = make_model(tmp_path / "models--nvidia--GR00T-N1.5-3B" / "snapshots" / "abc123")
    assert F.verify_base_model(other)["matches_author_snapshot"] is False
    plain = make_model(tmp_path / "plain")
    assert F.verify_base_model(plain)["matches_author_snapshot"] is None


def test_validate_safetensors_dir_flags_truncated_file(tmp_path):
    st = pytest.importorskip("safetensors.numpy")
    import numpy as np
    good = tmp_path / "good.safetensors"
    st.save_file({"a": np.zeros((4, 4), dtype=np.float32), "b": np.ones(3, dtype=np.float32)}, str(good))
    bad = tmp_path / "bad.safetensors"
    bad.write_bytes(good.read_bytes()[:40])
    bad_list = F.validate_safetensors_dir(tmp_path)
    assert [p.name for p, _ in bad_list] == ["bad.safetensors"]
```

- [ ] **Step 2: 跑測試確認失敗**

Run: `cd /home/asus/Gits/IsaacLab-GR00T/agents/tactilebot && conda run -n env_gr00t python -m pytest b2d/tests/test_b2d_fetch.py -q`
Expected: FAIL（`ModuleNotFoundError: No module named 'b2d_fetch'`）

- [ ] **Step 3: 實作**

```python
# agents/tactilebot/b2d/harness/b2d_fetch.py
"""Selective, deeply validated download of the Bench2Dex assets, task data, checkpoints and base model."""
from __future__ import annotations

import argparse
import fnmatch
import json
import os
from pathlib import Path

from fetch_univtac import check_disk, download_with_retry

REPOS = {
    "assets": ("dataset", "Bench2Dex/Assets"),
    "teleop": ("dataset", "Bench2Dex/teleopdata"),
    "ckpt": ("model", "Bench2Dex/policy_ckpt"),
    "base": ("model", "nvidia/GR00T-N1.5-3B"),
}
AUTHOR_SNAPSHOT = "869830fc749c35f34771aa5209f923ac57e4564e"


def select_files(listing: list[str], patterns: list[str]) -> list[str]:
    return [p for p in listing if any(fnmatch.fnmatch(p, pat) for pat in patterns)]


def task_patterns(task: str) -> list[str]:
    return [f"dataset/{task}/origin-generalization/*", f"dataset/{task}/replay-generalization/*"]


def ckpt_patterns(task_num: str, embodiment: str) -> list[str]:
    return [f"{task_num}/{embodiment}/gr00t_n15/*"]


def verify_base_model(path: Path) -> dict:
    path = Path(path)
    if "wavehand" in str(path).lower():
        raise ValueError(f"{path} is the WaveHand-derived checkpoint, not nvidia/GR00T-N1.5-3B")
    config = path / "config.json"
    if not config.is_file():
        raise ValueError(f"{path} has no config.json")
    if not list(path.glob("*.safetensors")):
        raise ValueError(f"{path} has no *.safetensors weights")
    parts = path.parts
    snapshot = parts[parts.index("snapshots") + 1] if "snapshots" in parts[:-1] else None
    return {"config": json.loads(config.read_text()), "snapshot": snapshot,
            "matches_author_snapshot": None if snapshot is None else snapshot == AUTHOR_SNAPSHOT}


def validate_safetensors_dir(directory: Path) -> list[tuple[Path, str]]:
    from safetensors import safe_open
    bad: list[tuple[Path, str]] = []
    for p in sorted(Path(directory).rglob("*.safetensors")):
        try:
            with safe_open(str(p), framework="np") as f:
                keys = list(f.keys())
                if not keys:
                    raise ValueError("no tensors")
                for k in (keys[0], keys[-1]):
                    f.get_tensor(k)
        except Exception as exc:
            bad.append((p, str(exc)[:80]))
    return bad


def main() -> None:
    os.environ.setdefault("HF_HUB_DOWNLOAD_TIMEOUT", "60")
    os.environ.setdefault("HF_HUB_ETAG_TIMEOUT", "60")
    os.environ.setdefault("HF_HUB_DISABLE_XET", "1")     # the xet transport stalled on this network in Phase A
    from huggingface_hub import HfApi, snapshot_download

    ap = argparse.ArgumentParser()
    ap.add_argument("--what", choices=sorted(REPOS), required=True)
    ap.add_argument("--dest", type=Path, required=True)
    ap.add_argument("--task", default="06_fruit_bowl_loading")
    ap.add_argument("--embodiment", default="multi_ur5_rh56dfx_with_flange")
    ap.add_argument("--min-free-gb", type=float, default=100)
    args = ap.parse_args()

    kind, repo = REPOS[args.what]
    check_disk(args.dest, args.min_free_gb)
    if args.what == "assets":
        patterns = ["*"]
    elif args.what == "teleop":
        patterns = task_patterns(args.task)
    elif args.what == "ckpt":
        patterns = ckpt_patterns(args.task.split("_")[0], args.embodiment)
    else:
        patterns = ["*.json", "*.safetensors", "*.md", "*.txt"]
    listing = HfApi().list_repo_files(repo, repo_type=kind)
    wanted = select_files(listing, patterns)
    if not wanted:
        raise SystemExit(f"nothing matches {patterns} in {repo}")
    print(f"{repo}: {len(wanted)} files -> {args.dest}", flush=True)
    download_with_retry(
        lambda _: snapshot_download(repo, repo_type=kind, allow_patterns=patterns,
                                    local_dir=args.dest, max_workers=8),
        repo)
    if args.what == "base":
        print(verify_base_model(args.dest)["matches_author_snapshot"])
    bad = validate_safetensors_dir(args.dest) if args.what in ("ckpt", "base") else []
    if args.what == "teleop":
        from validate_h5 import find_bad
        for sub in ("origin-generalization", "replay-generalization"):
            bad += find_bad(args.dest / "dataset" / args.task / sub)
    print(f"bad files: {bad}")
    raise SystemExit(1 if bad else 0)


if __name__ == "__main__":
    main()
```

- [ ] **Step 4: 跑測試確認通過與全部測試**

Run: `cd /home/asus/Gits/IsaacLab-GR00T/agents/tactilebot && conda run -n env_gr00t python -m pytest b2d/tests tests -q`
Expected: PASS（`safetensors` 套件不存在時，那個測試會被跳過；回報是否跳過）

- [ ] **Step 5: 確認變更範圍（不提交）**

Run: `cd /home/asus/Gits/IsaacLab-GR00T && git status --short agents/tactilebot/b2d`

---

### Task 3: HDF5 契約 audit（G2／G4）

**Files:**
- Create: `agents/tactilebot/b2d/harness/b2d_audit.py`
- Test: `agents/tactilebot/b2d/tests/test_b2d_audit.py`

**Interfaces:**
- Consumes：h5py、numpy。
- Produces：
  - `EpisodeReport`（dataclass）：`path, frames, robot_key, cameras: dict[str,int], tactile_sites: tuple[str,...], tactile_shapes: dict[str, tuple[int,int]]（以 group 為鍵）, d_max_m, resolution_step, homing_step, kept_frames, errors: list[str], warnings: list[str]`，屬性 `ok`（`errors` 為空）。
  - `kept_frames(sim_step, homing_step: int) -> int`：第一個 `sim_step >= homing_step` 的 frame 索引；沒有這樣的 frame 時回傳 `len(sim_step)`。
  - `audit_episode(path: Path) -> EpisodeReport`
  - `audit_dir(directory: Path) -> tuple[list[EpisodeReport], list[str]]`：第二個回傳值是跨 episode 的問題（site_names 順序或 H×W 與第一個 episode 不同、robot_key 不同）。
  - HDF5 路徑慣例（官方 `collector/hdf5_writer.py` 與 `tactile_io.py`）：`time/sim_step`、`meta/robot_key`、`meta/homing_start_sim_step`、`robot/qpos`、`action/commanded`、`cameras/<id>/rgb`、`robot/tactile/meta/{site_names,max_distance_m,resolution_step}`、`robot/tactile/{tacmap,distance_along_normal_m,contact_mask}/<site>`（形狀 `[T,H,W]`，`distance_along_normal_m` 必須是浮點）。
  - CLI：`python b2d_audit.py DIR [DIR …]`，有任何 error 時結束碼為 1。

- [ ] **Step 1: 寫失敗測試**

```python
# agents/tactilebot/b2d/tests/test_b2d_audit.py
import h5py
import numpy as np

import b2d_audit as A


def make_episode(path, T=12, sites=("left_thumb", "right_index"), hw=(4, 5), homing=8, sim_step=None,
                 robot_key="multi_ur5_rh56dfx_with_flange", cams=("cam_stereo_left", "cam_wrist_left"),
                 depth_dtype=np.float32, drop=(), d_max=0.015, qpos_frames=None):
    sim = np.arange(T, dtype=np.int64) * 2 if sim_step is None else np.asarray(sim_step)
    with h5py.File(path, "w") as f:
        f.create_dataset("time/sim_step", data=sim)
        if "robot_key" not in drop:
            f.create_dataset("meta/robot_key", data=np.bytes_(robot_key))
        if homing is not None:
            f.create_dataset("meta/homing_start_sim_step", data=np.int64(homing))
        f.create_dataset("robot/qpos", data=np.zeros((qpos_frames or T, 3), np.float32))
        f.create_dataset("action/commanded", data=np.zeros((T, 3), np.float32))
        for c in cams:
            f.create_dataset(f"cameras/{c}/rgb", data=np.zeros((T, 2, 2, 3), np.uint8))
        f.create_dataset("robot/tactile/meta/site_names", data=np.array([s.encode() for s in sites]))
        f.create_dataset("robot/tactile/meta/max_distance_m", data=np.float64(d_max))
        f.create_dataset("robot/tactile/meta/resolution_step", data=np.int64(1))
        for g, dt in (("tacmap", np.uint8), ("distance_along_normal_m", depth_dtype), ("contact_mask", np.bool_)):
            for s in sites:
                if (g, s) in drop:
                    continue
                f.create_dataset(f"robot/tactile/{g}/{s}", data=np.zeros((T, *hw), dt))
    return path


def test_valid_episode_passes(tmp_path):
    r = A.audit_episode(make_episode(tmp_path / "e.hdf5"))
    assert r.ok, r.errors
    assert r.frames == 12 and r.tactile_sites == ("left_thumb", "right_index")
    assert r.tactile_shapes["distance_along_normal_m"] == (4, 5)
    assert r.homing_step == 8 and r.kept_frames == 4          # sim_step = 0,2,4,6,8,... -> first >= 8 is index 4
    assert r.cameras == {"cam_stereo_left": 12, "cam_wrist_left": 12}


def test_kept_frames_semantics():
    """Review focus 3: the first frame whose sim_step >= marker, and everything after it, is dropped."""
    assert A.kept_frames(np.array([0, 2, 4, 6, 8]), 4) == 2
    assert A.kept_frames(np.array([0, 2, 4, 6, 8]), 5) == 3
    assert A.kept_frames(np.array([0, 2, 4]), 100) == 3          # marker after the last frame: keep all
    assert A.kept_frames(np.array([0, 2, 4]), 0) == 0


def test_missing_marker_and_negative_marker_are_errors(tmp_path):
    r = A.audit_episode(make_episode(tmp_path / "a.hdf5", homing=None))
    assert any("homing_start_sim_step" in e for e in r.errors)
    r = A.audit_episode(make_episode(tmp_path / "b.hdf5", homing=-1))
    assert any("homing_start_sim_step" in e for e in r.errors)


def test_marker_at_first_frame_leaves_nothing_to_train_on(tmp_path):
    r = A.audit_episode(make_episode(tmp_path / "c.hdf5", homing=0))
    assert any("no frames left" in e for e in r.errors)


def test_marker_after_last_frame_is_a_warning(tmp_path):
    r = A.audit_episode(make_episode(tmp_path / "d.hdf5", homing=10_000))
    assert r.ok and any("after the last frame" in w for w in r.warnings)


def test_length_mismatches_are_errors(tmp_path):
    r = A.audit_episode(make_episode(tmp_path / "e.hdf5", qpos_frames=11))
    assert any("robot/qpos" in e for e in r.errors)


def test_tactile_contract_violations(tmp_path):
    r = A.audit_episode(make_episode(tmp_path / "f.hdf5", depth_dtype=np.uint8))
    assert any("floating" in e for e in r.errors)
    r = A.audit_episode(make_episode(tmp_path / "g.hdf5", sites=("a", "a")))
    assert any("unique" in e for e in r.errors)
    r = A.audit_episode(make_episode(tmp_path / "h.hdf5", drop={("contact_mask", "right_index")}))
    assert any("contact_mask" in e and "right_index" in e for e in r.errors)
    r = A.audit_episode(make_episode(tmp_path / "i.hdf5", d_max=0.0))
    assert any("max_distance_m" in e for e in r.errors)


def test_non_monotonic_sim_step_is_error(tmp_path):
    r = A.audit_episode(make_episode(tmp_path / "j.hdf5", sim_step=[0, 2, 1, 6, 8, 10, 12, 14, 16, 18, 20, 22]))
    assert any("non-decreasing" in e for e in r.errors)


def test_audit_dir_flags_cross_episode_differences(tmp_path):
    make_episode(tmp_path / "episode_000000.hdf5")
    make_episode(tmp_path / "episode_000001.hdf5", sites=("right_index", "left_thumb"))
    make_episode(tmp_path / "episode_000002.hdf5", hw=(6, 5))
    reports, cross = A.audit_dir(tmp_path)
    assert len(reports) == 3 and all(r.ok for r in reports)
    assert any("site_names" in c for c in cross) and any("shape" in c for c in cross)
```

- [ ] **Step 2: 跑測試確認失敗**

Run: `cd /home/asus/Gits/IsaacLab-GR00T/agents/tactilebot && conda run -n env_gr00t python -m pytest b2d/tests/test_b2d_audit.py -q`
Expected: FAIL（`ModuleNotFoundError: No module named 'b2d_audit'`）

- [ ] **Step 3: 實作**

```python
# agents/tactilebot/b2d/harness/b2d_audit.py
"""HDF5 contract audit for Bench2Dex episodes (G2/G4). Reads structure and shapes only (cheap)."""
from __future__ import annotations

import sys
from dataclasses import dataclass, field
from pathlib import Path

import h5py
import numpy as np

RAW_DEPTH = "distance_along_normal_m"
TACTILE_GROUPS = ("tacmap", RAW_DEPTH, "contact_mask")


@dataclass
class EpisodeReport:
    path: str
    frames: int = 0
    robot_key: str = ""
    cameras: dict[str, int] = field(default_factory=dict)
    tactile_sites: tuple[str, ...] = ()
    tactile_shapes: dict[str, tuple[int, int]] = field(default_factory=dict)
    d_max_m: float | None = None
    resolution_step: int | None = None
    homing_step: int | None = None
    kept_frames: int | None = None
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.errors


def _text(value) -> str:
    if isinstance(value, np.ndarray) and value.shape == ():
        value = value.item()
    return value.decode("utf-8") if isinstance(value, bytes) else str(value)


def kept_frames(sim_step, homing_step: int) -> int:
    """Frames kept for training: those before the first frame with sim_step >= the homing marker."""
    idx = np.flatnonzero(np.asarray(sim_step) >= homing_step)
    return int(idx[0]) if idx.size else int(len(sim_step))


def _audit_tactile(f: h5py.File, rep: EpisodeReport, T: int) -> None:
    names_ds = f.get("robot/tactile/meta/site_names")
    if names_ds is None:
        rep.errors.append("missing robot/tactile/meta/site_names")
        return
    names = tuple(_text(v) for v in names_ds[:])
    if not names or len(set(names)) != len(names):
        rep.errors.append(f"tactile site_names must be non-empty and unique, got {names}")
        return
    rep.tactile_sites = names
    d_max = f.get("robot/tactile/meta/max_distance_m")
    if d_max is not None:
        val = float(np.asarray(d_max[()]).item())
        if not np.isfinite(val) or val <= 0:
            rep.errors.append(f"robot/tactile/meta/max_distance_m must be finite and positive, got {val}")
        rep.d_max_m = val
    step = f.get("robot/tactile/meta/resolution_step")
    if step is not None:
        rep.resolution_step = int(np.asarray(step[()]).item())
        if rep.resolution_step <= 0:
            rep.errors.append("robot/tactile/meta/resolution_step must be positive")
    for group in TACTILE_GROUPS:
        g = f.get(f"robot/tactile/{group}")
        if g is None:
            rep.errors.append(f"missing robot/tactile/{group}")
            continue
        shapes = set()
        for site in names:
            ds = g.get(site)
            if ds is None:
                rep.errors.append(f"robot/tactile/{group} has no site {site}")
                continue
            if ds.ndim != 3:
                rep.errors.append(f"robot/tactile/{group}/{site} must be [T,H,W], got {ds.shape}")
                continue
            if ds.shape[0] != T:
                rep.errors.append(f"robot/tactile/{group}/{site} has {ds.shape[0]} frames, expected {T}")
            if group == RAW_DEPTH and not np.issubdtype(ds.dtype, np.floating):
                rep.errors.append(f"robot/tactile/{group}/{site} must be floating point, got {ds.dtype}")
            shapes.add((int(ds.shape[1]), int(ds.shape[2])))
        if len(shapes) > 1:
            rep.errors.append(f"robot/tactile/{group}: H×W differs between sites: {sorted(shapes)}")
        elif shapes:
            rep.tactile_shapes[group] = next(iter(shapes))
    if len(set(rep.tactile_shapes.values())) > 1:
        rep.warnings.append(f"tactile groups have different H×W: {rep.tactile_shapes}")


def audit_episode(path: Path) -> EpisodeReport:
    rep = EpisodeReport(path=str(path))
    with h5py.File(path, "r") as f:
        sim_ds = f.get("time/sim_step")
        if sim_ds is None:
            rep.errors.append("missing time/sim_step")
            return rep
        sim = sim_ds[:]
        T = rep.frames = int(len(sim))
        if np.any(np.diff(sim) < 0):
            rep.errors.append("time/sim_step is not non-decreasing")
        rk = f.get("meta/robot_key")
        if rk is None:
            rep.errors.append("missing meta/robot_key")
        else:
            rep.robot_key = _text(rk[()])
        for key in ("robot/qpos", "action/commanded"):
            ds = f.get(key)
            if ds is None:
                rep.errors.append(f"missing {key}")
            elif ds.shape[0] != T:
                rep.errors.append(f"{key} has {ds.shape[0]} frames, expected {T}")
        cams = f.get("cameras")
        if cams is not None:
            for cid in cams:
                rgb = cams[cid].get("rgb")
                if rgb is None:
                    continue
                rep.cameras[cid] = int(rgb.shape[0])
                if rgb.shape[0] != T:
                    rep.errors.append(f"cameras/{cid}/rgb has {rgb.shape[0]} frames, expected {T}")
        _audit_tactile(f, rep, T)
        marker = f.get("meta/homing_start_sim_step")
        if marker is None:
            rep.errors.append("missing meta/homing_start_sim_step")
        else:
            rep.homing_step = int(np.asarray(marker[()]).item())
            if rep.homing_step < 0:
                rep.errors.append(f"meta/homing_start_sim_step must be >= 0, got {rep.homing_step}")
            else:
                rep.kept_frames = kept_frames(sim, rep.homing_step)
                if rep.kept_frames == 0:
                    rep.errors.append("no frames left after homing truncation")
                elif rep.kept_frames == T and T > 0 and rep.homing_step > int(sim[-1]):
                    rep.warnings.append("homing_start_sim_step is after the last frame; nothing is truncated")
    return rep


def audit_dir(directory: Path) -> tuple[list[EpisodeReport], list[str]]:
    reports = [audit_episode(p) for p in sorted(Path(directory).glob("episode_*.hdf5"))]
    cross: list[str] = []
    if reports:
        ref = reports[0]
        for r in reports[1:]:
            name = Path(r.path).name
            if r.tactile_sites != ref.tactile_sites:
                cross.append(f"{name}: tactile site_names {r.tactile_sites} differ from {ref.tactile_sites}")
            if r.tactile_shapes != ref.tactile_shapes:
                cross.append(f"{name}: tactile shape {r.tactile_shapes} differs from {ref.tactile_shapes}")
            if r.robot_key != ref.robot_key:
                cross.append(f"{name}: robot_key {r.robot_key!r} differs from {ref.robot_key!r}")
    return reports, cross


if __name__ == "__main__":
    status = 0
    for d in sys.argv[1:]:
        reports, cross = audit_dir(Path(d))
        bad = [r for r in reports if not r.ok]
        print(f"{d}: {len(reports)} episodes, {len(bad)} with errors, {len(cross)} cross-episode issues")
        for r in bad[:5]:
            print(f"  {Path(r.path).name}: {r.errors[:3]}")
        for c in cross[:5]:
            print(f"  {c}")
        status |= bool(bad or cross)
    sys.exit(status)
```

- [ ] **Step 4: 跑測試確認通過與全部測試**

Run: `cd /home/asus/Gits/IsaacLab-GR00T/agents/tactilebot && conda run -n env_gr00t python -m pytest b2d/tests tests -q`
Expected: PASS

- [ ] **Step 5: 確認變更範圍（不提交）**

Run: `cd /home/asus/Gits/IsaacLab-GR00T && git status --short agents/tactilebot/b2d`

---

### Task 4: 觸覺檢查工具（G3）

**Files:**
- Create: `agents/tactilebot/b2d/harness/b2d_tactile.py`
- Test: `agents/tactilebot/b2d/tests/test_b2d_tactile.py`

**Interfaces:**
- Consumes：numpy；`cv2` 只在寫圖時 lazy import。
- Produces：
  - `contact_fraction(depth: ndarray[T,H,W], d_max: float, tol: float = 1e-3) -> ndarray[T]`：每個 frame 中距離小於 `d_max*(1-tol)` 的像素比例（假設無接觸時距離 ≥ `d_max`）。
  - `contact_intervals(frac, on: float = 0.002, off: float = 0.0005) -> list[tuple[int,int]]`：有遲滯的接觸區間，`end` 不含。
  - `check_contact_pattern(frac, require_release: bool = False, on: float = 0.002) -> list[str]`：回傳問題清單（第一個 frame 已有接觸、完全沒有接觸事件、`require_release` 時最後一個 frame 仍在接觸）。
  - `contact_centroid(depth, d_max) -> ndarray[T,2]`：以 `d_max - depth` 為權重的接觸質心 `(row, col)`；沒有接觸的 frame 為 NaN。
  - `compare_reference(ours, ref, d_max) -> dict`：`same_shape`、`frames`（取兩者較短）、`contact_agreement`（兩邊「有無接觸」一致的 frame 比例）、`max_abs_diff`、`median_abs_diff`。
  - `save_heatmap(frame: ndarray[H,W], d_max, path: Path)`、`alignment_strip(rgb, depth, d_max, indices, path)`：寫 PNG。

- [ ] **Step 1: 寫失敗測試**

```python
# agents/tactilebot/b2d/tests/test_b2d_tactile.py
import numpy as np

import b2d_tactile as T

D = 0.015


def depth_with_contact(frames=10, hw=(8, 8), on=(3, 7), patch=(slice(2, 5), slice(2, 5)), dist=0.004):
    d = np.full((frames, *hw), D, dtype=np.float32)          # no contact saturates at d_max
    d[on[0]:on[1], patch[0], patch[1]] = dist
    return d


def test_contact_fraction_is_zero_without_contact_and_counts_patch():
    """Review focus 2: the assumption 'no contact == distance >= d_max' is pinned here."""
    f = T.contact_fraction(depth_with_contact(), D)
    assert f[0] == 0 and f[9] == 0
    assert np.isclose(f[4], 9 / 64)
    assert T.contact_fraction(np.full((2, 4, 4), D * 3, np.float32), D).max() == 0     # beyond d_max: still none


def test_intervals_have_hysteresis():
    frac = np.array([0, 0, 0.01, 0.01, 0.001, 0.01, 0, 0])      # a dip to 0.001 stays inside (>= off)
    assert T.contact_intervals(frac) == [(2, 6)]
    assert T.contact_intervals(np.zeros(5)) == []
    assert T.contact_intervals(np.array([0, 0.01, 0.01])) == [(1, 3)]


def test_pattern_problems():
    ok = T.contact_fraction(depth_with_contact(), D)
    assert T.check_contact_pattern(ok) == []
    assert T.check_contact_pattern(np.zeros(6)) == ["no contact event found"]
    started = np.array([0.02, 0.02, 0.0])
    assert any("first frame" in p for p in T.check_contact_pattern(started))
    holding = T.contact_fraction(depth_with_contact(on=(3, 10)), D)
    assert T.check_contact_pattern(holding) == []
    assert any("not released" in p for p in T.check_contact_pattern(holding, require_release=True))


def test_centroid_follows_the_patch_and_is_nan_without_contact():
    d = depth_with_contact(on=(3, 7))
    c = T.contact_centroid(d, D)
    assert np.isnan(c[0]).all() and np.allclose(c[4], [3.0, 3.0])
    moved = d.copy()
    moved[5:7] = D
    moved[5:7, 4:7, 4:7] = 0.004
    assert np.allclose(T.contact_centroid(moved, D)[5], [5.0, 5.0])


def test_compare_reference_detects_agreement_and_differences():
    a = depth_with_contact()
    same = T.compare_reference(a, a.copy(), D)
    assert same["same_shape"] and same["contact_agreement"] == 1.0 and same["max_abs_diff"] == 0.0
    shifted = depth_with_contact(on=(5, 9))
    diff = T.compare_reference(a, shifted, D)
    assert diff["contact_agreement"] < 1.0
    short = T.compare_reference(a, a[:6], D)
    assert short["same_shape"] is False and short["frames"] == 6


def test_images_are_written(tmp_path):
    cv2 = __import__("pytest").importorskip("cv2")
    d = depth_with_contact()
    T.save_heatmap(d[4], D, tmp_path / "h.png")
    rgb = np.zeros((10, 16, 16, 3), np.uint8)
    T.alignment_strip(rgb, d, D, [0, 4, 8], tmp_path / "strip.png")
    assert cv2.imread(str(tmp_path / "h.png")) is not None
    assert cv2.imread(str(tmp_path / "strip.png")).shape[1] >= 3 * 16
```

- [ ] **Step 2: 跑測試確認失敗**

Run: `cd /home/asus/Gits/IsaacLab-GR00T/agents/tactilebot && conda run -n env_gr00t python -m pytest b2d/tests/test_b2d_tactile.py -q`
Expected: FAIL（`ModuleNotFoundError: No module named 'b2d_tactile'`）

- [ ] **Step 3: 實作**

```python
# agents/tactilebot/b2d/harness/b2d_tactile.py
"""Tactile sanity tools for G3. Assumption (verified against the official replay data in Task 8):
a pixel without contact reads a distance >= d_max (GR00T normalises clip(depth, 0, d_max) / d_max)."""
from __future__ import annotations

from pathlib import Path

import numpy as np


def contact_fraction(depth: np.ndarray, d_max: float, tol: float = 1e-3) -> np.ndarray:
    d = np.asarray(depth, dtype=np.float64)
    return (d < d_max * (1.0 - tol)).reshape(d.shape[0], -1).mean(axis=1)


def contact_intervals(frac, on: float = 0.002, off: float = 0.0005) -> list[tuple[int, int]]:
    out: list[tuple[int, int]] = []
    inside, start = False, 0
    for i, v in enumerate(frac):
        if not inside and v >= on:
            inside, start = True, i
        elif inside and v < off:
            inside = False
            out.append((start, i))
    if inside:
        out.append((start, len(frac)))
    return out


def check_contact_pattern(frac, require_release: bool = False, on: float = 0.002) -> list[str]:
    frac = np.asarray(frac)
    problems: list[str] = []
    if frac.size and frac[0] >= on:
        problems.append("contact already present in the first frame")
    intervals = contact_intervals(frac, on=on)
    if not intervals:
        problems.append("no contact event found")
    elif require_release and intervals[-1][1] == len(frac):
        problems.append("contact not released by the last frame")
    return problems


def contact_centroid(depth: np.ndarray, d_max: float) -> np.ndarray:
    d = np.asarray(depth, dtype=np.float64)
    w = np.clip(d_max - d, 0.0, None)
    out = np.full((d.shape[0], 2), np.nan)
    rows = np.arange(d.shape[1])[None, :, None]
    cols = np.arange(d.shape[2])[None, None, :]
    total = w.sum(axis=(1, 2))
    has = total > 0
    out[has, 0] = (w * rows).sum(axis=(1, 2))[has] / total[has]
    out[has, 1] = (w * cols).sum(axis=(1, 2))[has] / total[has]
    return out


def compare_reference(ours: np.ndarray, ref: np.ndarray, d_max: float) -> dict:
    n = min(len(ours), len(ref))
    same_shape = ours.shape == ref.shape
    a, b = ours[:n], ref[:n]
    if a.shape[1:] != b.shape[1:]:
        return {"same_shape": False, "frames": n, "contact_agreement": float("nan"),
                "max_abs_diff": float("nan"), "median_abs_diff": float("nan")}
    on_a = contact_fraction(a, d_max) >= 0.002
    on_b = contact_fraction(b, d_max) >= 0.002
    diff = np.abs(a.astype(np.float64) - b.astype(np.float64))
    return {"same_shape": bool(same_shape), "frames": int(n),
            "contact_agreement": float((on_a == on_b).mean()) if n else float("nan"),
            "max_abs_diff": float(diff.max()) if n else float("nan"),
            "median_abs_diff": float(np.median(diff)) if n else float("nan")}


def _heat(frame: np.ndarray, d_max: float) -> np.ndarray:
    import cv2
    strength = 1.0 - np.clip(np.asarray(frame, dtype=np.float64), 0.0, d_max) / d_max      # 1 = touching
    return cv2.applyColorMap((strength * 255).astype(np.uint8), cv2.COLORMAP_JET)


def save_heatmap(frame: np.ndarray, d_max: float, path: Path) -> None:
    import cv2
    path.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(path), cv2.resize(_heat(frame, d_max), None, fx=4, fy=4, interpolation=cv2.INTER_NEAREST))


def alignment_strip(rgb: np.ndarray, depth: np.ndarray, d_max: float, indices: list[int], path: Path) -> None:
    """One column per frame index: the camera image above, the tactile heatmap below."""
    import cv2
    path.parent.mkdir(parents=True, exist_ok=True)
    size = rgb.shape[1], rgb.shape[2]
    cols = []
    for i in indices:
        top = cv2.cvtColor(np.asarray(rgb[i], dtype=np.uint8), cv2.COLOR_RGB2BGR)
        heat = cv2.resize(_heat(depth[i], d_max), (size[1], size[0]), interpolation=cv2.INTER_NEAREST)
        cv2.putText(heat, f"t={i}", (2, 12), cv2.FONT_HERSHEY_SIMPLEX, 0.4, (255, 255, 255), 1)
        cols.append(np.vstack([top, heat]))
    cv2.imwrite(str(path), np.hstack(cols))
```

- [ ] **Step 4: 跑測試確認通過與全部測試**

Run: `cd /home/asus/Gits/IsaacLab-GR00T/agents/tactilebot && conda run -n env_gr00t python -m pytest b2d/tests tests -q`
Expected: PASS（`cv2` 不存在時畫圖那個測試會被跳過；回報是否跳過）

- [ ] **Step 5: 確認變更範圍（不提交）**

Run: `cd /home/asus/Gits/IsaacLab-GR00T && git status --short agents/tactilebot/b2d`

---

### Task 5: Phase 0 與模擬環境（操作任務，4090）

**Files:** 產生 `engines/sim/b2d/`、`datasets/bench2dex/`、`agents/tactilebot/b2d/var/b2d_manifest.json`；建立 conda 環境 `env_b2d`。

**Interfaces:** Consumes Task 1（`b2d_manifest.py`）與 Task 2（`b2d_fetch.py`）。Produces：`engines/sim/b2d/Bench2Dex`（`fd90dcc`，乾淨）、`env_b2d`、資產與任務 06 的資料、版本記錄。

- [ ] **Step 1: clone 並鎖定 commit，記錄 Phase 0**

```bash
mkdir -p /home/asus/Gits/IsaacLab-GR00T/engines/sim/b2d /home/asus/Gits/IsaacLab-GR00T/datasets/bench2dex && cd /home/asus/Gits/IsaacLab-GR00T/engines/sim/b2d && git clone https://github.com/Bench2Dex/Bench2Dex.git Bench2Dex && git -C Bench2Dex checkout fd90dcc625b66c2e535a8b25bcf75bc81c7b080d && git -C Bench2Dex rev-parse HEAD && git -C Bench2Dex status --short | wc -l
```
Expected: 印出 `fd90dcc625b66c2e535a8b25bcf75bc81c7b080d` 與 `0`。如果 clone 失敗（網路）就重試；不要改用別的來源。

- [ ] **Step 2: 檢查磁碟與兄弟目錄 symlink**

```bash
df -h /home/asus/Gits/IsaacLab-GR00T | tail -1 && cd /home/asus/Gits/IsaacLab-GR00T/engines/sim/b2d && mkdir -p ../../../datasets/bench2dex/{dex2bench_dataset,teleopdata,policy_ckpt} .cache/huggingface && for d in dex2bench_dataset teleopdata policy_ckpt; do ln -sfn ../../../datasets/bench2dex/$d $d; done && ls -la
```
Expected: 剩餘空間 > 100 GB；三個 symlink 指向 `datasets/bench2dex/…`。

- [ ] **Step 3: 建立 `env_b2d`（背景工作，可重跑；網路逾時就重跑）**

依官方 README 的指令（Python 3.11、Isaac Sim 5.1.0、torch 2.7.0+cu128、numpy 1.26.4、Flask、h5py）。因為本機網路曾在大型 wheel 下載時逾時，使用 Phase A 的重試設定：

```bash
source ~/miniforge3/etc/profile.d/conda.sh && conda create -n env_b2d python=3.11 -y && conda activate env_b2d && export PIP_DEFAULT_TIMEOUT=120 PIP_RETRIES=10 && python -m pip install --upgrade pip && python -m pip install "isaacsim[all,extscache]==5.1.0" --extra-index-url https://pypi.nvidia.com && python -m pip install torch==2.7.0 torchvision==0.22.0 --index-url https://download.pytorch.org/whl/cu128 && python -m pip install numpy==1.26.4 Flask h5py
```
以追蹤的 `run_in_background` 啟動並驗證在跑。Expected：結束碼 0；`python -c "import isaacsim, torch; print(torch.__version__)"` 印出 `2.7.0+cu128`。

- [ ] **Step 4: 安裝 Isaac Lab v2.3.2（官方做法）**

```bash
cd /home/asus/Gits/IsaacLab-GR00T/engines/sim/b2d && git clone --branch v2.3.2 --depth 1 https://github.com/isaac-sim/IsaacLab.git IsaacLab && source ~/miniforge3/etc/profile.d/conda.sh && conda activate env_b2d && cd IsaacLab/source/isaaclab && python -m pip install -e .
```
Expected：成功；`python -c "import isaaclab; print(isaaclab.__file__)"` 指向 `engines/sim/b2d/IsaacLab/...`。若 `pip check` 有衝突，保留輸出並回報（不要自行降級套件）。

- [ ] **Step 5: 下載資產與任務 06 資料（逐項，每項都深度驗證）**

```bash
cd /home/asus/Gits/IsaacLab-GR00T/agents/tactilebot/b2d/harness && conda run -n env_gr00t --no-capture-output python b2d_fetch.py --what assets --dest ../../../../datasets/bench2dex/dex2bench_dataset
```
Expected：`bad files: []`；資產大小約 19.7 GB。再執行：

```bash
cd /home/asus/Gits/IsaacLab-GR00T/agents/tactilebot/b2d/harness && conda run -n env_gr00t --no-capture-output python b2d_fetch.py --what teleop --task 06_fruit_bowl_loading --dest ../../../../datasets/bench2dex/teleopdata
```
Expected：`teleopdata/dataset/06_fruit_bowl_loading/{origin-generalization,replay-generalization}/` 各 100 個 `episode_*.hdf5`，`bad files: []`。

- [ ] **Step 6: 記錄 Phase 0 版本**

```bash
cd /home/asus/Gits/IsaacLab-GR00T/agents/tactilebot/b2d/harness && conda run -n env_gr00t python b2d_manifest.py --conda-env env_b2d
```
Expected：`var/b2d_manifest.json` 的 `bench2dex_commit` 是 `fd90dcc…`、`bench2dex_dirty` 是 `false`、`torch` 是 `2.7.0+cu128`、`isaacsim` 是 `5.1.0.0`。

- [ ] **Step 7: 記錄 ledger（不提交）**

在 ledger 記下：commit、各套件版本、下載大小與驗證結果。

---

### Task 6: G1 官方模擬環境（操作任務，4090，開視窗）

**Files:** 只產生 log 與截圖：`agents/tactilebot/b2d/var/g1/`。

**Interfaces:** Consumes Task 5。Produces：G1 的 Pass／Fail 證據。

- [ ] **Step 1: 閱讀入口與設定（不改任何東西）**

讀 `engines/sim/b2d/Bench2Dex/main.py` 的啟動流程、`scenes/06_fruit_bowl_loading.yaml`（資產路徑是 `../../dex2bench_dataset/...`，相對於 yaml 所在目錄，所以兄弟目錄結構必須正確）、`robots/active_dof_maps.yml` 中 `multi_ur5_rh56dfx_with_flange` 的條目。把「joint 名稱與順序」、「相機清單」、「場景物件」寫進 ledger。

- [ ] **Step 2: 啟動官方場景，不 train、不開 teleop、不 collect（背景工作，有限步數）**

```bash
cd /home/asus/Gits/IsaacLab-GR00T/engines/sim/b2d/Bench2Dex && mkdir -p ../../../../agents/tactilebot/b2d/var/g1 && source ~/miniforge3/etc/profile.d/conda.sh && conda activate env_b2d && DISPLAY=:0 XAUTHORITY=/run/user/1000/gdm/Xauthority XDG_RUNTIME_DIR=/run/user/1000 XDG_SESSION_TYPE=x11 OMNI_KIT_ACCEPT_EULA=YES PYTHONUNBUFFERED=1 python main.py --task scenes/06_fruit_bowl_loading.yaml --episode-steps 300 --enable_cameras > ../../../../agents/tactilebot/b2d/var/g1/main.log 2>&1
```
（`--enable_cameras` 是 Isaac Lab AppLauncher 的旗標；若 `main.py --help` 顯示的旗標不同，以 `--help` 為準並在 ledger 記錄。）以追蹤的 `run_in_background` 啟動，確認 log 有輸出且 Isaac Sim 視窗出現。

- [ ] **Step 3: 驗證 G1（全部要過）**

1. log 沒有 `missing asset`／`Could not find`／`joint` 不符／`Traceback`／crash。
2. 場景載入了 robot 與三種物件（bowl、banana、apple），相機初始化，physics 跑完 300 步後正常結束。
3. 截一張視窗畫面存到 `var/g1/scene.png`，並把 robot 的 joint 名稱與順序與 `active_dof_maps.yml` 的條目比對。

任一項失敗：停止，保留 `main.log`，回報證據；若屬於「本機路徑或環境」類的問題，依 Global Constraints 寫成 patch 並附說明，不直接改官方檔案。

- [ ] **Step 4: 記錄 ledger**

`G1: PASS／FAIL — <證據路徑>`。

---

### Task 7: G2 replay 1 個官方 episode（操作任務，4090）

**Files:** 產生 `datasets/bench2dex/replay_check/`、`agents/tactilebot/b2d/var/g2/`。

**Interfaces:** Consumes Task 5 與 Task 3（`b2d_audit`）。Produces：我們自己 replay 出來的單一 episode，與官方 replay 檔的比對結果。

- [ ] **Step 1: 建立只含一個 episode 的暫存 origin 資料夾**（Review Focus 4）

```bash
cd /home/asus/Gits/IsaacLab-GR00T/datasets/bench2dex && mkdir -p replay_check/origin replay_check/replay && ln -sfn "$(pwd)/teleopdata/dataset/06_fruit_bowl_loading/origin-generalization/episode_000000.hdf5" replay_check/origin/episode_000000.hdf5 && ls -la replay_check/origin
```
Expected：只有 1 個 symlink（`episode_000000.hdf5`）。

- [ ] **Step 2: 用官方 `batch_replay.py` replay（背景工作，開視窗以便觀察；官方參數）**

```bash
cd /home/asus/Gits/IsaacLab-GR00T/engines/sim/b2d/Bench2Dex && source ~/miniforge3/etc/profile.d/conda.sh && conda activate env_b2d && DISPLAY=:0 XAUTHORITY=/run/user/1000/gdm/Xauthority XDG_RUNTIME_DIR=/run/user/1000 XDG_SESSION_TYPE=x11 OMNI_KIT_ACCEPT_EULA=YES PYTHONUNBUFFERED=1 python tools/replay/batch_replay.py --origin-dir ../../../../datasets/bench2dex/replay_check/origin --replay-dir ../../../../datasets/bench2dex/replay_check/replay --enable-rgb --enable-tactile --gui > ../../../../agents/tactilebot/b2d/var/g2/replay.log 2>&1
```
注意：官方 README 範例還有 `--resample-groups …` 與 `--generalization-split seen`；官方 `replay-generalization` 資料是用哪組旗標產生的，要先從 `batch_replay.py` 的說明與官方 README 確認，並讓 episode 的 generalization 取樣還原自 HDF5（省略 `--resample-groups` 即是還原）。`--enable-depth` 不啟用。以追蹤的 `run_in_background` 啟動並驗證在跑；結束碼非 0 或 log 有 `Traceback` 就停止。

- [ ] **Step 3: 契約 audit 與對照官方檔**

```bash
cd /home/asus/Gits/IsaacLab-GR00T/agents/tactilebot/b2d/harness && conda run -n env_gr00t python b2d_audit.py ../../../../datasets/bench2dex/replay_check/replay ../../../../datasets/bench2dex/teleopdata/dataset/06_fruit_bowl_loading/replay-generalization
```
先把自己 replay 的結果與官方 `replay-generalization/episode_000000.hdf5` 的 audit 摘要並列（frames、cameras、tactile_sites、tactile_shapes、d_max、resolution_step、homing_step、kept_frames）寫進 ledger。官方資料夾整份 audit 若有 error 也要記下來（那是官方資料的問題，不是我們的）。

Pass：我們的 replay 輸出 audit 通過（`errors` 為空）；與官方同一個 episode 的 frames、site_names、shape 一致（frames 差異要能解釋）。

- [ ] **Step 4: 記錄 ledger**

`G2: PASS／FAIL — <證據>`。

---

### Task 8: G3 觸覺正確性與 G4 資料集契約（操作任務，4090）

**Files:** 產生 `agents/tactilebot/b2d/var/g3/`（heatmaps、alignment strips、統計 JSON）、`var/g4/`。

**Interfaces:** Consumes Task 3、4、7。Produces：G3、G4 的 Pass／Fail 證據。

- [ ] **Step 1: 先實測「無接觸」編碼假設**（Review Focus 2）

用官方 replay 檔（不是我們的）看 `robot/tactile/distance_along_normal_m/<site>` 在一個沒有接觸的 frame（例如第 0 個 frame）與一個接觸中的 frame 的數值分布：

```bash
cd /home/asus/Gits/IsaacLab-GR00T/agents/tactilebot/b2d/harness && conda run -n env_gr00t python - <<'EOF'
import h5py, numpy as np, pathlib
p = pathlib.Path("../../../../datasets/bench2dex/teleopdata/dataset/06_fruit_bowl_loading/replay-generalization/episode_000000.hdf5")
with h5py.File(p) as f:
    names = [n.decode() if isinstance(n, bytes) else n for n in f["robot/tactile/meta/site_names"][:]]
    d_max = float(f["robot/tactile/meta/max_distance_m"][()])
    print("d_max", d_max, "sites", len(names))
    for n in names[:3]:
        d = f[f"robot/tactile/distance_along_normal_m/{n}"][:]
        print(n, d.shape, d.dtype, "first-frame min/max", float(d[0].min()), float(d[0].max()),
              "overall min", float(d.min()), "max", float(d.max()))
EOF
```
Expected：第 0 個 frame 的 min 與 max 都 ≥ `d_max`（或等於某個飽和值），整段的最小值小於 `d_max`。**如果無接觸的 frame 不是 ≥ `d_max`（例如是 0、NaN 或 inf），停止並回報**，不要直接套用 `contact_fraction`。

- [ ] **Step 2: 對官方檔與我們的 replay 檔各跑接觸統計**

寫一個小腳本（放在 `agents/tactilebot/b2d/harness/g3_run.py`，不提交以外的位置）：對每個 site 計算 `contact_fraction`、`contact_intervals`、`check_contact_pattern`、`contact_centroid`，輸出 JSON 到 `var/g3/<which>_stats.json`；用 `compare_reference(ours, ref, d_max)` 對每個 site 比對我們與官方；用 `save_heatmap` 輸出五種 frame（無接觸、剛接觸、穩定抓取、接觸區域增大、釋放）的 heatmap 到 `var/g3/`。該腳本是操作腳本，不需要單元測試，但需要 `python -m pyflakes`（或 `python -m py_compile`）通過。

- [ ] **Step 3: 驗證 G3（全部要過）**

1. 無接觸 → `contact_fraction` 接近零；開始接觸 → 出現局部 patch（`contact_centroid` 有值、位置合理）；抓取增強 → 接觸區域合理增大；釋放 → 接觸消失。
2. 不存在：法線方向反了、sensor map 左右顛倒、site 綁錯手指、物體移動後觸覺沒更新、raycast 打到錯的 geometry。做法：用 `alignment_strip` 對幾個接觸事件輸出「相機畫面＋觸覺 heatmap」並排圖，**人工看圖**確認接觸的手指與觸覺 site 對得上；對左右手 site 的接觸時序與影片中對應的手指比對。
3. `compare_reference` 的判讀必須同時看：`same_shape` 與 `frames`（只比較兩者較短的那一段，要記錄兩邊的長度）、`both_ever_contact` 必須為 True（兩個檔案都完全沒有接觸時 `contact_agreement` 也是 1.0，不代表通過）、`contact_agreement` 接近 1.0、`centroid_dist` 小（偵測鏡像或綁錯 site）、`max_abs_diff` 與 `median_abs_diff` 合理（兩個檔案不一定位元相同，因為渲染與物理有非決定性；差異要能解釋）。**G3 的判定不得使用 `allow_nonfinite=True`**（它會讓非有限值從差異統計中消失）。

任一項失敗：停止並回報，不自行調整。

- [ ] **Step 4: G4 契約與時間對齊**

```bash
cd /home/asus/Gits/IsaacLab-GR00T/agents/tactilebot/b2d/harness && conda run -n env_gr00t python b2d_audit.py ../../../../datasets/bench2dex/replay_check/replay ../../../../datasets/bench2dex/teleopdata/dataset/06_fruit_bowl_loading/replay-generalization
```
另外用官方 `policy/GR00T_n15_Tactile_Cross/tactile_io.py` 的 `read_tactile_schema` 對同一批檔案交叉驗證（需要 `PYTHONPATH` 指到 `Bench2Dex`，並在有 h5py 的環境執行）：我們的 audit 通過的檔案，官方函式也必須通過，兩者結論不一致就是我們 audit 的缺陷。

官方 writer 在沒有 homing 時把 `meta/homing_start_sim_step` 寫成 `-1`（官方 loader 視為「保留整段 episode」）；我們的 audit 對 `-1` 只給警告、對 `< -1` 才是 error。`homing.md` 要註明：`kept_frames` 計算全部 frame，官方截斷點只計算 loader 視為有效的 frame，兩者在 `frame_error_count > 0` 時會不同。

G4 Pass：audit 無 error；時間對齊（`frames`、各相機 frame 數、tactile frame 數一致，並由 G3 的並排圖確認接觸事件與影片同時發生）；每個 episode 的 `homing_start_sim_step` 存在且合法，並把「截斷前後長度」整理成表寫進 `var/g4/homing.md`。

- [ ] **Step 5: 記錄 ledger**

`G3: PASS／FAIL`、`G4: PASS／FAIL`，附證據路徑。

---

### Task 9: GR00T N1.5 Tactile Cross 環境與 G5 前置檢查（操作任務）

**Files:** 產生 `patches/0001-*.patch`（路徑類）、`agents/tactilebot/b2d/var/g5/`；conda 環境 `b2d_gr00t`；`engines/sim/b2d/.cache/huggingface` 內的 `nvidia/GR00T-N1.5-3B`。

**Interfaces:** Consumes Task 2、5、8。Produces：可用的訓練環境、base model、通過的 tactile 單元測試與 dataloader smoke（G5 的 1–4 步）。

- [ ] **Step 1: 建立 GR00T 環境（不下載 WaveHand）**

```bash
cd /home/asus/Gits/IsaacLab-GR00T/engines/sim/b2d/Bench2Dex && bash policy/GR00T_n15_Tactile_Cross/setup_env.sh --env-name b2d_gr00t --skip-model-download --no-pip-mirror
```
以追蹤的 `run_in_background` 啟動。Expected：環境建立，無下載模型。重複 pip 逾時就重跑。先讀 `setup_env.sh`（`--help`）確認 `--skip-model-download` 與 `--no-pip-mirror` 在這個 commit 存在；不存在就改用 `--help` 顯示的旗標，並在 ledger 記錄。

- [ ] **Step 2: 取得 `nvidia/GR00T-N1.5-3B` 並驗證**

```bash
cd /home/asus/Gits/IsaacLab-GR00T/agents/tactilebot/b2d/harness && conda run -n env_gr00t --no-capture-output python b2d_fetch.py --what base --dest ../../../../engines/sim/b2d/.cache/GR00T-N1.5-3B
```
Expected：`bad files: []`；`verify_base_model` 印出 `matches_author_snapshot`（本機 snapshot 目錄不是 HF cache 結構時為 `None`，記錄即可）。

- [ ] **Step 3: patch `deploy_policy.yml` 第 21 行附近的 `base_model_path` 與 `train.sh` 的 conda 啟動（機器路徑類改動）**

讀 `policy/GR00T_n15_Tactile_Cross/deploy_policy.yml` 與 `train.sh`。需要改兩處：
1. `deploy_policy.yml` 的 `base_model_path` → 我們的本機 `…/engines/sim/b2d/.cache/GR00T-N1.5-3B`（絕對路徑）。
2. `train.sh` 的 `source ../miniconda3/bin/activate groot` → `source ~/miniforge3/etc/profile.d/conda.sh && conda activate b2d_gr00t`。

用 `git -C engines/sim/b2d/Bench2Dex diff > agents/tactilebot/b2d/patches/0001-local-paths.patch` 產生 patch，並在 `patches/0001-local-paths.md` 寫八項說明（都是「不改 architecture、不影響 checkpoint 相容、訓練與推論只有路徑不同」）。確認 `verify_base_model(新路徑)` 通過、`config.json` 與權重存在、用 `from_pretrained` 能載入（在 `b2d_gr00t` 環境執行官方載入函式，只載入不訓練）。

- [ ] **Step 4: 跑 4 個 tactile 單元測試（全部 PASS 才往下；其他測試一併記錄）**

```bash
cd /home/asus/Gits/IsaacLab-GR00T/engines/sim/b2d/Bench2Dex && source ~/miniforge3/etc/profile.d/conda.sh && conda activate b2d_gr00t && export PYTHONPATH=$PWD/policy/GR00T_n15_Tactile_Cross/src:$PWD && python -m pytest policy/GR00T_n15_Tactile_Cross/tests/test_tactile_io.py policy/GR00T_n15_Tactile_Cross/tests/test_tactile_checkpoint_contract.py policy/GR00T_n15_Tactile_Cross/tests/test_cross_integration_wiring.py policy/GR00T_n15_Tactile_Cross/tests/test_tactile_training_defaults.py -q
```
Expected：全部 PASS。再跑 `policy/GR00T_n15_Tactile_Cross/tests` 其餘測試並記錄結果。失敗時保留輸出並回報，不改測試。

- [ ] **Step 5: tactile preprocessing 與 dataloader 單批 smoke（可在 4090，不需要訓練）**

用官方 dataset／collator（`gr00t_hdf5_dataset.py`、`gr00t_dex2bench_config.py`）對 `replay-generalization` 取一個 batch，print 並 assert：images（相機數、shape）、state 維度、action 維度與 horizon、language、tactile 的 dtype／shape／min／max／site 順序；`tactile == [B,N,1,H,W]`、數值在 [0,1]（`clip(depth,0,d_max)/d_max`，`d_max≈0.015`）。把輸出存到 `var/g5/loader_smoke.txt`。

- [ ] **Step 6: 確認第 1–4 步與 `homing` 檢查可行後才進 H100**

記錄 ledger：`G5 前置：環境、base model（含 matches_author_snapshot）、4 個 tactile 測試、preprocessing 與 loader smoke 結果`。

---

### Task 10: Pegasus 通道與 H100 環境（操作任務）

**Files:** 產生 `agents/tactilebot/b2d/var/pegasus/`。

**Interfaces:** Consumes `agents/tools/common/pegasus.py`（Jupyter 通道）、`agents/evalbot/harness/PEGASUS.md`。Produces：H100 上可用的 GR00T 訓練環境、資料與 base model、渲染測試結果。

- [ ] **Step 1: 讀現有通道說明與工具**

讀 `agents/evalbot/harness/PEGASUS.md` 與 `agents/tools/common/pegasus.py` 的文件，確認上傳大檔案的做法、Pegasus 是否能連外（HF、pip、conda）。不要把任何憑證寫進檔案或 log。

- [ ] **Step 2: 驗證連線與基本資訊**

用 `pegasus.connect()` 執行 `nvidia-smi`、`df -h /data/VLA/tingying`、`python --version`，把結果存到 `var/pegasus/probe.txt`。

- [ ] **Step 3: 決定資料傳輸方式（逐項記錄速度）**

先在 Pegasus 上測它是否能直接連 HF（`curl -I https://huggingface.co`）。能連外就直接在 Pegasus 上下載（用同一個 `b2d_fetch.py` 的 teleop、base 選項，只下載需要的 replay 資料）；不能連外就用通道上傳，先上傳一個小檔測量速度，再估算 17 GB＋7.6 GB 需要多久。如果估算超過 6 小時，改傳資料子集（例如 replay 的前 20 個 episode），並把「子集大小」記為 G5 的偏離（需要使用者確認，因為訓練資料量改變了）。

- [ ] **Step 4: 在 Pegasus 建立 GR00T 訓練環境與 Bench2Dex 目錄**

在 Pegasus 上依官方的 `setup_env.sh --skip-model-download`（Python 3.10 環境）建立環境，並建立與 `engines/sim/b2d` 相同結構的目錄；把 Bench2Dex（含 `patches/0001`）同步過去。確認同樣的 4 個 tactile 單元測試在 Pegasus 上通過。

- [ ] **Step 5: Isaac Sim 5.1 在 H100 的渲染測試（G7 的前置）**

Pegasus 上已有 `env_isaaclab`（Isaac Sim 5.1.0，見 PEGASUS.md）。在它上面執行 Bench2Dex 的 `main.py --task scenes/06_fruit_bowl_loading.yaml --episode-steps 100 --headless --enable_cameras`，存下相機畫面，確認：有影像輸出、沒有 RTX／driver 錯誤、tactile（MultiMesh raycast）有輸出。Bench2Dex 還需要的套件（`Flask`、`h5py` 等）缺什麼就補什麼，並記錄。結果存到 `var/pegasus/render_test.md`。

H100 渲染不通過：停止並回報，G7 改在 4090 上跑（訓練完的 checkpoint 傳回 4090），由使用者決定。

- [ ] **Step 4: 記錄 ledger**

`Pegasus：通道、傳輸方式與速度、環境、4 個測試、渲染測試的結果`。

---

### Task 11: G5 訓練、G6 推論、G7 閉環（操作任務，H100）

**Files:** 產生 `var/g5/`、`var/g6/`、`var/g7/`；checkpoint 在 `policy_ckpt/06/multi_ur5_rh56dfx_with_flange/…`。

**Interfaces:** Consumes Task 9、10。Produces：G5–G7 的證據與我們訓練的 checkpoint。

- [ ] **Step 1: 20–100 步 smoke 訓練（`--steps 50 --save-steps 25 --no-tmux`）**

官方 `train.sh`（已打 patch 0001）：

```bash
bash policy/GR00T_n15_Tactile_Cross/train.sh 06 --gpu 0 --steps 50 --save-steps 25 --tag smoke --no-tmux
```
在 Pegasus 的 `b2d_gr00t` 環境執行，以追蹤的方式啟動並驗證在跑。檢查：訓練開始時 log 有 `base_model_path`、載入的 config、model type、checkpoint path，且是 `nvidia/GR00T-N1.5-3B`（不是 WaveHand）；loss 有限、沒有 NaN；GPU 記憶體；**tactile encoder 與 cross-attention 都有梯度**（需要在不改架構的前提下，用 forward／backward 之後遍歷參數的 `.grad` 檢查，寫成 `var/g5/grad_check.py`，只讀取，不修改 model）；checkpoint 成功存檔。

- [ ] **Step 2: checkpoint reload**

重新啟動 process 載入 smoke checkpoint，確認 tactile config 欄位都被保存且與 dataset 的 schema 一致（`use_tactile`、`tactile_num_sites`、`tactile_site_names`、`tactile_native_height/width`、`tactile_depth_key`、`tactile_depth_unit`、`tactile_d_max_m`、`tactile_resolution_step`、`tactile_fusion_stage`、`tactile_grid_size`、`tactile_dropout_prob`）；用官方 `tactile_io.read_tactile_checkpoint_schema` 與 `read_tactile_schema` 對照。

- [ ] **Step 3: 正式訓練（G5 Pass 條件滿足後，背景工作）**

```bash
bash policy/GR00T_n15_Tactile_Cross/train.sh 06 --gpu 0
```
使用官方預設（lr 1e-4、20,000 步、global batch 64、save 1,000 步、workers 12、seed 42、camera 4cam）。單張 H100 放不下 batch 64 時，先降 batch 做功能驗證，並明確標示「正式重現」需要保持 batch 64（改用 gradient accumulation 或多卡，並向使用者確認）。訓練期間監看 loss 與 grad_norm，出現等比放大（Gotchas 的正回饋）就停止回報。

- [ ] **Step 4: G6 推論時 tactile 真的進入 policy**

用官方 `tactile_eval_client.py`／`deploy_policy.py` 的流程，在推論端 print 或 assert：模擬線上輸出的 `distance_along_normal_m` → normalization → `[N,1,H,W]` → model 輸入；並做對照：把 tactile 換成零，輸出動作有可見的差異（證明它不是被丟掉的）。結果存 `var/g6/`。不得出現「訓練有 tactile、推論只有 RGB＋state」。

- [ ] **Step 5: G7 閉環評估**

渲染測試通過後，用官方 `eval.sh`：

```bash
bash policy/GR00T_n15_Tactile_Cross/eval.sh 06_fruit_bowl_loading <MODEL_PATH> <GPU_ID> 20 100000000 --headless
```
先 2 個 episode 確認流程通，再跑正式的集數（官方預設 20；要有 Wilson 95% CI，集數與 seed 在 ledger 記錄）。對照：同一任務、同一協定用官方非觸覺 `gr00t_n15` checkpoint（`policy_ckpt/06/multi_ur5_rh56dfx_with_flange/gr00t_n15`，需先用 `b2d_fetch.py --what ckpt` 下載並驗證）評估。結果存 `var/g7/`，影片與 log 一併保留。

- [ ] **Step 6: 記錄 ledger**

`G5/G6/G7：PASS／FAIL，成功率與 CI，證據路徑`。

---

### Task 12: README、patch 彙整與最終報告

**Files:**
- Create: `agents/tactilebot/b2d/README.md`、`var/reports/bench2dex_reproduction_<YYYYMMDD>.md`

**Interfaces:** Consumes 所有前面任務的證據。Produces：交付物（spec §10）。

- [ ] **Step 1: 寫 README（繁體中文，每個 Gate 可直接複製的指令）**

內容：目錄結構、環境建立、下載、G1–G7 各自的指令與 Pass 條件、如何跑 b2d 的測試（`pytest b2d/tests`）、patch 清單、已知問題。每個指令一個 `bash` 區塊，不含 `$` 提示符。

- [ ] **Step 2: 彙整最終報告**

`var/reports/bench2dex_reproduction_<日期>.md`：Phase 0 版本記錄、G1–G7 各自的結果與證據（含失敗與偏離）、所有 patch（路徑與八項說明）、官方非觸覺 checkpoint 與我們 Tactile Cross 的成功率對照（含集數與 CI）、之後 OpenArm+O6 與 N1.7 調整時要比對的參考值（觸覺 schema、`d_max`、訓練超參數、loss 曲線摘要）。報告內容只寫資料能支持的結論。

- [ ] **Step 3: 全部測試**

Run: `cd /home/asus/Gits/IsaacLab-GR00T/agents/tactilebot && conda run -n env_gr00t python -m pytest b2d/tests tests -q`
Expected：全部 PASS。

- [ ] **Step 4: 確認變更範圍（不提交）並通知使用者**

Run: `cd /home/asus/Gits/IsaacLab-GR00T && git status --short`
Expected：新增 `agents/tactilebot/b2d/`、`workspace.yaml`（已修改）、spec 與 plan、報告；`engines/sim/b2d/`、`datasets/bench2dex/` 為未追蹤。

---

## 自我檢查

- Spec 覆蓋：§3 位置（Task 1、5）、Phase 0（Task 1、5）、G1（Task 6）、G2（Task 7）、G3／G4（Task 3、4、8）、G5–G7（Task 9–11）、§5 H100（Task 10）、§6 patch 規則（Global Constraints、Task 9）、§7 資料與磁碟（Task 2、5）、§8 執行規範（Global Constraints）、§9 測試（Task 1–4）、§10 交付物（Task 12）。
- 偏離 spec 的地方：G5 的第 1–4 步（環境、base model、單元測試、preprocessing 與 loader smoke）先在 4090 上做，因為它們不需要大算力，可以讓 H100 時間集中在訓練；G5 的 smoke 訓練、正式訓練、G6、G7 仍在 H100。執行者在 ledger 記錄為 Ruling。
- 未驗證的假設（執行時要確認，不能直接當事實）：官方 `batch_replay.py` 的旗標組合與官方 replay 檔的產生方式（Task 7 Step 2）、`setup_env.sh` 的 `--skip-model-download`／`--no-pip-mirror` 旗標（Task 9 Step 1）、`main.py` 的相機旗標（Task 6 Step 2）、觸覺無接觸的編碼（Task 8 Step 1）、Pegasus 能否連外與大檔案傳輸速度（Task 10）。
