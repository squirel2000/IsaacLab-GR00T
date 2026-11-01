# Tactile Phase A 結果報告：UniVTAC 必要性驗證（Gate A1）

- 日期：2026-10-15　分支：`feature/tactile`　機器：asus-4090（RTX 4090、driver 580.178.04）
- Spec：`docs/superpowers/specs/2026-10-12-tactile-phase-a-univtac-design.md`　Plan：`docs/superpowers/plans/2026-10-12-tactile-phase-a-univtac.md`
- 數字由 `agents/tactilebot/var/results/` 的 `episodes.jsonl` 產生。各組成功率的信賴區間為 Wilson 95%；「差距」的區間用兩組比例的常態近似（Wald），比例接近 0% 或 100% 時偏窄，僅供參考。

## 1. 結論

**Gate A1 判定：暫緩採購（hold）。**依 spec §7：兩個插入任務在 C1（遮擋）下，觸覺組與 vision-only 的差距都小於 5 個百分點（insert_hole +1，insert_tube +3），負對照 lift_can 的差距在 ±5 個百分點內（−3）。

- 在 UniVTAC 的三個任務與官方 ACT＋觸覺編碼器策略下，**模擬中看不出觸覺的必要性**：沒有任何條件達到 Gate 的標準（差距 ≥15 個百分點且兩組信賴區間分離）。
- 差距在統計上勉強不為零的只有兩處：insert_hole 乾淨條件（本次 100 個 episode 為 +8、區間含 0；與 A1a 合併 150 個 episode 為 +12，見第 3 節）與異常的 insert_tube C4（+9，區間 [+1, +17]，見第 4 節）。insert_tube 乾淨條件沒有差距（−2），lift_can 負對照也沒有（−3）。
- 遮擋視覺（C1）時，insert_hole 與 lift_can 兩組都掉到約 0%（觸覺救不回來）；insert_tube 從 72–74% 降到 43–46%，大幅下降但沒有崩，兩組幾乎一樣。位置雜訊（C2）與影像降級（C4）也沒有出現達到 Gate 標準的差距。
- 這個結論**只適用於這類策略與這三個任務**。三個任務的視覺資訊都很充足，不是最能凸顯觸覺價值的任務。官方真機實驗顯示增益較大（43%→68%），所以不能由此推論真機也沒有增益。

## 2. 流程驗證

在 Isaac Sim 4.5 上，我們的 harness 用官方 checkpoint 得到的成功率，與官方 log 的數字落在彼此的信賴區間內。官方 log 使用同一組 seed（1000000–1000099），所以也列出官方在**相同前 50 個 seed** 上的結果：

| 任務 / 組別 | 我們（A1a，50 個） | 官方（100 個） | 官方（同樣前 50 個 seed） | 逐 seed 結果一致 |
|---|---|---|---|---|
| insert_hole / vision_only | 8/50 = 16% (8%–29%) | 19/100 = 19% | 12/50 = 24% | 40/50 |
| insert_hole / univtac | 18/50 = 36% (24%–50%) | 39/100 = 39% | 19/50 = 38% | 39/50 |
| insert_tube / vision_only | 33/50 = 66% (52%–78%) | 69/100 = 69% | 38/50 = 76% | 31/50 |
| insert_tube / univtac | 37/50 = 74% (60%–84%) | 64/100 = 64% | 34/50 = 68% | 39/50 |
| lift_can / vision_only | 16/50 = 32% (21%–46%) | 30/100 = 30% | 17/50 = 34% | 43/50 |
| lift_can / univtac | 17/50 = 34% (22%–48%) | 29/100 = 29% | 14/50 = 28% | 39/50 |

- **增益方向只有 insert_hole 與官方一致**（我們 +20、官方同 seed +14）。insert_tube（我們 +8、官方同 seed −8）與 lift_can（我們 +2、官方 −6）方向相反，但差距都遠小於雜訊。
- 同一個 checkpoint、同一個 seed，我們與官方 log 逐 seed 的成功／失敗只有 62%–86% 一致，代表評估本身有隨機性（物理與渲染的非決定性）。
- 另外，用**我們自己的訓練流程**在 4.5 的 lift_can 資料上訓練 vision_only，評估得 16/50 = 32%（區間 21–46%；官方 30%）。這支持「vision-only 的資料處理、手腕相機處理與訓練」是正確的；**觸覺／預訓練 encoder 的訓練路徑沒有被這個實驗驗證**。

