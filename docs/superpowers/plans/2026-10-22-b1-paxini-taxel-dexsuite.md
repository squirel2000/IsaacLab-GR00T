# B1：Dexsuite PaXini taxel 模型與觸覺表徵比較 實作計畫

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 在 Isaac Lab 2.3.2 的 Dexsuite（Kuka＋Allegro）上，以類 PaXini 的光線深度 taxel 模型取代指尖 ContactSensor 觀測，並用 RL 比較五種觸覺表徵（R0–R4）。

**Architecture:** 以 Bench2Dex 官方的 `TacmapSensor`（`MultiMeshRayCaster` 子類，唯讀引用）掛在 Allegro 四個指尖連桿上，每指尖 8×8 網格去四角共 52 個 taxel；感測皮膚比剛體碰撞面往外偏 `skin_h`，物體進入皮膚層就產生穿入深度；深度經彈性力與摩擦錐合成 3 軸 taxel 力；表徵轉換層把同一份 `[4,52,3]` 轉成 R0–R4 觀測，其餘 Dexsuite 設定（含獎勵所用的官方 ContactSensor）完全不變。

**Tech Stack:** Python 3.11、PyTorch 2.7、Isaac Sim 5.1、Isaac Lab v2.3.2（`engines/sim/b2d/IsaacLab`）、rsl-rl-lib 3.1.2、numpy、pyyaml、pytest。

**Spec:** `docs/superpowers/specs/2026-10-22-b1-paxini-taxel-dexsuite-design.md`

## Global Constraints

- 不修改 IsaacLab 與官方 Bench2Dex 的任何檔案；所有程式在 `agents/tactilebot/dexsuite_taxel/`（以環境設定子類別與 gym 註冊疊加）。
- 不 `git commit`（使用者自行檢視後提交）。
- 每指尖 taxel 數 = 8×8 網格去四角（每角去 3 格：`min(i,7-i)+min(j,7-j) < 2`）= **52**；四指（`index`、`middle`、`ring`、`thumb`）；輸出 `[4, 52, 3]`。
- 表徵維度：R0 = 0、R1 = 12、R2 = 208、R3 = 624、R4 = 20（`4×(3+2)`）。
- PaXini 範圍：法向 0–25 N、切向 ±10 N、量化 0.01 N。
- 驗證門檻（先於實作訂定，不可放寬）：感測器 0 ≤ 間隙 ≤ `skin_h` 時整張深度圖與解析模型最大誤差 ≤ 0.1 mm，間隙 > `skin_h` 時全為 0；R1b 與 R1 每指尖合力在接觸時間點的皮爾森相關 ≥ 0.9；加入 TaxelSensor 後 4096 環境的步進速度 ≥ R1 基準的 70%；R1 成功率落在官方重跑範圍內（否則停止比較）；R0 成功率明顯低於 R1（否則記為裁決並調整任務難度）。
- 每組（任務×表徵）3 個 seed；以 seed 範圍與 bootstrap 信賴區間報告，不以單一 seed 下結論。
- 4090 模擬／訓練不需視窗（Dexsuite 是無相機的 headless RL）；Pegasus 只用一張 GPU，結束後依「清理規則」清除遠端 checkpoint 與結果。
- 單元測試指令（工作目錄為 repo 根目錄）：`/home/asus/miniforge3/envs/env_b2d/bin/python -m pytest agents/tactilebot/dexsuite_taxel/tests -q -p no:cacheprovider`；需要 Isaac 的腳本用 `env_dexsuite`（Task 0 建立）。

## 計畫階段的裁決（與 spec 的差異或補充）

1. **用官方 `TacmapSensor` 而不是自寫光線感測器。** 它是 `MultiMeshRayCaster` 子類，已支援多環境（`view.count`）、輸出 `distance_along_normal_m` 與 `contact_mask`、有 `pts_offsets`（沿法線偏移）。以 `sys.path` 引用 `engines/sim/b2d/Bench2Dex/collector/tacmap_sensor`，不複製、不修改。Task 0 驗證它能放進 Dexsuite 的 `InteractiveScene`（4096 環境、多物件）；若不行，裁決改為自寫子類別（只覆寫取樣迴圈）。
2. **taxel 網格借用官方的 72×72 npy 格式**：官方感測器固定把輸出量化並套高斯模糊（核大小 `max(1, 9 // resolution_step)`）。令 `native_resolution = 72`、`resolution_step = 9`，核大小為 1、影像為 8×8，感測器從 72×72 的 npy 以 `[::9, ::9]` 取出 8×8 個點。我們輸出的 72×72 陣列是把 8×8 taxel 網格每格重複 9×9，使 `[::9, ::9]` 剛好等於 taxel 網格。四個被去掉的角格仍會被計算，下游以遮罩丟棄。
3. **皮膚偏移方向**：官方在 `pts = pts*scale + pts_offsets*nrms` 中把點沿（朝內的）法線移動，所以我們令 `pts_offsets = -skin_h`（正的皮膚厚度），皮膚面在剛體碰撞面外側；物體只要進入皮膚層（距碰撞面小於 `skin_h`）就會產生深度 = 穿入量 / cos θ，接觸剛體時深度 = `skin_h`。
4. **指尖形狀用參數化曲面（圓柱＋半球）而不是讀 mesh。** Allegro 的指尖 mesh 在遠端 Nucleus 資產裡，取得不穩定；taxel 座標改由一個參數化指尖形狀（半徑、直線段長度、軸向、指腹方向）解析產生，參數在 Task 0 從實際碰撞形狀量測並填入設定檔。
5. **自寫 `train_taxel.py`**（移植官方 `scripts/reinforcement_learning/rsl_rl/train.py`、去掉 hydra）：因為官方腳本在 AppLauncher 之後才匯入 `isaaclab_tasks`，我們的 gym 註冊沒有掛點；自寫腳本在 AppLauncher 之後匯入我們的註冊模組。
6. **官方成功判準**：`position_error < 0.05`（reorient 另加 `orientation_error < 0.5`），取自 `mdp/commands/pose_commands.py`；評估腳本以回合結束前一步的指令 metrics 判定。
7. **Allegro 觸覺連桿**：官方 ContactSensor 掛在 `ee_link/{index,middle,ring,thumb}_link_3`，我們的 taxel 感測器掛在同樣的連桿，獎勵 `good_finger_contact` 仍用官方 ContactSensor（所有表徵共用，確保只有觀測不同）。

## Review Focus

- **corner 遮罩與指尖順序**：遮罩後恰為 52；`index/middle/ring/thumb` 順序在 npy、感測器、表徵三處一致，順序錯誤會讓表徵被打亂但訓練仍會跑。
- **單位與符號**：npy 為 mm、`correction_scale = 1e-3`；`pts_offsets` 為負；法線朝內；錯一個就會變成零訊號或常數訊號。測試要能偵測。
- **R0 的觀測確實移除**（維度 0），其餘表徵的維度與歷史長度（5）相乘後與設定一致。
- **R1 不經 taxel 模型**（官方 ContactSensor），R1b 才經過；兩者不得共用同一條計算路徑。
- **切向力的邊界**：`|v_t| = 0` 時為 0（不得除以 0 產生 NaN）；`F_n = 0` 時 `F_t = 0`；輸出裁在 ±10 N。
- **多環境隔離**：4096 環境各自物體不同（多資產），taxel 讀數不得跨環境洩漏（Task 6 門檻 3 對所有環境逐步比對官方 ContactSensor，洩漏會使相關係數下降）。
- **評估成功率的取樣時機**：回合結束重置後 metrics 會被清掉，必須取結束前一步。

---

## File Structure

| 檔案（`agents/tactilebot/dexsuite_taxel/` 下） | 責任 |
|---|---|
| `__init__.py`、`conftest.py`、`paths.py` | 套件、測試路徑、固定路徑 |
| `configs/taxel.yaml` | 指尖形狀、網格、皮膚與力參數、四指連桿 |
| `layout.py` | 參數化指尖曲面的 taxel 位置與法線、角格遮罩、72×72 npy 產生 |
| `taxel_force.py` | 深度 → 法向力、摩擦錐切向力、量化、雜訊（純 torch） |
| `oracle.py` | 平板按壓的解析深度模型（純 numpy，按壓測試的基準） |
| `representations.py` | R2/R3/R4/R1b 的轉換（純 torch） |
| `taxel_obs.py` | 讀感測器、合成力、輸出各表徵的 ObsTerm 函式（Isaac） |
| `env_cfg.py`、`register.py` | 環境設定子類別（每個表徵×任務）與 gym 註冊（Isaac） |
| `press_test.py`、`check_press.py` | 按壓測試腳本與驗收（Isaac／純 python） |
| `train_taxel.py`、`eval_policy.py` | 訓練與評估腳本（Isaac） |
| `analyze.py` | 彙整、bootstrap 信賴區間、報告（純 python） |
| `scripts/run_matrix.sh` | 依矩陣排程訓練與評估 |
| `README.md`、`tests/`、`assets/`、`var/` | 說明、單元測試、taxel npy、證據 |

---

### Task 0: 環境、基準與可行性驗證（先導任務，決定後續參數）

**Files:**
- Create: `agents/tactilebot/dexsuite_taxel/` 骨架（`__init__.py`、`conftest.py`、`paths.py`、`configs/taxel.yaml` 初稿、`var/spike/`）、`scripts/spike_baseline.sh`、`scripts/spike_sensor.py`
- Produces: `var/spike/SPIKE_REPORT.md`（裁決表）；`configs/taxel.yaml` 的實測參數

**Interfaces:**
- Produces: `env_dexsuite`（含 isaaclab、isaaclab_assets、isaaclab_tasks、isaaclab_rl、rsl-rl-lib 3.1.2）；`paths.{PKG,REPO_ROOT,B2D_BENCH,ISAACLAB_SRC,ASSETS,VAR}`；`taxel.yaml` 的鍵（見 Task 1）。

- [ ] **Step 1: 建骨架與路徑**

```bash
mkdir -p agents/tactilebot/dexsuite_taxel/{configs,tests,assets,var/spike,scripts}
touch agents/tactilebot/dexsuite_taxel/__init__.py agents/tactilebot/dexsuite_taxel/tests/__init__.py
```

`agents/tactilebot/dexsuite_taxel/paths.py`：

```python
from pathlib import Path

PKG = Path(__file__).resolve().parent
REPO_ROOT = PKG.parents[2]
B2D_BENCH = REPO_ROOT / "engines/sim/b2d/Bench2Dex"
ISAACLAB_SRC = REPO_ROOT / "engines/sim/b2d/IsaacLab/source"
ASSETS = PKG / "assets"
VAR = PKG / "var"
CONFIG = PKG / "configs/taxel.yaml"
```

`agents/tactilebot/dexsuite_taxel/conftest.py`：

```python
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))                                        # `dexsuite_taxel` importable
sys.path.insert(0, str(HERE.parents[2] / "engines/sim/b2d/Bench2Dex"))      # official collector.* (read-only)
```

- [ ] **Step 2: 檢查磁碟並複製環境**

Run: `df -h /home/asus | tail -1; du -sh /home/asus/miniforge3/envs/env_b2d`
Expected: 可用空間 ≥ 環境大小的 2 倍。不足就停下回報（不要刪任何東西）。

Run:
```bash
conda create -y --clone env_b2d -n env_dexsuite 2>&1 | tail -2
E=/home/asus/miniforge3/envs/env_dexsuite/bin/python
S=/home/asus/Gits/IsaacLab-GR00T/engines/sim/b2d/IsaacLab/source
$E -m pip install --no-deps -e $S/isaaclab_assets -e $S/isaaclab_tasks -e $S/isaaclab_rl 2>&1 | tail -2
$E -m pip install "rsl-rl-lib==3.1.2" 2>&1 | tail -2
```
Expected: `Successfully installed`；`$E -m pip list | grep -i "isaaclab\|rsl"` 看到 isaaclab 0.54.x（來自 `b2d/IsaacLab`）、isaaclab_assets、isaaclab_tasks、isaaclab_rl、rsl-rl-lib 3.1.2。若 `--no-deps` 缺依賴（例如 `hydra-core`、`tensorboard`），逐一 `pip install` 並記進 ledger。

- [ ] **Step 3: 基準吞吐量（官方 Reorient，R1）**

`agents/tactilebot/dexsuite_taxel/scripts/spike_baseline.sh`：

```bash
#!/usr/bin/env bash
# usage: spike_baseline.sh <num_envs> <iterations> <out_log>
set -euo pipefail
E=/home/asus/miniforge3/envs/env_dexsuite/bin/python
R=/home/asus/Gits/IsaacLab-GR00T/engines/sim/b2d/IsaacLab
cd $R
OMNI_KIT_ACCEPT_EULA=YES ACCEPT_EULA=Y $E scripts/reinforcement_learning/rsl_rl/train.py \
  --task Isaac-Dexsuite-Kuka-Allegro-Reorient-v0 --headless --num_envs "$1" --max_iterations "$2" --seed 1 > "$3" 2>&1
```

Run:
```bash
cd /home/asus/Gits/IsaacLab-GR00T
bash agents/tactilebot/dexsuite_taxel/scripts/spike_baseline.sh 4096 30 agents/tactilebot/dexsuite_taxel/var/spike/baseline_4096.log
grep -a "Learning iteration\|Computation:\|Mean reward\|Iteration time\|Total time" agents/tactilebot/dexsuite_taxel/var/spike/baseline_4096.log | tail -8
nvidia-smi --query-gpu=memory.used --format=csv,noheader
```
Expected: 30 個迭代完成；記下 `Computation: N steps/s` 與每迭代秒數，估算 15000 迭代的總時數 = `15000 × s/iter / 3600`。**把數字寫進 `var/spike/SPIKE_REPORT.md`。** 若估計 > 24 小時／run，在報告標「需使用者決定迭代數」（見 Step 7）。若啟動失敗：貼出錯誤並以 systematic-debugging 處理（常見：缺依賴、`pxr` 需要先啟動 AppLauncher、資產從 Nucleus 下載逾時）。

