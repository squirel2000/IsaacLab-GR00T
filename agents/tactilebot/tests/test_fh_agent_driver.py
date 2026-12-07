import json
from pathlib import Path
import subprocess
import sys
from threading import Thread
import time

import pytest

import hdmi_gates.fh_agent_bridge as FAB
from hdmi_gates.fh_agent_bridge import AgentBridge, decision_prompt, read_json, usage_tokens
from hdmi_gates.fh_agent_driver import codex_usage, drive
from hdmi_gates.fh_agent_runner import run_episode
from test_vision_entry_skill import Fixture


def test_codex_usage_jsonl_rejects_tools_and_counts_cached_input_once():
    lines = [
        dict(type="thread.started", thread_id="example"),
        dict(type="item.completed", item=dict(type="error", message="a CLI notice")),
        dict(type="item.completed", item=dict(type="agent_message", text='{"name":"stop"}')),
        dict(type="turn.completed", usage=dict(input_tokens=40, cached_input_tokens=30, output_tokens=5)),
    ]
    reported = codex_usage("\n".join(map(json.dumps, lines)))
    assert reported == lines[-1]["usage"]
    assert usage_tokens(reported) == (15, 45)
    assert usage_tokens({"input_tokens": 40, "output_tokens": 5}) == (45, 45)
    assert usage_tokens({"total_tokens": 45}) == (45, 45)
    with pytest.raises(ValueError, match="invalid usage"):
        usage_tokens({"input_tokens": 40, "cached_input_tokens": 41, "output_tokens": 5})
    assert codex_usage(json.dumps(lines[0])) is None
    with pytest.raises(ValueError, match="unexpected Codex item"):
        codex_usage(json.dumps(dict(type="item.completed", item=dict(type="command_execution"))))


def test_driver_no_usage_fallback_and_done(tmp_path):
    plant = Fixture()
    bridge = AgentBridge(tmp_path, plant.sim_time, mode="full", poll_s=.001)

    def llm(_request, _done):
        return '{"name":"stop"}', None

    worker = Thread(target=drive, args=(tmp_path, llm), kwargs={"poll_s": .001}, daemon=True)
    worker.start()
    try:
        result = run_episode(plant, lambda *_: None, bridge, tmp_path / "calls.jsonl", **bridge.episode_options())
        assert result.termination == "agent_stop"
        request = read_json(tmp_path / "req_001.json")
        response = read_json(tmp_path / "resp_001.json")
        count = json.loads((tmp_path / "decisions.jsonl").read_text())
        reply = {key: response[key] for key in ("name", "arguments", "reason")}
        assert count["estimated"]
        assert count["tokens"] == (len(decision_prompt(request)) + len(json.dumps(reply)) + 3) // 4
        assert count["uncached_tokens"] == count["total_tokens"] == count["tokens"]
        assert response["usage"] is None and response["latency_s"] >= 0
    finally:
        bridge.finish("agent_stop")
        worker.join(2)
    assert not worker.is_alive()


def test_driver_killed_after_first_call_times_out_mid_episode(tmp_path):
    plant = Fixture()
    bridge = AgentBridge(tmp_path, plant.sim_time, mode="full", timeout_s=1., poll_s=.005)
    child = """
import sys
import time
from pathlib import Path
from hdmi_gates.fh_agent_driver import drive
directory = Path(sys.argv[1])

def llm(request, done):
    if not request["history"]:
        return '{"name":"observe","arguments":{},"reason":"first call"}', 12
    (directory / "waiting").touch()
    while not done():
        time.sleep(.02)
    return '{"name":"stop"}', 12

drive(directory, llm, poll_s=.002)
"""
    process = subprocess.Popen([sys.executable, "-B", "-c", child, str(tmp_path)],
                               cwd=Path(__file__).resolve().parents[1])
    killed = []

    def kill_on_second_request():
        deadline = time.monotonic() + 2.
        while time.monotonic() < deadline and not (tmp_path / "waiting").exists():
            time.sleep(.005)
        if process.poll() is None and (tmp_path / "waiting").exists():
            process.kill()
            killed.append(True)

    killer = Thread(target=kill_on_second_request, daemon=True)
    killer.start()
    try:
        outcome = run_episode(plant, lambda *_: None, bridge, tmp_path / "calls.jsonl", **bridge.episode_options())
        assert outcome.termination == "agent_timeout" and len(outcome.history) == 1
        assert killed == [True]
        assert read_json(tmp_path / "req_002.json")["remaining"]["tokens"] == FAB.MAX_TOKENS - 12
        assert not (tmp_path / "resp_002.json").exists()
    finally:
        bridge.finish("agent_timeout")
        if process.poll() is None:
            process.kill()
        process.wait(timeout=2.)
        killer.join(2.)