## 3. A2 壓力測試（Isaac Sim 4.5，官方 vision_only 與 univtac checkpoint，每格 100 episodes）

條件：C0 乾淨；C1 遮擋接觸區域；C2 孔位底座的起始位置額外雜訊（±4 mm、±5° yaw）；C3 小間隙（UniVTAC 沒有間隙參數，不支援，N/A）；C4 影像降為 1/2 解析度並延遲 1 步。

| 任務 | 條件 | vision_only | univtac（觸覺） | 差距（pp） | 差距 95% 區間 | 信賴區間分離 |
|---|---|---|---|---|---|---|
| insert_hole | C0 | 21/100 = 21% (14%–30%) | 29/100 = 29% (21%–39%) | +8 | [-4, +20] | 否 |
| insert_hole | C1 | 0/100 = 0% (0%–4%) | 1/100 = 1% (0%–5%) | +1 | [-1, +3] | 否 |
| insert_hole | C2 | 21/100 = 21% (14%–30%) | 27/100 = 27% (19%–36%) | +6 | [-6, +18] | 否 |
| insert_hole | C4 | 15/100 = 15% (9%–23%) | 20/100 = 20% (13%–29%) | +5 | [-6, +16] | 否 |
| insert_tube | C0 | 74/100 = 74% (65%–82%) | 72/100 = 72% (63%–80%) | -2 | [-14, +10] | 否 |
| insert_tube | C1 | 43/100 = 43% (34%–53%) | 46/100 = 46% (37%–56%) | +3 | [-11, +17] | 否 |
| insert_tube | C2 | 58/100 = 58% (48%–67%) | 49/100 = 49% (39%–59%) | -9 | [-23, +5] | 否 |
| insert_tube | C4 | 85/100 = 85% (77%–91%) | 94/100 = 94% (88%–97%) | +9 | [+1, +17] | 否 |
| lift_can | C0 | 46/100 = 46% (37%–56%) | 43/100 = 43% (34%–53%) | -3 | [-17, +11] | 否 |
| lift_can | C1 | 0/100 = 0% (0%–4%) | 0/100 = 0% (0%–4%) | 0 | — | 否 |

insert_hole 乾淨條件把 A1a（50）與 A2（100）兩批不同 seed 合併（150 episodes）：vision_only 29/150 = 19% (14%–26%)、univtac 47/150 = 31% (24%–39%)，差距 +12 pp，95% 區間 [+2, +22]。

**C2 實際測的是什麼**：C2 的 patch 只移動孔位底座（`_reset_actors` 只設定 slot 的位姿）。同一次 `reset()` 裡，腳本式的 `pre_move` 會依**真實（已被擾動的）孔位**把夾著的方塊帶到孔位上方，所以額外的位置雜訊在策略接手之前就被補償了（insert_hole 的 `pre_move` 會把孔位的姿態重設為單位旋轉，依程式碼，額外的 yaw 則不會被補償）。因此 C2 **不是「目標位置不確定」的測試**，主要是改變整個場景在畫面裡的位置，不要把 C2 的結果解讀成對位置誤差的強健性。

## 4. 需要注意的異常與限制

1. **C4 會系統性改變 episode 的行為，insert_tube 在 C4 下反而變好**（vision_only 74%→85%，univtac 72%→94%）。評估沒有出錯，成功的 episode 用更少的動作完成，撞步數上限的也更少。
   - insert_tube 平均動作數：vision_only 192→149、univtac 206→157；撞 300 動作上限的 episode：10→3、14→3。
   - insert_hole 也有同樣的行為變化（平均動作數 vision_only 188→165、univtac 223→185；撞上限 6→0、11→1），但成功率是**下降**的。
   - 原因未確定。一個推測是 ACT 的 temporal aggregation 對影像細節過度反應，粗糙加延遲的影像像低通濾波；但 insert_hole 的結果顯示這不是單純「變好」。可拆成「只降解析度」與「只延遲」兩個條件各跑一次來區分。這不影響 Gate A1：該條件的差距只有 +9 個百分點，未達 15。
