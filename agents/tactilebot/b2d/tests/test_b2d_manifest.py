import json
from pathlib import Path

import b2d_manifest as M


def fake_run(argv):
    joined = " ".join(argv)
    if "rev-parse HEAD" in joined:
        return "fd90dcc625b66c2e535a8b25bcf75bc81c7b080d"
    if "--abbrev-ref" in joined:
        return "main"
    if "status --porcelain" in joined:
        return ""
    if "nvidia-smi" in joined:
        return "NVIDIA GeForce RTX 4090, 24564 MiB, 580.178.04"
    if "conda" in joined:
        return json.dumps({"python": "3.11.9", "isaacsim": "5.1.0.0", "isaaclab": "0.54.3",
                           "torch": "2.7.0+cu128", "cuda": "12.8", "numpy": "1.26.4"})
    raise RuntimeError("unexpected " + joined)


def test_collect_fills_all_fields():
    m = M.collect(fake_run, Path("/x/Bench2Dex"), "env_b2d")
    assert m["bench2dex_commit"].startswith("fd90dcc")
    assert m["bench2dex_branch"] == "main" and m["bench2dex_dirty"] is False
    assert m["torch"] == "2.7.0+cu128" and m["isaacsim"] == "5.1.0.0"
    assert "RTX 4090" in m["gpu"]


def test_dirty_tree_is_reported():
    def run(argv):
        if "status --porcelain" in " ".join(argv):
            return " M policy/GR00T_n15_Tactile_Cross/deploy_policy.yml"
        return fake_run(argv)
    assert M.collect(run, Path("/x"), "env_b2d")["bench2dex_dirty"] is True


def test_one_failing_command_does_not_abort_the_rest():
    def run(argv):
        if "nvidia-smi" in " ".join(argv):
            raise RuntimeError("no driver")
        return fake_run(argv)
    m = M.collect(run, Path("/x"), "env_b2d")
    assert m["gpu"].startswith("unavailable:") and m["torch"] == "2.7.0+cu128"


def test_conda_env_failure_marks_all_python_fields_unavailable():
    def run(argv):
        if "conda" in " ".join(argv):
            raise RuntimeError("env missing")
        return fake_run(argv)
    m = M.collect(run, Path("/x"), "env_b2d")
    assert all(m[k].startswith("unavailable:") for k in
               ("python", "isaacsim", "isaaclab", "torch", "cuda", "numpy"))


def test_cli_help_runs_from_harness_dir():
    import subprocess
    import sys
    script = Path(M.__file__).resolve()
    proc = subprocess.run([sys.executable, str(script), "--help"], cwd=script.parent,
                          capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
    assert "--conda-env" in proc.stdout


def test_dirty_is_none_when_git_status_unavailable():
    def run(argv):
        if "status --porcelain" in " ".join(argv):
            raise RuntimeError("git missing")
        return fake_run(argv)
    assert M.collect(run, Path("/x"), "env_b2d")["bench2dex_dirty"] is None
