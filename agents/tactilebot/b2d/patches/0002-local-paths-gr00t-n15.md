# Patch 0002：本機路徑（非 tactile 對照組 `policy/GR00T_n15`）

套用對象：`engines/sim/b2d/Bench2Dex`（基準 commit `fd90dcc625b66c2e535a8b25bcf75bc81c7b080d`）。內容：`0002-local-paths-gr00t-n15.patch`。這是 patch 0001 對「官方 non-tactile `GR00T_n15`」的同樣處理，用來訓練 G7 的對照組。

| 問題 | 回答 |
|---|---|
| 1. 原本 code 在做什麼 | `policy/GR00T_n15/deploy_policy.yml` 的 `base_model_path: null`，`train.sh` 遇到 `null` 就不傳 `--base-model-path`，由 `gr00t_finetune.py` 自己去 HF 下載 `nvidia/GR00T-N1.5-3B`；`train.sh` 第 134 行用 `source ../miniconda3/bin/activate groot` 啟動作者機器上的 conda 環境。 |
| 2. 現在的問題 | `../miniconda3/bin/activate` 在我們機器與 Pegasus 都不存在，`train.sh` 一開始就失敗；`null` 讓 base model 來源取決於執行當下的 HF 下載與 cache，無法保證與 tactile 訓練用的是同一個 snapshot。 |
| 3. 要改哪個檔案與函式 | `policy/GR00T_n15/train.sh`（conda 啟動那一行，沒有函式）、`policy/GR00T_n15/deploy_policy.yml`（`base_model_path` 一行）。 |
| 4. 為什麼要改 | 只為了讓腳本在我們的環境執行，並鎖定與 tactile 訓練相同的 base model（`engines/sim/b2d/.cache/GR00T-N1.5-3B`，snapshot `869830fc…`；Pegasus 為 `/data/VLA/tingying/b2d/.cache/GR00T-N1.5-3B`，由 `remote/08_train_control.sh` 以 `sed` 取代同一行）。conda 行的寫法與 patch 0001 完全相同：設定 `GR00T_VENV` 時用該 venv 的 `activate`，否則用 `conda activate ${GR00T_CONDA_ENV:-b2d_gr00t}`。 |
| 5. input／output shape | 沒有影響。只改字串路徑與環境啟動。 |
| 6. 是否改變官方 architecture | 否。 |
| 7. 是否影響 checkpoint 相容 | 否。載入的是同一個 `nvidia/GR00T-N1.5-3B`；`gr00t` 套件仍來自 `policy/GR00T_n15/src`（`train.sh` 自己設定的 `PYTHONPATH`）。 |
| 8. 訓練與推論是否都要同步修改 | `base_model_path` 兩者共用；`train.sh` 的 conda 行只影響訓練。`policy/GR00T_n15/eval_double_env.sh` 的硬編碼（`../miniconda3/bin/activate groot`、`conda activate GR00T_n15`/`dex2bench`）沒有改檔，改用 wrapper 目錄 + `USE_UV=true`（見 README 的 G7 一節）。 |

安全閘（不是官方 source 的改動，寫在 `harness/remote/08_train_control.sh`）：啟動前檢查實際載入的 `gr00t` 必須來自 `policy/GR00T_n15/src`，且 `gr00t.model.action_head.tactile_token_encoder` 必須「不可匯入」，否則中止。目的是避免對照組悄悄用到 tactile 版本的同名套件而失去對照意義。
