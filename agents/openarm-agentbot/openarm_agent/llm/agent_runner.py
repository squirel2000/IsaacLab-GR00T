"""PyRUA-style cell loop: the LLM writes one Python cell per turn, we run it against RoboAPI, feed back the output.

The LLM is the Claude Code CLI in print mode or the Codex CLI, resumed by session id so the conversation carries over. Every call's token usage goes to calls.jsonl.
"""

import contextlib
import io
import json
import re
import subprocess
import time
import traceback
from dataclasses import dataclass
from pathlib import Path

CODE_BLOCK = re.compile(r"```(?:python|py)?\s*\n(.*?)```", re.DOTALL)
MAX_OUTPUT_CHARS = 4000
PLACED_UPRIGHT_MAX_TILT_DEG = 15.0

# Episode success, judged on api.check() after the agent replies DONE.
# mug_lifted already requires the mug upright (tilt <= 30 deg); env mug_placed is xy < 16 mm and height < 5 mm.
GOALS = {
    "lift": lambda c: bool(c["mug_lifted"]),
    "place_upright": lambda c: bool(c["subtask"]["mug_placed"]) and c["mug_tilt_deg"] <= PLACED_UPRIGHT_MAX_TILT_DEG,
}


def first_message(keyframes=()) -> str:
    """Opening user message. Keyframe PNG paths are written as absolute paths so CodexCli attaches them with -i."""
    text = "Begin. The scene was just reset."
    if keyframes:
        lines = [f"{i}. {caption}: {path}" for i, (path, caption) in enumerate(keyframes, 1)]
        text += "\n\nReference keyframes (attached images, in order):\n" + "\n".join(lines)
    return text


@dataclass
class LlmReply:
    text: str
    input_tokens: int
    output_tokens: int
    cache_read_tokens: int
    cache_creation_tokens: int
    wall_s: float
    cost_usd: float = 0.0


class ClaudeCli:
    """One conversation with `claude -p`, continued with --resume. Only the Read tool (to view saved frames)."""

    def __init__(self, cli: str, model: str, effort: str, system_prompt: str, add_dirs=(), timeout_s: float = 900.0):
        self.cli, self.model, self.effort = cli, model, effort
        self.system_prompt = system_prompt
        self.add_dirs = list(add_dirs)
        self.timeout_s = timeout_s
        self.session_id = None

    def __call__(self, message: str) -> LlmReply:
        cmd = [self.cli, "-p", message, "--output-format", "json", "--model", self.model, "--effort", self.effort,
               "--tools", "Read", "--allowedTools", "Read", "--setting-sources", "", "--max-turns", "6"]
        for d in self.add_dirs:
            cmd += ["--add-dir", str(d)]
        if self.session_id is None:
            cmd += ["--system-prompt", self.system_prompt]
        else:
            cmd += ["--resume", self.session_id]
        t0 = time.monotonic()
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=self.timeout_s)
        wall = time.monotonic() - t0
        if proc.returncode != 0:
            raise RuntimeError(f"claude CLI failed ({proc.returncode}): {proc.stderr[-2000:] or proc.stdout[-2000:]}")
        data = json.loads(proc.stdout)
        self.session_id = data.get("session_id", self.session_id)
        usage = data.get("usage", {})
        return LlmReply(
            text=data.get("result", ""),
            input_tokens=int(usage.get("input_tokens", 0)),
            output_tokens=int(usage.get("output_tokens", 0)),
            cache_read_tokens=int(usage.get("cache_read_input_tokens", 0)),
            cache_creation_tokens=int(usage.get("cache_creation_input_tokens", 0)),
            wall_s=wall,
            cost_usd=float(data.get("total_cost_usd", 0.0) or 0.0),
        )


PNG_PATH = re.compile(r"[\w./-]+\.png")


