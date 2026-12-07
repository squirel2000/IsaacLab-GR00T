# HDMI skill entry point

從 `agents/tactilebot` 用 `hdmi_skill/tools/run.sh` 啟動。它以 `UniVTAC-isaac51` 執行 `python -I -B`，設定 X11／Kit 環境，並以鎖與顯存檢查限制同時啟動數。CPU 檢查可直接執行 `CUDA_VISIBLE_DEVICES='' python -B -m hdmi_skill verify`。

| 指令 | 功能 |
| --- | --- |
| `episode --slot 1 [--plan-dir DIR]` | 透過 [run_snapshot.py](registry/hdmi_insert_v5_1/run_snapshot.py) 執行一集 HDMI 插入技能 v5.1。外部開發 plan 須含 40 筆互異 seed 的 `heldout.json` 與 `heldout.sha256`。 |
| `collect --episodes N [--seed-base N]` | 依 [DEPLOYED.json](registry/DEPLOYED.json) 的 `collect` 執行 HDMI 插入技能 v5.1。相同指令與輸出可續跑，完整回合會略過。 |
| `rollout --episodes N --mode deploy [--seeds FILE]` | 執行 ACT 搬運＋技能插入 v2。實測 tip 距觀測目標 4.0 mm 內交棒；觸發 T2 時先抬高至少 10 mm，再回到插入技能的觀測流程。 |
| `rollout --episodes N --mode act_only [--seeds FILE]` | 使用 ACT 空中搬運策略的 evaluator 與相同的 v5.1 scene／checkpoint，全程由 ACT 控制。 |
| `verify` | 執行 registry 與 v5.1 snapshot 的兩個 CPU verifier。 |

模擬指令接受 `--out`、`--record` 與 `--dry-run`。省略 `--out` 時，以本機日期建立 `var/runs/<YYYYMMDD>-<slot>-<operation>`，例如 `20261207-hdmi_insert-collect`。同名時加上 `-HHMMSS`。`--seeds` 讀取長度等於 `--episodes` 的 JSON 整數陣列。外部 seed 及 plan 只接受開發區間 `2100000000..2147483647`。Rollout 預設檢查 [registry.json](registry/registry.json) 的 SHA-256 與相依 manifest；`--no-registry-strict` 跳過 CLI 的檢查，frozen worker 的 snapshot／checkpoint 驗證仍會執行。

`var/runs/<name>/episodes.jsonl` 每集列出 outcome、seated、力峰值、手中轉動（`inhand_rot_deg`，輸出欄位 `r13_deg`）、執行秒數、原因與 tokens（0）。缺少適用的接觸階段時，該指標為 `null`。採集回合將 HDF5 存在 `episodes/<id>/attempt<N>/dataset/hdf5/`，包含 head、wrist、左右觸覺 RGB、已讀到的影像時間戳、phase、模擬時間、關節、EE 目標與 wrench。選用 MP4 在模擬結束後以 CPU 編碼。可用 `python -m hdmi_skill.collect.convert <run-dir> <output-dir>` 將完整回合轉為 UniVTAC 訓練格式。

採集沿用蒸餾階段（S8） [dr_config.json](collect/dr_config.json) 的分布與噪聲幅度，使用可重現的開發 seed。`collect` 的 head、wrist 來自原生攝影機快取。兩側觸覺以 30 Hz 讀取當前 IPC gel mesh，根據 v5.1 校正的無接觸表面重新計算觸覺 RGB，再對齊到 60 Hz HDF5。兩側各有 `source_tick`、`source_time_s`、`age_ticks`、`age_s`。

`episodes.jsonl` 的 `tactile_fresh` 與 `tactile_freshness` 記錄採集驗證結果，包括兩側各自的影格數、相異影格數與最大 age。兩側的 age 皆須小於等於 1/30 秒加一個 120 Hz tick。對 `fh_insert` 與 `fh_vertical_entry` 的合併影格，依來源 tick 去重後，兩側各須至少有 90% 相異的無噪聲觸覺 RGB。沒有接觸階段資料或驗證失敗時，回合標記為未完成，且採集回傳非零。

`episode` 與 `rollout` 以 12 Hz 模擬時間錄影，觸覺畫面同樣從當前 IPC gel mesh 重算。原生技能階段使用專用攝影機。ACT 控制期間使用 evaluator 查詢得到的 head、wrist RGB，從第一筆觀測開始錄影。

影片標示每路影像的來源時間。影像超過 0.25 秒未更新時會顯示 `camera not updated`。`episodes.jsonl` 和 `run_meta.json` 記錄各路延遲與過期比例。略過影片前 0.5 秒後，任一路過期比例超過 5% 會令 `record_ok` 為 false，並令 `episode` 或 `rollout` 回傳失敗。

`tools/gpu_validation.sh` 透過啟動守衛執行五個開發回合，相鄰啟動至少間隔 120 秒，同時最多兩個。它用 slot 1 的相同開發列比較未錄影 `episode`、`collect --nominal` 和錄影 `episode` 的插入結果與指標，並檢查採集觸覺新鮮度及錄影觸覺壓痕。壓痕檢查要求兩側在插入階段各至少三格的畫面平均絕對差大於 1 DN，且加上 marker 前後的影像都要通過。參考影像使用校正的無接觸 gel 表面。`deploy` 和 `act_only` 使用同一開發 seed 並驗證錄影新鮮度，另比較 `act_only` head 影像的首末影格。結果寫入 `SUMMARY.json` 與 `DONE`。

版本指標與證據見 [registry cards](registry/cards/) 和 [HDMI 插入技能 v5.1](registry/hdmi_insert_v5_1/SKILL.md)。名稱與歷史別名見 [命名規則](NAMING.md) 和 [名稱對照表](GLOSSARY.md)。維護流程見 [SKILL_LIBRARY_RUNBOOK.md](../../openarm-agentbot/docs/SKILL_LIBRARY_RUNBOOK.md)。
