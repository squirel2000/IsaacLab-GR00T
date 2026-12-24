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
