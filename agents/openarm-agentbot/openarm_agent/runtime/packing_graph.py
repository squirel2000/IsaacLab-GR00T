"""Packing M3a: the pouch pick-and-place execution graph on the simulator (graph.collect.packing.v1).

GaP-style (graph/exec_graph.py): skills are nodes, check outcomes are edges. One motion plan (the M2.3 flow
pick -> tray place -> home with the runner's motion variants) is played in pieces, checked between them:

  plan -> pick (approach, pre-target, open arrival, pinch, lift until the wrist is 5 cm up) -> hold_check
       -> carry (rest of the lift, carry point, hold; drop monitor) -> place (descent, release, leave) -> tray_gate
       -> home -> end
  hold_check missed -> regrasp: open the hand where it is, look again, re-plan the pick from there
  carry dropped     -> recover_drop: open the hand; pouch in the tray -> home, else re-plan the pick
  tray_gate outside -> repick: re-plan the pick from where the pouch lies and place it again
  plan lost         -> relook (graph v2 of the SATA cable / cable-tie bag): go to the home pose, look once more

The nominal path plays exactly the actions of the M2.3 runner (one plan, cut at action indices), so the M2 evidence
carries over. Recoveries re-plan from the measured wrist pose and the current pouch pose; a closed hand first opens
in place over one grasp segment.

Checks (M3a reads the simulator's pouch pose, M3b will read the perceived one). Thresholds from the 260 M2.3c-R9
traces (var/runs/packing/m3_skills/m3a_graph/offline/check_signals.py):
- hold (pouch lift): pouch-centroid rise when the wrist is HOLD_WRIST_RISE_M above its height at the close plateau;
  every success >= 18.5 mm, every no-lift -7.4..0 mm -> held when >= HOLD_MIN_RISE_M. Finger joints give no signal in
  simulation (they track the command within ~1e-3 rad whether the pouch is held or not).
- carry (drop): growth of the wrist-pouch height difference since the hold check, until the end of the carry hold
  (the descent is excluded: there the pouch meets the tray floor): successes <= 11.6 mm; the six R6 carry drops pass
  30 mm 6-95 steps after the hold check -> dropped after DROP_STEPS consecutive steps above DROP_GROWTH_M.
- tray: pouch centroid inside the tray opening (Chebyshev xy distance to the floor centre < TRAY_INNER_HALF_M) and
  0-50 mm above the floor (task_done's 'placed' terms), once settled; at the end of the place leave the successes are
  <= 41.9 mm from the centre, the failures >= 77 mm.
"""

from __future__ import annotations

import copy
from collections import deque
from dataclasses import dataclass, field

import numpy as np

HOLD_WRIST_RISE_M = 0.05
HOLD_MIN_RISE_M = 0.010
DROP_GROWTH_M = 0.030
DROP_STEPS = 3
TRAY_INNER_HALF_M = 0.0605
TRAY_MAX_HEIGHT_M = 0.05
SETTLE_WINDOW = 5         # steps
SETTLE_MAX_M = 0.001      # pouch-centroid motion over the window
SETTLE_WAIT_STEPS = 30    # hold the last command at most this long for the pouch to settle
MAX_PICK_ATTEMPTS = 3
MAX_PLACE_ATTEMPTS = 2
MAX_STEPS = 2400          # env steps per episode (80 s)
SNAP_CARRY_EVERY = 15     # snapshot period in the carry (M3b data)
DROP_OPEN_STEPS = 30      # injected drop: the hand opens to the skill's release pattern over one grasp segment, i.e.
                          # exactly as fast as the nominal release (M3a round 1: an instant full open threw the pouch
                          # off the table in 3112 / 3113 and made the FEM diverge in 3121)
TABLE_TOP_Z = 0.5964      # packing_scene_0_env_cfg.TABLE_TOP_Z
TABLE_X, TABLE_Y = (0.1314, 0.5886), (-0.89, 0.89)  # table top extent (env frame)
OFF_TABLE_DROP_M = 0.02   # a pouch this far below the table top has fallen off it
CARRY_HOLD_INDEX = -4     # motion_variants: label index of the place_carry hold
CARRY_INDEX = -3          # motion_variants: label index of the place_carry point

GRAPH_ID = "graph.collect.packing.v1"
PICK, PLACE = "pick.pouch.m2_qlatch.v2", "place.tray.v1"
POSE_GT = "perception.pouch_sim_gt.v0"
V_LIFT, V_CARRY, V_TRAY = "verifier.pouch_lift_gt.v0", "verifier.pouch_carry_gt.v0", "verifier.pouch_in_tray_gt.v0"


