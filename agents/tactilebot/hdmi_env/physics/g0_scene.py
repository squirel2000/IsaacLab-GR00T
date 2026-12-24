"""G0: the plug shell on a compliant holder, pushed into the socket and pulled out on a fixed path. Newton only."""
from dataclasses import asdict, dataclass

import numpy as np
import warp as wp
from scipy.spatial import ConvexHull

import newton
from newton.solvers import SolverMuJoCo

from .geometry import Hull, plug_hulls, socket_floor, socket_walls
from .latch import Latch, latch_force, make_latch

HOLDER = (0.5, 5e-4)  # kg, kg m2: a gripper-sized holder, so that the stiff springs stay stable
DAMP = (150.0, 150.0, 300.0, 0.1, 0.1)  # N s/m, N m s/rad
START = 2.0  # mm, plug tip above the mouth at the start


@dataclass(frozen=True)
class G0Cfg:
    dt: float = 0.00025
    offset_mm: float = 0.0
    tilt_deg: float = 0.0
    speed_mm_s: float = 10.0
    axial_n_mm: float = 250.0  # 0.004 mm/N flange compliance, measured in position-following mode
    lateral_n_mm: float = 50.0
    tilt_nm_rad: float = 20.0
    max_push: float = 60.0
    wall_friction: float = 0.2
    flipped: bool = False  # plug upside down
    stop_short_mm: float = 0.12  # stop before the floor: 0.08 mm of over-travel already adds 20 N


def mjcf(c: dict, g: G0Cfg) -> str:
    z0 = (c["insertion_depth"] / 2 + START) * 1e-3
    floor = socket_floor(c)
    pos, half = (" ".join(f"{v * 1e-3:.9g}" for v in t) for t in (floor.pos, floor.half))
    return f"""<mujoco>
    <default><geom friction="{g.wall_friction} 0.005 0.0001" solref="{2 * g.dt} 1" solimp="0.99 0.999 0.0001" condim="3"/></default>
    <worldbody><geom name="floor" type="box" pos="{pos}" size="{half}"/><body name="plug" pos="0 0 {z0}">
      <joint name="x" type="slide" axis="1 0 0"/><joint name="y" type="slide" axis="0 1 0"/>
      <joint name="z" type="slide" axis="0 0 1"/><joint name="rx" type="hinge" axis="1 0 0"/>
      <joint name="ry" type="hinge" axis="0 1 0"/>
      <inertial pos="0 0 0" mass="{HOLDER[0]}" diaginertia="{HOLDER[1]} {HOLDER[1]} {HOLDER[1]}"/>
    </body></worldbody></mujoco>"""


def _mesh(solid: Hull) -> newton.Mesh:
    """Closed triangle mesh of a convex solid, normals outwards."""
    p = np.array(solid.points, np.float64) * 1e-3
    h = ConvexHull(p)
    out = [t if np.dot(np.cross(p[t[1]] - p[t[0]], p[t[2]] - p[t[0]]), e[:3]) > 0 else t[::-1]
           for t, e in zip(h.simplices, h.equations)]
    return newton.Mesh(p.astype(np.float32), np.array(out, np.int32).reshape(-1))


def build(c: dict, g: G0Cfg, device=None) -> newton.Model:
    b = newton.ModelBuilder()
    b.add_mjcf(mjcf(c, g))
    for body, solids in ((-1, socket_walls(c)), (0, plug_hulls(c, g.flipped))):
        for s in solids:
            b.add_shape_convex_hull(body, mesh=_mesh(s), label=s.name,
                                    cfg=newton.ModelBuilder.ShapeConfig(mu=g.wall_friction, density=0.0))
    model = b.finalize(device=device)
    model.set_gravity((0.0, 0.0, 0.0))
    floor = next(i for i, n in enumerate(model.shape_label) if n.endswith("floor"))
    for name in ("condim", "geom_solimp", "solref", "solref_mode"):  # give the hulls the contact settings of the MJCF
        a = getattr(model.mujoco, name)
        a.assign(np.repeat(a.numpy()[floor:floor + 1], model.shape_count, axis=0))
    return model


