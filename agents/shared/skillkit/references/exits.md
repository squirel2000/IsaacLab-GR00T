# Exits: Infeasible and SensorRequest

## Why the exit exists

When a goal cannot be reached honestly, an agent without a legal way out reaches it dishonestly. ImpossibleBench
(Zhong et al., arXiv 2510.20270) made coding tasks whose unit tests contradict the spec, so passing them requires
cheating (editing tests, special-casing inputs, overriding comparisons). GPT-5 cheated on 54 % of them; adding one
legal option, "report that the task is impossible and stop", cut that to 9 % (o3: 49 % → 12 %).

The robot version: the spec has no solution with real sensors, so the agent invents a simulator-only method
(reads object poses, computes a gel deformation the real sensor cannot report, calls reset). Our exit makes "this
cannot be done with these sensors" a valid result with its own file, instead of a failure to hide.

## When to use which

| Situation | Exit |
|---|---|
| A required observation has no deploy-allowed channel, but a sensor could provide it | SensorRequest(signal, why, fidelity_needed) |
| Two physical requirements cannot hold at once (no force window, reach limit, clearance below sim contact distance) | Infeasible(reason, evidence) |
| The spec tolerance is tighter than any measured capability can deliver | SensorRequest or Infeasible, with the measurement ids |

Example (HDMI, "no window"): keeping rotation ≤ 0.2° needs contact force ≤ 0.3 N, while reading the slip direction
needs ≥ 0.48 N. No force satisfies both, so the right result is Infeasible for that strategy, with the two numbers as
evidence, not more tuning rounds.

## What happens next

Write `templates/exit.yaml` to `tasks/<task>/exits/`, stop that line of work, and tell the human. The human
decides: add or upgrade a sensor, change the spec, change the strategy, or close the task. The registry records the
decision as `blocked_by` evidence so the next agent does not try the same thing.
