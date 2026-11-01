# agents/tactilebot/b2d/harness/b2d_audit.py
"""HDF5 contract audit for Bench2Dex episodes (G2/G4). Reads structure and shapes only (cheap)."""
from __future__ import annotations

import sys
from dataclasses import dataclass, field
from pathlib import Path

import h5py
import numpy as np

RAW_DEPTH = "distance_along_normal_m"
TACTILE_GROUPS = ("tacmap", RAW_DEPTH, "contact_mask")


@dataclass
class EpisodeReport:
    path: str
    frames: int = 0
    robot_key: str = ""
    cameras: dict[str, int] = field(default_factory=dict)
    tactile_sites: tuple[str, ...] = ()
    tactile_shapes: dict[str, tuple[int, int]] = field(default_factory=dict)
    d_max_m: float | None = None
    resolution_step: int | None = None
    homing_step: int | None = None
    kept_frames: int | None = None   # counts ALL frames before the cutoff; the official loader counts only frames
    # it treats as valid, so the two differ when the loader sees frame errors (frame_error_count > 0).
    qpos_dim: int | None = None
    action_dim: int | None = None
    tactile_dtypes: dict[str, str] = field(default_factory=dict)
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.errors


def _text(value) -> str:
    if isinstance(value, np.ndarray) and value.size == 1:
        value = value.reshape(()).item()
    if isinstance(value, np.ndarray) and value.shape == ():
        value = value.item()
    return value.decode("utf-8") if isinstance(value, bytes) else str(value)


def kept_frames(sim_step, homing_step: int) -> int:
    """Frames kept for training: those before the first frame with sim_step >= the homing marker."""
    idx = np.flatnonzero(np.asarray(sim_step) >= homing_step)
    return int(idx[0]) if idx.size else int(len(sim_step))


def _audit_tactile(f: h5py.File, rep: EpisodeReport, T: int) -> None:
    names_ds = f.get("robot/tactile/meta/site_names")
    if names_ds is None:
        rep.errors.append("missing robot/tactile/meta/site_names")
        return
    if names_ds.ndim != 1:
        rep.errors.append(f"robot/tactile/meta/site_names must be a 1-D list, got shape {names_ds.shape}")
        return
    names = tuple(_text(v) for v in names_ds[:])
    if not names or len(set(names)) != len(names):
        rep.errors.append(f"tactile site_names must be non-empty and unique, got {names}")
        return
    rep.tactile_sites = names
    d_max = f.get("robot/tactile/meta/max_distance_m")
    if d_max is None:
        rep.errors.append("missing robot/tactile/meta/max_distance_m")
    else:
        arr = np.asarray(d_max[()], dtype=np.float64).ravel()
        if arr.size == 0:
            rep.errors.append("robot/tactile/meta/max_distance_m is empty")
        elif len(set(arr.tolist())) > 1:
            rep.errors.append(f"robot/tactile/meta/max_distance_m differs between sites: {arr.tolist()}")
        else:
            val = float(arr[0])
            if not np.isfinite(val) or val <= 0:
                rep.errors.append(f"robot/tactile/meta/max_distance_m must be finite and positive, got {val}")
            rep.d_max_m = val
    step = f.get("robot/tactile/meta/resolution_step")
    if step is None:
        rep.errors.append("missing robot/tactile/meta/resolution_step")
    else:
        rep.resolution_step = int(np.asarray(step[()]).item())
        if rep.resolution_step <= 0:
            rep.errors.append("robot/tactile/meta/resolution_step must be positive")
    for group in TACTILE_GROUPS:
        g = f.get(f"robot/tactile/{group}")
        if g is None:
            rep.errors.append(f"missing robot/tactile/{group}")
            continue
        shapes = set()
        for site in names:
            ds = g.get(site)
            if ds is None:
                rep.errors.append(f"robot/tactile/{group} has no site {site}")
                continue
            ok_ndim = (3, 4) if group == "tacmap" else (3,)
            if ds.ndim not in ok_ndim:
                want = "[T,H,W] or [T,H,W,C]" if group == "tacmap" else "[T,H,W]"
                rep.errors.append(f"robot/tactile/{group}/{site} must be {want}, got {ds.shape}")
                continue
            if ds.shape[0] != T:
                rep.errors.append(f"robot/tactile/{group}/{site} has {ds.shape[0]} frames, expected {T}")
            if group == RAW_DEPTH and not np.issubdtype(ds.dtype, np.floating):
                rep.errors.append(f"robot/tactile/{group}/{site} must be floating point, got {ds.dtype}")
            if ds.shape[1] == 0 or ds.shape[2] == 0:
                rep.errors.append(f"robot/tactile/{group}/{site} has zero-size H or W: {ds.shape}")
            if group in ("tacmap", "contact_mask"):
                rep.tactile_dtypes.setdefault(group, str(ds.dtype))
            shapes.add((int(ds.shape[1]), int(ds.shape[2])))
        if len(shapes) > 1:
            rep.errors.append(f"robot/tactile/{group}: H×W differs between sites: {sorted(shapes)}")
        elif shapes:
            rep.tactile_shapes[group] = next(iter(shapes))
    if len(set(rep.tactile_shapes.values())) > 1:
        rep.errors.append(f"tactile groups have different H×W: {rep.tactile_shapes}")


