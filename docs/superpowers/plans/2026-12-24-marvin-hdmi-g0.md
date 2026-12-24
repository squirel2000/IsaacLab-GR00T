# Marvin HDMI 環境 G0：插頭、插座、插拔力與夾持 實作計畫

> 執行方式：由 Claude 直接實作，不經 Codex（使用者 2026-12-24 指示）。
>
> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 在 Isaac Lab 3.1 的 Newton 物理上，做出尺寸與力都符合設定的 HDMI 插頭與插座，並查出什麼夾持條件下插頭不會滑移。

**Architecture:** 只有插頭、插座與兩片指墊，沒有手臂。插座與插頭都是凸多面體，截面依 HDMI 規格圖，含斜角；彈片阻力由「力對深度」模型加在插頭上。閘門程式跑完所有情況，輸出是否通過、數值檔、一張結果圖和一段剖面動畫。

**Tech Stack:** Python 3.12、uv、Isaac Lab 3.1.0、newton 1.9.0、warp-lang 1.20.1、mujoco-warp 4.1.0、PyYAML、Pillow、unittest。

**Spec:** `docs/superpowers/specs/2026-12-24-marvin-hdmi-lab31-design.md`（§4.2–4.4、§4.9、§6 的 G0、§10）

## Global Constraints

- 執行主機 asus-4090。分支 `feature/marvin-hdmi`，從已整合 `feature/agentic_skill_2_policy` 的 `develop` 開出，使用獨立 worktree。
- 不修改 `engines/sim/IsaacLab`、`engines/sim/IsaacLab-3.1`、`env_isaaclab`，也不動 `openarm-agentbot` 正在使用的 3.1 環境。
- 不安裝 Isaac Sim，不安裝系統套件，不升級驅動。
- 路徑由 `workspace.yaml` 解析，不寫死。
- 一律設定 `NVIDIA_OMNIVERSE_PRODUCT_TELEMETRY_DISABLED=1`。
- 啟動前檢查可用顯存，不足就停止；不停止別人的程序。
- `agents/*/var/` 不進版本控制。不 push、不 merge。
- 每個設定值都有 `v`、`src`（spec、measured、human、suggested）和 `ev`。摩擦係數依量測設定，不為了成功率調整。
- G0 標準（不可放寬，放寬需使用者同意）：峰值力誤差 ≤ 10%；穿透 ≤ 0.02 mm；側偏 0.5 mm 被導正、1.0 mm 被擋住；上下顛倒被擋住；步長減半後峰值變化 ≤ 5%；夾持 10 秒假滑移 ≤ 0.05 mm；提出滑移對照表。

## 依據

本計畫的程式已在 asus-5070NB 的 Isaac Lab 3.1 環境跑過，22 個測試和閘門都通過。試驗中得到三個必須保留的做法：

1. 每塊插座壁和它的入口導角是同一個凸多面體。分成兩塊時，插頭會卡在接縫。斜角的折點朝孔內突出，所以淺折與斜角也必須同一塊。
2. 使用 Newton 的碰撞管線（`use_mujoco_contacts=False`）。MuJoCo Warp 的長方體接觸偶爾漏掉一步，夾持中的插頭會跳 0.25 mm。
3. 夾持用橢圓摩擦錐、`impratio` 1000、步長 0.25 ms。`impratio` 10 會在 10 秒內爬移約 0.8 mm，5000 會間歇跳動。

## 檔案

| 檔案（`agents/tactilebot/hdmi_env/`） | 職責 |
|---|---|
| `setup_env.sh`、`tools/doctor.py` | 建立環境、執行前檢查 |
| `config/connector.yaml`、`config/success.yaml`、`config/load.py` | 尺寸、力、判定門檻與讀取 |
| `physics/geometry.py` | 由尺寸算出碰撞形狀 |
| `physics/latch.py` | 彈片的力對深度模型 |
| `physics/g0_scene.py` | 推入、放鬆、拔出的場景 |
| `physics/grip.py` | 兩指夾持與滑移 |
| `env/grading.py` | 成功判定 |
| `tools/g0.py`、`tools/report.py` | 閘門與結果圖 |
| `tests/` | 每個模組一個測試檔 |

所有指令從 worktree 根目錄開始。每個新的終端機先執行：

```bash
export NVIDIA_OMNIVERSE_PRODUCT_TELEMETRY_DISABLED=1 PY="$PWD/agents/tactilebot/var/hdmi_env/venv/bin/python"
```

---

### Task 0: 分支與 worktree（2026-12-24 已由 asus-5070NB 的 session 完成 Step 1–2 和檔案複製，只剩 commit）

- [x] **Step 1: 確認整合結果**（在 asus-4090 的主 checkout）

```bash
git -C ~/Gits/IsaacLab-GR00T log --oneline -3 develop && git -C ~/Gits/IsaacLab-GR00T ls-tree --name-only develop agents/shared/
```

預期：列出 `agents/shared/skillkit` 與 `agents/shared/commons`。沒有的話停下來問使用者。

```bash
git -C ~/Gits/IsaacLab-GR00T status --short
```

使用者已於 2026-12-24 20:31 確認整合完成，`develop` 為 `ebd2dbb`，內容與 `feature/agentic_skill_2_policy` 相同。主 checkout 目前在 `feature/packing_isaaclab31`，那裡的未 commit 修改屬於別的工作，不要動。

- [x] **Step 2: 建立 worktree**

```bash
git -C ~/Gits/IsaacLab-GR00T worktree add ~/Gits/IsaacLab-GR00T.worktrees/marvin-hdmi -b feature/marvin-hdmi develop
```

- [x] **Step 3: 放入 spec、計畫與三張圖，並 commit**

先從 asus-5070NB 複製 `docs/superpowers/` 下五個 `2026-12-24-marvin-hdmi-*` 檔案到 worktree 的相同位置，再執行：

```bash
git add docs/superpowers && git commit -m "docs: add Marvin HDMI environment spec and G0 plan"
```

---


### Task 1: Isaac Lab 3.1 環境與執行前檢查

**Files:**
- Modify: `workspace.yaml`（`hdmi_gates` 之後）
- Modify: `.gitignore`（`/engines/sim/UniVTAC/` 之後）
- Create: `agents/tactilebot/hdmi_env/setup_env.sh`
- Create: `agents/tactilebot/hdmi_env/tools/doctor.py`
- Create: 空的 `__init__.py`：`hdmi_env/`、`hdmi_env/config/`、`hdmi_env/physics/`、`hdmi_env/env/`、`hdmi_env/tools/`、`hdmi_env/tests/`
- Test: `agents/tactilebot/hdmi_env/tests/test_doctor.py`

**Interfaces:**
- Consumes: 無
- Produces: `doctor.gpu() -> tuple[int, str]`（可用顯存 MiB、驅動版本）；`doctor.problems(min_free_mib, installed, gpu, env) -> list[str]`；虛擬環境 `agents/tactilebot/var/hdmi_env/venv`

- [x] **Step 1: 新增路徑與忽略規則**

`workspace.yaml` 加兩行：

```yaml
isaaclab31: engines/sim/IsaacLab-3.1
hdmi_env: agents/tactilebot/hdmi_env
```

`.gitignore` 加：

```
# Official Isaac Lab 3.1 checkout for agents/tactilebot/hdmi_env, created by its setup_env.sh.
/engines/sim/IsaacLab-3.1/
```

- [x] **Step 2: 建立套件資料夾**

```bash
cd agents/tactilebot && mkdir -p hdmi_env/{config,physics,env,tools,tests} && touch hdmi_env/__init__.py hdmi_env/{config,physics,env,tools,tests}/__init__.py
```

- [x] **Step 3: 建立安裝腳本並執行**（約 10 GB，第一次下載需數分鐘，請放背景執行）

`agents/tactilebot/hdmi_env/setup_env.sh`：

```bash
#!/usr/bin/env bash
# Create the Isaac Lab 3.1 environment of hdmi_env (about 10 GB). Safe to run again.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"
key() { awk -F': *' -v k="$1" '!/^[[:space:]]*#/ && $1==k {print $2; exit}' "$ROOT/workspace.yaml"; }
LAB="$ROOT/$(key isaaclab31)"
COMMIT=ea68a5be7af4e4bc6d8f9d8d24f51c2a189af278 # tag v3.1.0

[ -d "$LAB/.git" ] || git clone --depth 1 --branch v3.1.0 https://github.com/isaac-sim/IsaacLab "$LAB"
[ "$(git -C "$LAB" rev-parse HEAD)" = "$COMMIT" ] || { echo "$LAB is not at v3.1.0" >&2; exit 1; }
cd "$LAB"
export UV_PROJECT_ENVIRONMENT="$ROOT/$(key tactilebot)/var/hdmi_env/venv"
export UV_HTTP_TIMEOUT=600 UV_HTTP_RETRIES=8 # the CUDA packages are large; the defaults time out
uv sync --frozen --extra ovrtx --extra importers
```

```bash
chmod +x agents/tactilebot/hdmi_env/setup_env.sh && agents/tactilebot/hdmi_env/setup_env.sh
```

預期：exit code 0，且 `engines/sim/IsaacLab-3.1` 的 `git status --short` 沒有輸出。

- [x] **Step 4: 寫會失敗的測試**

`agents/tactilebot/hdmi_env/tests/test_doctor.py`：

