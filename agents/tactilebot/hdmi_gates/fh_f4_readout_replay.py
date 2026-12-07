"""CPU truth audit and T3/T4 shadow evaluation of F-route diagnostics."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess

import joblib
import numpy as np
from scipy.spatial import ConvexHull
from scipy.spatial.transform import Rotation

BUNDLE = Path("s2b/train_v1_pull/train_v1/n119_ft_gbm/bundle.joblib")
EXPECTED_SHA = "3d2ad01200b152a3b86921b3a7b40f777fc2aeb1550f2bde9428d5da3a35e2a2"
BATCHES = ("fh_f2_r7_batch", "fh_f2_r8c_batch", "fh_f2_r8e_batch")
WITHDRAW_PHASES = ("fh_withdraw", "fh_withdraw_hold", "fh_retry_lift",
                   "fh_retry_clearance", "fh_l1_retreat")
REQUIRED_PROPRIO = ("q", "sensor_proprio_travel_mm", "sensor_commanded_travel_mm")
WORLD_WRENCH = "pad_wrench_tared_world_N_Nm"


def pose_rotation(pose):
    return Rotation.from_quat(np.roll(pose[..., 3:], -1, axis=-1))


def attachment_wrench(data):
    """Recover tared, unfiltered Nx2x6 attachment wrenches in world axes."""
    if WORLD_WRENCH in data:
        return data[WORLD_WRENCH]
    hand = pose_rotation(data["hand_world_m_wxyz"])
    tared = data["pad_wrench_hand_N_Nm"] - data["pad_tare_hand_N_Nm"]
    force = np.einsum("nij,npj->npi", hand.as_matrix(), tared[..., :3])
    torque = np.einsum("nij,npj->npi", hand.as_matrix(), tared[..., 3:])
    return np.concatenate((force, torque), axis=-1)


def readout_features(data, window_s=0.5):
    """Adapt the F/T diagnostic columns for the mainline causal feature builder."""
    from skill_s2_dataset import sensor_features

    ticks = data["tick"]
    dt = float(data["dt_s"])
    q, targets = data["q"], data["joint_target_rad"]
    measured, commanded = (data[key] for key in REQUIRED_PROPRIO[1:])
    wrench = attachment_wrench(data)
    if (q.shape != (len(ticks), 7) or targets.shape != q.shape
            or wrench.shape != (len(ticks), 2, 6)
            or measured.shape != ticks.shape or commanded.shape != ticks.shape):
        raise ValueError("invalid F-route readout column shapes")
    # The FT encoder ignores the marker, raw-contact and filtered-wrench slots.
    zero = (0., 0., 0.)
    unused_ft = {f"{kind}_{side}": zero for side in ("left", "right")
                 for kind in ("F", "T", "Ff", "Tf")}
    rows = [dict(unused_ft, step=tick, time_s=tick * dt, q=actual, q_cmd=target,
                 sensor_proprio_travel_mm=travel, sensor_commanded_travel_mm=cmd_travel,
                 Fw_left=ft[0, :3], Tw_left=ft[0, 3:], Fw_right=ft[1, :3], Tw_right=ft[1, 3:])
            for tick, actual, target, travel, cmd_travel, ft in
            zip(ticks, q, targets, measured, commanded, wrench)]
    markers = np.broadcast_to(np.float16(0), (len(ticks), 2, 7, 9, 2))
    features = sensor_features(rows, markers, window_s=window_s)
    starts, ends = features["window_start"], features["window_end"]
    contiguous = ticks[ends - 1] - ticks[starts] == ends - 1 - starts
    features.update(window_start=starts[contiguous], window_end=ends[contiguous])
    return features


def point_depths_mm(data, points_m):
    """Depth is positive into the socket, relative to the saved true rim."""
    hand = data["hand_world_m_wxyz"]
    plug = data["plug_in_hand_m_wxyz"]
    rim = data["socket_world_m_wxyz"]
    hand_r = pose_rotation(hand)
    plug_r = pose_rotation(plug)
    normal = pose_rotation(rim).as_matrix()[:, 2]
    plug_origin = hand[:, :3] + hand_r.apply(plug[:, :3])
    normal_in_plug = (hand_r * plug_r).inv().apply(normal)
    return -1000 * (((plug_origin - rim[:3]) @ normal)[:, None]
                    + normal_in_plug @ points_m.T)


def truth_labels(deepest_mm, hole_depth_mm, d_hat_mm):
    """Mainline S2 labels, with the independent T4 gate's inside condition."""
    return {
        "t3": deepest_mm >= hole_depth_mm - d_hat_mm - 0.15,
        "t4": deepest_mm <= -0.5,
        "t4_inside": deepest_mm > 0,
    }


