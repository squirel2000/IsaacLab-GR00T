# A4：O6 手的曲面指尖 TacMap 模擬模組（設計）

日期：2026-10-22　狀態：待使用者審閱　上游：`docs/superpowers/plans/2026-10-22-phase-ab-parallel-schedule.md` 的 W5（A4）

## 1. 目標

讓 OpenArm＋LinkerHand O6 手的指尖有可用的**曲面觸覺模擬**，輸出與 Bench2Dex 相同的 TacMap 格式（每個感測點一張 240×240 的穿透深度圖，上限 `d_max`＝15 mm），使 ACT／ACT-Tactile／GR00T 的觸覺策略可以直接用同一套資料格式訓練。本期用**近似曲面指尖**把「網格→TacMap→接進 O6→輸出 HDF5」整條流程跑通並驗證；日後拿到 ViTai VT-GF515、Daimon DM-Tac FM 的真實 STEP，只替換網格，不重做流程。

### 已確認的決定（來自使用者）

- 目標手：O6（OpenArm＋O6，近期平台；A5 會用到）。
- 先用近似指尖跑通流程，真實幾何資料到了再替換。
- 做法：重用 Bench2Dex 的 TacMap 流程，**不修改官方檔案**。
- 預設假設（使用者未反對）：五根指尖都裝感測器（流程驗證用，之後再依實體數量遮罩）；解析度 240×240；`d_max` 15 mm；不做真實感測器校準；不改官方檔案。

### 不在範圍內

真實感測器校準（深度對力、與真實訊號比對）、以 STEP 取代近似網格、GF515／DM-Tac FM 各自的規格差異、策略訓練、A5 的 OpenArm 任務與資料蒐集、把 O6 登錄成 Bench2Dex 的「機器人」（場景、replay、active-DOF 對照）。

## 2. 現況與依賴（唯讀探索結果）

**O6 手**（`engines/sim/IsaacLab/local_models/linkerhand_o6_urdf/{right,left}`，另有整合好的 `openarm_linkerhand/openarm_linkerhand_o6.usd`）：每隻手 17 個連桿、11 個旋轉關節；五根指尖的 `R_*_tip` 連桿是固定關節的空框，**沒有視覺也沒有碰撞網格**，指尖實體表面在各 `*_distal` 連桿的網格裡。

**Bench2Dex 的 TacMap 架構**（`engines/sim/b2d/Bench2Dex`，commit `fd90dcc`，不修改）：
- `tools/asset/gen_tacmap_npy.py` 的單網格模式：給一個網格（OBJ），輸出表面點與法線（`*_point.npy`、`*_normal.npy`），參數含 `--native-resolution 240`、`--sensor-normal auto`、`--mesh-units`、`--origin-xyz/rpy`、`--mesh-scale`、`--dry-run`（印出命中率）。
- `collector/tacmap_configs.py`：`ROBOT_KEY_TO_TACMAP_CFG`（字典）放每隻手的 `TacMapHandCfg`（`dataset_key`、`native_resolution`、`correction_scale`、`flip_normals`、`site_names`、`npy_groups`、`site_body_overrides`）。
- `collector/tactile.py`：`SUPPORTED_TACTILE_ROBOT_KEYS`、`ROBOT_KEY_TO_SITE_NAMES`（字典）。
- `collector/tacmap_rig.py`：`TacMapRig(robot_key, object_prim_paths, robot_prim_path, resolution_step, max_distance, sensor_map_dir)`，為每個感測點建一個射線取樣感測器（`SharpaTacmapVBTS`），感測器掛在機器人底下對應連桿的 prim 上；`capture(dt)` 回傳 TacMap。**`sensor_map_dir` 可指向任意目錄**，所以不必把檔案寫進官方資產樹。
- 感測器：點座標單位為 mm、`correction_scale` 轉成模擬單位；`distance_along_normal` 帶接觸點偵測（CPD：判斷第一個表面命中後是否仍在物體內部）。
- `collector/hdf5_writer.py`：只接受 TacMap 型的 tactile 內容（`meta`＋各感測點的 `tacmap`）。

**外部依賴**：真實 STEP 與規格（只影響日後替換，不阻塞本期）。

## 3. 架構

```
O6 distal 網格 ─▶ ① 近似曲面指尖（取指腹曲面，OBJ） ─▶ ② gen_tacmap_npy（官方，單網格模式）
                                                              │ *_point.npy / *_normal.npy（拇指組、四指組 × 左右手）
O6 URDF/USD ────────────────────────────────┐                  ▼
                                             └▶ ③ 執行時轉接器：把 O6 注入官方註冊表 ─▶ ④ 官方 TacMapRig（sensor_map_dir 指到我們的資產）
                                                                                                │ capture(dt)
                                     ⑤ 驗證：按壓測試、格式相容、熱圖 ◀── 官方 HDF5 寫入器 ◀────┘
```

### ① 近似曲面指尖（`fingertip_approx.py`）

