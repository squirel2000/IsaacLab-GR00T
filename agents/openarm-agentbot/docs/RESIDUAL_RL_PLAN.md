# Residual RL for the mug grasp (a.3; proposed 2026-11-14; R0 and R1 done 2026-11-15)

## 1. The problem

The left-hand mug grasp skill (`left_mug_pick`, object-centric: the hand target is a fixed pose in the mug frame) is
the bottleneck of the whole pipeline.

| Evidence | Result | Meaning |
|---|---|---|
| P4.3 CEM search over a fixed grasp pose (dx, dy, dz, angle around the mug) | default 16/30 → after search 14/30 | no better fixed pose exists |
| P4.3 failure-direction analysis | failures are decided by the **direction** of the 10 mm error (sideways, about 70–150° and 250–310°) | the mug has a handle; hand angle and position must follow the error direction; a fixed pose covers only one side |
| P4.2 why recovery skills failed verification | 12 of 14 failures were a re-grasp that did not lift ("not holding"), 2 dropped while shaking | recovery is capped by the grasp skill itself |
| P3.4 agent repair | the agent switches tools and gives up, but cannot fix contact-level failures | an LLM tunes discrete parameters; it cannot correct step by step in closed loop |

Conclusion: we need a grasp that **corrects itself step by step from observations**, not a better fixed pose. Keep the
skill as the base and learn a bounded residual.

## 2. Why a residual, not RL from scratch or VLA fine-tuning

- **The base is roughly right:** without pose error the skill lifts the mug; it is only not robust to the error
  direction and contact. A residual learns just the correction, so the search space is much smaller and sample
  efficiency higher (Residual Policy Learning; Residual RL for Robot Control).
- **Training starts at the base behaviour:** the residual's last layer is initialised to 0, so the initial policy is
  the current skill and does not regress first; actions keep the skill's smoothness instead of pure-RL jitter (Policy
  Decorator).
- **Safe and bounded:** the residual has a magnitude cap and is multiplied by a ramp α (0 → 1). On the real robot it can
  be limited to 2 cm / 10° (Policy Decorator's controlled exploration).
- **The base can be a black box:** if the base later becomes the VLA's grasp segment or an agent-rewritten skill, the
  residual interface stays the same (ResFiT treats the base as a black box and corrects step by step, independent of
  the action-chunk length).
- **VLA weights untouched:** GR00T N1.7 needs no retraining; the residual acts only on the grasp segment, so training
  cost and risk are small.

## 3. Design

### 3.1 Scope and episode

- Only the grasp segment: from the pick-approach handoff (about 5 cm above the mug) → descend → close → lift 5 cm →
  6-DoF perturbation (`grasp_verify.perturb_test`: ± y, x, roll, pitch, yaw, built into the env). About 4–6 s per
  episode.
- Placing and pouring are out of scope; they keep the existing skills and the VLA.

### 3.2 Action: base + bounded residual

```
a_t = a_base(t) + α · clip(π_res(o_t), −B, B)
B: left EEF position ±2 cm, orientation ±10° (axis-angle), finger closure ±0.2 rad (one synergy for index–pinky, one for the thumb)
α: ramps linearly from 0 to 1 over the first 10 % of training
```

- `a_base(t)` is the skill's waypoint interpolation computed from the *perceived* mug pose, the same as `run_skills`.
- The residual is added to the EEF target every step and goes through the same IK action term, so the robot
  controller is unchanged.

### 3.3 Observations: the actor uses only signals a real robot has (asymmetric actor-critic)

| | Actor (deployed) | Critic (simulation only) |
|---|---|---|
| Hand | left EEF pose (FK from joint encoders), finger joint angles, previous residual | same |
| Mug | perceived mug pose (0–10 mm error in any direction + handle-angle error, emulating SAM3 + ZED 2i), phase t/T | true mug pose and velocity, mug pose in the hand |
| Contact | — (tactile later, see R4) | fingertip contact forces, mug–table / mat contact |

The actor never sees ground truth, so it transfers directly to the real robot (a.2). The critic uses privileged
information to stabilise learning (Asymmetric Actor Critic). DextrAH-G applies the same "privileged teacher →
deployable student" idea to dexterous grasping.

**What asymmetric actor-critic means:** actor-critic methods such as PPO and SAC have two networks. The actor chooses
actions and is the policy that gets deployed; the critic only estimates during training how good a state is (the
value), which tells how much better or worse each action was than expected and keeps the actor's updates stable. The
critic is not used at deployment, so its inputs need not exist on the real robot. "Asymmetric" means the two see
different observations: the actor sees only deploy-time signals (the perceived, noisy mug pose, joint angles); the
critic also sees privileged simulator information (true mug pose, fingertip forces, the true pose of the mug in the
hand). The better the critic's estimate, the faster and more stable training is, while the actor, fed only deployable
observations, can go straight to the real robot. In this task, whether the mug is held firmly is hard to see from the
perceived pose but obvious from contact forces and ground truth: letting the critic see contact forces tells the actor
during training which corrections get the handle wrapped by the fingers, without the actor needing a force sensor.

### 3.4 Reward

- Main reward (sparse): passing the 6-DoF perturbation test = +10 (the same verdict as `grasp_bench`: mug drift in the
  hand ≤ 12 mm, angular drift ≤ 10°, still off the table).
- Shaping (small weights): lift height, change of the mug's pose relative to the hand while lifting (smaller is
  better), distance the mug is pushed before closure (penalty), touching the bottle or the mat (penalty), residual
  magnitude (L2 penalty, so it corrects only when needed).
