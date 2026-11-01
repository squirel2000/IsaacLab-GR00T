# tactilebot — 觸覺沙盒（UniVTAC）

- Spec：`docs/superpowers/specs/2026-10-12-tactile-phase-a-univtac-design.md`
- Plan：`docs/superpowers/plans/2026-10-12-tactile-phase-a-univtac.md`

tactilebot 負責 UniVTAC 沙盒的完整流程：環境、資料、批次實驗、續跑、統計與 Gate 判定。UniVTAC 本體不修改，只透過 overlay 接入：

- `policy/TactileBot`：symlink 到 `univtac_plugin/TactileBot`，包裝 ACT 並施加擾動
- `policy/ACT/tb_*.yml`：自動產生的訓練設定
- `act_ckpt/`、`data/`、`encoder/`：指向 `datasets/univtac` 的 symlink

對 UniVTAC 原始碼的改動，只有 `patches/` 中的檔案。

## 環境

| conda 環境 | 程式碼 | 用途 |
|---|---|---|
| `UniVTAC-isaac51` | `engines/sim/UniVTAC`（isaac51，d541e55 + `patches/univtac-isaac51-*`） | A1b、A2 |
| `UniVTAC-isaac45` | `engines/sim/UniVTAC-isaac45`（git worktree，main 0dafa10 + `patches/univtac-isaac45-*`） | A1a（已發布的 checkpoint） |

安裝（兩個環境都可以重跑同一個指令；網路中斷後重跑即可續裝）：

```bash
cd engines/sim/UniVTAC && source ~/miniforge3/etc/profile.d/conda.sh && unset CUDA_HOME CUDA_PATH && CONDA_REMOTE_MAX_RETRIES=10 CONDA_REMOTE_READ_TIMEOUT_SECS=180 PIP_DEFAULT_TIMEOUT=120 PIP_RETRIES=10 UNIVTAC_CONDA_ENV=UniVTAC-isaac51 UNIVTAC_CUDA_ARCH=89 UNIVTAC_BUILD_JOBS=4 bash scripts/install.sh
```

```bash
cd engines/sim/UniVTAC-isaac45 && source ~/miniforge3/etc/profile.d/conda.sh && conda activate base && unset CUDA_HOME CUDA_PATH && CONDA_REMOTE_MAX_RETRIES=10 CONDA_REMOTE_READ_TIMEOUT_SECS=180 UNIVTAC_CONDA_ENV=UniVTAC-isaac45 MAX_JOBS=2 CMAKE_BUILD_PARALLEL_LEVEL=2 TORCH_CUDA_ARCH_LIST=8.9 bash scripts/install.sh
```

驗證：

```bash
cd engines/sim/UniVTAC && conda activate UniVTAC-isaac51 && bash scripts/install.sh --check
```

## 下載資料（HF `byml/UniVTAC`）

```bash
cd agents/tactilebot/harness
conda run -n env_gr00t --no-capture-output python fetch_univtac.py --tasks insert_hole insert_tube lift_can --checkpoints --no-data --dest ../../../datasets/univtac
conda run -n env_gr00t --no-capture-output python fetch_univtac.py --tasks insert_hole insert_tube lift_can --episodes 50 --dest ../../../datasets/univtac
```

剩餘空間低於 80 GB 時會自動停止。重跑同一個指令會跳過已下載的檔案。

## 實驗

所有實驗都可以中斷，之後重跑同一個指令，會從下一個未完成的 seed 繼續。

```bash
cd agents/tactilebot/harness
conda run -n env_gr00t --no-capture-output python sweep.py configs/a1a.yaml          # 已發布 checkpoint（Isaac Sim 4.5）
conda run -n env_gr00t --no-capture-output python sweep.py configs/a1b_smoke.yaml    # 整條流程的 smoke test
conda run -n env_gr00t --no-capture-output python sweep.py configs/a1b.yaml          # 重新訓練 + 評估（Isaac Sim 5.1）
conda run -n env_gr00t --no-capture-output python sweep.py configs/a2.yaml           # 壓力條件 C1–C4
```

