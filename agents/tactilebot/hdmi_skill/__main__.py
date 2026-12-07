"""Unified HDMI insertion skill entry point."""
import argparse
from datetime import datetime
import fcntl
import hashlib
import json
import math
import os
from pathlib import Path
import shlex
import signal
import subprocess
import sys
import time

from .collect.plan import default_plan, row_for
from .common import (DEV_BASE, DR, FROZEN, INSERT_V5_1, ROOT, RUNS, SKILL, atomic_text,
                     dev_seeds, external, read, seed_file, write)
from . import pins


TOOLS = SKILL / "tools"
ENV = dict(DISPLAY=":0", OMP_NUM_THREADS="4", OPENBLAS_NUM_THREADS="1",
           OMNI_KIT_ACCEPT_EULA="YES", ACCEPT_EULA="Y", PRIVACY_CONSENT="Y",
           XDG_SESSION_TYPE="x11", S3CTL_DRAIN_S="0", HEADLESS="0", WANDB_MODE="disabled")


def parse(argv):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    commands = parser.add_subparsers(dest="operation", required=True)
    for name in ("episode", "collect", "rollout"):
        sub = commands.add_parser(name, allow_abbrev=False)
        sub.add_argument("--out", type=Path)
        sub.add_argument("--record", action="store_true")
        sub.add_argument("--dry-run", action="store_true")
        if name == "episode":
            sub.add_argument("--slot", type=int, default=1, choices=range(1, 41), metavar="1..40")
            sub.add_argument("--plan-dir", type=Path)
        else:
            sub.add_argument("--episodes", type=int, required=True)
        if name == "collect":
            sub.add_argument("--seed-base", type=int, default=DEV_BASE + 10000)
            sub.add_argument("--nominal", action="store_true",
                             help="DR/noise off; use slot-1 geometry for the paired smoke")
        if name == "rollout":
            sub.add_argument("--mode", choices=("deploy", "act_only"), required=True)
            sub.add_argument("--seeds", type=Path, help="JSON list of unique development seeds")
            sub.add_argument("--registry_strict", dest="registry_strict", action="store_true", default=True)
            sub.add_argument("--no-registry-strict", dest="registry_strict", action="store_false")
    commands.add_parser("verify").add_argument("--dry-run", action="store_true")
    return parser.parse_args(argv)


def output_path(args, target):
    if args.out is None:
        now = datetime.now()
        slot = target.split(".")[1]
        stem = f"{now:%Y%m%d}-{slot}-{args.operation}"
        for name in (stem, f"{stem}-{now:%H%M%S}"):
            out = RUNS / name
            if args.dry_run:
                if not out.exists() and not out.is_symlink():
                    return out
                continue
            try:
                out.mkdir(parents=True)
            except FileExistsError:
                continue
            return out
        raise ValueError("default run folders already exist; use --out to choose a run folder")
    out = (RUNS / args.out).resolve()
    if out == RUNS.resolve() or not out.is_relative_to(RUNS.resolve()) or out.is_relative_to(FROZEN):
        raise ValueError("output must be a child of agents/tactilebot/var/runs")
    return out


def plan_rows(args):
    if args.operation == "episode":
        if args.plan_dir is None:
            plan = default_plan()
        else:
            from .registry.hdmi_insert_v5_1.run_snapshot import read_plan

            directory = external(args.plan_dir)
            for name in ("heldout.json", "heldout.sha256"):
                external(directory / name)
            if (directory / "heldout.json").stat().st_size > 1_000_000:
                raise ValueError("plan file is too large")
            plan, _ = read_plan(directory)
            dev_seeds([row["seed"] for row in plan])
            for row in plan:
                condition = row["condition"]
                if (not isinstance(condition, list) or len(condition) != 5 or
                        not all(type(x) in (int, float) and math.isfinite(x) for x in condition[1:])):
                    raise ValueError("invalid development geometry")
            # The route only uses the geometry and seed. Keep the plan label local.
            plan = [dict(seed=row["seed"], condition=["DEV", *row["condition"][1:]])
                    for row in plan]
        return [plan[args.slot - 1]], plan
    count = args.episodes
    if not 1 <= count <= 100000:
        raise ValueError("episodes must be in [1, 100000]")
    if args.operation == "collect":
        start = args.seed_base
        enabled = not args.nominal
        seeds = dev_seeds(list(range(start, start + count)))
    else:
        enabled = True
        seeds = seed_file(args.seeds) if args.seeds else list(range(DEV_BASE + 20000, DEV_BASE + 20000 + count))
        if len(seeds) != count:
            raise ValueError("seed file must contain exactly --episodes seeds")
    config = read(DR)
    return [row_for(seed, i, config, enabled) for i, seed in enumerate(seeds, 1)], None


