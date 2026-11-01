# OpenViTac 性質辨識任務移植 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 把 OpenViTac 的重量（之後硬度、粗糙度）性質辨識任務疊加到已驗證的 `UniVTAC-isaac45`，用 UniVTAC 的 ACT 訓練 `vision_only` / `tactile` / `univtac` 三組並評估，產出「觸覺是否必要」的判定報告。

**Architecture:** OpenViTac 無 LICENSE，所以只在本機以 symlink 疊加任務檔與資產，不複製進受追蹤檔案。UniVTAC 的 collect／eval 以預設值建立 `TaskCfg()`（重量任務預設 `weight_label="heavy"`），所以由 `ovt.py` 產生 wrapper 模組強制 `"random"`。訓練與評估沿用既有 `sweep.py`（A1c 已驗證），只新增 `task_camera`、`data_in_place` 兩個選項。判定邏輯是純函式，單獨測試。

**Tech Stack:** Python 3、pytest（`env_gr00t` 環境）、PyYAML、h5py；UniVTAC-isaac45（Isaac Sim 4.5 / Isaac Lab 2.1.1，conda env `UniVTAC-isaac45`）；既有 `agents/tactilebot/harness/`。

**Spec:** `docs/superpowers/specs/2026-10-17-openvitac-property-tasks-design.md`

## Global Constraints

- **永遠不要 `git commit`**（使用者自己審閱後提交）。每個任務結束只做 `git status` 確認變更範圍，ledger 記錄「working tree，未提交」。
- 所有說明文字、報告用繁體中文；程式碼、路徑、識別字用英文。
- OpenViTac 無 LICENSE：程式碼與資產**不得複製**進受追蹤檔案；只能 symlink 或產生 wrapper。`engines/sim/OpenViTac/` 與產生的檔案不進 git。
- 不修改 `engines/sim/UniVTAC-isaac45` 的受追蹤檔案；若不得不改，改成 `agents/tactilebot/patches/` 內的 patch，並在 README 與 ledger 說明（預設不需要）。
- 評估在 asus-4090 上**開視窗**（`headless: false`，`DISPLAY=:0`）；最多同時 2 個 GPU 工作（評估約 9.8 GB、ACT 訓練約 8.8 GB）。
- 長時間工作（收集、訓練、評估）只用追蹤的 `run_in_background` 啟動，不用 `nohup &`；啟動後驗證確實在跑（log 有輸出、`/proc/<pid>` 存在）；不用 `pkill -f`／`pgrep -f` 搭配出現在自己指令列上的樣式；Isaac Sim 不理 SIGTERM，需 SIGKILL（`sweep.py` 已處理 process group）。
- 這些長時間工作由**主控 session** 執行與監看；subagent 只負責寫程式與測試的任務（Task 1、2、4、5、7、8 的程式碼部分）。
- 測試指令：`cd /home/asus/Gits/IsaacLab-GR00T/agents/tactilebot && conda run -n env_gr00t python -m pytest tests -q`（開始前已有 82 個測試全部通過）。
- 單一評估 episode 當機記為 `error`，同一組合 error >5% 即停（`sweep.py` 既有行為）。
- 重量任務判定：有效性檢查（`vision_only` 的 95% Wilson CI 含 0.5）→「觸覺必要」需 `tactile` 或 `univtac` 高出 ≥20 個百分點且 CI 不重疊；差距 <5 個百分點為「無證據」；其餘「不確定」。硬度、粗糙度只報數字。
- OpenViTac 固定在 commit `a3f4280`（`https://github.com/FVL-Repo/OpenViTac.git`）。

## Review Focus

1. **標籤洩漏**：重量任務預設 `weight_label="heavy"`；若 collect／eval 沒走 wrapper，所有 episode 都是「重」，`vision_only` 永遠放黃盤就會接近 100%。→ Task 1 的測試釘住 wrapper 強制 `"random"`；Task 3 確認收集資料兩種標籤都出現。
2. **`task_settings.json` 退化**：ovt 任務需要 head＋wrist（`camera_type: all`），但 `process_data.py` 預設 `head`，會靜默只用單相機。→ Task 2 測試產生的合併檔含 `all`，且之後執行 A1 實驗時 `link_task_settings` 能還原 symlink。
3. **資料不足靜默通過**：`data_in_place` 的 hdf5 數量少於 `ep_num` 時，`process_data` 才會在中途失敗。→ Task 2 測試在 prepare 階段就 `FileNotFoundError`。
4. **有效性檢查失敗不得被解讀為「必要」**：`vision_only` 偏離 50%（例如 80%）時，判定必須是 `invalid`，不論觸覺組多高。→ Task 4 測試。
5. **評估 seed 與收集 seed 重疊／標籤不平衡**：評估 seed 必須遠大於收集 seed；收集的示範兩類標籤比例過偏（少數類 <35%）要在報告中警告。→ Task 5 測試 config 的 `base_seed`，並實作 `label_counts`。

---

## File Structure

| 檔案 | 責任 |
|---|---|
| `agents/tactilebot/harness/ovt.py`（新） | OpenViTac 任務的 symlink 疊加、wrapper 產生、合併 `task_settings.json`、準備入口 CLI |
| `agents/tactilebot/harness/overlays.py`（改） | `link_task_settings` 能還原被 `ovt.py` 取代的檔案 |
| `agents/tactilebot/harness/sweep.py`（改） | 新增 `task_camera`、`data_in_place` 選項 |
| `agents/tactilebot/harness/ovt_gate.py`（新） | 重量任務有效性檢查與判定（純函式） |
| `agents/tactilebot/harness/collect_ovt.py`（新） | 收集指令、已收集數量檢查、標籤統計、CLI |
| `agents/tactilebot/harness/gate_report_ovt.py`（新） | 產生 `var/reports/ovt_property_gate_<exps>_<YYYYMMDD>.md` |
| `agents/tactilebot/harness/configs/ovt_{weight,weight_smoke,hardness,roughness}.yaml`（新） | sweep 設定 |
| `agents/tactilebot/tests/test_ovt*.py`、`test_collect_ovt.py`、`test_gate_report_ovt.py`（新） | 對應測試 |
| `workspace.yaml`（改） | 新增 `openvitac: engines/sim/OpenViTac` |
| `agents/tactilebot/README.md`（改） | 新增 OpenViTac 章節與可直接執行的指令 |

---

### Task 1: ovt.py — symlink 疊加與 wrapper

**Files:**
- Create: `agents/tactilebot/harness/ovt.py`
- Test: `agents/tactilebot/tests/test_ovt.py`

**Interfaces:**
- Consumes: `overlays._symlink(link: Path, target: Path) -> Path`（若 link 已存在且指向別處會 raise `FileExistsError`）。
- Produces（後續任務使用）：
  - `OVT_TASKS: dict[str, str]`，`{"weight_classify": "weight_label", "hardness_classify": "hardness_label", "roughness_classify": "roughness_label"}`
  - `wrapper_name(base: str) -> str`，回傳 `f"ovt_{base}"`
  - `wrapper_source(base: str) -> str`
  - `referenced_asset_dirs(ovt_root: Path, base: str) -> list[str]`
  - `missing_assets(ovt_root: Path, base: str) -> list[Path]`
  - `prepare_task(uroot: Path, ovt_root: Path, base: str) -> str`，回傳 wrapper 任務名（`ovt_<base>`）

- [ ] **Step 1: 寫失敗測試**

