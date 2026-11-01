from pathlib import Path
import pytest
import yaml
import episodes as E
import sweep as W

EXP = {
    "name": "t", "univtac_key": "univtac", "conda_env": "UniVTAC-isaac51",
    "task_config": "clean51", "ep_num": 50, "episodes": 3, "headless": False,
    "base_seed": 1000000, "released": False,
    "display": {"DISPLAY": ":0"},
    "runs": [{"task": "insert_hole", "variant": "univtac", "condition": "C0", "train": True}],
}


def write(tmp_path, exp):
    p = tmp_path / "exp.yaml"
    p.write_text(yaml.safe_dump(exp))
    return p


def test_load_experiment_validates(tmp_path):
    exp = W.load_experiment(write(tmp_path, EXP))
    assert exp["runs"][0] == W.Run("insert_hole", "univtac", "C0", True)
    bad = dict(EXP)
    del bad["task_config"]
    with pytest.raises(ValueError, match="task_config"):
        W.load_experiment(write(tmp_path, bad))


def test_eval_cmd_and_env(tmp_path, monkeypatch):
    monkeypatch.setattr(W, "train_config_for", lambda e, r, u: "tb_univtac_head")
    exp = W.load_experiment(write(tmp_path, EXP))
    cmd = W.build_eval_cmd(exp, exp["runs"][0], tmp_path / "d.yml", 1000007, 3, 1000012)
    assert cmd[:6] == ["conda", "run", "-n", "UniVTAC-isaac51", "--no-capture-output", "python"]
    assert "--headless" not in cmd
    assert cmd[cmd.index("--start_seed") + 1] == "1000007" and cmd[cmd.index("--total_num") + 1] == "3"
    assert cmd[cmd.index("--max_seed") + 1] == "1000012"
    env = W.eval_env(exp, exp["runs"][0], tmp_path)
    assert env["DISPLAY"] == ":0" and env["EP_NUM"] == "50" and env["OMNI_KIT_ACCEPT_EULA"] == "YES"
    assert env["PYTHONUNBUFFERED"] == "1"


def _write_valid_ckpt(path):
    import zipfile
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("policy_last/data/0", b"x" * 4096)
    (path.parent / "dataset_stats.pkl").write_bytes(b"y")


class FakeRunner:
    def __init__(self, lines_per_call):
        self.calls, self.lines = [], list(lines_per_call)

        self.stopped = False

    def __call__(self, argv, cwd, env, log_path, on_line):
        self.calls.append(argv)
        for line in (self.lines.pop(0) if self.lines else []):
            if on_line(line):
                self.stopped = True
                break
        return 0


def _prep(tmp_path, monkeypatch, exp):
    root = tmp_path / "univtac"
    monkeypatch.setattr(W, "univtac_root", lambda e: root)
    monkeypatch.setattr(W, "results_root", lambda: tmp_path / "results")
    monkeypatch.setattr(W, "prepare_overlays", lambda e, r, u: None)
    ck = E.ckpt_path(root, "insert_hole", "clean51", 50, "tb_univtac_head")
    return root, ck


def test_resume_and_skip(tmp_path, monkeypatch):
    exp = W.load_experiment(write(tmp_path, dict(EXP, runs=[dict(EXP["runs"][0], train=False)])))
    root, ck = _prep(tmp_path, monkeypatch, exp)
    monkeypatch.setattr(W, "train_config_for", lambda e, r, u: "tb_univtac_head")
    _write_valid_ckpt(ck)
    r1 = FakeRunner([["] Seed 1000000 success after 1.0 s.", "] Seed 1000001 failed after 1.0 s."]])
    with pytest.raises(RuntimeError, match="incomplete"):   # simulated interruption after 2/3
        W.run_experiment(exp, runner=r1)
    cmd = r1.calls[0]
    assert cmd[cmd.index("--start_seed") + 1] == "1000000"
    r2 = FakeRunner([["] Seed 1000002 success after 1.0 s."]])
    W.run_experiment(exp, runner=r2)
    cmd = r2.calls[0]
    assert cmd[cmd.index("--start_seed") + 1] == "1000002" and cmd[cmd.index("--total_num") + 1] == "1"
    r3 = FakeRunner([])
    W.run_experiment(exp, runner=r3)
    assert r3.calls == []                         # target reached: skipped


