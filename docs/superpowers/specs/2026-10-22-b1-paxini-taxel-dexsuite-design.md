# B1：Dexsuite 上的 PaXini taxel 模型與觸覺表徵比較（設計）

日期：2026-10-22　狀態：待使用者審閱　上游：`docs/superpowers/plans/2026-10-22-phase-ab-parallel-schedule.md` 的 W6（B1）；研究報告 `var/reports/tactile_sim_research_plan_20261011.html` 的 Phase B

## 1. 目標

在 Isaac Lab 2.3.2 的 Dexsuite（Kuka＋Allegro）上，把「每個指尖一個 ContactSensor」換成**類 PaXini PX-6AX 的 3 軸 taxel 陣列模型**，用 RL（PPO）比較**五種觸覺表徵**對任務成功率的影響。結論用來決定自研五指手的 PaXini 資料該以什麼形式餵給策略。

### 已確認的決定（來自使用者）

- 主要產出：**觸覺表徵比較**（不是 taxel 布局研究、不是可重用感測器資產、不是 teacher 蒸餾；後兩者只是副產品，不列驗收）。
- 手：**Dexsuite 原生 Kuka＋Allegro**。PaXini 只是掛在 Allegro 四個指尖的**替身**：結論談「表徵優劣排名」，不是自研手的絕對成功率。
- taxel 模型：**光線深度 → 彈性力**（沿用 A4 驗證過的光線與解析模型做法），不用 ContactSensor 接觸點分箱，也不用 TacSL 力場。
- 設計中沿用的預設（使用者看過草案並確認）：任務 reorient 為主、lift 為次；每組 3 個 seed；每指尖約 52 個 taxel；速度門檻 ≥ 基準的 70%。

### 不在範圍內

O6 版本、VLA／student 蒸餾、真實 PaXini 校準（深度對力、與真實訊號比對）、全手布局或 taxel 數量掃描、CNN／Transformer 觸覺編碼器（策略仍為 Dexsuite 預設的 MLP）。

## 2. 現況（唯讀探索）

- 環境：`isaaclab_tasks/manager_based/manipulation/dexsuite`（IsaacLab `develop-2.3.2`）。任務 `Isaac-Dexsuite-Kuka-Allegro-Lift-v0`、`-Reorient-v0`。
- 觸覺只有**一個觀測槽**：`observations.proprio.contact`（`config/kuka_allegro/dexsuite_kuka_allegro_env_cfg.py`）。它用 `mdp.fingers_contact_force_b` 讀 4 個指尖（`*_tip`）的 `ContactSensor`（`{link}_object_s`，只過濾物件接觸），3 軸力裁在 ±20 N。`good_finger_contact` 獎勵也用同一組感測器。
- 觀測有歷史長度 5（`policy`、`proprio`、`perception`）；`SceneCfg` 預設 4096 環境、`replicate_physics=False`（多物件）；PPO 設定在 `config/kuka_allegro/agents/{rsl_rl_ppo_cfg.py, rl_games_ppo_cfg.yaml}`。
- 所以「換模型」的介面明確：換掉 `proprio.contact` 這一項（以及必要時 `good_finger_contact` 的來源），其餘不動。

## 3. 架構

新模組 `agents/tactilebot/dexsuite_taxel/`（不修改 IsaacLab 原始碼；以環境設定子類別與註冊變體疊加）。

```
Allegro 指尖幾何 ─▶ ① taxel 布局（7×8 格去四角 = 52 點／指尖，位置＋法線，指尖座標系）
                                  │
 Dexsuite 場景 ─▶ ② TaxelSensor（4 指 × 52 光線 × 4096 環境）
                    深度 d → 法向力 F_n = k·d ；切向力 F_t（相對切向速度＋摩擦錐）
                    可選：雜訊、遲滯、壞點、增益
                                  │ [4, 52, 3]
                                  ▼
                 ③ 表徵轉換層（R0–R4）─▶ proprio.contact 觀測槽 ─▶ PPO（MLP）
```

### ① taxel 布局

- 以 A4 的做法取指尖指腹曲面（URDF 推導法線、裁切、均勻取樣），再在表面上取 7×8 規則網格並去掉四角，得到每指尖 **52 個 taxel**（對應 PaXini DP-S2015-Elite 的規模；數量為設定參數）。
- 輸出每個 taxel 的位置與法線（指尖連桿座標系），存成 npy＋manifest；Allegro 四個指尖共用同一份（食指、中指、無名指、拇指各自的 mesh 若不同，逐指產生並驗證）。

### ② TaxelSensor

- 以 Isaac Lab 的光線感測器為底（`MultiMeshRayCaster` 或等價物），從「感測皮膚」上每個 taxel 沿法線發射光線，量物體穿入皮膚的深度。
- **感測皮膚偏移**：Allegro 指尖是剛體碰撞面，物體不會穿入碰撞面，所以皮膚面要比碰撞面往外偏 `skin_offset`（初版 1.5 mm，掃描 0.5–3 mm 後固定），深度才非恆為 0。
- 力的合成：`F_n = k_n · d`（勁度 `k_n` 使典型抓握落在 PaXini 法向範圍 0–25 N）；`F_t = -min(μ·F_n, c·|v_t|) · v̂_t`（`v_t` 為接觸點相對切向速度，輸出裁在 ±10 N）；量化到 0.01 N。
- 單位與語意沿用 A4 的教訓：深度沿**傾斜的 taxel 法線**量，超出最大距離的點讀 0（不是截斷）；驗證用解析模型，不用「峰值 = 穿入量」。
- 噪音選項（預設關閉，作為魯棒性附加實驗，不屬於主比較）：高斯雜訊、遲滯、壞點比例、逐 taxel 增益。

