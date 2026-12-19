# Listed projects: Apple AMP1, Auriga, NVIDIA Astranomy, NVIDIA GB300 tray assembly + DOPER (mechanisms for systematizing LLM-agent robot skills)

Research date: 2026-12-11. Primary sources fetched: the four project pages, the arXiv abstract and HTML pages, the Auriga technical report PDF (text extracted locally), and the GitHub READMEs. "Cited Findings" lists only published facts, each with a source. "Inferences" holds interpretation for the team's "Agentic Skills to Policy" pipeline (OpenArm + O6, Isaac Lab, GR00T). Problems referenced as P1–P5:
P1 = environment/task/sensor specification is missing up front.
P2 = the agent invents methods the real robot cannot carry out.
P3 = choosing a base perception library (SAM3, FoundationPose or DOPER).
P4 = skills do not transfer; how to distill, store and select them (graph?).
P5 = sequential rather than parallel validation in Isaac Lab.

## Q1. Apple AMP1 ("On Agentic Manipulation Policies"): mechanism, new results since the 12-06 review, relevance to P1–P5

### Takeaway
AMP1 is a thin code-as-action harness. A frontier model writes Python in a persistent kernel against a sensing, perception and motion SDK. The SDK has no built-in grasp or place skills; the agent writes its own. What is new and most relevant is AMP1+ "practice memory": an agent reflects after batches of practice episodes and writes a folder of Markdown notes plus an importable Python library. Using only binary success, this took RoboDojo from 26.4% to 84.1%, cut model calls about 35%, and the memory transferred to weaker models. The authors' future work is the team's own pipeline: reuse generated code, synthesize local controllers, and distill traces into compact policies.