class StepCap(RuntimeError):
    """The episode reached MAX_STEPS env steps."""


def _np(value) -> np.ndarray:
    value = getattr(value, "torch", value)
    if hasattr(value, "detach"):
        value = value.detach()
    if hasattr(value, "cpu"):
        value = value.cpu()
    return np.asarray(value.numpy() if hasattr(value, "numpy") else value, dtype=float)


# ------------------------------------------------------------------ graph
def _n(id_, op, component=(), outcomes=("done",), **args):
    return {"id": id_, "op": op, "component": list(component), "args": args, "outcomes": list(outcomes)}


def _e(src, on, dst, verifier=None, gt=False):
    return {"src": src, "on": on, "dst": dst, "verifier": verifier, "gt": gt}


def graph_v1(pick: str = PICK, place: str = PLACE) -> dict:
    """graph.collect.packing.v1 (M3a: simulator poses, so not deployable; every check edge is a GT edge)."""
    nodes = [
        _n("plan", "plan", [POSE_GT, pick, place], ("planned",)),
        _n("pick", "pick", [pick], ("lifted",)),
        _n("hold_check", "hold_check", [V_LIFT, POSE_GT], ("held", "missed")),
        _n("carry", "carry", [place, V_CARRY, POSE_GT], ("carried", "dropped")),
        _n("place", "place", [place], ("released",)),
        _n("tray_gate", "tray_gate", [V_TRAY, POSE_GT], ("in_tray", "outside")),
        _n("home", "play_rest", [], ("done",)),
        _n("regrasp", "recover", [POSE_GT, pick, place], ("retry", "exhausted", "lost"), reason="missed"),
        _n("recover_drop", "recover", [POSE_GT, pick, place, V_TRAY], ("retry", "in_tray", "exhausted", "lost"),
           reason="dropped"),
        _n("repick", "recover", [POSE_GT, pick, place], ("retry", "exhausted", "lost"), reason="outside"),
        _n("end", "end", outcomes=(), result="success", reason="pouch in the tray, wrist home"),
        _n("end_exhausted", "end", outcomes=(), result="failure", reason="recovery budget exhausted"),
        _n("end_lost", "end", outcomes=(), result="failure", reason="pouch off the table"),
    ]
    edges = [
        _e("plan", "planned", "pick"),
        _e("pick", "lifted", "hold_check"),
        _e("hold_check", "held", "carry", V_LIFT, True), _e("hold_check", "missed", "regrasp", V_LIFT, True),
        _e("carry", "carried", "place", V_CARRY, True), _e("carry", "dropped", "recover_drop", V_CARRY, True),
        _e("place", "released", "tray_gate"),
        _e("tray_gate", "in_tray", "home", V_TRAY, True), _e("tray_gate", "outside", "repick", V_TRAY, True),
        _e("home", "done", "end"),
        _e("regrasp", "retry", "pick"), _e("regrasp", "exhausted", "end_exhausted"), _e("regrasp", "lost", "end_lost"),
        _e("recover_drop", "retry", "pick"), _e("recover_drop", "in_tray", "home", V_TRAY, True),
        _e("recover_drop", "exhausted", "end_exhausted"), _e("recover_drop", "lost", "end_lost"),
        _e("repick", "retry", "pick"), _e("repick", "exhausted", "end_exhausted"), _e("repick", "lost", "end_lost"),
    ]
    return {"id": GRAPH_ID, "deployable": False, "start": "plan", "nodes": nodes, "edges": edges}


GRAPH_V2_ID = "graph.collect.packing.v2"
POSE_PERC = "perception.pouch_sam3.v1"
POSE_PERC_V2 = "perception.pouch_sam3.v2"  # per-pouch rules of the SATA cable / cable-tie bag (perception.pouch)
V_LIFT_P, V_CARRY_P, V_TRAY_P = "verifier.pouch_lift.v1", "verifier.pouch_carry.v1", "verifier.pouch_in_tray.v1"


