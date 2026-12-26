"""M2: build agents/openarm-agentbot/registry/registry.json from M1's library and reports.

    python -m openarm_agent build-registry   (agents/openarm-agentbot on PYTHONPATH)

Every number below is copied from the report named in its evidence entry; `passed` is the gate that report applied.
Recovery nodes are the records of runs/m1_5/lib_base_m15.json (the M1-5 library), unchanged, plus structured evidence.
"""
import json
import sys
from pathlib import Path

AGENT = Path(__file__).resolve().parents[1]
ROOT = AGENT / "var"
sys.path.insert(0, str(AGENT))
from openarm_agent.registry.skill_registry import Registry  # noqa: E402
from openarm_agent.runtime.packing_graph import graph_versions  # noqa: E402

RUNS = "runs"
OUT = AGENT / "registry/registry.json"
LIB = ROOT / RUNS / "m1_5/lib_base_m15.json"

R2_MD5 = "a37f91949652692de3a9efd5b1560d8e"   # var/runs/rrl/r2_perceived/model_99.pt
CAL_MD5 = "c4263fc1f90f68d48cadf20fb67b4227"  # var/runs/p4b/cal_sim640.json
STOPS = {"pick": {"gap_rad": 0.0445, "lift_m": 0.02, "close_steps": 3, "open_steps": 3},
         "place": {"gap_rad": 0.0445, "close_steps": 3, "open_steps": 3}}

# BOM pins shared by many entries
PERC1, PERC2 = "perception.sam3.v1", "perception.sam3.v2"
BOTTLE = "perception.bottle_cyl.v1"
MOTION = "motion.skills.v1"
BASE1, R2_1, BASE2, R2_2 = "grasp.mug_base.v1", "grasp.mug_r2.v1", "grasp.mug_base.v2", "grasp.mug_r2.v2"
OPEN, MEASURE = "place.mat_open.v1", "place.mat_measure.v1"
HOLD_GT, UP_GT, PLACED_GT = "verifier.holding_gt.v0", "verifier.upright_gt.v0", "verifier.placed_gt.v0"
G1, G3, G5 = "verifier.holding_g1.v1", "verifier.upright_g3.v1", "verifier.placed_g5.v1"
VLA = "policy.vla_n17_150k.v1"
VLA2 = "policy.vla_n17_150k.v2"   # retrained 150k weights (2026-12-16); v1 checkpoint deleted 2026-12-04
VLA2_CKPT = ("artifacts/checkpoints/fluxvla/gr00t_n17/retrain_1205/N1_7_fluxvla_pourwater_sim0519_150k_b32x1_resume30k_4090_1207/"
             "checkpoints/step-150000-epoch-04-loss=0.0028.safetensors")
VLA2_MD5 = "36054e1e5c0aa5b9606e4e0ef5443900"
STOP_GT, STOP = "stop.vla_gt.v0", "stop.vla_proprio.v1"
GT_V = [HOLD_GT, UP_GT, PLACED_GT]
DEP_V = [G1, G3, G5]


RUN_SPLITS = {
    run: split
    for split, runs in {
        "dev": """p21 r3e_r2_measure r3f_new_v2_base r3f_new_v2_r2 p32 r0_bench r2_bench
                  r3e_base_open r3e_r2_open m15_gt m15_dep m3_eq_v0 m4b_clear4 m5b_llm001
                  m14_diag_base m14_diag_r2
                  packing_m2_3c packing_m2_3d packing_r6 packing_r7 packing_r8 packing_r9
                  packing_m3a_offline packing_r10_nominal packing_r10a packing_r10b packing_m3b_replay packing_r11
                  packing_r12_round2 packing_m3b_rules_offline packing_r12_confirm
                  packing_sata_s1 packing_sata_s2_offline packing_sata_s3 packing_tie_s1 packing_pouch_signals_s1 packing_tie_s4 packing_sata_s4
                  packing_pouch_perception_s4_offline packing_pouch_s7 packing_pouch_s7_offline packing_pouch_s7_r2
                  packing_in_hand_offline packing_in_hand_loop2
                  packing_sata_shift_sweep packing_tray_gap_offline packing_tray_gap_sim packing_v3_faults_lab31
                  packing_v4_faults_lab31 packing_sata_lean_offline packing_sata_lean_sim""",
        "admission": """r3f_fresh_base r3f_fresh_r2 m13_dep_base m13_dep_r2 m15_fresh m3_fresh_g5v1
                        m4_fresh_v2 m5_fresh_llm p4b_verify m14_fresh_base m14_fresh_r2 r1216_v4_fresh
                        packing_m3b_admission packing_m3b_admission_replay packing_pouch_rules_qlatch_admission_replay
                        packing_pouch_admission packing_pouch_admission_r2 packing_pouch_admission_r3
                        packing_v3_admission packing_v3_admission_r2 packing_v3_admission_r3
                        packing_v3_admission_lab31 packing_v4_admission_lab31""",
        "rerun": """m4_imp_b_v2 m5_imp_b_llm m4_imp_c_v2 m5_imp_c_llm m3_inj_nearmat_g5v2
                    m3_inj_ontable_g5v2 m3_fresh_g5v2 packing_pouch_s8_offline packing_pouch_s8_confirm
                    packing_pouch_s8r2_offline packing_pouch_s8r2_confirm packing_in_hand_confirm
                    packing_v3_tray_offline packing_v3_confirm packing_v3_other_bag packing_rim_band_offline
                    packing_sata_early_slide_offline packing_sata_early_slide_sim packing_tie_early_slide_offline
                    packing_tie_early_slide_sim
                    r1216_v3_fresh r1216_v3_imp_c r1216_v3_imp_b r1216_v4_imp_c r1216_v4_imp_b""",
        "calibration": "m13_a2_calib r1216_pour_check",
        "other": "give_ups",
    }.items()
    for run in runs.split()
}


def ev(run, benchmark, seeds, n, k, passed, gate, report, pins, **extra):
    split = "admission" if run.startswith("verify:") else RUN_SPLITS[run]
    if report and report.startswith("runs/"):
        report = f"agents/openarm-agentbot/var/{report}"
    return {"run": run, "benchmark": benchmark, "seeds": seeds, "n": n, "pass": k, "passed": passed, "gate": gate,
            "report": report, "pins": pins, **extra, "split": split}


SLOTS = {"grasp.mug_": "grasp.mug", "place.mat_": "place.mat", "verifier.holding_": "verifier.holding",
         "verifier.upright_": "verifier.upright", "verifier.placed_": "verifier.placed", "stop.vla_": "stop.vla",
         "motion.approach_": "motion.approach"}


def per_grasp(run, benchmark, seeds, k_base, k_r2, gate, report, pins, **extra):
    """One entry per recovery grasp (the runs are separate arms: <run>_base, <run>_r2)."""
    return [ev(f"{run}_base", benchmark, seeds, 50, k_base, True, gate, report, [BASE2] + pins, **extra),
            ev(f"{run}_r2", benchmark, seeds, 50, k_r2, True, gate, report, [R2_2] + pins, **extra)]


def node(id_, kind, status, config=None, evidence=(), note="", deployable=True, artifact=None, **extra):
    """Slot = id without the version, except variants of one slot (grasp.mug_base / grasp.mug_r2 -> grasp.mug)."""
    slot, version = id_.rsplit(".v", 1)
    slot = next((v for k, v in SLOTS.items() if slot.startswith(k)), slot)
    return {"id": id_, "slot": slot, "version": int(version), "kind": kind, "status": status, "deployable": deployable,
            "config": config or {}, "artifact": artifact or {}, "evidence": list(evidence), "note": note, **extra}


R3F = f"{RUNS}/r3/fix/REPORT.md"
M13 = "agents/openarm-agentbot/var/runs/m1_3/REPORT_B.md"
M14 = f"{RUNS}/m1_4/REPORT.md"
M15 = f"{RUNS}/m1_5/REPORT.md"
M3 = f"{RUNS}/m3/REPORT.md"
R3E_GATE = "comparison (no admission gate); admission rule is >= 90 % on fresh seeds"
ADMIT = ">= 90 % on fresh seeds (M1 admission)"

PERCEPTION = [
    node(PERC1, "perception", "retired",
         {"live_perception": True, "perception_cal_md5": CAL_MD5, "mug_prompt_fallback": False, "clear_view_v2": False},
         [ev("p21", "P2.1 offline pose accuracy, 50 resets", "0-49", 50, 50, True, "mug p95 <= 1 mm", None, [],
             mug_p95_mm=0.62, yaw_p95_deg=2.4),
          ev("r3e_r2_measure", "R3-E place measure, inject mug_near_mat", "3400-3449", 50, 43, False, R3E_GATE,
             f"{RUNS}/r3/diag/REPORT.md", [R2_1, MEASURE], blind_after_place="13/49")],
         "ZED 2i RGB-D + SAM3 'black mug'. Retired: blind after place under hand occlusion (R3-E).",
         artifact={"cal": "runs/p4b/cal_sim640.json", "md5": CAL_MD5}),
    node(PERC2, "perception", "admitted",
         {"live_perception": True, "perception_cal_md5": CAL_MD5, "mug_prompt_fallback": True, "clear_view_v2": True},
         per_grasp("r3f_new_v2", "R3-F v2, inject mug_near_mat", "3450-3499", 50, 50, ADMIT, R3F, [MEASURE] + GT_V,
                   blind="0/50"),
         "v1 + 'black cup' fallback prompt and a second clear view after place (R3-F).",
         artifact={"cal": "runs/p4b/cal_sim640.json", "md5": CAL_MD5}),
    node(BOTTLE, "perception", "admitted",
         {"bottle_cyl": {"prompt": "cylinder", "fit": "circle", "root_below_top_m": .075,
                         "yaw_deg": 0., "bias_xy_m": [0., 0.]}},
         note="SAM3 cylinder mask and depth circle fit, with fixed yaw and no calibration bias."),
]

MOTIONS = [
    node(MOTION, "motion", "admitted", {"gr00t_script": "gr00t_script_a9d39203", "skills_override_md5": None},
         [ev("p32", "P3.2 hybrid (skills + VLA), GT stops", "0-49", 50, 49, True, ">= P3 baseline", None, [VLA])],
         "SKILLS constants of the gr00t script snapshot a9d39203 (approach, carry, retract, right-hand pour). "
         "Known weakness: the open-loop right-hand pour dropped the bottle once (M1-4 3659); none in M1-5's 150 episodes.",
         artifact={"snapshot": "~/Gits/openarm_agent_snapshot/gr00t_script_a9d39203"}),
]

GRASPS = [
    node(BASE1, "grasp", "retired", {"grasp_residual_md5": None, "proprio_lift": False, "reach_guard": False},
         [ev("r0_bench", "R0 grasp bench, 0/3/10 mm pose error", "7000-7029", 90, 61, False, "R2 gate (RESIDUAL_RL_PLAN §4)",
             "agents/openarm-agentbot/docs/RESIDUAL_RL_PLAN.md", [PERC1], by_error="25/20/16")],
         "Base pick skill alone (R0). Retired by v2 (R3-F/G lift and reach fixes)."),
    node(R2_1, "grasp", "retired",
         {"grasp_residual_md5": R2_MD5, "residual_in_hand_mm": None, "proprio_lift": False, "reach_guard": False},
         [ev("r2_bench", "R2 grasp bench, 0/3/10 mm pose error", "7000-7029", 90, 83, True, "RESIDUAL_RL_PLAN §4",
             "agents/openarm-agentbot/docs/RESIDUAL_RL_PLAN.md", [PERC1, BASE1], by_error="27/28/28")],
         "Base pick + PPO residual (perceived obs, ckpt 99). Holds the mug at a different in-hand pose: "
         "median (148.8,-102.4,11.3) mm vs base (157.4,-106.1,3.9), about 12 mm and 5 deg.",
         artifact={"ckpt": "runs/rrl/r2_perceived/model_99.pt", "md5": R2_MD5}),
    node(BASE2, "grasp", "admitted", {"grasp_residual_md5": None, "proprio_lift": True, "reach_guard": True},
         [ev("r3f_new_v2_base", "R3-F v2, inject mug_near_mat", "3450-3499", 50, 50, True, ADMIT, R3F,
             [PERC2, MEASURE] + GT_V),
          ev("r3f_fresh_base", "R3-F fresh confirmation", "3500-3549", 50, 49, True, ADMIT, R3F, [PERC2, MEASURE] + GT_V),
          ev("m13_dep_base", "M1-3 deploy verifiers, inject mug_near_mat", "3550-3599", 50, 49, True, ADMIT, M13,
             [PERC2, MEASURE] + DEP_V, labeled={"3569": "kinematic limit"})],
         "Base pick + R3-F/G: FK lift with 10 mm take-up, reach guard (>15 mm FK error), safe backoff."),
    node(R2_2, "grasp", "admitted",
         {"grasp_residual_md5": R2_MD5, "residual_in_hand_mm": None, "proprio_lift": True, "reach_guard": True},
         [ev("r3f_new_v2_r2", "R3-F v2, inject mug_near_mat", "3450-3499", 50, 50, True, ADMIT, R3F,
             [PERC2, MEASURE] + GT_V),
          ev("r3f_fresh_r2", "R3-F/G fresh confirmation", "3500-3549", 50, 49, True, ADMIT, R3F, [PERC2, MEASURE] + GT_V),
          ev("m13_dep_r2", "M1-3 deploy verifiers, inject mug_near_mat", "3550-3599", 50, 49, True, ADMIT, M13,
             [PERC2, MEASURE] + DEP_V, labeled={"3569": "kinematic limit"})],
         "R2 residual grasp + R3-F/G fixes. The M1-4/M1-5 deploy grasp.",
         artifact={"ckpt": "runs/rrl/r2_perceived/model_99.pt", "md5": R2_MD5}),
]

PLACES = [
    node(OPEN, "place", "rejected", {"place_mode": "open"},
         [ev("r3e_base_open", "R3-E, inject mug_near_mat", "3400-3449", 50, 44, False, R3E_GATE,
             f"{RUNS}/r3/diag/REPORT.md", [BASE1, PERC1] + GT_V),
          ev("r3e_r2_open", "R3-E, inject mug_near_mat", "3400-3449", 50, 34, False, R3E_GATE,
             f"{RUNS}/r3/diag/REPORT.md", [R2_1, PERC1] + GT_V,
             note="R2 in-hand pose shift: median mug-mat 13.6 mm vs 8 mm (base); McNemar vs base p=0.013")],
         "Open-loop place skill. Rejected: coupled to the grasp's in-hand pose."),
    node(MEASURE, "place", "admitted", {"place_mode": "measure"},
         [ev("r3e_r2_measure", "R3-E, inject mug_near_mat", "3400-3449", 50, 43, False, R3E_GATE,
             f"{RUNS}/r3/diag/REPORT.md", [R2_1, PERC1] + GT_V),
          *per_grasp("r3f_new_v2", "R3-F v2, inject mug_near_mat", "3450-3499", 50, 50, ADMIT, R3F, [PERC2] + GT_V),
          *per_grasp("m13_dep", "M1-3 deploy verifiers, inject mug_near_mat", "3550-3599", 49, 49, ADMIT, M13,
                     [PERC2] + DEP_V, labeled={"3569": "kinematic limit"})],
         "Place, then perceive the mug-mat distance and re-place once if > RETRY_DIST_MM."),
]

