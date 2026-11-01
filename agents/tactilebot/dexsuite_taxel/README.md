# dexsuite_taxel — Dexsuite 上的 PaXini 類 taxel 模型與觸覺表徵比較（B1）

在 Isaac Lab v2.3.2 的 Dexsuite（Kuka＋Allegro）上，把「每指尖一個 ContactSensor」的觀測換成類 PaXini PX-6AX 的 3 軸 taxel 陣列，用 RL（PPO，RSL-RL）比較五種觸覺表徵對成功率的影響。
Allegro 只是替身：結論談「表徵優劣」，不是自研手的絕對成功率。**不修改 IsaacLab 與官方 Bench2Dex 的任何檔案。**

設計：`docs/superpowers/specs/2026-10-22-b1-paxini-taxel-dexsuite-design.md`　計畫：`docs/superpowers/plans/2026-10-22-b1-paxini-taxel-dexsuite.md`　證據：`var/`

## 表徵

| 代號 | 內容 | 維度（單步，歷史長度 5 另乘） |
|---|---|---|
| R0 | 無觸覺 | 0 |
| R1 | 官方每指尖合力（官方 ContactSensor） | 12 |
| R2 | 每 taxel 二值接觸 | 208 |
| R3 | 原始 taxel 3 軸陣列 | 624 |
| R4 | 每指尖合力＋壓力中心（CoP） | 20 |
| R1b | taxel 求和合力（涵蓋範圍同 taxel 貼片；沒有 R1 的 ±20 N 觀測裁切，但有每 taxel 的 25/10 N 範圍裁切與 0.01 N 量化；比較表徵時的公平對照，也是 taxel 模型的一致性檢查） | 12 |

## 感測器模型（實作時的重要裁決，見 ledger 與 spec 的差異）

- **taxel 位置**：每指尖 8×8 網格去四角 = 52 個，布在 Allegro BioTac `link_3` 碰撞膠囊（半徑 7.5 mm、軸沿 +x 並繞 +z 轉 19°）的整圈（±157.5°）表面；Cube 基部不在貼片內。
- **深度**：官方 `TacmapSensor`（唯讀引用，`class_type=TacmapSensor` 必須明確指定）從比碰撞面外偏 `skin_h`（預設 1.5 mm）的皮膚面沿朝內法線發射光線；物體進入皮膚層才有深度（深度 = 穿入量 / cos θ，超過最大距離讀 0）。
- **力**：剛體指尖上 `k·深度` 會在接觸時飽和成 `k·skin_h` 而與實際接觸力脫鉤（實測與官方 ContactSensor 的相關 ≈ 0），所以改成**把官方每指尖淨接觸力依皮膚深度分配到各 taxel**（resultant 守恆），再裁到 PaXini 範圍（法向壓入 0–25 N、切向 ≤10 N）並量化 0.01 N；被遮罩的四角 taxel 先剔除再分配（不吸收力）。**切向分量只是淨接觸力在各 taxel 切平面上的投影：`force_matrix_w` 只含法向接觸力，沒有摩擦或剪切（要有真正的剪切需另外開 `track_friction_forces`，本期未做），所以 R3 的「3 軸」不含滑動資訊。**`taxel_force.synthesize`（k·depth 的局部模型）保留但未使用。
- **涵蓋率**：貼片只涵蓋約 56–75% 的官方接觸事件（其餘接觸在貼片以外，taxel 表徵看不到）；所以 R1（整個連桿的力）與 R2–R4 同時差在「表徵」與「涵蓋」，R1b 才是同涵蓋的合力對照。

## 目錄