def graph_v2(pick: str = PICK, place: str = PLACE, relook: bool = False, pose: str = POSE_PERC) -> dict:
    """graph.collect.packing.v2 (M3b): every pose and check from the head camera (perception.pouch.PouchPerception);
    the tray gate looks from the home pose (from the place leave the arm hides the tray: M3a snapshots found the
    bag 3-4 / 11 there). Deployable: no simulator truth on any edge.

    relook (SATA cable / cable-tie bag): a first look that finds no target bag is repeated once from the home pose. The
    reset leaves the right hand anywhere in eef x 0.03-0.16, y -0.40..-0.23 m, and a hand far inward covers a bag lying
    at the near right of the table (S7 tie bag 3701: hand y -0.228, 37.9 x 61.6 mm of the bag seen -> lost); from home
    the hand clears every recorded target position (pouch_rounds/relook_check.py)."""
    nodes = [
        _n("plan", "plan", [pose, pick, place], ("planned", "lost")),
        _n("pick", "pick", [pick], ("lifted",)),
        _n("hold_check", "hold_check", [V_LIFT_P, pose], ("held", "missed")),
        _n("carry", "carry", [place, V_CARRY_P, pose], ("carried", "dropped")),
        _n("place", "place", [place], ("released",)),
        _n("home", "play_rest", [], ("done",)),
        _n("tray_gate", "tray_gate", [V_TRAY_P, pose], ("in_tray", "outside")),
        _n("regrasp", "recover", [pose, pick, place], ("retry", "exhausted", "lost"), reason="missed"),
        _n("recover_drop", "recover", [pose, pick, place, V_TRAY_P], ("retry", "in_tray", "exhausted", "lost"),
           reason="dropped"),
        _n("repick", "recover", [pose, pick, place], ("retry", "exhausted", "lost"), reason="outside"),
        _n("end", "end", outcomes=(), result="success", reason="pouch seen in the tray, wrist home"),
        _n("end_exhausted", "end", outcomes=(), result="failure", reason="recovery budget exhausted"),
        _n("end_lost", "end", outcomes=(), result="failure", reason="pouch not found on the table"),
    ]
    edges = [
        _e("plan", "planned", "pick"), _e("plan", "lost", "end_lost"),
        _e("pick", "lifted", "hold_check"),
        _e("hold_check", "held", "carry", V_LIFT_P), _e("hold_check", "missed", "regrasp", V_LIFT_P),
        _e("carry", "carried", "place", V_CARRY_P), _e("carry", "dropped", "recover_drop", V_CARRY_P),
        _e("place", "released", "home"), _e("home", "done", "tray_gate"),
        _e("tray_gate", "in_tray", "end", V_TRAY_P), _e("tray_gate", "outside", "repick", V_TRAY_P),
        _e("regrasp", "retry", "pick"), _e("regrasp", "exhausted", "end_exhausted"), _e("regrasp", "lost", "end_lost"),
        _e("recover_drop", "retry", "pick"), _e("recover_drop", "in_tray", "home", V_TRAY_P),
        _e("recover_drop", "exhausted", "end_exhausted"), _e("recover_drop", "lost", "end_lost"),
        _e("repick", "retry", "pick"), _e("repick", "exhausted", "end_exhausted"), _e("repick", "lost", "end_lost"),
    ]
    if relook:
        nodes.insert(1, _n("relook", "relook", [pose, pick, place], ("planned", "lost")))
        edges[1] = _e("plan", "lost", "relook")
        edges[2:2] = [_e("relook", "planned", "pick"), _e("relook", "lost", "end_lost")]
    return {"id": GRAPH_V2_ID, "deployable": True, "start": "plan", "nodes": nodes, "edges": edges}


GRAPH_V3_ID = "graph.collect.packing.v3"
V_IN_HAND = "verifier.pouch_in_hand.v1"  # wrist camera colour + depth (perception.in_hand)


def graph_v3(pick: str = PICK, place: str = PLACE, relook: bool = False, pose: str = POSE_PERC) -> dict:
    """graph v2 whose hold and carry checks look with the head and the right wrist camera together
    (perception.in_hand.HeadWristPerception): the wrist decides whether the bag is in the hand, the head when the wrist
    is unsure. Same nodes and edges; the runner picks the perception class from the V_IN_HAND component."""
    g = graph_v2(pick, place, relook=relook, pose=pose)
    g["id"] = GRAPH_V3_ID
    for n in g["nodes"]:
        if n["op"] in ("hold_check", "carry"):
            n["component"].append(V_IN_HAND)
    return g


def uses_wrist(graph: dict) -> bool:
    return any(V_IN_HAND in n["component"] for n in graph["nodes"])


# Per pouch (registry skill nodes): the same graph structure, the pouch's own pick and place. Q-Latch keeps the
# admitted ids (graph.collect.packing.v1 / v2 / v3); the others are graph.collect.packing.<pouch>.v1 ...
POUCH_SKILLS = {"m2_qlatch": (PICK, PLACE),
                "sata_cable": ("pick.pouch.sata_cable.v2", "place.tray.sata_cable.v1"),
                "tie_bag": ("pick.pouch.tie_bag.v1", "place.tray.tie_bag.v1")}
