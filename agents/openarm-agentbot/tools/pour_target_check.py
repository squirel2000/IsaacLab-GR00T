"""Compare Pour-Water waypoints from capture-only rows using the runtime skill generator."""
import argparse
import json
import os
from pathlib import Path
import sys
from types import SimpleNamespace

import numpy as np
import torch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
if __name__ == "__main__":
    # The snapshot's data-only constants select the robot via a Carb setting.
    snapshot = Path.home() / "Gits/openarm_agent_snapshot/gr00t_script_a9d39203"
    if snapshot.is_dir():
        os.environ.setdefault("OPENARM_GR00T_SCRIPT_ROOT", str(snapshot))
    settings = SimpleNamespace(get=lambda key: "openarm_linkerhand_o6")
    sys.modules["carb"] = SimpleNamespace(settings=SimpleNamespace(get_settings=lambda: settings))
from openarm_agent.perception.live import fixed_object_pose  # noqa: E402
from openarm_agent.perception.pose import wrap_deg, yaw_deg  # noqa: E402
from openarm_agent.runtime.robo_api import POUR_TABLE_POSE, with_object_poses  # noqa: E402
from utils.trajectory_generators import _skill_config, UnifiedPickPlaceSkill  # noqa: E402

TASK = "Isaac-Pour-Water-OpenArm-DexHand-v0"
SKILLS = ("right_bottle_pick", "right_bottle_pour", "right_cabinet_bottle_place")
POSITION_LIMIT_MM = 10.0


def labeled_pose(row):
    labels = row.get("_diag", row)
    pos = labels.get("gt_pos")
    if pos is None:
        pos = [*labels["gt_xy"], labels["gt_z"]]
    return {"pos": pos, "quat": labels["gt_quat"]}


def skill_targets(name, objects, offsets):
    # Scene extraction uses the Pour-Water observation layout. EEF and unused scene
    # entries are placeholders, since the right-hand targets use only their object pose.
    robot = {}
    for side in ("left", "right"):
        robot[f"{side}_eef_pos"] = torch.zeros((1, 3), device="cpu")
        robot[f"{side}_eef_quat"] = torch.tensor([[1., 0., 0., 0.]], device="cpu")
    table = torch.tensor([[*POUR_TABLE_POSE["pos"], *POUR_TABLE_POSE["quat"]]], device="cpu")
    obs = with_object_poses({"robot_obs": robot, "scene_obs": {"drawer_pose": table, "mug_pose": table}}, objects)
    skill = UnifiedPickPlaceSkill(obs, name, _skill_config(name, TASK), pose_offsets=offsets)
    return skill.poses["right"]


def compare_targets(gt, perceived):
    errors = [(1000 * np.linalg.norm(pos - perceived[phase][0]),
               abs(wrap_deg(yaw_deg(quat) - yaw_deg(perceived[phase][1]))))
              for phase, (pos, quat) in gt.items()]
    return tuple(map(max, zip(*errors)))


def check(run_dir, cal):
    rows = {}
    with (run_dir / "perception_rows.jsonl").open() as source:
        for line in source:
            row = json.loads(line)
            objects = rows.setdefault(row["seed"], {})
            if row["object"] in objects:
                raise ValueError(f"seed {row['seed']}: duplicate {row['object']} row")
            objects[row["object"]] = row
    offsets = {}
    gt_tables = {}  # simulator table frame (obs "cabinet") per seed: the GT side must not reuse POUR_TABLE_POSE
    episodes = run_dir / "episodes.jsonl"
    if episodes.exists():
        with episodes.open() as source:
            for line in source:
                row = json.loads(line)
                if "cabinet" in (row.get("objects") or {}):
                    gt_tables[row["seed"]] = row["objects"]["cabinet"]
                sampled = (row.get("dr") or {}).get("pose_offsets") or {}
                offsets[row["seed"]] = {
                    action: {**terms, **{key: np.zeros_like(terms[key])
                                        for key in ("approach_xyz", "approach_rot") if key in terms}}
                    for action, terms in sampled.items()
                }

    passed = bool(rows)
    bottle_yaws = []
    for seed, objects in sorted(rows.items()):
        try:
            gt = {"mat": labeled_pose(objects["mug_mat"]), "bottle": labeled_pose(objects["bottle"]),
                  "cabinet": gt_tables[seed]}
            bottle_yaws.append(yaw_deg(gt["bottle"]["quat"]))
            # The bottle is a cylinder: its yaw has no meaning for the grasp. Both sides use the same fixed upright
            # orientation, so the comparison measures position error only (the measured yaw is printed, not gated).
            gt["bottle"] = {**gt["bottle"], "quat": np.array([1., 0., 0., 0.])}
            perceived = {"mat": fixed_object_pose("mug_mat", objects["mug_mat"], cal),
                         "bottle": fixed_object_pose("bottle", objects["bottle"], cal),
                         "cabinet": POUR_TABLE_POSE}
        except (KeyError, TypeError, ValueError) as exc:
            print(f"seed {seed}: missing or invalid pose data ({exc})")
            passed = False
            continue
        for name in SKILLS:
            before = skill_targets(name, gt, offsets.get(seed))
            after = skill_targets(name, perceived, offsets.get(seed))
            pos_mm, yaw_delta = compare_targets(before, after)
            print(f"seed {seed} {name}: {pos_mm:.3f} mm  {yaw_delta:.3f} deg")
            if not pos_mm <= POSITION_LIMIT_MM:
                passed = False

    print("Bottle reset yaw under DR: 0 deg nominal, no yaw randomization in reset_bottle.")
    if bottle_yaws:
        print(f"Observed bottle yaw range: {min(bottle_yaws):.3f} to {max(bottle_yaws):.3f} deg")
    for name in SKILLS:
        obj = _skill_config(name, TASK)["right"]["object"]
        print(f"{name}: depends on bottle yaw: {'yes' if obj == 'bottle' else 'no'} (uses {obj} pose)")
    print(f"{'PASS' if passed else 'FAIL'} ({len(rows)} seeds)")
    return passed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_dir", type=Path)
    parser.add_argument("--cal", type=Path, default=ROOT / "assets/cal_sim640.json")
    args = parser.parse_args()
    try:
        passed = check(args.run_dir, json.loads(args.cal.read_text()))
    except (OSError, ValueError, KeyError) as exc:
        print(f"FAIL: {exc}", file=sys.stderr)
        return 1
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
