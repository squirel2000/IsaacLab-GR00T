# Patch 0004：ACT-Tactile 的語法錯誤（`detr_vae.py` 少一個逗號）

套用對象：`engines/sim/b2d/Bench2Dex`（基準 commit `fd90dcc625b66c2e535a8b25bcf75bc81c7b080d`）。內容：`0004-act-tactile-syntax-fix.patch`。

| 問題 | 回答 |
|---|---|
| 1. 原本 code 在做什麼 | `policy/ACT-Tactile/act/detr/models/detr_vae.py` 的 `build()` 建立 `DETRVAE` 模型（含 tactile 設定 `tactile_cfg`），用 `args.chunk_size` 當 `num_queries`。 |
| 2. 現在的問題 | 第 353 行 `num_queries=args.chunk_size` 後面少了逗號，整個模組在匯入時就拋出 `SyntaxError`，所以官方 ACT-Tactile 從訓練到評估都無法執行。純視覺的 `policy/ACT/detr/models/detr_vae.py` 同一處有逗號，確認是漏寫而不是設計差異。 |
| 3. 要改哪個檔案與函式 | `policy/ACT-Tactile/act/detr/models/detr_vae.py` 的 `build()`（一行，加一個逗號）。 |
| 4. 為什麼要改 | 不加就無法匯入，重現無法進行；修正只是補上語法需要的標點，沒有改變任何數值或呼叫的參數。 |
| 5. input／output shape | 沒有影響。 |
| 6. 是否改變官方 architecture | 否。 |
| 7. 是否影響 checkpoint 相容 | 否。 |
| 8. 訓練與推論是否都要同步修改 | 訓練與在線評估共用同一個模組，一次修改同時涵蓋；沒有其他地方需要同步。 |

相關但不屬於 patch 的處理（寫在 `harness/` 與 `README.md`）：
- `train.sh`／README 仍寫舊模組路徑 `policy.tactile_policy`，而資料夾名稱 `ACT-Tactile` 含連字號無法匯入；用官方資料夾外的 `harness/act_tactile_train_launcher.py` 把資料夾註冊成程式預期的套件名稱後執行官方 `train.py`。
- ACT 的 detr 程式有 `import IPython`（除錯用）；用官方資料夾外的 `harness/shims/IPython` 最小 shim 通過匯入。
- 在 Jupyter kernel 內啟動的程序會繼承 `MPLBACKEND=module://matplotlib_inline.backend_inline`，腳本需設 `MPLBACKEND=Agg`。
