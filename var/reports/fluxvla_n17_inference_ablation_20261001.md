# FluxVLA GR00T N1.7 — 推論端 ablation E0–E5（2026-10-01）

每組都是 100 集 clean 場景（`Isaac-Pour-Water-OpenArm-DexHand-v0`），全部在 asus-4090 上開視窗執行並錄影。
所有組別用同一個 checkpoint：`artifacts/checkpoints/fluxvla/gr00t_n17/N1_7_fluxvla_pourwater_sim0519_150k_bf16_noletterbox_0925`（Phase A，150K 步）。

## 結論

| 組別 | 設定 | 成功 / 100 | timeout | unsafe | 判讀 |
|---|---|---|---|---|---|
| E0 | 原本的設定：EMA α=0.3，濾波器**從不重設**（bug），每次執行完整 40 步 | 77 | 18 | 5 | 基準 |
| E1 | 每集開頭把濾波器**清空** | 70 | 17 | 13 | 一開始就撞倒東西的次數變多 |
| E2a | α=1.0（等於不濾波） | **54** | 31 | 15 | **明顯變差**：濾波不能拿掉 |
| E2b | α=0.3，只濾手臂（清空重設） | 66 | 18 | 16 | 沒有比 E1 好 |
| E2c | α=0.6（清空重設） | 64 | 23 | 13 | 沒有比 E1 好 |
| **E1b** | 每集開頭把濾波器**設成目前的關節姿勢**（warm start） | **80** | 11 | 9 | **最好**，現在是預設 |
| E3 | E1b + 每次只執行 20 步 | 80 | 19 | **1** | 成功率一樣，unsafe 少很多，但 timeout 變多 |
| E3 | E1b + 每次只執行 10 步 | **41** | 53 | 6 | **明顯變差** |
| E4 | E1b + denoising 8 步（原本 4 步） | 74 | 22 | 4 | 沒有改善，延遲 62 → 90 ms |
| E5 | E1b + 每次執行 20 步 + RTC guidance | 77 | 16 | 7 | 沒有改善 |

- **建議設定：E1b**。也就是 EMA α=0.3、濾所有維度、每集開頭把濾波器設成目前姿勢、每次執行完整 40 步、denoising 4 步、不開 RTC。`gr00t_infer_agent.py` 現在固定使用這組（濾波器暖啟動不再是旗標）。
- **E1b 和 E0 的差距在統計上並不顯著。** 100 集時，80% 的 95% 區間約為 [71%, 87%]，77% 約為 [68%, 84%]。真正明顯的只有兩件事：
  - 濾波器很重要：拿掉後是 54%。
  - 太常重新規劃會讓成功率大幅下降：每 10 步一次是 41%。
- **推論端的調整，最多只能讓成功率接近 80%。** 剩下的失敗主要是「右手沒有握到水瓶」，大約 5–14 集，這是觸發條件的問題，推論端改不了。另外還有最後回原位或放下水瓶時誤差太大，大約 5–8 集。

## 各項發現

1. **EMA 濾波器是必要的。**
   - 拿掉之後，timeout 從 18 增加到 31，unsafe 從 5 增加到 15。
   - N1.7 每個 chunk 之間的銜接本來就不夠平滑，濾波器剛好把這段補起來。
2. **濾波器每集開頭的重設方式，影響的是一開始會不會撞倒東西。**
   - 原本的程式從不重設濾波器。這原本是個 bug，但每集結束時手臂都會回到初始姿勢，所以「上一集最後的輸出」碰巧就等於「這一集的起始姿勢」，等於無意間做了 warm start。
   - 改成清空之後，第一個 chunk 完全沒有被平滑，手臂一開始就從初始姿勢直接跳出去。在前 125 步內撞倒杯子的次數從 4 增加到 9。
   - 把濾波器設成目前姿勢（E1b），前 125 步內的 unsafe 降到 3，同時也真正修掉了「上一集的狀態殘留到下一集」的 bug。
