"""Offline checks for the collection graph and frozen writer."""
import ast
from contextlib import closing
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys
from types import SimpleNamespace

import cv2
import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
import torch

import test_robo_api as T
from openarm_agent.graph import exec_graph
from openarm_agent.registry.skill_registry import Registry
from openarm_agent.recovery.repair import RepairTools
from openarm_agent.runtime.recorder import INSTRUCTION_0519, EpisodeRecorder
from openarm_agent.runtime.sim_backend import IsaacSimBackend
from utils import domain_randomization as dr

ROOT = Path(__file__).resolve().parents[2]
REGISTRY = ROOT / "registry/registry.json"
GRAPH = exec_graph.load(ROOT / "registry/graph_collect_pour_water_v1.json")
REFERENCE = Path("/home/asus/Gits/IsaacLab-GR00T/datasets/OpenArm_O6_PourWater_Sim_Dataset_0519")
CAMERAS = {"head": "rgb_image", "wrist_L": "wrist_L_image", "wrist_R": "wrist_R_image"}
CATALOG = T.generators.TaskFlowCatalog(T.TASK)


def test_collect_graph_is_deployable_and_matches_pipeline():
    registry = Registry(REGISTRY)
    pipeline = registry.nodes["pipeline.collect_pour_water.v1"]
    assert GRAPH["deployable"]
    assert exec_graph.check_graph(GRAPH, registry) == ["perception.bottle_cyl.v1: status candidate"]
    assert all("vla" not in n["op"] and n["op"] != "harness_task_done" for n in GRAPH["nodes"])
    assert all(not e["gt"] for e in GRAPH["edges"])
    assert pipeline["status"] == "candidate"
    removed = {"policy.vla_n17_150k.v1", "stop.vla_proprio.v1", "motion.approach_clear.v2"}
    expected = set(registry.nodes["pipeline.pour_water.v4"]["components"]) - removed
    assert set(exec_graph.bom_of(GRAPH)) == set(pipeline["components"]) == expected


@pytest.fixture
def graph_functions():
    path = ROOT / "openarm_agent/runtime/runner.py"
    tree = ast.parse(path.read_text())
    names = {"without_approach_offsets", "graph_handlers", "run_graph_episode"}
    functions = [node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name in names]
    ns = {}
    exec(compile(ast.Module(body=functions, type_ignores=[]), str(path), "exec"), ns)
    return ns


def run_skill_episode(run_dir, graph_functions=None, *, holding=True, upright=True):
    backend = T.FakeBackend()
    backend.terms["mug_placed"] = True  # Harness score stays true even if the deployable signal refuses.
    backend.task_done = lambda: True
    joint = SimpleNamespace(joint_pos=torch.tensor([[0.]]), joint_pos_target=torch.tensor([[.1 if holding else 0.]]))
    backend.env.scene = {"robot": SimpleNamespace(joint_names=["L_thumb_cmc_pitch"], data=joint)}
    subtasks = CATALOG.flow(0)
    pick, place, *_ = subtasks["PICK_AND_PLACE_MUG"]
    poses = {name: {"pos": backend.state[key][:3].copy(), "quat": backend.state[key][3:].copy()}
             for name, key in (("mug", "mug"), ("mat", "mug_mat"), ("bottle", "bottle"), ("cabinet", "table"))}

    def perceive():
        xy = poses["mat"]["pos"][:2]
        return {**poses, "_xy": {"mug": xy},
                "_deploy": {"mug": {"xy": xy, "circle_inlier_fraction": .8 if upright else .4}}}

    calls = []
    with closing(T.run_log.RunLog(run_dir, record_video=False)) as log:
        log.begin_episode(17)
        api = T.robo_api.RoboAPI(backend, log, task=T.TASK)
        for name in ("run_skills", "set_grasp_state", "set_fingers", "move_hand", "hand_pose", "check"):
            original = getattr(api, name)

            def record(*args, name=name, original=original, **kwargs):
                calls.append((name, T.run_log.to_jsonable(args), T.run_log.to_jsonable(
                    {k: v for k, v in kwargs.items() if k != "pick_monitor"})))
                result = original(*args, **kwargs)
                if name == "run_skills" and args[0] == [place]:
                    joint.joint_pos_target = torch.tensor([[0.]])
                return result

            setattr(api, name, record)

        def residual_run(api, skill, mug_pose, pose_offsets, pick_monitor):
            assert skill == pick
            api.run_skills([skill], continuation=True, pose_offsets=pose_offsets,
                           object_poses={"mug": mug_pose}, pick_monitor=pick_monitor)

        def make_tools():
            return RepairTools(api, subtasks, None, None, 50, poses, perceive=perceive, place_mode="measure",
                               deploy_verifiers=True, proprio_lift=True,
                               grasp_residual=SimpleNamespace(run=residual_run, in_hand_offset_m=None),
                               pour_poses={name: poses[name] for name in ("mat", "bottle", "cabinet")})

        def recover(reason, results):
            calls.append(("recover", reason))
            return False, reason, False, {"stop": "fake_recovery"}

        if graph_functions is None:
            tools = make_tools()
            assert tools.skill_pick()["holding_est"]
            api.set_grasp_state("left", "mug_grasp")
            tools.skill_place()
            tools.pour()
            api.check()
            results = None
        else:
            handlers, ctx = graph_functions["graph_handlers"](
                api, subtasks, None, 50, poses, make_tools, {}, recover, collect=True)
            _, _, _, results, _ = graph_functions["run_graph_episode"](GRAPH, handlers, ctx, api)

    return calls, backend.actions, results


