# Base skill libraries: GaP's MORSL, VABAR's skill library, graph-robots/open-robot-skills, and how growing skill libraries are managed

Scope note: today is 2026-12-13, and every source was accessed then. This note goes deeper than `../Agentic 技能學習系統化方法/listed_projects_graph_robots_embodiedswe_rsi.md` and does not repeat its result tables or its RSI feedback findings.

Repository facts come from the public GitHub REST API and raw files, fetched 2026-12-13. The per-branch skill and script counts are my own. I counted `skills/*/SKILL.md` and the non-underscore `skills/*/scripts/*.py` files in each git tree. Applied to branch `agentic-r2s2r`, this method gives 30 skills and 72 scripts, the same figures the RSI paper reports.

Abbreviations:
- ORS = graph-robots/open-robot-skills
- RSI study = arXiv 2611.09030, "A Controlled Study of Models, Skills, Feedback, and Curriculum in Agentic Robotics"
- ILA = Isaac Lab Arena

Text under "Inferences" is my interpretation. Every other line has a source.

## Q1. GaP's MORSL: name, contents, interfaces, assumed robots, how skills are added and used

### Takeaway
MORSL stands for "Modular Open Robot Skill Library". The GaP paper counts 51 initial skills, but that count mixes model-backed primitives (detectors, segmenters, cuRobo planners, geometry utilities) with about a dozen composite skills. It assumes:
- a Franka with a parallel gripper,
- a UR5 for cable insertion,
- bimanual Franka in sim.

It says nothing about dexterous hands, a contribution process, or versioning.

The public successor is ORS (see Q3). ORS is smaller and organized differently. The public GaP v1 engine explicitly cut four things: learned grasp planners, Isaac-based rehearsal, bimanual skills, and contact-rich insertion.