```python
# agents/tactilebot/tests/test_ovt.py
import importlib
import sys

import pytest

import ovt as V

ENV_SRC = '''
class TaskCfg:
    weight_label = "heavy"


class Task:
    def __init__(self, cfg):
        self.cfg = cfg


x = dict(asset_path="roughness_task/blue_square_plate.usd")
y = dict(asset_path="roughness_task/black_smooth_cuboid.usd")
'''


def fake_ovt(tmp_path):
    root = tmp_path / "ovt"
    (root / "envs").mkdir(parents=True)
    (root / "envs/weight_classify.py").write_text(ENV_SRC)
    for name in ("blue_square_plate.usd", "black_smooth_cuboid.usd"):
        (root / "assets/objects/roughness_task").mkdir(parents=True, exist_ok=True)
        (root / "assets/objects/roughness_task" / name).write_bytes(b"u")
    return root


def fake_univtac(tmp_path):
    u = tmp_path / "univtac"
    (u / "envs").mkdir(parents=True)
    (u / "envs/__init__.py").write_text("")
    (u / "assets/objects").mkdir(parents=True)
    return u


def test_asset_dirs_and_missing(tmp_path):
    root = fake_ovt(tmp_path)
    assert V.referenced_asset_dirs(root, "weight_classify") == ["roughness_task"]
    assert V.missing_assets(root, "weight_classify") == []
    (root / "assets/objects/roughness_task/blue_square_plate.usd").unlink()
    assert [p.name for p in V.missing_assets(root, "weight_classify")] == ["blue_square_plate.usd"]


def test_prepare_links_and_is_idempotent(tmp_path):
    root, u = fake_ovt(tmp_path), fake_univtac(tmp_path)
    assert V.prepare_task(u, root, "weight_classify") == "ovt_weight_classify"
    assert (u / "envs/weight_classify.py").is_symlink()
    assert (u / "assets/objects/roughness_task").is_symlink()
    assert (u / "envs/ovt_weight_classify.py").is_file()
    V.prepare_task(u, root, "weight_classify")   # second run must not raise


def test_prepare_refuses_missing_assets(tmp_path):
    root, u = fake_ovt(tmp_path), fake_univtac(tmp_path)
    (root / "assets/objects/roughness_task/black_smooth_cuboid.usd").unlink()
    with pytest.raises(FileNotFoundError):
        V.prepare_task(u, root, "weight_classify")


def test_wrapper_forces_random_label(tmp_path):
    """Review focus 1: without the wrapper every episode would be the default 'heavy' class."""
    root, u = fake_ovt(tmp_path), fake_univtac(tmp_path)
    V.prepare_task(u, root, "weight_classify")
    sys.path.insert(0, str(tmp_path / "univtac"))
    try:
        mod = importlib.import_module("envs.ovt_weight_classify")
        assert mod.TaskCfg().weight_label == "random"
        base = importlib.import_module("envs.weight_classify")
        assert base.TaskCfg().weight_label == "heavy"
        assert mod.Task is base.Task
    finally:
        sys.path.remove(str(tmp_path / "univtac"))
        for name in [n for n in sys.modules if n == "envs" or n.startswith("envs.")]:
            del sys.modules[name]


def test_unknown_task_rejected(tmp_path):
    with pytest.raises(KeyError):
        V.wrapper_source("grasp_fragile_chip")
```

- [ ] **Step 2: 跑測試確認失敗**

Run: `cd /home/asus/Gits/IsaacLab-GR00T/agents/tactilebot && conda run -n env_gr00t python -m pytest tests/test_ovt.py -q`
Expected: FAIL（`ModuleNotFoundError: No module named 'ovt'`）

- [ ] **Step 3: 實作**

```python
# agents/tactilebot/harness/ovt.py
"""Attach OpenViTac property tasks to a UniVTAC checkout without editing tracked files.

OpenViTac ships no LICENSE, so nothing is copied: task files and assets are symlinked from a local
clone, and a tiny generated wrapper module forces the class label to "random" (UniVTAC's collect and
eval scripts build TaskCfg() with defaults, and weight_classify defaults to "heavy").
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

from overlays import _symlink

OVT_TASKS = {
    "weight_classify": "weight_label",
    "hardness_classify": "hardness_label",
    "roughness_classify": "roughness_label",
}

_WRAPPER = '''"""Generated by tactilebot/harness/ovt.py - do not edit.

UniVTAC's collect_data/eval_policy call TaskCfg() with no override, so the default of {base} must not
leak into the data: this wrapper forces {field}="random" (both classes, drawn per seed).
"""
from .{base} import *  # noqa: F401,F403
from .{base} import TaskCfg as _TaskCfg


def TaskCfg():
    cfg = _TaskCfg()
    cfg.{field} = "random"
    return cfg
'''


def wrapper_name(base: str) -> str:
    return f"ovt_{base}"


def wrapper_source(base: str) -> str:
    return _WRAPPER.format(base=base, field=OVT_TASKS[base])


def referenced_asset_dirs(ovt_root: Path, base: str) -> list[str]:
    text = (Path(ovt_root) / "envs" / f"{base}.py").read_text()
    return sorted({p.split("/")[0] for p in re.findall(r'asset_path="([^"]+)"', text)})


def missing_assets(ovt_root: Path, base: str) -> list[Path]:
    text = (Path(ovt_root) / "envs" / f"{base}.py").read_text()
    objs = Path(ovt_root) / "assets/objects"
    return [objs / p for p in sorted(set(re.findall(r'asset_path="([^"]+)"', text))) if not (objs / p).is_file()]


def prepare_task(uroot: Path, ovt_root: Path, base: str) -> str:
    """Symlink the env file and its asset dirs into uroot and write the wrapper; returns the task name."""
    uroot, ovt_root = Path(uroot), Path(ovt_root)
    src = ovt_root / "envs" / f"{base}.py"
    if not src.is_file():
        raise FileNotFoundError(src)
    missing = missing_assets(ovt_root, base)
    if missing:
        raise FileNotFoundError(f"OpenViTac assets missing: {[str(p) for p in missing]}")
    _symlink(uroot / "envs" / f"{base}.py", src)
    for d in referenced_asset_dirs(ovt_root, base):
        _symlink(uroot / "assets/objects" / d, ovt_root / "assets/objects" / d)
    wrapper = uroot / "envs" / f"{wrapper_name(base)}.py"
    wrapper.write_text(wrapper_source(base))
    return wrapper_name(base)
```

- [ ] **Step 4: 跑測試確認通過**

Run: `cd /home/asus/Gits/IsaacLab-GR00T/agents/tactilebot && conda run -n env_gr00t python -m pytest tests/test_ovt.py -q`
Expected: PASS（5 passed）

- [ ] **Step 5: 確認變更範圍（不提交）**

Run: `cd /home/asus/Gits/IsaacLab-GR00T && git status --short agents/tactilebot`
Expected: 只多出 `harness/ovt.py`、`tests/test_ovt.py`（以及既有的未追蹤項目）。

---

### Task 2: sweep／overlays 整合（task_camera、data_in_place、task_settings）

**Files:**
- Modify: `agents/tactilebot/harness/overlays.py`（`link_task_settings`；新增 `write_task_settings`、`require_in_place_data`）
- Modify: `agents/tactilebot/harness/sweep.py`（`cam_type_for`、`prepare_overlays`）
- Test: `agents/tactilebot/tests/test_ovt_sweep.py`

**Interfaces:**
- Consumes: `overlays._symlink`、`overlays.camera_type`、`sweep.Run`、`sweep.load_experiment`、`sweep.cam_type_for`、`sweep.prepare_overlays(exp, run, uroot)`。
- Produces：
  - `overlays.write_task_settings(uroot: Path, camera_by_task: dict[str, str]) -> Path`：把 `policy/task_settings.json` 與 `{task: {"camera_type": cam}}` 合併，寫成 `policy/ACT/task_settings.json`（一般檔，若原本是 symlink 先移除）。
  - `overlays.link_task_settings(uroot)`：若目標位置是一般檔，先移除再建立 symlink。
  - `overlays.require_in_place_data(uroot: Path, task: str, task_config: str, ep_num: int) -> int`：回傳 `data/<task>/<task_config>` 底下 `*.hdf5` 數量，少於 `ep_num` 則 raise `FileNotFoundError`。
  - 實驗 YAML 新選項：`task_camera: {<task>: head|all}`（影響 `cam_type_for` 與 `task_settings.json`）、`data_in_place: true`（資料已在 `uroot/data/<task>/<task_config>/`，不建立 raw data symlink，並先檢查數量）。

