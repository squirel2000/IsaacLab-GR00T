# Dual-Agent Development — Mode A + Shared Project Context Layer

> **文件用途：** 將本文件完整交給具備 Repository 讀寫及 CLI 執行能力的 AI，要求其在目標專案內建構可重複使用的 Claude Code × Codex 協作工作流。本文件同時是建構規格與日後執行的 Runbook，而非單次開發任務。

## 1. Mission / 建構目標

建立以 **Claude Code 為 Orchestrator / Planner、Codex 為 Executor、Claude Code 的獨立 Session 為 Reviewer** 的 Mode A 工作流。利用 Git 版本管理的 Shared Project Context Layer，使兩種 Agent 可以跨 Session、跨模型接續工作，不依賴任何單一對話歷史。

核心流程：

```mermaid
flowchart TD
    H[Human: Requirements and Constraints] --> P[Claude: Explore and Plan]
    P --> D[Claude: Dispatch Task]
    D --> E[Codex: Implement and Test]
    E --> R[Claude: Fresh-context Read-only Review]
    R --> G{Quality Gate}
    G -->|Pass| S[Claude: Sync Context and Ready for Merge]
    G -->|Fixable; max 2 rounds| E
    G -->|Blocked or unresolved| H2[Human: Decision Required]
    S --> H3[Human: Merge or Deploy Approval]
    C[(Shared Project Context)] -.-> P
    C -.-> E
    C -.-> R
    S --> C
```

**設計原則：** Single Orchestrator、Single Writer per task、Evidence-based Review、Bounded Iteration、Persistent Context、Human-controlled deployment。不要預設雙方可以無限制地互相委派。

## 2. Instructions to the AI Builder / 建構指令

在目標 Repository 中實際完成以下工作，而不只是產出架構建議：

1. 檢查 Git root、branch、working tree、既有 `AGENTS.md`、`CLAUDE.md`、文件、測試、CI、Agent Skills 與已安裝的 Claude/Codex 委派介面。保留既有未提交變更及專案規則，不做覆蓋式初始化。
2. 建立或整合第 3 節的 Shared Project Context；從現有程式及文件填入可驗證的資訊。未知項目使用 `TBD` 並說明待確認事項，不捏造架構、版本或測試結果。
3. 將角色、權限、工作流程及驗收規則寫入共用 `AGENTS.md`；為 Claude 建立最小必要的 `CLAUDE.md` 或沿用既有載入機制。
4. 建立可重用的專案內 Mode A Runbook / Skill，以及必要的 Task、Review、Validation templates。若目前 Agent 支援 Skill，自動依實際版本的格式整合；否則先以 Markdown Runbook 實現，不強制安裝第三方 Framework。
5. 使用已確認可用的 Claude ↔ Codex 委派方式接通執行流程；先檢查本機 help、plugin 設定及權限，禁止假設未驗證的 CLI flag、plugin command 或 Session 參數。若不支援非互動式委派或獨立唯讀 Review，提供明確的手動交接方式並標記限制。
6. 執行第 10 節驗收；最後回報實際建立／修改的檔案、呼叫方式、測試證據、未解決問題與建議的啟動 Prompt。

預設只建構 Repository 內的工作流，不修改全域 Agent 設定、不自動安裝外部套件、不 push、merge、部署或操作真機。需跨出此範圍時才向 Human 請求批准。

## 3. Shared Project Context Layer

建議目錄（若專案已有等效文件，沿用並建立索引，避免重複維護）：

```text
<repository>/
├── AGENTS.md                    # 跨 Agent 共用規則與 Context 索引
├── CLAUDE.md                    # Claude 載入共用規則及薄層專屬設定
├── docs/
│   └── agent/
│       ├── SPEC.md              # Requirements / Constraints / Acceptance
│       ├── ARCHITECTURE.md      # Architecture / Interfaces / Data Flow
│       ├── PLAN.md              # Active tasks / scope / approved plan
│       ├── STATUS.md            # Current state / next action / blockers
│       ├── DECISIONS.md         # Accepted decisions and rationale
│       ├── REVIEW.md            # Read-only review findings and disposition
│       ├── VALIDATION.md        # Commands / evidence / results
│       ├── RUNBOOK.md           # Mode A execution protocol
│       └── templates/
│           ├── TASK.md
│           ├── REVIEW.md
│           └── VALIDATION.md
├── src/                         # Existing project layout, do not relocate
└── tests/                       # Existing tests, do not relocate
```