### Cited Findings
**Name and counts**
- The abstract says "Modular Open Robot Skill Library (MORSL)". The contributions list calls it "an open, evolving Modular Open Robot Skill Library (MORSL) with 51 initial skills" — [GaP arXiv 2607.05369v3, 4 Nov 2026](https://arxiv.org/html/2607.05369v3)
- The VABAR page uses the same expansion: VABAR "extends the Modular Open Robot Skill Library" — [VABAR page, undated, anonymous, under ICRA 2027 review](https://vabar-benchmark.github.io/)
- Section 4.1 splits the 51 skills as follows — [GaP arXiv v3](https://arxiv.org/html/2607.05369v3):
  - perception: 15 (SAM2/3, Grounding DINO, OWL-ViT, Molmo, a general-purpose VLM)
  - grasp planning: 5 (Contact GraspNet, GraspGen, M2T2)
  - motion planning: 8 (cuRobo and cuRobov2)
  - 2D/3D vision utilities: 15 (NumPy, OpenCV)
  - verification and control: "8 additional verification and control primitives" (not named in the visible text)
- The project page lists the types as "perception, grasp planning, motion planning, 2D/3D vision, ROS translation, verification", with no per-type counts — [GaP project page, accessed 2026-12-13](https://graph-robots.github.io/gap/)

**Layers in the paper's appendix (Appendix D)**

All items below are from [GaP arXiv v3](https://arxiv.org/html/2607.05369v3).
- **"Composite/atomic" skills:**
  - perception: perception_single, perception_multi, perception_any, perception_subpart, track_object
  - grasping: grasp_curobo_obb, grasp_moe, grasp_short_axis, grasp_direct_ik
  - other: transport_to_drop, run_policy, bimanual_crate_lift
- **"Primitive" services:**
  - detection and segmentation: grounding_dino.Detect, owlvit.Detect, sam3.SegmentText/Point/Box, sam2.SegmentBox/Point, sam3_tracker.Init/Update/CloseTracker, sam3d.GenerateMesh
  - vision-language: molmo.PointPrompt/Query/QueryYesNo, vlm.Query/QueryYesNo
  - grasp generation: graspgen.PlanFromPointCloud/ScoreGrasps, graspnet.PlanFromDepth/PlanFromPointCloud, m2t2.PlanFromPointCloud
  - motion: ten curobo.* planners, IK and validators, plus pyroki.SolveIK and pyroki.PlanLinear
  - geometry: geometry_svc.* (FilterNoise, ComputeOBB, TopDownGraspFromOBB, …)
- **Robot, gripper and simulator control primitives:**
  - robot: GetEEPose, GoToPose ("IK-based move with no collision avoidance"), GoToPoseCartesian, ExecuteJointTrajectory, MoveToJoints, GoHome, GoToPoseArm/Both, MoveToJointsBoth, ApplyPolicyAction
  - gripper: Open, Close, GetPosition, GetPose
  - observation: GetObservation, GetCameraPose
  - simulator bridge: Init, Reset, StepOnce, GetState, CheckTaskCompletion, …
- **How skills are declared:**
  - Composite skills are "materializable subgraphs authored by composing other skills."
  - "Every skill is declared by the same metadata schema — a name, a description, and its typed inputs and outputs."
  - "Each skill declares its inputs, outputs, semantic parameters, and pre-conditions."
  - The library "uses agentic tool-use conventions (e.g., Anthropic's Skill.md", with "extensions for graph declarations."

**How GaP uses skills (paper and public engine)**
- The skill catalog is filtered by deployment: "Skills whose required services are not deployed do not appear in Available Skills." The planner can call "report_missing_capability(name, why) if no skill in the catalog covers a step the task requires" — [GaP arXiv v3](https://arxiv.org/html/2607.05369v3)
- In the public engine, the coordinator sees only a skill's name and description. The subgraph agent gets the full SKILL.md plus the schemas of its `gap.allowed_tools`. `exit_conditions` become conditional edges, and "generated subgraphs must declare exactly this set" — [graph-as-policy docs/skills.md, main, retrieved 2026-12-13](https://github.com/graph-robots/graph-as-policy/blob/main/docs/skills.md)
- The public format drops the paper's layering: "All skills are flat — there is no atomic/composite distinction." There are two bundle kinds — [graph-as-policy docs/skills.md](https://github.com/graph-robots/graph-as-policy/blob/main/docs/skills.md):
  - *tools*, named after a model, "with no task strategy";
  - *skills*, named after a capability, which "own subgraphs".

**Assumed robots and end effectors**
- The paper names a Franka ("one Franka robot arm from the LIBERO benchmark"), a UR5 with a ZED Mini wrist camera (cable insertion), and bimanual Franka (crate washing) — [GaP arXiv v3](https://arxiv.org/html/2607.05369v3)
- It names "panda_hand" (in pyroki.SolveIK) and the "Franka gripper" — [GaP arXiv v3](https://arxiv.org/html/2607.05369v3)
- grasp_short_axis says "the jaws close across the narrow dimension." Robotiq, suction and dexterous hands are not mentioned — [GaP arXiv v3](https://arxiv.org/html/2607.05369v3)
- Gripper state is a scalar: "fraction (0 closed → 1 open)" — [GaP arXiv v3](https://arxiv.org/html/2607.05369v3)
- The project page summarizes the robots as "Franka · UR5 · bimanual Franka" — [GaP project page](https://graph-robots.github.io/gap/)
- The public engine has two real-robot connectors — [graph-as-policy connectors.md, retrieved 2026-12-13](https://github.com/graph-robots/graph-as-policy/blob/main/docs/source/real-robots/connectors.md):
  - `franka`: a Panda driven through robots_realtime, with default config `configs/franka/franka_robotiq_client.yaml` and a "Robotiq TCP offset (−0.157 m along panda_hand".
  - `ur_zed`: "Perception-only".
- The engine tree's environment modules are LIBERO-based (`gap/envs/libero_env.py`, `libero_perturbed_env.py`); I found no Isaac or Newton env module there — [graph-as-policy tree, main, retrieved 2026-12-13](https://github.com/graph-robots/graph-as-policy)

**Adding skills, versioning, scaling**
- The paper does not say who adds skills and does not discuss versioning MORSL. The only version string is "CuRobo v0.8" — [GaP arXiv v3](https://arxiv.org/html/2607.05369v3)
- The project page: "As applications grow and MORSL expands, more sophisticated agent harnessing is required" — [GaP project page](https://graph-robots.github.io/gap/)
- The public engine roadmap lists what v1 cut — [graph-as-policy roadmap.md, retrieved 2026-12-13](https://github.com/graph-robots/graph-as-policy/blob/main/docs/source/developers/roadmap.md):
  - "Learned grasp planners (graspgen / m2t2)… v1 ships geometric grasping only."
  - "Bimanual manipulation… two-arm variants and bimanual skills are cut."
  - "Isaac-based rehearsal… is cut from v1."
  - "Non-pick-place domains… contact-rich insertion (USB)… are out of v1; the skill catalog ships pick-and-place strategies."
  - On contributing: "new perception, grasping, or transport strategies are skill bundles — one directory, one PR to open-robot-skills."

### Inferences
- "51 skills" is not a count of SKILL.md bundles. Most of the 51 appear to be model-backed primitives and utilities, which correspond to ORS tool-bundle callables; a minority are composite skills. Comparing it with ORS's "33 skills" or VABAR's "33 skills" compares different units.
- The paper's MORSL is an inventory of the research codebase. ORS is the open release of its *format* plus a *subset* of its contents. ORS main has no bundles for GraspGen, M2T2, Contact-GraspNet, OWL-ViT, SAM2, pyroki or sam3d (I checked the tree), which is consistent with the roadmap's v1 cuts.
- The visible grasp and control primitives express grasps as TCP poses plus one scalar gripper fraction. The team's earlier notes list the paper's shared types as Se3Pose, OrientedBoundingBox, PointCloud, Mask and Trajectory; none of these represents finger joints or contact sets. A multi-finger hand therefore needs new types, not just new bundles.

### Gaps
- The full appendix table (per-skill descriptions and the 8 verification/control items) was not visible in the HTML extraction. I did not open the PDF.
- No source says who authored the 51 initial skills or how the paper-era library was versioned.

## Q2. VABAR's skill library: contents, categories, counts, primitive vs expert split, docs, simulators, embodiments

### Takeaway
VABAR is the "Variational Automation Benchmark for Agentic Robotics". It is anonymous and under ICRA 2027 review. It ships:
- 33 "generalizable" skills in four groups: 25 new and 8 retained relative to the "May" GaP library;
- a human-authored reference graph for each task;
- two simulators: Newton (primary) and Isaac Lab Arena;
- two embodiments: a single-arm Franka (tasks 1–4) and a bimanual YAM (tasks 5–6).

The 33 total and the 25/8 split match ORS main (commit 752dfbd, 2026-09-13) exactly. So VABAR's general library is very likely ORS main, not a separate library.

Two things often attributed to VABAR come from the companion RSI study, not the VABAR page:
- the three-tier split into primitives (𝒮0), general skills (𝒮g) and expert task skills (𝒮τ);
- the SKILLS.md and SKILL_LIBRARY.md workspace files.

In the RSI study, the expert tier is the human VABAR policy's task code: 11 bundles with 43 entry scripts and no exit contracts. It is not a reusable library. No dexterous hand appears anywhere.

### Cited Findings
**From the VABAR page** (all from the [VABAR page, undated](https://vabar-benchmark.github.io/))
- The citation title is "VABAR: A Variational Automation Benchmark for Agentic Robotics."
- **Skill library:**
  - "33 generalizable skills" in four groups: perception and state estimation; grasp proposal and execution; motion planning and execution; verification.
  - "25 skill bundles are new and 8 are retained" relative to the "May Graph-as-Policy library."
  - The new extensions cover "functional-feature manipulation, constrained placement, and cable handling."
  - Named examples: SAM3-based segmentation, end-effector pose retrieval, and an "unjam" skill in a recovery example.
  - The page contrasts "shared core robot and perception capabilities" with "higher-level semantic skills reused across tasks." It uses no primitive/expert labels and does not mention SKILLS.md or SKILL_LIBRARY.md.
- **Releases:** Code, Assets (55+), Skills (33) and Instances (seeded sets). The page says "links are withheld here because they would identify the authors during double-blind review."
- **Tasks and evaluation:**
  - Six tasks: Tool Sorting, Tool Hanging, Gear Meshing, Syringe Packing, Cable Insertion and Cable Routing, each at two levels.
  - N = 30 per cell; the ILA GaP (Human) condition uses N = 40 per variant.
  - Metrics: success rate; median cycle time in simulated seconds, over successful trials; and failure-source attribution (perception, grasp or motion).
- **Simulators:** Newton, plus a second implementation on Isaac Lab Arena.
- **Embodiments:** a single-arm Franka for tasks 1–4 and a bimanual YAM for tasks 5–6. The page says "Franka provides a widely adopted platform for reproducible tabletop manipulation." It does not state the gripper type.

**Three-tier library when the RSI study runs VABAR tasks** (all from [RSI arXiv 2611.09030v1, 6 Nov 2026](https://arxiv.org/html/2611.09030v1))
- **𝒮0, primitives:**
  - "70 to 78 tools per task": robot primitives, the motion backend's planner, and six tool bundles (cuRobo, curve fitting, geometry, Grounding DINO, SAM3, VLM).
  - USB-C Insertion and Cable Routing add "a few audited tools of the task's own."
  - Namespace counts: robot 23, geometry 22, curobo 9, sam3 6, motion 5 or 8.
  - "sim.check_success and the privileged sim.* state readers are withheld from every run."
- **𝒮g, general skills:**
  - "a set of 30 skills in the Agent Skills format": Perception 11, Grasping 8, Verification 3, Motion 3, Planning 2, Manipulation 2, Tracking 1.
  - The source is open-robot-skills, "provided by Chen et al. (2026a)". Runs use commit ed6ab27; three early runs use 113261b.
- **𝒮τ, expert task skills:**
  - 11 bundles with 43 entry scripts, drawn from "the human-written VABAR vision policy".
  - Breakdown by task:

    | Task | Expert scripts |
    |---|---|
    | Tool Hanging | glue 1 (its human policy is "built from 15 scripts of 10 skills in 𝒮g") |
    | Syringe Packing | perception 8 + motion 9 |
    | Gear Meshing | perception 1 + motion 6 |
    | USB-C Insertion | perception 4 + motion 2 + glue 2 |
    | Cable Routing | perception 3 + motion 6 + glue 1 |

  - Expert scripts "carry no exit contract, so the agent copies what it uses into its own scripts and labels those subgraphs generated."
- **Applicability filter:**
  - "a run admits only skills whose scripts call nothing outside its 𝒮0."
  - This leaves "27 callable skills on the cuRobo tasks and 25 on the OSC tasks." The two executing-* skills need cuRobo's motion.plan_to_pose.
- **Workspace files:**
  - SKILL_LIBRARY.md lists "the skills this run ships, what each is for, and (where it has them) its tools and exits." In the tools-only arm it holds only a notice.
  - SKILLS.md documents the 𝒮0 tool surface: "nothing outside … exists at run time."
  - WORKFLOW_FORMAT.md is a primer on the workflow format, with a Skills section.
  - FEEDBACK.md is the report on the last run.
  - Each general skill's SKILL.md covers "when the skill applies," its state flow, declared tools, required inputs and named exits.
- **Strategy ladders:**
  - "a stage usually has more than one strategy."
  - A skill that declines gives "a routable exit to a *different* rung." An example decline: "the short axis is wider than this hand opens."
- **Robots and motion backends:**
  - Syringe Packing: Franka Panda.
  - Gear Meshing: Franka Panda with a Robotiq 2F-85.
  - Tool Hanging and USB-C Insertion: bimanual I2RT YAM, prompted with one arm.
  - Cable Routing: YAM, both arms.
  - Motion backends: cuRobo for Tool Hanging and Syringe Packing, OSC for the other three.
  - **Conflict:** the VABAR page assigns Tool Hanging (task 2) to the single-arm Franka — [VABAR page](https://vabar-benchmark.github.io/)

**VABAR on Isaac Lab Arena, as reported by an external user**
- AUTOLab runs `tool_sort/gap_perception_loop` "on an FR3 whose base is not at the world origin (Isaac Lab Arena, VABAR benchmark)" — [ORS PR #11, opened 2026-10-27, still open](https://github.com/graph-robots/open-robot-skills/pull/11)
- The bundle's fallback assumed the default `franka.yml` model and a base at the origin. The fallback "ran in 2 of 18 of our sorting episodes", and AUTOLab "carried this change in a vendored copy" — [ORS PR #11](https://github.com/graph-robots/open-robot-skills/pull/11)

**Tree evidence linking VABAR's 33 to ORS** (my computation from GitHub trees, 2026-12-13)
- The ORS initial public release (commit 19c9ca8, 2026-06-11) had 10 skills. Eight are still on main: grasping-direct-ik, grasping-short-axis, grasping-with-planner, perceiving-object-parts, perceiving-objects, perceiving-objects-oneshot, tracking-objects and transporting-objects — [ORS tree @19c9ca8](https://github.com/graph-robots/open-robot-skills/tree/19c9ca8a9b0285cbce46607a7a176ad4cad6c939)
- The other two left main. `perceiving-objects-multiview` was removed on 2026-07-02 ("remove perceiving-objects-multiview"). `running-policies` is gone by 2026-07-06, when `policies/` holds the two VLA policies; the likely point is the 2026-06-15 commit "promote policies to kind=policy" — [ORS commits](https://github.com/graph-robots/open-robot-skills/commits/main)
- Main has 33 skill bundles, and 33 − 8 = 25 — [ORS main](https://github.com/graph-robots/open-robot-skills)
- Branch `agentic-r2s2r` contains ed6ab27 and 113261b and is 4 commits ahead of main, unmerged. It has exactly 30 skill bundles and 72 scripts, the RSI 𝒮g figures. It lacks anchoring-a-free-end, plugging-a-cable-end and tipping-over-a-surface-edge — [ORS branch agentic-r2s2r](https://github.com/graph-robots/open-robot-skills/tree/agentic-r2s2r)
- This matches PR #10: "the three bundles only RoboSimStudio's connector can run go back beside its graphs" — [ORS PR #10, opened 2026-09-14, open](https://github.com/graph-robots/open-robot-skills/pull/10)
- No bundle or path named "unjam" exists on ORS main, `agentic-r2s2r` or `feat/sharps-disposal-v2-skills` (my tree search).

### Inferences
- VABAR's "33 skills" are most likely ORS main HEAD 752dfbd (2026-09-13). The "May Graph-as-Policy library" is most likely the pre-release set that became ORS's 10-skill initial release. Both conclusions rest on exact count matches; neither source states them. The missing "unjam" bundle suggests the recovery example is task glue or a script inside another bundle.
- VABAR does not offer a second, independent base library. Its general tier is ORS. Its expert tier is task-specific human policy code (glue, perception and motion scripts) with no exit contracts, so it is not reusable as a base library for other tasks.
- The 27 vs 25 callable-skill counts show applicability being computed from the runtime's tool surface (cuRobo vs OSC), not from declared embodiment tags.

### Gaps
- VABAR's code and skill links are withheld, and I found no arXiv preprint. The per-category counts of the 33 skills are not on the page, and I could not confirm which commit VABAR froze.
- The VABAR page and the RSI appendix disagree on which robot runs Tool Hanging.

## Q3. graph-robots/open-robot-skills: contents, structure, license, dates, stars, relation to MORSL/VABAR, maintenance

### Takeaway
ORS is the public skill registry for GaP. It uses the Agent Skills format and the Apache-2.0 license (relicensed from MIT on 2026-07-06), and was created 2026-06-11. As of 2026-12-13 it has 87 stars, 12 forks, and no releases or tags.

**Contents of main:** 33 skills with 82 scripts, 8 tool bundles exposing 48 callables, and 2 VLA policies.

**Relation to the papers:** it is the "Open Skills" link on the GaP page. The RSI study uses it as its general library, pinned to an unmerged branch. It is most likely VABAR's 33 skills.

**Activity:**
- Work came in bursts: June–July and late August to mid-September.
- Main has had no commit since 2026-09-13.
- Three issues are open, all since 2026-09-09. Three PRs are unmerged, opened 2026-09-14 (two) and 2026-10-27.
- The docs have drifted: the README badge says 31 skills, the table lists 32, and the tree has 33.

Verdict: a lightly maintained research artifact, not a stable versioned product.

### Cited Findings
**Repository facts** (GitHub API, retrieved 2026-12-13, from the [ORS repo](https://github.com/graph-robots/open-robot-skills) unless noted)
- **Metadata:**
  - Description: "Skill and tool bundles for gap (graph as policy) — Anthropic Agent Skills format, discovered by path"
  - Topics: agent-skills, manipulation, robotics. License: Apache-2.0.
  - Created 2026-06-11T07:16Z; last push 2026-11-23T05:56Z.
  - 87 stars, 12 forks, 1 watcher, 11 branches, 0 releases, 0 tags.
- **Main branch history** — [ORS commits](https://github.com/graph-robots/open-robot-skills/commits/main):
  - 64 commits, from 2026-06-11 ("open-robot-skills — initial public release") to 2026-09-13 (the merge of PR #8).
  - Contributors on the default branch: `claude` 39 commits, `KeplerC` 24, `XinyueZhuXY` 1.
- **Latest push:** the 2026-11-23 push is a single commit, "WIP backup before machine shutdown 2026-11-21", on branch `backup/2026-11-21` — [ORS branches](https://github.com/graph-robots/open-robot-skills/branches)
- **Open work:**
  - Issues #4–#6, from 2026-09-09: an external user reports Franka-specific constants and stale docs in transporting-objects. None has a comment — [ORS issues](https://github.com/graph-robots/open-robot-skills/issues)
  - Open PRs — [ORS pulls](https://github.com/graph-robots/open-robot-skills/pulls):
    - #9: sharps-disposal v2 skills, 2026-09-14
    - #10: cuRobo IK cleanup and RSS-only bundles, 2026-09-14
    - #11: external, 2026-10-27
- **Engine repo, for comparison:**
  - graph-as-policy: created 2026-06-09; 248 stars, 26 forks; Apache-2.0 — [graph-as-policy](https://github.com/graph-robots/graph-as-policy)
  - 18 commits on main since 2026-09-01. The latest is 2026-11-11, "README, docs: point to the released self-learning pipeline" — [graph-as-policy commits](https://github.com/graph-robots/graph-as-policy/commits/main)
  - An external PR adding a "joint and camera RobotIO boundary for GaP connectors" was merged on 2026-10-19 — [graph-as-policy commits](https://github.com/graph-robots/graph-as-policy/commits/main)

**Library evolution** (my counts from repository trees, retrieved 2026-12-13)

| Ref (date) | Skills | Tool bundles | Policies | Note (commit message or role) |
|---|---|---|---|---|
| 19c9ca8, initial public release (2026-06-11) | 10 | 7 | inside skills (`running-policies`) | MIT |
| 925d78e (2026-07-06) | 9 | 7 | 2 under `policies/` | "Relicense MIT -> Apache 2.0; note: respect original skill developers' licenses" |
| 5875fcf (2026-08-24) | 17 | 7 | 2 | "Add reusable tools and skills for benchmark rigid tasks" |
| main 752dfbd (2026-09-13) | 33 (82 scripts) | 8 (adds `curve`) | 2 | matches VABAR's "33" (inferred) |
| branch `agentic-r2s2r` (2026-09-23) | 30 (72 scripts) | 8 | — | the RSI 𝒮g; contains ed6ab27 |
| branch `feat/sharps-disposal-v2-skills` (2026-09-14) | 34 | 8 | — | adds counting-remaining-items (PR #9) |

Sources: [ORS commits](https://github.com/graph-robots/open-robot-skills/commits/main) and [ORS branches](https://github.com/graph-robots/open-robot-skills/branches).

**Contents of main (HEAD 2026-09-13)**
- The 33 skills by `metadata.category` — [ORS skills on main](https://github.com/graph-robots/open-robot-skills/tree/main/skills):
  - perception (11): perceiving-objects, perceiving-objects-oneshot, perceiving-object-parts, perceiving-functional-features, perceiving-relational-correspondences, perceiving-next-item, perceiving-sorting-pairs, perceiving-deformable-linear-objects, perceiving-routing-fixtures, reconstructing-collision-worlds, registering-held-objects
  - grasping (8): grasping-concave-contour, grasping-direct-ik, grasping-linear-feature, grasping-short-axis, grasping-with-planner, proposing-short-axis-grasps, proposing-side-grasps, selecting-reachable-grasp
  - manipulation (5): placing-held-feature, tipping-over-a-surface-edge, seating-a-cable-crossing, anchoring-a-free-end, plugging-a-cable-end
  - motion (3): executing-feature-mating, executing-held-object-motion, transporting-objects
  - verification (3): verifying-grasps, verifying-placement, verifying-a-cable-route
  - planning (2): computing-feature-mating-poses, planning-held-object-motion
  - tracking (1): tracking-objects
- Tool bundles, with callable counts — [ORS README](https://github.com/graph-robots/open-robot-skills/blob/main/README.md):

  | Bundle | Callables |
  |---|---|
  | curobo | 11 |
  | curve | 2 |
  | gemini-er | 1 |
  | geometry | 22 |
  | grounding-dino | 1 |
  | molmo | 3 |
  | sam3 | 6 |
  | vlm | 2 |
  | **Total** | **48** |

  - The README defines tool bundles as "Model-backed typed callables — one bundle per model, no task strategy."
  - Declared categories: curobo is planning; curve, gemini-er, geometry, grounding-dino, molmo and sam3 are perception. I could not check vlm's category.
- Policies: pi05-libero and molmoact-libero, both with "Embodiment: Franka Panda (LIBERO/robosuite), OSC_POSE delta action" — [policies/pi05-libero/SKILL.md](https://github.com/graph-robots/open-robot-skills/blob/main/policies/pi05-libero/SKILL.md)
- Documentation drift: the README badge reads "skills-31" and the table has 32 rows. The tree has 33 skills; grasping-concave-contour, added in PR #7, is missing from the table — [ORS README](https://github.com/graph-robots/open-robot-skills/blob/main/README.md)
- **Licensing:**
  - 32 of the 42 SKILL.md files I downloaded declare `license:`.
  - The four original perception skills still declare MIT although the repo is Apache-2.0: perceiving-objects, perceiving-objects-oneshot, perceiving-object-parts and perceiving-next-item.
  - The README says "The original developer's license always governs that skill's code."
  - Sources: [ORS README](https://github.com/graph-robots/open-robot-skills/blob/main/README.md); [skills](https://github.com/graph-robots/open-robot-skills/tree/main/skills)

**Structure and management rules** (engine docs and README)
- **Bundle format** — [graph-as-policy docs/skills.md](https://github.com/graph-robots/graph-as-policy/blob/main/docs/skills.md):
  - One bundle = one directory = one SKILL.md = one PR. `gap skills new` scaffolds `tests/test_<name>.py`.
  - `name` must equal the directory name. `description` is at most 1024 characters and ends in "Use when…".
  - `compatibility: requires gap>=0.1`: "the loader warns when the installed GaP doesn't satisfy it."
  - `metadata.category` and `metadata.tags` group the catalog.
  - The `gap:` block holds allowed_tools, exit_conditions, produces_outputs, required_inputs, canonical_scripts, prompts, references, examples, errors, tips, hard_rules, streaming, tools and requires.
- **Requirements** — [graph-as-policy docs/skills.md](https://github.com/graph-robots/graph-as-policy/blob/main/docs/skills.md):
  - `gap.requires` takes `{gpu, env, env_any, weights, connector: [...]}`.
  - `connector` lists tools that "a richer run-time connector registers." For these, `gap check` reports the skill as "READY — needs a connector providing …".
- **Registries and duplicates** — [graph-as-policy docs/skills.md](https://github.com/graph-robots/graph-as-policy/blob/main/docs/skills.md):
  - Several registries merge by precedence, highest first: CLI flags, then `$GAP_SKILLS_PATH`, then the pyproject `[tool.gap].registries`, then `~/.config/gap/registries.toml`, then a sibling ORS checkout.
  - "a bundle name claimed by a higher-precedence registry **shadows** same-named bundles below it (first wins, loud warning) — the supported way to override one public bundle with a lab fork. Within one registry a duplicate name is a hard error."
  - `robot.*` and `sim.*` are reserved connector prefixes, and "The loader rejects collisions."
- **Gates** — [ORS README](https://github.com/graph-robots/open-robot-skills/blob/main/README.md); [graph-as-policy docs/skills.md](https://github.com/graph-robots/graph-as-policy/blob/main/docs/skills.md):
  - `gap skills check` checks format, referenced paths, allowed_tools resolution, type names, one extra per bundle and `requires` consistency, then runs an import probe.
  - `gap check` checks runnability: deps, GPU, env vars and weights, rolled up per skill.
  - Tests enforce lazy loading of models.
  - `uv.lock` "pins the exact environment of the acceptance benchmark run."
- Tags in use include `sim-only` (7 bundles), plus `cpu`, `gpu` and `bimanual` — [ORS SKILL.md files on main](https://github.com/graph-robots/open-robot-skills/tree/main/skills)

**How skills are actually added (PR and commit evidence)**
- **Agents write; a human merges:**
  - PR #2 "Makes open-robot-skills the single skill library that RoboSimStudio's graph policies consume by name: every reusable step that lived as a free-form script beside a RoboSimStudio graph is a bundle here, and the graphs over there now resolve `"skill": "<bundle>"` to this repository's scripts instead of carrying copies."
  - Its rigid bundles take the measured bodies "minus everything that names a wrench, a syringe or a sharps box, which stays as graph glue." It adds "76 CPU tests" — [ORS PR #2, merged 2026-09-05](https://github.com/graph-robots/open-robot-skills/pull/2)
  - PR #1 and PR #10 end with "Generated with Claude Code" and a claude.ai/code session link — [PR #1](https://github.com/graph-robots/open-robot-skills/pull/1); [PR #10](https://github.com/graph-robots/open-robot-skills/pull/10)
- **Merge near-duplicates rather than adding bundles:**
  - PR #3 explains "Why `verify_reach` and `verify_grip` are not two new bundles: A graph author asking 'why did this grasp fail' should find all three answers in one place. They are the same question at three moments."
  - "Every new parameter defaults to what the script did before, and that is checked rather than claimed," via `tests/test_promotion_is_behaviour_preserving.py` — [ORS PR #3, merged 2026-09-08](https://github.com/graph-robots/open-robot-skills/pull/3)
- **Fold variants in as "profiles":** a commit series on 2026-09-11 — [ORS commits](https://github.com/graph-robots/open-robot-skills/commits/main):
  - "Fold the CAD-backed registration strategies onto register_held, behind a profile"
  - "Fold the collision profile onto reconstructing-collision-worlds; constructing- was a rename"
  - "Fold Xinyue's rigid-task deltas onto three bundle scripts, defaults unmoved"
  - "Add perceiving-relational-correspondences: the one genuinely new capability"
  - "Say in each SKILL.md what the fold added, and nothing it did not"
- **Split skills so parts can be swapped:** PR #1 adds "the proposal and selection halves, split so a cell can replace one without the other" — [ORS PR #1, merged 2026-09-08](https://github.com/graph-robots/open-robot-skills/pull/1)
- **Copies drift after promotion:**
  - PR #8 explains that two scripts were "promoted out of RoboSimStudio's `tool_sort/gap_perception_loop`… and the graph kept improving its own copies for another day… Without this, merging that work drops them and the bundle a `skill` label resolves is the older grasp."
  - The PR includes a "Blast radius" section listing which graphs resolve the changed scripts — [ORS PR #8, merged 2026-09-13](https://github.com/graph-robots/open-robot-skills/pull/8)
- **Fallback ladders:** PR #7 says "A sensible arrangement is to try grasping-linear-feature first and fall through to this on `failed`" — [ORS PR #7, merged 2026-09-12](https://github.com/graph-robots/open-robot-skills/pull/7)
- **Edits backed by measurements:** the in-hand registration fix in PR #10 reports "3 of 4 wrong-end before, 0 of 4 after" — [ORS PR #10](https://github.com/graph-robots/open-robot-skills/pull/10)

### Inferences
- **Is it maintained?** Only loosely. Main has not moved since 2026-09-13. Two of the open PRs (#9 and #10) are the maintainers' own; #10 carries the library the RSI paper used, so the newest paper's library lives on an unmerged branch. A team adopting ORS should fork and pin a commit rather than track upstream.
- **Versioning** is commit-only. There is no semver, no tag and no release. The only pins are commit SHAs cited in papers and the engine-level `compatibility` string.
- **Growth is mostly agent-driven:** 39 of 64 main commits (61%) come from the Claude agent account, and a human merges them.
- Four curation practices here do not depend on embodiment and are worth copying:
  - fold variants into profiles with unchanged defaults, proven by behaviour-preserving tests;
  - keep task-specific glue out of the library;
  - move sim-only bundles out of the shared registry;
  - list the "blast radius" when changing promoted code.

### Gaps
- I read only PR and issue bodies, not their comment threads, so I don't know whether anyone answered #11 or #4–#6.
- `tools/vlm/SKILL.md` failed to download, so its category and license are unverified.
- AUTOLab's Isaac Lab Arena connector (`autolab_robot/connector.py`, named in PR #11) does not appear in the public GaP or ORS repos.

## Q4. Can any of them be a base library for an O6 dexterous hand on OpenArm in Isaac Lab? What is embodiment-agnostic and what is gripper-specific?

### Takeaway
Only ORS is adoptable as code: VABAR's general skills are ORS, and the paper's MORSL inventory is not public. ORS splits roughly three ways:
- **Embodiment-agnostic:** the tool layer (SAM3, Grounding DINO, VLM/Molmo/Gemini-ER, most of geometry) and the camera-only perception and verification skills.
- **Adaptable through a connector:** the arm-level planning and motion skills.
- **Specific to a Franka-class parallel-jaw gripper:** every grasp proposal and grasp execution skill, grip verification, and the tipping skill. These need O6 rewrites.

Several bundles read privileged simulator state. There is no pour skill and almost no force or tactile use, and no public Isaac Lab connector exists.

The realistic path: pin an ORS commit as the lowest-precedence registry, reuse its format, gates and tool bundles, and keep a team registry above it for the hand-specific skills.

### Cited Findings
**Parallel-jaw assumptions in skill logic**
- **grasping-linear-feature:** "grasp it with a perpendicular, inclination-aware parallel-jaw pose" — [SKILL.md](https://github.com/graph-robots/open-robot-skills/blob/main/skills/grasping-linear-feature/SKILL.md)
- **grasping-concave-contour:** "A parallel jaw wants two opposing surfaces." It closes "the jaws across a pair of run centroids whose secant fits the span `robot.describe_gripper` reports" — [SKILL.md](https://github.com/graph-robots/open-robot-skills/blob/main/skills/grasping-concave-contour/SKILL.md); [PR #7](https://github.com/graph-robots/open-robot-skills/pull/7)
- **proposing-short-axis-grasps and proposing-side-grasps:**
  - Their decline exits read "declined: The short axis exceeds the jaw span" and "No azimuth leaves a width the hand can span."
  - Both require `sim.get_object_obb`, `robot.describe_gripper` and `robot.grasp_frame`.
  - Sources: [proposing-short-axis-grasps](https://github.com/graph-robots/open-robot-skills/blob/main/skills/proposing-short-axis-grasps/SKILL.md); [proposing-side-grasps](https://github.com/graph-robots/open-robot-skills/blob/main/skills/proposing-side-grasps/SKILL.md)
- **Jaw symmetry and Franka joint 7:** "A parallel jaw is symmetric, so the two orientations that close along the same axis differ only in the sign of `tool_x`/`tool_y` — and demand j7 angles about π apart… past the ±2.897 rad limit about half the time" — [ORS PR #8](https://github.com/graph-robots/open-robot-skills/pull/8)
- **tipping-over-a-surface-edge:**
  - The skill says to "pinch two opposite walls LOOSELY and off centre so the pads act as a pin joint."
  - Its rationale: "a parallel jaw rolling about its own closing axis has nothing to transmit the torque with."
  - Sources: [ORS README](https://github.com/graph-robots/open-robot-skills/blob/main/README.md); [PR #1](https://github.com/graph-robots/open-robot-skills/pull/1)
- **verifying-grasps:**
  - It checks that "the jaw gap after the close is not the mechanical stop", using `robot.describe_gripper`'s `width_fit`.
  - "No force or tactile reading is consulted. `verify_grip` uses the jaw gap."
  - Source: [SKILL.md](https://github.com/graph-robots/open-robot-skills/blob/main/skills/verifying-grasps/SKILL.md)
- **Gripper API:** `robot.open_gripper` and `robot.close_gripper` set "the gripper fraction" and return `{"position": float}` — [graph-as-policy connector-tools.md, retrieved 2026-12-13](https://github.com/graph-robots/graph-as-policy/blob/main/docs/source/reference/connector-tools.md)

**Franka-specific constants**
- **tools/curobo:** solves in the `panda_hand` frame "(offset 0.1029 m along hand Z)" — [tools/curobo/SKILL.md](https://github.com/graph-robots/open-robot-skills/blob/main/tools/curobo/SKILL.md)
- **geometry.exclude_robot_points:** "FK-sphere removal of robot-body points from a cloud (7-DOF Franka; other arms pass through)"; "robot-point exclusion is Franka-only (simplified DH FK)" — [tools/geometry/SKILL.md](https://github.com/graph-robots/open-robot-skills/blob/main/tools/geometry/SKILL.md)
- **Connector defaults:** `go_to_pose` uses "0.01 rad (7-DOF Panda) or 0.03 rad (6-DOF arms)". The `go_to_pose_cartesian` target must be in "the IK link frame (`panda_hand` for Franka, `link_6` for 6-DOF arms)". `go_home` uses a "Franka default when unset" — [connector-tools.md](https://github.com/graph-robots/graph-as-policy/blob/main/docs/source/reference/connector-tools.md)
- **Issue #4:**
  - Three transporting-objects scripts "never received the hand-agnostic generalization pass" that waypoint_move.py got.
  - waypoint_move.py's docstring says: "This file used to open with two constants: a top-down quaternion, and a lift altitude justified in one robot's link semantics. Both are facts about one robot."
  - The generalized script reads `robot.describe_workspace()["transport_z"]` and `robot.grasp_frame()`.
  - Source: [ORS issue #4, 2026-09-09](https://github.com/graph-robots/open-robot-skills/issues/4)
- **Issue #5:** `clearance_constants.md` "bakes in a Franka-specific measurement" — [ORS issue #5](https://github.com/graph-robots/open-robot-skills/issues/5)
- **PR #11:** the fallback called cuRobo "with a world-frame pose and the default `franka.yml` model. That is only right for a Franka whose base sits at the world origin" — [ORS PR #11](https://github.com/graph-robots/open-robot-skills/pull/11)

**Dependence on privileged simulator state**
- The `sim-only` tag sits on 7 bundles: anchoring-a-free-end, placing-held-feature, plugging-a-cable-end, proposing-short-axis-grasps, proposing-side-grasps, selecting-reachable-grasp and tipping-over-a-surface-edge — [ORS SKILL.md files](https://github.com/graph-robots/open-robot-skills/tree/main/skills)
- placing-held-feature requires `sim.get_object_pose`, and the two proposing-* skills require `sim.get_object_obb` — [ORS SKILL.md files](https://github.com/graph-robots/open-robot-skills/tree/main/skills)
- selecting-reachable-grasp uses `sim.clearance`, "which only the `full` tier has" — [ORS SKILL.md files](https://github.com/graph-robots/open-robot-skills/tree/main/skills)
- In perceiving-next-item, "`sim.check_success` is telemetry only", but `GAP_DECIDE_TRUST_ENV=1` lets the skill trust it — [ORS SKILL.md files](https://github.com/graph-robots/open-robot-skills/tree/main/skills)

**The embodiment-agnostic layer, in the bundles' own terms**
- Camera-only perception and verification — [ORS README](https://github.com/graph-robots/open-robot-skills/blob/main/README.md):
  - verifying-placement "Confirms from one RGB-D view…"
  - reconstructing-collision-worlds works "from calibrated RGB-D views alone, excluding the grasp target, the robot, and a perceived fixture mask"
  - perceiving-functional-features "fits a typed loop, shaft, tip, aperture, surface, or region feature with a metric centre, axis, and radius"
  - computing-feature-mating-poses works "without executing motion"
- Arm-level motion goes through the connector — [executing-feature-mating SKILL.md](https://github.com/graph-robots/open-robot-skills/blob/main/skills/executing-feature-mating/SKILL.md); [ORS README](https://github.com/graph-robots/open-robot-skills/blob/main/README.md):
  - executing-feature-mating requires `motion.plan_to_pose`, `motion.plan_linear`, `robot.move_cartesian_until_contact`, `robot.wait_steps` and `robot.describe_arm`. Its seating leg is "contact-controlled".
  - planning-held-object-motion requires `motion.plan_joint`.
  - registering-held-objects "Reobserves a grasped rigid object from the wrist cameras, estimates its functional feature in the TCP frame."
- There is no pour skill: none of the 42 SKILL.md files I downloaded from main mentions "pour" (my grep) — [ORS skills](https://github.com/graph-robots/open-robot-skills/tree/main/skills)
- Force and tactile sensing appear only in passing: verifying-grasps explicitly consults neither — [ORS skills](https://github.com/graph-robots/open-robot-skills/tree/main/skills)
- **Connector extensibility:** graph-as-policy merged "Add joint and camera RobotIO boundary for GaP connectors", authored 2026-09-29 and merged 2026-10-19 from branch `codex/robot-io-autolab`. It came from the same GitHub user who opened the AUTOLab PR #11 on ORS — [graph-as-policy commits](https://github.com/graph-robots/graph-as-policy/commits/main); [ORS PR #11](https://github.com/graph-robots/open-robot-skills/pull/11)
- **Isaac:** the public engine cut Isaac-based rehearsal from v1 — [roadmap.md](https://github.com/graph-robots/graph-as-policy/blob/main/docs/source/developers/roadmap.md). VABAR has an Isaac Lab Arena implementation, but its links are withheld — [VABAR page](https://vabar-benchmark.github.io/)

**Evidence on rebinding skills to a new body (other labs)**
- RECENT (Choi et al., 2026b), as summarized by a 17 Nov 2026 survey — [When the World Is the Test Suite, arXiv 2611.22291v1, 17 Nov 2026](https://arxiv.org/html/2611.22291):
  - It stores validated code skills with preconditions, effects and an API profile.
  - A small model rewrites "only the code spans that bind the skill to the embodiment."
  - Regenerating whole skills instead drops success "from 83.33% to 26.67%."

### Inferences
My per-bundle triage of ORS main for OpenArm + O6:

| Class | Bundles | What the team must supply |
|---|---|---|
| A. Adopt as-is (camera or model only) | tools: sam3, grounding-dino, vlm, molmo, gemini-er; skills: perceiving-objects, -objects-oneshot, -object-parts, -functional-features, -relational-correspondences, -sorting-pairs, tracking-objects, verifying-placement | camera intrinsics and extrinsics in the observation; GPU and API keys |
| B. Adopt through an OpenArm connector | tools: geometry (except `exclude_robot_points`), curobo (needs an OpenArm config instead of `franka.yml` and `panda_hand`); skills: reconstructing-collision-worlds, computing-feature-mating-poses, planning-held-object-motion, executing-held-object-motion, executing-feature-mating, transporting-objects (after the issue #4/#5 fixes), registering-held-objects, perceiving-next-item (its unprivileged router only) | implement `robot.*` / `motion.*` over Isaac Lab, including `describe_workspace`, `grasp_frame` and `move_cartesian_until_contact`; define a palm/TCP frame for O6 |
| C. Rewrite for a multi-finger hand | all 8 grasping-* / proposing-* / selecting-* bundles; the `verify_grip` half of verifying-grasps; tipping-over-a-surface-edge | grasp synthesis that outputs a hand pre-shape plus contacts; a grip check from finger-joint residuals, currents or tactile |
| D. Drop | the cable family (6 skills, plus the `curve` tool); the Franka LIBERO policies; anything needing `sim.get_object_*` outside an oracle tier | — |

**Coverage of the team's tasks:**
- **Grasp:** class C. Nothing reusable beyond the perception front-end and the reach and lift checks.
- **Place:** class B. transporting-objects plus verifying-placement; issue #6 shows the drop-pose path still requires a container box.
- **Pour:** missing; needs a new bundle.
- **Pack:** classes A and B: the perceiving-next-item loop head, perceiving-sorting-pairs, transporting-objects and verifying-placement. GaP's packing results were on Franka.
- **Insert:** class B for geometry and motion, via the mating, held-object and registration chain. Beyond move-until-contact there is no force or tactile loop, so the team's tactile insertion skills would be new bundles.

**Two adaptation risks:**
- A scalar O6 "grip synergy" could satisfy the `open/close_gripper` fraction contract and make class-B bundles runnable. But class-C semantics would silently mislead on a hand: jaw span, jaw symmetry and the jaw-gap mechanical stop have no hand equivalent. These bundles should be shadowed by team bundles of the same name, or the hand-specific skills should declare new connector tools such as `hand.*` under `gap.requires.connector`, so availability fails loudly.
- Bundles that read `sim.get_object_*` conflict with any ground-truth-leak rule. Keep them out of every non-oracle registry tier.

**Recommended adoption:**
- Pin ORS at a fixed commit (for example 752dfbd) as the lowest-precedence registry.
- Put the team registry above it, holding the O6 grasp, verify, pour and insert bundles.
- Reuse the `gap skills check` style of format gate and the `gap check` style of runnability report.

### Gaps
- I did not verify whether OpenArm cuRobo configs exist, or how O6 would be modelled with cuRobo collision spheres.
- Nothing was run: whether ORS perception works with the team's camera layout is untested, and GaP's results are Franka-only.
- I found no primary source that adapts GaP or ORS to dexterous multi-finger hands.

## Q5. General practice for managing a growing skill library: dedup, applicability, deprecation and versioning, quality gates, taxonomies

### Takeaway
Late-2026 robot work converges on five practices:
1. typed skill contracts with preconditions, effects and validated scope, filtered at run time against what the runtime can actually provide;
2. admission only after verification on held-out or disjoint seeds, by a check the author cannot game;
3. merging variants into one parameterized skill, while keeping skills separate when their preconditions or effects differ;
4. regression gates, including per-task caps on lost successes;
5. rebinding to a new robot by rewriting only a thin embodiment-binding layer.

Versioning and retirement are the least solved. The 17 Nov 2026 survey reports that no robot study measures how much of a stored code library still works after a controlled change. ASPIRE checks each entry only once, at admission.

### Cited Findings
**Taxonomies: how libraries are split**
- GaP and ORS:
  - The paper splits composite/atomic skills from primitives — [GaP arXiv v3](https://arxiv.org/html/2607.05369v3)
  - The public engine splits tools (model, no strategy), skills (capability) and policies (`kind=policy`), with skills kept flat — [docs/skills.md](https://github.com/graph-robots/graph-as-policy/blob/main/docs/skills.md)
  - ORS categories are perception, grasping, motion, planning, manipulation, verification and tracking — [ORS](https://github.com/graph-robots/open-robot-skills)
- RSI: 𝒮0 primitives, 𝒮g general skills and 𝒮τ expert task skills — [RSI arXiv 2611.09030v1, 6 Nov 2026](https://arxiv.org/html/2611.09030v1)
- A survey definition: "A skill is a unit of validated experience stored for reuse… Before it is stored, a skill usually has to pass an acceptance test." — [When the World Is the Test Suite, arXiv 2611.22291v1, 17 Nov 2026](https://arxiv.org/html/2611.22291)
- **Counterpoint, a harness with no library** — [On Agentic Manipulation Policies, arXiv 2611.09892, v1 6 Nov 2026, v4 24 Nov 2026](https://arxiv.org/abs/2611.09892):
  - AMP1: "The basic harness supplies no grasping, pushing, or placing skills; the agent develops its own strategies."
  - A variant with a persistent memory store cuts the RoboDojo bimanual failure rate 4.6× compared with zero-shot.
  - RoboLab-120: AMP1 85.6%, against 49.2% (VLA) and 42.9% (WAM). Real robots: 104 of 108 trials.

**Admission and quality gates** (from the 2611.22291 survey unless another source is given)
- The survey names six admission mechanisms: "storing on success, a model judge, privileged state, a human, a held-out comparison, and a multi-criteria check."
- **Per-system rules:**
  - ASPIRE admits "only reusable repairs whose success a fresh verifier agent reproduces on the source task." In its ablation, a library seeded from 90 LIBERO-90 tasks scores 0.305, against 0.047 with an empty library.
  - Skill2Real's Governor "accepts an update only when 25 validation rollouts on seeds disjoint from training support it."
  - RoboBridge replaces an entry "only after the candidate beats the incumbent on validation seeds."
  - ReSkill adopts a revision "only on a strict improvement on test layouts."
  - Teach and Grow checks "scope, compatibility with its executor, outcome test, recovery behavior, and provenance."
  - Encore develops each program on 15 initial states disjoint from evaluation, then freezes it.
  - PyRUA-DataFarm: "The expert is admitted only on held-out initial states."
- **Statistics of the gate matter:**
  - A Hoeffding-interval test "admits none of 256 policy updates," where a paired test admits 229 (Ma and Wu, 2026).
  - TinyAstral requires a pre-registered paired test with a one-sided 97.5% lower bound.
- **A wrong verifier poisons memory:** SEAR's verifier, calibrated on 16 episodes, declared success on 699 rollouts and was wrong on 91%. Its decision was "saved in memory as a fact," and the run's score fell to 4.6%.
- RoboBridge's abstract: candidate revisions "are evaluated before being persisted or rejected" — [RoboBridge, arXiv 2610.02717, 2 Oct 2026](https://arxiv.org/abs/2610.02717)
- **CHASE** — [CHASE, arXiv 2611.34416v1, 25 Nov 2026](https://arxiv.org/html/2611.34416):
  - Each registry entry "specifies typed inputs/outputs, preconditions, executor, expected physical effects," plus termination/timeout, a success checker, validated scope and provenance.
  - "Retrieval requires both a matching operation and supported current conditions."
  - Candidates are tested on "disjoint validation configurations spanning object geometry, start pose, articulation, and viewpoint."
  - "Predeclared success, duration, and execution-failure criteria determine admission."
  - "Only admitted policies enter" the registry, "with dataset lineage and supported conditions."
  - The held-out reuse evaluation "freezes the planner, policies, registry, estimators, and thresholds."
  - Results: validation is at least 80% for all three acquired operations; frozen reuse is at least 75% for opening and lid handling and at least 70% for occluder handling.
- **GaP:** an update is accepted only if it does not "degrade success rate or cycle time on 100 fresh task instances" — [GaP arXiv v3](https://arxiv.org/html/2607.05369v3)
- **ORS:** a format gate, a runnability gate and behaviour-preserving promotion tests — [ORS PR #3](https://github.com/graph-robots/open-robot-skills/pull/3); [docs/skills.md](https://github.com/graph-robots/graph-as-policy/blob/main/docs/skills.md)

**Deduplication and merging**
- **Practice** (background, 31 Aug 2026) — [Practice, arXiv 2608.30760v1](https://arxiv.org/html/2608.30760v1):
  - Consolidation "removes semantic duplicates, merges compatible action patterns," "preserves distinct skills when their preconditions or effects differ" and "reconciles overlapping trigger conditions."
  - A skill card is a pattern plus a usage spec, with `invalid_conditions` and `recovery_strategies` fields.
  - On EB-ALFRED, card count and success move 17 cards (40.7%) → 21 (42.3%) → 17 (45.3%) → 29 (49.7%). There is no ablation isolating consolidation.
- **From the 2611.22291 survey** — [2611.22291](https://arxiv.org/html/2611.22291):
  - Teach and Grow's library operations "include narrowing, merging, replacing, and retiring blocks."
  - LRLL "periodically abstracts recurring code into new functions."
  - Merging can hurt: SkillComposer's compression of recurring call sequences into macros lowered spatial-reasoning success from 0.76 to 0.40.
  - MEMO: removing its memory clustering drops one task "from 100% to 40%."
- **ORS:**
  - Answers to one question asked at different moments go in one bundle, and variants become profiles with defaults unchanged.
  - A name collision inside a registry is a hard error; forks shadow a bundle across registries.
  - Sources: [ORS PR #3](https://github.com/graph-robots/open-robot-skills/pull/3); [docs/skills.md](https://github.com/graph-robots/graph-as-policy/blob/main/docs/skills.md)
- **Non-robot agent libraries** (search snippets only; I did not open these pages):
  - SkillCenter: 24,988 skills (11.5%) sit in near-duplicate clusters at Jaccard ≥ 0.8 — [SkillCenter, arXiv 2607.07676](https://arxiv.org/html/2607.07676v1)
  - WebXSkill runs a name → token → embedding similarity cascade before inserting a skill — [WebXSkill, arXiv 2604.13318](https://arxiv.org/html/2604.13318v2)
  - SkillGraph proposes merges by neighbour-set Jaccard — [SkillGraph, arXiv 2605.12039](https://arxiv.org/html/2605.12039v1)
  - SkillFusion compiles multi-skill interactions into one merged skill — [SkillFusion, arXiv 2610.15481](https://arxiv.org/abs/2610.15481)

**Applicability and embodiment**
- **Availability computed from the runtime:**
  - RSI admits only skills whose scripts call nothing outside the run's primitive set, giving 27 vs 25 callable skills — [RSI arXiv](https://arxiv.org/html/2611.09030v1)
  - GaP hides skills whose services are not deployed — [GaP arXiv v3](https://arxiv.org/html/2607.05369v3)
  - ORS uses `gap.requires.connector` with `gap check` — [docs/skills.md](https://github.com/graph-robots/graph-as-policy/blob/main/docs/skills.md)
- **RECENT:** preconditions, effects and an API profile per skill; rebinding rewrites only the embodiment-binding code spans; 83.33% vs 26.67% — [2611.22291](https://arxiv.org/html/2611.22291)
- **From the 2611.22291 survey** — [2611.22291](https://arxiv.org/html/2611.22291):
  - PRACTICE uses skill cards with "stated preconditions and recovery steps."
  - In World In-Context Learning, a linter keeps memory free of coordinates and ground-truth terms, and an adapter remaps conventions for a new robot.
  - SEAR: "nothing in the program checks the camera pose it assumes," so code success falls to 9% when the scene camera moves.
  - EmbodiedEvo's "Lessons" record when an operation applies "as text for the agent to read", not as an enforced check.
  - The survey calls "A checked contract for each learned skill" an open problem, and adds: "Primitives that declare and check their end state would make composition testable."
- **ECM Contracts** (background) — [ECM Contracts, arXiv 2604.13097, v1 10 Apr 2026, v3 2 Jul 2026](https://arxiv.org/abs/2604.13097):
  - Six contract dimensions: functional signature, behavioral assumptions, resource requirements, permission boundaries, recovery semantics, and version compatibility.
  - "a release discipline of version-aware compatibility classes and upgrade gates."
  - Contract checking predicts 56% and 72% of documented failures, against at most 17% for type and QoS baselines, with zero false positives on matched-good controls. "The resource and version dimensions carry most of this margin."

**Versioning, deprecation and staleness**
- **From the 2611.22291 survey** — [2611.22291](https://arxiv.org/html/2611.22291):
  - "the challenge has shifted from generating skills to governing the library" (citing Ning et al., 2026, *Code as Agent Harness*).
  - ASPIRE: "some entries may become stale, redundant, or misleading," and its verifier checks an entry only once, at admission.
  - Wang (2026), the 123-round study, proposes that "conclusions expire when the evaluator changes."
  - Ratchet: "threshold-based retirement loses its evidential basis."
  - Repo2Skill-Evo (software repositories): the best of six agents reaches 69.7% macro-F1 at updating stale skills.
  - LRLL's sleep phases "drop those no longer needed."
  - RoboBridge "keeps versioned procedural documents."
  - The survey notes that no reviewed robot study measures what fraction of a stored code library still works after a controlled change.
- ASPIRE's own page: "The skill library currently prioritizes validated reusable repairs but does not fully solve long-term memory management… As the library grows, some entries may become stale, overly specific, redundant, or misleading for a new task." — [ASPIRE project page, NVIDIA GEAR; arXiv 2607.00272, 30 Jun 2026](https://research.nvidia.com/labs/gear/aspire/)
- ORS has no semver or tags; papers pin commit SHAs — [Q3 sources](https://github.com/graph-robots/open-robot-skills/commits/main)

**Regression gates** (from the 2611.22291 survey unless another source is given)
- LRLL re-adds earlier experience when a task that once succeeded starts failing, "an early form of regression testing."
- Recursia "adds a per-task cap on lost successes to its paired check."
- In DynaHarness, a revision passed its paired check, but a later full evaluation showed five cells losing 79 successes.
- HexaAnything "specifies regression tests before an accepted edit's traces may become training data."
- ORS uses `test_promotion_is_behaviour_preserving.py`; the external PR #11 also updates that test alongside its own new tests — [ORS PR #3](https://github.com/graph-robots/open-robot-skills/pull/3); [PR #11](https://github.com/graph-robots/open-robot-skills/pull/11)

**Keeping privileged information out of stored skills**
- **From the 2611.22291 survey** — [2611.22291](https://arxiv.org/html/2611.22291):
  - Skill2Real "excludes privileged information from stored skills", and its feedback must be "expressible in terms the robot could observe."
  - ASPIRE's instructions forbid calling simulator functions that expose ground truth.
  - CodeActionBench "removes privileged state and specialist perception modules."
- RSI withholds `sim.check_success` and the privileged state readers — [RSI arXiv](https://arxiv.org/html/2611.09030v1)

**Older background, labelled by date**
- **Voyager** (Wang et al., arXiv 2305.16291, May 2023) stored programs "that a GPT-4 critic had judged successful in a growing skill library", as summarized in [2611.22291](https://arxiv.org/html/2611.22291) — [Voyager arXiv](https://arxiv.org/abs/2305.16291)
- **LRLL** (Tziafas and Kasaei, arXiv 2406.18746, 2024) "grew a library of robot skills in code" and "accepts only experiences whose success code passes on simulator state" — [2611.22291](https://arxiv.org/html/2611.22291); [LRLL PDF](https://arxiv.org/pdf/2406.18746)
- **SkillWeaver** (Zheng et al., arXiv 2504.07079, 9 Apr 2025; web agents) — [SkillWeaver arXiv](https://arxiv.org/abs/2504.07079):
  - The agent "autonomously discovers skills, executes them for practice, and distills practice experiences into robust APIs," building a library of "lightweight, plug-and-play APIs."
  - It reports "relative success rate improvements of 31.8% and 39.8%" on WebArena and on real-world websites.
  - APIs from stronger agents improve weaker agents by up to 54.3% on WebArena.
- **ASPIRE** (Lu et al., arXiv 2607.00272, 30 Jun 2026; NVIDIA, UMich, UIUC, UC Berkeley, CMU):
  - Its library "distills validated fixes into modular, transferable robotic knowledge retrievable as in-context guidance for future tasks" — [ASPIRE page](https://research.nvidia.com/labs/gear/aspire/)
  - A search-result summary gives LIBERO-Pro Long at 31% vs 4% for prior methods. I did not verify this on the arXiv page — [arXiv 2607.00272](https://arxiv.org/abs/2607.00272)
- **Towards Agentic Robots** survey (arXiv 2610.20442, v1 14 Oct 2026, v2 3 Dec 2026): the abstract organizes the field into 17 categories across Model, Data, Environment and Harness, and says nothing about managing a skill library — [arXiv 2610.20442](https://arxiv.org/abs/2610.20442)

### Inferences
A management policy for the team's base library, assembled from the sources above:
1. **Three tiers**, mirroring RSI and GaP:
   - *tools*: model-backed and embodiment-free;
   - *general skills*: capabilities with typed I/O and named exits;
   - *task glue*: no exit contract, and never promoted without passing the same gates as a general skill. ORS's "what names a wrench … stays as graph glue" is the rule of thumb.
2. **Metadata ORS lacks**, to add on top of its fields:
   - an explicit embodiment block: arm, end-effector class (parallel jaw or O6 multi-finger), and required sensors (wrist camera, tactile, F/T);
   - `privileged: true/false` and a sim-only flag;
   - validated scope: object classes, pose ranges, seeds;
   - provenance: source task or graph, commit, evaluator version;
   - license.
3. **Availability** is computed at run time as the conjunction of three conditions:
   - the required connector or tools are present;
   - the embodiment block matches;
   - privileged skills are allowed in this tier.

   This is the RSI 27/25 filter and CHASE's "matching operation and supported current conditions" combined.
4. **Admission:**
   - evaluate on disjoint seeds with a frozen evaluator (CHASE; Skill2Real's 25 rollouts);
   - run a paired comparison against the incumbent (RoboBridge; Ma and Wu);
   - when folding variants, require behaviour-preserving tests (ORS);
   - add a per-task cap on lost successes (Recursia).
5. **Dedup:**
   - one bundle per capability question, with variants as profiles that keep defaults unchanged;
   - split a skill only when its preconditions or effects differ (Practice);
   - name collisions are errors; forks shadow through a higher-precedence registry.
   - Merging into macros can lower success (SkillComposer 0.76 → 0.40), so every merge passes the same gate.
6. **Versioning and retirement:**
   - a per-bundle version plus the evaluator version, with the commit recorded in every report;
   - conclusions expire when the evaluator changes (Wang, 2026);
   - scheduled re-validation, since ASPIRE-style one-time checks go stale;
   - retire or narrow a skill when re-validation fails, and keep rejected candidates for audit.

### Gaps
- I did not open the primary papers for RECENT, Teach and Grow, Recursia, DynaHarness, SkillComposer, MEMO, Repo2Skill-Evo, Skill2Real, ReSkill, Encore, PyRUA-DataFarm, TinyAstral or EmbodiedEvo. Their claims and numbers come from the 2611.22291 survey (17 Nov 2026), which cites them by author and year without arXiv IDs.
- These items surfaced only as search snippets and are unverified:
  - FederatedSkill (2606.03143)
  - "A Systematic Survey of Agentic Skills: Architecture, Lifecycle, and Security" (2608.29596)
  - "Weights or Skills? A Survey of Robot-Learning Techniques" (2608.01851)
  - "When Search Becomes Memory: Accelerating Robot Design Discovery with Self-Evolving Skills" (2605.25832), whose duplicate-merge prompt is described in the snippet
  - "Levels of Embodied Intelligence: A Vision and Roadmap toward Self-Evolving Robots" (2612.05701)
  - "Generalizable robotic manipulation through compositional skill reuse" (2611.00978, submitted 31 Oct 2026; its abs page showed no abstract)
- A search snippet attributes to 2610.20442 some AMP1+ memory details (42 tasks in random order, 24% success on the last 12). The arXiv abstract page did not show them, so they are unverified.
- I found no paper on skill-library management specifically for dexterous multi-finger hands, and no robot paper that measures the effect of deduplication at scale.