- [ ] **Step 1: 寫失敗測試**

```python
# agents/tactilebot/tests/test_ovt_sweep.py
import json

import pytest
import yaml

import overlays as O
import sweep as S


def fake_root(tmp_path):
    (tmp_path / "policy/ACT").mkdir(parents=True)
    (tmp_path / "policy/ACT/train_config.yml").write_text(yaml.safe_dump(
        {"policy_class": "ACT", "state_dim": 8, "chunk_size": 50, "num_steps": 4000,
         "camera_names": ["cam_high"], "tactile_names": ["tac_left", "tac_right"],
         "lr_tactile_backbone": 1e-5, "tactile_ckpt": None}))
    (tmp_path / "policy/task_settings.json").write_text(json.dumps({"lift_can": {"camera_type": "all"}}))
    return tmp_path


def exp_file(tmp_path, **extra):
    d = {"name": "t", "univtac_key": "univtac45", "conda_env": "e", "task_config": "demo", "ep_num": 3,
         "episodes": 2, "base_seed": 10, "data_in_place": True,
         "task_camera": {"ovt_weight_classify": "all"},
         "runs": [{"task": "ovt_weight_classify", "variant": "vision_only", "train": True}], **extra}
    p = tmp_path / "exp.yaml"
    p.write_text(yaml.safe_dump(d))
    return S.load_experiment(p)


def add_h5(root, n):
    d = root / "data/ovt_weight_classify/demo/hdf5"
    d.mkdir(parents=True, exist_ok=True)
    for i in range(n):
        (d / f"{i}.hdf5").write_bytes(b"x")


def test_cam_type_prefers_task_camera(tmp_path):
    r = fake_root(tmp_path)
    exp = exp_file(tmp_path)
    run = exp["runs"][0]
    assert S.cam_type_for(exp, run, r) == "all"
    exp["camera_override"] = "head"
    assert S.cam_type_for(exp, run, r) == "head"


def test_write_task_settings_merges_and_link_restores(tmp_path):
    """Review focus 2: ovt tasks must reach process_data as camera_type 'all'; A1 runs must still work after."""
    r = fake_root(tmp_path)
    O.link_task_settings(r)
    assert (r / "policy/ACT/task_settings.json").is_symlink()
    out = O.write_task_settings(r, {"ovt_weight_classify": "all"})
    assert not out.is_symlink()
    merged = json.loads(out.read_text())
    assert merged["ovt_weight_classify"]["camera_type"] == "all" and merged["lift_can"]["camera_type"] == "all"
    O.link_task_settings(r)
    assert (r / "policy/ACT/task_settings.json").is_symlink()
    assert "ovt_weight_classify" not in json.loads((r / "policy/task_settings.json").read_text())


def test_require_in_place_data(tmp_path):
    """Review focus 3: too few demos must fail before training starts."""
    r = fake_root(tmp_path)
    add_h5(r, 2)
    with pytest.raises(FileNotFoundError):
        O.require_in_place_data(r, "ovt_weight_classify", "demo", 3)
    add_h5(r, 3)
    assert O.require_in_place_data(r, "ovt_weight_classify", "demo", 3) == 3


def test_prepare_overlays_in_place(tmp_path):
    r = fake_root(tmp_path)
    exp = exp_file(tmp_path)
    run = exp["runs"][0]
    with pytest.raises(FileNotFoundError):
        S.prepare_overlays(exp, run, r)
    add_h5(r, 3)
    S.prepare_overlays(exp, run, r)
    raw = r / "data/ovt_weight_classify/demo"
    assert raw.is_dir() and not raw.is_symlink()               # collected data stays where it was written
    cfg = yaml.safe_load((r / "policy/ACT/tb_vision_only_all.yml").read_text())
    assert cfg["camera_names"] == ["cam_high", "cam_wrist"]
    assert json.loads((r / "policy/ACT/task_settings.json").read_text())["ovt_weight_classify"]["camera_type"] == "all"
```

- [ ] **Step 2: 跑測試確認失敗**

Run: `cd /home/asus/Gits/IsaacLab-GR00T/agents/tactilebot && conda run -n env_gr00t python -m pytest tests/test_ovt_sweep.py -q`
Expected: FAIL（`AttributeError: module 'overlays' has no attribute 'write_task_settings'`，`cam_type_for` 的測試也失敗）

- [ ] **Step 3: 修改 overlays.py**

把既有的 `link_task_settings` 換成下列三個函式（其餘不動）：

```python
def link_task_settings(univtac_root: Path) -> Path:
    """process_data.py reads policy/ACT/task_settings.json (missing upstream); point it at policy/task_settings.json.
    A generated copy from write_task_settings is replaced, so earlier experiments keep working."""
    link = Path(univtac_root) / "policy/ACT/task_settings.json"
    if link.exists() and not link.is_symlink():
        link.unlink()
    return _symlink(link, Path(univtac_root) / "policy/task_settings.json")


def write_task_settings(univtac_root: Path, camera_by_task: dict[str, str]) -> Path:
    """Generated policy/ACT/task_settings.json = upstream settings + camera_type for extra (e.g. OpenViTac) tasks."""
    root = Path(univtac_root)
    settings = json.loads((root / "policy/task_settings.json").read_text())
    for task, cam in camera_by_task.items():
        if cam not in CAMERAS:
            raise ValueError(f"camera type {cam!r} for {task}; expected one of {sorted(CAMERAS)}")
        settings[task] = {**settings.get(task, {}), "camera_type": cam}
    out = root / "policy/ACT/task_settings.json"
    if out.is_symlink() or out.exists():
        out.unlink()
    out.write_text(json.dumps(settings, indent=4))
    return out


def require_in_place_data(univtac_root: Path, task: str, task_config: str, ep_num: int) -> int:
    """Demos collected by collect_data.py live in data/<task>/<task_config>/hdf5; fail early if fewer than ep_num."""
    found = len(list((Path(univtac_root) / "data" / task / task_config).rglob("*.hdf5")))
    if found < ep_num:
        raise FileNotFoundError(
            f"data/{task}/{task_config} has {found} hdf5 episodes, ep_num={ep_num}; collect more first")
    return found
```

- [ ] **Step 4: 修改 sweep.py**

`cam_type_for` 改為：

```python
def cam_type_for(exp: dict, run: Run, uroot: Path) -> str:
    """Camera set the policy uses: an explicit override (diagnostics), else the experiment's task_camera
    (OpenViTac tasks are not in UniVTAC's task_settings.json), else task_settings.json."""
    return (exp.get("camera_override") or exp.get("task_camera", {}).get(run.task)
            or O.camera_type(uroot, run.task))
```

`prepare_overlays` 改為（`released` 分支與其餘不變）：

```python
def prepare_overlays(exp: dict, run: Run, uroot: Path) -> None:
    data = paths.repo_root() / "datasets/univtac"
    O.link_plugin(uroot)
    if exp.get("task_camera"):
        O.write_task_settings(uroot, exp["task_camera"])
    else:
        O.link_task_settings(uroot)
    if exp.get("ckpt_from") and not exp["released"]:
        O.link_ckpt_alias(uroot, run.task, exp["ckpt_from"], exp["task_config"], exp["ep_num"])
    if exp["released"]:
        O.install_released_ckpt(uroot, released_dir(run), run.task,
                                run.variant, exp["task_config"], exp["ep_num"])
        return
    O.link_encoder(uroot, data / "checkpoints/encoder.pth")
    if exp.get("data_in_place"):
        O.require_in_place_data(uroot, run.task, exp["task_config"], exp["ep_num"])
    else:
        O.link_raw_data(uroot, run.task, exp["task_config"], raw_data_dir(exp, run, data))
    O.write_act_config(uroot, run.variant, cam_type_for(exp, run, uroot), exp["smoke"])
```

- [ ] **Step 5: 跑測試確認通過，再跑全部測試**

