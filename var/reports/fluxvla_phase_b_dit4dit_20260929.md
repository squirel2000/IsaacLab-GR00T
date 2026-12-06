# FluxVLA Phase B — DiT4DiT on OpenArm + LinkerHand O6 pour-water (2026-09-29)

## 結論

| Arm | Tier | Success | SR | 95% Wilson CI |
|---|---|---|---|---|
| Isaac-GR00T N1.7 baseline（150K） | clean | 59/100 | 59.0% | [49.2%, 68.1%] |
| FluxVLA GR00T N1.7（Phase A，150K） | clean | 72/100 | **72.0%** | [62.5%, 79.9%] |
| FluxVLA DiT4DiT v1（40K，150K 排程） | clean | 0/100 | 0.0% | [0.0%, 3.7%] |
| FluxVLA DiT4DiT v2（20K，20K 排程） | clean | 14/100 | 14.0% | [8.5%, 22.1%] |
| FluxVLA DiT4DiT v2（28K，接續 20K→30K） | clean | 19/100 | **19.0%** | [12.5%, 27.8%] |

- **結論：DiT4DiT 目前不適合取代 GR00T N1.7。**
  - v2 最好的 28K，95% 區間上限是 27.8%，和兩個 N1.7 的區間完全不重疊，所以 N1.7 明顯較好。
  - 在這份腳本產生的單一任務資料上，GR00T N1.7 仍是最好的選擇，建議繼續以 FluxVLA GR00T N1.7 為主。
- **v1 → v2 的進步是真的：** 從 0% 提升到 14%。但 v2 同時改了三件事（學習率退火、影像增強、state dropout），這次實驗無法分辨哪一項貢獻最大，細節見「v2 改善的原因」。
- **接續訓練 20K → 30K（GPU1）：** 重新拉高學習率的 22K–26K 都是 0/10，退火到底的 28K 是 4/10（100 集 19/100）、30K 是 3/10。28K 比 20K 的 14% 高，但**不顯著**（p = 0.34）；右手握瓶 57→67、右手放開 36→47 有進步。
- **接續訓練 30K → 40K（GPU1）：** 學習率重新拉回峰值約 15%（1.7e-6）。32K–40K 是 2、0、1、3、3/10，沒有比 28K（4/10；100 集 19%）好。**再延長訓練看起來已經沒有效益。**
- **凍結 Cosmos transformer（v2-frozen）：** 每個 checkpoint 都是 0/10（2K–20K）；右手從未握到水瓶。**凍結明顯比較差**，見 6.2 節。

## 0. DiT4DiT 在 pour-water 任務的整體結論（投影片摘要）

### 0.1 一句話結論
**DiT4DiT 在我們這份「腳本產生、單一任務」的資料上，閉迴路最好只有 19%（v2 28K），遠低於 FluxVLA GR00T N1.7 的 72%。之後不再投入 DiT4DiT 調參，改以 FluxVLA GR00T N1.7 為主。**

### 0.2 所有實驗總覽

| # | 實驗 | 主要改變 | 結果（clean） | 結論 |
|---|---|---|---|---|
| 1 | v1 | RoboCasa 起始、150K 排程、無增強 | 40K：0/100 | action head 過度擬合，閉迴路完全不握杯 |
| 2 | v2 | + AugVideo（crop + 色彩）+ state dropout 0.2 + 20K 排程 | 20K：14/100 | 左手階段修好（97/100），瓶頸移到右手 |
| 3 | v2 接續 20K→30K | 學習率重新拉到峰值 27% 再退火 | 28K：**19/100**（最好） | 右手握瓶 57→67，但成功率提升不顯著（p=0.34） |
| 4 | v2 接續 30K→40K | 學習率重新拉到峰值 15% 再退火 | 32–40K：0–3/10 | 沒有更好，再延長訓練已無效益 |
| 5 | 推論端 deadband（28K） | 閒置手臂位移小於門檻就停在原位 | 0.01 與 0.05 都是 0/10 | 反效果：把接近目標時自然放慢的動作也凍住了 |
| 6 | 凍結 Cosmos transformer | 只訓練 action head，跳過 video loss | 2K–20K 全部 0/10 | 反效果：RoboCasa 的特徵觸發不了我們的握取 |
| 參考 | Isaac-GR00T N1.7 | — | 59/100 | — |
| 參考 | FluxVLA GR00T N1.7 | — | **72/100** | 目前最好 |

### 0.3 為什麼 DiT4DiT 表現不好（依重要性排序）
1. **資料缺乏變異，DiT4DiT 對這一點特別敏感。** 腳本每一集的時機都一樣（握杯 t=116、放開 t≈294、握瓶 t≈526），手和物體的相對軌跡也固定，沒有雜訊，也沒有「差一點、再修正」的示範。
   - DiT4DiT 的 action head 讀的是會被這份資料繼續微調的 video 特徵，很容易背下「精確的觸發畫面」。只要手停在差幾公分的位置，就不會觸發握取。
   - 證據：v1 的 open-loop 預測很準，閉迴路卻 0%。把輸入換成 dataset 的 wrist_L 畫面就會握，換成模擬器的畫面就不握。
