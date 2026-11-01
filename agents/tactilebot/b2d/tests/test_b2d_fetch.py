import json
import subprocess
import sys
from pathlib import Path

import pytest

import b2d_fetch as F

LISTING = [
    "dataset/06_fruit_bowl_loading/origin-generalization/episode_000000.hdf5",
    "dataset/06_fruit_bowl_loading/replay-generalization/episode_000000.hdf5",
    "dataset/07_other/origin-generalization/episode_000000.hdf5",
    "dataset/06_fruit_bowl_loading/README.md",
]


def test_select_files_keeps_order_and_only_matching():
    got = F.select_files(LISTING, F.task_patterns("06_fruit_bowl_loading"))
    assert got == LISTING[:2]


def test_ckpt_patterns():
    assert F.ckpt_patterns("06", "multi_ur5_rh56dfx_with_flange") == [
        "06/multi_ur5_rh56dfx_with_flange/gr00t_n15/*"]


def make_model(d, with_weights=True, config=True):
    d.mkdir(parents=True, exist_ok=True)
    if config:
        (d / "config.json").write_text(json.dumps({"model_type": "gr00t_n1_5"}))
    if with_weights:
        (d / "model-00001-of-00002.safetensors").write_bytes(b"x")
    return d


def test_verify_base_model_rejects_wavehand_path(tmp_path):
    """Review focus 1: the setup_env.sh default model must never be used as the formal base."""
    d = make_model(tmp_path / "nv-community" / "GR00T-N1.5-3B-WaveHand")
    with pytest.raises(ValueError, match="(?i)wavehand"):
        F.verify_base_model(d)


def test_verify_base_model_requires_config_and_weights(tmp_path):
    with pytest.raises(ValueError):
        F.verify_base_model(make_model(tmp_path / "a", config=False))
    with pytest.raises(ValueError):
        F.verify_base_model(make_model(tmp_path / "b", with_weights=False))


def test_verify_base_model_reports_author_snapshot(tmp_path):
    same = make_base_dir(tmp_path / "models--nvidia--GR00T-N1.5-3B" / "snapshots" / F.AUTHOR_SNAPSHOT)
    info = F.verify_base_model(same)
    assert info["snapshot"] == F.AUTHOR_SNAPSHOT and info["matches_author_snapshot"] is True
    other = make_base_dir(tmp_path / "models--nvidia--GR00T-N1.5-3B" / "snapshots" / "abc123")
    assert F.verify_base_model(other)["matches_author_snapshot"] is False
    plain = make_base_dir(tmp_path / "plain")
    assert F.verify_base_model(plain)["matches_author_snapshot"] is None


def test_validate_safetensors_dir_flags_truncated_file(tmp_path):
    st = pytest.importorskip("safetensors.numpy")
    import numpy as np
    good = tmp_path / "good.safetensors"
    st.save_file({"a": np.zeros((4, 4), dtype=np.float32), "b": np.ones(3, dtype=np.float32)}, str(good))
    bad = tmp_path / "bad.safetensors"
    bad.write_bytes(good.read_bytes()[:40])
    bad_list = F.validate_safetensors_dir(tmp_path)
    assert [p.name for p, _ in bad_list] == ["bad.safetensors"]


def test_cli_help_runs_standalone_without_downloading(tmp_path):
    """Controller ruling: the script must run directly from its own folder, not only under pytest."""
    script = Path(F.__file__).resolve()
    res = subprocess.run([sys.executable, str(script), "--help"], cwd=tmp_path,
                         capture_output=True, text=True, timeout=120)
    assert res.returncode == 0, res.stderr
    assert "--what" in res.stdout


def test_reject_wavehand_checks_path_name_only(tmp_path):
    with pytest.raises(ValueError, match="(?i)wavehand"):
        F.reject_wavehand(tmp_path / "WaveHand-ckpt")
    F.reject_wavehand(Path("/models/GR00T-N1.5-3B"))  # no raise


def test_verify_base_model_reads_b2d_revision_file(tmp_path):
    d = make_base_dir(tmp_path / "base")
    (d / ".b2d_revision").write_text(F.AUTHOR_SNAPSHOT + "\n")
    info = F.verify_base_model(d)
    assert info["snapshot"] == F.AUTHOR_SNAPSHOT and info["matches_author_snapshot"] is True
    (d / ".b2d_revision").write_text("abc123\n")
    info = F.verify_base_model(d)
    assert info["snapshot"] == "abc123" and info["matches_author_snapshot"] is False


