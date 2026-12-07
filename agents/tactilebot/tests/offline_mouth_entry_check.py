"""Extract the saved F2d-r2 mouth windows and replay recorded commands at 120 Hz."""
import csv
import json
from pathlib import Path
import sys

import numpy as np
from scipy.spatial.transform import Rotation

from hdmi_slide_plant import GEOMETRY, SlidePlant, _FIXED_PERIMETER, cad

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "hdmi_gates"))
from skill_s1b_run import episode

SOURCES = {
    "v3": ("o0_t1_d270", "o0.5_d180_t0"),
    "guided_v3": ("o0.5_d90_t0", "o0_t1_d180", "o1_d90_t0"),
    "v4": ("o0.5_d180_t0", "o1_d90_t0", "o0_t1_d0"),
}
HOLDOUT = {"v4/o0.5_d180_t0", "guided_v3/o1_d90_t0"}
OUTPUT = GEOMETRY / "fh_f2d_r2"


def sources():
    for version, conditions in SOURCES.items():
        for condition in conditions:
            name = f"{version}/{condition}"
            yield name, "holdout" if name in HOLDOUT else "fit", GEOMETRY / f"fh_f1_{version}/{condition}/attempt1"
    yield "A", "slide-fit", GEOMETRY / "fh_f2c_smoke/o0.5_d180_t0/attempt1"


def fixed_tip(xy, attitudes, mesh):
    # The truth logger averages a changing set of lowest vertices. Map its XY
    # to the material point used by the plant, including under tilted entry.
    centroids = []
    for attitude in attitudes:
        vertices = attitude.apply(mesh)
        centroids.append(vertices[vertices[:, 2] < vertices[:, 2].min() + 1].mean(axis=0))
    return xy + (attitudes.apply(cad["tip_centroid_local_mm"]) - centroids)[:, :2]


def first_at_or_below(height, thresholds):
    return sorted({indices[0] for z in thresholds if (indices := np.flatnonzero(height <= z)).size})


def replay(rows, tip_in_ee, height, fixed, attitude, *, upright):
    # Initialize once at the first +0.6 mm sample. Later states use only
    # deltas from the recorded joint-command FK and the plant response.
    rotation = Rotation.from_rotvec([r["truth_ee_commanded_rotvec_deg"] for r in rows], degrees=True)
    tip = 1000 * (np.array([r["truth_ee_commanded_pos_m"] for r in rows]) + rotation.apply(tip_in_ee))
    plant = SlidePlant(slide_contact=True, mouth_entry=upright)
    plant.substeps = 1
    plant.cmd = np.r_[fixed, height - attitude.apply(_FIXED_PERIMETER)[:, 2].min()]
    plant.rotation = attitude
    delta = np.diff(tip, axis=0, prepend=tip[:1])
    turns = np.r_[np.zeros((1, 3)), (rotation[1:] * rotation[:-1].inv()).as_rotvec(degrees=True)]
    xy, gap, force = [], [], []
    for row, move, turn in zip(rows, delta, turns, strict=True):
        plant.set_phase(row["phase"].removeprefix("fh_"))
        samples, _ = plant.step(move, turn)
        xy.append(plant._physical_xy.copy())
        gap.append(plant.physical_min_gap_mm)
        force.append(samples[-1][0])
    return np.array(xy), np.array(gap), np.array(force), tip - tip[0]


