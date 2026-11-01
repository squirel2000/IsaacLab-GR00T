"""RSL-RL runner configs for task variants (imports Isaac Lab; use after the app has launched)."""
from isaaclab.utils import configclass
from isaaclab_tasks.manager_based.manipulation.dexsuite.config.kuka_allegro.agents.rsl_rl_ppo_cfg import (
    DexsuiteKukaAllegroPPORunnerCfg,
)


@configclass
class BlindPPORunnerCfg(DexsuiteKukaAllegroPPORunnerCfg):
    """Asymmetric actor-critic for the 'LiftBlind' variant: the ACTOR does not receive the object point cloud (perception group),
    so it must use proprioception (+ touch, depending on the arm); the CRITIC keeps all groups (privileged)."""

    obs_groups = {"policy": ["policy", "proprio"], "critic": ["policy", "proprio", "perception"]}
