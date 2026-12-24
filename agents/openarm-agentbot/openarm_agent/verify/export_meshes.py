"""Visual meshes of the robot and the Q-Latch pouch from their USD files, for the CPU ray caster.

USD lives inside the Isaac Sim package without being importable from a plain Python, so ``meshes`` runs this file in
a child process with that library on its path and caches the result: link -> (vertices in the link frame, triangles).
"""

import os
from pathlib import Path
import subprocess
import sys

import numpy as np


def _triangles(mesh):
    counts, index = (np.array(a.Get()) for a in (mesh.GetFaceVertexCountsAttr(), mesh.GetFaceVertexIndicesAttr()))
    starts = np.r_[0, np.cumsum(counts)[:-1]]
    out = [np.stack([index[starts[counts > k + 1]], index[starts[counts > k + 1] + k],
                     index[starts[counts > k + 1] + k + 1]], 1) for k in range(1, counts.max() - 1)]
    return np.concatenate(out)


def _export(robot: str, pouch: str, out: str) -> None:
    from pxr import Usd, UsdGeom

    arrays = {}
    for name, path in (("robot", robot), ("pouch", pouch)):
        stage = Usd.Stage.Open(path)
        cache = UsdGeom.XformCache()
        parts = {}
        for prim in Usd.PrimRange(stage.GetPseudoRoot(), Usd.TraverseInstanceProxies()):
            if not prim.IsA(UsdGeom.Mesh):
                continue
            image = UsdGeom.Imageable(prim)
            if image.ComputePurpose() == "guide" or image.ComputeVisibility() == "invisible":
                continue
            link = prim
            if name == "robot":  # the rigid body this mesh hangs under
                while link and "PhysicsRigidBodyAPI" not in link.GetAppliedSchemas():
                    link = link.GetParent()
                if not link:
                    continue
            mesh = UsdGeom.Mesh(prim)
            to_link = np.array(cache.GetLocalToWorldTransform(prim))
            if name == "robot":
                to_link = to_link @ np.linalg.inv(np.array(cache.GetLocalToWorldTransform(link)))
            v = np.array(mesh.GetPointsAttr().Get(), float) @ to_link[:3, :3] + to_link[3, :3]  # USD: row vectors
            key = link.GetName() if name == "robot" else "pouch"
            parts.setdefault(key, []).append((v * UsdGeom.GetStageMetersPerUnit(stage), _triangles(mesh)))
        for key, items in parts.items():
            offset = np.cumsum([0] + [len(v) for v, _ in items[:-1]])
            arrays[f"{key}/v"] = np.concatenate([v for v, _ in items]).astype(np.float32)
            arrays[f"{key}/f"] = np.concatenate([f + o for (_, f), o in zip(items, offset)]).astype(np.int32)
    np.savez_compressed(out, **arrays)


def usd_library() -> Path:
    import importlib.util

    root = Path(importlib.util.find_spec("isaacsim").submodule_search_locations[0])
    found = sorted((root / "extscache").glob("omni.usd.libs-*"))
    if not found:
        raise FileNotFoundError(f"{root / 'extscache'}: no omni.usd.libs-*")
    return found[-1]


def meshes(robot: Path, pouch: Path, cache: Path) -> dict[str, tuple[np.ndarray, np.ndarray]]:
    if not cache.is_file() or cache.stat().st_mtime < max(robot.stat().st_mtime, pouch.stat().st_mtime):
        library = usd_library()
        cache.parent.mkdir(parents=True, exist_ok=True)
        partial = cache.with_name(cache.stem + ".partial.npz")
        env = dict(os.environ, PYTHONPATH=str(library), LD_LIBRARY_PATH=":".join(
            [str(library / "bin"), str(library / "lib"), str(Path(sys.prefix) / "lib")]))
        subprocess.run([sys.executable, __file__, str(robot), str(pouch), str(partial)], env=env, check=True)
        partial.replace(cache)
    with np.load(cache) as z:
        return {k[:-2]: (z[k], z[k[:-2] + "/f"]) for k in z.files if k.endswith("/v")}


if __name__ == "__main__":
    _export(*sys.argv[1:4])
