"""File-backed policy for the ForceHarness vision tools."""

import json
import math
from numbers import Real
from pathlib import Path
import re
import tempfile
import time

import numpy as np

from .fh_agent_runner import EpisodeStop
from .fh_prims import Quantity, Report
from .fh_tools import render_report, tool_schemas
from .vision_entry_skill import FIT_LIMITS


MAX_CALLS = 40
MAX_SIM_S = 180.
MAX_TOKENS = 150_000  # uncached input + output per episode (11-25: 40k ran out after 7 decisions)
MAX_TOTAL_TOKENS = 500_000  # including cached input
TIMEOUT_S = 120.

_L0_TOOLS = {"_retry_lift", "_retry_clearance", "_return_to_view"}
_OUTCOMES = frozenset("""
    accepted rejected coarse_localized stage_unavailable tared yaw_mismatch insufficient_clearance
    r6 free_descent rim_block jam floor_evidence seat_unconfirmed supported unconfirmed unloaded
    tension timeout clear extraction loaded loaded_at_clearance stalled reobserve return_failed eased no_travel cap
    invalid_parameters invalid_state sim_time_limit grasp_guard backend_error
    probed shifted turned turn_undone rising_load travel_limit time_limit load_blocked extracted stuck
    limiter_stall shallow_floor relaxed no_relief turn_limit
""".split())
_TRIGGERS = frozenset("""
    vision_rejected verification_failed cap retry_lift_failed return_failed rim_block jam timeout
    jam_in_hole timeout_in_hole seat_unconfirmed_in_hole rim_block_in_hole seat_unconfirmed
    unload_tension unload_timeout unload_cap withdraw_cap withdraw_extraction withdraw_timeout
    withdraw_loaded_at_clearance withdraw_stalled limiter_stall shallow_floor
""".split())
_FLAGS = frozenset("""
    fit_failed fit_residual head_wrist_disagree frame_disagreement head_wrist_agree frame_agreement
    close_hook bias_unavailable free_air_sanity_pass free_air_sanity_trip jam cap
    missing_pose lift_absorbed load_blocked no_relief_pose rising_load travel_limit time_limit
""".split())
# Fixed provenance and display units. Never pass arbitrary report text, params, units or events.
_QUANTITIES = {
    "mm": """tip_xy opening_xy_from_tip height tip_xyz drop depth depth_band_low realized_lift
             relief_travel realized_descent start_depth end_depth progress shift_travel cumulative_shift commanded_lift
             rim_clearance post_extract_lift""",
    "deg": "yaw predicted_yaw_error yaw_command pivot_travel achieved_turn achieved_turn_vector",
    "N": """tare_force peak_axial peak_lateral peak_pull peak_load axial lateral axial_support
            residual_axial residual_lateral raw_axial filtered_axial lateral_vector peak_raw_resultant lateral_start lateral_end
            probe_lateral_1 probe_lateral_2 probe_lateral_3 probe_lateral_4""",
    "N mm": """tare_moment peak_moment tip_moment_vector moment_start moment_end
               probe_moment_1 probe_moment_2 probe_moment_3 probe_moment_4""",
    "s": "support_time stall_time hold clear_low_load_hold",
    "mm/s": "progress_rate",
    "": "floor_stall seated cap_hit best_direction comply_relaxed",
}
_UNITS = {name: unit for unit, names in _QUANTITIES.items() for name in names.split()}
_UNITS.update({key: "mm" if key.endswith("_mm") else "px" for key in FIT_LIMITS})


def _number(value):
    return (isinstance(value, Real) and not isinstance(value, (bool, np.bool_))
            and math.isfinite(value))


def _signal(key, value):
    if key in ("floor_stall", "seated", "cap_hit", "comply_relaxed"):
        return isinstance(value, (bool, np.bool_))
    size = {"tip_xy": 2, "opening_xy_from_tip": 2, "tip_xyz": 3, "tare_force": 3, "tare_moment": 3,
            "tip_moment_vector": 3, "lateral_vector": 2, "best_direction": 2,
            "achieved_turn_vector": 3, "moment_start": 2, "moment_end": 2,
            "lateral_start": 2, "lateral_end": 2}.get(key)
    if key.startswith("probe_"):
        size = 2 if key.startswith("probe_lateral_") else 3
    if size is not None:
        return (isinstance(value, (np.ndarray, list, tuple)) and np.shape(value) == (size,)
                and all(_number(item) for item in value))
    return _number(value)


