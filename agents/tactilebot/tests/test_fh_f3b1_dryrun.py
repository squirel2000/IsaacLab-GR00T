import pytest

from hdmi_gates.fh_agent_runner import EpisodeStop, ToolCall
from hdmi_gates.fh_f3b1_dryrun import FAULTS, run_fixture


@pytest.mark.parametrize("mode", ["full", "escalate"])
@pytest.mark.parametrize("fault", list(dict.fromkeys(FAULTS)))
def test_cpu_fault_recovery(mode, fault, tmp_path):
    persistent = fault.startswith("persistent_")

    def policy(history):
        if not history:
            return ToolCall("observe", {})
        last = history[-1].report
        name, outcome = last.name, last.termination
        if name == "_retry_lift" and fault == "entry_jam":
            return ToolCall("unload", {})
        if name == "observe":
            return ToolCall("align_above" if outcome == "accepted" else "observe", {})
        if name == "align_above":
            return ToolCall("descend_entry", {})
        if name == "descend_entry":
            if outcome in ("r6", "free_descent"):
                return ToolCall("insert", {})
            if fault == "entry_jam" and outcome == "jam":
                return ToolCall("unload", {})
            if persistent and sum(step.call.name == "descend_entry" for step in history) > 1:
                raise EpisodeStop("agent_stop")
            return ToolCall("retreat", {"height_mm": 2.5})
        if name == "retreat":
            if persistent and sum(step.call.name == "descend_entry" for step in history) > 1:
                raise EpisodeStop("agent_stop")
            assert outcome == "clear", last
            return ToolCall("observe", {})
        if name == "insert":
            if outcome == "floor_evidence" or fault == "seat_unconfirmed":
                return ToolCall("seat_check", {})
            assert fault == "in_hole_jam" and outcome == "jam", last
            return ToolCall("unload", {})
        if name == "seat_check":
            return ToolCall("unload" if outcome == "supported" else "insert", {})
        if name == "unload":
            assert outcome == "unloaded", last
            if not any(step.report.termination == "supported" for step in history):
                if fault == "entry_jam":
                    return ToolCall("retreat", {"height_mm": 2.5})
                if fault == "in_hole_jam":
                    return ToolCall("insert", {})
            return ToolCall("withdraw", {})
        if name == "withdraw":
            assert outcome in ("extraction", "stalled"), last
            if persistent and any(step.call.name == "ease_down" for step in history):
                raise EpisodeStop("agent_stop")
            return ToolCall("ease_down", {"depth_mm": .15})
        if name == "ease_down":
            assert outcome == "eased", last
            return ToolCall("unload", {})
        pytest.fail(f"Unhandled report: {last}")

    result, success, plant = run_fixture(
        fault, policy, tmp_path / "calls.jsonl", max_calls=40, max_sim_s=90.,
        stop_on_success=True, on_escalate=(lambda _: None) if mode == "escalate" else None,
    )
    reports = [(step.call.name, step.report.termination) for step in result.history]
    assert all(outcome not in ("cap", "grasp_guard", "invalid_state") for _, outcome in reports), reports
    assert result.termination == ("agent_stop" if persistent else "seated"), reports
    assert success is (not persistent)
    if fault not in {"nominal", "wrist_reject"}:
        assert plant.tripped is True
        assert plant.recovered is (not persistent)
    if fault == "entry_jam":
        assert ("descend_entry", "jam") in reports
    if fault == "seat_unconfirmed":
        assert [outcome for name, outcome in reports if name == "seat_check"] == ["unconfirmed", "supported"]
    if fault.endswith("withdraw_cap"):
        assert [name for name, _ in reports][-4:] == ["withdraw", "ease_down", "unload", "withdraw"]
