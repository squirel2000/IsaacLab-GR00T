# Skill libraries, skill distillation, cross-task transfer and "graph of skills" retrieval (LLM agents + robot manipulation, 2023–2026)

Scope note: researched 2026-12-11. Dates are arXiv v1 submission dates unless stated. Numbers are copied from abstracts / paper tables as fetched; where only a search snippet or secondary summary was available this is flagged. "Findings" = what sources say; "Inferences" = my interpretation for an Isaac Lab / OpenArm+O6 / GR00T "Agentic Skills to Policy" pipeline.

---

## Q1. LLM-agent skill / experience libraries: what makes a skill reusable, and what does not?

### Takeaway
Skills help a lot when they are curated, focused (1–3 per task), procedural and verified; they help little or hurt when they are self-generated without verification, long/"comprehensive", or conflict with what the model already does well. Every library that reports strong transfer stores *verified, abstracted, executable or procedural* knowledge (code APIs, rules, workflows, strategies from successes and failures), not raw trajectories.

### Cited Findings
**Benchmarks of skills themselves (2026)**
- SkillsBench (arXiv 2602.12670, Feb 2026; NeurIPS 2026): 84–86 tasks, 11 domains, 7 agent-model configs, 7,308 trajectories, three conditions (no skills / curated / self-generated). Curated skills raise mean pass rate +16.2pp (24.3% → 40.6%); per-config gains +13.6 to +23.3pp. Self-generated skills: ≈ −1.3pp on average (Opus 4.6 +1.4pp, Codex/GPT-5.2 −5.6pp) — [SkillsBench HTML](https://arxiv.org/html/2602.12670v1); [abs](https://arxiv.org/abs/2602.12670)
- SkillsBench, number of skills per task: 1 skill +17.8pp; 2–3 skills +18.6pp (best); 4+ skills only +5.9pp. Skill length: Detailed +18.8pp, Compact +17.1pp, Standard +10.1pp, **Comprehensive −2.9pp** (only negative tier) — [SkillsBench HTML](https://arxiv.org/html/2602.12670v1)
- SkillsBench domain spread: Healthcare +51.9pp (34.2→86.1%), **Manufacturing +41.9pp (1.0→42.9%)**; Software Engineering only +4.5pp, Math +6.0pp. 16 of 84 tasks show negative deltas (e.g., taxonomy-tree-merge −39.3pp). Haiku 4.5 + skills (27.7%) beats Opus 4.5 without skills (22.0%) — [SkillsBench HTML](https://arxiv.org/html/2602.12670v1)
- SkillsBench failure analysis: self-generated skills are vague procedures, and on knowledge-heavy tasks models often don't realize they need guidance; long skills consume context without actionable content; skills conflict with the model's own approach on easy tasks; Codex often "acknowledges" a skill and then implements independently; early-injected skills lose influence in long trajectories — [SkillsBench HTML](https://arxiv.org/html/2602.12670v1)
- "How Well Do Agentic Skills Work in the Wild" (arXiv 2604.04323, Apr 2026): when the agent must retrieve from 34k real-world skills (no curated skill guaranteed), benefits shrink toward the no-skill baseline in the hardest settings; query-specific refinement recovers much of it (Terminal-Bench 2.0, Opus 4.6: 57.7% → 65.5%) — [arXiv 2604.04323](https://arxiv.org/abs/2604.04323)
- "An Empirical Study of Agent Skills' Downstream Utility" (arXiv 2610.08875, Oct 2026): 87 SkillsBench tasks, 9 configs, candidate corpus 37,596 skills. Skills helped some configs and hurt others on **36.78% of tasks**; standard relevance ranking misses more useful candidates; reranking by *how well a skill supports the operations the task requires* raised first-choice pass rate +4.35 to +5.80pp; ordering skills by a Stage Plan or Dependency DAG beats use-order, with the DAG's extra benefit concentrated in tasks given 5–6 skills; 17 authoring practices (executable procedures tied to error recovery, preserving task requirements, final-artifact checks) — [arXiv 2610.08875](https://arxiv.org/abs/2610.08875)

**Anthropic Agent Skills format**
- Agent Skills = folder with SKILL.md (+ scripts/resources); design principle is progressive disclosure: only name+description metadata is loaded up front, the SKILL.md body is loaded when relevant, bundled files only as needed — [Anthropic Engineering](https://www.anthropic.com/engineering/equipping-agents-for-the-real-world-with-agent-skills); [agentskills.io spec](https://agentskills.io/)
- Authoring guidance: `name` and `description` required in frontmatter; keep SKILL.md body under 500 lines and point to detail files like a table of contents — [Claude Platform Docs: best practices](https://platform.claude.com/docs/en/agents-and-tools/agent-skills/best-practices)

**Experience / skill libraries (2023–2026)**
- Voyager (arXiv 2305.16291, May 2023): executable-code skill library + automatic curriculum + self-verification; 3.3× more unique items, 2.3× longer distances, tech-tree milestones up to 15.3× faster; the learned library is reusable in a new Minecraft world to solve novel tasks from scratch — [arXiv 2305.16291](https://arxiv.org/abs/2305.16291)
- JARVIS-1 (arXiv 2311.05997, Nov 2023): multimodal memory of game experience; >200 tasks; ObtainDiamondPickaxe reliability ~5× prior SOTA (abstract gives no absolute rate, no isolated memory ablation number) — [arXiv 2311.05997](https://arxiv.org/abs/2311.05997)
- ExpeL (arXiv 2308.10144, AAAI-24): extracts natural-language insights + stores trajectories; abstract reports consistent gains with more experience, no numbers in abstract — [arXiv 2308.10144](https://arxiv.org/abs/2308.10144)
- AutoManual (arXiv 2405.16247, NeurIPS 2024): Planner + Builder agents maintain a structured *rule system* (case-conditioned prompting against hallucinated rules), Formulator compiles a manual; from one demo, ALFWorld 97.4% (GPT-4-turbo) / 86.2% (GPT-3.5-turbo) — [arXiv 2405.16247](https://arxiv.org/abs/2405.16247)
- Agent Workflow Memory (arXiv 2409.07429, Sep 2024): induces reusable workflows; +24.6% (Mind2Web) and +51.1% (WebArena) relative success; online AWM's advantage grows from +8.9 to +14.0 absolute points as train/test distribution gap widens (cross-task → cross-website → cross-domain) — [arXiv 2409.07429](https://arxiv.org/abs/2409.07429)
- SkillWeaver (web, arXiv 2504.07079, Apr 2025): agent proposes, practices and hones skills into executable APIs; +31.8% (WebArena) and +39.8% (real websites) relative; APIs from strong agents give weaker agents up to +54.3% — [arXiv 2504.07079](https://arxiv.org/abs/2504.07079)
- Dynamic Cheatsheet (arXiv 2504.07952, Apr 2025): persistent evolving memory of strategies/code snippets; GPT-4o Game of 24 10% → 99% after it stored a Python solver; Claude 3.5 Sonnet AIME accuracy more than doubled — [arXiv 2504.07952](https://arxiv.org/abs/2504.07952)
- ReasoningBank (arXiv 2509.25140, Sep 2025; ICLR 2026): distills strategies from **both self-judged successes and failures**; beats raw-trajectory and success-only workflow memories. Snippet-level numbers: WebArena +8.3/+7.2/+4.6 over memory-free across three backbones; SWE-Bench-Verified (Gemini 2.5 Flash) 34.2 → 38.8, steps 30.3 → 27.5; MaTTS adds ~3pp on WebArena — [arXiv 2509.25140](https://arxiv.org/abs/2509.25140); [Google Research blog](https://research.google/blog/reasoningbank-enabling-agents-to-learn-from-experience/) (the "16% fewer steps" figure appears only in secondary summaries — unverified)
- ACE, Agentic Context Engineering (arXiv 2510.04618, Oct 2025; ICLR 2026): context = evolving "playbook" updated by generation → reflection → curation; +10.6% agent benchmarks, +8.6% finance; matches top AppWorld production agent with smaller open model. Names two failure modes of prior memory methods: **brevity bias** (summaries drop domain insight) and **context collapse** (iterative rewriting erodes detail) — [arXiv 2510.04618](https://arxiv.org/abs/2510.04618)
- Memento (arXiv 2508.16153, Aug 2025): case-based memory with a learned case-selection policy (memory-augmented MDP); GAIA val 87.88% Pass@3, test 79.40%; case memory adds +4.7 to +9.6 absolute points on OOD tasks — [arXiv 2508.16153](https://arxiv.org/abs/2508.16153)
- Alita (arXiv 2505.20286, May 2025): minimal predefinition; agent generates reusable MCP tools; GAIA val 75.15% pass@1 / 87.27% pass@3 — [arXiv 2505.20286](https://arxiv.org/abs/2505.20286)
- Agent KB (arXiv 2507.06229, Jul 2025): cross-framework shared experience base; two-stage retrieval (workflows for planning, diagnostic fixes for feedback) + a **disagreement gate** so retrieved knowledge doesn't override reasoning; smolagents GAIA 55.2% → 73.9% (pass@3 vs baseline pass@1), OpenHands SWE-bench 24.3% → 28.3%; auto-generated experiences ≈ curated — [arXiv 2507.06229](https://arxiv.org/abs/2507.06229)
- SkillRL (arXiv 2602.08234, ICLR 2026): raw-trajectory memories are "redundant and noise-heavy"; distills experience into a hierarchical SkillBank (general + task-specific), cold-start SFT then GRPO, with library updated from failure analysis each validation epoch; reports ~14–15.3% over strong baselines on ALFWorld/WebShop/search tasks (number differs by version) — [arXiv 2602.08234](https://arxiv.org/html/2602.08234)

### Inferences
- The SkillsBench self-generated vs curated gap (≈ −1.3pp vs +16.2pp) is the strongest single piece of evidence that *writing* skills is not enough; what turns experience into a useful skill is an explicit distill→verify→admit step (AutoManual's rule builder, ASPIRE's "validated fixes", ReasoningBank's success+failure contrast, SkillWeaver's practice/honing). So yes, a dedicated distillation step is needed — but it is a *curation/verification* discipline, not necessarily a new learning algorithm.
- Reusable skills in the strong results share four properties: (1) executable or procedural (APIs/code/rules), (2) parameterized over the thing that changes (website/entity/object), (3) verified by execution, (4) short and focused. The SkillsBench "comprehensive = −2.9pp" and "4+ skills = +5.9pp" results argue against monolithic per-task mega-skills.
- Manufacturing being the second-largest gain domain (+41.9pp) suggests domain-procedural knowledge (tolerances, sequences, checks) is exactly what skills carry well.

### Gaps
- ExpeL, JARVIS-1 abstracts give no isolated library/insight-transfer numbers; full-paper tables not fetched.
- No skill benchmark with physical-robot tasks was found (SkillsBench is software/knowledge work).

---

## Q2. Scaling failures: library bloat, retrieval failure, negative transfer

### Takeaway
There is now direct, quantitative evidence (2026) that flat skill libraries degrade with size, primarily because of *skill confusability/shadowing* and *implicit-routing collapse*, not context length; uncontrolled self-evolution can push performance below the no-skill baseline. Mitigations that work: explicit preselection, hierarchical routing, caps + outcome-driven retirement, operation-aware reranking, and structured (graph) retrieval.

### Cited Findings
- "When Single-Agent with Skills Replace Multi-Agent Systems…" (arXiv 2601.04748, Jan 2026): selection accuracy >90% at ≤20 skills, noticeable decline beyond ~30, ≈20% at 200 skills; fitted half-accuracy capacity κ = 91.8 (GPT-4o-mini) / 83.5 (GPT-4o), super-linear decay (R² > 0.97). With no confusable competitors accuracy stayed 100% at 20 skills; one confusable competitor per skill cut accuracy 7–30%, two cut 17–63% → **semantic confusability, not size per se, drives errors**. Hierarchical routing at ≥60 skills: 72–85% vs flat 45–63% (+37–40 pts for GPT-4o-mini, +9–10 for GPT-4o). Caveat: synthetic libraries, selection-only evaluation — [arXiv 2601.04748v2](https://arxiv.org/html/2601.04748v2)
- "More Skills, Worse Agents? Skill Shadowing…" (arXiv 2605.24050, May 2026; ICML 2026 / CAIS AgentSkills workshop): up to 21% drop going from a small helpful set to a 202-skill library (Haiku 4.5, Sonnet 4.6); **skill shadowing** (picking wrong skills) explains up to 68% of the degradation and is the only significant effect; context overhead not distinguishable from noise — [arXiv 2605.24050](https://arxiv.org/abs/2605.24050); [ICML listing](https://icml.cc/virtual/2026/77891)
- "Lost in Implicit Routing" (arXiv 2610.18522, Oct 2026): keeping SkillsBench golden skills fixed and adding 1,000 irrelevant skills, loaded-skill recall falls 73.6% → 27.4% and zero-load rate rises 9.3% → 51.6% ("skill routing collapse"); explicit selection from the same library keeps 73.9% recall; masking descriptions of irrelevant skills mostly restores loading → cause is semantic interference from descriptions + instruction interference when skill choice competes with task execution — [arXiv 2610.18522](https://arxiv.org/abs/2610.18522)
- "Library Drift" (arXiv 2605.19576, May 2026; ICML 2026): unbounded self-evolving accumulation drives agents *below their no-skill baseline* (retrieval degradation, false-positive injections, stagnation); a bounded active cap + outcome-driven retirement are the load-bearing fixes (MBPP+ hard-100 held-out pass@1 0.258 → 0.584 late-window mean over 100 rounds; premature retirement ablation −0.019) — [ICML listing](https://icml.cc/virtual/2026/77971); [alphaXiv abstract](https://www.alphaxiv.org/abs/2605.19576) (numbers from abstract snippets)
- SkillZip (arXiv 2608.05604): from 200 to 100K skills, similar-skill confusion rate of one baseline rises 8.5% → 48.2% (search-snippet figure, paper not fetched) — [arXiv 2608.05604](https://arxiv.org/pdf/2608.05604)
- Dynamic Agent Skills survey (arXiv 2607.10113, Jul 2026; TMLR): 124-paper audit; evidence-graded conclusions that **admission and repair** recur as important, verifier quality materially affects skill-aware RL, and flat retrieval can degrade as libraries grow; frames skill systems as "lifecycle-managed, verified, evolving artifact stores" (8-stage lifecycle, 10 update operators) — [arXiv 2607.10113](https://arxiv.org/abs/2607.10113)
- Negative transfer at task level: 16/84 SkillsBench tasks negative with curated skills; 36.78% of tasks have mixed help/hurt across configs — [SkillsBench](https://arxiv.org/html/2602.12670v1); [arXiv 2610.08875](https://arxiv.org/abs/2610.08875)
- ASPIRE (robotics) lists as a limitation that its library "can accumulate stale or redundant entries" — [ASPIRE project page](https://research.nvidia.com/labs/gear/aspire/)
- Trackable Skill Library Lifecycle Management / TrackRL (arXiv 2610.25126): tracks per-skill utility via randomized injection inside GRPO groups to drive admission/retirement (search-snippet description only) — [arXiv 2610.25126](https://arxiv.org/pdf/2610.25126)

### Inferences
- For a robotics team the relevant regime is not 10K skills but tens-to-hundreds of *highly confusable* skills (grasp_bottle vs grasp_mug vs grasp_cable_plug). The 2601.04748 confusability result predicts this is exactly where flat selection fails first, even at small library size.
- "Library keeps growing and selecting the right skill gets harder" is a documented, named failure (shadowing / routing collapse / drift). The cure is governance (dedup/merge, cap, retire by measured utility) + explicit preselection, before any fancy retrieval.

### Gaps
- A secondary source cites a controlled sweep "16–32 skills ≈96–98%, 64 → 92%, 128 → 78%, 256 → 64%", but I could not identify the primary paper; not used.
- No study found measuring skill shadowing for robot-control skill libraries specifically.

---

## Q3. Library learning / abstraction: how experience is compressed into parameterized abstractions

### Takeaway
Program-synthesis library learning (DreamCoder → Stitch → LILO) establishes the core mechanism: solve tasks → find sub-programs shared across solutions → refactor them into parameterized functions → document them → reuse them to solve harder tasks. LLM-era libraries (Voyager, SkillWeaver, ASPIRE, LRLL, SkillRL) apply the same loop with an LLM doing the abstraction and execution doing the verification.

### Cited Findings
- DreamCoder (arXiv 2006.08381): wake–sleep library learning — wake: solve tasks with current library; sleep: abstract common sub-programs into new library functions and train a neural search guide — [arXiv 2006.08381](https://arxiv.org/abs/2006.08381)
- Stitch (arXiv 2211.16605, POPL 2023): corpus-guided top-down synthesis of abstractions; 3–4 orders of magnitude faster and 2 orders less memory than DreamCoder's compressor, comparable or better compressivity; scales to hundreds of complex programs — [arXiv 2211.16605](https://arxiv.org/abs/2211.16605)
- LILO (arXiv 2310.19791, ICLR 2024): LLM-guided synthesis + Stitch compression + **AutoDoc** (LLM-generated names/docstrings from usage examples); documentation both improves readability and helps the synthesizer actually use learned abstractions; outperforms DreamCoder on string editing, scene reasoning, graphics (abstract has no numbers) — [arXiv 2310.19791](https://arxiv.org/abs/2310.19791)
- LRLL, Lifelong Robot Library Learning (arXiv 2406.18746, ICRA 2024): LLM agent with soft memory, self-guided exploration, a skill abstractor and a wake–sleep loop; in the sleep phase accumulated experiences are distilled into new skills; beats end-to-end and vanilla LLM baselines in lifelong tabletop sim; skills transfer to real world — [arXiv 2406.18746](https://arxiv.org/abs/2406.18746)
- SkillRL argues raw trajectories are redundant/noisy and distills them into a hierarchical skill bank that co-evolves with the RL policy — [arXiv 2602.08234](https://arxiv.org/html/2602.08234)
- ACE: itemized incremental "delta" curation of a playbook is proposed specifically to avoid context collapse from whole-document rewriting — [arXiv 2510.04618](https://arxiv.org/abs/2510.04618)

### Inferences
- The library-learning lesson for robot code: the abstraction unit should be the *sub-routine that recurs across solved tasks* (e.g., "approach object along affordance axis with force-guarded descent", "align plug to port by tactile-corrected search"), parameterized by object frame/keypoints/tolerances, and documented with name + contract. Per-task scripts are the "wake" artifacts; the "sleep" step (refactor, dedupe, document, re-verify) is what the pipeline currently lacks if each new task restarts.
- Compression is also the bloat cure: merging near-duplicates is literally what Stitch/LILO optimize.

### Gaps
- LILO / DreamCoder headline numbers are not in abstracts and were not fetched.
- No paper found that applies Stitch-style symbolic compression to robot control code bases.

---

## Q4. "Graph of skills": underlying principle and when graph retrieval beats flat retrieval

### Takeaway
The principle is old and sound: a skill is usable only where its precondition holds, and composing skills requires that one skill's effect satisfies the next skill's precondition (options framework initiation/termination; PDDL pre/effects; Konidaris' result that precondition+effect symbols are necessary and sufficient for planning). A skill graph makes these dependencies (requires/produces, specializes, conflicts, recovers-from) explicit, so retrieval returns a *dependency-closed bundle* instead of the top-k most similar texts. 2026 results show graph retrieval beats both full-library loading and flat vector retrieval, but the gains depend on edge quality, and the best variants verify or learn edges from execution.

### Cited Findings
**Theory**
- Options framework: an option = (initiation set I, intra-option policy π, termination condition β) — temporally extended actions on an SMDP — [Sutton, Precup, Singh 1999, AIJ](https://www.sciencedirect.com/science/article/pii/S0004370299000521)
- "From Skills to Symbols" (Konidaris, Kaelbling, Lozano-Pérez, JAIR 61, 2018): symbols representing the preconditions (initiation sets) and effects of an agent's skills are both **necessary and sufficient** for high-level planning; plan feasibility = each option's image lies within the next option's initiation set; extended to stochastic skills via distributions — [JAIR PDF](https://lis.csail.mit.edu/pubs/konidaris-jair18.pdf)
- Portable symbols (James, Rosman, Konidaris): separate agent-/object-centric *portable* symbols that transfer across tasks from problem-specific grounding learned per task — [PDF](https://cs.brown.edu/people/gdk/pubs/pal18_portable_symbols.pdf)
- Generative predicate invention (arXiv 2511.18203): learns symbolic skill abstractions with preconditions and add/delete effects so classical planners can compose them soundly — [arXiv 2511.18203](https://arxiv.org/html/2511.18203v3)
- Graph retrieval with Personalized PageRank (HippoRAG, arXiv 2405.14831, NeurIPS 2024): KG + PPR beats SOTA RAG by up to 20% on multi-hop QA; single-step matches iterative retrieval at 10–30× lower cost, 6–13× faster — [arXiv 2405.14831](https://arxiv.org/abs/2405.14831)

**Skill-graph systems for LLM agents (2026)**
- Graph of Skills, GoS (arXiv 2604.05333, Apr 2026): builds an executable skill graph offline from skill packages; retrieval = hybrid semantic-lexical seeds → **reverse-weighted Personalized PageRank** (to pull in prerequisites) → context-budgeted hydration. On SkillsBench + ALFWorld: **+43.6% average reward vs full-library loading, −37.8% input tokens**; across 200–2,000-skill libraries beats both full loading and vector retrieval on reward/token/runtime trade-off (Claude Sonnet, GPT-5.2 Codex, MiniMax) — [arXiv 2604.05333](https://arxiv.org/abs/2604.05333v2)
- SkillDAG (arXiv 2606.03056, Jun 2026; EMNLP 2026 Findings): skills depend on, conflict with, specialize and duplicate each other, and "the closest match may omit a prerequisite"; exposes a *typed* graph as an agent-callable tool (vector matches + typed neighbors + conflict signals) with a propose-then-commit protocol for **execution-backed edges**. Beats full-library, vector retrieval and GoS; **+14.3 points ALFWorld success**; ties on a second benchmark (ceiling); ranking stable when the pool grows 10× while the fixed pipeline degrades — [arXiv 2606.03056](https://arxiv.org/abs/2606.03056)
- CaSKG (arXiv 2608.25500, Aug 2026): edges calibrated by **counterfactual probes** (remove/substitute/reorder skills) + Bayesian smoothing; vs GoS, six-model macro ScienceWorld 72.62 → 80.50 and ALFWorld 80.01% → 86.79%, fewer env steps; best in all 12 model-benchmark combos — [arXiv 2608.25500](https://arxiv.org/abs/2608.25500)
- SE-GoS (arXiv 2609.08228, Sep 2026): graph as an index maintained from execution traces (add evidence-supported edges, remove "avoid" edges only after repeated successful co-use, down-weight unsupported semantic edges, rewrite poorly-ranked node descriptions). SkillsBench avg reward 52.4% → 59.4% after one round (beats full loading, vector retrieval, static GoS, SkillDAG); ~2/3 the tokens of full loading; held-out split 52.9% → 58.3%; more rounds don't help — [arXiv 2609.08228](https://arxiv.org/abs/2609.08228)
- GraSP (arXiv 2604.17870, Apr 2026): compiles retrieved skills into a task-specific DAG with typed precondition-effect / data / ordering edges, verifies each node, and uses five typed repair operators confined to the affected subgraph; best in all 48 model-split combos (8 LLMs; ALFWorld, ScienceWorld, WebShop, InterCode), up to +19 points over strongest baseline, up to 41% fewer env steps, 42.5% fewer input tokens than flat skill execution; production deployment +14.9pp on 387 live cases — [arXiv 2604.17870](https://arxiv.org/abs/2604.17870)
- HiSkill (arXiv 2607.25853, Jul 2026): hierarchical skill graph with skill nodes + AtomicOp nodes and typed edges for decomposition, temporal transition, compatibility, support and **recovery**; retrieves a compact subgraph + symbolic task state + active skill; beats SOTA with fewer tokens (no numbers in abstract) — [arXiv 2607.25853](https://arxiv.org/abs/2607.25853)
- Dependency DAG ordering of skills helps most when 5–6 skills are supplied — [arXiv 2610.08875](https://arxiv.org/abs/2610.08875)
- Hierarchical (tree) routing alone recovers much of the flat-selection collapse at ≥60 skills (72–85% vs 45–63%) — [arXiv 2601.04748v2](https://arxiv.org/html/2601.04748v2)

**Skill graphs in robotics**
- Skill Graph for robotic assembly (arXiv 2603.12649, Mar 2026; Yu, Huang, Chawla, Shi, Li, Liu): robot capabilities as **verb-based skills** linking verb/noun semantics to executable policies with preconditions, postconditions and evaluators, bridging symbolic planning and controllers — [arXiv 2603.12649](https://arxiv.org/abs/2603.12649)
- MoMaStage (arXiv 2603.08383, Mar 2026): Skill-State Graph so VLM skill chains respect the accumulated effects of earlier skills ("executability depends on accumulated effects, not only the current subtask") — [arXiv 2603.08383](https://arxiv.org/pdf/2603.08383)
- Boundary-Aware Policy Learning (arXiv 2611.32238, Nov 2026): agent-orchestrated systems fail at **handoff** when a learned policy is invoked outside its reliable start region ("handoff boundary" ≈ an initiation set); widening/defining that boundary and exposing it to the agent gives >26pp over the strongest baseline, 98.4% on randomized RoboTwin 2.0, −41.3% API cost, −37.5% execution time — [arXiv 2611.32238](https://arxiv.org/abs/2611.32238)

### Inferences
- **Why graphs win (mechanism):** flat retrieval ranks skills independently by similarity to the query, so it (a) misses prerequisites that are dissimilar to the query text, (b) cannot express conflicts/duplicates, and (c) returns confusable siblings (the shadowing failure). A typed graph turns selection into constrained search: seed by similarity, then expand along `requires/produces` edges (PPR or BFS), prune by `conflicts`, choose among `specializes` siblings by checking preconditions against the *current state*. In robotics the state check is the discriminator that text similarity lacks.
- **When graphs beat flat retrieval (evidence):** large libraries (≥ hundreds) and multi-skill tasks with prerequisites (ALFWorld/ScienceWorld long-horizon, SkillsBench multi-skill). Gains are largest when edges are verified from execution (SkillDAG, CaSKG, SE-GoS beat static GoS). When a task needs one skill or the benchmark is saturated, graphs only tie (SkillDAG's ceiling case).
- For a manipulation team, the robot-side analogue of edge verification already exists: precondition/postcondition checks as executable verifiers (GraSP node verification; assembly Skill Graph evaluators; handoff boundaries). The graph should be built from those contracts, not from LLM-asserted "relatedness".

### Gaps
- No head-to-head graph-vs-flat retrieval study on robot manipulation skill libraries was found; all quantitative graph-vs-flat numbers are from text/web/household-text benchmarks.
- GoS's absolute numbers vs vector retrieval are in the full paper (not fetched).

---

## Q5. Robotics skill libraries and cross-task / cross-object transfer

### Takeaway
2026 coding-agent robot systems reach ~99% on LIBERO-class benchmarks zero-shot or with a growing verified skill library, and their libraries do transfer to unseen tasks — but transfer is still modest on genuinely new long-horizon tasks (ASPIRE 31% vs 4%). Transfer across objects comes from object-centric parameterization (keypoints, affordance frames, object-relative segments), not from storing per-scene scripts.

### Cited Findings
**Agentic code skill libraries for robots**
- ASPIRE: Agentic Skills Discovery for Robotics (arXiv 2607.00272, Jun 2026; NVIDIA GEAR et al.): closed-loop execution engine with multimodal traces for failure localization and verified repair; growing library of **validated fixes** as transferable skills retrieved as in-context guidance; evolutionary search over programs. Up to +77% on manipulation under perturbation, +72% Robosuite bimanual handover, up to +32% long-horizon household; **zero-shot unseen long-horizon tasks 31% vs 4%** for prior methods; with Claude Opus 5.5, 99% avg on all 80 LIBERO-Pro tasks, 100% on representative Robosuite/BEHAVIOR-1K tasks; sim-learned skills reduce real-world programming effort across robots and APIs. Learning on a small debug split, reporting on disjoint held-out seeds. Limitations: fixed primitive API; stale/redundant entries accumulate — [arXiv 2607.00272](https://arxiv.org/abs/2607.00272); [project page](https://research.nvidia.com/labs/gear/aspire/)
- OpenRUA (arXiv 2610.02459, Oct 2026): off-the-shelf coding agent (Claude Code + Opus 5) with only terminal access to ROS 2 + docs: 99.0% CaP-Bench, 87.0% LIBERO-PRO zero-shot; agents spontaneously write metric perception from raw sensors in 96.80% of episodes, motion-control clients in 95.87%, closed-loop sensor-feedback programs in 50.13% — [arXiv 2610.02459](https://arxiv.org/abs/2610.02459)
- Teach-and-Grow Learning (arXiv 2608.17209, Aug 2026): training-free; finds subgoals shared across a few demos, expresses them as closed-loop **Skill Blocks**, stores verified behaviors in a Skill Library plus an Experience Memory of conditions and repairs; 99.9% mean on four LIBERO suites, 92.4% on seven LIBERO-Plus perturbation categories; taught blocks persist and improve related tasks — [arXiv 2608.17209](https://arxiv.org/abs/2608.17209)
- Agentic Robot (arXiv 2505.23450, May 2025): planner / VLA executor / verifier under a "Standardized Action Procedure"; verifier inspects third-person + wrist views to continue/retry/recover; LIBERO avg 79.6% (comparison margins differ between versions) — [arXiv 2505.23450](https://arxiv.org/html/2505.23450v2)
- DROC (arXiv 2311.10678, 2023): distills language corrections into a knowledge base retrieved by textual + visual similarity; transfers to new tasks and object instances; needs half as many corrections in round 1 vs direct LLM code generation and little/none after two iterations — [arXiv 2311.10678](https://arxiv.org/abs/2311.10678)
- BOSS (arXiv 2310.10021, CoRL 2023 oral): LLM-guided skill bootstrapping/chaining from primitives; better zero-shot execution of unseen long-horizon household tasks than naive bootstrapping and unsupervised skill discovery — [arXiv 2310.10021](https://arxiv.org/abs/2310.10021)
- LRLL (ICRA 2024): see Q3 — [arXiv 2406.18746](https://arxiv.org/abs/2406.18746)
- Decompose and Recompose (arXiv 2605.01448, May 2026; ICML 2026): in-context low-level action sequences make models imitate trajectories rather than compose skills; uses **atomic skill-action pairs** as the intermediate representation, a task-adaptive retrieval library + a coverage-aware static library, for zero-shot cross-task manipulation (AGNOSTOS + real) — [arXiv 2605.01448](https://arxiv.org/abs/2605.01448)
- LLM-guided compositional continual learning (arXiv 2611.30667, Nov 2026): per-skill expert subnetworks reused via gated LoRA lateral connections; a local LLM routes sub-tasks and requests a new expert only when the library lacks one; Sawyer→Panda→UR5e transfer via a shared task-space action interface — [arXiv 2611.30667](https://arxiv.org/abs/2611.30667)
- Gemini Robotics 1.5 / ER 1.5 (arXiv 2510.03342, Oct 2025): split into an embodied-reasoning orchestrator (planning, progress estimation) and a multi-embodiment VLA with "motion transfer" and interleaved reasoning — [arXiv 2510.03342](https://arxiv.org/abs/2510.03342)

**Object-centric parameterization → cross-object transfer**
- MimicGen (arXiv 2310.17596, CoRL 2023): splits demos into **object-centric subtask segments**, re-expresses each relative to the current object pose, stitches and executes; >50K demos across 18 tasks from ~200 human demos; e.g., Square D0 policy on 200 generated demos 79% vs 84% on 200 human demos — [arXiv 2310.17596](https://arxiv.org/abs/2310.17596); [project](https://mimicgen.github.io)
- ReKep (arXiv 2409.01652): constraints as Python cost functions over 3D keypoints; real-robot total success VoxPoser 10.0%, ReKep auto-generated constraints 44.3%, human-annotated constraints 68.6% (disturbance: 6.7 / 26.7 / 46.7%) — [arXiv 2409.01652](https://arxiv.org/html/2409.01652v2) (numbers via search snippet of paper)
- OmniManip (arXiv 2501.03841): object-centric interaction primitives (canonical object frames + interaction directions) as spatial constraints; 12 open-vocabulary tasks — [arXiv 2501.03841](https://arxiv.org/pdf/2501.03841)
- KALM (arXiv 2410.23254): task-relevant keypoints distilled from foundation models, verified against a few demos; strong real-world generalization with 10 demos — [arXiv 2410.23254](https://arxiv.org/pdf/2410.23254v1.pdf); SKIL (arXiv 2501.14400): semantic keypoints, 70% mean success with 30 demos — [arXiv 2501.14400](https://web3.arxiv.org/pdf/2501.14400); FUNCTO (arXiv 2502.11744): one human video → novel tools via 3D functional keypoints — [arXiv 2502.11744](https://arxiv.org/html/2502.11744v2) (all three via search snippets)

### Inferences
- The robotics evidence mirrors Q1: transfer is reported where the stored unit is (a) verified, (b) closed-loop, and (c) expressed in an object-relative frame (MimicGen segments, ReKep keypoints, TGL skill blocks). ReKep's auto vs human-annotated gap (44.3% vs 68.6%) shows the bottleneck is often *grounding the parameters* (which keypoints, which frame) rather than the skill logic — a good place for the per-task "binding" step while the skill body stays shared.
- ASPIRE's 31%-vs-4% on unseen long-horizon tasks is the most honest number for "does the library transfer": yes, substantially better than nothing, but far from the 99% in-distribution figure; budget for per-task adaptation.
- The "handoff boundary" result (98.4%, −41% API cost) is effectively the options-framework initiation set made operational for VLA policies: each learned skill must ship with a checkable precondition.

### Gaps
- RoboCodeX, RoboOS, KAT, Track2Act, AnyPlace, GenSim(1), RoboGen, DrEureka numbers were not fetched in this session.
- No paper reports a dexterous-hand (multi-finger) + tactile skill library with cross-object transfer numbers; closest are keypoint/affordance methods with parallel grippers.

---

## Q6. Distilling agentic code skills into neural policies (VLA): data, success, loops

### Takeaway
Scripted/agentic experts → generated demos → policy distillation is well supported: object-centric demo generation matches human demos at equal count, synthetic data multiplies few-real-demo VLA performance, and residual-RL "specialists" that probe a VLA's failure region can generate data that pushes the generalist to ~99% on LIBERO. The key variables are (i) diversity/DR of generated scenes, (ii) keeping generated data close to the student's deployment distribution (recovery data), and (iii) a verifier filter.

### Cited Findings
- RoboTwin 2.0 (arXiv 2506.18088, Jun 2025): MLLM-generated expert code with sim-in-the-loop refinement (+10.9% code-generation success), 731 objects / 147 categories, 50 dual-arm tasks, 5 embodiments, 5 DR axes; VLA fine-tuned on synthetic + **10 real demos: +367% relative** over 10-demo baseline; synthetic-only zero-shot: **+228%** — [arXiv 2506.18088](https://arxiv.org/abs/2506.18088)
- GenSim2 (arXiv 2410.03645, CoRL 2024): coding LLMs generate tasks + planning/RL solvers that generalize within object categories; up to 100 articulated tasks / 200 objects; PPT policy transfers zero-shot sim→real; co-training with generated data +20% over limited real data only — [arXiv 2410.03645](https://arxiv.org/abs/2410.03645)
- SkillWeaver (robot data, arXiv 2609.36171, Sep 2026; CoRL 2026): VLM agent explores sim by calling RL-trained **Neural Interaction Skills** under verifier-guided tree search with reflection + memory; 39.1K demos across 14.1K scenes distilled into visuomotor policies; improved generalization to new objects/layouts/tasks; zero/few-shot sim-to-sim and sim-to-real — [arXiv 2609.36171](https://arxiv.org/abs/2609.36171)
- MimicGen: 200 generated ≈ 200 human demos (79% vs 84%) — [arXiv 2310.17596](https://arxiv.org/abs/2310.17596)
- PLD, "Self-Improving VLA Models with Data Generation via Residual RL" (arXiv 2511.00091, Oct 2025; ICLR 2026): freeze VLA, train lightweight residual RL specialists that take over in failure states (probe), hybrid rollouts that stay near the base policy's distribution and record recoveries (learn), SFT back into the generalist (distill); ~99% LIBERO, >50% gains on SimplerEnv, 100% on real Franka and YAM tasks; RL-generated policy-aligned data can surpass teleop-only data; residual probing + distribution-aware replay are the critical ablations — [arXiv 2511.00091](https://arxiv.org/abs/2511.00091v1); [UT RPL page](https://rpl.cs.utexas.edu/publications/2026/04/01/xiao-iclr26-pld/)
- ResiP (arXiv 2407.16677): frozen chunked BC policy + closed-loop residual RL policy for precise assembly, motivated by BC saturating on precision tasks due to distribution shift and open-loop chunks (no numbers in abstract) — [arXiv 2407.16677](https://arxiv.org/abs/2407.16677)
- π*0.6 / RECAP (arXiv 2511.14759, Nov 2025; RSS 2026): RL from autonomous experience + corrections via advantage conditioning; more than doubles throughput and roughly halves failure rate on the hardest tasks (laundry, espresso, box assembly in a factory) — [arXiv 2511.14759](https://arxiv.org/abs/2511.14759); [PI blog](https://pi.website/blog/pistar06)
- Boundary-Aware Policy Learning: retraining the policy on curated successful rollouts extends its reliable handoff region to earlier task stages, so the agent hands over sooner (fewer LLM calls) — [arXiv 2611.32238](https://arxiv.org/abs/2611.32238)
- VLA-OPD (arXiv 2603.26666): on-policy distillation from a teacher lifts a LIBERO student 48.9% → 87.4%, 93.4% with GRPO (search-snippet figures) — [arXiv 2603.26666](https://arxiv.org/pdf/2603.26666)
- Self-demonstrated generative control (arXiv 2608.19490): real ALOHA pick-and-place 0% (expert-only multi-task FT) → 55% with self-demonstrations; cube picking 90% vs 65% with 30 teleop episodes + self-demos (search-snippet figures) — [arXiv 2608.19490](https://arxiv.org/html/2608.19490v1)
- Eureka (arXiv 2310.12931): coding-LLM reward design outperforms expert human rewards on 83% of 29 RL tasks, 52% average normalized improvement — [arXiv 2310.12931](https://arxiv.org/abs/2310.12931)

### Inferences
- "How much data / success is needed" — the evidence supports: expert success ≥ (target policy success) is not required per se, because only verified-successful rollouts are kept; what matters is coverage (DR, object instances) and including *recovery* segments near the student's own failure states (PLD, π*0.6, boundary-aware). Rough anchors: hundreds of source demos → tens of thousands generated (MimicGen); 10 real + synthetic gives multi-fold gains (RoboTwin 2.0).
- The agentic code skill and the VLA should share the same contracts: the code skill's precondition checks become the VLA's handoff boundary / data filter, and its verifiers become success labels for distillation and RL.
- Distilling *per-task* scripts into a VLA does not by itself solve cross-object transfer; it transfers only what the generated data covers. Object-centric generation (MimicGen-style segment re-targeting, category-level solvers as in GenSim2) is what widens coverage.

### Gaps
- No public study found that distills an LLM-coding-agent skill library (as opposed to scripted/MLLM-generated experts) into a VLA for dexterous, tactile, contact-rich tasks such as cable insertion; RoboTwin 2.0 / GenSim2 are the closest.
- Exact data-scaling curves (success vs #generated demos) for GR00T-class VLAs were not found.

---

## Q7. Synthesis: recommended skill representation and selection mechanism for a manipulation team

### Takeaway
Do adopt an explicit distillation step, but make it a *library-learning + verification* loop over typed, object-centric skill contracts, not a new ML method; select skills by (1) hard filtering on executable preconditions against the current scene state, then (2) dependency expansion over a small typed skill graph whose edges are verified by execution, then (3) a short explicit preselection list (≤3 skills) handed to the coding agent. A "graph of skills" is a good idea precisely because it is the options/PDDL precondition–effect structure made retrievable; its benefit depends on edges being execution-verified.

### Cited Findings
(Evidence base, restated compactly; see Q1–Q6 for details.)
- Unverified self-generated skills ≈ no gain (−1.3pp) vs curated +16.2pp; 2–3 focused skills best; comprehensive skills negative — [SkillsBench](https://arxiv.org/html/2602.12670v1)
- Flat selection collapses with confusable skills and with many descriptions in context; explicit preselection / hierarchy / masking restore it — [arXiv 2601.04748](https://arxiv.org/html/2601.04748v2); [arXiv 2610.18522](https://arxiv.org/abs/2610.18522); [arXiv 2605.24050](https://arxiv.org/abs/2605.24050)
- Unbounded growth can go below no-skill baseline; cap + outcome-driven retirement fix it — [Library Drift](https://icml.cc/virtual/2026/77971)
- Preconditions + effects are necessary and sufficient for planning with skills — [Konidaris et al. JAIR 2018](https://lis.csail.mit.edu/pubs/konidaris-jair18.pdf)
- Dependency-aware graph retrieval: +43.6% reward / −37.8% tokens vs full loading (GoS); execution-verified/counterfactual edges add more (SkillDAG +14.3 ALFWorld; CaSKG 80.0→86.8% vs GoS; SE-GoS 52.4→59.4%) — [GoS](https://arxiv.org/abs/2604.05333v2); [SkillDAG](https://arxiv.org/abs/2606.03056); [CaSKG](https://arxiv.org/abs/2608.25500); [SE-GoS](https://arxiv.org/abs/2609.08228)
- Compile-then-verify DAG with localized typed repair: up to +19 pts, −41% steps — [GraSP](https://arxiv.org/abs/2604.17870)
- Robot skill graphs with verb-based skills + pre/postconditions + evaluators; skill-state graphs for accumulated effects; handoff boundaries for learned policies — [arXiv 2603.12649](https://arxiv.org/abs/2603.12649); [MoMaStage](https://arxiv.org/pdf/2603.08383); [arXiv 2611.32238](https://arxiv.org/abs/2611.32238)
- Robot code-skill libraries transfer zero-shot but modestly (31% vs 4% on unseen long-horizon) — [ASPIRE](https://arxiv.org/abs/2607.00272)
- Object-relative re-targeting and keypoint constraints are the working mechanisms for cross-object transfer and demo multiplication — [MimicGen](https://arxiv.org/abs/2310.17596); [ReKep](https://arxiv.org/html/2409.01652v2)
- Residual-RL probing + distribution-aware distillation self-improves a VLA to ~99% LIBERO — [PLD](https://arxiv.org/abs/2511.00091v1)

### Inferences (recommendation)
1. **Skill unit = typed, object-centric contract ("skill card"), ≤ ~1 screen of SKILL.md + code module.** Fields: verb (grasp / insert / pour / place / search / regrasp), object *category* and required object frame/keypoints/affordance axes (bound per scene by perception), parameters with ranges, **precondition** (executable check on scene state: object visible, pose in reach, gripper/hand state, contact state), **effect/postcondition** (executable verifier), failure signatures → recovery skills, provenance (which tasks/seeds verified it, success rate on held-out seeds, last validation date). This is the options triple (I, π, β) + Konidaris effect sets + AutoDoc-style naming, and it matches the 2026 robot skill-graph papers.
2. **Separate shared skill bodies from per-task bindings.** Per task, the agent writes only the binding (which object, which keypoints, which tolerances, task-level sequencing). Cross-object transfer happens by re-binding object frames (MimicGen/ReKep principle), not by copying scripts. When a new task fails, first try re-binding; only then allow a new skill.
3. **Distillation step ("sleep phase"), run after each task is solved:** diff the new task's code against the library; refactor recurring sub-routines into parameterized skills (Stitch/LILO idea), merge near-duplicates (confusability is the main failure driver), attach verifiers, and admit only if the skill passes on held-out seeds/objects in sim with DR on (ASPIRE-style debug split vs held-out split). Record failures as well as successes (ReasoningBank). Keep a cap per verb family and retire skills by measured utility (Library Drift, TrackRL). Edit incrementally rather than rewriting documents (ACE's context collapse).
4. **Selection = filter → expand → preselect, not flat top-k:** (a) hierarchical routing by verb/object category (2601.04748); (b) hard filter by executable precondition against the current scene (robot-specific advantage over text-only systems); (c) expand along typed edges `requires / produces / specializes / conflicts / recovers` (GoS-style PPR seeded by the task, or simple BFS at the library sizes a manipulation team will have); (d) hand the agent an explicit list of ≤3 skills plus their dependency order (SkillsBench 2–3 optimum; "Lost in Implicit Routing" shows explicit preselection beats implicit routing). Edges should be created/kept only when execution confirms them (SkillDAG / CaSKG / SE-GoS).
5. **Graph scale reality check:** at tens-to-low-hundreds of skills, a typed graph + preconditions is mainly valuable for *correctness* (prerequisites, conflicts, recovery wiring, effect→precondition chaining) and for disambiguating confusable siblings; PPR-style machinery matters only at hundreds–thousands. Don't build GNN retrieval first.
6. **Distillation into the VLA uses the same contracts:** the skill's precondition = the VLA skill's handoff boundary and data filter; postcondition verifier = success label; generate demos by object-relative re-targeting across object instances + DR; add residual-RL / recovery data near the student's own failure states (PLD, π*0.6); hand off from agent to VLA only inside the verified boundary (Boundary-Aware Policy Learning).
7. **Expectation setting:** in-distribution agentic code skills can reach ~99% (ASPIRE, TGL, OpenRUA on LIBERO-class), but zero-shot transfer of a library to genuinely new long-horizon tasks is ~31% in the best 2026 report; plan for a short per-task adaptation loop that starts from retrieved skills rather than expecting plug-and-play.

### Gaps
- None of the graph-retrieval numbers come from physical manipulation; the claim that precondition filtering resolves robot-skill confusability is an inference, not a measured result.
- No evidence found on skill libraries for dexterous multi-finger hands with tactile preconditions (e.g., contact/slip states as predicates); this is an open area relevant to HDMI insertion and packing.
- Optimal cap size, merge thresholds and retirement policy for robot skill libraries are unmeasured; text-agent numbers (κ ≈ 50–100 flat; 2–3 skills per task) are the only anchors.
