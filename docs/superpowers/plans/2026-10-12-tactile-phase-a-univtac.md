# Tactile Phase A（A0–A2）UniVTAC 沙盒 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 在 asus-4090 上建立兩個隔離的 UniVTAC 環境，以 `agents/tactilebot` 驅動 A1a／A1b／A2 實驗，產出 Gate A1 判定報告。

**Architecture:** UniVTAC 本體只以「overlay」接入：一個 policy plugin（`policy/TactileBot` symlink，包裝 ACT 並施加觀測／位姿擾動）、產生的 ACT 訓練設定、checkpoint 與資料的 symlink。所有邏輯（下載、擾動、批次執行、續跑、統計、Gate）都在 `agents/tactilebot/harness`，以純 Python、可單元測試的模組實作；與 Isaac Sim 的唯一接點是以子程序呼叫 UniVTAC 的 `scripts/eval_policy.py`、`policy/ACT/process_data.py`、`policy/ACT/imitate_episodes.py`，並解析其 stdout。

**Tech Stack:** Python 3.11（UniVTAC-isaac51）／3.10（UniVTAC-isaac45）、numpy、PyYAML、huggingface_hub、pytest；UniVTAC（Isaac Sim 5.1 + Isaac Lab 2.3.0 + TacEx/UIPC）。

**Spec:** `docs/superpowers/specs/2026-10-12-tactile-phase-a-univtac-design.md`

## Global Constraints

- 主平台不動：不修改 `env_isaaclab`、`engines/sim/IsaacLab`、驅動（580.178.04）。
- UniVTAC 本體不修改；必要的原始碼改動只能以 patch 檔放在 `agents/tactilebot/patches/` 並記錄在 manifest。
- 環境：`UniVTAC-isaac51`（Py3.11、Isaac Sim 5.1.0、Isaac Lab 2.3.0、torch 2.7.0+cu126、conda CUDA 12.6、GCC 12）；`UniVTAC-isaac45`（Py3.10、Isaac Sim 4.5.0、Isaac Lab 2.1.1）。
- 編譯並行數：`UNIVTAC_BUILD_JOBS=4`（isaac51）；兩個環境同時編譯時 isaac45 用 2。
- 任務：`insert_hole`、`insert_tube`、`lift_can`（負對照）。
- 磁碟：剩餘空間低於 80 GB 時停止下載並回報。
- 評估：asus-4090 上不加 `--headless`，並設 `DISPLAY=:0`、`XAUTHORITY=/run/user/1000/gdm/Xauthority`、`XDG_RUNTIME_DIR=/run/user/1000`、`XDG_SESSION_TYPE=x11`；儲存影片。
- Gate A1 規則：照 spec §7（繼續／暫緩採購／不確定）。
- **不做 git commit**（使用者自行審閱與 commit）。每個任務最後一步改為「列出變更檔案，交給使用者審閱」。
- 背景工作要以記錄的 PID 或 harness 背景任務監看，啟動後先確認程序存在、log 有輸出。

## Review Focus

1. **評估程序中途當掉或被中斷**：重跑同一個實驗時，應從下一個未完成的 seed 繼續，已完成的 episode 不重算、不重複計數。→ Task 5 `test_resume_skips_completed_and_continues_from_next_seed`。
2. **episode 以 exception 結束（`occurred exception`）**：不計入成功或失敗；超過目標數 5% 時停止該組合並回報。→ Task 5 `test_error_budget_stops_run`。
3. **擾動條件在某任務不支援（例如 C3 小間隙）**：必須標成 N/A 並出現在報告，而不是靜默跑成 C0。→ Task 4 `test_unsupported_condition_reported_na`。
4. **Gate 輸入不完整（缺 C1 或缺 lift_can）**：判定應為「不確定」並列出缺項，不能誤判成「繼續」或「暫緩」。→ Task 6 `test_gate_missing_inputs_is_uncertain`。
5. **找不到訓練好的 checkpoint 就開始評估**：應在啟動 Isaac Sim 前就報錯，而不是讓 ACT 載入失敗後浪費數分鐘啟動時間。→ Task 5 `test_eval_requires_checkpoint`。

## 檔案結構

```
agents/tactilebot/
  README.md                         # 所有指令（安裝、下載、實驗、彙整）
  conftest.py                       # 把 harness/ 加入 sys.path
  patches/
    univtac-isaac51-0001-nvcc-version-check.patch   # 已存在
    univtac-isaac45-0001-conda-env-name.patch       # Task 2
  harness/
    paths.py                        # 由 workspace.yaml 解析路徑
    stats.py                        # Wilson CI、Rate、Gate A1
    episodes.py                     # stdout 解析、EpisodeStore、續跑 seed
    perturb.py                      # 條件定義、影像擾動、noise 放寬（純 numpy）
    overlays.py                     # 把 plugin／設定／ckpt／資料接進 UniVTAC
    sweep.py                        # 實驗 YAML → 訓練／評估子程序，續跑
    summarize.py                    # 結果表 + Gate 報告
    fetch_univtac.py                # HF 選擇性下載 + 磁碟檢查
    manifest.py                     # software_manifest.json
    configs/
      a1a.yaml  a1b.yaml  a1b_smoke.yaml  a2.yaml
  univtac_plugin/TactileBot/__init__.py   # UniVTAC policy plugin（包裝 ACT）
  tests/
    test_stats.py test_episodes.py test_perturb.py test_overlays.py
    test_sweep.py test_summarize.py test_fetch.py test_manifest.py
  var/                              # logs、results、deploy、reports（不進 git）
workspace.yaml                      # 新增 univtac、univtac45、tactilebot
```

## 並行執行安排

三條軌道可同時進行，最後在 Task 10–12 會合：

| 軌道 | 任務 | 性質 |
|---|---|---|
| 環境 | Task 1（isaac51，已在背景執行）、Task 2（isaac45） | 背景長時間程序，網路＋編譯 |
| 資料 | Task 3 的下載步驟 | 背景網路下載 |
| 程式 | Task 3 程式部分、Task 4–9 | 純 Python + pytest，不需要 Isaac Sim |

會合點：Task 10（A1a）需要 Task 2、3、7、8；Task 11（A1b）需要 Task 1、3、7、8；Task 12（A2）需要 Task 11。

---

### Task 0: tactilebot 骨架與路徑

**Files:**
- Create: `agents/tactilebot/conftest.py`, `agents/tactilebot/harness/paths.py`, `agents/tactilebot/tests/test_paths.py`
- Modify: `workspace.yaml`（`# --- engines` 區塊與 `# --- agents` 區塊）

**Interfaces:**
- Produces: `paths.repo_root() -> Path`、`paths.resolve(key: str) -> Path`（讀 `workspace.yaml` 的 flat `key: value`）。

- [ ] **Step 1: 寫失敗測試**

```python
# agents/tactilebot/tests/test_paths.py
from pathlib import Path
import paths

def test_repo_root_contains_workspace_yaml():
    assert (paths.repo_root() / "workspace.yaml").is_file()

def test_resolve_univtac_keys():
    assert paths.resolve("univtac") == paths.repo_root() / "engines/sim/UniVTAC"
    assert paths.resolve("univtac45") == paths.repo_root() / "engines/sim/UniVTAC-isaac45"
    assert paths.resolve("tactilebot") == paths.repo_root() / "agents/tactilebot"

def test_resolve_unknown_key_raises():
    import pytest
    with pytest.raises(KeyError):
        paths.resolve("no_such_key")
```

- [ ] **Step 2: 確認失敗**

Run: `cd agents/tactilebot && python -m pytest tests/test_paths.py -v`
Expected: FAIL（`ModuleNotFoundError: paths`）

- [ ] **Step 3: 實作**

```python
# agents/tactilebot/conftest.py
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent / "harness"))
```

```python
# agents/tactilebot/harness/paths.py
"""Resolve workspace paths from the repo-root workspace.yaml (flat key: value)."""
from __future__ import annotations
from functools import lru_cache
from pathlib import Path


def repo_root() -> Path:
    here = Path(__file__).resolve()
    for parent in [here, *here.parents]:
        if (parent / "workspace.yaml").is_file():
            return parent
    raise FileNotFoundError("workspace.yaml not found above " + str(here))


@lru_cache(maxsize=1)
def _entries() -> dict[str, str]:
    out: dict[str, str] = {}
    for raw in (repo_root() / "workspace.yaml").read_text().splitlines():
        line = raw.split("#", 1)[0].strip()
        if ":" in line:
            key, value = line.split(":", 1)
            if value.strip():
                out[key.strip()] = value.strip()
    return out


def resolve(key: str) -> Path:
    entries = _entries()
    if key not in entries:
        raise KeyError(f"workspace.yaml has no key {key!r}")
    return repo_root() / entries[key]
```

在 `workspace.yaml` 加入：

```yaml
# (agents 區塊)
tactilebot: agents/tactilebot
# (engines 區塊，isaaclab 那行之後)
univtac: engines/sim/UniVTAC
univtac45: engines/sim/UniVTAC-isaac45
```

- [ ] **Step 4: 確認通過**

Run: `cd agents/tactilebot && python -m pytest tests/test_paths.py -v`
Expected: 3 passed

- [ ] **Step 5: 列出變更交給使用者審閱**（不 commit）

---

### Task 1: 完成 `UniVTAC-isaac51` 環境並驗收（背景軌道）

**Files:**
- Log: `agents/tactilebot/var/logs/install_isaac51_*_retry2.log`（已在執行）
- Patch（已存在）: `agents/tactilebot/patches/univtac-isaac51-0001-nvcc-version-check.patch`

- [ ] **Step 1: 等安裝背景程序結束**，檢查結尾：

Run: `tr '\r' '\n' < $(ls -t agents/tactilebot/var/logs/install_isaac51_*retry2.log | head -1) | grep -aE '^\[[0-9]/7\]|Error|error:|Killed' | tail`
Expected: 出現 `[7/7]`，沒有 `Error`／`Killed`。若因網路失敗：以同一指令重跑（腳本會沿用環境）。若 `Killed`：改 `UNIVTAC_BUILD_JOBS=2` 重跑。其他錯誤：停止並回報 log。

重跑指令：

```bash
cd engines/sim/UniVTAC && source ~/miniforge3/etc/profile.d/conda.sh && unset CUDA_HOME CUDA_PATH && CONDA_REMOTE_MAX_RETRIES=10 CONDA_REMOTE_READ_TIMEOUT_SECS=180 PIP_DEFAULT_TIMEOUT=120 PIP_RETRIES=10 UNIVTAC_CONDA_ENV=UniVTAC-isaac51 UNIVTAC_CUDA_ARCH=89 UNIVTAC_BUILD_JOBS=4 bash scripts/install.sh > ../../../agents/tactilebot/var/logs/install_isaac51_$(date +%Y%m%d_%H%M%S).log 2>&1
```