VERIFIERS = [
    node(HOLD_GT, "verifier", "admitted", {}, [], "Simulator truth: mug rose 2 cm while grasped. Reference only.",
         deployable=False),
    node(UP_GT, "verifier", "admitted", {}, [], "Simulator truth: mug tilt. Reference only.", deployable=False),
    node(PLACED_GT, "verifier", "admitted", {}, [], "Simulator truth: subtask mug_placed (xy within 16 mm). Reference only.",
         deployable=False),
    node(G1, "verifier", "admitted", {"THUMB_GAP_RAD": 0.0445},
         [ev("m13_a2_calib", "M1-3 A2 calibration (held vs empty closes)", "calib", None, None, True,
             "separating cutoff .044483 rad, margin .026421", f"{RUNS}/m1_3/REPORT_A2.md", []),
          *per_grasp("m13_dep", "M1-3 deploy verifiers, inject mug_near_mat", "3550-3599", 49, 49,
                     "same outcomes as GT verifiers (49 = 49 per grasp)", M13, [MEASURE, PERC2, G3, G5])],
         "Holding: thumb_cmc_pitch target - position >= THUMB_GAP_RAD, plus the FK lift."),
    node(G3, "verifier", "admitted", {"UPRIGHT_CIRCLE_FRACTION": 0.6},
         [ev("m13_a2_calib", "M1-3 A2 calibration (upright vs tipped)", "calib", None, None, True,
             "cutoff .593 rounded to .60", f"{RUNS}/m1_3/REPORT_A2.md", [PERC2]),
          *per_grasp("m13_dep", "M1-3 deploy verifiers, inject mug_near_mat", "3550-3599", 49, 49,
                     "same outcomes as GT verifiers (49 = 49 per grasp)", M13, [MEASURE, PERC2, G1, G5])],
         "Upright: inlier fraction of the circle fit on the mug's top rim after clearing the view."),
    node(G5, "verifier", "admitted", {"RETRY_DIST_MM": 12.0, "PLACED_DIST_MM": 13.5},
         [ev("m13_a2_calib", "M1-3 A2 calibration (perceived vs true mug-mat)", "calib", None, None, True,
             "reference error <= .37 mm; margin below the simulator's 16 mm", f"{RUNS}/m1_3/REPORT_A2.md", [PERC2]),
          *per_grasp("m13_dep", "M1-3 deploy verifiers, inject mug_near_mat", "3550-3599", 49, 49,
                     "same outcomes as GT verifiers (49 = 49 per grasp)", M13, [MEASURE, PERC2, G1, G3])],
         "Placed: perceived mug vs reset-frozen mat reference <= PLACED_DIST_MM, upright, hand open; re-place above "
         "RETRY_DIST_MM. Known risk: one false accept at 13.498 mm in 100 deploy episodes (M1-5 C 4109)."),
]

POLICY = [
    node(VLA, "policy", "admitted", {"vla_hybrid": True, "vla_hold": "right", "vla_segment_steps": 400},
         [ev("p32", "P3.2 hybrid, GT stops", "0-49", 50, 49, True, ">= P3 baseline", None, [MOTION, STOP_GT]),
          ev("m15_gt", "M1-5 A, GT stops, deploy recovery", "0-49", 50, 50, True, ">= P4.1 (95.8 %)", M15,
             [MOTION, STOP_GT, PERC2, R2_2, MEASURE] + DEP_V)],
         "FluxVLA GR00T N1.7 150k, served on .185:3333; picks and places in the hybrid. Checkpoint deleted in the "
         "2026-12-04 disk cleanup; retrained as policy.vla_n17_150k.v2.",
         artifact={"server": "192.168.32.185:3333", "checkpoint": "FluxVLA N1.7 150k"}),
    node(STOP_GT, "stop", "admitted", {"vla_stops": None},
         [ev("m15_gt", "M1-5 A", "0-49", 50, 50, True, ">= P4.1 (95.8 %)", M15, [VLA, MOTION, PERC2, R2_2, MEASURE] + DEP_V)],
         "Hybrid VLA stops from simulator truth (handoff_lifted, mug_placed). Reference only.", deployable=False),
    node(STOP, "stop", "admitted", {"vla_stops": STOPS},
         [ev("m15_dep", "M1-5 B, deploy stops", "0-49", 50, 50, True, ">= P4.1 (95.8 %)", M15,
             [VLA, MOTION, G1, PERC2, R2_2, MEASURE, G3, G5]),
          ev("m15_fresh", "M1-5 C, deploy stops, fresh seeds", "4100-4149", 50, 48, True, ">= P4.1 (95.8 %)", M15,
             [VLA, MOTION, G1, PERC2, R2_2, MEASURE, G3, G5],
             labeled={"4111": "VLA released mid-air (safe abort)", "4127": "kinematic limit"})],
         "PickStop: thumb gap >= .0445 x3, then hand +20 mm. ReleaseStop: VLA re-grip x3, then open x3. "
         "Thresholds set from M1-5 A logs; calibrated on this policy's grip timing.",
         artifact={"code": "openarm_agent/vla/stops.py", "md5": "0fd43d5f"}),
]

PIPE1 = [MOTION, PERC2, R2_2, MEASURE, G1, G3, G5, VLA, STOP, "recover.mug_near_mat.v1", "recover.mug_on_table.v4",
         "recover.bottle_knocked.v1", "recover.mug_tipped.v1"]
PIPE0 = [STOP_GT if c == STOP else c for c in PIPE1]
PIPE1_G5V2 = ["verifier.placed_g5.v2" if c == G5 else c for c in PIPE1]
COND = {"deploy_verifiers": True, "domain_rand": True, "reset_check": True, "right_idle_shift": "-0.015,-0.03,0.015",
        "look_away": "0,0.15,0.10", "fixed_head_camera": True}
PIPELINES = [
    node("pipeline.pour_water.v0", "pipeline", "admitted", COND,
         [ev("m15_gt", "M1-5 A", "0-49", 50, 50, True, ">= P4.1 (95.8 %)", M15, PIPE0)],
         "M1-5 A: full pipeline with GT VLA stops. Reference only.", deployable=False, components=PIPE0),
    node("pipeline.pour_water.v1", "pipeline", "admitted", COND,
         [ev("m15_dep", "M1-5 B", "0-49", 50, 50, True, ">= P4.1 (95.8 %)", M15, PIPE1),
          ev("m15_fresh", "M1-5 C, fresh seeds", "4100-4149", 50, 48, True, ">= P4.1 (95.8 %)", M15, PIPE1,
             labeled={"4111": "VLA released mid-air (safe abort)", "4127": "kinematic limit",
                      "4109": "GT-triggered recovery after the pour (M3 finding): deployable count 47/50"}),
          ev("m3_fresh_g5v1", "M3 graph v1 (deployable), fresh seeds", "4150-4199", 50, 48, True, ">= P4.1 (95.8 %)", M3,
             PIPE1, labeled={"4180": "VLA released mid-air (safe abort)", "4183": "kinematic limit"})],
         "M1-5 deploy pipeline: skill approach, VLA pick, skill carry, VLA place, retract, pour; recovery library on "
         "failure. Every decision is perception/proprio only.", components=PIPE1),
]

GRAPH_DIR = AGENT / "registry"


def graph_node(version, status, evidence, note, deployable=True):
    import hashlib

    path = GRAPH_DIR / f"graph_pour_water_v{version}.json"
    return node(f"graph.pour_water.v{version}", "graph", status, {}, evidence, note, deployable=deployable,
                artifact={"graph": f"registry/{path.name}", "md5": hashlib.md5(path.read_bytes()).hexdigest()},
                components=sorted({c for n in json.loads(path.read_text())["nodes"] for c in n["component"]}))


M3_NODES = [
    node("verifier.placed_g5.v2", "verifier", "rejected", {"RETRY_DIST_MM": 10.5, "PLACED_DIST_MM": 12.0},
         [ev("m3_inj_nearmat_g5v2", "M3 inject mug_near_mat, G5 v2", "3550-3599", 50, 49, True, ">= 90 %", M3,
             [R2_2, MEASURE, PERC2, G1, G3, "recover.mug_near_mat.v1"], labeled={"3569": "kinematic limit"}),
          ev("m3_inj_ontable_g5v2", "M3 inject mug_on_table, G5 v2", "3650-3699", 50, 48, False,
             "no worse than G5 v1 on the same states", M3, [R2_2, MEASURE, PERC2, G1, G3, "recover.mug_on_table.v4"],
             labeled={"3685": "kinematic limit", "3690": "false reject: perceived 12.07 mm, truth placed (13.9 mm)"}),
          ev("m3_fresh_g5v2", "M3 graph v1, fresh seeds, G5 v2", "4150-4199", 50, 46, False,
             "no worse than G5 v1 on the same seeds (48/50)", M3, PIPE1_G5V2,
             labeled={"4151": "VLA released mid-air (not G5)", "4185": "VLA released mid-air (not G5)",
                      "4180": "VLA released mid-air (both G5)", "4183": "kinematic limit"},
             extra_refusals="4166 13.0 mm, 4191 12.6 mm: refused, recovered")],
         "M3 candidate: G5 tightened after the 4109 false accept. Rejected: no false accept to remove in 100 M3 "
         "pipeline episodes, and one false reject that failed an episode (3690)."),
    graph_node(0, "admitted", [ev("m3_eq_v0", "M3 graph v0 equivalence (M1-5 B settings)", "0-49", 50, 50, True,
                                  ">= 48/50, differences traced to VLA segments", M3, PIPE1)],
               "M1-5 flow as data, including the post-pour recovery started from harness task_done (gt edge). "
               "Reference only.", deployable=False),
    graph_node(1, "admitted", [ev("m3_fresh_g5v1", "M3 graph v1 (deployable), fresh seeds", "4150-4199", 50, 48, True,
                                  ">= P4.1 (95.8 %)", M3, PIPE1,
                                  labeled={"4180": "VLA released mid-air (safe abort)", "4183": "kinematic limit"})],
               "Deployable Pour-Water graph: ends after the perceived-gated pour."),
]

M4 = f"{RUNS}/m4/REPORT.md"
APPROACH = "motion.approach_clear.v1"
PIPE2 = PIPE1 + [APPROACH]
M4_FRESH = ev("m4_fresh_v2", "M4 graph v2 (deployable), fresh seeds", "4200-4249", 50, 50, True, ADMIT, M4, PIPE2,
              labeled={"4218": "mug pushed 21 mm in the look-back (unchanged v1 move), recovered"})
M4_BENCH = ev("m4b_clear4", "M4 approach bench, no VLA, 36 seeds mug yaw >= 28 deg", "36 seeds (REPORT.md)", 36, 35,
              True, "0 knock-over / 0 shift > 5 mm; reach except kinematic-limit seeds", M4,
              [APPROACH, MOTION, PERC2], labeled={"4127": "kinematic limit (unreachable), also on the straight path",
                                                  "49": "missed from above, reached on the v1 fallback"},
              baseline="m4b_direct: 1 knock-over (4111), 2 shifts (4180 63 mm), 4127 unreachable")
M4_IMP_C = ev("m4_imp_c_v2", "M4 impact rerun of the stop benchmark (M1-5 C seeds), graph v2", "4100-4149", 50, 48,
              True, ADMIT, M4, PIPE2,
              labeled={"4127": "kinematic limit (unreachable)",
                       "4115": "VLA pick stop 'lifted' with the mug 4.7 mm up (weak grasp); recovery pick blocked by "
                               "reach_guard (hard limit). Handoff clean; M1-5 C succeeded on this seed",
                       "4111": "M1-5 C knock-over: now succeeds"})
M4_IMP_B = ev("m4_imp_b_v2", "M4 impact rerun of the policy benchmark (seeds 0-49), graph v2", "0-49", 50, 50, True,
              ADMIT, M4, PIPE2, labeled={"49": "approach missed from above, v1 fallback, success"})
M4_EVIDENCE = {APPROACH: [M4_BENCH, M4_FRESH], "graph.pour_water.v2": [M4_FRESH],
               "pipeline.pour_water.v2": [M4_FRESH, M4_IMP_C, M4_IMP_B]}
M4_STATUS = {APPROACH: "admitted", "graph.pour_water.v2": "admitted", "pipeline.pour_water.v2": "admitted"}
M4_EXTRA = {VLA: [M4_IMP_B], STOP: [M4_IMP_C]}
M5 = f"{RUNS}/m5_asl/REPORT.md"
M5_EXTRA = {}
APPROACH2 = "motion.approach_clear.v2"
PIPE3 = PIPE1 + [APPROACH2]
PIPE3_V2 = [VLA2 if c == VLA else c for c in PIPE3]
PIPE4 = PIPE3_V2 + [BOTTLE]
PIPE_COLLECT = [component for component in PIPE4 if component not in (VLA2, STOP, APPROACH2)]
R1216 = f"{RUNS}/v4_admit_1216/REPORT.md"
V4_NOTE = ("v3 + pour targets from live perception (pour_gate pour_targets=perception), with the retrained policy v2. "
           "Admitted on the gate numbers: fresh 4300-4349 50/50, impact reruns 4100-4149 49/50 (4127) and 0-49 50/50. "
           "DEPLOYED (user 2026-12-19; registry/DEPLOYED.json). Slot cards still Review: draft (skill-lint --admit "
           "open).")


