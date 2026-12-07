"""F4 truth audit: the vision_entry (F-route) decision path must not read simulator truth.

(a) ``LabBackend(truth_free=True)`` refuses the ``task.hole_pose`` fallback (runtime).
(b) Static AST scans of the decision-path code. A new truth read fails here until it is classified and,
    if it is scoring/logging only, added to an allowlist below with a reason.
"""
import ast
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from hdmi_gates.fh_lab_backend import LabBackend, TruthFallbackError

GATES = Path(__file__).resolve().parents[1] / "hdmi_gates"

# Simulator-truth handles: plug/socket bodies and poses, privileged contact gradients, in-hand truth,
# the recorder truth hooks and the hdmi_lab truth closures.
TRUTH_ATTRS = {
    "prism", "slot", "hole_pose", "vertices", "contact_gradient", "get_contact_wrench", "get_inhand_pose",
    "inhand_after_grasp", "inhand_nominal", "inhand_rotvec_deg", "inhand_offset_mm", "_skill_truth",
    "_fh_observe_step", "external_load_n", "external_plug_load",
}
TRUTH_NAMES = {
    "truth_verdict", "truth_record", "inhand_pose", "external_plug_load", "external_load_n", "rim_pose",
    "socket_normal", "vision_tick_snapshot", "slot_opening_points",
}
# Pure controller modules talk to the plant only through the backend protocol: no simulator handles at all.
SIM_HANDLES = {"task", "uipc_sim", "_tactile_manager", "_camera_manager", "_robot_manager", "vision_hand_world",
               "get_pose"}


NOT_TRUTH = {"truth_free"}  # the strict-mode flag itself


def _is_truth(identifier, extra=frozenset()):
    if identifier in NOT_TRUTH:
        return False
    return identifier in TRUTH_ATTRS or identifier in TRUTH_NAMES or identifier in extra or identifier.startswith("truth")


def truth_refs(node, extra=frozenset(), scope=()):
    """{(qualified enclosing scope, identifier)} for every truth-like Attribute/Name under ``node``."""
    found = set()
    for child in ast.iter_child_nodes(node):
        inner = scope + (child.name,) if isinstance(child, (ast.FunctionDef, ast.ClassDef)) else scope
        if isinstance(child, ast.Attribute) and _is_truth(child.attr, extra):
            found.add((".".join(inner), child.attr))
        elif isinstance(child, ast.Name) and _is_truth(child.id, extra):
            found.add((".".join(inner), child.id))
        found |= truth_refs(child, extra, inner)
    return found


def parse(name):
    return ast.parse((GATES / name).read_text(), filename=name)


def find(tree, kind, name):
    return next(node for node in ast.walk(tree) if isinstance(node, kind) and node.name == name)


# ---------------------------------------------------------------- (a) strict mode, runtime
class TruthTask:
    """Fake task whose only truth handle records every read."""

    def __init__(self):
        self.truth_reads = 0
        self.step_count, self.phase, self.plan_success = 0, "", True

    @property
    def hole_pose(self):
        self.truth_reads += 1
        return SimpleNamespace(p=np.r_[.5, .0, .1], R=np.eye(3))

    def _update_render(self):
        pass

    def _step(self, is_save):
        self.step_count += 1


def bare_backend(task, *, truth_free, frame_pose):
    backend = LabBackend.__new__(LabBackend)
    if truth_free:
        backend.truth_free = True
    backend.task, backend.frame_pose = task, frame_pose
    backend.pb, backend.Rb, backend.p, backend.R = np.zeros(3), np.eye(3), np.r_[.5, .01, .2], np.eye(3)
    backend.tip_in_ee, backend.H = np.r_[0., 0., -.09], np.eye(3)
    backend.start_xy, backend.top = np.zeros(2), .1
    return backend


def test_strict_tip_estimate_refuses_hole_truth():
    task = TruthTask()
    with pytest.raises(TruthFallbackError, match="task.hole_pose"):
        bare_backend(task, truth_free=True, frame_pose=None).tip_est_mm()
    assert task.truth_reads == 0


