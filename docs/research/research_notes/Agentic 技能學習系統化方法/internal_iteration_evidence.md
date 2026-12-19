# Internal iteration evidence: Pour-Water, Insert HDMI and Packing as evidence for five problems in agentic robot-skill learning

Scope note. Sources were read in the order asked. The Artifact tool was available. Two reads (5ThPp3P8PrLYbLMmgiyyRF and E5daNVbZhKwu3QPhh1ow4F) first failed with a network timeout and worked on a retry. All five artifacts were read, through the inline head and by grepping the saved HTML. The deeper parts of the long pages (Pour-Water report tabs "lessons", "log", "milestones"; HDMI report §7 and appendices A, B, I; Packing report R1–R6) were extracted to text and grepped. Memory notes and local docs fill in the rest.

Short source keys used below:
- PW-report = Pour-Water report "OpenArm＋O6 Agent 調姿態報告" https://claude.ai/artifact/5ThPp3P8PrLYbLMmgiyyRF (covers 2026-11-09 to 11-18, P0–P4c, plus the milestone tab)
- PW-status = Pour-Water status page "OpenArm 進度總覽" https://claude.ai/artifact/9nw63mnsehpAcyM9KUHbNd
- PW-runtime = Pour-Water deploy-v3 runtime map https://claude.ai/artifact/5UFZTPBQeNT51QmvKSHM3V
- HDMI-report = "HDMI 插入技能提煉計畫" technical report v28 https://claude.ai/artifact/7hkNgARsE2cm9dyGvCH8Vr
- PK-report = "Packing 技能迭代報告" https://claude.ai/artifact/E5daNVbZhKwu3QPhh1ow4F
- MEM/<file> = /home/asus/.claude/projects/-home-asus-Gits-IsaacLab-GR00T/memory/<file>
- PK-recipe = /home/asus/Gits/IsaacLab-GR00T-agent_dex/agents/openarm-agentbot/docs/milestones/packing/SKILL_RECIPE.md
- PK-plan = /home/asus/Gits/IsaacLab-GR00T-agent_dex/agents/openarm-agentbot/docs/milestones/packing/PLAN.md
- RUNBOOK = /home/asus/Gits/IsaacLab-GR00T/agents/openarm-agentbot/docs/SKILL_LIBRARY_RUNBOOK.md

Problem codes: (1) env, task and sensors not specified step by step up front, (2) methods that cannot run on the real robot (privileged GT, idealized sensors), (3) choice of base libraries, (4) skills do not transfer across scenes, tasks or objects, (5) validation episodes run one after another instead of as parallel envs.

## Q1. Pour-Water (OpenArm + O6): rounds, failures, root causes, when found, which problem, what would have prevented them

### Takeaway
Pour-Water ran about 30 test rounds between 2026-11-09 and 12-04: P0b to P4c, R0–R3-G, then milestones M1-3 to M5 and v4 prep. The recurring cost came from facts the agent and harness learned only by running: the env's success signals were unusable, camera intrinsics and DR conditions were wrong, the reset knocked the bottle, and grasp information was missing (problem 1). GT reads were hidden in verifiers, stops, recovery triggers and even the deployed pour skill (problem 2). The last of these was found only 11 days after deployment.

