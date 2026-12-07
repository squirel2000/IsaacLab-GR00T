# 人類影片 → 機器人資料:V2D / Do As I Do / DexImit 比較評估

日期:2026-10-17 　環境:asus-4090(RTX 4090 24GB)　目標機器人:OpenArm + Linker O6 雙臂靈巧手

## 0. 證據等級說明

| 標記 | 意思 |
|---|---|
| **[實測]** | 我在 asus-4090 上實際跑過 |
| **[文件]** | 取自 repo README / 專案頁 / arXiv 摘要,**未實際執行** |
| **[推論]** | 我根據上述資料推斷,未驗證 |

三個專案的論文全文與各自完整的 README 子頁我沒有逐一讀完;兩篇論文的定量結果(成功率、誤差)在我讀到的頁面中都**沒有**,所以本報告無法比較精度。

---

## 1. 如何註冊 MANO

MANO 是 Max Planck(MPI-IS)的參數化人手模型。V2D 的 HaMeR/HaWoR、Do As I Do 的 HaWoR、DexImit 的 WiLoR 都需要它。

### 步驟 [文件]
1. 開啟 <https://mano.is.tue.mpg.de/>,點 **Register**,建立帳號(頁面沒有明說是否限制機構信箱;學術站台常見做法是使用機構或公司信箱,但這是常識推測,不是頁面規定)。
2. 閱讀並**同意授權條款**(`license.html`)。
3. 登入後進入 Download 頁,下載 MANO 的 Models & Code 壓縮檔(目前為 v1.2)。
4. 解壓後取出 `MANO_RIGHT.pkl` 與 `MANO_LEFT.pkl`(在壓縮檔的 `models/` 目錄)。
5. 放到各工具指定位置(V2D 的情形見下)。

### 放置位置 [文件]
- V2D:`reconstruction/docs/ego_e2e_setup.md` 指定 `models/MANO_LEFT.pkl`、`models/MANO_RIGHT.pkl`;HaMeR 單獨使用時放 `<weights_dir>/data/mano/`。
- 目前這台機器上**沒有**任何 MANO 檔(我用 `find /` 搜尋過)。

### ⚠ 授權限制(要先看,再決定註冊)[文件:license.html]
- **只允許非商業的科學研究、教育或藝術用途**。單一使用者、不可轉讓。
- **禁止商業使用**,包括放進商業產品、用於商業服務、或「為商業目的產生成品」。商業授權要寄信到 `ps-license@tue.mpg.de`。
- **禁止再散布**:不能把檔案複製、分享或轉給第三方,只能保留一份備份。→ 不要把 MANO 打包進推送到共用 registry 的 Docker 映像,也不要放進共享的資料夾或 Git。
- 論文要引用 MANO(Romero, Tzionas, Black, SIGGRAPH Asia 2017)。
- 準據法為德國法。

### 對你的意義
- 註冊本身免費且很快,技術上不難。
- **難點是授權:公司內的研發是否算「非商業研究」,頁面沒有定義。** 這是需要公司法務判斷的問題,不是我能替你決定的。建議先問法務;若要確定,寄信到 `ps-license@tue.mpg.de` 詢問。
- 三個專案的 MANO 依賴性質相同。DexImit 的 WiLoR-mini 雖然會從 HuggingFace(`warmshao/WiLoR-mini`)自動抓 `MANO_RIGHT.pkl`、不需要你手動註冊,但**授權義務不會因此消失**,只是少了一道確認步驟。

---

## 2. 三個專案總覽