def test_strict_tip_estimate_uses_vision_frame():
    task = TruthTask()
    frame = SimpleNamespace(p=np.r_[.5, 0., .1], R=np.eye(3))
    tip = bare_backend(task, truth_free=True, frame_pose=frame).tip_est_mm()
    np.testing.assert_allclose(tip, [0., 10., 10.])
    assert task.truth_reads == 0


def test_default_f1_fallback_unchanged():
    # F1 peck routes (truth_free default False) keep the hole_pose fallback.
    task = TruthTask()
    backend = bare_backend(task, truth_free=False, frame_pose=None)
    assert LabBackend.truth_free is False and backend.truth_free is False
    np.testing.assert_allclose(backend.tip_est_mm(), [0., 10., 10.])
    assert task.truth_reads == 1


def test_strict_constructor_without_frame_refuses_before_any_truth_read():
    task = TruthTask()
    with pytest.raises(TruthFallbackError, match="frame_pose"):
        LabBackend(task=task, robot=None, dt=1 / 120, top=.1, normal=np.r_[0., 0., 1.], cap_n=3.,
                   commanded_ee_pose=None, jacobian=None, tip=None, force=None, from_command=False,
                   seated=lambda: False, truth_free=True)
    assert task.truth_reads == 0


def test_strict_constructor_with_vision_frame_reads_no_truth(monkeypatch):
    torch = pytest.importorskip("torch")
    import sys
    # The constructor only stores the module (used by IK / remaining_motion, not exercised here).
    monkeypatch.setitem(sys.modules, "transforms3d", sys.modules.get("transforms3d", SimpleNamespace()))
    task = TruthTask()
    robot = SimpleNamespace(root_pose=SimpleNamespace(R=np.eye(3), p=np.zeros(3)), _arm_ids=slice(None),
                            robot=SimpleNamespace(data=SimpleNamespace(joint_pos=torch.zeros(1, 7))),
                            set_arm=lambda *_, **__: None)
    monkeypatch.setattr(LabBackend, "_sensed_raw", lambda self: (np.zeros(3), np.zeros(3)))
    frame = SimpleNamespace(p=np.r_[.5, 0., .1], R=np.eye(3))
    backend = LabBackend(task=task, robot=robot, dt=1 / 120, top=.1, normal=np.r_[0., 0., 1.], cap_n=3.,
                         commanded_ee_pose=lambda q: SimpleNamespace(p=np.r_[.5, 0., .2], R=np.eye(3)),
                         jacobian=None, tip=lambda: (np.r_[.5, 0., .11], None), force=None, from_command=False,
                         seated=lambda: False, frame_pose=frame, truth_free=True)
    assert backend.truth_free and task.truth_reads == 0
    np.testing.assert_allclose(backend.tip_est_mm(), [0., 0., 10.], atol=1e-9)
    assert task.truth_reads == 0


# ---------------------------------------------------------------- (b) static scans
@pytest.mark.parametrize("module", ["vision_entry_skill.py", "fh_vprims.py",
                                    "fh_l0_sequence.py", "fh_l1_sequence.py", "fh_in_hole_relief.py", "fh_agent_runner.py"])
def test_controller_modules_read_no_truth(module):
    # These modules see the plant only through the backend protocol; there is no allowlist.
    assert truth_refs(parse(module), SIM_HANDLES) == set()


def test_on_seat_result_is_discarded():
    # on_seat feeds the hdmi_lab truth verdict (scoring); the skill must not consume its return value.
    tree = parse("vision_entry_skill.py")
    calls = [node for node in ast.walk(tree) if isinstance(node, ast.Call)
             and ast.unparse(node.func) == "self.on_seat"]
    statements = [node.value for node in ast.walk(tree) if isinstance(node, ast.Expr)]
    assert calls and all(any(call is value for value in statements) for call in calls)