| 設定檔 | 用途 |
|---|---|
| `a1a.yaml` | 官方 checkpoint，Isaac Sim 4.5，驗證 harness 能重現論文 |
| `a1b.yaml` | 在 Isaac Sim 5.1 重新訓練（頭部＋手腕任務在 5.1 上不可用，見 Gate 報告） |
| `a1c_own_train_45.yaml` | 我們自己的訓練流程在 4.5 資料上訓練並評估（證明流程正確） |
| `b1_head_only_51.yaml` | 5.1 診斷：只用頭部相機重訓（`camera_override: head`） |
| `a2_45.yaml` | **正式的壓力測試**：4.5、官方 checkpoint、C0/C1/C2/C4，每格 100 episodes |

實驗檔可用的選項：`released`（用官方 checkpoint）、`data_split`（`isaac51`／`isaac45`）、`camera_override`、`ckpt_from`（用另一個 task_config 訓練出的 checkpoint 評估）、`gpu_min_free_mb`（啟動前等待 GPU 剩餘記憶體）。

常用選項：

```bash
python sweep.py configs/a1b.yaml --only task=insert_hole variant=univtac   # 只跑一個組合
python sweep.py configs/a2.yaml --dry-run                                  # 只印出指令，不執行
```

- 評估預設**開視窗**（`DISPLAY=:0`）。若要在 Pegasus H100 上跑，把設定檔的 `headless` 改成 `true`。
- 擾動條件：C1 遮擋、C2 物件位置雜訊 ±4 mm／±5°、C3 小間隙（UniVTAC 不支援，記為 N/A）、C4 影像降解析度並延遲 1 步。

## OpenViTac 性質辨識

目的：把 OpenViTac 的「重量／硬度／粗糙度」辨識任務移植到 `UniVTAC-isaac45`（Isaac Sim 4.5），用同一套 ACT 流程比較 `vision_only`、`tactile`、`univtac` 三種變體，回答「這個性質是否需要觸覺」。設計見 `docs/superpowers/specs/2026-10-17-openvitac-property-tasks-design.md`，實作計畫見 `docs/superpowers/plans/2026-10-17-openvitac-property-tasks.md`。

授權限制：OpenViTac 倉庫沒有 LICENSE，所以只在本機 clone 並用 symlink 引用，**不要複製、提交或再散布**它的檔案（`engines/sim/OpenViTac/` 為未追蹤目錄）。

1. 取得 OpenViTac（固定在 commit `a3f4280`）：

```bash
cd engines/sim && git clone https://github.com/FVL-Repo/OpenViTac.git OpenViTac && git -C OpenViTac checkout a3f4280
```

2. 把任務疊加到 `UniVTAC-isaac45`。`prepare_ovt.py` 會 symlink 環境檔與用到的資產，並產生 `ovt_<task>` 包裝檔，把標籤欄位（`weight_label` 等）強制設為 `"random"`，否則每個 episode 都會落在預設類別；缺少資產時會直接報錯。可用任務：`weight_classify`、`hardness_classify`、`roughness_classify`：

```bash
cd agents/tactilebot/harness && conda run -n env_gr00t python prepare_ovt.py weight_classify
```

3. 收集專家示範。`collect_ovt.py` 可續跑（UniVTAC 的 `suc_map.txt` 會記錄已完成的 seed），結束時會驗證 hdf5、印出各類別數量，若少數類別低於 35% 會警告；`--max-seed` 要小於 sweep 的評估 `base_seed`（500 萬以上）：

```bash
cd agents/tactilebot/harness && conda run -n env_gr00t --no-capture-output python collect_ovt.py ovt_weight_classify --episodes 100 --max-seed 400
```

4. 先跑 smoke（每個變體 5 個示範訓練 50 步，評估 2 個 episode），確認整條流程：

```bash
cd agents/tactilebot/harness && conda run -n env_gr00t --no-capture-output python sweep.py configs/ovt_weight_smoke.yaml
```

注意事項：

- 重新收集示範時，也要刪掉舊的 ckpt 目錄 `policy/ACT/act_ckpt/act-<task>/demo-<ep_num>/` 與 `policy/ACT/data/sim-<task>/`（sweep 會重用既有的）。
- 不要把 ovt sweep 與 A1 sweep 交錯執行：`link_task_settings` 會還原 symlink，ovt wrapper 會退回只用 head 相機。
- 報告的 smoke 標籤分布統計的是該資料夾內全部保留的示範，不只前 `ep_num` 筆。

