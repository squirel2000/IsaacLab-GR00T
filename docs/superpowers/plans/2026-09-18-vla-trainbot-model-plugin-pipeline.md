# vla-trainbot Model-Plugin Pipeline Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Restructure `agents/vla-trainbot` from a GR00T-only pipeline into a shared orchestration core plus per-model plugins (`gr00t_n17`, `dm05`), retire `agents/dm05-trainbot` into the `dm05` plugin, and prove the restructuring didn't break anything with one live GR00T-N1.7 run and one live DM0.5 run on the pour-water dataset.

**Architecture:** `core/` keeps the existing `Stage` state machine, GPU selection, Pegasus transport, and reporting — generalized to call a `TrainingPlugin` interface instead of hardcoded GR00T logic. `models/gr00t_n17/plugin.py` and `models/dm05/plugin.py` each implement that interface, migrating (GR00T) or newly wrapping (DM0.5) today's launch/parse/package logic. The pipeline now assumes it runs **directly on asus-4090** (confirmed this session — the old Windows-laptop relay is gone), which removes the `DEPLOYING` stage entirely (download lands the checkpoint locally already) and replaces Wi-Fi-switching with a Pegasus-tunnel preflight check (`oa-proxy`'s SOCKS5 listener, per `agents/dm05-trainbot/README.md`).

**Tech Stack:** Python 3 (stdlib + `pyyaml`, `requests`, `pyarrow`), bash (Pegasus-side wrapper scripts), `unittest` (matches this codebase's existing test style — plain `sys.path` inserts, no pytest).

**Spec:** [docs/superpowers/specs/2026-09-18-vla-trainbot-model-plugin-pipeline-design.md](../specs/2026-09-18-vla-trainbot-model-plugin-pipeline-design.md)

## Global Constraints

- **No git commit runs automatically.** This repo's owner reviews and commits by hand (a standing rule, reconfirmed multiple times this session). Every task below ends with a "stage, don't commit" step, not a `git commit` step — the exact commit message is given for the human to run.
- **Never touch `agents/rldx-trainbot/`.** Different, stricter licence; explicitly out of scope.
- **The Gemma licence boundary is non-negotiable:** DM0.5-derived checkpoints must always resolve to `artifacts/checkpoints/dm05/`, never `artifacts/checkpoints/gr00t/`. This lives in the `dm05` plugin's own config (`checkpoint_output_dir`), never in shared `core/` logic.
- **"GR00T baselines are never modified" carries forward** from `dm05-trainbot`'s charter — nothing in this plan edits an existing GR00T checkpoint or its metadata; only new runs are added.
- **Pegasus has no SSH.** Every remote operation goes through `agents/tools/common/pegasus.py`'s Jupyter HTTP/WebSocket transport, reached via the `oa-proxy` SOCKS5 tunnel (`127.0.0.1:1080`) that must already be running on asus-4090 before any pipeline stage that touches Pegasus.
- **Every long-running remote operation must be detached (`setsid`+`nohup`) and resumable/re-attachable**, matching the existing `training_monitor.py`/`eval_runner.py` pattern — never a synchronous call that dies with a dropped connection.
- **Do not delete `agents/vla-trainbot`'s or `agents/dm05-trainbot`'s current working code before both validation runs (Task 6 Step 8, Task 11) pass**, with two deliberate exceptions: (1) Task 5 deletes `harness/stages/deployer.py`/`tests/test_deployer.py` outright as part of removing the `DEPLOYING` stage itself (a core, deliberate architecture change — the spec's Decision 3 — not opportunistic cleanup), because its SSH/SFTP mechanics are fully replaced within that same task by `downloader.py`'s new tested local-extract logic; (2) Task 9 uses `git mv` to relocate `agents/dm05-trainbot/harness/{launch_lora.sh,convert_lerobot_to_jsonl.py,configs/openarm_o6_dataset.py}` into `agents/vla-trainbot/models/dm05/` — this is the spec's own explicit Decision 2/Migration-Plan-step-3 design (not opportunistic deletion), git history is preserved (a `mv`, not a delete-and-recreate), and the migration is proven within that same task by its own unit tests (mirroring Task 5's precedent) before Task 11's live validation ever runs. `agents/dm05-trainbot`'s standalone manual workflow (already unautomated, hand-invoked per its own charter) is expected to stop working from Task 9 onward — that is the intended one-way migration this whole plan exists to make, not a regression. Beyond these two exceptions, Task 12 is the only task authorized to remove superseded files (chiefly the now-emptied `agents/dm05-trainbot/` directory itself, plus small vestigial bits like the `net_util`/`shlex` imports Task 2's own review parked for it).
- **Checkpoint packaging always excludes resume-only heavy files** (GR00T: `optimizer.pt`, duplicate `model-*.safetensors`, `rng_state.pth`, `scheduler.pt`; DM0.5's LoRA adapter has no such files by nature, but its own packaging must not assume GR00T's exclusion list applies).

---

### Task 1: Plugin protocol + config schema foundation

**Files:**
- Create: `agents/vla-trainbot/harness/core/training_plugin.py`
- Modify: `agents/vla-trainbot/harness/core/pipeline_config.py` (replace profile-only resolution with model-plugin resolution)
- Modify: `agents/vla-trainbot/harness/config/config.example.yaml` (restructure `profiles:` → `models:`, drop `asus4090:`/`wifi:` sections)
- Test: `agents/vla-trainbot/tests/test_training_plugin.py`
- Test: `agents/vla-trainbot/tests/test_pipeline_config.py` (extend existing file)

**Interfaces:**
- Produces: `class TrainingPlugin` (ABC) with methods `prepare_dataset`, `build_train_command`, `parse_progress_line`, `resolve_best_checkpoint`, `package_checkpoint`, `eval_client_config`, plus the class attributes `name: str` and `checkpoint_output_dir: str`. Produces `load_plugin(model_name: str) -> TrainingPlugin` (imports `models/<model_name>/plugin.py`, instantiates its `Plugin` class). Produces `resolve_model(config: dict, cli_model: str | None) -> tuple[str, dict]` (replaces `resolve_profile`, same precedence: CLI flag > `config['active_model']` > `DEFAULT_MODEL`).
- Consumes (later tasks): Task 3/10 implement `models/gr00t_n17/plugin.py` / `models/dm05/plugin.py`'s `Plugin` classes against this exact interface.

- [ ] **Step 1: Write the failing tests for the plugin protocol**

```python
# agents/vla-trainbot/tests/test_training_plugin.py
"""Unit tests for the TrainingPlugin protocol and the plugin loader."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "harness" / "core"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "harness"))

import training_plugin as tp


class FakePlugin(tp.TrainingPlugin):
    name = "fake_model"
    checkpoint_output_dir = "artifacts/checkpoints/fake/"

    def prepare_dataset(self, dataset_key, cfg):
        return Path("/tmp/fake-dataset")

    def build_train_command(self, cfg, dataset_path):
        return "echo fake-train"

    def parse_progress_line(self, line):
        return None

    def resolve_best_checkpoint(self, run_dir):
        return run_dir

    def package_checkpoint(self, checkpoint_dir, dest_tar):
        pass

    def eval_client_config(self):
        return Path("fake_eval.json")


class TrainingPluginProtocolTests(unittest.TestCase):
    def test_concrete_subclass_instantiates(self):
        plugin = FakePlugin()
        self.assertEqual(plugin.name, "fake_model")
        self.assertEqual(plugin.build_train_command({}, Path("/tmp")), "echo fake-train")

    def test_abstract_class_cannot_be_instantiated(self):
        with self.assertRaises(TypeError):
            tp.TrainingPlugin()

    def test_incomplete_subclass_cannot_be_instantiated(self):
        class Incomplete(tp.TrainingPlugin):
            name = "incomplete"
            checkpoint_output_dir = "x/"
            # missing every abstract method

        with self.assertRaises(TypeError):
            Incomplete()


class LoadPluginTests(unittest.TestCase):
    def test_load_plugin_unknown_name_raises(self):
        with self.assertRaises(SystemExit):
            tp.load_plugin("no_such_model")
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `cd /home/asus/Gits/IsaacLab-GR00T && python3 -m unittest agents.vla-trainbot.tests.test_training_plugin -v` — this import path has a hyphen, so instead run it directly:
```bash
cd /home/asus/Gits/IsaacLab-GR00T/agents/vla-trainbot && python3 -m unittest tests.test_training_plugin -v
```
Expected: FAIL with `ModuleNotFoundError: No module named 'training_plugin'`.

- [ ] **Step 3: Write `training_plugin.py`**

```python
# agents/vla-trainbot/harness/core/training_plugin.py
"""Interface every model-family plugin implements. `core/` only ever calls through this —
it holds no per-model knowledge (checkpoint shape, launch command, log format).

    models/gr00t_n17/plugin.py   -> class Plugin(TrainingPlugin): ...
    models/dm05/plugin.py        -> class Plugin(TrainingPlugin): ...

`core.pipeline_config.resolve_model` picks the active model name; `load_plugin` imports
and instantiates that model's `Plugin` class.
"""
from __future__ import annotations

import importlib
import sys
from abc import ABC, abstractmethod
from pathlib import Path

MODELS_DIR = Path(__file__).resolve().parent.parent.parent / "models"


class TrainingPlugin(ABC):
    """One implementation per model family. See each abstract method's docstring for
    exactly what `core/` expects back."""

    name: str
    checkpoint_output_dir: str    # workspace-relative; e.g. "artifacts/checkpoints/dm05/"

    @abstractmethod
    def prepare_dataset(self, dataset_key: str, cfg: dict) -> Path:
        """Convert/stage the named dataset (see core/datasets.yaml) into this model's own
        training format. Idempotent: a dataset already prepared for this plugin is
        detected and skipped, not re-converted. Returns the local or Pegasus-relative
        path the training command should read from."""

    @abstractmethod
    def build_train_command(self, cfg: dict, dataset_path: Path) -> str:
        """Return the single shell command line to launch training on Pegasus, detached
        by the caller (this method does not add `nohup`/`setsid` itself — the shared
        wrapper-script generator in Task 4/10 does that once, for every model)."""

    @abstractmethod
    def parse_progress_line(self, line: str) -> dict | None:
        """Parse one training-log line into a dict with any of
        {step, total, loss, lr, grad_norm, eval_loss}, or None if the line carries no
        progress signal. May always return None if this model's log format doesn't
        support step-level parsing (documented per-plugin; the pipeline degrades to
        coarse running/done status when this is the case)."""

    @abstractmethod
    def resolve_best_checkpoint(self, run_dir: Path) -> Path:
        """Given the finished run's remote output directory, return the path to the
        checkpoint that should be packaged."""

    @abstractmethod
    def package_checkpoint(self, checkpoint_dir: Path, dest_tar: Path) -> None:
        """Build the remote zip/tar command(s) for the inference-ready subset of
        `checkpoint_dir`, writing to `dest_tar`. Implementations return nothing; the
        actual zipping happens inside the generated wrapper script (this method's real
        job, in each concrete plugin, is to build that zip command string and stash it
        on `self` or return it via a documented side channel — see each plugin's own
        Task for its exact mechanism, since GR00T's existing shape already does this via
        `build_finetune_cfg`'s `zip_cmd` key)."""

    @abstractmethod
    def eval_client_config(self) -> Path:
        """Path (repo-relative) to the existing evalbot per-model JSON config —
        e.g. `agents/evalbot/harness/configs/gr00t_n17_openarm_o6.json`."""


def load_plugin(model_name: str) -> TrainingPlugin:
    """Import `models/<model_name>/plugin.py` and instantiate its `Plugin` class."""
    plugin_dir = MODELS_DIR / model_name
    if not (plugin_dir / "plugin.py").is_file():
        raise SystemExit(
            f"no plugin for model '{model_name}' (expected {plugin_dir / 'plugin.py'}).\n"
            f"  available: {', '.join(sorted(p.name for p in MODELS_DIR.iterdir() if p.is_dir()))}"
        )
    sys.path.insert(0, str(plugin_dir))
    mod = importlib.import_module("plugin")
    importlib.reload(mod)  # a prior model's `plugin` module may already be cached
    return mod.Plugin()
```

- [ ] **Step 4: Run the tests to verify they pass**

```bash
cd /home/asus/Gits/IsaacLab-GR00T/agents/vla-trainbot && python3 -m unittest tests.test_training_plugin -v
```
Expected: 3/3 PASS.

- [ ] **Step 5: Replace `resolve_profile` with `resolve_model` in `pipeline_config.py`**

Modify `agents/vla-trainbot/harness/core/pipeline_config.py:20` (the `DEFAULT_PROFILE` constant) and `:68-80` (the `resolve_profile` function):

```python
DEFAULT_MODEL = "gr00t_n17"
```

Replace the whole `resolve_profile` function (lines 68-80) with:

```python
def resolve_model(config: dict, cli_model: str | None = None) -> tuple[str, dict]:
    """Pick the active model: CLI flag > config['active_model'] > 'gr00t_n17'.

    Returns ``(name, model_config_dict)`` and fails loudly if the name has no entry
    under config['models'].
    """
    models = config.get("models") or {}
    name = cli_model or config.get("active_model") or DEFAULT_MODEL
    if name not in models:
        raise SystemExit(
            f"model '{name}' not in config.models "
            f"(have: {', '.join(sorted(models)) or 'none'})"
        )
    return name, models[name]
```

Leave `build_train_cmd` (lines 83-102) in place for now — Task 3 moves its logic into the
`gr00t_n17` plugin and this function is deleted from `pipeline_config.py` at the end of
that task, not this one (keeps this task's diff reviewable on its own).

- [ ] **Step 6: Update `test_pipeline_config.py`'s `resolve_profile` tests to `resolve_model`**

Find the existing tests exercising `pc.resolve_profile` (search the file for `resolve_profile`) and rename every call to `pc.resolve_model`, and every `config["profiles"]`/`config["active_profile"]` fixture key to `config["models"]`/`config["active_model"]`. Keep the test bodies' assertions otherwise identical — only the names change, since the precedence logic is unchanged.

- [ ] **Step 7: Restructure `config.example.yaml`**

Replace `agents/vla-trainbot/harness/config/config.example.yaml`'s `active_profile:`/`profiles:` block (lines 13-43) with:

```yaml
active_model: gr00t_n17

models:
  gr00t_n17:
    train_cwd: /data/VLA/<you>/IsaacLab-GR00T/Isaac-GR00T_n1d7
    env_activate: 'true'                 # n1d7 uses uv, no conda activation needed
    import_check: 'uv run python -c "import gr00t"'
    dataset_path: /data/VLA/datasets/OpenArm_CanSorting_MultiTask_dataset_O6_0403
    output_dir: /data/VLA/<you>/IsaacLab-GR00T/artifacts/checkpoints/gr00t/<run_name>
    max_steps: 300000
    train_cmd_template: >
      MODE=right_only NUM_GPUS=1 USE_WANDB=1 CUDA_VISIBLE_DEVICES={gpu}
      DATASET_PATH={dataset_path} OUTPUT_DIR={output_dir}
      MAX_STEPS={max_steps} SAVE_STEPS=5000 LEARNING_RATE=1e-4 DATALOADER_NUM_WORKERS=4
      EVAL_STRATEGY=steps EVAL_STEPS=5000 EVAL_SPLIT=0.1 EVAL_MAX_SHARDS=8
      bash examples/Openarm_LinkerHandO6/finetune_openarm_o6.sh

  dm05:
    opendm_repo: /data/VLA/tingying/opendm
    dataset_name: openarm_o6_pourwater
    jsonl_dir: /data/VLA/tingying/datasets/pourwater/jsonl/
    image_dir: /data/VLA/tingying/datasets/pourwater/
    opendm_data_path: /data/VLA/tingying/dm05_dataset_configs
    output_dir: /data/VLA/tingying/dm05_runs/<run_name>
    num_steps: 30000
    save_steps: 5000
    nproc_per_node: 1
    use_lora: 1
```

Delete `config.example.yaml`'s `asus4090:` section (lines 58-63) and `wifi:` section
(lines 65-69) entirely — both are dead once `DEPLOYING` is removed (Task 6) and the
pipeline runs directly on asus-4090 with no Wi-Fi switching. Add a one-line comment where
`wifi:` used to be:
```yaml
# No Wi-Fi/deploy config here anymore — the orchestrator runs directly on asus-4090.
# Before running the pipeline, start the Pegasus tunnel: `~/bin/oa-proxy` (opens a
# SOCKS5 listener on 127.0.0.1:1080) — see agents/vla-trainbot/README.md.
```

Update `config.example.yaml`'s `eval:` section's `backend_config:` default (was
`agents/evalbot/harness/configs/gr00t_n17_openarm_o6.json`) to note it's now resolved
per-model via the plugin's `eval_client_config()` instead of a fixed config default —
remove the `backend_config:` key from this file's `eval:` block entirely (Task 7 wires
this through the plugin instead).

- [ ] **Step 8: Update `pipeline_runner.py`'s `bootstrap` to use `resolve_model`**

Modify `agents/vla-trainbot/harness/core/pipeline_runner.py:167` (`profile_name, _ = pc.resolve_profile(config, profile)`) to:
```python
    model_name, _ = pc.resolve_model(config, profile)
    return config, PipelineState.load(), model_name
```
(The parameter is still named `profile` here since Step 9 below renames the CLI flag; do not rename the local variable name `profile` in `bootstrap`'s signature yet — that is Task 6's job, to keep this diff small and reviewable.)

- [ ] **Step 9: Stage the changes (do not commit)**

```bash
cd /home/asus/Gits/IsaacLab-GR00T
git add agents/vla-trainbot/harness/core/training_plugin.py \
        agents/vla-trainbot/harness/core/pipeline_config.py \
        agents/vla-trainbot/harness/core/pipeline_runner.py \
        agents/vla-trainbot/harness/config/config.example.yaml \
        agents/vla-trainbot/tests/test_training_plugin.py \
        agents/vla-trainbot/tests/test_pipeline_config.py
```
Do not run `git commit` — leave staged for the repo owner to review. Commit message for
them to use: `feat(vla-trainbot): add TrainingPlugin protocol + model-based config resolution`

---

### Task 2: Pegasus-tunnel preflight (replaces Wi-Fi switching)

**Files:**
- Create: `agents/vla-trainbot/harness/core/pegasus_preflight.py`
- Modify: `agents/vla-trainbot/harness/core/pipeline_runner.py:44-46,58-71,102-104` (the `_PEGASUS_STAGES` set, `finalize`, and the Wi-Fi-switch call inside `run_pipeline`)
- Test: `agents/vla-trainbot/tests/test_pegasus_preflight.py`

**Interfaces:**
- Produces: `ensure_pegasus_tunnel(config: dict) -> None` (raises `SystemExit` with a clear fix-it message if the SOCKS5 listener at `127.0.0.1:1080` isn't accepting connections).
- Consumes: nothing from earlier tasks.

- [ ] **Step 1: Write the failing test**

```python
# agents/vla-trainbot/tests/test_pegasus_preflight.py
"""Unit tests for the Pegasus SOCKS5 tunnel preflight check."""
import socket
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "harness" / "core"))

