# b2d — Bench2Dex 官方 pipeline 重現（任務 `06_fruit_bowl_loading`）

目標：不改官方 architecture，照官方流程完整重現 sim → replay → RGB+tactile → HDF5 → homing 截斷 → GR00T N1.5 Tactile Cross 訓練 → checkpoint → 閉環評估，並以 G1–G7 逐關留證據。

- 官方 repo：`engines/sim/b2d/Bench2Dex`，鎖定 commit `fd90dcc625b66c2e535a8b25bcf75bc81c7b080d`
- 機器人：`multi_ur5_rh56dfx_with_flange`（全 36 DOF、active 24 DOF、10 個指尖 tactile site、6 台相機）
- base model：`nvidia/GR00T-N1.5-3B`（snapshot `869830fc749c35f34771aa5209f923ac57e4564e`）。**不要**用 `setup_env.sh` 預設的 WaveHand 模型，`b2d_fetch.py` 會拒絕它。
- 設計／計畫／ledger：`docs/superpowers/{specs,plans}/2026-10-18-bench2dex-reproduction*`、`.superpowers/sdd/2026-10-18-bench2dex-reproduction/progress.md`
- 最終報告：`var/reports/bench2dex_reproduction_20261020.md`

## 目錄

| 路徑 | 內容 |
|---|---|
| `harness/b2d_manifest.py` | 記錄版本與環境（commit、依賴版本、GPU）→ `var/b2d_manifest.json` |
| `harness/b2d_fetch.py` | 下載 assets／base／teleop／官方 checkpoint，含完整性檢查與 429 退避 |
| `harness/b2d_audit.py` | 稽核 HDF5（schema、時間對齊、homing 標記、跨 episode 一致性） |
| `harness/b2d_tactile.py`、`g3_run.py` | tactile 數值／視覺檢查（G3），與官方 replay 逐值比對 |
| `harness/g5_*.py` | G5：loader smoke、base 載入、checkpoint 契約、梯度檢查 |
| `harness/g6_tactile_ablation.py` | G6：真實 tactile 與全零 tactile 的 action 差異 |
| `harness/remote/0*.sh`、`pg` | Pegasus（H100）上的環境、資料、smoke、梯度檢查、正式訓練、對照組訓練 |
| `patches/` | 對官方 clone 的本機化修改（0001、0002），各附 8 項說明 `.md` |
| `tests/` | 108 個單元測試（`pytest agents/tactilebot/b2d/tests`） |
| `var/` | 各 gate 的證據（log、報告、圖） |

## 環境

| 用途 | 位置 |
|---|---|
| 4090：Isaac Sim／Isaac Lab 客戶端 | conda `env_b2d`（Isaac Sim 5.1.0、Isaac Lab `engines/sim/b2d/IsaacLab`、torch 2.7.0+cu128） |
| 4090：GR00T 推論 server／離線檢查 | conda `b2d_gr00t`（python 3.10） |
| Pegasus：訓練 | `/data/VLA/tingying/b2d/venv_b2d_gr00t`（uv、python 3.10，無 conda） |
| 資料 | `datasets/bench2dex/`（teleop 100 episodes、assets 19 GB）；官方 clone 內以 symlink 指到 `engines/sim/b2d/` |

Pegasus 一律走 SSH SOCKS5 通道，不是路由或 Wi-Fi：先開 `~/bin/oa-proxy`，再 `source agents/tools/common/pegasus_env.sh`；`harness/pg` 是包好的 `pegasus.py`。細節見 `agents/tools/common/README.md` 的 “Reaching Pegasus”。Pegasus 是共用的 2×H100：先用 `nvidia-smi` 確認要用的那張是空的。

## 各 gate 的指令與證據

所有指令的工作目錄是 repo 根目錄；`PY=/home/asus/miniforge3/envs/b2d_gr00t/bin/python`。

**G0 版本記錄**

