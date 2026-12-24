# Lifecycle: what each stage checks, and the failure that made it a rule

Each section lists the checks of one stage. "Learned from" names the internal failure that the check would have
caught on day 0; do not drop a check because it looks redundant.

## S0 Intake

Output: `tasks/<task>/task_card.yaml`, `tasks/<task>/sensor_manifest.yaml`, signed by a human.

- `python agents/shared/skillkit/tools/skillkit.py check agents/<agent>/tasks/<task>` returns 0 errors.
- `skillkit.py ready <task>` exits 0 (robot, sensors, objects, flow, phases and steps described; nothing left to confirm).
- Open questions (all `suggested`, `prior`, `conf: low` fields) are answered or accepted by the human.
- Exits already known at intake (missing sensor, impossible tolerance) are written to `exits/`.

- For transfer from an admitted same-verb skill, copy applies_when, record met/unmet/uncertain with evidence
  against the target environment card, and supply replacements for unmet conditions.
- Decide reuse/adapt/reimplement for each phase; use the demo to confirm order, rebind numbers, then follow S1–S8.

## S1 Preflight: prove the signals are alive (not that the skill works)

| Check | How | Learned from |
|---|---|---|
| Predicate liveness | Replay every phase and success predicate on the human or scripted demo; each must become true at the right time | `mug_grasped` was never true in 1,674 checks; `mug_lifted` counted a tipped mug, so an agent reported 4/10 that were really 0/10 (319k tokens) |
| Camera consistency | Render a calibration target; compare configured and rendered intrinsics / extrinsics | fx configured 530, rendered 640 → 37–53 mm pose error |
| DR coverage | Sample each DR item; list the poses it moves; check script constants cover the DR range | Packing DR never moved the pick pose (nominal 60/60, perturbed 23/40); approach z unbounded |
| Reset distribution | Statistics of object tilt and contact right after reset | 64/713 resets knocked the bottle; wrong thumb init explains 14/23 VLA failures |
| Time scale | env timeout ≥ expected skill duration × safety factor | 30 s `episode_length_s` reset the expert mid-run, 3 pilots lost |
| Visibility | pixels on target and occlusion rate per phase, per camera | HDMI slot visible 13 % of the time on the head camera, 0 % on the wrist |
| Physics vs spec | contact parameters vs clearance; force magnitudes vs engineering spec; friction fixed, never tuned for success | `d_hat` 0.5 mm > clearance 0.21–0.48 mm; ~1 N simulated vs ≤ 44.1 N spec |
| Conventions | unit tests for frames, quaternion order, hand axes | WXYZ vs XYZW flip (R1 9/12); unknown hand axes, 9 cells hit the 300k-token cap |

- Visibility follows `required_obs[].visibility` when the card gives it: `when` (phase_start | whole_phase), `view`
  (full: pixels and occlusion; partial: pixels only) and `any_of` (one of these cameras is enough). A channel that is
  not deploy-allowed may count here, but no deployed skill may read it.
- Start from `skillkit.py preflight-init <task>`: inputs are carried from S0 and commons with their source; fill only the listed gaps; S1 passes when check-preflight exits 0.

Write the results to `var/runs/<task>/s1_preflight/report.md`. No simulator rounds for the skill until all pass.

## S2 Ground: base library by measurement

- For each perception, IK, planner or math need in `required_obs`, look up `agents/shared/commons/capability/index.json`.
- Missing or stale → run the bake-off in `agents/shared/commons/capability/benches/` (simulator truth with DR on lighting,
  material and hand occlusion, plus a few real frames with ground truth) and write a measurement record.
- Accept when p95 error (mm / deg, insertion axis and lateral separately), flip rate, rate and VRAM are within the
  phase budget. Write the measurement id into the Task Card (`required_obs[].capability`).
- Include kinematics and math: Pink IK CPU vs simulator parity, random-rotation tests near π for axis-angle
  conversions, cuRobo null-space displacement caps.

Learned from: SAM3 scored < 0.2 on "black mug" under hand occlusion ("black cup" rescued 6/8); FoundationPose
drifts on symmetric untextured cylinders and needs a mesh; `mat2axangle` was wrong 0.7 % of the time and caused all
14 caps; cuRobo turned a 4 mm lift into a 127–267 N swing.