- [ ] **Step 4: 量測 Allegro 指尖形狀與連桿座標系**

`agents/tactilebot/dexsuite_taxel/scripts/spike_sensor.py`（第一部分：列出連桿與碰撞形狀，第二部分：把官方 `TacmapSensor` 放進場景）：

```python
"""Spike: (a) print Allegro fingertip link frames/collision shapes; (b) verify the official TacmapSensor works as a scene sensor
in the Dexsuite env with many envs and the multi-asset object. Run headless in env_dexsuite."""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, "/home/asus/Gits/IsaacLab-GR00T/engines/sim/b2d/Bench2Dex")
from isaaclab.app import AppLauncher

ap = argparse.ArgumentParser()
ap.add_argument("--num_envs", type=int, default=64)
AppLauncher.add_app_launcher_args(ap)
args = ap.parse_args()
app = AppLauncher(args).app

import torch                                                                    # noqa: E402
from pxr import UsdGeom                                                         # noqa: E402
import omni.usd                                                                 # noqa: E402
from isaaclab.envs import ManagerBasedRLEnv                                     # noqa: E402
import isaaclab_tasks                                                           # noqa: F401,E402
from isaaclab_tasks.utils.parse_cfg import parse_env_cfg                        # noqa: E402

cfg = parse_env_cfg("Isaac-Dexsuite-Kuka-Allegro-Reorient-v0", device="cuda:0", num_envs=args.num_envs)
env = ManagerBasedRLEnv(cfg)
env.reset()
robot = env.scene["robot"]
print("BODY_NAMES", robot.body_names)
stage = omni.usd.get_context().get_stage()
for link in ("index_link_3", "middle_link_3", "ring_link_3", "thumb_link_3"):
    path = f"/World/envs/env_0/Robot/ee_link/{link}"
    prim = stage.GetPrimAtPath(path)
    print("LINK", link, "valid", prim.IsValid())
    for p in stage.Traverse():
        s = str(p.GetPath())
        if s.startswith(path) and p.GetTypeName() in ("Mesh", "Cube", "Sphere", "Capsule", "Cylinder"):
            bbox = UsdGeom.Imageable(p).ComputeLocalBound(0.0, "default").ComputeAlignedBox()
            print("  SHAPE", s.split("/")[-1], p.GetTypeName(), "min", tuple(round(x, 4) for x in bbox.GetMin()),
                  "max", tuple(round(x, 4) for x in bbox.GetMax()))
body_idx = robot.body_names.index("index_link_3")
print("INDEX_LINK3_POS_B", (robot.data.body_link_pos_w[0, body_idx] - robot.data.root_link_pos_w[0]).tolist())
print("INDEX_LINK3_QUAT_W", robot.data.body_link_quat_w[0, body_idx].tolist())
app.close()
```

Run: `cd /home/asus/Gits/IsaacLab-GR00T && OMNI_KIT_ACCEPT_EULA=YES ACCEPT_EULA=Y /home/asus/miniforge3/envs/env_dexsuite/bin/python agents/tactilebot/dexsuite_taxel/scripts/spike_sensor.py --headless --num_envs 16 2>&1 | grep -a "BODY_NAMES\|LINK\|SHAPE\|INDEX_LINK3" | tee agents/tactilebot/dexsuite_taxel/var/spike/links.txt`
Expected: 看到四個指尖連桿的碰撞形狀（多半是 Mesh／Capsule）與其局部包圍盒。**依輸出決定並寫進 `taxel.yaml` 的 `shape`：** `radius`（包圍盒短邊的一半）、`straight_length`（直線段）、`axis`（指尖長軸，連桿座標系）、`pad_dir`（指腹方向，朝向另一指的方向，連桿座標系）、`base`（圓柱起點）。拇指與其他三指的軸向可能不同：逐指填 `shape`。記錄每個數字的依據於 `SPIKE_REPORT.md`。

- [ ] **Step 5: 驗證官方 `TacmapSensor` 能作為場景感測器（4096 環境、多資產物件）**

在 `spike_sensor.py` 同目錄新增 `scripts/spike_tacmap_scene.py`（先產生測試 npy 再把感測器加進環境設定）。測試 npy 用 Task 1 的 `layout.py`，所以本步驟在 Task 1 完成之後再執行；先把此步驟記在 ledger，Task 1 完成後回來完成（見 Task 3 Step 1，它包含完整程式）。**本步驟的通過條件**寫在 Task 3 Step 1 的 Expected。

- [ ] **Step 6: （可選）Pegasus H100 可行性**

只有在使用者要求或 4090 吞吐量不足時才做。做法：把 `spike_baseline.sh` 以 `pg` 上傳執行（Pegasus 的 `venv_b2d_isaac` 已有 Isaac Lab v2.3.2，需確認 `isaaclab_tasks`、`rsl-rl-lib`），只用一張 GPU，結束後清理。結果寫進報告。

- [ ] **Step 7: 寫 `SPIKE_REPORT.md` 並裁決**

報告至少包含：每迭代秒數與估計總時數（4090）、GPU 記憶體、Allegro 指尖形狀參數與依據、官方 Dexsuite 成功率重跑計畫（在 Task 6 執行）。若估計總時數使「30 次訓練」超過 10 天，**停下並請使用者決定**：降低迭代數、降低 seed 數，或使用 Pegasus。其餘情況照原計畫。

- [ ] **Step 8: ledger 記錄**（`.superpowers/sdd/2026-10-22-b1-paxini-taxel-dexsuite/progress.md`：Task 0 完成、吞吐量、形狀參數、裁決。）

---

### Task 1: taxel 布局（參數化指尖曲面 → 位置、法線、遮罩、72×72 npy）

**Files:**
- Create: `agents/tactilebot/dexsuite_taxel/layout.py`、`tests/test_layout.py`
- Modify: `agents/tactilebot/dexsuite_taxel/configs/taxel.yaml`（完整版）

**Interfaces:**
- Produces: `layout.FingertipShape`（dataclass：`radius, straight_length, axis, pad_dir, base`，皆為 float 或長度 3 的 list）；`layout.keep_mask(rows=8, cols=8, cut=2) -> np.ndarray[8,8] bool`；`layout.tip_surface(shape, rows=8, cols=8, theta_span_deg=60.0, s_start_frac=0.2) -> (points[8,8,3], normals_out[8,8,3])`（連桿座標系，公尺）；`layout.to_official_npy(points, normals_out, native=72, step=9) -> (points_mm[72,72,3] float32, normals_in[72,72,3] float32)`；`layout.write_assets(cfg, out_dir) -> dict`（寫 `taxel_{finger}_point.npy`、`taxel_{finger}_normal.npy`、`taxel_layout.npz`（`points`、`normals_out`、`mask`，鍵為各指）與 `manifest.json`）。

- [ ] **Step 1: 完整 `taxel.yaml`**

`agents/tactilebot/dexsuite_taxel/configs/taxel.yaml`（`shape` 的數字以 Task 0 Step 4 量測值取代；下列為 Allegro 指尖的初始估計，**必須用量測值覆寫並在 ledger 記錄**）：

```yaml
fingers: [index, middle, ring, thumb]        # order is part of the interface (npy, sensors, representations)
link_for:
  index: index_link_3
  middle: middle_link_3
  ring: ring_link_3
  thumb: thumb_link_3
grid: {rows: 8, cols: 8, theta_span_deg: 60.0, s_start_frac: 0.2, corner_cut: 2}   # keep if min(i,7-i)+min(j,7-j) >= corner_cut -> 52
shape:                                       # fingertip frame = link frame; fill from var/spike/links.txt
  default: {radius: 0.0085, straight_length: 0.020, axis: [0.0, 0.0, 1.0], pad_dir: [1.0, 0.0, 0.0], base: [0.0, 0.0, 0.0]}
  thumb:   {radius: 0.0085, straight_length: 0.020, axis: [0.0, 0.0, 1.0], pad_dir: [1.0, 0.0, 0.0], base: [0.0, 0.0, 0.0]}
native_resolution: 72
resolution_step: 9
correction_scale: 0.001                      # npy points are in mm
skin_h: 0.0015                               # sensing skin thickness outside the rigid shell (m); sweep 0.5-3 mm in Task 3
max_distance: 0.015
force:
  k_n: 5000.0                                # N per m of depth; tuned so a typical grasp lands in 0-25 N
  f_n_max: 25.0
  mu: 0.8
  c: 200.0                                   # N per (m/s) tangential slip gain
  f_t_max: 10.0
  step: 0.01                                 # quantisation (N)
  binary_threshold: 0.1                      # N, R2 contact threshold
noise: {enabled: false, sigma: 0.0, hysteresis: 0.0, dead_fraction: 0.0, gain_sigma: 0.0}
```

- [ ] **Step 2: 寫會失敗的測試**

`agents/tactilebot/dexsuite_taxel/tests/test_layout.py`：

```python
import json

import numpy as np
import pytest

from dexsuite_taxel import layout
from dexsuite_taxel.paths import CONFIG
import yaml


def _shape(**kw):
    base = dict(radius=0.009, straight_length=0.02, axis=[0, 0, 1.0], pad_dir=[1.0, 0, 0], base=[0, 0, 0])
    base.update(kw)
    return layout.FingertipShape(**base)


def test_keep_mask_has_52_cells_and_cuts_four_symmetric_corners():
    m = layout.keep_mask(8, 8, 2)
    assert m.shape == (8, 8) and int(m.sum()) == 52
    assert not m[0, 0] and not m[0, 1] and not m[1, 0]                    # corner cut, 3 cells
    assert m[0, 2] and m[2, 0] and m[3, 3]
    assert np.array_equal(m, m[::-1]) and np.array_equal(m, m[:, ::-1])


def test_tip_surface_lies_on_the_capsule_and_normals_point_outward():
    s = _shape()
    pts, nrm = layout.tip_surface(s, 8, 8, theta_span_deg=60.0, s_start_frac=0.2)
    assert pts.shape == (8, 8, 3) and nrm.shape == (8, 8, 3)
    axis = np.array([0, 0, 1.0])
    for i in range(8):
        for j in range(8):
            p, n = pts[i, j], nrm[i, j]
            assert abs(np.linalg.norm(n) - 1.0) < 1e-9
            if p @ axis <= s.straight_length + 1e-12:                    # cylinder part
                assert abs(np.linalg.norm(p - (p @ axis) * axis) - s.radius) < 1e-9
            else:                                                         # hemisphere part
                c = axis * s.straight_length
                assert abs(np.linalg.norm(p - c) - s.radius) < 1e-9
            assert n @ (p - (p @ axis) * axis if p @ axis <= s.straight_length else p - axis * s.straight_length) > 0


def test_pad_direction_is_the_centre_column_and_columns_are_symmetric():
    s = _shape(pad_dir=[0, 1.0, 0])
    pts, nrm = layout.tip_surface(s, 8, 8, 60.0, 0.2)
    centre = nrm[:, 3:5, :].mean(axis=1)
    assert np.all(centre[:4] @ np.array([0, 1.0, 0]) > 0.95)             # cylinder rows face the pad direction
    lat = np.cross([0, 0, 1.0], [0, 1.0, 0])
    assert np.allclose(pts[:, 0, :] @ lat, -(pts[:, 7, :] @ lat))        # symmetric about the pad plane


def test_official_npy_layout_roundtrips_the_taxel_grid_in_mm_with_inward_normals():
    s = _shape()
    pts, nrm = layout.tip_surface(s, 8, 8, 60.0, 0.2)
    p_mm, n_in = layout.to_official_npy(pts, nrm, native=72, step=9)
    assert p_mm.shape == (72, 72, 3) and p_mm.dtype == np.float32 and n_in.shape == (72, 72, 3)
    assert np.allclose(p_mm[::9, ::9], pts * 1000.0, atol=1e-4)
    assert np.allclose(n_in[::9, ::9], -nrm, atol=1e-6)


def test_to_official_npy_rejects_a_step_that_does_not_divide_native():
    pts, nrm = layout.tip_surface(_shape(), 8, 8, 60.0, 0.2)
    with pytest.raises(ValueError):
        layout.to_official_npy(pts, nrm, native=72, step=10)


def test_write_assets_produces_all_four_fingers_in_config_order(tmp_path):
    cfg = yaml.safe_load(open(CONFIG, encoding="utf-8"))
    info = layout.write_assets(cfg, tmp_path)
    assert [g["finger"] for g in info["fingers"]] == cfg["fingers"]
    for f in cfg["fingers"]:
        assert (tmp_path / f"taxel_{f}_point.npy").is_file() and (tmp_path / f"taxel_{f}_normal.npy").is_file()
    z = np.load(tmp_path / "taxel_layout.npz")
    assert z["mask"].shape == (8, 8) and int(z["mask"].sum()) == 52
    for f in cfg["fingers"]:
        assert z[f"{f}_points"].shape == (8, 8, 3) and z[f"{f}_normals_out"].shape == (8, 8, 3)
    assert json.loads((tmp_path / "manifest.json").read_text())["taxels_per_finger"] == 52
```

- [ ] **Step 3: 執行確認失敗**

