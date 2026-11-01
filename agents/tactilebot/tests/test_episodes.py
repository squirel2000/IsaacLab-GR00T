import pytest
import episodes as E

OK = "[2026-03-22 10:02:14] [4  ] Seed 1000003 success after 240.99 s."
FAIL = "[2026-03-22 09:51:47] [1  ] Seed 1000000 failed after 301.63 s."
ERR = "[2026-03-22 09:51:47] [2  ] Seed 1000004 occurred exception: boom"


def test_parse_lines():
    assert E.parse_line(OK) == E.Episode(1000003, "success", 240.99)
    assert E.parse_line(FAIL) == E.Episode(1000000, "failed", 301.63)
    assert E.parse_line(ERR) == E.Episode(1000004, "error", None)
    assert E.parse_line("Total 1/4(25.00%) success.") is None


def test_store_counts_exclude_errors(tmp_path):
    s = E.EpisodeStore(tmp_path / "episodes.jsonl")
    for line in (OK, FAIL, ERR):
        s.append(E.parse_line(line))
    assert s.counts() == (1, 2, 1)


def test_resume_skips_completed_and_continues_from_next_seed(tmp_path):
    s = E.EpisodeStore(tmp_path / "episodes.jsonl")
    assert E.next_seed(s, 1000000) == 1000000
    s.append(E.Episode(1000000, "failed", 1.0))
    s.append(E.Episode(1000001, "error", None))
    s.append(E.Episode(1000000, "failed", 1.0))   # duplicate line from a re-run
    s2 = E.EpisodeStore(tmp_path / "episodes.jsonl")  # reload from disk
    assert len(s2.load()) == 2
    assert s2.counts() == (0, 1, 1)
    assert E.next_seed(s2, 1000000) == 1000002


def test_error_budget_stops_run(tmp_path):
    s = E.EpisodeStore(tmp_path / "e.jsonl")
    for i in range(6):
        s.append(E.Episode(i, "error", None))
    assert E.error_budget_exceeded(s, target=100) is True
    assert E.error_budget_exceeded(s, target=200) is False


def test_eval_requires_checkpoint(tmp_path):
    p = E.ckpt_path(tmp_path, "insert_hole", "clean51", 50, "tb_vision_only_head")
    assert p == tmp_path / "policy/ACT/act_ckpt/act-insert_hole/clean51-50/tb_vision_only_head/policy_last.ckpt"
    with pytest.raises(FileNotFoundError):
        E.require_ckpt(p)


def test_require_ckpt_needs_dataset_stats(tmp_path):
    p = E.ckpt_path(tmp_path, "insert_hole", "clean51", 50, "tb")
    p.parent.mkdir(parents=True)
    p.write_bytes(b"x")
    with pytest.raises(FileNotFoundError, match="dataset_stats"):
        E.require_ckpt(p)
    (p.parent / "dataset_stats.pkl").write_bytes(b"y")
    E.require_ckpt(p)
