"""Pre-contact checkpoints for the vision_entry program (pure Python, no Isaac imports).

A checkpoint directory holds
* ``uipc/``         the libuipc ``World.dump()`` files of one frame, with their workspace-relative paths
                    (``dump/common/sim_engine.cpp/state.<f>.json`` and the per-system ``*.<f>`` buffers:
                    global vertex x/x_prev, FEM x/v/x_prev, ABD q/q_v/q_prev);
* ``state.pkl``     Isaac articulation state, tactile tares, task counters, backend and episode Python state;
* ``manifest.json`` version, frame, file sizes + sha256 and the run identity used to refuse a mismatched resume.

libuipc restores the dump only from ``<workspace>/dump``, so ``stage`` copies the files into the resuming
process's workspace before ``World.recover(frame)``.
"""
from __future__ import annotations

import hashlib
import json
import pickle
import shutil
from pathlib import Path

import numpy as np

VERSION = 1
STATE_ENGINE = Path("dump/common/sim_engine.cpp")
# Arguments that change the pre-contact trajectory or the plant. A resume must match them exactly.
IDENTITY_ARGS = (
    "config", "seeds", "eps_velocity", "diagnostic_d_hat_mm", "arm_stiffness", "arm_damping", "grasp_depth_mm",
    "grasp_rot_deg", "wrist_cam_pitch_deg", "fh_slide_approach_sign", "fh_vision_observation_pose",
    "fh_vision_verify_closer", "skill_start_offset_mm", "skill_start_offset_dir_deg", "skill_start_tilt_deg",
    "skill_start_tilt_dir_deg", "mass_g",
)


class CheckpointError(RuntimeError):
    pass


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def dump_files(workspace: Path, frame: int) -> list[Path]:
    """Workspace-relative libuipc dump files of ``frame`` (engine state json first)."""
    workspace = Path(workspace)
    engine = STATE_ENGINE / f"state.{frame}.json"
    if not (workspace / engine).is_file():
        raise CheckpointError(f"no libuipc engine dump {workspace / engine}")
    systems = sorted(path.relative_to(workspace) for path in (workspace / "dump").rglob(f"*.{frame}")
                     if path.is_file() and path.parent.name != STATE_ENGINE.name)
    if not systems:
        raise CheckpointError(f"no libuipc system buffers for frame {frame}")
    return [engine, *systems]


def identity(args) -> dict:
    """JSON-safe run identity from an argparse namespace (or a dict)."""
    values = vars(args) if not isinstance(args, dict) else args
    out = {}
    for key in IDENTITY_ARGS:
        value = values.get(key)
        if isinstance(value, Path):
            value = str(value)
        elif isinstance(value, tuple):
            value = list(value)
        out[key] = value
    return out


def code_hashes(paths) -> dict:
    """sha256 of the source files that produced the pre-contact state (provenance; resume only warns)."""
    return {Path(path).name: _sha256(Path(path)) for path in paths}


def code_changes(manifest: dict, paths) -> list[str]:
    saved = manifest["meta"].get("code", {})
    return sorted(name for name, digest in code_hashes(paths).items() if saved.get(name) != digest)


def save(directory: Path, *, workspace: Path, frame: int, dump, state: dict, meta: dict) -> dict:
    """Dump libuipc at ``frame`` through ``dump()`` and write one checkpoint directory.

    ``dump`` is ``World.dump``; it must return True and write the files of the current frame.
    """
    directory = Path(directory)
    if directory.exists():
        raise CheckpointError(f"refusing to overwrite checkpoint {directory}")
    if not dump():
        raise CheckpointError("libuipc World.dump() failed")
    files = dump_files(workspace, frame)
    staging = directory.with_name(directory.name + ".partial")
    if staging.exists():
        shutil.rmtree(staging)
    (staging / "uipc").mkdir(parents=True)
    records = []
    for relative in files:
        target = staging / "uipc" / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(Path(workspace) / relative, target)
        records.append(dict(path=str(relative), bytes=target.stat().st_size, sha256=_sha256(target)))
    with (staging / "state.pkl").open("wb") as stream:
        pickle.dump(state, stream, protocol=pickle.HIGHEST_PROTOCOL)
    manifest = dict(version=VERSION, frame=int(frame), files=records,
                    state_sha256=_sha256(staging / "state.pkl"), meta=meta)
    (staging / "manifest.json").write_text(json.dumps(manifest, indent=1, allow_nan=False))
    staging.rename(directory)
    return manifest


def read_manifest(directory: Path) -> dict:
    manifest = json.loads((Path(directory) / "manifest.json").read_text())
    if manifest.get("version") != VERSION:
        raise CheckpointError(f"checkpoint version {manifest.get('version')} != {VERSION}")
    return manifest


def verify(directory: Path) -> dict:
    """Check every recorded file size and hash. Returns the manifest."""
    directory = Path(directory)
    manifest = read_manifest(directory)
    for record in manifest["files"]:
        path = directory / "uipc" / record["path"]
        if not path.is_file() or path.stat().st_size != record["bytes"] or _sha256(path) != record["sha256"]:
            raise CheckpointError(f"corrupt or missing checkpoint file {path}")
    if _sha256(directory / "state.pkl") != manifest["state_sha256"]:
        raise CheckpointError("corrupt checkpoint state.pkl")
    return manifest


def require_identity(manifest: dict, args, seed: int, setup: dict) -> None:
    """Refuse a resume whose plant, condition or seed differs from the saved run."""
    saved = manifest["meta"]
    current = identity(args)
    mismatched = sorted(key for key in IDENTITY_ARGS if saved["identity"].get(key) != current.get(key))
    if saved["seed"] != seed:
        mismatched.append("seed")
    if saved["setup"] != setup:
        mismatched.append("setup")
    if mismatched:
        raise CheckpointError("resume identity mismatch: " + ", ".join(mismatched))


