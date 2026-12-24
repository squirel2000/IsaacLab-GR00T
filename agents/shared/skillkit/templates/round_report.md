# Round <N> report: <task> (<date>)

Question this round answers: <one sentence>
Seeds: <split and range>   DR: on/off   Observation tier: screening | confirmation
Cost: <agent wall h, tokens, sim GPU h>
Worlds: <num_envs> (N > 1 only for a task family with a passed paired check: <run path>)

## Result
<k>/<n> success; Wilson 95 % lower bound <x>. Compared with round <N-1>: <same seeds result>.

## Per node (perception and verifiers included; object frames and parts, units)
| Node | Entered | Status counts (reached / stalled / … / uncertain) | Returned values (median, range) | Post-state error (object frame / part) | Failure signatures |
|---|---|---|---|---|---|
| <node> | <n> | <reached k, stalled j> | <e.g. pinch t 0.56; rise 21 mm (18–27)> | <e.g. pouch centre +4.1 mm along its long axis; yaw 1.2 deg> | <signature: count> |

Agent-visible copy: drop every `_diag` / simulator-truth / grader column before the agent reads this report.

## Paired with the parent (same seeds)
| | parent ok | parent fail |
|---|---|---|
| candidate ok | <a> | <b> |
| candidate fail | <c> | <d> |
Each discordant seed (b, c): first diverging node and why.

## Failure signatures (grouped)
| Signature | Count | First diverging node | Evidence (seed, video time, trace field) |
|---|---|---|---|

## Change proposed
One change, why it addresses the top signature, which offline check reproduces the failure and clears the change.
Numbers come from calibration or an optimizer; say which.

## Not tested / caveats