- From the P4b benchmark: once the skill gets the mug into the hand the grasp is very stable (< 1 mm drift under
  perturbation); failures happen before that. So "in the hand" (handle wrapped at closure) gets a higher shaping weight
  than the perturbation.
- Perturbation curriculum: first ±1 cm / ±3°, then ±3 cm / ±10° once success > 80 % (like RARL's adversarial
  disturbances, but on a fixed schedule so results are reproducible).

### 3.5 Domain randomization

| Item | Range | Why |
|---|---|---|
| Perception error | 0–10 mm, uniform direction; handle angle ±5° | P4.3: failures are decided by the error direction |
| Initial mug state | normal reset + recovery injection states (mat edge, on the mat, on the table; yaw ±15°) | lets recovery reuse the same grasp |
| Friction, mug mass | 0.5–1.2, ±30 % | real-world variation |
| Finger PD, observation delay | ±20 %, 0–2 steps | consistent with the collector's DR |
| Right-hand idle pose | P4b right-hand offset + DR noise | avoids hitting the bottle at reset |

### 3.6 Algorithm and implementation

- **PPO (rsl_rl) + Isaac Lab parallel envs:** no cameras (the actor takes poses, not images); estimated 1–2k envs on a
  4090 (to be measured).
- The new env lives in its own folder (`agents/openarm-agentbot/openarm_agent/rl_grasp/`) and uses a subset of the
  Pour-Water scene (mug, mat, bottle as an obstacle). `pour_water_env_cfg.py` and `openarm_linkerhand_o6.py` are **not**
  modified.
- For later fine-tuning on the real robot: off-policy (SAC, as in ResFiT) with the sparse success signal only.
- Deployment: the residual policy is a small MLP (about 0.1 M parameters) registered in the skill library as a grasp
  skill. `RepairTools.skill_pick` calls base + residual, so recovery automatically uses the same grasp (c.1).

## 4. Evaluation and gates (every step with GUI + recording)

| Evaluation | With | Gate |
|---|---|---|
| Grasp robustness (main metric) | `bench/grasp_bench.py`, seeds 7000–7029 × error 0 / 3 / 10 mm | 3 mm: ≥ 90 % pass; 10 mm: ≥ 80 %; 0 mm: no regression |
| Failure direction | polar plot of error direction vs outcome (same as P4.3) | failures no longer concentrated sideways |
| Into recovery | the 4 P4b recovery verifications, same seeds | at least one type ≥ 90 % → admitted |
| Into the whole pipeline | P4.1 hybrid + recovery, seeds 0–49 | not below P4.1's 46/48 |
| Before the real robot | actor uses perceived signals only; residual clipped to B | code tests + log checks |

