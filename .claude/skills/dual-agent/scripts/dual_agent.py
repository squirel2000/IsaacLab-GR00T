#!/usr/bin/env python3
"""dual_agent.py — fail-closed controller for the dual-agent development workflow.

Roles: Claude Code = Orchestrator/Planner, Codex = Executor, a fresh read-only Claude Code
session = Reviewer. The controller owns every state transition recorded in
docs/agent/STATUS.md, enforces single-writer ownership, bounded fix rounds, scope checks
and the quality gate, and records evidence. Protocol: docs/agent/RUNBOOK.md.

Stdlib only (PyYAML is used for Task Packets when installed; a strict subset parser
otherwise). Python >= 3.11.

Exit codes:
  0 ok · 1 unexpected error · 2 usage · 3 refused (precondition failed, nothing changed)
  4 check failed (gate / sync / packet) · 5 resume found a state-vs-repository conflict
  6 executor or reviewer run failed (task moved to BLOCKED, evidence kept)
"""
from __future__ import annotations

import argparse
import contextlib
import ctypes
import datetime as dt
import fcntl
import fnmatch
import hashlib
import json
import os
import re
import shutil
import platform
import posixpath
import signal
import stat
import subprocess
import sys
import tempfile
import time
import tomllib
from pathlib import Path

try:  # optional, only for Task Packets
    import yaml as _yaml  # type: ignore
except Exception:  # pragma: no cover
    _yaml = None

# --------------------------------------------------------------------------- constants
CONTEXT_REL = "docs/agent"
SCRIPT = Path(__file__).resolve()
SOURCE_ROOT = SCRIPT.parents[4]  # <root>/.claude/skills/dual-agent/scripts/dual_agent.py

EXIT_OK, EXIT_ERR, EXIT_USAGE, EXIT_REFUSED, EXIT_CHECK, EXIT_CONFLICT, EXIT_AGENT = range(7)

STATES = ("IDLE", "PLAN", "READY", "IMPLEMENT", "TEST", "REVIEW", "FIX",
          "READY_FOR_MERGE", "COMPLETED", "BLOCKED")
STATUS_ORDER = ["active_task", "state", "orchestrator", "write_owner", "baseline_commit",
                "result_ref", "branch", "worktree", "review_round", "fix_round",
                "last_verdict", "last_validation", "executor_sandbox", "executor_session",
                "packet_sha", "config_sha", "round_sha", "review_sha",
                "blocked_from", "next_action", "blockers", "updated_at"]
PACKET_FIELDS = ["task_id", "objective", "context_refs", "baseline_commit", "branch",
                 "worktree", "allowed_paths", "protected_paths", "constraints",
                 "implementation_steps", "acceptance_criteria", "validation_commands",
                 "expected_artifacts", "stop_conditions"]
PACKET_SCALARS = {"task_id", "objective", "baseline_commit", "branch", "worktree"}
STRICT_LISTS = {"allowed_paths", "acceptance_criteria", "validation_commands", "stop_conditions"}
TASK_ID_RE = re.compile(r"^TASK-\d{3,}$")
PLACEHOLDER_RE = re.compile(r"<FILL\b|\bTBD\b")
SEVERITIES = ("P0", "P1", "P2", "P3")
MUTATING_FORBIDDEN_ROLES = {"executor", "reviewer", "validation"}
READONLY_CMDS = {"status", "resume", "doctor", "check-packet", "confine", "diff"}

M = {  # markdown markers owned by the controller
    "status": ("<!-- dual-agent:status:begin -->", "<!-- dual-agent:status:end -->"),
    "history": ("<!-- dual-agent:history:begin -->", "<!-- dual-agent:history:end -->"),
    "tasks": ("<!-- dual-agent:tasks:begin -->", "<!-- dual-agent:tasks:end -->"),
    "backlog": ("<!-- dual-agent:backlog:begin -->", "<!-- dual-agent:backlog:end -->"),
    "agents": ("<!-- dual-agent:agents-block:begin -->", "<!-- dual-agent:agents-block:end -->"),
    "claude": ("<!-- dual-agent:claude-block:begin -->", "<!-- dual-agent:claude-block:end -->"),
}

CONFINE_DEFAULTS = {"tcp_ports": [53, 80, 443], "allow_udp": False, "allow_unix_sockets": False,
                    "extra_writable": []}
DEFAULT_CFG = {
    "workflow": {"max_fix_rounds": 2,
                 "implicit_protected": ["docs/agent/", "AGENTS.md", "CLAUDE.md", ".claude/"],
                 "scratch_paths": []},
    # Codex resolves DNS itself over UDP, so the executor needs UDP (verified on codex-cli 0.172).
    "executor": {"command": "codex", "sandbox": "workspace-write", "approval": "",
                 "timeout_sec": 3600, "model": "", "retries": 1, "extra_args": [],
                 "private_codex_home": True, **CONFINE_DEFAULTS, "allow_udp": True},
    "reviewer": {"command": "claude", "timeout_sec": 1800, "model": "", "retries": 1,
                 "max_budget_usd": 0},
    "validation": {"timeout_sec": 1800, "confine": True, **CONFINE_DEFAULTS},
}
# Always protected, whatever workflow.toml says: the shared context and agent configuration.
MIN_PROTECTED = ["docs/agent/", "AGENTS.md", "CLAUDE.md", ".claude/", ".codex/", ".gitmodules"]
# Agent instruction/config files are protected at any depth (nested AGENTS.md / CLAUDE.md are
# loaded by later agent sessions, so writing one would inject instructions).
AGENT_FILE_NAMES = {"AGENTS.md", "AGENTS.override.md", "CLAUDE.md", "CLAUDE.local.md"}
AGENT_DIR_NAMES = {".claude", ".codex"}
# Git metadata that changes how git (and every later git user) reads the tree: protected at any depth.
# `.git` anywhere below the root is a nested repository whose own config git may execute.
GIT_META_NAMES = {".gitattributes", ".gitmodules", ".git"}
# Writable device nodes inside a confined run (no serial/USB/GPU/shared memory by default).
DEV_WRITABLE = ["/dev/null", "/dev/zero", "/dev/full", "/dev/random", "/dev/urandom",
                "/dev/tty", "/dev/ptmx", "/dev/pts"]
HANDOFF_MAX_BYTES = 1 << 20
SANDBOX_MODES = ("workspace-write", "read-only", "landlock", "danger-full-access")
# Session variables of an enclosing Claude Code / companion process. Scrubbed so a child
# reviewer or executor is a genuinely fresh, independent session.
SCRUB_ENV_PREFIXES = ("CLAUDECODE", "CODEX_COMPANION_", "CLAUDE_PLUGIN_")
# IPC endpoints a confined run must not be pointed at (the seccomp filter blocks the sockets too).
SCRUB_CONFINED_ENV = ("DBUS_SESSION_BUS_ADDRESS", "SSH_AUTH_SOCK", "SSH_AGENT_PID", "GPG_AGENT_INFO",
                      "DOCKER_HOST", "DISPLAY", "WAYLAND_DISPLAY", "XAUTHORITY", "TMUX", "TMUX_PANE",
                      "STY", "KITTY_LISTEN_ON", "VSCODE_IPC_HOOK_CLI", "CLAUDE_CODE_SSE_PORT")
# Accident guards for confined runs on a robot workstation: ROS 2 discovery stays on localhost and
# off the default domains, so a stray `ros2`/rclpy call cannot reach a robot's graph. (Env only:
# it stops mistakes, not a deliberately hostile process; UDP itself is blocked unless allowed.)
CONFINED_ENV = {"ROS_LOCALHOST_ONLY": "1", "ROS_AUTOMATIC_DISCOVERY_RANGE": "LOCALHOST",
                "ROS_DOMAIN_ID": "101"}
GIT_SAFE = ["-c", "core.fsmonitor=false", "-c", "core.hooksPath=/dev/null",
            "-c", "core.untrackedCache=false", "-c", "diff.ignoreSubmodules=all",
            "-c", "submodule.recurse=false", "-c", "status.submoduleSummary=false"]
_BOUND_WT: dict[str, str] = {}  # resolved task worktree -> its verified private git dir
_SCRATCH: list[str] = []  # [workflow].scratch_paths: gitignored runtime-output dirs (logs)
KEEP_CLAUDE_CODE_ENV = ("CLAUDE_CODE_USE_", "CLAUDE_CODE_OAUTH_TOKEN", "CLAUDE_CODE_MAX_OUTPUT",
                        "CLAUDE_CODE_API_KEY", "CLAUDE_CODE_SUBAGENT_MODEL")
SECRET_PATTERNS = [
    re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH |DSA |PGP )?PRIVATE KEY-----"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(r"\bsk-[A-Za-z0-9_-]{20,}"),
    re.compile(r"\bgh[pousr]_[A-Za-z0-9]{30,}"),
    re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}"),
    re.compile(r"(?i)\b(password|passwd|secret|api[_-]?key|auth[_-]?token)\b\s*[:=]\s*['\"][^'\"\s]{8,}['\"]"),
]


class Refused(Exception):
    """A precondition failed. Nothing was changed."""


class CheckFailed(Exception):
    """A verification (gate, packet, sync) failed."""


class UnsafeWorktree(Refused):
    """The worktree holds something git must not look at (a nested repository)."""


class AgentFailed(Exception):
    """Executor/reviewer run failed; the task has been moved to BLOCKED."""


def now() -> str:
    return dt.datetime.now(dt.timezone.utc).astimezone().isoformat(timespec="seconds")


def say(msg: str = "") -> None:
    print(msg, flush=True)


# --------------------------------------------------------------------------- mini YAML
def _strip_comment(line: str) -> str:
    out, quote = [], None
    for i, ch in enumerate(line):
        if quote:
            if ch == quote and (quote == "'" or line[i - 1] != "\\"):
                quote = None
        elif ch in "\"'":
            quote = ch
        elif ch == "#" and (i == 0 or line[i - 1].isspace()):
            break
        out.append(ch)
    return "".join(out).rstrip()


def _split_flow(inner: str) -> list[str]:
    items, buf, quote = [], [], None
    for i, ch in enumerate(inner):
        if quote:
            buf.append(ch)
            if ch == quote and (quote == "'" or inner[i - 1] != "\\"):
                quote = None
        elif ch in "\"'":
            quote = ch
            buf.append(ch)
        elif ch == ",":
            items.append("".join(buf).strip())
            buf = []
        else:
            buf.append(ch)
    if "".join(buf).strip():
        items.append("".join(buf).strip())
    return items


def _scalar(s: str):
    s = s.strip()
    if s in ("", "null", "~", "Null", "NULL"):
        return None
    if s in ("true", "True"):
        return True
    if s in ("false", "False"):
        return False
    if re.fullmatch(r"-?\d+", s):
        return int(s)
    if s.startswith('"') and s.endswith('"'):
        return json.loads(s)
    if s.startswith("'") and s.endswith("'"):
        return s[1:-1].replace("''", "'")
    if s.startswith("[") and s.endswith("]"):
        inner = s[1:-1].strip()
        return [_scalar(x) for x in _split_flow(inner)] if inner else []
    return s


def mini_yaml_load(text: str) -> dict:
    """Strict subset: top-level `key: scalar`, `key: [flow list]`, `key:` + `- item` lines."""
    data: dict = {}
    key = None
    for raw in text.splitlines():
        line = _strip_comment(raw)
        if not line.strip():
            continue
        m = re.match(r"^([A-Za-z_][\w-]*):(?:\s+(.*))?$", line)
        if m and not raw[:1].isspace():
            key = m.group(1)
            data[key] = _scalar(m.group(2) or "")
            continue
        m2 = re.match(r"^\s*-\s+(.*)$", line)
        if m2 and key is not None:
            if data[key] is None:
                data[key] = []
            if not isinstance(data[key], list):
                raise ValueError(f"list item under non-list key {key!r}: {raw!r}")
            data[key].append(_scalar(m2.group(1)))
            continue
        raise ValueError(f"unsupported YAML line (keep to the documented subset): {raw!r}")
    return data


def yaml_load(text: str) -> dict:
    if _yaml is not None:
        data = _yaml.safe_load(text)
        if not isinstance(data, dict):
            raise ValueError("YAML block is not a mapping")
        return data
    return mini_yaml_load(text)


def _yscalar(v) -> str:
    if v is None:
        return "null"
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, int):
        return str(v)
    return json.dumps(str(v), ensure_ascii=False)


def yaml_dump(d: dict, order: list[str]) -> str:
    lines = []
    for k in order + [k for k in d if k not in order]:
        v = d.get(k)
        if isinstance(v, list):
            if not v:
                lines.append(f"{k}: []")
            else:
                lines.append(f"{k}:")
                lines += [f"  - {_yscalar(x)}" for x in v]
        else:
            lines.append(f"{k}: {_yscalar(v)}")
    return "\n".join(lines) + "\n"


# --------------------------------------------------------------------------- markdown helpers
def between(text: str, key: str) -> str | None:
    b, e = M[key]
    i, j = text.find(b), text.find(e)
    if i < 0 or j < 0 or j < i:
        return None
    return text[i + len(b):j]


def replace_between(text: str, key: str, inner: str) -> str:
    b, e = M[key]
    i, j = text.find(b), text.find(e)
    if i < 0 or j < 0 or j < i:
        raise CheckFailed(f"markers for '{key}' missing — run `init` or restore them")
    return text[:i + len(b)] + "\n" + inner.strip("\n") + "\n" + text[j:]


def first_yaml_fence(text: str) -> str | None:
    m = re.search(r"```ya?ml[ \t]*\n(.*?)\n```", text, re.S)
    return m.group(1) if m else None