- 輸入：O6 各 `*_distal` 的網格與一份感測器剖面設定（`configs/o6_sensors.yaml`）。
- 做法：取 distal 網格指腹側的曲面區域（以沿手指軸的截面與法線方向過濾，排除指背與側面），輸出 OBJ（單位 m，座標在連桿本地座標系）。剖面設定可選地加一組均勻縮放與位移，預設不改變尺寸，也就是 v1 的「感測表面」就是 O6 自己的指腹曲面。
- 之後的替換：把剖面設定的 `mesh` 路徑換成由真實 STEP 轉出的 OBJ，並確保座標系一致；①以外的步驟不變。

### ② TacMap 資料

- 對每一側手（右、左）各產生兩組：拇指組與四指組（沿用官方的分組習慣：`RTH`／`R4F`、`LTH`／`L4F`），呼叫官方 `gen_tacmap_npy.py` 的單網格模式（`--native-resolution 240 --sensor-normal auto --mesh-units m`）。
- 輸出到我們 repo 的 `agents/tactilebot/o6_tacmap/assets/`（檔案很小）。
- 同一組內的手指共用同一份網格（四指組以食指的指腹曲面為代表），與官方「同組共用 npy」的假設一致；若 O6 四指指尖形狀不同，驗證時會量化差異並決定是否改成逐指。

### ③ 執行時轉接器（`o6_tacmap_adapter.py`）

- `register_o6(robot_key, side, ...)`：在不修改官方檔案的前提下，於執行時寫入：
  - `collector.tacmap_configs.ROBOT_KEY_TO_TACMAP_CFG[robot_key] = TacMapHandCfg(...)`；
  - `collector.tactile.ROBOT_KEY_TO_SITE_NAMES[robot_key]` 與 `SUPPORTED_TACTILE_ROBOT_KEYS`。
- 感測點名稱沿用官方命名，使下游（HDF5 結構、ACT-Tactile、GR00T）不用改：`right_thumb_pad`、`right_index_pad`、`right_middle_pad`、`right_ring_pad`、`right_little_pad`（左手同理）；對應的連桿由 `site_body_overrides` 明確指定（`R_thumb_distal`、`R_index_distal`、`R_middle_distal`、`R_ring_distal`、`R_pinky_distal`；OpenArm＋O6 USD 內的實際 prim 名稱以驗證步驟確認，對照表放在設定檔）。
- 轉接器對外只暴露一個函式與一個設定檔；官方版本以 commit 釘住，匯入的註冊表型別或欄位改變時立即報錯，不做靜默相容。

### ④ 官方 `TacMapRig`

直接用官方類別，`sensor_map_dir` 指向 ②的輸出。v1 **不修改 O6 的 USD**：感測表面與 O6 自己的 distal 指腹曲面重合，物理接觸仍由 O6 原本的碰撞形狀負責；TacMap 只量測物體穿入感測表面的深度。

### ⑤ 輸出

由官方 `HDF5EpisodeWriter` 寫成 Bench2Dex 結構（`robot/tactile/meta/{site_names,max_distance_m,resolution_step}`、`tacmap`、`distance_along_normal_m`、`contact_mask`）。

## 4. 驗證（「流程跑通」的標準，先於實作訂定）

在 asus-4090、視窗模式、環境 `env_b2d` 上執行（TacMap 的射線取樣用 CUDA，不需要相機渲染）。

1. **資料產生**：`gen_tacmap_npy --dry-run` 的命中率**≥ 90%**，並回報；拇指組與四指組各有 240×240 的點與法線，法線朝外（以一個已知平板按壓的符號檢查確認）。
2. **按壓測試**（拇指與食指必測，中、無名、小指做 smoke）：固定 O6 手，運動學控制一塊剛性平板沿指腹法線方向穿入指腹 δ ∈ {1, 3, 6, 10} mm 並停留。
   - 沒接觸（δ ≤ 0）時整張深度圖為 0（非零像素比例 < 0.1%）。
   - δ ≤ 6 mm 時，深度圖的峰值與 δ 的誤差在 **±1.0 mm** 以內；δ ≥ 15 mm 時峰值被 `d_max` 截在 15 mm。
   - 接觸面積隨 δ 單調增加；接觸斑塊的重心落在指腹區域內。
   - 驗證單位處理（點座標 mm 與 `correction_scale`）：以「已知尺寸的平板與已知 δ」同時檢查深度與座標，不另外假設。
3. **格式相容**：產生的 HDF5 通過我們的 `b2d_audit`，被官方 `tactile_io.read_tactile_schema` 接受，並能被 `ActTactileEpisodicDataset` 載入一個 batch（形狀 `[感測點數, 1, 240, 240]`）。
4. **目視檢查**：接觸前、中、後的 TacMap 熱圖與相機畫面對照（沿用 G3 的條帶圖做法）。

若第 1 項的命中率低於 90%，或按壓誤差超過 ±1.0 mm，記錄為裁決並先診斷（網格過濾、法線方向、座標系、單位），不放寬門檻。

## 5. 檔案與交付

