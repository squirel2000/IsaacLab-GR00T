"""Packing: is the bag in the hand? The wrist camera's colour and depth, combined with the head camera's look.

The camera is fixed to the hand, so a closed hand always gives the same depth image, and the grip point (between the
thumb and index pads) is a fixed point in the camera's frame. "In the hand" then means: something within BALL_M of the
grip point that is not the hand itself. The table, the tray wall and bags lying on the table are farther away once the
hand is lifted, wherever they appear in the image.

Depth decides when it can. A real camera leaves pixels without a value ("blank"): a D405 measures nothing nearer than
7 cm, and part of a held bag is nearer than that. Blank pixels support near ones but never decide alone.
Colour guards the answer "empty": transparent film can return the depth of what lies behind it. If the SAM3 bag mask
covers the space around the grip point while depth sees nothing there, the answer is "unsure". Colour alone cannot
decide, because a bag lying on the table can be seen in the same place.

``InHandCheck.check`` returns "in_hand", "empty" or "unsure". ``HeadWristPerception`` looks with both cameras at every
hold and carry check: the head camera still places the bag and the tray, the wrist decides whether the bag is in the
hand, and the head decides when the wrist is unsure. The wrist cannot tell which bag it sees: when the head clearly sees
the target still lying where it was planned, the hand holds another bag.

The depth image of the closed empty hand and the grip point, one per grasp closure t, are made by verify/wrist_template.py
from recorded views (assets/wrist_hand_<pouch>_t<1000 t>.png, assets/wrist_grip.json). A real robot needs its own: close the empty hand
and move it. Limits fitted on var/runs/packing/m3_skills/in_hand (D405 noise model, not a real D405).
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from openarm_agent.perception.pouch import CARRY_PERSIST, PouchPerception

ASSETS = Path(__file__).with_name("assets")
BALL_M = 0.025        # "at the grip point": a held bag comes within 1.5 cm, the tray wall beside a missed bag to 3.0 cm
HAND_EDGE_PX = 6      # pixels this close to the hand's outline are judged like the hand
FRONT_M = 0.006       # nearer than the hand by this much: something lies in front of it
OBJECT_PX = 150       # measured object pixels at the grip point (empty hand: 0)
IN_HAND_PX = 2600     # object + blank pixels (held bag: 2869 and more; empty hand: 2173 and less, all blank)
NOTHING_PX = 30
BLANK_SHARE = 0.15    # more blank than this and nothing measured: unsure
BAG_PX = 2000
SAM3_PROMPT = "plastic bag"
BAG_MIN_SCORE = 0.2
FINGER_MOVED_RAD = 0.07
SAME_CLOSURE_T = 0.002  # a hand template serves this close to the closure t it was made at
# The target seen on the table outweighs a bag in the hand (new layout 8012: a pick 6 cm off pinched the SATA bag beside
# the Q-Latch; the wrist read in_hand, the head saw the Q-Latch lying with score 0.70 -> the SATA bag went to the tray)
# when the head sees it with this score, this close to where it was planned: the hand never moved it. The score alone is
# not enough: in 9667 the pick dragged the SATA bag aside, the arm cut it to Q-Latch size, score 0.84 -> a held bag
# "dropped". Cached views with the target in the hand (652 hold, 4,712 carry): 3 confident sightings, all 9667, 42 mm
# and more from the planned place. Target on the table: 17 of 19 confident sightings at the hold check within 25 mm.
TARGET_SEEN_SCORE = 0.2
TARGET_STILL_M = 0.025


def hand_depth(images: list[np.ndarray]) -> np.ndarray:
    """Depth [m] of the closed hand from views of the empty hand while the arm moves, 0 where the background shows: the
    hand's depth stays the same from view to view."""
    import cv2

    d = np.nan_to_num(np.stack(images), nan=9.0, posinf=9.0)
    lo, hi = np.percentile(d, (10, 90), axis=0)
    med = np.median(d, axis=0)
    hand = (hi - lo < 0.004) & (med < 0.25)
    hand = cv2.morphologyEx(hand.astype(np.uint8), cv2.MORPH_OPEN, np.ones((3, 3), np.uint8)).astype(bool)
    return np.where(hand, med, 0.0)


def _hand_image(folder: Path, pouch: str, pinch_t: str) -> Path:
    return folder / f"wrist_hand_{pouch}_t{round(1000 * float(pinch_t))}.png"


def save_template(pouch: str, depth: np.ndarray, grip_m, pinch_t: float, folder: Path = ASSETS) -> None:
    from PIL import Image

    folder.mkdir(exist_ok=True)
    Image.fromarray(np.round(depth * 10000).astype(np.uint16)).save(_hand_image(folder, pouch, pinch_t))
    path = folder / "wrist_grip.json"
    grips = json.loads(path.read_text()) if path.is_file() else {}
    of_pouch = grips.setdefault(pouch, {})
    of_pouch.pop(f"{pinch_t:g}", None)
    of_pouch[f"{pinch_t:g}"] = {"grip_m": [round(float(v), 4) for v in grip_m]}
    path.write_text(json.dumps(dict(sorted(grips.items())), indent=1) + "\n")


def template_closure(pouch: str, pinch_t: float | None, folder: Path = ASSETS) -> str:
    """The key of the pouch's hand template made at closure ``pinch_t``; None = the one made last."""
    made = list(json.loads((folder / "wrist_grip.json").read_text()).get(pouch, {}))
    if pinch_t is None and made:
        return made[-1]
    key = next((k for k in made if abs(float(k) - pinch_t) <= SAME_CLOSURE_T), None)
    if key is None:
        raise ValueError(f"{folder.name}/wrist_grip.json: {pouch} has hand templates for closure t {', '.join(made) or 'none'}, "
                         f"not for {pinch_t:g} (make one with verify/wrist_template.py)")
    return key


