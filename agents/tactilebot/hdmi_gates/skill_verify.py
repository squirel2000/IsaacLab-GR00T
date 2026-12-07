"""Truth labels and verification only. Never use these labels as policy inputs."""
import numpy as np
try:
    from .skill_policy import rotation
except ImportError:
    from skill_policy import rotation


def seated(depth_mm, hole_depth_mm, tol=0.5):
    """Legacy centroid-depth label, retained for comparison."""
    return bool(depth_mm >= hole_depth_mm - tol)


def seated_min_tip(min_tip_depth_mm, hole_depth_mm, d_hat_mm, tol=0.15):
    """Floor contact includes the configured IPC gap; all arguments in mm."""
    if not np.isfinite(d_hat_mm) or d_hat_mm < 0:
        raise ValueError("d_hat_mm must be finite and nonnegative")
    return bool(min_tip_depth_mm >= hole_depth_mm - d_hat_mm - tol)


def min_tip_depth(row):
    """Use saved extrema if available; never infer minimum depth from the centroid."""
    if row.get("truth_min_tip_depth_mm") is not None:
        return float(row["truth_min_tip_depth_mm"])
    if row.get("slot_top_z") is not None and row.get("plug_min_z") is not None:
        return float((row["slot_top_z"] - row["plug_min_z"]) * 1000)
    return None


def seated_confirmed(min_tip_depth_mm, hole_depth_mm, d_hat_mm):
    """Additional hold-end measurement; does not replace the .15 mm gate."""
    return seated_min_tip(min_tip_depth_mm, hole_depth_mm, d_hat_mm, tol=0.05)


def withdraw_residual_ready(row):
    """The lowest tip is at least 0.5 mm ABOVE the top, at <=0.5 N."""
    return bool(row['truth_min_tip_depth_mm'] <= -.5 and row['truth_force_N'] <= .5)


def withdraw_residual_metrics(baseline, row, hold_s):
    """Out-of-hole grasp residual, relative to the same pre-push baseline.

    The provisional signed axial <=0.3 mm / SO(3) <0.2 deg test is reporting
    only. It must never be used to choose or repeat a motion.
    """
    R = rotation(baseline['truth_inhand_rotvec_deg']).T @ rotation(row['truth_inhand_rotvec_deg'])
    angle = float(np.rad2deg(np.arccos(np.clip((np.trace(R)-1)/2, -1, 1))))
    delta = np.asarray(row['truth_inhand_offset_mm']) - np.asarray(baseline['truth_inhand_offset_mm'])
    valid = withdraw_residual_ready(row) and hold_s >= .3 - 1e-9
    return dict(residual_axial_out_mm=float(delta[2]), residual_inhand_rot_out_deg=angle,
                residual_offset_out_mm=delta.tolist(), residual_lateral_out_mm=float(np.linalg.norm(delta[:2])),
                residual_out_force_N=float(row['truth_force_N']),
                residual_out_min_tip_depth_mm=float(row['truth_min_tip_depth_mm']),
                residual_out_step=int(row['step']), residual_out_hold_s=float(hold_s),
                withdraw_residual_valid=bool(valid),
                withdraw_provisional_accepted=bool(delta[2] <= .3 and angle < .2) if valid else None)


def correction_metrics(before, after):
    """Whole correction, including lift/translation; rotation is relative SO(3)."""
    R = rotation(before['truth_inhand_rotvec_deg']).T @ rotation(after['truth_inhand_rotvec_deg'])
    angle = float(np.rad2deg(np.arccos(np.clip((np.trace(R)-1)/2, -1, 1))))
    offset = np.asarray(after['truth_inhand_offset_mm']) - np.asarray(before['truth_inhand_offset_mm'])
    xy = float(np.linalg.norm(after['truth_tip_offset_xy_mm']))
    tilt = float(np.linalg.norm(after['truth_rel_tilt_deg']))
    return dict(inhand_rotation_deg=angle, inhand_offset_change_mm=offset.tolist(),
                inhand_offset_change_norm_mm=float(np.linalg.norm(offset)),
                offset_after_mm=xy, tilt_after_deg=tilt,
                edge_accepted=bool(xy <= .2 and tilt <= .15))