5. 正式訓練與評估（3 個變體，每格 100 episodes）：

```bash
cd agents/tactilebot/harness && conda run -n env_gr00t --no-capture-output python sweep.py configs/ovt_weight.yaml
```

6. 產生報告，寫到 `var/reports/ovt_property_gate_<實驗名以 + 連接>_<日期>.md`。`gate_report_ovt.py` 已存在同名報告時會拒絕覆寫，需加 `--force`；未達目標 episode 數的組合會標「未完成」，不進入判定：

```bash
cd agents/tactilebot/harness && conda run -n env_gr00t python gate_report_ovt.py --exp ovt_weight
```

判定規則（`ovt_gate.py`，套用在 `ovt_weight_classify` 與 `ovt_roughness_classify`；`ovt_hardness_classify` 只列數字）：

- `invalid`：`vision_only` 的 95% Wilson 區間不含 0.5，代表任務對視覺不是盲的（或專家／環境有偏差），先調查，不解讀結果。
- `necessary`：`tactile` 或 `univtac` 比 `vision_only` 高 0.20 以上，且信賴區間不重疊。
- `no_evidence`：兩個觸覺變體都量到了，且都只比 `vision_only` 高不到 0.05。
- `uncertain`：其餘情況，包含缺少任何變體的結果、或有組合未完成。

粗糙度（`ovt_roughness.yaml`，任務 `ovt_roughness_classify`）與重量任務套用同一個有效性檢查與判定，緊接在重量之後執行；硬度（`ovt_hardness.yaml`，任務 `ovt_hardness_classify`）有視覺洩漏（軟硬看得出來），報告只列數字、不套用判定，**執行硬度前仍須先問使用者。** 粗糙度流程（硬度同理，把 `roughness` 換成 `hardness`）：

```bash
cd agents/tactilebot/harness && conda run -n env_gr00t python prepare_ovt.py roughness_classify   # 硬度另加 hardness_classify
```
```bash
cd agents/tactilebot/harness && conda run -n env_gr00t --no-capture-output python collect_ovt.py ovt_roughness_classify --episodes 100 --max-seed 400
```
```bash
cd agents/tactilebot/harness && conda run -n env_gr00t --no-capture-output python sweep.py configs/ovt_roughness.yaml
```
（硬度，需先經使用者同意：）
```bash
cd agents/tactilebot/harness && conda run -n env_gr00t --no-capture-output python collect_ovt.py ovt_hardness_classify --episodes 100 --max-seed 400
```
```bash
cd agents/tactilebot/harness && conda run -n env_gr00t --no-capture-output python sweep.py configs/ovt_hardness.yaml
```
```bash
cd agents/tactilebot/harness && conda run -n env_gr00t python gate_report_ovt.py --exp ovt_roughness   # 硬度另加 --exp ovt_hardness
```

這些設定檔使用的 sweep 選項：`task_camera: {<task>: all}`（用頭部＋手腕相機，寫入 `task_settings.json`）與 `data_in_place: true`（直接讀 `data/<task>/demo/`，評估前會檢查示範數量，不另外 symlink 資料）。

## 看結果

```bash
cd agents/tactilebot/harness
conda run -n env_gr00t python summarize.py --exp a1a --out ../var/a1a_summary.md
conda run -n env_gr00t python summarize.py --exp a2_45 --gate-variant univtac     # 結果表與 Gate A1 判定，寫到 var/summary_a2_45.md（可用 --out/--force 指定）
tail -f ../var/results/a1b/insert_hole/univtac/C0/eval.log
```

- 每個組合的結果：`var/results/<exp>/<task>/<variant>/<condition>/episodes.jsonl`、`eval.log`、`train.log`
- UniVTAC 自己的 log 與影片：`engines/sim/UniVTAC/eval_result/TactileBot/<task>/...`

## 單獨評估一個 checkpoint（不經 sweep）

```bash
cd engines/sim/UniVTAC && conda activate UniVTAC-isaac51
TRAIN_CONFIG=tb_univtac_head EP_NUM=50 OMNI_KIT_ACCEPT_EULA=YES DISPLAY=:0 python scripts/eval_policy.py insert_hole clean51 ../../../agents/tactilebot/var/results/a1b/_deploy/a1b_insert_hole_univtac_C0.yml --total_num 5
```

