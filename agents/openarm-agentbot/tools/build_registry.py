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
STOP_GT, STOP = "stop.vla_gt.v0", "stop.vla_proprio.v1"
GT_V = [HOLD_GT, UP_GT, PLACED_GT]
DEP_V = [G1, G3, G5]


RUN_SPLITS = {
    run: split
    for split, runs in {
        "dev": """p21 r3e_r2_measure r3f_new_v2_base r3f_new_v2_r2 p32 r0_bench r2_bench
                  r3e_base_open r3e_r2_open m15_gt m15_dep m3_eq_v0 m4b_clear4 m5b_llm001
                  m14_diag_base m14_diag_r2""",
        "admission": """r3f_fresh_base r3f_fresh_r2 m13_dep_base m13_dep_r2 m15_fresh m3_fresh_g5v1
                        m4_fresh_v2 m5_fresh_llm p4b_verify m14_fresh_base m14_fresh_r2""",
        "rerun": """m4_imp_b_v2 m5_imp_b_llm m4_imp_c_v2 m5_imp_c_llm m3_inj_nearmat_g5v2
                    m3_inj_ontable_g5v2 m3_fresh_g5v2""",
        "calibration": "m13_a2_calib",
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
M13 = f"{RUNS}/m1_3/REPORT_B.md"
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
    node(BOTTLE, "perception", "candidate",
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
         "FluxVLA GR00T N1.7 150k, served on .185:3333; picks and places in the hybrid.",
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
PIPE4 = PIPE3 + [BOTTLE]
PIPE_COLLECT = [component for component in PIPE4 if component not in (VLA, STOP, APPROACH2)]
V4_NOTE = "v3 with perceived pour targets; pending admission runs"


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
             "Pipeline v1 + motion.approach_clear.v2 (graph v3, LLM-proposed). DEPLOYED (user 2026-11-23 18:28; registry/DEPLOYED.json).", components=PIPE3),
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


def main():
    nodes = (PERCEPTION + MOTIONS + GRASPS + PLACES + VERIFIERS + POLICY + PIPELINES + M3_NODES + m4_nodes()
             + m5_nodes() + recovery_nodes() + [
                 node("pipeline.pour_water.v4", "pipeline", "candidate", COND, note=V4_NOTE, components=PIPE4),
                 graph_node(4, "candidate", [], V4_NOTE),
                 node("pipeline.collect_pour_water.v1", "pipeline", "candidate", COND,
                      note="Scripted pick and measured place with live perception. Pending equivalence runs.",
                      components=PIPE_COLLECT),
             ])
    for n in nodes:
        n["evidence"] += M4_EXTRA.get(n["id"], []) + M5_EXTRA.get(n["id"], [])
    reg = Registry(data={"nodes": nodes, "edges": EDGES})
    errors = reg.validate()
    if errors:
        raise SystemExit("\n".join(errors))
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps({"nodes": nodes, "edges": EDGES}, indent=1, ensure_ascii=False))
    print(f"{OUT}: {len(nodes)} nodes, {len(EDGES)} edges")


if __name__ == "__main__":
    main()
