"""What happens in each step of an episode, named from simulator truth, for training data. Not an input of a skill or a policy."""
from collections import deque

LABELS = ("approach", "probe", "stuck", "withdraw", "correct", "retry", "insert", "seated", "unplug", "away")


def smooth(names: list, least: int = 5) -> list:
    """The same labels without runs shorter than `least` steps; those join the run before them."""
    out = list(names)
    start = 0
    for i in range(1, len(names) + 1):
        if i == len(names) or names[i] != names[start]:
            if start and i - start < least:
                out[start:i] = [out[start - 1]] * (i - start)
            start = i
    return out


class Labeler:
    """Feed it every step. wrong stays true from a prepared bad start until the hand backs off or corrects: use such steps only as observations."""

    def __init__(self, full: float, gap: float = 1.0, wrong: bool = False, window: float = 0.06):
        self.full, self.gap, self.wrong, self.window = full, gap, wrong, window
        self.past, self.still, self.failed, self.backed, self.was_in = deque(), 0.0, wrong, False, False
        self.deepest, self.farthest = -1e9, 0.0  # since things went wrong; relaxing gels move the plug by up to 0.2 mm

    def __call__(self, t: float, depth: float, lateral: float, blocked: float) -> tuple[str, bool]:
        """t [s], plug depth and distance of the tip from the axis [mm], force that walls or fingers put against going in [N]."""
        self.past.append((t, depth, lateral))
        while t - self.past[0][0] > self.window + 1e-9:
            self.past.popleft()
        t0, d0, l0 = self.past[0]
        dt = max(t - t0, 1e-9)
        down, inward = (depth - d0) / dt, (l0 - lateral) / dt  # mm/s
        step = t - self.past[-2][0] if len(self.past) > 1 else 0.0
        seated = depth >= self.full - self.gap
        self.still = self.still + step if blocked > 2.0 and abs(down) < 1.0 and not seated else 0.0
        self.failed |= self.still >= 0.2
        if seated:
            self.was_in, self.failed, self.backed, self.wrong = True, False, False, False
        self.deepest, self.farthest = (max(self.deepest, depth), max(self.farthest, lateral)) if self.failed else (depth, lateral)
        name = self._name(seated, depth, lateral, down, inward, blocked)
        if name in ("withdraw", "correct"):
            self.wrong = False
        self.backed |= name == "withdraw"
        return name, self.wrong

    def _name(self, seated, depth, lateral, down, inward, blocked) -> str:
        if self.was_in:
            return "seated" if seated else "unplug" if depth > 0 else "away"
        if self.failed and down < -1.0 and self.deepest - depth > 0.3:
            return "withdraw"
        if self.failed and inward > 0.5 and self.farthest - lateral > 0.1:
            return "correct"
        if self.backed and (down > 1.0 or blocked > 1.0) and depth < 0.5:
            return "retry"
        if self.failed and blocked > 1.0:
            return "stuck"
        if depth > 0.5:
            return "insert"
        return "probe" if blocked > 1.0 or depth > 0.05 else "approach"