## 注意事項

- ACT 訓練需要 `IPython`，UniVTAC 的安裝腳本沒有裝。請裝 `ipython<9`（IPython 9 要求 `psutil>=7`，會和 Isaac Sim 鎖定的 `psutil==5.9.8` 衝突）：
  `conda run -n UniVTAC-isaac51 python -m pip install "ipython<9"`，之後 `pip check` 應該沒有錯誤。

- UniVTAC 會把出錯的 seed 記在 `engines/sim/UniVTAC/data/<task>/<config>/suc_map.txt`，之後不再重跑該 seed（`use_seed`）。手動重新收集資料時，如果上一次因暫時性問題（例如冷啟動 reset 逾時）失敗，先刪除該目錄再重跑。`sweep.py` 的評估用自己的 `episodes.jsonl` 控制 seed，不受影響。
- 第一次啟動環境的 reset 可能超過 `reset_time_limit`（預設 120 秒）。需要放寬時，在 task config 加 `task_overrides: {reset_time_limit: 300}`。
- 官方 `scripts/smoke_isaac51.py` 使用內部模式 `eval_test`，在這個版本會丟 `ValueError`，但結束碼仍是 0，不能用來驗收。改用：
  `python scripts/collect_data.py grasp_classify demo --max_seed 0 --config-overrides collect_settings.episode_num=1`（驗收結果：初始化 13.6 s、單一 episode 31 s、GPU 峰值 9.7 GB，4090 可同時跑兩個評估）。
- UniVTAC 會寫進自己 checkout 的檔案（未追蹤）：`./log`、`ACT_<task>_<config>.png`、`policy/ACT/SIM_TASK_CONFIGS.json`、`policy/ACT/data/`、`policy/ACT/tb_*.yml`、`data/`、`eval_result/`。

- `git worktree add` 建立的 `UniVTAC-isaac45` 不會自動抓 git-LFS 檔案，建完要執行一次 `git lfs pull`，否則機器人 USD 只是 131 位元組的指標檔，環境建立時會出現 `Could not find prim …/gelpad_left`。
- 下載後請做深度驗證，檔案大小一致不代表內容完整：`python validate_h5.py <dir>`（資料）與 `python validate_ckpt.py <file>…`（checkpoint）。`sweep.py` 在評估前會自動驗證 checkpoint。
- 4090 只有 24 GB：一個 Isaac Sim 評估約 9.8 GB、ACT 訓練約 8.8 GB，**最多同時跑 2 個 GPU 工作**；`gpu_min_free_mb` 會讓 `sweep.py` 等到有足夠記憶體再啟動。
- 長時間工作請用系統追蹤的背景任務啟動（不要用 `nohup … &`），避免結束時沒有通知；不要用 `pkill -f`／`pgrep -f` 搭配出現在自己指令列上的樣式。
- Isaac Sim 5.1 的 `clean51.yml`（render 0）是 5.1 專用的評估設定；在 5.1 用 `demo.yml`（render 60）每次 reset 要 250–360 秒，不可用。
- OpenViTac 流程產生的檔案都未追蹤：`engines/sim/UniVTAC-isaac45/envs/{weight_classify,ovt_weight_classify}.py`（其他任務同理）、`engines/sim/UniVTAC-isaac45/assets/objects/roughness_task`、`policy/ACT/task_settings.json`（`task_camera` 合併檔）。收集的資料就地放在 `engines/sim/UniVTAC-isaac45/data/<task>/demo/`（不放 `datasets/ovt/`，因為 `process_data.py` 以 `rglob('*.hdf5')` 讀這個位置）。`suc_map.txt` 會跳過失敗的 seed，所以暫時性失敗後要重新收集，先刪掉該 `data/<task>/demo/` 目錄。判定規則與有效性檢查見上面「OpenViTac 性質辨識」。

正式的 Gate A1 報告在 `var/reports/tactile_phase_a_gate_20261015.md`，由 `harness/gate_report_a2_45.py` 從結果檔產生（`summarize.py` 不會覆寫它）。

## 測試與 manifest

```bash
cd agents/tactilebot && conda run -n env_gr00t python -m pytest tests -q
cd agents/tactilebot/harness && conda run -n env_gr00t python manifest.py    # var/software_manifest.json
```