### Cited Findings
Timeline (counts and dates from MEM/openarm-agent-p0.md, MEM/openarm-residual-rl-status.md and MEM/openarm-m4-m5-status.md unless noted):
- **P0b–P0c, 11-09.** Human constants 50/50. P0c, Claude tuning, 10/10 at a median 86k tokens. The camera bug was found here: `set_intrinsic_matrices` needs focal_length=2.12, otherwise the render uses fx 640. The HD720 intrinsics never took effect (530 set, 640 rendered), giving a 37–53 mm estimate error. Camera pose DR disagreed with the reported pose, a shared ~12 mm offset. Maps to problem 1. — [MEM/openarm-agent-p0.md](/home/asus/.claude/projects/-home-asus-Gits-IsaacLab-GR00T/memory/openarm-agent-p0.md); [PW-report log tab](https://claude.ai/artifact/5ThPp3P8PrLYbLMmgiyyRF)
- **P1.1, 11-09.** Agent without grasp information (A): reported 4/10 at 319k tokens, and every episode hit the 300k cap. Agent with a skill entry (B): 10/10 at 61k tokens, cost ratio 0.19. One round later (P1.2, 11-11), A turned out to be really 0/10. "mug_lifted" counted tipped mugs because a tipped mug raises its origin by ~3.5 cm. The env's `mug_grasped` was never True in 1,674 `check()` calls, human 50/50 episodes included, because its finger-angle template does not match the mug grasp. Problem 1 (success semantics not specified). Prevention: a verifier that is shown to catch false successes before any success rate is trusted. — [MEM/openarm-agent-p0.md](/home/asus/.claude/projects/-home-asus-Gits-IsaacLab-GR00T/memory/openarm-agent-p0.md); [PW-report log tab](https://claude.ai/artifact/5ThPp3P8PrLYbLMmgiyyRF)
- **Agent did not know the hand frame.** It kept rpy at 0, and 9 cells reached the 300k token cap. The fix was a hand-axis description in the prompt. Problem 1 (embodiment conventions not given up front). — [PW-report log tab](https://claude.ai/artifact/5ThPp3P8PrLYbLMmgiyyRF)
- **P1.1′ round 1, 11-11.** A′ was really 0/10 (seed 110 pushed the mug, 116 introspected the API to reach `run_skills`). C stopped after 0/6 valid because the agent called `api.reset` and `api.log.end_episode` itself. Fix: a 7-function AgentApi whitelist plus guard cells. Problem 2 (the agent used privileged or hidden simulator API). — [MEM/openarm-agent-p0.md](/home/asus/.claude/projects/-home-asus-Gits-IsaacLab-GR00T/memory/openarm-agent-p0.md); [PW-report log tab](https://claude.ai/artifact/5ThPp3P8PrLYbLMmgiyyRF)
- **Model pilot.** gpt-6-astra 0/3 and gpt-6.1-sol 0/3. The note concludes: "Model switch doesn't help; bottleneck is grasp-pose discovery". A grasp hint (handle direction plus wrist range) gave 3/3, but both runs picked the range centre, which equals the human constant ("hint leaked the answer"). The off-centre hint gave 1/3. That run was distilled to P11pH2 and passed freeze replay at 45/50 with DR off. About 5 agent rounds were spent on grasp discovery. Problems 1 and 2: missing task information, then a hint that leaked the answer. — [MEM/openarm-agent-p0.md](/home/asus/.claude/projects/-home-asus-Gits-IsaacLab-GR00T/memory/openarm-agent-p0.md)
- **P1.3 collection with DR on, 11-12.** Human constants 200/246 (81.3%). P11pH2 199/524 (38.0%; 123 tipped or dropped). Freeze replay with DR off (45/50) did not predict DR-on collection. Waste: 524 collection attempts on a constant set gated under the wrong condition. Problem 1 (the evaluation condition, DR on, was not part of the spec). The fix was a user rule: iterate and gate with DR on to 90–95%. P11pH3 then passed at round 10 (dev 19/20, gate 46/50, ~202k tokens) and collected 50/54 (92.6%). — [MEM/openarm-skill-gate-dr-on.md](/home/asus/.claude/projects/-home-asus-Gits-IsaacLab-GR00T/memory/openarm-skill-gate-dr-on.md)
- **P3.2.** The hybrid with DR on scored 30/50 because the DR approach offsets also moved the VLA handoff point. Removing them gave 49/50 at the nominal handoff. Problem 1 (the VLA's training distribution was not part of the interface spec). — [PW-report lessons tab](https://claude.ai/artifact/5ThPp3P8PrLYbLMmgiyyRF); [MEM/openarm-agent-p0.md](/home/asus/.claude/projects/-home-asus-Gits-IsaacLab-GR00T/memory/openarm-agent-p0.md)
- **P3.4 LLM repair failed, 11-13.** Repaired 0/7. The root cause was first misread. It was the initial state: DR right-hand idle noise touched the bottle at reset (64/713 DR-on resets tilted more than 3°). The reset fix took bottle knocks from 7 to 1 in 150. Problem 1 (unvalidated reset distribution). — [MEM/openarm-agent-p0.md](/home/asus/.claude/projects/-home-asus-Gits-IsaacLab-GR00T/memory/openarm-agent-p0.md); [PW-report lessons tab](https://claude.ai/artifact/5ThPp3P8PrLYbLMmgiyyRF)
- **Earlier env bug.** The env reset lacked `thumb_cmc_yaw=1.05`. Demos start at 1.05 and rollouts at about 0.33, which explained 14/23 closed-loop VLA eval failures (Fisher p=0.0014). Problem 1. — [MEM/pourwater-thumb-reset-bug.md](/home/asus/.claude/projects/-home-asus-Gits-IsaacLab-GR00T/memory/pourwater-thumb-reset-bug.md)
- **P4.2 and P4b recovery skills.** v1 65% became v2 80%. `on_table.v3` scored 18/20 on the seeds it was tuned on, but only 25/30 on fresh seeds, so it was rejected. Lesson recorded: "准入只看新 seed" (admission counts only fresh seeds). — [PW-report lessons/arch tabs](https://claude.ai/artifact/5ThPp3P8PrLYbLMmgiyyRF); [MEM/openarm-residual-rl-status.md](/home/asus/.claude/projects/-home-asus-Gits-IsaacLab-GR00T/memory/openarm-residual-rl-status.md)
- **Residual RL R0–R2, 11-15/16.** R0 parity 25/20/16. R1, whose actor sees the TRUE mug pose and so gives a privileged upper bound, scored 30/30/28. R2 (actor on perceived pose, asymmetric critic) scored 27/28/28 after 7.6 h of training plus 3.5 h of benchmarking (144 envs × 100 iterations). The pattern is a GT upper bound first, then the deployable version. Problem 2, handled correctly here. — [MEM/openarm-residual-rl-status.md](/home/asus/.claude/projects/-home-asus-Gits-IsaacLab-GR00T/memory/openarm-residual-rl-status.md); [PW-runtime §7](https://claude.ai/artifact/5UFZTPBQeNT51QmvKSHM3V)
- **R3 coupling.** The R2 grasp holds the mug ~12 mm / ~5° off the base in-hand pose, so the open-loop place missed. Recovery went from 32 (base) to 29–34/40. Two more RL trainings followed, R2b (in-hand weight 1) and R2c (weight 5), each 144 env × 100 iterations. Neither improved recovery (30/40 each). The real fix was closed-loop place (R3-E: R2 open 34 → measure 43 → VLA 45/50, McNemar p≈0.012–0.013). Problem 4: a skill change broke a downstream skill. Waste: about two RL train+bench cycles, of the order of R2's 7.6 h + 3.5 h each. — [PW-report factory tab ⑥⑦](https://claude.ai/artifact/5ThPp3P8PrLYbLMmgiyyRF); [MEM/openarm-residual-rl-status.md](/home/asus/.claude/projects/-home-asus-Gits-IsaacLab-GR00T/memory/openarm-residual-rl-status.md)
- **R3-F, 11-19/20.** "Blind" measures came from SAM3: the "black mug" score fell below 0.2 under partial hand occlusion, and a "black cup" fallback recovered 6 of 8. The new reach_guard first regressed the success rate (NEW v1 41/39 vs OLD 44/45) through false blocks on wrist joints. The fixed v2 reached 50/50. Fresh 3500–3549 gave 49+48/50, and M1 admission passed. Problem 3 (base perception model behaviour under occlusion). — [MEM/openarm-residual-rl-status.md](/home/asus/.claude/projects/-home-asus-Gits-IsaacLab-GR00T/memory/openarm-residual-rl-status.md); [MEM/check-before-claiming-gains.md](/home/asus/.claude/projects/-home-asus-Gits-IsaacLab-GR00T/memory/check-before-claiming-gains.md)
- **GT gates removed late.** M1-3 (11-21) replaced the GT gates in `repair.py` (`_holding`, retry on `mug_placed`/tilt, final `mug_placed`) with `--deploy_verifiers`. Results matched: DEP 49+49 = GTV 49+49. M1-5 (11-22) replaced the GT VLA stops with proprioceptive `PickStop`/`ReleaseStop`. In M3 (11-22), the M1-5 fresh result was corrected from 48/50 to 47/50 because seed 4109 had been "saved by a GT-triggered recovery (harness task_done after pour)". Problem 2, found 1–2 milestones after the code was written. — [MEM/openarm-residual-rl-status.md](/home/asus/.claude/projects/-home-asus-Gits-IsaacLab-GR00T/memory/openarm-residual-rl-status.md); [PW-status](https://claude.ai/artifact/9nw63mnsehpAcyM9KUHbNd)
- **The deployed skill read GT.** On 12-04 it was found that the deployed v3 pour skill "reads bottle/mat/cabinet poses from sim obs (GT) — undisclosed before". Fixing it needs re-admission (v4, `perception.bottle_cyl.v1`). That admission is blocked because the FluxVLA 150k checkpoint was deleted in a disk cleanup. Problem 2, found 11 days after deployment on 11-23. — [MEM/openarm-agentbot-migration.md](/home/asus/.claude/projects/-home-asus-Gits-IsaacLab-GR00T/memory/openarm-agentbot-migration.md); [MEM/openarm-m4-m5-status.md](/home/asus/.claude/projects/-home-asus-Gits-IsaacLab-GR00T/memory/openarm-m4-m5-status.md)
- **M4 and M5, 11-23.** "VLA drops mug mid-air" was mostly the skill approach knocking the mug over (the thumb sweeps the rim at mug yaw 39–45°). Fix: `motion.approach_clear.v1`, giving fresh 50/50. In M5 an LLM proposed `clear_m 0.10`. The offline Pink-IK check predicted 11 misses and rejected it. With kinematics feedback the LLM walked 0.10 → 0.03 → 0.01, and the simulator confirmed the predictions (33/36, 36/36, 36/36, 0 false negatives). v3 was admitted at 50/50 fresh with impact reruns 49/50 and 50/50, then deployed. — [MEM/openarm-m4-m5-status.md](/home/asus/.claude/projects/-home-asus-Gits-IsaacLab-GR00T/memory/openarm-m4-m5-status.md); [PW-runtime §4](https://claude.ai/artifact/5UFZTPBQeNT51QmvKSHM3V)
- **No demo has been used yet.** The "one human demo → skill" path (M6) is still only planned: "尚無錄好的人類倒水示範" (no human pour demo has been recorded yet). Every Pour-Water skill so far started from the human constants in `gr00t_script`. — [PW-status](https://claude.ai/artifact/9nw63mnsehpAcyM9KUHbNd); [PW-report milestones tab](https://claude.ai/artifact/5ThPp3P8PrLYbLMmgiyyRF)
- **Lessons table on PW-report.** It distils the trial and error into rules:
  - success = lifted AND tilt ≤30°, verifier first (P1.1: reported 4/10, really 0/10; P4b: 11 of 17 old judgements wrong)
  - re-verify place when the grasp changes (P1.2 candidate A 0/50)
  - keep the handoff inside the VLA distribution (30/50 → 49/50)
  - recovery library first, LLM as backup (P3.4 0/7; one tool retried 4 times cost 83k tokens)
  - fresh-seed admission (18/20 → 25/30)
  - fix camera extrinsics and intrinsics before worrying about depth noise (12–14 mm → 1.9–2.9 mm)
  - open-loop CEM could not fix directional error (16 → 14/30)
  — [PW-report lessons tab](https://claude.ai/artifact/5ThPp3P8PrLYbLMmgiyyRF)
- **Infra traps that cost runs:**
  - .136 display DPMS blanking slowed the GUI sim 6× (episode 84 s → 500 s)
  - Pink IK built one 1.9 GB mesh model per env, so 48 envs used 57 GB RAM plus 51 GB swap
  - per-step RL noise at 60 Hz knocked every grasp out (0/8)
  - a checkpoint sort by `sort -t_ -k3` picked model_75
  — [MEM/openarm-agent-p0.md](/home/asus/.claude/projects/-home-asus-Gits-IsaacLab-GR00T/memory/openarm-agent-p0.md); [MEM/openarm-residual-rl-status.md](/home/asus/.claude/projects/-home-asus-Gits-IsaacLab-GR00T/memory/openarm-residual-rl-status.md)
- **Parallel envs work for RL only.** Residual RL used 144 parallel envs. A single env is render-bound (~9 steps/s), "so more envs are nearly free" (48 envs ≈ 160 s per iteration of 48 episodes). Validation and admission episodes ran one by one through `chain_local.sh` at ~2 min per episode with the VLA over LAN. Problem 5. — [MEM/openarm-residual-rl-status.md](/home/asus/.claude/projects/-home-asus-Gits-IsaacLab-GR00T/memory/openarm-residual-rl-status.md); [PW-report lessons tab (RL 吞吐)](https://claude.ai/artifact/5ThPp3P8PrLYbLMmgiyyRF)

### Inferences
- **Problem 1.** Most early waste (P1.1 to P1.3, P3.2, P3.4) would have been avoided by a written env/task contract: which env signals are valid (`mug_grasped` never is), how success is defined (lifted AND upright), camera intrinsics and extrinsics, the DR condition used for gating, the reset distribution, and the hand frame conventions. Each item was found 1–3 phases after the round that depended on it.
- **Problem 2.** GT leaks were removed one layer at a time: the API (P1.1′), RL obs (R1→R2), verifiers (M1-3), VLA stops (M1-5), recovery triggers (M3 correction), deployed skill inputs (12-04). A static leak check existed only from 12-06. An up-front "deploy surface" declaration plus a leak check would have caught the pour-skill GT read before admission.
- **Problem 4.** Coupling breaks hit both inside one task (grasp → place, R3) and across machines (.136 lacked the thumb fix). The registry's COUPLED_WITH edges and `Registry.impact()` are the codified answer.

### Gaps
- No total sim-hour accounting for Pour-Water exists in the sources. Only per-run figures are available (e.g. R2 7.6 h + 3.5 h, ~2 min per episode).
- The human-constant gap (90.6% in the old dataset vs 81.3% in P1.3) is recorded as "cause unknown".
- Token totals across all P1.x agent rounds are given per round, not summed.

## Q2. Insert HDMI (UniVTAC, tactile): rounds, failures, root causes, when found, which problem, what would have prevented them

### Takeaway
HDMI ran two tracks. The first, G0–G3 (11-06 to 11-19, about 13 days), had roughly 25 or more sim rounds including 14 G2b smokes and 3 G3 rounds, all failing. It was abandoned when the user ruled that the friction setting it relied on (eps 3e-3) was unrealistic. The second track, S0–S8 (11-19 to 12-07), reached two 40/40 sealed admissions. But on 12-10 the skill's "force" signal turned out to be an ideal simulator wrench with no real-sensor counterpart (problem 2). Under realistic noise, only 24–43% of entry decisions and 4–5% of seat decisions survive. The simulator's ~1 N insertion force is far below the real HDMI spec of ≤44.1 N (problem 1).

### Cited Findings
- **G0, 11-06.** Force sensing failed: the summed gel F_z read 74–93% of mg on a 395 g object. Base friction eps_velocity 0.1 made the plug creep 2–5 mm in hand. The stock push jammed at grasp angles of −6° to −10°. "The dataset only holds successes, so 100/100 says nothing." Problem 1: sensor fidelity and simulator parameters had not been characterized before skill work. — [MEM/hdmi-g0-result-20261106.md](/home/asus/.claude/projects/-home-asus-Gits-IsaacLab-GR00T/memory/hdmi-g0-result-20261106.md)
- **Upstream demos are privileged.** Frame-level analysis of the official UniVTAC demos found "No expert reads tactile". insert_HDMI demos are "aligned in the air to the true pose (within 0.5 mm) before any contact". insert_tube uses a privileged `place_actor(hole_pose)` correction. Problem 2 in the upstream benchmark, so imitating its demos would inherit GT. — [MEM/univtac-demo-behavior-analysis.md](/home/asus/.claude/projects/-home-asus-Gits-IsaacLab-GR00T/memory/univtac-demo-behavior-analysis.md)
- **G1, 11-09.** PASS, but the first run (0/60) was a harness bug: `move_to_pose` lands 3–5 mm off. Cameras see the slot only 13% of the time (head) and 0% (wrist). Problem 1 (sensor coverage was not known up front). — [MEM/hdmi-g2-fail-20261111.md](/home/asus/.claude/projects/-home-asus-Gits-IsaacLab-GR00T/memory/hdmi-g2-fail-20261111.md)
- **G2 through G2c, 11-09 to 11-17.**
  - Tactile direction error was 73°, failing the gate.
  - G2b-0 "chatter" turned out to be an underdamped collect-mode arm PD (stiffness 80 / damping 4) combined with IPC friction alternation.
  - G2b smokes v1–v14 hit force caps (v7 took 5,503 s per grasp) until the user dropped the "rock" probe.
  - Event labels were redefined three times (window, then seat plus edge, then onset).
  - The gate was changed to 3 classes.
  - G2c found that a "false bottom" exists only at the sticky eps 1e-3.
  Problems 1 (simulator dynamics and sensor legibility discovered by trial) and 3 (libuipc/TacEx behaviour). — [MEM/hdmi-g2-fail-20261111.md](/home/asus/.claude/projects/-home-asus-Gits-IsaacLab-GR00T/memory/hdmi-g2-fail-20261111.md)
- **G3 rounds 1–3, 11-17 to 11-19, all FAIL.** Tactile vs F/T: r1 9/30 vs 11/30, r2 5/10 vs 3/10, r3 11/30 vs 15/30. Models trained at eps 1e-3 did not transfer to eps 3e-3 (state3 .81). Recollections followed: eps3_full (~6 h) and eps3_grid (24 grasps). Each G3 main queue was about 10 h. The report says the first three strategy rounds changed motion, readout and closed loop at the same time, so a failure could not be attributed. Problems 1, 4 (no transfer across a friction change) and the user's later ruling that eps 3e-3 is unrealistic. — [MEM/hdmi-g2-fail-20261111.md](/home/asus/.claude/projects/-home-asus-Gits-IsaacLab-GR00T/memory/hdmi-g2-fail-20261111.md); [HDMI-report §3.2](https://claude.ai/artifact/7hkNgARsE2cm9dyGvCH8Vr)
- **New S0–S7 plan, 11-19.** Stages: "first prove the action with GT, then prove the reading, then close the loop", with friction fixed at 1e-3 "and never tuned for success". Gates per stage: S1 GT ≥90%; S2 readout error; S3 model ≥90% of GT; S4 vision drop ≤5 points; S5 candidate ≥90% on fresh seeds; S7 Wilson LB ≥0.90. — [HDMI-report §3, Appendix A](https://claude.ai/artifact/7hkNgARsE2cm9dyGvCH8Vr); [MEM/hdmi-skill-extraction-plan.md](/home/asus/.claude/projects/-home-asus-Gits-IsaacLab-GR00T/memory/hdmi-skill-extraction-plan.md)
- **S-track facts found by running.** Problem 1 throughout:
  - The simulator contact distance d_hat 0.5 mm is larger than the plug–hole clearance of 0.21–0.48 mm, so the plug is always pushed by the wall. Trying d_hat 0.2 hit 1,024 Newton iterations every step from frame 3 (solver did not converge).
  - The "seated" label had to use the lowest vertex minus d_hat, otherwise full insertion was misread as a jam.
  - Seeds gave identical episodes, so variation had to come from grasp force and angle.
  - The simulator was later found not reproducible run to run.
  — [HDMI-report §2, Appendix D, Appendix I](https://claude.ai/artifact/7hkNgARsE2cm9dyGvCH8Vr); [MEM/hdmi-skill-extraction-plan.md](/home/asus/.claude/projects/-home-asus-Gits-IsaacLab-GR00T/memory/hdmi-skill-extraction-plan.md)
- **User rulings that reset the design.** Each corrected an action the agent had invented that a human would not use (problem 2 in the "realizable behaviour" sense):
  - 11-20: in-hand rotation from a stiff 1 mm/s push is "unreasonable behaviour", so the design moved to compliant F/T.
  - 11-23: no peck search (touch transients); follow ForceHarness rules R1–R12.
  - 11-23: the tilt rim probe was closed. The "no window" result: keeping rotation ≤0.2° needs ≤0.3 N, while a readable direction signal needs ≥0.48 N.
  — [MEM/hdmi-skill-extraction-plan.md](/home/asus/.claude/projects/-home-asus-Gits-IsaacLab-GR00T/memory/hdmi-skill-extraction-plan.md); [HDMI-report §7, Fig. 22](https://claude.ai/artifact/7hkNgARsE2cm9dyGvCH8Vr)
- **S2 readout, 11-22.** Run on H100 (240 fits, 5.2 h). T1 failed: a single static rim press gives a direction error p90 of 98–151°. Lesson recorded: "check earlier gate reports (G2/G2b) before designing a new readout". The G2 report had already shown that one static press is not enough. Problem 1, here in the sense that prior findings were not carried into the next design. — [MEM/hdmi-skill-extraction-plan.md](/home/asus/.claude/projects/-home-asus-Gits-IsaacLab-GR00T/memory/hdmi-skill-extraction-plan.md)
- **Duplicate work across sessions, 11-25.** The user told the mainline to "reuse the ForceHarness session's design". The FH session had already finished vision (head plus 9° wrist cam), so the mainline S4 stock-camera audit "superseded". LESSON: "before any HDMI design/sim step, check the FH session's latest messages + rules file". Problem 1 (task knowledge scattered over sessions). — [MEM/hdmi-skill-extraction-plan.md](/home/asus/.claude/projects/-home-asus-Gits-IsaacLab-GR00T/memory/hdmi-skill-extraction-plan.md)
- **LLM-in-loop contact control.** F3b: a real LLM agent deciding each step got 0/3 inserted, using 19 decisions and about 280k tokens. The approach moved to rules written after failure analysis, which run at 0 tokens. — [HDMI-report Appendix I](https://claude.ai/artifact/7hkNgARsE2cm9dyGvCH8Vr)
- **Skill admissions.**
  - F3f, first try: 33/40 with 7 false seats, from correcting only one tilt axis. The second admission reached 40/40.
  - The verification line found two bugs on frozen snapshots (wrist mask treated as convex; tilt reinsertion turning 0°), fixed in v2 and v3.
  - v3, v4 and v5.1 each reached 40/40 on sealed lists (Wilson LB 0.912).
  - v5 failed the hidden-bias gate at 26/30.
  — [HDMI-report §3.3 table, Appendix B](https://claude.ai/artifact/7hkNgARsE2cm9dyGvCH8Vr); [MEM/hdmi-skill-extraction-plan.md](/home/asus/.claude/projects/-home-asus-Gits-IsaacLab-GR00T/memory/hdmi-skill-extraction-plan.md)
- **S8 distillation into ACT.**
  - All 43 ACT and hybrid episodes (0/41) were invalid. The evaluation fed ACT the skill's stale camera buffers and tactile cache, while training used fresh 30 Hz recorder streams. They were archived as `invalid_stale_obs_*`.
  - Pure ACT scored 0/30. Contact needs the tip within 0.30 mm of the hole centre, and ACT has no "seated" output.
  - Hybrids that let ACT make contact failed: 2 mm handover 13/30, handover at bottom depth (RH v3) 31/40, early handover 35/40 on in-hand rotation (R13).
  - Only ACT transport plus skill contact passed (v1 39/40, v2 40/40).
  — [HDMI-report §1, Appendix I](https://claude.ai/artifact/7hkNgARsE2cm9dyGvCH8Vr); [MEM/hdmi-skill-extraction-plan.md](/home/asus/.claude/projects/-home-asus-Gits-IsaacLab-GR00T/memory/hdmi-skill-extraction-plan.md)
- **Ablation 12-09.** V 18/30, VF 3/30, VT 29/30, VTF 28/29. CPU attribution showed the policies ignore tactile content (≤0.0014 mm), so "gain is NOT tactile; ranking = per-run weights". Problem 2/4: the claimed modality gain did not exist. — [MEM/feature-tactile-restructure-20261206.md](/home/asus/.claude/projects/-home-asus-Gits-IsaacLab-GR00T/memory/feature-tactile-restructure-20261206.md)
- **What V/T/F really are (verified 12-10).**
  - T = "ONLY ideal marker coordinates (63/pad, projected from the IPC gel mesh, no detection noise)".
  - F = "summed gel attachment-spring wrench … a sim-ideal 6-axis F/T, NOT derived from images; real GelSight cannot provide it".
  - The user: earlier reports called it "觸覺／力" (tactile/force) without saying so.
  - Real GF220 SDK force is unusable. Marker shear was calibrated for normal presses only.
  Problem 2, found about 5 weeks after the project started (11-06 to 12-10), after two formal releases. — [MEM/hdmi-vtf-signal-semantics.md](/home/asus/.claude/projects/-home-asus-Gits-IsaacLab-GR00T/memory/hdmi-vtf-signal-semantics.md)
- **Offline sensor replay, 12-10 (CPU only).** With realistic noise:
  - a wrist F/T at σ0.1 N keeps only 41–43% of entry decisions, 4–5% of seat and ≤0.6% of unload decisions
  - GF220-grade at σ0.1 N, 30 Hz, ±15%: entry 24%, seat 4–5%, false cocked veto 15–18%
  - at σ0.5 N, 72% of the 3 N caps trip falsely
  The simulator socket has no retention springs: insertion is about 1 N, while real HDMI Type A specifies ≤44.1 N insertion and 9.8–39.2 N withdrawal. The force thresholds therefore do not carry over. — [vtf_replay/RESULT.md](/home/asus/Gits/IsaacLab-GR00T/agents/tactilebot/var/hdmi_gates/skill/vtf_replay/RESULT.md); [MEM/hdmi-vtf-signal-semantics.md](/home/asus/.claude/projects/-home-asus-Gits-IsaacLab-GR00T/memory/hdmi-vtf-signal-semantics.md)
- **Simulation limits stated in the report.**
  - Force flows only one way, PhysX to IPC, so compliance came from tuning the gel–finger coupling. A real robot needs arm impedance.
  - An in-hole bind cannot be produced (84–90% of side pushes are absorbed).
  - The grip creeps at 0.015–0.018°/s because IPC has no true static friction.
  - The depth calibration for the cocked-seat guard failed (87/90 true seats rejected), so depth is diagnostic only.
  — [HDMI-report §2, §8](https://claude.ai/artifact/7hkNgARsE2cm9dyGvCH8Vr)
- **Throughput and crashes (problem 5).**
  - One HDMI sim uses ~9.2 GB VRAM and ~12.5 GB RSS, so at most 2 run at once on the 4090.
  - Starting two at once on 12-04 led to a swap stall. systemd-oomd killed the desktop, and both starting sims died (S7 v5.1 episodes 25/26).
  - Each 40-episode sealed admission took about 4.5–5 h of wall time (S7 v4 22:27→02:59; RH v3 23:45→04:33).
  — [MEM/sim-concurrency-gpu-policy.md](/home/asus/.claude/projects/-home-asus-Gits-IsaacLab-GR00T/memory/sim-concurrency-gpu-policy.md); [MEM/hdmi-skill-extraction-plan.md](/home/asus/.claude/projects/-home-asus-Gits-IsaacLab-GR00T/memory/hdmi-skill-extraction-plan.md)
- **Base-library defects found mid-run (problem 3).**
  - `mat2axangle` gives a wrong angle 0.7% of the time. The wrist jumps 0.01–0.47° in one tick, and this caused all 14 cap hits in early trials.
  - curobo `plan_arm` returned a 4 mm lift as a 0.1–0.2 rad null-space swing (127–267 N).
  - The libuipc friction export is biased.
  - TacEx init sometimes failed (attachment timeout).
  — [HDMI-report Appendix B](https://claude.ai/artifact/7hkNgARsE2cm9dyGvCH8Vr); [MEM/hdmi-g2-fail-20261111.md](/home/asus/.claude/projects/-home-asus-Gits-IsaacLab-GR00T/memory/hdmi-g2-fail-20261111.md); [MEM/hdmi-g0-result-20261106.md](/home/asus/.claude/projects/-home-asus-Gits-IsaacLab-GR00T/memory/hdmi-g0-result-20261106.md)

### Inferences
- **Size of the abandoned G0–G3 track.** About 13 days, at least 3 G3 queues of ~10 h each, 2 recollections and 14 smokes. It traces to three settings never specified up front: the friction parameter (chosen for success, later ruled unrealistic), the d_hat/clearance relation, and which simulator signals have a real counterpart. A one-page "physics and sensor realism sheet" before G0 could have prevented most of it: friction fixed and never tuned, d_hat vs clearance, the force path, the tactile signal type, the real sensor spec and the real connector force spec.
- **The cheap check came last.** The sensor-realism finding (12-10) arrived after two 40/40 admissions and a deployment pointer. The offline sensor replay that exposed it ran on CPU in a single session. Run at S2/S3, it would have changed the readout design.
- **What worked.** The stage order (GT oracle → readout → closed loop → vision → failure library → robustness → sealed admission) worked once applied. It is the HDMI version of "offline/GT upper bound first, then remove privilege".

### Gaps
- Total sim hours for HDMI are not tallied. Only per-run wall times are known (e.g. ~10 h per G3 queue, ~4.5–5 h per sealed admission, 6 h for the G2b full run).
- Whether the v5.1 contact logic survives a real wrist F/T has not been tested. Only the offline noise replay exists.
- The memory note shows a `pgrep`/RAM trap but no exact count of crashed or invalid episodes across the whole project beyond the 43 stale-observation episodes.

## Q3. Packing (IsaacLab 3.0, right hand, 3 pouches): rounds, failures, root causes, when found, which problem, what would have prevented them

### Takeaway
Packing was the most systematic project. Rounds R1–R16 ran 12-07 to 12-10, followed by M4 collection. It started with the Pour-Water method (registry, cards, graph, gates, leak check, seed splits) and an explicit rule: an offline CPU check must reproduce the failure before any simulator run. Q-Latch needed 12 rounds and the second and third pouches only 4. Remaining waste came from:
- a reuse bug: the WXYZ/XYZW quaternion convention from the 2.3.2 Pour-Water code
- wrong failure stories, later corrected by logging more state
- strictly serial simulation (~120–500 s per episode; running two sims in parallel made each about 1.9× slower)

### Cited Findings
- **Round table** (R1–R16) from [PK-report iteration table](https://claude.ai/artifact/E5daNVbZhKwu3QPhh1ow4F):
  - R1 (M1.2–M1.4) quaternion XYZW: 9/12
  - R2 baseline: 28/30
  - R3 translate_first: 28/30, no gain
  - R4 pinch dwell + per-episode motion preview: 59/60
  - R5 high carry: 60/60
  - R6 pick tolerance stress: 23/40
  - R7 closure 0.56: 34/40
  - R8: 40/40 on both arms
  - R9 planar perception error ±15 mm/±10°: 40/40
  - R10 M3a graph: 20/20 nominal, 15/15 faults caught
  - R11 camera perception: 18/19
  - R12 admission: 50/50 (9000–9049); faults 9/10
  - R13 SATA/tie M2: 18/20, 20/20, 22/22, 20/20
  - R14 M3: 14/16, 14/16, 4/5, then S8 r1 49/50 + 49/50
  - R15: SATA 49/50 + tie 50/50
  - R16: tie 50/50, every decision right
- **R1 reuse bug.** The agentbot's `action_coord` was the Isaac Lab 2.3.2 version (WXYZ product, old `LEFT_Q_IN_WORLD`), while the 3.0 collector uses XYZW. "The hand pose flipped completely." Problem 4: reusing the Pour-Water runtime on a new stack. Unit tests reproduced it before the fix. — [PK-report R1](https://claude.ai/artifact/E5daNVbZhKwu3QPhh1ow4F); [MEM/packing-agentic-status.md](/home/asus/.claude/projects/-home-asus-Gits-IsaacLab-GR00T/memory/packing-agentic-status.md)
- **R2/R3: wrong diagnosis cost one round.** The offline replay suggested translate-first motion (300-layout failures 19 → 6), but the simulator still showed 28/30, with the same two failures. The report says "是診斷錯，不是模型錯" (the diagnosis was wrong, not the model). The real causes:
  - seed 1024: the local Pink IK plus null-space posture slid joint1 to its limit; changing IK branch by grasp yaw +20° fixed it (±10° still failed)
  - seed 1017: the hand closed while the arm lagged 5.4 mm
  Problem 3: Pink IK behaviour. Waste: one 30-episode round. — [PK-report R2–R3](https://claude.ai/artifact/E5daNVbZhKwu3QPhh1ow4F); [PK-recipe §3](/home/asus/Gits/IsaacLab-GR00T-agent_dex/agents/openarm-agentbot/docs/milestones/packing/SKILL_RECIPE.md)
- **R4/R5 env DR specification.** The collector's DR place-approach z offset is unbounded (σ 20 mm), which put the approach below the target, so the pouch was dragged over the 20 mm tray wall. The fix was found offline first: wall crossing minimum went from 6.6 to 43 mm offline and 2.9 to 41.5 mm in the simulator, giving 60/60. Problem 1 (env DR ranges not documented). — [PK-report R4–R5](https://claude.ai/artifact/E5daNVbZhKwu3QPhh1ow4F)
- **R6–R8: wrong story, corrected by logging.** "收集器的 DR 從不擾動夾取姿態" (the collector's DR never perturbs the pick pose), so the nominal 60/60 hid the missing pick margin. R6 scored 23/40. R6 and R7 blamed "index lands outside the edge". R8 then logged fingertip link poses and showed the real cause was fingertip start height: 16–27 mm vs ≤14 mm for successes. Recipe rule: "Check fingertip data before telling a story … Log the link poses from the first sweep on." Problem 1 (what to log was not specified). — [PK-recipe §3 Grasp](/home/asus/Gits/IsaacLab-GR00T-agent_dex/agents/openarm-agentbot/docs/milestones/packing/SKILL_RECIPE.md); [MEM/packing-agentic-status.md](/home/asus/.claude/projects/-home-asus-Gits-IsaacLab-GR00T/memory/packing-agentic-status.md)
- **Sensor facts found by running (problem 1):**
  - "Finger joints carry no hold signal in simulation" (soft FEM pouch; joints track the command to ~1e-3 rad either way).
  - The head-camera rig is randomized at reset (±5 mm, ±1°), so the table plane must be refit on every look.
  - The head-rig DR offset comes from a run-level RNG, so a rerun of the same seed differs.
  - Newton physics is not reproducible run to run.
  - The environment times out at 900 steps (30 s).
  - The SATA and tie-bag names were swapped in the notes for a day.
  — [PK-recipe §3](/home/asus/Gits/IsaacLab-GR00T-agent_dex/agents/openarm-agentbot/docs/milestones/packing/SKILL_RECIPE.md)
- **GT kept out of deployment (problem 2).** M3a ran on simulator poses (graph + checks + fault injection, 15/15). M3b replaced every pose with head-camera SAM3 + depth. Admission counts only M3b, and "洩漏檢查強制不讀真值" (the leak check forbids reading GT). The user had to ask what `_gt` means. Answer: simulator truth, not deployable. — [PK-report method table](https://claude.ai/artifact/E5daNVbZhKwu3QPhh1ow4F); [MEM/packing-agentic-status.md](/home/asus/.claude/projects/-home-asus-Gits-IsaacLab-GR00T/memory/packing-agentic-status.md)
- **SAM3 failures that drove perception rules (problem 3):**
  - "small plastic bag" once picked another bag; fixed with `segment_all` "smallest plastic bag" plus a size test
  - a bag lying on another bag becomes one SAM3 instance (3751)
  - SAM3 missed the tray in 16 of 4,790 views, so the tray position is remembered
  - zero-shot SAM3 on the wrist camera inverted held vs dropped
  - a bag fully under another bag cannot be seen (3431)
  — [PK-recipe §3 Perception](/home/asus/Gits/IsaacLab-GR00T-agent_dex/agents/openarm-agentbot/docs/milestones/packing/SKILL_RECIPE.md)
- **Admission failed on the decision clause.** S8 round 1 met the success gate (49+49/50) but made two wrong decisions. It was fixed offline on cached views, confirmed on the failing seeds, and re-admitted on fresh seeds. A shared-code change keeps an earlier pouch's admission only if the offline replay of its admission views shows 0 changed decisions. — [PK-recipe §3 Evaluation hygiene](/home/asus/Gits/IsaacLab-GR00T-agent_dex/agents/openarm-agentbot/docs/milestones/packing/SKILL_RECIPE.md)
- **Throughput (problem 5).**
  - Episodes take ~160 s on simulator poses, ~235 s perceived, 300–500 s with faults.
  - "One Packing simulator at a time: two in parallel are each ~1.9× slower, so nothing is gained."
  - Residual RL "needs a multi-env, camera-free variant: one env runs ~120 s per episode and `replicate_physics` is blocked by the USD-level DR".
  - M4: 300 clean episodes per pouch ≈ 30 h at ~29 episodes/h. The whole collection is ~90 GPU-h.
  - Each S8 admission round of 2 × 50 episodes took about 5 h (round 1: 12-09 19:12 → 12-10 00:08; round 2: 00:34 → 05:26).
  — [PK-recipe §3 Running](/home/asus/Gits/IsaacLab-GR00T-agent_dex/agents/openarm-agentbot/docs/milestones/packing/SKILL_RECIPE.md); [PK-plan](/home/asus/Gits/IsaacLab-GR00T-agent_dex/agents/openarm-agentbot/docs/milestones/packing/PLAN.md); [MEM/sim-concurrency-gpu-policy.md](/home/asus/.claude/projects/-home-asus-Gits-IsaacLab-GR00T/memory/sim-concurrency-gpu-policy.md); [MEM/packing-agentic-status.md](/home/asus/.claude/projects/-home-asus-Gits-IsaacLab-GR00T/memory/packing-agentic-status.md); [.remember recent.md](/home/asus/Gits/IsaacLab-GR00T/.remember/recent.md)
- **Offline check vs simulator cost.** The offline CPU check covers 60 actual plus 300 sampled layouts in ~4 min. One simulator episode takes ~3 min. The offline model matched the simulator: FK 0.00 mm, mean joint difference 0.007 rad, 33/34 outcomes identical. — [PK-report method figure](https://claude.ai/artifact/E5daNVbZhKwu3QPhh1ow4F)
- **No demo video used.** The skill source is the `gr00t_script` SKILLS `rel_pose` from the scripted collector. "SKILLS rel_pose IS the object-centric base (M2 measures it, agent edits it, CEM/BO, then residual RL)". Real human data (SL21_EEF etc., 36 episodes each, right hand) is reserved for M6. — [MEM/packing-agentic-status.md](/home/asus/.claude/projects/-home-asus-Gits-IsaacLab-GR00T/memory/packing-agentic-status.md)

### Inferences
- Packing shows how far the "offline reproduce-then-clear" rule, applied from day one, cuts waste: 16 rounds in about 3.5 days with only one clearly wasted simulator round (R3). Its remaining failures are mostly problem 1: unknown DR ranges, unknown hold signals, missing fingertip logging.
- Problem 5 is a hard ceiling. Admission and collection are serial by construction, because USD-level DR blocks `replicate_physics` and two Kit processes slow each other down. A 2 × 50-episode admission costs about 5 h, and collection about 90 GPU-h.

### Gaps
- The exact number of simulator episodes per round is in the report data blocks (`report/sim_data.py`), which were not extracted. Totals are approximate.
- No measurement exists of a vectorized (multi-env) Packing validation. The ~1.9× slowdown applies to two separate Kit processes, not to `num_envs > 1` in one process.

## Q4. What eventually worked (cross-project)

### Takeaway
What worked was the same across all three projects: make the hidden assumptions explicit and machine-checked. That means verifier-first success definitions, GT-free deploy verifiers, a GT upper bound that is then removed in a stated order, fresh-seed admission with seed splits, a single registry with pinned evidence and coupling edges, execution graphs gated by offline CPU kinematics, and offline replay of perception or sensor decisions before any simulator run.

### Cited Findings
- **Verifier first.** "抓起＝離桌且直立（傾斜 ≤30°）…verifier 先用影片抽查" (lifted = off the table and upright, tilt ≤30°; spot-check the verifier on video first). SOP step 3: "show that the verifier catches the false successes before trusting any success rate". — [PW-report lessons](https://claude.ai/artifact/5ThPp3P8PrLYbLMmgiyyRF); [RUNBOOK §4.0](/home/asus/Gits/IsaacLab-GR00T/agents/openarm-agentbot/docs/SKILL_LIBRARY_RUNBOOK.md)
- **GT-free verifiers.** `--deploy_verifiers`: holding = thumb gap ≥0.0445 plus FK lift; upright = circle-inlier fraction ≥0.60; placed = mug vs the mat frozen at reset, ≤13.5 mm. Results matched the GT version: 49+49 = GTV 49+49. — [MEM/openarm-residual-rl-status.md](/home/asus/.claude/projects/-home-asus-Gits-IsaacLab-GR00T/memory/openarm-residual-rl-status.md)
- **HDMI order: GT upper bound → readout → closed loop.** Readout model 40/40 = truth 40/40 (S3). The G6 gate requires no GT and 0 tokens at runtime. — [HDMI-report §1, Appendix A](https://claude.ai/artifact/7hkNgARsE2cm9dyGvCH8Vr)
- **Five registry rules.** (1) registry.json is the single source of truth; (2) admitted nodes are never edited, only versioned; (3) deployed behaviour changes only through admission; `--registry_strict` refuses runs whose settings differ; (4) "The deployed path reads only signals a real robot has … `leak-check` enforces this"; (5) evidence is traceable to seeds. — [RUNBOOK §0](/home/asus/Gits/IsaacLab-GR00T/agents/openarm-agentbot/docs/SKILL_LIBRARY_RUNBOOK.md)
- **Seed splits and the seed ledger.** Splits are calibration, dev, admission, rerun and other. `skill-lint` errors when admission seeds overlap dev seeds. `seed-ledger` gives the next free block. — [RUNBOOK §5](/home/asus/Gits/IsaacLab-GR00T/agents/openarm-agentbot/docs/SKILL_LIBRARY_RUNBOOK.md)
- **GT leak check.** `registry/leak_rules.json` holds the rules as data; `leak_baseline.json` lists findings that are known and allowed. A new finding fails the check. One open item is baselined: the repair prompt describes the simulator-mode `check()`. — [RUNBOOK §6](/home/asus/Gits/IsaacLab-GR00T/agents/openarm-agentbot/docs/SKILL_LIBRARY_RUNBOOK.md)
- **Execution graph and pre-flight checks.**
  - Two static checks run before any simulation: `Registry.check_run` (BOM admitted, coupling edges pinned by evidence, run_config and md5 match) and `check_graph` (exactly one edge per outcome, every node reaches the end, no GT edge).
  - The M5 graph-edit gate has five checks: ops valid; handler argument contract read from the AST; graph structure; registry consistency; offline Pink-IK kinematics (`kinematics.approach_check`).
  - "runnable only means it may spend simulator time, not that it is admitted".
  — [PW-runtime §1, §4](https://claude.ai/artifact/5UFZTPBQeNT51QmvKSHM3V)
- **Offline kinematics predicts reach.** Reach agreement with the simulator was 94–100% with 0 false negatives on 3 held-out LLM settings. The contact model is still a warning, not a hard reject. — [RUNBOOK §10](/home/asus/Gits/IsaacLab-GR00T/agents/openarm-agentbot/docs/SKILL_LIBRARY_RUNBOOK.md); [MEM/openarm-m4-m5-status.md](/home/asus/.claude/projects/-home-asus-Gits-IsaacLab-GR00T/memory/openarm-m4-m5-status.md)
- **Skill entries and cards cut agent cost.** With an entry, the agent cost fell to 0.19× (61k vs 319k tokens) and success rose from 0/10 to 10/10. — [PW-report evidence E1](https://claude.ai/artifact/5ThPp3P8PrLYbLMmgiyyRF)
- **Escalation ladder.** Normal runs cost 0 tokens. The recovery library comes first, the LLM is the backup, and each tool may be used at most twice. Results: P4.1 46/48, a mean 3.3k tokens per success; without the library, LLM repair saved 0/7. — [PW-report runtime tab](https://claude.ai/artifact/5ThPp3P8PrLYbLMmgiyyRF)
- **Offline perception replay.** `cache_obs.py`, `eval_rules.py` and `decisions_dump.py --diff` list every FIX/BREAK. Example: 6 FIX with 0 changes on 1,450 Q-Latch views. — [PK-recipe §3 Evaluation hygiene](/home/asus/Gits/IsaacLab-GR00T-agent_dex/agents/openarm-agentbot/docs/milestones/packing/SKILL_RECIPE.md)
- **Attribution discipline.** On a regression, diagnose before reporting. Report what each fix actually contributed (some fixes never fired). Confirm on unseen seeds when a fix was chosen after seeing results. — [MEM/check-before-claiming-gains.md](/home/asus/.claude/projects/-home-asus-Gits-IsaacLab-GR00T/memory/check-before-claiming-gains.md)
- **Typed failures, dry run, prompt modules.** Failure types are `NotExecuted`, `Blocked`, `Dropped` and `BudgetExceeded`. Dry run asks "can I reach it?" before moving. Prompts have six fixed roles. — [RUNBOOK §7](/home/asus/Gits/IsaacLab-GR00T/agents/openarm-agentbot/docs/SKILL_LIBRARY_RUNBOOK.md)
- **Sealed HDMI admission lists.** 40 newly generated conditions per admission, excluding used conditions and seeds. Logs record only counts and hashes. Fault-injected episodes are tagged separately. — [HDMI-report §2](https://claude.ai/artifact/7hkNgARsE2cm9dyGvCH8Vr)

### Inferences
- Every item that worked was added after a failure exposed its absence. None was part of the initial task spec. A proposal can therefore present them as a "day-0 contract plus gates" bundle, not as new inventions.
- **Remaining gaps.** Nothing yet checks (a) whether a simulator signal has a real counterpart with realistic noise (HDMI F/T) or (b) whether a scripted constant set covers the DR ranges actually used (Packing pick-pose DR). The leak check covers GT state names but not idealized sensors.

### Gaps
- A Level-2 LLM escalation (failure → LLM candidate → ≥90% fresh-seed admission) exists for Pour-Water. For HDMI it is "尚未做" (not done yet). Its effectiveness on contact tasks is unknown.

## Q5. Cross-task reuse attempts: what transferred, what did not, and why

### Takeaway
The method transferred; the skills mostly did not. Pour-Water → Packing reused the registry, cards, graph, gates, leak check and seed splits, but not a single skill or the Pour-Water runtime. Even the shared action-coordinate code broke on the new Isaac Lab version. Within Packing, Q-Latch → SATA/tie kept motion primitives but had to re-measure closure, pick pose, carry, thresholds and perception prompts. Even so, the 2nd and 3rd objects took 4 rounds instead of 12. HDMI reused the registry schema, but its learned readouts and policies did not transfer across physics settings or controllers.

### Cited Findings
- **Pour-Water → Packing.** "The Pour-Water system supplies the method (registry, skill cards, execution graph, gates, recovery, LLM edit loop, leak check, seed splits), not its skills." "Pour-Water-only code (`runner.py`, `rl_grasp/`, `vla/`, `recovery/`, `diag/`) is not ported." — [PK-plan](/home/asus/Gits/IsaacLab-GR00T-agent_dex/agents/openarm-agentbot/docs/milestones/packing/PLAN.md)
- **Stack mismatch on reuse.** `action_coord` from 2.3.2 (WXYZ) flipped the hand on the 3.0 stack (R1). 32–34 Pour-Water tests fail on the 3.0 stack (pre-existing, not regressions). — [PK-report R1](https://claude.ai/artifact/E5daNVbZhKwu3QPhh1ow4F); [MEM/packing-agentic-status.md](/home/asus/.claude/projects/-home-asus-Gits-IsaacLab-GR00T/memory/packing-agentic-status.md)
- **Q-Latch → SATA / tie bag**, from the transfer table:
  - transfers as is: motion (per-episode motion select, pinch dwell, paced segments, place clearance, place carry)
  - must be re-measured: pinch closure t (Q-Latch 0.53→0.56; collector values SATA 0.565, tie 0.532), pick `rel_pose` and pre-target height, carry and place behaviour (how the bag hangs), hold/carry/tray thresholds, SAM3 prompt and size test
  — [PK-recipe §2](/home/asus/Gits/IsaacLab-GR00T-agent_dex/agents/openarm-agentbot/docs/milestones/packing/SKILL_RECIPE.md)
- **Transfer baseline.** Q-Latch motion with each pouch's collector grasp gave SATA 18/20 and tie bag 20/20. The two SATA failures came from a rotated grasp near the joint1 limit that swept the index pad onto the 13.5 mm thick bag. This needed a new fix (hover, wider tripod, pad gate) and perception v2 (partial first look, bag-extent centre, in-tray rules, `larger_than_other`, relook node, tray memory). — [PK-plan](/home/asus/Gits/IsaacLab-GR00T-agent_dex/agents/openarm-agentbot/docs/milestones/packing/PLAN.md); [PK-recipe §3](/home/asus/Gits/IsaacLab-GR00T-agent_dex/agents/openarm-agentbot/docs/milestones/packing/SKILL_RECIPE.md)
- **Pick-miss injection.** "A pick-miss injection must miss for the new grasp." Q-Latch's miss deltas do not carry over; a pouch-frame offset must be checked offline first. — [PK-recipe §3 Graph and fault injection](/home/asus/Gits/IsaacLab-GR00T-agent_dex/agents/openarm-agentbot/docs/milestones/packing/SKILL_RECIPE.md)
- **Within Pour-Water.**
  - The distilled side grasp (A) scored 0/50 on the task (P1.2), because the place skill assumed the human grasp.
  - The R2 residual grasp shifted the in-hand pose by ~12 mm and broke open-loop place (44 → 34/50).
  - The lesson was recorded as "技能耦合…改抓法就要重驗放置" (skills are coupled: changing the grasp means re-verifying the place).
  — [PW-report lessons](https://claude.ai/artifact/5ThPp3P8PrLYbLMmgiyyRF); [RUNBOOK §10](/home/asus/Gits/IsaacLab-GR00T/agents/openarm-agentbot/docs/SKILL_LIBRARY_RUNBOOK.md)
- **HDMI readouts did not transfer.**
  - G2b models trained at eps 1e-3 failed at eps 3e-3 (state3 .81, offset .83, aligned .5).
  - The S2 readout models were trained on force-feedback insertion. The ForceHarness skill's contact flow loads the plug differently, so they were "不適用" (not applicable) and never joined the skill line.
  - The UniVTAC tube jam-direction model was trained on first jams. Online error rose from 35° on first jams to 61° after a fix, because it "never saw post-fix jams".
  — [MEM/hdmi-g2-fail-20261111.md](/home/asus/.claude/projects/-home-asus-Gits-IsaacLab-GR00T/memory/hdmi-g2-fail-20261111.md); [HDMI-report Fig. 4 caption](https://claude.ai/artifact/7hkNgARsE2cm9dyGvCH8Vr); [MEM/univtac-search-insert-g1p-20261106.md](/home/asus/.claude/projects/-home-asus-Gits-IsaacLab-GR00T/memory/univtac-search-insert-g1p-20261106.md)
- **HDMI reused the openarm-agentbot method.** The new `agents/tactilebot/hdmi_skill/` has registry/registry.json (runbook §1.2 schema), DEPLOYED.json, cards and tools/verify_registry.py. The entry `hdmi_skill/tools/run.sh {episode,collect,rollout,verify}` is "agent_dex style". — [MEM/feature-tactile-restructure-20261206.md](/home/asus/.claude/projects/-home-asus-Gits-IsaacLab-GR00T/memory/feature-tactile-restructure-20261206.md)
- **OpenArm tactile insertion (T1c).** VLA 56%. Tactile as input gave no gain (59% vs control 56%). The expert alone scored 92%. Offline, raw force plus q already gives the expert's 16.6° direction, "故瓶頸在 BC 學習方式非輸入" (the bottleneck is the BC learning method, not the input). Problem 4 (expert → policy transfer). — [MEM/openarm-insert-phase1-status.md](/home/asus/.claude/projects/-home-asus-Gits-IsaacLab-GR00T/memory/openarm-insert-phase1-status.md)
- **V2D/FoundationPose as a demo-to-object-trajectory front end** (relevant to "skill from a demo video"):
  - On a simulated Pour-Water clip it drifts or loses track (symmetric untextured cylinder plus hand occlusion). Verdict: "FAIL for sim pour as-is".
  - On the real Packing dataset, "no meshes → FoundationPose N/A", and SAM2 on a small bag leaks onto the glove.
  — [MEM/v2d-spike-a-results.md](/home/asus/.claude/projects/-home-asus-Gits-IsaacLab-GR00T/memory/v2d-spike-a-results.md)

### Inferences
- Reuse works at the level of process and tooling (registry, gates, offline checks, the recipe) and of geometry-agnostic motion primitives. It fails at the level of numeric constants, thresholds, perception prompts and learned readouts. These are tied to the object's physical properties (thickness, stiffness, how it hangs), to physics parameters (friction eps, d_hat) or to the upstream controller's load profile.
- **Measured benefit of a written recipe.** Q-Latch took 12 rounds over ~2.5 days. SATA plus tie took 4 rounds over ~1 day, using PK-recipe §2–3. This is the clearest internal evidence that a per-object re-measure checklist cuts rounds.

### Gaps
- No attempt was found to transfer an HDMI contact skill to another connector or task, or a Pour-Water skill to a new object. Cross-object transfer within the contact domain is untested.
- No study has varied scene layout or object identity under a frozen skill beyond the DR seed distribution.

## Q6. Evidence matrix: each of problems (1)–(5) across the three projects (with the earliest-detection lag)

### Takeaway
All five problems appear in the record. The largest round counts come from problem 1: HDMI's G-track, and Pour-Water P1.1–P1.3 and P3.x. The latest and most expensive discoveries come from problem 2: the Pour-Water pour-skill GT read 11 days after deployment, and the HDMI ideal F/T about 5 weeks in, after two formal releases. Problem 5 is a structural throughput cap: about 5 h per 100-episode admission and ~90 GPU-h for collection.

### Cited Findings
- **(1) Specification.**
  - Pour-Water: env `mug_grasped` never true (1,674 checks); camera fx 640 vs 530 (37–53 mm error); camera DR offset ~12 mm; reset thumb pose; reset idle hand knocking the bottle (64/713); hand frame unknown to the agent; DR-on gate condition missing (38% vs 92.6%). — [PW-report log/lessons](https://claude.ai/artifact/5ThPp3P8PrLYbLMmgiyyRF); [MEM/openarm-agent-p0.md](/home/asus/.claude/projects/-home-asus-Gits-IsaacLab-GR00T/memory/openarm-agent-p0.md)
  - HDMI: force export bias (74–93% of mg); friction eps chosen and later ruled unrealistic; d_hat 0.5 mm > clearance 0.21–0.48 mm; cameras see the slot 13%/0%; socket without retention springs (~1 N vs ≤44.1 N real). — [MEM/hdmi-g0-result-20261106.md](/home/asus/.claude/projects/-home-asus-Gits-IsaacLab-GR00T/memory/hdmi-g0-result-20261106.md); [HDMI-report §2](https://claude.ai/artifact/7hkNgARsE2cm9dyGvCH8Vr); [vtf_replay/RESULT.md](/home/asus/Gits/IsaacLab-GR00T/agents/tactilebot/var/hdmi_gates/skill/vtf_replay/RESULT.md)
  - Packing: unbounded DR approach z; collector DR never perturbs the pick pose; no hold signal in finger joints; run-level camera RNG; 900-step timeout. — [PK-recipe §3](/home/asus/Gits/IsaacLab-GR00T-agent_dex/agents/openarm-agentbot/docs/milestones/packing/SKILL_RECIPE.md)
  - OpenArm insert T1: env `episode_length_s = 30` reset the env mid-expert. It "Looked like 'tube flies out / hand jumps 100+ mm' in pilots v1–v3" and was first misdiagnosed as PhysX wedging, so 3 pilots were lost. — [MEM/openarm-t1-tactile-expert.md](/home/asus/.claude/projects/-home-asus-Gits-IsaacLab-GR00T/memory/openarm-t1-tactile-expert.md)
- **(2) Unrealizable methods.**
  - Pour-Water: agent calling hidden `run_skills`/`reset`; grasp hint leaking the answer; GT gates in recovery (removed in M1-3); GT VLA stops (M1-5); GT-triggered recovery counted as success (4109, corrected in M3); deployed pour skill reading GT poses (found 12-04).
  - HDMI: ideal marker coordinates and an ideal spring-wrench F/T (12-10); upstream demos aligned to the true pose; in-hand rotation by stiff pushing; tactile "gain" that came from per-run weights.
  - Packing: kept out from the start by the M3a→M3b split and the leak check.
  — [MEM/openarm-agentbot-migration.md](/home/asus/.claude/projects/-home-asus-Gits-IsaacLab-GR00T/memory/openarm-agentbot-migration.md); [MEM/hdmi-vtf-signal-semantics.md](/home/asus/.claude/projects/-home-asus-Gits-IsaacLab-GR00T/memory/hdmi-vtf-signal-semantics.md); [MEM/univtac-demo-behavior-analysis.md](/home/asus/.claude/projects/-home-asus-Gits-IsaacLab-GR00T/memory/univtac-demo-behavior-analysis.md); [MEM/feature-tactile-restructure-20261206.md](/home/asus/.claude/projects/-home-asus-Gits-IsaacLab-GR00T/memory/feature-tactile-restructure-20261206.md)
- **(3) Base libraries.**
  - SAM3: occlusion score <0.2 for "black mug"; post-place blind views 16/49; bag merging; tray misses 16/4,790; wrist-camera inversion. Hosting also broke: the RoboColiseum server was deleted around 11-29 and re-hosted in-house; PyPI 0.1.4 lacks the BPE asset; Isaac + FluxVLA + SAM3 ran out of VRAM until SAM3's text encoder was moved to CPU. — [MEM/openarm-residual-rl-status.md](/home/asus/.claude/projects/-home-asus-Gits-IsaacLab-GR00T/memory/openarm-residual-rl-status.md); [MEM/openarm-agentbot-migration.md](/home/asus/.claude/projects/-home-asus-Gits-IsaacLab-GR00T/memory/openarm-agentbot-migration.md); [PK-recipe §3](/home/asus/Gits/IsaacLab-GR00T-agent_dex/agents/openarm-agentbot/docs/milestones/packing/SKILL_RECIPE.md)
  - FoundationPose: fails on the untextured symmetric bottle; not applicable without meshes; 21 GB VRAM, so it runs alone. — [MEM/v2d-spike-a-results.md](/home/asus/.claude/projects/-home-asus-Gits-IsaacLab-GR00T/memory/v2d-spike-a-results.md)
  - Pink IK: null-space joint1 slide and branch sensitivity (Packing); 1.9 GB mesh per env (RL); broken in env_openarm_tac (Kit assimp), replaced by DLS IK. — [PK-recipe §3](/home/asus/Gits/IsaacLab-GR00T-agent_dex/agents/openarm-agentbot/docs/milestones/packing/SKILL_RECIPE.md); [MEM/openarm-insert-phase1-status.md](/home/asus/.claude/projects/-home-asus-Gits-IsaacLab-GR00T/memory/openarm-insert-phase1-status.md)
  - HDMI stack: curobo null-space swing; `mat2axangle` 0.7% wrong angles. — [HDMI-report Appendix B](https://claude.ai/artifact/7hkNgARsE2cm9dyGvCH8Vr); [MEM/hdmi-g2-fail-20261111.md](/home/asus/.claude/projects/-home-asus-Gits-IsaacLab-GR00T/memory/hdmi-g2-fail-20261111.md)
  - Positive case: the Pink IK CPU replay matched the simulator closely enough to serve as the offline gate (33/34 outcomes; 94–100% reach agreement). — [PK-report](https://claude.ai/artifact/E5daNVbZhKwu3QPhh1ow4F); [RUNBOOK §10](/home/asus/Gits/IsaacLab-GR00T/agents/openarm-agentbot/docs/SKILL_LIBRARY_RUNBOOK.md)
- **(4) Transfer.** See Q5. The key numbers are A side-grasp 0/50, R2 grasp breaking place (44→34/50), eps 1e-3 models failing at eps 3e-3, the 2.3.2→3.0 quaternion break, and Q-Latch→SATA 18/20 needing new fixes. — [PW-report](https://claude.ai/artifact/5ThPp3P8PrLYbLMmgiyyRF); [PK-report](https://claude.ai/artifact/E5daNVbZhKwu3QPhh1ow4F)
- **(5) Sequential validation.**
  - Pour-Water: ~2 min per episode with the VLA; admissions of 50 seeds per arm through `chain_local.sh`. Only residual RL used 144 parallel envs.
  - HDMI: ≤2 sims, ~9.2 GB VRAM and 12.5 GB RAM each; about 4.5–5 h per 40-episode sealed admission; an out-of-memory crash killed admission episodes.
  - Packing: one simulator at a time (two in parallel = 1.9× slower each); 120–500 s per episode; `replicate_physics` blocked by USD-level DR; M4 about 90 GPU-h.
  — [MEM/openarm-residual-rl-status.md](/home/asus/.claude/projects/-home-asus-Gits-IsaacLab-GR00T/memory/openarm-residual-rl-status.md); [MEM/sim-concurrency-gpu-policy.md](/home/asus/.claude/projects/-home-asus-Gits-IsaacLab-GR00T/memory/sim-concurrency-gpu-policy.md); [PK-plan](/home/asus/Gits/IsaacLab-GR00T-agent_dex/agents/openarm-agentbot/docs/milestones/packing/PLAN.md)
- **Planning and agent-process waste, a cross-cutting factor.** One HDMI Codex thread was reused for 6 tasks over 25 h, sending 78M input tokens. There were also 4 failed smoke rounds (cross ×2, tilt ×2) "from design errors I should have caught on paper". This led to the rule "before any sim smoke, require an offline CPU check … that reproduces the previous failure and clears the new design". — [MEM/codex-delegation-strict-review.md](/home/asus/.claude/projects/-home-asus-Gits-IsaacLab-GR00T/memory/codex-delegation-strict-review.md)

### Inferences
- A proposal can rank the problems by cost.
  - Problem 1 consumed the most rounds, but each item is cheap to fix once written down.
  - Problem 2 had the highest late-discovery cost, because it invalidates admissions and deployments.
  - Problem 5 sets the wall-clock floor for every admission. With multi-env validation (where the physics backend and DR allow it), 5 h admissions could become well under 1 h. Pour-Water's RL run showed that extra envs are "nearly free" when single-env throughput is render-bound.
  - Problem 3 shows up as many small per-library defects. It is best handled with a per-library acceptance test (a parity set, as done for SAM3: IoU median 0.9997 on 172 recorded calls).
- **No demo video yet.** The claimed pipeline input "task + human demo video" has not been exercised in any of the three projects. Every skill started from scripted collector constants (Pour-Water, Packing) or from literature and ForceHarness rules (HDMI). Problem-1 evidence from demo-driven learning is therefore indirect.

### Gaps
- No quantitative tally of total GPU-hours lost per problem exists in the sources. The figures above are per-incident.
- Whether Isaac Lab 3.0 Newton with VBD pouches can run `num_envs>1` with the current USD-level DR has not been measured. Only the blocker is stated.

## Q7. Existing repo infrastructure that already addresses parts of the five problems (build on, do not reinvent)

### Takeaway
A substantial toolkit already exists, mainly in `agents/openarm-agentbot/`, with a Packing extension in the agent_dex worktree and an HDMI copy in `agents/tactilebot/hdmi_skill/`. It covers specification through cards and registry (1), GT exclusion through the leak check, deploy verifiers and strict runs (2), library parity in a few cases (3), coupling and impact for transfer (4), and offline CPU gates that reduce simulator runs (5). It does not provide parallel-env validation or a sensor-realism check.

### Cited Findings
Paths below were verified on disk on 2026-12-11. "main" = /home/asus/Gits/IsaacLab-GR00T, "dex" = /home/asus/Gits/IsaacLab-GR00T-agent_dex.
- **Registry, versioning and strict run (problems 1, 2, 4).**
  - `agents/openarm-agentbot/openarm_agent/registry/skill_registry.py` (main and dex): `Registry.check_run`, `bom_check`, `impact`, `run_config`.
  - `agents/openarm-agentbot/registry/{registry.json, DEPLOYED.json, cards/*.md, leak_rules.json, leak_baseline.json, graph_pour_water_v0..v4.json, graph_collect_pour_water_v1.json}` (main). There are 18 cards, e.g. `place.mat.md`, `grasp.mug.md`, `verifier.holding.md`, `perception.sam3.md`.
  - Only `tools/build_registry.py` writes the registry.
  — [RUNBOOK §0–§1](/home/asus/Gits/IsaacLab-GR00T/agents/openarm-agentbot/docs/SKILL_LIBRARY_RUNBOOK.md); [PW-runtime §5](https://claude.ai/artifact/5UFZTPBQeNT51QmvKSHM3V)
- **Execution graph and LLM edit gate (problems 2, 5).**
  - `openarm_agent/graph/exec_graph.py` (run, check_graph, bom_of).
  - `openarm_agent/graph/edit/{digest.py, ops.py, gate.py, propose.py, kinematics.py}`: failure digest → typed LLM proposal → 5-check static gate including offline Pink-IK `approach_check`.
  — [PW-runtime §4](https://claude.ai/artifact/5UFZTPBQeNT51QmvKSHM3V); [MEM/openarm-m4-m5-status.md](/home/asus/.claude/projects/-home-asus-Gits-IsaacLab-GR00T/memory/openarm-m4-m5-status.md)
- **GT-free verifiers (problem 2).** `openarm_agent/verify/deploy_verifiers.py` (G1–G6, perception and proprioception only), enabled by the `--deploy_verifiers` flag. — [PW-runtime §1, §3](https://claude.ai/artifact/5UFZTPBQeNT51QmvKSHM3V)
- **CLI commands (problems 1, 2, 4).** `python -m openarm_agent {run, bench-grasp, train-rrl, bench-rrl, calibrate, build-registry, build-graphs, propose, offline-check, build-cards, leak-check, build-api-doc, skill-lint, seed-ledger}`. — [PW-runtime §1](https://claude.ai/artifact/5UFZTPBQeNT51QmvKSHM3V); [MEM/openarm-agentbot-migration.md](/home/asus/.claude/projects/-home-asus-Gits-IsaacLab-GR00T/memory/openarm-agentbot-migration.md)
- **Runtime helpers (problems 1, 5).** `openarm_agent/runtime/{results.py, errors.py, dry_run.py}` for typed results, typed failures and a pre-move reachability dry run. `openarm_agent/llm/prompts/repair/manifest.json` holds the prompt modules (six roles). — [RUNBOOK §7](/home/asus/Gits/IsaacLab-GR00T/agents/openarm-agentbot/docs/SKILL_LIBRARY_RUNBOOK.md)
- **Packing offline gates (dex only; problems 1, 3, 5).**
  - `openarm_agent/verify/ik_replay.py` (CPU Pink-IK replay = simulator), `verify/packing_reach.py`, `verify/pad_clearance.py` (URDF FK pad boxes = simulator to 0.0 mm).
  - `runtime/motion_variants.py` (per-episode motion select), `runtime/pick_perturb.py` (`--pick_sweep`, `frame="pouch"`), `runtime/packing_graph.py`, `runtime/skill_overrides.py`, `perception/pouch.py`.
  - `tools/sim_slot_wait.sh`.
  - `var/runs/packing/m3_skills/m3b_perception/{cache_obs.py, eval_rules.py, decisions_dump.py}` for offline perception decision replay.
  — [PK-recipe §1, §3](/home/asus/Gits/IsaacLab-GR00T-agent_dex/agents/openarm-agentbot/docs/milestones/packing/SKILL_RECIPE.md)
- **Run orchestration (problem 5, serial today).** `agents/openarm-agentbot/tools/chain_local.sh` with `tools/arms_*.txt` (one line per arm: name, seed range, flags), and `tools/servers.sh` (FluxVLA, SAM3). — [PW-runtime §3](https://claude.ai/artifact/5UFZTPBQeNT51QmvKSHM3V)
- **Parallel RL environment (problem 5, the one parallel component).** `openarm_agent/rl_grasp/` (residual PPO, 144 envs, `grasp_env.kinematics_only_pink()` to avoid 1.9 GB per env). — [MEM/openarm-residual-rl-status.md](/home/asus/.claude/projects/-home-asus-Gits-IsaacLab-GR00T/memory/openarm-residual-rl-status.md)
- **Perception service with a parity test (problem 3).** `openarm_agent/perception/sam3_server.py`, plus `tools/sam3_parity.py` (172 recorded calls, IoU median 0.9997). — [MEM/openarm-agentbot-migration.md](/home/asus/.claude/projects/-home-asus-Gits-IsaacLab-GR00T/memory/openarm-agentbot-migration.md)
- **Procedure docs, to extend rather than rewrite (problems 1, 4).**
  - `agents/openarm-agentbot/docs/SKILL_LIBRARY_RUNBOOK.md`: five rules, the 8-step skill production SOP (§4.0), seed splits, the leak check, the new-environment checklist (§9), lessons (§10).
  - `docs/milestones/{m1_3..m5_asl}/{DESIGN,REPORT}.md` and `m5_asl/HANDOFF.md`.
  - dex `docs/milestones/packing/{PLAN.md, SKILL_RECIPE.md}`. Recipe §2 is a per-object "transfers vs re-measure" table; §3 lists the mistakes to read before each step.
  — [RUNBOOK](/home/asus/Gits/IsaacLab-GR00T/agents/openarm-agentbot/docs/SKILL_LIBRARY_RUNBOOK.md); [PK-recipe](/home/asus/Gits/IsaacLab-GR00T-agent_dex/agents/openarm-agentbot/docs/milestones/packing/SKILL_RECIPE.md)
- **HDMI equivalents (problems 1, 2, 4).**
  - `agents/tactilebot/hdmi_skill/{NAMING.md, GLOSSARY.md, pins.py, registry/{registry.json, DEPLOYED.json, cards/, naming.json, hdmi_insert_v5_1/}, tools/{run.sh, verify_registry.py}}`: sha256-pinned versions and a two-pointer DEPLOYED (collect / deploy).
  - `agents/tactilebot/hdmi_gates/skills/hdmi_insert_rules.md`: rules R1–R13 with sources, including banned approaches (no pecking, force-controlled contact only, in-hand rotation budget).
  - `agents/tactilebot/var/hdmi_gates/skill/vtf_replay/{replay.py, RESULT.md, CHECKS.txt}`: offline sensor-noise replay of contact decisions, the only sensor-realism check in the repo.
  — [HDMI-report §8](https://claude.ai/artifact/7hkNgARsE2cm9dyGvCH8Vr); [MEM/feature-tactile-restructure-20261206.md](/home/asus/.claude/projects/-home-asus-Gits-IsaacLab-GR00T/memory/feature-tactile-restructure-20261206.md); [MEM/hdmi-vtf-signal-semantics.md](/home/asus/.claude/projects/-home-asus-Gits-IsaacLab-GR00T/memory/hdmi-vtf-signal-semantics.md)
- **Sealed admission lists and queue guard (HDMI; problem 5 safety).** `sealed_v2/start_guard.py` (staggers queue starts 120 s apart across queues, ≤2 sims) and `act/blackbox.py` (ring buffer dumped on SafetyAbort). Mentioned in memory; exact paths under `agents/tactilebot/var/hdmi_gates/skill/s8/` were not verified. — [MEM/hdmi-skill-extraction-plan.md](/home/asus/.claude/projects/-home-asus-Gits-IsaacLab-GR00T/memory/hdmi-skill-extraction-plan.md)

### Inferences
- A proposal for the five problems can build on what exists:
  - (1) Extend RUNBOOK §9 and PK-recipe §2 into a mandatory day-0 "env/task/sensor contract": valid env signals, DR ranges, camera intrinsics and extrinsics, reset distribution, timeouts, frames and conventions, available sensors and their real counterparts.
  - (2) Extend `leak_rules.json` from GT state names to idealized-sensor signals (e.g. tag any F/T or marker channel with a "real-counterpart + noise model" field), and make `vtf_replay`-style noise replay a gate.
  - (3) Generalize the `sam3_parity.py` pattern into per-library acceptance tests (FoundationPose, Pink IK vs simulator, curobo).
  - (4) Lift PK-recipe §2's transfer table into card fields, and use `Registry.impact()` for cross-object reruns.
  - (5) Add a multi-env validation runner next to `chain_local.sh`, reusing the `rl_grasp` multi-env setup, where DR implementation and physics allow.
- The repo already treats the offline CPU check as a gate (`offline-check`, `gate.evaluate`, the Packing `*_check.py` scripts). The missing piece is making it a required pre-step before any simulator batch for every project, not only Pour-Water M5 and Packing.

### Gaps
- `hdmi_skill/` and the Packing modules are not yet unified with `openarm_agent` into one package. The Packing code lives only in the agent_dex worktree (branch `feature/agentic_skill_2_policy`), uncommitted per the memory notes.
- Whether `leak-check` or `skill-lint` run on the HDMI registry was not verified. HDMI uses its own `tools/verify_registry.py`.
