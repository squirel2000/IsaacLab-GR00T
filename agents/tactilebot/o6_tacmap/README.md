# o6_tacmap — OpenArm＋O6 曲面指尖 TacMap 模擬模組（A4）

用 Bench2Dex 官方 TacMap 流程，替 O6 手的五根指尖產生觸覺模擬（每個感測點一張 240×240 的穿透深度圖，`d_max`=15 mm）。
本期以 O6 的 `*_distal` 指腹曲面當**近似**感測表面，把「網格 → TacMap → 接進 O6 → 輸出 HDF5」整條流程跑通並驗證；
日後拿到 ViTai VT-GF515／Daimon DM-Tac FM 的真實 STEP 只需替換網格。**不修改任何官方 Bench2Dex 檔案**（官方 commit `fd90dcc`）。

設計：`docs/superpowers/specs/2026-10-22-a4-curved-tacmap-o6-design.md`（含 §8 的執行階段裁決）　計畫：`docs/superpowers/plans/2026-10-22-a4-curved-tacmap-o6.md`

## 目錄

| 路徑 | 內容 |
|---|---|
| `configs/o6_sensors.yaml` | 解析度、`d_max`、`correction_scale`、分組、連桿對照、裁切參數、命中率門檻 |
| `fingertip_approx.py` | 由 URDF 推導指腹法線、裁切指腹曲面 |
| `gen_assets.py` | 產生 `assets/`（裁切 OBJ、`*_point/normal.npy`、`manifest.json`） |
| `o6_tacmap_adapter.py` | 執行時把 O6 注入官方註冊表（`register_o6` / `unregister_o6`） |
| `press_test.py`／`check_press.py` | Isaac Lab 按壓測試（視窗模式）／驗收與報告 |
| `write_press_h5.py` | 用官方 `HDF5EpisodeWriter` 寫成 HDF5 並做格式檢查 |
| `var/` | 驗證證據（`press/PRESS_REPORT.md`、熱圖、log、HDF5 稽核） |

## 依賴的官方介面

`tools/asset/gen_tacmap_npy.generate_maps`、`_urdf_pad_normal`；`collector.tacmap_configs.{ROBOT_KEY_TO_TACMAP_CFG, TacMapHandCfg, TacMapNpyGroup, resolve_tacmap_site_body_name}`；
`collector.tactile.{ROBOT_KEY_TO_SITE_NAMES, SUPPORTED_TACTILE_ROBOT_KEYS}`；`collector.tacmap_rig.TacMapRig`；`collector.hdf5_writer.HDF5EpisodeWriter`；`policy/GR00T_n15_Tactile_Cross/tactile_io.read_tactile_schema`。
轉接器在注入前檢查 `TacMapHandCfg`／`TacMapNpyGroup` 欄位，官方改動時直接報錯。

## 步驟（工作目錄為 repo 根目錄；環境 `env_b2d`）

```bash
PY=/home/asus/miniforge3/envs/env_b2d/bin/python
$PY -m pytest agents/tactilebot/o6_tacmap/tests -q -p no:cacheprovider      # 單元測試
$PY agents/tactilebot/o6_tacmap/gen_assets.py                                # 產生 TacMap 資產
DISPLAY=:0 OMNI_KIT_ACCEPT_EULA=YES ACCEPT_EULA=Y $PY agents/tactilebot/o6_tacmap/press_test.py --side right --finger index   # 按壓測試（一次一根手指）
$PY agents/tactilebot/o6_tacmap/check_press.py                               # 驗收＋報告
$PY agents/tactilebot/o6_tacmap/write_press_h5.py                            # 寫 HDF5 並檢查格式
```

## 實測結果（2026-10-22）

- **資產命中率**：RTH 0.661、R4F 0.892、LTH 0.665、L4F 0.892（門檻 0.60；見「已知限制」）。
- **按壓測試**：右手五指＋左手拇指、食指共 7 個感測點全部通過。0 < δ ≤ 6 mm 時整張深度圖與解析模型的最大誤差 ≤ 0.0016 mm（δ=0 的峰值 ≤ 0.002 mm）；
  δ<0 為零接觸；δ=0 峰值 ≤ 0.002 mm；接觸面積與 uint8 tacmap 峰值單調不減。完整表格見 `var/press/PRESS_REPORT.md`，熱圖見 `var/press/heatmaps_*.png`。
- **格式**：七個 HDF5 全部被官方 `read_tactile_schema` 接受（`var/h5_check.log`）。

## 已知限制與重要語意

- **感測器量測的是沿傾斜法線的距離**：深度 = 穿入量 / cos θ；平板壓曲面指腹時峰值不等於 δ（頂點成立，邊緣傾斜點會放大，超過 `d_max` 的點回傳 0 而不是截斷）。
  所以驗收是「全圖與解析模型比對」，不是「峰值 = δ」。δ > 6 mm 超出感測有效範圍（平板厚度、第二次射線），只報告。
- **命中率門檻 0.60**（官方預設 0.50）：圓形指腹填不滿外接矩形（整個拇指網格最佳方向也只有 0.737），未命中格點由官方以最近鄰填補。填補點與真實邊緣點重合，不會產生假接觸，實際代價是邊緣像素被複製（拇指約 36%、四指約 12%），而邊緣的 cos θ 小、深度增益大；若日後換成命中率 ≈0.7 且內部有大洞的網格，門檻無法察覺（待辦：加內部洞檢查）。
- **逐像素並非單調**：深度 > `d_max` 的邊緣傾斜點讀 0，所以按壓加深時接觸像素總數上升，但個別像素（約 2500–3300 個，4.5→6 mm）會掉回 0；這是官方感測器語意，策略看到的訊號對按壓深度並非逐像素單調。
- **近似指尖**：感測表面就是 O6 的 distal 指腹曲面（四指共用食指的地圖，已驗證四指網格完全相同），**不含真實感測器校準**（深度對力、與真實訊號比對）。
- **`b2d_audit`**：對按壓測試檔只會報「無相機」與「缺 homing 標記」兩項錯誤（這些檔案本來就沒有相機與 homing）；tactile 欄位無錯誤（完整輸出見 `var/h5_audit.log`；稽核器每種錯誤只列前 5 個檔）。另有 `action/commanded` 無欄位的 WARN（官方寫入器對無動作資料的輸出）。每個檔只含一個感測點，所以跨 episode 的 site_names 比對會報差異，屬預期。
- ACT-Tactile 的完整 batch 載入需要 RGB，留到 A5（有相機的 OpenArm 任務）驗證。
- `press_test.py` 存檔後以 `os._exit(0)` 結束（`simulation_app.close()` 會卡住）。

## 替換成真實感測器網格

1. 把 STEP 轉成 OBJ（單位、座標系與連桿一致）；2. 改 `configs/o6_sensors.yaml` 的 `mesh_for`（必要時加縮放／位移）；3. 重跑 `gen_assets.py` 與按壓測試，用同一套驗收確認。
