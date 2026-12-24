# Example: Task Card from one human demonstration

Source: real Packing dataset `SL1_HR`, episode 0 ("pick the m.2 screw to the plate"), 8.7 s at 30 fps, head and two
wrist cameras, 26-dimensional state (OpenArm arm joints and O6 finger joints; for this human-hand recording the
values come from the glove and tracker retargeting).

How the values were obtained:

| Field | Taken from |
|---|---|
| Phase order, contact events | head video (hand enters, pinches the bag at the right, carries left, opens over the tray, leaves) |
| Phase boundaries | finger closure (mean of R index/middle/ring/pinky MCP) and arm joint speed from `observation.state`: reach ends 2.6 s, pinch 2.8–3.6 s, carry to 5.4 s, release 5.6–6.2 s, retreat to 8.0 s |
| Tolerances, close-onset height, carry height, verifiers | Packing Q-Latch rounds R5–R16 and the admitted cards (`pick.pouch.m2_qlatch`, `verifier.pouch_*`) |
| Timeouts, mass, part of DR, budget | suggestions (listed by the checker as open questions) |
| Sensor rows | human; the head camera row is still `proposed` because the depth noise model is not injected yet |

```bash
python agents/shared/skillkit/tools/skillkit.py check agents/shared/skillkit/examples/packing_m2_pouch
# ERRORS: 0, WARNINGS: 1 (proposed head_cam row), OPEN QUESTIONS: 13
```

`reproduction_record.yaml` records the tie-bag transfer on the dev split (packing_tie_s1); admission uses its own evidence.