```python
import unittest
from importlib.metadata import PackageNotFoundError

from hdmi_env.tools.doctor import PINS, TELEMETRY, problems


def missing(name):
    raise PackageNotFoundError(name)


class DoctorTest(unittest.TestCase):
    def check(self, installed=PINS.get, free=8000, env={TELEMETRY: "1"}):
        return problems(2000, installed, lambda: (free, "580.0"), env)

    def test_good_machine(self):
        self.assertEqual(self.check(), [])

    def test_each_problem_is_reported(self):
        self.assertEqual(len(self.check(installed=missing)), len(PINS))
        self.assertIn("1999", self.check(free=1999)[0])
        self.assertIn(TELEMETRY, self.check(env={})[0])


if __name__ == "__main__":
    unittest.main()
```

```bash
cd agents/tactilebot && $PY -m unittest hdmi_env.tests.test_doctor
```

預期：FAIL，`No module named 'hdmi_env.tools.doctor'`

- [x] **Step 5: 實作**

`agents/tactilebot/hdmi_env/tools/doctor.py`：

```python
"""Check the machine before a run: package versions, GPU memory, telemetry. Exit code 0 only when all pass."""
import argparse
import os
import subprocess
from importlib.metadata import PackageNotFoundError, version

PINS = {"newton": "1.9.0", "warp-lang": "1.20.1", "mujoco-warp": "4.1.0", "ovrtx": "0.7.0"}
TELEMETRY = "NVIDIA_OMNIVERSE_PRODUCT_TELEMETRY_DISABLED"


def gpu() -> tuple[int, str]:
    """Free memory in MiB and driver version of the first GPU."""
    q = ["nvidia-smi", "--query-gpu=memory.free,driver_version", "--format=csv,noheader,nounits"]
    free, driver = subprocess.run(q, capture_output=True, text=True, check=True).stdout.splitlines()[0].split(", ")
    return int(free), driver


def problems(min_free_mib: int, installed=version, gpu=gpu, env=os.environ) -> list[str]:
    found = []
    for name, want in PINS.items():
        try:
            got = installed(name)
        except PackageNotFoundError:
            got = "not installed"
        if not (got + ".").startswith((want + ".", want + "+")):
            found.append(f"{name}: {got}, need {want}")
    free, _ = gpu()
    if free < min_free_mib:
        found.append(f"GPU memory: {free} MiB free, need {min_free_mib}")
    if env.get(TELEMETRY) != "1":
        found.append(f"set {TELEMETRY}=1")
    return found


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--min_free_mib", type=int, default=2000)
    found = problems(p.parse_args().min_free_mib)
    free, driver = gpu()
    print(f"driver {driver}, {free} MiB free")
    print("\n".join(f"PROBLEM {f}" for f in found) or "OK")
    return 1 if found else 0


if __name__ == "__main__":
    raise SystemExit(main())
```

- [x] **Step 6: 執行，確認通過**

```bash
cd agents/tactilebot && $PY -m unittest hdmi_env.tests.test_doctor
```

預期：`Ran 2 tests`、`OK`

```bash
cd agents/tactilebot && $PY -m hdmi_env.tools.doctor
```

預期：印出驅動版本、可用顯存與 `OK`。

- [x] **Step 7: Commit**

```bash
git add workspace.yaml .gitignore agents/tactilebot/hdmi_env && git commit -m "feat(hdmi_env): add Isaac Lab 3.1 setup and machine check"
```

### Task 2: 設定檔與碰撞形狀

**Files:**
- Create: `agents/tactilebot/hdmi_env/config/connector.yaml`
- Create: `agents/tactilebot/hdmi_env/config/success.yaml`
- Create: `agents/tactilebot/hdmi_env/config/load.py`
- Create: `agents/tactilebot/hdmi_env/physics/geometry.py`
- Test: `agents/tactilebot/hdmi_env/tests/test_config_geometry.py`

**Interfaces:**
- Consumes: 無
- Produces: `load(name: str) -> dict`；`Box(name, pos, half)`；`Hull(name, points)`；`socket_floor(c) -> Box`；`socket_walls(c) -> list[Hull]`；`plug_hulls(c, flipped=False) -> list[Hull]`；`profile(c, part) -> list[(x, y)]`，`part` 為 `SOCKET` 或 `PLUG`；`max_tilt_deg(c, depth_mm) -> float`；`WALL`。單位 mm

- [x] **Step 1: 寫會失敗的測試**

`agents/tactilebot/hdmi_env/tests/test_config_geometry.py`：

```python
import unittest

import numpy as np
from scipy.spatial import ConvexHull

from hdmi_env.config.load import load
from hdmi_env.physics.geometry import PLUG, SOCKET, max_tilt_deg, plug_hulls, profile, socket_floor, socket_walls


def inside(solid, points):
    """True for points deeper than 1e-6 mm inside a convex solid."""
    e = ConvexHull(np.array(solid.points)).equations
    return (np.asarray(points) @ e[:, :3].T + e[:, 3] < -1e-6).all(axis=1)


def in_profile(corners, points):
    """Even-odd test of (x, y) points against a closed polygon."""
    hit = np.zeros(len(points), bool)
    for (x0, y0), (x1, y1) in zip(corners, corners[1:] + corners[:1]):
        if y0 != y1:
            hit ^= ((y0 > points[:, 1]) != (y1 > points[:, 1])) & (
                points[:, 0] < x0 + (points[:, 1] - y0) * (x1 - x0) / (y1 - y0))
    return hit


def distance(corners, points):
    """Distance of (x, y) points to the outline of a closed polygon."""
    a, b = np.array(corners), np.array(corners[1:] + corners[:1])
    s = np.clip(((points[:, None] - a) * (b - a)).sum(-1) / ((b - a) ** 2).sum(-1), 0, 1)
    return np.linalg.norm(points[:, None] - (a + s[..., None] * (b - a)), axis=-1).min(axis=1)


class ConfigTest(unittest.TestCase):
    def test_values(self):
        c = load("connector")
        self.assertEqual((c["insertion_depth"], c["insert_peak"], c["unplug_peak"]), (6.8, 34.0, 12.9))
        self.assertEqual(load("success")["seat_max_gap"], 1.0)


class GeometryTest(unittest.TestCase):
    def setUp(self):
        self.c = load("connector")
        self.walls = socket_walls(self.c)
        rng = np.random.default_rng(0)
        self.xy = rng.uniform((-8.5, -3.8), (8.5, 3.8), (20000, 2))

    def blocked(self, z):
        points = np.column_stack((self.xy, np.full(len(self.xy), z)))
        return np.any([inside(w, points) for w in self.walls], axis=0)

    def test_corners_follow_the_hdmi_drawing(self):
        corner = lambda part: [tuple(round(v, 3) for v in p) for p in profile(self.c, part)[:4]]
        self.assertEqual(corner(SOCKET), [(7.0, 2.275), (7.0, -0.725), (6.025, -1.025), (4.925, -2.275)])
        self.assertEqual(corner(PLUG), [(6.95, 2.225), (6.95, -0.575), (5.825, -0.925), (4.725, -2.225)])

    def test_walls_close_the_hole_without_reaching_into_it(self):
        corners = profile(self.c, SOCKET)
        hole, near = in_profile(corners, self.xy), distance(corners, self.xy) < 1.4
        self.assertFalse((self.blocked(-5.0) & hole).any())
        self.assertTrue(self.blocked(-5.0)[near & ~hole].all())

    def test_lead_in_widens_the_mouth_and_leaves_no_edge(self):
        lead = self.c["lead_in"]
        deep, middle, mouth = (self.blocked(z) for z in (-lead - 0.01, -lead / 2, -0.001))
        self.assertTrue(np.all(deep >= middle) and np.all(middle >= mouth))
        for w in self.walls:
            z = np.array(w.points)[:, 2]
            self.assertAlmostEqual(z.max(), 0.0)
            self.assertLess(z.min(), -self.c["insertion_depth"])
        f = socket_floor(self.c)
        self.assertAlmostEqual(f.pos[2] + f.half[2], -6.8)

    def test_plug_fits_with_clearance_and_only_one_way_up(self):
        hole = profile(self.c, SOCKET)
        for x, y in profile(self.c, PLUG):
            around = np.array([(x + 0.049 * np.cos(a), y + 0.049 * np.sin(a)) for a in np.linspace(0, 6.28, 60)])
            self.assertTrue(in_profile(hole, around).all())
        middle = np.column_stack((self.xy, np.zeros(len(self.xy))))
        for flipped in (False, True):
            plug = np.any([inside(h, middle) for h in plug_hulls(self.c, flipped)], axis=0)
            self.assertEqual(bool((plug & self.blocked(-5.0)).any()), flipped)

    def test_tilt_limit_is_above_what_fits(self):
        self.assertAlmostEqual(max_tilt_deg(self.c, 6.8), 0.843, places=3)
        self.assertLess(max_tilt_deg(self.c, 5.8), load("success")["seat_max_tilt"])


if __name__ == "__main__":
    unittest.main()
```

- [x] **Step 2: 執行，確認失敗**

```bash
cd agents/tactilebot && $PY -m unittest hdmi_env.tests.test_config_geometry
```

預期：FAIL，`No module named 'hdmi_env.config.load'`

- [x] **Step 3: 實作**

