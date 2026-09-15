# RoboDojo + XPolicyLab Eval Integration Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Fold the already-proven `~/Gits/RoboDojo` pilot (RoboDojo simulator + XPolicyLab policy-adapter layer) into `IsaacLab-GR00T` as a new gitlinked engine, stand up `agents/robodojo-evalbot`, and confirm — on a small, bounded set of RoboDojo's own tasks, not a full 54-task sweep — that one existing GR00T-N1.7 checkpoint and one existing OpenDM/DM05 checkpoint (both already present in this repo; nothing new is downloaded) load and run end-to-end through their XPolicyLab adapters.

**Scope note (read before Task 4/6):** every checkpoint this repo has is trained for the **OpenArm O6 + dexterous-hand** embodiment. RoboDojo's own tasks run on **ARX X5 / Gemini 305 / Piper X** (parallel-gripper, no dexterous hand) — an embodiment neither checkpoint has ever seen. Running them through RoboDojo is therefore a **cross-embodiment wiring/API sanity check** (does the adapter contract, checkpoint loading, and WebSocket round-trip actually work end-to-end), **not** a capability measurement — a near-zero score on RoboDojo's own tasks is the expected, correct outcome and is not a verdict on the checkpoint. This is also why the full 54-task benchmark sweep from the original spec is descoped here to "confirm 2–3 tasks work" (Tasks 5/6 below) — sweeping all 54 tasks would only multiply confirmations of the same expected mismatch. See "Relationship to fine-tuning on our own tasks" after Task 7 for where the *actual* capability question (would this checkpoint family help our OpenArm O6 tasks) gets answered instead.

**Architecture:** RoboDojo owns the actual Isaac Sim tasks (54 runnable, ARX X5/Gemini 305/Piper X embodiments); XPolicyLab is a pure WebSocket policy-adapter layer with ready-made `GR00T_N17` and `OpenDM` adapters. RoboDojo is tracked as one new gitlink (`engines/bench/RoboDojo`) with its own nested submodules (`XPolicyLab/`, `third_party/IsaacLab`, `third_party/curobo`) left untouched by this repo's top level. Every policy adapter runs in its own conda env, never the simulator's `RoboDojo` env (a hard `websockets` version conflict), and every eval entry point exports `OMNI_KIT_ACCEPT_EULA=YES` itself.

**Tech Stack:** Bash (install/eval scripts), Python 3.10/3.11 (RoboDojo sim env, per-adapter envs), conda, Isaac Sim 5.1.0 / IsaacLab (RoboDojo's own fork, vendored via submodule — distinct from `engines/sim/IsaacLab`), `uv` (GR00T_N17's own env manager).

**Spec:** [openspec/changes/add-robodojo-xpolicylab-eval/proposal.md](../../../openspec/changes/add-robodojo-xpolicylab-eval/proposal.md), [design.md](../../../openspec/changes/add-robodojo-xpolicylab-eval/design.md), [tasks.md](../../../openspec/changes/add-robodojo-xpolicylab-eval/tasks.md), specs: [robodojo-xpolicylab-integration](../../../openspec/changes/add-robodojo-xpolicylab-eval/specs/robodojo-xpolicylab-integration/spec.md), [robodojo-leaderboard-submission](../../../openspec/changes/add-robodojo-xpolicylab-eval/specs/robodojo-leaderboard-submission/spec.md)

## Global Constraints

- RoboDojo is tracked as a gitlink at `engines/bench/RoboDojo`, index mode `160000`, **no** `.gitmodules` entry at this repo's top level — same convention as the other 9 engines.
- Pinned to commit `ee67a14` (the pilot's validated HEAD at `~/Gits/RoboDojo`, and currently RoboDojo's own `main` tip).
- No existing engine, agent, dataset, or checkpoint is modified. This work is additive only.
- Every policy adapter (`demo-policy`, `gr00t-n17-xpl`, `opendm-xpl`) gets its own conda env, **never** shared with the `RoboDojo` sim env — `websockets>=14` (policy server) vs `websockets==12.0` (Isaac Sim) cannot coexist in one env.
- `OMNI_KIT_ACCEPT_EULA=YES` is exported by every wrapper that may launch Isaac Sim, never assumed inherited from an earlier shell.
- A checkpoint under `artifacts/checkpoints/gr00t/` or `engines/vla/opendm/checkpoints/` is referenced from `deploy.yml` (explicit path key) or symlinked — **never copied**. **No checkpoint is downloaded from XPolicyLab's own model zoo or HuggingFace** — both checkpoints already exist locally in this repo.
- No new `policy/<POLICY>/` adapter code — `GR00T_N17` and `OpenDM` already exist upstream in XPolicyLab; this work is configuration only.
- The GR00T-N1.7 checkpoint source is `isaac_gr00t` (`engines/vla/Isaac-GR00T`), **not** `isaac_gr00t_n1d7` — the latter is slated for deletion; do not add new dependencies on it.
- A local benchmark score never auto-triggers an official leaderboard PR — that decision is recorded separately (Task 7).
- Neither checkpoint is trained on RoboDojo's own ARX X5/Gemini 305/Piper X embodiments — every RoboDojo-side eval in this plan is a wiring check, not a capability measurement (see the Scope note above).

---

### Task 1: Track RoboDojo as an engine

**Files:**
- Create: `engines/bench/RoboDojo` (gitlink, cloned from `https://github.com/RoboDojo-Benchmark/RoboDojo.git`, pinned `ee67a14`)
- Modify: `workspace.yaml` — add `robodojo: engines/bench/RoboDojo` under a new `# --- benchmark engines ---` section
- Modify: `paths.env` — add `export WS_ROBODOJO="$WS_ROOT/$(_ws_get robodojo)"`

**Interfaces:**
- Produces: `$WS_ROBODOJO` (bash env var, resolves to the absolute path of `engines/bench/RoboDojo`) and `workspace.yaml`'s `robodojo:` key — every later task and every `agents/robodojo-evalbot` script resolves the checkout through these, never a hardcoded path.

