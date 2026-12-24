"""Sequential pinch-pick boundaries from thumb angle (rad) and wrist height (m).

Closure uses 65% of peak thumb displacement (at least 0.08 rad) and
opening uses 90% of peak displacement. Vertical motion uses 0.4 mm
per frame, lift/clearance use 30 mm, and rest is a vertical plateau.
Missing transitions are omitted rather than fabricating timestamps.
"""
import numpy as np


def segment(thumb, height, phases):
    thumb, height = np.asarray(thumb), np.asarray(height)
    n = min(len(thumb), len(height))
    if n < 6:
        return []
    thumb = abs(thumb[:n] - thumb[0])
    height = height[:n]
    dz = np.r_[height[1:] - height[:-1], np.zeros(1)]
    peak = thumb.max()
    close = thumb >= max(.08, .65*peak)
    rules = [
        ("reach.approach", "episode start", lambda i: True),
        ("reach.descend", "wrist falls 0.4 mm per frame", lambda i: dz[i] < -.0004),
        ("pinch.close", "thumb displacement reaches 65% of peak and at least 0.08 rad", lambda i: close[i]),
        ("pinch.lift", "wrist rises 0.4 mm per frame", lambda i: dz[i] > .0004),
        ("carry.raise", "wrist rises 30 mm from pinch minimum", lambda i: height[i] >= height[:i+1].min()+.03),
        ("carry.transport", "vertical rise plateaus", lambda i: abs(dz[i]) <= .0004),
        ("carry.lower", "wrist falls 0.4 mm per frame", lambda i: dz[i] < -.0004),
        ("release.open", "thumb falls below 90% of peak closure", lambda i: thumb[i] <= .90*peak),
        ("retreat.clear", "wrist rises 0.4 mm per frame", lambda i: dz[i] > .0004),
        ("retreat.rest", "vertical movement plateaus", lambda i: abs(dz[i]) <= .0004),
    ]
    lookup = {step["id"]: (index, step) for index, phase in enumerate(phases)
              for step in phase.get("steps", [])}
    rows = []
    start = 0
    for id, rule, predicate in rules:
        found = next((i for i in range(start, n) if predicate(i)), None)
        if found is None:
            break
        start = found + 1
        if id not in lookup:
            continue
        index, step = lookup[id]
        if rows:
            rows[-1]["end"] = found
        rows.append(dict(id=id, label=id, start=found, end=n, phase_index=index,
                         slots={key: step.get(key) for key in ("effector", "action", "object")},
                         rule=rule))
    return rows