2. **閒置手臂會飄，也會做多餘的動作。** 左手放下杯子後要等幾百步。
   - 模型閒置時每個 chunk 的位移 p90 是 79 mrad，dataset 只有約 6 mrad。
   - 最後回不到原位 5 cm 以內，所以有 22–26 集兩手都做完了還是失敗。
   - 用 deadband 硬停反而更差，因為分不出「閒置」和「接近目標時自然放慢」。
3. **action head 過度擬合（結構因素）。** `detach_hidden_states=True`，所以 action loss 不會回傳到 Cosmos transformer，真正在背資料的是 action head。
   - 凍結 transformer 並沒有比較好：video loss 讓 transformer 適應我們的場景，這一步是必要的。
4. **規劃步長短、推論慢。** DiT4DiT 每 16 步（0.53 秒）重新規劃一次，N1.7 是 40 步；每次推論 252 ms，N1.7 是 62 ms。
5. **跟 GR00T N1.7 的差異。**
   - N1.7 的 backbone 完全凍結，用的是在大量圖文資料上預訓練的 Eagle 特徵，比較通用。
   - N1.7 內建 color jitter 和 state dropout。
   - N1.7 的 chunk 是 40 步，而且有大規模的跨機器人預訓練。
   - 同樣的資料，N1.7 也有類似的失敗（baseline 有 25/100 右手沒握到水瓶、7/100 最後判定沒過），只是比較輕。所以「資料缺乏變異」是兩個模型共同的問題。

### 0.4 失敗類型分布（100 集，代理指標）

| 失敗類型 | DiT4DiT v1 40K | DiT4DiT v2 28K | Isaac-GR00T N1.7 baseline |
|---|---|---|---|
| 成功 | 0 | **19** | **59** |
| 左手從未握杯 | 58 | 0 | 0 |
| 左手握了但沒放開（沒移到杯墊） | 31 | 0 | 0 |
| 右手沒握到水瓶 | 5 | 27 | 25 |
| 右手握著水瓶直到 timeout | 2 | 20 | — |
| 兩手都做完，最後姿勢或擺放沒過判定 | 0 | 26 | 7 |
| unsafe（杯子或水瓶掉落） | 4 | 8 | 9 |

（v2-frozen 14K 的 10 集：左手從未握杯 2、右手沒握到水瓶 7、unsafe 1。）

### 0.5 代表性 rollout 影片（相對路徑，可直接點開）

