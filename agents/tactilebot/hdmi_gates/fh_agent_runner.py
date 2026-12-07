"""Execute rule-constrained vision tools over an injected backend and policy.

Pass an iterable of tool calls or a callback(history) returning a call or None.
A future agent can select the next call using history entries' compact text.
"""

from collections import Counter
from dataclasses import dataclass, replace
import json
import itertools
import math
from numbers import Real

from .fh_l0_sequence import L0Sequence
from .fh_l1_sequence import L1Sequence, RECOVERY_TRIGGERS
from .fh_prims import Report
from .fh_tools import call_tool, render_report
from .fh_vprims import EpisodeLimit, VisionPrimitives


_TOOL_SUCCESS = {
    "observe": {"accepted", "coarse_localized"},
    "align_above": {"tared"},
    "descend_entry": {"r6", "free_descent"},
    "insert": {"floor_evidence"},
    "seat_check": {"supported"},
    "unload": {"unloaded"},
    "withdraw": {"clear"},
    "ease_down": {"eased"},
    "retreat": {"clear"},
    "relieve_in_hole": {"relaxed", "probed", "shifted", "turned", "floor_evidence", "extracted"},
}
_STAGNATION_LIMIT = 3


class EpisodeStop(Exception):
    """A callback requested a terminal outcome without another tool call."""


@dataclass(frozen=True)
class ToolCall:
    name: str
    arguments: dict


@dataclass(frozen=True)
class ToolResult:
    call: ToolCall
    report: Report
    text: str
    state_version: int | None = None
    blocked_tools: tuple[str, ...] = ()


@dataclass(frozen=True)
class EpisodeResult:
    termination: str
    history: tuple[ToolResult, ...]
    sim_time_s: float


def _json_value(value):
    if isinstance(value, dict):
        return {str(key): _json_value(item) for key, item in value.items()}
    if isinstance(value, (tuple, list)):
        return [_json_value(item) for item in value]
    if value is None or isinstance(value, (str, bool, int)):
        return value
    if isinstance(value, Real):
        return float(value) if math.isfinite(value) else None
    return repr(value)


def _tool_call(value):
    if isinstance(value, ToolCall):
        return value
    if isinstance(value, dict) and "name" in value and value.keys() <= {"name", "arguments"}:
        return ToolCall(value["name"], value.get("arguments", {}))
    return ToolCall("invalid_call", {})


def _report_dict(report):
    # Untrusted invalid parameters can contain nonnumeric lists or values.
    data = Report(report.name, {}, report.termination, report.duration_s,
                  report.flags, report.quantities, report.events,
                  allowed_next=report.allowed_next).as_dict(with_trace=False)
    data["params"] = _json_value(report.params)
    return data


