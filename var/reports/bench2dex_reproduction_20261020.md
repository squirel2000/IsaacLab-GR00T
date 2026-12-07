# Bench2Dex 官方 pipeline 重現報告（任務 06 `fruit_bowl_loading`）

日期：2026-10-22（初稿 2026-10-20；加入第二個訓練 seed 後更新）　狀態：**G1–G7 全部完成；每種模型各訓練並評估兩個 seed。**

官方 repo 鎖定 commit `fd90dcc625b66c2e535a8b25bcf75bc81c7b080d`；機器人 `multi_ur5_rh56dfx_with_flange`；base model `nvidia/GR00T-N1.5-3B`（snapshot `869830fc…`）。程式、指令與證據位置見 `agents/tactilebot/b2d/README.md`；逐步 ledger 見 `.superpowers/sdd/2026-10-18-bench2dex-reproduction/progress.md`。完整的彙整頁面（含圖、表、影片、決策紀錄）：https://claude.ai/artifact/DHKvcpvvBr2eq1DGLixNbJ 。

## 一句話結論

整條官方流程可以在我們的環境重現到「訓練完成並做閉環評估」。**在任務 06，官方 tactile-cross 模型沒有顯示出增益：兩個訓練 seed 的成功率是 46.0% 與 68.0%（合併 57/100 = 57.0%），同配方 non-tactile 對照組是 72.0% 與 84.0%（合併 78/100 = 78.0%）。** tactile 平均低約 21 個百分點，兩個 seed 方向一致；但同一個配方換一個訓練 seed 就會差 12 到 22 個百分點，而每組只有 2 個 seed，**這個退步是否為系統性的，目前無法確認**。

## 各 gate 結果

| Gate | 結果 | 證據（`agents/tactilebot/b2d/` 下） |
|---|---|---|
| G1 官方 sim 能起來 | PASS | `var/g1/`。`main.py` 寫死另一台機器人，只驗證場景／assets／物理；官方機器人以官方 `replay.py` replay-only 驗證 |
| G2 官方 replay 產生 RGB＋tactile | PASS | `var/g2/replay.log`。結構與官方資料一致（532 幀、6 台相機、10 個 tactile site、dtype／shape 相同） |
| G3 tactile 合理性 | PASS | `var/g3/`。我們的 replay 與官方 replay 的 tactile **逐值完全相同**（`max_abs_diff 0`） |
| G4 HDF5 稽核＋homing | PASS | `var/g4/homing.md`。100 個官方 episode 0 錯誤；homing 截斷 4–12 幀（中位數 7） |
| G5 訓練 | PASS | `var/g5/`。官方預設 20000 步、global batch 64，1 張 H100，每個約 10.2–10.6 小時，無 OOM |
| G6 在線 tactile 進到 policy | PASS | `var/g6/ablation_ckpt5000.json`。固定 seed 下輸出可重現；真實 tactile 與全零 tactile 的 action 差約 5e-4（約 0.06%） |
| G7 閉環評估 | PASS（流程與比較皆完成） | `var/g7/`，見下 |

## G7：閉環評估（4090、視窗模式、每組 50 episodes、seed 100600000…100600049）

| 模型 | 成功 | 成功率 | Wilson 95% | 掉落違規的 episode |
|---|---|---|---|---|
| A. 官方公開 non-tactile `gr00t_n15`（補上我們算的正規化統計） | 36/50 | 72.0% | [58.3%, 82.5%] | 14 |
| B1. 對照組（non-tactile，同配方），訓練 seed 42 | 36/50 | 72.0% | [58.3%, 82.5%] | 14 |
| B2. 對照組，訓練 seed 43 | 42/50 | 84.0% | [71.5%, 91.7%] | 5 |
| C1. tactile 模型，訓練 seed 42 | 23/50 | 46.0% | [33.0%, 59.6%] | 25 |
| C2. tactile 模型，訓練 seed 43 | 34/50 | 68.0% | [54.2%, 79.2%] | 12 |
| D. 同 C1，評估時 tactile 輸入全部換成零（`GR00T_TACTILE_ABLATION=zero`，patch 0003） | 25/50 | 50.0% | [36.6%, 63.4%] | 14 |

合併兩個 seed（每種 100 個 episode）：對照組 78/100 = 78.0%（區間 68.9–85.0）；tactile 57/100 = 57.0%（區間 47.2–66.3）。