| 類型 | DiT4DiT v2 28K | DiT4DiT v1 40K | Isaac-GR00T N1.7 baseline |
|---|---|---|---|
| 成功 | [ep008](../../engines/sim/IsaacLab/output/infer_record/fluxvla_dit4dit_v2_step28000_final100_clean/202609291540/success/episode_008/episode_008.mp4)、[ep010](../../engines/sim/IsaacLab/output/infer_record/fluxvla_dit4dit_v2_step28000_final100_clean/202609291540/success/episode_010/episode_010.mp4) | — | [ep003](../../engines/sim/IsaacLab/output/infer_record/n17_sim0519_clean/202609252016/success/episode_003/episode_003.mp4)、[ep007](../../engines/sim/IsaacLab/output/infer_record/n17_sim0519_clean/202609252016/success/episode_007/episode_007.mp4) |
| 左手從未握杯（手到杯旁但不握） | — | [ep001](../../engines/sim/IsaacLab/output/infer_record/fluxvla_dit4dit_step40000_clean/202609280929/truncated/episode_001/episode_001.mp4)、[ep002](../../engines/sim/IsaacLab/output/infer_record/fluxvla_dit4dit_step40000_clean/202609280929/truncated/episode_002/episode_002.mp4) | — |
| 左手握了但沒放開 | — | [ep020](../../engines/sim/IsaacLab/output/infer_record/fluxvla_dit4dit_step40000_clean/202609280929/truncated/episode_020/episode_020.mp4)、[ep024](../../engines/sim/IsaacLab/output/infer_record/fluxvla_dit4dit_step40000_clean/202609280929/truncated/episode_024/episode_024.mp4) | — |
| 右手沒握到水瓶 | [ep003](../../engines/sim/IsaacLab/output/infer_record/fluxvla_dit4dit_v2_step28000_final100_clean/202609291540/truncated/episode_003/episode_003.mp4)、[ep004](../../engines/sim/IsaacLab/output/infer_record/fluxvla_dit4dit_v2_step28000_final100_clean/202609291540/truncated/episode_004/episode_004.mp4) | — | [ep001](../../engines/sim/IsaacLab/output/infer_record/n17_sim0519_clean/202609252016/truncated/episode_001/episode_001.mp4)、[ep006](../../engines/sim/IsaacLab/output/infer_record/n17_sim0519_clean/202609252016/truncated/episode_006/episode_006.mp4) |
| 右手握著水瓶直到 timeout | [ep001](../../engines/sim/IsaacLab/output/infer_record/fluxvla_dit4dit_v2_step28000_final100_clean/202609291540/truncated/episode_001/episode_001.mp4)、[ep009](../../engines/sim/IsaacLab/output/infer_record/fluxvla_dit4dit_v2_step28000_final100_clean/202609291540/truncated/episode_009/episode_009.mp4) | — | — |
| 兩手做完、最後姿勢沒過（手臂飄移） | [ep006](../../engines/sim/IsaacLab/output/infer_record/fluxvla_dit4dit_v2_step28000_final100_clean/202609291540/truncated/episode_006/episode_006.mp4)、[ep007](../../engines/sim/IsaacLab/output/infer_record/fluxvla_dit4dit_v2_step28000_final100_clean/202609291540/truncated/episode_007/episode_007.mp4) | — | [ep002](../../engines/sim/IsaacLab/output/infer_record/n17_sim0519_clean/202609252016/truncated/episode_002/episode_002.mp4)、[ep035](../../engines/sim/IsaacLab/output/infer_record/n17_sim0519_clean/202609252016/truncated/episode_035/episode_035.mp4) |
| unsafe（掉落） | [ep002](../../engines/sim/IsaacLab/output/infer_record/fluxvla_dit4dit_v2_step28000_final100_clean/202609291540/terminated/episode_002/episode_002.mp4)、[ep014](../../engines/sim/IsaacLab/output/infer_record/fluxvla_dit4dit_v2_step28000_final100_clean/202609291540/terminated/episode_014/episode_014.mp4) | [ep012](../../engines/sim/IsaacLab/output/infer_record/fluxvla_dit4dit_step40000_clean/202609280929/terminated/episode_012/episode_012.mp4) | [ep004](../../engines/sim/IsaacLab/output/infer_record/n17_sim0519_clean/202609252016/terminated/episode_004/episode_004.mp4) |
| 凍結 transformer（右手沒握到水瓶） | [frozen 14K ep001](../../engines/sim/IsaacLab/output/infer_record/fluxvla_dit4dit_v2_frozen_step14000_clean/202609300704/truncated/episode_001/episode_001.mp4) | — | — |

- 影片是 head 相機的視角，每集的資料夾裡另外有 `actions_ep*.csv`，以及每 200 步一張的 action 曲線圖 `actions_ep*_part*.png`。
- **FluxVLA GR00T N1.7（目前最好）的影片**：2026-09-30 另外補跑 10 集並存影片，結果 5/10 成功、2 集 timeout、3 集 unsafe。10 集的 95% 區間是 [24%, 76%]，跟 100 集的 72% 並不矛盾。
  - 成功：[ep002](../../engines/sim/IsaacLab/output/infer_record/fluxvla_n17_pourwater_clean_video10/202609301228/success/episode_002/episode_002.mp4)、[ep003](../../engines/sim/IsaacLab/output/infer_record/fluxvla_n17_pourwater_clean_video10/202609301228/success/episode_003/episode_003.mp4)、[ep005](../../engines/sim/IsaacLab/output/infer_record/fluxvla_n17_pourwater_clean_video10/202609301228/success/episode_005/episode_005.mp4)
  - timeout：[ep004](../../engines/sim/IsaacLab/output/infer_record/fluxvla_n17_pourwater_clean_video10/202609301228/truncated/episode_004/episode_004.mp4)、[ep007](../../engines/sim/IsaacLab/output/infer_record/fluxvla_n17_pourwater_clean_video10/202609301228/truncated/episode_007/episode_007.mp4)
  - unsafe：[ep001](../../engines/sim/IsaacLab/output/infer_record/fluxvla_n17_pourwater_clean_video10/202609301228/terminated/episode_001/episode_001.mp4)、[ep008](../../engines/sim/IsaacLab/output/infer_record/fluxvla_n17_pourwater_clean_video10/202609301228/terminated/episode_008/episode_008.mp4)

### 0.6 建議的下一步
1. **以 FluxVLA GR00T N1.7 為主。**
2. **讓資料加入變異：** 軌跡雜訊（由腳本修正回來）、時機隨機化、閒置時的修正示範。對 N1.7 和 DiT4DiT 應該都有幫助。
3. **eval 記錄物體位置和手的 3D 位置，** 讓失敗分析不必再用關節 state 推論。
4. **N1.7 推論端的功能**（動作平滑化、RTC 等，另行規劃）。

## 1. 實驗設定