def test_missing_files_reports_absent_paths_and_directories(tmp_path):
    (tmp_path / "a.json").write_text("x")
    (tmp_path / "sub").mkdir()
    assert F.missing_files(tmp_path, ["a.json", "b.json", "sub"]) == ["b.json", "sub"]


def make_base_dir(d, shards=("model-00001-of-00002.safetensors", "model-00002-of-00002.safetensors")):
    d.mkdir(parents=True, exist_ok=True)
    (d / "config.json").write_text("{}")
    (d / "experiment_cfg").mkdir(exist_ok=True)
    (d / "experiment_cfg" / "metadata.json").write_text("{}")
    weight_map = {f"k{i}": s for i, s in enumerate(shards)}
    (d / "model.safetensors.index.json").write_text(json.dumps({"weight_map": weight_map}))
    for s in shards:
        (d / s).write_bytes(b"x")
    return d


def test_require_base_files_complete_and_missing_shard(tmp_path):
    d = make_base_dir(tmp_path / "base")
    assert F.require_base_files(d) == []
    (d / "model-00002-of-00002.safetensors").unlink()
    assert F.require_base_files(d) == ["model-00002-of-00002.safetensors"]


def test_require_base_files_reports_missing_index_and_metadata(tmp_path):
    d = make_base_dir(tmp_path / "base")
    (d / "model.safetensors.index.json").unlink()
    (d / "experiment_cfg" / "metadata.json").unlink()
    missing = F.require_base_files(d)
    assert "model.safetensors.index.json" in missing and "experiment_cfg/metadata.json" in missing


def test_count_safetensors(tmp_path):
    make_model(tmp_path / "ckpt")
    assert F.count_safetensors(tmp_path / "ckpt") == 1
    (tmp_path / "empty").mkdir()
    assert F.count_safetensors(tmp_path / "empty") == 0


def test_post_checks_ckpt_zero_safetensors_is_a_problem(tmp_path):
    g = tmp_path / "06" / "emb" / "gr00t_n15"
    g.mkdir(parents=True)
    (g / "config.json").write_text("{}")
    problems = F.post_checks("ckpt", tmp_path, "06_x", ["06/emb/gr00t_n15/config.json"])
    assert any("safetensors" in p for p in problems)


def test_post_checks_reports_missing_wanted_file(tmp_path):
    problems = F.post_checks("assets", tmp_path, "06_x", ["sub/x.json"])
    assert any("sub/x.json" in p for p in problems)


def test_post_checks_clean_ckpt_has_no_problems(tmp_path):
    st = pytest.importorskip("safetensors.numpy")
    import numpy as np
    g = tmp_path / "06" / "emb" / "gr00t_n15"
    g.mkdir(parents=True)
    st.save_file({"a": np.zeros((2, 2), dtype=np.float32)}, str(g / "model.safetensors"))
    assert F.post_checks("ckpt", tmp_path, "06_x", ["06/emb/gr00t_n15/model.safetensors"]) == []


def test_post_checks_teleop_continues_after_missing_origin(tmp_path):
    task = "06_fruit_bowl_loading"
    replay = tmp_path / "dataset" / task / "replay-generalization"
    replay.mkdir(parents=True)
    (replay / "episode_000000.hdf5").write_bytes(b"not hdf5")
    wanted = [f"dataset/{task}/replay-generalization/episode_000000.hdf5"]
    problems = F.post_checks("teleop", tmp_path, task, wanted)
    assert any("origin-generalization" in p for p in problems)
    assert any("episode_000000.hdf5" in p for p in problems)


def test_post_checks_base_revision_mismatch_is_a_problem(tmp_path):
    d = make_base_dir(tmp_path / "base")
    (d / ".b2d_revision").write_text("abc123\n")
    problems = F.post_checks("base", d, "06_x", [])
    assert any("revision" in p for p in problems)


