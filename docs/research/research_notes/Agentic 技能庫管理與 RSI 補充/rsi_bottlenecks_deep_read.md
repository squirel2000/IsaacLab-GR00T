# Deep read: "What bottlenecks Robot RSI? A Controlled Study of Models, Skills, Feedback, and Curriculum in Agentic Robotics" (arXiv 2611.09030v1)

Scope and method. I read the full arXiv HTML v1 (main text and Appendices A–J, downloaded and converted to text locally) and the project page. The project page embeds its figure data as JSON blocks (`models.json`, `edit_outcomes.json`, `composition.json`, `skill_reach.json`, `f3_case.json`, `f4_case.json`, `f5_case.json`, `structure.json`, `curriculum.json`, `sankey.json`, `code_configs.json`, `rounds_th.json`). I parsed these blocks; they hold the numbers behind Figures 4, 5, 6 and 11 that the paper shows only as images. I also read the released repo README and the HF trace-dataset card.

Conventions. Quotes are verbatim. Where the HTML-to-text conversion dropped a space at a link boundary (e.g., "Table1shows"), I restored it. Text under "Inferences" is my interpretation, not the paper's. Model names (Opus 5, Fable 5.1, GPT-6 Astra, …) are as the paper uses them.

Main sources:
- Paper: https://arxiv.org/html/2611.09030v1. Anchors used below: §3 `#S3`, §4 `#S4`, §5.1 `#S5.SS1`, §5.2 `#S5.SS2`, §5.3 `#S5.SS3`, §5.4 `#S5.SS4`, §6 `#S6`, Appendices `#A1`…`#A10`.
- Project page: https://graph-robots.github.io/agentic-self-learning/
- Repo: https://github.com/graph-robots/agentic-self-learning
- Traces: https://huggingface.co/datasets/keplerccc/agentic-robotics-coding-traces

---

## Q1. All findings (Finding 1–6): verbatim headlines, key numbers, and the setup behind each

### Takeaway
The paper states six numbered findings:
1. Model: repair, not generation, separates models.
2. Skills: expert skills are a boundary for weak models and a scaffold for strong ones.
3. Temporal feedback: per-skill reports beat per-motion and per-episode reports.
4. Spatial feedback: object-relative and part-annotated geometry beats world-frame state.
5. Physical reasoning: collision-aware motion planning is a bottleneck.
6. Curriculum: privileged-first can accelerate or constrain learning.

Findings 1–5 use the five VABAR Level-1 tasks with 10 held-out instances each, scored per object. Finding 6 uses 4 MimicGen D1 tasks plus 3 VABAR tasks, two of them at Level 2.

Two study designs differ in important ways:
- **Model table (Table 1).** Ten agent settings, the full library including expert skills, 3 iterations. Reported as "@k = best held-out within k rounds".
- **Feedback studies (Tables 2/3).** Opus 5 xhigh, no expert skills, 6 iterations. Reported as held-out success of the validation-selected "kept iterate".

### Cited Findings