def atomic_write(path: Path, content: str, mode: int | None = None) -> None:
    """Write via a fresh O_EXCL temp file (mkstemp), so a symlink planted at a predictable temp
    name cannot redirect the write; keeps the existing file's mode unless `mode` is given."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if mode is None:
        try:
            mode = stat.S_IMODE(os.lstat(path).st_mode)
        except FileNotFoundError:
            mask = os.umask(0)
            os.umask(mask)
            mode = 0o666 & ~mask
    fd, tmp = tempfile.mkstemp(prefix=f".{path.name}.tmp-", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(content)
            os.fchmod(f.fileno(), mode)
        os.replace(tmp, path)
    except BaseException:
        with contextlib.suppress(FileNotFoundError):
            os.unlink(tmp)
        raise


def append_entry(path: Path, marker: str, body: str) -> bool:
    """Append an entry once; `marker` makes it idempotent."""
    text = path.read_text(encoding="utf-8") if path.exists() else ""
    tag = f"<!-- dual-agent:entry {marker} -->"
    if tag in text:
        return False
    atomic_write(path, text.rstrip("\n") + "\n\n" + tag + "\n" + body.strip("\n") + "\n")
    return True


# --------------------------------------------------------------------------- git helpers
def _git_env(cwd: Path, extra: dict | None = None) -> dict:
    """Environment for a controller git call. A bound task worktree is addressed through its
    verified private git dir (GIT_DIR/GIT_WORK_TREE), never through `<wt>/.git`, which the
    executor can rewrite; GIT_SAFE disables fsmonitor and hooks for every call."""
    env = {k: v for k, v in os.environ.items()
           if k not in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR", "GIT_PREFIX")}
    key = str(Path(cwd).resolve())
    if key in _BOUND_WT:
        env["GIT_DIR"], env["GIT_WORK_TREE"] = _BOUND_WT[key], key
        # .gitattributes come from the committed tree, not from files the executor wrote: worktree
        # attributes could mark content binary (blinding review and the secret scan) or select a
        # filter driver. Needs git >= 2.40.
        env["GIT_ATTR_SOURCE"] = "HEAD"
    env.update(extra or {})
    return env


def git(args: list[str], cwd: Path, check: bool = True, env: dict | None = None) -> str:
    p = subprocess.run(["git", *GIT_SAFE, *args], cwd=cwd, capture_output=True, text=True,
                       env=_git_env(cwd, env))
    if check and p.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} failed in {cwd}: {p.stderr.strip()}")
    return p.stdout


def git_bytes(args: list[str], cwd: Path) -> bytes:
    p = subprocess.run(["git", *GIT_SAFE, *args], cwd=cwd, capture_output=True, env=_git_env(cwd))
    if p.returncode not in (0, 1):
        raise RuntimeError(f"git {' '.join(args)} failed: {p.stderr.decode(errors='replace')}")
    return p.stdout


def git_ok(args: list[str], cwd: Path) -> bool:
    return subprocess.run(["git", *GIT_SAFE, *args], cwd=cwd, capture_output=True,
                          env=_git_env(cwd)).returncode == 0


def private_gitdir_for(root: Path, wt: Path) -> Path | None:
    """The private git dir of linked worktree `wt`, found from the main repository's own
    records (<common>/worktrees/*/gitdir), which the executor cannot write."""
    common = Path(git(["rev-parse", "--path-format=absolute", "--git-common-dir"], root).strip())
    want = wt.resolve()
    for gdf in sorted((common / "worktrees").glob("*/gitdir")):
        try:
            recorded = Path(gdf.read_text().strip())
        except OSError:
            continue
        if recorded.name == ".git" and recorded.parent.resolve() == want:
            return gdf.parent.resolve()
    return None


def gitfile_check(wt: Path) -> tuple[bool, str]:
    """`<wt>/.git` must still be the plain gitfile pointing at the bound private dir. A rewritten
    gitfile would make anyone running git in the worktree execute attacker-chosen config."""
    gd = _BOUND_WT.get(str(wt.resolve()))
    if gd is None:
        return False, "worktree not bound to a private git dir"
    p = wt / ".git"
    try:
        st_ = os.lstat(p)
    except FileNotFoundError:
        return False, ".git missing"
    if not stat.S_ISREG(st_.st_mode) or st_.st_size > 4096:
        return False, ".git is no longer a regular gitfile"
    content = p.read_text(errors="replace").strip()
    if not content.startswith("gitdir: "):
        return False, f".git is not a gitfile ({content[:80]})"
    target = Path(content.removeprefix("gitdir: "))
    if (target if target.is_absolute() else wt / target).resolve() != Path(gd):
        return False, f".git points elsewhere ({content[:120]})"
    return True, "ok"


def pathspec(exclude: list[str]) -> list[str]:
    return ["."] + [f":(exclude){e.rstrip('/')}" for e in exclude]


def untracked(wt: Path, exclude: list[str]) -> list[str]:
    out = git(["ls-files", "--others", "--exclude-standard", "-z", "--", *pathspec(exclude)], wt)
    return sorted(x for x in out.split("\0") if x)


def ignored_new(wt: Path, exclude: list[str]) -> list[str]:
    """Untracked *ignored* files: invisible to `git status`, so listed explicitly. Files under
    the configured scratch_paths (gitignored runtime output such as logs) are left out, except
    always-protected ones (agent instructions, git metadata)."""
    out = git(["ls-files", "--others", "--ignored", "--exclude-standard", "-z", "--",
               *pathspec(exclude)], wt)
    return sorted(x for x in out.split("\0") if x and (always_protected(x)
                                                       or not any(matches(x, s) for s in _SCRATCH)))


def gitlink_paths(wt: Path) -> list[str]:
    out = git(["ls-files", "-s", "-z"], wt)  # reads the index only; never enters a gitlink
    return [e.split("\t", 1)[1] for e in out.split("\0") if e.startswith("160000 ")]


def unsafe_entries(wt: Path) -> list[str]:
    """Nested repositories and touched gitlink directories, found from the index and the file
    system alone, before any git command looks inside the worktree. git recurses into a
    populated gitlink and runs that repository's config (clean filters, fsmonitor); it lists an
    untracked nested repository as one opaque `dir/` entry; and a removed gitlink directory
    would delete the submodule entry on the Human's next `git add -A`. Fails closed on
    unreadable directories."""
    found: list[str] = []
    for rel in gitlink_paths(wt):
        d = wt / rel
        try:
            st_ = os.lstat(d)
        except FileNotFoundError:
            found.append(f"{rel} (gitlink directory removed)")
            continue
        if not stat.S_ISDIR(st_.st_mode):
            found.append(f"{rel} (gitlink path is no longer a directory)")
            continue
        with os.scandir(d) as it:
            found += [f"{rel}/{n} (inside gitlink directory)" for n in sorted(e.name for e in it)[:20]]

    def unreadable(e: OSError) -> None:
        found.append(f"{os.path.relpath(e.filename, wt)} (unreadable directory: {e.strerror})")

    for dirpath, dirnames, filenames in os.walk(wt, onerror=unreadable):  # never follows symlinks
        rel_dir = os.path.relpath(dirpath, wt)
        if rel_dir != "." and (".git" in dirnames or ".git" in filenames):
            found.append(f"{rel_dir}/.git (nested git repository)")
        dirnames[:] = [x for x in dirnames if x != ".git"]
        if len(found) > 50:
            break
    return found


def require_git_safe(wt: Path) -> None:
    bad = unsafe_entries(wt)
    if bad:
        raise UnsafeWorktree(
            f"{wt} holds a nested git repository or a changed gitlink directory ({'; '.join(bad[:5])}). "
            "The controller does not run git there; do not run git or open the worktree in an IDE until a "
            "Human has inspected and removed it")


def index_flag_hits(wt: Path) -> list[str]:
    """Paths marked assume-unchanged (lower-case tag) or skip-worktree (S): both hide edits."""
    out = git(["ls-files", "-v", "-z"], wt)
    return [e[2:] for e in out.split("\0") if e and (e[0].islower() or e[0] == "S")]


def changed_files(wt: Path, baseline: str, exclude: list[str]) -> list[str]:
    require_git_safe(wt)
    out = git(["diff", "--no-renames", "--ignore-submodules=all", "--name-only", "-z", baseline, "--",
               *pathspec(exclude)], wt)
    files = {x for x in out.split("\0") if x}
    files.update(untracked(wt, exclude))
    files.update(ignored_new(wt, exclude))
    return sorted(files)


def file_sha(p: Path) -> str:
    """Hash without following symlinks or blocking on FIFOs/devices."""
    h = hashlib.sha256()
    try:
        st_ = os.lstat(p)
    except FileNotFoundError:
        return hashlib.sha256(b"<missing>").hexdigest()
    if stat.S_ISLNK(st_.st_mode):
        h.update(b"<symlink>" + os.readlink(p).encode(errors="surrogateescape"))
    elif not stat.S_ISREG(st_.st_mode):
        h.update(f"<special {stat.S_IFMT(st_.st_mode)}>".encode())
    else:
        fd = os.open(p, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                h.update(chunk)
        h.update(b"<x>" if st_.st_mode & 0o111 else b"")
    return h.hexdigest()


def fingerprint(wt: Path, baseline: str, exclude: list[str]) -> str:
    """Content hash of the task result: HEAD + diff vs baseline + untracked and ignored new
    files. (A worktree with nested repositories or touched gitlinks is refused before this.)"""
    require_git_safe(wt)
    h = hashlib.sha256()
    h.update(git(["rev-parse", "HEAD"], wt).encode())
    h.update(git_bytes(["diff", "--no-renames", "--ignore-submodules=all", "--binary", "--no-color",
                        "--no-ext-diff", "--no-textconv", baseline, "--", *pathspec(exclude)], wt))
    for f in untracked(wt, exclude) + ["\0ignored"] + ignored_new(wt, exclude):
        h.update(f.encode() + b"\0" + (file_sha(wt / f).encode() if not f.startswith("\0") else b""))
    return h.hexdigest()


def full_diff(wt: Path, baseline: str, exclude: list[str], text: bool = False) -> str:
    """The result as a patch. `text=True` also prints content git would call binary (used for
    the secret scan, so a NUL byte cannot hide a credential)."""
    require_git_safe(wt)
    opts = ["--no-color", "--no-ext-diff", "--no-textconv"] + (["--text"] if text else [])
    parts = [git_bytes(["diff", "--no-renames", "--ignore-submodules=all", *opts, baseline, "--",
                        *pathspec(exclude)], wt).decode(errors="replace")]
    for f in untracked(wt, exclude) + ignored_new(wt, exclude):
        parts.append(git_bytes(["diff", *opts, "--no-index", "--", "/dev/null", f],
                               wt).decode(errors="replace"))
    return "".join(parts)


def secret_hits(wt: Path, baseline: str, exclude: list[str]) -> list[str]:
    return scan_secrets(full_diff(wt, baseline, exclude, text=True))


def result_tree(wt: Path) -> str:
    """Git tree id of the worktree content (tracked + untracked, not ignored), independent of
    whether the Human has committed it yet. Uses a throw-away index."""
    require_git_safe(wt)
    with tempfile.TemporaryDirectory(prefix="dual-agent-idx-") as d:
        env = {"GIT_INDEX_FILE": str(Path(d) / "index")}
        git(["read-tree", "HEAD"], wt, env=env)
        # `git add` ignores diff.ignoreSubmodules, so gitlinks are excluded explicitly
        git(["add", "-A", "--", ".", *[f":(exclude,literal){g}" for g in gitlink_paths(wt)]], wt, env=env)
        return git(["write-tree"], wt, env=env).strip()


def ignored_digest(wt: Path, exclude: list[str]) -> dict[str, str]:
    return {f: file_sha(wt / f) for f in ignored_new(wt, exclude)}


def tree_hash(root: Path, skip_dirs: tuple[str, ...]) -> str:
    h = hashlib.sha256()
    if not root.exists():
        return "absent"
    for p in sorted(root.rglob("*")):
        rel = p.relative_to(root).as_posix()
        if any(rel == s or rel.startswith(s + "/") for s in skip_dirs) or p.is_dir():
            continue
        h.update(rel.encode() + b"\0" + file_sha(p).encode())
    return h.hexdigest()


def sha_file(p: Path) -> str | None:
    return file_sha(p) if p.exists() else None


# --------------------------------------------------------------------------- context
class Ctx:
    def __init__(self, root: Path):
        self.root = root
        self.cdir = root / CONTEXT_REL
        self.var = self.cdir / "var"
        self.tasks = self.cdir / "tasks"
        self.status_md = self.cdir / "STATUS.md"
        self.cfg = load_cfg(self.cdir / "workflow.toml")
        scratch = [str(s) for s in self.cfg["workflow"].get("scratch_paths") or []]
        for s in scratch:
            first = s.strip().removeprefix("./").split("/", 1)[0]
            if s.strip() in ("", ".", "./") or any(c in first for c in "*?[") or s.startswith("/") \
                    or ".." in Path(s).parts or always_protected(s.rstrip("/")) \
                    or any(matches(s.rstrip("/"), p) or matches(p.rstrip("/"), s) for p in MIN_PROTECTED):
                raise Refused(f"workflow.toml: scratch_paths entry {s!r} is too broad or overlaps protected paths")
        _SCRATCH[:] = scratch

    def tdir(self, tid: str) -> Path:
        return self.tasks / tid

    def vdir(self, tid: str) -> Path:
        d = self.var / tid
        d.mkdir(parents=True, exist_ok=True)
        return d

    def implicit_protected(self) -> list[str]:
        extra = [p for p in self.cfg["workflow"].get("implicit_protected") or [] if p not in MIN_PROTECTED]
        return MIN_PROTECTED + extra

    def exclude_for(self, wt: Path) -> list[str]:
        """Task worktrees are always linked worktrees (never this checkout), so nothing is
        excluded from result diffs; kept as a single hook should that ever change."""
        return [CONTEXT_REL] if wt.resolve() == self.root.resolve() else []

    def bind(self, wt: Path | str) -> Path:
        """Verify `wt` is a linked worktree of this repository (not the orchestration checkout)
        and route every controller git call for it through its private git dir."""
        wt = Path(str(wt))
        if not wt.is_dir():
            raise Refused(f"worktree {wt} does not exist")
        if wt.resolve() == self.root.resolve():
            raise Refused("the task worktree must be a linked worktree, not the orchestration checkout "
                          "(its docs/agent/ holds the controller's records): use new-task --create-worktree")
        gd = private_gitdir_for(self.root, wt)
        if gd is None:
            raise Refused(f"{wt} is not a linked worktree of {self.root} (git worktree list)")
        _BOUND_WT[str(wt.resolve())] = str(gd)
        return wt

    def pins(self, tid: str) -> dict:
        return {"packet_sha": sha_file(packet_path(self, tid)),
                "config_sha": sha_file(self.cdir / "workflow.toml")}


def load_cfg(path: Path) -> dict:
    cfg = json.loads(json.dumps(DEFAULT_CFG))
    if path.exists():
        with open(path, "rb") as f:
            user = tomllib.load(f)
        for sec, vals in user.items():
            if isinstance(vals, dict):
                cfg.setdefault(sec, {}).update(vals)
    return cfg


def find_root() -> Path:
    env = os.environ.get("DUAL_AGENT_ROOT")
    if env:
        return Path(env).resolve()
    cwd = Path.cwd()
    try:  # prefer the main worktree: task worktrees may hold stale copies of docs/agent
        common = git(["rev-parse", "--path-format=absolute", "--git-common-dir"], cwd).strip()
        main = Path(common).parent
        if (main / CONTEXT_REL / "STATUS.md").is_file():
            return main.resolve()
    except Exception:
        pass
    for d in [cwd, *cwd.parents]:
        if (d / CONTEXT_REL / "STATUS.md").is_file():
            return d.resolve()
    raise Refused("no docs/agent/STATUS.md found — run `init` in the repository first")


# --------------------------------------------------------------------------- status
def blank_status() -> dict:
    return {"active_task": None, "state": "IDLE", "orchestrator": "claude", "write_owner": "none",
            "baseline_commit": None, "result_ref": None, "branch": None, "worktree": None,
            "review_round": 0, "fix_round": 0, "last_verdict": None, "last_validation": None,
            "executor_sandbox": None, "executor_session": None, "packet_sha": None,
            "config_sha": None, "round_sha": None, "review_sha": None, "blocked_from": None,
            "next_action": "Start a task: dual_agent.py new-task TASK-001 --objective \"...\"",
            "blockers": [], "updated_at": now()}


def read_status(ctx: Ctx) -> dict:
    text = ctx.status_md.read_text(encoding="utf-8")
    inner = between(text, "status")
    block = first_yaml_fence(inner or "")
    if block is None:
        raise Refused("STATUS.md has no controller block — run `init` or restore the markers")
    st = blank_status()
    st.update(mini_yaml_load(block))
    if st["state"] not in STATES:
        raise Refused(f"STATUS.md has unknown state {st['state']!r}")
    st["blockers"] = list(st.get("blockers") or [])
    return st


def write_status(ctx: Ctx, st: dict) -> None:
    st["updated_at"] = now()
    text = ctx.status_md.read_text(encoding="utf-8")
    text = replace_between(text, "status", "```yaml\n" + yaml_dump(st, STATUS_ORDER) + "```")
    if st.get("active_task"):
        meta = {k: st.get(k) for k in STATUS_ORDER}
        atomic_write(ctx.tdir(st["active_task"]) / "meta.json", json.dumps(meta, indent=2) + "\n")
    text = replace_between(text, "history", history_table(ctx))
    atomic_write(ctx.status_md, text)


def history_table(ctx: Ctx) -> str:
    rows = ["| task_id | state | baseline | result_ref | reviews | fixes | updated_at |",
            "|---|---|---|---|---|---|---|"]
    for meta_p in sorted(ctx.tasks.glob("TASK-*/meta.json")):
        m = json.loads(meta_p.read_text())
        rows.append(f"| [{m['active_task']}](tasks/{m['active_task']}/TASK.md) | {m['state']} | "
                    f"`{(m.get('baseline_commit') or '')[:10]}` | {m.get('result_ref') or ''} | "
                    f"{m.get('review_round', 0)} | {m.get('fix_round', 0)} | {m.get('updated_at')} |")
    return "\n".join(rows)


class ControllerLock:
    """Non-blocking exclusive lock: one mutating controller command at a time."""

    def __init__(self, ctx: Ctx):
        ctx.var.mkdir(parents=True, exist_ok=True)
        self.path = ctx.var / "controller.lock"
        self.fh = None

    def __enter__(self):
        self.fh = open(self.path, "a+")
        try:
            fcntl.flock(self.fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            self.fh.close()
            raise Refused("another controller command is running (docs/agent/var/controller.lock)")
        self.fh.seek(0)
        self.fh.truncate()
        self.fh.write(json.dumps({"pid": os.getpid(), "since": now(), "argv": sys.argv[1:]}))
        self.fh.flush()
        return self

    def __exit__(self, *exc):
        fcntl.flock(self.fh, fcntl.LOCK_UN)
        self.fh.close()


def pid_alive(pid: int | None) -> bool:
    if not pid:
        return False
    try:
        os.kill(int(pid), 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def pgid_alive(pgid: int | None) -> bool:
    if not pgid:
        return False
    try:
        os.killpg(int(pgid), 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def executor_lock_state(ctx: Ctx, tid: str) -> tuple[str, dict]:
    """('none'|'live'|'stale', info) for the executor lock of a task. Live while the executor
    or any process left in its process group exists."""
    p = ctx.var / tid / "executor.lock"
    if not p.exists():
        return "none", {}
    try:
        info = json.loads(p.read_text() or "{}")
    except json.JSONDecodeError:
        info = {}
    live = pid_alive(info.get("pid")) or pgid_alive(info.get("pgid"))
    return ("live" if live else "stale"), info


# --------------------------------------------------------------------------- packet
def packet_path(ctx: Ctx, tid: str) -> Path:
    return ctx.tdir(tid) / "TASK.md"


def load_packet(ctx: Ctx, tid: str) -> dict:
    p = packet_path(ctx, tid)
    if not p.exists():
        raise Refused(f"{p.relative_to(ctx.root)} not found")
    block = first_yaml_fence(p.read_text(encoding="utf-8"))
    if block is None:
        raise CheckFailed(f"{p.name}: no ```yaml block with the Task Packet")
    try:
        return yaml_load(block)
    except Exception as e:
        raise CheckFailed(f"{p.name}: cannot parse Task Packet YAML: {e}")


def as_list(v) -> list[str]:
    if v is None:
        return []
    if isinstance(v, str):
        return [] if v.strip().upper() == "N/A" else [v]
    out = [str(x) for x in v]
    return [] if out == ["N/A"] else out


def matches(path: str, pattern: str) -> bool:
    pat = pattern.strip()
    if pat.startswith("./"):
        pat = pat[2:]
    if pat in ("", ".", "*", "**", "./"):
        return True
    if any(c in pat for c in "*?["):
        return fnmatch.fnmatchcase(path, pat) or fnmatch.fnmatchcase(path, pat.rstrip("/") + "/*")
    pat = pat.rstrip("/")
    return path == pat or path.startswith(pat + "/")


def validate_packet(ctx: Ctx, tid: str, pk: dict, check_git: bool = True) -> list[str]:
    errs = []
    for f in PACKET_FIELDS:
        if f not in pk:
            errs.append(f"missing field: {f}")
            continue
        v = pk[f]
        if f in PACKET_SCALARS:
            if not isinstance(v, (str, int)) or not str(v).strip():
                errs.append(f"{f}: must be a non-empty string")
        else:
            if isinstance(v, str) and v.strip().upper() == "N/A":
                v = ["N/A"]
            if not isinstance(v, list) or not v or not all(isinstance(x, (str, int)) for x in v):
                errs.append(f"{f}: must be a non-empty list of strings (use [\"N/A\"] if it truly does not apply)")
                continue
            if f in STRICT_LISTS and as_list(v) == []:
                errs.append(f"{f}: N/A is not allowed — the executor needs a concrete value")
        text = json.dumps(v, ensure_ascii=False)
        if PLACEHOLDER_RE.search(text):
            errs.append(f"{f}: still contains a <FILL ...> / TBD placeholder")
    if errs:
        return errs
    if str(pk["task_id"]) != tid:
        errs.append(f"task_id {pk['task_id']!r} does not match {tid!r}")
    allowed, protected = as_list(pk["allowed_paths"]), as_list(pk["protected_paths"])
    for p in allowed + protected:
        if p.startswith("/") or ".." in Path(p).parts:
            errs.append(f"path {p!r} must be repo-relative without '..'")
    implicit = ctx.implicit_protected()
    for a in allowed:
        norm = posixpath.normpath(a.strip()) if a.strip() else ""
        first = norm.split("/", 1)[0]
        if norm in ("", ".") or any(c in first for c in "*?["):
            errs.append(f"allowed_paths entry {a!r} grants the whole repository or a repo-wide glob — "
                        "start it with a concrete directory or file name")
        for prot in protected + implicit:  # carve-outs (protected inside allowed) are fine
            if matches(a.rstrip("/"), prot):
                errs.append(f"allowed path {a!r} lies inside protected path {prot!r}")
        if always_protected(a.rstrip("/")):
            errs.append(f"allowed path {a!r} is an agent instruction/config or git metadata path (always protected)")
    if check_git:
        try:
            wt = ctx.bind(pk["worktree"])
        except Refused as e:
            return errs + [str(e)]
        if not git_ok(["cat-file", "-e", f"{pk['baseline_commit']}^{{commit}}"], wt):
            errs.append(f"baseline_commit {pk['baseline_commit']} is not a commit in {wt}")
        br = git(["rev-parse", "--abbrev-ref", "HEAD"], wt, check=False).strip()
        if br != str(pk["branch"]):
            errs.append(f"worktree is on branch {br!r}, packet says {pk['branch']!r}")
    return errs


# --------------------------------------------------------------------------- scope & evidence
def always_protected(path: str) -> bool:
    """Agent instruction/config files and git metadata, at any depth."""
    parts = Path(path).parts
    return bool(parts) and (parts[-1] in AGENT_FILE_NAMES or parts[-1] in GIT_META_NAMES
                            or any(p in AGENT_DIR_NAMES or p == ".git" for p in parts))


def check_scope(ctx: Ctx, changed: list[str], pk: dict) -> dict:
    allowed, protected = as_list(pk["allowed_paths"]), as_list(pk["protected_paths"])
    implicit = ctx.implicit_protected()
    prot_hits = [f for f in changed if always_protected(f) or any(matches(f, p) for p in protected + implicit)]
    out_scope = [f for f in changed if f not in prot_hits and not any(matches(f, a) for a in allowed)]
    return {"protected_violations": prot_hits, "out_of_scope": out_scope,
            "ok": not prot_hits and not out_scope}


def scan_secrets(diff: str) -> list[str]:
    hits = []
    for line in diff.splitlines():
        if line.startswith("+") and not line.startswith("+++"):
            for pat in SECRET_PATTERNS:
                if pat.search(line):
                    hits.append(line[:120])
                    break
    return hits


def landlock_abi() -> int:
    try:
        libc = ctypes.CDLL(None, use_errno=True)
        return int(libc.syscall(444, None, ctypes.c_size_t(0), ctypes.c_uint32(1)))
    except Exception:
        return -1


def landlock_restrict(writable: list[str], tcp_ports: list[int] | None = None, scope: bool = True) -> int:
    """Confine this process (and its children) so it can write only beneath `writable` and,
    when `tcp_ports` is a list, open TCP connections only to those ports. On ABI >= 6 it also
    scopes abstract unix sockets and signals to the sandbox. Reads and exec stay unrestricted.
    Returns the ABI used; raises OSError if the requested confinement cannot be applied."""
    libc = ctypes.CDLL(None, use_errno=True)
    abi = landlock_abi()
    if abi < 1:
        raise OSError("Landlock is not available on this kernel")
    w = 0
    for bit in (1, 4, 5, 6, 7, 8, 9, 10, 11, 12):  # WRITE_FILE, REMOVE_*, MAKE_*
        w |= 1 << bit
    if abi >= 2:
        w |= 1 << 13  # REFER
    if abi >= 3:
        w |= 1 << 14  # TRUNCATE
    if abi >= 5:
        w |= 1 << 15  # IOCTL_DEV: no ioctls on devices outside the writable set
    file_rights = w & ((1 << 1) | (1 << 14) | (1 << 15))
    net = 0
    if tcp_ports is not None:
        if abi < 4:
            raise OSError(f"TCP port restriction needs Landlock ABI >= 4 (have {abi}); set tcp_ports = [\"*\"] "
                          "to run with the network unrestricted")
        net = 1 << 1  # CONNECT_TCP (binding stays allowed)
    scoped = 0x3 if scope and abi >= 6 else 0  # ABSTRACT_UNIX_SOCKET | SIGNAL

    class RulesetAttr(ctypes.Structure):
        _fields_ = [("handled_access_fs", ctypes.c_uint64), ("handled_access_net", ctypes.c_uint64),
                    ("scoped", ctypes.c_uint64)]

    class PathBeneath(ctypes.Structure):
        _pack_ = 1
        _fields_ = [("allowed_access", ctypes.c_uint64), ("parent_fd", ctypes.c_int32)]

    class NetPort(ctypes.Structure):
        _fields_ = [("allowed_access", ctypes.c_uint64), ("port", ctypes.c_uint64)]

    attr = RulesetAttr(w, net, scoped)
    size = 24 if scoped else (16 if net else 8)
    rfd = libc.syscall(444, ctypes.byref(attr), ctypes.c_size_t(size), ctypes.c_uint32(0))
    if rfd < 0:
        raise OSError(ctypes.get_errno(), "landlock_create_ruleset failed")
    for p in writable:
        try:
            pfd = os.open(p, os.O_PATH | os.O_CLOEXEC)
        except FileNotFoundError:
            continue
        rights = w if os.path.isdir(p) else file_rights
        rule = PathBeneath(rights, pfd)
        r = libc.syscall(445, ctypes.c_int(rfd), ctypes.c_int(1), ctypes.byref(rule), ctypes.c_uint32(0))
        os.close(pfd)
        if r != 0:
            raise OSError(ctypes.get_errno(), f"landlock_add_rule failed for {p}")
    for port in tcp_ports or []:
        rule = NetPort(net, int(port))
        if libc.syscall(445, ctypes.c_int(rfd), ctypes.c_int(2), ctypes.byref(rule), ctypes.c_uint32(0)) != 0:
            raise OSError(ctypes.get_errno(), f"landlock_add_rule failed for TCP port {port}")
    if libc.prctl(38, 1, 0, 0, 0) != 0:  # PR_SET_NO_NEW_PRIVS
        raise OSError(ctypes.get_errno(), "prctl(PR_SET_NO_NEW_PRIVS) failed")
    if libc.syscall(446, ctypes.c_int(rfd), ctypes.c_uint32(0)) != 0:
        raise OSError(ctypes.get_errno(), "landlock_restrict_self failed")
    os.close(rfd)
    return abi


def _bpf_assemble(prog: list) -> list[tuple[int, int, int, int]]:
    """Tiny BPF assembler: items are ('label', name) or (code, k, jt_label, jf_label)."""
    labels, insns = {}, []
    for item in prog:
        if item[0] == "label":
            labels[item[1]] = len(insns)
        else:
            insns.append(item)
    out = []
    for i, (code, k, jt, jf) in enumerate(insns):
        rel = [0 if lab is None else labels[lab] - i - 1 for lab in (jt, jf)]
        if not all(0 <= r <= 255 for r in rel):
            raise ValueError("BPF jump out of range")
        out.append((code, rel[0], rel[1], k))
    return out


def seccomp_socket_filter(allow_udp: bool, allow_unix: bool) -> None:
    """Allow socket() only for plain TCP over IPv4/IPv6 (protocol 0 or IPPROTO_TCP) and netlink,
    plus plain UDP (0 or IPPROTO_UDP) and AF_UNIX when allowed; block io_uring, which can create
    sockets without the socket syscall. The protocol check matters: Landlock's TCP port rules
    cover only real TCP sockets, so MPTCP or SCTP stream sockets would bypass them. This keeps a
    confined run away from local IPC (D-Bus/systemd, ssh-agent, tmux, docker.sock), UDP
    (ROS 2 DDS) and CAN buses. Needs NO_NEW_PRIVS, which landlock_restrict sets."""
    machine = platform.machine().lower()
    if machine in ("x86_64", "amd64"):
        arch, nr_socket, x32 = 0xC000003E, 41, True
    elif machine in ("aarch64", "arm64"):
        arch, nr_socket, x32 = 0xC00000B7, 198, False
    else:
        raise OSError(f"seccomp socket filter not implemented for {machine}")
    LD, JEQ, JGE, AND, RET = 0x20, 0x15, 0x35, 0x54, 0x06
    ALLOW, EPERM, EACCES = 0x7FFF0000, 0x00050000 | 1, 0x00050000 | 13
    prog = [(LD, 4, None, None), (JEQ, arch, "arch_ok", "eperm"), ("label", "arch_ok"),
            (LD, 0, None, None)]
    if x32:
        prog += [(JGE, 0x40000000, "eperm", "nr_ok"), ("label", "nr_ok")]
    prog += [(JEQ, 425, "eperm", "n2"), ("label", "n2"),  # io_uring_setup
             (JEQ, nr_socket, "sock", "allow"), ("label", "sock"),
             (LD, 16, None, None),  # args[0]: domain
             (JEQ, 2, "type", "d6"), ("label", "d6"), (JEQ, 10, "type", "dnl"), ("label", "dnl"),
             (JEQ, 16, "allow", "dunix"), ("label", "dunix")]
    if allow_unix:
        prog += [(JEQ, 1, "allow", "deny"), ("label", "deny")]
    prog += [(RET, EACCES, None, None), ("label", "type"),
             (LD, 24, None, None), (AND, 0xF, None, None),  # args[1] & SOCK_TYPE_MASK
             (JEQ, 1, "stream", "t2"), ("label", "t2")]
    if allow_udp:
        prog += [(JEQ, 2, "dgram", "deny2"), ("label", "deny2")]
    prog += [(RET, EACCES, None, None),
             ("label", "stream"), (LD, 32, None, None),  # args[2]: protocol
             (JEQ, 0, "allow", "s6"), ("label", "s6"), (JEQ, 6, "allow", "deny3"), ("label", "deny3"),
             (RET, EACCES, None, None)]
    if allow_udp:
        prog += [("label", "dgram"), (LD, 32, None, None),
                 (JEQ, 0, "allow", "u17"), ("label", "u17"), (JEQ, 17, "allow", "deny4"), ("label", "deny4"),
                 (RET, EACCES, None, None)]
    prog += [("label", "allow"), (RET, ALLOW, None, None),
             ("label", "eperm"), (RET, EPERM, None, None)]
    insns = _bpf_assemble(prog)

    class SockFilter(ctypes.Structure):
        _fields_ = [("code", ctypes.c_uint16), ("jt", ctypes.c_uint8), ("jf", ctypes.c_uint8),
                    ("k", ctypes.c_uint32)]

    class SockFprog(ctypes.Structure):
        _fields_ = [("len", ctypes.c_ushort), ("filter", ctypes.POINTER(SockFilter))]

    arr = (SockFilter * len(insns))(*[SockFilter(*i) for i in insns])
    fprog = SockFprog(len(insns), arr)
    libc = ctypes.CDLL(None, use_errno=True)
    if libc.prctl(38, 1, 0, 0, 0) != 0:
        raise OSError(ctypes.get_errno(), "prctl(PR_SET_NO_NEW_PRIVS) failed")
    if libc.prctl(22, 2, ctypes.byref(fprog), 0, 0) != 0:  # PR_SET_SECCOMP, SECCOMP_MODE_FILTER
        raise OSError(ctypes.get_errno(), "seccomp filter installation failed")


def child_env(role: str, run: "RunDir | None" = None, confined: bool = False,
              allow_udp: bool = True) -> dict:
    env = {}
    for k, v in os.environ.items():
        if k.startswith(SCRUB_ENV_PREFIXES):
            continue
        if k.startswith("CLAUDE_CODE_") and not k.startswith(KEEP_CLAUDE_CODE_ENV):
            continue
        env[k] = v
    env["DUAL_AGENT_ROLE"] = role
    if run is not None:
        env["PATH"] = f"{run.shims}{os.pathsep}{env.get('PATH', '')}"
        tmp = str(run.path / "tmp")
        env.update({"TMPDIR": tmp, "TMP": tmp, "TEMP": tmp, "XDG_CACHE_HOME": str(run.path / "cache"),
                    "XDG_RUNTIME_DIR": str(run.path / "runtime"),
                    "PYTHONPYCACHEPREFIX": str(run.path / "pycache")})
    if confined:
        for k in SCRUB_CONFINED_ENV:
            env.pop(k, None)
        env.update(CONFINED_ENV)
        if not allow_udp:  # DNS over TCP, since UDP sockets are blocked
            env["RES_OPTIONS"] = (env.get("RES_OPTIONS", "") + " use-vc").strip()
    return env


def make_shims(d: Path) -> Path:
    """PATH shims that block recursive delegation from inside executor/validation runs."""
    d.mkdir(parents=True, exist_ok=True)
    for name in ("claude", "codex", "dual_agent.py"):
        p = d / name
        p.write_text("#!/bin/sh\necho \"dual-agent recursion guard: '$(basename \"$0\")' is blocked "
                     "inside the $DUAL_AGENT_ROLE role — report back to the Orchestrator instead\" >&2\n"
                     "exit 126\n")
        p.chmod(0o755)
    return d


class RunDir:
    """Fresh private (0700) scratch dir for one agent or validation run: TMPDIR, caches,
    bytecode, PATH shims and the executor's handoff output. Never inside the repository,
    so a confined run cannot reach the controller's records; removed afterwards."""

    def __init__(self, tag: str):
        self.path = Path(tempfile.mkdtemp(prefix=f"dual-agent-{tag}-"))
        for sub in ("tmp", "cache", "runtime", "pycache", "out"):
            (self.path / sub).mkdir(mode=0o700)
        self.shims = make_shims(self.path / "shims")

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        shutil.rmtree(self.path, ignore_errors=True)


def base_writable(wt: Path, run: RunDir, extra: list[str]) -> list[str]:
    """Writable roots of a confined run: the task worktree, its private run dir, a few device
    nodes, plus configured extras. Not the controller's records, not the worktree's git dir."""
    return [str(wt), str(run.path)] + DEV_WRITABLE + [os.path.expanduser(str(x)) for x in extra]


def confine_prefix(sec: dict, allow: list[str]) -> list[str]:
    args = [sys.executable, str(SCRIPT), "confine"]
    for a in allow:
        args += ["--allow", a]
    ports = sec.get("tcp_ports", CONFINE_DEFAULTS["tcp_ports"])
    if ports == "*" or (isinstance(ports, list) and "*" in ports):
        args.append("--tcp-any")
    else:
        for p in ports:
            args += ["--tcp-port", str(int(p))]
    if sec.get("allow_udp"):
        args.append("--allow-udp")
    if sec.get("allow_unix_sockets"):
        args.append("--allow-unix")
    return args + ["--"]


def _descendants(root: int) -> list[tuple[int, str]]:
    """(pid, state) of every process below `root`, from one /proc snapshot."""
    kids: dict[int, list[tuple[int, str]]] = {}
    for d in os.listdir("/proc"):
        if not d.isdigit():
            continue
        try:
            rest = Path(f"/proc/{d}/stat").read_text().rsplit(")", 1)[1].split()
            kids.setdefault(int(rest[1]), []).append((int(d), rest[0]))
        except (OSError, IndexError, ValueError):
            continue
    out, todo = [], [root]
    while todo:
        for pid, state in kids.get(todo.pop(), []):
            out.append((pid, state))
            todo.append(pid)
    return out


def reap_descendants(deadline_s: float = 30.0) -> None:
    """Kill and reap every remaining descendant. The controller is a child subreaper, so orphans
    of a run (even ones that left its process group or session) are re-parented here, not to
    init. Each pass SIGKILLs the whole tree at once, so depth does not matter; passes repeat
    until nothing is left. Raises if processes survive (the run is then BLOCKED)."""
    me, end = os.getpid(), time.monotonic() + deadline_s
    while True:
        desc = _descendants(me)
        if not desc:
            return
        for pid, _ in desc:
            with contextlib.suppress(ProcessLookupError, PermissionError):
                os.kill(pid, signal.SIGKILL)
        while True:  # reap whatever has become our zombie
            try:
                if os.waitpid(-1, os.WNOHANG)[0] == 0:
                    break
            except ChildProcessError:
                break
        if time.monotonic() > end:
            alive = [pid for pid, state in _descendants(me) if state != "Z"]
            if alive:
                raise RuntimeError(f"{len(alive)} process(es) of the run survived SIGKILL: {alive[:10]}")
            return
        time.sleep(0.01)


def run_proc(cmd: list[str], cwd: Path, env: dict, timeout: int, stdin_text: str | None,
             stdout_path: Path, stderr_path: Path, lock_path: Path | None = None,
             lock_info: dict | None = None) -> tuple[int, bool]:
    """Run in a new session. When it exits, times out or the controller is signalled, its
    whole process group and every re-parented descendant are killed: nothing outlives a run."""
    try:
        ctypes.CDLL(None, use_errno=True).prctl(36, 1, 0, 0, 0)  # PR_SET_CHILD_SUBREAPER
    except Exception:
        pass
    with open(stdout_path, "wb") as out, open(stderr_path, "wb") as err:
        proc = subprocess.Popen(cmd, cwd=cwd, env=env, stdin=subprocess.PIPE if stdin_text is not None else subprocess.DEVNULL,
                                stdout=out, stderr=err, start_new_session=True)
        pgid = proc.pid
        if lock_path is not None:
            atomic_write(lock_path, json.dumps({**(lock_info or {}), "pid": proc.pid, "pgid": pgid,
                                                "controller_pid": os.getpid(), "started": now()}))

        def _kill_all() -> None:
            for sig, wait in ((signal.SIGTERM, 5), (signal.SIGKILL, 5)):
                try:
                    os.killpg(pgid, sig)
                except (ProcessLookupError, PermissionError):
                    pass
                try:
                    proc.wait(wait)
                except subprocess.TimeoutExpired:
                    pass
            reap_descendants()

        def _on_signal(signum, frame):
            _kill_all()
            raise KeyboardInterrupt()

        old = {s: signal.signal(s, _on_signal) for s in (signal.SIGINT, signal.SIGTERM)}
        try:
            if stdin_text is not None:
                try:
                    proc.stdin.write(stdin_text.encode())
                    proc.stdin.close()
                except BrokenPipeError:
                    pass
            try:
                return proc.wait(timeout=timeout), False
            except subprocess.TimeoutExpired:
                return -9, True
        finally:
            _kill_all()
            for s, h in old.items():
                signal.signal(s, h)
            if lock_path is not None and lock_path.exists():
                lock_path.unlink()


def run_validation(ctx: Ctx, pk: dict, rnd: int) -> list[dict]:
    wt = ctx.bind(pk["worktree"])
    tid = str(pk["task_id"])
    vdir = ctx.vdir(tid)
    cfgv = ctx.cfg["validation"]
    confine = bool(cfgv.get("confine"))
    results = []
    stamp = dt.datetime.now().strftime("%Y%m%dT%H%M%S")
    for i, cmd in enumerate(as_list(pk["validation_commands"])):
        log = vdir / f"validation-r{rnd}-{stamp}-{i}.log"
        t0 = dt.datetime.now()
        with RunDir(f"{tid}-v{rnd}-{i}") as run:
            full = ["bash", "-c", cmd]
            if confine:
                full = confine_prefix(cfgv, base_writable(wt, run, list(cfgv.get("extra_writable") or []))) + full
            venv = child_env("validation", run, confined=confine, allow_udp=bool(cfgv.get("allow_udp")))
            venv["PYTHONDONTWRITEBYTECODE"] = "1"  # no bytecode litter in the result diff
            rc, timed_out = run_proc(full, wt, venv, int(cfgv["timeout_sec"]),
                                     None, log, log.with_suffix(".stderr.log"))
        dur = (dt.datetime.now() - t0).total_seconds()
        out = log.read_text(errors="replace") + log.with_suffix(".stderr.log").read_text(errors="replace")
        results.append({"command": cmd, "exit_code": rc, "timed_out": timed_out,
                        "duration_s": round(dur, 2), "confined": confine,
                        "result": "pass" if rc == 0 and not timed_out else "fail",
                        "output_tail": out[-2500:], "log": str(log.relative_to(ctx.root))})
    return results


# --------------------------------------------------------------------------- records
def round_path(ctx: Ctx, tid: str, n: int) -> Path:
    return ctx.tdir(tid) / f"round-r{n}.json"


def review_path(ctx: Ctx, tid: str, n: int) -> Path:
    return ctx.tdir(tid) / f"review-r{n}.json"


def triage_path(ctx: Ctx, tid: str, n: int) -> Path:
    return ctx.tdir(tid) / f"triage-r{n}.json"


def load_dispositions(ctx: Ctx, tid: str, n: int) -> dict:
    t = load_json(triage_path(ctx, tid, n))
    return dict((t or {}).get("dispositions") or {})


def load_orchestrator_findings(ctx: Ctx, tid: str, n: int) -> list:
    t = load_json(triage_path(ctx, tid, n))
    return list((t or {}).get("orchestrator_findings") or [])


SEVERITIES = ("P0", "P1", "P2", "P3")


def parse_added_finding(spec_: str, fid: str) -> dict:
    """`P2|location|what is wrong|how to fix (optional)` -> a finding in the reviewer's shape."""
    parts = [x.strip() for x in spec_.split("|")]
    if len(parts) < 3 or parts[0] not in SEVERITIES or not parts[1] or not parts[2]:
        raise Refused(f"--add needs 'P0..P3|location|what is wrong|how to fix (optional)', got {spec_!r}")
    fix = parts[3] if len(parts) > 3 and parts[3] else "see the impact"
    return {"finding_id": fid, "severity": parts[0], "confidence": "confirmed", "location": parts[1],
            "evidence": "Orchestrator observation (outside the reviewer's evidence)", "impact": parts[2],
            "suggested_fix": fix, "validation": "re-run every validation command; the Orchestrator re-checks it",
            "source": "orchestrator"}


def validation_marker(rec: dict) -> str:
    return f"validation {rec['task_id']} r{rec['round']} {rec['fingerprint'][:12]}"


def load_json(p: Path) -> dict | None:
    return json.loads(p.read_text()) if p.exists() else None


def save_json(p: Path, d: dict) -> None:
    atomic_write(p, json.dumps(d, indent=2, ensure_ascii=False) + "\n")


def validation_entry(ctx: Ctx, rec: dict) -> None:
    tid, n = rec["task_id"], rec["round"]
    lines = [f"### {tid} · round r{n} · {'PASS' if rec['validation_ok'] else 'FAIL'} · {rec['recorded_at']}",
             f"- Source: {rec['source']} · executor sandbox: {rec.get('sandbox')} · worktree: `{rec['worktree']}`",
             f"- Baseline `{rec['baseline_commit']}` → result `{rec['result_ref']}` (fingerprint `{rec['fingerprint'][:12]}`)",
             f"- Changed files ({len(rec['changed_files'])}): " + (", ".join(f"`{f}`" for f in rec['changed_files'][:20]) or "none"),
             f"- Scope: {'ok' if rec['scope']['ok'] else 'VIOLATION ' + json.dumps(rec['scope'])}"
             f" · secrets scan: {'clean' if not rec['secrets'] else str(len(rec['secrets'])) + ' hit(s)'}"
             + (" · context tamper: YES" if rec.get("context_tampered") else ""),
             *([f"- Problems: {'; '.join(rec['problems'])}"] if rec.get("problems") else []),
             "", "| command (controller-verified) | exit | result | duration | log |", "|---|---|---|---|---|"]
    for v in rec["validation"]:
        lines.append(f"| `{v['command']}` | {v['exit_code']} | {v['result']} | {v['duration_s']}s | `{v['log']}` |")
    ho = rec.get("handoff") or {}
    claimed = ho.get("validation_results") or []
    if claimed:
        lines += ["", "Executor-reported (not used for the gate):"]
        lines += [f"- `{c.get('command')}` → {c.get('result')} (exit {c.get('exit_code')})" for c in claimed]
    if rec.get("not_run"):
        lines += ["", "Not run: " + "; ".join(rec["not_run"])]
    lines.append(f"- Record: `{CONTEXT_REL}/tasks/{tid}/round-r{n}.json`")
    append_entry(ctx.cdir / "VALIDATION.md", validation_marker(rec), "\n".join(lines))


def review_entry(ctx: Ctx, tid: str, n: int, rv: dict) -> None:
    r = rv["review"]
    lines = [f"### {tid} · review r{n} · verdict {r['verdict']} · {rv['recorded_at']}",
             f"- Reviewer: {rv['source']} · bundle `{rv['bundle']}` · fingerprint `{rv['fingerprint'][:12]}`",
             f"- Summary: {r['summary']}", "",
             "| criterion | status | evidence |", "|---|---|---|"]
    lines += [f"| {c['criterion']} | {c['status']} | {c['evidence'][:160]} |" for c in r["acceptance_criteria"]]
    if r["findings"]:
        lines += ["", "| finding | sev | conf | location | impact | disposition |", "|---|---|---|---|---|---|"]
        lines += [f"| r{n}/{f['finding_id']} | {f['severity']} | {f['confidence']} | `{f['location']}` | "
                  f"{f['impact'][:120]} | pending |" for f in r["findings"]]
    else:
        lines.append("\nNo findings.")
    if r.get("scope_notes"):
        lines.append("\nScope notes: " + "; ".join(r["scope_notes"]))
    if rv.get("adjustments"):
        lines.append("\nController adjustments: " + "; ".join(rv["adjustments"]))
    lines.append(f"- Record: `{CONTEXT_REL}/tasks/{tid}/review-r{n}.json`")
    append_entry(ctx.cdir / "REVIEW.md", f"review {tid} r{n}", "\n".join(lines))


def validate_review(r: dict) -> list[str]:
    errs = []
    if r.get("verdict") not in ("PASS", "CHANGES_REQUESTED", "BLOCKED"):
        errs.append(f"verdict must be PASS / CHANGES_REQUESTED / BLOCKED, got {r.get('verdict')!r}")
    if not isinstance(r.get("summary"), str):
        errs.append("summary missing")
    if not isinstance(r.get("acceptance_criteria"), list) or not isinstance(r.get("findings"), list):
        return errs + ["acceptance_criteria and findings must be lists"]
    if not all(isinstance(x, dict) for x in r["acceptance_criteria"] + r["findings"]):
        return errs + ["acceptance_criteria and findings entries must be objects"]
    for c in r.get("acceptance_criteria") or []:
        if c.get("status") not in ("met", "unmet", "unverified") or not isinstance(c.get("criterion"), str) \
                or not isinstance(c.get("evidence"), str):
            errs.append(f"bad acceptance_criteria entry: {c}")
    seen = set()
    for f in r.get("findings") or []:
        for k in ("finding_id", "severity", "confidence", "location", "evidence", "impact",
                  "suggested_fix", "validation"):
            if not isinstance(f.get(k), str):
                errs.append(f"finding missing {k}: {f}")
        if f.get("severity") not in SEVERITIES:
            errs.append(f"finding {f.get('finding_id')}: bad severity {f.get('severity')}")
        if f.get("confidence") not in ("confirmed", "suspected"):
            errs.append(f"finding {f.get('finding_id')}: bad confidence {f.get('confidence')}")
        if f.get("finding_id") in seen:
            errs.append(f"duplicate finding_id {f.get('finding_id')}")
        seen.add(f.get("finding_id"))
    if not isinstance(r.get("findings"), list):
        errs.append("findings must be a list")
    r.setdefault("scope_notes", [])
    return errs


# --------------------------------------------------------------------------- task helpers
def require_active(st: dict, tid: str) -> None:
    if st.get("active_task") != tid:
        raise Refused(f"{tid} is not the active task (active: {st.get('active_task')})")


def require_no_live_executor(ctx: Ctx, tid: str) -> None:
    state, info = executor_lock_state(ctx, tid)
    if state == "live":
        raise Refused(f"executor still running (pid {info.get('pid')}); a second writer is not allowed. "
                      "Wait for it, or stop it and run `resume`.")


def pin_problems(ctx: Ctx, st: dict, tid: str) -> list[str]:
    """The Task Packet and workflow.toml are pinned at `ready`: scope, criteria, validation and
    limits cannot be changed mid-task (re-plan instead)."""
    cur, out = ctx.pins(tid), []
    for k, what in (("packet_sha", "Task Packet (TASK.md)"), ("config_sha", "docs/agent/workflow.toml")):
        if st.get(k) and cur[k] != st[k]:
            out.append(f"{what} changed after `ready`")
        if not st.get(k):
            out.append(f"{k} not pinned (task was made ready by an older controller: re-run `ready`)")
    return out


def require_pins(ctx: Ctx, st: dict, tid: str) -> None:
    probs = pin_problems(ctx, st, tid)
    if probs:
        raise Refused("; ".join(probs) + " — scope and criteria are frozen once a task is READY. Restore "
                      "the file, or re-plan: `unblock --to PLAN` (before any round) or a new task.")


def record_problems(ctx: Ctx, st: dict, tid: str, n: int) -> list[str]:
    """Round and review records are write-once; STATUS keeps their hashes."""
    out = []
    for key, p in (("round_sha", round_path(ctx, tid, n)), ("review_sha", review_path(ctx, tid, n))):
        if p.exists() and st.get(key) and file_sha(p) != st[key]:
            out.append(f"{p.name} was modified after the controller wrote it")
        if p.exists() and not st.get(key):
            out.append(f"{p.name} exists but STATUS has no {key} (recorded by an older controller or by hand)")
    return out


def require_validation_confinement(ctx: Ctx) -> None:
    if ctx.cfg["validation"].get("confine") and landlock_abi() < 1:
        raise Refused("validation runs confined but Landlock is unavailable on this kernel; a Human may "
                      "set [validation] confine = false in docs/agent/workflow.toml (recorded in DECISIONS.md)")


def block(ctx: Ctx, st: dict, reason: str, frm: str | None = None) -> None:
    if st["state"] != "BLOCKED":
        st["blocked_from"] = frm or st["state"]
    st["state"] = "BLOCKED"
    st["write_owner"] = "none"
    if reason not in st["blockers"]:
        st["blockers"].append(reason)
    st["next_action"] = "Resolve blocker (see blockers), then `resume` for options; Human decision may be required"
    write_status(ctx, st)


def tasks_table(ctx: Ctx) -> str:
    rows = ["| task_id | objective | packet |", "|---|---|---|"]
    for tp in sorted(ctx.tasks.glob("TASK-*/TASK.md")):
        tid = tp.parent.name
        try:
            obj = str(load_packet(ctx, tid).get("objective", ""))
        except Exception:
            obj = "(unparseable packet)"
        rows.append(f"| {tid} | {obj[:100]} | [TASK.md](tasks/{tid}/TASK.md) |")
    return "\n".join(rows)


def refresh_plan(ctx: Ctx) -> None:
    plan = ctx.cdir / "PLAN.md"
    if plan.exists() and between(plan.read_text(), "tasks") is not None:
        atomic_write(plan, replace_between(plan.read_text(), "tasks", tasks_table(ctx)))


def worktree_of(st: dict) -> Path:
    return Path(str(st["worktree"]))


def preflight_native_sandbox(ctx: Ctx, mode: str) -> tuple[bool, str]:
    codex = os.environ.get("DUAL_AGENT_CODEX_BIN") or ctx.cfg["executor"]["command"]
    try:
        p = subprocess.run([codex, "sandbox", "-c", f'sandbox_mode="{mode}"', "--", "true"],
                           capture_output=True, text=True, timeout=60, cwd=ctx.root)
    except Exception as e:
        return False, f"cannot run codex sandbox preflight: {e}"
    return p.returncode == 0, (p.stderr or p.stdout).strip()[-300:]


def resolve_sandbox(ctx: Ctx, args) -> tuple[str, str]:
    mode = getattr(args, "sandbox", None) or ctx.cfg["executor"]["sandbox"]
    if mode not in SANDBOX_MODES:
        raise Refused(f"unknown executor sandbox {mode!r}; choose one of {SANDBOX_MODES}")
    approval = (getattr(args, "approval", None) or ctx.cfg["executor"].get("approval") or "").strip()
    if mode in ("workspace-write", "read-only"):
        ok, detail = preflight_native_sandbox(ctx, mode)
        if not ok:
            raise Refused(
                f"Codex native sandbox '{mode}' is unusable on this host ({detail}). Options needing a "
                "Human decision: fix the host (e.g. AppArmor profile allowing bubblewrap user namespaces), or "
                "approve sandbox = \"landlock\" (controller-enforced write confinement) in docs/agent/workflow.toml "
                "with executor.approval set. See docs/agent/RUNBOOK.md §5.")
    elif mode == "landlock":
        if landlock_abi() < 1:
            raise Refused("sandbox 'landlock' requested but Landlock is unavailable on this kernel")
        if not approval:
            raise Refused("sandbox 'landlock' runs Codex without its own sandbox (writes, sockets and TCP ports "
                          "confined by the controller): requires a Human approval note (executor.approval or --approval)")
    else:
        if not approval:
            raise Refused("sandbox 'danger-full-access' is unconfined: requires a Human approval note")
    return mode, approval


def build_executor_prompt(ctx: Ctx, pk: dict, findings_md: str) -> str:
    tpl = (ctx.cdir / "prompts" / "executor.md").read_text(encoding="utf-8")
    pk_text = yaml_dump({k: pk[k] for k in PACKET_FIELDS}, PACKET_FIELDS)
    return (tpl.replace("{{AGENTS_PATH}}", str(ctx.root / "AGENTS.md"))
               .replace("{{IMPLICIT_PROTECTED}}", ", ".join(f"`{p}`" for p in ctx.implicit_protected()))
               .replace("{{TASK_PACKET}}", pk_text.rstrip("\n"))
               .replace("{{FINDINGS_SECTION}}", findings_md))


def codex_home_dir(ctx: Ctx, tid: str) -> Path:
    """Per-task private CODEX_HOME for executor runs, outside the repository. Everything but
    the login and `sessions/` (kept for forensics) is wiped before each run."""
    base = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local" / "state") / "dual-agent"
    key = hashlib.sha256(str(ctx.root.resolve()).encode()).hexdigest()[:12]
    return base / f"{ctx.root.name}-{key}" / tid / "codex-home"


CODEX_HOME_KEEP = {"auth.json", "sessions"}


def retire_codex_home(ctx: Ctx, tid: str) -> str | None:
    """At the end of a task, delete the private home's copy of the Codex login."""
    p = codex_home_dir(ctx, tid) / "auth.json"
    try:
        os.unlink(p)
    except FileNotFoundError:
        return None
    return f"removed the private Codex login copy {p}"


def _user_codex_home() -> Path:
    return Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")


def _toml_value(v) -> str:
    return ("true" if v else "false") if isinstance(v, bool) else (str(v) if isinstance(v, int) else json.dumps(str(v)))


def seed_codex_home(home: Path) -> bytes | None:
    """(Re)create the executor's private Codex home: model settings only (no MCP servers,
    plugins, notify hooks, skills or memories from the user's home) plus a copy of the login.
    Returns the user's auth.json bytes as seeded, for the copy-back check."""
    home.mkdir(parents=True, exist_ok=True)
    chain = [home, *home.parents][:4]  # codex-home, <task>, <repo>-<key>, dual-agent
    names = [d.name for d in chain]
    for d in chain[:names.index("dual-agent") + 1 if "dual-agent" in names else 1]:
        os.chmod(d, 0o700)
    for e in os.scandir(home):  # whatever an earlier run left: config, AGENTS.md, skills, planted temp files
        if e.name in CODEX_HOME_KEEP and not e.is_symlink():
            continue
        if e.is_dir(follow_symlinks=False):
            shutil.rmtree(e.path)
        else:
            os.unlink(e.path)
    try:
        with open(_user_codex_home() / "config.toml", "rb") as f:
            user = tomllib.load(f)
    except (OSError, tomllib.TOMLDecodeError):
        user = {}
    lines = ["# Generated by dual_agent.py for confined executor runs: model settings only.",
             "# Rewritten before every run; edit the user's Codex config or workflow.toml instead."]
    for k in ("model", "model_provider", "model_reasoning_effort", "model_reasoning_summary", "model_verbosity"):
        if isinstance(user.get(k), (str, int, bool)):
            lines.append(f"{k} = {_toml_value(user[k])}")
    prov = (user.get("model_providers") or {}).get(user.get("model_provider") or "")
    if isinstance(prov, dict):
        lines.append(f"[model_providers.{json.dumps(user['model_provider'])}]")
        lines += [f"{k} = {_toml_value(v)}" for k, v in prov.items() if isinstance(v, (str, int, bool))]
    atomic_write(home / "config.toml", "\n".join(lines) + "\n", mode=0o600)
    ua = _user_codex_home() / "auth.json"
    if not ua.is_file():
        return None
    data = ua.read_bytes()
    fd, tmp = tempfile.mkstemp(prefix=".auth.json.seed-", dir=home)
    with os.fdopen(fd, "wb") as f:
        f.write(data)
    os.replace(tmp, home / "auth.json")
    return data


def copy_back_auth(home: Path, seeded: bytes | None) -> str:
    """If Codex refreshed its login inside the private home, carry the new tokens back to the
    user's auth.json (refresh tokens rotate), but only when the user's file is unchanged
    since seeding and the account identity is the same."""
    if seeded is None:
        return "no login file"
    try:
        fd = os.open(home / "auth.json", os.O_RDONLY | os.O_NOFOLLOW)
        with os.fdopen(fd, "rb") as f:
            new = f.read(1 << 16)
    except OSError:
        return "private auth.json missing"
    if new == seeded:
        return "unchanged"
    ua = _user_codex_home() / "auth.json"
    if not ua.is_file() or ua.read_bytes() != seeded:
        return "not copied back: the user's auth.json changed during the run"
    try:
        n, o = json.loads(new), json.loads(seeded)
    except json.JSONDecodeError:
        return "not copied back: refreshed auth.json is not JSON"
    ident = lambda d: (d.get("auth_mode"), d.get("OPENAI_API_KEY"), (d.get("tokens") or {}).get("account_id"))
    if not isinstance(n, dict) or set(n) - set(o) or ident(n) != ident(o):
        return "not copied back: refreshed auth.json changed keys or account identity"
    fd, tmp = tempfile.mkstemp(prefix=".auth.json.dual-agent-", dir=ua.parent)
    with os.fdopen(fd, "wb") as f:
        f.write(new)
    os.replace(tmp, ua)
    return "refreshed login copied back to the user's auth.json"


def collect_handoff(src: Path, dst: Path) -> tuple[bool, str]:
    """Copy the executor's handoff from its run dir into the controller's records without
    following symlinks and with a size cap."""
    try:
        fd = os.open(src, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except FileNotFoundError:
        return False, "no handoff written"
    except OSError as e:
        return False, f"handoff unreadable ({e})"
    with os.fdopen(fd, "rb") as f:
        if not stat.S_ISREG(os.fstat(f.fileno()).st_mode):
            return False, "handoff is not a regular file"
        data = f.read(HANDOFF_MAX_BYTES + 1)
    if len(data) > HANDOFF_MAX_BYTES:
        return False, f"handoff larger than {HANDOFF_MAX_BYTES} bytes"
    if not data.strip():
        return False, "handoff empty"
    dst.write_bytes(data)
    return True, ""


def run_executor(ctx: Ctx, st: dict, pk: dict, rnd: int, findings_md: str, mode: str) -> dict:
    """Run Codex once (with bounded retry when nothing changed). Returns run info."""
    tid = str(pk["task_id"])
    wt = ctx.bind(pk["worktree"])
    vdir = ctx.vdir(tid)
    ex = ctx.cfg["executor"]
    codex = os.environ.get("DUAL_AGENT_CODEX_BIN") or shutil.which(ex["command"]) or ex["command"]
    prompt = build_executor_prompt(ctx, pk, findings_md)
    (vdir / f"prompt-r{rnd}.md").write_text(prompt, encoding="utf-8")
    handoff = vdir / f"handoff-r{rnd}.json"
    schema = ctx.cdir / "schemas" / "handoff.schema.json"
    native = mode if mode in ("workspace-write", "read-only") else "danger-full-access"
    confined = mode == "landlock"
    home = codex_home_dir(ctx, tid) if confined and ex.get("private_codex_home", True) else None
    excl = ctx.exclude_for(wt)
    attempts = 1 + max(0, int(ex.get("retries", 1)))
    stamp = dt.datetime.now().strftime("%Y%m%dT%H%M%S")
    info: dict = {}
    for attempt in range(1, attempts + 1):
        if handoff.exists():
            handoff.unlink()
        log = vdir / f"codex-r{rnd}-{stamp}-a{attempt}.jsonl"  # unique per dispatch: evidence is never overwritten
        with RunDir(f"{tid}-r{rnd}-a{attempt}") as run:
            out = run.path / "out" / "handoff.json"
            cmd = [codex, "exec", "-C", str(wt), "-s", native, "--output-schema", str(schema),
                   "-o", str(out), "--json", "--color", "never"]
            if ex.get("model"):
                cmd += ["-m", ex["model"]]
            cmd += [str(a) for a in ex.get("extra_args", [])] + ["-"]
            env = child_env("executor", run, confined=confined, allow_udp=bool(ex.get("allow_udp")))
            seeded = None
            if confined:
                allow = base_writable(wt, run, list(ex.get("extra_writable") or []))
                if home is not None:
                    seeded = seed_codex_home(home)
                    env["CODEX_HOME"] = str(home)
                    allow.append(str(home))
                else:  # Human opted out of the private home: the user's Codex home is writable
                    allow.append(str(_user_codex_home()))
                cmd = confine_prefix(ex, allow) + cmd
            fp_before = fingerprint(wt, str(pk["baseline_commit"]), excl)
            rc, timed_out = run_proc(cmd, wt, env, int(ex["timeout_sec"]), prompt, log,
                                     log.with_suffix(".stderr.log"), vdir / "executor.lock",
                                     {"task_id": tid, "round": rnd, "attempt": attempt, "sandbox": mode})
            auth_note = copy_back_auth(home, seeded) if home is not None else None
            ho_ok, ho_err = collect_handoff(out, handoff)
        session = None
        for line in log.read_text(errors="replace").splitlines():
            try:
                ev = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(ev, dict) and ev.get("thread_id"):
                session = str(ev["thread_id"])
                break
        info = {"rc": rc, "timed_out": timed_out, "attempt": attempt, "session": session,
                "log": str(log.relative_to(ctx.root)), "handoff": handoff if ho_ok else None,
                "handoff_error": ho_err, "codex_home": str(home) if home else None, "auth": auth_note}
        if auth_note and auth_note != "unchanged":
            say(f"codex login: {auth_note}")
        if rc == 0 and ho_ok:
            return info
        unchanged = not unsafe_entries(wt) and fingerprint(wt, str(pk["baseline_commit"]), excl) == fp_before
        if timed_out or not unchanged:
            break  # never retry a writer that already changed the tree or hung
        say(f"executor attempt {attempt} failed (rc={rc}, {ho_err or 'handoff ok'}) without changing the tree"
            + ("; retrying" if attempt < attempts else ""))
    return info


def finalize_round(ctx: Ctx, st: dict, pk: dict, rnd: int, handoff, source: str,
                   mode: str | None, ctx_tampered: bool = False, not_run: list[str] | None = None) -> dict:
    """TEST stage. Any controller error here moves the task to BLOCKED instead of leaving it
    in TEST with half-written evidence."""
    try:
        return _finalize_round(ctx, st, pk, rnd, handoff, source, mode, ctx_tampered, not_run)
    except AgentFailed:
        raise
    except Exception as e:
        block(ctx, st, f"r{rnd}: controller error during TEST ({e.__class__.__name__}: {e}); "
                       "evidence incomplete", frm="TEST")
        raise AgentFailed(f"controller error during TEST: {e}; task BLOCKED")


def _finalize_round(ctx: Ctx, st: dict, pk: dict, rnd: int, handoff, source: str,
                    mode: str | None, ctx_tampered: bool, not_run: list[str] | None) -> dict:
    """Integrity, scope and secret checks + controller-run validation; record evidence; move state."""
    tid = str(pk["task_id"])
    wt = ctx.bind(pk["worktree"])
    base = str(pk["baseline_commit"])
    excl = ctx.exclude_for(wt)
    st["state"] = "TEST"
    st["write_owner"] = "none"
    write_status(ctx, st)
    old = round_path(ctx, tid, rnd)
    if old.exists():  # re-verification of the same round: keep the superseded record
        old.rename(old.with_name(f"round-r{rnd}.superseded-{dt.datetime.now():%Y%m%dT%H%M%S%f}.json"))
    problems = []
    gf_ok, gf_detail = gitfile_check(wt)
    if not gf_ok:
        problems.append(f"worktree git link tampered ({gf_detail}): do not run git in {wt} until a Human restores it")
    flagged = index_flag_hits(wt)
    if flagged:
        problems.append(f"index entries marked assume-unchanged/skip-worktree (they hide edits): {flagged[:10]}")
    unsafe = unsafe_entries(wt)  # checked before any git command looks inside the worktree
    if unsafe:
        problems.append("nested git repository or changed gitlink directory (git was not run there; do not run "
                        f"git or open the worktree in an IDE until a Human removes it): {unsafe[:10]}")
        changed, diff, secrets = [], "", []
        scope = {"protected_violations": [], "out_of_scope": [], "ok": False, "not_checked": "unsafe worktree"}
    else:
        changed = changed_files(wt, base, excl)
        scope = check_scope(ctx, changed, pk)
        diff = full_diff(wt, base, excl)
        secrets = secret_hits(wt, base, excl)
    head = git(["rev-parse", "HEAD"], wt).strip()
    head_moved = head != git(["rev-parse", base], wt).strip()
    vdir = ctx.vdir(tid)
    (vdir / f"result-r{rnd}.patch").write_text(diff, encoding="utf-8")
    if not unsafe and not scope["ok"]:
        problems.append(f"scope violation: protected={scope['protected_violations']} out_of_scope={scope['out_of_scope']}")
    if secrets:
        problems.append(f"possible secrets in diff ({len(secrets)} line(s))")
    if ctx_tampered:
        problems.append("shared context (docs/agent) changed during the executor run")
    ho = handoff if isinstance(handoff, dict) else {}
    if handoff is not None and not isinstance(handoff, dict):
        problems.append("handoff is not a JSON object")
    elif handoff is not None:
        if str(ho.get("task_id")) != tid or str(ho.get("baseline_commit")) != base:
            problems.append("handoff task_id/baseline_commit do not match the packet")
        if not isinstance(ho.get("ready_for_review"), bool):
            problems.append("handoff ready_for_review is not a boolean")
        if not isinstance(ho.get("changed_files", []), list):
            problems.append("handoff changed_files is not a list")
    if ctx.cfg["validation"].get("confine") and landlock_abi() < 1:
        problems.append("validation confinement (Landlock) unavailable — a Human may set [validation] confine = false")
    unsafe_fp = lambda bad: "unsafe-" + hashlib.sha256("\n".join(bad).encode()).hexdigest()
    fp_pre = unsafe_fp(unsafe) if unsafe else fingerprint(wt, base, excl)
    validation = [] if problems else run_validation(ctx, pk, rnd)
    v_ok = bool(validation) and all(v["result"] == "pass" for v in validation)
    post_unsafe = unsafe_entries(wt) if validation else []
    if post_unsafe:
        problems.append(f"validation commands created a nested git repository or touched a gitlink: {post_unsafe[:10]}")
        unsafe = post_unsafe
    fp = unsafe_fp(unsafe) if unsafe else (fingerprint(wt, base, excl) if validation else fp_pre)
    if validation and not post_unsafe and fp != fp_pre:
        side = sorted(set(changed_files(wt, base, excl)) ^ set(changed))
        problems.append(f"validation commands modified the worktree ({side or 'tracked content'}); "
                        "make them side-effect free, or list gitignored runtime-output dirs in "
                        "[workflow] scratch_paths")
    result_ref = head if head_moved else f"worktree-diff:{fp[:12]}"
    claimed_raw = ho.get("changed_files") if isinstance(ho.get("changed_files"), list) else []
    claimed = sorted({str(x) for x in claimed_raw})
    rec = {"task_id": tid, "round": rnd, "source": source, "sandbox": mode, "recorded_at": now(),
           "worktree": str(wt), "baseline_commit": base, "head": head, "head_moved": head_moved,
           "result_ref": result_ref, "fingerprint": fp, "changed_files": changed,
           "claimed_changed_files_mismatch": sorted(set(claimed) ^ set(changed)) if handoff is not None else [],
           "scope": scope, "secrets": secrets, "context_tampered": ctx_tampered,
           "gitfile_ok": gf_ok, "index_flags": flagged, "unsafe_entries": unsafe,
           "validation": validation, "validation_ok": v_ok, "problems": problems,
           "not_run": not_run or [], "handoff": handoff,
           "patch": str((vdir / f"result-r{rnd}.patch").relative_to(ctx.root))}
    save_json(round_path(ctx, tid, rnd), rec)
    validation_entry(ctx, rec)
    st["round_sha"] = file_sha(round_path(ctx, tid, rnd))
    st["result_ref"] = result_ref
    st["last_validation"] = f"r{rnd}: {'pass' if v_ok else 'fail'} ({len(validation)} cmd) @ {rec['recorded_at']}"
    ready = ho.get("ready_for_review") is True if handoff is not None else True
    if problems:
        block(ctx, st, f"r{rnd}: " + "; ".join(problems), frm="TEST")
    elif not v_ok:
        block(ctx, st, f"r{rnd}: validation failed — see VALIDATION.md", frm="TEST")
    elif not ready:
        ki = ho.get("known_issues") if isinstance(ho.get("known_issues"), list) else []
        issues = "; ".join(str(x) for x in ki) or "executor reported not ready"
        block(ctx, st, f"r{rnd}: executor not ready_for_review: {issues}", frm="TEST")
    else:
        st["state"] = "REVIEW"
        st["write_owner"] = "none"
        st["next_action"] = f"Independent review: dual_agent.py review {tid}"
        write_status(ctx, st)
    return rec


def findings_markdown(review: dict, accepted: list[str], rnd: int, extra: list | None = None) -> str:
    fs = [f for f in list(review["findings"]) + list(extra or []) if f["finding_id"] in accepted]
    out = [f"\n## Accepted findings to fix (review r{rnd}; O-ids come from the Orchestrator)",
           "Fix exactly these; do not expand scope. Re-run every validation command."]
    for f in fs:
        out.append(f"- {f['finding_id']} [{f['severity']}/{f['confidence']}] at {f['location']}: {f['impact']}\n"
                   f"  evidence: {f['evidence']}\n  suggested fix: {f['suggested_fix']}\n  verify: {f['validation']}")
    return "\n".join(out) + "\n"


# --------------------------------------------------------------------------- commands
def cmd_status(ctx: Ctx, args) -> int:
    st = read_status(ctx)
    if args.json:
        say(json.dumps(st, indent=2))
        return EXIT_OK
    say(yaml_dump(st, STATUS_ORDER).rstrip())
    if st.get("active_task"):
        lk, info = executor_lock_state(ctx, st["active_task"])
        say(f"# executor lock: {lk}" + (f" (pid {info.get('pid')})" if info else ""))
    return EXIT_OK


def cmd_new_task(ctx: Ctx, args) -> int:
    tid = args.task_id
    if not TASK_ID_RE.match(tid):
        raise Refused("task id must look like TASK-001")
    st = read_status(ctx)
    if st["state"] not in ("IDLE", "COMPLETED"):
        raise Refused(f"active task {st['active_task']} is in state {st['state']}; finish it (complete) "
                      "or escalate it before starting another — one active task per STATUS")
    if ctx.tdir(tid).exists():
        raise Refused(f"{tid} already exists — task ids are unique")
    if args.create_worktree:
        branch = args.branch or f"task/{tid.lower()}"
        wt = Path(args.worktree or (ctx.root.parent / f"{ctx.root.name}.worktrees" / tid)).resolve()
        if wt.exists():
            raise Refused(f"worktree path {wt} already exists")
        if git_ok(["rev-parse", "--verify", "--quiet", f"refs/heads/{branch}"], ctx.root):
            raise Refused(f"branch {branch} already exists")
        git(["worktree", "add", "-b", branch, str(wt), args.base or "HEAD"], ctx.root)
    else:
        wt = Path(args.worktree or ctx.root).resolve()
    ctx.bind(wt)  # a linked worktree of this repository, never the orchestration checkout
    branch = git(["rev-parse", "--abbrev-ref", "HEAD"], wt).strip()
    baseline = git(["rev-parse", "HEAD"], wt).strip()
    tpl = (ctx.cdir / "templates" / "TASK.md").read_text(encoding="utf-8")
    body = (tpl.replace("{{TASK_ID}}", tid).replace("{{OBJECTIVE}}", json.dumps(args.objective, ensure_ascii=False))
               .replace("{{BASELINE}}", baseline).replace("{{BRANCH}}", branch).replace("{{WORKTREE}}", str(wt)))
    atomic_write(packet_path(ctx, tid), body)
    st = blank_status()
    st.update({"active_task": tid, "state": "PLAN", "write_owner": "claude", "baseline_commit": baseline,
               "branch": branch, "worktree": str(wt),
               "next_action": f"Orchestrator: fill {CONTEXT_REL}/tasks/{tid}/TASK.md, then `ready {tid}`"})
    write_status(ctx, st)
    refresh_plan(ctx)
    say(f"created {packet_path(ctx, tid).relative_to(ctx.root)} (baseline {baseline[:10]}, branch {branch}, worktree {wt})")
    return EXIT_OK


def cmd_check_packet(ctx: Ctx, args) -> int:
    errs = validate_packet(ctx, args.task_id, load_packet(ctx, args.task_id))
    if errs:
        say("Task Packet INVALID:\n- " + "\n- ".join(errs))
        return EXIT_CHECK
    say(f"Task Packet {args.task_id}: OK")
    return EXIT_OK


def cmd_ready(ctx: Ctx, args) -> int:
    tid = args.task_id
    st = read_status(ctx)
    require_active(st, tid)
    if st["state"] != "PLAN" or st["write_owner"] != "claude":
        raise Refused(f"ready requires state PLAN with write_owner claude (now {st['state']}/{st['write_owner']})")
    pk = load_packet(ctx, tid)
    errs = validate_packet(ctx, tid, pk)
    if errs:
        raise CheckFailed("Task Packet invalid:\n- " + "\n- ".join(errs))
    if str(pk["baseline_commit"]) != st["baseline_commit"] or str(pk["worktree"]) != st["worktree"]:
        raise Refused("packet baseline/worktree differ from STATUS — re-plan with a new task or fix the packet")
    st.update({"state": "READY", "next_action": f"dual_agent.py dispatch {tid}", **ctx.pins(tid)})
    write_status(ctx, st)
    refresh_plan(ctx)
    say(f"{tid}: READY (Task Packet and workflow.toml pinned: packet {st['packet_sha'][:12]}, "
        f"config {(st['config_sha'] or 'none')[:12]})")
    return EXIT_OK


def worktree_dirty(ctx: Ctx, wt: Path) -> str:
    """Anything that would be mixed into the executor's result: tracked/untracked changes,
    ignored files, nested repositories and touched gitlink directories."""
    excl = ctx.exclude_for(wt)
    bad = unsafe_entries(wt)
    if bad:
        return "\n".join(f"unsafe: {b}" for b in bad)
    out = git(["status", "--porcelain=v1", "--ignore-submodules=all", "--untracked-files=all", "--",
               *pathspec(excl)], wt).strip()
    extra = [f"!! {f}" for f in ignored_new(wt, excl)]
    return "\n".join([out] + extra if out else extra)


def _dispatch_common(ctx: Ctx, st: dict, pk: dict, rnd: int, findings_md: str, mode: str,
                     approval: str, prepare_only: bool) -> int:
    tid = str(pk["task_id"])
    wt = Path(str(pk["worktree"]))
    st.update({"state": "IMPLEMENT" if rnd == 0 else "FIX", "write_owner": "codex",
               "executor_sandbox": mode + (f" (approved: {approval})" if approval else ""),
               "next_action": "Codex is implementing — wait; do not edit the worktree"})
    write_status(ctx, st)
    if prepare_only:
        prompt = build_executor_prompt(ctx, pk, findings_md)
        p = ctx.vdir(tid) / f"prompt-r{rnd}.md"
        p.write_text(prompt, encoding="utf-8")
        st["next_action"] = (f"MANUAL executor run: give {p.relative_to(ctx.root)} to Codex in {wt}; "
                             f"when it finishes run `verify {tid} --ready`")
        write_status(ctx, st)
        say(st["next_action"])
        return EXIT_OK
    # An unconfined executor could rewrite the shared context; confined modes cannot reach it,
    # so only then is a change during the run (e.g. the Orchestrator's own notes) not suspicious.
    unconfined = mode == "danger-full-access"
    snap_before = tree_hash(ctx.cdir, ("var",)) if unconfined else None
    try:
        info = run_executor(ctx, st, pk, rnd, findings_md, mode)
    except KeyboardInterrupt:
        block(ctx, st, f"r{rnd}: executor interrupted by signal; partial diff kept",
              frm="IMPLEMENT" if rnd == 0 else "FIX")
        raise
    except Exception as e:
        block(ctx, st, f"r{rnd}: controller error while running the executor ({e.__class__.__name__}: {e})",
              frm="IMPLEMENT" if rnd == 0 else "FIX")
        raise AgentFailed(f"controller error while running the executor: {e}; task BLOCKED")
    tampered = unconfined and tree_hash(ctx.cdir, ("var",)) != snap_before
    st["executor_session"] = (info.get("session") or "") + (f" (CODEX_HOME={info['codex_home']})"
                                                            if info.get("codex_home") and info.get("session") else "")
    if info.get("handoff") is None or info["rc"] != 0:
        why = "timed out" if info.get("timed_out") else f"exited rc={info.get('rc')}"
        block(ctx, st, f"r{rnd}: executor {why} without a valid handoff ({info.get('handoff_error') or 'see log'}; "
                       f"log {info.get('log')}); tree kept as-is", frm="IMPLEMENT" if rnd == 0 else "FIX")
        raise AgentFailed(f"executor {why}; task BLOCKED — run `resume`")
    try:
        handoff = json.loads(Path(info["handoff"]).read_text())
    except (json.JSONDecodeError, UnicodeDecodeError) as e:
        block(ctx, st, f"r{rnd}: executor handoff is not valid JSON ({e})", frm="TEST")
        raise AgentFailed("invalid handoff JSON; task BLOCKED")
    rec = finalize_round(ctx, st, pk, rnd, handoff, "codex exec", mode, ctx_tampered=tampered)
    st2 = read_status(ctx)
    say(f"{tid} r{rnd}: changed {len(rec['changed_files'])} file(s); validation "
        f"{'pass' if rec['validation_ok'] else 'FAIL'}; state {st2['state']}")
    if st2["state"] == "BLOCKED":
        raise AgentFailed("round blocked: " + "; ".join(st2["blockers"][-1:]))
    return EXIT_OK


def cmd_dispatch(ctx: Ctx, args) -> int:
    tid = args.task_id
    st = read_status(ctx)
    require_active(st, tid)
    require_no_live_executor(ctx, tid)
    if st["state"] != "READY":
        raise Refused(f"dispatch requires state READY (now {st['state']}); fixes go through `fix`")
    if st["write_owner"] != "claude":
        raise Refused(f"write_owner is {st['write_owner']}; only the Orchestrator can hand write authority to Codex")
    pk = load_packet(ctx, tid)
    errs = validate_packet(ctx, tid, pk)
    if errs:
        raise Refused("Task Packet invalid:\n- " + "\n- ".join(errs))
    require_pins(ctx, st, tid)
    wt = ctx.bind(pk["worktree"])
    if git(["rev-parse", "HEAD"], wt).strip() != git(["rev-parse", str(pk["baseline_commit"])], wt).strip():
        raise Refused("worktree HEAD is not the baseline commit — re-plan")
    gf_ok, gf_detail = gitfile_check(wt)
    if not gf_ok:
        raise Refused(f"worktree git link is not intact ({gf_detail})")
    dirty = worktree_dirty(ctx, wt)
    if dirty:
        raise Refused("worktree is not clean (cannot isolate the executor's diff from existing changes):\n"
                      + dirty[:800] + "\nUse a dedicated worktree: new-task ... --create-worktree")
    if round_path(ctx, tid, 0).exists():
        raise Refused("round r0 already recorded; use `fix`/`verify`")
    require_validation_confinement(ctx)
    mode, approval = ("manual", "") if args.prepare_only else resolve_sandbox(ctx, args)
    return _dispatch_common(ctx, st, pk, 0, "", mode, approval, args.prepare_only)


def cmd_triage(ctx: Ctx, args) -> int:
    tid = args.task_id
    st = read_status(ctx)
    require_active(st, tid)
    n = int(st["fix_round"])
    rvp = review_path(ctx, tid, n)
    rv = load_json(rvp)
    if st["state"] != "REVIEW" or rv is None:
        raise Refused(f"triage needs state REVIEW with review r{n} recorded (state {st['state']})")
    decisions = {}
    for fid in [x for x in (args.accept or "").split(",") if x]:
        decisions[fid] = {"decision": "accept", "reason": ""}
    for spec_, kind in ((args.defer or [], "defer"), (args.reject or [], "reject")):
        for item in spec_:
            fid, _, reason = item.partition("=")
            if not reason.strip():
                raise Refused(f"--{kind} {fid} needs a reason: --{kind} {fid}=\"why\"")
            if fid in decisions:
                raise Refused(f"{fid} given more than one disposition")
            decisions[fid] = {"decision": kind, "reason": reason.strip()}
    probs = record_problems(ctx, st, tid, n)
    if probs:
        raise Refused("; ".join(probs))
    prior = load_dispositions(ctx, tid, n)
    added = load_orchestrator_findings(ctx, tid, n)
    new_added = []
    if args.add:
        if n >= int(ctx.cfg["workflow"]["max_fix_rounds"]):
            raise Refused("no fix round left for Orchestrator findings; put them in the next task instead")
        for spec_ in args.add:
            f = parse_added_finding(spec_, f"O-{len(added) + len(new_added) + 1:03d}")
            new_added.append(f)
            decisions[f["finding_id"]] = {"decision": "accept", "reason": "Orchestrator finding"}
    added += new_added
    findings = {f["finding_id"]: f for f in list(rv["review"]["findings"]) + added}
    unknown = set(decisions) - set(findings)
    missing = set(findings) - set(decisions) - set(prior)
    if unknown:
        raise Refused(f"unknown finding ids for review r{n}: {sorted(unknown)}")
    if missing:
        raise Refused(f"every finding needs a disposition; missing: {sorted(missing)}")
    for fid, d in decisions.items():
        f = findings[fid]
        if f["severity"] in ("P0", "P1") and f["confidence"] == "confirmed" and d["decision"] != "accept":
            raise Refused(f"{fid} is a confirmed {f['severity']}: it must be accepted (fixed) or escalated to a "
                          "Human with `block` — it cannot be deferred or rejected by the Orchestrator")
        if f["severity"] in ("P0", "P1") and d["decision"] == "defer":
            raise Refused(f"{fid} is {f['severity']}: P0/P1 cannot be deferred")
        d["at"] = now()
    prior.update(decisions)
    save_json(triage_path(ctx, tid, n), {"task_id": tid, "round": n, "review_sha": st.get("review_sha"),
                                         "dispositions": prior, "orchestrator_findings": added})
    lines = [f"Disposition of {tid} review r{n} ({now()}):"]
    lines += [f"- r{n}/{f['finding_id']} added by the Orchestrator [{f['severity']}] {f['location']}: {f['impact']}"
              for f in new_added]
    lines += [f"- r{n}/{fid}: **{d['decision']}**" + (f" — {d['reason']}" if d['reason'] else "") for fid, d in decisions.items()]
    append_entry(ctx.cdir / "REVIEW.md", f"disposition {tid} r{n} {hashlib.sha1(json.dumps(decisions, sort_keys=True).encode()).hexdigest()[:8]}",
                 "\n".join(lines))
    deferred = [(fid, d) for fid, d in decisions.items() if d["decision"] == "defer"]
    plan = ctx.cdir / "PLAN.md"
    if deferred and plan.exists() and between(plan.read_text(), "backlog") is not None:
        cur = (between(plan.read_text(), "backlog") or "").strip("\n")
        add = "\n".join(f"- [ ] {tid} r{n}/{fid} ({findings[fid]['severity']}) {findings[fid]['location']}: "
                        f"{findings[fid]['impact'][:140]} — deferred: {d['reason']}" for fid, d in deferred)
        atomic_write(plan, replace_between(plan.read_text(), "backlog", (cur + "\n" + add).strip("\n")))
    accepted = [fid for fid, d in prior.items() if d["decision"] == "accept"]
    st["next_action"] = (f"dual_agent.py fix {tid}" if accepted else f"dual_agent.py gate {tid}")
    write_status(ctx, st)
    say(f"recorded {len(decisions)} disposition(s); next: {st['next_action']}")
    return EXIT_OK


def cmd_fix(ctx: Ctx, args) -> int:
    tid = args.task_id
    st = read_status(ctx)
    require_active(st, tid)
    require_no_live_executor(ctx, tid)
    n = int(st["fix_round"])
    max_fix = int(ctx.cfg["workflow"]["max_fix_rounds"])
    if n >= max_fix:
        raise Refused(f"fix round limit reached ({n}/{max_fix}); escalate to a Human with `block {tid} --reason ...`")
    require_pins(ctx, st, tid)
    probs = record_problems(ctx, st, tid, n)
    if probs:
        raise Refused("; ".join(probs))
    require_validation_confinement(ctx)
    pk = load_packet(ctx, tid)
    if args.validation:
        rec = load_json(round_path(ctx, tid, n))
        if st["state"] != "BLOCKED" or st.get("blocked_from") != "TEST" or rec is None:
            raise Refused("fix --validation requires BLOCKED (from TEST) with a recorded round")
        if rec["problems"]:
            raise Refused("round has scope/secret/context problems — needs a Human decision, not a fix round")
        if rec["validation_ok"]:
            raise Refused("validation passed for this round; nothing to fix (use `unblock --to REVIEW`)")
        failing = [v for v in rec["validation"] if v["result"] != "pass"]
        findings_md = ("\n## Failing validation to fix (round r%d)\n" % n + "\n".join(
            f"- `{v['command']}` exit {v['exit_code']}\n```\n{v['output_tail'][-1500:]}\n```" for v in failing))
    else:
        rv = load_json(review_path(ctx, tid, n))
        if st["state"] != "REVIEW" or rv is None:
            raise Refused(f"fix requires state REVIEW with review r{n} recorded (state {st['state']})")
        disp = load_dispositions(ctx, tid, n)
        if set(f["finding_id"] for f in rv["review"]["findings"]) - set(disp):
            raise Refused(f"triage review r{n} first: every finding needs a disposition")
        accepted = [fid for fid, d in disp.items() if d["decision"] == "accept"]
        if not accepted:
            raise Refused("no accepted findings to fix; run `gate`")
        findings_md = findings_markdown(rv["review"], accepted, n, load_orchestrator_findings(ctx, tid, n))
    if st["write_owner"] not in ("none", "claude"):
        raise Refused(f"write_owner is {st['write_owner']}")
    wt = ctx.bind(pk["worktree"])
    gf_ok, gf_detail = gitfile_check(wt)
    if not gf_ok:
        raise Refused(f"worktree git link is not intact ({gf_detail}) — Human decision required")
    now_changed = changed_files(wt, str(pk["baseline_commit"]), ctx.exclude_for(wt))
    scope = check_scope(ctx, now_changed, pk)
    if not scope["ok"]:
        raise Refused(f"worktree has changes outside the task scope: {scope}")
    mode, approval = ("manual", "") if args.prepare_only else resolve_sandbox(ctx, args)
    st["fix_round"] = n + 1
    st["blocked_from"] = None
    st["blockers"] = []
    return _dispatch_common(ctx, st, pk, n + 1, findings_md, mode, approval, args.prepare_only)


def cmd_verify(ctx: Ctx, args) -> int:
    tid = args.task_id
    st = read_status(ctx)
    require_active(st, tid)
    require_no_live_executor(ctx, tid)
    n = int(st["fix_round"])
    manual_ok = st["state"] in ("IMPLEMENT", "FIX") and "MANUAL" in (st.get("next_action") or "")
    blocked_ok = st["state"] == "BLOCKED" and (
        st.get("blocked_from") in ("IMPLEMENT", "FIX", "TEST")
        or (st.get("blocked_from") == "REVIEW" and not review_path(ctx, tid, n).exists()))
    if not (manual_ok or blocked_ok):
        raise Refused("verify applies to a manual executor run, a task BLOCKED from IMPLEMENT/FIX/TEST, or one "
                      "BLOCKED from REVIEW before its review was recorded")
    require_pins(ctx, st, tid)
    require_validation_confinement(ctx)
    pk = load_packet(ctx, tid)
    hp = ctx.var / tid / f"handoff-r{n}.json"
    handoff = None
    if hp.exists():
        try:
            handoff = json.loads(hp.read_text())
        except (json.JSONDecodeError, UnicodeDecodeError):
            handoff = None
    if handoff is None:
        if not args.ready:
            raise Refused("no executor handoff for this round; pass --ready to assert the work is complete "
                          "(recorded as an Orchestrator assertion, still reviewed and gated)")
        handoff = {"task_id": tid, "baseline_commit": str(pk["baseline_commit"]),
                   "result_ref": "uncommitted working-tree diff", "changed_files": [],
                   "implementation_summary": "verify --ready (no executor handoff)",
                   "validation_results": [], "known_issues": [], "plan_deviations": [],
                   "ready_for_review": True}
    st["blockers"] = []
    st["blocked_from"] = None
    rec = finalize_round(ctx, st, pk, n, handoff, "verify" + (" --ready" if args.ready else ""),
                         st.get("executor_sandbox"))
    if read_status(ctx)["state"] == "BLOCKED":
        say(f"{tid} r{n} verify: BLOCKED — {read_status(ctx)['blockers'][-1:]}")
        return EXIT_CHECK
    say(f"{tid} r{n} verify: validation {'pass' if rec['validation_ok'] else 'FAIL'}; state {read_status(ctx)['state']}")
    return EXIT_OK if read_status(ctx)["state"] == "REVIEW" else EXIT_CHECK


def build_bundle(ctx: Ctx, pk: dict, rnd: int, rec: dict) -> Path:
    tid = str(pk["task_id"])
    wt = ctx.bind(pk["worktree"])
    bdir = ctx.vdir(tid) / f"review-r{rnd}"
    if bdir.exists():
        shutil.rmtree(bdir)
    bdir.mkdir(parents=True)
    crit = "\n".join(f"{i + 1}. {c}" for i, c in enumerate(as_list(pk["acceptance_criteria"])))
    scope_md = "\n".join([
        f"# Review scope — {tid} (implementation round r{rnd})", "",
        f"Objective: {pk['objective']}", "", "## Acceptance criteria (assess each, in this order)", crit, "",
        "## Constraints", *[f"- {c}" for c in as_list(pk['constraints'])], "",
        "## Allowed paths (the executor's whole write scope)", *[f"- `{p}`" for p in as_list(pk['allowed_paths'])], "",
        "## Protected paths", *[f"- `{p}`" for p in as_list(pk['protected_paths']) + ctx.implicit_protected()], "",
        "## Context references (read only if needed)", *[f"- {c}" for c in as_list(pk['context_refs'])], "",
        f"Baseline commit: `{pk['baseline_commit']}` · worktree: `{wt}` · result: `{rec['result_ref']}`"])
    (bdir / "scope.md").write_text(scope_md + "\n", encoding="utf-8")
    (bdir / "diff.patch").write_text(full_diff(wt, str(pk["baseline_commit"]), ctx.exclude_for(wt)), encoding="utf-8")
    (bdir / "changed_files.txt").write_text("\n".join(rec["changed_files"]) + "\n", encoding="utf-8")
    vlines = [f"# Validation evidence — {tid} r{rnd} (executed by the controller, not self-reported)", ""]
    for v in rec["validation"]:
        vlines += [f"## `{v['command']}`", f"exit code {v['exit_code']} · {v['result']} · {v['duration_s']}s"
                   + (" · timed out" if v["timed_out"] else ""), "```", v["output_tail"].rstrip(), "```", ""]
    (bdir / "validation.md").write_text("\n".join(vlines), encoding="utf-8")
    return bdir


def record_review(ctx: Ctx, st: dict, pk: dict, n: int, review: dict, source: str, fp: str, bdir: Path) -> dict:
    tid = str(pk["task_id"])
    adjustments = []
    blocking = [f for f in review["findings"] if f["severity"] in ("P0", "P1") and f["confidence"] == "confirmed"]
    if review["verdict"] == "PASS" and blocking:
        review["verdict"] = "CHANGES_REQUESTED"
        adjustments.append("verdict PASS downgraded to CHANGES_REQUESTED: confirmed P0/P1 present")
    unmet = [c for c in review["acceptance_criteria"] if c["status"] != "met"]
    if review["verdict"] == "PASS" and unmet:
        review["verdict"] = "CHANGES_REQUESTED"
        adjustments.append("verdict PASS downgraded: not every acceptance criterion is met")
    rv = {"task_id": tid, "round": n, "source": source, "recorded_at": now(), "fingerprint": fp,
          "bundle": str(bdir.relative_to(ctx.root)), "review": review, "adjustments": adjustments}
    save_json(review_path(ctx, tid, n), rv)  # write-once; dispositions go to triage-r<n>.json
    st["review_sha"] = file_sha(review_path(ctx, tid, n))
    review_entry(ctx, tid, n, rv)
    st["review_round"] = int(st["review_round"]) + 1
    st["last_verdict"] = review["verdict"]
    max_fix = int(ctx.cfg["workflow"]["max_fix_rounds"])
    if review["verdict"] == "BLOCKED":
        block(ctx, st, f"review r{n}: reviewer verdict BLOCKED — {review['summary'][:200]}", frm="REVIEW")
    elif review["verdict"] == "CHANGES_REQUESTED" and n >= max_fix and any(
            f["severity"] in ("P0", "P1") for f in review["findings"]):
        block(ctx, st, f"review r{n}: P0/P1 findings remain after {max_fix} fix rounds — Human decision required",
              frm="REVIEW")
    else:
        st["next_action"] = (f"dual_agent.py gate {tid}" if review["verdict"] == "PASS" and not review["findings"]
                             else f"triage: dual_agent.py triage {tid} --accept R-..,R-.. --defer R-..=\"why\" --reject R-..=\"why\"")
        write_status(ctx, st)
    return rv


def run_reviewer(ctx: Ctx, pk: dict, n: int, bdir: Path) -> tuple[dict | None, str]:
    rv_cfg = ctx.cfg["reviewer"]
    claude = os.environ.get("DUAL_AGENT_CLAUDE_BIN") or shutil.which(rv_cfg["command"]) or rv_cfg["command"]
    wt = ctx.bind(pk["worktree"])
    tpl = (ctx.cdir / "prompts" / "reviewer.md").read_text(encoding="utf-8")
    prompt = (tpl.replace("{{BUNDLE_DIR}}", str(bdir)).replace("{{WORKTREE}}", str(wt))
                 .replace("{{BASELINE}}", str(pk["baseline_commit"])).replace("{{TASK_ID}}", str(pk["task_id"])))
    (bdir / "prompt.md").write_text(prompt, encoding="utf-8")
    schema = (ctx.cdir / "schemas" / "review.schema.json").read_text()
    cmd = [claude, "-p", "--tools", "Read,Grep,Glob", "--disallowedTools", "Edit,Write,NotebookEdit,Bash",
           "--permission-mode", "dontAsk", "--strict-mcp-config", "--disable-slash-commands",
           "--no-session-persistence", "--output-format", "json", "--json-schema", json.dumps(json.loads(schema)),
           "--add-dir", str(wt)]  # cwd is the bundle: nothing the executor wrote is loaded as settings
    if rv_cfg.get("model"):
        cmd += ["--model", rv_cfg["model"]]
    if float(rv_cfg.get("max_budget_usd") or 0) > 0:
        cmd += ["--max-budget-usd", str(rv_cfg["max_budget_usd"])]
    last_err = ""
    for attempt in range(1, 2 + max(0, int(rv_cfg.get("retries", 1)))):
        out = bdir / f"reviewer-a{attempt}.json"
        rc, timed_out = run_proc(cmd, bdir, child_env("reviewer"), int(rv_cfg["timeout_sec"]),
                                 prompt, out, out.with_suffix(".stderr.log"))
        try:
            res = json.loads(out.read_text() or "{}")
        except json.JSONDecodeError:
            res = {}
        review = res.get("structured_output")
        if review is None and isinstance(res.get("result"), str):
            try:
                review = json.loads(res["result"])
            except json.JSONDecodeError:
                review = None
        if rc == 0 and not res.get("is_error") and isinstance(review, dict):
            errs = validate_review(review)
            if not errs:
                return review, f"claude -p (fresh session, tools Read/Grep/Glob) attempt {attempt}"
            last_err = "invalid review: " + "; ".join(errs)
        else:
            last_err = f"rc={rc} timed_out={timed_out} is_error={res.get('is_error')}"
        say(f"reviewer attempt {attempt} failed: {last_err}")
    return None, last_err


def _review_preconditions(ctx: Ctx, st: dict, tid: str) -> tuple[dict, int, dict, str]:
    require_active(st, tid)
    require_no_live_executor(ctx, tid)
    if st["state"] != "REVIEW" or st["write_owner"] != "none":
        raise Refused(f"review requires state REVIEW with write_owner none (now {st['state']}/{st['write_owner']})")
    n = int(st["fix_round"])
    if review_path(ctx, tid, n).exists():
        raise Refused(f"round r{n} already reviewed; a re-review needs a new fix round")
    require_pins(ctx, st, tid)
    probs = record_problems(ctx, st, tid, n)
    if probs:
        raise Refused("; ".join(probs))
    rec = load_json(round_path(ctx, tid, n))
    if rec is None or not rec["validation_ok"] or rec["problems"]:
        raise Refused(f"round r{n} has no passing validation record")
    pk = load_packet(ctx, tid)
    wt = ctx.bind(pk["worktree"])
    gf_ok, gf_detail = gitfile_check(wt)
    if not gf_ok:
        raise Refused(f"worktree git link is not intact ({gf_detail})")
    fp = fingerprint(wt, str(pk["baseline_commit"]), ctx.exclude_for(wt))
    if fp != rec["fingerprint"]:
        raise Refused("worktree changed since validation — run `block` + `verify` so evidence matches the result")
    return pk, n, rec, fp


def cmd_review(ctx: Ctx, args) -> int:
    tid = args.task_id
    st = read_status(ctx)
    pk, n, rec, fp = _review_preconditions(ctx, st, tid)
    bdir = build_bundle(ctx, pk, n, rec)
    (bdir / "fingerprint.txt").write_text(fp + "\n")
    if args.prepare_only:
        st["next_action"] = (f"MANUAL review: run a fresh read-only Claude session on {bdir.relative_to(ctx.root)} "
                             f"(see RUNBOOK), then `record-review {tid} --file <review.json> --source manual`")
        write_status(ctx, st)
        say(st["next_action"])
        return EXIT_OK
    try:
        review, source = run_reviewer(ctx, pk, n, bdir)
    except KeyboardInterrupt:
        block(ctx, st, f"review r{n}: reviewer interrupted by signal", frm="REVIEW")
        raise
    except Exception as e:
        block(ctx, st, f"review r{n}: controller error while running the reviewer ({e.__class__.__name__}: {e})",
              frm="REVIEW")
        raise AgentFailed(f"controller error while running the reviewer: {e}; task BLOCKED")
    wt = ctx.bind(pk["worktree"])
    if not gitfile_check(wt)[0] or unsafe_entries(wt) \
            or fingerprint(wt, str(pk["baseline_commit"]), ctx.exclude_for(wt)) != fp:
        block(ctx, st, f"review r{n}: worktree changed during the read-only review — review discarded", frm="REVIEW")
        raise AgentFailed("reviewer modified the worktree; task BLOCKED")
    if review is None:
        block(ctx, st, f"review r{n}: reviewer failed ({source})", frm="REVIEW")
        raise AgentFailed("reviewer failed; task BLOCKED")
    rv = record_review(ctx, st, pk, n, review, source, fp, bdir)
    r = rv["review"]
    say(f"{tid} review r{n}: {r['verdict']} · {len(r['findings'])} finding(s) · "
        + ", ".join(f"{f['finding_id']}={f['severity']}/{f['confidence']}" for f in r["findings"]))
    say(f"next: {read_status(ctx)['next_action']}")
    return EXIT_OK


def cmd_record_review(ctx: Ctx, args) -> int:
    tid = args.task_id
    st = read_status(ctx)
    pk, n, rec, fp = _review_preconditions(ctx, st, tid)
    bdir = ctx.var / tid / f"review-r{n}"
    fpf = bdir / "fingerprint.txt"
    if not fpf.exists() or fpf.read_text().strip() != fp:
        raise Refused("no prepared bundle for this exact result — run `review --prepare-only` first")
    try:
        review = json.loads(Path(args.file).read_text())
    except (OSError, json.JSONDecodeError, UnicodeDecodeError) as e:
        raise CheckFailed(f"cannot read review JSON {args.file}: {e}")
    if isinstance(review, dict) and isinstance(review.get("structured_output"), dict):
        review = review["structured_output"]
    if not isinstance(review, dict):
        raise CheckFailed("review JSON is not an object")
    errs = validate_review(review)
    if errs:
        raise CheckFailed("review JSON invalid:\n- " + "\n- ".join(errs))
    rv = record_review(ctx, st, pk, n, review, f"{args.source} (recorded from {args.file})", fp, bdir)
    say(f"{tid} review r{n} recorded: {rv['review']['verdict']}")
    return EXIT_OK


def gate_checks(ctx: Ctx, st: dict, tid: str) -> list[tuple[str, bool, str]]:
    pk = load_packet(ctx, tid)
    n = int(st["fix_round"])
    rec, rv = load_json(round_path(ctx, tid, n)), load_json(review_path(ctx, tid, n))
    wt = ctx.bind(pk["worktree"])
    excl = ctx.exclude_for(wt)
    checks = []
    pins = pin_problems(ctx, st, tid)
    checks.append(("Task Packet and workflow.toml unchanged since ready", not pins, "; ".join(pins) or "pinned"))
    gf_ok, gf_detail = gitfile_check(wt)
    checks.append(("worktree git link intact", gf_ok, gf_detail))
    if not gf_ok:
        return checks
    flagged, unsafe = index_flag_hits(wt), unsafe_entries(wt)
    checks.append(("no assume-unchanged/skip-worktree entries", not flagged, ", ".join(flagged[:10]) or "none"))
    checks.append(("no nested repositories; gitlink directories untouched", not unsafe,
                   "; ".join(unsafe[:10]) or "none"))
    if unsafe:
        return checks
    fp = fingerprint(wt, str(pk["baseline_commit"]), excl)
    checks.append(("round record exists", rec is not None, f"round-r{n}.json"))
    checks.append(("review of the latest round exists", rv is not None, f"review-r{n}.json"))
    if rec is None or rv is None:
        return checks
    recs = record_problems(ctx, st, tid, n)
    checks.append(("round/review records unmodified", not recs, "; ".join(recs) or "hashes match STATUS"))
    checks.append(("one review per implementation round", int(st["review_round"]) == n + 1,
                   f"review_round {st['review_round']} for round r{n}"))
    checks.append(("evidence matches the current result", rec["fingerprint"] == fp == rv["fingerprint"],
                   f"current {fp[:12]} / validated {rec['fingerprint'][:12]} / reviewed {rv['fingerprint'][:12]}"))
    checks.append(("required validation executed and passing", rec["validation_ok"] and bool(rec["validation"]),
                   f"{sum(v['result'] == 'pass' for v in rec['validation'])}/{len(rec['validation'])} pass"))
    scope = check_scope(ctx, changed_files(wt, str(pk["baseline_commit"]), excl), pk)
    checks.append(("diff within scope (no protected/unrelated paths)", scope["ok"], json.dumps(scope)))
    checks.append(("no secrets in diff", not secret_hits(wt, str(pk["baseline_commit"]), excl), "pattern scan"))
    r, disp = rv["review"], load_dispositions(ctx, tid, n)
    open_blocking = [f["finding_id"] for f in r["findings"] if f["severity"] in ("P0", "P1")
                     and disp.get(f["finding_id"], {}).get("decision") != "reject"]
    checks.append(("no unresolved P0/P1", not open_blocking, ", ".join(open_blocking) or "none"))
    undisposed = [f["finding_id"] for f in r["findings"] if f["finding_id"] not in disp]
    checks.append(("every finding dispositioned", not undisposed, ", ".join(undisposed) or "all"))
    accepted_unfixed = [fid for fid, d in disp.items() if d["decision"] == "accept"]
    checks.append(("no accepted-but-unfixed findings", not accepted_unfixed, ", ".join(accepted_unfixed) or "none"))
    crit = as_list(pk["acceptance_criteria"])
    statuses = [c["status"] for c in r["acceptance_criteria"]]
    checks.append(("every acceptance criterion assessed as met",
                   len(statuses) == len(crit) and all(s == "met" for s in statuses),
                   f"{statuses.count('met')}/{len(crit)} met ({len(statuses)} assessed)"))
    checks.append(("reviewer verdict", r["verdict"] in ("PASS", "CHANGES_REQUESTED") and not open_blocking, r["verdict"]))
    vtext = (ctx.cdir / "VALIDATION.md").read_text()
    rtext = (ctx.cdir / "REVIEW.md").read_text()
    checks.append(("VALIDATION.md / REVIEW.md entries present",
                   f"entry {validation_marker(rec)} -->" in vtext and f"entry review {tid} r{n} -->" in rtext, ""))
    return checks


def cmd_gate(ctx: Ctx, args) -> int:
    tid = args.task_id
    st = read_status(ctx)
    require_active(st, tid)
    require_no_live_executor(ctx, tid)
    if st["state"] != "REVIEW":
        raise Refused(f"gate requires state REVIEW (now {st['state']})")
    checks = gate_checks(ctx, st, tid)
    for name, ok, detail in checks:
        say(f"[{'PASS' if ok else 'FAIL'}] {name}" + (f" — {detail}" if detail else ""))
    if not all(ok for _, ok, _ in checks):
        raise CheckFailed("quality gate failed; state unchanged")
    pk = load_packet(ctx, tid)
    wt = ctx.bind(pk["worktree"])
    gate = {"task_id": tid, "passed_at": now(), "round": st["fix_round"],
            "fingerprint": fingerprint(wt, str(pk["baseline_commit"]), ctx.exclude_for(wt)),
            "result_tree": result_tree(wt), "ignored_files": ignored_digest(wt, ctx.exclude_for(wt)),
            "checks": [{"name": n_, "ok": o, "detail": d} for n_, o, d in checks]}
    save_json(ctx.tdir(tid) / "gate.json", gate)
    st.update({"state": "READY_FOR_MERGE", "write_owner": "claude",
               "next_action": (f"Orchestrator: sync-context {tid}; Human: inspect `dual_agent.py diff {tid}` and "
                               f"approve commit/merge, then `complete {tid} --approved-by <name>`")})
    write_status(ctx, st)
    say(f"{tid}: READY_FOR_MERGE (result tree {gate['result_tree'][:12]}; no merge/push/deploy performed)")
    return EXIT_OK


def completion_problems(ctx: Ctx, st: dict, tid: str) -> list[str]:
    """What the Human approves must be what was gated: same content (committed or not)."""
    gate = load_json(ctx.tdir(tid) / "gate.json")
    if not gate or not gate.get("result_tree"):
        return ["gate.json missing or from an older controller — re-run the gate"]
    out = pin_problems(ctx, st, tid)
    wt = Path(str(st["worktree"]))
    if not wt.is_dir():  # worktree removed after the Human committed: check the task branch tip
        tip = git(["rev-parse", "--verify", "--quiet", f"refs/heads/{st['branch']}^{{tree}}"], ctx.root, check=False).strip()
        if tip != gate["result_tree"]:
            out.append(f"worktree removed and branch {st['branch']} tip tree {tip[:12] or 'missing'} != gated "
                       f"result {gate['result_tree'][:12]}")
        return out
    ctx.bind(wt)
    gf_ok, gf_detail = gitfile_check(wt)
    if not gf_ok:
        return out + [f"worktree git link not intact ({gf_detail})"]
    unsafe = unsafe_entries(wt)
    if unsafe:
        return out + [f"nested git repository or changed gitlink directory: {unsafe[:5]}"]
    if not isinstance(gate.get("ignored_files"), dict):
        return out + ["gate.json from an older controller — re-run the gate"]
    if result_tree(wt) != gate["result_tree"]:
        out.append("worktree content differs from the gated result (changed after the gate)")
    head = git(["rev-parse", "HEAD"], wt).strip()
    if head != git(["rev-parse", f"{st['baseline_commit']}^{{commit}}"], wt).strip():
        tree = git(["rev-parse", "HEAD^{tree}"], wt).strip()
        if tree != gate["result_tree"]:
            out.append(f"committed tree {tree[:12]} (HEAD {head[:10]}) differs from the gated result "
                       f"{gate['result_tree'][:12]}: commit exactly the gated content")
    if ignored_digest(wt, ctx.exclude_for(wt)) != gate["ignored_files"]:
        out.append("ignored files in the worktree changed after the gate")
    return out


def cmd_complete(ctx: Ctx, args) -> int:
    tid = args.task_id
    st = read_status(ctx)
    require_active(st, tid)
    if st["state"] != "READY_FOR_MERGE":
        raise Refused(f"complete requires READY_FOR_MERGE (now {st['state']})")
    if not args.approved_by.strip():
        raise Refused("--approved-by must name the approving Human")
    require_no_live_executor(ctx, tid)
    probs = completion_problems(ctx, st, tid)
    if probs:
        raise Refused("; ".join(probs) + " — `block` and re-verify, or have the Human decide")
    gate = load_json(ctx.tdir(tid) / "gate.json") or {}
    save_json(ctx.tdir(tid) / "completion.json", {"task_id": tid, "approved_by": args.approved_by,
                                                 "note": args.note or "", "completed_at": now(),
                                                 "result_ref": st["result_ref"],
                                                 "result_tree": gate.get("result_tree")})
    st.update({"state": "COMPLETED", "write_owner": "none", "next_action": "None — start the next task with new-task",
               "blockers": []})
    write_status(ctx, st)
    note = retire_codex_home(ctx, tid)
    if note:
        say(note)
    say(f"{tid}: COMPLETED (approved by {args.approved_by})")
    return EXIT_OK


def cmd_abandon(ctx: Ctx, args) -> int:
    """Human-approved cancellation: records kept, worktree untouched, STATUS back to IDLE."""
    tid = args.task_id
    st = read_status(ctx)
    require_active(st, tid)
    require_no_live_executor(ctx, tid)
    if st["state"] in ("IMPLEMENT", "FIX", "TEST") and st["write_owner"] == "codex":
        raise Refused("executor holds write authority; `block` it first")
    if not args.approved_by.strip():
        raise Refused("--approved-by must name the approving Human")
    save_json(ctx.tdir(tid) / "completion.json", {"task_id": tid, "abandoned": True, "reason": args.reason,
                                                 "approved_by": args.approved_by, "at": now(),
                                                 "state_at_abandon": st["state"]})
    st.update({"state": "COMPLETED", "write_owner": "none", "blockers": [],
               "next_action": f"{tid} abandoned ({args.reason}); worktree left for the Human to remove"})
    write_status(ctx, st)
    meta_p = ctx.tdir(tid) / "meta.json"
    meta = json.loads(meta_p.read_text())
    meta["state"] = "ABANDONED"
    save_json(meta_p, meta)
    st2 = blank_status()
    st2["next_action"] = f"{tid} abandoned; start the next task with new-task"
    write_status(ctx, st2)
    note = retire_codex_home(ctx, tid)
    if note:
        say(note)
    say(f"{tid}: ABANDONED (approved by {args.approved_by}); worktree {st['worktree']} untouched")
    return EXIT_OK


def cmd_block(ctx: Ctx, args) -> int:
    tid = args.task_id
    st = read_status(ctx)
    require_active(st, tid)
    require_no_live_executor(ctx, tid)
    if st["state"] in ("COMPLETED", "IDLE"):
        raise Refused("nothing to block")
    block(ctx, st, args.reason)
    say(f"{tid}: BLOCKED (from {st['blocked_from']})")
    return EXIT_OK


def cmd_unblock(ctx: Ctx, args) -> int:
    tid = args.task_id
    st = read_status(ctx)
    require_active(st, tid)
    require_no_live_executor(ctx, tid)
    if st["state"] != "BLOCKED":
        raise Refused("unblock applies only to a BLOCKED task")
    target = args.to
    pk = load_packet(ctx, tid)
    wt = ctx.bind(st["worktree"])
    excl = ctx.exclude_for(wt)
    n = int(st["fix_round"])
    has_rounds = any(ctx.tdir(tid).glob("round-r*.json"))
    if target in ("READY", "REVIEW"):
        require_pins(ctx, st, tid)
        gf_ok, gf_detail = gitfile_check(wt)
        if not gf_ok:
            raise Refused(f"worktree git link is not intact ({gf_detail}) — Human decision required")
    if target == "READY":
        if has_rounds:
            raise Refused("rounds already recorded; READY is only for a never-completed first dispatch")
        if worktree_dirty(ctx, wt):
            raise Refused("worktree not clean — a Human must decide what to keep before re-dispatching")
        st.update({"state": "READY", "write_owner": "claude"})
    elif target == "REVIEW":
        probs = record_problems(ctx, st, tid, n)
        if probs:
            raise Refused("; ".join(probs))
        rec = load_json(round_path(ctx, tid, n))
        if rec is None or not rec["validation_ok"] or rec["problems"]:
            raise Refused(f"no passing round r{n} record; use `verify {tid}`")
        if fingerprint(wt, str(pk["baseline_commit"]), excl) != rec["fingerprint"]:
            raise Refused("worktree changed since that record; use `verify`")
        if review_path(ctx, tid, n).exists():
            st["last_verdict"] = load_json(review_path(ctx, tid, n))["review"]["verdict"]
        st.update({"state": "REVIEW", "write_owner": "none"})
    elif target == "PLAN":
        if has_rounds:
            raise Refused("rounds already recorded: scope and criteria cannot be re-planned mid-task. Have the "
                          "Human `abandon` this task and start a new one (the worktree can be reused once clean).")
        st.update({"state": "PLAN", "write_owner": "claude", "packet_sha": None, "config_sha": None})
    st["blockers"], st["blocked_from"] = [], None
    st["next_action"] = {"READY": f"dispatch {tid}", "REVIEW": f"review/triage/gate {tid}",
                         "PLAN": f"re-plan TASK.md, then ready {tid}"}[target]
    write_status(ctx, st)
    append_entry(ctx.cdir / "DECISIONS.md", f"unblock {tid} {now()}",
                 f"- {now()} · {tid} unblocked to {target} by Orchestrator: {args.reason}")
    say(f"{tid}: {target}")
    return EXIT_OK


def resume_report(ctx: Ctx, st: dict) -> tuple[list[tuple[str, bool, str]], str]:
    tid = st["active_task"]
    checks: list[tuple[str, bool, str]] = []
    if not tid or st["state"] in ("IDLE", "COMPLETED"):
        return checks, "No active task — start one with new-task"
    try:
        pk = load_packet(ctx, tid)
    except (Refused, CheckFailed) as e:
        return [("task packet readable", False, str(e))], "Fix the Task Packet"
    wt = Path(str(st["worktree"]))
    checks.append(("worktree exists", wt.is_dir(), str(wt)))
    if not wt.is_dir():
        if st["state"] == "READY_FOR_MERGE":
            probs = completion_problems(ctx, st, tid)
            checks[-1] = ("worktree exists (or its result is committed on the branch)", not probs, "; ".join(probs) or "branch tip matches the gate")
            return checks, ("Await Human approval, then `complete`" if not probs else
                            "STOP: worktree removed and the branch does not hold the gated result — report to the Human")
        return checks, "Worktree missing — Human decision (recreate or abandon)"
    try:
        ctx.bind(wt)
    except Refused as e:
        checks.append(("worktree is a linked worktree of this repository", False, str(e)))
        return checks, "STOP: recorded worktree is not a linked worktree of this repository — report to the Human"
    gf_ok, gf_detail = gitfile_check(wt)
    checks.append(("worktree git link intact", gf_ok, gf_detail))
    if not gf_ok:
        return checks, (f"STOP: {wt}/.git was rewritten — do not run git there; a Human must restore it "
                        f"(`gitdir: {_BOUND_WT.get(str(wt.resolve()))}`) and inspect the worktree")
    unsafe = unsafe_entries(wt)
    checks.append(("no nested repositories; gitlink directories untouched", not unsafe, "; ".join(unsafe[:5])))
    if unsafe:
        return checks, (f"STOP: {wt} holds a nested git repository or a changed gitlink directory — do not run git "
                        "or open it in an IDE; a Human must inspect and remove it (its git config can run commands)")
    if st["state"] not in ("PLAN",):
        pins = pin_problems(ctx, st, tid)
        checks.append(("Task Packet / workflow.toml pinned", not pins, "; ".join(pins) or "unchanged since ready"))
    br = git(["rev-parse", "--abbrev-ref", "HEAD"], wt, check=False).strip()
    checks.append(("branch matches", br == st["branch"], f"{br} vs {st['branch']}"))
    base = str(st["baseline_commit"])
    checks.append(("baseline exists", git_ok(["cat-file", "-e", f"{base}^{{commit}}"], wt), base[:12]))
    checks.append(("baseline is ancestor of HEAD", git_ok(["merge-base", "--is-ancestor", base, "HEAD"], wt), ""))
    checks.append(("packet matches STATUS", str(pk["baseline_commit"]) == base and str(pk["worktree"]) == str(wt), ""))
    lk, info = executor_lock_state(ctx, tid)
    running_state = st["state"] in ("IMPLEMENT", "FIX")
    if lk == "live" and running_state:
        sup = pid_alive(info.get("controller_pid"))
        checks.append(("executor supervised by a live controller", sup,
                       f"executor pid {info.get('pid')} / group {info.get('pgid')}, controller pid "
                       f"{info.get('controller_pid')} " + ("alive" if sup else "DEAD (orphaned executor)")))
    else:
        checks.append(("no live executor", lk != "live", f"lock {lk}" + (f" pid {info.get('pid')}" if info else "")))
    if st["write_owner"] == "codex" and lk != "live" and "MANUAL" not in (st.get("next_action") or ""):
        checks.append(("write_owner codex has a running executor", False,
                       "executor is gone (interrupted) — mark BLOCKED and recover"))
    cl = ctx.var / "controller.lock"
    if cl.exists():
        with open(cl) as fh:
            try:
                fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
                fcntl.flock(fh, fcntl.LOCK_UN)
                held = False
            except BlockingIOError:
                held = True
        checks.append(("controller lock", True, "held by a running controller command" if held
                       else "free (a leftover lock file is harmless: the flock died with its process)"))
    n = int(st["fix_round"])
    reviews = len(list(ctx.tdir(tid).glob("review-r*.json")))
    checks.append(("review_round matches review records", reviews == int(st["review_round"]),
                   f"{reviews} record(s) vs review_round {st['review_round']}"))
    rec = load_json(round_path(ctx, tid, n))
    excl = ctx.exclude_for(wt)
    changed = changed_files(wt, base, excl) if git_ok(["cat-file", "-e", f"{base}^{{commit}}"], wt) else []
    scope = check_scope(ctx, changed, pk)
    checks.append(("current changes within scope", scope["ok"], json.dumps(scope) if not scope["ok"] else f"{len(changed)} file(s)"))
    if st["state"] == "REVIEW":
        fp = fingerprint(wt, base, excl)
        checks.append((f"round r{n} evidence matches worktree", rec is not None and rec["fingerprint"] == fp,
                       "changed after validation" if rec and rec["fingerprint"] != fp else ""))
    if st["state"] in ("REVIEW", "READY_FOR_MERGE"):
        recs = record_problems(ctx, st, tid, n)
        checks.append(("round/review records unmodified", not recs, "; ".join(recs)))
    if st["state"] == "READY_FOR_MERGE":
        probs = completion_problems(ctx, st, tid)
        checks.append(("worktree content still matches the gate", not probs, "; ".join(probs)))
    if st["state"] == "READY":
        dirty = worktree_dirty(ctx, wt)
        checks.append(("worktree clean for dispatch", not dirty, dirty[:200]))
    # recommendation
    s = st["state"]
    if not all(ok for _, ok, _ in checks):
        bad = [n_ for n_, ok, _ in checks if not ok]
        if "executor supervised by a live controller" in bad:
            rec_txt = (f"Orphaned executor (pid {info.get('pid')}) is still writing: do NOT start another writer. Wait "
                       f"for it to exit (or have the Human kill it), then `block {tid} --reason \"controller crashed\"` "
                       f"and `verify {tid}` / `verify {tid} --ready` after inspecting the diff.")
        elif bad == ["write_owner codex has a running executor"] or (lk == "stale" and s in ("IMPLEMENT", "FIX")):
            rec_txt = (f"Executor was interrupted. Run `block {tid} --reason \"executor interrupted\"`, inspect the "
                       f"partial diff (`diff {tid}`), then either `verify {tid} --ready` (if the work is complete) or have "
                       "a Human reset the worktree and `unblock --to READY` for a fresh dispatch.")
        else:
            rec_txt = "STOP: recorded state conflicts with the repository — report to the Human before changing anything."
        return checks, rec_txt
    rec_txt = {
        "PLAN": f"Finish the Task Packet, then `ready {tid}`",
        "READY": f"`dispatch {tid}`",
        "IMPLEMENT": "Executor running — wait for it to finish",
        "FIX": "Executor running — wait for it to finish",
        "TEST": f"Controller validation was interrupted — `block {tid}` then `verify {tid}`",
        "REVIEW": st.get("next_action") or f"`review {tid}`",
        "READY_FOR_MERGE": f"Await Human approval, then `complete {tid} --approved-by <name>`",
        "BLOCKED": f"Blocked from {st.get('blocked_from')}: {st['blockers']} — Human decision or `unblock`/`verify`/`fix --validation`",
    }.get(s, st.get("next_action", ""))
    return checks, rec_txt


def cmd_resume(ctx: Ctx, args) -> int:
    st = read_status(ctx)
    checks, rec = resume_report(ctx, st)
    conflict = not all(ok for _, ok, _ in checks)
    if args.json:
        say(json.dumps({"status": st, "checks": [{"name": n, "ok": o, "detail": d} for n, o, d in checks],
                        "recommendation": rec, "conflict": conflict}, indent=2))
    else:
        say(f"active_task: {st['active_task']} · state: {st['state']} · write_owner: {st['write_owner']} · "
            f"rounds: review {st['review_round']} / fix {st['fix_round']}")
        say(f"next_action (recorded): {st['next_action']}")
        say(f"blockers: {st['blockers'] or 'none'}")
        for n, ok, d in checks:
            say(f"[{'ok' if ok else 'CONFLICT'}] {n}" + (f" — {d}" if d else ""))
        say(f"recommendation: {rec}")
    return EXIT_CONFLICT if conflict else EXIT_OK


def cmd_diff(ctx: Ctx, args) -> int:
    """Print the task result as a patch, after the same integrity checks the controller uses.
    Plain `git diff` in a task worktree would read the executor's files with the Human's full git
    configuration (and recurse into nested repositories)."""
    st = read_status(ctx)
    tid = args.task_id
    if st.get("active_task") == tid:
        wt, base = Path(str(st["worktree"])), str(st["baseline_commit"])
    else:
        pk = load_packet(ctx, tid)
        wt, base = Path(str(pk["worktree"])), str(pk["baseline_commit"])
    ctx.bind(wt)
    gf_ok, gf_detail = gitfile_check(wt)
    if not gf_ok:
        raise Refused(f"worktree git link is not intact ({gf_detail}) — do not run git there")
    excl = ctx.exclude_for(wt)
    files = changed_files(wt, base, excl)  # raises UnsafeWorktree before any diff
    if args.stat:
        say("\n".join(files) or "(no changes)")
        return EXIT_OK
    sys.stdout.write(full_diff(wt, base, excl))
    return EXIT_OK


def cmd_sync_context(ctx: Ctx, args) -> int:
    st = read_status(ctx)
    write_status(ctx, st)  # refresh history table + meta
    refresh_plan(ctx)
    repaired, missing = [], []
    for rp in sorted(ctx.tasks.glob("TASK-*/round-r*.json")):
        rec = json.loads(rp.read_text())
        if f"entry {validation_marker(rec)} -->" not in (ctx.cdir / "VALIDATION.md").read_text():
            validation_entry(ctx, rec)
            repaired.append(f"VALIDATION {rec['task_id']} r{rec['round']}")
    for rp in sorted(ctx.tasks.glob("TASK-*/review-r*.json")):
        rv = json.loads(rp.read_text())
        if f"entry review {rv['task_id']} r{rv['round']} -->" not in (ctx.cdir / "REVIEW.md").read_text():
            review_entry(ctx, rv["task_id"], rv["round"], rv)
            repaired.append(f"REVIEW {rv['task_id']} r{rv['round']}")
    for name in ("SPEC.md", "ARCHITECTURE.md", "PLAN.md", "DECISIONS.md", "REVIEW.md", "VALIDATION.md", "RUNBOOK.md"):
        if not (ctx.cdir / name).exists():
            missing.append(name)
    say("structural sync: STATUS history, PLAN task index" + (f"; repaired {repaired}" if repaired else "; nothing to repair"))
    tid = st.get("active_task")
    say("Orchestrator checklist (narrative, by hand):")
    say(f"- DECISIONS.md: record decisions accepted during {tid or 'the task'} (alternatives, rationale, impact)")
    say("- ARCHITECTURE.md / SPEC.md: update only if the accepted change altered interfaces or requirements")
    say("- PLAN.md: mark the task done / next steps; deferred findings are already in the backlog")
    say("- STATUS.md notes: one-paragraph handoff summary below the controller block")
    if missing:
        say(f"MISSING context files: {missing} — run init")
        return EXIT_CHECK
    return EXIT_OK


# --------------------------------------------------------------------------- doctor / init
def tool_version(cmd: list[str]) -> str:
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
        return (p.stdout or p.stderr).strip().splitlines()[0] if (p.stdout or p.stderr).strip() else f"rc={p.returncode}"
    except Exception as e:
        return f"unavailable ({e.__class__.__name__})"


def doctor_info(root: Path) -> dict:
    cfg = load_cfg(root / CONTEXT_REL / "workflow.toml")
    codex = os.environ.get("DUAL_AGENT_CODEX_BIN") or cfg["executor"]["command"]
    claude = os.environ.get("DUAL_AGENT_CLAUDE_BIN") or cfg["reviewer"]["command"]
    info = {"checked_at": now(), "python": sys.version.split()[0], "pyyaml": _yaml is not None,
            "git": tool_version(["git", "--version"]), "codex": tool_version([codex, "--version"]),
            "claude": tool_version([claude, "--version"]), "landlock_abi": landlock_abi(),
            "landlock_tcp_ports": landlock_abi() >= 4, "landlock_scoped": landlock_abi() >= 6,
            "seccomp_socket_filter": platform.machine().lower() in ("x86_64", "amd64", "aarch64", "arm64"),
            "configured_sandbox": cfg["executor"]["sandbox"],
            "sandbox_approval": cfg["executor"].get("approval") or ""}
    try:
        p = subprocess.run([codex, "sandbox", "-c", 'sandbox_mode="workspace-write"', "--", "true"],
                           capture_output=True, text=True, timeout=60, cwd=root)
        info["codex_native_sandbox"] = "ok" if p.returncode == 0 else f"FAILED: {(p.stderr or p.stdout).strip()[-200:]}"
    except Exception as e:
        info["codex_native_sandbox"] = f"unavailable ({e})"
    return info


def cmd_doctor(ctx_root: Path, args) -> int:
    info = doctor_info(ctx_root)
    (ctx_root / CONTEXT_REL / "var").mkdir(parents=True, exist_ok=True)
    save_json(ctx_root / CONTEXT_REL / "var" / "env.json", info)
    if args.json:
        say(json.dumps(info, indent=2))
    else:
        for k, v in info.items():
            say(f"{k:22} {v}")
        if not str(info["codex_native_sandbox"]).startswith("ok") and info["configured_sandbox"] in ("workspace-write", "read-only"):
            say("NOTE: Codex's native sandbox fails here, so `dispatch` will refuse with the configured sandbox. "
                + ("Landlock is available: a Human may approve sandbox = \"landlock\" in docs/agent/workflow.toml."
                   if info["landlock_abi"] >= 1 else "Fix the host sandbox first."))
    return EXIT_OK


SKELETONS = {
    "SPEC.md": "# SPEC — Requirements, constraints, acceptance\n\nOwner: Claude / Human. Requirements win over PLAN.md.\n\n## Requirements\nTBD — confirm with the Human.\n\n## Non-goals\nTBD\n\n## Constraints\nTBD\n\n## Acceptance criteria (measurable)\nTBD\n",
    "ARCHITECTURE.md": "# ARCHITECTURE — modules, interfaces, data flow, environment\n\nOwner: Claude. Update after an accepted architectural change.\n\n## Modules and responsibilities\nTBD\n\n## Interfaces / data flow\nTBD\n\n## Runtime environment and dependencies\nTBD\n",
    "PLAN.md": "# PLAN — active tasks and approved scope\n\nOwner: Claude (Orchestrator). Each task's full scope lives in its Task Packet.\n\n## Tasks\n" + M["tasks"][0] + "\n" + M["tasks"][1] + "\n\n## Backlog (deferred review findings and follow-ups)\n" + M["backlog"][0] + "\n" + M["backlog"][1] + "\n",
    "DECISIONS.md": "# DECISIONS — accepted decisions and rationale\n\nOwner: Claude. Format: ID · date · decision · alternatives · rationale · impact · applies when.\n",
    "REVIEW.md": "# REVIEW — independent review findings and disposition\n\nWritten by the Orchestrator (via the controller) from the read-only Reviewer's structured report. Append-only.\n",
    "VALIDATION.md": "# VALIDATION — commands, environment, evidence\n\nOne entry per executor round, written by the controller from commands it actually ran. Append-only.\n",
    ".gitignore": "# runtime outputs of the dual-agent controller (prompts, raw logs, patches, locks)\nvar/\n",
}


def status_skeleton() -> str:
    return ("# STATUS — dual-agent workflow\n\nThe YAML block between the markers is written only by "
            "`.claude/skills/dual-agent/scripts/dual_agent.py`. Do not hand-edit it; use the controller "
            "(`block`, `unblock`, ...). Free-form handoff notes go under **Notes**.\n\n"
            + M["status"][0] + "\n```yaml\n" + yaml_dump(blank_status(), STATUS_ORDER) + "```\n" + M["status"][1]
            + "\n\n## Task history\n" + M["history"][0] + "\n" + M["history"][1] + "\n\n## Notes\n")


COPY_SOURCES = [".claude/skills/dual-agent", ".claude/agents/dual-agent-reviewer.md",
                f"{CONTEXT_REL}/RUNBOOK.md", f"{CONTEXT_REL}/templates", f"{CONTEXT_REL}/prompts",
                f"{CONTEXT_REL}/schemas"]


def detect_validation(target: Path) -> list[str]:
    hints = []
    if (target / "pyproject.toml").exists() or (target / "pytest.ini").exists():
        hints.append("python -m pytest")
    # tracked files only: never crawls gitlinked engines or ignored data
    tracked = git(["ls-files", "-z", "--cached", "--others", "--exclude-standard", "--", "*test_*.py"],
                  target, check=False).split("\0")
    dirs = sorted({str(Path(f).parent.as_posix()) for f in tracked if f and "/tests/" in f"/{f}"})
    hints += [f"python -m unittest discover -s {d}" for d in dirs if not d.startswith(".")]
    if (target / "package.json").exists():
        hints.append("npm test")
    if (target / "Makefile").exists() and "test:" in (target / "Makefile").read_text(errors="replace"):
        hints.append("make test")
    return hints[:20]


def cmd_init(args) -> int:
    target = Path(args.target).resolve() if args.target else Path(git(["rev-parse", "--show-toplevel"], Path.cwd()).strip())
    if not git_ok(["rev-parse", "--git-dir"], target):
        raise Refused(f"{target} is not a git repository")
    src = SOURCE_ROOT
    dry = args.dry_run
    report = []

    def put(rel: str, content: str):
        p = target / rel
        if p.exists():
            report.append(("exists", rel))
            return
        report.append(("create", rel))
        if not dry:
            atomic_write(p, content)

    if target != src:
        for rel in COPY_SOURCES:
            s, d = src / rel, target / rel
            files = [s] if s.is_file() else sorted(x for x in s.rglob("*") if x.is_file() and "__pycache__" not in x.parts)
            for f in files:
                drel = (d / f.relative_to(s)).relative_to(target).as_posix() if s.is_dir() else rel
                if (target / drel).exists():
                    report.append(("exists", drel))
                    continue
                report.append(("create", drel))
                if not dry:
                    (target / drel).parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(f, target / drel)
    tsrc = (target if (target / CONTEXT_REL / "templates").exists() else src) / CONTEXT_REL / "templates"
    put(f"{CONTEXT_REL}/workflow.toml", (tsrc / "workflow.toml").read_text())
    for name, body in SKELETONS.items():
        put(f"{CONTEXT_REL}/{name}", body)
    put(f"{CONTEXT_REL}/STATUS.md", status_skeleton())
    if not dry:
        (target / CONTEXT_REL / "tasks").mkdir(parents=True, exist_ok=True)
    # AGENTS.md / CLAUDE.md managed blocks: inserted once, never rewritten
    for fname, key, header in (("AGENTS.md", "agents", "# AGENTS.md\n\nShared instructions for every coding agent in this repository. Project-specific rules: TBD.\n"),
                               ("CLAUDE.md", "claude", "# CLAUDE.md\n")):
        block_txt = (tsrc / f"{fname.split('.')[0]}.block.md").read_text().strip("\n")
        wrapped = f"{M[key][0]}\n{block_txt}\n{M[key][1]}\n"
        p = target / fname
        if not p.exists():
            report.append(("create", fname))
            if not dry:
                atomic_write(p, header + "\n" + wrapped)
            continue
        text = p.read_text()
        if M[key][0] in text or (key == "claude" and re.search(r"^@AGENTS\.md\s*$", text, re.M)):
            report.append(("exists", f"{fname} (managed block present)"))
            continue
        report.append(("append", f"{fname} (managed block)"))
        if not dry:
            atomic_write(p, text.rstrip("\n") + "\n\n" + wrapped)
    for verb, rel in report:
        say(f"{verb:7} {rel}")
    if git_ok(["check-ignore", "-q", ".claude/skills/dual-agent/SKILL.md"], target):
        say("warn    .claude/skills/ is gitignored — un-ignore `.claude/skills/` and `.claude/agents/` so the "
            "workflow is versioned (init does not edit .gitignore)")
    hints = detect_validation(target)
    say("validation command candidates (confirm env before using in a packet): " + (", ".join(hints) or "none found"))
    if not dry:
        info = doctor_info(target)
        info["validation_candidates"] = hints
        save_json(target / CONTEXT_REL / "var" / "env.json", info)
        say(f"tools: codex={info['codex']} · claude={info['claude']} · codex native sandbox: "
            f"{info['codex_native_sandbox']} · landlock ABI {info['landlock_abi']}")
    created = sum(1 for v, _ in report if v in ("create", "append"))
    say(f"init: {created} change(s){' (dry run)' if dry else ''}; existing files untouched")
    return EXIT_OK


def cmd_confine(args) -> int:
    cmd = args.command[1:] if args.command[:1] == ["--"] else args.command
    if not cmd:
        raise Refused("confine needs a command after --")
    try:
        landlock_restrict(args.allow or [], None if args.tcp_any else (args.tcp_port or []))
        seccomp_socket_filter(args.allow_udp, args.allow_unix)  # always: it also pins socket protocols
    except OSError as e:
        print(f"dual-agent confine: refusing to run unconfined: {e}", file=sys.stderr)
        return EXIT_REFUSED
    os.execvp(cmd[0], cmd)
    return EXIT_ERR  # unreachable


# --------------------------------------------------------------------------- CLI
def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="dual_agent.py", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("init", help="create/integrate the shared context (idempotent, never overwrites)")
    s.add_argument("--target")
    s.add_argument("--dry-run", action="store_true")
    s = sub.add_parser("doctor", help="tool versions, sandbox preflight, landlock")
    s.add_argument("--json", action="store_true")
    s = sub.add_parser("status")
    s.add_argument("--json", action="store_true")
    s = sub.add_parser("new-task", help="PLAN: scaffold a Task Packet and claim write ownership")
    s.add_argument("task_id")
    s.add_argument("--objective", required=True)
    s.add_argument("--worktree")
    s.add_argument("--create-worktree", action="store_true")
    s.add_argument("--branch")
    s.add_argument("--base", help="commit for --create-worktree (default HEAD)")
    for name in ("check-packet", "ready"):
        s = sub.add_parser(name)
        s.add_argument("task_id")
    for name in ("dispatch", "fix"):
        s = sub.add_parser(name)
        s.add_argument("task_id")
        s.add_argument("--sandbox", choices=SANDBOX_MODES)
        s.add_argument("--approval", help="Human approval note for landlock/danger-full-access")
        s.add_argument("--prepare-only", action="store_true", help="write the executor prompt for a manual Codex run")
        if name == "fix":
            s.add_argument("--validation", action="store_true", help="fix failing validation instead of review findings")
    s = sub.add_parser("triage", help="record Orchestrator dispositions for the latest review")
    s.add_argument("task_id")
    s.add_argument("--accept", help="comma-separated finding ids")
    s.add_argument("--defer", action="append", help='R-003="reason" (P2/P3 only)')
    s.add_argument("--reject", action="append", help='R-004="reason"')
    s.add_argument("--add", action="append",
                   help="Orchestrator finding, accepted for the next fix round: 'P2|location|what is wrong|how to fix'")
    s = sub.add_parser("verify", help="re-check a manual/interrupted round and record evidence")
    s.add_argument("task_id")
    s.add_argument("--ready", action="store_true")
    s = sub.add_parser("review", help="independent read-only Claude review of the current round")
    s.add_argument("task_id")
    s.add_argument("--prepare-only", action="store_true")
    s = sub.add_parser("record-review", help="record a review produced manually / by a subagent")
    s.add_argument("task_id")
    s.add_argument("--file", required=True)
    s.add_argument("--source", default="manual")
    for name in ("gate",):
        s = sub.add_parser(name)
        s.add_argument("task_id")
    s = sub.add_parser("complete", help="READY_FOR_MERGE -> COMPLETED after Human approval (no merge)")
    s.add_argument("task_id")
    s.add_argument("--approved-by", required=True)
    s.add_argument("--note")
    s = sub.add_parser("abandon", help="Human-approved cancellation of the active task (records kept)")
    s.add_argument("task_id")
    s.add_argument("--reason", required=True)
    s.add_argument("--approved-by", required=True)
    s = sub.add_parser("block")
    s.add_argument("task_id")
    s.add_argument("--reason", required=True)
    s = sub.add_parser("unblock")
    s.add_argument("task_id")
    s.add_argument("--to", choices=("PLAN", "READY", "REVIEW"), required=True)
    s.add_argument("--reason", required=True)
    s = sub.add_parser("resume", help="read-only recovery report: state vs repository")
    s.add_argument("--json", action="store_true")
    s = sub.add_parser("diff", help="print a task's result patch safely (instead of git diff in its worktree)")
    s.add_argument("task_id")
    s.add_argument("--stat", action="store_true", help="list changed files only")
    s = sub.add_parser("sync-context", help="refresh indexes, repair missing evidence entries, print checklist")
    s.add_argument("task_id", nargs="?")
    s = sub.add_parser("confine", help=argparse.SUPPRESS)
    s.add_argument("--allow", action="append")
    s.add_argument("--tcp-port", action="append", type=int, help="allowed TCP connect port (repeat)")
    s.add_argument("--tcp-any", action="store_true", help="do not restrict TCP connects")
    s.add_argument("--allow-udp", action="store_true")
    s.add_argument("--allow-unix", action="store_true")
    s.add_argument("command", nargs=argparse.REMAINDER)
    return p


HANDLERS = {"status": cmd_status, "new-task": cmd_new_task, "check-packet": cmd_check_packet,
            "ready": cmd_ready, "dispatch": cmd_dispatch, "fix": cmd_fix, "triage": cmd_triage,
            "verify": cmd_verify, "review": cmd_review, "record-review": cmd_record_review,
            "gate": cmd_gate, "complete": cmd_complete, "abandon": cmd_abandon, "block": cmd_block, "unblock": cmd_unblock,
            "resume": cmd_resume, "sync-context": cmd_sync_context, "diff": cmd_diff}


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    role = os.environ.get("DUAL_AGENT_ROLE", "")
    try:
        if role in MUTATING_FORBIDDEN_ROLES and args.cmd not in READONLY_CMDS:
            raise Refused(f"recursion guard: '{args.cmd}' is not allowed inside the {role} role — "
                          "only the Orchestrator drives the workflow")
        if args.cmd == "confine":
            return cmd_confine(args)
        if args.cmd == "init":
            return cmd_init(args)
        root = find_root()
        if args.cmd == "doctor":
            return cmd_doctor(root, args)
        ctx = Ctx(root)
        if args.cmd in READONLY_CMDS:
            return HANDLERS[args.cmd](ctx, args)
        with ControllerLock(ctx):
            return HANDLERS[args.cmd](ctx, args)
    except Refused as e:
        print(f"REFUSED: {e}", file=sys.stderr)
        return EXIT_REFUSED
    except CheckFailed as e:
        print(f"CHECK FAILED: {e}", file=sys.stderr)
        return EXIT_CHECK
    except AgentFailed as e:
        print(f"AGENT FAILED: {e}", file=sys.stderr)
        return EXIT_AGENT
    except KeyboardInterrupt:
        print("interrupted", file=sys.stderr)
        return 130


if __name__ == "__main__":
    sys.exit(main())