def _history_report(step, names):
    report = step.report
    allowed = {}
    if report.name == "observe":
        stage = step.call.arguments.get("stage", "wrist")
        if stage in ("coarse", "wrist", "close"):
            allowed["stage"] = Quantity(stage)
    for key, unit in _UNITS.items():
        item = report.quantities.get(key)
        if item is not None and _signal(key, item.value):
            sigma = item.sigma if _number(item.sigma) else None
            window = item.window_s if _number(item.window_s) else None
            allowed[key] = Quantity(item.value, sigma, unit, window)
    return Report(report.name if report.name in names else "tool", {},
                  termination=report.termination if report.termination in _OUTCOMES else "other",
                  duration_s=report.duration_s if _number(report.duration_s) else 0.,
                  flags=[flag for flag in report.flags if flag in _FLAGS], quantities=allowed,
                  allowed_next=[name for name in report.allowed_next or () if name in names - _L0_TOOLS])


def _history_line(step, names):
    return render_report(_history_report(step, names), limit=600)


def history_payload(history, names):
    compact = []
    for step in history[:-4]:
        report = _history_report(step, names)
        compact.append({"text": render_report(report), "allowed_next": report.allowed_next})
    compact.extend(_history_report(step, names).as_dict(with_trace=False) for step in history[-4:])
    return compact


def rules_digest(schemas):
    """Read the canonical rule rows and project their hard limits, then add tool ranges."""
    path = Path(__file__).with_name("skills") / "hdmi_insert_rules.md"
    source = path.read_text(encoding="utf-8")
    rows = {fields[1].split()[0]: fields[2:4] for line in source.splitlines()
            if line.startswith("| R") and (fields := line.split("|"))[1].split()[0][1:].isdigit()}
    parts = []
    for number in range(1, 14):
        body, limits = (column.strip() for column in rows[f"R{number}"])
        if number == 13:
            body = body.split("No free-air control.", 1)[0].strip()
            simulation = re.search(r"Simulation gate: rotation < [\d.]+°", limits).group()
            hardware = re.search(r"Real-hardware target stays < [\d.]+°", limits).group()
            limits = f"{simulation}. {hardware}."
        parts.append(f"R{number} {body} {limits}")
    forbidden = source.split("Forbidden (", 1)[1].split("\n\n", 1)[0].split("): ", 1)[1]
    # The source's simulator configuration prohibition is included, while simulator measurements
    # and interlock telemetry are excluded from the request.
    parts.append("Forbidden: " + " ".join(forbidden.split()))
    v3 = source.split("V3 retains", 1)[1].split("Nominal handover depth", 1)[0]
    parts.append("V3 retains " + " ".join(v3.split()))
    outliers = source.split("V1 outlier-guard thresholds", 1)[1].split(" With these,", 1)[0]
    parts.append("V1 outlier-guard thresholds " + " ".join(outliers.split()))
    for tool in schemas:
        ranges = []
        for key, spec in tool["parameters"]["properties"].items():
            bound = ("true/false" if spec["type"] == "boolean" else "/".join(spec["enum"]) if "enum" in spec
                     else f'{spec["minimum"]:g}..{spec["maximum"]:g}')
            ranges.append(f"{key}={bound}")
        line = f'{tool["name"]}: ' + ", ".join(ranges)
        if tool["name"] == "ease_down":
            line += ". R8: After a retry lift or retreat stops on tension during insertion, ease down."
        parts.append(line)
    return "\n".join(parts)


def atomic_json(path, value):
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as stream:
        temporary = Path(stream.name)
        try:
            stream.write(json.dumps(value, ensure_ascii=False, allow_nan=False) + "\n")
            stream.close()
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)


