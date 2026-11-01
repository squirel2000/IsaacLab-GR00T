# Tactile Phase A（A0–A2）：UniVTAC 觸覺沙盒與必要性驗證 — 設計 spec

- 日期：2026-10-12
- 分支：`feature/tactile`
- 依據：`var/reports/tactile_sim_research_plan_20261011.html`（已確認的研究評估報告）
- 範圍：報告中 Phase A 的 **A0 環境、A1 復現、A2 必要性壓力測試**。A3（VLA → GR00T）、A4（曲面感測器模組）、A5（OpenArm + TacSL）各自另寫 spec。

## 1. 目標與成功標準

用 UniVTAC（arXiv 2602.10093）在模擬中，以可重現的方式回答：**在接觸主導的夾爪任務上，視觸覺是否帶來統計上顯著、而且在困難條件下更明顯的成功率提升？**

成功標準：

| 編號 | 標準 |
|---|---|
| S0 | 兩個 UniVTAC 環境都能安裝、通過官方檢查、跑出 smoke test 與一個示範 episode；版本全部記錄在 manifest |
| S1 | A1a：已發布的 ACT checkpoint 在 3 個任務上的增益方向和論文一致 |
| S2 | A1b：在 Isaac Sim 5.1 上重新訓練的三組 ACT 可以完成評估，並產出含 Wilson 95% CI 的結果表 |
| S3 | A2：產出 Gate A1 的判定，結果為「繼續」或「暫緩採購」，判定規則見 §7 |

不在範圍內：VLA 微調、GR00T 改動、真實感測器、OpenArm 任務、修改既有 `env_isaaclab` 或 `engines/sim/IsaacLab`。

## 2. 已確定的決策（來自報告）

- 主平台維持 Isaac Lab 2.3.2 + Isaac Sim 5.1、驅動 580.178.04；UniVTAC 用它自己鎖定的版本，在獨立環境中執行。
- 任務：`insert_hole`、`insert_tube`（接觸主導）；`lift_can`（負對照）。
- 模型：UniVTAC 內建的 ACT（單任務，沒有語言輸入），只用來測量觸覺增益。
- 感測器：模擬中用 GelSight Mini（UniVTAC 唯一完整支援的感測器）。

## 3. 元件與位置

```
engines/sim/UniVTAC/            # UniVTAC isaac51 分支，pin d541e55（git clone，不加入本 repo 的 commit）
engines/sim/UniVTAC-isaac45/    # 同一個 repo 的 git worktree，pin main 0dafa10（Isaac Sim 4.5，給已發布的 checkpoint 用）
datasets/univtac/
  isaac51/{insert_hole,insert_tube,lift_can}/   # HF byml/UniVTAC
  checkpoints/{insert_hole,insert_tube,lift_can}/{univtac,vision_only}/
  checkpoints/encoder.pth
agents/tactilebot/               # 本計畫新增的控制面（仿照其他 *-bot）
  README.md
  harness/
    manifest.py                  # 產生 software_manifest.json
    fetch_univtac.py             # 選擇性下載 HF 資料（任務、episode 數）
    sweep.py                     # 讀 YAML，依序執行 train / eval，可續跑
    perturb.py                   # A2 的擾動設定 → UniVTAC task_config 覆寫
    summarize.py                 # 彙整成功率、Wilson CI、Gate 判定
    configs/{a1a.yaml,a1b.yaml,a2.yaml}
  tests/                         # pytest，對 summarize / perturb / sweep 的純邏輯
  var/                           # 執行輸出（logs、results、videos），不進 git
workspace.yaml                   # 新增 univtac、univtac45、tactilebot 三個 key
```

- **UniVTAC 本體不修改**。需要的行為（擾動、批次評估）全部放在 `agents/tactilebot`，透過 UniVTAC 既有的 `task_config` 覆寫與 `scripts/eval_policy.py`、`policy/ACT` 的入口呼叫。如果某個擾動確實需要改 UniVTAC 原始碼，改動以 patch 檔放在 `agents/tactilebot/patches/`，並在 manifest 中記錄。
- `engines/sim/UniVTAC` 是否要註冊成 submodule，由使用者在 commit 時決定。