class InHandCheck:
    """sam3 None: depth only."""

    def __init__(self, sam3=None, pouch: str = "m2_qlatch", folder: Path = ASSETS, pinch_t: float | None = None):
        import cv2
        from PIL import Image

        self.sam3, self.fingers = sam3, None
        key = template_closure(pouch, pinch_t, folder)
        self.grip_point = np.array(json.loads((folder / "wrist_grip.json").read_text())[pouch][key]["grip_m"])
        hand = np.asarray(Image.open(_hand_image(folder, pouch, key)), float) / 10000.0
        hand = np.where(hand > 0, hand, 9.0).astype(np.float32)
        self.hand = cv2.erode(hand, np.ones((2 * HAND_EDGE_PX + 1,) * 2, np.uint8))  # nearest hand depth around a pixel
        self.outside = self.hand > 1.0

    def remember_grip(self, fingers) -> None:
        """The closed hand's joint angles [rad] at the hold check."""
        self.fingers = None if fingers is None else np.array(fingers, float)

    def check(self, cap: dict) -> tuple[str, dict]:
        """One capture {wrist_rgb, wrist_depth, wrist_K, optional hand_joints} -> (answer, the numbers behind it)."""
        depth, K = np.asarray(cap["wrist_depth"], float), np.asarray(cap["wrist_K"], float)
        if depth.shape != self.hand.shape:
            raise ValueError(f"wrist_depth: {depth.shape[1]} x {depth.shape[0]} image, but the hand templates in "
                             f"{ASSETS.name}/ are {self.hand.shape[1]} x {self.hand.shape[0]}")
        if cap.get("hand_joints") is not None and self.fingers is not None:  # an opened hand looks different
            moved = float(np.abs(np.asarray(cap["hand_joints"], float) - self.fingers).max())
            if moved > FINGER_MOVED_RAD:
                return "unsure", {"fingers_moved_deg": round(float(np.degrees(moved)), 1)}
        v, u = np.mgrid[:depth.shape[0], :depth.shape[1]]
        ray = np.stack([(u - K[0, 2]) / K[0, 0], (v - K[1, 2]) / K[1, 1], np.ones(depth.shape)], -1)
        blank = ~(depth > 0)  # 0 or nan; inf (simulator: nothing there) is a measured "far"
        z = np.where(blank | (depth > 1.0), 9.0, depth)
        at_grip = np.linalg.norm(ray * z[..., None] - self.grip_point, axis=-1) < BALL_M
        around = (np.linalg.norm(ray * self.grip_point[2] - self.grip_point, axis=-1) < BALL_M) & self.outside
        obj = int((at_grip & (self.outside | (z < self.hand - FRONT_M))).sum())
        n_blank, n_around = int((around & blank).sum()), int(around.sum())
        info = {"object_px": obj, "blank_px": n_blank}
        if obj >= OBJECT_PX and obj + n_blank >= IN_HAND_PX:
            return "in_hand", info
        if obj > NOTHING_PX or n_blank > BLANK_SHARE * n_around:
            return "unsure", info
        if self.sam3 is not None:
            masks = [m for m, _ in self.sam3.segment_all(cap["wrist_rgb"], SAM3_PROMPT, min_score=BAG_MIN_SCORE)]
            info["bag_px"] = int((np.any(masks, axis=0) & around).sum()) if masks else 0
            if info["bag_px"] >= BAG_PX:
                return "unsure", info
        return "empty", info


class HeadWristPerception(PouchPerception):
    """PouchPerception whose hold and carry checks also look with the wrist camera. The capture then holds the head keys
    plus wrist_rgb, wrist_depth, wrist_K and hand_joints."""

    def __init__(self, sam3, pouch: str = "m2_qlatch", min_score: float = 0.05, depth_noisy: bool = False,
                 in_hand: InHandCheck | None = None, pinch_t: float | None = None):
        super().__init__(sam3, pouch, min_score, depth_noisy)
        self.in_hand = in_hand or InHandCheck(sam3, pouch, pinch_t=pinch_t)

    def hold(self, cap: dict) -> tuple[str, dict]:
        self.in_hand.remember_grip(cap.get("hand_joints"))
        wrist, info = self.in_hand.check(cap)
        head, look = super().hold(cap)
        other = wrist == "in_hand" and head == "missed" and self._target_untouched(look)
        outcome = "missed" if other else {"in_hand": "held", "empty": "missed"}.get(wrist, head)
        return outcome, {**look, "head": head, "wrist": wrist, "other_bag": other, "wrist_look": info}

    def _target_untouched(self, look: dict) -> bool:
        """The head camera confidently sees the target outside the tray, still where it was planned."""
        return self.last_xy is not None and any(
            c["score"] >= TARGET_SEEN_SCORE and not c["in_tray"]
            and np.linalg.norm(np.array(c["xy_mm"]) / 1000.0 - self.last_xy) <= TARGET_STILL_M
            for c in look.get("lying", []))

    def carry(self, cap: dict) -> tuple[bool, dict]:
        """Dropped after CARRY_PERSIST looks in a row in which the wrist sees an empty hand, or is unsure while the head
        sees the bag on the table, or the head clearly sees it untouched where it was planned (another bag is held)."""
        wrist, info = self.in_hand.check(cap)
        on_table, look = self.carry_look(cap)
        other = wrist == "in_hand" and on_table and self._target_untouched(look)
        gone = wrist == "empty" or (wrist == "unsure" and on_table) or other
        self.carry_streak = self.carry_streak + 1 if gone else 0
        return self.carry_streak >= CARRY_PERSIST, {**look, "head": "on_table" if on_table else "not_seen",
                                                    "wrist": wrist, "other_bag": other, "wrist_look": info}
