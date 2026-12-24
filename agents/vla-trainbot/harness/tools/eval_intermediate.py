#!/usr/bin/env python3
"""Evaluate an intermediate DiT4DiT checkpoint on asus-4090 while training keeps going on
Pegasus.

    python agents/vla-trainbot/harness/tools/eval_intermediate.py \\
        --model fluxvla_dit4dit --step 70000 [--episodes 100] [--no-eval]
    python agents/vla-trainbot/harness/tools/eval_intermediate.py \\
        --model fluxvla_dit4dit_v2 --step 8000 --no-eval

--model picks the eval template (hence the evalbot backend JSON -> overlay config) and the tag
(MODEL_EVAL_PROFILES): fluxvla_dit4dit -> fluxvla_dit4dit_pourwater_eval_config.yaml,
fluxvla_dit4dit_step<step>_clean; fluxvla_dit4dit_v2 -> fluxvla_dit4dit_v2_pourwater_eval_config.yaml,
fluxvla_dit4dit_v2_step<step>_clean. Any other model fails before Pegasus is contacted.

Run from the repo root with ALL_PROXY=socks5h://127.0.0.1:1080 (so pegasus.py can reach
Pegasus through the oa-proxy SOCKS tunnel) and the interpreter .venv-pegasus/bin/python.

What it does:
  1. Unless --no-eval, refuses to start if another process already owns the local GPU
     (checked up front and again right before run_eval.py). --no-eval never touches the
     local GPU, so the guard is skipped.
  2. Reads the --model block of harness/config/config.yaml for the live run's output_dir.
  3. On Pegasus, finds checkpoints/step-<step>-*.safetensors (a missing or ambiguous match is
     an error listing the steps that ARE present -- max_keep_ckpts evicts old saves), slims it
     on CPU with engines/vla/fluxvla_openarm/tools/slim_dit4dit_checkpoint.py and copies
     dataset_statistics.json next to it under <run>/eval_step<step>/. The slim runs detached
     (it can outlast the Jupyter call) and is polled via an exit-status marker in its log.
  4. Downloads both files (sha256-verified, resumable) to
     artifacts/checkpoints/fluxvla/dit4dit/<run>_step<step>/, then removes the ~5 GB Pegasus
     staging dir (that disk also holds the live run's checkpoints).
  5. Writes a one-run eval YAML pointing at the local checkpoint to
     agents/evalbot/var/eval/intermediate/.
  6. Unless --no-eval: runs evalbot's run_eval.py (windowed, SOCKS proxy vars stripped),
     checks the combined log has episodes (run_eval.py can swallow a server crash and still
     exit 0), and prints the Wilson-interval line.

Never touches agents/vla-trainbot/var/pipeline_state.json (owned by the live pipeline).
"""
from __future__ import annotations

import argparse
import os
import re
import shlex
import subprocess
import sys
import time
from pathlib import Path

import yaml

_HERE = Path(__file__).resolve()
HARNESS_DIR = _HERE.parent.parent                       # agents/vla-trainbot/harness
CORE_DIR = HARNESS_DIR / "core"
VLA_TRAINBOT_DIR = HARNESS_DIR.parent                   # agents/vla-trainbot
TOOLS_COMMON_DIR = VLA_TRAINBOT_DIR.parent / "shared" / "tools" / "common"
EVALBOT_HARNESS_DIR = VLA_TRAINBOT_DIR.parent / "evalbot" / "harness"
for _p in (CORE_DIR, TOOLS_COMMON_DIR, EVALBOT_HARNESS_DIR):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import pipeline_config as pc                            # noqa: E402
from pipeline_paths import REPO_ROOT                     # noqa: E402
import pegasus as pg                                     # noqa: E402

# --------------------------------------------------------------------------- constants
SLIM_TOOL_REL = "engines/vla/fluxvla_openarm/tools/slim_dit4dit_checkpoint.py"
FLUXVLA_VENV_PYTHON_REL = "engines/vla/FluxVLA/.venv/bin/python"
STAGE_PREFIX = "eval_step"
DONE_MARKER = "EVAL_INTERMEDIATE_SLIM_DONE"
ERROR_PREFIX = "ERROR: no checkpoint for step"
MULTI_MATCH_PREFIX = "ERROR: multiple checkpoints matched step"
RC_MARKER_RE = re.compile(r"EVAL_INTERMEDIATE_RC=(-?\d+)")
EVAL_TEMPLATE_REL = "agents/evalbot/harness/configs/fluxvla_dit4dit_pourwater_eval_config.yaml"
# Each template's run `config:` selects that model's backend JSON and overlay config.
MODEL_EVAL_PROFILES = {
    "fluxvla_dit4dit": EVAL_TEMPLATE_REL,
    "fluxvla_dit4dit_v2":
        "agents/evalbot/harness/configs/fluxvla_dit4dit_v2_pourwater_eval_config.yaml",
}
LOCAL_CKPT_ROOT_REL = "artifacts/checkpoints/fluxvla/dit4dit"
EVAL_YAML_DIR_REL = "agents/evalbot/var/eval/intermediate"
DEFAULT_LOGDIR_REL = "agents/evalbot/var/eval/logs"   # fallback only; real value read from the
                                                       # generated YAML's defaults.logdir