Run: `/home/asus/miniforge3/envs/env_b2d/bin/python -m pytest agents/tactilebot/dexsuite_taxel/tests/test_layout.py -q -p no:cacheprovider`
Expected: FAIL，`ImportError: cannot import name 'layout'`。

- [ ] **Step 4: 實作**

`agents/tactilebot/dexsuite_taxel/layout.py`：

```python
"""Taxel layout on a parametric fingertip (cylinder + hemisphere), in the fingertip link frame (metres)."""
import json
from dataclasses import dataclass
from pathlib import Path

import numpy as np


@dataclass(frozen=True)
class FingertipShape:
    radius: float
    straight_length: float
    axis: tuple
    pad_dir: tuple
    base: tuple


def _unit(v) -> np.ndarray:
    v = np.asarray(v, dtype=np.float64)
    return v / np.linalg.norm(v)


def keep_mask(rows: int = 8, cols: int = 8, cut: int = 2) -> np.ndarray:
    """Keep a cell if its Manhattan distance to the nearest grid corner is >= cut (8x8, cut=2 -> 52 cells)."""
    ii, jj = np.meshgrid(np.arange(rows), np.arange(cols), indexing="ij")
    d = np.minimum(ii, rows - 1 - ii) + np.minimum(jj, cols - 1 - jj)
    return d >= cut


def tip_surface(shape: FingertipShape, rows: int = 8, cols: int = 8, theta_span_deg: float = 60.0,
                s_start_frac: float = 0.2):
    """Return (points[rows,cols,3], normals_out[rows,cols,3]); rows run along the finger, columns across the pad."""
    axis = _unit(shape.axis)
    pad = np.asarray(shape.pad_dir, dtype=np.float64)
    pad = _unit(pad - (pad @ axis) * axis)
    lat = np.cross(axis, pad)
    base = np.asarray(shape.base, dtype=np.float64)
    r, lc = float(shape.radius), float(shape.straight_length)
    arc = 0.5 * np.pi * r
    total = lc + arc
    s_vals = np.linspace(s_start_frac * lc, total - 0.05 * arc, rows)
    thetas = np.deg2rad(np.linspace(-theta_span_deg, theta_span_deg, cols))
    pts = np.zeros((rows, cols, 3))
    nrm = np.zeros((rows, cols, 3))
    for i, s in enumerate(s_vals):
        for j, th in enumerate(thetas):
            d = np.cos(th) * pad + np.sin(th) * lat
            if s <= lc:
                pts[i, j] = base + axis * s + r * d
                nrm[i, j] = d
            else:
                phi = (s - lc) / r
                centre = base + axis * lc
                n = np.cos(phi) * d + np.sin(phi) * axis
                pts[i, j] = centre + r * n
                nrm[i, j] = n
    return pts, nrm


def to_official_npy(points_m: np.ndarray, normals_out: np.ndarray, native: int = 72, step: int = 9):
    """Official TacMap npy convention: millimetres, INWARD normals, [native,native,3]; the sensor reads [::step, ::step]."""
    rows, cols = points_m.shape[:2]
    if native % step != 0 or native // step != rows or rows != cols:
        raise ValueError(f"native={native} / step={step} must equal the taxel grid size {rows}x{cols}")
    block = native // rows
    p = np.repeat(np.repeat(points_m * 1000.0, block, axis=0), block, axis=1).astype(np.float32)
    n = np.repeat(np.repeat(-normals_out, block, axis=0), block, axis=1).astype(np.float32)
    return p, n


def write_assets(cfg: dict, out_dir) -> dict:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    g = cfg["grid"]
    mask = keep_mask(g["rows"], g["cols"], g["corner_cut"])
    arrays = {"mask": mask}
    fingers = []
    for finger in cfg["fingers"]:
        sh = cfg["shape"].get(finger, cfg["shape"]["default"])
        shape = FingertipShape(radius=sh["radius"], straight_length=sh["straight_length"], axis=tuple(sh["axis"]),
                               pad_dir=tuple(sh["pad_dir"]), base=tuple(sh["base"]))
        pts, nrm = tip_surface(shape, g["rows"], g["cols"], g["theta_span_deg"], g["s_start_frac"])
        p_mm, n_in = to_official_npy(pts, nrm, cfg["native_resolution"], cfg["resolution_step"])
        np.save(out_dir / f"taxel_{finger}_point.npy", p_mm)
        np.save(out_dir / f"taxel_{finger}_normal.npy", n_in)
        arrays[f"{finger}_points"] = pts
        arrays[f"{finger}_normals_out"] = nrm
        fingers.append({"finger": finger, "link": cfg["link_for"][finger], "shape": sh})
    np.savez(out_dir / "taxel_layout.npz", **arrays)
    info = {"taxels_per_finger": int(mask.sum()), "fingers": fingers, "grid": g}
    (out_dir / "manifest.json").write_text(json.dumps(info, indent=2) + "\n")
    return info


def main() -> int:
    import yaml

    from .paths import ASSETS, CONFIG

    cfg = yaml.safe_load(open(CONFIG, encoding="utf-8"))
    info = write_assets(cfg, ASSETS)
    print(f"wrote {len(info['fingers'])} fingers, {info['taxels_per_finger']} taxels each -> {ASSETS}")
    return 0


if __name__ == "__main__":
    import sys
    from pathlib import Path as _P

    sys.path.insert(0, str(_P(__file__).resolve().parents[1]))
    raise SystemExit(__import__("dexsuite_taxel.layout", fromlist=["main"]).main())
```

- [ ] **Step 5: 執行確認通過**

Run: `/home/asus/miniforge3/envs/env_b2d/bin/python -m pytest agents/tactilebot/dexsuite_taxel/tests/test_layout.py -q -p no:cacheprovider`
Expected: `6 passed`。

- [ ] **Step 6: 產生資產並檢視**

Run: `/home/asus/miniforge3/envs/env_b2d/bin/python agents/tactilebot/dexsuite_taxel/layout.py && ls agents/tactilebot/dexsuite_taxel/assets`
Expected: `wrote 4 fingers, 52 taxels each`；`assets/` 內有 8 個 npy、`taxel_layout.npz`、`manifest.json`。

- [ ] **Step 7: ledger 記錄**

---

### Task 2: 力合成與解析基準（純 torch／numpy，不需要 Isaac）

**Files:**
- Create: `agents/tactilebot/dexsuite_taxel/taxel_force.py`、`oracle.py`、`tests/test_taxel_force.py`、`tests/test_oracle.py`

**Interfaces:**
- Produces: `taxel_force.normal_force(depth, k_n, f_n_max) -> Tensor`；`taxel_force.tangential_force(f_n, v_t, mu, c, f_t_max) -> Tensor[...,3]`；`taxel_force.quantize(x, step) -> Tensor`；`taxel_force.synthesize(depth, normals_w, v_rel_w, force_cfg) -> Tensor[...,3]`（世界座標 3 軸力；`depth [...]`、`normals_w [...,3]` 朝外單位向量、`v_rel_w [...,3]`）；`oracle.expected_depth(points_m, normals_in, skin_h, plate_normal, plate_z0, max_dist) -> np.ndarray`。

- [ ] **Step 1: 寫會失敗的測試**

`agents/tactilebot/dexsuite_taxel/tests/test_taxel_force.py`：

```python
import torch

from dexsuite_taxel import taxel_force as tf

CFG = dict(k_n=5000.0, f_n_max=25.0, mu=0.8, c=200.0, f_t_max=10.0, step=0.01)


def test_normal_force_is_linear_clipped_and_zero_without_contact():
    d = torch.tensor([0.0, 0.001, 0.002, 0.02, -0.001])
    f = tf.normal_force(d, 5000.0, 25.0)
    assert torch.allclose(f, torch.tensor([0.0, 5.0, 10.0, 25.0, 0.0]))


def test_tangential_force_is_zero_at_rest_and_never_nan():
    f_n = torch.tensor([10.0, 0.0])
    v = torch.zeros(2, 3)
    ft = tf.tangential_force(f_n, v, 0.8, 200.0, 10.0)
    assert torch.isfinite(ft).all() and torch.allclose(ft, torch.zeros(2, 3))


def test_tangential_force_opposes_sliding_saturates_at_the_friction_cone_and_the_range():
    f_n = torch.tensor([10.0, 10.0, 25.0])
    v = torch.tensor([[0.01, 0, 0], [1.0, 0, 0], [0, -1.0, 0]])
    ft = tf.tangential_force(f_n, v, 0.8, 200.0, 10.0)
    assert torch.allclose(ft[0], torch.tensor([-2.0, 0.0, 0.0]))                 # c*|v| = 2 < mu*F_n = 8
    assert torch.allclose(ft[1], torch.tensor([-8.0, 0.0, 0.0]))                 # saturates at mu*F_n
    assert torch.allclose(ft[2], torch.tensor([0.0, 10.0, 0.0]))                 # clipped to +-10 N (mu*25 = 20)


def test_no_normal_force_means_no_tangential_force():
    ft = tf.tangential_force(torch.tensor([0.0]), torch.tensor([[1.0, 1.0, 0.0]]), 0.8, 200.0, 10.0)
    assert torch.allclose(ft, torch.zeros(1, 3))


def test_quantize_rounds_to_the_step():
    x = torch.tensor([0.004, 0.006, 1.234])
    assert torch.allclose(tf.quantize(x, 0.01), torch.tensor([0.0, 0.01, 1.23]), atol=1e-6)


def test_synthesize_combines_normal_and_tangential_in_world_axes():
    depth = torch.tensor([0.002])                                  # F_n = 10 N
    n_w = torch.tensor([[0.0, 0.0, 1.0]])
    v = torch.tensor([[1.0, 0.0, 5.0]])                            # normal component 5 must not leak into the tangential force
    f = tf.synthesize(depth, n_w, v, CFG)
    assert torch.allclose(f, torch.tensor([[-8.0, 0.0, 10.0]]), atol=1e-4)
```

`agents/tactilebot/dexsuite_taxel/tests/test_oracle.py`：

```python
import numpy as np

from dexsuite_taxel import oracle


def _flat_pad():
    pts = np.array([[0.010, 0.0, 0.0], [0.010, 0.002, 0.0]])
    nin = np.array([[-1.0, 0, 0], [-1.0, 0, 0]])
    return pts, nin


def test_object_touching_the_shell_reads_the_skin_thickness():
    pts, nin = _flat_pad()
    d = oracle.expected_depth(pts, nin, skin_h=0.0015, plate_normal=np.array([1.0, 0, 0]), plate_z0=0.010, max_dist=0.015)
    assert np.allclose(d, 0.0015)                                  # plate inner face at the shell surface: gap 0


def test_gap_larger_than_the_skin_reads_zero():
    pts, nin = _flat_pad()
    d = oracle.expected_depth(pts, nin, 0.0015, np.array([1.0, 0, 0]), plate_z0=0.010 + 0.002, max_dist=0.015)
    assert np.allclose(d, 0.0)


def test_partial_penetration_of_the_skin_is_h_minus_gap():
    pts, nin = _flat_pad()
    d = oracle.expected_depth(pts, nin, 0.0015, np.array([1.0, 0, 0]), plate_z0=0.010 + 0.0005, max_dist=0.015)
    assert np.allclose(d, 0.0010)


def test_tilted_normals_divide_by_cos_theta_and_max_dist_drops_to_zero_not_clipped():
    pts = np.array([[0.010, 0.0, 0.0]])
    nin = np.array([[-0.6, -0.8, 0.0]])                            # cos(theta) between inward ray and -plate normal = 0.6
    d = oracle.expected_depth(pts, nin, 0.0015, np.array([1.0, 0, 0]), plate_z0=0.010, max_dist=0.015)
    # skin start is 1.5 mm outside along the outward normal (0.6, 0.8, 0): x-offset 0.9 mm; depth = 0.9 mm / 0.6 = 1.5 mm
    assert np.allclose(d, 0.0015, atol=1e-9)
    d2 = oracle.expected_depth(pts, nin, 0.0015, np.array([1.0, 0, 0]), plate_z0=0.010, max_dist=0.001)
    assert np.allclose(d2, 0.0)                                    # beyond the max distance: no hit -> 0
```

- [ ] **Step 2: 執行確認失敗**

Run: `/home/asus/miniforge3/envs/env_b2d/bin/python -m pytest agents/tactilebot/dexsuite_taxel/tests/test_taxel_force.py agents/tactilebot/dexsuite_taxel/tests/test_oracle.py -q -p no:cacheprovider`
Expected: FAIL，`ImportError`。

- [ ] **Step 3: 實作**

`agents/tactilebot/dexsuite_taxel/taxel_force.py`：

```python
"""Depth -> taxel force (PaXini-like): linear normal force, friction-cone tangential force, quantisation. Pure torch."""
import torch


def normal_force(depth: torch.Tensor, k_n: float, f_n_max: float) -> torch.Tensor:
    return torch.clamp(k_n * depth, min=0.0, max=f_n_max)


def tangential_force(f_n: torch.Tensor, v_t: torch.Tensor, mu: float, c: float, f_t_max: float) -> torch.Tensor:
    """`v_t` is the sensor's sliding velocity relative to the object; the force on the sensor opposes it."""
    speed = torch.linalg.norm(v_t, dim=-1, keepdim=True)
    mag = torch.minimum(mu * f_n.unsqueeze(-1), c * speed)
    mag = torch.clamp(mag, max=f_t_max)
    return -mag * v_t / (speed + 1e-9)


def quantize(x: torch.Tensor, step: float) -> torch.Tensor:
    return torch.round(x / step) * step


def synthesize(depth: torch.Tensor, normals_w: torch.Tensor, v_rel_w: torch.Tensor, force_cfg: dict) -> torch.Tensor:
    """World-frame 3-axis taxel force. `normals_w` are unit OUTWARD normals; only the tangential part of `v_rel_w` is used."""
    f_n = normal_force(depth, force_cfg["k_n"], force_cfg["f_n_max"])
    v_t = v_rel_w - (v_rel_w * normals_w).sum(dim=-1, keepdim=True) * normals_w
    f_t = tangential_force(f_n, v_t, force_cfg["mu"], force_cfg["c"], force_cfg["f_t_max"])
    return quantize(f_n.unsqueeze(-1) * normals_w + f_t, force_cfg["step"])
```

