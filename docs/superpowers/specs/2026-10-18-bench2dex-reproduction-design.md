# Bench2Dex 官方 pipeline 完整重現（G1–G7）— 設計 spec

- 日期：2026-10-18
- 分支：`feature/tactile`
- 前置：研究評估報告 `var/reports/tactile_sim_research_plan_20261011.html`（Phase B 的 ⑧ Bench2Dex）、Phase A 的 harness 慣例（`agents/tactilebot/`）
- 範圍：**只重現 Bench2Dex 官方 pipeline**，單一任務 `06_fruit_bowl_loading`（機器人 `multi_ur5_rh56dfx_with_flange`）。
- 後續（不在本 spec）：換成 OpenArm + LinkerHand O6、port 到 GR00T N1.7。只有 G1–G7 全部通過後才開始。

## 1. 目標與成功標準

重現下列整條管線，並確認每一段都正確：

```
官方 teleoperation trajectory → 官方 scene reset → deterministic replay
 → RGB + 模擬觸覺（TacMap／raw depth）→ HDF5 dataset → homing 截斷
 → GR00T N1.5 HDF5-native loader → RGB + state + language + tactile tensor
 → TactileTokenEncoder → Tactile Cross Attention → N1.5 ActionHead（flow matching loss）
 → checkpoint → 模擬閉環 rollout → 任務成功率
```

目的：之後換機器人或 port 到 N1.7 時，能判斷問題出在觸覺產生、資料契約、embodiment 或 policy 整合哪一層。

「命令跑完」不算成功。必須依序通過 §4 的 G1–G7。

## 2. 已確定的決策

- 基準 commit：`fd90dcc625b66c2e535a8b25bcf75bc81c7b080d`（2026-09-24，`fix(metrics): correct task 09 cleaner upright axis`）。
- 任務：`06_fruit_bowl_loading`（README 範例任務，資料量最小，官方提供 origin 與 replay，也有官方非觸覺 `gr00t_n15` checkpoint 可對照）。
- 版本：Isaac Sim 5.1.0、Isaac Lab v2.3.2、Python 3.11、torch 2.7.0+cu128、numpy 1.26.4。
- 算力分配：G1–G4 在 asus-4090；G5 起在 Pegasus H100；G7 在 H100 上先做 Isaac Sim 渲染測試。
- **原則：盡可能不修改 Bench2Dex 官方架構，只修本機路徑、環境與重現必需的問題。**
- 依據優先序：Bench2Dex 官方 GitHub → 論文與專案頁 → `policy/GR00T_n15_Tactile_Cross/` 實際 source → NVIDIA 官方 Isaac-GR00T source → 實際 HDF5 結構。不以概念猜測。
- 第一版 tactile head 用官方現行 default：`tactile_fusion_stage=post_dit`、`tactile_grid_size=2`、`tactile_dropout_prob=0.3`；不加 auxiliary loss（不加 tactile reconstruction、contact prediction）。pre-DiT 與 post-DiT 的消融是之後的事。
- 目前不做：OpenArm+O6、N1.7、改 tactile 架構、改 action representation 或 horizon、重構 data pipeline、改用其他觸覺模擬器。

## 3. 元件與位置

```
engines/sim/b2d/                                   # Bench2Dex 官方 repo 期待的 root_path
├── Bench2Dex/                  # git clone，鎖 fd90dcc，不修改原始碼（見 §6 patch 規則）
├── dex2bench_dataset/ → datasets/bench2dex/dex2bench_dataset   # 資產 19.7 GB
├── teleopdata/        → datasets/bench2dex/teleopdata          # 只下載 06 的 origin 與 replay（約 25 GB）
├── policy_ckpt/       → datasets/bench2dex/policy_ckpt         # 訓練輸出；另放官方 06 的 gr00t_n15 對照 checkpoint
└── .cache/huggingface/          # nvidia/GR00T-N1.5-3B
agents/tactilebot/b2d/           # 我們的控制面（仿照 Phase A）
  README.md                      # 每個 Gate 可直接複製的指令
  harness/                       # 版本記錄、下載驗證、HDF5 audit、tactile 檢查、alignment 檢查、smoke 檢查
  patches/                       # 對官方 source 的 patch 檔，每個附說明
  tests/                         # pytest，對 audit 與檢查函式的純邏輯
  var/                           # logs、結果、heatmap，不進 git
workspace.yaml                    # 新增 b2d: engines/sim/b2d、b2dbot: agents/tactilebot/b2d
```

