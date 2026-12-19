# Robot skill packaging, storage, definition and recovery conventions (main reference: Unitree RobotSkills), notes as of 2026-12-13

Scope and method. Repo facts were read from GitHub on 2026-12-13 (branch `main` at commit `8385ad7`) through the GitHub REST API and raw files: the full recursive tree (1,903 files), the README, `docs/skill-conventions.md`, all 17 `SKILL.md` files, and about 40 reference, lesson and experience files. arXiv facts come from the abstract pages. "Recent" means 2026-10-13 to 2026-12-13. Anything older is marked **[older: date]**.

---

## 1. Unitree RobotSkills: folder structure, package contents, how skills are defined, composed, executed and recovered, naming and versioning, dates, skill count, robots

### Takeaway
Unitree RobotSkills was created on 2026-10-28 and last committed on 2026-12-12. It holds 18 skills for 3 robots, and all 3 robots use Dex1 parallel grippers, with no dexterous hands.

- **Packaging.** Each *robot × task* is one self-contained directory, `skills/<robot>-<task>/`. It contains a `SKILL.md` for the agent, bounded tools (CLI, local socket service or MCP server), config and calibration, a README for people and a `safety.md`. The conventions also call for offline tests, but 8 of the 18 skills have no `tests/` directory.
- **What the repo does not have.** There is no repo-level recovery category, no dependency between skills, no shared library, no tags or releases, and only optional `metadata.version`.
- **Where recovery lives.** Recovery is written inside each task skill, in four places:
  - failure-code → action tables in `SKILL.md`;
  - recovery commands and tools in `src/` (reseat, restage, retract, park, go_home);
  - rule code in the workflow, which is unit-tested;
  - "lessons" and "experience" files in prose or JSON.

### Cited Findings

