"""Interface of the environment for skills and policies: reset, step, state, image, touch; grade and truth only for scoring.

World frame: x forward, y left, z up, origin on the floor under the robot base. Units: m, N, N m, rad, s. Quaternions: x, y, z, w.
One step lasts 0.02 s. All poses are of the TCP of the operating hand, which holds the plug at the start of an episode.
"""
import numpy as np
from scipy.spatial.transform import Rotation

from hdmi_env.config.load import load
from hdmi_env.control.hand import ForceStop, Hand
from hdmi_env.env import grading
from hdmi_env.env.cell import CAMERAS, DT
from hdmi_env.env.labels import Labeler, smooth
from hdmi_env.env.starts import begin, diagnose
from hdmi_env.sensors.view import camera_depth

STEP = 0.02  # s
LIMIT = 60.0  # s, an episode; the check motion needs 10-15 s
GELS = ("gel1", "gel2")
IMAGES = (*CAMERAS, *(f"{n}_depth" for n in CAMERAS), *GELS, *(f"{n}_raw" for n in GELS))


def pose7(t: np.ndarray) -> np.ndarray:
    return np.r_[t[:3, 3], Rotation.from_matrix(t[:3, :3]).as_quat()]


def matrix(p) -> np.ndarray:
    t = np.eye(4)
    t[:3, 3], t[:3, :3] = p[:3], Rotation.from_quat(p[3:7]).as_matrix()
    return t


class EpisodeOver(RuntimeError):
    """The time limit has passed; call reset."""