```bash
$PY agents/tactilebot/b2d/harness/b2d_manifest.py --conda-env env_b2d --out agents/tactilebot/b2d/var/b2d_manifest.json
```

**取得資料與模型**

```bash
HF_HUB_DISABLE_XET=1 $PY agents/tactilebot/b2d/harness/b2d_fetch.py --what assets --dest datasets/bench2dex/dex2bench_dataset --workers 3
HF_HUB_DISABLE_XET=1 $PY agents/tactilebot/b2d/harness/b2d_fetch.py --what teleop --task 06 --dest datasets/bench2dex/teleopdata --workers 3
HF_HUB_DISABLE_XET=1 $PY agents/tactilebot/b2d/harness/b2d_fetch.py --what base --dest engines/sim/b2d/.cache/GR00T-N1.5-3B
```

HF 對 assets 有「5 分鐘 5000 次請求」限制，worker 用 3 以下。

**G1 官方 sim 能起來**：證據 `var/g1/`。`main.py` 沒有 robot 參數（寫死 `multi_ur5_wuji_with_flange`），只驗證場景／assets／物理；官方機器人用官方 `replay.py` 的 replay-only 模式驗證：

```bash
cd engines/sim/b2d/Bench2Dex && DISPLAY=:0 OMNI_KIT_ACCEPT_EULA=YES /home/asus/miniforge3/envs/env_b2d/bin/python replay.py --hdf5 <origin-generalization/episode_000000.hdf5> --output <out> --restore-generalization
```

**G2 官方 replay 產生 RGB＋tactile**：證據 `var/g2/replay.log`。用官方 `tools/replay/batch_replay.py`，`--origin-dir` 指向「只放一個 episode symlink 的資料夾」就能只重播一個 episode：

```bash
cd engines/sim/b2d/Bench2Dex && DISPLAY=:0 OMNI_KIT_ACCEPT_EULA=YES /home/asus/miniforge3/envs/env_b2d/bin/python tools/replay/batch_replay.py --origin-dir <one-episode-dir> --replay-dir <out> --enable-rgb --enable-tactile --gui
```

**G3 tactile 合理性**（我們的 replay 與官方 replay 逐值比對）：證據 `var/g3/`（`g3_report.json`、heatmaps、strips）。

```bash
$PY agents/tactilebot/b2d/harness/g3_run.py --ours <our/episode_000000.hdf5> --ref <official/episode_000000.hdf5> --out agents/tactilebot/b2d/var/g3
```

**G4 HDF5 稽核與 homing 截斷**：證據 `var/g4/homing.md`。

```bash
$PY agents/tactilebot/b2d/harness/b2d_audit.py <replay-generalization 資料夾>
```

**G5 訓練**：先 Pegasus 環境（`remote/01…03`、`04_patch_and_test.sh`），再 smoke、梯度檢查，最後正式訓練。啟動方式一律用 `launch_detached.sh`（不依賴 websocket 連線）：

```bash
agents/tactilebot/b2d/harness/pg run 'bash /data/VLA/tingying/b2d/harness/remote/launch_detached.sh formal /data/VLA/tingying/b2d/harness/remote/07_train_formal.sh 1'
```

`07_train_formal.sh` 只傳 `--gpu`，其餘全部用官方 `train.sh 06` 預設（lr 1e-4、20000 步、global batch 64、save 1000、workers 12、seed 42、tactile 預設 post_dit／grid 2／dropout 0.3）。官方配方在 24 GB 的 4090 會在 optimizer step OOM，需要 H100；batch 64 在一張 H100 上實測 73 GB、約 1.9 s/step。證據：`var/g5/`（loader smoke、base 載入、梯度檢查、checkpoint 契約）。

**G6 在線 tactile 真的進到 policy**（在 4090 上跑，不佔訓練的 GPU）：

