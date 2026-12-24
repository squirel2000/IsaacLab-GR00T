"""Free pictures and models for the look of the room. Downloaded once, then used from the disk."""
import hashlib
import urllib.request
from pathlib import Path

from pxr import Usd

HOST = "https://dl.polyhaven.org/file/"


def pictures(files: dict, folder: Path) -> Path:
    for name, (url, md5) in files.items():
        target = folder / name
        if target.is_file():
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        request = urllib.request.Request(HOST + url, headers={"User-Agent": "asset-fetch/1.0"})
        data = urllib.request.urlopen(request, timeout=60).read()
        if hashlib.md5(data).hexdigest() != md5:
            raise RuntimeError(f"{url} is not the expected file")
        target.write_bytes(data)
    return folder


def isaac_object(name: str, folder: Path) -> Path:
    """Local copy of a model of the Isaac library in one file, without its physics."""
    copy = folder / Path(name).name
    if not copy.is_file():
        from isaaclab.utils.assets import ISAAC_NUCLEUS_DIR, retrieve_file_path

        stage = Usd.Stage.Open(retrieve_file_path(f"{ISAAC_NUCLEUS_DIR}/{name}", str(folder / "isaac")))
        flat = Usd.Stage.Open(stage.Flatten())
        for p in flat.TraverseAll():
            for api in p.GetAppliedSchemas():
                if "Physics" in api or "Physx" in api:
                    p.RemoveAppliedSchema(api)
        flat.GetRootLayer().Export(str(copy))
    return copy