#### Repository facts (dates, size, robots, models)
- **Dates.** The repo was created 2026-10-28T08:15:28Z. The first commit, `bb9e32e` "Initial public release", is dated 2026-10-28. The latest commit, `8385ad7` "Count the R1-D fold clothes skill: 18 skills", is dated 2026-12-12T16:59:41Z, and `pushed_at` is 2026-12-12T17:08:47Z. — [GitHub API](https://api.github.com/repos/unitreerobotics/unitree_robotskills); [commits](https://github.com/unitreerobotics/unitree_robotskills/commits/main)
- **Size and activity.** `main` has 49 commits from 9 contributors. On 2026-12-13 the repo had 188 stars, 23 forks and 3 open issues. It is Apache-2.0 and has **no git tags and no GitHub releases**. — [GitHub API](https://api.github.com/repos/unitreerobotics/unitree_robotskills); [tags](https://api.github.com/repos/unitreerobotics/unitree_robotskills/tags); [releases](https://api.github.com/repos/unitreerobotics/unitree_robotskills/releases)
- **Repo description**, verbatim: "Unitree RobotSkills is an out-of-the-box robot skill framework that lets Unitree robots (G1-D, R1-D, R1-7a) autonomously complete tasks in open, complex physical environments, powered by frontier AI models (GPT-6 Astra, Claude Fable 5.2, DeepSeek V4.1 Flash, Qwen 3.8 and more). No data collection or training: just write a skill to add a new task." — [GitHub API](https://api.github.com/repos/unitreerobotics/unitree_robotskills)
- **README highlights:**
  - "a skill consists of a `SKILL.md` and its code tools. Connect it to an agent and it runs".
  - Supported harnesses: "DeepSeek-Harness, Claude Code, Codex".
  - "18 skills across 15 kinds of task".
  - Validation caveat: "End-to-end hardware validation of the six R1-D household skills is pending."

  — [README](https://github.com/unitreerobotics/unitree_robotskills/blob/main/README.md)
- **Architecture diagram:**
  - "Skill = SKILL.md task instructions + tools (perception · motion control)".
  - Autonomous loop: "observe → reason → act → verify".
  - Downward path: "Control commands · Unitree SDK2 / DDS".
  - Robots:
    - R1-D: "Dual 7-axis arms · Dex1 grippers".
    - R1-7a: "7-axis arm · Dex1 gripper".
    - G1-D: "Dual 7-axis arms · Dex1 grippers".

  — [assets/architecture.png](https://github.com/unitreerobotics/unitree_robotskills/blob/main/assets/architecture.png)
- **README §3 "Skills": the 18 skills.**

  | Skill | Robot | Model |
  | --- | --- | --- |
  | g1d-r1d-navigation | R1-D / G1-D | GPT6-Astra |
  | r1d-draw | R1-D | Claude Fable 5.2 |
  | r1d-chess | R1-D | Claude Fable 5.2 |
  | r1d-sandwich | R1-D | Claude Fable 5.2 |
  | r1d-open-curtain | R1-D | Claude Fable 5.2 |
  | r1d-put-empty-bottle-in-bin | R1-D | Claude Fable 5.2 |
  | r1d-put-laundry-in-hamper | R1-D | Claude Fable 5.2 |
  | r1d-put-shoes-on-rack | R1-D | Claude Fable 5.2 |
  | r1d-straighten-pillow | R1-D | Claude Fable 5.2 |
  | r1d-tidy-quilt | R1-D | Claude Fable 5.2 |
  | r1d-microwave-bread | R1-D | Claude Fable 5.2 |
  | r1d-fold-clothes | R1-D | Claude Fable 5.2 |
  | r17a-marker-sort | R1-7a | DeepSeek 4.1 Flash / Claude Fable 5.2 / GPT-6.1 Terra |
  | r17a-bathroom-tidy | R1-7a | Claude Fable 5.2 |
  | g1d-draw | G1-D | GPT6-Astra |
  | g1d-chess | G1-D | GPT6-Astra |
  | g1d-gomoku | G1-D | GPT6-Astra |
  | g1d-fold-cloth | G1-D | Gemini4-Neon |

  The demo gallery shows "Gomoku R1-D (Fable5.2)", but no `r1d-gomoku` skill directory exists. — [README §3](https://github.com/unitreerobotics/unitree_robotskills/blob/main/README.md#skills); [skills/ tree](https://github.com/unitreerobotics/unitree_robotskills/tree/main/skills)
- **When each skill was added** (from commit history):
  - 2026-10-28: initial release with 4 G1-D-era skills.
  - 2026-11-23: `r17a-marker-sort`, `r1d-draw`, `r1d-chess`.
  - 2026-11-26: `r1d-sandwich`.
  - 2026-12-01: `r17a-bathroom-tidy`.
  - 2026-12-11: `g1d-fold-cloth`; six household skills (first labelled R1-7a, re-labelled R1-D on 2026-12-12).
  - 2026-12-12: `r1d-microwave-bread`, `r1d-fold-clothes`.

  — [commits](https://github.com/unitreerobotics/unitree_robotskills/commits/main)
- **Number of files per skill.** This shows how uneven the packages are:
  - r1d-chess: 562 (includes `setup/arm-calibration` 290 and `third_party/robot_runtime` 75)
  - g1d-gomoku: 305 (includes a vendored `src/unitree_sdk2py` with 188 files)
  - g1d-chess: 202
  - r17a-bathroom-tidy: 166
  - r1d-sandwich: 111
  - g1d-r1d-navigation: 98
  - r1d-microwave-bread: 58
  - r1d-fold-clothes: 56
  - r1d-draw: 40
  - g1d-fold-cloth: 36
  - g1d-draw: 34
  - r17a-marker-sort: 28
  - each of the six household skills: 24–27

  — [git tree API](https://api.github.com/repos/unitreerobotics/unitree_robotskills/git/trees/main?recursive=1)

#### How the layout changed: from a Python monorepo package to self-contained Agent Skills
- **The initial release (2026-10-28) had a different layout.** Skills were snake_case folders in one Python package, `unitree_gpt6/{g1d_chess,g1d_draw,g1d_gomoku,g1d_r1d_navigation}`. There was a root `pyproject.toml` ("all skill dependencies (extras) and packaging"), a `.github/workflows` CI, and repo-level `docs/architecture.md` and `docs/safety.md`. — [tree @ bb9e32e](https://github.com/unitreerobotics/unitree_robotskills/tree/bb9e32e); [README @ bb9e32e](https://github.com/unitreerobotics/unitree_robotskills/blob/bb9e32e/README.md)
- **The initial README framed the design as follows:**
  - "Robot skills are usually built one task at a time: a dedicated perception model, a hand-written state machine and a fixed motion script. RobotSkills takes a different approach: **the GPT‑6 Astra general agent serves as the brain for every task**, and each skill provides the agent only with the capabilities the task requires".
  - Those capabilities are:
    - "Visual perception: raw camera frames … read and interpreted directly by the agent".
    - "Motion control: bounded robot tools built on Unitree SDK2 / DDS (arm poses, gripper, base motion, return to home)".
    - "Skill knowledge: a `SKILL.md` or tool description that tells the agent how to perform the task, what to check and when to stop."
  - "A new task only requires a new skill, not a new model; supporting a new robot only requires adding its tools."
  - The initial skill table gave each skill's "Interface": `robot-paint-execute` workflow; "SKILL.md, autonomous-round CLI"; "service and single-round scripts"; "MCP tool server".

  — [README @ bb9e32e](https://github.com/unitreerobotics/unitree_robotskills/blob/bb9e32e/README.md)
- **Restructuring commits:**
  - 2026-12-01 `595ccd1` "rename unitree_gpt6 directory to skills".
  - 2026-12-02 `10cc969` "align skill directories with their names and fix broken imports".
  - 2026-12-02 `9f5cd03` "drop repository-level packaging and CI, keep shared ignore rules".
  - 2026-12-02 `e9e66e4` "move each skill's safety boundary into the skill directory".
  - 2026-12-02 `accba60` "rewrite the README and repository docs for the skill library".
  - 2026-12-11 `6afbb21` "clarify Agent Skills standard adoption". This last commit changed only one README line, to: "This repository contains Unitree's implementation of Robot Skills for its robots, following the open Agent Skills standard … see agentskills.io".

  — [commits](https://github.com/unitreerobotics/unitree_robotskills/commits/main); [6afbb21](https://github.com/unitreerobotics/unitree_robotskills/commit/6afbb21)

#### Current repository layout (README §5, verbatim structure)
```text
unitree_robotskills/
├── README.md / README.zh.md / LICENSE
├── assets/                   # demo videos, previews and architecture diagrams
├── docs/
│   └── skill-conventions.md  # skill requirements and conventions
└── skills/
    ├── g1d-r1d-navigation/ … r1d-fold-clothes/ … (18 dirs)
    └── <robot>-<task>/       # layout of every skill
        ├── SKILL.md          # instructions for the agent
        ├── README.md         # install, calibration and usage for people
        └── ...               # the skill's own code, configuration and docs
```
— [README §5](https://github.com/unitreerobotics/unitree_robotskills/blob/main/README.md)

#### The conventions document, quoted closely (`docs/skill-conventions.md`; a Chinese twin exists as `skill-conventions.zh.md`)
- "Each skill is a self-contained directory under `skills/`, named `<robot>-<task>`." — [skill-conventions.md](https://github.com/unitreerobotics/unitree_robotskills/blob/main/docs/skill-conventions.md)
- The "What a skill contains" table, verbatim:

  | Part | Purpose |
  | --- | --- |
  | Instructions | "`SKILL.md`: how to perform the task, what to check at each step and when to stop" |
  | Tools | "Scripts, CLIs, a local service or MCP tools: capture images, move, open and close the gripper, return home and so on, all with bounds" |
  | Configuration and calibration | "Parameters of the robot, the cameras and the scene" |
  | Documentation | "A README for people: installation, calibration, usage and known limitations" |
  | Tests | "Offline checks that need no hardware and no network" |

  — [skill-conventions.md](https://github.com/unitreerobotics/unitree_robotskills/blob/main/docs/skill-conventions.md)
- "Skills do not depend on each other: each manages its own dependencies, configuration and code. Adding or changing one skill does not affect the others." — [skill-conventions.md](https://github.com/unitreerobotics/unitree_robotskills/blob/main/docs/skill-conventions.md)
- The three requirements, verbatim:
  1. "The skill directory contains a `SKILL.md`."
  2. "`SKILL.md` starts with YAML frontmatter with these fields:
     - `name`: lowercase letters, digits and hyphens only, identical to the skill's directory name (for example `g1d-chess`).
     - `description`: what the skill does and when to use it, at most 1024 characters.
     - The only optional fields are `license`, `compatibility`, `metadata` and `allowed-tools`."
  3. "The shell scripts in the skill have valid syntax."

  — [skill-conventions.md](https://github.com/unitreerobotics/unitree_robotskills/blob/main/docs/skill-conventions.md)
- Shared conventions, verbatim:
  - "Units and frames: positions in metres, angles in radians, and coordinate frames stated explicitly in the skill's documentation."
  - "Configuration and calibration: the calibration shipped with a skill comes from a reference setup and is only a starting point. Recalibrate … for every new robot or site."
  - "Secrets: model keys and robot credentials come from the local environment and never enter Git."
  - "**Run records**: keep the images, decisions and results of each run for review."
  - "Bilingual documents: documents come in pairs, such as `README.md` and `README.zh.md`."
  - "Safety: every skill follows the Safety section of the README." The README adds: "Each skill's own `safety.md` lists the specific limits of that skill."

  — [skill-conventions.md](https://github.com/unitreerobotics/unitree_robotskills/blob/main/docs/skill-conventions.md); [README §6](https://github.com/unitreerobotics/unitree_robotskills/blob/main/README.md)

#### What real packages contain (concrete file trees from `main`)

**(a) Minimal "household" template: `r1d-open-curtain`, 24 files.** The same shape is used by bottle, laundry, shoes, pillow and quilt.
```text
r1d-open-curtain/
├── SKILL.md, SKILL.zh.md, README.md, README.zh.md, safety.md, safety.zh.md, .gitignore
├── r1d                         # per-skill CLI entry (./r1d check|observe|project|preview|execute|stop)
├── assets/preview.webp
├── references/ controller.md  task.md  task.zh.md  tools.md
├── scripts/tool.py
└── src/ action.py approach.py grasp.py pull.py release.py withdraw.py   # one module per verb
         fixture.py server.py tools.py transport.py
```
- Across the six household skills, the `src/` verb modules are approach, grasp, lift, carry, position, release and withdraw, plus task-specific `pull.py`, `spread.py` and `pickup_station.py`.
- `references/controller.md` is **byte-identical in all six** (same md5), so the code is duplicated rather than shared.

— [tree](https://github.com/unitreerobotics/unitree_robotskills/tree/main/skills/r1d-open-curtain); [controller.md](https://github.com/unitreerobotics/unitree_robotskills/blob/main/skills/r1d-open-curtain/references/controller.md)

**(b) Step-based mobile-manipulation skill: `r1d-microwave-bread`.**
```text
r1d-microwave-bread/
├── SKILL.md(.zh) README(.zh) safety(.zh) requirements.txt
├── config/ robot.yaml  scene.yaml  steps.yaml        # tuned values per step-skill
├── references/ lessons.md lessons.zh.md              # real-robot lessons
├── src/server.py                                     # MCP server = the tools
├── src/motion/ arbiter.py arm_tools.py base_assist.py base_tools.py drive.py kinematics.py
│               manipulator.py results.py self_clearance.py toolbox.py view_clearance.py
├── src/perception/ frames.py measure.py
├── src/robot/ assets.py calibration.py cameras.py clock.py config.py hal.py model.py r1d.py
├── src/steps/ microwave.py moves.py plate.py runtime.py scene.py sequence.py table.py world.py
└── tests/ conftest.py fake_robot.py test_*.py (9 test files)
```
- The top-level keys of `config/steps.yaml` are step-level sub-skills: `locate-microwave`, `open-microwave-door`, `close-microwave-door`, `touch-microwave-panel`, `locate-plate`, `take-plate`, `insert-plate`.
- Every parameter carries its unit in its name and has a comment, for example `max_pulls: 3 # most pulls, each from a new stand…`, `usable_deg: 60.0 # a failed push that leaves the door at least this open is accepted`.

— [tree](https://github.com/unitreerobotics/unitree_robotskills/tree/main/skills/r1d-microwave-bread); [steps.yaml](https://github.com/unitreerobotics/unitree_robotskills/blob/main/skills/r1d-microwave-bread/config/steps.yaml)

**(c) Workflow plus sub-skill catalog: `r17a-bathroom-tidy`, 166 files.**
```text
r17a-bathroom-tidy/
├── SKILL.md README safety .env.example requirements.txt
├── config/ workflow.json scene.json scene_camera.json wrist_camera.json dsh/*.cordis.yml
├── docs/ actions.md architecture.md dashboard.md development.md hardware.md lessons.md
│         new-site.md runbook.md skills.md workflow.md examples/ img/
├── scripts/ check.sh preflight.py trial.sh start_all.sh stop_arm.sh teach.sh py site.py …
│            offline/ dry_plan.py landing.py replay_stand_check.py replay_vlm.py seq.py
├── src/dashboard/ …(web UI, recorder)
├── src/r1task/agent/ graph.py llm.py mcp_server.py record.py tools.py tune.py
├── src/r1task/core/ subtask.py trial.py
├── src/r1task/packs/bathroom.py
├── src/r1task/real/ skills.py skill_catalog.py skill_catalog_en.py workflow.py judge.py belief.py
│                    memory_map.py vlm.py motion.py … (30 modules)
├── patches/r1-7a_sdk.patch
└── tests/test_offline.py
# runtime outputs (not in git): state/arm.lock, state/tidy/log.jsonl, state/skill/*.jpg,
#   state/rec/<id>/meta.json, state/workflow_history/, logs/agent.jsonl
```
— [tree](https://github.com/unitreerobotics/unitree_robotskills/tree/main/skills/r17a-bathroom-tidy); [SKILL.md](https://github.com/unitreerobotics/unitree_robotskills/blob/main/skills/r17a-bathroom-tidy/SKILL.md)

**(d) Experience store: `g1d-gomoku`.**
- Files: `experience/template.json` ("Empty experience library, shipped with the package, read-only at runtime") and `experience/schema.json`.
- Code: `src/experience.py`. Tests: `tests/test_experience.py`.
- Runtime files live in `$GOMOKU_WORKSPACE/experience/`: `{context.json, binding.json, records.json}`.

— [docs/experience.md](https://github.com/unitreerobotics/unitree_robotskills/blob/main/skills/g1d-gomoku/docs/experience.md)

**Which skills meet the conventions** (from the tree and frontmatter, 2026-12-13):

| skill | SKILL.md | safety.md | tests/ | frontmatter keys beyond name/description |
|---|---|---|---|---|
| g1d-chess | yes | yes | yes | none |
| g1d-draw | yes | yes | **no** | metadata {version "2.0.0", language} |
| g1d-fold-cloth | yes | yes | yes | license |
| g1d-gomoku | yes | yes | yes | none |
| g1d-r1d-navigation | **no** | yes | yes | n/a (MCP sidecar + persona) |
| r17a-bathroom-tidy | yes | yes | yes | metadata {version "1.0.0", language} |
| r17a-marker-sort | yes | **no** | **no** | metadata {version "1.0.0", language} |
| r1d-chess | yes | yes | yes | none |
| r1d-draw | yes | yes | yes | metadata {version "0.1.0", language} |
| r1d-fold-clothes | yes | **no** | **no** | license, compatibility, metadata {robot, source, version "0.1.0", language} |
| r1d-microwave-bread | yes | yes | yes | metadata {version "1.0.0", language} |
| r1d-sandwich | yes | yes | yes | license, compatibility, metadata {robot, source, version "0.1.0", language} |
| 6 household skills | yes | yes | **no** | compatibility |

— [git tree API](https://api.github.com/repos/unitreerobotics/unitree_robotskills/git/trees/main?recursive=1); individual `SKILL.md` files under [skills/](https://github.com/unitreerobotics/unitree_robotskills/tree/main/skills)

- Every `SKILL.md` has a `SKILL.zh.md` twin. — [tree](https://github.com/unitreerobotics/unitree_robotskills/tree/main/skills)
- `g1d-r1d-navigation` has no `SKILL.md`. It is an MCP tool server plus a "Persona (System Prompt)" for DeepSeek-Harness (README §9.1 and §10 "Integrating Other MCP Hosts"). This breaks requirement 1 of the conventions. — [navigation README](https://github.com/unitreerobotics/unitree_robotskills/blob/main/skills/g1d-r1d-navigation/README.md)

#### How a skill is *defined* (SKILL.md body patterns)
- **Household pattern** (about 240 words, 22 lines). The headings are `## Before motion` and `## Operation`.
  - Before motion: "Run `./r1d check` from the skill directory and require `robot_ready: true`."
  - Operation step 1: "Run `./r1d observe` and inspect the relevant views."
  - Operation step 2: "Preview it using the current observation ID, then execute the accepted movement with the same arguments and its preview ID."
  - Operation step 3: "Inspect a fresh observation after each movement or refusal. Adjust, continue, or stop based on the new evidence."
  - Operation step 4: "Verify the outcome from the final observation … Report unverified outcomes when the evidence is insufficient."
  - `references/task.md` holds `## Actions` (approach/grasp/pull/release/withdraw, each with its visual precondition), a `## Decision points` table (Observation → Next action) and `## Completion`. For the curtain: "The curtain has the requested opening, the jaws are clear, and the robot has stopped moving."

  — [SKILL.md](https://github.com/unitreerobotics/unitree_robotskills/blob/main/skills/r1d-open-curtain/SKILL.md); [task.md](https://github.com/unitreerobotics/unitree_robotskills/blob/main/skills/r1d-open-curtain/references/task.md)
- **Large-skill pattern.** `r17a-bathroom-tidy` uses the sections `Rules / Procedure / One item, or looking only / When an item fails / Changing parameters / Changing code / Reporting`. It also has a "Read these when the situation applies" list that points to runbook, workflow, skills, lessons and hardware docs. — [bathroom SKILL.md](https://github.com/unitreerobotics/unitree_robotskills/blob/main/skills/r17a-bathroom-tidy/SKILL.md)
- **`r1d-fold-clothes` and `r1d-sandwich`** use the sections `Layout / Division of work / Read only what the task needs / The task / One run / Hard rules / Reporting`. — [fold SKILL.md](https://github.com/unitreerobotics/unitree_robotskills/blob/main/skills/r1d-fold-clothes/SKILL.md)
- **Sub-skill catalog.** In `r17a-bathroom-tidy`, `docs/skills.md` is "Generated by `scripts/py -m r1task.real.skill_catalog --write`. Do not edit by hand".
  - It lists every motion and perception skill with "what it does, when it is used, preconditions, tunable parameters, how it fails, how success is judged, and **how far it has been verified on the real robot**".
  - Status legend: "✅ verified on the robot · 🔶 done on the robot, unreliable or few samples · ⬜ offline only · ❌ tried on the robot, did not work".
  - Example entry `into_cup`: code is `skills.plan_into_cup` → `into_cup`. It has preconditions such as "target cup is standing and its position confidence is ≥ 0.6", parameters from `config/workflow.json`, failure `why` strings mapped to classes `grasp`/`drop`, and "Evidence: 2026-11-26 full runs ep68–76: toothpaste 8/8, black toothbrush 7/9, cream toothbrush 8/9".
  - Groups: Manipulation (12 skills, e.g. `into_cup`, `stand_at`, `relocate`, `pull_closer`, `push`, `tilt_up` ❌), Perception (`scan`, `look_at`, `locate_cup`), Checks and verdicts (`decide_pose`, `stand_check`, `in_cup_evidence`, `judge`).

  — [docs/skills.md](https://github.com/unitreerobotics/unitree_robotskills/blob/main/skills/r17a-bathroom-tidy/docs/skills.md)
- **Lifecycle rule for a new sub-skill:** "A new skill has a `plan_*` function that only computes and an execution function that only follows the plan, is registered in the catalog as `untested`, and is promoted only after it has worked on the robot." — [bathroom SKILL.md §Changing code](https://github.com/unitreerobotics/unitree_robotskills/blob/main/skills/r17a-bathroom-tidy/SKILL.md)

#### How a skill is *executed* (tool and controller contracts)
- **Household controller contract.**
  - Transport: "one local Unix socket for the site's R1-D controller … It can serve all the skills". Messages are newline-delimited JSON with `protocol: "r1d-motion-v1"`, and requests carry `skill`, `operation`, `tool`, `observation_id`, `motion` and `preview_id`.
  - Driver methods: `ready()`, `observe()`, `project()`, `preview()` ("read-only"), `execute()` (returns "`executed`, `blocked`, `stopped`, or `unknown`") and `stop()` ("thread-safe, latched cancellation").
  - Primitive names: `eef`, `gripper`, `lift`, `base_delta`, `navigate`.
  - Rules on reuse and retries: "The preview ID is single-use. A fresh observation invalidates an earlier preview." "A disconnected client must not affect the watchdog or cause automatic retries."

  — [controller.md](https://github.com/unitreerobotics/unitree_robotskills/blob/main/skills/r1d-open-curtain/references/controller.md); [tools.md](https://github.com/unitreerobotics/unitree_robotskills/blob/main/skills/r1d-open-curtain/references/tools.md)
- **Microwave MCP tools.**
  - Tools: `observe`, `move(distance_m)`, `turn(angle_deg)`, `stop()`, `get_status()`, `run_step(n, pixels=None)`.
  - Order is enforced: "A step after the next one is refused (`out_of_order`). A step already done may be run again."
  - Every tool returns one result shape, `ToolResult{code, ok, reasons, frame_id, commanded, measured, images, audit_only}`. The codes are `OK, BAD_ARGS, BUSY, CONTACT, FAULT, LIMIT, NEEDS_CONFIRMATION, NO_FRAME, NOT_SUPPORTED, SKILL_FAILED, STALE_FRAME, STOPPED, UNREACHABLE`.
  - `audit_only` is "logged, never shown to the model". A comment in the code says "long floats waste model tokens".

  — [microwave SKILL.md](https://github.com/unitreerobotics/unitree_robotskills/blob/main/skills/r1d-microwave-bread/SKILL.md); [results.py](https://github.com/unitreerobotics/unitree_robotskills/blob/main/skills/r1d-microwave-bread/src/motion/results.py)
- **Chess runs as two process layers.** "the robot runtime … is the only process that sends commands to the robot; the chess service … calls it through local IPC, and the agent talks only to the chess service. This package has no master script that completes a round automatically." Each round runs preflight → tokens → "submit `execute_transaction` … only once" → serial visual gates judged by the agent. — [r1d-chess SKILL.md](https://github.com/unitreerobotics/unitree_robotskills/blob/main/skills/r1d-chess/SKILL.md)
- **Bathroom-tidy run graph.** The graph is `prepare → choose → act → review → {done, retry, defer to the end, give up/program error} → finish`. "The order is decided by rules (`settings.agent.reason = rule`). When it is set to `llm`, the model … can only choose among the options the rules allow." An MCP server exposes `observe`, `tidy_item`, `run_workflow`, `park`. — [workflow.md](https://github.com/unitreerobotics/unitree_robotskills/blob/main/skills/r17a-bathroom-tidy/docs/workflow.md); [SKILL.md](https://github.com/unitreerobotics/unitree_robotskills/blob/main/skills/r17a-bathroom-tidy/SKILL.md)

#### How skills are *composed*
- There is no composition across skills. Skills "do not depend on each other". For example, `r1d-microwave-bread` does its own navigation ("You drive the base yourself, by looking at the head camera") instead of calling `g1d-r1d-navigation`. — [skill-conventions.md](https://github.com/unitreerobotics/unitree_robotskills/blob/main/docs/skill-conventions.md); [microwave SKILL.md](https://github.com/unitreerobotics/unitree_robotskills/blob/main/skills/r1d-microwave-bread/SKILL.md)
- Composition happens *inside* a skill:
  - Microwave: fixed `run_step` 1–9 with an "Order" table and a per-step "Check in the image afterwards" column.
  - Bathroom: a rule-ordered item list ("toothpaste → black toothbrush → … hand wash") with reasons for the order.
  - Chess: a gate loop.

  — [microwave SKILL.md](https://github.com/unitreerobotics/unitree_robotskills/blob/main/skills/r1d-microwave-bread/SKILL.md); [workflow.md](https://github.com/unitreerobotics/unitree_robotskills/blob/main/skills/r17a-bathroom-tidy/docs/workflow.md)

#### How recovery is written and triggered (all inside task skills)
- **Microwave failure table, keyed on `reason`** (excerpt):
  - `not_found`, `bad_fit`, `door_unknown`, `plate_unknown`: "observe … Turn or move the base only as far as needed … run the step again. If it fails again, pass `pixels`".
  - `stance_off`, `turn_stuck`, `not_facing`: "run the step again from where the base stands. After a second failure, turn the base to face the microwave squarely".
  - `go_to_limit`: "Drive 0.1 to 0.2 m nearer".
  - `time_limit`, `door_did_not_open`, `bar_slipped`: "observe … Otherwise run the step again once".
  - `door_blocked`: "stop and report".
  - `plate_near_edge`, `plate_out_of_reach`: "Report, and ask a person to set the plate right".
  - `plate_lost`: "`stop` … Never open the gripper unless an image shows the plate somewhere other than the hand. Never try to pick a plate up from the floor".
  - "The same failure twice: Stop and report. Do not try the same thing a third time."

  — [microwave SKILL.md](https://github.com/unitreerobotics/unitree_robotskills/blob/main/skills/r1d-microwave-bread/SKILL.md)
- **Bathroom-tidy recovery is chosen by rules.** "The `review` node chooses by the rules below (`graph.recover_options`, covered by unit tests)":
  - Motion failure (「抓空」 empty grasp, 「掉了」 dropped, 「没立住」, 「没到位」): "Retry (look again), up to `retries` (1) times".
  - 「没看到」 not seen or 「规划不出来」 no plan: "Defer to the end (each item is deferred only once)". As the last item, retry "up to the 3rd attempt".
  - Cup knocked over or upside down: "Give up (a person has to deal with it)".
  - Exception: "The full run stops".
  - "After an action failure … the item is cleared from the position memory: it must be looked at again before a retry, and may not be grasped again at the old position."
  - No-plan fallback chain: "Tries a grasp further back, then carrying it to a free spot, then pushing it aside; then defers".
  - Guard rules: "If a skill's plan returns nothing … Do not loosen a threshold to force it" and "find the cause before starting again; do not loop on retries".
  - Weak point: failure classes are matched on Chinese substrings of `why`.

  — [workflow.md §4](https://github.com/unitreerobotics/unitree_robotskills/blob/main/skills/r17a-bathroom-tidy/docs/workflow.md); [SKILL.md](https://github.com/unitreerobotics/unitree_robotskills/blob/main/skills/r17a-bathroom-tidy/SKILL.md)
- **Marker-sort exposes recovery skills as named tools:**
  - `sorting.reseat2` re-inserts a tilted pen (cage grip, "jiggle in ±2/4/6 mm circles").
  - `restage K` handles the case where no grasp solution exists: lay the pen flat at a staging spot.
  - `putdown X Y DX DY` handles a pen swinging crooked: "put it down and start again".
  - Recovery is expected, not exceptional: "Tilted is normal, not an accident. Budget time for one extra recovery per pen."
  - "If the same pen has been recovered twice with the same symptom, stop and think of a different cause".

  — [marker-sort SKILL.md](https://github.com/unitreerobotics/unitree_robotskills/blob/main/skills/r17a-marker-sort/SKILL.md)
- **Chess uses gate decisions, judged by the agent:**
  - `success`.
  - `adjust` (XY, "at most three times").
  - `adjust_pitch` ("at most two times").
  - `retry_high`.
  - `failure`: "stop while holding the piece".
  - "On errors or when a return to position is needed, use `bash r1d retract`".
  - "An interrupted execute client does not mean the robot has cancelled; do not blindly resend execute, restart the service, or reuse an old token."
  - Templates `assets/templates/evaluation.failure.json` and `evaluation.retry_high.json` exist.

  — [r1d-chess SKILL.md](https://github.com/unitreerobotics/unitree_robotskills/blob/main/skills/r1d-chess/SKILL.md); [g1d-chess experience.md](https://github.com/unitreerobotics/unitree_robotskills/blob/main/skills/g1d-chess/docs/experience.md)
- **Other recovery rules:**
  - fold-clothes: "A refusal stops the sequence … Do not retry a refused segment unchanged: go back to the last hover point that passed".
  - gomoku: "After lost communication, a protective stop, or a control-state change, inspect feedback before rebuilding the current plan; do not replay old targets".
  - household safety.md: "After an interruption, inspect the current pose and any object held before recovery".

  — [fold SKILL.md](https://github.com/unitreerobotics/unitree_robotskills/blob/main/skills/r1d-fold-clothes/SKILL.md); [gomoku SKILL.md](https://github.com/unitreerobotics/unitree_robotskills/blob/main/skills/g1d-gomoku/SKILL.md); [safety.md](https://github.com/unitreerobotics/unitree_robotskills/blob/main/skills/r1d-open-curtain/safety.md)
- **Recovery code files:** `src/robot/go_home.py` (sandwich, fold-clothes), `src/hardware/reset_right.py` (gomoku), `tests/test_ik_fallback.py` (r1d-chess). — [git tree API](https://api.github.com/repos/unitreerobotics/unitree_robotskills/git/trees/main?recursive=1)

#### Lessons, experience and run records (locations are not standardized)
- **Lesson and experience file locations differ by skill:**
  - `references/lessons.md` (microwave).
  - `docs/lessons.md` (bathroom, about 50 KB).
  - `references/EXPERIENCE.md` (sandwich, about 30 KB).
  - `docs/experience.md` + `experience/*.json` + `src/experience.py` (gomoku).
  - `docs/experience.md` + `config/xy_error_learning.json` + `scripts/xy_error_history.py` (g1d-chess).
  - `assets/prior/successful_run_2026-12-12.md` and `assets/prior/g1d_fold_clothes_prior.md` (r1d-fold-clothes).

  — [git tree API](https://api.github.com/repos/unitreerobotics/unitree_robotskills/git/trees/main?recursive=1)
- **How the lessons files describe themselves:**
  - Microwave: "Each line is something the code now does, or a reason not to change it. Read this before changing a step or its tuned values." Its sections are Holding the plate / The door / … / Failures.
  - Bathroom: "Most ideas that look obvious have been tried."
  - Sandwich: EXPERIENCE.md "is evidence for choosing and checking a route, not a set of coordinates that can be reused without looking at the current scene". Its sections include Observed failure modes, Run discipline, and Run log 2026-11-24/25.

  — [lessons.md](https://github.com/unitreerobotics/unitree_robotskills/blob/main/skills/r1d-microwave-bread/references/lessons.md); [bathroom SKILL.md](https://github.com/unitreerobotics/unitree_robotskills/blob/main/skills/r17a-bathroom-tidy/SKILL.md); [EXPERIENCE.md](https://github.com/unitreerobotics/unitree_robotskills/blob/main/skills/r1d-sandwich/references/EXPERIENCE.md)
- **Gomoku experience data contract** (the most formal one):
  - Records are JSON and validated against `schema.json`.
  - A `context`/`binding` digest covers robot-id, scene-id, config, rest pose, calibration and model. "If the configuration, rest-pose reference, calibration or model changes without rebuilding the binding, reading is refused".
  - `records.json` is append-only.
  - Candidate fields are `context`, `observations[]` with `kind ∈ {geometry, grasp, alignment, release, return, placement}`, `target`, `measured`, `verification` (with a non-empty `method`) and `evidence` (relative paths under the round directory).
  - Unit-bearing field names are required (`tcp_pose_m_rad`, `joint_positions_rad`, `gripper_rad`, `duration_s`).
  - "Failed, unverified or plan-only data stays only in the runtime logs and does not enter the successful-experience library."
  - "Do not save fixed game records, landing points, user authorizations or motion scripts that could be blindly replayed."

  — [gomoku docs/experience.md](https://github.com/unitreerobotics/unitree_robotskills/blob/main/skills/g1d-gomoku/docs/experience.md)
- **Run-record examples in bathroom-tidy:**
  - `logs/agent.jsonl` (fields `t, stage, kind, text`).
  - `state/tidy/log.jsonl` (fields `item, ok, why, skill, by`).
  - `state/rec/<id>/meta.json`.
  - Reporting rule: "Count an item as placed only if you saw it in the final image. If the scope was reduced … do not change the denominator."

  — [bathroom SKILL.md](https://github.com/unitreerobotics/unitree_robotskills/blob/main/skills/r17a-bathroom-tidy/SKILL.md)
- **Bathroom tuning rules:** "**One change per trial.**" Workflow parameters live in `config/workflow.json`, and "saving validates the safe ranges and keeps the previous version under `state/workflow_history/`". — [bathroom SKILL.md](https://github.com/unitreerobotics/unitree_robotskills/blob/main/skills/r17a-bathroom-tidy/SKILL.md)

#### Naming and versioning
- **Name pattern: `<robot>-<task>`.**
  - Robot codes: `r1d`, `r17a`, `g1d`, and the combined `g1d-r1d`.
  - Task names are verb–object phrases (`put-empty-bottle-in-bin`, `open-curtain`, `straighten-pillow`, `tidy-quilt`, `microwave-bread`, `fold-clothes`, `marker-sort`) or nouns (`chess`, `draw`, `gomoku`, `sandwich`, `navigation`).
  - Naming is inconsistent: `g1d-fold-cloth` vs `r1d-fold-clothes`.
  - The same task is duplicated per robot (r1d-chess/g1d-chess, r1d-draw/g1d-draw).

  — [skills/ tree](https://github.com/unitreerobotics/unitree_robotskills/tree/main/skills)
- **Versioning is minimal.**
  - Optional `metadata.version` appears in 7 of 17 SKILL.md files ("2.0.0", "1.0.0", "0.1.0").
  - Two SKILL.md files record their data provenance in `metadata.source` (e.g. "r1d-sandwich direct-EEF sandwich runs 2026-11-17..25").
  - The repo has no tags or releases.

  — [r1d-sandwich SKILL.md](https://github.com/unitreerobotics/unitree_robotskills/blob/main/skills/r1d-sandwich/SKILL.md); [tags](https://api.github.com/repos/unitreerobotics/unitree_robotskills/tags)

### Inferences
- **The unit of packaging is the *task* (an LLM entry point), not the capability.** Capabilities appear only inside a skill, as verb modules (approach/grasp/…) or a generated sub-skill catalog. Code duplication (six identical controller docs, per-skill IK, a vendored SDK in gomoku) is the price they pay for "skills do not depend on each other" and sparse-checkout installs.
- **Recovery is "local and bounded".** It works through:
  - a small, ordered set of responses per failure code;
  - hard retry caps (1 retry, ≤3 adjusts, same-failure-twice → stop);
  - forced re-observation before any retry;
  - escalation to a person.

  There is no shared recovery library or taxonomy. The most reusable artifacts are the microwave `ToolResult` codes and the bathroom `recover_options` rule table.
- **The repo is young and fast-moving.** It is 46 days old, the layout was restructured on 2026-12-01/02, and 9 of 18 skills were added on 2026-12-11/12, just before 2026-12-13. Treat its conventions as an evolving reference, not a stable standard: one skill already breaks the SKILL.md rule and two lack `safety.md`.
- **Embodiment gap.** All Unitree skills use parallel Dex1 grippers, so their "tactile" sensing is gripper opening and torque thresholds (e.g. "A grasp holds only at opening >= 0.033"). Nothing in the repo covers multi-finger hands or tactile arrays, so an O6 library must add this itself.

### Gaps
- I read 8 SKILL.md bodies in full (open-curtain, bathroom-tidy, marker-sort, gomoku, r1d-chess, microwave, plus parts of fold-clothes and sandwich), and only skimmed the others' headings. `docs/development.md`, `docs/runbook.md` and most of `lessons.md` / `EXPERIENCE.md` were not read in full.
- The 3 open issues were not reviewed. Whether the household skills have been validated on hardware is pending per the README, with no further detail.
- Press coverage (Pandaily, AlphaSignal) reportedly dates a public announcement to 2026-12-11. I could not load the Pandaily article body, so this is unverified. The repo itself was public from 2026-10-28.

---

## 2. Does the Unitree SKILL.md follow the Anthropic Agent Skills format, and what does it add for robotics?

### Takeaway
Yes. Unitree restricts frontmatter to exactly the Agent Skills fields: required `name` and `description`; optional `license`, `compatibility`, `metadata`, `allowed-tools`. It also relies on progressive disclosure: a short SKILL.md that links to `references/`, `docs/`, `config/` and `scripts/`. Robotics semantics are **not** added as new frontmatter keys. They go into:
- `compatibility`: hardware, network and operator requirements;
- `metadata` string keys: `robot`, `source`, `version`, `language`;
- body sections: Rules, Before motion, Procedure, Decision points, Completion, When it fails, Reporting;
- sidecar files: `safety.md`, `config/*`, `references/controller.md`, experience schema.

### Cited Findings
- **Agent Skills spec, directory:** "A skill is a directory containing, at minimum, a `SKILL.md` file". The optional `scripts/`, `references/` and `assets/` directories are joined by "… Any additional files or directories". — [agentskills.io/specification](https://agentskills.io/specification)
- **Spec, frontmatter:**
  - `name`: required, 1–64 chars, "lowercase letters, numbers, and hyphens", no leading or trailing hyphen, no `--`, "Must match the parent directory name".
  - `description`: required, ≤1024 chars, "what the skill does and when to use it".
  - `license`: optional.
  - `compatibility`: optional, ≤500 chars, "environment requirements (intended product, system packages, network access, etc.)".
  - `metadata`: optional, "a map from string keys to string values".
  - `allowed-tools`: optional, space-separated, "Experimental".

  — [agentskills.io/specification](https://agentskills.io/specification)
- **Spec, progressive disclosure:** "Metadata (~100 tokens) … loaded at startup for all skills". Instructions: "< 5000 tokens recommended … loaded when the skill is activated". Resources are "loaded only when required". "Keep your main `SKILL.md` under 500 lines." "Keep file references one level deep". Validation: `skills-ref validate ./my-skill`. — [agentskills.io/specification](https://agentskills.io/specification)
- **Spec repo:** `agentskills/agentskills` was created 2025-12-16 **[older]** and last pushed 2026-11-04. — [GitHub API](https://api.github.com/repos/agentskills/agentskills)
- **Unitree's restatement:** the conventions doc's requirement 2 restates the spec. It adds "identical to the skill's directory name" (already in the spec) and requirement 3, "The shell scripts in the skill have valid syntax" (Unitree-specific). — [skill-conventions.md](https://github.com/unitreerobotics/unitree_robotskills/blob/main/docs/skill-conventions.md)
- **Frontmatter usage across the 17 SKILL.md files:**
  - `name` and `description`: all 17.
  - `compatibility`: 8.
  - `metadata`: 7.
  - `license`: 3.
  - `allowed-tools`: 0.

  Examples of robotics information put in the allowed fields:
  - `compatibility`: "Requires Python 3.10 on Linux x86_64 … The real robot needs a host on the R1-D network (192.168.123.x) and an operator on site."
  - `metadata`: `robot: R1-A7-D`, `source: r1d-fold-clothes direct-EEF fold runs 2026-12-09..12`, `version: "0.1.0"`, `language: en`.

  — [r1d-fold-clothes SKILL.md](https://github.com/unitreerobotics/unitree_robotskills/blob/main/skills/r1d-fold-clothes/SKILL.md)
- **Descriptions carry bilingual trigger phrases**, e.g. "Use for open the curtain or 打开窗帘 on Unitree R1-D." — [open-curtain SKILL.md](https://github.com/unitreerobotics/unitree_robotskills/blob/main/skills/r1d-open-curtain/SKILL.md)
- **Sizes are within the spec's budget.** SKILL.md bodies range from 12 lines / 161 words (g1d-fold-cloth) to 114 lines / 2,299 words (r17a-bathroom-tidy). Skills point to deeper docs conditionally ("Read these when the situation applies"; "Read only what the task needs"). — [bathroom SKILL.md](https://github.com/unitreerobotics/unitree_robotskills/blob/main/skills/r17a-bathroom-tidy/SKILL.md); [g1d-fold-cloth SKILL.md](https://github.com/unitreerobotics/unitree_robotskills/blob/main/skills/g1d-fold-cloth/SKILL.md)
- **Directories beyond the spec's three** are used freely: `src/`, `config/`, `docs/`, `tests/`, `setup/`, `third_party/`, `prompts/`, `board_position/`, `experience/`, `patches/`, `examples/`. The spec allows this. — [git tree API](https://api.github.com/repos/unitreerobotics/unitree_robotskills/git/trees/main?recursive=1); [spec](https://agentskills.io/specification)
- **Other robotics SKILL.md repos:**
  - `adityakamath/ros2-skill` (created 2026-02-27 **[older]**, last push 2026-12-03). It wraps ROS 2 "topics … services, actions, parameters, nodes, lifecycle, ros2_control controllers … Nav2 … bags … safety limits" behind a JSON CLI. Its frontmatter uses `allowed-tools: ["Bash", "Read"]` (a YAML list, not the spec's space-separated string) and `metadata: author: ["adityakamath"]` (a list, not a string). The body follows "Every task is resolve → act → verify" and uses Claude-Code-specific `${CLAUDE_SKILL_DIR}` and `` !`…` `` context injection. — [ros2-skill SKILL.md](https://github.com/adityakamath/ros2-skill/blob/main/SKILL.md); [GitHub API](https://api.github.com/repos/adityakamath/ros2-skill)
  - `lpigeon/ros-skill`: "Agent Skill for ROS/ROS2 robot control via rosbridge WebSocket" (created 2026-02-25 **[older]**). — [GitHub](https://github.com/lpigeon/ros-skill)
  - `dbwls99706/ros2-engineering-skills`: a development-guidance skill covering ros2_control, Nav2 and MoveIt 2, with 265 stars (created 2026-03-16 **[older]**, pushed 2026-12-10). — [GitHub](https://github.com/dbwls99706/ros2-engineering-skills)

### Inferences
- **The user's proposed extension cannot be added as new top-level frontmatter keys.** "SKILL.md → add task conditions, execution flow, completion conditions" as keys would break both the Agent Skills spec and Unitree's rule ("The only optional fields are …"). Nested YAML inside `metadata` also breaks the string→string type. The compliant options are:
  1. body sections with fixed headings, like Unitree's "Before motion / Operation / Completion / When it fails";
  2. a machine-readable sidecar such as `skill.yaml` or `contract.yaml`, referenced from the body and from a string metadata key such as `metadata.contract: "skill.yaml"`;
  3. both, with the sidecar being canonical and the body generated from it. This mirrors Unitree's generated `docs/skills.md`.
- **Validators will break on non-compliant fields.** `skills-ref validate` (and many harnesses) may reject list-typed `allowed-tools` or list-typed `metadata` like ros2-skill's, so a team convention should pin strict types.

### Gaps
- I did not run `skills-ref validate` on the Unitree skills or on ros2-skill. Strict-validator behaviour on list-typed fields is inferred from the spec text, not tested.

---

## 3. The proposed extension table: evidence per row, and where it conflicts with Unitree's framework

### Takeaway
- **Prior art exists for every row**, mostly from 2026-10/11 agentic-robotics papers plus standard ROS 2 tooling.
- **The deepest conflict is philosophical.** Unitree's premise is "No data collection or training: just write a skill". Rows 5–8 (ACT/GR00T, residual RL, DAgger datasets, sim + RL post-training) introduce trained artifacts and shared infrastructure, which the "self-contained, no dependency between skills, offline tests with no hardware and no network" conventions do not accommodate.
- **Rows 1–4 are compatible** if the structured fields live in body or sidecar files and the ROS 2 / OpenArm controller stack is treated as a site "driver/runtime" outside the skills. Unitree already does this: household `--driver site_r1d:create_driver`, and chess `third_party/robot_runtime` as "the only process that sends commands".

### Cited Findings

#### Row 1: Skill Definition, SKILL.md → add task conditions, execution flow, completion conditions
- **Unitree already has these in prose:**
  - "Before motion" (preconditions such as `robot_ready: true`) and "Operation" (flow).
  - `references/task.md` "Decision points" and "Completion".
  - Per-sub-skill "Preconditions" and "How it is judged" in the bathroom catalog.
  - Per-step "Check in the image afterwards" (microwave).

  — [task.md](https://github.com/unitreerobotics/unitree_robotskills/blob/main/skills/r1d-open-curtain/references/task.md); [skills.md](https://github.com/unitreerobotics/unitree_robotskills/blob/main/skills/r17a-bathroom-tidy/docs/skills.md); [microwave SKILL.md](https://github.com/unitreerobotics/unitree_robotskills/blob/main/skills/r1d-microwave-bread/SKILL.md)
- **SkiROS2 [older: 2023]:** skills are behavior-tree groups with pre-, hold- and post-conditions. The planner's PDDL domain is generated from the world model, and plans are converted into executable BTs. — [arXiv 2306.17030](https://arxiv.org/abs/2306.17030); [RVMI/skiros2](https://github.com/RVMI/skiros2)
- **FEIJOA (arXiv 2611.04080, 2026-11-02):** an "embodiment-aware harness checks each skill's preconditions, samples base poses from which the target is reachable, and verifies the skill's effect from observations before and after execution". — [arXiv](https://arxiv.org/abs/2611.04080)
- **DiMuRe (arXiv 2611.04226, 2026-11-03)** "uses phase-specific evidence and method preconditions to select program reuse or predefined recovery skills". — [arXiv](https://arxiv.org/abs/2611.04226)
- **StateSkill-Agent (arXiv 2610.14601, 2026-10-10, just before the window)** models a skill as a finite-state machine: "a skill is organized around a set of task-progress states, state transitions, and state-conditioned guidance". — [arXiv](https://arxiv.org/abs/2610.14601)
- **Why completion conditions need evidence:**
  - LEAF (arXiv 2611.36670, 2026-11-26) found that agents "rarely restore undone subgoals and often rationalize subtle anomalies into false completion claims". — [arXiv](https://arxiv.org/abs/2611.36670)
  - Unitree's equivalent rules: "Never report success without a recent image that shows it". Bathroom-tidy warns: "The 2026-11-26 runs include two where all five items were placed and the log said otherwise." — [microwave SKILL.md](https://github.com/unitreerobotics/unitree_robotskills/blob/main/skills/r1d-microwave-bread/SKILL.md); [bathroom SKILL.md](https://github.com/unitreerobotics/unitree_robotskills/blob/main/skills/r17a-bathroom-tidy/SKILL.md)
- **RESET (arXiv 2611.31894, 2026-11-24, v3 2026-12-07)** derives "a frozen read-only criterion from one demonstration" as the success definition. — [arXiv](https://arxiv.org/abs/2611.31894)
- **Task2Hand (arXiv 2611.27967, 2026-11-20)** routes candidates through gates. "Each gate returns a status and an evidence record; on failure, the Skill records the earliest blocker". — [arXiv](https://arxiv.org/abs/2611.27967)
- **Conflict:** only with *where* the fields go. Frontmatter is closed (see Q2). There is no conceptual conflict.

#### Row 2: Execution tools, Python → ROS 2 Action/Service
- **Unitree tools are "Scripts, CLIs, a local service or MCP tools"** with "bounds". Control goes through Unitree SDK2/DDS. The household contract (preview → execute with single-use IDs, latched stop, outcomes `executed/blocked/stopped/unknown`) is a custom protocol over a Unix socket. — [skill-conventions.md](https://github.com/unitreerobotics/unitree_robotskills/blob/main/docs/skill-conventions.md); [controller.md](https://github.com/unitreerobotics/unitree_robotskills/blob/main/skills/r1d-open-curtain/references/controller.md)
- **ros2-skill** exposes ROS 2 services, actions, ros2_control controllers and bags to an Agent-Skills agent through one JSON CLI (`ros2_cli.py`). — [ros2-skill SKILL.md](https://github.com/adityakamath/ros2-skill/blob/main/SKILL.md)
- **Nav2 precedent [older, long-standing]:** recovery behaviours are ROS 2 **action servers** hosted by `behavior_server` (Spin, BackUp, DriveOnHeading, Wait, AssistedTeleop as `nav2_msgs::action::*`), sequenced by BehaviorTree.CPP. — [Nav2 detailed BT walkthrough](https://docs.nav2.org/behavior_trees/overview/detailed_behavior_tree_walkthrough.html); [nav_to_pose_recovery](https://docs.nav2.org/behavior_trees/trees/nav_to_pose_recovery.html)
- **LEAF** "supports interchangeable agent and robot harnesses above one MCP interface". — [arXiv 2611.36670](https://arxiv.org/abs/2611.36670)
- **OpenArm ROS 2.** `enactic/openarm_ros2` ("ROS2 packages for OpenArm"; created 2025-02-07, pushed 2026-12-08) ships `openarm_bringup/config/controllers/openarm_bimanual_controllers.yaml`. It sets `update_rate: 750` and defines `joint_state_broadcaster`, left/right `forward_position_controller` and `forward_velocity_controller` (ForwardCommandController), `joint_trajectory_controller`, and `gripper_controller` (JointTrajectoryController). — [controllers yaml](https://github.com/enactic/openarm_ros2/blob/main/openarm_bringup/config/controllers/openarm_bimanual_controllers.yaml); [repo](https://github.com/enactic/openarm_ros2)
- **Conflicts:**
  1. Unitree's "Skills do not depend on each other: each manages its own dependencies" clashes with a shared ROS 2 workspace and controller manager. Their workaround is a shared site driver/service started "from any one skill directory".
  2. Unitree's read-only `preview` (validate IK, limits and clearance, then return a single-use plan ID) has no native ROS 2 action equivalent. It would need a separate service or a `dry_run` goal field.
  3. "Tests: Offline checks that need no hardware and no network" requires mock hardware (e.g. ros2_control mock components). This is an inference; no source was checked for it.

  — [skill-conventions.md](https://github.com/unitreerobotics/unitree_robotskills/blob/main/docs/skill-conventions.md); [controller.md](https://github.com/unitreerobotics/unitree_robotskills/blob/main/skills/r1d-open-curtain/references/controller.md)

#### Row 3: Perception, RGB/OpenCV → RGB-D, point cloud, tactile
- **Unitree perception is mostly RGB read directly by the model.** But:
  - household `project` returns a `base_link` point "if depth is available";
  - navigation records raw lidar point clouds (`NAVI_LIDAR_RECORD=1`);
  - marker-sort triangulates a cap from two views;
  - grip success is inferred from gripper opening and torque tables.

  — [tools.md](https://github.com/unitreerobotics/unitree_robotskills/blob/main/skills/r1d-open-curtain/references/tools.md); [navigation README](https://github.com/unitreerobotics/unitree_robotskills/blob/main/skills/g1d-r1d-navigation/README.md); [marker-sort SKILL.md](https://github.com/unitreerobotics/unitree_robotskills/blob/main/skills/r17a-marker-sort/SKILL.md)
- **FEIJOA** "queries a grounding tool over a posed RGB-D scan". — [arXiv 2611.04080](https://arxiv.org/abs/2611.04080)
- **Skeptic (arXiv 2611.33560, 2026-11-25):** "A grounded event log reports action effects and object end states from depth images and proprioception, separating sensor observations from inferred diagnoses." — [arXiv](https://arxiv.org/abs/2611.33560)
- **Task2Hand:** "Dense simulated tactile input more than halves the cylinder drop rate". — [arXiv 2611.27967](https://arxiv.org/abs/2611.27967)
- **MOTIO (arXiv 2610.33446, 2026-10-24)** realizes agent programs through "existing whole-body, inverse-kinematics, and dexterous-hand interfaces". — [arXiv](https://arxiv.org/abs/2610.33446)
- **Conflict:** none structurally. Tactile arrays and point clouds are not directly readable by an LLM, so tools must reduce them to compact JSON. Unitree already does this for measured values ("Keep measured values short: long floats waste model tokens"). — [results.py](https://github.com/unitreerobotics/unitree_robotskills/blob/main/skills/r1d-microwave-bread/src/motion/results.py)

#### Row 4: Motion, FK/IK/Servo → OpenArm controller, admittance
- **Unitree skills each ship their own motion stack.** Examples: `src/ik/kinematics.py` (marker-sort, g1d-fold-cloth), `src/robot/servo_runtime.py`, `dds_io.py`. Chess preflight "checks only IK, joint limits, the table, and the tool envelope … there is no collision detection for the whole arm, between the two arms". — [git tree API](https://api.github.com/repos/unitreerobotics/unitree_robotskills/git/trees/main?recursive=1); [r1d-chess SKILL.md](https://github.com/unitreerobotics/unitree_robotskills/blob/main/skills/r1d-chess/SKILL.md)
- **ros2_controllers `admittance_controller`** does zero-force control from a force measured at the TCP. It requires a kinematics plugin and an end-effector gravity-compensation configuration, and it is chainable (ChainedControllerInterface) in front of other controllers. I read this from the search-result summary of the official doc page, not the full page. — [control.ros.org admittance_controller](https://control.ros.org/iron/doc/ros2_controllers/admittance_controller/doc/userdoc.html)
- **OpenArm's shipped bimanual controller config contains no admittance controller** (see Row 2 list). — [controllers yaml](https://github.com/enactic/openarm_ros2/blob/main/openarm_bringup/config/controllers/openarm_bimanual_controllers.yaml)
- **Conflict:** under Unitree's convention every skill owns its motion code. A shared OpenArm controller layer (JTC, admittance) belongs in a site runtime outside `skills/`, with skills declaring it in `compatibility` (e.g. "requires controller X"). Admittance needs force sensing at the TCP; I did not verify whether the team's OpenArm/O6 setup provides it.

#### Row 5: Manipulation, scripted → scripted + ACT/GR00T
- **Unitree is training-free by design:** "No data collection or training". — [GitHub API description](https://api.github.com/repos/unitreerobotics/unitree_robotskills); [README @ bb9e32e](https://github.com/unitreerobotics/unitree_robotskills/blob/bb9e32e/README.md)
- **DiMuRe** lists "bounded vision-language-action (VLA) grasping" among its *predefined recovery skills*, next to program reuse and MLLM corrective code. — [arXiv 2611.04226](https://arxiv.org/abs/2611.04226)
- **Cracking Mobile Manipulation (arXiv 2610.19600, 2026-10-14)** found that "a pretrained subtask VLA achieves 80% success rate on atomic manipulation tasks but only 19% when these skills are composed". Agentic interventions around a fixed VLA raise RoboCasa365 success from 19% to 47%, and to 49% on held-out seeds. — [arXiv](https://arxiv.org/abs/2610.19600)
- **Recova (arXiv 2610.01178) [older: 2026-10-01]** keeps separate task and recovery policies. "Physical rollouts and human demonstrations are routed to the corresponding policy for DAgger training". — [arXiv](https://arxiv.org/abs/2610.01178)
- **MOTIO:** "Agent-generated skills additionally supervise BC/DAgger distillation into one shared reference policy". — [arXiv 2610.33446](https://arxiv.org/abs/2610.33446)
- **NVIDIA GR00T workflow:** an `mcap-to-lerobot` CLI converts recorded MCAP sessions into a LeRobot dataset for GR00T fine-tuning. Read from the search summary of the NVIDIA doc page. — [NVIDIA docs](https://docs.nvidia.com/learning/physical-ai/gr00t-e2e-workflow/latest/real-robot-workflow/real-data-export.html)
- **Conflict: yes.**
  - It contradicts Unitree's core premise.
  - Checkpoints (GBs) and GPU/policy servers do not fit "self-contained", git-tracked skills or "offline tests with no hardware and no network".
  - The fix is to keep a pointer file (checkpoint ID and hash, obs/action spec) in the skill and the weights in a registry.

#### Row 6: Recovery, hand-written rules → rule-based + residual RL
- **Unitree's recovery is rules plus bounded commands.** `graph.recover_options` is "covered by unit tests", and the LLM "can only choose among the options the rules allow". — [workflow.md](https://github.com/unitreerobotics/unitree_robotskills/blob/main/skills/r17a-bathroom-tidy/docs/workflow.md)
- **Towards Agentic Robots survey (arXiv 2610.20442, v1 2026-10-14, v2 2026-12-03)** cites ReCoVLA, which "trains failure-specific residual RL policies on top of a frozen base VLA", as a learned-recovery example in its "Monitoring and Recovery" harness category. — [arXiv HTML v2](https://arxiv.org/html/2610.20442v2)
- **Residual Learning Allocation (arXiv 2611.25320, 2026-11-19):** "the phase in which the base policy fails is not necessarily the phase in which a correction most improves task completion". In bimanual assembly, "completion-gain estimates were positive only for insertion and release". — [arXiv](https://arxiv.org/abs/2611.25320)
- **Older background:**
  - Res-HIL (arXiv 2609.30023) **[older: 2026-09-24]**: human-guided residual RL on a frozen imitation policy for contact-rich dexterous tasks. — [arXiv](https://arxiv.org/abs/2609.30023)
  - ReSYNC (arXiv 2606.18328) **[older: v1 2026-06-16, v2 2026-10-08]** uses RL to learn recoveries and then distils relational predicates. "training a separate policy for every distinct failure mode is highly inefficient". — [arXiv](https://arxiv.org/abs/2606.18328)
- **Conflict:** partial. Residual RL brings in trained artifacts (see Row 5). It is compatible with Unitree's guard rules if each learned recovery is wrapped as a *bounded tool* with preconditions, attempt caps and verification.

#### Row 7: Experience, lessons/logs → MCAP, LeRobot, DAgger
- **Unitree:**
  - "Run records: keep the images, decisions and results of each run";
  - curated prose lessons;
  - the gomoku JSON experience store admits **only verified successes** ("Failed, unverified or plan-only data stays only in the runtime logs").

  — [skill-conventions.md](https://github.com/unitreerobotics/unitree_robotskills/blob/main/docs/skill-conventions.md); [gomoku experience.md](https://github.com/unitreerobotics/unitree_robotskills/blob/main/skills/g1d-gomoku/docs/experience.md)
- **AIRoA MoMa (arXiv 2611.40310, 2026-11-30):** "We record the order and outcome of each step so users can select individual steps while retaining their task context. We release rebake, which converts ROS recordings into LeRobot episodes". The data was collected over 80,000 h with 56 HSRs. — [arXiv](https://arxiv.org/abs/2611.40310)
- **OpenTau `convert_ros_to_lerobot.py`** maps ROS topics to LeRobot features. Each bag is one episode, and `metadata.yaml` carries the task name. Read from the search summary. — [OpenTau docs](https://opentau.readthedocs.io/en/stable/tutorials/ros_conversion.html)
- **Recova:** DAgger routing (above). **LEAF:** "Retaining interaction history consistently outperforms memory-free retries". — [arXiv 2610.01178](https://arxiv.org/abs/2610.01178); [arXiv 2611.36670](https://arxiv.org/abs/2611.36670)
- **Skeptic** separates which lessons enter the shared library. "Verified promotion adds a development-success requirement on the source program to the existing independent reproduction check." — [arXiv 2611.33560](https://arxiv.org/abs/2611.33560)
- **The survey's Memory category** includes HARBOR, which "retains code, videos, and logs from tuning trials and retrieves recurring lessons", and RoboLineage, which "stores rollouts, reviews, dataset decisions, training runs, and deployment recommendations as typed artifacts". Per the WebFetch summary of the survey. — [arXiv HTML v2](https://arxiv.org/html/2610.20442v2)
- **Conflict: mild.**
  - DAgger needs failures and interventions, but Unitree's experience contract deliberately keeps those *out* of the experience store. So "datasets" and "experience/lessons" must be separate stores with different admission rules.
  - MCAP/LeRobot volumes cannot live in a git-tracked skill. Unitree keeps runtime outputs in `runs/` and `state/` or an external workspace, and declares "Write only to the workspace during operation". — [gomoku SKILL.md](https://github.com/unitreerobotics/unitree_robotskills/blob/main/skills/g1d-gomoku/SKILL.md)

#### Row 8: Skill improvement, manual → simulation + RL post-training
- **Unitree improves skills manually.** The bathroom loop is: "reproduce offline from a recording (`scripts/offline/`), add a regression test …, pass `scripts/check.sh`, verify on the robot with a look-only pass, then one item, then a full run". "One change per trial." Some skills have simulation or offline preview (`r1d-fold-clothes/src/robot/simworld.py`, `g1d-draw/src/simulation.py`; sandwich: "Simulation and offline preview need no hardware"). — [bathroom SKILL.md](https://github.com/unitreerobotics/unitree_robotskills/blob/main/skills/r17a-bathroom-tidy/SKILL.md); [r1d-sandwich SKILL.md](https://github.com/unitreerobotics/unitree_robotskills/blob/main/skills/r1d-sandwich/SKILL.md)
- **RESET:** "evolve modular white-box task graphs and skill code from per-node failure evidence (Self-improve); deploy frozen code on real robots with zero runtime LLM calls". It reaches 97% in simulation on unseen layouts and "succeed[s] in 80% of 280 trials" on 4 real robots. — [arXiv 2611.31894](https://arxiv.org/abs/2611.31894)
- **PyRUA-Dex (arXiv 2611.33144, 2026-11-24, v2 2026-12-09):** "multiple agents explore in parallel for task skills … a distilling agent condenses the successful attempts into a task library and one program. During refinement, this program is improved through randomized layouts". It scores 72.9 on the Bench2Dex leaderboard and 81.0% on DexJoCo. Real dexterous bimanual results are 86/110 and 47/80. — [arXiv](https://arxiv.org/abs/2611.33144)
- **Recova** "jointly develops task execution and recovery in a reconstructed digital twin, then verifies and refines both through real-world experience". — [arXiv 2610.01178](https://arxiv.org/abs/2610.01178)
- **Conflict:** philosophical (training) and practical. Simulation assets and RL configs are large shared infrastructure. Unitree's "untested → promoted after it has worked on the robot" status rule is directly reusable as the admission gate after sim training.

### Inferences
Summary of conflicts with Unitree's framework (my assessment):

| Row | Fits Unitree as-is? | Main friction | Resolution pattern |
|---|---|---|---|
| 1 SKILL.md + conditions/flow/completion | Yes (already in prose) | Frontmatter is closed | Fixed body headings + sidecar `skill.yaml` |
| 2 ROS 2 Action/Service | Mostly | "No dependency between skills", preview semantics | Shared site runtime outside `skills/`; preview as a service or dry-run |
| 3 RGB-D / point cloud / tactile | Yes | LLM cannot read raw arrays | Tools return compact, unit-named JSON |
| 4 OpenArm controller / admittance | Partly | Each skill owns IK/servo in Unitree | Controllers in runtime; skills declare via `compatibility` |
| 5 + ACT/GR00T | **No (premise)** | Training, weights, GPU, offline tests | Policy pointer file + registry; policy wrapped as a bounded tool |
| 6 + residual RL recovery | Partly | Trained artifacts | Recovery tool with preconditions, caps, verification |
| 7 MCAP / LeRobot / DAgger | Partly | Experience store excludes failures; size | Separate `runs/` → `datasets/` pipeline vs curated `experience/` |
| 8 sim + RL post-training | **No (premise)** | Large sim infra | Sim tasks referenced by ID; admission gate on robot |

- Unitree's guard rules carry over unchanged to learned components: re-observe before any retry, never resend the same command, same-failure-twice → stop, never loosen thresholds. They are cheap, model-agnostic and directly answer LEAF's finding that memory-free retries underperform.

### Gaps
- I found no published framework that combines *Agent Skills packaging* with *ROS 2 actions*, *learned policies* and *residual-RL recovery* in one convention. Each row's evidence comes from a different project.
- OpenArm F/T sensing and admittance support were not verified. Only the shipped controller YAML was checked.
- The control.ros.org admittance details and the NVIDIA/OpenTau converter details come from search summaries of official pages, not full reads.

---

## 4. Recent work (2026-10-13 to 2026-12-13): skill manifests and packages, recovery-skill taxonomies, per-task vs per-capability library organization

### Takeaway
- **Recovery has a recent research cluster** (DiMuRe, LEAF, Skeptic, RoboFailAtlas, Cracking Mobile Manipulation, FEIJOA). It converges on four ideas:
  1. diagnose with grounded evidence;
  2. select a recovery by preconditions from a *small leveled set*: reuse or retry, adapt, restore state, learned recovery, replan or regenerate code, human;
  3. verify locally after every attempt;
  4. admit new skills or lessons only with verified evidence.
- **Skill packaging is converging on the "Skill = instructions + tools + evidence/gates" form** (Unitree, Task2Hand, RESET, PyRUA-Dex).
- **Libraries are organized per task at the entry level, with per-embodiment skill functions underneath.** Code is reused across similar arms and rewritten for different hands (RESET).

### Cited Findings

#### Skill packages and manifests (recent)
- **Unitree RobotSkills (repo created 2026-10-28; Agent Skills adoption stated 2026-12-11):** see Q1. — [repo](https://github.com/unitreerobotics/unitree_robotskills)
- **Task2Hand (arXiv 2611.27967, 2026-11-20)** — [arXiv](https://arxiv.org/abs/2611.27967)
  - Describes itself as "a Skill: a specification package that turns a functional manipulation brief into a parameterized hand model and routes every candidate through cost-ordered contact, dynamics, and learning gates".
  - "The agent generates, validates, and trains autonomously within declared bounds, and escalates trade-offs, plateaus, and conflicting evidence to a human".
  - "Accepted candidates pack with URDF/MJCF, metrics, checkpoints, and a provenance manifest".
  - "the Skill path preserves capture at 164/165 trials while the path without the Skill degrades to 14/165".
- **RESET (arXiv 2611.31894, 2026-11-24):** modular white-box task graphs plus skill code; a frozen read-only success criterion; a verified world shared across robots. — [arXiv](https://arxiv.org/abs/2611.31894)
- **PyRUA-Dex (arXiv 2611.33144, 2026-11-24):** produces "a task library and one program" per task, for dexterous bimanual hands. — [arXiv](https://arxiv.org/abs/2611.33144)
- **MOTIO (arXiv 2610.33446, 2026-10-24):** an "agentic skill-engineering system" that turns human videos, 3D assets, motion references and "reusable robot skills into executable humanoid loco-manipulation programs", with "human validation" and "timestamped first approvals". — [arXiv](https://arxiv.org/abs/2610.33446)
- **Towards Agentic Robots: Model, Data, Environment, and Harness (arXiv 2610.20442, 2026-10-14, v2 2026-12-03)** — [arXiv](https://arxiv.org/abs/2610.20442); [HTML v2](https://arxiv.org/html/2610.20442v2)
  - 17 categories in 4 domains. Harness = Orchestration, Memory, Monitoring and Recovery, **Skills**, Infrastructure, Layered Systems.
  - The Skills category "Creates, validates, retains, revises, or retires reusable procedural knowledge and executable behaviors".
  - Monitoring and Recovery assesses "progress, completion, failure, or constraints" and organizes "corrective responses".
- **Background:**
  - A Systematic Survey of Agentic Skills (arXiv 2608.29596) **[older: 2026-08-30, v2 2026-09-28]** describes a nine-stage skill lifecycle: discovery, authoring and representation formats, memory storage, retrieval and routing, composition and orchestration, execution and repair, lifelong adaptation, evaluation, security governance. — [arXiv](https://arxiv.org/abs/2608.29596)
  - SkiROS2 **[older: 2023]**, see Row 1. — [arXiv 2306.17030](https://arxiv.org/abs/2306.17030)

#### Recovery taxonomies and failure → recovery selection (recent unless marked)
- **DiMuRe (arXiv 2611.04226, 2026-11-03)** — [arXiv](https://arxiv.org/abs/2611.04226)
  - "Disturbances can invalidate the conditions required by a robot's next action even when much of its task program remains useful."
  - The levels are: (1) **program reuse**; (2) **predefined recovery skills** "including bounded VLA grasping"; (3) after the program exits, an MLLM "can generate corrective code from images and execution feedback".
  - "Local verification checks the outcome of each recovery attempt."
  - Results on the new LIBERO-Disturb benchmark: 77.65% (local) / 81.90% (full) vs 58.68% for the original program.
- **Cracking Mobile Manipulation (arXiv 2610.19600, 2026-10-14)** — [arXiv](https://arxiv.org/abs/2610.19600)
  - Three failure regimes: "task planning, navigation and base positioning, and local manipulation".
  - Four interventions: "demonstration-based planning guidance, adaptive visual memory, accessibility-aware base adjustment, and local end-effector adjustment".
- **LEAF (arXiv 2611.36670, 2026-11-26)** — [arXiv](https://arxiv.org/abs/2611.36670)
  - The evaluator separates "clean success, in-attempt repair, and cross-attempt recovery against memory-free controls".
  - "causal diagnosis [is] the primary bottleneck for frontier agents".
- **RoboFailAtlas (arXiv 2611.41560, 2026-11-30)** — [arXiv](https://arxiv.org/abs/2611.41560)
  - A failure taxonomy of "36 failure types, 15 failure outcomes, and three recovery states to characterize what goes wrong, which task conditions remain unmet, and whether the policy recovers".
  - 124,354 trajectories over 85 tasks.
  - Event-level annotations link "each temporally localized failure event to its atomic-action segments and visual evidence".
- **Skeptic (arXiv 2611.33560, 2026-11-25)** — [arXiv](https://arxiv.org/abs/2611.33560)
  - Failure mode studied: "an agent treats an unsuccessful program as evidence that the task is physically impossible".
  - "measured action outcomes … guide repair and measured task success … govern skill admission".
  - Result: false-impossibility judgments fall from 19.5 to 8.5 per campaign.
- **FEIJOA:** 35 of 50 real Spot trials succeeded. "17 of these successes follow recovery from a failed tool call or verification check", and 13 of the 15 failures came from physical skills. — [arXiv 2611.04080](https://arxiv.org/abs/2611.04080)
- **Background (labelled):**
  - LIBERO-RECOVER (arXiv 2609.05178) **[older: v1 2026-09-04, v4 2026-11-03]** defines four recovery levels: "(1) Action Retry, (2) Action Adaptation, (3) Object State Recovery, and (4) Environmental Recovery". — [arXiv](https://arxiv.org/abs/2609.05178)
  - Recova **[older: 2026-10-01]**: "monitors progress, invokes a learned or programmatic recovery, verifies scene restoration, and resumes execution. When no suitable recovery is available, a human demonstration resolves the failure and enters the learning loop". Human intervention fell "from 87.5% to 0%" over four rounds. — [arXiv](https://arxiv.org/abs/2610.01178)
  - Nav2 **[older, standard]**: `RecoveryNode` plus a `RoundRobin` over {clear costmaps, Spin, Wait, BackUp}. — [Nav2 docs](https://docs.nav2.org/behavior_trees/overview/detailed_behavior_tree_walkthrough.html)
- **Survey (2610.20442) recovery mechanisms:** replanning after failed verification (ActionReasoning 2.0), re-perception (Robo-Harness K1, HINT, VAP-TAMP), learned recovery (ReCoVLA residual RL), human help (WCM, Hi Robot). Per the WebFetch summary, retry is not named as a separate category. — [arXiv HTML v2](https://arxiv.org/html/2610.20442v2)
- **Unitree recovery vocabulary in practice**, grouped. The grouping is mine; the actions are quoted in Q1.
  - re-observe ("look again", recapture);
  - bounded retry (×1);
  - adjust parameters (adjust XY ≤3, adjust_pitch ≤2, adjust_z, rotated grasp);
  - re-stage or relocate object (restage, relocate, pull_closer, push aside);
  - reposition base ("Drive 0.1 to 0.2 m nearer");
  - restore object state (reseat, putdown + regrasp);
  - retreat or reset (retract, park, go_home);
  - defer or reorder (defer to end);
  - ask a human (reset cup, set plate right, turn cleanser);
  - stop item or stop run (exception, workflow abort).

  — [workflow.md](https://github.com/unitreerobotics/unitree_robotskills/blob/main/skills/r17a-bathroom-tidy/docs/workflow.md); [marker-sort SKILL.md](https://github.com/unitreerobotics/unitree_robotskills/blob/main/skills/r17a-marker-sort/SKILL.md); [r1d-chess SKILL.md](https://github.com/unitreerobotics/unitree_robotskills/blob/main/skills/r1d-chess/SKILL.md); [microwave SKILL.md](https://github.com/unitreerobotics/unitree_robotskills/blob/main/skills/r1d-microwave-bread/SKILL.md)

#### How libraries are organized (per task vs capability vs embodiment)
- **Unitree:** top level per *robot × task*, with the same task duplicated per robot. Inside a skill: per-verb modules (household) or a capability catalog (bathroom: Manipulation / Perception / Checks and verdicts). — [skills/ tree](https://github.com/unitreerobotics/unitree_robotskills/tree/main/skills); [skills.md](https://github.com/unitreerobotics/unitree_robotskills/blob/main/skills/r17a-bathroom-tidy/docs/skills.md)
- **FEIJOA: per-embodiment skill library.** The paper text surfaced in search reads: "For each robot embodiment e, we define a library of parameterized robot skills", each with preconditions and effects. I did not read the PDF in full. — [arXiv 2611.04080](https://arxiv.org/abs/2611.04080)
- **RESET: reuse across embodiments.** "a robot with similar arms copies 95% of its skill functions unchanged from the source robot, while robots with different arms and hands write their own". — [arXiv 2611.31894](https://arxiv.org/abs/2611.31894)
- **PyRUA-Dex: per-task "task library"** distilled from parallel exploration. — [arXiv 2611.33144](https://arxiv.org/abs/2611.33144)
- **Verb-level primitives:** ART/HPAD (arXiv 2611.24182, 2026-11-18) organizes affordances by "13 atomic action primitives" across 2,137 objects and 80 categories. RoboFailAtlas links failures to "atomic-action segments". — [arXiv 2611.24182](https://arxiv.org/abs/2611.24182); [arXiv 2611.41560](https://arxiv.org/abs/2611.41560)
- **Background:** the skill-grounding paper (arXiv 2606.07999) **[older: 2026-06]** uses an ontology linking skills, capabilities, embodiments and primitives. Taken from the search summary; not verified. — [arXiv 2606.07999](https://arxiv.org/abs/2606.07999)

### Inferences
A merged recovery taxonomy for the OpenArm + O6 library. Categories R0–R10 are synthesized from Unitree, LIBERO-RECOVER, DiMuRe, Recova, LEAF and the survey; the source column shows where each comes from.

| ID | Category | Typical triggers (enumerated codes) | Example actions | Source precedent |
|---|---|---|---|---|
| R0 | Re-perceive | `NOT_SEEN`, `STALE_FRAME`, low confidence, object moved | new view, re-scan, invalidate memory | Unitree "look again", memory invalidation; survey re-perception |
| R1 | Retry (bounded, same params) | transient: `TIME_LIMIT`, `SLIPPED` (once) | rerun step once | Unitree retries=1; LIBERO-RECOVER L1 |
| R2 | Adapt parameters / re-grasp | `GRASP_EMPTY`, offset > tol, bad contact (tactile) | adjust XY/pitch/z, rotate grasp, change synergy | Unitree adjust ≤3; LIBERO L2 |
| R3 | Re-stage object / reposition base | `UNREACHABLE`, `NO_PLAN`, `LIMIT` | restage, relocate, push aside, base nearer | Unitree restage/relocate; Cracking-MM base adjustment |
| R4 | Restore object state | object tilted, dropped on table, in-hand pose wrong | reseat, put-down + regrasp, in-hand regrasp | Unitree reseat2/putdown; LIBERO L3 |
| R5 | Retreat / safe reset | `FAULT`, `CONTACT`, unknown outcome | retract, park, go_home, open hand only if evidence | Unitree retract/park; safety.md |
| R6 | Defer / reorder | `NO_PLAN` with other items pending | move item to end once | Unitree defer-to-end |
| R7 | Learned recovery policy | class with trained recovery | residual RL / VLA bounded grasp | Recova; DiMuRe; ReCoVLA (survey) |
| R8 | Replan / regenerate | program-level precondition broken | LLM replans remaining steps / corrective code | DiMuRe level 3; survey replanning |
| R9 | Ask human | needs-person states (`NEEDS_CONFIRMATION`, knocked over, unsupported pose) | request reset or confirmation; log as DAgger demo | Unitree "ask a person"; Recova human demo |
| R10 | Abort | program exception, controller lost, overheat | stop run, park if controller alive | Unitree workflow abort |

Guards that apply to every category (from Unitree):
- verify locally after each attempt;
- same symptom twice → stop and re-diagnose;
- never loosen a threshold to force a plan;
- never blindly resend execute or reuse tokens;
- inspect pose and held object after any interruption.

### Gaps
- I found no recent paper that defines a *manifest schema* with explicit verb/object/embodiment fields. The search summary said the same, and none of the abstracts I fetched define one.
- The survey's §7.4 "Skills" section could not be read: two WebFetch passes over the HTML did not reach it.
- Several 2026-10/11 recovery papers were read at abstract level only. Their internal taxonomies (e.g. DiMuRe's "phase-specific evidence", RoboFailAtlas's 36 types) are not enumerated here.
- "Uni-Skill: self-evolving skill repository" appeared in search, but I could not confirm its arXiv ID or date.

---

## 5. Objective synthesis: what a skill storage and definition convention for OpenArm + O6 could look like (folder layout, SKILL.md, recovery categories, per-task organization)

### Takeaway
A proposal, all inference:
- Keep **Unitree's per-task Agent-Skills packages** as the LLM-facing entry points: `skills/<embodiment>-<verb>-<object>/`, a spec-compliant `SKILL.md`, `safety.md`, offline tests.
- Add a **machine-readable sidecar contract** (`skill.yaml`) for conditions, steps, completion, recovery map, tools, policies, data and evaluation.
- Move the **shared OpenArm/O6 runtime** (ROS 2 controllers, admittance, hand driver, policy servers) and **shared recovery tools** out of `skills/` into versioned packages that skills declare as dependencies.
- Keep **three separate data stores**: raw runs (MCAP), training datasets (LeRobot, including failures and interventions for DAgger), and curated experience/lessons (verified only).

### Cited Findings
- **Facts this design rests on:**
  - The Agent Skills frontmatter is closed: optional fields are only license, compatibility, metadata and allowed-tools. `metadata` is string→string. — [spec](https://agentskills.io/specification); [skill-conventions.md](https://github.com/unitreerobotics/unitree_robotskills/blob/main/docs/skill-conventions.md)
  - Unitree's shared site driver/runtime pattern for skills that share hardware. — [controller.md](https://github.com/unitreerobotics/unitree_robotskills/blob/main/skills/r1d-open-curtain/references/controller.md); [r1d-chess SKILL.md](https://github.com/unitreerobotics/unitree_robotskills/blob/main/skills/r1d-chess/SKILL.md)
  - Unitree's generated sub-skill catalog with status legend and evidence counts. — [skills.md](https://github.com/unitreerobotics/unitree_robotskills/blob/main/skills/r17a-bathroom-tidy/docs/skills.md)
  - The gomoku experience contract: verified-only, binding digest, evidence paths, unit-bearing fields. — [gomoku experience.md](https://github.com/unitreerobotics/unitree_robotskills/blob/main/skills/g1d-gomoku/docs/experience.md)
  - Microwave's enumerated `ToolResult` codes. — [results.py](https://github.com/unitreerobotics/unitree_robotskills/blob/main/skills/r1d-microwave-bread/src/motion/results.py)
  - Skeptic's verified-promotion admission rule. — [arXiv 2611.33560](https://arxiv.org/abs/2611.33560)
  - Task2Hand's gate status + evidence record + provenance manifest. — [arXiv 2611.27967](https://arxiv.org/abs/2611.27967)
  - AIRoA MoMa's per-step order and outcome in ROS → LeRobot conversion. — [arXiv 2611.40310](https://arxiv.org/abs/2611.40310)
  - RESET's per-embodiment rewrite of skill functions for different hands. — [arXiv 2611.31894](https://arxiv.org/abs/2611.31894)

### Inferences
**(a) Proposed tree.**
```text
openarm_skills/
├── README.md  README.zh-TW.md
├── docs/skill-conventions.md          # team rules (adapted from Unitree's)
├── registry/
│   ├── index.yaml                     # GENERATED: every skill → version, status, embodiment, verbs, objects, evidence
│   ├── failure_codes.yaml             # enumerated failure codes (no NL string matching)
│   └── recovery_taxonomy.yaml         # R0–R10 categories + guard rules
├── runtime/                           # NOT a skill; versioned, shared
│   ├── oa6_bringup/                   # ros2_control: JTC, forward cmd, admittance (if F/T), O6 hand driver
│   ├── oa6_tools/                     # ROS 2 actions/services: observe, preview(dry_run), execute, stop, park
│   └── policy_servers/                # ACT / GR00T / residual-RL servers; load by checkpoint id
├── recovery/                          # shared recovery TOOLS (verb-level), each with its own contract
│   ├── reperceive/  regrasp-o6/  reseat/  restage/  retract-park/  ask-human/
├── skills/                            # LLM-facing task skills (Agent Skills format)
│   └── oa6r-pour-water/               # <embodiment>-<verb>-<object>
│       ├── SKILL.md  SKILL.zh-TW.md   # spec-compliant frontmatter; fixed body headings
│       ├── skill.yaml                 # canonical machine-readable contract (see b)
│       ├── safety.md  README.md
│       ├── references/ task.md tools.md lessons.md  # lessons = rules the code enforces
│       ├── config/ scene.yaml steps.yaml calib.example.json   # unit-suffixed params
│       ├── policies/ act.yaml gr00t.yaml residual.yaml        # POINTERS (ckpt id+sha, obs/action spec), no weights
│       ├── sim/ isaaclab_task.yaml                            # task id, seeds, DR config refs
│       ├── experience/ schema.json template.json              # verified-only store schema
│       ├── scripts/ check.sh preflight.py trial.sh offline/
│       ├── src/ steps/ perception/ (tactile → compact JSON)
│       └── tests/                                             # offline, mock hardware, no network
└── (outside git) workspace/
    ├── runs/<skill>/<run_id>/ run.mcap images/ decisions.jsonl meta.json   # all runs incl. failures
    ├── datasets/<skill>/lerobot_v3/ (success + failure + intervention episodes, step outcome labels)
    └── experience/<skill>/ context.json binding.json records.json           # verified successes only
```

**(b) `skill.yaml` contract fields** (sidecar; SKILL.md frontmatter keeps `metadata.contract: "skill.yaml"` and `metadata.version`):
```yaml
schema: oa6-skill/v1
name: oa6r-pour-water            # == SKILL.md name == directory
version: 0.3.0                   # semver; MAJOR = contract/tool interface change
status: candidate                # untested | offline | candidate | admitted | deprecated  (cf. Unitree ✅🔶⬜❌)
embodiment: {arm: openarm-v2-right, hand: o6-right, sensors: [head_rgbd, wrist_rgb, o6_tactile]}
verbs: [grasp, pour, place];  objects: [bottle, cup]
runtime_requires: [oa6_bringup>=1.2, oa6_tools>=0.4]          # mirrored in `compatibility` text
preconditions: [{id: hand_empty, check: tool:oa6.state.hand_empty}, {id: bottle_visible, check: perception}]
steps:
  - {id: grasp_bottle, tool: oa6.execute/grasp, impl: scripted|act|gr00t, timeout_s: 20,
     success: [tactile_contacts>=3, wrist_img:bottle_in_hand], on_fail: {GRASP_EMPTY: [R0, R2], SLIPPED: [R4]}}
completion: {checks: [head_img:cup_has_water, bottle_upright_on_table], evidence_required: true}
recovery: {limits: {same_failure_max: 2, item_retries: 1}, escalate: R9, abort_on: [FAULT, CONTROLLER_LOST]}
policies: [{id: act-pour-v3, ckpt: "registry://act/pour/v3@sha256:…", obs_spec: …, action_spec: …, bounds: …}]
data: {record: mcap, export: lerobot_v3, keep_failures: true, dagger: true}
evaluation: {sim: {task: Isaac-OA6-PourWater-v0, seeds: "3450-3499"}, real: {trials: 0, success: null, date: null}}
provenance: {source_runs: [], authored_by: [], admitted_on: null}
```

**(c) SKILL.md body headings** (fixed, so they can be generated from or checked against `skill.yaml`): `Safety` (link) · `When to use / not use` · `Preconditions (checked by preflight)` · `Procedure (look/feel between steps)` · `Completion (evidence required)` · `When a step fails (code → recovery → limit)` · `Changing parameters / code` · `Reporting`.

**(d) Naming and versioning.**
- Name pattern: `<embodiment>-<verb>-<object>[-<variant>]`. Embodiment codes, e.g. `oa6r` (right arm + O6) and `oa6b` (bimanual), make the Unitree robot prefix explicit for a modular arm+hand.
- Per-skill semver lives in `metadata.version` and `skill.yaml`, with git tags `skills/<name>/v<semver>`. Unitree lacks this.
- Params are versioned on save, like Unitree's `workflow_history/`.
- Status is promoted only after N real trials with evidence: Unitree's "untested → promoted" rule plus Skeptic-style verified promotion.

**(e) Per-task vs per-capability.**
- Task skills are the LLM entry points; this is cheap progressive disclosure.
- Capability and recovery primitives live once in `runtime/` and `recovery/` as versioned tools. This avoids Unitree's six copies of identical controller docs and verb modules.
- Skill functions are rewritten per hand embodiment, per RESET's finding that different hands "write their own".

### Gaps
- This design has not been validated against the team's existing OpenArm agent code (skill cards, typed results, registry). Mapping it onto that code is a follow-up task, not research.
- Whether harnesses (Claude Code, Codex, DeepSeek-Harness) tolerate extra non-spec files such as `skill.yaml` is assumed from the spec ("Any additional files or directories"), not tested.