Run: `cd /home/asus/Gits/IsaacLab-GR00T/agents/tactilebot && conda run -n env_gr00t python -m pytest tests -q`
Expected: 全部 PASS（82 + Task 1 的 5 + 本任務的 4）

- [ ] **Step 6: 確認變更範圍（不提交）**

Run: `cd /home/asus/Gits/IsaacLab-GR00T && git status --short agents/tactilebot`
Expected: 只有 `overlays.py`、`sweep.py` 為修改，新增檔案為 Task 1、2 的測試與 `ovt.py`。

---

### Task 3: 取得 OpenViTac、疊加、P0 關卡（操作任務，主控 session 執行）

**Files:**
- Modify: `workspace.yaml`（加 `openvitac: engines/sim/OpenViTac`）
- Create: `agents/tactilebot/harness/prepare_ovt.py`（CLI）
- Test: `agents/tactilebot/tests/test_prepare_ovt.py`

**Interfaces:**
- Consumes: `ovt.prepare_task(uroot, ovt_root, base) -> str`、`paths.resolve(key)`、`ovt.OVT_TASKS`。
- Produces：`python prepare_ovt.py <base> [<base> …]`，把任務疊加到 `univtac45` 並印出 wrapper 任務名；函式 `prepare(bases: list[str], uroot: Path, ovt_root: Path) -> list[str]`。

- [ ] **Step 1: 寫失敗測試**

```python
# agents/tactilebot/tests/test_prepare_ovt.py
import pytest

import prepare_ovt as P
from test_ovt import fake_ovt, fake_univtac


def test_prepare_returns_wrapper_names(tmp_path):
    root, u = fake_ovt(tmp_path), fake_univtac(tmp_path)
    assert P.prepare(["weight_classify"], u, root) == ["ovt_weight_classify"]


def test_prepare_rejects_unknown_base(tmp_path):
    root, u = fake_ovt(tmp_path), fake_univtac(tmp_path)
    with pytest.raises(SystemExit):
        P.prepare(["grasp_fragile_chip"], u, root)
```

- [ ] **Step 2: 跑測試確認失敗**

Run: `cd /home/asus/Gits/IsaacLab-GR00T/agents/tactilebot && conda run -n env_gr00t python -m pytest tests/test_prepare_ovt.py -q`
Expected: FAIL（`ModuleNotFoundError: No module named 'prepare_ovt'`）

- [ ] **Step 3: 實作 CLI**

```python
# agents/tactilebot/harness/prepare_ovt.py
"""Overlay OpenViTac property tasks onto UniVTAC-isaac45. Usage: python prepare_ovt.py weight_classify [...]"""
from __future__ import annotations

import sys
from pathlib import Path

import ovt
import paths


def prepare(bases: list[str], uroot: Path, ovt_root: Path) -> list[str]:
    unknown = [b for b in bases if b not in ovt.OVT_TASKS]
    if unknown:
        raise SystemExit(f"unsupported OpenViTac task(s) {unknown}; supported: {sorted(ovt.OVT_TASKS)}")
    return [ovt.prepare_task(uroot, ovt_root, b) for b in bases]


def main() -> None:
    names = prepare(sys.argv[1:], paths.resolve("univtac45"), paths.resolve("openvitac"))
    print("\n".join(names))


if __name__ == "__main__":
    main()
```

- [ ] **Step 4: 跑測試確認通過**

Run: `cd /home/asus/Gits/IsaacLab-GR00T/agents/tactilebot && conda run -n env_gr00t python -m pytest tests -q`
Expected: 全部 PASS

- [ ] **Step 5: workspace.yaml 與 clone**

在 `workspace.yaml` 的 `univtac45:` 行後面加入 `openvitac: engines/sim/OpenViTac`。然後：

```bash
cd /home/asus/Gits/IsaacLab-GR00T/engines/sim && git clone https://github.com/FVL-Repo/OpenViTac.git OpenViTac && git -C OpenViTac checkout a3f4280 && git -C OpenViTac rev-parse --short HEAD
```
Expected: 印出 `a3f4280`。若 clone 失敗（網路），重試；仍失敗則回報，不要改用別的來源。

- [ ] **Step 6: 疊加並確認 import**

```bash
cd /home/asus/Gits/IsaacLab-GR00T/agents/tactilebot/harness && conda run -n env_gr00t python prepare_ovt.py weight_classify
```
Expected: 印出 `ovt_weight_classify`；`engines/sim/UniVTAC-isaac45/envs/weight_classify.py` 與 `assets/objects/roughness_task` 是 symlink。若出現 `FileExistsError`（`assets/objects/roughness_task` 已存在且指向別處），**停止並回報**，不覆蓋。

```bash
cd /home/asus/Gits/IsaacLab-GR00T/engines/sim/UniVTAC-isaac45 && conda run -n UniVTAC-isaac45 python -c "import sys; sys.path.insert(0,'.'); import importlib; m=importlib.import_module('envs.ovt_weight_classify'); print(m.TaskCfg().weight_label)"
```
Expected: 這個 import 會需要 Isaac Sim 才能載入 `isaaclab`；若 import 失敗只因為沒啟動 app，改用 Step 7 直接驗證。

- [ ] **Step 7: P0 收集 1 筆示範（開視窗，背景工作）**

以追蹤的 background 工作啟動，log 寫到 `var/results/ovt_collect/`：

```bash
cd /home/asus/Gits/IsaacLab-GR00T/engines/sim/UniVTAC-isaac45 && mkdir -p ../../../agents/tactilebot/var/results/ovt_collect && DISPLAY=:0 XAUTHORITY=/run/user/1000/gdm/Xauthority XDG_RUNTIME_DIR=/run/user/1000 XDG_SESSION_TYPE=x11 OMNI_KIT_ACCEPT_EULA=YES PYTHONUNBUFFERED=1 conda run -n UniVTAC-isaac45 --no-capture-output python scripts/collect_data.py ovt_weight_classify demo --episode_num 1 --max_seed 20 > ../../../agents/tactilebot/var/results/ovt_collect/p0_weight.log 2>&1
```
啟動後確認 log 有輸出、`nvidia-smi` 看到 Isaac Sim 程序。Expected（完成後）：log 最後一行 `Complete collection, success rate: 1/…`；`data/ovt_weight_classify/demo/hdf5/*.hdf5` 有 1 個檔案。

- [ ] **Step 8: P0 驗證（三項，全部要過）**

1. 環境能 reset／step，沒有基底類別缺少的方法：log 中沒有 `AttributeError`、`ImportError`、`NameError`。
2. 專家收集成功並通過深度驗證：
   `cd /home/asus/Gits/IsaacLab-GR00T/agents/tactilebot/harness && conda run -n env_gr00t python validate_h5.py ../../../engines/sim/UniVTAC-isaac45/data/ovt_weight_classify/demo/hdf5`，Expected：沒有 bad files。
3. 兩個密度的方塊外觀一致：用 UniVTAC 收集時存的影片（`data/ovt_weight_classify/demo/video/`）或擷取 hdf5 的首張 head RGB，**人工看圖確認**方塊外觀（顏色、大小、紋理）看不出輕重。記錄觀察。

另外記下 `data/ovt_weight_classify/demo/metadata.json` 的結構（頂層鍵、`weight_label` 出現的位置），Task 5 的 `label_counts` 不依賴結構，但要確認標籤真的被記錄。

**若 1–3 任一項失敗：停止，保留 log，回報證據給使用者，由使用者決定（調整、換任務、放棄），不自行繞過。** 常見可預期的失敗點：`cuRobo` 或 `atom` 動作原語缺失、機器人 embodiment 或感測器 prim 路徑不同、ACT `state_dim`（8 vs 9）不符。

- [ ] **Step 9: 清掉 P0 資料並確認變更範圍（不提交）**

P0 的 1 筆資料會被 `suc_map.txt` 記住 seed，正式收集前先刪除：