- [ ] **Step 2: 靜態檢查**

Run: `cd engines/sim/UniVTAC && source ~/miniforge3/etc/profile.d/conda.sh && conda activate UniVTAC-isaac51 && bash scripts/install.sh --check`
Expected: 檢查全部通過（exit 0）

- [ ] **Step 3: smoke test（開視窗）**

```bash
cd engines/sim/UniVTAC && conda activate UniVTAC-isaac51 && DISPLAY=:0 XAUTHORITY=/run/user/1000/gdm/Xauthority OMNI_KIT_ACCEPT_EULA=YES python scripts/smoke_isaac51.py --backend taxim
```
Expected: 正常結束。若 `smoke_isaac51.py` 不支援非 headless，改加 `--headless` 再跑一次，並在 README 記錄。

- [ ] **Step 4: 收集 1 個示範 episode**

```bash
OMNI_KIT_ACCEPT_EULA=YES python scripts/collect_data.py grasp_classify demo --max_seed 0 --config-overrides collect_settings.episode_num=1
```
Expected: `data/grasp_classify/demo/` 下出現 1 個 `.hdf5`。記下單一 episode 耗時與 `nvidia-smi` 顯示的 GPU 記憶體用量（決定 4090 能否並行 2 個評估）。

- [ ] **Step 5: 列出結果交給使用者審閱**

---

### Task 2: 建立 `UniVTAC-isaac45` 環境（背景軌道，與 Task 1 並行）

**Files:**
- Create: `engines/sim/UniVTAC-isaac45`（`git worktree`，main `0dafa10`）
- Create: `agents/tactilebot/patches/univtac-isaac45-0001-conda-env-name.patch`

- [ ] **Step 1: 建 worktree**

```bash
cd engines/sim/UniVTAC && git worktree add ../UniVTAC-isaac45 0dafa10
```
Expected: `engines/sim/UniVTAC-isaac45/scripts/install.sh` 存在。

- [ ] **Step 2: 檢視 main 版 install.sh 的副作用**

Run: `grep -nE 'CONDA_ENV_NAME=|bashrc|sudo|rm -rf|MAX_JOBS|CUDA_ARCH' engines/sim/UniVTAC-isaac45/scripts/install.sh`
Expected: 看到 `CONDA_ENV_NAME="UniVTAC"`（寫死）與 `source ~/.bashrc`。若出現 `sudo` 或 `rm -rf` 作用在 repo 以外，停止並回報。

- [ ] **Step 3: 以 patch 改環境名稱**

```bash
cd engines/sim/UniVTAC-isaac45 && sed -i 's/^CONDA_ENV_NAME="UniVTAC"$/CONDA_ENV_NAME="${UNIVTAC_CONDA_ENV:-UniVTAC}"/' scripts/install.sh && git diff > ../../../agents/tactilebot/patches/univtac-isaac45-0001-conda-env-name.patch && cat ../../../agents/tactilebot/patches/univtac-isaac45-0001-conda-env-name.patch
```
Expected: patch 只有這一行改動。

- [ ] **Step 4: 背景安裝**（腳本要求先啟用某個 conda 環境；用 base）

```bash
cd engines/sim/UniVTAC-isaac45 && source ~/miniforge3/etc/profile.d/conda.sh && conda activate base && unset CUDA_HOME CUDA_PATH && CONDA_REMOTE_MAX_RETRIES=10 CONDA_REMOTE_READ_TIMEOUT_SECS=180 PIP_DEFAULT_TIMEOUT=120 PIP_RETRIES=10 UNIVTAC_CONDA_ENV=UniVTAC-isaac45 MAX_JOBS=2 TORCH_CUDA_ARCH_LIST=8.9 bash scripts/install.sh > ../../../agents/tactilebot/var/logs/install_isaac45_$(date +%Y%m%d_%H%M%S).log 2>&1
```
用背景任務執行；啟動後確認 `pgrep -af "UniVTAC-isaac45/scripts/install.sh\|conda create --name UniVTAC-isaac45"` 有程序。

- [ ] **Step 5: 驗收**

Run: `conda run -n UniVTAC-isaac45 python -c "import isaacsim, isaaclab, torch; print(torch.__version__, torch.cuda.is_available())"`
Expected: 印出 torch 版本與 `True`。失敗則保留 log 回報。

- [ ] **Step 6: 列出結果交給使用者審閱**

---

### Task 3: HF 選擇性下載（程式 + 背景下載）

**Files:**
- Create: `agents/tactilebot/harness/fetch_univtac.py`, `agents/tactilebot/tests/test_fetch.py`

**Interfaces:**
- Produces: `select_episode_files(paths: list[str], n: int) -> list[str]`、`check_disk(path: Path, min_free_gb: float) -> None`（不足時 raise `RuntimeError`）、CLI `python fetch_univtac.py --tasks ... --episodes 50 --dest datasets/univtac [--checkpoints] [--min-free-gb 80]`。
- 下載後的目錄：`datasets/univtac/isaac51/<task>/hdf5/*.hdf5`、`datasets/univtac/checkpoints/<task>/{univtac,vision_only}/`、`datasets/univtac/checkpoints/encoder.pth`。

- [ ] **Step 1: 寫失敗測試**

```python
# agents/tactilebot/tests/test_fetch.py
from pathlib import Path
import pytest
import fetch_univtac as f

def test_select_first_n_by_numeric_stem():
    paths = ["isaac51/t/hdf5/10.hdf5", "isaac51/t/hdf5/2.hdf5", "isaac51/t/hdf5/1.hdf5",
             "isaac51/t/metadata.json"]
    assert f.select_episode_files(paths, 2) == ["isaac51/t/hdf5/1.hdf5", "isaac51/t/hdf5/2.hdf5"]

def test_select_more_than_available_raises():
    with pytest.raises(ValueError):
        f.select_episode_files(["a/hdf5/1.hdf5"], 2)

def test_check_disk_raises_when_low(monkeypatch, tmp_path):
    monkeypatch.setattr(f.shutil, "disk_usage", lambda p: (0, 0, 10 * 1024**3))
    with pytest.raises(RuntimeError, match="10.0 GB free"):
        f.check_disk(tmp_path, 80)

def test_check_disk_ok(monkeypatch, tmp_path):
    monkeypatch.setattr(f.shutil, "disk_usage", lambda p: (0, 0, 500 * 1024**3))
    f.check_disk(tmp_path, 80)
```

- [ ] **Step 2: 確認失敗**

Run: `cd agents/tactilebot && python -m pytest tests/test_fetch.py -v`
Expected: FAIL（`ModuleNotFoundError: fetch_univtac`）

- [ ] **Step 3: 實作**

```python
# agents/tactilebot/harness/fetch_univtac.py
"""Selective download of the UniVTAC HF dataset (byml/UniVTAC)."""
from __future__ import annotations
import argparse
import shutil
from pathlib import Path

REPO_ID = "byml/UniVTAC"


def select_episode_files(paths: list[str], n: int) -> list[str]:
    eps = [p for p in paths if p.endswith(".hdf5") and "/hdf5/" in p]
    eps.sort(key=lambda p: int(Path(p).stem))
    if n > len(eps):
        raise ValueError(f"requested {n} episodes, only {len(eps)} available")
    return eps[:n]


def check_disk(path: Path, min_free_gb: float) -> None:
    path.mkdir(parents=True, exist_ok=True)
    free_gb = shutil.disk_usage(path)[2] / 1024**3
    if free_gb < min_free_gb:
        raise RuntimeError(f"only {free_gb:.1f} GB free at {path}; need >= {min_free_gb} GB")


def main() -> None:
    from huggingface_hub import HfApi, hf_hub_download

    ap = argparse.ArgumentParser()
    ap.add_argument("--tasks", nargs="+", required=True)
    ap.add_argument("--episodes", type=int, default=50)
    ap.add_argument("--split", default="isaac51")
    ap.add_argument("--dest", type=Path, required=True)
    ap.add_argument("--checkpoints", action="store_true")
    ap.add_argument("--no-data", action="store_true")
    ap.add_argument("--min-free-gb", type=float, default=80)
    args = ap.parse_args()

    api = HfApi()
    files = api.list_repo_files(REPO_ID, repo_type="dataset")
    wanted: list[str] = []
    for task in args.tasks:
        if not args.no_data:
            task_files = [p for p in files if p.startswith(f"{args.split}/{task}/")]
            wanted += select_episode_files(task_files, args.episodes)
            wanted += [p for p in task_files if p.endswith("metadata.json")]
        if args.checkpoints:
            wanted += [p for p in files if p.startswith(f"checkpoints/{task}/")]
    if args.checkpoints:
        wanted.append("checkpoints/encoder.pth")

    for i, rel in enumerate(wanted, 1):
        check_disk(args.dest, args.min_free_gb)
        hf_hub_download(REPO_ID, rel, repo_type="dataset", local_dir=args.dest)
        print(f"[{i}/{len(wanted)}] {rel}", flush=True)


if __name__ == "__main__":
    main()
```

- [ ] **Step 4: 確認通過**

Run: `cd agents/tactilebot && python -m pytest tests/test_fetch.py -v`
Expected: 4 passed

- [ ] **Step 5: 背景下載**（先 checkpoint，再資料；用有 `huggingface_hub` 的環境，例如 `UniVTAC-isaac51` 或 `env_gr00t`）

```bash
cd agents/tactilebot/harness && conda run -n env_gr00t --no-capture-output python fetch_univtac.py --tasks insert_hole insert_tube lift_can --checkpoints --no-data --dest ../../../datasets/univtac > ../var/logs/fetch_ckpt.log 2>&1
cd agents/tactilebot/harness && conda run -n env_gr00t --no-capture-output python fetch_univtac.py --tasks insert_hole insert_tube lift_can --episodes 50 --dest ../../../datasets/univtac > ../var/logs/fetch_isaac51.log 2>&1
```
Expected: checkpoint 約 2.5 GB；資料約 45 GB。中斷時重跑同一指令（`hf_hub_download` 會跳過已完成的檔案）。

- [ ] **Step 6: 列出變更交給使用者審閱**

---

### Task 4: 擾動條件與影像處理（`perturb.py`）

**Files:**
- Create: `agents/tactilebot/harness/perturb.py`, `agents/tactilebot/tests/test_perturb.py`

**Interfaces:**
- Produces:
  - `CONDITIONS: dict[str, dict]`，鍵為 `"C0".."C4"`。
  - `condition_support(condition: str, task: str) -> tuple[bool, str]`（不支援時回傳 `(False, 理由)`）。
  - `occlude(img: np.ndarray, box: tuple[float,float,float,float]) -> np.ndarray`（HWC，box 為 y0,y1,x0,x1 比例，填 0）。
  - `degrade(img: np.ndarray, factor: int) -> np.ndarray`（以 striding 縮小再以 repeat 放大，輸出與輸入同 shape）。
  - `class LatencyBuffer(steps: int)`：`push(x) -> x_delayed`、`reset()`。
  - `widen_noise(vec: list, euler: list, extra_xyz: list[float], extra_euler: list[float]) -> tuple[list, list]`。

