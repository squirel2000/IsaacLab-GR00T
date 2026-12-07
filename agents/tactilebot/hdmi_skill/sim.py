"""One isolated worker. Importing this file alone leaves Isaac unloaded."""
import ast
import functools
import os
from pathlib import Path
import sys

from .common import DR, INSERT_V5_1, read, write
from .collect.noise import Noise
from .collect.runtime import Runtime
from .record.capture import Capture


def run_native(job, out, capture, config):
    from .registry.hdmi_insert_v5_1 import run_snapshot

    if capture is not None or job["operation"] == "collect":
        row = job["row"]
        runtime = None
        if job["operation"] == "collect":
            noise = Noise(row["seed"], config, row["noise_enabled"])
            runtime = Runtime(row, config, noise, out)

        def install(function):
            @functools.wraps(function)
            def build(*args, **kwargs):
                if runtime is not None:
                    runtime.install()
                    write(out / "episode_dr_noise.json",
                          dict(row=row, config=config, brightness_gain=runtime.noise.gain,
                               rng_streams=dict(brightness=8000, control=8001, recorder=8002)))
                if capture is not None:
                    capture.install()
                return function(*args, **kwargs)
            return build

        def finish(function):
            @functools.wraps(function)
            def episode(*args, **kwargs):
                try:
                    return function(*args, **kwargs)
                finally:
                    if capture is not None:
                        capture.finish()
            return episode

        original = run_snapshot.simulator_code

        def simulator_code(frozen_entry, route, output):
            relocate = frozen_entry.relocated_tree

            def relocated_tree(current_route):
                tree = relocate(current_route)
                for name, decorator in (("build_task", "install"), ("run_vision_entry", "finish")):
                    function, = [node for node in tree.body
                                 if isinstance(node, ast.FunctionDef) and node.name == name]
                    function.decorator_list.append(ast.parse(
                        f'__import__("hdmi_skill.sim", fromlist=["{decorator}"])._{decorator}',
                        mode="eval").body)
                if job["record"] and job["operation"] == "episode":
                    task, = [node for node in tree.body
                             if isinstance(node, ast.ClassDef) and node.name == "LabTask"]
                    setup, = [node for node in task.body
                              if isinstance(node, ast.FunctionDef) and node.name == "_setup_scene"]
                    setup.decorator_list.append(ast.parse(
                        '__import__("hdmi_skill.sim", fromlist=["_scene_setup"])._scene_setup',
                        mode="eval").body)
                return ast.fix_missing_locations(tree)

            frozen_entry.relocated_tree = relocated_tree
            return original(frozen_entry, route, output)

        globals().update(_install=install, _finish=finish)
        if job["record"] and job["operation"] == "episode":
            globals()["_scene_setup"] = capture.scene_setup
        run_snapshot.simulator_code = simulator_code

    sys.argv = [str(INSERT_V5_1 / "run_snapshot.py"), str(job["slot"]),
                "--plan-dir", job["plan"], "--out", str(out)]
    run_snapshot.main()


def main(path):
    if not sys.dont_write_bytecode or os.environ.get("DISPLAY") != ":0":
        raise ValueError("expected -B and windowed DISPLAY=:0")
    job = read(Path(path))
    out = Path(job["out"])
    config = read(DR)
    row = job["row"]
    collect = job["operation"] == "collect"
    capture = None
    if collect:
        noise = Noise(row["seed"], config, row["noise_enabled"], stream=8002)
        capture = Capture(Path(job["capture"]), noise)
    elif job["record"]:
        from .record.video import VideoCapture
        capture = VideoCapture(Path(job["capture"]), mode=job["mode"])
    if job["operation"] == "rollout":
        from .rollout.worker import run
        run(row, out, job["mode"], capture)
    else:
        run_native(job, out, capture, config)
