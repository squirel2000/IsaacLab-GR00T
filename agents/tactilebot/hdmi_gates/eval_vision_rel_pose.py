"""Score the F2b estimator against the archived labels and write the compact report."""
import argparse
from dataclasses import dataclass, replace
import json
from pathlib import Path
from time import perf_counter

import cv2
import numpy as np
from scipy.spatial.transform import Rotation

from hdmi_gates.vision_rel_pose import (
    Camera, Estimate, Geometry, estimate, flat, nominal_plug_in_camera, pose, relative, transform,
)

LIMITS = np.array([.3, .3, 1.])
REPEATS = 5
SCENARIOS = (
    ("Clean", 0, False, False, False),
    ("Depth 0.5 mm", .5, False, False, False),
    ("Depth 1 mm", 1., False, False, False),
    ("RGB 3/255", 0, True, False, False),
    ("Intrinsics ±1 px", 0, False, True, False),
    ("Mount 0.2 mm / 0.2°", 0, False, False, True),
    ("Combined, depth 0.5 mm", .5, True, True, True),
    ("Combined, depth 1 mm", 1., True, True, True),
)


def from_wxyz(values):
    return pose(Rotation.from_quat(values[3:], scalar_first=True).as_matrix(),
                np.asarray(values[:3]) * 1000)


@dataclass
class Frame:
    directory: Path
    wrist: Camera
    head: Camera

    @property
    def name(self):
        return "/".join(self.directory.parts[-2:])

    def truth(self):
        # The estimator has no path argument and receives only Camera, Geometry and a seed.
        labels = json.loads((self.directory / "labels.json").read_text())
        return (from_wxyz(labels["truth_opening_world_m_wxyz"]),
                from_wxyz(labels["truth_plug_tip_world_m_wxyz"]))


@dataclass
class Score:
    frame: Frame
    fitted: Estimate | None
    truth: tuple[np.ndarray, np.ndarray]
    ms: float

    def errors(self):
        if self.fitted is None:
            return np.full(18, np.inf)
        opening, tip = self.truth
        f = self.fitted
        error = f.relative - relative(opening, tip)
        error[2] = (error[2] + 180) % 360 - 180
        head = f.head_opening[:3, 3] - opening[:3, 3]
        angular = [np.degrees(Rotation.from_matrix(t[:3, :3].T @ p[:3, :3]).magnitude())
                   for t, p in ((opening, f.opening), (tip, f.plug_tip))]
        return np.r_[error, relative(opening, f.opening), relative(tip, f.plug_tip),
                     head, np.linalg.norm(head), angular]


def perturb(camera, seed, sigma, rgb_noise, intrinsics_delta, transform_delta):
    k = camera.intrinsics.copy()
    k[[0, 1, 0, 1], [0, 1, 2, 2]] += intrinsics_delta
    depth = camera.depth
    if sigma:
        depth = depth + np.random.default_rng([*seed, 0]).normal(0, sigma, depth.shape).astype(np.float32)
    rgb = camera.rgb
    if rgb_noise:
        noise = np.random.default_rng([*seed, 1]).normal(0, 3, rgb.shape)
        rgb = np.clip(np.rint(rgb + noise), 0, 255).astype(np.uint8)
    return replace(camera, rgb=rgb, depth=depth, intrinsics=k,
                   world_from_camera=camera.world_from_camera @ transform_delta)


