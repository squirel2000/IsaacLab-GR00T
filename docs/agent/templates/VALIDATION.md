# Validation entry template

The controller appends one entry per executor round to `docs/agent/VALIDATION.md` from commands it ran itself
(record: `docs/agent/tasks/<TASK-ID>/round-r<N>.json`, raw logs: `docs/agent/var/<TASK-ID>/`). Use this
template only for evidence gathered outside the controller (e.g. a Human-approved simulation or hardware
stage), appended by hand under a `### <TASK-ID> · <stage>` heading.

```yaml
task_id: TASK-001
stage: "unit | integration | simulation smoke | benchmark | hardware (Human-approved)"
environment: "<host, conda env / venv, GPU, versions, seeds>"
commands:
  - command: "<exact command>"
    exit_code: 0
    result: pass                  # pass / fail / not_run
    evidence: "<log or artifact path, key numbers>"
not_run:
  - "<required check not executed, and why>"
artifacts: ["<path to logs, videos, checkpoints — index only>"]
```

A required check that was not run blocks the quality gate; say so explicitly instead of omitting it.