### 3.1 文件責任與更新時機

| File | Owner / Writer | 更新時機與最小內容 |
|---|---|---|
| `AGENTS.md` | Claude / Human | 共用規則、專案 Context 索引、build/test 指令、權限及 completion rules |
| `CLAUDE.md` | Claude | 僅 Claude 專屬規則及共用規則的載入方式；避免複製全文 |
| `SPEC.md` | Claude / Human | 需求、non-goals、限制及可量測 Acceptance Criteria；需求改變時更新 |
| `ARCHITECTURE.md` | Claude | 模組責任、API、資料流、執行環境及相依性；接受架構變更後更新 |
| `PLAN.md` | Claude | Task ID、scope、步驟、依賴、驗證方式及禁止修改區域 |
| `STATUS.md` | 當前持有 task write authority 的 Agent | 狀態、當前 Task ID、owner、baseline、next action、blocker；每次正式交接更新 |
| `DECISIONS.md` | Claude | 已接受的重要決策、替代方案、原因、影響與適用條件 |
| `REVIEW.md` | Claude Orchestrator | 將獨立 Reviewer 的唯讀報告寫入，保留 finding ID、證據與處理結果 |
| `VALIDATION.md` | Codex / 當前 Executor | 實際指令、環境、exit code、結果、artifact/log 路徑及未執行項目 |
| `RUNBOOK.md` / templates | Claude | 協作規則變更時；不作為每次任務流水帳 |

### 3.2 Context Loading & Consistency

- `AGENTS.md` 是共用 Agent 指令的 single source of truth；`CLAUDE.md` 優先使用已驗證的匯入或原生載入方式，例如受支援時使用 `@AGENTS.md`。若無法自動載入，明確要求 Claude 先讀取 `AGENTS.md`。不另外維護重複的 `CODEX.md`。
- 每個 Session 先讀 `AGENTS.md`、`STATUS.md`、當前 `PLAN.md`，再依任務範圍讀 `SPEC.md`、`ARCHITECTURE.md`、`DECISIONS.md` 等。Reviewer 只載入審核所需的 spec、scope、diff、test evidence 與相關原始碼，不繼承作者推理歷史。
- 需求以已批准的 `SPEC.md` 為準，實作範圍以當前 `PLAN.md` 為準；如兩者衝突，不擅自改需求，回報 Orchestrator。Agent 規則不得凌駕 Human 明確授權及工具安全限制。
- 所有任務以唯一 `task_id`、Git branch/worktree、baseline commit 與結果 diff 對應。避免將完整對話、重複分析、巨量 log、credentials 或敏感公司資料寫入 Context 文件。大型 artifacts 留在原有儲存位置，文件只記錄索引與必要摘要。
- Context 文件由 Agent 在交接及 milestone 時更新；不要讓 Human 手動維護。歷史過長時可保留已批准決策及證據索引，將完成任務歸檔，不刪除未解決事項。

## 4. Roles & Authority

| Role | 責任 | 禁止事項 |
|---|---|---|
| Human / Technical Lead | 定義需求與限制；批准高風險變更、部署及重要架構決策 | 不需手動整理每次 Agent 交接 |
| Claude Orchestrator | 探索程式、規劃、指定 scope 與 acceptance、委派 Codex、處理 Review、同步 Context | Codex 持有 write authority 時不得修改相同 working tree 的實作；不得暗中放寬驗收標準 |
| Codex Executor | 實作、debug、build、test、記錄 diff 及驗證證據；必要時回報 plan discrepancy | 不可擅改需求、架構、無關檔案或委派回 Claude 形成遞迴 |
| Claude Reviewer (fresh Session) | 獨立檢查 correctness、regression、scope、test coverage、edge cases、concurrency 等，提出具體 findings | 唯讀：不得直接改 source、test、plan 或其他檔案；不得直接批准部署 |

Reviewer 可使用安全的唯讀檢查；需要執行會產生檔案的測試時，由 Executor 執行，或另建隔離的測試環境並明確授權。Reviewer 的文字報告由 Orchestrator 寫入 `REVIEW.md`。

