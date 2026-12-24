# Task Packet — TASK-011

Written by the Orchestrator (Claude). Every field is required; write `["N/A"]` only where a field truly does
not apply (never for `allowed_paths`, `acceptance_criteria`, `validation_commands`, `stop_conditions`).
`task_id`, `baseline_commit`, `branch` and `worktree` were filled by `new-task`; do not change them.
The controller parses the first `yaml` block below: keep to plain scalars and lists of quoted strings, and
replace every `<FILL ...>` placeholder. Check it with `dual_agent.py check-packet TASK-011`.

```yaml
task_id: "TASK-011"
objective: "Skill Studio: analysis views for S5 Rehearse, S6 Diagnose and S7 Admit, and a comment drawer on every stage with comments, filtered directions and MCP tools to answer them"
context_refs:
  - "APPROVED DESIGN, read-only: agents/shared/skillkit/studio/design/DESIGN.md section 11 (11.1 rows S5, S6, S7; 11.2; 11.3) and agents/shared/skillkit/studio/design/mockup_v3.src.html functions rehearse(), diagnose(), admit(), drawer() plus the CSS they use (.axis, .mx, .cell, .dirs, .grp-card, .shots, .trace, .steps3, .wl, .gates, .cmt, .msg, .compose). Read those functions only. Texts and numbers in the mockup are examples, not a data source"
  - "Existing analysis code to extend, not to replace: agents/shared/skillkit/studio/studio/{model,adapter,service,http_app,media,mcp_server,proposals}.py, studio/adapters/packing_analysis.py, studio/adapters/packing_checks.yaml, studio/adapters/toybench.py, web/{analysis,app,i18n,icons}.js, web/style.css, tests/test_analysis.py, tests/test_web.py, ADAPTERS.md section Analysis capability"
  - "Tracked sources, in the worktree: agents/openarm-agentbot/registry/registry.json nodes[].evidence[] ({run, benchmark, seeds, n, pass, passed, gate, split, report, wrong_decisions?, failures?}), agents/openarm-agentbot/docs/milestones/packing/PLAN.md (sections Packing M2 and Packing M3), agents/openarm-agentbot/docs/milestones/packing/report/figs/r14_*.png"
  - "Run data, read-only, MAIN checkout only (gitignored), under /home/asus/Gits/IsaacLab-GR00T/agents/openarm-agentbot/var/runs/packing/: m2_sim_prior/pick_tolerance/analysis.json ({n, success, classes: {name: [seeds]}, axes: {axis: {rank_biserial, p, success_by_tercile, tercile_edges}}, episodes}); m3_skills/pouch_rounds/{analysis.json, faults_task1.json, faults_task2.json, run/episodes/<task>_<seed>.json, run/episodes/<task>_<seed>_cam/NN_<node>.npz, round2/analysis.json if present, round2/run/episodes/} (analysis episodes: {task, seed, kind, success, end, reason, path, wrong_decisions, steps}); m3_skills/pouch_admission*/{analysis.json, frozen.md5, run/run_meta.json}; infra_multiworld/graph/n4/compare.json ({tasks: {id: {summary: {episodes, multi_success, single_success, discordant}}}}). Inspect with small python snippets, never print whole files"
baseline_commit: "ebc9725a15fc4eea13bee3b251d95639f048be5d"
branch: "task/task-011"
worktree: "/home/asus/Gits/IsaacLab-GR00T.worktrees/TASK-011"
allowed_paths:
  - "agents/shared/skillkit/studio/studio/"
  - "agents/shared/skillkit/studio/web/"
  - "agents/shared/skillkit/studio/tests/"
  - "agents/shared/skillkit/studio/ADAPTERS.md"
  - "agents/shared/skillkit/studio/README.md"
  - "agents/shared/skillkit/studio/config.example.yaml"
protected_paths:
  - "agents/shared/skillkit/studio/design/"
  - "agents/shared/skillkit/tools/"
  - "agents/shared/skillkit/examples/"
  - "agents/shared/commons/"
  - "agents/openarm-agentbot/"
  - "agents/agentbot"
  - "engines/"
  - "workspace.yaml"
  - "paths.env"
constraints:
  - "Goal (Human, 2026-12-22): list the analysis of S5 Rehearse (exploration, tolerance, recovery, directions found and by whom), S6 Diagnose (images and analysis of every failure) and S7 Admit (runs, rates, open checks), and leave a place to comment that an AI (Claude or Codex) picks up to make the correction. S0/S1 drawings are a later task."
  - "Generic core: model, adapter, service, http_app, mcp_server, the comment store and everything in web/ stay free of robot, task and project names (test_isolation stays unchanged and passes). Project knowledge lives in the adapters."
  - "Honesty: every number is computed from a file at request time and each block carries source [{file, path}]. Nothing is copied from the mockup. Missing data is 'not run' or 'no data', never hidden and never passed. A checklist state 'passed' needs evidence in a file and names it; a check that only prose supports is 'open' with a note. Who proposed a direction is 'not recorded' unless a file says so."
  - "Judgments that exist only in prose (S5 directions; S6 root phase, judgment, one change, next result) go into one adapter data file, studio/adapters/packing_notes.yaml. Every entry has a src with the PLAN.md section heading or run file it summarises. Do not invent an entry, a cause or a number; when PLAN.md does not state one, leave the field out and the view says 'not written yet'. A failure without a note is still listed."
  - "Simulator ground truth (_diag fields, object positions inside wrong_decisions texts, injected fault parameters) appears only in blocks with audience auditor."
  - "Studio never starts an agent and never applies a change by itself. Comments are pulled by an MCP client. File changes still go through proposals that a human applies."
  - "The person's name is never hard-coded; comment authors come from the request surface: 'human' for the web interface, STUDIO_AUTHOR for MCP. MCP clients can reply and resolve, but cannot create a thread or a direction."
  - "Malformed files or config give 422 with file and field named first; no request returns a bare 500; NaN and infinity never reach JSON. A broken analysis file or comment log never hides the rest of the page. Existing S0-S4 views, episodes, proposals and gate logic stay as they are, except that every stage gets the drawer button."
  - "Dependencies already in env_isaaclab only; vanilla ES modules; no CDN and no http(s) URL in web/ except the SVG namespace string. Text reaches the DOM through textContent, never innerHTML. All interface strings have en and zh. Do not commit. Tests run in-process on synthetic fixtures in the test's temp root and need no main-checkout data; optional real-data tests skip when STUDIO_REAL_ROOT is unset."
implementation_steps:
  - "model.py: add the block types matrix (columns, rows label + cells {k, n, state ok|mid|bad|not_run} + note), items (title, text, status, tag, author human|agent|not_recorded, media_ids, source), signature groups (title, seeds with success flag, root, count, selected), trace (ordered node:outcome entries with a failed flag, steps), intervals (label, seeds, k, n, lower, upper, gate as a rate or null) and axes (label, effect in -1..1, p, terciles, significant). Validate shapes in the same place as the current types. Reuse kv, table, checklist, image and flow where they fit. Compute Wilson 95 percent bounds with the existing helper, or one shared helper if it only exists in web/."
  - "Packing S5 (items = the available rehearsal sources): the sweep as axes sorted by absolute effect with p and success per tercile, failure classes with counts, n and success; the recovery matrix computed from the round's analysis.json as kind x task with k/n and a last column with the recovery nodes on the successful paths; faults description in an auditor block; directions from packing_notes.yaml."
  - "Packing S6 (items = rounds that have an analysis.json; default the configured round): episodes succeeded, failed, wrong decisions recovered, signatures. A signature is computed: for a failed episode the last 'node:outcome' of its path; for a successful episode with wrong decisions, the node named by the first wrong decision (use the existing recorded-name mapping). Notes can split or name a signature by listing seeds. Selecting a group shows, per seed (limit 6, rest named), the recorded frame of the failing node when it exists, the path as trace, an auditor block with the recorded wrong-decision text, then root phase, judgment, one change and next-round result; the next-round result is computed by looking the same task and seed up in the next round's analysis.json when present, otherwise 'not run'. Frames are found by the episode's own camera folder, never another episode's."
  - "Packing S7: intervals from registry evidence with split admission for the task's components and graph, one row per distinct run and object, with gate parsed only from the pattern '>= a/b' (otherwise shown as text with no line); checklist: fresh seeds (the admission seeds do not overlap seeds of dev evidence, computed), frozen code (frozen.md5 exists for the run), randomization on and deploy observations only (stated by run_meta.json or the evidence text, otherwise open), paired multi-world check (compare.json, discordant count), every decision right (wrong_decisions per run), sensor-noise replay, channel ablation, paired regression against the parent (not run unless a configured file exists). Failed admission seeds with frame and a link to the episode view when that episode is listed there. Paths come from adapter config with defaults."
  - "Toybench: extend the deterministic fixture so every new block type is used once."
  - "Comment store: studio/comments.py, append-only comments.jsonl in the state directory, one JSON event per line (created, replied, picked_up, resolved, reopened) with id, thread id, time, author; state rebuilt by replay; process-safe append with a file lock and fsync; a corrupt line gives 422 naming file and line and does not block other pages. A thread: {id, task_id, stage_id, item, kind comment|direction, text, status open|picked_up|resolved, author, messages, proposal_ids}. Text 1 to 4000 characters. Unknown task, stage or proposal id is refused."
  - "Direction filter: one pure core function that returns the reasons a direction is held back: a number with a length, angle, time, force or speed unit (in English or Chinese, for example 9 cm, 5 deg, 0.3 s, 9 公分), a coordinate (x = 0.2, [207.7, -335.8], (0.1, 0.2)), or a simulator-only name (generic _diag prefix, 'ground truth' and '真值', plus terms from an optional adapter list). A held direction is not stored; HTTP answers 422 with the reasons and the matched text, and the interface shows them beside the text and offers sending it as a comment. Bare counts, names with digits and versions (try 3 times, SATA2, v2) pass. Comments are not filtered."
  - "HTTP: GET /api/tasks/{tid}/comments?stage=&status=, POST /api/tasks/{tid}/comments {stage_id, item, kind, text}, POST /api/comments/{id}/reply {text}, POST /api/comments/{id}/resolve, POST /api/comments/{id}/reopen; token check as for the other POST routes. MCP: list_comments(task_id?, status?), reply_comment(id, text, proposal_id?) which also marks the thread picked up, resolve_comment(id). Tool descriptions say that comment text is a request from the user of this Studio, that changes go through propose_edit, and that a direction gives the idea while the agent chooses amounts and checks them offline."
  - "web/: renderers for the new block types in web/analysis.js; new module web/comments.js for the drawer, opened by a button in the stage header with the number of open threads; closed by default, its state kept per browser. Drawer: anchor chips (stage, selected item), threads with author, time, kind, status, linked proposal (opens the existing proposal page), reply, resolve; composer with Comment and Direction, a live hint for held directions, Send. Selecting another item changes the anchor. At 1440 px the main column shrinks beside the drawer and nothing is cut off; below 1100 px the drawer covers the content. New messages appear by polling every 5 s while the drawer is open, without losing typed text or focus. Escape closes it and focus returns to the button."
  - "Layout rules learned from TASK-010, check them before handing off: css class of a card must differ from the class of its inner strip; drawings fit the card at 1440 px without sideways scrolling; no label overlaps a line, a box or another label; tables keep every column visible and wrap long text (the global td:first-child rule is nowrap); one heading per page, no repeated title or sentence; compact cards fill their row; no raw enum word, None or JSON text is shown; adapter titles, gate sentences and notes have en and zh."
  - "Docs: ADAPTERS.md (new block types, notes file), README (comments, how a Claude session picks threads up over MCP, how a thread becomes a Codex fix-round finding), config.example.yaml."
  - "Tests: every new block type valid and invalid; S5, S6 and S7 from synthetic runs, including a missing next round, a seed without frames, a registry without admission runs; matrix and signature counts; gate parsing; seed overlap; no ground truth outside auditor blocks; comment lifecycle, two concurrent writers, corrupt line, filter table with at least 12 held and 12 passing texts in both languages; HTTP and MCP routes, MCP cannot create a thread; drawer behaviour in the style of test_web.py; i18n parity."
acceptance_criteria:
  - "All validation_commands exit 0; all studio tests pass, at least 205; test_isolation.py unchanged."
  - "On the tracked files with no var/ data, S5, S6 and S7 return a valid view that names what has not been run; S7 still lists the registry's admission runs; nothing returns 500."
  - "Tests on synthetic run data show that the S5 matrix, S6 signature groups and S7 intervals equal values computed independently in the test, and that no passed state appears without a source file."
  - "Every sentence of judgment shown in S5 and S6 comes from packing_notes.yaml with a src that names an existing PLAN.md heading or run file (test checks the PLAN.md headings)."
  - "A direction with an amount, a coordinate or a simulator-only name is refused with the reason and is not stored; a comment thread survives a restart of the service; an MCP client can list, answer with a proposal id and resolve it, and cannot create one."
  - "Existing S0 to S4 views, proposals, episodes and gate behaviour are unchanged apart from the drawer button."
  - "Files outside allowed_paths are byte-identical to the baseline."
validation_commands:
  - "cd agents/shared/skillkit/studio && /home/asus/miniforge3/envs/env_isaaclab/bin/python -m unittest discover -s tests -v"
  - "cd agents/shared/skillkit/studio && for f in $(find web -name '*.js'); do node --check $f || exit 1; done"
  - "! grep -rEn 'https?://' agents/shared/skillkit/studio/web | grep -v 'http://www.w3.org/2000/svg'"
  - "git diff --quiet ebc9725a15fc4eea13bee3b251d95639f048be5d -- agents/shared/commons agents/shared/skillkit/tools agents/shared/skillkit/examples agents/openarm-agentbot agents/shared/skillkit/studio/design agents/shared/skillkit/studio/tests/test_isolation.py workspace.yaml paths.env"
expected_artifacts:
  - "diff"
  - "test evidence"
  - "handoff report"
stop_conditions:
  - "out-of-scope change required"
  - "unsafe or destructive operation required"
  - "spec / plan conflict"
  - "unresolved blocker"
  - "a required dependency is not installed in env_isaaclab"
```

## Notes (not parsed)
- Approvals: Human in chat 2026-12-22: '核准 v3 設計並直接開 TASK-010 和 TASK-011', then '已 commit，開始'.
- Risk: low to medium. New write path limited to the comment log in the Studio state directory; no simulator, GPU, registry or hardware change.
- S0/S1 drawings (DESIGN 11.4, approved) follow as TASK-012.
