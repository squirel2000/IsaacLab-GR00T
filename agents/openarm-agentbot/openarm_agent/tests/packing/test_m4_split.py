"""Packing M4 collection: which dataset split a graph episode goes to (main / _recovered / _failed)."""
import json
from pathlib import Path

import numpy as np
import pyarrow.parquet as pq
import pytest
import torch

from openarm_agent.runtime.recorder import CAMERA_OBS, PACKING_CLEAN_PATH, EpisodeRecorder, packing_recovered

REGISTRY = Path(__file__).resolve().parents[3] / "registry"
GRAPHS = ["graph_collect_packing_v2.json", "graph_collect_packing_sata_cable_v2.json",
          "graph_collect_packing_tie_bag_v2.json"]


def record(path, end="end"):
    return {"end": end, "events": [dict(zip(("node", "outcome"), step.split(":"))) for step in path]}


@pytest.mark.parametrize("name", GRAPHS)
def test_the_clean_path_runs_through_every_admitted_graph(name):
    g = json.loads((REGISTRY / name).read_text())
    nxt = {(e["src"], e["on"]): e["dst"] for e in g["edges"]}
    node = g["start"]
    for step in PACKING_CLEAN_PATH:
        src, on = step.split(":")
        assert src == node
        node = nxt[(src, on)]
    assert node == "end"


@pytest.mark.parametrize("path,end,recovered", [
    (PACKING_CLEAN_PATH, "end", False),
    (("plan:lost", "relook:planned", *PACKING_CLEAN_PATH[1:]), "end", True),
    (PACKING_CLEAN_PATH[:2] + ("hold_check:missed", "regrasp:retry", "pick:lifted") + PACKING_CLEAN_PATH[2:], "end", True),
    (PACKING_CLEAN_PATH[:-1] + ("tray_gate:outside", "repick:retry") + PACKING_CLEAN_PATH[1:], "end", True),  # S8 9442
    (PACKING_CLEAN_PATH[:-1] + ("tray_gate:outside", "repick:lost"), "end_lost", True),  # S8 r2 9294
    (PACKING_CLEAN_PATH, "end_lost", True),
])
def test_only_the_clean_path_is_clean(path, end, recovered):
    assert packing_recovered(record(path, end)) is recovered


class Obs:
    def __init__(self):
        rgb = torch.zeros((1, 480, 640, 3), dtype=torch.uint8)
        joints = torch.arange(30, dtype=torch.float32)[None]
        self.obs = {"robot_obs": {"robot_joint_pos": joints, "processed_actions": joints * 2,
                                  **{key: rgb for key in CAMERA_OBS.values()}}}


@pytest.mark.parametrize("success,path,end,split", [
    (True, PACKING_CLEAN_PATH, "end", ""),
    (True, PACKING_CLEAN_PATH[:-1] + ("tray_gate:outside", "repick:retry") + PACKING_CLEAN_PATH[1:], "end", "_recovered"),
    (False, PACKING_CLEAN_PATH[:-1] + ("tray_gate:outside", "repick:exhausted"), "end_exhausted", "_failed"),
    (False, PACKING_CLEAN_PATH, "end", "_failed"),  # graph says in the tray, the simulator says no
])
def test_graph_episodes_land_in_their_split(tmp_path, success, path, end, split):
    tasks = [{"task_index": i, "task": t} for i, t in enumerate(
        ("pick the m.2 screw to the plate", "pick the sata cable to the plate", "pick the straps to the plate"))]
    recorder = EpisodeRecorder(tmp_path, "packing0_agentic_m4", 2, tasks[2]["task"], domain_rand=False, tasks=tasks)
    recorder.start(32000, task_index=2)
    recorder.sample(Obs().obs)
    receipt = recorder.finish(success, [], recovered=packing_recovered(record(path, end)))
    assert receipt == {"dataset": "packing0_agentic_m4" + split, "episode_index": 0, "frames": 1}
    root = tmp_path / ("packing0_agentic_m4" + split)
    assert pq.read_table(root / "data/chunk-000/episode_000000.parquet")["task_index"].to_pylist() == [2]
    assert [json.loads(line) for line in (root / "meta/tasks.jsonl").read_text().splitlines()] == tasks
    assert recorder.success_count == (1 if split == "" else 0)
    np.testing.assert_array_equal(
        pq.read_table(root / "data/chunk-000/episode_000000.parquet")["observation.state"].to_pylist()[0], np.arange(26))