def test_collect_graph_matches_scripted_skill_calls_and_actions(tmp_path, graph_functions):
    calls, actions, results = run_skill_episode(tmp_path / "graph", graph_functions)
    reference_calls, reference_actions, _ = run_skill_episode(tmp_path / "direct")
    assert calls == reference_calls
    np.testing.assert_array_equal(actions, reference_actions)
    assert results["collector_mug_placed"]


@pytest.mark.parametrize("holding,upright,node", [(False, True, "recover_pick"), (True, False, "recover_place")])
def test_collect_recovery_follows_deployable_signals(tmp_path, graph_functions, holding, upright, node):
    _, _, results = run_skill_episode(tmp_path, graph_functions, holding=holding, upright=upright)
    assert [row["node"] for row in results["graph"]["trace"]][-2:] == [node, "end"]


class FakeEnv:
    """CPU environment with distinct raw commands, processed targets and observed states."""
    num_envs = 1

    def __init__(self):
        self.steps = 0
        self.actions = []

    def step(self, actions):
        self.steps += 1
        self.actions.append(actions.clone())
        joints = torch.arange(30, dtype=torch.float32)[None, :]
        rgb = torch.empty((1, 480, 640, 3), dtype=torch.uint8)
        rgb[:] = torch.tensor([200, 65, 20], dtype=torch.uint8)
        rgb_fields = {key: rgb + i for i, key in enumerate(CAMERAS.values())}
        obs = {"robot_obs": {"robot_joint_pos": joints + 10 * self.steps,
                             "processed_actions": 2 * joints + self.steps, **rgb_fields}}
        return obs, None, None, None, None


def new_recorder(tmp_path, *, domain_rand=False):
    return EpisodeRecorder(tmp_path, "pour", 0, INSTRUCTION_0519, domain_rand=domain_rand)


def test_disabled_backend_has_no_recording_observation_access():
    obs = object()  # Neither observations nor cameras are accessed by the recorder when disabled.
    env = SimpleNamespace(num_envs=1, step=lambda action: (obs, None, None, None, None))
    backend = IsaacSimBackend(env, "cpu")
    assert backend.recorder is None and backend.step(np.zeros(26)) is obs


