# A4：O6 曲面指尖 TacMap 模擬模組 實作計畫

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 讓 OpenArm＋LinkerHand O6 手的五根指尖有可用的曲面觸覺模擬（TacMap），輸出與 Bench2Dex 相同格式，並用按壓測試驗證。

**Architecture:** 以 O6 的 `*_distal` 指腹曲面當近似感測表面；用官方 `gen_tacmap_npy.py` 的 `generate_maps` 產生表面點／法線檔；執行時把 O6 注入官方 TacMap 註冊表（字典，不改官方原始碼）；用官方 `TacMapRig` 與 `HDF5EpisodeWriter`；以運動學平板按壓測試驗證深度、零接觸、飽和與格式相容。

**Tech Stack:** Python 3.11（`env_b2d`）、trimesh、numpy、h5py、pyyaml、pytest、Isaac Sim 5.1／Isaac Lab v2.3.2（只有按壓測試用到）、官方 Bench2Dex（commit `fd90dcc`，唯讀）。

**Spec:** `docs/superpowers/specs/2026-10-22-a4-curved-tacmap-o6-design.md`（含「8. 實作計畫階段的修訂」）

## Global Constraints

- 官方 Bench2Dex（`engines/sim/b2d/Bench2Dex`）**不修改任何檔案**；所有程式放在 `agents/tactilebot/o6_tacmap/`。
- 不 `git commit`（使用者自行檢視後提交）。
- 解析度 `native_resolution` = 240；`d_max` = 0.015 m；點檔單位 mm、`correction_scale` = 0.001；`flip_normals` = False（官方 13 個手中 12 個如此，按壓測試會驗證符號）。
- 感測點名稱沿用官方：`{right|left}_{thumb|index|middle|ring|little}_pad`。
- 驗證門檻（先於實作訂定，不可放寬）：命中率 ≥ 0.60（裁決，見 spec §8.5；原 0.90 對圓形指腹不可達）；沒接觸時非零像素比例 < 0.001；δ ≤ 6 mm 時 |峰值 − δ| ≤ 1.0 mm；δ ≥ 15 mm 時峰值 = 15 mm（被 `d_max` 截斷）；接觸面積隨 δ 單調不減。
- 4090 的模擬一律視窗模式（`DISPLAY=:0`）；遠端 Pegasus 完全不涉及。
- 單元測試指令：`/home/asus/miniforge3/envs/env_b2d/bin/python -m pytest agents/tactilebot/o6_tacmap/tests -q -p no:cacheprovider`（工作目錄為 repo 根目錄）。

## 計畫階段的裁決（與 spec 的差異，已寫入 spec 第 8 節）

1. **指腹法線不用 `--sensor-normal auto`，改用 URDF 關節鏈推導並明確傳入。** 實測（官方 `_urdf_pad_normal` 與 `_auto_sensor_normal` 對 O6）：右食指 URDF 法線 (0.99, 0, 0.142)（指腹朝 +x），官方 auto 卻是 (−0.904, −0.004, 0.427)（手指背面）；右拇指 URDF (0, 1, 0)、左拇指 (0, −1, 0)，auto 為 (∓1, …)。auto 會選錯面，所以必須明確傳入。
2. **ACT-Tactile 的 batch 載入驗證改為「資料集實際讀取的鍵路徑檢查」。** `ActTactileEpisodicDataset` 需要 RGB，按壓測試檔沒有相機；完整 batch 載入留到 A5（有相機）。改為檢查 `robot/tactile/tacmap/<site>` 為 `uint8 [T,240,240]` 與 `robot/tactile/meta/site_names`，以及官方 `tactile_io.read_tactile_schema` 接受。
3. **直接呼叫官方 `generate_maps()` 函式**（與 CLI 單網格模式同一段程式），而不是用 subprocess 解析 CLI 輸出：可直接取得命中率並用 `min_hit_rate=0.60` 當門檻；檔名沿用官方 `<stem>_point.npy`／`<stem>_normal.npy`。
4. **四指共用一份地圖的假設已驗證成立**：O6 食指／中指／無名指／小指的 distal 網格面數（11607）與邊界完全相同。

## Review Focus

- **左手鏡像**：左右手的 URDF 法線不同（左拇指 (0,−1,0)，右拇指 (0,1,0)）；測試必須逐側驗證法線方向與感測點坐落側，不能只測右手。
- **網格不是封閉曲面**（食指 `watertight=False`）：取樣會有未命中的格點；以命中率門檻 0.90 把關，不得靜默通過。
- **註冊表注入的可逆性與重複呼叫**：連續註冊兩次不得重複追加；`unregister` 必須讓字典回到註冊前的狀態；官方 `TacMapHandCfg` 欄位改變時要報錯而不是靜默相容。
- **單位**：npy 是 mm、`correction_scale`=0.001；按壓測試用絕對尺度（已知平板與已知 δ）驗證，不能只看相對形狀。
- **`d_max` 截斷與零接觸**：δ ≤ 0 時整張圖為 0；δ ≥ 15 mm 時峰值等於 15 mm。

## File Structure

| 檔案（`agents/tactilebot/o6_tacmap/` 下） | 責任 |
|---|---|
| `__init__.py`、`conftest.py` | 套件與測試路徑設定 |
| `paths.py` | repo 內固定路徑常數 |
| `official.py` | 載入官方 `gen_tacmap_npy` 模組、把官方 Bench2Dex 放進 `sys.path` |
| `configs/o6_sensors.yaml` | 感測器設定（解析度、`d_max`、分組、連桿對照、裁切參數） |
| `naming.py` | 感測點名稱、分組與 npy 檔名（`gen_assets` 與轉接器共用） |
| `fingertip_approx.py` | 由 URDF 推導指腹法線、裁切指腹曲面 |
| `gen_assets.py` | 產生裁切 OBJ 與 TacMap 的 npy、`assets/manifest.json` |
| `o6_tacmap_adapter.py` | 把 O6 注入／移出官方註冊表 |
| `press_metrics.py` | 深度圖統計與驗收判斷（純 Python） |
| `press_test.py` | Isaac Lab 按壓測試腳本（視窗模式） |
| `check_press.py` | 讀按壓結果並套用驗收門檻、產出報告 |
| `write_press_h5.py` | 用官方 `HDF5EpisodeWriter` 把按壓結果寫成 HDF5 並做格式檢查 |
| `README.md` | 每個步驟的可複製指令 |
| `tests/` | 單元測試 |
| `assets/`、`var/` | 產出的 OBJ／npy／manifest；驗證證據 |

---

### Task 1: 套件骨架、官方載入器、設定檔

**Files:**
- Create: `agents/tactilebot/o6_tacmap/__init__.py`、`conftest.py`、`paths.py`、`official.py`、`naming.py`、`configs/o6_sensors.yaml`、`tests/test_foundation.py`

**Interfaces:**
- Produces: `paths.{PKG,REPO_ROOT,B2D_ROOT,O6_URDF_DIR,ASSETS_DIR,CONFIG}`；`official.ensure_b2d_on_path()`、`official.load_gen_tacmap() -> module`；`naming.load_config() -> dict`、`naming.site_name(side, finger) -> str`、`naming.group_stem(side, group) -> str`、`naming.sites_of_group(side, group, cfg) -> list[str]`、`naming.link_name(side, finger, cfg) -> str`、`naming.SIDE_PREFIX = {"right": "R", "left": "L"}`

- [ ] **Step 1: 建立目錄與基礎檔案**

```bash
mkdir -p agents/tactilebot/o6_tacmap/{configs,tests,assets,var}
touch agents/tactilebot/o6_tacmap/__init__.py agents/tactilebot/o6_tacmap/tests/__init__.py
```

`agents/tactilebot/o6_tacmap/conftest.py`：

```python
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))          # makes `o6_tacmap` importable
sys.path.insert(0, str(HERE.parents[2] / "engines/sim/b2d/Bench2Dex"))   # official collector/, policy/, tools/
```

`agents/tactilebot/o6_tacmap/paths.py`：

```python
from pathlib import Path

PKG = Path(__file__).resolve().parent
REPO_ROOT = PKG.parents[2]
B2D_ROOT = REPO_ROOT / "engines/sim/b2d/Bench2Dex"
O6_URDF_DIR = REPO_ROOT / "engines/sim/IsaacLab/local_models/linkerhand_o6_urdf"
ASSETS_DIR = PKG / "assets"
CONFIG = PKG / "configs/o6_sensors.yaml"
```

`agents/tactilebot/o6_tacmap/configs/o6_sensors.yaml`：

```yaml
robot_key: openarm_o6_tacmap        # key injected into the official registries
native_resolution: 240
max_distance_m: 0.015
correction_scale: 0.001             # npy points are in mm
flip_normals: false
sides: [right, left]
fingers: [thumb, index, middle, ring, little]
mesh_for:                           # file under <urdf dir>/<side>/meshes/
  thumb: thumb_distal.STL
  index: index_distal.STL
  middle: middle_distal.STL
  ring: ring_distal.STL
  little: pinky_distal.STL
link_for:                           # URDF link name without the R_/L_ prefix
  thumb: thumb_distal
  index: index_distal
  middle: middle_distal
  ring: ring_distal
  little: pinky_distal
groups:                             # one surface map per group
  thumb: [thumb]
  four: [index, middle, ring, little]
representative:                     # finger whose distal mesh defines the group's map
  thumb: thumb
  four: index
crop:
  keep_ratio: 0.6                   # keep the distal 60% of the finger length
  normal_dot_min: 0.2               # keep faces whose normal faces the pad side
min_hit_rate: 0.60
```

