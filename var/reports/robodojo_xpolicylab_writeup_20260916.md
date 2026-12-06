# RoboDojo + XPolicyLab Integration — Final Report and Leaderboard-PR Decision

**Plan:** `docs/superpowers/plans/2026-09-15-robodojo-xpolicylab-eval.md` (openspec change `add-robodojo-xpolicylab-eval`)
**Date:** 2026-09-16
**Status:** Tasks 1–6 (+ 3 supplementary tasks) complete. This is Task 7 — the final synthesis and the explicit go/no-go call the plan's spec requires.

This report stands alone: a reader who was not in this session should be able to understand what was built, what was found, and what to do next from this document alone.

---

## 1. What was built

- **`engines/bench/RoboDojo`** — a new gitlinked engine (pinned at commit `ee67a14` at promotion time; RoboDojo's own installer re-syncs its `XPolicyLab`/`third_party/curobo` submodules to their remote tips on every install, so those pins drift on re-install by RoboDojo's own design, not a defect here). Brings RoboDojo's own Isaac-Sim-based benchmark (54 runnable tasks across 5 capability dimensions — generalization, memory, precision, long-horizon, open — on three real-world embodiments: ARX X5, Gemini 305, Piper X) plus its vendored `XPolicyLab` policy-adapter layer (one WebSocket contract: `policy/<POLICY>/model.py` server ⇄ RoboDojo sim client).
- **`agents/robodojo-evalbot/`** — the new agent that owns this integration: `charter.md`, `config.yaml`, `README.md`, and a `harness/` directory with two scripts:
  - `harness/setup_policy_env.sh` — builds a dedicated environment per policy adapter (conda or `uv`, whichever the adapter's own `install.sh` uses) and verifies it has the modern `websockets.asyncio.server` API the policy-server side needs (`websockets>=13`), which cannot coexist in the same environment as Isaac Sim's own bundled `websockets==12.0` requirement. This is why every adapter gets its own env, never shared with the `RoboDojo` sim env.
  - `harness/run_eval.sh` — a thin wrapper around `$WS_ROBODOJO/scripts/robodojo.sh` that (a) exports `OMNI_KIT_ACCEPT_EULA=YES` itself, since Isaac Sim's first-launch EULA prompt only persists inside the shell that originally ran `install.sh`, and (b) refuses to run unless `--policy-env` and `--eval-env` are both given and are different environments (enforcing the websockets-split rule above).
- **`workspace.yaml`/`paths.env`** additions registering `robodojo` / `$WS_ROBODOJO` as a workspace path, so any script can resolve the RoboDojo checkout without a hardcoded path.
- Checkpoints are mounted **by reference only** — every wiring in this report is a `deploy.yml` edit (`model_dir`/`model_path`, `cosmos_model_path`, `bf16`, etc.) inside the nested `XPolicyLab` checkout's own working tree. No checkpoint was copied, no adapter code (`model.py`) was ever edited, and nothing was committed anywhere in the nested `RoboDojo`/`XPolicyLab` checkouts during this session — all such state is local-only and will need to be re-applied after a fresh clone or a `download_ckpt.sh` re-run.

This satisfies the plan's `robodojo-xpolicylab-integration` spec requirements (gitlink + workspace key, per-adapter env, EULA export, checkpoint-by-reference) — all four requirements are exercised by real, working runs documented below, not just present in code.

---

## 2. What was found — the real shape of the results

The plan's own Task 7 template was written expecting a simple "both checkpoints score low/zero because of cross-embodiment mismatch" outcome. What this session actually found is more specific and more useful than that:

### 2.1 The RoboDojo + XPolicyLab pipeline itself is proven sound, end to end

Confirmed with checkpoints whose own observation-key naming matches what each adapter expects:

- **`GR00T_N17`**, using RoboDojo's own official reference checkpoint (`RoboDojo-sim-arx_x5-joint-0`, downloaded via `download_ckpt.sh huggingface GR00T_N17` from `hf://datasets/RoboDojo-Benchmark/RoboDojo`), ran **4 clean episodes across 4 of the 5 capability dimensions**: `stack_bowls` (generalization, the supplementary official-checkpoint task), `swap_blocks` (memory), `deposit_coin` (precision), `general_pickup` (open). Every run produced a real, non-crashing `_result.json` (`eval_time: 1`) plus 3 camera videos, in 100–170s wall-clock each. This is strong evidence the pipeline is robust across task *types*, not a `stack_bowls`-only fluke.
- **`OpenDM`/`DM05`**, using this repo's own `DM05` checkpoint (Dexmal's original pretrained release), ran cleanly on `stack_bowls` once `deploy.yml`'s `bf16` was set to `true` — no adapter code change needed at all.
- **`OpenDM`, using RoboDojo's own official `DM_05` checkpoint** (`TalentBoy/mm-robodojo`, a RoboDojo-native fine-tune of the same `Dexmal/DM05` base), ran all 4 of the same tasks GR00T_N17's official checkpoint was tested on — and **`stack_bowls` actually succeeded** (`success_rate: 1.0`, `score: 100.0`, real `*_success.mp4` footage), the only genuine task success produced anywhere this session (every other run was a completion-only, score-irrelevant confirmation). `swap_blocks`/`deposit_coin`/`general_pickup` completed cleanly (non-crashing, `eval_time: 1`) with `score: 0.0`. One real, investigated-not-glossed-over curiosity: the remote checkpoint directory is labeled `-ee-` (end-effector) with no joint-space variant, but `OpenDM/model.py` hardcodes joint-only support — confirmed the checkpoint's own `norm_stats.json` action dimensionality (14) matches the adapter's requirement before running, and confirmed empirically (via the `stack_bowls` success) this labeling mismatch is not a blocking architectural issue for this adapter, unlike Task 4's GR00T_N17 case — flagged as an unresolved semantic question for anyone chasing `DM_05`-specific competence numbers later, not a pipeline defect.

