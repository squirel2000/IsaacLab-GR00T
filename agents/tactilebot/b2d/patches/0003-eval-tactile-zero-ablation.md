# Patch 0003：評估端 tactile 歸零開關（`GR00T_TACTILE_ABLATION=zero`）

套用對象：`engines/sim/b2d/Bench2Dex`（基準 commit `fd90dcc625b66c2e535a8b25bcf75bc81c7b080d`，疊在 0001／0002 之後）。內容：`0003-eval-tactile-zero-ablation.patch`。**這不是路徑修正，而是為 G7 診斷（tactile 輸入是否拖累策略）新增的評估用開關，預設關閉。**

| 問題 | 回答 |
|---|---|
| 1. 原本 code 在做什麼 | `policy/GR00T_n15_Tactile_Cross/deploy_policy.py` 的 `encode_obs()` 把線上觀測轉成 GR00T 的輸入，其中 tactile 由 `stack_tactile_mapping()` 依 checkpoint 的 site 順序堆疊並正規化（`clip(depth,0,d_max)/d_max`），輸出 `[10, 1, 240, 240]`。 |
| 2. 現在的問題 | 我們需要在「其他一切不變」的條件下，只把線上 tactile 換成全零，來判斷 tactile 模型的落後是來自 tactile 輸入本身，還是來自訓練出來的模型。官方評估流程沒有這個選項。 |
| 3. 要改哪個檔案與函式 | `policy/GR00T_n15_Tactile_Cross/deploy_policy.py` 的 `encode_obs()`（在 `stack_tactile_mapping` 之後加 4 行），並新增模組層級旗標 `_TACTILE_ABLATION_LOGGED`（只用來讓提示訊息只印一次）。 |
| 4. 為什麼要改 | 只在環境變數 `GR00T_TACTILE_ABLATION=zero` 時才把 `encoded["tactile"]` 換成同形狀的全零陣列；零就是「沒有接觸」的正規化值（官方資料 0＝沒接觸），與 G6 的全零消融一致。未設定時行為與原本完全相同。啟用時會在 policy server 的 log 印一行 `GR00T_TACTILE_ABLATION=zero`，用來確認開關真的生效。 |
| 5. input／output shape | 沒有影響。零陣列用 `np.zeros_like` 取得與原 tactile 完全相同的 shape 與 dtype。 |
| 6. 是否改變官方 architecture | 否。沒有動模型、tactile encoder 或 cross-attention，只改評估時餵入的資料。 |
| 7. 是否影響 checkpoint 相容 | 否。不讀寫 checkpoint。 |
| 8. 訓練與推論是否都要同步修改 | 否。這是評估專用；訓練完全不經過 `encode_obs`，也不讀這個環境變數。 |

驗證：開關關閉時官方 tactile 測試套件不受影響；開啟時以 policy server log 的提示行確認。使用方式：評估指令前加 `GR00T_TACTILE_ABLATION=zero`（環境變數會由 `eval_double_env.sh` 傳給 policy server）。
