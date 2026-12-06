"""M2 skill registry: schema, coverage, impact, run check and the recovery-library adapter, on the real M2 registry."""
import importlib
import json
import shutil
from pathlib import Path
from types import SimpleNamespace

import pytest

importlib.import_module("test_robo_api")  # installs the stubs recovery_lib's imports need
SR = importlib.import_module("openarm_agent.registry.skill_registry")
RL = importlib.import_module("openarm_agent.recovery.library")
FAILURE_TYPES, Library = RL.FAILURE_TYPES, RL.Library

FIX = Path(__file__).parent / "fixtures"
REG = FIX / "registry_m2.json"
LIB = FIX / "lib_base_m15.json"
PIPE = "pipeline.pour_water.v1"
STOPS = '{"pick":{"gap_rad":0.0445,"lift_m":0.02,"close_steps":3,"open_steps":3},"place":{"gap_rad":0.0445,"close_steps":3,"open_steps":3}}'
MD5 = {"model_99.pt": "a37f91949652692de3a9efd5b1560d8e", "cal_sim640.json": "c4263fc1f90f68d48cadf20fb67b4227"}
VERIFIERS = SimpleNamespace(THUMB_GAP_RAD=.0445, UPRIGHT_CIRCLE_FRACTION=.60, RETRY_DIST_MM=12., PLACED_DIST_MM=13.5)


@pytest.fixture
def reg():
    return SR.Registry(REG)


@pytest.fixture
def bom(reg):
    return reg.nodes[PIPE]["components"]


def m15_args(**changes):
    """The m15_dep / m15_fresh command line (chain_m15.sh, arms_bc.txt, PICK=r2)."""
    args = dict(skills_override=None, grasp_residual="rrl/r2_perceived/model_99.pt", residual_in_hand_mm=None,
                place_mode="measure", live_perception=True, perception_cal="p4b_from185/cal_sim640.json",
                mug_prompt_fallback=True, clear_view_v2=True, proprio_lift=True, reach_guard=True, deploy_verifiers=True,
                vla_hybrid=True, vla_hold="right", vla_segment_steps=400, vla_stops=STOPS, domain_rand=True,
                reset_check=True, right_idle_shift="-0.015,-0.03,0.015", look_away="0,0.15,0.10", fixed_head_camera=True)
    args.update(changes)
    return SimpleNamespace(**args)


@pytest.fixture
def fake_md5(monkeypatch):
    monkeypatch.setattr(SR, "md5", lambda p: MD5[Path(p).name] if p else None)


def test_the_m2_registry_is_consistent(reg):
    assert reg.validate() == []


@pytest.mark.parametrize("failure", FAILURE_TYPES)
def test_lookup_matches_the_m15_library(failure, bom):
    keys = ("id", "version", "trigger", "kind", "steps", "code")
    old = Library(LIB).lookup(failure)
    for new in (SR.RegistryLibrary(REG).lookup(failure), SR.RegistryLibrary(REG, bom).lookup(failure)):
        assert (old is None and new is None) or {k: old.get(k) for k in keys} == {k: new.get(k) for k in keys}


def test_every_library_record_is_kept(reg):
    old = {s["id"]: s for s in json.loads(LIB.read_text())["skills"]}
    new = {s["id"]: s for s in SR.RegistryLibrary(REG).skills}
    assert old.keys() == new.keys()
    assert all(new[i]["status"] == old[i]["status"] and new[i]["evidence"] == old[i]["evidence"] for i in old)


def test_the_m15_deploy_pipeline_is_admitted_and_covered(reg, bom):
    assert reg.bom_check([PIPE] + bom) == []


def test_the_gt_reference_pipeline_is_not_deployable(reg):
    ref = "pipeline.pour_water.v0"
    bom = [ref] + reg.nodes[ref]["components"]
    assert reg.bom_check(bom, deployable=False) == []
    assert sorted(reg.bom_check(bom)) == [f"{ref}: not deployable", "stop.vla_gt.v0: not deployable"]


def test_r2_grasp_with_open_place_is_uncovered(reg, bom):
    """R3-A/E: the R2 in-hand pose shift broke the open-loop place (34/50); the registry refuses that pairing."""
    issues = reg.bom_check([c if c != "place.mat_measure.v1" else "place.mat_open.v1" for c in bom])
    assert "place.mat_open.v1: status rejected" in issues
    assert any(i.startswith("uncovered COUPLED_WITH place.mat_open.v1 - grasp.mug_r2.v2") for i in issues)