`agents/tactilebot/o6_tacmap/official.py`：

```python
"""Access to the official Bench2Dex tooling without modifying it."""
import importlib.util
import sys

from .paths import B2D_ROOT

_GEN_NAME = "gen_tacmap_npy"


def ensure_b2d_on_path() -> None:
    if str(B2D_ROOT) not in sys.path:
        sys.path.insert(0, str(B2D_ROOT))


def load_gen_tacmap():
    """Load tools/asset/gen_tacmap_npy.py as a module (it is a script, not a package).

    The module must be registered in sys.modules before exec: it uses `from __future__ import annotations`
    with dataclasses, which looks the module up by name.
    """
    if _GEN_NAME in sys.modules:
        return sys.modules[_GEN_NAME]
    ensure_b2d_on_path()
    spec = importlib.util.spec_from_file_location(_GEN_NAME, B2D_ROOT / "tools/asset/gen_tacmap_npy.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[_GEN_NAME] = module
    spec.loader.exec_module(module)
    return module
```

`agents/tactilebot/o6_tacmap/naming.py`：

```python
"""Site / group / file naming shared by asset generation and the registry adapter."""
import yaml

from .paths import CONFIG

SIDE_PREFIX = {"right": "R", "left": "L"}


def load_config(path=None) -> dict:
    with open(path or CONFIG, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def site_name(side: str, finger: str) -> str:
    return f"{side}_{finger}_pad"


def link_name(side: str, finger: str, cfg: dict) -> str:
    return f"{SIDE_PREFIX[side]}_{cfg['link_for'][finger]}"


def group_stem(side: str, group: str) -> str:
    """Official naming style: RTH / R4F / LTH / L4F."""
    suffix = {"thumb": "TH", "four": "4F"}[group]
    return f"tactileSensor_map_{SIDE_PREFIX[side]}{suffix}"


def sites_of_group(side: str, group: str, cfg: dict) -> list[str]:
    return [site_name(side, f) for f in cfg["groups"][group]]
```

- [ ] **Step 2: 寫會失敗的測試**

`agents/tactilebot/o6_tacmap/tests/test_foundation.py`：

```python
from o6_tacmap import naming, official, paths


def test_paths_exist():
    assert paths.B2D_ROOT.is_dir()
    assert (paths.O6_URDF_DIR / "right/linkerhand_o6_right.urdf").is_file()
    assert (paths.O6_URDF_DIR / "left/linkerhand_o6_left.urdf").is_file()


def test_official_generator_loads_with_expected_api():
    gen = official.load_gen_tacmap()
    for name in ("generate_maps", "_urdf_pad_normal", "_auto_sensor_normal"):
        assert callable(getattr(gen, name)), name
    assert official.load_gen_tacmap() is gen          # cached, not re-executed


def test_official_registries_importable_without_isaac():
    official.ensure_b2d_on_path()
    from collector import tacmap_configs, tactile
    assert isinstance(tacmap_configs.ROBOT_KEY_TO_TACMAP_CFG, dict)
    assert isinstance(tactile.ROBOT_KEY_TO_SITE_NAMES, dict)
    assert isinstance(tactile.SUPPORTED_TACTILE_ROBOT_KEYS, list)


def test_config_and_naming():
    cfg = naming.load_config()
    assert cfg["native_resolution"] == 240 and cfg["max_distance_m"] == 0.015
    assert naming.site_name("right", "index") == "right_index_pad"
    assert naming.link_name("left", "little", cfg) == "L_pinky_distal"
    assert naming.group_stem("right", "thumb") == "tactileSensor_map_RTH"
    assert naming.group_stem("left", "four") == "tactileSensor_map_L4F"
    assert naming.sites_of_group("right", "four", cfg) == [
        "right_index_pad", "right_middle_pad", "right_ring_pad", "right_little_pad"]
    every = {f for g in cfg["groups"].values() for f in g}
    assert every == set(cfg["fingers"])               # every finger belongs to exactly one group
```

- [ ] **Step 3: 執行測試確認通過**

Run: `/home/asus/miniforge3/envs/env_b2d/bin/python -m pytest agents/tactilebot/o6_tacmap/tests/test_foundation.py -q -p no:cacheprovider`
Expected: `4 passed`。（若 `test_official_generator_loads_with_expected_api` 失敗並提到 `__dict__`，代表載入器沒先登錄 `sys.modules`，回頭檢查 `official.py`。）

- [ ] **Step 4: ledger 記錄**（在本計畫的 ledger 檔案 `.superpowers/sdd/2026-10-22-a4-curved-tacmap-o6/progress.md` 記下 Task 1 完成與測試結果；不 commit。）

---

### Task 2: 指腹法線推導與曲面裁切

**Files:**
- Create: `agents/tactilebot/o6_tacmap/fingertip_approx.py`、`tests/test_fingertip_approx.py`

**Interfaces:**
- Consumes: `official.load_gen_tacmap()`、`paths.O6_URDF_DIR`、`naming.*`
- Produces: `pad_normal_from_urdf(urdf_path, link_name) -> np.ndarray(3,)`（單位向量，連桿座標系）；`finger_axis(mesh, pad_normal) -> np.ndarray(3,)`（單位向量，由關節指向指尖）；`crop_pad(mesh, pad_normal, keep_ratio=0.6, normal_dot_min=0.2, min_faces=20) -> trimesh.Trimesh`

- [ ] **Step 1: 寫會失敗的測試**

`agents/tactilebot/o6_tacmap/tests/test_fingertip_approx.py`：

```python
import numpy as np
import pytest
import trimesh

from o6_tacmap import fingertip_approx as fa
from o6_tacmap import naming, paths


def _finger_box():
    """Synthetic finger: 20 x 12 x 40 mm, pad on +x, joint at the link origin, tip toward +z."""
    box = trimesh.creation.box(extents=(0.02, 0.012, 0.04))
    box.apply_translation((0.0, 0.0, 0.02))            # spans z in [0, 0.04]
    for _ in range(3):
        box = box.subdivide()
    return box


def test_finger_axis_points_from_joint_to_tip():
    axis = fa.finger_axis(_finger_box(), np.array([1.0, 0.0, 0.0]))
    assert np.allclose(np.linalg.norm(axis), 1.0)
    assert axis @ np.array([0.0, 0.0, 1.0]) > 0.99


def test_crop_pad_keeps_only_pad_side_faces_in_the_distal_part():
    mesh = _finger_box()
    normal = np.array([1.0, 0.0, 0.0])
    cropped = fa.crop_pad(mesh, normal, keep_ratio=0.6, normal_dot_min=0.2)
    assert len(cropped.faces) >= 20
    assert np.all(cropped.face_normals @ normal >= 0.2 - 1e-9)
    assert cropped.triangles_center[:, 2].min() >= 0.04 - 0.6 * 0.04 - 1e-9     # distal 60% only
    assert cropped.vertices[:, 0].min() > 0.009                                  # nothing from the back face


def test_crop_pad_rejects_degenerate_selection():
    with pytest.raises(ValueError):
        fa.crop_pad(_finger_box(), np.array([1.0, 0.0, 0.0]), keep_ratio=1e-6)


O6_RIGHT = paths.O6_URDF_DIR / "right/linkerhand_o6_right.urdf"
O6_LEFT = paths.O6_URDF_DIR / "left/linkerhand_o6_left.urdf"


@pytest.mark.skipif(not O6_RIGHT.exists(), reason="O6 URDF not available")
def test_o6_pad_normals_follow_the_urdf_chain_and_mirror_left_right():
    cfg = naming.load_config()
    r_idx = fa.pad_normal_from_urdf(O6_RIGHT, naming.link_name("right", "index", cfg))
    l_idx = fa.pad_normal_from_urdf(O6_LEFT, naming.link_name("left", "index", cfg))
    r_th = fa.pad_normal_from_urdf(O6_RIGHT, naming.link_name("right", "thumb", cfg))
    l_th = fa.pad_normal_from_urdf(O6_LEFT, naming.link_name("left", "thumb", cfg))
    assert r_idx @ np.array([1.0, 0.0, 0.0]) > 0.98          # index pad faces +x (measured 0.99, 0, 0.142)
    assert l_idx @ np.array([1.0, 0.0, 0.0]) > 0.98
    assert r_th @ np.array([0.0, 1.0, 0.0]) > 0.98           # right thumb pad faces +y
    assert l_th @ np.array([0.0, -1.0, 0.0]) > 0.98          # left thumb mirrored


@pytest.mark.skipif(not O6_RIGHT.exists(), reason="O6 URDF not available")
def test_o6_four_finger_meshes_are_identical_and_crop_is_usable():
    cfg = naming.load_config()
    meshes = {f: trimesh.load(paths.O6_URDF_DIR / "right/meshes" / cfg["mesh_for"][f])
              for f in ("index", "middle", "ring", "little")}
    for f in ("middle", "ring", "little"):
        assert np.allclose(meshes["index"].vertices, meshes[f].vertices), f
        assert len(meshes["index"].faces) == len(meshes[f].faces)
    n = fa.pad_normal_from_urdf(O6_RIGHT, naming.link_name("right", "index", cfg))
    cropped = fa.crop_pad(meshes["index"], n, **cfg["crop"])
    assert len(cropped.faces) >= 500
```