FIRM_PICKS = {"sata_cable": "pick.pouch.sata_cable.v3",  # graph v4: grasps that no longer let the bag slide out early
              "tie_bag": "pick.pouch.tie_bag.v2"}


def graph_versions(pouch: str) -> tuple:
    return (1, 2, 3, 4) if pouch in FIRM_PICKS else (1, 2, 3)


def graph_for(pouch: str, version: int) -> dict:
    """graph v1 (simulator poses), v2 (head camera), v3 (head + wrist camera) or v4 (v3 with the pick of FIRM_PICKS) with
    the pouch's pick and place nodes; from v2 on the new pouches add the relook."""
    if version not in graph_versions(pouch):
        raise ValueError(f"no graph v{version} for {pouch} (has {graph_versions(pouch)})")
    pick, place = POUCH_SKILLS[pouch]
    new = pouch != "m2_qlatch"
    if version == 4:
        pick = FIRM_PICKS[pouch]
    if version == 1:
        g = graph_v1(pick, place)
    else:
        g = {2: graph_v2, 3: graph_v3, 4: graph_v3}[version](pick, place, relook=new, pose=POSE_PERC_V2 if new else POSE_PERC)
    if pouch != "m2_qlatch":
        g["id"] = f"graph.collect.packing.{pouch}.v{version}"
    return g


# ------------------------------------------------------------------ plans
@dataclass
class Plan:
    """Waypoints of one flow and the env actions they make; ``starts[k]`` = index of the action that commands
    waypoint k (segment k starts there), the last one = the final action."""
    flow: list
    waypoints: list
    labels: list
    actions: list
    starts: list
    info: dict = field(default_factory=dict)

    def index(self, step: str, index: int) -> int | None:
        return next((k for k, label in enumerate(self.labels) if label["step"] == step and label["index"] == index), None)

    def start_of(self, step: str, index: int) -> int | None:
        k = self.index(step, index)
        return None if k is None else self.starts[k]

    def carry_end(self) -> int:
        """Action index where the descent to the place approach begins (end of the carry hold)."""
        if len(self.flow) < 2:
            return len(self.actions)
        k = self.index(self.flow[1], CARRY_HOLD_INDEX)
        if k is None:
            k = self.index(self.flow[1], 0)
        return self.starts[k]


def segment_lengths(player, waypoints: list) -> list[int]:
    """Actions per waypoint segment as TrajectoryPlayer.prepare_playback_trajectory makes them (no continuation)."""
    from scipy.spatial.transform import Rotation

    n = len(waypoints) - 1
    lp = np.array([w["left_eef"][:3] for w in waypoints], float)
    rp = np.array([w["right_eef"][:3] for w in waypoints], float)
    lr = Rotation.from_quat(np.array([w["left_eef"][3:7] for w in waypoints], float))
    rr = Rotation.from_quat(np.array([w["right_eef"][3:7] for w in waypoints], float))
    lg = [w["left_hand_bool"] for w in waypoints]
    rg = [w["right_hand_bool"] for w in waypoints]
    return [len(player._determine_segment_times(i, n, lg, rg, lp, rp, lr, rr)) for i in range(n)]


def starts_from_lengths(lengths: list[int]) -> list[int]:
    starts = [0]
    for n in lengths[:-1]:
        starts.append(starts[-1] + n)
    starts.append(starts[-1] + lengths[-1] - 1)  # the final waypoint = the last action (endpoint of the last segment)
    return starts


def closed_prefix(first: dict, pattern: str, side: str = "right") -> dict:
    """Waypoint at the plan's start pose with the hand still closed on ``pattern``: the first segment then opens the
    hand in place (a grasp segment) before any motion."""
    wp = {k: (np.array(v, float) if isinstance(v, np.ndarray) else v) for k, v in first.items()}
    wp[f"{side}_hand_bool"] = 1
    wp[f"{side}_grasp_pattern"] = pattern
    return wp


def shifted_place_offsets(pose_offsets: dict | None, shift, action: str = "place") -> dict:
    """DR pose offsets with the place target moved by ``shift`` (m, tray frame): the fault injection of a place miss."""
    zero = {k: np.zeros(3) for k in ("approach_xyz", "approach_rot", "action_xyz", "action_rot", "leave_xyz", "leave_rot")}
    out = copy.deepcopy(pose_offsets) if pose_offsets else {"pick": dict(zero), "place": dict(zero)}
    out[action] = {**out[action], "action_xyz": np.asarray(out[action]["action_xyz"], float) + np.asarray(shift, float)}
    return out