def test_cli_refuses_wavehand_dest_before_any_download(tmp_path):
    script = Path(F.__file__).resolve()
    dest = tmp_path / "WaveHand-model"
    res = subprocess.run([sys.executable, str(script), "--what", "base", "--dest", str(dest)],
                         cwd=tmp_path, capture_output=True, text=True, timeout=120)
    assert res.returncode != 0 and "wavehand" in res.stderr.lower()
    assert not dest.exists()


def test_require_base_files_truncated_index_is_a_problem_not_a_crash(tmp_path):
    d = make_base_dir(tmp_path / "base")
    (d / "model.safetensors.index.json").write_text('{"weight_map": {"k0": "model-0000')
    missing = F.require_base_files(d)
    assert any(m.startswith("model.safetensors.index.json is not valid") for m in missing)


def test_require_base_files_index_without_weight_map_is_a_problem(tmp_path):
    d = make_base_dir(tmp_path / "base")
    (d / "model.safetensors.index.json").write_text(json.dumps({"metadata": {}}))
    missing = F.require_base_files(d)
    assert any(m.startswith("model.safetensors.index.json is not valid") for m in missing)


def test_post_checks_ignores_stray_safetensors_outside_wanted(tmp_path):
    g = tmp_path / "06" / "emb" / "gr00t_n15"
    g.mkdir(parents=True)
    (tmp_path / "old_run").mkdir()
    (tmp_path / "old_run" / "stray.safetensors").write_bytes(b"not a tensor file")
    st = pytest.importorskip("safetensors.numpy")
    import numpy as np
    st.save_file({"a": np.zeros((2, 2), dtype=np.float32)}, str(g / "model.safetensors"))
    assert F.post_checks("ckpt", tmp_path, "06_x", ["06/emb/gr00t_n15/model.safetensors"]) == []


def test_zero_wanted_safetensors_is_failure_even_if_stray_exists(tmp_path):
    (tmp_path / "old_run").mkdir()
    make_model(tmp_path / "old_run")  # a valid stray safetensors not in wanted
    problems = F.post_checks("ckpt", tmp_path, "06_x", ["06/emb/gr00t_n15/config.json"])
    assert any("no *.safetensors" in p for p in problems)


def test_count_and_validate_respect_only(tmp_path):
    make_model(tmp_path / "stray")
    assert F.count_safetensors(tmp_path) == 1
    assert F.count_safetensors(tmp_path, only=[]) == 0
    assert F.count_safetensors(tmp_path, only=[Path("stray/model-00001-of-00002.safetensors")]) == 1
    assert F.validate_safetensors_dir(tmp_path, only=[]) == []


def _fake_hf_api(monkeypatch, seen):
    import huggingface_hub

    class FakeApi:
        def list_repo_files(self, repo, repo_type=None, revision=None):
            seen.update(repo=repo, revision=revision)
            return []  # nothing listed -> main exits before any download

    monkeypatch.setattr(huggingface_hub, "HfApi", FakeApi)


def test_main_lists_base_at_pinned_revision(tmp_path, monkeypatch):
    seen = {}
    _fake_hf_api(monkeypatch, seen)
    monkeypatch.setattr(sys, "argv", ["b2d_fetch.py", "--what", "base", "--dest", str(tmp_path),
                                      "--min-free-gb", "0"])
    with pytest.raises(SystemExit):
        F.main()
    assert seen == {"repo": "nvidia/GR00T-N1.5-3B", "revision": F.AUTHOR_SNAPSHOT}


def test_main_lists_assets_unpinned(tmp_path, monkeypatch):
    seen = {}
    _fake_hf_api(monkeypatch, seen)
    monkeypatch.setattr(sys, "argv", ["b2d_fetch.py", "--what", "assets", "--dest", str(tmp_path),
                                      "--min-free-gb", "0"])
    with pytest.raises(SystemExit):
        F.main()
    assert seen["revision"] is None


def test_verify_base_model_requires_complete_base_files(tmp_path):
    d = make_base_dir(tmp_path / "base")
    (d / "model-00002-of-00002.safetensors").unlink()
    with pytest.raises(ValueError, match="model-00002-of-00002.safetensors"):
        F.verify_base_model(d)
    (d / "experiment_cfg" / "metadata.json").unlink()
    with pytest.raises(ValueError, match="experiment_cfg/metadata.json"):
        F.verify_base_model(d)