3. **只濾手臂、或用比較弱的濾波（α=0.6），都沒有比較好。**
   - 只濾手臂時 unsafe 是 16。手指也需要平滑，否則握取瞬間會太猛。
4. **重新規劃太頻繁會讓動作變慢。**
   - 模型每個 chunk 的開頭都是從目前姿勢慢慢加速出去，訓練資料裡每段的開頭就是這個樣子。
   - 每 10 步就重新推論一次，機器人就一直處在「剛起步」的慢速階段：成功的集數中位數從 1035 步變成 1228 步，有 31 集到最後手都沒回到原位。
   - 每 20 步一次大致是平衡點，可以減少撞倒（unsafe 只剩 1），但 timeout 會變多。
5. **denoising 從 4 步加到 8 步沒有改善**，延遲反而增加約 45%。
6. **RTC guidance 沒有改善。**
   - 跟同樣每 20 步執行一次的 E3 比，80% → 77%，在雜訊範圍內。
   - 我們的模擬是同步執行的，沒有推論延遲，所以 RTC 最主要的用處，也就是補償延遲，在這裡用不到。
   - EMA 濾波器本身也已經在平滑 chunk 之間的銜接，和 RTC 的作用有重疊。
   - 實作有經過審查，把前綴長度設成 3 步。之後換到真實機器人、推論和執行改成非同步時，值得再試一次。

## 實作了哪些東西，以及哪些沒有併入主線

**已併入主線（E1b 固定值）**

| 項目 | 位置 |
|---|---|
| 每集開頭把 `LowPassFilter`（α=0.3，全部 26 維）設成目前的關節姿勢，不再是可調參數 | `agents/evalbot/harness/gr00t_infer_agent.py`、`utils/filter.py`、`utils/joint_mapper.py` |
| 每步記錄物件姿勢、子任務狀態、雙手位置，以及每集的 `final_diag` | `utils/obj_pose_diag.py`、`utils/episode_data_saver.py` |

**只用於這次 ablation、未併入主線**

下列旗標與程式（`--filter_reset_mode`、`--filter_no_reset`、`--filter_alpha`、`--filter_dims`、`execute_steps` 的 RTC 串接、`FLUXVLA_N17_DENOISE_STEPS`、`n17_rtc.py` / `n17_rtc_serve.py`、`serve_module`、`server_env`）只用來產生上面表格中的 E0–E5 數字。因為 E1b 之外的設定都沒有改善，已從程式移除，完整的程式與 patch 保存在 `artifacts/archive/n17_ablation_code_20261012/`（git 忽略）。要重現 E0、E2–E5，需要先套回該 patch；E1b（目前的預設）不需要。

## 代表性影片（E1b，建議設定）


- 成功：[ep002](../../engines/sim/IsaacLab/output/infer_record/fluxvla_n17_E1b_warm_a030_all_clean/202610010534/success/episode_002/episode_002.mp4)、[ep003](../../engines/sim/IsaacLab/output/infer_record/fluxvla_n17_E1b_warm_a030_all_clean/202610010534/success/episode_003/episode_003.mp4)
- 右手沒握到水瓶：[ep009](../../engines/sim/IsaacLab/output/infer_record/fluxvla_n17_E1b_warm_a030_all_clean/202610010534/truncated/episode_009/episode_009.mp4)、[ep039](../../engines/sim/IsaacLab/output/infer_record/fluxvla_n17_E1b_warm_a030_all_clean/202610010534/truncated/episode_039/episode_039.mp4)
- 兩手都做完了，但最後回原位或放下水瓶沒通過判定：[ep001](../../engines/sim/IsaacLab/output/infer_record/fluxvla_n17_E1b_warm_a030_all_clean/202610010534/truncated/episode_001/episode_001.mp4)、[ep007](../../engines/sim/IsaacLab/output/infer_record/fluxvla_n17_E1b_warm_a030_all_clean/202610010534/truncated/episode_007/episode_007.mp4)
- unsafe：[ep005](../../engines/sim/IsaacLab/output/infer_record/fluxvla_n17_E1b_warm_a030_all_clean/202610010534/terminated/episode_005/episode_005.mp4)、[ep011](../../engines/sim/IsaacLab/output/infer_record/fluxvla_n17_E1b_warm_a030_all_clean/202610010534/terminated/episode_011/episode_011.mp4)
- 對照組，不濾波（E2a）的 unsafe：[ep008](../../engines/sim/IsaacLab/output/infer_record/fluxvla_n17_E2a_reset_a100_all_clean/202609302317/terminated/episode_008/episode_008.mp4)
- 對照組，每 10 步執行一次（E3）的「最後沒回原位」：[ep001](../../engines/sim/IsaacLab/output/infer_record/fluxvla_n17_E3_warm_exec10_clean/202610011017/truncated/episode_001/episode_001.mp4)

