# RUNBOOK — dual-agent development workflow

Claude Code orchestrates and plans, Codex implements and tests, and a fresh read-only Claude Code session
reviews. A shared, Git-versioned context in `docs/agent/` lets any session or model pick up the work. This
file is the protocol, not a task log. Roles and hard rules: `AGENTS.md`.

```text
Human ─ requirements ─▶ PLAN (Claude) ─▶ READY ─▶ IMPLEMENT (Codex) ─▶ TEST (controller) ─▶ REVIEW (fresh Claude, read-only)
                                                      ▲                                      │
                                                      └──── FIX (Codex, ≤ 3 rounds) ◀─ triage ┤
                                                                                             ▼
                     COMPLETED ◀─ Human approval ◀─ READY_FOR_MERGE ◀─ quality gate      BLOCKED ─▶ Human decision
```

## 1. Controller

Every transition goes through one fail-closed script (Python ≥ 3.11, stdlib only):

```bash
DA="python3 .claude/skills/dual-agent/scripts/dual_agent.py"   # run from the repository (any worktree)
$DA --help
```

| Exit | Meaning |
|---|---|
| 0 | ok |
| 3 | refused — a precondition failed and nothing changed |
| 4 | check failed (gate, packet, sync) — state unchanged |
| 5 | `resume` found a conflict between STATUS and the repository — stop and report |
| 6 | the executor or reviewer run failed — the task is now `BLOCKED` with evidence kept |

What it enforces:
- **One mutating command at a time**, via a lock in `docs/agent/var/controller.lock`.
- **Single writer.** `write_owner` moves `claude → codex → none → claude`. Dispatch refuses while an executor
  process is alive, and resume detects interrupted executors.
- **Isolation.** Every task runs in a *linked* worktree of this repository (`new-task --create-worktree`), never
  in the orchestration checkout that holds `docs/agent/`. Dispatch needs it clean at the baseline commit, with
  no ignored files either.
- **Scope.** Every changed file, including new *gitignored* files, must match `allowed_paths`. No file may match
  `protected_paths` or the always-protected set: `docs/agent/`, `AGENTS.md`, `CLAUDE.md`, `.claude/`, `.codex/`,
  and, at any depth, agent instruction files (`AGENTS.md`, `CLAUDE.md`), `.claude/`/`.codex/` and git metadata
  (`.gitattributes`, `.gitmodules`, `.git`). Diffs use `--no-renames`, so a rename cannot hide a deletion.
  Allowed paths must start with a concrete directory or file after normalisation, so `*.py`, `./*` or `./.`
  are refused. The diff is scanned for secrets, including content git would label binary.
- **Integrity.**
  - The controller addresses the worktree through its private git dir with fsmonitor and hooks disabled, so
    it never trusts `<wt>/.git`. Attributes are read from `HEAD`, not from the worktree, so a planted
    `.gitattributes` cannot hide content or pick a filter; diffs never recurse into submodules.
  - Before any git command looks at the worktree, a file-system walk looks for nested repositories (a `.git`
    anywhere below the root) and for gitlink (engine) directories that are no longer empty. git would run a
    nested repository's own config (clean filters, fsmonitor), so the controller refuses to run git there
    and blocks the round.
  - A rewritten gitfile or `assume-unchanged`/`skip-worktree` index entries block the round.
  - The Task Packet and `workflow.toml` are pinned at `ready`.
  - Round and review records are write-once, and STATUS stores their hashes.
- **No leftovers.** When an executor, reviewer or validation run ends, the controller kills its whole process
  group, then SIGKILLs every descendant (it is a child subreaper, so even processes that left the session are
  re-parented to it), pass after pass until none is left. If any survive, the task is BLOCKED.
- **Evidence.** The controller runs the packet's `validation_commands` itself and records exit codes. The
  executor's self-reported results are kept, but the gate does not use them.