```bash
rm -rf /home/asus/Gits/IsaacLab-GR00T/engines/sim/UniVTAC-isaac45/data/ovt_weight_classify
cd /home/asus/Gits/IsaacLab-GR00T && git status --short | head -20
```
Expected: 受追蹤檔案只多出 `workspace.yaml`；`engines/sim/OpenViTac/` 為未追蹤。

---

### Task 4: ovt_gate.py — 重量任務判定（純函式）

**Files:**
- Create: `agents/tactilebot/harness/ovt_gate.py`
- Test: `agents/tactilebot/tests/test_ovt_gate.py`

**Interfaces:**
- Consumes: `stats.Rate(success: int, n: int)`（`.p`、`.ci`）、`stats.EPS`。
- Produces：
  - `OvtGate`（dataclass）：`decision: Literal["necessary", "no_evidence", "uncertain", "invalid"]`、`reasons: list[str]`
  - `weight_gate(rates: dict[str, Rate], vision: str = "vision_only", tactile: tuple[str, ...] = ("tactile", "univtac")) -> OvtGate`，`rates` 以變體名稱為鍵。

- [ ] **Step 1: 寫失敗測試**

```python
# agents/tactilebot/tests/test_ovt_gate.py
import ovt_gate as G
from stats import Rate


def r(s, n=100):
    return Rate(s, n)


def test_necessary_when_vision_at_chance_and_big_gap():
    g = G.weight_gate({"vision_only": r(50), "tactile": r(80), "univtac": r(55)})
    assert g.decision == "necessary"


def test_invalid_when_vision_off_chance_even_with_big_gap():
    """Review focus 4: vision at 80% means the task leaks the label visually; never read it as 'necessary'."""
    g = G.weight_gate({"vision_only": r(80), "tactile": r(100), "univtac": r(100)})
    assert g.decision == "invalid"
    assert any("0.5" in x for x in g.reasons)


def test_no_evidence_when_gap_under_five_points():
    g = G.weight_gate({"vision_only": r(50), "tactile": r(52), "univtac": r(51)})
    assert g.decision == "no_evidence"


def test_uncertain_between():
    g = G.weight_gate({"vision_only": r(50), "tactile": r(65), "univtac": r(60)})
    assert g.decision == "uncertain"


def test_big_gap_but_overlapping_ci_is_uncertain():
    g = G.weight_gate({"vision_only": r(5, 10), "tactile": r(8, 10)})   # gap 0.3, tiny n: CIs overlap
    assert g.decision == "uncertain"


def test_missing_vision_is_uncertain():
    g = G.weight_gate({"tactile": r(80)})
    assert g.decision == "uncertain" and "vision_only" in g.reasons[0]


def test_missing_tactile_is_uncertain():
    g = G.weight_gate({"vision_only": r(50)})
    assert g.decision == "uncertain"


def test_zero_n_vision_is_uncertain():
    g = G.weight_gate({"vision_only": Rate(0, 0), "tactile": r(80)})
    assert g.decision == "uncertain"
```

- [ ] **Step 2: 跑測試確認失敗**

Run: `cd /home/asus/Gits/IsaacLab-GR00T/agents/tactilebot && conda run -n env_gr00t python -m pytest tests/test_ovt_gate.py -q`
Expected: FAIL（`ModuleNotFoundError: No module named 'ovt_gate'`）

- [ ] **Step 3: 實作**

```python
# agents/tactilebot/harness/ovt_gate.py
"""Weight-task decision from the OpenViTac port spec (§6): validity check, then 'is touch necessary'."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

from stats import EPS, Rate

NECESSARY_GAP = 0.20
NO_EVIDENCE_GAP = 0.05
CHANCE = 0.5


@dataclass
class OvtGate:
    decision: Literal["necessary", "no_evidence", "uncertain", "invalid"]
    reasons: list[str] = field(default_factory=list)


def weight_gate(rates: dict[str, Rate], vision: str = "vision_only",
                tactile: tuple[str, ...] = ("tactile", "univtac")) -> OvtGate:
    v = rates.get(vision)
    if v is None or v.n == 0:
        return OvtGate("uncertain", [f"missing results for {vision}"])
    lo, hi = v.ci
    if not (lo <= CHANCE <= hi):
        return OvtGate("invalid", [
            f"{vision} {v.p:.2f} (95% CI {lo:.2f}-{hi:.2f}) excludes 0.5: the task is not blind to vision "
            "(or the expert/env is biased); investigate before interpreting"])
    ts = {k: rates[k] for k in tactile if k in rates and rates[k].n > 0}
    if not ts:
        return OvtGate("uncertain", [f"missing results for {', '.join(tactile)}"])
    reasons = []
    for name, t in ts.items():
        gap = t.p - v.p
        sep = t.ci[0] > hi
        reasons.append(f"{name} {t.p:.2f} vs {vision} {v.p:.2f}: gap {gap:+.2f}, CIs "
                       f"{'separated' if sep else 'overlap'}")
        if gap >= NECESSARY_GAP - EPS and sep:
            return OvtGate("necessary", reasons)
    if all(t.p - v.p < NO_EVIDENCE_GAP - EPS for t in ts.values()):
        return OvtGate("no_evidence", reasons)
    return OvtGate("uncertain", reasons)
```

- [ ] **Step 4: 跑測試確認通過**

Run: `cd /home/asus/Gits/IsaacLab-GR00T/agents/tactilebot && conda run -n env_gr00t python -m pytest tests -q`
Expected: 全部 PASS。若 `test_necessary…` 因數值邊界失敗，檢查 Wilson 數值後依 spec §6 判斷是測試資料還是邏輯錯，在 ledger 記 Ruling。

- [ ] **Step 5: 確認變更範圍（不提交）**

Run: `cd /home/asus/Gits/IsaacLab-GR00T && git status --short agents/tactilebot`

---

### Task 5: collect_ovt.py 與 sweep 設定

**Files:**
- Create: `agents/tactilebot/harness/collect_ovt.py`
- Create: `agents/tactilebot/harness/configs/ovt_weight.yaml`、`ovt_weight_smoke.yaml`
- Test: `agents/tactilebot/tests/test_collect_ovt.py`

**Interfaces:**
- Consumes: `sweep.subprocess_runner`、`sweep.wait_for_gpu`、`sweep.load_experiment`、`overlays.require_in_place_data`、`validate_h5.find_bad(dir) -> list[tuple[Path, str]]`、`paths.resolve`。
- Produces：
  - `build_collect_cmd(conda_env: str, task: str, task_config: str, episodes: int, max_seed: int) -> list[str]`
  - `label_counts(obj, field: str) -> dict[str, int]`：遞迴走訪解析後的 JSON，統計所有名為 `field` 的鍵的值。
  - `minority_warning(counts: dict[str, int], floor: float = 0.35) -> str | None`
  - CLI：`python collect_ovt.py <task> --episodes N --max-seed M`，收集後驗證 hdf5、印出標籤統計與警告。

- [ ] **Step 1: 寫失敗測試**

