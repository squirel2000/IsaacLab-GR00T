# OpenArm + LinkerHand O6 倒水技能系統：接手說明

> **目前階段：M5 完成，部署版 `graph.pour_water.v3`（2026-11-23 18:28 由使用者選定）。下一個里程碑是 M6「示範 → 技能」，尚未開工。**
>
> 完整說明（流程圖、技能庫、腳本、學習重點）見 HTML 報告：https://claude.ai/artifact/PZ5DPTCAwo8Qcg7H2vUU68
> （原始檔 `agents/openarm-agentbot/reports/report_deploy/index.html`，由同目錄 `build.py` 從 registry 產生）。

## 1. 這是什麼

在 Isaac Sim 5.1 的倒水任務裡，OpenArm 雙臂加 LinkerHand O6 靈巧手，用三層分工完成「抓杯 → 搬到杯墊 → 放好 → 倒水」：

| 層 | 負責 | 執行時的檢查 |
|---|---|---|
| **技能 skill**（0 token） | 到交接點、搬運、收手、倒水、失敗後的復原 | G1 持杯、G3 直立、G5 放好（只讀感知與本體感覺） |
| **VLA**（GR00T N1.7 150k，FluxVLA 服務） | 最後幾公分的抓與放 | 停止規則：拇指受阻＋手升 20 mm |
| **LLM agent**（Codex，只在必要時） | 調參、修補失敗、**提案修改執行圖** | gate：結構＋登錄、handler 契約、離線運動學 |

**部署後正常路徑 0 token。** 所有判斷都只讀部署時拿得到的訊號（ZED 2i＋SAM3 感知、關節本體感覺），模擬真值只用來計分。

## 2. 最終結果（DR 開、GUI 錄影、沒用過的 seed）

| 版本 | 新 seed | impact 重跑 | 狀態 |
|---|---|---|---|
| v1（M3，直線接近） | 4150–4199：48/50 | — | 已准入 |
| v2（M4，人工：上方 3 cm＋退回直線） | 4200–4249：50/50 | 4100–4149：48/50；0–49：50/50 | 已准入（備選） |
| **v3（M5，LLM 提案：上方 1 cm，不需退回邊）** | **4250–4299：50/50** | **4100–4149：49/50；0–49：50/50** | **已准入、部署中** |

- v3 在 4100–4149 唯一的失敗 4127 是**運動學極限（不可達）**：關節到硬限位，任何接近路徑都到不了。這類 seed 只標記，不再測試，但仍計入分母。
- 技能登錄檔 `registry.json` 共 39 個元件：28 已准入、7 退回、3 退役、1 候選；另有 43 條耦合邊。
- 離線單元測試全過（`openarm_agent/tests`）。

## 3. 檔案在哪裡

程式碼在 `agents/openarm-agentbot/openarm_agent/`。執行時用的 Isaac Lab 在 `engines/sim/IsaacLab`（不在本 repo 的版本控制內）。

| 路徑 | 內容 |
|---|---|
| `agents/openarm-agentbot/registry/DEPLOYED.json` | **唯一的部署指標**：記錄用哪個 graph／pipeline、md5、選定時間、備選版 |
| `agents/openarm-agentbot/registry/registry.json` | 技能登錄檔：版本、准入證據（run、seed、n/pass、門檻、pin 住的版本）、耦合 |
| `agents/openarm-agentbot/registry/graph_pour_water_v{0..3}.json` | 執行圖。v0 含真值邊、不可部署；v1–v3 可部署 |
| `.../openarm_agent/__main__.py` | **唯一入口** `python -m openarm_agent <指令>`：`run`、`bench-grasp`、`train-rrl`、`bench-rrl`、`calibrate`、`build-registry`、`build-graphs`、`propose`、`offline-check`（套件結構見 `openarm_agent/README.md`） |
| `.../openarm_agent/runtime/runner.py` | `run` 指令的主程式：`--exec_graph` 跑圖，`graph_handlers` 把 op 綁到機器人 API |
| `.../openarm_agent/graph/exec_graph.py` | `run`、`check_graph`（結構、無真值邊、BOM 覆蓋）、`bom_of` |
| `.../openarm_agent/registry/skill_registry.py` | `Registry`：`bom_check`、`impact`、`check_run`；`RegistryLibrary` 提供復原技能查找 |
| `.../openarm_agent/graph/edit/` | M5：`digest`（失敗證據）→ `propose`（LLM）→ `gate`（`ops` 7 種型別化修改＋`kinematics` 離線 Pink IK） |
| `.../openarm_agent/verify/deploy_verifiers.py`、`vla/stops.py` | G1／G3／G5 檢查器、VLA 停止規則（純函式） |
| `.../openarm_agent/recovery/library.py`、`recovery/repair.py`、`recovery/r3_fixes.py` | 失敗分類 → 復原技能（0 token）→ 必要時 LLM 修補 |
| `.../openarm_agent/rl_grasp/` | 殘差 RL 抓取（R2 checkpoint：`model_99.pt`） |
| `.../openarm_agent/perception/live.py`、`perception/pose.py`、`perception/zed2i.py` | ZED 2i 雙目＋SAM3 物體姿態 |
| `agents/openarm-agentbot/tools/chain_local.sh`、`servers.sh` | 跑 arms 的 chain 腳本（共通參數都在裡面）、啟動 FluxVLA／SAM3 |
| `agents/openarm-agentbot/docs/milestones/m*/` | 每個里程碑的 `DESIGN.md`、`REPORT.md` |
| `agents/openarm-agentbot/docs/HANDOFF_M6.md` | M5 之後的介面、規則與未決項目 |
| `agents/openarm-agentbot/var/runs/` | 執行輸出（不進 git） |