ISAACLAB_PYTHON = "/home/asus/miniforge3/envs/env_isaaclab/bin/python"

# Neither conda env has pysocks, so pegasus.py's SOCKS proxy must not leak into run_eval.py or
# its policy server (InvalidSchema). Mirrors stages/local_eval.py's _PROXY_ENV_KEYS without
# importing that heavier module.
_PROXY_ENV_KEYS = (
    "ALL_PROXY", "all_proxy", "HTTP_PROXY", "http_proxy", "HTTPS_PROXY", "https_proxy",
)


def _no_proxy_env() -> dict:
    return {k: v for k, v in os.environ.items() if k not in _PROXY_ENV_KEYS}


# --------------------------------------------------------------------------- pure helpers
def stage_dir(run_dir: str, step: int) -> str:
    """The Pegasus staging dir <run_dir>/eval_step<step>."""
    return f"{str(run_dir).rstrip('/')}/{STAGE_PREFIX}{int(step)}"


def step_ckpt_glob(step: int) -> str:
    """Shell glob matching ONLY the safetensors checkpoint for `step` -- never its sibling
    `.pt` optimizer-state file (different extension, so no separate filter is needed)."""
    return f"step-{int(step):06d}-*.safetensors"


def _eval_profile(model: str) -> str:
    try:
        return MODEL_EVAL_PROFILES[model]
    except KeyError:
        raise SystemExit(f"eval_intermediate: no eval template for model {model!r} "
                         f"(supported: {', '.join(sorted(MODEL_EVAL_PROFILES))})") from None


def eval_template_rel(model: str) -> str:
    """Repo-relative one-run eval YAML template for `model` (SystemExit if unsupported)."""
    return _eval_profile(model)


def eval_tag(model: str, step: int) -> str:
    """Run tag / save_id: fluxvla_dit4dit_step<step>_clean or fluxvla_dit4dit_v2_step<step>_clean."""
    _eval_profile(model)  # validate the model before creating its tag
    return f"{model}_step{int(step)}_clean"


def build_remote_slim_cmd(run_dir: str, step: int, ws: str) -> str:
    """A remote shell command that (re)creates the staging dir and log, then launches the slim
    detached (setsid nohup ... &).

    The staging dir must exist first because the `> <stage>/slim.log` redirect is opened by the
    outer shell; if it fails the job never starts yet the launch still exits 0. The old log is
    removed so a stale DONE marker cannot be misread. The detached job finds the step's
    checkpoint (a missing or multiple match is an error that lists the steps present), slims it
    with the FluxVLA venv's CPU-only python and copies dataset_statistics.json. Its exit status
    is always logged as `EVAL_INTERMEDIATE_RC=<n>`, so a crash that prints nothing still ends
    the caller's poll."""
    run_dir = str(run_dir).rstrip("/")
    step = int(step)
    q = shlex.quote
    python = f"{ws}/{FLUXVLA_VENV_PYTHON_REL}"
    tool = f"{ws}/{SLIM_TOOL_REL}"
    stage = stage_dir(run_dir, step)
    glob = step_ckpt_glob(step)
    # A function so the error paths can `return` -- `exit` would also skip the RC marker echo.
    inner = (
        f"src=$(ls checkpoints/{glob} 2>/dev/null); "
        f"n=$(printf '%s\\n' \"$src\" | grep -c .); "
        f"if [ -z \"$src\" ]; then "
        f"echo \"{ERROR_PREFIX} {step}; available steps:\"; "
        f"ls checkpoints/step-*.safetensors 2>/dev/null | "
        f"sed -E 's#.*/step-0*([0-9]+)-.*#\\1#' | sort -un; "
        f"return 1; "
        f"elif [ \"$n\" -gt 1 ]; then "
        f"echo \"{MULTI_MATCH_PREFIX} {step}: $src\"; "
        f"return 1; "
        f"fi; "
        f"CUDA_VISIBLE_DEVICES= {q(python)} {q(tool)} \"$src\" "
        f"{q(stage + '/checkpoints/slim-latest.safetensors')} && "
        f"cp {q('dataset_statistics.json')} {q(stage + '/dataset_statistics.json')} && "
        f"echo {DONE_MARKER}"
    )
    body = f"_ei_slim() {{ {inner}; }}; _ei_slim; echo \"EVAL_INTERMEDIATE_RC=$?\""
    log_path = q(f"{stage}/slim.log")
    # Background only the launch, not the whole `cd && mkdir && ...` chain: a trailing `&` on
    # the chain forks one subshell that keeps the caller's stdout pipe open until the slim
    # finishes, so pg.sh would block for the entire slim.
    launch = f"setsid nohup bash -c {q(body)} > {log_path} 2>&1 < /dev/null &"
    return (f"cd {q(run_dir)} && mkdir -p {q(stage)}/checkpoints && rm -f {log_path} && "
            f"{{ {launch} }}")