- [ ] **Step 1: 寫失敗測試**

```python
# agents/tactilebot/tests/test_perturb.py
import math
import numpy as np
import perturb as P

def test_conditions_defined():
    assert set(P.CONDITIONS) == {"C0", "C1", "C2", "C3", "C4"}
    assert P.CONDITIONS["C0"] == {}

def test_occlude_zeroes_box_only():
    img = np.full((10, 20, 3), 255, np.uint8)
    out = P.occlude(img, (0.0, 0.5, 0.0, 0.5))
    assert out[:5, :10].max() == 0 and out[5:, :].min() == 255 and out[:, 10:].min() == 255
    assert img.min() == 255  # input untouched

def test_degrade_keeps_shape_and_blocks():
    img = np.arange(16, dtype=np.uint8).reshape(4, 4, 1)
    out = P.degrade(img, 2)
    assert out.shape == img.shape
    assert out[0, 0, 0] == out[1, 1, 0] == img[0, 0, 0]

def test_latency_buffer_delays_one_step():
    buf = P.LatencyBuffer(1)
    assert buf.push("a") == "a"   # first frame has no history: repeat it
    assert buf.push("b") == "a"
    assert buf.push("c") == "b"
    buf.reset()
    assert buf.push("d") == "d"

def test_widen_noise_scalar_and_range():
    vec, euler = P.widen_noise([0.02, [0.0, 0.01], 0.0], [0.0, 0.0, 0.1],
                               [0.004, 0.004, 0.0], [0.0, 0.0, math.radians(5)])
    assert vec[0] == 0.024 and vec[1] == [-0.004, 0.014] and vec[2] == 0.0
    assert abs(euler[2] - (0.1 + math.radians(5))) < 1e-12

def test_unsupported_condition_reported_na():
    ok, why = P.condition_support("C3", "insert_hole")
    assert ok is False and "clearance" in why
    assert P.condition_support("C1", "lift_can") == (True, "")
```

- [ ] **Step 2: 確認失敗**

Run: `cd agents/tactilebot && python -m pytest tests/test_perturb.py -v`
Expected: FAIL（`ModuleNotFoundError: perturb`）

- [ ] **Step 3: 實作**

```python
# agents/tactilebot/harness/perturb.py
"""A2 stress conditions. Pure numpy so it can be unit-tested without Isaac Sim."""
from __future__ import annotations
import copy
import math
from collections import deque
import numpy as np

CONDITIONS: dict[str, dict] = {
    "C0": {},
    "C1": {"occlude_box": (0.35, 0.80, 0.30, 0.70)},          # y0, y1, x0, x1 (fractions)
    "C2": {"extra_xyz": [0.004, 0.004, 0.0], "extra_euler": [0.0, 0.0, math.radians(5)]},
    "C3": {"clearance": "min"},
    "C4": {"downscale": 2, "latency_steps": 1},
}

# UniVTAC tasks expose no clearance/tolerance parameter (checked in envs/insert_*.py at d541e55).
_UNSUPPORTED = {"C3": "UniVTAC assets have no clearance parameter; requires new hole/peg assets"}


def condition_support(condition: str, task: str) -> tuple[bool, str]:
    if condition not in CONDITIONS:
        raise KeyError(condition)
    if condition in _UNSUPPORTED:
        return False, _UNSUPPORTED[condition]
    return True, ""


def occlude(img: np.ndarray, box: tuple[float, float, float, float]) -> np.ndarray:
    h, w = img.shape[:2]
    y0, y1, x0, x1 = box
    out = img.copy()
    out[int(y0 * h):int(y1 * h), int(x0 * w):int(x1 * w)] = 0
    return out


def degrade(img: np.ndarray, factor: int) -> np.ndarray:
    small = img[::factor, ::factor]
    big = np.repeat(np.repeat(small, factor, axis=0), factor, axis=1)
    return big[: img.shape[0], : img.shape[1]]


class LatencyBuffer:
    def __init__(self, steps: int):
        self.steps = steps
        self._q: deque = deque()

    def push(self, x):
        self._q.append(x)
        if len(self._q) > self.steps + 1:
            self._q.popleft()
        return self._q[0]

    def reset(self) -> None:
        self._q.clear()


def _widen(axes: list, extra: list[float]) -> list:
    out = copy.deepcopy(list(axes))
    for i, e in enumerate(extra):
        if isinstance(out[i], (list, tuple, np.ndarray)):
            out[i] = [round(out[i][0] - e, 12), round(out[i][1] + e, 12)]
        else:
            out[i] = round(out[i] + e, 12)
    return out


def widen_noise(vec: list, euler: list, extra_xyz: list[float], extra_euler: list[float]):
    return _widen(vec, extra_xyz), _widen(euler, extra_euler)
```

- [ ] **Step 4: 確認通過**

Run: `cd agents/tactilebot && python -m pytest tests/test_perturb.py -v`
Expected: 6 passed

- [ ] **Step 5: 確認 C3 判斷屬實**

Run: `grep -nE "clearance|tolerance|radius|scale" engines/sim/UniVTAC/envs/insert_hole.py engines/sim/UniVTAC/envs/insert_tube.py`
Expected: 沒有可調的間隙參數。若有，改寫 `_UNSUPPORTED` 並為 C3 加實作與測試。

- [ ] **Step 6: 列出變更交給使用者審閱**

---

### Task 5: episode 解析、續跑與 checkpoint 檢查（`episodes.py`）

**Files:**
- Create: `agents/tactilebot/harness/episodes.py`, `agents/tactilebot/tests/test_episodes.py`

**Interfaces:**
- Produces:
  - `@dataclass Episode(seed: int, status: Literal["success","failed","error"], seconds: float | None)`
  - `parse_line(line: str) -> Episode | None`
  - `class EpisodeStore(path: Path)`：`load() -> dict[int, Episode]`、`append(ep: Episode)`、`counts() -> tuple[int, int, int]`（success、valid、error）。
  - `next_seed(store: EpisodeStore, base_seed: int) -> int`
  - `error_budget_exceeded(store, target: int, ratio=0.05) -> bool`
  - `ckpt_path(univtac_root: Path, task: str, task_config: str, ep_num: int, train_config: str) -> Path`（指向 `policy/ACT/act_ckpt/act-<task>/<task_config>-<ep>/<train_config>/policy_last.ckpt`）
  - `require_ckpt(path: Path) -> None`（不存在時 raise `FileNotFoundError`）

- [ ] **Step 1: 寫失敗測試**

```python
# agents/tactilebot/tests/test_episodes.py
from pathlib import Path
import pytest
import episodes as E

OK = "[2026-03-22 10:02:14] [4  ] Seed 1000003 success after 240.99 s."
FAIL = "[2026-03-22 09:51:47] [1  ] Seed 1000000 failed after 301.63 s."
ERR = "[2026-03-22 09:51:47] [2  ] Seed 1000004 occurred exception: boom"

def test_parse_lines():
    assert E.parse_line(OK) == E.Episode(1000003, "success", 240.99)
    assert E.parse_line(FAIL) == E.Episode(1000000, "failed", 301.63)
    assert E.parse_line(ERR) == E.Episode(1000004, "error", None)
    assert E.parse_line("Total 1/4(25.00%) success.") is None

def test_store_counts_exclude_errors(tmp_path):
    s = E.EpisodeStore(tmp_path / "episodes.jsonl")
    for line in (OK, FAIL, ERR):
        s.append(E.parse_line(line))
    assert s.counts() == (1, 2, 1)

def test_resume_skips_completed_and_continues_from_next_seed(tmp_path):
    s = E.EpisodeStore(tmp_path / "episodes.jsonl")
    assert E.next_seed(s, 1000000) == 1000000
    s.append(E.Episode(1000000, "failed", 1.0))
    s.append(E.Episode(1000001, "error", None))
    s.append(E.Episode(1000000, "failed", 1.0))   # duplicate line from a re-run
    s2 = E.EpisodeStore(tmp_path / "episodes.jsonl")  # reload from disk
    assert len(s2.load()) == 2
    assert s2.counts() == (0, 1, 1)
    assert E.next_seed(s2, 1000000) == 1000002

def test_error_budget_stops_run(tmp_path):
    s = E.EpisodeStore(tmp_path / "e.jsonl")
    for i in range(6):
        s.append(E.Episode(i, "error", None))
    assert E.error_budget_exceeded(s, target=100) is True
    assert E.error_budget_exceeded(s, target=200) is False

def test_eval_requires_checkpoint(tmp_path):
    p = E.ckpt_path(tmp_path, "insert_hole", "clean51", 50, "tb_vision_only_head")
    assert p == tmp_path / "policy/ACT/act_ckpt/act-insert_hole/clean51-50/tb_vision_only_head/policy_last.ckpt"
    with pytest.raises(FileNotFoundError):
        E.require_ckpt(p)
```

- [ ] **Step 2: 確認失敗**

Run: `cd agents/tactilebot && python -m pytest tests/test_episodes.py -v`
Expected: FAIL（`ModuleNotFoundError: episodes`）

- [ ] **Step 3: 實作**

```python
# agents/tactilebot/harness/episodes.py
"""Parse UniVTAC eval_policy.py stdout into per-seed episode records (resumable)."""
from __future__ import annotations
import json
import re
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Literal

_DONE = re.compile(r"\]\s*Seed (\d+) (success|failed) after ([\d.]+) s")
_ERR = re.compile(r"\]\s*Seed (\d+) occurred exception")


@dataclass(frozen=True)
class Episode:
    seed: int
    status: Literal["success", "failed", "error"]
    seconds: float | None


def parse_line(line: str) -> Episode | None:
    if m := _DONE.search(line):
        return Episode(int(m.group(1)), m.group(2), float(m.group(3)))
    if m := _ERR.search(line):
        return Episode(int(m.group(1)), "error", None)
    return None


class EpisodeStore:
    def __init__(self, path: Path):
        self.path = Path(path)

    def load(self) -> dict[int, Episode]:
        out: dict[int, Episode] = {}
        if self.path.exists():
            for raw in self.path.read_text().splitlines():
                if raw.strip():
                    ep = Episode(**json.loads(raw))
                    out[ep.seed] = ep
        return out

    def append(self, ep: Episode) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a") as f:
            f.write(json.dumps(asdict(ep)) + "\n")

    def counts(self) -> tuple[int, int, int]:
        eps = self.load().values()
        succ = sum(e.status == "success" for e in eps)
        err = sum(e.status == "error" for e in eps)
        return succ, len(eps) - err, err


def next_seed(store: EpisodeStore, base_seed: int) -> int:
    seeds = store.load().keys()
    return max(seeds) + 1 if seeds else base_seed


def error_budget_exceeded(store: EpisodeStore, target: int, ratio: float = 0.05) -> bool:
    return store.counts()[2] > ratio * target


def ckpt_path(univtac_root: Path, task: str, task_config: str, ep_num: int, train_config: str) -> Path:
    return (Path(univtac_root) / "policy/ACT/act_ckpt" / f"act-{task}"
            / f"{task_config}-{ep_num}" / train_config / "policy_last.ckpt")


def require_ckpt(path: Path) -> None:
    if not Path(path).is_file():
        raise FileNotFoundError(f"checkpoint not found: {path}")
```