- 官方腳本以 `../teleopdata`、`../policy_ckpt`、`../.cache` 相對於 `Bench2Dex/` 的路徑找資料，所以必須保留上述兄弟目錄結構；大型資料用 symlink 指向 `datasets/bench2dex/`。
- 官方 README 的 conda 環境名稱 `env_isaaclab` 與我們現有的同名，所以我們建 `env_b2d`，不修改現有環境。
- 官方 `train.sh` 開頭 `source ../miniconda3/bin/activate groot` 是作者機器路徑，需用 patch 改為我們的環境啟動方式。

## 4. Gates（依序，不能跳；任何一個失敗就停止並回報證據）

### Phase 0：鎖定版本

記錄到 `agents/tactilebot/b2d/var/b2d_manifest.json`：Bench2Dex commit、branch、`git status`、Python、Isaac Sim、Isaac Lab、PyTorch、CUDA、GPU。之後所有重現與 OpenArm+O6 的調整都以這個 commit 為基準。

### G1 — 官方模擬環境（4090；不 train、不改 tactile、不改 robot）

測試：官方資產 + 官方 robot embodiment + 官方 task（06）。檢查 robot joint 名稱與順序、物件 pose、camera、physics、scene YAML、asset 路徑。

Pass：能 load scene、reset、載入 robot 與被操作物件、初始化相機、跑 physics；沒有 missing asset、joint mismatch 或 simulation crash。

### G2 — 官方 trajectory replay（4090）

不重新 teleoperate。直接使用官方 origin demonstration，依官方 `tools/replay/batch_replay.py` 流程。第一輪只做 **1 個任務 × 1 個 episode**，參數依官方 source 決定（含 `--enable-rgb --enable-tactile`，不啟用 `--enable-depth`）。

Pass：官方 trajectory 可合理 replay，輸出 replay HDF5；並與官方已 replay 好的同一個 episode 對照（episode 長度、`qpos` 與 `action` shape、觸覺 site 數量與 shape、時間步對應）。

### G3 — 觸覺正確性（4090）

主要檢查 `robot/tactile/tacmap`、`distance_along_normal_m`、`contact_mask`，重點是 `distance_along_normal_m`（GR00T Tactile Cross 使用 raw depth，不是量化後的 uint8 TacMap）。取五種 frame：完全沒有接觸、剛接觸、穩定抓取、接觸區域增大、釋放。

Pass：無接觸時接近零；開始接觸出現局部 patch；抓取增強時區域合理改變；釋放後消失；並確認不存在法線方向反了、sensor map 左右顛倒、site 綁錯手指、物體移動後觸覺沒有更新、raycast 打到錯的 geometry。輸出數個 frame 的 heatmap 目視檢查；並與官方 replay 檔同一 frame 的數值範圍比對。

### G4 — 資料集契約（4090）

HDF5 audit 腳本檢查：episode 長度、`robot_key`、`qpos`／`action` shape、RGB frame 數、tactile `site_names`（存在、唯一、順序固定）、site 數、`distance_along_normal_m`／`contact_mask`／TacMap 的 shape 與 dtype（`distance_along_normal_m` 必須是浮點）、所有 sensor 的 H×W 一致、`d_max`、`resolution_step`。

時間對齊：`len(state)`、`len(action)`、`len(RGB)`、`len(tactile)` 一致，且 tactile 接觸事件與影片中手指碰到物體同時發生（不只看 shape）。

