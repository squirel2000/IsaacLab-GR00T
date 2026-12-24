# DECISIONS — accepted decisions and rationale

Owner: Claude. Format: ID · date · decision · alternatives · rationale · impact · applies when.
Decisions marked **PENDING HUMAN** are proposals awaiting approval and are not in force.

## D-001 · 2026-12-06 · Shared context in `docs/agent/`, indexed from `AGENTS.md`
- **Decision:** Keep the coding-agent context in `docs/agent/`, following the build spec's layout.
  `AGENTS.md` at the root is the single source of rules. `CLAUDE.md` imports it with `@AGENTS.md`. There is
  no `CODEX.md`.
- **Alternatives:** `agents/docs/`. Rejected because `agents/` is the robot/pipeline control plane, and
  mixing coding-agent state into it would blur that meaning.
- **Impact:** OpenSpec stays the requirements source. SPEC.md and ARCHITECTURE.md index existing docs
  instead of duplicating them.

## D-002 · 2026-12-06 · Delegation through a repo-local controller over `codex exec` / `claude -p`
- **Decision:** `dual_agent.py` (stdlib only) owns the state machine. It dispatches Codex with
  `codex exec --output-schema … -o … --json` (structured handoff) and reviews with a fresh
  `claude -p --tools Read,Grep,Glob --strict-mcp-config --disable-slash-commands --no-session-persistence
  --json-schema …`.
- **Alternatives:**
  - The installed OpenAI Codex Claude plugin (`/codex:rescue` → `codex-companion.mjs task --write`). It
    always uses Codex's native `workspace-write` sandbox, which is broken on this host (D-003). It has no
    output schema and bypasses scope and gate checks.
  - `claude-session-driver` (tmux workers). Heavier, and it adds nothing the CLIs lack.
  - Markdown-only conventions. These are unenforced.
- **Rationale:** Both CLIs were verified non-interactively on this host. A controller can enforce single
  writer, bounded rounds, scope, evidence and reviewer read-only-ness instead of relying on prompts.
- **Applies when:** both CLIs are installed and authenticated. Otherwise use the manual fallbacks
  (RUNBOOK §6).

## D-003 · 2026-12-06 · Executor sandbox on this host: `landlock` — **APPROVED by the Human**
- **Approval:** The repo owner answered "Scratch A3 + this repo" in the build conversation on 2026-12-06.
  That approves the landlock acceptance run (A3) in a scratch repository and `sandbox = "landlock"` in this
  repository's `docs/agent/workflow.toml`. The `approval` key quotes it.
- **Facts (verified):**
  - `kernel.apparmor_restrict_unprivileged_userns = 1`, so bubblewrap fails (`setting up uid map:
    Permission denied`; with a network namespace, `loopback: Failed RTM_NEWADDR`).
  - Under Codex `-s workspace-write` / `read-only`, every shell command and even `apply_patch` fails.
  - Codex's `use_legacy_landlock` path also requires bwrap.
  - Landlock ABI 7 is available (filesystem, TCP-port and scope rules).
- **In force:**
  - Codex runs with `-s danger-full-access` inside `dual_agent.py confine` (RUNBOOK §5).
  - **Writes** are limited to the task worktree, a private run dir, a private per-task Codex home and a few
    `/dev` nodes.
  - **TCP connects** go to ports 53/80/443 only.
  - **seccomp** allows only TCP/IPv4/IPv6, netlink and UDP sockets: no unix sockets, no `io_uring`.
  - **Signals** cannot leave the sandbox.
  - Validation commands run in the same confinement with UDP blocked.
- **Alternatives:**
  - (a) Fix the host so bwrap may create user namespaces. Needs sudo and a system change.
  - (c) `danger-full-access`. Rejected.
- **Residual risks accepted** (RUNBOOK §5):
  - reads are unrestricted and HTTPS is open, so confidentiality is not protected;
  - UDP is open for the executor (D-010);
  - TCP services on local ports 53/80/443 stay reachable;
  - it guards against mistakes and casual prompt injection, not against a determined attacker or kernel bugs.