def load_model(path):
    sha = hashlib.sha256(path.read_bytes()).hexdigest()
    if sha != EXPECTED_SHA:
        raise ValueError(f"unexpected bundle SHA256 {sha}")
    bundle = joblib.load(path)
    if (bundle["schema"], bundle["modality"], bundle["family"]) != ("s2-models-v1", "ft", "gbm"):
        raise ValueError("unexpected model contract")
    splits = {}
    for target in ("t3", "t4"):
        model = bundle["models"][target]
        if model.n_features_in_ != 112:
            raise ValueError(f"unexpected feature count for {target}")
        counts = dict(q=0, q_cmd=0, sensor_proprio_travel_mm=0,
                      sensor_commanded_travel_mm=0, attachment_wrench=0)
        names = ("q",) * 7 + ("q_cmd",) * 7 + REQUIRED_PROPRIO[1:]
        for iteration in model._predictors:
            for tree in iteration:
                for node in tree.nodes:
                    if not node["is_leaf"]:
                        column = int(node["feature_idx"])
                        counts[names[column % 16] if column < 64 else "attachment_wrench"] += 1
        splits[target] = counts
    contract = dict(sha256=sha, training_episodes=len(bundle["training_seeds"]), features=112,
                    window_s=0.5, split_counts=splits)
    return contract, dict(bundle, models={key: bundle["models"][key] for key in ("t3", "t4")})


def model_contract(path):
    return load_model(path)[0]


def log_matches(path, pattern):
    result = subprocess.run(["rg", "--no-heading", "-o", "-e", pattern, str(path)],
                            capture_output=True, text=True)
    if result.returncode > 1:
        raise RuntimeError(result.stderr.strip())
    return result.stdout.splitlines()


def first_tick(ticks, mask):
    found = ticks[mask]
    return int(found[0]) if found.size else None


def shadow_scores(data, bundle, labels, withdraw, seat=()):
    from skill_s2_train import bundle_predict

    features = readout_features(data)
    ends = features["window_end"] - 1
    if not ends.size:
        return None
    predictions = bundle_predict(bundle, features)
    t3, t4 = (predictions[key].astype(bool) for key in ("t3", "t4"))
    seated, clear, inside = (labels[key][ends] for key in ("t3", "t4", "t4_inside"))
    t4_truth_first = first_tick(data["tick"], withdraw & labels["t4"])
    withdraw = withdraw[ends]
    force_norm = np.linalg.norm(attachment_wrench(data)[ends, :, :3].sum(axis=1), axis=1)
    t4_gated = t4 & (force_norm <= 2.)
    ticks = data["tick"][ends]
    t3_first = first_tick(ticks, t3)
    t4_first = first_tick(ticks, withdraw & t4)
    t4_gated_first = first_tick(ticks, withdraw & t4_gated)
    dt = float(data["dt_s"])

    def offset(predicted, truth):
        return (predicted - truth) * dt if predicted is not None and truth is not None else None

    return dict(
        scored_ticks=int(ends.size), t3_positive_ticks=int(seated.sum()),
        t3_negative_ticks=int((~seated).sum()), t3_true_positive=int((t3 & seated).sum()),
        t3_false_seated=int((t3 & ~seated).sum()), t3_first_prediction_tick=t3_first,
        t3_minus_truth_s=offset(t3_first, first_tick(data["tick"], labels["t3"])),
        t3_minus_seat_check_s=offset(t3_first, seat[0] if seat else None),
        t4_scored_withdraw_ticks=int(withdraw.sum()), t4_inside_ticks=int((withdraw & inside).sum()),
        t4_clear_ticks=int((withdraw & clear).sum()),
        t4_false_clear_inside=int((withdraw & inside & t4).sum()),
        t4_missed_clear=int((withdraw & clear & ~t4).sum()),
        t4_gated_false_clear_inside=int((withdraw & inside & t4_gated).sum()),
        t4_gated_missed_clear=int((withdraw & clear & ~t4_gated).sum()),
        t4_first_prediction_tick=t4_first, t4_first_force_gated_tick=t4_gated_first,
        t4_minus_truth_s=offset(t4_first, t4_truth_first),
        t4_gated_minus_truth_s=offset(t4_gated_first, t4_truth_first),
    )


