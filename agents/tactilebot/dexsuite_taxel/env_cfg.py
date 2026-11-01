"""Sensor and environment configuration helpers. Imports Isaac Lab / the official Bench2Dex sensor, so it needs a running app."""
import os
import sys
from pathlib import Path

import yaml

from .paths import ASSETS, B2D_BENCH, CONFIG


def load_cfg(path=None) -> dict:
    cfg = yaml.safe_load(open(path or CONFIG, encoding="utf-8"))
    if os.environ.get("TAXEL_SKIN_H"):                                          # used by the skin_h sweep only
        cfg["skin_h"] = float(os.environ["TAXEL_SKIN_H"])
    if os.environ.get("TAXEL_ALLOW_TENSION"):                                    # diagnosis only: lets taxels read tension
        cfg["force"]["allow_tension"] = True
    if os.environ.get("TAXEL_NO_CLIP"):                                          # diagnosis only: disable the PaXini range clips
        cfg["force"]["f_n_max"] = 1e6
        cfg["force"]["f_t_max"] = 1e6
    return cfg


def sensor_name(finger: str) -> str:
    return f"taxel_{finger}_s"


def taxel_sensor_cfg(finger: str, cfg: dict, assets_dir=ASSETS):
    if str(B2D_BENCH) not in sys.path:
        sys.path.insert(0, str(B2D_BENCH))
    from collector.tacmap_sensor import TacmapSensor, TacmapSensorCfg         # official, read-only
    from isaaclab.sensors.ray_caster.patterns import GridPatternCfg

    assets_dir = Path(assets_dir)
    return TacmapSensorCfg(
        class_type=TacmapSensor,                                                # the cfg inherits MultiMeshRayCaster as class_type
        prim_path="{ENV_REGEX_NS}/Robot/ee_link/" + cfg["link_for"][finger],
        mesh_prim_paths=[TacmapSensorCfg.RaycastTargetCfg(prim_expr="{ENV_REGEX_NS}/Object", track_mesh_transforms=True)],
        update_period=0.0,
        pattern_cfg=GridPatternCfg(resolution=0.01, size=(0.5, 0.5)),           # required by the base class, unused
        offset=TacmapSensorCfg.OffsetCfg(pos=(0.0, 0.0, 0.0), rot=(1.0, 0.0, 0.0, 0.0), convention="world"),
        data_types=["distance_along_normal"],
        points_npy=str(assets_dir / f"taxel_{finger}_point.npy"),
        normals_npy=str(assets_dir / f"taxel_{finger}_normal.npy"),
        resolution_step=int(cfg["resolution_step"]),
        native_resolution=int(cfg["native_resolution"]),
        max_distance=float(cfg["max_distance"]),
        correction_scale=float(cfg["correction_scale"]),
        flip_normals=False,
        pts_offsets=-float(cfg["skin_h"]),
        debug_viz=False,
    )


REGISTRY: dict = {}


def make_env_cfg_class(task: str, arm: str):
    """Subclass the official Kuka-Allegro env config: keep the official ContactSensors (reward uses them), add the four
    TacmapSensors, and replace the ``proprio.contact`` observation according to ``arm``."""
    from isaaclab.managers import ObservationTermCfg as ObsTerm
    from isaaclab.utils import configclass
    from isaaclab_tasks.manager_based.manipulation.dexsuite.config.kuka_allegro import dexsuite_kuka_allegro_env_cfg as base

    from . import taxel_obs

    parent = {"Reorient": base.DexsuiteKukaAllegroReorientEnvCfg, "Lift": base.DexsuiteKukaAllegroLiftEnvCfg,
              "LiftBlind": base.DexsuiteKukaAllegroLiftEnvCfg,
              "LiftNoisyPos": base.DexsuiteKukaAllegroLiftEnvCfg,
              "LiftHidden": base.DexsuiteKukaAllegroLiftEnvCfg}[task]
    fn = {"R2": taxel_obs.obs_binary, "R3": taxel_obs.obs_raw, "R4": taxel_obs.obs_resultant_cop, "R1b": taxel_obs.obs_sum_force}

    @configclass
    class _Cfg(parent):
        def __post_init__(self):
            super().__post_init__()
            if task == "LiftNoisyPos":                                           # blind actor (see agent_cfg) + a noisy object position
                from isaaclab.utils.noise import UniformNoiseCfg as Unoise
                from isaaclab_tasks.manager_based.manipulation.dexsuite import mdp as dmdp
                self.observations.policy.object_pos_b = ObsTerm(func=dmdp.object_pos_b, noise=Unoise(n_min=-0.03, n_max=0.03))
            if task == "LiftHidden":                                             # blind actor + object position for the first 30 steps only
                self.observations.policy.object_pos_b = ObsTerm(func=taxel_obs.object_pos_window_b, params={"steps": 30})
            if arm == "R1":
                return                                                           # official ContactSensor observation, untouched
            cfg = load_cfg()
            for f in cfg["fingers"]:
                setattr(self.scene, sensor_name(f), taxel_sensor_cfg(f, cfg))
            if arm == "R0":
                self.observations.proprio.contact = None                          # no tactile observation
            else:
                self.observations.proprio.contact = ObsTerm(func=fn[arm])

    _Cfg.__name__ = f"DexsuiteKukaAllegro{task}Taxel{arm}EnvCfg"
    return _Cfg
