# 通用資料 curation

架構、觸發流程與取代方式：<https://claude.ai/artifact/45uap2sDCsaS4WNFcy1PUe>；檢測原理、準則與取捨的簡報：<https://claude.ai/artifact/MQAYKP9QhgxiudFoHnRb1t>；逐集問題清單與影片：<https://claude.ai/artifact/XGM5iqsgAuwGXXtiLAWikF>

## 為什麼

採集到的資料愈來愈雜：實機、模擬、人手；成功、失敗、DAgger；單手、雙手；不同手臂與手。抽測 OneDrive 上的資料，找到平台與既有腳本都沒有攔下的問題：

| 問題 | 證據 |
|---|---|
| 鏡頭整段停格 | SL3 右腕 36 / 36 集、SL11 左腕 27 / 36 集、0813 右腕第 143 到 149 集 |
| 狀態欄洩漏答案 | CanSorting 實機 0408、0410：左臂是操作者推動的主臂，左臂狀態等於右臂指令。這種遙操方式已不再使用 |
| 相機送來的影像整張錯位 | 頭部影片中 7 集各有一幀，切到另一顆鏡頭 |
| 指令更新太慢 | PourWater 0529 有 51 集，當時靈巧手控制器還沒調好 |
| 沒有宣告用到哪些鏡頭與手臂 | 人手資料只用頭部鏡頭與右手，但資料裡仍有停格的手腕影片與沒動的左臂 |
| 同一集重複存放 | 非模擬 5,174 集中約 2,391 集是重組或轉換版本 |
| 失敗集數沒有列進 manifest | SL1 的 MCAP 有 5 集 `saved_failed`，另存在 `Failed Data/`，但 manifest 只列成功的 36 集 |

## 目標

原始資料進雲端後，平台自動清洗與篩選，產出 verified data，再產出 GR00T N1.7 可直接讀的 training data。

- **正式執行**：雲端平台（`data_collection_platform`）的 `quality_check_vla` 元件，資料到達就觸發，只用 CPU。新的檢查取代同事初版的 10 項，觸發方式與結果格式不變。
- **本專案**：開發並驗證這套檢查，再用 `component/install.py` 裝進平台。**交付範圍只有這個元件。**
- 附帶工具：上傳前檢查、訓練集配方。用同一份程式碼，要不要用由各單位決定。

## 要做什麼

- `agents/databot/curation/`：檢查、設定檔、同組基準與判決，架構與同事的初版相同。
- `agents/databot/component/`：平台的轉接程式、修改檔與安裝程式。
- `agents/databot/run.py`：與初版相同的指令；`simulate_platform.py`：在本機用平台的程式跑完整個流程。
- `agents/databot/offline/`：整批掃描、產生 `baseline.json`、訓練集配方。不裝進平台。
- `scan` 產出 `issues.csv`：每個問題一列，寫明資料集、第幾集、位置與影片路徑，用來通知採集、訓練與驗證人員。

## 不做什麼

- 不改寫、搬移或刪除任何原始資料。
- 不直接改平台或同事的原始碼；對平台的修改放在 `component/platform.patch`，由平台單位審查後合併。
- 不放 LLM agent 在資料流程中。
- 不給單一品質總分，不自動刪除低分集數。
