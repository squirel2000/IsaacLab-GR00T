"""Pour-Water episode buffers for the frozen GR00T collector."""

from pathlib import Path

import cv2
import numpy as np

from utils import domain_randomization as dr
from utils.data_collector_util import DataCollector

# data_collect_agent_p13.py defines these in its CLI/launch script, which cannot be imported.
FPS = 30
JOINT_STATE_ID = list(range(26))
TARGET_ACTION_IDX = list(range(26))
CAMERA_OBS = {"head": "rgb_image", "wrist_L": "wrist_L_image", "wrist_R": "wrist_R_image"}
# Task-0 instruction of the existing Pour-Water training set (datasets/OpenArm_O6_PourWater_Sim_Dataset_0519/meta/
# tasks.jsonl), so new and old episodes share one language condition. The snapshot catalog words it differently.
INSTRUCTION_0519 = "take the mug on the mug mat, and pour water from the bottle into the mug."


class EpisodeRecorder:
    """Capture post-step observations and append to the appropriate dataset split."""

    def __init__(self, dataset_dir, dataset_name, task_index, instruction, *, domain_rand):
        self.task_index = task_index
        self.domain_rand = domain_rand
        self.collectors = {}
        self.episode = None
        self.success_count = 0
        self.tasks = [{"task_index": task_index, "task": instruction}]
        self.dataset_dir = Path(dataset_dir)
        self.dataset_name = dataset_name
        for suffix in ("", "_failed", "_recovered"):
            root = self.dataset_dir / (self.dataset_name + suffix)
            collector = DataCollector(
                output_video_dir=str(root / "videos/chunk-000/observation.images."),
                output_data_dir=root / "data/chunk-000",
                fps=FPS,
            )
            state = DataCollector.scan_existing_episodes(collector.output_data_dir)
            collector.episode_index = state["next_episode_index"]
            collector.global_frame_index_offset = state["next_frame_index"]
            self.collectors[suffix] = collector
            if suffix == "":
                self.success_count = state["task_counts"].get(task_index, 0)

    def start(self, seed):
        self.episode = {key: [] for key in (*CAMERA_OBS, "obs", "actions")}
        self.obs_delay = None
        if self.domain_rand:
            # Snapshot DR helpers use NumPy's global RNG. Keep the recorder draws local to the
            # episode so sampling cannot change the motion or perception.
            previous = np.random.get_state()
            np.random.seed(seed)
            try:
                if dr.DR_CONFIG.obs_delay_max > 0:
                    self.obs_delay = dr.create_obs_delay_buffer()
                self.noise_rng = np.random.get_state()
            finally:
                np.random.set_state(previous)

    def sample(self, obs):
        robot = obs["robot_obs"]
        state = robot["robot_joint_pos"].cpu().numpy().flatten().astype(np.float64)[JOINT_STATE_ID]
        action = robot["processed_actions"].cpu().numpy().flatten().astype(np.float64)[TARGET_ACTION_IDX]
        if self.domain_rand and dr.DR_CONFIG.obs_noise_std > 0:
            previous = np.random.get_state()
            np.random.set_state(self.noise_rng)
            try:
                state = dr.add_obs_noise(state)
                self.noise_rng = np.random.get_state()
            finally:
                np.random.set_state(previous)
        if self.obs_delay is not None:
            state = dr.get_delayed_obs(self.obs_delay, state)
        for camera, key in CAMERA_OBS.items():
            rgb = robot[key].squeeze(0).cpu().numpy()
            self.episode[camera].append(cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR))
        self.episode["obs"].append(state)
        self.episode["actions"].append(action)

    def finish(self, passed, trace):
        episode, self.episode = self.episode, None
        if not episode["obs"]:
            return {"frames": 0}
        recovered = any(row["node"] in ("recover_pick", "recover_place") for row in trace)
        # not poured -> _failed (recovered or not); poured after a recover node -> _recovered; clean -> main
        suffix = "_failed" if not passed else ("_recovered" if recovered else "")
        root = self.dataset_dir / (self.dataset_name + suffix)
        if not (root / "meta/tasks.jsonl").exists():
            DataCollector.write_tasks_jsonl(root, self.tasks)
        collector = self.collectors[suffix]
        index = collector.episode_index
        collector.save_episode(episode, task_index=self.task_index)
        if not suffix:
            self.success_count += 1
        return {"dataset": root.name, "episode_index": index, "frames": len(episode["obs"])}