### 配對比較（同評估 seed，McNemar 精確檢定，雙尾）

| 比較 | 只有前者成功 | 只有後者成功 | p | 意思 |
|---|---|---|---|---|
| B1 對 A | 10 | 10 | 1.00 | 我們的資料與流程重現了官方 non-tactile 的水準 |
| B2 對 B1（對照組換 seed） | 13 | 7 | 0.26 | 同配方換 seed：+12 pp |
| C2 對 C1（tactile 換 seed） | 17 | 6 | 0.035 | 同配方換 seed：+22 pp |
| C1 對 B1 | 6 | 19 | 0.015 | seed 42 的 tactile 低於對照組 |
| C2 對 B2 | 6 | 14 | 0.12 | seed 43 的 tactile 與對照組差距未達顯著 |
| C2 對 B1 | 8 | 10 | 0.81 | tactile seed 43 與對照組 seed 42 沒有差別 |
| C1 對 B2 | 4 | 23 | 0.0003 | 最差的 tactile 對最好的對照組 |
| D 對 C1 | 7 | 5 | 0.77 | 歸零與真實輸入沒有差別 |
| D 對 B1 | 7 | 18 | 0.043 | 歸零後仍低於對照組 |

### 各階段完成的 episode 數（共 50）

| 階段 | A 官方 | B1 對照 s42 | B2 對照 s43 | C1 tactile s42 | C2 tactile s43 | D 歸零 |
|---|---|---|---|---|---|---|
| move_bowl | 49 | 50 | 50 | 49 | 50 | 48 |
| place_apple_3 | 45 | 46 | 49 | 32 | 42 | 36 |
| place_apple_4 | 46 | 48 | 50 | 43 | 48 | 43 |
| place_banana | 44 | 40 | 47 | 25 | 38 | 31 |

### 怎麼解讀

1. **流程是對的**：對照組 seed 42 與官方公開 baseline 的成功率與逐 seed 結果完全吻合（72.0% 對 72.0%，各有 10 個 seed 互相勝負）。這同時說明先前為 A 補上的正規化統計沒有讓它失真。
2. **訓練 seed 的變異很大**：同一個配方換一個訓練 seed，對照組從 72% 到 84%（+12 pp），tactile 從 46% 到 68%（+22 pp）。這個變異與 tactile 對照組的差距在同一個量級。
3. **方向一致，但無法確認是系統性的**：兩個 tactile seed（46%、68%）都低於兩個對照組 seed（72%、84%），合併後的區間幾乎不重疊（47.2–66.3 對 68.9–85.0）。但每種只有 2 個 seed；若兩種模型沒有差別，「兩個 tactile 全部低於兩個對照組」在隨機下發生的機率是 1/6（約 17%）。以 episode 為單位的配對檢定（把 tactile 與對照組各兩個 seed 的 100 組配對合併，12 對 33，p = 0.0025）把每個 episode 當成獨立，低估了訓練的隨機變異，不能當作結論的依據。
4. **歸零診斷（只做了 seed 42）**：把 tactile 輸入換成零，成功率 50.0%，與真實輸入的 46.0% 沒有差別（p = 0.77）。所以 seed 42 的落後不是來自線上 tactile 的數值，而是那個訓練出來的模型本身。
5. **訓練 loss 不能預測閉環成功率**：兩種模型的平均 train_loss 都是 0.027 左右（tactile 0.02676／0.02657、對照組 0.02735／0.02767），成功率卻差很多，seed 之間也差很多。
6. 掉落違規的 episode 數與成功率高度相關（對照組 14／5，tactile 25／12），落後集中在抓放階段（`place_apple_3`、`place_banana`）。

### 這個任務裡 tactile 的資訊有多少

100 個官方 replay episode（共 47,328 幀）的 contact_mask 統計：右手拇指有接觸的幀占 14.3%（100/100 個 episode 都有）、左手小指 7.1%（94/100）、左手拇指 0.7%（70/100）、右手中指 0.7%（64/100）、右手食指約 0.01%（2/100），其餘 5 個感測點完全沒有接觸。tactile 在這個任務上能提供的資訊本來就不多。

### 限制

