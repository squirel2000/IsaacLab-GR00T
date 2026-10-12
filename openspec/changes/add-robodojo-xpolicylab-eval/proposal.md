# Fold RoboDojo + XPolicyLab into IsaacLab-GR00T as new engines

## Why

A 2026-09-14 research pass (`humanoid_robot` repo, published report) established that XPolicyLab is a pure policy-adapter layer with zero simulator code, RoboDojo owns the actual 54 runnable Isaac Sim tasks behind it, and both official leaderboards (RoboDojo's own, and RoboTwin 2.0's) are literally "powered by XPolicyLab submissions." Crucially, XPolicyLab's policy zoo already ships ready-made adapters for `GR00T_N17` and two DM0.5-family policies (`OpenDM`, `Dexbotic_DM0`) — the exact model families this repo trains in `engines/vla/Isaac-GR00T` and `engines/vla/opendm`. The live RoboDojo simulation leaderboard's current #1 (DM0.5, 24.90/19.34%) is the same open-source `OpenDM` codebase already vendored here.

Same session, a real pilot was executed and verified end-to-end at `~/Gits/RoboDojo` — outside this repo, as a scratch checkout: native install, a 39GB asset download, and one fully-rendered `stack_bowls` episode (3 camera views, `_result.json`) using the zero-action `demo_policy` reference adapter. This proved the adapter contract works on this machine, but the checkout is not reproducible by anyone else, is not tracked in `workspace.yaml`, and duplicates IsaacLab/GR00T code this repo already has.

This proposal folds that proven pilot into the monorepo as new engines, following the exact pattern `add-rldx1-cansorting-eval` already established for a third-party VLA integration, so the next person (or agent) can build it from a clean checkout instead of re-deriving the two real environment bugs the pilot hit.

**Explicitly not about OpenArm O6.** The research report's embodiment-ceiling finding holds: neither official leaderboard has a dexterous-hand or humanoid embodiment (RoboDojo's own "Future Extensions" still lists Dexterous Manipulation as unshipped). This proposal is scoped to getting an existing GR00T-N1.7 / OpenDM checkpoint a real, external score on RoboDojo's own ARX X5 embodiment — training-pipeline validation, decoupled from the OpenArm question, not an OpenArm capability.

## What Changes

- **Track RoboDojo as an engine.** Add `engines/bench/RoboDojo` as a gitlink (no `.gitmodules` entry, matching how this repo's other nine engines are tracked), pinned at the commit this session's pilot validated (`ee67a14`). RoboDojo's own submodules (`XPolicyLab/`, `third_party/IsaacLab`, `third_party/curobo`) travel with it and are **not** separately registered at this repo's top level.
- **Register it in the path-resolution convention.** `robodojo: engines/bench/RoboDojo` in `workspace.yaml`, `WS_ROBODOJO` in `paths.env`.
- **New agent `agents/robodojo-evalbot/`**, following the `evalbot` / `rldx-trainbot` charter/config/README pattern, owning: the install/asset lifecycle, a checkpoint-mount convention that reuses this repo's existing `artifacts/checkpoints/gr00t/` instead of duplicating weights, and the two environment fixes the pilot found (see design.md).
- **Wire one real GR00T-N1.7 checkpoint and one real OpenDM checkpoint** through their existing XPolicyLab adapters, and run a full local `benchmark --eval-num native` sweep for each, producing a real (if likely low, since neither checkpoint is co-trained on RoboDojo's own data yet) number to sit next to the live leaderboard.
- **No existing engine, agent, dataset, or checkpoint is modified.** This is additive only — see design.md's rollback note.

## Capabilities

### New Capabilities

- `robodojo-xpolicylab-integration`: how RoboDojo + XPolicyLab live in this monorepo — the engine gitlink, the two-conda-env-plus-per-adapter-env topology (sim env vs. each policy adapter's own env — these cannot share one env, confirmed this session), the checkpoint-mount convention, and the asset/install lifecycle.
- `robodojo-leaderboard-submission`: the process for getting an existing (or later, co-trained) GR00T-N1.7 or OpenDM checkpoint through a full local RoboDojo evaluation sweep, as the groundwork for an eventual official leaderboard PR.

### Modified Capabilities

None — `openspec/specs/` has no existing RoboDojo/XPolicyLab capability to modify.

## Impact

**Repo structure**
- `engines/bench/RoboDojo` — new gitlink
- `workspace.yaml`, `paths.env` — new `robodojo` / `WS_ROBODOJO` entry
- `agents/robodojo-evalbot/**` — new agent (harness, config, charter)
- No existing engine, agent, dataset, or checkpoint path changes

**Systems**
- asus-4090: RoboDojo vendors its **own** Isaac Sim 5.1 + IsaacLab fork + CuRobo via git submodule (`yuechen0614/IsaacLab`, `yuechen0614/curobo`) — confirmed this session it does **not** attach to `engines/sim/IsaacLab`, so this is a second, independent Isaac Sim install, not a reuse. Budget disk (assets alone were 39GB in the pilot) and ~30–90 min install time.
- Two-plus new conda envs minimum: `RoboDojo` (Python 3.11, sim side) and one per policy adapter (`demo-policy`, `gr00t-n17-xpl`, `opendm-xpl`, ...) — never shared with the sim env (see design.md Decision 3).

**Known risks**
- RoboDojo's `LICENSE` file (MIT) contradicts its own README's "Non-Commercial Research License" claim — immaterial for this research-only work, but worth a maintainer question before anything commercial.
- Official leaderboard listings go through RoboDojo's cloud pipeline with anti-cheat verification; a clean local sweep is not automatically an official entry — that PR decision is explicitly deferred (see design.md Open Questions).