def build_remote_cleanup_cmd(run_dir: str, step: int) -> str:
    """`rm -rf` for exactly `<run_dir>/eval_step<step>` -- the only path this tool ever deletes
    on Pegasus, and only after both downloads verify."""
    return f"rm -rf {shlex.quote(stage_dir(run_dir, step))}"


def build_eval_yaml(template_text: str, tag: str, ckpt_path: str,
                    config_dir: Path | None = None) -> str:
    """The template's one-run eval YAML retargeted at an intermediate checkpoint: `defaults:` /
    `env:` carry over verbatim and `runs:` becomes one run with `checkpoint: ckpt_path` and
    tag/save_id `tag`.

    `config_dir` (the template's directory) makes a relative backend-JSON `config:` absolute,
    since run_eval.load_run resolves it against the generated YAML's directory, not the
    template's."""
    spec = yaml.safe_load(template_text)
    base_run = (spec.get("runs") or [{}])[0]
    backend = Path(base_run.get("config", "fluxvla_dit4dit_openarm_o6_pourwater_clean.json"))
    if config_dir is not None and not backend.is_absolute():
        backend = Path(config_dir) / backend
    spec["runs"] = [{
        "tag": tag,
        "config": str(backend),
        "policy": base_run.get("policy", "fluxvla"),
        "save_id": tag,
        "checkpoint": str(ckpt_path),
    }]
    return yaml.safe_dump(spec, sort_keys=False)


def parse_compute_apps_csv(text: str) -> list[dict]:
    """Parse `nvidia-smi --query-compute-apps=pid,used_memory --format=csv,noheader` output
    into [{pid, used_memory}]; blank input -> [] (GPU free). An unresolvable pid (`[N/A]`) is
    still a real process, so its row is kept with the raw pid string."""
    rows: list[dict] = []
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        parts = [p.strip() for p in line.split(",")]
        if len(parts) < 2:
            continue
        pid_raw, mem = parts[0], parts[1]
        try:
            pid: object = int(pid_raw)
        except ValueError:
            pid = pid_raw
        rows.append({"pid": pid, "used_memory": mem})
    return rows


# --------------------------------------------------------------------------- GPU guard
# Processes below this footprint are desktop/remote-display clients (e.g. an NX session's
# nxnode.bin, ~423 MiB, resident for days), not an Isaac Sim / policy server (several GiB).
GPU_BUSY_MIN_MIB = 1024


def _mib(used_memory: str) -> float | None:
    m = re.match(r"\s*([0-9.]+)\s*MiB", str(used_memory))
    return float(m.group(1)) if m else None


def gpu_busy_rows(rows: list[dict], min_mib: float = GPU_BUSY_MIN_MIB) -> list[dict]:
    """Rows that count as the GPU being busy: >= min_mib, or an unparseable footprint
    (fail closed)."""
    busy = []
    for r in rows:
        mib = _mib(r["used_memory"])
        if mib is None or mib >= min_mib:
            busy.append(r)
    return busy