**Common setup (all VABAR studies)**
- Scale, verbatim: "a controlled simulation study spanning nine manipulation tasks, 631 different experiment configurations, and 28K coding agent rollouts, systematically varying model capability, skill priors, feedback structure, and curriculum" — [arXiv abstract](https://arxiv.org/html/2611.09030v1)
- Loop definition: the agent edits "conditioned on the report and on its edit history π_{k+1}=A(π_k, f_k, {(π_j,f_j)}_{j<k}) … Success is reported on a held-out set of instances for the initial policy π0 (zero-shot, k=0) and for the iterate with the best validation score" — [arXiv §3](https://arxiv.org/html/2611.09030v1#S3)
- Splits: "The agent reads feedback from the training episodes only; validation decides when a run stops and which iterate is kept; held-out success is only reported (Appendix C.1): Table 1's @k is the best held-out reading within k rounds, and the other tables read the zero-shot program and the kept iterate." Each task has 4 training, 5 validation and 10 held-out documents — [arXiv A.3](https://arxiv.org/html/2611.09030v1#A1.SS3)
- Per iteration: "every iteration then runs one unscored preflight episode on the first training instance, the four training episodes and, when scheduled, the held-out batch, and builds the feedback report from the training episodes alone … The five validation episodes run after the report is written" — [arXiv C.1](https://arxiv.org/html/2611.09030v1#A3.SS1)
- Fresh session each iteration: "The session keeps no conversation from earlier sessions, but its report summarizes every earlier iterate (training result, edit, behavior and the previous session's own account, Appendix E) and `history/` holds the exact diffs." — [arXiv C.1](https://arxiv.org/html/2611.09030v1#A3.SS1)
- Schedule (Table 11):
  - Table 1 (models): 3 iterations (k=0,1,2); held-out scored every iteration; reported as "@k: best held-out success within k rounds".
  - Feedback and skill-library studies: 6 iterations (k=0…5); held-out "10 instances at k=0 and on the kept iterate".
  - Kept iterate: "first iterate with the highest validation success".
  - Source: [arXiv C.2 / Table 11](https://arxiv.org/html/2611.09030v1#A3.SS2)
- Defaults: "We use Opus 5 xhigh as default for the feedback and skill-library studies." "We run each of the ten agent settings on the five tasks with five independent runs per task with two rounds of feedback." — [arXiv §4](https://arxiv.org/html/2611.09030v1#S4)
- Scoring is per object. Syringe Packing has 2 trials per episode and Cable Routing 3 (peg 1, peg 2, port); the other tasks have 1 — [arXiv A.1 / Table 5](https://arxiv.org/html/2611.09030v1#A1.T5)
- Robots:
  - Tool Hanging and USB-C: "bimanual I2RT YAM; prompted with one arm".
  - Syringe Packing: "Franka Panda".
  - Gear Meshing: "Franka Panda with Robotiq 2F-85".
  - Cable Routing: YAM "prompted with both arms".
  - Source: [arXiv Table 5](https://arxiv.org/html/2611.09030v1#A1.T5)
  - My reading, not a paper statement: the reports speak of "jaws closed" and "aperture", and no multi-finger hand appears anywhere in the study. The grippers appear to be parallel-jaw.

**Finding 1 — Model**
- Verbatim: "Finding 1. Differences in model capability are less apparent at policy initialization but become pronounced during self-learning. Models with similar zero-shot performance can diverge substantially after receiving the same execution feedback, suggesting that policy generation and policy repair are distinct capabilities." — [arXiv §5.1](https://arxiv.org/html/2611.09030v1#S5.SS1)
- Page headline: "Models look alike when they write the first policy. They separate when they repair it." — [project page](https://graph-robots.github.io/agentic-self-learning/)
- Setup: "Each agent is given the shared general skill library, and the task-specific expert skills provided with VABAR … Each agent generates a zero-shot policy (@0) and then revises its code from execution feedback for two rounds (@1 and @2)." Models: Claude Opus 5, Claude Opus 5.5, Claude Sonnet 5, Claude Fable 5.1, GPT-6 Astra, GPT-6 Sol, DeepSeek V4, Kimi K3, with Opus 5 at xhigh/high/low, giving 10 settings — [arXiv §5.1](https://arxiv.org/html/2611.09030v1#S5.SS1)
- Table 1: held-out per-object success (%), @0/@1/@2 — [arXiv Table 1](https://arxiv.org/html/2611.09030v1#S5.T1); also [project page data `models.json`](https://graph-robots.github.io/agentic-self-learning/)

| Setting | Overall | Tool Hanging | Syringe Packing | Gear Meshing | USB-C | Cable Routing |
|---|---|---|---|---|---|---|
| Human (expert-written policy) | 82 | 87 | 90 | 100 | 87 | 47 |
| Opus 5, xhigh | 45/64/74 | 22/62/60 | 28/38/35 | 100/100/100 | 0/50/100 | 73/72/73 |
| Opus 5, high | 41/62/81 | 25/72/97 | 40/30/45 | 67/100/100 | 0/33/87 | 75/76/76 |
| Opus 5, low | 57/67/74 | 0/30/57 | 51/50/60 | 100/100/100 | 60/80/80 | 73/76/76 |
| DeepSeek V4 | 38/43/44 | 0/0/0 | 20/29/30 | 100/100/100 | 0/10/12 | 70/77/77 |
| Sonnet 5 | 45/46/46 | 0/0/0 | 32/34/34 | 100/100/100 | 25/25/25 | 67/72/72 |
| Kimi K3 | 39/43/46 | 0/0/2 | 30/47/55 | 97/97/97 | 0/0/0 | 69/71/73 |
| Fable 5.1 | 44/57/64 | 24/32/32 | 49/49/56 | 67/100/100 | 0/25/50 | 79/79/79 |
| GPT-6 Astra | 43/47/48 | 0/0/0 | 20/25/30 | 100/100/100 | 15/30/30 | 80/80/80 |
| Opus 5.5 | 67/74/77 | 25/40/55 | 46/50/50 | 100/100/100 | 85/100/100 | 79/79/79 |
| GPT-6 Sol | 33/41/53 | 0/0/0 | 30/30/30 | 50/50/50 | 0/40/100 | 83/83/83 |

- Headline numbers, verbatim: "Opus 5 xhigh, Fable 5.1, GPT-6 Astra, and Sonnet 5 start at 43–45% overall success, yet after two rounds Opus 5 xhigh and Fable 5.1 improve to 74% and 64%, respectively, while GPT-6 Astra and Sonnet 5 remain at 48% and 46% … Opus 5.5 is strong at both stages, increasing from 67% zero-shot to 77% after feedback." — [arXiv §5.1](https://arxiv.org/html/2611.09030v1#S5.SS1)
- Run-to-run variation is large on Tool Hanging, e.g., "Opus 5, high … 25 ± 43 | 72 ± 42 | 97 ± 4" and "Fable 5.1 … 24 ± 43 | 32 ± 39 | 32 ± 39" — [arXiv Table 25](https://arxiv.org/html/2611.09030v1#A9.T25)
- Edit outcomes (Figure 4: "Outcomes of edits targeting a reported failing skill"), from the page's embedded `edit_outcomes.json`. Each edit is classified as fixed and success rose / fixed with no gain / same failure / moved to a different failure — [project page](https://graph-robots.github.io/agentic-self-learning/)

| Model | edits n | fixed + success rose | fixed, no gain | same failure | different failure |
|---|---|---|---|---|---|
| DeepSeek V4 | 26 | 0 | 4 | 9 | 13 |
| Sonnet 5 | 19 | 0 | 2 | 9 | 8 |
| Kimi K3 | 24 | 2 | 8 | 8 | 6 |
| Opus 5 | 17 | 4 | 3 | 4 | 6 |
| Fable 5.1 | 16 | 5 | 2 | 5 | 4 |
| GPT-6 Astra | 12 | 0 | 0 | 5 | 7 |
| Opus 5.5 | 10 | 2 | 2 | 2 | 4 |

  - The page's wording: "Some of Opus 5's and Fable 5.1's edits fixed the failure and raised success; none of Sonnet 5's or GPT-6 Astra's did." — [project page](https://graph-robots.github.io/agentic-self-learning/)
- Reasoning budget is not the lever:
  - "The 32k and 4k budgets yield indistinguishable sessions … We therefore read the three Opus 5 rows as three samples of one model, not a sweep of reasoning effort."
  - "all three reach 74–81% at @2, far above the 44–48% at which DeepSeek V4, Sonnet 5, Kimi K3 and GPT-6 Astra end."
  - Source: [arXiv G.3](https://arxiv.org/html/2611.09030v1#A7.SS3)
- Turns and thinking do not track repair:
  - "Across the ten settings, the gain's rank correlation with median turns (ρ=0.37; 0.35 over the eight Claude Code settings alone), minutes (ρ=−0.22) and thinking per feedback round (ρ=0.09) is weak; edit size tracks it (ρ=0.69)."
  - "Repair is thus not bought with more turns or thinking (Finding 1), and the models that repair little adjust their programs only slightly (Finding 2)."
  - Source: [arXiv G.4](https://arxiv.org/html/2611.09030v1#A7.SS4)
- Repair failure at its sharpest: "on Tool Hanging no run of DeepSeek V4, Kimi K3 or either GPT-6 setting ever validates, nor any Kimi K3 run on USB-C Insertion, the repair failure of Finding 1 at its sharpest." — [arXiv F.3](https://arxiv.org/html/2611.09030v1#A6.SS3)

**Finding 2 — Skills (detail in Q2)**
- Verbatim: "Finding 2. Expert skills are a boundary for weaker models but a scaffold for stronger ones. Weaker models largely compose behaviors already represented in the skill library, while stronger models selectively reuse and depart from human-provided skills to create new task-specific approaches." — [arXiv §5.2](https://arxiv.org/html/2611.09030v1#S5.SS2)

**Finding 3 — Feedback over time (detail in Q3)**
- Verbatim: "Finding 3. Feedback can be more useful when reported at the level of semantically meaningful policy skills, not simply at the finest temporal resolution. In multi-stage manipulation, the observed failure can occur well after the decision that caused it. Skill-level feedback exposes the intermediate outcomes of meaningful policy decisions and improves failure attribution, while finer motion-level feedback misses non-motion decisions such as perception." Page headline: "Report what each skill did, not every motion." Overall held-out: per episode 25%, per motion 36%, per skill 52%, initial policy 3% — [arXiv §5.3](https://arxiv.org/html/2611.09030v1#S5.SS3); [project page](https://graph-robots.github.io/agentic-self-learning/)

**Finding 4 — Feedback in space (detail in Q4)**
- Verbatim: "Finding 4. Recovering task-relevant spatial and geometric relationships from raw state information remains a bottleneck for agentic robotics. Although world-frame and object-frame feedback describe the same underlying scene, agents perform substantially better when object-relative geometry and functional spatial relationships are explicitly available, rather than requiring them to derive them." Page headline: "Agents use object-relative geometry when it is written out, not when they must derive it." Overall: outcome only 19%, world frame 30%, object frames 40%, + part annotations 52% — [arXiv §5.3](https://arxiv.org/html/2611.09030v1#S5.SS3.SSS0.Px1); [project page](https://graph-robots.github.io/agentic-self-learning/)

**Finding 5 — Physical reasoning (detail in Q6)**
- Verbatim: "Finding 5. Reasoning over collision geometry and spatial relationships remains a key bottleneck for agentic robot motion planning. Agents can recognize local geometric errors, but struggle to integrate object pose, held-object geometry, obstacles, and clearance into a coherent collision-aware motion plan." Page headline: "Agents spot geometric errors but rarely plan motion around collision geometry." — [arXiv §5.3](https://arxiv.org/html/2611.09030v1#S5.SS3.SSS0.Px2); [project page](https://graph-robots.github.io/agentic-self-learning/)

**Finding 6 — Curriculum (detail in Q5)**
- Verbatim: "Finding 6. Privileged-to-perception curriculum learning can either accelerate or constrain subsequent perception-based learning. Privileged agents learn policies that rely on exact state, usually with less verification and recovery, and often retain this structure after transfer. This helps when the learned manipulation strategy remains valid, allowing perception learning to focus on perception errors, but hurts when the policy depends on state precision unavailable under perception or lacks mechanisms for handling perceptual uncertainty." Page headline: "Learning with privileged state first can speed up perception-based learning, or lock in the wrong strategy." — [arXiv §5.4](https://arxiv.org/html/2611.09030v1#S5.SS4); [project page](https://graph-robots.github.io/agentic-self-learning/)

**Coverage synthesis (Figure 11, §6)**
- "Only 7.3% of the human-solvable Level-1 test cases are solved by zero-shot policy generation alone … improving agentic robotics requires the combination of iterative self-learning with richer simulation feedback, human task skills, and more powerful models … 4.1% of test cases solved by a human-written policy under the same robot and simulation setup remain unsolved by the agents." — [arXiv §6](https://arxiv.org/html/2611.09030v1#S6)
- Credit shares of the 73 human-solved cases:
  - iterative self-learning 16.1%;
  - richer simulation feedback 10.5%;
  - human task skills 27.0%;
  - newer model 35.0%;
  - unsolved 4.1%.
- Missing capabilities: spatial reasoning 49.9%, motion planning 14.4%, skill composition 11.6%, manipulation planning 8.8%, perception 8.0%.
- Method: "A case solved several ways is credited to each route equally." Cases per task: Cable Routing 26, Syringe Packing 18, Gear Meshing 10, Tool Hanging 10, USB-C Insertion 9 — [project page and `sankey.json`](https://graph-robots.github.io/agentic-self-learning/)

### Inferences
- **Rule: rank candidate coding models by repair.** Run zero-shot plus two feedback rounds on held-out layouts and rank by the @0→@2 gain and by lines changed per accepted edit (ρ=0.69 with gain). Zero-shot success should not decide the ranking: four settings that all start at 43–45% end anywhere from 46% to 74%.
- **Rule: do not pay for more thinking budget or turns to get repair.** The Opus 5 4k vs 32k budgets were indistinguishable, and DeepSeek V4 thought the most (69.2k tokens/round) but gained only 6 points.
- **Two rounds is very short.** The kept iterate was π0 in 70% of 3-iteration runs (Q6). The model ranking is therefore partly a ranking of who fixes things within 1–2 edits.

### Gaps
- **Run counts are inconsistent.**
  - The paper says "five independent runs per task" and Table 20 lists 25 runs for every setting.
  - The project page's `composition.json` lists only 10 runs for GPT-6 Astra and 9 for GPT-6 Sol (18–22 for the others).
  - The HF dataset card lists A1_model/astra at 2 draws per task, A1_model/sol at 1–2, and 3 Gear Meshing draws for most models.
  - I could not reconcile these — [arXiv Table 20](https://arxiv.org/html/2611.09030v1#A8.T20); [HF dataset card](https://huggingface.co/datasets/keplerccc/agentic-robotics-coding-traces)
- Some Table 1 cells fall from @1 to @2 (e.g., Opus 5 xhigh Tool Hanging 62→60) although @k is "best held-out within k rounds". The likely cause is that "@k averages the runs with a held-out reading at round k" ([arXiv C.2](https://arxiv.org/html/2611.09030v1#A3.SS2)), so a different set of runs enters each round. I did not verify this per cell.
- Figure 4 data on the page covers only 7 models (no Sol, no Opus 5 high/low). It is not stated whether "Opus 5" there means the xhigh row only.

---

## Q2. Finding 2 (Skills): what "expert skills" vs primitives are, whether stronger models get more skills, and the evidence

### Takeaway
- **Same library for every model.** Every model in Table 1 gets the identical library: the 70–78 primitive tools (𝒮0), 27/25 callable general open-robot-skills (𝒮g), and the task's human-written VABAR expert scripts (𝒮τ). Stronger models are not given more expert skills; they use the same ones differently.
- **How stronger models use them.** They copy fewer expert lines and write more new task-specific code: 24% new code for Opus 5 xhigh vs 4–7% for Sonnet 5, DeepSeek V4, Kimi K3 and GPT-6 Astra. They also make larger edits.
- **Effect of expert skills.** For Opus 5 xhigh, expert skills raise zero-shot held-out success from 3% (without 𝒮τ) to 45% (with 𝒮τ). These numbers come from two different protocols.
- **Against the human expert.** Only on some tasks do models exceed the human expert policy.

### Cited Findings

**Definitions: the four-part library 𝒮 = 𝒮0 ∪ 𝒮g ∪ 𝒮τ ∪ 𝒮A**
- "𝒮0 contains basic robot and sensor primitives; 𝒮g contains reusable general-purpose skills; 𝒮τ contains task-specific skills provided by a human expert; and 𝒮A contains task-specific skills synthesized by the agent. Given 𝒮, an LLM agent A constructs π by selecting, parameterizing, and composing available skills, while implementing new skills when the existing library is insufficient." — [arXiv §3](https://arxiv.org/html/2611.09030v1#S3)
- **Primitives 𝒮0**
  - "𝒮0 holds 70 to 78 tools per task: robot primitives, the motion backend's planner, six tool bundles (cuRobo planning, curve fitting, point-cloud geometry, Grounding DINO detection, SAM3 segmentation and tracking, a VLM) and, on USB-C Insertion and Cable Routing, a few audited tools of the task's own."
  - "𝒮0 is thus not a set of bare primitives: detection, segmentation and grasp proposals are single calls."
  - Composition: 23 robot tools, 5 (OSC) or 8 (cuRobo) motion tools, and 42 bundle tools. Totals per task: "73, 73, 70, 75 and 78 tools".
  - Source: [arXiv B.2 / Table 7](https://arxiv.org/html/2611.09030v1#A2.SS2)
- **General skills 𝒮g**
  - "open-robot-skills holds 30 skills with 72 scripts (Table 8), most of them for perception (11) and grasping (8); five skills compute, plan and execute the motion of a held object."
  - "A run admits only skills whose scripts call nothing outside its 𝒮0 … This leaves 27 callable skills on the cuRobo tasks and 25 on the OSC tasks."
  - Format: "The general skills and the tool bundles ship in the Agent Skills format: a directory with a SKILL.md (when the skill applies, its state flow, declared tools, required inputs and named exits) and scripts."
  - Source: [arXiv B.1, B.3](https://arxiv.org/html/2611.09030v1#A2.SS3)
- **Expert skills 𝒮τ**
  - "For each task, 𝒮τ holds the scripts of the human-written VABAR vision policy (Table 9): 11 bundles with 43 entry scripts, the script nodes of each human graph without its wiring."
  - "Expert scripts carry no exit contract, so the agent copies what it uses into its own scripts and labels those subgraphs `generated`."
  - "𝒮τ ranges from 17 entry scripts on Syringe Packing to a single glue script on Tool Hanging, whose human policy is built from 15 scripts of 10 skills in 𝒮g."
  - Source: [arXiv B.4](https://arxiv.org/html/2611.09030v1#A2.SS4)
- **Example expert bundles**
  - Syringe Packing:
    - perception (8): `build_collision_world, count_remaining, map_syringe_to_hand, perceive_fixture, perceive_target, verify_grasp, verify_placement, verify_seated`;
    - motion (9): `compute_grasp, execute_insertion, execute_reorientation, grasp_checked, lift_held, plan_clearance_motion, plan_visual_insert, release_and_retract, unjam_aperture`.
  - Expert scripts that call a tool outside 𝒮0 are omitted. Example from USB-C: `ground_oracle, inspect_oracle, relook_oracle` (call `sim.perceive_mate`).
  - Source: [arXiv Table 9](https://arxiv.org/html/2611.09030v1#A2.T9)
- **Agent-written skills 𝒮A** are "the code it writes". Subgraphs are labelled "the 𝒮g skill it runs or `generated` for a stage the agent wrote" — [arXiv B.1](https://arxiv.org/html/2611.09030v1#A2.SS1)

**Same skills for all models**
- Table 10, column "Table 1, every setting": library 𝒮0+𝒮g+𝒮τ; 𝒮g callable 27/25; 𝒮g source readable ✓; 𝒮τ expert scripts ✓; SKILL_LIBRARY.md lists 𝒮g and 𝒮τ; runs: 250. "every setting of Table 1 gets the whole library." — [arXiv B.5 / Table 10](https://arxiv.org/html/2611.09030v1#A2.SS5)
- The shipped-skills slot lists "the callable general skills 𝒮g (Table 8) and, in Table 1, the task's 1–3 expert skills 𝒮τ" — [arXiv Table 13](https://arxiv.org/html/2611.09030v1#A4.T13)
- "As shown in Figure 5, models draw on the same skills in different ways." — [arXiv §5.2](https://arxiv.org/html/2611.09030v1#S5.SS2)

**Method: line attribution of the zero-shot program**
- "After normalizing each line, we match it verbatim against the expert task-specific skills, the general-library skills also used by the human policy, and the remaining general-library skills; unmatched lines are attributed to new code written by the agent." Figure 5 shows "the mean number of lines from each source, averaged over runs per task and then over tasks" — [arXiv §5.2](https://arxiv.org/html/2611.09030v1#S5.SS2)

**Evidence: code-source shares and the link to repair**
- Verbatim: "Models that improve most with feedback also write a larger share of their policy as new task-specific code: new code makes up 24% of the lines for Opus 5 xhigh, 18% for Opus 5.5, and 12% for Fable 5.1. They use the expert skills as a basis but add or modify task-specific logic where the provided implementations are insufficient. In contrast, Sonnet 5, DeepSeek V4, Kimi K3, and GPT-6 Astra write only 4–7% new code and rely more heavily on behavior already represented in the expert and general skills. These models also improve the least, ending at 39–46% overall success after two rounds." — [arXiv §5.2](https://arxiv.org/html/2611.09030v1#S5.SS2)
- Kimi K3: "Using more of the library is not the same as adapting beyond it: Kimi K3 uses the largest share of general skills not used by the human policy (13% of its lines), yet still writes little new code and gains only 7 points." — [arXiv §5.2](https://arxiv.org/html/2611.09030v1#S5.SS2)
- "Since several of these models start from similar zero-shot success, the difference is not simply in the quality of the first policy, but in whether the agent can modify and extend the provided skills when the existing behavior is insufficient." — [arXiv §5.2](https://arxiv.org/html/2611.09030v1#S5.SS2)
- Raw mean lines per first program (Figure 5 data, `composition.json`). Columns: expert task skills / general skills the human also used / general skills the human did not use / new code — [project page](https://graph-robots.github.io/agentic-self-learning/)
  - Human (1 run): 1374 / 611 / 0 / 0
  - DeepSeek V4 (22 runs): 1226 / 438 / 83 / 67
  - Sonnet 5 (22): 1277 / 389 / 129 / 68
  - Kimi K3 (22): 1258 / 446 / 302 / 153
  - Opus 5 (18): 855 / 306 / 42 / 373
  - Fable 5.1 (22): 1065 / 451 / 72 / 234
  - GPT-6 Astra (10): 1116 / 716 / 78 / 160
  - Opus 5.5 (21): 812 / 222 / 36 / 258
  - GPT-6 Sol (9): 769 / 233 / 49 / 153
  - My ratio-of-means arithmetic gives new-code shares of 3.7% DeepSeek V4, 3.7% Sonnet 5, 7.1% Kimi K3, 23.7% Opus 5, 12.8% Fable 5.1, 7.7% GPT-6 Astra, 19.4% Opus 5.5 and 12.7% GPT-6 Sol. Kimi's unused-general share comes to 14.0%. These are within 1.4 points of the paper's stated 24/18/12/4–7/13%. The paper averages per task first, which likely explains the gap.
- Edit size per accepted edit (lines added + removed): Opus 5 xhigh 113, high 156, low 150; DeepSeek V4 30; Sonnet 5 27; Kimi K3 88; Fable 5.1 196; GPT-6 Astra 63; Opus 5.5 54; GPT-6 Sol 35. Gains @0→@2: +29, +40, +17, +6, +1, +7, +20, +5, +10, +20 — [arXiv Table 19](https://arxiv.org/html/2611.09030v1#A7.T19)
  - "The Opus 5 rows and Fable 5.1 change 113–196 lines per accepted edit and gain 17–40 points; Sonnet 5 and DeepSeek V4 change 27–30 lines and gain 1–6 … Opus 5.5 edits little but starts highest (67% at @0). The exception is Sol, whose whole gain is USB-C Insertion (0% to 100%), reached with edits of 6–29 lines." — [arXiv G.4](https://arxiv.org/html/2611.09030v1#A7.SS4)

**With vs without expert skills (only Opus 5 xhigh has both)**
- The Opus 5 xhigh row of Table 1 is the "+𝒮τ" arm. "That row reuses the first three iterates of 6-iteration runs with the general and expert skills (𝒮g ∪ 𝒮τ)" ([arXiv C.2](https://arxiv.org/html/2611.09030v1#A3.SS2)). The dataset card names it "E2_skills/human_full … ORS plus the human vision graph's own scripts (`with_expert_bundles`). This is the paper's Opus 5 row of Table 1." ([HF dataset card](https://huggingface.co/datasets/keplerccc/agentic-robotics-coding-traces))
- Without 𝒮τ: the feedback-study reference (Opus 5 xhigh, 𝒮0+𝒮g) starts from an initial policy at overall 3%: Tool Hanging 0, Syringe 0, Gear 0, USB-C 0, Cable 17. Its kept iterate after up to 5 feedback rounds reaches 52% overall — [arXiv Table 2](https://arxiv.org/html/2611.09030v1#S5.T2)
- With 𝒮τ: Opus 5 xhigh @0 = 45 (TH 22, SP 28, GM 100, USB 0, CR 73), @2 = 74 — [arXiv Table 1](https://arxiv.org/html/2611.09030v1#S5.T1)
- Why the feedback study excludes 𝒮τ: "The feedback study's reference omits 𝒮τ because early zero-shot programs copied the human scripts, and a reference built on human code would measure that code more than the feedback." — [arXiv B.5](https://arxiv.org/html/2611.09030v1#A2.SS5)
  - Also: "its first launch shipped the expert scripts with the reference library, so the agents copied the human solution" — [arXiv F.4](https://arxiv.org/html/2611.09030v1#A6.SS4)
- Coverage credit: "+ Human task skills" is credited with 27.0% of the 73 human-solved cases, second only to "+ Newer model" at 35.0% — [project page](https://graph-robots.github.io/agentic-self-learning/)
- Restricted skill-library arms exist but are not reported as success numbers in the text:
  - "tools only" (𝒮0 only) and "docs callable" (𝒮g documented and callable, source withheld), 25 runs each per Table 10.
  - "The skill-library study removes one part of the reference at a time: docs callable withholds the source but keeps every skill documented and callable, separating a skill's interface from its code, and tools only removes 𝒮g."
  - Reported side numbers only:
    - "preflights crash most often in the restricted skill-library arms (7.4 per 100 sessions), whose programs call raw tools or skills with hidden source";
    - "The restricted skill-library arms' perception share (25%) comes entirely from the tools-only arm on Cable Routing, which segments no cable in any held-out episode."
  - Source: [arXiv B.5](https://arxiv.org/html/2611.09030v1#A2.SS5); [C.3](https://arxiv.org/html/2611.09030v1#A3.SS3); [I.3](https://arxiv.org/html/2611.09030v1#A9.SS3)
- How the primer pushes skill use (full library), verbatim:
  - "`"skill": "generated"` means *you* author this subgraph's nodes. It is the right answer when nothing in the library fits, and the wrong one by default."
  - "A propose skill that declines … hands you a routable exit to a *different* rung. A subgraph you wrote yourself has no such exit — when its one approach does not fit the object, the only move left is to re-tune numbers that cannot help, and the iteration is spent."
  - Source: [arXiv D.4, Listing 10](https://arxiv.org/html/2611.09030v1#A4.SS4)

**Do stronger models write their own skills or exceed the expert skills?**
- Own skills: yes, "stronger models selectively reuse and depart from human-provided skills to create new task-specific approaches"; they "use the expert skills as a basis but add or modify task-specific logic" — [arXiv §5.2](https://arxiv.org/html/2611.09030v1#S5.SS2)
- Against the human expert policy (Table 1, Human = "VABAR's Level-1 result, without runs"):
  - Overall: the best setting, Opus 5 high, reaches 81% @2 vs human 82%.
  - Above human: Tool Hanging (Opus 5 high 97 vs 87); USB-C (Opus 5 xhigh, Opus 5.5 and GPT-6 Sol 100 vs 87); Cable Routing (every model 67–83% vs 47%, mostly already at @0).
  - Below human: Syringe Packing, where every model reaches at most 60% vs 90%.
  - Source: [arXiv Table 1, Table 25](https://arxiv.org/html/2611.09030v1#A9.T25)
- Collision representation: "none of the agent runs without expert skills independently constructed an equivalent collision representation" — [arXiv §5.3](https://arxiv.org/html/2611.09030v1#S5.SS3.SSS0.Px2)

### Inferences
- **The "boundary vs scaffold" split shows up as code-composition behavior.** It is not a difference in access. With the same 𝒮τ, Sonnet/DeepSeek/Kimi/Astra copied 1116–1277 expert lines and added ≤160 new lines. Opus 5 copied 855 and added 373.
- **Rule for the team's loop:** log, per first program and per edit, the share of lines copied verbatim from the library vs new code, plus lines changed per accepted edit. A model that stays below ~10% new code and makes ~30-line edits is behaving like the paper's non-repairing group.
- **Ship expert skills as readable, copyable source.** Expert scripts lifted zero-shot from 3% to 45% for Opus 5 (different protocols, so only indicative). They were also the only route by which runs got a collision-world representation.
- **Ship them with a "use as a basis, depart where insufficient" brief**, but keep a no-expert-skill control. The paper dropped 𝒮τ from the feedback study precisely because agents copied the human solution, which would confound measurement of the loop itself.
- **Dexterous-hand caveat:** all study tasks use parallel-jaw grippers, and expert skills exist for every VABAR task. In the MimicGen curriculum runs, "the skill library contains no task-specific skills for most MimicGen tasks", and the authors switched to the stronger Fable 5.1 ([arXiv J.1.4](https://arxiv.org/html/2611.09030v1#A10.SS1.SSS4)). For a dexterous hand with few task skills, expect the agent to have to write most of 𝒮A, which favors the strongest repairing model.

### Gaps
- No success numbers for the tools-only or docs-callable arms appear in the HTML text. Only harness-event and failure-share numbers do. They may be in a figure I could not read, or not reported.
- Arms present in the released traces but not reported in the paper:
  - E2_skills/none, perception, motion
  - E6_harness/minimal, guideline ("Less scaffolding in the brief")
  - E8_library_access/listed
  - E9_tool_docs/no_skills_md ("SKILLS.md … is not shown")
  - E1_model/sonnet (the reference design with Sonnet 5)
  - Source: [HF dataset card](https://huggingface.co/datasets/keplerccc/agentic-robotics-coding-traces). Their results could be mined from the traces.
- No per-model with/without-𝒮τ comparison exists. Only Opus 5 xhigh has both, under different protocols (3-iteration @k vs 6-iteration kept iterate).

---

## Q3. "Report what each skill did, not every motion": temporal-granularity formats, numbers, report contents, example

### Takeaway
Three temporal units were compared, holding everything else at the reference (state + relations, part annotations), starting from the same initial program, with Opus 5 xhigh and no expert skills:
- **per episode:** start and end only;
- **per motion:** every simulation-stepping tool call, labelled by tool;
- **per skill:** every node of the agent's own workflow, under its own names.

Overall held-out success: 25% / 36% / 52% (initial 3%). Tool Hanging: 7% / 45% / 90%.

Per-motion reports miss perception (non-moving) nodes. Per-episode reports suffice when the cause is visible in the end state (Syringe Packing: 90%). A per-skill unit lists each node's status, time, returned key=value outputs, commanded vs achieved targets, state changes, part-relative geometry, relations and contacts.

### Cited Findings

**Definitions**
- Table 2 caption: "Per motion reports the outcome of each robot motion that is not aligned with the policy's semantic skills, Per skill reports the outcome of each semantic skills." — [arXiv Table 2](https://arxiv.org/html/2611.09030v1#S5.T2)
- Release config comments:
  - episode: "Once per episode: start and end, nothing in between."
  - motion: "Per motion: every tool call that stepped the simulation, labelled by tool, never by node."
  - semantic (per skill): "after every node of the agent's own workflow, under its own names".
  - Source: [project page `code_configs.json`](https://graph-robots.github.io/agentic-self-learning/); [repo README](https://github.com/graph-robots/agentic-self-learning)
- The arms are configured as Per episode = (state, relations | parts | episode) and Per motion = (state, relations | parts | motion). "Every non-reference condition changes one axis of the reference, starts from the reference run's initial policy, and first re-renders the reference's own k=0 training batch, so that differences between rows reflect the report rather than the initial policy." — [arXiv E.1 / Table 14](https://arxiv.org/html/2611.09030v1#A5.SS1)
- Same prompt in every arm: "Within a task, every feedback condition receives the same improve brief, byte for byte … so the report is the only input that differs between the rows of Tables 2 and 3." — [arXiv D.4](https://arxiv.org/html/2611.09030v1#A4.SS4)

**Numbers (Table 2, held-out %, kept iterate of 6-iteration runs)** — [arXiv Table 2](https://arxiv.org/html/2611.09030v1#S5.T2)

| Feedback | Overall | Tool Hanging | Syringe Packing | Gear Meshing | USB-C | Cable Routing |
|---|---|---|---|---|---|---|
| Initial policy | 3 | 0 | 0 | 0 | 0 | 17 |
| Per episode | 25 | 7 | 90 | 10 | 0 | 17 |
| Per motion | 36 | 45 | 55 | 80 | 0 | 0 |
| Per skill | 52 | 90 | 50 | 70 | 20 | 27 |

- Mechanism, verbatim:
  - "Reporting every motion primitive can expose an earlier error once it manifests as incorrect motion, reaching 45% on Tool Hanging and 80% on Gear Meshing. However, this finer-grained feedback does not expose non-motion operations such as perception. The useful unit of feedback is therefore the intermediate outcome associated with a meaningful policy decision, rather than the finest available time step."
  - "In Tool Hanging, the per-episode agent repeatedly attributed failure to the final reaching stage and modified that part of the policy, reaching only 7% held-out success. The observed miss, however, originated from an earlier incorrect estimate of the wrench ring. Skill-level feedback records the state changes and return values around each semantic step, exposing this earlier error and increasing held-out success to 90%. Gear Meshing shows the same pattern, improving from 10% to 70%."
  - "In Syringe Packing, a syringe left outside or across the container opening directly exposes the relevant geometric failure, and per-episode feedback reaches 90% held-out success."
  - Source: [arXiv §5.3](https://arxiv.org/html/2611.09030v1#S5.SS3)
- How far back edits reach (Figure 6: "Number of skills traced back from the observed failing skill before each post-failure policy edit. Finer-grained and semantic feedback leads agents to trace failures further upstream.") — [arXiv Figure 6](https://arxiv.org/html/2611.09030v1#S5.F6)
  - Per episode: 25 rounds, mean 2.0, counts for 0/1/2/3/4/5/6+ skills back = 9/4/3/2/2/3/2.
  - Per motion: 24 rounds, mean 2.9, counts 4/1/5/3/8/0/3.
  - Per skill: 24 rounds, mean 3.3, counts 1/3/4/3/7/4/2.
  - Source: [project page `skill_reach.json`](https://graph-robots.github.io/agentic-self-learning/)
- What the agent concluded under each report for the same failed Tool Hanging episode (training layout hangwrench-001, first program). From the page's `f3_case.json`/`f3_timeline.json`; first edit per condition: episode → grasp, motion → perceive, skill → perceive. Cause style: episode "same" (edited where the failure showed), motion "inferred", skill "read". — [project page](https://graph-robots.github.io/agentic-self-learning/)
  - Per-episode agent: "3 of 4 episodes aborted. Two raised at `grasp_sg.reach` with the hand stopped **109.0 mm** from the commanded grasp … i.e. the hand never descended at all."
  - Per-motion agent: "Reconstructing the numbers, the perceived OBB centre sat ~62 mm from the wrench origin in every episode … So the sign of "which end is the ring" flipped in 3 of 4 episodes."
  - Per-skill agent: "Three of four episodes failed from one upstream fault: `perceive_sg.loop` put the wrench's ring on the *wrong end*."
  - Page text: "With one report per episode the agent kept editing the reach and reached 7% held-out success; a report per skill exposed the bad estimate and reached 90%. A report per motion has no line for steps that do not move the robot, such as perception; there the agent had to infer the estimate from the numbers (45%)."

**What a per-skill (reference) report contains** — [arXiv E.2 / Table 15](https://arxiv.org/html/2611.09030v1#A5.SS2); [E.3](https://arxiv.org/html/2611.09030v1#A5.SS3); [E.5](https://arxiv.org/html/2611.09030v1#A5.SS5)
- Items rendered in the reference condition (Table 15):
  - "Outcome: episode table, per-object goals, abort, budget and stage banners, raised errors";
  - "Node names (one unit per node, with status and time)";
  - "Tool names, commanded vs. achieved targets";
  - "Node outputs (returned key=value)";
  - "World positions of objects and hands, moves";
  - "Orientations, own-axes offsets, poses in the target's frame";
  - "Declared parts and part geometry";
  - "Relation predicates (rests on, lies flat, encloses: yes/no, goal met)";
  - "Contact and grasp events (came into contact, let go, what the close met)";
  - from k≥1, history: "goal distances (median at the end, closest)", "reached-then-lost, held at the end, grasp counts".
- Outcome-only is not a scalar: "it names the node where each aborted episode raised and quotes the error, but not why a finished episode missed. A per-motion report has no unit for a step that moves nothing, so what a perception step returns never appears."
- Anatomy: "the task line, the legend naming the condition, the training result, the space conventions and declared parts, the episode table and the banners. One representative episode follows per failure signature (the first failing node, how the episode ended, the goals met), at most six, each followed by the other episodes that failed the same way, so a batch that fails one way costs one episode's text."
- Loop notice and history: "From k=1 the report summarizes every earlier iterate: its training result, its edit, what its policy did, derived from its own recorded run, and the previous session's own account of its change, marked as unverified."
- Caps: "at most 12 outputs per node, each value cut to 60 characters, and at most 40 units per episode (the first and last four and those around the failing unit). Node errors are cut to 300 characters, a graph traceback to its last 1,500 characters, and the previous session's account to 800 characters."
- Report sizes: "outcome-only reports stay near 3k characters, while state numbers and part geometry bring the reference to 21k, and Syringe Packing reports of Table 1 run to a median of 70k."

**Example: reference report opening (Listing 13, verbatim excerpt)** — [arXiv E.3](https://arxiv.org/html/2611.09030v1#A5.SS3)
```
# Execution feedback — iteration 0
Task: `tool_hanging/toolhanging-easy-hangwrench-001` — hang the wrench on the hook
What this feedback contains: outcome + simulation feedback: state, relations; per named graph step (each node of your workflow); space written as positions, orientations and the assets' declared parts.
**Train result: 0/4 episodes succeeded (0%); per object 0/4 goals met.**
Positions are world coordinates in metres [x, y, z]. Orientations are given as axis directions in world coordinates; an offset marked 'its own axes' is along the object's own box axes (long/mid/short). Parts are declared by each asset in its own frame (below).
Declared parts — the vocabulary the goal is written and scored in:
- `wrench_1.ring` — a loop at [0.17, 0, 0], enclosure_tolerance 0.008, inner_r 0.01414 (the entity's own frame, metres)
- `wrench_hook_1.shank` — a rod from [0.0611, 0.0042, 0.00249] to [0, 0.0042, 0.00249], radius 0.00249 (the entity's own frame, metres)
| episode | run | success | objects | steps | ended |
| 0 | toolhanging-easy-hangwrench-001 · repeat 0 | no | 0/1 (wrench_1 ✗) | 2534 | policy_request (graph raised at `grasp_sg.reach`) |
...
**3 of 4 episodes aborted: your graph raised instead of finishing.** Where: `grasp_sg.reach` ×2 · `plan_carry_sg.plan` ×1. Recorded error: `Node 'grasp_sg.reach' failed: RuntimeError: the hand stopped 109.0 mm from the commanded grasp pose; closing here would grip whatever is beside the tool`
An aborted episode is scored as a failure. Fix the raising node first.
**1 failed episode(s) raised nothing — your graph finished and the goal was not met.**
```

**Example: one per-skill unit (Listing 15a, verbatim)** — [arXiv E.4](https://arxiv.org/html/2611.09030v1#A5.SS4)
```
- **`grasp_sg.close`** (tool, ok, 19.1 s) — returned position=0.26320087909698486, ~steps=144
- jaws closed at [0.717, 0.003, 0.746]; 0.123 m from wrench_1's centre (world Δ [0.123, 0.000, 0.008]); offset +122 mm long, +8 mm short (its own axes); nearest declared part: ring 48 mm; aperture 12.4 mm.
- arm 0's fingers and wrench_1 came into contact.
- arm 0's fingers and table stopped touching.
- arm 0 closed around wrench_1, but it never moved with the hand.
- the close met wrench_1.
- the jaws closed nearest wrench_1's `ring`.
- now arm 0's fingers are closed on wrench_1.
```

**Example: the perception skill unit that exposed the cause (per-skill report, page `f3_case.json`, excerpt)** — [project page](https://graph-robots.github.io/agentic-self-learning/)
```
### `perceive_sg`
- **`perceive_sg.loop`** (script, ok, 52.1 s) — returned target_kind=wrench, target_obb.center=(x=0.6627, y=0.01655, z=0.7379), ... feature_center=(x=0.5391, y=0.004001, z=0.7445), ... functional_feature.confidence=0.94140625, functional_feature.radius_inner=0.016219779220496035, ~steps=255
### `plan_target_sg`
- **`plan_target_sg.choose`** (script, ok, 0.0 s) — returned grasp_obb.center=(x=0.7226, y=0.01408, z=0.7379), ... shift_m=0.06
```
- The same close in the per-motion report becomes "### Motion 4 · `robot.close_gripper` · arm 0 · steps 503–625", "which the agent must map back to its own graph step (Finding 3)" — [arXiv E.4](https://arxiv.org/html/2611.09030v1#A5.SS4)

**More text is not better**
- "Length does not predict learning … The per-motion report is a third shorter than the reference yet reaches 90% against 45% on Tool Hanging. Across the eight conditions, the rank correlation between median length and overall held-out success is 0.24: what helps is which quantities a report makes explicit and at which unit (Findings 3 and 4), not how much it says." — [arXiv E.5](https://arxiv.org/html/2611.09030v1#A5.SS5)
  - Note: as worded, this sentence pairs per-motion with 90% and the reference with 45%. Table 2 gives the opposite (per motion 45%, per skill 90% on Tool Hanging). The paper text appears to have the two swapped.

**Prompt support for attribution (improve brief, verbatim)** — [arXiv D.1, Listing 3](https://arxiv.org/html/2611.09030v1#A4.SS1)
- "Diagnose before editing: find *where* each failed episode diverged (a wrong grasp height reads differently from a drop mid-transport or a never-found object)."
- "If every episode fails the same way at the same node, that node is the problem; if failures are mixed, look for a fragile assumption upstream."
- "Prefer the smallest change that addresses the diagnosed failure; wholesale rewrites discard what already works."
- The generate brief asks for routable failure exits per stage "so that a failure ends the episode at a named step the report can name instead of exhausting the step budget" — [arXiv D.1](https://arxiv.org/html/2611.09030v1#A4.SS1)

### Inferences
- **Rule: the report unit should be the agent's own graph node (skill), named as in the program.** It should include non-motion nodes: perception outputs, planner choices, grasp selection. The team's current per-phase logs map well if each skill node's return values and pre/post object state are rendered under the node name. Per-tool-call (motion) logs force the agent to map tool calls back to nodes and hide perception.
- **Rule: group episodes by failure signature** (first failing node, end reason, goals met). Show at most ~6 representative episodes in full, and cap per-node outputs (e.g., 12 × 60 chars). This keeps the report near 20k characters without losing the signal.
- **Rule: give every node a routable failure exit** that raises a descriptive error, e.g., "the hand stopped 109.0 mm from the commanded grasp pose…", so failures end at a named node.
- **Per-episode outcome reports are enough only when the cause is visible in the end state** (Syringe Packing). They are the worst choice when the cause is an upstream estimate (Tool Hanging 7%, Gear Meshing 10%). For dexterous in-hand tasks, where grasp/contact decisions precede visible failure, per-skill reporting should matter more.
- **Possible prompt bias.** The improve brief's "Prefer the smallest change" may itself bias agents toward local patches. That is relevant to Finding 6 (see Q5).

### Gaps
- Per-cell sample sizes for Table 2 are not given per task in the text. Per task, the dataset card lists E5_granularity/episode at 1–3 draws and /motion at 1 draw, so per-task cells may rest on 1–3 runs — [HF dataset card](https://huggingface.co/datasets/keplerccc/agentic-robotics-coding-traces)
- No variance or confidence intervals are given for Tables 2–3.

---

## Q4. "Agents use object-relative geometry when it is written out, not when they must derive it": spatial formats, numbers, what "written out" means

### Takeaway
Four spatial representations were compared, all per skill and from the same initial policy:
- outcome only;
- state + relations in world frame;
- state + relations in object frames;
- object frames + part annotations (the reference).

Overall held-out success: 19 / 30 / 40 / 52%. Tool Hanging: 15 / 25 / 63 / 90%.

"Written out" means the harness itself computes and prints:
- offsets along the object's own axes (e.g., "+122 mm long");
- poses in the target's frame;
- distances and offsets between named functional parts (e.g., "wrench_1.ring's centre relative to wrench_hook_1.shank's tip: +48 mm along it, -395 mm vertical, +18 mm aside");
- angles between part axes;
- relation predicates (encloses: no).

The agent is left nothing to transform. An image arm ("Outcome + stills") and single-form state-only and relations-only arms were also run, but only the state-only result (11% overall) is reported in the text.

### Cited Findings

**Formats and numbers (Table 3, held-out %)** — [arXiv Table 3](https://arxiv.org/html/2611.09030v1#S5.T3); [project page `spatial.json`](https://graph-robots.github.io/agentic-self-learning/)

| Spatial representation | Overall | Tool Hanging | Syringe Packing | Gear Meshing | USB-C | Cable Routing |
|---|---|---|---|---|---|---|
| Outcome only | 19 | 15 | 45 | 0 | 0 | 33 |
| State + relations, world frame | 30 | 25 | 60 | 50 | 0 | 13 |
| State + relations, object frames | 40 | 63 | 50 | 60 | 0 | 27 |
| + part annotations | 52 | 90 | 50 | 70 | 20 | 27 |

- Caption: "World-frame and object-frame reports describe the same underlying scene state at different levels of relational organization, while part annotations add task-relevant functional geometry." — [arXiv Table 3](https://arxiv.org/html/2611.09030v1#S5.T3)
- Mechanism, verbatim:
  - "A conventional world-frame representation describes where objects are, but leaves the agent to reconstruct the object-relative quantities needed for manipulation … the world-frame state is sufficient in principle to recover the manipulation-relevant quantities, the agent often fails to reliably compose the required coordinate transformations and connect them to a policy decision."
  - "Object-frame feedback makes these same relationships explicit, such as grasp offsets and relative orientations … This suggests that information completeness alone is insufficient, and agents can possess the necessary coordinates yet still fail to derive the spatial relationships needed for manipulation."
  - "Providing accurate object state and geometry does not mean the agent understands how that geometry constrains action, because inferring the affordance features of the wrench and hanger from whole-object poses is challenging for agents. Part annotations further improve feedback by exposing the functional structures that matter for interaction."
  - Source: [arXiv §5.3](https://arxiv.org/html/2611.09030v1#S5.SS3.SSS0.Px1)
- Release config definitions:
  - positions: "Space as world positions of whole objects only: no orientations, no parts."
  - frames: "Space as positions and orientations (object and hand frames), without the declared parts."
  - parts: "plus the parts each asset declares (a handle, a rim, an axis)."
  - Source: [project page `code_configs.json`](https://graph-robots.github.io/agentic-self-learning/); [repo README](https://github.com/graph-robots/agentic-self-learning)

**What "written out" means: the same end state under three formats (Listing 16, verbatim)** — [arXiv E.4](https://arxiv.org/html/2611.09030v1#A5.SS4)
- (a) World frame:
  - "wrench_1 at [0.600, 0.018, 0.738]."
  - "wrench_1's centre is 0.481 m from wrench_hook_1's origin (world Δ [-0.280, 0.021, -0.391])."
  - "wrench_1 rests on table."
  - "wrench_1 → wrench_hook_1: goal not met."
- (b) Object frames adds:
  - "long axis → [+1.00, +0.00, +0.00] (world), 90° from vertical";
  - "in wrench_hook_1's frame [0.280, -0.391, 0.021]";
  - "wrench_1 lies flat."
- (c) Part annotations (reference) adds:
  - "wrench_1.ring to wrench_hook_1.shank: 0.398 m at the end."
  - "wrench_1.ring's centre relative to wrench_hook_1.shank's tip: +48 mm along it, -395 mm vertical, +18 mm aside."
  - "wrench_1.ring's plane is 90° off wrench_hook_1.shank's axis."
  - "wrench_1.ring encloses wrench_hook_1.shank: no."
- The authors' reading, verbatim: "The world-frame report gives the jaws' offset from the wrench's center as a world vector (0.123 m), which is an offset along the handle only because this wrench lies along world x, a fact that report never states; object frames give the offset directly (+122 mm along the long axis), and part annotations add that the jaws closed 48 mm from the ring, the part the goal is written in … The world-frame report holds the information but leaves the transform to the agent, the step Finding 4 finds unreliable." — [arXiv E.4](https://arxiv.org/html/2611.09030v1#A5.SS4)
- Parts come from the assets, not the agent: "Declared parts — the vocabulary the goal is written and scored in" ([arXiv Listing 13](https://arxiv.org/html/2611.09030v1#A5.SS3)). The repo says: "Declare your objects' parts as features on their asset records to make `spatial: parts` mean something." ([repo README](https://github.com/graph-robots/agentic-self-learning))
- Page summary: "World coordinates contain everything needed to work out a grasp offset or a relative orientation, yet agents often fail to compose those transforms." In the page's Tool Hanging case (episode 3), the outcome is left "for the agent to work out: where the ring is relative to the shank" — [project page](https://graph-robots.github.io/agentic-self-learning/)

**Caveats stated by the authors**
- "Syringe Packing declares no parts, so there the reference and object-frame reports differ only in wording, and the two rows end at the same 50% in Table 3." — [arXiv E.2](https://arxiv.org/html/2611.09030v1#A5.SS2)
- "On Cable Routing the contact record omits the deformable cable, so no condition reports contact with the cable or a grasp or carry of it." — [arXiv E.2](https://arxiv.org/html/2611.09030v1#A5.SS2)
- Length controls: "World-frame and object-frame reports have the same median length (16.9k characters), yet reach 30% and 40% overall held-out success (25% and 63% on Tool Hanging). The state-only report is nearly as long as the reference (18.2k against 20.8k) yet ends below outcome only at 3.0k, 11% against 19% overall." — [arXiv E.5](https://arxiv.org/html/2611.09030v1#A5.SS5)

**Images**
- The "Outcome + stills" arm renders "Up to 16 stills (two cameras) around the nodes nearest the first failure", with outcome only, no state. "The stills arm's first report has none: the reference batch it re-renders was recorded without video." — [arXiv Table 14–15](https://arxiv.org/html/2611.09030v1#A5.T15)
- The improve brief says: "If the feedback lists captured frames, **Read the middle frame of the first failed episode before diagnosing** — one image often shows what no number in the packet can (an object resting on a lid, a hand pressed into a fixture)." — [arXiv Listing 3](https://arxiv.org/html/2611.09030v1#A4.SS1)
- In the MimicGen curriculum runs, reports were "text+2 end-of-episode agentview frames"; VABAR runs were "text only" — [arXiv Table 27](https://arxiv.org/html/2611.09030v1#A10.T27)

**Goal clause must be told, not inferred** — [arXiv D.3](https://arxiv.org/html/2611.09030v1#A4.SS3)
- "reports describe the scene but never the goal clause: in an early USB-C Insertion run, a report showed the plug 12.8 mm past the bore's mouth, 0.2 mm off its axis and "seated in port.bore: yes" in an episode that scored zero, because the fingers still held it; once the brief stated the goal clause, the next training batch succeeded in all four episodes."

### Inferences
- **Rule: declare functional parts on every asset and render geometry part-to-part in the target part's frame.** Examples for the team: HDMI plug tip/connector body, port mouth/axis, tray slot, bottle lip/handle, fingertip pads, thumb pad. Render along/vertical/aside offsets in mm, axis-to-axis angles, and enclosure/contact predicates. Also give grasp offsets along the object's own axes ("+122 mm long") and the distance from the grasp to the nearest named part.
- **Rule: do not judge the report by completeness or length.** A world-pose dump with all the information scored 30% vs 52%. A state-only dump nearly as long as the reference scored 11%, below outcome-only.
- **Rule: state the success predicate in plain words in the brief**, including release conditions such as "an episode that ends with the object still held scores zero".
- **For a multi-finger hand**, the "part" vocabulary should probably include hand parts (per-finger pads, palm) as well as object parts. This is an extrapolation; the paper only used parallel jaws.

### Gaps
- No success numbers are given in the text for the "Outcome + stills" (images) arm or the "Outcome + relations" arm. Only their configuration is given, and they enter the failure-share and length analyses.
- The paper does not test whether part annotations generated by perception (rather than declared assets) would help equally.

---

## Q5. "Learning with privileged state first can speed up perception-based learning, or lock in the wrong strategy": tasks helped and hurt, numbers, mechanism, recommendations

### Takeaway
Seven tasks were tested:
- 4 MimicGen D1 tasks with Fable 5.1, 8 privileged + 8 perception iterations;
- 3 VABAR tasks with Opus 5, 5 + 5 iterations.

Each task compared against a perception-only control with the same total iterations.
- **Helped:** Threading 86 vs 2, Mug Cleanup 93 vs 77, Coffee 76 vs 64, USB-C 31 vs 16.
- **Hurt:** Tool Hanging 16 vs 63, Kitchen 33 vs 62, Gear Meshing 33 vs 40.
- **Overall:** 52 vs 46.

Mechanism: after conversion, agents patch rather than restructure the inherited program. Programs grow only from 12.0 to 12.7 skills, vs 16.1 for perception-only programs. Strategies that need privileged precision (Kitchen pot-tab grasp, front-camera peg detection) therefore stay locked in. Exact geometry also does not teach affordances (Tool Hanging grasp location, USB-C contact).

The paper states the condition under which it helps but gives no operational "when to use" recommendation. Its conversion prompt explicitly asked the agent to preserve the decomposition.

### Cited Findings

**Setup** — [arXiv §5.4](https://arxiv.org/html/2611.09030v1#S5.SS4); [J.1.1](https://arxiv.org/html/2611.09030v1#A10.SS1.SSS1); [J.1.4 / Table 27](https://arxiv.org/html/2611.09030v1#A10.T27)
- "We evaluate this curriculum on four MimicGen tasks using their Medium (D1) layouts with 8 privileged and 8 perception iterations and Claude Fable 5.1. We also use three VABAR tasks: Tool Hanging (Level 2), Gear Meshing (Level 2), and USB-C Insertion (Level 1) with 5 privileged iterations and 5 perception iterations with Claude Opus 5."
- "We run each setting three times per task … giving 7×3=21 curriculum runs and 21 perception-only runs."
- MimicGen config:
  - 10 training episodes per iteration with "10 new every iteration (seeds 0–159 over 16 iterations)";
  - probe episodes "up to 2 per iteration";
  - feedback "text+2 end-of-episode agentview frames";
  - 35 turns and "10 min active, 45 min total" per session.
- VABAR config: 4 fixed training layouts, no probes, text only, 80 turns.
- "The agent is Claude Code with temperature 0.2." "We do not revert edits or stop runs early, so every run uses its full iteration budget."
- Privileged tools: `sim.list_objects`, `sim.get_object_pose`, `sim.get_object_obb`, `sim.list_features`, `sim.get_feature`; plus `sim.list_regions`, `sim.get_region_obb`, `sim.get_fixture_layout` on VABAR.
  - "All camera and perception tools are disabled during this phase".
  - "The agent is explicitly instructed to learn task decomposition and manipulation logic that can later be executed from RGB-D observations, and not to hard-code poses observed in feedback."
  - "In both settings, the policy never receives task flags, goal predicates, success checks, or task-specific planners."
  - Source: [arXiv J.1.2](https://arxiv.org/html/2611.09030v1#A10.SS1.SSS2)
- Both settings get the same feedback: "The report describes object states and inter-object relations using named object parts and object-centered frames, organized by the named steps of the policy … The privileged and perception-only settings therefore differ in policy observations, not in the feedback used for self-improvement." — [arXiv J.1.5](https://arxiv.org/html/2611.09030v1#A10.SS1.SSS5)

**Numbers (Table 4: # skills = nodes in final workflow graph; success = mean held-out over the last three iterations; mean of 3 runs)** — [arXiv Table 4](https://arxiv.org/html/2611.09030v1#S5.T4); [J.1.5](https://arxiv.org/html/2611.09030v1#A10.SS1.SSS5)

| Task | # skills w/ curr. | # skills w/o | Success w/ curr. | Success w/o |
|---|---|---|---|---|
| Tool Hanging (VABAR L2) | 19.3 | 28.0 | 16 | 63 |
| Gear Meshing (VABAR L2) | 18.3 | 21.7 | 33 | 40 |
| USB-C Insertion (VABAR L1) | 18.0 | 10.7 | 31 | 16 |
| Kitchen (MimicGen D1) | 13.0 | 13.3 | 33 | 62 |
| Coffee (MimicGen D1) | 5.0 | 11.7 | 76 | 64 |
| Threading (MimicGen D1) | 8.7 | 18.3 | 86 | 2 |
| Mug Cleanup (MimicGen D1) | 6.3 | 9.3 | 93 | 77 |
| Overall | 12.7 | 16.1 | 52 | 46 |

- "# Skills is the number of nodes in the final policy workflow graph, where each node is one code-executing step" — [arXiv J.1.5](https://arxiv.org/html/2611.09030v1#A10.SS1.SSS5)

**Mechanism (verbatim)**
- "The privileged phase can learn useful task structure, as in Threading, Coffee, and Mug Cleanup, but it can also sometimes commit early to brittle or non-generalizable choices. For example, Kitchen develops a grasp strategy that depends on geometric precision unavailable after transfer, while Tool Hanging remains below 10% held-out success during privileged learning despite access to exact wrench geometry." — [arXiv §5.4](https://arxiv.org/html/2611.09030v1#S5.SS4)
- "once a policy structure is established under privileged state, subsequent perception-based learning tends to preserve and patch that structure rather than fundamentally reorganize it (which corresponds to Finding 1). Across tasks, the privileged-to-perception policies change little in size after transfer, from 12.0 skills at the end of the privileged phase to 12.7 after perception learning on average, while the final perception-only policies contain 16.1 skills. The resulting path dependence can be beneficial when the early structure captures a manipulation strategy that remains valid under vision, but this can be harmful when the structure assumes geometric precision unavailable from perception. In such cases, the curriculum does not merely provide an initialization; it can constrain subsequent self-learning." — [arXiv §5.4](https://arxiv.org/html/2611.09030v1#S5.SS4)
- §1 framing: "agents tend to preserve and patch policy structure inherited from earlier stages rather than fundamentally reorganize it, so privileged learning can either provide a useful initialization or constrain later learning when the inherited policy depends on privileged precision or brittle manipulation strategies." — [arXiv §1](https://arxiv.org/html/2611.09030v1#S1)
- The page's framing: "After the switch, the inherited program is patched, not rebuilt." — [project page](https://graph-robots.github.io/agentic-self-learning/)

**Failure cases (Appendix J.2, verbatim)** — [arXiv J.2](https://arxiv.org/html/2611.09030v1#A10.SS2)
- Kitchen: "the privileged policy in one run achieves 90–100% held-out success by pinching a narrow tab on the pot handle using exact geometry. After transfer to perception, success drops to 0–30% and eventually reaches 0%. The agent repeatedly identifies the tab grasp as the source of failure, but modifies its reaching and retry behavior rather than adopting a more robust grasp. Because the usable grasp region is only a few millimeters wide, the inherited strategy is highly sensitive to perceptual error."
- Gear Meshing: "Held-out success drops from 70–90% before transfer to at most 7% afterward … The policy uses the front camera, where each peg occupies only 2–3 raised depth pixels, rather than the overhead camera, where each occupies about 18 pixels … a perception-only run that uses the overhead camera reaches 97–100% held-out success. Subsequent iterations mainly try to repair peg detection, rather than changing the inherited camera choice or manipulation strategy."
- Tool Hanging: "the privileged state provides the exact wrench pose but does not specify where or how the wrench should be grasped for reliable transport. Consequently, the agent learns to grasp the wrench near its far end, resulting in an unstable grasp during the subsequent carry motion. Because the resulting failure becomes apparent only during transport, the agent struggles to attribute it to the earlier grasp decision … Privileged training never exceeds 10% held-out success in any of the three runs, whereas perception-only learning reaches 60–100%."
- USB-C: "the policy consistently aligns the plug with the bore but fails during insertion because contact with the socket causes the plug to tilt and become wedged. The controller fails to recover from this contact-induced error, resulting in 0% success."
- Summary: "exact geometry can reduce localization error without providing the affordance understanding and contact reasoning needed for robust manipulation."

**Conversion protocol (verbatim instruction)** — [arXiv J.1.6](https://arxiv.org/html/2611.09030v1#A10.SS1.SSS6)
- The instruction: "The privileged perception phase is over. This checkpoint must now run on the vision-only tool surface. Preserve its task decomposition, manipulation logic, recovery branches, and bounded diagnostics. Replace every privileged sim geometry read and every privileged perception skill with calibrated RGB-D perception using the shipped vision skills and tools. Do not hard-code object poses observed in the privileged phase. Finish only when ./validate.sh reports OK on the vision surface."
- Results: "All 21 conversions passed the validator on the first attempt, with conversion costs of 12–39 minutes and $5–15 in API usage."
- Checkpoint selection: "we select the privileged checkpoint with the highest held-out success". Held-out results are "used only to construct the learning curves and to select the privileged checkpoint for conversion" — [arXiv J.1.5–J.1.6](https://arxiv.org/html/2611.09030v1#A10.SS1.SSS6)

**Recommendation status**
- The only stated condition is Finding 6's "This helps when the learned manipulation strategy remains valid, allowing perception learning to focus on perception errors, but hurts when the policy depends on state precision unavailable under perception or lacks mechanisms for handling perceptual uncertainty." — [arXiv §5.4](https://arxiv.org/html/2611.09030v1#S5.SS4)
- The curriculum study's LLM spend is $6,436.83, "reported by its authors" — [arXiv Table 22](https://arxiv.org/html/2611.09030v1#A8.T22)

### Inferences
- **Rule: use privileged-first only as a decomposition and strategy finder,** and gate the switch on a perception-feasibility check of the strategy's key quantities: target-part pixel coverage per camera (Gear Meshing: 2–3 px front vs ~18 px overhead) and the grasp tolerance window vs the expected perception error (Kitchen: a few-mm tab). If the strategy needs precision perception cannot give, discard it rather than patch it.
- **Rule: the conversion prompt should not force structure preservation.** The paper's own conversion instruction says "Preserve its task decomposition, manipulation logic, recovery branches…", and the improve brief says "Prefer the smallest change…; wholesale rewrites discard what already works". Both plausibly contribute to the patch-not-restructure lock-in. A team conversion brief could ask the agent to re-select cameras, grasps and verification steps under perception noise, and to add perception-uncertainty handling (re-observation, verification).
- **Rule: always run a perception-only control arm.** Privileged-first won on 4/7 tasks and lost on 3/7, with large swings (+84 Threading, −47 Tool Hanging).
- **Affordance tasks** (where exact pose says nothing about how to hold the object: wrench ring, likely in-hand dexterous grasps) gained nothing from privileged state here.
- **Team relevance:** the memory notes record past agent reliance on privileged state. This study supports keeping the success checker and privileged readers withheld in the main loop. It also shows privileged-first can rescue hard long-horizon tasks (Threading 86 vs 2), so a blanket ban is not evidence-based either.
- **Methodological caution:** selecting the conversion checkpoint on held-out success uses the held-out set for selection. This slightly favours the curriculum arm's reported numbers.

### Gaps
- Per-run variability for Table 4 is shown only as ±1 SE bands in Figure 10 (an image). Numeric SEs are not in the text.
- No ablation of the conversion prompt (preserve vs restructure) or of a "restructure-allowed" curriculum.
- The USB-C gain with the curriculum (31 vs 16) is not discussed in the main text.

---

## Q6. Finding 5 (physical reasoning), cost and spend vs success, iterations, and failure taxonomy

### Takeaway
- **Finding 5.** Agents recognise local geometric errors but encode fixes as "clearance constants, staging heights, and retries rather than as a general collision-aware model". 17 of 19 initial self-written syringe policies carried or released the 150 mm syringe flat over the 55 mm opening.
- **Cost.** Spend does not track success: Opus 5 high ($193) and Opus 5.5 ($108) beat Fable 5.1 ($417). Turns and thinking do not track repair; edit size does (ρ=0.69).
- **Iterations.** Most 3-iteration runs keep π0. The revert rule fired after 18% of edited iterates.
- **Failure taxonomy.** Placement/insertion misalignment is 49% of failed held-out objects. Planning/IK refusals separate the models.

### Cited Findings

**Finding 5: physical reasoning**
- Program structure: "human policies frequently make geometric structure explicit through repeated perception and re-registration, intermediate waypoints, and dedicated motion-planning stages … In contrast, self-learning agents more often use verification, retry, and recovery around coarser manipulation steps. They can reuse motions containing useful geometric structure, but are less consistent at reconstructing why that structure is necessary when generating or modifying the policy themselves." — [arXiv §5.3](https://arxiv.org/html/2611.09030v1#S5.SS3.SSS0.Px2)
- Syringe Packing: "The robot must carry a 150 mm syringe through a 55 mm opening … The human policy represents these dependencies explicitly with a collision world, held-object registration, collision-aware waypoints, and orientation-constrained insertion … none of the agent runs without expert skills independently constructed an equivalent collision representation, and 17 of 19 initial self-written policies carried or released the syringe flat over the opening. Feedback often allowed agents to recognize the resulting errors and eventually adopt heuristics such as reorienting above the lid and descending vertically, but they still tended to encode these fixes as clearance constants, staging heights, and retries rather than as a general collision-aware model." — [arXiv §5.3](https://arxiv.org/html/2611.09030v1#S5.SS3.SSS0.Px2)
- Program-structure data (Figure 8, Syringe Packing):
  - The human graph has `collision_world`, `hand_map`, `mate`, `carry_plan`, `insert_plan`.
  - The GPT-6 Astra (A) and Fable 5.1 (F) programs have none of these steps. Astra "runs this block twice".
  - Held-out after two rounds: Astra 45%, Fable 60%.
  - Source: [project page `structure.json`](https://graph-robots.github.io/agentic-self-learning/)
- Example "fix as written" (Opus 5, Syringe Packing, iteration 1, `scripts/transport/post_through_hole.py`). It adds constants `carry_clearance_m: float = 0.060`, `tip_below_rim_m: float = 0.005`, `min_hand_above_lid_m: float = 0.030`, `flat_release_m: float = 0.045`, `min_hang_m: float = 0.040`, `max_hang_m: float = 0.110` and `upright_cos: float = 0.90`. Page caption: "The agent's "collision model" is a stack of clearances." — [project page `f5_case.json`](https://graph-robots.github.io/agentic-self-learning/)
- Figure 9 caption: "Human motion plan (blue) considers a collision free spot (B) to reorientate gripper, while agent plan (red) has limited room to reorientate." — [arXiv Figure 9](https://arxiv.org/html/2611.09030v1#S5.F9)
- Link to planner refusals: "four of the five models that stall on Tool Hanging stall where a collision-aware planner refuses their grasp or path (Finding 5); GPT-6 Astra stalls at the hook (85% of its @2 Tool Hanging failures are placement)." — [arXiv I.3](https://arxiv.org/html/2611.09030v1#A9.SS3)

**Cost and spend vs success**
- Table 20 (per setting: runs / sessions / input tokens M / output tokens M / cost USD / simulator hours / episodes) — [arXiv Table 20](https://arxiv.org/html/2611.09030v1#A8.T20)
  - Opus 5 xhigh: 25 / 62 / 194 / 3.4 / $292 / 669 / 1,000
  - Opus 5 high: 25 / 47 / 138 / 2.3 / $193 / 520 / 718
  - Opus 5 low: 25 / 49 / 148 / 2.3 / $199 / 641 / 714
  - DeepSeek V4: 25 / 56 / 165 / 6.0 / $33 / 599 / 996
  - Sonnet 5: 25 / 56 / 199 / 3.7 / $112 / 806 / 978
  - Kimi K3: 25 / 78 / 197 / 3.4 / $198 / 828 / 1,083
  - Fable 5.1: 25 / 59 / 97.9 / 3.6 / $417 / 1,045 / 1,049
  - GPT-6 Astra: 25 / 55 / 53.1 / 0.4 / $115 / 550 / 998
  - Opus 5.5: 25 / 49 / 107 / 1.8 / $108 / 932 / 772
  - GPT-6 Sol: 25 / 88 / 71.1 / 0.7 / $33 / 562 / 1,140
  - Table 1 total: 250 runs, 600 sessions, $1,700, 7,152 simulator hours.
  - Feedback study: 200 runs, 957 sessions, $3,187, 7,166 simulator hours.
  - Skill library: 50 runs, 325 sessions, $747, 1,563 simulator hours.
  - Superseded passes and dropped arms: 131 runs, $1,923.
  - Total: 631 runs, 2,459 sessions, 5,775M input / 99.7M output tokens, $7,557, 17,910 simulator hours, 27,620 episodes.
- "Spend does not track success: Opus 5, high and Opus 5.5 each cost less than half as much as Fable 5.1 and end above it at @2 in Table 1 (81% and 77% against 64%)." — [arXiv H.1](https://arxiv.org/html/2611.09030v1#A8.SS1)
- Cost driver: "Input tokens, mostly cache reads of the session's growing context, outnumber output tokens more than twenty-fold in every setting, and cost follows the rates more than the token counts". Fable 5.1 is priced at $10/$0.25/$20/$50 per M tokens (input/cache read/cache write/output) vs Opus 5 at $5/$0.5/$10/$25 — [arXiv H.1 / Table 21](https://arxiv.org/html/2611.09030v1#A8.T21)
- Total LLM spend: $36,456.13, comprising:
  - Table 1: $1,700.03;
  - feedback study: $3,186.60;
  - skill library: $747.42;
  - superseded: $1,923.12;
  - pilot: $22,462.13;
  - curriculum: $6,436.83.
  - Source: [arXiv Table 22](https://arxiv.org/html/2611.09030v1#A8.T22)
- Compute: "Including pilot studies, we use 17,900 GPU-hours on NVIDIA RTX PRO 6000 Blackwell GPUs and 2,700 GPU-hours on NVIDIA A100 with in total 27,600 coding agent rollouts with an estimation of $70,000 computing cost. The study takes 2,500 coding agents editing sessions with $36,500 for LLM inference cost." — [arXiv §4](https://arxiv.org/html/2611.09030v1#S4)
- Sessions: "The median session lasts 3.0 to 11.8 minutes (DeepSeek V4: 29.0), far below the 2-hour limit, and takes 31–47 turns in Claude Code (Codex: 22 and 28 tool actions)." — [arXiv G.4](https://arxiv.org/html/2611.09030v1#A7.SS4)
- Fix sessions: "Most settings spend at most 14% of their sessions repairing a proposal the guard or validator rejected or a program that crashed in preflight … Kimi K3 (21%) and GPT-6 Sol (32%) spend the most … Producing a program that loads is thus a hurdle separate from the behavioral repair that the gain measures." — [arXiv G.4](https://arxiv.org/html/2611.09030v1#A7.SS4)
- Simulation time: "Syringe Packing and Cable Routing take most of the simulator time although they contribute fewer than half of the episodes" — [arXiv H.2](https://arxiv.org/html/2611.09030v1#A8.SS2)

**Iterations, stopping, reverts, selection** — [arXiv F.1–F.3, Table 16](https://arxiv.org/html/2611.09030v1#A6.T16)
- Revert rule:
  - "compares each training batch with the incumbent … lexicographically on per-object success rate, failed episodes that reached the goal geometry, median closest approach to the goal, and grasps that carried the object, each with a hysteresis margin … a batch in which every episode aborted is always a regression."
  - "We add the rule because in pilot runs sessions told that their last edit had regressed still built on it."
  - "It fires after 18% of edited iterates (42% of these on success rate, 35% on closest approach, 21% on all-abort batches)". Per task: Syringe Packing 37%, Cable Routing 19%, Tool Hanging 15%, Gear Meshing 9%, USB-C 5%.
- Stopping:
  - "Of the 3-iteration runs, 54% stop at the cap and 46% on the target, 36% of all runs already at k=0."
  - "The 6-iteration runs … 76% stop at the cap, 22% on the target (5% at k=0) and 2% after two perfect training batches."
  - Limits: "The spend and wall time are runaway ceilings, not budgets" ($60 and 120 h per run; most K=6 runs 30 h).
- Kept iterate: "It is π0 in 70% of the 3-iteration runs … The 6-iteration runs keep π0 in 34% of runs".
  - "Nearly every Gear Meshing and Cable Routing run meets its target (92% and 96%), mostly with π0, and carries that reading forward, so these columns of Table 1 largely measure the zero-shot program."
- Why validation, not training, selects: "Since the report describes exactly the training episodes, selecting on them rewards edits fitted to those layouts, so we moved stopping and selection to five validation instances the agent never sees" — [arXiv F.4](https://arxiv.org/html/2611.09030v1#A6.SS4)
- Guard and preflight — [arXiv C.3](https://arxiv.org/html/2611.09030v1#A3.SS3)
  - "The guard rejects 9% of first proposals, never for a withheld tool or an unshipped skill: every rejection is for a tool name computed at run time … every rejected proposal passes after one fix round."
  - "3% of preflights crash … fix sessions repair 88% of them".

**Failure taxonomy (Appendix I)** — [arXiv I.1–I.3](https://arxiv.org/html/2611.09030v1#A9)
- Ten categories (Table 23):
  - P Perception
  - G Grasp miss/loss
  - K Planning/IK refusal
  - T Reach/tracking/transport
  - A Placement/insertion misalignment
  - R Release/goal-clause
  - S Self-check abort
  - B Program bug/tool misuse
  - U Step budget
  - I Infrastructure/simulator
- Precedence: outcome first, then the error text of the raising node, then a self-check abort, then the unmet goal clause. "Of the final programs' failed objects, 47% are assigned by the goal clause, 36% by an error message and 18% by the outcome or end node."
- Shares, "All" final programs (Table 24): P 8, G 6, K 13, T 5, A 49, R <1, S 7, B 1, U 10, I 1. "Placement is 49% of all failures and the largest category everywhere except Tool Hanging; 93% of it comes from programs that finish without an error while the object is misplaced."
- Per task (Table 24):
  - Tool Hanging: K 45, A 36, T 13.
  - Syringe Packing: A 43, U 20, P 15, G 14.
  - Gear Meshing: A 67, P 17, S 9.
  - USB-C: A 36, K 18, G 17, S 9, U 9, B 5.
  - Cable Routing: A 69, S 20.
- From @0 to @2 (pooled): "perception (11→7%), grasp (13→11%), reach (9→5%) and program-bug failures (3→0%) shrink while placement (31→39%) and step budget (8→14%) grow: improved programs fail later in the task … Both growing categories mostly carry no error message, so their cause must be traced back from intermediate outcomes, the attribution problem of Finding 3."
- By model: "Planning refusals, flat at 16% pooled, separate the models. The three Opus 5 rows, Fable 5.1 and Opus 5.5 cut them to at most 6% at @2 … GPT-6 Astra cuts them as well (to 6%) but trades them for grasp failures (13→32%). DeepSeek V4, Sonnet 5, Kimi K3 and GPT-6 Sol have 16–35% at @2 … For DeepSeek V4, feedback repaired the perception behind 70% of its @0 Tool Hanging failures only to expose planning refusals behind all of its @2 ones."
- Feedback study vs Table 1: "The feedback study's kept programs fail at placement more often (63%) than Table 1's @2 programs (39%) and never at the grasp."

### Inferences
- **Rule: ship collision-world reconstruction, held-object registration and held-object motion planning as library skills.** In the paper these exist as `reconstructing-collision-worlds`, `registering-held-objects`, `planning-held-object-motion` and `executing-held-object-motion`. No agent run without expert skills built such a representation itself.
- **Rule: lint agent edits for "constants + retries" patches.** New numeric clearance/offset parameters and retry loops added in response to geometric failures signal a local patch, not a model. This should prompt a structural suggestion (use the planner with the held object attached).
- **Rule: track failure categories per round.** A shift from P/G/T to A/U means programs fail later and need better intermediate reporting, not more episodes.
- **Budget:** a full Table-1-like model sweep (10 settings × 5 tasks × ~5 runs × 3 iterations) cost about $1,700 in tokens and 7,152 simulator-hours. Simulator time, not tokens, dominates wall-clock.

### Gaps
- Cost per successful task-solve or per percentage point is not reported. Only totals per setting are.
- No analysis of how many iterations beyond 6 would help. The curriculum study runs 10/16 iterations but does not report iteration-count ablations.

---

## Q7. Stated recommendations, limitations, released code, and the exact harness

### Takeaway
- **Recommendations.** The paper has no recommendations section. Its stated takeaways are in §1 and §6 ("better structures of skills, feedback, and state representations" plus stronger models).
- **Limitations.** Only prompting/harness variation (not studied), a model snapshot, simulation-only, no human-in-the-loop, and uncluttered Level-1 tasks.
- **Harness.** Fully specified: sealed workspace, fresh Claude Code/Codex session per iteration, `./validate.sh` as the only shell command, `workflow/` as the only editable directory, `sim.check_success` and privileged `sim.*` readers withheld, a static guard, preflight, a revert rule, and validation-based selection.
- **Released code.** Apache-2.0 repo and CC BY 4.0 traces are released. The README's default loop differs from the paper's protocol in session handling and iterate selection.

### Cited Findings

**Stated takeaways and limitations**
- "Our results further suggest that progress in agentic robot self-learning comes from the better structures of skills, feedback, and state representations and the learned physical reasoning ability from the underlying models." — [arXiv §1](https://arxiv.org/html/2611.09030v1#S1)
- "Across these factors, a successful self-learning loop depends on how effectively agents attribute failures, reason task-relevant spatial and geometric structure, and selectively restructure code to improve policies." — [arXiv abstract](https://arxiv.org/html/2611.09030v1)
- "The remaining gap is concentrated in agents' ability to interpret physical interaction into task-relevant reasoning and policy changes, particularly for spatial reasoning, manipulation planning, and collision-aware motion planning." — [arXiv §6](https://arxiv.org/html/2611.09030v1#S6)
- Limitations, verbatim: "This study does not cover the full range of conditions that may affect agentic robot self-learning, such as prompting strategies and harness configurations … Our model comparison is also necessarily a snapshot in time … We focus on simulation to enable repeatable evaluation, leaving sim-to-real transfer and adaptation to real-world feedback as important next steps … Finally, we do not consider human-in-the-loop self-learning". Also: "this study primarily considers Level-1 VABAR tasks with uncluttered environments and relatively simple motions." — [arXiv §6](https://arxiv.org/html/2611.09030v1#S6)
- Scope: "We assume access to a reliable physics simulator … do not study sim-to-real transfer or generalization to new embodiments." — [arXiv §3](https://arxiv.org/html/2611.09030v1#S3)
- Split coverage: "the comparisons of Tables 1, 2 and 3 stay paired, but every task's absolute held-out level includes instances beyond the training draws." Example: "7 of the 10 held-out wrenches are offset 8–18 mm" while training wrenches are offset at most +2.9 mm — [arXiv A.3–A.4](https://arxiv.org/html/2611.09030v1#A1.SS4)
- Simulator: tasks are "RoboSimStudio task document[s]". The paper text does not name Newton or Isaac — [arXiv A.1](https://arxiv.org/html/2611.09030v1#A1.SS1)

**Exact harness**
- Claude Code call: `claude -p "Follow INSTRUCTIONS.md in this directory." --output-format json --max-turns 80 --allowedTools "Read,Edit,Write,Grep,Glob,Bash(./validate.sh:*),Bash(echo:*),Bash(mkdir:*)" --model <id>`. Kimi K3 and DeepSeek V4 run in the same CLI via OpenRouter's Anthropic-compatible endpoint — [arXiv Table 18](https://arxiv.org/html/2611.09030v1#A7.T18)
- Codex call: `codex exec --json --skip-git-repo-check -s danger-full-access -C <workspace> -o <transcript>/last_message.txt -m <id> -c model_reasoning_effort="xhigh" "Follow INSTRUCTIONS.md in this directory. AGENTS.md states the rules."` — [arXiv Table 18](https://arxiv.org/html/2611.09030v1#A7.T18)
- Limits and sampling: "2 h wall clock per session; turn cap --max-turns 80 for Claude Code, none for Codex"; "temperature and top-p not set (provider default)"; context "1M tokens for the Claude models, 200k for Kimi K3, DeepSeek V4" — [arXiv Table 18](https://arxiv.org/html/2611.09030v1#A7.T18)
- Sandbox: "Claude Code runs with a deny list that blocks reading, listing and searching the simulator, the harness, the skill sources and all run outputs (the whole home directory), and with shell access limited to ./validate.sh (plus echo and mkdir). The Codex CLI cannot start its own sandbox on our machines, so its AGENTS.md states the same rules and off-limits paths, and the harness audits every command and file change of each session for those paths afterwards; no command or file change named one." — [arXiv C.3](https://arxiv.org/html/2611.09030v1#A3.SS3)
- Prompt:
  - "the whole prompt is its instruction file INSTRUCTIONS.md: the session's command-line prompt (Table 18) only points to that file, and we add no system prompt."
  - Templates: `generate_brief.md`, `improve_freeform.md`, `fix_validation.md` (after a guard rejection), `fix_preflight.md` (after a preflight crash).
  - Source: [arXiv D / D.1](https://arxiv.org/html/2611.09030v1#A4.SS1)
- Workspace files and sizes (a Fable 5.1 Tool Hanging run): "126 KB: the workflow-format primer WORKFLOW_FORMAT.md (6.7 KB), the tool contract SKILLS.md (31 KB), the skill catalog SKILL_LIBRARY.md (21 KB), six tool-bundle manuals (30 KB) and the validator's surface skills.lock.json (37 KB), next to the 28 shipped skill bundles." Also present: FEEDBACK.md, `history/kNNN.diff` and `history/kNNN.reverted.diff` — [arXiv D.2](https://arxiv.org/html/2611.09030v1#A4.SS2)
- Tool-bundle manuals: "`curobo.md, curve.md, geometry.md, grounding-dino.md, sam3.md, vlm.md`"; "Their argument names, units, return shapes and gotchas are here and nowhere else — read the one for any bundle you call before you call it." — [arXiv D.2–D.3](https://arxiv.org/html/2611.09030v1#A4.SS3)
- Withheld tools: "`sim.check_success` and the privileged `sim.*` state readers are withheld from every run, since the goal is what the agent has to learn."
  - Extra task tools were "admitted after an audit found they read no privileged state"; "three skills call withheld simulator tools and never ship".
  - Source: [arXiv B.2–B.3](https://arxiv.org/html/2611.09030v1#A2.SS2)
- Slots: `{{perception}}` = vision, `{{privileged}}` = none, `{{update_mode}}` = freeform.
  - Layout note, verbatim: "Each training episode is a DIFFERENT layout of this task, and the policy is scored afterwards on ten further layouts it never sees … Locate everything that can move with perception at run time: a coordinate read off this feedback fits the one layout it was measured in, and a policy built on such coordinates fails the rest."
  - Source: [arXiv Table 13](https://arxiv.org/html/2611.09030v1#A4.T13)
- Guard: "accepts an improve session's proposal only if every tool it names … is on the tier's allowlist, no edited script computes a tool name at run time, every subgraph label names a shipped skill or marks the subgraph as the agent's own, and ./validate.sh passes." — [arXiv C.3](https://arxiv.org/html/2611.09030v1#A3.SS3)
- Preflight:
  - "separates a policy that cannot run from one that runs and fails … Capped at 1,500 steps, the preflight costs a broken program one short episode instead of a scored batch of identical failures."
  - The fix brief says: "Fix the calls themselves rather than wrapping them in `try`/`except` — a swallowed error becomes a silent wrong answer, which costs a whole iteration to find."
  - Source: [arXiv C.3, Listing 5](https://arxiv.org/html/2611.09030v1#A3.SS3)
- History trust rule in the workspace block: "When the feedback shows a score drop after an iteration, read that iteration's diff: reverting it in `workflow/` is a legitimate change, and the diff — not any summary of it — is what to trust about what changed." — [arXiv Listing 6](https://arxiv.org/html/2611.09030v1#A4.SS2)
- LOOP NOTICE: "the harness has already reset `workflow/` to an earlier, better-scoring iteration: the feedback describes the policy that regressed, not the one you are editing … do not re-apply the undone edits as they were." — [arXiv Listing 3](https://arxiv.org/html/2611.09030v1#A4.SS1)

**Released code and data**
- Repo: "A coding agent writes a robot policy, runs it in simulation, reads what happened, and rewrites the policy. This repository is that loop, for any RoboSimStudio task, with the simulation feedback the paper studied as a setting you choose." License Apache-2.0. Feedback config: `form` (`state`, `relations`, `visual`, or `[]`), `spatial` (`positions`, `frames`, `parts`), `granularity` (`episode`, `motion`, `semantic`); "The default is the condition the paper found most useful." — [repo README](https://github.com/graph-robots/agentic-self-learning)
- Quickstart:
  - `git clone https://github.com/robosimstudio/robosimstudio.git`
  - `git -C robosimstudio checkout 87b5e32`
  - `uv run asl-run --config examples/cube_in_tray/config.yaml --set execution.gpu=0`
  - Default agent: "`agent.kind` is `claude_code` (the default, Claude Opus 5.5) or `codex`".
  - Source: [repo README](https://github.com/graph-robots/agentic-self-learning)
- Repo loop differs from the paper's protocol:
  - The README says "The same agent session resumes, reads the feedback, edits the policy" and "Both work in the same workspace and resume one session for the whole run".
  - It also says "The run stops after a set number of iterations, after two perfect training batches in a row, or at a cost limit. It delivers the iterate with the best training score".
  - The paper's protocol uses a fresh session per iteration ("keeps no conversation from earlier sessions") and selects on 5 unseen validation instances.
  - Source: [repo README](https://github.com/graph-robots/agentic-self-learning) vs [arXiv C.1, F.4](https://arxiv.org/html/2611.09030v1#A6.SS4)
- Safety note in the README: "Neither is a sandbox: the check reads the policy without running it, but every batch runs it with your privileges, so a model you do not trust needs OS-level isolation (a container or VM) around it." — [repo README](https://github.com/graph-robots/agentic-self-learning)
- Traces: "591 runs: study 345, superseded study passes 72, pilot 125, paper_table 34, r2s2r 12, probe 3"; "agent sessions 2771"; "sessions with a full step-by-step trace 1625"; "scored rollouts 34,786"; CC BY 4.0. Each run has "what the agent was told, what it was shown, what it wrote, what that program did and, where the log survives, every step it took" — [HF dataset card](https://huggingface.co/datasets/keplerccc/agentic-robotics-coding-traces)
- Page note: "the per-step poses the clips were rendered from are not in the release." — [project page](https://graph-robots.github.io/agentic-self-learning/)

### Inferences
- **Directly adoptable harness rules** for the team's Isaac Lab loop:
  1. Fresh session per iteration, with a report-embedded history plus exact diffs; mark the previous rationale "unverified".
  2. A revert-to-incumbent rule with a LOOP NOTICE.
  3. Validation-based selection on layouts the agent never sees.
  4. A short preflight episode with a separate fix session for program errors (no `try/except` swallowing).
  5. A static guard: literal tool names only, allowlisted tools, `workflow/` as the only editable directory.
  6. The success checker and privileged readers withheld; every task tool audited for privileged reads.
  7. A layout note warning against coordinates copied from feedback.
- **If the team reuses the released repo,** check whether its defaults (resume one session; select on training score; stop after two perfect training batches) can be set to the paper's protocol. The paper itself found training-based selection rewards layout-fitted edits. I did not verify the config options.

### Gaps
- I did not read the repo's `docs/guide/*.md` (e.g., "how this relates to the paper's runs") or the `asl/feedback/` renderer code.
- No released dexterous-hand or Isaac Lab task. The repo targets RoboSimStudio tasks (example: cube in tray).

---

## Q8. "Converting information into policy updates is the bottleneck": exact quotes and evidence

### Takeaway
The paper's central claim:
- abstract: "the bottleneck is often not the access to sufficient information, but interpreting it into the right policy update";
- introduction and project page: "self-learning is limited less by the availability of useful information than by the agent's ability to turn the information into effective policy updates".

Five lines of evidence support it:
1. Same feedback, divergent repair across models (Finding 1).
2. World-frame state has all the information but loses to object-frame and part-annotated wording of the same information (Finding 4), and report length is uncorrelated with success.
3. Agents edit where failures show rather than where they were decided (Finding 3).
4. Agents recognise collision errors but patch with constants (Finding 5).
5. Agents patch inherited structure rather than restructure (Finding 6).

### Cited Findings
- Abstract, verbatim: "The experiment data suggests that the bottleneck is often not the access to sufficient information, but interpreting it into the right policy update. Across these factors, a successful self-learning loop depends on how effectively agents attribute failures, reason task-relevant spatial and geometric structure, and selectively restructure code to improve policies." — [arXiv abstract](https://arxiv.org/html/2611.09030v1)
- Introduction, verbatim: "Across these studies, we find that self-learning is limited less by the availability of useful information than by the agent's ability to turn the information into effective policy updates. More execution feedback is not necessarily more useful: feedback is most effective when aligned with semantically meaningful policy decisions rather than reported at the finest temporal resolution. Similarly, world-frame states contain all the information needed for manipulation, yet agents often fail to recover task-relevant object-relative and functional relationships unless these are made explicit. Even when agents identify local geometric errors, they often struggle to translate them into coherent collision-aware motion plans." — [arXiv §1](https://arxiv.org/html/2611.09030v1#S1); the same sentence is quoted on the [project page](https://graph-robots.github.io/agentic-self-learning/)
- Research question: "what determines whether an agent can interpret physical interaction and convert it into effective robot-policy improvement?" — [arXiv §1](https://arxiv.org/html/2611.09030v1#S1)
- Evidence 1 (same information, different update):
  - "Several models begin from nearly identical initial success rates but diverge after receiving the same execution feedback" (43–45% → 46–74%).
  - Edit outcomes: DeepSeek V4, Sonnet 5 and GPT-6 Astra had 0 edits that both fixed the targeted failure and raised success, vs 4/17 for Opus 5 and 5/16 for Fable 5.1.
  - Source: [arXiv §5.1](https://arxiv.org/html/2611.09030v1#S5.SS1); [project page `edit_outcomes.json`](https://graph-robots.github.io/agentic-self-learning/)
- Evidence 2 (information present but not used):
  - "information completeness alone is insufficient, and agents can possess the necessary coordinates yet still fail to derive the spatial relationships needed for manipulation" ([arXiv §5.3](https://arxiv.org/html/2611.09030v1#S5.SS3.SSS0.Px1)).
  - "what helps is which quantities a report makes explicit and at which unit (Findings 3 and 4), not how much it says"; rank correlation of length with success is 0.24 ([arXiv E.5](https://arxiv.org/html/2611.09030v1#A5.SS5)).
- Evidence 3 (attribution): "In Tool Hanging, the per-episode agent repeatedly attributed failure to the final reaching stage and modified that part of the policy, reaching only 7% held-out success. The observed miss, however, originated from an earlier incorrect estimate of the wrench ring." — [arXiv §5.3](https://arxiv.org/html/2611.09030v1#S5.SS3)
- Evidence 4 (recognised but mis-encoded): "Feedback often allowed agents to recognize the resulting errors … but they still tended to encode these fixes as clearance constants, staging heights, and retries rather than as a general collision-aware model." Kitchen: "The agent repeatedly identifies the tab grasp as the source of failure, but modifies its reaching and retry behavior rather than adopting a more robust grasp." — [arXiv §5.3](https://arxiv.org/html/2611.09030v1#S5.SS3.SSS0.Px2); [arXiv J.2](https://arxiv.org/html/2611.09030v1#A10.SS2)
- Evidence 5 (more effort does not convert information better): "Repair is thus not bought with more turns or thinking". Thinking per round ρ=0.09 with gain vs edit size ρ=0.69 — [arXiv G.4](https://arxiv.org/html/2611.09030v1#A7.SS4)
- Evidence 6 (path dependence): "agents tend to preserve and patch policy structure inherited from earlier stages rather than fundamentally reorganize it" — [arXiv §1](https://arxiv.org/html/2611.09030v1#S1)

### Inferences
- **Practical reading for the team:** spend design effort on the "information → edit" transducer, not on logging more:
  - report units aligned with the program's own decisions (nodes);
  - pre-computed task-frame and part-frame quantities;
  - an explicit statement of the goal clause;
  - library skills that embody geometric models (collision world, held-object planning), so that fixes can be structural;
  - a model chosen for repair ability.
- **Rule:** before adding a new feedback channel, ask whether it makes a decision-relevant quantity explicit at the unit of a program decision. If it only adds raw data the agent must transform, the paper's evidence says it will not help and may hurt (state-only 11% < outcome-only 19%).

### Gaps
- The claim is supported by the ablations' pattern, not by a direct causal test (e.g., giving the agent the correct diagnosis and measuring the edit quality). The paper does not run such an oracle-diagnosis arm.

---

## Q9. Corrections and refinements to the team's earlier Q2 notes (listed_projects_graph_robots_embodiedswe_rsi.md)

### Takeaway
The earlier notes are mostly accurate. The following points are wrong, ambiguous or missing:
1. The "Opus 5 74% vs Opus 5 high 81%" conflict resolves cleanly.
2. The coverage percentages are equal-split credit, not "first solves".
3. The feedback-study numbers come from a different protocol than Table 1: no expert skills, 6 iterations, kept iterate.
4. The curriculum's VABAR tasks include Level-2 variants.
5. The expert-skill effect on zero-shot (3% → 45%) was missing.
6. The released repo's default loop differs from the paper's protocol.

### Cited Findings
- **Resolved conflict.**
  - The project page's "Opus 5 … 74%" is the "Opus 5, xhigh" row: the page data labels `{"label":"Opus 5", …"id":"opus5_xhigh"}` with overall [45,64,74].
  - "Opus 5, high" is a separate row (41/62/81) and "Opus 5, low" another (57/67/74).
  - The authors read the three as "three samples of one model, not a sweep of reasoning effort".
  - Source: [project page `models.json`](https://graph-robots.github.io/agentic-self-learning/); [arXiv G.3](https://arxiv.org/html/2611.09030v1#A7.SS3)
- **Coverage method.**
  - Not "which ingredient first solves a case". The page says: "The 73 cases, each split equally among the levers that solve it … A case solved several ways is credited to each route equally."
  - The figure caption says "For VABAR Level-1 test cases solved by the human policy with Opus 5, improvements come progressively with the earlier findings".
  - Source: [project page](https://graph-robots.github.io/agentic-self-learning/); [arXiv Figure 11](https://arxiv.org/html/2611.09030v1#S6.F11)
- **Protocol of Tables 2/3.**
  - The earlier notes present "Zero-shot π0 at k=0, then feedback rounds @1 and @2" as the iteration protocol. That holds only for Table 1.
  - The feedback study (Tables 2/3) runs "6 (k=0,…,5)" iterations and reports "held-out success of the kept iterate". It uses Opus 5 xhigh with library 𝒮0+𝒮g (no 𝒮τ).
  - Source: [arXiv Table 11](https://arxiv.org/html/2611.09030v1#A3.T11); [Table 10](https://arxiv.org/html/2611.09030v1#A2.T10)
- **Tasks.**
  - The earlier notes say "The 9 tasks are 5 VABAR Level-1 tasks … and 4 MimicGen tasks".
  - Correct for the 9 distinct task names. But the curriculum study used "Tool Hanging (Level 2), Gear Meshing (Level 2), and USB-C Insertion (Level 1)". Its Tool Hanging L2 has "two wrenches, two hooks, and distractor tools" and Gear Meshing L2 has "three gears".
  - Source: [arXiv §5.4](https://arxiv.org/html/2611.09030v1#S5.SS4); [J.1.3](https://arxiv.org/html/2611.09030v1#A10.SS1.SSS3)
- **Missing in the earlier notes: the expert-skill effect.**
  - Opus 5 xhigh zero-shot overall: 3% without 𝒮τ (Table 2 "Initial policy") vs 45% with 𝒮τ (Table 1 @0). These come from different run sets.
  - The Opus 5 xhigh row of Table 1 is the skill-library study's +𝒮τ arm (E2_skills/human_full).
  - Source: [arXiv Tables 1–2](https://arxiv.org/html/2611.09030v1#S5.T2); [C.2](https://arxiv.org/html/2611.09030v1#A3.SS2); [HF dataset card](https://huggingface.co/datasets/keplerccc/agentic-robotics-coding-traces)
- **Missing in the earlier notes: the general skills are not all callable.** 27 general skills are callable on cuRobo tasks and 25 on OSC tasks — [arXiv B.3](https://arxiv.org/html/2611.09030v1#A2.SS3)
- **Refinement: "about 2×".** The earlier inference "about 2× overall held-out success over per-episode or world-frame reports" holds for per-episode (52 vs 25 = 2.1×). It overstates the world-frame gap (52 vs 30 = 1.7×) — [arXiv Tables 2–3](https://arxiv.org/html/2611.09030v1#S5.T3)
- **Refinement: "forbid privileged readers from the start".** The earlier inference recommends this as "a safer default". Overall, the curriculum slightly beat perception-only (52 vs 46) and was decisive on Threading (86 vs 2), so the evidence supports gating privileged-first rather than banning it — [arXiv Table 4](https://arxiv.org/html/2611.09030v1#S5.T4)
- **Missing: released-loop discrepancy.** The repo README's loop resumes one agent session and delivers "the iterate with the best training score". The paper uses fresh sessions per iteration and validation-based selection — [repo README](https://github.com/graph-robots/agentic-self-learning); [arXiv C.1](https://arxiv.org/html/2611.09030v1#A3.SS1)
- **Simulator.** Confirmed: the paper names only RoboSimStudio, with no mention of Newton or Isaac in the text. GPU: RTX PRO 6000 Blackwell + A100 — [arXiv §4, A.1](https://arxiv.org/html/2611.09030v1#A1.SS1)
- **Missing: run counts.** The earlier notes' "25 runs per setting" (Table 20) conflicts with the dataset card's per-task draws for GPT-6 Astra and Sol (2 and 1–2 per task) — [HF dataset card](https://huggingface.co/datasets/keplerccc/agentic-robotics-coding-traces)

### Inferences
- **Mixing protocols.** When the team quotes "52% with per-skill + part feedback" next to "74–81% for Opus 5 after two rounds", it is mixing two protocols (no-expert-skills/6-iteration kept iterate vs with-expert-skills/3-iteration best-of-k). These should not be compared directly.

### Gaps
- I did not verify the earlier notes' GaP, EmbodiedSWE and VABAR sections (Q3–Q5 of that file). They are outside this assignment's scope.