- [ ] **Step 2: 執行確認失敗**

Run: `/home/asus/miniforge3/envs/env_b2d/bin/python -m pytest agents/tactilebot/o6_tacmap/tests/test_fingertip_approx.py -q -p no:cacheprovider`
Expected: FAIL，`ModuleNotFoundError`／`ImportError: cannot import name 'fingertip_approx'`。

- [ ] **Step 3: 實作**

`agents/tactilebot/o6_tacmap/fingertip_approx.py`：

```python
"""Approximate curved fingertip surface from an O6 distal link mesh."""
import xml.etree.ElementTree as ET

import numpy as np
import trimesh

from .official import load_gen_tacmap


def _unit(v) -> np.ndarray:
    v = np.asarray(v, dtype=np.float64)
    return v / np.linalg.norm(v)


def pad_normal_from_urdf(urdf_path, link_name: str) -> np.ndarray:
    """Pad-facing normal in the link frame, from the URDF joint chain (official helper).

    `--sensor-normal auto` picks the finger back for the O6 index (measured), so the normal is always derived here.
    """
    root = ET.parse(str(urdf_path)).getroot()
    normal = load_gen_tacmap()._urdf_pad_normal(root, link_name)
    if normal is None:
        raise ValueError(f"cannot derive a pad normal for link {link_name!r} from {urdf_path}")
    return _unit(normal)


def finger_axis(mesh: trimesh.Trimesh, pad_normal) -> np.ndarray:
    """Unit vector along the finger, pointing from the joint (link origin) toward the tip."""
    n = _unit(pad_normal)
    verts = np.asarray(mesh.vertices, dtype=np.float64)
    centroid = verts.mean(axis=0)
    _, vecs = np.linalg.eigh(np.cov((verts - centroid).T))
    axis = vecs[:, -1]                                   # largest variance = finger length
    axis = axis - (axis @ n) * n                         # keep it perpendicular to the pad normal
    axis = _unit(axis)
    if axis @ centroid < 0.0:                            # the link origin is the joint; the mesh extends toward the tip
        axis = -axis
    return axis


def crop_pad(mesh: trimesh.Trimesh, pad_normal, keep_ratio: float = 0.6, normal_dot_min: float = 0.2,
             min_faces: int = 20) -> trimesh.Trimesh:
    """Keep the pad-side faces in the distal `keep_ratio` of the finger length."""
    n = _unit(pad_normal)
    axis = finger_axis(mesh, n)
    along = np.asarray(mesh.vertices) @ axis
    lo, hi = float(along.min()), float(along.max())
    threshold = hi - keep_ratio * (hi - lo)
    keep = (np.asarray(mesh.face_normals) @ n >= normal_dot_min) & (np.asarray(mesh.triangles_center) @ axis >= threshold)
    if int(keep.sum()) < min_faces:
        raise ValueError(f"pad crop kept only {int(keep.sum())} faces (< {min_faces}); check the pad normal / keep_ratio")
    return mesh.submesh([np.flatnonzero(keep)], append=True)
```

- [ ] **Step 4: 執行確認通過**

Run: `/home/asus/miniforge3/envs/env_b2d/bin/python -m pytest agents/tactilebot/o6_tacmap/tests/test_fingertip_approx.py -q -p no:cacheprovider`
Expected: `6 passed`。（若 `test_crop_pad_rejects_degenerate_selection` 沒有丟錯，確認 `keep_ratio=1e-6` 時 `threshold ≈ hi` 只剩極少面。）

- [ ] **Step 5: ledger 記錄**（Task 2 完成與測試結果。）

---

### Task 3: 產生 TacMap 資產（OBJ、npy、manifest）

**Files:**
- Create: `agents/tactilebot/o6_tacmap/gen_assets.py`、`tests/test_gen_assets.py`
- Produces（執行後）：`assets/cropped/*.obj`、`assets/tactileSensor_map_{R,L}{TH,4F}_{point,normal}.npy`、`assets/manifest.json`

**Interfaces:**
- Consumes: `fingertip_approx.*`、`naming.*`、`official.load_gen_tacmap`
- Produces: `sample_maps(mesh, pad_normal, native_resolution=240, min_hit_rate=0.60) -> (points_mm[240,240,3] float32, normals[240,240,3] float32, hit_rate)`；`build_group(side, group, cfg, out_dir) -> dict`；`main() -> int`；`assets/manifest.json` 的每筆含 `{stem, side, group, link, pad_normal, hit_rate, faces_kept, files}`

- [ ] **Step 1: 寫會失敗的測試**

`agents/tactilebot/o6_tacmap/tests/test_gen_assets.py`：

```python
import json

import numpy as np
import pytest
import trimesh

from o6_tacmap import gen_assets, naming, paths


def _pad_mesh():
    box = trimesh.creation.box(extents=(0.02, 0.012, 0.04))
    box.apply_translation((0.0, 0.0, 0.02))
    return box


def test_sample_maps_on_a_flat_pad_has_exact_geometry():
    points_mm, normals, hit_rate = gen_assets.sample_maps(_pad_mesh(), np.array([1.0, 0.0, 0.0]),
                                                          native_resolution=240, min_hit_rate=0.9)
    assert points_mm.shape == (240, 240, 3) and points_mm.dtype == np.float32
    assert normals.shape == (240, 240, 3) and normals.dtype == np.float32
    assert hit_rate > 0.99
    assert np.allclose(points_mm[..., 0], 10.0, atol=1e-3)               # +x face of the 20 mm box is at x = 10 mm
    assert np.allclose(normals.reshape(-1, 3).mean(axis=0), [-1.0, 0.0, 0.0], atol=1e-3)   # official normals face inward


def test_sample_maps_refuses_a_low_hit_rate():
    # looking at the box from +x but asking for the opposite side of a single-sided sheet -> misses
    sheet = trimesh.Trimesh(vertices=[[0, -0.01, 0], [0, 0.01, 0], [0, 0, 0.02]], faces=[[0, 1, 2]])
    with pytest.raises(RuntimeError):
        gen_assets.sample_maps(sheet, np.array([1.0, 0.0, 0.0]), native_resolution=240, min_hit_rate=0.99)


O6_RIGHT = paths.O6_URDF_DIR / "right/linkerhand_o6_right.urdf"


@pytest.mark.skipif(not O6_RIGHT.exists(), reason="O6 URDF not available")
def test_build_group_on_the_real_o6_index_and_thumb(tmp_path):
    cfg = naming.load_config()
    for side in ("right", "left"):
        for group in ("four", "thumb"):
            entry = gen_assets.build_group(side, group, cfg, tmp_path)
            stem = naming.group_stem(side, group)
            assert entry["stem"] == stem and entry["hit_rate"] >= cfg["min_hit_rate"]
            pts = np.load(tmp_path / f"{stem}_point.npy")
            nrm = np.load(tmp_path / f"{stem}_normal.npy")
            assert pts.shape == (240, 240, 3) and nrm.shape == (240, 240, 3)
            pad_n = np.asarray(entry["pad_normal"])
            # the sampled surface lies on the pad side of the link mesh, and the official normals face inward
            assert (pts.reshape(-1, 3) / 1000.0 @ pad_n).mean() > 0.0
            assert (nrm.reshape(-1, 3) @ pad_n).mean() < 0.0
            assert (tmp_path / "cropped" / f"{stem}.obj").is_file()
```

- [ ] **Step 2: 執行確認失敗**

Run: `/home/asus/miniforge3/envs/env_b2d/bin/python -m pytest agents/tactilebot/o6_tacmap/tests/test_gen_assets.py -q -p no:cacheprovider`
Expected: FAIL，`ImportError: cannot import name 'gen_assets'`。

- [ ] **Step 3: 實作**

`agents/tactilebot/o6_tacmap/gen_assets.py`：

```python
"""Generate TacMap surface maps for the O6 approximate curved fingertips.

Uses the official generate_maps() (same code as `gen_tacmap_npy.py --mesh ...`) with an explicit, URDF-derived pad normal.
"""
import json
import sys
from pathlib import Path

import numpy as np
import trimesh

if __package__ in (None, ""):                              # allow `python agents/tactilebot/o6_tacmap/gen_assets.py`
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    __package__ = "o6_tacmap"

from . import fingertip_approx as fa
from . import naming
from .official import load_gen_tacmap
from .paths import ASSETS_DIR, O6_URDF_DIR


def sample_maps(mesh: trimesh.Trimesh, pad_normal, native_resolution: int = 240, min_hit_rate: float = 0.60):
    """Official surface sampling. `pad_normal` must point out of the pad (the side the rays come from)."""
    gen = load_gen_tacmap()
    vec = ",".join(f"{float(v):.6f}" for v in pad_normal)
    return gen.generate_maps(mesh=mesh, native_resolution=int(native_resolution), sensor_normal=vec,
                             padding_ratio=0.0, min_hit_rate=float(min_hit_rate))


def build_group(side: str, group: str, cfg: dict, out_dir) -> dict:
    out_dir = Path(out_dir)
    (out_dir / "cropped").mkdir(parents=True, exist_ok=True)
    finger = cfg["representative"][group]
    link = naming.link_name(side, finger, cfg)
    urdf = O6_URDF_DIR / side / f"linkerhand_o6_{side}.urdf"
    mesh = trimesh.load(O6_URDF_DIR / side / "meshes" / cfg["mesh_for"][finger])
    normal = fa.pad_normal_from_urdf(urdf, link)
    cropped = fa.crop_pad(mesh, normal, **cfg["crop"])
    stem = naming.group_stem(side, group)
    obj_path = out_dir / "cropped" / f"{stem}.obj"
    cropped.export(str(obj_path))
    points_mm, normals, hit_rate = sample_maps(cropped, normal, cfg["native_resolution"], cfg["min_hit_rate"])
    np.save(out_dir / f"{stem}_point.npy", points_mm)
    np.save(out_dir / f"{stem}_normal.npy", normals)
    return {"stem": stem, "side": side, "group": group, "link": link, "pad_normal": [float(v) for v in normal],
            "hit_rate": float(hit_rate), "faces_kept": int(len(cropped.faces)),
            "files": [f"{stem}_point.npy", f"{stem}_normal.npy", f"cropped/{stem}.obj"]}


def main(out_dir=ASSETS_DIR) -> int:
    cfg = naming.load_config()
    entries = []
    for side in cfg["sides"]:
        for group in cfg["groups"]:
            entry = build_group(side, group, cfg, out_dir)
            entries.append(entry)
            print(f"{entry['stem']:28s} link={entry['link']:16s} hit_rate={entry['hit_rate']:.3f} "
                  f"faces={entry['faces_kept']} pad_normal={np.round(entry['pad_normal'], 3).tolist()}")
    Path(out_dir, "manifest.json").write_text(json.dumps({"config": cfg, "groups": entries}, indent=2) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
```