def test_missing_ckpt_fails_before_launch(tmp_path, monkeypatch):
    exp = W.load_experiment(write(tmp_path, dict(EXP, runs=[dict(EXP["runs"][0], train=False)])))
    _prep(tmp_path, monkeypatch, exp)
    monkeypatch.setattr(W, "train_config_for", lambda e, r, u: "tb_univtac_head")
    r = FakeRunner([])
    with pytest.raises(FileNotFoundError):
        W.run_experiment(exp, runner=r)
    assert r.calls == []


def test_unsupported_condition_writes_na(tmp_path, monkeypatch):
    exp = W.load_experiment(write(tmp_path, dict(EXP, runs=[dict(EXP["runs"][0], condition="C3", train=False)])))
    _prep(tmp_path, monkeypatch, exp)
    r = FakeRunner([])
    W.run_experiment(exp, runner=r)
    assert r.calls == []
    assert (tmp_path / "results/t/insert_hole/univtac/C3/NA.txt").read_text().startswith("UniVTAC assets")


def test_only_filter(tmp_path, monkeypatch):
    runs = [dict(EXP["runs"][0], train=False, condition="C3"),
            dict(EXP["runs"][0], task="lift_can", train=False, condition="C3")]
    exp = W.load_experiment(write(tmp_path, dict(EXP, runs=runs)))
    _prep(tmp_path, monkeypatch, exp)
    W.run_experiment(exp, runner=FakeRunner([]), only={"task": "lift_can"})
    assert not (tmp_path / "results/t/insert_hole").exists()
    assert (tmp_path / "results/t/lift_can/univtac/C3/NA.txt").exists()


def _ready(tmp_path, monkeypatch, episodes=3):
    exp = W.load_experiment(write(tmp_path, dict(EXP, episodes=episodes, runs=[dict(EXP["runs"][0], train=False)])))
    root, ck = _prep(tmp_path, monkeypatch, exp)
    monkeypatch.setattr(W, "train_config_for", lambda e, r, u: "tb_univtac_head")
    _write_valid_ckpt(ck)
    return exp


def test_error_budget_terminates_running_eval(tmp_path, monkeypatch):
    exp = _ready(tmp_path, monkeypatch, episodes=20)   # budget: 1 error allowed
    r = FakeRunner([["] Seed 1000000 occurred exception: x", "] Seed 1000001 occurred exception: x",
                     "] Seed 1000002 success after 1.0 s."]])
    with pytest.raises(RuntimeError, match="error episodes"):
        W.run_experiment(exp, runner=r)
    assert r.stopped is True


def test_over_budget_fails_before_launch(tmp_path, monkeypatch):
    exp = _ready(tmp_path, monkeypatch, episodes=20)
    s = E.EpisodeStore(tmp_path / "results/t/insert_hole/univtac/C0/episodes.jsonl")
    s.append(E.Episode(1, "error", None))
    s.append(E.Episode(2, "error", None))
    r = FakeRunner([])
    with pytest.raises(RuntimeError, match="error episodes"):
        W.run_experiment(exp, runner=r)
    assert r.calls == []


def test_incomplete_run_is_reported(tmp_path, monkeypatch):
    exp = _ready(tmp_path, monkeypatch, episodes=3)
    r = FakeRunner([["] Seed 1000000 success after 1.0 s."]])
    with pytest.raises(RuntimeError, match="incomplete"):
        W.run_experiment(exp, runner=r)


def test_max_seed_allows_remaining_plus_error_budget(tmp_path, monkeypatch):
    exp = _ready(tmp_path, monkeypatch, episodes=40)  # budget int(0.05*40)=2
    r = FakeRunner([[f"] Seed {1000000 + i} success after 1.0 s." for i in range(40)]])
    W.run_experiment(exp, runner=r)
    cmd = r.calls[0]
    assert cmd[cmd.index("--max_seed") + 1] == str(1000000 + 40 - 1 + 2)


def test_train_commands_rename_cameras_between_process_and_train(tmp_path, monkeypatch):
    monkeypatch.setattr(W, "train_config_for", lambda e, r, u: "tb_univtac_head")
    exp = W.load_experiment(write(tmp_path, EXP))
    cmds = W.build_train_cmds(exp, exp["runs"][0], tmp_path)
    scripts = [next(a for a in argv if a.endswith(".py")) for argv, _cwd in cmds]
    assert [Path(s).name for s in scripts] == ["process_data.py", "rename_cameras.py", "imitate_episodes.py"]
    rename_argv = cmds[1][0]
    assert rename_argv[-1].endswith("data/sim-insert_hole/clean51-50")


