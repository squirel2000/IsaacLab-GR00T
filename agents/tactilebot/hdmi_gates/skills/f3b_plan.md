# F3b–F3d plan · agent exploration → distillation → admission (drafted 2026-11-25)

Start point: F2 passed with r8e. Results: 18/18 seated and withdrawn, 0 caps, and R13 < 0.3° on 16/18 (user-accepted).
L0 (`fh_l0_sequence.py`) is bit-identical to live r8e. The 8 F3a tools and `fh_agent_runner.run_episode` exist. The
decision path is truth-free (`truth_free=True`).

## Goal
- **Stage 1 (F3b):** L2 drives the 8 tools in sim on the cells where L0 fails or is slow. L2 is Codex GPT-6.2 Sol,
  reached with `codex exec`. It gets no tools and must reply with exactly one JSON tool call.
- **Distill (F3c):** turn what L2 did into L1 = L0 + deterministic recovery branches, plus the matching rows in
  `hdmi_insert_rules.md`.
- **Stage 2 (F3d):** admit L1 at 0 tokens on sealed, unseen conditions.

## Condition splits (fixed before F3b-3 starts)
- **Train (exploration), about 24 cells:**
  - the 18 F2 cells;
  - stress axes: offset 2.0 mm, tilt 1.5°, yaw error ±2°, and offset + tilt together;
  - the in-hand random stress seeds 225 and 236, where L0 ends `retry_lift_failed`.
- **Held-out (admission), 40 episodes:**
  - offsets 0.75 / 1.25 / 1.75 mm in 22.5° direction steps;
  - tilt 0.5° / 1.25° in new directions;
  - new seeds.

  A fixed-seed script generates the list, and its SHA256 is recorded in this file before F3b-3. The list is never
  shown to L2 and never used for tuning.
  Sealed F3b-1 SHA256: `bbaa8922ddeaa3b1e23b1db0f30eaa40f1a96d92fd07493970db9cc747688496`.
- **Excluded:** flipped socket or plug (not handled end to end, see f4_schedule #5) and real-hardware items.

## Phases

| Phase | Work | Gate / output | ETA |
|---|---|---|---|
| F3b-0 | Agent bridge, CPU only. The sim-side callback writes `request.json` (tool schemas, a short rules digest, the compact history) and blocks. A driver outside the sim calls `codex exec` and validates the JSON. Timeout is 120 s, after which the episode ends with `agent_timeout` (safe stop; no guessed call). Two modes: **escalate** (L0 runs; L2 is called only on a non-success termination) and **full** (L2 picks every call). Budgets per episode: 40 calls, 180 s sim, 150k uncached tokens (input + output) and 500k total incl. cached (raised 11-25 by Claude: the F3b-1 smoke hit 40k after 7 decisions, ~6k uncached / ~14k total per decision). Tokens are logged. | Unit tests on fake backends. Truth-isolation test: no `truth_*` or `hole_pose` value ever reaches the request. A killed driver must not hang the sim. | 0.5 day |
| F3b-1 | CPU dry run on EntryPlant (rule 4). 20 episodes in both modes, with injected rim block, jam, observe reject and seat unconfirmed. Replay the archived L0 failures (seeds 225/236) through escalate mode. | Invalid calls ≤ 5 %, no deadlock, no budget overrun. Each L0 failure is reproduced first, then the agent's recovery is shown on the replay. | 0.5 day |
| F3b-2 | L0 baseline on the train stress cells in sim. L0 is unchanged, so this is not a new design. | Failure and slowness map for L0 (~24 eps, ~3 h sim). | 0.5 day wall |
| F3b-3 | Agent exploration in sim. Escalate mode on L0's failing or slow cells × 2 seeds; full mode on 6 cells. The matched free-air control is kept for R13. | About 36 episodes, ~6 h sim, JSONL call logs, per-episode token count. | 1.5–2 days |
| F3c | Distillation on CPU, reviewed by Claude. Mine the JSONL for recovery patterns that worked; write rules rows (numbers + route) and L1 code. | L1 matches the agent's successful decisions on the logged reports. The rule-4 offline check reproduces L0's failures, then clears them with L1. CPU suite green. | 1–1.5 days |
| F3d-pre | L1 smoke on 6 train cells in sim. | No regression vs r8e. | 1 h |
| F3d | Admission on the 40 sealed held-out episodes, 0 tokens (escalation off). | Gate below. | 5–6 h sim |

**Totals:**
- About 6–8 working days.
- About 16 h of sim (2 concurrent on the 4090).
- Codex: about 300–400 decisions at about 10k tokens each, mostly cached prompt. Most go to escalate mode; full
  mode is used on 6 cells only.

**Short-cut:** if F3b-2 shows L0 already succeeds on every stress cell, exploration targets speed instead. The
target is contact time, with ≤ 11 s still open, and admission can start earlier.

## Admission gate (F3d)
Per-episode success requires all of the following:
- seated (`seat_check` and truth);
- withdrawn;
- no 3 N cap;
- rim and in-hole force ≤ 3 N;
- truth-free decision path;
- 0 LLM tokens.

The rate gate is a Wilson 95 % lower bound ≥ 90 %. That needs **40/40**, which gives 0.912. One failure needs about
60 episodes (59/60 gives 0.911), and 20 episodes can never reach it (20/20 gives 0.839).

R13 is a **population** metric: < 0.3° on ≥ 89 % of episodes, the same ratio as F2's 16/18. It is not part of
per-episode success. At an R13 failure rate of about 11 %, a per-episode R13 term could never pass the Wilson gate.
*(Confirmed by the user, 2026-11-25.)*

## Rules for every phase
- One fresh Codex thread per phase.
- Detached launcher plus a `STATUS` marker; one zero-token watcher.
- No long-log reads.
- Rule-4 offline check before any sim of a changed controller.
- Kill only our own processes.
- Never put the lab script's name in long-running command lines.