def environment(attempt):
    runtime = os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}"
    return dict(ENV, XDG_RUNTIME_DIR=runtime, XAUTHORITY=f"{runtime}/gdm/Xauthority",
                XDG_CACHE_HOME=str(attempt / "cache"), TMPDIR=str(attempt / "tmp"),
                TORCH_HOME=os.environ.get("TORCH_HOME", str(Path.home() / ".cache/torch")))


def prior_rows(out):
    journal = out / "episodes.jsonl"
    rows = {}
    if journal.exists():
        with journal.open() as stream:
            rows = {row["id"]: row for row in map(json.loads, stream)}
    # Recover the latest receipt if interrupted between summary and journal writes.
    for receipt in (out / "episodes").glob("*/attempt*/summary.json"):
        if not receipt.resolve().is_relative_to(out):
            continue
        row = read(receipt)
        previous = rows.get(row["id"])
        revision = int(receipt.parent.name.removeprefix("attempt"))
        if previous is None or revision > int(Path(previous["attempt"]).name.removeprefix("attempt")):
            rows[row["id"]] = row
    return rows


def completed(row, out, record):
    if row is None or not row["finished"] or row.get("tactile_fresh") is not True:
        return False
    from .record.capture import validate
    try:
        validate(out / row["capture"])
        return not record or (out / "videos" / f'{row["id"]}.mp4').stat().st_size > 0
    except (OSError, ValueError, KeyError):
        return False


def make_job(args, root, row, ordinal, plan, prior):
    episode_id = f"{ordinal:05d}"
    base = root / "episodes" / episode_id
    retry = 1
    while (base / f"attempt{retry}").exists():
        retry += 1
    attempt = base / f"attempt{retry}"
    if not attempt.resolve().is_relative_to(root):
        raise ValueError("episode output escapes the run directory")
    paired_plan = plan
    if args.operation == "collect":
        # Reuse the registered 40-row invocation with this independent row as slot 1.
        paired_plan = [row, *(entry for entry in default_plan() if entry["seed"] != row["seed"])][:40]
    capture = (attempt / "video_frames.hdf5" if args.operation != "collect" and args.record
               else attempt / "dataset/hdf5" / f"{ordinal}.hdf5")
    job = dict(operation=args.operation, mode=getattr(args, "mode", None),
               slot=args.slot if args.operation == "episode" else 1,
               row=row, record=args.record, out=str(attempt / "episode"),
               plan=str(attempt / "plan"), capture=str(capture))
    command = [sys.executable, "-I", "-B", str(TOOLS / "launch.py"), "_worker", str(attempt / "job.json")]
    skip = args.operation == "collect" and completed(prior.get(episode_id), root, args.record)
    return episode_id, attempt, job, paired_plan, command, skip


def print_job(attempt, command, skip):
    env = environment(attempt)
    inherited_cuda = os.environ.get("CUDA_VISIBLE_DEVICES")
    if inherited_cuda is not None:
        env["CUDA_VISIBLE_DEVICES"] = inherited_cuda
    prefix = "skip finished" if skip else "run"
    print(f"{prefix} | cwd={shlex.quote(str(ROOT))} | out={shlex.quote(str(attempt / 'episode'))}", flush=True)
    if not skip:
        assignment = " ".join(f"{key}={shlex.quote(value)}" for key, value in env.items())
        print(f"  {assignment} {shlex.join(command)}")