`meta/homing_start_sim_step`：每個 episode 都存在且合法；記錄截斷前後的長度；訓練資料不得包含任務完成後的回家軌跡。

### G5 — 訓練（H100）

順序：

1. 建立 GR00T N1.5 Tactile Cross 環境；取得 `nvidia/GR00T-N1.5-3B`；修改 `deploy_policy.yml` 第 21 行 `base_model_path`；確認 path、`config.json`、權重存在且 `from_pretrained` 成功；訓練開始時記錄 `base_model_path`、載入的 config、model type、checkpoint path。**不使用 `setup_env.sh` 預設下載的 WaveHand 衍生版作為正式 base。**
2. 跑 tactile 單元測試：`test_tactile_io.py`、`test_tactile_checkpoint_contract.py`、`test_cross_integration_wiring.py`、`test_tactile_training_defaults.py`（全部 PASS 才往下）。
3. 驗證 tactile preprocessing：`clip(depth, 0, d_max) / d_max`，`d_max ≈ 0.015 m`，單 frame `[N,1,H,W]`、batch `[B,N,1,H,W]`；print／assert dtype、shape、min、max、site 順序。
4. DataLoader 單批 smoke：印出 images、state、action、language、tactile；檢查相機數、影像 shape、state／action 維度、action horizon、tactile site 數與範圍。
5. 20–100 步訓練 smoke：loss 有限、無 NaN、GPU 記憶體、tactile encoder 與 cross-attention 有梯度、checkpoint 可存。
6. checkpoint reload：重新啟動 process 後載入；tactile config 被保存（`use_tactile`、`tactile_num_sites`、`tactile_site_names`、`tactile_native_height/width`、`tactile_depth_key`、`tactile_depth_unit`、`tactile_d_max_m`、`tactile_resolution_step`、`tactile_fusion_stage`、`tactile_grid_size`、`tactile_dropout_prob`）；dataset 的 tactile schema 與 checkpoint 的 schema 一致。
7. 正式訓練：官方 `train.sh 06`，預設 lr 1e-4、20,000 步、global batch 64、save 1,000 步、workers 12、seed 42、camera `4cam`。除非必要，不同時修改大量超參數。

Pass：tactile branch 有梯度、loss 有限、checkpoint 可存可重新載入。

### G6 — 推論（H100）

確認線上流程：模擬 → 線上 tactile capture → `distance_along_normal_m` → normalization → `[N,1,H,W]` → model。不能出現訓練有 tactile、推論沒有。

Pass：online tactile 真的進入 policy（以可觀察的證據確認，例如 policy 輸入的 tactile tensor 的統計，以及把 tactile 換成零之後輸出動作確實改變）。

### G7 — 模擬閉環（H100）

先做 Isaac Sim 5.1 在 H100 上的渲染測試（H100 沒有 RT core，官方不支援；Phase A 已驗證 GR00T 相機評估可行，但觸覺與官方場景還沒測過）。通過後，用 `eval.sh` 以我們訓練的 checkpoint 跑官方 task rollout（官方設定：denoising_steps 4、action_horizon 16、execution_horizon 4、camera 4cam、tactile 240×240）。評估必須同時傳 RGB、state、language、tactile。

Pass：finetuned checkpoint 能在官方 Bench2Dex task 06 中完成 rollout，並報告成功率與 Wilson 95% CI。對照基準：官方非觸覺 `gr00t_n15` checkpoint 在同一任務、同一評估協定下的成功率（官方沒有提供 06 的 Tactile Cross checkpoint）。

## 5. H100 工作流程（Pegasus）

Pegasus 沒有 SSH，只能透過 `agents/tools/common/pegasus.py`（Jupyter HTTP／WebSocket 通道，密碼不進 repo）。G5 以前先驗證：