## 下一步建議

1. **以 E1b 作為 FluxVLA N1.7 的標準 eval 設定。**
2. 要再往上提升，需要處理「右手握瓶的觸發」和「最後回原位的精度」，這兩件都是資料面的問題：
   - 讓腳本示範有更多變異，例如加入軌跡雜訊再由腳本修正回來、隨機化時機、示範閒置時如何修正姿勢；
   - eval 時記錄物體位置和手的 3D 位置，才能精確知道每集是在哪一項判定上失敗。
3. RTC 等到真實機器人、推論和執行改成非同步時再評估。

## 更新（2026-10-04）：修正 env 的初始手部姿勢後，E1b 達到 90%

**問題：** `pour_water_env_cfg.py` 的 reset 姿勢沒有設定拇指 `thumb_cmc_yaw`，機器人就沿用預設值，大約 0.26–0.33。但 1000 筆訓練示範的第 0 幀全部是 1.05。也就是說，policy 一開始看到的 state 就在訓練分布之外。這是使用者分析出來的。
- 結果：100 次中有 65 次在第一個 chunk 就把右手握成拳（示範中是 0/1000）。
- 開場撞倒水瓶的 14 次，全部發生在這 65 次裡。

**修正：** 照 `pick_mug_env_cfg.py` 的做法，在 reset 姿勢補上 `L_thumb_cmc_yaw: 1.05`、`R_thumb_cmc_yaw: 1.05`。LeapHand 則維持原本的 `thumb_mcp_side` 分支。這個檔案在 IsaacLab submodule 裡。逐一比對 26 個關節後，只有這兩個在分布之外。

| 設定 | 成功 / 100 | timeout | unsafe | 第一個 chunk 右手就握拳 |
|---|---|---|---|---|
| E1b（env 修正前） | 80 | 11 | 9 | 約 65% |
| **E1b（env 修正後）** | **90** | 10 | **0** | **0** |

修正後 90% 的 95% Wilson 區間約為 [83%, 95%]。

**剩下的 10 次失敗**，從這次新增的物體位姿紀錄可以直接看出來，全部是同一種情況：
- 左手在正常的時間點（第 111–133 步）閉合，但杯子沒有被握穩。
- 子任務 `mug_grasped` 從頭到尾都沒成立。過程中杯子被推動了 8–20 cm、被抬起 2–6 cm，但最後滑掉了。
- 之後模型沒有重新抓取的行為，一直卡到 timeout。
- 這跟杯子的初始位置或角度無關（AUC 0.42–0.57）。

所以這比較像接觸、握取本身的隨機性，再加上示範資料裡從來沒有「重新抓取」的例子。

**另外兩點：**
- 成功時，手離初始位置的距離中位數是 4.9 cm，而判定門檻是 5 cm。這個判定本身就很嚴格：只要手一進到 5 cm 內就算成功並結束。
- 修正前的所有 eval 都是在拇指沒設定的 env 上跑的，包括 Isaac-GR00T baseline 的 59%、FluxVLA N1.7 的 72–80%，以及 DiT4DiT 的所有結果。同一組實驗之間的相對比較仍然公平，但絕對數字都需要在修正後的 env 上重跑才能採用。