- **Independent review.** The reviewer is a new `claude -p` process with tools restricted to `Read,Grep,Glob`,
  no MCP servers, no skills and no session persistence. It gets the spec, diff and evidence, never the author's
  summary. The worktree fingerprint is compared before and after review, and any change voids the review.
- **Bounded iteration.** One review per implementation round, and at most `max_fix_rounds` (3) fix rounds. A
  confirmed P0/P1 can only be fixed or escalated. The Orchestrator may add its own findings (for example from
  running the result in a browser) with `triage --add`; they get ids `O-NNN`, are accepted for the next fix round
  and must be fixed before the gate, like accepted review findings. The reviewer never sees them.
- **Recursion guard.** Executor, reviewer and validation runs carry `DUAL_AGENT_ROLE`. The controller refuses
  mutating commands under that role, and PATH shims block `claude`/`codex` inside executor runs.

## 2. Operations

| Operation | Command(s) | Owner |
|---|---|---|
| `init` | `$DA init [--target DIR] [--dry-run]` — creates missing context files, inserts the AGENTS/CLAUDE blocks once, detects tools, sandbox and test commands. Idempotent and never overwrites. | Claude / Human |
| `plan` | `$DA new-task TASK-001 --objective "..." [--create-worktree]` → edit `docs/agent/tasks/TASK-001/TASK.md` → `$DA check-packet TASK-001` → `$DA ready TASK-001` | Claude |
| `dispatch` | `$DA dispatch TASK-001` (long: run in background) | Claude → Codex |
| `review` | `$DA review TASK-001` → `$DA triage TASK-001 --accept R-001 --defer R-002="why" --reject R-003="why"` → `$DA fix TASK-001` (≤ 3; add own findings with `--add 'P2|where|what|fix'`) → `$DA review TASK-001` | Claude (+ fresh Reviewer) |
| gate | `$DA gate TASK-001` → `READY_FOR_MERGE` | Claude |
| `sync-context` | `$DA sync-context`, then the printed narrative checklist (DECISIONS, ARCHITECTURE/SPEC if changed, PLAN, STATUS notes) | Claude |
| close | Human reviews the diff and approves → `$DA complete TASK-001 --approved-by "<name>"`. The commit or merge itself is done or approved by the Human. | Human |
| `resume` | `$DA resume` — read-only state vs repository report with a recommended next command | any session |
| inspect | `$DA diff TASK-001 [--stat]` — the task's result patch, after the integrity checks. Use it instead of `git diff` in a task worktree (see §3 step 8). | any |
| recovery | `$DA block`, `$DA unblock --to PLAN/READY/REVIEW`, `$DA verify [--ready]`, `$DA fix --validation` | Claude |
| cancel | `$DA abandon TASK-001 --reason "..." --approved-by "<name>"` — Human-approved; keeps records, leaves the worktree, STATUS returns to IDLE | Human |
| health | `$DA doctor`, `$DA status` | any |

## 3. Step by step

1. **PLAN** (Claude). Read `AGENTS.md`, `STATUS.md` and `PLAN.md`, then whatever of SPEC, ARCHITECTURE and
   DECISIONS the task needs. Explore the code and define scope, acceptance criteria, risks and validation. Get
   Human approval first for high-risk architecture, hardware or major interface changes. Then run
   `new-task --create-worktree`, fill every packet field (no `<FILL`/TBD left), and run `check-packet` and
   `ready`.
2. **READY → IMPLEMENT** (Claude → Codex). Run `dispatch`. The controller renders `prompts/executor.md` with
   the packet and runs, in a fresh private run dir:
   `codex exec -C <worktree> -s <mode> --output-schema docs/agent/schemas/handoff.schema.json -o <run dir>/out/handoff.json --json -`.
   In landlock mode this runs inside `dual_agent.py confine` (see §5). The handoff must contain the runbook's
   return fields. The controller copies it to `docs/agent/var/<ID>/handoff-r<N>.json` without following
   symlinks.