def run_repeat(frames, geometry, mount, cfg, repeat):
    name, sigma, rgb_noise, intrinsics, extrinsics = cfg
    # Keep perturbations paired across sigma levels and across isolated/combined cases.
    calibration_rng = np.random.default_rng(20261123 + repeat)
    intrinsics_delta = calibration_rng.choice([-1, 1], size=(2, 4)) * intrinsics
    axis, offset = calibration_rng.normal(size=(2, 3))
    drift = pose(Rotation.from_rotvec(axis / np.linalg.norm(axis) * np.deg2rad(.2)).as_matrix(),
                 .2 * offset / np.linalg.norm(offset)) if extrinsics else np.eye(4)
    assumed_mount = mount @ drift
    initial = nominal_plug_in_camera(assumed_mount)
    scores = []
    for index, frame in enumerate(frames):
        seed = [292, repeat, index]
        wrist = perturb(frame.wrist, [*seed, 0], sigma, rgb_noise, intrinsics_delta[0], drift)
        head = perturb(frame.head, [*seed, 1], sigma, rgb_noise, intrinsics_delta[1], np.eye(4))
        start = perf_counter()
        try:
            fitted = estimate(wrist, head, geometry, initial)
        except (ValueError, np.linalg.LinAlgError) as exc:
            print(f"{name} repeat {repeat + 1}, {frame.name}: {exc}", flush=True)
            fitted = None
        elapsed = (perf_counter() - start) * 1000
        scores.append(Score(frame, fitted, frame.truth(), elapsed))
    return scores


def vector(values, digits=3):
    return " / ".join(f"{value:.{digits}f}" for value in values)


def error_rows(scores):
    return np.array([score.errors() for score in scores])


def gate(errors):
    return (abs(errors[..., :3]) <= LIMITS).all(axis=-1)


def overlay(path, score, geometry):
    camera = score.frame.wrist
    canvas = cv2.cvtColor(camera.rgb, cv2.COLOR_RGB2BGR)
    camera_from_world = np.linalg.inv(camera.world_from_camera)

    def project(object_pose, points):
        return camera.project(transform(camera_from_world @ object_pose, points)) - .5

    for index, (opening, plug_tip) in enumerate((score.truth, (score.fitted.opening, score.fitted.plug_tip))):
        color = ((42, 219, 255), (255, 220, 45))[index]
        rim = project(opening, flat(geometry.hole))
        plug = project(plug_tip, flat(geometry.tip) - geometry.tip_offset)
        cv2.polylines(canvas, [np.rint(16 * rim).astype(np.int32)], True, color,
                      1, cv2.LINE_AA, shift=4)
        for corner in plug[2:6]:
            cv2.circle(canvas, tuple(np.rint(16 * corner).astype(int)), (4 - index * 2) * 16,
                       color, 1, cv2.LINE_AA, shift=4)
    cv2.rectangle(canvas, (0, 0), (479, 43), (25, 25, 25), -1)
    cv2.putText(canvas, score.frame.name, (8, 16), cv2.FONT_HERSHEY_SIMPLEX, .43,
                (241, 241, 241), 1, cv2.LINE_AA)
    cv2.putText(canvas, "Truth", (8, 35), cv2.FONT_HERSHEY_SIMPLEX, .43,
                (42, 219, 255), 1, cv2.LINE_AA)
    cv2.putText(canvas, "Estimate", (60, 35), cv2.FONT_HERSHEY_SIMPLEX, .43,
                (255, 220, 45), 1, cv2.LINE_AA)
    if not cv2.imwrite(str(path), canvas, [cv2.IMWRITE_PNG_COMPRESSION, 8]):
        raise OSError(f"could not write {path}")