2. **跨 seed 區塊的絕對數字不穩**：lift_can 乾淨條件在 A1a（seed 1000000–，50 個）是 32%/34%，在 A2（seed 2000000–，100 個）是 46%/43%。同一個區塊內兩組使用相同的初始條件（配對設計），但逐 seed 結果並不可重現（見第 2 節），而本報告的區間沒有使用配對分析，所以只把結果當成大小的參考。
3. **C2 的 patch 作用已驗證**（評估記錄中的雜訊擴大次數與 episode 數一致：100 對 100，乾淨條件為 0），但它擾動的是孔位底座並被 `pre_move` 補償，見第 3 節。
4. **C1 是一個大的固定遮擋框**（蓋住物件、夾爪指尖與孔位，手腕相機只被部分遮住）。insert_hole 需要視覺來找孔位，觸覺只在接觸後才有資訊，所以兩組一起崩是預期中的。這測的是「視覺失效時觸覺能否接手」，不是「觸覺能否提升精細對齊」。

## 5. Isaac Sim 5.1 的結果（不用於判斷觸覺）

在 5.1 重新訓練（50 筆示範、4,000 步，單一訓練 seed，同一份流程）：

| 任務 | vision_only | tactile（無預訓練） | univtac（預訓練 encoder） |
|---|---|---|---|
| insert_hole | 11/100 = 11% (6%–19%) | 21/100 = 21% (14%–30%) | 7/100 = 7% (3%–14%) |
| insert_tube | 5/100 = 5% (2%–11%) | 12/100 = 12% (7%–20%) | 2/100 = 2% (1%–7%) |
| lift_can | 0/100 = 0% (0%–4%) | 1/59 = 2% (0%–9%) | 未完成 |

在 5.1 上，用頭部＋手腕相機的任務（insert_tube、lift_can）幾乎全崩（官方 4.5 為 64–74% 與 29–34%）。診斷 B1（只用頭部相機重訓，單一 seed）：
- lift_can vision_only：4/50 = 8% (3%–19%)
- insert_tube vision_only：13/50 = 26% (16%–40%)

拿掉手腕相機後部分回升，但仍遠低於 4.5。目前的假設是 5.1 有兩個問題（手腕相機的資料或影像會拖累策略；5.1 的任務或資料本身也較難），但這只來自單一訓練 seed，B1 與 A1b 的評估 seed 區塊也不同，**根因未分離**。
5.1 上 univtac（預訓練 encoder）比 vision_only 低的原因也未確定：官方 README 說 checkpoint 與 encoder 是針對 4.5 資料，兩版資料不相容，這是一個假設；但觸覺 encoder 載入與訓練的路徑沒有在 4.5 上獨立驗證過。**因此 5.1 的結果不用於任何必要性判斷。**

## 6. 建議的下一步

1. **不要為了這三個任務追加訓練 seed。**官方自己的資料就顯示增益只出現在 insert_hole，我們的壓力測試也沒有找到觸覺有決定性優勢的情境。
2. **改用視覺資訊本質上不足的任務來驗證觸覺的必要性**：OpenViTac 的性質辨識（重量、硬度、粗糙度）、易碎物抓取。這類任務視覺無法完成，是觸覺價值最明確的地方。OpenViTac 目前只支援 Isaac Sim 4.5、沒有 LICENSE，權重尚未釋出，可以先把個別任務移植到 UniVTAC 的 4.5 環境。
3. **採購**：依 Gate A1，在 2 的結果出來之前，建議不要為夾爪視觸覺追加大量採購；已有的 GF515／DM-Tac FM 可繼續保留給靈巧手的 Phase B 使用。（這是依據模擬結果的判斷，不是數據可以直接證明的結論。）
4. （選配）拆分 C4，確認 insert_tube 變好是降解析度還是延遲造成；約 5–6 小時 GPU。

## 7. 重現與檔案

```bash
cd agents/tactilebot/harness
conda run -n env_gr00t --no-capture-output python sweep.py configs/a1a.yaml        # 官方 ckpt，4.5，50 episodes
conda run -n env_gr00t --no-capture-output python sweep.py configs/a2_45.yaml      # 壓力測試，4.5，官方 ckpt，100 episodes
conda run -n env_gr00t python summarize.py --exp a2_45 --gate-variant univtac       # 寫到 var/summary_a2_45.md，不會動到這份報告
conda run -n env_gr00t python gate_report_a2_45.py --out ../../../var/reports/tactile_phase_a_gate_20261015.md --force   # 重新產生本報告
```

- 結果：`agents/tactilebot/var/results/{a1a,a1b,a1c_own_train_45,b1_head_only_51,a2_45}/`
- 版本與雜湊：`agents/tactilebot/var/software_manifest.json`；對 UniVTAC 的修補：`agents/tactilebot/patches/`
- 過程中遇到的問題與判斷：`.superpowers/sdd/2026-10-12-tactile-phase-a-univtac/progress.md`
