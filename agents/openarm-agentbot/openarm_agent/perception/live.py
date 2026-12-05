"""Phase 4: ZED 2i + SAM3 pose estimates inside the episode (instead of ground truth + a synthetic error).

Each call captures the head stereo pair, adds ZED 2i depth noise to the left depth, segments the mug and the mat
with SAM3 (HTTP server) and estimates their poses (perception.estimate_object, then the one-time
calibration constants of this camera). z and tilt come from the known table/asset geometry (the simulator's z and
upright quaternion); xy and the mug's handle yaw come from perception. GUI-only like the rest.
"""

import numpy as np
from scipy.spatial.transform import Rotation

from openarm_agent.perception import pose as P

# perception name -> name the skills / obs use
OBS_NAME = {"mug": "mug", "mug_mat": "mat", "bottle": "bottle"}
MUG_AND_MAT = ("mug", "mug_mat")
BOTTLE_CYL = {"prompt": P.SAM3_PROMPTS["bottle"], "fit": "circle",
              "root_below_top_m": .075, "yaw_deg": 0., "bias_xy_m": [0., 0.]}


def fixed_object_pose(name, row, cal):
    """Deploy pose for the mat or bottle, using known geometry and the live fit."""
    if name == "bottle":
        xy = np.asarray(row["est_xy"]) - BOTTLE_CYL["bias_xy_m"]
        z = row["z_top"] - BOTTLE_CYL["root_below_top_m"]
        half_yaw = np.deg2rad(BOTTLE_CYL["yaw_deg"]) / 2
    else:
        xy = np.asarray(row["est_xy"]) - cal[name]["bias_xy_m"]
        z = .600
        half_yaw = 0.
    return {"pos": np.r_[xy, z], "quat": np.array([np.cos(half_yaw), 0., 0., np.sin(half_yaw)])}


def calibrate(rows: list[dict]) -> dict:
    """Constants from raw estimate rows ({object, est_xy, gt_xy, handle_yaw_deg?, gt_yaw_deg}): mean xy bias per
    object and the mug's mean handle-yaw offset."""
    cal = {}
    for name in MUG_AND_MAT:
        ok = [r for r in rows if r["object"] == name and "est_xy" in r]
        entry = {"n": len(ok), "bias_xy_m": (np.mean([np.subtract(r["est_xy"], r["gt_xy"]) for r in ok], axis=0).tolist()
                                             if ok else [0.0, 0.0])}
        yaw = [P.wrap_deg(r["handle_yaw_deg"] - r["gt_yaw_deg"]) for r in ok if "handle_yaw_deg" in r]
        if yaw:
            entry["handle_offset_deg"] = float(np.degrees(np.angle(np.mean(np.exp(1j * np.radians(yaw))))))
        cal[name] = entry
    return cal