- **Applies when:** this host keeps the AppArmor restriction. If (a) is ever done, return to
  `workspace-write`.

## D-004 · 2026-12-06 · Evidence is produced by the controller, not self-reported
- **Decision:** After every executor round, the controller runs the packet's `validation_commands` itself
  in the same confinement as the executor; it refuses rather than run them unconfined unless a Human sets
  `[validation] confine = false`. It writes the round record and the VALIDATION.md entry. Codex's
  `validation_results` are kept, labelled "executor-reported", and do not count for the gate.
- **Deviation from the build spec:** The spec lists Codex as the writer of VALIDATION.md. Here Codex never
  edits `docs/agent/` (implicit protected path). Its evidence reaches VALIDATION.md through its structured
  handoff instead, which avoids two writers on the shared context.

## D-005 · 2026-12-06 · Version `.claude/skills/` and `.claude/agents/`
- **Decision:** The root `.gitignore` line `.claude/` became `.claude/*` with `!.claude/skills/` and
  `!.claude/agents/`. Local Claude settings and state stay ignored.
- **Rationale:** The skill and the reviewer subagent are part of the shared workflow and must travel with
  Git. `agents/README.md` already proposed `.claude/agents/`, but the old ignore rule prevented it.

## D-006 · 2026-12-06 · Results stay uncommitted; commits and merges belong to the Human
- **Decision:** The executor leaves its diff uncommitted in a dedicated linked worktree (`new-task
  --create-worktree`, branch `task/<id>`). `result_ref = worktree-diff:<fingerprint>`. In landlock mode
  commits are physically impossible: the object store is not writable. The Human commits or merges after
  `READY_FOR_MERGE`.
- **Impact:** A task worktree created from `HEAD` lacks the uncommitted workflow files until they are
  committed. The controller therefore keeps STATUS in the main checkout, and the executor prompt is
  self-contained and points at the main checkout's `AGENTS.md`.

## D-007 · 2026-12-06 · Project test environment is conda `env_isaaclab`
- **Decision:** Validation commands use `conda run -n env_isaaclab python -m unittest discover -s <dir>`,
  as directed by the Human.
- **Change made:** `paramiko>=3.0` was installed into `env_isaaclab` from `agents/vla-trainbot/requirements.txt`.
  The dry run showed it only adds paramiko, bcrypt, PyNaCl and invoke and upgrades nothing.

## D-008 · 2026-12-06 · Controller hardened after an independent audit
- **Trigger:** A read-only audit of the first controller found ways for a confined executor to forge or
  hide evidence or escape. The ways:
  - writable `docs/agent/var` and shims;
  - a writable gitfile and private git dir, which an fsmonitor command could use from the controller's
    git calls;
  - `assume-unchanged` flags;
  - renames that hid deletions;
  - ignored and gitlinked paths;
  - packet and config edits that widened scope mid-task;
  - orphaned processes;
  - reviewer settings loaded from the worktree;
  - a REVIEW→verify dead end.
- **Decision:** Fix all of them in the controller, each with a regression test. 45 tests pass, and the two
  mutation checks fail when their protection is removed. What changed:
  - linked worktrees only;
  - git through the verified private git dir with fsmonitor and hooks off;
  - gitfile integrity, index-flag, gitlink and `--no-renames` checks;
  - ignored files in scope;
  - nested agent instruction files always protected;
  - packet and config pinned at `ready`;
  - write-once round and review records with hashes in STATUS, and triage in its own file;
  - run dirs outside the repo;
  - a child subreaper with full process cleanup;
  - the reviewer runs from the bundle directory;
  - `complete` checks the gated git tree;
  - controller errors move the task to BLOCKED.
- **Alternatives:** Document the gaps only. Rejected: the approval in D-003 assumed working confinement.