- [ ] **Step 4: 確認通過**

Run: `cd agents/tactilebot && python -m pytest tests/test_episodes.py -v`
Expected: 5 passed

- [ ] **Step 5: 確認 ACT 讀取的 checkpoint 檔名**

Run: `grep -nE "policy_last|policy_best|ckpt_setting|\.ckpt" engines/sim/UniVTAC/policy/ACT/act_policy.py engines/sim/UniVTAC/policy/ACT/imitate_episodes.py | head`
Expected: 部署時載入 `policy_last.ckpt`、並讀同目錄的 `dataset_stats.pkl`。若檔名不同，修改 `ckpt_path` 與測試。

- [ ] **Step 6: 列出變更交給使用者審閱**

---

### Task 6: 統計與 Gate A1（`stats.py`）

**Files:**
- Create: `agents/tactilebot/harness/stats.py`, `agents/tactilebot/tests/test_stats.py`

**Interfaces:**
- Produces:
  - `wilson_ci(successes: int, n: int, z: float = 1.96) -> tuple[float, float]`
  - `@dataclass Rate(success: int, n: int)`：`.p`、`.ci`
  - `@dataclass GateResult(decision: Literal["continue","hold","uncertain"], reasons: list[str])`
  - `gate_a1(rates: dict[tuple[str, str, str], Rate], tactile_variant: str, vision_variant: str = "vision_only") -> GateResult`，鍵為 `(task, variant, condition)`。

- [ ] **Step 1: 寫失敗測試**

```python
# agents/tactilebot/tests/test_stats.py
import pytest
import stats as S

def R(s, n=100):
    return S.Rate(s, n)

def test_wilson_known_values():
    lo, hi = S.wilson_ci(50, 100)
    assert lo == pytest.approx(0.4038, abs=1e-3) and hi == pytest.approx(0.5962, abs=1e-3)
    assert S.wilson_ci(0, 0) == (0.0, 1.0)

def _base(**over):
    rates = {
        ("insert_hole", "vision_only", "C0"): R(40), ("insert_hole", "univtac", "C0"): R(50),
        ("insert_hole", "vision_only", "C1"): R(20), ("insert_hole", "univtac", "C1"): R(50),
        ("insert_tube", "vision_only", "C0"): R(40), ("insert_tube", "univtac", "C0"): R(45),
        ("insert_tube", "vision_only", "C1"): R(30), ("insert_tube", "univtac", "C1"): R(33),
        ("lift_can", "vision_only", "C0"): R(60), ("lift_can", "univtac", "C0"): R(62),
    }
    rates.update(over)
    return rates

def test_gate_continue():
    g = S.gate_a1(_base(), "univtac")
    assert g.decision == "continue", g.reasons

def test_gate_hold_when_c1_gaps_small():
    g = S.gate_a1(_base(**{("insert_hole", "univtac", "C1"): R(22)}), "univtac")
    assert g.decision == "hold"

def test_gate_uncertain_when_lift_can_differs():
    g = S.gate_a1(_base(**{("lift_can", "univtac", "C0"): R(80)}), "univtac")
    assert g.decision == "uncertain"

def test_gate_missing_inputs_is_uncertain():
    rates = _base()
    del rates[("lift_can", "univtac", "C0")]
    g = S.gate_a1(rates, "univtac")
    assert g.decision == "uncertain" and any("lift_can" in r for r in g.reasons)
```

- [ ] **Step 2: 確認失敗**

Run: `cd agents/tactilebot && python -m pytest tests/test_stats.py -v`
Expected: FAIL（`ModuleNotFoundError: stats`）

- [ ] **Step 3: 實作**

```python
# agents/tactilebot/harness/stats.py
"""Wilson intervals and the Gate A1 rule from the spec (§7)."""
from __future__ import annotations
import math
from dataclasses import dataclass, field
from typing import Literal

INSERT_TASKS = ("insert_hole", "insert_tube")
NEG_TASK = "lift_can"
STRESS = ("C1", "C2", "C3", "C4")


def wilson_ci(successes: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n == 0:
        return 0.0, 1.0
    p = successes / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return max(0.0, centre - half), min(1.0, centre + half)


@dataclass(frozen=True)
class Rate:
    success: int
    n: int

    @property
    def p(self) -> float:
        return self.success / self.n if self.n else 0.0

    @property
    def ci(self) -> tuple[float, float]:
        return wilson_ci(self.success, self.n)


@dataclass
class GateResult:
    decision: Literal["continue", "hold", "uncertain"]
    reasons: list[str] = field(default_factory=list)


def gate_a1(rates: dict[tuple[str, str, str], Rate], tactile_variant: str,
            vision_variant: str = "vision_only") -> GateResult:
    reasons: list[str] = []

    def pair(task, cond):
        t, v = rates.get((task, tactile_variant, cond)), rates.get((task, vision_variant, cond))
        return (t, v) if t and v else None

    missing = [f"{task}/{cond}" for task in (*INSERT_TASKS, NEG_TASK) for cond in ("C0",)
               if not pair(task, cond)]
    missing += [f"{task}/C1" for task in INSERT_TASKS if not pair(task, "C1")]
    if missing:
        return GateResult("uncertain", [f"missing results: {', '.join(missing)}"])

    neg_t, neg_v = pair(NEG_TASK, "C0")
    neg_ok = abs(neg_t.p - neg_v.p) <= 0.05
    if not neg_ok:
        reasons.append(f"{NEG_TASK} gap {neg_t.p - neg_v.p:+.2f} exceeds ±0.05")

    c1_gaps = [pair(t, "C1")[0].p - pair(t, "C1")[1].p for t in INSERT_TASKS]
    if all(g < 0.05 for g in c1_gaps):
        return GateResult("hold", reasons + [f"C1 gaps {[round(g, 2) for g in c1_gaps]} all < 0.05"])

    for task in INSERT_TASKS:
        t0, v0 = pair(task, "C0")
        base_gap = t0.p - v0.p
        for cond in STRESS:
            pr = pair(task, cond)
            if not pr:
                continue
            t, v = pr
            gap = t.p - v.p
            separated = t.ci[0] > v.ci[1]
            if gap >= 0.15 and separated and gap >= base_gap and neg_ok:
                return GateResult("continue", reasons + [
                    f"{task}/{cond}: gap {gap:+.2f} (C0 {base_gap:+.2f}), CIs separated"])
    return GateResult("uncertain", reasons + ["no stress condition met the continue rule"])
```

- [ ] **Step 4: 確認通過**

Run: `cd agents/tactilebot && python -m pytest tests/test_stats.py -v`
Expected: 5 passed

- [ ] **Step 5: 列出變更交給使用者審閱**

---

### Task 7: 接入 UniVTAC 的 overlay（plugin、ACT 設定、checkpoint、資料）

**Files:**
- Create: `agents/tactilebot/harness/overlays.py`, `agents/tactilebot/univtac_plugin/TactileBot/__init__.py`, `agents/tactilebot/tests/test_overlays.py`

**Interfaces:**
- Consumes: `perturb.CONDITIONS / occlude / degrade / LatencyBuffer / widen_noise`（Task 4）
- Produces:
  - `camera_type(univtac_root: Path, task: str) -> str`（讀 `policy/task_settings.json`，預設 `"head"`）
  - `train_config_name(variant: str, cam_type: str, smoke: bool = False) -> str` → 例如 `tb_univtac_head`、`tb_vision_only_all_smoke`
  - `write_act_config(univtac_root, variant, cam_type, smoke=False) -> Path`（寫入 `policy/ACT/<name>.yml`）
  - `released_train_config(variant: str, cam_type: str) -> str`（`univtac`→`train_config`／`train_config_all`；`vision_only`→`train_config_vision`／`train_config_vision_all`）
  - `install_released_ckpt(univtac_root, src_dir: Path, task, variant, task_config="demo", ep_num=50) -> Path`
  - `link_plugin(univtac_root) -> Path`、`link_raw_data(univtac_root, task, task_config, hdf5_dir) -> Path`、`link_encoder(univtac_root, encoder_pth) -> Path`
  - UniVTAC deploy 設定中由 plugin 讀取的鍵：`policy_name: TactileBot`、`tb_condition: C0..C4`。

- [ ] **Step 1: 寫失敗測試**

```python
# agents/tactilebot/tests/test_overlays.py
import json
from pathlib import Path
import yaml
import overlays as O

BASE = {"state_dim": 8, "chunk_size": 50, "num_steps": 4000, "camera_names": ["cam_high"],
        "tactile_names": ["tac_left", "tac_right"], "lr_tactile_backbone": 1e-5,
        "tactile_ckpt": "encoder/checkpoints/resnet18/20251128-125750/best.pth"}

def fake_root(tmp_path):
    (tmp_path / "policy/ACT").mkdir(parents=True)
    (tmp_path / "policy/ACT/train_config.yml").write_text(yaml.safe_dump(BASE))
    (tmp_path / "policy/task_settings.json").write_text(json.dumps({"lift_can": {"camera_type": "all"}}))
    return tmp_path

def test_camera_type(tmp_path):
    r = fake_root(tmp_path)
    assert O.camera_type(r, "lift_can") == "all" and O.camera_type(r, "insert_hole") == "head"

def test_write_variants(tmp_path):
    r = fake_root(tmp_path)
    vis = yaml.safe_load(O.write_act_config(r, "vision_only", "all").read_text())
    assert vis["tactile_names"] == [] and vis["lr_tactile_backbone"] == 0.0
    assert vis["camera_names"] == ["cam_high", "cam_wrist"]
    tac = yaml.safe_load(O.write_act_config(r, "tactile", "head").read_text())
    assert tac["tactile_ckpt"] is None and tac["chunk_size"] == 50
    uni = yaml.safe_load(O.write_act_config(r, "univtac", "head", smoke=True).read_text())
    assert uni["tactile_ckpt"] == BASE["tactile_ckpt"] and uni["num_steps"] == 50
    assert (r / "policy/ACT/tb_univtac_head_smoke.yml").is_file()

def test_released_names():
    assert O.released_train_config("univtac", "all") == "train_config_all"
    assert O.released_train_config("vision_only", "head") == "train_config_vision"

def test_install_released_ckpt(tmp_path):
    r = fake_root(tmp_path)
    src = tmp_path / "src"; src.mkdir()
    (src / "policy_last.ckpt").write_bytes(b"x"); (src / "dataset_stats.pkl").write_bytes(b"y")
    dst = O.install_released_ckpt(r, src, "insert_hole", "vision_only")
    assert dst == r / "policy/ACT/act_ckpt/act-insert_hole/demo-50/train_config_vision"
    assert (dst / "policy_last.ckpt").resolve() == (src / "policy_last.ckpt").resolve()

def test_links_are_idempotent(tmp_path):
    r = fake_root(tmp_path)
    h = tmp_path / "h5"; h.mkdir()
    a = O.link_raw_data(r, "insert_hole", "clean51", h)
    b = O.link_raw_data(r, "insert_hole", "clean51", h)
    assert a == b == r / "data/insert_hole/clean51" and a.resolve() == h.resolve()
    p = O.link_plugin(r)
    assert p == r / "policy/TactileBot" and (p / "__init__.py").is_file()
```