### Cited Findings
- **Paper.** arXiv:2611.09892. v1 6 Nov 2026; current version v4 24 Nov 2026. 13 Apple authors (Müller, Koltun et al.). Code: github.com/apple-aiml-research/ml-amp — [arXiv](https://arxiv.org/abs/2611.09892), [project](https://apple-aiml-research.github.io/ml-amp/)
- **Architecture.**
  - A generalist model controls the robot only by writing, running and checking Python over a sequence of calls.
  - The kernel persists for the episode. Each call returns stdout, tracebacks, displayed images, and the remaining control steps and time.
  - The SDK has Sensing (`observe/rgb/depth/cloud`), Perception (`objects/segment/define_object/forget_object/annotate/render`; a tracked scene model the model can correct) and Motion (`preview/check_collision/execute/move_to/gripper/home/hold`). Motion is timed TCP waypoints.
  - Context management: images enter context only when code displays them. Older images are replaced by pointers the model can reload.
  - Source: [project](https://apple-aiml-research.github.io/ml-amp/)
- **Skills are agent-written.** The base harness has no grasp or place function. In the banana example, the agent fits a box to the object's points and grasps at the point nearest the centroid, because a curved object's centroid can lie off the object — [project](https://apple-aiml-research.github.io/ml-amp/)
- **Verification.** `preview()` checks reachability, speed and joint limits. `check_collision()` checks a joint configuration. The harness executes timed waypoints or refuses them with a reason. The basic harness leaves collision checking to the model — [project](https://apple-aiml-research.github.io/ml-amp/), [arXiv HTML](https://arxiv.org/html/2611.09892v4)
- **Headline results.**
  - RoboLab-120 zero-shot: 85.6% (Gemini 4 Argon), against 49.2% for the best VLA and 42.9% for the best WAM.
  - Real world: 104/108 (96.3%) across 12 tasks × 9 trials on Franka FR3 + Robotiq 2F-85 (three robot instances). FLUX 3 Action: 49/108. π0.5: 30/108.
  - Without the error-recovery functions: 94/108.
  - Source: [arXiv](https://arxiv.org/abs/2611.09892), [arXiv HTML](https://arxiv.org/html/2611.09892v4)
- **Project-page summary.** RoboLab-120 86%; LIBERO-PRO (CaP-Gym) 95.2%; robosuite 100%; BEHAVIOR-1K 96.0%; RoboDojo 84.1% ("after practice") — [project](https://apple-aiml-research.github.io/ml-amp/)
- **Cross-model results (RoboLab-120, basic harness, 13 models).**
  - Gemini 4 Argon 85.6% (CI 83.5–87.5); Opus 5.5 82.8%; Haiku 5.5 51.6%; Opus 4.5 35.2%.
  - Best open-weight model: Qwen3.8-Flash-Next 64.9%. Lowest: Qwen3.6-35B-A3B 12.8%.
  - Reasoning effort helps Claude most: Sonnet 5.5 up to +17.2 pts, Opus 5.5 +14.6.
  - Source: [arXiv HTML](https://arxiv.org/html/2611.09892v4)
- **Sensing ablations (Opus 5.5).**
  - Full input 82.8%; no perception tools 81.9%; no depth 81.1%; RGB only 75.8%; text descriptions instead of images 36.8%.
  - Model calls rise from 34.8 to 53.5 as inputs are removed.
  - "Assistive routines" cost strong models up to 7.5 pts but give the weakest model up to +17.6 pts.
  - Source: [arXiv HTML](https://arxiv.org/html/2611.09892v4)
- **Practice memory (AMP1+), the new mechanism.**
  - After each practice round, one agent instance reflects, with its episode still in context and all rewards and transcripts visible. It writes the next memory and decides whether to stop.
  - Memory is a folder read at the start of every episode. Its format is free; in practice it is a Markdown notes file plus an importable Python library.
  - The only signal is the benchmark's binary success. There are no demonstrations or weight updates.
  - Batch size B=4 and a budget of 48 episodes (≤12 rounds). The final memory is frozen for evaluation.
  - Source: [arXiv HTML](https://arxiv.org/html/2611.09892v4)
- **Memory results.**
  - RoboDojo: zero-shot 26.4%, practiced 84.1% (leaderboard top Q0-Preview 68.9%). Continual learning over one pass of the 42 tasks: 57.6%. Failure rate 4.6× lower. About 35% fewer model calls.
  - Code-only memory 81.0% and notes-only 82.2% when the restriction applies during practice. When the restriction applies only at evaluation, they drop to 64.0% and 71.2%.
  - Batch sizes 1–8 reach 80.4–84.1%.
  - Source: [arXiv HTML](https://arxiv.org/html/2611.09892v4)
- **Memory transfers across models.**

  | Model | Own practice | With Opus 5.5's memory |
  |---|---|---|
  | Sonnet 5.5 | 47.2% | 69.5% |
  | Haiku 5.5 | 19.8% | 42.7% |
  | Qwen3.8-Flash-Next | 19.3% | 45.4% |

  Source: [arXiv HTML](https://arxiv.org/html/2611.09892v4)
- **Skill emergence, measured.**
  - Over 1,200 RoboLab episodes, a pattern counts as a skill only if it recurs in ≥5 episodes and ≥2 tasks. "Measure container before placing" appears in 66% of episodes, "align grasp with object axes" in 61%, and "long/short-axis reasoning" in 47%.
  - In RoboDojo practice, memory code libraries appear in 39/42 tasks by round 2. Later episodes call them instead of rediscovering, which roughly halves model calls. The memory also comes to hold generic grasp and place code.
  - Source: [arXiv HTML](https://arxiv.org/html/2611.09892v4)
- **Emergent strategies.** Moving occluders to find hidden objects; moving the goal instead of the object; using tools (a spoon to pull a bottle); "forklift" scooping; pushing to create a graspable overhang; diagnosing calibration from commanded vs observed motion; inferring unseen geometry from blocked motions — [arXiv HTML](https://arxiv.org/html/2611.09892v4)
- **Failure analysis.**
  - Of Gemini's 173 RoboLab failures, 121 trace to benchmark artifacts: 77 from geometry or mass that defeats a parallel-jaw grasp, 44 from flaky verifiers. Excluding the affected tasks gives 96.2% (914/950).
  - Real-world failures: collisions with the table, bin walls or the robot itself (calibration sensitivity, simplified geometry), and dropped objects.
  - Source: [arXiv HTML](https://arxiv.org/html/2611.09892v4)
- **Cost and latency (real world).** About 280 s to success: 69 s of execution and 211 s of reasoning. π0.5 takes 62 s and FLUX 44 s — [arXiv HTML](https://arxiv.org/html/2611.09892v4)
- **Stated limitations.** Slow, because the robot waits for the model. No mid-trajectory revision. Quasi-static scenes only — [arXiv HTML](https://arxiv.org/html/2611.09892v4)
- **Stated future work.** Plan the next motion during execution; reuse generated code; "synthesize fast local feedback controllers from experience"; distill into compact models; use execution traces to supervise learned policies — [arXiv HTML](https://arxiv.org/html/2611.09892v4)
- **Repo.**
  - `amp eval` covers robolab, capgym and robodojo, with configs such as `amp1_basic` and `amp1_basic_rgb_only_nocal_rdrecipe_rdnotes`. Providers: Gemini, Anthropic, or a self-hosted server.
  - The paper used H100 80GB. The only parallelism flag shown is `--gpus auto`.
  - The README does not document a memory or practice tool.
  - Source: [GitHub](https://github.com/apple-aiml-research/ml-amp)

### Inferences
- **AMP1+ memory is the closest published analogue of the team's "skill library + debrief → skill cards" idea.** Three properties matter:
  - The memory is (a) natural-language notes plus (b) importable code. Both are needed: evaluation-time restriction to either one loses 11–18 pts.
  - It is written by a reflective agent after batches, not after every episode.
  - It transfers from a strong to a weak model, which suggests the cards and library the team writes with Claude or Codex can be consumed by a cheaper or local executor.
- **AMP's recurrence criterion (≥5 episodes, ≥2 tasks) can be adopted directly** as a promotion rule from "episode-local code" to "library skill" (P4).
- **Evaluation-time restriction is a cheap way to check that a card is self-sufficient.** Re-running with only the card, or only the code, is AMP's ablation design (P4).
- **Paused simulation hides reasoning time.** AMP's simulated results pause the world during inference. Its real-world deploy spends 211 of 280 s reasoning, so it does not meet the team's 90–95% and real-time distillation targets without the future-work items (P2/P5).
- **The team's earlier repo review (internal memory note, 2026-12-06; not re-verified in this session) found these caveats:**
  - The 84.1% few-shot RoboDojo figure is best-of-5 runs per task, selected on seed 1.
  - Notes exploited "episode ends by itself = success."
  - The zero-shot harness adds human strategy notes on 4 tasks.
  - Treat 84.1% as an upper bound.

### Gaps
- Per-model cost per episode (in supplement S7) was not in the fetched text.
- The memory folder format and the reflection prompt are not documented in the README. The repo would need to be inspected to confirm whether the practice code is released.
- No dexterous-hand or force-controlled task is evaluated: all experiments use parallel-jaw grippers.

## Q2. Auriga (StellarEdge): mechanism, ablations, what it adds beyond "guards + receipts"

### Takeaway
Auriga's contribution is an execution contract around a persistent LLM session:
- Every physical request, including one generated by the agent's own program, passes one admission gateway: preview while paused, then execution of the cached plan, with per-stage, model-declared tolerances (δp, δθ), grip guards and checkpoints.
- Each request returns a receipt.
- The agent keeps an explicit task belief and premise ledger.

The technical report's ablations quantify each mechanism. Programs that act without receipts ("code as policy") drop from 30/30 to 20/30. Removing preview drops 42/50 to 36/50. Removing metric geometry tools drops 46/50 to 30/50. The harness was grown over 13 task-agnostic iterations driven by bottlenecks that recurred across tasks: a reusable method for systematizing harness and skill development.

### Cited Findings
- **Release.**
  - "Auriga Technical Report: A Task-Agnostic Agent Harness for Zero-Shot Embodied Manipulation," StellarEdge Team, 2026. Leaderboard snapshots are dated 2026-10-30/31.
  - Code: github.com/lose4578/Auriga (MIT). Runs under Codex by default, or Claude Code or OpenCode.
  - Source: [project](https://auriga.stelledge.com/), [GitHub](https://github.com/lose4578/Auriga)
- **Architecture.**
  - Cortex: a persistent model session (GPT-6 astra, high effort).
  - Task belief B: plan, an attention list of uncertainties, and a ledger of task-critical premises.
  - Capability layer: Measure, Act, Compute and Recall.
  - Admission gateway: preview, then cached execution, then stage verification.
  - Evidence record E: requests, receipts, views and measured trajectories, kept outside the context and retrievable on demand.
  - Web workbench for replay.
  - Source: [project](https://auriga.stelledge.com/)
- **Tools (README).** `task_plan` (required before the first physical move), `robot_observe`, `robot_information`, `robot_capabilities`, `robot_wait`, `robot_action` (preview/execute/inspect), `program_run/status`, `geometry_query`, `robot_contact_overlay`, `vision_compare`, `history_*`, `operation_memory`. Optional: `stereo_guide`, `depth_query`, `vision_review`, `robot_policy_step`. Schemas, units and bounds are in `auriga/runtime/tools/definitions.py` — [GitHub](https://github.com/lose4578/Auriga)
- **Gateway semantics (technical report).**
  - Each stage k has a target and a model-chosen tolerance τk=(δp, δθ). The gateway halts at the first stage whose deviation leaves τk, at a failed grasp check, or at a model-placed checkpoint.
  - The receipt lists completed stages, measured deviations, the active tolerance and the unexecuted stages, plus fresh views.
  - The harness "neither substitutes a task-specific rule nor silently changes a parameter supplied by the model."
  - Completed motion is not undone.
  - Goals reference the finger contact region rather than the wrist flange.
  - The teaser example is a grip guard "aperture ≥ 8 mm," which "paused at 0 mm < 8 mm"; the model then chose to "regrasp lower, lift straight."
  - Source: [tech report PDF](https://auriga.stelledge.com/assets/docs/Auriga-Technical-Report.pdf)
- **Lessons are rechecked.** "The model may attach short operation lessons to [records], but it rechecks each lesson against the current scene before using it." Plans, code and memory "are not transferred to subsequent evaluation cases" — [tech report PDF](https://auriga.stelledge.com/assets/docs/Auriga-Technical-Report.pdf)
- **Harness development as a process.** Thirteen task-agnostic iterations (#0–#12) raised the RoboDojo Score from 21.5 (4.0% SR) to 64.0 (57.7% SR). Major steps:
  - #2 motion preview: 26.2
  - #3 dual-arm timeline: 30.0
  - #4 refactor around verbatim task specifications: 45.5
  - #6 calibrated 3D geometry and history retrieval: 46.6
  - #7 ROI zoom: 49.9
  - #9 stage tolerances and obstacle checks: 53.4
  - #11 explicit motion control: 58.8
  - #12 VGGT-Omega depth + SAM 3.1: 64.0

  Source: [tech report PDF](https://auriga.stelledge.com/assets/docs/Auriga-Technical-Report.pdf)
- **Planning–execution gap diagnostic.** The same harness gets a privileged action that moves the object along model-chosen waypoints without the arm. On 210 RoboDojo episodes: privileged 76.2% SR, RoboProbe reference harness 22.5%, Auriga 59.2%. Auriga closes 68.3% of the gap — [tech report PDF](https://auriga.stelledge.com/assets/docs/Auriga-Technical-Report.pdf)
- **Ablations (frozen harness, 10 tasks).**

  | Mechanism | Ablated variant | Full harness |
  |---|---|---|
  | Geometry | No geometry tools 30/50 (65.3% of first grasps held); no triangulation 40/50 | 46/50 |
  | Collision | No clearance review 31/50; no divergence stop 34/50 (0.92 out-of-tolerance moves per episode) | 36/50 |
  | Preview | No preview 36/50 (4.31 unreviewed motions per episode); pause after every gripper action 37/50 (13.82 pauses per episode) | 42/50 |
  | Action targets | Wrist-flange goals 37/50 (3.42 unplannable stages per episode); one arm at a time 35/50 | 39/50 |
  | Programs | No programs 19/30 (66.0 calls); programs cannot act 19/30; code as policy, without review or receipts, 20/30 (71.8 calls) | 30/30, Score 100, 46.2 calls |

  In the code-as-policy runs, programs that hit a tolerance halt still exited with code 0, one of them after 8 more actions — [tech report PDF](https://auriga.stelledge.com/assets/docs/Auriga-Technical-Report.pdf)
- **Benchmarks.**
  - RoboDojo, 42 tasks × 50 layouts × 3 seeds = 6,300 episodes, ARX X5 dual arm in Isaac Sim: macro SR 57.7%, Score 0.640. By dimension: Memory 92.8%, Precision 38.5%, Long-Horizon 45.2%, Open 63.1%, Generalization 48.9%.
  - 0% on insert_key, store_tools_in_toolbox and store_laptop_and_headphones.
  - The GPT-6-Astra baseline scores 22.48%. Auriga's numbers come from the team's local evaluation.
  - Source: [project](https://auriga.stelledge.com/)
- **RoboCasa365 Target50: conflicting figures.**
  - The project page gives 73.2% (183/250).
  - The README gives 71.8% in the "technical-report condition," which has no step limit and gives the actor ground-truth task feedback during the episode, and 62.0% in a leaderboard-compliant development run.
  - Source: [project](https://auriga.stelledge.com/); figures differ in [GitHub](https://github.com/lose4578/Auriga)
- **Cost.** 47.5 model calls, 18.8 min and 5.63M input tokens per episode (85.4% served from the prompt cache; 0.82M uncached). PyRUA-Lean: 25.7 calls and 12.7 min — [tech report PDF](https://auriga.stelledge.com/assets/docs/Auriga-Technical-Report.pdf)
- **Taxonomy of preparation and inputs (Table 1).** Methods are classified by:
  - before evaluation: task exploration, cross-trial refinement, task code/skills;
  - available to the test agent: trial-derived memory, demo-derived artifacts, demo references.

  Auriga uses none of them; HexaShell, EmbodiedEvo and SEAR use exploration, refinement, task code/skills and trial-derived memory — [tech report PDF](https://auriga.stelledge.com/assets/docs/Auriga-Technical-Report.pdf)

### Inferences
- **Beyond the already-adopted "guards + receipts," four things are worth taking.**
  - (a) **Receipts must flow into programs, not only to the LLM.** The code-as-policy ablation is direct evidence that skill code silently ignoring tolerance stops costs a third of successes. Skills in the library should return typed receipts and fail loudly (P2, P4).
  - (b) **The planning–execution gap diagnostic.** Run the same skill with a privileged "teleport object along planned waypoints" action to separate decision errors from execution errors before iterating. This targets P1's trial-and-error loop: it tells the agent which layer to fix.
  - (c) **The "harness iteration log" method.** Add only task-agnostic tools in response to bottlenecks that recur across tasks, and measure each addition. This is a disciplined template for growing a shared skill and tool layer across pour, HDMI and packing (P4).
  - (d) **The Table 1 taxonomy** for declaring exactly what information a skill gets at test time: a realizability and leak checklist (P2).
- **Lesson re-validation is a cheap guard against stale or overfit cards (P4).** Auriga attaches "operation lessons" but requires rechecking them against the current scene.
- **Auriga is weak where the team works.** Precision 38.5% and 0% on insert_key mean contact-rich insertion (HDMI-like) is not addressed.

### Gaps
- Exact grasp-check implementation and thresholds beyond the 8 mm aperture example were not extracted. They are likely in `definitions.py` or the report appendix.
- No real-robot results for Auriga were found.

## Q3. NVIDIA SRL "Astranomy": results across policy forms and model types

### Takeaway
Astranomy is an NVIDIA SRL empirical study (CoRL 2026 LBR, 14 Oct 2026) of GPT-6 Astra used natively as a pick-and-place policy on RoboLab-120. It compares three policy forms: Direct API action chunks, Agentic (a persistent Codex session) and Orchestrated (Astra reviewing a WAM). It also compares four frontier models and VLA/WAM baselines. Agentic reached 74.8% at $36.40 and 30.9M tokens per episode. Model choice dominates: in Direct mode, Astra scores 72.7% against 25.3% for Claude Opus 5.5. Retained interaction history matters most; explicit tools, planning instructions and motion-error feedback showed no clear benefit. A video demonstration did not beat a language task description.

### Cited Findings
- **Release.** "Astranomy: An Empirical Study of GPT-6 Astra as a Native Robot Policy." Authors: Jenai Xuning Yang, Ashna Khetan, Shun Zhang (NVIDIA). CoRL 2026 LBR, 14 Oct 2026. Code at github.com/NVlabs/RoboLab (`policies/ai_native`). arXiv "coming soon" — [project](https://research.nvidia.com/labs/srl/projects/astranomy/)
- **Policy forms.**
  - Direct: API action chunks with no history. EEF, joint or B-spline targets; chunk length 3–15 or 16–32.
  - Agentic: a persistent Codex session with history and optional tools (`crop`, `calculate`, notes). Each EEF target is held for 1–5 steps.
  - Orchestrated: Astra in the Codex harness with bounded memory reviews 15-step proposals from Cosmos3-Nano-Policy (a WAM finetuned on DROID), then accepts them or intervenes.
  - Setup: simulated DROID (Franka + Robotiq 2F-85), 15 Hz, simulation paused during inference.
  - Source: [project](https://research.nvidia.com/labs/srl/projects/astranomy/)
- **RoboLab-120 (120 tasks × 5 episodes).**

  | Policy | SR | Score | Latency per call | Cost per episode |
  |---|---|---|---|---|
  | Agentic | 74.8% | 83.6 | 13.37 s | 30.9M tokens / $36.40 |
  | Orchestrated | 66.5% | 79.1 | 11.50 s (Astra) / 2.74 s (Cosmos) | 11.0M / $17.72 |
  | Direct (EEF) | 66.3% | 76.7 | 18.56 s | 160k / $1.96 |
  | Cosmos3-Nano-Policy (WAM) | 36.8% | — | — | — |
  | π0.5 (VLA) | 28.0% | — | — | — |

  The previous best on the leaderboard, Lakeside, had 51.0% — [project](https://research.nvidia.com/labs/srl/projects/astranomy/)
- **Across models (Direct policy, 30 tasks × 5 episodes).** GPT-6 Astra 72.7% (Score 82.2); GPT-6 Sol 33.3%; GPT-6 Luna 2.0%; Claude Opus 5.5 25.3% (Score 36.0). On BlockStackingSpecifiedOrder: Astra 100%, Opus 5.5 40%, Sol 0%, Luna 0% — [project](https://research.nvidia.com/labs/srl/projects/astranomy/)
- **Reasoning effort.** Medium: 72.7%, 17.06 s, $2.26. xhigh: 74.5%, 44.91 s, $4.93 — [project](https://research.nvidia.com/labs/srl/projects/astranomy/)
- **VLA/WAM latency (H200, BF16).** π0.5 46.96 ms; FLUX 3 Action 397.74 ms; Cosmos3-Nano-Policy 713.76 ms. Inference is 97.0–97.8% of Astra episode walltime — [project](https://research.nvidia.com/labs/srl/projects/astranomy/)
- **Ablations, 30-task suite.**
  - **Action space.** Direct: absolute EEF 72.7%, delta 66.0%, relative 64.7%, absolute joint 48.7%, B-spline 37.3%. Agentic: EEF 86.0% vs joint 84.0%.
  - **Geometry in the prompt (gripper + camera).** Direct: base 19.3% → +gripper 35.3% → +camera 62.7% → both 72.7%. Agentic: 83.3% → 86.0%; without geometry it needs 14.7% more control steps.
  - **Observation horizon (Direct).** Current frame 49.3%; three frames (t−14, t−7, t) 72.7%; more frames add nothing.
  - **Context history (Agentic, 23-task subset).** Full 100%; full text + recent visual 95.7%; text only 87.0%; recent text + recent visual 73.9%; visual only 56.5%.
  - **Task specification.**
    - Direct: default 72.7% vs vague 64.0%.
    - Agentic: default 86.0% vs vague 85.3%; language 90.0% vs video demonstration 87.9% (28 tasks).
    - Demonstration-conditioned episodes needed 8.8% more control steps.
  - **Tools.** Off 86.0%, on 88.0% (19.7 tool calls per episode). The authors say "it is not clear that Astra benefitted from tool use."
  - **Planning instruction.** Explicit 86.0%, none 90.0%, discouraged 81.0%.
  - **Motion-error feedback.** 85.9% with, 85.2% without.
  - **Expanded vs original interface.** 86.0% vs 80.0%, McNemar p=0.108 (not significant).
  - Source: [project](https://research.nvidia.com/labs/srl/projects/astranomy/)
- **Orchestrated failure analysis.** Astra intervened in 14.5% of steps (4,254 blocks). Reasons: grasp failure 64.4%, wrong target or plan 20.2%, placement 11.4%, transport 3.7% — [project](https://research.nvidia.com/labs/srl/projects/astranomy/)
- **Stated limitations (quoted).**
  - 5 episodes per task, so statistical significance "not established."
  - Coverage "does not cover contact-rich tasks such as insertion or assembly, extremely long-horizon mobile manipulation, or highly dynamic tasks."
  - Simulation paused during inference.
  - Served model internals are opaque.
  - Source: [project](https://research.nvidia.com/labs/srl/projects/astranomy/)
- **Conclusion (quoted).** "Delegating action proposals to a WAM did not clearly outperform Astra's native action generation. How best to combine Astra with specialized VLAs or WAMs remains an open question." Recurring failure: "converting attempted manipulation into a completed grasp, transfer, or placement" — [project](https://research.nvidia.com/labs/srl/projects/astranomy/)
- **Related reports cited by Astranomy.** Zhang et al., "An Unexpected Robot Policy: Early Evaluations of GPT-6 Astra on RoboDojo and Beyond" (2026); Su et al., "GPT 6 Astra as an Embodied Policy" (technical report); Galbot Team, "Systematically Exploring the Capabilities of GPT-6 Astra as Embodied Policies" (2026) — [project references](https://research.nvidia.com/labs/srl/projects/astranomy/)

### Inferences
- **Harness outweighs model for Claude.** Opus 5.5 scores 25.3% as a Direct action-chunk policy (Astranomy) but 82.8% inside AMP1's code-and-SDK harness on the same RoboLab-120. For a Claude- or Codex-based skill builder, the interface (code, SDK, preview, geometry) is the lever, not raw action emission. This is indirect: the protocols and task subsets differ.
- **Precise embodiment and camera geometry in the prompt is the single biggest Direct-mode factor (19.3% → 72.7%).** For P1, write a mandatory "embodiment card" (gripper/hand geometry, TCP definition, camera intrinsics and extrinsics, frames) before any sim iteration.
- **Video demonstrations did not beat a text spec for pick-and-place (87.9% vs 90.0%).** For the team's "task description + human demo video" input, the video should be used to extract explicit constraints (contacts, waypoints, object poses) rather than passed as raw in-context conditioning. This is an inference from a pick-and-place-only study; HDMI insertion and pouring may differ.
- **Astranomy does not test contact-rich insertion.** It is explicitly out of scope, so it provides no evidence for HDMI or tray-latch tasks.

### Gaps
- Results across model types are published only for the Direct form. No Agentic or Orchestrated per-model numbers were found.
- The arXiv version was not yet available. The Su et al. technical report was not fetched.

## Q4. NVIDIA GB300 tester-tray assembly blog + DOPER: what DOPER is, data recipe, accuracy, availability, comparison, and the per-sub-task model-selection pattern

### Takeaway
NVIDIA SRL and Isaac automated GB300 tester-tray assembly with a deliberately modular "right tool at the right time" stack:
- FoundationPose (multi-view, highest-confidence) for the busbar, later moved to a specialist;
- SAM3 + centerline fit for cable grasping ("almost no observed failures");
- the new specialist DOPER for small, textureless connectors where the generalist failed;
- Isaac Lab sim-to-real RL plus a real-world residual (SPARR, F/T or image) for insertion.

DOPER (arXiv 2611.32846, Nov 2026, Apache-2.0 code) is an RGB-only, object-specific detect-plus-keypoint-plus-PnP estimator. It uses a DINOv3 ConvNeXt backbone and is trained on domain-randomized renders of an approximate CAD model, then adapted with partial real labels, calibrated multi-view keypoint fits and NuRec reconstructions. It runs at 35 Hz per object model on a GB300. No millimetre- or micrometre-level accuracy figure is published in the blog or the paper.

### Cited Findings
- **Blog.** "The Machines that Make the Machines," 7 Oct 2026. NVIDIA SRL + Isaac engineering. Authors: Akinola, Degirmenci, Guo, Hadfield, Johannsmeier, Lefort, Narang, Pan, Wang — [NVIDIA blog](https://developer.nvidia.com/blog/the-machines-that-make-the-machines/)
- **Tasks.**
  - Busbar: insert a limit fixture; grasp and insert the busbar with its clamp; drive 16 screws; release the clamp; remove the fixture.
  - Multi-connector: 2 DC-SCI + 2 MCIO. For each: lift the cable, grasp the connector, insert.
  - Hardware: 2× Flexiv Rizon 4S (one positions a RealSense D405 camera); a UR10e with an OnRobot screwdriver; custom 3D-printed fingers that constrain the part; no tactile sensing.
  - Source: [NVIDIA blog](https://developer.nvidia.com/blog/the-machines-that-make-the-machines/)
- **Per-sub-task perception.**
  - Busbar: FoundationPose, multi-view, keeping the highest-confidence estimate. It was "off by 90 or 180 degrees when parts were poorly visible," and the team "transitioned to a specialist model called DOPER."
  - Cable grasp: SAM3 segments the cable in a fixed overhead region, then the robot fits a centerline and grasps its midpoint. This "produced almost no observed failures."
  - Connector grasp: DOPER, because the generalist model failed on small textureless connectors and end-to-end behavior cloning (ACT, diffusion) struggled — an "inverse bitter lesson."
  - Services: FoundationStereo (depth), FoundationPose, cuRobo.
  - Insertion: Isaac Lab model-free RL with sim-to-real, then SPARR (arXiv 2602.23253: a sim-trained state-based base policy plus a real-world image or F/T residual), because sim-to-real worked for the large connector but not the small one.
  - Source: [NVIDIA blog](https://developer.nvidia.com/blog/the-machines-that-make-the-machines/)
- **Engineering philosophy (blog).** Classical baselines first, then imitation learning, sim RL with sim-to-real, real-world RL, and VLAs "only when needed." Modularity simplified debugging and distribution across arms. Mechanical design (fingers, a lightly modified clamp) was used to remove uncertainty — [NVIDIA blog](https://developer.nvidia.com/blog/the-machines-that-make-the-machines/)
- **Control stack.**
  - Impedance controller with automatic damping design.
  - Waypoint planner plus Lissajous-curve alignment primitives.
  - TALOS (Task and Agent Lifecycle Orchestration System) on ros2_control, with real-time loops above 500 Hz. Supports FR3, Rizon 4S, UR10e and SO-101.
  - GR00T is not mentioned.
  - Source: [NVIDIA blog](https://developer.nvidia.com/blog/the-machines-that-make-the-machines/)
- **Metrics.**
  - Busbar: above 95% success (target 99.5%). Cycle 160 s against a 124 s target; screwdriving is the bottleneck. Failures: grasp errors and in-hand slip.
  - Connectors: 90–95% success (target ≥99.5%). About 40 s per cable against ≤72 s for all four. Failures: multi-arm coordination.
  - Statistics: "99.5% with one-sided 95% confidence requires zero failures over at least 598 trials."
  - No mm or µm figures.
  - Source: [NVIDIA blog](https://developer.nvidia.com/blog/the-machines-that-make-the-machines/)
- **DOPER in the blog.**
  - CAD → rendered RGB from many views → keypoints by farthest-point sampling on the convex hull, filtered by visibility and saliency.
  - A "fast, lightweight CNN" predicts boxes, masks and keypoints.
  - Real stage: NuRec 3D neural reconstruction of the part; pseudolabels on views with randomized backgrounds; low-confidence predictions corrected by projecting high-confidence ones; fine-tuning.
  - Pose from keypoints at 30 Hz or faster.
  - Planned releases: whitepaper, DOPER, TALOS, and connector-insertion reference workflows.
  - Source: [NVIDIA blog](https://developer.nvidia.com/blog/the-machines-that-make-the-machines/)
- **DOPER paper.** arXiv:2611.32846, v1 24 Nov 2026, v2 25 Nov 2026 (35 pages). Hadfield, Degirmenci, Tremblay (NVIDIA). Code github.com/NVlabs/DOPER; project nvlabs.github.io/DOPER — [arXiv](https://arxiv.org/abs/2611.32846)
- **Architecture (paper and project page).**
  - "Following the correspondence-based formulation of DOPE," it predicts image locations of known object points and recovers pose with PnP.
  - Backbone: a DINOv3-pretrained ConvNeXt (Small by default), shared between a full-image CenterNet-style detection branch (centers, box sizes, offsets, foreground mask, stride 4) and an object-crop keypoint-heatmap branch.
  - Defaults: 640×640 detection, 512×512 crops, 64 fixed keypoints. There is also a quantized-orientation head.
  - Optional heatmap refinement: a bounded non-linear optimization of the summed negative log-probability of the projected CAD keypoints, summed over views in multi-view mode. It needs no depth or learned refiner.
  - Optional depth-based translation correction.
  - Source: [arXiv HTML](https://arxiv.org/html/2611.32846v2), [project](https://nvlabs.github.io/DOPER/)
- **Training recipe (paper).**
  - Synthetic: domain-randomized Blender/BlenderProc renders of an approximate CAD model with exact keypoint labels. Examples: 12,500 BlenderProc renders per object in the CAD study; 10,000 extra Blender renders for SPEED+. Isaac Sim and Replicator are not named.
  - Adaptation: each batch mixes 12 synthetic and 4 real images (T-LESS: 10 + 6). Real labels are boxes, masks (a prompted general-purpose segmenter) and coarse orientations. Calibrated multi-view fits add keypoint targets with reprojection and correspondence thresholds; cross-view association uses a ≤6 px median reprojection error.
  - The teacher's projected keypoints are deliberately excluded from real labels: "low reprojection error can conceal an incorrect symmetric pose."
  - Synthetic rehearsal is kept in every round, and generated labels are reviewed.
  - NuRec composites replacing half of the synthetic images improve AR by +23.6 (texture removed) and +16.3 (20% of geometry removed) on 19 HANDAL objects.
  - Source: [arXiv HTML](https://arxiv.org/html/2611.32846v2), [project](https://nvlabs.github.io/DOPER/)
- **Accuracy (BOP-style AP; Table 1, RGB).**
  - DOPER base: HANDAL 76.1, HOPEv2 63.0, HOT3D 55.2, T-LESS 74.7.
  - Base + multi-view + heatmap: HOPEv2 71.7, HOT3D 57.3, T-LESS 83.3.
  - Project page: HANDAL 81.4 AP (single-view RGB); T-LESS 87.7 AP (four-view RGB).
  - With depth correction, HOPEv2 rises from 62.9 to 75.8.
  - SHIRT: 0.576° rotation error.
  - SPEED+: Lightbox and Sunlamp scores improve from 0.2013 and 0.2018 to 0.12273 and 0.10342 with the extra 10k renders, then improve further through adaptation generations. Gross failures fall from 461 to 14 and from 153 to 2.
  - Source: [arXiv HTML](https://arxiv.org/html/2611.32846v2), [project](https://nvlabs.github.io/DOPER/)
- **Comparison with FoundationPose (same table).** The BOP "SAM-FP" pipeline (SAM3 + FoundationPose, RGB-D) scores 66.8 AP on HOPEv2 at 477.73 s per image for all objects. DOPER base + MV + heatmap (RGB) scores 71.7 at 3.16 s. HccePose(BF), an RGB seen-object method, scores 33.2 / 41.4 / 32.9 / 87.3 on HANDAL / HOPEv2 / HOT3D / T-LESS — [arXiv HTML](https://arxiv.org/html/2611.32846v2)
- **Speed.** 35 Hz per object model on one GB300; 28.6 ms single-view latency with TF32 — [arXiv](https://arxiv.org/abs/2611.32846), [project](https://nvlabs.github.io/DOPER/)
- **Availability.** Code under Apache-2.0. Requires Python 3.11+, uv and Blender ≥4.2. The DINOv3 backbone is under Meta's DINOv3 License. Release of trained weights is not stated — [project](https://nvlabs.github.io/DOPER/)

### Inferences
- **DOPER vs DOPE.** DOPE (2018, [arXiv 1809.10790](https://arxiv.org/abs/1809.10790)) introduced keypoint belief maps + PnP trained purely on synthetic domain-randomized and photorealistic data. Its details are background knowledge and were not re-fetched in this session. DOPER keeps the keypoint + PnP formulation and adds:
  - a modern DINOv3 backbone shared with detection and masks;
  - automatic keypoint selection;
  - real-data test-time adaptation with multi-view geometry and NuRec, plus heatmap refinement.

  The key addition for industrial parts is the ability to start from an imperfect CAD model and improve with real observations.
- **DOPER vs FoundationPose.** FoundationPose is a generalist, novel-object, RGB-D render-and-compare estimator. It needs no per-object training but showed 90°/180° symmetry flips on poorly visible parts and failed on small textureless connectors. DOPER is per-object trained, RGB-only, real-time, and improvable with on-site data. The team's choice rule could be:
  - FoundationPose or SAM3 as a zero-training first baseline;
  - DOPER when the part is small, textureless or near-symmetric, when RGB-only real-time tracking is needed, or when repeated industrial parts justify per-object training (P3).
- **No sub-millimetre or micrometre claim is published.** The premise of "mm/µm-level localization" should not be repeated. Fine alignment came from contact (Lissajous primitives, impedance control, F/T residual), not from vision alone. This matches the team's HDMI finding that vision gets close and contact or force closes the last millimetres.
- **Transferable pattern for P3.** Decompose by sub-task; use the simplest reliable model (SAM3 + geometry for deformable cables); escalate to a specialist only on observed failure modes; let mechanics (fingers, fixtures) remove uncertainty; size validation statistically (598 zero-failure trials for a 99.5% claim). This also argues for P5: that trial count requires massively parallel sim validation rather than sequential episodes.
- **For Isaac Lab and Replicator users.** DOPER's public recipe uses Blender, but nothing in the method is Blender-specific. Generating its synthetic data with Isaac Sim Replicator is an implementation choice the team would need to validate.

### Gaps
- No connector-specific (GB300 MCIO or DC-SCI) DOPER accuracy numbers appear in the paper or blog. The paper evaluates public BOP sets and SPEED+/SHIRT.
- ADD(-S) and mm errors are not reported in the text extracted.
- Neither TALOS, the whitepaper nor the reference workflows had been released as of the sources fetched.
- No GTC talk was found.

## Q5. Papers behind each project and 2025–2026 follow-ups

### Takeaway
All four have primary sources dated Oct–Nov 2026. Two follow-ups directly address skill reuse and distillation:
- He et al. (Sep 2026): body knowledge plus experience reuse cut time-to-success 50–69%, and an emergent visual-feedback skill was refactored into a reusable program.
- ZAP (Oct 2026): a small VLM trained only in simulation on primitive tasks matches GPT-6 Astra (96.7% real world; 74.0% vs 72.2% on bimanual RoboLab-120) at 3× the speed and 17× lower cost.

### Cited Findings
- **AMP1.** arXiv:2611.09892 (v4, 24 Nov 2026) — [arXiv](https://arxiv.org/abs/2611.09892)
- **Auriga.** Technical report PDF + MIT code. No arXiv ID found — [PDF](https://auriga.stelledge.com/assets/docs/Auriga-Technical-Report.pdf), [GitHub](https://github.com/lose4578/Auriga)
- **Astranomy.** CoRL 2026 LBR, 14 Oct 2026. arXiv "coming soon" — [project](https://research.nvidia.com/labs/srl/projects/astranomy/)
- **DOPER.** arXiv:2611.32846 (25 Nov 2026) — [arXiv](https://arxiv.org/abs/2611.32846). SPARR (insertion residual): arXiv 2602.23253, cited in [NVIDIA blog](https://developer.nvidia.com/blog/the-machines-that-make-the-machines/)
- **He et al., "Robot Manipulation with GPT-6-Astra: Body Knowledge, Experience Reuse, Emergent Skills, and Sim2Real Transfer"** (arXiv 2609.31770, 24 Sep 2026; XLeRobot elevator-button task).
  - Body knowledge: complete robot geometry + camera info cuts mean time −57.4%; images with synchronized action and state records −68.6%.
  - Experience recorded at the original start, reused from new starts displaced 10–100 cm: −58 to −63%.
  - A spontaneously generated visual-feedback program, refactored by researchers: −29 to −31%.
  - Sim-to-real on 12 real trials: simulation XML assets −53.0%; simulation experience −49.9%.
  - Code: github.com/hesd10/astra-robot-sim2real.
  - Source: [arXiv](https://arxiv.org/abs/2609.31770)
- **Pikus et al., "Pretraining Knows What, Simulation Teaches How: Compositional Generalization for Agentic Robotics"** (arXiv 2610.35817, v3 3 Nov 2026).
  - Splits capability into semantic reasoning (small open VLMs already have it) and motion control (they lack it).
  - ZAP (Zero-real Agent Policy) trains only in simulation on simple primitive tasks, using the model's own successes, with no frontier teacher and no real data.
  - Results: 96.7% real-world success, matching GPT-6 Astra at 3× the speed and 17× lower cost; bimanual RoboLab-120 74.0% vs 72.2%.
  - Source: [arXiv](https://arxiv.org/abs/2610.35817)
- **Other 2026 follow-ups found by search, abstracts not verified.**
  - "Fewer Tokens, Better Action: GPT-6 Astra Robot Agents with 14% Higher Success Rate but 65% Fewer Tokens" (PyRUA-Lean; numbers from the title only) — [arXiv 2610.01939](https://arxiv.org/pdf/2610.01939)
  - "Has GPT-6-Astra Achieved Embodied Intelligence?" — [arXiv 2610.22471](https://arxiv.org/pdf/2610.22471)
  - "Large Multimodal Models for Direct Robot Control: GPT-6 as a Beginning" — [arXiv 2610.28259](https://arxiv.org/pdf/2610.28259)
- **Search found no December 2026 follow-up** to AMP1 (no skill-library or harness update) — [search aggregator](https://www.opentrain.ai/papers/on-agentic-manipulation-policies--arxiv-2611.09892/)
- **Not re-verified in this session (team's internal memory note, 2026-12-07).**
  - Fast-RUA (RobotEra; Qwen3.8-27B SFT on GPT-6-Astra traces + GRPO; RoboLab held-out 50.8%; real FR3 35/50).
  - UCSD "making-rua-fast" (pipelining plus until/on/then motion conditions with 250 Hz guards).
  - ORA (open harness; Qwen3.8-27B goes from 5.4% to 52.5% on RoboLab from the harness alone).
  - No source URL was confirmed this session; one web search did not find "Fast-RUA" by name.

### Inferences
- **ZAP plus AMP's future-work list point to one trend:** frontier-agent harnesses as data and skill generators, then distillation into small fast policies. This matches the team's "agentic skill → generated demos → VLA" route.
- **ZAP's semantic/motion split is a candidate axis for P4's skill graph.** Nodes would be semantic decisions (which object, which slot) composed with motion primitives (approach, grasp, insert, pour) that are trained or tuned in simulation.

### Gaps
- Full texts of 2610.01939, 2610.22471, 2610.28259 and the Guava distillation paper (arXiv 2606.18363, seen only as a citation) were not read.
- ZAP's primitive set and composition mechanism were not available from the abstract.

## Q6. Mapping to the team's problems (P1–P5): what each project informs and what is directly adoptable

### Takeaway
None of the four projects ships an explicit skill graph or a cross-task skill-selection algorithm. What is directly adoptable:
- **P1:** a mandatory embodiment/geometry/sensor spec, backed by the largest measured effects in Astranomy and He et al.
- **P2:** Auriga's single admission gateway with typed receipts that also bind agent-written programs, plus its planning–execution gap diagnostic.
- **P3:** NVIDIA's per-sub-task escalation (SAM3/geometry → generalist pose → specialist DOPER → contact or residual policy).
- **P4:** AMP1+'s reflect-after-batch memory (notes + importable code), with a recurrence-based promotion rule, evaluation-time restriction tests and cross-model transfer.

P5 is essentially unaddressed: these LLM-in-loop works are bottlenecked by inference, not by the number of environments.

### Cited Findings
- **P1, specification up front.**
  - Geometry prompt, Direct: 19.3% → 72.7%. Agentic: without geometry, 14.7% more control steps — [Astranomy](https://research.nvidia.com/labs/srl/projects/astranomy/)
  - Robot geometry + camera info: −57.4% completion time — [He et al.](https://arxiv.org/abs/2609.31770)
  - Auriga's #4 refactor around verbatim task specifications was its largest single jump (30.0 → 45.5 Score). It requires `task_plan` before the first motion — [Auriga PDF](https://auriga.stelledge.com/assets/docs/Auriga-Technical-Report.pdf), [GitHub](https://github.com/lose4578/Auriga)
  - AMP's system prompt covers the robot, the SDK reference and the episode rules — [AMP project](https://apple-aiml-research.github.io/ml-amp/)
- **P2, realizability.**
  - In Auriga, all physical requests, including program-generated ones, go through one gateway with reachability, clearance and tolerance checks. Code-as-policy without receipts: 20/30 vs 30/30 — [Auriga PDF](https://auriga.stelledge.com/assets/docs/Auriga-Technical-Report.pdf)
  - AMP's `preview()` refuses unreachable or too-fast motions — [AMP project](https://apple-aiml-research.github.io/ml-amp/)
  - Both AMP and Astranomy pause simulation during inference. Astranomy flags this as untested for real-time response — [Astranomy](https://research.nvidia.com/labs/srl/projects/astranomy/)
- **P3, base library.**
  - GB300: FoundationPose had 90°/180° flips; SAM3 + centerline had "almost no observed failures"; DOPER was used for connectors — [NVIDIA blog](https://developer.nvidia.com/blog/the-machines-that-make-the-machines/)
  - DOPER (RGB) 71.7 AP vs SAM3 + FoundationPose (RGB-D) 66.8 on HOPEv2, at about 150× lower time per image (3.16 s vs 477.73 s) — [DOPER](https://arxiv.org/html/2611.32846v2)
  - Auriga's #12 VGGT-Omega + SAM 3.1 added +5.2 Score — [Auriga PDF](https://auriga.stelledge.com/assets/docs/Auriga-Technical-Report.pdf)
  - In AMP, removing perception tools cost only 0.9 pts for Opus 5.5 — [AMP HTML](https://arxiv.org/html/2611.09892v4)
- **P4, skill transfer.**
  - AMP1+ memory: notes + Python library; reflection after B=4 batches; 26.4% → 84.1%; code libraries in 39/42 tasks by round 2; about half the model calls; transfers to weaker models (Haiku 19.8% → 42.7%) — [AMP HTML](https://arxiv.org/html/2611.09892v4)
  - Auriga's lessons are rechecked against the current scene before use — [Auriga PDF](https://auriga.stelledge.com/assets/docs/Auriga-Technical-Report.pdf)
  - Experience reuse from displaced starts: −58 to −63% time — [He et al.](https://arxiv.org/abs/2609.31770)
- **P5, parallel validation.**
  - Astranomy: Astra inference is 97% of walltime — [Astranomy](https://research.nvidia.com/labs/srl/projects/astranomy/)
  - AMP exposes only `--gpus auto` — [AMP GitHub](https://github.com/apple-aiml-research/ml-amp)
  - NVIDIA: 598 zero-failure trials are needed for a 99.5% claim at one-sided 95% confidence — [NVIDIA blog](https://developer.nvidia.com/blog/the-machines-that-make-the-machines/)

### Inferences
Concrete adoptables, ranked by evidence strength relative to cost:

1. **Embodiment & sensor card (P1).** Make it a required artifact before any sim run: O6 hand and OpenArm geometry, TCP and finger contact frames, camera intrinsics and extrinsics, which sensors exist on the real robot (no ground-truth pose), control rates, force limits. Evidence: Astranomy +53 pts in Direct mode; He et al. −57%; Auriga's spec refactor.
2. **Receipts that bind skill code (P2/P4).** Every motion call in a skill returns a typed receipt (completed and unexecuted stages, deviation, guard trips), and the skill must branch on it. A skill that ignores a guard trip fails lint. Evidence: Auriga 20/30 vs 30/30.
3. **Planning–execution gap diagnostic (P1).** Before tuning a failing skill, run it with a privileged "move object along planned path" action. If that also fails, the plan or perception is wrong; if not, the execution layer is. This cuts blind trial-and-error.
4. **AMP1+-style practice memory as the skill-library writer (P4).**
   - Reflect after batches of K parallel episodes.
   - Write `notes.md` (card) + `lib.py` (code).
   - Promote a pattern to the shared library only if it recurs in ≥5 episodes and ≥2 tasks.
   - Test self-sufficiency by evaluating with card-only and code-only.
   - Test portability by letting a cheaper model consume the library.
5. **Per-sub-task perception escalation (P3).** Default to SAM3 + geometric fitting for deformables and simple parts, FoundationPose for zero-training 6D, and DOPER for small, textureless, symmetric or repeated industrial parts when real multi-view data can be captured. Always hand off the final millimetres to contact or force (residual or impedance), not vision.
6. **Video demos (P1).** Do not feed demo video as raw conditioning: Astranomy found no gain over text. Extract explicit constraints from it instead (this is an inference).
7. **Skill graph (P4).** No reference implements one. ZAP's semantic/motion split and Auriga's capability groups (Measure/Act/Compute/Recall) are the closest published structures for typing graph nodes.

### Gaps
- No project addresses dexterous multi-finger hands, tactile sensing or contact-rich insertion with an LLM in the loop. Astranomy excludes these explicitly; Auriga scores 0% on insert_key.
- No project describes batched multi-environment LLM-agent validation in Isaac Lab, so P5 needs separate research (Isaac Lab vectorized environments with a scripted, non-LLM skill executor).
- There is no published evidence on skill selection or retrieval across tasks beyond AMP's per-task memory folders.