def audit_episode(path: Path) -> EpisodeReport:
    rep = EpisodeReport(path=str(path))
    try:
        with h5py.File(path, "r") as f:
            _audit_file(f, rep)
    except Exception as exc:  # corrupt/truncated files must not abort a directory audit
        reason = str(exc).splitlines()[0][:120] if str(exc) else type(exc).__name__
        rep.errors.append(f"cannot read: {type(exc).__name__}: {reason}")
    return rep


def _audit_file(f: h5py.File, rep: EpisodeReport) -> None:
    sim_ds = f.get("time/sim_step")
    if sim_ds is None:
        rep.errors.append("missing time/sim_step")
        return
    sim = sim_ds[:]
    T = rep.frames = int(len(sim))
    if np.any(np.diff(sim) < 0):
        rep.errors.append("time/sim_step is not non-decreasing")
    rk = f.get("meta/robot_key")
    if rk is None:
        rep.errors.append("missing meta/robot_key")
    else:
        val = rk[()]
        if val is None or isinstance(val, h5py.Empty):
            rep.errors.append("meta/robot_key is None")
        else:
            rep.robot_key = _text(val)
            if not rep.robot_key.strip():
                rep.errors.append("meta/robot_key is empty")
    for key in ("robot/qpos", "action/commanded"):
        ds = f.get(key)
        if ds is None:
            rep.errors.append(f"missing {key}")
        elif ds.ndim < 1 or ds.shape[0] != T:
            rep.errors.append(f"{key} has shape {ds.shape}, expected {T} frames")
        elif key == "robot/qpos":
            if ds.ndim != 2 or ds.shape[1] <= 0:
                rep.errors.append(f"robot/qpos must be [T,D] with D > 0, got {ds.shape}")
            else:
                rep.qpos_dim = int(ds.shape[1])
        else:
            rep.action_dim = int(ds.shape[1]) if ds.ndim == 2 else 0
            if rep.action_dim == 0:
                rep.warnings.append("action/commanded has no columns (official writer emits (T,0) without action metadata)")
    cams = f.get("cameras")
    if cams is not None:
        for cid in cams:
            if not isinstance(cams[cid], h5py.Group):
                rep.warnings.append(f"cameras/{cid} is not a group; skipped")
                continue
            rgb = cams[cid].get("rgb")
            if rgb is None:
                continue
            rep.cameras[cid] = int(rgb.shape[0])
            if rgb.shape[0] != T:
                rep.errors.append(f"cameras/{cid}/rgb has {rgb.shape[0]} frames, expected {T}")
    if not rep.cameras:
        rep.errors.append("no cameras with rgb found")
    _audit_tactile(f, rep, T)
    marker = f.get("meta/homing_start_sim_step")
    if marker is None:
        rep.errors.append("missing meta/homing_start_sim_step")
    else:
        rep.homing_step = int(np.asarray(marker[()]).item())
        if rep.homing_step == -1:
            rep.kept_frames = T
            rep.warnings.append("no homing marker (-1): full episode kept; a homing at sim_step 0 is indistinguishable")
        elif rep.homing_step < -1:
            rep.errors.append(f"meta/homing_start_sim_step must be >= -1, got {rep.homing_step}")
        else:
            rep.kept_frames = kept_frames(sim, rep.homing_step)
            if rep.kept_frames == 0:
                rep.errors.append("no frames left after homing truncation")
            elif rep.kept_frames == T and T > 0 and rep.homing_step > int(sim[-1]):
                rep.warnings.append("homing_start_sim_step is after the last frame; nothing is truncated")