`agents/tactilebot/hdmi_env/config/connector.yaml`：

```yaml
# HDMI Type A connector used by the simulation. Units: mm, N. Every value: v, src (spec | measured | human | suggested), ev.
socket_opening_w: {v: 14.00, src: spec, ev: "HDMI Specification 1.3, Figure 4-1, 14 +0.05/-0.04; agrees with Switchcraft RAVHD19TR"}
socket_opening_h: {v: 4.55, src: spec, ev: "HDMI Specification 1.3, Figure 4-1, 4.55 +0.05/-0.04"}
socket_opening_side_h: {v: 3.00, src: spec, ev: "HDMI Specification 1.3, Figure 4-1, 3 +0.1/0, straight side from the wide edge"}
socket_opening_step_w: {v: 12.05, src: spec, ev: "HDMI Specification 1.3, Figure 4-1, 12.05 +0.1/0, width at the inner corner"}
socket_opening_step_h: {v: 1.25, src: spec, ev: "HDMI Specification 1.3, Figure 4-1, 1.25 0/-0.1, inner corner above the narrow edge"}
socket_opening_bottom_w: {v: 9.85, src: spec, ev: "HDMI Specification 1.3, Figure 4-1, 9.85 +0.1/0, narrow edge"}
plug_shell_w: {v: 13.90, src: spec, ev: "HDMI Specification 1.3, Figure 4-2, 13.9 +0.04/-0.05"}
plug_shell_h: {v: 4.45, src: spec, ev: "HDMI Specification 1.3, Figure 4-2, 4.45 +0.04/-0.05"}
plug_shell_side_h: {v: 2.80, src: spec, ev: "HDMI Specification 1.3, Figure 4-2, 2.8 max"}
plug_shell_step_w: {v: 11.65, src: spec, ev: "HDMI Specification 1.3, Figure 4-2, 11.65 0/-0.1"}
plug_shell_step_h: {v: 1.30, src: spec, ev: "HDMI Specification 1.3, Figure 4-2, 1.3 min"}
plug_shell_bottom_w: {v: 9.45, src: spec, ev: "HDMI Specification 1.3, Figure 4-2, 9.45 0/-0.1"}
insertion_depth: {v: 6.80, src: spec, ev: "HDMI Specification 1.3, Figure 4-1, socket depth 6.8 +-0.2; chosen by the user on 2026-12-24"}
lead_in: {v: 0.60, src: suggested, ev: "chamfer width at the mouth; no drawing value found"}
insert_peak: {v: 34.0, src: measured, ev: "tactile progress report 1223 p.10: 20 manual cycles, mean; range 25.8-40.7"}
unplug_peak: {v: 12.9, src: measured, ev: "tactile progress report 1223 p.10: 20 manual cycles, mean; range 12.0-13.5"}
connector_state: {v: 1.0, src: suggested, ev: "1.0 = as measured; randomise 0.45-1.2 (Molex HDMI A: unmating floor 9 N new, 4 N after 10000 cycles)"}
force_shape_depth: {v: [0.0, 0.4, 0.6, 1.0], src: suggested, ev: "fraction of insertion depth; curve not measured yet"}
force_shape_ratio: {v: [0.0, 1.0, 0.7, 0.7], src: suggested, ev: "fraction of the peak; curve not measured yet"}
```

`agents/tactilebot/hdmi_env/config/success.yaml`：

```yaml
# Grading limits. Units: mm, deg, s, N. Decided by the user on 2026-12-24.
seat_max_gap: {v: 1.0, src: human, ev: "2026-12-24"}
seat_max_lateral: {v: 0.10, src: human, ev: "2026-12-24"}
seat_max_tilt: {v: 1.0, src: human, ev: "2026-12-24"}
seat_hold_s: {v: 2.0, src: human, ev: "2026-12-24"}
seat_max_push: {v: 3.0, src: human, ev: "2026-12-24; lowest reliable contact force of the arm estimate"}
insert_max_force: {v: 44.1, src: human, ev: "2026-12-24; connector specification"}
unplug_min_clearance: {v: 5.0, src: human, ev: "2026-12-24"}
slip_max_shift: {v: 0.3, src: human, ev: "2026-12-24; same limit as real-robot pre-test B"}
slip_max_turn: {v: 1.0, src: human, ev: "2026-12-24; equals the tilt limit"}
```

`agents/tactilebot/hdmi_env/config/load.py`：

```python
"""Read a config file whose entries carry a value, a source and evidence."""
from pathlib import Path

import yaml

SOURCES = {"spec", "measured", "human", "suggested"}


def load(name: str) -> dict:
    """Values of config/<name>.yaml. Refuses an entry without a value, a known source or evidence."""
    raw = yaml.safe_load((Path(__file__).parent / f"{name}.yaml").read_text())
    for key, row in raw.items():
        if not isinstance(row, dict) or row.get("v") is None:
            raise ValueError(f"{name}.{key}: no value")
        if row.get("src") not in SOURCES or not row.get("ev"):
            raise ValueError(f"{name}.{key}: needs src {sorted(SOURCES)} and ev")
    return {key: row["v"] for key, row in raw.items()}
```

`agents/tactilebot/hdmi_env/physics/geometry.py`：

```python
"""Collision shapes of the HDMI Type A socket and plug shell. mm; mouth plane z = 0, the hole goes to -z, plug axis +z up.

Cross-section (HDMI Specification 1.3, Figures 4-1 and 4-2): wide edge at +y, straight sides, a shallow step inwards,
then a bevel down to the narrow edge at -y. The bevels stop the plug from going in upside down.
"""
import math
from dataclasses import dataclass

WALL = 2.0  # mm, thickness of the socket walls
SOCKET, PLUG = "socket_opening", "plug_shell"


@dataclass(frozen=True)
class Box:
    name: str
    pos: tuple
    half: tuple


@dataclass(frozen=True)
class Hull:
    name: str
    points: tuple  # corners of one convex solid


def profile(c: dict, part: str) -> list[tuple]:
    """The eight corners (x, y), clockwise from the right end of the wide edge."""
    h = c[f"{part}_h"] / 2
    right = [(c[f"{part}_w"] / 2, h), (c[f"{part}_w"] / 2, h - c[f"{part}_side_h"]),
             (c[f"{part}_step_w"] / 2, c[f"{part}_step_h"] - h), (c[f"{part}_bottom_w"] / 2, -h)]
    return right + [(-x, y) for x, y in reversed(right)]


def socket_floor(c: dict) -> Box:
    t = WALL / 2
    return Box("floor", (0, 0, -c["insertion_depth"] - t),
               (c["socket_opening_w"] / 2 + WALL, c["socket_opening_h"] / 2 + WALL, t))


def _band(chain: list, d: float) -> tuple[list, list]:
    """Inner line of a wall along the profile corners `chain`, moved outwards by d, and its outer line at WALL.

    Both run WALL past the ends, so neighbouring walls overlap and leave no gap at the corners.
    """
    edges = [(b[0] - a[0], b[1] - a[1]) for a, b in zip(chain, chain[1:])]
    unit = [(x / math.hypot(x, y), y / math.hypot(x, y)) for x, y in edges]
    normal = [(-y, x) for x, y in unit]  # away from the hole, because the profile runs clockwise
    first = [chain[0][i] - WALL * unit[0][i] for i in (0, 1)]
    last = [chain[-1][i] + WALL * unit[-1][i] for i in (0, 1)]
    move = lambda p, n, by: (p[0] + by * n[0], p[1] + by * n[1])
    inner = [move(first, normal[0], d)]
    for p, a, b in zip(chain[1:-1], normal, normal[1:]):
        k = d / (1 + a[0] * b[0] + a[1] * b[1])
        inner.append((p[0] + k * (a[0] + b[0]), p[1] + k * (a[1] + b[1])))
    inner.append(move(last, normal[-1], d))
    return inner, [move(last, normal[-1], WALL), move(first, normal[0], WALL)]


def socket_walls(c: dict) -> list[Hull]:
    """Six convex solids, each including its 45 degree lead-in.

    A wall plus a separate lead-in would leave a hidden edge at the seam, and the plug catches on it. The step and the
    bevel of one side form one solid, because the edge between them points into the hole.
    """
    p, lead, low = profile(c, SOCKET), c["lead_in"], -c["insertion_depth"] - WALL
    chains = {"wide": (7, 0), "side_pos": (0, 1), "bevel_pos": (1, 2, 3), "narrow": (3, 4), "bevel_neg": (4, 5, 6),
              "side_neg": (6, 7)}
    walls = []
    for name, ids in chains.items():
        inner, outer = _band([p[i] for i in ids], 0.0)
        mouth, _ = _band([p[i] for i in ids], lead)
        walls.append(Hull(name, tuple((*q, z) for ring, z in ((inner + outer, low), (inner, -lead), (mouth + outer, 0.0))
                                      for q in ring)))
    return walls


def plug_hulls(c: dict, flipped: bool = False) -> list[Hull]:
    """The plug shell as two convex solids, origin at its centre. flipped = turned upside down (180 degrees about z)."""
    s, z = -1 if flipped else 1, c["insertion_depth"] / 2
    p = [(s * x, s * y) for x, y in profile(c, PLUG)]
    return [Hull(name, tuple((*p[i], e) for i in ids for e in (-z, z)))
            for name, ids in (("shell_wide", (7, 0, 1, 2, 5, 6)), ("shell_narrow", (2, 3, 4, 5)))]


def max_tilt_deg(c: dict, depth_mm: float) -> float:
    """Largest tilt about the long side that the clearance allows at this depth."""
    return math.degrees(math.atan((c["socket_opening_h"] - c["plug_shell_h"]) / depth_mm))
```