## 5. Milestones

| Stage | Content | Pass condition |
|---|---|---|
| R0 | new env + base skill replay (residual = 0) matches `grasp_bench` pass rates (±1 seed) | env and benchmark agree (**done**: 25 / 20 / 16 vs 25 / 20 / 17) |
| R1 | ground-truth observations + residual, PPO training | 10 mm pass rate clearly above the base (**done**: 30 / 30 / 28) |
| R2 | perceived observations (asymmetric critic) + full DR + perturbation curriculum | meets the section 4 gates (**done**: 27 / 28 / 28, see 5.2) |
| R3 | into recovery and the whole pipeline; residual registered in the skill library | at least one recovery type admitted; hybrid does not regress |
| R4 (optional) | tactile (GF515 / DM-Tac fingertips) as actor observation; off-policy fine-tuning on the real robot | to be defined |

### 5.1 R0 and R1 results (2026-11-15, GUI + recording, DR on)

Implementation: `agents/openarm-agentbot/openarm_agent/rl_grasp/` (`residual.py`, `base_plan.py`, `rewards.py`,
`grasp_env.py`, `ppo.py`, `train.py`, `bench_residual.py`). Runs: `agents/openarm-agentbot/var/runs/rrl/`.

| | 0 mm | 3 mm | 10 mm |
|---|---|---|---|
| p45 skill (P4b) | 25 | 20 | 17 |
| R0 (new env, residual = 0) | 25 | 20 | 16 |
| R1 iteration 75 | 26 | 27 | 24 |
| R1 iteration 249 | **30** | **30** | **28** |

Implemented differently from the original design:
- **Decision rate:** the residual decides every 8 simulation steps and holds for 8 steps, `init_noise_std` 0.15.
  Independent per-step noise (std 0.3) gave 0/8 at α = 1 and PPO could not learn.
- **Episode:** a fixed 1200 simulation steps (grasp + 6-DoF perturbation), all envs in sync. The perturbation segment is
  built from the measured EEF at the end of the pick.
- **Reward:** the scene has no contact sensors, so there is no contact penalty; the critic sees the true mug pose,
  velocity and the injected error vector.
- **Memory:** Isaac Lab Pink IK's `RobotWrapper.BuildFromURDF` replaced by a kinematics-only model (1.9 GB / env → 0).

Notes:
- R1's actor sees ground truth, i.e. it knows the error: an upper bound.
- R1's grasp tilts the mug more (median tilt 3.6° → 10.7°). R2 adds tilt shaping; R3 must confirm placing and pouring
  are unaffected.
- R1's two remaining failures (10 mm, direction 100–120°, mug not in the hand) both pass when rerun alone: edge cases.
  If R2 fails in the same region, enlarge B or let the residual move the approach point (section 6).

### 5.2 R2 setup (started 2026-11-15, GUI + recording)

`chain_r2.sh`: 144 envs × 100 iterations (14,400 episodes; R1 was 48 × 250 = 12,000. Training is bound by one CPU core
and per-step rendering: going from 48 to 144 envs only raised an iteration from about 160 s to about 210–270 s).
Restarted 11-16 00:29 (the earlier 48-env run was stopped at iteration 6). After training, the last checkpoint runs the
same benchmark automatically (seeds 7000–7029 × 0 / 3 / 10 mm, standard mug, no handle-angle error, directly comparable
with R0 / R1).

| Item | R1 | R2 |
|---|---|---|
| Actor's mug pose | ground truth | perceived (position error 0–10 mm + handle-angle error ±5°; the base aims at this value too) |
| Critic | ground truth + error vector | same; the error vector's z component (always 0 before) now holds the handle-angle error, same dimension |
| Mug physics DR | none | friction 0.5–1.2, mass × 0.7–1.3, redrawn every reset (`--physics_dr`) |
| Perturbation size | fixed ±3 cm / ±10° | curriculum: ±1 cm / ±3°, raised to ±3 cm / ±10° when α = 1 and the last 10 iterations average > 80 %, at the latest at iteration 50 |
| Tilt penalty | none | −1 per 10° of mug tilt at lift (capped at 2, only when the mug is in the hand; success +10) |