| 項目 | **V2D**(NVIDIA) | **Do As I Do**(UC Berkeley) | **DexImit**(Mu et al.,RSS 2026) |
|---|---|---|---|
| Repo | nvidia-isaac/video_to_data | malik-group/do-as-i-do | mujc2021/DexImit-Open |
| 論文 | CHORD 技術報告(CoRL 2026 標籤) | arXiv 2606.19333 | arXiv 2602.10105 |
| 成熟度 [文件] | 895★ / 61 commits;有 release-readiness 清單 | 436★ / **10 commits**;無 release | 35★ / 27 commits;無 release |
| Repo 授權 [文件] | Apache-2.0(依其 release_readiness 文件) | MIT;但**子模組各有授權**(見 §4) | MIT;`third_party/` 各有授權 |
| 範圍 | 影片檢索 + 3D 重建 + 機器人 grounding + GR00T 微調 | 重建 → retargeting → 真機部署 | 重建 → 排程 → 抓取合成/運動規劃 → 增強 |
| 輸入 | 人類影片(RGB/stereo/rosbag) | 單目人類 hand-object 影片 | 單目人類影片(可來自網路或影片生成模型) |
| 手部模型 | HaMeR / HaWoR / WiLoR(需 MANO) | HaWoR(需 MANO) | WiLoR(需 MANO) |
| 物件 mesh | 需自備,或用 SAM3D | SAM3D 重建 | SAM-3D-Objects 重建 |
| 物件 6D 追蹤 | FoundationPose | SAM3 + MoGe + TAPIR + guided diffusion | FoundationPose++ |
| 機器人端 | **只有 Sharpa 手**,Isaac Lab + RSL-RL PPO | **Sharpa Wave 手**,MuJoCo Warp 取樣式 MPC;真機部署為雙 UR3e + Sharpa | BODex 抓取合成 + cuRobo 運動規劃 + SAPIEN 模擬;雙手(**手型號 README 未指明**) |
| 雙手/長時序 | 無特別設計 | 未見強調 | **明確支援**(動作導向排程,Cook / Make-Beverage / Stack-Cup) |
| 訓練端 | 含 GR00T N1.7 微調與評測 | 無 | 僅說明資料可用於策略訓練,**repo 無訓練程式** |
| 論文定量結果 | 未讀 | 頁面**無**數字 | 頁面**無**數字(只有示範影片,無成功率) |

---

## 3. 硬體與安裝(對你的 4090 最關鍵)

| 項目 | V2D | Do As I Do | DexImit |
|---|---|---|---|
| 官方 VRAM 需求 [文件] | 完整 E2E:單張 **48GB**;HOI 重建容器:≥24GB | 重建:**≥32GB** | 手動標註:**單張 4090/3090(24GB)即可**;用 Qwen 自動標註才需 48GB(2×4090 或 A100 80GB) |
| 在 4090 的可行性 | MoGe / SAM2 / FoundationPose **[實測]** 可跑(峰值約 13 / 3 / 21GB) | **不可行**(32GB > 24GB) | **官方標明可行** [文件],尚未實測 |
| 環境 | 每模組一個 Docker 容器(隔離佳) | 4 個 conda env(sam3 / sam3d / hawor / tapnet),cu128 | 單一 conda env,**PyTorch 2.4.1 + CUDA 11.8**,需編譯多個元件(FoundationPose++、cuRobo、BODex、Kaolin…) |
| 受限下載 | NVIDIA 模型 EULA(FoundationPose);MANO | HuggingFace 受限:`facebook/sam3`、`facebook/sam-3d-objects`;MANO | SAM-3D-Objects 權重要手動下載;其他首次執行自動抓 |
| 磁碟/時間 [實測/文件] | 3 個容器映像約 76GB;**網路慢時 FoundationPose 映像建置約 2 小時** | 未說明 | 權重約 10GB + 2.5GB + SAM-3D;Qwen3-VL-32B 約 64GB(選用) |
| 人工介入 | SAM2 需給 box prompt [實測] | SAM3 物件選取為**需要 X 顯示的點選 GUI**(headless 需 X forwarding) | 預設**手動標註**(`label_hand_centric.json`、`rectify.json`);Qwen 自動標註為選配 |

> 與你的環境相容性:你的 4090 只有 DexImit 與 V2D 的重建模組是「官方或實測可行」。

---

## 4. 授權風險比較

| | 風險點 |
|---|---|
| 三者共同 | **MANO:非商業研究、禁再散布**(見 §1) |
| V2D | FoundationPose 權重要接受 NVIDIA 模型 EULA(你已選擇接受,2026-10-16);各模組的第三方權重各有條款 |
| Do As I Do | **HaWoR 為 CC BY-NC-ND 4.0**(非商業 + 禁止衍生);SAM 系列用 Meta 的 SAM License;repo 本身 MIT 並不代表整條 pipeline 可商用 [文件:reconstruction README] |
| DexImit | `third_party/` 保有各自授權(未逐一檢查);WiLoR / Grounded-SAM-2 / SAM-3D-Objects 等各有條款;**要在採用前逐一盤點** |