- [x] **Step 4: 執行，確認通過**

```bash
cd agents/tactilebot && $PY -m unittest hdmi_env.tests.test_config_geometry
```

預期：`Ran 6 tests`、`OK`


- [x] **Step 5: Commit**

```bash
git add agents/tactilebot/hdmi_env && git commit -m "feat(hdmi_env): add connector dimensions and collision shapes"
```

### Task 3: 彈片的力對深度模型

**Files:**
- Create: `agents/tactilebot/hdmi_env/physics/latch.py`
- Test: `agents/tactilebot/hdmi_env/tests/test_latch.py`

**Interfaces:**
- Consumes: `load("connector")`
- Produces: Warp struct `Latch`；`make_latch(c, device=None, stiffness=1e6) -> Latch`；Warp func `latch_force(latch, depth, step, held) -> float`（單位 m、N，正值為往外）

- [x] **Step 1: 寫會失敗的測試**

`agents/tactilebot/hdmi_env/tests/test_latch.py`：

```python
import unittest

import warp as wp

from hdmi_env.config.load import load
from hdmi_env.physics.latch import Latch, latch_force, make_latch

wp.config.quiet = True


@wp.kernel
def _path(latch: Latch, depth: wp.array(dtype=wp.float32), out: wp.array(dtype=wp.float32)):
    held, last = float(0.0), float(0.0)
    for i in range(depth.shape[0]):
        held = latch_force(latch, depth[i], depth[i] - last, held)
        last = depth[i]
        out[i] = held


def path(c, mm):
    d, out = wp.array([v * 1e-3 for v in mm], dtype=wp.float32, device="cpu"), wp.zeros(len(mm), device="cpu")
    wp.launch(_path, 1, [make_latch(c, "cpu"), d], [out], device="cpu")
    return out.numpy()


class LatchTest(unittest.TestCase):
    def setUp(self):
        self.c = load("connector")
        self.inward = [i * 0.01 for i in range(681)]

    def test_peaks_and_direction(self):
        f = path(self.c, self.inward + self.inward[::-1])
        self.assertAlmostEqual(f.max(), 34.0, places=1)
        self.assertAlmostEqual(f.min(), -12.9, places=1)
        self.assertAlmostEqual(f[-1], 0.0, places=3)

    def test_worn_connector_scales_both_peaks(self):
        f = path({**self.c, "connector_state": 0.45}, self.inward + self.inward[::-1])
        self.assertAlmostEqual(f.max(), 15.3, places=1)
        self.assertAlmostEqual(f.min(), -5.8, places=1)

    def test_seated_plug_holds_without_a_push(self):
        f = path(self.c, self.inward + [6.79, 6.78, 6.77, 6.77, 6.77])
        self.assertEqual(f[-1], f[-3])
        self.assertLess(abs(f[-1]), 34 * 0.7)


if __name__ == "__main__":
    unittest.main()
```

- [x] **Step 2: 執行，確認失敗**

```bash
cd agents/tactilebot && $PY -m unittest hdmi_env.tests.test_latch
```

預期：FAIL，`No module named 'hdmi_env.physics.latch'`

- [x] **Step 3: 實作**

`agents/tactilebot/hdmi_env/physics/latch.py`：

```python
"""Axial resistance of the HDMI latch springs as a force over depth, with static holding (Warp, runs inside the step).

The springs act like dry friction whose limit depends on depth and direction: the force follows a stiff spring up to
that limit, so a seated plug stays put without a push.
"""
import warp as wp


@wp.struct
class Latch:
    depth: wp.array(dtype=wp.float32)  # m, breakpoints of the curve
    ratio: wp.array(dtype=wp.float32)  # force / peak at the breakpoints
    peak_in: wp.float32  # N
    peak_out: wp.float32  # N
    stiffness: wp.float32  # N/m


def make_latch(c: dict, device=None, stiffness: float = 1.0e6) -> Latch:
    latch = Latch()
    full = c["insertion_depth"] * 1e-3
    latch.depth = wp.array([d * full for d in c["force_shape_depth"]], dtype=wp.float32, device=device)
    latch.ratio = wp.array(c["force_shape_ratio"], dtype=wp.float32, device=device)
    latch.peak_in = c["insert_peak"] * c["connector_state"]
    latch.peak_out = c["unplug_peak"] * c["connector_state"]
    latch.stiffness = stiffness
    return latch


@wp.func
def curve(latch: Latch, depth: wp.float32) -> wp.float32:
    n = latch.depth.shape[0]
    if depth <= 0.0:
        return 0.0
    for i in range(1, n):
        if depth <= latch.depth[i]:
            a = (depth - latch.depth[i - 1]) / (latch.depth[i] - latch.depth[i - 1])
            return latch.ratio[i - 1] + a * (latch.ratio[i] - latch.ratio[i - 1])
    return latch.ratio[n - 1]


@wp.func
def latch_force(latch: Latch, depth: wp.float32, step: wp.float32, held: wp.float32) -> wp.float32:
    """New force along the pull-out direction (+ = out of the socket). step = depth change, held = last force."""
    r = curve(latch, depth)
    return wp.clamp(held + latch.stiffness * step, -r * latch.peak_out, r * latch.peak_in)
```

- [x] **Step 4: 執行，確認通過**

```bash
cd agents/tactilebot && $PY -m unittest hdmi_env.tests.test_latch
```

預期：`Ran 3 tests`、`OK`


- [x] **Step 5: Commit**

```bash
git add agents/tactilebot/hdmi_env && git commit -m "feat(hdmi_env): add latch force over depth"
```

### Task 4: 成功判定

**Files:**
- Create: `agents/tactilebot/hdmi_env/env/grading.py`
- Test: `agents/tactilebot/hdmi_env/tests/test_grading.py`

**Interfaces:**
- Consumes: `load("success")`
- Produces: `PlugState(t, depth, lateral, tilt, push, in_hand, shift, turn)`；`slipped(s, lim) -> bool`；`inserted(trace, lim, full_depth) -> bool`；`unplugged(s, lim) -> bool`。G1 之後的環境用它評分

- [x] **Step 1: 寫會失敗的測試**

`agents/tactilebot/hdmi_env/tests/test_grading.py`：

```python
import unittest
from dataclasses import replace

from hdmi_env.config.load import load
from hdmi_env.env.grading import PlugState, inserted, slipped, unplugged

FULL = 6.8
GOOD = PlugState(t=0, depth=6.79, lateral=0.05, tilt=0.3, push=1.0, in_hand=True, shift=0.02, turn=0.1)
BAD = {"not seated": dict(depth=5.79), "half way": dict(depth=3.4), "tilted": dict(tilt=1.1), "off centre": dict(lateral=0.11),
       "still pushed": dict(push=3.0), "slipped": dict(shift=-0.31), "turned": dict(turn=1.1), "dropped": dict(in_hand=False),
       "pulled out": dict(depth=-6.0)}


def hold(state, seconds=2.0, dt=0.1):
    return [replace(state, t=i * dt) for i in range(round(seconds / dt) + 1)]


class GradingTest(unittest.TestCase):
    def setUp(self):
        self.lim = load("success")

    def test_seated(self):
        self.assertTrue(inserted(hold(GOOD), self.lim, FULL))
        self.assertTrue(inserted(hold(replace(GOOD, depth=5.81)), self.lim, FULL))

    def test_known_failures(self):
        for name, change in BAD.items():
            with self.subTest(name):
                self.assertFalse(inserted(hold(replace(GOOD, **change)), self.lim, FULL))

    def test_hold_must_be_unbroken(self):
        trace = hold(GOOD, 3.0)
        trace[15] = replace(trace[15], depth=5.0)
        self.assertFalse(inserted(trace[:31], self.lim, FULL))
        self.assertFalse(inserted(hold(GOOD, 1.9), self.lim, FULL))

    def test_force_limit_counts_for_the_whole_insertion(self):
        trace = [replace(GOOD, t=-1, depth=2.7, push=44.2)] + hold(GOOD)
        self.assertFalse(inserted(trace, self.lim, FULL))

    def test_unplugged(self):
        out = replace(GOOD, depth=-5.0)
        self.assertTrue(unplugged(out, self.lim))
        for change in (dict(depth=-4.9), dict(in_hand=False), dict(shift=0.31)):
            self.assertFalse(unplugged(replace(out, **change), self.lim))
        self.assertFalse(slipped(replace(GOOD, shift=0.3), self.lim))


if __name__ == "__main__":
    unittest.main()
```

- [x] **Step 2: 執行，確認失敗**

```bash
cd agents/tactilebot && $PY -m unittest hdmi_env.tests.test_grading
```

預期：FAIL，`No module named 'hdmi_env.env.grading'`

- [x] **Step 3: 實作**

`agents/tactilebot/hdmi_env/env/grading.py`：

