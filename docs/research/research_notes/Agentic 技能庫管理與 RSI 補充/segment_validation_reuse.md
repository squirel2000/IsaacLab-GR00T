# Segment-level validation and validation reuse for long-horizon robot skill chains

Scope note (2026-12-13). The goal is a principled rule for which segments of a skill chain (look → pick → carry → place, reach → grasp → pour) must be re-run after a change and which can be cached or tested once, for a team that today validates by running whole Isaac Lab episodes many times.

How each source was read. This matters for how far each claim can be trusted:
- **[full text]**: the PDF was downloaded, converted with `pdftotext`, and quoted verbatim. This covers LQR-Trees (Tedrake et al.) and Deep Skill Chaining (Bagaria & Konidaris).
- **[page]**: the web page or arXiv abstract page was fetched and read. This covers the Isaac Lab `reset_to` API page, the Isaac Lab "Native reset-state buffers" how-to, the Isaac Lab Teleop/IL page, and the MUCO, Orchestra and Funnel-Libraries abstract pages.
- **[summary]**: only a search engine's summary of the page was seen. The wording is paraphrased and must be checked before anyone quotes it. This covers MimicGen, SkillGen, DexMimicGen, robomimic, T-STAR, Bazel, the statistics papers and most 2026 papers.
- Dating 2026 arXiv IDs: Orchestra (2610.18352) was submitted 2026-10-13 and MUCO (2610.19913) 2026-10-14, both confirmed on their abstract pages. IDs below about 2610.18000 are therefore probably from before 2026-10-13. Dates for papers whose abstract pages I did not open are inferred this way and labelled.
- All numerical examples under "Inferences" (sample sizes, intervals, cost comparisons) are my own calculations (Python, exact binomial and Beta posteriors). They are not from a source.

---

## Q1. Compositional / assume-guarantee verification of skill chains (funnels, LQR-trees, skill chaining, options): why can segments be tested independently, and what condition must hold?

### Takeaway
Every classic framework justifies validating segments separately with the same containment condition: every state where the upstream segment can end must lie inside the set of start states from which the downstream segment is known to succeed. The formal names are goal ⊆ domain (funnels), outlet ⊆ inlet / region of attraction (LQR-trees), and termination set = next initiation set (skill chaining and options). When that holds, the per-segment guarantees compose into a chain guarantee. A new start condition that falls inside an already-verified region needs no new verification. The guarantees hold only for the model they were computed on, and the hard part has always been estimating the funnel's mouth (the domain). For learned policies in simulation, the domain can only be estimated empirically from sampled start states.