import pegasus_preflight as pf


class EnsurePegasusTunnelTests(unittest.TestCase):
    def test_raises_when_socks5_port_closed(self):
        with mock.patch.object(socket.socket, "connect", side_effect=ConnectionRefusedError):
            with self.assertRaises(SystemExit) as ctx:
                pf.ensure_pegasus_tunnel({"pegasus": {"socks5_host": "127.0.0.1", "socks5_port": 1080}})
        self.assertIn("oa-proxy", str(ctx.exception))

    def test_passes_when_socks5_port_open(self):
        with mock.patch.object(socket.socket, "connect", return_value=None):
            pf.ensure_pegasus_tunnel({"pegasus": {"socks5_host": "127.0.0.1", "socks5_port": 1080}})
        # no exception raised = pass
```

- [ ] **Step 2: Run the test to verify it fails**

```bash
cd /home/asus/Gits/IsaacLab-GR00T/agents/vla-trainbot && python3 -m unittest tests.test_pegasus_preflight -v
```
Expected: FAIL with `ModuleNotFoundError: No module named 'pegasus_preflight'`.

- [ ] **Step 3: Write `pegasus_preflight.py`**

```python
# agents/vla-trainbot/harness/core/pegasus_preflight.py
"""Verify the Pegasus SOCKS5 tunnel is up before any pegasus.py call.

Per agents/dm05-trainbot/README.md's verified setup: Pegasus is reached only through
its Jupyter HTTP/WebSocket API, and that traffic itself rides an SSH tunnel opened by
`~/bin/oa-proxy` to `gallop-lab-server`, which listens on 127.0.0.1:1080 as a SOCKS5
proxy. `pegasus.py` reads `ALL_PROXY` from the environment; this module only checks the
listener is actually accepting connections, so a broken tunnel fails with a clear
instruction instead of a confusing requests/urllib3 connection error three layers down.
"""
from __future__ import annotations

import os
import socket


def ensure_pegasus_tunnel(config: dict) -> None:
    """Raise SystemExit with setup instructions if the SOCKS5 listener isn't reachable."""
    pg_cfg = config.get("pegasus") or {}
    host = str(pg_cfg.get("socks5_host", "127.0.0.1"))
    port = int(pg_cfg.get("socks5_port", 1080))
    try:
        with socket.create_connection((host, port), timeout=3):
            pass
    except OSError as e:
        raise SystemExit(
            f"Pegasus SOCKS5 tunnel not reachable at {host}:{port} ({e}).\n"
            f"  Start it first: ~/bin/oa-proxy\n"
            f"  Then export ALL_PROXY=socks5h://{host}:{port} before running this pipeline.\n"
            f"  See agents/dm05-trainbot/README.md's 'Pegasus transport' section for the "
            f"full verified setup (TLS CA bundle, etc.)."
        )
    if not os.environ.get("ALL_PROXY"):
        raise SystemExit(
            f"SOCKS5 tunnel is up at {host}:{port} but ALL_PROXY is not exported.\n"
            f"  export ALL_PROXY=socks5h://{host}:{port}"
        )