@wp.kernel
def drive(q: wp.array(dtype=wp.float32), qd: wp.array(dtype=wp.float32), goal: wp.array(dtype=wp.float32),
          rate: wp.array(dtype=wp.float32), gain: wp.array(dtype=wp.float32), damp: wp.array(dtype=wp.float32),
          max_push: wp.float32, dt: wp.float32, latch: Latch, mem: wp.array(dtype=wp.float32),
          f: wp.array(dtype=wp.float32)):
    goal[2] = goal[2] + rate[0] * dt
    for i in range(5):
        f[i] = gain[i] * (goal[i] - q[i]) - damp[i] * qd[i]
    push = wp.clamp(gain[2] * (goal[2] - q[2]), -max_push, max_push)
    depth = -(q[2] + START * 0.001)
    held = latch_force(latch, depth, depth - mem[0], mem[1])
    mem[0] = depth
    mem[1] = held
    mem[2] = wp.max(mem[2], held)  # peak while pushing in
    mem[3] = wp.min(mem[3], held)  # peak while pulling out
    mem[4] = push
    mem[6] = wp.max(mem[6], -push)  # hand force while pushing in
    mem[7] = wp.max(mem[7], push)  # hand force while pulling out
    f[2] = push + held + damp[2] * (rate[0] - qd[2])


@wp.kernel
def deepest(dist: wp.array(dtype=wp.float32), count: wp.array(dtype=wp.int32), mem: wp.array(dtype=wp.float32)):
    i = wp.tid()
    if i < count[0]:
        wp.atomic_max(mem, 5, -dist[i])


def run(c: dict, g: G0Cfg, device=None) -> dict:
    """Insert, relax the push, pull out. Returns peaks, pose at the seat and the deepest wall penetration."""
    model = build(c, g, device)
    solver = SolverMuJoCo(model, solver="newton", integrator="implicitfast", cone="elliptic", impratio=10.0,
                          iterations=100, ls_iterations=50, tolerance=1e-8, njmax=600, nconmax=160,
                          use_mujoco_contacts=False)
    pipeline = newton.CollisionPipeline(model)  # MuJoCo Warp's own box contacts drop points for single steps
    contacts = pipeline.contacts()
    s0, s1, control = model.state(), model.state(), model.control()
    arr = lambda v: wp.array(np.asarray(v, np.float32), device=device)
    goal = arr([g.offset_mm * 1e-3, 0, 0, np.radians(g.tilt_deg), 0])
    s0.joint_q.assign(goal)
    rate, mem, latch = arr([0.0]), arr(np.zeros(8)), make_latch(c, device)
    gain = arr([g.lateral_n_mm * 1e3] * 2 + [g.axial_n_mm * 1e3] + [g.tilt_nm_rad] * 2)
    damp = arr(DAMP)
    block = int(round(0.01 / g.dt / 2)) * 2

    def steps():
        nonlocal s0, s1
        for _ in range(block):
            wp.launch(drive, 1, [s0.joint_q, s0.joint_qd, goal, rate, gain, damp, g.max_push, g.dt, latch, mem],
                      [control.joint_f], device=device)
            pipeline.collide(s0, contacts)
            solver.step(s0, s1, control, contacts, g.dt)
            wp.launch(deepest, solver.mjw_data.contact.dist.shape[0],
                      [solver.mjw_data.contact.dist, solver.mjw_data.nacon, mem], device=device)
            s0, s1 = s1, s0

    if model.device.is_cuda:
        with wp.ScopedCapture(device=device) as cap:
            steps()
        advance = lambda: wp.capture_launch(cap.graph)
    else:
        advance = steps

    trace, seat, full = [], None, c["insertion_depth"]

    def sample(phase):
        advance()
        q, m = s0.joint_q.numpy(), mem.numpy()
        depth, tilt = float(m[0] * 1e3), float(np.degrees(np.hypot(q[3], q[4])))
        lateral = float(np.hypot(q[0], q[1]) * 1e3)
        trace.append(dict(phase=phase, depth=depth, lateral=lateral, tilt=tilt, latch=float(m[1]), push=float(m[4])))
        return trace[-1]

    rate.assign([-g.speed_mm_s * 1e-3])
    for _ in range(int((full + START + 1.5) / g.speed_mm_s / (block * g.dt))):  # 1.5 mm over-travel
        if sample("insert")["depth"] >= full - g.stop_short_mm:
            break
    rate.assign([0.0])
    for _ in range(50):  # relax: the hand follows the plug until it no longer pushes, but keeps the grip
        target = goal.numpy()
        target[2] = s0.joint_q.numpy()[2]
        goal.assign(target)
        seat = sample("hold")
    rate.assign([g.speed_mm_s * 1e-3])
    for _ in range(int((full + 8.0) / g.speed_mm_s / (block * g.dt))):
        if sample("unplug")["depth"] < -5.0:
            break
    m = mem.numpy()
    return dict(cfg=asdict(g), seated=dict(seat), latch_in=float(m[2]), latch_out=float(-m[3]),
                insert_peak=float(m[6]), unplug_peak=float(m[7]),
                penetration_mm=float(m[5] * 1e3), out=trace[-1]["depth"] < -5.0, trace=trace)
