"""fh_f1_run treats a zero-exit launch without results.json as an infrastructure failure (one relaunch)."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "hdmi_gates"))

import fh_f1_run  # noqa: E402
import skill_s1b_run  # noqa: E402


def test_silent_exit_is_infrastructure_failure(tmp_path):
    check = fh_f1_run.silent_exit_aware(skill_s1b_run.infrastructure_failures)
    assert check(tmp_path, 0) == ['rc=0 without results.json (silent simulator exit)']


def test_normal_result_is_not_a_failure(tmp_path):
    (tmp_path / 'results.json').write_text(json.dumps([{"program": "vision_entry", "outcome": "seated"}]))
    check = fh_f1_run.silent_exit_aware(skill_s1b_run.infrastructure_failures)
    assert check(tmp_path, 0) == []


def test_existing_failures_are_kept(tmp_path):
    check = fh_f1_run.silent_exit_aware(skill_s1b_run.infrastructure_failures)
    assert check(tmp_path, 143)[0] == 'SIGTERM rc=143'


def test_reproduces_the_silent_exit_in_r8e(tmp_path):
    """o0.5_d270_t0 in fh_f2_r8e_batch: rc 0, 79 s, no results.json -> was selected as final; now retried."""
    assert skill_s1b_run.infrastructure_failures(tmp_path, 0) == []  # old behaviour: not a failure
    assert fh_f1_run.silent_exit_aware(skill_s1b_run.infrastructure_failures)(tmp_path, 0)


def test_agent_replay_uses_off_route_and_preserves_other_args():
    common = ["--fh-program", "vision_entry", "--wrist-cam-pitch-deg", "9"]
    record = "--fh-slide-record-motion"
    legacy = [*common, record, "--fh-agent", "off"]
    assert fh_f1_run.replay_args(legacy) is legacy
    for mode in ("l0", "escalate", "full"):
        active = [*common, record, "--fh-agent", mode, "--fh-agent-dir=driver",
                  "--fh-agent-timeout-s", "90"]
        assert fh_f1_run.replay_args(active) == common
    assert fh_f1_run.replay_args([*common, "--fh-agent=l0", record]) == common