**Write ownership：** 同一時間只有一個 Agent 持有同一工作目錄的寫入權；每次交接明確釋放及轉移。預設順序使用同一任務 branch/worktree。只有並行任務或需隔離 dirty working tree 時才使用獨立 Git worktree；在乾淨且隔離的 working tree 中執行，不覆蓋使用者既有變更。若無法安全隔離，標記 `BLOCKED`。

## 5. Task Dispatch Contract

Claude 在委派 Codex 前必須建立完整的 Task Packet。所有欄位缺一不可，確實不適用時寫 `N/A`：

```yaml
task_id: TASK-001
objective: "Implement the requested feature"
context_refs:
  - docs/agent/SPEC.md
  - docs/agent/ARCHITECTURE.md
  - docs/agent/PLAN.md
baseline_commit: "<git sha>"
branch: "<task branch>"
worktree: "<resolved path>"
allowed_paths: ["<relevant paths>"]
protected_paths: ["<paths that must not change>"]
constraints: ["<runtime, compatibility, safety, performance>"]
implementation_steps: ["<step 1>", "<step 2>"]
acceptance_criteria: ["<observable criterion>"]
validation_commands: ["<project-specific test command>"]
expected_artifacts: ["diff", "test evidence", "handoff report"]
stop_conditions: ["out-of-scope change", "unsafe operation", "unresolved blocker"]
```

Codex 應回傳：`task_id`、`baseline_commit`、`result_ref`（commit SHA 或可驗證的未提交 diff）、`changed_files`、`implementation_summary`、`validation_results`、`known_issues`、`plan_deviations`、`ready_for_review`。不允許只有「已完成」的敘述而沒有實際證據。

## 6. Execution Runbook — Mode A

| Step / State | Owner | 必須執行 | Exit condition |
|---|---|---|---|
| 1. `PLAN` | Claude | 讀取 Context、探索 Repository、定義 scope、拆解 task、驗收及風險 | Plan 可實作、可驗證，必要批准已取得 |
| 2. `READY` | Claude | 記錄 baseline、Task Packet、write owner，透過現有介面委派 Codex | Codex 已收到明確任務與路徑 |
| 3. `IMPLEMENT` | Codex | 最小且完整的程式變更；維持 API、版本相容與既有規則 | 實作完成或 blocker 已回報 |
| 4. `TEST` | Codex | 執行指定 build、unit/integration tests、必要 benchmark，更新 Validation | 必要測試通過才進 Review；未通過先修復或標記 Blocked |
| 5. `REVIEW` | Claude Reviewer | 新 Session 唯讀檢查需求、baseline diff、測試與相關 source | 回傳結構化 findings 或 PASS |
| 6. `FIX` | Codex | 依 Orchestrator 接受的 findings 修正、重跑必要測試 | 以新 diff 及證據重新進 Review |
| 7. `READY_FOR_MERGE` | Claude | 核對 Quality Gate、同步所有必要 Context、彙整結果 | 人工可確認完整交付；非自動 merge/deploy |
| 8. `COMPLETED` / `BLOCKED` | Claude | Human 批准並完成所需合併，或記錄 blocker、所需決策 | 結果或 blocker 可由下一 Session 接續 |

### Iteration & escalation policy

- Mode A 不強制額外的 cross-model Plan Review；若規劃涉及高風險架構、真機或重大介面變更，先取得 Human 批准，必要時升級為額外的設計審核流程。
- 預設一次初始 Code Review，最多兩次 Review → Fix → Test → Re-review 修正迴圈。`review_round` 與 `fix_round` 分別記錄；相同 blocker 持續存在、無法驗證或超出 scope 時停止，交由 Human 決策。
- Executor 不可自行派遣 Reviewer；所有委派及狀態轉移由 Orchestrator 管理。禁止 Agent-to-Agent 無限制遞迴。
- 簡單任務可由單一 Agent 完成，但不可跳過適用的安全及驗收條件；應在 STATUS 記錄採用簡化模式的原因。

## 7. Independent Code Review Protocol

Reviewer 預設不讀 Executor 的完整推理或自我評價。以已批准規格、baseline-to-result diff、相關原始碼、實際測試證據為主要輸入，檢查：

