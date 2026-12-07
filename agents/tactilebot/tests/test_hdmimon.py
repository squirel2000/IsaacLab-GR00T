"""hdmimon: R13 / contact-time computation, exporter (fhmon layout), live parsing and pages. CPU only."""
import json
import os
import threading
import urllib.request
from pathlib import Path

import numpy as np
import pytest
from scipy.spatial.transform import Rotation

from hdmi_gates.hdmimon import data as D
from hdmi_gates.hdmimon import exporter as E
from hdmi_gates.hdmimon import live as L
from hdmi_gates.hdmimon import server as S

SKILL = D.DEFAULT_SKILL_ROOT
SMOKE_A = SKILL / "fh_f2_r7_smoke/o0.5_d0_t0/attempt1"
SMOKE_B = SKILL / "fh_f2_r7_smoke/o0_t1_d0/attempt1"
FORMAL = SKILL / "fh_f2_formal/o0.5_d0_t0/attempt1"


def need(path):
    if not Path(path).exists():
        pytest.skip(f"{path} not present")


# ----------------------------------------------------------------------------- rotation math
def test_quat_rel_angle_matches_scipy():
    rng = np.random.default_rng(0)
    a = Rotation.random(50, random_state=1)
    b = a * Rotation.from_rotvec(rng.normal(size=(50, 3)) * 0.01)
    qa = a.as_quat(scalar_first=True)
    qb = b.as_quat(scalar_first=True)
    want = np.degrees((a.inv() * b).magnitude())
    np.testing.assert_allclose(D.quat_rel_angle_deg(qa, qb), want, atol=1e-9)
    np.testing.assert_allclose(D.quat_rel_angle_deg(qa, -qb), want, atol=1e-9)   # double cover


def test_rotvec_to_quat_matches_scipy():
    rv = np.array([[0, 0, 0], [0.3, -0.2, 0.1], [10, 0, 0]], float)
    np.testing.assert_allclose(D.rotvec_deg_to_quat(rv),
                               Rotation.from_rotvec(rv, degrees=True).as_quat(scalar_first=True), atol=1e-12)


def _synthetic_trace(n=400, ms=50, contact_at=150, unload=(300, 340), dt=0.01, rate_deg_s=0.5):
    tick = np.arange(1000, 1000 + n)
    names = np.array(["fh_insert", "fh_unload", "fh_vertical_entry", "fh_withdraw", "fh_zero"])
    phase = np.full(n, 4, np.uint8)
    phase[ms:contact_at] = 2
    phase[contact_at:unload[0]] = 0
    phase[unload[0]:unload[1]] = 1
    phase[unload[1]:] = 3
    peak = np.zeros(n)
    peak[10:20] = 1.0              # before motion start: must be ignored
    peak[contact_at:] = 0.5
    ang = np.where(np.arange(n) >= contact_at - 1, (np.arange(n) - (contact_at - 1)) * dt * rate_deg_s, 0.0)
    q = Rotation.from_rotvec(np.c_[np.zeros(n), np.zeros(n), ang], degrees=True).as_quat(scalar_first=True)
    pose = np.c_[np.zeros((n, 3)), q]
    return tick, phase, names, pose, peak, int(tick[ms]), dt


def test_r13_contact_time_definition_synthetic():
    tick, phase, names, pose, peak, ms, dt = _synthetic_trace()
    m = D.r13_from_diag(tick, phase, names, pose, peak, ms, dt)
    assert m["first_contact_index"] == 150            # pre-motion peaks ignored
    assert m["ref_index"] == 149                      # tick BEFORE first contact
    assert m["last_unload_index"] == 339              # LAST unload tick
    assert m["contact_s"] == pytest.approx((339 - 150) * dt)
    assert m["r13_deg"] == pytest.approx((339 - 149) * dt * 0.5, abs=1e-9)


def test_r13_no_contact_or_no_unload():
    tick, phase, names, pose, peak, ms, dt = _synthetic_trace()
    m = D.r13_from_diag(tick, phase, names, pose, np.zeros_like(peak), ms, dt)
    assert m["r13_deg"] is None and m["contact_s"] is None
    phase2 = np.where(phase == 1, 0, phase)            # no fh_unload ticks
    m2 = D.r13_from_diag(tick, phase2, names, pose, peak, ms, dt)
    assert m2["r13_deg"] is None and m2["rot_to_end_deg"] is not None


