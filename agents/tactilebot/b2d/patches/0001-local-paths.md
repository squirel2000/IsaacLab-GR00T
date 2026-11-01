# Patch 0001：本機路徑（`deploy_policy.yml` 與 `train.sh`）

套用對象：`engines/sim/b2d/Bench2Dex`（基準 commit `fd90dcc625b66c2e535a8b25bcf75bc81c7b080d`）。內容：`0001-local-paths.patch`。

| 問題 | 回答 |
|---|---|
| 1. 原本 code 在做什麼 | `deploy_policy.yml` 第 21 行的 `base_model_path` 指向作者機器的 HF cache snapshot（`/inspire/ssd/.../models--nvidia--GR00T-N1.5-3B/snapshots/869830fc…`），`train.sh` 與 `eval.sh` 用它當微調的 base model。`train.sh` 第 143 行用 `source ../miniconda3/bin/activate groot` 啟動作者機器上名為 `groot` 的 conda 環境。 |
| 2. 現在的問題 | 兩個路徑在我們機器上都不存在：第一個會讓訓練找不到 base model，第二個會在 `train.sh` 一開始就失敗。 |
| 3. 要改哪個檔案與函式 | `policy/GR00T_n15_Tactile_Cross/deploy_policy.yml`（`base_model_path` 一行）、`policy/GR00T_n15_Tactile_Cross/train.sh`（conda 啟動那一行，沒有函式）。 |
| 4. 為什麼要改 | 只為了讓腳本指向我們本機的 `nvidia/GR00T-N1.5-3B`（`engines/sim/b2d/.cache/GR00T-N1.5-3B`，已用 `b2d_fetch.py --what base` 鎖定到作者使用的 snapshot `869830fc…` 並驗證）與我們的 conda 環境（`b2d_gr00t`，可用 `GR00T_CONDA_ENV` 覆蓋，conda 根目錄可用 `CONDA_BASE` 覆蓋）；Pegasus 沒有 conda，所以另外支援 `GR00T_VENV=<venv 路徑>`（設定時改用該 venv 的 `activate`）。Pegasus 上的 `base_model_path` 值不同（`/data/VLA/tingying/b2d/.cache/GR00T-N1.5-3B`），部署時以同一行的替換處理並記在 ledger，不另外產生 patch 檔。 |
| 5. input／output shape | 沒有影響。只改字串路徑。 |
| 6. 是否改變官方 architecture | 否。 |
| 7. 是否影響 checkpoint 相容 | 否。載入的是同一個 `nvidia/GR00T-N1.5-3B`；checkpoint 內存的 `base_model_path` 欄位不是模型參數。 |
| 8. 訓練與推論是否都要同步修改 | `base_model_path` 兩者共用（`eval.sh` 也讀這個檔案），所以一次修改就同步；`train.sh` 的 conda 行只影響訓練。`eval_double_env.sh` 還有類似的硬編碼（`../miniconda3/bin/activate groot`、作者的 `/inspire/...` 輸出路徑）；G7 要用到時再另外處理並另開 patch。 |

附帶說明（不是官方 source 的改動）：`setup_env.sh` 會在 `policy/GR00T_n15_Tactile_Cross/` 寫入未追蹤的 `.env` 與 `*.egg-info`，所以我們在官方 clone 的 `.git/info/exclude`（本機專用，不進任何 repo）加上 `.env`、`*.egg-info/`、`.cache/`、`__pycache__/`，讓 `git status` 只反映真正的原始碼改動。
