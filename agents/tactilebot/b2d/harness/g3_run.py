"""G3 operational script: tactile sanity of our replay vs the official replay of the same episode.

Not a library module (no unit tests); it only calls the tested functions in b2d_tactile.
Usage: python g3_run.py --ours <hdf5> --ref <hdf5> --out <dir> [--rgb-cams cam_wrist_right cam_overhead]
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import cv2
import h5py
import numpy as np

import b2d_tactile as T


def _names(f: h5py.File) -> list[str]:
    return [n.decode() if isinstance(n, bytes) else str(n) for n in f["robot/tactile/meta/site_names"][:]]


def load_depth(path: Path) -> tuple[list[str], float, dict[str, np.ndarray], dict[str, np.ndarray]]:
    with h5py.File(path, "r") as f:
        names = _names(f)
        d_max = float(f["robot/tactile/meta/max_distance_m"][()])
        depth = {n: f[f"robot/tactile/distance_along_normal_m/{n}"][:] for n in names}
        mask = {n: f[f"robot/tactile/contact_mask/{n}"][:] for n in names}
    return names, d_max, depth, mask


def site_stats(depth: np.ndarray, mask: np.ndarray, d_max: float) -> dict:
    frac = T.contact_fraction(depth, d_max)
    intervals = T.contact_intervals(frac)
    mask_frames = mask.reshape(len(mask), -1).any(axis=1)
    depth_frames = frac >= 0.002
    return {
        "contact_frames_depth": int(depth_frames.sum()),
        "contact_frames_mask": int(mask_frames.sum()),
        "mask_vs_depth_agreement": float((mask_frames == depth_frames).mean()),
        "intervals": [[int(a), int(b)] for a, b in intervals],
        "max_fraction": float(frac.max()),
        "frame_of_max_fraction": int(frac.argmax()),
        "max_depth_m": float(depth.max()),
        "pattern_problems": T.check_contact_pattern(frac),
    }


def key_frames(frac: np.ndarray, intervals: list[tuple[int, int]]) -> dict[str, int]:
    """no contact, just touching, strongest grasp, release (first frame after the last contact interval)."""
    if not intervals:
        return {"no_contact": 0}
    start, end = intervals[0][0], intervals[-1][1]
    out = {"no_contact": max(start - 5, 0), "onset": start, "peak": int(frac.argmax())}
    out["release"] = min(end, len(frac) - 1)
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--ours", type=Path, required=True)
    ap.add_argument("--ref", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--rgb-cams", nargs="*", default=["cam_wrist_right", "cam_overhead"])
    args = ap.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)

    names_o, dmax_o, depth_o, mask_o = load_depth(args.ours)
    names_r, dmax_r, depth_r, mask_r = load_depth(args.ref)
    if names_o != names_r or dmax_o != dmax_r:
        raise SystemExit(f"site names or d_max differ: {names_o} vs {names_r}, {dmax_o} vs {dmax_r}")

    report: dict = {"d_max_m": dmax_o, "sites": {}}
    for n in names_o:
        so, sr = site_stats(depth_o[n], mask_o[n], dmax_o), site_stats(depth_r[n], mask_r[n], dmax_r)
        cmp = T.compare_reference(depth_o[n], depth_r[n], dmax_o)
        report["sites"][n] = {"ours": so, "official": sr, "compare": cmp}
        both = bool(cmp["both_ever_contact"])
        print(f"{n:18s} contact frames ours/official: {so['contact_frames_depth']}/{sr['contact_frames_depth']}"
              f"  mask↔depth agreement {so['mask_vs_depth_agreement']:.3f}/{sr['mask_vs_depth_agreement']:.3f}"
              f"  both_ever_contact={both} agreement={cmp['contact_agreement']:.3f}"
              f" centroid_dist={cmp['centroid_dist']:.2f} max_abs_diff={cmp['max_abs_diff']:.5f}"
              f" frames={cmp['frames']} same_shape={cmp['same_shape']}")

        if so["contact_frames_depth"] or sr["contact_frames_depth"]:
            for tag, depth, d_max in (("ours", depth_o[n], dmax_o), ("official", depth_r[n], dmax_r)):
                frac = T.contact_fraction(depth, d_max)
                kf = key_frames(frac, T.contact_intervals(frac))
                for label, idx in kf.items():
                    T.save_heatmap(depth[idx], d_max, args.out / "heatmaps" / f"{n}_{tag}_{label}_t{idx}.png")
                report["sites"][n][f"key_frames_{tag}"] = kf

    # camera + tactile strips around the contact events of the most active site
    best = max(names_o, key=lambda s: report["sites"][s]["ours"]["contact_frames_depth"])
    frac = T.contact_fraction(depth_o[best], dmax_o)
    kf = key_frames(frac, T.contact_intervals(frac))
    idx = sorted({min(max(i + d, 0), len(frac) - 1) for i in kf.values() for d in (-3, 0, 3)})
    report["strip_site"], report["strip_indices"] = best, idx
    for tag, path, depth in (("ours", args.ours, depth_o), ("official", args.ref, depth_r)):
        with h5py.File(path, "r") as f:
            for cam in args.rgb_cams:
                ds = f[f"cameras/{cam}/rgb"]
                frames = [ds[i] for i in idx]
                if ds.ndim == 1:      # frames are stored as encoded image bytes (variable length)
                    frames = [cv2.cvtColor(cv2.imdecode(np.frombuffer(bytes(x), np.uint8), cv2.IMREAD_COLOR),
                                           cv2.COLOR_BGR2RGB) for x in frames]
                small = np.stack([cv2.resize(x, (320, 240)) for x in frames])
                T.alignment_strip(small, depth[best][idx], dmax_o, list(range(len(idx))),
                                  args.out / "strips" / f"{best}_{tag}_{cam}.png")
    (args.out / "g3_report.json").write_text(json.dumps(report, indent=2, default=float) + "\n")
    print("strip site:", best, "frames:", idx)
    print(args.out / "g3_report.json")


if __name__ == "__main__":
    main()
