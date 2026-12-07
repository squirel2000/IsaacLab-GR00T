"""G3 sensor-only client and pure decisions; no sklearn or simulator imports."""
import json
import socket

import numpy as np

PORTS = {"tactile": 9733, "ft": 9734}
STATES = ("aligned", "tilted", "offset")
VERSION = "g3-v1"
MAX_MESSAGE = 64 * 1024 * 1024


def message(rows, kind="probe", policy="tactile"):
    if kind not in ("probe", "jam_direction") or policy not in PORTS:
        raise ValueError("Unknown request or policy")
    keys = ("phase", "time_s", "gc", "tactile") + tuple(f"{k}_{s}" for k in ("Fw", "Tw", "Ff", "Tf")
                                                         for s in ("left", "right"))
    clean = [{k: r[k] for k in keys if k in r} for r in rows]
    return {"version": VERSION, "features": policy, "kind": kind, "rows": clean}


def encode(payload):
    return (json.dumps(payload, allow_nan=False, default=lambda x: np.asarray(x).tolist()) + "\n").encode()


def query(rows, port, policy, kind="probe", timeout=30):
    payload = encode(message(rows, kind, policy))
    if len(payload) > MAX_MESSAGE:
        raise ValueError("Request too large")
    with socket.create_connection(("127.0.0.1", port), timeout=timeout) as sock:
        sock.sendall(payload)
        with sock.makefile("rb") as stream:
            line = stream.readline(MAX_MESSAGE + 1)
    if not line.endswith(b"\n") or len(line) > MAX_MESSAGE:
        raise ValueError("Incomplete or oversized response")
    reply = json.loads(line)
    if not reply.get("ok"):
        raise ValueError(reply.get("error", "Inference failed"))
    if reply.get("features") != policy or reply.get("version") != VERSION:
        raise ValueError("Server policy/version mismatch")
    for key in ("offset_mm", "correction_direction"):
        a = np.asarray(reply[key], float)
        if a.shape != (2,) or not np.isfinite(a).all():
            raise ValueError(f"Invalid {key}")
    if reply.get("state") not in STATES:
        raise ValueError("Invalid state")
    return reply


def decide(state, corrections, maximum, uprighted=False):
    if state == "aligned":
        return "push"
    if state not in ("tilted", "offset", "jam"):
        raise ValueError(state)
    if corrections >= maximum:
        return "stop"
    if state == "tilted" and uprighted:
        # Upright is open-loop to the vision handoff orientation, so a repeat cannot change anything (11-18 round 1:
        # 4/6 "tilted" loops were already upright); use the offset estimate instead.
        return "translate"
    return {"tilted": "upright", "offset": "translate", "jam": "unjam"}[state]


def push_status(normal_N, travel_mm, hole_mm, force_N=0.):
    if force_N >= 45:
        return "cap"
    expected = hole_mm + .022 * normal_N
    if normal_N > 30 and abs(travel_mm - expected) <= 1.5:
        return "bottomed"
    if normal_N > 20 and travel_mm < expected - 1.5:
        return "jam"
    return "continue"


def entered(normal_N, travel_mm):
    return travel_mm - .022 * normal_N >= 1.0


def fill_missing(episodes, count, policy, seed, reason):
    """Keep aborted batches in the requested-episode denominator."""
    return list(episodes) + [{"schema": VERSION, "policy": policy, "seed": seed, "success": False,
        "collection_complete": False, "outcome": reason, "corrections": 0,
        "planned_episodes": count, "max_force_by_phase_N": {}} for _ in range(max(0, count - len(episodes)))]