| 項目 | v1 | v2 |
|---|---|---|
| 起始權重 | RoboCasa DiT4DiT（`dit4dit_robocasa_full_data_full_finetune_bs64`，step 200K） | 相同 |
| 凍結的模組 | text encoder、VAE | 相同 |
| LR（base / Cosmos transformer / action head） | 3e-5 / 1e-5 / 1e-4 | 相同 |
| head dropout | 0.2 | 相同 |
| batch / gradient checkpointing | 4 / 開，1×H100 | 相同 |
| cosine 排程總長 | 150K（停在 50K） | **20K**（之後接續到 30K） |
| warmup | 2000 | **1000** |
| 影像增強 | 無 | **AugVideo**：整段影片共用同一組 crop 90–100% 和色彩 jitter（亮度、對比、飽和度 0.8–1.2，色相 ±0.05） |
| state dropout | 無 | **0.2**（在 SinCos 之後，把 64 維 state 整組歸零） |
| 存檔 | 每 10K | 每 2K |
| 輸入 | 3 個相機左右拼成 224×672；9 格 frame、間隔 2；state 26 維 → sin/cos 64 維 | 相同 |
| 輸出 | 16 步 action（手臂 14 維為相對值、手 12 維為絕對值），min-max 正規化 | 相同 |

- 訓練速度：每步 2.09 秒，VRAM 77.7 GB。
- 推論（asus-4090）：server VRAM 峰值 8.3 GB；延遲 252 ms，N1.7 是 62 ms。每一集約呼叫 server 94 次，每次執行 16 步。

## 2. 各 checkpoint 的結果

每個 checkpoint 跑 10 集，只有 v2 20K 和 v1 40K 跑了 100 集。各階段的統計是「代理指標」，只從關節 state 推論，因為 eval 沒有記錄物體的位置，所以分不出是把杯子放好還是掉了。

| Checkpoint | 集數 | 左手握杯 | 移杯 | 左手放開 | 右手握瓶 | 右手放開 | 成功 |
|---|---|---|---|---|---|---|---|
| Isaac-GR00T N1.7 baseline | 137 | 125 | 125 | 122 | (136)¹ | (134)¹ | 70 |
| v1 10K | 10 | 10 | 10 | 4 | 0 | 0 | 0 |
| v1 20K | 10 | 9 | 9 | 1 | 0 | 0 | 0 |
| v1 40K | 100 | 41 | 41 | 7 | 2 | 0 | 0 |
| v2 2K | 10 | 5 | 5 | 4 | 4 | 4 | 0 |
| v2 6K | 10 | 6 | 1 | 1 | 4 | 2 | 0 |
| v2 8K | 10 | 10 | 10 | 9 | 0 | 0 | 0 |
| v2 10K | 10 | 9 | 9 | 9 | 0 | 0 | 0 |
| v2 12K | 10 | 10 | 10 | 7 | 1 | 1 | 1 |
| v2 14K | 10 | 8 | 8 | 8 | 0 | 0 | 0 |
| v2 16K | 10 | 9 | 9 | 9 | 3 | 3 | 0 |
| v2 18K | 10 | 8 | 8 | 7 | 2 | 1 | 0 |
| **v2 20K** | **100** | **97** | **97** | **94** | **57** | **36** | **14** |
| v2 22K（接續） | 10 | 10 | 10 | 10 | 0 | 0 | 0 |
| v2 24K（接續） | 10 | 9 | 8 | 5 | 2 | 2 | 0 |
| v2 26K（接續） | 10 | 10 | 10 | 10 | 3 | 3 | 0 |
| v2 28K（接續） | 10 | 10 | 10 | 9 | 7 | 7 | 4 |
| **v2 28K（接續）** | **100** | **96** | **95** | **95** | **67** | **47** | **19** |
| v2 30K（接續，pipeline，無影片） | 10 | — | — | — | — | — | 3 |
| v2 32K（接續 30K→40K） | 10 | 9 | 9 | 7 | 2 | 2 | 2 |
| v2 34K | 10 | 9 | 9 | 8 | 1 | 0 | 0 |
| v2 36K | 10 | 9 | 9 | 9 | 2 | 2 | 1 |
| v2 38K | 10 | 10 | 10 | 10 | 4 | 4 | 3 |
| v2 40K（pipeline，無影片） | 10 | — | — | — | — | — | 3 |

¹ baseline 的右手數字被高估了：每集開頭會殘留上一集右手握著的狀態。

**統計工具的修正（2026-09-29）：** eval 記錄的最後一筆 state 是 env reset 後的初始姿勢，手指是張開的，每集都一樣。舊版會把它誤判成「手放開了」，所以高估了「放開」這一欄。已修正 `stage_table.py`，改成排除最後一筆，並補上測試：新程式通過，舊程式會失敗。上表是修正後的數字，之前回報過的階段數字以這張表為準。

## 3. v1 失敗的原因（40K：0/100）

