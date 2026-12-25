"""Axial resistance of the HDMI latch springs as a force over depth, with static holding (Warp, runs inside the step).

The springs act like dry friction whose limit depends on depth and direction: the force follows a stiff spring up to
that limit, so a seated plug stays put without a push.
"""
import warp as wp


@wp.struct
class Latch:
    depth: wp.array(dtype=wp.float32)  # m, breakpoints of the curve
    ratio: wp.array(dtype=wp.float32)  # force / peak at the breakpoints, going in
    ratio_out: wp.array(dtype=wp.float32)  # the same going out
    peak_in: wp.float32  # N
    peak_out: wp.float32  # N
    stiffness: wp.float32  # N/m


def make_latch(c: dict, device=None, stiffness: float = 1.0e6) -> Latch:
    latch = Latch()
    full = c["insertion_depth"] * 1e-3
    latch.depth = wp.array([d * full for d in c["force_shape_depth"]], dtype=wp.float32, device=device)
    latch.ratio = wp.array(c["force_shape_ratio"], dtype=wp.float32, device=device)
    latch.ratio_out = latch.ratio
    if "force_shape_ratio_out" in c:
        latch.ratio_out = wp.array(c["force_shape_ratio_out"], dtype=wp.float32, device=device)
    latch.peak_in = c["insert_peak"] * c["connector_state"]
    latch.peak_out = c["unplug_peak"] * c["connector_state"]
    latch.stiffness = stiffness
    return latch


@wp.func
def curve(latch: Latch, ratio: wp.array(dtype=wp.float32), depth: wp.float32) -> wp.float32:
    n = latch.depth.shape[0]
    if depth <= 0.0:
        return 0.0
    for i in range(1, n):
        if depth <= latch.depth[i]:
            a = (depth - latch.depth[i - 1]) / (latch.depth[i] - latch.depth[i - 1])
            return ratio[i - 1] + a * (ratio[i] - ratio[i - 1])
    return ratio[n - 1]


@wp.func
def latch_force(latch: Latch, depth: wp.float32, step: wp.float32, held: wp.float32) -> wp.float32:
    """New force along the pull-out direction (+ = out of the socket). step = depth change, held = last force."""
    low, high = -curve(latch, latch.ratio_out, depth) * latch.peak_out, curve(latch, latch.ratio, depth) * latch.peak_in
    return wp.clamp(held + latch.stiffness * step, low, high)