---

## 5. 優缺點與限制

### V2D
**優點**
- 唯一涵蓋到 GR00T 微調與評測的完整鏈,模組化、容器化隔離。
- 重建模組單獨可用:我已 **[實測]** MoGe / SAM2 / FoundationPose 在 4090 上跑通,airplane 影片的 pose 疊合影片目視貼合。
- 有影片檢索 agent(ingestion),可從大量影片中找出動作片段。

**缺點與限制**
- Robotic Grounding 只對 **Sharpa 手**,換成 O6 要自己重寫 retarget 與 RL 環境。
- 完整 E2E 官方要 48GB。
- 發布前期:ingestion 的 release_readiness 仍列出內部路徑殘留、未驗證的乾淨安裝、基準測試與論文未完成。
- **[實測]** 對無貼圖的圓柱(你的 sim 倒水瓶)pose 追蹤失敗;真實資料集中小零件的 SAM2 mask 會漏到手套上、物體放下後丟失。
- 安裝重(磁碟、建置時間)。

### Do As I Do
**優點**
- 方法面較新穎:guided diffusion 物件追蹤 + 取樣式 MPC retargeting,在 MuJoCo Warp 內做**物理驗證**,並針對常見失敗加入 warmup、隨機外力擾動與 transition reward。
- 同時支援 egocentric 與 exocentric 影片。
- 有真機部署路徑(雙 UR3e + Sharpa Wave)。

**缺點與限制**
- **≥32GB VRAM:4090 無法跑重建**。
- 只有 **10 個 commit**,成熟度低;無 release。
- 只提供 **Sharpa 手**,README 沒有「新增機器人手」的說明。
- 4 個 conda env、HF 受限權重、需要 X 顯示的點選 GUI,自動化程度低。
- **HaWoR 的 CC BY-NC-ND 授權**是最嚴格的一項。
- 頁面上沒有定量結果,效益無法由文件判斷。

### DexImit
**優點**
- **官方明確支援 24GB 單卡**(手動標註),與你的 4090 相符。
- **雙手 + 長時序**是核心設計,且示範任務含 **Pour Water**,與你的倒水任務直接相關。
- 資料生成採「**抓取合成(BODex)+ 運動規劃(cuRobo)**」,而不是把人手軌跡直接 retarget 到機器手。對 O6 這類**低自由度(你的資料中每手只有 6 個驅動量)**的手,這種做法在原理上比逐關節 retarget 更合理 **[推論]**,但需驗證 BODex 能否載入 O6 的 URDF。
- 輸出含世界座標系下的 mesh、物件 pose、手部軌跡、`data_record.npz`,並含資料增強。
- 單一環境,階段可個別執行(每個腳本都有 `--task_dir` / `--output_dir`)。

**缺點與限制**
- **35★、無 release**,社群與維護度最低。
- 預設需要**人工標註**(`label_hand_centric.json`、`rectify.json`);自動標註要 Qwen3-VL-32B(64GB 權重,需 48GB VRAM)。
- 輸出在 **SAPIEN**,不是 Isaac Lab / LeRobot;要接你的 GR00T 流程需要**自寫轉換**。
- **無訓練程式**;論文頁沒有成功率或基準比較,效益無從驗證。
- CUDA 11.8 / PyTorch 2.4.1 與你現有環境(Isaac Sim 5.1 / 4.5)不同,須用獨立 env。
- **機器人手型號 README 未指明**,是否能直接換成 O6 屬未知。

---

## 6. 與你現況的適配度

| 你的條件 | V2D | Do As I Do | DexImit |
|---|---|---|---|
| 24GB 4090 | 重建模組 ✅ / E2E ❌ | ❌(需 32GB) | ✅(官方) |
| OpenArm + O6(低自由度手) | ❌ 只有 Sharpa | ❌ 只有 Sharpa Wave | ❓ 可能經 URDF 設定,未驗證 |
| 雙手 | ⚪ 無特別支援 | ⚪ 部署為雙 UR3e | ✅ 核心設計 |
| 倒水任務 | ⚪ | ⚪(示範 10 個動作,未確認有倒水) | ✅ 有 Pour Water 示範 |
| 對接 GR00T N1.7 / LeRobot | ✅(repo 內有轉換與微調) | ❌ | ❌ 需自寫 |
| 授權清爽度 | 中(MANO、EULA) | **差**(HaWoR NC-ND) | 中(MANO + 多個第三方) |
| 專案成熟度 | 較高 | 低 | 最低 |