- 每種模型只有 2 個訓練 seed；seed 之間的變異與兩種模型的差距同量級，不足以做 seed 層級的檢定。
- 每組 50 個 episode，單組信賴區間約 24 個百分點寬；只測任務 06 與官方預設的 tactile 設定（post_dit／grid 2／dropout 0.3）。
- 歸零診斷只在 seed 42 的模型上做過。
- 官方 HF `policy_ckpt` 在任務 06／本機器人下只有 `act_active`、`dp`、`gr00t_n15`、`pi05`，沒有 tactile checkpoint；官方兩份 README 也沒有列出任務 06 的成功率（我們只 grep 過這兩份，沒有查論文），因此無法與作者的 tactile 數字直接對照。
- 評估時記錄的 episode 檔不含 tactile，尚未直接比對「線上 tactile 輸入」與「訓練時 tactile 分佈」。

## ACT／ACT-Tactile（任務 06，2026-10-22／23，4090 視窗模式，每組 50 episodes，seed 100600000…）

| 模型 | 成功 | 95% Wilson 區間 |
|---|---|---|
| 官方 ACT checkpoint | 37/50 = 74% | 60–84% |
| ACT s42 | 6/50 = 12% | 6–24% |
| ACT s43 | 17/50 = 34% | 22–48% |
| ACT 合併 | 23/100 = 23% | 16–32% |
| ACT-Tactile s42 | 10/50 = 20% | 11–33% |
| ACT-Tactile s43 | 16/50 = 32% | 21–46% |
| ACT-Tactile 合併 | 26/100 = 26% | 18–35% |

- 訓練：Pegasus 1×H100，官方 `train.sh` 預設（6000 epoch、batch 32、lr 1e-5、chunk 30、kl 10、hidden 512）；ACT 約 7 小時、ACT-Tactile 約 5–7 小時（GPU 與同事共用，時間不穩定）。資料為 `replay-generalization` 的 100 個 episode，訓練資料的正規化統計與官方 ACT checkpoint 的差距小於 1%。
- **我們訓練的 ACT／ACT-Tactile 都遠低於官方 ACT checkpoint（74%）**，原因尚未找到；已排除：超參數不同（與 `train.sh` 逐項相同）、資料分布不同（統計幾乎相同）、Pegasus 上缺 URDF 的警告（只影響推論時的 mimic 展開，不影響訓練）。仍可能的原因：官方 checkpoint 用了不同或更多的訓練資料、訓練流程中未發現的差異。
- **seed 間變異很大**：ACT 的兩個 seed 相差 22 個百分點（12% 對 34%）；ACT-Tactile 兩個 seed 為 20% 與 32%。兩種模型的差距（合併 23/100 對 26/100）遠小於 seed 變異，**不能下 tactile 有益或無益的結論**。
- 評估設定差異：ACT-Tactile 官方評估預設開啟 temporal aggregation（K=0.1），官方 ACT 評估為關閉，是兩者各自的官方預設。
- 任務 34（`34_fridge_wine_interhand_pour`）的官方 ACT checkpoint：9/50 = 18%（前 50 個 episode；第 51–87 個是多餘的資料，不列入）。任務 34 尚未訓練我們自己的模型。

## 第二個任務：34_fridge_wine_interhand_pour（UR5＋RH5DG2，2026-10-25／27，每組 50 episodes、seed 100600000…）

選這個任務的依據：用官方 replay 量測各任務的 tactile 接觸比例，任務 34 的接觸總量約為任務 06 的 7 倍（`agents/tactilebot/b2d/var/act/task_probe.json`）。

| 模型 | seed 42 | seed 43 | seed 44 | 合計 |
|---|---|---|---|---|
| 官方 GR00T N1.5 基準（已發布 checkpoint；正規化統計用我們的資料補上） | 9/50 = 18% | | | |
| 官方 ACT checkpoint | 9/50 = 18% | | | |
| **GR00T 對照組（同配方、無觸覺）** | 8/50 | 13/50 | 13/50 | **34/150 = 22.7%**（Wilson 95% 17–30%） |
| **GR00T 觸覺版（官方預設）** | 7/50 | 5/50 | 5/50 | **17/150 = 11.3%**（Wilson 95% 7–17%） |
| 我們的 ACT | 2/50 | 0/50 | | 2/100 |
| 我們的 ACT-Tactile | 2/50 | 0/50 | | 2/100 |

