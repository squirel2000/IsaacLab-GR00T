"""Bounded privileged positioning for the S2 barrier-floor diagnostic only."""
import numpy as np


def position(truth, move, rotate, mid_depth_mm, rounds=4):
    """Re-measure after each command: seated preload makes a single backoff inaccurate.

    Callbacks accept hole-frame translation [mm] and tilt correction [deg].
    This never runs in the insertion controller or during the subsequent fixed hold.
    """
    history = []
    for _ in range(rounds):
        now = truth()
        # First remove axial seat preload before asking for an in-hole rotation.
        if abs(now['truth_min_tip_depth_mm']-mid_depth_mm) > .05:
            out = move(np.array([0., 0., now['truth_min_tip_depth_mm']-mid_depth_mm]))
            if out == 'cap':
                return out, history
        now = truth()
        tilt = np.asarray(now['truth_rel_tilt_deg'], float)
        if np.linalg.norm(tilt) > .05:
            correction = -tilt * min(1., 1./np.linalg.norm(tilt))
            out = rotate(correction)
            if out == 'cap':
                return out, history
        now = truth()
        xy = np.asarray(now['truth_tip_offset_xy_mm'], float)
        out = move(np.r_[-xy, now['truth_min_tip_depth_mm']-mid_depth_mm])
        if out == 'cap':
            return out, history
        end = truth()
        history.append(end)
        if (abs(end['truth_min_tip_depth_mm']-mid_depth_mm) <= .05 and
                np.linalg.norm(end['truth_tip_offset_xy_mm']) <= .05 and
                np.linalg.norm(end['truth_rel_tilt_deg']) <= .1):
            return 'done', history
    return 'positioning_incomplete', history


def save_readout(path, rows, marker_log, metadata):
    """Persist the hold immediately, independently of later unload/cleanup."""
    import json
    from pathlib import Path
    start, end = metadata['start_row'], metadata['end_row']
    if end <= start:
        return None
    if not np.array_equal(marker_log.steps, [r['step'] for r in rows]):
        raise ValueError('floor marker/trace alignment mismatch')
    hold = rows[start:end]
    arrays = {key: np.asarray([r[key] for r in hold], dtype=np.float32) for key in
              ['F_left', 'T_left', 'Fw_left', 'Tw_left', 'Ff_left', 'Tf_left',
               'F_right', 'T_right', 'Fw_right', 'Tw_right', 'Ff_right', 'Tf_right',
               'q_cmd', 'truth_commanded_travel_mm', 'truth_min_tip_depth_mm',
               'truth_tip_offset_xy_mm', 'truth_rel_tilt_deg']}
    path = Path(path)
    with path.open('xb') as f:
        np.savez_compressed(f, step=np.asarray(marker_log.steps[start:end], dtype=np.int64),
            time_s=np.asarray([r['time_s'] for r in hold]),
            displacement=np.asarray(marker_log.fields[start:end], dtype=np.float16),
            metadata_json=json.dumps(metadata, default=lambda x: x.item()), marker_units='pixel',
            schema='s2-barrier-floor-v1', **arrays)
    return path.name