Not done: finger PD ±20 %, observation delay (with a decision every 8 steps, a 0–2 step delay matters little), recovery
initial states (R3).

**R2 results (2026-11-16, checkpoint 99, same benchmark conditions as R0 / R1):**

| | 0 mm | 3 mm | 10 mm | Median mug tilt |
|---|---|---|---|---|
| R0 (base) | 25 | 20 | 16 | 3.6° |
| R1 (ground-truth observations, upper bound) | 30 | 30 | 28 | 10.7° |
| **R2 (perceived observations)** | **27** | **28** | **28** | 8.4° |

- Gates: 3 mm 28 ≥ 27, 10 mm 28 ≥ 24, 0 mm 27 ≥ 25 → pass. 4 / 8 / 12 more seeds than R0; at 0 mm seeds 7022 and 7029
  pass with R0 but fail with R2.
- Failures: seeds 7022 and 7028 fail at all three errors, 7029 only at 0 mm; all are "mug not in the hand" (palm
  pressing on top of the mug, fingers not around the body). Unrelated to the error direction; more likely tied to those
  seeds' DR draws (not yet investigated).
- Curriculum: the small-perturbation stage never exceeded 80 % training success and was raised at the iteration-50
  cap; the last 10 iterations averaged 90 % training success.
- The tilt penalty lowered tilt from R1's 10.7° to 8.4°, still more than the base; R3 must check placing and pouring.
- Time: training 7.6 h (00:29–08:07), benchmark 3.5 h.

## 6. Risks

- **For some error directions the base cannot reach the handle at all:** the residual cannot learn if B is too small.
  Mitigation: check in R1 whether B = 2 cm suffices; if not, raise to 3 cm or let the residual move the approach point.
- **Sim-to-real contact gap:** the LinkerHand O6's friction and fingertip geometry. Mitigation: friction DR and margin
  in the perturbation gate; ResFiT-style light fine-tuning on the real robot.
- **Reward hacking** (e.g. a crooked grasp that still passes): spot-check the recordings and use the change of the mug's
  pose in the hand as a secondary metric.

## 7. References

- Silver, Allen, Tenenbaum, Kaelbling. *Residual Policy Learning*. 2018. https://arxiv.org/abs/1812.06298
- Johannink et al. *Residual Reinforcement Learning for Robot Control*. ICRA 2019. https://arxiv.org/abs/1812.03201
- Yuan et al. *Policy Decorator: Model-Agnostic Online Refinement for Large Policy Model*. ICLR 2025. https://arxiv.org/abs/2412.13630
- Ankile et al. *From Imitation to Refinement — Residual RL for Precise Assembly* (ResiP). 2024. https://arxiv.org/abs/2407.16677
- Ankile et al. *Residual Off-Policy RL for Finetuning Behavior Cloning Policies* (ResFiT). 2025. https://arxiv.org/abs/2509.19301
- Lum et al. *DextrAH-G: Pixels-to-Action Dexterous Arm-Hand Grasping with Geometric Fabrics*. CoRL 2024. https://arxiv.org/abs/2407.02274
- Pinto et al. *Asymmetric Actor Critic for Image-Based Robot Learning*. RSS 2018. https://arxiv.org/abs/1710.06542
- Pinto et al. *Robust Adversarial Reinforcement Learning*. ICML 2017. https://arxiv.org/abs/1703.02702
- Wang et al. *DexGraspNet* (grasp stability checked in simulation with forces from several directions; the source of
  the 6-DoF perturbation test). ICRA 2023. https://arxiv.org/abs/2210.02697
- Petrenko et al. *DexPBT: Scaling up Dexterous Manipulation for Hand-Arm Systems with Population Based Training*. RSS 2023. https://arxiv.org/abs/2305.12127
- Rudin et al. *Learning to Walk in Minutes Using Massively Parallel Deep RL* (rsl_rl PPO). CoRL 2021. https://arxiv.org/abs/2109.11978