```python
"""Success tests on simulator truth. Scoring only: never an input of a skill or a policy. mm, deg, s, N."""
from dataclasses import dataclass


@dataclass(frozen=True)
class PlugState:
    t: float
    depth: float  # tip below the mouth plane; negative = outside
    lateral: float
    tilt: float
    push: float  # axial force the hand puts on the plug
    in_hand: bool
    shift: float  # plug relative to the fingers, against the pose before socket contact
    turn: float


def slipped(s: PlugState, lim: dict) -> bool:
    return not s.in_hand or abs(s.shift) > lim["slip_max_shift"] or abs(s.turn) > lim["slip_max_turn"]


def _at_seat(s: PlugState, lim: dict, full_depth: float) -> bool:
    return (abs(full_depth - s.depth) <= lim["seat_max_gap"] and s.lateral <= lim["seat_max_lateral"]
            and s.tilt <= lim["seat_max_tilt"] and abs(s.push) < lim["seat_max_push"] and not slipped(s, lim))


def inserted(trace: list[PlugState], lim: dict, full_depth: float) -> bool:
    """Seated, relaxed and not slipped for seat_hold_s without a break, and never pushed above the limit."""
    if any(abs(s.push) > lim["insert_max_force"] for s in trace):
        return False
    since = None
    for s in trace:
        if not _at_seat(s, lim, full_depth):
            since = None
        elif since is None:
            since = s.t
        if since is not None and s.t - since >= lim["seat_hold_s"] - 1e-9:
            return True
    return False


def unplugged(s: PlugState, lim: dict) -> bool:
    return s.depth <= -lim["unplug_min_clearance"] and not slipped(s, lim)
```

- [x] **Step 4: 執行，確認通過**

```bash
cd agents/tactilebot && $PY -m unittest hdmi_env.tests.test_grading
```

預期：`Ran 5 tests`、`OK`


- [x] **Step 5: Commit**

```bash
git add agents/tactilebot/hdmi_env && git commit -m "feat(hdmi_env): add insertion and unplug grading"
```

### Task 5: 插入與拔出場景

**Files:**
- Create: `agents/tactilebot/hdmi_env/physics/g0_scene.py`
- Test: `agents/tactilebot/hdmi_env/tests/test_socket.py`

**Interfaces:**
- Consumes: Task 2 的 `Hull`、`socket_floor`、`socket_walls`、`plug_hulls`；Task 3 的 `Latch`、`make_latch`、`latch_force`
- Produces: `G0Cfg(dt, offset_mm, tilt_deg, flipped, ...)`；`run(c, g, device=None) -> dict`，鍵為 `cfg`、`seated`（`depth`、`lateral`、`tilt`、`latch`、`push`）、`insert_peak`、`unplug_peak`、`latch_in`、`latch_out`、`penetration_mm`、`out`、`trace`

- [x] **Step 1: 寫會失敗的測試**

`agents/tactilebot/hdmi_env/tests/test_socket.py`：

```python
"""Uses the GPU when there is one and falls back to the CPU."""
import unittest

import warp as wp

from hdmi_env.config.load import load
from hdmi_env.physics.g0_scene import G0Cfg, run

wp.config.quiet = True


class SocketTest(unittest.TestCase):
    def setUp(self):
        self.c = load("connector")
        self.full = self.c["insertion_depth"] - G0Cfg().stop_short_mm - 0.05

    def test_aligned_insertion_matches_the_set_peaks(self):
        r = run(self.c, G0Cfg())
        self.assertAlmostEqual(r["insert_peak"], 34.0, delta=3.4)
        self.assertAlmostEqual(r["unplug_peak"], 12.9, delta=1.29)
        self.assertGreater(r["seated"]["depth"], self.full)
        self.assertLess(abs(r["seated"]["push"]), 3.0)
        self.assertLessEqual(r["penetration_mm"], 0.02)
        self.assertTrue(r["out"])

    def test_offset_inside_the_lead_in_is_guided_and_outside_is_blocked(self):
        near, far = run(self.c, G0Cfg(offset_mm=0.5)), run(self.c, G0Cfg(offset_mm=1.0))
        self.assertGreater(near["seated"]["depth"], self.full)
        self.assertLessEqual(near["penetration_mm"], 0.02)
        self.assertLessEqual(near["seated"]["lateral"], 0.07)
        self.assertLess(far["seated"]["depth"], 0.5)

    def test_tilted_and_offset_plug_does_not_catch_on_the_lead_in(self):
        r = run(self.c, G0Cfg(offset_mm=0.5, tilt_deg=1.0))
        self.assertGreater(r["seated"]["depth"], self.full)
        self.assertLessEqual(r["penetration_mm"], 0.02)
        self.assertLess(r["insert_peak"], 60.0)

    def test_upside_down_plug_is_blocked_at_the_mouth(self):
        self.assertLess(run(self.c, G0Cfg(flipped=True))["seated"]["depth"], 0.5)


if __name__ == "__main__":
    unittest.main()
```

- [x] **Step 2: 執行，確認失敗**

```bash
cd agents/tactilebot && $PY -m unittest hdmi_env.tests.test_socket
```

預期：FAIL，`No module named 'hdmi_env.physics.g0_scene'`

- [x] **Step 3: 實作**

`agents/tactilebot/hdmi_env/physics/g0_scene.py`：