def retrain_nodes():
    """2026-12-16/17: retrained 150k weights (policy v2) on the v3 benchmarks, and v4 admission with them."""
    k4127 = {"4127": "kinematic limit (unreachable)"}
    v3_fresh = ev("r1216_v3_fresh", "v3 graph with policy v2, M5 fresh seeds rerun", "4250-4299", 50, 50, True,
                  ">= v3 with policy v1 (50/50)", R1216, PIPE3_V2,
                  labeled={s: "recovered" for s in ("4252", "4256", "4282")})
    v3_imp_c = ev("r1216_v3_imp_c", "v3 graph with policy v2, stop benchmark (M1-5 C seeds)", "4100-4149", 50, 49,
                  True, ">= v3 with policy v1 (49/50)", R1216, PIPE3_V2, labeled=k4127)
    v3_imp_b = ev("r1216_v3_imp_b", "v3 graph with policy v2, policy benchmark (seeds 0-49)", "0-49", 50, 50, True,
                  ">= v3 with policy v1 (50/50)", R1216, PIPE3_V2)
    v4_fresh = ev("r1216_v4_fresh", "v4 (perceived pour targets), fresh seeds", "4300-4349", 50, 50, True, ADMIT,
                  R1216, PIPE4, labeled={"4343": "recovered"}, bottle_xy_err_max_mm=4.23)
    v4_imp_c = ev("r1216_v4_imp_c", "v4 impact rerun of the stop benchmark (M1-5 C seeds)", "4100-4149", 50, 49,
                  True, ADMIT, R1216, PIPE4, labeled=k4127)
    v4_imp_b = ev("r1216_v4_imp_b", "v4 impact rerun of the policy benchmark (seeds 0-49)", "0-49", 50, 50, True,
                  ADMIT, R1216, PIPE4)
    pour_check = ev("r1216_pour_check", "offline perceived vs GT pour waypoints, 20 capture seeds (GT table frame)",
                    "20 capture seeds", 20, 20, True, "pick/pour/place waypoint error within the skill tolerance",
                    R1216, [PERC2], max_mm={"pick": 4.632, "pour": 0.281, "place": 2.087})
    V4_EXTRA.update({BOTTLE: [pour_check, v4_fresh, v4_imp_c, v4_imp_b]})
    return [
        node(VLA2, "policy", "admitted", {"vla_hybrid": True, "vla_hold": "right", "vla_segment_steps": 400},
             [v3_fresh, v3_imp_c, v3_imp_b],
             "FluxVLA GR00T N1.7 150k, retrained 2026-12-07..16 with the v1 recipe (sim0519 data, b32x1, final loss "
             "0.0028); served on .185:3333. Same results as v1 on the three v3 benchmarks.",
             artifact={"server": "192.168.32.185:3333", "checkpoint": VLA2_CKPT, "md5": VLA2_MD5}),
        node("pipeline.pour_water.v4", "pipeline", "admitted", COND, [v4_fresh, v4_imp_c, v4_imp_b], V4_NOTE,
             components=PIPE4),
        graph_node(4, "admitted", [v4_fresh], V4_NOTE + " The runs used this file with the policy id v1 (only "
                   "difference)."),
    ]


V4_EXTRA = {}


def m5_nodes():
    """M5: the LLM-proposed edit (live5: approach_pick clear_m 0.01, no fallback), after the gate with kinematics.
    Admitted 2026-11-23 17:25 after the Registry.impact reruns (policy 0-49 50/50, stop 4100-4149 49/50)."""
    if not (GRAPH_DIR / "graph_pour_water_v3.json").exists():
        return []
    fresh = ev("m5_fresh_llm", "M5 LLM graph (v3) deployable, fresh seeds", "4250-4299", 50, 50, True, ADMIT, M5, PIPE3,
               labeled={"4252": "recovered (mug_near_mat)", "4275": "recovered (mug_near_mat)",
                        "4288": "recovered (mug_near_mat)"})
    bench = ev("m5b_llm001", "M5 approach bench, no VLA, 36 seeds mug yaw >= 28 deg", "36 seeds (m4 REPORT.md)", 36, 35,
               True, "0 knock-over / 0 shift; reach except kinematic-limit seeds; = gate prediction", M5,
               [APPROACH2, MOTION, PERC2], labeled={"4127": "kinematic limit (unreachable)"})
    imp_c = ev("m5_imp_c_llm", "M5 impact rerun of the stop benchmark (M1-5 C seeds), graph v3", "4100-4149", 50, 49,
               True, ADMIT, M5, PIPE3, labeled={"4127": "kinematic limit (unreachable)",
                                                "4115": "VLA weak grasp again, recovered this time (failed under v2)"})
    imp_b = ev("m5_imp_b_llm", "M5 impact rerun of the policy benchmark (seeds 0-49), graph v3", "0-49", 50, 50, True,
               ADMIT, M5, PIPE3)
    M5_EXTRA.update({VLA: [imp_b], STOP: [imp_c]})
    return [
        node(APPROACH2, "motion", "admitted", {}, [bench, fresh],
             "LLM-proposed (M5 live5, GPT-6.2-Sol, 3rd call with kinematics-gate feedback; original id "
             "motion.approach.clear_path_10mm.v1): approach from above at approach z + 0.01 m, no fallback. "
             "Admitted with the impact reruns recorded on the pipeline v3 node.",
             artifact={"code": "openarm_agent/runtime/robo_api.py clear_path", "graph_args": {"clear_m": 0.01},
                       "proposal": "runs/m5_asl/live5/proposal.json"}),
        node("pipeline.pour_water.v3", "pipeline", "admitted", COND, [fresh, imp_c, imp_b],
             "Pipeline v1 + motion.approach_clear.v2 (graph v3, LLM-proposed). Deployed 2026-11-23 18:28 .. 2026-12-19, replaced by v4.", components=PIPE3),
        graph_node(3, "admitted", [fresh], "LLM-proposed graph (M5 live5): v1 + approach_pick clear_m 0.01. "
                   "Fresh seeds ran as graph.pour_water.llm_m5 (component id renamed for the registry only); "
                   "the impact reruns ran this file."),
    ]
  # Registry.impact(motion.approach_clear.v1) reruns, on those nodes


def m4_nodes():
    if not (GRAPH_DIR / "graph_pour_water_v2.json").exists():
        return []
    return [
        node(APPROACH, "motion", M4_STATUS[APPROACH], {}, M4_EVIDENCE[APPROACH],
             "Pick approach from above: after the usual look-back to idle, up to approach z + 0.03 m, over the approach pose "
             "in its orientation, then a vertical descent; on a proprio miss (FK > 10 mm / 5 deg) the graph falls back to "
             "the v1 straight line from idle; "
             "same approach pose (VLA start) as motion.skills.v1. "
             "Fixes the thumb sweeping across the mug rim at mug yaw ~39-45 deg (M1-5 4111, M3 4151, 4180).",
             artifact={"code": "openarm_agent/runtime/robo_api.py clear_path", "graph_args": {"clear_m": 0.03, "fallback": "approach_pick_direct"}}),
        node("pipeline.pour_water.v2", "pipeline", M4_STATUS["pipeline.pour_water.v2"], COND,
             M4_EVIDENCE["pipeline.pour_water.v2"], "Pipeline v1 + motion.approach_clear.v1 (graph v2).",
             components=PIPE2),
        graph_node(2, M4_STATUS["graph.pour_water.v2"], M4_EVIDENCE["graph.pour_water.v2"],
                   "Graph v1 with the pick approach from above (motion.approach_clear.v1), look_back false."),
    ]


# Structured evidence of the recovery records (legacy evidence stays as is).
RECOVERY_EVIDENCE = {
    "recover.mug_near_mat.v1": [
        ev("p4b_verify", "P4 verify, inject mug_near_mat", "3110-3129", 20, 16, False, ">= 90 %", None,
           [BASE1, OPEN, PERC1] + GT_V),
        *per_grasp("r3f_new_v2", "R3-F v2, inject mug_near_mat", "3450-3499", 50, 50, ADMIT, R3F, [MEASURE, PERC2] + GT_V),
        ev("m13_dep_base", "M1-3 deploy verifiers", "3550-3599", 50, 49, True, ADMIT, M13, [BASE2, MEASURE, PERC2] + DEP_V,
           labeled={"3569": "kinematic limit"}),
        ev("m13_dep_r2", "M1-3 deploy verifiers", "3550-3599", 50, 49, True, ADMIT, M13, [R2_2, MEASURE, PERC2] + DEP_V,
           labeled={"3569": "kinematic limit"})],
    "recover.mug_on_table.v4": [
        ev("m14_diag_base", "M1-4 diagnose, inject mug_on_table", "3600-3649", 50, 50, True, ">= 45/50 per grasp", M14,
           [BASE2, MEASURE, PERC2] + DEP_V),
        ev("m14_diag_r2", "M1-4 diagnose, inject mug_on_table", "3600-3649", 50, 50, True, ">= 45/50 per grasp", M14,
           [R2_2, MEASURE, PERC2] + DEP_V),
        ev("m14_fresh_base", "M1-4 fresh, inject mug_on_table", "3650-3699", 50, 47, True, ">= 45/50 per grasp", M14,
           [BASE2, MEASURE, PERC2] + DEP_V, labeled={"3685": "kinematic limit", "3678": "base grasp range at yaw 40.6 deg"}),
        ev("m14_fresh_r2", "M1-4 fresh, inject mug_on_table", "3650-3699", 50, 48, True, ">= 45/50 per grasp", M14,
           [R2_2, MEASURE, PERC2] + DEP_V, labeled={"3685": "kinematic limit"})],
    "recover.bottle_knocked.v1": [ev("give_ups", "independent LLM give-ups", "hybrid:15,21", 2, 2, True,
                                     ">= 2 agreeing give-ups", None, [])],
    "recover.mug_tipped.v1": [ev("give_ups", "independent LLM give-ups", "hybrid:39,40", 2, 2, True,
                                 ">= 2 agreeing give-ups", None, [])],
}


def recovery_nodes():
    out = []
    source = LIB if LIB.exists() else AGENT / "openarm_agent/tests/fixtures/lib_base_m15.json"
    for s in json.loads(source.read_text())["skills"]:
        legacy = s["evidence"]
        if legacy.get("requires", "").startswith("repair.py "):
            legacy["requires"] = "recovery/" + legacy["requires"]
        evidence = RECOVERY_EVIDENCE.get(s["id"])
        if evidence is None and "verify_n" in legacy:
            evidence = [ev(f"verify:{s['id']}", "injected failure states", legacy["verify_seeds"], legacy["verify_n"],
                           legacy["verify_pass"], False, ">= 90 %", None, [])]
        out.append({"id": s["id"], "slot": f"recover.{s['trigger']}", "version": s["version"], "kind": "recovery",
                    "status": s["status"], "deployable": True, "config": {}, "artifact": {}, "evidence": evidence or [],
                    "note": s.get("note", ""), "trigger": s["trigger"], "impl": s["kind"], "steps": s.get("steps", []),
                    "code": s.get("code"), "origin": s.get("origin"), "legacy_evidence": legacy})
    return out


# Packing (Isaac Lab 3.0, Scene 0, right hand): the M2 simulated prior of the Q-Latch pick and the tray place.
# Numbers from docs/milestones/packing/PLAN.md (runs under var/runs/packing/m2_sim_prior/<step>/); success = the pouch
# ends in the tray. Every run used the runner flags in PK_FLAGS; R6-R9 add a per-seed --pick_sweep.
PK_PLAN = "agents/openarm-agentbot/docs/milestones/packing/PLAN.md"
PK_GATE = ">= 95 % per pouch (Packing M3 gate), development seeds"
PK_STRESS = "stress sweep, no gate (maps the success region)"
PK_BUDGET = "M3b perception budget candidate: all episodes pass"
PK_PICK1, PK_PICK2, PK_PLACE = "pick.pouch.m2_qlatch.v1", "pick.pouch.m2_qlatch.v2", "place.tray.v1"
PK_FLAGS = "--pinch_dwell --motion_select --paced --place_clearance --place_carry"


def tray_gate(shift_mm):
    return ("motion_select keeps the five fingertips >= 5 mm from the perceived tray wall over descent and pinch; else it moves the "
            f"grasp along the bag in 4 mm steps, up to {shift_mm} mm, then turns it by 10 deg and moves it (larger turns are moved only "
            "when nothing else keeps 2 mm); the place moves back by the same shift (verify/packing_reach.py, runtime/motion_variants.py)")


QLATCH_PICK = {"phase": "right_m2_qlatch_pinch (gr00t_script SKILLS, IsaacLab 1c38b4d, unmodified)",
               "target_rel_pose": {"pos_m": [-0.08964, 0.00607, 0.14633], "euler_xyz_deg": [-104.329, 35.918, -8.3]},
               "pre_target_dz_m": 0.01, "approach_dz_m": 0.12, "leave_dz_m": 0.08,
               "pinch": "pouch_pinch(t): index 1.6 t, middle / ring / pinky 1.6, thumb pitch 0.58 t, thumb yaw 1.0; "
                        "open pattern t 0.31",
               "runner_flags": PK_FLAGS}
PK_R10 = "agents/openarm-agentbot/var/runs/packing/m3_skills/m3a_graph/analyze_round.py"
PK_R10_NOM = ev("packing_r10_nominal", "R10 graph v1, nominal (no fault), DR on", "3020-3039", 20, 20, True, PK_GATE,
                PK_PLAN, [PK_PICK2, PK_PLACE, "graph.collect.packing.v1"], checks_fired=0, hold_min_mm=42.9,
                carry_max_mm=3.3, tray_max_mm=27.2)
PK_R10B = ev("packing_r10b", "R10b graph v1, fault injection (pick miss 4, drop over the table 4, drop over the tray 3, "
             "place 15 cm off 4; drops at release speed)", "3200-3233", 15, 15, True,
             "every fault detected by its check and recovered", PK_PLAN, [PK_PICK2, PK_PLACE, "graph.collect.packing.v1"],
             drop_detect_steps="17-18")
PK_R10A = ev("packing_r10a", "R10a graph v1, first fault injection (instant full open for drops)", "3100-3135", 12, 10,
             False, "every fault detected by its check and recovered", PK_PLAN,
             [PK_PICK2, PK_PLACE, "graph.collect.packing.v1"],
             failures="3112 / 3113: the instant open threw the pouch off the table (injection artifact; fixed in R10b); "
                      "3121: FEM diverged (run stopped; now one failed episode)")
