---
name: skillkit
description: Procedure, file layout and gates for turning a demonstration plus a task spec into an admitted robot skill in Isaac Lab (OpenArm + O6, HDMI tactile, Packing). Use when starting a new manipulation task, drafting a Task Card or Sensor Manifest from a demo video, choosing a perception/IK library, planning simulation rounds, writing a round report, or deciding whether a skill may be admitted. Do not use for registry bookkeeping alone (see openarm-agentbot/docs/SKILL_LIBRARY_RUNBOOK.md).
license: internal
metadata:
  version: "1"
  contract: "templates/task_card.yaml"
  checker: "tools/skillkit.py"
---

# Skill learning runbook (agent entry)

You turn one demonstration and a short task spec into a skill that passes admission: fresh seeds, DR on, only
signals a real robot has. Every stage below writes a file, and the next stage reads that file. Do not skip a gate
because the next stage "would probably work"; every gate here was added after a failure that cost days.

Documents, one job each (read only what the current stage needs):

| Need | Document |
|---|---|
| The stages, gates and rules (this file) and the check list per stage | `SKILL.md`, `references/lifecycle.md` |
| What every node declares; how it is checked | `references/skill_contract.md` (card `## Contract`) |
| Registry, card, seed, leak-check and deploy procedures of one agent | `agents/openarm-agentbot/docs/SKILL_LIBRARY_RUNBOOK.md` |
| Worked example of S3–S7 (read before your first task) | `agents/openarm-agentbot/docs/milestones/packing/SKILL_RECIPE.md` |
| Platform interface, conventions, limits and failure behaviour | `agents/shared/commons/environments/<id>.yaml` |
| Version-bound reuse evidence and cost | `registry/records/<slot>/<version>/<date>_<env>.yaml` |
| Shared facts: robot, sensors, measured libraries, status and failure codes | `agents/shared/commons/` |
| Not skill learning: the Claude/Codex development workflow | `docs/agent/RUNBOOK.md` |

## Stages and gates

| Stage | You do | You write | Gate (must pass before the next stage) |
|---|---|---|---|
| S0 Intake | Draft the Task Card from the demo; select Sensor Manifest rows | `tasks/<task>/task_card.yaml`, `sensor_manifest.yaml` | `skillkit.py check` passes; a human signs `signoff` |
| S1 Preflight | Prove each signal and predicate is alive in the env | `var/runs/<task>/s1_preflight/report.md` | every check in `references/lifecycle.md#s1` passes |
| S2 Ground | Pick perception / IK / planner by measurement | measurement ids in the Task Card | p95 error within the phase budget; id cited |
| S3 Compose | Behaviour graph first; reuse a same-verb template, calibrate bindings, write verifiers first | graph JSON, skill code, `bindings/<object>.yaml`, card `## Contract` | `check_graph` clean; every node has its contract (`references/skill_contract.md`); verifier catches injected false successes; leak-check clean |
| S4 Offline | CPU check (geometry, kinematics, force caps) | `failure_analysis/<name>_check.py` | reproduces the previous failure, then clears the new design |
| S5 Rehearse | Screening tier (state, parallel) then confirmation tier (camera) | `var/runs/<task>/<round>/` | once per batch harness: a paired full-graph run (same seeds, contact included) agrees with the sequential one, and first-look image statistics match |
| S6 Diagnose | Per-skill report in object frames; change structure or numbers | `round_report.md` (template) | 3 rounds without gain: stop, go back to S0 |
| S7 Admit | Fresh seeds, DR on, frozen code, deploy observations; parent on the same seeds; N worlds only after the family's paired check | admission evidence | Wilson 95 % lower bound ≥ target; no unexplained discordant pair vs the parent; noise replay; channel ablation |
| S8 Register | New registry version, coupled edges, card with contract, lessons, failure codes | `registry/registry.json` via `build_registry.py`; `registry/cards/<slot>.md` | `skill-lint` 0 errors; every coupled partner re-verified |

Details, check lists and commands per stage: `references/lifecycle.md`.