```python
"""G0: the plug shell on a compliant holder, pushed into the socket and pulled out on a fixed path. Newton only."""
from dataclasses import asdict, dataclass

import numpy as np
import warp as wp
from scipy.spatial import ConvexHull

import newton
from newton.solvers import SolverMuJoCo

from .geometry import Hull, plug_hulls, socket_floor, socket_walls
from .latch import Latch, latch_force, make_latch

HOLDER = (0.5, 5e-4)  # kg, kg m2: a gripper-sized holder, so that the stiff springs stay stable
DAMP = (150.0, 150.0, 300.0, 0.1, 0.1)  # N s/m, N m s/rad
START = 2.0  # mm, plug tip above the mouth at the start


@dataclass(frozen=True)
class G0Cfg:
    dt: float = 0.00025
    offset_mm: float = 0.0
    tilt_deg: float = 0.0
    speed_mm_s: float = 10.0
    axial_n_mm: float = 250.0  # 0.004 mm/N flange compliance, measured in position-following mode
    lateral_n_mm: float = 50.0
    tilt_nm_rad: float = 20.0
    max_push: float = 60.0
    wall_friction: float = 0.2
    flipped: bool = False  # plug upside down
    stop_short_mm: float = 0.12  # stop before the floor: 0.08 mm of over-travel already adds 20 N


def mjcf(c: dict, g: G0Cfg) -> str:
    z0 = (c["insertion_depth"] / 2 + START) * 1e-3
    floor = socket_floor(c)
    pos, half = (" ".join(f"{v * 1e-3:.9g}" for v in t) for t in (floor.pos, floor.half))
    return f"""<mujoco>
    <default><geom friction="{g.wall_friction} 0.005 0.0001" solref="{2 * g.dt} 1" solimp="0.99 0.999 0.0001" condim="3"/></default>
    <worldbody><geom name="floor" type="box" pos="{pos}" size="{half}"/><body name="plug" pos="0 0 {z0}">
      <joint name="x" type="slide" axis="1 0 0"/><joint name="y" type="slide" axis="0 1 0"/>
      <joint name="z" type="slide" axis="0 0 1"/><joint name="rx" type="hinge" axis="1 0 0"/>
      <joint name="ry" type="hinge" axis="0 1 0"/>
      <inertial pos="0 0 0" mass="{HOLDER[0]}" diaginertia="{HOLDER[1]} {HOLDER[1]} {HOLDER[1]}"/>
    </body></worldbody></mujoco>"""


def _mesh(solid: Hull) -> newton.Mesh:
    """Closed triangle mesh of a convex solid, normals outwards."""
    p = np.array(solid.points, np.float64) * 1e-3
    h = ConvexHull(p)
    out = [t if np.dot(np.cross(p[t[1]] - p[t[0]], p[t[2]] - p[t[0]]), e[:3]) > 0 else t[::-1]
           for t, e in zip(h.simplices, h.equations)]
    return newton.Mesh(p.astype(np.float32), np.array(out, np.int32).reshape(-1))


def build(c: dict, g: G0Cfg, device=None) -> newton.Model:
    b = newton.ModelBuilder()
    b.add_mjcf(mjcf(c, g))
    for body, solids in ((-1, socket_walls(c)), (0, plug_hulls(c, g.flipped))):
        for s in solids:
            b.add_shape_convex_hull(body, mesh=_mesh(s), label=s.name,
                                    cfg=newton.ModelBuilder.ShapeConfig(mu=g.wall_friction, density=0.0))
    model = b.finalize(device=device)
    model.set_gravity((0.0, 0.0, 0.0))
    floor = next(i for i, n in enumerate(model.shape_label) if n.endswith("floor"))
    for name in ("condim", "geom_solimp", "solref", "solref_mode"):  # give the hulls the contact settings of the MJCF
        a = getattr(model.mujoco, name)
        a.assign(np.repeat(a.numpy()[floor:floor + 1], model.shape_count, axis=0))
    return model


@wp.kernel
def drive(q: wp.array(dtype=wp.float32), qd: wp.array(dtype=wp.float32), goal: wp.array(dtype=wp.float32),
          rate: wp.array(dtype=wp.float32), gain: wp.array(dtype=wp.float32), damp: wp.array(dtype=wp.float32),
          max_push: wp.float32, dt: wp.float32, latch: Latch, mem: wp.array(dtype=wp.float32),
          f: wp.array(dtype=wp.float32)):
    goal[2] = goal[2] + rate[0] * dt
    for i in range(5):
        f[i] = gain[i] * (goal[i] - q[i]) - damp[i] * qd[i]
    push = wp.clamp(gain[2] * (goal[2] - q[2]), -max_push, max_push)
    depth = -(q[2] + START * 0.001)
    held = latch_force(latch, depth, depth - mem[0], mem[1])
    mem[0] = depth
    mem[1] = held
    mem[2] = wp.max(mem[2], held)  # peak while pushing in
    mem[3] = wp.min(mem[3], held)  # peak while pulling out
    mem[4] = push
    mem[6] = wp.max(mem[6], -push)  # hand force while pushing in
    mem[7] = wp.max(mem[7], push)  # hand force while pulling out
    f[2] = push + held + damp[2] * (rate[0] - qd[2])


@wp.kernel
def deepest(dist: wp.array(dtype=wp.float32), count: wp.array(dtype=wp.int32), mem: wp.array(dtype=wp.float32)):
    i = wp.tid()
    if i < count[0]:
        wp.atomic_max(mem, 5, -dist[i])


def run(c: dict, g: G0Cfg, device=None) -> dict:
    """Insert, relax the push, pull out. Returns peaks, pose at the seat and the deepest wall penetration."""
    model = build(c, g, device)
    solver = SolverMuJoCo(model, solver="newton", integrator="implicitfast", cone="elliptic", impratio=10.0,
                          iterations=100, ls_iterations=50, tolerance=1e-8, njmax=600, nconmax=160,
                          use_mujoco_contacts=False)
    pipeline = newton.CollisionPipeline(model)  # MuJoCo Warp's own box contacts drop points for single steps
    contacts = pipeline.contacts()
    s0, s1, control = model.state(), model.state(), model.control()
    arr = lambda v: wp.array(np.asarray(v, np.float32), device=device)
    goal = arr([g.offset_mm * 1e-3, 0, 0, np.radians(g.tilt_deg), 0])
    s0.joint_q.assign(goal)
    rate, mem, latch = arr([0.0]), arr(np.zeros(8)), make_latch(c, device)
    gain = arr([g.lateral_n_mm * 1e3] * 2 + [g.axial_n_mm * 1e3] + [g.tilt_nm_rad] * 2)
    damp = arr(DAMP)
    block = int(round(0.01 / g.dt / 2)) * 2

    def steps():
        nonlocal s0, s1
        for _ in range(block):
            wp.launch(drive, 1, [s0.joint_q, s0.joint_qd, goal, rate, gain, damp, g.max_push, g.dt, latch, mem],
                      [control.joint_f], device=device)
            pipeline.collide(s0, contacts)
            solver.step(s0, s1, control, contacts, g.dt)
            wp.launch(deepest, solver.mjw_data.contact.dist.shape[0],
                      [solver.mjw_data.contact.dist, solver.mjw_data.nacon, mem], device=device)
            s0, s1 = s1, s0

    if model.device.is_cuda:
        with wp.ScopedCapture(device=device) as cap:
            steps()
        advance = lambda: wp.capture_launch(cap.graph)
    else:
        advance = steps

    trace, seat, full = [], None, c["insertion_depth"]

    def sample(phase):
        advance()
        q, m = s0.joint_q.numpy(), mem.numpy()
        depth, tilt = float(m[0] * 1e3), float(np.degrees(np.hypot(q[3], q[4])))
        lateral = float(np.hypot(q[0], q[1]) * 1e3)
        trace.append(dict(phase=phase, depth=depth, lateral=lateral, tilt=tilt, latch=float(m[1]), push=float(m[4])))
        return trace[-1]

    rate.assign([-g.speed_mm_s * 1e-3])
    for _ in range(int((full + START + 1.5) / g.speed_mm_s / (block * g.dt))):  # 1.5 mm over-travel
        if sample("insert")["depth"] >= full - g.stop_short_mm:
            break
    rate.assign([0.0])
    for _ in range(50):  # relax: the hand follows the plug until it no longer pushes, but keeps the grip
        target = goal.numpy()
        target[2] = s0.joint_q.numpy()[2]
        goal.assign(target)
        seat = sample("hold")
    rate.assign([g.speed_mm_s * 1e-3])
    for _ in range(int((full + 8.0) / g.speed_mm_s / (block * g.dt))):
        if sample("unplug")["depth"] < -5.0:
            break
    m = mem.numpy()
    return dict(cfg=asdict(g), seated=dict(seat), latch_in=float(m[2]), latch_out=float(-m[3]),
                insert_peak=float(m[6]), unplug_peak=float(m[7]),
                penetration_mm=float(m[5] * 1e3), out=trace[-1]["depth"] < -5.0, trace=trace)
```

- [x] **Step 4: 執行，確認通過**

```bash
cd agents/tactilebot && $PY -m unittest hdmi_env.tests.test_socket
```

預期：`Ran 4 tests`、`OK`（約 30 秒，需要 GPU）


- [x] **Step 5: Commit**

```bash
git add agents/tactilebot/hdmi_env && git commit -m "feat(hdmi_env): add plug and socket contact scene"
```

### Task 6: 夾持與滑移

**Files:**
- Create: `agents/tactilebot/hdmi_env/physics/grip.py`
- Test: `agents/tactilebot/hdmi_env/tests/test_grip.py`

**Interfaces:**
- Consumes: 無
- Produces: `GripCfg(grip_n, friction, pull_n, hold_s, dt, impratio)`；`needed_friction(pull_n, grip_n) -> float`；`hold(g, device=None) -> dict`，鍵為 `shift_mm`、`creep_mm_10s`、`slipped`、`needed_friction`

- [x] **Step 1: 寫會失敗的測試**

`agents/tactilebot/hdmi_env/tests/test_grip.py`：

```python
import unittest

import warp as wp

from hdmi_env.physics.grip import GripCfg, hold, needed_friction

wp.config.quiet = True


class GripTest(unittest.TestCase):
    def test_slip_starts_where_friction_says(self):
        self.assertAlmostEqual(needed_friction(34, 20), 0.85)
        self.assertTrue(hold(GripCfg(friction=0.80))["slipped"])
        self.assertFalse(hold(GripCfg(friction=0.90))["slipped"])

    def test_a_held_plug_does_not_creep(self):
        r = hold(GripCfg())
        self.assertLessEqual(abs(r["creep_mm_10s"]), 0.05)
        self.assertLessEqual(abs(r["shift_mm"]), 0.05)


if __name__ == "__main__":
    unittest.main()
```

- [x] **Step 2: 執行，確認失敗**

```bash
cd agents/tactilebot && $PY -m unittest hdmi_env.tests.test_grip
```

預期：FAIL，`No module named 'hdmi_env.physics.grip'`

- [x] **Step 3: 實作**

`agents/tactilebot/hdmi_env/physics/grip.py`：

```python
"""Does the plug slip between the two finger pads? Two pads squeeze the plug body while an axial load pulls on it."""
from dataclasses import dataclass

import numpy as np
import warp as wp

import newton
from newton.solvers import SolverMuJoCo

LOST = 5.0  # mm; past this the plug counts as pulled out


@dataclass(frozen=True)
class GripCfg:
    grip_n: float = 20.0  # per finger; GF220 rating
    friction: float = 1.0  # gel on plug housing, assumed until measured
    pull_n: float = 34.0
    hold_s: float = 2.0
    dt: float = 0.00025
    impratio: float = 1000.0  # 10 creeps 0.8 mm in 10 s; 5000 jumps


def needed_friction(pull_n: float, grip_n: float) -> float:
    return pull_n / (2 * grip_n)


def _mjcf(g: GripCfg) -> str:
    def geom(size, own, other, mass):
        return (f'<geom type="box" size="{size}" mass="{mass}" contype="{own}" conaffinity="{other}" condim="4" '
                f'friction="{g.friction} 0.005 0.0001" solref="{2 * g.dt} 1" solimp="0.99 0.999 0.0001"/>')
    pad = geom(".0099 .004 .0149", 2, 1, 0.1)  # GF220 gel face 19.8 x 29.8 mm
    return f"""<mujoco><worldbody><body name="plug"><freejoint/>{geom(".010 .0055 .0125", 1, 2, 0.03)}</body>
    <body name="a" pos="0 .0095 0"><joint name="ja" axis="0 -1 0" type="slide" damping="20"/>{pad}</body>
    <body name="b" pos="0 -.0095 0"><joint name="jb" axis="0 1 0" type="slide" damping="20"/>{pad}</body>
    </worldbody></mujoco>"""


def hold(g: GripCfg, device=None) -> dict:
    """shift_mm: plug movement under load (None = pulled out). creep_mm_10s: drift while the load is constant."""
    b = newton.ModelBuilder()
    b.add_mjcf(_mjcf(g))
    model = b.finalize(device=device)
    model.set_gravity((0.0, 0.0, 0.0))
    solver = SolverMuJoCo(model, solver="newton", integrator="implicitfast", cone="elliptic", impratio=g.impratio,
                          iterations=100, ls_iterations=50, tolerance=1e-8, njmax=200, nconmax=64,
                          use_mujoco_contacts=False)
    pipeline = newton.CollisionPipeline(model)  # MuJoCo Warp's own box contacts drop points for single steps
    contacts = pipeline.contacts()
    s0, s1, control = model.state(), model.state(), model.control()
    block = int(round(0.01 / g.dt / 2)) * 2

    def steps():
        nonlocal s0, s1
        for _ in range(block):
            pipeline.collide(s0, contacts)
            solver.step(s0, s1, control, contacts, g.dt)
            s0, s1 = s1, s0

    if model.device.is_cuda:
        with wp.ScopedCapture(device=device) as cap:
            steps()
        advance = lambda: wp.capture_launch(cap.graph)
    else:
        advance = steps

    def load(pull, blocks, ramp=False):
        for i in range(blocks):
            f = np.zeros(model.joint_dof_count, np.float32)
            f[2] = pull * ((i + 1) / blocks if ramp else 1.0)
            f[6:8] = g.grip_n
            control.joint_f.assign(f)
            advance()
        return float(s0.joint_q.numpy()[2] * 1e3)

    start = load(0.0, 40)
    loaded = load(g.pull_n, 50, ramp=True)
    end = load(g.pull_n, int(g.hold_s / 0.01))
    lost = not abs(end - start) < LOST
    return dict(shift_mm=None if lost else end - start, creep_mm_10s=None if lost else (end - loaded) * 10 / g.hold_s,
                slipped=lost, needed_friction=needed_friction(g.pull_n, g.grip_n))
```