## 4. 環境（A0）

| 環境 | 用途 | 版本 | 建立方式 |
|---|---|---|---|
| `UniVTAC-isaac51` | A1b、A2，以及之後的開發 | Py3.11、Isaac Sim 5.1.0、Isaac Lab 2.3.0、torch 2.7.0+cu126、conda CUDA 12.6、conda GCC 12 | `UNIVTAC_CONDA_ENV=UniVTAC-isaac51 UNIVTAC_CUDA_ARCH=89 UNIVTAC_BUILD_JOBS=4 bash scripts/install.sh` |
| `UniVTAC-isaac45` | A1a（已發布的 checkpoint） | Py3.10、Isaac Sim 4.5.0、Isaac Lab 2.1.1 | `main` 分支的 `scripts/install.sh`（環境名稱用同樣的變數設定） |

要點：

- `UNIVTAC_BUILD_JOBS=4`：本機只有 30 GB RAM，libuipc 在高並行編譯時可能被 OOM killer 終止。
- 安裝期間，`CUDA_HOME`、`nvcc` 必須指向 conda 環境內的 CUDA 12.6，不能用系統的 `/usr/local/cuda-12.8`。install 腳本會自行設定；安裝後用 `install.sh --check` 驗證。
- 不使用 sudo，不修改 shell 啟動檔，不動其他 conda 環境。
- 驗收：`install.sh --check` 通過；`scripts/smoke_isaac51.py --backend taxim` 通過；`collect_data.py grasp_classify demo --max_seed 0`（1 個 episode）完成；`software_manifest.json` 記錄 OS、GPU、驅動、兩個 env 的 `conda list --explicit` hash、UniVTAC commit、Isaac Sim／Lab 版本。
- 失敗處理：任何一步失敗就停止，保留完整 log（`agents/tactilebot/var/logs/install_*.log`），回報錯誤證據；不用猜測的方式反覆重裝。

## 5. 資料與磁碟

- HF `byml/UniVTAC` 中，`isaac51` 三個任務約 89.5 GB（每任務 100 個 episode），三個任務的 checkpoint 加上 encoder 約 2.5 GB；兩個 conda 環境估計約 40 GB。目前可用空間 262 GB。
- 論文每個任務用 50 筆示範訓練，因此 `fetch_univtac.py` 預設只下載前 50 個 episode（約 45 GB）。需要時再補齊。
- 下載前檢查剩餘空間，**低於 80 GB 時停止並回報**。

## 6. 實驗設計

### A1a：已發布的 checkpoint（`UniVTAC-isaac45`）

- 3 任務 × {`univtac`, `vision_only`} × 50 個評估 episode，seed 固定（目的只是確認論文的增益方向；Isaac Sim 4.5 每個 episode 約 3–5 分鐘）。
- 產出每個組合的成功率與 Wilson 95% CI，並和論文的逐任務數字並列。
- 不需要訓練。

### A1b：Isaac Sim 5.1 重新訓練（`UniVTAC-isaac51`）

- 3 任務 × 3 組：`vision_only`、`tactile`（不使用 UniVTAC 預訓練編碼器的觸覺組，依 repo 中 `policy/Ablation` 的現有設定；實作時先確認可用的設定名稱）、`univtac`（使用 `encoder.pth`）。
- UniVTAC 的 Isaac Sim 5.1 版目前只支援 `num_envs=1`，所以評估是逐 episode 依序執行。
- 訓練設定沿用 `policy/ACT/train_config.yml`：batch 64、4,000 步、lr 1e-5、50 筆示範、1 個訓練 seed。
- 每組 100 個評估 episode。如果某任務的 `tactile`／`univtac` 和 `vision_only` 的 CI 重疊，而且差距 ≥5 個百分點，再加 2 個訓練 seed。
- 訓練在 4090 上執行。

### A2：必要性壓力測試（`UniVTAC-isaac51`）