1. 大檔案怎麼傳（replay 資料約 17 GB、`nvidia/GR00T-N1.5-3B` 約 7.6 GB）；如果通道太慢，備案是只傳訓練用的資料子集，或在 Pegasus 上直接從 HF 下載（先確認它能連外）。
2. 在 Pegasus 建立 GR00T N1.5 Tactile Cross 的訓練環境。
3. G7 的渲染測試與 Isaac Sim 5.1 環境（現有 `env_isaaclab` 是 Isaac Sim 5.1.0，但 Bench2Dex 需要的套件要另外確認）。

## 6. 改動官方 source 的規則

任何改動（路徑、環境、重現必需問題）先寫成 patch 檔，放在 `agents/tactilebot/b2d/patches/`，並附一段說明，包含：原本 code 在做什麼 → 現在的問題 → 要改的檔案與函式 → 為什麼 → input／output shape → 是否改變官方 architecture → 是否影響 checkpoint 相容 → 訓練與推論是否都需要同步修改。預設答案是「不改變 architecture、不影響 checkpoint 相容」；任何一項不是這個答案時，先停下來問使用者。

## 7. 資料與磁碟

- 資產 19.7 GB；06 的 origin 約 7.5 GB、replay 約 17 GB；基準模型 7.6 GB；官方 06 的 `gr00t_n15` 對照 checkpoint 7.6 GB；合計約 60 GB。目前 4090 剩 462 GB。
- 下載前檢查剩餘空間，低於 100 GB 時停止並回報。下載必須深度驗證（HDF5 與 safetensors 逐檔開啟），檔案大小一致不代表完整（Phase A 在 insert_tube 資料上遇過）。

## 8. 執行規範

- 長時間工作只用追蹤的背景任務啟動，啟動後驗證確實在跑；不用 `nohup &`；不用 `pkill -f`／`pgrep -f` 搭配出現在自己指令列上的樣式。
- 模擬評估在 asus-4090 上開視窗（`DISPLAY=:0`）；H100 上以 headless 執行。
- 一次最多 2 個 GPU 工作（4090）。
- 串接多個步驟的腳本必須在任何警告或非零結束碼時停止，不能自動往下（OpenViTac 硬度的教訓）。
- 每個 Gate 記錄證據（指令、輸出、檔案路徑），失敗時保留完整 log，回報錯誤證據，不用猜測式的反覆重試。

## 9. 測試

- `pytest agents/tactilebot/b2d/tests`：HDF5 audit（schema、site 唯一與順序、dtype、對齊、`homing_start_sim_step` 合法性、截斷前後長度）、tactile 檢查（無接觸近零、接觸出現局部區塊、釋放後消失的判定函式）、版本記錄、下載驗證。
- 整合驗證即 G1–G7 本身。

## 10. 交付物

1. `b2d_manifest.json` 與每個 Gate 的證據。
2. `agents/tactilebot/b2d/`：harness、patches（含說明）、tests、README（每個 Gate 可直接複製的指令）。
3. `var/reports/bench2dex_reproduction_<日期>.md`：G1–G7 結果、所有 patch、官方 checkpoint 與我們 checkpoint 的對照數字，以及之後 OpenArm+O6 調整時要比對的參考值。

## 11. 時程與資源

| 步驟 | 估計 | 機器 |
|---|---|---|
| Phase 0 與環境（`env_b2d`、下載資產與資料） | 約 1 天（下載為主） | 4090 |
| G1–G4 | 約 1–2 天 | 4090 |
| H100 通道驗證與 GR00T 環境 | 約 1 天 | Pegasus |
| G5（smoke 加正式訓練 20k 步） | 約 1–2 天 | H100 |
| G6–G7 | 約 1 天 | H100 |

風險：官方 source 假設作者的目錄與環境（需 patch）、Pegasus 大檔案傳輸、H100 上 Isaac Sim 觸覺渲染未驗證、官方沒有 06 的 Tactile Cross checkpoint 可直接比對。
