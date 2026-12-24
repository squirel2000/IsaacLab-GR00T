"""Create the USD files of the scene in var/hdmi_env/assets. The robot files stay outside this repository (proprietary)."""
import hashlib
from pathlib import Path

from pxr import Usd

from hdmi_env.assets import connector, library
from hdmi_env.assets.room import room
from hdmi_env.config.load import load
from hdmi_env.config.paths import output, where


def robot_usd(r: dict) -> Path:
    """Flattened copy of the supplied robot: Newton refuses the original because 12 frames refer to missing visuals."""
    source = where("tianji_gripper") / r["usd"]
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    if digest != r["usd_sha256"]:
        raise RuntimeError(f"{source} has changed (sha256 {digest}); check it and update config/robot.yaml")
    copy = output() / "assets" / f"robot_{digest[:8]}.usd"
    if not copy.is_file():
        copy.parent.mkdir(parents=True, exist_ok=True)
        part = copy.with_name("part.usd")
        Usd.Stage.Open(str(source)).Flatten().Export(str(part))
        part.rename(copy)
    return copy


def build() -> dict:
    r, c, look, folder = load("robot"), load("connector"), load("room"), output() / "assets"
    shelf = library.pictures(look["downloads"], folder / "library")
    room(r, shelf, folder / "room.usda")
    connector.plug(c, folder / "plug.usda")
    connector.socket(c, r["socket_height"] * 1e3, folder / "socket.usda")
    objects = {n: library.isaac_object(o[0], shelf) for n, o in look["objects"].items()}
    return dict(robot=robot_usd(r), plug=folder / "plug.usda", socket=folder / "socket.usda", room=folder / "room.usda",
                plant=shelf / "plant.usdc", sky=shelf / "room.hdr", objects=objects)


if __name__ == "__main__":
    print(build())
