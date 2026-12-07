"""Run the Codex policy beside one ForceHarness episode directory."""

import argparse
import fcntl
import json
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
import tempfile
import time

from .fh_agent_bridge import (TIMEOUT_S, atomic_json, decision_prompt, parse_json, read_json,
                              usage_tokens, validate_call)


ATTEMPT_TIMEOUT_S = 45.


class AgentUnavailable(Exception):
    def __init__(self, reset_at):
        self.reset_at = reset_at


def record_errors(events, attempt):
    errors = []
    for line in events.splitlines():
        try:
            event = parse_json(line)
        except ValueError:
            continue
        if not isinstance(event, dict) or event.get("type") not in ("error", "turn.failed"):
            continue
        detail = event.get("error", event)
        message = detail.get("message", event.get("message")) if isinstance(detail, dict) else detail
        if not isinstance(message, str):
            continue
        errors.append(message)
        if "usage limit" in message.casefold():
            attempt["usage_limited"] = True
            reset = (detail.get("reset_at") if isinstance(detail, dict) else None) or event.get("reset_at")
            match = re.search(r"(?:try again at\s+|resets? at\s+|reset_at\s*[:=]\s*)([^\n]+)",
                              message, re.I)
            if not reset and match:
                reset = match[1].rstrip(".").split(". ", 1)[0]
            if reset is not None:
                attempt["reset_at"] = str(reset)
    if errors:
        attempt["error"] = errors


def codex_usage(events, *, check_items=True):
    """Read the final turn's usage and reject any executed tool item."""
    usage = None
    for line in events.splitlines():
        if not line.strip():
            continue
        event = parse_json(line)
        if event.get("type") == "turn.completed":
            usage = event.get("usage")
            if usage is not None:
                usage_tokens(usage)
        if check_items and event.get("type", "").startswith("item."):
            if event.get("item", {}).get("type") not in ("reasoning", "agent_message", "error"):
                raise ValueError("unexpected Codex item")
    return usage


def codex_attempt(prompt_text, done, timeout, attempt):
    """Run one CLI in an owned process group and retain usage even on timeout."""
    with tempfile.TemporaryDirectory(prefix="fh-agent-") as directory:
        answer = Path(directory) / "answer.json"
        command = [
            "codex", "exec", "--model", "gpt-6.2-sol", "--sandbox", "read-only",
            "--ignore-user-config", "--ignore-rules", "--skip-git-repo-check", "--ephemeral",
            "--config", 'approval_policy="never"', "--config", 'web_search="disabled"',
            "--config", 'project_doc_max_bytes=0',
        ]
        for feature in ("shell_tool", "unified_exec", "multi_agent", "plugins", "image_generation",
                        "view_image", "sleep_tool", "skill_search", "goals"):
            command.extend(("--disable", feature))
        command.extend(("--enable", "skip_host_skill_discovery", "--json",
                        "--output-last-message", str(answer), "-"))
        prompt = Path(directory) / "prompt.txt"
        prompt.write_text(prompt_text, encoding="utf-8")
        start = time.monotonic()
        with (prompt.open("rb") as input_file, tempfile.TemporaryFile() as stdout,
              tempfile.TemporaryFile() as stderr):
            try:
                with subprocess.Popen(command, cwd=directory, start_new_session=True,
                                      stdin=input_file, stdout=stdout, stderr=stderr) as process:
                    try:
                        while not done() and (remaining := start + timeout - time.monotonic()) > 0:
                            try:
                                process.wait(timeout=min(.1, remaining))
                            except subprocess.TimeoutExpired:
                                continue
                            break
                        else:
                            attempt["timed_out"] = not done()
                            raise TimeoutError("Codex decision expired")
                    finally:
                        if process.returncode is None:
                            try:
                                os.killpg(process.pid, signal.SIGKILL)
                            except ProcessLookupError:
                                pass
                            process.wait()
                        attempt["exit_code"] = process.returncode
                    stdout.seek(0)
                    events = stdout.read().decode(errors="replace")
                    if process.returncode != 0:
                        return "", None
                    usage = codex_usage(events)
                    return answer.read_text(encoding="utf-8") if answer.exists() else "", usage
            finally:
                attempt["latency_s"] = round(time.monotonic() - start, 6)
                stderr.seek(max(0, stderr.seek(0, os.SEEK_END) - 16384))
                attempt["stderr_tail"] = stderr.read().decode(errors="replace").splitlines()[-20:]
                # An interrupted last event can be incomplete. Preserve any complete usage event.
                stdout.seek(0)
                record_errors(stdout.read().decode(errors="replace"), attempt)
                stdout.seek(0)
                for line in stdout:
                    if b"turn.completed" in line:
                        try:
                            usage = codex_usage(line.decode(), check_items=False)
                        except (ValueError, TypeError, AttributeError, RecursionError):
                            continue
                        if usage is not None:
                            attempt["usage"] = usage