def test_corrupt_checkpoint_fails_before_launch(tmp_path, monkeypatch):
    import zipfile
    exp = _ready(tmp_path, monkeypatch, episodes=3)
    ck = E.ckpt_path(tmp_path / "univtac", "insert_hole", "clean51", 50, "tb_univtac_head")
    with zipfile.ZipFile(ck, "w") as z:                      # a real (valid) zip first ...
        z.writestr("policy_last/data/0", b"x" * 4096)
    raw = bytearray(ck.read_bytes())
    raw[120] ^= 0xFF                                         # ... then flip a byte in the payload
    ck.write_bytes(bytes(raw))
    r = FakeRunner([])
    with pytest.raises(ValueError, match="corrupt"):
        W.run_experiment(exp, runner=r)
    assert r.calls == []


def test_raw_data_dir_follows_data_split(tmp_path):
    exp = W.load_experiment(write(tmp_path, EXP))
    run = exp["runs"][0]
    assert W.raw_data_dir(exp, run, tmp_path).as_posix().endswith("isaac51/insert_hole/hdf5")
    exp45 = W.load_experiment(write(tmp_path, dict(EXP, data_split="isaac45")))
    assert W.raw_data_dir(exp45, run, tmp_path).as_posix().endswith("isaac45/insert_hole/hdf5")


def test_terminating_a_run_kills_grandchildren(tmp_path):
    # `conda run -n env python ...` is a wrapper: terminating only the wrapper left Isaac Sim
    # running as an orphan holding ~10 GB of GPU memory. The whole process group must go.
    import os
    import time
    pidfile = tmp_path / "grandchild.pid"
    script = f"sleep 300 & echo $! > {pidfile}; echo trigger; wait"
    rc = W.subprocess_runner(["bash", "-c", script], tmp_path, dict(os.environ), tmp_path / "x.log",
                             lambda line: "trigger" in line)
    assert rc != 0
    pid = int(pidfile.read_text())
    time.sleep(0.5)
    with pytest.raises(ProcessLookupError):
        os.kill(pid, 0)


def test_wait_for_gpu_blocks_until_enough_memory_is_free():
    frees = iter([3000, 5000, 12000])
    slept = []
    W.wait_for_gpu(10000, query=lambda: next(frees), sleep=slept.append, poll=7, timeout=1000)
    assert slept == [7, 7]


def test_wait_for_gpu_gives_up_after_timeout():
    with pytest.raises(RuntimeError, match="GPU memory"):
        W.wait_for_gpu(10000, query=lambda: 1000, sleep=lambda s: None, poll=10, timeout=30)


def test_gpu_guard_runs_before_each_launch(tmp_path, monkeypatch):
    exp = _ready(tmp_path, monkeypatch, episodes=1)
    exp["gpu_min_free_mb"] = 11500
    calls = []
    r = FakeRunner([["] Seed 1000000 success after 1.0 s."]])
    W.run_experiment(exp, runner=r, gpu_guard=lambda mb: calls.append((mb, len(r.calls))))
    assert calls == [(11500, 0)]          # asked for 11500 MiB before the eval process started


def test_camera_override_forces_head_only_config_for_wrist_tasks(tmp_path):
    root = tmp_path / "univtac"
    (root / "policy").mkdir(parents=True)
    (root / "policy/task_settings.json").write_text('{"lift_can": {"camera_type": "all"}}')
    run = W.Run("lift_can", "vision_only")
    exp = W.load_experiment(write(tmp_path, dict(EXP, runs=[{"task": "lift_can", "variant": "vision_only"}])))
    assert W.train_config_for(exp, run, root) == "tb_vision_only_all"
    exp_head = W.load_experiment(write(tmp_path, dict(EXP, camera_override="head",
                                                      runs=[{"task": "lift_can", "variant": "vision_only"}])))
    assert W.train_config_for(exp_head, run, root) == "tb_vision_only_head"
    assert W.cam_type_for(exp_head, run, root) == "head"


def test_exception_in_line_handler_still_kills_the_whole_process_group(tmp_path):
    # a disk-full / JSON error inside on_line used to go through Popen.__exit__ -> wait() and block
    # forever on a still-running Isaac Sim, or leave it orphaned on the GPU
    import os
    import time
    pidfile = tmp_path / "grandchild.pid"
    script = f"sleep 300 & echo $! > {pidfile}; echo trigger; wait"

    def boom(line):
        raise OSError("disk full")

    with pytest.raises(OSError, match="disk full"):
        W.subprocess_runner(["bash", "-c", script], tmp_path, dict(os.environ), tmp_path / "x.log", boom)
    pid = int(pidfile.read_text())
    time.sleep(0.5)
    with pytest.raises(ProcessLookupError):
        os.kill(pid, 0)
