"""Offline tests for the cell loop with a scripted fake LLM and the fake backend."""

import importlib
import json

import numpy as np
import pytest

from test_robo_api import TASK, FakeBackend, robo_api, run_log  # noqa: F401  (installs stubs)

agent_runner = importlib.import_module("openarm_agent.llm.agent_runner")


class FakeLlm:
    model = "fake-model"

    def __init__(self, replies):
        self.replies = list(replies)
        self.messages = []

    def __call__(self, message):
        self.messages.append(message)
        text = self.replies.pop(0)
        return agent_runner.LlmReply(text=text, input_tokens=100, output_tokens=50, cache_read_tokens=900,
                                     cache_creation_tokens=0, wall_s=0.1)


@pytest.fixture
def setup(tmp_path):
    backend = FakeBackend()
    log = run_log.RunLog(tmp_path / "run", caps=run_log.Caps(max_cells=5, max_llm_calls=10, max_tokens=100_000))
    api = robo_api.RoboAPI(backend, log, task=TASK)
    api.reset(seed=7)
    yield backend, log, api
    log.close()


def test_extract_code():
    assert agent_runner.extract_code("hi\n```python\nx = 1\n```\nbye") == "x = 1"
    assert agent_runner.extract_code("no code") is None


def test_run_cell_output_and_errors():
    ns = {}
    assert "3" in agent_runner.run_cell("print(1 + 2)", ns)
    out = agent_runner.run_cell("1 / 0", ns)
    assert "ZeroDivisionError" in out


def test_episode_runs_cells_feeds_output_and_counts_tokens(setup):
    backend, log, api = setup
    llm = FakeLlm([
        "```python\np = api.obj_pose('mug')\nprint(p['pos'])\n```",
        "```python\nt = api.rel_pose('mug', [-0.105, 0.043, 0.186], [91.7, 22.3, -20.6])\nprint(api.move_hand('left', t)['reached'])\n```",
        "DONE",
    ])
    result = agent_runner.run_episode(llm, api, log, "Pick the mug.", lambda c: c["mug_lifted"])
    record = log.end_episode(result["success"], reason=result["reason"])
    assert result["reason"] == "agent_done" and not result["success"]
    assert "True" in llm.messages[2]  # move_hand output fed back
    assert record["cells"] == 2 and record["llm_calls"] == 3
    assert record["tokens"] == 3 * (100 + 900 + 50)
    calls = [json.loads(line) for line in (log.run_dir / "calls.jsonl").read_text().splitlines()]
    assert sum(c["kind"] == "cell" for c in calls) == 2
    assert any(c.get("fn") == "move_hand" for c in calls)


def test_missing_code_block_gets_a_nudge(setup):
    _, log, api = setup
    llm = FakeLlm(["let me think", "DONE"])
    result = agent_runner.run_episode(llm, api, log, "task", lambda c: False)
    assert "No ```python block" in llm.messages[1]
    assert result["reason"] == "agent_done"


def test_token_cap_stops_episode(setup):
    _, log, api = setup
    log.caps = run_log.Caps(max_cells=5, max_llm_calls=10, max_tokens=1500)
    llm = FakeLlm(["```python\nprint(1)\n```"] * 5)
    result = agent_runner.run_episode(llm, api, log, "task", lambda c: False)
    assert result["reason"] == "max_tokens"


def test_success_uses_final_check(setup):
    backend, log, api = setup
    backend.state["mug"][2] += 0.05
    backend.obs = backend._make_obs()
    llm = FakeLlm(["DONE"])
    result = agent_runner.run_episode(llm, api, log, "task", lambda c: c["mug_lifted"])
    assert result["success"]


def test_cell_output_and_errors_are_logged(setup):
    _, log, api = setup
    llm = FakeLlm(["```python\nprint('hello')\n```", "```python\n1/0\n```", "DONE"])
    agent_runner.run_episode(llm, api, log, "task", lambda c: False)
    record = log.end_episode(False)
    calls = [json.loads(line) for line in (log.run_dir / "calls.jsonl").read_text().splitlines()]
    outputs = [c["output"] for c in calls if c["kind"] == "cell"]
    assert "hello" in outputs[0] and "ZeroDivisionError" in outputs[1]
    assert record["cell_errors"] == 1


CODEX_EVENTS = "\n".join([
    '{"type":"thread.started","thread_id":"t-1"}',
    '{"type":"turn.started"}',
    '{"type":"item.completed","item":{"id":"item_0","type":"agent_message","text":"```python\\nprint(2 + 3)\\n```"}}',
    '{"type":"turn.completed","usage":{"input_tokens":18311,"cached_input_tokens":7168,"cache_write_input_tokens":0,"output_tokens":15,"reasoning_output_tokens":0}}',
])


def test_codex_event_parsing():
    parsed = agent_runner.CodexCli.parse_events(CODEX_EVENTS)
    assert parsed["thread_id"] == "t-1" and "print(2 + 3)" in parsed["text"] and parsed["error"] is None
    assert parsed["usage"]["cached_input_tokens"] == 7168
    failed = agent_runner.CodexCli.parse_events('{"type":"turn.failed","error":{"message":"model_not_found"}}')
    assert failed["error"] == "model_not_found"