def collect_metrics(out):
    native = read(out / "results.json")
    if not isinstance(native, list) or len(native) != 1:
        raise ValueError("expected one simulator result")
    native = native[0]
    score = read(out / "result.json") if (out / "result.json").is_file() else {}
    r13 = score.get("raw_R13_deg")
    if r13 is None:
        traces = list(out.glob("vision_entry_s*/diagnostic.npz"))
        if len(traces) == 1:
            import numpy as np
            from .common import load
            monitor = FROZEN / "snapshots/l1_f3f_v51/hdmi_gates/hdmimon/data.py"
            with np.load(traces[0], allow_pickle=False) as trace:
                r13 = load("_hdmi_r13", monitor).r13_from_diag(
                    trace["tick"], trace["phase"], trace["phase_names"],
                    trace["plug_in_hand_m_wxyz"], trace["socket_primitive_peak_N"],
                    trace["motion_start_tick"], float(trace["dt_s"]))["r13_deg"]
    if r13 is not None and not math.isfinite(r13):
        r13 = None
    return dict(outcome=native["outcome"], seated=native["truth_seated"], r13_deg=r13,
                peak_forces_n={key: native.get(key) for key in
                               ("peak_entry_n", "peak_in_hole_n", "peak_withdraw_n", "peak_cap3_n")},
                truth_depth_mm=native.get("truth_depth_mm"),
                loaded_peak_inhand_deg=native.get("loaded_peak_inhand_deg"),
                residual_inhand_rot_out_deg=native.get("residual_inhand_rot_out_deg"),
                reason=score.get("stop_reason") or native.get("termination_reason") or native["outcome"])


def invoke(attempt, command, log):
    with subprocess.Popen(command, cwd=ROOT, env=dict(os.environ, **environment(attempt)),
                          stdout=log, stderr=subprocess.STDOUT, start_new_session=True) as child:
        try:
            return child.wait(timeout=1800)
        except (subprocess.TimeoutExpired, KeyboardInterrupt):
            try:
                os.killpg(child.pid, signal.SIGTERM)
                child.wait(timeout=15)
            except subprocess.TimeoutExpired:
                os.killpg(child.pid, signal.SIGKILL)
                child.wait()
            except ProcessLookupError:
                pass
            raise


def run_job(root, episode_id, attempt, job, plan, command):
    attempt.mkdir(parents=True)
    (attempt / "cache").mkdir()
    (attempt / "tmp").mkdir()
    if plan is not None:
        directory = Path(job["plan"])
        directory.mkdir()
        payload = json.dumps(plan, allow_nan=False).encode()
        (directory / "heldout.json").write_bytes(payload)
        (directory / "heldout.sha256").write_text(f"{hashlib.sha256(payload).hexdigest()}  heldout.json\n")
    write(attempt / "job.json", job)
    started = time.monotonic()
    capture = Path(job["capture"])
    row = dict(id=episode_id, tokens=0, outcome="infrastructure_failure", seated=None,
               peak_forces_n={}, r13_deg=None, reason=None, finished=False,
               attempt=str(attempt.relative_to(root)), capture=str(capture.relative_to(root)))
    if job["record"]:
        row["record_ok"] = False
    collect = job["operation"] == "collect"
    if collect:
        from .collect.tactile_gate import check, empty_summary

        row.update(tactile_fresh=False, tactile_freshness=empty_summary())
    try:
        with (attempt / "sim.log").open("xb") as log:
            returncode = invoke(attempt, command, log)
        if (Path(job["out"]) / "results.json").is_file():
            row.update(collect_metrics(Path(job["out"])))
        if returncode:
            raise RuntimeError(f"simulator exit {returncode}")
        if not (Path(job["out"]) / "results.json").is_file():
            raise RuntimeError("missing simulator result")
        if collect:
            from .record.capture import validate
            validate(capture)
            tactile = check(capture)
            row.update(tactile_fresh=tactile["passed"], tactile_freshness=tactile)
        if job["record"]:
            from .record.encode import encode_hdf5
            stats = encode_hdf5(capture, root / "videos" / f"{episode_id}.mp4",
                                collection=collect)
            row.update(record_ok=stats["record_ok"], recording=stats)
        if collect and not row["tactile_fresh"]:
            raise RuntimeError("A5 tactile freshness gate failed")
        row["finished"] = True
    except (OSError, ValueError, KeyError, RuntimeError, subprocess.SubprocessError) as error:
        row["reason"] = str(error) if type(error) is RuntimeError else type(error).__name__
    row["wall_s"] = round(time.monotonic() - started, 3)
    write(attempt / "summary.json", row)
    return row


