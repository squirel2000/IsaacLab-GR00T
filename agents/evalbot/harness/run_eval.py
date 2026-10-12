#!/usr/bin/env python3
"""Top-level scheduler for GR00T / StarVLA closed-loop eval in IsaacSim.

For each run in configs/eval_config.yaml: if a complete log already exists, reuse
it; otherwise launch the policy server + IsaacSim client (crash-resilient: the
server stays up and the client relaunches until `target` episodes are collected).
Then hand the results to analysis/ to print a comparison and write the figure
(agents/evalbot/var/analysis/eval_results.svg).

This file only schedules: config, reuse-or-eval, server/client lifecycle. Aggregation,
the comparison table and the chart live in analysis/ (aggregate.py, compare_runs.py,
make_loss_svg.py). So re-running with no new checkpoints just re-summarises + re-charts;
add a run to eval_config.yaml (or delete its log) to make it (re)eval.

  python agents/evalbot/harness/run_eval.py              # eval missing runs, then compare + chart
  python agents/evalbot/harness/run_eval.py --target 50  # 50 episodes per run

headless and everything else are set in configs/eval_config.yaml.
"""

from __future__ import annotations

import argparse
import json
import os
import shlex
import shutil
import signal
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

import yaml

from analysis import compare_runs
from analysis.aggregate import aggregate, count_eps, final_train_loss

HERE = Path(__file__).resolve().parent       # the eval harness dir


def _find_workspace_root() -> Path:
    """Walk up until the workspace.yaml root marker (survives directory moves)."""
    for d in (HERE, *HERE.parents):
        if (d / "workspace.yaml").is_file():
            return d
    return HERE.parents[1]                    # legacy fallback (scripts/eval -> root)


ROOT = _find_workspace_root()                 # IsaacLab-GR00T workspace root
AGENT = HERE / "gr00t_infer_agent.py"
DEFAULT_CONFIG = HERE / "configs" / "eval_config.yaml"


def log(msg: str) -> None:
    print(f"[{datetime.now():%F %T}] {msg}", flush=True)


def fmt_elapsed(sec: float) -> str:
    h, rem = divmod(int(sec), 3600)
    m, s = divmod(rem, 60)
    return f"{h}h{m:02d}m{s:02d}s" if h else f"{m}m{s:02d}s"


def resolve_path(value) -> Path:
    """Relative paths resolve against the repo root (checkpoints, repos, pythonpath)."""
    p = Path(os.path.expandvars(os.fspath(value))).expanduser()
    return p if p.is_absolute() else ROOT / p


def find_conda_sh(configured) -> str:
    """Use the configured conda.sh, else auto-detect from CONDA_EXE / PATH."""
    if configured:
        return os.path.expandvars(os.path.expanduser(configured))
    for exe in (os.environ.get("CONDA_EXE"), shutil.which("conda")):
        if exe:
            sh = Path(exe).resolve().parents[1] / "etc" / "profile.d" / "conda.sh"
            if sh.exists():
                return str(sh)
    raise SystemExit("conda.sh not found — set env.conda_sh in eval_config.yaml")


def isaaclab_activate(env_cfg: dict) -> str:
    """Shell snippet that makes the IsaacLab conda env's interpreter the one `python3` finds.

    Prefers `env.isaaclab_conda_prefix` (an explicit path to the env directory) over
    `conda activate NAME` when set. Needed on Pegasus: that box's `env_isaaclab` has isaacsim
    and isaaclab correctly installed (verified in the section-3 spike) but the env has no
    `bin/activate` and there is no working `conda` binary anywhere on the box — only a package
    cache under `conda/`. `conda activate` there isn't a slow path, it's not a path at all;
    `find_conda_sh()` would raise SystemExit before a single run got a chance to start.
    """
    prefix = env_cfg.get("isaaclab_conda_prefix")
    if prefix:
        return f"export PATH={shlex.quote(str(resolve_path(prefix)))}/bin:$PATH"
    conda_sh = find_conda_sh(env_cfg.get("conda_sh"))
    return f"source {shlex.quote(conda_sh)} && conda activate {env_cfg['isaaclab_conda_env']}"