def test_driver_delivers_large_prompt_to_slow_reader(monkeypatch):
    from hdmi_gates.fh_agent_driver import codex_call

    popen = subprocess.Popen
    child = """
import json
from pathlib import Path
import sys
import time
time.sleep(.2)
data = sys.stdin.read()
assert data.endswith('z' * 50_000 + '"}')
Path(sys.argv[1]).write_text('{"name":"stop"}')
print(json.dumps({"type":"turn.completed","usage":{"input_tokens":15,"output_tokens":2}}))
"""

    def substitute(command, **kwargs):
        answer = command[command.index("--output-last-message") + 1]
        return popen([sys.executable, "-c", child, answer], **kwargs)

    monkeypatch.setattr(subprocess, "Popen", substitute)
    request = {"timeout_s": 2., "payload": "z" * 50_000}
    assert codex_call(request, lambda: False) == ('{"name":"stop"}', {"input_tokens": 15, "output_tokens": 2})


@pytest.mark.parametrize("hang_twice", [False, True])
def test_driver_retries_timed_out_process_group(monkeypatch, tmp_path, hang_twice):
    import hdmi_gates.fh_agent_driver as driver
    from hdmi_gates.fh_agent_runner import EpisodeStop

    monkeypatch.setattr(driver, "ATTEMPT_TIMEOUT_S", .4)
    cli = tmp_path / "codex"
    cli.write_text(
        f"#!{sys.executable}\n"
        """import json
import os
from pathlib import Path
import subprocess
import sys
import time

state = Path(os.environ["FAKE_CODEX_STATE"])
first = not (state / "first_prompt").exists()
prompt = sys.stdin.read()
(state / ("first_prompt" if first else "second_prompt")).write_text(prompt)
for index in range(25):
    print(f"stderr line {index}", file=sys.stderr, flush=True)
if first or os.environ["FAKE_CODEX_HANG_TWICE"] == "1":
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
    (state / ("child1" if first else "child2")).write_text(str(child.pid))
    if first:
        print(json.dumps({"type": "turn.completed", "usage": 19}), flush=True)
        print('{"type": "incomplete', end='', flush=True)
    time.sleep(30)
else:
    path = Path(sys.argv[sys.argv.index("--output-last-message") + 1])
    path.write_text('{"name":"stop"}')
    print(json.dumps({"type": "turn.completed", "usage": {
        "input_tokens": 40, "output_tokens": 5, "cached_input_tokens": 30}}))
""",
    )
    cli.chmod(0o755)
    monkeypatch.setenv("PATH", str(tmp_path))
    monkeypatch.setenv("FAKE_CODEX_STATE", str(tmp_path))
    monkeypatch.setenv("FAKE_CODEX_HANG_TWICE", str(int(hang_twice)))
    bridge = AgentBridge(tmp_path, lambda: 0., mode="full", timeout_s=2., poll_s=.002)
    worker = Thread(target=drive, args=(tmp_path,), kwargs={"poll_s": .002})
    worker.start()
    expected = "agent_timeout" if hang_twice else "agent_stop"
    try:
        with pytest.raises(EpisodeStop, match=expected):
            bridge(())
        decision = read_json(tmp_path / "decisions.jsonl")
        response = read_json(tmp_path / "resp_001.json")
        assert decision["response_status"] == expected and decision["latency_s"] < 2.
        assert decision["attempts"] == response["attempts"]
        assert [a["timed_out"] for a in decision["attempts"]] == [True, hang_twice]
        logs = [json.loads(line) for line in (tmp_path / "driver.log").read_text().splitlines()]
        assert [row["exit_code"] for row in logs] == [-9, -9 if hang_twice else 0]
        assert all(row["latency_s"] >= 0. for row in logs)
        assert all(row["stderr_tail"] == [f"stderr line {index}" for index in range(5, 25)] for row in logs)
        for child_file in sorted(tmp_path.glob("child*")):
            stat = Path("/proc") / child_file.read_text() / "stat"
            assert not stat.exists() or stat.read_text().split(") ", 1)[1].startswith("Z ")
        assert (tmp_path / "first_prompt").read_bytes() == (tmp_path / "second_prompt").read_bytes()
        assert decision["estimated"] is hang_twice
        if hang_twice:
            assert decision["tokens"] > 19 and decision["tokens"] == decision["total_tokens"]
        else:
            assert decision["uncached_tokens"] == 34 and decision["total_tokens"] == 64
    finally:
        bridge.finish(expected)
        worker.join(2.)
    assert not worker.is_alive()