def correction_lowload_metrics(rows, corrections):
    """Compare successive low-load references, never loaded jam -> free pose.

    First before = pre-push baseline. Later before = the previous correction's
    post-motion reference. Post windows start at the correction's after step
    and end before re-push/confirmation/unload. Choose the LAST <=2 N row;
    only in-hole corrections may fall back to the minimum-force row.
    """
    rows = list(rows)
    results, previous_window = [], None

    def choose(window, fallback):
        low = [r for r in window if r['truth_force_N'] <= 2.]
        return low[-1] if low else min(window, key=lambda r: r['truth_force_N']) if window and fallback else None

    def reference(row, fallback):
        if row is None:
            return None
        return dict(step=int(row['step']), force_N=float(row['truth_force_N']), phase=row['phase'],
                    minimum_force_fallback=bool(fallback and row['truth_force_N'] > 2.),
                    inhand_rotvec_deg=list(row['truth_inhand_rotvec_deg']),
                    inhand_offset_mm=list(row['truth_inhand_offset_mm']))

    for c in corrections:
        a, b = c['before'], c['after']
        R = rotation(a['truth_inhand_rotvec_deg']).T @ rotation(b['truth_inhand_rotvec_deg'])
        whole = float(np.rad2deg(np.arccos(np.clip((np.trace(R)-1)/2, -1, 1))))
        result = dict(whole_loaded_to_unloaded_deg=whole, inhand_lowload_available=False,
                      inhand_lowload_change_deg=None, inhand_lowload_accepted=False,
                      inhand_lowload_axial_change_mm=None, inhand_lowload_lateral_change_mm=None,
                      inhand_lowload_offset_change_mm=None, inhand_lowload_before=None,
                      inhand_lowload_after=None)
        if not rows or 'step' not in rows[0] or 'step' not in b:
            results.append(result)
            previous_window = None
            continue
        fallback = c['kind'] == 'in_hole'
        before_window = [rows[0]] if previous_window is None else previous_window
        # The first reference is exactly baseline, not a late low-force push row.
        before = choose(before_window, fallback)
        window = []
        for row in rows:
            if row['step'] < b['step']:
                continue
            if row['phase'] in ('push', 'skill_seat_confirm', 'skill_unload', 'lift', 'lift_tail'):
                break
            window.append(row)
        after = choose(window, fallback)
        result.update(inhand_lowload_before=reference(before, fallback),
                      inhand_lowload_after=reference(after, fallback))
        if before is not None and after is not None:
            R = rotation(before['truth_inhand_rotvec_deg']).T @ rotation(after['truth_inhand_rotvec_deg'])
            angle = float(np.rad2deg(np.arccos(np.clip((np.trace(R)-1)/2, -1, 1))))
            delta = np.asarray(after['truth_inhand_offset_mm']) - np.asarray(before['truth_inhand_offset_mm'])
            result.update(inhand_lowload_available=True, inhand_lowload_change_deg=angle,
                          inhand_lowload_accepted=bool(angle < .2),
                          inhand_lowload_offset_change_mm=delta.tolist(),
                          inhand_lowload_axial_change_mm=float(delta[2]),
                          inhand_lowload_lateral_change_mm=float(np.linalg.norm(delta[:2])))
        results.append(result)
        previous_window = window
    return results


def jam_kind(truth_depth_mm, entry_mm=1.5):
    return "in_hole" if truth_depth_mm >= entry_mm else "edge"


def observable_jam_kind(proprio_travel_since_contact_mm, entry_mm=1.5):
    """Observable proxy; compliance/slip can make it disagree with truth."""
    return jam_kind(proprio_travel_since_contact_mm, entry_mm)


