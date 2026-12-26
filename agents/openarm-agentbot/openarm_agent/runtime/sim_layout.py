"""Where the Packing env comes from: the two code layouts of our Isaac Lab fork.

- "asus" (from f02a8534 on; Isaac Lab 3.1 from abcca013 on): tasks in asus_isaac/src/asus_lab, ids Asus-<Task>-<Robot>.
  The episode is declared with env.start_episode(seed, task_index); any /current_env/... carb setting stops the run.
- "legacy" (up to 7026190e): tasks in isaaclab_tasks, ids Isaac-...-DexHand-v0, the episode in carb settings.

Only the env differs. The skill library (gr00t_script of 7026190e: SKILLS, TrajectoryPlayer, DR draws) is a frozen copy
in both, so the admitted constants stay byte-identical; tests/packing/test_sim_layout.py compares them with asus_lab's.
Start the app before importing anything but ``layout`` / ``prepare_paths`` from here.
"""

import importlib
import os
import sys

from openarm_agent.workspace import ws_path

ROBOT_TYPE_KEY = "/current_env/robot_type"


def layout() -> str:
    return "asus" if (ws_path("isaaclab") / "asus_isaac/src/asus_lab").is_dir() else "legacy"


def packing_scene_dir():
    """Source folder of the Packing Scene 0 task."""
    return ws_path("isaaclab") / ("asus_isaac/src/asus_lab/tasks/packing_scene_0" if layout() == "asus" else
                                  "source/isaaclab_tasks/isaaclab_tasks/manager_based/manipulation/playground_openarm/"
                                  "dexhand_bimanual/task_scenes/packing_scene_0")


def source_paths() -> list[str]:
    """Import roots of the Isaac Lab checkout ws_path("isaaclab"), first on PYTHONPATH: the venv's editable installs may
    point at another copy."""
    root = ws_path("isaaclab")
    # __init__.py: a package renamed upstream (isaaclab_physx) leaves a folder of ignored files behind
    roots = [str(p) for p in sorted((root / "source").iterdir()) if (p / p.name / "__init__.py").is_file()]
    return ([str(root / "asus_isaac/src")] if layout() == "asus" else []) + roots


def prepare_paths():
    """Put source_paths() first on sys.path and on PYTHONPATH (child processes); call before AppLauncher is imported."""
    roots = source_paths()
    sys.path[:] = roots + [p for p in sys.path if p not in roots]
    rest = [p for p in os.environ.get("PYTHONPATH", "").split(os.pathsep) if p and p not in roots]
    os.environ["PYTHONPATH"] = os.pathsep.join(roots + rest)


class LegacyLayout:
    name = "legacy"

    def __init__(self, spec):
        import carb

        self.spec, self.env_id, self.settings = spec, spec.env_id, carb.settings.get_settings()
        self.settings.set_string(spec.robot_type_setting, spec.robot_type)

    def build_env_cfg(self, device, num_envs, use_fabric):
        from isaaclab_tasks.utils import parse_env_cfg

        return parse_env_cfg(self.env_id, device=device, num_envs=num_envs, use_fabric=use_fabric)

    def apply_launcher_args(self, env_cfg, args_cli):
        """Nothing to do: Isaac Lab 3.0's AppLauncher hands --viz ... on by itself."""

    def start_episode(self, env, task_index, seed=None):
        self.settings.set_int(self.spec.task_index_setting, int(task_index))

    def target(self, env):
        return self.settings.get(self.spec.target_setting) if self.spec.target_setting else None

    def task_done_fn(self):
        return _load(self.spec.task_done)


class AsusLayout:
    name = "asus"

    def __init__(self, spec):
        import carb

        # gr00t_script picks its constants by this key when it is imported; asus_lab refuses to run while it is set
        settings = carb.settings.get_settings()
        settings.set_string(ROBOT_TYPE_KEY, spec.robot_type)
        try:
            importlib.import_module("utils.constants")
            importlib.import_module("utils.joint_mapper")
        finally:
            settings.destroy_item("/current_env")
        import asus_lab.tasks  # noqa: F401  (registers the Asus-... ids)

        self.spec, self.env_id = spec, spec.asus_env_id

    def build_env_cfg(self, device, num_envs, use_fabric):
        from asus_lab.env_setup import build_env_cfg

        return build_env_cfg(self.env_id, device=device, num_envs=num_envs, use_fabric=use_fabric)

    def apply_launcher_args(self, env_cfg, args_cli):
        """Gives the env cfg the launcher's choices (--viz ...): Isaac Lab 3.1's AppLauncher resolves them on a placeholder
        cfg only. Nothing to do on 3.0."""
        try:
            from isaaclab.app.sim_launcher import validate_launch
        except ImportError:
            return
        validate_launch(env_cfg, {**vars(args_cli), "require_kit": True})  # a copy: it writes into the mapping

    def start_episode(self, env, task_index, seed=None):
        """Declares the episode of the env(s) reset next: its events draw from (seed, term name), so a seed gives the
        same scene alone or among other worlds. The scenes differ from the legacy layout's for the same seed."""
        env.start_episode(seed=seed, task_index=int(task_index))

    def target(self, env):
        return _load(self.spec.asus_target)(env)

    def task_done_fn(self):
        return _load(self.spec.asus_task_done)


def _load(path: str):
    module, func = path.split(":")
    return getattr(importlib.import_module(module), func)


def open_layout(spec):
    return {"legacy": LegacyLayout, "asus": AsusLayout}[layout()](spec)


def event_func(term):
    """The function an event term runs (asus_lab wraps every term in its own random stream)."""
    return getattr(term, "inner", None) or getattr(term, "func", None)


def set_event_func(term, func):
    if getattr(term, "inner", None) is not None:
        term.inner = func
    else:
        term.func = func
