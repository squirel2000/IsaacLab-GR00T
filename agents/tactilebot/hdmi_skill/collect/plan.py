"""Repeatable development rows using the original S8 sampling distributions."""
import math

from hdmi_skill.common import DEV_BASE


def nominal(seed, episode):
    return dict(episode=episode, seed=seed, condition=["DEV", 0., 0., 0., 0.],
                registry_kind="development", dr_enabled=False, noise_enabled=False,
                mass_scale=1., socket_xy_mm=[0., 0.], socket_yaw_deg=0.)


def row_for(seed, episode, config, randomized):
    row = nominal(seed, episode)
    if not randomized:
        return row
    import numpy as np

    rng = np.random.default_rng(seed)
    condition = ["DEV", float(rng.uniform(*config["offset_mm"])), float(rng.uniform(0, 360)),
                 float(rng.uniform(*config["tilt_deg"])), float(rng.uniform(0, 360))]
    phi = rng.uniform(0, 2 * math.pi)
    radius = config["socket_xy_radius_mm"] * math.sqrt(rng.uniform())
    row.update(condition=condition, dr_enabled=True, noise_enabled=True,
               mass_scale=float(rng.uniform(*config["mass_scale"])),
               socket_xy_mm=[radius * math.cos(phi), radius * math.sin(phi)],
               socket_yaw_deg=float(rng.uniform(-config["socket_yaw_deg"], config["socket_yaw_deg"])))
    return row


def default_plan():
    return [nominal(DEV_BASE + slot - 1, slot) for slot in range(1, 41)]