def inhand_ok(rows, slip_mm_max=0.3, slip_deg_max=0.5, until_seated=True):
    rows = list(rows)
    if not rows:
        return False, {"max_slip_mm": None, "max_slip_deg": None, "max_axial_slip_mm": None, "checked_rows": 0}
    p0 = np.asarray(rows[0]["truth_inhand_offset_mm"])
    R0 = rotation(rows[0]["truth_inhand_rotvec_deg"])
    mm, deg, axial = [], [], []
    for r in rows:
        if until_seated and r.get("truth_seated", False):
            break
        delta = np.asarray(r["truth_inhand_offset_mm"]) - p0
        mm.append(float(np.linalg.norm(delta)))
        axial.append(float(abs(delta[2])))
        R = R0.T @ rotation(r["truth_inhand_rotvec_deg"])
        deg.append(float(np.rad2deg(np.arccos(np.clip((np.trace(R) - 1) / 2, -1, 1)))))
    stats = {"max_slip_mm": max(mm, default=0.), "max_slip_deg": max(deg, default=0.),
             "max_axial_slip_mm": max(axial, default=0.), "checked_rows": len(mm)}
    return bool(stats["max_slip_mm"] <= slip_mm_max and stats["max_slip_deg"] <= slip_deg_max), stats


def episode_verdict(rows, hole_depth_mm, d_hat_mm=None):
    """Report both labels. Missing minimum-depth/contact evidence gives new outcome None (N/A)."""
    rows = list(rows)
    recorded = {float(r["truth_d_hat_mm"]) for r in rows if r.get("truth_d_hat_mm") is not None}
    if len(recorded) > 1 or (recorded and d_hat_mm is not None and not np.isclose(next(iter(recorded)), d_hat_mm)):
        raise ValueError("conflicting d_hat metadata")
    if d_hat_mm is None and recorded:
        d_hat_mm = next(iter(recorded))
    depths = [min_tip_depth(r) for r in rows]
    available = bool(rows and d_hat_mm is not None and all(d is not None and np.isfinite(d) for d in depths))
    legacy = [seated(r["truth_depth_mm"], hole_depth_mm) for r in rows]
    new = [seated_min_tip(d, hole_depth_mm, d_hat_mm) for d in depths] if available else []
    marked = [dict(r, truth_seated=new[i] if available else legacy[i]) for i, r in enumerate(rows)]
    ok, stats = inhand_ok(marked)
    end = rows[-1] if rows else {}

    def outcome(labels, known):
        # A safety cap still takes precedence over a seating crossing.
        if any(r.get("skill_event") == "cap" for r in rows):
            return "cap"
        if not known:
            return None
        if any(labels):
            return "seated"
        if end.get("skill_event") == "jam":
            return jam_kind(end["truth_depth_mm"]) + "_jam"
        return "timeout"

    return dict(outcome=outcome(new, available), outcome_legacy=outcome(legacy, True),
                seated_new=any(new) if available else None, seated_legacy=any(legacy),
                seating_available=available, d_hat_mm=d_hat_mm, inhand_ok=ok, **stats,
                slip_until_definition="new" if available else "legacy",
                final_depth_mm=end.get("truth_depth_mm"), final_min_tip_depth_mm=depths[-1] if depths else None,
                max_truth_tilt_deg=max((float(np.linalg.norm(r["truth_rel_tilt_deg"])) for r in rows), default=None))


def stalled(rows, window_s=0.5, progress_mm=0.03):
    """High force plus no forward proprio progress over a continuous push window."""
    if len(rows) < 2 or rows[-1]["truth_force_N"] <= 20:
        return False
    end = rows[-1]
    tail = []
    for r in reversed(rows):
        if r["phase"] != "push":
            break
        tail.append(r)
        if end["time_s"] - r["time_s"] >= window_s:
            return bool(all(x["truth_force_N"] > 20 for x in tail) and
                        max(x["truth_proprio_travel_mm"] for x in tail) -
                        min(x["truth_proprio_travel_mm"] for x in tail) < progress_mm)
    return False