def audit_dir(directory: Path) -> tuple[list[EpisodeReport], list[str]]:
    reports = [audit_episode(p) for p in sorted(Path(directory).glob("episode_*.hdf5"))]
    cross: list[str] = []
    if not reports:
        cross.append(f"no episode_*.hdf5 files in {directory}")
    else:
        ref = reports[0]
        for r in reports[1:]:
            name = Path(r.path).name
            if r.tactile_sites != ref.tactile_sites:
                cross.append(f"{name}: tactile site_names {r.tactile_sites} differ from {ref.tactile_sites}")
            if r.tactile_shapes != ref.tactile_shapes:
                cross.append(f"{name}: tactile shape {r.tactile_shapes} differs from {ref.tactile_shapes}")
            if r.d_max_m != ref.d_max_m:
                cross.append(f"{name}: tactile d_max {r.d_max_m} differs from {ref.d_max_m}")
            if r.resolution_step != ref.resolution_step:
                cross.append(f"{name}: resolution_step {r.resolution_step} differs from {ref.resolution_step}")
            if set(r.cameras) != set(ref.cameras):
                cross.append(f"{name}: camera ids {sorted(r.cameras)} differ from {sorted(ref.cameras)}")
            if r.qpos_dim != ref.qpos_dim:
                cross.append(f"{name}: qpos width {r.qpos_dim} differs from {ref.qpos_dim}")
            if r.action_dim != ref.action_dim:
                cross.append(f"{name}: action width {r.action_dim} differs from {ref.action_dim}")
            if r.tactile_dtypes != ref.tactile_dtypes:
                cross.append(f"{name}: tactile dtype {r.tactile_dtypes} differs from {ref.tactile_dtypes}")
            if r.robot_key != ref.robot_key:
                cross.append(f"{name}: robot_key {r.robot_key!r} differs from {ref.robot_key!r}")
    return reports, cross


def _print_capped(items: list[str], cap: int = 5) -> None:
    for line in items[:cap]:
        print(f"  {line}")
    if len(items) > cap:
        print(f"  ... and {len(items) - cap} more")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("usage: b2d_audit.py EPISODE_DIR [EPISODE_DIR ...]", file=sys.stderr)
        sys.exit(2)
    status = 0
    for d in sys.argv[1:]:
        reports, cross = audit_dir(Path(d))
        bad = [r for r in reports if not r.ok]
        print(f"{d}: {len(reports)} episodes, {len(bad)} with errors, {len(cross)} cross-episode issues")
        _print_capped([f"{Path(r.path).name}: ERROR {r.errors}" for r in bad])
        _print_capped([f"CROSS {c}" for c in cross])
        _print_capped([f"{Path(r.path).name}: WARN {w}" for r in reports for w in r.warnings])
        status |= bool(bad or cross)
    sys.exit(status)