PACKING_NODES = [
    node(PK_PICK1, "grasp", "retired", {**QLATCH_PICK, "pinch_t": 0.53}, [
        ev("packing_m2_3c", "Packing M2.3c nominal pick + place, DR on", "2000-2059", 60, 60, True, PK_GATE, PK_PLAN,
           [PK_PLACE]),
        ev("packing_r6", "R6 pick tolerance: Latin hypercube, pouch-frame dx, dy +-15 mm, dz -6..+12 mm, hand-axis "
           "roll / pitch / yaw +-10 deg, pinch t 0.53 +- 0.05", "2060-2099", 40, 23, False, PK_STRESS, PK_PLAN,
           [PK_PLACE], failures="no lift 11 (5 early slips + 6 pose misses), drop 6 (all pinch t <= 0.508)")],
        note="Collector pinch t 0.53. Retired by v2: under pose error the pinch slipped (R6: 6 drops and 5 early "
             "slips, all fixed at t 0.56 in R7, 0 regressions)."),
    node(PK_PICK2, "grasp", "admitted",
         {**QLATCH_PICK, "pinch_t": 0.56,
          "pinch_t_source": "collector 0.53 + dclose 0.03 through --pick_sweep (an agentbot override in M3)",
          "pinch_window": "index-tip start <= 14 mm above the table at the close onset (nominal ~3 mm)",
          "tray_gate": tray_gate(16)}, [
        ev("packing_m2_3d", "Packing M2.3d nominal pick + place, fresh seeds, DR on", "2100-2139", 40, 40, True,
           PK_GATE, PK_PLAN, [PK_PLACE]),
        ev("packing_r7", "R7: R6's pose deltas at pinch t 0.56 (paired with R6)", "2060-2099", 40, 34, False,
           PK_STRESS, PK_PLAN, [PK_PLACE],
           failures="5 clean misses (index-tip start 16-27 mm above the table), 2085 partial pinch (low start)"),
        ev("packing_r8", "R8: R6's pose deltas x 0.5 (dx, dy <= 7.5 mm, dz -3..+6 mm, hand-axis rotations <= 5 deg)",
           "2060-2099", 40, 40, True, PK_BUDGET, PK_PLAN, [PK_PLACE]),
        ev("packing_r9", "R9: perceived-pouch-pose error, planar (pouch frame dx, dy +-15 mm, yaw +-10 deg)",
           "2060-2099", 40, 40, True, PK_BUDGET, PK_PLAN, [PK_PLACE], tip_start_mm="0.1-5.5"), PK_R10_NOM],
        note="Pinch t 0.56. Success is set by the index-tip start height at the close onset: <= 14 mm above the "
             "table pinches, 16-27 mm closes over the pouch (R8 pinch window). Hand-axis yaw swings the tip like a "
             "pendulum (-1 deg: +1.87 mm up); a planar pouch-pose error keeps the tip height (R9)."),
    node(PK_PLACE, "place", "admitted",
         {"phase": "right_tray_m2_qlatch_place (gr00t_script SKILLS)", "pouch": "m2_qlatch",
          "target_rel_pose_plate": {"pos_m": [-0.08493, 0.00423, 0.16915], "euler_xyz_deg": [-104.329, 35.918, -8.3]},
          "approach_dz_m": 0.05, "approach_min_dz_m": 0.04, "leave_dz_m": 0.15, "carry_min_dz_m": 0.08,
          "carry_hold_steps": 30, "pace": {"max_step_m": 0.005, "max_step_deg": 3.0}, "runner_flags": PK_FLAGS}, [
        ev("packing_m2_3c", "Packing M2.3c nominal pick + place, DR on", "2000-2059", 60, 60, True, PK_GATE, PK_PLAN,
           [PK_PICK1], crossing_min_mm=41.5, final_cheb_max_mm=32.8),
        ev("packing_m2_3d", "Packing M2.3d nominal pick + place, fresh seeds, DR on", "2100-2139", 40, 40, True,
           PK_GATE, PK_PLAN, [PK_PICK2], crossing_min_mm=46.2, final_cheb_median_mm=10.6)],
        note="Carry >= 8 cm above the place target with a 30-step hold, then a vertical descent; the DR approach "
             "offset is floored at 4 cm above the target; paced at <= 5 mm / 3 deg per step (M2.3c). Fixes M2.3b's "
             "2017: the hanging pouch crossed <= 9 mm over the 20 mm wall, slipped and flopped out."),
]


# Packing M3a: the execution graph on simulator poses (geometry iteration; M3b swaps the pose source for perception).
PK_GRAPH = "graph.collect.packing.v1"
PK_POSE_GT = "perception.pouch_sim_gt.v0"
PK_V_LIFT, PK_V_CARRY, PK_V_TRAY = ("verifier.pouch_lift_gt.v0", "verifier.pouch_carry_gt.v0",
                                    "verifier.pouch_in_tray_gt.v0")
PK_SIG = "agents/openarm-agentbot/var/runs/packing/m3_skills/m3a_graph/offline/check_signals.py"
PK_SIG_GATE = "offline on the 260 M2.3c-R9 traces: no success flagged, every failure flagged by its check"
PACKING_M3A_NODES = [
    node(PK_POSE_GT, "perception", "admitted",
         {"pouch": "target_pouch_pose: FEM node centroid + planar PCA yaw (short axis toward +x)",
          "tray": "plate_pose: floor slab centre"}, [],
         "Simulator truth for M3a (geometry iteration). A graph that uses it is not deployable; M3b replaces it "
         "with the perceived pose (SAM3 + head depth).", deployable=False),
    node(PK_V_LIFT, "verifier", "candidate", {"wrist_rise_m": 0.05, "min_pouch_rise_m": 0.010, "pose": PK_POSE_GT},
         [ev("packing_m3a_offline", "hold signal on the M2.3c-R9 traces", "2000-2139", 260, 260, True, PK_SIG_GATE,
             PK_SIG, [PK_PICK1, PK_PICK2], successes_min_mm=18.5, no_lift_max_mm=0.0), PK_R10_NOM, PK_R10B],
         "Pouch-centroid rise when the wrist is 5 cm above its height at the close plateau. Finger joints give no "
         "hold signal in simulation (they track the command within ~1e-3 rad whether the pouch is held or not).",
         deployable=False),
    node(PK_V_CARRY, "verifier", "candidate", {"growth_m": 0.030, "steps": 3,
                                                "window": "hold check -> end of the carry hold (descent excluded)",
                                                "pose": PK_POSE_GT},
         [ev("packing_m3a_offline", "carry signal on the M2.3c-R9 traces that passed the hold check", "2000-2139",
             243, 243, True, PK_SIG_GATE, PK_SIG, [PK_PICK1, PK_PICK2, PK_PLACE], successes_max_mm=11.6,
             drops_min_mm=60.9), PK_R10_NOM, PK_R10B],
         "Growth of the wrist-pouch height difference since the hold check.", deployable=False),
    node(PK_V_TRAY, "verifier", "candidate", {"inner_half_m": 0.0605, "max_height_m": 0.05,
                                               "settle": "< 1 mm over 5 steps, wait <= 30", "pose": PK_POSE_GT},
         [ev("packing_m3a_offline", "tray signal at the end of the place leave, M2.3c-R9 traces", "2000-2139",
             260, 260, True, PK_SIG_GATE, PK_SIG, [PK_PLACE], successes_max_mm=41.9, failures_min_mm=77.4),
          PK_R10_NOM, PK_R10B],
         "task_done's 'placed' terms (pouch centroid inside the tray opening, 0-50 mm above the floor) once settled.",
         deployable=False),
]


# Packing M3b: the same graph on the head camera (perception/pouch.py PouchPerception; graph v2, deployable).
PK_GRAPH2 = "graph.collect.packing.v2"
PK_POSE_P = "perception.pouch_sam3.v1"
PK_V_LIFT_P, PK_V_CARRY_P, PK_V_TRAY_P = "verifier.pouch_lift.v1", "verifier.pouch_carry.v1", "verifier.pouch_in_tray.v1"
PK_M3B = "agents/openarm-agentbot/var/runs/packing/m3_skills/m3b_perception/replay_perception.py"
PK_R11 = ev("packing_r11", "R11 graph v2 on the head camera, DR on: nominal 3400-3411 + pick miss 3420-3423 + place "
            "15 cm off 3430-3432", "3400-3432", 19, 18, True, PK_GATE, PK_PLAN,
            [PK_PICK2, PK_PLACE, PK_GRAPH2, PK_POSE_P], nominal="12/12", wrong_decisions=2,
            plan_xy_err_mm="median 8.7, max 16.7",
            failures="3431: the misplaced bag landed against another bag and was not found again (end_lost)")
PK_REPLAY = ev("packing_m3b_replay", "PouchPerception replayed on the M3a data-1 / data-2 head snapshots vs simulator "
               "poses", "3200-3333", 30, 30, True, "planar error within the +-15 mm budget at the first plan",
               PK_M3B, [PK_POSE_P], plan_xy_err_mm="median 6.1, max 16.5", carry_false_drops="0/128")
PK_M3B_RUNS = "runs/packing/m3_skills/m3b_perception"
PK_ADM = ev("packing_m3b_admission", "M3b admission: graph v2 on the head camera, fresh seeds never used for tuning, "
            "DR on, code frozen after R11", "9000-9049", 50, 50, True, ">= 48/50 per pouch (Packing M3 admission)",
            f"{PK_M3B_RUNS}/admission/SUMMARY.md", [PK_PICK2, PK_PLACE, PK_GRAPH2, PK_POSE_P],
            wrong_decisions=0, plan_xy_err_mm="median 6.4, max 13.2", steps_median=647)
PK_R12 = ev("packing_r12_round2", "R12 fault round on the head camera (after the admission run, same code): pick miss "
            "3450-3452, drop over the table 3460-3462, drop over the tray 3470-3471, place 15 cm off 3480-3481",
            "3450-3481", 10, 9, False, "every fault recovered", f"{PK_M3B_RUNS}/round2/SUMMARY.md",
            [PK_PICK2, PK_PLACE, PK_GRAPH2, PK_POSE_P],
            failures="3480: the misplaced Q-Latch slid half under the cable-tie bag; its visible part (46 x 77 mm) "
                     "lay 56 mm from the tie bag's first-look place and was discarded as that bag (fixed: "
                     "other-bag-seen rule)",
            carry_drops_caught="1/3 by the carry check; 3461 (crumpled, 49 x 60 mm) and 3462 (under the arm) by the "
                               "tray gate, then re-picked")
PK_RULES = ev("packing_m3b_rules_offline", "shipped vs R12 perception rules on 890 cached development head views "
              "(R10b data-1 / data-2, R11, R12, confirm)", "3200-3481", 890, 890, True,
              "no decision or plan pose changes outside the 3480 failure", f"{PK_M3B_RUNS}/eval_rules.py", [PK_POSE_P],
              changed="3480 only (home / tray gate: not found -> outside; re-plan: found)",
              carry_loose_rejected="loose size in the carry check: 1 false drop on data-2 at k=2")
PK_ADM_REPLAY = ev("packing_m3b_admission_replay", "R12 perception rules replayed on the admission head views (no "
                   "tuning: equivalence check of the post-admission change)", "9000-9049", 50, 50, True,
                   "every admission decision and plan pose unchanged", f"{PK_M3B_RUNS}/eval_rules.py", [PK_POSE_P],
                   views=580, decisions_changed=0, carry_loose_false_drops=2)
PK_CONF = ev("packing_r12_confirm", "R12 fixes (other-bag-seen rule, table extent, thin-SVD table fit) on the failed "
             "seeds 3480 and 3420", "3420,3480", 2, 2, True, "both recovered", f"{PK_M3B_RUNS}/confirm1/SUMMARY.md",
             [PK_PICK2, PK_PLACE, PK_GRAPH2, PK_POSE_P],
             note="3480: re-picked from a 22.8 mm estimate of the half-covered bag, placed 27.0 mm from the centre")
PK_M3S = "runs/packing/m3_skills"
PK_POSE_P2 = "perception.pouch_sam3.v2"
PK_V_IN_HAND = "verifier.pouch_in_hand.v1"
PK_GRAPHS4 = ["graph.collect.packing.sata_cable.v4", "graph.collect.packing.tie_bag.v4"]
PK_GRAPHS3 = ["graph.collect.packing.v3", "graph.collect.packing.sata_cable.v3", "graph.collect.packing.tie_bag.v3"]
PK_V3_ADM = ev("packing_v3_admission", "graph v3 (head D435i + right wrist D405, both with sensor noise), 50 fresh seeds "
               "per pouch, nominal, DR on, code frozen", "9500-9649", 150, 150, False,
               ">= 48/50 per pouch, every decision right", f"{PK_M3S}/pouch_admission_v3/SUMMARY.md",
               [PK_V_IN_HAND, *PK_GRAPHS3],
               per_pouch="Q-Latch, SATA and tie bag 50/50 each (success gate met), one episode each with a wrong decision "
                         "(decision clause not met)",
               wrist="no wrong answer in 306 looks: hold Q-Latch 50, SATA 51 in_hand, tie bag 29 in_hand + 23 unsure; "
                     "carry Q-Latch 50, SATA 49, tie bag 40 in_hand, 1 + 12 unsure, 1 empty (a real drop); the head camera "
                     "alone read 2 held Q-Latch bags as missed",
               plan_xy_err_mm="median 7.9 / 8.2 / 6.6, max 22.7 / 32.5 / 30.1",
               failures="all at the tray gate on the head camera, bag in the tray read as outside: Q-Latch 9536 (the bag "
                        "leans on the wall: tray mask 113 x 137 mm, 17 mm off; estimate 18.6 mm up against the 15 mm "
                        "cap) -> repick lost; SATA 9583 (the bag lies across the tray: mask 58 x 118 mm, 26 mm off) "
                        "twice; tie bag 9649 once, re-picked and placed")
PK_TRAY_OLD = ("2200-2219,2300-2319,3200-3203,3210-3213,3220-3222,3230-3233,3300-3303,3310-3313,3320-3322,3330-3333,"
               "3400-3411,3420-3423,3430-3432,3450-3452,3460-3462,3470-3471,3480-3481,3600-3607,3620-3621,3630-3631,"
               "3640-3641,3650-3651,3700-3707,3720-3721,3730-3731,3740-3741,3750-3751,9000-9049,9100-9299")
PK_V3_TRAY = ev("packing_v3_tray_offline", "the tray gate errors of packing_v3_admission fixed offline: a tray that does "
                "not measure its full size (100-130 mm) is replaced by the plan look's tray for every pouch, and Q-Latch "
                "gets the 40 mm height cap inside the tray; every cached head view",
                PK_TRAY_OLD + ",9500-9649", 6554, 6554, True,
                "reproduces the wrong decisions, then fixes them with no other change",
                f"{PK_M3S}/pouch_admission_v3/replay_fix.sh", [PK_POSE_P, PK_POSE_P2],
                changed="12 views, all fixes: 10 of the 1,764 of packing_v3_admission (9504, 9536, 9583, 9624, 9649), 2 of the "
                        "4,790 older ones (3220 home, 3310 tray gate: not found -> in_tray); bags really outside the tray "
                        "still read outside",
                tray="a whole tray measures 111-130 mm in all 389 plan looks, centre error <= 14.8 mm; other sizes were "
                     "up to 61 mm off")
PK_V3_CONF = ev("packing_v3_confirm", "the failed seeds of packing_v3_admission again with the tray fix and the other-bag "
                "rule, one env", "9536,9583,9649", 3, 3, True, "every decision right",
                f"{PK_M3S}/pouch_admission_v3r2/STATUS", [PK_POSE_P, PK_POSE_P2, PK_V_IN_HAND, *PK_GRAPHS3],
                result="each placed in the tray first time, but the bags landed elsewhere and the old tray rule reads these "
                       "views right too, so the runs do not test the fix. Round 1's failed views do, with 8 noise draws each: "
                       "old rule 0 of 24 right, new rule 24 of 24 (old_new_gate.py)")
PK_V3_ADM2 = ev("packing_v3_admission_r2", "round 2 with the tray fix and the other-bag rule by score alone; stopped after 21 "
                "Q-Latch episodes", "9650-9670", 21, 20, False, ">= 48/50 per pouch, every decision right",
                f"{PK_M3S}/pouch_admission_v3r2/STATUS", [PK_V_IN_HAND, PK_GRAPHS3[0]],
                wrong="9667: a held Q-Latch read as dropped twice. The pick had dragged the SATA bag aside, the arm cut it to "
                      "Q-Latch size, the head saw the 'target' on the table with score 0.84",
                lost="9663: the right hand hid the Q-Latch at the first look, no plan")