@pytest.mark.parametrize("ep, contact_s, r13", [(SMOKE_A, 16.5, 0.268), (SMOKE_B, 28.6, 0.593)])
def test_r13_known_values(ep, contact_s, r13):
    need(ep / "vision_entry_s1/diagnostic.npz")
    s = D.build_summary(SKILL, ep)
    assert s["r13_source"] == "diagnostic"
    assert s["contact_s"] == pytest.approx(contact_s, abs=0.2)
    assert s["r13_deg"] == pytest.approx(r13, abs=0.01)
    with np.load(ep / "vision_entry_s1/diagnostic.npz") as z:  # contact time formula on the raw trace
        m = D.r13_from_diag(z["tick"], z["phase"], z["phase_names"], z["plug_in_hand_m_wxyz"],
                            z["socket_primitive_peak_N"], z["motion_start_tick"], z["dt_s"])
        assert m["contact_s"] == pytest.approx((m["last_unload_tick"] - m["first_contact_tick"]) * float(z["dt_s"]))
    assert s["series"]["rotation"] and s["series"]["axial"]
    assert s["series"]["t_unload_end"] == pytest.approx(s["contact_s"], abs=1e-3)


def test_formal_episode_uses_rotation_proxy():
    need(FORMAL / "vision_entry_s1/rotation.npz")
    s = D.build_summary(SKILL, FORMAL)
    assert not s["has_diag"] and s["r13_source"] == "rotation_proxy"
    assert s["r13_deg"] is not None and s["contact_s"] is not None
    assert s["truth_seated"] is True and s["unload_result"] == "unloaded" and s["withdraw_result"] == "cap"
    assert "axial" not in s["series"]


def test_phase_and_call_nodes():
    assert D.phase_node("fh_observation_transfer") == "N0"
    assert D.phase_node("fh_observe_hold") == "N0"
    assert D.phase_node("fh_pre_descent_hold") == "N1"
    assert D.phase_node("fh_vertical_entry") == "N3"
    assert D.phase_node("fh_insert") == "N4/N5"
    assert D.phase_node("fh_unload") == "N6"
    assert D.phase_node("fh_withdraw") == "N7"
    assert D.call_node("seat_check") == "N6"


# ----------------------------------------------------------------------------- synthetic episode tree
def _make_tree(tmp_path, with_runner=True):
    root = tmp_path / "skill"
    ep = root / "fh_test" / "o1_d0_t0" / "attempt1"
    art = ep / "vision_entry_s1"
    art.mkdir(parents=True)
    (ep / "results.json").write_text(json.dumps([dict(
        seed=1, program="vision_entry", outcome="withdraw_cap", truth_seated=True, truth_depth_mm=9.37,
        peak_entry_n=1.1, peak_in_hole_n=2.5, peak_withdraw_n=3.0)]))
    (ep / "launch.json").write_text(json.dumps(dict(start_utc="2026-11-24T14:14:18+00:00", start_epoch=1.0,
                                                    runtime_s=400.0, returncode=0, oracle="none")))
    (ep / "run.log").write_text("Step     1(   N/A%), save False, FPS   0.04, Running   27.17s, Atom\n")
    calls = [dict(name="observe", params={"frames": 2}, termination="accepted", duration_s=0.4),
             dict(name="r6", params={}, termination="entry", duration_s=0.0),
             dict(name="seat_check", params={}, termination="seated", duration_s=1.0),
             dict(name="unload", params={"hold_s": 0.5}, termination="unloaded", duration_s=0.4),
             dict(name="withdraw", params={}, termination="cap", duration_s=0.5)]
    (art / "vision.json").write_text(json.dumps(dict(frames=[], calls=calls)))
    tick, phase, names, pose, peak, ms, dt = _synthetic_trace()
    wrench = np.zeros((len(tick), 6))
    wrench[:, 2] = 1.0
    np.savez(art / "diagnostic.npz", tick=tick, phase=phase, phase_names=names, plug_in_hand_m_wxyz=pose,
             socket_primitive_peak_N=peak, motion_start_tick=np.int64(ms), dt_s=np.float64(dt), tared_wrench=wrench)
    if with_runner:
        rows = [dict(call_index=1, sim_time_s=5.0, call=dict(name="insert", arguments={"target_n": 1.5}),
                     report=dict(name="insert", params={}, termination="jam", duration_s=2.0, flags=[],
                                 quantities={"depth_mm": {"value": 6.1, "unit": "mm"}}, events=[]),
                     text="insert: jam after 2.0 s")]
        (ep / "agent_calls.jsonl").write_text("\n".join(json.dumps(r) for r in rows) + "\n")
    return root, ep