1. **推論前處理跟訓練一致（open-loop 測試）。** 拿 dataset 的真實畫面和 state，走 eval 同一條 ZMQ 路徑送給 server。預測的動作誤差比「一直維持當前 state」小 2–4 倍，握杯時機也對得上（t≈102–132）。所以 pipeline 沒有 bug。
2. **閉迴路時手指不握。** 手臂有移到杯子附近，左手手指卻沒有閉合，最大只到 0.01–0.18 rad；baseline 會在 t≈150–170 握到 0.89 rad。
3. **是畫面決定握不握，而且是 wrist_L。** 把閉迴路的輸入存下來重播，並做交叉替換：
   - 換成 dataset 的畫面就會握，換成模擬器的畫面就不握，跟 state 無關；
   - 逐個相機替換，只有左手腕相機（wrist_L）會讓結果翻轉；
   - 調色、亮度、gamma、JPEG、紅藍對調都沒有影響。
   - 差別在幾何：模擬器裡手停在杯子前幾公分，dataset 裡手指已經繞到杯子旁邊。
4. **原因是過度擬合。** 同一組模擬器畫面，10K 會出現一點握的意圖（0.07–0.16），40K 幾乎為 0。訓練越久，模型只認得越窄的畫面範圍。
5. **過度擬合的是 action head，不是 video transformer。** config 設了 `detach_hidden_states=True`（`fluxvla/models/backbones/vlms/cosmos25.py:461`、`:975-979`；官方 DiT4DiT 也一樣），所以 action loss 不會回傳到 Cosmos transformer。
   - Cosmos transformer 只被 future video loss 訓練，這個 loss 在約 20K 後就持平了。
   - action head 在固定的特徵上越學越貼合 1000 集幾乎相同的腳本示範。
   - 這也解釋了為什麼 action loss 一直下降、成功率卻沒有提升。

## 4. v2 的失敗分析（20K，100 集）

用每集的關節 state 逐集分析（`failure_analysis.py`），baseline 用 Isaac-GR00T N1.7 的 eval 記錄對照。

| 漏斗 | DiT4DiT v2 20K | 集數差 | 主要失敗 |
|---|---|---|---|
| 左手完成握杯、移杯、放開 | 94 | — | 左手階段已經穩定 |
| 右手握到水瓶 | 57 | **−37** | **右手握瓶的觸發失敗**：手臂有伸到水瓶附近，手指不閉合，跟 v1 左手的失敗方式相同 |
| 右手放開（倒完、放回水瓶） | 36 | −21 | 握住水瓶後沒有完成倒水、放回、放開，一直握到 timeout |
| 成功 | 14 | −22 | **兩手都做完了，最後的判定沒達到** |

- **最後判定沒達到（22 集）。** 成功判定（`pour_water/mdp/terminations.py:31-78`）要同時滿足：杯子在杯墊上、水瓶放回原位（水平 <10 cm、高度 <**1 cm**）、兩手都回到初始位置 **5 cm 以內**（3D）。
  - 這 22 集最後的左手臂離 dataset 結束姿勢很遠：關節空間距離中位數 1.46，成功的只有 0.31。右手臂是 0.48，成功的是 0.19。
  - 所以主要是**左手臂在閒置期間飄走了，最後回不到原位**。這就是你看到的「放完杯子後往左飄、姿勢變奇怪」。
  - baseline 失敗的集數也有同樣的情況，但比較輕：左 0.90、右 0.62。
- **握杯精度。** 握杯瞬間左手臂的姿勢跟最近的 dataset 握杯姿勢比，距離中位數是 0.155；baseline 是 0.128。DiT4DiT 的精度較差，但差距不大。
- **重抓杯子。** 用「手指 > 0.5」當判斷標準，DiT4DiT 沒有抓到重抓的案例（baseline 有 8 集）。你在影片裡看到的「想重抓」，應該是手有伸過去、但沒有閉合到 0.5。
- **速度。** 成功集的步數是 941 / 1147 / 1336（最少 / 中位數 / 最多）；baseline 是 890 / 999 / 1320。DiT4DiT 大約慢 15%。
- **unsafe 9 集。** 杯子或水瓶掉落。

### 失敗的根本原因

1. **資料本身缺少變異。** 腳本每集的時機都一樣：左手在 t=116 握杯、t≈294 放開，右手在 t≈526 握瓶；手和物體的相對軌跡也完全相同，沒有雜訊。dataset 裡沒有「差一點、再補過去」的畫面，也沒有「修正回原位」的示範。模型學到的是很窄的觸發條件和軌跡形狀，而不是「靠近目標、直到能握」這種有目標的行為。
2. **手臂用相對動作，又要停很長一段時間。** 左手放下杯子後，要停好幾百步等右手完成。每一步預測的位移接近 0，但只要有一點偏差就會一直累積。模型也沒有「回到絕對位置」的目標，所以會飄走。
3. **chunk 比較短。** DiT4DiT 每 16 步（0.53 秒）重新規劃一次，N1.7 是 40 步（1.3 秒）。規劃次數越多，進入沒見過的狀態的機會也越多。這只是推測，還沒有驗證。
4. **action head 過度擬合**，見第 3 節。v2 的正則化把左手修好了，右手的觸發和最後回原位還不夠。