PK_V3_ADM3 = ev("packing_v3_admission_r3", "graph v3 with the tray fix and the other-bag rule limited to an untouched target; 50 "
                "fresh seeds per pouch, nominal, DR on, depth noise on both cameras, 4 worlds, Isaac Lab 3.0, code frozen",
                "9800-9949", 150, 149, True, ">= 48/50 per pouch, every decision right",
                f"{PK_M3S}/pouch_admission_v3r3/SUMMARY.md", [PK_V_IN_HAND, *PK_GRAPHS3, PK_POSE_P, PK_POSE_P2],
                per_pouch="Q-Latch 50/50, SATA 50/50, tie bag 49/50; no hold, carry or tray-gate decision against the simulator",
                wrist="no wrong answer in 303 looks: hold 133 in_hand, 17 unsure (tie bag), 3 empty (real misses); carry 133 "
                      "in_hand, 16 unsure, 1 empty (a real drop); the head camera alone read 2 held Q-Latch bags as missed "
                      "(9801, 9825)",
                plan_xy_err_mm="median 6.9 / 8.0 / 6.6, max 18.5 / 20.7 / 21.8",
                recovered="tie bag 9914 dropped during the carry, noticed, picked again and placed",
                lost="tie bag 9933, three picks closed on nothing and were read so: bag far right (y -326 mm) at +28 deg, right "
                     "joint1 at its limit, the hand stops 16 mm above the target; the offline preview of the two re-picks "
                     "called them reachable")
PK_V3_OTHER = ev("packing_v3_other_bag", "recorded hold and carry views of the 21 episodes of round 2 and of the fault seeds on "
                 "Isaac Lab 3.0 and 3.1, sensor noise drawn again; rule: the target seen within 25 mm of where it was planned",
                 "9650-9670,8010-8013,8110-8113,8210-8213", 606, 606, True,
                 "no held target read as gone, another bag in the hand noticed",
                 f"{PK_M3S}/pouch_admission_v3r3/replay_other_bag.py", [PK_V_IN_HAND],
                 result="606 looks with the target in the hand, 9667 included: all kept; 8012 (pick 6 cm off, the SATA bag in the "
                        "hand) caught at the hold check in both runs",
                 simulation="fired once, Isaac Lab 3.1, 4 worlds, 8012: SATA bag in the hand, the hold check said missed, the "
                            "regrasp placed the right bag; a rerun on 3.0 closed on nothing")
PK_L31 = "runs/packing/lab31_official"
PK_GAP_OFF = ev("packing_tray_gap_offline", "every recorded SATA pick of 15 runs with re-picks beside the tray (Isaac Lab 3.0 and 3.1) "
                "planned again with the tray gap; true gap = fingertips to the simulator's tray wall over "
                "descent and pinch", "8110-8121", 88, 88, True,
                "reproduces the fingertips on the tray wall, then no plan with a true gap under 2 mm",
                f"{PK_L31}/README.md", ["pick.pouch.sata_cable.v2"],
                result="true gap 0 mm: 21 picks before, 0 after; under 2 mm: 23 before, 0 after; 34 of 88 plans changed; select_motion "
                       "0.13 s median, 7.3 s at most",
                admission_data="306 picks of rounds 1 and 3 (9500-9649, 9800-9949): 6 plans changed, true gap 0 mm 4 before, 3 after "
                               "(the perceived tray was off or no other grasp in reach)")
PK_SHIFT = ev("packing_sata_shift_sweep", "SATA bag lying flat, first pick forced to a grasp moved along the bag and / or turned, 8 grasps x "
              "3 seeds, Isaac Lab 3.1, 4 worlds", "8110,8112,8114,8115,8117-8119,8121", 24, 11, False,
              "comparison: the bag turns <= 15 deg in the hand from the lift to the release (no admission gate)",
              f"{PK_L31}/README.md", ["pick.pouch.sata_cable.v2"],
              turn_deg="moved 24 mm: 4-10; moved 28 mm: 6-23; turned 10 deg and moved 24 / 28 mm: 4-22 / 7-26; turned 20 deg only: 4-11; "
                       "turned 20-30 deg and moved 16-24 mm: 17-107 (all 9 over 15)",
              used="order of select_motion: move first, then turn by 10 deg and move; larger turns are moved only when nothing else keeps 2 mm")
PK_RIM_OFF = ev("packing_rim_band_offline", "recorded SATA and tie-bag views from home, the tray gate and re-plans with the old (35 mm) and new "
                "(half the bag's length + 20 mm) band around the tray", "5100-5103,5110-5113,5120-5121,5200-5203,5210-5213,5220-5221,6130-6131,6140-6143,6150,"
                "6230-6231,6240-6243,6250,8110-8121,8210-8213,9550-9649,9850-9949",
                820, 820, True, "8114 found, no right decision lost", f"{PK_L31}/README.md", [PK_POSE_P2],
                changed="3 episodes: 8114 and 6141 (bag leaning on the outside of the wall, 16-19 mm up) now found, 5100 only more candidates")
PK_GAP_SIM = ev("packing_tray_gap_sim", "SATA bag, final code, Isaac Lab 3.1, 4 worlds: 8110-8113 with a pick miss / drop faults, 8114-8121 with "
                "a drop on the way to the tray", "8110-8121", 12, 12, True, "every fault recovered", f"{PK_L31}/README.md",
                ["pick.pouch.sata_cable.v2", PK_GRAPHS3[1], PK_POSE_P2],
                before="the same faults without the tray gap, 3 re-picks: all on the tray wall, one slipped",
                turn_deg="12 picks measured from the lift to the release: 5.7 at most")
PK_EARLY = "runs/packing/lab31_early/README.md"
PK_SLIP_SATA = ev("packing_sata_early_slide_offline", "the 50 SATA picks of packing_v3_admission_lab31 replayed without robot and cameras "
                  "(same soft bag, pads on their recorded paths), closure t 0.565 against 0.53", "6350-6399", 50, 50, True,
                  "reproduces the early slides, then no bag slides more than 15 mm before the release", PK_EARLY, ["pick.pouch.sata_cable.v3"],
                  slide_mm="median 3.3, p90 11.1, max 39.6, 3 over 25 -> median 1.3, p90 2.3, max 5.9",
                  window="t 0.515-0.545 holds the 12 worst picks (<= 6.8 mm); 0.555 still 37 mm, 0.495 up to 86 mm")
PK_SLIP_SEEDS_SATA = ev("packing_sata_early_slide_sim", "the SATA picks that slid most in packing_v3_admission_lab31 again with closure 0.53, "
                        "Isaac Lab 3.1, 4 worlds", "6363,6366,6378,6381,6382,6387,6392,6398", 8, 8, True,
                        "no bag slides more than 15 mm before the release", PK_EARLY, ["pick.pouch.sata_cable.v3"],
                        slide_mm="6382 64.7 -> 1.8, 6366 36.5 -> 5.9, 6387 32.2 -> 2.4, 6378 29.3 -> 2.0; the others 6.6-16.7 -> 1.3-2.5")
PK_LEAN_OFF = ev("packing_sata_lean_offline", "a dropped SATA bag with one end on the tray wall: the 4 recorded second picks replayed without robot "
                 "and cameras (same soft bag dropped onto the wall, pads on their recorded paths), planned at the flat height and at the height "
                 "from the perceived bag and tray", "8112,8118,8121", 4, 4, True,
                 "reproduces 8121, then no bag slides more than 15 mm, also with the height 3 mm off", PK_EARLY,
                 ["pick.pouch.sata_cable.v3", PK_POSE_P2],
                 flat="8121 slides 64 mm and turns 174 deg (simulator 44 mm, 86 deg); the other three hold, 3-7 mm",
                 at_height="hand 7.9-13.9 mm higher: max slide 5.2 mm, max turn 5 deg; height 3 mm off: 4.6 mm, 15 deg",
                 window="hand 6-16 mm higher holds all four; 18 mm loses 8121",
                 flat_bag="a flat bag with the hand 5 mm too high: 2 of 20 over 25 mm; 9 mm: 15 of 20",
                 height_error_mm="19 of 282 recorded picks have the wall under the coil, 9.6-15.9 mm up in the simulator: rule on the camera estimate -0.4 to +2.4",
                 admission="0 mm on the 50 SATA picks of packing_v4_admission_lab31: their plans do not change")
PK_LEAN_SIM = ev("packing_sata_lean_sim", "SATA bag with the height of a leaning bag, Isaac Lab 3.1, 4 worlds: 8110-8113 with a pick miss / drop faults, "
                 "8114-8121 with a drop on the way to the tray, 8130-8149 with the hand opened 48-53 steps after the lift, so that the bag can land on "
                 "the tray wall", "8110-8121,8130-8149", 32, 31, False, "every fault recovered", PK_EARLY,
                 ["pick.pouch.sata_cable.v3", PK_POSE_P2, PK_GRAPHS4[0]],
                 leaning="4 re-picks of a leaning bag (8112, 8132, 8138, 8144), hand 10.3-13.6 mm higher: none lost, slide 1.5-4.3 mm, turn 2-4 deg",
                 before="same grasp at the flat height, 8110-8121 and 8142-8149: 19/20, 4 leaning bags, slide 4.5, 5.4, 18.6 (8144, now 3.4) and "
                        "44.4 mm (8121, lost)",
                 failure="8146: the bag fell onto the tie bag; SAM3 segments both as one 73 x 146 mm instance, no size test passes -> not found "
                         "(known limit of perception.pouch_sam3, not the grasp)")
PK_SLIP_TIE = ev("packing_tie_early_slide_offline", "the 50 tie-bag picks of packing_v3_admission_lab31 replayed without robot and cameras "
                 "(same soft bag, pads on their recorded paths), old and new hand pose", "6400-6449", 50, 50, True,
                 "reproduces the early slides, then the film moves less than 15 mm between the pads in every pick", PK_EARLY,
                 ["pick.pouch.tie_bag.v2"],
                 film_slip_mm="median 7.1, p90 60.8, 13 over 15 -> median 5.4, p90 8.2, max 13.2",
                 film_to_edge_mm="held film to the nearest long edge: median 6.1 -> 24.3",
                 bag_moved_over_25_mm="5 -> 2 (25.3 and 25.5: the free end of the sheet swings)",
                 window="2 mm up with 4, 8 or 12 deg roll: 50 of 50 held after the lift; 0, 3 and 4 mm up with 8 deg: 1-2 not held")
PK_SLIP_SEEDS_TIE = ev("packing_tie_early_slide_sim", "the tie-bag picks that slid most in packing_v3_admission_lab31 again with the new hand "
                       "pose, Isaac Lab 3.1, 4 worlds", "6409,6417,6427,6429,6430,6432,6447,6449", 8, 8, True,
                       "no bag moves more than 25 mm in the hand before the release", PK_EARLY, ["pick.pouch.tie_bag.v2"])
PK_PICKS31 = [PK_PICK2, "pick.pouch.sata_cable.v2", "pick.pouch.tie_bag.v1"]
PK_V3_ADM31 = ev("packing_v3_admission_lab31", "graph v3 with the tray gap (grasp moved along the bag) and the wider band around the tray; 50 "
                 "fresh seeds per pouch, nominal, DR on, depth noise on both cameras, 4 worlds, Isaac Lab 3.1 (abcca013), code frozen",
                 "6300-6449", 150, 150, True, ">= 48/50 per pouch, every decision right",
                 f"{PK_M3S}/pouch_admission_lab31/SUMMARY.md", [PK_V_IN_HAND, *PK_GRAPHS3, PK_POSE_P, PK_POSE_P2, *PK_PICKS31],
                 per_pouch="50/50 each, all with the first pick; no hold, carry or tray-gate decision against the simulator",
                 wrist="hold 133 in_hand, 17 unsure (tie bag); carry 140 in_hand, 10 unsure; the head camera decided those",
                 plan_xy_err_mm="median 3.0 / 5.1 / 2.9, max 9.0 / 12.6 / 8.7",
                 grasps="145 of 150 not turned, not moved; SATA 6366 turned -20 deg and moved -28 mm, 6387 turned -10; tie bag 3 turned 20",
                 slip="9 bags slid > 25 mm in the closed hand before it opened (SATA 6366, 6378, 6382, 6387; tie bag 6409, 6429, "
                      "6430, 6432, 6447), all landed in the tray; 3 of 149 in packing_v3_admission_r3 (Fisher p 0.14)",
                 centre_mm="bag to tray centre: median 10.2, max 50.2 (tie bag 6442; the limit is 60.5)")
PK_V3_FLT31 = ev("packing_v3_faults_lab31", "admission code, Isaac Lab 3.1, 4 worlds, Q-Latch and tie bag: 2 nominal, first pick 6 cm beside the "
                 "bag, hand opened in the carry (SATA: packing_tray_gap_sim)", "8010-8013,8210-8213", 8, 8, True, "every fault recovered",
                 f"{PK_L31}/README.md", PK_GRAPHS3[::2],
                 seen_by="6 cm beside: Q-Latch missed at the hold check, tie bag held by its edge; hand opened: the carry check says "
                         "carried (arm in the way, wrist unsure), the tray gate says outside")
PK_V4_FLT31 = ev("packing_v4_faults_lab31", "graph v4 admission code (no height for a leaning bag yet), Isaac Lab 3.1, 4 worlds: 8110-8113 and "
                 "8210-8213 with 2 nominal, first pick 6 cm beside the bag, hand opened in the carry; 8114-8121 with a drop on the way to the tray",
                 "8110-8121,8210-8213", 16, 15, False, "every fault recovered", PK_EARLY,
                 ["pick.pouch.sata_cable.v3", "pick.pouch.tie_bag.v2", *PK_GRAPHS4],
                 failure="8121: the dropped SATA bag leaned on the tray wall, was pinched by its lower edge, turned 86 deg over the tray and fell "
                         "outside it; fixed by packing_sata_lean_offline / packing_sata_lean_sim")
PK_V4_ADM31 = ev("packing_v4_admission_lab31", "graph v4: the SATA and tie-bag picks that keep the bag until the release; 50 fresh seeds per "
                 "pouch, nominal, DR on, depth noise on both cameras, 4 worlds, Isaac Lab 3.1 (abcca013), code frozen", "6450-6549", 100, 100,
                 True, ">= 48/50 per pouch, every decision right", f"{PK_M3S}/pouch_admission_v4/SUMMARY.md",
                 [PK_V_IN_HAND, "pick.pouch.sata_cable.v3", "place.tray.sata_cable.v1", "pick.pouch.tie_bag.v2", "place.tray.tie_bag.v1",
                  PK_POSE_P, PK_POSE_P2, *PK_GRAPHS4],
                 per_pouch="50/50 each, all with the first pick; no hold, carry or tray-gate decision against the simulator",
                 slide_mm="SATA median 1.9, p90 3.1, max 4.1 (graph v3: 64.7); tie bag 3.5, 11.1, max 20.7 (44.0)",
                 over_25_mm="0 of 100 (graph v3 on 6350-6449: 9 of 100; Fisher p = 0.003)",
                 wrist="SATA: hold and carry 50 / 50 in_hand; tie bag: hold 31, carry 32 in_hand, the others unsure; the head camera decided those",
                 grasps="98 of 100 not turned, not moved; SATA 6483 moved -8 mm, 6484 turned 10 deg")