def resolve_checkpoint(path: Path) -> Path:
    """A parent dir holding checkpoint-* subdirs resolves to the latest (highest step)."""
    if path.name.startswith("checkpoint-"):
        return path
    ckpts = [d for d in path.glob("checkpoint-*") if d.is_dir() and d.name[len("checkpoint-"):].isdigit()]
    return max(ckpts, key=lambda d: int(d.name[len("checkpoint-"):])) if ckpts else path


def check_fluxvla_checkpoint(ckpt: Path) -> None:
    """serve.py loads dataset_statistics.json from ckpt.parent.parent; without it the model
    serves unnormalized actions with no error, so refuse the run up front."""
    if not ckpt.is_file():
        raise FileNotFoundError(f"FluxVLA checkpoint must be a .safetensors/.pt file: {ckpt}")
    stats = ckpt.parent.parent / "dataset_statistics.json"
    if not stats.is_file():
        raise FileNotFoundError(f"missing {stats} (expected <run>/dataset_statistics.json next to <run>/checkpoints/)")


# --------------------------------------------------------------------------
# Backend command construction. configs/*.json is the per-backend spec.
# --------------------------------------------------------------------------
def server_workdir_activate(policy: str, cfg: dict, env: dict) -> tuple[Path, str]:
    conda_sh = env["conda_sh"]
    if policy == "starvla":
        return resolve_path(cfg["starvla_repo"]), f"source {shlex.quote(conda_sh)} && conda activate starVLA"
    if policy == "dm05":
        # OPENDM_DATA_PATH is the one extra directory opendm/dataset/register.py auto-imports
        # besides its own opendm/dataset/ — our registration file (openarm_o6_dataset.py) lives
        # outside that package, so without this export "openarm_o6_pourwater" is never
        # registered and the server falls back to the "demo" dataset's 14-dim ALOHA state_desc.
        # Path updated 2026-09-25 (Task 11's dm05 LOCAL_EVAL, AssertionError:
        # self.dataset_name in CONVERSATION_DATA): agents/dm05-trainbot was retired and this
        # registration file moved to agents/vla-trainbot/models/dm05/configs/ as part of the
        # model-plugin restructuring, but this reference was never updated, so it pointed at a
        # directory containing only a stale __pycache__ (the real .py had already been git-mv'd
        # away) and register.py silently found nothing to import.
        data_path = resolve_path("agents/vla-trainbot/models/dm05/configs")
        workdir = resolve_path(cfg["opendm_repo"])
        # Pegasus built OpenDM into a conda env named "opendm" (no working conda on that box
        # historically forced other choices, but this project's dm05-trainbot README documents
        # conda as what Pegasus actually used for OpenDM specifically). This machine has a real
        # conda, but section 7/8's local env build follows the OpenDM README's own recipe via
        # `uv venv .venv` (matching the exact, already-verified Pegasus build steps) rather than
        # provisioning a second conda env — so a uv-built venv needs the same "server_venv"
        # escape hatch the GR00T/RLDX-1 branch below already has, not a second code path.
        if cfg.get("server_venv"):
            activate = f"source {shlex.quote(str(workdir / cfg['server_venv']))}/bin/activate"
        else:
            activate = f"source {shlex.quote(conda_sh)} && conda activate {cfg.get('server_conda_env', 'opendm')}"
        return workdir, f"{activate} && export OPENDM_DATA_PATH={shlex.quote(str(data_path))}"
    if policy == "fluxvla":
        return resolve_path("engines/vla/FluxVLA"), \
            f"source {shlex.quote(conda_sh)} && conda activate {cfg.get('server_conda_env', 'fluxvla')}"
    workdir = resolve_path(cfg.get("server_repo", "engines/vla/Isaac-GR00T"))
    if cfg.get("server_venv"):  # N1.7 and RLDX-1 both live in a uv/.venv, not conda
        return workdir, f"source {shlex.quote(str(workdir / cfg['server_venv']))}/bin/activate"
    return workdir, f"source {shlex.quote(conda_sh)} && conda activate {cfg.get('server_conda_env', 'env_gr00t')}"