class CodexCli:
    """One conversation with `codex exec --json`, continued with `codex exec resume <thread>`.

    Codex has no separate system prompt in exec mode, so it is sent as the first message. Its own agent prompt
    adds ~18k input tokens per call (mostly cached). PNG paths in a message (from api.show) are attached with -i.
    Usage mapping: Codex input_tokens already include cached_input_tokens, so input = input - cached here.
    turn.completed usage is CUMULATIVE over the thread on `exec resume` (measured 2026-11-09: "ok" turns reported
    20.3k, 42.0k, 63.6k), so each reply reports the difference from the previous call. Summing the raw values
    overcounts ~3x and hits the 300k cap after a few cells.
    User plugins / MCP servers are switched off per call so runs do not depend on the operator's Codex setup.
    lean=True also drops Codex's own agent prompt, memory/multi-agent/tool features and the user's config.toml and
    AGENTS.md, and sends system_prompt as the model instructions: a one-line call measured 22.5k -> 8.4k input
    tokens (2026-11-11). The user config is ignored, so lean needs an explicit model.
    """

    LEAN_DISABLE = ("memories", "multi_agent", "computer_use", "browser_use", "apps", "plugins", "shell_tool", "unified_exec",
                    "image_generation", "goals", "skill_search", "tool_suggest", "collaboration_modes", "sleep_tool")

    def __init__(self, cli: str, model: str | None, effort: str, system_prompt: str, workdir: str = "/tmp", timeout_s: float = 900.0,
                 lean: bool = False):
        if lean and not model:
            raise ValueError("lean Codex ignores config.toml, so it needs an explicit model")
        self.cli, self.model, self.effort = cli, model, effort
        # Name for the logs only; model None means "Codex config default" and no -m flag.
        self.model_label = model or "codex-config-default"
        self.system_prompt = system_prompt
        self.workdir = workdir
        self.timeout_s = timeout_s
        self.session_id = None
        self._previous_usage = {}
        self.lean = lean
        self.instructions_file = None
        if lean:
            self.instructions_file = Path(workdir) / "codex_instructions.md"
            self.instructions_file.write_text(system_prompt)

    ISOLATION = ["-c", "mcp_servers={}", "-c", "plugins={}", "-c", "project_doc_max_bytes=0"]

    def _command(self, message: str) -> list[str]:
        images = [p for p in PNG_PATH.findall(message) if p.startswith("/")]
        if self.session_id is None:
            cmd = [self.cli, "exec", "--json", "--skip-git-repo-check", "--sandbox", "read-only", "-C", self.workdir]
            if not self.lean:
                message = f"{self.system_prompt}\n\n---\n\n{message}"
        else:
            cmd = [self.cli, "exec", "resume", "--json", "--skip-git-repo-check"]
        if self.model:
            cmd += ["-m", self.model]
        cmd += ["-c", f"model_reasoning_effort={self.effort}", *self.ISOLATION]
        if self.lean:
            cmd += ["--ignore-user-config", "--ignore-rules", "-c", f"model_instructions_file={self.instructions_file}"]
            for feature in self.LEAN_DISABLE:
                cmd += ["--disable", feature]
        for image in images:
            cmd += ["-i", image]
        if images:
            cmd.append("--")  # `exec -i` takes several values and would swallow the prompt
        if self.session_id is not None:
            cmd.append(self.session_id)
        return cmd + [message]

    @staticmethod
    def parse_events(stdout: str) -> dict:
        thread_id, texts, usage, error = None, [], {}, None
        for line in stdout.splitlines():
            if not line.strip().startswith("{"):
                continue
            event = json.loads(line)
            kind = event.get("type")
            if kind == "thread.started":
                thread_id = event.get("thread_id")
            elif kind == "item.completed" and event.get("item", {}).get("type") == "agent_message":
                texts.append(event["item"].get("text", ""))
            elif kind == "turn.completed":
                usage = event.get("usage", {})
            elif kind == "turn.failed":
                error = event.get("error", {}).get("message", "turn failed")
        return {"thread_id": thread_id, "text": "\n".join(texts), "usage": usage, "error": error}

    def _delta(self, cumulative: dict) -> dict:
        delta = {k: int(v) - int(self._previous_usage.get(k, 0)) for k, v in cumulative.items() if isinstance(v, (int, float))}
        self._previous_usage = {k: v for k, v in cumulative.items() if isinstance(v, (int, float))}
        return delta

    def __call__(self, message: str) -> LlmReply:
        t0 = time.monotonic()
        proc = subprocess.run(self._command(message), capture_output=True, text=True, timeout=self.timeout_s, cwd=self.workdir)
        wall = time.monotonic() - t0
        parsed = self.parse_events(proc.stdout)
        if parsed["error"] or (proc.returncode != 0 and not parsed["text"]):
            raise RuntimeError(f"codex exec failed ({proc.returncode}): {parsed['error'] or proc.stderr[-2000:]}")
        self.session_id = parsed["thread_id"] or self.session_id
        usage = self._delta(parsed["usage"])
        cached = int(usage.get("cached_input_tokens", 0))
        return LlmReply(
            text=parsed["text"],
            input_tokens=int(usage.get("input_tokens", 0)) - cached,
            output_tokens=int(usage.get("output_tokens", 0)),
            cache_read_tokens=cached,
            cache_creation_tokens=int(usage.get("cache_write_input_tokens", 0)),
            wall_s=wall,
        )


