"""Run tactilebot experiments: train (optional) then resumable eval via UniVTAC subprocesses."""
from __future__ import annotations

import argparse
import os
import signal
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import yaml

import episodes as E
import validate_ckpt
import overlays as O
import paths
import perturb

REQUIRED = ("name", "univtac_key", "conda_env", "task_config", "ep_num", "episodes", "base_seed", "runs")


@dataclass(frozen=True)
class Run:
    task: str
    variant: str
    condition: str = "C0"
    train: bool = False


def load_experiment(path: Path) -> dict:
    exp = yaml.safe_load(Path(path).read_text())
    for key in REQUIRED:
        if key not in exp:
            raise ValueError(f"experiment {path} missing required key {key!r}")
    exp.setdefault("headless", False)
    exp.setdefault("released", False)
    exp.setdefault("smoke", False)
    exp.setdefault("data_split", "isaac51")
    exp.setdefault("display", {})
    exp["runs"] = [Run(**r) for r in exp["runs"]]
    return exp


def univtac_root(exp: dict) -> Path:
    return paths.resolve(exp["univtac_key"])


def results_root() -> Path:
    return paths.resolve("tactilebot") / "var/results"


def released_dir(run: Run) -> Path:
    return paths.repo_root() / "datasets/univtac/checkpoints" / run.task / run.variant


def cam_type_for(exp: dict, run: Run, uroot: Path) -> str:
    """Camera set the policy uses: an explicit override (diagnostics), else the experiment's task_camera
    (OpenViTac tasks are not in UniVTAC's task_settings.json), else task_settings.json."""
    return (exp.get("camera_override") or exp.get("task_camera", {}).get(run.task)
            or O.camera_type(uroot, run.task))


def train_config_for(exp: dict, run: Run, uroot: Path) -> str:
    cam = cam_type_for(exp, run, uroot)
    if exp["released"]:
        log = released_dir(run) / "log.log"
        if log.exists():
            return O.released_train_config_from_log(log)
        return O.released_train_config(run.variant, cam)
    return O.train_config_name(run.variant, cam, exp["smoke"])


def raw_data_dir(exp: dict, run: Run, data_root: Path) -> Path:
    return Path(data_root) / exp["data_split"] / run.task / "hdf5"


def prepare_overlays(exp: dict, run: Run, uroot: Path) -> None:
    data = paths.repo_root() / "datasets/univtac"
    O.link_plugin(uroot)
    if exp.get("task_camera"):
        O.write_task_settings(uroot, exp["task_camera"])
    else:
        O.link_task_settings(uroot)
    if exp.get("ckpt_from") and not exp["released"]:
        O.link_ckpt_alias(uroot, run.task, exp["ckpt_from"], exp["task_config"], exp["ep_num"])
    if exp["released"]:
        O.install_released_ckpt(uroot, released_dir(run), run.task,
                                run.variant, exp["task_config"], exp["ep_num"])
        return
    O.link_encoder(uroot, data / "checkpoints/encoder.pth")
    if exp.get("data_in_place"):
        O.require_in_place_data(uroot, run.task, exp["task_config"], exp["ep_num"])
    else:
        O.link_raw_data(uroot, run.task, exp["task_config"], raw_data_dir(exp, run, data))
    O.write_act_config(uroot, run.variant, cam_type_for(exp, run, uroot), exp["smoke"])


def deploy_yaml(exp: dict, run: Run, out_dir: Path) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    p = out_dir / f"{exp['name']}_{run.task}_{run.variant}_{run.condition}.yml"
    p.write_text(yaml.safe_dump({
        "policy_name": "TactileBot", "seed": 0, "ckpt_setting": exp["ep_num"],
        "instruction_type": "seen", "instuction_file": None, "tb_condition": run.condition}))
    return p


def _conda(exp: dict) -> list[str]:
    return ["conda", "run", "-n", exp["conda_env"], "--no-capture-output", "python"]