### 2.2 This repo's own GR00T-N1.7 checkpoints (OpenArm-O6 family) do NOT work with the `GR00T_N17` adapter as shipped — a real, diagnosed, checkpoint-family-wide blocker

Task 4 wired `N1_7_fft_0614_150k_lr5e5_no_tune_visual` (an arbitrary pick, constrained only by needing a `checkpoint-N` subdirectory the resolver requires) and it crashed on the very first inference call, on all 55 internal retries:

```
AssertionError: Video key 'camera' must be in observation
  gr00t_policy.py:247, in check_observation
```

Root cause, independently verified by directly reading the code and the checkpoint's own config (not just trusting the traceback):

- `XPolicyLab/policy/GR00T_N17/model.py` hardcodes RoboDojo-native observation key names at module level — `VIDEO_KEY_CANDIDATES` for video keys `"front"`/`"left_wrist"`/`"right_wrist"`, and unconditional `"left_arm"`/`"right_arm"` state-dict emission — with **no `deploy.yml` field to override this**.
- This repo's own checkpoint's baked-in modality config (`experiment_cfg/final_processor_config.json`) declares `video: ['camera']`, `state/action: ['right_arm', 'right_hand']` — a single-camera, single-arm-plus-hand layout, structurally different from what `model.py` unconditionally emits.
- Confirmed this is checkpoint-family-wide, not this-one-checkpoint-specific: every N1.7 checkpoint locally available is OpenArm-O6-family; none carry RoboDojo-native key naming. A different checkpoint pick would either hit this identical class of crash (if it has a valid `checkpoint-N` layout) or an unrelated `FileNotFoundError` (if it's a flat/fully-materialized checkpoint directory with no `checkpoint-*` subdirectory, which `model.py`'s resolver also hard-requires regardless of checkpoint layout).
- **What a real fix would need:** editing `model.py` to make the video/state key names configurable (e.g. via `deploy.yml`), or adding a mapping/fallback layer so `_encode_observation` can honor a checkpoint's own declared modality keys instead of a fixed constant. This is squarely out of this plan's scope ("configuration only, no new adapter code") — it is a genuine, actionable gap worth fixing in a follow-up, not something this plan's Task 4 could resolve by picking a different checkpoint or tweaking `deploy.yml`.
- Confirmed as checkpoint-specific rather than a pipeline defect: RoboDojo's own official `GR00T_N17` checkpoint declares exactly the key names `model.py` hardcodes (`front`/`left_wrist`/`right_wrist`, `left_arm`/`right_arm`) — an exact match — which is why it runs cleanly while every one of this repo's own checkpoints does not.