**新的 eval 記錄：** 每一步現在會寫入 `obs.mug_pose`、`obs.bottle_pose`、`obs.mug_mat_pose`、`obs.hand_pos_left` 和 `obs.hand_pos_right`，以及 `obs.subtask.*`（`mug_grasped`、`mug_placed`、`bottle_grasped`、`pouring`）。每集的 meta 也新增了 `final_diag`（各成功條件最後的距離與判定）和 `first_step_diag`。

影片：
- 成功：[ep001](../../engines/sim/IsaacLab/output/infer_record/fluxvla_n17_E1b_envfix_full_clean/202610041912/success/episode_001/episode_001.mp4)
- 握杯打滑：[ep023](../../engines/sim/IsaacLab/output/infer_record/fluxvla_n17_E1b_envfix_full_clean/202610041912/truncated/episode_023/episode_023.mp4)、[ep064](../../engines/sim/IsaacLab/output/infer_record/fluxvla_n17_E1b_envfix_full_clean/202610041912/truncated/episode_064/episode_064.mp4)

### Isaac-GR00T baseline 在修正後的 env 上重跑（2026-10-05）

| 模型（同一個修正後的 env、同樣的 eval 設定：EMA α=0.3、每集開頭用目前姿勢暖啟動、每個 chunk 執行 40 步） | 成功 / 100 | 95% Wilson | timeout | unsafe |
|---|---|---|---|---|
| Isaac-GR00T N1.7 baseline（`checkpoint-150000`） | 85 | [76.7%, 90.7%] | 14 | 1 |
| FluxVLA GR00T N1.7（E1b） | **90** | [82.6%, 94.5%] | 10 | 0 |

- **Gate A：PASS。** 兩個區間重疊，FluxVLA 的框架可以重現 Isaac-GR00T 的效果；兩者差 5 個百分點，不顯著。
- **env 修正對兩個模型都是主要改善：** Isaac-GR00T 從 59% 升到 85%，FluxVLA 從 77–80% 升到 90%。修正前兩者看起來差了 13–18 個百分點，大多是被 env 的問題放大的。
- **剩下的失敗，兩個模型都一樣：** 杯子沒握穩、滑掉後不會重新抓取。Isaac-GR00T 有 14 次，FluxVLA 有 10 次。
- 兩者的 checkpoint 都訓練 150K 步、global batch 32，用同一份資料。
- baseline 的影片：[成功 ep001](../../engines/sim/IsaacLab/output/infer_record/n17_sim0519_envfix_clean/202610051954/success/episode_001/episode_001.mp4)、[杯子滑掉 ep002](../../engines/sim/IsaacLab/output/infer_record/n17_sim0519_envfix_clean/202610051954/truncated/episode_002/episode_002.mp4)

## 重跑指令

E1b（建議設定），100 集：
```bash
cd /home/asus/Gits/IsaacLab-GR00T && ~/miniforge3/envs/env_isaaclab/bin/python agents/evalbot/harness/run_eval.py --config agents/evalbot/var/eval/intermediate/fluxvla_n17_E1b.yaml --target 100
```

整理各組的成功率和 Wilson 區間：
```bash
cd /home/asus/Gits/IsaacLab-GR00T/agents/evalbot/harness && ~/miniforge3/envs/env_isaaclab/bin/python analysis/wilson_table.py --n-expected 100 "E0:clean:../var/eval/logs/fluxvla_n17_E0_clean_combined_episodes.log" "E1b:clean:../var/eval/logs/fluxvla_n17_E1b_warm_a030_all_clean_combined_episodes.log" "E3-20:clean:../var/eval/logs/fluxvla_n17_E3_warm_exec20_clean_combined_episodes.log" "E5-RTC:clean:../var/eval/logs/fluxvla_n17_E5_warm_exec20_rtc_clean_combined_episodes.log"
```

各組的 eval YAML 和 backend JSON 都放在 `agents/evalbot/var/eval/intermediate/`（`fluxvla_n17_E*.yaml`、`fluxvla_n17_exec*_clean.json`）；這個目錄被 git ignore，不會進版控。