- [ ] **Step 4: 執行單元測試確認通過**

Run: `/home/asus/miniforge3/envs/env_b2d/bin/python -m pytest agents/tactilebot/o6_tacmap/tests/test_gen_assets.py -q -p no:cacheprovider`
Expected: `3 passed`。（若 `test_sample_maps_on_a_flat_pad_has_exact_geometry` 的法線符號相反，代表官方輸出的「朝內」與假設不同，照實把測試的期望符號與下方 `build_group` 測試的 `< 0` 一併更正，並在 ledger 記一筆裁決，再回頭看 Task 5 的 `flip_normals`。）

- [ ] **Step 5: 產生真實資產並記錄命中率**

Run: `/home/asus/miniforge3/envs/env_b2d/bin/python agents/tactilebot/o6_tacmap/gen_assets.py | tee agents/tactilebot/o6_tacmap/var/gen_assets.log`
Expected: 四行輸出（`tactileSensor_map_RTH`、`R4F`、`LTH`、`L4F`），每行 `hit_rate` ≥ 0.900；`assets/` 內有 8 個 npy、4 個 OBJ 與 `manifest.json`。若有任何一組低於 0.90，程式會丟 `RuntimeError`：**不要放寬門檻**，改為診斷（印出 `faces_kept`、檢查 `pad_normal`、目視 OBJ），並在 ledger 記一筆裁決。

- [ ] **Step 6: 目視檢查（OBJ 與取樣點）**

Run:
```bash
/home/asus/miniforge3/envs/env_b2d/bin/python - <<'EOF'
import numpy as np, matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
A = "agents/tactilebot/o6_tacmap/assets"
fig, ax = plt.subplots(1, 4, figsize=(16, 4))
for a, stem in zip(ax, ("RTH", "R4F", "LTH", "L4F")):
    p = np.load(f"{A}/tactileSensor_map_{stem}_point.npy").reshape(-1, 3)
    a.scatter(p[::20, 1], p[::20, 2], s=1); a.set_title(stem); a.set_xlabel("y (mm)"); a.set_ylabel("z (mm)"); a.axis("equal")
fig.savefig("agents/tactilebot/o6_tacmap/var/pad_points.png", dpi=110)
print("saved")
EOF
```
Expected: `saved`；圖中四個取樣區域都是一塊連續的指腹形狀，沒有大面積空洞。

- [ ] **Step 7: ledger 記錄**（Task 3 完成、四組命中率與 `pad_normal`。）

---

### Task 4: 執行時轉接器（註冊表注入）

**Files:**
- Create: `agents/tactilebot/o6_tacmap/o6_tacmap_adapter.py`、`tests/test_adapter.py`

**Interfaces:**
- Consumes: `naming.*`、`official.ensure_b2d_on_path`、官方 `collector.tacmap_configs.{ROBOT_KEY_TO_TACMAP_CFG,TacMapHandCfg,TacMapNpyGroup,resolve_tacmap_site_body_name}`、`collector.tactile.{ROBOT_KEY_TO_SITE_NAMES,SUPPORTED_TACTILE_ROBOT_KEYS}`
- Produces: `register_o6(cfg=None, sides=None) -> str`（回傳 `robot_key`；重複呼叫為冪等）、`unregister_o6(robot_key=None) -> None`、`o6_site_names(cfg, sides) -> tuple[str, ...]`

- [ ] **Step 1: 寫會失敗的測試**

`agents/tactilebot/o6_tacmap/tests/test_adapter.py`：

```python
import copy
import dataclasses

import numpy as np
import pytest

from o6_tacmap import naming, official
from o6_tacmap import o6_tacmap_adapter as ad

official.ensure_b2d_on_path()
from collector import tacmap_configs as tc            # noqa: E402
from collector import tactile as tt                   # noqa: E402
from collector import tacmap_rig as rig               # noqa: E402


@pytest.fixture(autouse=True)
def _clean():
    snap = (dict(tc.ROBOT_KEY_TO_TACMAP_CFG), dict(tt.ROBOT_KEY_TO_SITE_NAMES), list(tt.SUPPORTED_TACTILE_ROBOT_KEYS))
    yield
    tc.ROBOT_KEY_TO_TACMAP_CFG.clear(); tc.ROBOT_KEY_TO_TACMAP_CFG.update(snap[0])
    tt.ROBOT_KEY_TO_SITE_NAMES.clear(); tt.ROBOT_KEY_TO_SITE_NAMES.update(snap[1])
    tt.SUPPORTED_TACTILE_ROBOT_KEYS[:] = snap[2]


def test_register_injects_all_three_registries_and_is_idempotent():
    cfg = naming.load_config()
    key = ad.register_o6(cfg)
    assert key == cfg["robot_key"]
    hand = tc.ROBOT_KEY_TO_TACMAP_CFG[key]
    assert hand.native_resolution == 240 and hand.correction_scale == 0.001 and hand.flip_normals is False
    assert len(hand.site_names) == 10                                  # 5 fingers x 2 sides
    assert tt.ROBOT_KEY_TO_SITE_NAMES[key] == hand.site_names
    assert tt.SUPPORTED_TACTILE_ROBOT_KEYS.count(key) == 1
    n_before = len(tc.ROBOT_KEY_TO_TACMAP_CFG)
    ad.register_o6(cfg)
    assert len(tc.ROBOT_KEY_TO_TACMAP_CFG) == n_before and tt.SUPPORTED_TACTILE_ROBOT_KEYS.count(key) == 1


def test_groups_cover_every_site_exactly_once_and_files_match_gen_assets_naming():
    cfg = naming.load_config()
    key = ad.register_o6(cfg)
    hand = tc.ROBOT_KEY_TO_TACMAP_CFG[key]
    seen = [s for g in hand.npy_groups for s in g.site_names]
    assert sorted(seen) == sorted(hand.site_names) and len(seen) == len(set(seen))
    names = {g.name: (g.points_npy, g.normals_npy) for g in hand.npy_groups}
    assert names["R4F"] == ("tactileSensor_map_R4F_point.npy", "tactileSensor_map_R4F_normal.npy")
    assert names["LTH"] == ("tactileSensor_map_LTH_point.npy", "tactileSensor_map_LTH_normal.npy")


def test_sites_resolve_to_o6_distal_links_for_both_sides():
    key = ad.register_o6()
    base = "/World/Objects/GlobalRobot"
    assert tc.resolve_tacmap_site_body_name(key, "right_index_pad", base) == "R_index_distal"
    assert tc.resolve_tacmap_site_body_name(key, "left_little_pad", base) == "L_pinky_distal"
    assert tc.resolve_tacmap_site_body_name(key, "right_thumb_pad", base) == "R_thumb_distal"


def test_right_only_registration():
    key = ad.register_o6(sides=["right"])
    hand = tc.ROBOT_KEY_TO_TACMAP_CFG[key]
    assert all(s.startswith("right_") for s in hand.site_names) and len(hand.site_names) == 5


def test_assets_check_uses_the_official_missing_file_logic(tmp_path):
    key = ad.register_o6()
    hand = tc.ROBOT_KEY_TO_TACMAP_CFG[key]
    assert len(rig._missing_asset_paths(hand, tmp_path)) == 8          # nothing generated there
    for g in hand.npy_groups:
        np.save(tmp_path / g.points_npy, np.zeros((2, 2, 3), np.float32))
        np.save(tmp_path / g.normals_npy, np.zeros((2, 2, 3), np.float32))
    assert rig._missing_asset_paths(hand, tmp_path) == []


def test_unregister_restores_the_registries():
    before = (dict(tc.ROBOT_KEY_TO_TACMAP_CFG), dict(tt.ROBOT_KEY_TO_SITE_NAMES), list(tt.SUPPORTED_TACTILE_ROBOT_KEYS))
    key = ad.register_o6()
    ad.unregister_o6(key)
    after = (dict(tc.ROBOT_KEY_TO_TACMAP_CFG), dict(tt.ROBOT_KEY_TO_SITE_NAMES), list(tt.SUPPORTED_TACTILE_ROBOT_KEYS))
    assert before == after


def test_a_changed_official_dataclass_fails_loudly(monkeypatch):
    @dataclasses.dataclass(frozen=True)
    class Changed:
        dataset_key: str
        something_new: int
    monkeypatch.setattr(tc, "TacMapHandCfg", Changed)
    with pytest.raises(RuntimeError, match="TacMapHandCfg"):
        ad.register_o6()
```