def server_cmd(policy: str, cfg: dict, ckpt: Path) -> list[str]:
    if policy == "starvla":
        a = ["python3", "-u", "deployment/model_server/server_policy.py",
             "--ckpt_path", str(ckpt), "--port", str(cfg["port"]),
             "--idle_timeout", str(cfg.get("idle_timeout", -1))]
        if "denoising_steps" in cfg:
            a += ["--denoising_steps", str(cfg["denoising_steps"])]
        return a + (["--use_bf16"] if cfg.get("use_bf16", True) else [])
    if policy == "rldx":
        # RLDX-1's own entrypoint (rldx/eval/run_rldx_server.py) — this branch was simply
        # missing before: any "rldx" run fell through to the GR00T command below, which
        # would try to launch a module RLDX-1 doesn't have. Verified against 6.5's smoke
        # test (agents/rldx-trainbot/harness), same flags, same server_client.PolicyServer wire.
        return ["python3", "-u", "-m", "rldx.eval.run_rldx_server",
                "--model-path", str(ckpt), "--embodiment-tag", cfg["embodiment_tag"],
                "--host", cfg.get("host", "127.0.0.1"), "--port", str(cfg["port"])]
    if policy == "dm05":
        # Dexmal DM0.5 (OpenDM). --data-config.is-history is required for the service to
        # accept observation.history_images at all — omitting it silently drops history.
        # --data-config.dataset-name is required too: it is how dm05_exp.py resolves
        # default_state_desc (see DM05DataConfig._dataset_info() / _initialize_inference_
        # runtime()). Without it the config's own default ("demo") is registered and used
        # with no error, silently serving our 26-dim OpenArm layout under a 14-dim ALOHA
        # state_desc whose GRIPPER indices (6, 13) then get the raw relative-action model
        # output written back as an absolute target (ActionAbsolute in
        # opendm/data/transforms.py). Must be paired with the OPENDM_DATA_PATH export in
        # server_workdir_activate() or the named dataset can't be found at all.
        return ["script/dm05_launcher.sh",
                "--exp", cfg.get("exp", "opendm/exp/dm05_exp.py"),
                "--task", "inference",
                "--model-config.model-name-or-path", str(ckpt),
                "--model-config.chunk-size", str(cfg.get("chunk_size", 50)),
                "--inference-config.output-action-dim", str(cfg.get("output_action_dim", 26)),
                "--inference-config.image-prompts", *cfg.get("image_prompts", ["Head", "Left wrist", "Right wrist"]),
                "--inference-config.port", str(cfg.get("port", 7891)),
                "--data-config.is-history",
                "--inference-config.max-history-images", str(cfg.get("history_frames", 5)),
                "--data-config.dataset-name", cfg.get("dataset_name", "openarm_o6_pourwater")]
    if policy == "fluxvla":
        # FluxVLA's own ZMQ server. Prints "Server is ready and listening", the same ready
        # string as GR00T's default, so no server_ready_string override is needed.
        return ["python3", "-u", "-m", "fluxvla.engines.runners.serving.serve",
                "--config", str(resolve_path(cfg["fluxvla_config"])),
                "--ckpt-path", str(ckpt),
                "--host", cfg.get("host", "127.0.0.1"), "--port", str(cfg["port"]),
                "--device", "cuda:0", "--dtype", cfg.get("dtype", "bf16")]
    # GR00T N1.6 tyro parses the enum NAME (NEW_EMBODIMENT); N1.7 takes the value.
    ver = cfg.get("version", "N1.5")
    emb = cfg["embodiment_tag"].upper() if ver == "N1.6" else cfg["embodiment_tag"]
    return ["python3", "-u", "-m", "gr00t.eval.run_gr00t_server",
            "--model-path", str(ckpt), "--embodiment-tag", emb, "--port", str(cfg["port"])]