| 路徑 | 內容 |
|---|---|
| `configs/taxel.yaml` | 指尖形狀、網格、皮膚、力參數、四指連桿 |
| `layout.py`、`assets/` | taxel 位置／法線（官方 72×72 npy 格式：mm、朝內法線、`[::9, ::9]` 即 8×8） |
| `taxel_force.py`、`oracle.py` | 力分配與量化（純 torch）、平板按壓的解析深度基準（純 numpy） |
| `representations.py`、`taxel_obs.py` | R2/R3/R4/R1b 轉換、讀感測器的 ObsTerm |
| `env_cfg.py`、`register.py` | 環境變體工廠與 gym 註冊（`Isaac-Dexsuite-Kuka-Allegro-{Reorient,Lift}-{R0,R1,R2,R3,R4,R1b}-v0`） |
| `press_test.py`、`check_press.py` | 按壓測試（Isaac，headless）與驗收 |
| `train_taxel.py`、`eval_policy.py`、`analyze.py` | 訓練、評估、彙整 |
| `scripts/` | 先導、冒煙、門檻、`run_matrix.sh` |
| `var/` | 證據（先導報告、按壓測試、門檻、訓練／評估紀錄） |

## 步驟（工作目錄為 repo 根目錄）

環境：`env_dexsuite`（`env_b2d` 的複製＋isaaclab_assets/tasks/rl 可編輯安裝＋rsl-rl-lib 3.1.2 等；之後 `pip install` 必須用 `-c` 釘住 torch/numpy 並加 `--no-deps`，否則 torch 會被升級而壞掉）。

```bash
PY=/home/asus/miniforge3/envs/env_b2d/bin/python
$PY -m pytest agents/tactilebot/dexsuite_taxel/tests -q -p no:cacheprovider        # 單元測試
$PY agents/tactilebot/dexsuite_taxel/layout.py                                       # 產生 taxel 資產
bash agents/tactilebot/dexsuite_taxel/scripts/press_all.sh                           # 四指按壓測試（約 4 分鐘）
$PY agents/tactilebot/dexsuite_taxel/check_press.py                                  # 按壓驗收
bash agents/tactilebot/dexsuite_taxel/scripts/smoke_all_arms.sh                      # 六個表徵冒煙（每表徵一個行程）
# 訓練與評估（長時間，先確認迭代數／seed／GPU）：
bash agents/tactilebot/dexsuite_taxel/scripts/run_matrix.sh <gpu> <Reorient|Lift> <iters|full> R1:1 R1:2 R1:3 ...
$PY agents/tactilebot/dexsuite_taxel/analyze.py                                      # 彙整 var/eval → var/RESULTS.md
```

## 已知限制

- Allegro 是替身，感測面是碰撞膠囊的近似，不含真實 PaXini 校準。
- `body_lin_vel_w` 不用於力（力由官方 ContactSensor 淨力分配），所以沒有滑動速度近似問題；切向力來自淨接觸力的切向分量。
- **R4 的 CoP 座標**用（沿手指的距離、繞手指的弧長），不是投影到平均法線平面（整圈布局的平均法線等於手指軸，投影會讓所有列塌成同一點）。
- **評估在最終 ADR 難度（重力與觀測雜訊全開）進行**，與官方 `*_PLAY` 設定一致；每個環境只計第一個回合，避免提早結束的環境重複計入失敗。訓練的前期 ADR 難度為 0（零重力、無雜訊），所以短訓練的成功率不能代表最終難度下的表現。
- **按壓測試的限制**：感測器的幾何由 `press_test.py` 以平板驗證（含 `--plate_dir pad` 壓圓柱面 taxel），但平板碰撞關閉、法向與參考高度取自同一份 npz，所以它驗證「感測器實作與解析模型一致」，不驗證「taxel 殼面與實際碰撞膠囊一致」（後者以量測的膠囊參數為依據）。
- **門檻 3 是一致性與涵蓋檢查**：taxel 力是官方淨接觸力的重分配，合力守恆是設計結果；有內容的部分是涵蓋率（貼片看到多少官方接觸事件）與符號。
- 官方 Dexsuite 沒有公布的成功率可對照，基準重現以「R1 訓練出非平凡成功率」代替（見 `var/gates/GATES_REPORT.md`）。
- 同一個 Isaac 行程內第二次建環境會卡住，所以冒煙、訓練、評估都是一個行程一個設定；`simulation_app.close()` 也可能卡住，腳本以 `os._exit(0)` 結束。
- 3 個 seed 只能給範圍，不是顯著性檢定。

## 遠端與清理

若在 Pegasus 跑，結束後依「清理規則」下載、核對大小與雜湊、再用明確路徑刪除遠端 checkpoint 與結果。
