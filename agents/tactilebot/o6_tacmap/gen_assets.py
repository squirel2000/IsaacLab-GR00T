"""Generate TacMap surface maps for the O6 approximate curved fingertips.

Uses the official generate_maps() (same code as `gen_tacmap_npy.py --mesh ...`) with an explicit, URDF-derived pad normal.
"""
import json
import sys
from pathlib import Path

import numpy as np
import trimesh

if __package__ in (None, ""):                              # allow `python agents/tactilebot/o6_tacmap/gen_assets.py`
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    __package__ = "o6_tacmap"

from . import fingertip_approx as fa
from . import naming
from .official import load_gen_tacmap
from .paths import ASSETS_DIR, O6_URDF_DIR


def sample_maps(mesh: trimesh.Trimesh, pad_normal, native_resolution: int = 240, min_hit_rate: float = 0.60):
    """Official surface sampling. `pad_normal` must point out of the pad (the side the rays come from)."""
    gen = load_gen_tacmap()
    vec = ",".join(f"{float(v):.6f}" for v in pad_normal)
    return gen.generate_maps(mesh=mesh, native_resolution=int(native_resolution), sensor_normal=vec,
                             padding_ratio=0.0, min_hit_rate=float(min_hit_rate))


def build_group(side: str, group: str, cfg: dict, out_dir) -> dict:
    out_dir = Path(out_dir)
    (out_dir / "cropped").mkdir(parents=True, exist_ok=True)
    finger = cfg["representative"][group]
    link = naming.link_name(side, finger, cfg)
    urdf = O6_URDF_DIR / side / f"linkerhand_o6_{side}.urdf"
    mesh = trimesh.load(O6_URDF_DIR / side / "meshes" / cfg["mesh_for"][finger])
    normal = fa.pad_normal_from_urdf(urdf, link)
    cropped = fa.crop_pad(mesh, normal, **cfg["crop"])
    stem = naming.group_stem(side, group)
    obj_path = out_dir / "cropped" / f"{stem}.obj"
    cropped.export(str(obj_path))
    points_mm, normals, hit_rate = sample_maps(cropped, normal, cfg["native_resolution"], cfg["min_hit_rate"])
    np.save(out_dir / f"{stem}_point.npy", points_mm)
    np.save(out_dir / f"{stem}_normal.npy", normals)
    return {"stem": stem, "side": side, "group": group, "link": link, "pad_normal": [float(v) for v in normal],
            "hit_rate": float(hit_rate), "faces_kept": int(len(cropped.faces)),
            "files": [f"{stem}_point.npy", f"{stem}_normal.npy", f"cropped/{stem}.obj"]}


def main(out_dir=ASSETS_DIR) -> int:
    cfg = naming.load_config()
    entries = []
    for side in cfg["sides"]:
        for group in cfg["groups"]:
            entry = build_group(side, group, cfg, out_dir)
            entries.append(entry)
            print(f"{entry['stem']:28s} link={entry['link']:16s} hit_rate={entry['hit_rate']:.3f} "
                  f"faces={entry['faces_kept']} pad_normal={np.round(entry['pad_normal'], 3).tolist()}")
    Path(out_dir, "manifest.json").write_text(json.dumps({"config": cfg, "groups": entries}, indent=2) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