def score_trace(data, bundle, deepest, hole_depth_mm, d_hat_mm, phases, seat=()):
    labels = truth_labels(deepest, hole_depth_mm, d_hat_mm)
    withdraw = np.isin(phases, WITHDRAW_PHASES)
    score = None
    if all(key in data for key in (*REQUIRED_PROPRIO, "joint_target_rad")):
        score = shadow_scores(data, bundle, labels, withdraw, seat)
    return labels, withdraw, score


def episode_audit(attempt, root, hull, hole_depth_mm, bundle):
    directory = attempt / "vision_entry_s1"
    diagnostic = directory / "diagnostic.npz"
    result_path = attempt / "results.json"
    artifacts = sorted(str(p.relative_to(attempt)) for pattern in
                       ("recorder*", "*marker*.npz", "rotation.npz")
                       for p in attempt.rglob(pattern) if p.is_file())
    seat = [int(line.rsplit("=", 1)[1]) for line in
            log_matches(attempt / "run.log", r"\[vision_entry\] seat_check seated step=[0-9]+")]
    row = dict(path=str(attempt.relative_to(root)), seat_check_ticks=seat, artifacts=artifacts)
    if not diagnostic.is_file() or not result_path.is_file():
        return dict(row, missing=[p.name for p in (diagnostic, result_path) if not p.is_file()])

    result, = json.loads(result_path.read_text())
    d_hats = set(log_matches(attempt / "run.log", r"d_hat=[0-9.]+(?:[eE][+-]?[0-9]+)?"))
    setting, = d_hats
    d_hat_mm = 1000 * float(setting.split("=")[1])
    with np.load(diagnostic, allow_pickle=False) as data:
        keys = data.files
        ticks = data["tick"]
        if np.any(np.diff(ticks) <= 0):
            raise ValueError(f"unordered ticks in {diagnostic}")
        dt = float(data["dt_s"])
        phases = data["phase_names"][data["phase"]]
        deepest = point_depths_mm(data, hull).max(axis=1)
        if "d_hat_mm" in data:
            d_hat_mm = float(data["d_hat_mm"])
        labels, withdraw, score = score_trace(data, bundle, deepest, hole_depth_mm, d_hat_mm, phases, seat)
        t3_tick = first_tick(ticks, labels["t3"])
        seat_sample = ticks == (seat[0] if seat else ticks[-1])
        recorded_depth = float(result["truth_depth_mm"])
        f_depth = point_depths_mm(data, data["plug_tip_points_m"]).min(axis=1)[seat_sample]
        wrench = attachment_wrench(data)
        return dict(
            row, diagnostic_keys=keys, missing_proprio=sorted(set(REQUIRED_PROPRIO) - set(keys)),
            rotation_keys=rotation_keys(directory / "rotation.npz"),
            dt_s=dt, d_hat_mm=d_hat_mm, ticks=len(ticks), missing_interior_ticks=int(np.sum(np.diff(ticks) - 1)),
            attachment_wrench_finite=bool(np.isfinite(wrench).all()),
            outcome=result["outcome"], reported_truth_seated=result["truth_seated"],
            reported_truth_depth_mm=recorded_depth,
            f_depth_at_summary_tick_mm=float(f_depth[0]) if f_depth.size else None,
            t3_truth_ticks=int(labels["t3"].sum()), t3_first_truth_tick=t3_tick,
            seat_check_minus_t3_truth_s=(seat[0] - t3_tick) * dt if seat and t3_tick is not None else None,
            withdraw_ticks=int(withdraw.sum()), withdraw_phases=sorted(set(phases[withdraw])),
            t4_truth_clear_ticks=int((withdraw & labels["t4"]).sum()),
            t4_truth_inside_ticks=int((withdraw & labels["t4_inside"]).sum()),
            t4_first_truth_clear_tick=first_tick(ticks, withdraw & labels["t4"]),
            shadow=score,
        )


def rotation_keys(path):
    if not path.is_file():
        return []
    with np.load(path, allow_pickle=False) as data:
        return data.files


