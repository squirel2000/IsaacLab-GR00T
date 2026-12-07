import json
from itertools import chain, count, repeat
from pathlib import Path
import re
import sys
from threading import Thread
from types import SimpleNamespace

import numpy as np
import pytest

from hdmi_gates.fh_agent_bridge import AgentBridge, _history_line, atomic_json, history_payload, read_json
from hdmi_gates.fh_agent_driver import drive
from hdmi_gates.fh_agent_runner import EpisodeStop, ToolCall, ToolResult, dry_run, run_episode
from hdmi_gates.fh_lab_backend import LabBackend, VisionEntryGuard
from hdmi_gates.fh_prims import Quantity, Report
from hdmi_gates.slide_skill import BODY_TIP_MM
from hdmi_gates.vision_entry_skill import OBSERVATION_MM
from offline_vision_entry_check import EntryPlant
from test_fh_truth_audit import TruthTask
from test_vision_entry_skill import Fixture, observation


@pytest.fixture(autouse=True)
def _pin_token_budgets(monkeypatch):
    """Budget logic is tested at the original 40k / 400k caps; production values may change."""
    import hdmi_gates.fh_agent_bridge as bridge
    monkeypatch.setattr(bridge, "MAX_TOKENS", 40_000)
    monkeypatch.setattr(bridge, "MAX_TOTAL_TOKENS", 400_000)


CYCLE = [
    ("observe", {}), ("align_above", {}), ("descend_entry", {}),
    ("insert", {}), ("seat_check", {}), ("unload", {}), ("withdraw", {}),
]


def scripted(calls, usage=20):
    queue = chain(calls, repeat(("stop", {})))

    def llm(_request, _done):
        name, arguments = next(queue)
        return json.dumps(dict(name=name, arguments=arguments, reason="CPU script")), usage

    return llm


def execute(plant, directory, mode, llm, *, capture=None, timeout=.4, **options):
    bridge = AgentBridge(directory, plant.sim_time, mode=mode, timeout_s=timeout, poll_s=.002)
    worker = None
    termination = "test_failed"
    if llm is not None:
        worker = Thread(target=drive, args=(directory, llm), kwargs={"poll_s": .002}, daemon=True)
        worker.start()
    settings = bridge.episode_options() | options
    try:
        if capture is None:
            episode = dry_run(plant, bridge, directory / "calls.jsonl", **settings)
        else:
            episode = run_episode(plant, capture, bridge, directory / "calls.jsonl", **settings)
        termination = episode.termination
        return episode
    finally:
        bridge.finish(termination)
        if worker is not None:
            worker.join(2)
            assert not worker.is_alive()


@pytest.mark.parametrize("mode", ["full", "escalate"])
def test_entry_plant_recovers_and_seats(mode, tmp_path):
    plant = EntryPlant(OBSERVATION_MM[:2], mouth_entry=True, housing_contact=True)
    plant.cmd[2] = plant.start_z = OBSERVATION_MM[2] + BODY_TIP_MM[2]
    original = plant.camera_pose
    tripped = iter((1., -1., 1.))

    def camera_pose():
        xyz, rotation = original()
        return xyz + [next(tripped, 0.), 0., 0.], rotation

    plant.camera_pose = camera_pose
    calls = [("observe", {})] + CYCLE if mode == "full" else CYCLE
    episode = execute(plant, tmp_path, mode, scripted(calls), timeout=2)
    assert episode.termination == "seated", [entry.text for entry in episode.history]
    assert [step.report.termination for step in episode.history] == [
        "rejected", "accepted", "tared", "free_descent", "floor_evidence",
        "supported", "unloaded", "clear",
    ]
    first = read_json(tmp_path / "req_001.json")
    assert first["mode"] == mode
    assert first["triggering_termination"] == ("vision_rejected" if mode == "escalate" else None)
    if mode == "escalate":
        assert len(first["history"]) == 1 and first["history"][0]["termination"] == "rejected"
        assert first["history"][0]["allowed_next"] == ["observe"]
        assert first["remaining"]["calls"] == 39
    assert read_json(tmp_path / "DONE")["tokens"] == 20 * len(calls)