def test_recorder_writes_reference_parquet_and_camera_frames(tmp_path, monkeypatch):
    # A seed with a one-step delay makes the first two saved states come from the same sample.
    seed = 1
    monkeypatch.setattr(dr.DR_CONFIG, "obs_noise_std", .02)
    monkeypatch.setattr(dr.DR_CONFIG, "obs_delay_max", 1)
    rng = np.random.RandomState(seed)
    assert rng.randint(0, 2) == 1
    states = [np.arange(26) + 10 * step + rng.normal(0, .02, 26) for step in (2, 3, 4)]
    backend = IsaacSimBackend(FakeEnv(), "cpu")
    command = np.full(26, -3)
    backend.step(command)  # preparation, excluded
    recorder = new_recorder(tmp_path, domain_rand=True)
    before = np.random.get_state()
    recorder.start(seed)
    backend.recorder = recorder
    for _ in range(3):
        backend.step(command)
    backend.recorder = None
    assert recorder.finish(True, [{"node": "end"}]) == {"dataset": "pour", "episode_index": 0, "frames": 3}
    backend.step(command)  # after graph, excluded
    for actual, expected in zip(np.random.get_state(), before):
        np.testing.assert_equal(actual, expected)
    assert len(backend.env.actions) == 5
    assert all(torch.equal(a, torch.full((1, 26), -3.)) for a in backend.env.actions)

    root = tmp_path / "pour"
    relative = "data/chunk-000/episode_000000.parquet"
    table = pq.read_table(root / relative)
    # Snapshot DataCollector persists double list elements from the collector's float64
    # inputs, a float32 timestamp and int64 indices.
    schema = pa.schema([("observation.state", pa.list_(pa.float64())), ("action", pa.list_(pa.float64())),
                        ("timestamp", pa.float32()), *((key, pa.int64()) for key in
                          ("frame_index", "episode_index", "index", "task_index"))])
    assert table.schema.remove_metadata() == schema
    assert len(table) == 3
    np.testing.assert_allclose(table["observation.state"].to_pylist(), np.stack([states[0], states[0], states[1]]))
    np.testing.assert_array_equal(table["action"].to_pylist(), 2 * np.arange(26) + np.arange(2, 5)[:, None])
    np.testing.assert_allclose(table["timestamp"].to_numpy(), np.arange(3) / 30)
    assert table["frame_index"].to_pylist() == table["index"].to_pylist() == [0, 1, 2]
    assert table["task_index"].to_pylist() == table["episode_index"].to_pylist() == [0, 0, 0]
    assert json.loads((root / "meta/tasks.jsonl").read_text()) == {"task_index": 0, "task": INSTRUCTION_0519}

    info_path = REFERENCE / "meta/info.json"
    if info_path.exists():
        info = json.loads(info_path.read_text())
        assert set(info["features"]) == set(table.column_names) | {f"observation.images.{key}" for key in CAMERAS}
        for key in ("observation.state", "action"):
            assert info["features"][key]["shape"] == [len(table[key][0])]
        if (REFERENCE / relative).exists():
            assert pq.read_schema(REFERENCE / relative).remove_metadata() == schema
    for camera in CAMERAS:
        key = f"observation.images.{camera}"
        video = cv2.VideoCapture(str(root / f"videos/chunk-000/{key}/episode_000000.mp4"))
        try:
            assert video.get(cv2.CAP_PROP_FPS) == 30
            assert video.get(cv2.CAP_PROP_FRAME_COUNT) == 3
            ok, frame = video.read()
            assert ok and frame.dtype == np.uint8 and frame.shape == (480, 640, 3)
            np.testing.assert_allclose(frame[0, 0], [20, 65, 200], atol=6)  # RGB -> BGR before encoding
            if info_path.exists():
                assert info["features"][key]["shape"] == [frame.shape[2], *frame.shape[:2]]
        finally:
            video.release()


@pytest.mark.parametrize("passed,node,suffix", [(False, "end", "_failed"),
                                              (True, "recover_place", "_recovered"),
                                              (False, "recover_pick", "_failed"),
                                              (True, "end", "")])
def test_routing_and_resume_indices(tmp_path, passed, node, suffix):
    env = FakeEnv()
    for index in range(2):
        recorder = new_recorder(tmp_path)
        assert recorder.success_count == (index if not suffix else 0)
        recorder.start(21 + index)
        recorder.sample(env.step(torch.zeros((1, 26)))[0])
        receipt = recorder.finish(passed, [{"node": node}])
        assert receipt == {"dataset": "pour" + suffix, "episode_index": index, "frames": 1}
        parquet = tmp_path / ("pour" + suffix) / f"data/chunk-000/episode_{index:06d}.parquet"
        table = pq.read_table(parquet)
        assert table["episode_index"].to_pylist() == table["index"].to_pylist() == [index]
    assert [path.name for path in tmp_path.iterdir()] == ["pour" + suffix]