class HdmiEnv:
    def __init__(self, cell, mode: str | None = None):
        """mode = position | admittance | impedance; without it the default of config/control.yaml."""
        self.cell, self.mode, self.lim = cell, mode or load("control")["mode"], load("success")
        self.base = np.array([0, 0, cell.r["base_height"]])
        self.hand = None

    # --- control
    def reset(self, seed: int = 0, start: str = "normal", socket_error=(0.0, 0.0)) -> dict:
        """New episode. start = one of env.starts.STARTS; socket_error = (mm, deg), constant error of the socket pose that state() reports."""
        rng = np.random.default_rng(seed)
        way, turn = rng.normal(size=2), rng.normal(size=3)
        seen = np.eye(4)
        seen[:3, 3] = self.cell.mouth()
        seen[:2, 3] += socket_error[0] * 1e-3 * way / np.linalg.norm(way)
        seen[:3, :3] = Rotation.from_rotvec(np.radians(socket_error[1]) * turn / np.linalg.norm(turn)).as_matrix()
        self.seen, self.tared = pose7(seen), None
        self.cell.push()
        begin(self.cell, start, rng, lambda: self._zero(seed))
        self.hand.look()
        self.start, self.began = start, self.cell.time
        self.hand.control.start(self.cell.target[0, self.cell.arm_ids].cpu().numpy().astype(float))
        self.hand.q, self.hand.goal = self.hand.control.q, self.cell.arm.tcp(self.hand.control.q)
        self.cell.drive(self.hand.control.drive)
        self.found = diagnose(self.cell, self.lim)
        self.labeler = Labeler(self.cell.c["insertion_depth"], self.lim["seat_max_gap"], wrong=start != "normal")
        self.steps, self.stopped, self.noise = [], None, np.random.default_rng(seed)
        return self.state()

    def _zero(self, seed):
        self.hand = Hand(self.cell, self.mode, seed)
        self.cell.drive(True)
        self.cell.step()
        self.hand.state = self.cell.arm_state()
        self.hand.tare()

    def phase(self, name: str) -> np.ndarray:
        """Take stiffness and force limit of a phase of config/control.yaml. Returns the pose that is commanded now; go on from there."""
        return self._out(self.hand.enter(name))

    def tare(self):
        """Zero the force estimate. Only without contact."""
        self.hand.tare()

    def step(self, action, press: float = 0.0) -> dict:
        """action = TCP pose (7) and opening of one finger from contact [m]; anything below the plug's half thickness squeezes it.
        press = force along the socket axis on top of the pose, + = into the socket (not in position mode).
        Raises ForceStop above 50 N and EpisodeOver after the time limit; the arm then keeps its place."""
        if self.stopped or self.cell.time - self.began > LIMIT:
            raise EpisodeOver(self.stopped or f"{LIMIT:.0f} s are over")
        goal, before, n = matrix(action), self.hand.goal.copy(), int(round(STEP / DT))
        goal[:3, 3] -= self.base
        r = self.cell.r
        self.cell.grip(r["finger_force"] / 2) if action[7] < r["plug_half_thickness"] else self.cell.release(float(action[7]))
        first = self.hand.load[2]
        try:
            for i in range(n):
                between = goal.copy()
                between[:3, 3] = before[:3, 3] + (goal[:3, 3] - before[:3, 3]) * (i + 1) / n
                self.hand.tick(between, (0, 0, first + (press - first) * (i + 1) / n))
        except ForceStop as stop:
            self.stopped = str(stop)
            self.cell.drive(True)
            raise
        finally:
            self._note()
        return self.state()

    # --- what a skill or policy may use
    def _out(self, t) -> np.ndarray:
        t = t.copy()
        t[:3, 3] += self.base
        return pose7(t)

    def state(self) -> dict:
        """Signals that the real robot has too. The wrench has the errors measured on the real arm."""
        h = self.hand
        return dict(t=self.cell.time - self.began, joints=h.state[0].copy(), joints_commanded=h.q.copy(), joint_torques=h.state[1].copy(),
                    tcp=self._out(h.tcp()), tcp_goal=self._out(h.goal), opening=self.cell.opening(), wrench=h.wrench.copy(),
                    socket=self.seen.copy(), phase=h.phase)

    def image(self, name: str) -> np.ndarray:
        """One of IMAGES: RGB (h, w, 3) uint8; <camera>_depth (h, w) [m] with the errors of that camera, 0 = no value.
        gel1, gel2 = finger pictures straightened as by the SDK (300 x 200), <gel>_raw = as the finger camera sees them (480 x 640)."""
        if name not in IMAGES:
            raise ValueError(f"unknown image {name}; one of {IMAGES}")
        if name[:4] in GELS:
            t = self.cell.touch()[GELS.index(name[:4])]
            return (t.raw if name.endswith("_raw") else t.straight).cpu().numpy()
        camera = name.removesuffix("_depth")
        rgb, depth = self.cell.image(camera)
        if camera == name:
            return rgb
        model = self.cell.cam["head_model" if camera == "head" else "wrist_model"]
        return camera_depth(depth, self.cell.k[camera], model, self.noise)

    # --- only for scoring and diagnosis
    def _note(self):
        s, c = self.cell.plug_state(), self.cell
        latch = c.latch.reading()[1]
        on_fingers = self.hand.clean[2] - c.load_on_hand()[2]
        blocked = max(s.push - max(latch, 0.0), 0.0) + max(on_fingers if c.tip_gap() < 1e-4 else 0.0, 0.0)
        label, wrong = self.labeler(s.t, s.depth, s.lateral, blocked)
        self.steps.append(dict(state=s, label=label, wrong=wrong, blocked=blocked, latch=latch))

    def truth(self) -> dict:
        """Simulator truth. Never an input of a skill or a policy."""
        s = self.cell.plug_state()
        return dict(plug=pose7(self.cell.plug_pose()), socket=np.r_[self.cell.mouth(), 0, 0, 0, 1], depth=s.depth, lateral=s.lateral, tilt=s.tilt,
                    shift=s.shift, turn=s.turn, plug_force=self.cell.load_on_hand(), wrench_clean=self.hand.clean.copy(),
                    condition=diagnose(self.cell, self.lim), label=self.steps[-1]["label"] if self.steps else None)

    def labels(self) -> list[tuple[str, bool]]:
        """(what happens, deliberately wrong) of every step so far."""
        return list(zip(smooth([s["label"] for s in self.steps]), (s["wrong"] for s in self.steps)))

    def grade(self) -> dict:
        """Score of the episode so far, from simulator truth."""
        trace, lim, full = [s["state"] for s in self.steps], self.lim, self.cell.c["insertion_depth"]
        ticks = [r for r in self.hand.rows if r["t"] > self.began]
        push = np.array([r["push"] for r in ticks] or [0.0])
        return dict(inserted=grading.inserted(trace, lim, full), unplugged=bool(trace) and any(s.depth > full - lim["seat_max_gap"] for s in trace)
                    and grading.unplugged(trace[-1], lim), slipped=bool(trace) and grading.slipped(trace[-1], lim), max_push=float(push.max()),
                    max_pull=float(-push.min()), max_side=float(max([np.hypot(*r["plug_force"][:2]) for r in ticks] or [0.0])), start=self.start,
                    found=self.found, stopped=self.stopped, seconds=self.cell.time - self.began)

    def close(self):
        """The cell closes when its open_cell block ends."""