```python
# agents/tactilebot/tests/test_collect_ovt.py
from pathlib import Path

import collect_ovt as C
import sweep as S


def test_build_collect_cmd():
    cmd = C.build_collect_cmd("UniVTAC-isaac45", "ovt_weight_classify", "demo", 100, 400)
    assert cmd[:6] == ["conda", "run", "-n", "UniVTAC-isaac45", "--no-capture-output", "python"]
    assert cmd[6:] == ["scripts/collect_data.py", "ovt_weight_classify", "demo",
                       "--episode_num", "100", "--max_seed", "400"]


def test_label_counts_is_structure_agnostic():
    obj = {"a": [{"weight_label": "heavy"}, {"x": {"weight_label": "light"}}],
           "weight_label_cfg": "random", "b": {"weight_label": "heavy"}}
    assert C.label_counts(obj, "weight_label") == {"heavy": 2, "light": 1}


def test_minority_warning():
    assert C.minority_warning({"heavy": 50, "light": 50}) is None
    assert "light" in C.minority_warning({"heavy": 80, "light": 20})
    assert C.minority_warning({}) is not None


def test_weight_experiment_configs_load_and_seeds_do_not_overlap_collection():
    """Review focus 5: eval seeds must be far above collection seeds (collect max_seed is 400)."""
    cfg_dir = Path(__file__).resolve().parents[1] / "harness/configs"
    for name in ("ovt_weight.yaml", "ovt_weight_smoke.yaml"):
        exp = S.load_experiment(cfg_dir / name)
        assert exp["base_seed"] >= 5_000_000
        assert exp["data_in_place"] is True and exp["headless"] is False
        assert exp["task_camera"] == {"ovt_weight_classify": "all"}
        assert {r.variant for r in exp["runs"]} == {"vision_only", "tactile", "univtac"}
        assert all(r.task == "ovt_weight_classify" and r.train for r in exp["runs"])
    full = S.load_experiment(cfg_dir / "ovt_weight.yaml")
    assert (full["ep_num"], full["episodes"], full["smoke"]) == (100, 100, False)
    smoke = S.load_experiment(cfg_dir / "ovt_weight_smoke.yaml")
    assert (smoke["ep_num"], smoke["episodes"], smoke["smoke"]) == (5, 2, True)
```

- [ ] **Step 2: 跑測試確認失敗**

Run: `cd /home/asus/Gits/IsaacLab-GR00T/agents/tactilebot && conda run -n env_gr00t python -m pytest tests/test_collect_ovt.py -q`
Expected: FAIL（`ModuleNotFoundError: No module named 'collect_ovt'`）

- [ ] **Step 3: 實作 collect_ovt.py**

```python
# agents/tactilebot/harness/collect_ovt.py
"""Collect scripted-expert demos for an OpenViTac property task with UniVTAC's collect_data.py.

Resumable: UniVTAC records finished seeds in data/<task>/<config>/suc_map.txt, so re-running continues.
Usage: python collect_ovt.py ovt_weight_classify --episodes 100 --max-seed 400
"""
from __future__ import annotations

import argparse
import json
import os
from collections import Counter
from pathlib import Path

import ovt
import paths
import sweep
import validate_h5

DISPLAY = {"DISPLAY": ":0", "XAUTHORITY": "/run/user/1000/gdm/Xauthority",
           "XDG_RUNTIME_DIR": "/run/user/1000", "XDG_SESSION_TYPE": "x11"}


def build_collect_cmd(conda_env: str, task: str, task_config: str, episodes: int, max_seed: int) -> list[str]:
    return ["conda", "run", "-n", conda_env, "--no-capture-output", "python", "scripts/collect_data.py",
            task, task_config, "--episode_num", str(episodes), "--max_seed", str(max_seed)]


def label_counts(obj, field: str) -> dict[str, int]:
    found: Counter = Counter()

    def walk(o):
        if isinstance(o, dict):
            for k, v in o.items():
                if k == field and isinstance(v, str):
                    found[v] += 1
                else:
                    walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)

    walk(obj)
    return dict(found)


def minority_warning(counts: dict[str, int], floor: float = 0.35) -> str | None:
    total = sum(counts.values())
    if not total:
        return "no class labels found in metadata; cannot check class balance"
    name, n = min(counts.items(), key=lambda kv: kv[1])
    if n / total < floor:
        return f"class '{name}' is only {n}/{total} of the demos (< {floor:.0%}); the policy can lean on the majority"
    return None


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("task", help="wrapper task name, e.g. ovt_weight_classify")
    ap.add_argument("--episodes", type=int, default=100)
    ap.add_argument("--max-seed", type=int, default=400)
    ap.add_argument("--task-config", default="demo")
    ap.add_argument("--conda-env", default="UniVTAC-isaac45")
    args = ap.parse_args()
    base = args.task.removeprefix("ovt_")
    if base not in ovt.OVT_TASKS:
        raise SystemExit(f"unknown task {args.task}")
    uroot = paths.resolve("univtac45")
    sweep.wait_for_gpu(9500)
    env = dict(os.environ, **DISPLAY, OMNI_KIT_ACCEPT_EULA="YES", PYTHONUNBUFFERED="1")
    log = paths.resolve("tactilebot") / "var/results/ovt_collect" / f"{args.task}.log"
    rc = sweep.subprocess_runner(build_collect_cmd(args.conda_env, args.task, args.task_config,
                                                   args.episodes, args.max_seed),
                                 uroot, env, log, lambda _l: False)
    data = uroot / "data" / args.task / args.task_config
    bad = validate_h5.find_bad(data / "hdf5")
    n = len(list((data / "hdf5").glob("*.hdf5")))
    print(f"collect rc={rc}; {n} episodes; bad files: {bad}")
    meta = data / "metadata.json"
    if meta.is_file():
        counts = label_counts(json.loads(meta.read_text()), ovt.OVT_TASKS[base])
        print("label counts:", counts)
        warn = minority_warning(counts)
        if warn:
            print("WARNING:", warn)
    if rc != 0 or bad or n < args.episodes:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
```

- [ ] **Step 4: 建立 sweep 設定**

`harness/configs/ovt_weight.yaml`：

```yaml
# OpenViTac weight classification on Isaac Sim 4.5 (spec 2026-10-17). Blocks look identical, only density differs:
# vision_only should sit near 50%. Demos are collected in place by collect_ovt.py (data_in_place).
name: ovt_weight
univtac_key: univtac45
conda_env: UniVTAC-isaac45
task_config: demo
ep_num: 100
episodes: 100
base_seed: 5000000      # collection uses seeds < 1000
data_in_place: true
task_camera: {ovt_weight_classify: all}
gpu_min_free_mb: 11500
headless: false
display: {DISPLAY: ":0", XAUTHORITY: /run/user/1000/gdm/Xauthority, XDG_RUNTIME_DIR: /run/user/1000, XDG_SESSION_TYPE: x11}
runs:
  - {task: ovt_weight_classify, variant: vision_only, train: true}
  - {task: ovt_weight_classify, variant: tactile, train: true}
  - {task: ovt_weight_classify, variant: univtac, train: true}
```

`harness/configs/ovt_weight_smoke.yaml`（同上，改這幾行）：

```yaml
# Smoke: 50 training steps on 5 demos, 2 eval episodes per variant. Proves the whole pipeline before the real run.
name: ovt_weight_smoke
univtac_key: univtac45
conda_env: UniVTAC-isaac45
task_config: demo
ep_num: 5
episodes: 2
base_seed: 5100000
smoke: true
data_in_place: true
task_camera: {ovt_weight_classify: all}
gpu_min_free_mb: 11500
headless: false
display: {DISPLAY: ":0", XAUTHORITY: /run/user/1000/gdm/Xauthority, XDG_RUNTIME_DIR: /run/user/1000, XDG_SESSION_TYPE: x11}
runs:
  - {task: ovt_weight_classify, variant: vision_only, train: true}
  - {task: ovt_weight_classify, variant: tactile, train: true}
  - {task: ovt_weight_classify, variant: univtac, train: true}
```

- [ ] **Step 5: 跑測試確認通過**

Run: `cd /home/asus/Gits/IsaacLab-GR00T/agents/tactilebot && conda run -n env_gr00t python -m pytest tests -q`
Expected: 全部 PASS

- [ ] **Step 6: dry-run 驗證設定**

Run: `cd /home/asus/Gits/IsaacLab-GR00T/agents/tactilebot/harness && conda run -n env_gr00t python sweep.py configs/ovt_weight.yaml --dry-run`
Expected: 印出 3 行 eval 指令，包含 `ovt_weight_classify demo … --start_seed 5000000 --total_num 100`。

- [ ] **Step 7: 確認變更範圍（不提交）**

Run: `cd /home/asus/Gits/IsaacLab-GR00T && git status --short agents/tactilebot`

---

### Task 6: 重量任務正式實驗（操作任務，主控 session 執行）

**Files:** 只產生資料與結果（`engines/sim/UniVTAC-isaac45/data/ovt_weight_classify/`、`agents/tactilebot/var/results/{ovt_weight_smoke,ovt_weight}/`）。

