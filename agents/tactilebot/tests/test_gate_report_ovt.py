import pytest
import gate_report_ovt as R
from stats import Rate

T = "ovt_weight_classify"


def rates(v, t, u):
    return {(T, "vision_only", "C0"): Rate(v, 100), (T, "tactile", "C0"): Rate(t, 100),
            (T, "univtac", "C0"): Rate(u, 100)}


def test_report_has_table_and_decision():
    md = R.build_report(rates(50, 80, 55), "ovt_weight", [T], "2026-10-20",
                        {T: {"heavy": 48, "light": 52}})
    assert "| vision_only |" in md and "50/100" in md and "95% CI" in md
    assert "necessary" in md
    assert "heavy: 48" in md


def test_report_flags_invalid_and_does_not_claim_necessary():
    md = R.build_report(rates(80, 100, 100), "ovt_weight", [T], "2026-10-20")
    assert "**invalid**" in md and "necessary" not in md


def test_non_weight_task_gets_numbers_only():
    t = "ovt_hardness_classify"
    r = {(t, "vision_only", "C0"): Rate(70, 100), (t, "tactile", "C0"): Rate(99, 100)}
    md = R.build_report(r, "ovt_hardness", [t], "2026-10-20")
    assert "僅報告數字" in md and "necessary" not in md and "### 判定" not in md


def test_incomplete_combo_is_marked_missing():
    md = R.build_report({(T, "vision_only", "C0"): Rate(50, 100)}, "ovt_weight", [T], "2026-10-20")
    assert "尚無結果" in md and "uncertain" in md


def test_missing_class_in_counts_warns_naming_it():
    md = R.build_report(rates(50, 80, 55), "ovt_weight", [T], "2026-10-20", {T: {"heavy": 100}})
    assert "警告" in md and "light" in md


def test_incomplete_tactile_does_not_feed_gate():
    r = {(T, "vision_only", "C0"): Rate(50, 100), (T, "tactile", "C0"): Rate(40, 40),
         (T, "univtac", "C0"): Rate(95, 100)}
    md = R.build_report(r, "ovt_weight", [T], "2026-10-20", target=100)
    assert "未完成 40/100" in md and "**uncertain**" in md and "tactile 未完成" in md
    assert "**necessary**" not in md


def test_complete_rows_unchanged():
    md = R.build_report(rates(50, 80, 55), "ovt_weight", [T], "2026-10-20", target=100)
    assert "未完成 " not in md and "**necessary**" in md


def test_vision_missing_is_uncertain():
    r = {(T, "tactile", "C0"): Rate(80, 100), (T, "univtac", "C0"): Rate(80, 100)}
    assert "**uncertain**" in R.build_report(r, "ovt_weight", [T], "2026-10-20")


def test_non_ovt_task_excluded_and_missing_metadata_noted():
    md = R.build_report(rates(50, 80, 55), "x", [T, "other_task"], "d", {T: {}})
    assert "other_task" not in md and "無 metadata" in md


def test_write_report_refuses_overwrite_and_creates_parent(tmp_path):
    out = tmp_path / "a" / "b" / "r.md"
    assert R.write_report(out, "x", False).read_text() == "x"
    with pytest.raises(SystemExit) as e:
        R.write_report(out, "y", False)
    assert "--force" in str(e.value)
    R.write_report(out, "y", True)
    assert out.read_text() == "y"


def test_duplicate_keys_across_exps_rejected(monkeypatch):
    monkeypatch.setattr(R.summarize, "load_target", lambda e: 100)
    k = (T, "vision_only", "C0")
    with pytest.raises(SystemExit):
        R.merge_rates({"a": {k: Rate(1, 2)}, "b": {k: Rate(1, 2)}})
    rates_, tgt = R.merge_rates({"a": {k: Rate(1, 2)}})
    assert tgt == {T: 100}


def _ep(path, seed, status="success"):
    from episodes import Episode, EpisodeStore
    EpisodeStore(path).append(Episode(seed, status, 1.0))


def test_generate_end_to_end(tmp_path, monkeypatch):
    import re
    monkeypatch.setattr(R.summarize, "load_target", lambda e: 4)
    tb, repo, u = tmp_path / "tb", tmp_path / "repo", tmp_path / "u"
    for v, succ in (("vision_only", 2), ("tactile", 4), ("univtac", 4)):
        for s in range(4):
            _ep(tb / "var/results/ovt_weight" / T / v / "C0" / "episodes.jsonl", s,
                "success" if s < succ else "failed")
    demo = u / "data" / T / "demo"
    (demo / "hdf5").mkdir(parents=True)
    (demo / "metadata.json").write_text(
        '{"0": {"weight_label": "heavy"}, "1": {"weight_label": "light"}}')
    for k in ("0", "1"):
        (demo / "hdf5" / f"{k}.hdf5").write_text("")
    out = R.generate(["ovt_weight"], False, tb, repo, u)
    assert out.parent == repo / "var/reports" and re.fullmatch(r"ovt_property_gate_ovt_weight_\d{8}\.md", out.name)
    md = out.read_text()
    assert "| vision_only |" in md and "### 判定" in md and "目標 4" in md and "heavy: 1" in md
    with pytest.raises(SystemExit) as e:
        R.generate(["ovt_weight"], False, tb, repo, u)
    assert "--force" in str(e.value)
    out.write_text("stale")
    assert R.generate(["ovt_weight"], True, tb, repo, u) == out
    assert out.read_text() != "stale"


