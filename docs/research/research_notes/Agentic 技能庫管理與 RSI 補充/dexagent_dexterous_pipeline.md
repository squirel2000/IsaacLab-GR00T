# DexAgent (arXiv 2609.35318): pipeline, scene_semantics.json, tool library, and related recent agentic / video-to-skill systems for dexterous hands

> Compiled 2026-12-13. Paper facts come from the arXiv abstract page, the arXiv HTML v2, the project page and the Stanford AI Lab blog. Code facts come from a read-only clone of `github.com/dexagent1/DexAgent` at commit `e29bdad`, dated 2026-10-12 and the only commit on `main`. I read the code but did not run it. Repo links below point at `main`. Where the paper and the code differ, both are given. My own interpretation, including the mapping to the team's setup (O6 hand + OpenArm, Isaac Lab, ZED 2i + PICO + Manus demos, M6–M9), is only under "Inferences".

---

## 1. What is DexAgent? (identity, pipeline, hardware, tasks, results, baselines)

### Takeaway
DexAgent comes from Stanford (Fei-Fei Li, Jiajun Wu, Huang Huang) and Columbia (Yunzhu Li). It is arXiv 2609.35318, with v1 on 2026-09-28 and v2 on 2026-10-02, and no venue is stated. It is an LLM-agent pipeline: from **one** egocentric RGB human video and a task prompt it produces verified bimanual dexterous robot trajectories in simulation (MuJoCo; Isaac Sim for deformables). It then turns these into 500 randomized, re-rendered episodes per task, which are used to fine-tune π0.5. The real setup is two I2RT YAM 6-DoF arms with Sharpa Wave hands (22 finger joints). On 11 real tasks it reports **63.6 % average closed-loop policy success**, against 18.2 % for the strongest baseline (SPIDER). The code is public under MIT, and the repo is ahead of the paper: it has more tools and already includes an RL fallback.

### Cited Findings