```bash
cd engines/sim/b2d/Bench2Dex && CUDA_VISIBLE_DEVICES=0 HF_HUB_OFFLINE=1 PYTHONPATH=$PWD/policy/GR00T_n15_Tactile_Cross/src:$PWD $PY /home/asus/Gits/IsaacLab-GR00T/agents/tactilebot/b2d/harness/g6_tactile_ablation.py --ckpt <ckpt 根目錄> --hdf5 <episode.hdf5> --b2d-root $PWD --out <result.json> --frames 8
```

checkpoint 根目錄需要 `config.json`、`model-*.safetensors`、`model.safetensors.index.json`、`experiment_cfg/metadata.json`。

**G7 閉環評估**（4090、視窗模式）：官方 `eval_double_env.sh` 預期名為 `GR00T_n15`／`dex2bench` 的 conda 環境；不改官方檔，改用 `USE_UV=true` 加 wrapper 目錄（`engines/sim/b2d/.cache/eval_wrap/{gr00t,dex2bench}/bin/{activate,python}`，指向 `b2d_gr00t`／`env_b2d`）：

```bash
W=$PWD/engines/sim/b2d/.cache/eval_wrap
cd engines/sim/b2d/Bench2Dex
export DISPLAY=:0 USE_UV=true GR00T_VENV=$W/gr00t DEX2BENCH_VENV=$W/dex2bench HF_HUB_OFFLINE=1 OMNI_KIT_ACCEPT_EULA=YES ACCEPT_EULA=Y
bash policy/GR00T_n15_Tactile_Cross/eval_double_env.sh 06 none --model_path <tactile ckpt> --robot_key multi_ur5_rh56dfx_with_flange --num-episodes 50 --cuda 0
bash policy/GR00T_n15/eval_double_env.sh 06 none --model_path <baseline 或對照組 ckpt> --robot_key multi_ur5_rh56dfx_with_flange --num-episodes 50 --cuda 0
```

六組評估（官方公開 baseline、同配方 non-tactile 對照組 seed 42／43、tactile 模型 seed 42／43、tactile 歸零）的 episode seed 都是 `100600000..100600049`，結果在各自的 `per_episode.jsonl`。實測：官方 baseline 36/50＝72.0%、對照組 72.0%（seed 42）與 84.0%（seed 43）、tactile 46.0%（seed 42）與 68.0%（seed 43）。tactile 兩個 seed 都低於對照組兩個 seed，但同一配方換 seed 就差 12–22 個百分點，每種只有 2 個 seed，無法確認退步是系統性的。tactile seed 42 在評估時把 tactile 輸入換成零（評估指令前加 `GR00T_TACTILE_ABLATION=zero`，patch 0003）得 25/50＝50.0%，與真實輸入無差別（p＝0.77）。詳見 `var/reports/bench2dex_reproduction_20261020.md`。對照組訓練用 `remote/08_train_control.sh`（官方 `policy/GR00T_n15/train.sh 06`，patch 0002）；第二個 seed 用 `remote/09_train_seed.sh <tactile|control> <gpu> <seed>`。每個 episode 約 2–3 分鐘，GPU 約 14 GB。`OMNI_KIT_ACCEPT_EULA` 用來略過 Omniverse 的互動式 EULA 提示（沒有它客戶端會卡在提示後失敗）。統計用 Wilson 95% 區間；兩邊配對比較用 McNemar 精確檢定。

## 已知坑（都已驗證過）