def parse_json(text):
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("duplicate JSON key")
            result[key] = value
        return result

    def reject_constant(_value):
        raise ValueError("nonstandard JSON number")

    return json.loads(text, object_pairs_hook=unique, parse_constant=reject_constant)


def read_json(path, limit=65_536):
    with path.open("r", encoding="utf-8") as stream:
        text = stream.read(limit + 1)
    if len(text) > limit:
        raise ValueError("oversize message")
    return parse_json(text)


def decision_prompt(request):
    return (
        "You control the HDMI insertion policy. Use only this request. Do not use tools. "
        "Return exactly one JSON object with name, arguments (object), and reason (at most 200 characters). "
        "Use the supplied tool parameter schemas. To give up, return a stop call with empty arguments. "
        "When starting observation, use observe with stage wrist. "
        "If observe close is available and a wrist pose is accepted, call observe close before align_above. "
        "After a supported seat_check, call unload, then withdraw using the default compliant style. "
        "Success requires supported seat_check and clear withdrawal after unloading. "
        "In a bind, try relieve_in_hole with mode comply first. A large tip moment with small net force can "
        "mean the plug is wedged between two walls. Reduce the push, then follow the measured XY moment about "
        "the tip while unloaded. Other options include waiting or feeding slowly, a small shift toward the free side, "
        "backing out a little and retrying, or extracting gently "
        "along the plug’s own axis. Never exceed 3 N. Prefer the lowest-load action. "
        "Use the current allowed_next list when supplied and respect any rejection. "
        "A tool that fails three times without changing state is blocked until the state changes. "
        "After an identical repeat, choose a different permitted call or stop.\n"
        + json.dumps(request, ensure_ascii=False, separators=(",", ":"))
    )


def validate_call(value, schemas):
    if not isinstance(value, dict):
        raise ValueError("expected a tool call object")
    name = value.get("name")
    if name == "stop":
        if value.keys() - {"name", "arguments", "reason"} or value.get("arguments", {}) != {}:
            raise ValueError("invalid stop")
    elif value.keys() != {"name", "arguments", "reason"}:
        raise ValueError("invalid call fields")
    reason = value.get("reason", "")
    if not isinstance(reason, str) or len(reason) > 200:
        raise ValueError("invalid reason")
    reason.encode("utf-8")
    if name == "stop":
        return {"name": name, "arguments": {}, "reason": reason}
    schema = next((tool["parameters"] for tool in schemas if tool["name"] == name), None)
    arguments = value["arguments"]
    if (schema is None or not isinstance(arguments, dict)
            or arguments.keys() - schema["properties"].keys()
            or not set(schema["required"]) <= arguments.keys()):
        raise ValueError("unknown tool or invalid argument fields")
    for key, item in arguments.items():
        spec = schema["properties"][key]
        if spec["type"] == "boolean":
            valid = type(item) is bool
        elif "enum" in spec:
            valid = isinstance(item, str) and item in spec["enum"]
        else:
            valid = _number(item) and spec["minimum"] <= item <= spec["maximum"]
        if not valid:
            raise ValueError("invalid argument value")
    return value


def usage_tokens(usage):
    """Return (uncached input + output, total), accepting older usage formats."""
    if type(usage) is int and usage >= 0:
        return usage, usage
    if isinstance(usage, dict):
        if "input_tokens" in usage or "output_tokens" in usage or "cached_input_tokens" in usage:
            input_count = usage.get("input_tokens")
            output_count = usage.get("output_tokens")
            cached = usage.get("cached_input_tokens", 0)
            if (all(type(count) is int and count >= 0 for count in (input_count, output_count, cached))
                    and cached <= input_count):
                return input_count - cached + output_count, input_count + output_count
        else:
            total = usage.get("total_tokens")
            if type(total) is int and total >= 0:
                return total, total
    raise ValueError("invalid usage")