def stage(directory: Path, workspace: Path) -> int:
    """Verify and copy the dump into ``<workspace>``; return the frame for ``World.recover``."""
    directory, workspace = Path(directory), Path(workspace)
    manifest = verify(directory)
    for record in manifest["files"]:
        target = workspace / record["path"]
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(directory / "uipc" / record["path"], target)
    return int(manifest["frame"])


def load_state(directory: Path) -> dict:
    with (Path(directory) / "state.pkl").open("rb") as stream:
        return pickle.load(stream)


# ---- resumed-vs-reference trace comparison (diagnostic.npz from --fh-diag-log) --------------------------

def _quat_angle_deg(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """Angle of a^-1 b for unit wxyz quaternions (rows)."""
    dot = np.abs(np.sum(np.asarray(a, float) * np.asarray(b, float), axis=-1))
    return np.degrees(2. * np.arccos(np.clip(dot, 0., 1.)))


def _quat_mul(a, b):
    w1, x1, y1, z1 = np.moveaxis(np.asarray(a, float), -1, 0)
    w2, x2, y2, z2 = np.moveaxis(np.asarray(b, float), -1, 0)
    return np.stack((w1 * w2 - x1 * x2 - y1 * y2 - z1 * z2, w1 * x2 + x1 * w2 + y1 * z2 - z1 * y2,
                     w1 * y2 - x1 * z2 + y1 * w2 + z1 * x2, w1 * z2 + x1 * y2 - y1 * x2 + z1 * w2), axis=-1)


def _conj(q):
    q = np.asarray(q, float).copy()
    q[..., 1:] *= -1.
    return q


def compare_traces(reference: dict, resumed: dict, start_tick: int, window_ticks: int) -> dict:
    """Per-tick differences between two diagnostic logs after ``start_tick`` (inclusive).

    Rotation is episode-relative to ``start_tick`` (D = R(k) R(start)^-1 in the hand frame), as in the
    F2 replay-vs-replay floor. Pad force is the per-pad untared force difference (N, max over pads).
    """
    ref_tick, res_tick = np.asarray(reference["tick"]), np.asarray(resumed["tick"])
    end = start_tick + window_ticks
    common = np.intersect1d(ref_tick[(ref_tick >= start_tick) & (ref_tick < end)],
                            res_tick[(res_tick >= start_tick) & (res_tick < end)])
    if common.size == 0 or common[0] != start_tick:
        raise CheckpointError("traces do not share the start tick")
    ia, ib = np.searchsorted(ref_tick, common), np.searchsorted(res_tick, common)
    qa = np.asarray(reference["plug_in_hand_m_wxyz"])[ia, 3:]
    qb = np.asarray(resumed["plug_in_hand_m_wxyz"])[ib, 3:]
    da, db = _quat_mul(qa, _conj(qa[0])), _quat_mul(qb, _conj(qb[0]))
    relative = _quat_angle_deg(da, db)
    absolute = _quat_angle_deg(qa, qb)
    pad_a = np.asarray(reference["pad_wrench_hand_N_Nm"])[ia]
    pad_b = np.asarray(resumed["pad_wrench_hand_N_Nm"])[ib]
    force = np.linalg.norm(pad_a[..., :3] - pad_b[..., :3], axis=-1).max(axis=-1)
    position = np.linalg.norm(np.asarray(reference["plug_in_hand_m_wxyz"])[ia, :3]
                              - np.asarray(resumed["plug_in_hand_m_wxyz"])[ib, :3], axis=-1) * 1000.
    return dict(ticks=int(common.size), first_tick_abs_deg=float(absolute[0]),
                first_tick_pos_mm=float(position[0]), first_tick_force_n=float(force[0]),
                rel_deg_max=float(relative.max()), rel_deg_p95=float(np.percentile(relative, 95)),
                abs_deg_max=float(absolute.max()), pos_mm_max=float(position.max()),
                force_n_p95=float(np.percentile(force, 95)), force_n_max=float(force.max()))


# Replay-vs-replay floor from fh_f2_diag/o0.5_d0_t0 control vs control2 (identical commands, 7,862 ticks).
FLOOR = dict(rel_deg_max=.065, rel_deg_p95=.022, force_n_p95=.45)


def resume_gate(stats: dict, floor: dict = FLOOR) -> list[str]:
    """Failures of a resumed-vs-uninterrupted comparison against the replay noise floor."""
    failures = [key for key, limit in floor.items() if not stats[key] <= limit]
    # The first resumed tick starts from a bit-identical uipc state: anything above solver noise is a restore bug.
    if not stats["first_tick_abs_deg"] <= .005:
        failures.append("first_tick_abs_deg")
    if not stats["first_tick_pos_mm"] <= .001:
        failures.append("first_tick_pos_mm")
    return failures


def main(argv=None):
    """``python fh_checkpoint.py REF.npz RESUMED.npz START_TICK [WINDOW_TICKS]`` -> JSON stats + gate."""
    import sys

    argv = sys.argv[1:] if argv is None else argv
    reference, resumed = (dict(np.load(path, allow_pickle=True)) for path in argv[:2])
    stats = compare_traces(reference, resumed, int(argv[2]), int(argv[3]) if len(argv) > 3 else 600)
    stats["failures"] = resume_gate(stats)
    print(json.dumps(stats, indent=1))
    return 1 if stats["failures"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
