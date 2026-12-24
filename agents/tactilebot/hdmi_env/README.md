# hdmi_env：Marvin HDMI 插拔環境（Isaac Lab 3.1）

設計見 `docs/superpowers/specs/2026-12-24-marvin-hdmi-lab31-design.md`。已完成：

- G0：插頭、插座、插拔力與夾持。
- G1：雙臂、夾爪、辦公桌場景、頭部與手腕相機、末端六維力。插頭固定在夾爪上，手臂和插座之間還沒有接觸，G3 才加入。

```bash
agents/tactilebot/hdmi_env/setup_env.sh
export NVIDIA_OMNIVERSE_PRODUCT_TELEMETRY_DISABLED=1
cd agents/tactilebot
PY=var/hdmi_env/venv/bin/python
$PY -m hdmi_env.tools.doctor
$PY -m hdmi_env.assets.build   # 第一次會下載素材，約 100 MB
$PY -m unittest discover -s hdmi_env/tests -t .

$PY -m hdmi_env.tools.g0 --out var/hdmi_env/runs/g0
$PY -m hdmi_env.tools.report var/hdmi_env/runs/g0

for p in model cameras wrench; do $PY -m hdmi_env.tools.g1 --part $p --out var/hdmi_env/runs/g1 & done; wait
$PY -m hdmi_env.tools.report_g1 var/hdmi_env/runs/g1
```

| 要改什麼 | 檔案 |
|---|---|
| HDMI 尺寸、插拔力、接頭磨耗 | `config/connector.yaml` |
| 手臂剛性、起始姿勢、桌子與插座位置 | `config/robot.yaml` |
| 相機型號、位置、角度 | `config/cameras.yaml` |
| 力估測的雜訊、增益、遲滯、延遲 | `config/measured.yaml` |
| 桌上物品、光線 | `config/room.yaml` |
| 成功判定門檻 | `config/success.yaml` |

- 每個值都要附來源（`src`、`ev`），缺了就拒絕載入。
- 機器人模型是 Proprietary，由 `workspace.yaml` 的 `tianji_gripper` 引用，檔案雜湊不符就停止。不要把它或 `var/` 內的副本提交。
- 截面尺寸依 HDMI Specification 1.3 圖 4-1、4-2，含斜角，插頭上下顛倒時插不進去。
- `connector_state` 模擬接頭磨耗：1.0 是目前量測平均，0.45 是鬆掉的接頭，1.2 是最緊的接頭。
- 夾持的摩擦係數 1.0 是假設值，等實機前置測試 B 段的結果。

程式中使用：

```python
from hdmi_env.env.cell import open_cell

with open_cell(launch_args) as cell:             # launch_args 來自 isaaclab.app.add_launcher_args
    cell.place(cell.angles_at(-0.04), 0.0055)    # 插頭尖端在孔口上方 40 mm，夾爪合到插頭厚度
    cell.step(10)
    rgb, depth = cell.image("left_wrist")        # 也可用 "head"、"right_wrist"；深度單位 m
    state = cell.arm_state()                     # 7 個關節的角度、力矩、加速度
```

六維力見 `sensors/wrench.py`：先 `tare(state)`，再呼叫取得「無雜訊」與「含實機誤差」兩組值。
