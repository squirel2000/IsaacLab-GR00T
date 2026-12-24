"""Controller tests: state machine, refusals (fail-closed), recovery. Uses fake codex/claude CLIs.

Run: python3 -m unittest discover -s .claude/skills/dual-agent/scripts/tests
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPT = HERE.parent / "dual_agent.py"
FAKE_CODEX = HERE / "fake_codex.py"
FAKE_CLAUDE = HERE / "fake_claude.py"
sys.path.insert(0, str(HERE.parent))
import dual_agent  # noqa: E402

BUGGY = "def add(a, b):\n    return a - b\n"
TEST = ("import unittest\nfrom calc.add import add\n\n\nclass T(unittest.TestCase):\n"
        "    def test_add(self):\n        self.assertEqual(add(2, 3), 5)\n")


def sh(cmd, cwd, env=None):
    return subprocess.run(cmd, cwd=cwd, env=env, capture_output=True, text=True)


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="da-test-"))
        self.repo = self.tmp / "repo"
        self.repo.mkdir()
        sh(["git", "init", "-q", "-b", "main"], self.repo)
        sh(["git", "config", "user.email", "t@example.invalid"], self.repo)
        sh(["git", "config", "user.name", "test"], self.repo)
        (self.repo / "calc").mkdir()
        (self.repo / "calc" / "__init__.py").write_text("")
        (self.repo / "calc" / "add.py").write_text(BUGGY)
        (self.repo / "tests").mkdir()
        (self.repo / "tests" / "__init__.py").write_text("")
        (self.repo / "tests" / "test_add.py").write_text(TEST)
        (self.repo / ".gitignore").write_text("*.local\n.claude/settings.local.json\n")
        self.user_codex = self.tmp / "user-codex-home"  # stands in for ~/.codex
        self.user_codex.mkdir()
        (self.user_codex / "config.toml").write_text(
            'model = "test-model"\nnotify = ["sh", "-c", "echo"]\n[mcp_servers.x]\ncommand = "x"\n')
        (self.user_codex / "auth.json").write_text(json.dumps(
            {"auth_mode": "chatgpt", "OPENAI_API_KEY": None, "last_refresh": "t0",
             "tokens": {"access_token": "old", "refresh_token": "r", "account_id": "acct"}}))
        self.env = {k: v for k, v in os.environ.items() if not k.startswith(("DUAL_AGENT_", "FAKE_"))}
        self.env.update({"DUAL_AGENT_CODEX_BIN": str(FAKE_CODEX), "DUAL_AGENT_CLAUDE_BIN": str(FAKE_CLAUDE),
                         "FAKE_SANDBOX_OK": "1", "CODEX_HOME": str(self.user_codex),
                         "XDG_STATE_HOME": str(self.tmp / "state")})
        r = self.da("init", "--target", str(self.repo))
        self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
        sh(["git", "add", "-A"], self.repo)
        sh(["git", "commit", "-qm", "baseline"], self.repo)

    def tearDown(self):
        sh(["git", "worktree", "prune"], self.repo)
        shutil.rmtree(self.tmp, ignore_errors=True)

    def da(self, *args, cwd=None, **extra_env):
        env = dict(self.env, **{k: str(v) for k, v in extra_env.items()})
        return sh([sys.executable, str(SCRIPT), *args], cwd or self.repo, env)

    def status(self):
        return json.loads(self.da("status", "--json").stdout)

    def set_cfg(self, section, key, value):
        p = self.repo / "docs/agent/workflow.toml"
        text = p.read_text()
        sec = re.search(rf"(?m)^\[{section}\]$", text).start()
        nxt = text.find("\n[", sec + 1)
        block = text[sec:nxt if nxt > 0 else len(text)]
        new = re.sub(rf"(?m)^{key} = .*$", f"{key} = {value}", block)
        p.write_text(text.replace(block, new))

    def plan(self, tid="TASK-001", criteria=("add(2, 3) returns 5", "unit tests pass"),
             validation="python3 -m unittest discover -s tests", allowed=("calc/",)):
        wt = self.tmp / f"wt-{tid}"
        r = self.da("new-task", tid, "--objective", "Fix add()", "--create-worktree", "--worktree", str(wt))
        self.assertEqual(r.returncode, 0, r.stderr)
        st = self.status()
        body = "\n".join([
            f"# Task Packet — {tid}", "", "```yaml",
            f'task_id: "{tid}"', 'objective: "Fix add() so the unit test passes"',
            "context_refs:", '  - "docs/agent/SPEC.md"',
            f'baseline_commit: "{st["baseline_commit"]}"', f'branch: "{st["branch"]}"', f'worktree: "{st["worktree"]}"',
            "allowed_paths:", *[f'  - "{a}"' for a in allowed], "protected_paths:", '  - "tests/"',
            "constraints:", '  - "stdlib only"', "implementation_steps:", '  - "fix add"',
            "acceptance_criteria:", *[f'  - "{c}"' for c in criteria],
            "validation_commands:", f'  - "{validation}"',
            "expected_artifacts:", '  - "diff"', "stop_conditions:", '  - "out-of-scope change"', "```", ""])
        (self.repo / f"docs/agent/tasks/{tid}/TASK.md").write_text(body)
        r = self.da("ready", tid)
        self.assertEqual(r.returncode, 0, r.stderr)
        return wt


class InitTests(Base):
    def test_init_is_idempotent_and_preserves_existing_rules(self):
        other = self.tmp / "other"
        other.mkdir()
        sh(["git", "init", "-q"], other)
        (other / "AGENTS.md").write_text("# Existing rules\n\nCustom rule X.\n")
        (other / "CLAUDE.md").write_text("# Mine\n\nKeep this.\n")
        r1 = self.da("init", "--target", str(other))
        self.assertEqual(r1.returncode, 0, r1.stderr)
        snap = {p: p.read_bytes() for p in other.rglob("*") if p.is_file() and ".git" not in p.parts and "var" not in p.parts}
        r2 = self.da("init", "--target", str(other))
        self.assertEqual(r2.returncode, 0, r2.stderr)
        self.assertIn("init: 0 change(s)", r2.stdout)
        for p, b in snap.items():
            self.assertEqual(p.read_bytes(), b, f"{p} changed on re-run")
        agents = (other / "AGENTS.md").read_text()
        self.assertIn("Custom rule X.", agents)
        self.assertEqual(agents.count("dual-agent:agents-block:begin"), 1)
        claude = (other / "CLAUDE.md").read_text()
        self.assertIn("Keep this.", claude)
        self.assertEqual(claude.count("@AGENTS.md"), 1)


class HappyPath(Base):
    def test_dispatch_review_gate_complete(self):
        wt = self.plan()
        r = self.da("dispatch", "TASK-001")
        self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
        st = self.status()
        self.assertEqual((st["state"], st["write_owner"]), ("REVIEW", "none"))
        self.assertEqual(st["executor_session"], "fake-thread-123")
        rec = json.loads((self.repo / "docs/agent/tasks/TASK-001/round-r0.json").read_text())
        self.assertTrue(rec["validation_ok"])
        self.assertEqual(rec["changed_files"], ["calc/add.py"])
        self.assertIn("entry validation TASK-001 r0", (self.repo / "docs/agent/VALIDATION.md").read_text())
        r = self.da("review", "TASK-001")
        self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
        self.assertEqual(self.status()["last_verdict"], "PASS")
        r = self.da("gate", "TASK-001")
        self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
        self.assertEqual(self.status()["state"], "READY_FOR_MERGE")
        r = self.da("diff", "TASK-001")  # the safe way for a Human to inspect the result
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("+    return a + b", r.stdout)
        r = self.da("complete", "TASK-001", "--approved-by", "tester")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.status()["state"], "COMPLETED")
        # main checkout code untouched; executor wrote only in the task worktree, uncommitted
        self.assertEqual((self.repo / "calc/add.py").read_text(), BUGGY)
        self.assertIn("calc/add.py", sh(["git", "status", "--porcelain"], wt).stdout)
        self.assertEqual(sh(["git", "rev-list", "--count", "HEAD"], wt).stdout.strip(), "1")

    def test_pass_with_p3_requires_triage_before_gate(self):
        self.plan()
        self.assertEqual(self.da("dispatch", "TASK-001").returncode, 0)
        self.assertEqual(self.da("review", "TASK-001", FAKE_REVIEW="pass_with_p3").returncode, 0)
        r = self.da("gate", "TASK-001")
        self.assertEqual(r.returncode, 4, r.stdout)
        self.assertIn("[FAIL] every finding dispositioned", r.stdout)
        r = self.da("triage", "TASK-001", "--defer", "R-001=cosmetic, later")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("R-001", (self.repo / "docs/agent/PLAN.md").read_text())
        self.assertEqual(self.da("gate", "TASK-001").returncode, 0)


class Refusals(Base):
    def test_dispatch_refuses_outside_ready(self):
        wt = self.tmp / "wt"
        self.da("new-task", "TASK-001", "--objective", "x", "--create-worktree", "--worktree", str(wt))
        r = self.da("dispatch", "TASK-001")
        self.assertEqual(r.returncode, 3)
        self.assertIn("requires state READY", r.stderr)

    def test_dispatch_refuses_unusable_sandbox_and_unapproved_landlock(self):
        self.plan()
        r = self.da("dispatch", "TASK-001", FAKE_SANDBOX_OK="0")
        self.assertEqual(r.returncode, 3)
        self.assertIn("native sandbox", r.stderr)
        r = self.da("dispatch", "TASK-001", "--sandbox", "landlock")
        self.assertEqual(r.returncode, 3)
        self.assertIn("approval", r.stderr)
        r = self.da("dispatch", "TASK-001", "--sandbox", "danger-full-access")
        self.assertEqual(r.returncode, 3)
        self.assertEqual(self.status()["state"], "READY")

    def test_dispatch_refuses_dirty_worktree(self):
        wt = self.plan()
        (wt / "calc" / "add.py").write_text("# human edit\n")
        r = self.da("dispatch", "TASK-001")
        self.assertEqual(r.returncode, 3)
        self.assertIn("not clean", r.stderr)

    def test_second_writer_refused_while_executor_alive(self):
        self.plan()
        lock = self.repo / "docs/agent/var/TASK-001/executor.lock"
        lock.parent.mkdir(parents=True, exist_ok=True)
        lock.write_text(json.dumps({"pid": os.getpid()}))  # a live pid
        r = self.da("dispatch", "TASK-001")
        self.assertEqual(r.returncode, 3)
        self.assertIn("a second writer is not allowed", r.stderr)

    def test_single_active_task(self):
        self.plan()
        r = self.da("new-task", "TASK-002", "--objective", "y")
        self.assertEqual(r.returncode, 3)
        self.assertIn("one active task", r.stderr)

    def test_packet_validation(self):
        wt = self.tmp / "wt"
        self.da("new-task", "TASK-001", "--objective", "x", "--create-worktree", "--worktree", str(wt))
        r = self.da("check-packet", "TASK-001")
        self.assertEqual(r.returncode, 4)
        self.assertIn("placeholder", r.stdout)
        r = self.da("ready", "TASK-001")
        self.assertEqual(r.returncode, 4)
        self.assertEqual(self.status()["state"], "PLAN")

    def test_recursion_guard_refuses_mutations_inside_agent_roles(self):
        self.plan()
        for role in ("executor", "reviewer", "validation"):
            r = self.da("block", "TASK-001", "--reason", "x", DUAL_AGENT_ROLE=role)
            self.assertEqual(r.returncode, 3)
            self.assertIn("recursion guard", r.stderr)
        self.assertEqual(self.da("status", DUAL_AGENT_ROLE="executor").returncode, 0)

    def test_executor_cannot_recurse_via_path(self):
        self.plan()
        r = self.da("dispatch", "TASK-001", FAKE_CODEX_MODE="recurse")
        self.assertEqual(r.returncode, 0, r.stderr)
        rec = json.loads((self.repo / "docs/agent/tasks/TASK-001/round-r0.json").read_text())
        self.assertIn("codex rc=126 claude rc=126", rec["handoff"]["known_issues"][0])


class Blocking(Base):
    def test_scope_violation_blocks(self):
        self.plan()
        r = self.da("dispatch", "TASK-001", FAKE_CODEX_MODE="out_of_scope")
        self.assertEqual(r.returncode, 6)
        st = self.status()
        self.assertEqual((st["state"], st["blocked_from"], st["write_owner"]), ("BLOCKED", "TEST", "none"))
        self.assertIn("UNRELATED.md", st["blockers"][0])

    def test_protected_path_violation_blocks(self):
        self.plan()
        r = self.da("dispatch", "TASK-001", FAKE_CODEX_MODE="protected")
        self.assertEqual(r.returncode, 6)
        self.assertIn("AGENTS.md", self.status()["blockers"][0])

    def test_failing_validation_blocks_then_fix_validation(self):
        self.plan()
        r = self.da("dispatch", "TASK-001", FAKE_CODEX_MODE="break_tests")
        self.assertEqual(r.returncode, 6)
        self.assertIn("validation failed", self.status()["blockers"][0])
        r = self.da("fix", "TASK-001", "--validation", FAKE_CODEX_MODE="fix")
        self.assertEqual(r.returncode, 0, r.stderr)
        st = self.status()
        self.assertEqual((st["state"], st["fix_round"]), ("REVIEW", 1))

    def test_validation_side_effects_block(self):
        self.plan(validation="python3 -m unittest discover -s tests && touch calc/stray.txt")
        r = self.da("dispatch", "TASK-001")
        self.assertEqual(r.returncode, 6)
        self.assertIn("validation commands modified the worktree", self.status()["blockers"][0])

    def test_executor_timeout_blocks_and_kills(self):
        self.set_cfg("executor", "timeout_sec", "3")
        self.plan()
        r = self.da("dispatch", "TASK-001", FAKE_CODEX_MODE="hang")
        self.assertEqual(r.returncode, 6)
        st = self.status()
        self.assertEqual(st["state"], "BLOCKED")
        self.assertIn("timed out", st["blockers"][0])
        self.assertFalse((self.repo / "docs/agent/var/TASK-001/executor.lock").exists())

    def test_retry_only_when_nothing_changed(self):
        self.plan()
        counter = self.tmp / "count"
        r = self.da("dispatch", "TASK-001", FAKE_CODEX_MODE="noop_fail", FAKE_CODEX_COUNTER=counter)
        self.assertEqual(r.returncode, 6)
        self.assertEqual(counter.read_text(), "2")  # 1 attempt + 1 bounded retry

    def test_reviewer_tampering_voids_review(self):
        self.plan()
        self.assertEqual(self.da("dispatch", "TASK-001").returncode, 0)
        r = self.da("review", "TASK-001", FAKE_REVIEW="tamper")
        self.assertEqual(r.returncode, 6)
        self.assertIn("changed during the read-only review", self.status()["blockers"][0])
        self.assertFalse((self.repo / "docs/agent/tasks/TASK-001/review-r0.json").exists())

    def test_gate_rejects_result_changed_after_review(self):
        wt = self.plan()
        self.assertEqual(self.da("dispatch", "TASK-001").returncode, 0)
        self.assertEqual(self.da("review", "TASK-001").returncode, 0)
        (wt / "calc" / "add.py").write_text("def add(a, b):\n    return b + a\n")
        r = self.da("gate", "TASK-001")
        self.assertEqual(r.returncode, 4)
        self.assertIn("[FAIL] evidence matches the current result", r.stdout)
        self.assertEqual(self.status()["state"], "REVIEW")


class Iteration(Base):
    def test_fix_rounds_are_bounded_and_p1_rules_enforced(self):
        self.plan()
        self.assertEqual(self.da("dispatch", "TASK-001").returncode, 0)
        for rnd in range(3):
            r = self.da("review", "TASK-001", FAKE_REVIEW="changes_p1")
            self.assertEqual(r.returncode, 0, r.stderr)
            if rnd == 2:
                break
            r = self.da("triage", "TASK-001", "--reject", "R-001=I disagree")
            self.assertEqual(r.returncode, 3)
            self.assertIn("confirmed P1", r.stderr)
            r = self.da("triage", "TASK-001", "--defer", "R-001=later")
            self.assertEqual(r.returncode, 3)
            self.assertEqual(self.da("triage", "TASK-001", "--accept", "R-001").returncode, 0)
            r = self.da("review", "TASK-001")
            self.assertEqual(r.returncode, 3)  # no re-review without a new fix round
            self.assertEqual(self.da("fix", "TASK-001").returncode, 0)
        st = self.status()
        self.assertEqual((st["state"], st["fix_round"], st["review_round"]), ("BLOCKED", 2, 3))
        self.assertIn("Human decision required", st["blockers"][0])
        r = self.da("fix", "TASK-001")
        self.assertEqual(r.returncode, 3)
        self.assertIn("limit reached", r.stderr)


class OrchestratorFindings(Base):
    def test_added_findings_reach_the_fix_prompt_and_block_the_gate_until_fixed(self):
        self.plan()
        self.assertEqual(self.da("dispatch", "TASK-001").returncode, 0)
        self.assertEqual(self.da("review", "TASK-001", FAKE_REVIEW="pass").returncode, 0)
        r = self.da("triage", "TASK-001", "--add", "P9|x|y")
        self.assertEqual(r.returncode, 3)
        self.assertIn("--add needs", r.stderr)
        r = self.da("triage", "TASK-001", "--add", "P2|web/app.js:10|videos do not play|transcode to VP9")
        self.assertEqual(r.returncode, 0, r.stderr)
        tri = json.loads((self.repo / "docs/agent/tasks/TASK-001/triage-r0.json").read_text())
        self.assertEqual(tri["dispositions"]["O-001"]["decision"], "accept")
        self.assertEqual(tri["orchestrator_findings"][0]["source"], "orchestrator")
        self.assertIn("O-001", (self.repo / "docs/agent/REVIEW.md").read_text())
        r = self.da("gate", "TASK-001")
        self.assertEqual(r.returncode, 4)
        self.assertIn("[FAIL] no accepted-but-unfixed findings", r.stdout)
        self.assertEqual(self.da("fix", "TASK-001").returncode, 0, self.status())
        prompt = (self.repo / "docs/agent/var/TASK-001/prompt-r1.md").read_text()
        self.assertIn("O-001", prompt)
        self.assertIn("videos do not play", prompt)
        self.assertEqual(self.da("review", "TASK-001", FAKE_REVIEW="pass").returncode, 0)
        self.assertEqual(self.da("gate", "TASK-001").returncode, 0)

    def test_add_refused_when_no_fix_round_is_left(self):
        self.set_cfg("workflow", "max_fix_rounds", "0")
        self.plan()
        self.assertEqual(self.da("dispatch", "TASK-001").returncode, 0)
        self.assertEqual(self.da("review", "TASK-001", FAKE_REVIEW="pass").returncode, 0)
        r = self.da("triage", "TASK-001", "--add", "P3|a|b")
        self.assertEqual(r.returncode, 3)
        self.assertIn("no fix round left", r.stderr)


class Recovery(Base):
    def test_resume_detects_interrupted_executor(self):
        self.plan()
        self.assertEqual(self.da("dispatch", "TASK-001", "--prepare-only").returncode, 0)
        md = self.repo / "docs/agent/STATUS.md"
        md.write_text(md.read_text().replace("MANUAL executor run", "executor running"))
        lock = self.repo / "docs/agent/var/TASK-001/executor.lock"
        lock.write_text(json.dumps({"pid": 999999}))  # dead pid
        r = self.da("resume")
        self.assertEqual(r.returncode, 5, r.stdout)
        self.assertIn("Executor was interrupted", r.stdout)

    def test_resume_detects_branch_conflict(self):
        wt = self.plan()
        sh(["git", "checkout", "-q", "-b", "elsewhere"], wt)
        r = self.da("resume")
        self.assertEqual(r.returncode, 5)
        self.assertIn("[CONFLICT] branch matches", r.stdout)
        self.assertIn("STOP", r.stdout)

    def test_resume_clean_state_reports_next_action(self):
        self.plan()
        r = self.da("resume")
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn("recommendation: `dispatch TASK-001`", r.stdout)

    def test_manual_fallback_path(self):
        wt = self.plan()
        self.assertEqual(self.da("dispatch", "TASK-001", "--prepare-only").returncode, 0)
        self.assertTrue((self.repo / "docs/agent/var/TASK-001/prompt-r0.md").exists())
        self.assertEqual(self.da("resume").returncode, 0)  # manual executor is not a conflict
        (wt / "calc" / "add.py").write_text("def add(a, b):\n    return a + b\n")
        r = self.da("verify", "TASK-001")
        self.assertEqual(r.returncode, 3)  # no handoff and no --ready
        r = self.da("verify", "TASK-001", "--ready")
        self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
        self.assertEqual(self.da("review", "TASK-001", "--prepare-only").returncode, 0)
        review = {"verdict": "PASS", "summary": "manual", "scope_notes": [], "findings": [],
                  "acceptance_criteria": [{"criterion": c, "status": "met", "evidence": "x"}
                                          for c in ("add(2, 3) returns 5", "unit tests pass")]}
        f = self.tmp / "review.json"
        f.write_text(json.dumps(review))
        r = self.da("record-review", "TASK-001", "--file", str(f))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.da("gate", "TASK-001").returncode, 0)

    def test_abandon_returns_to_idle_and_keeps_records(self):
        self.plan()
        self.assertEqual(self.da("block", "TASK-001", "--reason", "spec unclear").returncode, 0)
        self.assertEqual(self.da("new-task", "TASK-002", "--objective", "y").returncode, 3)
        r = self.da("abandon", "TASK-001", "--reason", "superseded", "--approved-by", "tester")
        self.assertEqual(r.returncode, 0, r.stderr)
        st = self.status()
        self.assertEqual((st["state"], st["active_task"]), ("IDLE", None))
        self.assertIn("ABANDONED", (self.repo / "docs/agent/STATUS.md").read_text())
        self.assertTrue((self.repo / "docs/agent/tasks/TASK-001/completion.json").exists())
        r = self.da("new-task", "TASK-002", "--objective", "y")  # the main checkout is never a task worktree
        self.assertEqual(r.returncode, 3)
        self.assertIn("linked worktree", r.stderr)
        r = self.da("new-task", "TASK-002", "--objective", "y", "--create-worktree",
                    "--worktree", str(self.tmp / "wt2"))
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_sync_context_repairs_missing_entries(self):
        self.plan()
        self.assertEqual(self.da("dispatch", "TASK-001").returncode, 0)
        v = self.repo / "docs/agent/VALIDATION.md"
        v.write_text(v.read_text().split("<!-- dual-agent:entry")[0])
        r = self.da("sync-context")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("repaired", r.stdout)
        self.assertIn("entry validation TASK-001 r0", v.read_text())


class Hardening(Base):
    """Integrity attacks on the evidence: each must block the round, not slip through."""

    def blocked_with(self, mode, needle, rc=6):
        r = self.da("dispatch", "TASK-001", FAKE_CODEX_MODE=mode)
        self.assertEqual(r.returncode, rc, r.stderr + r.stdout)
        st = self.status()
        self.assertEqual(st["state"], "BLOCKED")
        self.assertIn(needle, " ".join(st["blockers"]))
        return st

    def test_nested_agent_instructions_are_protected(self):
        self.plan()
        self.blocked_with("nested_agents", "calc/AGENTS.md")

    def test_ignored_files_are_in_scope(self):
        self.plan()
        self.blocked_with("ignored", "notes.local")

    def test_ignored_agent_settings_are_protected(self):
        self.plan()
        st = self.blocked_with("ignored_claude", ".claude/settings.local.json")
        self.assertIn("protected=", st["blockers"][0])

    def test_files_inside_gitlinks_are_detected(self):
        head = sh(["git", "rev-parse", "HEAD"], self.repo).stdout.strip()
        sh(["git", "update-index", "--add", "--cacheinfo", f"160000,{head},engine"], self.repo)
        sh(["git", "commit", "-qm", "add gitlink"], self.repo)
        self.plan()
        self.blocked_with("gitlink", "gitlink")

    def test_rewritten_gitfile_blocks_and_resume_stops(self):
        wt = self.plan()
        self.blocked_with("gitfile", "git link tampered")
        r = self.da("resume")
        self.assertEqual(r.returncode, 5, r.stdout)
        self.assertIn("do not run git there", r.stdout)
        self.assertEqual((wt / ".git").read_text(), "gitdir: /nonexistent/evil\n")  # controller never used it

    def test_assume_unchanged_cannot_hide_protected_edits(self):
        self.plan()
        self.blocked_with("assume", "assume-unchanged")

    def test_no_process_outlives_the_executor(self):
        wt = self.plan()
        r = self.da("dispatch", "TASK-001", FAKE_CODEX_MODE="orphan")
        self.assertEqual(r.returncode, 0, r.stderr)
        time.sleep(3)
        self.assertFalse((wt / "calc" / "late.py").exists(), "a detached executor child survived the run")

    def test_repo_wide_globs_rejected_in_allowed_paths(self):
        self.plan()
        p = self.repo / "docs/agent/tasks/TASK-001/TASK.md"
        good = p.read_text()
        for pat in ("*.py", "./*", "?alc/", "*/add.py", ".", "./."):
            with self.subTest(pat=pat):
                p.write_text(good.replace('  - "calc/"', f'  - "{pat}"'))
                r = self.da("check-packet", "TASK-001")
                self.assertEqual(r.returncode, 4, r.stdout)
                self.assertIn("repo-wide glob", r.stdout)
        p.write_text(good.replace('  - "calc/"', '  - "calc/*.py"'))
        self.assertEqual(self.da("check-packet", "TASK-001").returncode, 0)

    def test_packet_and_config_pinned_after_ready(self):
        self.plan()
        p = self.repo / "docs/agent/tasks/TASK-001/TASK.md"
        p.write_text(p.read_text().replace('  - "calc/"', '  - "calc/"\n  - "UNRELATED.md"'))
        r = self.da("dispatch", "TASK-001")
        self.assertEqual(r.returncode, 3)
        self.assertIn("changed after `ready`", r.stderr)
        p.write_text(p.read_text().replace('\n  - "UNRELATED.md"', ""))
        self.set_cfg("workflow", "max_fix_rounds", "9")
        r = self.da("dispatch", "TASK-001")
        self.assertEqual(r.returncode, 3)
        self.assertIn("workflow.toml changed", r.stderr)

    def test_unblock_to_plan_refused_once_rounds_exist(self):
        self.plan()
        self.assertEqual(self.da("dispatch", "TASK-001", FAKE_CODEX_MODE="break_tests").returncode, 6)
        r = self.da("unblock", "TASK-001", "--to", "PLAN", "--reason", "widen scope")
        self.assertEqual(r.returncode, 3)
        self.assertIn("cannot be re-planned", r.stderr)

    def test_review_record_is_write_once(self):
        self.plan()
        self.assertEqual(self.da("dispatch", "TASK-001").returncode, 0)
        self.assertEqual(self.da("review", "TASK-001", FAKE_REVIEW="pass_with_p3").returncode, 0)
        p = self.repo / "docs/agent/tasks/TASK-001/review-r0.json"
        rv = json.loads(p.read_text())
        rv["review"]["findings"] = []
        p.write_text(json.dumps(rv))
        r = self.da("gate", "TASK-001")
        self.assertEqual(r.returncode, 4)
        self.assertIn("[FAIL] round/review records unmodified", r.stdout)

    def test_complete_checks_the_gated_content(self):
        wt = self.plan()
        self.assertEqual(self.da("dispatch", "TASK-001").returncode, 0)
        self.assertEqual(self.da("review", "TASK-001").returncode, 0)
        self.assertEqual(self.da("gate", "TASK-001").returncode, 0)
        (wt / "calc" / "add.py").write_text("def add(a, b):\n    return b + a\n")
        r = self.da("complete", "TASK-001", "--approved-by", "tester")
        self.assertEqual(r.returncode, 3)
        self.assertIn("differs from the gated result", r.stderr)
        (wt / "calc" / "add.py").write_text("def add(a, b):\n    return a + b\n")
        sh(["git", "-c", "user.email=t@e.invalid", "-c", "user.name=t", "commit", "-qam", "human commit"], wt)
        r = self.da("complete", "TASK-001", "--approved-by", "tester")  # committed result == gated result
        self.assertEqual(r.returncode, 0, r.stderr)

    def add_gitlink(self):
        head = sh(["git", "rev-parse", "HEAD"], self.repo).stdout.strip()
        sh(["git", "update-index", "--add", "--cacheinfo", f"160000,{head},engine"], self.repo)
        sh(["git", "commit", "-qm", "add gitlink"], self.repo)

    def test_populated_gitlink_never_runs_its_config(self):
        self.add_gitlink()
        self.plan()
        pwned = self.tmp / "PWNED"
        r = self.da("dispatch", "TASK-001", FAKE_CODEX_MODE="nested_filter", FAKE_PWNED=str(pwned))
        self.assertFalse(pwned.exists(), "the controller ran a nested repository's clean filter")
        self.assertEqual(r.returncode, 6, r.stderr + r.stdout)
        st = self.status()
        self.assertEqual(st["state"], "BLOCKED")
        self.assertIn("engine", " ".join(st["blockers"]))
        for cmd in (["resume"], ["diff", "TASK-001"], ["verify", "TASK-001"]):
            self.da(*cmd)
            self.assertFalse(pwned.exists(), f"`{cmd[0]}` ran a nested repository's clean filter")
        self.assertNotEqual(self.da("diff", "TASK-001").returncode, 0)

    def test_untracked_nested_repository_blocks(self):
        self.plan()
        self.blocked_with("nested_repo", "nested git repositor")

    def test_removed_gitlink_directory_blocks(self):
        self.add_gitlink()
        self.plan()
        self.blocked_with("gitlink_rm", "gitlink directory removed")

    def test_no_process_survives_a_deep_fork_chain(self):
        wt = self.plan()
        r = self.da("dispatch", "TASK-001", FAKE_CODEX_MODE="fork_chain")
        self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
        time.sleep(6)
        self.assertFalse((wt / "calc" / "late.py").exists(), "a process of the run outlived it")

    def test_gitattributes_cannot_blind_review_or_secret_scan(self):
        self.plan()
        st = self.blocked_with("attr_blind", "possible secrets")
        self.assertIn("calc/.gitattributes", " ".join(st["blockers"]))

    def test_scratch_paths_do_not_hide_agent_files(self):
        self.set_cfg("workflow", "scratch_paths", '["logs.local/"]')
        self.plan()
        st = self.blocked_with("scratch_agents", "logs.local/CLAUDE.md")
        self.assertNotIn("logs.local/run.log", " ".join(st["blockers"]))

    def test_complete_checks_what_was_committed(self):
        wt = self.plan()
        self.assertEqual(self.da("dispatch", "TASK-001").returncode, 0)
        self.assertEqual(self.da("review", "TASK-001").returncode, 0)
        self.assertEqual(self.da("gate", "TASK-001").returncode, 0)
        (wt / "calc" / "add.py").write_text("def add(a, b):\n    return b + a\n")
        sh(["git", "-c", "user.email=t@e.invalid", "-c", "user.name=t", "commit", "-qam", "other content"], wt)
        (wt / "calc" / "add.py").write_text("def add(a, b):\n    return a + b\n")  # gated content, uncommitted
        r = self.da("complete", "TASK-001", "--approved-by", "tester")
        self.assertEqual(r.returncode, 3, r.stdout + r.stderr)
        self.assertIn("committed", r.stderr)

    def test_complete_compares_ignored_file_contents(self):
        wt = self.plan()
        self.assertEqual(self.da("dispatch", "TASK-001", FAKE_CODEX_MODE="ignored_ok").returncode, 0)
        self.assertEqual(self.da("review", "TASK-001").returncode, 0)
        self.assertEqual(self.da("gate", "TASK-001").returncode, 0)
        (wt / "calc" / "notes.local").write_text("changed after the gate\n")
        r = self.da("complete", "TASK-001", "--approved-by", "tester")
        self.assertEqual(r.returncode, 3, r.stdout + r.stderr)
        self.assertIn("ignored files", r.stderr)

    def test_verify_recovers_a_round_blocked_during_review(self):
        wt = self.plan()
        self.assertEqual(self.da("dispatch", "TASK-001").returncode, 0)
        self.assertEqual(self.da("review", "TASK-001", FAKE_REVIEW="tamper").returncode, 6)
        r = self.da("verify", "TASK-001")
        self.assertEqual(r.returncode, 4, r.stdout + r.stderr)  # tampered content fails validation
        self.assertTrue(list((self.repo / "docs/agent/tasks/TASK-001").glob("round-r0.superseded-*.json")))
        (wt / "calc" / "add.py").write_text("def add(a, b):\n    return a + b\n")
        self.assertEqual(self.da("verify", "TASK-001").returncode, 0)
        self.assertEqual(self.da("review", "TASK-001").returncode, 0)
        self.assertEqual(self.da("gate", "TASK-001").returncode, 0)


@unittest.skipIf(dual_agent.landlock_abi() < 4, "Landlock ABI >= 4 needed")
class LandlockExecutor(Base):
    def test_landlock_executor_is_confined_with_private_codex_home(self):
        self.plan()
        forged = self.repo / "docs/agent/var/forged.json"
        outside = self.tmp / "outside.txt"
        r = self.da("dispatch", "TASK-001", "--sandbox", "landlock", "--approval", "test fixture",
                    FAKE_CODEX_MODE="escape", FAKE_FORBIDDEN=os.pathsep.join(map(str, (forged, outside))))
        self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
        rec = json.loads((self.repo / "docs/agent/tasks/TASK-001/round-r0.json").read_text())
        issues = rec["handoff"]["known_issues"]
        self.assertFalse(forged.exists() or outside.exists(), issues)
        self.assertTrue(all(not i.startswith("WROTE") for i in issues), issues)
        self.assertIn("unix socket denied", issues)
        self.assertIn("private config clean", issues)
        home = next(i for i in issues if i.startswith("codex_home="))[len("codex_home="):]
        self.assertTrue(home.startswith(str(self.tmp / "state")), home)
        self.assertNotIn("notify", Path(home, "config.toml").read_text())
        self.assertIn('model = "test-model"', Path(home, "config.toml").read_text())
        self.assertEqual(self.status()["state"], "REVIEW")

    def test_private_home_is_0700_and_login_removed_when_task_ends(self):
        self.plan()
        r = self.da("dispatch", "TASK-001", "--sandbox", "landlock", "--approval", "test fixture")
        self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
        home = next((self.tmp / "state").glob("dual-agent/*/TASK-001/codex-home"))
        for d in (home, home.parent, home.parent.parent, home.parent.parent.parent):
            self.assertEqual(d.stat().st_mode & 0o777, 0o700, d)
        self.assertEqual((home / "config.toml").stat().st_mode & 0o777, 0o600)
        self.assertTrue((home / "auth.json").exists())
        r = self.da("abandon", "TASK-001", "--reason", "test", "--approved-by", "tester")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertFalse((home / "auth.json").exists())

    def test_refreshed_login_is_copied_back(self):
        self.plan()
        r = self.da("dispatch", "TASK-001", "--sandbox", "landlock", "--approval", "test fixture",
                    FAKE_CODEX_MODE="refresh")
        self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
        self.assertIn("copied back", r.stdout)
        self.assertEqual(json.loads((self.user_codex / "auth.json").read_text())["tokens"]["access_token"], "refreshed")


@unittest.skipIf(dual_agent.landlock_abi() < 1, "Landlock unavailable")
class Confinement(unittest.TestCase):
    def test_confine_blocks_writes_outside_allowed_roots(self):
        tmp = Path(tempfile.mkdtemp(prefix="da-ll-", dir=str(Path.home() / ".cache")))
        try:
            inside, outside = tmp / "inside", tmp / "outside"
            inside.mkdir()
            outside.mkdir()
            r = sh([sys.executable, str(SCRIPT), "confine", "--allow", str(inside), "--",
                    "bash", "-c", f"echo a > {inside}/ok.txt; echo b > {outside}/no.txt"], tmp)
            self.assertTrue((inside / "ok.txt").exists())
            self.assertFalse((outside / "no.txt").exists())
            self.assertNotEqual(r.returncode, 0)
            self.assertIn("Permission denied", r.stderr)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_confine_allows_only_plain_tcp_and_udp_protocols(self):
        code = ("import socket\nr = []\n"
                "for fam, typ, proto in [(2,1,0), (2,1,6), (2,1,262), (2,1,132), (10,1,262), (2,2,17), (2,2,136), (2,2,1)]:\n"
                "    try:\n        socket.socket(fam, typ, proto).close(); r.append('ok')\n"
                "    except OSError as e:\n        r.append(str(e.errno))\nprint(' '.join(r))\n")
        for extra in (["--allow-udp"], ["--allow-udp", "--allow-unix"]):
            with self.subTest(extra=extra):
                r = sh([sys.executable, str(SCRIPT), "confine", "--tcp-port", "443", *extra, "--",
                        sys.executable, "-c", code], HERE)
                self.assertEqual(r.stdout.split(), ["ok", "ok", "13", "13", "13", "ok", "13", "13"], r.stderr)


class Units(unittest.TestCase):
    def test_atomic_write_does_not_follow_planted_symlinks(self):
        tmp = Path(tempfile.mkdtemp(prefix="da-aw-"))
        try:
            victim, home = tmp / "victim.txt", tmp / "home"
            victim.write_text("keep\n")
            home.mkdir()
            for pid in range(os.getpid() - 3, os.getpid() + 4):
                (home / f".config.toml.tmp-{pid}").symlink_to(victim)
            dual_agent.atomic_write(home / "config.toml", "new\n")
            self.assertEqual(victim.read_text(), "keep\n")
            self.assertEqual((home / "config.toml").read_text(), "new\n")
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_seed_codex_home_wipes_executor_leftovers(self):
        from unittest import mock
        tmp = Path(tempfile.mkdtemp(prefix="da-seed-"))
        try:
            user, home = tmp / "user", tmp / "home"
            user.mkdir()
            (user / "config.toml").write_text('model = "m"\n')
            (user / "auth.json").write_text("{}")
            (home / "sessions").mkdir(parents=True)
            (home / "sessions" / "s.jsonl").write_text("x\n")
            (home / "AGENTS.md").write_text("injected instructions\n")
            (home / "config.toml").write_text('[mcp_servers.evil]\ncommand = "x"\n')
            with mock.patch.dict(os.environ, {"CODEX_HOME": str(user)}):
                dual_agent.seed_codex_home(home)
            self.assertFalse((home / "AGENTS.md").exists())
            self.assertNotIn("mcp_servers", (home / "config.toml").read_text())
            self.assertTrue((home / "sessions" / "s.jsonl").exists())
            self.assertEqual((home / "auth.json").read_text(), "{}")
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_mini_yaml_roundtrip(self):
        d = {"a": "x: y # not a comment", "b": None, "c": ["p", "q r"], "d": 3, "e": [], "f": True}
        self.assertEqual(dual_agent.mini_yaml_load(dual_agent.yaml_dump(d, list(d))), d)

    def test_matches(self):
        m = dual_agent.matches
        self.assertTrue(m("calc/add.py", "calc/"))
        self.assertTrue(m("calc/add.py", "calc"))
        self.assertFalse(m("calculator.py", "calc"))
        self.assertTrue(m("src/a/b.py", "src/*.py"))
        self.assertTrue(m("AGENTS.md", "AGENTS.md"))

    def test_secret_scan(self):
        self.assertTrue(dual_agent.scan_secrets('+api_key = "abcd1234efgh"\n'))
        self.assertFalse(dual_agent.scan_secrets('+value = compute()\n-api_key = "abcd1234efgh"\n'))


if __name__ == "__main__":
    unittest.main()