def shadow_trace(path, hull, hole_depth_mm, bundle):
    log = path.parent.parent / "run.log"
    single_seed = len(list(path.parent.parent.glob("vision_entry_s*"))) == 1
    seat = [int(line.rsplit("=", 1)[1]) for line in
            log_matches(log, r"\[vision_entry\] seat_check seated step=[0-9]+")] if single_seed and log.is_file() else []
    with np.load(path, allow_pickle=False) as data:
        deepest = point_depths_mm(data, hull).max(axis=1)
        phases = data["phase_names"][data["phase"]]
        _, _, score = score_trace(data, bundle, deepest, hole_depth_mm, float(data["d_hat_mm"]), phases, seat)
        return dict(path=str(path), ticks=len(phases), seat_check_ticks=seat,
                    travel_reference_tick=int(data["travel_reference_tick"]),
                    shadow=score)


def shadow_summary(batches):
    scores = [row["shadow"] for rows in batches.values() for row in rows if row.get("shadow") is not None]

    def count(key):
        return sum(row[key] for row in scores)

    def rate(numerator, denominator):
        n = count(denominator)
        return count(numerator) / n if n else None

    recall = rate("t3_true_positive", "t3_positive_ticks")
    false_seated = rate("t3_false_seated", "t3_negative_ticks")
    t3_gate = "NOT EVALUABLE" if recall is None or false_seated is None else (
        "PASS" if recall >= .99 and false_seated <= .01 else "FAIL")
    t4_inside = count("t4_inside_ticks")
    t4_false = count("t4_false_clear_inside")
    t4_gate = "NOT EVALUABLE" if not t4_inside else ("FAIL" if t4_false else "PASS")
    return dict(predictions_evaluated=count("scored_ticks"), scored_episodes=len(scores),
                t3=dict(gate=t3_gate, recall=recall, false_seated_rate=false_seated,
                        episodes_with_false_seated=sum(row["t3_false_seated"] > 0 for row in scores)),
                t4=dict(gate=t4_gate, inside_ticks=t4_inside, clear_ticks=count("t4_clear_ticks"),
                        false_clear_inside=t4_false if t4_inside else None,
                        missed_clear=count("t4_missed_clear") if count("t4_clear_ticks") else None,
                        force_gated_false_clear_inside=count("t4_gated_false_clear_inside") if t4_inside else None,
                        force_gated_missed_clear=rate("t4_gated_missed_clear", "t4_clear_ticks")))


def audit(root, shadow_batches=()):
    model, bundle = load_model(root / BUNDLE)
    assets = json.loads((root / "s1c_asset_geometry.json").read_text())
    slot = np.array(assets["HDMISlot"][0]["surface_points"])
    plug = np.array(assets["HDMI"][0]["surface_points"])
    inner = slot[(abs(slot[:, 0]) < 0.003) & (abs(slot[:, 1]) < 0.006), 2]
    hole_depth_mm = 1000 * (slot[:, 2].max() - inner[inner > inner.min() + 0.001].min())
    hull = plug[ConvexHull(plug).vertices]
    batches = {}
    if shadow_batches:
        for batch in shadow_batches:
            paths = sorted(batch.rglob("diagnostic.npz"))
            if not paths:
                raise ValueError(f"no diagnostic.npz under {batch}")
            batches[str(batch)] = [shadow_trace(path, hull, hole_depth_mm, bundle) for path in paths]
        return dict(model=model, hole_depth_mm=hole_depth_mm, batches=batches, **shadow_summary(batches))

    for batch in BATCHES:
        attempts = sorted((root / batch).glob("*/attempt1"))
        if batch == BATCHES[-1]:
            attempts = [root / "fh_f2_r8e_rerun" / p.parent.name / p.name
                        if p.parent.name == "o0.5_d270_t0" else p for p in attempts]
        batches[batch] = [episode_audit(p, root, hull, hole_depth_mm, bundle) for p in attempts]
    return dict(model=model, hole_depth_mm=hole_depth_mm, batches=batches,
                **shadow_summary(batches))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("var/hdmi_gates/skill"))
    parser.add_argument("--batch", type=Path, action="append", default=[],
                        help="scan a new run or batch for diagnostic.npz (repeatable)")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output.write_text(json.dumps(audit(args.root, args.batch), indent=2, allow_nan=False) + "\n")


if __name__ == "__main__":
    main()
