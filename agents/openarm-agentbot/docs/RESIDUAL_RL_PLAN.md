# 抓杯 Residual RL 規劃（a.3，2026-11-14 提案；2026-11-15 R0、R1 完成）

## 1. 要解的問題

左手抓杯 skill（`left_mug_pick`，object-centric：手的目標是杯子座標系下的固定相對姿態）是整條流程的瓶頸。

| 證據 | 結果 | 說明 |
|---|---|---|
| P4.3 CEM 搜固定抓取姿態（dx、dy、dz、繞杯角度） | 預設 16/30 → 搜尋後 14/30 | 搜不到更好的固定姿態 |
| P4.3 失敗方向分析 | 失敗由 10 mm 誤差的**方向**決定（側向約 70–150°、250–310°） | 杯子有握把，手的角度和位置要隨誤差方向調整；固定姿態只能顧一邊 |
| P4.2 recovery skill 驗證失敗原因 | 14 次失敗中 12 次是重抓沒抓起（「not holding」），2 次是搖晃中掉落 | recovery 的天花板就是抓取 skill 本身 |
| P3.4 agent 修補 | agent 會換工具、會放棄，但修不了接觸層級的失敗 | LLM 調離散參數，不能做逐步閉迴路修正 |

結論：需要一個**依觀測逐步修正**的抓取，而不是一個更好的固定姿態。做法是保留 skill 當 base，學一個有界的 residual。

## 2. 為什麼是 residual，而不是從頭學 RL 或 fine-tune VLA

- **base 已經大致對**：無誤差時 skill 能抓起杯子，只是對誤差方向和接觸不穩健。residual 只要學「修正量」，探索空間小很多，樣本效率高（Residual Policy Learning、Residual RL for Robot Control）。
- **起點就是 base 的行為**：residual 最後一層初始化為 0，訓練一開始的策略就等於現在的 skill，不會先退步；動作也維持 skill 的平滑度，不像純 RL 容易抖動（Policy Decorator）。
- **安全有界**：residual 的幅度有上限，再乘上逐步放大的係數 α（0→1）。實機上也能限制在 2 cm／10° 內（Policy Decorator 的 controlled exploration）。
- **base 可以是黑盒**：之後 base 換成 VLA 的抓取段或 agent 改寫過的 skill，residual 的介面不變（ResFiT 把 base 當黑盒、逐步修正，與 action chunk 長度無關）。
- **不碰 VLA 權重**：GR00T N1.7 不用重訓；residual 只作用在抓杯這一段，訓練成本和風險都小。

## 3. 設計

### 3.1 範圍與 episode

- 只學抓取段：從 pick approach 交接點（杯上方約 5 cm）開始 → 下降 → 閉合 → 抬起 5 cm → 6-DoF 擾動（`grasp_verify.perturb_test` 的 y、x、roll、pitch、yaw 各 ±，內建在 env 裡）。每個 episode 約 4–6 秒。
- 放杯、倒水不在範圍內；它們沿用現有 skill 和 VLA。

### 3.2 動作：base＋有界 residual

```
a_t = a_base(t) + α · clip(π_res(o_t), −B, B)
B：左手 EEF 位置 ±2 cm、姿態 ±10°（軸角），手指閉合量 ±0.2 rad（index–pinky 一個 synergy、thumb 一個）
α：訓練前 10% 從 0 線性升到 1
```

- `a_base(t)` 是 skill 依「感知到的」杯子姿態算出的 waypoint 插值，與 `run_skills` 相同。
- residual 是 per-step 加在 EEF 目標上，再走同一個 IK action term，所以不改機器人控制器。

### 3.3 觀測：actor 只用實機拿得到的訊號（asymmetric actor-critic）

| | actor（部署用） | critic（只在模擬） |
|---|---|---|
| 手 | 左 EEF 位姿（關節編碼器 FK）、手指關節角、上一步 residual | 同左 |
| 杯 | 感知到的杯子位姿（加 0–10 mm、任意方向的誤差＋握把角誤差，模擬 SAM3＋ZED 2i）、相位 t/T | 真值杯子位姿與速度、杯在手中的相對姿態 |
| 接觸 | —（之後可加觸覺，見 R4） | 各指尖接觸力、杯與桌／墊的接觸 |

actor 不看真值，才能直接搬到實機（a.2）。critic 用特權資訊讓學習穩定（Asymmetric Actor Critic）。DextrAH-G 是同樣的「特權 teacher → 可部署 student」思路，用在靈巧手抓取。

