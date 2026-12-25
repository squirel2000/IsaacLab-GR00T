"""Watch the check motion live in a window: bash agents/marvin-agentbot/hdmi_env/view.sh [--start on_face] [--mode impedance] [--socket_error 0.5]

It repeats until the window is closed. Physics runs on the processor (--device cpu), so other jobs on the graphics card are not disturbed.
Mouse: left turns the view, right drags a body, wheel zooms; the panel on the left shows contacts and collision shapes.
"""
import argparse
import os
import sys
import time

os.environ.setdefault("NVIDIA_OMNIVERSE_PRODUCT_TELEMETRY_DISABLED", "1")

import numpy as np  # noqa: E402
from PIL import Image  # noqa: E402
from isaaclab.app import add_launcher_args  # noqa: E402

from hdmi_env.control.check import Check  # noqa: E402
from hdmi_env.env.api import HdmiEnv  # noqa: E402
from hdmi_env.env.cell import open_cell  # noqa: E402
from hdmi_env.env.starts import STARTS  # noqa: E402


class Closed(Exception):
    """The window was closed."""


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--start", choices=STARTS, default="normal")
    p.add_argument("--mode", choices=("position", "admittance", "impedance"), help="without it the default of config/control.yaml")
    p.add_argument("--socket_error", type=float, default=0.5, help="mm")
    p.add_argument("--rounds", type=int, default=0, help="stop after so many rounds; 0 = until the window is closed")
    p.add_argument("--picture", help="save what the window shows in the middle of the first round; the path starts in var/hdmi_env")
    add_launcher_args(p)
    a = p.parse_args(["--viz", "newton", "--device", "cpu", *sys.argv[1:]])
    with open_cell(a, cameras=False, second_edge=a.start == "caught_inside") as cell:
        env, sim, drawn, cost = HdmiEnv(cell, a.mode), cell.sim, 0.0, 0.0
        look = cell.mouth() + (0, 0, 0.05)
        sim.set_camera_view(tuple(look + (0.24, 0.30, 0.10)), tuple(look))

        def watch(state):
            """Draw at most half of the time, so a busy graphics card slows the picture rate but hardly the motion."""
            nonlocal drawn, cost
            now = time.monotonic()
            if now - drawn < cost:
                return
            sim.render()
            drawn = time.monotonic()
            cost = max(drawn - now, 0.03)
            if a.picture and env.steps[-1]["state"].depth > 3.0:
                Image.fromarray(np.asarray(sim.visualizers[0].render_rgb_array())).save(a.picture)
                a.picture = None
            if not sim.is_running():
                raise Closed

        round_ = 0
        try:
            while not a.rounds or round_ < a.rounds:
                env.reset(round_, a.start, socket_error=(a.socket_error, 0.0))
                r = Check(env, watch).run()
                g = env.grade()
                print(f"round {round_}: {r.result}, inserted {g['inserted']}, unplugged {g['unplugged']}, push {g['max_push']:.1f} N", flush=True)
                round_ += 1
        except Closed:
            pass


if __name__ == "__main__":
    main()