### Cited Findings
- **Burridge, Rizzi & Koditschek (IJRR 18(6):534–555, 1999).** The authors compose, in sequence, controllers taken from a palette of existing juggling control laws that differ only in goal points or gain settings. According to the abstract, these compositions guarantee that a ball introduced into the "safe workspace" stays there and is eventually brought to the goal. Experimental results are reported with descriptive statistics. [summary of abstract; wording paraphrased, not verbatim] — [Penn repository](https://repository.upenn.edu/handle/20.500.14332/33914); [Kod*Lab page](https://kodlab.seas.upenn.edu/sequential-composition-of-dynamically-dexterous-robot-behaviors/)
- **How LQR-Trees describes Burridge et al. (§2.1).** "Burridge, Rizzi, and Koditschek then painted a beautiful picture of feedback motion planning as a sequential composition of locally valid feedback policies, or funnels, which take a broad set of initial conditions to a goal region". The paper also names the weakness: "the difficulty in computing, or estimating by trial-and-error, the region of applicability - the mouth of the funnel, or preimage - for each local controller in a nonlinear system." [full text] — [Tedrake, Manchester, Tobenkin, Roberts, "LQR-Trees: Feedback Motion Planning via Sums-of-Squares Verification" (preprint dated 2010-02-27; IJRR 2010)](https://people.eecs.berkeley.edu/~pabbeel/cs287-fa13/optreadings/lqrtrees.pdf)
- **LQR-tree construction (§1).** The algorithm grows "a tree of stabilized and verified trajectories backwards from a goal state … If that point is already inside the region of attraction of one of the trajectories, then it is discarded. If it is outside, then a local trajectory optimizer attempts to find a new trajectory which connects this random sample to the tree (and therefore to the goal). This new trajectory is stabilized and verified, and then the process repeats." The paper calls the resulting completeness property "probabilistic feedback coverage". [full text] — [LQR-Trees](https://people.eecs.berkeley.edu/~pabbeel/cs287-fa13/optreadings/lqrtrees.pdf)
- **No re-verification inside the covered set (§4).** "we can immediately discard sample points which are sampled inside the previously verified region." [full text] — [LQR-Trees](https://people.eecs.berkeley.edu/~pabbeel/cs287-fa13/optreadings/lqrtrees.pdf)
- **Run-time monitoring (§4.2).** The policy executes with time evolving naturally "unless a disturbance occurs which takes the state outside of the funnel, in which case we re-evaluate" the time index and the branch. [full text] — [LQR-Trees](https://people.eecs.berkeley.edu/~pabbeel/cs287-fa13/optreadings/lqrtrees.pdf)
- **Reusing verification after a downstream change (§7.2, "Multi-query algorithms").** This covers the case where the goal changes. "naively, one would think that all of the stabilizing controllers and the verification would have to be re-calculated. Interestingly, there is also a middle-road, in which the existing feedback policy is kept for the original tree, and the estimated funnels are not re-computed, but simply scaled down to make sure that the funnels from the old tree transition completely into the funnel for the new tree. This could be accomplished very efficiently … but might come at the cost of losing coverage." [full text] — [LQR-Trees](https://people.eecs.berkeley.edu/~pabbeel/cs287-fa13/optreadings/lqrtrees.pdf)
- **Certificates are model-relative (conclusion).** "The resulting policies will have certificates guaranteeing their performance on the system model." [full text] — [LQR-Trees](https://people.eecs.berkeley.edu/~pabbeel/cs287-fa13/optreadings/lqrtrees.pdf)
- **Funnel libraries (Majumdar & Tedrake; arXiv 1601.04037, v1 2016-01-15; IJRR 2017).** The approach is to "pre-compute a library of 'funnels'" offline with sums-of-squares programming. "The resulting funnel library is then used to sequentially compose motion plans at runtime." In other words, funnels are verified once and composed online. [page: abstract only; the runtime containment test is not described in the abstract] — [arXiv 1601.04037](https://arxiv.org/abs/1601.04037)
- **The options framework (Sutton, Precup & Singh 1999), as restated in Deep Skill Chaining §2.1.** "An option o consists of three components: (a) its initiation condition, Io(s), which determines whether o can be executed in state s, (b) its termination condition, βo(s), which determines whether option execution must terminate in state s and (c) its closed-loop control policy, πo(s)". [full text] — [Bagaria & Konidaris, "Option Discovery using Deep Skill Chaining", ICLR 2020](https://cs.brown.edu/people/gdk/pubs/deep_skill_chaining.pdf)
- **Skill chaining (Konidaris & Barto, NIPS 2009), as restated in DSC §3.**
  - "skill chaining amounts to learning options such that the termination condition βoi(st) of an option oi is the initiation condition Ioi−1(st) of the option that precedes it in its chain." (DSC indexes backward from the goal.)
  - "Skills are chained backward in this fashion until the start state of the MDP lies inside the initiation set of some option."
  - "The inductive bias of creating sequentially executable skills guarantees that as long as the agent successfully executes each skill in its chain, it will solve the original task."

  [full text] — [DSC](https://cs.brown.edu/people/gdk/pubs/deep_skill_chaining.pdf); original: [Konidaris & Barto 2009 PDF](https://all.cs.umass.edu/pubs/2009/konidaris_b_09d.pdf) (not read)
- **Initiation sets are learned from trials (DSC §3.3).**
  - "States from which option execution was successful are labeled as positive examples. States from which option execution timed out are labeled as negative examples."
  - After a fixed "initiation period", "we fix the option's initiation set classifier" and "construct a new option whose termination condition is the initiation classifier of the option we just learned."

  [full text] — [DSC](https://cs.brown.edu/people/gdk/pubs/deep_skill_chaining.pdf)
- **DSC on the control-theory lineage (§2.2).** "pre-image backchaining (Kaelbling & Lozano-Pérez, 2017) and LQR-Trees (Tedrake, 2009). Such methods either require individually engineered control loops or a model of the system dynamics." [full text] — [DSC](https://cs.brown.edu/people/gdk/pubs/deep_skill_chaining.pdf)
- **T-STAR (Lee, Lim, Anandkumar, Zhu; CoRL 2021; arXiv 2111.07999).**
  - Earlier skill chaining widened initiation sets. According to the abstract, this quickly becomes infeasible: a larger initiation set tends to produce an even larger termination set, and the growth cascades along the chain of policies.
  - T-STAR learns an initiation set discriminator that tells the next policy's initiation set apart from terminal states. It uses the discriminator to push each policy's terminal states toward the next policy's initiation set.
  - On two furniture-assembly tasks, earlier skill-chaining methods fail.

  [summary of abstract; wording paraphrased] — [arXiv 2111.07999](https://arxiv.org/abs/2111.07999v1); [PMLR v164](https://proceedings.mlr.press/v164/lee22a.html)

### Inferences
- **The common composition condition.** Consider a chain S₁ → S₂ → … → S_k. Let O_i be the set or distribution of states in which S_i ends successfully. Let D_i be the set of start states from which S_i is known to succeed. Validating S_i on its own is justified exactly when **O_{i−1} ⊆ D_i** for every i. Only then does a per-segment result transfer to the chain. This is the funnel "prepares" relation, the LQR-tree outlet-in-inlet relation, and the skill-chaining rule "termination = next initiation set". The usual formal statement from Burridge et al. is "Φ₁ prepares Φ₂ if G(Φ₁) ⊂ D(Φ₂)", but I could not retrieve the primary text to quote it (see Gaps).
- **For learned policies in sim, D_i is the set that was actually tested.** It is not the nominal precondition. DSC learns I_o from observed successes and timeouts in exactly this way. The usable condition is therefore: *the upstream's success-conditioned exit distribution lies inside the region of start states on which the downstream was tested.* "The downstream precondition is satisfied" is not enough. Call this region the segment's **validated entry set** V_i.
- **LQR-trees already contains a test-selection rule.** A new start condition inside an already-verified region is discarded and needs no new test. Only start conditions outside the covered set need new work. For a skill library this means that a new scene variant or a new upstream behaviour whose boundary states fall inside V_i of the downstream needs no downstream re-test.
- **The LQR-tree "middle road" is a model for reuse after a change.** When a downstream segment changes, the verified upstream segments stay valid for the chain if their outlet, possibly shrunk, still fits inside the new downstream's validated inlet. The price is lost coverage: some upstream start states are no longer certified.
- **Model-relative certificates.** Every certificate in this literature holds "on the system model". In sim terms, any change to physics settings, assets or simulator version invalidates all segments that touch the changed element. Simulator configuration is a dependency of every segment.
- **T-STAR shows two ways to satisfy containment.**
  - (a) Enlarge the downstream domain by making the downstream more robust. This is expensive and, by T-STAR's argument, cascades.
  - (b) Shrink the upstream outlet: make the upstream end in a tight, specified set.

  For caching, lever (b) is the more useful one. Take a segment whose postcondition is tight and checkable, for example "object at rest, gripper open, end-effector ≥ N cm above, object pose unchanged within ε". Such a segment decouples its downstream from its own internals, so its internals can change without invalidating the downstream, provided the new version still meets the same postcondition.

### Gaps
- The primary text of Burridge et al. (the exact "prepares" definition and any discussion of conservative domain estimates) was not retrieved. The Deep Blue PDF returned no text and the core.ac.uk copy returned HTTP 403. The G(Φ₁) ⊂ D(Φ₂) statement above is background knowledge that I did not verify in this session.
- The primary text of Konidaris & Barto 2009 was not read. The definitions come from the DSC restatement.
- I found no source that gives a formal *probabilistic* assume-guarantee theory for chains of learned skills whose initiation sets are estimated from samples. The nearest are DSC's initiation classifiers and T-STAR's discriminator.

---

## Q2. Practical segment-level testing in simulation: mid-episode resets, sampling start states from the upstream's end-state distribution, per-subtask vs whole-task success

### Takeaway
Isaac Lab and robomimic/robosuite both provide restore-to-state APIs, so a downstream segment can start from recorded mid-episode states.
- In Isaac Lab, `ManagerBasedEnv.reset_to(state, env_ids, seed, is_relative)` restores scene-entity state and explicitly does **not** run the randomization events.
- Isaac Lab release/3.1.0 and main add native reset-state buffers: a bank of start states, a sampler, and `FromFile` / `RecordVisited` sources. These are the natural tool for building an upstream end-state bank.

MimicGen / Isaac Lab Mimic, SkillGen and DexMimicGen give conventions for where to cut a chain: subtask termination signals plus an offset, contact-rich "skill" segments versus planner-generated "transit" segments, and parallel / coordination / sequential subtasks. None of these tools validates a segment in isolation. They check whole generated episodes with a boolean success test, and their candidate success rates are well below 100%, so composition losses show up even when the segments are scripted.

### Cited Findings
- **Isaac Lab `reset_to` (API docs v2.1.0).**
  - `ManagerBasedEnv.reset_to` takes `state` (a nested dict of scene-entity state), `env_ids`, `seed=None` and `is_relative=False`.
  - Docstring: "Resets specified environments to provided states." "The state is a dictionary containing the state of the scene entities." The format is that of `InteractiveScene.get_state()`.
  - Key sentence: "The function is different from the reset() function as it resets the environments to specific states, instead of using the randomization events for resetting the environments."
  - `is_relative`: "If set to True, the state is considered relative to the environment origins."
  - The same method appears on `ManagerBasedRLEnv`. It was not seen on `DirectRLEnv` in the part of the page that was read.
  - The RecorderManager "handles recording data produced during different steps in the simulation", which "includes recording in the beginning and end of a reset and a step".

  [page] — [isaaclab.envs API v2.1.0](https://isaac-sim.github.io/IsaacLab/v2.1.0/source/api/lab/isaaclab.envs.html)
- **Isaac Lab "Native reset-state buffers" how-to (release/3.1.0 and main).**
  - `ResetStateBuffer` holds a nested dictionary of Warp arrays. "A reset bank separates prepared starting states from the policy that selects them."
  - `ResetStateSampler` records outcomes and selects entries. Its default score is "a Beta kernel that peaks at 50 percent recent success, plus a uniform weight".
  - Explicit starts can be requested with `state_ids`. Draws are weighted and made with replacement.
  - The MDP2 event `mdp.reset_to_states` takes sources `FromTask`, `FromTensors` and `FromFile`, plus `RecordVisited(num_states=…, probability=…)` and `pin`/`unpin`. Banks are written with `reset_states.save(path)` and loaded with `mdp.FromFile(path)`.
  - Caveats stated on the page:
    - "Place the event after the other reset events: it overwrites the outputs they wrote."
    - Storage "does not perform collision checks or manage a disk cache".
    - "The task must establish asset, backend, field, unit, and controller compatibility."
    - "Include velocities, and commands for goal-conditioned tasks, in the outputs" so that a restored state continues as recorded.
    - The Lift example restores "root-link poses, COM velocities, joints, and controller targets through public mask writers."
    - Environments that started from an entry that was later replaced stay assigned to it unless `valid=False` is passed.

  [page] — [Isaac Lab how-to (main)](https://isaac-sim.github.io/IsaacLab/main/source/how-to/reset_state_buffers.html); [release/3.1.0](https://isaac-sim.github.io/IsaacLab/release/3.1.0/source/how-to/reset_state_buffers.html)
- **Isaac Lab non-determinism and Mimic (Teleop & IL page v2.1.1).**
  - Non-determinism: "Non-determinism may be observed during replay as physics in IsaacLab are not determimnistically [sic] reproducible". Pitfall: "Physics in IsaacLab are not deterministically reproducible when using `env.reset` so demonstrations may fail on replay".
  - Annotation: Mimic subtasks are annotated with `annotate_demos.py`, either manually ("`S` to annotate a subtask boundary") or "algorithmically by defining heuristics for subtask detection".
  - `SubTaskConfig`: `object_ref` "is the object that is being interacted with" and `subtask_term_signal` "is the ID of the signal indicating whether the subtask is active or not".
  - Success and output: "Isaac Lab Mimic uses a boolean success criteria to determine whether the demonstration succeeded"; "Success rate of candidate demonstrations can be as high as 70% in simple cases"; "All data in Isaac Lab Mimic generated HDF5 file represent a successful demo".

  [page] — [Isaac Lab Teleop & IL v2.1.1](https://isaac-sim.github.io/IsaacLab/v2.1.1/source/overview/teleop_imitation.html)
- **MimicGen subtask segmentation.**
  - Each source demo needs binary termination signals at `datagen_info/subtask_term_signals`.
  - A subtask ends at the **first 0→1 transition** of its signal. The final subtask has no signal (`None`).
  - `subtask_term_offset_range`, for example (5, 10), moves the boundary 5–10 steps past the signal so the subtask includes follow-up motion such as lifting.
  - Worked example: StackThree with signals grasp_1, place_1, grasp_2 and a final subtask.

  [summary] — [MimicGen docs: Subtask Termination Signals](https://mimicgen.github.io/docs/tutorials/subtask_termination_signals.html); [Task Spec](https://mimicgen.github.io/docs/modules/task_spec.html)
- **SkillMimicGen / SkillGen (Garrett, Mandlekar, Wen, Fox; CoRL 2024; arXiv 2410.18907).**
  - Human demos are segmented into manipulation skills, adapted to new scenes, and joined with free-space transit and transfer motion. *Transit* is motion in which the robot moves without changing the world. *Transfer* is motion while carrying an object grasped approximately rigidly.
  - Transit is produced by inverse kinematics plus a joint-space motion planner, not by interpolation.
  - The Isaac Lab SkillGen docs say the system plans a collision-free (cuRobo) transit to the start of each skill segment and then replays the segment. A failed plan ends the attempt and counts as a failure.
  - Annotation guidance: the skill segment should cover the contact-rich part (final approach, grasp, placement), and everything between one termination and the next start becomes plannable transit.
  - Scale: more than 24K demos across 18 task variants from 60 human demos.

  [summary] — [arXiv 2410.18907](https://arxiv.org/abs/2410.18907v1); [Isaac Lab SkillGen docs (release 3.1.0)](https://isaac-sim.github.io/IsaacLab/release/3.1.0/source/features/imitation-learning/skillgen.html); [AutoData SkillGen workflow](https://isaac-sim.github.io/AutoData/main/pages/workflows/skillgen/). I did not confirm which of these two doc pages each sentence comes from.
- **DexMimicGen (arXiv 2410.24185, ICRA 2025).** Bimanual tasks are split into three kinds:
  - *parallel* subtasks: each arm has its own subgoal and its own segmentation;
  - *coordination* subtasks: both arms must reach a shared goal together, with synchronized execution;
  - *sequential* subtasks: ordering constraints hold one arm until the other finishes.

  21K demos were generated from 60 source demos. [summary] — [arXiv 2410.24185](https://arxiv.org/abs/2410.24185); [UT RPL page](https://rpl.cs.utexas.edu/publications/2025/05/19/jiang-icra25-dexmimicgen/)
- **robomimic / robosuite.**
  - `get_state` returns the "environment simulator state, compatible with @reset_to".
  - `EnvRobosuite.reset_to(state)` takes a dict with `states` ("initial state of the mujoco environment", a flattened array) and/or `model` (the "mujoco scene xml"). It returns an observation only when `states` is given. It is described as "(Optional) Reset to a specific simulator state. Useful for reproducing results."
  - Datasets store the MJCF in a `model_file` attribute and the flattened states in a `states` dataset.

  [summary] — [robomimic.envs API v0.2](https://robomimic.github.io/docs/v0.2/api/robomimic.envs.html); [robomimic robosuite datasets](https://robomimic.github.io/docs/datasets/robosuite.html)
- **TorchRL's Isaac Lab wrapper** documents snapshotting with `get_state()` and rewinding with `reset_to_state()`, available only on manager-based envs. [summary] — [TorchRL Isaac Lab wrapper](https://docs.pytorch.org/rl/main/%5Fmodules/torchrl/envs/libs/isaac_lab.html)

### Inferences
- **Recipe for segment tests in Isaac Lab.**
  1. Run the *actual* upstream chain in many parallel envs, with DR on.
  2. At each boundary, snapshot the scene for **successful upstream episodes only**. The boundary is the first 0→1 of the subtask signal plus an offset that reaches a quasi-static moment. Capture the snapshot with `InteractiveScene.get_state()` or with `RecordVisited`. Store with it the per-env DR parameters, controller targets, and any policy memory (action-chunk queue, history buffer).
  3. Save one bank per boundary (`save(path)` → `FromFile(path)`).
  4. Run the downstream segment from the bank with **uniform or stratified** sampling. The default sampler scores toward states with about 50% recent success, which suits a curriculum but biases a success-rate estimate.
  5. Report per-segment k/n with an interval, plus the composition (Q4).
- **`reset_to` skips randomization events.** Per-env physics parameters that reset-mode events would re-sample (friction, mass, gains, and so on) are not re-applied when a snapshot is restored. The env that runs the test may therefore have parameters that differ from the env that produced the snapshot, for example a mug recorded mid-grasp under one friction value restored into an env with another. Either record the DR parameters with the snapshot and re-apply them, or re-randomize on purpose and treat it as a different, documented start distribution.
- **A snapshot is not the full state.** Scene-entity state (poses, velocities, joints) leaves out several things a downstream segment can depend on:
  - controller targets (the reset-state page restores them explicitly for Lift);
  - action-manager or IK internal state;
  - VLA history or action-chunk buffers;
  - sensor filter state (F/T, tactile);
  - solver warm-start and contact caches.

  Anything left out is **hidden coupling** that breaks the equivalence between the segment test and the real chain.
- **Each restore is a random trial.** Physics is not reproducible across `env.reset`, so a run from a snapshot is a stochastic trial, not a deterministic regression test. To estimate an aggregate success rate, prefer many *distinct* start states with one or a few repeats each. Repeat a single snapshot many times only to diagnose that state.
- **Where to cut.** Cut at quasi-static, low-dimensional, checkable states. MimicGen moves the boundary past the contact event to include lifting. SkillGen puts the contact-rich part inside a skill segment and leaves free space to transit.
  - pick → carry → place: (a) grasped, lifted and still, with in-hand pose recorded; (b) above the target and still; (c) released, settled and gripper clear.
  - reach → grasp → pour: (a) pre-grasp pose reached with no contact; (b) grasped, lifted and still, with in-hand pose and tilt recorded; (c) pour done and container upright.
- **Composition losses appear even with scripted segments.** Mimic's candidate success is "as high as 70% in simple cases", even though every source segment succeeded in its source context. A segment validated in one context does not carry over when its start context changes (new object poses, interpolated joins). This is the Q1 containment condition showing up in practice.

### Gaps
- I did not verify the exact key set returned by `InteractiveScene.get_state()` (which entity types, and whether root velocity and joint velocity are included).
- I did not verify whether reset-state buffers exist in Isaac Lab 3.0. The how-to exists for release/3.1.0 and main.
- I found no source on whether PhysX GPU results after a restore depend on `num_envs` or on the env index, that is, whether behaviour is deterministic across envs.
- I found no documentation of robosuite's own `sim.get_state` / `set_state_from_flattened`, only robomimic's wrapper.

---

## Q3. When is caching invalid? Coupling, stochastic physics, domain randomization, shared parameters; regression-test-selection ideas

### Takeaway
A cached segment result stays valid only while three things hold:
1. nothing in the segment's dependency closure has changed;
2. the actual upstream exit distribution still lies inside the start-state region on which the segment was tested;
3. the boundary state captures everything the segment depends on.

The literature supplies the containment condition (Q1) and names the main ways a cache becomes invalid:
- the upstream's terminal-state distribution shifts away from the downstream's initiation set (T-STAR);
- certificates hold only for the model (LQR-trees);
- physics is not reproducible (Isaac Lab);
- `reset_to` bypasses randomization (Isaac Lab);
- coordination-type subtasks are tightly coupled (DexMimicGen).

Build systems supply the operating pattern: key the cache by a hash of all inputs, re-run only when an input changes, never cache a failure, and disable caching for repeated flaky runs (Bazel). 2026 skill-contract papers add that contracts and verifiers must be versioned. I found no paper that applies regression test selection to robot skill chains specifically.

### Cited Findings
- **Terminal-state shift breaks chaining.** T-STAR's premise is that a policy's terminal states must lie near the next policy's initiation set. Widening initiation sets instead produces ever larger termination sets that cascade along the chain. [summary; paraphrased] — [arXiv 2111.07999](https://arxiv.org/abs/2111.07999v1)
- **Model-relative certificates.** In LQR-trees, certificates guarantee performance "on the system model". A disturbance that takes the state "outside of the funnel" forces re-evaluation. When the goal changes, upstream verification can be kept by shrinking funnels so that "the funnels from the old tree transition completely into the funnel for the new tree", "at the cost of losing coverage". [full text] — [LQR-Trees](https://people.eecs.berkeley.edu/~pabbeel/cs287-fa13/optreadings/lqrtrees.pdf)
- **Non-reproducible physics.** "Physics in IsaacLab are not deterministically reproducible when using `env.reset` so demonstrations may fail on replay". [page] — [Isaac Lab Teleop & IL v2.1.1](https://isaac-sim.github.io/IsaacLab/v2.1.1/source/overview/teleop_imitation.html)
- **Restored states bypass DR events.** `reset_to` "resets the environments to specific states, instead of using the randomization events for resetting the environments." [page] — [isaaclab.envs API v2.1.0](https://isaac-sim.github.io/IsaacLab/v2.1.0/source/api/lab/isaaclab.envs.html)
- **Compatibility is the user's responsibility.** For reset-state banks, "The task must establish asset, backend, field, unit, and controller compatibility". The page also says to include velocities and commands so a restored state "continues as recorded". [page] — [Isaac Lab reset-state buffers](https://isaac-sim.github.io/IsaacLab/main/source/how-to/reset_state_buffers.html)
- **Tightly coupled phases.** DexMimicGen's *coordination* subtasks need both arms to reach a shared goal together and are executed in sync, unlike parallel or sequential subtasks. [summary] — [arXiv 2410.24185](https://arxiv.org/abs/2410.24185)
- **Reuse claims in a 2026 unit framework.** MUCO supports "retry or fallback to another model from the current state without re-executing verified MUs". Its canonical keys allow "checkpoint reuse for equivalent MUs across tasks without new demonstrations or updates". The abstract does **not** say whether reused units are re-validated in the new context. [page] — [MUCO, arXiv 2610.19913](https://arxiv.org/abs/2610.19913)
- **Bazel's test-result cache (software analog).**
  - With the default `--cache_test_results=auto`, a test is re-run only if the test or its dependencies changed, the test is tagged external, or `--runs_per_test` was requested.
  - Failing results are not cached under `auto`.
  - `--runs_per_test=N` with N > 1 disables caching, which is used for flake hunting.
  - `--cache_test_results=no` forces a re-run.
  - One page on the VirtusLab site contradicts itself about whether `auto` caches failures. The other sources agree that only passes are cached.

  [summary] — [VirtusLab Bazel book §1.2.1 Test Caching](https://bazel.virtuslab.com/book/1~2~1/); [Kchodorow, "Debugging flaky tests with Bazel"](https://kchodorow.com/2015/09/17/debugging-flaky-tests-with-bazel/)
- **Contract and verifier versioning in 2026 agent-skill architectures.**
  - "Harnessing Agent Skills" (arXiv 2606.20631, June 2026) checks skill-scoped pre- and postconditions at the invocation boundary and records a structured verification status. It notes that contracts and verifiers must themselves be versioned and maintained. [summary] — [arXiv 2606.20631](https://arxiv.org/html/2606.20631)
  - Skill-V (arXiv 2610.11781, probably early October 2026) represents skills as versioned, falsifiable contracts and commits a revision only after deterministic validation. [summary] — [arXiv 2610.11781](https://arxiv.org/pdf/2610.11781)
  - "Physical Agentic AI" (arXiv 2608.22657, August 2026) gives each robot skill typed parameters, preconditions and expected effects. Preconditions are checked just before actuation (runtime verification, not one-time certification). [summary] — [arXiv 2608.22657](https://arxiv.org/html/2608.22657v1)
  - BT-Agent (arXiv 2610.13862, probably early October 2026) wraps each robot skill in a predefined behavior tree whose guards the LLM cannot disable, and uses multi-fidelity evaluation. [summary] — [arXiv 2610.13862](https://arxiv.org/pdf/2610.13862)

### Inferences

**Proposed rule: a "funnel-containment cache".** A cached result for segment S_i is the record R_i = (per-trial records → k_i/n_i with an interval, validated entry set V_i, fingerprint F_i). It may be reused for a new chain configuration **only if all of C1–C3 hold**. C4 and C5 keep the scheme honest.

- **C1 – fingerprint unchanged.** Nothing in S_i's dependency closure has changed. The closure is S_i's own code, weights and parameters, plus every shared resource S_i reads:
  - simulator and physics settings (dt, substeps, solver iterations), asset and URDF versions;
  - the DR ranges that act *during* S_i;
  - controller type and gains;
  - the sensor and camera configuration and perception model S_i reads;
  - success-checker and verifier code (versioned, as the 2026 contract papers say).

  This is Bazel's "re-run only if the test or its dependencies changed", with the dependency graph spanning both code and simulation configuration.
- **C2 – entry containment.** The *new* upstream's success-conditioned exit distribution lies inside V_i, with margin, on every interface variable S_i's outcome depends on. V_i is the region S_i was actually tested on, not its nominal precondition. This is the Q1 condition written as a cache-validity check.
- **C3 – the boundary is complete.** The boundary snapshot or interface captures all state that affects S_i: velocities, controller targets, policy memory and action-chunk queue, per-env DR parameters, sensor filter state. If S_i's policy carries memory across the boundary, either include that memory or move the boundary.
- **C4 – the evidence is still sufficient.** The cached counts must still meet the chain-level failure budget (Q4). If they do not, top them up with more runs.
- **C5 – a periodic integration check.** At milestones, run full-chain episodes and compare observed chain success with ∏ p̂_i. A significant shortfall means C3 is violated somewhere, a hidden coupling. The fix is to add the missing interface variable or move the boundary.

**What to re-run after a change:**
- If C1 fails for S_i, re-test S_i. Then re-check C2 for S_{i+1} against S_i's new exit distribution.
- If only C2 fails, re-test S_i from the new upstream exit states, or extend V_i to cover them.
- Keep propagating downstream and stop at the first segment whose C2 still holds. At that point the funnel has "absorbed" the change, and all later segments keep their cached results.
- A change to a shared resource (simulator version, physics settings, an asset, a DR range, the controller) invalidates every segment whose fingerprint includes it.

**Cache per-trial records, not only pass rates.** Store (start state or interface variables, DR parameters, seed, outcome) for every trial. Many changes can then be answered *without new runs* by re-weighting the cached trials, through importance weighting or post-stratification. Examples are a new upstream whose exit distribution lies inside the old bank, or deployment on a sub-range of the old DR range. This needs enough cached trials in the new region. Note that a success rate under a *narrower* DR range is not automatically bounded by the cached average; it has to be re-estimated from the trials that fall in that range.

**Never cache failures or marginal passes** (as Bazel does). For segments known to be stochastic (all physics segments in Isaac Lab), the cached object is a count with a confidence interval, never a pass bit.

**Suggested classification for the team's chains.** These are inferences, not sourced:

| Segment type | Typical coupling to downstream | Cache policy |
|---|---|---|
| Rule-based or planned free-space approach / transit (SkillGen-style) | Only through the end pose error (and "no contact / no disturbance") | **Test once.** Re-test only on C1 changes: robot model, planner or IK config, controller gains, collision geometry, scene layout or obstacles. C2 holds if the downstream was tested over the approach's pose-error tolerance. |
| Retreat after place or release | Can drag or tip a freshly released object. The claim "does not affect downstream stability" is a **postcondition that must be measured** | Test once **from the place segment's real exit states** (object just released, maybe not settled). Postcondition: object Δpose < ε and \|v\| < δ until settled. Certify the disturbance rate (for example 0 disturbances in 59 runs means ≤5% at 95%; 0 in 299 means ≤1%). Re-test when the place segment's exit distribution moves outside the tested bank (C2), or on gripper or controller changes (C1). |
| Perception ("look") | Object-pose error feeds pick | Cache keyed on camera config, perception model, lighting and texture DR. Test pick over an *injected* pose-error range. C2 = perception error distribution inside that range. |
| Grasp / pick | In-hand pose (offset, tilt), grip force and slip feed carry, place and pour. This is the **main coupling variable** | Re-test the grasp on any grasp-policy, gripper, object or friction-DR change. Re-check C2 for place or pour on the in-hand-pose variables. |
| Carry / transfer | In-hand slip and arm configuration at arrival | Usually cacheable if in-hand pose is the interface variable. Invalidated by speed or controller-gain changes, or a change in object mass or friction DR. |
| Place / pour (contact-rich) | Final object state | Re-test on its own C1 changes or when upstream exits leave V_i. |
| Coordination-type bimanual phases (DexMimicGen "coordination") | Tight two-arm coupling | **Do not split.** Validate as one segment. |
| Segments where an end-to-end VLA carries history or action chunks across the boundary | Hidden policy state | Split only if the snapshot includes the policy state and the cut falls on a chunk boundary. Otherwise validate the joint segment. |

- **How to check containment (C2), simplest first.**
  1. Per-variable range or box check with a margin. This is conservative when V_i was sampled widely.
  2. Distance to the nearest tested start state.
  3. A DSC-style initiation classifier or T-STAR-style discriminator trained on tested starts.
  4. A two-sample shift test (per-variable KS, or MMD) between the old and new upstream exits. If no shift is detected and the test has adequate power, reuse.

  Bank coverage (Wilks, my calculation): with n i.i.d. upstream exit samples, the sample maximum of one scalar interface variable is a 95%/95% one-sided upper tolerance bound once n ≥ 59, and [min, max] covers ≥95% of the distribution with 95% confidence once n ≥ 93. These figures are per variable; several variables need more samples.

### Gaps
- I found no paper that applies software regression test selection or change-impact analysis specifically to robot skill chains. The Bazel mapping and C1–C5 are my own synthesis.
- I found no quantitative source on how often hidden coupling breaks product-of-segment predictions in Isaac Lab or similar simulators.
- Beyond the `reset_to` docstring, I found no official guidance on carrying per-env DR parameters with snapshots in Isaac Lab.

---

## Q4. How many episodes does a segment need, and how should per-segment success be composed into whole-task success?

### Takeaway
The chain rule gives an **exact** product: P(chain) = ∏ᵢ P(Sᵢ | S₁…Sᵢ₋₁). This needs no independence assumption between segment events, *provided each segment is tested from the true success-conditioned upstream exit distribution*. The product rule "fails" when segments are tested from nominal or idealized starts, or when the snapshot misses hidden state. The rule itself is not at fault. The independence that is actually needed is independence of the *test data* (separate experiments), which holds by construction.

The robot-evaluation statistics literature recommends:
- exact (Clopper–Pearson) or Wilson intervals rather than normal approximations;
- always stating the number of trials;
- cluster or paired bootstrapping when trials share setups.

20–40 trials is common but gives weak bounds. My calculations show that certifying a chain once, segment by segment, needs **more** trials than certifying the whole chain, because the failure budget is split across segments. Segment testing saves effort only by reusing evidence already accumulated on unchanged segments, by using shorter runs, and by making failures easier to diagnose.

### Cited Findings
- **Reporting practice.** Reports should state the number of evaluations, not only a percentage, because the same percentage over different trial counts supports different conclusions. [summary] — [Kress-Gazit et al., "Robot Learning as an Empirical Science: Best Practices for Policy Evaluation" (arXiv 2409.09491, 2024)](https://arxiv.org/pdf/2409.09491)
- **Tighter bounds.** A TRI paper uses a bound tighter than Clopper–Pearson and argues that more rollouts buy higher confidence and tighter bounds. [summary] — [Vincent et al., "How Generalizable Is My Behavior Cloning Policy?" (arXiv 2405.05439, 2024)](https://arxiv.org/html/2405.05439v2)
- **Trial counts in practice.** Many studies report success rates from about 20–40 trials, often with no statistical assurance. SureSim combines a small real-world set with a large simulation set through prediction-powered inference to get tighter finite-sample intervals. [summary] — [SureSim, "Reliable and Scalable Robot Policy Evaluation with Imperfect Simulators" (arXiv 2510.04354, Oct 2025)](https://arxiv.org/html/2510.04354v1)
- **Recommendations in a recent survey.**
  - Normal-approximation intervals break down near 0 or 1, so use Wilson or exact Clopper–Pearson intervals.
  - 20/20 successes gives a two-sided 95% lower bound of about 83.2%.
  - 0 failures in 20 trials gives a one-sided 95% upper bound on the failure rate of about 13.9%.
  - Trials that share setups, operators or sessions may be correlated, so use cluster or paired bootstrapping at the task, run or site level.
  - A sequential test for comparing imitation-learning policies with 10–50 trials reportedly cuts trials by up to 32% at equal power.

  [summary] — [Physical AI survey (arXiv 2610.21171, probably mid-October 2026)](https://arxiv.org/pdf/2610.21171). I checked both numerical examples: 0.025^(1/20) = 0.832 and 1 − 0.05^(1/20) = 0.139.
- **Chain-level metrics in 2026 papers.**
  - MUCO reports per-unit success, error propagation and failure containment with 95% Wilson intervals. [summary; the abstract page does not define these metrics] — [arXiv 2610.19913](https://arxiv.org/abs/2610.19913)
  - Orchestra uses *Average Success Length* (ASL), the number of subtasks completed in sequence. [page] — [arXiv 2610.18352](https://arxiv.org/abs/2610.18352)
  - SPELL uses SR_n, the fraction of 30 episodes that finish at least the first n consecutive skills. [summary] — [arXiv 2611.37211](https://arxiv.org/html/2611.37211)
  - LiLo-VLA counts success only if the whole skill sequence completes in the required order, and verifies subtask success by hand because occlusion and clutter make automatic checks unreliable. [summary] — [LiLo-VLA, arXiv 2602.21531 (Feb 2026)](https://arxiv.org/pdf/2602.21531)

### Inferences (all numbers are my calculations)
- **Exact decomposition.**
  - P(chain success) = ∏ᵢ P(Sᵢ | S₍<ᵢ₎).
  - P(chain fail) = Σᵢ P(S₍<ᵢ₎) · P(Fᵢ | S₍<ᵢ₎) ≤ Σᵢ P(Fᵢ | S₍<ᵢ₎) (union bound).

  Each conditional is estimated without bias by starting Sᵢ from a bank of *successful* upstream exits drawn from the real upstream under the deployment DR. The union bound turns a chain target into a **failure budget** that can be split across segments.
- **Ways to compose the estimates.**
  - *Simultaneous bound (Bonferroni):* compute each segment's one-sided lower bound at level α/k. The product of these lower bounds is a valid (1−α) lower bound on chain success, because the product is monotone in each factor.
  - *Bayesian product:* give each segment a Beta(kᵢ+1, nᵢ−kᵢ+1) posterior, sample, multiply, and take the 5% quantile. This is valid because the segment experiments are independent data sets.
  - In both cases, *cluster* trials by start snapshot if a snapshot is run more than once.
- **Zero-failure sample sizes** to show p ≥ p₀ with 95% confidence, n = ⌈ln 0.05 / ln p₀⌉:

  | p₀ | 0.80 | 0.90 | 0.95 | 0.975 | 0.98 | 0.99 |
  |---|---|---|---|---|---|---|
  | n | 14 | 29 | 59 | 119 | 149 | 299 |

- **Exact two-sided 95% intervals for typical counts** (Clopper–Pearson; Wilson is similar):

  | Result | Interval |
  |---|---|
  | 29/30 | [0.828, 0.999] |
  | 30/30 | [0.884, 1] |
  | 45/50 | [0.782, 0.967] |
  | 47/50 | [0.835, 0.987] |
  | 48/50 | [0.863, 0.995] |
  | 49/50 | [0.894, 0.999] |
  | 50/50 | [0.929, 1] |
  | 95/100 | [0.887, 0.984] |
  | 98/100 | [0.930, 0.998] |

  Differences such as 47/50 versus 49/50 cannot be told apart at n = 50.
- **The product falls quickly.** Four segments at 0.95 each give 0.815, against a union-bound floor of 0.80. Targeting ≥ 0.90 for the chain needs a per-segment failure rate of about ≤ 0.025 when the budget is split evenly.
- **Certifying once is cheaper end to end; reuse is what pays.** Example: a 4-segment chain with target ≥ 0.90 at 95%.
  - Whole chain: 29 zero-failure full episodes.
  - Segment by segment with an even budget (0.025 each): 119 zero-failure runs *per segment*, or 174 with Bonferroni.
  - With reuse: suppose three unchanged segments already hold 300/300 each (Bonferroni upper failure bound 0.0145 each). The one changed segment then needs about **76** zero-failure runs. With 1000/1000 cached, it needs about **49**. With only 100/100 cached, the budget is already used up.
  - Break-even: segment testing wins when n_changed × T_segment < n_chain × T_chain. Here that means T_segment < 0.38 T_chain (with 300-run caches) or < 0.59 T_chain (with 1000-run caches).
  - Bayesian view with uniform priors: three cached segments at 300/300 plus a changed segment at 50/50 give a chain 5% lower bound of **0.933**. 50 full chains at 50/50 give **0.943**. Four segments at 50/50 each give only **0.859**.
  - Conclusion: build up large counts cheaply on stable segments (short segments, many parallel envs), spend new runs only on the changed segment, and keep a small full-chain integration test (C5).
- **Per-segment sizing rule of thumb.** Choose a chain target and α, then allocate the failure budget across segments in proportion to how often each one changes. Stable, near-deterministic segments (planned transit, retreat) get small budgets backed by large cached n; frequently edited segments get most of the budget. Size each segment with the zero-failure table, or with exact binomial or sequential tests when failures occur. Sequential stopping (stop as soon as the bound clears or fails) saves trials.
- **Diversity of start states beats repeats.** With non-reproducible physics, many distinct start snapshots with a single run each estimate the conditional success rate with the least correlation. If snapshots are repeated, use a cluster bootstrap by snapshot, as the survey recommends for correlated trials.

### Gaps
- I found no published empirical comparison of a product of segment estimates against measured chain success in Isaac Lab or a similar simulator.
- One search summary credits Orchestra with "85% success on isolated skills but under one subtask on average with the full instruction". That figure is **not** on the abstract page and was not verified. Do not cite it without reading the full paper.
- I found no source with a recommended trial count specific to robot segment-level validation.

---

## Q5. Recent papers (preferably 2026-10-13 to 2026-12-13) on subtask-level evaluation or validation reuse

### Takeaway
Work from October to December 2026 converges on four things:
- unit or skill contracts with an explicit initiation condition and observable success and failure criteria;
- verifying each unit on its own;
- runtime verifiers or progress evaluators that decide when to advance;
- chained metrics (ASL, SR_n, per-unit success, error propagation) that expose compounding errors.

MUCO comes closest to validation reuse: it avoids "re-executing verified MUs" and reuses checkpoints "for equivalent MUs across tasks". No paper I found states when a previously verified unit must be **re-tested** after a change. That is the gap the Q3 rule fills.

### Cited Findings
- **MUCO — "A Mani-Unit-Structured Manipulation Framework for Compositional Long-Horizon Robot Tasks"** (Wei, Yao, Shang, Wu, Li, Wang; arXiv 2610.19913, v1 **2026-10-14**). [page] — [arXiv 2610.19913](https://arxiv.org/abs/2610.19913)
  - A manipulation unit (MU) is "defined by a local goal, an initiation condition, and observable success and failure criteria". "MUs are learned and verified individually."
  - MUCO builds an MU sequence from language and vision and sends each MU to a policy from a frozen capability registry. Visual verification "checks MU outcomes against success and failure criteria and governs transitions".
  - It allows "retry or fallback to another model from the current state without re-executing verified MUs", and "checkpoint reuse for equivalent MUs across tasks without new demonstrations or updates".
  - It is evaluated on RLBench, RoboTwin 2.0 and five real tasks, and claims higher complete-task success, stronger failure containment and lower error propagation.
  - The 95% Wilson intervals and per-unit metrics come from a search summary only.
- **Orchestra — "Let the Mind Conceive, Let the Hand Achieve: Coupling Grounded Action and Progress Evaluation for Long-Horizon Manipulation"** (Wen et al.; arXiv 2610.18352, v1 **2026-10-13**). [page] — [arXiv 2610.18352](https://arxiv.org/abs/2610.18352)
  - An agent harness splits the instruction into ordered subtasks. A separately trained **progress evaluator** decides when to advance.
  - The new **RMBench-Compose** benchmark tests whether policies trained on atomic instructions and short trajectories can run longer subtask sequences.
  - Results: ASL of 7.35 subtasks, 2.46× HarnessVLA; 68.22% mean success across nine RMBench tasks, +26.22 percentage points over Mem-0; a 25.0% mean ASL improvement on four real multi-step tasks.
- **SPELL — "Long-horizon Compositional Manipulation via Meta-Network Dynamic Adaptation"** (arXiv 2611.37211, November 2026 by ID). It reports SR_n over 30 real episodes, with mean SR 0.56 against 0.31 for an adapted π0.5. The advantage grows with horizon, to 2.7× at SR₃. [summary] — [arXiv 2611.37211](https://arxiv.org/html/2611.37211)
- **Grana — "Compositional Reward Modeling for Long-Horizon Robot Manipulation"** (arXiv 2611.24926, November 2026 by ID). It composes subtasks for progress prediction rather than for policy success, and reports reductions in RMSE. [summary] — [arXiv 2611.24926](https://arxiv.org/pdf/2611.24926)
- **LADDER — "A Long-Horizon Robot Manipulation Benchmark"** (arXiv 2610.18053, about 2026-10-13 by ID). It has three suites that separate task horizon from scene clutter. [summary] — [arXiv 2610.18053](https://arxiv.org/pdf/2610.18053)
- **"Physical AI: A Survey of Models, Learning, Systems, and Open Challenges"** (arXiv 2610.21171, about mid-October 2026 by ID). Its statistics guidance is summarized under Q4. [summary] — [arXiv 2610.21171](https://arxiv.org/pdf/2610.21171)
- **Papers just before the window (probably 2026-10-08 to 10-12, by ID):**
  - **ManiUnit** (arXiv 2610.12089) reports per-skill success rates because a single task-level score cannot show which skill fails, or when an early failure stops later skills from being tested. [summary] — [arXiv 2610.12089](https://arxiv.org/pdf/2610.12089)
  - **Skill-V** (arXiv 2610.11781) uses versioned, falsifiable skill contracts with deterministic validation before a commit. [summary] — [arXiv 2610.11781](https://arxiv.org/pdf/2610.11781)
  - **BT-Agent** (arXiv 2610.13862) uses behavior-tree guards and multi-fidelity evaluation. [summary] — [arXiv 2610.13862](https://arxiv.org/pdf/2610.13862)
- **Background from earlier in 2026:**
  - LiLo-VLA (arXiv 2602.21531): whole-sequence success, human-verified subtasks, 85% average on eight real tasks and 44% on an ultra-long suite where baselines scored 0%. [summary] — [arXiv 2602.21531](https://arxiv.org/pdf/2602.21531)
  - "Harnessing Agent Skills" (arXiv 2606.20631): versioned contracts and verifiers. [summary] — [arXiv 2606.20631](https://arxiv.org/html/2606.20631)

### Inferences
- **The 2026 trend matches the team's direction.** Each segment gets a contract (initiation condition plus success and failure criteria), is verified on its own, and is gated at runtime. Chained metrics (ASL, SR_n) expose compounding. MUCO's "initiation condition" and "success and failure criteria" are exactly the pre- and postconditions the Q1 containment condition needs.
- **The recent papers do not address the statistical reuse question.** None says how much evidence a verified unit carries forward, or what change invalidates it. MUCO's reuse "without new demonstrations or updates" is a *capability* claim, not a *validation* claim, as far as the abstract shows. The fingerprint + containment + completeness rule (Q3 C1–C5) and the failure-budget arithmetic (Q4) are what the team would add.
- **Orchestra's progress evaluator is a learned postcondition checker.** In the Q3 scheme it is part of each segment's fingerprint. Changing the evaluator changes what "segment succeeded" means, so cached success counts for segments it judges become invalid.

### Gaps
- Most 2026 papers were seen only as search summaries. Only MUCO's and Orchestra's abstract pages were read. Dates for the others are inferred from arXiv ID order.
- In the date window, I found no paper specifically on regression test selection or validation-result reuse for learned robot skills, whether in Isaac Lab or elsewhere.
- I did not check whether any 2026 paper empirically compares chained success with the product of isolated-skill success. The only lead (Orchestra's "85% isolated" figure) is unverified.