def test_different_exps_same_day_do_not_collide(tmp_path, monkeypatch):
    monkeypatch.setattr(R.summarize, "load_target", lambda e: 1)
    tb, repo, u = tmp_path / "tb", tmp_path / "repo", tmp_path / "u"
    t2 = "ovt_hardness_classify"
    _ep(tb / "var/results/ovt_weight" / T / "vision_only" / "C0" / "episodes.jsonl", 0)
    _ep(tb / "var/results/ovt_hardness" / t2 / "vision_only" / "C0" / "episodes.jsonl", 0)
    a = R.generate(["ovt_weight"], False, tb, repo, u)
    b = R.generate(["ovt_hardness"], False, tb, repo, u)
    assert a != b and a.is_file() and b.is_file()


def test_header_states_vision_only_has_qpos():
    md = R.build_report(rates(50, 80, 55), "x", [T], "d")
    assert "qpos" in md and "本體感覺" in md


def _eval_meta(u, exp, task, variant, meta, stamp="2026-10-20_10:00:00"):
    import json
    d = u / "eval_result" / "TactileBot" / task / f"{exp}_{task}_{variant}_C0" / stamp
    d.mkdir(parents=True)
    (d / "metadata.json").write_text(json.dumps(meta))


def test_per_label_rates_from_eval_metadata(tmp_path):
    tb, u = tmp_path / "tb", tmp_path / "u"
    ep = tb / "var/results/e" / T / "tactile" / "C0" / "episodes.jsonl"
    for s, st in ((1, "success"), (2, "failed"), (3, "success"), (4, "error")):
        _ep(ep, s, st)
    _eval_meta(u, "e", T, "tactile", {str(s): {"weight_label": lab, "result": "x"}
                                      for s, lab in ((1, "heavy"), (2, "heavy"), (3, "light"), (4, "light"))})
    got = R.label_success(ep, u, "e", T, "tactile", "weight_label")
    assert got == {"heavy": (1, 2), "light": (1, 1)}   # the error episode is excluded
    assert R.label_success(ep, u, "e", T, "univtac", "weight_label") is None


def test_report_prints_per_label_and_missing():
    lr = {(T, "tactile"): {"heavy": (1, 2), "light": (1, 1)}}
    md = R.build_report(rates(50, 80, 55), "x", [T], "d", label_rates=lr)
    assert "依標籤分開的成功率" in md and "| tactile | heavy | 1/2 |" in md and "無逐標籤資料" in md


def test_generate_uses_task_config_from_cfg(tmp_path, monkeypatch):
    monkeypatch.setattr(R.summarize, "load_target", lambda e: 1)
    monkeypatch.setattr(R, "load_task_config", lambda e: "demo_x")
    tb, repo, u = tmp_path / "tb", tmp_path / "repo", tmp_path / "u"
    _ep(tb / "var/results/e" / T / "vision_only" / "C0" / "episodes.jsonl", 0)
    demo = u / "data" / T / "demo_x"
    (demo / "hdf5").mkdir(parents=True)
    (demo / "metadata.json").write_text('{"0": {"weight_label": "heavy"}}')
    (demo / "hdf5" / "0.hdf5").write_text("")
    assert "heavy: 1" in R.generate(["e"], False, tb, repo, u).read_text()


TR = "ovt_roughness_classify"


def _rr(v, t, u):
    return {(TR, "vision_only", "C0"): Rate(v, 100), (TR, "tactile", "C0"): Rate(t, 100),
            (TR, "univtac", "C0"): Rate(u, 100)}


def test_roughness_gets_decision():
    md = R.build_report(_rr(50, 80, 55), "ovt_roughness", [TR], "d")
    assert "### 判定" in md and "**necessary**" in md
    assert "**invalid**" in R.build_report(_rr(80, 100, 100), "ovt_roughness", [TR], "d")


def test_decision_tasks_constant_and_hardness_numbers_only():
    assert R.DECISION_TASKS == ("ovt_weight_classify", "ovt_roughness_classify")
    th = "ovt_hardness_classify"
    md = R.build_report({(th, "vision_only", "C0"): Rate(70, 100)}, "h", [th], "d")
    assert "### 判定" not in md


def test_roughness_label_key_and_classes(tmp_path):
    assert R._label_field(TR) == "roughness_label"
    tb, u = tmp_path / "tb", tmp_path / "u"
    ep = tb / "var/results/e" / TR / "tactile" / "C0" / "episodes.jsonl"
    _ep(ep, 1, "success"); _ep(ep, 2, "failed")
    _eval_meta(u, "e", TR, "tactile", {"1": {"roughness_label": "smooth"}, "2": {"roughness_label": "rough"}})
    assert R.label_success(ep, u, "e", TR, "tactile", "roughness_label") == {"smooth": (1, 1), "rough": (0, 1)}