- [ ] **Step 2: 執行確認失敗**

Run: `/home/asus/miniforge3/envs/env_b2d/bin/python -m pytest agents/tactilebot/o6_tacmap/tests/test_adapter.py -q -p no:cacheprovider`
Expected: FAIL，`ModuleNotFoundError: ... o6_tacmap_adapter`。

- [ ] **Step 3: 實作**

`agents/tactilebot/o6_tacmap/o6_tacmap_adapter.py`：

```python
"""Register the O6 hand in the official Bench2Dex TacMap registries at runtime (no official file is modified)."""
import dataclasses

from . import naming
from .official import ensure_b2d_on_path

_EXPECTED_HAND_FIELDS = {"dataset_key", "native_resolution", "correction_scale", "flip_normals", "site_names",
                         "npy_groups", "site_body_overrides"}
_EXPECTED_GROUP_FIELDS = {"name", "points_npy", "normals_npy", "site_names"}


def o6_site_names(cfg: dict, sides=None) -> tuple:
    sides = list(sides or cfg["sides"])
    return tuple(naming.site_name(side, finger) for side in sides for finger in cfg["fingers"])


def register_o6(cfg=None, sides=None) -> str:
    cfg = cfg or naming.load_config()
    sides = list(sides or cfg["sides"])
    ensure_b2d_on_path()
    from collector import tacmap_configs as tc
    from collector import tactile as tt

    hand_fields = {f.name for f in dataclasses.fields(tc.TacMapHandCfg)}
    group_fields = {f.name for f in dataclasses.fields(tc.TacMapNpyGroup)}
    if hand_fields != _EXPECTED_HAND_FIELDS:
        raise RuntimeError(f"official TacMapHandCfg changed: {sorted(hand_fields)} != {sorted(_EXPECTED_HAND_FIELDS)}")
    if group_fields != _EXPECTED_GROUP_FIELDS:
        raise RuntimeError(f"official TacMapNpyGroup changed: {sorted(group_fields)} != {sorted(_EXPECTED_GROUP_FIELDS)}")

    groups, overrides = [], {}
    for side in sides:
        for group in cfg["groups"]:
            stem = naming.group_stem(side, group)
            groups.append(tc.TacMapNpyGroup(
                name=stem.replace("tactileSensor_map_", ""),
                points_npy=f"{stem}_point.npy",
                normals_npy=f"{stem}_normal.npy",
                site_names=tuple(naming.sites_of_group(side, group, cfg))))
        for finger in cfg["fingers"]:
            overrides[naming.site_name(side, finger)] = naming.link_name(side, finger, cfg)

    sites = o6_site_names(cfg, sides)
    key = cfg["robot_key"]
    tc.ROBOT_KEY_TO_TACMAP_CFG[key] = tc.TacMapHandCfg(
        dataset_key="o6",
        native_resolution=int(cfg["native_resolution"]),
        correction_scale=float(cfg["correction_scale"]),
        flip_normals=bool(cfg["flip_normals"]),
        site_names=sites,
        npy_groups=tuple(groups),
        site_body_overrides=overrides)
    tt.ROBOT_KEY_TO_SITE_NAMES[key] = sites
    if key not in tt.SUPPORTED_TACTILE_ROBOT_KEYS:
        tt.SUPPORTED_TACTILE_ROBOT_KEYS.append(key)
    return key


def unregister_o6(robot_key=None) -> None:
    key = robot_key or naming.load_config()["robot_key"]
    ensure_b2d_on_path()
    from collector import tacmap_configs as tc
    from collector import tactile as tt
    tc.ROBOT_KEY_TO_TACMAP_CFG.pop(key, None)
    tt.ROBOT_KEY_TO_SITE_NAMES.pop(key, None)
    while key in tt.SUPPORTED_TACTILE_ROBOT_KEYS:
        tt.SUPPORTED_TACTILE_ROBOT_KEYS.remove(key)
```

- [ ] **Step 4: 執行確認通過**

Run: `/home/asus/miniforge3/envs/env_b2d/bin/python -m pytest agents/tactilebot/o6_tacmap/tests/test_adapter.py -q -p no:cacheprovider`
Expected: `7 passed`。

- [ ] **Step 5: 全套測試**

Run: `/home/asus/miniforge3/envs/env_b2d/bin/python -m pytest agents/tactilebot/o6_tacmap/tests -q -p no:cacheprovider`
Expected: 全部通過（Task 1–4 的測試合計 20 個）。

- [ ] **Step 6: ledger 記錄**

---

### Task 5: 按壓測試（指標、場景、驗收）

**Files:**
- Create: `agents/tactilebot/o6_tacmap/press_metrics.py`、`press_test.py`、`check_press.py`、`tests/test_press_metrics.py`
- Produces（執行後）：`var/press/payloads_{side}_{finger}.npz`、`var/press/results_{side}_{finger}.json`、`var/press/heatmaps_{side}_{finger}.png`、`var/press/PRESS_REPORT.md`

**Interfaces:**
- Consumes: `o6_tacmap_adapter.register_o6`、官方 `TacMapRig`、`assets/`（Task 3）
- Produces: `press_metrics.depth_stats(depth_m, d_max=0.015) -> dict`（鍵：`peak_m`、`nonzero_frac`、`area_px`、`centroid_rc`）；`press_metrics.check_zero(stats) -> bool`；`check_peak(stats, delta_m, d_max=0.015, tol_m=1e-3) -> bool`；`is_non_decreasing(seq) -> bool`；`press_test.py` 的 npz 內含 `deltas_m`、`depth_m[N,240,240]`、`tacmap[N,240,240]`、`contact_mask[N,240,240]`、`site`、`robot_key`

- [ ] **Step 1: 寫會失敗的指標測試**

`agents/tactilebot/o6_tacmap/tests/test_press_metrics.py`：

```python
import numpy as np

from o6_tacmap import press_metrics as pm


def _blob(peak, radius=20, size=240):
    yy, xx = np.mgrid[:size, :size]
    r2 = (yy - 100) ** 2 + (xx - 120) ** 2
    return np.where(r2 <= radius ** 2, peak * (1 - np.sqrt(r2) / radius), 0.0).astype(np.float32)


def test_zero_map():
    stats = pm.depth_stats(np.zeros((240, 240), np.float32))
    assert stats["peak_m"] == 0.0 and stats["nonzero_frac"] == 0.0 and stats["area_px"] == 0
    assert pm.check_zero(stats)


def test_blob_statistics():
    stats = pm.depth_stats(_blob(0.003))
    assert abs(stats["peak_m"] - 0.003) < 1e-4
    assert 900 < stats["area_px"] < 1400                      # ~ pi * 20^2
    assert abs(stats["centroid_rc"][0] - 100) < 1.5 and abs(stats["centroid_rc"][1] - 120) < 1.5
    assert not pm.check_zero(stats)


def test_check_peak_tolerance_and_saturation():
    s3 = pm.depth_stats(_blob(0.0035))
    assert pm.check_peak(s3, 0.003)                           # within 1 mm
    assert pm.check_peak(pm.depth_stats(_blob(0.0035)), 0.0035)       # exact
    assert not pm.check_peak(pm.depth_stats(_blob(0.0035)), 0.0015)   # 2 mm off, tolerance 1 mm
    assert not pm.check_peak(pm.depth_stats(_blob(0.0075)), 0.006)       # 1.5 mm off
    sat = pm.depth_stats(_blob(0.015))
    assert pm.check_peak(sat, 0.020)                          # delta beyond d_max -> expected peak is d_max
    assert not pm.check_peak(pm.depth_stats(_blob(0.010)), 0.020)


def test_monotonic_area():
    assert pm.is_non_decreasing([0, 5, 5, 40, 90])
    assert not pm.is_non_decreasing([0, 50, 40, 90])
```

- [ ] **Step 2: 執行確認失敗**

Run: `/home/asus/miniforge3/envs/env_b2d/bin/python -m pytest agents/tactilebot/o6_tacmap/tests/test_press_metrics.py -q -p no:cacheprovider`
Expected: FAIL，`ModuleNotFoundError: ... press_metrics`。

- [ ] **Step 3: 實作指標**

`agents/tactilebot/o6_tacmap/press_metrics.py`：