## 5. v2 改善的原因

v2 改了三件事，這次沒有做 ablation，所以無法分開各自的效果：

| 改變 | 可能的效果 | 判斷 |
|---|---|---|
| 20K 排程在 20K 時已退火到最低 LR；v1 在 20K 時還接近峰值（約 9.6e-6） | 最後的 checkpoint 處在低 LR、比較穩定的狀態 | **可能是很大的因素** |
| state dropout 0.2 | 強迫模型更依賴畫面，不去記 state 的軌跡 | 有幫助，大小未知 |
| AugVideo | dataset 本來就有隨機的背景色和亮度，所以新增的主要是 **crop 帶來的縮放和平移**，正好針對「手差幾公分就不握」這種對精確畫面的敏感 | crop 可能比色彩 jitter 重要 |

**RoboCasa 為什麼不需要這些設定：**
- RoboCasa 的資料是 24 個任務的人類遙控示範，加上 MimicGen 擴增；場景、物件、材質、軌跡和時機都有自然的變化，資料本身就等於自帶正則化。
- 它只有 1 個相機，訓練規模是 batch 64 × 200K。
- 我們是 1 個任務、1000 集腳本示範，幾乎沒有變異。
- 另外，官方並沒有證明「RoboCasa 不需要增強」，他們沒有做過這個 ablation，RoboCasa 本身的成功率也只有約 57%。

## 6. 改善方案（依投報率排序）

| # | 方案 | 預期效果 | 成本 |
|---|---|---|---|
| 1 | **資料：讓腳本產生的軌跡有變異**：DART 式雜訊注入，讓腳本從擾動後修正回來；隨機化握杯、握瓶的時機；隨機化接近物體的終點偏移；加入「回原位時修正誤差」的片段 | 直接針對根本原因 1、2，也應該能提升 N1.7 | 重新產生資料並重新訓練 |
| 2 | **eval 加記錄**：每步記錄杯子和水瓶的位置、兩手的 3D 位置、`mug_placed` 和 `bottle_placed` | 可以精確知道每集卡在哪一項判定，不必再用關節當代理指標 | 小（改 evalbot） |
| 3 | **Ablation**：(a) v1 設定改用 20K cosine；(b) v2 拿掉 state dropout；(c) v2 拿掉 AugVideo | 分辨 v2 的改善來自哪一項 | 每組約 12 小時 H100 |
| 4 | **推論端**：延長執行步數，或做 temporal ensembling | 減少重新規劃的次數和抖動；v1 40K 試過 exec-8 沒用，但 v2 還沒試 | 不需重訓，每種設定 10 集 |
| 5 | **加長 action horizon**（例如 32 步） | 規劃步調接近 N1.7 | 需要重新訓練 |
| 6 | **接續訓練到 30K**（進行中） | 目前 22K–26K 沒有改善；等 30K 退火完成後再判斷 | 已在跑 |

**建議：** 以 FluxVLA GR00T N1.7 當主力模型，把資源優先放在 #1 和 #2。DiT4DiT 等資料加入變異之後再重新比較。#3 的 ablation 只有在要繼續投入 DiT4DiT 時才需要。

## 6.1 推論端 deadband 實驗（2026-09-30，28K，各 10 集）

**做法：** 在 FluxVLA adapter 加上一個選項（預設關閉）。某隻手臂在一個 chunk 內預測的位移若小於門檻，就停在開始閒置時的位置。

**結果：**

| 設定 | 集數 | 左手握杯 | 移杯 | 左手放開 | 右手握瓶 | 右手放開 | 成功 |
|---|---|---|---|---|---|---|---|
| 不開 deadband | 100 | 96 | 95 | 95 | 67 | 47 | 19 |
| deadband 0.01 | 10 | 9 | 9 | 9 | 6 | 4 | 0 |
| deadband 0.05 | 10 | 10 | 10 | 7 | 5 | 0 | 0 |

- 兩組都是 0/10。成功率 19% 時，兩組都 0/10 的機率約 1.5%，所以判斷 **deadband 是反效果**。
- **0.01：** 左手的飄移有減少，最後離原位的距離從 1.02 降到 0.74。但右手縮回原位的最後一段被凍住了：最後離原位 0.65，成功集數只有 0.26。
- **0.05：** 右手在倒水、放回水瓶的慢動作就被凍住，沒有一集完成右手放開。
- **原因：** 只看位移大小，分不出「閒置時的飄移」和「接近目標時自然放慢的動作」。
- **程式處理：** 因為是反效果，deadband 的程式已從 adapter 移除（2026-09-30 精簡）。實驗用的 backend JSON 在 `agents/evalbot/var/eval/intermediate/*db0*`，git 不追蹤。