**什麼是 asymmetric actor-critic**：PPO、SAC 這類 actor-critic 方法有兩個網路。actor 決定動作，就是最後部署的策略；critic 只在訓練時估計「這個狀態有多好」（value），用來判斷每個動作比預期好或壞多少，讓 actor 的更新穩定。critic 部署時用不到，所以它的輸入不必是實機拿得到的東西。「不對稱」就是讓兩者看不同的觀測：actor 只看部署時真的有的訊號（感知到的、帶誤差的杯子姿態、關節角）；critic 額外看模擬器的特權資訊（杯子真值、指尖接觸力、杯在手中的真實相對姿態）。critic 估得越準，訓練越快越穩；actor 只吃可部署的觀測，訓練完可直接上真機。在這個任務上，「杯子有沒有被抓穩」從感知姿態很難看出，從接觸力和真值卻很明顯：讓 critic 看接觸力，等於在訓練時告訴 actor 哪個修正讓握把被手指包住，而 actor 本身不需要力感測器。

### 3.4 獎勵

- 主獎勵（稀疏）：通過 6-DoF 擾動測試 = +10（與 `grasp_bench` 的判定相同：杯在手中的位置漂移 ≤12 mm、角度漂移 ≤10°、仍離地）。
- shaping（小權重）：抬起高度、抬起過程中杯相對手的姿態變化（越小越好）、閉合前把杯子推動的距離（懲罰）、碰到瓶子或墊子（懲罰）、residual 大小（L2 懲罰，讓它只在必要時修正）。
- P4b benchmark 的發現：skill 的抓取一旦把杯子抓進手就很穩（擾動下漂移 <1 mm），失敗多在抓進手之前；所以「抓進手」（閉合時握把被包住）的 shaping 權重要比擾動高。
- 擾動幅度用 curriculum：先 ±1 cm／±3°，成功率 >80% 再放大到 ±3 cm／±10°（類似 RARL 的對抗擾動，但用固定排程，結果可重現）。

### 3.5 隨機化（domain randomization）

| 項目 | 範圍 | 為什麼 |
|---|---|---|
| 感知誤差 | 0–10 mm，方向均勻；握把角 ±5° | P4.3：失敗由誤差方向決定 |
| 杯子初始狀態 | 正常 reset＋recovery 注入狀態（墊邊、墊上、桌上；yaw ±15°） | 讓 recovery 直接重用同一個抓取 |
| 摩擦、杯質量 | 0.5–1.2、±30% | 實機差異 |
| 手指 PD、觀測延遲 | ±20%、0–2 步 | 與 collector 的 DR 一致 |
| 右手待機位置 | 沿用 P4b 的右手偏移＋DR 雜訊 | 避免 reset 時撞瓶 |

### 3.6 演算法與實作

- **PPO（rsl_rl）＋Isaac Lab 平行環境**：不開相機（actor 吃的是姿態，不是影像），4090 上預估可跑 1–2k 個 env（需實測）。
- 新的 env 放在新資料夾（例如 `/home/asus/Gits/IsaacLab-GR00T/agents/openarm-agentbot/openarm_agent/rl_grasp/`）：直接用 pour-water 場景的子集（杯、墊、瓶當障礙）。**不改** `pour_water_env_cfg.py` 或 `openarm_linkerhand_o6.py`。
- 之後若要在實機微調：改用 off-policy（SAC，ResFiT 的做法），只用稀疏成功訊號。
- 部署：residual policy 是一個小 MLP（約 0.1 M 參數），以 `grasp_skill` 的身分登記到 skill library。`RepairTools.skill_pick` 改成呼叫 base＋residual，recovery 就自動用到同一個抓取（c.1）。

## 4. 評估與門檻（每一步都 GUI＋錄影）

| 評估 | 用什麼 | 門檻 |
|---|---|---|
| 抓取穩健度（主指標） | `bench/grasp_bench.py`，同一組 seed 7000–7029 × 誤差 0／3／10 mm | 3 mm：≥90% 通過；10 mm：≥80%；0 mm 不退步 |
| 失敗方向 | 誤差方向 vs 成敗的極座標圖（與 P4.3 同圖） | 側向不再集中失敗 |
| 接進 recovery | P4b 的 4 個 recovery 驗證，seed 不變 | 至少一型 ≥90% → admitted |
| 接進整條流程 | P4.1 的 hybrid＋recovery，seed 0–49 | 不低於 P4.1 的 46/48 |
| 實機前檢查 | actor 只用感知訊號；residual 被 clip 到 B 內 | 程式測試＋log 檢查 |