- [ ] **Step 2: 確認失敗**

Run: `cd agents/tactilebot && python -m pytest tests/test_overlays.py -v`
Expected: FAIL（`ModuleNotFoundError: overlays`）

- [ ] **Step 3: 實作 overlays.py**

```python
# agents/tactilebot/harness/overlays.py
"""Attach tactilebot pieces to a UniVTAC checkout without editing tracked files."""
from __future__ import annotations
import json
from pathlib import Path
import yaml

PLUGIN_SRC = Path(__file__).resolve().parents[1] / "univtac_plugin" / "TactileBot"
ENCODER_REL = Path("encoder/checkpoints/resnet18/20251128-125750/best.pth")
CAMERAS = {"head": ["cam_high"], "all": ["cam_high", "cam_wrist"]}


def _symlink(link: Path, target: Path) -> Path:
    link.parent.mkdir(parents=True, exist_ok=True)
    if link.is_symlink() or link.exists():
        if link.resolve() == Path(target).resolve():
            return link
        raise FileExistsError(f"{link} exists and points elsewhere")
    link.symlink_to(Path(target).resolve())
    return link


def camera_type(univtac_root: Path, task: str) -> str:
    settings = json.loads((Path(univtac_root) / "policy/task_settings.json").read_text())
    return settings.get(task, {}).get("camera_type", "head")


def train_config_name(variant: str, cam_type: str, smoke: bool = False) -> str:
    return f"tb_{variant}_{cam_type}" + ("_smoke" if smoke else "")


def write_act_config(univtac_root: Path, variant: str, cam_type: str, smoke: bool = False) -> Path:
    act = Path(univtac_root) / "policy/ACT"
    cfg = yaml.safe_load((act / "train_config.yml").read_text())
    cfg["camera_names"] = list(CAMERAS[cam_type])
    if variant == "vision_only":
        cfg.update(tactile_names=[], lr_tactile_backbone=0.0)
    elif variant == "tactile":
        cfg["tactile_ckpt"] = None
    elif variant != "univtac":
        raise ValueError(variant)
    if smoke:
        cfg.update(num_steps=50, save_freq=50)
    out = act / f"{train_config_name(variant, cam_type, smoke)}.yml"
    out.write_text(yaml.safe_dump(cfg, sort_keys=False))
    return out


def released_train_config(variant: str, cam_type: str) -> str:
    base = {"univtac": "train_config", "vision_only": "train_config_vision"}[variant]
    return base + ("_all" if cam_type == "all" else "")


def install_released_ckpt(univtac_root: Path, src_dir: Path, task: str, variant: str,
                          task_config: str = "demo", ep_num: int = 50) -> Path:
    name = released_train_config(variant, camera_type(univtac_root, task))
    dst = Path(univtac_root) / "policy/ACT/act_ckpt" / f"act-{task}" / f"{task_config}-{ep_num}" / name
    for f in ("policy_last.ckpt", "dataset_stats.pkl"):
        _symlink(dst / f, Path(src_dir) / f)
    return dst


def link_plugin(univtac_root: Path) -> Path:
    return _symlink(Path(univtac_root) / "policy/TactileBot", PLUGIN_SRC)


def link_raw_data(univtac_root: Path, task: str, task_config: str, hdf5_dir: Path) -> Path:
    return _symlink(Path(univtac_root) / "data" / task / task_config, hdf5_dir)


def link_encoder(univtac_root: Path, encoder_pth: Path) -> Path:
    return _symlink(Path(univtac_root) / ENCODER_REL, encoder_pth)
```

- [ ] **Step 4: 實作 plugin**（只在 Isaac Sim 內執行；邏輯都在已測試的 `perturb.py`）

```python
# agents/tactilebot/univtac_plugin/TactileBot/__init__.py
"""UniVTAC policy plugin: wraps policy.ACT and applies tactilebot stress conditions.

Selected with `policy_name: TactileBot` in a deploy YAML; `tb_condition` picks C0..C4.
"""
import importlib
import sys
from pathlib import Path

import numpy as np
import torch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "harness"))
import perturb  # noqa: E402

from .._base_policy import BasePolicy  # noqa: E402

VISUAL_CAMERAS = ("head", "wrist")


def _patch_object_noise(extra_xyz, extra_euler):
    from envs._base_task import BaseTask
    original = BaseTask.create_noise

    def create_noise(self, vec=[0.0, 0.0, 0.0], euler=[0.0, 0.0, 0.0]):
        v, e = perturb.widen_noise(list(vec), list(euler), extra_xyz, extra_euler)
        return original(self, v, e)

    BaseTask.create_noise = create_noise


class Policy(BasePolicy):
    def __init__(self, args):
        self.condition = args.get("tb_condition", "C0")
        self.params = perturb.CONDITIONS[self.condition]
        ok, why = perturb.condition_support(self.condition, args["task_name"])
        if not ok:
            raise RuntimeError(f"condition {self.condition} unsupported: {why}")
        if "extra_xyz" in self.params:
            _patch_object_noise(self.params["extra_xyz"], self.params["extra_euler"])
        self.inner = importlib.import_module("policy.ACT").Policy(args)
        self.model = self.inner.model
        self.buffers = {c: perturb.LatencyBuffer(self.params.get("latency_steps", 0))
                        for c in VISUAL_CAMERAS}
        print(f"[TactileBot] condition={self.condition} params={self.params}", flush=True)

    def _perturb_image(self, cam, img):
        arr = img.detach().cpu().numpy() if isinstance(img, torch.Tensor) else np.asarray(img)
        if "occlude_box" in self.params:
            arr = perturb.occlude(arr, self.params["occlude_box"])
        if "downscale" in self.params:
            arr = perturb.degrade(arr, self.params["downscale"])
        if self.params.get("latency_steps", 0):
            arr = self.buffers[cam].push(arr)
        if isinstance(img, torch.Tensor):
            return torch.as_tensor(arr, dtype=img.dtype, device=img.device)
        return arr

    def eval(self, task, observation):
        if self.params and any(k in self.params for k in ("occlude_box", "downscale", "latency_steps")):
            cams = observation.get("observation", {})
            for cam in VISUAL_CAMERAS:
                if cam in cams and "rgb" in cams[cam]:
                    cams[cam]["rgb"] = self._perturb_image(cam, cams[cam]["rgb"])
        return self.inner.eval(task, observation)

    def reset(self):
        for b in self.buffers.values():
            b.reset()
        self.inner.reset()

    def close(self):
        if hasattr(self.inner, "close"):
            self.inner.close()
```

- [ ] **Step 5: 確認通過**

Run: `cd agents/tactilebot && python -m pytest tests/test_overlays.py -v`
Expected: 5 passed

- [ ] **Step 6: 確認 `policy.ACT` 匯出 `Policy`**

Run: `grep -n "Policy" engines/sim/UniVTAC/policy/ACT/__init__.py`
Expected: 有 `from .deploy_policy import Policy`（或等效）。若沒有，plugin 改用 `importlib.import_module("policy.ACT.deploy_policy").Policy`。

- [ ] **Step 7: 列出變更交給使用者審閱**

---

### Task 8: 實驗執行器（`sweep.py`）與實驗設定

**Files:**
- Create: `agents/tactilebot/harness/sweep.py`, `agents/tactilebot/tests/test_sweep.py`
- Create: `agents/tactilebot/harness/configs/{a1a.yaml,a1b.yaml,a1b_smoke.yaml,a2.yaml}`

**Interfaces:**
- Consumes: `episodes.*`（Task 5）、`overlays.*`（Task 7）、`perturb.condition_support`（Task 4）、`paths.repo_root`（Task 0）
- Produces:
  - `@dataclass Run(task: str, variant: str, condition: str = "C0", train: bool = False)`
  - `load_experiment(path: Path) -> dict`（含 `runs: list[Run]`；缺必要鍵 raise `ValueError`）
  - `train_config_for(exp: dict, run: Run, univtac_root: Path) -> str`
  - `deploy_yaml(exp, run, out_dir: Path) -> Path`
  - `build_train_cmds(exp, run, univtac_root) -> list[tuple[list[str], Path]]`（每個元素是 (argv, cwd)）
  - `build_eval_cmd(exp, run, deploy: Path, start_seed: int, total: int) -> list[str]`
  - `eval_env(exp, run, univtac_root) -> dict[str, str]`
  - `run_experiment(exp, runner=subprocess_runner, only: dict | None = None) -> None`
  - 結果路徑：`agents/tactilebot/var/results/<exp>/<task>/<variant>/<condition>/episodes.jsonl`；不支援的條件寫 `NA.txt`。
  - CLI：`python sweep.py configs/a1b.yaml [--only task=insert_hole variant=univtac] [--dry-run]`

- [ ] **Step 1: 寫失敗測試**