- [x] **Step 4: 執行，確認通過**

```bash
cd agents/tactilebot && $PY -m unittest hdmi_env.tests.test_grip
```

預期：`Ran 2 tests`、`OK`（約 15 秒，需要 GPU）


- [x] **Step 5: Commit**

```bash
git add agents/tactilebot/hdmi_env && git commit -m "feat(hdmi_env): add grip slip model"
```

### Task 7: G0 閘門與結果圖

**Files:**
- Create: `agents/tactilebot/hdmi_env/tools/g0.py`
- Create: `agents/tactilebot/hdmi_env/tools/report.py`
- Create: `agents/tactilebot/hdmi_env/README.md`

**Interfaces:**
- Consumes: `doctor.gpu`、`load`、`run`、`G0Cfg`、`hold`、`GripCfg`、`profile`、`socket_walls`
- Produces: `python -m hdmi_env.tools.g0 --out <folder>` 寫出 `result.json`、`traces.json`，全部通過時 exit code 0；`python -m hdmi_env.tools.report <folder>` 寫出 `report.png`、`insert.gif`

- [x] **Step 1: 實作閘門與結果圖**

`agents/tactilebot/hdmi_env/tools/g0.py`：

```python
"""Run gate G0 and write result.json. Exit code 0 only when every check passes."""
import argparse
import json
import time
from pathlib import Path

import warp as wp

from hdmi_env.config.load import load
from hdmi_env.physics.g0_scene import G0Cfg, run
from hdmi_env.physics.grip import GripCfg, hold
from hdmi_env.tools.doctor import gpu


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--min_free_mib", type=int, default=2000)
    a = p.parse_args()
    if (free := gpu()[0]) < a.min_free_mib:
        raise SystemExit(f"only {free} MiB of GPU memory free, need {a.min_free_mib}")
    wp.config.quiet = True
    t0, c, full = time.time(), load("connector"), load("connector")["insertion_depth"]
    cases = {"aligned": G0Cfg(), "offset_0.5": G0Cfg(offset_mm=0.5), "offset_1.0": G0Cfg(offset_mm=1.0),
             "tilt_2": G0Cfg(tilt_deg=2.0), "offset_and_tilt": G0Cfg(offset_mm=0.5, tilt_deg=1.0), "half_step": G0Cfg(dt=G0Cfg.dt / 2),
             "upside_down": G0Cfg(flipped=True)}
    r = {k: run(c, g) for k, g in cases.items()}
    worn = {s: run({**c, "connector_state": s}, G0Cfg()) for s in (0.45, 1.2)}
    close = lambda got, want, tol: abs(got - want) <= tol * want
    checks = {
        "S1 insert peak within 10 %": close(r["aligned"]["insert_peak"], c["insert_peak"], 0.10),
        "S1 unplug peak within 10 %": close(r["aligned"]["unplug_peak"], c["unplug_peak"], 0.10),
        "worn and tight connectors within 10 %": all(
            close(v["insert_peak"], s * c["insert_peak"], 0.10) and close(v["unplug_peak"], s * c["unplug_peak"], 0.10)
            for s, v in worn.items()),
        "penetration <= 0.02 mm": max(v["penetration_mm"] for v in r.values()) <= 0.02,
        "0.5 mm offset is guided in": min(r[k]["seated"]["depth"] for k in ("offset_0.5", "offset_and_tilt")) >= full - 0.2,
        "1.0 mm offset is blocked": r["offset_1.0"]["seated"]["depth"] <= 0.5,
        "upside-down plug is blocked": r["upside_down"]["seated"]["depth"] <= 0.5,
        "half step changes peaks <= 5 %": all(
            close(r["half_step"][k], r["aligned"][k], 0.05) for k in ("insert_peak", "unplug_peak")),
    }
    still = hold(GripCfg(hold_s=10.0))
    checks["false slip <= 0.05 mm in 10 s"] = not still["slipped"] and abs(still["shift_mm"]) <= 0.05
    slip = [dict(friction=mu, grip_n=n, pull_n=round(s * c["insert_peak"], 1), **hold(GripCfg(n, mu, s * c["insert_peak"], 1.0)))
            for mu in (0.6, 0.8, 1.0, 1.2) for n in (15.0, 20.0) for s in (0.45, 1.0, 1.2)]
    a.out.mkdir(parents=True, exist_ok=True)
    result = dict(passed=all(checks.values()), checks=checks, seconds=round(time.time() - t0, 1), still=still, slip_map=slip,
                  cases={k: {x: y for x, y in v.items() if x != "trace"} for k, v in r.items()})
    (a.out / "result.json").write_text(json.dumps(result, indent=1))
    (a.out / "traces.json").write_text(json.dumps({k: v["trace"] for k, v in r.items()}))
    for k, ok in checks.items():
        print("PASS" if ok else "FAIL", k)
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
```

`agents/tactilebot/hdmi_env/tools/report.py`：

