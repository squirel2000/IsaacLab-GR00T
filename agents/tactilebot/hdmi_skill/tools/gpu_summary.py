"""Summarize five GPU smoke runs on CPU."""
import json
import math
from pathlib import Path
import sys

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from hdmi_skill.common import atomic_text, read, write

RUNS = ("episode", "collect", "episode_record", "deploy", "act_only")
TOLERANCES = {
    "truth_depth_mm": 0.02,
    "peak_entry_n": 0.05,
    "peak_in_hole_n": 0.05,
    "peak_withdraw_n": 0.05,
    "peak_cap3_n": 0.05,
    # Peak in-hand rotation under load varies run to run on the same row without any recording:
    # 6 recording-off runs 0.323–0.381 deg (sd 0.024), 5 A5-on runs 0.303–0.442 deg (sd 0.052),
    # difference 0.016 deg, t = 0.63 (20261207-hdmi_insert-neutrality_repeat). A single pair can
    # differ by ~0.1 deg from this noise alone, so the gate uses 0.15 deg.
    "loaded_peak_inhand_deg": 0.15,
    "residual_inhand_rot_out_deg": 0.05,
}
HEAD_CHANGE_MIN = 2.0  # Mean absolute decoded RGB difference on the 0–255 scale.


def neutrality(a, b):
    checks = {key: a.get(key) == b.get(key) for key in ("outcome", "seated")}
    a, b = (dict(row, **row.get("peak_forces_n", {})) for row in (a, b))
    deltas = {}
    for key, tolerance in TOLERANCES.items():
        before, after = a.get(key), b.get(key)
        finite = all(type(value) in (float, int) and math.isfinite(value) for value in (before, after))
        delta = after - before if finite else None
        deltas[key] = delta
        checks[key] = (abs(delta) <= tolerance + 1e-9 if finite else
                       key == "peak_cap3_n" and key in a and key in b and before is after is None)
    return checks, deltas


def head_change(path):
    if not path.is_file():
        return None
    video = cv2.VideoCapture(str(path))
    try:
        first = last = None
        frames = 0
        while True:
            ok, image = video.read()
            if not ok:
                break
            # Exclude source-clock text and the stale tag from the head tile.
            last = image[57:271, 12:468].copy()
            if first is None:
                first = last
            frames += 1
        if frames >= 2:
            return float(np.abs(first.astype(np.int16) - last).mean())
    finally:
        video.release()
    return None


def main(root, exit_codes):
    rows = {}
    checks = {}
    for name, code in zip(RUNS, exit_codes, strict=True):
        try:
            with (root / name / "episodes.jsonl").open() as stream:
                row, = map(json.loads, stream)
            rows[name] = row
            checks[name] = code == 0 and row["finished"] is True
        except (OSError, ValueError, KeyError):
            checks[name] = False
    for name in ("episode_record", "deploy", "act_only"):
        checks[f"{name}_record_ok"] = rows.get(name, {}).get("record_ok") is True
    checks["collect_tactile_fresh"] = rows.get("collect", {}).get("tactile_fresh") is True
    imprint = rows.get("episode_record", {}).get("recording", {}).get("tactile_imprint")
    checks["episode_record_tactile_imprint"] = bool(imprint and imprint["passed"] is True)

    deltas = {}
    for name, record in (("collect", False), ("episode_record", True)):
        checks[f"{name}_paired_input"] = False
        try:
            a, b = (read(root / run / "run_meta.json") for run in ("episode", name))
            checks[f"{name}_paired_input"] = (a["selected_rows_sha256"] == b["selected_rows_sha256"]
                                             and a["flags"]["record"] is False
                                             and b["flags"]["record"] is record
                                             and (name != "collect" or b["flags"]["nominal"] is True))
        except (OSError, ValueError, KeyError):
            pass
        if "episode" in rows and name in rows:
            paired_checks, deltas[name] = neutrality(rows["episode"], rows[name])
            checks.update({f"{name}_paired_{key}": passed for key, passed in paired_checks.items()})

    difference = None
    if "act_only" in rows:
        difference = head_change(root / "act_only" / "videos" / f'{rows["act_only"]["id"]}.mp4')
    checks["act_only_head_changes"] = difference is not None and difference > HEAD_CHANGE_MIN
    if "deploy" in rows:
        checks["deploy_handover"] = (root / "deploy" / rows["deploy"]["attempt"] /
                                      "episode/handover.json").is_file()
    if "act_only" in rows:
        checks["act_only_no_handover"] = not (root / "act_only" / rows["act_only"]["attempt"] /
                                                "episode/handover.json").exists()

    passed = all(checks.values())
    write(root / "SUMMARY.json", dict(passed=passed, checks=checks, episodes=rows,
                                     recording_neutrality_deltas=deltas.get("episode_record", {}),
                                     collect_neutrality_deltas=deltas.get("collect", {}),
                                     recording_neutrality_tolerances=TOLERANCES,
                                     act_only_head_mean_abs_difference_dn=difference,
                                     act_only_head_min_difference_dn=HEAD_CHANGE_MIN))
    atomic_text(root / "DONE", "PASS\n" if passed else "FAIL\n")
    return int(not passed)


if __name__ == "__main__":
    raise SystemExit(main(Path(sys.argv[1]), [int(code) for code in sys.argv[2:]]))