`agents/tactilebot/dexsuite_taxel/oracle.py`：

```python
"""Analytic depth for a flat plate pressed on the taxel skin (reference for the simulated sensor)."""
import numpy as np


def expected_depth(points_m: np.ndarray, normals_in: np.ndarray, skin_h: float, plate_normal: np.ndarray,
                   plate_z0: float, max_dist: float) -> np.ndarray:
    """Depth the TacMap sensor reports for a plate occupying {x: x . plate_normal >= plate_z0}.

    Each ray starts on the skin (the shell point moved `skin_h` along the OUTWARD normal) and runs along the stored INWARD
    normal. A start point inside the plate sees the plate's inner face at distance (start . n_pl - z0) / (-dir . n_pl); no hit
    within `max_dist` reads 0 (it is not clipped), matching the official sensor.
    """
    n_pl = np.asarray(plate_normal, dtype=np.float64)
    n_pl = n_pl / np.linalg.norm(n_pl)
    d_in = np.asarray(normals_in, dtype=np.float64)
    start = np.asarray(points_m, dtype=np.float64) - skin_h * d_in           # outward = -inward
    height = start @ n_pl - plate_z0
    cos = -(d_in @ n_pl)
    dist = np.where((height > 0.0) & (cos > 1e-9), height / np.clip(cos, 1e-9, None), 0.0)
    return np.where(dist <= max_dist, dist, 0.0)
```

- [ ] **Step 4: 執行確認通過**

Run: `/home/asus/miniforge3/envs/env_b2d/bin/python -m pytest agents/tactilebot/dexsuite_taxel/tests -q -p no:cacheprovider`
Expected: 全部通過（Task 1–2 合計 6 + 6 + 4 = 16 個）。

- [ ] **Step 5: ledger 記錄**

---

### Task 3: 感測器整合與按壓測試（Isaac）

**Files:**
- Create: `agents/tactilebot/dexsuite_taxel/env_cfg.py`（本 Task 只放感測器設定函式，Task 4 擴充）、`press_test.py`、`check_press.py`、`scripts/spike_tacmap_scene.py`、`tests/test_env_cfg_sensor.py`

**Interfaces:**
- Consumes: `layout.write_assets`（`assets/`）、官方 `collector.tacmap_sensor.{TacmapSensor, TacmapSensorCfg}`、`oracle.expected_depth`
- Produces: `env_cfg.taxel_sensor_cfg(finger, cfg, assets_dir) -> TacmapSensorCfg`（掛在 `{ENV_REGEX_NS}/Robot/ee_link/<link>`，`pts_offsets = -skin_h`）；`env_cfg.sensor_name(finger) -> str`（`"taxel_<finger>_s"`）；`press_test.py` 產出 `var/press/press_<finger>.npz`（`gaps_m`、`depth_m[G,N,8,8]`、`skin_h`、`plate_normal_link`、`plate_z0_m`、`pts_link`、`nrm_in_link`）。

- [ ] **Step 1: 先驗證官方感測器能放進 Dexsuite 場景（Task 0 Step 5 的完成）**

`agents/tactilebot/dexsuite_taxel/env_cfg.py`（感測器設定函式；此時尚無環境變體）：

```python
"""Sensor and environment configuration helpers. Imports Isaac Lab / the official Bench2Dex sensor, so it needs a running app."""
import sys
from pathlib import Path

import yaml

from .paths import ASSETS, B2D_BENCH, CONFIG


def load_cfg(path=None) -> dict:
    return yaml.safe_load(open(path or CONFIG, encoding="utf-8"))


def sensor_name(finger: str) -> str:
    return f"taxel_{finger}_s"


def taxel_sensor_cfg(finger: str, cfg: dict, assets_dir=ASSETS):
    if str(B2D_BENCH) not in sys.path:
        sys.path.insert(0, str(B2D_BENCH))
    from collector.tacmap_sensor import TacmapSensorCfg                      # official, read-only
    from isaaclab.sensors.ray_caster.patterns import GridPatternCfg

    assets_dir = Path(assets_dir)
    return TacmapSensorCfg(
        prim_path="{ENV_REGEX_NS}/Robot/ee_link/" + cfg["link_for"][finger],
        mesh_prim_paths=[TacmapSensorCfg.RaycastTargetCfg(prim_expr="{ENV_REGEX_NS}/Object", track_mesh_transforms=True)],
        update_period=0.0,
        pattern_cfg=GridPatternCfg(resolution=0.01, size=(0.5, 0.5)),           # required by the base class, unused
        offset=TacmapSensorCfg.OffsetCfg(pos=(0.0, 0.0, 0.0), rot=(1.0, 0.0, 0.0, 0.0), convention="world"),
        data_types=["distance_along_normal"],
        points_npy=str(assets_dir / f"taxel_{finger}_point.npy"),
        normals_npy=str(assets_dir / f"taxel_{finger}_normal.npy"),
        resolution_step=int(cfg["resolution_step"]),
        native_resolution=int(cfg["native_resolution"]),
        max_distance=float(cfg["max_distance"]),
        correction_scale=float(cfg["correction_scale"]),
        flip_normals=False,
        pts_offsets=-float(cfg["skin_h"]),
        debug_viz=False,
    )
```

`agents/tactilebot/dexsuite_taxel/scripts/spike_tacmap_scene.py`：

```python
"""Spike: the official TacmapSensor as a scene sensor of the Dexsuite env with many envs and the multi-asset object."""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from isaaclab.app import AppLauncher

ap = argparse.ArgumentParser()
ap.add_argument("--num_envs", type=int, default=256)
ap.add_argument("--steps", type=int, default=100)
AppLauncher.add_app_launcher_args(ap)
args = ap.parse_args()
app = AppLauncher(args).app

import time                                                                      # noqa: E402
import torch                                                                     # noqa: E402
from isaaclab.envs import ManagerBasedRLEnv                                      # noqa: E402
import isaaclab_tasks                                                            # noqa: F401,E402
from isaaclab_tasks.utils.parse_cfg import parse_env_cfg                         # noqa: E402

from dexsuite_taxel import env_cfg as ec                                         # noqa: E402

cfg = ec.load_cfg()
env_cfg = parse_env_cfg("Isaac-Dexsuite-Kuka-Allegro-Reorient-v0", device="cuda:0", num_envs=args.num_envs)
for f in cfg["fingers"]:
    setattr(env_cfg.scene, ec.sensor_name(f), ec.taxel_sensor_cfg(f, cfg))
env = ManagerBasedRLEnv(env_cfg)
env.reset()
act = torch.zeros(env.num_envs, env.action_manager.total_action_dim, device=env.device)
t0 = time.time()
nonzero = 0.0
for _ in range(args.steps):
    env.step(act)
    for f in cfg["fingers"]:
        d = env.scene.sensors[ec.sensor_name(f)].data.output["distance_along_normal_m"]
        assert d.shape == (env.num_envs, 64, 1), d.shape
        assert torch.isfinite(d).all()
        nonzero += float((d > 1e-6).float().mean())
dt = time.time() - t0
print(f"SPIKE_OK envs={args.num_envs} steps={args.steps} sps={args.steps * args.num_envs / dt:.0f} mean_nonzero={nonzero / (4 * args.steps):.4f}")
app.close()
```

Run: `cd /home/asus/Gits/IsaacLab-GR00T && /home/asus/miniforge3/envs/env_b2d/bin/python agents/tactilebot/dexsuite_taxel/layout.py && OMNI_KIT_ACCEPT_EULA=YES ACCEPT_EULA=Y /home/asus/miniforge3/envs/env_dexsuite/bin/python agents/tactilebot/dexsuite_taxel/scripts/spike_tacmap_scene.py --headless --num_envs 256 --steps 100 2>&1 | grep -a "SPIKE_OK\|Error\|Traceback" | tail -5`
Expected: `SPIKE_OK envs=256 …`。**可能的失敗與處理：**
- 形狀不是 `(N, 64, 1)`（例如感測器在多環境下以 `view.count` 對應）：以輸出的實際形狀為準修正本步驟與 Task 4 的 `taxel_obs`，並記進 ledger。
- 找不到掛載的 prim（`ee_link/<link>` 之下）：用 `spike_sensor.py` 的 prim 列表確認實際階層。
- 官方感測器對 `MultiAssetSpawner` 物件（每環境形狀不同）報錯：改以 `RaycastTargetCfg(prim_expr="{ENV_REGEX_NS}/Object", is_shared=False)` 並確認 `reference_meshes`；仍失敗則裁決「自寫子類別」，記錄並**停下回報**（這是計畫階段的重大分歧）。
- `blur` 因 8×8 與核大小 1 失敗：確認 `resolution_step=9`、`native_resolution=72`。

再執行 `256 → 4096` 環境一次，記下 `sps`（供 Task 6 的速度門檻比較）。

- [ ] **Step 2: 單元測試（設定函式，不需要啟動 Isaac 的部分）**

`agents/tactilebot/dexsuite_taxel/tests/test_env_cfg_sensor.py`（只驗證純 python 的部分：設定檔與資產一致；`taxel_sensor_cfg` 需 Isaac 的匯入，所以只在有 `isaaclab` 時才測）：

```python
import numpy as np
import pytest
import yaml

from dexsuite_taxel import layout
from dexsuite_taxel.paths import CONFIG


def test_assets_match_the_sensor_contract(tmp_path):
    cfg = yaml.safe_load(open(CONFIG, encoding="utf-8"))
    layout.write_assets(cfg, tmp_path)
    step = cfg["resolution_step"]
    for f in cfg["fingers"]:
        p = np.load(tmp_path / f"taxel_{f}_point.npy")
        n = np.load(tmp_path / f"taxel_{f}_normal.npy")
        assert p.shape == (cfg["native_resolution"],) * 2 + (3,) and n.shape == p.shape
        assert p[::step, ::step].reshape(-1, 3).shape == (64, 3)                 # what the official sensor will read
        assert np.allclose(np.linalg.norm(n[::step, ::step].reshape(-1, 3), axis=1), 1.0, atol=1e-5)
        assert cfg["correction_scale"] == 1e-3 and cfg["skin_h"] > 0.0           # npy in mm, positive skin thickness


def test_sensor_cfg_uses_a_negative_point_offset_and_non_flipped_normals():
    try:
        from dexsuite_taxel import env_cfg as ec
        cfg = ec.load_cfg()
        s = ec.taxel_sensor_cfg("index", cfg)
    except Exception as exc:                                       # Isaac Lab modules need a running app; run this in env_dexsuite
        pytest.skip(f"needs the Isaac app context: {type(exc).__name__}")
    assert s.pts_offsets == -cfg["skin_h"] and s.flip_normals is False
    assert s.native_resolution == 72 and s.resolution_step == 9
```

Run: `/home/asus/miniforge3/envs/env_b2d/bin/python -m pytest agents/tactilebot/dexsuite_taxel/tests/test_env_cfg_sensor.py -q -p no:cacheprovider`
Expected: 第一個測試通過；第二個在沒有 isaaclab 時被跳過（env_b2d 有 isaaclab，會通過；若匯入需要 AppLauncher 而失敗，改在 `env_dexsuite` 執行該測試並記錄）。

- [ ] **Step 3: 按壓測試腳本**

`agents/tactilebot/dexsuite_taxel/press_test.py`：沿用 A4 的場景（固定基座的手、運動學平板），但用**剛體**平板（只做幾何，不開碰撞）以不同間隙貼近指尖，間隙 `g` 為平板內面到「指腹最外點」的距離（正 = 有間隙）。

