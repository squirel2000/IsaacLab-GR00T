"""Kinematic bodies lose their implied velocity in SolverVBD when a per-world reset runs before every step.

A cloth patch rests on a kinematic box in world 0. The box is driven +x by writing body_q every step (the usual way to
drive a kinematic body). Case A steps normally. Case B also calls solver.reset(state, world_mask=[world 0], flags=0)
before every step, which is what Isaac Lab 3.0's NewtonManager does for any world whose root transform was written.
VBD rebaselines the rigid pose history on reset, so in case B the box looks static and friction no longer drags the
cloth. Run on CPU:  python vbd_kinematic_reset_repro.py
"""
import numpy as np
import warp as wp
import newton
from newton.solvers import SolverVBD

wp.config.log_level = wp.LOG_WARNING
newton.use_coord_layout_targets = True
DT, STEPS, SPEED = 1.0 / 240.0, 120, 0.05  # box moves 0.05 m/s along +x -> 25 mm over the run


def build():
    b = newton.ModelBuilder()
    b.begin_world()
    box = b.add_body(xform=wp.transform((0.0, 0.0, 0.05), wp.quat_identity()), mass=1.0)
    b.add_shape_box(box, hx=0.10, hy=0.10, hz=0.05, cfg=newton.ModelBuilder.ShapeConfig(mu=1.0))
    b.body_flags[box] = int(newton.BodyFlags.KINEMATIC)
    b.add_cloth_grid(pos=wp.vec3(-0.04, -0.04, 0.104), rot=wp.quat_identity(), vel=wp.vec3(0.0, 0.0, 0.0),
                     dim_x=8, dim_y=8, cell_x=0.01, cell_y=0.01, mass=0.0005,
                     tri_ke=1e3, tri_ka=1e3, tri_kd=1e-3, particle_radius=0.003)
    b.end_world()
    b.color()
    model = b.finalize(device="cpu")
    model.soft_contact_mu = 1.0
    return model, box


def run(reset_each_step):
    model, box = build()
    solver = SolverVBD(model, iterations=10)
    s0, s1 = model.state(), model.state()
    control = model.control()
    pipeline = newton.CollisionPipeline(model)
    contacts = pipeline.contacts()
    mask = wp.array([True, False], dtype=wp.bool, device="cpu")  # world 0 only (last entry = global world -1)
    x0 = s0.particle_q.numpy()[:, 0].mean()
    for step in range(STEPS):
        q = s0.body_q.numpy()
        q[box][0] = SPEED * DT * (step + 1)  # drive the kinematic box: write its pose every step
        s0.body_q.assign(q)
        qd = s0.body_qd.numpy()
        qd[box][:3] = (SPEED, 0.0, 0.0)
        s0.body_qd.assign(qd)
        if reset_each_step:
            solver.reset(s0, world_mask=mask, flags=0)
        pipeline.collide(s0, contacts)
        s0.clear_forces()
        solver.step(s0, s1, control, contacts, DT)
        s0, s1 = s1, s0
    box_dx = s0.body_q.numpy()[box][0] * 1000
    cloth_dx = (s0.particle_q.numpy()[:, 0].mean() - x0) * 1000
    return box_dx, cloth_dx


if __name__ == "__main__":
    print(f"newton {newton.__version__}, warp {wp.__version__}")
    for name, flag in (("A: no reset", False), ("B: reset(world_mask) each step", True)):
        box_dx, cloth_dx = run(flag)
        print(f"{name:32s} box moved {box_dx:6.1f} mm, cloth dragged {cloth_dx:6.1f} mm")