def client_cmd(r: dict, n_eps: int, d: dict, headless: bool) -> list[str]:
    cfg = r["cfg"]
    a = ["python3", "-u", str(AGENT),
         "--task", cfg.get("task", d["task"]),
         "--policy", r["policy"], "--policy_config", str(r["cfg_path"]),
         "--host", cfg.get("host", "localhost"), "--port", str(cfg["port"]),
         "--max_eps_num", str(n_eps),
         "--openarm_hand_type", cfg.get("openarm_hand_type", d["openarm_hand_type"]),
         "--save_dir", r["save_dir"],
         "--pov_list", *d["pov_list"]]
    if r["policy"] == "gr00t":
        a += ["--gr00t_ver", cfg.get("version", "N1.5")]
    if d["multitask"]:
        a.append("--multitask")
    if d["filter"]:
        a.append("--filter")
    if d["save_video"]:
        a.append("--save_video")
    if headless:
        a.append("--headless")
    return a


def client_env(base: dict, cfg: dict) -> dict:
    """Client env, plus the alternate gr00t checkout on PYTHONPATH (N1.7 ZMQ wire format)."""
    e = dict(base)
    if cfg.get("client_pythonpath"):
        e["PYTHONPATH"] = str(resolve_path(cfg["client_pythonpath"])) + os.pathsep + e.get("PYTHONPATH", "")
    return e


def load_run(run: dict, cfg_dir: Path) -> dict:
    """Resolve a YAML run entry into concrete server/client parameters."""
    cfg_path = Path(run["config"])
    cfg_path = cfg_path if cfg_path.is_absolute() else cfg_dir / cfg_path
    cfg = json.loads(cfg_path.read_text())
    r = {
        "tag": run["tag"], "policy": run.get("policy", "gr00t"), "cfg": cfg, "cfg_path": cfg_path,
        "ckpt": resolve_checkpoint(resolve_path(run.get("checkpoint") or cfg["model_path"])),
        "save_dir": f"output/infer_record/{run['save_id']}",  # relative to IsaacLab cwd
    }
    if r["policy"] == "fluxvla":
        check_fluxvla_checkpoint(r["ckpt"])
    return r


def try_load_run(run: dict, cfg_dir: Path) -> dict | None:
    """load_run, but a bad fluxvla checkpoint skips just this run instead of aborting the
    whole schedule (main() calls this from both the sequential loop and the jobs>1 futures
    list, so gr00t/dm05/other runs in the same runs: list still get evaluated)."""
    try:
        return load_run(run, cfg_dir)
    except FileNotFoundError as e:
        if run.get("policy") != "fluxvla":
            raise
        log(f"=== {run['tag']}: CHECKPOINT INVALID ({e}) -- skipping ===")
        return None


# --------------------------------------------------------------------------
# Batch eval (crash-resilient server/client loop).
# --------------------------------------------------------------------------
def kill_server(proc) -> None:
    """Kill only this run's server (its own process group), so parallel runs don't kill each other."""
    proc.terminate()
    try:
        proc.wait(timeout=10)
    except subprocess.TimeoutExpired:
        pass
    try:
        os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        pass


def resolve_ready_string(cfg: dict, defaults: dict) -> str:
    """Per-run server_ready_string, falling back to the global default.

    A single global default can't work once the schedule mixes transports: GR00T's ZMQ
    PolicyServer (shared by starvla/rldx) prints "Server is ready and listening", but
    DM0.5's Flask/Werkzeug server never does -- it prints "* Running on http://...".
    Backend configs that need a different string (dm05) set their own "server_ready_string"
    key; configs that don't set it (gr00t/starvla/rldx) are unaffected and keep using
    defaults["server_ready_string"].
    """
    return cfg.get("server_ready_string", defaults["server_ready_string"])


def wait_ready(server_log: Path, proc, ready: str, timeout: int) -> int:
    waited = 0
    while waited < timeout:
        if server_log.exists() and ready in server_log.read_text(errors="ignore"):
            return 0
        if proc.poll() is not None:
            log(f"SERVER PROCESS {proc.pid} DIED")
            return 2
        time.sleep(4)
        waited += 4
    return 1