def main():
    assets = json.loads((GEOMETRY / "s1c_asset_geometry.json").read_text())
    mesh = 1000 * np.array(assets["HDMI"][0]["surface_points"])
    output = []
    for name, split, folder in sources():
        saved = episode(folder)
        rows = saved["trace"]
        phase = np.array([r["phase"] for r in rows])
        height = -np.array([r["truth_min_tip_depth_mm"] for r in rows])
        vertex_gap = 1000 * np.array([r["plug_min_z"] - r["slot_top_z"] for r in rows])
        np.testing.assert_allclose(height, vertex_gap, atol=1e-6, rtol=0)
        force = np.array([np.add(r["Fw_left"], r["Fw_right"]) for r in rows])
        force -= force[phase == "fh_zero"].mean(axis=0)
        force[:, 2] = [r["truth_normal_force_N"] for r in rows]
        partial = split == "slide-fit"
        insert = np.flatnonzero(phase == "fh_insert")
        limit = np.flatnonzero(phase == "fh_entry_check")[-1] + 1 if partial else insert[0] + 240
        crossings = np.flatnonzero((height[:limit-1] > 0) & (height[1:limit] <= 0)) + 1
        cross = crossings[-1]
        start = np.flatnonzero(height[:cross] > .6)[-1] + 1
        end = limit - 1 if partial else cross + np.flatnonzero(height[cross:] <= -1)[0]
        segment = slice(start, end + 1)
        xy = np.array([r["truth_tip_offset_xy_mm"] for r in rows])
        q = np.array([r["prism"][3:] for r in rows[segment]])
        attitude = Rotation.from_quat(q[:, [1, 2, 3, 0]])
        fixed = fixed_tip(xy[segment], attitude, mesh)
        sim_h = height[segment]
        plant_xy, plant_h, plant_f, cmd = replay(
            rows[segment], saved["fh"]["tip_in_ee_m"], sim_h[0], fixed[0], attitude[0],
            upright=not partial,
        )
        phase_offset = cross - start
        score = sorted({*first_at_or_below(sim_h, np.linspace(.6, -1, 81)), phase_offset, len(sim_h) - 1})
        error_f = plant_f[score, 2] - force[segment][score, 2]
        error_xy = np.linalg.norm(plant_xy[score] - fixed[score], axis=1)
        model_entry = np.flatnonzero(plant_h <= 0)
        inhand = Rotation.from_rotvec([r["truth_inhand_rotvec_deg"] for r in rows[segment]], degrees=True)
        summary = dict(
            begin=rows[start]["step"], crossing=rows[cross]["step"], end=rows[end]["step"],
            force_rms=np.sqrt(np.mean(error_f**2)), force_max=max(abs(error_f)),
            crossing_height_error=plant_h[phase_offset] - height[cross],
            xy_max=max(error_xy), xy_end=np.linalg.norm(plant_xy[-1] - fixed[-1]),
            crossing_step_delta=int(model_entry[0] - phase_offset) if model_entry.size else None,
            cross_ax=force[cross, 2], max_ax=max(force[start:cross+1, 2]),
            max_lateral=np.linalg.norm(force[segment, :2], axis=1).max(),
            cross_x=xy[cross, 0], cross_y=xy[cross, 1],
            passive_x=fixed[-1, 0] - fixed[0, 0] - cmd[-1, 0],
            passive_y=fixed[-1, 1] - fixed[0, 1] - cmd[-1, 1],
            peak_inhand_change_deg=np.rad2deg((inhand[0].inv() * inhand).magnitude()).max(),
            end_gap=height[end],
            push_target=next((c["params"]["force_n"] for c in saved["fh"]["calls"]
                              if c["name"] == "insert"), None),
            terminal_insert_gap=height[insert[-1]] if insert.size else None,
            peak_insert_force=force[insert, 2].max() if insert.size else None,
        )
        print(name, split, json.dumps({key: round(value, 4) if isinstance(value, float) else value
                                      for key, value in summary.items()}))
        sample = first_at_or_below(sim_h, np.linspace(.6, -1, 33))
        if insert.size:
            deep = [insert[0] + j for j in first_at_or_below(height[insert], [-2, -3, -5, -7, -8, -9])]
        else:
            deep = []
        for i in sorted(set([start + j for j in sample] + [cross, end] + deep + insert[-1:].tolist())):
            k = i - start
            row = rows[i]
            record = dict(trace=name, split=split, step=row["step"], phase=row["phase"],
                          z_mm=height[i], vertex_gap_mm=vertex_gap[i], x_mm=xy[i, 0], y_mm=xy[i, 1],
                          f_x_n=force[i, 0], f_y_n=force[i, 1], f_z_n=force[i, 2])
            record.update(zip(("rot_x_deg", "rot_y_deg", "rot_z_deg"), row["truth_inhand_rotvec_deg"], strict=True))
            if i <= end:
                record.update(zip(("fixed_x_mm", "fixed_y_mm"), fixed[k], strict=True))
                record.update(zip(("cmd_dx_mm", "cmd_dy_mm", "cmd_dz_mm"), cmd[k], strict=True))
                record.update(zip(("plant_x_mm", "plant_y_mm"), plant_xy[k], strict=True))
                record.update(zip(("plant_fx_n", "plant_fy_n", "plant_fz_n"), plant_f[k], strict=True))
                record["plant_z_mm"] = plant_h[k]
            output.append({key: round(value, 5) if isinstance(value, float) else value
                           for key, value in record.items()})

    OUTPUT.mkdir(exist_ok=True)
    with (OUTPUT / "entry_profiles.csv").open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=output[0])
        writer.writeheader()
        writer.writerows(output)


if __name__ == "__main__":
    main()
