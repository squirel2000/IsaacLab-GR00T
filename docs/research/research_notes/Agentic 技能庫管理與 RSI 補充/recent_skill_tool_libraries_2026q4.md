# Recent skill and tool libraries for LLM/VLM robot agents (window 2026-10-13 to 2026-12-13)

## Q1. Which new papers in the window propose or release a robot skill/tool library, or a way for an agent to grow one?

### Takeaway
The window is crowded. About 200 arXiv hits matched skill-library, self-evolving, code-as-policy and MCP queries for 2026-10-13 to 2026-12-13, and by my screening about 30 of them build or grow a robot skill/tool library. They fall into three groups:
- **Curated or benchmark libraries:** VABAR's 33 skills, the GaP self-learning study, and RAX's per-embodiment skills-lib.
- **Agent-grown libraries with an admission gate:** Skeptic, ReSkill, EvoTER, Robota-RSI, R²SI, GigaEvo-Robotics, Kinex, Skill-RSI, RoboEden, OpenSauce.
- **Dexterous or tactile variants:** Demo2Skill, PyRUA-Dex, TouchMem, ToaSt, CaTS.

DexAgent, EmbodiedSWE, GaP v1 and ASPIRE's paper all predate the window and are background.

### Cited Findings

#### How the list was built (method note)
- I ran 10 arXiv API queries limited to `submittedDate:[20261013 TO 20261213]` ("skill library", "tool library", self-evolving/lifelong + skill, code-as-policies, MCP + robot, agent skills/SKILL.md/skill registry, agentic + skills in cs.RO, and others). They returned 202 unique papers. I screened all titles and read about 45 abstracts and submission histories on arxiv.org/abs. Dates below are the arXiv v1 submission dates from each abs page unless marked otherwise.