- 官方 tactile `distance_along_normal_m` 是「凹陷深度」，0 表示沒接觸（上限 `d_max=0.015`），**不是**「飽和＝沒接觸」。
- `HDF5 robot/joint_names` 與 `active_dof_maps.yml` 的順序不同（runtime 順序 vs URDF 順序）。訓練（`get_active_dof_info_for_hdf5`）與評估（`run_policy.py` 以 runtime 順序重新索引）一致；只有把 36 維 qpos 直接丟給 `deploy_policy.py` 才會踩到 URDF 順序。
- 官方公開的 non-tactile `gr00t_n15` checkpoint **沒有** `experiment_cfg/metadata.json`（正規化統計）。我們用同任務資料算的補上，標記於 `.b2d_added_metadata`。
- `pegasus.py get` 拉 4–5 GB 的大檔會卡住（沒有任何位元組落地）。改成伺服器端 `split -b 200M -d -a 2`，逐塊 `get`，再 `cat`，並用 safetensors 標頭檢查大小。
- `flash_attn` 不在官方 `[base]` extra 內，需另外裝對應的 prebuilt wheel；isaacsim 會先裝 cu126 的 torch，需要 force-reinstall cu128 並重新釘住 Pillow／typing_extensions 等。
- 官方評估腳本結尾會把多 channel 結果寫到作者的 `/inspire/...` 路徑，只在 `all`／多 channel 時才會碰到（`|| true`），我們只跑單一 channel。

## 對官方 clone 的修改

只有路徑與環境，沒有改 architecture。每個 patch 都有 8 項說明：

| patch | 檔案 | 內容 |
|---|---|---|
| `0001-local-paths` | `policy/GR00T_n15_Tactile_Cross/{deploy_policy.yml,train.sh}` | base model 路徑、conda／venv 啟動 |
| `0002-local-paths-gr00t-n15` | `policy/GR00T_n15/{deploy_policy.yml,train.sh}` | 同上，用於非 tactile 對照組 |
| `0003-eval-tactile-zero-ablation` | `policy/GR00T_n15_Tactile_Cross/deploy_policy.py` | 評估端 tactile 歸零開關 `GR00T_TACTILE_ABLATION=zero`（預設關閉，只影響評估） |

Pegasus 上套用同樣 patch，`base_model_path` 另用 `sed` 改成 Pegasus 路徑。

## ACT／ACT-Tactile 與第二個任務（34）（2026-10-22／27）

最終結果與解讀在 `var/reports/bench2dex_reproduction_20261020.md` 與互動式報告（觸覺研發總報告，第二版）。結論（使用者決定結案）：**官方預設 tactile 配方在任務 06 與 34 都沒有優勢**（任務 34：對照組 34/150 對 tactile 17/150）。

| 用途 | 腳本 |
|---|---|
| Pegasus：ACT／ACT-Tactile 訓練佇列（任意任務） | `harness/remote/16_train_queue_task.sh <gpu> <task_dir> <robot_key> <state_dim> act:<seed> acttac:<seed> …`（任務 34 的 RH5DG2：`state_dim` 38） |
| Pegasus：GR00T 訓練（任意任務、任意 seed） | `harness/remote/19_train_gr00t_task.sh <tactile|control> <gpu> <task_num> <seed>`；佇列 `20_gr00t_queue.sh` |
| Pegasus：產生缺少的 `metadata.json`（30 步非 tactile 小訓練） | `harness/remote/18_smoke_task_control.sh <gpu> <task_num>` |
| Pegasus：tactile 版冒煙 | `harness/remote/21_smoke_tactile_task.sh <gpu> <task_num>` |
| 下載 GR00T checkpoint（200 MB 分段、逐檔 sha256、通過才刪遠端） | `harness/dl_gr00t_ckpt.sh <遠端相對路徑> <本機目錄>` |
| 任務 34 自動管線（等訓練 → 下載核對清理 → 4090 評估，用 `/tmp/b2d_eval.lock` 排隊） | `var/g7/pipeline_t34_gr00t.sh <tactile|control> <seed>`、`var/act/pipeline_t34_act.sh`、`var/act/run_act_eval_chunks.sh` |

已知坑：`pg get` 遇到同大小的既有目的地會略過（分段下載必須每段用獨立暫存檔）；官方 ACT-Tactile 有語法錯誤（patch 0004）；ACT 的 `matplotlib` 需要 `harness/shims/IPython`（含 `version_info`）；我們訓練的 ACT 原因不明地低於官方 checkpoint。