```python
# agents/tactilebot/tests/test_sweep.py
from pathlib import Path
import pytest
import yaml
import episodes as E
import sweep as W

EXP = {
    "name": "t", "univtac_key": "univtac", "conda_env": "UniVTAC-isaac51",
    "task_config": "clean51", "ep_num": 50, "episodes": 3, "headless": False,
    "base_seed": 1000000, "released": False,
    "display": {"DISPLAY": ":0"},
    "runs": [{"task": "insert_hole", "variant": "univtac", "condition": "C0", "train": True}],
}

def write(tmp_path, exp):
    p = tmp_path / "exp.yaml"; p.write_text(yaml.safe_dump(exp)); return p

def test_load_experiment_validates(tmp_path):
    exp = W.load_experiment(write(tmp_path, EXP))
    assert exp["runs"][0] == W.Run("insert_hole", "univtac", "C0", True)
    bad = dict(EXP); del bad["task_config"]
    with pytest.raises(ValueError, match="task_config"):
        W.load_experiment(write(tmp_path, bad))

def test_eval_cmd_and_env(tmp_path, monkeypatch):
    monkeypatch.setattr(W, "train_config_for", lambda e, r, u: "tb_univtac_head")
    exp = W.load_experiment(write(tmp_path, EXP))
    cmd = W.build_eval_cmd(exp, exp["runs"][0], tmp_path / "d.yml", 1000007, 3)
    assert cmd[:6] == ["conda", "run", "-n", "UniVTAC-isaac51", "--no-capture-output", "python"]
    assert "--headless" not in cmd
    assert cmd[cmd.index("--start_seed") + 1] == "1000007" and cmd[cmd.index("--total_num") + 1] == "3"
    env = W.eval_env(exp, exp["runs"][0], tmp_path)
    assert env["DISPLAY"] == ":0" and env["EP_NUM"] == "50" and env["OMNI_KIT_ACCEPT_EULA"] == "YES"

class FakeRunner:
    def __init__(self, lines_per_call):
        self.calls, self.lines = [], list(lines_per_call)
    def __call__(self, argv, cwd, env, log_path, on_line):
        self.calls.append(argv)
        for line in (self.lines.pop(0) if self.lines else []):
            on_line(line)
        return 0

def _prep(tmp_path, monkeypatch, exp):
    root = tmp_path / "univtac"
    monkeypatch.setattr(W, "univtac_root", lambda e: root)
    monkeypatch.setattr(W, "results_root", lambda: tmp_path / "results")
    monkeypatch.setattr(W, "prepare_overlays", lambda e, r, u: None)
    ck = E.ckpt_path(root, "insert_hole", "clean51", 50, "tb_univtac_head")
    return root, ck

def test_resume_and_skip(tmp_path, monkeypatch):
    exp = W.load_experiment(write(tmp_path, dict(EXP, runs=[dict(EXP["runs"][0], train=False)])))
    root, ck = _prep(tmp_path, monkeypatch, exp)
    monkeypatch.setattr(W, "train_config_for", lambda e, r, u: "tb_univtac_head")
    ck.parent.mkdir(parents=True); ck.write_bytes(b"x")
    r1 = FakeRunner([["] Seed 1000000 success after 1.0 s.", "] Seed 1000001 failed after 1.0 s."]])
    W.run_experiment(exp, runner=r1)
    cmd = r1.calls[0]; assert cmd[cmd.index("--start_seed") + 1] == "1000000"
    r2 = FakeRunner([["] Seed 1000002 success after 1.0 s."]])
    W.run_experiment(exp, runner=r2)
    cmd = r2.calls[0]
    assert cmd[cmd.index("--start_seed") + 1] == "1000002" and cmd[cmd.index("--total_num") + 1] == "1"
    r3 = FakeRunner([])
    W.run_experiment(exp, runner=r3)
    assert r3.calls == []                         # target reached: skipped

def test_missing_ckpt_fails_before_launch(tmp_path, monkeypatch):
    exp = W.load_experiment(write(tmp_path, dict(EXP, runs=[dict(EXP["runs"][0], train=False)])))
    _prep(tmp_path, monkeypatch, exp)
    monkeypatch.setattr(W, "train_config_for", lambda e, r, u: "tb_univtac_head")
    r = FakeRunner([])
    with pytest.raises(FileNotFoundError):
        W.run_experiment(exp, runner=r)
    assert r.calls == []

def test_unsupported_condition_writes_na(tmp_path, monkeypatch):
    exp = W.load_experiment(write(tmp_path, dict(EXP, runs=[dict(EXP["runs"][0], condition="C3", train=False)])))
    _prep(tmp_path, monkeypatch, exp)
    r = FakeRunner([])
    W.run_experiment(exp, runner=r)
    assert r.calls == []
    assert (tmp_path / "results/t/insert_hole/univtac/C3/NA.txt").read_text().startswith("UniVTAC assets")

def test_only_filter(tmp_path, monkeypatch):
    runs = [dict(EXP["runs"][0], train=False, condition="C3"), dict(EXP["runs"][0], task="lift_can", train=False, condition="C3")]
    exp = W.load_experiment(write(tmp_path, dict(EXP, runs=runs)))
    _prep(tmp_path, monkeypatch, exp)
    W.run_experiment(exp, runner=FakeRunner([]), only={"task": "lift_can"})
    assert not (tmp_path / "results/t/insert_hole").exists()
    assert (tmp_path / "results/t/lift_can/univtac/C3/NA.txt").exists()
```

- [ ] **Step 2: 確認失敗**

Run: `cd agents/tactilebot && python -m pytest tests/test_sweep.py -v`
Expected: FAIL（`ModuleNotFoundError: sweep`）

- [ ] **Step 3: 實作**

```python
# agents/tactilebot/harness/sweep.py
"""Run tactilebot experiments: train (optional) then resumable eval via UniVTAC subprocesses."""
from __future__ import annotations
import argparse
import os
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import yaml

import episodes as E
import overlays as O
import paths
import perturb

REQUIRED = ("name", "univtac_key", "conda_env", "task_config", "ep_num", "episodes", "base_seed", "runs")


@dataclass(frozen=True)
class Run:
    task: str
    variant: str
    condition: str = "C0"
    train: bool = False


def load_experiment(path: Path) -> dict:
    exp = yaml.safe_load(Path(path).read_text())
    for key in REQUIRED:
        if key not in exp:
            raise ValueError(f"experiment {path} missing required key {key!r}")
    exp.setdefault("headless", False)
    exp.setdefault("released", False)
    exp.setdefault("smoke", False)
    exp.setdefault("display", {})
    exp["runs"] = [Run(**r) for r in exp["runs"]]
    return exp


def univtac_root(exp: dict) -> Path:
    return paths.resolve(exp["univtac_key"])


def results_root() -> Path:
    return paths.resolve("tactilebot") / "var/results"


def train_config_for(exp: dict, run: Run, uroot: Path) -> str:
    cam = O.camera_type(uroot, run.task)
    if exp["released"]:
        return O.released_train_config(run.variant, cam)
    return O.train_config_name(run.variant, cam, exp["smoke"])


def prepare_overlays(exp: dict, run: Run, uroot: Path) -> None:
    data = paths.repo_root() / "datasets/univtac"
    O.link_plugin(uroot)
    if exp["released"]:
        O.install_released_ckpt(uroot, data / "checkpoints" / run.task / run.variant, run.task,
                                run.variant, exp["task_config"], exp["ep_num"])
        return
    O.link_encoder(uroot, data / "checkpoints/encoder.pth")
    O.link_raw_data(uroot, run.task, exp["task_config"], data / "isaac51" / run.task / "hdf5")
    O.write_act_config(uroot, run.variant, O.camera_type(uroot, run.task), exp["smoke"])


def deploy_yaml(exp: dict, run: Run, out_dir: Path) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    p = out_dir / f"{exp['name']}_{run.task}_{run.variant}_{run.condition}.yml"
    p.write_text(yaml.safe_dump({
        "policy_name": "TactileBot", "seed": 0, "ckpt_setting": exp["ep_num"],
        "instruction_type": "seen", "instuction_file": None, "tb_condition": run.condition}))
    return p


def _conda(exp: dict) -> list[str]:
    return ["conda", "run", "-n", exp["conda_env"], "--no-capture-output", "python"]


def build_train_cmds(exp: dict, run: Run, uroot: Path) -> list[tuple[list[str], Path]]:
    act = uroot / "policy/ACT"
    tc = train_config_for(exp, run, uroot)
    name = f"sim-{run.task}-{exp['task_config']}-{exp['ep_num']}"
    return [
        (_conda(exp) + ["process_data.py", run.task, exp["task_config"], str(exp["ep_num"])], act),
        (_conda(exp) + ["imitate_episodes.py", "--task_name", name,
                        "--ckpt_dir", f"./act_ckpt/act-{run.task}/{exp['task_config']}-{exp['ep_num']}/{tc}",
                        "--config_path", f"./{tc}.yml", "--seed", "0"], act),
    ]


def build_eval_cmd(exp: dict, run: Run, deploy: Path, start_seed: int, total: int) -> list[str]:
    cmd = _conda(exp) + ["scripts/eval_policy.py", run.task, exp["task_config"], str(deploy),
                         "--start_seed", str(start_seed), "--total_num", str(total)]
    if exp["headless"]:
        cmd.append("--headless")
    return cmd


def eval_env(exp: dict, run: Run, uroot: Path) -> dict[str, str]:
    env = dict(os.environ)
    env.update({k: str(v) for k, v in exp["display"].items()})
    env.update(TRAIN_CONFIG=train_config_for(exp, run, uroot), EP_NUM=str(exp["ep_num"]),
               OMNI_KIT_ACCEPT_EULA="YES")
    return env


Runner = Callable[[list[str], Path, dict, Path, Callable[[str], None]], int]


def subprocess_runner(argv, cwd, env, log_path, on_line) -> int:
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with subprocess.Popen(argv, cwd=cwd, env=env, stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT, text=True, bufsize=1) as proc, \
            log_path.open("a") as log:
        for line in proc.stdout:
            log.write(line)
            on_line(line)
        return proc.wait()


def _matches(run: Run, only: dict | None) -> bool:
    return not only or all(str(getattr(run, k)) == str(v) for k, v in only.items())


def run_experiment(exp: dict, runner: Runner = subprocess_runner, only: dict | None = None) -> None:
    uroot = univtac_root(exp)
    for run in exp["runs"]:
        if not _matches(run, only):
            continue
        out = results_root() / exp["name"] / run.task / run.variant / run.condition
        ok, why = perturb.condition_support(run.condition, run.task)
        if not ok:
            out.mkdir(parents=True, exist_ok=True)
            (out / "NA.txt").write_text(why + "\n")
            print(f"[sweep] {run} N/A: {why}", flush=True)
            continue
        prepare_overlays(exp, run, uroot)
        tc = train_config_for(exp, run, uroot)
        ckpt = E.ckpt_path(uroot, run.task, exp["task_config"], exp["ep_num"], tc)
        if run.train and not ckpt.is_file():
            for argv, cwd in build_train_cmds(exp, run, uroot):
                rc = runner(argv, cwd, eval_env(exp, run, uroot), out / "train.log", lambda _l: None)
                if rc != 0:
                    raise RuntimeError(f"training step failed (rc={rc}): {' '.join(argv)}")
        E.require_ckpt(ckpt)

        store = E.EpisodeStore(out / "episodes.jsonl")
        remaining = exp["episodes"] - store.counts()[1]
        if remaining <= 0:
            print(f"[sweep] {run} done ({store.counts()})", flush=True)
            continue
        deploy = deploy_yaml(exp, run, results_root() / exp["name"] / "_deploy")

        def on_line(line: str) -> None:
            if ep := E.parse_line(line):
                store.append(ep)

        argv = build_eval_cmd(exp, run, deploy, E.next_seed(store, exp["base_seed"]), remaining)
        rc = runner(argv, uroot, eval_env(exp, run, uroot), out / "eval.log", on_line)
        if E.error_budget_exceeded(store, exp["episodes"]):
            raise RuntimeError(f"{run}: error episodes exceed 5% of target; see {out / 'eval.log'}")
        if rc != 0:
            raise RuntimeError(f"{run}: eval exited rc={rc}; see {out / 'eval.log'}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("experiment", type=Path)
    ap.add_argument("--only", nargs="*", default=[], help="filters like task=insert_hole variant=univtac")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    exp = load_experiment(args.experiment)
    only = dict(kv.split("=", 1) for kv in args.only) or None
    if args.dry_run:
        uroot = univtac_root(exp)
        for run in exp["runs"]:
            if _matches(run, only):
                print(run, "->", " ".join(build_eval_cmd(exp, run, Path("<deploy>"), exp["base_seed"], exp["episodes"])))
        return
    run_experiment(exp, only=only)


if __name__ == "__main__":
    main()
```

