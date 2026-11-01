# OpenViTac 性質辨識任務移植（重量、硬度、粗糙度）— 設計 spec

- 日期：2026-10-17
- 分支：`feature/tactile`
- 前置：Phase A spec（`2026-10-12-tactile-phase-a-univtac-design.md`）與其 harness（`agents/tactilebot/`）
- 平台：`UniVTAC-isaac45`（Isaac Sim 4.5 / Isaac Lab 2.1.1，已驗證）
- 修訂：2026-10-18（見 §12）。重量任務的結果與 UniVTAC 論文數據改變了後續順序：粗糙度提前，並套用與重量相同的判定。
- 範圍：OpenViTac（FVL-Repo/OpenViTac，HEAD a3f4280）的三個基本性質辨識任務。`roughness_regrasp`、`can_empty_select`、`grasp_fragile_chip` 不在範圍內。

## 1. 目標與成功標準

回答：**在「外觀完全相同、只差一個物理性質」的夾爪任務上，視觸覺是否必要？** Phase A 的插入任務只證明觸覺在壓力條件下有幫助，這個實驗補上「視覺本質上做不到」的情境。

| 編號 | 標準 |
|---|---|
| P0 | 重量任務可在 `UniVTAC-isaac45` 建立，並用腳本專家成功收集 1 筆示範（技術關卡，見 §3） |
| P1 | 重量任務完成 3 個變體（`vision_only`、`tactile`、`univtac`）的訓練與 100 episode 評估，含 Wilson 95% CI |
| P2 | 產出重量任務的判定（見 §6） |
| P3 | 粗糙度完成同樣流程，並套用與重量相同的判定（§6；修訂後提前，見 §12） |
| P4 | 硬度完成同樣流程並只報告數字（有視覺洩漏），需先經使用者同意 |

不在範圍內：VLA（OpenVTLA／π0.5）、其他感測器（僅用 GelSight Mini）、真實硬體、修改 UniVTAC 或 OpenViTac 原始碼、Isaac Sim 5.1。

## 2. 已知事實（來源：OpenViTac repo 與論文）

- 三個任務各放兩個外觀相同的方塊與藍／黃兩個盤子，正確動作是把方塊放到與其性質對應的盤子：
  - 重量：密度 `1e2`（輕）對 `1e4`（重），同為 `roughness_task/black_smooth_cuboid.usd`；
  - 硬度：`UipcObjectCfg.StableNeoHookeanCfg`（軟，poisson 0.45）對剛體，紅色長方體；
  - 粗糙度：光滑對粗糙網格。
- 標籤存在 `self.metadata`（例如 `weight_label`），只提供給腳本專家與記錄，不進入觀測。
- 論文模擬結果：重量任務純視覺策略 28–61%（約等於猜），觸覺策略 61–89%；硬度、粗糙度部分可由視覺推知。
- OpenViTac **沒有 LICENSE**，需要 Isaac Sim 4.5、cuRobo，且論文資料與權重尚未釋出。

## 3. 架構與邊界

- 不複製 OpenViTac 程式碼或資產到 repo 的受追蹤檔案。三個任務檔與所需資產以 symlink overlay 接入 `engines/sim/UniVTAC-isaac45/`（`envs/`、資產目錄），做法和既有 `TactileBot` overlay 相同。
- 新增內容放在 `agents/tactilebot/`：`harness/configs/ovt_*.yaml`、overlay 腳本（對應 `overlays.py` 的延伸）、`tests/`、README 指令。
- 資料與 checkpoint 放 `datasets/ovt/`；OpenViTac clone 放在本機並於 manifest 記錄 commit。
- 對 UniVTAC-isaac45 原始碼的任何改動以 `patches/` 內的 patch 檔記錄，並在 README 說明；預設不需要改。

## 4. 資料產生

- 示範由 OpenViTac 的腳本專家（motion planning：抓取、舉起、放置）產生，專家讀取 metadata 標籤，學習器看不到。
- 使用 UniVTAC 的 `collect_data.py` 收集，輸出 UniVTAC 格式，直接接 UniVTAC 的 ACT 訓練流程（A1c 已驗證）。
- 每個任務 100 筆示範（與論文一致）。
- 成功判定沿用 OpenViTac：方塊相對目標盤 xy ±4 cm、z ±1 cm、姿態朝上（z 軸夾角 cos > 0.965）。
- **P0 關卡**：先在 4.5 環境建立重量任務，確認：
  1. 環境能 reset／step，沒有缺少的基底類別方法（專家用到的 `atom` 動作原語、cuRobo、`register_point`、`UipcObjectCfg`）；
  2. 腳本專家成功收集 1 筆示範並通過 `validate_h5.py`；
  3. 兩個密度的方塊外觀在相機影像中一致（人工確認幾張畫面）。
  任何一項失敗：停止並回報證據，由使用者決定（調整、換任務、或放棄），不自行繞過。

## 5. 訓練

- 三個變體：`vision_only`、`tactile`、`univtac`（使用 4.5 預訓練的 `encoder.pth`）。
- 設定沿用 A1c：batch 64、4,000 步、lr 1e-5、100 筆示範、1 個訓練 seed、在 4090 上訓練。
- 觸覺輸入維持 UniVTAC 預設，不另行調整。
- `sweep.py` 的 config 新增 `ovt_weight.yaml`（之後 `ovt_hardness.yaml`、`ovt_roughness.yaml`），沿用可續跑、error budget、GPU guard。

## 6. 評估與判定