def test_codex_command_first_then_resume_with_images():
    cli = agent_runner.CodexCli("codex", None, "medium", "SYSTEM")
    first = cli._command("Begin.")
    assert first[:3] == ["codex", "exec", "--json"] and "read-only" in first and first[-1].startswith("SYSTEM")
    assert "-m" not in first and cli.model_label == "codex-config-default"  # no model given -> config default
    cli.session_id = "t-1"
    second = cli._command("Output of cell 1:\n{'path': '/tmp/run/frames/100_001_head.png'}")
    assert second[:3] == ["codex", "exec", "resume"] and "-i" in second
    assert second[second.index("-i") + 1] == "/tmp/run/frames/100_001_head.png"
    assert second[-3:-1] == ["--", "t-1"] and "SYSTEM" not in second[-1]


def test_codex_first_call_with_keyframes_keeps_prompt():
    cli = agent_runner.CodexCli("codex", None, "medium", "SYSTEM")
    cmd = cli._command(agent_runner.first_message([("/k/a.png", "approach")]))
    assert cmd[cmd.index("-i") + 1] == "/k/a.png"
    assert cmd[-2] == "--" and cmd[-1].startswith("SYSTEM")


def test_codex_usage_maps_to_reply(monkeypatch):
    class Done:
        returncode, stdout, stderr = 0, CODEX_EVENTS, ""

    monkeypatch.setattr(agent_runner.subprocess, "run", lambda *a, **k: Done())
    reply = agent_runner.CodexCli("codex", None, "medium", "S")("Begin.")
    assert reply.input_tokens == 18311 - 7168 and reply.cache_read_tokens == 7168 and reply.output_tokens == 15


def test_codex_cumulative_usage_becomes_per_call(monkeypatch):
    events = []
    for cumulative in (20343, 41964, 63602):
        events.append("\n".join([
            '{"type":"thread.started","thread_id":"t-1"}',
            '{"type":"item.completed","item":{"id":"i","type":"agent_message","text":"ok"}}',
            '{"type":"turn.completed","usage":{"input_tokens":%d,"cached_input_tokens":%d,"output_tokens":%d}}'
            % (cumulative, cumulative - 2000, cumulative // 10000),
        ]))

    class Proc:
        returncode, stderr = 0, ""

    outputs = iter(events)

    def fake_run(*a, **k):
        proc = Proc()
        proc.stdout = next(outputs)
        return proc

    monkeypatch.setattr(agent_runner.subprocess, "run", fake_run)
    cli = agent_runner.CodexCli("codex", None, "medium", "S")
    replies = [cli("m") for _ in range(3)]
    assert [r.input_tokens + r.cache_read_tokens for r in replies] == [20343, 21621, 21638]
    assert replies[1].input_tokens == 0  # the uncached part did not grow
    assert "mcp_servers={}" in cli._command("m")


def test_goals_place_upright():
    placed = {"subtask": {"mug_placed": True}, "mug_tilt_deg": 4.0, "mug_lifted": False}
    assert agent_runner.GOALS["place_upright"](placed)
    assert not agent_runner.GOALS["place_upright"]({**placed, "mug_tilt_deg": 88.0})
    assert not agent_runner.GOALS["place_upright"]({**placed, "subtask": {"mug_placed": False}})
    assert agent_runner.GOALS["lift"]({"mug_lifted": True})


def test_first_message_lists_keyframes():
    assert agent_runner.first_message() == "Begin. The scene was just reset."
    msg = agent_runner.first_message([("/k/a.png", "approach"), ("/k/b.png", "grasp")])
    assert "1. approach: /k/a.png" in msg and "2. grasp: /k/b.png" in msg
    assert agent_runner.PNG_PATH.findall(msg) == ["/k/a.png", "/k/b.png"]




def test_codex_lean_moves_prompt_to_instructions_file(tmp_path):
    cli = agent_runner.CodexCli("codex", "gpt-6-astra", "medium", "SYSTEM", workdir=str(tmp_path), lean=True)
    first = cli._command("Begin.")
    assert first[-1] == "Begin." and "--ignore-user-config" in first and "memories" in first
    assert f"model_instructions_file={tmp_path / 'codex_instructions.md'}" in first
    assert (tmp_path / "codex_instructions.md").read_text() == "SYSTEM"
    cli.session_id = "t1"
    second = cli._command("out")
    assert second[:3] == ["codex", "exec", "resume"] and "--ignore-user-config" in second and second[-2:] == ["t1", "out"]


def test_codex_lean_needs_model(tmp_path):
    import pytest
    with pytest.raises(ValueError):
        agent_runner.CodexCli("codex", None, "medium", "S", workdir=str(tmp_path), lean=True)


def test_guard_refuses_introspection_but_not_plain_cells():
    for bad in ('print(dir(api))', 'import inspect', 'f = api.obj_pose.__self__', 'g = getattr(api, "run_skills")'):
        assert agent_runner.guard_cell(bad).startswith(agent_runner.GUARD_PREFIX), bad
    ok = 'import numpy as np\nm = api.obj_pose("mug")["pos"]\nprint(np.round(m, 3), api.check())'
    assert agent_runner.guard_cell(ok) is None


def test_agent_api_exposes_only_documented_functions():
    class Backend:
        def obj_pose(self, n): return n
        def run_skills(self, f): return f
    for name in agent_runner.AGENT_API:
        setattr(Backend, name, Backend.obj_pose)
    api = agent_runner.AgentApi(Backend())
    assert api.obj_pose("mug") == "mug" and not hasattr(api, "run_skills")
