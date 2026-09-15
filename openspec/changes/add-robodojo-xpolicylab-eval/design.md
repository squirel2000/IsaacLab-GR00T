# Design

## Context

The 2026-09-14 research report (`humanoid_robot` repo, published as a Claude artifact this session — see that session's memory `project-xpolicylab-evaluation-decision` for the full findings) established:

- XPolicyLab is a pure policy-adapter layer — one WebSocket contract (`policy/<POLICY>/model.py` server ⇄ environment client) that both official leaderboards are built on. Its own repo tree has no `env/`, `env_cfg/`, or `task/` directory anywhere.
- RoboDojo owns the actual simulation environment: 54 runnable Isaac Sim tasks (42 base + 12 Generalization `_random` variants) across five capability dimensions, on three real-world embodiments (ARX X5, Gemini 305, Piper X — all parallel-gripper bimanual stations).
- XPolicyLab's policy zoo already ships `policy/GR00T_N17` and two DM0.5-family adapters (`policy/OpenDM`, `policy/Dexbotic_DM0`) — the same model families as `engines/vla/Isaac-GR00T` / `Isaac-GR00T_n1d7` and `engines/vla/opendm`. No new adapter code is needed to attempt a submission with either family.
- The live RoboDojo simulation leaderboard's #1 (DM0.5, 24.90/19.34%) runs the same open-source `OpenDM` codebase already vendored here — the barrier to attempting a submission with this family is a training-data/checkpoint question, not an integration one.
- The embodiment ceiling holds: no dexterous-hand or humanoid embodiment exists on either official leaderboard, and RoboDojo's own "Future Extensions" section still lists Dexterous Manipulation as unshipped. This reconfirms (independently, a third time) the exclusion already established for the OpenArm O6 comparison in `add-dm05-pourwater-eval`-adjacent work.

Same session, a pilot was run to verify all of the above by actually doing it, at `~/Gits/RoboDojo` (outside this repo):

- Full native install (`scripts/install.sh -i`) — its own conda env `RoboDojo`, Python 3.11, own vendored IsaacLab/CuRobo fork via git submodule.
- 39GB asset download (`scripts/init_assets.sh`), `update_embodiment_config_path.py`.
- One fully rendered `stack_bowls` episode (800 steps, 3 camera views, `_result.json`) using the zero-action `demo_policy` reference adapter — proving the render/WebSocket/result-write path end to end.

Two real, structural environment bugs were found and fixed, and must be carried into this repo's version rather than rediscovered:

1. **`websockets` version split is load-bearing.** XPolicyLab's policy-server code (`client_server/ws/model_server.py`) hard-imports `websockets.asyncio.server`, which only exists in `websockets>=13` (XPolicyLab's own `pyproject.toml` pins `>=14.0`). Isaac Sim's bundled stack needs `websockets==12.0` (RoboDojo's own `install.sh` re-pins this via `pin_runtime_deps()` after every step). These cannot share one conda env. The sim-side client (`src/eval_client/eval_env.py`) deliberately uses the legacy top-level `websockets.connect` API, which still works on 12.0 — only the *policy-server* side needs the newer package.
2. **Isaac Sim's first-launch EULA prompt is interactive by default.** `OMNI_KIT_ACCEPT_EULA=YES` (checked in `isaacsim/kit/kit_app.py`'s `check_eula()`) suppresses it, but it only persisted inside `install.sh`'s own shell in the pilot — it must be exported by every later `eval`/`smoke`/`benchmark` invocation.

Current state this builds on, elsewhere in this repo:

- `engines/vla/opendm` and `engines/vla/Isaac-GR00T`/`Isaac-GR00T_n1d7` hold the checkpoints and training code for the two model families XPolicyLab already has ready adapters for.
- `engines/sim/IsaacLab` is IsaacLab 2.3.2 / Isaac Sim 5.1.0 — a version match for what RoboDojo needs, but (confirmed this session) RoboDojo vendors its own fork via git submodule and does not attach to this checkout.
- `agents/evalbot` is the existing closed-loop IsaacLab eval agent for GR00T/starVLA checkpoints on OpenArm tasks — a structural precedent for `agents/robodojo-evalbot`'s shape, not something this proposal touches or depends on.

## Goals / Non-Goals

**Goals:**

