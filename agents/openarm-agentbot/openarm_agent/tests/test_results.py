import json

import test_robo_api as T

from openarm_agent.llm.agent_runner import run_cell
from openarm_agent.runtime.results import CATALOG, CallResult, api_call, print_summary


def test_dict_repr_json_and_summary():
    plain = {"reached": False, "pos_err_m": 0.023, "rot_err_deg": 8.0}
    result = CallResult(plain, call="move_hand", ok=False, warnings=["first", "second"])
    assert repr(result) == str(result) == str(plain)
    assert json.dumps(result) == json.dumps(plain)
    assert T.run_log.to_jsonable(result) == plain
    assert result.summary() == "WARN first; second | move_hand reached=False pos_err_m=0.023 rot_err_deg=8"
    import numpy as np
    arr = CallResult({"eef_pos": np.array([0.1123456, -0.0834, 0.8612]), "steps": 75}, call="move_hand")
    assert arr.summary() == "move_hand eef_pos=[0.1123, -0.0834, 0.8612] steps=75"
    assert run_cell("print(result)", {"result": result}) == f"{plain}\n"
    assert run_cell("print(result)", {"result": result, "print": print_summary},
                    result_format="summary") == result.summary() + "\n"


def test_decorator_catalog_and_warning_rules():
    class Tools:
        @api_call("motion", "steps")
        def move_hand(self, side="left") -> dict:
            """Move the hand."""
            return dict(reached=False, pos_err_m=0.023, rot_err_deg=8.0)

        @api_call("perception", "free")
        def obj_pose(self):
            return {"source": "ground_truth"}

        @api_call("policy", "steps")
        def vla_act(self):
            return {"stopped": "max_steps"}

    try:
        assert Tools().move_hand().warnings == ["not reached: 23 mm / 8.0° (tol 10 mm / 5°)"]
        assert Tools().obj_pose().warnings == ["ground truth pose (not deployable)"]
        assert Tools().vla_act().warnings == ["VLA stopped: max_steps"]
        spec = CATALOG["Tools", "move_hand"]
        assert (spec.kind, spec.cost, spec.description) == ("motion", "steps", "Move the hand.")
        assert "side" in str(spec.signature)
    finally:
        for name in ("move_hand", "obj_pose", "vla_act"):
            del CATALOG["Tools", name]
