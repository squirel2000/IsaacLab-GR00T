# Task Packet — TASK-004

Written by the Orchestrator (Claude). Every field is required; write `["N/A"]` only where a field truly does
not apply (never for `allowed_paths`, `acceptance_criteria`, `validation_commands`, `stop_conditions`).
`task_id`, `baseline_commit`, `branch` and `worktree` were filled by `new-task`; do not change them.
The controller parses the first `yaml` block below: keep to plain scalars and lists of quoted strings, and
replace every `<FILL ...>` placeholder. Check it with `dual_agent.py check-packet TASK-004`.

```yaml
task_id: "TASK-004"
objective: "Restructure agents/: move the shared non-agent folders into agents/shared/ (skillkit, commons, tools) and agents/docs to docs/agents, update every live reference, keep all tests and tools working (re-plan of TASK-003 with plain mv)"
context_refs:
  - "workspace.yaml and paths.env (path truth; flat key: path lines)"
  - "agents/README.md, README.md, docs/agent/ARCHITECTURE.md, AGENTS.md"
  - "agents/tools/workspace_paths.py (finds the root by walking up to workspace.yaml)"
  - "/home/asus/Gits/IsaacLab-GR00T/docs/agent/var/TASK-004/check_move.py (the move checker the Orchestrator wrote; read it first: it defines the substitution, the allowed hand edits and the hard violations)"
baseline_commit: "2f4228f928b146dbfd1884a54c2d425b4fc3c430"
branch: "task/task-004"
worktree: "/home/asus/Gits/IsaacLab-GR00T.worktrees/TASK-004"
allowed_paths:
  - "agents/shared/"
  - "agents/skillkit/"
  - "agents/commons/"
  - "agents/tools/"
  - "agents/docs/"
  - "docs/agents/"
  - "agents/README.md"
  - "README.md"
  - "workspace.yaml"
  - "paths.env"
  - ".gitignore"
  - ".vscode/settings.json"
  - "agents/evalbot/"
  - "agents/rldx-trainbot/"
  - "agents/vla-trainbot/"
  - "agents/vlm-trainbot/"
  - "agents/dm05-trainbot/"
  - "agents/teleopbot/"
  - "agents/rosbot/"
  - "agents/robodojo-evalbot/"
  - "agents/tactilebot/"
  - "agents/openarm-agentbot/"
  - "engines/vla/fluxvla_openarm/tests/test_workspace_keys.py"
protected_paths:
  - "engines/sim/"
  - "engines/vla/Isaac-GR00T"
  - "engines/bench/"
  - "agents/agentbot"
  - "agents/openarm-agentbot/registry/registry.json"
  - "agents/openarm-agentbot/registry/graph_"
  - "agents/openarm-agentbot/registry/DEPLOYED.json"
  - "docs/agent/tasks/"
  - "docs/agent/DECISIONS.md"
  - "docs/agent/PLAN.md"
  - "docs/agent/REVIEW.md"
  - "docs/agent/VALIDATION.md"
  - "docs/agent/STATUS.md"
  - "docs/superpowers/"
  - "openspec/"
  - "docs/research/"
constraints:
  - "Goal (Human decision 2026-12-21): agents/ top level should hold only role agents. Shared, non-agent folders move: agents/skillkit -> agents/shared/skillkit, agents/commons -> agents/shared/commons, agents/tools -> agents/shared/tools, agents/docs -> docs/agents. Nothing else is renamed (bot folder names stay). agents/databot is untracked: leave it alone."
  - "This is a MOVE, not a rewrite. Move the four folders with plain mv (NOT git mv: the sandbox cannot write the git index, and you must never stage or commit). Git detects the renames when the Human commits, so history still follows. Every other change must be exactly one of: (a) the path substitution the checker applies (agents/skillkit|commons|tools -> agents/shared/..., agents/docs -> docs/agents, and the split form 'agents' / 'tools' -> 'agents' / 'shared' / 'tools' in Python path joins), applied to every live reference; (b) a depth fix where code or a relative link computes a path by counting parent directories and the move changed the depth (Python parents[N], dirname chains, ../ in Markdown/HTML links and shell scripts); (c) the hand edits listed in implementation_steps. No refactoring, no reformatting, no content changes beyond these."
  - "Historical records are NOT rewritten (they describe what was true then): docs/agent/** (records and context files; the Orchestrator updates ARCHITECTURE.md itself), docs/superpowers/**, openspec/**, docs/research/** (the Orchestrator updates the reports and their published copies itself). Everything else that is tracked and mentions an old path is live and must be updated, including comments, docstrings, READMEs, charters, runbooks, cards under agents/openarm-agentbot/registry/cards/ and files inside the moved folders."
  - "engines/* are out of scope except the one tracked test engines/vla/fluxvla_openarm/tests/test_workspace_keys.py, whose sys.path join must follow agents/tools. agents/agentbot is a separate repository (gitlink): do not touch it (it has no references to the moved paths). registry.json, graph files and DEPLOYED.json must stay byte-identical; if skill_lint's build-cards check needs regenerated card blocks, regenerate only through the existing tool and only path text may change."
  - "Run everything with /home/asus/miniforge3/envs/env_isaaclab/bin/python. Do not install anything, do not run simulators, GPU or network jobs, do not commit or push. The worktree has no engines/sim/IsaacLab or FluxVLA checkout: tests that need them fail at baseline too and are excluded from validation (see validation_commands)."
implementation_steps:
  - "Read the checker /home/asus/Gits/IsaacLab-GR00T/docs/agent/var/TASK-004/check_move.py first. Run it once before changing anything: it must report the moves as missing (this reproduces the current layout)."
  - "mkdir -p agents/shared && mv agents/skillkit agents/shared/skillkit && mv agents/commons agents/shared/commons && mv agents/tools agents/shared/tools && mv agents/docs docs/agents (plain mv; no git command that writes the index). The moved files are untracked until the Human commits, so search them with git grep --untracked (or grep -r)."
  - "Apply the path substitution to every live tracked file (see constraints for the excluded historical paths and engines). Find them with: git grep --untracked -nP '(?<![\\w.-])agents/(skillkit|commons|tools|docs)(?![\\w-])' and git grep --untracked -nP 'agents.\\s*/\\s*.(tools|commons|skillkit|docs).' (the second catches Path joins such as ROOT / 'agents' / 'tools'). AGENTS.md has no reference to the moved paths and is not edited. Include .gitignore (agents/tools/common/tmp/, agents/docs/eval-reports/...), .vscode/settings.json and workspace.yaml / paths.env (keys skillkit, commons, common_tools, skill_studio and the comment that names workspace_paths.py)."
  - "Depth fixes: in the moved trees search for parents[, .parent.parent, dirname and ../ (Python, shell, Markdown, HTML). Fix every path that now resolves to the wrong place, e.g. agents/shared/skillkit/tests/test_skillkit.py ROOT = KIT.parents[1] must become the repo root (prefer walking up to workspace.yaml as skillkit.py repo_root does), and relative links from docs/agents/** or agents/shared/** to other repo files. Also fix relative links in other files that point into the moved folders (for example ../tools/ from an agent README). The checker must show no more broken relative links than at baseline."
  - "Hand edits: (1) new agents/shared/README.md: what shared/ holds and why it is not an agent (one table row each for skillkit, commons, tools), and that paths are resolved through workspace.yaml keys; (2) agents/README.md: the table lists only role agents; replace the 'Shared here as well' paragraph with a short section pointing to shared/ and to docs/agents/; (3) README.md: the control-plane description says agents/ holds role agents plus agents/shared/ (method kit, shared facts, shared tools) and that workspace-level docs live in docs/agents/; (4) workspace.yaml: add key shared: agents/shared and agent_docs: docs/agents (and the matching paths.env lines in its existing style). Keep each edit short and in the file's existing style."
  - "Verify with every validation command; then run the checker and copy its HAND-EDITED OR UNEXPLAINED list into the handoff with one line per file saying which rule (b or c) it falls under."
acceptance_criteria:
  - "All validation_commands exit 0."
  - "agents/ top level contains only role-agent folders, shared/, README.md and untracked databot; agents/shared/ contains exactly skillkit, commons, tools and README.md; docs/agents/ holds the former agents/docs content; every moved file is byte-identical to its baseline version after the path substitution or is listed by the checker (so git detects it as a rename on commit)."
  - "The checker reports VIOLATIONS (0), no more broken relative links than at baseline, and every file in its HAND-EDITED OR UNEXPLAINED list is an allowed hand edit or a depth/link fix explained in the handoff."
  - "No live tracked file outside the excluded historical paths mentions agents/skillkit, agents/commons, agents/tools or agents/docs (git grep is empty), and no Python path join uses 'agents' / 'tools|commons|skillkit|docs'."
  - "Test suites keep their baseline results: skillkit 25 OK, studio 53 OK, vla-trainbot OK, evalbot 105 OK, openarm cards + skill_lint tests pass and skill_lint exits 0, commons build_index --check ok, fluxvla_openarm overlay key test passes, studio adapters lists packing and toybench and its packing adapter still finds the example task."
validation_commands:
  - "/home/asus/miniforge3/envs/env_isaaclab/bin/python /home/asus/Gits/IsaacLab-GR00T/docs/agent/var/TASK-004/check_move.py 2f4228f928b146dbfd1884a54c2d425b4fc3c430"
  - "! git grep --untracked -nP '(?<![\\w.-])agents/(skillkit|commons|tools|docs)(?![\\w-])' -- . ':!docs/agent/tasks' ':!docs/agent/DECISIONS.md' ':!docs/agent/PLAN.md' ':!docs/agent/REVIEW.md' ':!docs/agent/VALIDATION.md' ':!docs/agent/STATUS.md' ':!docs/agent/ARCHITECTURE.md' ':!docs/superpowers' ':!openspec' ':!docs/research' ':!engines'"
  - "! git grep --untracked -nP 'agents.\\s*/\\s*.(tools|commons|skillkit|docs).' -- '*.py'"
  - "/home/asus/miniforge3/envs/env_isaaclab/bin/python -m unittest discover -s agents/shared/skillkit/tests"
  - "cd agents/shared/skillkit/studio && /home/asus/miniforge3/envs/env_isaaclab/bin/python -m unittest discover -s tests && /home/asus/miniforge3/envs/env_isaaclab/bin/python -m studio adapters"
  - "/home/asus/miniforge3/envs/env_isaaclab/bin/python agents/shared/skillkit/tools/skillkit.py check agents/shared/skillkit/examples/packing_m2_pouch"
  - "/home/asus/miniforge3/envs/env_isaaclab/bin/python agents/shared/commons/tools/build_index.py --check"
  - "mkdir -p agents/vla-trainbot/var/logs && /home/asus/miniforge3/envs/env_isaaclab/bin/python -m unittest discover -s agents/vla-trainbot/tests"
  - "/home/asus/miniforge3/envs/env_isaaclab/bin/python -m unittest discover -s agents/evalbot/tests"
  - "export OPENARM_GR00T_SCRIPT_ROOT=/home/asus/Gits/IsaacLab-GR00T/engines/sim/IsaacLab/scripts/gr00t_script && cd agents/openarm-agentbot && /home/asus/miniforge3/envs/env_isaaclab/bin/python -m pytest -p no:cacheprovider -q openarm_agent/tests/test_cards.py openarm_agent/tests/test_skill_lint.py && /home/asus/miniforge3/envs/env_isaaclab/bin/python -m tools.skill_lint"
  - "/home/asus/miniforge3/envs/env_isaaclab/bin/python -m pytest -q -p no:cacheprovider engines/vla/fluxvla_openarm/tests/test_workspace_keys.py -k overlay"
  - "cd agents/shared/tools && /home/asus/miniforge3/envs/env_isaaclab/bin/python -c 'import sys, workspace_paths as w; r = w.find_workspace_root(); m = w.load_map(); bad = [k for k in sys.argv[1:] if k not in m or not (r / m[k]).exists()]; print(bad or 0); sys.exit(1 if bad else 0)' skillkit commons common_tools skill_studio shared agent_docs"
expected_artifacts:
  - "diff"
  - "test evidence"
  - "handoff report"
stop_conditions:
  - "out-of-scope change required"
  - "unsafe or destructive operation required"
  - "spec / plan conflict"
  - "unresolved blocker"
  - "a reference cannot be updated without changing agents/agentbot or an engine other than the named test"
```

## Notes (not parsed)
- Re-plan of TASK-003 (abandoned 2026-12-21 with Human approval '批准重開'): TASK-003 required git mv, which the landlock sandbox refuses (index.lock permission denied). Only change: plain mv and git grep --untracked.
- Risk level and approvals obtained: medium (many files, but mechanical; no runtime behaviour change). Human approved in chat on 2026-12-21: 'commit 後開 TASK-003' after the proposed layout (agents/shared/{skillkit,commons,tools}, agents/docs -> docs/agents, bot names unchanged).
- Pre-check (Orchestrator, 2026-12-21): develop has no commits past the merge base and no local/remote branch or other worktree touches the four folders; agents/agentbot has no references; no running process uses them. A simulated mechanical move in a throwaway worktree: 121 files moved, 64 files rewritten by the substitution, checker 0 unexplained, 3 new broken relative links; skillkit tests fail only on test_skillkit ROOT depth; vla-trainbot 334 OK, evalbot 105 OK, studio 53 OK.
- After merge the Orchestrator moves ignored leftovers in the main checkout (agents/tools/data_downloader/cookies.txt, __pycache__) by hand, updates reports, artifacts and memory, and re-registers the studio MCP path.
- Simplified single-agent mode? No.