def test_finalize_writes_marker_and_source_only_after_checks_pass(tmp_path):
    d = make_base_dir(tmp_path / "base")
    (d / "model-00002-of-00002.safetensors").write_bytes(b"corrupt")  # passes presence, fails safetensors
    src = F.source_record("nvidia/GR00T-N1.5-3B", "model", "abc", ["*.json"], 3,
                          now="2026-10-18T00:00:00+00:00")
    problems = F.finalize_download("base", d, "06_x", [], src, revision=F.AUTHOR_SNAPSHOT)
    assert problems
    assert not (d / ".b2d_revision").exists() and not (d / ".b2d_source.json").exists()


def test_finalize_good_base_writes_marker_and_source(tmp_path):
    st = pytest.importorskip("safetensors.numpy")
    import numpy as np
    shards = ("model-00001-of-00002.safetensors", "model-00002-of-00002.safetensors")
    d = make_base_dir(tmp_path / "base")
    for sh in shards:
        st.save_file({"a": np.zeros((2, 2), dtype=np.float32)}, str(d / sh))
    wanted = ["config.json", *shards]
    src = F.source_record("nvidia/GR00T-N1.5-3B", "model", "abc", ["*.json"], len(wanted),
                          now="2026-10-18T00:00:00+00:00")
    assert F.finalize_download("base", d, "06_x", wanted, src, revision=F.AUTHOR_SNAPSHOT) == []
    assert (d / ".b2d_revision").read_text().strip() == F.AUTHOR_SNAPSHOT
    assert json.loads((d / ".b2d_source.json").read_text())["sha"] == "abc"


def test_finalize_assets_writes_source_not_revision(tmp_path):
    (tmp_path / "x.json").write_text("{}")
    src = F.source_record("Bench2Dex/Assets", "dataset", "unknown", ["*"], 1, now="t")
    assert F.finalize_download("assets", tmp_path, "06_x", ["x.json"], src) == []
    assert (tmp_path / ".b2d_source.json").is_file() and not (tmp_path / ".b2d_revision").exists()


def test_source_record_fields():
    rec = F.source_record("a/b", "dataset", "sha1", ["*"], 7)
    assert rec["repo"] == "a/b" and rec["kind"] == "dataset" and rec["sha"] == "sha1"
    assert rec["patterns"] == ["*"] and rec["n_files"] == 7
    from datetime import datetime
    datetime.fromisoformat(rec["timestamp"])


def test_retry_wrapper_does_not_retry_permanent_errors(monkeypatch):
    class Gone(Exception):
        pass
    monkeypatch.setattr(F, "_permanent_errors", lambda: (Gone,))
    calls = []

    def fetch(_):
        calls.append(1)
        raise Gone("404")
    with pytest.raises(Gone):
        F.retry_download(fetch, "repo", attempts=5, wait=0)
    assert len(calls) == 1


def test_retry_wrapper_still_retries_transient_errors(monkeypatch):
    monkeypatch.setattr(F, "_permanent_errors", lambda: ())
    calls = []

    def fetch(_):
        calls.append(1)
        if len(calls) < 3:
            raise OSError("stall")
        return "ok"
    assert F.retry_download(fetch, "repo", attempts=5, wait=0) == "ok"
    assert len(calls) == 3


def test_permanent_errors_are_the_hf_classes():
    from huggingface_hub.errors import GatedRepoError, RepositoryNotFoundError, RevisionNotFoundError
    assert {GatedRepoError, RepositoryNotFoundError, RevisionNotFoundError} <= set(F._permanent_errors())


class _Resp:
    def __init__(self, code):
        self.status_code = code


class _HttpErr(Exception):
    def __init__(self, code):
        super().__init__(f"HTTP {code}")
        self.response = _Resp(code)


def test_retry_wrapper_sleeps_on_429_then_succeeds(monkeypatch):
    monkeypatch.setattr(F, "_permanent_errors", lambda: ())
    calls, slept = [], []

    def fetch(_):
        calls.append(1)
        if len(calls) < 3:
            raise _HttpErr(429)
        return "ok"
    assert F.retry_download(fetch, "repo", attempts=5, wait=0, rate_limit_wait=330,
                            sleep=slept.append) == "ok"
    assert slept == [330, 330] and len(calls) == 3