def refuse_if_gpu_busy() -> None:
    """SystemExit if nvidia-smi reports a busy process on the local GPU -- evalbot's Isaac Sim
    and policy server need it to themselves."""
    try:
        proc = subprocess.run(
            ["nvidia-smi", "--query-compute-apps=pid,used_memory", "--format=csv,noheader"],
            capture_output=True, text=True, timeout=30)
    except (FileNotFoundError, OSError) as e:
        raise SystemExit(f"nvidia-smi unavailable, cannot verify the GPU is free: {e}")
    if proc.returncode != 0:
        raise SystemExit(f"nvidia-smi failed (rc={proc.returncode}): {proc.stderr}")
    rows = gpu_busy_rows(parse_compute_apps_csv(proc.stdout))
    if rows:
        raise SystemExit(
            "GPU is busy (another Isaac Sim / policy server process is using it) -- "
            f"refusing to start: {rows}")


# --------------------------------------------------------------------------- CLI
def build_arg_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="Evaluate an intermediate DiT4DiT checkpoint on asus-4090 while "
                    "training continues on Pegasus.")
    p.add_argument("--model", default="fluxvla_dit4dit",
                   help="model key under config.yaml's models: block (default: fluxvla_dit4dit)")
    p.add_argument("--step", type=int, required=True, help="training step to evaluate")
    p.add_argument("--episodes", type=int, default=100, help="episodes for run_eval.py --target")
    p.add_argument("--no-eval", action="store_true",
                   help="download + write the eval YAML but skip running run_eval.py")
    return p


# --------------------------------------------------------------------------- remote / IO glue
def _ascii_safe(cmd: str) -> str:
    """Filter a remote command's stdout/stderr to printable ASCII -- multibyte characters
    in Pegasus output have broken the Jupyter channel before."""
    return f"{cmd} | LC_ALL=C tr -cd '[:print:]\\n'"


def poll_remote_slim_done(s, stage: str, timeout_s: int = 1800, poll_interval_s: int = 15) -> str:
    """Poll <stage>/slim.log for the `EVAL_INTERMEDIATE_RC=<n>` marker build_remote_slim_cmd
    always writes. rc==0 returns the log text; a non-zero rc or no marker within `timeout_s`
    raises SystemExit with the log."""
    log_path = f"{stage}/slim.log"
    deadline = time.time() + timeout_s
    while True:
        check = _ascii_safe(f"cat {shlex.quote(log_path)} 2>/dev/null || true")
        out, _ = pg.sh(s, check, timeout=60)
        m = RC_MARKER_RE.search(out)
        if m:
            rc = int(m.group(1))
            if rc == 0:
                return out
            raise SystemExit(f"remote slim failed for {stage} (rc={rc}):\n{out}")
        if time.time() > deadline:
            raise SystemExit(f"timed out after {timeout_s}s waiting for {log_path}:\n{out}")
        time.sleep(poll_interval_s)


def local_run_dir(run_name: str, step: int) -> Path:
    return REPO_ROOT / LOCAL_CKPT_ROOT_REL / f"{run_name}_step{step}"


def sha256_remote(s, remote_path: str) -> str:
    out, rc = pg.sh(s, _ascii_safe(f"sha256sum {shlex.quote(remote_path)}"), timeout=120)
    if rc != 0:
        raise SystemExit(f"sha256sum failed for {remote_path} (rc={rc}): {out}")
    return out.strip().split()[0]


def download_slim_checkpoint(s, run_dir: str, step: int, run_name: str) -> Path:
    """Download the staged slim checkpoint + dataset_statistics.json (sha256-verified,
    resumable) into artifacts/checkpoints/fluxvla/dit4dit/<run_name>_step<step>/, matching
    what check_fluxvla_checkpoint expects (stats file at ckpt.parent.parent)."""
    stage = stage_dir(run_dir, step)
    local_dir = local_run_dir(run_name, step)
    local_dir.mkdir(parents=True, exist_ok=True)
    for rel in ("checkpoints/slim-latest.safetensors", "dataset_statistics.json"):
        remote = f"{stage}/{rel}"
        pg.download_resumable(s, remote, local_dir / rel, expected_sha256=sha256_remote(s, remote))
    return local_dir / "checkpoints" / "slim-latest.safetensors"


def cleanup_remote_stage(s, run_dir: str, step: int) -> None:
    """rm -rf the Pegasus staging dir (see build_remote_cleanup_cmd)."""
    cmd = build_remote_cleanup_cmd(run_dir, step)
    out, rc = pg.sh(s, _ascii_safe(cmd), timeout=120)
    if rc != 0:
        raise SystemExit(f"failed to clean up remote stage for step {step} (rc={rc}): {out}")