def extract_code(text: str):
    blocks = CODE_BLOCK.findall(text or "")
    return "\n\n".join(b.strip() for b in blocks) if blocks else None


AGENT_API = ("obj_pose", "rel_pose", "move_hand", "set_fingers", "hand_pose", "check", "show")
# An agent can use dir()/inspect/__globals__ to reach run_skills and the human constants, which bypasses the
# task. Cells are screened for introspection, and the agent only sees the documented functions.
INTROSPECTION = re.compile(r"__\w+__|\b(inspect|gc|sys|os|importlib|builtins|subprocess|ctypes)\b|\b(dir|vars|globals|locals|getattr|setattr|eval|exec|compile|open)\s*\(")
GUARD_PREFIX = "GUARD:"


class AgentApi:
    """The documented api functions only; no attribute leads back to the backend."""

    __slots__ = AGENT_API

    def __init__(self, api):
        for name in AGENT_API:
            object.__setattr__(self, name, getattr(api, name))

    def __repr__(self):
        return f"api({', '.join(AGENT_API)})"


def guard_cell(code: str, allowed=AGENT_API):
    """Refusal text for a cell that introspects the api or the runtime, else None."""
    hit = INTROSPECTION.search(code)
    if hit:
        return (f"{GUARD_PREFIX} refused, `{hit.group(0)}` is not allowed in this test. Only the documented api functions "
                f"({', '.join(allowed)}), numpy, math and print may be used. Nothing in the cell was run.")
    return None


def run_cell(code: str, namespace: dict, *, result_format="dict") -> str:
    """exec one cell; return printed output plus the value of a trailing expression or the traceback."""
    buf = io.StringIO()
    try:
        with contextlib.redirect_stdout(buf):
            exec(compile(code, "<cell>", "exec"), namespace)  # noqa: S102 - the agent's cell, by design
    except Exception as exc:  # noqa: BLE001 - errors are fed back to the agent
        buf.write(_cell_exception(exc, result_format))
    out = buf.getvalue()
    if len(out) > MAX_OUTPUT_CHARS:
        out = out[:MAX_OUTPUT_CHARS // 2] + "\n...[truncated]...\n" + out[-MAX_OUTPUT_CHARS // 2:]
    return out or "(no output)"

def _cell_exception(exc, result_format):
    from openarm_agent.runtime.errors import SkillError

    if result_format == "summary":
        kind = exc.kind if isinstance(exc, SkillError) else type(exc).__name__
        alternative = getattr(exc, "alternative", None)
        suffix = f"\nalternative: {alternative}" if alternative is not None else ""
        return f"{kind}: {exc}{suffix}\n"
    if isinstance(exc, SkillError):
        formatted = traceback.TracebackException.from_exception(exc, limit=3)
        current = formatted
        while current is not None:
            legacy = {"RuntimeError": RuntimeError, "ValueError": ValueError}.get(
                getattr(current.exc_type, "legacy_kind", None))
            if legacy is not None:
                current.exc_type = legacy
                if hasattr(current, "_exc_type_str"):
                    current._exc_type_str = legacy.__name__
            current = current.__cause__ or current.__context__
        return "".join(formatted.format())
    return traceback.format_exc(limit=3)



def run_episode(llm, api, log, task_message: str, success_fn, namespace_extra=None) -> dict:
    """Drive cells until the agent says DONE, a cap is hit, or cells run out. Returns the outcome dict."""
    namespace = {"api": AgentApi(api), **(namespace_extra or {})}
    message, reason = task_message, "max_cells"
    for cell in range(1, log.caps.max_cells + 1):
        reply = llm(message)
        log.llm(getattr(llm, "model_label", llm.model), reply.input_tokens + reply.cache_read_tokens + reply.cache_creation_tokens,
                reply.output_tokens, cache_read_tokens=reply.cache_read_tokens, wall_s=reply.wall_s, cell=cell,
                note=f"cost_usd={reply.cost_usd:.4f}")
        exceeded = log.budget_exceeded()
        if exceeded:
            reason = exceeded
            break
        code = extract_code(reply.text)
        if code is None:
            if "DONE" in reply.text:
                reason = "agent_done"
                break
            message = "No ```python block found. Reply with exactly one python block, or DONE when finished."
            continue
        output = guard_cell(code) or run_cell(code, namespace)
        log.cell(cell, code, output)
        message = f"Output of cell {cell}:\n{output}"
        if "DONE" in reply.text.replace(code, ""):
            reason = "agent_done"
            break
    check = api.check()
    return {"success": bool(success_fn(check)), "reason": reason, "check": check}
