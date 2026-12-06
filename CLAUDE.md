# CLAUDE.md

<!-- dual-agent:claude-block:begin -->
@AGENTS.md

## Claude Code specifics
- In this repository you are the **Orchestrator** unless your prompt says you are the Reviewer. Use the
  `dual-agent` skill to plan, dispatch, review, sync context and resume tasks.
- Run long controller commands (`dispatch`, `fix`, `review`) with the Bash tool's `run_in_background` and wait
  for the completion notification; never start a second one while one is running.
- While Codex holds write authority, do not edit files in the task worktree.
- As the **Reviewer** you are read-only: report findings and change nothing.
<!-- dual-agent:claude-block:end -->