**Interfaces:**
- Consumes: Task 3 的疊加與 P0 通過、Task 5 的 `collect_ovt.py` 與設定。
- Produces：`var/results/ovt_weight/ovt_weight_classify/<variant>/C0/episodes.jsonl`（三個變體各 100 valid episodes），供 Task 7 使用。

- [ ] **Step 1: 收集 100 筆示範（背景工作，開視窗）**

```bash
cd /home/asus/Gits/IsaacLab-GR00T/agents/tactilebot/harness && conda run -n env_gr00t --no-capture-output python collect_ovt.py ovt_weight_classify --episodes 100 --max-seed 400
```
以追蹤的 `run_in_background` 啟動並確認真的在跑。Expected：結束時印出 `collect rc=0; 100 episodes; bad files: []`，以及 `label counts: {'heavy': …, 'light': …}`；若出現 `WARNING: class …` 先回報使用者再決定是否補收集。收集失敗率過高（log 的 `failed`／`error`）時，停止並回報，不調整物理參數。

- [ ] **Step 2: smoke（50 步訓練 + 每個變體 2 個評估 episode）**

```bash
cd /home/asus/Gits/IsaacLab-GR00T/agents/tactilebot/harness && conda run -n env_gr00t --no-capture-output python sweep.py configs/ovt_weight_smoke.yaml
```
Expected：三個變體都完成訓練（`policy_last.ckpt` 存在）與 2 個 valid 評估 episode，`var/results/ovt_weight_smoke/…/episodes.jsonl` 各有 2 行。若 ACT 因 `state_dim`（8 vs 9）、相機名稱或維度不符失敗：依 Phase A 的 `rename_cameras.py`／overlay 經驗診斷，修正限於 overlay 層，在 ledger 記 Ruling；無法在 overlay 解決時回報使用者。

- [ ] **Step 3: 正式訓練與評估（背景工作，可續跑）**

```bash
cd /home/asus/Gits/IsaacLab-GR00T/agents/tactilebot/harness && conda run -n env_gr00t --no-capture-output python sweep.py configs/ovt_weight.yaml
```
訓練約 8.8 GB、評估約 9.8 GB；最多同時 2 個 GPU 工作，因此可以把三個變體分成兩個 sweep 同時跑（`--only task=ovt_weight_classify variant=vision_only` 等），不要超過兩個。中斷後重跑同一個指令會續跑。

- [ ] **Step 4: 確認完成**

```bash
cd /home/asus/Gits/IsaacLab-GR00T/agents/tactilebot/harness && conda run -n env_gr00t python summarize.py --exp ovt_weight
```
Expected：三個變體各 100 valid episodes；error 不超過 5。

---

### Task 7: gate_report_ovt.py — 判定報告

**Files:**
- Create: `agents/tactilebot/harness/gate_report_ovt.py`
- Test: `agents/tactilebot/tests/test_gate_report_ovt.py`

**Interfaces:**
- Consumes: `summarize.collect(results_dir) -> dict[(task, variant, cond), Rate | str]`、`summarize.resolve_out(out, exps, force, var_dir) -> Path`、`ovt_gate.weight_gate`、`stats.Rate`、`collect_ovt.minority_warning`。
- Produces：`build_report(rates: dict, exp_name: str, tasks: list[str], today: str, label_counts: dict[str, dict[str, int]] | None = None) -> str`；CLI：`python gate_report_ovt.py --exp ovt_weight [--exp ovt_hardness …] [--force]`，寫入 `var/reports/ovt_property_gate_<exps>_<YYYYMMDD>.md`。

- [ ] **Step 1: 寫失敗測試**

```python
# agents/tactilebot/tests/test_gate_report_ovt.py
import gate_report_ovt as R
from stats import Rate

T = "ovt_weight_classify"


def rates(v, t, u):
    return {(T, "vision_only", "C0"): Rate(v, 100), (T, "tactile", "C0"): Rate(t, 100),
            (T, "univtac", "C0"): Rate(u, 100)}


def test_report_has_table_and_decision():
    md = R.build_report(rates(50, 80, 55), "ovt_weight", [T], "2026-10-20",
                        {T: {"heavy": 48, "light": 52}})
    assert "| vision_only |" in md and "50/100" in md and "95% CI" in md
    assert "necessary" in md
    assert "heavy: 48" in md


def test_report_flags_invalid_and_does_not_claim_necessary():
    md = R.build_report(rates(80, 100, 100), "ovt_weight", [T], "2026-10-20")
    assert "invalid" in md
    assert "觸覺必要" not in md.split("判定")[-1]


def test_non_weight_task_gets_numbers_only():
    t = "ovt_hardness_classify"
    r = {(t, "vision_only", "C0"): Rate(70, 100), (t, "tactile", "C0"): Rate(99, 100)}
    md = R.build_report(r, "ovt_hardness", [t], "2026-10-20")
    assert "僅報告數字" in md and "necessary" not in md


def test_incomplete_combo_is_marked_missing():
    md = R.build_report({(T, "vision_only", "C0"): Rate(50, 100)}, "ovt_weight", [T], "2026-10-20")
    assert "尚無結果" in md and "uncertain" in md
```

- [ ] **Step 2: 跑測試確認失敗**

Run: `cd /home/asus/Gits/IsaacLab-GR00T/agents/tactilebot && conda run -n env_gr00t python -m pytest tests/test_gate_report_ovt.py -q`
Expected: FAIL（`ModuleNotFoundError: No module named 'gate_report_ovt'`）

- [ ] **Step 3: 實作**

```python
# agents/tactilebot/harness/gate_report_ovt.py
"""Write var/reports/ovt_property_gate_<exps>_<YYYYMMDD>.md from the sweep results (numbers only; the prose stays within the data)."""
from __future__ import annotations

import argparse
import json
from datetime import date
from pathlib import Path

import collect_ovt
import ovt
import ovt_gate
import paths
import stats as S
import summarize

VARIANTS = ("vision_only", "tactile", "univtac")


def _table(rates: dict, task: str) -> list[str]:
    lines = ["| 變體 | 成功／總數 | 成功率 | 95% CI |", "|---|---|---|---|"]
    for v in VARIANTS:
        r = rates.get((task, v, "C0"))
        if isinstance(r, S.Rate) and r.n:
            lo, hi = r.ci
            lines.append(f"| {v} | {r.success}/{r.n} | {r.p:.0%} | {lo:.0%}–{hi:.0%} |")
        else:
            lines.append(f"| {v} | 尚無結果 | – | – |")
    return lines


def build_report(rates: dict, exp_name: str, tasks: list[str], today: str,
                 label_counts: dict[str, dict[str, int]] | None = None) -> str:
    out = [f"# OpenViTac 性質辨識任務結果（{exp_name}，{today}）", "",
           "平台：UniVTAC-isaac45（Isaac Sim 4.5），ACT，每個任務 100 筆腳本示範，每組 100 個評估 episode，"
           "95% 區間為 Wilson 區間。", ""]
    for task in tasks:
        out += [f"## {task}", ""] + _table(rates, task) + [""]
        counts = (label_counts or {}).get(task)
        if counts:
            out += ["收集的示範標籤分布：" + "、".join(f"{k}: {v}" for k, v in sorted(counts.items())), ""]
            warn = collect_ovt.minority_warning(counts)
            if warn:
                out += [f"> 警告：{warn}", ""]
        if task == "ovt_weight_classify":
            sub = {v: r for v in VARIANTS if isinstance(r := rates.get((task, v, "C0")), S.Rate)}
            g = ovt_gate.weight_gate(sub)
            out += ["### 判定", "", f"- 結果：**{g.decision}**"] + [f"- {x}" for x in g.reasons] + [""]
        else:
            out += ["僅報告數字：此任務有視覺洩漏的可能，不套用判定。", ""]
    return "\n".join(out)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--exp", action="append", required=True)
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args()
    tb = paths.resolve("tactilebot")
    rates: dict = {}
    for exp in args.exp:
        rates.update(summarize.collect(tb / "var/results" / exp))
    tasks = sorted({k[0] for k in rates})
    uroot = paths.resolve("univtac45")
    counts = {}
    for t in tasks:
        meta = uroot / "data" / t / "demo" / "metadata.json"
        base = t.removeprefix("ovt_")
        if meta.is_file() and base in ovt.OVT_TASKS:
            counts[t] = collect_ovt.label_counts(json.loads(meta.read_text()), ovt.OVT_TASKS[base])
    today = date.today().isoformat()
    out = tb.parent.parent / "var/reports" / f"ovt_property_gate_{today.replace('-', '')}.md"
    out = summarize.resolve_out(out, args.exp, args.force, out.parent)
    out.write_text(build_report(rates, "+".join(args.exp), tasks, today, counts))
    print(out)


if __name__ == "__main__":
    main()
```

