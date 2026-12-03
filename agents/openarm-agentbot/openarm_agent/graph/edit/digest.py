"""Compact logged evidence for diagnosis; simulator truth is explicitly labeled."""
import json
import math
from pathlib import Path


def digest(episodes_path, graph=None, signals_path=None):
    """Keep failures and tilted pick stops. Never infer a missing execution trace.

    handoff_tilt_deg is the logged VLA pick-stop diagnostic, not a measurement
    of when the tilt began. The historical flag name refers to that stop.
    """
    starts = {}
    if signals_path is not None:
        with Path(signals_path).open() as stream:
            for line in stream:
                if not line.strip():
                    continue
                row = json.loads(line)
                if row.get("segment") == "pick" and row.get("step") == 0:
                    starts.setdefault(row["seed"], row.get("gt_mug_tilt"))
    records = []
    with Path(episodes_path).open() as stream:
        for line in stream:
            if not line.strip():
                continue
            episode = json.loads(line)
            checks = episode.get("checks") or {}
            pick = next((s for s in checks.get("segments", []) if s.get("vla") == "pick"), {})
            tilt = (pick.get("diag_gt") or {}).get("mug_tilt_deg")
            tilted = tilt is not None and tilt > 30
            approach = next((s for s in checks.get("segments", [])
                             if "skill_approach" in s and "diag_gt" in s), {})
            handoff = (approach.get("diag_gt") or {}).get("mug_tilt_deg")
            start = starts.get(episode["seed"])
            early = any(t is not None and t > 30 for t in (start, handoff))
            if episode["success"] is not False and not (tilted or early):
                continue
            quat = ((episode.get("objects") or {}).get("mug") or {}).get("quat")
            yaw = math.degrees(2 * math.atan2(quat[3], quat[0])) if quat is not None else None
            trace = (checks.get("graph") or {}).get("trace")
            record = {"seed": episode["seed"], "success": episode["success"], "reason": episode.get("reason"),
                      "trace": [[t["node"], t.get("outcome")] for t in trace] if trace is not None else None,
                      "pick_event": pick.get("event"), "handoff_tilt_deg": tilt,
                      "mug_yaw_deg": yaw, "tilt_at_vla_start_deg": start,
                      "tilt_at_handoff_deg": handoff,
                      "onset_evidence": ("vla_step0" if start is not None else
                                         "approach_handoff" if handoff is not None else "none"),
                      "recovery_failure": (checks.get("repair") or {}).get("failure"),
                      "flags": ["tilted_before_vla_pick_stop"] if tilted else [],
                      "gt_fields": ["success", "handoff_tilt_deg", "mug_yaw_deg",
                                    "tilt_at_vla_start_deg", "tilt_at_handoff_deg", "onset_evidence"]}
            if early:
                record["flags"].append("tilted_before_vla_start")
            # Bound even unusually verbose future logs; mark any truncation explicitly.
            for key in ("reason", "recovery_failure", "pick_event"):
                if isinstance(record[key], str):
                    record[key] = record[key][:120]
            if len(json.dumps(record).encode()) >= 1000:
                record["trace"] = None
                record["flags"].append("trace_omitted_size_limit")
            if len(json.dumps(record).encode()) >= 1000:
                raise ValueError(f"digest for seed {episode['seed']} exceeds 1 kB")
            records.append(record)
    return records