- [ ] **Step 4: 寫實驗設定**

```yaml
# agents/tactilebot/harness/configs/a1a.yaml — released checkpoints, Isaac Sim 4.5
name: a1a
univtac_key: univtac45
conda_env: UniVTAC-isaac45
task_config: demo            # the released ckpts were evaluated with task_config demo
ep_num: 50
episodes: 50                 # sanity check of the paper's direction
base_seed: 1000000
released: true
headless: false
display: {DISPLAY: ":0", XAUTHORITY: /run/user/1000/gdm/Xauthority, XDG_RUNTIME_DIR: /run/user/1000, XDG_SESSION_TYPE: x11}
runs:
  - {task: insert_hole, variant: vision_only}
  - {task: insert_hole, variant: univtac}
  - {task: insert_tube, variant: vision_only}
  - {task: insert_tube, variant: univtac}
  - {task: lift_can, variant: vision_only}
  - {task: lift_can, variant: univtac}
```

```yaml
# agents/tactilebot/harness/configs/a1b.yaml — retrain on Isaac Sim 5.1 data
name: a1b
univtac_key: univtac
conda_env: UniVTAC-isaac51
task_config: clean51
ep_num: 50
episodes: 100
base_seed: 1000000
headless: false
display: {DISPLAY: ":0", XAUTHORITY: /run/user/1000/gdm/Xauthority, XDG_RUNTIME_DIR: /run/user/1000, XDG_SESSION_TYPE: x11}
runs:
  - {task: insert_hole, variant: vision_only, train: true}
  - {task: insert_hole, variant: tactile, train: true}
  - {task: insert_hole, variant: univtac, train: true}
  - {task: insert_tube, variant: vision_only, train: true}
  - {task: insert_tube, variant: tactile, train: true}
  - {task: insert_tube, variant: univtac, train: true}
  - {task: lift_can, variant: vision_only, train: true}
  - {task: lift_can, variant: tactile, train: true}
  - {task: lift_can, variant: univtac, train: true}
```

```yaml
# agents/tactilebot/harness/configs/a1b_smoke.yaml — 50 training steps, 2 eval episodes
name: a1b_smoke
univtac_key: univtac
conda_env: UniVTAC-isaac51
task_config: clean51
ep_num: 50
episodes: 2
base_seed: 1000000
smoke: true
headless: false
display: {DISPLAY: ":0", XAUTHORITY: /run/user/1000/gdm/Xauthority, XDG_RUNTIME_DIR: /run/user/1000, XDG_SESSION_TYPE: x11}
runs:
  - {task: insert_hole, variant: univtac, train: true}
  - {task: insert_hole, variant: univtac, condition: C1}
  - {task: insert_hole, variant: univtac, condition: C2}
  - {task: insert_hole, variant: univtac, condition: C4}
```

```yaml
# agents/tactilebot/harness/configs/a2.yaml — stress conditions; set TACTILE to A1b's best tactile variant
name: a2
univtac_key: univtac
conda_env: UniVTAC-isaac51
task_config: clean51
ep_num: 50
episodes: 100
base_seed: 2000000           # disjoint seeds from A1b
headless: false
display: {DISPLAY: ":0", XAUTHORITY: /run/user/1000/gdm/Xauthority, XDG_RUNTIME_DIR: /run/user/1000, XDG_SESSION_TYPE: x11}
runs:
  - {task: insert_hole, variant: vision_only, condition: C1}
  - {task: insert_hole, variant: univtac, condition: C1}
  - {task: insert_hole, variant: vision_only, condition: C2}
  - {task: insert_hole, variant: univtac, condition: C2}
  - {task: insert_hole, variant: vision_only, condition: C3}
  - {task: insert_hole, variant: univtac, condition: C3}
  - {task: insert_hole, variant: vision_only, condition: C4}
  - {task: insert_hole, variant: univtac, condition: C4}
  - {task: insert_tube, variant: vision_only, condition: C1}
  - {task: insert_tube, variant: univtac, condition: C1}
  - {task: insert_tube, variant: vision_only, condition: C2}
  - {task: insert_tube, variant: univtac, condition: C2}
  - {task: insert_tube, variant: vision_only, condition: C3}
  - {task: insert_tube, variant: univtac, condition: C3}
  - {task: insert_tube, variant: vision_only, condition: C4}
  - {task: insert_tube, variant: univtac, condition: C4}
  - {task: lift_can, variant: vision_only, condition: C1}
  - {task: lift_can, variant: univtac, condition: C1}
```

（`a2.yaml` 的 `univtac` 若 A1b 顯示 `tactile` 較好，替換成 `tactile`。A2 沿用 A1b 的 checkpoint，不重新訓練。）

- [ ] **Step 5: 確認通過**

Run: `cd agents/tactilebot && python -m pytest tests/test_sweep.py -v`
Expected: 5 passed

- [ ] **Step 6: dry-run 檢查指令**

Run: `cd agents/tactilebot/harness && python sweep.py configs/a1b.yaml --dry-run --only task=insert_hole`
Expected: 印出 3 行 `conda run -n UniVTAC-isaac51 ... scripts/eval_policy.py insert_hole clean51 <deploy> --start_seed 1000000 --total_num 100`，沒有 `--headless`。

- [ ] **Step 7: 列出變更交給使用者審閱**

---

### Task 9: 結果彙整、Gate 報告與 manifest

**Files:**
- Create: `agents/tactilebot/harness/summarize.py`, `agents/tactilebot/harness/manifest.py`, `agents/tactilebot/tests/test_summarize.py`, `agents/tactilebot/tests/test_manifest.py`, `agents/tactilebot/README.md`

**Interfaces:**
- Consumes: `stats.Rate / gate_a1`（Task 6）、`episodes.EpisodeStore`（Task 5）
- Produces:
  - `collect(results_dir: Path) -> dict[tuple[str,str,str], Rate | str]`（N/A 時值為理由字串）
  - `render_markdown(title: str, rates: dict, gate: GateResult | None) -> str`
  - CLI：`python summarize.py --exp a1b [--exp a2 ...] --gate-variant univtac --out var/reports/tactile_phase_a_gate_<date>.md`
  - `manifest.build(run: Callable[[list[str]], str]) -> dict`、CLI `python manifest.py --out ../var/software_manifest.json`

- [ ] **Step 1: 寫失敗測試**

```python
# agents/tactilebot/tests/test_summarize.py
import episodes as E
import stats as S
import summarize as M

def test_collect_and_render(tmp_path):
    d = tmp_path / "a1b/insert_hole/univtac/C0"
    s = E.EpisodeStore(d / "episodes.jsonl")
    s.append(E.Episode(1, "success", 1.0)); s.append(E.Episode(2, "failed", 1.0)); s.append(E.Episode(3, "error", None))
    na = tmp_path / "a2/insert_hole/univtac/C3"; na.mkdir(parents=True); (na / "NA.txt").write_text("no clearance\n")
    rates = M.collect(tmp_path / "a1b") | M.collect(tmp_path / "a2")
    assert rates[("insert_hole", "univtac", "C0")] == S.Rate(1, 2)
    assert rates[("insert_hole", "univtac", "C3")] == "no clearance"
    md = M.render_markdown("T", rates, S.GateResult("uncertain", ["x"]))
    assert "| insert_hole | univtac | C0 | 1/2 | 50.0% |" in md
    assert "N/A" in md and "uncertain" in md
```

```python
# agents/tactilebot/tests/test_manifest.py
import manifest as M

def test_build_records_commands_and_hashes():
    outputs = {"nvidia-smi": "RTX 4090, 580.178.04", "uname": "Linux 6.8",
               "conda-list": "@EXPLICIT\nhttps://x/pkg.conda\n", "git": "d541e55"}
    def fake(argv):
        key = "conda-list" if argv[:2] == ["conda", "list"] else ("git" if argv[0] == "git" else argv[0])
        return outputs[key]
    m = M.build(fake, envs=["UniVTAC-isaac51"], repos={"univtac": "/x"})
    assert m["gpu"] == "RTX 4090, 580.178.04" and m["repos"]["univtac"] == "d541e55"
    assert len(m["envs"]["UniVTAC-isaac51"]["explicit_sha256"]) == 64
```

- [ ] **Step 2: 確認失敗**

Run: `cd agents/tactilebot && python -m pytest tests/test_summarize.py tests/test_manifest.py -v`
Expected: FAIL（`ModuleNotFoundError`）

- [ ] **Step 3: 實作**