**模型本身閒置時的位移（28K，100 集）：** 左手放下杯子 100 步之後，每個 chunk 的位移中位數 9 mrad、p90 79 mrad、p99 310 mrad；dataset 的 p90 只有約 6 mrad。所以閒置的手臂不只是慢慢飄，還會做出多餘的大動作。要解決這一點，還是要回到資料（示範閒置時的修正），或改用絕對目標。

## 6.2 凍結 Cosmos transformer 的 ablation（v2-frozen，2026-09-30）

**設定：** 跟 v2 相同（從 RoboCasa 開始、AugVideo、state dropout、20K cosine），只改三處。因為是反效果，這套 config 和 plugin 已在 2026-09-30 精簡時移除；要重建的話，拿 v2 config 改這三處即可：
- transformer 加入 `frozen_submodules`；
- `future_loss_type=None`，跳過 video loss 那一次 forward；
- transformer 用 bf16，跟推論時一致。

**訓練成本：** 每步 0.82 秒（v2 是 2.09 秒），VRAM 31 GB（v2 是 77.7 GB）。

| Checkpoint | 集數 | 左手握杯 | 移杯 | 左手放開 | 右手握瓶 | 右手放開 | 成功 |
|---|---|---|---|---|---|---|---|
| frozen 2K | 10 | 0 | 0 | 0 | 1 | 1 | 0 |
| frozen 4K | 10 | 0 | 0 | 0 | 0 | 0 | 0 |
| frozen 6K | 10 | 0 | 0 | 0 | 0 | 0 | 0 |
| frozen 8K | 10 | 1 | 1 | 1 | 0 | 0 | 0 |
| frozen 10K | 10 | 8 | 7 | 6 | 0 | 0 | 0 |
| frozen 12K | 10 | 6 | 5 | 5 | 0 | 0 | 0 |
| frozen 14K | 10 | 8 | 7 | 7 | 0 | 0 | 0 |
| frozen 16K | 10 | 8 | 7 | 7 | 0 | 0 | 0 |
| frozen 18K | 10 | 5 | 4 | 4 | 0 | 0 | 0 |
| frozen 20K（pipeline，無影片） | 10 | — | — | — | — | — | 0 |

- **早期完全不會握：** 6K 時左手臂有移到杯子附近（前 200 步移動量 1.67，v2 是 1.75），但手指最大只到 0.03；v2 6K 是 0.58。右手臂亂晃，移動量 3.48，v2 28K 是 1.32。
- **後期：** 10K 之後左手才開始握杯（5–8/10），但右手從來沒有觸發。
- **訓練 loss 仍然很低：** 最後 0.006，但成功率是 0，又一次顯示 loss 跟成功率脫鉤。
- **結論：**
  - 凍結後保留的是 RoboCasa 的特徵：GR1 人形機器人、單一相機、不同的場景。這些特徵分辨不出我們畫面中「手已經在物體旁邊」的觸發條件。
  - 要讓 video loss 把 transformer 調整到我們的場景（三相機拼接、手腕相機的畫面），action head 才學得到握杯和握瓶的觸發。
  - 所以「凍結 transformer、保留通用特徵」**不是**這份資料上的解法。
  - 如果要得到更通用的特徵，比較可行的方向是另外加一路凍結的通用影像編碼器（DINOv2 / SigLIP），而且 Cosmos 仍要一起微調。

## 7. 輸出位置

| 內容 | 路徑 |
|---|---|
| v2 20K checkpoint（瘦身版） | `artifacts/checkpoints/fluxvla/dit4dit/dit4dit_pourwater_v2_aug_sd_20k_0928_step20000/checkpoints/slim-latest.safetensors` |
| v2 20K 100 集逐集結果 | `agents/evalbot/var/eval/logs/fluxvla_dit4dit_v2_step20000_final100_clean_combined_episodes.log` |
| v2 20K 影片 | `engines/sim/IsaacLab/output/infer_record/fluxvla_dit4dit_v2_step20000_final100_clean/` |
| 各 checkpoint 的 eval YAML | `agents/evalbot/var/eval/intermediate/` |
| v1 / v2 config | `engines/vla/fluxvla_openarm/configs/dit4dit_openarm_o6_pourwater{,_v2}.py` |
| 過程紀錄 | `.superpowers/sdd/2026-09-27-fluxvla-pourwater-phase-b-dit4dit/progress.md` |

## 8. 自己重跑的指令

跑 v2 20K 的 100 集 clean（開視窗、存影片，約 3.5 小時）：
```bash
cd /home/asus/Gits/IsaacLab-GR00T && ~/miniforge3/envs/env_isaaclab/bin/python agents/evalbot/harness/run_eval.py --config agents/evalbot/var/eval/intermediate/fluxvla_dit4dit_v2_step20000_final100_clean.yaml --target 100
```

