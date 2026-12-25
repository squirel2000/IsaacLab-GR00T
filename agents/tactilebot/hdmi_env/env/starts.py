"""Start states of an episode: a normal one and six that already went wrong. diagnose() names the state from simulator truth."""
import numpy as np
from scipy.spatial.transform import Rotation

from hdmi_env.config.load import load
from hdmi_env.env.cell import DT
from hdmi_env.sensors.wrench import WrenchEstimator

STARTS = ("normal", "finger_on_socket", "on_face", "caught_inside", "tilted_grasp", "upside_down", "grip_slip")


def _go(cell, start, end, at=(0.0, 0.0), speed=0.015, press=None, felt=None) -> float:
    """Position following from one plug depth to another [m]; stops early when something blocks the hand with this force [N]."""
    q, n = cell.angles_at(start, at=at), max(int(abs(end - start) / speed / DT), 1)
    for i in range(n):
        depth = start + (end - start) * (i + 1) / n
        q = cell.angles_at(depth, q, at)
        cell.aim(q)
        cell.step()
        if press is not None and felt() - max(cell.latch.reading()[1], 0) > press:
            break
    return depth


def begin(cell, name: str, rng: np.random.Generator, free=lambda: None):
    """Bring the cell into a start state; the arm ends in position following and at rest, still pressing where something blocks it.

    free() is called once the plug is held and touches nothing yet: the only moment to zero a force estimate.
    """
    if name not in STARTS:
        raise ValueError(f"unknown start {name}; one of {STARTS}")
    if name == "caught_inside" and not cell.second_edge:
        raise ValueError("caught_inside needs open_cell(second_edge=True)")
    way = lambda low, high: rng.uniform(low, high) * np.array([np.cos(a := rng.uniform(0, 2 * np.pi)), np.sin(a)])
    in_hand, full = np.eye(4), cell.c["insertion_depth"] * 1e-3
    cell.drive(True)
    exact = WrenchEstimator(cell.arm, dict(gain=1.0, noise=0.0, hysteresis=0.0, drift=np.zeros(6), delay=0.0), DT, cell.r["arm_armature"])
    felt = lambda: exact(cell.arm_state(), cell.opening())[0][2]

    def hold(depth, at=(0.0, 0.0)):
        cell.hold(cell.angles_at(depth, at=at), in_hand)
        exact.tare(cell.arm_state(), cell.opening())
        free()

    if name == "normal":
        at, height = way(0, 0.003), rng.uniform(0.010, 0.020)
        hold(-height, at)
    elif name == "tilted_grasp":
        in_hand[:3, :3] = Rotation.from_euler("y", rng.choice([-1, 1]) * rng.uniform(4, 6), degrees=True).as_matrix()
        pivot = np.array([0, 0, cell.r["plug_z"]])
        in_hand[:3, 3] = pivot - in_hand[:3, :3] @ pivot
        hold(-0.010)
    elif name == "upside_down":
        in_hand[:3, :3], at = np.diag([-1.0, -1.0, 1.0]), way(0, 0.0005)
        hold(-0.001, at)
        _go(cell, -0.001, 0.002, at, press=3.0, felt=felt)
    elif name == "on_face":
        at = way(0.0015, 0.0025)
        hold(-0.001, at)
        _go(cell, -0.001, 0.002, at, press=3.0, felt=felt)
    elif name == "caught_inside":
        at = way(0.00025, 0.00032)
        hold(-0.001, at)
        _go(cell, -0.001, 0.004, at, speed=0.008, press=5.0, felt=felt)
    elif name == "finger_on_socket":
        in_hand[2, 3] = -(cell.tip_clearance() + rng.uniform(0.001, 0.002))
        hold(-0.001 - in_hand[2, 3])
        near = cell.tip_clearance() + full - 0.0005  # depth of the hand just before the fingers touch
        _go(cell, -0.001 - in_hand[2, 3], near)
        _go(cell, near, near + 0.002, speed=0.001, press=8.0, felt=felt)
    elif name == "grip_slip":
        hold(-0.001)
        _go(cell, -0.001, full + 0.0004)
        cell.grip(rng.uniform(2.0, 4.0))
        _go(cell, full + 0.0004, full - rng.uniform(0.0015, 0.0025))
    cell.step(100)


def diagnose(cell, lim: dict | None = None) -> str:
    """Which start state the cell is in, from simulator truth. Not an input of a skill or a policy."""
    lim, s, (_, turn, flipped) = lim or load("success"), cell.plug_state(), cell.grasp()
    if flipped:
        return "upside_down"
    if cell.tip_gap() < 0.05e-3:
        return "finger_on_socket"
    if turn > lim["slip_max_turn"]:
        return "tilted_grasp"
    if s.push - max(cell.latch.reading()[1], 0) > 1.0 and s.depth < cell.c["insertion_depth"] - lim["seat_max_gap"]:
        return "on_face" if s.depth < 0.3 else "caught_inside"
    return "grip_slip" if cell.slip() > lim["slip_max_shift"] else "normal"