#### A. Libraries that are the main artifact, or benchmarks built around one (in window)
- **VABAR: A Variational Automation Benchmark for Agentic Robotics**, arXiv 2611.06881, v1 2026-11-04 — [arXiv](https://arxiv.org/abs/2611.06881)
  - **Authors and lab:** Shuangyu Xie, Kaiyuan Chen, …, Linxi Fan, Yuke Zhu, Spencer Huang, Ken Goldberg. The repo is in the BerkeleyAutomation GitHub org. — [repo](https://github.com/BerkeleyAutomation/VABAR)
  - **Library:** "a library of 33 generalizable skills with human-authored programmatic reference solutions". — [arXiv](https://arxiv.org/abs/2611.06881)
    - It extends the Modular Open Robot Skill Library (open-robot-skills) for functional-feature manipulation, constrained placement and deformable cables. — [repo README](https://github.com/BerkeleyAutomation/VABAR)
  - **Tasks:** six classes (tool sorting, tool hanging, gear meshing, syringe packing, cable insertion, cable routing), built on the Newton physics engine. — [arXiv](https://arxiv.org/abs/2611.06881)
    - The benchmark has 12 cells (6 classes × 2 levels) with 30 frozen instances each, and also runs in Isaac Lab Arena on Isaac Sim. — [repo README](https://github.com/BerkeleyAutomation/VABAR)
  - **Code:** BerkeleyAutomation/VABAR, Apache-2.0, 12★. "VABAR 1.0 release" commit on 2026-11-09; last commit 2026-11-13. — [repo](https://github.com/BerkeleyAutomation/VABAR)
- **A Controlled Study of Models, Skills, Feedback, and Curriculum in Agentic Robotics**, arXiv 2611.09030, v1 2026-11-06 — [arXiv](https://arxiv.org/abs/2611.09030)
  - **Authors:** Kaiyuan Chen, Xinyue Zhu, … Ken Goldberg. Affiliations listed in the HTML: UC Berkeley, Bosch, NVIDIA. — [arXiv HTML](https://arxiv.org/html/2611.09030)
  - **Study scope:** 9 manipulation tasks, 631 experiment configurations and 28K coding-agent rollouts. — [arXiv](https://arxiv.org/abs/2611.09030)
    - The HTML reports 27,600 rollouts in total, 17,900 GPU-hours on RTX PRO 6000 plus 2,700 GPU-hours on A100, and about $70,000 of compute. — [arXiv HTML](https://arxiv.org/html/2611.09030)
  - **Library used:** open-robot-skills, which "holds 30 skills with 72 scripts", mostly perception (11) and grasping (8), in the Agent Skills format (SKILL.md plus scripts). It is combined with VABAR's task-specific expert skills. — [arXiv HTML](https://arxiv.org/html/2611.09030)
  - **Findings:**
    - The bottleneck is "often not the access to sufficient information, but interpreting it into the right policy update". — [arXiv](https://arxiv.org/abs/2611.09030)
    - "Weaker models largely compose behaviors already represented in the skill library, while stronger models selectively reuse and depart from human-provided skills." — [arXiv HTML](https://arxiv.org/html/2611.09030)
  - **Code:** graph-robots/agentic-self-learning, Apache-2.0, 12★, created 2026-10-22, single commit 2026-11-11. It runs any RoboSimStudio task. — [repo](https://github.com/graph-robots/agentic-self-learning)
- **RAX: Scaling Online Exploration for Robot Agents**, arXiv 2610.22496, v1 2026-10-15 — [arXiv](https://arxiv.org/abs/2610.22496)
  - **Authors:** Runhan Huang, Xiangcheng Zhang, et al. (20 authors). Affiliation not verified.
  - **Method:** a coding agent writes robot control code "without action demonstration data, hand-engineered action primitives, or value-function guidance" and compiles what worked into modular programs. — [arXiv](https://arxiv.org/abs/2610.22496)
  - **Results:** +37.4% on average over top baselines in simulation. On real robots it learns memory-dependent, articulated, high-precision, deformable and long-horizon mobile tasks "by composing verified skills from prior exploration sessions". — [arXiv](https://arxiv.org/abs/2610.22496)
  - **Code:** robot-agent-exploration/rax, last commit 2026-10-24.
    - Simulation branches: RoboDojo and BEHAVIOR-1K (Isaac Sim 5.1); HumanoidArena (Isaac Sim 6.1, Unitree G1 with Dex3 hands); DexJoCo (MuJoCo, Franka arms with Allegro hands); LIBERO and LIBERO-PRO. — [repo](https://github.com/robot-agent-exploration/rax)
    - The library lives in robot-agent-exploration/skills-lib (26★, no licence detected, created 2026-10-15, last commit 2026-10-19). It has one branch per embodiment: `rby1` (Rainbow RB-Y1, 6 skills) and `franka` (FR3, 5 skills). — [skills-lib](https://github.com/robot-agent-exploration/skills-lib)
- **Skeptic: Grounding Failure Diagnosis for Robot Skill Discovery**, arXiv 2611.33560, v1 2026-11-25 — [arXiv](https://arxiv.org/abs/2611.33560)
  - **Authors:** Wenfang Sun, Jianghao Deng, Wenzhe Yin, Yingjun Du, Cees G. M. Snoek.
  - **Method:** a training-free protocol. A grounded event log is built from depth and proprioception, and "verified promotion" requires both a development-success threshold and independent reproduction before a skill enters the shared library. — [arXiv](https://arxiv.org/abs/2611.33560)
  - **Results:**
    - False-impossibility judgments fall from 19.5 to 8.5 per campaign across 60 audited tasks. — [arXiv](https://arxiv.org/abs/2611.33560)
    - Held-out success rises by 14.9 pp on 80 LIBERO-Pro tasks (63.4% to 78.3%) and by 11.7 pp on 7 Robosuite tasks, using the open-weight Qwen3.8-27B. — [arXiv](https://arxiv.org/abs/2611.33560); [repo](https://github.com/lmsdss/Skeptic)
  - **Code:** lmsdss/Skeptic, Apache-2.0, 9★, last commit 2026-12-03. It is built on the NVlabs ASPIRE v1.0 code base. — [repo](https://github.com/lmsdss/Skeptic)
- **RoboEden: Learning Reusable Robot Skills from Scene Observations through Self-Tasked Practice**, arXiv 2612.08837, v1 2026-12-05 — [arXiv](https://arxiv.org/abs/2612.08837)
  - **Authors:** Wenjing Tang, Jintian Cai, Yuan Liu, Jingwen Shang, Cewu Lu, Panpan Cai. GitHub org: RoboticSJTU.
  - **Method:** reconstructs a digital twin from one scene video, then a multi-agent coding team builds "skill and experience libraries". — [arXiv](https://arxiv.org/abs/2612.08837)
    - The exported "Skill & Experience Pack" contains skill policies, a tool registry and an experience library, with a manifest recording robot/scene compatibility and SHA-256. — [repo](https://github.com/RoboticSJTU/RoboEden)
  - **Results:** 98.6% overall success in 4 simulated household scenes, and 100% on long-horizon tasks of up to 24 actions. The online-only variant reaches 67.4% (+22.9 pp). — [arXiv](https://arxiv.org/abs/2612.08837)
  - **Code:** RoboticSJTU/RoboEden, 4★, no licence detected, created 2026-12-05, last commit 2026-12-08. Requires the Codex CLI. — [repo](https://github.com/RoboticSJTU/RoboEden)
- **From My Robot to Yours: Turning Local Experience into Transferable Robot Skills (OpenSauce)**, arXiv 2612.17072, v1 2026-12-10 — [arXiv](https://arxiv.org/abs/2612.17072)
  - **Authors:** Peiyan Li … Tieniu Tan (37 authors).
  - **Design:** a "framework and sharing platform that separates platform-agnostic task skills from platform-bound environment MCPs". — [arXiv](https://arxiv.org/abs/2612.17072)
  - **Evaluation:** 8 simulation platforms and 2 real embodiments.
  - **Results:**
    - Mean success rises from 41.1% to 93.3% sim-to-sim, from 30.0% to 89.4% sim-to-real, and from 30.0% to 94.4% real-to-real. — [arXiv](https://arxiv.org/abs/2612.17072)
    - Cross-platform transfer reaches 100%, against at most 61.3% for VLA/WAM baselines. — [arXiv](https://arxiv.org/abs/2612.17072)
    - Adaptation costs $0.88, against $192 for the baselines. — [arXiv](https://arxiv.org/abs/2612.17072)
  - **Code:** the project page links no code and names no team or robots. — [project page](https://robot-opensauce.github.io/)
- **Demo2Skill: Equipping Robo-Use Agents with Dexterous Skills through Demonstration and Simulation**, arXiv 2611.39453, v1 2026-11-29. See Q4 for details. — [arXiv](https://arxiv.org/abs/2611.39453)
- **Reconfiguring Procedural Knowledge for Compositional Robot Skill Adaptation (RecPo)**, arXiv 2611.22174, v1 2026-11-17, NeurIPS 2026 — [arXiv](https://arxiv.org/abs/2611.22174)
  - **Authors:** Daehee Lee, Dongsu Lee, Sanghyun Ahn, Minjong Yoo, Honguk Woo.
  - **Method:** a procedure knowledge base of skill-induced transitions. It is not an LLM-agent library: it takes no language command. — [arXiv](https://arxiv.org/abs/2611.22174)
  - **Results:** 91.9% ordered completion on an extended Franka Kitchen, with 1.0 ms of task inference per episode. — [arXiv](https://arxiv.org/abs/2611.22174)
  - **Code:** L2dulgi/RecPo, 1★, single commit 2026-12-01. — [repo](https://github.com/L2dulgi/RecPo)

#### B. Agent grows or maintains its own library (self-evolving / RSI), in window
- **ReSkill: Selective Self-Improvement for Robot Manipulation**, arXiv 2611.10510, v1 2026-11-07 (v2 2026-11-26), Zheng Sun … Fei Chen — [arXiv](https://arxiv.org/abs/2611.10510)
  - **Method:** a skill library plus an object-centric task graph. "Candidate revisions undergo full-task evaluation and paired comparisons before adoption."
  - **Results:**
    - RoboDojo (10 tasks) rises from 30.0% to 86.2%.
    - 62/80 real-robot trials succeed (77.5%).
    - The median revision changes 3 functions (about 0.5% of a program), and 39% of task-specific functions in later tasks reuse existing implementations.
  - **Code:** project page only ([zainzh.github.io/ReSkill](https://zainzh.github.io/ReSkill/)); no code repo found.
- **RESET: One Demonstration, One Verified World, Self-Improved Skills Across Embodiments**, arXiv 2611.31894, v1 2026-11-24 (v3 2026-12-07), Zheng Sun … Fei Chen — [arXiv](https://arxiv.org/abs/2611.31894)
  - **Method:** rebuilds a world from one demonstration and freezes a read-only success criterion from it. It then evolves white-box task graphs and skill code, and deploys with zero runtime LLM calls.
  - **Results:** 97% average success on unseen layouts in simulation (8 tasks), against 27% for zero-shot code, 31% for pi0.5 and 50% for Diffusion Policy.
  - **Code:** ZainZh/RESET, 58★, licence NOASSERTION. Its description calls it a "project page". — [repo](https://github.com/ZainZh/RESET)
- **EvoTER: Evolving Embodied Agents via Tool-Use Experience and Reflection**, arXiv 2611.27797, v1 2026-11-20, Yingting Zhou … Dongbin Zhao — [arXiv](https://arxiv.org/abs/2611.27797)
  - **Method:** three roles. An Explorer records trajectories, a Diagnoser distills them into skills (tool selection, parameters, postcondition checks, recovery), and a Validator "retains candidate revisions only when they improve complete-task success in fresh sessions".
  - **Results:** simulation success rises from 53.60% to 80.40%; real long-horizon success rises from 20% to 80–100%.
  - **Code:** anonymous project page only. — [project](https://evoter-project.github.io/)
- **Robota-RSI: Toward Unified Harness Pre-Training, Consolidation, and Post-Training for Robot-Use Agents**, arXiv 2612.13193, v1 2026-12-08, Yunze Liu … Han Cai — [arXiv](https://arxiv.org/abs/2612.13193)
  - **Method:** coding agents revise instructions and executable tools. "Consolidation packages tool compositions, checks, and recovery into skills exposed as native tools."
  - **Results:**
    - On 34 RoboDojo configurations, Opus 5.5 success rises from 9.1% to 49.4%.
    - Runs are 1.49× faster at 45.5% lower model cost.
    - On LIBERO-Long, success rises from 56% to 80%.
    - It transfers to a real dual-arm YAM cell.
  - **Code:** the robota-ai/robota-rsi repo is only the project page (1★). — [project](https://robota-ai.github.io/robota-rsi/)
- **R²SI: Recursive Robot Self-Improvement for Generalizable Embodied Agents**, arXiv 2612.11024, v1 2026-12-07, Honglin Zhang … Yong Li — [arXiv](https://arxiv.org/abs/2612.11024)
  - **Method:** revises shared instructions, Python tools and execution settings. A Recursion Agent compares candidate versions on development tasks.
  - **Results:** RoboDojo Score rises from 56.69 to 70.85 (63.13% success, against 20.36% for the GPT-6 Astra agent baseline). Success is 60.00% on 8 tasks held out from revision.
  - **Code:** not found.
- **Kinex: One Self-Improving Agent for Every Robot**, arXiv 2612.12448, v1 2026-12-08, Chenxiao Gao … Na Li, Bo Dai — [arXiv](https://arxiv.org/abs/2612.12448)
  - **Design:** a ROS 2 Device layer, an asyncio Execution layer with a unified world clock, and a Skill layer of "progressively disclosed procedural guidance". "Code-as-Skill distills a reusable, task-agnostic library of tools and skills."
  - **Results:**
    - RoboDojo reaches 77.4% zero-shot and 79.8% with Code-as-Skill.
    - On RoboCasa, success rises from 41% to 82%.
    - A physical bimanual robot was also tested.
  - **Code:** no code URL is listed on the abs page.
- **GigaEvo-Robotics: From Failed Rollouts to Reusable Skills for Long-Horizon Tasks in Simulation and on Real Robots**, arXiv 2612.02290, v1 2026-12-01 (v2 2026-12-07), Egor Cherepanov … Tatiana Zemskova — [arXiv](https://arxiv.org/abs/2612.02290)
  - **Method:** coding agents plus quality-diversity search. Paired parent/offspring rollouts expose regressions, and experience is distilled into "a persistent library of executable skills, textual insights, and complete planners".
  - **Results:**
    - BEHAVIOR-1K mean Q-score is 0.689 over 14 tasks.
    - MIKASA-Robo-VLA reaches 98.36% over 90 tasks.
    - RoboMME Original reaches 99.63%.
  - **Code:** CognitiveAISystems/GigaEvo-Robotics, 2★, created 2026-12-08, licence NOASSERTION. Found via GitHub search; contents not inspected.
- **Compile Once, Run Cheap: Frozen, Portable Skills for Embodied Agents, and What Recursive Self-Improvement Adds (Skill-RSI)**, arXiv 2610.25114, v1 2026-10-18, Jingwen Bai … Shuang Liu — [arXiv](https://arxiv.org/abs/2610.25114)
  - **Method:** a strong model authors a skill offline until it passes an exam on hidden layouts.
    - The gate is 95% success with zero aborts.
    - Campaigns are recorded in a tamper-evident ledger.
  - **Results:**
    - On 7 RoboTwin 2.0 tasks, Claude Code compiled 4 tasks into 7 frozen skills, at USD 4.29–8.22 of author cost each, or USD 55 per skill counting 13 failed campaigns.
    - The other 3 tasks did not compile in 18 campaigns.
    - Inherit-and-repair beat from-scratch rewriting in 8 of 8 campaigns (p = 0.004).
  - **Code:** [Orillusion/embodied-skill-rsi](https://github.com/Orillusion/embodied-skill-rsi), linked from the abs page; not inspected.
- **RegHarness: Regulating What Code-as-Policy Agents Keep from Steps to Skills**, arXiv 2611.33739, v1 2026-11-25 — [arXiv](https://arxiv.org/abs/2611.33739)
  - **Method:** revisions to skills, primitives and rules "remain disabled by default until explicitly enabled by the authors".
  - **Results:** LIBERO-PRO 87.8% (158/180), against 39.4% for RATs; MolmoSpaces 72.0%.
  - **Code:** not found.
- **SEAR: Self-Evolving Agentic Robotics**, arXiv 2610.18792, v1 2026-10-13 (v2 2026-12-07) — [arXiv](https://arxiv.org/abs/2610.18792)
  - **Setup:** a benchmark and framework testing 7 frontier models on 330 simulated and 5 physical tasks.
  - **Findings:**
    - "A skill library helps the models in the middle most."
    - "Control code and shared routines transfer across tasks and simulators, while task-specific solutions do not."
  - **Code:** no link on the abs page.
- **EmbodiedEvo: Self-Evolving Coding Agent For Physical Intelligence**, arXiv 2610.18867, v1 2026-10-13 — [arXiv](https://arxiv.org/abs/2610.18867)
  - **Method:** distills reusable code Skills and diagnostic Lessons.
  - **Results:**
    - RoboDojo-Sim average score is 44.48 with 37.82% success.
    - Experience from a stronger model raises weaker models' success by +8.86 and +5.50 pp.
  - **Code:** no link on the abs page.
- **PyRUA-REAL: Robot Exploration and Adaptive Learning through RSI in the Real World**, arXiv 2611.06768, v1 2026-11-04, Qiang Wang … Daquan Zhou — [arXiv](https://arxiv.org/abs/2611.06768)
  - **Method:** persistent memory plus reusable executable skills.
  - **Results:** 91.1% average over 8 real tasks; 84.4% on the 42 RoboDojo tasks.
  - **Code:** a repo named Qistee/PyRUA-REAL (0★) exists. It is not confirmed as official.
- **ACE-CaP-0: Real-World Code-as-Policies in the Era of Experience**, arXiv 2611.16872, v1 2026-11-12 — [arXiv](https://arxiv.org/abs/2611.16872)
  - **Method:** "Demonstrations on Request and Simulation on Demand".
  - **Results:** frozen programs succeed in 92.1% (221/240) of trials across 8 real tasks.
- **HandoffSelect: External Skill Retrieval and World-Model-Guided Selection for Robotic Manipulation**, arXiv 2612.05107, v1 2026-12-03, single author — [arXiv](https://arxiv.org/abs/2612.05107)
  - **Method:** imports external skills from the web when it finds a capability gap. When several skills serve the same purpose, it uses world-model video previews to pick one.
  - **Results:** 60.5 points on RoboDojo egg-holder layouts.
- **AMP1 (On Agentic Manipulation Policies)**, arXiv 2611.09892, v1 2026-11-06 (v4 2026-11-24), Apple — [arXiv](https://arxiv.org/abs/2611.09892)
  - **Design:** explicitly *no* skill library. "The basic harness supplies no grasping, pushing, or placing skills." A persistent memory store lowers the RoboDojo bimanual failure rate by 4.6×.
  - **Results:** RoboLab-120 85.6% zero-shot; 104/108 real trials.
  - **Code:** apple-aiml-research/ml-amp, 221★, licence NOASSERTION (custom licence), created 2026-11-07, last commit 2026-12-01. — [repo](https://github.com/apple-aiml-research/ml-amp)
- **Auriga Technical Report: A Task-Agnostic Agent Harness for Zero-Shot Embodied Manipulation**, arXiv 2611.01112, v1 2026-10-31 — [arXiv](https://arxiv.org/abs/2611.01112)
  - **Design:** a harness evolved over "13 cross-task capability iterations" rather than a skill store. It uses tool calls or synthesized programs and a single admission gateway.
  - **Results:** RoboDojo 57.7% (64.0 Score). RoboCasa365 73.2% per the abstract.
    - The README reports 71.8% (1,794/2,500) for the technical-report configuration and 62.0% (220/340) for the leaderboard-compliant one. — [repo](https://github.com/lose4578/Auriga)
  - **Code:** lose4578/Auriga, MIT, 50★, last commit 2026-12-03.

#### C. Harnesses, benchmarks and verification work that shape library design (in window)
- **LEAF: Do Agent-as-Policy Robots Notice and Fix Their Own Failures?**, arXiv 2611.36670, v1 2026-11-26 — [arXiv](https://arxiv.org/abs/2611.36670)
  - **Benchmark:** 40 trap tasks with "interchangeable agent and robot harnesses above one MCP interface".
  - **Release:** benchmark, code, interface and more than 6M labeled frames.
- **FEIJOA: Task-Driven Grounding and Execution for Mobile Manipulation**, arXiv 2611.04080, v1 2026-11-02, with Kaelbling and Lozano-Pérez among the authors — [arXiv](https://arxiv.org/abs/2611.04080)
  - **Method:** a harness that "checks each skill's preconditions … and verifies the skill's effect from observations before and after execution".
  - **Results:** 35 of 50 tasks completed on a real Spot; 13 of the 15 failures were caused by the physical skills.
- **DiMuRe: Diagnosis-Guided Multilevel Recovery for Robotic Task Execution**, arXiv 2611.04226, v1 2026-11-03 — [arXiv](https://arxiv.org/abs/2611.04226)
  - **Method:** a library of recovery skills, including bounded VLA grasping, chosen by preconditions.
  - **Results:** on LIBERO-Disturb, 77.65% against 58.68% for the original program.
- **Embodied First Exam**, arXiv 2611.12177, v1 2026-11-09 — [arXiv](https://arxiv.org/abs/2611.12177)
  - **Benchmark:** 1,156 tasks in 35 suites on 47 robots, including dexterous suites. GPT-6 Astra in Codex reaches 34% in the Standard Setting.
  - **Code:** mll-lab-nu/embodied-first-exam, MIT, 373★, pushed 2026-12-13.
- **Certifying That an Agent Skill Helps: Anytime-Valid, Resubmission-Proof and Verifiable Admission for Skill Registries**, arXiv 2611.40028, v1 2026-11-29 (cs.AI, not robot-specific) — [arXiv](https://arxiv.org/abs/2611.40028)
  - **Method:** a statistical admission gate (paired exams on hidden variants, e-value FDR control).
  - **Finding:** "online control admits 2.4 of 87 SkillsBench skills from 18" paired units.
  - **Code:** [ncdingari/skill-admission-gate](https://github.com/ncdingari/skill-admission-gate).
- **Harness²: Building Robotic Harnesses with a VLM Harness for Fine-Grained Manipulation**, arXiv 2611.41846, v1 2026-11-30 — [arXiv](https://arxiv.org/abs/2611.41846)
  - **Argument:** agents "improve by rewriting prompts, programs, and skill libraries" but "what fine-grained tasks lack cannot be written: perception precise to the millimeter, and control fast and reliable enough for contact. These capabilities must be trained."
- **Surveys and pointers, all in window:**
  - *Towards Agentic Robots: Model, Data, Environment, and Harness*, 2610.20442, v1 2026-10-14, v2 2026-12-03, with the [Awesome-Agentic-Robots](https://github.com/chonghanqin/Awesome-Agentic-Robots) list. — [arXiv](https://arxiv.org/abs/2610.20442)
  - Titles from the arXiv API, abstracts not reviewed:
    - *Recursive Self-Improvement in Physical AI: Mechanisms, Evidence, and Evaluation* (2610.38266, 2026-10-28)
    - *Agentic Robotics: A Functional Perspective* (2611.39572, 2026-11-29)
    - *Recursive Self-Improvement in Embodied Agents: What the Robot Experiments Show* (2612.06775, 2026-12-04)
- **Generic Agent-Skills library-management papers** (titles from the arXiv API; not robot-specific, abstracts not reviewed):
  - *How Agent Skills Evolve: A Large-Scale Empirical Study of Skills on GitHub* (2611.04456, 2026-11-03)
  - *SkillBuffBench* (2611.22017, 2026-11-17)
  - *When Agent Skills Go Stale: Runtime Behavior and Selective Maintenance in Evolving Environments* (2611.22525, 2026-11-17)
  - *What Does Skill Lift Actually Measure? … SkillsBench* (2611.33943, 2026-11-25)
  - *What Makes an Agent Skill Effective?* (2612.12725, 2026-12-08)
  - *Jailbreaking Robot Coding Agents via Sequential Decomposition Attacks* (2612.08233, cs.RO, 2026-12-04)
  - *EvoMoSkill: Evolving a Mixture-of-Skills for LLM Agents* (2611.35621, cs.CL, 2026-11-26) — [arXiv](https://arxiv.org/abs/2611.35621)
- **Also in window: code-as-policy and RSI robot papers screened by title only** (no claims made about their libraries):
  - MoCaP (2610.20998, 10-14)
  - RoboAuto (2610.36533, 10-27)
  - Compounding Physical RSI (2611.06654, 11-04)
  - Rethinking Self-Repair in Code-as-Policy Agents (2611.06863, 11-04)
  - Real2Worlds2Real (2611.31098, 11-23)
  - ATLAS humanoid harness (2611.39194, 11-29)
  - CaAP (2611.40563, 11-30)
  - Pixel Code Policy (2611.40331, 11-30)
  - LabApprentice (2611.40568, 11-30)
  - WB-RSI (2611.41697, 11-30)
  - KnowinAgent-for-RoboDojo (2612.01893, 12-01)
  - CARIO (2612.10357, 12-07)
  - LoopROS (2612.16642, 12-10)
  - CodeScaff (2612.16912, 12-10)
  - REVEAL (2612.16866, 12-10; see Q4)

#### D. Older background (before 2026-10-13); listed for comparison only
- **DexAgent: An Agentic Human2Sim2Robot Framework for Dexterous Manipulation with Self-Evolving Tool Library**, arXiv 2609.35318, v1 2026-09-28, v2 2026-10-02 — [arXiv](https://arxiv.org/abs/2609.35318)
  - **Authors:** Youhui Wang, Yunzhu Li, Li Fei-Fei, Jiajun Wu, Huang Huang.
  - **Library:** "Newly developed skills and verifiers are retained in its tool library, making it self-evolving." — [arXiv](https://arxiv.org/abs/2609.35318)
    - A search-engine snippet of the PDF gives 103 skills and 188 verifiers. I did not verify these in the paper. — [arXiv PDF](https://arxiv.org/pdf/2609.35318)
    - A secondary summary reports 63.6% against 18.2% for the best baseline over 11 real tasks. — [Digg summary](https://digg.com/ai/n46htk8s)
  - **Code:** dexagent1/DexAgent, MIT, 70★, created 2026-10-02, last commit 2026-10-12, so no commits inside the window. Uses Isaac Sim 5.0 for deformable cords. — [repo](https://github.com/dexagent1/DexAgent)
- **EmbodiedSWE: Coding Agents for Long Horizon Dexterous Robotics**, arXiv 2609.27308, v1 2026-09-23 — [arXiv](https://arxiv.org/abs/2609.27308)
  - **Setup:** an Isaac Lab benchmark plus EmbodiedSWE-Gen.
  - **Code:** EmbodiedSWE/EmbodiedSWE, Apache-2.0, 206★. It *was* updated in the window: last commit 2026-10-23, and an `isaacsim-6` branch adds Isaac Sim 6.2 / Isaac Lab 3.0. — [repo](https://github.com/EmbodiedSWE/EmbodiedSWE)
- **GaP: A Graph-as-Policy Multi-Agent Self-Learning Harness For Variational Automation Tasks**, arXiv 2607.05369 — [arXiv](https://arxiv.org/abs/2607.05369)
  - **Dates:** v1 2026-07-06; v2 2026-10-23 and v3 2026-11-04 fall inside the window. CoRL 2026 Spotlight.
  - **Library:** introduces MORSL (= open-robot-skills).
- **ASPIRE: Agentic Skills Discovery for Robotics**, arXiv 2607.00272 — [repo](https://github.com/NVlabs/ASPIRE)
  - **Paper date:** July 2026 per the ID prefix; exact date not verified.
  - **In-window release:** the "ASPIRE v1.0" code release commit is dated 2026-10-16. The README news says v1.0 reaches 99% success on 80 LIBERO-Pro tasks and solves a Rubik's Cube.
  - **Code:** NVlabs/ASPIRE, Apache-2.0, 1132★. No commits after 2026-10-16 in the feed.
- **Skill-SLM: Agent Skill-driven Small Language Models for Reliable Robot Operation**, arXiv 2610.10812, v1 2026-10-07, so just outside the window. Covers UAV and ground vehicles. — [arXiv](https://arxiv.org/abs/2610.10812)

### Inferences
- The field split in Q4 2026:
  - **Human-curated, versioned skill registries** in the Agent Skills format (open-robot-skills/VABAR, RoboSkillHub, Unitree RobotSkills, GDM plugin).
  - **Agent-grown libraries guarded by an admission test** (Skeptic, ReSkill, EvoTER, R²SI, Robota-RSI, GigaEvo, Skill-RSI). Almost all of these report results on RoboDojo, LIBERO-Pro or RoboCasa with parallel grippers.
- The most decision-relevant papers for a team choosing a base are:
  - Skeptic and ReSkill/EvoTER, for admission gates;
  - OpenSauce, which separates skills from per-platform environment MCPs;
  - VABAR / 2611.09030, for an evidence base on how much a curated library helps.
- AMP1 argues the opposite way (no skills, memory only). Its library-free result is a useful counterpoint, not a library base.
- Many in-window papers have no public code. EvoTER, ReSkill, R²SI, Kinex, Robota-RSI, SEAR, EmbodiedEvo and OpenSauce were all paper or project-page only as of 2026-12-13.

### Gaps
- Affiliations for RAX, Demo2Skill, ReSkill/RESET, Kinex, OpenSauce, R²SI and several others were not verified. Only 2611.09030's affiliations were confirmed from arXiv HTML.
- I did not check CoRL/ICRA/RSS 2027 submission lists or OpenReview directly; only RecPo (NeurIPS 2026) and GaP (CoRL 2026) state venues.
- **"NVIDIA SRL Astranomy":** no web result for the name. The closest NVIDIA SRL item found was a blog about GB300 compute-tray assembly, which describes no skill library. — [NVIDIA dev blog](https://developer.nvidia.com/ko-kr/blog/the-machines-that-make-the-machines/). The name may be misspelled or not public.
- The arXiv screen relied on keyword queries, so papers that describe a skill library without those words may be missed.

## Q2. Which GitHub repos for robot-agent skill/tool libraries were created or actively updated in the window?

### Takeaway
Three new, actively maintained robot skill libraries appeared in the window:
- Unitree RobotSkills (official, 18 skills, last commit 2026-12-12)
- Google DeepMind's robotics Antigravity plugin (19 skills, last commit 2026-12-12)
- runtime-si/RoboSkillHub, a superset of open-robot-skills with pinning and verification tiers (last commit 2026-12-01)

The GaP ecosystem kept moving through VABAR and agentic-self-learning (November). Paper-code repos with library components (ASPIRE v1.0, RAX, Skeptic, Demo2Skill, RoboEden, AMP1, Auriga) were also released or updated. MCP-style tool servers (dimos, omnisim, ORAH, robot-harness) are active, but most of them expose tools rather than a curated skill library.

### Cited Findings

#### Data note
- **Stars, licence and creation date:** GitHub REST API (search/repositories), queried 2026-12-13.
- **Last-commit dates:** default-branch commit Atom feeds (`github.com/<repo>/commits/<branch>.atom`), queried 2026-12-13.
- **pushed_at:** can reflect pushes to non-default branches, so it is noted separately where it differs from the default-branch commit date.

#### Robot-control skill libraries (new or updated in window)
- **unitreerobotics/unitree_robotskills** — [repo](https://github.com/unitreerobotics/unitree_robotskills)
  - **Repo facts:** Apache-2.0, 188★, created 2026-10-28, last commit 2026-12-12 ("Count the R1-D fold clothes skill: 18 skills").
  - **Contents:** 18 skills across 15 task types, each a `SKILL.md` plus code tools and a `safety.md`, for the R1-D, R1-7a and G1-D robots.
    - Supported models include DeepSeek, Qwen, Claude and GPT. Supported harnesses include DeepSeek-Harness, Claude Code and Codex.
    - Tasks: navigation, painting, Chinese chess, gomoku, sandwich making, curtain opening, laundry, shoes, pillow, quilt, microwave bread, shirt folding, marker sorting, bathroom counter tidy.
    - The README states: "End-to-end hardware validation of the six R1-D household skills is pending."
  - **Public release:** news coverage on 2026-12-11/12 says it uses the open Agent Skills standard and lists 16 skills (fewer than the current README). — [unwire.hk](https://unwire.hk/2026/12/12/unitree-robotskills-ai-agent/life-tech/robotics/); [AlphaSignal](https://alphasignal.ai/news/unitree-robotskills-lets-ai-agents-control-physical-robots-without-training)
    - Secondary coverage says agents call preset motion tools on Unitree SDK2/controllers and cannot send arbitrary joint commands. — [AlphaSignal](https://alphasignal.ai/news/unitree-robotskills-lets-ai-agents-control-physical-robots-without-training)
- **google-deepmind/robotics-antigravity-plugin** — [repo](https://github.com/google-deepmind/robotics-antigravity-plugin)
  - **Repo facts:** Apache-2.0, 566★, created 2026-11-16; release v0.1.13 on 2026-11-25; last commit 2026-12-12.
  - **Contents:** 19 SKILL.md skill directories (from the repo tree): blender-creation, fr3-duo-control, i2rt-yam-bringup, i2rt-yam-ik, iteration, motion-planning, mujoco-audit, mujoco-playground, mujoco-playground-rl, mujoco-showcase-shot, mujoco-studio-sidecar, pick-and-place, rgb-object-localization, share-example, sim2real-gauntlet, sim2real-iteration, so101-bringup, visual-servoing, workspace-calibration.
    - 7 more MuJoCo API skills are bundled when installed from the Antigravity marketplace.
  - **Workflow:** "Your agent writes the controller, tests it in MuJoCo simulation, and runs the same code on a real robot arm." Targets are I2RT YAM / YAM Pro, LeRobot SO-101 and bimanual FR3.
  - **Install:** also via `npx skills add`. Gemini perception skills need `GEMINI_API_KEY`. — [plugin README](https://github.com/google-deepmind/robotics-antigravity-plugin/tree/main/plugins/robotics)
- **runtime-si/RoboSkillHub** — [repo](https://github.com/runtime-si/RoboSkillHub)
  - **Repo facts:** Apache-2.0, 244★, created 2026-11-04, last commit 2026-12-01.
  - **Description:** "Robotic Skills Library Developed By Silicon Valley Company Runtime.si". It is "an open library of robot skills that any robot policy can build on", for GaP graphs, Code-as-Policies prompts or tool-calling agents.
  - **Contents:** it includes "the 8 tools, 33 skills and 2 policies of open-robot-skills" plus its own bundles.
    - Recent commits add domino, cable and brick skills.
    - Integrations include a YAM TCP bridge and Isaac (6.2) station adapters.
  - **Tooling:**
    - Robot-aware search (`--embodiment yam_i2rt --arms 1`).
    - Weights pinned on the Hugging Face Hub, with `skills.lock` by commit and digest.
    - `roboskillhub check`.
    - Derived tiers: community, then sim-verified, then real-verified.
- **graph-robots/graph-as-policy (GaP engine)** — [repo](https://github.com/graph-robots/graph-as-policy)
  - **Repo facts:** Apache-2.0, 248★; last commits 2026-11-11 (pointer to the self-learning pipeline), 2026-11-04 (CoRL citation) and 2026-10-19 (RobotIO autolab PR).
- **graph-robots/agentic-self-learning** — Apache-2.0, 12★, created 2026-10-22, one commit 2026-11-11. — [repo](https://github.com/graph-robots/agentic-self-learning)
- **BerkeleyAutomation/VABAR** — Apache-2.0, 12★, created 2026-10-27, last commit 2026-11-13. Adds 33 skills on top of MORSL. — [repo](https://github.com/BerkeleyAutomation/VABAR)
- **robot-agent-exploration/skills-lib** — 26★, no licence detected, last commit 2026-10-19. Agent-written skills, one branch per embodiment. — [repo](https://github.com/robot-agent-exploration/skills-lib)
  - Harness: robot-agent-exploration/rax, last commit 2026-10-24. — [repo](https://github.com/robot-agent-exploration/rax)
- **NVlabs/ASPIRE** — Apache-2.0, 1132★. The v1.0 release on 2026-10-16 is the last commit. — [repo](https://github.com/NVlabs/ASPIRE)
  - The README frames it as "'Trained model' is a repo of sensorimotor skills instead of floating weights."
- **telekinesis-ai/telekinesis-examples** — Apache-2.0, 88★, created 2025-12-19, last commit 2026-12-01. — [repo](https://github.com/telekinesis-ai/telekinesis-examples)
  - It is described as the "Telekinesis Agentic Skill Library", examples for a commercial "Agentic OS" Python library.

#### Paper-code repos with a library or memory component (created or updated in window)
- **apple-aiml-research/ml-amp (AMP1)** — 221★, NOASSERTION licence, created 2026-11-07, last commit 2026-12-01. — [repo](https://github.com/apple-aiml-research/ml-amp)
- **lose4578/Auriga** — MIT, 50★, created 2026-10-31, last commit 2026-12-03. — [repo](https://github.com/lose4578/Auriga)
- **lmsdss/Skeptic** — Apache-2.0, 9★, last commit 2026-12-03. — [repo](https://github.com/lmsdss/Skeptic)
- **OrangeRangeAngeNge/Demo2Skill** — 57★, no licence detected, last commit 2026-12-09. The pipeline was released 2026-12-05. — [repo](https://github.com/OrangeRangeAngeNge/Demo2Skill)
- **RoboticSJTU/RoboEden** — 4★, last commit 2026-12-08. — [repo](https://github.com/RoboticSJTU/RoboEden)
- **FVL-Repo/TouchMem** — MIT, 2★, created 2026-11-26, pushed 2026-12-08 (GitHub API). — [repo](https://github.com/FVL-Repo/TouchMem)
- **L2dulgi/RecPo** — 1★, single commit 2026-12-01. — [repo](https://github.com/L2dulgi/RecPo)
- **ZainZh/RESET** — 58★, pushed 2026-12-07. Described as a project page. — [repo](https://github.com/ZainZh/RESET)
- **mll-lab-nu/embodied-first-exam** — MIT, 373★, pushed 2026-12-13. — [repo](https://github.com/mll-lab-nu/embodied-first-exam)
- **EmbodiedSWE/EmbodiedSWE** — Apache-2.0, 206★, last commit 2026-10-23. — [repo](https://github.com/EmbodiedSWE/EmbodiedSWE)
- **DAGroup-PKU/PyRUA-Lean** — Apache-2.0, 437★, created 2026-09-25, pushed 2026-12-13. This is a robot-use agent harness that several community forks build on; I did not inspect its contents. — [repo](https://github.com/DAGroup-PKU/PyRUA-Lean)

#### MCP-style robot tool servers and harnesses (active in window)
- **dimensionalOS/dimos** — Apache-2.0, 4841★, last commit 2026-12-13. An "agentic operating system" with an Agent CLI and MCP, covering Unitree Go2/G1 and MuJoCo simulation. — [repo](https://github.com/dimensionalOS/dimos)
- **robotmcp/ros-mcp-server** — Apache-2.0, 1560★. Last default-branch commit 2026-09-23 (v3.1.2), although pushed_at shows 2026-12-12. Connects any MCP client to ROS/ROS 2 robots. — [repo](https://github.com/robotmcp/ros-mcp-server)
- **omnilink-tech/omnisim** — Apache-2.0, 200★, last commit 2026-11-17 (v10.1.0). Its MCP server "gives Claude Code and Cursor 46 tools"; physics is Newton/MuJoCo. — [repo](https://github.com/omnilink-tech/omnisim)
- **wise-vision/ros2_mcp** — MPL-2.0, 101★, pushed 2026-12-10 (commit feed not checked). — [repo](https://github.com/wise-vision/ros2_mcp)
- **BY571/ORAH (Open Robot Agent Harness)** — Apache-2.0, 0★, created 2026-11-27, last commit 2026-11-29. An LLM agent controls an SO-101 arm, "keeps a library of skills between runs", and is exposed over MCP. — [repo](https://github.com/BY571/ORAH)
- **xiao-yang25/robot-harness** — 71★, last commit 2026-10-29. An execution layer with MCP integration; "learning and self-improvement remain future directions". — [repo](https://github.com/xiao-yang25/robot-harness)

#### Early-stage or adjacent repos created in window (low maturity)
- **couplet-physical-ai/jane-hegemon** — Apache-2.0, 0★, last commit 2026-12-13. "Nightly self-rewriting skill libraries" on an Isaac Sim lab twin; its own table marks parts as "first drafts" and "domain stubs, no code yet". — [repo](https://github.com/couplet-physical-ai/jane-hegemon)
- **JohnHutch123/Robot-Skills** — Apache-2.0, 0★, last commit 2026-12-02. A draft "Robot Skills (RS)" packaging format with force profiles; "There is no packet compiler or robot runtime yet." — [repo](https://github.com/JohnHutch123/Robot-Skills)
- **sirwinstontea/MOTIQ** — 27★, hackathon project, last commit 2026-12-01. Stores demonstrated tasks as reusable skills via RoboDK. — [repo](https://github.com/sirwinstontea/MOTIQ)
- **arpitg1304/robotics-agent-skills** — Apache-2.0, 453★, pushed 2026-12-12. These skills help coding assistants *write robotics software* (ROS 2 and similar); they are not robot-control skills. — [repo](https://github.com/arpitg1304/robotics-agent-skills)

### Inferences
- For the team's purpose (an Agent Skills-format manipulation library to build on), the most actively maintained open candidates are:
  - **RoboSkillHub** — superset of open-robot-skills, pinning, tiers, embodiment-aware search; YAM/Isaac focus.
  - **Unitree RobotSkills** — official, real-robot, but Unitree-hardware-specific and task-level.
  - **GDM robotics plugin** — MuJoCo-centric developer workflow skills rather than manipulation primitives.
- Low star counts on most paper repos (under 60★) and single-commit releases (agentic-self-learning, RecPo) suggest they are reference code, not maintained bases.

### Gaps
- Stars for robot-agent-exploration/rax were not retrieved. GitHub search API rate limits (shared IP) stopped searches for code of SEAR, EmbodiedEvo, Kinex and OpenSauce.
- I did not inspect issue/PR activity or maintainer responsiveness for any repo. "Maintained" here means only recent commits.
- I did not verify whether the Unitree repo was public before the 2026-12-11/12 coverage. It was created 2026-10-28, and the 20 newest commits are all dated 2026-12-10 to 2026-12-12.

## Q3. graph-robots/open-robot-skills: last commit date and contents

### Takeaway
The default branch was last committed on **2026-09-13** (merge of PR #8). The only later activity is a WIP backup branch pushed 2026-11-23, so it is effectively dormant on `main` for 3 months. It contains about 30–33 Agent-Skills-format manipulation skills (counts differ by source), 8 tool bundles and 2 VLA policies. Its content lives on in VABAR (+33 skills) and RoboSkillHub, which re-packages all of it.

### Cited Findings
- **Repo facts:** created 2026-06-11, Apache-2.0, 87★, 12 forks, 6 open issues/PRs (GitHub `open_issues_count` includes PRs), not archived. API `pushed_at` is 2026-11-23. — [GitHub API](https://api.github.com/repos/graph-robots/open-robot-skills)
- **Recent `main` history:** last commit 2026-09-13, "Merge pull request #8 from graph-robots/fix/tool-sort-grasp-forward". The commits of 2026-09-10 to 2026-09-13 are "Fold …" consolidations, merging strategy variants into profiles on existing skills. — [commits](https://github.com/graph-robots/open-robot-skills/commits/main)
- **Branch activity:** newest per branch —
  - `backup/2026-11-21`: 2026-11-23, "WIP backup before machine shutdown 2026-11-21".
  - `agentic-r2s2r`: 2026-09-23.
  - `feat/sharps-disposal-v2-skills`: 2026-09-14.
  - `integrate/level-deliveries`: 2026-09-12.
  - `rigid_tasks_skills`: 2026-09-09.
  - `feat/level1-cable-promotions`: 2026-09-06.
  - `feat/promote-rss-bundles`: 2026-09-05.
  - `per-policy-skills`: 2026-06-17.

  Source: [branch commit feeds](https://github.com/graph-robots/open-robot-skills/branches)
- **Contents per README (fetched 2026-12-13):** 32 skill bundles. — [README](https://github.com/graph-robots/open-robot-skills)
  - Grasping: `grasping-direct-ik`, `grasping-linear-feature` (parallel-jaw), `grasping-short-axis` (cuRobo), `grasping-with-planner`.
  - Perception: `perceiving-deformable-linear-objects`, `perceiving-functional-features`, `perceiving-relational-correspondences`, `perceiving-objects-oneshot`.
  - Feature mating: `computing-feature-mating-poses`, `executing-feature-mating` (with "contact-controlled seating").
  - Cables: `plugging-a-cable-end`, `seating-a-cable-crossing`, `verifying-a-cable-route`.
  - Verification: `verifying-grasps`, `verifying-placement`.
  - 8 tool bundles: curobo, curve, gemini-er, geometry, grounding-dino, molmo, sam3, vlm.
  - Policies under `policies/` (pi05-libero, molmoact-libero).
- **Count discrepancy:** 2611.09030 says the library "holds 30 skills with 72 scripts" ([arXiv HTML](https://arxiv.org/html/2611.09030)). RoboSkillHub says "8 tools, 33 skills and 2 policies" ([RoboSkillHub](https://github.com/runtime-si/RoboSkillHub)). The README table has 32 rows.
- **Mechanics:**
  - Anthropic Agent Skills format, "discovered by path" (`GAP_SKILLS_PATH`).
  - "One bundle = one directory = one PR", with a unit-test skeleton.
  - `gap skills check` (format, import probe), `gap check` (runnability: GPU, env, weights).
  - A registry precedence mechanism: forks can shadow bundles, via `gap registry add`.

  Source: [README](https://github.com/graph-robots/open-robot-skills)
- **Parent project status:** graph-as-policy (the engine) was last committed 2026-11-11 ([repo](https://github.com/graph-robots/graph-as-policy)). The GaP paper had v2 on 2026-10-23 and v3 on 2026-11-04, as a CoRL 2026 Spotlight ([arXiv](https://arxiv.org/abs/2607.05369)).

### Inferences
- The team's observation is correct for `main`. Development appears to have moved to the engine (GaP), the benchmark (VABAR, whose extra skills sit in its own repo) and the self-learning pipeline. A third party (runtime-si/RoboSkillHub) now hosts the most actively updated copy.
- If the team wants the MORSL bundle format with ongoing maintenance, RoboSkillHub is the closest drop-in. It claims GaP-validator compatibility and `GAP_SKILLS_PATH` output.

### Gaps
- I did not read the 6 open issues, so I cannot say whether maintainers are responsive.
- The `backup/2026-11-21` WIP branch contents were not inspected.

## Q4. Which of these support dexterous hands or contact/tactile sensing?

### Takeaway
Dexterous-hand support in the window comes mainly from agent-grown or program-synthesis work: Demo2Skill, PyRUA-Dex, the RAX DexJoCo and HumanoidArena branches, REVEAL, and the Embodied First Exam dexterous suites. Tactile support comes from three CaP-agent papers: TouchMem, ToaSt and CaTS. ToaSt evaluates on UniVTAC and OpenViTac. None of the curated registries (open-robot-skills, RoboSkillHub, Unitree, GDM) ships tactile skills. Their manipulation skills target parallel-jaw grippers (MORSL, RoboSkillHub, GDM arms) or Unitree robots through preset motion tools (per secondary coverage).

### Cited Findings
- **Demo2Skill** (2611.39453, 2026-11-29) — [arXiv](https://arxiv.org/abs/2611.39453); [repo](https://github.com/OrangeRangeAngeNge/Demo2Skill)
  - Converts one egocentric human video into a verified MuJoCo scene, a dexterous trajectory and "callable skills". It uses Sharpa Wave hands (MuJoCo Menagerie MJCF), including bimanual tasks.
  - Verification uses MuJoCo 4 mechanism tests and penetration/replay/goal checks. It has "self-accumulating skill libraries"; the released reconstruction pipeline ships with an empty skill library.
- **PyRUA-Dex** (2611.33144, 2026-11-24) — [arXiv](https://arxiv.org/abs/2611.33144); [project](https://vme0522.github.io/PyRUA-Dex/)
  - Parallel agents explore, and a distilling agent condenses successes "into a task library and one program".
  - Results:
    - Bench2Dex score is 72.9 (SOTA at entry).
    - DexJoCo reaches 81.0% under full randomization.
    - Real tasks were run on two bimanual platforms with different hands (piano, calligraphy, open box), with 86/110 and 47/80 successes.
- **RAX** (2610.22496) — [repo](https://github.com/robot-agent-exploration/rax)
  - Simulation branches include DexJoCo (Franka + Allegro hands, MuJoCo) and HumanoidArena (Unitree G1 with Dex3 hands, Isaac Sim 6.1).
  - The released skills-lib branches (RB-Y1, FR3) use grippers.
- **REVEAL: Agentic In-Hand Manipulation for Visual Exploration** (2612.16866, 2026-12-10) — [arXiv](https://arxiv.org/abs/2612.16866)
  - The agent decides how to turn an object held in a dexterous hand. It sits above a local in-hand policy and is not a library.
- **Embodied First Exam** (2611.12177) includes dexterous manipulation suites in its 1,156 tasks. — [arXiv](https://arxiv.org/abs/2611.12177)
- **Older background, dexterous:**
  - DexAgent (2609.35318) has a dexterous Human2Sim2Robot self-evolving tool library. — [arXiv](https://arxiv.org/abs/2609.35318)
  - EmbodiedSWE (2609.27308) uses Isaac Lab with Franka, xArm7, Kinova Gen3, bimanual Franka and Unitree G1, per a secondary summary. — [alphaxiv](https://www.alphaxiv.org/abs/2609.27308)
- **Tactile, TouchMem** (2612.01109, 2026-12-01) — [arXiv](https://arxiv.org/abs/2612.01109); [repo](https://github.com/FVL-Repo/TouchMem)
  - Built on CaP-X. It encodes raw tactile readings into compact features, stores "concise contact records and reusable skills", and retrieves skills "verified against online sensor feedback".
  - Results: 86.3% and 77.5% on the 8-task TouchMem-Bench, plus 2 real tasks.
  - Code: MIT licence.
- **Tactile, ToaSt** (2612.10533, 2026-12-07) — [arXiv](https://arxiv.org/abs/2612.10533)
  - A trained tactile interpreter maps tactile images to a text-readable physical state that CaP code can branch on.
  - Results on 16 tasks on **UniVTAC and OpenViTac**: CaP success rises from 73.6% to 85.3% with GPT-6 Astra and from 78.9% to 96.7% with Claude Fable 5.2, at 15% and 31% lower cost.
  - Code: project page only ([ToaSt](https://jaewony-agilab.github.io/ToaSt/)).
- **Tactile, Code as Tactile Supervisor (CaTS)** (2611.38632, 2026-11-28) — [arXiv](https://arxiv.org/abs/2611.38632); [project](https://iairplane.github.io/tactile_agent_page/)
  - Synthesizes stage-specific tactile supervisors from one human RGB-D demonstration plus physics-grounded tactile priors, and compiles them into a local program that runs without further model calls.
  - Results: 6 real and 20 simulated tasks, with cross-sensor transfer.
- **Contact/force without tactile:**
  - GaP's real demos include "USB-C insertion (UR5 with force feedback)". — [GaP README](https://github.com/graph-robots/graph-as-policy)
  - open-robot-skills includes `executing-feature-mating` with "contact-controlled seating" and cable plug/seat skills. — [README](https://github.com/graph-robots/open-robot-skills)
  - VABAR has cable insertion and gear meshing tasks. — [arXiv](https://arxiv.org/abs/2611.06881)
  - The JohnHutch123/Robot-Skills draft spec encodes force limits ("force <= 40 N") and ForceSensing requirements. — [repo](https://github.com/JohnHutch123/Robot-Skills)
- **Fine-grained contact caveat:** Harness² argues that mm-level perception and contact control "must be trained", not written into skill libraries. — [arXiv](https://arxiv.org/abs/2611.41846)
- **Curated registries:**
  - Unitree's README table lists the skills per robot (R1-D, R1-7a, G1-D) but does not state hand type. — [repo](https://github.com/unitreerobotics/unitree_robotskills)
  - The GDM plugin targets I2RT YAM, LeRobot SO-101 and Franka FR3 arms, per its example prompts and skill names. No dexterous-hand or tactile skill is listed. — [repo](https://github.com/google-deepmind/robotics-antigravity-plugin)

### Inferences
- For a team with a dexterous hand and tactile sensing, the closest references are:
  - ToaSt, which uses the same UniVTAC/OpenViTac benchmarks;
  - TouchMem, which has an MIT code release and tactile skill memory;
  - CaTS, which turns one demonstration into tactile supervisors;
  - Demo2Skill and PyRUA-Dex, for growing a dexterous skill library.
- None of these provides a maintained, curated dexterous/tactile skill registry. A team would have to combine a registry format (RoboSkillHub / Agent Skills) with tactile-state tools of its own.

### Gaps
- I did not verify which hand models the Unitree R1-D/G1-D skills use, or whether any Unitree skill reads force or tactile data.
- I did not verify the PyRUA-Dex hand models (the abstract says "different hands") or whether its code is public (anonymous project page).
- TouchMem's sensor type and simulator were not checked.

## Q5. How do they handle library growth (self-evolving tools, verification before adding, deduplication, retrieval)?

### Takeaway
The consistent pattern in the window is *agent proposes, harness admits*. A candidate skill or revision enters the library only after a held-out or paired full-task check, and many systems also freeze the result for LLM-free deployment. Deduplication is rarely explicit. It appears as consolidation or folding (open-robot-skills "Fold" commits, Robota-RSI consolidation, ReSkill's measured reuse) or as selection among duplicates (HandoffSelect). Retrieval ranges from reading SKILL.md descriptions to embodiment-filtered search (RoboSkillHub) and sensor-verified memory retrieval (TouchMem).

### Cited Findings
- **Human-curated plus CI gates:**
  - open-robot-skills: one bundle per PR, unit tests with `FakeContext`, `gap skills check`, declared `gap.requires`, registry shadowing by precedence. — [README](https://github.com/graph-robots/open-robot-skills)
  - RoboSkillHub: `check`, pinned weights (HF commit plus digest), `skills.lock`, and tiers derived rather than declared (community, sim-verified, real-verified). Search filters by embodiment and arm count, and can take a failure description. — [README](https://github.com/runtime-si/RoboSkillHub)
  - Unitree: per-skill `safety.md` and docs/skill-conventions.md. — [repo](https://github.com/unitreerobotics/unitree_robotskills)
- **Agent-written skills with evidence:**
  - RAX skills-lib stores each skill with "preconditions, checks, failure modes and the evidence of its runs". "verified" means "at least two unattended, successful runs of the committed code". Later sessions read, compose and merge back. — [skills-lib](https://github.com/robot-agent-exploration/skills-lib)
- **Admission gates:**
  - **Skeptic:** a development-success threshold plus independent verifier reproduction; only proposals graded "sound" enter. — [arXiv](https://arxiv.org/abs/2611.33560); [repo](https://github.com/lmsdss/Skeptic)
  - **ReSkill:** "full-task evaluation and paired comparisons before adoption". — [arXiv](https://arxiv.org/abs/2611.10510)
  - **EvoTER:** the Validator keeps revisions only if complete-task success improves in fresh sessions. — [arXiv](https://arxiv.org/abs/2611.27797)
  - **R²SI:** compares candidate versions on development tasks and holds out 8 tasks. — [arXiv](https://arxiv.org/abs/2612.11024)
  - **GigaEvo:** paired parent/offspring rollouts on identical configurations. — [arXiv](https://arxiv.org/abs/2612.02290)
  - **Skill-RSI:** an exam on hidden layouts after freezing (95% success with zero aborts), "inherit-only controls" and a tamper-evident ledger. — [arXiv](https://arxiv.org/abs/2610.25114)
  - **RegHarness:** revisions stay disabled until humans enable them. — [arXiv](https://arxiv.org/abs/2611.33739)
  - **Generic statistical gate:** anytime-valid e-value admission with resubmission protection. — [arXiv](https://arxiv.org/abs/2611.40028)
- **Self-evolving tools, not just skills:**
  - DexAgent keeps "newly developed skills and verifiers" (background). — [arXiv](https://arxiv.org/abs/2609.35318)
  - Robota-RSI packages tool compositions, checks and recovery into native tools. — [arXiv](https://arxiv.org/abs/2612.13193)
  - Kinex's Code-as-Skill distills "a reusable, task-agnostic library of tools and skills". — [arXiv](https://arxiv.org/abs/2612.12448)
  - EvoTER's library "incorporate[s] new tool functionality introduced after simulation development". — [arXiv](https://arxiv.org/abs/2611.27797)
- **Deduplication and consolidation:**
  - open-robot-skills "Fold" commits merge variants into profiles of one skill. — [commits](https://github.com/graph-robots/open-robot-skills/commits/main)
  - In ReSkill, 39% of task-specific functions in later tasks reuse existing implementations, and the median revision touches 3 functions. — [arXiv](https://arxiv.org/abs/2611.10510)
  - HandoffSelect chooses among several skills serving the same purpose using world-model previews. — [arXiv](https://arxiv.org/abs/2612.05107)
- **Retrieval and portability:**
  - OpenSauce keeps platform-agnostic task skills separate from per-platform environment MCPs. — [arXiv](https://arxiv.org/abs/2612.17072)
  - Kinex uses progressive disclosure. — [arXiv](https://arxiv.org/abs/2612.12448)
  - TouchMem retrieves skills "verified against online sensor feedback". — [arXiv](https://arxiv.org/abs/2612.01109)
  - EmbodiedEvo freezes Skills/Lessons and transfers them to weaker executors. — [arXiv](https://arxiv.org/abs/2610.18867)
- **Evidence on library value:**
  - In SEAR, "a skill library helps the models in the middle most", and task-specific solutions do not transfer. — [arXiv](https://arxiv.org/abs/2610.18792)
  - In 2611.09030, weaker models compose library skills while stronger models depart from them. — [arXiv HTML](https://arxiv.org/html/2611.09030)
  - AMP1 succeeds without any skill library, using a memory store instead. — [arXiv](https://arxiv.org/abs/2611.09892)

### Inferences
- A defensible design for the team combines three pieces:
  - a curated, versioned registry layer (Agent Skills format with pinned digests and derived verification tiers, RoboSkillHub-style);
  - agent-proposed additions admitted only via a paired, held-out full-task gate (Skeptic, ReSkill or EvoTER-style) with a ledger;
  - explicit consolidation passes, because no paper in the window reports automatic deduplication beyond these consolidation and selection mechanisms.
- The same gate-plus-freeze pattern (develop with an agent, deploy frozen code with zero LLM calls) recurs in ReSkill, RESET, Skill-RSI, CaTS, Kinex Code-as-Policy and ACE-CaP-0. It matches a deployment model where the LLM is used offline only.
- **Caution:** nearly all gains are on RoboDojo, LIBERO-Pro, RoboCasa or BEHAVIOR with parallel grippers. Results for contact-rich dexterous insertion are thin; the tactile CaP papers are the exception.

### Gaps
- No in-window paper I read reports how library size, retrieval accuracy or duplicate rate scale beyond a few dozen skills. ASPIRE's repo has a `library-size-scaling` experiment directory, but I did not read its results.
- The generic Agent-Skills management papers ("When Agent Skills Go Stale", "How Agent Skills Evolve", SkillBuffBench) were identified by title only. Their findings on staleness and maintenance were not extracted.
- Security of shared robot skill libraries (e.g. "Jailbreaking Robot Coding Agents via Sequential Decomposition Attacks", 2612.08233) was identified but not reviewed.