def server_error_hint(server_log: Path) -> str:
    """A short reason for a failed server launch, pulled from its log."""
    if not server_log.exists():
        return ""
    txt = server_log.read_text(errors="ignore")
    if "Address already in use" in txt:
        return " (port busy — an old server is still running; run: pkill -9 -f run_gr00t_server)"
    lines = [ln for ln in txt.splitlines() if ln.strip()]
    return f" (last server log: {lines[-1][:160]})" if lines else ""


def run_batch(r: dict, d: dict, env: dict, isaaclab: Path, isaaclab_act: str, logdir: Path,
             headless: bool, port=None) -> None:
    tag = r["tag"]
    t0 = time.time()
    if port is not None:
        r["cfg"]["port"] = port  # parallel mode: a distinct port per concurrent run
    combined = logdir / f"{tag}_combined_episodes.log"
    combined.write_text("")
    server_log = logdir / f"{tag}_server.log"
    workdir, activate = server_workdir_activate(r["policy"], r["cfg"], env)
    scmd = f"cd {shlex.quote(str(workdir))} && {activate} && exec {shlex.join(server_cmd(r['policy'], r['cfg'], r['ckpt']))}"

    def launch_server():
        # start_new_session so kill_server() can reap exactly this server's process group.
        return subprocess.Popen(["bash", "-c", scmd], stdout=open(server_log, "w"),
                                stderr=subprocess.STDOUT, env=env, start_new_session=True)

    log(f"=== {tag}: launching server ({r['cfg'].get('embodiment_tag', '?')}) on :{r['cfg']['port']} — ckpt {r['ckpt'].name} ===")
    ready_string = resolve_ready_string(r["cfg"], d)
    proc = launch_server()
    try:
        if wait_ready(server_log, proc, ready_string, d["server_ready_timeout_s"]) != 0:
            log(f"=== {tag}: SERVER NOT READY{server_error_hint(server_log)} -- skipping ===")
            return
        log(f"=== {tag}: server ready (pid {proc.pid}) ===")

        cenv = client_env(env, r["cfg"])
        attempt, done = 0, 0
        while done < d["target"] and attempt < d["max_attempts"]:
            attempt += 1
            need = d["target"] - done
            if proc.poll() is not None:
                log(f"=== {tag}: server died; restarting ===")
                proc = launch_server()
                if wait_ready(server_log, proc, ready_string, d["server_ready_timeout_s"]) != 0:
                    log(f"=== {tag}: server restart failed -- abort ===")
                    break
            clog = logdir / f"{tag}_client_attempt{attempt}.log"
            log(f"=== {tag}: client attempt {attempt} -- need {need} more (have {done}/{d['target']}) ===")
            cc = shlex.join(client_cmd(r, need, d, headless))
            cbash = f"cd {shlex.quote(str(isaaclab))} && {isaaclab_act} && exec {cc}"
            rc = 0
            with open(clog, "w") as f:
                try:
                    rc = subprocess.run(["bash", "-c", cbash], stdout=f, stderr=subprocess.STDOUT,
                                        env=cenv, timeout=d["client_timeout_s"]).returncode
                except subprocess.TimeoutExpired:
                    log(f"=== {tag}: client attempt {attempt} hit {d['client_timeout_s']}s timeout ===")
                    rc = 124
            got = [ln for ln in clog.read_text(errors="ignore").splitlines() if "finished after" in ln]
            with combined.open("a") as f:
                if got:
                    f.write("\n".join(got) + "\n")
            done = count_eps(combined)
            log(f"=== {tag}: attempt {attempt} rc={rc}, +{len(got)} eps -> {done}/{d['target']} ===")
            if rc == 0 and len(got) >= need:
                break
            time.sleep(5)
        a = aggregate(combined)
        loss = final_train_loss(r["ckpt"] / "trainer_state.json")
        loss_s = f"{loss:.4f}" if loss is not None else "—"
        log(f"=== {tag}: DONE -- success {a['success']}/{a['n']} ({100 * a['rate']:.0f}%) | "
            f"timeout {a['truncated']} | unsafe {a['terminated']} | loss {loss_s} | "
            f"elapsed {fmt_elapsed(time.time() - t0)} | {attempt} attempt(s) ===")
    finally:
        # Always reap THIS run's server — incl. on Ctrl-C / exception — so it never orphans on :port.
        kill_server(proc)
        time.sleep(2)