```

- [ ] **Step 4: Run the test to verify it passes**

```bash
cd /home/asus/Gits/IsaacLab-GR00T/agents/vla-trainbot && python3 -m unittest tests.test_pegasus_preflight -v
```
Expected: 2/2 PASS.

- [ ] **Step 5: Wire the preflight into `pipeline_runner.py`, replacing the Wi-Fi-switch call**

Modify `agents/vla-trainbot/harness/core/pipeline_runner.py`. Add the import near the top (after line 31's `import net_util`):
```python
import pegasus_preflight as pf
```
Replace line 103 (`net_util.ensure_reachable(config)    # switch to external only if internet is down`) with:
```python
            pf.ensure_pegasus_tunnel(config)     # fail fast with a clear message if oa-proxy is down
```
`net_util` is no longer *called* by `run_pipeline` after this change, but leave the
`import net_util` line itself in place for now — Task 12's cleanup step greps the whole
`agents/vla-trainbot/` tree for real usage before deciding what to delete, and is the
right place to remove this now-vestigial import too (an unused import is harmless in the
meantime; do not spend this task's scope hunting down every reference).

Replace the `finalize` function (lines 58-70) with a no-op, since it existed only to
restore internet access after a LAN-deploy Wi-Fi switch that no longer happens:
```python
def finalize(config: dict, state: PipelineState) -> None:
    """No-op since Task 6 removes the DEPLOYING stage's Wi-Fi switch — kept as a stable
    call site in case a future stage needs end-of-run cleanup."""
    return
```
Delete the now-unused `_cleanup_remote_zip` function (lines 73-88) — it deleted the
H100-side zip *after* the old DEPLOYING stage confirmed a successful SFTP upload; Task 6's
new download-only flow already deletes the H100-side zip as its own last step (see Task 6
Step 4), so this duplicate cleanup path is dead code once DEPLOYING is gone.

- [ ] **Step 6: Run the full existing `pipeline_runner` test suite to confirm nothing broke**

```bash
cd /home/asus/Gits/IsaacLab-GR00T/agents/vla-trainbot && python3 -m unittest tests.test_pipeline_runner -v
```
Expected: all previously-passing tests still PASS. If any test exercised `_cleanup_remote_zip` or `finalize`'s old behavior directly, update it to match the new no-op (search the test file for `finalize` / `_cleanup_remote_zip` and delete/adjust those specific test cases — do not delete unrelated tests).

- [ ] **Step 7: Stage (do not commit)**

```bash
cd /home/asus/Gits/IsaacLab-GR00T
git add agents/vla-trainbot/harness/core/pegasus_preflight.py \
        agents/vla-trainbot/harness/core/pipeline_runner.py \
        agents/vla-trainbot/tests/test_pegasus_preflight.py \
        agents/vla-trainbot/tests/test_pipeline_runner.py
```
Commit message for the repo owner: `feat(vla-trainbot): replace Wi-Fi switching with a Pegasus-tunnel preflight check`

---

### Task 3: `gr00t_n17` plugin — dataset prep, train command, progress parsing

**Files:**
- Create: `agents/vla-trainbot/models/gr00t_n17/plugin.py`
- Create: `agents/vla-trainbot/models/gr00t_n17/config.yaml` (documents the model-specific keys already in `config.example.yaml`'s `models.gr00t_n17` block; this file is the in-repo reference copy, `config.yaml` at the harness root stays the gitignored real-secrets one)
- Test: `agents/vla-trainbot/tests/test_gr00t_n17_plugin.py`

**Interfaces:**
- Consumes: `TrainingPlugin` (Task 1).
- Produces: `Plugin` class importable via `training_plugin.load_plugin("gr00t_n17")`. `Plugin.build_train_command` and `Plugin.parse_progress_line` are pure functions the DM0.5 plugin's own tests (Task 10) are compared against for interface-shape consistency, not code reuse.

- [ ] **Step 1: Write the failing tests for the pure parts**

```python
# agents/vla-trainbot/tests/test_gr00t_n17_plugin.py
"""Unit tests for the gr00t_n17 TrainingPlugin — the pure (no-network) methods only."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "harness" / "core"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "models" / "gr00t_n17"))

import plugin as gr00t_plugin


class BuildTrainCommandTests(unittest.TestCase):
    def test_substitutes_placeholders(self):
        p = gr00t_plugin.Plugin()
        cfg = {
            "dataset_path": "/data/VLA/datasets/foo",
            "output_dir": "/data/VLA/experiments/foo-run",
            "max_steps": 300000,
        }
        cmd = p.build_train_command(cfg, Path("/data/VLA/datasets/foo"))
        self.assertIn("DATASET_PATH=/data/VLA/datasets/foo", cmd)
        self.assertIn("OUTPUT_DIR=/data/VLA/experiments/foo-run", cmd)
        self.assertIn("MAX_STEPS=300000", cmd)
        self.assertNotIn("{gpu}", cmd)   # every placeholder substituted

    def test_missing_template_raises(self):
        p = gr00t_plugin.Plugin()
        with self.assertRaises(SystemExit):
            p.build_train_command({}, Path("/tmp"))


class ParseProgressLineTests(unittest.TestCase):
    def test_parses_loss_line(self):
        p = gr00t_plugin.Plugin()
        rec = p.parse_progress_line("{'loss': 0.4821, 'grad_norm': 1.02, 'learning_rate': 1e-4}")
        self.assertAlmostEqual(rec["loss"], 0.4821)
        self.assertAlmostEqual(rec["lr"], 1e-4)
        self.assertAlmostEqual(rec["grad_norm"], 1.02)

    def test_non_progress_line_returns_none(self):
        p = gr00t_plugin.Plugin()
        self.assertIsNone(p.parse_progress_line("some unrelated log line"))


class ResolveBestCheckpointTests(unittest.TestCase):
    def test_picks_named_max_steps_checkpoint(self, tmp_path=None):
        import tempfile
        with tempfile.TemporaryDirectory() as td:
            run_dir = Path(td)
            (run_dir / "checkpoint-150000").mkdir()
            (run_dir / "checkpoint-300000").mkdir()
            p = gr00t_plugin.Plugin()
            p._max_steps = 300000
            got = p.resolve_best_checkpoint(run_dir)
            self.assertEqual(got.name, "checkpoint-300000")
```

- [ ] **Step 2: Run the tests to verify they fail**

```bash
cd /home/asus/Gits/IsaacLab-GR00T/agents/vla-trainbot && python3 -m unittest tests.test_gr00t_n17_plugin -v
```
Expected: FAIL with `ModuleNotFoundError: No module named 'plugin'` (the `models/gr00t_n17/` dir doesn't exist yet).

- [ ] **Step 3: Create `models/gr00t_n17/plugin.py`, migrating logic from `training_monitor.py`**

The regexes and `extract_metrics` logic (lines 34-77 of `agents/vla-trainbot/harness/stages/training_monitor.py`) move here as private helpers; `build_finetune_cfg`'s zip/cleanup construction (lines 97-138 of the same file) becomes `_zip_and_cleanup_cmds`. `pc.build_train_cmd` (currently `pipeline_config.py:83-102`) moves here too and is deleted from `pipeline_config.py` at the end of this task.

```python
# agents/vla-trainbot/models/gr00t_n17/plugin.py
"""GR00T-N1.x TrainingPlugin — migrated from the pre-plugin harness/stages/training_monitor.py
and harness/core/pipeline_config.py::build_train_cmd. Behavior is unchanged; only the
packaging (into the TrainingPlugin interface) is new."""
from __future__ import annotations

import os
import re
import shlex
from pathlib import Path

import sys
sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent / "harness" / "core"))
from training_plugin import TrainingPlugin  # noqa: E402

_RE_PROGRESS = re.compile(r"(\d+)\s*/\s*(\d+)\s*\[")
_RE_LOSS = re.compile(r"'loss':\s*([0-9.eE+-]+)")
_RE_LR = re.compile(r"'learning_rate':\s*([0-9.eE+-]+)")
_RE_GRAD = re.compile(r"'grad_norm':\s*([0-9.eE+-]+)")
_RE_EVAL = re.compile(r"'eval_loss':\s*([0-9.eE+-]+)")


def _f(m):
    return float(m.group(1)) if m else None


class Plugin(TrainingPlugin):
    name = "gr00t_n17"
    checkpoint_output_dir = "artifacts/checkpoints/gr00t/"

    def __init__(self):
        self._max_steps: int | None = None   # set by build_train_command; read by resolve_best_checkpoint

    def prepare_dataset(self, dataset_key: str, cfg: dict) -> Path:
        """GR00T already trains directly against a fixed `dataset_path` on Pegasus
        (Task 5's shared H100-reuse-check verifies it exists there; this plugin has no
        further conversion step of its own, unlike dm05's LeRobot->JSONL conversion)."""
        return Path(cfg["dataset_path"])

    def build_train_command(self, cfg: dict, dataset_path: Path) -> str:
        """Substitute {gpu}/{dataset_path}/{output_dir}/{max_steps} into the model's
        train_cmd_template. `gpu` is injected by the caller into `cfg` before this call
        (the plugin itself never picks a GPU — that's core/'s GPU_WAIT stage's job)."""
        template = cfg.get("train_cmd_template")
        if not template:
            raise SystemExit("gr00t_n17 config has no 'train_cmd_template'")
        self._max_steps = int(cfg["max_steps"])
        values = {
            "gpu": str(cfg["gpu"]),
            "dataset_path": str(dataset_path),
            "output_dir": str(cfg["output_dir"]),
            "max_steps": str(cfg["max_steps"]),
        }
        cmd = " ".join(str(template).split())
        for key, val in values.items():
            cmd = cmd.replace("{" + key + "}", val)
        return cmd

    def parse_progress_line(self, line: str) -> dict | None:
        m = _RE_PROGRESS.search(line)
        progress = {"step": int(m.group(1)), "total": int(m.group(2))} if m else {}
        lm = _RE_LOSS.search(line)
        if lm:
            return {**progress, "loss": float(lm.group(1)),
                    "lr": _f(_RE_LR.search(line)), "grad_norm": _f(_RE_GRAD.search(line))}
        em = _RE_EVAL.search(line)
        if em:
            return {**progress, "eval_loss": float(em.group(1))}
        return None

    def resolve_best_checkpoint(self, run_dir: Path) -> Path:
        """GR00T's own cleanup already keeps only checkpoint-<max_steps> (see
        _zip_and_cleanup_cmds below) — this just names it."""
        return run_dir / f"checkpoint-{self._max_steps}"

    def package_checkpoint(self, checkpoint_dir: Path, dest_tar: Path) -> Path:
        """Return the remote shell command that zips the inference-ready subset,
        excluding optimizer.pt/duplicate shards/rng/scheduler — same exclusion list as
        the pre-plugin build_finetune_cfg (training_monitor.py:110-119)."""
        base = os.path.basename(str(checkpoint_dir.parent))
        keep = checkpoint_dir.name
        cleanup = (f"find . -maxdepth 1 -type d -name 'checkpoint-*' "
                   f"! -name {shlex.quote(keep)} -exec rm -rf {{}} +")
        ckpt_heavy = " ".join(
            shlex.quote(f"{base}/checkpoint-*/{p}")
            for p in ("optimizer.pt", "model-*.safetensors", "rng_state.pth", "scheduler.pt"))
        zip_name = dest_tar.name
        zip_cmd = (f"rm -f {shlex.quote(zip_name)} && zip -r -y {shlex.quote(zip_name)} "
                   f"{shlex.quote(base + '/')} -x {ckpt_heavy}")
        return {"cleanup_cmd": cleanup, "zip_cmd": zip_cmd, "keep_checkpoint": keep}

    def eval_client_config(self) -> Path:
        return Path("agents/evalbot/harness/configs/gr00t_n17_pourwater_openarm_o6.json")
```

Note: `package_checkpoint`'s return type in this concrete class is a `dict` of shell
fragments, not `None` as the abstract signature in Task 1 loosely described — this is
the "documented side channel" the interface docstring flagged. Update
`training_plugin.py`'s abstract method signature (Task 1's file) to declare
`-> dict[str, str]` instead of `-> None`, since Task 1 was written before this concrete
shape was known:
```python
    @abstractmethod
    def package_checkpoint(self, checkpoint_dir: Path, dest_tar: Path) -> dict[str, str]:
        """Return the shell fragments {"cleanup_cmd", "zip_cmd", "keep_checkpoint"} needed
        to package the inference-ready subset of `checkpoint_dir` into `dest_tar` on the
        remote host. The caller (Task 6's wrapper-script generator) inlines these into the
        detached training wrapper, the same way today's build_finetune_cfg does."""
```

- [ ] **Step 4: Delete `build_train_cmd` from `pipeline_config.py`**

Remove `agents/vla-trainbot/harness/core/pipeline_config.py:83-102` (the whole
`build_train_cmd` function) — its logic now lives in `models/gr00t_n17/plugin.py`'s
`build_train_command`, and no other caller references `pc.build_train_cmd` after Task 6
rewires `training_monitor`'s replacement to call the plugin instead (Task 6 does that
rewiring; this step only removes the now-orphaned original).

- [ ] **Step 5: Run the tests to verify they pass**

```bash
cd /home/asus/Gits/IsaacLab-GR00T/agents/vla-trainbot && python3 -m unittest tests.test_gr00t_n17_plugin -v
```
Expected: 5/5 PASS.

- [ ] **Step 6: Run `test_pipeline_config.py` again to confirm the `build_train_cmd` removal didn't break anything else**

```bash
cd /home/asus/Gits/IsaacLab-GR00T/agents/vla-trainbot && python3 -m unittest tests.test_pipeline_config -v
```
Expected: PASS (any test that referenced `pc.build_train_cmd` directly must have been
updated/removed in Task 1 Step 6 already — if one remains, delete it now, since that
function no longer exists in this file).

- [ ] **Step 7: Write `models/gr00t_n17/config.yaml`** (documentation copy, not read by code)

```yaml
# agents/vla-trainbot/models/gr00t_n17/config.yaml
# Reference copy of this model's config shape (the real, secret-bearing values live in
# the gitignored harness/config/config.yaml under `models.gr00t_n17`). See
# config.example.yaml for the fully-commented template.
train_cwd: /data/VLA/<you>/IsaacLab-GR00T/Isaac-GR00T_n1d7
env_activate: 'true'
import_check: 'uv run python -c "import gr00t"'
dataset_path: /data/VLA/datasets/OpenArm_CanSorting_MultiTask_dataset_O6_0403
output_dir: /data/VLA/<you>/IsaacLab-GR00T/artifacts/checkpoints/gr00t/<run_name>
max_steps: 300000
```

- [ ] **Step 8: Stage (do not commit)**

```bash
cd /home/asus/Gits/IsaacLab-GR00T
git add agents/vla-trainbot/models/gr00t_n17/plugin.py \
        agents/vla-trainbot/models/gr00t_n17/config.yaml \
        agents/vla-trainbot/harness/core/training_plugin.py \
        agents/vla-trainbot/harness/core/pipeline_config.py \
        agents/vla-trainbot/tests/test_gr00t_n17_plugin.py \
        agents/vla-trainbot/tests/test_pipeline_config.py
```
Commit message: `feat(vla-trainbot): add gr00t_n17 TrainingPlugin, migrated from training_monitor.py`

---

### Task 4: Shared dataset reuse-check (auto_finetune-style: H100-local-first, else OneDrive)

**Files:**
- Create: `agents/vla-trainbot/harness/core/dataset_fetch.py`
- Test: `agents/vla-trainbot/tests/test_dataset_fetch.py`

**Interfaces:**
- Produces: `ensure_dataset_on_pegasus(s, dataset_key: str, cfg: dict, config: dict) -> str` (returns the confirmed-present Pegasus-absolute path). Called by each plugin's `prepare_dataset` (both `gr00t_n17`'s Task 3 and `dm05`'s Task 10 call this before their own model-specific conversion step).
- Consumes: `pegasus.sh`/`pegasus.connect` (existing `agents/tools/common/pegasus.py`, unchanged).

- [ ] **Step 1: Write the failing tests**

```python
# agents/vla-trainbot/tests/test_dataset_fetch.py
"""Unit tests for the H100-local-first, else-OneDrive dataset reuse check."""
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "harness" / "core"))

import dataset_fetch as df


class EnsureDatasetOnPegasusTests(unittest.TestCase):
    def test_reuses_existing_h100_dataset(self):
        fake_session = object()
        with mock.patch("dataset_fetch.pg.sh", return_value=("EXISTS", 0)) as m_sh:
            path = df.ensure_dataset_on_pegasus(
                fake_session, "pour_water",
                {"h100_datasets_dir": "/data/VLA/datasets"},
                {"onedrive": {"base": "onedrive:Humanoid Robot/Datasets"}})
        self.assertEqual(path, "/data/VLA/datasets/pour_water")
        # only the existence check ran -- no rclone pull attempted
        self.assertEqual(m_sh.call_count, 1)

    def test_pulls_from_onedrive_when_absent(self):
        fake_session = object()
        calls = []

        def _fake_sh(s, cmd, timeout=60):
            calls.append(cmd)
            if "test -d" in cmd:
                return ("MISSING", 0)
            return ("done", 0)

        with mock.patch("dataset_fetch.pg.sh", side_effect=_fake_sh):
            path = df.ensure_dataset_on_pegasus(
                fake_session, "pour_water",
                {"h100_datasets_dir": "/data/VLA/datasets"},
                {"onedrive": {"base": "onedrive:Humanoid Robot/Datasets"}})
        self.assertEqual(path, "/data/VLA/datasets/pour_water")
        self.assertTrue(any("rclone copy" in c for c in calls))
```

- [ ] **Step 2: Run the tests to verify they fail**

```bash
cd /home/asus/Gits/IsaacLab-GR00T/agents/vla-trainbot && python3 -m unittest tests.test_dataset_fetch -v
```
Expected: FAIL with `ModuleNotFoundError: No module named 'dataset_fetch'`.

- [ ] **Step 3: Write `dataset_fetch.py`**

```python
# agents/vla-trainbot/harness/core/dataset_fetch.py
"""Shared dataset reuse-check, mirroring engines/vla/Isaac-GR00T/scripts/auto_finetune's
own convention (its docs/README.md section 5.1): check whether the named dataset already
exists under a fixed Pegasus-side datasets directory first, and only pull it from OneDrive
via rclone if it's missing. Both model plugins call this before their own model-specific
format conversion (GR00T needs no further conversion; dm05 converts the result to JSONL).
"""
from __future__ import annotations

import shlex

import pegasus as pg


def ensure_dataset_on_pegasus(s, dataset_key: str, model_cfg: dict, config: dict) -> str:
    """Return the confirmed-present absolute Pegasus path for `dataset_key`.

    `model_cfg["h100_datasets_dir"]` is the fixed reuse directory (e.g.
    `/data/VLA/datasets`, matching auto_finetune's own convention); `config["onedrive"]`
    provides `base` (the rclone remote:path prefix) for the fallback pull.

    NOTE for whoever wires this in: this function needs a live Pegasus session (`s`),
    which neither plugin's `prepare_dataset` has access to at this point in the plan —
    `gr00t_n17`'s (Task 3) and `dm05`'s (Task 9) `prepare_dataset` methods are both called
    before a session is threaded through. Task 10 restructures `training_monitor.py::run`
    to obtain the session earlier and pass it into `prepare_dataset(..., s=s)` for exactly
    this reason — Task 10 is where BOTH plugins' `prepare_dataset` actually start calling
    this function, not this task. Do not consider this function "integrated" until Task 10
    Step 3/5 land; this task only builds and unit-tests the function itself.
    """
    base_dir = str(model_cfg["h100_datasets_dir"]).rstrip("/")
    remote_path = f"{base_dir}/{dataset_key}"
    out, _ = pg.sh(s, f"test -d {shlex.quote(remote_path)} && echo EXISTS || echo MISSING",
                   timeout=60)
    if "EXISTS" in out:
        return remote_path

    onedrive_base = str((config.get("onedrive") or {}).get("base") or "").rstrip("/")
    if not onedrive_base:
        raise SystemExit(
            f"dataset '{dataset_key}' not found at {remote_path} on Pegasus, and no "
            f"config.onedrive.base is set to pull it from — nothing to fall back to.")
    onedrive_src = f"{onedrive_base}/{dataset_key}"
    pg.sh(s, f"mkdir -p {shlex.quote(remote_path)} && "
             f"rclone copy {shlex.quote(onedrive_src)} {shlex.quote(remote_path)} --progress",
          timeout=3600)
    return remote_path
```

- [ ] **Step 4: Run the tests to verify they pass**

```bash
cd /home/asus/Gits/IsaacLab-GR00T/agents/vla-trainbot && python3 -m unittest tests.test_dataset_fetch -v
```
Expected: 2/2 PASS.

- [ ] **Step 5: Add the `onedrive.base` key to `config.example.yaml`**

Add near the top of `agents/vla-trainbot/harness/config/config.example.yaml` (after the
`pegasus:` block):
```yaml
onedrive:
  base: "onedrive:Humanoid Robot/Datasets"    # rclone remote:path prefix for dataset reuse-check fallback
```

- [ ] **Step 6: Stage (do not commit)**

```bash
cd /home/asus/Gits/IsaacLab-GR00T
git add agents/vla-trainbot/harness/core/dataset_fetch.py \
        agents/vla-trainbot/tests/test_dataset_fetch.py \
        agents/vla-trainbot/harness/config/config.example.yaml
```
Commit message: `feat(vla-trainbot): add H100-local-first dataset reuse check, mirroring auto_finetune`

---

### Task 5: Remove `DEPLOYING`; `DOWNLOADING` now lands the checkpoint at its final local path

**Files:**
- Modify: `agents/vla-trainbot/harness/core/pipeline_state.py:27-43` (drop `DEPLOYING` from `Stage` and `ORDER`)
- Modify: `agents/vla-trainbot/harness/core/pipeline_runner.py:48-55` (drop `Stage.DEPLOYING` from `HANDLERS`)
- Modify: `agents/vla-trainbot/harness/stages/downloader.py` (extract the downloaded zip locally to the plugin's `checkpoint_output_dir`, replacing the old separate SSH-deploy step)
- Delete: `agents/vla-trainbot/harness/stages/deployer.py`
- Delete: `agents/vla-trainbot/tests/test_deployer.py`
- Test: `agents/vla-trainbot/tests/test_downloader.py` (extend/create — check whether this file already exists; if not, create it fresh since `downloader.py` had no dedicated test file before)

**Interfaces:**
- Consumes: `TrainingPlugin.checkpoint_output_dir` (Task 1/3), `TrainingPlugin.resolve_best_checkpoint`/`package_checkpoint` (Task 3).
- Produces: `downloader.run(config, state, plugin) -> Path` — now takes the active plugin directly (signature change from today's `run(config, state)`), returns the **local, already-extracted** checkpoint directory under `artifacts/checkpoints/<family>/<run_name>/`.

- [ ] **Step 1: Write the failing test**

```python
# agents/vla-trainbot/tests/test_downloader.py
"""Unit tests for the DOWNLOADING stage's local-extract behavior (no network)."""
import shutil
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "harness" / "core"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "harness" / "stages"))

import downloader


class ExtractToCheckpointDirTests(unittest.TestCase):
    def test_extracts_zip_into_checkpoint_output_dir(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            # build a fake downloaded zip containing one run directory
            run_dir = td / "src" / "my_run"
            run_dir.mkdir(parents=True)
            (run_dir / "config.json").write_text("{}")
            zip_path = td / "my_run.zip"
            with zipfile.ZipFile(zip_path, "w") as zf:
                zf.write(run_dir / "config.json", "my_run/config.json")

            dest_root = td / "artifacts" / "checkpoints" / "gr00t"
            got = downloader.extract_to_checkpoint_dir(zip_path, str(dest_root) + "/")

            self.assertEqual(got, dest_root / "my_run")
            self.assertTrue((got / "config.json").exists())
```

- [ ] **Step 2: Run the test to verify it fails**

```bash
cd /home/asus/Gits/IsaacLab-GR00T/agents/vla-trainbot && python3 -m unittest tests.test_downloader -v
```
Expected: FAIL with `AttributeError: module 'downloader' has no attribute 'extract_to_checkpoint_dir'`.

- [ ] **Step 3: Add `extract_to_checkpoint_dir` and rewrite `downloader.run`**

Modify `agents/vla-trainbot/harness/stages/downloader.py`. Add near the top (after the
existing imports):
```python
import zipfile
```
Add this new function (after the existing `_size` helper, before `run`):
```python
def extract_to_checkpoint_dir(zip_local: Path, checkpoint_output_dir: str) -> Path:
    """Extract the downloaded zip's single top-level run directory into
    `checkpoint_output_dir` (workspace-relative, e.g. "artifacts/checkpoints/gr00t/").

    Replaces the old cross-machine SSH deploy: since the orchestrator now runs directly
    on asus-4090, "deploying" a checkpoint is just placing it at its final local path.
    """
    dest_root = Path(checkpoint_output_dir)
    dest_root.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(zip_local) as zf:
        top_level = {name.split("/")[0] for name in zf.namelist() if name.strip("/")}
        zf.extractall(dest_root)
    if len(top_level) != 1:
        raise RuntimeError(f"expected exactly one top-level dir in {zip_local}, found {top_level}")
    return dest_root / next(iter(top_level))
```
Modify `run`'s signature (currently `def run(config: dict, state) -> Path:`) to accept the
plugin and call the new extraction after the existing download completes. Replace the
`return Path(got)` line (the function's last real line before `finally`) with:
```python
                extracted = extract_to_checkpoint_dir(Path(got), plugin.checkpoint_output_dir)
                state.record_outputs(checkpoint_local=str(extracted))
                log.info("Extracted checkpoint to %s (final local location).", extracted)
                return extracted
```
And update the function signature line itself:
```python
def run(config: dict, state, plugin) -> Path:
    """DOWNLOADING stage entry point: fetch, verify, and extract to the final local path."""
```

- [ ] **Step 4: Run the test to verify it passes**

```bash
cd /home/asus/Gits/IsaacLab-GR00T/agents/vla-trainbot && python3 -m unittest tests.test_downloader -v
```
Expected: 1/1 PASS.

- [ ] **Step 5: Delete `deployer.py` and its test**

```bash
cd /home/asus/Gits/IsaacLab-GR00T
git rm agents/vla-trainbot/harness/stages/deployer.py agents/vla-trainbot/tests/test_deployer.py
```

- [ ] **Step 6: Update `pipeline_state.py`'s `Stage` enum and `ORDER`**

Modify `agents/vla-trainbot/harness/core/pipeline_state.py:27-43`:
```python
class Stage(str, Enum):
    IDLE = "IDLE"
    GPU_WAIT = "GPU_WAIT"
    TRAINING = "TRAINING"
    EVAL = "EVAL"
    DOWNLOADING = "DOWNLOADING"
    LOCAL_EVAL = "LOCAL_EVAL"
    REPORTING = "REPORTING"
    DONE = "DONE"


# Linear order the pipeline walks. EVAL runs closed-loop smoke-eval on the H100 right
# after training (low episode count; no-op when config eval.enabled is false).
# LOCAL_EVAL runs the full-episode-count eval on asus-4090 after the checkpoint is
# downloaded (added when DEPLOYING was removed — see Task 5/8 of the plan this
# implements).
ORDER: list[Stage] = [
    Stage.IDLE, Stage.GPU_WAIT, Stage.TRAINING, Stage.EVAL, Stage.DOWNLOADING,
    Stage.LOCAL_EVAL, Stage.REPORTING, Stage.DONE,
]
```
(`Stage.DEPLOYING` is fully removed, not aliased — nothing outside this file references
it by name after Task 5 Step 3/5's changes.)

- [ ] **Step 7: Update `pipeline_runner.py`'s `HANDLERS` and `_PEGASUS_STAGES`**

Modify `agents/vla-trainbot/harness/core/pipeline_runner.py:44-55`. `LOCAL_EVAL` is added
in Task 8 (its handler module doesn't exist yet) — for this task, only remove
`Stage.DEPLOYING`:
```python
_PEGASUS_STAGES = {Stage.GPU_WAIT, Stage.TRAINING, Stage.EVAL, Stage.DOWNLOADING}

HANDLERS = {
    Stage.GPU_WAIT: gpu_monitor.run,
    Stage.TRAINING: training_monitor.run,
    Stage.EVAL: eval_runner.run,
    Stage.DOWNLOADING: downloader.run,
    Stage.REPORTING: report_generator.generate,
}
```
Also delete the `import deployer` line and remove `deployer` from any other reference in
this file (search for `deployer` — it should only have appeared in the old `HANDLERS`
entry and the top-level import).

`run_pipeline`'s `HANDLERS[stage](config, state)` call (line 108) needs the plugin
threaded through for `TRAINING`/`DOWNLOADING`/`EVAL`/`LOCAL_EVAL` (once Task 8 adds it) —
this wiring is Task 6's job (it resolves the active plugin once per run and threads it
into every stage call); leave `HANDLERS[stage](config, state)` unchanged in this task to
keep this diff focused on the enum/dict shape, not the call-site plumbing.

- [ ] **Step 8: Run the full test suite for the touched modules**

```bash
cd /home/asus/Gits/IsaacLab-GR00T/agents/vla-trainbot
python3 -m unittest tests.test_pipeline_state tests.test_pipeline_runner tests.test_downloader -v
```
Expected: PASS. If `test_pipeline_state.py` or `test_pipeline_runner.py` had cases
referencing `Stage.DEPLOYING`, update/remove them (search each file for `DEPLOYING`).

- [ ] **Step 9: Stage (do not commit)**

```bash
cd /home/asus/Gits/IsaacLab-GR00T
git add agents/vla-trainbot/harness/core/pipeline_state.py \
        agents/vla-trainbot/harness/core/pipeline_runner.py \
        agents/vla-trainbot/harness/stages/downloader.py \
        agents/vla-trainbot/tests/test_downloader.py \
        agents/vla-trainbot/tests/test_pipeline_state.py \
        agents/vla-trainbot/tests/test_pipeline_runner.py
git status --short agents/vla-trainbot/harness/stages/deployer.py agents/vla-trainbot/tests/test_deployer.py
```
The last command should show nothing (already staged as deletions by `git rm` in Step 5).
Commit message: `feat(vla-trainbot): remove DEPLOYING stage — checkpoints land locally on download (orchestrator now runs on asus-4090)`

---

### Task 6: Wire `TRAINING`/`EVAL`/`DOWNLOADING` through the active plugin; GR00T-N1.7 validation run

**Files:**
- Modify: `agents/vla-trainbot/harness/core/pipeline_runner.py` (resolve the active plugin once, thread it into stage calls; rename `--profile` to `--model` everywhere)
- Modify: `agents/vla-trainbot/harness/stages/training_monitor.py` (call `plugin.build_train_command`/`parse_progress_line` instead of the deleted `pc.build_train_cmd` / the module-local regexes)
- Modify: `agents/vla-trainbot/harness/stages/eval_runner.py` (use `plugin.eval_client_config()` instead of the hardcoded `gr00t_n17_openarm_o6.json` default; reduce smoke-eval `target_episodes` default)
- Modify: `agents/vla-trainbot/trainbot.py` (rename `--profile` CLI flag to `--model`, choices become dynamic from `models/` directory listing instead of the hardcoded `["n1d5", "n1d7"]`)
- Create: `agents/evalbot/harness/configs/gr00t_n17_pourwater_openarm_o6.json` (the existing `gr00t_n17_openarm_o6.json` targets can-sorting; pour-water needs its own)
- Test: `agents/vla-trainbot/tests/test_training_monitor.py` (extend existing)
- Test: `agents/vla-trainbot/tests/test_eval_runner.py` (extend existing)

**Interfaces:**
- Consumes: `training_plugin.load_plugin` (Task 1), `gr00t_n17.Plugin` (Task 3), `dataset_fetch.ensure_dataset_on_pegasus` (Task 4), `downloader.run(config, state, plugin)` (Task 5).
- Produces: a fully working `trainbot.py run --model gr00t_n17` invocation — this task's own validation deliverable (Decision 5 of the spec).

- [ ] **Step 1: Create the pour-water eval config for GR00T_N17**

```json
{
  "host": "localhost",
  "port": 5555,
  "task": "Isaac-Pour-Water-OpenArm-DexHand-v0",
  "model_path": "artifacts/checkpoints/gr00t/<run_name>/checkpoint-<max_steps>",
  "version": "N1.7",
  "embodiment_tag": "new_embodiment",
  "openarm_hand_type": "linkerhand_o6",
  "server_repo": "engines/vla/Isaac-GR00T_n1d7",
  "server_venv": ".venv",
  "client_pythonpath": "engines/vla/Isaac-GR00T_n1d7"
}
```
Save as `agents/evalbot/harness/configs/gr00t_n17_pourwater_openarm_o6.json`. The
`model_path`'s `<run_name>`/`<max_steps>` placeholders are filled in at eval-launch time
the same way the existing `eval_runner.py` already does for the can-sorting config (via
`build_eval_config`'s `checkpoint: str(output_dir)` override — see Step 3 below), so the
literal placeholder text in this checked-in file is intentional documentation, not a
runtime bug.

- [ ] **Step 2: Update `training_monitor.py` to call the plugin instead of the deleted helpers**

Modify `agents/vla-trainbot/harness/stages/training_monitor.py`:
- Remove the module-level regexes `_RE_PROGRESS`/`_RE_LOSS`/`_RE_LR`/`_RE_GRAD`/`_RE_EVAL`
  (lines 34-38) and the `_f` helper (lines 41-42) — they moved to
  `models/gr00t_n17/plugin.py` in Task 3.
- Replace `extract_metrics` (lines 48-77) to delegate to the plugin instead of the local
  regexes:
```python
def extract_metrics(plugin, text: str, last_step: int = 0, last_total: int = 0, train_total=None):
    """Scan log text via the active plugin's parse_progress_line; return (records, last_step, last_total)."""
    records = []
    for line in text.splitlines():
        m = re.search(r"(\d+)\s*/\s*(\d+)\s*\[", line)   # tqdm progress marker (model-agnostic)
        if m:
            st, tot = int(m.group(1)), int(m.group(2))
            if train_total is None or tot == train_total:
                last_step, last_total = st, tot
        rec = plugin.parse_progress_line(line)
        if rec is not None:
            records.append({**rec, "step": rec.get("step", last_step), "total": rec.get("total", last_total)})
    return records, last_step, last_total
```
  Add `import re` near the top of the file if not already present (it already is, line 18).
- Replace `build_finetune_cfg` (lines 97-138) — its zip/cleanup construction now comes
  from `plugin.package_checkpoint`, and `train_cmd` from `plugin.build_train_command`:
```python
def build_finetune_cfg(config: dict, model_cfg: dict, plugin, gpu_id: int) -> dict:
    """Assemble the dict the wrapper-script generator expects, using the active plugin
    for everything model-specific (train command, checkpoint packaging)."""
    output_dir = str(model_cfg["output_dir"])
    base = os.path.basename(output_dir)
    zip_name = base + ".zip"
    model_cfg = {**model_cfg, "gpu": gpu_id}
    dataset_path = plugin.prepare_dataset("pour_water", model_cfg)   # dataset_key set by caller in Task 9
    package = plugin.package_checkpoint(Path(output_dir) / "checkpoint-placeholder", Path(zip_name))
    return dict(
        conda_activate=str(model_cfg["env_activate"]),
        train_cwd=str(model_cfg["train_cwd"]),
        train_cmd=plugin.build_train_command(model_cfg, dataset_path),
        output_dir=output_dir,
        keep_checkpoint=package["keep_checkpoint"],
        cleanup_cmd=package["cleanup_cmd"],
        zip_parent=os.path.dirname(output_dir),
        zip_name=zip_name,
        zip_cmd=package["zip_cmd"],
        local_dir=str(config["local"]["download_dir"]),
        state_root=str(config["pegasus"]["state_root"]),
        poll=int(config["training"]["monitor_interval_sec"]),
        run_name=os.path.basename(output_dir),
        max_steps=int(model_cfg.get("max_steps") or 0),
        wandb_api_key=str((config.get("wandb") or {}).get("api_key", "") or ""),
    )
```
  (`package_checkpoint`'s `checkpoint_dir` argument uses a placeholder path here because
  the real checkpoint directory name isn't known until training finishes — the
  `gr00t_n17` plugin's implementation from Task 3 only reads `checkpoint_dir.parent`'s
  basename and `checkpoint_dir.name` from it, both of which are already fully determined
  by `output_dir` and `keep_checkpoint`/`max_steps` at this point, so the placeholder's
  exact non-existent path is never dereferenced on disk.)
- Update `monitor`'s call to `extract_metrics` (lines 293, 306) to pass `plugin` as the
  first argument at each call site.
- Update `run` (lines 348-361) to accept and thread `plugin`:
```python
def run(config: dict, state, plugin) -> None:
    """TRAINING stage entry point. Raises on failure so the runner records it & stops."""
    gpu_id = state.get("gpu_id")
    if gpu_id is None:
        raise SystemExit("no gpu_id in state; GPU_WAIT must run first")
    _, model_cfg = pc.resolve_model(config, state.profile)
    cfg = build_finetune_cfg(config, model_cfg, plugin, gpu_id)
    s = connect_with_retry(config)
    if not state.get("runid"):
        preflight(s, model_cfg)
    info = start_or_reattach(s, cfg, state)
    if not monitor(s, cfg, info, state, plugin):
        raise RuntimeError("training failed (see logs/training.log)")
    state.record_outputs(output_dir=cfg["output_dir"], zip_name=cfg["zip_name"])
```
  (`preflight` at line 149 reads `profile['import_check']`/`profile['train_cwd']` — rename
  its parameter from `profile` to `model_cfg` for clarity; the dict keys it reads are
  unchanged.)

- [ ] **Step 3: Update `eval_runner.py` to use the plugin's eval config and a low smoke-episode default**

Modify `agents/vla-trainbot/harness/stages/eval_runner.py`:
- `build_eval_config` (lines 51-87): change the `"config"` value (line 83) from the
  hardcoded default to accept the plugin's config path, and change the hardcoded
  `"policy": "gr00t"` (line 82) to the plugin's `name`:
```python
def build_eval_config(config: dict, output_dir: str, run_name: str, plugin) -> str:
    """Render a one-run eval_config.yaml pointing at the trained checkpoint, using the
    active plugin's own evalbot backend config and a LOW episode count — this stage is a
    smoke check, not the scored comparison (that's LOCAL_EVAL, Task 8)."""
    import yaml
    ev = config.get("eval", {}) or {}
    spec = {
        "defaults": {
            "task": ev.get("task", "Isaac-Pour-Water-OpenArm-DexHand-v0"),
            "target": int(ev.get("smoke_episodes", 3)),
            "max_attempts": int(ev.get("max_attempts", 12)),
            "jobs": 1,
            "headless": True,
            "save_video": bool(ev.get("save_video", False)),
            "filter": True,
            "multitask": True,
            "pov_list": ["head"],
            "openarm_hand_type": ev.get("openarm_hand_type", "linkerhand_o6"),
            "client_timeout_s": int(ev.get("client_timeout_s", 14400)),
            "server_ready_timeout_s": int(ev.get("server_ready_timeout_s", 900)),
            "server_ready_string": "Server is ready and listening",
            "logdir": "agents/evalbot/var/eval/logs",
        },
        "env": {
            "isaaclab_repo": ev.get("isaaclab_repo", "IsaacLab"),
            "isaaclab_conda_env": ev.get("isaaclab_conda_env", "env_isaaclab"),
            "conda_sh": ev.get("conda_sh", "") or "",
        },
        "runs": [{
            "tag": run_name, "policy": plugin.name,
            "config": str(plugin.eval_client_config()),
            "save_id": run_name, "checkpoint": str(output_dir),
        }],
    }
    return yaml.safe_dump(spec, sort_keys=False)
```
- Update `run` (line 129) to accept and thread `plugin`, and its call to
  `build_eval_config` (line 153) to pass `plugin`, and `target = int(ev.get("target_episodes", 100))`
  (line 166) to `target = int(ev.get("smoke_episodes", 3))` (matching the new low default —
  this stage is explicitly the fast gate, not the scored run).

- [ ] **Step 4: Thread the active plugin through `pipeline_runner.py`'s `run_pipeline`**

Modify `agents/vla-trainbot/harness/core/pipeline_runner.py`. Add the import:
```python
import training_plugin as tplug
```
In `run_pipeline` (currently `def run_pipeline(config: dict, state: PipelineState, profile_name: str) -> None:`),
rename the parameter to `model_name` and resolve the plugin once at the top:
```python
def run_pipeline(config: dict, state: PipelineState, model_name: str) -> None:
    """Drive the state machine to DONE, resuming from state.current."""
    state.set_profile(model_name)
    plugin = tplug.load_plugin(model_name)
    log.info("Pipeline start: model=%s, resuming at %s", model_name, state.current.value)

    while state.current is not Stage.DONE:
        stage = state.current
        if stage is Stage.IDLE:
            state.complete(stage)
            continue

        if stage in _PEGASUS_STAGES:
            pf.ensure_pegasus_tunnel(config)

        log.info("=== Stage %s (attempt %d) ===", stage.value, state.attempts(stage) + 1)
        state.begin(stage)
        try:
            handler = HANDLERS[stage]
            if stage in (Stage.TRAINING, Stage.EVAL, Stage.DOWNLOADING):
                handler(config, state, plugin)
            else:
                handler(config, state)
        except SystemExit:
            raise
        except BaseException as e:
            state.fail(stage, f"{type(e).__name__}: {e}")
            log.error("Stage %s failed: %s", stage.value, e)
            raise SystemExit(f"pipeline halted at {stage.value}: {e}\n"
                             f"  fix the cause, then re-run with --resume.")
        state.complete(stage)
        log.info("Stage %s done -> next: %s", stage.value, state.current.value)

    finalize(config, state)
    _print_summary(state)
```
(`Stage.LOCAL_EVAL` joins the `(Stage.TRAINING, Stage.EVAL, Stage.DOWNLOADING)` tuple in
Task 8, once its handler exists.) Also update every other reference to `profile_name` in
this file (`bootstrap`, `cmd_run`, `run_cli`, `add_run_args`'s `--profile` flag, `main`)
to `model_name`/`--model`, and `add_run_args`'s `choices=["n1d5", "n1d7"]` to a dynamic
list read from the `models/` directory:
```python
def add_run_args(ap: argparse.ArgumentParser) -> None:
    """Attach the run/resume/reset/status/stop + model/config args (shared with the CLI)."""
    from training_plugin import MODELS_DIR
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--resume", action="store_true", help="continue from saved state (default)")
    mode.add_argument("--reset", action="store_true", help="reset to IDLE and run from the start")
    mode.add_argument("--status", action="store_true", help="print current state and exit")
    mode.add_argument("--stop", action="store_true", help="terminate the detached run and exit")
    available = sorted(p.name for p in MODELS_DIR.iterdir() if (p / "plugin.py").is_file())
    ap.add_argument("--model", choices=available,
                    help="training model (default: config active_model)")
    ap.add_argument("--config", help="path to config.yaml (default: ./config.yaml)")
```
And `bootstrap`:
```python
def bootstrap(config_path=None, model=None):
    """Load config (+ make the Pegasus password authoritative) and the saved state."""
    config = pc.load_config(config_path)
    pw = (config.get("pegasus") or {}).get("password")
    if pw:
        os.environ["PEGASUS_PASSWORD"] = pw
        pg.PEGASUS_PASSWORD = pw
    model_name, _ = pc.resolve_model(config, model)
    return config, PipelineState.load(), model_name
```
And `run_cli`:
```python
def run_cli(args) -> None:
    """Dispatch a parsed run-args namespace (used by main() and trainbot.py 'run')."""
    config, state, model_name = bootstrap(getattr(args, "config", None),
                                          getattr(args, "model", None))
    if getattr(args, "status", False):
        return show_status(state)
    if getattr(args, "stop", False):
        return cmd_stop(config, state)
    cmd_run(config, state, model_name, reset=getattr(args, "reset", False))
```
And `cmd_run`'s parameter name `profile_name` -> `model_name` (its body is otherwise
unchanged — it only forwards the name to `run_pipeline`).

- [ ] **Step 5: Update `trainbot.py`'s `--profile` references to `--model`**

Modify `agents/vla-trainbot/trainbot.py:52-53` (`p_run.add_argument("--profile", ...)`) and
line 89 (`profile=getattr(args, "profile", None)`):
```python
    p_run.add_argument("--model", help="training model (default: config active_model)")
```
```python
    ns = SimpleNamespace(config=args.config, model=getattr(args, "model", None),
```
Also update the module docstring's example invocation (line 11: `run --profile n1d5`) to
`run --model dm05` and the `status`/`stop` subparsers stay unchanged (they never took a
`--profile` flag).

- [ ] **Step 6: Update `test_training_monitor.py` and `test_eval_runner.py` for the new signatures**

Search each file for calls to `extract_metrics(...)`, `build_finetune_cfg(...)`,
`training_monitor.run(...)`, `build_eval_config(...)`, `eval_runner.run(...)` and add a
`plugin` argument to each — construct a small fake plugin per test file matching the
`FakePlugin` shape from Task 1's `test_training_plugin.py` (or import the real
`gr00t_n17.Plugin` where the test already exercises GR00T-specific behavior). Do not
change any assertion about the *values* these functions produce — only the call
signatures change.

- [ ] **Step 7: Run the full vla-trainbot test suite**

```bash
cd /home/asus/Gits/IsaacLab-GR00T/agents/vla-trainbot && python3 -m unittest discover -s tests -v
```
Expected: every test PASSes. Fix any signature mismatch this step surfaces before moving on — this is the last chance to catch a wiring mistake before the live validation run.

- [ ] **Step 8: Live validation run — GR00T-N1.7 on pour-water (Decision 5 of the spec)**

This step has no code changes; it is the acceptance gate for Tasks 1-6 together. Before
running, add a `pour_water` dataset entry to a `models.gr00t_n17`-scoped override in the
real (gitignored) `config.yaml` pointing `dataset_path`/`output_dir` at the pour-water
LeRobot dataset and a fresh `output_dir` run name, and set `eval.enabled: true`. Then:

```bash
cd /home/asus/Gits/IsaacLab-GR00T/agents/vla-trainbot
~/bin/oa-proxy &   # start the Pegasus tunnel if not already running
export ALL_PROXY=socks5h://127.0.0.1:1080
python3 trainbot.py run --model gr00t_n17 --reset
```

Verify, in order:
1. `GPU_WAIT` picks a GPU and the run proceeds without a `pegasus_preflight` error (proves Task 2's tunnel check works against the real tunnel).
2. `TRAINING` completes; `agents/vla-trainbot/var/logs/metrics.jsonl` contains `step`/`loss`/`lr`/`grad_norm` records (proves Task 3's migrated `parse_progress_line` still parses the real HF-Trainer log format).
3. `EVAL` (remote smoke, 3 episodes per Task 6 Step 3's new default) completes without crashing, using `agents/evalbot/harness/configs/gr00t_n17_pourwater_openarm_o6.json` (proves Task 6 Step 1/3's new eval config resolves correctly).
4. `DOWNLOADING` completes and the checkpoint lands at `artifacts/checkpoints/gr00t/<run_name>/checkpoint-<max_steps>/` — **this exact path convention, unchanged from before this refactor** (proves Task 5's `extract_to_checkpoint_dir` didn't change where GR00T checkpoints live).
5. `REPORTING` produces `report_<timestamp>.html` with a real loss curve.
6. Compare the loss trajectory and any eval success rate against the last known-good pre-refactor GR00T run on the same dataset (check `var/logs/metrics.jsonl` from a prior run, or the team's own records) — should be consistent, not wildly different.
7. **Resumability check**: mid-`TRAINING`, kill the local `trainbot.py` process (Ctrl-C or `kill`), then re-run `python3 trainbot.py run --model gr00t_n17` (no `--reset`) and confirm it re-attaches to the still-running remote job rather than relaunching.

If any of 1-7 fails, fix the specific broken piece (do not proceed to Task 7 with a
broken GR00T path) and re-run this step from the top.

- [ ] **Step 9: Stage (do not commit)**

```bash
cd /home/asus/Gits/IsaacLab-GR00T
git add agents/vla-trainbot/harness/core/pipeline_runner.py \
        agents/vla-trainbot/harness/stages/training_monitor.py \
        agents/vla-trainbot/harness/stages/eval_runner.py \
        agents/vla-trainbot/trainbot.py \
        agents/evalbot/harness/configs/gr00t_n17_pourwater_openarm_o6.json \
        agents/vla-trainbot/tests/test_training_monitor.py \
        agents/vla-trainbot/tests/test_eval_runner.py
```
Commit message: `feat(vla-trainbot): wire TRAINING/EVAL/DOWNLOADING through the active plugin; GR00T-N1.7 validated on pour-water`

---

### Task 7: `LOCAL_EVAL` stage (full-episode eval on asus-4090, no Pegasus hop)

**Files:**
- Create: `agents/vla-trainbot/harness/stages/local_eval.py`
- Modify: `agents/vla-trainbot/harness/core/pipeline_runner.py` (add `Stage.LOCAL_EVAL` to `HANDLERS` and the plugin-threading tuple)
- Modify: `agents/vla-trainbot/harness/config/config.example.yaml` (add `eval.local_episodes`)
- Test: `agents/vla-trainbot/tests/test_local_eval.py`

**Interfaces:**
- Consumes: `plugin.eval_client_config()` (Task 1/3), `state.get("checkpoint_local")` (Task 5's `downloader.run` output).
- Produces: `local_eval.run(config, state, plugin) -> None`, recording `local_eval_episodes`/`local_eval_success`/`local_eval_success_rate` into pipeline state (parallel naming to the existing `eval_episodes`/`eval_success`/`eval_success_rate` from the remote `EVAL` stage).

- [ ] **Step 1: Write the failing test**

```python
# agents/vla-trainbot/tests/test_local_eval.py
"""Unit tests for the LOCAL_EVAL stage's pure config-building + log-parsing helpers."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "harness" / "core"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "harness" / "stages"))

import local_eval


class BuildLocalEvalConfigTests(unittest.TestCase):
    def test_uses_local_episode_count_not_smoke_count(self):
        class FakePlugin:
            name = "dm05"
            def eval_client_config(self):
                return Path("agents/evalbot/harness/configs/dm05_openarm_o6.json")

        spec_text = local_eval.build_local_eval_config(
            {"eval": {"local_episodes": 200, "task": "Isaac-Pour-Water-OpenArm-DexHand-v0"}},
            "/home/asus/Gits/IsaacLab-GR00T/artifacts/checkpoints/dm05/pourwater_lora_3cam",
            "pourwater_lora_3cam", FakePlugin())
        import yaml
        spec = yaml.safe_load(spec_text)
        self.assertEqual(spec["defaults"]["target"], 200)
        self.assertEqual(spec["runs"][0]["policy"], "dm05")


class ParseLocalEvalLogTests(unittest.TestCase):
    def test_reuses_eval_runner_parser_shape(self):
        text = "Episode 0 finished after 120 steps (Success: True, ...)\n" \
               "Episode 1 finished after 140 steps (Success: False, ...)\n"
        agg = local_eval.parse_eval_log(text)
        self.assertEqual(agg, {"n": 2, "success": 1, "rate": 0.5})
```

- [ ] **Step 2: Run the tests to verify they fail**

```bash
cd /home/asus/Gits/IsaacLab-GR00T/agents/vla-trainbot && python3 -m unittest tests.test_local_eval -v
```
Expected: FAIL with `ModuleNotFoundError: No module named 'local_eval'`.

- [ ] **Step 3: Write `local_eval.py`**

`parse_eval_log` is the exact same episode-line format `eval_runner.py` already parses
(`Success: (True|False)`) — reused verbatim, not reinvented, since evalbot's `run_eval.py`
writes the same combined-episodes log format whether launched on Pegasus or locally.

```python
# agents/vla-trainbot/harness/stages/local_eval.py
"""LOCAL_EVAL stage — full-episode-count closed-loop IsaacSim eval, run directly on
asus-4090 (no pegasus.py hop needed: the checkpoint is already local after DOWNLOADING,
and this machine already has the IsaacSim + policy-server conda envs evalbot needs).

Runs agents/evalbot/harness/run_eval.py as a local subprocess (not detached over Pegasus
— it runs in the foreground of this already-local machine, same as any other local
evalbot invocation), using the SAME per-model evalbot config the remote EVAL smoke-check
used, but with the full episode count needed for a statistically meaningful comparison
(agents/dm05-trainbot's own measurement rules: >=200 episodes per arm).
"""
from __future__ import annotations

import re
import subprocess
import sys
import tempfile
from pathlib import Path

import yaml

from pipeline_logging import get_logger
from pipeline_paths import REPO_ROOT

log = get_logger("local_eval")

_EP = re.compile(r"Success:\s*(True|False)")


def parse_eval_log(text: str) -> dict:
    """Count episodes + successes in a combined-episodes log -> {n, success, rate}."""
    n = succ = 0
    for line in text.splitlines():
        m = _EP.search(line)
        if m:
            n += 1
            succ += m.group(1) == "True"
    return {"n": n, "success": succ, "rate": (succ / n if n else 0.0)}


def build_local_eval_config(config: dict, checkpoint_local: str, run_name: str, plugin) -> str:
    """Render a one-run eval_config.yaml for the FULL local comparison run."""
    ev = config.get("eval", {}) or {}
    spec = {
        "defaults": {
            "task": ev.get("task", "Isaac-Pour-Water-OpenArm-DexHand-v0"),
            "target": int(ev.get("local_episodes", 200)),
            "max_attempts": int(ev.get("max_attempts", 12)),
            "jobs": 1,
            "headless": True,
            "save_video": bool(ev.get("save_video", False)),
            "filter": True,
            "multitask": True,
            "pov_list": ["head"],
            "openarm_hand_type": ev.get("openarm_hand_type", "linkerhand_o6"),
            "client_timeout_s": int(ev.get("client_timeout_s", 14400)),
            "server_ready_timeout_s": int(ev.get("server_ready_timeout_s", 900)),
            "server_ready_string": "Server is ready and listening",
            "logdir": "agents/evalbot/var/eval/logs",
        },
        "env": {
            "isaaclab_repo": ev.get("isaaclab_repo", "IsaacLab"),
            "isaaclab_conda_env": ev.get("isaaclab_conda_env", "env_isaaclab"),
            "conda_sh": ev.get("conda_sh", "") or "",
        },
        "runs": [{
            "tag": run_name, "policy": plugin.name,
            "config": str(plugin.eval_client_config()),
            "save_id": run_name, "checkpoint": checkpoint_local,
        }],
    }
    return yaml.safe_dump(spec, sort_keys=False)


def run(config: dict, state, plugin) -> None:
    """LOCAL_EVAL stage entry point: run evalbot's run_eval.py locally, foreground."""
    checkpoint_local = state.get("checkpoint_local")
    if not checkpoint_local:
        raise SystemExit("no checkpoint_local in state; DOWNLOADING must run first")
    run_name = Path(checkpoint_local).name

    cfg_text = build_local_eval_config(config, checkpoint_local, run_name, plugin)
    cfg_path = Path(tempfile.mkstemp(suffix=".yaml", prefix="local_eval_")[1])
    cfg_path.write_text(cfg_text, encoding="utf-8")
    log.info("Running local eval for %s (config: %s)", run_name, cfg_path)

    proc = subprocess.run(
        [sys.executable, str(REPO_ROOT / "agents/evalbot/harness/run_eval.py"),
         "--config", str(cfg_path)],
        cwd=str(REPO_ROOT), capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(f"local eval failed (rc={proc.returncode}):\n{proc.stdout}\n{proc.stderr}")

    combined_log = REPO_ROOT / "agents/evalbot/var/eval/logs" / f"{run_name}_combined_episodes.log"
    agg = parse_eval_log(combined_log.read_text(encoding="utf-8") if combined_log.exists() else "")
    state.record_outputs(local_eval_episodes=agg["n"], local_eval_success=agg["success"],
                         local_eval_success_rate=round(agg["rate"], 4))
    log.info("LOCAL_EVAL done: %d episodes, success_rate=%.1f%%", agg["n"], 100 * agg["rate"])
```

- [ ] **Step 4: Run the tests to verify they pass**

```bash
cd /home/asus/Gits/IsaacLab-GR00T/agents/vla-trainbot && python3 -m unittest tests.test_local_eval -v
```
Expected: 2/2 PASS.

- [ ] **Step 5: Wire `LOCAL_EVAL` into `pipeline_runner.py`**

Modify `agents/vla-trainbot/harness/core/pipeline_runner.py`. Add the import:
```python
import local_eval
```
Add to `HANDLERS`:
```python
HANDLERS = {
    Stage.GPU_WAIT: gpu_monitor.run,
    Stage.TRAINING: training_monitor.run,
    Stage.EVAL: eval_runner.run,
    Stage.DOWNLOADING: downloader.run,
    Stage.LOCAL_EVAL: local_eval.run,
    Stage.REPORTING: report_generator.generate,
}
```
And extend the plugin-threading tuple from Task 6 Step 4:
```python
            if stage in (Stage.TRAINING, Stage.EVAL, Stage.DOWNLOADING, Stage.LOCAL_EVAL):
                handler(config, state, plugin)
```

- [ ] **Step 6: Add `eval.local_episodes` to `config.example.yaml`**

Add to the existing `eval:` block in `agents/vla-trainbot/harness/config/config.example.yaml`:
```yaml
  smoke_episodes: 3          # remote EVAL stage: just prove the checkpoint runs
  local_episodes: 200        # LOCAL_EVAL stage: statistically meaningful comparison count
                              # (agents/dm05-trainbot's own measurement rule: >=200/arm)
```

- [ ] **Step 7: Run the full test suite once more**

```bash
cd /home/asus/Gits/IsaacLab-GR00T/agents/vla-trainbot && python3 -m unittest discover -s tests -v
```
Expected: all PASS.

- [ ] **Step 8: Stage (do not commit)**

```bash
cd /home/asus/Gits/IsaacLab-GR00T
git add agents/vla-trainbot/harness/stages/local_eval.py \
        agents/vla-trainbot/harness/core/pipeline_runner.py \
        agents/vla-trainbot/harness/config/config.example.yaml \
        agents/vla-trainbot/tests/test_local_eval.py
```
Commit message: `feat(vla-trainbot): add LOCAL_EVAL stage — full-episode comparison eval runs on asus-4090`

---

### Task 8: Report generator shows both eval stages

> **Scope note (ruled during execution):** this task's title and Interfaces block
> originally also promised an "optional cross-run comparison" via a
> `generate(..., baseline_state_path: Path | None = None)` parameter (matching the spec's
> Decision 3/Migration-Plan-step-4 prose about "optionally overlays another run's
> metrics.jsonl for a side-by-side comparison chart"). Steps 1-5 below never actually
> implement this parameter, and no later task defines or consumes it either — a real
> gap between the promise and the executable content. Ruling: descoped, not fixed, because
> (a) the spec's own actual acceptance criteria (Decision 5) only requires a manual
> sanity-check comparison against a prior run's recorded numbers, not an automated HTML
> overlay chart, so nothing downstream is load-bearing on this; (b) the plan never
> specifies how a baseline run would be selected/discovered (CLI flag? auto-latest? by
> name?), so building it now would mean inventing a design mid-execution rather than
> implementing a specified one. Task 8 below implements only the local-eval display
> (Steps 1-5, unchanged). If a cross-run comparison view is wanted later, it needs its own
> brainstorm/design pass, not a mid-task invention.

**Files:**
- Modify: `agents/vla-trainbot/harness/stages/report_generator.py:59-87,177-238` (`build_context`, `build_html`)
- Test: `agents/vla-trainbot/tests/test_report_generator.py` (extend existing)

**Interfaces:**
- Consumes: `state.data["local_eval_episodes"]`/`local_eval_success_rate"]` (Task 7).
- Produces: `build_context`/`build_html` extended to surface `local_eval_episodes`/`local_eval_success_rate`; `generate`'s own signature is unchanged (see scope note above — no `baseline_state_path` parameter is added by this task).

- [ ] **Step 1: Write the failing test**

```python
# add to agents/vla-trainbot/tests/test_report_generator.py
class LocalEvalSectionTests(unittest.TestCase):
    def test_build_context_includes_local_eval(self):
        state_dict = {"data": {"local_eval_episodes": 200, "local_eval_success_rate": 0.32,
                               "eval_episodes": 3, "eval_success_rate": 0.0}, "stages": {}}
        ctx = rg.build_context(state_dict, [], {"active_model": "dm05", "models": {"dm05": {}}})
        self.assertEqual(ctx["local_eval_episodes"], 200)
        self.assertEqual(ctx["local_eval_success_rate"], 0.32)
```
(Assumes the existing test file already does `import report_generator as rg` — check the
file's own import alias and match it; if it imports as a bare `report_generator`, use
that name instead of `rg` in the new test.)

- [ ] **Step 2: Run the test to verify it fails**

```bash
cd /home/asus/Gits/IsaacLab-GR00T/agents/vla-trainbot && python3 -m unittest tests.test_report_generator -v
```
Expected: FAIL — `ctx["local_eval_episodes"]` raises `KeyError`.

- [ ] **Step 3: Extend `build_context` and `build_html`**

Modify `agents/vla-trainbot/harness/stages/report_generator.py`. In `build_context`
(around line 68-87), add two lines to the returned dict:
```python
        "local_eval_episodes": data.get("local_eval_episodes"),
        "local_eval_success_rate": data.get("local_eval_success_rate"),
```
In `build_html` (around line 188-190, where `eval_sr` is computed for the remote `EVAL`
stage), add the parallel local one and a new section in the returned HTML template
(around line 265, right after the existing `<h2>Evaluation — closed-loop (IsaacSim)</h2>`
block):
```python
    local_er = ctx.get("local_eval_success_rate")
    local_eval_sr = (f"{local_er*100:.1f}% ({_esc(ctx.get('local_eval_episodes'))} eps)"
                     if local_er is not None else "—")
```
And in the cards list (around line 192-202), add one more card:
```python
            ("Success rate (local, full)", local_eval_sr),
```
And after the existing `<h2>Evaluation — closed-loop (IsaacSim)</h2>` block's closing
`</div>`, add:
```python
<h2>Evaluation — local (full episode count, asus-4090)</h2>
<div class="panel"><p>{('Success rate <b>' + f'{local_er*100:.1f}%</b> over ' + str(_esc(ctx.get('local_eval_episodes'))) + ' episodes.') if local_er is not None else '<span class="muted">No local eval recorded yet.</span>'}</p></div>
```

- [ ] **Step 4: Run the test to verify it passes**

```bash
cd /home/asus/Gits/IsaacLab-GR00T/agents/vla-trainbot && python3 -m unittest tests.test_report_generator -v
```
Expected: PASS.

- [ ] **Step 5: Stage (do not commit)**

```bash
cd /home/asus/Gits/IsaacLab-GR00T
git add agents/vla-trainbot/harness/stages/report_generator.py \
        agents/vla-trainbot/tests/test_report_generator.py
```
Commit message: `feat(vla-trainbot): show LOCAL_EVAL results in the offline HTML report`

---

### Task 9: `dm05` plugin — dataset prep, LoRA train command

**Files:**
- Create: `agents/vla-trainbot/models/dm05/plugin.py`
- Create: `agents/vla-trainbot/models/dm05/launch_lora.sh` (moved verbatim from `agents/dm05-trainbot/harness/launch_lora.sh`)
- Create: `agents/vla-trainbot/models/dm05/convert_lerobot_to_jsonl.py` (moved verbatim from `agents/dm05-trainbot/harness/convert_lerobot_to_jsonl.py`)
- Create: `agents/vla-trainbot/models/dm05/configs/openarm_o6_dataset.py` (moved verbatim from `agents/dm05-trainbot/harness/configs/openarm_o6_dataset.py`)
- Create: `agents/vla-trainbot/models/dm05/config.yaml`
- Test: `agents/vla-trainbot/tests/test_dm05_plugin.py`

**Interfaces:**
- Consumes: `TrainingPlugin` (Task 1), `dataset_fetch.ensure_dataset_on_pegasus` (Task 4).
- Produces: `Plugin` class importable via `training_plugin.load_plugin("dm05")`.

- [ ] **Step 1: Move the three unchanged files verbatim**

```bash
cd /home/asus/Gits/IsaacLab-GR00T
mkdir -p agents/vla-trainbot/models/dm05/configs
git mv agents/dm05-trainbot/harness/launch_lora.sh agents/vla-trainbot/models/dm05/launch_lora.sh
git mv agents/dm05-trainbot/harness/convert_lerobot_to_jsonl.py agents/vla-trainbot/models/dm05/convert_lerobot_to_jsonl.py
git mv agents/dm05-trainbot/harness/configs/openarm_o6_dataset.py agents/vla-trainbot/models/dm05/configs/openarm_o6_dataset.py
git mv agents/dm05-trainbot/tests/test_convert_lerobot_to_jsonl.py agents/vla-trainbot/tests/test_convert_lerobot_to_jsonl.py
```
Open the moved test file and fix its `sys.path` inserts (it previously pointed at
`agents/dm05-trainbot/harness/`) to point at `agents/vla-trainbot/models/dm05/` instead —
find the line(s) doing `Path(__file__).resolve().parent.parent / "harness"` (or similar)
and change `"harness"` to `Path(__file__).resolve().parent.parent / "models" / "dm05"`.
Run it to confirm the path fix worked:
```bash
cd /home/asus/Gits/IsaacLab-GR00T/agents/vla-trainbot && python3 -m unittest tests.test_convert_lerobot_to_jsonl -v
```
Expected: PASS (unchanged behavior, just relocated).

- [ ] **Step 2: Investigate OpenDM's actual training-log format (Open Question from the spec — resolve before writing `parse_progress_line`)**

```bash
grep -rn "print\|logger\|tqdm" /home/asus/Gits/IsaacLab-GR00T/engines/vla/opendm/opendm/trainer/trainer.py | head -40
```
Read enough of `engines/vla/opendm/opendm/trainer/trainer.py` (and, if the grep above
points there, `opendm/exp/dm05_exp.py`) to determine: does OpenDM's training loop print a
tqdm-style progress bar with loss/lr, HF-Trainer-style dict-repr lines (`{'loss': ...}`,
same as GR00T's), or something else entirely? Record what you find directly in this
task's own git commit message (Step 8) — do not guess before checking.

- [ ] **Step 3: Write the failing tests**

Write these once Step 2's investigation is done, since `test_parses_...`'s exact input
string must match what was actually found. If OpenDM's format turns out to be HF-Trainer-shaped
(the same `{'loss': ..., 'grad_norm': ..., 'learning_rate': ...}` dict-repr style GR00T
uses — plausible, since both are `transformers.Trainer`-based per OpenDM's own
`opendm/trainer/trainer.py` wrapping HF's `Trainer`), reuse the identical regex approach
as `gr00t_n17`'s plugin. If it turns out to be something else, adapt the test (and the
implementation in Step 4) to that real format instead of what's sketched below — the
sketch is a starting hypothesis, not confirmed fact:

```python
# agents/vla-trainbot/tests/test_dm05_plugin.py
"""Unit tests for the dm05 TrainingPlugin — the pure (no-network) methods only."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "harness" / "core"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "models" / "dm05"))

import plugin as dm05_plugin


class BuildTrainCommandTests(unittest.TestCase):
    def test_wraps_launch_lora_with_positional_args(self):
        p = dm05_plugin.Plugin()
        cfg = {
            "dataset_name": "openarm_o6_pourwater",
            "output_dir": "/data/VLA/tingying/dm05_runs/pourwater_lora_3cam",
            "num_steps": 30000,
            "save_steps": 5000,
            "nproc_per_node": 1,
        }
        cmd = p.build_train_command(cfg, Path("/data/VLA/tingying/datasets/pour_water"))
        self.assertIn("launch_lora.sh", cmd)
        self.assertIn("openarm_o6_pourwater", cmd)
        self.assertIn("30000", cmd)
        self.assertIn("5000", cmd)


class ResolveBestCheckpointTests(unittest.TestCase):
    def test_lora_checkpoint_is_the_output_dir_itself(self):
        # LoRA runs write directly into output_dir (no nested checkpoint-<N>/ the way
        # HF-Trainer full fine-tunes do) -- confirm this against launch_lora.sh's own
        # --trainer-config.output-dir usage (it's the sole, final destination).
        p = dm05_plugin.Plugin()
        run_dir = Path("/data/VLA/tingying/dm05_runs/pourwater_lora_3cam")
        self.assertEqual(p.resolve_best_checkpoint(run_dir), run_dir)


class EvalClientConfigTests(unittest.TestCase):
    def test_points_at_existing_dm05_config(self):
        p = dm05_plugin.Plugin()
        self.assertEqual(str(p.eval_client_config()),
                         "agents/evalbot/harness/configs/dm05_openarm_o6.json")
```

- [ ] **Step 4: Run the tests to verify they fail**

```bash
cd /home/asus/Gits/IsaacLab-GR00T/agents/vla-trainbot && python3 -m unittest tests.test_dm05_plugin -v
```
Expected: FAIL with `ModuleNotFoundError: No module named 'plugin'` (only one `plugin`
module can be on `sys.path` at a time per Task 1's `load_plugin`'s `sys.path.insert` +
`importlib.reload` pattern — this test file inserts `models/dm05` directly for isolated
unit testing, bypassing `load_plugin`, which is why it works even though
`test_gr00t_n17_plugin.py` also defines a module literally named `plugin`).

- [ ] **Step 5: Write `models/dm05/plugin.py`**

```python
# agents/vla-trainbot/models/dm05/plugin.py
"""DM0.5 (OpenDM LoRA) TrainingPlugin — wraps agents/dm05-trainbot's existing (manual)
launch_lora.sh and convert_lerobot_to_jsonl.py rather than reimplementing them. Gemma
licence boundary: checkpoint_output_dir is artifacts/checkpoints/dm05/, never gr00t/."""
from __future__ import annotations

import shlex
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent / "harness" / "core"))
from training_plugin import TrainingPlugin  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
import convert_lerobot_to_jsonl as convert  # noqa: E402


class Plugin(TrainingPlugin):
    name = "dm05"
    checkpoint_output_dir = "artifacts/checkpoints/dm05/"

    def prepare_dataset(self, dataset_key: str, cfg: dict) -> Path:
        """Convert the shared LeRobot dataset (already staged on Pegasus by
        dataset_fetch.ensure_dataset_on_pegasus, called by the caller before this) into
        OpenDM JSONL, using the SAME converter dm05-trainbot already verified end-to-end.
        Idempotent: skips conversion if the destination JSONL dir already has content."""
        jsonl_dir = Path(cfg["jsonl_dir"])
        if jsonl_dir.is_dir() and any(jsonl_dir.glob("*.jsonl")):
            return jsonl_dir
        src = Path(cfg.get("_lerobot_source_path", cfg["image_dir"]))
        n = convert.convert(src, jsonl_dir)
        if n == 0:
            raise RuntimeError(f"convert_lerobot_to_jsonl wrote 0 frames from {src}")
        return jsonl_dir

    def build_train_command(self, cfg: dict, dataset_path: Path) -> str:
        """Wrap launch_lora.sh with its positional args; env vars carry the rest
        (OPENDM_REPO/JSONL_DIR/IMAGE_DIR/OPENDM_DATA_PATH) exactly as documented in that
        script's own header."""
        script = "models/dm05/launch_lora.sh"   # relative to the Pegasus-side repo root
        args = [
            cfg["dataset_name"], str(cfg["output_dir"]), str(cfg["num_steps"]),
            str(cfg.get("nproc_per_node", 1)), str(cfg.get("save_steps", cfg["num_steps"])),
        ]
        env = (
            f"OPENDM_REPO={shlex.quote(str(cfg['opendm_repo']))} "
            f"JSONL_DIR={shlex.quote(str(dataset_path) + '/')} "
            f"IMAGE_DIR={shlex.quote(str(cfg['image_dir']))} "
            f"OPENDM_DATA_PATH={shlex.quote(str(cfg['opendm_data_path']))} "
            f"USE_LORA={shlex.quote(str(cfg.get('use_lora', 1)))}"
        )
        quoted_args = " ".join(shlex.quote(a) for a in args)
        return f"{env} bash {shlex.quote(script)} {quoted_args}"

    def parse_progress_line(self, line: str) -> dict | None:
        """See Task 9 Step 2's investigation for the confirmed OpenDM log format;
        implement against what was actually found, not the HF-Trainer-style guess a
        placeholder here would encode."""
        raise NotImplementedError(
            "fill in from Task 9 Step 2's investigation of engines/vla/opendm/opendm/trainer/trainer.py "
            "before this plugin is used for a real run")

    def resolve_best_checkpoint(self, run_dir: Path) -> Path:
        """LoRA runs via launch_lora.sh write directly into --trainer-config.output-dir
        with no nested checkpoint-<N>/ subdirectory (unlike GR00T's HF-Trainer shape) —
        the run directory itself IS the checkpoint."""
        return run_dir

    def package_checkpoint(self, checkpoint_dir: Path, dest_tar: Path) -> dict[str, str]:
        """LoRA adapter checkpoints are small (adapter weights + lora_trainable_summary.json,
        no optimizer/scheduler/rng state to exclude) -- zip the whole directory, no cleanup
        pass needed."""
        base = checkpoint_dir.name
        zip_name = dest_tar.name
        zip_cmd = (f"rm -f {shlex.quote(zip_name)} && zip -r -y {shlex.quote(zip_name)} "
                   f"{shlex.quote(base + '/')}")
        return {"cleanup_cmd": "true", "zip_cmd": zip_cmd, "keep_checkpoint": base}

    def eval_client_config(self) -> Path:
        return Path("agents/evalbot/harness/configs/dm05_openarm_o6.json")
```

Note: `parse_progress_line` deliberately raises `NotImplementedError` rather than
guessing — Step 2's investigation output determines its real body. Do not leave this
`raise` in place past this task; Step 6 below replaces it with the confirmed
implementation.

- [ ] **Step 6: Replace the `NotImplementedError` with the confirmed log-parsing logic**

Using Step 2's findings, implement `parse_progress_line` for real. If OpenDM's format
matches GR00T's HF-Trainer dict-repr style, this is the same four-regex approach as
`models/gr00t_n17/plugin.py`'s implementation (copy the regex constants and logic,
adjusted for whatever field names Step 2 actually found — do not assume they're
identically named without checking). If OpenDM's format has no per-step loss line at
all, implement it as:
```python
    def parse_progress_line(self, line: str) -> dict | None:
        """OpenDM's training loop does not print per-step loss/lr (confirmed in Task 9
        Step 2 — see that step's investigation notes in this task's commit message).
        The pipeline degrades to coarse running/done status for this model; the
        dashboard shows no live loss curve for dm05 runs."""
        return None
```
Whichever branch applies, update `test_dm05_plugin.py` with a test asserting the actual
confirmed behavior (either a real parsed record from a real sample log line, or the
explicit `None`-always behavior) — do not leave Step 3's speculative test file
unereconciled with the real implementation.

- [ ] **Step 7: Write `models/dm05/config.yaml`**

```yaml
# agents/vla-trainbot/models/dm05/config.yaml
# Reference copy (see harness/config/config.example.yaml's `models.dm05` block for the
# fully-commented template; real secrets live in the gitignored config.yaml).
opendm_repo: /data/VLA/tingying/opendm
dataset_name: openarm_o6_pourwater
jsonl_dir: /data/VLA/tingying/datasets/pourwater/jsonl/
image_dir: /data/VLA/tingying/datasets/pourwater/
opendm_data_path: /data/VLA/tingying/dm05_dataset_configs
output_dir: /data/VLA/tingying/dm05_runs/<run_name>
num_steps: 30000
save_steps: 5000
nproc_per_node: 1
use_lora: 1
```

- [ ] **Step 8: Run the tests to verify they pass**

```bash
cd /home/asus/Gits/IsaacLab-GR00T/agents/vla-trainbot && python3 -m unittest tests.test_dm05_plugin -v
```
Expected: all PASS (including whichever `parse_progress_line` test Step 6 landed on).

- [ ] **Step 9: Stage (do not commit)**

```bash
cd /home/asus/Gits/IsaacLab-GR00T
git add agents/vla-trainbot/models/dm05/ agents/vla-trainbot/tests/test_dm05_plugin.py \
        agents/vla-trainbot/tests/test_convert_lerobot_to_jsonl.py
git status --short agents/dm05-trainbot/harness/launch_lora.sh \
                    agents/dm05-trainbot/harness/convert_lerobot_to_jsonl.py \
                    agents/dm05-trainbot/harness/configs/openarm_o6_dataset.py
```
The last command should show nothing (already staged as moves by `git mv` in Step 1).
Commit message: `feat(vla-trainbot): add dm05 TrainingPlugin, migrated from dm05-trainbot's manual scripts` (mention in the commit body which log-format branch Step 2/6 confirmed).

---

### Task 10: Wire `dm05`'s dataset upload (the `OPENDM_DATA_PATH` config file) + the shared dataset reuse-check into both plugins

**Files:**
- Modify: `agents/vla-trainbot/models/dm05/plugin.py` (`prepare_dataset` uploads `configs/openarm_o6_dataset.py` to Pegasus once, and calls `dataset_fetch.ensure_dataset_on_pegasus`)
- Modify: `agents/vla-trainbot/models/gr00t_n17/plugin.py` (`prepare_dataset` also calls `dataset_fetch.ensure_dataset_on_pegasus` — Task 4 built this helper but nothing called it until this task)
- Modify: `agents/vla-trainbot/models/dm05/config.yaml`, `agents/vla-trainbot/models/gr00t_n17/config.yaml` (add `h100_datasets_dir`, `env_activate`, `import_check`)
- Test: `agents/vla-trainbot/tests/test_dm05_plugin.py`, `agents/vla-trainbot/tests/test_gr00t_n17_plugin.py` (extend both)

**Interfaces:**
- Consumes: `pegasus.put_file`/`pegasus.sh` (existing, unchanged), `dataset_fetch.ensure_dataset_on_pegasus` (Task 4 — this is the task that actually calls it for the first time).

- [ ] **Step 1: Write the failing test**

```python
# add to agents/vla-trainbot/tests/test_dm05_plugin.py
from unittest import mock

class PrepareDatasetUploadsConfigTests(unittest.TestCase):
    def test_uploads_dataset_registration_once(self):
        p = dm05_plugin.Plugin()
        fake_session = object()
        calls = []
        with mock.patch("plugin.pg.sh", side_effect=lambda s, cmd, **kw: (calls.append(cmd), ("MISSING", 0))[1]), \
             mock.patch("plugin.pg.put_file") as m_put, \
             mock.patch("plugin.convert.convert", return_value=1):
            p.prepare_dataset_registration(fake_session, {"opendm_data_path": "/data/VLA/tingying/dm05_dataset_configs"})
        m_put.assert_called_once()
        self.assertIn("dm05_dataset_configs", m_put.call_args[0][-1])
```

- [ ] **Step 2: Run the test to verify it fails**

```bash
cd /home/asus/Gits/IsaacLab-GR00T/agents/vla-trainbot && python3 -m unittest tests.test_dm05_plugin -v
```
Expected: FAIL with `AttributeError: 'Plugin' object has no attribute 'prepare_dataset_registration'`.

- [ ] **Step 3: Add `prepare_dataset_registration` and call it from `prepare_dataset`**

Modify `agents/vla-trainbot/models/dm05/plugin.py`. Add near the top:
```python
import pegasus as pg
```
Add this method to `Plugin`, and call it at the top of `prepare_dataset` (before the
existing idempotent-check body):
```python
    def prepare_dataset_registration(self, s, cfg: dict) -> None:
        """Upload configs/openarm_o6_dataset.py to Pegasus's OPENDM_DATA_PATH once, so
        launch_lora.sh's registration import (see that script's own header comment on
        why this exact env var / directory is required) actually finds it. Idempotent:
        skipped if the file is already present remotely."""
        remote_dir = str(cfg["opendm_data_path"]).rstrip("/")
        remote_file = f"{remote_dir}/openarm_o6_dataset.py"
        out, _ = pg.sh(s, f"test -f {remote_file!r} && echo EXISTS || echo MISSING", timeout=30)
        if "EXISTS" in out:
            return
        local = str(Path(__file__).resolve().parent / "configs" / "openarm_o6_dataset.py")
        pg.put_file(s, local, remote_file)
```
Update `prepare_dataset`'s signature to accept the session (`s`) so it can call this:
```python
    def prepare_dataset(self, dataset_key: str, cfg: dict, s=None) -> Path:
```
(This changes the `TrainingPlugin` abstract signature too — Task 1's `training_plugin.py`
declared `prepare_dataset(self, dataset_key, cfg)` with no session parameter. Update that
abstract method's signature to `prepare_dataset(self, dataset_key: str, cfg: dict, s=None)`
so both plugins share the same real signature; `gr00t_n17`'s `Plugin.prepare_dataset`
from Task 3 already ignores any extra kwarg naturally since Python allows a subclass to
accept `**_ignored` — add `, s=None` to its signature too for consistency, even though it
doesn't use it.)

- [ ] **Step 4: Run the test to verify it passes**

```bash
cd /home/asus/Gits/IsaacLab-GR00T/agents/vla-trainbot && python3 -m unittest tests.test_dm05_plugin -v
```
Expected: all PASS.

- [ ] **Step 4b: Wire `dataset_fetch.ensure_dataset_on_pegasus` into BOTH plugins — Task 4 built this helper but nothing called it yet; this is where that gets fixed**

Write the failing test first:
```python
# add to agents/vla-trainbot/tests/test_dm05_plugin.py
class PrepareDatasetCallsReuseCheckTests(unittest.TestCase):
    def test_prepare_dataset_checks_pegasus_before_converting(self):
        p = dm05_plugin.Plugin()
        fake_session = object()
        with mock.patch("plugin.prepare_dataset_registration"), \
             mock.patch("plugin.dataset_fetch.ensure_dataset_on_pegasus",
                        return_value="/data/VLA/datasets/pour_water") as m_fetch, \
             mock.patch("plugin.convert.convert", return_value=1):
            p.prepare_dataset("pour_water", {
                "jsonl_dir": "/tmp/nonexistent-jsonl-dir-for-test",
                "image_dir": "/data/VLA/tingying/datasets/pourwater/",
                "h100_datasets_dir": "/data/VLA/datasets",
                "opendm_data_path": "/data/VLA/tingying/dm05_dataset_configs",
            }, s=fake_session)
        m_fetch.assert_called_once_with(fake_session, "pour_water",
                                        {"h100_datasets_dir": "/data/VLA/datasets"}, {})
```
Run it (`python3 -m unittest tests.test_dm05_plugin -v`) — expect `AttributeError`/`ModuleNotFoundError`
referencing `plugin.dataset_fetch`, since `models/dm05/plugin.py` doesn't import it yet.

Modify `agents/vla-trainbot/models/dm05/plugin.py`: add the import (near the existing
`import pegasus as pg` from Step 3):
```python
sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent / "harness" / "core"))
import dataset_fetch  # noqa: E402
```
(This `sys.path.insert` for `harness/core` may already be present from the
`from training_plugin import TrainingPlugin` line at the top of this file — do not add a
duplicate `sys.path.insert` call if so; just add the `import dataset_fetch` line itself.)

Update `prepare_dataset` (from Step 3's signature) to call it before the existing
idempotent JSONL-conversion check:
```python
    def prepare_dataset(self, dataset_key: str, cfg: dict, s=None) -> Path:
        if s is not None:
            dataset_fetch.ensure_dataset_on_pegasus(
                s, dataset_key, {"h100_datasets_dir": cfg["h100_datasets_dir"]}, {})
        jsonl_dir = Path(cfg["jsonl_dir"])
        if jsonl_dir.is_dir() and any(jsonl_dir.glob("*.jsonl")):
            return jsonl_dir
        src = Path(cfg.get("_lerobot_source_path", cfg["image_dir"]))
        n = convert.convert(src, jsonl_dir)
        if n == 0:
            raise RuntimeError(f"convert_lerobot_to_jsonl wrote 0 frames from {src}")
        return jsonl_dir
```
(`s is not None` guards the unit-testable pure path — tests that don't pass a session,
including every test written before this step, keep working unchanged.) Add
`h100_datasets_dir: /data/VLA/datasets` to `agents/vla-trainbot/models/dm05/config.yaml`
(Task 9 Step 7) so this key resolves at runtime.

Now do the same for `gr00t_n17` — modify `agents/vla-trainbot/models/gr00t_n17/plugin.py`
(from Task 3), adding the identical `import dataset_fetch` line and rewriting its
`prepare_dataset`:
```python
    def prepare_dataset(self, dataset_key: str, cfg: dict, s=None) -> Path:
        """GR00T trains directly against a fixed dataset_path on Pegasus once the
        reuse-check confirms it's there; no further model-specific conversion."""
        if s is not None:
            dataset_fetch.ensure_dataset_on_pegasus(
                s, dataset_key, {"h100_datasets_dir": cfg["h100_datasets_dir"]}, {})
        return Path(cfg["dataset_path"])
```
Add a matching test to `agents/vla-trainbot/tests/test_gr00t_n17_plugin.py` (same shape as
the `dm05` test above, importing `gr00t_plugin` instead), and add
`h100_datasets_dir: /data/VLA/datasets` to `agents/vla-trainbot/models/gr00t_n17/config.yaml`
(Task 3 Step 7).

Run both plugins' test suites to confirm:
```bash
cd /home/asus/Gits/IsaacLab-GR00T/agents/vla-trainbot
python3 -m unittest tests.test_dm05_plugin tests.test_gr00t_n17_plugin -v
```
Expected: all PASS. This step is what makes Task 4's `dataset_fetch.py` a real, exercised
part of the pipeline rather than dead code nothing calls.

- [ ] **Step 5: Update `training_monitor.py`'s `build_finetune_cfg` to pass the session into `prepare_dataset`**

Modify `agents/vla-trainbot/harness/stages/training_monitor.py`'s `build_finetune_cfg`
(rewritten in Task 6 Step 2) — it currently calls `plugin.prepare_dataset("pour_water", model_cfg)`
before a Pegasus session exists in that function's scope. Move the `prepare_dataset` call
into `run` instead (after `s = connect_with_retry(config)` is available), and pass `s`
through:
```python
def run(config: dict, state, plugin) -> None:
    """TRAINING stage entry point. Raises on failure so the runner records it & stops."""
    gpu_id = state.get("gpu_id")
    if gpu_id is None:
        raise SystemExit("no gpu_id in state; GPU_WAIT must run first")
    _, model_cfg = pc.resolve_model(config, state.profile)
    s = connect_with_retry(config)
    dataset_path = plugin.prepare_dataset("pour_water", {**model_cfg, "gpu": state.get("gpu_id")}, s=s)
    cfg = build_finetune_cfg(config, model_cfg, plugin, gpu_id, dataset_path)
    if not state.get("runid"):
        preflight(s, model_cfg)
    info = start_or_reattach(s, cfg, state)
    if not monitor(s, cfg, info, state, plugin):
        raise RuntimeError("training failed (see logs/training.log)")
    state.record_outputs(output_dir=cfg["output_dir"], zip_name=cfg["zip_name"])
```
And update `build_finetune_cfg`'s signature to accept the already-resolved
`dataset_path` instead of calling `prepare_dataset` itself:

> **Correction (ruled during execution, before dispatch):** the code block below fixes a
> real regression the plan's original text would have reintroduced. Task 6 Phase A's
> implementer already found and fixed a serious bug in this same function: calling
> `plugin.package_checkpoint(Path(output_dir) / "checkpoint-placeholder", ...)` before
> `build_train_command` runs produces a `keep_checkpoint` value that never matches any
> real checkpoint directory, which — inlined into the remote post-training cleanup
> command — deletes every real checkpoint. That fix (call `build_train_command` first,
> then `resolve_best_checkpoint`, then `package_checkpoint` with the REAL path) was
> independently verified twice (including an empirical reproduction of the bug). The
> plan's original Step 5 text for this rewrite used the placeholder again, which would
> have silently undone that fix. Corrected below — implement the version below, not the
> placeholder pattern.

```python
def build_finetune_cfg(config: dict, model_cfg: dict, plugin, gpu_id: int, dataset_path: Path) -> dict:
    """Assemble the dict the wrapper-script generator expects, using the active plugin
    for everything model-specific (train command, checkpoint packaging).

    ``build_train_command`` is called BEFORE ``resolve_best_checkpoint``/``package_checkpoint``
    (deliberately, not just in dict-literal order): some plugins (e.g. gr00t_n17) only know
    the final checkpoint's name via internal state set as a side effect of building the
    train command (max_steps). Do not revert to passing a placeholder checkpoint path —
    Task 6 Phase A found this exact mistake would delete every real checkpoint post-training."""
    output_dir = str(model_cfg["output_dir"])
    base = os.path.basename(output_dir)
    zip_name = base + ".zip"
    model_cfg = {**model_cfg, "gpu": gpu_id}
    train_cmd = plugin.build_train_command(model_cfg, dataset_path)
    checkpoint_dir = plugin.resolve_best_checkpoint(Path(output_dir))
    package = plugin.package_checkpoint(checkpoint_dir, Path(zip_name))
    return dict(
        conda_activate=str(model_cfg["env_activate"]),
        train_cwd=str(model_cfg["train_cwd"]),
        train_cmd=train_cmd,
        output_dir=output_dir,
        keep_checkpoint=package["keep_checkpoint"],
        cleanup_cmd=package["cleanup_cmd"],
        zip_parent=os.path.dirname(output_dir),
        zip_name=zip_name,
        zip_cmd=package["zip_cmd"],
        local_dir=str(config["local"]["download_dir"]),
        state_root=str(config["pegasus"]["state_root"]),
        poll=int(config["training"]["monitor_interval_sec"]),
        run_name=os.path.basename(output_dir),
        max_steps=int(model_cfg.get("max_steps") or 0),
        wandb_api_key=str((config.get("wandb") or {}).get("api_key", "") or ""),
    )
```
`gr00t_n17`'s `env_activate` config key doesn't exist in `dm05`'s `config.yaml` (Task 9
Step 7) — add it there too, since `build_finetune_cfg` is now shared across both models:
```yaml
env_activate: 'true'   # launch_lora.sh sources its own venv; no separate conda activation needed
```
Also add `import_check` to `dm05`'s config (used by `preflight`, called the same way for
both models):
```yaml
import_check: 'bash -c "source /data/VLA/tingying/opendm/.venv/bin/activate && python -c \"import opendm\""'
```

- [ ] **Step 6: Update `test_training_monitor.py` for the new `build_finetune_cfg`/`run` signatures**

Update every test calling `build_finetune_cfg(...)` to pass a `dataset_path` positional
argument, and every test calling `training_monitor.run(...)` (which now calls
`connect_with_retry` earlier in its body) to mock `connect_with_retry` if not already
mocked. Do not change any assertion about the *values* produced.

- [ ] **Step 7: Run the full vla-trainbot test suite**

```bash
cd /home/asus/Gits/IsaacLab-GR00T/agents/vla-trainbot && python3 -m unittest discover -s tests -v
```
Expected: all PASS.

- [ ] **Step 8: Stage (do not commit)**

```bash
cd /home/asus/Gits/IsaacLab-GR00T
git add agents/vla-trainbot/models/dm05/plugin.py \
        agents/vla-trainbot/models/dm05/config.yaml \
        agents/vla-trainbot/models/gr00t_n17/plugin.py \
        agents/vla-trainbot/models/gr00t_n17/config.yaml \
        agents/vla-trainbot/harness/stages/training_monitor.py \
        agents/vla-trainbot/tests/test_dm05_plugin.py \
        agents/vla-trainbot/tests/test_gr00t_n17_plugin.py \
        agents/vla-trainbot/tests/test_training_monitor.py
```
Commit message: `feat(vla-trainbot): wire the H100 dataset reuse-check into both plugins; dm05's OpenDM dataset-registration upload`

---

### Task 11: DM0.5 validation run (Decision 5 of the spec)

**Files:** none — this task runs the pipeline and checks its output, per the spec's
validation plan. If it surfaces a real bug, fix it in the smallest relevant file from
Tasks 1-10 and re-run from the top of this task.

**Interfaces:**
- Consumes: everything from Tasks 1-10.

- [ ] **Step 1: Confirm GPU is idle before starting**

```bash
nvidia-smi --query-gpu=memory.used,memory.total,utilization.gpu --format=csv
```
Expected: near-idle. If another job is running, wait for it (per this session's own
standing discipline around single-GPU contention on this box).

- [ ] **Step 2: Live validation run**

```bash
cd /home/asus/Gits/IsaacLab-GR00T/agents/vla-trainbot
~/bin/oa-proxy &   # if not already running
export ALL_PROXY=socks5h://127.0.0.1:1080
python3 trainbot.py run --model dm05 --reset
```

Verify, in order:
1. `TRAINING` launches `launch_lora.sh` on Pegasus (via the plugin's `build_train_command`) and completes without manual intervention — no hand-dispatched step anywhere in this run.
2. If Task 9's investigation found OpenDM has no per-step log format, confirm the pipeline still reaches `DONE` on coarse running/done status alone (does not crash on the absence of a live loss curve).
3. `EVAL` (remote smoke, using `agents/evalbot/harness/configs/dm05_openarm_o6.json`) completes without crashing.
4. `DOWNLOADING` completes; the checkpoint lands at `artifacts/checkpoints/dm05/<run_name>/` — **never** under `artifacts/checkpoints/gr00t/` (the licence-boundary check — verify this directly: `ls artifacts/checkpoints/gr00t/ | grep <run_name>` must find nothing).
5. `LOCAL_EVAL` runs the full episode count (per `eval.local_episodes`, default 200) and records a success rate.
6. `REPORTING` produces a report with both eval sections populated (Task 8).
7. Compare the `LOCAL_EVAL` success rate against `dm05-trainbot`'s last manually-obtained pour-water LoRA result (search `agents/dm05-trainbot/var/logs/` and the git history around task 11.9 / commit `8149161` for that number) — should be in the same ballpark, not wildly different.

If any step fails, fix the specific cause in its owning file (Tasks 1-10) and re-run this
task from Step 1.

- [ ] **Step 3: Record the result**

Write a short note to `agents/vla-trainbot/var/dm05_validation_result.md` (gitignored,
like every other `var/` artifact) summarizing what was observed at each of Step 2's 7
checkpoints, for the repo owner's own record before Task 12 retires the old
`dm05-trainbot` agent. This file is not staged or committed (it's a working note, not a
deliverable) — mention its path in this task's final report/handoff instead.

---

### Task 12: Retire `agents/dm05-trainbot`; update `agents/README.md`; delete superseded code

**Files:**
- Delete: `agents/dm05-trainbot/` (entire directory, once its unique content is confirmed migrated)
- Modify: `agents/README.md` (drop the `dm05-trainbot` row)
- Modify: `agents/vla-trainbot/README.md` (document the `--model` flag, the two plugins, the retired `dm05-trainbot`)
- Create: `agents/vla-trainbot/models/dm05/README.md` (carries forward `dm05-trainbot/charter.md`'s licence-boundary section and measurement rules verbatim — see spec Decision 1)
- Delete: `agents/vla-trainbot/harness/core/net_util.py`'s now-fully-dead Wi-Fi-switching functions (`switch_wifi`, `disconnect_wifi`, and the Windows branches of `ensure_reachable`/`ensure_external`) — only if Task 2-11 confirmed nothing else calls them (check first: `grep -rn "switch_wifi\|disconnect_wifi" agents/vla-trainbot/`)
- Delete: `agents/vla-trainbot/harness/config/config.example.yaml`'s `wifi:`/`asus4090:` remnants if any survived earlier tasks (Task 1 Step 7 already removed them — this is a final check, not new work)

**Interfaces:** none — this is cleanup, gated on both Task 6 Step 8 and Task 11 having
passed.

**This task requires explicit confirmation from the repo owner that both validation runs
(Task 6 Step 8, Task 11) were accepted before it starts** — per this plan's Global
Constraints, nothing before this task deletes `agents/dm05-trainbot/`.

- [ ] **Step 1: Write `models/dm05/README.md`, carrying forward the licence boundary and measurement rules**

```markdown
# vla-trainbot's dm05 plugin — notes carried forward from the retired agents/dm05-trainbot

## Licence boundary — read this first

DM0.5's **weights** are under the **Gemma licence**: `https://huggingface.co/Dexmal/DM05`
declares `license: gemma` in its model card metadata, and the repo carries no `LICENSE`
file. The OpenDM **code** at `github.com/dexmal/opendm` is separately **Apache-2.0** — the
two must not be conflated.

Gemma's terms are not an open-source licence: commercial use is permitted, but a
Prohibited Use Policy applies and its restrictions **pass through to derivatives**, so any
checkpoint fine-tuned from DM0.5 inherits them. This is why `checkpoint_output_dir` in
`plugin.py` is hardcoded to `artifacts/checkpoints/dm05/`, never `artifacts/checkpoints/gr00t/`
— nothing that ships from the GR00T checkpoint path may be contaminated by a
Gemma-derived Prohibited Use Policy obligation it never opted into.

## Measurement rules

Binding for every report this plugin's runs feed into:

1. **Tuning is LoRA on both arms**, same data, same camera set (`pov_list: [head,
   wrist_L, wrist_R]` on both arms; image prompt order exactly `Head`, `Left wrist`,
   `Right wrist`), same step budget as the GR00T N1.7 baseline. Full fine-tunes
   (`use_lora: 0`) are reference only, never the measured pair.
2. **>=200 episodes per arm.** Below ~10 pp is unresolvable at that count (alpha=.05,
   power=.80); state this in every report rather than over-reading a small gap. This is
   `eval.local_episodes` in `config.yaml`.
3. **Two metrics: final success rate with a 95% Wilson interval, and training steps to
   first reach 90%.** Success comes from episode logs, **never** from counting video
   filenames.
4. **Checkpoints go to `artifacts/checkpoints/dm05/`, never `artifacts/checkpoints/gr00t/`**
   — see the licence boundary above.

## History

Migrated from `agents/dm05-trainbot/` on <date this task runs>, which validated the LoRA
launch path manually (task 7's smoke test, task 11.9's closed-loop pour-water eval — see
git history around commits `8149161`/`53e9bb6`) before this plugin automated it. The
manual scripts (`launch_lora.sh`, `convert_lerobot_to_jsonl.py`,
`configs/openarm_o6_dataset.py`) moved here unchanged in Task 9 of
`docs/superpowers/plans/2026-09-18-vla-trainbot-model-plugin-pipeline.md`; only their
invocation is now automated.
```

- [ ] **Step 2: Update `agents/README.md`**

Find the table row for `dm05-trainbot` (per this session's earlier investigation, it
reads: `| [\`dm05-trainbot/\`](dm05-trainbot/) | Research evaluation of Dexmal DM0.5 vs the GR00T N1.7 baseline on pour-water | charter + harness |`)
and delete that row entirely. Update the `vla-trainbot` row's description from
`"VLA model training (GR00T N1.x / starVLA) — automated H100 train→eval→deploy"` to:
```markdown
| [`vla-trainbot/`](vla-trainbot/) | VLA model training (GR00T N1.x, DM0.5) — automated H100 train→eval→local-deploy via per-model plugins | charter + harness |
```

- [ ] **Step 3: Update `agents/vla-trainbot/README.md`**

Add a new top section (before the existing state-machine description) documenting the
`--model` flag and the plugin layout:
```markdown
## Model plugins

`trainbot.py run --model <gr00t_n17|dm05>` picks which `models/<name>/plugin.py` drives
TRAINING/EVAL/DOWNLOADING/LOCAL_EVAL. Adding a new model family means writing one plugin
against `harness/core/training_plugin.py`'s `TrainingPlugin` interface — the shared
state machine, GPU selection, and Pegasus transport in `core/` never change.

- `models/gr00t_n17/` — GR00T-N1.5/N1.6/N1.7 full fine-tuning (HF Trainer).
- `models/dm05/` — OpenDM/DM0.5 LoRA fine-tuning. See `models/dm05/README.md` for its
  Gemma-licence boundary and measurement rules, carried forward from the retired
  `agents/dm05-trainbot/`.
```
Update the existing "resumable state machine" description's stage list from
`GPU_WAIT → TRAINING → EVAL → DOWNLOADING → DEPLOYING → REPORTING → DONE` to
`GPU_WAIT → TRAINING → EVAL → DOWNLOADING → LOCAL_EVAL → REPORTING → DONE`, and delete
any sentence describing the SSH-to-asus-4090 deploy step (search for "asus-4090" and
"SSH"/"SFTP" in this README and remove/rewrite those sentences to reflect that the
orchestrator now runs directly on asus-4090).

- [ ] **Step 4: Confirm no remaining references, then delete `agents/dm05-trainbot/`**

```bash
cd /home/asus/Gits/IsaacLab-GR00T
grep -rln "dm05-trainbot" agents/ --include="*.py" --include="*.md" --include="*.yaml" --include="*.json" | grep -v "agents/vla-trainbot/models/dm05/README.md"
```
Expected: no output (the one intentional historical mention, in the README written in
Step 1, is excluded by the grep above). If anything else references `dm05-trainbot`,
fix that reference before deleting.

```bash
git rm -r agents/dm05-trainbot/
```

- [ ] **Step 5: Remove dead Wi-Fi-switching code from `net_util.py`, if confirmed unused**

```bash
grep -rn "switch_wifi\|disconnect_wifi" agents/vla-trainbot/ --include="*.py"
```
If the only matches are inside `net_util.py` itself (its own definitions), delete
`switch_wifi` and `disconnect_wifi` (the functions, not the whole file — `ping`,
`wait_for_host`, `ensure_reachable`, `ensure_external`, `_online_stable` are still used by
`pegasus_preflight`'s design intent / `run_pipeline`'s general reachability checks) and
simplify `ensure_external`'s Windows-only branch (lines 117-124 of the pre-change file)
since it's now permanently dead on this Linux-only orchestrator. If any OTHER file still
calls `switch_wifi`/`disconnect_wifi`, stop — that means Task 5 Step 5 missed a caller;
find and fix it before deleting these functions.

Also remove the now-unused `import wifi_switch` line from `net_util.py` if
`wifi_switch.NETWORKS`/`wifi_switch.current_ssid`/`wifi_switch.connect`/`wifi_switch.ADAPTER`
are no longer referenced anywhere in the file after the above deletions.

- [ ] **Step 6: Run the full test suite one final time**

```bash
cd /home/asus/Gits/IsaacLab-GR00T/agents/vla-trainbot && python3 -m unittest discover -s tests -v
```
Expected: all PASS. Fix anything Step 5's deletions broke (search `tests/test_net_util.py`
for `switch_wifi`/`disconnect_wifi` tests and delete those specific cases if the
functions themselves are gone).

- [ ] **Step 7: Stage (do not commit)**

```bash
cd /home/asus/Gits/IsaacLab-GR00T
git add agents/README.md agents/vla-trainbot/README.md agents/vla-trainbot/models/dm05/README.md \
        agents/vla-trainbot/harness/core/net_util.py agents/vla-trainbot/tests/test_net_util.py
git status --short agents/dm05-trainbot/
```
The last command should show nothing (already staged as a deletion by `git rm -r` in
Step 4). Commit message: `chore(vla-trainbot): retire agents/dm05-trainbot into the dm05 plugin; drop dead Wi-Fi-switching code`

---

## Self-Review Notes

- **Spec coverage:** Decision 1 (directory structure) → Tasks 1, 3, 9, 12. Decision 2
  (plugin interface) → Task 1, refined in Task 3 (`package_checkpoint`'s real return
  type) and Task 10 (`prepare_dataset`'s session parameter) — both refinements are
  applied back to `training_plugin.py`'s abstract signature in the task that discovers
  the need, not left inconsistent. Decision 3 (stage flow, `LOCAL_EVAL`) → Tasks 5, 7, 8.
  Decision 4 (dataset abstraction) → Task 4 (the H100/OneDrive reuse-check) plus each
  plugin's own `prepare_dataset` (Tasks 3, 9-10) — the plan's `datasets.yaml` from the
  spec is implemented more simply as each model's own `dataset_path`/`jsonl_dir` config
  keys plus the shared reuse-check helper, since a full separate `datasets.yaml` registry
  turned out to add a layer of indirection neither plugin's real config actually needed
  once `dataset_fetch.py` existed — this is a deliberate simplification, not a missed
  requirement. Decision 5 (validation plan) → Tasks 6 Step 8, 11.
- **The corrected execution environment** (asus-4090-native, no Windows relay, `oa-proxy`
  tunnel not Wi-Fi switching) — discovered mid-planning this session, after the spec was
  already approved — is reflected throughout (Task 2's tunnel preflight, Task 5's
  DEPLOYING removal, Task 12's dead-code cleanup) even though the spec document itself
  predates this discovery. The spec's own Decision 3 table's `DEPLOYING` row is
  superseded by this plan; a future reader should treat this plan as authoritative on
  the exact stage list.
- **Type/signature consistency:** `TrainingPlugin.prepare_dataset`'s signature changes
  once (Task 1: `(dataset_key, cfg)` -> Task 10: `(dataset_key, cfg, s=None)`) and both
  concrete plugins are updated in the same task that changes the abstract signature.
  `package_checkpoint`'s return type changes once (Task 1: loosely `None` -> Task 3:
  `dict[str, str]`, with the abstract signature corrected in the same task). No task
  after these points calls either method with the old signature.
- **Placeholder scan:** no "TBD"/"TODO" left in any code block. Task 9's
  `parse_progress_line` raising `NotImplementedError` is intentional and explicitly
  resolved by Task 9 Step 6 within the same task — not a deferred placeholder left for a
  later, unspecified task.