```python
"""Turn the output of tools/g0.py into one result page (report.png) and one cross-section animation (insert.gif)."""
import argparse
import json
import math
import subprocess
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFont
from scipy.spatial import ConvexHull

from hdmi_env.config.load import load
from hdmi_env.physics.geometry import PLUG, SOCKET, WALL, profile, socket_walls

INK, SOFT, GRID, BLUE, ORANGE, RED = "#191919", "#666666", "#e7e7e7", "#257de0", "#f47230", "#dc3c3d"
FONT, FACE = subprocess.run(["fc-match", "-f", "%{file}|%{index}", "Noto Sans CJK TC"], capture_output=True,
                            text=True, check=True).stdout.split("|")


def font(size: int):
    return ImageFont.truetype(FONT, size, index=int(FACE))


def curve(d: ImageDraw.ImageDraw, traces: dict, c: dict, x0=90, y0=120, w=760, h=520):
    lo, hi, deep = -30, 60, 2 * math.ceil(c["insertion_depth"] / 2)
    px = lambda depth: x0 + depth / deep * w
    py = lambda force: y0 + (hi - force) / (hi - lo) * h
    d.text((x0, y0 - 80), "手的軸向力對插入深度", font=font(24), fill=INK)
    d.text((x0, y0 - 46), "正值是往內推，負值是往外拉（N）；橫軸是深度（mm）", font=font(17), fill=SOFT)
    for f in range(lo, hi + 1, 10):
        d.line((x0, py(f), x0 + w, py(f)), fill=GRID if f else "#c2c2c2", width=1)
        d.text((x0 - 12, py(f)), str(f), font=font(16), fill=SOFT, anchor="rm")
    for z in range(0, deep + 1, 2):
        d.text((px(z), y0 + h + 10), str(z), font=font(16), fill=SOFT, anchor="mt")
    for force, name in ((c["insert_peak"], "插入設定值"), (-c["unplug_peak"], "拔出設定值")):
        for x in range(x0, x0 + w, 10):
            d.line((x, py(force), x + 6, py(force)), fill=SOFT, width=1)
        up = force > 0
        d.text((x0 + w, py(force) + (-4 if up else 26)), f"{name} {abs(force):g}", font=font(16), fill=SOFT,
               anchor="rb" if up else "rt")
    for i, (case, color, name) in enumerate((("aligned", BLUE, "對準"), ("offset_0.5", ORANGE, "側偏 0.5 mm"))):
        for phase in ("insert", "unplug"):
            pts = [(px(s["depth"]), py(-s["push"])) for s in traces[case] if s["phase"] == phase and s["depth"] >= 0]
            d.line(pts, fill=color, width=3, joint="curve")
        d.line((x0 + i * 130, y0 + h + 58, x0 + 26 + i * 130, y0 + h + 58), fill=color, width=4)
        d.text((x0 + 34 + i * 130, y0 + h + 58), name, font=font(17), fill=INK, anchor="lm")


def slip_table(d: ImageDraw.ImageDraw, rows: list, x0=930, y0=120):
    pulls = sorted({r["pull_n"] for r in rows})
    d.text((x0, y0 - 80), "插頭會不會在夾爪中滑移", font=font(24), fill=INK)
    d.text((x0, y0 - 46), "欄是插入力，列是摩擦係數與每指夾持力", font=font(17), fill=SOFT)
    for i, p in enumerate(pulls):
        d.text((x0 + 250 + i * 110, y0), f"{p:g} N", font=font(18), fill=INK, anchor="mt")
    for j, key in enumerate(sorted({(r["friction"], r["grip_n"]) for r in rows})):
        y = y0 + 44 + j * 58
        d.line((x0, y - 12, x0 + 530, y - 12), fill=GRID)
        d.text((x0, y), f"μ {key[0]:.1f}，{key[1]:g} N", font=font(18), fill=INK)
        for i, p in enumerate(pulls):
            r = next(r for r in rows if (r["friction"], r["grip_n"], r["pull_n"]) == (*key, p))
            d.text((x0 + 250 + i * 110, y), "× 滑" if r["slipped"] else "○ 夾住", font=font(18),
                   fill=RED if r["slipped"] else INK, anchor="mt")


def front(d: ImageDraw.ImageDraw, im: Image.Image, c: dict, x0=90, y0=870, k=36):
    """End view of the plug in the socket, the right way up and upside down; red = plug and socket overlap."""
    d.text((x0, y0 - 80), "插頭與插座的截面", font=font(24), fill=INK)
    d.text((x0, y0 - 46), "依 HDMI 規格 1.3 圖 4-1、4-2；藍是插頭外殼，灰是插座，紅是兩者重疊", font=font(17), fill=SOFT)
    w, h = c["socket_opening_w"] + 2 * WALL, c["socket_opening_h"] + 2 * WALL
    size = (round(w * k), round(h * k))
    for i, (s, name) in enumerate(((1, "正確方向：上下左右各留 0.05 mm，斜角處稍寬"), (-1, "上下顛倒：斜角擋住，插不進去"))):
        to = lambda pts, s: [((w / 2 + s * x) * k, (h / 2 - s * y) * k) for x, y in pts]
        hole, plug = Image.new("L", size, 0), Image.new("L", size, 0)
        ImageDraw.Draw(hole).polygon(to(profile(c, SOCKET), 1), fill=255)
        ImageDraw.Draw(plug).polygon(to(profile(c, PLUG), s), fill=255)
        tile = Image.new("RGB", size, "#b4b4b4")
        tile.paste("white", mask=hole)
        tile.paste(BLUE, mask=plug)
        tile.paste(RED, mask=ImageChops.subtract(plug, hole))
        x = x0 + i * (size[0] + 40)
        im.paste(tile, (x, y0))
        d.text((x, y0 + size[1] + 10), name, font=font(18), fill=INK)


def section(trace: list, c: dict, out: Path, step=3):
    """Side view of the offset insertion, with the lip of the socket enlarged ten times on the right."""
    walls = []
    for w in socket_walls(c):
        if w.name.startswith("side"):
            q = [(p[0], p[2]) for p in w.points]
            walls.append([q[i] for i in ConvexHull(q).vertices])
    half, tall = c["plug_shell_w"] / 2, c["insertion_depth"] / 2
    frames = []
    for s in trace[::step]:
        im = Image.new("RGB", (900, 460), "white")
        d = ImageDraw.Draw(im)
        x, z = s["lateral"], -s["depth"]
        plug = [(x - half, z), (x + half, z), (x + half, z + 2 * tall), (x - half, z + 2 * tall)]
        views = (((30, 60, 560, 440), 26, (0, -3.5)), ((600, 60, 880, 440), 200, (7.2, -0.4)))
        for box, k, (cx, cz) in views:
            tile = Image.new("RGB", (box[2] - box[0], box[3] - box[1]), "#f9f9f9")
            t = ImageDraw.Draw(tile)
            to = lambda pts: [(tile.width / 2 + (a - cx) * k, tile.height / 2 - (b - cz) * k) for a, b in pts]
            t.polygon(to(plug), fill=BLUE)
            for w in walls:
                t.polygon(to(w), fill="#9c9c9c")
            im.paste(tile, box[:2])
        phase = {"insert": "插入", "hold": "放鬆", "unplug": "拔出"}[s["phase"]]
        d.text((30, 20), f"{phase}　深度 {s['depth']:.2f} mm　側偏 {s['lateral']:.2f} mm　手的力 {-s['push']:.1f} N",
               font=font(20), fill=INK)
        d.text((600, 20), "孔口放大", font=font(20), fill=SOFT)
        frames.append(im.quantize(32))
    frames[0].save(out, save_all=True, append_images=frames[1:], duration=60, loop=0)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("run", type=Path, help="output folder of tools/g0.py")
    run = p.parse_args().run
    c, r, t = load("connector"), json.loads((run / "result.json").read_text()), json.loads((run / "traces.json").read_text())
    im = Image.new("RGB", (1500, 1240), "white")
    d = ImageDraw.Draw(im)
    curve(d, t, c)
    slip_table(d, r["slip_map"])
    front(d, im, c)
    im.save(run / "report.png")
    section(t["offset_0.5"], c, run / "insert.gif")


if __name__ == "__main__":
    main()
```

- [x] **Step 2: 執行閘門**（筆電約 75 秒）

```bash
cd agents/tactilebot && $PY -m hdmi_env.tools.g0 --out var/hdmi_env/runs/g0
```

預期：9 行 `PASS`，exit code 0。任何一行 `FAIL` 就停下來回報數值，不改標準。

- [x] **Step 3: 產生並檢視結果圖**

```bash
cd agents/tactilebot && $PY -m hdmi_env.tools.report var/hdmi_env/runs/g0
```

打開 `report.png` 與 `insert.gif`：對準的曲線峰值落在 34.0 與 12.9 N 的虛線上；動畫中藍色插頭沒有進入灰色壁面；截面圖含斜角，上下顛倒時有紅色重疊。

- [x] **Step 4: 確認閘門抓得到錯誤**

```bash
cd agents/tactilebot && $PY - <<'EOF'
from hdmi_env.config.load import load
from hdmi_env.physics.g0_scene import G0Cfg, run
r = run(load("connector"), G0Cfg(axial_n_mm=20.0, max_push=20.0))
print(round(r["insert_peak"], 1), round(r["seated"]["depth"], 2))
EOF
```

預期：印出約 `20.0 1.81`。推力上限只有 20 N 時插不到底，峰值也不在 34.0 ± 3.4 N 內，代表檢查有鑑別力。

- [x] **Step 5: 寫 README**

`agents/tactilebot/hdmi_env/README.md`：

````markdown
# hdmi_env：Marvin HDMI 插拔環境（Isaac Lab 3.1）

設計見 `docs/superpowers/specs/2026-12-24-marvin-hdmi-lab31-design.md`。目前完成 G0：插頭、插座、插拔力與夾持。

```bash
agents/tactilebot/hdmi_env/setup_env.sh
export NVIDIA_OMNIVERSE_PRODUCT_TELEMETRY_DISABLED=1
cd agents/tactilebot
PY=var/hdmi_env/venv/bin/python
$PY -m hdmi_env.tools.doctor
$PY -m unittest discover -s hdmi_env/tests -t .
$PY -m hdmi_env.tools.g0 --out var/hdmi_env/runs/g0
$PY -m hdmi_env.tools.report var/hdmi_env/runs/g0
```

- 截面尺寸依 HDMI Specification 1.3 圖 4-1、4-2，含斜角，插頭上下顛倒時插不進去。
- 尺寸、力與判定門檻只改 `config/*.yaml`，每個值都要附來源。
- `connector_state` 模擬接頭磨耗：1.0 是目前量測平均，0.45 是鬆掉的接頭，1.2 是最緊的接頭。
- 夾持的摩擦係數 1.0 是假設值，等實機前置測試 B 段的結果。
````

- [x] **Step 6: 執行全部測試**

```bash
cd agents/tactilebot && $PY -m unittest discover -s hdmi_env/tests -t .
```

預期：`Ran 22 tests`、`OK`

- [x] **Step 7: Commit**

```bash
git add agents/tactilebot/hdmi_env && git commit -m "feat(hdmi_env): add G0 gate, report and README"
```

## 完成後

- 把 `result.json` 的數值、`report.png` 與 `insert.gif` 交給使用者，請使用者確認 G0。
- G0 通過後另寫 G1 計畫（手臂、夾爪、相機、六維力）。G1 的第一步是在 asus-4090 用 OVRTX 算一張圖。

## Spec 對照

| Spec 的 G0 要求 | Task |
|---|---|
| 峰值力誤差 ≤ 10%，含接頭狀態係數 | 3、5、7 |
| 穿透 ≤ 0.02 mm；側偏導正與擋住；步長減半 | 2、5、7 |
| 假滑移 ≤ 0.05 mm；滑移對照表 | 6、7 |
| 成功判定與已知失敗狀態 | 4 |
| 尺寸集中在參數檔並記錄來源 | 2 |
| 影片、數值檔與一頁結果 | 7 |
| 斜角與防呆方向 | 2、5、7 |
| 插座舌片、線材、外觀模型 | 不在本計畫，放在 G1 計畫 |