# --------------------------------------------------------------------------
def main() -> None:
    p = argparse.ArgumentParser(description="GR00T/StarVLA closed-loop eval — top-level scheduler.")
    p.add_argument("--config", type=Path, default=DEFAULT_CONFIG,
                   help="eval_config.yaml path (default: <harness>/configs/eval_config.yaml).")
    p.add_argument("--target", type=int, help="Episodes per run (default: from config, 100).")
    args = p.parse_args()

    spec = yaml.safe_load(args.config.read_text())
    d, env_cfg, runs = spec["defaults"], spec["env"], spec["runs"]
    cfg_dir = args.config.resolve().parent
    if args.target is not None:
        d["target"] = args.target
    headless = d["headless"]

    isaaclab = resolve_path(env_cfg["isaaclab_repo"])
    isaaclab_act = isaaclab_activate(env_cfg)   # computed once; see that function for why
    try:                                         # only a non-venv server path still needs this;
        conda_sh = find_conda_sh(env_cfg.get("conda_sh"))   # don't let its absence block
    except SystemExit:                                       # every run before any of them start
        conda_sh = ""
    run_env = dict(os.environ, conda_sh=conda_sh, isaaclab_conda_env=env_cfg["isaaclab_conda_env"],
                   OMNI_KIT_ACCEPT_EULA="YES")   # headless Kit otherwise blocks on an
                                                  # interactive EULA prompt and dies on EOF
    if not headless:
        run_env.update({k: str(v) for k, v in env_cfg.get("display", {}).items()})

    logdir = resolve_path(d["logdir"])  # one logdir keyed by tag; headless/windowed share it (so reuse works across modes)
    logdir.mkdir(parents=True, exist_ok=True)
    jobs = max(1, int(d.get("jobs", 1)))
    log(f"########## EVAL START (target={d['target']}, headless={headless}, jobs={jobs}, logdir={logdir}) ##########")

    to_eval = []
    for run in runs:
        have = count_eps(logdir / f"{run['tag']}_combined_episodes.log")
        if have >= d["target"]:
            log(f"=== {run['tag']}: reuse existing log ({have} eps ≥ {d['target']}) — skip eval ===")
        else:
            to_eval.append(run)

    if jobs > 1 and len(to_eval) > 1:
        # Each concurrent run gets its own server port (5555+i) and is reaped independently.
        log(f"=== evaluating {len(to_eval)} runs, up to {jobs} in parallel ===")
        with ThreadPoolExecutor(max_workers=jobs) as ex:
            futures = []
            for i, run in enumerate(to_eval):
                r = try_load_run(run, cfg_dir)
                if r is not None:
                    futures.append(ex.submit(run_batch, r, d, run_env, isaaclab,
                                             isaaclab_act, logdir, headless, 5555 + i))
            for f in futures:
                f.result()
    else:
        for run in to_eval:
            r = try_load_run(run, cfg_dir)
            if r is not None:
                run_batch(r, d, run_env, isaaclab, isaaclab_act, logdir, headless)

    # hand off to analysis: comparison table + figure
    loaded = [(run, try_load_run(run, cfg_dir)) for run in runs]
    items = [(run["tag"], logdir / f"{run['tag']}_combined_episodes.log", r["ckpt"])
             for run, r in loaded
             if r is not None and count_eps(logdir / f"{run['tag']}_combined_episodes.log")]
    chart = HERE.parent / "var" / "analysis" / "eval_results.svg"
    chart.parent.mkdir(parents=True, exist_ok=True)
    compare_runs.report(items, chart)
    log(f"comparison chart -> {chart}")


if __name__ == "__main__":
    main()