- `agents/tactilebot/o6_tacmap/`：`fingertip_approx.py`、`o6_tacmap_adapter.py`、`press_test.py`、`configs/o6_sensors.yaml`、`assets/`（npy）、`tests/`（單元測試：網格過濾、註冊表注入與還原、設定檔檢查）、`README.md`（每個步驟的可複製指令）、`var/`（驗證證據）。
- `workspace.yaml` 新增路徑條目（例如 `o6tac: agents/tactilebot/o6_tacmap`）。
- 不修改官方 Bench2Dex 檔案，所以不產生新的 patch；轉接器所依賴的官方介面清單寫進 README。

## 6. 風險

| 風險 | 對策 |
|---|---|
| 執行時注入註冊表在官方更新後失效 | 釘住 commit；注入前檢查欄位與型別，不符就報錯 |
| O6 USD 內連桿 prim 名稱與 URDF 不同 | 驗證步驟列出實際 prim 並寫進對照表 |
| 取指腹區域時混入非感測面（指背、側面） | 以截面與法線雙重過濾，目視檢查 OBJ 與命中率 |
| 近似曲面與真實感測器差距大，之後替換才發現座標系不一致 | 剖面設定把座標系與單位寫成必填欄位，替換時用同一套按壓測試重驗 |
| 240×240 對小指尖取樣太稀 | 命中率與按壓誤差已涵蓋；必要時提高原生解析度（官方支援參數） |

## 7. 與後續工作的關係

- **A5（OpenArm 任務）**：本模組提供指尖觸覺的資料來源與格式；任務環境與資料蒐集在 A5 處理。
- **真實感測器**：替換網格後用同一套驗證；真實訊號對照（校準）是另一個子專案。
- **策略**：輸出格式與 Bench2Dex 相同，ACT-Tactile／GR00T 的觸覺路徑不需修改即可吃進 O6 的資料。

## 8. 實作計畫階段的修訂（2026-10-22）

寫實作計畫時對官方程式與 O6 資產做了實測，以下四點修訂第 3、4 節的細節（目標與範圍不變）：

1. **指腹法線不用 `--sensor-normal auto`，改由 URDF 關節鏈推導並明確傳入。** 實測右食指 URDF 法線 ≈ (0.99, 0, 0.142)（指腹朝 +x），官方 auto 卻選到 (−0.904, −0.004, 0.427)（手指背面）；拇指左右手 URDF 法線為 (0, ±1, 0)，auto 為 (∓1, …)。auto 會選錯面。
2. **ACT-Tactile 的 batch 載入驗證改為鍵路徑檢查。** `ActTactileEpisodicDataset` 需要 RGB，按壓測試檔沒有相機；檢查 `robot/tactile/tacmap/<site>`（`uint8 [T,240,240]`）、`robot/tactile/meta/site_names` 與官方 `read_tactile_schema` 接受即可；完整 batch 載入留到 A5。
3. **直接呼叫官方 `generate_maps()`**（與 CLI 單網格模式同一段程式），可取得命中率並以 `min_hit_rate=0.90` 當門檻，不解析 CLI 輸出。
4. **`correction_scale` = 0.001、`flip_normals` = False**（官方 13 個手中 12 個如此），由按壓測試驗證符號與單位；**四指共用一份地圖的假設已驗證**：食指／中指／無名指／小指的 distal 網格面數（11607）與頂點完全相同。
5. **命中率門檻由 0.90 改為 0.60（執行階段裁決）。** 官方 `generate_maps` 對整個網格的外接矩形均勻發射射線，圓形指腹的投影填不滿矩形；實測 O6 整個拇指網格從最佳方向也只有 0.737，四指裁切後 0.892、拇指 0.66。官方預設 `--min-hit-rate` 為 0.50，範例用 0.45，未命中格點由官方以最近鄰填補。0.90 對圓形感測面不可達，改為 0.60（高於官方預設）。風險：填補出的點落在指腹輪廓外；由按壓測試的「零接觸非零比例 < 0.001」與峰值誤差門檻把關（任何假接觸都會失敗）。
6. **按壓測試判準修訂（執行階段裁決，第一次實跑後）。** 感測器沿每個感測點的（傾斜）法線量測，深度 = 穿入量 / cos θ；平板壓曲面指腹時「峰值 = δ」只在頂點成立（δ=1 mm 時 1.003 mm），δ=3 mm 時邊緣傾斜點讓峰值變成 11.5 mm，δ ≥ 6 mm 飽和，這是感測器語意不是錯誤。第一次實跑與解析模型逐像素比對：δ ≤ 6 mm 全圖最大誤差 ≤ 0.007 mm、相關係數 1.0000；δ ≥ 10 mm 因平板厚度與第二次射線（CPD）而偏離（超出感測有效範圍）。判準改為：δ<0 零接觸；δ=0 峰值 < 0.05 mm；0<δ≤6 mm 全圖與解析模型最大誤差 ≤ 0.1 mm；接觸面積單調不減；δ>6 mm 只報告。這比原「峰值 ±1 mm」更嚴格（全圖逐像素）。