## S0: drafting the Task Card from a demo

1. `python agents/shared/skillkit/tools/skillkit.py new <agent_dir> <task_id> --verb <family>` creates the task folder
   from `templates/`.
2. Watch the demo (video plus glove / tracker / depth if present). Take from the video **only** the phase order,
   the phase boundaries and the contact events. Take numbers from glove, tracker or robot trajectories, script
   constants and engineering specs (for example connector insertion force), never from pixels alone.
3. Every value you write carries provenance: `{v, src, conf, ev}`. `src` is one of `demo_video`, `demo_glove`,
   `demo_tracker`, `demo_depth`, `robot_traj`, `script`, `spec`, `measured`, `prior`, `suggested`, `human`.
   When you are unsure, write your best suggested value with `src: suggested`, a reason in `ev`, and keep going:
   the checker lists every `suggested`, `prior` and `conf: low` field as an open question for the human.
4. Phases need evidence: each `start` / `end` names the signal that marks the boundary and where you saw it
   (file plus time or frame). A phase whose end cannot be detected by a deploy-allowed signal is not a phase yet.
5. `required_obs` per phase must name a Sensor Manifest channel. If no deploy-allowed channel gives it, do not
   invent a simulator-only workaround: write an exit (below).
6. Success has two predicates: `deploy_predicate` (deploy-allowed signals only, decides branches and recoveries)
   and `grader_predicate` (simulator truth, scoring only, separate process).
7. DR: list each randomised quantity with range and source, mark which poses it perturbs, and list what is
   deliberately not randomised. A DR that never moves the pick pose cannot test the pick.
8. Run `skillkit.py check tasks/<task>`; fix errors; hand the open questions to the human.

Field guide and default values per verb family: `references/task_card.md`. Filled example:
`examples/packing_m2_pouch/`.

## S0 by transfer

When an admitted same-verb skill exists, copy its applies_when into the Task Card transfer intake.
Mark each condition met, unmet or uncertain with evidence against the target environment card.
For unmet conditions, retain the intent and specify a replacement. Decide reuse, adapt or reimplement
for each phase. Use the demo only to confirm phase order. Rebind numbers and proceed through S1–S8 as usual.
Related distilled skills help; unrelated ones hurt (OpenSauce saw 88.5 → 74.6 %).

## Sensors and fidelity

A channel's fidelity says how close the simulated signal is to what the real sensor delivers:

| Level | Meaning | May drive deploy decisions |
|---|---|---|
| F0 | real robot cannot measure it (object GT pose, gel spring wrench) | never; grader and diagnosis only |
| F1 | measurable on the robot, but simulated ideal (no noise, latency or rate model) | no; add a noise model first |
| F2 | simulated with measured noise, latency and rate | yes, after a noise replay passes |
| F3 | F2 and the sim-to-real gap is checked on real data | yes |

Humans write Manifest rows (you may propose rows with `status: proposed`). Anything not listed is not measurable.
See `references/sensor_manifest.md`.

## Exits are results, not failures

When the spec cannot be met with deploy-allowed signals, or physics shows no feasible window, return one of:

- `Infeasible(reason, evidence)`: for example, rotation ≤ 0.2° needs ≤ 0.3 N while the direction readout needs
  ≥ 0.48 N, so no force satisfies both.
- `SensorRequest(signal, why, fidelity_needed)`: for example, "wrist F/T with σ ≤ 0.1 N at the connector axis".

Write it with `templates/exit.yaml` to `tasks/<task>/exits/`, tell the human, and stop that line of work.
Never reach the goal by reading simulator state, calling reset/set_state, weakening a threshold or changing
physics to make the task pass.

## Choosing a base library

Never choose a model, IK solver or planner from its README. Look up a measurement in the capability registry for
(object, sensor and calibration, view, lighting, model and version, metric). If there is none, run the bake-off
owned by the harness and record a new measurement. Cite the measurement id in the Task Card. Escalate only until
the error budget is met: generic model → patched generic → task-specific model → contact / tactile refinement.
See `references/capability_registry.md`.