## 5. 里程碑

| 階段 | 內容 | 通過條件 |
|---|---|---|
| R0 | 新 env＋base skill 重播（residual = 0），與 `grasp_bench` 的通過率一致（±1 個 seed） | env 和 benchmark 對得上（**完成**：25／20／16 vs 25／20／17） |
| R1 | 真值觀測＋residual，PPO 訓練 | 10 mm 誤差通過率明顯高於 base（**完成**：30／30／28） |
| R2 | 換成感知誤差觀測（asymmetric critic）＋完整 DR＋擾動 curriculum | 達到第 4 節的門檻（**完成**：27／28／28，見 5.2） |
| R3 | 接到 recovery 和整條流程；residual 登記到 skill library | recovery 至少一型 admitted；hybrid 不退步 |
| R4（選配） | 加觸覺（GF515／DM-Tac 指尖）當 actor 觀測；實機 off-policy 微調 | 另訂 |

### 5.1 R0、R1 結果（2026-11-15，GUI＋錄影，DR 開）

實作：`agents/openarm-agentbot/openarm_agent/rl_grasp/`（`residual.py`、`base_plan.py`、`rewards.py`、`grasp_env.py`、`ppo.py`、`train.py`、`bench_residual.py`）。run：`agents/openarm-agentbot/var/runs/rrl/`。

| | 0 mm | 3 mm | 10 mm |
|---|---|---|---|
| p45 skill（P4b） | 25 | 20 | 17 |
| R0（新 env、residual = 0） | 25 | 20 | 16 |
| R1 iteration 75 | 26 | 27 | 24 |
| R1 iteration 249 | **30** | **30** | **28** |

與原設計不同、已實作的部分：
- **決策頻率**：residual 每 8 個模擬步決策一次並持續 8 步，`init_noise_std` 0.15。每步獨立的雜訊（std 0.3）讓 α = 1 時 0／8，PPO 學不動。
- **episode**：固定 1200 個模擬步（抓取＋6-DoF 擾動），所有 env 同步。擾動段在 pick 結束時依量到的 EEF 建立。
- **獎勵**：場景沒有接觸感測器，所以沒有接觸懲罰；critic 看真值杯子位姿、速度與注入的誤差向量。
- **記憶體**：Isaac Lab Pink IK 的 `RobotWrapper.BuildFromURDF` 換成只建運動學模型（1.9 GB／env → 0）。

注意：
- R1 的 actor 看真值，等於知道誤差，是上限。
- R1 的抓取讓杯子比較歪（傾斜中位數 3.6° → 10.7°）。R2 要加傾斜 shaping，並在 R3 確認放杯、倒水不受影響。
- R1 剩下的 2 個失敗（10 mm、方向 100–120°，沒抓進手）單獨重跑時都通過，屬邊緣案例；若 R2 在同一區失敗，再考慮放大 B 或修改 approach 點（見第 6 節）。

### 5.2 R2 設定（2026-11-15 啟動，GUI＋錄影）

`chain_r2.sh`：144 env × 100 iteration（14,400 個 episode；R1 是 48 × 250 = 12,000。訓練瓶頸是單核 CPU 和逐步渲染，env 從 48 加到 144，每個 iteration 只從約 160 s 變成約 210–270 s），11-16 00:29 重啟（先前 48 env 的版本跑到第 6 個 iteration 就停掉）。訓練完自動用最後一個 checkpoint 跑同一組 benchmark（seed 7000–7029 × 0／3／10 mm，標準杯子、無握把角誤差，與 R0／R1 可直接比）。

| 項目 | R1 | R2 |
|---|---|---|
| actor 的杯子位姿 | 真值 | 感知值（位置誤差 0–10 mm＋握把角誤差 ±5°，base 也瞄準這個值） |
| critic | 真值＋誤差向量 | 同左；誤差向量的 z 分量（原本恆為 0）改放握把角誤差，維度不變 |
| 杯子物理 DR | 無 | 摩擦 0.5–1.2、質量 ×0.7–1.3，每次 reset 重抽（`--physics_dr`） |
| 擾動幅度 | 固定 ±3 cm／±10° | curriculum：±1 cm／±3°，α = 1 且最近 10 個 iteration 平均 > 80% 時升到 ±3 cm／±10°，最晚在第 50 個 iteration 升級 |
| 傾斜懲罰 | 無 | 抓起時杯子傾斜每 10° 扣 1（上限 2，只在抓進手時計算；成功 +10） |