- [ ] **Step 1: Clone RoboDojo into the target path (outside git's index for now)**

```bash
cd /home/asus/Gits/IsaacLab-GR00T
mkdir -p engines/bench
git clone --recurse-submodules https://github.com/RoboDojo-Benchmark/RoboDojo.git engines/bench/RoboDojo
cd engines/bench/RoboDojo
git checkout ee67a14
git submodule update --init --recursive
```

- [ ] **Step 2: Verify the pinned commit and submodule population**

Run:
```bash
git -C /home/asus/Gits/IsaacLab-GR00T/engines/bench/RoboDojo rev-parse HEAD
ls /home/asus/Gits/IsaacLab-GR00T/engines/bench/RoboDojo/XPolicyLab/client_server/ws/model_client.py
```
Expected: first command prints `ee67a1468510da7624a089164402359f2afc72c8`; second command finds the file (confirms `XPolicyLab` submodule populated).

- [ ] **Step 3: Add the gitlink from the repo root**

```bash
cd /home/asus/Gits/IsaacLab-GR00T
git add engines/bench/RoboDojo
```
Expected: git prints `warning: adding embedded git repository: engines/bench/RoboDojo` (expected — this is the gitlink convention this repo already uses for its other 9 engines) and stages exactly one new path, `engines/bench/RoboDojo`, at mode `160000`. Confirm with:
```bash
git diff --cached --summary
```
Expected output: `create mode 160000 engines/bench/RoboDojo` and nothing else (no nested file entries).

- [ ] **Step 4: Register the workspace key**

Edit `workspace.yaml`, adding a new section after `# --- engines (execution plane) ---`'s existing entries and before `# --- shared tools (inside the control plane) ---`:

```yaml
# --- benchmark engines (external eval harnesses) ---
robodojo: engines/bench/RoboDojo
```

- [ ] **Step 5: Register the paths.env export**

Edit `paths.env`, adding after the `export WS_GALLOP_TELEOP=...` line:

```bash
export WS_ROBODOJO="$WS_ROOT/$(_ws_get robodojo)"
```

- [ ] **Step 6: Verify path resolution from a subdirectory**

```bash
cd /home/asus/Gits/IsaacLab-GR00T/agents
d="$(pwd)"; while [ "$d" != "/" ] && [ ! -f "$d/workspace.yaml" ]; do d="$(dirname "$d")"; done
source "$d/paths.env"
echo "$WS_ROBODOJO"
```
Expected: prints `/home/asus/Gits/IsaacLab-GR00T/engines/bench/RoboDojo`.

- [ ] **Step 7: Commit**

```bash
cd /home/asus/Gits/IsaacLab-GR00T
git add workspace.yaml paths.env
git commit -m "$(cat <<'EOF'
feat: track RoboDojo as a gitlinked engine

Adds engines/bench/RoboDojo (pinned ee67a14, the commit this repo's pilot
validated at ~/Gits/RoboDojo) and its workspace.yaml/paths.env keys. Inert —
nothing depends on it yet.

Co-Authored-By: Claude Sonnet 5 <noreply@anthropic.com>
EOF
)"
```

---

### Task 2: Re-validate the pilot from the new path

This re-runs the pilot's own known-good sequence from `$WS_ROBODOJO`, as the promotion's regression check (same bar as `add-rldx1-cansorting-eval` task 2.6). Every command in this task is one already proven to work at `~/Gits/RoboDojo`.

**Files:** none created — this task only produces conda envs, downloaded assets, and eval output under `$WS_ROBODOJO/eval_result/` (gitignored, not committed).

**Interfaces:**
- Consumes: `$WS_ROBODOJO` from Task 1.
- Produces: a working `RoboDojo` conda env, a working `demo-policy` conda env, downloaded assets, and one confirmed-good `_result.json` — the baseline every later task's "did the wiring work" check compares against.

- [ ] **Step 1: Confirm system packages and free disk before installing**

```bash
dpkg -s cmake build-essential ffmpeg git-lfs 2>&1 | grep -E "Status|package"
df -h /home/asus/Gits/IsaacLab-GR00T
```
Expected: all four packages report `install ok installed` (install any missing ones — `install.sh` will otherwise prompt for `sudo` mid-run); free space comfortably over ~60GB (39GB assets + conda envs + Isaac Sim extension cache).

- [ ] **Step 2: Run the full native install**

```bash
cd "$WS_ROBODOJO"
bash scripts/install.sh -i
```
Expected: completes with `Develop environment setup completed.`; creates conda env `RoboDojo` (Python 3.11). Takes ~30–90 minutes. If any of the 7 steps (`system conda base_deps submodules isaacsim isaaclab curobo`) fails, fix the underlying issue and resume with `bash scripts/install.sh --from <step>` rather than restarting from scratch.

- [ ] **Step 3: Download assets and patch embodiment config paths**

```bash
cd "$WS_ROBODOJO"
bash scripts/init_assets.sh
conda run -n RoboDojo python utils/update_embodiment_config_path.py
```
Expected: `scripts/init_assets.sh` needs `git-lfs`; pulls ~39GB. Confirm free disk beforehand (Step 1).

- [ ] **Step 4: Create the `demo-policy` adapter env, separate from the sim env**

```bash
conda create -n demo-policy python=3.11 -y
conda run -n demo-policy pip install -e "$WS_ROBODOJO/XPolicyLab"
conda run -n demo-policy python -c "import websockets.asyncio.server; print('modern websockets OK')"
```
Expected: the last line prints `modern websockets OK` — this fresh env has no `isaacsim-kernel` pin fighting it, so pip resolves `websockets` to 17.x on its own. If it fails, `pip install "websockets>=14" -e "$WS_ROBODOJO/XPolicyLab" --force-reinstall` in the `demo-policy` env before continuing.

- [ ] **Step 5: Run doctor with no skip flags**

```bash
cd "$WS_ROBODOJO"
conda run -n RoboDojo bash scripts/robodojo.sh doctor --policy-dir XPolicyLab/policy/demo_policy
```
Expected: clean pass, `fail=0` (the pilot's own run reported `pass=17 warn=2 fail=0`). Investigate and fix any `fail` line before proceeding — do not skip past a failing doctor check.

- [ ] **Step 6: Run the reference zero-action eval**

```bash
cd "$WS_ROBODOJO"
OMNI_KIT_ACCEPT_EULA=YES conda run -n RoboDojo bash scripts/robodojo.sh eval \
  --policy-dir XPolicyLab/policy/demo_policy \
  --task stack_bowls \
  --ckpt demo \
  --policy-env demo-policy \
  --eval-env RoboDojo \
  --eval-num 1
```
Expected: completes without error; `success_rate: 0.0` is correct for the zero-action reference policy.

- [ ] **Step 7: Verify the result artifacts**

```bash
find "$WS_ROBODOJO/eval_result/RoboDojo/stack_bowls" -name "_result.json" -o -name "episode_*.mp4"
cat "$(find "$WS_ROBODOJO/eval_result/RoboDojo/stack_bowls" -name "_result.json" | head -1)"
```
Expected: `_result.json` plus 3 camera `episode_*.mp4` files, matching the pilot's own result at `~/Gits/RoboDojo`. This confirms the render/WebSocket/result-write path works end-to-end from the new gitlinked path.

- [ ] **Step 8: Commit** (nothing new to commit — this task validates state, doesn't add files; skip if `git status` is clean)

```bash
git status --short
```
Expected: no changes (conda envs and `eval_result/` live outside git). If clean, proceed to Task 3 with no commit.

---

### Task 3: Stand up agents/robodojo-evalbot

**Files:**
- Create: `agents/robodojo-evalbot/charter.md`
- Create: `agents/robodojo-evalbot/config.yaml`
- Create: `agents/robodojo-evalbot/README.md`
- Create: `agents/robodojo-evalbot/harness/setup_policy_env.sh`
- Create: `agents/robodojo-evalbot/harness/run_eval.sh`
- Modify: `agents/README.md` — add a row to the agent table

**Interfaces:**
- Consumes: `$WS_ROBODOJO` (Task 1), the `RoboDojo`/`demo-policy` envs (Task 2) as the pattern the new scripts wrap.
- Produces: `harness/setup_policy_env.sh <ADAPTER_NAME>` (creates `<adapter>-xpl` conda env, asserts modern `websockets`) and `harness/run_eval.sh` (thin `scripts/robodojo.sh` wrapper — every later task's evals go through this, not raw `robodojo.sh` calls).

- [ ] **Step 1: Write the charter**

Create `agents/robodojo-evalbot/charter.md`:

```markdown
# robodojo-evalbot — charter

## Mission

Get existing GR00T-N1.7 / OpenDM checkpoints (from `engines/vla/Isaac-GR00T` /
`engines/vla/opendm`) running through RoboDojo's own Isaac Sim tasks via their
ready-made XPolicyLab adapters (`GR00T_N17`, `OpenDM`) — no new adapter code,
configuration only. Since neither checkpoint is trained for RoboDojo's own
ARX X5/Gemini 305/Piper X embodiments (both are OpenArm O6 checkpoints), this is
scoped as a cross-embodiment wiring/API sanity check on a handful of tasks, not a
54-task capability sweep. Owns the install/asset lifecycle, the checkpoint-mount
convention (mount, never copy), and the two environment fixes RoboDojo's pilot
found: the per-adapter `websockets` split and the non-interactive Isaac Sim EULA.

Note: `engines/vla/Isaac-GR00T_n1d7` is slated for deletion — `isaac_gr00t`
(`engines/vla/Isaac-GR00T`) is the canonical N1.7 source this agent depends on.

## Engines used (resolved via workspace.yaml keys)

- `robodojo` — `engines/bench/RoboDojo`, pinned `ee67a14`. Vendors its own Isaac Sim
  5.1 / IsaacLab fork / CuRobo via submodule — does **not** attach to `isaaclab`
  (`engines/sim/IsaacLab`). A second, independent Isaac Sim install.
- `gr00t_checkpoints` (`artifacts/checkpoints/gr00t/`) — mounted by reference into
  `XPolicyLab/policy/GR00T_N17/deploy.yml`'s `model_dir`.
- `opendm` (`engines/vla/opendm/checkpoints/`) — mounted by reference into
  `XPolicyLab/policy/OpenDM/deploy.yml`'s `model_path`.

## Owns

- `harness/setup_policy_env.sh <ADAPTER_NAME>` — creates `<adapter>-xpl`, runs that
  adapter's own `install.sh`, asserts `import websockets.asyncio.server` succeeds.
- `harness/run_eval.sh` — wraps `scripts/robodojo.sh eval`/`smoke`/`benchmark`,
  always exporting `OMNI_KIT_ACCEPT_EULA=YES` and requiring explicit
  `--policy-env`/`--eval-env`.

## Boundaries

- Never installs a policy adapter's package into the `RoboDojo` sim conda env
  (`websockets>=14` vs `==12.0` — see Notes).
- Never copies checkpoint weight files into `engines/bench/RoboDojo` — mount by
  path or symlink only.
- Does not open a leaderboard PR as a side effect of a local sweep — that decision
  is recorded separately, with its own stated reason.
- Does not touch `agents/evalbot` or any existing OpenArm evaluation path. Fully
  additive.

## Notes

- `websockets>=14` (XPolicyLab policy-server code, `client_server/ws/model_server.py`)
  and `websockets==12.0` (Isaac Sim's bundled stack, re-pinned by RoboDojo's own
  `install.sh` `pin_runtime_deps()`) cannot share one conda env. Every adapter gets
  its own env; never shared with `RoboDojo`.
- Isaac Sim's first-launch EULA prompt is interactive unless
  `OMNI_KIT_ACCEPT_EULA=YES` is in the process env — it does not persist across
  shells, so every launch script exports it itself.
- Second Isaac Sim install: budget ~30–90 min and the pilot's 39GB asset bundle
  alone, on top of `engines/sim/IsaacLab`'s own footprint.

## Handoffs

- Sweep results + `_summary.md` → recorded in a report next to the research
  report's live leaderboard snapshot (see `openspec/changes/add-robodojo-xpolicylab-eval/`).
- The leaderboard-PR go/no-go decision is out of this agent's scope — deferred to
  whoever owns that call after reading the report.
```

- [ ] **Step 2: Write config.yaml**

Create `agents/robodojo-evalbot/config.yaml`:

```yaml
# robodojo-evalbot — agent settings (paths always via workspace.yaml keys)
agent: robodojo-evalbot
purpose: evaluate existing GR00T-N1.7 / OpenDM checkpoints on RoboDojo's own benchmark via XPolicyLab

engines:
  - robodojo                    # engines/bench/RoboDojo, pinned ee67a14
  - isaac_gr00t                 # engines/vla/Isaac-GR00T (canonical N1.7 source; n1d7 is being retired)
  - opendm                      # source of the OpenDM/DM05 checkpoint (mounted, not copied)

harness: agents/robodojo-evalbot/harness
checkpoints: gr00t_checkpoints   # workspace.yaml key; also reads engines/vla/opendm/checkpoints directly

outputs:
  eval_result: engines/bench/RoboDojo/eval_result   # RoboDojo's own working tree, gitignored
  reports: var/reports

entrypoints:
  setup_env: bash agents/robodojo-evalbot/harness/setup_policy_env.sh
  run_eval: bash agents/robodojo-evalbot/harness/run_eval.sh
```

- [ ] **Step 3: Write README.md**

Create `agents/robodojo-evalbot/README.md`:

```markdown
# robodojo-evalbot — runbook

Gets an existing GR00T-N1.7 or OpenDM checkpoint through RoboDojo's Isaac Sim
benchmark via XPolicyLab's ready-made adapters. See `charter.md` for scope and
`../../openspec/changes/add-robodojo-xpolicylab-eval/` for the spec this
implements.

## Prerequisites

- `$WS_ROBODOJO` resolved (source `paths.env` from the workspace root)
- The `RoboDojo` conda env installed (`bash scripts/install.sh -i` from
  `$WS_ROBODOJO` — see Task 2 of the implementation plan)
- Assets downloaded (`bash scripts/init_assets.sh`)

## Set up a policy adapter environment

```bash
bash agents/robodojo-evalbot/harness/setup_policy_env.sh GR00T_N17
bash agents/robodojo-evalbot/harness/setup_policy_env.sh OpenDM
```

Creates `gr00t-n17-xpl` / `opendm-xpl` conda envs, running that adapter's own
`XPolicyLab/policy/<NAME>/install.sh`, then asserts the modern `websockets` API
imports — fails loudly before any eval is attempted if it doesn't.

## Run an eval

```bash
bash agents/robodojo-evalbot/harness/run_eval.sh eval \
  --policy-dir XPolicyLab/policy/GR00T_N17 --task stack_bowls --ckpt <name> \
  --policy-env gr00t-n17-xpl --eval-env RoboDojo --eval-num 1
```

Same arguments as `scripts/robodojo.sh eval`/`smoke`/`benchmark` — this wrapper
only adds `OMNI_KIT_ACCEPT_EULA=YES` and requires distinct `--policy-env`/
`--eval-env`.

## Outputs

- Per-eval `_result.json` + camera MP4s → `$WS_ROBODOJO/eval_result/RoboDojo/<task>/...`
- Sweep summary → `$WS_ROBODOJO/eval_result/RoboDojo/_summary.md`, copied into
  `var/reports/` for anything meant to be kept past the next sweep.

## GPU budget

One eval = one Isaac Sim instance + one policy server. Keep concurrent sweeps to
what fits in VRAM on this machine; use `--gpu-ids` for a balanced multi-GPU split
only if more than one GPU is available.
```

- [ ] **Step 4: Write the env-setup harness script**

Create `agents/robodojo-evalbot/harness/setup_policy_env.sh`:

```bash
#!/usr/bin/env bash
# ---------------------------------------------------------------------------
# Create a dedicated conda env for one XPolicyLab policy adapter and verify it
# has the modern websockets API the policy-server code needs.
#
# `client_server/ws/model_server.py` hard-imports `websockets.asyncio.server`,
# only present in websockets>=13 (XPolicyLab pins >=14). Isaac Sim's bundled
# stack needs websockets==12.0 (re-pinned by RoboDojo's own install.sh
# pin_runtime_deps()). These cannot share one env — this script always creates
# a fresh <adapter>-xpl env, never installs into the RoboDojo sim env.
# ---------------------------------------------------------------------------
set -euo pipefail

ADAPTER="${1:?Usage: setup_policy_env.sh <ADAPTER_NAME>  (e.g. GR00T_N17, OpenDM, demo_policy)}"
ENV_NAME="$(echo "${ADAPTER}" | tr '[:upper:]_' '[:lower:]-')-xpl"

d="$(pwd)"; while [ "${d}" != "/" ] && [ ! -f "${d}/workspace.yaml" ]; do d="$(dirname "${d}")"; done
[ -f "${d}/workspace.yaml" ] || { echo "[setup_policy_env] could not find workspace.yaml" >&2; exit 1; }
source "${d}/paths.env"

POLICY_DIR="${WS_ROBODOJO}/XPolicyLab/policy/${ADAPTER}"
[ -d "${POLICY_DIR}" ] || { echo "[setup_policy_env] no such adapter: ${POLICY_DIR}" >&2; exit 1; }

echo "[setup_policy_env] adapter=${ADAPTER} env=${ENV_NAME} policy_dir=${POLICY_DIR}"

if [ -f "${POLICY_DIR}/install.sh" ]; then
  # Adapters with their own install.sh (GR00T_N17 uses uv+.venv, not conda; OpenDM
  # honors OPENDM_CONDA_ENV). Pass our env name through where the adapter supports it.
  ( cd "${POLICY_DIR}" && OPENDM_CONDA_ENV="${ENV_NAME}" bash install.sh )
else
  conda create -n "${ENV_NAME}" python=3.11 -y
  conda run -n "${ENV_NAME}" pip install -e "${WS_ROBODOJO}/XPolicyLab"
fi

echo "[setup_policy_env] verifying modern websockets API..."
if conda run -n "${ENV_NAME}" python -c "import websockets.asyncio.server" 2>/dev/null; then
  echo "[setup_policy_env] OK: ${ENV_NAME} has websockets.asyncio.server"
elif [ -x "${POLICY_DIR}/gr00t_n17/.venv/bin/python" ] \
     && "${POLICY_DIR}/gr00t_n17/.venv/bin/python" -c "import websockets.asyncio.server" 2>/dev/null; then
  echo "[setup_policy_env] OK: ${POLICY_DIR}/gr00t_n17/.venv has websockets.asyncio.server (uv-managed)"
else
  echo "[setup_policy_env] FAIL: websockets.asyncio.server not importable — check the adapter's install output" >&2
  exit 1
fi
```

```bash
chmod +x agents/robodojo-evalbot/harness/setup_policy_env.sh
```

- [ ] **Step 5: Write the eval-wrapper harness script**

Create `agents/robodojo-evalbot/harness/run_eval.sh`:

```bash
#!/usr/bin/env bash
# ---------------------------------------------------------------------------
# Thin wrapper around $WS_ROBODOJO/scripts/robodojo.sh that:
#  1. Exports OMNI_KIT_ACCEPT_EULA=YES itself (Isaac Sim's first-launch EULA
#     prompt only persists inside the shell that ran install.sh, per the pilot).
#  2. Refuses to run if --policy-env and --eval-env are missing or identical
#     (the websockets version split means they must always be distinct envs).
# ---------------------------------------------------------------------------
set -euo pipefail

d="$(pwd)"; while [ "${d}" != "/" ] && [ ! -f "${d}/workspace.yaml" ]; do d="$(dirname "${d}")"; done
[ -f "${d}/workspace.yaml" ] || { echo "[run_eval] could not find workspace.yaml" >&2; exit 1; }
source "${d}/paths.env"

policy_env=""
eval_env=""
args=("$@")
for ((i=0; i<${#args[@]}; i++)); do
  case "${args[$i]}" in
    --policy-env) policy_env="${args[$((i+1))]:-}" ;;
    --eval-env) eval_env="${args[$((i+1))]:-}" ;;
  esac
done

if [ -z "${policy_env}" ] || [ -z "${eval_env}" ]; then
  echo "[run_eval] --policy-env and --eval-env are both required" >&2
  exit 2
fi
if [ "${policy_env}" = "${eval_env}" ]; then
  echo "[run_eval] --policy-env and --eval-env must be different (websockets version split)" >&2
  exit 2
fi

export OMNI_KIT_ACCEPT_EULA=YES
cd "${WS_ROBODOJO}"
exec conda run -n "${eval_env}" bash scripts/robodojo.sh "${args[@]}"
```

```bash
chmod +x agents/robodojo-evalbot/harness/run_eval.sh
```

- [ ] **Step 6: Register the agent in agents/README.md**

Add a row to the table in `agents/README.md`, after the `evalbot` row:

```markdown
| [`robodojo-evalbot/`](robodojo-evalbot/) | RoboDojo/XPolicyLab evaluation of existing GR00T-N1.7 / OpenDM checkpoints on RoboDojo's own benchmark | charter + harness |
```

- [ ] **Step 7: Re-run the Task 2 eval through the new wrapper to confirm it works**

```bash
cd /home/asus/Gits/IsaacLab-GR00T
bash agents/robodojo-evalbot/harness/run_eval.sh eval \
  --policy-dir XPolicyLab/policy/demo_policy \
  --task stack_bowls --ckpt demo \
  --policy-env demo-policy --eval-env RoboDojo --eval-num 1
```
Expected: same result as Task 2 Step 6/7 (`success_rate: 0.0`, `_result.json` + 3 MP4s) — this confirms the harness itself works before Task 4 builds on it.

- [ ] **Step 8: Commit**

```bash
git add agents/robodojo-evalbot agents/README.md
git commit -m "$(cat <<'EOF'
feat: add agents/robodojo-evalbot

Charter, config, README, and harness scripts (setup_policy_env.sh, run_eval.sh)
that wrap RoboDojo's scripts/robodojo.sh with the two environment fixes the
pilot found: a dedicated conda env per policy adapter, and OMNI_KIT_ACCEPT_EULA
exported by the wrapper itself.

Co-Authored-By: Claude Sonnet 5 <noreply@anthropic.com>
EOF
)"
```

---

### Task 4: Wire and smoke-eval a GR00T-N1.7 checkpoint

No download here — the checkpoint already exists locally under `artifacts/checkpoints/gr00t/` (trained for OpenArm O6, not for RoboDojo's ARX X5). This task only points XPolicyLab's adapter at it by reference and confirms the load/inference/round-trip path works — see the plan's top-level Scope note for why a low score on RoboDojo's own tasks is expected and fine here.

**Files:**
- Modify: `$WS_ROBODOJO/XPolicyLab/policy/GR00T_N17/deploy.yml` (set `model_dir`, not tracked by this repo's git — it lives inside the `engines/bench/RoboDojo` gitlink's own working tree, so this edit is local-only unless RoboDojo's own repo is meant to receive it; do not commit inside the gitlink)

**Interfaces:**
- Consumes: `agents/robodojo-evalbot/harness/setup_policy_env.sh` and `run_eval.sh` (Task 3).
- Produces: a working `gr00t-n17-xpl` env and one smoke-eval `_result.json` — Task 5's bounded confirmation depends on both.

- [ ] **Step 1: Pick an existing local checkpoint (no download) and note the embodiment mismatch**

```bash
cat "$WS_ROBODOJO/env_cfg/robot/dual_x5.yml"
ls /home/asus/Gits/IsaacLab-GR00T/artifacts/checkpoints/gr00t/
```
RoboDojo's ARX X5 embodiment is a 14-D dual-arm joint action space (`left_arm[0:7]`, `right_arm[7:14]`, parallel gripper, no dexterous hand) — structurally different from every checkpoint in `artifacts/checkpoints/gr00t/`, all of which are trained for OpenArm O6 (26-D, dexterous hands). There is no "best match" to look for; pick any existing, already-converged checkpoint (e.g. `N1_7_fft_0615_150k_lr1e4_absolute_no_tune_visual`) — this task validates that the adapter loads it and runs inference end-to-end, not that it performs well on a task it was never built for. Record which checkpoint was chosen (and that the choice was arbitrary, for this reason) in the Task 7 report.

- [ ] **Step 2: Point deploy.yml at the checkpoint by reference**

```bash
CKPT_NAME="<chosen-checkpoint-dir-name>"   # e.g. N1_7_fft_0615_150k_lr1e4_absolute_no_tune_visual
CKPT_PATH="/home/asus/Gits/IsaacLab-GR00T/artifacts/checkpoints/gr00t/${CKPT_NAME}"
[ -d "${CKPT_PATH}" ] || { echo "no such checkpoint: ${CKPT_PATH}"; exit 1; }
```

Edit `$WS_ROBODOJO/XPolicyLab/policy/GR00T_N17/deploy.yml`, changing:
```yaml
model_dir: null
```
to:
```yaml
model_dir: /home/asus/Gits/IsaacLab-GR00T/artifacts/checkpoints/gr00t/<CKPT_NAME>
```
(`model_dir` is one of `checkpoint_resolver.py`'s `DEFAULT_EXPLICIT_KEYS` — highest-priority resolution, no copy.)

- [ ] **Step 3: Verify the checkpoint resolves without copying anything**

```bash
conda run -n RoboDojo python3 - <<'PY'
import sys
sys.path.insert(0, "/home/asus/Gits/IsaacLab-GR00T/engines/bench/RoboDojo")
from XPolicyLab.utils.checkpoint_resolver import resolve_checkpoint_root
import yaml
cfg = yaml.safe_load(open("/home/asus/Gits/IsaacLab-GR00T/engines/bench/RoboDojo/XPolicyLab/policy/GR00T_N17/deploy.yml"))
print(resolve_checkpoint_root(cfg, "/home/asus/Gits/IsaacLab-GR00T/engines/bench/RoboDojo/XPolicyLab/policy/GR00T_N17/checkpoints"))
PY
find /home/asus/Gits/IsaacLab-GR00T/engines/bench/RoboDojo -path "*GR00T_N17/checkpoints*" -not -name checkpoints
```
Expected: first command prints the checkpoint path under `artifacts/checkpoints/gr00t/`; second command finds nothing (no copy exists under the RoboDojo tree).

- [ ] **Step 4: Set up the GR00T_N17 adapter environment**

```bash
cd /home/asus/Gits/IsaacLab-GR00T
bash agents/robodojo-evalbot/harness/setup_policy_env.sh GR00T_N17
```
Expected: follows `XPolicyLab/policy/GR00T_N17/install.sh` (its own `uv venv` at `gr00t_n17/.venv`, not a conda env — the wrapper's fallback check handles this); ends with `OK: .../gr00t_n17/.venv has websockets.asyncio.server (uv-managed)`. If `CUDA_HOME is unset` errors appear, run `cd $WS_ROBODOJO/XPolicyLab/policy/GR00T_N17/gr00t_n17 && uv run bash scripts/deployment/dgpu/install_deps.sh` per `INSTALLATION.md` §2.

- [ ] **Step 5: Smoke-eval one task**

```bash
cd /home/asus/Gits/IsaacLab-GR00T
bash agents/robodojo-evalbot/harness/run_eval.sh eval \
  --policy-dir XPolicyLab/policy/GR00T_N17 \
  --task stack_bowls \
  --ckpt "${CKPT_NAME}" \
  --policy-env uv \
  --eval-env RoboDojo \
  --eval-num 1
```
Expected: runs to completion, writes `_result.json` under `$WS_ROBODOJO/eval_result/RoboDojo/stack_bowls/...`; a low or zero score is expected and fine (cross-embodiment, see Step 1) — the thing being checked here is that it runs to completion without crashing. A crash means a wiring bug — debug before Task 5, not after.

- [ ] **Step 6: Verify no adapter file besides deploy.yml was modified**

```bash
git -C /home/asus/Gits/IsaacLab-GR00T/engines/bench/RoboDojo/XPolicyLab status --short policy/GR00T_N17
```
Expected: only `deploy.yml` shows as modified (plus the untracked `gr00t_n17/.venv`, if the XPolicyLab submodule's own `.gitignore` doesn't already exclude it).

---

### Task 5: Confirm 2–3 more tasks for GR00T-N1.7 (no full sweep)

Per project decision, the full 54-task benchmark sweep from the original spec is
descoped: since Task 4 already established this is a cross-embodiment wiring
check (not a capability measurement), sweeping all 54 tasks would only produce
54 confirmations of the same expected mismatch. Instead, run 2–3 more tasks
spanning different capability dimensions, to confirm the adapter/eval path is
robust across task types (not just `stack_bowls`) — then stop and rely on
RoboDojo's own published leaderboard numbers for everything else.

**Files:** none created — produces a handful of `_result.json` files under `$WS_ROBODOJO/eval_result/RoboDojo/`; Step 3 copies a short summary into this repo.

**Interfaces:**
- Consumes: the wired `gr00t-n17-xpl`/`uv` env and checkpoint from Task 4.
- Produces: `var/reports/robodojo_gr00t_n17_<date>.md` — Task 7's report cites this file.

- [ ] **Step 1: List available dimensions and pick 2–3 tasks outside `stack_bowls`'s dimension**

```bash
cd /home/asus/Gits/IsaacLab-GR00T
bash agents/robodojo-evalbot/harness/run_eval.sh dimensions
```
Expected: prints the 5 capability dimensions and their task lists. Pick one task from 2–3 different dimensions (not `stack_bowls`'s own dimension again) so the confirmation isn't just re-testing the same task type Task 4 already covered.

- [ ] **Step 2: Run each chosen task once**

```bash
cd /home/asus/Gits/IsaacLab-GR00T
for TASK in <task_a> <task_b> <task_c>; do
  bash agents/robodojo-evalbot/harness/run_eval.sh eval \
    --policy-dir XPolicyLab/policy/GR00T_N17 \
    --task "${TASK}" --ckpt "${CKPT_NAME}" \
    --policy-env uv --eval-env RoboDojo --eval-num 1
done
```
Expected: each task runs to completion and writes its own `_result.json` — again, a low/zero score is expected; a crash on a specific task type is the actual thing being screened for here.

- [ ] **Step 3: Summarize just these runs**

```bash
cd /home/asus/Gits/IsaacLab-GR00T
bash agents/robodojo-evalbot/harness/run_eval.sh summarize
```
Expected: writes `$WS_ROBODOJO/eval_result/RoboDojo/_summary.md`, covering the tasks run so far (Task 4's `stack_bowls` plus this task's 2–3 additions).

- [ ] **Step 4: Save the summary into this repo**

```bash
mkdir -p /home/asus/Gits/IsaacLab-GR00T/var/reports
cp "$WS_ROBODOJO/eval_result/RoboDojo/_summary.md" \
   "/home/asus/Gits/IsaacLab-GR00T/var/reports/robodojo_gr00t_n17_$(date +%Y%m%d).md"
```
Expected: the summary now exists inside this repo's `var/reports/`, not left only in RoboDojo's ephemeral `eval_result/` working tree (per the leaderboard-submission spec's requirement).

---

### Task 6: Wire, smoke-eval, and confirm 2–3 tasks for the OpenDM/DM05 checkpoint

Repeats Task 4–5's steps for `policy/OpenDM` against the existing `DM05` checkpoint already in this repo at `engines/vla/opendm/checkpoints/DM05` (no download — this is the same weights `agents/dm05-trainbot` already uses) — the same model family as the live RoboDojo leaderboard #1. Same scope note as Tasks 4–5: `DM05` is not trained for RoboDojo's ARX X5 embodiment either, so this is the same cross-embodiment wiring check, bounded to a handful of tasks, not a full sweep.

**Files:**
- Modify: `$WS_ROBODOJO/XPolicyLab/policy/OpenDM/deploy.yml` (set `model_path`; local-only, not committed, same as Task 4)

**Interfaces:**
- Consumes: `agents/robodojo-evalbot/harness/*` (Task 3).
- Produces: `var/reports/robodojo_opendm_<date>.md`.

- [ ] **Step 1: Point deploy.yml at the DM05 checkpoint by reference**

Edit `$WS_ROBODOJO/XPolicyLab/policy/OpenDM/deploy.yml`, changing:
```yaml
model_path: null
```
to:
```yaml
model_path: /home/asus/Gits/IsaacLab-GR00T/engines/vla/opendm/checkpoints/DM05
```
(`model_path` is one of `checkpoint_resolver.py`'s `DEFAULT_EXPLICIT_KEYS`.) Also check whether `norm_stats_path` needs pointing at `engines/vla/opendm/checkpoints/DM05/norm_stats.json` — read `XPolicyLab/policy/OpenDM/model.py` for how it's consumed before assuming a default works.

- [ ] **Step 2: Set up the OpenDM adapter environment**

```bash
cd /home/asus/Gits/IsaacLab-GR00T
bash agents/robodojo-evalbot/harness/setup_policy_env.sh OpenDM
```
Expected: creates conda env `opendm-xpl` (via `OPENDM_CONDA_ENV` passed through by the wrapper), installs `torch==2.11.0`/`torchvision==0.26.0` (cu128), `-e opendm`, `-e XPolicyLab`; ends with `OK: opendm-xpl has websockets.asyncio.server`.

- [ ] **Step 3: Smoke-eval one task**

```bash
cd /home/asus/Gits/IsaacLab-GR00T
bash agents/robodojo-evalbot/harness/run_eval.sh eval \
  --policy-dir XPolicyLab/policy/OpenDM \
  --task stack_bowls --ckpt DM05 \
  --policy-env opendm-xpl --eval-env RoboDojo --eval-num 1
```
Expected: runs to completion, writes `_result.json`; a low, non-crashing score is expected (DM05 was not trained on RoboDojo's data — same caveat as Task 4).

- [ ] **Step 4: Verify no adapter file besides deploy.yml was modified**

```bash
git -C /home/asus/Gits/IsaacLab-GR00T/engines/bench/RoboDojo/XPolicyLab status --short policy/OpenDM
```

- [ ] **Step 5: Run 2–3 more tasks across different dimensions (same set chosen in Task 5 Step 1, for a like-for-like comparison)**

```bash
cd /home/asus/Gits/IsaacLab-GR00T
for TASK in <task_a> <task_b> <task_c>; do
  bash agents/robodojo-evalbot/harness/run_eval.sh eval \
    --policy-dir XPolicyLab/policy/OpenDM --task "${TASK}" --ckpt DM05 \
    --policy-env opendm-xpl --eval-env RoboDojo --eval-num 1
done
```
Expected: same as Task 5 Step 2 — each task completes without crashing; low/zero scores are expected and not the point being checked.

- [ ] **Step 6: Summarize and save**

```bash
cd /home/asus/Gits/IsaacLab-GR00T
bash agents/robodojo-evalbot/harness/run_eval.sh summarize
mkdir -p var/reports
cp "$WS_ROBODOJO/eval_result/RoboDojo/_summary.md" \
   "var/reports/robodojo_opendm_$(date +%Y%m%d).md"
```

---

### Task 7: Report and decide

**Files:**
- Create: `var/reports/robodojo_xpolicylab_writeup_<date>.md`

**Interfaces:**
- Consumes: `var/reports/robodojo_gr00t_n17_*.md` and `var/reports/robodojo_opendm_*.md` (Tasks 5–6), the research report's live leaderboard snapshot (referenced in `design.md`'s Context).

- [ ] **Step 1: Write the comparison report**

Create `var/reports/robodojo_xpolicylab_writeup_<date>.md` containing:
- Both checkpoints' summarized scores from the bounded confirmation runs (Task 5/6's `_summary.md` copies — a handful of tasks, not all 54), next to the research report's live leaderboard top-10 snapshot.
- An explicit statement that both checkpoints are cross-embodiment (OpenArm O6, not ARX X5/Gemini 305/Piper X) and neither was co-trained on RoboDojo's own data, so the recorded scores reflect a wiring/API confirmation, not a capability measurement — a low score is not a verdict on either training pipeline (required by the `robodojo-leaderboard-submission` spec's "Reported scores state their training-distribution caveat" requirement).
- Which GR00T-N1.7 checkpoint was chosen in Task 4 Step 1 (and that the choice was arbitrary, per that step's note).

- [ ] **Step 2: Record the leaderboard-PR decision explicitly**

Add a final section to the same report stating, per design.md's open "why" question: whether a co-training run on RoboDojo's own downloadable data, and/or an eventual official leaderboard PR, are worth pursuing next — or that this proposal's scope ends here ("wired and producing real, if cross-embodiment, numbers", not "on the leaderboard"). This must be a written decision, not left implied by the confirmation runs having completed (required by the "official leaderboard PR decision is explicit" spec requirement).

- [ ] **Step 3: Commit the reports**

```bash
cd /home/asus/Gits/IsaacLab-GR00T
git add var/reports/
git commit -m "$(cat <<'EOF'
docs: record RoboDojo/XPolicyLab GR00T-N1.7 and OpenDM sweep results

Both checkpoints' scores next to the live leaderboard snapshot, with the
training-distribution caveat stated explicitly, and the leaderboard-PR
go/no-go recorded separately per design.md's open question.

Co-Authored-By: Claude Sonnet 5 <noreply@anthropic.com>
EOF
)"
```

---

## Relationship to fine-tuning on our own tasks (out of scope for this plan)

This plan answers one question only: **does an existing GR00T-N1.7 / OpenDM checkpoint load and run through XPolicyLab's ready-made adapters and RoboDojo's sim, end to end?** It deliberately does not answer the question that actually matters for adopting a leaderboard model into production: *would this checkpoint family (or its architecture) help our own OpenArm O6 tasks if fine-tuned on our own data?*

That question already has a home in this repo and should **not** be folded into `agents/robodojo-evalbot`:

- **Task definitions, embodiment, and closed-loop eval** for OpenArm O6 (e.g. pour-water) already live in `engines/sim/IsaacLab` (`isaaclab` workspace key) and `agents/evalbot`. RoboDojo cannot host these as-is — it vendors its own IsaacLab fork with its own fixed task/scene/robot inventory (ARX X5 / Gemini 305 / Piper X only); porting an OpenArm O6 task like pour-water into RoboDojo's framework would mean authoring new scene/robot/reward configs inside RoboDojo's own `env_cfg`/`task/` layout — a much larger effort than this plan's adapter-wiring scope, and the "external leaderboard comparability" this proposal is chasing only applies to RoboDojo's own supported embodiments in the first place. **Do not port our tasks into RoboDojo.**
- **Fine-tuning a leaderboard-derived model on our own data** already has precedent: `agents/dm05-trainbot` fine-tunes OpenDM/DM0.5 (the same `engines/vla/opendm` + `DM05` checkpoint this plan mounts read-only into XPolicyLab) via LoRA on OpenArm O6 pour-water data, and compares it against the GR00T-N1.7 baseline through `agents/evalbot`'s closed-loop IsaacLab eval — see its recent commits (`feat: closed-loop pour-water eval, GR00T N1.7 interim baseline vs LoRA r32`, `feat: DM0.5 vs GR00T N1.7 pour-water gate + comparison`). If the goal is "confirm 1–2 RoboDojo tasks work, then fine-tune on our own task and evaluate whether it's better," that loop is `dm05-trainbot` + `evalbot`, already running, not a new capability this plan needs to add.
- **This plan's actual contribution to that goal** is narrower and earlier in the pipeline: it confirms the adapter/checkpoint-loading contract works at all (Tasks 1–4) and gives one arm's-length, honestly-caveated external data point (Tasks 5–7) — evidence for *whether it's worth investing further in the OpenDM/DM0.5 family at all*, not a replacement for the fine-tune-and-evaluate loop itself.

If, after this plan, the decision is "yes, pursue co-training on RoboDojo's own downloadable data specifically" (Task 7 Step 2's open question), that would be a new, separate proposal — RoboDojo's own data is a different asset from our OpenArm O6 pour-water data, and co-training for RoboDojo's ARX X5 embodiment is a different exercise from fine-tuning for our own OpenArm O6 tasks.

---

## Self-Review Notes

- **Spec coverage:** All four `robodojo-xpolicylab-integration` requirements (gitlink+workspace key, per-adapter env, EULA export, checkpoint-by-reference) are covered by Task 1 and Task 3's harness scripts, exercised in Tasks 4/6. All four `robodojo-leaderboard-submission` requirements (no new adapter code, sweep+summary, training-distribution caveat, explicit PR decision) are covered by Tasks 4–7 — "sweep" here means the descoped 2–3-task confirmation per the user's 2026-09-15 review, not the spec's original full 54-task sweep; the spec's own bounded-first-pass requirement is satisfied by that same confirmation.
- **Two Isaac Sim installs:** Task 2 explicitly calls out that this is a second, independent install from `engines/sim/IsaacLab` — no attempt is made to reuse or merge them; this is an accepted cost, not something this plan tries to eliminate.
- **Checkpoint choice is left open on purpose:** Task 4 Step 1 no longer looks for an action-space "match" (there is none — every local checkpoint is OpenArm O6, RoboDojo is ARX X5/Gemini/Piper) and instead picks an arbitrary existing checkpoint, per the user's 2026-09-15 clarification that this is a wiring check, not a capability measurement.
- **`isaac_gr00t_n1d7` retirement:** every reference to the GR00T-N1.7 checkpoint's source engine now points at `isaac_gr00t` (`engines/vla/Isaac-GR00T`), not `isaac_gr00t_n1d7`, per the user's note that the latter will be deleted. Checkpoint files themselves are unaffected (they live under `artifacts/checkpoints/gr00t/`, resolved via the separate `gr00t_checkpoints` workspace key either way).