Because the crash is architectural (observation-encoding) rather than task-specific, Task 5 (the planned "confirm 2–3 more tasks" bounded pass) was correctly skipped for this repo's own checkpoint — re-running on a different task would reproduce the identical assertion deterministically, at GPU cost, with no new information.

### 2.3 This repo's own OpenDM/DM05 checkpoint DOES work — once `bf16: true` is set, no adapter code changes needed

Task 6 first investigated `OpenDM/model.py`'s own key-handling *before* running anything, and found a genuine structural difference from `GR00T_N17`: `_CAMERA_CANDIDATES` is a candidate-tuple map (`images_1/2/3` → `cam_head`/`cam_left_wrist`/`cam_right_wrist`, etc.), not a single hardcoded name, and it matches RoboDojo's real observation schema exactly (verified against `XPolicyLab/utils/debug_env_client.py`'s `get_obs()` fixture). Robot-state packing is delegated to shared, adapter-agnostic helpers, not reimplemented per-adapter with hardcoded names.

Wiring this repo's own `DM05` checkpoint (via `deploy.yml`'s `model_path`, no copy) hit a different problem: the smoke-eval hung reproducibly (twice — once for ~96 minutes, once bounded to 13 minutes) rather than crashing. Root cause, diagnosed via `nvidia-smi` process-level VRAM/utilization during the hang, not guessed: `bf16: false` loads `DM05` in fp32, consuming ~22.7 GB of the RTX 4090's 24.5 GB, leaving Isaac Sim's renderer only ~1.8 GB — enough to trigger a Vulkan `ERROR_OUT_OF_DEVICE_MEMORY` ~11 seconds into Kit boot, cascading into a CUDA illegal-address error and a permanent watchdog hang (Kit tries to show a `zenity` crash dialog that can't render headless and loops "Hang detected" forever instead of exiting). This was a genuine, host-GPU-capacity-vs-checkpoint-memory-footprint problem — **not** an adapter bug, and **not** a repeat of GR00T_N17's key-mismatch crash (this never even reached inference).

The fix was traced to its mechanism before being applied (not just tried speculatively): `bf16` in `deploy.yml` controls the *load-time storage dtype* of the model weights via HF's `from_pretrained(..., dtype=...)` (fp32 → bf16, halving resident bytes-per-param); the already-`true` `enable_bf16_compute` flag only wraps the inference call in an autocast and never touched resident weight memory, which is why it alone hadn't helped. Setting `bf16: true` and re-running completed cleanly in ~183s with no manual kill needed, GPU utilization staying non-trivial (30–44%) throughout the high-VRAM plateau (the tell that distinguishes real compute from the earlier stuck-context hang signature of ~0–1% utilization). **No adapter code was touched — this was a one-line `deploy.yml` configuration fix.**

### Summary table

| Checkpoint | Family | Co-trained on RoboDojo data? | Wiring result | Tasks confirmed | Notes |
| --- | --- | --- | --- | --- | --- |
| RoboDojo official `GR00T_N17` (seed 0, `RoboDojo-cotrain-arx_x5-3500-joint-0/checkpoint-60000`) | GR00T-N1.7 | Yes (RoboDojo's own co-trained release) | Clean | `stack_bowls` (15.0/0.15), `swap_blocks` (0.0), `deposit_coin` (0.0), `general_pickup` (0.0) — 4/5 capability dimensions | Proves pipeline soundness; not "our" checkpoint |
| This repo's `N1_7_fft_0614_150k_lr5e5_no_tune_visual` (OpenArm-O6) | GR00T-N1.7 | No | **Crashed** — architectural, diagnosed, out-of-scope-to-fix here | none (Task 5 correctly skipped) | Real, actionable adapter gap (see §2.2) |
| This repo's own `DM05` (Dexmal pretrained, not fine-tuned) | OpenDM | No | Clean, once `bf16: true` | `stack_bowls` (0.0/0.0) | No adapter code change needed |
| RoboDojo official `OpenDM`/`DM_05` (`TalentBoy/mm-robodojo`) | OpenDM | Yes (RoboDojo-native fine-tune) | Clean — and **succeeded** on `stack_bowls` | `stack_bowls` (**100.0/1.0, real success**), `swap_blocks` (0.0), `deposit_coin` (0.0), `general_pickup` (0.0) — 4/5 capability dimensions | `-ee-`-labeled checkpoint, forced into joint-only mode by the adapter — ran fine regardless (see §2.1); not "our" checkpoint |

All completed runs used `--eval-num 1` (a single episode per task) as a bounded confirmation pass, per this plan's descoped scope (the user's 2026-09-15 review reduced the original spec's full 54-task sweep to a 2–3-task confirmation) — these are wiring-confirmation numbers, not benchmark-grade scores. `score`/`success` values above are included for completeness; per this session's own standard (and the plan's Non-Goals), *completion, not competence, is the bar* for every run in this table.

**Live external leaderboard reference point** (from the prior session's research report, cited in `design.md`'s Context — not reproduced in full here since that snapshot lives in an external artifact from a different repo/session, not this repo's file tree): the RoboDojo simulation leaderboard's #1 entry at that time was **DM0.5 at 24.90% / 19.34%** (SR / score), running the same open-source `OpenDM` codebase this repo already vendors — i.e. the barrier to a competitive OpenDM submission is a training-data/checkpoint question (co-training on RoboDojo's own data), not an integration one. Leaderboard rankings drift roughly every 1–2 weeks per that same report; do not treat this number as current without re-checking.

---

## 3. Training-distribution caveat (explicit, per the `robodojo-leaderboard-submission` spec)

None of this repo's own checkpoints (either GR00T-N1.7 or OpenDM/DM05) were co-trained on RoboDojo's own data (RoboDojo/RoboTwin) — all are OpenArm-O6-family, a different embodiment from RoboDojo's three supported real-world embodiments (ARX X5, Gemini 305, Piper X). This caveat applies concretely as follows:

- **For the working `OpenDM`/`DM05` result:** the `0.0` score on `stack_bowls` reflects this training-distribution/embodiment mismatch, not a verdict on the OpenDM training pipeline's quality. The wiring and completion are real; the score is not informative about model competence and was never expected to be.
- **For the `GR00T_N17` family:** this caveat is **moot** for this repo's own checkpoints, because that family never got past the wiring crash (§2.2) to produce a score at all — there is no score to misread as a verdict. For RoboDojo's own official `GR00T_N17` checkpoint (which *is* co-trained on RoboDojo data), the caveat does not apply in the first place — that checkpoint's low/zero scores on the 4 tasks it was smoke-tested on are simply an untuned/single-episode result, not a distribution mismatch; the smoke-eval was never trying to demonstrate that checkpoint's competence, only the pipeline's soundness.

---

## 4. Leaderboard-PR decision — explicit, per the plan's Task 7 Step 2 and the spec's "the decision must be explicit" requirement

**Decision: do not open an official leaderboard PR at this time. This proposal's scope ends here — "wired and producing real, if cross-embodiment (or, for GR00T_N17, currently blocked), numbers," not "on the leaderboard."**

Reasoning:

- The one clean, scoreable result this session produced with one of *this repo's own* checkpoints (`OpenDM`/`DM05` via `bf16: true`) is **Dexmal's own base pretrained checkpoint** — not something this team trained, fine-tuned, or would want credited under its own name on a public leaderboard. Submitting it would not represent this team's own training pipeline or work. (RoboDojo's own official `DM_05` checkpoint, which actually succeeded on `stack_bowls`, is even less "ours" — it's RoboDojo's own fine-tune, used here purely to prove pipeline soundness, same role the official `GR00T_N17` checkpoint played.)
- The `GR00T_N17` family — the checkpoint family this team actually trains and iterates on (OpenArm-O6) — **isn't even wired yet** without an adapter code fix (§2.2). There is nothing of this team's own to submit for that family right now.
- Per the plan's own Non-Goals and the spec's requirement that "a local score does not auto-trigger a submission": neither of these two facts changes just because the pipeline now demonstrably works end-to-end. A working pipeline is a prerequisite for a leaderboard submission being worth doing, not a reason to do it.

**What would change this decision, and the recommended next steps, in priority order:**

1. **If the goal is external credibility for this team's own GR00T-N1.7 training pipeline:** the `model.py` observation-key fix (§2.2, §6) has to happen first — there is no scoreable result for this team's own model family until that lands. This is real, scoped engineering work (adapter code, out of this plan's "configuration only" boundary) and should be its own follow-up proposal, not silently folded into a future run of this one.
2. **If the goal is "is OpenDM/DM0.5 worth investing further in":** this proposal has already delivered its actual contribution to that question (per the plan's own "Relationship to fine-tuning" section) — the adapter/checkpoint-loading contract is proven to work, and RoboDojo's own official DM0.5 result on the live leaderboard (#1 at last check) already answers "does this architecture family perform well," while this session answers "does *our* copy of it load and run." A **co-training run on RoboDojo's own downloadable data** (the actual "Value-A bet" the plan's design doc flags as a non-goal here) is the natural next step if the team wants a submission-worthy DM0.5-family result of its own — but that is a materially larger, separate effort (new training run, new data pipeline) and should be evaluated as its own proposal, not assumed as a follow-on task of this one.
3. **Neither of the above is committed to by this report.** This report only records that the option exists and names what unlocks it. The actual next action, if any, is the team's call — this proposal's job was to answer "does the wiring work," and it has: yes, when checkpoint and adapter key-naming agree; no, not yet, for our own GR00T-N1.7 checkpoints specifically.

---

## 5. OpenDM official-checkpoint result — now complete, folded into §2 and the summary table above

Update (2026-09-16, later same day): the background download completed (~5h wall-clock, network throughput variability, not a stall — verified via `/proc/<pid>/io` and TCP socket state). RoboDojo's official `OpenDM`/`DM_05` checkpoint (`TalentBoy/mm-robodojo`) ran cleanly on all 4 tasks and **succeeded outright on `stack_bowls`** (`success_rate: 1.0`) — see §2.1 and the summary table for the full result. This was folded into the analysis above rather than left as a separate section; nothing further is pending from this session's original task list. Full detail: `task-extra-opendm-official-ckpt-report.md` and `var/reports/robodojo_opendm_official_ckpt_20260916.md`.

---

## 6. Follow-up items (concrete, actionable)

1. **`GR00T_N17` adapter fix (real engineering work, not configuration)** — `model.py`'s `VIDEO_KEY_CANDIDATES` and unconditional `left_arm`/`right_arm` state-key emission need to become configurable (via `deploy.yml` or a mapping layer keyed off the checkpoint's own modality config) instead of a fixed module-level constant, so that non-RoboDojo-native checkpoints (like every one of this repo's own OpenArm-O6 N1.7 checkpoints) can be evaluated at all. Out of this plan's scope; needs its own proposal/owner.
2. **`GR00T_N17`'s `config.json` cosmos-path gap** — `model.py`'s `_override_processor_cosmos_model` context manager only patches the Cosmos backbone path inside `processor_config.json`'s copy of the field; it does not patch the same baked-in absolute training-cluster path (`model_name`) in `config.json`'s own top-level copy, which is the one actually used for backbone loading. Any checkpoint uploaded via RoboDojo's own `upload_ckpt.py` from their training cluster will carry this same stale absolute path and need the same one-line manual JSON edit (as was done, non-durably, in the local gitignored download cache for the official-checkpoint task) until this is fixed at the adapter level. Narrow, mechanical, worth fixing.
3. **`download_ckpt.sh`'s automatic policy-name matching fails for `OpenDM`** — its `POLICY_NAME_MAP` expects a local adapter directory named `DM_05`; this repo's adapter directory is named `OpenDM`. The normalized names ("dm05" vs "opendm") don't match, so the script's automatic path resolution fails outright for this adapter. Future official-checkpoint downloads for `OpenDM` need the manual workaround used this session: extend the existing sparse LFS clone with a manual `git lfs pull` for `ckpt/RoboDojo/DM_05/**`, then wire the result via `deploy.yml`'s `model_path` directly, bypassing `download_ckpt.sh`'s name resolution entirely. Document this in `agents/robodojo-evalbot`'s README or the OpenDM adapter's own notes so the next person doesn't have to rediscover it.
4. **`scripts/robodojo.sh eval`'s CLI `--action-type` default silently overrides `deploy.yml`** — the CLI defaults `--action-type` to `ee`, and this value takes precedence over `deploy.yml`'s own `action_type: joint` at the eval-args layer. Both `GR00T_N17` and `OpenDM` are `action_type: joint`-only adapters for RoboDojo's ARX X5 embodiment, and both hit this identical gotcha independently this session (OpenDM fails loudly and cleanly with a `ValueError`; GR00T_N17 without the flag would similarly reject the mismatched action space). Every future invocation of `run_eval.sh eval` for either adapter must pass `--action-type joint` explicitly — this is not optional or inferred from `deploy.yml`. Worth adding as a default or a loud warning in `harness/run_eval.sh` itself so it isn't rediscovered a third time.
5. ~~Fold in the pending OpenDM official-checkpoint result~~ — **done**, see §5.
6. **`DM_05`'s `-ee-`/joint-only labeling discrepancy** (§2.1) is unresolved at the semantic level, even though it didn't block a clean/successful run. Worth a follow-up note before anyone treats this checkpoint's `stack_bowls` success as a real competence signal for a specific action-space claim.

---

## 7. Self-review

- Read all seven required source documents (`progress.md`, `task-4-report.md`, `task-6-report.md`, `task-extra-gr00t-official-ckpt-report.md`, `task-extra-opendm-bf16-report.md`, `task-5-redux-report.md`, both `var/reports/*.md` files) plus `design.md` and the `robodojo-leaderboard-submission` spec directly, rather than relying solely on the task brief's paraphrase of them.
- Confirmed via direct filesystem check that `task-extra-opendm-official-ckpt-report.md` does not exist yet — did not wait on it, marked §5 pending as instructed.
- Stated the training-distribution caveat concretely against each specific result (§3), not just as a generic disclaimer — distinguished the case where it applies (OpenDM/DM05) from the case where it's moot (GR00T_N17, no score exists).
- Made the leaderboard-PR decision explicit and reasoned (§4), not deferred or left implied by the existence of a score, per the spec's own requirement.
- No other repo changes were made — this report only reads existing files and writes this one new file. No `deploy.yml` edits, no eval runs, no environment setup, no `git commit`.

## 8. Issues / concerns

- The leaderboard's "#1 DM0.5 at 24.90%/19.34%" figure cited in §2 is carried over from `design.md`'s Context section (itself citing a prior-session research report published as an external Claude artifact, not a file in this repo) — it is a point-in-time snapshot, not independently re-verified by this task, and the design doc itself warns rankings drift every 1–2 weeks. Treat it as directional, not current.
- This report's recommendation in §4 is a judgment call synthesizing the session's findings, not a mechanical restatement of a rule — flagging that explicitly in case the repo owner weighs the "external credibility" vs. "sanity check" tradeoff differently.
