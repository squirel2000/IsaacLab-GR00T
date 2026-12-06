"""Preview collector actions with a CPU Pink drive that approximates the sim IK.

The preview models joint tracking and static hand-to-mug clearance. It does
not simulate contact dynamics, other obstacles, or motion of the mug.
"""

from copy import copy
import time

import numpy as np

from openarm_agent.runtime.results import CallResult


def _actions(api, legs, continuation, settle_steps):
    # The snapshot player rebinds its waypoint, trajectory, and tracking fields
    # during planning. A shallow copy isolates those fields and shares the env.
    player = copy(api.player)
    actions = []
    for _, waypoints in legs:
        planned = api._plan_actions(player, waypoints, continuation)
        actions.extend(api._with_settle(planned, settle_steps))
    return actions


def _joint_state(backend):
    try:
        data = backend.env.scene["robot"].data
        q = data.joint_pos[0].cpu().numpy()
        return dict(zip(data.joint_names, q, strict=True))
    except (AttributeError, KeyError, TypeError):
        return {}


def _mug_position(api, objects):
    if objects and objects.get("mug") is not None:
        return np.asarray(objects["mug"]["pos"], float)
    # Do not trigger a live perception capture or consult scene truth in deploy mode.
    if api.pose_source is not None or getattr(api, "deploy_verifiers", False):
        return None
    scene = api.backend.obs.get("scene_obs", {})
    key = "mug_pose" if "mug_pose" in scene else "target_mug_pose"
    pose = scene.get(key)
    return pose[0].cpu().numpy()[:3] if pose is not None else None


def preview(api, call, args, legs, side, final, t0, *, continuation=False, settle_steps=None, objects=None):
    actions = _actions(api, legs, continuation, settle_steps)
    positions = _joint_state(api.backend)
    result = dict(reachable=None, pos_err_m=None, rot_err_deg=None, steps=len(actions),
                  joint_limit_hits=[], solve_failures=0, min_clearance_m=None)
    warnings = []
    if positions:
        from openarm_agent.graph.edit.kinematics import ARM_JOINTS, HAND_JOINTS, KinematicBackend
        from openarm_agent.verify.deploy_verifiers import MUG_TOP_ROOT_M

        if set(ARM_JOINTS) <= positions.keys():
            model = KinematicBackend()
            model.seed_joints(positions)
            mug = _mug_position(api, objects)
            model.configure_motion_check(side, mug, MUG_TOP_ROOT_M)
            hand_names = api.player.pink_hand_joint_names
            indices = [14 + hand_names.index(name) for name in HAND_JOINTS]
            for action in actions:
                model.step(np.concatenate((action[:14], action[indices])))
            measured = api._read_eef(model)
            error = api._pose_error(side, measured, final)
            result.update(reachable=error["reached"] and not model.solve_failures,
                          pos_err_m=error["pos_err_m"], rot_err_deg=error["rot_err_deg"],
                          joint_limit_hits=sorted({name for name, _ in model.joint_limit_hits}),
                          solve_failures=model.solve_failures,
                          min_clearance_m=model.min_clearance_m if mug is not None else None)
        else:
            warnings.append("incomplete arm joint state: kinematic check skipped")
    else:
        warnings.append("no joint state: kinematic check skipped")
    result = CallResult(result, call=call, ok=result["reachable"] is True, warnings=warnings)
    api.log.call(call, {**args, "dry_run": True}, result, time.monotonic() - t0, 0)
    return result