```python
"""Press test (headless Isaac Lab, env_dexsuite): a kinematic plate approaches an Allegro fingertip at known gaps; record the
sensor's depth map. Run: python press_test.py --finger index --headless"""
import argparse
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from isaaclab.app import AppLauncher

ap = argparse.ArgumentParser()
ap.add_argument("--finger", default="index", choices=["index", "middle", "ring", "thumb"])
ap.add_argument("--gaps-mm", type=float, nargs="+", default=[5.0, 2.0, 1.5, 1.0, 0.5, 0.0, -0.5])
ap.add_argument("--out", default=str(Path(__file__).resolve().parent / "var/press"))
AppLauncher.add_app_launcher_args(ap)
args = ap.parse_args()
app = AppLauncher(args).app

import numpy as np                                                               # noqa: E402
import torch                                                                     # noqa: E402
import isaaclab.sim as sim_utils                                                 # noqa: E402
from isaaclab.envs import ManagerBasedRLEnv                                      # noqa: E402
from isaaclab.assets import RigidObject, RigidObjectCfg                          # noqa: E402
from isaaclab.utils.math import quat_apply, quat_mul                             # noqa: E402
import isaaclab_tasks                                                            # noqa: F401,E402
from isaaclab_tasks.utils.parse_cfg import parse_env_cfg                         # noqa: E402

from dexsuite_taxel import env_cfg as ec                                         # noqa: E402
from dexsuite_taxel.paths import ASSETS                                          # noqa: E402

PLATE_T = 0.01


def quat_z_to(n):
    z = np.array([0.0, 0.0, 1.0]); n = n / np.linalg.norm(n)
    ax = np.cross(z, n); s = np.linalg.norm(ax); c = float(z @ n)
    if s < 1e-9:
        return np.array([1.0, 0, 0, 0]) if c > 0 else np.array([0.0, 1.0, 0, 0])
    ax /= s; ang = np.arctan2(s, c)
    return np.concatenate([[np.cos(ang / 2)], ax * np.sin(ang / 2)])


def main():
    cfg = ec.load_cfg()
    finger = args.finger
    lay = np.load(ASSETS / "taxel_layout.npz")
    pts = lay[f"{finger}_points"].reshape(-1, 3)                                  # link frame, m
    nrm_out = lay[f"{finger}_normals_out"].reshape(-1, 3)
    n_pl = nrm_out.mean(axis=0); n_pl /= np.linalg.norm(n_pl)                     # plate normal (outward) in the link frame
    z_ref = float((pts @ n_pl).max())                                             # outermost shell point along the plate normal

    env_cfg = parse_env_cfg("Isaac-Dexsuite-Kuka-Allegro-Reorient-v0", device="cuda:0", num_envs=1)
    setattr(env_cfg.scene, ec.sensor_name(finger), ec.taxel_sensor_cfg(finger, cfg))
    env_cfg.scene.plate = RigidObjectCfg(
        prim_path="{ENV_REGEX_NS}/Plate",
        spawn=sim_utils.CuboidCfg(size=(0.3, 0.3, PLATE_T), rigid_props=sim_utils.RigidBodyPropertiesCfg(kinematic_enabled=True),
                                  collision_props=sim_utils.CollisionPropertiesCfg(collision_enabled=False)),
        init_state=RigidObjectCfg.InitialStateCfg(pos=(0.0, 0.0, 2.0)))
    # the sensor must ray cast against the plate instead of the multi-asset object
    sname = ec.sensor_name(finger)
    getattr(env_cfg.scene, sname).mesh_prim_paths = [type(getattr(env_cfg.scene, sname)).RaycastTargetCfg(
        prim_expr="{ENV_REGEX_NS}/Plate", track_mesh_transforms=True)]
    env = ManagerBasedRLEnv(env_cfg)
    env.reset()
    robot, plate, sensor = env.scene["robot"], env.scene["plate"], env.scene.sensors[sname]
    link = cfg["link_for"][finger]
    bi = robot.body_names.index(link)
    zero = torch.zeros(env.num_envs, env.action_manager.total_action_dim, device=env.device)
    q_align = torch.tensor(quat_z_to(n_pl), dtype=torch.float32, device=env.device).unsqueeze(0)
    out_depth, gaps = [], []
    for g_mm in args.gaps_mm:
        g = g_mm / 1000.0
        env.step(zero)
        pos = robot.data.body_link_pos_w[:, bi]; quat = robot.data.body_link_quat_w[:, bi]
        # plate inner face at (z_ref + g) along the plate normal; the plate body extends outward
        centre_l = torch.tensor(n_pl * (z_ref + g + PLATE_T / 2.0), dtype=torch.float32, device=env.device).unsqueeze(0)
        centre_w = pos + quat_apply(quat, centre_l)
        pose = torch.cat([centre_w, quat_mul(quat, q_align)], dim=-1)
        plate.write_root_pose_to_sim(pose)
        for _ in range(3):
            env.step(zero)
        d = sensor.data.output["distance_along_normal_m"].view(-1, 8, 8).cpu().numpy()[0]
        out_depth.append(d); gaps.append(g)
        print(f"gap={g_mm:5.2f} mm peak={d.max()*1000:7.3f} mm nonzero={float((d > 1e-6).mean()):.3f}", flush=True)
    outp = Path(args.out); outp.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(outp / f"press_{finger}.npz", gaps_m=np.array(gaps), depth_m=np.stack(out_depth), skin_h=cfg["skin_h"],
                        plate_normal_link=n_pl, plate_z_ref=z_ref, pts_link=pts, nrm_in_link=-nrm_out,
                        max_dist=cfg["max_distance"])
    sys.stdout.flush(); sys.stderr.flush()
    os._exit(0)                                      # simulation_app.close() can hang after the results are saved


if __name__ == "__main__":
    main()
```

注意：`plate_z_ref` 是指腹最外點在連桿座標系中沿 `n_pl` 的高度；平板內面位置 = `z_ref + gap`，所以解析基準的 `plate_z0 = z_ref + gap`。

- [ ] **Step 4: 驗收腳本**

`agents/tactilebot/dexsuite_taxel/check_press.py`：

```python
"""Acceptance gates for the taxel press test (analytic comparison); writes var/press/PRESS_REPORT.md.

  gap > skin_h          : every pixel is 0
  0 <= gap <= skin_h    : max |measured - analytic| <= 0.1 mm over the whole map
  gap < 0 (plate inside the shell, non-physical): reported only
"""
import json
import sys
from pathlib import Path

import numpy as np

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    __package__ = "dexsuite_taxel"

from . import oracle

VAR = Path(__file__).resolve().parent / "var/press"
TOL_M = 1e-4


def check(npz_path) -> dict:
    z = np.load(npz_path)
    rows, ok = [], True
    for g, d in zip(z["gaps_m"], z["depth_m"]):
        model = oracle.expected_depth(z["pts_link"], z["nrm_in_link"], float(z["skin_h"]), z["plate_normal_link"],
                                      float(z["plate_z_ref"]) + float(g), float(z["max_dist"])).reshape(d.shape)
        err = float(np.abs(d - model).max())
        if g > z["skin_h"]:
            gate, passed = "gap>skin: zero", bool(np.all(d == 0.0))
        elif g >= 0.0:
            gate, passed = "map vs model<=0.1mm", err <= TOL_M
        else:
            gate, passed = "reported only", True
        ok &= passed
        rows.append({"gap_mm": float(g) * 1000, "peak_mm": float(d.max()) * 1000, "model_peak_mm": float(model.max()) * 1000,
                     "max_err_mm": err * 1000, "nonzero_frac": float((d > 1e-6).mean()), "gate": gate, "pass": bool(passed)})
    return {"file": Path(npz_path).name, "rows": rows, "pass": bool(ok)}


def main() -> int:
    res = [check(p) for p in sorted(VAR.glob("press_*.npz"))]
    lines = ["# taxel 按壓測試報告", ""]
    for r in res:
        lines += [f"## {r['file']} — {'PASS' if r['pass'] else 'FAIL'}", "",
                  "| 間隙 (mm) | 峰值 (mm) | 模型峰值 (mm) | 最大誤差 (mm) | 非零比例 | 判準 | 通過 |", "|---|---|---|---|---|---|---|"]
        lines += [f"| {x['gap_mm']:.2f} | {x['peak_mm']:.3f} | {x['model_peak_mm']:.3f} | {x['max_err_mm']:.4f} | "
                  f"{x['nonzero_frac']:.3f} | {x['gate']} | {x['pass']} |" for x in r["rows"]]
        lines.append("")
    (VAR / "PRESS_REPORT.md").write_text("\n".join(lines) + "\n")
    (VAR / "press_results.json").write_text(json.dumps(res, indent=2) + "\n")
    print("\n".join(lines))
    return 0 if res and all(r["pass"] for r in res) else 1


if __name__ == "__main__":
    raise SystemExit(main())
```

- [ ] **Step 5: 執行按壓測試並驗收（四指都要做）**

Run:
```bash
cd /home/asus/Gits/IsaacLab-GR00T
for f in index middle ring thumb; do
  OMNI_KIT_ACCEPT_EULA=YES ACCEPT_EULA=Y timeout 600 /home/asus/miniforge3/envs/env_dexsuite/bin/python agents/tactilebot/dexsuite_taxel/press_test.py --finger $f --headless > agents/tactilebot/dexsuite_taxel/var/press_$f.log 2>&1; echo "$f exit=$?"
  grep -a "gap=" agents/tactilebot/dexsuite_taxel/var/press_$f.log
done
/home/asus/miniforge3/envs/env_b2d/bin/python agents/tactilebot/dexsuite_taxel/check_press.py | tail -40
```
Expected: 每根手指 7 行 `gap=…`；`check_press.py` 全部 PASS。**預期可能的失敗與處理（依序診斷，不放寬門檻）：**
1. 全為 0：檢查 `pts_offsets` 符號、法線朝內、`correction_scale`（mm→m）、掛載連桿座標系（`z_ref` 與 `plate` 位置是否在手指外側）。
2. 深度恆為常數（例如 1.5 mm 處處相同）：平板與指腹貼合導致整片都在皮膚內，這是正確行為（剛體貼合時 = `skin_h`）；若不是，檢查 `gap` 與 `z_ref` 的定義。
3. 與解析模型有系統偏差：先確認 `plate_z0` 與平板實際位置一致（平板厚度方向、四元數順序 wxyz），再檢查指尖連桿座標系與 `taxel.yaml` 的 `shape.axis/pad_dir`。
4. `tip` 是否真的是剛體碰撞面的外側：若碰撞形狀比參數化曲面更大或更小，`gap` 的物理意義會偏移，回頭修正 `shape` 並重做 Task 1 Step 6。

- [ ] **Step 6: `skin_h` 掃描（0.5、1.5、3 mm）**

對 `skin_h` ∈ {0.0005, 0.0015, 0.003} 各重新產生資產（`layout.py` 不依賴 `skin_h`，只有感測器與解析模型依賴，所以只需改 `taxel.yaml` 的 `skin_h` 後重跑按壓測試與驗收），確認三個值都通過；記下預設值（0.0015）的依據。把掃描結果寫進 `var/press/SKIN_SWEEP.md`。

- [ ] **Step 7: ledger 記錄**（感測器放進場景的實測形狀、速度 `sps`、按壓測試表、裁決。）

---

### Task 4: 表徵轉換層、觀測函式、環境變體與註冊

**Files:**
- Create: `agents/tactilebot/dexsuite_taxel/representations.py`、`taxel_obs.py`、`register.py`、`tests/test_representations.py`
- Modify: `agents/tactilebot/dexsuite_taxel/env_cfg.py`（加入環境變體工廠）

**Interfaces:**
- Consumes: `taxel_force.synthesize`、`layout`（`taxel_layout.npz`）、`env_cfg.{load_cfg, sensor_name, taxel_sensor_cfg}`
- Produces: `representations.binary(f, thr) -> [N,4*52]`；`representations.raw(f) -> [N,4*52*3]`；`representations.resultant_cop(f, xy) -> [N,4*5]`；`representations.sum_force(f) -> [N,4*3]`（`f` 為 `[N,4,52,3]` 已遮罩的 taxel 力，`xy [4,52,2]` 為 taxel 在指腹平面的座標）；`taxel_obs.taxel_forces_b(env, ...) -> [N,4,52,3]`；`taxel_obs.obs_{binary,raw,resultant_cop,sum_force}(env, ...)`；`register.ARMS = ("R0","R1","R2","R3","R4","R1b")`；`register.env_id(task, arm) -> str`（`Isaac-Dexsuite-Kuka-Allegro-{Reorient|Lift}-{arm}-v0`）；`env_cfg.make_env_cfg_class(task, arm)`。

- [ ] **Step 1: 寫會失敗的測試**

`agents/tactilebot/dexsuite_taxel/tests/test_representations.py`：

```python
import torch

from dexsuite_taxel import representations as rep

N, F, T = 5, 4, 52


def _f(seed=0):
    g = torch.Generator().manual_seed(seed)
    return torch.randn(N, F, T, 3, generator=g)


def test_dimensions_match_the_spec():
    f = _f()
    xy = torch.randn(F, T, 2)
    assert rep.binary(f, 0.1).shape == (N, 208)
    assert rep.raw(f).shape == (N, 624)
    assert rep.resultant_cop(f, xy).shape == (N, 20)
    assert rep.sum_force(f).shape == (N, 12)


def test_binary_thresholds_the_normal_force_magnitude():
    f = torch.zeros(N, F, T, 3)
    f[0, 0, 3, 2] = 0.5
    b = rep.binary(f, 0.1)
    assert b[0, 3] == 1.0 and b.sum() == 1.0


def test_sum_force_is_the_per_finger_sum_and_resultant_carries_it():
    f = _f()
    s = rep.sum_force(f).view(N, F, 3)
    assert torch.allclose(s, f.sum(dim=2), atol=1e-5)
    xy = torch.randn(F, T, 2)
    r = rep.resultant_cop(f, xy).view(N, F, 5)
    assert torch.allclose(r[..., :3], f.sum(dim=2), atol=1e-5)


def test_cop_is_the_force_weighted_centroid_and_zero_without_contact():
    xy = torch.tensor([[[0.0, 0.0], [2.0, 0.0]]]).repeat(4, 1, 1)               # 2 taxels per finger
    f = torch.zeros(1, 4, 2, 3)
    f[0, :, 0, 2] = 1.0
    f[0, :, 1, 2] = 3.0
    cop = rep.resultant_cop(f, xy).view(1, 4, 5)[..., 3:]
    assert torch.allclose(cop[0, 0], torch.tensor([1.5, 0.0]))                   # (0*1 + 2*3) / 4
    z = rep.resultant_cop(torch.zeros(1, 4, 2, 3), xy)
    assert torch.isfinite(z).all() and torch.allclose(z, torch.zeros_like(z))    # no NaN without contact
```

- [ ] **Step 2: 執行確認失敗**

Run: `/home/asus/miniforge3/envs/env_b2d/bin/python -m pytest agents/tactilebot/dexsuite_taxel/tests/test_representations.py -q -p no:cacheprovider`
Expected: FAIL，`ImportError`。