def test_old_r2_grasp_is_uncovered_with_current_perception_and_place(reg, bom):
    issues = reg.bom_check([c if c != "grasp.mug_r2.v2" else "grasp.mug_r2.v1" for c in bom])
    assert any("place.mat_measure.v1 - grasp.mug_r2.v1" in i for i in issues)
    assert any("grasp.mug_r2.v1 - perception.sam3.v2" in i for i in issues)


def test_a_tighter_g5_lists_the_reverification_jobs(reg, bom):
    g5 = dict(reg.nodes["verifier.placed_g5.v1"], id="verifier.placed_g5.v2", version=2, status="candidate",
              config={"RETRY_DIST_MM": 10., "PLACED_DIST_MM": 12.}, evidence=[])
    reg.nodes[g5["id"]] = g5
    impact = reg.impact(g5["id"], [PIPE] + bom)
    jobs = {j["node"]: j["run"] for j in impact["jobs"]}
    assert jobs == {"place.mat_measure.v1": "m13_dep_r2", "recover.mug_near_mat.v1": "m13_dep_r2",
                    "recover.mug_on_table.v4": "m14_fresh_r2", PIPE: "m3_fresh_g5v1"}
    assert impact["episodes"] == 150  # m13_dep_r2 is shared by the place and near_mat jobs


def test_a_new_grasp_reaches_place_recoveries_and_pipeline(reg):
    assert set(reg.dependents("grasp.mug")) == {"place.mat", "recover.mug_near_mat", "recover.mug_on_table",
                                                 "pipeline.pour_water"}
    assert reg.dependents("recover.mug_tipped") == ["pipeline.pour_water"]


def test_the_m15_command_line_passes_the_run_check(reg, fake_md5):
    check = reg.check_run(SR.run_config(m15_args(), VERIFIERS, "/x/gr00t_script_a9d39203"), PIPE)
    assert check["ok"], check["issues"]


@pytest.mark.parametrize("change, expect", [
    (dict(place_mode="open"), "place.mat_measure.v1: place_mode = 'open'"),
    (dict(vla_stops=STOPS.replace('"lift_m":0.02', '"lift_m":0.03')), "stop.vla_proprio.v1: vla_stops"),
    (dict(grasp_residual=None), "grasp.mug_r2.v2: grasp_residual_md5 = None"),
    (dict(clear_view_v2=False), "perception.sam3.v2: clear_view_v2 = False"),
    (dict(reset_check=False), f"{PIPE}: reset_check = False"),
])
def test_the_run_check_names_the_setting_that_differs(reg, fake_md5, change, expect):
    check = reg.check_run(SR.run_config(m15_args(**change), VERIFIERS, "/x/gr00t_script_a9d39203"), PIPE)
    assert not check["ok"] and any(i.startswith(expect) for i in check["issues"]), check["issues"]


def test_a_changed_verifier_constant_fails_the_run_check(reg, fake_md5):
    v = SimpleNamespace(**{**vars(VERIFIERS), "PLACED_DIST_MM": 12.})
    issues = reg.check_run(SR.run_config(m15_args(), v, "/x/gr00t_script_a9d39203"), PIPE)["issues"]
    assert issues == ["verifier.placed_g5.v1: PLACED_DIST_MM = 12.0, verified with 13.5"]


def test_another_gr00t_snapshot_fails_the_run_check(reg, fake_md5):
    issues = reg.check_run(SR.run_config(m15_args(), VERIFIERS, "/x/gr00t_script"), PIPE)["issues"]
    assert issues == ["motion.skills.v1: gr00t_script = 'gr00t_script', verified with 'gr00t_script_a9d39203'"]


@pytest.fixture
def reg_copy(tmp_path):
    path = tmp_path / "registry.json"
    shutil.copy(REG, path)
    return path


def test_lookup_skips_a_skill_without_evidence_for_this_bom(reg_copy, bom):
    data = json.loads(reg_copy.read_text())
    near = next(n for n in data["nodes"] if n["id"] == "recover.mug_near_mat.v1")
    near["evidence"] = [e for e in near["evidence"] if "grasp.mug_r2.v2" not in e["pins"]]
    reg_copy.write_text(json.dumps(data))
    assert SR.RegistryLibrary(reg_copy).lookup("mug_near_mat")["id"] == "recover.mug_near_mat.v1"
    assert SR.RegistryLibrary(reg_copy, bom).lookup("mug_near_mat") is None


