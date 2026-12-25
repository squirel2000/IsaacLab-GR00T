"""Does the plug slip between the two finger pads? Two pads squeeze the plug body while an axial load pulls on it."""
from dataclasses import dataclass

import numpy as np
import warp as wp

import newton
from newton.solvers import SolverMuJoCo

LOST = 5.0  # mm; past this the plug counts as pulled out


@dataclass(frozen=True)
class GripCfg:
    grip_n: float = 20.0  # per finger; GF220 rating
    friction: float = 1.0  # gel on plug housing, assumed until measured
    pull_n: float = 34.0
    hold_s: float = 2.0
    dt: float = 0.00025
    impratio: float = 1000.0  # 10 creeps 0.8 mm in 10 s; 5000 jumps


def needed_friction(pull_n: float, grip_n: float) -> float:
    return pull_n / (2 * grip_n)


def _mjcf(g: GripCfg) -> str:
    def geom(size, own, other, mass):
        return (f'<geom type="box" size="{size}" mass="{mass}" contype="{own}" conaffinity="{other}" condim="4" '
                f'friction="{g.friction} 0.005 0.0001" solref="{2 * g.dt} 1" solimp="0.99 0.999 0.0001"/>')
    pad = geom(".0099 .004 .0149", 2, 1, 0.1)  # GF220 gel face 19.8 x 29.8 mm
    return f"""<mujoco><worldbody><body name="plug"><freejoint/>{geom(".010 .0055 .0125", 1, 2, 0.03)}</body>
    <body name="a" pos="0 .0095 0"><joint name="ja" axis="0 -1 0" type="slide" damping="20"/>{pad}</body>
    <body name="b" pos="0 -.0095 0"><joint name="jb" axis="0 1 0" type="slide" damping="20"/>{pad}</body>
    </worldbody></mujoco>"""


def hold(g: GripCfg, device=None) -> dict:
    """shift_mm: plug movement under load (None = pulled out). creep_mm_10s: drift while the load is constant."""
    b = newton.ModelBuilder()
    b.add_mjcf(_mjcf(g))
    model = b.finalize(device=device)
    model.set_gravity((0.0, 0.0, 0.0))
    solver = SolverMuJoCo(model, solver="newton", integrator="implicitfast", cone="elliptic", impratio=g.impratio,
                          iterations=100, ls_iterations=50, tolerance=1e-8, njmax=200, nconmax=64,
                          use_mujoco_contacts=False)
    pipeline = newton.CollisionPipeline(model)  # MuJoCo Warp's own box contacts drop points for single steps
    contacts = pipeline.contacts()
    s0, s1, control = model.state(), model.state(), model.control()
    block = int(round(0.01 / g.dt / 2)) * 2

    def steps():
        nonlocal s0, s1
        for _ in range(block):
            pipeline.collide(s0, contacts)
            solver.step(s0, s1, control, contacts, g.dt)
            s0, s1 = s1, s0

    if model.device.is_cuda:
        with wp.ScopedCapture(device=device) as cap:
            steps()
        advance = lambda: wp.capture_launch(cap.graph)
    else:
        advance = steps

    def load(pull, blocks, ramp=False):
        for i in range(blocks):
            f = np.zeros(model.joint_dof_count, np.float32)
            f[2] = pull * ((i + 1) / blocks if ramp else 1.0)
            f[6:8] = g.grip_n
            control.joint_f.assign(f)
            advance()
        return float(s0.joint_q.numpy()[2] * 1e3)

    start = load(0.0, 40)
    loaded = load(g.pull_n, 50, ramp=True)
    end = load(g.pull_n, int(g.hold_s / 0.01))
    lost = not abs(end - start) < LOST
    return dict(shift_mm=None if lost else end - start, creep_mm_10s=None if lost else (end - loaded) * 10 / g.hold_s,
                slipped=lost, needed_friction=needed_friction(g.pull_n, g.grip_n))