注意：`summarize.resolve_out(out, exps, force, var_dir)` 已存在，傳入明確 `out` 時，已存在的檔案會被拒絕，除非 `--force`。若 `tb.parent.parent / "var/reports"` 不是 repo 的 `var/reports`，改用 `paths.repo_root() / "var/reports"`（先確認路徑：`agents/tactilebot` → `parent.parent` 是 repo root）。

- [ ] **Step 4: 跑測試確認通過**

Run: `cd /home/asus/Gits/IsaacLab-GR00T/agents/tactilebot && conda run -n env_gr00t python -m pytest tests -q`
Expected: 全部 PASS。`test_report_flags_invalid…` 的最後一個斷言檢查「判定」之後的段落不含「觸覺必要」；若報告文字格式使該斷言失去意義，調整斷言使其確實檢查判定段落。

- [ ] **Step 5: 用 Task 6 的真實結果產生報告**

Run: `cd /home/asus/Gits/IsaacLab-GR00T/agents/tactilebot/harness && conda run -n env_gr00t python gate_report_ovt.py --exp ovt_weight`
Expected：印出 `var/reports/ovt_property_gate_<exps>_<YYYYMMDD>.md`；人工檢查表格數字與 `episodes.jsonl` 一致、判定文字沒有超出資料能支持的程度。

- [ ] **Step 6: 確認變更範圍（不提交）**

Run: `cd /home/asus/Gits/IsaacLab-GR00T && git status --short`

---

### Task 8: 硬度、粗糙度設定、README 與收尾

**Files:**
- Create: `agents/tactilebot/harness/configs/ovt_hardness.yaml`、`ovt_roughness.yaml`
- Modify: `agents/tactilebot/README.md`
- Modify: `agents/tactilebot/tests/test_collect_ovt.py`（設定檢查）

**Interfaces:**
- Consumes: `sweep.load_experiment`、`ovt.OVT_TASKS`。
- Produces：兩個可直接執行的 sweep 設定（`ovt_hardness_classify`、`ovt_roughness_classify`；**只有在 Task 7 的重量判定不是 `invalid` 時才執行**，執行前先向使用者確認）。

- [ ] **Step 1: 寫失敗測試**（加到 `tests/test_collect_ovt.py`）

```python
def test_hardness_and_roughness_configs():
    cfg_dir = Path(__file__).resolve().parents[1] / "harness/configs"
    for name, task in (("ovt_hardness.yaml", "ovt_hardness_classify"),
                       ("ovt_roughness.yaml", "ovt_roughness_classify")):
        exp = S.load_experiment(cfg_dir / name)
        assert exp["task_camera"] == {task: "all"} and exp["data_in_place"] is True
        assert exp["base_seed"] >= 5_000_000 and exp["headless"] is False
        assert {r.task for r in exp["runs"]} == {task}
        assert {r.variant for r in exp["runs"]} == {"vision_only", "tactile", "univtac"}
```

- [ ] **Step 2: 跑測試確認失敗**

Run: `cd /home/asus/Gits/IsaacLab-GR00T/agents/tactilebot && conda run -n env_gr00t python -m pytest tests/test_collect_ovt.py -q`
Expected: FAIL（找不到 `ovt_hardness.yaml`）

- [ ] **Step 3: 建立設定**

`ovt_hardness.yaml`：把 `ovt_weight.yaml` 複製後，`name: ovt_hardness`、`base_seed: 5200000`、所有 `ovt_weight_classify` 換成 `ovt_hardness_classify`，檔頭註解改為「OpenViTac hardness classification（軟：UIPC StableNeoHookean，硬：剛體；有視覺洩漏，只報數字）」。`ovt_roughness.yaml`：同樣 `name: ovt_roughness`、`base_seed: 5300000`、任務換成 `ovt_roughness_classify`，註解為「OpenViTac roughness classification（光滑 vs 粗糙網格；有視覺洩漏，只報數字）」。

- [ ] **Step 4: 更新 README**

在 `agents/tactilebot/README.md` 的「實驗」章節後新增「OpenViTac 性質辨識」章節，內容用繁體中文，包含：目的與 spec 連結；授權限制（OpenViTac 無 LICENSE，只用本機 symlink）；以及下列可直接複製的指令（每個一個區塊）：

```bash
cd engines/sim && git clone https://github.com/FVL-Repo/OpenViTac.git OpenViTac && git -C OpenViTac checkout a3f4280
```
```bash
cd agents/tactilebot/harness && conda run -n env_gr00t python prepare_ovt.py weight_classify
```
```bash
cd agents/tactilebot/harness && conda run -n env_gr00t --no-capture-output python collect_ovt.py ovt_weight_classify --episodes 100 --max-seed 400
```
```bash
cd agents/tactilebot/harness && conda run -n env_gr00t --no-capture-output python sweep.py configs/ovt_weight_smoke.yaml
```
```bash
cd agents/tactilebot/harness && conda run -n env_gr00t --no-capture-output python sweep.py configs/ovt_weight.yaml
```
```bash
cd agents/tactilebot/harness && conda run -n env_gr00t python gate_report_ovt.py --exp ovt_weight
```

並在「注意事項」補上：產生的檔案（`engines/sim/UniVTAC-isaac45/envs/{weight_classify,ovt_weight_classify}.py`、`assets/objects/roughness_task`、`policy/ACT/task_settings.json` 合併檔）都未追蹤；收集資料就地放在 `engines/sim/UniVTAC-isaac45/data/<task>/demo/`；`suc_map.txt` 會跳過失敗的 seed，暫時性失敗後重新收集前先刪掉該目錄；判定規則與有效性檢查摘要。

- [ ] **Step 5: 跑全部測試**

Run: `cd /home/asus/Gits/IsaacLab-GR00T/agents/tactilebot && conda run -n env_gr00t python -m pytest tests -q`
Expected: 全部 PASS

- [ ] **Step 6: 確認變更範圍（不提交）**

Run: `cd /home/asus/Gits/IsaacLab-GR00T && git status --short`
Expected: 受追蹤檔案只有 `workspace.yaml`、`agents/tactilebot/{README.md,harness/overlays.py,harness/sweep.py}`（已修改）；其餘為未追蹤的新檔案。

---

## 自我檢查（寫完後執行）

- Spec 覆蓋：§3 架構（Task 1、3）、§4 資料與 P0（Task 3、5、6）、§5 訓練（Task 5 設定、Task 6）、§6 判定（Task 4、7）、§7 順序（Task 6→8）、§8 錯誤處理（Task 3 Step 8、Task 6 Step 1–2）、§9 測試（各任務）、§10 授權（Global Constraints、Task 1、8）、§11 交付物（Task 7、8）。
- 資料位置偏離：spec §3 寫 `datasets/ovt/`；因 `process_data.py` 以 `rglob('*.hdf5')` 讀 `data/<task>/<config>`，收集資料就地保留於 `engines/sim/UniVTAC-isaac45/data/<task>/demo/`（未追蹤），避免搬移與 symlink 衝突。執行者在 ledger 記錄為 Ruling。