# ------------------------------------------------------------------ executor
class PackingGraph:
    """exec_graph handlers for one episode.

    backend: ``step(action)``, ``obs`` (robot_obs / scene_obs as in the env). planner(obs, flow, pose_offsets, faults,
    prefix_pattern, restart) -> Plan; restart = a re-plan: its start waypoint keeps the hand at the pick's release
    pattern (where every recovery leaves it) instead of snapping it fully open. open_hand: the right-hand command columns of the open hand (drop injection).
    faults (one episode, all optional): {"pick_delta": {...}} first pick plan only; {"pouch_error": {"dx", "dy",
    "dyaw"}} first pick plan only: the planner plans on a believed pouch pose off by that pouch-frame error (m, deg),
    so every planning-time check sees the belief, as with perception; {"place_shift": [dx, dy, dz]} first plan only; {"blind": true}
    the first pick attempt's hold check and carry monitor always pass (data only: a closed, empty hand carried to the tray), {"blind": "hold"} only its hold check (tests the carry check on an empty hand); {"drop": {"after_hold_steps": n} | {"at": "carry_hold"}} first carry only.
    snapshot(tag): optional, called where the robot looks at the scene (before each plan, at the hold check, every
    SNAP_CARRY_EVERY steps of the carry, at the tray gate, after home); the runner saves the head RGB-D there (M3b
    perception data: the perceived checks are designed offline on these, against the simulator poses).
    perception + capture (M3b): decisions and planning poses come from the head camera
    (perception.pouch.PouchPerception on capture()) instead of the simulator; the simulator values are only logged
    under "_diag". The planner then receives the perceived poses as its last argument.
    """

    def __init__(self, backend, planner, flow, pose_offsets, *, open_hand, grasp_pattern, faults=None,
                 max_steps=MAX_STEPS, pouch_key="target_pouch_pose", plate_key="plate_pose", side="right",
                 hand_cols=slice(20, 26), snapshot=None, perception=None, capture=None, look_clear=None):
        self.backend, self.planner, self.flow = backend, planner, list(flow)
        self.pose_offsets = pose_offsets
        self.open_hand = np.asarray(open_hand, float)
        self.grasp_pattern = grasp_pattern
        self.faults = dict(faults or {})
        self.max_steps = max_steps
        self.pouch_key, self.plate_key, self.side, self.hand_cols = pouch_key, plate_key, side, hand_cols
        self.plan: Plan | None = None
        self.plans: list[dict] = []
        self.events: list[dict] = []
        self.lost_look = None
        self.cursor = 0
        self.steps = 0
        self.hand_closed = False
        self.hand_override = None
        self.pick_attempts = 0
        self.place_attempts = 0
        self.carries = 0
        self.ref: dict = {}
        self.last_action = None
        self.pouch_hist: deque = deque(maxlen=SETTLE_WINDOW + 1)
        self.snapshot = snapshot
        self.snapshots = 0
        self.drop_state: dict = {}
        self.perception, self.capture = perception, capture
        if (perception is None) != (capture is None):
            raise ValueError("perception and capture go together")
        # look_clear: before re-planning a pick, open the hand and go back to the rest pose, so the head camera sees
        # the bag as at the first plan (M3b replay: with the hand still over the bag the re-plan was 17-25 mm / 20-38
        # deg off). Default: on when perceiving.
        self.look_clear = perception is not None if look_clear is None else bool(look_clear)

    def _gt(self) -> dict:
        """Simulator values for the logs (never a decision input when perceiving)."""
        s = self.tray_state()
        return {"pouch_xyz_mm": (self.pouch()[:3] * 1000).round(1).tolist(), "tray_cheb_mm": s["cheb_mm"],
                "in_tray": s["in_tray"]}

    def _blind(self, check: str) -> bool:
        return self.pick_attempts == 1 and self.faults.get("blind") in (True, check)

    def _snap(self, node):
        if self.snapshot is not None:
            self.snapshots += 1
            self.snapshot(f"{self.snapshots:02d}_{node}")

    def handlers(self) -> dict:
        return {"plan": self.op_plan, "pick": self.op_pick, "hold_check": self.op_hold_check, "carry": self.op_carry,
                "place": self.op_place, "tray_gate": self.op_tray_gate, "play_rest": self.op_play_rest,
                "recover": self.op_recover, "relook": self.op_relook}

    # ---------------------------------------------------------------- observations
    def wrist(self) -> np.ndarray:
        return _np(self.backend.obs["robot_obs"][f"{self.side}_eef_pos"])[0][:3]

    def pouch(self) -> np.ndarray:
        return _np(self.backend.obs["scene_obs"][self.pouch_key])[0][:7]

    def plate(self) -> np.ndarray:
        return _np(self.backend.obs["scene_obs"][self.plate_key])[0][:7]

    def tray_state(self) -> dict:
        p, t = self.pouch(), self.plate()
        cheb, h = float(np.abs(p[:2] - t[:2]).max()), float(p[2] - t[2])
        return {"cheb_mm": round(cheb * 1000, 1), "height_mm": round(h * 1000, 1),
                "in_tray": cheb < TRAY_INNER_HALF_M and 0.0 < h < TRAY_MAX_HEIGHT_M}

    def settled(self) -> bool:
        if len(self.pouch_hist) <= SETTLE_WINDOW:
            return False
        pts = np.array(self.pouch_hist)
        return float(np.linalg.norm(pts - pts[-1], axis=1).max()) < SETTLE_MAX_M

    # ---------------------------------------------------------------- stepping
    def _step(self, action):
        if self.steps >= self.max_steps:
            raise StepCap(f"{self.steps} env steps")
        a = np.array(action, float)
        if self.hand_override is not None:
            a[self.hand_cols] = self.hand_override
        self.backend.step(a)
        self.last_action = a
        self.steps += 1
        self.pouch_hist.append(self.pouch()[:3].copy())

    def _play_to(self, stop: int, until=None) -> bool:
        """Play plan actions [cursor, stop); True as soon as until() holds after a step."""
        while self.cursor < stop:
            self._step(self.plan.actions[self.cursor])
            self.cursor += 1
            if until is not None and until():
                return True
        return False

    def _wait_settled(self) -> int:
        waited = 0
        while not self.settled() and waited < SETTLE_WAIT_STEPS:
            self._step(self.last_action)
            waited += 1
        return waited

    def _event(self, node, outcome, **details):
        if outcome == "lost" and self.lost_look is not None:  # why no bag was found
            details.setdefault("look", self.lost_look)
        self.events.append({"node": node["id"], "outcome": outcome, "step": self.steps, **details})
        return outcome

    def _retreat(self):
        """Open the hand (if closed) and move back to the rest pose before looking again."""
        prefix = self.grasp_pattern if self.hand_closed else None
        plan = self.planner(self.backend.obs, ["home"], self.pose_offsets, {}, prefix, True)
        self.plan, self.cursor, self.hand_override = plan, 0, None
        self.plans.append({"reason": "retreat to look", "flow": ["home"], "start_step": self.steps,
                           "prefix_open": prefix is not None, "faults": {}, "steps": len(plan.actions), **plan.info,
                           "waypoints": [{**label, **wp} for label, wp in zip(plan.labels, plan.waypoints)]})
        self._play_to(len(plan.actions))
        self.hand_closed = False

    def _new_plan(self, flow, faults=None, reason=""):
        if self.look_clear and reason not in ("", "start") and flow and flow[0] == self.flow[0]:
            self._retreat()
        self._snap("plan" if not reason or reason == "start" else f"replan_{reason.split()[0]}")
        prefix = self.grasp_pattern if self.hand_closed else None
        offsets = self.pose_offsets
        faults = dict(faults or {})
        if "place_shift" in faults:
            offsets = shifted_place_offsets(offsets, faults["place_shift"])
        poses, look = None, None
        if self.perception is not None and flow and flow[0] == self.flow[0]:
            poses, look = self.perception.plan_poses(self.capture(), first=reason in ("", "start"))
            if poses is None:
                self.lost_look = look
                return None
        plan = self.planner(self.backend.obs, list(flow), offsets, faults, prefix, reason not in ("", "start"), poses)
        self.plan, self.cursor, self.hand_override = plan, 0, None
        self.plans.append({"reason": reason, "flow": list(flow), "start_step": self.steps, "prefix_open": prefix is not None,
                           "faults": faults, "steps": len(plan.actions), **plan.info,
                           **({"perceived": {k: np.asarray(v).round(4).tolist() for k, v in poses.items()},
                               "look": look, "_diag": self._gt()} if poses is not None else {}),
                           "waypoints": [{**label, **wp} for label, wp in zip(plan.labels, plan.waypoints)]})
        return plan

    # ---------------------------------------------------------------- handlers
    def op_plan(self, node, ctx):
        self.pick_attempts, self.place_attempts = 1, 1
        faults = {k: self.faults[k] for k in ("pick_delta", "place_shift", "pouch_error") if k in self.faults}
        if self._new_plan(self.flow, faults, reason="start") is None:
            return self._event(node, "lost", _diag=self._gt())
        if self.perception is not None:
            return self._event(node, "planned", _diag=self._gt())
        return self._event(node, "planned", pouch=self.pouch()[:3].round(4).tolist())

    def op_relook(self, node, ctx):
        """The first look found no target bag: the resting hand may cover it. Go to the home pose and plan from a look
        there (the first plan's faults still apply: this is the first pick plan)."""
        self._retreat()
        faults = {k: self.faults[k] for k in ("pick_delta", "place_shift", "pouch_error") if k in self.faults}
        if self._new_plan(self.flow, faults, reason="start") is None:
            return self._event(node, "lost", _diag=self._gt())
        return self._event(node, "planned", _diag=self._gt())

    def op_pick(self, node, ctx):
        p = self.plan
        target = p.start_of(p.flow[0], 2)
        self._play_to(target + 1)  # through the first action at the target: the hand is fully closed
        self.hand_closed = True
        w, q = self.wrist(), self.pouch()
        self.ref = {"plateau_step": self.steps, "wrist_z0": float(w[2]), "pouch_z0": float(q[2])}
        reached = self._play_to(p.carry_end(), until=lambda: self.wrist()[2] - self.ref["wrist_z0"] >= HOLD_WRIST_RISE_M)
        self.ref["hold_point_reached"] = reached
        return self._event(node, "lifted", attempt=self.pick_attempts, hold_point_reached=reached)

    def op_hold_check(self, node, ctx):
        self._snap("hold")
        w, q = self.wrist(), self.pouch()
        rise = float(q[2]) - self.ref["pouch_z0"]
        self.ref.update(hold_step=self.steps, dz_hold=float(w[2] - q[2]))
        if self._blind("hold"):
            if self.perception is not None:
                self.perception.hold(self.capture())  # as in a normal run: it remembers the closed hand
            return self._event(node, "held", forced=True, _diag={"rise_mm": round(rise * 1000, 1)})
        if self.perception is not None:
            outcome, look = self.perception.hold(self.capture())
            return self._event(node, outcome, look=look, _diag={"rise_mm": round(rise * 1000, 1)})
        outcome = "held" if rise >= HOLD_MIN_RISE_M else "missed"
        return self._event(node, outcome, rise_mm=round(rise * 1000, 1),
                           wrist_rise_mm=round((float(w[2]) - self.ref["wrist_z0"]) * 1000, 1))

    def op_carry(self, node, ctx):
        p = self.plan
        self.carries += 1
        drop = self.faults.get("drop") if self.carries == 1 else None
        inject_step = None
        if drop and "after_hold_steps" in drop:
            inject_step = self.ref["hold_step"] + int(drop["after_hold_steps"])
        inject_cursor = p.start_of(p.flow[1], CARRY_INDEX) if drop and drop.get("at") == "carry_hold" else None
        state = self.drop_state = {"above": 0, "max_growth": -np.inf, "injected": None}

        def monitor():
            if self.snapshot is not None and (self.steps - self.ref["hold_step"]) % SNAP_CARRY_EVERY == 0:
                self._snap("carry")
            if state["injected"] is None and ((inject_step is not None and self.steps >= inject_step)
                                             or (inject_cursor is not None and self.cursor >= inject_cursor)):
                state["injected"], state["from"] = self.steps, np.array(self.last_action[self.hand_cols], float)
                self.hand_closed = False
            if state["injected"] is not None:  # a slip: the hand opens over DROP_OPEN_STEPS, not in one step
                k = min(1.0, (self.steps - state["injected"] + 1) / DROP_OPEN_STEPS)
                self.hand_override = (1.0 - k) * state["from"] + k * self.open_hand
            growth = float(self.wrist()[2] - self.pouch()[2]) - self.ref["dz_hold"]
            state["max_growth"] = max(state["max_growth"], growth)
            if self._blind("carry"):
                return False
            if self.perception is not None:
                if (self.steps - self.ref["hold_step"]) % SNAP_CARRY_EVERY:
                    return False
                dropped, state["look"] = self.perception.carry(self.capture())
                return dropped
            state["above"] = state["above"] + 1 if growth > DROP_GROWTH_M else 0
            return state["above"] >= DROP_STEPS

        dropped = self._play_to(p.carry_end(), until=monitor)
        if self.perception is not None:
            return self._event(node, "dropped" if dropped else "carried", look=state.get("look"),
                               injected_drop_step=state["injected"],
                               _diag={"max_growth_mm": round(state["max_growth"] * 1000, 1)})
        return self._event(node, "dropped" if dropped else "carried", max_growth_mm=round(state["max_growth"] * 1000, 1),
                           injected_drop_step=state["injected"])

    def op_place(self, node, ctx):
        p = self.plan
        self._play_to(p.start_of(p.flow[1], 3))  # descent, release, leave
        self.hand_closed = False
        return self._event(node, "released", attempt=self.place_attempts)

    def _perceive_where(self) -> tuple[str, dict, int]:
        """Settle (fixed wait: the pouch's motion is not measured when perceiving), look; look once more if not found."""
        waited = 0
        for _ in range(SETTLE_WAIT_STEPS):
            self._step(self.last_action)
            waited += 1
        where, look = self.perception.where(self.capture())
        if where == "not_found":
            for _ in range(SNAP_CARRY_EVERY):
                self._step(self.last_action)
                waited += 1
            where, look = self.perception.where(self.capture())
        return where, look, waited

    def op_tray_gate(self, node, ctx):
        if self.perception is not None:
            where, look, waited = self._perceive_where()
            self._snap("tray_gate")
            return self._event(node, "in_tray" if where == "in_tray" else "outside", settle_steps=waited, look=look,
                               _diag=self._gt())
        waited = self._wait_settled()
        self._snap("tray_gate")
        s = self.tray_state()
        return self._event(node, "in_tray" if s["in_tray"] else "outside", settle_steps=waited, **s)

    def op_play_rest(self, node, ctx):
        self._play_to(len(self.plan.actions))
        self._snap("home")
        return self._event(node, "done")

    def on_table(self) -> bool:
        p = self.pouch()
        return (p[2] > TABLE_TOP_Z - OFF_TABLE_DROP_M and TABLE_X[0] <= p[0] <= TABLE_X[1]
                and TABLE_Y[0] <= p[1] <= TABLE_Y[1])

    def _finish_injected_open(self):
        """An injected slip still opening when the drop is detected: finish it at the same pace, arm still."""
        st = self.drop_state
        if not st or st.get("injected") is None:
            return
        while (k := (self.steps - st["injected"] + 1) / DROP_OPEN_STEPS) <= 1.0:
            self.hand_override = (1.0 - k) * st["from"] + k * self.open_hand
            self._step(self.last_action)

    def op_recover(self, node, ctx):
        reason = node["args"]["reason"]
        if self.perception is not None:
            return self._recover_perceived(node, reason)
        if reason == "dropped":
            self._finish_injected_open()
            self._wait_settled()
            s = self.tray_state()
            if s["in_tray"]:
                self._new_plan(["home"], reason="dropped into the tray")
                return self._event(node, "in_tray", **s)
        if not self.on_table():  # fell off the table: nothing to re-pick from here
            self._wait_settled()
            return self._event(node, "lost", pouch=self.pouch()[:3].round(4).tolist())
        if self.pick_attempts >= MAX_PICK_ATTEMPTS or (reason == "outside" and self.place_attempts >= MAX_PLACE_ATTEMPTS):
            return self._event(node, "exhausted", pick_attempts=self.pick_attempts, place_attempts=self.place_attempts)
        self.pick_attempts += 1
        if reason == "outside":
            self.place_attempts += 1
        self._new_plan(self.flow, reason=reason)
        return self._event(node, "retry", attempt=self.pick_attempts, pouch=self.pouch()[:3].round(4).tolist())

    def _recover_perceived(self, node, reason):
        if reason == "dropped":
            self._finish_injected_open()
            where, look, _ = self._perceive_where()
            if where == "not_found":  # the wrist camera notices a drop while the arm still hides the bag from the head
                self._retreat()
                where, look, _ = self._perceive_where()
            if where == "in_tray":
                self._new_plan(["home"], reason="dropped into the tray")
                return self._event(node, "in_tray", look=look, _diag=self._gt())
            if where == "not_found":
                return self._event(node, "lost", look=look, _diag=self._gt())
        if self.pick_attempts >= MAX_PICK_ATTEMPTS or (reason == "outside" and self.place_attempts >= MAX_PLACE_ATTEMPTS):
            return self._event(node, "exhausted", pick_attempts=self.pick_attempts, place_attempts=self.place_attempts)
        self.pick_attempts += 1
        if reason == "outside":
            self.place_attempts += 1
        if self._new_plan(self.flow, reason=reason) is None:
            return self._event(node, "lost", _diag=self._gt())
        return self._event(node, "retry", attempt=self.pick_attempts, _diag=self._gt())
