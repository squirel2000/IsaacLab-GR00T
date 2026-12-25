# hdmi_env：Marvin HDMI 插拔環境（Isaac Lab 3.1）

> **實機測試前必做：** [Real-to-Sim 校正](../README.md#實機測試前必做real-to-sim-校正)。目前的力曲線形狀、凝膠摩擦和標記點位移都還沒有用實機確認。

設計見 `docs/superpowers/specs/2026-12-24-marvin-hdmi-lab31-design.md`。已完成：

- G0：插頭、插座、插拔力與夾持。
- G1：雙臂、夾爪、辦公桌場景、頭部與手腕相機、末端六維力。
- G2：兩指 GF220 的觸覺影像。
- G3：手臂夾著插頭真的插進插座再拔出；三種控制模式、力曲線匯入、六種失敗起點、給技能用的介面。

## 看畫面

在主機的桌面上開一個即時視窗，重複插拔，關掉視窗就結束。物理在 CPU 上算，不搶 GPU：

```bash
bash agents/marvin-agentbot/hdmi_env/view.sh
bash agents/marvin-agentbot/hdmi_env/view.sh --start on_face --mode impedance --socket_error 1
```

左鍵轉視角、滾輪縮放、左側面板可以顯示接觸點與碰撞形狀。視窗用 OpenGL，畫面比相機影像簡單；相機與 GF220 的影像看 `report_g3 --film` 產生的影片。

## 安裝與檢查

```bash
agents/marvin-agentbot/hdmi_env/setup_env.sh
export NVIDIA_OMNIVERSE_PRODUCT_TELEMETRY_DISABLED=1
cd agents/marvin-agentbot
PY=var/hdmi_env/venv/bin/python
$PY -m hdmi_env.tools.doctor
$PY -m hdmi_env.assets.build   # 第一次會下載素材，約 100 MB
$PY -m unittest discover -s hdmi_env/tests -t .

$PY -m hdmi_env.tools.g0 --out var/hdmi_env/runs/g0
$PY -m hdmi_env.tools.report var/hdmi_env/runs/g0

for p in model cameras wrench; do $PY -m hdmi_env.tools.g1 --part $p --out var/hdmi_env/runs/g1 & done; wait
$PY -m hdmi_env.tools.report_g1 var/hdmi_env/runs/g1

for p in shapes markers still real hold; do $PY -m hdmi_env.tools.g2 --part $p --out var/hdmi_env/runs/g2 & done; wait
$PY -m hdmi_env.tools.g2 --part cell --out var/hdmi_env/runs/g2   # 量時間，GPU 要空閒，所以單獨跑
$PY -m hdmi_env.tools.report_g2 var/hdmi_env/runs/g2

for p in position admittance impedance starts edge retry curve; do $PY -m hdmi_env.tools.g3 --part $p --out var/hdmi_env/runs/g3 --device cpu & done; wait
$PY -m hdmi_env.tools.g3 --part record --out var/hdmi_env/runs/g3   # 全部相機與觸覺，要用 GPU；GPU 忙碌時約 4 分鐘
$PY -m hdmi_env.tools.report_g3 var/hdmi_env/runs/g3 --film
```

| 要改什麼 | 檔案 |
|---|---|
| HDMI 尺寸、插拔力、接頭磨耗 | `config/connector.yaml` |
| 手臂剛性、起始姿勢、桌子與插座位置 | `config/robot.yaml` |
| 相機型號、位置、角度 | `config/cameras.yaml` |
| 力估測的雜訊、增益、遲滯、延遲 | `config/measured.yaml` |
| GF220 的尺寸、軟硬、標記點、左右鏡像 | `config/gf220.yaml` |
| GF220 的光線與顏色（由 `tools/fit_gf220.py` 產生） | `config/gf220_optics.yaml` |
| 桌上物品、光線 | `config/room.yaml` |
| 成功判定門檻 | `config/success.yaml` |
| 三種控制模式的剛性、阻尼、力上限、搜尋方式 | `config/control.yaml` |

- 每個值都要附來源（`src`、`ev`），缺了就拒絕載入。
- 機器人模型是 Proprietary，由 `workspace.yaml` 的 `tianji_gripper` 引用，檔案雜湊不符就停止。不要把它或 `var/` 內的副本提交。
- 截面尺寸依 HDMI Specification 1.3 圖 4-1、4-2，含斜角，插頭上下顛倒時插不進去。
- `connector_state` 縮放插拔力，預設 0.85（插 28.9 N、拔 11.0 N）。1.0 是近全新插頭的量測平均，0.45 是鬆掉的接頭，1.2 是最緊的接頭。
- 夾持的摩擦係數 1.0 是假設值，等 Real-to-Sim 校正 B 段的結果。

## 給技能與策略用的介面

```python
import numpy as np
from hdmi_env.env.api import HdmiEnv
from hdmi_env.env.cell import open_cell

with open_cell(launch_args) as cell:                    # launch_args 來自 isaaclab.app.add_launcher_args
    env = HdmiEnv(cell)                                 # 預設導納；也可給 "position"、"impedance"
    state = env.reset(seed=0, start="normal", socket_error=(1.0, 0.5))   # 看到的插座位置固定錯 1 mm、0.5°
    env.phase("touch"); env.tare()                      # 換到這一階段的剛性與力上限；接觸前歸零
    state = env.step(np.r_[state["tcp_goal"], 0.0], press=5.0)   # TCP 位姿、夾爪開度、沿插座軸的推力（N）
    rgb, gel = env.image("left_wrist"), env.image("gel1")
    print(state["wrench"], env.labels()[-1])            # 含實機誤差的六維力；這一步的狀態標記
    print(env.grade())                                  # 只供評分，讀模擬真值
```

- 起點：`normal`、`finger_on_socket`、`on_face`、`caught_inside`、`tilted_grasp`、`upside_down`、`grip_slip`。`caught_inside` 需要第二道金屬邊：`open_cell(launch_args, second_edge=True)`。
- `state()` 與 `image()` 只給實機也有的訊號；`truth()`、`grade()`、`labels()` 用模擬真值，不可給技能或策略。
- 完整的插拔範例在 `control/check.py`。它只用來檢查環境，不是技能。
- 超過 50 N 會丟出 `ForceStop`。
- 測動作與力時，`open_cell(launch_args, cameras=False)` 加 `--device cpu` 較快，也不佔 GPU。

**匯入實測力曲線：** CSV 兩欄或三欄 `depth_mm,in_n,out_n`，格式見 `config/curves/pipe_hdmi.csv`：

```python
from hdmi_env.physics.curve import load_curve
with open_cell(launch_args, connector=load_curve("my_curve.csv", full_depth=6.8)) as cell: ...
```

匯入後先檢查模擬能重現，誤差要在峰值的 10% 以內：

```bash
$PY -m hdmi_env.tools.g3 --part curve --curve my_curve.csv --out var/hdmi_env/runs/curve --device cpu
```

**重新校正凝膠：** 把影像與 `presses.csv`（`name,shape,radius_mm,force_n,u_mm,v_mm,file,rest`）放在同一個資料夾，再執行下一行。`--demo` 用合成影像試跑。

```bash
$PY -m hdmi_env.tools.fit_gel <資料夾>
```

## 底層用法

```python
from hdmi_env.env.cell import open_cell

with open_cell(launch_args) as cell:             # launch_args 來自 isaaclab.app.add_launcher_args
    cell.place(cell.angles_at(-0.04), 0.0055)    # 插頭尖端在孔口上方 40 mm，夾爪合到插頭厚度
    cell.step(10)
    rgb, depth = cell.image("left_wrist")        # 也可用 "head"、"right_wrist"；深度單位 m
    state = cell.arm_state()                     # 7 個關節的角度、力矩、加速度
```

觸覺影像（接在上面的 `with` 區塊內）：

```python
    one, two = cell.touch(grip=20, load=(0, 0, 28.9))   # 每指夾持力與插頭受的外力，單位 N，世界座標
    one.straight    # 300 x 200 x 3，SDK 拉正後的畫面
    one.raw         # 480 x 640 x 3，手指相機的原始畫面
    one.skin        # 模擬真值：壓力與表面位移，只供評分
```

- 顏色由報告內的縮圖擬合，只能說外觀相似。`mirrored` 是假設，要在實機上按一側確認。
- 凝膠會讓插頭在沒有滑動時移動約 0.4 mm（推力 28.9 N），放鬆後會回來。判斷滑移要在放鬆後量，或先扣掉這段。

六維力見 `sensors/wrench.py`：先 `tare(state)`，再呼叫取得「無雜訊」與「含實機誤差」兩組值。