@pytest.mark.parametrize("mode", ["full", "escalate"])
@pytest.mark.parametrize("case,expected", [
    ("stop", "agent_stop"), ("timeout", "agent_timeout"),
    ("malformed", "agent_invalid"), ("overspend", "agent_token_limit"),
    ("overspend_total", "agent_total_token_limit"),
])
def test_terminal_responses_cannot_command_motion(mode, case, expected, tmp_path):
    fake = {
        "stop": scripted([]),
        "timeout": None,
        "malformed": lambda *_: ('{"name":', 43),
        "overspend": scripted([("observe", {})], usage=40_001),
        "overspend_total": scripted([("observe", {})], usage=dict(
            input_tokens=400_000, cached_input_tokens=399_999, output_tokens=1)),
    }[case]
    plant = Fixture()
    episode = execute(plant, tmp_path, mode, fake, capture=lambda *_: None,
                      timeout=.04 if fake is None else 1)
    assert episode.termination == expected
    assert not plant.commands
    assert len(episode.history) == (mode == "escalate")
    assert len(list(tmp_path.glob("req_*.json"))) == 1
    done = read_json(tmp_path / "DONE")
    if case == "overspend":
        assert done["uncached_tokens"] == done["total_tokens"] == 40_001
    if case == "overspend_total":
        assert (done["uncached_tokens"], done["total_tokens"]) == (2, 400_001)


def test_history_compacts_only_reports_older_than_four():
    history = [
        ToolResult(ToolCall("observe", {}), Report("observe", {}, "accepted", duration_s=i,
                   quantities={"height": Quantity(2., unit="mm")}, allowed_next=["align_above"]), "")
        for i in range(7)
    ]
    payload = history_payload(history, {"observe", "align_above"})
    assert payload[:3] == [
        {"text": _history_line(step, {"observe", "align_above"}), "allowed_next": ["align_above"]}
        for step in history[:3]
    ]
    assert [report["duration_s"] for report in payload[3:]] == [3, 4, 5, 6]
    assert all(report["quantities"]["height"]["unit"] == "mm" for report in payload[3:])


def test_sim_and_call_budgets_and_exact_token_limit(tmp_path):
    plant = Fixture()
    plant.tip[2] = 6.

    def hold(controller, *_):
        controller.step("observe_hold")
        return observation()

    simulation = execute(plant, tmp_path / "sim", "full", scripted([("observe", {})]),
                         capture=hold, max_sim_s=.07)
    assert simulation.termination == "sim_time_limit"
    assert simulation.sim_time_s == pytest.approx(.05)
    tick = 0

    def capture(*_):
        nonlocal tick
        tick += 1
        return observation(x=tick / 100)

    many = execute(plant, tmp_path / "calls", "full", scripted(repeat(("observe", {}))), capture=capture)
    assert many.termination == "call_limit"
    assert len(many.history) == 40 and tick == 80
    assert read_json(tmp_path / "calls" / "req_040.json")["remaining"]["calls"] == 1

    exact = execute(plant, tmp_path / "tokens", "full", scripted([("observe", {})], 40_000), capture=capture)
    assert exact.termination == "agent_token_limit"
    assert len(exact.history) == 1


def test_escalate_spends_zero_tokens_when_l0_succeeds(tmp_path):
    plant = Fixture(lambda tip: np.array([0., 0., max(0., (-tip[2] - 9.12) * 20.)]))
    plant.tip[2] = 6.
    episode = execute(plant, tmp_path, "escalate", None, capture=lambda *_: observation())
    assert episode.termination == "seated", [entry.text for entry in episode.history]
    assert read_json(tmp_path / "DONE")["tokens"] == 0
    assert not list(tmp_path.glob("req_*.json"))


