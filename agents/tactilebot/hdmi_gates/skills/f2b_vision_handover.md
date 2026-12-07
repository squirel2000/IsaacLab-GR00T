# F2b 腕部＋頭部相機視覺：交接給主線 N0／S4（2026-11-25）

ForceHarness 評估 session 的 F2 因為主線 N0／S4 還沒接好，自己做了一套視覺。它已經在模擬裡驗證過，
主線可以直接使用，不必重做模擬與測試。F4 時 F 路線會改用主線的 N0；在那之前兩邊共用這一套。

## 做什麼

- 頭部 RGB-D：粗定位插座開口（world XYZ），把夾爪帶到觀察點。
- 腕部 RGB-D（安裝座往指尖方向傾斜 9°）：同一張影像同時看到插頭尖端與開口，量
  「尖端相對開口」的 short／long／yaw／高度。只用 yaw；視覺估的傾斜誤差 1.2–2.3°，不採用。
- 外點檢查：頭部與腕部開口差 ≤ 2 mm；連續兩張 ≤ 0.2 mm、≤ 0.8°。

## 準確度

- 離線 18 張乾淨影像（F2b-2）：18/18 通過 R1（相對 xy ≤ 0.3 mm、yaw ≤ 1°），實測約 ≤ 0.13 mm、≤ 0.10°；
  頭部 3D 誤差 < 1 mm。報告：`var/hdmi_gates/skill/fh_f2b2/report.md`。
- 模擬即時（F2d／F2e）：≤ 0.09 mm、0.07°；正式批次 18 組的 yaw 誤差最大 0.111°（`fh_f2_formal/score.md`）。

## 程式

| 檔案 | 內容 |
|---|---|
| `hdmi_gates/vision_rel_pose.py` | 離線 RGB-D 位姿估計：腕部開口平面＋倒角邊界、插頭 CAD 輪廓（角 2–5）、頭部 CAD 擬合 |
| `hdmi_gates/f2b_registration.py` | 相機註冊檢查、9° 光學安裝座、投影 |
| `hdmi_gates/f2b_capture.py` | 只用於拍攝的光學 prim（每次 render 都跟著手） |
| `hdmi_gates/vision_entry_skill.py` | `observe()`：V0／V1 與外點檢查（觀察點見 `OBSERVATION_MM`、`CLOSER_MM`） |
| `hdmi_gates/eval_vision_rel_pose.py` | 離線評分：`OMP_NUM_THREADS=4 OPENBLAS_NUM_THREADS=1 conda run -n env_gr00t python -m hdmi_gates.eval_vision_rel_pose` |

模擬旗標：`--fh-program vision_entry --wrist-cam-pitch-deg 9 --fh-slide-approach-sign -1`。
觀察點（相對開口 short, long, height mm）：(−12, 0, 6)、(−12, 0, 5)、(−10, 0, 6)；
接近方向要讓手臂與夾爪不擋頭部相機（規則 R2，`skills/hdmi_insert_rules.md`）。

## 限制

- 需要 Isaac Sim 的 RTX 相機成像；Pegasus H100 不支援，只能在 4090 上跑。
- 只量 yaw，不量傾斜；傾斜由接觸後的順應處理。
- 主線的 N0（深度＋SAM3）若之後更準或更泛用，F 路線在 F4 改接主線版本。