def run_unified(args):
    target = pins.select(args.operation, getattr(args, "mode", None))
    rows, plan = plan_rows(args)
    strict = getattr(args, "registry_strict", True)
    if strict:
        pins.check(target)
    root = output_path(args, target)
    if args.dry_run:
        print(f"registry={'passed' if strict else 'skipped'} node={target} run={root}")
        prior = prior_rows(root)
        for i, row in enumerate(rows, getattr(args, "slot", 1)):
            _, attempt, _, _, command, skip = make_job(args, root, row, i, plan, prior)
            print_job(attempt, command, skip)
        return 0
    if args.out is not None:
        root.mkdir(parents=True, exist_ok=True)
    with (root / ".run.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        flags = {key: str(value) if isinstance(value, Path) else value for key, value in vars(args).items()}
        revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
        meta = dict(flags=flags, node=target, registry_check="passed" if strict else "skipped",
                    git_rev=revision, input_sha256=hashlib.sha256(json.dumps([rows, plan]).encode()).hexdigest(),
                    selected_rows_sha256=hashlib.sha256(json.dumps(rows, sort_keys=True).encode()).hexdigest())
        metadata = root / "run_meta.json"
        if metadata.exists():
            previous = read(metadata)
            previous.pop("recordings", None)
            previous.setdefault("selected_rows_sha256", meta["selected_rows_sha256"])
            if args.operation == "collect" and previous.get("node") != target:
                nodes, _ = pins.registry()
                if previous.get("node") in nodes[target]["aliases"]:
                    previous["node"] = target
            if args.operation != "collect" or previous != meta:
                raise ValueError("existing run has a different configuration or is not resumable")
        write(metadata, meta)
        prior = prior_rows(root)
        failed = False
        for i, row in enumerate(rows, getattr(args, "slot", 1)):
            episode_id, attempt, job, bound_plan, command, skip = make_job(args, root, row, i, plan, prior)
            print_job(attempt, command, skip)
            if not skip:
                result = run_job(root, episode_id, attempt, job, bound_plan, command)
                prior[episode_id] = result
                failed |= not result["finished"]
            if args.record:
                if args.operation != "collect":
                    failed |= prior[episode_id].get("record_ok") is False
                write(metadata, dict(meta, recordings={
                    key: row.get("recording", {"record_ok": row.get("record_ok")})
                    for key, row in sorted(prior.items())
                }))
            atomic_text(root / "episodes.jsonl",
                        "".join(json.dumps(prior[key], allow_nan=False) + "\n" for key in sorted(prior)))
        return int(failed)


def verify(dry_run):
    status = 0
    for script in (TOOLS / "verify_registry.py", INSERT_V5_1 / "verify_registry.py"):
        command = [sys.executable, "-I", "-B", str(script)]
        if dry_run:
            print(f"cwd={ROOT} CUDA_VISIBLE_DEVICES='' {shlex.join(command)}")
        else:
            status |= subprocess.run(command, cwd=ROOT, env=dict(os.environ, CUDA_VISIBLE_DEVICES="")).returncode
    return int(bool(status))


def main(argv=None):
    args = parse(argv)
    try:
        if args.operation == "verify":
            return verify(args.dry_run)
        return run_unified(args)
    except (KeyError, OSError, ValueError, RuntimeError) as error:
        # Avoid echoing untrusted input paths, row data, and evidence identities.
        detail = str(error) if type(error) is ValueError and not isinstance(error, json.JSONDecodeError) else type(error).__name__
        print(f"hdmi_skill: {detail}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