- Make the already-proven pilot reproducible by anyone else on the team from a clean checkout of this repo, at the same bar as `add-rldx1-cansorting-eval` task 2.6's regression check (re-run and confirm the known-good result).
- Reuse this repo's existing GR00T-N1.7 / OpenDM checkpoints via XPolicyLab's ready-made adapters, without duplicating checkpoint storage.
- Get at least one existing checkpoint through a full local RoboDojo benchmark sweep as a pre-submission dry run, producing a real number.
- Leave a clear, followable path toward an actual leaderboard PR, without this proposal committing to opening one — that call depends on the research report's still-open "why" question (external credibility vs. a DM0.5 sanity check vs. something else).

**Non-Goals:**

- Anything about OpenArm O6 / LinkerHand. Out of scope structurally (no matching embodiment exists on either leaderboard), not by choice.
- Reproducing DM0.5's #1 score. That is Dexmal's own checkpoint and compute; this proposal's bar is "get a real, honestly-labeled number," not "beat #1."
- Real-world RoboDojo-RealEval submission. Requires hardware this team does not have; simulation track only.
- Touching `agents/evalbot` or any existing OpenArm evaluation path. Fully additive.
- Co-training a new checkpoint on RoboDojo's own data. That is the actual Value-A bet and a much larger effort; this proposal only gets the *existing* checkpoints wired and scored, as the cheap first data point that informs whether co-training is worth it.

## Decisions

### 1. Two engines' worth of code, one gitlink

`engines/bench/RoboDojo` is the only new top-level entry. Its own `XPolicyLab/` submodule (plus `third_party/IsaacLab`, `third_party/curobo`) travels with it via RoboDojo's existing `.gitmodules` and is not separately registered in this repo's `workspace.yaml`.

*Reasoning:* XPolicyLab has no standalone value outside a benchmark that mounts it — the research report's §2 established it is pure adapter code with nothing to run on its own. RoboDojo's own README already documents "mount `XPolicyLab/` beside `env_cfg/`, `scripts/`, `src/eval_client/`, `task/`" as the supported layout; fighting that structure to track XPolicyLab separately would buy nothing.

*Alternative considered:* a standalone sibling repo (`~/Gits/xpolicylab-eval`), per the research report's repo-shape §9 Option 2. Rejected there and here for the same reason — it re-invents the gitlinked-engine convention this repo already has, for a workload this convention was built for.

### 2. Reuse existing checkpoints via mount, never copy

`XPolicyLab/policy/GR00T_N17/checkpoints/` resolves through `XPolicyLab.utils.checkpoint_resolver` — highest-priority resolution is an explicit `checkpoint_path` key in `deploy.yml`. Point that key at `artifacts/checkpoints/gr00t/<run_name>` directly (or a symlink, if the adapter's own code assumes a local relative path) rather than copying weights. A GR00T-N1.7 checkpoint is tens of GB; duplicating it per-engine defeats the point of the shared `artifacts/` plane this repo's README describes.

### 3. Every policy adapter gets its own conda env, separate from the sim env — no exceptions

Confirmed this session: `websockets>=14` (policy server) and `websockets==12.0` (Isaac Sim) cannot coexist in one env. `agents/robodojo-evalbot`'s scripts create one env per adapter (`demo-policy`, `gr00t-n17-xpl`, `opendm-xpl`, ...) via that adapter's own `install.sh`, and always launch with `--policy-env <adapter-env> --eval-env RoboDojo` explicit on every `scripts/robodojo.sh` call. Never install a policy adapter's `pip install -e XPolicyLab/` into the `RoboDojo` sim env.

*Alternative considered:* pin `websockets` per-call with a wrapper that swaps versions before each process starts. Rejected — fragile (a background `pip install` from either side re-breaks it, per the Risks section below) and exactly the kind of shared-env problem XPolicyLab's client/server split was designed to avoid in the first place.

### 4. `OMNI_KIT_ACCEPT_EULA=YES` is exported by the agent's own launch scripts, not assumed inherited

It only persists inside the shell that ran `install.sh` in the pilot. Every `robodojo-evalbot` entry point that shells out to `scripts/robodojo.sh eval`/`smoke`/`benchmark` must export it itself, not rely on it being set globally.

### 5. Start from existing adapters, write no new adapter code

Both `GR00T_N17` and `OpenDM` already exist upstream in XPolicyLab (confirmed by directory listing this session). The work in this proposal is pointing their checkpoint resolvers at this repo's artifacts and running the existing eval commands — not scaffolding a new `policy/<POLICY>/` directory.

*Alternative considered:* writing an OpenArm-specific adapter to probe whether the embodiment ceiling could be worked around at the adapter layer. Rejected — out of scope per Non-Goals, and the research report already established the blocker is missing task/scene assets on RoboDojo's side, which no amount of adapter code fixes.

## Risks / Trade-offs

- **Second Isaac Sim install, real disk/time cost.** RoboDojo's installer pulls its own Isaac Sim 5.1 + IsaacLab fork + CuRobo, independent of `engines/sim/IsaacLab` → budget ~30–90 minutes and confirm free disk before running (the pilot needed 39GB for assets alone, more for conda envs and Isaac Sim's extension cache).
- **`websockets` pin drift.** A future `pip install` inside either env can silently re-break Decision 3's split. Mitigation: the install/verification scripts re-assert the pin on every run, mirroring RoboDojo's own `pin_runtime_deps()` pattern, and `agents/robodojo-evalbot`'s doctor-equivalent check should verify both envs' `websockets` versions explicitly.
- **Leaderboard drift.** Rankings update roughly every 1–2 weeks; do not hard-code a specific rank or score into any success criterion for this work.
- **License text mismatch.** RoboDojo's `LICENSE` file (MIT) contradicts its own README's "Non-Commercial Research License" claim. Immaterial for this research-only work; flag to a maintainer before any commercial framing of results.
- **Official vs. self-reported scores.** A clean local `benchmark --eval-num native` sweep is not an anti-cheat-verified official leaderboard entry. The PR decision is explicitly out of this proposal's scope (see Open Questions).
- **Low scores are expected and are not yet informative.** Neither the existing GR00T-N1.7 nor OpenDM checkpoint was trained on RoboDojo's own data — a low sweep result here says "wrong training distribution," not "bad training pipeline." Do not treat step 5's numbers as a verdict on model quality without first co-training on RoboDojo's own data.

