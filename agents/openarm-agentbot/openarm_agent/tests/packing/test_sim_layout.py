"""The two Isaac Lab code layouts (runtime/sim_layout.py): same skills, same pads, right switches. CPU only."""
import json
import sys
import types

import numpy as np
import pytest

from openarm_agent import GR00T_SCRIPT_ROOT
from openarm_agent.runtime import multiworld, sim_layout
from openarm_agent.runtime.task_spec import PACKING_SCENE_0 as SPEC
from openarm_agent.workspace import ws_path

asus_only = pytest.mark.skipif(sim_layout.layout() != "asus", reason="Isaac Lab checkout without asus_isaac")


def _asus(monkeypatch):
    monkeypatch.syspath_prepend(str(ws_path("isaaclab") / "asus_isaac/src"))


def test_layout_follows_the_checkout(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENARM_ISAACLAB_ROOT", str(tmp_path))
    (tmp_path / "source/isaaclab/isaaclab").mkdir(parents=True)
    (tmp_path / "source/isaaclab/isaaclab/__init__.py").touch()
    (tmp_path / "source/isaaclab_physx/isaaclab_physx").mkdir(parents=True)  # what a renamed package leaves behind
    assert sim_layout.layout() == "legacy"
    assert sim_layout.source_paths() == [str(tmp_path / "source/isaaclab")]
    (tmp_path / "asus_isaac/src/asus_lab").mkdir(parents=True)
    assert sim_layout.layout() == "asus"
    monkeypatch.setattr(sys, "path", ["/x", str(tmp_path / "source/isaaclab")])
    monkeypatch.setenv("PYTHONPATH", "/agent")
    sim_layout.prepare_paths()
    assert sys.path == [str(tmp_path / "asus_isaac/src"), str(tmp_path / "source/isaaclab"), "/x"]
    assert sim_layout.os.environ["PYTHONPATH"].endswith(":/agent")


def test_event_terms_are_swapped_inside_the_random_stream_wrapper():
    """asus_lab wraps every event term; replacing .func there would drop the wrapper and leave the original running."""
    def randomize_visual_color(): ...
    def randomize_lights(): ...
    def new(): ...
    wrap = object()
    ns = types.SimpleNamespace
    events = ns(filter_finger_pads=ns(func=wrap, inner=print, mode="prestartup", params={"prim_names": ["A"]}),
                color=ns(func=wrap, inner=randomize_visual_color), light=ns(func=wrap, inner=randomize_lights),
                plain=ns(func=randomize_lights))
    out = multiworld.replicated_cfg(ns(events=events, scene=ns()), 4, visual_color=new, light=new)
    assert out["replicated_visual_color"] == ["color", "light", "plain"] and events.filter_finger_pads is None
    assert (events.color.func, events.color.inner, events.light.inner, events.plain.func) == (wrap, new, new, new)


def test_library_is_found_in_both_layouts():
    assert (GR00T_SCRIPT_ROOT / "utils/trajectory_player.py").is_file()


@asus_only
def test_frozen_skill_library_equals_asus_lab(monkeypatch):
    """The admitted skills are built on gr00t_script 7026190e; asus_lab moved those numbers, it must not have changed them."""
    _asus(monkeypatch)
    from asus_lab.data_collection.constants import openarm_linkerhand_o6 as robot
    from asus_lab.data_collection.constants import skills as new
    from utils import constants as old

    flows, new_flows = old.TASK_FLOWS[SPEC.env_id], new.TASK_FLOWS["PackingScene0"]
    assert {int(k): (v["description"], list(v["flow"])) for k, v in flows.items()} == {
        k: (v["description"], list(v["flow"])) for k, v in new_flows.items()}
    plain = lambda v: json.loads(json.dumps(v, default=lambda a: np.asarray(a).tolist()))  # noqa: E731
    for name in {s for f in new_flows.values() for s in f["flow"]} - {"home"}:
        a, b = old.SKILLS[name]["right"], new.SKILLS[name]["right"]
        for key in ("object", "action", "target", "approach", "leave", "pre_target"):
            assert plain(a.get(key)) == plain(b.get(key)), (name, key)
        gestures = {str(k.value if hasattr(k, "value") else k).lower(): v for k, v in robot.OBJECT_GESTURES[b["held"]].items()}
        for key in ("grasp", "release"):
            assert plain(old.FINGER_PATTERNS[a[key]]) == plain(robot.FINGER_PATTERNS[gestures[key]]), (name, key)
    home, new_home = old.TASK_HOME_POSES[SPEC.env_id], robot.TASK_HOME_POSES["PackingScene0"]
    for key in ("left_eef_pos", "left_eef_quat", "right_eef_pos", "right_eef_quat"):
        np.testing.assert_array_equal(home[key], new_home[key])


@asus_only
def test_env_ids_and_terms_exist_in_asus_lab():
    root = ws_path("isaaclab") / "asus_isaac"
    assert (root / f"tests/snapshots/{SPEC.asus_env_id}.json").is_file()
    for path in (SPEC.asus_task_done, SPEC.asus_target):
        module, func = path.split(":")
        assert f"def {func}(" in (root / "src" / (module.replace(".", "/") + ".py")).read_text()
    snap = json.loads((root / f"tests/snapshots/{SPEC.asus_env_id}.json").read_text())["default"]
    assert set(SPEC.objects.values()) <= set(snap["observations"]["scene_obs"])


@asus_only
def test_action_layout_equals_asus_lab(monkeypatch):
    """What the runtime sends to env.step: wrist frame offset and hand joint order."""
    _asus(monkeypatch)
    from asus_lab.robots.specs.openarm_linkerhand_o6 import SPEC as robot

    from openarm_agent.runtime.action_coord import EEF_OFFSETS

    assert not robot.grasp_in_ee
    assert {side: rot for side, (pos, rot) in robot.ik_link_in_grasp.items() if not any(pos)} == EEF_OFFSETS["xyzw"]
    fingers = ["index_mcp_pitch", "middle_mcp_pitch", "pinky_mcp_pitch", "ring_mcp_pitch", "thumb_cmc_pitch", "thumb_cmc_yaw"]
    assert robot.part_joints("hand") == [f"{side}_{f}" for side in "LR" for f in fingers]