- Functional correctness、需求符合度、edge cases、錯誤處理。
- Regression、API/ABI compatibility、資源釋放、concurrency、security。
- 測試是否真正驗證 Acceptance Criteria，是否有因修改測試而掩蓋問題。
- 不必要的重構、依賴或 scope creep；不因個人 coding style 阻擋交付。

每個 Finding 格式：

```yaml
finding_id: R-001
severity: P1  # P0 critical; P1 major; P2 minor; P3 suggestion
confidence: confirmed  # confirmed / suspected
location: "src/example.cpp:42"
evidence: "<code path, failing case or test evidence>"
impact: "<observable failure or risk>"
suggested_fix: "<minimal remediation>"
validation: "<how to verify the fix>"
```

Review verdict：`PASS` / `CHANGES_REQUESTED` / `BLOCKED`。P0/P1 不得帶著未解決問題通過 Quality Gate；P2/P3 可由 Orchestrator 評估、記錄理由後納入 backlog。重大但未驗證的疑慮須標記 `suspected`，安排適當測試或升級 Human，不當作既成事實。

## 8. Validation & Quality Gate

`READY_FOR_MERGE` 必須同時滿足：

- 所有已批准 Acceptance Criteria 都有對應可查證的結果。
- 必要 build、unit tests、integration tests 或 benchmark 通過；測試未執行必須明列原因，必要測試未執行不得宣告通過。
- Review 無未解決 P0/P1，其他 findings 已處置或記錄。
- Git diff 無無關變更、未批准依賴、secrets、意外刪除或測試規避。
- `STATUS.md`、`VALIDATION.md`、`REVIEW.md` 及受影響 Context 已更新；提供 baseline 與結果可追溯性。
- 真機操作、production deployment、push、merge 及破壞性命令不得因測試通過而自動取得授權。

### Robotics / ROS2 / Isaac Lab 適用的額外驗證

依任務選擇必要指標，不要求每次執行昂貴完整實驗：

| Domain | Potential validation |
|---|---|
| ROS2 C++/Python | Build、unit/integration tests、topic/service/action interface、QoS、callback latency、thread safety |
| Motion Control | Joint limits、tracking error、control frequency/jitter、stability、collision/safety limits |
| Isaac Lab / Simulation | 固定 seeds、environment reset、observation/action dimensions、success/collision rates、相容版本 |
| VLA / WAM / RL | Dataset schema、action/state alignment、checkpoint compatibility、success rate、inference latency、GPU VRAM；必要時多 seed 統計 |

先使用離線測試、mock、simulation 或小型 smoke test。將高成本訓練、大規模 benchmark 及實體機器人動作設為需明確授權的 validation stage。禁止 Agent 以主觀判斷取代尚未執行的測試。

## 9. Automation & Recovery

### 9.1 可重用入口

建構 `RUNBOOK.md` / Skill 時至少提供以下邏輯操作（名稱為工作流介面，不是假定存在的 CLI commands）：

| Operation | Behavior |
|---|---|
| `init` | 建立／整合 Context、偵測現有工具與驗證指令；可重複執行且不覆寫專案資料 |
| `plan` | Claude 產生 Task Packet、更新 Plan/Status |
| `dispatch` | 驗證 scope、branch、write ownership 後委派 Codex |
| `review` | 收集指定 baseline diff 及 test evidence，啟動獨立唯讀 Claude Session |
| `sync-context` | Orchestrator 更新已批准決策、Review、Status 與 Context 索引 |
| `resume` | 讀取 STATUS、Git 狀態及既有 artifacts，從上次有效狀態恢復，不盲目重跑 |

實際呼叫語法須由 Builder 依已安裝的 Claude Code / Codex 整合機制決定並記錄於 RUNBOOK。優先使用現有官方工具或已驗證的 delegation；不要求新增 MCP server、daemon 或長駐 Agent。若需要自動控制狀態與 delegation，可選擇輕量 wrapper，必須有 fail-closed 的權限、回傳碼及有限重試；若無 wrapper，Markdown 規則屬於流程約定，不是強制安全機制。

### 9.2 STATUS 最小資料模型