對任一中間 checkpoint 做瘦身、下載並跑 10 集（需要 OA proxy）：
```bash
cd /home/asus/Gits/IsaacLab-GR00T && ALL_PROXY=socks5h://127.0.0.1:1080 .venv-pegasus/bin/python agents/vla-trainbot/harness/tools/eval_intermediate.py --model fluxvla_dit4dit_v2 --step 20000 --episodes 10
```

各階段統計：
```bash
cd /home/asus/Gits/IsaacLab-GR00T && ~/miniforge3/envs/env_isaaclab/bin/python agents/evalbot/harness/analysis/stage_table.py "v2_20K=fluxvla_dit4dit_v2_step20000_final100_clean" "baseline=n17_sim0519_clean"
```

Wilson 區間表：
```bash
cd /home/asus/Gits/IsaacLab-GR00T/agents/evalbot/harness && ~/miniforge3/envs/env_isaaclab/bin/python analysis/wilson_table.py --n-expected 100 "Isaac-GR00T N1.7:clean:../var/eval/logs/n17_sim0519_clean_combined_episodes.log" "FluxVLA GR00T N1.7:clean:../var/eval/logs/N1_7_fluxvla_pourwater_sim0519_150k_bf16_noletterbox_0925_combined_episodes.log" "FluxVLA DiT4DiT v2 20K:clean:../var/eval/logs/fluxvla_dit4dit_v2_step20000_final100_clean_combined_episodes.log"
```

---

## Appendix：技術說明

### A. Text encoder
DiT4DiT 用 Qwen2.5-VL（8.29B，凍結，bf16 約 16.6 GB）把任務文字轉成 prompt embedding，取 28 層 × 3584 維，共 512 個 token，當作 Cosmos transformer 的 cross-attention 條件。它不參與訓練。

### B. Prompt cache
我們只有一句固定的任務文字，每次推論都用 8B 的 text encoder 重算同一個 embedding 很浪費。overlay 在 backbone 裡加了三個 buffer：`prompt_cache_tokens`、`prompt_cache_embeds`、`prompt_cache_valid`。
- **填入時機：** 訓練時第一個 batch 的 prompt 都相同時就填入，之後隨 checkpoint 一起存檔。
- **推論時：** token 相同就直接取用，不需要載入 text encoder。
- **限制：** 不能換 prompt；換一句不同的任務文字，server 會回報「prompt cache miss」。

### C. 瘦身（slimming）
FluxVLA 每次存檔有兩個檔案：
- `.pt`（約 41 GB）：Adam optimizer 的狀態，只有接續訓練時才需要。
- `.safetensors`（約 25.8 GB）：模型權重，包含 fp32 transformer 7.7 GB、text encoder 15.45 GB、VAE、head 和 prompt cache。

`slim_dit4dit_checkpoint.py` 從 `.safetensors` 拿掉 text encoder，並把 transformer 轉成 bf16，得到約 4.8 GiB 的瘦身檔。
- serving 本來就用 bf16 執行，prompt 又有 cache，所以只要用同一句訓練 prompt，推論結果不受影響。
- 已驗證：server 用 strict 模式載入沒有缺少任何 key；open-loop 預測也跟 dataset 的動作吻合。

### D. Cosmos 的 config 和 tokenizer
`Cosmos-Predict2.5-2B` 目錄提供 transformer、VAE 和 scheduler 的結構設定，以及 Qwen tokenizer，用來建立模型骨架和把文字轉成 token。
- 它是 gated repo，Pegasus 的帳號無法下載，所以改由本機上傳 config 和 tokenizer（13 個檔案）。
- 權重本身來自 RoboCasa 的 checkpoint。
- 本機 serving 需要 `engines/vla/FluxVLA/checkpoints/Cosmos-Predict2.5-2B`，已用 symlink 處理；這個路徑在 git 裡是 ignore 的。
- 不需要做額外的 registry 註冊，overlay 的 transform 和 backbone 由 config 的 `_register_overlay_transforms` 匯入。

### E. Gradient accumulation 與 gradient checkpointing
- **Gradient checkpointing：** forward 時不保存中間的 activation，backward 時再重算一次。代價是約 30% 的計算時間，換取大幅降低 VRAM。
  - 我們有 3 個相機拼成 224×672，影像 token 數是 RoboCasa 的 3 倍，batch 4 不開的話 80 GB 會 OOM，所以必須開。
- **Gradient accumulation：** 把好幾個小 batch 的梯度累加起來，再更新一次權重，效果等於用更大的 batch。VRAM 不增加，但每個 optimizer step 的時間會成倍增加。
  - 實測 batch 4 × 2：每步 4.06 秒，VRAM 峰值 80.7 GB，太接近上限。所以你最後選擇 batch 4、不做 accumulation。
- **兩者不衝突：** checkpointing 解決「一個 batch 放不進 VRAM」，accumulation 解決「想要更大的等效 batch」。