## 4. 先跑離線檢查（不需模擬器，約 10 秒）

```bash
cd ~/Gits/IsaacLab-GR00T/engines/sim/IsaacLab
~/miniforge3/envs/env_isaaclab/bin/python -m pytest -q -p no:cacheprovider /home/asus/Gits/IsaacLab-GR00T/agents/openarm-agentbot/openarm_agent/tests
```

檢查部署圖與登錄檔是否一致，並列出「改某元件要重跑什麼」：

```bash
cd ~/Gits/IsaacLab-GR00T/agents/openarm-agentbot && python3 - <<'EOF'
import json
from openarm_agent.graph.exec_graph import check_graph, bom_of
from openarm_agent.registry.skill_registry import Registry
R = "/home/asus/Gits/IsaacLab-GR00T/agents/openarm-agentbot/registry"
reg = Registry(f"{R}/registry.json")
g = json.load(open(f"{R}/graph_pour_water_v3.json"))
print("check_graph:", check_graph(g, reg) or "OK")
print("BOM:", sorted(bom_of(g)))
for j in reg.impact("motion.approach_clear.v2")["jobs"]:
    print("rerun", j["node"], j["seeds"], j["n"])
EOF
```

`check_graph` 回傳空清單代表通過。`impact` 列出的就是換掉該元件後必須重跑的 benchmark。

## 5. 在模擬器跑部署版

**機器分工**：模擬器、FluxVLA、SAM3 都在本機 .185 的 4090 上。
- 模擬器開 GUI 錄影、DR 開。
- FluxVLA 約 10 GB VRAM（`:3333`）。啟動前先看 GPU 上有沒有別人的工作，不要動到。
- SAM3（`:8114`）由 chain 腳本自己啟動和關閉。
- **時間**：每集約 2 分鐘，50 集約 1.7 小時。

1. 啟動 VLA。指令會印出 PID，跑完後用這個 PID 停掉：
   ```bash
   ~/Gits/IsaacLab-GR00T/agents/openarm-agentbot/tools/servers.sh vla
   ```
2. 寫一個 arms 檔，每行格式是 `NAME SEEDS 參數…`。`tools/arms_v3_deploy.txt` 就是部署 v3 的設定（種子 4250–4299），複製後改第二欄即可。下例是同樣的設定；`--vla_stops` 就是部署用的停止參數：
   ```text
   v3_demo 4300-4309 --vla 127.0.0.1:3333 --vla_hybrid --vla_hold right --vla_stops '{"pick":{"gap_rad":0.0445,"lift_m":0.02,"close_steps":3,"open_steps":3},"place":{"gap_rad":0.0445,"close_steps":3,"open_steps":3}}' --exec_graph /home/asus/Gits/IsaacLab-GR00T/agents/openarm-agentbot/registry/graph_pour_water_v3.json
   ```
3. 啟動 chain（不要包在含 `runtime/runner.py` 字樣的指令裡，否則 chain 的重疊檢查會誤判而拒絕執行）：
   ```bash
   setsid -f ~/Gits/IsaacLab-GR00T/agents/openarm-agentbot/tools/chain_local.sh arms_v3_demo.txt
   ```
   `chain_local.sh` 已帶齊共通參數，包括：
   - DR、固定頭部相機
   - 即時感知、部署檢查器、量測式放置
   - R3-F／G 修正旗標
   - 殘差抓取 checkpoint
   - registry
4. 結果在 `agents/openarm-agentbot/var/runs/chain/<NAME>/`（可用 `R=` 改輸出目錄）：
   - `episodes.jsonl`：每集一行，含 seed、成功與否、經過的節點與 outcome。
   - `videos/<seed>.mp4`：每集錄影。
   - `chain.log`、`HEARTBEAT`：進度。

