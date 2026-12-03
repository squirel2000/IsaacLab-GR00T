import json
from types import SimpleNamespace

import numpy as np

from openarm_agent.vla.stops import SignalLog, proprio


def backend(target, pos, z):
    robot = SimpleNamespace(joint_names=['L_index_mcp', 'L_thumb_cmc_pitch'],
                            data=SimpleNamespace(joint_pos_target=np.array([[0., target]]),
                                                 joint_pos=np.array([[0., pos]])))
    return SimpleNamespace(env=SimpleNamespace(scene={'robot': robot}),
                           obs={'robot_obs': {'left_eef_pos': np.array([[.3, .1, z]])}})


class Api:
    def check_quiet(self):
        return {'mug_dz_m': .021, 'mug_tilt_deg': 2., 'subtask': {'mug_placed': False}}


def test_proprio_reads_thumb_gap_and_hand_height():
    assert proprio(backend(.5, .44, .81)) == {'gap': .5 - .44, 'eef_z': .81}


def test_signal_log_never_passes_truth_to_the_rule(tmp_path):
    seen = []
    log = SignalLog(tmp_path / 's.jsonl', Api(), 7)
    log.start('pick')
    assert log(backend(.5, .4, .8), lambda b: seen.append(b) or True) is True
    assert log(backend(.5, .4, .8)) is False
    assert len(seen) == 1 and not hasattr(seen[0], 'check_quiet')
    log.flush()
    rows = [json.loads(line) for line in (tmp_path / 's.jsonl').read_text().splitlines()]
    assert [r['step'] for r in rows] == [0, 1] and rows[0]['segment'] == 'pick' and rows[0]['gt_mug_dz'] == .021


def run(stop, trace):
    """trace: (thumb target - position, hand z) per step; returns the step index the stop fired at, or None."""
    for k, (gap, z) in enumerate(trace):
        if stop(backend(gap, 0., z)):
            return k
    return None


def test_pick_stop_fires_after_lift_from_closing_height():
    from openarm_agent.vla.stops import PickStop
    stop = PickStop(gap_rad=.0445, lift_m=.02, close_steps=3, open_steps=5)
    trace = [(0., .80)] * 4 + [(.06, .80)] * 3 + [(.06, .80 + .005 * k) for k in range(1, 10)]
    assert run(stop, trace) == 4 + 3 + 3 and stop.event == 'lifted' and stop.z_close == .80


def test_pick_stop_ignores_brief_contact_and_reports_release():
    from openarm_agent.vla.stops import PickStop
    stop = PickStop(gap_rad=.0445, lift_m=.02, close_steps=3, open_steps=5)
    trace = [(.06, .80)] * 2 + [(0., .80)] + [(.06, .80)] * 3 + [(0., .81)] * 5
    assert run(stop, trace) == 2 + 1 + 3 + 4 and stop.event == 'released'


def test_release_stop_waits_for_the_vla_grip_then_its_release():
    from openarm_agent.vla.stops import ReleaseStop
    stop = ReleaseStop(gap_rad=.0445, close_steps=3, open_steps=3)
    carry = [(.039, .78)] * 4  # skill grasp pattern: below the threshold, must not count as a release
    grip = [(.11, .77)] * 3
    assert run(stop, carry + grip + [(.11, .76), (0., .76), (0., .76), (.06, .76), (0., .76), (0., .76), (0., .76)]) == 13


def test_object_pose_override_skips_perception_diagnostics():
    from openarm_agent.runtime.robo_api import OBJECT_POSE_OBS_KEYS, with_object_poses
    mug = {'pos': np.array([.3, .2, .6]), 'quat': np.array([1., 0, 0, 0])}
    out = with_object_poses({'scene_obs': {}}, {'mug': mug, '_diag': {'mug': 1}, '_deploy': {}})
    assert list(out['scene_obs']) == [OBJECT_POSE_OBS_KEYS['mug']]