class AgentBridge:
    def __init__(self, directory, clock=None, *, mode, timeout_s=TIMEOUT_S, poll_s=.05,
                 max_sim_s=MAX_SIM_S):
        if mode not in ("full", "escalate", "escalate_l1") or not all(
                _number(value) and value > 0 for value in (timeout_s, poll_s, max_sim_s)):
            raise ValueError("invalid agent mode or time budget")
        self.directory = Path(directory)
        self.directory.mkdir(parents=True, exist_ok=True)
        if any(self.directory.glob("req_*.json")) or any(self.directory.glob("resp_*.json")) or (
                self.directory / "DONE").exists():
            raise ValueError("agent episode directory already used")
        (self.directory / ".episode").touch(exist_ok=False)
        self.clock = None
        if clock is not None:
            self.bind_clock(clock)
        self.mode, self.timeout_s, self.poll_s = mode, timeout_s, poll_s
        self.max_sim_s = max_sim_s
        self.schemas = tool_schemas()
        self.rules = rules_digest(self.schemas)
        self.names = {tool["name"] for tool in self.schemas} | _L0_TOOLS
        self.trigger = None
        self.reset_at = None
        self.tokens = self.total_tokens = 0
        self.index = 0
        self.decisions = 0

    def bind_clock(self, clock):
        self.clock, self.start = clock, clock()

    def episode_options(self):
        return dict(max_calls=MAX_CALLS, max_sim_s=self.max_sim_s, stop_on_success=True, stagnation_guard=True,
                    on_escalate=self.escalate if self.mode != "full" else None,
                    escalate_l1=self.mode == "escalate_l1")

    def escalate(self, outcome):
        self.trigger = outcome if outcome in _TRIGGERS else "l0_failure"

    def finish(self, termination):
        done = dict(termination=termination, tokens=self.tokens, uncached_tokens=self.tokens,
                    total_tokens=self.total_tokens, decisions=self.decisions)
        if termination == "agent_unavailable" and self.reset_at is not None:
            done["reset_at"] = self.reset_at
        atomic_json(self.directory / "DONE", done)

    def __call__(self, history):
        previous_index = self.index
        self.decisions += 1
        try:
            return self._choose(history)
        finally:
            if self.index == previous_index:
                self.decisions -= 1

    def _choose(self, history):
        call = self._ask(history)
        rejection = self._rejection(call, history)
        if rejection is None:
            return call
        call = self._ask(history, rejection=rejection)
        if self._rejection(call, history) is not None:
            raise EpisodeStop("agent_loop")
        return call

    def _rejection(self, call, history):
        name = call["name"]
        if history and name in history[-1].blocked_tools:
            return (f"Tool {name} is blocked after three failures without a state change. "
                    "Choose another tool in allowed_next or stop.")
        repeated = self._repeat(call, history)
        if repeated is not None:
            call_json = json.dumps(call, ensure_ascii=False, sort_keys=True)
            return (f"Repeated call rejected: {call_json} previously ended {repeated} "
                    "with no subsequent state change. Choose a different call or stop.")
        return None

    def _repeat(self, call, history):
        if not history or history[-1].state_version is None:
            return None
        name = call["name"]
        properties = next(tool["parameters"]["properties"] for tool in self.schemas if tool["name"] == name)
        defaults = {key: spec["default"] for key, spec in properties.items() if "default" in spec}
        arguments = {**defaults, **call["arguments"]}
        termination = None
        for step in reversed(history):
            if step.state_version != history[-1].state_version:
                break
            if step.call.name == name and {**defaults, **step.call.arguments} == arguments:
                if termination is None:
                    termination = step.report.termination
                elif termination == step.report.termination:
                    return termination
                else:
                    break
        return None

    def _ask(self, history, *, rejection=None):
        if self.total_tokens >= MAX_TOTAL_TOKENS:
            raise EpisodeStop("agent_total_token_limit")
        if self.tokens >= MAX_TOKENS:
            raise EpisodeStop("agent_token_limit")
        if len(history) >= MAX_CALLS:
            raise EpisodeStop("call_limit")
        if self.clock is None or (self.mode != "full" and self.trigger is None):
            raise EpisodeStop("agent_invalid")

        request = dict(tool_schemas=self.schemas, rules_digest=self.rules,
                       history=history_payload(history, self.names),
                       mode=self.mode, triggering_termination=self.trigger,
                       remaining=dict(calls=MAX_CALLS - len(history), tokens=MAX_TOKENS - self.tokens,
                                      total_tokens=MAX_TOTAL_TOKENS - self.total_tokens,
                                      sim_time_s=round(max(0., self.max_sim_s - (self.clock() - self.start)), 6)),
                       timeout_s=self.timeout_s)
        if history:
            request["allowed_next"] = request["history"][-1]["allowed_next"]
        if rejection is not None:
            request["rejection"] = rejection
        self.index += 1
        suffix = f"{self.index:03d}.json"
        start = time.monotonic()
        try:
            atomic_json(self.directory / ("req_" + suffix), request)
            response = self._wait(self.directory / ("resp_" + suffix))
        except EpisodeStop as stop:
            self._decision(request, {"error": str(stop)}, start)
            raise
        except (OSError, ValueError, RecursionError, OverflowError) as exc:
            self._decision(request, {"error": "agent_invalid"}, start)
            raise EpisodeStop("agent_invalid") from exc
        return self._decision(request, response, start)

    def _wait(self, path):
        deadline = time.monotonic() + self.timeout_s
        while (remaining := deadline - time.monotonic()) > 0:
            try:
                return read_json(path)
            except FileNotFoundError:
                time.sleep(min(self.poll_s, remaining))
        raise EpisodeStop("agent_timeout")

    def _decision(self, request, response, start):
        payload = response.copy() if isinstance(response, dict) else {}
        usage = payload.pop("usage", None)
        attempts = payload.pop("attempts", [])
        latency = payload.pop("latency_s", time.monotonic() - start)
        reset_at = payload.pop("reset_at", None)
        status = "valid"
        try:
            if not _number(latency) or latency < 0:
                raise ValueError("invalid latency")
            if payload in ({"error": "agent_timeout"}, {"error": "agent_invalid"}, {"error": "agent_unavailable"}):
                status = payload["error"]
                if status == "agent_unavailable" and isinstance(reset_at, str):
                    self.reset_at = reset_at
            else:
                call = validate_call(payload, self.schemas)
                if call["name"] == "stop":
                    status = "agent_stop"
        except (ValueError, UnicodeError, RecursionError, OverflowError):
            status = "agent_invalid"
        estimated = False
        uncached = total = 0
        if not isinstance(attempts, list) or len(attempts) > 2 or any(
                not isinstance(attempt, dict) for attempt in attempts):
            attempts = []
            status = "agent_invalid"
        for attempt_usage in ([attempt.get("usage") for attempt in attempts] or [usage]):
            counted = None
            if attempt_usage is not None:
                try:
                    counted = usage_tokens(attempt_usage)
                except ValueError:
                    status = "agent_invalid"
            if counted is None:
                estimated = True
                reply = json.dumps(payload, ensure_ascii=False)
                estimate = math.ceil((len(decision_prompt(request)) + len(reply)) / 4)
                counted = estimate, estimate
            uncached += counted[0]
            total += counted[1]
        self.tokens += uncached
        self.total_tokens += total
        with (self.directory / "decisions.jsonl").open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(dict(decision=self.decisions, request=self.index,
                                         tokens=uncached, uncached_tokens=uncached,
                                         total_tokens=total, episode_uncached_tokens=self.tokens,
                                         episode_total_tokens=self.total_tokens, estimated=estimated,
                                         response_status=status, attempts=attempts,
                                         latency_s=latency if _number(latency) and latency >= 0 else
                                         time.monotonic() - start)) + "\n")
        if status == "agent_unavailable":
            raise EpisodeStop(status)
        if self.total_tokens > MAX_TOTAL_TOKENS:
            raise EpisodeStop("agent_total_token_limit")
        if self.tokens > MAX_TOKENS:
            raise EpisodeStop("agent_token_limit")
        if status != "valid":
            raise EpisodeStop(status)
        return {"name": call["name"], "arguments": call["arguments"]}