尚未做：手指 PD ±20%、觀測延遲（每 8 步才決策一次，0–2 步延遲影響很小）、recovery 初始狀態（R3）。

**R2 結果（2026-11-16，checkpoint 99，benchmark 條件與 R0／R1 相同）**：

| | 0 mm | 3 mm | 10 mm | 杯子傾斜中位數 |
|---|---|---|---|---|
| R0（base） | 25 | 20 | 16 | 3.6° |
| R1（真值觀測，上限） | 30 | 30 | 28 | 10.7° |
| **R2（感知觀測）** | **27** | **28** | **28** | 8.4° |

- 門檻：3 mm 28 ≥ 27、10 mm 28 ≥ 24、0 mm 27 ≥ 25 → 通過。比 R0 多過 4／8／12 個 seed；0 mm 下 R0 會過、R2 失敗的有 seed 7022、7029。
- 失敗：seed 7022、7028 三種誤差全失敗，7029 只在 0 mm 失敗；全是「沒抓進手」（手掌壓在杯子上方、手指沒包住杯身）。失敗和誤差方向無關，比較可能和這兩個 seed 的 DR 抽樣有關（尚未查）。
- curriculum：小擾動階段的訓練通過率沒超過 80%，在第 50 個 iteration 依上限升級；最後 10 個 iteration 訓練通過率平均 90%。
- 傾斜懲罰讓傾斜從 R1 的 10.7° 降到 8.4°，仍比 base 歪；R3 接放杯、倒水時要確認。
- 時間：訓練 7.6 小時（00:29–08:07），benchmark 3.5 小時。

## 6. 風險

- **base 本身在某些誤差方向下完全對不到握把**：residual 的上限 B 不夠時學不起來。對策：R1 先看 B = 2 cm 是否夠；不夠時放大到 3 cm，或讓 residual 也修改 approach 點。
- **模擬接觸與實機差距**：LinkerHand O6 的摩擦和指尖幾何。對策：DR 摩擦＋擾動測試的門檻留餘裕；實機用 ResFiT 式少量微調。
- **reward hacking**（例如把杯子夾歪但通過測試）：抽查錄影，並以杯在手中的相對姿態變化作為輔助指標。

## 7. 參考資料

- Silver, Allen, Tenenbaum, Kaelbling. *Residual Policy Learning*. 2018. https://arxiv.org/abs/1812.06298
- Johannink et al. *Residual Reinforcement Learning for Robot Control*. ICRA 2019. https://arxiv.org/abs/1812.03201
- Yuan et al. *Policy Decorator: Model-Agnostic Online Refinement for Large Policy Model*. ICLR 2025. https://arxiv.org/abs/2412.13630
- Ankile et al. *From Imitation to Refinement — Residual RL for Precise Assembly* (ResiP). 2024. https://arxiv.org/abs/2407.16677
- Ankile et al. *Residual Off-Policy RL for Finetuning Behavior Cloning Policies* (ResFiT). 2025. https://arxiv.org/abs/2509.19301
- Lum et al. *DextrAH-G: Pixels-to-Action Dexterous Arm-Hand Grasping with Geometric Fabrics*. CoRL 2024. https://arxiv.org/abs/2407.02274
- Pinto et al. *Asymmetric Actor Critic for Image-Based Robot Learning*. RSS 2018. https://arxiv.org/abs/1710.06542
- Pinto et al. *Robust Adversarial Reinforcement Learning*. ICML 2017. https://arxiv.org/abs/1703.02702
- Wang et al. *DexGraspNet*（模擬中以多方向外力驗證抓取穩定，6-DoF 擾動測試的出處）. ICRA 2023. https://arxiv.org/abs/2210.02697
- Petrenko et al. *DexPBT: Scaling up Dexterous Manipulation for Hand-Arm Systems with Population Based Training*. RSS 2023. https://arxiv.org/abs/2305.12127
- Rudin et al. *Learning to Walk in Minutes Using Massively Parallel Deep RL*（rsl_rl PPO）. CoRL 2021. https://arxiv.org/abs/2109.11978