## S3 Compose

- Retrieve the same-verb template (object-frame motion logic, phases, recovery wiring) from the registry filtered by
  verb family, embodiment and the capabilities the Task Card declares. Re-measure bindings (per-object numbers) with
  a calibration routine. Re-verify contracts (pre / post conditions on deploy signals).
- Write the behaviour graph G_B first (phases → nodes, outcomes, the edge of every outcome including error edges) and
  get it reviewed; `exec_graph.check_graph(graph, registry)` must return no issue before the executable graph is
  bound and rehearsed. Every node fills the contract of `references/skill_contract.md` (status of each outcome,
  budget, monitor, requires, couples, symptoms, reports).
- Primitives and recovery nodes are frozen while a task node is composed: a task round proposes a new primitive
  version instead of editing one.
- Write the verifiers first. Inject false successes (tipped object, empty grasp, object beside the target) and show
  each verifier rejects them before you trust any success rate.
- Static checks: every node input traces to a deploy-allowed Manifest channel (leak-check matches by source, not by
  variable name); types of effects match the next node's preconditions.

Learned from: the deployed v3 pour skill read simulator poses of bottle, mat and cabinet and was found 11 days after
deployment.

## S4 Offline CPU check

- Write `failure_analysis/<name>_check.py`. It must first reproduce the previous failure (same seed, same numbers),
  then clear the new design. No simulator run before that.
- Typical content: Pink IK replay of the planned path, reach and joint-limit margins, clearance and contact
  geometry, force-cap model.

Learned from: Packing applied this from day 1; 1 of 16 rounds (R3) was a wasted simulator run.

## S5 Rehearse

- First full success → card draft (Review: draft) with Flow, Common failures and fixes, applies_when.
  Freeze only at S7.

- Screening tier: state observations (GT or GT plus a measured error model), many parallel envs, for DR bin sweeps,
  CMA-ES, RL. Results are upper bounds.
- Confirmation tier: deploy observations (cameras, proprioception, F2+ channels), few fresh seeds.
- Use an episode manifest (seed, variant, initial state, DR parameters per episode, precomputed on CPU) so episode k
  is the same whatever `num_envs` is.
- Privileged-first is allowed only for skills whose perception is feasible; converting to perception may restructure
  the graph, not only swap the input.
- Physics backends decide parallelism: Pour-Water state-only GraspEnv runs 144 envs; HDMI libuipc gel is limited
  to 1 env; Packing runs N worlds with `task_runner --num_envs N` (runtime/multiworld.py: replicated physics, pad
  filter on the Newton builder, background colour DR kept through a replication-safe term, one shared light instead
  of one distant light per env, VBD kinematic pose history kept across per-world resets, per-env random streams so a
  seed gives the layout and DR draws of its one-env run).
- A new batch harness is accepted by a paired full-graph run (same seeds as an admitted sequential run, every phase
  including contact), not by a settle test. Learned from: Packing's 1/2/4-world settle smoke passed (pad pairs, reset
  isolation, drift 0) while every pinch failed under replication: per-step pad writes reset the world in the soft
  solver, so the pads looked static to it (pouch rise 0 mm vs 49 mm on the same seed). The next paired run found a
  visual gap the same way: with the background colour DR dropped, the white background lost the tray on seed 9004;
  and a third: one distant light per env lit every world N times (table brightness 221 vs 154), 5 of 12 lost the tray.
  Compare image statistics (brightness, background colour) between batch and sequential first looks before trusting a
  batch camera run. With the three fixes the paired run passed: 4 worlds x 3 pouches x 50 admission seeds, 149/150 =
  the sequential admission per seed, 0 discordant seeds, same node path 148/150 (the two tie-bag differences go in
  opposite directions and stay inside the sequential run's own rerun spread: in-hand slip 26.3 mm admission, 2.0 mm
  sequential rerun, 32.7 mm 4 worlds on seed 9401), about 40 episodes/h vs 15–21 sequential.
- Development and regression rounds run on N worlds by default once the task family's paired check passed
  (decision D4, 2026-12-15).