def test_learning_writes_registry_nodes_pinned_to_the_bom(reg_copy, bom):
    lib = SR.RegistryLibrary(reg_copy, bom)
    skill = lib.add({"trigger": "mug_held", "kind": "program", "steps": [["release", {}]], "note": "n"}, "run:3")
    assert skill["id"] == "recover.mug_held.v1" and lib.candidates("mug_held") == [skill]
    lib.judge(skill["id"], [True] * 19 + [False], list(range(20)))
    reg = SR.Registry(reg_copy)
    node = reg.nodes["recover.mug_held.v1"]
    assert node["status"] == "admitted" and node["evidence"][-1]["pins"] == [c for c in bom if not c.startswith("recover.")]
    assert SR.RegistryLibrary(reg_copy, bom).lookup("mug_held")["steps"] == [["release", {}]]


def test_a_judged_failure_is_rejected(reg_copy):
    lib = SR.RegistryLibrary(reg_copy)
    skill = lib.add({"trigger": "mug_near_mat", "kind": "program", "steps": [["pour", {}]]}, "run:4")
    assert skill["id"] == "recover.mug_near_mat.v3"
    assert lib.judge(skill["id"], [True] * 17 + [False] * 3, list(range(20)))["status"] == "rejected"
    assert lib.lookup("mug_near_mat")["id"] == "recover.mug_near_mat.v1"


def test_two_give_ups_admit_an_abort(reg_copy):
    lib = SR.RegistryLibrary(reg_copy)
    assert lib.record_abort("pour_failed", "a:1")["status"] == "candidate"
    assert lib.record_abort("pour_failed", "a:2")["status"] == "admitted"
    assert SR.RegistryLibrary(reg_copy).lookup("pour_failed")["kind"] == "abort"


def test_save_keeps_nodes_added_by_another_process(reg_copy):
    a, b = SR.RegistryLibrary(reg_copy), SR.RegistryLibrary(reg_copy)
    a.add({"trigger": "unknown", "kind": "abort"}, "a:1")
    b.add({"trigger": "mug_held", "kind": "abort"}, "b:1")
    ids = set(SR.Registry(reg_copy).nodes)
    assert {"recover.unknown.v1", "recover.mug_held.v1"} <= ids


def test_open_library_picks_the_format(reg_copy):
    assert isinstance(SR.open_library(reg_copy), SR.RegistryLibrary)
    assert isinstance(SR.open_library(LIB), Library)


def test_bom_problems_on_a_small_registry():
    reg = SR.Registry(data={"nodes": [
        {"id": "a.v1", "slot": "a", "version": 1, "kind": "x", "status": "admitted", "evidence": []},
        {"id": "a.v2", "slot": "a", "version": 2, "kind": "x", "status": "admitted", "evidence": []},
        {"id": "b.v1", "slot": "b", "version": 1, "kind": "x", "status": "admitted",
         "evidence": [{"run": "r", "passed": True, "pins": ["a.v1"]}]},
        {"id": "c.v1", "slot": "c", "version": 1, "kind": "x", "status": "candidate", "evidence": []}],
        "edges": [{"type": "COUPLED_WITH", "src": "b", "dst": "a"}, {"type": "REQUIRES", "src": "c", "dst": "b"}]})
    assert reg.bom_check(["a.v1", "b.v1"]) == []
    assert reg.bom_check(["a.v2", "b.v1"]) == ["uncovered COUPLED_WITH b.v1 - a.v2 (via None)"]
    assert reg.bom_check(["a.v1", "a.v2"]) == ["slot a: both a.v1 and a.v2"]
    assert reg.bom_check(["c.v1"]) == ["c.v1: status candidate", "c.v1 requires slot b, none in the BOM"]
    assert reg.dependents("a") == ["b", "c"]


def test_validate_reports_dangling_references():
    reg = SR.Registry(data={"nodes": [
        {"id": "a.v1", "slot": "a", "version": 1, "kind": "x", "status": "maybe",
         "evidence": [{"run": "r", "benchmark": "test", "seeds": [1], "n": 1, "pass": 1,
                       "passed": True, "gate": "test", "report": None, "pins": ["z.v1"], "split": "dev"}]}],
        "edges": [{"type": "REQUIRES", "src": "a", "dst": "q"}, {"type": "CAN_RECOVER", "src": "a", "dst": "x"}]})
    assert reg.validate() == ["a.v1: status 'maybe'", "a.v1: evidence r pins unknown z.v1",
                              "edge dst slot 'q' has no node", "CAN_RECOVER dst 'x' is not failure:<type>"]