### 一個重要觀察
你的**真實資料集**(Packing_Real)本身就是 MANUS 手套遙操作資料,**機器人關節與手部指令已經在資料中**。對這類資料,「從影片估計人手姿態」是多餘的。這類工具的價值只出現在**要吸收「外部人類影片」(網路、第三方、影片生成模型)**時。如果短期不需要吸收外部影片,三個專案的優先級都應下調。

---

## 7. 建議

### 結論排序
1. **先暫緩 MANO 註冊與所有手部姿態路線,等法務確認**(見 §1)。這是三個專案共同的卡點,先解決可避免白做工。
2. **若要試新專案,首選 DexImit**:唯一同時符合 24GB、雙手、含倒水示範、MIT 的選項。
3. **Do As I Do 僅作為方法參考**:4090 跑不起來、手只有 Sharpa、HaWoR 授權最嚴。除非你取得 ≥32GB 的卡且法務放行。
4. **V2D 保留為「單點工具箱」**:MoGe / SAM2 / FoundationPose 已證實可用於有貼圖的真實物件;不投入 Robotic Grounding。

### 建議的分階段試用(DexImit)
| 階段 | 內容 | 通過條件 |
|---|---|---|
| 0 | 法務確認 MANO 用途;盤點 `third_party/` 各授權 | 可接受則繼續 |
| 1 | 隔離 env 安裝(CUDA 11.8),`bash pipeline.sh demo/apple`,量測 VRAM 與耗時 | 4090 上跑通、峰值 <24GB |
| 2 | 檢查 BODex / cuRobo 能否載入 **OpenArm + O6 的 URDF**(確認自由度與 mimic 關節處理) | O6 可產生合理抓取 |
| 3 | 用一段真實倒水人類影片(有貼圖、清楚視角)跑全流程 | 瓶 / 杯 pose 與手部軌跡目視合理 |
| 4 | 評估 `data_record.npz` → Isaac Lab / LeRobot 的轉換成本,決定 go / no-go | 轉換成本可接受 |

任一階段不通過即停止,不要把後續階段的成本投進去。

### 不建議的事
- 不要為了跑通而用未經確認的第三方鏡像取得 MANO。
- 不要在 4090 上嘗試 Do As I Do 的重建(VRAM 不足)。
- 不要在 V2D 上花時間做 O6 的 retarget。

---

## 8. 未驗證事項與限制

- 以上 Do As I Do 與 DexImit 的內容全部來自 README、專案頁與 arXiv 摘要的**網頁擷取摘要**,**我沒有 clone 或執行它們**。
- 兩篇論文的定量結果我沒有讀到,故**無法比較精度或成功率**。
- DexImit 的機器人手型號、是否能直接換成 O6、以及作者機構,README 與專案頁都沒有說明,我未去驗證。
- MANO 註冊頁沒有說明資格或審核規則;§1 的步驟僅依頁面可見資訊整理。
- Do As I Do 的 VRAM 下限(≥32GB)與 DexImit 的 24GB 都是作者宣稱,不是我的實測。
- V2D 的實測範圍:airplane(貼圖物件)成功;sim 倒水(無貼圖圓柱)失敗;真實取放(小物件)的 SAM2 追蹤不可靠;手部姿態未測(缺 MANO)。細節見 `~/Gits/temp/v2d_spike/` 與記憶檔 `v2d-spike-a-results.md`。

## 來源
- <https://github.com/nvidia-isaac/video_to_data>
- <https://github.com/malik-group/do-as-i-do> / <https://do-as-i-do.com/> / <https://arxiv.org/abs/2606.19333>
- <https://github.com/mujc2021/DexImit-Open> / <https://mujc2021.github.io/deximit/> / <https://arxiv.org/abs/2602.10105>
- <https://mano.is.tue.mpg.de/> / <https://mano.is.tue.mpg.de/license.html>