def test_request_projection_excludes_truth_and_interlock(tmp_path, monkeypatch):
    torch = pytest.importorskip("torch")
    monkeypatch.setitem(sys.modules, "transforms3d", sys.modules.get("transforms3d", SimpleNamespace()))
    task = TruthTask()
    robot = SimpleNamespace(root_pose=SimpleNamespace(R=np.eye(3), p=np.zeros(3)), _arm_ids=slice(None),
                            robot=SimpleNamespace(data=SimpleNamespace(joint_pos=torch.zeros(1, 7))),
                            set_arm=lambda *_, **__: None)
    frame = SimpleNamespace(p=np.zeros(3), R=np.eye(3))
    monkeypatch.setattr(LabBackend, "_sensed_raw", lambda self: (np.zeros(3), np.zeros(3)))
    backend = LabBackend(task=task, robot=robot, dt=1 / 120, top=0., normal=np.r_[0., 0., 1.],
                         cap_n=3., commanded_ee_pose=lambda q: frame, jacobian=None,
                         tip=lambda: (np.array([0., 0., .006]), None), force=None, from_command=False,
                         seated=lambda: False, frame_pose=frame, truth_free=True)
    marker = .73331919
    interlock_reads = []

    def external():
        interlock_reads.append(marker)
        return marker

    backend.vision_guard = VisionEntryGuard(external, lambda _row: None)
    backend.pad_squeeze_n = np.zeros(2)
    bridge = AgentBridge(tmp_path, backend.sim_time, mode="full", timeout_s=2, poll_s=.002)
    forbidden = ("truth_placement", "hole_pose", "task.socket.pose", "external_contact", "peak_external_n")
    contamination = "|".join(forbidden)
    leak = ToolResult(ToolCall("observe", dict(truth_pose=contamination)),
                      Report("observe", {"hole_pose": contamination}, termination="accepted",
                             flags=[*forbidden, "head_wrist_agree"],
                             quantities={"peak_external_n": Quantity(marker, unit="N"),
                                         "depth": Quantity(contamination, unit="mm"),
                                         "height": Quantity(6., unit=contamination)},
                             events=[{"truth_event": contamination}]), contamination)
    assert _history_line(leak, bridge.names) == (
        "observe: accepted after 0 s; flags=head_wrist_agree; stage=wrist; height=6 mm")

    def policy(history):
        return bridge((*history, leak) if history else history)

    worker = Thread(target=drive, args=(tmp_path, scripted([("observe", {})])), daemon=True)
    worker.start()

    def capture(controller, *_):
        controller.step("observe_hold")
        return observation(height=backend.tip_est_mm()[2])

    try:
        episode = run_episode(backend, capture, policy, tmp_path / "calls.jsonl", **bridge.episode_options())
    finally:
        bridge.finish("test_finished")
        worker.join(2)
    assert episode.termination == "agent_stop"
    assert backend.truth_free and task.truth_reads == 0 and interlock_reads
    for request in tmp_path.glob("req_*.json"):
        payload = request.read_text()
        assert not re.search(r"truth_\w*|hole_pose|task\.[^\s\"]*pose|external_contact|peak_external_n|733319", payload)
        parsed = json.loads(payload)
        keys = {"tool_schemas", "rules_digest", "history", "mode",
                "triggering_termination", "remaining", "timeout_s"}
        if parsed["history"]:
            keys.add("allowed_next")
            assert parsed["allowed_next"] == parsed["history"][-1]["allowed_next"]
        assert set(parsed) == keys
        assert all("allowed_next" in report for report in parsed["history"])
    safe = read_json(tmp_path / "req_002.json")["history"][-1]
    assert safe["quantities"]["height"]["value"] == 6
    assert safe["quantities"]["height"]["unit"] == "mm"


@pytest.mark.parametrize("response", [
    {"name": "observe", "arguments": {"stage": "truth_pose"}, "reason": "bad"},
    {"name": "ease_down", "arguments": {}, "reason": "missing"},
    {"name": "withdraw", "arguments": {"cap_n": True}, "reason": "wrong type"},
    {"name": "withdraw", "arguments": {"cap_n": 4}, "reason": "out of range"},
    {"name": "observe", "arguments": {}, "reason": "x" * 201},
])
def test_sim_side_independently_validates_schema(response, tmp_path):
    bridge = AgentBridge(tmp_path, lambda: 0., mode="full", timeout_s=.15)
    atomic_json(tmp_path / "resp_001.json", response)
    result = run_episode(Fixture(), lambda *_: None, bridge, tmp_path / "calls.jsonl")
    assert result.termination == "agent_invalid" and not result.history


