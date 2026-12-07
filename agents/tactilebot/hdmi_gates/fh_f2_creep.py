"""Prepare and queue four detached F2 free-air creep probes."""
import argparse
import json
import os
import signal
import subprocess
import time

import numpy as np

from fh_f1_run import vision_result
from fh_f2_diag import wait_for_gpu
from fh_motion_replay import LIFT_MM, check_clearance, replay_commands
from skill_s1b_run import BASE, ROOT, infrastructure_failures, ps_snapshot, write

OUT = ROOT / "fh_f2_creep"
BASELINE = ROOT / "fh_f2_diag" / "o0.5_d0_t0"
SOURCE = BASELINE / "attempt1" / "vision_entry_s1" / "motion.json"
CONTROL = BASELINE / "control" / "attempt1"
HOLD = "fh_creep_hold"
TIMEOUT_S = 40 * 60

PROBES = (
    ("P_still_pre_align", "still_pre_align.json", "1e-3"),
    ("P_still_post_align", "still_post_align.json", "1e-3"),
    ("P_full_eps1e-4", None, "1e-4"),
    ("P_still_post_align_eps1e-4", "still_post_align.json", "1e-4"),
)


def prepare():
    source = json.loads(SOURCE.read_text())
    original = source["commands"]
    first_step = original[0]["step"]
    hold_steps = round(36 / source["dt_s"])
    for filename, cut, phase in (
        ("still_pre_align.json", 3066, "fh_observe_hold"),
        ("still_post_align.json", 3582, "fh_pre_descent_hold"),
    ):
        stop = first_step + cut
        prefix = [cmd for cmd in original if cmd["step"] < stop]
        last = prefix[-1]
        if last["step"] + last["steps"] != stop or last["phase"] != phase:
            raise ValueError(f"k={cut} does not end {phase}")
        end = last["hand_end_m_wxyz"]
        hold = dict(step=stop, steps=hold_steps, phase=HOLD,
                    hand_start_m_wxyz=end, hand_end_m_wxyz=end)
        motion = dict(source, commands=[*prefix, hold], descent_windows=[])
        targets = []
        ticks = replay_commands(motion, [0., 0., 1.],
                                lambda pose, *_: targets.append(pose))
        if ticks != cut + hold_steps or not np.array_equal(targets[-1], targets[-2]):
            raise ValueError("invalid hold duration or target")
        with (OUT / filename).open("x") as stream:
            json.dump(motion, stream, allow_nan=False)
            stream.write("\n")


def check_replay(attempt, motion, has_hold):
    result = vision_result(attempt, "vision_entry_replay")
    if result["outcome"] != "clear":
        raise ValueError(result.get("reason", result["outcome"]))
    check_clearance(result["min_clearance_mm"], result["peak_external_contact_n"])
    if result["lift_mm"] != LIFT_MM:
        raise ValueError("unexpected replay lift")
    commands = json.loads(motion.read_text())["commands"]
    expected = sum(cmd["steps"] for cmd in commands)
    with np.load(attempt / "vision_entry_s1" / "diagnostic.npz") as trace:
        ticks = trace["tick"]
        start = int(trace["motion_start_tick"])
        if (not len(ticks) or not np.all(np.diff(ticks) == 1) or start not in ticks
                or ticks[-1] - start != expected or result["ticks"] != expected):
            raise ValueError("diagnostic ticks do not cover the replay")
        if has_hold:
            count = commands[-1]["steps"]
            hold = trace["phase_names"][trace["phase"]] == HOLD
            if hold.sum() != count or not hold[-count:].all():
                raise ValueError("diagnostic ticks do not cover the hold phase")
            targets = trace["joint_target_rad"][-count - 1:]
            if not np.all(targets == targets[0]):
                raise ValueError("joint targets changed during the hold")


def run_episode(name, filename, eps):
    attempt = OUT / name / "attempt1"
    attempt.mkdir(parents=True)
    launch = dict(returncode=None, timed_out=False)
    started = None
    try:
        motion = SOURCE if filename is None else OUT / filename
        command = json.loads((CONTROL / "launch.json").read_text())["command"]
        for flag, value in (("--out", attempt), ("--fh-vision-replay-motion", motion),
                            ("--eps-velocity", eps)):
            command[command.index(flag) + 1] = str(value)
        if eps == "1e-4":
            command.append("--legacy-eps")
        launch["command"] = command
        while ps_snapshot()[1]["stdout"].strip():
            print(f"Waiting for the other simulator before {name}", flush=True)
            time.sleep(10)
        wait_for_gpu()

        with (attempt / "run.log").open("w") as log:
            started = time.monotonic()
            proc = subprocess.Popen(command, cwd=BASE, start_new_session=True,
                                    env=dict(os.environ, OMP_NUM_THREADS="4"),
                                    stdout=log, stderr=subprocess.STDOUT)
            launch["pid"] = proc.pid
            print(json.dumps(dict(episode=name, pid=proc.pid, command=command)), flush=True)
            try:
                proc.wait(timeout=TIMEOUT_S)
            except subprocess.TimeoutExpired:
                launch["timed_out"] = True
            finally:
                # The session belongs to this episode. Clean up conda descendants
                # even if the immediate child already exited.
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                launch["returncode"] = proc.wait()

        if launch["timed_out"]:
            raise ValueError("timeout after 40 min")
        if launch["returncode"]:
            raise ValueError(f"simulator exit {launch['returncode']}")
        errors = infrastructure_failures(attempt, launch["returncode"])
        if errors:
            raise ValueError(", ".join(errors))
        write(attempt / "launch.json", launch)
        check_replay(attempt, motion, has_hold=filename is not None)
    except Exception as error:
        launch["failure"] = " ".join(str(error).split()) or type(error).__name__
    finally:
        if started is not None:
            launch["runtime_s"] = round(time.monotonic() - started, 3)
        write(attempt / "launch.json", launch)
        print(json.dumps(dict(episode=name, **launch)), flush=True)
    return launch.get("failure")


def queue():
    failures = []
    for name, filename, eps in PROBES:
        try:
            failure = run_episode(name, filename, eps)
        except OSError as error:
            failure = " ".join(str(error).split())
            print(f"{name}: {failure}", flush=True)
        if failure:
            failures.append(f"{name}: {failure}")
    status = "FAIL:" + " | ".join(failures) if failures else "DONE"
    pending = OUT / ".status.tmp"
    pending.write_text(status + "\n")
    pending.replace(OUT / "STATUS")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("prepare", "queue"))
    if parser.parse_args().mode == "prepare":
        prepare()
    else:
        queue()