def test_retry_wrapper_does_not_rate_sleep_for_other_errors(monkeypatch):
    monkeypatch.setattr(F, "_permanent_errors", lambda: ())
    slept, n = [], []

    def fetch(_):
        n.append(1)
        if len(n) < 2:
            raise _HttpErr(500)
        return "ok"
    assert F.retry_download(fetch, "repo", attempts=3, wait=0, sleep=slept.append) == "ok"
    assert slept == []


def test_retry_default_attempts_at_least_12():
    import inspect
    assert inspect.signature(F.retry_download).parameters["attempts"].default >= 12


def test_workers_option_default_and_override():
    p = F.build_parser()
    base = ["--what", "assets", "--dest", "/x"]
    assert p.parse_args(base).workers == 8
    assert p.parse_args(base + ["--workers", "2"]).workers == 2


def test_main_passes_workers_to_snapshot_download(tmp_path, monkeypatch):
    import huggingface_hub
    seen = {}

    class FakeApi:
        def list_repo_files(self, repo, repo_type=None, revision=None):
            return ["a.json"]

    def fake_snapshot(repo, **kw):
        seen.update(kw)
    monkeypatch.setattr(huggingface_hub, "HfApi", FakeApi)
    monkeypatch.setattr(huggingface_hub, "snapshot_download", fake_snapshot)
    monkeypatch.setattr(sys, "argv", ["b2d_fetch.py", "--what", "assets", "--dest", str(tmp_path),
                                      "--min-free-gb", "0", "--workers", "3"])
    with pytest.raises(SystemExit):
        F.main()
    assert seen["max_workers"] == 3


def _craft_st(path, entries, data_len=None, extra=b"", header_len=None):
    """Hand-built safetensors: entries = {name: (dtype, shape, (start, end))}."""
    import struct
    hdr = json.dumps({k: {"dtype": d, "shape": s, "data_offsets": list(o)}
                      for k, (d, s, o) in entries.items()}).encode()
    n = max((o[1] for _, _, o in entries.values()), default=0) if data_len is None else data_len
    path.write_bytes(struct.pack("<Q", len(hdr) if header_len is None else header_len) + hdr + b"\0" * n + extra)
    return path


def test_validate_safetensors_accepts_bfloat16_header_only(tmp_path):
    _craft_st(tmp_path / "bf.safetensors", {"a": ("BF16", [2, 4], (0, 16)), "b": ("BF16", [8], (16, 32))})
    assert F.validate_safetensors_dir(tmp_path) == []


def test_validate_safetensors_accepts_numpy_float32_file(tmp_path):
    st = pytest.importorskip("safetensors.numpy")
    import numpy as np
    st.save_file({"a": np.zeros((4, 4), dtype=np.float32), "b": np.ones(3, dtype=np.float32)},
                 str(tmp_path / "f.safetensors"))
    assert F.validate_safetensors_dir(tmp_path) == []


def test_validate_safetensors_flags_truncation_and_trailing_bytes(tmp_path):
    good = _craft_st(tmp_path / "good.safetensors", {"a": ("BF16", [16], (0, 32))})
    (tmp_path / "trunc.safetensors").write_bytes(good.read_bytes()[:-5])
    _craft_st(tmp_path / "extra.safetensors", {"a": ("BF16", [16], (0, 32))}, extra=b"junk")
    bad = {p.name for p, _ in F.validate_safetensors_dir(tmp_path)}
    assert bad == {"trunc.safetensors", "extra.safetensors"}


def test_validate_safetensors_flags_overlap_and_garbage_header_len(tmp_path):
    _craft_st(tmp_path / "overlap.safetensors", {"a": ("BF16", [16], (0, 32)), "b": ("BF16", [8], (16, 32))})
    _craft_st(tmp_path / "garbage.safetensors", {"a": ("BF16", [16], (0, 32))}, header_len=10**12)
    _craft_st(tmp_path / "negative.safetensors", {"a": ("BF16", [16], (8, 4))}, data_len=8)
    _craft_st(tmp_path / "nofield.safetensors", {})
    bad = {p.name for p, _ in F.validate_safetensors_dir(tmp_path)}
    assert bad == {"overlap.safetensors", "garbage.safetensors", "negative.safetensors", "nofield.safetensors"}
