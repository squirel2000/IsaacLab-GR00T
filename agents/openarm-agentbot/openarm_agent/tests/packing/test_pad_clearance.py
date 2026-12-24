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