PACKING_M3B_NODES = [
    node(PK_POSE_P, "perception", "admitted",
         {"prompt": "smallest plastic bag (SAM3 segment_all) + visible footprint 50 x 81 mm +-10 / 14",
          "tray": "a tray mask that does not measure 100-130 mm (a bag lies across it or leans on its wall), or none: the "
                  "tray of the last plan look (a fixed fixture); 40 mm height cap inside the tray opening",
          "extrinsics": "table-plane refit of the nominal head camera pose (rig DR +-5 mm, +-1 deg)",
          "others": "an instance within 6 cm of a bag seen at the first look is that bag unless the bag itself is "
                    "seen elsewhere in the view (non-target size, footprint +-15 mm, score >= 0.2); the carry check "
                    "always excludes", "table_extent_m": {"x": [0.1314, 0.5886], "y": [-0.89, 0.89]},
          "loose_fallback": "25-70 x 45-110 mm"},
         [PK_REPLAY, PK_R11, PK_ADM, PK_R12, PK_RULES, PK_ADM_REPLAY, PK_CONF, PK_V3_TRAY, PK_V3_CONF, PK_V3_ADM3, PK_V3_ADM31],
         "Head RGB-D pouch / tray poses for planning; deployable (no simulator truth).", deployable=True),
    node(PK_V_LIFT_P, "verifier", "admitted", {"rule": "missed when the bag still lies within 5 cm of where it was planned"},
         [PK_R11, PK_ADM, PK_R12], "A missed bag hidden under the hand reads as held; the carry check then sees it on the table.",
         deployable=True),
    node(PK_V_CARRY_P, "verifier", "admitted", {"rule": "dropped when the bag lies on the table outside the tray in 2 "
                                                 "looks 15 steps apart (strict size only)"},
         [PK_REPLAY, PK_R11, PK_ADM, PK_R12, PK_RULES, PK_ADM_REPLAY],
         "The tray region is ignored while the bag hangs above it. Misses a bag that lands crumpled (strict size) or "
         "under the arm (R12 3461 / 3462: caught by the tray gate); a loose size here gave false drops offline.",
         deployable=True),
    node(PK_V_TRAY_P, "verifier", "admitted", {"rule": "in the tray when the bag lies inside the perceived tray opening; "
                                                "looked at from home"},
         [PK_R11, PK_ADM, PK_R12, PK_CONF], "From the place leave the arm hides the tray; the home view is clear.",
         deployable=True),
]


def packing_graph2_node():
    import hashlib

    path = GRAPH_DIR / "graph_collect_packing_v2.json"
    return node(PK_GRAPH2, "graph", "admitted", {}, [PK_R11, PK_ADM, PK_R12, PK_CONF],
                "M3b: graph v1's skills with every pose and check from the head camera; the tray gate looks from home; "
                "re-plans retreat to the rest pose first. Admission 50/50 on 9000-9049 (2026-12-09); card reviewed 2026-12-10.",
                deployable=True,
                artifact={"graph": f"registry/{path.name}", "md5": hashlib.md5(path.read_bytes()).hexdigest()},
                components=sorted({c for n in json.loads(path.read_text())["nodes"] for c in n["component"]}))


def packing_graph_node():
    import hashlib

    path = GRAPH_DIR / "graph_collect_packing_v1.json"
    return node(PK_GRAPH, "graph", "candidate", {}, [PK_R10_NOM, PK_R10B, PK_R10A],
                "M3a execution graph on simulator poses: pick -> hold check -> carry (drop monitor) -> place -> tray gate "
                "-> home; regrasp / re-pick on the table / home when dropped into the tray; 3 picks, 2 places; a pouch "
                "off the table ends the episode. Not deployable (simulator truth); graph v2 is the perceived one (M3b).",
                deployable=False,
                artifact={"graph": f"registry/{path.name}", "md5": hashlib.md5(path.read_bytes()).hexdigest()},
                components=sorted({c for n in json.loads(path.read_text())["nodes"] for c in n["component"]}))


# Packing M2 -> M3 for the SATA cable bag (task 1) and the cable-tie bag (task 2): the Q-Latch recipe
# (docs/milestones/packing/SKILL_RECIPE.md) per pouch. Same graph structure, checks and perception code; per-pouch
# pick / place constants (gr00t_script SKILLS, unmodified) and graph files (runtime/packing_graph.graph_for).
PK_M2 = "runs/packing/m2_sim_prior"
SATA_PICK1, SATA_PICK2, SATA_PLACE = "pick.pouch.sata_cable.v1", "pick.pouch.sata_cable.v2", "place.tray.sata_cable.v1"
TIE_PICK, TIE_PLACE = "pick.pouch.tie_bag.v1", "place.tray.tie_bag.v1"
SATA_PICK3, TIE_PICK2 = "pick.pouch.sata_cable.v3", "pick.pouch.tie_bag.v2"  # grasps that keep the bag until the release
SATA_FLAGS = PK_FLAGS + " --pick_hover"
TRIPOD = "pouch_tripod(t): index / middle t, ring / pinky 1.6, thumb pitch 0.4 t, thumb yaw 1.27"
PINCH = "pouch_pinch(t): index 1.6 t, middle / ring / pinky 1.6, thumb pitch 0.58 t, thumb yaw 1.0"
SATA_SKILL = {"phase": "right_sata_cable_tripod (gr00t_script SKILLS, IsaacLab 1c38b4d, unmodified)",
              "target_rel_pose": {"pos_m": [-0.0972, 0.00628, 0.14847], "euler_xyz_deg": [-90.862, 35.855, -9.245]},
              "approach_dz_m": 0.12, "leave_dz_m": 0.08, "pinch_t": 0.565}
TIE_SKILL = {"phase": "right_tie_bag_pinch (gr00t_script SKILLS, IsaacLab 1c38b4d, unmodified)",
             "target_rel_pose": {"pos_m": [-0.08782, 0.00654, 0.15217], "euler_xyz_deg": [-104.858, 37.741, -9.369]},
             "pre_target_dz_m": 0.015, "approach_dz_m": 0.12, "leave_dz_m": 0.08, "pinch_t": 0.532,
             "pinch": f"{PINCH}; open pattern t 0.17", "runner_flags": PK_FLAGS}
TRAY_PLACE = {"approach_dz_m": 0.05, "approach_min_dz_m": 0.04, "leave_dz_m": 0.15, "carry_min_dz_m": 0.08,
              "carry_hold_steps": 30, "pace": {"max_step_m": 0.005, "max_step_deg": 3.0}}
PK_SATA_S1 = ev("packing_sata_s1", "SATA S1: the Q-Latch M2.3c design as it is (collector tripod 0.565, open 0.38), "
                "DR on", "1100-1119", 20, 18, False, PK_GATE, f"{PK_M2}/transfer_baseline/SUMMARY.md",
                [SATA_PICK1, SATA_PLACE],
                failures="1112 / 1115: far-right layouts turned +22 deg; the rotated grasp near the joint1 limit lagged "
                         "up to 35 mm on the descent and swept the index pad onto (1112: -11.8 mm) / against (1115: "
                         "+0.8 mm) the 13.5 mm thick pouch; successes >= 4.8 mm; both flagged by the carry check")
PK_SATA_S2 = ev("packing_sata_s2_offline", "SATA S2 offline finger-pad clearance gate (URDF hand FK on the replayed "
                "commands, pouch short side): S1 design vs S3 design on the 20 S1 layouts and 300 sampled ones",
                "1100-1119", 20, 20, True, "reproduces both S1 failures, then clears every S1 layout",
                f"{PK_M2}/sata_descent/offline_gate.json", [SATA_PICK2],
                reproduced="S1 design flags exactly 1112 / 1115", s3_min_pad_mm=8.6,
                sampled="299/300 (1 joint1 margin 0.027 rad), pad p5 12.7 mm, min 3.5 mm", max_steps=833)
PK_SATA_S3 = ev("packing_sata_s3", "SATA S3: hover 3 cm above the pick + open t 0.30 + pad gate >= 3 mm; S1 failures "
                "1112 / 1115 paired + fresh 2220-2239, DR on", [1112, 1115] + list(range(2220, 2240)), 22, 22, True,
                PK_GATE, f"{PK_M2}/sata_fix/SUMMARY.md", [SATA_PICK2, SATA_PLACE],
                pad_clear_sim_min_mm=7.6, fresh_pad_clear_sim_min_mm=11.9, steps_max=833)
PK_TIE_S1 = ev("packing_tie_s1", "Tie bag S1: the Q-Latch M2.3c design as it is (collector pinch 0.532, open 0.17), "
               "DR on", "1200-1219", 20, 20, True, PK_GATE, f"{PK_M2}/transfer_baseline/SUMMARY.md",
               [TIE_PICK, TIE_PLACE], final_cheb_max_mm=42.1)
PK_TIE_S4 = ev("packing_tie_s4", "Tie bag S4: perceived-pouch-pose error, planar (pouch frame dx, dy +-15 mm, yaw "
               "+-10 deg, Latin hypercube) as a believed pose on the first pick plan, graph v1, DR on", "2300-2319", 20,
               20, True, PK_BUDGET, f"{PK_M2}/planar_sweep/SUMMARY.md", [TIE_PICK, TIE_PLACE, "graph.collect.packing.tie_bag.v1"],
               first_pick="20/20, no check fired", true_pad_clear_mm="-12.8..+2.6 (the pads ride over the film)",
               tray_gate_max_mm=22.0)
PK_SATA_S4 = ev("packing_sata_s4", "SATA S4: perceived-pouch-pose error, planar (pouch frame dx, dy +-15 mm, yaw "
                "+-10 deg, Latin hypercube) as a believed pose on the first pick plan (the pad gate sees only the "
                "belief), graph v1, DR on", "2200-2219", 20, 20, True, PK_BUDGET, f"{PK_M2}/planar_sweep/SUMMARY.md",
                [SATA_PICK2, SATA_PLACE, "graph.collect.packing.sata_cable.v1"], first_pick="20/20, no check fired",
                true_pad_clear_mm="-1.7..+14.4 (|dx| 13.5-14.7 mm gave -1.7..-0.1: a vertical descent onto the edge "
                                  "still pinches; offline had predicted < 3 mm for |dx| >= 10.7)", steps_max=754)
PK_SIG_NEW = ev("packing_pouch_signals_s1", "M3a hold / carry / tray signals on the SATA and tie-bag S1 + SATA S3 "
                "traces (Q-Latch thresholds)", [*range(1100, 1120), *range(1200, 1220), 1112, 1115,
                                                 *range(2220, 2240)], 62, 62, True, PK_SIG_GATE,
                f"{PK_M2}/transfer_baseline/check_signals.py", [SATA_PICK1, SATA_PICK2, TIE_PICK, SATA_PLACE, TIE_PLACE],
                hold_rise_ok_min_mm={"sata": 45.5, "tie_bag": 39.2}, carry_growth_ok_max_mm={"sata": 10.2,
                                                                                          "tie_bag": 23.8},
                tray_cheb_ok_max_mm={"sata": 20.7, "tie_bag": 41.1}, sata_s1_failures_flagged="2/2 by the carry check")
PK_PERC_S4 = ev("packing_pouch_perception_s4_offline", "PouchPerception with the SATA / tie-bag rules replayed on the S4 "
                "head views (40 episodes) vs simulator poses; Q-Latch's cached views as the equivalence check",
                [*range(2200, 2220), *range(2300, 2320)], 40, 40, True,
                "first plan found within the S4 planar budget; every home / carry decision right; Q-Latch unchanged",
                f"{PK_M3S}/m3b_perception/decisions_dump.py", [PK_POSE_P2],
                first_plan="SATA 20/20 (dx <= 9.9, dy <= 16.6 mm, yaw <= 5.5 deg); tie bag 20/20 (dx <= 13.7, "
                           "dy <= 9.2 mm, yaw <= 11.6 deg)", home="40/40", carry_false_drops=0, qlatch_changes=0)
PK_POUCH_S7 = ev("packing_pouch_s7", "S7 round 1: graph v2 on the head camera, DR on; per pouch nominal x 8 + pick miss, "
                 "drop over the table, drop over the tray, place 15 cm off x 2 each",
                 [*range(3600, 3608), 3620, 3621, 3630, 3631, 3640, 3641, 3650, 3651,
                  *range(3700, 3708), 3720, 3721, 3730, 3731, 3740, 3741, 3750, 3751], 32, 28, False,
                 "every fault recovered, nominal all", f"{PK_M3S}/pouch_rounds/SUMMARY.md",
                 [SATA_PICK2, SATA_PLACE, TIE_PICK, TIE_PLACE, "graph.collect.packing.sata_cable.v2",
                  "graph.collect.packing.tie_bag.v2", PK_POSE_P2],
                 per_pouch="SATA 14/16 (nominal 8/8), tie bag 14/16 (nominal 7/8)",
                 plan_xy_err_mm="median 8.1, max 15.6",
                 failures="place 15 cm off 3650 / 3651 / 3750: the bag landed beside / onto the Q-Latch, whose "
                          "visible part shrank, so the bag was discarded as the Q-Latch -> repick lost; 3701 (nominal): "
                          "the reset left the right hand 9 cm inward over the bag (37.9 x 61.6 mm seen) -> plan lost",
                 recovered_wrong_decisions="3631 / 3731 drop under the arm and 3720 miss under the arm read as "
                                           "carried / held; the tray gate caught all three (as Q-Latch R12 3461 / 3462)")
PK_POUCH_S7_OFF = ev("packing_pouch_s7_offline", "S7 fixes offline: larger-than-other rule on every cached development "
                     "head view (S4, S7, Q-Latch R10b-R12) + relook-from-home ray-clearance check on the first looks",
                     "2200-2219, 2300-2319, 3200-3481, 3600-3751", 1759, 1759, True,
                     "reproduces the S7 failures, then fixes them with no other decision or plan pose change",
                     f"{PK_M3S}/pouch_rounds/relook_check.py", [PK_POSE_P2],
                     changed="9 views, all fixes (3650 / 3651 / 3750 home, tray gate: not found -> outside; re-plan: "
                             "found, pouch-frame error <= 5.4 / 11.3 mm, yaw <= 1.8 deg)", qlatch_changes=0,
                     relook="covered first looks at ray clearance <= 0.134 m (3701 0.098, 2317 0.134); all 178 above "
                            "found (183 first looks incl. Q-Latch admission); home pose >= 0.166 m for every recorded "
                            "target position")