def test_runner_jsonl_sets_agent_layer(tmp_path):
    root, ep = _make_tree(tmp_path)
    s = D.build_summary(root, ep)
    layers = [c["layer"] for c in s["calls"]]
    assert layers == ["L0"] * 5 + ["L2"]
    assert s["calls"][-1]["source"] == "agent" and s["calls"][-1]["text"].startswith("insert")
    assert s["escalation"]["current"] == "L2" and s["escalation"]["counts"]["L2"] == 1
    root2, ep2 = _make_tree(tmp_path / "b", with_runner=False)
    assert D.build_summary(root2, ep2)["escalation"]["current"] == "L0"


def test_exporter_writes_fhmon_layout_outside_episode(tmp_path):
    root, ep = _make_tree(tmp_path)
    before = sorted(str(p.relative_to(root)) + str(p.stat().st_mtime_ns) for p in root.rglob("*"))
    out = tmp_path / "exports"
    cache = D.SummaryCache(root, tmp_path / "cache")
    done = E.export_all(root, out, "fh_*", cache=cache, log=None)
    after = sorted(str(p.relative_to(root)) + str(p.stat().st_mtime_ns) for p in root.rglob("*"))
    assert before == after                                  # nothing written in the data tree
    assert len(done) == 1 and not done[0].get("error")
    dest = out / "fh_test" / "o1_d0_t0__attempt1"
    rec = json.loads((dest / "episode.json").read_text())
    assert rec["version"] == "free_task/1" and rec["task_id"] == "free" and rec["mode"] == "sim"
    assert rec["ended"] is True and rec["outcome"] == "success" and rec["peak_force_N"] == pytest.approx(3.0)
    assert [a["name"] for a in rec["actions"]] == ["observe", "r6", "seat_check", "unload", "withdraw", "insert"]
    assert all("text" in a["receipt"] for a in rec["actions"])
    h = rec["hdmi"]
    assert h["r13_source"] == "diagnostic" and h["contact_s"] == pytest.approx((339 - 150) * 0.01, abs=1e-3)
    assert h["escalation"]["current"] == "L2"
    acts = sorted(dest.glob("action_*.json"))
    assert [p.name for p in acts] == [f"action_{i:02d}.json" for i in range(6)]
    a2 = json.loads((dest / "action_02.json").read_text())
    assert a2["primitive"] == "seat_check" and a2["wrench_rows"] and len(a2["wrench_rows"][0]) == 7
    assert a2["wrench_rows"][0][3] == pytest.approx(1.0) and a2["peak_force"] == pytest.approx(1.0)
    a5 = json.loads((dest / "action_05.json").read_text())
    assert a5["derived"]["layer"] == "L2" and a5["quantities"][0]["name"] == "depth_mm"
    # unchanged sources -> skipped; summary cache on disk keyed by mtime
    again = E.export_all(root, out, "fh_*", cache=D.SummaryCache(root, tmp_path / "cache"), log=None)
    assert again[0]["skipped"] is True
    assert list((tmp_path / "cache").glob("*.json"))
    with pytest.raises(ValueError):
        E.export_all(root, root / "fh_test" / "x", "fh_*", cache=cache, log=None)


def test_summary_cache_invalidates_on_mtime(tmp_path):
    root, ep = _make_tree(tmp_path)
    cache = D.SummaryCache(root, tmp_path / "cache")
    assert cache.get(ep)["outcome"] == "withdraw_cap"
    assert cache.misses == 1
    cache.get(ep)
    assert cache.hits == 1
    res = ep / "results.json"
    res.write_text(json.dumps([dict(outcome="cap", truth_seated=False)]))
    os.utime(res, ns=(res.stat().st_atime_ns, res.stat().st_mtime_ns + 10**9))
    assert cache.get(ep)["outcome"] == "cap" and cache.misses == 2