## S6 Diagnose

- `templates/round_report.md`: per skill node (perception and verifier nodes included), status and outcome,
  returned values, pre / post state in object frames and parts, failure signatures grouped, the one change proposed
  and why. Simulator truth (`_diag`), grader results and held-out scores stay out of anything the agent reads
  (`references/skill_contract.md` §5).
- Log what the decision depends on (for example fingertip pose) before attributing a failure. Packing R6–R7 were
  misattributed until R8 logged the fingertip pose.
- Stop rule: 3 rounds without improvement → back to S0 (spec), not more tuning.

## S7 Admit

- Fresh seeds never used for tuning, DR on, frozen code and config, deploy observations only.
- Report the Wilson 95 % lower bound: 40/40 → 0.912, 49/50 → 0.895, 50/50 → 0.929. Claiming ≥ 95 % with one-sided
  95 % confidence needs about 59 consecutive successes.
- Sensor-noise replay: replay the recorded decisions with the measured noise, latency and rate of every F2 channel;
  each decision's survival must meet its threshold. HDMI's ideal force channel kept 4–5 % of seat decisions.
- Channel ablation: zero or shuffle each input channel; a channel that does not change the result is not used,
  whatever its name says (HDMI VT 29/30 vs V 18/30 came from different run weights, not from touch).
- Accept only changes that do not regress on a new batch (`on_table.v3`: 18/20 on tuning seeds, 25/30 fresh,
  rejected).
- Paired regression against the parent version: run parent and candidate on the same seeds (same reset layout and
  DR draws); report the discordant pairs (parent ok / candidate fail and the reverse), not only the two rates. One
  change per candidate, so a regression has one cause.
- Coverage: admission seeds are stratified over the variants the Task Card declares (objects, layouts, DR bins);
  each variant gets its own count.
- N-world admission (decision D4, 2026-12-15): admission evidence may come from an N-world run only for a task
  family whose paired check passed (S5: N-world vs sequential on the same admission seeds, per-seed outcome and node
  path, no unexplained discordant seed). Rerun the check when the engine path changes (rigid vs soft body, one vs
  two arms, gel). The round report states the world count. If an N-world admission scores below its sequential
  reference, rerun the discordant seeds sequentially and let that decide. Caveat: background colour and light are
  redrawn for every world whenever any world resets, so N-world images are another draw from the admitted DR range,
  not a per-seed replay. Passed so far: Packing scene 0 (Q-Latch, SATA cable, tie bag).

## S8 Register and distill

- Registry: new version node, `COUPLED_WITH` edges with interface (variable, frame, unit, tolerance), evidence with
  seed split, `blocked_by` for exits. Run `build_registry.py`, `build_cards.py`, `skill-lint`. A node with the same
  verb and input / output signature as an existing one is compared on a shared bench; only one stays canonical.
- Card: fill the `## Contract` block (`references/skill_contract.md` §0); `skill-lint` fails on a missing field, an
  unknown status or recovery class, or a symptom code absent from `agents/shared/commons/failures/<verb>.yaml`. Add new codes
  there first. Agent-stepped skills get a generated SKILL.md view (`build_cards.py --skill-views var/skill_views`).
- Datasets and VLA nodes are coupled partners too: a change that moves a policy's start-state distribution (approach
  clearance, grasp offset) re-checks those start states against the training data and re-collects when outside.
- Re-verify every coupled partner (`Registry.impact()`): a new grasp moved the mug ~12 mm / 5° in hand and broke the
  open-loop place (44 → 34/50).
- Lessons: write what the code now does (or why it was not changed) in `references/lessons.md`, and add failure
  signatures to `agents/shared/commons/failures/<verb>.yaml` so the next task's S0 imports them.
- Policy distillation: the contract becomes the VLA's handoff boundary and data filter; distil only phases a VLA
  can do (HDMI: pure ACT 0/30; ACT carry + skill contact 39/40 and 40/40).

- Distil sibling tasks in one verb family jointly into one card.
- For reuse on a new platform or object, write a version-bound reproduction record with costs and evidence;
  run `skillkit.py check-record` with 0 errors.