GR00T 觸覺版 vs 對照組（三個 seed、每組 150 個 episode）：
- 成功率 11.3% 對 22.7%；Fisher 精確檢定 p = 0.013。
- 以 episode 配對（同一環境 seed）：對照組成功而觸覺版失敗 24 次、反向 7 次；McNemar 精確檢定 p = 0.0033。
- 平均階段完成率（latched stage completion）：對照組 0.607、觸覺版 0.541。
- 三個 seed 中，觸覺版 s42 與對照組 s42 幾乎持平（7 對 8），s43、s44 觸覺版明顯較低（5 對 13、5 對 13）；對照組的最低 seed（8）高於觸覺版的最高 seed（7）。
- 限制：兩種檢定把 episode 當獨立樣本；seed 層級只有每組 3 個，不足以做可靠的 seed 層級檢定（Mann–Whitney 在 3 對 3 時最小雙尾 p 為 0.1）。對照組重現官方基準（22.7% 對 18%，同量級），所以訓練流程本身可靠。
- 與任務 06 同向：任務 06 的兩個 seed 也是 tactile 模型低於對照組（合併 57/100 對 78/100）。兩個任務合起來，官方預設的 tactile 配方在我們的重現中**沒有帶來好處，並且在統計上傾向較差**；原因尚未分離（可能的因素：post-DiT 融合設計、整體 dropout 0.3、tactile 輸入在這些任務的資訊量不足），需要另行決定是否檢視設計。
- ACT／ACT-Tactile 在任務 34 全面低迷（0–4%，官方 ACT 18%），我們的 ACT 訓練流程落後官方的原因仍未找到，所以 ACT 線在此任務沒有鑑別力。

資源：Pegasus 單卡 H100（GR00T 每個約 9–10.5 小時，約 73 GB）、4090 視窗模式評估每組約 1.6–1.9 小時；所有遠端 checkpoint 都已下載、逐檔核對 sha256 後刪除。

## 與官方流程不同之處（全部記錄在案）

| 項目 | 內容 | 影響 |
|---|---|---|
| patch 0001／0002 | 只改路徑與環境啟動（base model 路徑、conda／venv） | 不改 architecture、不影響 checkpoint 相容 |
| patch 0003 | 評估端 `GR00T_TACTILE_ABLATION=zero` 開關（預設關閉，只在評估時把 tactile 輸入換成零） | 不改 architecture、不碰訓練與 checkpoint；官方 tactile 測試 54 個全過 |
| 官方 baseline 的正規化統計 | 公開 checkpoint 缺 `experiment_cfg/metadata.json`，以我們資料補上 | 對照組（用自己的統計）得到相同成功率，顯示影響不大 |
| 評估環境 | wrapper 目錄＋`USE_UV=true` 取代官方預期的 conda 環境名；`OMNI_KIT_ACCEPT_EULA=YES` 略過互動式 EULA 提示 | 不改官方檔案 |
| 對照組的 `gr00t` 來源檢查 | 防止同名套件被 tactile 版本取代 | 只加強對照組的有效性 |

## 資源與耗時

- 訓練：Pegasus 1×H100 PCIe 80 GB，約 73 GB、1.9 s/step；已完成 4 個：tactile s42 10.5 小時、s43 10.6 小時，對照組 s42 10.3 小時、s43 10.2 小時。官方配方在 24 GB 的 4090 會 OOM（已驗證）。依使用者要求，第二個 seed 階段只占用一張 GPU（另一張留給同事）。
- 閉環評估：4090 視窗模式，每 episode 2–3 分鐘，GPU 約 14 GB，每個 50-episode 評估約 2 小時；共 6 組完整評估。
- 資料：assets 19 GB（52,764 個檔案）、teleop 100 episodes、base model 5.1 GB、每個 checkpoint 7.1 GB。

## 可選的後續（需要另行決定）

1. **再各加 2 個訓練 seed**（共每種 4 個）：這是唯一能在 seed 層級判斷「tactile 是否系統性較差」的做法（各約 10.5 小時 H100 加 2 小時評估）。
2. 各組加到 100 個 episode，縮小單一模型的信賴區間（每組多約 2 小時）。
3. 換一個接觸資訊更豐富的任務再做同樣的 2 seed × 2 配方比較。
4. 檢視 tactile 版訓練設計（fusion 位置、整體 dropout 0.3、post_dit）；這已超出「照官方預設重現」的範圍，需要另外決定。
5. 記錄線上 tactile 並與訓練分佈比對（約 2 小時、4090）。
