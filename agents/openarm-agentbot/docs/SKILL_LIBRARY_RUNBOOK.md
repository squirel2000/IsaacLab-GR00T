# Skill library runbook: architecture, rules, procedures

How to build, extend, reference and retire skills and policies in `agents/openarm-agentbot`, on any machine, in a
way that tools can check. All commands run from `agents/openarm-agentbot`.

Where the other topics live:

| Topic | Document |
|---|---|
| Running the system (prerequisites, launch, outputs, exit codes, run-time traps) | [`../README.md`](../README.md) |
| Overview, current status, results, roadmap, reports | [`README.md`](README.md) |
| Code map and the call chain of one deployed episode | [`../openarm_agent/README.md`](../openarm_agent/README.md) |
| Data collection with the skills | [`COLLECT.md`](COLLECT.md) |
| Per-milestone design and results | [`milestones/`](milestones/) |

## 0. Five rules

1. **`registry/registry.json` is the single source of truth.** Which version may run, what it was verified with,
   and where the evidence is: only the registry says. Skill cards, prompts and reports are generated from it or cite
   it. They never hold a second copy of the facts.
2. **Admitted nodes are never edited; they get a new version.** A new config, new weights or a new threshold make a
   new `vN+1`, which goes through admission.
3. **Deployed behaviour changes only through admission.** Every new feature ships behind a flag that is off by default
   and reported by `run_config()`. `--registry_strict` refuses runs whose settings or files differ from the admitted
   ones.
4. **The deployed path reads only signals a real robot has.** Simulator ground truth (GT) is only for scoring,
   diagnosis and data collection. `leak-check` enforces this.
5. **Evidence is traceable to seeds.** Every evidence entry has a `split` (dev, admission, ...). Admission counts only
   fresh seeds that were never used to tune anything.

---

## 1. Architecture

<p align="center"><img src="img/skill_library.svg" alt="Skill library: registry, LLM interface layer, admission flow and checks" width="100%"></p>

### 1.1 Layers

| Layer | What it is | Tokens | Registry kind |
|---|---|---|---|
| Skill (scripted) | Tuned SKILLS waypoints, measured place, recovery programs | 0 | `motion`, `grasp`, `place`, `recovery` |
| Policy (learned) | VLA (GR00T N1.7, FluxVLA server), residual-RL grasp | 0 | `policy` (the RL residual is the `artifact` of a `grasp` node) |
| Checks | Deployable verifiers G1/G3/G5, VLA stop rule, perception | 0 | `verifier`, `stop`, `perception` |
| LLM | Repairs failures (only with `--repair`), proposes graph edits, drafts skill cards | > 0 | not a node; defined by prompt modules and tools |

Composition:

| Object | File | Role |
|---|---|---|
| **pipeline** node | `registry.json`, `kind: pipeline` | A bill of materials (BOM): `components`, one node id per slot. The unit of admission. |
| **graph** node + file | `registry/graph_*.json` | Execution graph. Each node is an `op` (handler) with `component`, `args`, `outcomes`. `exec_graph.check_graph` checks structure and BOM. |
| **Deploy pointer** | `registry/DEPLOYED.json` | Which graph and pipeline are deployed, their md5, who chose them and when. Changed by a human only. |

### 1.2 Registry data model

**Node** (full schema at the top of `openarm_agent/registry/skill_registry.py`):

| Field | Rule |
|---|---|
| `id` | `<slot>.v<version>`, e.g. `grasp.mug_r2.v2` |
| `slot` | `<kind>.<name>`, stable across versions; edges attach to slots |
| `status` | `candidate` → `admitted` or `rejected`; `admitted` → `retired` |
| `deployable` | `true` only if it reads deploy-time signals alone (GT verifiers and GT stops are `false`) |
| `config` | Run settings that must match; `match_config` compares them with `run_config()` |
| `artifact` | Weights, calibration files; **always with an md5**; small files in `assets/` (in git) |
| `evidence` | List of evidence entries (below) |
| `note` | One sentence: what it does, why it was retired or rejected |