@pytest.mark.parametrize("flags,error", [([], "requires --live_perception"),
                                         (["--live_perception", "--vla", "localhost:3333"], "does not support --vla")])
def test_collect_rejects_invalid_cli_before_launch(tmp_path, flags, error):
    result = subprocess.run(
        [sys.executable, "-m", "openarm_agent", "collect", "--run_dir", str(tmp_path / "run"),
         "--dataset_dir", str(tmp_path), "--dataset_name", "pour", "--num_success", "2", *flags],
        cwd=ROOT, capture_output=True, text=True, timeout=10,
    )
    assert result.returncode == 2 and error in result.stderr
    assert not list(tmp_path.iterdir())


def test_chain_print_dispatches_collect_without_vla(tmp_path):
    result = subprocess.run(
        ["bash", "tools/chain_local.sh", "tools/arms_collect.txt"],
        env={**os.environ, "PRINT": "1", "R": str(tmp_path / "dry run")}, cwd=ROOT,
        capture_output=True, text=True, check=True, timeout=10,
    )
    args = shlex.split(result.stdout.splitlines()[-1])
    assert args[args.index("-m"):][:3] == ["-m", "openarm_agent", "collect"]
    assert args[args.index("--dataset_dir") + 1] == str(tmp_path / "dry run/datasets")
    assert "--live_perception" in args and "--vla" not in args and not list(tmp_path.iterdir())


def test_live_bottle_pose_uses_camera_fit_and_upright_geometry(monkeypatch):
    from openarm_agent.perception.live import LivePerception

    live = LivePerception(None, None, {}, deploy_verifiers=True)
    row = {"object": "bottle", "est_xy": [.31, -.18], "z_top": .755,
           "_diag": {"gt_z": 9., "gt_xy": [8., 7.], "gt_yaw_deg": 45.}}
    monkeypatch.setattr(live, "raw", lambda names: ([row], {}))
    pose = live.estimate(("bottle",))["bottle"]
    np.testing.assert_allclose(pose["pos"], [.31, -.18, .68])
    np.testing.assert_array_equal(pose["quat"], [1., 0., 0., 0.])


def test_chain_runs_collect_without_vla_and_accepts_target_stop(tmp_path):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    for name, command in {
        "pgrep": "exit 1",
        "curl": "exit 0",
        "timeout": "exit 99",
        "sleep": "exit 0",
        "gnome-session-inhibit": 'shift 4\nexec "$@"',
        "fake-sam3": "exec /bin/sleep 20",
    }.items():
        stub = bin_dir / name
        stub.write_text("#!/bin/bash\n" + command + "\n")
        stub.chmod(0o755)
    isaac = bin_dir / "fake-isaac"
    isaac.write_text(f"""#!{sys.executable}
import json
import os
from pathlib import Path
import sys

if sys.argv[1] == '-':
    os.execv(sys.executable, [sys.executable, *sys.argv[1:]])
assert sys.argv[1:4] == ['-m', 'openarm_agent', 'collect']
assert '--live_perception' in sys.argv and '--vla' not in sys.argv
root = Path(sys.argv[sys.argv.index('--run_dir') + 1])
(root / 'videos').mkdir(parents=True)
(root / 'videos/4250.mp4').write_bytes(b'stub')
(root / 'episodes.jsonl').write_text(json.dumps({{"seed": 4250}}) + '\\n')
(root / 'collection.json').write_text(json.dumps({{"success_count": 2, "num_success": 2}}))
""")
    isaac.chmod(0o755)
    out = tmp_path / "chain"
    subprocess.run(
        ["bash", "tools/chain_local.sh", "tools/arms_collect.txt"],
        env={**os.environ, "PATH": f"{bin_dir}:{os.environ['PATH']}", "R": str(out), "PRINT": "0",
             "ISAACLAB_DIR": str(tmp_path), "SAM3_PY": str(bin_dir / "fake-sam3"), "ISAAC_PY": str(isaac)},
        cwd=ROOT, capture_output=True, text=True, check=True, timeout=10,
    )
    assert "complete collect_smoke" in (out / "HEARTBEAT").read_text()