def write_eval_yaml(tag: str, ckpt_path: Path, template_rel: str = EVAL_TEMPLATE_REL) -> Path:
    template_path = REPO_ROOT / template_rel
    template = template_path.read_text(encoding="utf-8")
    text = build_eval_yaml(template, tag, str(ckpt_path), config_dir=template_path.parent)
    out_dir = REPO_ROOT / EVAL_YAML_DIR_REL
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / f"{tag}.yaml"
    out_path.write_text(text, encoding="utf-8")
    return out_path


def read_logdir(yaml_path: Path) -> str:
    """The eval YAML's `defaults.logdir`, i.e. where run_eval.py writes the combined log."""
    spec = yaml.safe_load(yaml_path.read_text(encoding="utf-8"))
    return spec.get("defaults", {}).get("logdir", DEFAULT_LOGDIR_REL)


def run_eval(yaml_path: Path, episodes: int) -> int:
    cmd = [ISAACLAB_PYTHON, str(REPO_ROOT / "agents/evalbot/harness/run_eval.py"),
           "--config", str(yaml_path), "--target", str(episodes)]
    proc = subprocess.run(cmd, cwd=str(REPO_ROOT), env=_no_proxy_env())
    return proc.returncode


def check_eval_produced_episodes(tag: str, logdir: str) -> dict:
    """SystemExit when run_eval.py exited 0 but logged no episodes -- its crash-resilience can
    swallow a policy-server startup crash (same check as stages/local_eval.py)."""
    combined_log = REPO_ROOT / logdir / f"{tag}_combined_episodes.log"
    if not combined_log.is_file():
        raise SystemExit(
            f"eval produced no combined log at {combined_log} -- the policy server likely "
            f"crashed on startup; check {REPO_ROOT / logdir / (tag + '_server.log')}")
    from analysis.aggregate import aggregate  # noqa: E402  (evalbot harness on sys.path)
    agg = aggregate(str(combined_log))
    if agg["n"] == 0:
        raise SystemExit(
            f"eval produced 0 episodes for {tag} -- the policy server likely crashed on "
            f"startup; check {REPO_ROOT / logdir / (tag + '_server.log')}")
    return agg


def print_wilson_line(tag: str, episodes: int, logdir: str) -> int:
    combined_log = REPO_ROOT / logdir / f"{tag}_combined_episodes.log"
    cmd = [sys.executable,
           str(REPO_ROOT / "agents/evalbot/harness/analysis/wilson_table.py"),
           "--n-expected", str(episodes), f"{tag}:clean:{combined_log}"]
    proc = subprocess.run(cmd, cwd=str(REPO_ROOT), env=_no_proxy_env())
    return proc.returncode


# --------------------------------------------------------------------------- main
def main(argv: list[str] | None = None) -> None:
    args = build_arg_parser().parse_args(argv)
    if not args.no_eval:
        refuse_if_gpu_busy()

    config = pc.load_config()
    model, model_cfg = pc.resolve_model(config, args.model)
    template_rel = eval_template_rel(model)        # unsupported model: fails before Pegasus
    tag = eval_tag(model, args.step)
    run_dir = str(model_cfg["output_dir"]).rstrip("/")
    ws = str(Path(model_cfg["train_cwd"]).parents[2])
    run_name = Path(run_dir).name

    s = pg.connect()
    stage = stage_dir(run_dir, args.step)
    # The launch returns promptly; pg.sh captures its output in case the prelude itself fails
    # (a slim failure is caught by poll_remote_slim_done instead).
    launch_out, launch_rc = pg.sh(s, build_remote_slim_cmd(run_dir, args.step, ws), timeout=60)
    if launch_rc != 0:
        raise SystemExit(
            f"failed to launch the remote slim for step {args.step} (rc={launch_rc}):\n{launch_out}")
    poll_remote_slim_done(s, stage)

    local_ckpt = download_slim_checkpoint(s, run_dir, args.step, run_name)
    cleanup_remote_stage(s, run_dir, args.step)

    yaml_path = write_eval_yaml(tag, local_ckpt, template_rel=template_rel)
    print(f"wrote eval config: {yaml_path}")

    if args.no_eval:
        print("--no-eval: skipping run_eval.py")
        return

    logdir = read_logdir(yaml_path)
    refuse_if_gpu_busy()   # re-check: time has passed since the first check (remote slim/download)
    rc = run_eval(yaml_path, args.episodes)
    if rc != 0:
        raise SystemExit(f"run_eval.py failed (rc={rc})")
    check_eval_produced_episodes(tag, logdir)
    wrc = print_wilson_line(tag, args.episodes, logdir)
    if wrc != 0:
        raise SystemExit(f"wilson_table.py failed (rc={wrc})")


if __name__ == "__main__":
    main()