```yaml
active_task: TASK-001
state: PLAN
orchestrator: claude
write_owner: claude  # claude / codex / none
baseline_commit: "<git sha>"
result_ref: null
branch: "<branch>"
worktree: "<path>"
review_round: 0
fix_round: 0
last_validation: null
next_action: "Prepare Task Packet"
blockers: []
updated_at: "<ISO 8601 timestamp>"
```

如 Agent 退出、額度耗盡或 Session 中斷，將 task 標記為 `BLOCKED`（並保留中斷前的狀態），保存目前 diff 及驗證證據；接續時確認 Git baseline、working tree、未提交變更、原 write owner 是否仍在執行，再恢復任務。不可在舊 worker 未停止時啟動另一個 writer。

## 10. Builder Acceptance Tests / 建構驗收

在建構完成後執行以下驗收，不以修改正式產品程式作為測試必要條件：

| ID | 驗收項目 | Pass criteria |
|---|---|---|
| A1 | Context initialization | 必要文件／等效索引存在，既有規則及未提交變更未被破壞 |
| A2 | Cross-agent loading | Claude 與 Codex 均能讀取共用規則，正確識別 Task ID 及驗收條件 |
| A3 | Delegation smoke test | Claude 能將一個限定範圍的低風險測試任務委派給 Codex，取得實際結果及 test evidence |
| A4 | Independent review | Claude 獨立 Session 可根據 diff 與測試回傳結構化 Review，且未修改實作 |
| A5 | Context sync & resume | 新 Session 能由 STATUS 與 Git 證據辨識狀態、next action 與 blocker |
| A6 | Iteration & ownership | 兩輪修正上限、禁止遞迴及 single writer 規則已記錄；若有自動化控制器，實際測試其拒絕行為 |
| A7 | Safe initialization | 重跑 init 不破壞文件或重複插入規則，不觸發部署、真機或破壞性操作 |

A3/A4 建議在臨時測試 Repository 或隔離 worktree 中完成，使用簡單可驗證的 fixture，例如讓 Codex 修正一個帶有 failing unit test 的小型 Python function，再由 Claude 審核。若授權、額度、CLI 或環境不足，標記 `NOT RUN` / `BLOCKED`，不得以模擬輸出宣告端到端驗收通過。

## 11. Required Builder Deliverables

建構結束時輸出：

1. 實際新增、修改及沿用的文件與 Skill 路徑。
2. 兩個 Agent 的共用規則載入與 delegation 方式、實際可使用的命令或手動替代流程。
3. 實際驗收結果（PASS / FAIL / NOT RUN / BLOCKED）與證據位置。
4. 任何偏離本規格之處、未解決 blocker、權限及尚未強制執行的規則。
5. 一份可直接啟動新任務及 resume 舊任務的 Prompt；若需 Human 設定或批准，清楚列出最小必要步驟。

## 12. Daily Usage / 建構完成後的啟動 Prompt

### New task — 交給 Claude Code

```text
Use the repository's Dual-Agent Mode A workflow.
Read AGENTS.md and the shared Project Context; inspect the current Git state.
Act as the Orchestrator: plan the following task, define measurable acceptance
criteria, and delegate scoped implementation and testing to Codex using the
verified integration. After Codex returns evidence, run a fresh-context,
read-only Claude review. Allow at most two review/fix cycles. Sync the shared
context and stop at READY_FOR_MERGE or BLOCKED. Do not merge, deploy or operate
physical hardware without explicit approval.

Task: <describe the requirement here>
Constraints: <version, scope, budget, safety or performance constraints>
```

### Resume — 中斷或切換 Session

```text
Resume the active task using the repository's Dual-Agent Mode A runbook.
Read AGENTS.md, STATUS.md, the active PLAN, relevant decisions, and Git state.
Verify baseline, current diff, writer ownership, and prior validation evidence.
Continue from the last valid state without duplicating completed work.
If the recorded state conflicts with the actual repository, stop and report it.
```

---

**Builder note:** 本規格預設以 `docs/agent/` 集中 Context、Claude 作為固定預設 Orchestrator、最多兩次 review/fix 迴圈，並優先採取 Repository-local、低依賴的實作。這些是可調整的工程預設，非兩個模型能力的永久排名。實際 CLI、Skill 格式與自動化權限必須在目標機器上驗證。