3. **TEST** (controller).
   - It runs the integrity, scope and secret checks.
   - It then runs each validation command itself, in the same confinement.
   - It writes `tasks/<ID>/round-r<N>.json` and a VALIDATION.md entry keyed to the result fingerprint.
   - The task moves to `REVIEW`, or to `BLOCKED` on a violation, a failure, `ready_for_review: false` or a
     controller error.
4. **REVIEW** (fresh Claude). Run `review`.
   - The bundle is `docs/agent/var/<ID>/review-r<N>/` (`scope.md`, `diff.patch`, `changed_files.txt`,
     `validation.md`).
   - The reviewer runs *from the bundle directory*, with the worktree added read-only (`--add-dir`), so no
     file the executor wrote can act as reviewer settings.
   - The output is validated against `schemas/review.schema.json` and recorded write-once in
     `tasks/<ID>/review-r<N>.json` and in REVIEW.md.
   - A PASS that carries a confirmed P0/P1 or an unmet criterion is downgraded.
5. **Triage** (Claude). Give every finding accept, defer (P2/P3 only, with a reason, which adds it to the
   PLAN.md backlog) or reject (with a reason; never for a confirmed P0/P1). Dispositions go to
   `tasks/<ID>/triage-r<N>.json`. If you disagree with a confirmed P0/P1, escalate: `block --reason`.
6. **FIX** (Codex). `fix` sends only the accepted findings. The result goes through TEST again and then a new
   review. After 2 fix rounds, `fix` refuses. If P0/P1 findings remain at the limit, the task becomes
   `BLOCKED` for a Human.
7. **Gate.** `gate` checks:
   - the packet and config are unchanged since `ready`;
   - the gitfile is intact, with no hidden index entries, no nested repositories and untouched gitlinks;
   - the records are unmodified, with one review per round;
   - the round record and review cover the *current* fingerprint;
   - validation ran and passed;
   - the diff is in scope with no secrets;
   - there are no open P0/P1, every finding is dispositioned and no accepted finding is left unfixed;
   - every criterion is `met`;
   - the VALIDATION and REVIEW entries exist.

   If all pass, the task moves to `READY_FOR_MERGE` with write_owner `claude`. `gate.json` records the
   result's git tree id and the content hashes of new ignored files. No push, merge or deploy happens.
8. **Sync and close.** Run `sync-context` and complete the narrative checklist. The Human inspects the result
   with `$DA diff TASK` and commits or merges it (or approves Claude doing so in that conversation), then runs
   `complete --approved-by`.
   - **Inspect with `$DA diff`, not plain git.** Until the controller has checked a task worktree, plain
     `git`, scripts or an IDE there read files the executor wrote with your full configuration. Treat it like
     any untrusted checkout.
   - `complete` refuses if the worktree content (committed or not) or any new ignored file differs from what
     was gated, or if a commit on the task branch holds a different tree. If the worktree was removed, the
     branch tip must hold the gated tree.
   - `complete` and `abandon` delete the task's private copy of the Codex login.

**Simplified single-agent mode.** For a trivial change, Claude may implement it directly. It still needs a
Task Packet, `verify --ready` (validation evidence), a review and the gate. Write the reason in STATUS notes.

## 4. Session recovery

Start every resumed session with `$DA resume`. It checks:
- worktree, branch, baseline and HEAD ancestry;
- packet vs STATUS;
- whether an executor is alive (lock + pid);
- review records vs counters;
- nested repositories and gitlink directories (checked before any git diff);
- scope of the current changes;
- whether the evidence fingerprint still matches the worktree.

It changes nothing. On `CONFLICT`, stop and report to the Human.