**Identity and release**
- Title: "DexAgent: An Agentic Human2Sim2Robot Framework for Dexterous Manipulation with Self-Evolving Tool Library". Authors: Youhui Wang, Yunzhu Li, Li Fei-Fei, Jiajun Wu, Huang Huang. Affiliations: Stanford (Wang, Fei-Fei, Wu, Huang) and Columbia (Li). Jiajun Wu and Huang Huang are equal advisors. — [Project page](https://dexagent1.github.io/)
- arXiv 2609.35318 [cs.RO]. v1 was submitted on 28 Sep 2026 and v2 on 2 Oct 2026. The paper has 15 pages, 8 figures and 4 tables, is licensed CC BY 4.0, and has no journal-ref. — [arXiv abs](https://arxiv.org/abs/2609.35318)
- No venue is stated. The BibTeX on the project page lists it as an arXiv preprint (2026). — [Project page](https://dexagent1.github.io/)
- The abstract links dexagent1.github.io, but the arXiv Comments field gives dexagent123.github.io. — [arXiv abs](https://arxiv.org/abs/2609.35318)
- A Stanford AI Lab blog post about it is dated 2026-10-13. — [SAIL blog](https://ai.stanford.edu/blog/dexagent/)
- The code is released under MIT. The README has working run commands and no "coming soon" notice. At access time the repo had 1 commit on `main`, about 70 stars and 5 forks. The top-level folders are `agent/`, `setup/`, `stage1_semantic_understanding/`, `stage2_scene_reconstruction/`, `stage3_trajectory_generation/`, `stage4_robot_data_generation/`, `tool_library/`, `examples/`, `library_visualizer/` and `assets/`. — [GitHub repo](https://github.com/dexagent1/DexAgent)
- `examples/default/` holds per-stage outputs for 12 samples: the 11 paper tasks plus `meal_box`. Not every sample includes Stage 3; for example, `open_the_bottle` and `knot_the_rope` ship only Stage 1 and Stage 2. The harness treats these examples as "the maintainers' verified ground truth". — [GitHub repo](https://github.com/dexagent1/DexAgent), [agent/reuse.py](https://github.com/dexagent1/DexAgent/blob/main/agent/reuse.py)

**Pipeline (4 stages, each gated by verifiers)**
- The abstract describes the four stages as "semantic understanding of human videos, property-based simulation reconstruction, robot trajectory optimization, and robot data generation". Property-specific verifiers check each stage, and the new skills and verifiers are added to the tool library. — [arXiv abs](https://arxiv.org/abs/2609.35318)
- **Stage 1** splits the task into subgoals and identifies the manipulated objects and their key properties. Output: `scene_semantics.json` (see §2). — [Project page](https://dexagent1.github.io/); [GitHub README](https://github.com/dexagent1/DexAgent)
- **Stage 2** starts from an editable URDF with no joints. For each property it defines a verifier and edits the URDF until that verifier passes, then runs all verifiers together to check for conflicts.
  - Rigid verifiers: silhouette, scale, mass, resting stability. Articulated: joint existence, axis, travel range, self-locking. Deformable: topology.
  - A reconstruction skill is a parameterized function for a class of objects. It must rebuild 3 more variants and pass the verifiers before it is stored.
  - Placement maximizes the IoU between the simulated object mask and the video mask in the same camera view.
  - The camera is estimated "mainly from depth, plus overlay of the Sharpa hand on the human hand", or set manually.
  
  — [arXiv HTML v2](https://arxiv.org/html/2609.35318v2)
- Stage 2 writes `scene.xml` (MJCF), `camera.json`, `masks.npz`, `scene_recon.json` and `objects/`. — [GitHub README](https://github.com/dexagent1/DexAgent), [example folder](https://github.com/dexagent1/DexAgent/tree/main/examples/default/open_the_bottle/stage2)
- **Stage 3** steps:
  - Each subgoal gets a task-specific success condition.
  - The target hand pose comes from one of three routes: (a) direct retargeting of the human pose, (b) optimizing finger joints to reproduce the demonstrated hand–object contacts, or (c) generating a grasp from "contact, force closure, and clearance".
  - Transport poses are verified by lift-and-shake. Articulated poses are verified by slide-and-spin.
  - IK solves the arm. The agent writes code that connects key poses, optionally using the human trajectory as a motion prior.
  - Earlier motions are revised if they block later subgoals.
  - Whole-trajectory verifiers check motion limits and physical consistency.
  
  — [arXiv HTML v2](https://arxiv.org/html/2609.35318v2)
- Stage 3 outputs:
  - `trajectory.npz`: qpos [T, nq] for hands, fingers, arms and objects, with per-frame labels and subgoal index.
  - `phases.json` and `sim_video.mp4`.
  - `stage4_task/`.
  - `trajectory_manifest.json`, which records per subgoal: "motion, hand, object, pose and its source, passing stress tests, plan entry, expectation and measured outcome".
  - `episode/subgoal_XX/`, `trace.jsonl` and `new_tools.json`.
  
  — [Stage 3 README](https://github.com/dexagent1/DexAgent/blob/main/stage3_trajectory_generation/README.md)
- **Code only (not in the paper):** after the agent, Stage 3 has a chain of fallback "method modules": `physics_informed_retargeting`, then `sampling_mpc_refinement`, then `reinforcement_learning_tracking`. They share a 180-minute budget.
  - Stall rules: after 10 physical executions without improvement the agent is told to change strategy, and after 25 the search ends.
  - `stage4_draws`: the number of randomized layouts Stage 3 verifies. The default is 3; per the config comment, 0 "is diagnostic-only and cannot publish".
  
  — [dexagent.yaml](https://github.com/dexagent1/DexAgent/blob/main/dexagent.yaml)
- **Stage 4**:
  - Samples 1,500 random seeds over the table workspace, drops the infeasible ones and keeps 500 passing seeds (more are sampled if fewer than 500 pass). Each augmented episode must pass the same pose and whole-trajectory checks.
  - Renders each episode from 3 views: ego, left wrist and right wrist.
  - VOID inpaints the demonstrator's hands and the manipulated objects out of the human video. Blender composites and retextures the renders.
  - π0.5 is fine-tuned on 500 robot episodes.
  
  — [arXiv HTML v2](https://arxiv.org/html/2609.35318v2)
- Stage 4 in code has five steps:

  | Step | Runs on |
  |---|---|
  | `randomize` | CPU |
  | `plate` (SAM 3 + VOID) | GPU, **≥ 40 GB**; VOID "peaked at 38 GB" on an RTX A6000 |
  | `export` | CPU |
  | `render` (Blender Cycles) | GPU, about 8 GB |
  | `composite` | CPU |

  — [Stage 4 README](https://github.com/dexagent1/DexAgent/blob/main/stage4_robot_data_generation/README.md)
- Cross-stage repair: a later stage can call `report_blocked(upstream='stage1'|'stage2', evidence)`. This re-opens the earlier stage with the reason and re-runs the stages after it. The default is 1 loop per stage. — [agent/repair.py](https://github.com/dexagent1/DexAgent/blob/main/agent/repair.py), [dexagent.yaml](https://github.com/dexagent1/DexAgent/blob/main/dexagent.yaml)
- Example and asset reuse:
  - Identical video: the run copies the example's verified outputs.
  - Same task: the run starts from the example's objects (Stage 2), or shifts the example trajectory by the positional difference (Stage 3).
  - `examples.save_assets: true` saves fully passing runs for later reuse.
  
  — [agent/reuse.py](https://github.com/dexagent1/DexAgent/blob/main/agent/reuse.py)

**Hardware and simulation**
- Paper: a "bimanual YamBox station with two Sharpa hands", an ego-view RealSense D435 (640×480, 30 fps) and two wrist-mounted ZED Mini cameras. — [arXiv HTML v2](https://arxiv.org/html/2609.35318v2)
- Repo: an "I2RT YAM Box with two I2RT YAM arms (6 DOF each), each fitted with a Sharpa Wave dexterous hand (22 finger joints)".
  - The calibrated MuJoCo bench has an ego camera at 640×480 with a 38° vertical FOV, 0.56 m above the table and pitched 33.7° down. The wrist cameras are 100°.
  - Physics timestep is 2 ms with `implicitfast`.
  - In the bench scene, "the arm carries the hand's position, the hand's six wrist joints hold its orientation" (a position-only weld).
  
  — [setup/README.md](https://github.com/dexagent1/DexAgent/blob/main/setup/README.md)
- The Stage 3 prompt adds: "The complete robot executes in a rigid arm-hand model… Floating-hand poses and keyframes are planning representations only." — [stage3.md](https://github.com/dexagent1/DexAgent/blob/main/stage3_trajectory_generation/prompts/stage3.md)
- Physics is validated on MuJoCo 3.10 with NumPy 1.x, pinned in `requirements.txt`. Isaac Sim 5.0 is used only for "Stage 2 on deformable cords". Isaac Gym and Isaac Lab are not used. — [GitHub README](https://github.com/dexagent1/DexAgent)
- The paper says MuJoCo or Isaac Sim depending on the task. — [arXiv HTML v2](https://arxiv.org/html/2609.35318v2)
- Agent model: the paper says only that "The agent backbone can be any VLM" via API, and names no model for its experiments. — [arXiv HTML v2](https://arxiv.org/html/2609.35318v2)
- The shipped config defaults to `provider: anthropic`, `model: claude-opus-5-5`. The README recommends "Claude Opus 5 or GPT-5.6". — [dexagent.yaml](https://github.com/dexagent1/DexAgent/blob/main/dexagent.yaml), [GitHub README](https://github.com/dexagent1/DexAgent)

**Tasks, protocol and results**
- 11 real tasks: Cup, Giftbox, Drawer, Rope Knot, Scissors, Drawing, Computer, Bottle, Biology, Battery and Multi-object. They are grouped as rigid, articulated, deformable and long-horizon. — [Project page](https://dexagent1.github.io/)
- Repo task names: Place Cup in Bowl, Multi-Cup Grasping, Place Toy in Drawer, Giftbox Packing, Knot the Rope, Battery Insertion, Drawing and Wiping, Computer Installation, Open the Bottle, Scissor Cutting, Biology Experiment. — [tool_library/index.json](https://github.com/dexagent1/DexAgent/blob/main/tool_library/index.json)
- One human demonstration is recorded per task. Evaluation uses ten closed-loop trials per task with randomized initial object states. — [arXiv HTML v2](https://arxiv.org/html/2609.35318v2)
- Real-robot replay, tasks solved out of 11: DexAgent 11/11, SPIDER 6/11, V2D 5/11, GPT-6 Astra 5/11, TopoRetarget 3/11, and Dex-retargeting, Do as I Do and EgoInfinity 1/11 each. — [Project page](https://dexagent1.github.io/)
- The replay table header reads "at least one of ten trials". — [arXiv HTML v2](https://arxiv.org/html/2609.35318v2)
- Real-robot closed-loop policy success (%, 10 trials per task). — [arXiv HTML v2](https://arxiv.org/html/2609.35318v2)

| Method | Cup | Giftbox | Drawer | Rope | Scissors | Drawing | Computer | Bottle | Biology | Battery | Multi-obj | Avg |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Dex-retargeting | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0.0 |
| Do as I Do | 50 | 50 | 10 | 0 | 0 | 0 | 10 | 0 | 0 | 0 | 0 | 10.9 |
| SPIDER | 70 | 40 | 10 | 0 | 30 | 20 | 20 | 0 | 0 | 10 | 0 | 18.2 |
| TopoRetarget | 60 | 10 | 0 | 0 | 10 | 10 | 0 | 0 | 0 | 0 | 0 | 8.2 |
| EgoInfinity | 60 | 20 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 7.3 |
| V2D | 70 | 40 | 30 | 0 | 0 | 10 | 10 | 0 | 0 | 0 | 30 | 17.3 |
| GPT-6 Astra | 60 | 40 | 50 | 0 | 0 | 30 | 0 | 0 | 0 | 0 | 0 | 16.4 |
| **DexAgent** | 90 | 70 | 80 | 50 | 80 | 40 | 50 | 70 | 40 | 60 | 70 | **63.6** |

- The paper says DexAgent's 63.6 % is about 3.5× SPIDER (18.2 %) and 3.7× V2D (17.3 %). — [arXiv HTML v2](https://arxiv.org/html/2609.35318v2)
- Reconstruction on HOI4D. F-5 and F-10 are higher-is-better; CD (Chamfer distance) is lower-is-better. — [arXiv HTML v2](https://arxiv.org/html/2609.35318v2)

  | Method | Rigid F-5 | Rigid F-10 | Rigid CD | Artic. F-5 | Artic. F-10 | Artic. CD |
  |---|---|---|---|---|---|---|
  | **DexAgent** | 0.83 | 0.96 | 0.29 | 0.47 | 0.68 | 1.08 |
  | Do as I Do (best rigid baseline) | 0.72 | 0.91 | 0.49 | 0.40 | 0.61 | 1.25 |
  | FoundationPose | 0.71 | 0.91 | 0.49 | 0.40 | 0.60 | 1.26 |

- Retargeting on OakInk. Success means a mean object position error under 0.1 m and a mean rotation error under 0.5 rad. — [arXiv HTML v2](https://arxiv.org/html/2609.35318v2)

  | Method | Success (%) | E_pos (m) | E_rot (rad) |
  |---|---|---|---|
  | **DexAgent** | 85.7 | 0.03 | 0.12 |
  | Do-as-I-Do (Sharpa) | 81.0 | 0.03 | 0.15 |
  | SPIDER mjwp_act | 77.1 | 0.04 | 0.42 |
  | SPIDER mjwp | 71.4 | 0.04 | 0.57 |
  | Dex-retargeting | 28.6 | 0.08 | 0.62 |
  | Ablation: without "transition reward" | 79.0 | 0.03 | 0.14 |
  | Ablation: "annealed sampling only" | 72.0 | 0.08 | 0.32 |

**Baselines (with dates)**
- Dex-retargeting / AnyTeleop [24].
- Do as I Do: Paliwal et al., arXiv 2606.19333, June 2026.
- SPIDER: Pan et al., arXiv 2511.09484, Nov 2025.
- TopoRetarget: Wu et al., arXiv 2606.16272, June 2026.
- EgoInfinity: Wang et al., arXiv 2606.17385, June 2026.
- V2D: NVIDIA Isaac, "Video to Data", GitHub `nvidia-isaac/video_to_data`, 2026.
- GPT-6 Astra: cited only as "OpenAI (2026)", with no identifier.
- Agentic related work cited: CaP-X (arXiv 2603.22435) and GaP (arXiv 2607.05369). — [arXiv HTML v2 bibliography](https://arxiv.org/html/2609.35318v2)
- Comparison protocol: each baseline keeps its own components, missing stages get a common implementation, and all methods share the same augmentation, visual processing and policy model. — [arXiv HTML v2](https://arxiv.org/html/2609.35318v2)

**Processing time and cost**
- First video: 4.3 h. With skill reuse: 2.2 h. With asset reuse: 13.1 min. A full 100-episode run: 210 h.
- Baselines: V2D about 3.7 h per episode, GPT-6 Astra about 3.3 h.
- The paper claims a verified episode about 17× faster than V2D and 15.1× faster than GPT-6 Astra.
- The Fig. 4 caption gives a 2.1 h fresh run and reductions of 43.2 % (vs V2D) and 36.4 % (vs GPT-6 Astra).

  — [arXiv HTML v2](https://arxiv.org/html/2609.35318v2), [Project page](https://dexagent1.github.io/), [SAIL blog](https://ai.stanford.edu/blog/dexagent/)
- The README says each stage is "a long loop of model calls, so cost and duration are not known in advance".
  - `agent.budget_usd` is required for API providers.
  - Round limits: `max_rounds` is 100 per stage. Stage 3 adds an optional per-subgoal increment (`rounds_per_subgoal`, default 0), capped at 300.
  - Wall-clock limits: 60 min (Stage 1), 150 min (Stage 2) and 240 min (Stage 3).
  
  — [GitHub README](https://github.com/dexagent1/DexAgent), [dexagent.yaml](https://github.com/dexagent1/DexAgent/blob/main/dexagent.yaml)

### Inferences
- **The two speed claims fit together once you separate the two baselines.**
  - The "17×" and "15.1×" figures match a 13.1-min asset-reuse run: 3.7 h / 13.1 min ≈ 16.9 and 3.3 h / 13.1 min ≈ 15.1.
  - The 43.2 % and 36.4 % reductions match the 2.1 h figure: (3.7 − 2.1)/3.7 and (3.3 − 2.1)/3.3.
  - 2.1 h is also 210 h / 100.
  - So "17× faster" applies only when a verified asset for the same object or task already exists. A new task costs about 2–4 h of agent time per demonstration.
- **The replay metric is lenient.** "11/11 replay" counts a task when at least one of ten replays succeeds. The deployable number is the 63.6 % policy average, with per-task results from 40 % to 90 %. This is well below the team's 90–95 % M6 target. DexAgent produces verified data for one demonstration; it does not produce a robust closed-loop skill.
- I recomputed the per-row averages of the policy table and they match the paper (for example 700/11 = 63.6).
- **Treat the repo as the newer reference.** Its RL module, its larger tool count (153/208, see §3) and its method-module chain appear after the paper's text.

### Gaps
- No venue is given.
- "GPT-6 Astra" cannot be identified from the bibliography.
- The paper does not report which LLM ran its experiments or the USD cost per run.
- I found no π0.5 training code among the repo's top-level folders.
- Pass rates of the 1,500 seeds per task are not reported.
- Code was not executed.

---

## 2. scene_semantics.json: exact schema, how it is produced (models), examples

### Takeaway
`scene_semantics.json` contains **natural language only**. It is validated against a JSON Schema with 7 required top-level keys: `task_prompt`, `task_summary`, `environment`, `hands`, `objects`, `subgoals`, `task_success`.
- Objects carry `type`, `role`, `parts`, `properties`, `articulation`/`deformation` blocks and `evidence` with times.
- Each subgoal carries an `acting_hand`, exactly one `motion` from a fixed 22-value vocabulary, `object_refs`, `hand_roles` for **both** hands, and an observable `goal`. The goal is written in a restricted goal language that Stage 3 compiles into measurements.
- There are **no numeric pose, contact, force or hand-state fields**: "the numbers come in later stages".

The agent LLM/VLM writes the file from contact sheets of video frames. It calls SAM 3, SAM 2, Video Depth Anything, GeoCalib or HaMeR skills only when the frames leave a property unresolved. Three verifiers gate the output: schema, consistency and goal-language coverage.

### Cited Findings

**Contract**
- "One egocentric human video and a task prompt in; `scene_semantics.json` out … Everything in it is natural language read from the video; the numbers come in later stages." — [Stage 1 README](https://github.com/dexagent1/DexAgent/blob/main/stage1_semantic_understanding/README.md)
- The prompt says: "Stage 2 reconstructs exactly the objects you list, with exactly the properties you name; Stage 3 optimizes one trajectory per subgoal toward the goal you write."
  - Stage 1 must not write "coordinates, thresholds, simulator body names, or `task_success_predicates`".
  
  — [stage1.md prompt](https://github.com/dexagent1/DexAgent/blob/main/stage1_semantic_understanding/prompts/stage1.md)

**Exact schema, reconstructed field by field from `schema.json`** — [schema.json](https://github.com/dexagent1/DexAgent/blob/main/stage1_semantic_understanding/schema.json)

| Path | Type / allowed values | Required | Description (from the schema) |
|---|---|---|---|
| `task_prompt` | string | yes | "The prompt as given." |
| `task_summary` | string | yes | "One sentence: which hand does what to which object, in order." |
| `video` | object | no | "Clip facts read with probe_video: path, duration_s, fps, frames." |
| `environment.support_surface` | string | yes | "What everything rests on. Never an object." |
| `environment.camera` / `.notes` | string | no | "Where the camera is and whether it moves." |
| `hands.used` | array of `left` / `right` | yes | — |
| `hands.notes` | string | no | — |
| `objects[]` | array, minItems 1 | yes | Each item requires `id, name, type, role, properties, evidence`. |
| `objects[].id` | string, pattern `^[a-z][a-z0-9_]*$` | yes | "Short identifier referenced by subgoals." |
| `objects[].name` | string | yes | "Short visual noun phrase a detector can find: colour + noun." |
| `objects[].type` | `rigid` / `articulated` / `deformable` / `other` | yes | — |
| `objects[].role` | `manipulated` / `tool` / `target` / `container` / `static` | yes | — |
| `objects[].parts` | string[] | no | "Named parts when more than one matters (articulated objects always)." |
| `objects[].pieces` | {`count` int ≥ 2 (req.), `kind` (req.), `at_least` bool, `loose` bool} | no | Only for a group object (tower of loose blocks, pile of cards). |
| `objects[].appearance` | map of string → string | no | "Colour, material, markings, per part when useful." |
| `objects[].approximate_size` | string | no | "Qualitative or rough … 'palm-sized'." |
| `objects[].properties` | string[], minItems 1 | yes | "What the reconstruction must reproduce … mechanism, constraints, contact behaviour, what stays fixed." |
| `objects[].articulation` | {`moving_part`, `fixed_part`, `joint_type` ∈ `prismatic`/`revolute`/`screw`/`free_part`/`other`, `axis` (in words), `state_over_video`} all required, plus optional `range_observed` | no | E.g. "closed -> open -> closed". |
| `objects[].deformation` | {`kind`, `how_the_task_deforms_it`} | no | — |
| `objects[].initial_state` / `final_state` | string | no | — |
| `objects[].evidence` | string | yes | "Prompt words and the times or frames that confirm the object and its type." |
| `subgoals[]` | array, minItems 1 | yes | Each item requires `index, acting_hand, action, object_refs, motion, hand_roles, goal`. |
| `subgoals[].index` | int ≥ 1 | yes | — |
| `subgoals[].acting_hand` | `left` / `right` / `both` | yes | — |
| `subgoals[].action` | string | yes | "One motion, imperative, one sentence." |
| `subgoals[].object_refs` | string[], minItems 1 | yes | Ids, optionally with a part: `drawer_unit:sliding_tray`. |
| `subgoals[].motion` | `grasp_lift, carry, place, release, hold, push, pull, press, open_joint, close_joint, unscrew, screw, insert, pour, tilt, cut, write, wipe, tie, fold, regrasp, other` | yes | Fixed vocabulary of 22 values. |
| `subgoals[].hand_roles` | {`left`, `right`}, both required strings | yes | — |
| `subgoals[].goal` | string | yes | "An observable success condition for this subgoal." |
| `subgoals[].observed_outcome` | string | no | "Only when what the video shows differs from the intended goal or cannot be resolved." |
| `subgoals[].time_window_s` | [number, number] | no | — |
| `task_success` | string | yes | "Every required final physical relation in words, using separate clauses … qualitative only." |
| `notes` | string[] | no | — |

- The top level allows extra properties (`additionalProperties: true`). At finalize, the Stage 1 harness adds `input_identity`, the video identity including its sha256. — [schema.json](https://github.com/dexagent1/DexAgent/blob/main/stage1_semantic_understanding/schema.json), [run_stage1.py](https://github.com/dexagent1/DexAgent/blob/main/stage1_semantic_understanding/run_stage1.py)
- Contacts and hand states appear only as prose: in `hand_roles` (e.g. "Grasps the cup from above and lifts it off the cloth."), in `properties` (e.g. "grasped from above around its rim") and in `evidence`. There is no structured contact list, grasp type or force field. — [schema.json](https://github.com/dexagent1/DexAgent/blob/main/stage1_semantic_understanding/schema.json), [place_cup_in_bowl example](https://github.com/dexagent1/DexAgent/blob/main/stage1_semantic_understanding/examples/place_cup_in_bowl/scene_semantics.json)

**Goal language** (what makes the prose checkable)
- Each `goal` and `task_success` clause must be "measurable by Stage 3's goal gate: one relation per clause". The vocabulary includes:
  - "X is held in the left hand", "X is held clear of the table", "X is above the Y's opening"
  - "X rests inside Y", "X rests on Y", "X stands upright", "Y has not moved"
  - "the lid is closed", "X is released"
  - "the rope crosses over itself", "the rope has an overhand knot in it"
  
  `goal_language_coverage_check` names any clause it cannot measure. — [stage1.md](https://github.com/dexagent1/DexAgent/blob/main/stage1_semantic_understanding/prompts/stage1.md)
- `stage1_goal_gate` is a Stage 3 verifier: "Independently measure every Stage 1 subgoal and the task_success final scene; generated expectations cannot redefine success." — [index.json](https://github.com/dexagent1/DexAgent/blob/main/tool_library/index.json)

**Decomposition rules (abridged)** — [stage1.md](https://github.com/dexagent1/DexAgent/blob/main/stage1_semantic_understanding/prompts/stage1.md)
- One motion per subgoal: "A pick-and-place is three subgoals (grasp_lift, carry, place)".
- A repeated motion with one checkable outcome (e.g. turning a cap until loose) is one subgoal, with "repeatedly" in the action.
- A stabilizing grasp needed before the other hand acts gets its own `hold` subgoal first.
- `release` is its own subgoal only when it is a separate moment that matters.
- Objects: task-relevant only. The support surface and the hands are never objects. Write 3–6 `properties` per object.
- "a cap that comes off is a `screw` joint while attached and becomes its own rigid object once free (list both)".
- Common mistakes the prompt lists:
  - swapping left and right ("Check the forearm's side of the image");
  - typing an object from a single frame ("Only motion across frames shows articulation");
  - treating a liquid transfer or a click as observed when the frames do not show it.

**How it is produced: method and models**
- Prompt procedure:
  1. Form hypotheses from the prompt.
  2. `probe_video`, then a `make_contact_sheet` of 24–36 frames over the whole clip, then `look`.
  3. Zoomed sheets of 8–16 frames per event.
  4. Confirm types from relative motion.
  5. Call skills when the frames leave a property open: `measure_motion_timeline`, `detect_objects`/`track_objects`, `estimate_depth`, `estimate_gravity`, `extract_hand_meshes`.
  6. Count slots and pieces.
  7. Decompose into subgoals with time windows.
  8. Write the file, run the schema and consistency checks, then `finish`.
  
  — [stage1.md](https://github.com/dexagent1/DexAgent/blob/main/stage1_semantic_understanding/prompts/stage1.md)
- "The GPU perception skills (`detect_objects`, `track_objects`, `estimate_depth`, `estimate_gravity`, `extract_hand_meshes`) are used only when their packages are installed and the frames leave a property unresolved." — [Stage 1 README](https://github.com/dexagent1/DexAgent/blob/main/stage1_semantic_understanding/README.md)
- Perception components are SAM 3, SAM 2, HaMeR, Video Depth Anything, GeoCalib and SAM 3D, used for masks, tracks, depth, gravity, hand meshes and object meshes. — [GitHub README](https://github.com/dexagent1/DexAgent)
  - `extract_hand_meshes` runs ViTPose for hands and handedness, then HaMeR for MANO meshes.
  - `estimate_depth` uses Video Depth Anything (metric ViT-L).
  - `measure_motion_timeline` computes frame-difference motion energy over the left and right halves of the frame.
  
  — [index.json](https://github.com/dexagent1/DexAgent/blob/main/tool_library/index.json)
- Stage 1 can call the categories "Perception & Grounding", "Measurements" and "Scene Assertions" directly; "anything else is reachable through run_python".
  - The default prompt embeds 3 worked examples: place_toy_in_drawer, knot_the_rope and computer_installation.
  - The finish verifiers are a video-identity check, `scene_semantic_schema_check`, `scene_semantic_consistency_check` and `goal_language_coverage_check`.
  
  — [run_stage1.py](https://github.com/dexagent1/DexAgent/blob/main/stage1_semantic_understanding/run_stage1.py)
- `scene_semantic_consistency_check` checks:
  - unique ids and subgoal references that resolve;
  - consecutive ordered subgoals with time windows inside the clip;
  - acting hands that match `hand_roles` and the `hands` list;
  - type-specific blocks present and evidence that cites times;
  - the prompt's nouns covered by the objects.
  
  — [index.json](https://github.com/dexagent1/DexAgent/blob/main/tool_library/index.json)
- Paper's description: the VLM breaks the prompt into candidate objects, assumes their properties, then extracts frames and checks the assumptions against the video. The agent can call skills for depth estimation, gravity direction and human pose estimation. — [arXiv HTML v2](https://arxiv.org/html/2609.35318v2)
- Stage 1 also writes `trace.jsonl` (every model turn, tool call and verdict), `new_tools.json` and the contact sheets. — [Stage 1 README](https://github.com/dexagent1/DexAgent/blob/main/stage1_semantic_understanding/README.md)

**Example 1 (verbatim), "Put the blue cup into the green bowl."** — [place_cup_in_bowl/scene_semantics.json](https://github.com/dexagent1/DexAgent/blob/main/stage1_semantic_understanding/examples/place_cup_in_bowl/scene_semantics.json)
```json
{
  "task_prompt": "Put the blue cup into the green bowl.",
  "task_summary": "The left hand picks up the small blue cup, carries it to the green bowl and sets it down inside the bowl; the right hand rests on the table.",
  "environment": {
    "support_surface": "white tablecloth on a table",
    "camera": "head-mounted egocentric camera looking down over the table"
  },
  "hands": { "used": ["left"], "notes": "The right hand stays on the table at the lower right." },
  "objects": [
    {
      "id": "cup", "name": "small blue cup", "type": "rigid", "role": "manipulated",
      "appearance": { "body": "dark blue, slightly tapered, open top" },
      "approximate_size": "small enough to be enclosed by one hand; shorter than the bowl is wide",
      "properties": [
        "A rigid open-topped cup that is grasped from above around its rim and body with one hand.",
        "It is carried upright and set down inside the bowl, where it rests on the bowl's inner surface.",
        "It is small enough to fit inside the bowl's opening."
      ],
      "initial_state": "standing on the cloth left of centre, in front of the bowl",
      "final_state": "standing inside the green bowl",
      "evidence": "prompt: 'blue cup'; 1.5 to 2.3 s the left hand closes on it and lifts; 3 to 4 s it is lowered into the bowl and stays there."
    },
    {
      "id": "bowl", "name": "green bowl", "type": "rigid", "role": "container",
      "appearance": { "body": "bright green, square-ish with rounded corners, open top" },
      "approximate_size": "about twice the cup's width",
      "properties": [
        "A rigid open container with a stable base; its opening is wide enough to receive the cup.",
        "It stays where it is; no hand touches it."
      ],
      "initial_state": "on the cloth right of the cup, further from the operator",
      "final_state": "unchanged, with the cup inside",
      "evidence": "prompt: 'green bowl'; visible in every frame and never moved; the cup is placed into it at 3.5 to 4.3 s."
    }
  ],
  "subgoals": [
    { "index": 1, "acting_hand": "left", "action": "Pick up the blue cup.", "object_refs": ["cup"], "motion": "grasp_lift",
      "hand_roles": { "left": "Grasps the cup from above and lifts it off the cloth.", "right": "Rests on the table." },
      "goal": "The cup is held clear of the table.", "time_window_s": [1.4, 2.5] },
    { "index": 2, "acting_hand": "left", "action": "Carry the cup over the bowl.", "object_refs": ["cup", "bowl"], "motion": "carry",
      "hand_roles": { "left": "Moves the cup to above the bowl opening.", "right": "Rests on the table." },
      "goal": "The cup is above the bowl's interior.", "time_window_s": [2.5, 3.5] },
    { "index": 3, "acting_hand": "left", "action": "Set the cup down inside the bowl and let go.", "object_refs": ["cup", "bowl"], "motion": "place",
      "hand_roles": { "left": "Lowers the cup into the bowl, releases, withdraws.", "right": "Rests on the table." },
      "goal": "The cup stands inside the bowl without hand support.", "time_window_s": [3.5, 4.8] }
  ],
  "task_success": "The blue cup rests inside the green bowl; the bowl has not moved.",
  "notes": []
}
```
(Whitespace is compacted. Keys and values are unchanged.)

**Example 2 (excerpt): "Remove the bottle cap, then pour the water from the bottle into the mug."** This is close to the team's Pour-Water task. — [open_the_bottle/scene_semantics.json](https://github.com/dexagent1/DexAgent/blob/main/stage1_semantic_understanding/examples/open_the_bottle/scene_semantics.json)
- The `bottle` object is `articulated`, with parts `body`, `threaded_mouth`, `screw_cap` and `drinking_tube`. Its articulation block is `{"moving_part": "screw_cap (with drinking_tube)", "fixed_part": "body", "joint_type": "screw", "axis": "the bottle's vertical axis", "range_observed": "several full turns of the cap, then separation", "state_over_video": "capped -> cap turning (5 s to 8 s) -> cap lifted off with the tube (8.5 s) -> cap set aside; body uncapped for the rest"}`.
- `cap_assembly` is listed separately as a rigid object ("Once unscrewed it is a free object"). The `mug` has role `target`.
- 7 subgoals: hold (left), unscrew (both), grasp_lift (both), place (right), grasp_lift (left), pour (left), place (left).
- Subgoal 2: `{"acting_hand": "both", "action": "Unscrew the cap with repeated turns.", "motion": "unscrew", "hand_roles": {"left": "Resists rotation of the body.", "right": "Grips the cap from above, turns it counter-clockwise, releases and regrips for each turn."}, "goal": "The thread is fully disengaged and the cap sits on the threaded mouth."}`
- Subgoal 6 (pour): `"goal": "Intended outcome: water transfers from the bottle into the mug."`, `"observed_outcome": "The tilted bottle is held over the mug for about three seconds; a liquid stream or level change is not visible at this resolution."`.
- The file's `notes` field says: "Whether liquid actually poured cannot be confirmed from the video; the pouring posture is what the demonstration shows."
- The library's pour verifier is geometric. `tilt_pour_gate`: "a container tilted past an angle with its mouth over a target for a minimum time". A grep of `tool_library/skills` and `tool_library/verifiers` for liquid, fluid or particle matched only this gate and the pump-sprayer constructors. I did not verify which verifier Stage 3's goal gate calls for a `pour` clause. — [tilt_pour_gate.py](https://github.com/dexagent1/DexAgent/blob/main/tool_library/verifiers/tilt_pour_gate.py)

**Accuracy and evaluation of Stage 1**
- The paper reports no accuracy metric for semantic understanding. Its appendix shows only example outputs (Drawing and Wiping, Open the Bottle, Place Toy in Drawer). — [arXiv HTML v2](https://arxiv.org/html/2609.35318v2)
- The repo ships `compare_semantics.py`, which matches objects greedily and aligns subgoals by longest common subsequence. Its docstring says: "The numbers are a guide for prompt engineering, not a benchmark". — [compare_semantics.py](https://github.com/dexagent1/DexAgent/blob/main/stage1_semantic_understanding/tests/compare_semantics.py)
- The shipped `agent_output.json` for place_cup_in_bowl **disagrees with the reference**. The agent wrote "the upside-down blue cup … sets it down inside the bowl, still upside down". The reference annotation says "open top" and "carried upright". — [agent_output.json](https://github.com/dexagent1/DexAgent/blob/main/stage1_semantic_understanding/examples/place_cup_in_bowl/agent_output.json), [scene_semantics.json](https://github.com/dexagent1/DexAgent/blob/main/stage1_semantic_understanding/examples/place_cup_in_bowl/scene_semantics.json)

### Inferences
- **The schema is the most reusable part for the team.** It is a typed, verifier-checked "task card" that decouples semantics (Stage 1) from numbers (Stages 2–3).
  - Its `motion` vocabulary already covers Pour-Water (`grasp_lift`, `carry`, `tilt`/`pour`, `place`).
  - Its goal language is the same idea as the team's GT-free verifier predicates and condition guards.
- **Proposed additions for glove-rig demos** (my proposal, not DexAgent fields). The measured stream could fill:
  - per-subgoal `time_window_s` from finger-closure and wrist-speed events, instead of contact-sheet reading;
  - `acting_hand`, read from which glove's fingers close;
  - per-subgoal contact-onset and release frames;
  - optionally the grasp type (pinch vs. wrap) from glove joint angles.
  
  Keep these as optional extension keys (`additionalProperties: true` allows them) so that DexAgent's verifiers still pass.
- **Pour outcomes are posture-level only.** DexAgent's pour success is a tilt + mouth-over-target + duration gate, and its own bottle example flags that liquid transfer is unobservable. If the team needs a pour success measured on liquid or particles, that is a verifier DexAgent does not have.
- **Expect Stage 1 errors in practice.** The cup-orientation disagreement shows a VLM misreading a frame. Measured streams (glove contact events, depth-based object pose) would cut this class of error.

### Gaps
- Stage 1 accuracy over many videos is not published. The repo's comparison script is explicitly not a benchmark.
- I did not read the full goal-language grammar (`tool_library/common/final_goal_language.py`), so the complete list of measurable clause forms is not enumerated here.
- The three appendix examples in the paper were not visible in my HTML extraction. The repo versions were used instead.

---

## 3. The self-evolving tool library: initial tools, creation, verification, storage, retrieval, retirement, counts, cross-task value

### Takeaway
The library is a folder of **one-Python-file tools**. Each file carries a literal metadata header. There are two kinds:
- **skills**, which produce an asset, a pose or a motion;
- **verifiers**, which accept or reject a skill's output, usually by physics interaction in simulation.

The agent finds tools with `library_search`, reads them with `library_read`, and adds tools only through `library_create`.
- A new tool is **kept only if its own test passes on ≥ 3 distinct variations**.
- Existing tools are **frozen**: changes are forks under a new name.
- Trusted acceptance verifiers are re-run independently at stage finish, so a new tool can never grade itself.

Counts:
- Paper: 85 skills / 168 verifiers after 100 EgoDex videos, reached by sample 78; 103 / 188 overall.
- Released repo: **153 skills / 208 verifiers**.

There is **no retirement or deduplication mechanism**, and the paper admits that undetected errors propagate through the library. Cross-task benefit is shown through time (4.3 h → 2.2 h → 13.1 min) and through shared-tool tags. The paper gives no per-task ablation.

### Cited Findings

**What a tool is**
- "A skill produces an asset, pose, or motion. A verifier accepts or rejects a skill's output based on simulation interaction. Both are ordinary Python functions with typed arguments." — [arXiv HTML v2](https://arxiv.org/html/2609.35318v2)
- Each tool file starts with a module-level `TOOL = {...}` literal. `build_index.py` reads it with `ast.literal_eval`, without importing the file.
  - Required keys: `name`, `title`, `type`, `category`, `summary`, `description`, `inputs`, `outputs` (lists of `{name, type, description}`), `status`, `entrypoint`.
  - Optional keys: `requirements`, `simulators`, `tags`, `used_in`, `cli`.
  
  — [CONVENTIONS.md](https://github.com/dexagent1/DexAgent/blob/main/tool_library/CONVENTIONS.md), [tool_library/README.md](https://github.com/dexagent1/DexAgent/blob/main/tool_library/README.md)
- `status` is either `tested` ("the smoke test ran here and passed") or `ported` ("runs but needs an external model or hardware this machine could not exercise end to end"). — [CONVENTIONS.md](https://github.com/dexagent1/DexAgent/blob/main/tool_library/CONVENTIONS.md)
- Return contracts:
  - Verifiers return a dict with `ok`, `issues` ("strings a model can act on, naming what to change") and the measurements behind the verdict. They never raise on a bad input they were designed to judge.
  - Skills return a JSON-serializable dict of written paths and measured facts.
  - Misuse raises a `ValueError` that names the parameter.
  
  — [building_tools.md](https://github.com/dexagent1/DexAgent/blob/main/agent/prompts/building_tools.md)

**Categories**
- Skills: Trajectory & Execution, Object Reconstruction, Perception & Grounding, Scene Runtime & Rendering, Grasp & Poses, Measurements.
- Verifiers: Task & Rollout Gates, Grasp Stress Tests, Reconstruction Mechanism Tests, Episode Audits, Scene Assertions, Scene Compile Checks.

— [arXiv HTML v2](https://arxiv.org/html/2609.35318v2), [index.json](https://github.com/dexagent1/DexAgent/blob/main/tool_library/index.json)

**Initial tools**
- The paper says the agent starts from "a base skill set with no task-specific tools" and does not list it. — [arXiv HTML v2](https://arxiv.org/html/2609.35318v2)
- The released index has no field that marks a tool as seed vs. agent-created. 360 tools are `tested` and 1 is `ported`. — [index.json](https://github.com/dexagent1/DexAgent/blob/main/tool_library/index.json)

**Creation (the agent API)**
- `library_create`: "Add a NEW skill or verifier to the library. Existing tools are never modified; fork by reading one and creating another under a new name. … test_source must exercise at least three distinct variations and print one '[PASS] <case>' line per passing case. The tool is kept only if the test passes." — [agent/devtools.py](https://github.com/dexagent1/DexAgent/blob/main/agent/devtools.py)
- Rules from the agent's tool-building prompt:
  1. Never modify; fork, e.g. `measure_object_color` → `measure_object_color_hsv`.
  2. Generalize: "no hard-coded frame numbers, pixel boxes, colours, object names or file paths".
  3. "A tool that works on one case is not a tool."
  4. No dates in metadata; import only `tool_library.common` and third-party packages.
  5. "Build a tool when the capability is missing and will be needed again … Do not build one to wrap a single `run_python` line."
  
  — [building_tools.md](https://github.com/dexagent1/DexAgent/blob/main/agent/prompts/building_tools.md)
- Paper: improved tools are forked rather than overwritten. Each tool must pass its verifiers and the generalization test before it is stored. A reconstruction skill must rebuild 3 more variants. — [arXiv HTML v2](https://arxiv.org/html/2609.35318v2)
- A verifier needs one test case that must pass and one that must fail. A bug may be fixed in place only "together with a test that fails before the fix". — [tool_library/README.md](https://github.com/dexagent1/DexAgent/blob/main/tool_library/README.md)

**Guarding against self-grading**
- Stage 3 prompt: "Newly developed tools may help search, but cannot replace the trusted physical and task acceptance checks." Also: "The final verifier independently reruns trusted stress tests on the actual inputs." — [stage3.md](https://github.com/dexagent1/DexAgent/blob/main/stage3_trajectory_generation/prompts/stage3.md)
- `stage3_gate_suite` "Re-measures a delivered Stage 3 episode with every episode audit, goal gate, anti-tampering scene check and the Stage 4 hand-off (with randomization draws)…". — [index.json](https://github.com/dexagent1/DexAgent/blob/main/tool_library/index.json)

**Storage**
- New tools go to `tool_library/skills/<name>.py` or `verifiers/<name>.py`, with a test in `tests/test_<name>.py`. `index.json` and `TASKS.md` are regenerated, and each run lists its additions in `runs/<name>/<stage>/new_tools.json`.
- Sharing to the public library is by GitHub pull request, one tool or small family per PR.
- The full test suite runs on CPU and takes "about an hour on 4 cores".

— [tool_library/README.md](https://github.com/dexagent1/DexAgent/blob/main/tool_library/README.md)
- Object assets can also be saved. The paper says this is optional because of size variance. In code, `examples.save_assets: true` saves fully passing runs into `examples/asset_reuse/`. — [arXiv HTML v2](https://arxiv.org/html/2609.35318v2), [agent/reuse.py](https://github.com/dexagent1/DexAgent/blob/main/agent/reuse.py)

**Retrieval**
- `library_search` finds tools by keywords over name, summary, tags and category, and "exposes their callable schemas in the next round". `library_read` returns the full source and metadata. — [agent/devtools.py](https://github.com/dexagent1/DexAgent/blob/main/agent/devtools.py)
- Config `agent.tool_discovery`: `search` exposes the schemas the agent requests; `all` sends every tool in the stage's categories. — [dexagent.yaml](https://github.com/dexagent1/DexAgent/blob/main/dexagent.yaml)
- Each stage exposes only some categories directly. Stage 1 gets Perception & Grounding, Measurements and Scene Assertions. — [run_stage1.py](https://github.com/dexagent1/DexAgent/blob/main/stage1_semantic_understanding/run_stage1.py)
- Paper: tools are selected by object property and stage. No other retrieval mechanism is described. — [arXiv HTML v2](https://arxiv.org/html/2609.35318v2)

**Retirement**
- The paper describes no retirement or merging. — [arXiv HTML v2](https://arxiv.org/html/2609.35318v2)
- In the repo, a grep for retire/deprecate/prune/superseded under `agent/` and `tool_library/` finds only `retire_public_copies` in `agent/artifacts.py`, which handles artifact copies, not tools. The policy is "Do not change an existing tool's behaviour … Fork it under a new name instead". — [tool_library/README.md](https://github.com/dexagent1/DexAgent/blob/main/tool_library/README.md), [agent/artifacts.py](https://github.com/dexagent1/DexAgent/blob/main/agent/artifacts.py)
- The paper lists among its limitations that "undetected errors propagate through the library". The blog also says errors "can persist in the library". — [arXiv HTML v2](https://arxiv.org/html/2609.35318v2), [SAIL blog](https://ai.stanford.edu/blog/dexagent/)

**Counts**
- Over 100 EgoDex samples, the library reached **85 skills and 168 verifiers by sample 78**. Across EgoDex and the authors' tasks it holds **103 skills and 188 verifiers**. — [arXiv HTML v2](https://arxiv.org/html/2609.35318v2), [Project page](https://dexagent1.github.io/)
- The released `index.json` has `counts = {skills: 153, verifiers: 208}`.
  - Skills by category: Object Reconstruction 48, Grasp & Poses 30, Trajectory & Execution 26, Perception & Grounding 21, Scene Runtime & Rendering 18, Measurements 10.
  - Verifiers by category: Episode Audits 44, Scene Assertions 42, Task & Rollout Gates 33, Scene Compile Checks 31, Grasp Stress Tests 29, Reconstruction Mechanism Tests 29.
  - Beyond the 11 paper tasks, it lists "other tasks": EgoDex thread_unthread_bead_necklace, EgoDex braid_unbraid, EgoDex charge_uncharge_device and Meal Box.
  
  — [index.json](https://github.com/dexagent1/DexAgent/blob/main/tool_library/index.json)
- Examples of reconstruction skills:
  - `construct_bottle`: "A parametric bottle whose cap is held on by a real thread: rotation and lift are coupled, and the cap cannot come off without turning".
  - `construct_cup`, `construct_bowl`, `construct_hinged_lid_box`, `construct_latch_box`, `construct_scissors`, `construct_rope`, `construct_micropipette`, `construct_pc_case`, among others.
  
  — [index.json](https://github.com/dexagent1/DexAgent/blob/main/tool_library/index.json)

**Cross-task benefit**
- Agent time drops from 4.3 h for the first video to 2.2 h with skill reuse and 13.1 min with asset reuse. — [arXiv HTML v2](https://arxiv.org/html/2609.35318v2)
- The paper says library tools "are expected to be generalizable to new sample and new task". It gives no per-task reuse measurement. — [arXiv HTML v2](https://arxiv.org/html/2609.35318v2)
- My count from the `used_in` tags in `index.json`:
  - 146 of 361 tools have an empty `used_in`.
  - 43 tools are tagged as used in **all 11** paper tasks.
  - 78 tools are tagged with exactly one task.
  - 72 of 153 skills and 55 of 208 verifiers are tagged with 2 or more tasks.
  - 42 skills and 22 verifiers are tagged with 6 or more tasks.
  - Tools per task range from 60 (Drawing and Wiping) to 108 (Place Toy in Drawer).
  
  — [index.json](https://github.com/dexagent1/DexAgent/blob/main/tool_library/index.json), [TASKS.md](https://github.com/dexagent1/DexAgent/blob/main/tool_library/TASKS.md)

### Inferences
- **The growth curve suggests the library saturates on a domain.** The paper's wording ("by sample 78" of 100 EgoDex videos) implies the count plateaued for the last ~22 videos, and the repo has 43 tools tagged for all 11 tasks. Most of the speed-up probably comes from reusing reconstruction constructors and assets. The paper does not separate the two effects.
- **The `used_in` tags are incomplete** (146 tools carry none), so any reuse statistic from the repo is a lower bound.
- **Directly adoptable design rules for the team's skill library:**
  - one file per tool with a parseable metadata literal;
  - a test on 3 or more variations, and a pass case plus a fail case for verifiers, before a tool is admitted;
  - fork, never modify, with a bug fix in place only alongside a failing test;
  - verifiers return actionable `issues`;
  - categories scoped per stage;
  - trusted gates re-run at stage finish, so agent-made tools cannot grade themselves;
  - `new_tools.json` provenance per run.
  
  These rules sit naturally next to the team's existing skill cards and gates.
- **Missing pieces the team would have to add:**
  - retirement and deduplication;
  - usage and success statistics per tool;
  - version pinning of which tool version produced which admitted skill;
  - a way to stop a wrong tool from propagating. DexAgent itself names this as a limitation.

### Gaps
- The seed library contents are unknown.
- There is no per-tool success or failure statistic.
- No ablation shows a task solved with and without a given evolved tool.
- I could not tell which of the 361 repo tools were written by the agent and which by hand.

---

## 4. Human → robot hand mapping (retargeting); contact, force and tactile handling

### Takeaway
Human hand motion is used as a **prior, not a target**. Wrist pose is mapped by matching anatomical knuckle frames, with Sharpa-specific constants. Fingers are mapped by per-finger IK on fingertip targets scaled by finger length. Fingers are then curled onto the object surface, grasp search uses cross-entropy refits seeded from the human grasps, and physical stress tests filter the result. If the agent's own trajectory fails, the code falls back to SPIDER-style physics-informed retargeting, then predictive-sampling MPC, then residual PPO.

Contact and force exist only **inside simulation**: Q1 force-closure scoring, normal-force-in-range checks, lift/shake/carry/turn stress tests and force-only mechanism trials. There is **no tactile input or tactile check anywhere**, and the authors name force-sensitive interactions as a failure mode on the real robot.

### Cited Findings

**Paper**
- There are three ways to get the target hand pose: (a) direct retargeting of the human pose, (b) optimizing finger joints to reproduce the demonstrated hand–object contacts, and (c) a grasp generated from "contact, force closure, and clearance". Poses are then verified (lift/shake; slide/spin), IK solves the arm, and code-generated connecting motion follows, optionally guided by the demo trajectory. — [arXiv HTML v2](https://arxiv.org/html/2609.35318v2)
- Blog: "Human motion guides the robot rather than being copied exactly. Fingers are optimized to reproduce relevant contacts." — [SAIL blog](https://ai.stanford.edu/blog/dexagent/)
- Limitation: "Force-sensitive interactions can fail even when they pass simulation checks." Future work is stronger verification and RL as a fallback. — [arXiv HTML v2](https://arxiv.org/html/2609.35318v2), [SAIL blog](https://ai.stanford.edu/blog/dexagent/)

**Code: retargeting skills** (summaries quoted or condensed from metadata) — [index.json](https://github.com/dexagent1/DexAgent/blob/main/tool_library/index.json)
- `human_grasp_pose_prior` retargets the human hand at the contact frame (EgoDex ARKit joints, or HaMeR meshes) onto the Sharpa.
  - Wrist: matched "by matching the hands' knuckle frames". The frame origin is the centroid of the four finger knuckles, z runs wrist → middle knuckle, and y runs across the knuckles.
  - The fixed human→Sharpa map is "a 6 degree tilt and a 9 cm offset from the root to the knuckles".
  - Fingers: "per-finger IK on fingertip targets scaled by finger length".
- `human_grasp_seeds` handles every subgoal whose acting hand starts a contact (grasp_lift, hold, regrasp, pull, open/close_joint, unscrew, screw, tie, fold…).
  - It reads the human hand over that subgoal's `time_window_s`.
  - It picks frames such as "the arrival (the first frame within 1.5 cm of the closest approach)".
  - It retargets them, "snapped onto the object, the grip fingers cinched onto its surface", and outputs ranked Sharpa grasp seeds.
- `retarget_hand_motion` maps fingertip targets to finger joints by "per-finger limit-aware IK with warm starts and smoothing". It "Works with any hand whose fingers are hinge/slide chains under one root body; the wrist pose itself is handled by the arm."
- `optimize_fingertip_contacts` curls each finger until its pad just touches: "first touch (0.8 mm of interference)", and any step that would go "deeper than 1.8 mm" is reverted. It notes "the hand assets ship with contacts off", so it measures gaps with `mj_geomDistance`. It can also produce a preloaded "squeeze" variant.
- `optimize_grasp_pose` runs a cross-entropy search over wrist roll, tilts, offsets, opening and press depth. It starts from human seeds or from generator families (rigid wraps/pinches, bar, plate, flat), screens statically and for arm reach first, and runs the real grasp stress tests in parallel processes.
- `grasp_prior_from_video` reads the human's approach direction (top vs. side, and a ranked list of approach directions) from hand and object masks back-projected onto the table.
- Arm side:
  - `solve_arm_ik`: damped least squares, limit-aware, with a null-space rest pull.
  - `refit_to_real_rig`: turns a flange pose path into a "smooth, rate-limited, table-safe joint trajectory for a real arm" with optional sim-to-real base registration.

**Code: Stage 3 fallback method modules** — [index.json](https://github.com/dexagent1/DexAgent/blob/main/tool_library/index.json), [dexagent.yaml](https://github.com/dexagent1/DexAgent/blob/main/dexagent.yaml)
- `physics_informed_retargeting` runs SPIDER (Pan et al. 2025) "from its own checkout": "annealed sampling-based optimization in MuJoCo Warp on a GPU … with contact guidance" (DIAL-MPC).
  - With `source='human'`, "the demonstrator's hands (EgoDex hands.npz, or HaMeR) [are] mapped onto the Sharpa by matching anatomical hand frames".
  - The result is re-checked on the bench's own rigid runtime.
- `sampling_mpc_refinement` is predictive-sampling MPC (Howell et al. 2022) on CPU MuJoCo. The residual is "six arm-joint offsets … and one grip offset (added to every flexion joint of that hand's fingers)".
- `reinforcement_learning_tracking` is a residual PPO tracking policy, "as in ManipTrans … and DexMachina", with a DemoStart-style reset curriculum. It uses the library's numpy PPO on CPU MuJoCo, with action per station = six arm-joint offsets + one grip offset.
- Stage 3 prompt: "Use human motion only as a prior; candidate generation and search must account for robot kinematics and geometry. … Where supplied, use human hand observations through the library's retargeting and grasp-seeding tools. Otherwise use task geometry and the observed contacts." — [stage3.md](https://github.com/dexagent1/DexAgent/blob/main/stage3_trajectory_generation/prompts/stage3.md)

**Code: contact and force verifiers** — [index.json](https://github.com/dexagent1/DexAgent/blob/main/tool_library/index.json)
- `grasp_stress_test`: "Drive a posed hand through approach, close, lift, carry, turn and hold in one continuous physics rollout and fail at the first phase the object is nudged, dropped, slips or drifts."
- `grasp_shake_test`: lift, then "carry it out and back in five directions and turn the wrist about three axes; pass when the object's drift in the wrist frame stays small."
- `force_closure_check` and `rank_grasps_q1` compute the Ferrari–Canny Q1 over the contact set read from MuJoCo, with 8-edge friction cones, plus a press-vs-grip ratio. Q1 "does not replace [stress tests], because a servo-held grasp can have force closure at rest and still slip under motion."
- `contact_force_check`: "Normal force between a holder's subtree and a held body stays in a working range over the hold window". For executed episodes, `finger_servo_saturation_audit` and `contact_impulse_spike_audit` are used instead.
- Mechanism trials:
  - `thread_self_locking_test`: "Force-only trial of a screw cap: straight push/pull must not move it, a twist must unscrew it…"
  - `articulated_joint_travel_test`: pulls each joint "with a capped force".
- The paper's "w/o transition reward" and "annealed sampling only" appear only as ablation rows in the OakInk table. Their reward formulations are not described in my extraction. — [arXiv HTML v2](https://arxiv.org/html/2609.35318v2)

**Tactile**
- No `.py` or `.md` file in the repo contains the word "tactile" (my grep). In my reading, neither the paper nor the blog describes tactile or force sensing on the robot or an explicit force model. — [GitHub repo](https://github.com/dexagent1/DexAgent), [SAIL blog](https://ai.stanford.edu/blog/dexagent/), [arXiv HTML v2](https://arxiv.org/html/2609.35318v2)

### Inferences
- **The retargeting core is generic, but its constants are Sharpa-specific.** The knuckle-frame wrist mapping and finger-length-scaled fingertip IK are hand-agnostic. The 6°/9 cm anatomical offset and the axis maps must be re-measured for the O6. Thumb mapping on a hand with fewer DoF than the 22-joint Sharpa Wave will need a per-hand rule; DexAgent's per-finger IK just minimizes residual.
- **The refinement modules barely use finger DoF.** They act on 6 arm joints plus a **single scalar grip**, so in-hand finger re-coordination is not optimized there. Fine finger work comes only from the grasp-pose search.
- **Glove data does not remove the contact problem.** Glove joint angles plus tracker poses carry millimetre-scale calibration error, which still has to be "cinched" onto the object (`optimize_fingertip_contacts`) and stress-tested. What the glove removes is HaMeR's occlusion and depth ambiguity.
- **Tactile is open ground for the team.** DexAgent's force checks are simulator-internal. Contact-force targets, as in CARD or TouchBridge (§6), are the natural place to add value, using the team's O6 fingertip sensors and the M9 residual stage.

### Gaps
- The paper's reward terms (transition reward, contact guidance weights) are not specified in my extraction.
- No quantitative real-robot failure breakdown (slip vs. misalignment) is reported.
- How much of the real-robot policy success depends on Stage 3's stress tests is not ablated.

---

## 5. Inputs used, and what changes when the team has real depth (ZED 2i), wrist pose (PICO + trackers) and glove finger poses (Manus)

### Takeaway
DexAgent's required inputs are **one RGB video from a camera that does not move, plus an optional prompt**. Everything metric is estimated:
- depth: Video Depth Anything;
- gravity: GeoCalib;
- hand pose: ViTPose + HaMeR;
- camera pose: depth + robot-hand overlay;
- object masks and meshes: SAM 3 / SAM 2 / SAM 3D.

The one exception is the **EgoDex path**, which reads a dataset's recorded camera pose and 3D ARKit hand joints into `hands.npz` and so skips HaMeR. This is the slot where the team's PICO + Manus streams would plug in. With the team's sensors, the depth, gravity, camera-registration and hand-mesh estimation steps become unnecessary, and Stage 1 timing becomes easier. Object reconstruction with property verifiers, contact-aware retargeting to the robot, physics verification and DR / data generation all remain.

### Cited Findings
- Paper: the method takes "one egocentric RGB human video performing the task and one natural-language task prompt". Depth, gravity and human pose come from optional skills. Camera parameters are estimated from depth and hand overlay or set manually. — [arXiv HTML v2](https://arxiv.org/html/2609.35318v2)
- Stage 1 contract: "INPUT: one egocentric RGB video of a human performing the task, and one natural-language task prompt. Nothing else exists yet." — [stage1.md](https://github.com/dexagent1/DexAgent/blob/main/stage1_semantic_understanding/prompts/stage1.md)
- Config `inputs`:
  - `video`: "the human demonstration, filmed by a camera that does not move";
  - `task`: optional, and Stage 1 infers it when empty;
  - `setup`, `library`;
  - `egodex_hdf5`: optional EgoDex episode.
  
  `camera.source` is `setup`, `given` (intrinsics/extrinsics or a 4×4 matrix file) or `estimate` (from the table plane; needs intrinsics or FOV). The config has no depth, stereo, glove or hand-pose input field. — [dexagent.yaml](https://github.com/dexagent1/DexAgent/blob/main/dexagent.yaml)
- EgoDex path: `read_egodex_episode` reads "the camera intrinsics …, the per-frame camera pose and 3D skeleton (transforms/*, ARKit world, gravity-aligned y-up)".
  - It builds the table plane from the low percentile of fingertip heights.
  - It writes `camera.json`, `episode.json` and `hands.npz` ("every joint's 3D rig position and 2D pixel per frame").
  
  — [read_egodex_episode.py](https://github.com/dexagent1/DexAgent/blob/main/tool_library/skills/read_egodex_episode.py), [index.json](https://github.com/dexagent1/DexAgent/blob/main/tool_library/index.json)
- `human_grasp_pose_prior`, `human_grasp_seeds` and `physics_informed_retargeting(source='human')` accept "EgoDex ARKit joints … or HaMeR meshes". — [index.json](https://github.com/dexagent1/DexAgent/blob/main/tool_library/index.json)
- When only RGB is available:
  - `estimate_depth`: "Metric depth is what puts the reconstructed scene in metres: object placement, scale and the table plane are read from it".
  - `extract_hand_meshes`: "The output npz is what hand retargeting and the robot's initial pose are read from".
  - `fit_object_poses` fits meshes by "mask chamfer, inverse-depth and gravity losses".
  - `register_camera_hand_overlay` estimates the camera by rendering the robot hands at home and maximizing overlap with the human hand masks.
  - `place_egodex_camera_for_reach` searches where to "stand" an EgoDex head camera on the bench so that all objects fall inside the arms' reach.
  
  — [index.json](https://github.com/dexagent1/DexAgent/blob/main/tool_library/index.json)
- The real robot carries a RealSense D435 ego camera and two ZED Mini wrist cameras, and Stage 4 renders the ego view and both wrist views for training. The method's input from the human demonstration is still RGB only; no sensor depth is consumed from the demo. — [arXiv HTML v2](https://arxiv.org/html/2609.35318v2), [stage1.md](https://github.com/dexagent1/DexAgent/blob/main/stage1_semantic_understanding/prompts/stage1.md)
- Stage 1's prompt lists left/right swapping as a common mistake, and Stage 1 reads time windows "off the sheets or the motion timeline". — [stage1.md](https://github.com/dexagent1/DexAgent/blob/main/stage1_semantic_understanding/prompts/stage1.md)

### Inferences
**What each DexAgent component needs once ZED 2i depth, PICO wrist pose and Manus finger poses are available:**

| DexAgent component | Role in DexAgent | With the team's sensors |
|---|---|---|
| `estimate_depth` (Video Depth Anything) | metric scale, table plane, object placement | **Unnecessary.** ZED 2i stereo depth replaces it. Keep a check for depth holes on thin or transparent objects; DexAgent ships `fit_placement_through_transparent` for that case. |
| `estimate_gravity` (GeoCalib), table plane | up direction | **Unnecessary or easy.** Fit a plane to the ZED point cloud, or use the rig's IMU if available. |
| Camera registration (`register_camera_hand_overlay`, `register_table_camera`, `place_egodex_camera_for_reach`) | camera pose in the robot frame | **Replaced by one-time calibration** of ZED ↔ PICO tracker frame ↔ robot base. This is still a step and a source of error. It is unnecessary only if demos are recorded at the robot table in the robot frame. |
| `extract_hand_meshes` (ViTPose + HaMeR) | 3D hand / MANO per frame | **Unnecessary.** PICO wrist pose + Manus joints give the 3D hand directly. Write a `read_glove_episode` skill that emits the same `hands.npz` + `camera.json` the EgoDex path produces, with time sync and a joint-name map to the ARKit-style skeleton the retargeting tools expect. |
| Stage 1 timing, acting hand, contact events (contact sheets, `measure_motion_timeline`) | subgoal windows | **Much easier.** Finger-closure and wrist-speed events from glove and trackers give windows and acting hand; the VLM keeps naming, typing and goal writing. |
| Stage 1 semantics (objects, types, properties, goal clauses) | task contract | **Still needed.** The sensors do not tell what an object is, what its mechanism is, or what success means. |
| Object masks/tracks (SAM 3 / SAM 2) and meshes (SAM 3D, parametric `construct_*`) | object geometry and 6-DoF trajectory | **Still needed, easier.** RGB-D makes scale and pose fitting better conditioned (e.g. FoundationPose-style RGB-D tracking). |
| Stage 2 property verifiers (mass, resting stability, joint axis/range, self-locking) | physically correct twin | **Still needed.** No demo sensor measures mass, friction or joint stiffness. |
| Stage 3 retargeting + contact cinching + grasp search + stress tests | robot-feasible grasps and motion | **Still needed.** The embodiment gap (O6 vs. human hand, OpenArm vs. human arm) and glove calibration error remain. The seeds get better: real 3D finger joints instead of HaMeR guesses. |
| Stage 3 fallback modules (SPIDER / MPC / residual RL) | physics-consistent tracking | **Still needed,** and must be re-hosted in Isaac Lab or kept in MuJoCo as a side sandbox. |
| Stage 4 randomize + feasibility filter | DR episodes | **Still needed.** This is the core of M6's "DR on, fresh seeds". |
| Stage 4 VOID plate + Blender composite | photo-real robot video on the human background for VLA training | **Optional.** Needed only if the team trains a VLA on composited human-scene video. It needs a GPU of at least 40 GB; a 24 GB 4090 would not fit VOID's 38 GB peak. |

- **Head-mounted vs. fixed ZED.** If the ZED 2i is head-mounted (moving), DexAgent's "camera that does not move" assumption breaks for the plain-video path. The EgoDex path handles per-frame camera pose, so a PICO-tracked camera pose should go through the EgoDex-style route.
- **Practical consequence.** About half of DexAgent's GPU perception stack (VDA, GeoCalib, HaMeR, overlay calibration) is replaced by the team's sensors. The agentic parts that carry the value — Stage 1 semantics, Stage 2 property verification, Stage 3 grasp search and verification — remain and transfer.

### Gaps
- DexAgent has not been run with real depth or glove input. Whether measured hand poses improve its retargeting success is untested; OakInk results use dataset hand poses, not HaMeR.
- The exact joint naming and format `hands.npz` expects should be checked in `read_egodex_episode.py` and `common/human_prior.py` before writing a glove adapter. I read only the metadata and the write call.

---

## 6. Other recent (2026-10-13 → 2026-12-13) agentic or video-to-skill systems for dexterous hands, plus older baselines (dated)

### Takeaway
Within the window, one system is the closest direct analogue of DexAgent: **Demo2Skill** (2026-11-29). It is agentic code-based Real2Sim plus agent-driven trajectory synthesis plus callable skills for a "robo-use agent", and it publishes no numbers in its abstract. The other in-window work moves away from pure kinematics toward **contact and tactile preservation**:
- CARD (contact force targets; video, mocap and tactile-glove input; 10-27, v2 12-08);
- TouchBridge (tactile wearable → VLA; 10-29);
- DexStitch (per-finger contacts, skill composition; 10-13).

Toward **RL generalization from one trajectory**: AdaDex (10-20). Several highly relevant items fall just before the window: Dex-One2Many (10-08), Hand2Robot (10-11) and OmniHOI (10-07/14). DexAgent's own baselines (SPIDER, Do as I Do, V2D, TopoRetarget, EgoInfinity) are older.

### Cited Findings

**In window**
- **Demo2Skill** (arXiv 2611.39453, v1 2026-11-29; Xiao, Hao, Liu, Ye, Zhou, Gao, Xie, Yi). Three modules:
  1. "Agentic code-based Real2Sim": a parameterized scene from video, refined by multi-view comparison and MuJoCo tests, with verified modeling procedures kept.
  2. Agent-driven dexterous trajectory synthesis: organizes operations, transfers human hand motion, and refines contact in simulation.
  3. Skill acquisition: adapts verified programs across object geometries and trains a VLA from successful rollouts. Skills are reused by a "robo-use agent".
  
  Input: egocentric human videos. The abstract has no numbers, hand or robot names. Project page orangerangeangenge.github.io/Demo2Skill/; no code listed. — [arXiv abs](https://arxiv.org/abs/2611.39453)
- **CARD: Contact-Anchored Retargeting** (arXiv 2610.36539, v1 2026-10-27, v2 2026-12-08; Dai, He, Hogan, Pan, Fu, Hsieh, Liu, Malik, Shi, Sharma).
  - "Simulator- and object-free". It retargets demonstrations while preserving **contact force targets**.
  - Inputs: video, motion capture and **tactile gloves**, unified through a shared hand-contact representation. A video-to-contact model, Vid-HACO, handles video.
  - On hardware, a tactile tracking controller maintains the contact targets during open-loop replay.
  - Contact is maintained on 43–78 % of contact frames, vs. under 10 % for kinematic methods and 22.5 % for object-aware methods.
  - On GRAB, it raises physics-based retargeting's strict success from 12 % to 32 %.
  
  — [arXiv abs](https://arxiv.org/abs/2610.36539)
- **TouchBridge** (arXiv 2610.40349, v1 2026-10-29, v2 2026-11-17; Zhang … Huazhe Xu).
  - A wearable interface with visual + fingertip tactile sensing. Tac-Retarget aligns fingertip contact patches without an object mesh, pose estimate or simulation.
  - The converted demos fine-tune a pretrained VLA: 72.5 % average success vs. 77.5 % with an equal number of teleop demos. Collection is 7.0× faster.
  - It beats DexPilot by 25.0 pp and UniDex by 42.5 pp, on 4 real contact-rich tasks.
  
  — [arXiv abs](https://arxiv.org/abs/2610.40349)
- **AdaDex / Hybrid Dexterous Mimicking** (arXiv 2610.28628, 2026-10-20; Kuang … Tulsiani).
  - Goal-conditioned RL. One shared policy trains on motion-tracking environments (dense tracking reward) and on generalization environments (noised initial states and goals, sparse success reward).
  - Input: a single few-second hand-object trajectory from mocap or from HOI reconstruction of RGB(D) video.
  - Skills: functional grasping, reposing, in-hand reorientation with finger gaiting, throw-and-catch.
  - Claims "transfer across simulators and to the real world". The abstract has no numbers.
  
  — [arXiv abs](https://arxiv.org/abs/2610.28628)
- **DexStitch** (arXiv 2610.17789, 2026-10-13; Choi et al.).
  - Long-horizon human videos are segmented by a skill classifier (92.4 % frame agreement).
  - Per-finger human-object contacts guide retargeting and "robotic inpainting".
  - A skill-conditioned policy is pretrained on synthetic data, then fine-tuned with a small amount of teleop.
  - Results: 80.0 % single-skill and 77.5 % sequence success on 4 household skills.
  
  — [arXiv abs](https://arxiv.org/abs/2610.17789)

**Just before the window (labelled)**
- **OmniHOI** (arXiv 2610.10855, v1 2026-10-07, v2 2026-10-14).
  - Monocular RGB → HOI → contact-geometry retargeting with "physics-in-the-loop refinement", on 5 hands with 6–22 DoF.
  - 150 mocap trajectories: 39–89 % vs. ≤ 31 % for prior methods. 60 monocular clips: 53 % vs. 28 %.
  - Executed on a real bimanual robot.
  
  — [arXiv abs](https://arxiv.org/abs/2610.10855v1)
- **Hand2Robot** (arXiv 2610.15769, 2026-10-11).
  - Object-centric 4D hand reconstruction: a temporally consistent object pose is chosen from per-frame candidates, and staged 2D alignment plus object-local contact constraints refine hand and finger joints.
  - Retargeted demos post-train policies on 3 real tasks. The abstract has no numbers.
  
  — [arXiv abs](https://arxiv.org/abs/2610.15769)
- **Dex-One2Many** (arXiv 2610.12470, 2026-10-08).
  - One human video becomes sequential scene graphs that guide RL. The relation constraints, rather than exact poses, generate diverse reset states, and each stage gets dense rewards.
  - Trained entirely in simulation, it transfers zero-shot to a real multi-fingered hand on 5 tasks.
  - It is "6.5 % in seen configurations" above baselines, and the gap widens to 71 % in unseen ones.
  
  — [arXiv abs](https://arxiv.org/abs/2610.12470)

**Older baselines and related systems (dated)**
- **V2D, NVIDIA Isaac "Video to Data"** (GitHub, 2026).
  - A LangGraph video-ingestion agent: action clips, entity-relation scene graph, SigLIP-2 embeddings.
  - Containerized reconstruction: MoGe depth, Grounding DINO/SAM2 masks, meshes, FoundationPose 6-DoF, SMPL / SAM3D-Body.
  - Robotic grounding: retargeting, then **Isaac Lab 2.3.1** RSL-RL PPO, then GR00T N1.7 fine-tuning. Sharpa embodiments are verified.
  - Only ingestion is agentic; reconstruction and grounding are fixed pipelines.
  
  — [V2D GitHub](https://github.com/nvidia-isaac/video_to_data). In DexAgent's evaluation, V2D scored 5/11 replay, 17.3 % policy success and about 3.7 h per episode. — [arXiv HTML v2](https://arxiv.org/html/2609.35318v2)
- Other DexAgent baselines and related work:
  - SPIDER (arXiv 2511.09484, Nov 2025);
  - Do as I Do (arXiv 2606.19333, Jun 2026);
  - TopoRetarget (arXiv 2606.16272, Jun 2026);
  - EgoInfinity (arXiv 2606.17385, Jun 2026);
  - Lum et al., "Crossing the human-robot embodiment gap with sim-to-real RL using one human demonstration" (arXiv 2504.12609, Apr 2025);
  - agentic CaP-X (arXiv 2603.22435) and GaP (arXiv 2607.05369).
  
  — [arXiv HTML v2 bibliography](https://arxiv.org/html/2609.35318v2)
- **Video2Sim2Real** (arXiv 2606.08828, Jun 2026): "Full-Stack Autonomous Dexterous Skill Acquisition from a Single Human Video". Title and listing only; not opened. — [arXiv HTML](https://arxiv.org/html/2606.08828v1)
- **Search-snippet only** (not opened, so treat as unverified):
  - VisTacAlign (arXiv 2609.30959, Sep 2026): glove-tracked hand motion mapped to a 17-DoF tactile robot hand.
  - DexSuite (arXiv 2610.37799): an all-in-one dexterous simulation framework on Genesis.
  - Uni-Skill (arXiv 2603.02623): a self-evolving skill repository for general manipulation.
  - Dex-X (arXiv 2609.07747): visual-tactile dexterous manipulation from human videos with simulated interaction.
  
  — [VisTacAlign PDF](https://arxiv.org/pdf/2609.30959), [DexSuite PDF](https://arxiv.org/pdf/2610.37799), [Uni-Skill PDF](https://arxiv.org/pdf/2603.02623), [Dex-X PDF](https://arxiv.org/pdf/2609.07747)

### Inferences
**Comparison for the team's purposes** (my synthesis of the findings above):

| System (date) | Demo input | Agentic? | Sim | Contact / tactile | Output | Most relevant milestone |
|---|---|---|---|---|---|---|
| DexAgent (09-28 / 10-02) | 1 RGB video (+ EgoDex 3D joints) | Yes: 4 agent stages + self-evolving tools | MuJoCo (+ Isaac Sim deformables) | sim force closure and stress tests; no tactile | verified trajectories → 500 DR episodes → π0.5 | M6 front end, library design |
| Demo2Skill (11-29) | egocentric video | Yes: code-based Real2Sim + skill reuse by an agent | MuJoCo tests | contact refinement in sim | callable skills + VLA | M6, skill-library design |
| CARD (10-27 / 12-08) | video, mocap, **tactile glove** | No | sim-free retargeting; physics-based variant | **contact force targets**, tactile tracking controller | robot actions + force targets | M9 (real residual / replay), glove path |
| TouchBridge (10-29 / 11-17) | wearable with **fingertip tactile** | No | none | tactile patch retargeting | VLA fine-tune data | M9, tactile data path |
| AdaDex (10-20) | 1 mocap or HOI trajectory | No | massively parallel RL | — | generalizing RL skill | **M6 / M8** (one demo → robust skill) |
| DexStitch (10-13) | long human videos | No (classifier) | — | per-finger contacts | skill-conditioned policy | M7 (skill segmentation / composition) |
| Dex-One2Many (10-08, pre-window) | 1 video → scene graphs | No | RL in sim | — | zero-shot real policy | **M6 / M8** |
| V2D (2026, baseline) | RGB / stereo video | Ingestion only | **Isaac Lab 2.3.1** | — | PPO policies, GR00T N1.7 fine-tune | Isaac Lab integration reference |

- **For M6's 90–95 % target, the RL-from-one-trajectory line fits better than DexAgent's open-loop data synthesis.** AdaDex's tracking + generalization environments and Dex-One2Many's relation-based reset states fit better because they train closed-loop policies under DR. DexAgent's strength is automating the semantic → twin → feasible-reference part.
- **For the glove and tactile path, CARD is the most directly relevant new item.** It explicitly accepts tactile-glove and mocap input and outputs force targets. The Manus glove gives kinematics only unless it is a tactile variant, so CARD's video-to-contact or kinematics-to-contact estimation may still be needed.
- **V2D is the only one already on Isaac Lab**, and it uses GR00T N1.7, which is the team's stack. Its agentic part covers only ingestion.

### Gaps
- Demo2Skill's numbers, hands and code status beyond the abstract are unknown; I did not open its PDF or project page.
- AdaDex's simulator, hands and numbers are not in its abstract.
- I found no December 2026 (2612.xxxxx) dexterous agentic paper in these searches. That is not proof that none exists.
- Snippet-only items need verification before they are cited.

---

## 7. How much DexAgent helps the team, and how to adapt it (O6 + OpenArm, Isaac Lab; M6–M9)

### Takeaway
DexAgent is most useful as a **design template and a partially reusable code base** for the "one demo → verified twin → verified reference trajectory → DR episodes" front end. That front end is M6's data side. Its typed task contract, verifier-gated stages, cross-stage repair and tool-library governance transfer almost unchanged.

It does **not** deliver M6's closed-loop 90–95 % fresh-seed success: its own real policy average is 63.6 %. It has no human-correction / DAgger loop (M7), only a CPU residual-PPO fallback rather than RL at scale (M8), and no tactile or real-world residual learning (M9).

Porting costs:
- the physics verifiers are all MuJoCo (MJCF), not Isaac Lab;
- the retargeting constants are Sharpa-specific;
- the Stage 4 photo-real compositing needs a GPU of at least 40 GB.

### Cited Findings
- "Every skill and verifier in the tool library takes the scene, the body names and the joint names as arguments, so a different arm, hand or station layout changes this folder only."
  - To use your own robot, copy `setup/`: give `scene.xml` (table top at z = 0, robots, a `home` keyframe, an `ego` camera) and `setup.yaml` (stations: base body, arm joints, hand root body, wrist and finger joints, home pose; cameras; physics).
  
  — [setup/README.md](https://github.com/dexagent1/DexAgent/blob/main/setup/README.md)
- Physics is validated on MuJoCo 3.10, with Isaac Sim 5.0 only for deformable cords. "A missing tool package reports itself when called, and the agent then uses another tool." — [GitHub README](https://github.com/dexagent1/DexAgent)
- To avoid API charges, the README suggests running the pipeline "through a coding agent's subagent using the tool-call CLI". — [GitHub README](https://github.com/dexagent1/DexAgent)
- `compute.launcher` can run batches elsewhere on a shared filesystem (e.g. `srun`). Search tools use `workers` CPU processes. — [dexagent.yaml](https://github.com/dexagent1/DexAgent/blob/main/dexagent.yaml)
- Stage 4's `plate` step needs ≥ 40 GB GPU memory; VOID peaked at 38 GB. — [Stage 4 README](https://github.com/dexagent1/DexAgent/blob/main/stage4_robot_data_generation/README.md)
- Failure handling the team could reuse:
  - `diagnose_stage3_failure` classifies a failure as one of: unreachable, no stress-test pass, slip in carry, hand-hand or arm collision, joint speed, goal not met, Stage 4 cannot randomize, physics audit, upstream suspect, thin object, or needs a steadying hand. It "returns ranked concrete repairs".
  - `execute_subgoal_plan` stops "at the first subgoal that fails".
  - `search_subgoal_variants` re-searches the failing subgoal from the state of the last passing one.
  - `adapt_trajectory_to_layout` does object-anchored warping to displaced objects and accepts only feasible layouts.
  
  — [index.json](https://github.com/dexagent1/DexAgent/blob/main/tool_library/index.json)
- Paper limitations: semantic and geometric errors, incomplete verification, sim-to-real gaps, error propagation through the library, and force-sensitive failures. Future work: stronger verification and RL as a fallback. — [arXiv HTML v2](https://arxiv.org/html/2609.35318v2)
- Policy result: 63.6 % average real success with π0.5 fine-tuned on 500 episodes per task. — [arXiv HTML v2](https://arxiv.org/html/2609.35318v2)

### Inferences
**Mapping to M6–M9**

| Milestone | What DexAgent provides | What it lacks / what to add | Better-matched recent work |
|---|---|---|---|
| **M6** (one human demo → skill, DR on, fresh seeds 90–95 %) | Stage 1 contract + goal gate; Stage 2 twin with property verifiers and parametric constructors (`construct_bottle` with a real thread, cups, bowls…); Stage 3 human-seeded grasp search + stress tests + feasible reference; Stage 4 seed sampling + feasibility filter (1,500 → 500) as a DR layout generator | A **closed-loop** policy robust under DR. DexAgent's randomization adapts one open-loop trajectory per layout; it does not train a skill to recover. Fresh-seed evaluation of a closed-loop policy is not part of DexAgent. | AdaDex (hybrid tracking + generalization environments), Dex-One2Many (relation-based reset states), the team's own residual RL |
| **M7** (human correction → recovery skills / DAgger) | Failure taxonomy (`diagnose_stage3_failure`); per-subgoal execution that stops at the first failure; `search_subgoal_variants` from failure states; cross-stage repair | Any human-in-the-loop channel. Proposal: record the correction with the same ZED + PICO + Manus rig, starting from the failure state; process it with Stage 1 as a new subgoal-level demo; admit it as a recovery skill whose preconditions are the failure class. DAgger labels need on-policy states, which DexAgent never visits. | DexStitch (skill segmentation and transitions) for composing recovery into sequences |
| **M8** (RL at scale) | A reference trajectory, a twin, and verifier predicates usable as reward and termination terms; `reinforcement_learning_tracking` (CPU numpy PPO, 6 arm offsets + 1 grip scalar) as a concept | Massively parallel RL with full finger DoF in Isaac Lab. DexAgent's RL is a single-reference fallback, not a scaling path. | AdaDex, Dex-One2Many, V2D's Isaac Lab RSL-RL route |
| **M9** (real-robot residual fine-tuning) | `refit_to_real_rig` (smooth, rate-limited, table-safe real joint trajectories with base registration); 3-view rendering for VLA observations | Tactile and force feedback, and real-world residual learning. The paper names force-sensitive interactions as a failure mode. | CARD (contact force targets + tactile tracking controller), TouchBridge (tactile retargeting → VLA) |

**Adopt, adapt or skip**
- **Adopt as-is (design or code):**
  - the `scene_semantics.json` schema and goal language;
  - the Stage 1 prompt rules (one motion per subgoal; hold before act; cap = screw then free object);
  - the tool-library conventions and the `library_search` / `library_read` / `library_create` API with the ≥ 3-variation admission test;
  - trusted re-verification at stage finish;
  - cross-stage `report_blocked` repair, stall rules and per-stage round, wall-clock and USD budgets;
  - the grasp stress-test battery logic (approach / close / lift / carry / turn / hold; shake in 5 directions × 3 wrist axes; Q1; normal-force window).
- **Adapt:**
  1. Write an O6 + OpenArm `setup/` (MJCF) if MuJoCo stays the agent's fast verification sandbox, or port the key verifiers (`stage1_goal_gate`, `grasp_stress_test`, `force_closure_check`, `penetration_check`, the articulation tests) to Isaac Lab.
     - Thresholds such as 0.8 mm / 1.8 mm interference were tuned for MuJoCo contacts and must be re-tuned for PhysX.
     - Grasps verified in one simulator should be re-checked in the other before admission.
  2. Re-measure the human→O6 anatomical frame mapping (DexAgent's 6° / 9 cm is Sharpa-specific) and define thumb handling.
  3. Write a `read_glove_episode` skill that emits EgoDex-format `hands.npz` + `camera.json` from ZED 2i + PICO + Manus. HaMeR, VDA, GeoCalib and overlay calibration then drop out.
  4. Use glove-derived contact and timing to pre-fill or cross-check Stage 1 time windows and acting hand.
- **Skip unless needed:**
  - VOID / Blender compositing: only for a VLA trained on human-background video, and it needs ≥ 40 GB;
  - EgoDex camera placement;
  - Sharpa- and YAM-specific assets.
- **Expected effect** (judgement, not measured):
  - DexAgent should mostly shorten the path from a new task to a verified twin and reference, which DexAgent itself measured at 2–4 h of agent time per new demo and about 13 min when assets repeat.
  - It will not by itself lift fresh-seed success to 90–95 %. That still has to come from closed-loop training under DR (M8-style RL or the team's residual RL) and from M7 corrections.
- **Risk:**
  - Agent-created tools persist with no retirement. Add admission gates, version pinning and a deprecation path from day one.
  - DexAgent's 63.6 % real result after all of its verification shows that sim-verified feasibility does not equal real robustness. This matters most for force-sensitive Pour-Water / insertion-like contacts.

### Gaps
- Effort to port DexAgent's MuJoCo verifiers to Isaac Lab, and cross-simulator agreement of its grasp verdicts, are unknown.
- Whether DexAgent's Stage 3 succeeds with a lower-DoF hand like the O6 is untested; only the 22-joint Sharpa Wave is reported.
- No public data shows how DexAgent-generated data combines with RL fine-tuning or with human corrections.
- The USD cost per demo with an Opus-class model is not reported.