**Evidence entry:** `run`, `benchmark`, `seeds`, `n`, `pass`, `passed`, `gate`, `report`, `pins` (the other node ids
the run used), **`split`** (section 5).

**Edges:**

| Type | Meaning | Used for |
|---|---|---|
| `REQUIRES` | src needs dst to run | BOM completeness |
| `COUPLED_WITH` | only valid when verified together (e.g. residual grasp ↔ perception) | coverage: every pair inside a BOM needs a passed evidence entry that pins the other |
| `VERIFIED_BY` | src is checked by dst | same as above |
| `CAN_RECOVER` | recovery skill → `failure:<type>` | lookup after failure classification |

`Registry.impact(node_id, bom)` lists the benchmarks to rerun when a node replaces its slot's current node. Example (with `P` and the
environment of section 4): check the deployed graph against the registry and list what replacing one component would cost (an empty
`check_graph` list means it passes; graph v0 has GT edges and is not deployable, v1 onwards are):

```bash
$P - <<'EOF'
import json
from openarm_agent.graph.exec_graph import check_graph, bom_of
from openarm_agent.registry.skill_registry import Registry
reg = Registry("registry/registry.json")
g = json.load(open("registry/graph_pour_water_v3.json"))
print("check_graph:", check_graph(g, reg) or "OK")
print("BOM:", sorted(bom_of(g)))
for j in reg.impact("motion.approach_clear.v2")["jobs"]:
    print("rerun", j["node"], j["seeds"], j["n"])
EOF
```

### 1.3 LLM interface layer (HexaShell-inspired)

| Part | Where | What it does |
|---|---|---|
| Skill cards | `registry/cards/<slot>.md` | One per slot: Judging / Flow / Verified parameters / Common failures and fixes / Typical cost / Evidence. Generated blocks come from the registry; hand-written text cites evidence as `[ev:<run>]` |
| Prompt modules | `openarm_agent/llm/prompts/<surface>/` | A system prompt split into fixed roles `rules / world / api / seeing / acting / checking`; `manifest.json` sets the order; `<role>.<variant>.md` is a variant (e.g. per robot or for deploy mode) |
| Call catalog | `docs/API.md` (generated by `build-api-doc`) | Every agent-callable call: kind (motion / perception / state / policy), cost (steps / free), signature, returns |
| Call results | `runtime/results.py`: `CallResult` | Still a dict (old code unaffected), plus `.ok`, `.warnings` and `.summary()` (one line, problems first) |
| Typed failures | `runtime/errors.py` | `NotExecuted` (refused before moving), `Blocked` (moved, ended short), `Dropped` (lost the object), `PerceptionFailed`, `BudgetExceeded`; may carry an `alternative` |
| Dry run | `move_hand(..., dry_run=True)`, `run_skill_to_approach(..., dry_run=True)` | No robot motion; CPU kinematics (Pink IK) predicts reach, joint limits and clearance to the mug |
| GT leak rules | `registry/leak_rules.json`, `registry/leak_baseline.json` | Cards, prompts and deployable graphs/pipelines must not use simulator ground truth |

### 1.4 File map (skill-library files only)

```
registry/registry.json         nodes + edges (generated by tools/build_registry.py; never edit by hand)
registry/graph_*.json          execution graphs (tools/build_graphs.py writes and checks them)
registry/DEPLOYED.json         deploy pointer (edited by a human)
registry/cards/<slot>.md       skill cards (generated blocks + hand-written sections)
registry/leak_rules.json       GT leak rules (data, no code)
registry/leak_baseline.json    known findings kept for now, each with a reason
assets/                        md5-pinned deploy files (calibration, RL checkpoint, URDF)
openarm_agent/registry/        skill_registry.py, cards.py, seeds.py, leak_check.py
openarm_agent/runtime/         robo_api.py, results.py, errors.py, dry_run.py, runner.py
openarm_agent/llm/             agent_runner.py, prompt_modules.py, prompts/<surface>/
openarm_agent/graph/           exec_graph.py, edit/ (digest, ops, gate, propose, kinematics)
openarm_agent/recovery/        library.py (classify + lookup), repair.py (LLM repair tools), r3_fixes.py
tools/                         build_registry.py, build_graphs.py, build_cards.py, build_api_doc.py,
                               leak_check.py, skill_lint.py, seed_ledger.py, offline_check.py, live_propose.py,
                               chain_local.sh, arms_*.txt (one arm per line: NAME SEEDS ARGS; SEEDS reserves a range)
docs/API.md                    call catalog (generated)
```