# LabBackend / VisionEntryGuard: every truth handle, with its classification.
BACKEND_ALLOWLIST = {
    # F1-only fallback hole frame. truth_free=True raises before this line (test above).
    ("LabBackend.__init__", "hole_pose"),
    # F1-only fallback tip estimate. truth_free=True raises before this line (test above).
    ("LabBackend.tip_est_mm", "hole_pose"),
    # Simulator-only external plug contact interlock (hdmi_lab external_plug_load, privileged UIPC gradients).
    # Abort-only: > 2 N in a free-air phase raises VisionSafetyStop -> outcome "external_contact" (a failure);
    # it can never produce or steer a success. A real cell has no such signal; see the F4 audit report.
    ("VisionEntryGuard.__init__", "external_load_n"),
    ("VisionEntryGuard.check_external", "external_load_n"),
}
# Plant access the backend may use: commands, clock, render/step and the pad sensors.
BACKEND_TASK_ATTRS = {"_update_render", "_q_cmd", "step_count", "phase", "_step", "plan_success",
                      "_tactile_manager", "hole_pose"}


def test_lab_backend_truth_reads_are_allowlisted():
    tree = parse("fh_lab_backend.py")
    found = set()
    for cls in ("LabBackend", "VisionEntryGuard"):
        found |= truth_refs(find(tree, ast.ClassDef, cls), scope=(cls,))
    assert found == BACKEND_ALLOWLIST


def test_lab_backend_task_access_is_plant_io_only():
    cls = find(parse("fh_lab_backend.py"), ast.ClassDef, "LabBackend")
    used = {node.attr for node in ast.walk(cls) if isinstance(node, ast.Attribute)
            and ast.unparse(node.value) in ("task", "self.task")}
    assert used <= BACKEND_TASK_ATTRS, used - BACKEND_TASK_ATTRS
    sensor_calls = {node.attr for node in ast.walk(cls) if isinstance(node, ast.Attribute)
                    and isinstance(node.value, ast.Name) and node.value.id == "sensor"}
    assert sensor_calls == {"get_attachment_wrench", "get_attach_pose"}


# hdmi_lab.run_vision_entry: every truth reference, by enclosing closure. None is on the decision path.
HDMI_ALLOWLIST = {
    # --- top level of run_vision_entry (setup, scoring, logging) ---
    ("run_vision_entry", "vision_tick_snapshot"),  # --fh-diag-log per-tick diagnostics only
    ("run_vision_entry", "prism"),            # plug body id for the external-contact interlock; final truth depth
    ("run_vision_entry", "vertices"),         # final truth_min_tip_depth_mm (scoring)
    ("run_vision_entry", "slot_opening_points"),  # rim_pose for diagnostics / replay / scoring
    ("run_vision_entry", "slot"),             # rim_pose (truth socket) for diagnostics / replay / scoring
    ("run_vision_entry", "rim_pose"),
    ("run_vision_entry", "socket_normal"),    # replay-mode lift + final truth depth
    ("run_vision_entry", "external_plug_load"),  # VisionEntryGuard interlock (abort-only) + final truth_force_N
    ("run_vision_entry", "truth_record"),     # baseline/final in-hand truth -> residual metrics, recorder rows
    ("run_vision_entry", "truth_verdict"),    # final truth_seated / truth_depth_mm (scoring)
    ("run_vision_entry", "_skill_truth"),     # recorder truth columns (logging)
    ("run_vision_entry", "_fh_observe_step"), # rotation trace (logging)
    # --- closures ---
    ("run_vision_entry.external_plug_load", "contact_gradient"),  # privileged UIPC contact gradients
    ("run_vision_entry.diagnostic_reference", "socket_normal"),  # mainline-compatible travel aliases in diagnostic.npz
    ("run_vision_entry.save_diagnostics", "rim_pose"),             # diagnostic.npz metadata
    ("run_vision_entry.inhand_pose", "prism"),                     # truth in-hand pose (logging)
    ("run_vision_entry.sample", "prism"),                          # replay-mode clearance check
    ("run_vision_entry.sample", "vertices"),
    ("run_vision_entry.sample", "rim_pose"),
    ("run_vision_entry.sample", "socket_normal"),
    ("run_vision_entry.sample", "external_plug_load"),
    ("run_vision_entry.sample", "inhand_pose"),
    ("run_vision_entry.on_seat", "truth_verdict"),                 # scoring snapshot at the skill's own seat call
    ("run_vision_entry.truth_record", "inhand_pose"),
    ("run_vision_entry.sample_rotation", "inhand_pose"),
    ("run_vision_entry.truth_verdict", "slot"),
    ("run_vision_entry.truth_verdict", "vertices"),
    ("run_vision_entry.truth_verdict", "rim_pose"),
    ("run_vision_entry.truth_verdict", "prism"),
}
# Closures that drive the vision_entry decision path: they must stay truth-free.
DECISION_CLOSURES = {"images", "capture", "install", "prepare", "to_observation", "nominal_tip", "fk", "fk_pose",
                     "jacobian", "record_motion", "record_rezero", "add_command", "hand_command", "log_call"}