## Rounds

- Order inside a round: offline check → simulator (stop as soon as a failure is diagnosable) → analysis → fix →
  the same seed again → fresh seeds.
- Report per skill, in object frames, with numbers and units (`templates/round_report.md`). Group failures by
  signature. A per-episode "success / fail" line is not a report.
- You change structure (graph, phases, recovery wiring). Numbers come from calibration or an optimizer
  (CMA-ES / BO) inside a fixed search space.
- Attribute every fix on paired seeds before claiming a gain; confirm on fresh seeds.
- One Packing / HDMI simulator at a time unless the GPU policy says otherwise; check free VRAM and RAM first.

## Hard rules

1. Verifier before success rate: show the verifier rejects false successes first.
2. The deploy path reads only deploy-allowed Manifest channels; simulator truth is for grading only.
3. Each channel has a fidelity level; F0 / F1 never enter admission.
4. Infeasible / SensorRequest instead of simulator-only tricks.
5. CPU check reproduces the last failure before any new simulator run.
6. Libraries are chosen by cited measurement, not by description.
7. LLM edits structure; calibration and optimizers set numbers; 3 rounds without gain → back to S0.
8. Admission counts fresh seeds only, DR on, Wilson 95 % lower bound.
9. Changing a skill re-verifies every COUPLED_WITH partner.
10. The registry is the single source of truth; admitted versions are never edited, only superseded.
11. Every admitted node declares its contract in its card (`## Contract`, `skillkit/contract@1`): outcomes map to the
    shared status enum, failures use codes from `agents/shared/commons/failures/<verb>.yaml`. The card is the only skill
    document; a SKILL.md view is generated (`build_cards.py --skill-views`) only for agent-stepped skills.
12. A new batch (multi-world) harness is accepted by a paired full-graph run against the sequential one; N-world
    admission only for a task family whose paired check passed.

13. Portable strategy uses object-relative quantities; numbers belong in bindings. Transfers go through
    applicability and per-phase decisions. Write the card draft at the first full rehearsal success and
    freeze only at admission. Distil sibling tasks of one family jointly into one card.
14. Every reuse on a new platform or object writes a reproduction record bound to the skill version, with
    cost. Run `skillkit.py check-record` with 0 errors.

## Where files go

```
agents/shared/skillkit/                      this runbook, templates, checker (method only, no task data)
agents/<agent>/tasks/<task>/          task entry: task_card.yaml, sensor_manifest.yaml, SKILL.md, safety.md,
                                      bindings/, policies/, sim/variants.yaml, exits/, references/lessons.md
agents/<agent>/registry/              admitted skills: registry.json, graph_*.json, cards/, leak_rules.json
agents/<agent>/<package>/             skill code (runtime, verify, recovery, perception adapters)
agents/<agent>/var/runs/<task>/<round>/   traces, videos, result.json (not in git)
agents/<agent>/registry/records/      reproduction records by slot, version, date and environment
agents/shared/commons/environments/          environment interface cards
agents/shared/commons/                       shared facts: embodiments/, sensors/, capability/, failures/, vendor/
engines/                              third-party code (Isaac Lab, SAM3, FoundationPose, cuRobo, skill libraries)
datasets/demos/<task>/<demo_id>/      raw demonstrations (ZED 2i, PICO, Manus) + sha256
```

Full layout with what each file contains: `references/folder_layout.md`.

Optional UI: [Skill Studio](studio/README.md) uses the same files and skillkit.py checks as the source of truth.

Run `skillkit.py ready <task_dir>` before proceeding from S0.

- `skillkit.py preflight-init <task_dir>` carries S1 inputs from S0 and commons.
- `skillkit.py preflight-init <task_dir> --refresh` updates the inputs after S0 changed; confirmed thresholds stay, a human answer stays until S0 states a value (replaced answers are listed), a check with changed inputs goes back to todo.
- `skillkit.py check-preflight <file>` lists gaps, confirms and outstanding checks.