class LivePerception:
    def __init__(self, backend, sam3, cal: dict | None = None, rng_seed: int = 0, debug_perception=None, mug_prompt_fallback=False, deploy_verifiers=False):
        self.deploy_verifiers = deploy_verifiers
        self.backend = backend
        self.sam3 = sam3
        self.cal = cal
        self.rng = np.random.default_rng(rng_seed)
        self.calls = 0
        self.debug_perception = debug_perception
        self.debug_context = {}
        self.mug_prompt_fallback = mug_prompt_fallback
        self.audit_dir = None
        self.reset_references()

    def reset_references(self):
        self.mug_radius = float((self.cal or {}).get('mug', {}).get('radius_m', .035))
        self.centres = {}
        self.geometry = {}
        self.events = []
        self.camera_position = None

    def clearance_geometry(self):
        # Mug centre and visible top come from the most recent accepted depth fit, never GT z.
        position = self.geometry.get('mug')
        if position is None or self.camera_position is None:
            raise ValueError('no perceived clearance geometry')
        return self.camera_position.copy(), position.copy()

    def raw(self, names=MUG_AND_MAT) -> tuple[list[dict], dict]:
        """One capture: per-object raw rows (estimate vs ground truth) and the capture itself."""
        cap = self.backend.capture_perception()
        self.camera_position = np.asarray(cap["left_pos_w"], float).copy()
        fx = float(cap["left_K"][0, 0])
        baseline = float(np.linalg.norm(cap["left_pos_w"] - cap["right_pos_w"]))
        depth = P.stereo_depth_noise(cap["left_depth"], fx, self.rng, baseline=baseline)
        rows = []
        details = []
        for name in names:
            mask, info = self.sam3.segment(cap["left_rgb"], P.SAM3_PROMPTS[name])
            prompt = P.SAM3_PROMPTS[name]
            fallback = name == 'mug' and mask is None and self.mug_prompt_fallback
            fallback_est = None
            if fallback:
                from openarm_agent.recovery.r3_fixes import fallback_consistency
                prompt = 'black cup'
                mask, info = self.sam3.segment(cap['left_rgb'], prompt)
                if mask is not None:
                    points = P.backproject(depth, cap['left_K'], cap['left_pos_w'], cap['left_quat_w_ros'], mask)
                    fallback_est = P.estimate_object(points, name)
                    rejection = fallback_consistency(fallback_est, self.mug_radius, list(self.centres.values()))
                else:
                    rejection = 'no_mask'
                event = {'event': 'mug_prompt_fallback', 'call': self.calls, 'prompt': prompt,
                         'accepted': rejection is None, 'rejection': rejection, 'score': info.get('score'),
                         'fitted_radius_m': float(fallback_est.get('radius', 0)) if fallback_est else None,
                         'reference_radius_m': self.mug_radius,
                         'centre_xy_m': np.asarray(fallback_est['xy']).tolist() if fallback_est and fallback_est.get('ok') else None,
                         'reference_centres_xy_m': {k: v.tolist() for k, v in self.centres.items()}}
                if self.audit_dir is not None:
                    from pathlib import Path
                    from PIL import Image
                    root = Path(self.audit_dir)
                    root.mkdir(parents=True, exist_ok=True)
                    stem = f'{self.debug_context.get("seed", "unknown")}_{self.calls:04d}'
                    Image.fromarray(cap['left_rgb']).save(root / (stem + '_rgb.png'))
                    if mask is not None:
                        Image.fromarray(mask.astype('uint8') * 255).save(root / (stem + '_mask.png'))
                    event['audit_stem'] = str(root / stem)
                self.events.append(event)
                print('[R3F] ' + str(event), flush=True)
                if rejection is not None:
                    mask = None
            row = {"prompt": prompt, "object": name, "sam3_found": mask is not None, "sam3_score": info.get("score")}
            gt_pos, gt_quat = cap[f"gt_{name}_pos_w"], cap[f"gt_{name}_quat_w"]
            labels = {"gt_xy": gt_pos[:2].tolist(), "gt_z": float(gt_pos[2]), "gt_quat": gt_quat.tolist(),
                      "gt_yaw_deg": P.yaw_deg(gt_quat)}
            if self.deploy_verifiers:
                row['_diag'] = labels
            else:
                row.update(labels)
            detail = {"object": name, "prompt": prompt, "mask": mask,
                      "sam3": {k: v for k, v in info.items() if k != "mask_png_base64"}}
            if mask is not None:
                points = P.backproject(depth, cap["left_K"], cap["left_pos_w"], cap["left_quat_w_ros"], mask)
                est = fallback_est if fallback_est is not None else P.estimate_object(points, name)
                if self.debug_perception:
                    detail.update(points_before=len(points), points_after=len(P.robust_inliers(points)), estimate=est)
                if est["ok"]:
                    bias = np.asarray((self.cal or {}).get(name, {}).get('bias_xy_m', [0, 0]))
                    # Compare fits in raw coordinates, before the calibration bias correction.
                    if name == 'mug' and 'mug' not in self.centres and not fallback:
                        radius = float(est.get('radius', self.mug_radius))
                        if .025 <= radius <= .045:
                            self.mug_radius = radius
                    self.centres[name] = np.asarray(est['xy'], float).copy()
                    self.geometry[name] = np.r_[np.asarray(est['xy']) - bias, est['z_top']]
                    row["est_xy"] = np.asarray(est["xy"], float).tolist()
                    row["z_top"] = est["z_top"]
                    if "handle_yaw_deg" in est:
                        row["handle_yaw_deg"] = est["handle_yaw_deg"]
                row["n_points"] = est.get("n_points")
                if self.deploy_verifiers or getattr(self, "verifier_observer", None) is not None:
                    row.update({k: est.get(k) for k in ("ok", "radius", "z_top")})
                    from openarm_agent.verify.calibration import shape_features
                    row.update(shape_features(points, mask))
            if self.mug_prompt_fallback and name == 'mug':
                self.events.append({'event': 'mug_prompt', 'call': self.calls, 'prompt': prompt,
                                    'found': mask is not None})
            rows.append(row)
            details.append(detail)
        if self.debug_perception:
            from openarm_agent.diag.diagnostics import dump_perception
            dump_perception(self.debug_perception, self.calls, cap, depth, details, self.backend, self.debug_context)
        observer = getattr(self, "verifier_observer", None)
        if observer is not None:
            for row in rows:
                row.setdefault("ok", False)
            observer(rows, self.calls)
        self.calls += 1
        return rows, cap

    def estimate(self, names=MUG_AND_MAT) -> dict:
        """{obs name: {pos, quat}} for the skills, plus "_err" (xy error mm, yaw error deg vs ground truth) for the
        log only. An object SAM3 missed (or a mug without a visible handle) maps to None. "_xy" keeps the centre
        of every object SAM3 found, handle or not (R3 place feedback needs only the position)."""
        rows, _ = self.raw(names)
        out, err, xys = {}, {}, {}
        for row in rows:
            name, key = row["object"], OBS_NAME[row["object"]]
            if "est_xy" not in row:
                out[key] = None
                continue
            if self.deploy_verifiers and name != "mug":
                out[key] = fixed_object_pose(name, row, self.cal)
                xys[key] = out[key]["pos"][:2].copy()
                continue
            c = self.cal.get("bottle", {"bias_xy_m": [0., 0.]}) if name == "bottle" else self.cal[name]
            xy = np.asarray(row["est_xy"]) - np.asarray(c["bias_xy_m"])
            xys[key] = xy
            if self.deploy_verifiers:
                from openarm_agent.verify.deploy_verifiers import pose
                yaw = (row['handle_yaw_deg'] - c['handle_offset_deg']
                       if 'handle_yaw_deg' in row and 'handle_offset_deg' in c else None)
                out[key] = pose(xy, row['z_top'], yaw)
                continue
            gt_quat = np.asarray(row["gt_quat"], float)
            quat = gt_quat
            yaw_err = None
            if name == "mug":
                if "handle_yaw_deg" not in row or "handle_offset_deg" not in c:
                    out[key] = None
                    continue
                yaw_err = P.wrap_deg(row["handle_yaw_deg"] - c["handle_offset_deg"] - row["gt_yaw_deg"])
                q = (Rotation.from_euler("z", yaw_err, degrees=True) * Rotation.from_quat(gt_quat[[1, 2, 3, 0]])).as_quat()
                quat = np.array([q[3], q[0], q[1], q[2]])
            out[key] = {"pos": np.array([xy[0], xy[1], row["gt_z"]]), "quat": quat}
            err[key] = {"xy_mm": float(np.linalg.norm(xy - np.asarray(row["gt_xy"])) * 1000), "yaw_deg": yaw_err}
        if self.deploy_verifiers:
            out['_deploy'] = {OBS_NAME[row['object']]: {
                'xy': xys.get(OBS_NAME[row['object']]),
                'circle_inlier_fraction': row.get('circle_inlier_fraction'), 'z_top': row.get('z_top')}
                for row in rows}
            # Diagnostic labels never participate in skill pose construction.
            out['_diag'] = {OBS_NAME[row['object']]: row.get('_diag', {}) for row in rows}
            for key, labels in out['_diag'].items():
                if out.get(key) is not None and 'gt_z' in labels:
                    labels['z_error_mm'] = float((out[key]['pos'][2] - labels['gt_z']) * 1000)
                    labels['xy_error_mm'] = float(np.linalg.norm(out[key]['pos'][:2] - labels['gt_xy']) * 1000)
                    labels['yaw_error_deg'] = P.wrap_deg(P.yaw_deg(out[key]['quat']) - labels['gt_yaw_deg'])
        out["_err"] = err
        out["_xy"] = xys
        if self.mug_prompt_fallback:
            out["_prompts"] = {r["object"]: r["prompt"] for r in rows}
        return out