def test_no_off_lab_import_or_route_change():
    import ast

    path = Path(__file__).resolve().parents[1] / "hdmi_gates" / ("hdmi_" + "lab.py")
    tree = ast.parse(path.read_text())
    options = [node for node in ast.walk(tree) if isinstance(node, ast.Call)
               and any(isinstance(arg, ast.Constant) and arg.value == "--fh-agent" for arg in node.args)]
    assert len(options) == 1
    assert next(kw.value.value for kw in options[0].keywords if kw.arg == "default") == "off"
    fn = next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == "run_vision_entry")
    assert fn.args.defaults[0].value is None
    code = {ast.unparse(node) for node in ast.walk(fn) if isinstance(node, ast.Assign)}
    assert "outcome = skill.run() if to_observation(skill, initial_transfer=True) else 'cap'" in code
    assert "outcome = skill.run(resume_attempt=0)" in code


def test_cached_turns_allow_more_than_three_decisions(tmp_path):
    plant = Fixture()
    usage = dict(input_tokens=80_000, cached_input_tokens=79_000, output_tokens=0)
    poses = count()

    def capture(*_):
        return observation(x=next(poses) / 100)

    result = execute(plant, tmp_path, "full", scripted(repeat(("observe", {})), usage),
                     capture=capture)
    assert result.termination == "agent_total_token_limit"
    assert len(result.history) == 5
    assert read_json(tmp_path / "DONE") == dict(termination="agent_total_token_limit",
                                               decisions=5, tokens=5_000,
                                               uncached_tokens=5_000, total_tokens=400_000)
    assert read_json(tmp_path / "req_005.json")["remaining"]["total_tokens"] == 80_000
    rows = [json.loads(line) for line in (tmp_path / "decisions.jsonl").read_text().splitlines()]
    assert rows[-1]["uncached_tokens"] == 1_000
    assert rows[-1]["total_tokens"] == 80_000
    assert rows[-1]["episode_total_tokens"] == 400_000


@pytest.mark.parametrize("revised", [False, True])
def test_repeat_reasks_once_and_charges_same_decision(revised, tmp_path):
    calls = [("unload", {}), ("withdraw", {}), ("unload", {"lateral_check": False}),
             ("unload", {}), ("observe" if revised else "unload", {})]
    plant = Fixture()
    result = execute(plant, tmp_path, "full", scripted(calls), capture=lambda *_: observation())
    assert result.termination == ("agent_stop" if revised else "agent_loop")
    assert [step.call.name for step in result.history] == [
        "unload", "withdraw", "unload", *(["observe"] if revised else [])]
    rejection = read_json(tmp_path / "req_005.json")["rejection"]
    assert '"name": "unload"' in rejection and "invalid_state" in rejection
    rows = [json.loads(line) for line in (tmp_path / "decisions.jsonl").read_text().splitlines()]
    assert [row["decision"] for row in rows[:5]] == [1, 2, 3, 4, 4]
    assert read_json(tmp_path / "DONE")["tokens"] == (120 if revised else 100)
    assert not plant.commands


def test_agent_completion_stream_is_consumed_by_off_replay(tmp_path):
    # Run the installed lab recording hooks and serializer without importing
    # simulator code. Pull only the recorder's small source blocks.
    from itertools import dropwhile, takewhile
    from textwrap import dedent
    from hdmi_gates.fh_motion_replay import LIFT_MM, replay_commands

    path = Path(__file__).resolve().parents[1] / "hdmi_gates" / ("hdmi_" + "lab.py")

    def between(start, end):
        with path.open() as source:
            tail = dropwhile(lambda line: not line.startswith(start), source)
            return dedent("".join(takewhile(lambda line: not line.startswith(end), tail)))

    class TimedPlant(Fixture):
        @property
        def step_count(self):
            return self.clock

    plant = TimedPlant()
    plant.phase = "setup"
    plant.tip[2] = 6.
    plant.load = lambda tip: np.array([0., 0., max(0., (-tip[2] - 9.14) * 30.)])
    scope = dict(task=plant, backend=plant, save_motion=True, commands=[],
                 hand_command=lambda: [*(plant.tip / 1000), 1., 0., 0., 0.],
                 original_step=plant.step, original_rezero=plant.rezero_bias,
                 descent_start=None,
                 np=np, json=json, directory=tmp_path, seed=42, setup={}, opening=np.eye(4),
                 initial_bias={}, free_air=[], descent_windows=[], contact_mask=[])
    hooks = between("    def add_command(", "    latest = None")
    exec("def install():\n    peak_entry_n = peak_in_hole_n = peak_withdraw_n = 0.\n" + "".join("    " + line for line in hooks.splitlines(keepends=True)),
         scope)
    scope["install"]()
    episode = execute(plant, tmp_path, "full", scripted(CYCLE), capture=lambda *_: observation(),
                      timeout=2)
    assert episode.termination == "seated"
    exec(between('            (directory / "motion.json").write_text', "        else:"), scope)
    motion = read_json(tmp_path / "motion.json", limit=5_000_000)
    moves = []
    assert replay_commands(motion, [0., 0., 1.], lambda *args: moves.append(args)) == plant.clock
    assert len(moves) == len(motion["commands"]) > 2
    for (pose, steps, phase), command in zip(moves, motion["commands"], strict=True):
        np.testing.assert_allclose(pose, np.asarray(command["hand_end_m_wxyz"]) +
                                   [0, 0, LIFT_MM / 1000, 0, 0, 0, 0])
        assert (steps, phase) == (command["steps"], command["phase"])


