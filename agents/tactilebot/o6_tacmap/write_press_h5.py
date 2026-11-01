"""Write a press-test run as a Bench2Dex-style HDF5 episode with the OFFICIAL writer and check the schema."""
import sys
from pathlib import Path

import h5py
import numpy as np

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    __package__ = "o6_tacmap"

from .official import ensure_b2d_on_path


def build_buffer(npz_path, robot_key: str):
    ensure_b2d_on_path()
    from collector.episode_buffer import EpisodeBuffer, FrameRecord

    z = np.load(npz_path, allow_pickle=False)
    site = str(z["site"]); max_d = float(z["max_distance_m"])
    buffer = EpisodeBuffer(camera_ids=[], object_ids=[])
    for i in range(len(z["deltas_m"])):
        tactile = {
            "meta": {"sensor_type": "tacmap", "robot_key": robot_key, "site_names": [site], "resolution_step": 1,
                     "native_resolution": 240, "image_size": 240, "max_distance_m": max_d},
            "tacmap": {site: z["tacmap"][i]},
            "distance_along_normal_m": {site: z["depth_m"][i]},
            "contact_mask": {site: z["contact_mask"][i]},
        }
        buffer.add_frame(FrameRecord(
            frame_index=i, timestamp_ns=i * 8_333_333, sim_step=i, valid=True, errors=[], camera={},
            robot={"joint_names": ["press_dummy_joint"], "qpos": np.zeros(1, np.float32),
                   "qvel": np.zeros(1, np.float32), "tactile": tactile},
            objects={}, labels={}))
    return buffer


def write(npz_path, out_root) -> Path:
    ensure_b2d_on_path()
    from collector.hdf5_writer import HDF5EpisodeWriter

    robot_key = str(np.load(npz_path, allow_pickle=False)["robot_key"])
    buffer = build_buffer(npz_path, robot_key)
    writer = HDF5EpisodeWriter(str(out_root), "o6_press", "press_test", "replay")
    meta = {"robot_key": robot_key, "task_name": "press_test", "success": True, "action_dim": 0}
    return Path(writer.write_episode(buffer, writer.next_episode_id(), meta))


def check_h5(path) -> dict:
    ensure_b2d_on_path()
    official_ok = False
    with h5py.File(path, "r") as h:
        try:                                            # the official GR00T tactile reader (Bench2Dex policy code)
            from policy.GR00T_n15_Tactile_Cross.tactile_io import read_tactile_schema
            read_tactile_schema(h, source=str(path))
            official_ok = True
        except Exception as exc:                        # recorded, not swallowed: shown in the report
            official_ok = f"{type(exc).__name__}: {exc}"
        names = [n.decode() if isinstance(n, bytes) else str(n) for n in h["robot/tactile/meta/site_names"][:]]
        tac = h[f"robot/tactile/tacmap/{names[0]}"]
        depth = h[f"robot/tactile/distance_along_normal_m/{names[0]}"][:]
        return {"sites": names, "frames": int(tac.shape[0]), "tacmap_dtype": str(tac.dtype), "tacmap_shape": list(tac.shape),
                "peak_depth_m": float(depth.max()), "official_schema_ok": official_ok}


def main() -> int:
    var = Path(__file__).resolve().parent / "var"
    reports = []
    for npz in sorted((var / "press").glob("payloads_*.npz")):
        out = write(npz, var / "h5")
        reports.append({"file": str(out), **check_h5(out)})
        print(reports[-1])
    return 0 if reports and all(r["official_schema_ok"] is True for r in reports) else 1


if __name__ == "__main__":
    raise SystemExit(main())
