# tactilebot

tactilebot 在 UniVTAC／Isaac Sim 5.1 上執行 HDMI 插入。HDMI 插入技能 v5.1 以視覺、觸覺及本體訊號進行對位、插入與退出，也是資料採集的 expert。部署流程先由 ACT 空中搬運策略控制自由空間運送，再交棒給 HDMI 插入技能 v5.1。

## 目錄

| 目錄 | 內容 | git |
| --- | --- | --- |
| `hdmi_skill/` | 入口 `python -m hdmi_skill`（`tools/run.sh`）、registry／DEPLOYED／cards、collect／rollout／record、CLI 測試 | 追蹤 |
| `hdmi_gates/` | 技能的開發版原始碼；凍結快照由它產生 | 追蹤 |
| `tests/` | `hdmi_gates` 的 CPU 測試與離線檢查 | 追蹤 |
| `patches/` | 套在 `engines/sim/UniVTAC`（d541e55）的 patch 0001–0003 | 追蹤 |
| `var/` | 執行輸出、凍結快照、checkpoint、准入證據（`var/hdmi_gates/` 不可修改） | 不追蹤 |

## 執行環境

| 項目 | 位置與準備方式 |
| --- | --- |
| 工作區 | 根目錄包含 `workspace.yaml`。以下指令從 `agents/tactilebot` 執行。 |
| UniVTAC | `engines/sim/UniVTAC` 的 `d541e55`。乾淨 checkout 依序用 `git apply --check`、`git apply` 套用 [patches](patches/) 的 `0001`、`0002`、`0003`。 |
| Conda | 在 UniVTAC 根目錄執行 `UNIVTAC_CONDA_ENV=UniVTAC-isaac51 bash scripts/install.sh`。用 `UNIVTAC_CONDA_ENV=UniVTAC-isaac51 bash scripts/install.sh --check` 檢查。影片需 FFmpeg（含 libx264）。 |
| 固定產物 | `var/hdmi_gates/` 內含 HDMI 插入技能 v5.1 snapshot、ACT checkpoint、registry pins 與驗證證據。安裝後以 `hdmi_skill/tools/run.sh verify` 檢查。 |
| GPU 與桌面 | RTX GPU、X11 `DISPLAY=:0`，每個 simulator 約用 9.2 GB。啟動需至少 10 GiB 可用顯存，同時最多兩個 HDMI simulator。 |

## 執行

```bash
hdmi_skill/tools/run.sh episode --slot 1 --record --out 20261207-hdmi_insert-episode
hdmi_skill/tools/run.sh collect --episodes 10 --out 20261207-hdmi_insert-collect
hdmi_skill/tools/run.sh rollout --episodes 1 --mode deploy --record --out 20261207-hdmi_act_transport_skill_insert-rollout
hdmi_skill/tools/run.sh rollout --episodes 1 --mode act_only --record --out 20261207-hdmi_act_transport-rollout
hdmi_skill/tools/run.sh verify
PRINT=1 hdmi_skill/tools/run.sh episode --slot 1
```

`collect` 執行 `hdmi_skill/registry/DEPLOYED.json` 的 collect 指標（技能 v5.1，預設開 DR 與雜訊）；`rollout --mode deploy` 執行 deploy 指標（ACT 搬運＋技能插入 v2）。啟動前會比對 registry 的 sha256，不符就拒絕（`--no-registry-strict` 可關閉）。所有模擬指令都支援 `--dry-run`。預設 episode 使用開發用 plan，`--plan-dir` 可指定帶 SHA-256 的外部開發 plan。Rollout 可用 `--seeds` 傳入開發用 seed 的 JSON 陣列，詳見 [CLI 說明](hdmi_skill/README.md)。

`--out` 相對於 `var/runs/`。省略時使用 `<YYYYMMDD>-<slot>-<operation>`，同名時加上 `-HHMMSS`。各 run 包含 `run_meta.json`、`episodes.jsonl`、各次嘗試的模擬日誌，及選用的 `videos/<id>.mp4`。採集另存 UniVTAC HDF5。完整執行回傳 `0`，模擬、輸出或驗證失敗回傳 `1`，參數、registry pin 或啟動守衛拒絕回傳 `2`。插入是否成功請看 `episodes.jsonl` 的 `outcome` 與 `seated`。

Registry、cards 與欄位見 [hdmi_skill/README.md](hdmi_skill/README.md)。技能庫維護流程見 [SKILL_LIBRARY_RUNBOOK.md](../openarm-agentbot/docs/SKILL_LIBRARY_RUNBOOK.md)。