def codex_call(request, done, *, attempts=None, log=None):
    """Retry a timeout or CLI failure once within the bridge's wall-clock window."""
    prompt = decision_prompt(request)
    deadline = time.monotonic() + min(TIMEOUT_S, float(request.get("timeout_s", TIMEOUT_S))) - .15
    for number in (1, 2):
        remaining = deadline - time.monotonic()
        if remaining <= 0 or done():
            break
        attempt = dict(attempt=number, exit_code=None, timed_out=False, usage=None)
        try:
            answer, usage = codex_attempt(prompt, done, min(ATTEMPT_TIMEOUT_S, remaining), attempt)
        except TimeoutError:
            if not attempt["timed_out"]:
                raise
        finally:
            if log is not None:
                log.write(json.dumps(attempt) + "\n")
                log.flush()
            if attempts is not None:
                attempts.append({key: value for key, value in attempt.items()
                                 if key not in ("stderr_tail", "error")})
        if attempt.get("usage_limited"):
            raise AgentUnavailable(attempt.get("reset_at"))
        if attempt["timed_out"]:
            continue
        if attempt["exit_code"] == 0:
            return answer, usage
        if number == 2:
            return "", attempt["usage"]
    raise TimeoutError("Codex decision expired")


def drive(directory, llm=codex_call, *, poll_s=.05):
    """Serve a directory until DONE, using llm(request, done) -> (reply text, usage)."""
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)

    def done():
        return (directory / "DONE").exists()

    with ((directory / ".driver").open("a") as lock,
          (directory / "driver.log").open("a", encoding="utf-8") as log):
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        index = 1
        while not done():
            suffix = f"{index:03d}.json"
            response_path = directory / ("resp_" + suffix)
            if response_path.exists():
                index += 1
                continue
            request_path = directory / ("req_" + suffix)
            if not request_path.exists():
                time.sleep(poll_s)
                continue

            start = time.monotonic()
            usage = None
            attempts = []
            try:
                request = read_json(request_path)
                if llm is codex_call:
                    answer, usage = llm(request, done, attempts=attempts, log=log)
                else:
                    answer, usage = llm(request, done)
                response = validate_call(parse_json(answer), request["tool_schemas"])
                if usage is not None:
                    usage_tokens(usage)
            except AgentUnavailable as exc:
                response = {"error": "agent_unavailable"}
                if exc.reset_at is not None:
                    response["reset_at"] = exc.reset_at
            except TimeoutError:
                response = {"error": "agent_timeout"}
            except (OSError, ValueError, KeyError, TypeError, AttributeError, OverflowError, RecursionError):
                response = {"error": "agent_invalid"}
            if done():
                return
            response.update(usage=usage, latency_s=round(time.monotonic() - start, 6))
            if attempts:
                response["attempts"] = attempts
            atomic_json(response_path, response)
            index += 1


def start_driver(directory, *, output=None):
    """Launch only the driver. Pass the same fresh episode directory to vision_entry."""
    return subprocess.Popen([sys.executable, "-B", "-m", "hdmi_gates.fh_agent_driver", str(Path(directory).resolve())],
                            cwd=Path(__file__).resolve().parents[1], start_new_session=True,
                            stdin=subprocess.DEVNULL, stdout=output, stderr=output)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("episode_dir", nargs="?", type=Path)
    parser.add_argument("--probe", action="store_true")
    args = parser.parse_args()

    def terminate(_signum, _frame):
        raise SystemExit(128 + signal.SIGTERM)

    signal.signal(signal.SIGTERM, terminate)
    if args.probe:
        if args.episode_dir is not None:
            parser.error("--probe takes no episode directory")
        attempt = {}
        available = False
        try:
            codex_attempt("Reply with OK.", lambda: False, ATTEMPT_TIMEOUT_S, attempt)
            available = attempt.get("exit_code") == 0
        except (TimeoutError, OSError, ValueError) as exc:
            print(str(exc), file=sys.stderr)
        if attempt.get("usage_limited"):
            print("reset_at=" + attempt.get("reset_at", "unknown"))
            return 3
        for message in attempt.get("error", ()):
            print(message, file=sys.stderr)
        return 0 if available else 1
    if args.episode_dir is None:
        parser.error("episode_dir is required unless using --probe")
    drive(args.episode_dir)
    return 0


if __name__ == "__main__":
    sys.exit(main())