```python
"""Depth-map statistics and acceptance checks for the press test (pure numpy)."""
import numpy as np

EPS_M = 1e-6          # depth below this counts as "no contact"
AREA_EPS_M = 1e-4     # a pixel is part of the contact patch above 0.1 mm


def depth_stats(depth_m: np.ndarray, d_max: float = 0.015) -> dict:
    d = np.clip(np.nan_to_num(np.asarray(depth_m, dtype=np.float64)), 0.0, d_max)
    mask = d > AREA_EPS_M
    area = int(mask.sum())
    if area:
        rows, cols = np.nonzero(mask)
        weights = d[mask]
        centroid = (float((rows * weights).sum() / weights.sum()), float((cols * weights).sum() / weights.sum()))
    else:
        centroid = None
    return {"peak_m": float(d.max()), "nonzero_frac": float((d > EPS_M).mean()), "area_px": area, "centroid_rc": centroid}


def check_zero(stats: dict, max_frac: float = 1e-3) -> bool:
    return stats["nonzero_frac"] < max_frac


def check_peak(stats: dict, delta_m: float, d_max: float = 0.015, tol_m: float = 1e-3) -> bool:
    expected = min(float(delta_m), d_max)
    return abs(stats["peak_m"] - expected) <= tol_m


def is_non_decreasing(seq) -> bool:
    values = list(seq)
    return all(b >= a for a, b in zip(values, values[1:]))
```

- [ ] **Step 4: 執行確認通過**

Run: `/home/asus/miniforge3/envs/env_b2d/bin/python -m pytest agents/tactilebot/o6_tacmap/tests/test_press_metrics.py -q -p no:cacheprovider`
Expected: `4 passed`。

- [ ] **Step 5: 寫按壓場景腳本**

`agents/tactilebot/o6_tacmap/press_test.py`：

```python
"""Press test (windowed Isaac Lab): a kinematic plate penetrates an O6 fingertip pad by known depths; record the TacMap.

Run (4090, windowed):  DISPLAY=:0 OMNI_KIT_ACCEPT_EULA=YES /home/asus/miniforge3/envs/env_b2d/bin/python \
    agents/tactilebot/o6_tacmap/press_test.py --side right --finger index
"""
import argparse
import json
import sys
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    __package__ = "o6_tacmap"

from isaaclab.app import AppLauncher

ap = argparse.ArgumentParser()
ap.add_argument("--side", default="right", choices=["right", "left"])
ap.add_argument("--finger", default="index", choices=["thumb", "index", "middle", "ring", "little"])
ap.add_argument("--deltas-mm", type=float, nargs="+", default=[0.0, 1.0, 3.0, 6.0, 10.0, 15.0, 20.0])
ap.add_argument("--out", default=str(Path(__file__).resolve().parent / "var/press"))
AppLauncher.add_app_launcher_args(ap)
args = ap.parse_args()
simulation_app = AppLauncher(args).app                       # windowed unless --headless is passed

import numpy as np                                           # noqa: E402
import torch                                                 # noqa: E402
import isaaclab.sim as sim_utils                             # noqa: E402
from isaaclab.actuators import ImplicitActuatorCfg           # noqa: E402
from isaaclab.assets import Articulation, ArticulationCfg, RigidObject, RigidObjectCfg   # noqa: E402

from o6_tacmap import naming                                 # noqa: E402
from o6_tacmap import o6_tacmap_adapter as adapter           # noqa: E402
from o6_tacmap.paths import ASSETS_DIR, O6_URDF_DIR          # noqa: E402

ROBOT_PATH = "/World/Objects/GlobalRobot"
PLATE_PATH = "/World/Objects/Plate"
PLATE_T = 0.01


def quat_from_z_to(n):
    """Quaternion (w, x, y, z) rotating +z onto unit vector n."""
    z = np.array([0.0, 0.0, 1.0]); n = n / np.linalg.norm(n)
    axis = np.cross(z, n); s = np.linalg.norm(axis); c = float(z @ n)
    if s < 1e-9:
        return np.array([1.0, 0, 0, 0]) if c > 0 else np.array([0.0, 1.0, 0, 0])
    axis /= s; ang = np.arctan2(s, c)
    return np.concatenate([[np.cos(ang / 2)], axis * np.sin(ang / 2)])


def quat_mul(a, b):
    w1, x1, y1, z1 = a; w2, x2, y2, z2 = b
    return np.array([w1*w2 - x1*x2 - y1*y2 - z1*z2, w1*x2 + x1*w2 + y1*z2 - z1*y2,
                     w1*y2 - x1*z2 + y1*w2 + z1*x2, w1*z2 + x1*y2 - y1*x2 + z1*w2])


def rotate(q, v):
    w, x, y, z = q
    R = np.array([[1-2*(y*y+z*z), 2*(x*y-z*w), 2*(x*z+y*w)],
                  [2*(x*y+z*w), 1-2*(x*x+z*z), 2*(y*z-x*w)],
                  [2*(x*z-y*w), 2*(y*z+x*w), 1-2*(x*x+y*y)]])
    return R @ v


def main():
    cfg = naming.load_config()
    group = "thumb" if args.finger == "thumb" else "four"
    stem = naming.group_stem(args.side, group)
    points_link = np.load(ASSETS_DIR / f"{stem}_point.npy").reshape(-1, 3) / 1000.0       # mm -> m, link frame
    normals_in = np.load(ASSETS_DIR / f"{stem}_normal.npy").reshape(-1, 3)
    n_out = -normals_in.mean(axis=0); n_out /= np.linalg.norm(n_out)                       # official normals face inward
    s_all = points_link @ n_out
    ref = float(s_all.max())                                                               # outermost pad point along n_out
    centroid = points_link.mean(axis=0)
    tangential = centroid - (centroid @ n_out) * n_out

    key = adapter.register_o6(cfg, sides=[args.side])
    site = naming.site_name(args.side, args.finger)
    link = naming.link_name(args.side, args.finger, cfg)

    sim = sim_utils.SimulationContext(sim_utils.SimulationCfg(dt=1.0 / 120.0, device="cuda:0"))
    sim_utils.GroundPlaneCfg().func("/World/ground", sim_utils.GroundPlaneCfg())
    sim_utils.DomeLightCfg(intensity=2000.0).func("/World/Light", sim_utils.DomeLightCfg(intensity=2000.0))
    urdf = O6_URDF_DIR / args.side / f"linkerhand_o6_{args.side}.urdf"
    hand = Articulation(ArticulationCfg(
        prim_path=ROBOT_PATH,
        spawn=sim_utils.UrdfFileCfg(
            asset_path=str(urdf), fix_base=True, make_instanceable=False,
            joint_drive=sim_utils.UrdfConverterCfg.JointDriveCfg(
                gains=sim_utils.UrdfConverterCfg.JointDriveCfg.PDGainsCfg(stiffness=50.0, damping=1.0))),
        init_state=ArticulationCfg.InitialStateCfg(pos=(0.0, 0.0, 0.3)),
        actuators={"all": ImplicitActuatorCfg(joint_names_expr=[".*"], stiffness=50.0, damping=1.0)}))
    plate = RigidObject(RigidObjectCfg(
        prim_path=PLATE_PATH,
        spawn=sim_utils.CuboidCfg(size=(0.2, 0.2, PLATE_T),
                                  rigid_props=sim_utils.RigidBodyPropertiesCfg(kinematic_enabled=True),
                                  collision_props=sim_utils.CollisionPropertiesCfg(collision_enabled=False),
                                  visual_material=sim_utils.PreviewSurfaceCfg(diffuse_color=(0.2, 0.5, 0.9))),
        init_state=RigidObjectCfg.InitialStateCfg(pos=(0.0, 0.0, 1.0))))
    sim.reset()

    from collector.tacmap_rig import TacMapRig                    # official, after the registry injection
    rig = TacMapRig(robot_key=key, object_prim_paths={"plate": PLATE_PATH}, robot_prim_path=ROBOT_PATH,
                    resolution_step=1, max_distance=cfg["max_distance_m"], sensor_map_dir=str(ASSETS_DIR))
    rig.initialize_after_reset(hand)

    body_idx = hand.body_names.index(link)
    dt = sim.get_physics_dt()
    q_align = quat_from_z_to(n_out)
    out = Path(args.out); out.mkdir(parents=True, exist_ok=True)
    depth, tacmap, mask, results = [], [], [], []
    for delta_mm in args.deltas_mm:
        delta = delta_mm / 1000.0
        hand.write_data_to_sim(); sim.step(); hand.update(dt)
        pos = hand.data.body_pos_w[0, body_idx].cpu().numpy().astype(np.float64)
        quat = hand.data.body_quat_w[0, body_idx].cpu().numpy().astype(np.float64)       # (w, x, y, z)
        # plate inner face is `delta` inside the outermost pad point; the plate body extends outward
        center_link = tangential + n_out * (ref - delta + PLATE_T / 2.0)
        center_w = pos + rotate(quat, center_link)
        quat_w = quat_mul(quat, q_align)
        pose = torch.tensor([[*center_w, *quat_w]], dtype=torch.float32, device=sim.device)
        plate.write_root_pose_to_sim(pose); plate.update(dt)
        for _ in range(3):
            sim.step(); hand.update(dt); plate.update(dt)
        payload = rig.capture(dt)
        depth.append(payload["distance_along_normal_m"][site]); tacmap.append(payload["tacmap"][site])
        mask.append(payload["contact_mask"][site])
        print(f"delta={delta_mm:5.1f} mm  peak={float(depth[-1].max())*1000:7.3f} mm  nonzero={float((depth[-1] > 1e-6).mean()):.4f}", flush=True)
    np.savez_compressed(out / f"payloads_{args.side}_{args.finger}.npz", deltas_m=np.asarray(args.deltas_mm) / 1000.0,
                        depth_m=np.stack(depth), tacmap=np.stack(tacmap), contact_mask=np.stack(mask),
                        site=site, robot_key=key, max_distance_m=cfg["max_distance_m"])
    (out / f"scene_{args.side}_{args.finger}.json").write_text(json.dumps(
        {"site": site, "link": link, "pad_ref_outer_m": ref, "n_out_link": n_out.tolist()}, indent=2))
    rig.close(); adapter.unregister_o6(key)
    simulation_app.close()


if __name__ == "__main__":
    main()
```

