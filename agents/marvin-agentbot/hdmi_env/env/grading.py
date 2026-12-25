"""Success tests on simulator truth. Scoring only: never an input of a skill or a policy. mm, deg, s, N."""
from dataclasses import dataclass


@dataclass(frozen=True)
class PlugState:
    t: float
    depth: float  # tip below the mouth plane; negative = outside
    lateral: float
    tilt: float
    push: float  # axial force the hand puts on the plug
    in_hand: bool
    shift: float  # plug relative to the fingers, against the pose before socket contact
    turn: float


def slipped(s: PlugState, lim: dict) -> bool:
    return not s.in_hand or abs(s.shift) > lim["slip_max_shift"] or abs(s.turn) > lim["slip_max_turn"]


def _at_seat(s: PlugState, lim: dict, full_depth: float) -> bool:
    return (abs(full_depth - s.depth) <= lim["seat_max_gap"] and s.lateral <= lim["seat_max_lateral"]
            and s.tilt <= lim["seat_max_tilt"] and abs(s.push) < lim["seat_max_push"] and not slipped(s, lim))


def inserted(trace: list[PlugState], lim: dict, full_depth: float) -> bool:
    """Seated, relaxed and not slipped for seat_hold_s without a break, and never pushed above the limit."""
    if any(abs(s.push) > lim["insert_max_force"] for s in trace):
        return False
    since = None
    for s in trace:
        if not _at_seat(s, lim, full_depth):
            since = None
        elif since is None:
            since = s.t
        if since is not None and s.t - since >= lim["seat_hold_s"] - 1e-9:
            return True
    return False


def unplugged(s: PlugState, lim: dict) -> bool:
    return s.depth <= -lim["unplug_min_clearance"] and not slipped(s, lim)
