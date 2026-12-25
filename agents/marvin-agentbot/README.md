# marvin-agentbot

天機 Marvin Pro M6 雙臂的操作技能。第一個任務是 HDMI 插拔，在 Isaac Lab 3.1 上執行。

**目前完成的是模擬環境和 S0 文件，還沒有技能。** 技能之後用 Agentic Skill to Policy（AS2P）流程建立。

## 實機測試前必做：Real-to-Sim 校正

> **TODO。以下全部打勾之前，不可以讓實機手臂插 HDMI。** 唯一的例外是 B2：它是校正的最後一關。

模擬裡的力曲線形狀、凝膠摩擦、標記點位移等還是假設值。做法、圖和通過標準見 [real_to_sim_calibration.html](docs/real_to_sim_calibration.html)（用瀏覽器開）。

- [ ] **E** GF220 標記點：完整 10 × 7 標記點影像，同時記錄力；左右方向；裝上夾爪後再量一次。先找 1215 報告的 53 次按壓資料
- [ ] **A** HDMI 插拔力對深度曲線：對準、偏差、等速；新舊插頭各一組
- [ ] **B1** 夾持會不會滑：放鬆後的位移超過 0.3 mm 才算滑；同時做 D0（壓痕看得到什麼）
- [ ] **夾持方式**：依 A、B1 的結果決定要不要在夾爪加擋肩。每指 20 N 的限制下，1.5 倍餘裕可能做不到
- [ ] **C** GF220 能不能判讀轉正、鬆力、換邊
- [ ] **D1** 壓痕姿態的精度（D0 看得到邊才做）
- [ ] **F** 手臂 Fy 與三個力矩、延遲與導納阻尼、相機位置、尺寸與重量
- [ ] **更新模擬**：實測值寫進 `hdmi_env/config/`，G0–G3 重跑通過；Task Card 有改就重新簽核
- [ ] **B2** 手臂第一次實插：兩種夾持力各 10 次，現場要有人

## 目錄

| 目錄 | 內容 | git |
|---|---|---|
| [`hdmi_env/`](hdmi_env/README.md) | 模擬環境：手臂、插頭與插座、相機、GF220、六維力、控制模式、檢查程式 | 追蹤 |
| `tasks/hdmi-insert/` | Task Card（2026-12-25 已簽核）、Sensor Manifest | 追蹤 |
| `docs/` | 校正文件 | 追蹤 |
| `var/hdmi_env/` | 虛擬環境、產生的模型、執行輸出 | 不追蹤 |

共用的卡片在 `agents/shared/commons/`：`embodiments/marvin_m6_tianji_gripper.yaml`、`environments/isaaclab31_marvin_hdmi.yaml`、`failures/insert.yaml`、`failures/unplug.yaml`。

## 開始

安裝、檢查、即時視窗和程式介面見 [hdmi_env/README.md](hdmi_env/README.md)。預設用導納控制（`hdmi_env/config/control.yaml` 的 `mode`）。

檢查任務文件，從 repo 根目錄執行：

```bash
agents/marvin-agentbot/var/hdmi_env/venv/bin/python agents/shared/skillkit/tools/skillkit.py check agents/marvin-agentbot/tasks/hdmi-insert
```

## 接下來的 AS2P 階段

| 階段 | 狀態 |
|---|---|
| S0 任務卡與感測器清單 | Task Card 已簽核；Sensor Manifest 有 5 列等人確認 |
| S1 開工前檢查：訊號是不是真的 | 未開始，用 `skillkit.py preflight-init` 產生 |
| S2 基礎技能庫到 S8 註冊 | 未開始。技能程式和 `registry/` 到時建在這個資料夾，結構同 `openarm-agentbot` |

S1–S8 可以先在模擬裡做，不用等校正。但用假設值得到的門檻，校正後要重驗。
