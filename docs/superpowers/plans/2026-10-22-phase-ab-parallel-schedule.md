# Phase A／B 雙機並行排程（asus-4090 ＋ Pegasus 一張 GPU）

日期：2026-10-22　性質：資源排程計畫（不是實作計畫）。目標：讓兩台機器的 GPU 持續有工作，縮短 Phase A／B 的剩餘時程。T＝這份計畫開始的時間。

## 限制（來自使用者與已踩過的坑）

- Pegasus 只用一張 GPU（另一張留給同事）；`/data` 是共用磁碟，曾經 100% 滿，我們的占用要壓低。
- 遠端的 checkpoint 與訓練結果在「結束、下載並驗證、不再需要」之後一定要清除（記憶：`pegasus-cleanup-rule`）；監看用 `pg get` 輪詢 log，不要用 `pg run`（會殘留 kernel）。
- asus-4090 的模擬一律視窗模式；同時最多 2 個 GPU 工作。
- 不自動串接有風險的步驟；不 `git commit`；新的子專案先有設計與核准。

## 兩台機器各適合什麼

| | 適合 | 不適合／未驗證 |
|---|---|---|
| **asus-4090（24 GB）** | Isaac 閉環評估（需要渲染，已驗證）；開發與小測試；ACT 評估每個約 10.7 GB，可能可兩個並行（待實測） | 官方 GR00T 與 ACT 的完整訓練（記憶體不夠） |
| **Pegasus H100（80 GB，一張）** | 訓練（GR00T 約 73 GB、ACT 約 37 GB、ACT-Tactile 約 40 GB，一次一個）；不需要相機的 Isaac Lab RL（無 RT 核心也能跑 PhysX） | Isaac 相機渲染在 H100 上**尚未驗證**（H100 沒有 RT 核心）；共用磁碟空間緊 |

## 現況（T）

| 位置 | 正在做 |
|---|---|
| 4090 | 官方 ACT checkpoint 在任務 06 的 50-episode 評估（約 64% 於第 25 個 episode，快結束） |
| Pegasus GPU1 | ACT／ACT-Tactile 訓練佇列：ACT s42 → ACT-Tactile s42 → ACT s43 → ACT-Tactile s43（官方預設 6000 epoch；ACT 實測約 2.6 小時，ACT-Tactile 預估約 3 小時，合計約 11 小時） |

## 瓶頸分析

- Pegasus 的 ACT 佇列約 11 小時；4090 要評估 4 個新模型（各約 2 小時）加上新任務的 baseline，**4090 會比 Pegasus 更晚做完**。縮短時程的重點是：(a) 評估流水線化（每個模型一訓練完就下載、評估）、(b) 兩個評估並行、(c) 如果 H100 渲染可行，讓 Pegasus 也跑評估。

## 工作流

| 編號 | 工作 | 機器 | 預估 | 依賴 |
|---|---|---|---|---|
| W1 | ACT／ACT-Tactile 訓練佇列（任務 06，各 seed 42、43） | Pegasus | 約 11 小時（進行中） | 無 |
| W2 | 評估 W1 的四個模型＋官方 ACT（各 50 episode）；ACT-Tactile 離線消融（正常／歸零／時間打亂） | 4090 | 各約 2 小時；流水線 | 每個模型訓練完成 |
| W3 | **下一個驗證任務：`34_fridge_wine_interhand_pour`（UR5＋RH5DG2）** | 4090＋Pegasus | 見下 | 使用者核准 |
| W4 | **H100 渲染測試**（Pegasus 上的 Isaac Sim 5.1 headless，開相機跑一個 episode） | Pegasus | 約 30 分鐘 | 與 W1 同卡並行（小記憶體，短暫） |
| W5 | A4 曲面感測器模組（用 Bench2Dex 的 `tools/asset/gen_tacmap_npy.py` 流程產生 GF515／DM-Tac FM 的 TacMap） | 4090（CPU 為主） | 數天（含外部依賴） | 廠商提供 STEP／SDK；使用者核准設計 |
| W6 | B1 Dexsuite＋PaXini taxel 模型與 RL | Pegasus（headless）或 4090 | 數天 | 使用者核准設計；H100 上 Isaac Lab 可行性 |
| W7 | A3 GR00T N1.7 tactile token；N0-VTLA／FTP-1 | Pegasus | 各約 10 小時以上 | 先看 W2、W3 結果；N1.7 程式碼需重新取得；一張 GPU 放不下 N0／FTP-1 的全參數微調 |

### 為什麼 W3 選任務 34