- [ ] **Step 3: 實作 `representations.py`**

```python
"""Tactile representations R2/R3/R4/R1b from the masked taxel forces f[N, 4, 52, 3] (pure torch)."""
import torch


def binary(f: torch.Tensor, thr: float) -> torch.Tensor:
    """R2: per-taxel contact flag from the force magnitude."""
    return (torch.linalg.norm(f, dim=-1) > thr).float().flatten(1)


def raw(f: torch.Tensor) -> torch.Tensor:
    """R3: raw 3-axis taxel array."""
    return f.flatten(1)


def sum_force(f: torch.Tensor) -> torch.Tensor:
    """R1b: per-fingertip resultant force (diagnostic, must agree with the official ContactSensor R1)."""
    return f.sum(dim=2).flatten(1)


def resultant_cop(f: torch.Tensor, xy: torch.Tensor, eps: float = 1e-6) -> torch.Tensor:
    """R4: per-fingertip resultant force (3) + centre of pressure (2); CoP is 0 without contact."""
    total = f.sum(dim=2)                                                         # [N,4,3]
    w = torch.linalg.norm(f, dim=-1)                                             # [N,4,T] weights
    denom = w.sum(dim=2, keepdim=True)                                           # [N,4,1]
    cop = (w.unsqueeze(-1) * xy.unsqueeze(0)).sum(dim=2) / (denom + eps)         # [N,4,2]
    cop = torch.where(denom > eps, cop, torch.zeros_like(cop))
    return torch.cat([total, cop], dim=-1).flatten(1)
```

- [ ] **Step 4: 執行確認通過**

Run: `/home/asus/miniforge3/envs/env_b2d/bin/python -m pytest agents/tactilebot/dexsuite_taxel/tests -q -p no:cacheprovider`
Expected: 全部通過。

- [ ] **Step 5: 觀測函式 `taxel_obs.py`（Isaac）**

```python
"""ObsTerm functions: read the four TacmapSensors, synthesise world forces, express them in the robot base frame, mask to 52."""
import numpy as np
import torch

from isaaclab.managers import SceneEntityCfg
from isaaclab.utils.math import quat_apply, quat_apply_inverse

from . import representations as rep
from . import taxel_force as tf
from .env_cfg import load_cfg, sensor_name
from .paths import ASSETS

_CACHE: dict = {}


def _state(env):
    key = id(env)
    if key in _CACHE:
        return _CACHE[key]
    cfg = load_cfg()
    lay = np.load(ASSETS / "taxel_layout.npz")
    mask = torch.tensor(lay["mask"].reshape(-1), dtype=torch.bool, device=env.device)
    normals = torch.tensor(np.stack([lay[f"{f}_normals_out"].reshape(-1, 3) for f in cfg["fingers"]]),
                           dtype=torch.float32, device=env.device)               # [4,64,3] link frame, outward
    # taxel coordinates in the pad plane: project onto the plane orthogonal to the mean outward normal
    xy = []
    for f in cfg["fingers"]:
        p = torch.tensor(lay[f"{f}_points"].reshape(-1, 3), dtype=torch.float32, device=env.device)
        n = normals[cfg["fingers"].index(f)].mean(dim=0); n = n / n.norm()
        a = torch.nn.functional.normalize(p[-1] - p[0] - ((p[-1] - p[0]) @ n) * n, dim=0)
        b = torch.cross(n, a, dim=0)
        xy.append(torch.stack([p @ a, p @ b], dim=-1))
    robot = env.scene["robot"]
    body_ids = [robot.body_names.index(cfg["link_for"][f]) for f in cfg["fingers"]]
    st = dict(cfg=cfg, mask=mask, normals=normals, xy=torch.stack(xy)[:, mask], body_ids=body_ids)
    _CACHE[key] = st
    return st


def taxel_forces_b(env, asset_cfg: SceneEntityCfg = SceneEntityCfg("robot"),
                   object_cfg: SceneEntityCfg = SceneEntityCfg("object")) -> torch.Tensor:
    """Masked taxel forces in the robot base frame, shape [N, 4, 52, 3]."""
    st = _state(env)
    cfg = st["cfg"]
    robot, obj = env.scene[asset_cfg.name], env.scene[object_cfg.name]
    out = []
    for fi, finger in enumerate(cfg["fingers"]):
        depth = env.scene.sensors[sensor_name(finger)].data.output["distance_along_normal_m"].view(env.num_envs, -1)
        bi = st["body_ids"][fi]
        q = robot.data.body_link_quat_w[:, bi].unsqueeze(1).expand(-1, depth.shape[1], -1)
        n_w = quat_apply(q, st["normals"][fi].unsqueeze(0).expand(env.num_envs, -1, -1))
        v_rel = (robot.data.body_lin_vel_w[:, bi] - obj.data.root_lin_vel_w).unsqueeze(1).expand(-1, depth.shape[1], -1)
        f_w = tf.synthesize(depth, n_w, v_rel, cfg["force"])
        root_q = robot.data.root_link_quat_w.unsqueeze(1).expand(-1, depth.shape[1], -1)
        out.append(quat_apply_inverse(root_q, f_w)[:, st["mask"]])
    return torch.stack(out, dim=1)


def obs_binary(env, **kw):
    return rep.binary(taxel_forces_b(env, **kw), _state(env)["cfg"]["force"]["binary_threshold"])


def obs_raw(env, **kw):
    return rep.raw(taxel_forces_b(env, **kw))


def obs_resultant_cop(env, **kw):
    return rep.resultant_cop(taxel_forces_b(env, **kw), _state(env)["xy"])


def obs_sum_force(env, **kw):
    return rep.sum_force(taxel_forces_b(env, **kw))
```

注意：`body_lin_vel_w` 是連桿質心速度，作為指尖滑動速度的近似（不含角速度項），已在 spec 與 README 記為近似。

- [ ] **Step 6: 環境變體工廠與註冊**

在 `env_cfg.py` 末尾加入：

```python
def make_env_cfg_class(task: str, arm: str):
    """Subclass the official Kuka-Allegro env config: keep the official ContactSensors (reward uses them), add the four
    TacmapSensors, and replace the ``proprio.contact`` observation according to ``arm``."""
    from isaaclab.managers import ObservationTermCfg as ObsTerm
    from isaaclab.utils import configclass
    from isaaclab_tasks.manager_based.manipulation.dexsuite.config.kuka_allegro import dexsuite_kuka_allegro_env_cfg as base

    from . import taxel_obs

    parent = {"Reorient": base.DexsuiteKukaAllegroReorientEnvCfg, "Lift": base.DexsuiteKukaAllegroLiftEnvCfg}[task]
    fn = {"R2": taxel_obs.obs_binary, "R3": taxel_obs.obs_raw, "R4": taxel_obs.obs_resultant_cop, "R1b": taxel_obs.obs_sum_force}

    @configclass
    class _Cfg(parent):
        def __post_init__(self):
            super().__post_init__()
            if arm == "R1":
                return                                                           # official ContactSensor observation, untouched
            cfg = load_cfg()
            for f in cfg["fingers"]:
                setattr(self.scene, sensor_name(f), taxel_sensor_cfg(f, cfg))
            if arm == "R0":
                self.observations.proprio.contact = None                          # no tactile observation
            else:
                self.observations.proprio.contact = ObsTerm(func=fn[arm])

    _Cfg.__name__ = f"DexsuiteKukaAllegro{task}Taxel{arm}EnvCfg"
    return _Cfg
```

`agents/tactilebot/dexsuite_taxel/register.py`：

```python
"""Register one gym id per (task, arm). Import this AFTER the Isaac app has launched (it imports Isaac Lab)."""
import gymnasium as gym

ARMS = ("R0", "R1", "R2", "R3", "R4", "R1b")
TASKS = ("Reorient", "Lift")


def env_id(task: str, arm: str) -> str:
    return f"Isaac-Dexsuite-Kuka-Allegro-{task}-{arm}-v0"


def register_all() -> list:
    from isaaclab_tasks.manager_based.manipulation.dexsuite.config.kuka_allegro import agents

    from . import env_cfg as ec

    ids = []
    for task in TASKS:
        for arm in ARMS:
            cls = ec.make_env_cfg_class(task, arm)
            mod = f"{cls.__module__}:{cls.__name__}"
            ec.REGISTRY[cls.__name__] = cls
            gym.register(
                id=env_id(task, arm), entry_point="isaaclab.envs:ManagerBasedRLEnv", disable_env_checker=True,
                kwargs={"env_cfg_entry_point": cls,
                        "rsl_rl_cfg_entry_point": f"{agents.__name__}.rsl_rl_ppo_cfg:DexsuiteKukaAllegroPPORunnerCfg"})
            ids.append(env_id(task, arm))
    return ids
```

在 `env_cfg.py` 加一行模組層級 `REGISTRY: dict = {}`（放在 `load_cfg` 之前）。**若 `gym.register` 的 `env_cfg_entry_point` 不接受類別物件**（Isaac Lab 的 `load_cfg_from_registry` 接受字串或可呼叫物件；實際行為以 `isaaclab_tasks/utils/parse_cfg.py` 為準），改成 `f"dexsuite_taxel.env_cfg:REGISTRY_{cls.__name__}"` 並以 `setattr(ec, f"REGISTRY_{cls.__name__}", cls)` 提供模組層級名稱，並在 ledger 記錄。

- [ ] **Step 7: 冒煙測試（每個表徵跑幾步並檢查觀測維度）**

`agents/tactilebot/dexsuite_taxel/scripts/smoke_arms.py`：

```python
"""Smoke: every arm builds, steps, and exposes the expected proprio.contact dimension x history length."""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from isaaclab.app import AppLauncher

ap = argparse.ArgumentParser()
ap.add_argument("--num_envs", type=int, default=64)
AppLauncher.add_app_launcher_args(ap)
args = ap.parse_args()
app = AppLauncher(args).app

import gymnasium as gym                                                          # noqa: E402
import torch                                                                     # noqa: E402
import isaaclab_tasks                                                            # noqa: F401,E402
from isaaclab_tasks.utils.parse_cfg import parse_env_cfg                         # noqa: E402

from dexsuite_taxel import register                                              # noqa: E402

register.register_all()
EXPECT = {"R0": 0, "R1": 12, "R2": 208, "R3": 624, "R4": 20, "R1b": 12}
for arm, dim in EXPECT.items():
    cfg = parse_env_cfg(register.env_id("Reorient", arm), device="cuda:0", num_envs=args.num_envs)
    env = gym.make(register.env_id("Reorient", arm), cfg=cfg).unwrapped
    obs, _ = env.reset()
    act = torch.zeros(env.num_envs, env.action_manager.total_action_dim, device=env.device)
    for _ in range(5):
        obs, *_ = env.step(act)
    term = env.observation_manager.active_terms["proprio"]
    dims = dict(zip(term, env.observation_manager.group_obs_term_dim["proprio"]))
    got = dims.get("contact", (0,))[-1] if "contact" in dims else 0
    ok = bool(torch.isfinite(obs["proprio"]).all())
    print(f"ARM {arm} expected={dim} got={got} finite={ok}", flush=True)
    assert got == dim and ok, (arm, dims)
    env.close()
print("SMOKE_OK")
app.close()
```

Run: `cd /home/asus/Gits/IsaacLab-GR00T && OMNI_KIT_ACCEPT_EULA=YES ACCEPT_EULA=Y /home/asus/miniforge3/envs/env_dexsuite/bin/python agents/tactilebot/dexsuite_taxel/scripts/smoke_arms.py --headless --num_envs 64 2>&1 | grep -a "^ARM\|SMOKE_OK\|Error\|Traceback" | tail -12`
Expected: 六行 `ARM … expected=… got=…`（`got` 為單步維度；歷史長度另乘 5 由觀測管理器處理，`group_obs_term_dim` 回報單步維度），最後 `SMOKE_OK`。**若 `proprio.contact = None` 讓 `ObsGroup` 報錯**：改用 `del self.observations.proprio.contact` 或把該項設為 `ObsTerm(func=lambda env: torch.zeros(env.num_envs, 0, device=env.device))`，並記錄裁決。**若一個環境類別 `gym.make` 失敗**（單一 Isaac 行程重複建環境偶有殘留）：每個表徵改用獨立行程呼叫，並記錄。

- [ ] **Step 8: ledger 記錄**

---

### Task 5: 訓練與評估腳本（Isaac）

**Files:**
- Create: `agents/tactilebot/dexsuite_taxel/train_taxel.py`、`eval_policy.py`、`analyze.py`、`tests/test_analyze.py`

**Interfaces:**
- Consumes: `register.{register_all, env_id}`、`isaaclab_rl`、`rsl_rl`
- Produces: `train_taxel.py --task Reorient --arm R3 --seed 1 [--num_envs 4096] [--max_iterations N] [--device cuda:0]`，日誌目錄 `logs/rsl_rl/dexsuite_kuka_allegro/<time>_<task>_<arm>_s<seed>`；`eval_policy.py --task Reorient --arm R3 --ckpt <path> --seed 100 --num_envs 2048 --episodes 2048 --out <json>` 輸出 `{"success_rate", "episodes", "mean_len"}`；`analyze.py` 的 `bootstrap_ci(values, n_boot=10000, alpha=0.05, seed=0) -> (lo, hi)`、`summarize(results) -> dict`、`main()`。

- [ ] **Step 1: 寫會失敗的測試（`analyze.py`，純 python）**

`agents/tactilebot/dexsuite_taxel/tests/test_analyze.py`：