def test_real_export_smoke_episode(tmp_path):
    need(SMOKE_A / "vision_entry_s1/diagnostic.npz")
    cache = D.SummaryCache(SKILL, None)
    r = E.export_episode(cache, SMOKE_A, tmp_path)
    rec = json.loads((Path(r["dest"]) / "episode.json").read_text())
    assert rec["hdmi"]["r13_deg"] == pytest.approx(0.268, abs=0.01)
    assert len(list(Path(r["dest"]).glob("action_*.json"))) == len(rec["actions"]) == 6


# ----------------------------------------------------------------------------- live
def test_parse_chain_and_run_log(tmp_path):
    root = tmp_path / "skill"
    out = root / "fh_b" / "c1" / "attempt1"
    out.mkdir(parents=True)
    rows = [dict(launch="c0", attempt=1, command=["x", "--out", str(root / "fh_b/c0/attempt1")]),
            dict(progress="c0", elapsed_s=60, last_step=["486", "36.1"]),
            dict(finished="c0", rc=0, runtime_s=400),
            dict(launch="c1", attempt=1, command=["x", "--out", str(out)]),
            dict(progress="c1", elapsed_s=60, last_step=["500", "30.0"])]
    (root / "fh_b" / "chain.log").write_text("\n".join(json.dumps(r) for r in rows) + "\nnot json\n")
    (out / "run.log").write_text("noise\rStep  4498(   N/A%), save False, FPS  17.52, Running  284.88s, Atom\r"
                                 "[vision_entry] pre_descent_tare step=4071 {'height_mm': 1.0}\n"
                                 "Step  4600(   N/A%), save False, FPS  17.5, Running  290.00s, Atom\r")
    la = L.parse_chain(root / "fh_b" / "chain.log")
    assert [x["name"] for x in la] == ["c0", "c1"] and la[0]["finished"]["rc"] == 0 and la[1]["finished"] is None
    st = L.live_state(root, ["fh_b"])
    assert len(st["running"]) == 1
    run = st["running"][0]
    assert run["id"] == "fh_b/c1/attempt1" and run["launches"] == 2 and run["launches_finished"] == 1
    assert run["run"]["step"] == 4600 and run["run"]["sim_s"] == pytest.approx(4600 / 120, abs=0.01)
    assert run["run"]["node"] == "N3"
    assert st["recent"][0]["name"] == "c0"
    creep = [dict(episode="P", pid=1, command=["x", "--out", "/nowhere"]), dict(episode="P", returncode=-15)]
    (root / "fh_b" / "chain.log").write_text("\n".join(json.dumps(r) for r in creep))
    la = L.parse_chain(root / "fh_b" / "chain.log")
    assert la[0]["finished"]["rc"] == -15


# ----------------------------------------------------------------------------- server
def test_server_pages(tmp_path):
    root, ep = _make_tree(tmp_path)
    app = S.App(root, "fh_*", cache_dir=None)
    srv = S.Server(app, "127.0.0.1", 0)
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    try:
        port = srv.server_address[1]

        def get(path):
            with urllib.request.urlopen(f"http://127.0.0.1:{port}{path}", timeout=10) as r:
                return r.status, r.read().decode()

        for path, needle in (("/live", "Live"), ("/records", "o1_d0_t0"), ("/compare?a=fh_test&b=fh_test", "fh_test"),
                             ("/episode?id=fh_test%2Fo1_d0_t0%2Fattempt1", "R13"),
                             ("/api/fhmon?id=fh_test%2Fo1_d0_t0%2Fattempt1", "free_task/1")):
            status, body = get(path)
            assert status == 200 and needle in body, path
        for bad in ("/episode?id=..%2F..%2Fetc", "/nope"):
            with pytest.raises(urllib.error.HTTPError) as e:
                get(bad)
            assert e.value.code == 404
    finally:
        srv.shutdown()
        srv.server_close()