用 3 個官方 replay episode 量測每個任務的 tactile 接觸（各感測點有接觸的幀比例）：任務 06 的接觸總量只有 0.22，是最少的幾個之一；任務 34 的總量是 1.53，10 個感測點中有 9 個接觸比例超過 1%（7 個超過 5%），而且與我們已驗證的 UR5 手臂相同、只換手（RH5DG2）。其他接觸豐富的候選是 `79_bimanual_piano_melody`（1.26）、`73_jigsaw_puzzle_assembly`（1.05，Sharpa 手）、`03_wine_glass_plate_balance`（1.02）。五個候選任務都有官方 ACT 與 GR00T baseline checkpoint。證據：`agents/tactilebot/b2d/var/act/task_probe.json`。

### W3 的分步（每步都可先小規模驗證）

1. 本機下載任務 34 的 replay 資料（18.1 GB，當作 anchor 與稽核用）；跑 `b2d_audit` 稽核。
2. 4090 上評估**官方 ACT checkpoint 在任務 34**（約 2 小時）：同時驗證新機器人（RH5DG2）的評估流程可用，並得到官方 baseline。
3. Pegasus 直接從 HF 下載任務 34 資料（不經上傳通道，約 18 GB，磁碟緊，下載前先清理）。
4. 訓練 ACT 與 ACT-Tactile（各 2 個 seed）與 GR00T（2 個 seed，各約 10.5 小時）；評估。是否三種都做，看 W2 的結果決定。

## 時間軸（4090 與 Pegasus 的佇列）

```
Pegasus GPU1 : [ACT s42 2.6h][ACT-Tac s42 ~3h][ACT s43 2.6h][ACT-Tac s43 ~3h] → 下一批（見下）
4090         : [官方ACT@06 收尾]→[官方ACT@34 2h]→[ACT s42 2h]→[ACT-Tac s42 2h]→[ACT s43 2h]→[ACT-Tac s43 2h]
T+0 …………… T+2.6 ………… T+5.6 ………… T+8.2 ………… T+11.2
```

- 4090 的佇列依「模型就緒的順序」排，空檔（等模型的時候）用來做 W3 的步驟 1、2 與 W5 的前置研究。
- 若兩個 ACT 評估（約 10.7 GB × 2）可以並行，4090 佇列可縮短約一半；先用兩個已就緒的模型實測 GPU 記憶體與速度，再決定。
- 若 W4 證明 H100 能渲染，Pegasus 在訓練的空檔也能跑評估，4090 的瓶頸大幅縮小。

### Pegasus 在 W1 之後（約 T+11 小時）接什麼

依序候選（需要使用者決定，不預先自動啟動）：任務 34 的 ACT／ACT-Tactile／GR00T 訓練（W3）；或 B1 的 RL（W6）；或 W7。這個決定應在 W2 的前兩個結果（ACT s42 與 ACT-Tactile s42）出來之後做，約在 T+8 小時。

## 需要使用者核准的項目

1. 任務 34 作為第二個驗證任務（W3 步驟 1–3：下載資料、官方 ACT 評估；步驟 4 之後再問）。
2. H100 渲染測試（W4，約 30 分鐘，與 W1 同卡短暫並行）。
3. 兩個評估在 4090 上並行（先實測再決定，記憶體不足就維持單一）。
4. 開始 W5（A4）與 W6（B1）的設計討論（先 brainstorming 與 spec，不寫實作）。

## 清理協定（每個遠端工作結束時）

1. 下載結果與 checkpoint 到本機，以檔案大小與（模型）safetensors 標頭驗證。
2. 確認本機副本完整、不再需要遠端副本後，用明確路徑 `rm -rf`（先 `ls`／`du` 看過目標，不使用萬用字元）。
3. 報告釋放了多少空間；保留的輸入（venv、base model 快取、teleop 資料）要說明。

## 風險

| 風險 | 對策 |
|---|---|
| Pegasus `/data` 共用且接近滿 | 嚴格依清理協定；新任務資料下載前先確認剩餘空間 |
| 4090 成為瓶頸 | 流水線＋並行評估＋H100 渲染測試 |
| 官方 ACT-Tactile 程式還有未發現的問題（已發現一個語法錯誤） | 本機 CPU smoke 已通過；長訓練前看前幾分鐘的 loss 與速度 |
| 單一 seed 不足以下結論（GR00T 的教訓） | 每種模型至少 2 個 seed，結論以兩個 seed 的範圍表達 |
| 外部依賴（感測器 STEP／SDK、PaXini 規格、N1.7 程式碼） | 在計畫中標明，不阻塞可先做的部分 |