| Situation | Recovery |
|---|---|
| Executor still running (`lock live`) | Wait. Never start another writer. To stop it: kill the pid shown, then follow the next row. |
| Executor interrupted (`write_owner codex`, no live process) | `block TASK --reason "executor interrupted"`. Inspect `$DA diff TASK`. Then either run `verify TASK --ready` if the work is complete, or have the Human discard the partial diff and run `unblock --to READY` for a fresh dispatch. Do not resume the Codex session by hand: its private home is only wiped and confined when the controller runs it. |
| Validation failed (BLOCKED from TEST) | `fix TASK --validation` (uses a fix round), or the Human decides. Scope, secret, integrity or context violations always need the Human. |
| Reviewer failed or timed out | `unblock --to REVIEW --reason ...`, then `review` again (bounded retries already happened). |
| Reviewer changed the worktree (BLOCKED from REVIEW, no review recorded) | The Human inspects and restores the worktree, then `verify TASK` re-records the round (the old record is kept as `round-r<N>.superseded-*.json`). |
| `resume` says the worktree git link was rewritten | Do **not** run git in that worktree. The Human restores `<wt>/.git` to the `gitdir:` line `resume` prints, inspects the tree, then `verify`. |
| Nested repository or touched gitlink directory (round BLOCKED, `resume` STOP) | Do **not** run git, scripts or an IDE in that worktree: the nested repository's config can run commands. The Human inspects it with file tools (`ls -la`, `cat`), deletes the nested `.git` (or restores the empty gitlink directory), then `verify`. |
| Worktree changed after validation | `block`, then `verify` so the evidence matches the result again. |
| Scope or criteria turn out wrong mid-task | They are pinned. Before any round, use `unblock --to PLAN`, edit and `ready`. After a round, the Human runs `abandon` and a new task starts. |
| Usage limit or agent exit mid-task | State and evidence are on disk. The next session runs `resume` and continues from the recorded state. |

## 5. Executor sandbox

`[executor].sandbox` in `docs/agent/workflow.toml`:
- `workspace-write` (default): Codex's native bubblewrap sandbox. `dispatch` preflights it with
  `codex sandbox -- true` and refuses if it fails.
- `landlock`: Codex runs with `-s danger-full-access` inside `dual_agent.py confine`, which applies the
  following before exec. The same confinement wraps every validation command, with UDP blocked and DNS over
  TCP (`RES_OPTIONS=use-vc`).
  - **Filesystem (Landlock).** Writes and device ioctls are allowed only beneath:
    - the task worktree;
    - a fresh private run dir (`TMPDIR`, caches, bytecode, output);
    - the task's private Codex home;
    - `/dev/{null,zero,full,random,urandom,tty,ptmx,pts}`.

    Not writable: the controller's records (`docs/agent/`), the worktree's git metadata (so staging and
    commits fail), `$HOME`, `/tmp`, `/dev/shm`, and serial, USB or GPU devices (add them via `extra_writable`
    only with a reason).
  - **Network (Landlock ABI ≥ 4).** TCP connects go only to `tcp_ports` (default 53, 80, 443). Local
    services on other ports, such as IDE bridges, Jupyter, Docker TCP or rosbridge, are unreachable.
  - **Scope (ABI ≥ 6).** No signals to processes outside the sandbox and no abstract unix sockets.
  - **Sockets (seccomp, always installed).** `socket()` is allowed only for plain TCP over IPv4/IPv6
    (protocol 0 or `IPPROTO_TCP`) and netlink, plus plain UDP when `allow_udp` and AF_UNIX when
    `allow_unix_sockets`; `io_uring` is blocked. The protocol check stops MPTCP and SCTP, which Landlock's TCP
    port rules do not cover. That rules out D-Bus/`systemd-run`, ssh-agent, tmux, `docker.sock`,
    X11/Wayland, CAN buses and connections to local services such as sshd.
  - **Private Codex home** (`private_codex_home`). A per-task `CODEX_HOME` under
    `~/.local/state/dual-agent/` (mode 0700) holds model settings (0600) and a copy of the login. Before each
    run everything else in it is deleted except `sessions/`, so nothing an earlier run left (config, MCP
    servers, `AGENTS.md`) carries over. The user's `~/.codex` is never writable. A refreshed login is copied
    back only if the user's file is unchanged and the account is the same. `complete`/`abandon` delete the
    login copy.
  - **Environment.** IPC variables are removed, and ROS 2 discovery is limited to localhost on domain 101
    (`ROS_LOCALHOST_ONLY`, `ROS_AUTOMATIC_DISCOVERY_RANGE`, `ROS_DOMAIN_ID`).