def run_episode(backend, capture, calls, log_path, *, max_calls=None, max_sim_s=90.,
                coarse_capture=None, prepare=None, slip_mm=None, matched_rotation_deg=None,
                on_escalate=None, stop_on_success=False, start_motion=None, log=None, on_seat=None,
                on_report=None, recovery_transitions=True, stagnation_guard=False, escalate_l1=False,
                align_tilt=False, install=None, relax_turn=False):
    """Run a list/generator or synchronous next-call policy and append JSONL records.

    The deadline is checked before each backend step and atomic tare. Camera
    callbacks that move the arm must use the controller passed to them.
    The wrist provider takes (controller, attempt, index).
    """
    # max_calls=None: no call cap (user decision 2026-11-25: the L2 agent, Codex GPT-6.2 Sol, is usage-based;
    # the routine path is the distilled 0-token code skill). The simulation-time cap still bounds an episode.
    if ((max_calls is not None and (not isinstance(max_calls, int) or isinstance(max_calls, bool) or max_calls < 1))
            or not isinstance(max_sim_s, Real) or not math.isfinite(max_sim_s) or max_sim_s <= 0):
        raise ValueError("positive call and simulation-time budgets required")
    def wrist_capture(attempt, index):
        return capture(primitives.controller, attempt, index)

    if on_escalate is None:
        primitives = VisionPrimitives(backend, wrist_capture, coarse_capture=coarse_capture, prepare=prepare,
                                      slip_mm=slip_mm, matched_rotation_deg=matched_rotation_deg,
                                      log=log, on_seat=on_seat)
    else:
        if escalate_l1:
            primitives = L1Sequence(backend, wrist_capture, prepare=prepare, log=log, on_seat=on_seat,
                                    escalate_on_recovery=True, align_tilt=align_tilt, install=install,
                                    relax_turn=relax_turn)
        else:
            primitives = L0Sequence(backend, wrist_capture, prepare=prepare, log=log, on_seat=on_seat)
        primitives.coarse_capture = coarse_capture
        primitives.controller.b.slip_mm = slip_mm
        primitives.controller.b.matched_rotation_deg = matched_rotation_deg
    primitives.require_close = stop_on_success and prepare is not None
    primitives._recovery_transitions = recovery_transitions
    start = backend.sim_time()
    primitives.controller.b.deadline = start + max_sim_s
    if callable(calls):
        policy = calls
    else:
        queue = iter(calls)

        def policy(_history):
            return next(queue, None)

    history = []
    seat_supported = False

    def elapsed_time():
        return backend.sim_time() - start

    def record(call, report, state_version=None, blocked_tools=()):
        compact = render_report(report)
        history.append(ToolResult(call, report, compact, state_version, blocked_tools))
        row = dict(call_index=len(history), sim_time_s=elapsed_time(),
                   call=dict(name=call.name, arguments=call.arguments),
                   report=_report_dict(report), text=compact)
        stream.write(json.dumps(_json_value(row), allow_nan=False) + "\n")
        stream.flush()
        if on_report is not None:
            on_report(report)

    def record_l0(report):
        nonlocal seat_supported
        if report.name == "seat_check":
            seat_supported = report.termination == "supported"
            primitives._seat_supported = seat_supported
        if report.name == "unload" and report.termination in ("timeout", "tension"):
            primitives._allow_unload_recovery()
        report.allowed_next = primitives.allowed_next()
        record(ToolCall(report.name, report.params), report)
        if report.termination == "sim_time_limit":
            raise EpisodeStop("sim_time_limit")
        if max_calls is not None and len(history) >= max_calls:
            raise EpisodeStop("call_limit")

    def agent_calls():
        nonlocal seat_supported
        state_version = 1
        previous_state = primitives.decision_state()
        failures = Counter()
        if stagnation_guard and not primitives.allowed_next():
            return "agent_stalled"
        remaining = itertools.count() if max_calls is None else range(max_calls - len(history))
        for _ in remaining:
            elapsed = backend.sim_time() - start
            if elapsed >= max_sim_s - 1e-10:
                return "sim_time_limit"
            context = tuple(history)
            if context and context[-1].state_version is None:
                # L0 recorded its own legal moves before switching profiles.
                last = context[-1]
                public_report = replace(last.report, allowed_next=primitives.allowed_next())
                context = (*context[:-1], replace(last, report=public_report))
            selection = policy(context)
            if selection is None:
                return "completed"
            call = _tool_call(selection)
            try:
                report = call_tool(primitives, call.name, call.arguments)
            except EpisodeStop:
                raise
            except Exception as exc:
                name = call.name if isinstance(call.name, str) else "invalid_call"
                report = Report(name, {}, termination="backend_error",
                                duration_s=elapsed_time() - elapsed,
                                flags=[type(exc).__name__])
            if report.termination == "backend_error" or (
                    stop_on_success and call.name == "withdraw" and report.termination == "clear"
                    and seat_supported):
                report.allowed_next = []
            elif report.allowed_next is None:
                report.allowed_next = primitives.allowed_next()
            if report.termination not in ("sim_time_limit", "backend_error", "cap", "grasp_guard"):
                state = primitives.decision_state()
                if state != previous_state:
                    state_version += 1
                    previous_state = state
                    failures.clear()
                elif stagnation_guard and report.termination not in _TOOL_SUCCESS.get(report.name, ()):
                    failures[report.name] += 1
            blocked_tools = tuple(name for name, count in failures.items() if count >= _STAGNATION_LIMIT)
            if blocked_tools:
                report.allowed_next = [name for name in report.allowed_next if name not in blocked_tools]
            record(call, report, state_version, blocked_tools)
            if report.name == "relieve_in_hole" and "cap" in report.flags:
                return "cap"
            if report.termination in ("sim_time_limit", "backend_error", "cap", "grasp_guard"):
                return report.termination
            if stop_on_success:
                if call.name == "align_above" and report.termination == "tared":
                    seat_supported = False
                if call.name == "seat_check" and report.termination in ("supported", "unconfirmed"):
                    seat_supported = report.termination == "supported"
                    if seat_supported and on_seat is not None:
                        on_seat()
                if call.name == "withdraw" and report.termination == "clear" and seat_supported:
                    return "seated"
            if stagnation_guard and not report.allowed_next:
                return "agent_stalled"
            if elapsed_time() >= max_sim_s - 1e-10:
                return "sim_time_limit"
        return "completed" if isinstance(calls, (list, tuple)) and len(history) == len(calls) else "call_limit"

    def handoff(outcome):
        if escalate_l1:
            if not outcome.endswith("_in_hole") or outcome.removesuffix("_in_hole") not in RECOVERY_TRIGGERS:
                return outcome
            outcome = outcome.removesuffix("_in_hole")
        primitives._on_primitive = None
        primitives.use_public_profile()
        if outcome == "cap" or outcome.endswith("_cap"):
            primitives.state = "stopped"
        on_escalate(outcome)
        return agent_calls()

    with open(log_path, "a", encoding="utf-8") as stream:
        try:
            if start_motion is not None and not start_motion(primitives.controller):
                termination = "cap"
            elif on_escalate is None:
                termination = agent_calls()
            else:
                primitives._on_primitive = record_l0
                termination = primitives.run(on_failure=handoff)
        except EpisodeStop as stop:
            termination = str(stop)
        except EpisodeLimit:
            termination = "sim_time_limit"
    return EpisodeResult(termination, tuple(history), elapsed_time())


def dry_run(plant, calls, log_path, **budgets):
    """Run the same tools on a configured CPU SlidePlant/EntryPlant fixture.

    The fixture supplies camera_pose and rezero_bias, as EntryPlant does in
    tests/offline_vision_entry_check.py. Vision uses exact synthetic poses here.
    """
    import numpy as np

    from .vision_entry_skill import FIT_LIMITS, Observation

    def capture(_controller, _attempt, _index):
        xyz, attitude = plant.camera_pose()
        matrix = attitude.as_matrix()
        yaw = np.rad2deg(np.arctan2(matrix[1, 0], matrix[0, 0]))
        return Observation(np.r_[xyz[:2], yaw, xyz[2]], 0., dict.fromkeys(FIT_LIMITS, 0.),
                           attitude.inv().as_rotvec(degrees=True))

    return run_episode(plant, capture, calls, log_path, **budgets)