**加上嚴格登錄檢查**（建議）：再加 `--registry registry.json --registry_pipeline pipeline.pour_water.v3 --registry_strict`。啟動時會比對參數與權重 md5 是否和准入時一致，不一致就拒跑。

## 6. 怎麼改東西：每次改版都走同一條准入路

1. **先離線**：寫出能重現上次失敗的離線檢查（幾何、運動學、力上限），確認新設計能通過。沒過就不上模擬器。
2. **技能生產 SOP ①–⑧**：
   - ① 來源
   - ② agent 調參
   - ③ 檢查器先證明抓得到假成功
   - ④ 固定 seed × 0／3／10 mm 誤差的基準
   - ⑤ RL 補強
   - ⑥ 整合測試
   - ⑦ 新 seed ≥ 90%
   - ⑧ 登記進 registry
3. **改執行圖**：
   - 用 `graph.edit.ops` 的型別化修改：`set_arg`、`add_component`、`add_outcome`、`insert_node`、`add_edge`、`redirect`、`set_id`。
   - 再經 `gate.evaluate(..., kinematics=...)` 檢查。
   - M5 的 LLM 提案流程：`tools/live_propose.py`（最多回饋 3 次）；離線驗收：`tools/offline_check.py`。
4. **准入**：
   - 在新 seed 上 ≥ 90%（DR 開）。
   - 跑完 `registry.impact()` 列出的所有重跑。
   - 寫入 evidence，狀態改成 `admitted`。
5. **部署**：改 `DEPLOYED.json`，這一步由人決定。

## 7. 常見陷阱

- 例外發生後 `simulation_app.close()` 會卡住。`runner` 已改成印出 traceback 後直接 `os._exit(1)`。
- 用 `setsid -f` 啟動時，`pgrep` 馬上看到的 PID 是一個很快結束的包裝程序。要等的是 `chain_local.sh` 的 PID。
- `sam3_up` 會切換工作目錄，所以 arms 檔要寫絕對路徑。
- 跑測試或模擬需要 snapshot 的環境變數（見 `config.yaml`）：`OPENARM_GR00T_SCRIPT_ROOT`、`OPENARM_EVALBOT_HARNESS`，以及 `PYTHONPATH=…/pydeps`。
- VLA 每次執行的結果本來就有差異（例如 4115 有時抓不穩）。比較時看成功率和決策路徑，不要比逐格軌跡。
- G5 門檻維持 13.5 mm。收緊到 12 mm 的版本已測過（46/50），不採用。

## 8. 還沒做的（M6–M9，需要使用者同意才開工）

| 里程碑 | 要準備什麼 | 驗收門檻 |
|---|---|---|
| M6 示範 → 技能 | 一段倒水示範錄製（ZED 2i＋Manus 手套＋PICO）→ V2D → SOP | DR 開、新 seed 90–95% |
| M7 人類修正 → 技能 | 針對沒能復原的失敗，錄遙操作修正軌跡（同時給 DAgger 用） | 新失敗狀態 ≥ 90% |
| M8 RL 規模擴充 | Pegasus headless 執行規則，並用 GUI 錄影抽驗 | 與本機 GUI 版一致 |
| M9 實機殘差微調 | 實機量測介面、安全界限 | 另訂 |

其他未決項目：
- 碰撞幾何（接觸模型）的獨立驗證。
- 回到 idle 時偶爾會推到杯子（4151、4218）。
- `pour()` 裡瓶子與櫃子的位置仍用固定場景值。

## 9. 報告

| 報告 | 連結 |
|---|---|
| 部署版說明（本次） | https://claude.ai/artifact/PZ5DPTCAwo8Qcg7H2vUU68 |
| 進度總覽 | https://claude.ai/artifact/9nw63mnsehpAcyM9KUHbNd |
| 流程播放器（影片＋可點時間軸） | https://claude.ai/artifact/Wnw258mjeKxqpHcZ3d1Rxb |
| M1 閉迴路品質 | https://claude.ai/artifact/ExZjMPP2R8dBUMJwggwbmz |
| M2 技能登錄 | https://claude.ai/artifact/GoF8gKxzVtCGCWpX3Xojnu |
| M3 可部署執行圖 | https://claude.ai/artifact/LzdYDSpH3rpZmyKYdpPaZp |
| M4 接近路徑防撞杯 | https://claude.ai/artifact/1g5UdgsDK4nkuTcraMnsjg |
| M5 LLM 改圖 | https://claude.ai/artifact/Bd99j1BZ6iju9jmxVNMcK9 |
| 簡報 | `agents/openarm-agentbot/reports/report/deck/v2/build_deck_v8.js` 產生 `OpenArm_O6_SkillSystem_v8_20261204.pptx`（pptx 與 media 不進 git） |