- [ ] **Step 6: 第一次實跑（食指，視窗模式）並處理已知的未知數**

Run:
```bash
cd /home/asus/Gits/IsaacLab-GR00T && DISPLAY=:0 OMNI_KIT_ACCEPT_EULA=YES ACCEPT_EULA=Y /home/asus/miniforge3/envs/env_b2d/bin/python agents/tactilebot/o6_tacmap/press_test.py --side right --finger index 2>&1 | grep -v "Warning\|warn" | tail -20 | tee agents/tactilebot/o6_tacmap/var/press_index_run1.log
```
Expected: 每個 δ 一行 `delta=… mm  peak=… mm  nonzero=…`，最後產生 `var/press/payloads_right_index.npz`。**預期可能出現的狀況與處理：**
- `TacMap site prims not found: …`：URDF 匯入的 USD 把連桿放在別的階層。執行 `python - <<'EOF'`（開 `AppLauncher` 後 `from pxr import Usd; import omni.usd; [print(p.GetPath()) for p in omni.usd.get_context().get_stage().Traverse() if 'index_distal' in str(p.GetPath())]`）找出真正的 prim 路徑，把 `ROBOT_PATH` 或感測器掛載路徑對應調整，**並把找到的路徑結構寫進 ledger 與 README**。
- 深度全為 0 或符號相反（峰值為負／整張滿）：先檢查 `flip_normals`（`configs/o6_sensors.yaml`），翻轉後重跑；仍不對再檢查 `n_out` 與平板的朝向。每次改動都在 ledger 記一筆裁決。
- 不論哪種，**驗收門檻不放寬**。

- [ ] **Step 7: 驗收腳本**

`agents/tactilebot/o6_tacmap/check_press.py`：

```python
"""Apply the acceptance thresholds to a saved press run and write a report."""
import json
import sys
from pathlib import Path

import numpy as np

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    __package__ = "o6_tacmap"

from . import press_metrics as pm

VAR = Path(__file__).resolve().parent / "var/press"
D_MAX = 0.015


def check(npz_path) -> dict:
    z = np.load(npz_path, allow_pickle=False)
    deltas = z["deltas_m"]; depth = z["depth_m"]
    rows, ok = [], True
    for delta, d in zip(deltas, depth):
        s = pm.depth_stats(d, D_MAX)
        if delta <= 0:
            passed = pm.check_zero(s)
        elif delta <= 0.006 or delta >= D_MAX:
            passed = pm.check_peak(s, float(delta), D_MAX, 1e-3)
        else:
            passed = True                       # 6 mm < delta < 15 mm: reported, not gated by the +-1 mm rule
        ok &= passed
        rows.append({"delta_mm": float(delta) * 1000, "peak_mm": s["peak_m"] * 1000, "nonzero_frac": s["nonzero_frac"],
                     "area_px": s["area_px"], "centroid_rc": s["centroid_rc"], "pass": bool(passed)})
    areas = [r["area_px"] for r in rows]
    mono = pm.is_non_decreasing(areas)
    return {"site": str(z["site"]), "rows": rows, "area_monotonic": bool(mono), "pass": bool(ok and mono)}


def main() -> int:
    results = [check(p) for p in sorted(VAR.glob("payloads_*.npz"))]
    lines = ["# 按壓測試報告", ""]
    for r in results:
        lines += [f"## {r['site']} — {'PASS' if r['pass'] else 'FAIL'}（面積單調：{r['area_monotonic']}）", "",
                  "| δ (mm) | 峰值 (mm) | 非零像素比例 | 面積 (px) | 通過 |", "|---|---|---|---|---|"]
        lines += [f"| {x['delta_mm']:.1f} | {x['peak_mm']:.3f} | {x['nonzero_frac']:.4f} | {x['area_px']} | {x['pass']} |" for x in r["rows"]]
        lines.append("")
    (VAR / "PRESS_REPORT.md").write_text("\n".join(lines) + "\n")
    (VAR / "press_results.json").write_text(json.dumps(results, indent=2) + "\n")
    print("\n".join(lines))
    return 0 if results and all(r["pass"] for r in results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
```

- [ ] **Step 8: 對所有手指與兩側跑按壓測試並驗收**

Run（拇指與食指必測，其餘三指與左手各至少一根做 smoke；每次 `press_test.py` 啟動一個 Isaac 視窗，依序執行，不並行）：
```bash
cd /home/asus/Gits/IsaacLab-GR00T
for sf in "right thumb" "right index" "right middle" "right ring" "right little" "left thumb" "left index"; do
  set -- $sf
  DISPLAY=:0 OMNI_KIT_ACCEPT_EULA=YES ACCEPT_EULA=Y /home/asus/miniforge3/envs/env_b2d/bin/python agents/tactilebot/o6_tacmap/press_test.py --side $1 --finger $2 2>&1 | grep "delta=" | tee -a agents/tactilebot/o6_tacmap/var/press_runs.log || { echo "FAILED $sf"; break; }
done
/home/asus/miniforge3/envs/env_b2d/bin/python agents/tactilebot/o6_tacmap/check_press.py
```
Expected: `check_press.py` 結束碼 0、`PRESS_REPORT.md` 每一節都是 `PASS`。任何一節 FAIL：先診斷（網格過濾、法線方向、座標系、單位），在 ledger 記裁決，**不放寬門檻**；全部通過才進下一個 Task。

- [ ] **Step 9: 熱圖條帶（目視檢查）**

Run:
```bash
/home/asus/miniforge3/envs/env_b2d/bin/python - <<'EOF'
import numpy as np, matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
for name in ("right_index", "right_thumb"):
    z = np.load(f"agents/tactilebot/o6_tacmap/var/press/payloads_{name}.npz")
    d = z["depth_m"]; n = len(d)
    fig, ax = plt.subplots(1, n, figsize=(2.4 * n, 2.6))
    for i, a in enumerate(ax):
        a.imshow(d[i], vmin=0, vmax=0.015, cmap="viridis"); a.set_title(f"{z['deltas_m'][i]*1000:.0f} mm"); a.axis("off")
    fig.savefig(f"agents/tactilebot/o6_tacmap/var/press/heatmaps_{name}.png", dpi=110)
print("saved")
EOF
```
Expected: `saved`；圖中沒接觸為全暗，隨 δ 增加接觸斑塊由小變大且位於指腹區域；δ ≥ 15 mm 的峰值顏色飽和。

- [ ] **Step 10: ledger 記錄**（每個 δ 的峰值表、驗收結果、遇到的未知數與處理。）

---

### Task 6: HDF5 格式相容、README、收尾

**Files:**
- Create: `agents/tactilebot/o6_tacmap/write_press_h5.py`、`tests/test_write_press_h5.py`、`README.md`
- Modify: `workspace.yaml`（新增一行路徑條目）

**Interfaces:**
- Consumes: `var/press/payloads_*.npz`（Task 5）、官方 `collector.hdf5_writer.HDF5EpisodeWriter`、`collector.episode_buffer.{EpisodeBuffer,FrameRecord}`、官方 `policy/GR00T_n15_Tactile_Cross/tactile_io.py`（`read_tactile_schema`）、我們的 `agents/tactilebot/b2d/harness/b2d_audit.py`
- Produces: `write_press_h5.build_buffer(npz_path, robot_key) -> EpisodeBuffer`；`write_press_h5.write(npz_path, out_root) -> Path`；`write_press_h5.check_h5(path) -> dict`

- [ ] **Step 1: 先讀官方 `read_tactile_schema` 的簽名**

Run: `grep -n "def read_tactile_schema" -A12 engines/sim/b2d/Bench2Dex/policy/GR00T_n15_Tactile_Cross/tactile_io.py | head -30`
Expected: 看到函式簽名與它讀取的鍵（`robot/tactile/meta/...`）。把簽名（參數與回傳）記在 ledger，下面的 `check_h5` 照實呼叫；若簽名與下面程式碼不同，以官方為準調整該呼叫。

- [ ] **Step 2: 寫會失敗的測試**

`agents/tactilebot/o6_tacmap/tests/test_write_press_h5.py`：