```python
import numpy as np

from dexsuite_taxel import analyze


def test_bootstrap_ci_brackets_the_mean_and_is_deterministic():
    vals = [0.5, 0.6, 0.7]
    lo, hi = analyze.bootstrap_ci(vals, n_boot=2000, alpha=0.05, seed=0)
    assert lo <= np.mean(vals) <= hi and lo >= 0.5 and hi <= 0.7
    assert analyze.bootstrap_ci(vals, 2000, 0.05, 0) == (lo, hi)


def test_summarize_groups_by_task_and_arm_and_reports_seed_ranges():
    rows = [{"task": "Reorient", "arm": "R1", "seed": s, "success_rate": v} for s, v in [(1, 0.5), (2, 0.6), (3, 0.7)]]
    rows += [{"task": "Reorient", "arm": "R3", "seed": s, "success_rate": v} for s, v in [(1, 0.2), (2, 0.9), (3, 0.5)]]
    out = analyze.summarize(rows)
    assert out["Reorient"]["R1"]["n_seeds"] == 3 and abs(out["Reorient"]["R1"]["mean"] - 0.6) < 1e-9
    assert out["Reorient"]["R3"]["min"] == 0.2 and out["Reorient"]["R3"]["max"] == 0.9
    assert out["Reorient"]["R3"]["ci"][0] <= out["Reorient"]["R3"]["mean"] <= out["Reorient"]["R3"]["ci"][1]


def test_summarize_flags_arms_with_fewer_than_three_seeds():
    rows = [{"task": "Lift", "arm": "R0", "seed": 1, "success_rate": 0.3}]
    assert analyze.summarize(rows)["Lift"]["R0"]["warning"] == "fewer than 3 seeds"
```

- [ ] **Step 2: 執行確認失敗，再實作 `analyze.py`**

Run: `/home/asus/miniforge3/envs/env_b2d/bin/python -m pytest agents/tactilebot/dexsuite_taxel/tests/test_analyze.py -q -p no:cacheprovider`
Expected: FAIL，`ImportError`。

`agents/tactilebot/dexsuite_taxel/analyze.py`：

```python
"""Aggregate per-seed evaluation results; bootstrap CI over seeds; markdown report."""
import json
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np

VAR = Path(__file__).resolve().parent / "var"


def bootstrap_ci(values, n_boot: int = 10000, alpha: float = 0.05, seed: int = 0):
    rng = np.random.default_rng(seed)
    v = np.asarray(values, dtype=np.float64)
    means = np.array([rng.choice(v, size=len(v), replace=True).mean() for _ in range(n_boot)])
    return float(np.quantile(means, alpha / 2)), float(np.quantile(means, 1 - alpha / 2))


def summarize(rows) -> dict:
    groups = defaultdict(list)
    for r in rows:
        groups[(r["task"], r["arm"])].append(float(r["success_rate"]))
    out: dict = defaultdict(dict)
    for (task, arm), vals in groups.items():
        entry = {"n_seeds": len(vals), "mean": float(np.mean(vals)), "min": float(min(vals)), "max": float(max(vals)),
                 "ci": bootstrap_ci(vals)}
        if len(vals) < 3:
            entry["warning"] = "fewer than 3 seeds"
        out[task][arm] = entry
    return dict(out)


def main() -> int:
    rows = [json.loads(p.read_text()) for p in sorted((VAR / "eval").glob("*.json"))]
    s = summarize(rows)
    lines = ["# B1 表徵比較結果", ""]
    for task, arms in s.items():
        lines += [f"## {task}", "", "| 表徵 | seeds | 平均 | 範圍 | 95% bootstrap 區間 | 備註 |", "|---|---|---|---|---|---|"]
        for arm in sorted(arms):
            e = arms[arm]
            lines.append(f"| {arm} | {e['n_seeds']} | {e['mean']:.3f} | {e['min']:.3f}–{e['max']:.3f} | "
                         f"{e['ci'][0]:.3f}–{e['ci'][1]:.3f} | {e.get('warning', '')} |")
        lines.append("")
    (VAR / "RESULTS.md").write_text("\n".join(lines) + "\n")
    (VAR / "results_summary.json").write_text(json.dumps(s, indent=2) + "\n")
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())
```

Run: `/home/asus/miniforge3/envs/env_b2d/bin/python -m pytest agents/tactilebot/dexsuite_taxel/tests -q -p no:cacheprovider`
Expected: 全部通過。

- [ ] **Step 3: 訓練腳本 `train_taxel.py`**（移植官方 `train.py`，去掉 hydra 與影片）

```python
"""Train one (task, arm, seed) with RSL-RL. Ported from IsaacLab scripts/reinforcement_learning/rsl_rl/train.py without hydra,
so that our gym ids can be registered after the app launch."""
import argparse
import os
import sys
import time
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from isaaclab.app import AppLauncher

ap = argparse.ArgumentParser()
ap.add_argument("--task", required=True, choices=["Reorient", "Lift"])
ap.add_argument("--arm", required=True, choices=["R0", "R1", "R2", "R3", "R4", "R1b"])
ap.add_argument("--seed", type=int, required=True)
ap.add_argument("--num_envs", type=int, default=None)
ap.add_argument("--max_iterations", type=int, default=None)
ap.add_argument("--log_root", default=str(Path(__file__).resolve().parent / "var/runs"))
AppLauncher.add_app_launcher_args(ap)
args = ap.parse_args()
app = AppLauncher(args).app

import gymnasium as gym                                                          # noqa: E402
import torch                                                                     # noqa: E402
from rsl_rl.runners import OnPolicyRunner                                        # noqa: E402

from isaaclab.utils.dict import print_dict                                       # noqa: E402,F401
from isaaclab.utils.io import dump_yaml                                          # noqa: E402
from isaaclab_rl.rsl_rl import RslRlVecEnvWrapper                                # noqa: E402
import isaaclab_tasks                                                            # noqa: F401,E402
from isaaclab_tasks.utils.parse_cfg import load_cfg_from_registry                # noqa: E402

from dexsuite_taxel import register                                              # noqa: E402

torch.backends.cuda.matmul.allow_tf32 = True
torch.backends.cudnn.allow_tf32 = True


def main():
    register.register_all()
    task_id = register.env_id(args.task, args.arm)
    env_cfg = load_cfg_from_registry(task_id, "env_cfg_entry_point")
    agent_cfg = load_cfg_from_registry(task_id, "rsl_rl_cfg_entry_point")
    env_cfg.scene.num_envs = args.num_envs or env_cfg.scene.num_envs
    env_cfg.sim.device = args.device or env_cfg.sim.device
    env_cfg.seed = args.seed
    agent_cfg.seed = args.seed
    agent_cfg.device = env_cfg.sim.device
    if args.max_iterations is not None:
        agent_cfg.max_iterations = args.max_iterations
    agent_cfg.run_name = f"{args.task}_{args.arm}_s{args.seed}"
    log_dir = os.path.join(args.log_root, agent_cfg.experiment_name, datetime.now().strftime("%Y-%m-%d_%H-%M-%S") + "_" + agent_cfg.run_name)
    env_cfg.log_dir = log_dir
    env = gym.make(task_id, cfg=env_cfg)
    env = RslRlVecEnvWrapper(env, clip_actions=agent_cfg.clip_actions)
    runner = OnPolicyRunner(env, agent_cfg.to_dict(), log_dir=log_dir, device=agent_cfg.device)
    dump_yaml(os.path.join(log_dir, "params", "env.yaml"), env_cfg)
    dump_yaml(os.path.join(log_dir, "params", "agent.yaml"), agent_cfg)
    t0 = time.time()
    runner.learn(num_learning_iterations=agent_cfg.max_iterations, init_at_random_ep_len=True)
    print(f"TRAIN_DONE {task_id} seed={args.seed} log_dir={log_dir} seconds={time.time() - t0:.0f}", flush=True)
    env.close()


if __name__ == "__main__":
    main()
    sys.stdout.flush(); sys.stderr.flush()
    os._exit(0)                                       # avoid a hang in simulation_app.close()
```

- [ ] **Step 4: 評估腳本 `eval_policy.py`**

```python
"""Evaluate a trained policy: fraction of episodes ending in success (official Dexsuite criterion), fixed seed, no learning.

Success: at the last step before an episode terminates or times out, position_error < 0.05 (and orientation_error < 0.5
for Reorient), read from the command manager's metrics (they are reset together with the env)."""
import argparse
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from isaaclab.app import AppLauncher

ap = argparse.ArgumentParser()
ap.add_argument("--task", required=True, choices=["Reorient", "Lift"])
ap.add_argument("--arm", required=True)
ap.add_argument("--ckpt", required=True)
ap.add_argument("--seed", type=int, default=100)
ap.add_argument("--num_envs", type=int, default=2048)
ap.add_argument("--episodes", type=int, default=2048)
ap.add_argument("--train_seed", type=int, default=0)
ap.add_argument("--out", required=True)
AppLauncher.add_app_launcher_args(ap)
args = ap.parse_args()
app = AppLauncher(args).app

import gymnasium as gym                                                          # noqa: E402
import torch                                                                     # noqa: E402
from rsl_rl.runners import OnPolicyRunner                                        # noqa: E402

from isaaclab_rl.rsl_rl import RslRlVecEnvWrapper                                # noqa: E402
import isaaclab_tasks                                                            # noqa: F401,E402
from isaaclab_tasks.utils.parse_cfg import load_cfg_from_registry                # noqa: E402

from dexsuite_taxel import register                                              # noqa: E402


def main():
    register.register_all()
    tid = register.env_id(args.task, args.arm)
    env_cfg = load_cfg_from_registry(tid, "env_cfg_entry_point")
    agent_cfg = load_cfg_from_registry(tid, "rsl_rl_cfg_entry_point")
    env_cfg.scene.num_envs = args.num_envs
    env_cfg.seed = args.seed
    env_cfg.sim.device = args.device or env_cfg.sim.device
    agent_cfg.device = env_cfg.sim.device
    env = gym.make(tid, cfg=env_cfg)
    base = env.unwrapped
    env = RslRlVecEnvWrapper(env, clip_actions=agent_cfg.clip_actions)
    runner = OnPolicyRunner(env, agent_cfg.to_dict(), log_dir=None, device=agent_cfg.device)
    runner.load(args.ckpt)
    policy = runner.get_inference_policy(device=base.device)
    obs = env.get_observations()
    cmd = base.command_manager.get_term("object_pose")
    reorient = args.task == "Reorient"

    def success_now() -> torch.Tensor:
        ok = cmd.metrics["position_error"] < 0.05
        if reorient:
            ok &= cmd.metrics["orientation_error"] < 0.5
        return ok

    finished = succeeded = 0
    lengths = []
    last_ok = success_now()
    ep_len = torch.zeros(base.num_envs, device=base.device)
    with torch.inference_mode():
        while finished < args.episodes:
            actions = policy(obs)
            ok_before = success_now()                                              # metrics of the state the action is taken in
            obs, _, dones, _ = env.step(actions)
            ep_len += 1
            d = dones.bool()
            if d.any():
                finished += int(d.sum())
                succeeded += int((ok_before & d).sum())
                lengths += ep_len[d].tolist()
                ep_len[d] = 0
    res = {"task": args.task, "arm": args.arm, "seed": args.train_seed, "eval_seed": args.seed, "ckpt": args.ckpt,
           "episodes": finished, "success_rate": succeeded / finished, "mean_len": float(sum(lengths) / len(lengths))}
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(res, indent=2) + "\n")
    print("EVAL_DONE", json.dumps(res), flush=True)
    env.close()


if __name__ == "__main__":
    main()
    sys.stdout.flush(); sys.stderr.flush()
    os._exit(0)
```

注意：`ok_before` 以「採取動作前一刻」的 metrics 判定，近似「回合結束前一步」；若 Dexsuite 的 `dones` 與 metrics 重置時序使該近似不準（例如 `command_manager` 在 `step` 內已重置），在 Task 6 Step 2 以一個已知策略（官方預訓練或剛訓練的 R1 短跑）人工核對，並把修正寫進 ledger。

- [ ] **Step 5: 短跑冒煙（訓練 20 迭代 + 評估 128 個回合）**

Run:
```bash
cd /home/asus/Gits/IsaacLab-GR00T
D=agents/tactilebot/dexsuite_taxel
OMNI_KIT_ACCEPT_EULA=YES ACCEPT_EULA=Y /home/asus/miniforge3/envs/env_dexsuite/bin/python $D/train_taxel.py --task Reorient --arm R4 --seed 1 --num_envs 256 --max_iterations 20 --headless 2>&1 | grep -a "TRAIN_DONE\|Traceback\|Error" | tail -3
CK=$(ls -t $D/var/runs/dexsuite_kuka_allegro/*Reorient_R4_s1/model_*.pt | head -1); echo $CK
OMNI_KIT_ACCEPT_EULA=YES ACCEPT_EULA=Y /home/asus/miniforge3/envs/env_dexsuite/bin/python $D/eval_policy.py --task Reorient --arm R4 --ckpt $CK --num_envs 256 --episodes 128 --train_seed 1 --out $D/var/eval_smoke/R4_s1.json --headless 2>&1 | grep -a "EVAL_DONE\|Traceback\|Error" | tail -3
```
Expected: `TRAIN_DONE …`、`EVAL_DONE {…}`（成功率在短跑下接近 0 屬正常，只檢查不崩潰與欄位完整）。

- [ ] **Step 6: ledger 記錄**

---

### Task 6: 驗證門檻、基準重現與全面性檢查