## D-009 · 2026-12-06 · `scratch_paths = ["agents/*/var/"]` in this repository
- **Decision:** Ignored files under `agents/<bot>/var/` do not count as task changes.
- **Rationale:** The vla-trainbot tests write nine logs to `agents/vla-trainbot/var/logs/`, and the
  directory must exist first. Without this setting, every validation in this repository would be blocked
  as an out-of-scope or side-effect change. Verified in a fresh linked worktree under confinement:
  - dm05: 3 OK;
  - vla-trainbot: 65 OK (`mkdir -p agents/vla-trainbot/var/logs && …`);
  - evalbot: 4 pre-existing errors, unchanged.
- **Impact:** Content planted there is not reviewed. Those directories hold runtime logs only and are never
  executed. Tracked files there would still be diffed. The setting is pinned per task like the rest of
  `workflow.toml`.

## D-010 · 2026-12-06 · The executor needs UDP; ROS 2 is kept local by environment guards
- **Facts (verified in A3):** With UDP blocked, codex-cli 0.172 fails every request ("workspace routing
  discovery failed"; the logs are in `var/acceptance-2026-12-06/A3/`). It resolves DNS itself rather than
  through glibc, so `RES_OPTIONS=use-vc` does not help. With UDP allowed it works.
- **Decision:** The executor keeps `allow_udp = true`. Validation keeps UDP blocked. Every confined run gets
  `ROS_LOCALHOST_ONLY=1`, `ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST` and `ROS_DOMAIN_ID=101`, and `/dev/shm`
  is not writable, which keeps it off the DDS shared-memory transport.
- **Residual risk:** The guards are environment variables: they stop accidents, not a deliberately hostile
  process. Physical-robot stages stay Human-approved, as AGENTS.md requires.
- **Alternatives:** A controller-side HTTPS proxy that would let UDP be blocked for the executor too.
  Deferred: more machinery than the current risk warrants. Revisit if the workstation shares a network or
  a DDS domain with a live robot during agent runs.

## D-011 · 2026-12-06 · Second independent audit: nested repositories, socket protocols, process trees
- **Trigger:** A second read-only audit of the hardened controller (D-008) found these issues, all confirmed
  against the code and reproduced by a failing regression test before the fix:
  - **P0:** A populated gitlink directory made the controller's own `git diff` / `git add` run that nested
    repository's clean filter, unconfined.
  - **P1:** MPTCP and SCTP stream sockets got past the TCP port rules, so local services such as sshd on :22
    were reachable.
  - **P1:** An untracked nested repository appeared as one opaque `dir/` entry: it was not scope-checked,
    diffed or fingerprinted.
  - **P1:** A fork chain deeper than the fixed 100 kill rounds outlived the run.
  - **P2:** `complete` ignored what was actually committed.
  - **P2:** A planted temp-file symlink in the private Codex home redirected the controller's write.
  - **P2:** A worktree `.gitattributes` (`-diff`) blinded the review diff and the secret scan.
  - **P2:** The private Codex home persisted between runs, together with a manual `codex exec resume`
    recovery path.
  - **P3:** The allowed path `./.` was accepted; scratch paths could hide agent files; ignored files were
    compared by name only.
- **Decision:** Fix all of them in the controller:
  - A file-system walk finds nested `.git` entries and changed gitlink directories before any git command
    runs. A hit refuses git and blocks the round.
  - Every diff uses `--ignore-submodules=all`. Attributes come from `HEAD` (`GIT_ATTR_SOURCE`). `result_tree`
    excludes gitlinks.
  - The secret scan uses a `--text` diff.
  - `.gitattributes`, `.gitmodules` and `.git` are protected at any depth.
  - The seccomp filter is always installed. It allows only protocol 0/TCP on stream sockets and 0/UDP on
    datagram sockets.
  - Process cleanup SIGKILLs the whole descendant tree in repeated passes and blocks the task if anything
    survives.
  - `complete` requires a commit's tree to equal the gated tree, and compares ignored files by hash.
  - `atomic_write` uses `mkstemp`.
  - The private Codex home is wiped before every run (except `auth.json` and `sessions/`) and kept at 0700,
    with config at 0600. Its login copy is deleted at `complete`/`abandon`.
  - A new read-only `diff` command replaces `git -C <wt> diff` for Humans. The manual Codex resume path is
    gone from the RUNBOOK and from `resume`.
- **Residual risks added** (RUNBOOK §5):
  - Landlock does not cover `chmod`, `utime` or xattrs outside the sandbox.
  - `/dev/pts` is writable, so terminal escape sequences are possible; TIOCSTI is disabled on this host.
  - Netlink sockets of any protocol are allowed.
- **Process cgroup:** A per-run cgroup with `cgroup.kill` would be stronger. It is not used: the controller's
  session scope is owned by root here.
- **Evidence:**
  - 57 controller tests pass. The 14 new ones failed on the previous controller. The fork-chain test was
    deepened to 260 levels after it was found passing against the old loop: validation's cleanup added
    another 100 rounds.
  - The project suites under the new confinement match the baseline.
  - A3 was re-run with real Codex and the real reviewer on this controller (VALIDATION.md).

## D-012 · 2026-12-21 · Validation may open TCP connections to any port
- **Decision:** `[validation] tcp_ports = ["*"]`. The executor keeps `[53, 80, 443]`; write confinement,
  UDP and unix-socket rules are unchanged.
- **Rationale:** TASK-004 was blocked only because two evalbot ZeroMQ tests connect to a server on a random
  loopback port (for example 41781), which the port list refuses; outside the sandbox the suite passes
  (105 OK). Landlock filters TCP by port, not by address, so loopback alone cannot be allowed.
- **Approval:** Human (repo owner) in chat on 2026-12-21: '放寬設定、讓這類本機測試以後也能在沙箱裡過'.
- **Impact:** Validation commands, which run worktree code, can reach any TCP port, including LAN services.
  They could already reach ports 80/443 anywhere. Applies from the next task (workflow.toml is pinned at `ready`).


## D-013 · 2026-12-21 · Three fix rounds, and the Orchestrator can add its own findings
- **Decision:** `max_fix_rounds = 3` (was 2). New `triage --add 'P0..P3|location|what is wrong|how to fix'`: the
  Orchestrator records a finding of its own (id `O-NNN`, source `orchestrator`, accepted). It goes into the next
  fix prompt next to the accepted review findings, and the gate treats it like one (accepted until a later round
  fixes it). Refused when no fix round is left.
- **Rationale:** TASK-005 and TASK-007 left problems the Orchestrator saw by running the UI (videos that do not
  play, layout gaps) but had no way to hand to a fix round, so each became a new task and commit. Two rounds were
  also used up by reviewer findings alone.
- **Alternatives:** keep 2 rounds and open follow-up tasks (status quo, more tasks and commits); let the reviewer
  see the Orchestrator's findings (rejected: the review must stay independent of the author side).
- **Approval:** Human (repo owner) in chat on 2026-12-21: '依照你建議的三件事做修改'.
- **Impact:** at most 4 Codex runs per task instead of 3. Controller tests: 59 pass (2 new).

## D-014 · 2026-12-21 · Small fixes after a merge are made by the Orchestrator directly
- **Decision:** when a merged task leaves only small, local fixes (a few lines of CSS, text or a guard, no
  interface or behaviour change), the Orchestrator makes them in the main checkout, runs the affected suites and
  reports them, instead of opening a task. Anything larger still goes through a Task Packet.
- **Approval:** same message as D-013.
- **Impact:** fewer tasks and commits; these edits get no independent review, so they stay small.

<!-- dual-agent:entry unblock TASK-008 2026-12-21T23:01:55+08:00 -->
- 2026-12-21T23:01:55+08:00 · TASK-008 unblocked to REVIEW by Orchestrator: reviewer hit the Claude 5-hour usage limit (429, reset 23:00 Asia/Taipei); retry review

<!-- dual-agent:entry unblock TASK-012 2026-12-22T22:36:58+08:00 -->
- 2026-12-22T22:36:58+08:00 · TASK-012 unblocked to REVIEW by Orchestrator: r0 validation passed 4/4, no scope problems; the only open item was the browser layout check, which the executor sandbox cannot run (Chrome namespaces). The Orchestrator runs that check outside the sandbox and feeds findings into triage