def build_train_cmds(exp: dict, run: Run, uroot: Path) -> list[tuple[list[str], Path]]:
    act = uroot / "policy/ACT"
    tc = train_config_for(exp, run, uroot)
    name = f"sim-{run.task}-{exp['task_config']}-{exp['ep_num']}"
    rename = str(Path(__file__).resolve().with_name("rename_cameras.py"))
    return [
        (_conda(exp) + ["process_data.py", run.task, exp["task_config"], str(exp["ep_num"])], act),
        # process_data writes cam_head; ACT train/deploy configs address it as cam_high
        (_conda(exp) + [rename, f"data/sim-{run.task}/{exp['task_config']}-{exp['ep_num']}"], act),
        (_conda(exp) + ["imitate_episodes.py", "--task_name", name,
                        "--ckpt_dir", f"./act_ckpt/act-{run.task}/{exp['task_config']}-{exp['ep_num']}/{tc}",
                        "--config_path", f"./{tc}.yml", "--seed", "0"], act),
    ]


def build_eval_cmd(exp: dict, run: Run, deploy: Path, start_seed: int, total: int,
                   max_seed: int) -> list[str]:
    # max_seed bounds the run: eval_policy retries forever if every episode raises
    cmd = _conda(exp) + ["scripts/eval_policy.py", run.task, exp["task_config"], str(deploy),
                         "--start_seed", str(start_seed), "--total_num", str(total),
                         "--max_seed", str(max_seed)]
    if exp["headless"]:
        cmd.append("--headless")
    return cmd


def eval_env(exp: dict, run: Run, uroot: Path) -> dict[str, str]:
    env = dict(os.environ)
    env.update({k: str(v) for k, v in exp["display"].items()})
    env.update(TRAIN_CONFIG=train_config_for(exp, run, uroot), EP_NUM=str(exp["ep_num"]),
               OMNI_KIT_ACCEPT_EULA="YES", PYTHONUNBUFFERED="1")
    return env


# on_line returns True to request that the running process be terminated
Runner = Callable[[list[str], Path, dict, Path, Callable[[str], bool]], int]


def _kill_group(proc) -> int:
    """Stop the child AND its descendants: `conda run … python` is a wrapper, and Isaac Sim
    ignores SIGTERM, so ask politely first and then SIGKILL the whole process group."""
    try:
        os.killpg(proc.pid, signal.SIGTERM)
    except ProcessLookupError:
        pass
    try:
        rc = proc.wait(timeout=20)
    except subprocess.TimeoutExpired:
        rc = None
    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except ProcessLookupError:
        pass
    return rc if rc is not None else proc.wait()


def subprocess_runner(argv, cwd, env, log_path, on_line) -> int:
    log_path.parent.mkdir(parents=True, exist_ok=True)
    proc = subprocess.Popen(argv, cwd=cwd, env=env, stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, text=True, bufsize=1, start_new_session=True)
    try:
        with log_path.open("a") as log:
            for line in proc.stdout:
                log.write(line)
                log.flush()
                if on_line(line):
                    return _kill_group(proc)
            return proc.wait()
    except BaseException:
        # the child is in its own session, so Ctrl-C / SIGTERM / an exception in on_line would
        # otherwise leave Isaac Sim running (and holding ~10 GB of GPU memory)
        _kill_group(proc)
        raise
    finally:
        proc.stdout.close()


def gpu_free_mb() -> int:
    out = subprocess.run(["nvidia-smi", "--query-gpu=memory.free", "--format=csv,noheader,nounits"],
                         capture_output=True, text=True, check=True).stdout
    return int(out.split()[0])


def wait_for_gpu(min_free_mb: int, query=gpu_free_mb, sleep=time.sleep, poll: int = 30,
                 timeout: int = 6 * 3600) -> None:
    """Block until the GPU has min_free_mb free (several Isaac Sim / training jobs share a 24 GB card)."""
    waited = 0
    while True:
        free = query()
        if free >= min_free_mb:
            return
        if waited >= timeout:
            raise RuntimeError(f"GPU memory: only {free} MiB free, need {min_free_mb} after {waited}s")
        sleep(poll)
        waited += poll