@pytest.mark.parametrize("mode", ["full", "escalate"])
def test_live_episode_budget_exposed_in_remaining(mode, tmp_path):
    clock = [200.]
    bridge = AgentBridge(tmp_path, lambda: clock[0], mode=mode)
    assert bridge.episode_options()["max_sim_s"] == 180.
    assert bridge.episode_options()["max_calls"] == 40
    assert bridge.timeout_s == 120.
    if mode == "escalate":
        bridge.escalate("timeout_in_hole")
    worker = Thread(target=drive, args=(tmp_path, scripted([])))
    worker.start()
    try:
        clock[0] += 41.5
        with pytest.raises(EpisodeStop, match="agent_stop"):
            bridge(())
        assert read_json(tmp_path / "req_001.json")["remaining"]["sim_time_s"] == 138.5
    finally:
        bridge.finish("agent_stop")
        worker.join(2)


def test_stagnation_blocks_different_arguments_and_resets_after_progress(tmp_path):
    # Unload is initially outside the legal set. Its varied failures still count.
    failed = [("unload", {"dwell_s": dwell}) for dwell in (.5, .6, .7)]
    calls = failed + [("unload", {"dwell_s": .8}), ("observe", {"stage": "wrist"}),
                      ("unload", {"dwell_s": .8})]
    result = execute(Fixture(), tmp_path, "full", scripted(calls), capture=lambda *_: observation())
    assert result.termination == "agent_stop"
    assert [step.call.name for step in result.history] == ["unload"] * 3 + ["observe", "unload"]
    assert result.history[2].blocked_tools == ("unload",)
    assert result.history[3].blocked_tools == result.history[4].blocked_tools == ()
    assert "Tool unload is blocked" in read_json(tmp_path / "req_005.json")["rejection"]
    assert read_json(tmp_path / "DONE")["decisions"] == 6


def test_stagnation_empties_allowed_next_and_stops_without_another_request(tmp_path):
    calls = [("observe", {"stage": stage}) for stage in ("wrist", "close", "coarse")]
    result = execute(Fixture(), tmp_path, "full", scripted(calls), capture=lambda *_: None)
    assert result.termination == "agent_stalled"
    assert [step.report.allowed_next for step in result.history] == [["observe"], ["observe"], []]
    assert result.history[-1].blocked_tools == ("observe",)
    assert read_json(tmp_path / "DONE")["decisions"] == 3
    assert not (tmp_path / "req_004.json").exists()


def test_unload_failure_handoff_advertises_public_recovery(tmp_path, monkeypatch):
    from hdmi_gates.fh_l0_sequence import L0Sequence

    def fail_unload(sequence, on_failure):
        sequence.stroke = SimpleNamespace(branch="r6")
        sequence.controller.in_hole = True
        sequence.controller.raw_force[2] = sequence.controller.force[2] = -.2
        sequence._on_primitive(Report("unload", {}, termination="tension"))
        return on_failure("unload_tension")

    monkeypatch.setattr(L0Sequence, "run", fail_unload)
    episode = execute(Fixture(), tmp_path, "escalate", scripted([]), capture=lambda *_: observation())
    assert episode.termination == "agent_stop"
    assert episode.history[0].report.allowed_next == ["unload"]
    assert read_json(tmp_path / "req_001.json")["allowed_next"] == ["insert", "unload", "withdraw", "relieve_in_hole"]
