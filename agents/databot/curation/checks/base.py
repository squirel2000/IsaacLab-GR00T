"""What every check inherits. A check finds, configs/policy.yaml decides what a finding means."""
from __future__ import annotations

from dataclasses import asdict, dataclass

import numpy as np

from .. import policy as P
from ..config_utils import Config
from ..episode import Episode
from ..signals import Camera, stopped


@dataclass
class Finding:
    check: str           # code in policy.yaml
    scope: str           # episode | limb:<name> | channel:<name> | camera:<name>
    detail: str


class BaseCheck:
    name = ""
    category = ""                               # set by @register_check
    label = plain = ""                          # name and one plain sentence for the platform's flow editor
    codes: tuple[str, ...] = ()                 # findings it can report
    keys: dict[str, tuple[str, str, str]] = {}  # threshold -> (label, how it is compared, unit)
    group = False                               # compares with configs/baseline.json

    def __init__(self, config: Config) -> None:
        self.th = config

    def needs(self, ep: Episode) -> str | None:
        """None when the check can run, else the reason it cannot. A check that did not run never counts as a pass."""
        return None

    def find(self, ep: Episode, m: dict) -> list[Finding]:
        """What this episode shows on its own. Measured numbers go to m."""
        return []

    def compare(self, r: dict, base: dict) -> list[Finding]:
        """What only the comparison with accepted episodes shows. Works on the numbers alone."""
        return []

    def measure(self, ep: Episode, r: dict) -> None:
        why = self.needs(ep)
        if why:
            r["skipped"][self.name] = why
            return
        before = set(r["metrics"])
        r["findings"] += [asdict(f) for f in self.find(ep, r["metrics"])]
        r["measured"][self.name] = [k for k in r["metrics"] if k not in before]

    @staticmethod
    def unknown_setup(r) -> str:
        """Why the comparison with the usual pictures and delays of this camera setup did not run."""
        return ("camera_setup is not declared in manifest.json" if r["dataset"] == "default"
                else f"camera_setup {r['dataset']!r} is not in configs/baseline.json")

    def judge_group(self, r: dict, base: dict) -> None:
        if self.group and self.name not in r["skipped"]:
            r["findings"] += [asdict(f) for f in self.compare(r, base)]

    def run(self, ep: Episode) -> tuple[str, str, dict]:
        """(result, status, metrics) of this check alone, as in the first version."""
        r = record(ep)
        self.measure(ep, r)
        if self.th.baseline:
            self.judge_group(r, self.th.baseline)
        result = P.worst(r["findings"], self.th.policy)
        return result, P.STATUS[result], r["metrics"]

    # ---- helpers
    def limbs(self, ep: Episode, kinds: tuple[str, ...]) -> dict[str, list[int]]:
        """Limbs of these kinds that training takes. The others are not judged."""
        return {g: ix for g, ix in ep.groups().items() if g.endswith(kinds) and ep.used("limbs", g)}

    def cameras(self, ep: Episode, live: bool = True) -> dict[str, Camera]:
        """Cameras training takes; with live, only those that show something, so a stuck feed is reported once."""
        out = {}
        for c in ep.videos:
            if ep.used("cameras", c):
                x = ep.camera(c)
                if x.frames >= 3 and not (live and (self.black(x) or self.stuck(ep, x))):
                    out[c] = x
        return out

    def black(self, x: Camera) -> bool:
        return x.dark > self.th("black_share")

    def still(self, ep: Episode, x: Camera) -> np.ndarray:
        """Frames in which the feed has stopped. A simulated camera has no noise, so a still scene looks the same there."""
        if ep.card["source"]["value"] == "sim":
            return np.zeros(len(x.step), bool)
        return stopped(x.step, round(self.th("hold_seconds") * ep.fps), self.th("same_picture"),
                       self.th("still_share"), self.th("refresh_step"))

    def stuck(self, ep: Episode, x: Camera) -> bool:
        return self.still(ep, x).mean() > self.th("stuck_share")

    def odd_frames(self, x: Camera):
        """Single frames that show something else: a large change, and one frame later the old view is back."""
        both = np.minimum(x.step[:-1], x.step[1:])
        back = np.where(both > self.th("glitch_step"), x.back, np.inf)
        return np.flatnonzero(back < self.th("glitch_return") * both) + 1

    def outside_group(self, r: dict, base: dict, prefix: str, side: str, floor: float = 0.0) -> list[tuple[str, float, float, float]]:
        """(name, value, normal, distance in robust sd) of every number under prefix that is far from its group."""
        c = base["cohorts"].get(r["cohort"], {"n": 0, "metrics": {}})
        if c["n"] < self.th("group_min"):
            r["skipped"]["cohort"] = f"{c['n']} accepted episodes in this cohort, {self.th('group_min')} needed"
            return []
        out = []
        for key, (mid, sd) in c["metrics"].items():
            x = r["metrics"].get(key)
            if not key.startswith(prefix) or x is None or sd <= 0 or x < floor:
                continue
            d = (x - mid) / sd
            if (side != "low" and d > self.th("group_sd")) or (side != "high" and d < -self.th("group_sd")):
                out.append((key.partition("/")[2], x, mid, d))
        return out


def record(ep: Episode) -> dict:
    """What is written down about an episode. The checks add numbers, findings, and what they could not do."""
    unused = ep.unused()
    return {"uid": ep.uid, "dataset": ep.dataset, "root": str(ep.root), "cohort": ep.cohort, "task": ep.task,
            "limbs": ep.groups("state"), "action_limbs": ep.groups("action"), "card": ep.card, "ref": ep.ref, "unused": unused,
            "metrics": {}, "measured": {}, "findings": [],
            "skipped": {f"camera/{c}": "training does not take this camera" for c in unused["cameras"]}
            | {f"limb/{g}": "training does not take this limb" for g in unused["limbs"]}}