@pytest.mark.parametrize("limited", [False, True])
def test_cli_stdout_error_and_nonzero_retry(monkeypatch, tmp_path, limited):
    from hdmi_gates.fh_agent_runner import EpisodeStop

    cli = tmp_path / "codex"
    cli.write_text(
        f"#!{sys.executable}\n"
        """import json
import os
from pathlib import Path
import sys

assert sys.argv[sys.argv.index("--model") + 1] == "gpt-6.2-sol"
state = Path(os.environ["FAKE_CODEX_STATE"])
if not state.exists() or os.environ["FAKE_CODEX_LIMIT"] == "1":
    state.touch()
    message = "You've hit your usage limit. Try again at 6:38 PM." if (
        os.environ["FAKE_CODEX_LIMIT"] == "1") else "Temporary connection failure"
    print(json.dumps({"type": "error", "message": message}))
    print(json.dumps({"type": "turn.failed", "error": {"message": message}}))
    sys.exit(1)
answer = Path(sys.argv[sys.argv.index("--output-last-message") + 1])
answer.write_text('{"name":"stop"}')
print(json.dumps({"type": "turn.completed", "usage": 15}))
""")
    cli.chmod(0o755)
    monkeypatch.setenv("PATH", str(tmp_path))
    monkeypatch.setenv("FAKE_CODEX_STATE", str(tmp_path / "ran"))
    monkeypatch.setenv("FAKE_CODEX_LIMIT", str(int(limited)))
    bridge = AgentBridge(tmp_path, lambda: 0., mode="full", timeout_s=2., poll_s=.002)
    worker = Thread(target=drive, args=(tmp_path,), kwargs={"poll_s": .002})
    worker.start()
    expected = "agent_unavailable" if limited else "agent_stop"
    try:
        with pytest.raises(EpisodeStop, match=expected):
            bridge(())
        logs = [json.loads(line) for line in (tmp_path / "driver.log").read_text().splitlines()]
        assert [row["exit_code"] for row in logs] == ([1] if limited else [1, 0])
        assert len(logs[0]["error"]) == 2
        if limited:
            assert bridge.reset_at == read_json(tmp_path / "resp_001.json")["reset_at"] == "6:38 PM"
        probe = subprocess.run([sys.executable, "-m", "hdmi_gates.fh_agent_driver", "--probe"],
                               capture_output=True, text=True, timeout=5)
        assert probe.returncode == (3 if limited else 0), probe.stderr
        assert probe.stdout == ("reset_at=6:38 PM\n" if limited else "")
    finally:
        bridge.finish(expected)
        worker.join(2.)
    assert not worker.is_alive()
    if limited:
        assert read_json(tmp_path / "DONE")["reset_at"] == "6:38 PM"