---

## 2. Naming and versions

- Slot: `<kind>.<name>`, lower case with underscores, naming *what* it does: `place.mat`, `recover.mug_on_table`.
  Different methods for the same job get different names: `grasp.mug_base` vs `grasp.mug_r2` (residual RL).
- Version: increases within a slot. `v0` is reserved for simulator-only GT versions (e.g. `verifier.placed_gt.v0`).
- **Never reuse an id and never delete a node that has evidence.** Use `retired` when it is no longer used and
  `rejected` when admission failed; the evidence stays.
- Weights and calibration: in `assets/` (up to a few MB) or a fixed path, with the md5 in `artifact`. For large files
  outside git (VLA checkpoints) keep a copy on a second machine and write its location in the node's `note`. The
  2026-12-04 disk cleanup deleted the only copy of the deployed 150k VLA checkpoint.

---

## 3. Reference rules (who may point at what)

| Referrer | Points at | How | Checked by |
|---|---|---|---|
| pipeline | nodes | `components: [node id]`, one per slot | `Registry.bom_check` |
| graph node | nodes | `component: [node id]` | `exec_graph.check_graph` (all inside the pipeline BOM) |
| evidence | other nodes | `pins: [node id]` | `covered()`; `seed_findings` |
| runner | pipeline | `--registry_pipeline <id> --registry_strict` | `check_run`: BOM admitted, covered, `match_config` |
| skill card (hand text) | evidence | `[ev:<run>]` | `build-cards --check`, `skill-lint` (unknown run = error) |
| prompt module | tools | `api.<name>(` | `lint_api` (unknown tool = error) |
| LLM graph proposal | skill cards | `propose --cards` (off by default) | gate + offline kinematics |
| LLM repair | skill cards | `run --repair_cards` (off by default) | reported in `run_config`; needs admission |
| `DEPLOYED.json` | graph + pipeline | id + md5 | human; `check_graph` |

**Rule:** a new kind of reference (for example a VLA prompt that reads cards) first gets a row in this table,
together with the check that enforces it.

---

## 4. Procedures

Set up once per shell, then finish every procedure with `skill-lint`:

```bash
P=~/miniforge3/envs/env_isaaclab/bin/python
export OPENARM_GR00T_SCRIPT_ROOT=~/Gits/openarm_agent_snapshot/gr00t_script_a9d39203
export OPENARM_EVALBOT_HARNESS=~/Gits/openarm_agent_snapshot/evalbot_harness
export PYTHONPATH=.
$P -m openarm_agent skill-lint
```

### 4.0 Skill production SOP (where a new skill comes from)

1. **Source:** a demonstration, an existing collector skill, or a failure that recovery could not fix.
2. **Agent tuning:** an LLM tunes poses through `RoboAPI` cell by cell; poses use the same `rel_pose` convention as
   SKILLS, so they paste into the constants unchanged.
3. **Verifier first:** show that the verifier catches the false successes before trusting any success rate.
4. **Fixed-seed benchmark:** fixed seeds × 0 / 3 / 10 mm pose error (`bench-grasp`).
5. **RL reinforcement** where the scripted skill is not robust enough (`train-rrl`, `bench-rrl`).
6. **Integration test** inside the pipeline, with DR on.
7. **Fresh seeds ≥ 90 %** (admission, 4.1 step 6).
8. **Register** in the registry (4.1).

### 4.1 Add a skill or policy (new slot)

Reuse on another platform or object writes `registry/records/<slot>/<version>/<date>_<env>.yaml`, checked by `skillkit.py check-record`.

1. **Offline first.** Write a CPU check (geometry, kinematics or force cap) that **reproduces the last failure first,
   then passes the new design**. For reach and clearance use `RoboAPI.move_hand(..., dry_run=True)` or
   `graph/edit/kinematics.py`. No simulator before it passes.