- 每組 100 個評估 episode，Wilson 95% CI，**開視窗**（`DISPLAY=:0`），可續跑；最多同時 2 個 GPU 工作。
- **重量任務的有效性檢查**：`vision_only` 的 95% CI 必須包含 50%。若不含，視為任務出現視覺洩漏（或專家／環境問題），先檢查原因（例如密度造成可見的運動差異），不解讀必要性結論。
- **重量任務的判定**：
  - **觸覺必要**：有效性檢查通過，且 `tactile` 或 `univtac` 比 `vision_only` 高 ≥20 個百分點，95% CI 不重疊；
  - **無證據**：有效性檢查通過，但差距 <5 個百分點；
  - **不確定**：其餘情況，補訓練 seed 或補 episode 後重判。
- **粗糙度**套用與重量相同的有效性檢查與判定（修訂，§12）。若 `vision_only` 的 CI 不含 50%（視覺洩漏），判定為 `invalid`，報告仍列出數字。
- 硬度只報告數字與 CI，不套判定（有視覺洩漏）。
- 報告輸出到 `var/reports/ovt_property_gate_<exps>_<YYYYMMDD>.md`，由類似 `gate_report_a2_45.py` 的腳本從結果檔產生，文字不得超過資料能支持的程度。

## 7. 執行順序與資源

| 步驟 | 內容 | 估計 |
|---|---|---|
| ① | 重量任務 overlay、建立環境、收集 1 筆示範（P0） | 數小時 |
| ② | 收集 100 筆、訓練三組、評估三組 | 約 1–2 天 |
| ③ | 粗糙度（修訂後提前，收集 100 筆、訓練三組、評估三組，不再另做 smoke，流程與重量相同） | 約 1 天 |
| ④ | 硬度，需先經使用者同意 | 約 1–2 天 |

- 一個 4.5 評估 episode 約 3–5 分鐘；全部三個任務約 900 個評估 episode，4090 最多同時 2 個工作，總計約 1–2 週。因此先做重量任務，P2 判定後再決定是否投入 P3。
- 長時間工作以追蹤的背景任務啟動，啟動後驗證確實在執行；不使用 `nohup &`、不使用 `pkill -f`／`pgrep -f` 搭配自己指令列上的樣式。

## 8. 錯誤處理

- 任務環境建立或專家收集失敗：停止，保留 log，回報（不猜測式反覆重試）。
- 單一評估 episode 當機記為 `error`，不計入成功或失敗；同一組合 error 超過 5% 停止。
- UIPC 軟體材質（硬度任務）若數值不穩定（穿透、爆炸），記錄並回報，不調整物理參數去「讓它能跑」，除非經使用者同意。
- 收集時 `suc_map.txt` 會跳過失敗 seed；如因暫時性問題失敗，重新收集前先刪除該目錄。

## 9. 測試

- `pytest agents/tactilebot/tests`：overlay 腳本（symlink 建立、冪等、不覆蓋受追蹤檔案）、config 驗證、有效性檢查與判定邏輯（三種結果、邊界值）。
- 整合測試：P0（1 筆示範）與一輪 50 步訓練 + 2 個評估 episode 的 smoke，通過後才做正式實驗。

## 10. 授權與合規

- OpenViTac 無 LICENSE：不再散布其程式碼或資產，不複製進受追蹤檔案；overlay 為本機 symlink。本 repo 的成果僅包含我們自己的程式、設定與報告。
- 在報告中如實說明資料來源與這項限制。

## 11. 交付物

1. 重量任務（及之後硬度、粗糙度）的 overlay、config、測試與 README 指令。
2. `datasets/ovt/` 的示範與 checkpoint（不進 git）。
3. 結果表與判定報告 `var/reports/ovt_property_gate_<exps>_<YYYYMMDD>.md`。

## 12. 修訂（2026-10-18）：重量結果與 UniVTAC 論文數據帶來的變更

依據：重量任務的結果（`var/reports/ovt_property_gate_ovt_weight_20261018.md`，判定 `uncertain`）、重量訊號檢查（`var/reports/ovt_weight_classify_signal_check.md`）、UniVTAC 網站的成功率表。

- **重量結果**：`vision_only` 58%、`tactile` 50%、`univtac` 52%（每組 100 episodes），三組都在機率附近，逐標籤成功率顯示都偏向把方塊放到「重」的盤子。
- **訊號檢查**：模擬確實產生重量訊號（右指 marker 剪切 dx，heavy −0.77 px 對 light −0.32 px，Cohen's d −1.92，AUC 0.91），本體感覺沒有洩漏（AUC 約 0.5）。但訊號只有約 0.45 px，而 UniVTAC 的 ACT 輸入是縮放到 256×256 的觸覺影像，很可能分辨不出來（假設，尚未驗證）。
- **UniVTAC 論文數據**：Grasp Classify（粗糙棱柱對光滑棱柱，依表面紋理分類）在 ACT 視覺 50% 時，ACT＋UniVTAC 達 99%，是觸覺分類的正向對照。插入任務的增益本來就只有 5–11 個百分點，所以 Phase A 的「暫緩」只能適用於接觸密集的插入任務，不能推廣為「觸覺不必要」。
- **變更**：
  1. 粗糙度提前到重量之後，並套用與重量相同的判定；原本「硬度、粗糙度只報數字」改為「只有硬度只報數字」。
  2. 重量任務保留為「訊號太小」的案例；是否改變輸入表示（例如直接給 marker 位移）屬於偏離 UniVTAC 流程的新設計，需另行討論。
  3. 每格 100 個 episode 的 95% 區間約 ±10 個百分點，5–10 個百分點的真實增益本來就量不出來；≥20 個百分點的門檻維持不變。
