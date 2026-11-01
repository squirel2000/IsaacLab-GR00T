"""Register one gym id per (task, arm). Import this AFTER the Isaac app has launched (it imports Isaac Lab)."""
import gymnasium as gym

ARMS = ("R0", "R1", "R2", "R3", "R4", "R1b")
TASKS = ("Reorient", "Lift", "LiftBlind", "LiftNoisyPos", "LiftHidden")


def env_id(task: str, arm: str) -> str:
    return f"Isaac-Dexsuite-Kuka-Allegro-{task}-{arm}-v0"


def register_all() -> list:
    from isaaclab_tasks.manager_based.manipulation.dexsuite.config.kuka_allegro import agents

    from . import env_cfg as ec

    ids = []
    for task in TASKS:
        for arm in ARMS:
            cls = ec.make_env_cfg_class(task, arm)
            mod = f"{cls.__module__}:{cls.__name__}"
            ec.REGISTRY[cls.__name__] = cls
            agent_entry = ("dexsuite_taxel.agent_cfg:BlindPPORunnerCfg" if task in ("LiftBlind", "LiftNoisyPos", "LiftHidden")
                           else f"{agents.__name__}.rsl_rl_ppo_cfg:DexsuiteKukaAllegroPPORunnerCfg")
            gym.register(
                id=env_id(task, arm), entry_point="isaaclab.envs:ManagerBasedRLEnv", disable_env_checker=True,
                kwargs={"env_cfg_entry_point": cls, "rsl_rl_cfg_entry_point": agent_entry})
            ids.append(env_id(task, arm))
    return ids