2. **Implement.** Code goes into the matching sub-package. If the graph calls it, add an op to `graph_handlers` in
   `runtime/runner.py` and document its args in `HANDLER_CONTRACT` (`graph/edit/propose.py`) and `ARG_KEYS`
   (`graph/edit/gate.py`). Mark new agent-callable methods with `@api_call(kind, cost)` and run `build-api-doc`.
3. **Register a candidate.** Add the node to `tools/build_registry.py` (`status: "candidate"`, `config`, `artifact`
   with md5, `note`) and its edges (`REQUIRES`, `COUPLED_WITH`, `VERIFIED_BY`); run `build-registry`.
4. **Skill card.** `build-cards --slot <slot>` writes the skeleton. Fill Judging / Flow / Common failures and fixes /
   Typical cost; every number cites `[ev:<run>]` or `(file: CONSTANT)`. An LLM may draft it, but `Review:` stays
   `draft` until a person has read it; then `Review: reviewed (<name>, <YYYY-MM-DD>)`. Model card:
   `registry/cards/place.mat.md` (failure mode → counts and evidence → fix → the rule it taught).
   Then fill `## Contract` (one ```yaml block, schema `skillkit/contract@1`, fields in
   `agents/shared/skillkit/references/skill_contract.md`; failure codes from `agents/shared/commons/failures/<verb>.yaml`).
   Full template: `registry/cards/pick.pouch.m2_qlatch.md`. `skill-lint` checks it.
5. **Dev runs.** Tune and diagnose on dev seeds; every result becomes evidence with `split: "dev"`.
6. **Admission run.** Take an unused block from `seed-ledger` (section 5), DR on, ≥ 90 % (or the gate written in
   advance in `gate`). Evidence `split: "admission"`, `pins` = the whole BOM.
7. **Impact reruns.** Rerun every benchmark `Registry.impact(<new id>, bom)` lists, `split: "rerun"`.
8. **Admission check.** `skill-lint --admit <new id>`: card filled and reviewed, admission evidence present, no GT
   leak. Only then set `admitted`.
9. **Deploy (optional).** Whether a newly admitted pipeline/graph replaces the one in `DEPLOYED.json` is a human
   decision.

### 4.2 New version of an existing slot

Same as 4.1, except: step 3 increments `version` and reuses the slot's edges; step 7 is mandatory; the old version
stays `admitted` (as an alternative) or becomes `retired` (note: why, and what replaced it).

### 4.3 Update a policy (e.g. retrained VLA weights)

1. Retrain → compute the md5 → back the checkpoint up on a second machine.
2. New node `policy.<name>.v<N+1>`; never overwrite the old node's `artifact`.
3. New pipeline version with the new policy in its BOM; a new graph version too if the graph names the policy id.
4. Admission on fresh seeds plus every impact rerun (for a policy that is usually every pipeline benchmark).
5. Current case: v4 (perceived pour targets) waits for the lost 150k checkpoint. After retraining:
   `policy.vla_n17_150k.v2` → rerun the v3 baseline → `tools/arms_v4_admit.txt` → `skill-lint --admit pipeline.pour_water.v4`.

### 4.4 Recovery skills

1. A failed run is classified from deploy signals by `recovery/library.classify()` into `FAILURE_TYPES`.
2. An admitted `recover.<type>` covered with the BOM runs at 0 tokens.
3. Otherwise, only if the run has `--repair`, the LLM repair runs (`prompts/repair/`); when it saves the episode,
   `--learn` writes its steps as a candidate `recover.<type>.vN`.
4. Verify on fresh injected failure states (`--inject <type>`); `RegistryLibrary.judge()` writes
   `split: "admission"`; ≥ 90 % → admitted, else rejected (the LLM may rewrite it as a `code` skill and try again).
5. Update the card's Common failures and fixes, and make sure the `CAN_RECOVER` edge exists.

### 4.5 Change an execution graph

1. Only the seven typed edits in `graph/edit/ops.py`: `set_arg`, `add_component`, `add_outcome`, `insert_node`,
   `add_edge`, `redirect`, `set_id`.
2. Every edit goes through `gate.evaluate(..., kinematics=...)`: structure, registry, handler contract, offline
   kinematics.
3. LLM proposals: `python -m openarm_agent propose` (with `--cards` the LLM also reads the BOM's skill cards); offline
   acceptance: `offline-check`.
4. The new graph is a new versioned file (`build-graphs`); then 4.1 steps 6–9.

### 4.6 Retire and delete

| Case | Action |
|---|---|
| Replaced, still a valid alternative | keep `admitted` |
| No longer used | `retired` + note (why, replaced by); the card's history block lists it automatically |
| Failed admission | `rejected`; evidence kept |
| **Delete a node** | only a `candidate` with no evidence that no pipeline, graph, evidence pin, `DEPLOYED.json` or card refers to. Check first: `grep -rn <id> registry/ tools/ docs/` |
| Delete an artifact file | **never** for an md5 used by an admitted node or `DEPLOYED.json`; before any disk cleanup, list every registry artifact path and compare |

### 4.7 Change an LLM prompt

1. Edit `openarm_agent/llm/prompts/<surface>/<role>.md`, or add `<role>.<variant>.md`.
2. `prompt_modules.compose()` only concatenates the files. The repair surface's composed text has an md5 freeze test
   (`test_prompt_modules.py`). **A prompt change is a deploy change:** update the frozen md5, make a new pipeline
   version and admit it.
3. `skill-lint` runs `lint_api` (every `api.X(` in a prompt must exist) and `leak-check`.

### 4.8 Switch the deployed version

Edit `registry/DEPLOYED.json` (graph, graph md5, pipeline, `chosen`, `why`, `alternative`) and `tools/arms_*_deploy.txt`.
Human decision only, after the pipeline is admitted.

---

## 5. Seeds

| split | Meaning | Counts for admission? |
|---|---|---|
| `calibration` | fitting a threshold (e.g. G1's thumb gap) | no |
| `dev` | design, tuning, diagnosis, comparison | no |
| `admission` | seeds used for the first time; the result decides the status | yes |
| `rerun` | impact / regression rerun on seeds used before | only as regression evidence |
| `other` | evidence that is not seed based (e.g. two independent LLM give-ups) | per its gate |

Automatic checks (`seed_findings`, part of `skill-lint`):
- **Error:** admission seeds overlap dev or calibration seeds of the same nodes (owner + pins).
- **Warning:** an admitted component without any passed admission evidence (its own or as a pin).

**Seed ledger.** Before choosing seeds, run

```bash
$P -m openarm_agent seed-ledger
```

It lists every range used by registry evidence (with split and runs), the ranges reserved by `tools/arms_*.txt`, and
the next free admission block (block-aligned, 4000–6999). On 2026-12-06 the next free block is **4350–4399**;
4300–4349 is reserved for the v4 admission (`tools/arms_v4_admit.txt`); 7000–7029 is the residual-RL grasp bench.
Writing a new arms file reserves its range.

---

## 6. Ground-truth leak check

- Scope: hand-written card sections of slots used by a deployable pipeline, all prompt modules, deployable graphs and
  pipelines.
- Rules live in `registry/leak_rules.json` (data, no code): simulator state names, `task_done`, the environment's
  success tolerances, GT slots, deployable graphs' `pour_gate` must have `pour_targets: perception`, no
  `harness_task_done`.
- Existing findings are listed in `registry/leak_baseline.json`, each with a reason. A new finding fails
  `leak-check`. **Fixing beats baselining**; a new baseline entry must say when and in which version it gets fixed.
- Diagnostic GT fields (`diag_gt`, `gt_fields`) may appear in logs and digests as evidence, never as deployable graph
  inputs.
- **Known open item (baselined):** the repair prompt (`prompts/repair/api.md`, `rules.md`, `world.md`) describes the
  simulator-mode `check()` (`task_done`, the environment's 1.6 cm placement rule). With `--deploy_verifiers`, `check()`
  returns perceived fields only (`mug_placed_est`, `upright_est`, `holding_est`, `dist_mm`). No effect on the deployed
  v3 runs: `tools/arms_v3_deploy.txt` does not pass `--repair`, so the LLM repair never runs there. Before enabling
  `--repair` in deploy mode (e.g. to learn new recovery skills, M7): add `api.deploy.md`, `rules.deploy.md`,
  `world.deploy.md`, compose with `variant="deploy"`, and admit the pipeline that uses them.
- `dry_run` clearance uses the perceived poses passed to the call. Only in non-deploy simulator mode without passed
  poses does it read the simulator's mug pose.

---

## 7. LLM interface conventions

- **Surface** = one LLM use (currently `repair`). A new one gets `prompts/<surface>/` and a `manifest.json`.
- **Six fixed roles:** `rules` (rules and prohibitions), `world` (scene and task), `api` (tool table), `seeing` (how
  to read images and perception), `acting` (typical procedures), `checking` (how to confirm and recover). Unused
  roles may be left out.
- **Tool results:** by default the LLM sees the same text as before (a dict). With `--result_format summary` it sees
  one line, problems first, e.g.
  `WARN not reached: 23 mm / 3.1° (tol 10 mm / 5°) | move_hand reached=False pos_err_m=0.023 ... steps=75`, and
  exceptions as `<Kind>: <message>` plus `alternative`. `--raise_on_failure` makes a motion ending more than 25 mm
  short raise `Blocked`. Both change deployed behaviour and need admission.
- **Typed failures** give recovery and cards one vocabulary: `NotExecuted` needs no recovery (change the parameters);
  `Blocked` and `Dropped` map to recovery's failure classes; `BudgetExceeded` means stop.
- **Dry run** is the online form of "offline first": ask "can I reach it?" before moving. The CPU Pink drive
  approximates the simulator IK, so treat its result as a warning, not a guarantee.

---

## 8. Automation (order before every commit)

```bash
$P -m openarm_agent build-registry      # registry.json
$P -m openarm_agent build-graphs        # graph_*.json
$P -m openarm_agent build-cards         # card generated blocks (hand text untouched)
$P -m openarm_agent build-api-doc       # docs/API.md
$P -m openarm_agent skill-lint          # all checks; any error -> exit 1
$P -m pytest -q -p no:cacheprovider openarm_agent/tests
$P -m openarm_agent offline-check
```

`skill-lint` runs registry `validate()`, card staleness and citations, `leak-check`, the seed rules, `docs/API.md`
staleness and prompt/tool consistency. Add `--admit <node id>` before an admission. Single commands:
`leak-check [--update-baseline]`, `build-cards --check [--slot S]`, `build-api-doc --check`, `seed-ledger`.

`skill-lint` on 2026-12-06 (0 errors):

| Check | Errors | Warnings | Notes |
|---|---|---|---|
| registry | 0 | 0 | all 73 evidence entries have a split |
| build-cards | 0 | 0 | 18 cards, one per slot |
| card citations | 0 | 2 | 15 `_TODO_` sections (slots outside the v3 BOM); 18 cards still `Review: draft` |
| leak-check | 0 | 0 | 7 baselined: GT pour targets in graphs v1–v3, 3 lines of the repair prompt (section 6) |
| seeds | 0 | 1 | `stop.vla_gt.v0` has no admission evidence (simulator-only, acceptable) |
| build-api-doc | 0 | 0 | |
| repair prompt API | 0 | 1 | the frozen repair prompt does not mention `api.shake_check` |

`skill-lint --admit pipeline.pour_water.v4` currently fails (card not reviewed, no admission evidence), as expected:
v4 waits for new weights.

---

## 9. New-environment checklist

| Item | How |
|---|---|
| Python | `~/miniforge3/envs/env_isaaclab/bin/python` (pinocchio and pink for dry runs and kinematics) |
| Snapshot | set **both** `OPENARM_GR00T_SCRIPT_ROOT` and `OPENARM_EVALBOT_HARNESS` (section 4). In a git worktree the `engines/` submodules are empty, so they are required |
| Test baseline | run the full suite before adding anything and note the result. 2026-12-06: 444 passed. Without `OPENARM_EVALBOT_HARNESS`, 4 tests in `test_vla.py` fail (`LowPassFilter` has no `reset`): an environment problem, not broken code |
| `var/` | not in git; `build-registry` falls back to `tests/fixtures/` for the recovery library when `var/` is missing |
| Simulator | RT-core GPU, GUI mode only; see [`../README.md`](../README.md) |
| Large files | VLA checkpoints are not in git; the registry `note` says where the backup is |

---

## 10. Lessons and traps (building and changing skills)

- **Offline before sim works:** the kinematics replay reproduced the simulator's reach misses (94–100 %, 0 false
  negatives on 3 held-out LLM settings). Its contact model is calibrated on the M4 benches (sub-mm margins), so a
  contact finding is a warning, not yet a hard reject.
- **Kinematic-limit seeds** (e.g. 4127: a joint at its hard limit, no approach can reach) are labeled "not tested",
  never held against an edit, and still count in the denominator.
- **Couplings are real:** a new grasp moved the in-hand pose by ~12 mm and broke the open-loop place (44 → 34/50).
  A COUPLED_WITH partner needs a rerun whenever either side changes (see `registry/cards/place.mat.md`).
- **VLA runs vary** (e.g. 4115 sometimes grasps weakly): compare success rates and decision paths, not frame-by-frame
  trajectories.
- **G5 stays at 13.5 mm:** a 12 mm version was tested (46/50) and rejected.
- Only `build_registry.py` writes `registry.json`; hand edits vanish on the next build.
- Never edit between `<!-- card:gen:* -->` markers; `build-cards` overwrites those blocks.
- A prompt change, a result-format change or a newly enabled flag is a deploy change: new version, admission.
- Merging `feature/agent_dex` into a checkout that has an untracked older `agents/openarm-agentbot/` fails ("untracked
  working tree files would be overwritten"): move that folder aside first, keep its `var/`, put `var/` back after.

---

## Appendix A: skill card template

```markdown
# <slot>
<!-- card:gen:header --> (build-cards: kind, versions, pipelines using it, edges, CAN_RECOVER) <!-- /card:gen:header -->
Review: draft
## Judging
What success means and which verifier decides it (deploy signals only).
## Flow
Inputs -> steps -> outputs; which calls run it.
## Verified parameters
<!-- card:gen:params --> (generated: current version's config and artifact md5) <!-- /card:gen:params -->
What each parameter means physically and where it was verified, e.g. "stops at 20 mm lift [ev:m15_fresh]".
## Common failures and fixes
<!-- card:gen:history --> (generated: rejected / retired versions and why, CAN_RECOVER) <!-- /card:gen:history -->
Failure mode, counts and fix, each with [ev:<run>].
## Typical cost
Env steps, wall time, LLM tokens, with [ev:<run>]; "not recorded" if unknown.
## Contract
Runtime interface: one ```yaml block (schema skillkit/contract@1): verb, agent_stepped, inputs / outputs, pre, post,
outcomes -> status, budget (steps from rehearsal p99 x 1.5, with source), monitor, requires, binding, couples,
coupled_with, symptoms (failure code, detect, resume_when), reports, tests, safety.
Optional design-time applicability example inside the YAML block:
applies_when:
  - {id: pouch_visible, cond: "Pouch lies in the head camera view.", check: perception.pouch_sam3, src: spec, ev: "Task spec"}
## Evidence
<!-- card:gen:evidence --> (generated: run | split | seeds | pass/n | passed | gate | report) <!-- /card:gen:evidence -->
```

## Appendix B: evidence entry template

```json
{"run": "v4_fresh", "benchmark": "v4 deployable graph, fresh seeds, DR on", "seeds": "4300-4349",
 "n": 50, "pass": 0, "passed": false, "gate": ">= 90 % on fresh seeds (M1 admission)",
 "report": "agents/openarm-agentbot/var/runs/v4_admit/REPORT.md", "pins": ["...the whole BOM..."], "split": "admission"}
```