```python
# agents/tactilebot/harness/summarize.py
"""Aggregate tactilebot results into a markdown table plus the Gate A1 decision."""
from __future__ import annotations
import argparse
from datetime import date
from pathlib import Path

import episodes as E
import paths
import stats as S


def collect(results_dir: Path) -> dict:
    out: dict = {}
    for cond_dir in sorted(Path(results_dir).glob("*/*/*")):
        task, variant, cond = cond_dir.parts[-3:]
        if (cond_dir / "NA.txt").exists():
            out[(task, variant, cond)] = (cond_dir / "NA.txt").read_text().strip()
        elif (cond_dir / "episodes.jsonl").exists():
            succ, valid, _err = E.EpisodeStore(cond_dir / "episodes.jsonl").counts()
            out[(task, variant, cond)] = S.Rate(succ, valid)
    return out


def render_markdown(title: str, rates: dict, gate: S.GateResult | None) -> str:
    lines = [f"# {title}", "", "| task | variant | condition | success | rate | 95% CI |",
             "|---|---|---|---|---|---|"]
    for (task, variant, cond), r in sorted(rates.items()):
        if isinstance(r, S.Rate):
            lo, hi = r.ci
            lines.append(f"| {task} | {variant} | {cond} | {r.success}/{r.n} | {r.p:.1%} | {lo:.1%}–{hi:.1%} |")
        else:
            lines.append(f"| {task} | {variant} | {cond} | N/A | — | {r} |")
    if gate:
        lines += ["", f"## Gate A1: **{gate.decision}**", ""] + [f"- {x}" for x in gate.reasons]
    return "\n".join(lines) + "\n"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--exp", action="append", required=True)
    ap.add_argument("--gate-variant", default=None)
    ap.add_argument("--out", type=Path, default=None)
    args = ap.parse_args()
    root = paths.resolve("tactilebot") / "var/results"
    rates: dict = {}
    for name in args.exp:
        rates |= collect(root / name)
    numeric = {k: v for k, v in rates.items() if isinstance(v, S.Rate)}
    gate = S.gate_a1(numeric, args.gate_variant) if args.gate_variant else None
    md = render_markdown(f"Tactile Phase A results ({', '.join(args.exp)})", rates, gate)
    out = args.out or paths.repo_root() / f"var/reports/tactile_phase_a_gate_{date.today():%Y%m%d}.md"
    out.write_text(md)
    print(md)


if __name__ == "__main__":
    main()
```

```python
# agents/tactilebot/harness/manifest.py
"""Write software_manifest.json: GPU/driver, OS, conda explicit-list hashes, repo commits."""
from __future__ import annotations
import argparse
import hashlib
import json
import subprocess
from pathlib import Path
from typing import Callable

import paths


def _sh(argv: list[str]) -> str:
    return subprocess.run(argv, capture_output=True, text=True, check=True).stdout.strip()


def build(run: Callable[[list[str]], str] = _sh, envs: list[str] | None = None,
          repos: dict[str, str] | None = None) -> dict:
    envs = envs or ["UniVTAC-isaac51", "UniVTAC-isaac45"]
    repos = repos or {"univtac": str(paths.resolve("univtac")), "univtac45": str(paths.resolve("univtac45"))}
    m = {"gpu": run(["nvidia-smi", "--query-gpu=name,driver_version", "--format=csv,noheader"]),
         "os": run(["uname", "-srv"]), "envs": {}, "repos": {}}
    for env in envs:
        explicit = run(["conda", "list", "-n", env, "--explicit"])
        m["envs"][env] = {"explicit_sha256": hashlib.sha256(explicit.encode()).hexdigest()}
    for key, path in repos.items():
        m["repos"][key] = run(["git", "-C", path, "rev-parse", "--short", "HEAD"])
    m["patches"] = sorted(p.name for p in (paths.resolve("tactilebot") / "patches").glob("*.patch"))
    return m


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, default=paths.resolve("tactilebot") / "var/software_manifest.json")
    args = ap.parse_args()
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(build(), indent=2))
    print(args.out)


if __name__ == "__main__":
    main()
```

（`test_manifest` 會呼叫 `paths.resolve("tactilebot")/patches`，該目錄已存在，不需 mock。）

- [ ] **Step 4: 確認全部測試通過**

Run: `cd agents/tactilebot && python -m pytest tests -v`
Expected: 全部 passed（Task 0–9 共約 32 個測試）

- [ ] **Step 5: 寫 README（每一步可直接複製的指令）**

`agents/tactilebot/README.md` 內容需包含以下段落與指令（照抄）：

````markdown
# tactilebot — 觸覺沙盒（UniVTAC）

Spec：docs/superpowers/specs/2026-10-12-tactile-phase-a-univtac-design.md

## 環境
- UniVTAC-isaac51：engines/sim/UniVTAC（isaac51，d541e55）
- UniVTAC-isaac45：engines/sim/UniVTAC-isaac45（main，0dafa10）
- 對 UniVTAC 的改動只有 patches/ 中的檔案

驗證：
```bash
cd engines/sim/UniVTAC && conda activate UniVTAC-isaac51 && bash scripts/install.sh --check
```

## 下載資料
```bash
cd agents/tactilebot/harness
conda run -n env_gr00t --no-capture-output python fetch_univtac.py --tasks insert_hole insert_tube lift_can --checkpoints --no-data --dest ../../../datasets/univtac
conda run -n env_gr00t --no-capture-output python fetch_univtac.py --tasks insert_hole insert_tube lift_can --episodes 50 --dest ../../../datasets/univtac
```

## 實驗（皆可中斷後重跑同一指令續跑）
```bash
cd agents/tactilebot/harness
python sweep.py configs/a1a.yaml          # 已發布 checkpoint（Isaac Sim 4.5）
python sweep.py configs/a1b_smoke.yaml    # 整條流程的 smoke test
python sweep.py configs/a1b.yaml          # 重新訓練 + 評估（Isaac Sim 5.1）
python sweep.py configs/a2.yaml           # 壓力條件
python sweep.py configs/a1b.yaml --only task=insert_hole variant=univtac   # 只跑一個組合
python sweep.py configs/a2.yaml --dry-run                                  # 只印出指令
```

## 看結果
```bash
python summarize.py --exp a1a
python summarize.py --exp a1b --exp a2 --gate-variant univtac
tail -f ../var/results/a1b/insert_hole/univtac/C0/eval.log
```
評估影片與 UniVTAC 原始 log：engines/sim/UniVTAC/eval_result/TactileBot/<task>/...

## 單獨評估一個 checkpoint（不經 sweep）
```bash
cd engines/sim/UniVTAC && conda activate UniVTAC-isaac51
TRAIN_CONFIG=tb_univtac_head EP_NUM=50 OMNI_KIT_ACCEPT_EULA=YES DISPLAY=:0 python scripts/eval_policy.py insert_hole clean51 ../../../agents/tactilebot/var/results/a1b/_deploy/a1b_insert_hole_univtac_C0.yml --total_num 5
```
````

- [ ] **Step 6: 列出變更交給使用者審閱**

---

### Task 10: A1a — 評估已發布的 checkpoint（Isaac Sim 4.5）

**前置：** Task 2、3（checkpoint 已下載）、7、8 完成。

- [ ] **Step 1: 單一 episode 試跑**

Run: `cd agents/tactilebot/harness && python sweep.py configs/a1a.yaml --only task=insert_hole variant=vision_only` 後觀察 `../var/results/a1a/insert_hole/vision_only/C0/eval.log`，在出現第一行 `Seed 1000000 ...` 後可以 Ctrl-C。
Expected: log 中有 `[TactileBot] condition=C0`、ACT 載入 `act_ckpt/act-insert_hole/demo-50/train_config_vision`、一行 episode 結果。確認 Isaac Sim 有開視窗；若 `eval_policy.py` 強制的 `livestream=2` 讓視窗無法顯示，記錄下來，改以 `eval_result/` 下的影片檢視，並寫進 README。

- [ ] **Step 2: 完整執行（背景）**

Run: `cd agents/tactilebot/harness && python sweep.py configs/a1a.yaml > ../var/logs/a1a.log 2>&1`（以背景任務執行，啟動後確認程序存在、log 有輸出）
Expected: 6 個組合 × 50 個 episode。以 Isaac Sim 4.5 每 episode 約 3–5 分鐘計，約 15–25 小時。

- [ ] **Step 3: 彙整**

Run: `cd agents/tactilebot/harness && python summarize.py --exp a1a --out ../var/a1a_summary.md`
Expected: 表格中 `univtac` 在兩個插入任務的成功率不低於 `vision_only`（論文方向）。若相反，回報並暫停 Task 11 的正式實驗。

---

### Task 11: A1b — Isaac Sim 5.1 重新訓練與評估

**前置：** Task 1、3（isaac51 資料）、7、8 完成。

- [ ] **Step 1: smoke（整條流程）**

Run: `cd agents/tactilebot/harness && python sweep.py configs/a1b_smoke.yaml`
Expected: `process_data.py` 產生 `engines/sim/UniVTAC/policy/ACT/data/sim-insert_hole/clean51-50`；50 步訓練產生 `act_ckpt/act-insert_hole/clean51-50/tb_univtac_head_smoke/policy_last.ckpt`；C0、C1、C2、C4 各 2 個 episode，log 中 `[TactileBot] condition=...` 正確；C2 的 log 中物件位置與 C0 不同。記錄每個 episode 的耗時與 GPU 記憶體。若記憶體 <11 GB，可在 4090 上用 `--only` 拆成兩個 sweep 並行。

- [ ] **Step 2: 正式執行（背景）**

Run: `cd agents/tactilebot/harness && python sweep.py configs/a1b.yaml > ../var/logs/a1b.log 2>&1`
Expected: 9 個模型各訓練 4,000 步，再各評估 100 個 episode。H100 可用時，可以把部分組合（`--only task=lift_can`）移到 Pegasus 以 headless 執行，第一次先跑 smoke config。

- [ ] **Step 3: 補 seed 規則**

Run: `cd agents/tactilebot/harness && python summarize.py --exp a1b --out ../var/a1b_summary.md`
選出 A2 要用的觸覺 variant（`tactile` 與 `univtac` 中成功率較高者）。若某任務的觸覺組與 `vision_only` 的 CI 重疊、且差距 ≥5 個百分點（spec §6 的補 seed 條件），把結果表交給使用者，由使用者決定是否追加訓練 seed；追加 seed 需要另開小計畫（ckpt 路徑要加入 seed 以免覆蓋），不在本計畫範圍內。

---

### Task 12: A2 壓力測試與 Gate A1 報告

**前置：** Task 11 完成。

- [ ] **Step 1: 設定觸覺 variant**：若 A1b 中 `tactile` 優於 `univtac`，把 `configs/a2.yaml` 中的 `univtac` 全部替換為 `tactile`。

- [ ] **Step 2: 執行（背景）**

Run: `cd agents/tactilebot/harness && python sweep.py configs/a2.yaml > ../var/logs/a2.log 2>&1`
Expected: C3 組合寫出 `NA.txt`；其他 14 個組合各 100 個 episode。

- [ ] **Step 3: Gate 報告**

Run: `cd agents/tactilebot/harness && python summarize.py --exp a1b --exp a2 --gate-variant univtac`（或 `tactile`）
Expected: 產生 `var/reports/tactile_phase_a_gate_<date>.md`，含結果表與 Gate A1 判定（continue／hold／uncertain）及理由。

- [ ] **Step 4: manifest**

Run: `cd agents/tactilebot/harness && python manifest.py`
Expected: `agents/tactilebot/var/software_manifest.json` 含 GPU、驅動、兩個環境的 hash、兩個 repo 的 commit、patch 清單。

- [ ] **Step 5: 把報告、manifest、README 交給使用者審閱**