## Migration Plan

1. Gitlink `engines/bench/RoboDojo` at commit `ee67a14` (the pilot's validated HEAD); register `robodojo` / `WS_ROBODOJO` in `workspace.yaml` / `paths.env`. Inert — nothing depends on it yet.
2. Re-run the pilot from the new path end to end (`scripts/install.sh -i`, `init_assets.sh`, `update_embodiment_config_path.py`, the `demo_policy` eval) and confirm it still renders `stack_bowls` cleanly. This validates the promotion against the pilot's own known-good result, same bar as `add-rldx1-cansorting-eval` task 2.6.
3. Stand up `agents/robodojo-evalbot/` (charter, config, README); move the two environment fixes from Decisions 3–4 into its install/launch scripts as commented, idempotent fixes — not left to be rediscovered.
4. Wire an existing GR00T-N1.7 checkpoint through `policy/GR00T_N17` via Decision 2's mount convention; smoke-eval one task to validate wiring (expect a low, non-zero score — this checkpoint was never trained on RoboDojo's data).
5. Run a full local benchmark sweep for that checkpoint; record the result next to the research report's live leaderboard snapshot.
6. Repeat 4–5 for `policy/OpenDM` against an `engines/vla/opendm` checkpoint (the same family as the live #1, DM0.5).
7. Report both numbers and decide, per the research report's open "why" question, whether a co-training run and/or an actual leaderboard PR are worth pursuing next.

Rollback: every step is additive. The gitlink and the new agent directory can be removed without touching any existing engine, agent, or checkpoint.

## Open Questions

- Which checkpoint to wire first for step 4 — is there a GR00T-N1.7 run already trained with a camera/action-space layout close enough to RoboDojo's ARX X5 config to be worth trying zero-shot, or should step 4 be treated purely as a wiring smoke test with an arbitrary existing checkpoint? Resolve by checking `artifacts/checkpoints/gr00t/` against `env_cfg/robot/dual_x5.yml`'s action layout before picking one.
- Does sharing an OpenDM/GR00T checkpoint's RoboDojo evaluation results require the same kind of licence-boundary path convention `add-rldx1-cansorting-eval` used for RLDX-1 (`artifacts/rldx1/`, kept out of the product checkpoint tree), given RoboDojo's own license text is internally contradictory? Resolve by asking the maintainers directly rather than guessing.
- Whether to pursue an actual leaderboard PR at all — deferred to the research report's open question about what the submission is *for* (external credibility for the training pipeline vs. a sanity check against DM0.5 vs. something else). That answer decides whether this becomes a one-off report or a recurring step after every major training run.