PK_POUCH_S7R2 = ev("packing_pouch_s7_r2", "S7 round 2: the round-1 failures and 3751, same seeds, after the fixes "
                   "(perception v2 larger-than-other rule, graph v2 relook)", [3650, 3651, 3701, 3750, 3751], 5, 4, False,
                   "every round-1 failure recovered", f"{PK_M3S}/pouch_rounds/round2/SUMMARY.md",
                   [SATA_PICK2, SATA_PLACE, TIE_PICK, TIE_PLACE, "graph.collect.packing.sata_cable.v2",
                    "graph.collect.packing.tie_bag.v2", PK_POSE_P2],
                   fixed="3650 / 3651 / 3750 re-picked after the place miss and placed 10.0 / 6.3 / 14.6 mm from "
                         "the centre (1202-1396 steps); "
                         "3701: plan lost -> relook from home -> success (plan error 21.8 mm: this episode's head-rig "
                         "offset, tray seen 12.2 / 8.7 mm off)",
                   failures="3751 (recovered in round 1): the tie bag landed on the Q-Latch and SAM3 returned one "
                            "merged instance (95.4 x 107.8 mm, 15 mm from the bag's centre), above the loose size -> "
                            "repick lost; a known limit of the injected place miss, like Q-Latch R11 3431")
PK_POUCH_ADM_EQ = ev("packing_pouch_rules_qlatch_admission_replay", "perception v2 rules replayed on Q-Latch's admission "
                     "head views (no tuning: equivalence check, Q-Latch keeps v1's admitted decisions)", "9000-9049",
                     50, 50, True, "every Q-Latch admission decision and plan pose unchanged",
                     f"{PK_M3S}/m3b_perception/decisions_dump.py", [PK_POSE_P2], views=580, decisions_changed=0)
PK_S8_PINS = [SATA_PICK2, SATA_PLACE, TIE_PICK, TIE_PLACE, "graph.collect.packing.sata_cable.v2",
              "graph.collect.packing.tie_bag.v2", PK_POSE_P2]
PK_POUCH_S8 = ev("packing_pouch_admission", "S8 admission round 1: graph v2 on the head camera, 50 fresh seeds per pouch, "
                 "nominal, DR on, code frozen", [*range(9100, 9150), *range(9200, 9250)], 100, 98, False,
                 ">= 48/50 per pouch, every decision right", f"{PK_M3S}/pouch_admission/SUMMARY.md", PK_S8_PINS,
                 per_pouch="SATA 49/50, tie bag 49/50 (success gate met; decision clause not met)",
                 plan_xy_err_mm="median 9.4, max 18.0 (n 101)",
                 failures="SATA 9109: the bag lay 108 mm in front of the tray, inside its y span; the index / middle "
                          "fingers landed on the tray's near wall (the only one of 238 SATA / tie picks whose finger "
                          "links reached past the wall line: -7.6 mm, next +7.8 mm) -> two pick misses; the hand covered "
                          "most of the bag at the hold look (38.8 x 65.4 mm instance) -> hold read held, carry carried; "
                          "the tray gate caught both, budget exhausted. Tie bag 9211: the bag turned ~70 deg in the "
                          "pinch on the 316 mm carry and came down on the tray wall (61.1 mm from the centre; the other "
                          "103 tie placements <= 50.3, p95 30.4) -> tray gate outside (right), centroid 18.7 mm up "
                          "outside the opening -> repick lost")
PK_POUCH_S8_OFF = ev("packing_pouch_s8_offline", "S8 round-1 wrong decisions fixed offline: hold (the target cut short "
                     "by the hand near where it lay = missed) and home / re-plan (a target-size bag resting on the "
                     "tray wall, height cap 40 mm within 35 mm outside the opening); every cached head view",
                     [*range(9100, 9150), *range(9200, 9250)], 3603, 3603, True,
                     "reproduces the round-1 wrong decisions, then fixes them with no other change",
                     f"{PK_M3S}/m3b_perception/decisions_dump.py", [PK_POSE_P2],
                     changed="5 of 3,603 views, all fixes (9109 hold x 2: held -> missed; 9211 home / tray gate: not "
                             "found -> outside, re-plan: found)", qlatch_changes=0,
                     margins="held hold views: nearest cut-like instance 115 mm from where the bag lay (rule 50 mm); "
                             "rim band: the only target-size instances 15-40 mm up are 9211's")
PK_POUCH_S8C = ev("packing_pouch_s8_confirm", "S8 round-1 failures, same seeds, after the two perception fixes",
                  [9109, 9211], 2, 1, True, "every decision right", f"{PK_M3S}/pouch_admission/confirm/SUMMARY.md",
                  PK_S8_PINS,
                  result="9109: hold missed x 3 (fingers on the tray wall each time) -> budget exhausted, every "
                         "decision right; 9211: this run placed the bag in the tray first time (the rerun of a seed "
                         "differs), so the tray-wall rule is covered by the offline replay only")
PK_POUCH_S8R2 = ev("packing_pouch_admission_r2", "S8 admission round 2: graph v2 on the head camera, 50 fresh seeds per "
                   "pouch, nominal, DR on, code frozen (round-1 fixes in)", [*range(9150, 9200), *range(9250, 9300)],
                   100, 99, False, ">= 48/50 per pouch, every decision right",
                   f"{PK_M3S}/pouch_admission_r2/SUMMARY.md", PK_S8_PINS,
                   per_pouch="SATA 49/50, every decision right (gate met); tie bag 50/50 with 2 wrong decisions "
                             "(decision clause not met)",
                   plan_xy_err_mm="median 7.2, max 24.1 (n 103)",
                   failures="SATA 9154: the bag lay 104.5 mm in front of the tray, 60.7 mm inside its y span (9109's "
                            "geometry): three pick misses, the hold check read each one missed (the hand cut the bag "
                            "short) -> budget exhausted, every decision right. Tie bag 9277 (task done): the bag "
                            "slipped out of the pinch ~65 steps into the carry, on the fast move toward the tray, and "
                            "landed under the forearm: one carry look saw a 40.9 x 66.4 mm piece of it, the next three "
                            "nothing -> carry 'carried' (wrong); the tray gate saw it outside -> repick -> in the tray. "
                            "Tie bag 9294 (task done): no tray mask at the tray gate (bag in the tray 25.7 mm off "
                            "centre) -> 'outside' and repick 'lost' (both wrong)")
PK_POUCH_S8R2_OFF = ev("packing_pouch_s8r2_offline", "S8 round-2 tray miss fixed offline: SATA / tie bag fall back on the "
                       "plan look's tray when SAM3 finds none (the tray is a fixed fixture: 0.0 mm drift in all 100 "
                       "round-2 episodes); every cached head view",
                       [*range(9100, 9200), *range(9200, 9300)], 4790, 4790, True,
                       "reproduces 9294's wrong decisions, then fixes them with no other change",
                       f"{PK_M3S}/m3b_perception/decisions_dump.py", [PK_POSE_P2],
                       changed="4 of 4,790 views, all fixes (S8 r2 9294 home / tray gate: outside -> in_tray, re-plan: "
                               "found; S4 SATA 2208 tray gate: not found -> in_tray)", qlatch_changes=0,
                       sata_round2_changes=0,
                       carry_drop_study="9277 (a drop under the forearm) has no rule on the present cameras: over "
                                        "1,867 carry views (1,822 held, 39 dropped) the held bag shows near the wrist "
                                        "in 67 % of the last carry looks (SAM3), head depth under the fingertips is "
                                        "0 points in held views and up to 47 in dropped ones, a one-look cut-piece "
                                        "rule fires on 34 held views, and SAM3 on the wrist camera scores dropped "
                                        "frames higher than held ones (bags on the table in view, the held bag edge-on)")
PK_POUCH_S8R2C = ev("packing_pouch_s8r2_confirm", "S8 round-2 tie-bag failures, same seeds, after the tray-memory fix",
                    [9277, 9294], 2, 2, True, "every decision right", f"{PK_M3S}/pouch_admission_r2/confirm/SUMMARY.md",
                    PK_S8_PINS,
                    result="both placed in the tray first time, every decision right; neither failure recurred (the "
                           "rerun of a seed differs): 9294 saw the tray at the tray gate (tray memory not used, so the "
                           "fix is covered by the offline replay only); 9277's bag slid 33 mm in the pinch on the same "
                           "fast move (41 mm over the carry) and stayed held")
PK_POUCH_S8R3 = ev("packing_pouch_admission_r3", "S8 admission round 3, tie bag only (SATA kept its round-2 admission: "
                   "0 changes on its replay): graph v2 on the head camera, 50 fresh seeds, nominal, DR on, code frozen "
                   "(tray memory in)", [*range(9400, 9450)], 50, 50, True, ">= 48/50 per pouch, every decision right",
                   f"{PK_M3S}/pouch_admission_r3/SUMMARY.md", PK_S8_PINS,
                   per_pouch="tie bag 50/50, every decision right (gate met)",
                   plan_xy_err_mm="median 7.6, max 14.2 (n 51)",
                   recovered="9442: the bag landed on the tray wall (61.9 mm from the centre, inner half "
                             "60.5 mm) -> tray gate outside (right) -> repick -> in the tray (31.3 mm)",
                   carry_slip="1 of 51 carries slid > 20 mm in the pinch (9401, 26.3 mm, held); no drop",
                   tray_memory_used=0)
PACKING_POUCH_NODES = [
    node(PK_POSE_P2, "perception", "admitted",
         {"base": PK_POSE_P, "pouches": ["sata_cable", "tie_bag"],
          "footprint_mm": {"sata_cable": "41 x 119 +-10 / 14", "tie_bag": "73 x 109 +-10 / 14"},
          "centre": "extent centre (99th-percentile box) instead of the point mean: a bag cut by the image border or "
                    "the fingers keeps its centre",
          "partial_first_look": "no strict instance at the first look: long side passes, short side up to 25 mm "
                                "short (SATA 16-51 x 105-133, tie bag 48-83 x 95-123 mm)",
          "in_tray": "height cap 40 mm inside the tray opening; a confident (>= 0.2) 20-90 x 45-160 mm instance in "
                     "the opening is the bag (leaning / bunched)",
          "loose_fallback": {"sata_cable": "25-55 x 85-155 mm", "tie_bag": "58-95 x 60-130 mm"},
          "others": "as v1, and outside the carry check an instance with a side > 15 mm longer than a first-look bag's "
                    "is never that bag (a covered or cut bag only shrinks)",
          "hold_cut": "hold check: a confident (>= 0.2) lying instance within 50 mm of where the bag lay that is the "
                      "target cut short (one side matches, neither longer, long side >= 40 mm), not another bag, "
                      "is the missed bag",
          "rim": "home view and re-plan: a target-size instance within half the bag's length + 20 mm (SATA 80, tie bag 75 mm) "
                 "outside the tray opening has the 40 mm height cap (a bag resting on the tray wall or leaning on its outside); "
                 "not in the hold / carry checks",
          "tray_memory": "no tray mask in a view, or one that does not measure 100-130 mm: the tray of the last plan look "
                         "(a fixed fixture)",
          "lean": "SATA cable bag with the tray wall under its long middle line, within 59.5 mm of its centre (the coil's half length): "
                  "the coil stays straight, wall top 20 mm, other end on the table -> height and slope of the bag; else the flat height"},
         [PK_PERC_S4, PK_POUCH_S7, PK_POUCH_S7_OFF, PK_POUCH_S7R2, PK_POUCH_ADM_EQ, PK_POUCH_S8, PK_POUCH_S8_OFF,
          PK_POUCH_S8C, PK_POUCH_S8R2, PK_POUCH_S8R2_OFF, PK_POUCH_S8R2C, PK_POUCH_S8R3, PK_V3_TRAY, PK_V3_CONF, PK_V3_ADM3,
          PK_RIM_OFF, PK_GAP_SIM, PK_V3_ADM31, PK_LEAN_OFF, PK_LEAN_SIM],
         "v1 with per-pouch rules for the SATA cable bag and the cable-tie bag (perception/pouch.py); Q-Latch keeps "
         "v1's admitted decisions (0 changes on its cached views).", deployable=True),
    node(SATA_PICK1, "grasp", "retired", {**SATA_SKILL, "pinch": f"{TRIPOD}; open pattern t 0.38",
                                          "runner_flags": PK_FLAGS}, [PK_SATA_S1],
         "Collector tripod as on Q-Latch (M2.3c flags). Retired by v2: on far-right layouts the rotated grasp's "
         "descent swept a finger pad onto the thick pouch (S1 1112 / 1115)."),
    node(SATA_PICK2, "grasp", "admitted",
         {**SATA_SKILL, "open_t": 0.30, "pinch": f"{TRIPOD}; open pattern t 0.30 (open_t; collector 0.38)",
          "pick_hover": "hover + 30-step hold 3 cm above max(pre-target, target), then the slow descent",
          "pad_gate": "motion_select keeps a grasp only when every finger pad's inner edge stays >= 3 mm outside the "
                      "pouch's short side while the pad is below the pouch top + 5 mm (verify/pad_clearance.py)",
          "tray_gate": tray_gate(28), "runner_flags": SATA_FLAGS},
         [PK_SATA_S2, PK_SATA_S3, PK_SATA_S4, PK_GAP_OFF, PK_SHIFT, PK_GAP_SIM, PK_V3_ADM31],
         "Only the finger-pad boxes touch a pouch, so a pad that comes down on the 13.5 mm pouch pushes it over. "
         "Hover first (the wrist catches up above the pouch), open wider, and select only grasps whose pads clear the "
         "pouch's side by >= 3 mm."),
    node(SATA_PICK3, "grasp", "admitted",
         {**SATA_SKILL, "pinch_t": 0.53, "open_t": 0.30, "pinch": f"{TRIPOD}; open pattern t 0.30 (open_t; collector 0.38)",
          "pick_hover": "hover + 30-step hold 3 cm above max(pre-target, target), then the slow descent",
          "pad_gate": "motion_select keeps a grasp only when every finger pad's inner edge stays >= 3 mm outside the "
                      "pouch's short side while the pad is below the pouch top + 5 mm (verify/pad_clearance.py)",
          "tray_gate": tray_gate(28),
          "lean": "bag leaning on the tray wall: the hand goes to the perceived height (perception.pouch_sam3.v2), a grasp moved along the "
                  "bag follows its slope; the place is unchanged (runtime/motion_variants.py)",
          "runner_flags": SATA_FLAGS},
         [PK_SLIP_SATA, PK_SLIP_SEEDS_SATA, PK_V4_ADM31, PK_V4_FLT31, PK_LEAN_OFF, PK_LEAN_SIM],
         "v2 closed less (t 0.53, was 0.565). At 0.565 the 59 mm of film between the pads is pushed into an arch; the thumb pad "
         "faces 29 deg upward, so the arch creeps up its face and jumps off the top, mostly as the descent starts."),
    node(SATA_PLACE, "place", "admitted",
         {"phase": "right_tray_sata_cable_place (gr00t_script SKILLS)", "pouch": "sata_cable",
          "target_rel_pose_plate": {"pos_m": [-0.09415, 0.00458, 0.17549], "euler_xyz_deg": [-90.862, 35.855, -9.245]},
          **TRAY_PLACE, "runner_flags": SATA_FLAGS}, [PK_SATA_S1, PK_SATA_S3, PK_SATA_S4],
         "Q-Latch's place (carry >= 8 cm above the target with a 30-step hold, vertical descent, paced) unchanged; "
         "pinch midpoint 2.2 cm above the tray floor."),
    node(TIE_PICK, "grasp", "admitted", {**TIE_SKILL, "tray_gate": tray_gate(16)}, [PK_TIE_S1, PK_TIE_S4, PK_V3_ADM31],
         "Collector pinch on the thin (3.5 mm) film bag; S1 20/20 with the Q-Latch M2.3c flags. The pads ride over "
         "the film's edge (down to -5 mm side clearance) without pushing it away."),
    node(TIE_PICK2, "grasp", "admitted",
         {**TIE_SKILL, "target_rel_pose": {"pos_m": [-0.10732, 0.00654, 0.14105], "euler_xyz_deg": [-103.361, 29.838, -8.535]},
          "tray_gate": tray_gate(16)}, [PK_SLIP_TIE, PK_SLIP_SEEDS_TIE, PK_V4_ADM31, PK_V4_FLT31],
         "v1 with the hand 2 mm higher and rolled 8 deg about the bag's long axis (index side up, pivot at the pinch). v1 swept "
         "both long edges together and held each by 4-8 mm of film; the arch between them pulled an edge out. v2 holds one "
         "sheet about 24 mm inside the edge."),
    node(TIE_PLACE, "place", "admitted",
         {"phase": "right_tray_tie_bag_place (gr00t_script SKILLS)", "pouch": "tie_bag",
          "target_rel_pose_plate": {"pos_m": [-0.0804, 0.0061, 0.1826], "euler_xyz_deg": [-104.858, 37.741, -9.369]},
          **TRAY_PLACE, "runner_flags": PK_FLAGS}, [PK_TIE_S1, PK_TIE_S4],
         "Q-Latch's place unchanged; pinch midpoint 3 cm above the tray floor. The 73 x 109 mm bag lands up to "
         "42 mm from the tray centre (inner half 60.5 mm)."),
]


