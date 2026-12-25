"""Create the USD files of the scene in var/hdmi_env/assets. The robot files stay outside this repository (proprietary)."""
import hashlib
from pathlib import Path

from pxr import Usd

from hdmi_env.assets import connector, library
from hdmi_env.assets.hand import hand
from hdmi_env.assets.room import room
from hdmi_env.config.load import load
from hdmi_env.config.paths import output, where
from hdmi_env.sensors.fingers import grip_springs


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


def build(second_edge: bool = False) -> dict:
    r, c, look, folder = load("robot"), load("connector"), load("room"), output() / "assets"
    shelf = library.pictures(look["downloads"], folder / "library")
    room(r, shelf, folder / "room.usda")
    connector.plug(c, folder / "plug.usda")
    socket = folder / f"socket{"_edge" * second_edge}.usda"
    connector.socket(c, r["socket_height"] * 1e3, socket, second_edge)
    robot = robot_usd(r)
    springs, centre = grip_springs(r["plug_z"] * 1e3, r["finger_force"] / 2)
    soft = hand(robot, r["side"], springs, centre / 1e3, folder / f"hand_{r["side"]}.usda")
    objects = {n: library.isaac_object(o[0], shelf) for n, o in look["objects"].items()}
    return dict(robot=soft, plug=folder / "plug.usda", socket=socket, room=folder / "room.usda",
                plant=shelf / "plant.usdc", sky=shelf / "room.hdr", objects=objects)


if __name__ == "__main__":
    print(build())
