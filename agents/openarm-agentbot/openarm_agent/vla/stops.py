"""M1-5: per-step signals for the hybrid VLA segments (pick -> handoff, place -> release).

The VLA drives the left hand by joint targets, so the M1-3 thumb gap (L_thumb_cmc_pitch target - position) and
the FK hand height are available at every step. SignalLog records them; the gt_* fields are simulator truth for
calibrating and auditing the rule only, and no decision reads them.
"""
import json

import numpy as np

THUMB = 'L_thumb_cmc_pitch'


def proprio(backend) -> dict:
    """Left thumb gap (rad) and left EEF height (m) from joint targets/positions and FK. No object state."""
    robot = backend.env.scene['robot']
    i = list(robot.joint_names).index(THUMB)
    gap = float(robot.data.joint_pos_target[0, i].item() - robot.data.joint_pos[0, i].item())
    z = float(backend.obs['robot_obs']['left_eef_pos'][0, 2].item())
    return {'gap': gap, 'eef_z': z}


class PickStop:
    """Deployable stop for the VLA pick segment, from proprio only.

    closed: thumb gap >= gap_rad for close_steps in a row (the thumb is blocked by the mug; z_close = hand height then).
    lifted: still closed and the hand rose lift_m above z_close -> stop, hand over to the skill carry.
    released: the gap fell below gap_rad for open_steps after closing (the VLA let go) -> stop.
    """

    def __init__(self, gap_rad, lift_m, close_steps, open_steps):
        self.gap_rad, self.lift_m, self.close_steps, self.open_steps = gap_rad, lift_m, close_steps, open_steps
        self.z_close, self.event = None, None
        self._closed_run = self._open_run = 0

    def __call__(self, backend):
        s = proprio(backend)
        held = s['gap'] >= self.gap_rad
        self._closed_run = self._closed_run + 1 if held else 0
        self._open_run = 0 if held else self._open_run + 1
        if self.z_close is None:
            if self._closed_run >= self.close_steps:
                self.z_close = s['eef_z']
            return False
        if held and s['eef_z'] - self.z_close >= self.lift_m:
            self.event = 'lifted'
        elif self._open_run >= self.open_steps:
            self.event = 'released'
        return self.event is not None


class ReleaseStop:
    """Deployable stop for the VLA place segment: the VLA re-grips, then opens.

    During the skill carry the thumb follows the skill's grasp pattern (gap 0.03-0.045 on m15_gt), so the gap is
    below gap_rad at the segment start; the VLA's own grip (gap >= gap_rad for close_steps) must come first, then
    the release (gap < gap_rad for open_steps). m15_gt seed 31 dropped the mug before this segment: the VLA
    re-picked it, so the same rule then waits for that grip's release.
    """

    def __init__(self, gap_rad, close_steps, open_steps):
        self.gap_rad, self.close_steps, self.open_steps = gap_rad, close_steps, open_steps
        self.gripped, self.event = False, None
        self._closed_run = self._open_run = 0

    def __call__(self, backend):
        held = proprio(backend)['gap'] >= self.gap_rad
        self._closed_run = self._closed_run + 1 if held else 0
        self._open_run = 0 if held else self._open_run + 1
        self.gripped = self.gripped or self._closed_run >= self.close_steps
        if self.gripped and self._open_run >= self.open_steps:
            self.event = 'released'
        return self.event is not None


class SignalLog:
    """Wraps a segment's stop rule: logs proprio (+ diagnostic truth) at every step, then asks the rule."""

    def __init__(self, path, api, seed):
        self._path, self._api, self._seed = path, api, seed
        self.rows = []
        self.segment = None

    def start(self, segment):
        self.segment, self._step = segment, 0

    def __call__(self, backend, rule=None):
        row = {'seed': self._seed, 'segment': self.segment, 'step': self._step, **proprio(backend)}
        self._step += 1
        c = self._api.check_quiet()  # diagnostic only: written to the log, never passed to rule
        row.update(gt_mug_dz=c['mug_dz_m'], gt_mug_tilt=c['mug_tilt_deg'], gt_placed=c['subtask']['mug_placed'])
        self.rows.append(row)
        return bool(rule(backend)) if rule is not None else False

    def flush(self):
        if self._path is None or not self.rows:
            return
        with open(self._path, 'a') as f:
            for row in self.rows:
                f.write(json.dumps(row, default=float) + '\n')
        self.rows = []
