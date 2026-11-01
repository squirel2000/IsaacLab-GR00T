import episodes as E
import stats as S
import summarize as M


def test_collect_and_render(tmp_path):
    d = tmp_path / "a1b/insert_hole/univtac/C0"
    s = E.EpisodeStore(d / "episodes.jsonl")
    s.append(E.Episode(1, "success", 1.0))
    s.append(E.Episode(2, "failed", 1.0))
    s.append(E.Episode(3, "error", None))
    na = tmp_path / "a2/insert_hole/univtac/C3"
    na.mkdir(parents=True)
    (na / "NA.txt").write_text("no clearance\n")
    rates = M.collect(tmp_path / "a1b") | M.collect(tmp_path / "a2")
    assert rates[("insert_hole", "univtac", "C0")] == S.Rate(1, 2)
    assert rates[("insert_hole", "univtac", "C3")] == "no clearance"
    md = M.render_markdown("T", rates, S.GateResult("uncertain", ["x"]))
    assert "| insert_hole | univtac | C0 | 1/2 | 50.0% |" in md
    assert "N/A" in md and "uncertain" in md


def test_complete_only_drops_partial_runs():
    rates = {("a", "v", "C0"): S.Rate(5, 100), ("a", "v", "C1"): S.Rate(3, 7), ("a", "v", "C3"): "n/a"}
    assert M.complete_only(rates, 100) == {("a", "v", "C0"): S.Rate(5, 100)}
    md = M.render_markdown("T", rates, None, target=100)
    assert "incomplete 7/100" in md


def test_default_output_never_targets_the_curated_report(tmp_path):
    out = M.resolve_out(None, ["a2_45"], force=False, var_dir=tmp_path)
    assert out == tmp_path / "summary_a2_45.md"
    assert "reports" not in out.parts


def test_explicit_output_refuses_to_overwrite_an_existing_file(tmp_path):
    import pytest
    existing = tmp_path / "tactile_phase_a_gate_20261015.md"
    existing.write_text("hand-written report")
    with pytest.raises(FileExistsError, match="--force"):
        M.resolve_out(existing, ["a2_45"], force=False, var_dir=tmp_path)
    assert M.resolve_out(existing, ["a2_45"], force=True, var_dir=tmp_path) == existing
    assert existing.read_text() == "hand-written report"
    fresh = tmp_path / "new.md"
    assert M.resolve_out(fresh, ["a2_45"], force=False, var_dir=tmp_path) == fresh
