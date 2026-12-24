"""Make the hand templates of perception.in_hand from recorded wrist views of the closed, empty hand.

    python -m openarm_agent.verify.wrist_template <pouch> <capture.npz> <capture.npz> ...

<pouch> names the grasp (m2_qlatch, sata_cable, tie_bag). A capture holds wrist_depth and joint_pos (26 joints, runner
--perception_dump). The views must differ (move the arm), or the background is taken for the hand. The grip point is the
middle between the thumb and index pads, from the joints and the camera's mount on the embodiment card.
"""

from __future__ import annotations

import sys

import numpy as np

from openarm_agent.perception.in_hand import hand_depth, save_template
from openarm_agent.verify.packing_cameras import RobotFK, card_camera
from openarm_agent.verify.pad_clearance import PADS


def grip_point(joints26, camera: str = "right_wrist") -> np.ndarray:
    """Middle between the thumb and index pads in the wrist camera's frame [m]."""
    cam = card_camera(camera)
    links = RobotFK().links(joints26, [PADS["thumb"][0], PADS["index"][0], cam.parent])
    world_to_cam = np.linalg.inv(links[cam.parent] @ cam.in_parent)
    pads = [(world_to_cam @ links[link] @ np.r_[centre, 1.0])[:3] for link, _, centre in (PADS["thumb"], PADS["index"])]
    return np.mean(pads, axis=0)


def main(argv: list[str]) -> int:
    if len(argv) < 4:
        print(__doc__)
        return 2
    pouch, views = argv[0], [np.load(p) for p in argv[1:]]
    depth, grip = hand_depth([v["wrist_depth"] for v in views]), grip_point(views[-1]["joint_pos"])
    save_template(pouch, depth, grip)
    print(f"{pouch}: hand {int((depth > 0).sum())} px from {len(views)} views, grip point {np.round(grip * 100, 1)} cm")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