- `danger-full-access`: no confinement. The controller then also snapshots `docs/agent/` around the run.

Using `landlock` or `danger-full-access` requires a Human approval note (`approval = "<who, date>"` or
`--approval`) and an entry in DECISIONS.md. Agents never set these themselves.

**Residual risks of `landlock`**, accepted with the approval:
- **Confidentiality is not protected.** Reads are unrestricted, so the executor can read anything the user
  can, including credentials, and HTTPS is open, so data can leave.
- **UDP is open for the executor**, because Codex resolves DNS over UDP itself (codex-cli 0.172). The ROS 2
  guards are environment variables: they stop accidents, not a deliberately hostile process.
- **TCP services listening on ports 53, 80 or 443 on this host stay reachable.**
- **File metadata outside the sandbox can change.** Landlock does not cover `chmod`, `utime` or extended
  attributes, so a run can change permissions or timestamps of the user's files (for example `chmod 000` on a
  record, which the controller then reports as unreadable or modified, or loosened permissions on `~/.ssh`).
- **The run can write to terminals.** `/dev/pts` is writable for pseudo-terminals, so a run can print escape
  sequences to the user's open terminals. Keystroke injection (TIOCSTI) is disabled on this host.
- **Netlink sockets of any protocol are allowed** (interface and route queries; changes need privileges the
  run does not have).
- **It is a guard against mistakes and casual prompt injection, not a hardened container.** Kernel bugs and
  unknown escape paths are out of scope.

**Host status.** Check it with `$DA doctor` (`codex_native_sandbox`, `landlock_abi`). Record the decision
for each host in `DECISIONS.md`.

## 6. Manual fallbacks

The non-interactive paths `codex exec` and `claude -p` are verified on this host. When either is unavailable:
- **Executor.** Run `$DA dispatch TASK --prepare-only`, which writes `docs/agent/var/<ID>/prompt-r<N>.md`.
  Give it to Codex in the worktree (CLI, IDE or app), then run `$DA verify TASK --ready`.
- **Reviewer.** Run `$DA review TASK --prepare-only`, which creates the bundle. Then do one of:
  - open a *new* Claude Code session in the bundle directory (not in the worktree, whose files the executor
    wrote) and use the `dual-agent-reviewer` subagent (Read/Grep/Glob only), giving it the worktree path;
  - run `claude -p` yourself with the bundle's `prompt.md`.

  Save the JSON and run `$DA record-review TASK --file review.json --source manual`. This path is refused if
  the worktree no longer matches the prepared bundle.
- **Codex plugin** (`/codex:rescue`, `/codex:review`). Usable for side investigations once the host sandbox
  works. It is not a dispatch path because it bypasses packet, scope and gate checks.

## 7. Validation stages for this workspace

Start cheap: unit tests in `env_isaaclab`, mocks and dry runs. Simulation smoke tests, training,
benchmarks, Pegasus/H100 jobs and anything touching the physical OpenArm robot or ROS2 controllers need
explicit Human approval as their own stage. Record their evidence by hand with `templates/VALIDATION.md`.
Domain checks to choose from: ROS2 (build, interfaces, QoS, latency); motion control (joint limits, tracking
error, control rate/jitter); Isaac Lab (fixed seeds, reset, obs/action dims, success/collision rates);
VLA/RL (dataset schema, action/state alignment, checkpoint compatibility, latency, VRAM, multi-seed).