使用 A1b 中 `vision_only` 與表現最好的觸覺組，在下列條件下評估，每個條件 100 個 episode：

| 條件 | 做法（透過 `perturb.py` 產生 task_config 覆寫或 obs 處理） |
|---|---|
| C0 乾淨 | A1b 的設定 |
| C1 遮擋 | 在評估時對相機影像加固定遮罩，遮住夾爪與目標區域 |
| C2 位姿雜訊 | 物體初始位姿 ±4 mm、±5° 均勻隨機 |
| C3 小間隙 | 插入任務的間隙縮小一級（以 UniVTAC 資產支援的最小值為準；不支援時記錄為 N/A） |
| C4 相機退化 | 影像降到原解析度的 1/2，並加入 1 個控制步的延遲 |

C1 與 C4 只改評估時的觀測，不需要重新訓練；C2 與 C3 改變環境初始條件。`perturb.py` 必須先確認 UniVTAC 支援對應的參數，不支援時明確標記為 N/A，不能靜默略過。

## 7. 判定規則（Gate A1）

對 `insert_hole`、`insert_tube`：

- **繼續**：至少一個插入任務在 C1–C4 的某個條件下，觸覺組比 `vision_only` 高 ≥15 個百分點，而且 95% CI 不重疊；壓力條件下的差距不小於 C0 的差距；`lift_can` 的差距在 ±5 個百分點內。
- **暫緩採購**：兩個插入任務在 C1 下的差距都 <5 個百分點。
- 其他情況：**不確定**。補 seed 或補條件後重判，並在報告中說明。

## 8. 執行規範

- 評估在 asus-4090 上**開視窗**執行（不加 `--headless`，`DISPLAY=:0` 等設定同 evalbot），並儲存影片。若改到 Pegasus H100，以 headless 執行，第一次先做 TacEx/UIPC smoke test。
- 背景工作以記錄下來的 PID 監看完成狀態；啟動後先確認程序真的在跑（log 有輸出、`/proc/<pid>` 存在），再開始等待。
- `sweep.py` 可以續跑：已經完成的 episode 數達到目標的組合會直接跳過。
- 每個組合的輸出：`agents/tactilebot/var/results/<exp>/<task>/<variant>/<condition>/episodes.jsonl` 和 `summary.json`。

## 9. 錯誤處理

- 安裝或編譯失敗：停止，保留 log，回報。
- 評估單一 episode 當機：記錄為 `error`，不計入成功也不計入失敗；同一組合的 error 超過 5% 時停止，並回報。
- 下載中斷：HF 下載支援續傳，重跑 `fetch_univtac.py` 即可。

## 10. 測試

- `pytest agents/tactilebot/tests`：
  - `summarize`：Wilson CI 的數值、Gate 判定的三種結果、error episode 的排除。
  - `perturb`：每個條件產生的覆寫內容、不支援的參數會回報 N/A。
  - `sweep`：續跑邏輯（已完成的組合會跳過）、設定檔驗證。
- 整合測試：A0 的 smoke test 與 1 個 episode 的收集；A1b 先用 50 步訓練 + 2 個評估 episode 跑通整條流程，再進行正式實驗。

## 11. 交付物

1. `software_manifest.json` 與安裝 log。
2. `agents/tactilebot/`：程式碼、設定、測試、README（含每個步驟可直接複製的指令）。
3. A1a、A1b、A2 的結果表與 Gate A1 判定，整理成 `var/reports/tactile_phase_a_gate_<date>.md`。

## 12. 時程與資源

| 步驟 | 估計時間 | GPU |
|---|---|---|
| A0 | 1 週內（libuipc 編譯約數小時） | 4090 |
| A1a | 約 1 天 | 4090（評估） |
| A1b | 2–4 天（訓練數小時，評估是主要成本） | 4090；H100 可用時可分擔評估 |
| A2 | 約 1 週 | 4090 或 H100 |

外部依賴：無（GelSight Mini 的採購和 A0–A2 並行，不阻塞本 spec）。