PK_IH_SEEDS = [6000 + 100 * t + s for t in range(3) for s in (30, 31, 40, 41, 42, 43, 50)]
PK_IH_OFF = ev("packing_in_hand_offline", "recorded head + wrist views of 58 episodes, both depths with sensor noise "
               "(D405; ZED 2i and D435i give the same counts within 2 looks)",
               [*(5000 + 100 * t + s for t in range(3) for s in (0, 1, 2, 3, 10, 11, 12, 13, 20, 21)),
                6000, 6001, 6002, 6010, 6011, 6012, 6013, *PK_IH_SEEDS],
               608, 595, True, "no held bag read as gone", f"{PK_M3S}/in_hand/README.md", [PK_V_IN_HAND])
PK_IH_LOOP2 = ev("packing_in_hand_loop2", "graph v3 in simulation, D435i + D405 noise, DR on; per pouch nominal x 2, pick "
                 "miss x 2, hold check forced on a miss x 2, drop x 1", PK_IH_SEEDS, 21, 19, False,
                 "every fault recovered, no wrong wrist answer", f"{PK_M3S}/in_hand/README.md", PK_GRAPHS3)
PK_IH_CONF = ev("packing_in_hand_confirm", "loop2's 12 fault seeds again with the final code (25 mm ball, table-fit check, "
                "second look from home after a drop)",
                [6000 + 100 * t + s for t, ss in enumerate(((41, 42, 43, 50), (40, 41, 43, 50), (40, 42, 43, 50))) for s in ss],
                12, 12, True, "every fault recovered", f"{PK_M3S}/in_hand/README.md", PK_GRAPHS3)
PACKING_IN_HAND_NODES = [
    node(PK_V_IN_HAND, "verifier", "admitted",
         {"rule": "in_hand when at least 150 measured and 2600 measured + blank pixels lie within 25 mm of the grip point "
                  "and are not the hand; empty when nothing does; else unsure",
          "colour": "SAM3 'plastic bag' over the grip point turns empty into unsure",
          "combined": "hold and carry: the wrist decides, the head (pouch_lift.v1 / pouch_carry.v1) when it is unsure; "
                      "dropped needs 2 looks in a row",
          "other_bag": "the head sees the target on the table with score >= 0.2, within 25 mm of where it was planned, while the "
                       "wrist sees a bag in the hand: the hand holds another bag (hold: missed; carry: dropped)"},
         [PK_IH_OFF, PK_IH_LOOP2, PK_IH_CONF, PK_V3_ADM, PK_V3_CONF, PK_V3_ADM2, PK_V3_OTHER, PK_V3_ADM3, PK_V3_ADM31, PK_V4_ADM31],
         "Right wrist camera colour + depth. The hand templates and the D405 noise are simulated: a real hand and camera "
         "need their own (verify/wrist_template.py).", deployable=True,
         artifact={"templates": "openarm_agent/perception/assets"}),
]


def packing_pouch_graph_nodes():
    """graph.collect.packing.<pouch>.v1 / v2 (tools/build_graphs.py --packing writes the files)."""
    import hashlib

    out = []
    notes = {1: "Graph v1 (simulator poses; not deployable) with this pouch's pick and place.",
             2: "Graph v2 (head camera; deployable) with this pouch's pick and place, perception v2 (per-pouch "
                "rules) and the relook: a first look that finds no bag is repeated once from the home pose.",
             3: "Graph v2 with the right wrist camera in the hold and carry checks (verifier.pouch_in_hand.v1). "
                "Admitted 2026-12-24 on round 3 (50 / 50 / 49 of 50, every decision right) on Isaac Lab 3.0; round 1 had one "
                "wrong tray-gate decision per pouch, round 2 was stopped. On Isaac Lab 3.1 with the tray gap in the pick: 50 / 50 / 50 "
                "of 50, every decision right (2026-12-25).",
             4: "Graph v3 with a pick that keeps the bag until the release (pick.pouch.sata_cable.v3, pick.pouch.tie_bag.v2). "
                "Admitted 2026-12-26 on Isaac Lab 3.1: 50/50 per pouch, every decision right, 0 of 100 bags slid over 25 mm."}
    for pouch in ("", "sata_cable", "tie_bag"):
        for v in graph_versions(pouch or 'm2_qlatch'):
            path = GRAPH_DIR / f"graph_collect_packing{pouch and '_' + pouch}_v{v}.json"
            if not path.exists() or (not pouch and v < 3):  # Q-Latch v1 / v2: packing_graph_node, packing_graph2_node
                continue
            g = json.loads(path.read_text())
            status = "candidate" if v == 1 else "admitted"  # cards reviewed: v2 2026-12-10, v3 2026-12-24, v4 2026-12-26; v1: simulator poses
            out.append(node(g["id"], "graph", status, {}, GRAPH_EVIDENCE.get(g["id"], []), notes[v],
                            deployable=g["deployable"],
                            artifact={"graph": f"registry/{path.name}", "md5": hashlib.md5(path.read_bytes()).hexdigest()},
                            components=sorted({c for n in g["nodes"] for c in n["component"]})))
    return out


GRAPH_EVIDENCE = {"graph.collect.packing.tie_bag.v1": [PK_TIE_S4], "graph.collect.packing.sata_cable.v1": [PK_SATA_S4],
                  "graph.collect.packing.tie_bag.v2": [PK_POUCH_S7, PK_POUCH_S7_OFF, PK_POUCH_S7R2, PK_POUCH_S8,
                                                       PK_POUCH_S8_OFF, PK_POUCH_S8C, PK_POUCH_S8R2, PK_POUCH_S8R2_OFF,
                                                       PK_POUCH_S8R2C, PK_POUCH_S8R3],
                  "graph.collect.packing.sata_cable.v2": [PK_POUCH_S7, PK_POUCH_S7_OFF, PK_POUCH_S7R2, PK_POUCH_S8,
                                                          PK_POUCH_S8_OFF, PK_POUCH_S8C, PK_POUCH_S8R2,
                                                          PK_POUCH_S8R2_OFF, PK_POUCH_S8R2C],
                  **{g: [PK_IH_LOOP2, PK_IH_CONF, PK_V3_ADM, PK_V3_CONF, PK_V3_ADM3, PK_V3_ADM31] for g in PK_GRAPHS3},
                  **{g: [PK_V4_ADM31, PK_V4_FLT31] for g in PK_GRAPHS4}}
GRAPH_EVIDENCE[PK_GRAPHS4[0]].append(PK_LEAN_SIM)
for _g, _e in zip(PK_GRAPHS3, (PK_V3_FLT31, PK_GAP_SIM, PK_V3_FLT31)):
    GRAPH_EVIDENCE[_g].append(_e)


def E(type_, src, dst, via=None):
    return {"type": type_, "src": src, "dst": dst, "via": via}


EDGES = [
    E("REQUIRES", "grasp.mug", "motion.skills", "base pick constants"),
    E("COUPLED_WITH", "grasp.mug", "perception.sam3", "perceived mug pose (residual observation)"),
    E("REQUIRES", "place.mat", "perception.sam3", "measured mug-mat distance"),
    E("COUPLED_WITH", "place.mat", "grasp.mug", "in-hand pose (R3-A: R2 shifts it ~12 mm, 5 deg)"),
    E("VERIFIED_BY", "place.mat", "verifier.placed", "re-place threshold RETRY_DIST_MM"),
    E("COUPLED_WITH", "verifier.placed", "perception.sam3", "mug centre and reset-frozen mat reference"),
    E("COUPLED_WITH", "verifier.upright", "perception.sam3", "rim circle-fit inlier fraction"),
    E("COUPLED_WITH", "policy.vla_n17_150k", "motion.skills", "handoff poses at the VLA segment starts"),
    E("COUPLED_WITH", "stop.vla", "policy.vla_n17_150k", "the policy's grip and release timing"),
    E("COUPLED_WITH", "stop.vla", "verifier.holding", "shared thumb gap threshold"),
    E("REQUIRES", "motion.approach", "motion.skills", "M4: approach pose from SKILLS"),
    E("COUPLED_WITH", "motion.approach", "perception.sam3", "M4: the approach targets the perceived mug"),
    E("COUPLED_WITH", "policy.vla_n17_150k", "motion.approach", "M4: VLA start state at the pick handoff (arrival path)"),
    E("REQUIRES", "pipeline.pour_water", "verifier.placed", "pour gate"),
    E("VERIFIED_BY", "pipeline.pour_water", "verifier.placed", "pour gate after the VLA place"),
]
for slot in ("motion.skills", "perception.sam3", "grasp.mug", "place.mat", "verifier.holding", "verifier.upright",
             "policy.vla_n17_150k", "stop.vla", "recover.mug_near_mat", "recover.mug_on_table", "recover.bottle_knocked",
             "recover.mug_tipped"):
    EDGES.append(E("REQUIRES", "pipeline.pour_water", slot))
for trig in ("mug_near_mat", "mug_on_table"):
    s = f"recover.{trig}"
    EDGES += [E("REQUIRES", s, "grasp.mug", "skill_pick"), E("REQUIRES", s, "place.mat", "skill_place"),
              E("COUPLED_WITH", s, "grasp.mug", "shake_check and placement after the pick"),
              E("VERIFIED_BY", s, "verifier.holding", "shake_check / holding"),
              E("VERIFIED_BY", s, "verifier.upright", "pour gate"), E("VERIFIED_BY", s, "verifier.placed", "pour gate")]
for trig in ("mug_near_mat", "mug_on_table", "bottle_knocked", "mug_tipped"):
    EDGES.append(E("CAN_RECOVER", f"recover.{trig}", f"failure:{trig}"))
EDGES.append(E("REQUIRES", "perception.bottle_cyl", "perception.sam3", "SAM3 cylinder mask"))
EDGES.append(E("COUPLED_WITH", "place.tray", "pick.pouch.m2_qlatch",
               "in-hand pouch pose: an off-centre pinch swings more in the carry and crosses the wall lower (R9)"))
EDGES += [E("VERIFIED_BY", "pick.pouch.m2_qlatch", "verifier.pouch_lift_gt", "M3a hold check (pouch rise at wrist +5 cm)"),
          E("VERIFIED_BY", "place.tray", "verifier.pouch_carry_gt", "M3a drop monitor during the carry"),
          E("VERIFIED_BY", "place.tray", "verifier.pouch_in_tray_gt", "M3a tray gate after the place leave"),
          E("REQUIRES", "verifier.pouch_lift_gt", "perception.pouch_sim_gt", "pouch pose"),
          E("REQUIRES", "verifier.pouch_carry_gt", "perception.pouch_sim_gt", "pouch pose"),
          E("REQUIRES", "verifier.pouch_in_tray_gt", "perception.pouch_sim_gt", "pouch and tray poses")]
for _p, _via in (("sata_cable", "in-hand pouch pose: the tripod holds the 41 mm side; the bag hangs 119 mm long"),
                 ("tie_bag", "in-hand pouch pose: the film bag sags around the pinch and lands up to 42 mm off centre")):
    EDGES += [E("COUPLED_WITH", f"place.tray.{_p}", f"pick.pouch.{_p}", _via),
              E("VERIFIED_BY", f"pick.pouch.{_p}", "verifier.pouch_lift_gt", "M3a hold check (pouch rise at wrist +5 cm)"),
              E("VERIFIED_BY", f"place.tray.{_p}", "verifier.pouch_carry_gt", "M3a drop monitor during the carry"),
              E("VERIFIED_BY", f"place.tray.{_p}", "verifier.pouch_in_tray_gt", "M3a tray gate after the place leave")]


def main():
    nodes = (PERCEPTION + MOTIONS + GRASPS + PLACES + VERIFIERS + POLICY + PIPELINES + M3_NODES + m4_nodes()
             + m5_nodes() + recovery_nodes() + PACKING_NODES + PACKING_M3A_NODES + [packing_graph_node()]
             + PACKING_M3B_NODES + [packing_graph2_node()] + PACKING_POUCH_NODES + PACKING_IN_HAND_NODES + packing_pouch_graph_nodes() + [
                 *retrain_nodes(),
                 node("pipeline.collect_pour_water.v1", "pipeline", "candidate", COND,
                      note="Scripted pick and measured place with live perception. Pending equivalence runs.",
                      components=PIPE_COLLECT),
             ])
    for n in nodes:
        n["evidence"] += M4_EXTRA.get(n["id"], []) + M5_EXTRA.get(n["id"], []) + V4_EXTRA.get(n["id"], [])
        if n["id"] in (PK_V_LIFT, PK_V_CARRY, PK_V_TRAY):
            n["evidence"].append(PK_SIG_NEW)
        if n["id"] == PK_PICK2:
            n["evidence"].append(PK_V3_ADM31)
    reg = Registry(data={"nodes": nodes, "edges": EDGES})
    errors = reg.validate()
    if errors:
        raise SystemExit("\n".join(errors))
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps({"nodes": nodes, "edges": EDGES}, indent=1, ensure_ascii=False))
    print(f"{OUT}: {len(nodes)} nodes, {len(EDGES)} edges")


if __name__ == "__main__":
    main()