def write_report(output, geometry, results):
    baseline = results[0][0]
    errors = error_rows(baseline)
    passes = gate(errors)
    millisecond = np.array([score.ms for score in baseline])
    n_pass = int(passes.sum())
    status = "PASS" if n_pass >= 17 else "FAIL"
    ranked = np.argsort(np.max(abs(errors[:, :3]) / LIMITS, axis=1), kind="stable")
    fitted = [index for index in ranked if baseline[index].fitted is not None]
    for name, index in zip(("best", "median", "worst"), (fitted[0], fitted[len(fitted) // 2], fitted[-1])):
        overlay(output / f"{name}.png", baseline[index], geometry)
    head_pass = int((errors[:, 15] <= 1).sum())
    lines = [
        "# F2b-2 offline HDMI pose estimation", "",
        f"**{status}** · {n_pass}/18 clean frames meet R1 (required ≥17). The head localizes "
        f"the opening within 1 mm in 3D in {head_pass}/18 clean frames.", "",
        "## Method", "",
        "- Wrist socket fit uses robust orange-surface depth plane regression. It masks raised "
        "occluders by depth and aligns RGB-weighted depth boundaries with the chamfered aperture "
        "and the CAD block perimeter. The plane supplies rim height and normal.",
        "- Plug fit starts from the 9° optical mount and commanded geometric grasp. It optimizes "
        "3D translation and rotation using the silhouette through corners 2–5, their adjacent "
        "side edges, and depth on the CAD nose facets and housing face. The capture's CAD XY "
        "reference is applied at local z=0 to obtain the tip centre.",
        "- Head fit uses its own RGB-D frame and CAD, including the visible vertical fixture face "
        "to constrain the short axis at grazing incidence. Truth is read only by the scoring script.",
        "- Reproduce with `OMP_NUM_THREADS=4 OPENBLAS_NUM_THREADS=1 conda run -n env_gr00t python -m hdmi_gates.eval_vision_rel_pose`.",
        "", "## Clean errors", "",
        "Signed tuples are short / long / yaw / height in mm / mm / ° / mm. Component tuples use "
        "their respective truth frames. Head uses world x / y / z in mm. Runtime covers all wrist and head fits "
        "in memory, using one OpenCV and one OpenBLAS thread.",
        "",
        "| Frame | Wrist relative | Opening | Plug tip | Head XYZ | ms | R1 |",
        "|---|---|---|---|---|---:|:---:|",
    ]
    for score, row, passed in zip(baseline, errors, passes):
        cells = [vector(row[i:j]) for i, j in ((0, 4), (4, 8), (8, 12), (12, 15))]
        lines.append(f"| {score.frame.name} | {' | '.join(cells)} | {score.ms:.1f} | {'Y' if passed else 'N'} |")
    for label, reducer in (("Absolute median", np.median), ("Absolute max", np.max)):
        row = reducer(abs(errors), axis=0)
        cells = [vector(row[i:j]) for i, j in ((0, 4), (4, 8), (8, 12), (12, 15))]
        lines.append(f"| **{label}** | {' | '.join(cells)} | {reducer(millisecond):.1f} | |")
    lines.extend([
        "",
        f"Head 3D error median/max {vector([np.median(errors[:, 15]), max(errors[:, 15])])} mm. "
        f"Full rotation error median/max for the opening {vector([np.median(errors[:, 16]), max(errors[:, 16])])}°, "
        f"plug {vector([np.median(errors[:, 17]), max(errors[:, 17])])}°.",
        "", "## Synthetic perturbations", "",
        "Five deterministic repeats per noisy row, 18 frames each. Independent Gaussian optical-Z "
        "and per-channel RGB noise apply to both cameras. Each repeat fixes a signed ±1 px shift "
        "to fx, fy, cx, cy for each camera and, where specified, a wrist mount bias with 0.2 mm "
        "translation and 0.2° rotation magnitudes. Common wrist extrinsics cancel exactly in the "
        "relative transform, with residual effects through world-based plane/edge selection and the grasp seed.",
        "",
        "| Input | R1 frames | Repeats passing ≥17/18 | Relative absolute median | Relative absolute max | Axis misses x/y/yaw | Head ≤1 mm | Head 3D med/max (mm) |",
        "|---|---:|---:|---|---|---|---:|---|",
    ])
    for cfg, repeats in zip(SCENARIOS, results):
        batched = np.array([error_rows(repeat) for repeat in repeats])
        pooled = abs(batched.reshape(-1, errors.shape[-1]))
        masks = gate(batched)
        r_pass = int((masks.sum(axis=1) >= 17).sum())
        axis_misses = vector((pooled[:, :3] > LIMITS).sum(axis=0), digits=0)
        head_ok = int((pooled[:, 15] <= 1).sum())
        lines.append(f"| {cfg[0]} | {masks.sum()}/{masks.size} | {r_pass}/{len(repeats)} | "
                     f"{vector(np.median(pooled[:, :4], axis=0))} | {vector(pooled[:, :4].max(axis=0))} | "
                     f"{axis_misses} | {head_ok}/{len(pooled)} | {vector([np.median(pooled[:, 15]), pooled[:, 15].max()])} |")
    noisy_misses = [(cfg[0], score.frame.name, score.errors()[:3])
                    for cfg, repeats in zip(SCENARIOS[1:], results[1:])
                    for repeat in repeats for score in repeat if not gate(score.errors())]
    if noisy_misses:
        scenario, name, miss = max(noisy_misses, key=lambda row: max(abs(row[2]) / LIMITS))
        noisy_summary = (f"The largest noisy miss was `{name}` under {scenario} "
                         f"(absolute x/y/yaw {vector(abs(miss))} mm/mm/°).")
    else:
        noisy_summary = "Zero noisy wrist gate misses."
    clean_failures = ", ".join(f"`{score.frame.name}`" for score, good in zip(baseline, passes) if not good)
    report_failures = f"Clean misses {clean_failures}." if clean_failures else "Zero clean gate misses."
    lines.extend([
        "", "## Failure cases and limits", "",
        f"- {report_failures} The largest normalized clean error is on `{baseline[ranked[-1]].frame.name}`. "
        f"{noisy_summary}",
        "- Combined-noise results describe the sampled draws. Fewer misses than in a single-noise row "
        "can occur when estimation biases partially cancel.",
        "- The opening and plug use rigid CAD, an approximately horizontal orange fixture and a "
        "wrist seed near the capture viewpoint. The near-side plug outline can be clipped. "
        "Corners 0 and 1 are self-occluded and absent from the fit. Grazing head yaw and wrist "
        "tilt/height are sensitive to pixel sampling and boundary bias.",
        "- Simulated rendering is optimistic about registration, repeatability and geometry. "
        "Independent Gaussian perturbations omit real depth holes, structured bias, lens distortion, "
        "reflections and background/lighting changes. These 18 closely related free-air views "
        "do not measure real-camera repeatability or successful insertion.",
        "",
        "[Best](best.png) · [Median](median.png) · [Worst](worst.png), ranked by the maximum "
        "clean error divided by its R1 limit. [Capture](../fh_f2b/capture) · "
        "[CAD](../s1c_geometry_evidence.json) · [Asset geometry](../s1c_asset_geometry.json)",
    ])
    if len(lines) > 80:
        raise ValueError("report exceeds 80 lines")
    (output / "report.md").write_text("\n".join(lines) + "\n")
    peaks = vector(abs(errors[:, :3]).max(axis=0))
    combined = [np.array([gate(error_rows(r)) for r in repeats]) for repeats in results[-2:]]
    suffix = ", ".join(f"{m.sum()}/{m.size}" for m in combined)
    done = (f"{status} clean={n_pass}/18 max_abs_dx/dy/dyaw={peaks} mm/mm/deg "
            f"head_max={max(errors[:, 15]):.3f}mm combined_0.5/1mm={suffix}\n")
    (output / "DONE").write_text(done)
    print(done.strip(), flush=True)


def main():
    skill = Path(__file__).resolve().parents[1] / "var/hdmi_gates/skill"
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=skill / "fh_f2b")
    parser.add_argument("--out", type=Path, default=skill / "fh_f2b2")
    args = parser.parse_args()
    cv2.setNumThreads(1)
    geometry = Geometry.load(args.source.parent)
    calibration = json.loads((args.source / "pitch_check.json").read_text())
    mount = from_wxyz(calibration["camera_in_hand_wxyz"])
    frames = [Frame(p.parent, Camera.load(p), Camera.load(p.parent / "head_rgbd.npz"))
              for p in sorted((args.source / "capture").glob("*/*/wrist_rgbd.npz"))]
    if len(frames) != 18:
        raise ValueError(f"expected 18 captures, found {len(frames)}")
    args.out.mkdir(parents=True, exist_ok=True)
    results = []
    for cfg in SCENARIOS:
        repeats = [run_repeat(frames, geometry, mount, cfg, i)
                   for i in range(1 if cfg[0] == "Clean" else REPEATS)]
        results.append(repeats)
        counts = [int(gate(error_rows(r)).sum()) for r in repeats]
        print(f"{cfg[0]}: {counts}", flush=True)
    write_report(args.out, geometry, results)


if __name__ == "__main__":
    main()
