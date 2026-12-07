import pytest

from test_repair import SUBTASKS, api, make_tools  # noqa: F401
from openarm_agent.llm.agent_runner import run_cell
from openarm_agent.recovery.r3_fixes import LiftIncomplete, ReachBlocked
from openarm_agent.recovery.repair import RepairTools, ToolView
from openarm_agent.runtime.errors import Blocked, BudgetExceeded, NotExecuted, PerceptionFailed


def test_typed_error_preserves_legacy_message(api):
    tools = make_tools(api)
    with pytest.raises(NotExecuted, match="^not holding the mug: vla_pick first$") as caught:
        tools.to_place_approach()
    assert isinstance(caught.value, RuntimeError)
    output = run_cell("api.to_place_approach()", {"api": ToolView(tools)})
    assert output.startswith("Traceback") and output.endswith("RuntimeError: not holding the mug: vla_pick first\n")
    output = run_cell("api.to_place_approach()", {"api": ToolView(tools)}, result_format="summary")
    assert output == "NotExecuted: not holding the mug: vla_pick first\n"
    tools.used.extend(["vla_pick", "vla_pick"])
    with pytest.raises(BudgetExceeded, match="^vla_pick already used 2 times in this repair:"):
        tools._count("vla_pick")


def test_error_metadata():
    exc = ReachBlocked("blocked", result={"reached": False}, alternative="retreat", failure="reach")
    assert isinstance(exc, NotExecuted) and isinstance(exc, RuntimeError)
    assert str(exc) == "blocked"
    assert exc.result == {"reached": False} and exc.failure == "reach"
    assert run_cell("raise exc", {"exc": exc}, result_format="summary") == "NotExecuted: blocked\nalternative: retreat\n"
    assert isinstance(LiftIncomplete("lift short"), Blocked)


def test_missing_reset_pose_preserves_value_error(api):
    with pytest.raises(PerceptionFailed, match="^deploy_verifiers requires perceived reset mug and mat poses$") as caught:
        RepairTools(api, SUBTASKS, None, None, 50, None, deploy_verifiers=True)
    assert isinstance(caught.value, ValueError)


def test_opt_in_raise_on_failure(tmp_path):
    import test_robo_api as T

    log = T.run_log.RunLog(tmp_path / "run", meta={})
    api = T.robo_api.RoboAPI(T.FakeBackend(z_floor=0.70), log, raise_on_failure=True)
    try:
        with pytest.raises(Blocked) as caught:
            api.move_hand("left", {"pos": [0.4, 0.2, 0.60], "quat": [1, 0, 0, 0]})
        assert caught.value.result["reached"] is False
    finally:
        log.close()
