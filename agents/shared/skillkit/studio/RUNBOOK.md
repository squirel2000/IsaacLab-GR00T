# Skill Studio 操作手冊

照順序做，可以把一個任務從 S0（接收）帶到 S8（登錄）。範例是 `openarm-o6-pack-m2-pouch`：右手捏起 M.2 螺絲袋，放進托盤。
按鈕名稱以中文介面為準，用「」標示。

- [0. 啟動與停止](#0-啟動與停止)
- [1. 三個通用規則](#1-三個通用規則)
- [2. S0 接收](#2-s0-接收)
- [3. S1 預檢](#3-s1-預檢)
- [4. S2–S6 簽核](#4-s2s6-簽核)
- [5. S7、S8](#5-s7s8)
- [6. 收尾：檢查與 commit](#6-收尾檢查與-commit)
- [7. 復原](#7-復原)
- [8. 選用：Claude 草擬與留言](#8-選用claude-草擬與留言)
- [9. 疑難排解](#9-疑難排解)

---

## 0. 啟動與停止

**先練習一次（建議）。** 練習用的提案和簽核放在 `/tmp/studio-practice`，不會混進正式紀錄。
任務卡仍是同一份，練習完要照[第 7 節](#7-復原)還原。

```bash
cd /home/asus/Gits/IsaacLab-GR00T/agents/shared/skillkit/studio && STUDIO_STATE_DIR=/tmp/studio-practice conda run --no-capture-output -n env_isaaclab python -m studio serve --port 8765 --config ../var/studio/config.yaml
```

**正式操作：**

```bash
cd /home/asus/Gits/IsaacLab-GR00T/agents/shared/skillkit/studio && conda run --no-capture-output -n env_isaaclab python -m studio serve --port 8765 --config ../var/studio/config.yaml
```

1. 終端機出現 `Uvicorn running on http://127.0.0.1:8765` 就是啟動完成。
2. 開 <http://127.0.0.1:8765/?lang=zh>。只有本機能連；從其他電腦看，用下方的 SSH 轉接。
3. 停止：在該終端機按 `Ctrl+C`。已核准的內容都在檔案裡，重開後會接著上次的進度。

**從其他電腦看。** Studio 沒有登入機制，能開頁面的人就能改任務卡、執行 AI 草擬，所以只接受本機連線，`--host` 也只收本機位址。
在另一台電腦的終端機執行下面的指令，保持開著，再用那台電腦的瀏覽器開 <http://127.0.0.1:8765/?lang=zh>：

```bash
ssh -N -L 8765:127.0.0.1:8765 asus@192.168.32.185
```

兩端的連接埠要相同，8765 被占用時兩邊一起換。

`../var/studio/config.yaml` 是這台機器的設定，不進 git。換機器時從 `config.example.yaml` 複製一份，再填 `packing.usd`（讀物件尺寸和質量用）。

## 1. 三個通用規則

1. **所有修改都先變成提案。** 按下寫入、接受、回答或記錄後，右側會開啟提案，列出檔案差異和「套用後的檢查」。
   看過差異，確認是 0 錯誤，再按「核准並寫入」；不要就按「駁回」並填原因。第一次核准會問核准人，之後會記住。
2. **一次處理一份提案。** 核准後按「關閉」，再做下一項。
3. **階段狀態**在頁面上方的 S0–S8 列。「待你處理」表示輪到你，「鎖定」表示前面的階段還沒通過。

## 2. S0 接收

總覽頁「等你處理」那一列按「開啟」，會直接進到 S0。

**新任務**先用指令建立資料夾，重新整理頁面後就會出現在左側的任務選單：

```bash
cd /home/asus/Gits/IsaacLab-GR00T && conda run -n env_isaaclab python agents/shared/skillkit/tools/skillkit.py new agents/openarm-agentbot <任務名稱> --verb pick
```

新任務的卡片全是待填的範本，先填「機器人」和示範檔路徑，圖示才畫得出來。

### 2.1 標註示範

分頁「標註示範 · 0/5」。系統已依訊號草擬 5 個階段，你要逐段確認。

1. 「示範影片」選一個成功回合，預設是 `0_30000`。中途更換會重新產生草稿。
2. 看影片。按「播放」，或點時間軸跳到該格。
3. 邊界不對就拖拉時間軸上的分隔線。需要更細時，用「在此切分步驟」、「在此切分階段」或「加上 anchor」。
4. 看「完成條件」和「時限」，再按「確認這一段」。畫面會自動跳到下一段。

| 階段 | 完成條件（草稿） | 303 個成功回合中成立 | 目前時限 | 最慢的成功回合 | 按「1.5 倍」後 |
|---|---|---|---|---|---|
| 靠近 | 食指尖距桌面 ≤ 14 mm | 303 | 8 s | 8.3 s | 13 s |
| 捏取 | 提起高度 ≥ 20 mm | 303 | 5 s | 2.8 s | 不需要 |
| 搬運 | 高出托盤壁 ≥ 40 mm | 300 | 6 s | 8.7 s | 14 s |
| 放下 | 距托盤中心 ≤ 60.5 mm | 303 | 3 s | 1.3 s | 不需要 |
| 退回 | 最快手臂關節速度 ≤ 0.2 rad/s | 303 | 6 s | 24.3 s | 37 s |

這裡有三件事要你決定：

- **時限**：靠近、搬運、退回的時限比最慢的成功回合還短，建議按「設為最慢回合的 1.5 倍」。
  合計會從 28 s 變成 72 s，超過場景的回合長度 30 s，S1 的「時間尺度」要處理（見 [3.3](#33-八項檢查怎麼做)）。
- **搬運高度**：40 mm 有 3 個成功回合不符合（35.8、37.4、39.5 mm）。改成 35 mm 則 303 個全部成立。
  這個檢查只看得出門檻太嚴，看不出太鬆。
- **退回條件**：確認後會取代卡片原本的「手在頭部相機的托盤視野之外」，這一項 Studio 目前量不到。
  要保留的話，寫入後到「填寫」分頁的「階段」把它加回 `phases[4].post`。

5. 五段都確認後，出現「所有階段都已確認。」。按「寫入任務卡」→ 檢查差異 →「核准並寫入」。

**完成的樣子：** 分頁變成「標註示範 · 5/5」，並顯示「任務卡已是這個內容。」。

### 2.2 物件與環境

1. 開「物件與環境 · 4」分頁，比較「卡片目前」和「模擬環境」兩欄。
2. 按「全選模擬值」（已選 5 項）→「寫入任務卡」→「核准並寫入」。
3. 「填入量測值」是實機數值。模擬測試不需要，上實機之前再填。

**完成的樣子：** 顯示「卡片與模擬環境一致。」，分頁數字變成 0。

### 2.3 填寫剩下的欄位

開「填寫」分頁，按「檢查第一個」。照上面兩步做完後，還剩 8 項：

| 磚塊 | 項目 | 動作 |
|---|---|---|
| 感測器 | `head_cam`、`wrist_R`、`wrist_L` 三個通道 | 「接受這 3 個值」 |
| 成功條件 | 頭部相機位姿的隨機範圍 ±5 mm、±1° | 「接受」或「修改」 |
| 預算 | 回合數 4、GPU 10 小時、執行期 0 token | 「接受這 3 個值」 |
| 待答 | 頭部相機是否為 ZED 2i？右腕安裝是否與實機相同？ | 「回答」，用文字寫下答案 |

每一項都會產生提案，要各自核准。

**S0 通過：** 顯示「已就緒，可進入 S1」，S0 變成「已通過」。按「進入 S1」。

## 3. S1 預檢

S1 要證明環境和訊號可以拿來測試，不是測技能好不好。

> **目前沒有一鍵執行 8 項檢查的程式。** 座標慣例、相機一致性、可見性各有指令（見 3.3），其餘由你依頁面上的資料判斷。
> Studio 顯示輸入值和已有資料能算出的結果，並記錄你量到的結論。
> 沒有實際量過的項目請留在「待辦」，不要填「已通過」。

### 3.1 更新輸入

S0 改過之後，頁面會列出「輸入已改變」的檢查。按「更新輸入」→「核准並寫入」。
（檔案還不存在時，按鈕是「從 S0 與共用資料產生」。）

### 3.2 填四個數值門檻

在「填寫」分頁右側的「待答」逐項按「回答」，輸入數字加單位，再按「確定」並核准。

| 檢查 | 可以參考的起始值（請依需求調整） |
|---|---|
| 相機一致性 | 內參差 ≤ 1.5 px，外參差 ≤ 2 mm 與 0.2° |
| 重置分布 | 傾斜 ≤ 2°，位置偏差 ≤ 2 mm |
| 時間尺度 | 安全係數 1.2 倍 |
| 可見性 | 目標 ≥ 400 px，遮擋 ≤ 30 % |

這些起始值是建議，一定要由你確認。內參用 1.5 px 而不是 1 px，是因為量測方法在頭部相機上只分辨得出約 1.4 px。
可見性的指令另外需要「多少比例的畫面要符合」，預設 90 %（`--min_share 0.9`）。

### 3.3 八項檢查怎麼做

「圖示」分頁有每一項的圖表，按「測試方式與原因」看方法。

| 檢查 | 怎麼做 | 現在能做嗎 |
|---|---|---|
| 座標慣例 | 執行下方的單元測試 | **可以**，應為 7 passed |
| 時間尺度 | 回合長度 ≥ 階段時限合計 × 安全係數 | **可以**，用圖上的數字計算 |
| 域隨機化覆蓋 | 起始區、朝向、托盤由圖自動比對；另外 3 項在圖上標「人工比對」 | **可以**，3 項的依據在 `PLAN.md`（M2.3、M3） |
| 判定條件有效性 | 階段條件：S0「完成條件站得住嗎？」的表；成功判定：`m4_collect/collect/decisions.json` 對照模擬真值 | **大致可以**；是否太早成立要自己看影片 |
| 重置分布 | 圖上有 303 個成功回合的高度與傾斜 | **部分**；沒有失敗回合，也沒有記錄接觸 |
| 物理與規格 | 尺寸、質量看圖上的表；摩擦要固定，不能為了成功率調整 | **部分**；缺實機握力 |
| 相機一致性 | 執行下方指令；以托盤為校正物，比較設定值與已錄影像 | **可以**，約 2 分鐘，只用 CPU |
| 可見性 | 執行下方指令；每個階段、每支相機算目標像素與遮擋比例 | **可以**，約 1.5 分鐘，只用 CPU |

座標慣例測試，結果同時存成報告：

```bash
cd /home/asus/Gits/IsaacLab-GR00T/agents/openarm-agentbot && mkdir -p var/runs/openarm-o6-pack-m2-pouch/s1_preflight && conda run -n env_isaaclab python -m pytest -q -p no:cacheprovider openarm_agent/tests/packing/test_quat_convention.py | tee var/runs/openarm-o6-pack-m2-pouch/s1_preflight/conventions.txt
```

相機一致性（把三個門檻換成你確認的數字）：

```bash
cd /home/asus/Gits/IsaacLab-GR00T/agents/openarm-agentbot && conda run -n env_isaaclab python -m openarm_agent.verify.packing_camera_check --out var/runs/openarm-o6-pack-m2-pouch/s1_preflight --limit_px 1.5 --limit_mm 2 --limit_deg 0.2
```

可見性（遮擋用 0–1，30 % 寫成 0.3）：

```bash
cd /home/asus/Gits/IsaacLab-GR00T/agents/openarm-agentbot && conda run -n env_isaaclab python -m openarm_agent.verify.packing_visibility --out var/runs/openarm-o6-pack-m2-pouch/s1_preflight --min_px 400 --max_occlusion 0.3
```

兩個指令都讀已收集的成功回合，不開模擬器。結果寫在 `--out` 資料夾：

| 檔案 | 用途 |
|---|---|
| `camera_consistency.md`、`visibility.md` | 結果表，記錄 S1 時當作「證據」 |
| `camera_*.png` | 藍線是設定值畫出的托盤外框，綠點是影像中的邊緣，兩者應重疊 |
| `visibility.png` | 每階段一張、每支相機一列；藍框是包裝袋、綠框是托盤的可見範圍 |
| `*.json` | 完整數字 |

結束代碼（`conda run` 在非 0 時會多印一行 `ERROR`，屬正常）：

| 代碼 | 意思 | S1 記錄 |
|---|---|---|
| 0 | 符合門檻 | 「已通過」 |
| 1 | 不符合門檻 | 「失敗」 |
| 2 | 無法判定：資料不足、誤差分辨不出，或模型與影像不符 | 留在「待辦」 |
| 3 | 沒有給門檻，只列數字 | 留在「待辦」 |

用 60 個成功回合和上面的起始值，目前得到：

- **相機一致性：符合。** 內參差 0.5–1.0 px，外參差最大 1.2 mm、0.18°。左腕的 0.18° 很接近 0.2° 的門檻。
  腕部相機的四元數順序也因此確認為 xyzw；要的話可以把 `openarm_o6.yaml` 兩支腕部相機的 `verified_by` 填上。
- **可見性：** 結果取決於任務卡的需求。`required_obs` 的每一項可以加上 `visibility`：

  | 欄位 | 可填 | 意思 |
  |---|---|---|
  | `when` | `phase_start`、`whole_phase` | 只看階段的第一格，或整個階段 |
  | `view` | `full`、`partial` | 像素和遮擋都要符合，或只看像素 |
  | `any_of` | 相機清單，例如 `[head_cam, wrist_R]` | 任一支符合即可 |

  沒填時，代表整個階段、完整可見、只用該項的相機。草案已放在正式操作的「提案」裡，核准後再執行一次可見性指令：

  | 階段 | 目標 | 目前任務卡 | 草案的需求 | 草案的合格畫面 |
  |---|---|---|---|---|
  | 靠近 | 包裝袋 | 77 %，失敗 | 階段開始時，完整 | 100 %，通過 |
  | 捏取 | 包裝袋 | 6 %，失敗 | 整個階段，部分，頭部或右腕 | 100 %（頭部單獨 72 %） |
  | 搬運 | 托盤 | 49 %，失敗 | 階段開始時，完整 | 100 %，通過 |
  | 搬運 | 包裝袋 | 2 %，失敗 | 整個階段，部分，頭部或右腕 | 100 %（頭部單獨 18 %） |

  捏取和搬運是靠右腕相機通過的。右腕相機目前 `deploy_allowed: false`，現有技能也沒有讀它，所以檢查會出現 2 個警告。
  夾持中的包裝袋以固定形狀估算：像素數偏高約 20 %（右腕，57 格）到 26 %（頭部），輪廓位置不準；比對見 `wrist_pouch_sam3.md`。
  右腕實際最少 4,863 px，是門檻的 12 倍，不影響結果。

這兩項只驗證模擬環境。實機相機要重新校正，也要重新量可見性。

時間尺度的算法：

- 時限合計 28 s（沒改時限）：30 ÷ 28 = 1.07 倍，低於 1.2 倍。
- 時限合計 72 s（用 1.5 倍）：乘上 1.2 需要 86.4 s，目前是 30 s。
- 兩種都不符合 1.2 倍。可以調高場景的 `episode_length_s`，或重新決定時限與安全係數。
  `episode_length_s` 在 `packing_scene_0_env_cfg.py`，屬於 `engines/`，要另外核准才能改。
  在那之前請記為「失敗」。Packing 執行程式本身不會在 30 s 停止，所以已收集的回合不受影響。

### 3.4 記錄結果

1. 選一項檢查 →「記錄結果」。
2. 填「狀態」、「值」（量到的數字）、「證據」（報告或 log 的路徑）、「執行紀錄」（執行的指令或回合編號）。
   「不適用」還要填「理由」。
3. 「確定」→「核准並寫入」。

證據請放在 `agents/openarm-agentbot/var/runs/openarm-o6-pack-m2-pouch/s1_preflight/`，並用 `report.md` 彙整。

**S1 通過：** 8 項都是「已通過」或「不適用」，頁面顯示「可以繼續」。按「繼續」到 S2。

之後再改 S0，受影響的檢查會變成「已過期」。更新輸入後，這些檢查要重做。

## 4. S2–S6 簽核

這五個階段的證據已經在頁面上，由你判斷後簽核。必須依順序，前一階段通過才能簽下一個。

1. 看完該頁內容，對照下表。
2. 按「簽核」。
3. 點對話框裡的檔案按鈕加入「證據檔案」，或自己貼路徑，每行一個，相對於專案根目錄。
4. 填「核准人」，備註可不填，按「簽核」。頁面顯示「已簽核」。

| 階段 | 通過條件 | 看什麼 | 建議附的證據 |
|---|---|---|---|
| S2 落地 | 量測結果符合階段預算 | 左側技能清單、「驗證容差」、「能力量測」 | `pick.pouch.m2_qlatch.md`、`registry.json`、`meas-0001.json` |
| S3 組裝 | 執行圖與驗證器通過靜態檢查 | 執行圖各分支、「錯誤判斷」、「靜態檢查」 | `graph_collect_packing_v2.json`、`analysis.json` |
| S4 CPU 檢查 | 重現失敗並驗證新設計 | 左側每一個檢查的「結果」與「逐種子重現」 | 該檢查的 `.py` 與 `.json` |
| S5 預演 | 成對完整執行圖測試通過 | 「找到的方向」、「掃描結果」、「容差軸」 | `PLAN.md`、`analysis.json` |
| S6 診斷 | 連續三輪無改善即停止 | 「回合統計」、每個失敗種子的影像與「診斷」 | 兩份 `analysis.json`、`PLAN.md` |

**S4 請特別看：** 預設開啟的 `place_design_check` 顯示「失敗」，因為 3 個失敗種子只重現了 1 個（2025）；2005 沒有重現，2017 的門檻還待確認。
要不要接受，由你決定；接受的話把理由寫在備註。

簽核後證據檔案如果變動，頁面會顯示「簽核後證據檔案已改變」，確認內容後按「重新簽核」。要取消就按「撤回」。

## 5. S7、S8

這兩個階段由紀錄自動判定，不需要簽核，目前都是「已通過」。

- **S7 准入**：讀技能庫的准入紀錄。確認准入回合用新種子、隨機化開啟，且信賴區間下限可以接受（Q-Latch 50/50，下限 92.9 %）。
- **S8 登錄**：檢查 `reproduction_record.yaml`。按「執行檢查」應顯示「已通過」；列出的「cost not recorded」是警告。

S7、S8 已通過不代表 S0–S6 完成；S0–S8 列全部顯示「已通過」才算走完。

## 6. 收尾：檢查與 commit

```bash
cd /home/asus/Gits/IsaacLab-GR00T && conda run -n env_isaaclab python agents/shared/skillkit/tools/skillkit.py ready agents/shared/skillkit/examples/packing_m2_pouch; echo "exit $?"
```

```bash
cd /home/asus/Gits/IsaacLab-GR00T && conda run -n env_isaaclab python agents/shared/skillkit/tools/skillkit.py check-preflight agents/shared/skillkit/examples/packing_m2_pouch/s1_preflight.yaml; echo "exit $?"
```

`exit 0` 表示完成，`exit 3` 表示還有未完成項目（會列出），`exit 1` 表示檔案有錯。

整個流程只會改任務資料夾裡的 `task_card.yaml`、`sensor_manifest.yaml`、`s1_preflight.yaml`：

```bash
cd /home/asus/Gits/IsaacLab-GR00T && git diff --stat agents/shared/skillkit/examples/packing_m2_pouch
```

確認後自行 commit。提案、核准紀錄、簽核和留言在 `agents/shared/skillkit/var/studio/`，不進 git，只留在這台機器；要保留請自行備份：

| 檔案 | 內容 |
|---|---|
| `<提案編號>.json` | 每一份提案 |
| `audit.jsonl` | 誰在何時核准了什麼 |
| `signoffs.jsonl` | 簽核與撤回 |
| `comments.jsonl` | 留言 |
| `annotations/` | 示範標註草稿 |
| `media-cache/` | 轉檔後的影片；停止 Studio 後可以刪除 |

### 6.1 影像上的標註

S0 任務流程、S1 可見性、S2 感知與動作影像、S6 失敗組別、S7 失敗種子的影像會畫出右手、包裝袋和托盤的輪廓。
影像上方的按鈕可以開關每一層、文字和放大，選擇會記住。

| 畫法 | 意思 |
|---|---|
| 實線 | 看得到的範圍 |
| 虛線 | 被擋住的部分；S2 位姿誤差圖中是實際位置 |
| 四個角 | 模擬器記錄的目標位置（沒有外形模型的包裝袋） |
| 紅線 | 感知算出的位置 |

標註存在 `overlays.json`，不會改動原始影像。重新錄製示範、更換擷取影像或驗收資料後，重跑一次（約 25 秒，需要約 5 GB 顯示記憶體）：

```bash
cd /home/asus/Gits/IsaacLab-GR00T/agents/openarm-agentbot && conda run -n env_isaaclab python -m openarm_agent.verify.packing_overlays --out var/runs/openarm-o6-pack-m2-pouch/overlays
```

顯示卡沒有空間時加上 `--no_sam`：夾持中的包裝袋不畫輪廓，其他照常。影像已換但沒有重跑時，那張影像不畫標註。
標註用到模擬器的位置，只供人檢查，不能當成技能的輸入。

## 7. 復原

| 想復原什麼 | 做法 |
|---|---|
| 還沒核准的提案 | 「駁回」 |
| 標註的上一步 | 「復原」；全部重來用「全部重擬」 |
| 簽核 | 「撤回」；後面的階段會重新鎖定 |
| 已寫入、還沒 commit 的內容 | 停止 Studio，執行下面的指令 |

這個指令會丟掉該任務資料夾**所有**未 commit 的修改，先用上一節的 `git diff` 確認：

```bash
cd /home/asus/Gits/IsaacLab-GR00T && git restore agents/shared/skillkit/examples/packing_m2_pouch
```

重開 Studio 後，標註內容還在，可以直接再按「寫入任務卡」；「物件與環境」和「填寫」要重新接受一次。

## 8. 選用：Claude 草擬與留言

**讓 Claude 草擬。**「草擬提案」、「請 AI 改寫」、「依我的描述重擬」預設未啟用。要啟用，把 `../var/studio/config.yaml` 的 `prompt` 換成下面這段，再重新啟動 Studio：

```yaml
prompt:
  command:
    - python
    - -c
    - >-
      import pathlib, subprocess, sys;
      subprocess.run(["claude", "-p", "--mcp-config", sys.argv[2],
      "--strict-mcp-config", "--tools", "", "--allowedTools", "mcp__studio__*"],
      input=pathlib.Path(sys.argv[1]).read_text(), text=True, check=True)
    - "{prompt_file}"
    - "{mcp_config}"
  timeout: 300
```

使用時在右側「請 Claude 草擬修改」寫一句話，例如「把 budget.rounds 的值改成 3，只改這一欄」，按「草擬提案」。
Claude 只能提出提案，仍要由你核准。每次會使用你的 Claude 額度。

**留言。** 每個階段右上角的「留言」可以選「留言」或「方向」。留言不會自動執行。在 Claude Code 說「讀取 Skill Studio 的留言並處理」，它會讀 `var/studio/comments.jsonl`；要讓它直接在 Studio 回覆，需先接上 Studio MCP（見 [README.md](README.md) 的 Comments）。

## 9. 疑難排解

| 狀況 | 原因與處理 |
|---|---|
| `[Errno 98] ... address already in use` | 8765 已被占用。改 `--port 8766`，網址也要跟著改 |
| 其他電腦開不了網頁 | 只接受本機連線，用[第 0 節](#0-啟動與停止)的 SSH 轉接 |
| 頁面顯示 `Invalid host` | 網址要用 `127.0.0.1` 或 `localhost`，不能用這台機器的 IP |
| `conda: command not found` | 改用 `/home/asus/miniforge3/bin/conda` |
| 「正在準備影片」 | 第一次播放需要轉檔，完成後會留在快取。一直失敗時，確認 `ffmpeg` 可以執行 |
| 「物件與環境」顯示「無法讀取」 | 設定檔的 `packing.usd` 沒填，或路徑不對 |
| 示範清單是空的 | `datasets/`、`artifacts/` 指向 `/data`，確認資料碟已掛載 |
| 「進入 S1」不能按 | 「填寫」分頁有項目未完成，按「檢查第一個」 |
| S1「無法與 S0 比對輸入：」 | 訊息會指出檔案和欄位。修正後重新整理頁面 |
| 「限制要有數字，例如 5 mm 或 1.5 倍。」 | 門檻要寫成數字加單位 |
| 「通過與不適用都要有證據」 | 填報告或 log 的路徑 |
| 「S1 通過後才能簽核」之類的訊息 | 依順序先完成該階段 |
| 「已簽核，S0 通過後恢復有效」之類的訊息 | 前面的階段重新開啟了。該階段通過後，簽核自動恢復 |
| 「提案之後檔案又改過，請重新提出」 | 檔案在提案之後被改過。重新操作一次，產生新的提案 |
| 重新啟動後按鈕沒有反應，或版面沒有更新 | 頁面還是舊的，重新整理。2026-12-24 前開過的頁面要按一次 `Ctrl+Shift+R`，之後一般重新整理即可 |

設定項目與內部設計見 [README.md](README.md)，新增其他專案見 [ADAPTERS.md](ADAPTERS.md)，各階段的規範見 [lifecycle.md](../references/lifecycle.md)。
