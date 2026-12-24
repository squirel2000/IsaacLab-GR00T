# Task Packet — TASK-008

Written by the Orchestrator (Claude). Every field is required; write `["N/A"]` only where a field truly does
not apply (never for `allowed_paths`, `acceptance_criteria`, `validation_commands`, `stop_conditions`).
`task_id`, `baseline_commit`, `branch` and `worktree` were filled by `new-task`; do not change them.
The controller parses the first `yaml` block below: keep to plain scalars and lists of quoted strings, and
replace every `<FILL ...>` placeholder. Check it with `dual_agent.py check-packet TASK-008`.

```yaml
task_id: "TASK-008"
objective: "Skill Studio viewer finish: browser-playable episode video (on-demand VP9 transcode with cache), the Orchestrator's visual findings on TASK-007, and the three deferred TASK-007 review findings"
context_refs:
  - "DESIGN (approved), read-only: agents/shared/skillkit/studio/design/DESIGN.md (sections 3, 5, 6, 8) and mockup agents/shared/skillkit/studio/design/mockup_v2.html (#episode, #intake), screenshots v2_3_episode_dark.png, v2_1_intake_dark.png in that folder"
  - "Studio as merged from TASK-007: agents/shared/skillkit/studio/ (studio/http_app.py media route, studio/adapters/packing.py episodes, web/app.js episode viewer and intake, web/style.css, tests/test_episodes.py)"
  - "Deferred TASK-007 findings: docs/agent/var/TASK-007/review-r2/reviewer-a1.json in the MAIN checkout /home/asus/Gits/IsaacLab-GR00T (R-001 parquet/npz shape checks, R-002 Episodes nav per task, R-003 phases tier)"
  - "Real data, read-only, MAIN checkout only (gitignored, absent in the worktree): /home/asus/Gits/IsaacLab-GR00T/agents/openarm-agentbot/var/runs/packing/m4_collect/collect/dataset/packing0_agentic_m4/videos/chunk-000/observation.images.head/episode_000000.mp4 is codec mpeg4 (MPEG-4 Part 2, yuv420p, 640x480, 30 fps): browsers cannot decode it. /usr/bin/ffmpeg has libvpx-vp9; 'ffmpeg -i in.mp4 -c:v libvpx-vp9 -deadline realtime -cpu-used 8 -row-mt 1 -b:v 1M -g 15 out.webm' takes about 1 s per file"
baseline_commit: "25b003b7110204f5b632b22473823a564e8cc1cc"
branch: "task/task-008"
worktree: "/home/asus/Gits/IsaacLab-GR00T.worktrees/TASK-008"
allowed_paths:
  - "agents/shared/skillkit/studio/README.md"
  - "agents/shared/skillkit/studio/ADAPTERS.md"
  - "agents/shared/skillkit/studio/config.example.yaml"
  - "agents/shared/skillkit/studio/studio/"
  - "agents/shared/skillkit/studio/web/"
  - "agents/shared/skillkit/studio/tests/"
protected_paths:
  - "agents/shared/skillkit/studio/design/"
  - "agents/shared/skillkit/tools/"
  - "agents/shared/skillkit/examples/"
  - "agents/shared/skillkit/templates/"
  - "agents/shared/commons/"
  - "agents/openarm-agentbot/"
  - "engines/"
  - "workspace.yaml"
  - "paths.env"
constraints:
  - "Goal (Human, 2026-12-21): the episode viewer must actually play the three cameras in sync with the strips and timeline on real Packing data, and the viewer and S0 screens must match DESIGN.md; finish everything found so far in this one task."
  - "Architecture unchanged (StudioService core, FastAPI + MCP front doors, specifics only in adapters/ and lifecycle.py, test_isolation unchanged). Error envelope unchanged: {error, file, path, status}; UI shows '<file> > <path>: <sentence> (<code>)'; malformed data is 422, never 500."
  - "Video: transcoding is generic core behaviour, not Packing-specific. The media route probes the codec (ffprobe) and serves the file as is when the browser can play it (h264, vp8, vp9, av1 in mp4/webm); otherwise it transcodes once to VP9 WebM with the command in context_refs (keyframe every 15 frames for scrubbing) into <state_dir>/media-cache/<sha1 of absolute path + size + mtime>.webm, writing to a temp file and renaming atomically, with one lock per key so concurrent Range requests wait for a single transcode. ffmpeg/ffprobe paths come from config (media.ffmpeg, media.ffprobe; default 'ffmpeg', 'ffprobe' on PATH). If they are missing, return 422-style envelope 'media > <camera>: cannot play codec <name>; install ffmpeg or configure media.ffmpeg (415)' with status 415. Range support (206/416) applies to the cached file. Tests use small stub ffprobe/ffmpeg scripts (no real ffmpeg, no network)."
  - "Dependencies already in env_isaaclab only; no pip/npm install, no CDN, no http(s) URL in web/. Do not edit outside allowed_paths, do not create studio/design/ changes, do not commit. Executor TCP only 53/80/443: TestClient in-process."
implementation_steps:
  - "Video (Orchestrator finding V1): implement the probe + transcode + cache + lock described in constraints inside the core media path (service or a small studio/media.py), keep the adapter's media_path contract. The viewer keeps one master <video> (the large camera) and syncs the others to it: seek all on scrub, correct drift > 1 frame while playing, pause/play together, show a per-camera 'preparing video' state while the first request transcodes, and an error chip with the envelope message when a camera fails."
  - "Episode viewer visual fixes against DESIGN 8 and mockup #episode: (V2) unselected episode rows use panel/raised tokens, never a light grey; the list is rows like the mockup (index, task short name, seed, duration, attempts badge, outcome icon), selected row accent-soft with a 3 px accent inset edge; (V3) filter chips: one 'All' per group (outcome group, task group), list search placeholder 'Filter episodes' / '篩選回合'; (V4) graph event details as readable 'key: value' pairs (max 3, numbers rounded), never raw JSON; (V5) inspector values table fits its column (no horizontal clipping; numbers right-aligned, 3 decimals, a lone '-0.00' shown as '0.00'); (V6) tier labels shown only when the segment is wide enough (else tooltip only), with ellipsis, never overlapping."
  - "Timeline tiers (deferred TASK-007 R-003): top tier = task-card phases (colour --ph1..--ph5 by phase index, label = phase id), second tier = steps (heuristic badge kept), graph events drawn as ticks with their node name in the tooltip and in the inspector list; keep the 'Now' box showing phase / step and the effector, action, object slots."
  - "S0 fixes: (I1) the Phases section is the DESIGN 6 accordion only: phase rows (stripe, name, intent, required and to-confirm count pills, step count, chevron); an open phase shows the Steps block (slots) then the field rows (start, end, contact, post, timeout_s, ... as field/value/source/evidence/action rows); no raw nested tree rows ('Edit, ...', 'id', 'intent', 'required_obs' expanders) anywhere in the section; list-valued fields (required_obs, failure_modes) render as compact chips or a sub-table; (I2) rail station status line: icon and text in a flex row with a gap, never overlapping; title ellipsis."
  - "Deferred TASK-007 R-001: validate parquet and npz array shapes against the declared names before indexing; a mismatch returns 422 with file (the parquet or npz path relative to the dataset root) and path (the column) — never 500. R-002: the Episodes nav item and route appear only when the selected task has episodes (adapter answers per task); otherwise hidden, and a direct link shows the empty state sentence, not an error."
  - "Tests: transcode path with stub tools (probe says mpeg4 -> one transcode, cache hit on second request, concurrent requests share one transcode, Range on the cached file 206/416, missing ffmpeg -> 415 envelope); playable codec served without transcode; shape-mismatch 422 tests for parquet and npz; Episodes nav visibility via the API flag; web tests: no raw JSON.stringify of event details in the viewer, i18n parity, no colour literals outside theme blocks."
  - "Docs: Studio README (video playback, cache location, ffmpeg config), config.example.yaml media keys."
acceptance_criteria:
  - "All validation_commands exit 0."
  - "Studio tests >= 108 and all pass; test_isolation unchanged and passing."
  - "With stub tools: an mpeg4 source is transcoded exactly once and served as video/webm with Range support; a vp9/h264 source is served unchanged; missing ffmpeg gives the 415 envelope with file and path."
  - "No request in the suite returns 500; shape mismatches give 422 with file and path."
  - "web/: i18n en/zh key parity, no http(s) URL, no colour literal outside theme blocks, node --check passes; the viewer contains no raw JSON rendering of event details."
  - "Files outside allowed_paths are byte-identical to the baseline."
validation_commands:
  - "cd agents/shared/skillkit/studio && /home/asus/miniforge3/envs/env_isaaclab/bin/python -m unittest discover -s tests -v"
  - "/home/asus/miniforge3/envs/env_isaaclab/bin/python -m unittest discover -s agents/shared/skillkit/tests -v"
  - "cd agents/shared/skillkit/studio && /home/asus/miniforge3/envs/env_isaaclab/bin/python -m studio adapters"
  - "cd agents/shared/skillkit/studio && for f in $(find web -name '*.js'); do node --check $f || exit 1; done"
  - "! grep -rEn 'https?://' agents/shared/skillkit/studio/web"
  - "git diff --quiet 25b003b7110204f5b632b22473823a564e8cc1cc -- agents/shared/skillkit/tools agents/shared/skillkit/examples agents/shared/skillkit/templates agents/shared/skillkit/studio/design agents/shared/commons agents/openarm-agentbot workspace.yaml paths.env"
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
- Risk level and approvals obtained:
- Simplified single-agent mode? If yes, why (record in STATUS notes as well):

## Notes (not parsed)
- Approvals: Human in chat 2026-12-21: '合入 TASK-007 並開 TASK-008' and '依照你建議的三件事做修改；繼續下一個Task' (D-013: 3 fix rounds and Orchestrator findings via triage --add; D-014: small post-merge fixes by the Orchestrator).
- Orchestrator findings V1-V6, I1-I2 come from a Playwright run of the TASK-007 build on the real Packing dataset (2026-12-21 21:56).
- After this: TASK-009 S1 preflight template pre-filled from S0 files and commons.
