"""One full insertion and removal to check the environment, through env/api.py. Not a skill and not tuned for success.

It uses only what state() gives, as a skill would: the reached pose, the seen socket pose and the estimated force.
"""
from dataclasses import dataclass

import numpy as np

from hdmi_env.config.load import load
from hdmi_env.control.hand import ForceStop
from hdmi_env.env.api import STEP, EpisodeOver, HdmiEnv


@dataclass
class Outcome:
    result: str  # done | blocked | not_found | stuck_in | stopped
    seated: bool = False
    tries: int = 0
    searched: bool = False
    note: str = ""


class Check:
    def __init__(self, env: HdmiEnv, watch=lambda state: None):
        """watch(state) is called after every step, for films and plots."""
        self.env, self.s, self.watch = env, load("control"), watch
        self.now, self.full = env.state(), env.cell.c["insertion_depth"] * 1e-3
        self.mouth, self.reach = self.now["socket"][:3], env.cell.reach()
        self.goal, self.press = self.now["tcp_goal"].copy(), 0.0
        self.limits = {n: p["limit"] for n, p in self.s["phases"].items()}
        self.position = env.mode == "position"

    # --- readings
    def depth(self) -> float:
        """Believed plug depth [m]."""
        return self.mouth[2] + self.reach - self.now["tcp"][2]

    def force(self) -> float:
        return self.now["wrench"][2]

    # --- motion
    def _step(self, press=0.0):
        self.press = press
        self.now = self.env.step(np.r_[self.goal, 0.0], press)
        self.watch(self.now)

    def _enter(self, phase):
        self.goal = self.env.phase(phase)

    def _to(self, depth, speed=0.03):
        """Move the goal towards a believed plug depth, never faster than speed [m/s]."""
        self.goal[2] += np.clip(self.mouth[2] + self.reach - depth - self.goal[2], -speed * STEP, speed * STEP)

    def move(self, depth, speed, xy=None):
        end = np.array([*(self.goal[:2] if xy is None else xy), self.mouth[2] + self.reach - depth])
        start, n = self.goal[:3].copy(), max(int(np.ceil(np.linalg.norm(end - self.goal[:3]) / speed / STEP)), 1)
        for i in range(n):
            self.goal[:3] = start + (end - start) * (i + 1) / n
            self._step()

    def relax(self, seconds=0.3):
        """Let the push fade: the goal moves to the reached place while the wanted force goes to zero. A stiff arm needs it several times."""
        for _ in range(5 if self.position else 1):
            self._fade(seconds)
            if abs(self.force()) < 1.5:
                return

    def _fade(self, seconds):
        start, end, press, n = self.goal[:3].copy(), self.now["tcp"][:3].copy(), self.press, int(seconds / STEP)
        for i in range(n):
            a = (i + 1) / n
            self.goal[:3] = start + a * (end - start)
            self._step((1 - a) * press)

    def wait(self, seconds):
        for _ in range(int(round(seconds / STEP))):
            self._step()

    # --- the check
    def run(self) -> Outcome:
        out = Outcome("blocked")
        try:
            self._insert(out)
            self._enter("hold" if out.seated else "leave")
            self.relax()
            if out.seated:
                self.wait(2.2)
                out.result = "done" if self.unplug() else "stuck_in"
            self._enter("leave")
            self.move(-0.008, 0.03)
            self.wait(0.2)
        except (ForceStop, EpisodeOver) as stop:
            out.result, out.note = "stopped", str(stop)
        return out

    def _insert(self, out):
        self._enter("approach")
        self.move(-0.004, 0.04, self.mouth[:2])
        self.wait(0.3)
        self.env.tare()
        if not self.touch():
            out.searched = True
            if not self.search():
                out.result = "not_found"
                return
        while out.tries < self.s["tries"]:
            out.tries += 1
            if self.push(0.0002 * (out.tries - 1)):
                out.seated = True
                return
            self._enter("back_off")
            self.relax()
            self.move(self.depth() - self.s["back_off"], 0.01)

    def touch(self) -> bool:
        """Down to the first contact, then press a little: a plug in the hole goes on, a plug on the face does not."""
        self._enter("touch")
        while self.force() < self.s["touch_force"]:
            self._to(0.006, self.s["touch_speed"])
            self._step()
            if self.depth() > 0.0025:
                return True
        first = self.depth()
        self._enter("touch")
        for i in range(20):
            self._lean(self.limits["touch"] * min(1.0, i / 12))
        return self.depth() - first > self.s["sink"]

    def _lean(self, force):
        """Press with this force. Position following cannot; there the goal goes down until the force is reached."""
        if self.position:
            self.goal[2] += np.clip((self.force() - force) * 2e-5, -2e-4, 2e-4)
        self._step(force)

    def search(self) -> bool:
        """Spiral on the face with a light push until the plug sinks into the hole."""
        self._enter("search")
        s = self.s
        for _ in range(10):
            self._lean(s["search_force"])
        top, centre, angle, pitch = self.depth(), self.goal[:2].copy(), 0.0, s["spiral_pitch"] / (2 * np.pi)
        while pitch * angle < s["spiral_radius"]:
            angle += s["spiral_speed"] * STEP / max(pitch * angle, s["spiral_pitch"] / 2)
            self.goal[:2] = centre + pitch * angle * np.array([np.cos(angle), np.sin(angle)])
            self._lean(s["search_force"])
            top = min(top, self.depth())
            if self.depth() - top > s["sink"]:
                return True
        return False

    def push(self, wiggle: float) -> bool:
        """Push until the plug is seated: deep enough and the force rises. Force without depth means that something else stops it."""
        self._enter("insert")
        s, most, press, held, past = self.s, self.limits["insert"], max(self.force(), 0.0), 0, [self.depth()] * 3
        centre = self.goal[:2].copy()
        for i in range(int(8.0 / STEP)):
            deep = self.depth()
            past = past[1:] + [deep]
            slow = (deep - past[0]) / (2 * STEP) < s["insert_speed"]
            press = float(np.clip(press + (1 if slow else -4) * s["insert_ramp"] * STEP, 0, most))
            if self.position:
                self._to(0.02 if self.force() < most - 4 else 0.0, s["insert_speed"])
            else:
                self._to(min(deep + 0.0005, self.full + 0.0003))
            turn, r = 12 * i * STEP, wiggle * min(1.0, i * STEP / 0.5)
            self.goal[:2] = centre + r * np.array([np.cos(turn), np.sin(turn)])
            self._step(press)
            held = held + 1 if self.force() > most - 5 or (press == most and slow and not self.position) else 0
            if held >= 2 and self.depth() > self.full - s["seat_tolerance"]:
                return True
            if held >= 10:
                return False
        return False

    def unplug(self) -> bool:
        self._enter("unplug")
        s, press, past = self.s, 0.0, [self.depth()] * 3
        for _ in range(int(5.0 / STEP)):
            deep = self.depth()
            if deep < -0.001:
                self._enter("leave")
                self.relax(0.1)
                return True
            past = past[1:] + [deep]
            slow = (past[0] - deep) / (2 * STEP) < s["insert_speed"]
            press = float(np.clip(press + (1 if slow else -4) * s["unplug_ramp"] * STEP, 0, self.limits["unplug"]))
            self._to(-0.01, s["insert_speed"]) if self.position else self._to(deep - 0.0005)
            self._step(-press)
        return False
