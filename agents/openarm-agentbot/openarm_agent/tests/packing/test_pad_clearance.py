"""Finger-pad side clearance (verify/pad_clearance.py, SATA S2/S3)."""
import numpy as np
import pytest

from openarm_agent.verify import pad_clearance as PC


def test_pad_boxes_match_the_env_cfg():
    """PADS copies the env's FINGER_PADS (link, size, offset)."""
    import re

    from openarm_agent.runtime.sim_layout import layout, packing_scene_dir
    from openarm_agent.workspace import ws_path

    asus = layout() == "asus"  # there the pads belong to the hand: finger -> (link expression, size, ((offset), (quat)))
    path = (ws_path("isaaclab") / "asus_isaac/src/asus_lab/robots/hands/linkerhand_o6/__init__.py" if asus
            else packing_scene_dir() / "packing_scene_0_env_cfg.py")
    block = path.read_text().split("FINGER_PADS = {")[1].split("\n}")[0]
    for pad, (link, size, off) in PC.PADS.items():
        row = next(line for line in block.splitlines() if (f'"{pad}": ' if asus else f'"finger_pad_{pad}"') in line)
        numbers = [float(x) for x in re.findall(r"(?<![\w.])-?\d+\.\d+", row)]
        assert (*size, *off) == tuple(numbers[:6]), pad
        if asus:
            assert numbers[6:] == [0.0, 0.0, 0.0, 1.0] and link == f"R_{pad}_distal"
        else:
            assert f'"{link}"' in row


def test_descent_window_ends_when_the_pinch_starts_closing():
    pick = "right_sata_cable_tripod"
    wps = [{"right_eef": np.r_[0.0, 0.0, 0.2, 0, 0, 0, 1]}, {"right_eef": np.r_[0.0, 0.0, 0.1, 0, 0, 0, 1]}]
    labels = [{"step": pick, "index": 0}, {"step": pick, "index": 2}]
    acts = np.zeros((40, 26))
    acts[:10, 9] = 0.2
    acts[10:20, 9] = np.linspace(0.19, 0.1, 10)
    acts[20:, 9] = 0.1
    acts[30:, 20] = 0.5  # the pinch closes from step 30
    a, b = PC.descent_window(acts, wps, labels, pick)
    assert (a, b) == (9, 30)


def test_gate_only_for_listed_pouches_and_threshold_from_s1():
    assert PC.PAD_CLEAR_MIN_MM == {"sata_cable": 3.0}
    from openarm_agent.verify.packing_reach import is_feasible

    p = {"pick_mm": 0.0, "pick_deg": 0.0, "place_mm": 0.0, "j1_margin_rad": 0.5}
    assert is_feasible(p)
    assert not is_feasible({**p, "pad_clear_mm": 0.8, "pad_clear_min_mm": 3.0})
    assert is_feasible({**p, "pad_clear_mm": 4.8, "pad_clear_min_mm": 3.0})


# --- fingertips beside the tray wall (Isaac Lab 3.1 slips) ------------------------------------------------------------

FLAT = [0.30, -0.02, 0.5974, 0.0, 0.0, 0.0, 1.0]  # tray pose, xyzw


def test_tray_size_matches_the_env_cfg():
    import re

    from openarm_agent.runtime.sim_layout import packing_scene_dir

    text = (packing_scene_dir() / "packing_scene_0_env_cfg.py").read_text()
    for name, value in (("PLATE_SIZE", PC.TRAY_SIZE), ("PLATE_WALL", PC.TRAY_WALL), ("PLATE_HEIGHT", PC.TRAY_HEIGHT)):
        found = re.search(rf"^{name}\s*=\s*([\d.]+)", text, re.M)
        assert found, f"packing_scene_0_env_cfg.py: {name} not found"
        assert float(found.group(1)) == value, name


def test_wall_gap_inside_on_and_outside_the_wall():
    centre, half = np.array(FLAT[:3]), PC.TRAY_SIZE / 2
    at = lambda x, y=0.0: PC.wall_gap(centre + np.array([[x, y, 0.01]]), FLAT)
    assert at(0.0) == pytest.approx(half - PC.TRAY_WALL)
    assert at(half - PC.TRAY_WALL / 2) == 0.0
    assert at(half + 0.004) == pytest.approx(0.004)
    assert at(half + 0.003, half + 0.004) == pytest.approx(0.005)  # beside a corner
    assert PC.wall_gap(np.empty((0, 3)), FLAT) == np.inf
    s = np.sin(np.pi / 8)
    turned = [*FLAT[:3], 0.0, 0.0, s, np.cos(np.pi / 8)]  # 45 deg: the wall is half a diagonal away
    assert PC.wall_gap(centre + np.array([[half * np.sqrt(2) + 0.005, 0.0, 0.01]]), turned) == pytest.approx(0.005)


def test_fingertip_meshes_reach_below_the_pads():
    from openarm_agent.verify.ik_replay import POSTURE

    fk, q = PC.hand_fk(), np.asarray(POSTURE, float)
    hand = np.zeros(6)
    tips = fk.tip_points(q, hand, 9.0)
    assert set(PC.tip_meshes()) == set(PC.TIP_FINGERS) and len(tips) > 1000
    z = np.median(tips[:, 2])
    low = fk.tip_points(q, hand, z)
    assert 0 < len(low) < len(tips) and low[:, 2].max() < z
    assert not len(fk.tip_points(q, hand, tips[:, 2].min() - 0.001))


def test_tray_gap_gates_feasibility():
    from openarm_agent.verify.packing_reach import along_shifts, is_feasible, is_feasible_but_tray

    p = {"pick_mm": 0.0, "pick_deg": 0.0, "place_mm": 0.0, "j1_margin_rad": 0.5}
    assert not is_feasible({**p, "tray_gap_mm": 0.0}) and is_feasible_but_tray({**p, "tray_gap_mm": 0.0})
    assert is_feasible({**p, "tray_gap_mm": PC.TRAY_GAP_MIN_MM}) and is_feasible({**p, "tray_gap_mm": np.inf})
    assert [max(along_shifts(p)) for p in ("sata_cable", "tie_bag", "m2_qlatch")] == [0.028, 0.016, 0.016]
    assert along_shifts("tie_bag")[:4] == [-0.004, 0.004, -0.008, 0.008]


def test_grasp_window_runs_from_the_approach_to_the_end_of_the_pinch():
    pick = "right_sata_cable_tripod"
    wps = [{"right_eef": np.r_[0.0, 0.0, z, 0, 0, 0, 1]} for z in (0.2, 0.1, 0.3)]
    labels = [{"step": pick, "index": i} for i in (0, 2, 3)]
    acts = np.zeros((50, 26))
    acts[:10, 9] = 0.2
    acts[10:20, 9] = np.linspace(0.19, 0.1, 10)
    acts[20:, 9] = 0.1
    acts[30:, 20] = 0.5  # closes at the target
    acts[40:, 9] = np.linspace(0.12, 0.3, 10)  # lifts
    assert PC.descent_window(acts, wps, labels, pick) == (9, 30)
    assert PC.grasp_window(acts, wps, labels, pick) == (9, 40)
    assert PC.grasp_window(acts[:40], wps, labels, pick) == (9, 40)