```python
import h5py
import numpy as np

from o6_tacmap import write_press_h5 as w


def _synthetic_npz(path, n=4, site="right_index_pad"):
    deltas = np.array([0.0, 0.001, 0.003, 0.006][:n])
    depth = np.zeros((n, 240, 240), np.float32)
    for i, d in enumerate(deltas):
        depth[i, 100:100 + 10 * (i + 1), 120:120 + 10 * (i + 1)] = d
    tacmap = np.clip(depth / 0.015 * 255, 0, 255).astype(np.uint8)
    mask = depth > 1e-4
    np.savez_compressed(path, deltas_m=deltas, depth_m=depth, tacmap=tacmap, contact_mask=mask,
                        site=site, robot_key="openarm_o6_tacmap", max_distance_m=0.015)


def test_written_file_has_the_official_tactile_layout(tmp_path):
    npz = tmp_path / "payloads_right_index.npz"
    _synthetic_npz(npz)
    out = w.write(npz, tmp_path / "out")
    with h5py.File(out, "r") as h:
        names = [n.decode() if isinstance(n, bytes) else str(n) for n in h["robot/tactile/meta/site_names"][:]]
        assert names == ["right_index_pad"]
        assert float(h["robot/tactile/meta/max_distance_m"][()]) == 0.015
        assert h["robot/tactile/tacmap/right_index_pad"].shape == (4, 240, 240)
        assert h["robot/tactile/tacmap/right_index_pad"].dtype == np.uint8          # the key path ACT-Tactile reads
        assert h["robot/tactile/distance_along_normal_m/right_index_pad"].shape == (4, 240, 240)
        assert h["robot/tactile/contact_mask/right_index_pad"].dtype == np.bool_
        assert h["time/sim_step"].shape == (4,)


def test_check_h5_reports_schema_and_values(tmp_path):
    npz = tmp_path / "payloads_right_index.npz"
    _synthetic_npz(npz)
    out = w.write(npz, tmp_path / "out")
    report = w.check_h5(out)
    assert report["sites"] == ["right_index_pad"] and report["frames"] == 4
    assert report["tacmap_dtype"] == "uint8" and report["tacmap_shape"] == [4, 240, 240]
    assert report["official_schema_ok"] is True
    assert report["peak_depth_m"] > 0.0059
```

- [ ] **Step 3: 執行確認失敗**

Run: `/home/asus/miniforge3/envs/env_b2d/bin/python -m pytest agents/tactilebot/o6_tacmap/tests/test_write_press_h5.py -q -p no:cacheprovider`
Expected: FAIL，`ModuleNotFoundError: ... write_press_h5`。

- [ ] **Step 4: 實作**

`agents/tactilebot/o6_tacmap/write_press_h5.py`：

```python
"""Write a press-test run as a Bench2Dex-style HDF5 episode with the OFFICIAL writer and check the schema."""
import sys
from pathlib import Path

import h5py
import numpy as np

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    __package__ = "o6_tacmap"

from .official import ensure_b2d_on_path


def build_buffer(npz_path, robot_key: str):
    ensure_b2d_on_path()
    from collector.episode_buffer import EpisodeBuffer, FrameRecord

    z = np.load(npz_path, allow_pickle=False)
    site = str(z["site"]); max_d = float(z["max_distance_m"])
    buffer = EpisodeBuffer(camera_ids=[], object_ids=[])
    for i in range(len(z["deltas_m"])):
        tactile = {
            "meta": {"sensor_type": "tacmap", "robot_key": robot_key, "site_names": [site], "resolution_step": 1,
                     "native_resolution": 240, "image_size": 240, "max_distance_m": max_d},
            "tacmap": {site: z["tacmap"][i]},
            "distance_along_normal_m": {site: z["depth_m"][i]},
            "contact_mask": {site: z["contact_mask"][i]},
        }
        buffer.add_frame(FrameRecord(
            frame_index=i, timestamp_ns=i * 8_333_333, sim_step=i, valid=True, errors=[], camera={},
            robot={"joint_names": ["press_dummy_joint"], "qpos": np.zeros(1, np.float32),
                   "qvel": np.zeros(1, np.float32), "tactile": tactile},
            objects={}, labels={}))
    return buffer


def write(npz_path, out_root) -> Path:
    ensure_b2d_on_path()
    from collector.hdf5_writer import HDF5EpisodeWriter

    robot_key = str(np.load(npz_path, allow_pickle=False)["robot_key"])
    buffer = build_buffer(npz_path, robot_key)
    writer = HDF5EpisodeWriter(str(out_root), "o6_press", "press_test", "replay")
    meta = {"robot_key": robot_key, "task_name": "press_test", "success": True, "action_dim": 0}
    return Path(writer.write_episode(buffer, writer.next_episode_id(), meta))


def check_h5(path) -> dict:
    ensure_b2d_on_path()
    official_ok = False
    try:                                                # the official GR00T tactile reader (Bench2Dex policy code)
        from policy.GR00T_n15_Tactile_Cross.tactile_io import read_tactile_schema
        read_tactile_schema(str(path))
        official_ok = True
    except Exception as exc:                            # recorded, not swallowed: shown in the report
        official_ok = f"{type(exc).__name__}: {exc}"
    with h5py.File(path, "r") as h:
        names = [n.decode() if isinstance(n, bytes) else str(n) for n in h["robot/tactile/meta/site_names"][:]]
        tac = h[f"robot/tactile/tacmap/{names[0]}"]
        depth = h[f"robot/tactile/distance_along_normal_m/{names[0]}"][:]
        return {"sites": names, "frames": int(tac.shape[0]), "tacmap_dtype": str(tac.dtype), "tacmap_shape": list(tac.shape),
                "peak_depth_m": float(depth.max()), "official_schema_ok": official_ok}


def main() -> int:
    var = Path(__file__).resolve().parent / "var"
    reports = []
    for npz in sorted((var / "press").glob("payloads_*.npz")):
        out = write(npz, var / "h5")
        reports.append({"file": str(out), **check_h5(out)})
        print(reports[-1])
    return 0 if reports and all(r["official_schema_ok"] is True for r in reports) else 1


if __name__ == "__main__":
    raise SystemExit(main())
```

注意：`read_tactile_schema` 的呼叫方式以 Step 1 讀到的官方簽名為準；若它需要的是目錄、list 或 `h5py.File` 物件，照實調整 `check_h5` 內該呼叫並更新本計畫的 ledger。

- [ ] **Step 5: 執行確認通過**

Run: `/home/asus/miniforge3/envs/env_b2d/bin/python -m pytest agents/tactilebot/o6_tacmap/tests/test_write_press_h5.py -q -p no:cacheprovider`
Expected: `2 passed`。若 `official_schema_ok` 不是 `True`，把官方回報的字串貼進 ledger 並照官方要求補齊 meta 欄位（只增加我們輸出的欄位，不改官方）。

- [ ] **Step 6: 對真實按壓結果產生 HDF5 並稽核**

Run:
```bash
/home/asus/miniforge3/envs/env_b2d/bin/python agents/tactilebot/o6_tacmap/write_press_h5.py | tee agents/tactilebot/o6_tacmap/var/h5_check.log
/home/asus/miniforge3/envs/env_b2d/bin/python agents/tactilebot/b2d/harness/b2d_audit.py agents/tactilebot/o6_tacmap/var/h5/o6_press/press_test/replay 2>&1 | tail -12 | tee agents/tactilebot/o6_tacmap/var/h5_audit.log
```
Expected: 每個 npz 一行報告，`official_schema_ok` 為 `True`；`b2d_audit` 的結尾行顯示 `0 with errors`。`b2d_audit` 是為含相機與 homing 標記的蒐集資料設計的：若它對「沒有相機」報 **error**（而不只是 warning），逐項確認錯誤只和相機／homing 有關，在 README 的「已知限制」記錄，並在 ledger 記一筆裁決；與 tactile 欄位有關的 error 一律不接受。

- [ ] **Step 7: README 與 workspace.yaml**

`agents/tactilebot/o6_tacmap/README.md`（繁體中文）需包含：目的與範圍；目錄說明；依賴的官方介面清單（`gen_tacmap_npy.generate_maps` 與 `_urdf_pad_normal`、`collector.tacmap_configs.{ROBOT_KEY_TO_TACMAP_CFG,TacMapHandCfg,TacMapNpyGroup,resolve_tacmap_site_body_name}`、`collector.tactile.{ROBOT_KEY_TO_SITE_NAMES,SUPPORTED_TACTILE_ROBOT_KEYS}`、`collector.tacmap_rig.TacMapRig`、`collector.hdf5_writer.HDF5EpisodeWriter`、官方 commit `fd90dcc`）；每一步的可複製指令（單元測試、`gen_assets.py`、`press_test.py`、`check_press.py`、`write_press_h5.py`）；按壓測試的實測結果摘要（從 `var/press/PRESS_REPORT.md` 複製，含每個 δ 的峰值與命中率）；已知限制（近似指尖、只驗證幾何不含真實感測器校準、`b2d_audit` 對無相機檔案的處理、O6 USD 連桿 prim 結構）；日後替換真實 STEP 的步驟（改 `configs/o6_sensors.yaml` 的 `mesh_for` 與座標系／單位，重跑 `gen_assets.py` 與按壓測試）。

`workspace.yaml`：在 `b2dbot: agents/tactilebot/b2d` 同一區塊旁新增一行 `o6tac: agents/tactilebot/o6_tacmap`（先 `grep -n "b2dbot" workspace.yaml` 確認該區塊的縮排與格式再加）。

- [ ] **Step 8: 最終全套驗證**

Run:
```bash
/home/asus/miniforge3/envs/env_b2d/bin/python -m pytest agents/tactilebot/o6_tacmap/tests -q -p no:cacheprovider
/home/asus/miniforge3/envs/env_b2d/bin/python agents/tactilebot/o6_tacmap/check_press.py | tail -3
git -C engines/sim/b2d/Bench2Dex status --short | grep -v "policy/GR00T_n15\|policy/ACT-Tactile" || echo "official tree: only the documented patches (0001–0004)"
```
Expected: 全部單元測試通過；`check_press.py` 結束碼 0；官方 clone 沒有新的修改（只剩已記錄的 patch 0001–0004）。

- [ ] **Step 9: ledger 記錄並回報**（完成清單、驗收數字、裁決與已知限制；不 commit。）
