# Task Packet — TASK-013

Written by the Orchestrator (Claude). Every field is required; write `["N/A"]` only where a field truly does
not apply (never for `allowed_paths`, `acceptance_criteria`, `validation_commands`, `stop_conditions`).
`task_id`, `baseline_commit`, `branch` and `worktree` were filled by `new-task`; do not change them.
The controller parses the first `yaml` block below: keep to plain scalars and lists of quoted strings, and
replace every `<FILL ...>` placeholder. Check it with `dual_agent.py check-packet TASK-013`.

```yaml
task_id: "TASK-013"
objective: "Skill Studio: S0 demo annotation (AI draft, timeline editing, measurable end conditions checked on collected episodes) and simulator values beside card and real-robot values"
context_refs:
  - "APPROVED DESIGN, read-only: agents/shared/skillkit/studio/design/DESIGN.md section 11.5, and agents/shared/skillkit/studio/design/mockup_v3.src.html from the comment 'S0 step 1: demo annotation' to 'comment drawer', plus the CSS block 'S0 demo annotation and measured values'. Read only those. The mockup's texts, steps and simulator numbers are examples, never a data source"
  - "Reference computation, read-only: agents/shared/skillkit/studio/design/build_mockup_v3.py, block 'S0 demo annotation': boundary events, five metrics and their results on the 303 episodes. Reimplement it in the adapter and get the same numbers"
  - "Code to extend, not to replace: agents/shared/skillkit/studio/studio/{adapter,model,service,proposals,prompt,mcp_server,yamledit,http_app}.py, studio/adapters/{packing,packing_setup,toybench}.py (read_scene, compare_range, dr_rows, episode_summary, catalogue and media of episodes), web/{app,analysis,i18n,icons}.js (app.js: setupSwitch, intake, episodeViewer for video sync), web/style.css, tests/{support,test_setup,test_web,test_episodes}.py"
  - "Card rules: agents/shared/skillkit/tools/skillkit.py SRC, CONTACT, check(), document_shapes(), readiness(). Card: agents/shared/skillkit/examples/packing_m2_pouch/task_card.yaml phases[], task.objects[], demo.sources[], dr"
  - "Collected episodes, MAIN checkout only (gitignored, read-only): /home/asus/Gits/IsaacLab-GR00T/agents/openarm-agentbot/var/runs/packing/m4_collect/collect/run/episodes/0_<seed>.{json,npz}: 303 files, all success. json: success, dataset.episode_index, graph_run.events[] {node, step, _diag}. npz at 30 steps per s: joint_pos [T,26] (7:14 right arm, 20 right index closure), pouch_pose, plate_pose, hand_body_pos, hand_body_quat (xyzw), hand_body_names. No contact or force record. Head and wrist videos: the LeRobot dataset that the Episodes page already serves"
  - "Object files, MAIN checkout only (separate repository, read-only): /home/asus/Gits/IsaacLab-GR00T/engines/sim/IsaacLab/local_models/soft_objects/*.usd; the scene config packing_scene_0_env_cfg.py (class ObjectTableSceneCfg, function _pouch, PLATE_* constants, kinematic tray) and playground_openarm/assets/openarm_with_hand.py (effort_limit_sim of the hand joints)"
baseline_commit: "a22f68a7ae9eaa09d64cb2d9f12852d29824eba2"
branch: "task/task-013"
worktree: "/home/asus/Gits/IsaacLab-GR00T.worktrees/TASK-013"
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
  - "Goal (Human, 2026-12-22): get the task description right at the very first step. Sub-tasks must be explicit and checkable; the user corrects phases by dragging bars, adds anchors and writes in plain words what each phase does; the AI only prepares the draft. Physical quantities come from the simulator instead of being typed."
  - "Demo source (Human, 2026-12-23): use the 303 collected successful simulated episodes. The page labels the demo 'simulation'."
  - "Generic core: adapter, model, service, http_app, mcp_server, prompt and all of web/ stay free of robot, task and project names (test_isolation.py unchanged and passing). Signals, events, metrics, keywords and file layouts live in the adapter."
  - "Honesty: every number is computed from a file at request time, with its source file named. A metric is measured at a signal event in each episode; the page names that event, and says that moving a bar changes the demo's boundary, not where other episodes are measured. Successful episodes show a limit that is too strict, not one that is too loose; the page says so. A claim in the text that no metric covers is named, never silently dropped."
  - "The draft without an AI provider is rule based and is labelled 'drafted from signals'. Only text that a model wrote is labelled 'AI'. Never pretend a model ran."
  - "Confirmation belongs to the human: only the HTTP route used by the page can confirm a phase. The MCP tools and the prompt provider can only suggest, and a suggestion clears the confirmation of that phase."
  - "The task card changes only through one proposal that the user applies in the existing Proposals page. The annotation is stored in the state directory, never in the repository."
  - "A simulator value never fills a real-robot field. A joint effort limit is a solver setting and is not called grip force. Real-robot values that are missing are shown as 'to measure' and do not block simulation stages."
  - "Python configs are read with ast only, never imported or executed. USD files are read by a small helper script in a separate process whose interpreter comes from the adapter config (packing.usd.command, a list, plus packing.usd.env); without it, or on failure or timeout, the row says 'could not read' with file and reason, and the page still works. Cache by (path, size, mtime). No new dependency in env_isaaclab."
  - "Behaviour of gate, tiles, inline answers, proposals, jump control, drawings, comments and S1-S8 stays, except for the S1 lock described in the steps. Malformed or unknown input gives 4xx with file and field first, never a bare 500; NaN and infinity never reach JSON or the card."
  - "Vanilla ES modules; no CDN; no http(s) URL in web/ except the SVG namespace; text through textContent, never innerHTML. All interface strings in en and zh. Do not commit. Tests run in-process on synthetic fixtures; optional real-data tests skip when STUDIO_REAL_ROOT is unset."
implementation_steps:
  - "Adapter contract (adapter.py, model.py): annotation_source(task_id, episode_id=None) returns the demo (episode id, selectable episodes, fps, frames, media ids of the existing episode media route), signals (id, label, unit, values), drafted phases and steps (id, label, text, effector, action, object, end frame, event sentence), drafted anchors, metrics (id, label, unit, op le or ge, default limit, phase id, event sentence, one value per episode, episode ids), claims the text may contain that no metric covers (keywords, reason), objects and effectors the user can choose, sources, missing files. Default: not supported. Validate shapes and finiteness in one place, as the analysis blocks are."
  - "Packing adapter, new module studio/adapters/packing_annotation.py: events and the five metrics as in the reference computation, on every success episode of the configured prefix, cached on (name, size, mtime). An episode without a detectable event is reported as 'not measurable' for that metric and counts as not holding; it is not dropped. Phase and step ids come from the card. Labels en and zh. The demo defaults to the first successful episode by seed."
  - "Rule based reading of the user's text, generic core plus adapter keywords (new module studio/annotation.py): vague words en and zh (for example nicely, properly, carefully, good; 放好, 好好, 小心, 適當, 正確) hold the phase until a metric is chosen, offering the adapter's metrics for that phase; keywords pick a metric; numbers with a unit in the text set its limit (unit must be compatible; mm, cm and m are converted); uncovered claims are listed. Return the reasons in data so the page translates them."
  - "Annotation store in the state directory: one versioned JSON document per task, written atomically under a lock. Fields: episode, phases (id, label, text, steps, condition {metric, op, limit}, confirmed, author of the draft), anchors (frame, name), draft boundaries, written proposal id. Routes: GET /api/tasks/{tid}/annotation (draft or stored, with metrics and hold results), PUT the whole edited annotation with the version it was based on (409 when stale), POST .../annotation/redraft {phase or null}, POST .../annotation/phases/{pid}/confirm, POST .../annotation/propose, and POST .../annotation/suggest which runs the configured prompt provider, or gives 409 naming prompt.command when none is configured. The server validates boundaries (strictly increasing, inside the episode, steps inside their phase, unique ids) and recomputes holds; it never trusts results from the browser. Any change to a phase's boundary, text, steps or condition clears its confirmation on the server; boundaries shared by two phases clear both. Changing the demo episode asks first in the page and starts a new draft."
  - "Confirming needs: no unresolved vague word, a metric with a finite limit, at least one step with effector, action and object. Failing episodes and uncovered claims are warnings the user may accept; both are written into the card evidence."
  - "Edits supported on the server and in the page: move a boundary; split a step; split a phase at the playhead (the new phase copies contact, required_obs, timeout_s, failure_modes and recovery from its source with src suggested, conf low where the field carries a source); merge a step or a phase with the next one; rename a phase; add, move, rename and delete an anchor; undo and redo in the page."
  - "Propose: when all phases are confirmed, build one proposal for the task card: per phase intent, steps (ids <phase>.<step>, end from the step), start and end from the demo events, post from the condition as readable text with limit and unit, src measured or human as fits SRC, ev naming the demo episode, time and 'held in N of M episodes' and any uncovered claim; demo.sources pointing to the simulated episode's video files with sha256 null. Fields the annotation does not know stay byte-identical, comments outside the replaced fields too; when the phase list itself changes, phases is replaced as a whole. Keep the result readable block YAML where phases are replaced, not one long JSON line. The proposed card must pass the existing checker with no errors."
  - "S1 lock: for an adapter that supports annotation and has a demo, S0 counts as passed only when the annotation is confirmed and its proposal has been applied with no later annotation change; until then the S0 summary says what is missing and generating the S1 document gives 409 with that reason. An S1 file that already exists stays readable. Adapters without annotation, or without demo episodes on disk, behave as today."
  - "MCP: tools get_annotation(task_id) and suggest_annotation(task_id, base_version, phase_id, text, steps, metric, limit) marked author ai, validated like a user edit, never confirming. The prompt provider gets the user's text, the metric catalogue and these tools. Keep the existing propose_* tools and comments unchanged."
  - "Simulator values: adapter method physical_values(task_id) and route GET .../values return groups of rows: label, card text with field path or 'not filled', simulator value with unit, note and source file, real-robot value or null with how to measure it, state differs | same | empty | compare_by_hand | could_not_read. Packing rows: pouch size, mass (density x tet mesh volume) and start region; tray size, mass (kinematic: contact cannot move it) and position range; hand joint effort limit. Read every value from files; find the USD name through the scene config with ast. A drawing to scale of tray and pouch, simulator outline and card outline, from the same rows (reuse the drawing block)."
  - "Accepting values: POST .../values/propose with row ids and optional real values makes one card proposal. Simulator values go to the row's card field with src script, conf high and ev naming the file; a typed real value goes to a separate field <name>_real with src measured and ev from the user, is a finite number with unit, and is written only when typed. Accepting the tray position range removes the tray from dr.not_randomized and adds a dr item. A row without a card field (hand effort limit) is shown only. The checker passes on the result."
  - "USD helper: studio/adapters/usd_values.py, run as a file by the configured interpreter, imports pxr only inside, prints JSON (extent, tet volume, density, mass if authored, metres per unit applied). The parent validates the JSON. Give the config.example.yaml entry commented out."
  - "web: S0 gets four tabs in this order: Annotate the demo (confirmed count), Objects and environment (count that differs), Drawings, Fill in. S1 keeps two. New module web/annotate.js for the first two tabs, following the mockup: real video elements of the head and wrist cameras synchronised with the playhead (reuse the episode viewer's approach), frame step, play and pause, split, merge, add anchor, undo; timeline with phase and step bars, draggable handles with pointer and arrow keys (role slider, labelled), dashed marker at the drafted position, anchors, signal strips; editor with text, steps (effector, action and object editable), condition with metric choice and limit, live hold count while typing, failing episodes as links that open the Episodes page at that episode, warnings for vague words and uncovered claims; table of all conditions with the value distribution. Save automatically after an edit with a visible saved or failed state; on 409 say that the annotation changed elsewhere and offer to reload; never lose typed text because of a re-render."
  - "Layout rules learned from TASK-010 to 012 and the mockup, check them before handing off: a new css class must not collide with an existing one (.gate, .tag, .status, .item, .cams, .q, .hd, .now, .ph); no label overlaps a line or another label, including two anchors close together and very short phases; no sideways scrolling at 1100 and 1440 px, also with the comment drawer open; below 1150 px the editor goes under the video; no raw ids, enum words, None or JSON as main text; axis labels never cut; text at least 12 px."
  - "Toybench: a small deterministic annotation source and value rows, so that the generic page is tested without the packing data."
  - "Docs: ADAPTERS.md (both contracts), README (how to annotate, what the AI may do, how to configure prompt.command and packing.usd), config.example.yaml."
  - "Tests: events and metrics on synthetic npz against values computed in the test, including a missing event; vague, keyword, unit and uncovered-claim cases in en and zh; every server side validation and confirmation rule; stale version; MCP cannot confirm; split and merge of phases and steps; the proposed card passes the checker and leaves other fields and comments unchanged, with and without a changed phase list; the S1 lock before and after applying, after a later change, and for adapters without annotation; value states, USD helper missing, failing, timing out and returning bad JSON; simulator value never in a real field; page logic in the style of test_web.py (drag, keyboard, undo, tabs, 409, no loss of text); i18n parity. Real-data test (STUDIO_REAL_ROOT): 303 episodes, carry clearance at 40 mm holds in 300 with 30028, 30198 and 30252 failing, the other four default conditions hold in 303."
acceptance_criteria:
  - "All studio tests pass, at least 253 plus the new ones; test_isolation.py unchanged."
  - "With STUDIO_REAL_ROOT set to the main checkout the real-data test passes with the counts above."
  - "Text such as 'put it down nicely' or '把袋子放好' cannot be confirmed until a measurable condition is chosen, on the server as well as in the page."
  - "No path other than the page's confirm route sets confirmed; a changed boundary, text, step or limit clears it; tests cover both."
  - "Writing the card yields one pending proposal, nothing else in the repository changes, and the proposed card passes the existing checker with no errors."
  - "S1 generation is refused until the annotation is confirmed and applied, only for adapters with annotation and a demo on disk."
  - "Values tab shows card, simulator and real-robot values apart, each simulator value with its source file; without a USD interpreter the affected rows say why and everything else works."
  - "Phase and step boundaries can be moved by pointer and by keyboard, split, merged and undone; anchors can be added, renamed and deleted."
  - "Files outside allowed_paths are byte-identical to the baseline."
validation_commands:
  - "cd agents/shared/skillkit/studio && /home/asus/miniforge3/envs/env_isaaclab/bin/python -m unittest discover -s tests -v"
  - "cd agents/shared/skillkit/studio && for f in $(find web -name '*.js'); do node --check $f || exit 1; done"
  - "cd agents/shared/skillkit/studio && STUDIO_REAL_ROOT=/home/asus/Gits/IsaacLab-GR00T /home/asus/miniforge3/envs/env_isaaclab/bin/python -m unittest discover -s tests -p 'test_annotation*.py' -v"
  - "! grep -rEn 'https?://' agents/shared/skillkit/studio/web | grep -v 'http://www.w3.org/2000/svg'"
  - "git diff --quiet a22f68a7ae9eaa09d64cb2d9f12852d29824eba2 -- agents/shared/commons agents/shared/skillkit/tools agents/shared/skillkit/examples agents/openarm-agentbot agents/shared/skillkit/studio/design agents/shared/skillkit/studio/tests/test_isolation.py workspace.yaml paths.env"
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
- Approvals: Human in chat 2026-12-23: '先用已收集的 303 個模擬成功', '核准這份設計並開 TASK-013'.
- Risk: low to medium. Writes only to the state directory and through proposals; adds an S1 lock; no simulator, GPU, registry or hardware change.
- Orchestrator decisions: annotation outside the repository; one proposal to the card; USD read by an external interpreter because env_isaaclab has no pxr.
