from __future__ import annotations

from ... import objects as O
from ...config_utils import CONFIGS
from ..base import BaseCheck, Finding
from ..registry import register_check


@register_check("video_quality")
class TaskObject(BaseCheck):
    """Does the object in the hand, and in the place it was put down, belong to the task the episode is labelled with?"""
    name = "task_object"
    label, plain = "物件與任務不符", "手上或放下的物件，看起來是另一個任務的物件"
    codes = ("task.wrong_object",)
    keys = {"object_agree": ("同一視角的畫面至少多少一致", "≥", "比例"), "object_sure": ("把握度", "≥", "機率"), "object_min": ("每個任務至少幾集參考", "≥", "集")}

    def needs(self, ep):
        self.ref = O.reference(CONFIGS / "objects.npz")
        if self.ref is None:
            return "configs/objects.npz is missing; learn it with python -m offline.cli objects"
        if not O.model_path().is_file():
            return f"{O.model_path()} is missing; see component/README.md"
        if O.model_id(str(O.model_path())) != self.ref.info["model"]:
            return f"{O.model_path()} is not the model configs/objects.npz was learned with"
        mine = {k: v for k, v in self.ref.info["views"].items() if k.startswith(O.key(ep.card, ""))}
        if not mine:
            return f"no accepted episodes of {O.key(ep.card, '').rstrip('|')} in configs/objects.npz"
        n = max(v["episodes"].get(ep.task, 0) for v in mine.values())
        if n < self.th("object_min"):
            return f"{n} accepted episodes of {ep.task!r} in configs/objects.npz, {self.th('object_min')} needed"

    def find(self, ep, m):
        right, wrong = [], {}
        place = self.ref.info["views"].get(O.key(ep.card, "place"), {}).get("place")
        seen = O.views(ep, self.cameras(ep), self.limbs(ep, ("hand", "gripper")), self.th, place)
        for view, p in seen.items():
            k = O.key(ep.card, view)
            v = self.ref.info["views"].get(k)
            if v is None or v["episodes"].get(ep.task, 0) < max(self.th("object_min"), 1) or not p["object"]:
                continue
            chance = O.chances(O.embed(p["object"] + p["nothing"]), *self.ref.weights[k])
            said = O.vote(chance[:len(p["object"])], self.th("object_agree"), self.th("object_sure"))
            if view == "place" and O.vote(chance[len(p["object"]):], 1, self.th("object_sure")) is not O.NOTHING:
                continue                                                     # something lay there before
            own = next(i for i, g in enumerate(v["tasks"]) if ep.task in g)
            m[f"object_match/{view}"] = float(chance[:len(p["object"]), own].mean())
            if said not in (O.UNSURE, O.NOTHING):
                right += [view] if said == own else []
                wrong |= {} if said == own else {view: v["tasks"][said]}
        if not right and not wrong:
            self.unclear = "no view shows the object clearly enough"
        elif right and wrong:
            self.unclear = f"{', '.join(right)} shows the object of this task, {', '.join(wrong)} does not"
        hands = [w for w in wrong if w != "place"]
        if (hands and "place" not in right) or ("place" in wrong and not right):
            self.unclear, other = None, wrong[(hands or ["place"])[0]]
            return [Finding("task.wrong_object", "episode", f"looks like {' / '.join(map(repr, other))} ({', '.join(wrong)}), labelled {ep.task!r}")]
        return []

    def measure(self, ep, r):
        self.unclear = None
        super().measure(ep, r)
        if self.unclear:
            r["skipped"]["task_object/view"] = self.unclear