def _matches(run: Run, only: dict | None) -> bool:
    return not only or all(str(getattr(run, k)) == str(v) for k, v in only.items())


def run_experiment(exp: dict, runner: Runner = subprocess_runner, only: dict | None = None,
                   gpu_guard=wait_for_gpu) -> None:
    uroot = univtac_root(exp)
    guard_mb = int(exp.get("gpu_min_free_mb", 0))
    for run in exp["runs"]:
        if not _matches(run, only):
            continue
        out = results_root() / exp["name"] / run.task / run.variant / run.condition
        ok, why = perturb.condition_support(run.condition, run.task)
        if not ok:
            out.mkdir(parents=True, exist_ok=True)
            (out / "NA.txt").write_text(why + "\n")
            print(f"[sweep] {run} N/A: {why}", flush=True)
            continue
        prepare_overlays(exp, run, uroot)
        tc = train_config_for(exp, run, uroot)
        ckpt = E.ckpt_path(uroot, run.task, exp["task_config"], exp["ep_num"], tc)
        if run.train and not ckpt.is_file():
            for argv, cwd in build_train_cmds(exp, run, uroot):
                if guard_mb:
                    gpu_guard(guard_mb)
                rc = runner(argv, cwd, eval_env(exp, run, uroot), out / "train.log", lambda _l: False)
                if rc != 0:
                    raise RuntimeError(f"training step failed (rc={rc}): {' '.join(argv)}")
        E.require_ckpt(ckpt)
        validate_ckpt.require_valid(ckpt)

        store = E.EpisodeStore(out / "episodes.jsonl")
        target = exp["episodes"]
        over_budget = RuntimeError(f"{run}: error episodes exceed 5% of target; see {out / 'eval.log'}")
        if E.error_budget_exceeded(store, target):
            raise over_budget
        remaining = target - store.counts()[1]
        if remaining <= 0:
            print(f"[sweep] {run} done ({store.counts()})", flush=True)
            continue
        deploy = deploy_yaml(exp, run, results_root() / exp["name"] / "_deploy")

        def on_line(line: str) -> bool:
            if ep := E.parse_line(line):
                store.append(ep)
                return E.error_budget_exceeded(store, target)
            return False

        start = E.next_seed(store, exp["base_seed"])
        errors_left = max(0, int(0.05 * target) - store.counts()[2])
        argv = build_eval_cmd(exp, run, deploy, start, remaining, start + remaining - 1 + errors_left)
        print(f"[sweep] {run} eval {remaining} episodes -> {out}", flush=True)
        if guard_mb:
            gpu_guard(guard_mb)
        rc = runner(argv, uroot, eval_env(exp, run, uroot), out / "eval.log", on_line)
        if E.error_budget_exceeded(store, target):
            raise over_budget
        if rc != 0:
            raise RuntimeError(f"{run}: eval exited rc={rc}; see {out / 'eval.log'}")
        if store.counts()[1] < target:
            raise RuntimeError(f"{run}: incomplete, {store.counts()[1]}/{target} valid episodes "
                               f"recorded; see {out / 'eval.log'}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("experiment", type=Path)
    ap.add_argument("--only", nargs="*", default=[], help="filters like task=insert_hole variant=univtac")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    signal.signal(signal.SIGTERM, lambda signum, frame: sys.exit(128 + signum))   # run the cleanup path above
    exp = load_experiment(args.experiment)
    only = dict(kv.split("=", 1) for kv in args.only) or None
    if args.dry_run:
        for run in exp["runs"]:
            if _matches(run, only):
                print(run, "->", " ".join(build_eval_cmd(exp, run, Path("<deploy>"), exp["base_seed"],
                                                           exp["episodes"], exp["base_seed"] + exp["episodes"] - 1)))
        return
    run_experiment(exp, only=only)


if __name__ == "__main__":
    main()
