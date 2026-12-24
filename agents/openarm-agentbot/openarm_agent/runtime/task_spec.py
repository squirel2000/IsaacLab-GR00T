"""Task specs for the task runner (``python -m openarm_agent packing``): everything task-specific in one record.

Flows and task texts are not copied here: they are read from gr00t_script's TASK_FLOWS for ``env_id``, so the runner
plays exactly what data_collect_agent.py plays.
"""

from dataclasses import dataclass, field


@dataclass(frozen=True)
class TaskSpec:
    name: str
    env_id: str
    robot_type: str  # value of /current_env/robot_type (selects gr00t_script's constants module)
    task_done: str  # "module:function", called as fn(env) after the flow, like the collector
    asus_env_id: str  # the same task in the asus_isaac layout (runtime/sim_layout.py); env_id stays the library's key
    asus_task_done: str
    asus_target: str  # "module:function" -> scene name of the object env.task_index moves
    objects: dict  # runner name -> obs["scene_obs"] key, recorded every step
    hand: str  # the hand that does the task
    target_setting: str | None = None  # carb key the env publishes the current target object name on
    task_index_setting: str = "/current_env/task_index"
    robot_type_setting: str = "/current_env/robot_type"
    notes: tuple = field(default_factory=tuple)

    def tasks(self) -> dict:
        """task_index -> {"description", "flow"} from gr00t_script (needs /current_env/robot_type set first)."""
        from utils import constants as C

        return {int(index): dict(spec) for index, spec in C.TASK_FLOWS[self.env_id].items()}


PACKING_SCENE_0 = TaskSpec(
    name="packing_scene_0",
    env_id="Isaac-Packing-Scene-0-OpenArm-DexHand-v0",
    robot_type="openarm_linkerhand_o6",
    task_done=("isaaclab_tasks.manager_based.manipulation.playground_openarm.dexhand_bimanual.task_scenes."
               "packing_scene_0.mdp.terminations:task_done"),
    asus_env_id="Asus-PackingScene0-OpenArmO6",
    asus_task_done="asus_lab.tasks.packing_scene_0.mdp.terminations:task_done",
    asus_target="asus_lab.tasks.packing_scene_0.mdp.observations:target_pouch",
    objects={"pouch": "target_pouch_pose", "plate": "plate_pose"},
    hand="right",
    target_setting="/pickplace_env/target_object",
    notes=(
        "task 0 M.2 Q-Latch (pinch), 1 SATA cable (tripod), 2 cable-tie bag (pinch); pick -> tray place -> home",
        "pouch pose = centroid in the env frame, plate = tray floor slab (packing_scene_0/mdp/observations.py)",
        "Newton (MJWarp robot + VBD pouches): runs are not reproducible from a seed; the reset layout is",
    ),
)

SPECS = {spec.name: spec for spec in (PACKING_SCENE_0,)}