### ③ 表徵轉換層

同一份 `[4, 52, 3]` 輸出，各表徵只差這一層：

| 代號 | 表徵 | 觀測維度（每步） | 資料來源 |
|---|---|---|---|
| R0 | 無觸覺 | 0 | — |
| R1 | 官方每指尖合力（3 軸，±20 N） | 12 | **官方 ContactSensor**（基準，不經 taxel 模型） |
| R2 | 每 taxel 二值接觸 | 208 | TaxelSensor（F_n > 閾值） |
| R3 | 原始 taxel 3 軸陣列 | 624 | TaxelSensor |
| R4 | 每指尖合力＋壓力中心（CoP） | 4×(3+2)=20 | TaxelSensor 聚合 |

另有診斷組 **R1b**（TaxelSensor 對 52 點求和得到的每指尖合力）：不進排名，只用來驗證 taxel 模型與官方 ContactSensor 一致（見 §5 第 3 項）。所有表徵都經過同樣的歷史長度（5）與正規化。

## 4. 實驗矩陣

- **任務**：reorient（主）、lift（次）。
- **每組 3 個 seed**；五個表徵 × 3 seed = **每任務 15 次訓練**（R1b 另加 1 次診斷訓練，不計入）。
- 訓練設定沿用官方 `rsl_rl` PPO 與官方迭代數；所有組完全相同，只差 `proprio.contact` 與其維度。
- **指標**：成功率（固定評估集：2048 環境、固定隨機種子）、平均回合長度、達到固定成功率所需的環境步數。
- **統計**：每組報 3 個 seed 各自的數字與範圍；組間比較用 seed 平均與 bootstrap 信賴區間；**不以單一 seed 下結論**（GR00T 任務 06 的教訓：兩個 seed 就出現 46% 與 68%）。
- **算力**：Dexsuite 是無相機 RL。4090（24 GB）與 Pegasus 單張 H100 都可跑；先用短跑量測每種表徵的吞吐量與記憶體，再決定分配。H100 的 PhysX／光線感測器可行性在實作計畫的第一個任務確認（渲染已驗證可行，PhysX RL 未驗證）。

## 5. 驗證門檻（先於實作訂定，不可放寬）

1. **taxel 感測器正確性**（按壓測試，沿用 A4 的做法）：運動學平板以已知 δ 壓入 taxel 皮膚；0 < δ ≤ 3 mm 時整張深度圖與解析模型的最大誤差 ≤ 0.1 mm；δ < 0 時為零；左右（四指各自）一致。
2. **力的合成**：F_n 隨 δ 單調不減；F_t 在 `|v_t| → 0` 時趨近 0、在大速度時飽和於 μ·F_n；輸出範圍符合 PaXini（法向 0–25 N、切向 ±10 N）。
3. **與官方感測器一致**：R1b 與 R1（官方 ContactSensor）在同一批環境步中，每指尖合力的皮爾森相關係數 ≥ 0.9（接觸時間點）；不一致時先診斷（皮膚偏移、勁度）而不是調整門檻。
4. **基準重現**：R1 在 Dexsuite 上的成功率要落在官方公布／重跑的範圍內（實作前先查官方數字並跑一個 seed 確認）。重現不了就停止，不往下做比較。
5. **速度**：加入 TaxelSensor 後，4096 環境的環境步進速度不低於 R1 基準的 70%（超過則降低環境數或 taxel 數，並記錄）。
6. **R0 的合理性**：R0 的成功率要明顯低於 R1（否則該任務對觸覺不敏感，換任務或調整難度，記為裁決）。

## 6. 風險

| 風險 | 對策 |
|---|---|
| 皮膚偏移與勁度的取值影響所有 taxel 訊號 | 先掃描、再固定；以 R1b 對官方 ContactSensor 的一致性（門檻 3）把關 |
| 光線感測器在 4096 環境＋多物件下太慢 | 先量測；必要時降低環境數或 taxel 數；吞吐量門檻 5 |
| Allegro 指尖曲面與 PaXini 實體不同 | 結論只談表徵排名；README 與報告明講 |
| 官方成功率接近飽和，表徵拉不開差距 | 門檻 6；可改用較難的物件分布或 reorient 的更嚴格閾值（記為裁決） |
| R3（624 維）在 3 個 seed 下方差大 | 報範圍，不以單一 seed 判斷；必要時加 seed（先問使用者） |
| H100 上 Isaac Lab RL 不可行 | 計畫第一任務確認；退回只用 4090 |

## 7. 與後續工作的關係

- 表徵排名的結論餵給自研五指手的 PaXini 介面設計，以及之後 Dex-X、Bench2Dex 觸覺 VLA 的觸覺編碼選擇。
- taxel 模型模組若通過驗證，可被 O6 平台重用（需要另一份 spec 處理 O6 的指尖幾何）。
- 與 A4 的關係：不共用程式碼，共用**方法與驗證手法**（URDF 推導法線、解析模型當驗證基準）。

## 8. 實作前必須查證／確定的參數

- 官方 Dexsuite reorient／lift 的成功率與訓練迭數（門檻 4 的依據）。
- `ContactSensor` 在 Allegro 指尖的實際碰撞形狀與是否能放置皮膚光線的起點。
- Isaac Lab 2.3.2 光線感測器能否在 `replicate_physics=False`、多物件下對每個環境的物體 mesh 發射光線，以及記憶體與速度。
- `skin_offset`、`k_n`、μ、`c` 的初值與掃描範圍（在驗證門檻 1–3 通過後固定）。
