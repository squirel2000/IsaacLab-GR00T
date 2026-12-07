# HDMI 名稱對照表

<!-- 由 tools/glossary.py 產生。 -->

## Registry 節點

| 舊代碼或別名 | 名稱 | 意義 |
| --- | --- | --- |
| `skill.hdmi_insert_l1.v3`, `L1 v3`, `技能 v3`, `l1_f3f` | `skill.hdmi_insert.v3` | HDMI 插入技能 v3 |
| `skill.hdmi_insert_l1.v4`, `L1 v4`, `技能 v4`, `l1_f3f_v4` | `skill.hdmi_insert.v4` | HDMI 插入技能 v4 |
| `skill.hdmi_insert_l1.v5.1`, `L1 v5.1`, `技能 v5.1`, `l1_f3f_v51` | `skill.hdmi_insert.v5.1` | HDMI 插入技能 v5.1 |
| `policy.act_v_delta.v1`, `ACT-V-Δ` | `policy.hdmi_act_transport.v1` | ACT 空中搬運策略（視覺、相對動作） |
| `pipeline.hdmi_b2_delta.v1`, `② B2-Δ v1`, `admission_b3` | `pipeline.hdmi_act_transport_skill_insert.v1` | ACT 搬運＋技能插入 v1（交接球 3 mm） |
| `pipeline.hdmi_b2_delta.v2`, `② B2-Δ v2`, `admission_b4` | `pipeline.hdmi_act_transport_skill_insert.v2` | ACT 搬運＋技能插入 v2（交接球 4 mm＋補救） |
| `pipeline.hdmi_eh.v1`, `① EH` | `pipeline.hdmi_act_early_handover.v1` | ACT 提早交接＋補救 |
| `pipeline.hdmi_rh.v3`, `RH v3` | `pipeline.hdmi_act_handover_at_depth.v3` | ACT 推到底部深度再交接 |
| `policy.act_vtf_delta_r.v1`, `ACT-VTF-Δ-R`, `#4` | `policy.hdmi_act_full_insert.v1` | ACT 全程插入策略（視覺＋觸覺＋力，含壓孔緣示範） |

## 階段

| 舊代碼 | 名稱 | 意義 |
| --- | --- | --- |
| `S0` | `baseline` | 基準（直推）。以直推取得插入基準。 |
| `S1` | `truth_upper_bound` | 真值上限。使用模擬真值估計技能可達的表現上限。 |
| `S2` | `sensor_model` | 讀數模型。以感測讀數估計插入所需的狀態。 |
| `S3` | `closed_loop` | 閉迴路。以感測回授調整插入動作。 |
| `S4` | `vision_approach` | 視覺接近。以視覺觀測定位插孔並接近。 |
| `S5` | `failure_library` | 失敗庫（故障注入）。注入故障，收錄失敗案例與觀測。 |
| `S6` | `robustness` | 穩健性。評估擾動下的技能表現。 |
| `S7` | `sealed_admission` | 封存准入。用封存條件與事先登錄的門檻驗證技能。 |
| `S8` | `distillation` | 蒸餾。收資料→訓練 ACT→部署。 |

## 門檻

| 舊代碼 | 名稱 | 意義 |
| --- | --- | --- |
| `G1` | `success_rate` | 乾淨插入並拔出。乾淨插入並拔出的成功率，其 Wilson 95% 下界 ≥ 0.90。 |
| `G2` | `false_seat` | 誤判插到底。誤判插到底的次數 = 0。 |
| `G3` | `pad_force` | 墊力。墊力 ≤ 3 N，且不觸上限。 |
| `G4` | `inhand_rotation` | 手中轉動。手中轉動 < 0.3° 的回合數 ≥ 36/40。 |
| `G5` | `cycle_time` | 週期時間。週期時間 ≤ 60 s 的回合數 ≥ 36/40。 |
| `G6` | `truth_free` | 不用真值。判斷不用真值，使用 0 token。 |

## 指標

| 舊代碼 | 名稱 | 意義 |
| --- | --- | --- |
| `R13` | `inhand_rot_deg` | 手中轉動。比較初次接觸插孔前一個 tick 與卸載結束時，插頭相對手部姿態的 SO(3) 轉角，單位為度。R13 原為規則編號。 |
| `d_hat` | `contact_distance_mm` | 接觸距離。接觸模型的參考距離，單位為 mm。 |