**Files:**
- Create: `agents/tactilebot/dexsuite_taxel/scripts/gate_r1b_vs_r1.py`、`scripts/gate_speed.sh`、`var/gates/GATES_REPORT.md`

**Interfaces:**
- Consumes: Task 3 的按壓測試結果、Task 4 的環境變體、Task 5 的訓練／評估腳本
- Produces: `GATES_REPORT.md`（門檻 1–6 的結果與裁決）

- [ ] **Step 1: 門檻 3：R1b 與 R1 的一致性**

`agents/tactilebot/dexsuite_taxel/scripts/gate_r1b_vs_r1.py`：在同一個環境（R1b 變體，同時保有官方 ContactSensor）以隨機動作＋手部朝物體的簡單腳本跑 2000 步，逐步收集官方 `force_matrix_w`（每指尖 3 軸）與 taxel 求和合力（`taxel_obs.obs_sum_force`），只取兩者任一非零的時間點，計算每指尖、每軸向的皮爾森相關，輸出平均與最小值。

```python
"""Gate 3: per-fingertip resultant force of the taxel model (R1b) vs the official ContactSensor (R1), in the same env."""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from isaaclab.app import AppLauncher

ap = argparse.ArgumentParser()
ap.add_argument("--num_envs", type=int, default=256)
ap.add_argument("--steps", type=int, default=2000)
ap.add_argument("--out", default=str(Path(__file__).resolve().parents[1] / "var/gates/r1b_vs_r1.json"))
AppLauncher.add_app_launcher_args(ap)
args = ap.parse_args()
app = AppLauncher(args).app

import gymnasium as gym                                                          # noqa: E402
import numpy as np                                                               # noqa: E402
import torch                                                                     # noqa: E402
import isaaclab_tasks                                                            # noqa: F401,E402
from isaaclab.utils.math import quat_apply_inverse                               # noqa: E402
from isaaclab_tasks.utils.parse_cfg import parse_env_cfg                         # noqa: E402

from dexsuite_taxel import register, taxel_obs                                   # noqa: E402

register.register_all()
tid = register.env_id("Reorient", "R1b")
cfg = parse_env_cfg(tid, device="cuda:0", num_envs=args.num_envs)
env = gym.make(tid, cfg=cfg).unwrapped
env.reset()
names = ["index_link_3", "middle_link_3", "ring_link_3", "thumb_link_3"]
official, taxel = [], []
act_dim = env.action_manager.total_action_dim
for t in range(args.steps):
    env.step(torch.randn(env.num_envs, act_dim, device=env.device) * 0.5)
    robot = env.scene["robot"]
    f_off = torch.stack([env.scene.sensors[f"{n}_object_s"].data.force_matrix_w.view(env.num_envs, 3) for n in names], dim=1)
    f_off = quat_apply_inverse(robot.data.root_link_quat_w.unsqueeze(1).expand(-1, 4, -1), f_off)
    f_tax = taxel_obs.taxel_forces_b(env).sum(dim=2)
    official.append(f_off.cpu().numpy()); taxel.append(f_tax.cpu().numpy())
o = np.concatenate(official).reshape(-1, 4, 3); x = np.concatenate(taxel).reshape(-1, 4, 3)
res = {}
for fi, n in enumerate(names):
    m = (np.linalg.norm(o[:, fi], axis=1) > 1e-3) | (np.linalg.norm(x[:, fi], axis=1) > 1e-3)
    res[n] = {"n_active": int(m.sum()),
              "pearson_norm": float(np.corrcoef(np.linalg.norm(o[m, fi], axis=1), np.linalg.norm(x[m, fi], axis=1))[0, 1]) if m.sum() > 10 else None}
Path(args.out).parent.mkdir(parents=True, exist_ok=True)
Path(args.out).write_text(json.dumps(res, indent=2) + "\n")
print("GATE3", json.dumps(res), flush=True)
import os; sys.stdout.flush(); os._exit(0)
```

Run: `cd /home/asus/Gits/IsaacLab-GR00T && OMNI_KIT_ACCEPT_EULA=YES ACCEPT_EULA=Y /home/asus/miniforge3/envs/env_dexsuite/bin/python agents/tactilebot/dexsuite_taxel/scripts/gate_r1b_vs_r1.py --headless 2>&1 | grep -a "GATE3\|Traceback\|Error"`
Expected: 四指尖的 `pearson_norm` 都 ≥ 0.9，且 `n_active` 夠多（≥ 200）。**不通過時先診斷**：`skin_h`／`k_n` 是否讓小接觸被量化成 0、感測器掛載的連桿是否與官方 ContactSensor 同一連桿、隨機動作是否根本不接觸物體（`n_active` 太少就改用「手指朝物體閉合」的腳本動作並記錄）。**不放寬門檻。**

- [ ] **Step 2: 門檻 4：基準重現與評估判準核對**

查官方 Dexsuite 公布的成功率（IsaacLab 文件 `docs/source/` 內關於 Dexsuite 的描述，或官方 release notes；找不到就以「官方設定重跑 3 個 seed 的 R1」為基準）。訓練一個 R1 基準 seed（官方迭代數；在 4090 上放背景執行，參考 Task 0 的時間估計），以 `eval_policy.py` 評估，並與 TensorBoard 的 `Metrics/object_pose/position_error` 趨勢交叉核對評估判準（成功率與位置誤差一致）。把結果寫進 `GATES_REPORT.md`；重現不了就**停止並回報**。

- [ ] **Step 3: 門檻 5：速度**

`agents/tactilebot/dexsuite_taxel/scripts/gate_speed.sh`：

```bash
#!/usr/bin/env bash
# usage: gate_speed.sh <arm> <num_envs> <iters> <log>   -- throughput of an arm vs the R1 baseline (30 iterations)
set -euo pipefail
E=/home/asus/miniforge3/envs/env_dexsuite/bin/python
D=/home/asus/Gits/IsaacLab-GR00T/agents/tactilebot/dexsuite_taxel
cd /home/asus/Gits/IsaacLab-GR00T
OMNI_KIT_ACCEPT_EULA=YES ACCEPT_EULA=Y $E $D/train_taxel.py --task Reorient --arm "$1" --seed 1 --num_envs "$2" --max_iterations "$3" --headless > "$4" 2>&1
```

Run（每個表徵各一次，4096 環境、30 迭代，記下 `Computation:` 的 steps/s）：
```bash
cd /home/asus/Gits/IsaacLab-GR00T
for a in R1 R2 R3 R4; do bash agents/tactilebot/dexsuite_taxel/scripts/gate_speed.sh $a 4096 30 agents/tactilebot/dexsuite_taxel/var/gates/speed_$a.log; echo $a $(grep -a "Computation" agents/tactilebot/dexsuite_taxel/var/gates/speed_$a.log | tail -1); done
```
Expected: R2/R3/R4 的 steps/s ≥ R1 的 70%。不足時降低環境數或 taxel 數（改 `taxel.yaml`），重做 Task 1 Step 6 與 Task 3 Step 5，並記錄。

- [ ] **Step 4: 門檻 6：R0 合理性**

R0 與 R1 各訓練一個短跑（相同迭代數，例如 1500；在 4090 上），評估後比較。R0 必須明顯低於 R1；否則記為裁決並調整任務難度（例如更嚴格的位置閾值或較難的物件分布）後再開始矩陣。這一步同時測試整個流程（訓練 → checkpoint → 評估 → 彙整）。

- [ ] **Step 5: 寫 `GATES_REPORT.md`**

六個門檻各一節：結果（數字）、通過／失敗、失敗時的裁決。全部通過才進入 Task 7。

- [ ] **Step 6: ledger 記錄**

---

### Task 7: 實驗矩陣、README 與收尾

**Files:**
- Create: `agents/tactilebot/dexsuite_taxel/scripts/run_matrix.sh`、`README.md`
- Modify: `workspace.yaml`（新增 `dexsuite_taxel` 路徑）

**Interfaces:**
- Consumes: Task 5 的 `train_taxel.py`／`eval_policy.py`、Task 6 的門檻通過
- Produces: `var/eval/<task>_<arm>_s<seed>.json`（每個訓練一個）、`var/RESULTS.md`、`var/results_summary.json`

- [ ] **Step 1: 矩陣排程腳本**

`agents/tactilebot/dexsuite_taxel/scripts/run_matrix.sh`：

```bash
#!/usr/bin/env bash
# usage: run_matrix.sh <gpu> <task> <iters|full> <arm:seed> [<arm:seed> ...]
# Trains and then evaluates each (arm, seed) sequentially on one GPU. Aborts on the first failure. Skips finished evaluations.
set -euo pipefail
GPU=${1:?gpu}; TASK=${2:?task}; ITERS=${3:?iters}; shift 3
E=/home/asus/miniforge3/envs/env_dexsuite/bin/python
D=/home/asus/Gits/IsaacLab-GR00T/agents/tactilebot/dexsuite_taxel
cd /home/asus/Gits/IsaacLab-GR00T
mkdir -p $D/var/eval $D/var/logs
for JOB in "$@"; do
  ARM=${JOB%%:*}; SEED=${JOB##*:}
  OUT=$D/var/eval/${TASK}_${ARM}_s${SEED}.json
  [ -f "$OUT" ] && { echo "[matrix] skip $JOB (done)"; continue; }
  echo "[matrix] $TASK $ARM seed=$SEED train start $(date +%T)"
  EXTRA=(); [ "$ITERS" != full ] && EXTRA=(--max_iterations "$ITERS")
  CUDA_VISIBLE_DEVICES=$GPU OMNI_KIT_ACCEPT_EULA=YES ACCEPT_EULA=Y $E $D/train_taxel.py --task $TASK --arm $ARM --seed $SEED --headless "${EXTRA[@]}" > $D/var/logs/train_${TASK}_${ARM}_s${SEED}.log 2>&1
  RUN=$(ls -dt $D/var/runs/dexsuite_kuka_allegro/*_${TASK}_${ARM}_s${SEED} | head -1)
  CK=$(ls -t $RUN/model_*.pt | head -1)
  echo "[matrix] eval $CK"
  CUDA_VISIBLE_DEVICES=$GPU OMNI_KIT_ACCEPT_EULA=YES ACCEPT_EULA=Y $E $D/eval_policy.py --task $TASK --arm $ARM --ckpt $CK --train_seed $SEED --out $OUT --headless > $D/var/logs/eval_${TASK}_${ARM}_s${SEED}.log 2>&1
  echo "[matrix] $TASK $ARM seed=$SEED done $(date +%T): $(python3 -c "import json;print(json.load(open('$OUT'))['success_rate'])")"
done
echo MATRIX_DONE
```

- [ ] **Step 1b: 啟動前確認**

矩陣是長時間執行，**啟動前向使用者確認**迭代數（官方 15000 或縮減）、seed 數與 GPU 分配（4090／Pegasus 單卡）。確認後再於背景執行（`setsid nohup … &`，捕捉 PID；避免用 `pgrep` 等待）：先 Reorient 的 R1 三個 seed，再 R0、R2、R3、R4 各三個 seed，最後 Lift。

- [ ] **Step 2: 執行與彙整**

每完成一個 (arm, seed) 即有 `var/eval/*.json`；全部完成後執行：

Run: `/home/asus/miniforge3/envs/env_b2d/bin/python agents/tactilebot/dexsuite_taxel/analyze.py`
Expected: 產生 `var/RESULTS.md`（每任務每表徵：seeds 數、平均、範圍、95% bootstrap 區間、備註）。**報告用語**：每個表徵以 3 個 seed 的範圍表達；若兩表徵的區間重疊，寫「未顯示差異」而非排名；明講 Allegro 替身的限制。

- [ ] **Step 3: README 與 workspace.yaml**

`agents/tactilebot/dexsuite_taxel/README.md`（繁體中文）需包含：目的、目錄、依賴的外部介面（官方 `TacmapSensor`、`TacmapSensorCfg`、Isaac Lab Dexsuite 設定與 RSL-RL 設定、`isaaclab_tasks.utils.parse_cfg.load_cfg_from_registry`）、環境建立（`env_dexsuite`）、每一步的可複製指令（單元測試、`layout.py`、`press_test.py`／`check_press.py`、`smoke_arms.py`、`gate_*`、`run_matrix.sh`、`analyze.py`）、感測器語意（深度 = 穿入量 / cos θ；皮膚偏移；超過最大距離為 0）、驗證結果摘要、已知限制（Allegro 替身、`body_lin_vel_w` 近似滑動速度、近似皮膚模型、3 seed）、遠端清理規則。

`workspace.yaml`：在 `o6tac:` 旁新增 `dexsuite_taxel: agents/tactilebot/dexsuite_taxel`（先 `grep -n "o6tac" workspace.yaml` 確認格式）。

- [ ] **Step 4: 最終驗證**

Run:
```bash
/home/asus/miniforge3/envs/env_b2d/bin/python -m pytest agents/tactilebot/dexsuite_taxel/tests -q -p no:cacheprovider
/home/asus/miniforge3/envs/env_b2d/bin/python agents/tactilebot/dexsuite_taxel/check_press.py | tail -3
git -C engines/sim/b2d/IsaacLab status --short | head -3; git -C engines/sim/b2d/Bench2Dex status --short | grep -v "policy/GR00T_n15\|policy/ACT-Tactile" || echo "official trees untouched by B1"
```
Expected: 單元測試全過；按壓測試 PASS；IsaacLab 無修改；官方 Bench2Dex 只剩已記錄的 policy 修補。

- [ ] **Step 5: ledger 記錄並回報**（完成清單、門檻結果、裁決、結果表、已知限制；不 commit；遠端若用過，依清理規則下載、核對、清除。）