def test_vision_entry_glue_truth_reads_are_allowlisted():
    fn = find(parse("hdmi_lab.py"), ast.FunctionDef, "run_vision_entry")
    found = truth_refs(fn, scope=("run_vision_entry",))
    assert found == HDMI_ALLOWLIST
    closures = {scope.split(".")[1] for scope, _ in found if "." in scope}
    assert not closures & DECISION_CLOSURES


def test_vision_entry_backend_is_truth_free():
    fn = find(parse("hdmi_lab.py"), ast.FunctionDef, "run_vision_entry")
    calls = [node for node in ast.walk(fn) if isinstance(node, ast.Call)
             and ast.unparse(node.func) == "FLB.LabBackend"]
    assert len(calls) == 1
    kwargs = {keyword.arg: keyword.value for keyword in calls[0].keywords}
    assert ast.unparse(kwargs["truth_free"]) == "True"
    seated = kwargs["seated"]  # must be the constant ``lambda: False``: the seat is decided by VisionEntrySkill
    assert (isinstance(seated, ast.Lambda) and not seated.args.args
            and isinstance(seated.body, ast.Constant) and seated.body.value is False)
    assert ast.unparse(kwargs["frame_pose"]) == "coarse_pose"  # head RGB-D fit_opening
    assert ast.unparse(kwargs["tip"]) == "nominal_tip"         # CAD grasp + measured hand pose


def test_l1_route_uses_truth_free_vision_backend_without_agent():
    tree = parse("hdmi_lab.py")
    entry = find(tree, ast.FunctionDef, "run_vision_entry")
    route = next(node for node in ast.walk(entry) if isinstance(node, ast.If)
                 and ast.unparse(node.test) == "args.fh_agent in ('l0', 'l1')")
    selection = next(node for node in route.body if isinstance(node, ast.Assign)
                     and ast.unparse(node.targets[0]) == "sequence_type")
    assert ast.unparse(selection.value) == "L1Sequence if args.fh_agent == 'l1' else L0Sequence"
    sequence = next(node.value for node in route.body if isinstance(node, ast.Assign)
                    and ast.unparse(node.targets[0]) == "sequence")
    assert ast.unparse(sequence.args[0]) == "backend"
    main = find(tree, ast.FunctionDef, "main")
    agent_routes = [ast.unparse(node.test) for node in ast.walk(main) if isinstance(node, ast.If)
                    and any(isinstance(child, ast.Call) and ast.unparse(child.func) == "run_agent_vision_entry"
                            for statement in node.body for child in ast.walk(statement))]
    assert "args.fh_agent in ('full', 'escalate', 'escalate_l1')" in agent_routes
    agent = find(tree, ast.FunctionDef, "run_agent_vision_entry")
    bridge = next(node for node in ast.walk(agent) if isinstance(node, ast.Call)
                  and ast.unparse(node.func) == "AgentBridge")
    assert any(keyword.arg == "mode" and ast.unparse(keyword.value) == "args.fh_agent"
               for keyword in bridge.keywords)


def test_tip_pivot_is_registered_from_vision():
    fn = find(parse("hdmi_lab.py"), ast.FunctionDef, "run_vision_entry")
    install = find(fn, ast.FunctionDef, "install")
    assigns = {ast.unparse(node.targets[0]): ast.unparse(node.value) for node in ast.walk(install)
               if isinstance(node, ast.Assign)}
    assert "latest.plug_tip" in assigns["backend.tip_in_ee"]
    assert "latest.opening" in assigns["backend.frame_pose"]

    assert "latest.plug_tip" in assigns["backend.plug_axis_in_ee"]
