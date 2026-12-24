"""Single entry point: python -m openarm_agent <command> [args...]

Run with the agent root (agents/openarm-agentbot) on PYTHONPATH. Simulator commands (run, collect, packing,
bench-grasp, train-rrl, bench-rrl) start Isaac Sim, need the Isaac Python and must be started from
engines/sim/IsaacLab; tools/chain_local.sh does that for deployed Pour-Water runs. `packing` needs Isaac Lab 3.0
(that checkout's .venv/bin/python); the Pour-Water commands need the 2.3.2 snapshot. `python -m openarm_agent <command> --help` shows each command's own options.
"""
import os
import runpy
import sys
from pathlib import Path

TOOLS = Path(__file__).resolve().parents[1] / "tools"
# command -> (kind, target, one-line help)
COMMANDS = {
    "run": ("module", "openarm_agent.runtime.runner", "Pour-Water episodes: skills, VLA segments, execution graph (GUI)"),
    "collect": ("module", "openarm_agent.runtime.runner", "collect Pour-Water training episodes with scripted skills (GUI)"),
    "packing": ("module", "openarm_agent.runtime.task_runner", "Packing episodes like data_collect_agent.py + sidecar (Isaac Lab 3.0, GUI)"),
    "bench-grasp": ("module", "openarm_agent.bench.grasp_bench", "grasp robustness benchmark, SOP step 4 (GUI)"),
    "train-rrl": ("module", "openarm_agent.rl_grasp.train", "train the residual RL grasp (GUI)"),
    "bench-rrl": ("module", "openarm_agent.rl_grasp.bench_residual", "benchmark a residual RL checkpoint (GUI)"),
    "calibrate": ("module", "openarm_agent.diag.m1_3_calib", "offline verifier calibration from recorded runs"),
    "build-registry": ("path", TOOLS / "build_registry.py", "rebuild registry/registry.json"),
    "build-graphs": ("path", TOOLS / "build_graphs.py", "write and check the execution graphs"),
    "build-cards": ("path", TOOLS / "build_cards.py", "build Markdown registry slot cards"),
    "leak-check": ("path", TOOLS / "leak_check.py", "check deployable artifacts for ground-truth references"),
    "build-api-doc": ("path", TOOLS / "build_api_doc.py", "build the API reference"),
    "skill-lint": ("path", TOOLS / "skill_lint.py", "check registry, cards, API, and prompt consistency"),
    "seed-ledger": ("path", TOOLS / "seed_ledger.py", "used / reserved seed ranges and the next free admission block"),
    "propose": ("path", TOOLS / "live_propose.py", "M5: LLM proposes a graph edit (gate + kinematics)"),
    "offline-check": ("path", TOOLS / "offline_check.py", "M5 CPU acceptance check (no simulator)"),
}


def usage() -> str:
    width = max(map(len, COMMANDS))
    rows = "\n".join(f"  {name:<{width}}  {help_}" for name, (_, _, help_) in COMMANDS.items())
    return f"usage: python -m openarm_agent <command> [args...]\n\ncommands:\n{rows}\n"


def main() -> None:
    if len(sys.argv) < 2 or sys.argv[1] in ("-h", "--help"):
        print(usage())
        sys.exit(0 if len(sys.argv) >= 2 else 2)
    name = sys.argv[1]
    if name not in COMMANDS:
        print(f"unknown command: {name}\n\n{usage()}", file=sys.stderr)
        sys.exit(2)
    kind, target, _ = COMMANDS[name]
    if name == "collect" and not os.environ.get("OPENARM_GR00T_SCRIPT_ROOT"):
        # The package initializes its script path before the CLI knows the subcommand.
        import openarm_agent

        snapshot = Path(os.environ.get("OPENARM_SNAPSHOT", Path.home() / "Gits/openarm_agent_snapshot"))
        openarm_agent.GR00T_SCRIPT_ROOT = snapshot / "gr00t_script_a9d39203"
        sys.path.insert(0, str(openarm_agent.GR00T_SCRIPT_ROOT))
    sys.argv = [f"openarm_agent {name}"] + sys.argv[2:]
    if kind == "module":
        runpy.run_module(target, init_globals={"COLLECT": name == "collect"}, run_name="__main__", alter_sys=True)
    else:
        runpy.run_path(str(target), run_name="__main__")


if __name__ == "__main__":
    main()
