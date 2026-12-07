"""insert_HDMI gate experiments G0-G2 on UniVTAC isaac51 (windowed Isaac run).

The socket stays kinematic (the task's own setting). Every episode is one
reset of the stock insert_HDMI task with a scripted expert of ours:

* ``weight``  G0: grasp, lift 5 cm, hold; per-step left/right gel wrench.
* ``ideal``   G0/G1: the stock privileged expert (place_actor at the true
              hole pose), optionally with a fixed grasp angle/offset.
* ``blind``   G1: start-of-episode slot estimate = truth + noise, nominal
              in-hand pose assumed, move above, push straight down; no camera,
              tactile or force is read after the start.
* ``press``   G2: wrist vertical, plug tip placed (privileged) at an offset
              from the slot centre, pressed onto the rim; tactile/force logged.

Run from anywhere; the script switches to engines/sim/UniVTAC::

    DISPLAY=:0 conda run -n UniVTAC-isaac51 python agents/tactilebot/hdmi_gates/hdmi_lab.py \
        ideal --seeds 0-19 --out agents/tactilebot/var/hdmi_gates/g0_ideal
"""

from __future__ import annotations

import argparse
import json
import math
import os
import sys
import time
import traceback
from pathlib import Path

UNIVTAC = Path(__file__).resolve().parents[3] / "engines" / "sim" / "UniVTAC"
CALLER_CWD = Path.cwd()
os.chdir(UNIVTAC)
sys.path.insert(0, str(UNIVTAC))

from isaaclab.app import AppLauncher  # noqa: E402


def parse_seeds(text: str) -> list[int]:
    seeds = []
    for part in text.split(","):
        if "-" in part:
            a, b = part.split("-")
            seeds.extend(range(int(a), int(b) + 1))
        else:
            seeds.append(int(part))
    return seeds


parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
parser.add_argument("exp", choices=("weight", "ideal", "blind", "press", "probe", "grasp", "g2b"))
parser.add_argument("--seeds", type=parse_seeds, default=[0])
parser.add_argument("--out", type=Path, required=True)
parser.add_argument("--config", default="clean51_force")
parser.add_argument("--wrist-cam-pitch-deg", type=float, default=0.0,
                    help="pitch the wrist optical axis toward the fingertips [degrees]")
parser.add_argument("--mass-g", type=float, default=None, help="override the plug mass (weight test)")
parser.add_argument("--grasp-rot-deg", type=float, nargs="*", default=None,
                    help="grasp angles to sweep; default = stock random U(-10, 10)")
parser.add_argument("--grasp-dx-mm", type=float, nargs="*", default=[0.0],
                    help="grasp position offsets along the plug's long axis to sweep")
parser.add_argument("--no-inhand-cal", action="store_true",
                    help="blind: aim with the geometric nominal in-hand pose (pre-2026-11-09 behaviour)")
parser.add_argument("--noise-mm", type=float, nargs="*", default=[0.0], help="blind: slot estimate error")
parser.add_argument("--press-offsets-mm", type=float, nargs="*", default=[1.5, 2.5, 3.5])
parser.add_argument("--press-dirs", type=int, default=8)
parser.add_argument("--press-depth-mm", type=float, default=1.5, help="press: commanded travel past the rim top (IPC contact starts ~0.3-0.5 mm above it, d_hat 0.5 mm)")
parser.add_argument("--eps-velocity", type=float, default=None,
                    help="override uipc friction eps_velocity [m/s] (base config 0.1)")
parser.add_argument("--diagnostic-d-hat-mm", type=float, default=None,
                    help="DIAGNOSTIC ONLY: global uipc contact distance in mm; None preserves config")
parser.add_argument("--hold-steps", type=int, default=120, help="grasp: static hold for the force-noise measurement")
parser.add_argument("--grasp-depth-mm", type=float, nargs="*", default=[None],
                    help="grasp: adaptive-grasp gel indentation target [mm] (None = robot default 0.5); sets the grip force")
parser.add_argument("--arm-stiffness", type=float, default=None, help="arm joint PD stiffness (collect default 80)")
parser.add_argument("--arm-damping", type=float, default=None, help="arm joint PD damping (collect default 4)")
parser.add_argument("--hold-tactile", action="store_true",
                    help="grasp: record markers/press depth at every hold step (G2b-0: does the field jitter with the force?)")
parser.add_argument("--transport-mm", type=float, nargs=3, default=[40.0, 30.0, 30.0],
                    help="grasp: out-and-back transport displacement (x y z) for the slip check")
parser.add_argument("--video-every", type=int, default=0,
                    help="if > 0: keep head/wrist RGB, tactile marker RGB and wrenches every N control steps (videos/)")
parser.add_argument("--render-every", type=int, default=4, help="window refresh period in control steps")
parser.add_argument("--g2b-dirs", type=int, default=1, help="G2b: probes per state (total 4*N)")
parser.add_argument("--g2b-radii", type=float, nargs="+", default=None,
                    help="G2b: offset radii [mm] drawn per probe (< 2 partially_aligned, >= 2 off_hole) and a uniform "
                         "random direction; default fixed 1 / 3 mm on the 8-direction schedule")
parser.add_argument("--g2b-speed-mm-s", type=float, default=1.0)
parser.add_argument("--g2b-tactile-every", type=int, choices=(1, 2), default=2)
parser.add_argument("--g2b-settle-timeout-s", type=float, default=6.0)
parser.add_argument("--g2b-tilt-deg", type=float, default=12.0)
parser.add_argument("--g2b-rock-deg", type=float, default=2.5)
parser.add_argument("--g2b-skip-rock", action="store_true", help="G2b: probe = approach, dither, push (no rocking)")
parser.add_argument("--g2b-placement-dilation", type=float, default=None,
                    help="G2b: time dilation (<1 slows) for the free-space placement move; in-hand turn diagnosis 11-16")
parser.add_argument("--g2c", action="store_true",
                    help="G2c (with exp g2b): aligned/tilted placements, no dither, push to the hole floor and past it "
                         "(bottom-out, jam and in-hand slip); any --grasp-depth-mm in [0.005, 0.05] sets the grip")
parser.add_argument("--g2c-states", choices=("aligned", "tilted"), nargs="+", default=["aligned", "tilted"],
                    help="G2c: placement states to collect")
parser.add_argument("--g2c-align-tol-deg", type=float, default=None,
                    help="G2c: correct aligned placement tilt to this tolerance [0.02..1.0 deg]")
parser.add_argument("--g2c-stop-n", type=float, default=25.0, help="G2c: push stops at this normal load [N]")
parser.add_argument("--g2c-cap-n", type=float, default=30.0, help="G2c: push safety cap on |F| [N]")
parser.add_argument("--g2c-overtravel-mm", type=float, default=2.0, help="G2c: commanded travel past the hole floor")
parser.add_argument("--g2c-squeeze-n", type=float, default=None,
                    help="G2c: after the grasp, open the gripper until the per-pad squeeze is at most this [N] "
                         "(the indentation threshold does not set the grip: 0.01-0.05 mm all give ~100 N, 11-16)")
parser.add_argument("--skill", action="store_true", help="S0/S1 tactile insertion under exp g2b")
parser.add_argument("--legacy-eps", action="store_true", help="explicitly allow nonphysical legacy friction in skill mode")
parser.add_argument("--skill-readout-bundle", type=Path, help="S2 model directory or bundle.joblib; sensor-only S3 supervisor")
parser.add_argument("--skill-truth-targets", default="", help="explicit mixed-mode oracle targets; currently T1 only")
parser.add_argument("--skill-rim-probe", choices=("none","cross","rock","tilt"), default="none")
parser.add_argument('--skill-probe-clear-bundle',type=Path,default=None,help='T4 F/T bundle for smooth tilt release')
parser.add_argument("--skill-rim-probe-diagonals", action="store_true")
parser.add_argument("--skill-rim-probe-only", action="store_true", help="smoke: stop insertion after first probe, no privileged withdrawal")
parser.add_argument('--skill-readout-iterative',action='store_true',help='active T1: probe/repress, XY corrections capped at 0.5 mm')
parser.add_argument('--skill-readout-max-tries',type=int,default=4,choices=range(1,5))
parser.add_argument('--skill-t1-probe-bundle',type=Path,help='T1v2 joblib; required by iterative mode')
parser.add_argument("--skill-readout-targets", default="T1,T3,T4", help="enabled readouts (only T1,T3,T4); disabled targets fail closed")
parser.add_argument("--skill-log-markers", action="store_true", help="per-step 7x9 displacement, float16 NPZ sidecar")
parser.add_argument("--skill-barrier-floor", action="store_true", help="after confirmed seat, centre at mid-depth and hold fixed command 1 s")
parser.add_argument("--skill-vis-audit", type=str, default=None, help="S4 free-air RGB-D audit: comma-separated hover heights in mm and/or side, no insertion")
parser.add_argument("--skill-init-only", action="store_true", help="reset scene and step 24 times, then exit (S2 convergence smoke)")
parser.add_argument("--skill-oracle", choices=("none", "tilt", "face"), default="none")
parser.add_argument("--skill-start-offset-mm", type=float, default=0.)
parser.add_argument("--skill-start-offset-dir-deg", type=float, default=0.)
parser.add_argument("--skill-start-tilt-deg", type=float, default=0.)
parser.add_argument("--skill-start-tilt-dir-deg", type=float, default=0.)
parser.add_argument("--skill-gain", type=float, default=0.7)
parser.add_argument("--skill-step-deg", type=float, default=0.3)
parser.add_argument("--skill-max-rot", type=int, default=8)
parser.add_argument("--skill-withdraw-residual", action="store_true",
                    help="skill only: measure grasp residual after straight withdrawal and a 0.3 s hold; default off")
parser.add_argument("--skill-control-hold", action="store_true",
                    help="skill only: matched free-air control, same setup raised 4.5 mm, no insertion")
parser.add_argument("--skill-control-hold-s", type=float, default=None,
                    help="control duration from the pre-push baseline to the residual measurement [physics seconds]")
parser.add_argument("--skill-control-ref", type=Path, default=None,
                    help="one insertion results.json supplying the matched physics duration")
parser.add_argument("--skill-insert-mode", choices=("stiff", "compliant", "fh"), default="stiff",
                    help="skill: 'stiff' = straight position push (default, unchanged); 'compliant' = continuous "
                         "hybrid force/position admittance from first rim contact (hdmi_gates/compliant_insert.py)")
parser.add_argument("--fh-program", choices=("fixed", "guided", "slide", "vision_entry"), default="fixed",
                    help="fh: blind peck grid, guided peck with synthetic vision, contact slide with synthetic vision, or live RGB-D vertical entry")
parser.add_argument("--fh-vision-observation-pose", type=int, choices=(1, 2, 3), default=1)
parser.add_argument("--fh-vision-replay-motion", type=Path,
                    help="vision_entry: open-loop free-air replay of one recorded motion.json")
parser.add_argument("--fh-vision-verify-closer", action="store_true",
                    help="vision_entry: verify from the qualified -8 mm short-axis pose")
parser.add_argument("--fh-vision-key-track", action="store_true",
                    help="reuse the last accepted visual opening key if post-turn key evidence is ambiguous")
parser.add_argument("--fh-align-normal", action="store_true",
                    help="align the nominal unloaded grasp normal to the accepted opening normal")
parser.add_argument("--fh-cocked-seat-guard", action="store_true",
                    help="veto eccentric seat candidates and attempt a force-limited re-seat")
parser.add_argument("--fh-cocked-seat-follow", action="store_true",
                    help="use preload-supported moment following during guard re-seat attempts")
parser.add_argument("--fh-seat-depth-calibration", type=float, nargs=4,
                    metavar=("REG_MM", "COMPLIANCE_MM_PER_N", "CORNER_MM", "MIN_DEPTH_MM"),
                    help="independently validated allowances and minimum shallowest-corner depth")
parser.add_argument("--fh-seat-depth-calibration-diagnostic-only", action="store_true",
                    help="log the supplied seat-depth bound without applying it to seat decisions")
parser.add_argument("--fh-vision-concave-mask", action="store_true",
                    help="use even/odd polygon membership for RGB-D aperture scoring")
parser.add_argument("--fh-prior-bearing-err-deg", type=float, default=30.,
                    help="fh guided/slide: synthetic camera XY estimate = truth offset rotated by this [deg] ...")
parser.add_argument("--fh-prior-range-err", type=float, default=.5,
                    help="fh guided/slide: ... and scaled by (1 + this); guided covariance uses the same sizes")
parser.add_argument("--fh-prior-yaw-err-deg", type=float, default=0.,
                    help="fh slide: additive error on the synthetic yaw correction [deg]")
parser.add_argument("--fh-slide-approach-sign", type=int, choices=(-1, 1), default=None,
                    help="fh slide: camera-clear approach side along the vision short axis (R2)")
parser.add_argument("--fh-slide-record-motion", action="store_true",
                    help="fh slide or vision_entry: retain commands and step counts for matched replay")
parser.add_argument("--fh-diag-log", action="store_true",
                    help="vision_entry: save per-tick diagnostic.npz")
parser.add_argument("--fh-slip-diag-log", action="store_true",
                    help="vision_entry: add two-pad optical marker samples to diagnostic.npz")
parser.add_argument("--fh-slip-detect", action="store_true",
                    help="L1: report transverse in-hand rotation from the two tactile pads")
parser.add_argument("--fh-slip-correct", action="store_true",
                    help="L1: compensate detected rotation at the first pre-descent hold")
parser.add_argument("--fh-l1-align-tilt", action="store_true",
                    help="align estimated plug X tilt above the rim on L1 routes")
parser.add_argument("--fh-l1-relax-turn", action="store_true",
                    help="L1/escalate_l1: try unloaded moment-following recovery before guarded extraction")
parser.add_argument("--fh-fast-free-air", action="store_true",
                    help="vision_entry: speed up observation moves and gate wrist capture on settling")
parser.add_argument("--fh-agent", choices=("off", "l0", "l1", "escalate", "escalate_l1", "full"), default="off",
                    help="vision_entry: select the ForceHarness policy")
parser.add_argument("--fh-agent-dir", type=Path, help="fresh episode directory for the external driver")
parser.add_argument("--fh-agent-timeout-s", type=float, default=120.,
                    help="maximum wall time per external agent decision")
parser.add_argument("--fh-save-state-at", choices=("pre_descent",), default=None,
                    help="vision_entry: after the attempt-0 pre-descent tare, save a resumable checkpoint "
                         "(libuipc dump + Isaac/tactile/controller state) to vision_entry_s<seed>/checkpoint_pre_descent")
parser.add_argument("--fh-stop-after-save", action="store_true",
                    help="vision_entry: end the episode right after --fh-save-state-at (outcome checkpoint_saved)")
parser.add_argument("--fh-resume-state", type=Path, default=None,
                    help="vision_entry: resume from a checkpoint directory at the attempt-0 descent; skips the "
                         "fixture pick, coarse fit, observation and approach")
parser.add_argument("--fh-moment-map", type=float, nargs=4, default=None,
                    help="fh guided: calibrated 2x2 (row-major) lever->direction map enabling the moment cue")
parser.add_argument("--skill-compliant-contact-n", type=float, default=1.0,
                    help="compliant: the straight approach stops at this normal load (first rim contact) [N]")
parser.add_argument("--skill-compliant-f-ref-n", type=float, default=3.0, help="compliant: axial force reference [N]")
parser.add_argument("--compliant-force-schedule", choices=("progress", "constant"), default="progress",
                    help="progress-scheduled axial reference; constant reproduces S1J")
parser.add_argument("--compliant-f-lo-n", type=float, default=1.25)
parser.add_argument("--compliant-f-tau-s", type=float, default=.75)
parser.add_argument("--compliant-f-rate-n-s", type=float, default=2.)
parser.add_argument("--compliant-f-progress-lo-mm-s", type=float, default=.1)
parser.add_argument("--compliant-f-progress-scale-mm-s", type=float, default=.05)
parser.add_argument("--skill-compliant-v-max-mm-s", type=float, default=1.0, help="compliant: axial speed limit")
parser.add_argument("--skill-compliant-slip-signal", choices=("moment", "marker", "both"), default="moment",
                    help="compliant: supervisory slip-monitor signal (never part of the control law)")
parser.add_argument("--skill-compliant-slip-action", choices=("report", "abort"), default="report",
                    help="compliant: slip monitor only logs ('report') or ends the push ('abort')")
parser.add_argument("--skill-compliant-max-s", type=float, default=120.0,
                    help="compliant: sim-time budget of one compliant push [s]")
parser.add_argument("--compliant-w-lo-deg-s", type=float, default=0.05, help="low-moment angular rate cap")
parser.add_argument("--compliant-w-hi-deg-s", type=float, default=0.05, help="stiff-axis high cap; isotropic mode + 0.30 reproduces S1K, + 0.05 S1J")
parser.add_argument("--compliant-m-lo-nmm", type=float, default=3., help="angular cap ramp start |M_xy|")
parser.add_argument("--compliant-m-hi-nmm", type=float, default=14., help="angular cap ramp end |M_xy|")
parser.add_argument("--compliant-angular-mode", choices=("grip", "isotropic"), default="isotropic")
parser.add_argument("--compliant-k-rot-weak-nmm-deg", type=float, default=40.)
parser.add_argument("--compliant-k-rot-stiff-nmm-deg", type=float, default=320.)
parser.add_argument("--compliant-weak-deadband-nmm", type=float, default=.5)
parser.add_argument("--compliant-weak-w-lo-deg-s", type=float, default=.05)
parser.add_argument("--compliant-weak-w-hi-deg-s", type=float, default=.30)
parser.add_argument("--compliant-weak-m-lo-nmm", type=float, default=.5)
parser.add_argument("--compliant-weak-m-hi-nmm", type=float, default=3.5)
parser.add_argument("--compliant-lat-deadband-n", type=float, default=0.05,
                    help="compliant: continuous deadband on the lateral force [N] (free-space 3 sigma 0.003 N)")
parser.add_argument("--compliant-moment-deadband-nmm", type=float, default=1.0,
                    help="compliant: continuous deadband on the tip moment [N*mm] (free-space 3 sigma 0.095 N*mm)")
parser.add_argument("--g3", action="store_true", help="G3 closed-loop insertion under exp g2b")
parser.add_argument("--g3-episodes", type=int, default=20)
parser.add_argument("--g3-policy", choices=("tactile", "ft"), default="tactile")
parser.add_argument("--g3-port", type=int, default=None)
parser.add_argument("--g3-max-corrections", type=int, default=5)
AppLauncher.add_app_launcher_args(parser)
SOFT_CONTACT_ATTACH_SCALE = .0017890077952723163
parser.add_argument("--fh-attach-ratio-scale", type=float, default=1.0,
                    help="Scale the gel-to-finger soft attachment strength ratio")
parser.add_argument("--fh-soft-contact", action="store_true",
                    help="Use the calibrated soft-attachment speed limits on deterministic L1")
parser.add_argument("--fh-soft-contact-fast", action="store_true",
                    help="Use faster normal strokes and shorter settled holds with --fh-soft-contact")
args = parser.parse_args()
if args.fh_soft_contact_fast and not args.fh_soft_contact:
    parser.error("--fh-soft-contact-fast requires --fh-soft-contact")
if not math.isfinite(args.fh_attach_ratio_scale) or args.fh_attach_ratio_scale <= 0.:
    parser.error("--fh-attach-ratio-scale must be finite and positive")
if args.fh_soft_contact:
    if args.fh_attach_ratio_scale >= 1.:
        parser.error("--fh-soft-contact requires --fh-attach-ratio-scale < 1")
    if args.fh_attach_ratio_scale != SOFT_CONTACT_ATTACH_SCALE:
        parser.error(f"--fh-soft-contact requires the calibrated attachment scale {SOFT_CONTACT_ATTACH_SCALE}")
    if args.fh_program != "vision_entry" or args.fh_agent != "l1":
        parser.error("--fh-soft-contact requires --fh-program vision_entry --fh-agent l1")
if not math.isfinite(args.wrist_cam_pitch_deg):
    parser.error("--wrist-cam-pitch-deg must be finite")
if args.fh_program == "vision_entry":
    if not args.skill or args.exp != "g2b" or args.skill_insert_mode != "fh":
        parser.error("vision_entry needs g2b --skill --skill-insert-mode fh")
    if args.wrist_cam_pitch_deg != 9 or args.fh_slide_approach_sign != -1:
        parser.error("vision_entry requires --wrist-cam-pitch-deg 9 --fh-slide-approach-sign -1")
    if args.skill_control_hold or args.skill_init_only or args.skill_vis_audit:
        parser.error("vision_entry runs its own observation and motion sequence")
if args.fh_vision_replay_motion and (args.fh_program != "vision_entry" or len(args.seeds) != 1):
    parser.error("--fh-vision-replay-motion requires vision_entry and one seed")
if args.fh_diag_log and args.fh_program != "vision_entry":
    parser.error("--fh-diag-log requires vision_entry")
if args.fh_slip_diag_log and args.fh_program != "vision_entry":
    parser.error("--fh-slip-diag-log requires vision_entry")
if args.fh_slip_correct and not args.fh_slip_detect:
    parser.error("--fh-slip-correct requires --fh-slip-detect")
if args.fh_slip_detect and args.fh_agent != "l1":
    parser.error("--fh-slip-detect requires --fh-agent l1")
if args.fh_fast_free_air and (args.fh_program != "vision_entry" or args.fh_vision_replay_motion
                             or args.fh_save_state_at or args.fh_resume_state or args.fh_stop_after_save):
    parser.error("--fh-fast-free-air requires vision_entry without motion replay or checkpoints")
if args.fh_l1_relax_turn and args.fh_agent not in ("l1", "escalate_l1"):
    parser.error("--fh-l1-relax-turn requires --fh-agent l1 or escalate_l1")
if args.fh_l1_align_tilt and args.fh_agent not in ("l1", "escalate_l1"):
    parser.error("--fh-l1-align-tilt requires --fh-agent l1 or escalate_l1")
if args.fh_vision_key_track and not args.fh_l1_align_tilt:
    parser.error("--fh-vision-key-track requires --fh-l1-align-tilt")
if (args.fh_align_normal or args.fh_cocked_seat_guard) and args.fh_agent != "l1":
    parser.error("F3f-10 switches require --fh-agent l1")
if args.fh_align_normal and not args.fh_vision_concave_mask:
    parser.error("--fh-align-normal requires --fh-vision-concave-mask")
if args.fh_cocked_seat_follow and not args.fh_cocked_seat_guard:
    parser.error("--fh-cocked-seat-follow requires --fh-cocked-seat-guard")
if args.fh_seat_depth_calibration is not None and (
        not args.fh_cocked_seat_guard
        or not all(math.isfinite(value) and value > 0 for value in args.fh_seat_depth_calibration)):
    parser.error("--fh-seat-depth-calibration requires the guard and four positive finite values")
if args.fh_seat_depth_calibration_diagnostic_only and args.fh_seat_depth_calibration is None:
    parser.error("--fh-seat-depth-calibration-diagnostic-only requires four calibration values")
if args.fh_agent != "off":
    if (args.fh_program != "vision_entry" or args.fh_vision_replay_motion or args.fh_save_state_at
            or args.fh_resume_state or args.fh_stop_after_save):
        parser.error("--fh-agent requires vision_entry without motion replay or checkpoints")
    if args.fh_agent in ("escalate", "escalate_l1", "full"):
        if args.fh_agent_dir is None:
            parser.error("--fh-agent-dir is required for escalate, escalate_l1 and full")
        if not math.isfinite(args.fh_agent_timeout_s) or args.fh_agent_timeout_s <= 0.:
            parser.error("--fh-agent-timeout-s must be positive and finite")
if args.fh_save_state_at or args.fh_resume_state or args.fh_stop_after_save:
    if args.fh_program != "vision_entry" or len(args.seeds) != 1 or args.fh_vision_replay_motion:
        parser.error("pre-descent checkpoints require vision_entry, one seed and no matched replay")
    if args.fh_save_state_at and args.fh_resume_state:
        parser.error("--fh-save-state-at and --fh-resume-state are exclusive")
    if args.fh_stop_after_save and not args.fh_save_state_at:
        parser.error("--fh-stop-after-save requires --fh-save-state-at")
args.enable_cameras = True
args.num_envs = 1
if args.skill:
    if args.exp != "g2b" or args.g3 or args.g2c:
        parser.error("--skill requires exp g2b and excludes --g3/--g2c")
    if args.eps_velocity is None:
        args.eps_velocity = .001
    if args.eps_velocity != .001 and not args.legacy_eps:
        parser.error("--skill requires --eps-velocity 1e-3 unless --legacy-eps is given")
    if not 0 < args.skill_gain <= 1 or not 0 < args.skill_step_deg <= 1 or args.skill_max_rot < 0:
        parser.error("skill needs 0 < gain <= 1, 0 < step <= 1 deg, nonnegative max rotations")
    if args.g2c_align_tol_deg is None:
        args.g2c_align_tol_deg = .1
    import math
    starts = (args.skill_start_offset_mm, args.skill_start_offset_dir_deg,
              args.skill_start_tilt_deg, args.skill_start_tilt_dir_deg)
    if not all(math.isfinite(x) for x in starts) or starts[0] < 0 or starts[2] < 0:
        parser.error("skill start values must be finite, magnitudes nonnegative")
if args.skill_vis_audit is not None:
    from skill_vis_audit import audit_poses
    try:
        args.skill_vis_audit = audit_poses(args.skill_vis_audit)
    except ValueError as exc:
        parser.error(str(exc))
    if not args.skill or args.skill_control_hold or args.skill_init_only or args.skill_readout_bundle is not None:
        parser.error("visibility audit needs plain --skill and excludes controls/init/readout")
if args.skill_barrier_floor:
    args.skill_log_markers = True
if (args.skill_log_markers or args.skill_barrier_floor or args.skill_init_only) and not args.skill:
    parser.error("S2 logging/diagnostic flags need --skill")
if args.skill_withdraw_residual and not args.skill:
    parser.error("--skill-withdraw-residual needs --skill")
if args.skill_control_hold:
    if not args.skill or args.g2c_squeeze_n is None:
        parser.error("--skill-control-hold needs --skill and --g2c-squeeze-n")
    if (args.skill_control_hold_s is None) == (args.skill_control_ref is None):
        parser.error("control needs exactly one of --skill-control-hold-s / --skill-control-ref")
    try:
        import skill_control as SC
        if args.skill_control_ref is not None:
            args.skill_control_ref = (CALLER_CWD / args.skill_control_ref).resolve()
            args.skill_control_hold_s = SC.reference_seconds(args.skill_control_ref)
        SC.hold_steps(args.skill_control_hold_s, 1. / 120.)
    except (OSError, ValueError, KeyError, IndexError) as error:
        parser.error(str(error))
elif args.skill_control_hold_s is not None or args.skill_control_ref is not None:
    parser.error("control timing flags need --skill-control-hold")
skill_truth_targets={t.strip().upper() for t in args.skill_truth_targets.split(',') if t.strip()}
if skill_truth_targets and (args.skill_readout_bundle is None or not skill_truth_targets<={'T1'}):
    parser.error('explicit truth targets require a readout bundle; only T1 is supported')
if skill_truth_targets & {t.strip().upper() for t in args.skill_readout_targets.split(',')}:
    parser.error('a target cannot be both readout and truth')
if args.skill_readout_iterative:
    if args.skill_readout_bundle is None or args.skill_t1_probe_bundle is None or args.skill_rim_probe=='none' or 'T1'not in {t.strip().upper()for t in args.skill_readout_targets.split(',')}:
        parser.error('iterative T1 requires readout T1, active probe and --skill-t1-probe-bundle')
    args.skill_t1_probe_bundle=(CALLER_CWD/args.skill_t1_probe_bundle).resolve()
elif args.skill_t1_probe_bundle is not None:
    parser.error('--skill-t1-probe-bundle needs --skill-readout-iterative')
if args.skill_probe_clear_bundle is not None:args.skill_probe_clear_bundle=(CALLER_CWD/args.skill_probe_clear_bundle).resolve()
if args.skill_rim_probe=='tilt' and args.skill_rim_probe_diagonals:parser.error('tilt uses four 0.5 mm dither legs')
if args.skill_rim_probe != 'none':
    if not args.skill or args.skill_insert_mode != 'compliant':parser.error('rim probe needs compliant skill')
    args.skill_log_markers=True
elif args.skill_rim_probe_only or args.skill_rim_probe_diagonals:
    parser.error('probe-only/diagonals needs --skill-rim-probe')
if args.skill_readout_bundle is not None:
    if not args.skill or args.skill_insert_mode != "compliant" or args.skill_oracle != "face":
        parser.error("readout requires --skill --skill-insert-mode compliant --skill-oracle face")
    # S3-CTL records withdrawal or a matched free-air hold with the same setup.
    # Control holds return before live readout decisions; withdrawal is post-task.
    if args.skill_barrier_floor:
        parser.error("readout excludes the privileged barrier maneuver")
    args.skill_readout_bundle = (CALLER_CWD / args.skill_readout_bundle).resolve()
    args.skill_log_markers = True
    from skill_s3_readout import LiveReadout
    try:
        skill_readout_template = LiveReadout(args.skill_readout_bundle, args.skill_readout_targets,probe_bundle=args.skill_t1_probe_bundle)
    except (ValueError, OSError, KeyError) as error:
        parser.error(str(error))
if args.skill_insert_mode != "stiff":
    if not args.skill:
        parser.error("--skill-insert-mode compliant needs --skill")
    import math
    if not (0 < args.skill_compliant_contact_n <= args.skill_compliant_f_ref_n < args.g2c_cap_n
            and 0 < args.skill_compliant_v_max_mm_s <= 2 and 0 < args.skill_compliant_max_s
            and all(math.isfinite(x) for x in (args.skill_compliant_contact_n, args.skill_compliant_f_ref_n,
                                               args.skill_compliant_v_max_mm_s, args.skill_compliant_max_s))):
        parser.error("compliant needs 0 < contact <= F_ref < cap, 0 < v_max <= 2 mm/s, positive budget")
    if not all(math.isfinite(x) and x >= 0 for x in (args.compliant_lat_deadband_n, args.compliant_moment_deadband_nmm)):
        parser.error("compliant deadbands must be finite and nonnegative")
if args.diagnostic_d_hat_mm is not None:
    import math
    if not math.isfinite(args.diagnostic_d_hat_mm) or args.diagnostic_d_hat_mm <= 0:
        parser.error("--diagnostic-d-hat-mm must be finite and positive")
if args.g3:
    if args.exp != "g2b" or args.g2c:
        parser.error("--g3 requires exp g2b and excludes --g2c")
    if args.g3_episodes < 1 or args.g3_max_corrections < 0:
        parser.error("G3 needs positive episodes and nonnegative corrections")
    if args.eps_velocity is None:
        args.eps_velocity = .003
    if not .0015 <= args.eps_velocity <= .003:
        # 1e-3 wedges even aligned pushes (11-16), so full insertion is unreachable there.
        parser.error("G3 requires --eps-velocity in [0.0015, 0.003]")
    if args.g3_port is None:
        args.g3_port = 9733 if args.g3_policy == "tactile" else 9734
    if not 1 <= args.g3_port <= 65535:
        parser.error("G3 port must be 1..65535")
if args.g2c_align_tol_deg is not None:
    if not (args.g2c or args.skill):
        parser.error("--g2c-align-tol-deg needs --g2c")
    if not 0.02 <= args.g2c_align_tol_deg <= 1.0:
        parser.error("G2c alignment tolerance must be within 0.02..1.0 degrees")
if args.exp == "g2b":
    if not 0 < args.g2b_speed_mm_s <= 2 or args.g2b_dirs < 1:
        parser.error("G2b requires 0 < speed <= 2 mm/s and at least one probe per state")
    if not 10 <= args.g2b_tilt_deg <= 15 or not 2 <= args.g2b_rock_deg <= 3:
        parser.error("G2b tilt must be 10..15 degrees and rock 2..3 degrees")
    if args.g2b_settle_timeout_s <= 0:
        parser.error("G2b settle timeout must be positive")
    if args.grasp_depth_mm == [None]:
        args.grasp_depth_mm = [0.05]
    if args.g2c or args.skill:
        if not all(0.005 <= d <= 0.05 for d in args.grasp_depth_mm):
            parser.error("G2c grasp depth must be within 0.005..0.05 mm")
        if not 0 < args.g2c_stop_n < args.g2c_cap_n <= 50 or not 0 < args.g2c_overtravel_mm <= 4:
            parser.error("G2c needs 0 < stop < cap <= 50 N and 0 < overtravel <= 4 mm")
        if args.g2c_squeeze_n is not None and not 5 <= args.g2c_squeeze_n <= 100:
            parser.error("G2c squeeze target must be within 5..100 N")
    elif args.grasp_depth_mm != [0.05]:
        parser.error("G2b requires --grasp-depth-mm 0.05")
    elif args.g2c_squeeze_n is not None:
        parser.error("--g2c-squeeze-n needs --g2c")
elif args.g2c:
    parser.error("--g2c runs under exp g2b")
    if args.arm_damping is None:
        args.arm_damping = 40
args.out = (CALLER_CWD / args.out).resolve()

app_launcher = AppLauncher(args)
simulation_app = app_launcher.app

import numpy as np  # noqa: E402
import torch  # noqa: E402
try:
    from . import g3_policy as G3
except ImportError:
    import g3_policy as G3
try:
    from . import skill_policy as SP, skill_verify as SV
except ImportError:
    import skill_policy as SP, skill_verify as SV
try:
    from . import compliant_insert as CI, skill_control as SC
except ImportError:
    import compliant_insert as CI, skill_control as SC
import dhat_probe_config as DP
import transforms3d as t3d  # noqa: E402

import envs.insert_HDMI as hdmi  # noqa: E402
from envs.utils import actor as actor_mod  # noqa: E402
from envs.utils.env_parser import build_task_env_cfg, load_task_config  # noqa: E402
from envs.utils.transforms import Pose, construct_grasp_pose  # noqa: E402

G = 9.8  # uipc gravity (UipcSimCfg.gravity), the reference for m g


def usd_mesh_volume(path: Path) -> float:
    """Closed-mesh volume [m^3] of every Mesh prim in a USD file (stage units -> metres)."""
    from pxr import Usd, UsdGeom

    stage = Usd.Stage.Open(str(path))
    mpu = UsdGeom.GetStageMetersPerUnit(stage)
    vol = 0.0
    for prim in stage.Traverse():
        if not prim.IsA(UsdGeom.Mesh):
            continue
        mesh = UsdGeom.Mesh(prim)
        pts = np.asarray(mesh.GetPointsAttr().Get(), dtype=np.float64)
        xf = np.asarray(UsdGeom.Xformable(prim).ComputeLocalToWorldTransform(0)).T
        pts = (pts @ xf[:3, :3].T + xf[:3, 3]) * mpu
        counts = np.asarray(mesh.GetFaceVertexCountsAttr().Get())
        idx = np.asarray(mesh.GetFaceVertexIndicesAttr().Get())
        o = 0
        for c in counts:
            f = idx[o:o + c]
            o += c
            for k in range(1, c - 1):
                a, b, d = pts[f[0]], pts[f[k]], pts[f[k + 1]]
                vol += np.dot(a, np.cross(b, d)) / 6.0
    return abs(vol)


# ---------------------------------------------------------------- recording
class Recorder:
    """Per control step: both gel wrenches (world), plug/gripper poses."""

    def __init__(self, task):
        self.task = task
        self.active = False
        self.rows: list[dict] = []
        orig_step = task._step

        self.frames: list[dict] = []
        self.marker_log = None

        def step(is_save: bool = True):
            orig_step(is_save)
            if getattr(task, "_vis_clearance_guard", None) is not None:
                task._update_render()
                task._vis_clearance_guard()
            observe_step = getattr(task, "_fh_observe_step", None)
            if observe_step is not None:
                observe_step()
            if self.active:
                self.rows.append(self.snapshot())
            if args.skill_control_hold and hasattr(task, 'inhand_after_grasp'):
                # Validate every physics step, including squeeze and setup. A failed
                # clearance guard invalidates the control; never silently repair it.
                task._update_render()
                depth = float((task.slot.vertices[:, 2].max() - task.prism.vertices[:, 2].min()) * 1000)
                SC.check_clearance(depth)
            if args.video_every > 0 and task.step_count % args.video_every == 0:
                self.frames.append(self.video_frame())
            if args.render_every > 0 and task.step_count % args.render_every == 0:
                task.sim.render()
            if (getattr(args, 'diagnostic_d_hat_mm', None) is not None
                    and task.step_count % 24 == 0 and hasattr(task, 'inhand_after_grasp')):
                task._update_render()
                forces = [np.asarray(task._tactile_manager.tactiles[f'{s}_tactile'].get_attachment_wrench()[0])
                          for s in ('left', 'right')]
                change = task.inhand_change()
                row = dict(step=int(task.step_count), phase=getattr(task, 'phase', task.atom_tag),
                    inhand_rotvec_deg=task.inhand_rotvec_deg().tolist(),
                    inhand_offset_mm=task.inhand_offset_mm().tolist(),
                    pad_force_N=[float(np.linalg.norm(f)) for f in forces],
                    prism=task.prism.get_pose().tolist(), gc=task._robot_manager.get_gripper_center_pose().tolist(),
                    **change)
                with (args.out/'diagnostic_grasp.jsonl').open('a') as f:
                    f.write(json.dumps(row)+'\n')
                alarm = DP.grasp_alarm(change['slip_mm'], row['pad_force_N'])
                if alarm:
                    print('[DHAT_PROBE_ABORT] '+alarm, flush=True)
                    raise RuntimeError('d_hat diagnostic grasp abort: '+alarm)

        task._step = step

    def snapshot(self) -> dict:
        t = self.task
        row = {"step": t.step_count, "phase": t.atom_tag}
        if args.exp == "g2b":
            # The articulation buffers behind get_gripper_center_pose are stale without this.
            if t.step_count % args.g2b_tactile_every != 0:
                t._update_render()
            row["phase"] = t.phase
            row["slot_top_z"] = float(t.slot.vertices[:, 2].max())
            row["time_s"] = float(t.step_count * t.uipc_sim.cfg.dt)
            if t.step_count % args.g2b_tactile_every == 0:
                row["tactile"] = tactile_frame(t)
                if args.skill_log_markers:
                    for pad in row["tactile"].values():
                        pad.pop("marker", None)
            if args.skill_log_markers and hasattr(t, '_skill_truth'):
                from skill_markers import MarkerLog
                if self.marker_log is None:
                    self.marker_log = MarkerLog()
                # Snapshot already rendered above (including odd tactile steps).
                self.marker_log.append(t.step_count, {side: t._tactile_manager.tactiles[f'{side}_tactile']
                    .get_observations(['marker'])['marker'].cpu().numpy() for side in ('left', 'right')})
        for side in ("left", "right"):
            sensor = t._tactile_manager.tactiles[f"{side}_tactile"]
            f, tau = sensor.get_contact_wrench()
            row[f"F_{side}"] = f.numpy().tolist()
            row[f"T_{side}"] = tau.numpy().tolist()
            row[f"gel_{side}"] = sensor.get_attach_pose().tolist()
            fw, tw = sensor.get_attachment_wrench()  # attachment-spring contact estimate, tared, unfiltered
            row[f"Fw_{side}"] = fw.tolist()
            row[f"Tw_{side}"] = tw.tolist()
            ff, tf = sensor.get_filtered_wrench()  # the ``force``/``torque`` observation (0.2 s mean)
            row[f"Ff_{side}"] = ff.numpy().tolist()
            row[f"Tf_{side}"] = tf.numpy().tolist()
        row["prism"] = t.prism.get_pose().tolist()
        row["gc"] = t._robot_manager.get_gripper_center_pose().tolist()
        row["plug_min_z"] = float(t.prism.vertices[:, 2].min())
        if args.exp == "g2b":  # commanded vs measured arm joints: separates tracking lag from hand compliance
            rm = t._robot_manager
            row["q"] = rm.robot.data.joint_pos[0, rm._arm_ids].tolist()
            q_cmd = getattr(t, "_q_cmd", None)
            row["q_cmd"] = None if q_cmd is None else q_cmd.tolist()
        if args.skill and hasattr(t, "_skill_truth"):
            row.update(t._skill_truth())
        return row

    def video_frame(self) -> dict:
        """JPEG head/wrist/tactile images + per-gel tared wrenches and plug/gc state for the dashboard video."""
        import cv2
        t = self.task
        t._update_render()
        enc = lambda img: cv2.imencode(".jpg", cv2.cvtColor(img, cv2.COLOR_RGB2BGR), [cv2.IMWRITE_JPEG_QUALITY, 88])[1]
        fr = {"step": t.step_count, "atom": t.atom_tag, "phase": getattr(t, "phase", "")}
        for name, cam in t._camera_manager.cameras.items():
            fr[f"cam_{name}"] = enc(cam.data.output["rgb"][0, ..., :3].cpu().numpy())
        for side in ("left", "right"):
            sensor = t._tactile_manager.tactiles[f"{side}_tactile"]
            fr[f"tac_{side}"] = enc(sensor.get_observations(["rgb_marker"])["rgb_marker"][..., :3].cpu().numpy())
            fw, tw = sensor.get_attachment_wrench()
            ff, tf = sensor.get_filtered_wrench()
            fr[f"Fw_{side}"], fr[f"Tw_{side}"] = np.asarray(fw), np.asarray(tw)
            fr[f"Ff_{side}"], fr[f"Tf_{side}"] = ff.numpy(), tf.numpy()
            fr[f"Fc_{side}"] = sensor.get_contact_wrench()[0].numpy()
        fr["prism"] = np.asarray(t.prism.get_pose().tolist())
        fr["gc"] = np.asarray(t._robot_manager.get_gripper_center_pose().tolist())
        fr["plug_min_z"] = float(t.prism.vertices[:, 2].min())
        fr["slot_top_z"] = float(t.slot.vertices[:, 2].max())
        fr["hole"] = np.asarray(t.hole_pose.tolist()) if hasattr(t, "hole_pose") else np.zeros(7)
        return fr

    def save_video(self, path: Path):
        if not self.frames:
            return
        np.save(path, np.array(self.frames, dtype=object), allow_pickle=True)
        self.frames = []

    def start(self):
        self.rows = []
        self.marker_log = None
        self.marker_sidecar = None
        self.active = True

    def stop(self) -> list[dict]:
        self.active = False
        if self.marker_log is not None:
            self.marker_sidecar = self.marker_log.save(args.out / f'markers_{self.marker_log.steps[0]}_{self.marker_log.steps[-1]}.npz')
            self.marker_log = None
        return self.rows


def tactile_frame(task) -> dict:
    """Marker field, press depth summary and wrench of both pads (render first)."""
    task._update_render()
    out = {}
    for side in ("left", "right"):
        s = task._tactile_manager.tactiles[f"{side}_tactile"]
        obs = s.get_observations(["marker", "press_depth", "force", "torque"])
        pd = obs["press_depth"].cpu().numpy()
        out[side] = {
            "marker": obs["marker"].cpu().numpy(),
            "press_depth_max": float(pd.max()),
            "press_depth_sum": float(pd.sum()),
            "press_depth_ds": pd[::8, ::8].astype(np.float32),
            "force": obs["force"].numpy(),
            "torque": obs["torque"].numpy(),
        }
    return out


# ---------------------------------------------------------------- task
class LabTask(hdmi.Task):
    """insert_HDMI with a controllable grasp; the stock _play_once is kept."""

    lab: dict = {}
    # measured in-hand pose of one nominal grasp (see calibrate_inhand); the blind expert aims with it
    inhand_calibrated: Pose | None = None

    def load_robot_and_sensors(self, cfg, mode="eval"):
        cfg = super().load_robot_and_sensors(cfg, mode=mode)
        if args.fh_attach_ratio_scale != 1.0:
            for tactile in cfg.robot.tactiles:
                attachment = tactile.gelpad_attachment_cfg
                attachment.constraint_strength_ratio *= args.fh_attach_ratio_scale
        return cfg

    def _setup_scene(self):
        super()._setup_scene()
        if not args.wrist_cam_pitch_deg:
            return
        from pxr import UsdGeom

        # The camera already exists in the robot USD. Author its standard
        # orient op before the camera view and render product initialize.
        stage = self.scene.stage
        robot_path = self.scene.env_prim_paths[0] + "/Robot"
        camera = stage.GetPrimAtPath(robot_path + "/WristCamera/Camera")
        hand = stage.GetPrimAtPath(robot_path + "/panda_hand")
        if not camera.IsValid() or camera.IsInstanceProxy() or not hand.IsValid():
            raise RuntimeError("Wrist camera pitch requires an editable Robot/WristCamera/Camera")
        xform = UsdGeom.Xformable(camera)
        orient = next(op for op in xform.GetOrderedXformOps() if op.GetOpType() == UsdGeom.XformOp.TypeOrient)
        self.stock_wrist_in_hand = np.linalg.solve(
            np.asarray(UsdGeom.Xformable(hand).ComputeLocalToWorldTransform(0)).T,
            np.asarray(xform.ComputeLocalToWorldTransform(0)).T,
        )
        stock = orient.Get()
        # USD/OpenGL and ROS optical frames share +X. The sweep rotates about -X.
        half_angle = -math.radians(args.wrist_cam_pitch_deg) / 2
        delta = type(stock)(math.cos(half_angle), type(stock.GetImaginary())(math.sin(half_angle), 0, 0))
        if not orient.Set(stock * delta):
            raise RuntimeError("USD rejected wrist camera pitch override")

        if args.fh_program == "vision_entry":
            # Same capture-only lens and live PhysX hand follow as F2b CaptureTask.
            from pxr import Gf
            from f2b_registration import OPTICAL, pitched_optical_mount

            self.vision_wrist_mount = pitched_optical_mount(self.stock_wrist_in_hand, args.wrist_cam_pitch_deg)
            lens = UsdGeom.Camera.Define(stage, self.scene.env_prim_paths[0] + "/F2dWristCamera")
            for key in UsdGeom.Camera.GetSchemaAttributeNames(includeInherited=False):
                value = camera.GetAttribute(key).Get()
                if value is not None:
                    lens.GetPrim().GetAttribute(key).Set(value)
            hand_world = np.asarray(UsdGeom.Xformable(hand).ComputeLocalToWorldTransform(0)).T
            initial = Pose.from_matrix(hand_world @ self.vision_wrist_mount @ OPTICAL)
            lens.AddTranslateOp().Set(Gf.Vec3d(*initial.p))
            lens.AddOrientOp().Set(Gf.Quatf(float(initial.q[0]), Gf.Vec3f(*initial.q[1:])))
            next(cfg for cfg in self.cfg.cameras if cfg.name == "wrist").prim_path = "/World/envs/env_.*/F2dWristCamera"

    def vision_hand_world(self):
        robot = self._robot_manager
        raw = robot.robot.root_physx_view.get_link_transforms()[0, robot._body_idx].cpu().numpy()
        return Pose(raw[:3], raw[[6, 3, 4, 5]])

    def _update_render(self):
        if args.fh_program == "vision_entry":
            wrist = self._camera_manager.cameras.get("wrist")
            if wrist is not None:
                self.vision_optical_pose = Pose.from_matrix(
                    self.vision_hand_world().to_transformation_matrix() @ self.vision_wrist_mount)
                optical = self.vision_optical_pose
                wrist.set_world_poses(optical.p[None].astype(np.float32),
                                      optical.q[None].astype(np.float32), convention="ros")
        super()._update_render()

    def vision_fixture_grasp(self):
        # Nominal pickup from the fixed stock spawn fixture and geometric grasp.
        nominal = Pose([.4, 0., .002], [1., 0., 0., 0.])
        gc = construct_grasp_pose(nominal.p + [0., 0., .012], nominal.R[:, 2], nominal.R[:, 0])
        ee = self._robot_manager.gripper_center_to_ee(gc)
        self.move(self.atom.open_gripper(.5))
        self.move(self.atom.move_to_pose(ee.add_bias([0., 0., .08], coord="world")))
        self.move(self.atom.move_to_pose(ee), time_dilation_factor=.5)
        self.move(self.atom.close_gripper())
        self.move(self.atom.move_by_displacement(z=.045), time_dilation_factor=.5)

    def pre_move(self):
        if args.fh_program == "vision_entry":
            if args.fh_resume_state is not None:
                return  # the checkpoint restores the grasped state; skip the fixture pick
            return self.vision_fixture_grasp()
        L = self.lab
        self.delay(10)
        self.move(self.atom.open_gripper(0.5))
        if L.get("grasp_rot_deg") is None:
            rot = self.rng.uniform(-np.pi / 18, np.pi / 18)  # the stock draw
        else:
            rot = np.deg2rad(L["grasp_rot_deg"])
        dx = L.get("grasp_dx_mm", 0.0) / 1000.0
        prism0 = self.prism.get_pose()
        target_pose = prism0.add_bias([dx, 0, 0.012]).add_rotation([0, rot, 0])
        m = target_pose.to_transformation_matrix()
        cpose = construct_grasp_pose(target_pose.p, m[:3, 2], m[:3, 0])
        nominal = prism0.add_bias([0, 0, 0.012])
        mn = nominal.to_transformation_matrix()
        self.nominal_gc = construct_grasp_pose(nominal.p, mn[:3, 2], mn[:3, 0])
        # nominal in-hand pose: plug in the frame of the nominal gripper centre
        self.inhand_nominal = prism0.rebase(self.nominal_gc)
        self.metadata["grasp_rot_deg"] = float(np.rad2deg(rot))
        self.metadata["grasp_dx_mm"] = dx * 1000
        cid = self.prism.register_point(cpose, type="contact")
        self.move(self.atom.grasp_actor(self.prism, contact_point_id=cid, is_close=False))
        self.move(self.atom.close_gripper())
        self.move(self.atom.move_by_displacement(z=L.get("lift", 0.02)))
        self.inhand_after_grasp = self._robot_manager.get_inhand_pose(self.prism)
        self.target_pose = self.slot.get_pose().add_bias([0.0, 0.0, 0.005])
        self.hole_pose = self.slot.get_pose().add_bias([0.0, 0.0, 0.0128])

    def inhand_change(self) -> dict:
        now = self._robot_manager.get_inhand_pose(self.prism)
        d = self.inhand_after_grasp.inv().to_transformation_matrix() @ now.to_transformation_matrix()
        ang = np.rad2deg(np.arccos(np.clip((np.trace(d[:3, :3]) - 1) / 2, -1, 1)))
        return {"slip_mm": float(np.linalg.norm(d[:3, 3]) * 1000), "slip_deg": float(ang)}

    def measured_grasp_angle(self) -> float:
        """Plug tilt in hand relative to the nominal grasp, signed about the plug y axis (deg)."""
        return float(self.inhand_rotvec_deg()[1])

    def inhand_rotvec_deg(self) -> np.ndarray:
        """Rotation vector [deg] of the plug in hand relative to the nominal grasp, in the nominal plug frame.

        The grasp deviation is commanded about the plug y axis, so component 1 is the signed grasp angle.
        (The old sign(dominant axis) form flipped sign whenever the dominant axis changed near 1 deg.)
        """
        now = self._robot_manager.get_inhand_pose(self.prism)
        d = self.inhand_nominal.inv().to_transformation_matrix() @ now.to_transformation_matrix()
        ax, ang = t3d.axangles.mat2axangle(d[:3, :3])
        return np.rad2deg(ang) * np.asarray(ax)

    def inhand_offset_mm(self) -> np.ndarray:
        """Plug translation in hand relative to the nominal grasp, nominal plug frame [mm]."""
        now = self._robot_manager.get_inhand_pose(self.prism)
        d = self.inhand_nominal.inv().to_transformation_matrix() @ now.to_transformation_matrix()
        return d[:3, 3] * 1000

    # -- experts
    def ideal_insert(self):
        """Privileged alignment in the air (settle + re-place until the plug xy error < 0.3 mm), then the stock push."""
        self.move(self.atom.place_actor(self.prism, target_pose=self.hole_pose, pre_dis=0.02, dis=0.01, is_open=False))
        self.align_in_air(self.hole_pose, height=0.002)
        # push along the slot axis (world -z): with an in-hand angle the ee's local z is not the plug axis
        self.move(self.atom.move_by_displacement(z=-0.005), time_dilation_factor=0.5)
        self.move(self.atom.move_by_displacement(z=-0.002), time_dilation_factor=0.5)
        self.delay(20)

    def align_in_air(self, hole: Pose, height: float, tol: float = 2.5e-4, iters: int = 6):
        """place_actor once, then settle and nudge by the measured plug xy error (privileged) until < tol."""
        self.move(self.atom.place_actor(self.prism, target_pose=hole, pre_dis=height, dis=height, is_open=False),
                  time_dilation_factor=0.5)
        errs = []
        for i in range(iters):
            self.delay(40)
            e = hole.p[:2] - self.prism.get_pose().p[:2]
            errs.append(float(np.linalg.norm(e)) * 1000)
            if np.linalg.norm(e) < tol:
                break
            self.move(self.atom.move_by_displacement(x=e[0], y=e[1]), time_dilation_factor=0.5)
        self.metadata["air_align_err_mm"] = errs

    def gc_target_for_plug(self, plug_pose: Pose) -> Pose:
        """Gripper-centre pose that puts the plug at plug_pose IF the grasp were nominal.

        Uses the calibrated nominal in-hand pose when available: the geometric ``inhand_nominal``
        misses the real grasp/lift offset (G1 2026-11-08: plug landed ~5.5 mm off at zero error).
        """
        inhand = self.inhand_calibrated if self.inhand_calibrated is not None else self.inhand_nominal
        return Pose.from_matrix(plug_pose.to_transformation_matrix() @ inhand.inv().to_transformation_matrix())

    def blind_insert(self, noise_mm: float, noise_dir: float):
        est = self.hole_pose.add_bias([noise_mm / 1000 * np.cos(noise_dir), noise_mm / 1000 * np.sin(noise_dir), 0.0], coord="world")
        self.metadata["slot_est_err"] = [noise_mm, float(np.rad2deg(noise_dir))]
        above = est.add_bias([0, 0, 0.012], coord="world")
        gc_goal = self.gc_target_for_plug(above)
        ee_above = self._robot_manager.gripper_center_to_ee(gc_goal)
        self.phase = "move_above_estimate"
        self.move(self.atom.move_to_pose(ee_above), time_dilation_factor=0.5)
        self.phase = "proprio_correct"
        # proprioceptive correction: move_to_pose lands the gripper centre off its goal (G1 2026-11-09:
        # ~5 mm in x); nudge by the gripper-centre error, which the robot knows from its own kinematics
        gc_errs = []
        for _ in range(4):
            self.delay(20)
            e = gc_goal.p[:2] - self._robot_manager.get_gripper_center_pose().p[:2]
            gc_errs.append(float(np.linalg.norm(e)) * 1000)
            if np.linalg.norm(e) < 2.5e-4:
                break
            self.move(self.atom.move_by_displacement(x=e[0], y=e[1]), time_dilation_factor=0.5)
        self.metadata["gc_xy_err_mm"] = gc_errs
        # straight down: 12 mm to the stock place height, then the stock 5 + 2 mm push
        self.phase = "descend_10mm"
        self.move(self.atom.move_by_displacement(z=-0.010), time_dilation_factor=0.5)
        self.contact_view = visibility_report(self)
        # privileged diagnostics only: tip-vs-hole xy error just before the push
        v = self.prism.vertices
        tip = v[v[:, 2] < v[:, 2].min() + 1e-3].mean(0)
        self.metadata["pre_push_plug_xy_err_mm"] = ((self.prism.get_pose().p[:2] - self.hole_pose.p[:2]) * 1000).tolist()
        self.metadata["pre_push_tip_xy_err_mm"] = ((tip[:2] - self.hole_pose.p[:2]) * 1000).tolist()
        self.phase = "blind_push_9mm"
        self.move(self.atom.move_by_displacement(z=-0.002 - 0.005), time_dilation_factor=0.5)
        self.move(self.atom.move_by_displacement(z=-0.002), time_dilation_factor=0.5)
        self.delay(20)


# ---------------------------------------------------------------- visibility
def slot_opening_points(task, n=9) -> np.ndarray:
    """Points on the slot opening plane (6 x 16 mm) and 2 mm down inside the gap, world frame."""
    sv = task.slot.vertices
    sp = task.slot.get_pose()
    local = (sv - sp.p) @ t3d.quaternions.quat2mat(sp.q)
    z_top = float(local[:, 2].max())
    m = sp.to_transformation_matrix()
    # opening axes: the HDMI plug's long axis decides; use both orientations of the 16 mm side
    xs = np.linspace(-2.5e-3, 2.5e-3, n)
    ys = np.linspace(-7.0e-3, 7.0e-3, n)
    pts = []
    for dz in (0.0, -2e-3):
        for x in xs:
            for y in ys:
                pts.append([x, y, z_top + dz])
    pts = np.asarray(pts)
    return pts @ m[:3, :3].T + m[:3, 3], z_top


def camera_pose_world(task, name) -> Pose:
    """Camera-to-world pose in ROS optical convention."""
    cam = task._camera_manager.cameras[name]
    if name == "wrist" and args.fh_program == "vision_entry":
        return task.vision_optical_pose
    if name == "wrist" and args.wrist_cam_pitch_deg and task.cfg.sim.use_fabric:
        # IsaacLab 2.x camera pose refresh reads USD by default. PhysX writes
        # the moving wrist mount to Fabric when Fabric is enabled.
        pos, quat = cam._view.get_world_poses(usd=False)
        optical = t3d.quaternions.qmult(quat[0].cpu().numpy(), [0, 1, 0, 0])
        return Pose(pos[0].cpu().numpy(), optical)
    return Pose(cam.data.pos_w[0].cpu().numpy(), cam.data.quat_w_ros[0].cpu().numpy())


def visibility_report(task, tol=1.5e-3, *, save_rgb=True) -> dict:
    """Fraction of slot-opening sample points each camera actually sees (depth test)."""
    task._update_render()
    pts, z_top = slot_opening_points(task)
    rep = {"z_top_local": z_top}
    for name, cam in task._camera_manager.cameras.items():
        K = cam.data.intrinsic_matrices[0].cpu().numpy()
        pose = camera_pose_world(task, name)
        depth = cam.data.output["depth"][0, :, :, 0].cpu().numpy()
        H, W = depth.shape
        pc = (pts - pose.p) @ pose.R
        vis, inview = 0, 0
        for p in pc:
            if p[2] <= 0:
                continue
            u, v = K[0, 0] * p[0] / p[2] + K[0, 2], K[1, 1] * p[1] / p[2] + K[1, 2]
            if not (0 <= u < W and 0 <= v < H):
                continue
            inview += 1
            d = depth[int(v), int(u)]
            if np.isfinite(d) and abs(d - p[2]) < tol:
                vis += 1
        rep[name] = {"in_view": inview, "visible": vis, "n": len(pts), "visible_frac": vis / max(1, len(pts))}
        if save_rgb:
            np.save(task._lab_out / f"cam_{name}_seed{task.cfg.seed}.npy", cam.data.output["rgb"][0].cpu().numpy())
    return rep


# ---------------------------------------------------------------- experiments
def build_task(task_class=LabTask):
    config, config_file = load_task_config(args.config, [])
    task_module, env_cfg, timing, save_dir = build_task_env_cfg("insert_HDMI", config, config_file.stem, "collect",
                                                                save_dir=args.out / "_task")
    env_cfg.save_frequency = 0
    env_cfg.video_frequency = 0
    env_cfg.render_frequency = 0
    if args.wrist_cam_pitch_deg:
        for camera in env_cfg.cameras:
            camera.update_latest_camera_pose = True
    env_cfg.reset_time_limit = 1200.0  # small eps_velocity slows the solver; the GPU is shared
    if args.eps_velocity is not None:
        env_cfg.uipc_sim.contact.eps_velocity = args.eps_velocity
    if getattr(args, 'diagnostic_d_hat_mm', None) is not None:
        DP.configure_contact(env_cfg.uipc_sim.contact, args.diagnostic_d_hat_mm)
        # Diagnostic visibility only; no material/solver-tolerance changes.
        env_cfg.uipc_sim.logger_level = 'Info'
    if args.arm_stiffness is not None:
        env_cfg.arm_stiffness = args.arm_stiffness
    if args.arm_damping is not None:
        env_cfg.arm_damping = args.arm_damping
    print(f"[lab] uipc contact: {env_cfg.uipc_sim.contact}", flush=True)
    if args.mass_g is not None:
        from envs._global import OBJECTS_ROOT
        vol = usd_mesh_volume(OBJECTS_ROOT / "HDMI.usd")
        density = args.mass_g / 1000.0 / vol
        print(f"[lab] HDMI volume {vol * 1e6:.3f} cm^3 -> density {density:.1f} kg/m^3 for {args.mass_g} g")
        orig = actor_mod.ActorManager.add_from_usd_file

        def add(self, name, asset_path, pose, *a, **kw):
            if name == "prism":
                kw["density"] = density
            return orig(self, name, asset_path, pose, *a, **kw)

        actor_mod.ActorManager.add_from_usd_file = add
        LabTask._lab_mass = {"volume_m3": vol, "density": density, "mass_kg": args.mass_g / 1000.0}
    task = task_class(env_cfg, mode="collect")
    if getattr(args, 'diagnostic_d_hat_mm', None) is not None:
        actual = float(task.uipc_sim.cfg.contact.d_hat) * 1000
        if abs(actual - args.diagnostic_d_hat_mm) > 1e-10:
            raise RuntimeError('diagnostic d_hat override did not reach task configuration')
        print('[DHAT_PROBE_CONFIG] '+json.dumps(dict(d_hat_mm=actual,
            eps_velocity=task.uipc_sim.cfg.contact.eps_velocity,
            friction=task.uipc_sim.cfg.contact.default_friction_ratio,
            logger_level=task.uipc_sim.cfg.logger_level)), flush=True)
    print(f"[lab] arm PD: stiffness {task.cfg.arm_stiffness} damping {task.cfg.arm_damping}", flush=True)
    task._lab_out = args.out
    try:  # mass as the simulator sees it: closed surface volume of the uipc mesh x density
        from uipc.geometry import extract_surface
        mesh = task.prism.body.uipc_meshes[0]
        surf = extract_surface(mesh)
        P = np.asarray(surf.positions().view()).reshape(-1, 3)
        T = np.asarray(surf.triangles().topo().view()).reshape(-1, 3)
        v = abs(np.einsum("ij,ij->i", P[T[:, 0]], np.cross(P[T[:, 1]], P[T[:, 2]])).sum() / 6)
        n_tet = mesh.tetrahedra().size() if hasattr(mesh, "tetrahedra") else -1
        LabTask._uipc_volume = v
        print(f"[lab] uipc prism surface volume {v * 1e6:.4f} cm^3, tets {n_tet}, density {task.prism.cfg.mass_density:.1f} "
              f"-> mass {v * task.prism.cfg.mass_density * 1000:.2f} g", flush=True)
    except Exception:
        traceback.print_exc()
    return task


def wrench_by_prim_type(task) -> dict:
    """Per libuipc contact primitive type: summed force [N] on both gels (diagnostic split of get_contact_wrench)."""
    from uipc import builtin, view
    from uipc.geometry import Geometry
    from envs.sensors.contact_force import gel_vertex_forces
    out = {}
    dt = float(task.uipc_sim.cfg.dt)
    for side in ("left", "right"):
        sensor = task._tactile_manager.tactiles[f"{side}_tactile"]
        sensor.get_contact_wrench()  # builds the cached feature
        feature, prim_types, grad_geo = sensor._contact_feature
        geo = sensor._gel_geometry()
        offset = int(view(geo.meta().find(builtin.global_vertex_offset))[0])
        n = geo.vertices().size()
        for pt in prim_types:
            feature.contact_gradient(pt, grad_geo)
            ids, grads = grad_geo.instances().find("i"), grad_geo.instances().find("grad")
            if ids is None or grads is None:
                continue
            _, f = gel_vertex_forces(view(ids), view(grads), offset, n)
            out[f"{side}:{pt}"] = (f.sum(0) / dt**2).round(4).tolist()
    return out


def _geo_range(task, obj_id) -> tuple[int, int]:
    from uipc import builtin, view
    geo = task.uipc_sim.scene.geometries().find(obj_id)[0].geometry()
    return int(view(geo.meta().find(builtin.global_vertex_offset))[0]), geo.vertices().size()


def wrench_by_body(task) -> dict:
    """Contact force [N] per (primitive type, body) over ALL exported contact rows, plus the plug's soft-constraint state.

    Bodies by global vertex range: gel_left, gel_right, plug, slot, other. If the plug only touches the gels,
    plug == -(gel_left + gel_right) and other == 0; the column sum over all bodies must be ~0 (action = reaction).
    """
    from uipc import builtin, view
    from uipc.geometry import Geometry
    from uipc.core import ContactSystemFeature
    feature = task.uipc_sim.world.features().find(ContactSystemFeature)
    grad_geo = Geometry()
    ranges = {f"gel_{s}": _geo_range(task, task._tactile_manager.tactiles[f"{s}_tactile"].gelpad.obj_id) for s in ("left", "right")}
    ranges["plug"] = _geo_range(task, task.prism.body.obj_id)
    ranges["slot"] = _geo_range(task, task.slot.body.obj_id)
    dt2 = float(task.uipc_sim.cfg.dt) ** 2
    out = {"by_type": {}, "total": {k: np.zeros(3) for k in list(ranges) + ["other"]}}
    for pt in feature.contact_primitive_types():
        feature.contact_gradient(pt, grad_geo)
        ids, grads = grad_geo.instances().find("i"), grad_geo.instances().find("grad")
        if ids is None or grads is None:
            continue
        ids = np.asarray(view(ids)).reshape(-1)
        f = -np.asarray(view(grads), dtype=np.float64).reshape(-1, 3) / dt2
        rest = np.ones(len(ids), bool)
        row = {}
        for k, (o, n) in ranges.items():
            hit = (ids >= o) & (ids < o + n)
            rest &= ~hit
            row[k] = f[hit].sum(0)
        row["other"] = f[rest].sum(0)
        for k, v in row.items():
            out["total"][k] += v
        out["by_type"][str(pt)] = {k: v.round(4).tolist() for k, v in row.items() if np.abs(v).max() > 1e-6}
    out["total"] = {k: v.round(4).tolist() for k, v in out["total"].items()}
    try:
        geo = task.prism.body.geo_slot_list[0].geometry()
        c = geo.instances().find(builtin.is_constrained)
        out["plug_is_constrained"] = None if c is None else np.asarray(view(c)).reshape(-1).tolist()
        out["plug_constraint_active"] = bool(task.prism.body.constraint.active)
    except Exception as e:  # diagnostic only
        out["plug_constraint_err"] = repr(e)
    return out


def attach_check(task) -> dict:
    """Constrained/fixed vertex counts vs the configured attachment indices (diagnostic)."""
    from uipc import builtin, view
    out = {}
    try:
        for side in ("left", "right"):
            sensor = task._tactile_manager.tactiles[f"{side}_tactile"]
            geo = sensor._gel_geometry()
            c = np.asarray(view(geo.vertices().find(builtin.is_constrained))).reshape(-1)
            fx = geo.vertices().find(builtin.is_fixed)
            idx = np.asarray(sensor.gelpad.constraint.attachment_points_idx).reshape(-1)
            out[side] = {"n_vert": int(len(c)), "n_constrained": int((c != 0).sum()), "n_attach_idx": int(len(idx)),
                         "constrained_not_in_idx": int(np.setdiff1d(np.nonzero(c)[0], idx).size),
                         "n_fixed": None if fx is None else int((np.asarray(view(fx)) != 0).sum())}
    except Exception as e:
        out["err"] = repr(e)
    return out


def run_weight(task, rec, seed):
    """Hold 5 s; static mean over the last 2 s and a per-step m(g + a) check from the plug's z motion."""
    task.lab = {"grasp_rot_deg": 0.0, "lift": 0.05}
    task.reset(seed=seed)
    rec.start()
    task.delay(360)
    body_log = []
    for _ in range(12):  # body split sampled every 20 steps over the 240-step tail
        task.delay(20)
        body_log.append(wrench_by_body(task))
    rows = rec.stop()
    m = getattr(LabTask, "_lab_mass", {}).get("mass_kg", float("nan"))
    dt = float(task.uipc_sim.cfg.dt) * task._active_decimation
    z = np.array([r["prism"][2] for r in rows])
    acc = np.gradient(np.gradient(z, dt), dt)
    fl = np.array([r["F_left"] for r in rows])
    fr = np.array([r["F_right"] for r in rows])
    s = fl + fr
    tail = slice(-240, None)
    pred = -m * (G + acc)

    def sum_tail(key):
        return np.array([r[f"{key}_left"] for r in rows[tail]]) + np.array([r[f"{key}_right"] for r in rows[tail]])
  # force on the gels along z = -(m g + m a)
    return {
        "mean_F_left": fl[tail].mean(0).tolist(), "mean_F_right": fr[tail].mean(0).tolist(),
        "mean_F_sum": s[tail].mean(0).tolist(), "std_F_sum": s[tail].std(0).tolist(),
        "squeeze_N": float(np.linalg.norm(fl[tail].mean(0))),
        "cancel_ratio": float(np.linalg.norm(s[tail].mean(0)[:2]) / np.linalg.norm(fl[tail].mean(0))),
        "expected_N": m * G,
        "static_err_pct": float((-s[tail, 2].mean() - m * G) / (m * G) * 100),
        "plug_z_pp_mm_tail": float(np.ptp(z[tail]) * 1000),
        "dyn_rmse_N": float(np.sqrt(np.mean((s[2:-2, 2] - pred[2:-2]) ** 2))),
        # attachment-spring contact estimate (sensor force/torque source): unfiltered per step and the 0.2 s mean
        "attach_contact_sum_mean": sum_tail("Fw").mean(0).tolist(),
        "attach_contact_sum_std": sum_tail("Fw").std(0).tolist(),
        "filtered_contact_sum_mean": sum_tail("Ff").mean(0).tolist(),
        "filtered_contact_sum_std": sum_tail("Ff").std(0).tolist(),
        "force_tare": getattr(task, "force_tare", None),
        "attach_check": attach_check(task),
        "by_prim_type_last": wrench_by_prim_type(task),
        "by_body_last": body_log[-1],
        "by_body_tail_mean": {k: np.mean([b["total"][k] for b in body_log], 0).round(4).tolist() for k in body_log[-1]["total"]},
        "plug_rel_gc_z_drift_mm_tail": float((rows[-1]["prism"][2] - rows[-1]["gc"][2] - rows[-240]["prism"][2] + rows[-240]["gc"][2]) * 1000),
        "gc_z_pp_mm_tail": float(np.ptp([r["gc"][2] for r in rows[-240:]]) * 1000),
        "trace": rows,
    }


def run_ideal(task, rec, seed, grasp_rot=None, dx=0.0):
    task.lab = {"grasp_rot_deg": grasp_rot, "grasp_dx_mm": dx}
    task.reset(seed=seed)
    rec.start()
    task.ideal_insert()
    rows = rec.stop()
    ok = bool(task.plan_success and task.check_success())
    return {"success": ok, **task.inhand_change(), "meta": dict(task.metadata), "trace": rows}


def calibrate_inhand(task, seed) -> dict:
    """One nominal grasp (0 deg, 0 mm), settle, and keep the measured in-hand pose as the blind expert's prior.

    The blind expert knows this typical grasp, not the per-episode grasp deviation.
    """
    task.lab = {"grasp_rot_deg": 0.0, "grasp_dx_mm": 0.0}
    task.reset(seed=seed)
    task.delay(40)
    task.inhand_calibrated = task._robot_manager.get_inhand_pose(task.prism)
    d = task.inhand_nominal.inv().to_transformation_matrix() @ task.inhand_calibrated.to_transformation_matrix()
    return {"seed": seed, "inhand_calibrated": task.inhand_calibrated.tolist(),
            "inhand_nominal": task.inhand_nominal.tolist(),
            "calib_minus_nominal_mm": (d[:3, 3] * 1000).tolist(),
            "calib_minus_nominal_deg": float(np.rad2deg(np.arccos(np.clip((np.trace(d[:3, :3]) - 1) / 2, -1, 1))))}


def run_blind(task, rec, seed, grasp_rot, dx, noise_mm):
    task.lab = {"grasp_rot_deg": grasp_rot, "grasp_dx_mm": dx}
    task.reset(seed=seed)
    rec.frames = []
    # error direction varies over the (seed, grasp angle, grasp offset) grid, reproducibly
    key = [10_000 + seed, int(round((grasp_rot or 0) * 10)) + 1000, int(round(dx * 10)) + 1000]
    ndir = np.random.default_rng(key).uniform(0, 2 * np.pi)
    rec.start()
    task.blind_insert(noise_mm, ndir)
    rows = rec.stop()
    ok = bool(task.plan_success and task.check_success())
    return {"success": ok, **task.inhand_change(), "meta": dict(task.metadata),
            "visibility": getattr(task, "contact_view", None), "trace": rows}


def wrench_stats(rows: list[dict]) -> dict:
    """Mean / std / peak-to-peak of the tared attachment wrench (raw and 0.2 s filtered) per gel and summed."""
    out = {}
    for key in ("Fw", "Ff", "Tw", "Tf"):
        per = {side: np.array([r[f"{key}_{side}"] for r in rows], float) for side in ("left", "right")}
        per["sum"] = per["left"] + per["right"]
        for name, a in per.items():
            out[f"{key}_{name}"] = {"mean": a.mean(0).tolist(), "std": a.std(0).tolist(),
                                    "p2p": (a.max(0) - a.min(0)).tolist(), "norm_std": float(np.linalg.norm(a - a.mean(0), axis=1).std())}
    return out


def run_grasp(task, rec, seed, grasp_rot, dx):
    """G2a: grasp imprint vs in-hand pose, static-hold force noise, and in-hand slip during a transport move.

    No contact with the socket; labels are privileged (in-hand pose vs the nominal grasp).
    """
    task.lab = {"grasp_rot_deg": grasp_rot, "grasp_dx_mm": dx}
    task.reset(seed=seed)
    rec.frames = []
    task.phase = "settle"
    task.delay(40)
    imprint = tactile_frame(task)
    lab0 = {"rotvec_deg": task.inhand_rotvec_deg().tolist(), "offset_mm": task.inhand_offset_mm().tolist()}
    task.phase = "hold"
    rec.start()
    hold_tac = []
    if args.hold_tactile:
        for _ in range(args.hold_steps):
            task._step(False)
            fr = tactile_frame(task)
            hold_tac.append({side: {k: fr[side][k] for k in ("marker", "press_depth_max", "press_depth_sum", "press_depth_ds")}
                             for side in ("left", "right")})
    else:
        task.delay(args.hold_steps)
    hold = rec.stop()
    noise = wrench_stats(hold)
    task.phase = "transport"
    tx, ty, tz = (v / 1000 for v in args.transport_mm)
    ref = task._robot_manager.get_inhand_pose(task.prism)
    rec.start()
    task.move(task.atom.move_by_displacement(x=tx, y=ty, z=tz))
    task.move(task.atom.move_by_displacement(x=-tx, y=-ty, z=-tz))
    task.delay(40)
    trace = rec.stop()
    now = task._robot_manager.get_inhand_pose(task.prism)
    d = ref.inv().to_transformation_matrix() @ now.to_transformation_matrix()
    slip = {"slip_mm": float(np.linalg.norm(d[:3, 3]) * 1000),
            "slip_deg": float(np.rad2deg(np.arccos(np.clip((np.trace(d[:3, :3]) - 1) / 2, -1, 1))))}
    imprint2 = tactile_frame(task)
    lab1 = {"rotvec_deg": task.inhand_rotvec_deg().tolist(), "offset_mm": task.inhand_offset_mm().tolist()}
    sample = {"grasp_rot_cmd": grasp_rot, "grasp_dx_cmd": dx, "seed": seed, "grasp_depth_mm": float(task.cfg.adaptive_grasp_depth_threshold),
              "hold_tactile": hold_tac,
              "imprint": imprint, "label": lab0, "imprint_after": imprint2, "label_after": lab1,
              "noise": noise, "slip": slip, "plan_success": bool(task.plan_success),
              "hold": [{k: r[k] for k in ("step", "Fw_left", "Fw_right", "Ff_left", "Ff_right", "Tw_left", "Tw_right", "F_left", "F_right", "gel_left", "gel_right",
                                         "prism", "gc")} for r in hold]}
    summary = {"label": lab0, "slip": slip, "plan_success": bool(task.plan_success),
               "Fw_sum_norm_std_N": noise["Fw_sum"]["norm_std"], "Ff_sum_norm_std_N": noise["Ff_sum"]["norm_std"],
               "Fw_sum_mean_N": noise["Fw_sum"]["mean"], "Fw_left_std_N": noise["Fw_left"]["std"]}
    return sample, summary, trace


def run_press(task, rec, seed, grasp_rot, dx):
    """One grasp, then 8 directions x offsets of rim presses with the wrist kept vertical."""
    task.lab = {"grasp_rot_deg": grasp_rot, "grasp_dx_mm": dx}
    task.reset(seed=seed)
    rec.frames = []
    samples = []
    slot_top = float(task.slot.vertices[:, 2].max())
    for k in range(args.press_dirs):
        phi = 2 * np.pi * k / args.press_dirs
        for off in args.press_offsets_mm:
            # privileged: where is the plug's lowest point relative to the plug origin right now?
            plug = task.prism.get_pose()
            low = task.prism.vertices[np.argmin(task.prism.vertices[:, 2])]
            # tip footprint centre (xy) = mean of the lowest 1 mm of vertices
            v = task.prism.vertices
            tip = v[v[:, 2] < v[:, 2].min() + 1e-3].mean(0)
            hole_xy = task.hole_pose.p[:2]
            goal_xy = hole_xy + off / 1000 * np.array([np.cos(phi), np.sin(phi)])
            gc = task._robot_manager.get_gripper_center_pose()
            dxy = goal_xy - tip[:2]
            # start 3 mm above the rim, wrist orientation unchanged (vertical)
            dz_start = (slot_top + 0.003) - low[2]
            task.phase = f"to_rim dir {np.rad2deg(phi):.0f} off {off}"
            task.move(task.atom.move_by_displacement(x=dxy[0], y=dxy[1], z=dz_start), time_dilation_factor=0.5)
            # labelling only (privileged): the arm lands mm off its goal, so nudge the tip onto goal_xy
            # and its lowest point onto 3 mm above the rim (the plug can settle in hand after the move)
            tip_errs = []
            for _ in range(5):
                task.delay(20)
                v = task.prism.vertices
                tip = v[v[:, 2] < v[:, 2].min() + 1e-3].mean(0)
                e = goal_xy - tip[:2]
                ez = (slot_top + 0.003) - float(v[:, 2].min())
                tip_errs.append(float(np.linalg.norm(e)) * 1000)
                if np.linalg.norm(e) < 2.5e-4 and abs(ez) < 2.5e-4:
                    break
                task.move(task.atom.move_by_displacement(x=e[0], y=e[1], z=ez), time_dilation_factor=0.5)
            achieved = (tip[:2] - hole_xy) * 1000
            plug = task.prism.get_pose()  # reference for "inserted": the pose just before the press
            pre = tactile_frame(task)
            pre_inhand = task.measured_grasp_angle()
            pre_rotvec = task.inhand_rotvec_deg()
            rec.start()
            task.phase = f"press dir {np.rad2deg(phi):.0f} off {off}"
            # stop 1 mm above the rim for a near-edge, no-contact sample, then press on
            task.move(task.atom.move_by_displacement(z=-0.002), time_dilation_factor=0.25)
            task.delay(10)
            near = tactile_frame(task)
            near_gap = float(task.prism.vertices[:, 2].min() - slot_top)
            task.move(task.atom.move_by_displacement(z=-(0.001 + args.press_depth_mm / 1000)), time_dilation_factor=0.25)
            task.delay(10)
            rows = rec.stop()
            peak = tactile_frame(task)
            gap = float(task.prism.vertices[:, 2].min() - slot_top)
            samples.append({
                "dir_deg": float(np.rad2deg(phi)), "offset_mm": off, "grasp_rot_cmd": grasp_rot,
                "grasp_angle_meas_deg": task.measured_grasp_angle(), "grasp_angle_pre_deg": pre_inhand,
                "pre": pre, "peak": peak, "gap_at_peak_mm": gap * 1000,
                "near": near, "near_gap_mm": near_gap * 1000, "press_depth_mm": args.press_depth_mm,
                "inhand_rotvec_pre_deg": pre_rotvec.tolist(), "inhand_rotvec_deg": task.inhand_rotvec_deg().tolist(),
                "tip_align_err_mm": tip_errs, "achieved_offset_xy_mm": achieved.tolist(),
                "plug_inserted": bool(task.prism.get_pose().p[2] < plug.p[2] - 0.004),
                "trace": rows,
            })
            task.phase = "lift"
            task.move(task.atom.move_by_displacement(z=0.008), time_dilation_factor=0.5)
            if not task.plan_success:
                return samples, "plan_fail"
    return samples, "ok"


def run_g2b(task, rec, seed, grasp_rot, dx):
    """Privileged collector only; force checks and observations at every physics/control step.

    Retiming uses FK paths of both pad centres and gc plus 2 cm rotational sweep,
    including the current joint position. Unlike task.move, a threshold interrupts the joint path.
    Hard caps are checked after each solve: an overshoot invalidates the grasp.
    """
    control_lift = .0045 if args.skill_control_hold else 0.
    CLEAR = (max(p["height_mm"] for p in args.skill_vis_audit) / 1000 if args.skill_vis_audit else 0.0015 + control_lift)  # control repeats setup translated above the socket
    # force stops [N] under the 15 / 15 N gates. The probe gate was 10 N, but any lateral move with the tip
    # pinned builds 5-7 N of shear on top of the 3-6 N normal load, so |F| < 10 N forbade lateral probing.
    CAP, PUSH_CAP = 14.0, 14.0
    FREE_SPEED = 0.01  # [m/s] for lifts once clear of contact (not recorded)
    HOLD, HOLD_STEP = (3.0, 6.0), 3e-6  # light-touch band [N] and max servo rate [m/step] during rock/dither
    HOLD_KP, HOLD_KD, HOLD_DOWN = 0.3e-6, 10e-6, 0.75e-6  # [m/N per step], [m per N change], max descent [m/step]
    HOLD_RELIEF, HOLD_RELIEF_MAX = 8.0, 600  # [N] pause-and-back-off threshold; max relief steps per segment
    # Withdrawal: a recorded 1 mm lift ended with inserted plugs still ~1.5 mm in the slot and hid jams
    # (full run 11-15: -18 N extraction, 10 N never released). Pull slowly until clear instead, and treat
    # extraction resistance > JAM as a jam: stop, turn upright on the hole axis in place, retry.
    # Stall (11-16): in the full run 11/96 dither moves built 11-13 N of lateral load ~0.45 mm into a slot-axis-1
    # move (tip blocked) and |F| hit the 14 N cap; the cap -> recover path turned the plug in hand (2 invalid
    # placements) and dropped 7 probes. A blocked move is the probe's answer: end that move just under the cap
    # and go on. Only near-cap moves change (a lateral 8 N stop would have cut 73/96 dither moves, smoke v16).
    STALL_DITHER, STALL_PUSH = 13.5, 13.9  # [N] |F|; the push otherwise ends at 12 N normal
    # Path check (11-16): in the fix run a 4 mm lift came back from the planner as a 0.1-0.2 rad null-space
    # swing; gc went 3 mm down and 4 mm sideways into the face (127-267 N) and knocked the plug in hand.
    # Plans whose gc path leaves the straight segment by more than PATH_DEV_MAX are replaced by a damped
    # least-squares straight-line path; ordinary plans (gc deviation well under this) are untouched.
    PATH_DEV_MAX = 0.0005  # [m]
    path_fixes = []
    JAM, JAM_TRIES, LIFT_MAX = 10.0, 3, 0.004  # [N] signed tension (clean aligned pulls peak <= 8.3 N), retries, max pull [m]
    if args.g2c or args.g3 or args.skill:  # extraction from ~9.5 mm runs 8-10 N of wall friction (sweep1): a 10 N jam test looped on unjam
        JAM = 20.0
    if task.cfg.arm_stiffness >= 1e4:  # stiff (eval) PD tracks within a step: no lag to guard against
        HOLD_KP, HOLD_DOWN = 0.5e-6, 2e-6
    task._g2b_partial = []
    task.lab = {"grasp_rot_deg": grasp_rot, "grasp_dx_mm": dx}
    task.reset(seed=seed)
    rec.frames = []
    robot = task._robot_manager
    dt = float(task.uipc_sim.cfg.dt)
    speed = args.g2b_speed_mm_s / 1000
    slot_R = task.slot.get_pose().R
    normal = slot_R[:, 2]
    if normal[2] < 0:
        normal = -normal
    top = float(task.slot.vertices[:, 2].max())
    # G2c: hole floor = lowest slot vertex inside the opening (slot frame |x| < 3, |y| < 6 mm) above the base plate
    local = (task.slot.vertices - task.hole_pose.p) @ slot_R
    inner = local[(np.abs(local[:, 0]) < 0.003) & (np.abs(local[:, 1]) < 0.006)]
    floor_z = float(inner[inner[:, 2] > inner[:, 2].min() + 0.001][:, 2].min() + task.hole_pose.p[2]) if args.g2c or args.g3 or args.skill else None
    hole_depth = top - floor_z if args.g2c or args.g3 or args.skill else None
    if (args.g2c or args.g3 or args.skill) and not 0.003 < hole_depth < 0.015:
        raise RuntimeError(f"G2c hole depth {hole_depth * 1000:.2f} mm out of range")
    grip_depth = float(task.cfg.adaptive_grasp_depth_threshold)
    samples = []
    task._g2b_partial = samples
    baseline = np.zeros(3)
    last = {"signed": 0.0}

    def force():
        f = sum((np.asarray(task._tactile_manager.tactiles[f"{side}_tactile"].get_attachment_wrench()[0])
                 for side in ("left", "right")), np.zeros(3))
        # Remove the settled weight/support reading only for normal contact control.
        last["signed"] = float(np.dot(f - baseline, normal))  # + compression, - extraction resistance
        return float(abs(last["signed"])), float(np.linalg.norm(f))

    def squeeze():
        """Per-pad grip squeeze [N]: half the difference of the two attachment wrenches (frame-free)."""
        fl, fr = (np.asarray(task._tactile_manager.tactiles[f"{side}_tactile"].get_attachment_wrench()[0])
                  for side in ("left", "right"))
        return float(0.5 * np.linalg.norm(fl - fr))

    def loosen(target, step=2e-6, sub=3, max_open=1.5e-3):
        """Open the gripper in 2 um steps (3 sim steps each) until the squeeze is <= target; then settle.
        The gel is soft in squeeze (~0.23 N/um): 300 um only took 124 N to 56 N (11-16)."""
        task.phase = "grip"
        # Start from the drive target, not the measured position: the squeeze is the drive pulling the
        # fingers towards a target inside the gel, so jumping the target to the measured position drops it.
        q0 = robot.robot.data.joint_pos_target[0, robot._gripper_ids].detach().clone()
        gap_um = float((robot.get_gripper_qpos_all() - q0).abs().max()) * 1e6
        q = q0.clone()
        log = []
        while squeeze() > target and float((q - q0).max()) < max_open:
            q = q + step
            robot.set_gripper(q, force=False)
            for _ in range(sub):
                task._step(False)
            if len(log) < 400 and round(float((q - q0).max()) / step) % 10 == 0:
                log.append([round(float((q - q0).max()) * 1e6), round(squeeze(), 2),
                            round(float((robot.get_gripper_qpos_all() - q0).max()) * 1e6, 2)])
        print(f"[g2c] loosen log (opened_um, squeeze_N, measured_um): {log}", flush=True)
        return {"target_N": target, "target_gap_um": gap_um, "opened_um": float((q - q0).max()) * 1e6, "settled": settle(), "after_N": squeeze()}

    def settle():
        task.phase = "settle"
        task._update_render()
        prev = np.asarray(robot.get_gripper_center_pose().p).copy()
        quiet = 0
        for _ in range(int(args.g2b_settle_timeout_s / dt)):
            if not task.plan_success:
                raise RuntimeError("G2b task failed during settle")
            task._step(False)
            task._update_render()
            now = np.asarray(robot.get_gripper_center_pose().p).copy()
            quiet = quiet + 1 if np.linalg.norm(now - prev) < 2e-6 else 0
            prev = now
            if quiet >= 24:  # 0.2 s continuous quiet, not a single alternating friction step
                return True
        return False

    def travel(goal, phase, stop_normal=None, cap=10.0, v=None, hold=None, jam=None, until=None, stall=None,
               straight=False, from_command=False):
        task.phase = phase
        if phase in ("skill_rotate", "skill_face_rotate", "skill_start_rotate"):
            task._skill_rotate_goal = goal
        task._update_render()
        if not straight:
            plan = robot.plan_arm(goal)
            if plan["status"] == "Fail":
                raise RuntimeError(f"G2b planning failed: {phase}")
        q0 = (task._q_cmd if from_command else robot.robot.data.joint_pos[0, robot._arm_ids]).detach().clone()
        qs = q0[None] if straight else torch.cat([q0[None], plan["position"]], dim=0)
        # FK is at the EE (13 cm above gc), so track the actual pad/gc points.
        # An EE arc-length limit alone would needlessly slow rocking about gc.
        ee = commanded_ee_pose(q0) if from_command else robot.get_ee_pose()
        centres = [robot.get_gripper_center_pose().p] + [
            np.asarray(task._tactile_manager.tactiles[f"{side}_tactile"].get_attach_pose().p)
            for side in ("left", "right")]

        def sweep(qs):
            fk = robot.planner.motion_gen.kinematics.get_state(qs)
            xyz = fk.ee_position.detach().cpu().numpy().astype(np.float64)
            quat = fk.ee_quaternion.detach().cpu().numpy().astype(np.float64)
            quat /= np.linalg.norm(quat, axis=1, keepdims=True)
            rotations = np.stack([t3d.quaternions.quat2mat(q) for q in quat])
            return xyz, quat, [xyz + np.einsum("tij,j->ti", rotations, ee.R.T @ (p - ee.p)) for p in centres]

        xyz, quat, paths = sweep(qs)
        dev = line_deviation(paths[0])
        if straight or dev > PATH_DEV_MAX:  # FK frame = world translated (root has no rotation)
            R0 = t3d.quaternions.quat2mat(quat[0])
            qs = straight_qs(q0, xyz[0] + (goal.p - ee.p), goal.R @ ee.R.T @ R0)
            xyz, quat, paths = sweep(qs)
            path_fixes.append([phase, round(dev * 1000, 2), round(line_deviation(paths[0]) * 1000, 2)])
        if getattr(task, "_vis_clearance_guard", None) is not None:
            from skill_vis_audit import plane_clearance
            vertices = np.asarray(task.prism.vertices).copy()
            R_start = t3d.quaternions.quat2mat(quat[0])
            for point, orientation in zip(xyz, quat):
                rotation = t3d.quaternions.quat2mat(orientation) @ R_start.T
                predicted = (vertices - ee.p) @ rotation.T + ee.p + point - xyz[0]
                plane_clearance(predicted, task.slot.vertices, normal)
        ds = np.max([np.linalg.norm(np.diff(p, axis=0), axis=1) for p in paths], axis=0)
        da = 2 * np.arccos(np.clip(np.abs(np.sum(quat[1:] * quat[:-1], axis=1)), 0, 1))
        # Sum translation and rotation sweep; retain the planner's sampling or slow it.
        counts = np.maximum(1, np.ceil((ds + 0.02 * da) / ((v or speed) * dt))).astype(int)
        # Light-touch hold: the compliant arm (stiffness 80) lags under contact and keeps sinking
        # towards its command, so the normal load creeps up during rocking/dither. Servo a vertical
        # offset on top of the path, PD on the normal load around the middle of the hold band; the
        # derivative term matters because the arm answers ~0.5 s late (a bang-bang servo overshot 9 N).
        dq_up, z_off, fn_prev = None, 0.0, None
        if hold is not None:
            dq_up = vertical_dq(q0)
        relief_left, relieving = HOLD_RELIEF_MAX, False
        for i, count in enumerate(counts):
            j = 1
            while j <= count:
                if not task.plan_success:
                    raise RuntimeError(f"G2b task failed during {phase}")
                fn, norm = force()
                if phase != "lift" and norm >= cap:
                    return "cap"
                if stop_normal is not None and fn >= stop_normal:
                    return "contact"
                # near the cap: hold the path still and back off upward until the load is back at target
                if dq_up is not None:  # hysteresis: start above HOLD_RELIEF, stop once back at the target
                    if fn > HOLD_RELIEF:
                        relieving = relief_left > 0
                    elif fn < 0.5 * (hold[0] + hold[1]):
                        relieving = False
                q = qs[i] + (qs[i + 1] - qs[i]) * (j / count)
                if dq_up is not None:
                    target = 0.5 * (hold[0] + hold[1])
                    dfn = 0.0 if fn_prev is None else fn - fn_prev
                    if relieving:
                        dz = 3 * HOLD_STEP
                        relief_left -= 1
                        relieving = relief_left > 0
                    else:
                        # asymmetric: back off fast, re-approach slowly (a fast descent after losing
                        # contact slammed into the cap through the ~0.5 s arm lag)
                        dz = float(np.clip(HOLD_KP * (fn - target) + HOLD_KD * dfn, -HOLD_DOWN, HOLD_STEP))
                    fn_prev = fn
                    z_off = float(np.clip(z_off + dz, -0.0005, 0.0015))
                    q = q + dq_up * z_off
                robot.set_arm(q, torch.zeros_like(q), force=False)
                task._q_cmd = q
                task._step(False)
                if not relieving:
                    j += 1
                fn, norm = force()
                # Stall before cap: one step can cross both (push 13.8 -> 14.2 N, fix run); the stop is the
                # same hold either way, and the force gate reads the recorded maximum.
                if stall is not None and norm >= stall:
                    robot.set_arm(q, torch.zeros_like(q), force=False)
                    return "stall"
                if phase != "lift" and norm >= cap:
                    # Cancel feed-forward velocity; retain the last commanded position.
                    robot.set_arm(q, torch.zeros_like(q), force=False)
                    return "cap"
                if jam is not None and last["signed"] < -jam:
                    robot.set_arm(q, torch.zeros_like(q), force=False)
                    return "jam"
                if stop_normal is not None and fn >= stop_normal:
                    return "contact"
                if until is not None and until():
                    return "clear"
        return "done"

    def line_deviation(path):
        """Max distance of a polyline from the straight segment between its end points [m]."""
        a, u = path[0], path[-1] - path[0]
        length = np.linalg.norm(u)
        if length < 1e-9:
            return float(np.max(np.linalg.norm(path - a, axis=1)))
        t = np.clip((path - a) @ (u / length), 0, length)
        return float(np.max(np.linalg.norm(path - a - np.outer(t, u / length), axis=1)))

    def jacobian(q0, eps=1e-4):
        """Finite-difference FK Jacobian [v; w] at q0, with the EE position and rotation there."""
        Q = q0[None].repeat(q0.numel() + 1, 1)
        Q[1:] += torch.eye(q0.numel(), device=q0.device, dtype=q0.dtype) * eps
        st = robot.planner.motion_gen.kinematics.get_state(Q)
        P = st.ee_position.detach().cpu().numpy().astype(np.float64)
        Qt = st.ee_quaternion.detach().cpu().numpy().astype(np.float64)
        R0 = t3d.quaternions.quat2mat(Qt[0] / np.linalg.norm(Qt[0]))
        J = np.zeros((6, q0.numel()))
        for k in range(q0.numel()):
            J[:3, k] = (P[k + 1] - P[0]) / eps
            ax, ang = t3d.axangles.mat2axangle(t3d.quaternions.quat2mat(Qt[k + 1]) @ R0.T)
            J[3:, k] = ax * ang / eps
        return J, P[0], R0

    def straight_qs(q0, p1, R1, step=0.0005, iters=3):
        """Joint path along the straight EE segment to (p1, R1) in the FK frame: damped least squares per waypoint."""
        _, p0, R0 = jacobian(q0)
        ax, ang = t3d.axangles.mat2axangle(R1 @ R0.T)
        n = int(max(2, np.ceil(max(np.linalg.norm(p1 - p0) / step, ang / 0.01))))
        q, out = q0.clone(), [q0.clone()]
        for k in range(1, n + 1):
            pt, Rt = p0 + (p1 - p0) * k / n, t3d.axangles.axangle2mat(ax, ang * k / n) @ R0
            for _ in range(iters):
                J, p, R = jacobian(q)
                ex, ea = t3d.axangles.mat2axangle(Rt @ R.T)
                e = np.r_[pt - p, ex * ea]
                q = q + torch.as_tensor(J.T @ np.linalg.solve(J @ J.T + 1e-6 * np.eye(6), e), device=q.device, dtype=q.dtype)
            out.append(q.clone())
        return torch.stack(out)

    def vertical_dq(q0, eps=1e-4):
        """Joint increment per metre of pure world-z EE motion (finite-difference FK Jacobian, damped pinv)."""
        J, _, _ = jacobian(q0, eps)
        # FK is in the robot base frame; map world z into it
        z = robot.root_pose.R.T @ np.array([0.0, 0.0, 1.0]) if hasattr(robot.root_pose, "R") else np.array([0.0, 0.0, 1.0])
        dq = J.T @ np.linalg.solve(J @ J.T + 1e-6 * np.eye(6), np.r_[z, 0.0, 0.0, 0.0])
        return torch.as_tensor(dq, device=q0.device, dtype=q0.dtype)

    def shift(delta, phase, **kw):
        task._update_render()
        ee = commanded_ee_pose() if kw.get("from_command", False) else robot.get_ee_pose()
        return travel(ee.add_bias(delta, coord="world"), phase, **kw)

    def recover(pose):
        """After a phase cap: turn back to `pose`'s orientation without loading the plug, re-touch at 4 N.

        Turning back while still in contact pinned the tip and drove the load to 17 N (smoke v10); a 2 deg
        turn about gc swings the tip ~1.4 mm, so rise 3 mm. If the tip already went into the slot during the
        rock, a straight pull jams it (-16 N, smokes v11/v12): turn back upright in the slot and stay there
        (dither/push then probe in the slot). Free-air segments run fast.
        Collector-only setup (privileged tip height); excluded from learning."""
        _, low = tip()
        task._update_render()
        if low < top - 0.0003:
            return travel(robot.gripper_center_to_ee(Pose(robot.get_gripper_center_pose().p, pose.q)), "unload",
                          cap=17.0, hold=HOLD)
        shift([0, 0, 0.003], "unload", cap=17.0)
        task._update_render()
        here = robot.get_gripper_center_pose()
        travel(robot.gripper_center_to_ee(Pose(np.r_[pose.p[:2], here.p[2]], pose.q)), "unload", cap=17.0, v=FREE_SPEED)
        return shift([0, 0, -0.0045], "retouch", stop_normal=4.0, cap=CAP)

    def tip():
        v = task.prism.vertices
        return v[v[:, 2] < v[:, 2].min() + 0.001].mean(0), float(v[:, 2].min())

    def correct_xy(goal_xy):
        for _ in range(5):
            if not settle():
                return False
            tp, low = tip()
            err = np.r_[goal_xy - tp[:2], top + CLEAR - low]
            if np.linalg.norm(err) < 0.0002:
                break
            shift(err, "placement")
        return True

    def placement_tilt():
        task._update_render()
        axis = task.prism.get_pose().R[:, 2]
        return float(np.rad2deg(np.arccos(np.clip(abs(np.dot(axis, task.hole_pose.R[:, 2])), 0, 1))))

    def align_placement(goal_xy):
        """Fresh in-hand correction in free space; collector geometry only."""
        tilts = [placement_tilt()]
        for _ in range(4):
            if tilts[-1] <= args.g2c_align_tol_deg:
                break
            task._update_render()
            inhand = robot.get_inhand_pose(task.prism)
            desired_R = task.hole_pose.R
            plug = task.prism.get_pose()
            rotated = ((task.prism.vertices - plug.p) @ plug.R) @ desired_R.T
            bottom = rotated[:, 2].min()
            footprint = rotated[rotated[:, 2] < bottom + 0.001].mean(0)
            origin = np.r_[goal_xy - footprint[:2], top + CLEAR - bottom]
            pose = Pose(origin, t3d.quaternions.mat2quat(desired_R))
            gc = Pose.from_matrix(pose.to_transformation_matrix() @ inhand.inv().to_transformation_matrix())
            if travel(robot.gripper_center_to_ee(gc), "placement", cap=17.0, v=FREE_SPEED, straight=True) == "cap":
                return tilts, "alignment_cap"
            if not correct_xy(goal_xy) or not settle():
                return tilts, "alignment_settle_timeout"
            tilts.append(placement_tilt())
        return tilts, None

    def upright_goal():
        """EE goal turning the plug onto the hole axis about its tip, tip centred on the hole (privileged)."""
        task._update_render()
        inhand = robot.get_inhand_pose(task.prism)
        plug = task.prism.get_pose()
        tp, _ = tip()
        R = task.hole_pose.R
        origin = np.r_[task.hole_pose.p[:2], tp[2]] + R @ (plug.R.T @ (np.asarray(plug.p) - tp))
        pose = Pose(origin, t3d.quaternions.mat2quat(R))
        gc = Pose.from_matrix(pose.to_transformation_matrix() @ inhand.inv().to_transformation_matrix())
        return robot.gripper_center_to_ee(gc)

    def commanded_ee_pose(q=None):
        """FK EE in robot-base coordinates, the same coordinates as get_ee_pose()."""
        if q is None:
            q = getattr(task, "_q_cmd", robot.robot.data.joint_pos[0, robot._arm_ids])
        fk = robot.planner.motion_gen.kinematics.get_state(q[None])
        p = fk.ee_position[0].detach().cpu().numpy().astype(float)
        quat = fk.ee_quaternion[0].detach().cpu().numpy().astype(float)
        return Pose(p, quat / np.linalg.norm(quat))

    def ee_log(actual, commanded):
        """EE poses in robot-base frame; error rotation is commanded @ actual.T."""
        def rv(R):
            axis, angle = t3d.axangles.mat2axangle(R)
            return (np.asarray(axis) * np.rad2deg(angle)).tolist()

        data = {"truth_ee_actual_pos_m": np.asarray(actual.p).tolist(),
                "truth_ee_actual_rotvec_deg": rv(actual.R),
                "truth_ee_commanded_pos_m": np.asarray(commanded.p).tolist(),
                "truth_ee_commanded_rotvec_deg": rv(commanded.R),
                "truth_ee_error_rotvec_deg": rv(commanded.R @ actual.R.T)}
        goal = getattr(task, "_skill_rotate_goal", None) if task.phase in ("skill_rotate", "skill_face_rotate", "skill_start_rotate") else None
        data["truth_ee_goal_pos_m"] = None if goal is None else np.asarray(goal.p).tolist()
        data["truth_ee_goal_rotvec_deg"] = None if goal is None else rv(goal.R)
        return data

    def rotate_about_tip(rotvec_world_deg, tip_world=None):
        """Rotate the last EE command about the actual tip, preserving load deflection."""
        task._update_render()
        ee = commanded_ee_pose()
        tp = tip()[0] if tip_world is None else np.asarray(tip_world)
        # tip() is world geometry; EE and FK are in the robot-base frame.
        pivot = robot.root_pose.R.T @ (tp - robot.root_pose.p)
        rv = robot.root_pose.R.T @ np.asarray(rotvec_world_deg)
        p, R = SP.rotate_pose_about_point(ee.p, ee.R, pivot, rv)
        return Pose(p, t3d.quaternions.mat2quat(R))

    def skill_geometry():
        task._update_render()
        tp, low = tip()
        rel = task.hole_pose.R.T @ (tp - task.hole_pose.p)
        axis = task.hole_pose.R.T @ task.prism.get_pose().R[:, 2]
        return {"truth_tip_offset_xy_mm": (rel[:2] * 1000).tolist(),
                "truth_rel_tilt_deg": SP.relative_tilt(axis).tolist(),
                "truth_min_tip_depth_mm": (top - low) * 1000,
                "truth_inhand_rotvec_deg": task.inhand_rotvec_deg().tolist(),
                "truth_inhand_offset_mm": task.inhand_offset_mm().tolist()}

    def skill_start_setup():
        """Perturb the aligned ARM command; leave the grasp and nominal in-hand pose alone."""
        delta, rv = SP.start_vectors(args.skill_start_offset_mm, args.skill_start_offset_dir_deg,
                                    args.skill_start_tilt_deg, args.skill_start_tilt_dir_deg)
        task._update_render()
        pose = task.prism.get_pose()
        reference = SP.setup_tip_reference(task.prism.vertices, pose.p, pose.R)

        def setup_geometry():
            data = skill_geometry()  # Preserve the original world-z truth fields.
            pose = task.prism.get_pose()
            tp = SP.setup_tip_world(reference, pose.p, pose.R)
            rel = task.hole_pose.R.T @ (tp - task.hole_pose.p)
            data["truth_setup_body_fixed_tip_world_m"] = tp.tolist()
            data["truth_setup_body_fixed_tip_offset_xy_mm"] = (rel[:2] * 1000).tolist()
            return data

        before = setup_geometry()
        # task.move() may have run since travel() last cached _q_cmd. Read the
        # current drive target, not measured joints, before composing this arm motion.
        if np.linalg.norm(delta) or np.linalg.norm(rv):
            task._q_cmd = robot.robot.data.joint_pos_target[0, robot._arm_ids].detach().clone()
        out = "done"
        if np.linalg.norm(delta):
            out = shift(task.hole_pose.R @ (delta / 1000), "skill_start_translate",
                        from_command=True, straight=True, cap=args.g2c_cap_n)
        if out != "cap" and np.linalg.norm(rv):
            pivot = setup_geometry()["truth_setup_body_fixed_tip_world_m"]
            out = travel(rotate_about_tip(task.hole_pose.R @ rv, tip_world=pivot), "skill_start_rotate",
                         from_command=True, straight=True, cap=args.g2c_cap_n, v=speed / 2)
        after = setup_geometry()
        post_tilt = after if np.linalg.norm(rv) else None
        recenter = []
        for _ in range(3):
            measured = after["truth_setup_body_fixed_tip_offset_xy_mm"]
            if out != "done" or np.linalg.norm(np.asarray(measured) - delta[:2]) <= .15:
                break
            correction = SP.setup_tip_translation(delta[:2], measured)
            out = shift(task.hole_pose.R @ correction, "skill_start_recenter",
                        from_command=True, straight=True, cap=args.g2c_cap_n)
            after = setup_geometry()
            recenter.append({"translation_hole_m": correction.tolist(), "after": after, "motion_outcome": out})
        offset_error = float(np.linalg.norm(np.asarray(after["truth_setup_body_fixed_tip_offset_xy_mm"]) - delta[:2]))
        tilt_error = float(np.linalg.norm(np.asarray(after["truth_rel_tilt_deg"]) - rv[:2]))
        ok = out == "done" and offset_error <= .15 and tilt_error <= .15
        task._skill_start = {"requested_offset_mm": args.skill_start_offset_mm,
            "requested_offset_dir_deg": args.skill_start_offset_dir_deg,
            "requested_tilt_deg": args.skill_start_tilt_deg,
            "requested_tilt_dir_deg": args.skill_start_tilt_dir_deg,
            "requested_offset_xy_mm": delta[:2].tolist(), "requested_rel_tilt_deg": rv[:2].tolist(),
            "before": before, "after": after, "offset_error_mm": offset_error,
            "setup_offset_reference": "pre_tilt_lowest_1mm_body_fixed",
            "setup_tip_reference_body_m": reference.tolist(), "recenter_iterations": recenter,
            "post_tilt_before_recenter": post_tilt,
            "tilt_error_deg": tilt_error, "valid": ok, "motion_outcome": out,
            "inhand_change": SV.correction_metrics(before, after)}
        print(f"[skill] setup {'ok' if ok else 'FAILED'} " + json.dumps(task._skill_start), flush=True)
        return ok

    def run_skill_episode(valid):
        """S0 / S1 truth upper bounds, with separate hold-end seating measurement."""
        task._update_render()
        gc0 = np.asarray(robot.get_gripper_center_pose().p).copy()
        cmd0 = [None]
        contact = [None]
        corrections = []
        started = time.monotonic()
        d_hat_mm = float(task.uipc_sim.cfg.contact.d_hat) * 1000
        seating = {"seated_threshold_step": None, "threshold_commanded_travel_mm": None,
                   "seated_confirmed": False, "confirmation": None}

        def truth():
            tp, low = tip()
            min_depth = (top - low) * 1000
            fn, norm = force()
            axis = task.hole_pose.R.T @ task.prism.get_pose().R[:, 2]
            depth = (top - tp[2]) * 1000
            measured = float(np.dot(gc0 - robot.get_gripper_center_pose().p, normal) * 1000)
            q = getattr(task, "_q_cmd", robot.robot.data.joint_pos[0, robot._arm_ids])
            fk = robot.planner.motion_gen.kinematics.get_state(q[None])
            pos = fk.ee_position[0].detach().cpu().numpy().astype(float)
            if cmd0[0] is None:
                cmd0[0] = pos.copy()
            cmd_normal = robot.root_pose.R.T @ normal
            commanded = float(np.dot(cmd0[0] - pos, cmd_normal) * 1000)
            if contact[0] is None and fn >= 4:
                contact[0] = measured
            poses = ee_log(robot.get_ee_pose(), commanded_ee_pose(q))
            threshold = SV.seated_min_tip(min_depth, hole_depth * 1000, d_hat_mm)
            if threshold and task.phase not in ("skill_unload", "skill_withdraw_residual", "skill_withdraw_residual_hold") and seating["seated_threshold_step"] is None:
                seating["seated_threshold_step"] = int(task.step_count)
                seating["threshold_commanded_travel_mm"] = commanded
            rel = task.hole_pose.R.T @ (tp - task.hole_pose.p)
            return {**poses, "step": int(task.step_count), "truth_tip_offset_xy_mm": (rel[:2] * 1000).tolist(),
                    "truth_rel_tilt_deg": SP.relative_tilt(axis).tolist(), "truth_depth_mm": depth,
                    "truth_inhand_rotvec_deg": task.inhand_rotvec_deg().tolist(),
                    "truth_inhand_offset_mm": task.inhand_offset_mm().tolist(),
                    "truth_commanded_travel_mm": commanded, "truth_proprio_travel_mm": measured,
                    "sensor_commanded_travel_mm": commanded, "sensor_proprio_travel_mm": measured,
                    "truth_proprio_since_contact_mm": 0. if contact[0] is None else measured - contact[0],
                    "truth_force_N": norm, "truth_normal_force_N": last["signed"],
                    "truth_min_tip_depth_mm": min_depth, "truth_d_hat_mm": d_hat_mm,
                    "truth_seated_legacy": SV.seated(depth, hole_depth * 1000),
                    "truth_seated": threshold,
                    "truth_seated_confirmed": SV.seated_confirmed(min_depth, hole_depth * 1000, d_hat_mm)}

        task._skill_truth = truth
        rec.start()
        # Include an actual baseline before the first motion for in-hand change limits.
        rec.rows.append(rec.snapshot())
        if getattr(args, "skill_control_hold", False):
            try:
                task.phase = "skill_control_hold"
                SC.check_clearance(rec.rows[0]["truth_min_tip_depth_mm"])
                for _ in range(SC.hold_steps(args.skill_control_hold_s, dt)):
                    task._step(False)
                    if not task.plan_success:
                        raise RuntimeError("G2b task failed during free-air control")
                control_data = SC.hold_summary(rec.rows, dt, args.skill_control_hold_s)
            finally:
                rows = rec.stop()
                del task._skill_truth
            verdict = dict(control_data, outcome="control_hold" if control_data["control_valid"] else "control_invalid")
            return {"schema": "skill-v1", "marker_sidecar": getattr(rec, "marker_sidecar", None),
                    "oracle": args.skill_oracle, "eps_velocity": args.eps_velocity,
                    "seed": seed, "grasp_rot_cmd": grasp_rot, "grip": grip, "valid_placement": valid,
                    "hole_depth_mm": hole_depth * 1000, "d_hat_mm": d_hat_mm, "trace": rows,
                    "corrections": [], "verdict": verdict, "outcome": verdict["outcome"],
                    "collection_complete": True, "start": getattr(task, "_skill_start", {}),
                    "control_hold": True, "control_ref": str(args.skill_control_ref) if args.skill_control_ref else None,
                    "control_setup_lift_mm": control_lift * 1000, **control_data}
        from skill_s3_readout import Attribution
        attribution = Attribution()
        probes=[]
        truth_targets={t.strip().upper() for t in getattr(args,'skill_truth_targets','').split(',') if t.strip()}
        readout = None
        if getattr(args,"skill_readout_bundle",None) is not None:
            from skill_s3_readout import LiveReadout
            readout = LiveReadout(args.skill_readout_bundle, args.skill_readout_targets,probe_bundle=getattr(args,'skill_t1_probe_bundle',None))

        def control_seated():
            if readout is None:
                return rec.rows[-1]["truth_seated"]
            selected = readout.seated(rec.rows, rec.marker_log)
            # Evaluation sink is independent of the selected decision.
            attribution.seated(rec.rows[-1],selected)
            return selected

        def control_stalled():
            return readout.stalled(rec.rows) if readout is not None else SV.stalled(rec.rows)

        def readout_pivot():
            ee = commanded_ee_pose()
            return robot.root_pose.p + robot.root_pose.R @ (ee.p + ee.R @ np.asarray(compliant_info['tip_in_ee_m']))

        rotations, edges = 0, 0
        out = "done"

        def confirm_seating(readout=None):
            """Same straight axis, at most 1 mm after first threshold command; then 0.3 s hold."""
            now = truth()
            extra = ((rec.rows[-1]['sensor_commanded_travel_mm'] - readout.threshold_commanded_mm)
                     if readout is not None else
                     now["truth_commanded_travel_mm"] - seating["threshold_commanded_travel_mm"])
            remaining = max(0., 1. - extra)
            result = shift(-normal * (remaining / 1000), "skill_seat_confirm",
                           stop_normal=args.g2c_stop_n, cap=args.g2c_cap_n,
                           straight=True, from_command=True) if remaining else "done"
            task.phase = "skill_seat_confirm"
            seating["confirmation_hold_start_step"] = int(task.step_count)
            if result == "cap":
                rec.rows[-1]["skill_event"] = "cap"
            for _ in range(0 if result == "cap" else max(1, int(round(.3 / dt)))):
                task._step(False)
                if force()[1] >= args.g2c_cap_n:
                    result = "cap"
                    rec.rows[-1]["skill_event"] = "cap"
                    break
            end = truth()
            seating["confirmation_hold_duration_s"] = (int(task.step_count) - seating["confirmation_hold_start_step"]) * dt
            seating["confirmation"] = end
            seating["seated_confirmed"] = end["truth_seated_confirmed"]
            seating["final_min_tip_depth_mm"] = end["truth_min_tip_depth_mm"]
            seating["confirmation_force_N"] = end["truth_force_N"]
            seating["confirmation_normal_force_N"] = end["truth_normal_force_N"]
            seating["extra_commanded_travel_mm"] = end["truth_commanded_travel_mm"] - (
                readout.threshold_commanded_mm if readout is not None else seating["threshold_commanded_travel_mm"])
            seating["confirmation_outcome"] = result
            print("[skill] seating confirmation " + json.dumps(seating), flush=True)
            return result

        def measure_withdraw_residual():
            """Measurement after the insertion verdict: straight command, unchanged grip.

            Clear/hold cycles only ensure geometry/force remain valid after settling.
            The provisional residual criteria NEVER control a motion or a repeat.
            """
            result, hold_s, cycles = "done", 0., 0
            end = truth()
            for cycles in range(1, 5):
                if not SV.withdraw_residual_ready(end):
                    distance = max(0., end["truth_min_tip_depth_mm"] + .5) / 1000 + .003
                    result = shift(normal * distance, "skill_withdraw_residual", cap=args.g2c_cap_n,
                                   straight=True, from_command=True,
                                   until=lambda: SV.withdraw_residual_ready(truth()))
                    end = truth()
                else:
                    result = "already_clear"
                hold_s = 0.
                if result == "cap" or not SV.withdraw_residual_ready(end):
                    break
                task.phase = "skill_withdraw_residual_hold"
                hold_start = int(task.step_count)
                for _ in range(max(1, int(round(.3 / dt)))):
                    task._step(False)
                    if force()[1] >= args.g2c_cap_n:
                        result = "cap"
                        break
                hold_s = (int(task.step_count) - hold_start) * dt
                end = truth()
                if result == "cap" or SV.withdraw_residual_ready(end):
                    break
                # A settled pose can lose a few microns of clearance; reach the
                # SAME fixed clearance/force target again, then repeat the hold.
            baseline = rec.rows[0]
            data = SV.withdraw_residual_metrics(baseline, end, hold_s)
            data.update(withdraw_residual_outcome=result, withdraw_clear_hold_cycles=cycles)
            loaded = rec.rows[:terminal_trace_rows]
            data["loaded_peak_axial_mm"] = max(abs(r["truth_inhand_offset_mm"][2] - baseline["truth_inhand_offset_mm"][2]) for r in loaded)
            R0 = SP.rotation(baseline["truth_inhand_rotvec_deg"])
            data["loaded_peak_inhand_deg"] = max(float(np.rad2deg(np.arccos(np.clip(
                (np.trace(R0.T @ SP.rotation(r["truth_inhand_rotvec_deg"])) - 1) / 2, -1, 1)))) for r in loaded)
            print("[skill] withdraw residual " + json.dumps(data), flush=True)
            return data

        compliant_info = {"calls": [], "gains": None}

        def compliant_push(until):
            """--skill-insert-mode compliant: straight approach to first rim contact, then continuous
            hybrid force/position admittance (compliant_insert.Controller) until `until` (seated) fires.

            Control inputs: the summed pad attachment wrench only, moved to the estimated tip and
            expressed in the hole frame. Privileged, by design of this oracle stage: the hole frame
            (kinematic slot pose, as in every skill oracle) and ONE free-air tip measurement (tip(),
            the same source rotate_about_tip uses) fixed in the commanded EE frame; the pivot then
            follows the command rigidly and is never re-measured (no chasing an in-hand change).
            The seated handover uses the existing truth threshold; truth_* is otherwise only logged.
            """
            g = CI.Gains(contact_n=args.skill_compliant_contact_n, f_ref_n=args.skill_compliant_f_ref_n,
                         force_schedule=args.compliant_force_schedule, f_lo_n=args.compliant_f_lo_n,
                         f_tau_s=args.compliant_f_tau_s, f_rate_n_s=args.compliant_f_rate_n_s,
                         f_progress_lo_mm_s=args.compliant_f_progress_lo_mm_s,
                         f_progress_scale_mm_s=args.compliant_f_progress_scale_mm_s,
                         v_max_mm_s=args.skill_compliant_v_max_mm_s, slip_signal=args.skill_compliant_slip_signal,
                         slip_action=args.skill_compliant_slip_action, lat_deadband_n=args.compliant_lat_deadband_n,
                         mom_deadband_nmm=args.compliant_moment_deadband_nmm,
                         w_max_deg_s=args.compliant_w_lo_deg_s, w_hi_deg_s=args.compliant_w_hi_deg_s,
                         angular_mode=args.compliant_angular_mode,
                         k_rot_weak_nmm_deg=args.compliant_k_rot_weak_nmm_deg,
                         k_rot_stiff_nmm_deg=args.compliant_k_rot_stiff_nmm_deg,
                         weak_deadband_nmm=args.compliant_weak_deadband_nmm,
                         weak_w_lo_deg_s=args.compliant_weak_w_lo_deg_s,
                         weak_w_hi_deg_s=args.compliant_weak_w_hi_deg_s,
                         weak_m_lo_nmm=args.compliant_weak_m_lo_nmm,
                         weak_m_hi_nmm=args.compliant_weak_m_hi_nmm,
                         w_m_lo_nmm=args.compliant_m_lo_nmm, w_m_hi_nmm=args.compliant_m_hi_nmm, dt=dt).validate()
            compliant_info["gains"] = {k: getattr(g, k) for k in g.__dataclass_fields__}
            call = {"start_step": int(task.step_count), "events": [], "outcome": None}
            compliant_info["calls"].append(call)

            def finish(outcome):
                call["outcome"], call["end_step"] = outcome, int(task.step_count)
                print("[skill] compliant push " + json.dumps(call), flush=True)
                return outcome
            from_command = (rotations > 0 or edges > 0 and args.skill_oracle == "face"
                            or bool(getattr(task, "_skill_start", {}).get("requested_offset_mm", 0))
                            or bool(getattr(task, "_skill_start", {}).get("requested_tilt_deg", 0)))
            H = np.asarray(task.hole_pose.R, dtype=float)
            if np.dot(H[:, 2], normal) < 0:
                H = H @ np.diag([1., -1., -1.])  # hole z = out of the hole, like `normal`
            Rb, pb = np.asarray(robot.root_pose.R, dtype=float), np.asarray(robot.root_pose.p, dtype=float)
            task._update_render()
            ee = commanded_ee_pose() if from_command else robot.get_ee_pose()
            first = "tip_in_ee_m" not in compliant_info
            if first:  # once per episode, in free air before the first approach; later pushes reuse it
                tp, _ = tip()
                compliant_info["tip_in_ee_m"] = (np.asarray(ee.R).T @ (Rb.T @ (tp - pb) - np.asarray(ee.p))).tolist()
            tip_in_ee = np.asarray(compliant_info["tip_in_ee_m"])

            def tip_world(p, R):
                return pb + Rb @ (np.asarray(p) + np.asarray(R) @ tip_in_ee)

            def sensed(p, R, bias=None):
                fs, ts, os_ = [], [], []
                for side in ("left", "right"):
                    sensor = task._tactile_manager.tactiles[f"{side}_tactile"]
                    f, t = sensor.get_attachment_wrench()
                    fs.append(np.asarray(f, dtype=float))
                    ts.append(np.asarray(t, dtype=float))
                    os_.append(np.asarray(sensor.get_attach_pose().p, dtype=float))
                return CI.wrench_at_tip(fs, ts, os_, tip_world(p, R), H, bias)

            # Free-air zero, first push only (later pushes may start in contact): average 0.1 s holding
            # the last drive target; removes the tare residual / gel-weight moment about the tip.
            if first:
                samples = []
                task.phase = "skill_compliant_zero"
                for _ in range(12):
                    task._step(False)
                    samples.append(np.r_[sensed(ee.p, ee.R)])
                compliant_info["bias_f_N"] = np.mean(samples, 0)[:3].tolist()
                compliant_info["bias_m_Nmm"] = np.mean(samples, 0)[3:].tolist()
            bias = (np.asarray(compliant_info["bias_f_N"]), np.asarray(compliant_info["bias_m_Nmm"]))
            out = shift([0, 0, -(CLEAR + hole_depth + args.g2c_overtravel_mm / 1000)], "push",
                        stop_normal=g.contact_n, cap=args.g2c_cap_n, until=until, straight=True,
                        from_command=from_command)
            call["approach_outcome"] = out
            attribution.record('approach',task.step_count,False,selected=out)
            if out == 'contact':
                attribution.rim(rec.rows[-1])
            if out != "contact":
                return finish(out)
            task.phase = "push"
            q = task._q_cmd.detach().clone()
            ee = commanded_ee_pose(q)
            p_t, R_t = np.asarray(ee.p, dtype=float), np.asarray(ee.R, dtype=float)
            # Estimated from the one fixed free-air calibration and arm command,
            # not the live plug pose or insertion-depth truth.
            initial_depth_mm = (top - tip_world(p_t, R_t)[2]) * 1000
            # Geometry only: nominal plug identity -> nominal GC -> EE; invert
            # to obtain plug-y in EE. No live plug pose enters angular feedback.
            nominal_ee = robot.gripper_center_to_ee(task.inhand_nominal.inv())
            weak_in_ee = np.asarray(nominal_ee.R).T @ np.array([0., 1., 0.])
            compliant_info["grip_weak_in_ee"] = weak_in_ee.tolist()
            ctrl = CI.Controller(g, initial_depth_mm=initial_depth_mm)
            ctrl.observe(*sensed(p_t, R_t, bias))

            def ik_to(q, p1, R1, iters=2):
                for _ in range(iters):
                    J, p, R = jacobian(q)
                    ax, ang = t3d.axangles.mat2axangle(R1 @ R.T)
                    e = np.r_[p1 - p, np.asarray(ax) * ang]
                    q = q + torch.as_tensor(J.T @ np.linalg.solve(J @ J.T + 1e-6 * np.eye(6), e),
                                            device=q.device, dtype=q.dtype)
                return q

            def shear():
                for r in rec.rows[-2:][::-1]:
                    if "tactile" in r:
                        if args.skill_log_markers and rec.marker_log is not None:
                            index = rec.marker_log.steps.index(int(r['step']))
                            return rec.marker_log.shears[index]
                        return CI.marker_shear(r["tactile"]["left"]["marker"], r["tactile"]["right"]["marker"])
                return None

            for _ in range(int(np.ceil(args.skill_compliant_max_s / g.period_s))):
                if not task.plan_success:
                    raise RuntimeError("G2b task failed during compliant push")
                cmd = ctrl.command(shear(), grip_weak_hole=H.T @ Rb @ R_t @ weak_in_ee)
                call["slip_triggers"] = cmd["slip_triggers"]  # how often the supervisory monitor fired
                call["slip_active_updates"] = call.get("slip_active_updates", 0) + int(cmd["slip_signal_active"])
                call["updates"] = cmd["update"]
                call["lat_deadband_fraction"] = cmd["lat_deadband_fraction"]  # time fraction inside each deadband
                call["mom_deadband_fraction"] = cmd["mom_deadband_fraction"]
                d_pos = Rb.T @ (H @ np.r_[cmd["d_lateral_mm"], -cmd["d_axial_into_mm"]] / 1000)
                d_rv = Rb.T @ (H @ np.r_[cmd["d_rotvec_deg"], 0.])
                p_t, R_t = CI.compose_arm_update(p_t, R_t, tip_in_ee, d_rv, d_pos)
                q_new = ik_to(q, p_t, R_t)
                log = dict(cmd, mode="compliant", tip_est_world_m=tip_world(p_t, R_t).tolist())
                if cmd["event"]:
                    call["events"].append({"step": int(task.step_count), "event": cmd["event"]})
                for j in range(1, g.substeps + 1):
                    qj = q + (q_new - q) * (j / g.substeps)
                    robot.set_arm(qj, torch.zeros_like(qj), force=False)
                    task._q_cmd = qj
                    task._step(False)
                    if j == 1:
                        rec.rows[-1]["compliant"] = log
                    ctrl.observe(*sensed(p_t, R_t, bias))
                    _, norm = force()
                    if norm >= args.g2c_cap_n:
                        robot.set_arm(qj, torch.zeros_like(qj), force=False)
                        return finish("cap")
                    if not ctrl.unloading and until():
                        return finish("clear")
                q = q_new
                if cmd["terminal"]:
                    if cmd["event"] == "saturated_misalign":
                        # Both filtered attachment force and current net pad
                        # force confirm axial unloading; wall reaction may remain.
                        current_f, _ = sensed(p_t, R_t)  # untared net pads, hole frame
                        axial = float(current_f[2])
                        if abs(axial) > 1.:
                            continue
                        handover = dict(step=int(task.step_count), event="saturated_handover",
                                        axial_force_N=float(axial),
                                        lateral_force_N=float(np.linalg.norm(current_f[:2])),
                                        filtered_axial_force_N=float(cmd["f_filt_N"][2]),
                                        filtered_lateral_force_N=cmd["lateral_force_N"])
                        call["events"].append(handover)
                        log["handover"] = handover
                        return finish("saturated_misalign")
                    return finish("rim_edge" if cmd["event"] == "rim_edge" else
                                  "compliant_feed_stall" if cmd["event"] == "feed_stall" else "compliant_slip_abort")
            return finish("saturated_unload_failed" if ctrl.unloading else "done")

        def run_rim_probe():
            from skill_rim_probe import Controller, trajectory_clearance, tilt_clearance_height
            controller=Controller(args.skill_rim_probe,args.skill_rim_probe_diagonals)
            H=np.asarray(task.hole_pose.R,dtype=float)
            if np.dot(H[:,2],normal)<0:H=H@np.diag([1.,-1.,-1.])
            Rb,pb=np.asarray(robot.root_pose.R),np.asarray(robot.root_pose.p)
            tip_local=np.asarray(compliant_info['tip_in_ee_m'])
            bias=(np.asarray(compliant_info['bias_f_N']),np.asarray(compliant_info['bias_m_Nmm']))
            ee=commanded_ee_pose();p_t,R_t=np.asarray(ee.p),np.asarray(ee.R)
            origin=pb+Rb@(p_t+R_t@tip_local);angles=np.zeros(2)
            clearance_reference=origin.copy();clearance_plan=None
            start_row=len(rec.rows)-1;label_start=truth();entry_label_start=label_start  # labels ONLY
            start_wall=time.monotonic();start_step=task.step_count
            task.phase='skill_rim_probe'
            def observation(ee):
                tp=pb+Rb@(np.asarray(ee.p)+np.asarray(ee.R)@tip_local)
                fs,ts,origins=[],[],[]
                for side in ('left','right'):
                    sensor=task._tactile_manager.tactiles[f'{side}_tactile']
                    f,m=sensor.get_attachment_wrench();fs.append(np.asarray(f));ts.append(np.asarray(m))
                    origins.append(np.asarray(sensor.get_attach_pose().p))
                raw_f,raw_m=CI.wrench_at_tip(fs,ts,origins,tp,H)
                displacement=H.T@(tp-origin)*1000;displacement[2]*=-1
                return raw_f-bias[0],raw_m-bias[1],raw_f,displacement
            def solve(q,p,R):
                for _ in range(2):
                    J,p0,R0=jacobian(q);axis,angle=t3d.axangles.mat2axangle(R@R0.T)
                    error=np.r_[p-p0,np.asarray(axis)*angle]
                    q=q+torch.as_tensor(J.T@np.linalg.solve(J@J.T+1e-6*np.eye(6),error),device=q.device,dtype=q.dtype)
                return q
            prep_guard={'step':task.step_count,'shear':None,'held':0.}
            def preparation_guard():
                if rec.marker_log is not None and task.step_count-prep_guard['step']>=max(1,int(.05/dt)):
                    sh=np.asarray(rec.marker_log.shears[-1]);elapsed=(task.step_count-prep_guard['step'])*dt
                    rate=0. if prep_guard['shear'] is None else np.linalg.norm(sh-prep_guard['shear'])/elapsed
                    prep_guard['held']=prep_guard['held']+elapsed if rate>.15 else 0.
                    prep_guard.update(step=task.step_count,shear=sh.copy())
                    if prep_guard['held']>1.:controller.abort('marker_slip',after_complete=True)
                if args.skill_rim_probe=='tilt':
                    pf,pm,pr,pd=observation(commanded_ee_pose())
                    ft=max(np.linalg.norm(pf[:2]),np.linalg.norm(pr[:2]))
                    controller.observe_tangential(ft)
                    if ft>controller.g.tangential_abort_n:controller.abort('tangential_force_limit',after_complete=True)
                    controller.peak_force=max(controller.peak_force,abs(pf[2]),abs(pr[2]))
                    if controller.peak_force>controller.g.limit_n:controller.abort('force_limit',after_complete=True)
                return controller.done and controller.status!='complete'
            release_records=[]
            clear_readout=None
            if args.skill_rim_probe=='tilt':
                clear_bundle=args.skill_probe_clear_bundle
                if clear_bundle is None and os.environ.get('S2_PROBE_CLEAR_BUNDLE'):clear_bundle=Path(os.environ['S2_PROBE_CLEAR_BUNDLE'])
                if clear_bundle is None:raise ValueError('tilt release requires --skill-probe-clear-bundle')
                from skill_s3_readout import LiveReadout
                clear_readout=LiveReadout(clear_bundle,'T4')
                # Immutable CAD, not live plug/slot truth. Conservatively put the
                # entry lowest face at z=0; the rim handover is above this plane.
                cad=json.loads(Path(__file__).with_name('hdmi_plug_envelope.json').read_text())
                envelope=np.asarray(cad['face_vertices_mm'])-cad['pivot_mm']
                pivot0=-float(envelope[:,2].min())
                clearance=tilt_clearance_height(envelope,[1.,0.,0.],10.,d_hat_mm)
                clearance_lift=clearance-pivot0
                waypoints=[dict(angle_deg=a,height_mm=h,phase=p,free_air=f)for a,h,p,f in (
                    (0.,pivot0,'prepare',False),(0.,clearance,'lift',False),
                    (10.,clearance,'tilt',True),
                    (10.,clearance-.5,'touch',False),(10.,clearance-.5,'dither',False),
                    (10.,clearance,'return_lift',False),(0.,clearance,'untilt',True),
                    (0.,d_hat_mm+pivot0,'descend',False))]
                clearance_plan=dict(pivot_clearance_above_face_mm=clearance,
                    commanded_lift_from_entry_mm=clearance_lift,d_hat_mm=d_hat_mm,
                    margin_mm=.5,tilt_deg=10.,axis=[1.,0.,0.],
                    model=trajectory_clearance(envelope,[1.,0.,0.],waypoints),
                    reference='CAD lowest face at entry z=0; commanded FK lift; touch heights illustrative, force-controlled at runtime')
                print('[rim_probe_clearance] '+json.dumps(clearance_plan),flush=True)


            def incremental_step(v_into=0.,w_x=0.,phase='skill_probe_release'):
                # Integrate from THIS command's FK: no absolute position target,
                # no jump from measured or stale EE pose at the S1M handover.
                task.phase=phase
                if preparation_guard():return False
                q=task._q_cmd.detach().clone();J,p0,R0=jacobian(q)
                rv=Rb.T@(H@np.array([w_x,0.,0.]))*dt*np.pi/180.
                delta=Rb.T@(H@np.array([0.,0.,-v_into]))*dt/1000
                screw=np.r_[delta-np.cross(rv,R0@tip_local),rv]
                dq=J.T@np.linalg.solve(J@J.T+1e-6*np.eye(6),screw)
                qn=q+torch.as_tensor(dq,device=q.device,dtype=q.dtype)
                robot.set_arm(qn,torch.zeros_like(qn),force=False);task._q_cmd=qn;task._step(False)
                if not task.plan_success:controller.abort('task_failed',after_complete=True)
                return not preparation_guard()

            def sensor_release(phase):
                from skill_probe_release import Release
                f0,_,_,_=observation(commanded_ee_pose());release=Release(f0[2],dt)
                start=int(task.step_count);clear=False
                while True:
                    f0,_,_,_=observation(commanded_ee_pose())
                    if task.step_count%max(1,round(.05/dt))==0:
                        clear=clear_readout.clear(rec.rows,rec.marker_log,force()[1])
                    cmd=release.command(f0[2],clear)
                    if cmd['done']:break
                    if cmd['failed']:controller.abort('release_not_clear',after_complete=True);break
                    if not incremental_step(cmd['v_into_mm_s'],phase=phase):break
                    rec.rows[-1]['probe_release']=dict(**cmd,commanded_lift_mm=release.lift_mm)
                release_records.append(dict(phase=phase,start_step=start,end_step=int(task.step_count),
                    commanded_lift_mm=release.lift_mm,clear=release.done))
                return release.done and controller.status in ('running','complete')

            def lift_to_clearance(phase):
                # Reuse the entry command reference on return, rather than a
                # release-relative lift that could accumulate descent/drift.
                for _ in range(int((clearance_lift+1.)/(.5*dt))+1):
                    ee_now=commanded_ee_pose()
                    tip_now=pb+Rb@(np.asarray(ee_now.p)+np.asarray(ee_now.R)@tip_local)
                    remaining=clearance_lift-float((H.T@(tip_now-clearance_reference))[2]*1000)
                    if remaining<=.005:return True
                    if not incremental_step(-min(.5,remaining/dt),phase=phase):return False
                controller.abort('clearance_lift_failed',after_complete=True);return False

            def free_rotation(angle,phase):
                n=max(1,int(np.ceil(abs(angle)/(3.*dt))))
                for _ in range(n):
                    if not incremental_step(w_x=angle/(n*dt),phase=phase):return False
                return True

            def light_touch(phase='skill_probe_prepare_touch'):
                held=0.
                for _ in range(int(8/dt)):
                    f0,_,_,_=observation(commanded_ee_pose())
                    held=held+dt if abs(f0[2]-controller.g.target_n)<=.2 else 0.
                    if held>=.15:return True
                    if not incremental_step(controller.axial(f0[2]),phase=phase):return False
                controller.abort('touch_failed',after_complete=True);return False

            preparation_start=start_row
            preparation_s=0.;tilt_applied=False
            if args.skill_rim_probe=='tilt':
                prep_step=task.step_count
                if sensor_release('skill_probe_prepare_release') and lift_to_clearance('skill_probe_prepare_clearance'):
                    tilt_applied=free_rotation(10.,'skill_probe_prepare_tilt')
                    if tilt_applied:light_touch()
                preparation_s=(task.step_count-prep_step)*dt
                ee=commanded_ee_pose();p_t,R_t=np.asarray(ee.p),np.asarray(ee.R)
                angles=np.array([10.,0.])if tilt_applied else np.zeros(2)
            substeps=max(1,int(round(controller.g.period_s/dt)))
            f,m,raw_f,disp=observation(ee)
            # S1M may hand over above the probing force. Continuously unload at
            # fixed XY first; do not start a labelled active probe above 2 N.
            conditioning_start=int(task.step_count);conditioning_peak=0.;quiet=0
            task.phase='skill_rim_probe_unload'
            for _ in range(max(1,int(4/controller.g.period_s))):
                if controller.done:break
                conditioning_peak=max(conditioning_peak,abs(float(f[2])),abs(float(raw_f[2])))
                quiet=quiet+1 if abs(f[2]-controller.g.target_n)<=.2 and abs(raw_f[2])<=controller.g.target_n+.4 else 0
                if quiet*controller.g.period_s>=.25:break
                vz=controller.axial(float(f[2]))
                delta=Rb.T@(H@np.array([0.,0.,-vz]))*controller.g.period_s/1000
                p_t=p_t+delta;q=task._q_cmd.detach().clone();q_new=solve(q,p_t,R_t)
                for j in range(1,substeps+1):
                    qj=q+(q_new-q)*j/substeps;robot.set_arm(qj,torch.zeros_like(qj),force=False);task._q_cmd=qj
                    task._step(False)
                    if args.skill_rim_probe=='tilt'and preparation_guard():break
                f,m,raw_f,disp=observation(commanded_ee_pose(q_new))
                if np.linalg.norm(raw_f)>=args.g2c_cap_n:
                    controller.abort('pad_force_limit');break
                if not task.plan_success:break
            if quiet*controller.g.period_s<.25 and not controller.done:controller.abort('conditioning_failed')
            conditioning_s=(task.step_count-conditioning_start)*dt
            start_row=len(rec.rows)-1;label_start=truth();start_step=task.step_count
            origin=pb+Rb@(p_t+R_t@tip_local);disp=np.zeros(3)
            task.phase='skill_rim_probe'
            while not controller.done:
                if args.skill_rim_probe=='tilt'and controller.phase=='recover':
                    if not sensor_release('skill_probe_leg_release'):break
                    controller.phase='return';controller.phase_time=0.
                    ee=commanded_ee_pose();f,m,raw_f,disp=observation(ee)
                shear=rec.marker_log.shears[-1] if rec.marker_log is not None else None
                actual_ee=robot.get_ee_pose()
                actual_tip=pb+Rb@(np.asarray(actual_ee.p)+np.asarray(actual_ee.R)@tip_local)
                achieved=H.T@(actual_tip-origin)*1000;achieved[2]*=-1
                ft=max(float(np.linalg.norm(f[:2])),float(np.linalg.norm(raw_f[:2])))
                cmd=controller.command(f[2],m[:2],disp,angles,shear,raw_f[2],
                    tangential_force=ft,achieved_position_mm=achieved)
                for event in controller.records:
                    if 'step' not in event:event['step']=int(task.step_count)
                if cmd['done']:break
                q=task._q_cmd.detach().clone()
                current_ee=commanded_ee_pose(q);p_t,R_t=np.asarray(current_ee.p),np.asarray(current_ee.R)
                delta=Rb.T@(H@np.r_[cmd['v_xy_mm_s'],-cmd['v_into_mm_s']])*controller.g.period_s/1000
                rv=Rb.T@(H@np.r_[cmd['w_xy_deg_s'],0.])*controller.g.period_s
                p_t,R_t=CI.compose_arm_update(p_t,R_t,tip_local,rv,delta)
                q_new=solve(q,p_t,R_t)
                angles+=cmd['w_xy_deg_s']*controller.g.period_s
                for j in range(1,substeps+1):
                    qj=q+(q_new-q)*j/substeps;robot.set_arm(qj,torch.zeros_like(qj),force=False);task._q_cmd=qj
                    task._step(False)
                    if not task.plan_success:controller.abort('task_failed');break
                    f,m,raw_f,disp=observation(commanded_ee_pose(qj))
                    rec.rows[-1]['rim_probe']=dict(probe=len(probes),phase=cmd['phase'],leg=cmd['leg'],
                        force_tip_N=f.tolist(),moment_tip_Nmm=m.tolist(),raw_force_tip_N=raw_f.tolist(),
                        commanded_tip_displacement_mm=disp.tolist(),commanded_angles_deg=angles.tolist(),
                        tangential_force_N=max(float(np.linalg.norm(f[:2])),float(np.linalg.norm(raw_f[:2]))),
                        tangential_velocity_scale=cmd['tangential_scale'])
                    actual_ee=robot.get_ee_pose()
                    actual_tip=pb+Rb@(np.asarray(actual_ee.p)+np.asarray(actual_ee.R)@tip_local)
                    achieved=H.T@(actual_tip-origin)*1000;achieved[2]*=-1
                    rec.rows[-1]['rim_probe']['achieved_tip_displacement_mm']=achieved.tolist()
                    controller.peak_force=max(controller.peak_force,abs(float(f[2])),abs(float(raw_f[2])))
                    controller.observe_tangential(max(float(np.linalg.norm(f[:2])),float(np.linalg.norm(raw_f[:2]))))
                    if controller.done:break
                    if np.linalg.norm(raw_f)>=args.g2c_cap_n:
                        controller.abort('pad_force_limit');break
                    if controller.peak_force>controller.g.limit_n:
                        controller.abort('force_limit');break
            if args.skill_rim_probe=='tilt':
                if controller.status=='complete'and tilt_applied:
                    if sensor_release('skill_probe_restore_release') and lift_to_clearance('skill_probe_restore_clearance'):
                        if free_rotation(-10.,'skill_probe_restore_tilt'):
                            light_touch('skill_probe_restore_touch')
                start_row=preparation_start;label_start=entry_label_start
            # travel can return at its cap before invoking its until callback.
            pf,pm,pr,pd=observation(commanded_ee_pose())
            controller.peak_force=max(controller.peak_force,abs(pf[2]),abs(pr[2]))
            controller.observe_tangential(max(np.linalg.norm(pf[:2]),np.linalg.norm(pr[:2])))
            result=dict(clearance_plan=clearance_plan,releases=release_records,tilt_applied=tilt_applied,mode=args.skill_rim_probe,status=controller.status,start_row=start_row,end_row=len(rec.rows),
                start_step=int(start_step),end_step=int(task.step_count),label_start=label_start,conditioning_label_start=entry_label_start,
                duration_sim_s=(task.step_count-start_step)*dt,conditioning_sim_s=conditioning_s,
                duration_total_sim_s=(task.step_count-start_step)*dt+conditioning_s+preparation_s,
                conditioning_peak_axial_N=conditioning_peak,wall_s=time.monotonic()-start_wall,
                peak_axial_force_N=controller.peak_force,peak_tangential_force_N=controller.peak_tangential,legs=controller.records,planned_directions=controller.directions.tolist(),
                quality_valid=controller.status=='complete' and controller.peak_force<=controller.g.limit_n and controller.peak_tangential<=1.,
                force_target_N=controller.g.target_n,force_limit_N=controller.g.limit_n,controller_gains=vars(controller.g),
                detector='force-limited drop/blocked/free; moment changes evidence only',
                sensor_only=True,slip_monitor='differential marker rate >0.15 px/s sustained 1 s; abort whole probe')
            print('[rim_probe] '+json.dumps(result),flush=True)
            (args.out/f'rim_probe_{len(probes)}.json').write_text(json.dumps(result,indent=2))
            return result

        fh_info = {"calls": []}
        fh_slide = getattr(args, "skill_insert_mode", "stiff") == "fh" and args.fh_program == "slide"

        def fh_push():
            """Run the selected ForceHarness program and return 'clear', 'cap' or 'fh_fail'."""
            if fh_slide and args.fh_slide_approach_sign is None:
                raise ValueError("slide requires --fh-slide-approach-sign from an R2 camera-clear path")
            import fh_prims as FP, fh_lab_backend as FLB
            from_command = (rotations > 0 or edges > 0 and args.skill_oracle == "face"
                            or bool(getattr(task, "_skill_start", {}).get("requested_offset_mm", 0))
                            or bool(getattr(task, "_skill_start", {}).get("requested_tilt_deg", 0)))
            if fh_slide:
                from slide_skill import FORCE_CAP_N, SlideSkill

                # Stage S1 synthetic camera snapshot also supplies the fixed tip calibration.
                task._update_render()
                camera_tip = tip()
                camera_plug_R = np.asarray(task.prism.get_pose().R, dtype=float)
            backend = FLB.LabBackend(
                task=task, robot=robot, dt=dt, top=top, normal=normal,
                cap_n=min(args.g2c_cap_n, FORCE_CAP_N) if fh_slide else args.g2c_cap_n,
                commanded_ee_pose=commanded_ee_pose, jacobian=jacobian,
                tip=(lambda: camera_tip) if fh_slide else tip, force=force, from_command=from_command,
                seated=(lambda: False) if fh_slide else (lambda: rec.rows[-1]["truth_seated"]),
            )

            def log(r):
                fh_info["calls"].append(r.as_dict())
                print("[fh] " + r.text(), flush=True)
            factory, prior = None, None
            if args.fh_program in ("guided", "slide"):
                # Synthetic camera: the hole sits at -start_xy in episode coordinates.
                a = np.deg2rad(args.fh_prior_bearing_err_deg)
                Rz = np.array([[np.cos(a), -np.sin(a)], [np.sin(a), np.cos(a)]])
                est = (1 + args.fh_prior_range_err) * (Rz @ -np.asarray(backend.start_xy, dtype=float))
                prior = dict(source="synthetic_camera_truth_plus_error", est_xy_mm=est.tolist(),
                             bearing_err_deg=args.fh_prior_bearing_err_deg, range_err=args.fh_prior_range_err)
            if fh_slide:
                attitude = backend.H.T @ camera_plug_R
                yaw = np.rad2deg(np.arctan2(attitude[1, 0], attitude[0, 0]))
                est_yaw = float(-yaw + args.fh_prior_yaw_err_deg)
                tilt = SP.relative_tilt(attitude[:, 2])
                prior.update(est_yaw_deg=est_yaw, yaw_err_deg=args.fh_prior_yaw_err_deg,
                             start_tilt_xy_deg=tilt.tolist())
                result = dict(program="slide", outcome="s1_gate_rejected")
                if (np.isfinite(est).all() and np.linalg.norm(est) <= 1. + 1e-9
                        and abs(est_yaw) <= 2. and np.linalg.norm(tilt) <= 2.):
                    pads = [task._tactile_manager.tactiles[f"{side}_tactile"] for side in ("left", "right")]
                    cfgs = [pad.sensor.cfg.marker_motion_sim_cfg for pad in pads]
                    # Convert image-plane gel displacement at the nominal marker plane to mm.
                    # Treat the larger pad displacement as the in-hand slip proxy.
                    scales = [1000. * np.asarray(cfg.real_size) / cfg.tactile_img_res for cfg in cfgs]

                    def marker_mm():
                        shifts = []
                        for pad, cfg, scale in zip(pads, cfgs, scales):
                            marker = pad.get_observations(["marker"])["marker"].cpu().numpy()
                            if marker.shape != (2, cfg.marker_params.num_markers, 2) or not np.isfinite(marker).all():
                                return np.full((2, 2), np.nan)
                            delta = np.mean(marker[1] - marker[0], axis=0)
                            if cfg.normalize:
                                delta *= cfg.tactile_img_res[0] / 2
                            shifts.append(delta * scale)
                        return np.asarray(shifts)

                    start_markers = marker_mm()

                    def slip_estimate_mm():
                        return float(np.linalg.norm(marker_mm() - start_markers, axis=1).max())

                    if args.fh_slide_record_motion:
                        motion = dict(start_step=int(task.step_count), dt_s=backend.dt,
                                      substeps=backend.substeps, commands=[])
                        original_step = backend.step

                        def record_slide_step(d_pos_mm, d_rotvec_deg):
                            start = int(task.step_count)
                            samples, flag = original_step(d_pos_mm, d_rotvec_deg)
                            motion["commands"].append(dict(
                                step=start, steps=len(samples), phase=backend.phase,
                                d_pos_mm=np.asarray(d_pos_mm).tolist(),
                                d_rotvec_deg=np.asarray(d_rotvec_deg).tolist()))
                            return samples, flag

                        fh_info["slide_motion"] = motion
                        backend.step = record_slide_step
                    skill = SlideSkill(backend, slip_estimate_mm=slip_estimate_mm, log=log)
                    reports = skill.run(est, est_yaw, start_tilt_xy=tilt,
                                        approach_sign=args.fh_slide_approach_sign)
                    terminal = reports[-2] if reports[-1].name == "retreat" else reports[-1]
                    capped = any(r.flag == "force_cap" or any(e["event"].startswith("hard_cap") for e in r.events)
                                 for r in reports)
                    result.update(outcome="cap" if capped else terminal.flag,
                                  slip_signal="max_pad_mean_marker_displacement_mm")
            else:
                if args.fh_program == "guided":
                    cov = FP.camera_prior_cov(est, along_frac=max(args.fh_prior_range_err, .2),
                                              across_deg=max(args.fh_prior_bearing_err_deg, 10.))
                    mmap = None if args.fh_moment_map is None else np.asarray(args.fh_moment_map).reshape(2, 2)
                    prior.update(cov=cov.ravel().tolist(), moment_map=args.fh_moment_map)
                    factory = lambda: FP.BeliefPlanner(mean_xy=est, cov=cov, moment_map=mmap)
                result = FP.f1_fixed(FP.Primitives(backend, log=log), planner_factory=factory)
            fh_info["prior"] = prior
            fh_info.update(program=result, tip_in_ee_m=backend.tip_in_ee.tolist(), **backend.bias_info(),
                           truth_start_xy_mm_diagnostic=backend.start_xy.tolist())  # never read by the primitives
            print("[fh] program " + json.dumps(result), flush=True)
            return {"seated": "clear", "cap": "cap"}.get(result["outcome"], "fh_fail")

        try:
            # Wall-clock budget: the uipc solver runs ~17 steps/s, so 8 rotations + re-pushes need minutes.
            while time.monotonic() - started < 1200:
                if fh_slide:
                    # S7/L1 own the slide result. Evaluation below still records truth.
                    out = fh_push()
                    if out == "cap":
                        rec.rows[-1]["skill_event"] = "cap"
                    break
                if control_seated():
                    out = confirm_seating(readout)
                    break
                event = [None]

                def stop():
                    if control_seated():
                        event[0] = "seated"
                    elif control_stalled():
                        event[0] = "jam"
                    return event[0] is not None

                # Retain the G2c stop and hard cap; the stall window can stop earlier.
                out = fh_push() if getattr(args, "skill_insert_mode", "stiff") == "fh" else compliant_push(stop) if getattr(args, "skill_insert_mode", "stiff") == "compliant" else shift([0, 0, -(CLEAR + hole_depth + args.g2c_overtravel_mm / 1000)],
                            "push", stop_normal=args.g2c_stop_n, cap=args.g2c_cap_n, until=stop, straight=True, from_command=rotations > 0 or edges > 0 and args.skill_oracle == "face"
                            or bool(getattr(task, "_skill_start", {}).get("requested_offset_mm", 0))
                            or bool(getattr(task, "_skill_start", {}).get("requested_tilt_deg", 0)))
                if out == "compliant_slip_abort":  # compliant mode only; supervisory monitor, never chased
                    rec.rows[-1]["skill_event"] = "slip_monitor_abort"
                    break
                if out == "saturated_unload_failed":
                    rec.rows[-1]["skill_event"] = out
                    break
                if out in ("compliant_feed_stall", "rim_edge", "saturated_misalign", "fh_fail"):
                    event[0] = "jam"
                if out == "cap":
                    rec.rows[-1]["skill_event"] = "cap"
                    break
                if out != "saturated_misalign" and (event[0] == "seated" or control_seated()):
                    out = confirm_seating(readout)
                    break
                if event[0] != "jam":
                    # At the normal-force stop hold the last target to evaluate the same stall window.
                    task.phase = "push"
                    for _ in range(int(.6 / dt) + 1):
                        task._step(False)
                        if force()[1] >= args.g2c_cap_n:
                            out = "cap"
                            break
                        if stop():
                            break
                    if out == "cap":
                        rec.rows[-1]["skill_event"] = "cap"
                        break
                    if event[0] == "seated" or control_seated():
                        out = confirm_seating(readout)
                        break
                    if event[0] != "jam":
                        break
                if out=='rim_edge' and getattr(args,'skill_readout_iterative',False) and edges>=getattr(args,'skill_readout_max_tries',4):
                    out='T1_retry_limit'
                    break
                if out=='rim_edge' and getattr(args,'skill_rim_probe','none')!='none':
                    probe=run_rim_probe()
                    probes.append(probe)
                    if args.skill_rim_probe_only or probe['status']!='complete':
                        out='rim_probe_'+probe['status']
                        break
                rec.rows[-1]["skill_event"] = "jam"
                before = truth()
                saturated_handover = out == "saturated_misalign"
                # Saturation may occur on the rim or after partial entry. Once
                # any tip is inside, use the existing unloaded in-hole tilt
                # correction; do not force a lateral face correction there.
                if readout is not None:
                    if edges >= (getattr(args,'skill_readout_max_tries',4) if getattr(args,'skill_readout_iterative',False) else 4):
                        out='correction_limit'
                        break
                    kind = readout.handover(out)
                    fallback = kind == 'in_hole_fallback_lift'
                    if fallback:
                        readout.fallback_count += 1
                        attribution.record('in-hole fallback',task.step_count,True,
                            selected=kind,reason='T2-in-hole/T5 not cleared; no loaded tilt or lateral correction')
                    # Capture T1 ONCE, before unloading/lift, only at a rim event.
                    try:
                        rim_prediction = readout.face(rec.rows,rec.marker_log,probes[-1]if probes else None) if not fallback and 'T1' not in truth_targets else None
                    except ValueError as error:
                        attribution.record('T1 correction',task.step_count,True,error=str(error))
                        out='readout_unavailable'
                        break
                else:
                    kind = (("in_hole" if before["truth_min_tip_depth_mm"] > 0. else "edge")
                            if saturated_handover else
                            "edge" if out == "rim_edge" else SV.jam_kind(before["truth_depth_mm"]))
                if args.skill_oracle == "none":
                    break
                if kind == "in_hole":
                    if rotations >= args.skill_max_rot:
                        break
                    # Unload the pinned tip before rotating; keep at least half the entry margin.
                    # Fixed 0.05 / 0.5 mm back-offs left late jams at 36 / 16 N; turns were absorbed in the gel.
                    relief = min(.001, max(0., (before["truth_depth_mm"] - 1.5) / 2000))
                    unload = shift([0, 0, relief], "skill_relief", cap=args.g2c_cap_n, straight=True,
                                   from_command=True, until=lambda: force()[1] <= 6.) if relief else "done"
                    if unload != "cap":
                        # Let unloading transients settle before measuring the correction vector.
                        for _ in range(max(1, int(.2 / dt))):
                            task._step(False)
                            if force()[1] >= args.g2c_cap_n:
                                unload = "cap"
                                break
                    rotate_before = truth()
                    if saturated_handover and force()[1] > 1.:
                        out = "saturated_unload_failed"
                        rec.rows[-1]["skill_event"] = out
                        break
                    rv = SP.tilt_correction(rotate_before["truth_rel_tilt_deg"], args.skill_gain, args.skill_step_deg)
                    out = unload if unload == "cap" else travel(rotate_about_tip(task.hole_pose.R @ rv),
                                "skill_rotate", cap=args.g2c_cap_n, straight=True, v=speed / 2, from_command=True)
                    rotations += 1
                elif args.skill_oracle == "face":
                    if edges >= (getattr(args,'skill_readout_max_tries',4) if getattr(args,'skill_readout_iterative',False) else 4):
                        break
                    # Clear the face before any XY/rotation; never recenter inside it.
                    distance = (hole_depth + .005 if readout is not None else
                                max(0., before["truth_min_tip_depth_mm"] + .5) / 1000 + .002)
                    def face_clear():
                        if readout is None:
                            return truth()["truth_min_tip_depth_mm"] <= -.5 and force()[1] <= 2.
                        selected=readout.clear(rec.rows,rec.marker_log,force()[1])
                        attribution.clear(rec.rows[-1],selected,force()[1])
                        return selected
                    lift_phase = 'in_hole_fallback_lift' if readout is not None and fallback else 'skill_face_lift'
                    out = shift(normal * distance, lift_phase, cap=args.g2c_cap_n,
                                straight=True, from_command=True, until=face_clear)
                    lifted = truth()
                    lift_ok = face_clear() if readout is not None else lifted["truth_min_tip_depth_mm"] <= -.5 and lifted["truth_force_N"] <= 2.
                    translation_before = lifted
                    if readout is not None:
                        # Fallback just unloads/lifts/retries; do not infer a face correction
                        # from an out-of-distribution in-hole T1 window.
                        if fallback:xy,rv=np.zeros(3),np.zeros(3)
                        elif 'T1' in truth_targets:
                            xy,rv=SP.face_correction(lifted['truth_tip_offset_xy_mm'],lifted['truth_rel_tilt_deg'])
                        else:xy,rv=rim_prediction
                        if not fallback and 'T1' not in truth_targets:
                            attribution.face(before,xy,rv,iterative=True)if getattr(args,'skill_readout_iterative',False)else attribution.face(before,xy,rv)
                    else:
                        xy, rv = SP.face_correction(lifted["truth_tip_offset_xy_mm"], lifted["truth_rel_tilt_deg"])
                    if out != "cap" and lift_ok and (readout is None or not fallback):
                        out = shift(task.hole_pose.R @ (xy / 1000), "skill_face_translate",
                                    cap=args.g2c_cap_n, straight=True, from_command=True)
                    rotate_before = truth()
                    # Re-measure tilt after translation; the full correction cap remains 1 deg.
                    if readout is None or 'T1' in truth_targets:
                        rv = SP.tilt_correction(rotate_before["truth_rel_tilt_deg"], 1., 1.)
                    if out != "cap" and lift_ok and (readout is None or not fallback):
                        face_goal = (rotate_about_tip(task.hole_pose.R @ rv,tip_world=readout_pivot())
                                     if readout is not None else rotate_about_tip(task.hole_pose.R @ rv))
                        out = travel(face_goal, "skill_face_rotate",
                                     cap=args.g2c_cap_n, straight=True, v=speed / 2, from_command=True)
                    elif out != "cap" and not lift_ok:
                        out = "face_lift_failed"
                    edges += 1
                else:
                    if edges >= 2:
                        break
                    # Lateral correction only after clearing the mouth.
                    out = shift([0, 0, max(0., top + .006 - tip()[1])], "skill_edge_lift",
                                cap=args.g2c_cap_n, straight=True)
                    if out != "cap":
                        if not correct_xy(task.hole_pose.p[:2]):
                            out = "timeout"
                        else:
                            _, error = align_placement(task.hole_pose.p[:2])
                            out = "cap" if error == "alignment_cap" else "timeout" if error else "done"
                    rv = np.zeros(3)
                    rotate_before = before
                    edges += 1
                corrections.append({"kind": kind, "rotvec_hole_deg": rv.tolist(), "before": before,
                                    "rotate_before": rotate_before, "after": truth(), "outcome": out})
                correction = corrections[-1]
                correction["inhand_change"] = SV.correction_metrics(before, correction["after"])
                correction["rotation_only_change"] = SV.correction_metrics(rotate_before, correction["after"])
                correction.update(SV.correction_lowload_metrics(rec.rows, corrections)[-1])
                if kind in ("edge", "in_hole_fallback_lift") and args.skill_oracle == "face":
                    correction.update(lift_after=lifted, lift_clear=lift_ok, translation_before=translation_before,
                                      translation_hole_mm=xy.tolist(), edge_accepted=correction["inhand_change"]["edge_accepted"])
                print(f"[skill] correction {len(corrections)} {kind} rv={rv.tolist()} "
                      f"tilt={rotate_before['truth_rel_tilt_deg']}->{corrections[-1]['after']['truth_rel_tilt_deg']} "
                      f"force={rotate_before['truth_force_N']:.2f}->{corrections[-1]['after']['truth_force_N']:.2f}", flush=True)
                if out in ("cap", "timeout", "face_lift_failed"):
                    rec.rows[-1]["skill_event"] = out
                    break
            else:
                rec.rows[-1]["skill_event"] = "timeout"
            if getattr(args, 'skill_barrier_floor', False) and seating['seated_confirmed']:
                # Privileged diagnostic positioning only; fixed arm target during hold.
                mid = hole_depth * 500.
                from skill_s2_barrier import position as barrier_position
                def floor_move(delta_mm):
                    delta_world = (task.hole_pose.R @ np.r_[delta_mm[:2], 0.] + normal * delta_mm[2]) / 1000.
                    return shift(delta_world, 'skill_barrier_position', cap=args.g2c_cap_n,
                                 straight=True, from_command=True)
                def floor_rotate(tilt_xy):
                    return travel(rotate_about_tip(task.hole_pose.R @ np.r_[tilt_xy, 0.]),
                                  'skill_barrier_rotate', cap=args.g2c_cap_n, straight=True,
                                  v=speed/2, from_command=True)
                floor_out, floor_history = barrier_position(truth, floor_move, floor_rotate, mid)
                floor_start = len(rec.rows)
                if floor_out != 'cap':
                    task.phase = 'skill_barrier_floor'
                    for _ in range(max(1, int(round(1. / dt)))):
                        task._step(False)
                        if force()[1] >= args.g2c_cap_n:
                            floor_out = 'cap'
                            break
                seating['barrier_floor'] = dict(outcome=floor_out, start_row=floor_start,
                    end_row=len(rec.rows), hold_s=(len(rec.rows)-floor_start)*dt,
                    final=truth(), positioning_history=floor_history, target_min_depth_mm=mid,
                    axial_command='fixed position; zero increment')
                floor_final = seating['barrier_floor']['final']
                seating['barrier_floor']['valid'] = (floor_out == 'done' and
                    abs(seating['barrier_floor']['hold_s'] - 1.) < dt/2 and
                    abs(floor_final['truth_min_tip_depth_mm'] - mid) < .25 and
                    np.linalg.norm(floor_final['truth_tip_offset_xy_mm']) < .25)
                from skill_s2_barrier import save_readout
                seating['barrier_floor']['readout_sidecar'] = save_readout(
                    args.out / f"barrier_floor_{int(rec.rows[0]['step'])}.npz", rec.rows, rec.marker_log,
                    seating['barrier_floor'])
            # Record unloaded residual even for a jam; preserve the terminal event separately.
            terminal_trace_rows = len(rec.rows)
            quiet = [0]
            def unloaded():
                quiet[0] = quiet[0] + 1 if force()[1] <= 2. else 0
                return quiet[0] >= max(1, int(round(.2 / dt)))
            unload_outcome = shift(normal * (hole_depth + .003), "skill_unload",
                                   cap=args.g2c_cap_n, straight=True, from_command=True, until=unloaded)
            unloaded_truth = truth()
            seating["unload_outcome"] = unload_outcome
            seating["unloaded"] = unloaded_truth["truth_force_N"] <= 2.
            seating["unload_force_N"] = unloaded_truth["truth_force_N"]
            seating["unloaded_min_tip_depth_mm"] = unloaded_truth["truth_min_tip_depth_mm"]
            seating["residual_axial_note"] = "Measured while still gripping; confounded by hole/wall friction when the plug remains in the hole."
            seating["residual_plug_still_in_hole"] = unloaded_truth["truth_min_tip_depth_mm"] > 0.
            seating["residual_axial_mm"] = (unloaded_truth["truth_inhand_offset_mm"][2] -
                                             rec.rows[0]["truth_inhand_offset_mm"][2]) if seating["unloaded"] else None
            if getattr(args, "skill_withdraw_residual", False):
                seating.update(measure_withdraw_residual())
        finally:
            rows = rec.stop()
            del task._skill_truth
        if getattr(args, "skill_insert_mode", "stiff") in ("compliant", "fh"):
            seating.update(elapsed_sim_s=SC.elapsed(rows, dt), baseline_step=int(rows[0]["step"]),
                           residual_end_step=int(rows[-1]["step"]))
        verdict = SV.episode_verdict(rows[:terminal_trace_rows], hole_depth * 1000, d_hat_mm)
        verdict.update({k: v for k, v in seating.items() if k != "confirmation"})
        s3 = attribution.finish(verdict['outcome']=='seated')
        s3.update(T1_probe_decisions=getattr(readout,'decisions',[]),iterative_T1=bool(getattr(args,'skill_readout_iterative',False)),T1_max_tries=getattr(args,'skill_readout_max_tries',4),T1_step_mm=.5 if getattr(args,'skill_readout_iterative',False) else None,T1_probe_bundle=str(getattr(args,'skill_t1_probe_bundle',None))if getattr(args,'skill_t1_probe_bundle',None) else None,
                  mode=('mixed' if truth_targets else 'readout') if readout is not None else 'truth',
                  truth_targets=sorted(truth_targets),terminal_control_outcome=out,
                  targets=sorted(readout.targets) if readout is not None else [],
                  in_hole_fallback_count=readout.fallback_count if readout is not None else 0,
                  T1_timing=('probe-start estimate, capped 0.5 mm XY, re-press/re-probe at most four tries; tilt diagnostic only'if getattr(args,'skill_readout_iterative',False) else 'pre-lift rim prediction applied once; no post-lift geometry remeasurement') if readout is not None and 'T1' not in truth_targets else 'teacher post-lift remeasurement (explicit T1 truth in mixed mode)')
        return {"schema": "skill-v1", "marker_sidecar": getattr(rec, "marker_sidecar", None),
                    "oracle": args.skill_oracle, "eps_velocity": args.eps_velocity,
                "seed": seed, "grasp_rot_cmd": grasp_rot, "grip": grip, "valid_placement": valid,
                "hole_depth_mm": hole_depth * 1000, "d_hat_mm": d_hat_mm, "trace": rows, "corrections": corrections,
                "verdict": verdict, "outcome": verdict["outcome"], "collection_complete": True,
                "start": getattr(task, "_skill_start", {}), "terminal_trace_rows": terminal_trace_rows, "s3": s3, "rim_probes":probes, "rim_probe_mode":getattr(args,'skill_rim_probe','none'), **seating,
                **({"insert_mode": "compliant", "compliant": compliant_info} if getattr(args, "skill_insert_mode", "stiff") == "compliant" else {}),
                **({"insert_mode": "fh", "fh": fh_info} if getattr(args, "skill_insert_mode", "stiff") == "fh" else {})}

    def withdraw():
        """Recorded slow pull until the plug is clear (tip above top + d_hat and |F| < 2 N for 0.2 s), then a
        0.2 s settled tail. A jam stops the pull; turn upright and centre on the hole in place, then retry.
        Collector-only recovery (privileged hole pose); excluded from learning."""
        quiet, jams, out = [0], 0, "done"

        def clear():
            _, low = tip()
            quiet[0] = quiet[0] + 1 if low > top + 0.0008 and force()[1] < 2.0 else 0
            return quiet[0] >= 24

        while True:
            out = shift([0, 0, hole_depth + 0.002 if args.g2c or args.skill else LIFT_MAX], "lift", jam=JAM, until=clear)
            if out != "jam" or jams >= JAM_TRIES:
                break
            jams += 1
            travel(upright_goal(), "unjam", cap=17.0)
        task.phase = "lift_tail"
        for _ in range(24):
            task._step(False)
        _, low = tip()
        return {"outcome": out, "jams": jams, "clear": out == "clear", "end_gap_mm": (low - top) * 1000}

    def run_g3_episode(init, upright_R, upright_clear_z, valid):
        """Policy uses only proprio and server outputs after the vision handoff."""
        started = time.monotonic()
        decisions, caps, corrections = [], [], 0
        G3_LATERAL_MAX = 4.0  # [mm]
        lateral = np.zeros(2)  # commanded slot-frame displacement since the handoff [mm]; capped at G3_LATERAL_MAX
        G3_GAIN = .7  # fraction of the offset estimate per translate step (round 1: full steps overshot and flipped)
        uprighted, last_offset, last_step = False, None, None
        rec.start()
        task._update_render()
        origin_z = float(robot.get_gripper_center_pose().p[2])
        outcome = "invalid_placement" if not valid else "running"

        def move(delta, phase, **kw):
            out = shift(delta, phase, straight=True, **kw)
            if out == "cap":
                caps.append(phase)
            return out

        def clearance(delta):
            if move([0, 0, delta], "lift", v=FREE_SPEED, cap=17.) == "cap":
                return False
            return settle()

        def height():
            task._update_render()
            return float(robot.get_gripper_center_pose().p[2])

        def push_state():
            fn, norm = force()
            return G3.push_status(max(0., last["signed"]), (origin_z - height()) * 1000 - CLEAR * 1000,
                                  hole_depth * 1000, norm)

        try:
            while outcome == "running":
                begin = len(rec.rows)
                out = move([0, 0, -(CLEAR + .001)], "approach", stop_normal=4., cap=CAP)
                if out == "cap":
                    outcome = "probe_cap"
                    break
                task._update_render()
                touch = robot.get_ee_pose()
                for axis in (0, 1):
                    for distance in (.0005, -.0005, 0.):
                        out = travel(touch.add_bias(slot_R[:, axis] * distance, coord="world"), "dither",
                                     cap=CAP, hold=HOLD, stall=STALL_DITHER)
                        if out == "cap":
                            caps.append("dither")
                            break
                    if out == "cap":
                        break
                if caps:
                    outcome = "probe_cap"
                    break
                reply = G3.query(rec.rows[begin:], args.g3_port, args.g3_policy)
                action = G3.decide(reply["state"], corrections, args.g3_max_corrections, uprighted)
                decisions.append({"action": action, "reply": reply, "corrections": corrections,
                                  "time_s": time.monotonic() - started})
                if action == "stop":
                    outcome = "correction_limit"
                    break
                if action in ("upright", "translate"):
                    corrections += 1
                    lift = .003 if action == "upright" else max(.0015, origin_z - height())
                    if not clearance(lift):
                        outcome = "correction_settle_timeout"
                        break
                    task._update_render()
                    here = robot.get_gripper_center_pose()
                    if action == "upright":
                        uprighted = True
                        origin_z = upright_clear_z
                        goal = robot.gripper_center_to_ee(Pose(here.p, t3d.quaternions.mat2quat(upright_R)))
                        if travel(goal, "correction", cap=17., v=FREE_SPEED, straight=True) == "cap":
                            caps.append("correction")
                    else:
                        # Guard: an off-scale estimate walked the plug 11 mm away in smoke (11-17); stay within
                        # G3_LATERAL_MAX of the handoff, which covers the 3 mm initial offsets plus estimate error.
                        offset = np.asarray(reply["offset_mm"], float)
                        if last_step is not None and np.linalg.norm(offset) > np.linalg.norm(last_offset):
                            # The last step made the estimate worse: undo half of it rather than trust a new direction.
                            target, backoff = lateral - .5 * last_step, True
                        else:
                            target, backoff = lateral - G3_GAIN * offset, False
                        if np.linalg.norm(target) > G3_LATERAL_MAX:
                            target *= G3_LATERAL_MAX / np.linalg.norm(target)
                        step, lateral = target - lateral, target
                        last_offset, last_step = (last_offset, None) if backoff else (offset, step)
                        decisions[-1].update(step_mm=step.tolist(), backoff=backoff)
                        delta = slot_R[:, :2] @ (step / 1000)
                        move(delta, "correction", cap=17., v=FREE_SPEED)
                    move([0, 0, origin_z - height()], "correction", cap=17., v=FREE_SPEED)
                    if caps or not settle():
                        outcome = "correction_cap" if caps else "correction_settle_timeout"
                        break
                    continue
                while True:
                    out = move([0, 0, -(hole_depth + .004)], "push", stop_normal=40., cap=45., v=.001,
                               until=lambda: push_state() != "continue")
                    status = "cap" if out == "cap" else push_state()
                    decisions.append({"action": "push_result", "status": status,
                                      "normal_N": max(0., last["signed"]),
                                      "travel_mm": (origin_z - height()) * 1000 - CLEAR * 1000,
                                      "entered": G3.entered(max(0., last["signed"]), (origin_z - height()) * 1000 - CLEAR * 1000),
                                      "corrections": corrections, "time_s": time.monotonic() - started})
                    if status != "jam":
                        outcome = status if status != "continue" else "push_exhausted"
                        break
                    action = G3.decide("jam", corrections, args.g3_max_corrections)
                    if action == "stop":
                        outcome = "correction_limit"
                        break
                    reply = G3.query(rec.rows[begin:], args.g3_port, args.g3_policy, "jam_direction")
                    decisions.append({"action": "unjam", "reply": reply, "corrections": corrections,
                                      "time_s": time.monotonic() - started})
                    if not reply["direction_valid"]:
                        outcome = "no_jam_direction"
                        break
                    corrections += 1
                    if not clearance(.001):
                        outcome = "correction_settle_timeout"
                        break
                    lateral = lateral + np.asarray(reply["correction_direction"], float) * .3
                    delta = slot_R[:, :2] @ (np.asarray(reply["correction_direction"]) * .0003)
                    move(delta, "correction", cap=17., v=FREE_SPEED)
                    if caps:
                        outcome = "correction_cap"
                        break
                break
        except (OSError, ValueError, KeyError) as error:
            outcome = "inference_error"
            decisions.append({"error": str(error)})
        finally:
            rows = rec.stop()
        maxima = {}
        for row in rows:
            f = float(np.linalg.norm(np.add(row["Fw_left"], row["Fw_right"])))
            maxima[row["phase"]] = max(maxima.get(row["phase"], 0.), f)
        if any(maxima.get(p, 0.) >= limit for p, limit in (("approach", 15.), ("dither", 15.), ("push", 45.), ("correction", 17.))):
            caps.append("recorded_force")
        _, low = tip()  # scoring only, never a policy input
        depth = (top - low) * 1000
        success = bool(valid and depth >= hole_depth * 1000 - .8 and not caps
                       and corrections <= args.g3_max_corrections and outcome != "inference_error")
        return {"schema": "g3-v1", "policy": args.g3_policy, "init": init, "decisions": decisions,
                "success": success, "outcome": "success" if success else outcome, "corrections": corrections,
                "time_s": time.monotonic() - started, "end_depth_mm": depth, "hole_depth_mm": hole_depth * 1000,
                "max_force_by_phase_N": maxima, "capped_phases": caps, "trace": rows,
                "seed": seed, "collection_complete": True, "planned_episodes": args.g3_episodes}

    if not settle():
        return samples, "initial_settle_timeout"
    grip = {"before_N": squeeze()}
    if args.g2c_squeeze_n is not None:
        grip.update(loosen(args.g2c_squeeze_n))
        print(f"[g2c] grip {json.dumps(grip)}", flush=True)
        if not grip["settled"] or grip["after_N"] > args.g2c_squeeze_n + 5:
            return samples, "grip_loosen_failed"
    initial_inhand = {"rotvec_deg": task.inhand_rotvec_deg().tolist(),
                      "offset_mm": task.inhand_offset_mm().tolist()}
    rng = np.random.default_rng(seed)
    # Same motion schedule for all states. Direction and sign vary across grasps.
    phis = ((seed + np.arange(min(args.g2b_dirs, 8))) % 8) * np.pi / 4
    if args.g2b_dirs > 8:
        phis = np.arange(args.g2b_dirs) * 2 * np.pi / args.g2b_dirs
    configurations = [(state, k, phi) for k, phi in enumerate(phis)
                      for state in (args.g2c_states if args.g2c else
                                    ("aligned", "tilted", "partially_aligned", "off_hole"))]
    if args.skill:
        configurations = [("aligned", k, 0.) for k in range(args.g2b_dirs)]
    elif args.g3:
        configurations = [("g3", k, 0.) for k in range(args.g3_episodes)]
    else:
        rng.shuffle(configurations)
    placement_clear = CLEAR + .006 if args.skill_vis_audit else .006 + control_lift
    for state, k, phi in configurations:
        if args.g3:
            radius = float(rng.choice([0, 1, 2, 3]))
            phi, tilt_phi = rng.uniform(0, 2 * np.pi, 2)
            tilt = 12. if rng.random() < .3 else 0.
            state = "tilted" if tilt else "off_hole" if radius else "aligned"
        else:
            radius = {"aligned": 0.0, "tilted": 0.0, "partially_aligned": 1.0, "off_hole": 3.0}[state]
            if args.g2b_radii and radius:
                # G3 round 2 (11-18): the fixed 1 / 3 mm grid left the 0.2-0.8 mm residuals of closed-loop
                # corrections to extrapolation; sample the radius grid and the direction densely instead.
                near = [r for r in args.g2b_radii if (r < 2) == (state == "partially_aligned")]
                radius, phi = float(rng.choice(near)), float(rng.uniform(0, 2 * np.pi))
            tilt = args.g2b_tilt_deg if state == "tilted" or (state in ("partially_aligned", "off_hole") and (seed + k) % 2) else 0.0
            tilt_phi = phi
        offset = radius * np.array([np.cos(phi), np.sin(phi)])
        task.phase = "placement"
        path_fixes.clear()
        inhand_trace = [task.inhand_rotvec_deg().tolist()]
        # Collector may lift/reposition. All setup is above the face and excluded from learning.
        _, low = tip()
        shift([0, 0, max(0.0, top + placement_clear - low)], "lift", v=FREE_SPEED)
        desired_R = task.hole_pose.R @ t3d.axangles.axangle2mat([np.cos(tilt_phi), np.sin(tilt_phi), 0], np.deg2rad(tilt))
        task._update_render()
        inhand = robot.get_inhand_pose(task.prism)
        upright_R = task.hole_pose.R @ inhand.R.T
        goal_xy = task.hole_pose.p[:2] + (slot_R[:, :2] @ (offset / 1000))[:2]
        plug = task.prism.get_pose()
        if args.g3:
            upright_vertices = ((task.prism.vertices - plug.p) @ plug.R) @ task.hole_pose.R.T
            bottom0 = upright_vertices[:, 2].min()
            foot0 = upright_vertices[upright_vertices[:, 2] < bottom0 + .001].mean(0)
            origin0 = np.r_[goal_xy - foot0[:2], top + CLEAR - bottom0]
            pose0 = Pose(origin0, t3d.quaternions.mat2quat(task.hole_pose.R))
            upright_clear_z = float((pose0.to_transformation_matrix() @ inhand.inv().to_transformation_matrix())[2, 3])
        rotated = ((task.prism.vertices - plug.p) @ plug.R) @ desired_R.T
        bottom = rotated[:, 2].min()
        footprint = rotated[rotated[:, 2] < bottom + 0.001].mean(0)
        origin = np.r_[goal_xy - footprint[:2], top + placement_clear - bottom]
        pose = Pose(origin, t3d.quaternions.mat2quat(desired_R))
        gc = Pose.from_matrix(pose.to_transformation_matrix() @ inhand.inv().to_transformation_matrix())
        # Free-space placement may be faster; no contact probing occurs here.
        # Reorient 20 mm higher, then descend: turning 12 deg on the way at top + 6 mm turned the plug 11 deg
        # in hand (fix3, even slowed 4x), so the swept plug touched the face.
        dil = {} if args.g2b_placement_dilation is None else {"time_dilation_factor": args.g2b_placement_dilation}
        high = Pose(np.asarray(gc.p) + np.array([0.0, 0.0, 0.02]), gc.q)
        shift([0, 0, 0.02], "placement", v=FREE_SPEED, cap=17.0)
        for target in (high, gc):
            if not task.move(task.atom.move_to_pose(robot.gripper_center_to_ee(target)), is_save=False, **dil):
                raise RuntimeError("G2b free-space placement failed")
        inhand_trace.append(task.inhand_rotvec_deg().tolist())
        if not correct_xy(goal_xy):
            return samples, "placement_settle_timeout"
        if not settle():
            return samples, "probe_settle_timeout"
        align_iters = []
        if (args.g2c or args.skill) and tilt == 0 and args.g2c_align_tol_deg is not None:
            align_iters, error = align_placement(goal_xy)
            if error is not None:
                return samples, error
        inhand_trace.append(task.inhand_rotvec_deg().tolist())
        tp, low = tip()
        achieved = (slot_R.T @ (tp - np.r_[task.hole_pose.p[:2], tp[2]]))[:2] * 1000
        axis = task.prism.get_pose().R[:, 2]
        tilt_meas = float(np.rad2deg(np.arccos(np.clip(abs(np.dot(axis, task.hole_pose.R[:, 2])), 0, 1))))
        valid = bool(np.linalg.norm(achieved - offset) < 0.25 and abs(low - top - CLEAR) < 0.00025
                     and abs(tilt_meas - tilt) < 2)
        if (args.g2c or args.skill) and tilt == 0 and args.g2c_align_tol_deg is not None:
            valid = valid and tilt_meas <= args.g2c_align_tol_deg
        baseline = sum((np.asarray(task._tactile_manager.tactiles[f"{side}_tactile"].get_attachment_wrench()[0])
                        for side in ("left", "right")), np.zeros(3))
        if args.skill:
            if not valid:
                (args.out / 's3_setup_failure.json').write_text(json.dumps(dict(outcome='invalid_placement',
                    s3=dict(success=False,failure_node='approach',first_divergence=None,
                            attribution_note='setup failed before loaded readout control'))))
                return samples, "invalid_placement"
            if not skill_start_setup():
                (args.out / f"skill_setup_{k + 1}.json").write_text(json.dumps(task._skill_start, indent=2))
                (args.out / 's3_setup_failure.json').write_text(json.dumps(dict(outcome='setup_failed',
                    s3=dict(success=False,failure_node='approach',first_divergence=None,
                            attribution_note='setup failed before loaded readout control'))))
                return samples, "setup_failed"
            (args.out / f"skill_setup_{k + 1}.json").write_text(json.dumps(task._skill_start, indent=2))
            if args.skill_vis_audit:
                from skill_vis_audit import save_camera, plane_clearance, lowest_face_contour, contour_visibility
                audit = dict(seed=seed, setup=task._skill_start, heights=[], no_insertion=True,
                    visibility_definition="existing visibility_report: 162 points at face and 2mm inside; tol 1.5mm",
                    noise_note="noise-free measurement only; estimator accuracy with realistic RGB/depth noise is S4-2")
                plug_pose = task.prism.get_pose()
                # Actor stores the undeformed surface in its initial world pose.
                initial = task.prism._initial_transform
                rest_body = (task.prism._initial_surface_vertices-initial[:3, 3]) @ initial[:3, :3]
                contour_body = lowest_face_contour(rest_body)
                min_clearance = [float('inf')]
                def clearance_guard():
                    gap = plane_clearance(task.prism.vertices, task.slot.vertices, normal)
                    min_clearance[0] = min(min_clearance[0], gap)
                task._vis_clearance_guard = clearance_guard
                clearance_guard()
                for pose in args.skill_vis_audit:
                    height = pose['height_mm']
                    # Lift first, translate above all fixture geometry, then descend without rotation.
                    if pose['name'].startswith('side'):
                        clearance_height = max(10., height)
                        tp, low = tip()
                        if shift([0, 0, max(0., top+clearance_height/1000-low)], 'skill_vis_lift',
                                 v=FREE_SPEED, cap=17., straight=True) != 'done' or not settle():
                            raise RuntimeError('side clearance lift failed')
                        target = task.hole_pose.p + slot_R @ np.array([pose['x_mm']/1000, pose['y_mm']/1000, 0.])
                        for _ in range(5):
                            tp, _ = tip()
                            delta = np.r_[target[:2]-tp[:2], 0.]
                            if np.linalg.norm(delta) < .0002:
                                break
                            if shift(delta, 'skill_vis_side', v=FREE_SPEED, cap=17., straight=True) != 'done' or not settle():
                                raise RuntimeError('side lateral move failed')
                    _, low = tip()
                    outcome = shift([0, 0, top + height/1000 - low], "skill_vis_hover",
                                    v=FREE_SPEED, cap=17., straight=True)
                    if outcome != "done" or not settle():
                        raise RuntimeError("visibility hover motion/settle failed")
                    task._update_render()
                    clearance_guard()
                    actual_height = (tip()[1] - top)*1000
                    actual_xy = ((tip()[0]-task.hole_pose.p) @ slot_R)[:2]*1000
                    if actual_height < 1. or abs(actual_height-height) > .5:
                        raise RuntimeError("visibility clearance/tracking failed")
                    if pose['name'].startswith('side') and np.linalg.norm(actual_xy-[pose['x_mm'], pose['y_mm']]) > .5:
                        raise RuntimeError('side XY tracking failed')
                    directory = args.out / pose['name']
                    directory.mkdir(parents=True, exist_ok=True)
                    previous = task._lab_out
                    try:
                        task._lab_out = directory
                        report = visibility_report(task)
                    finally:
                        task._lab_out = previous
                    points, _ = slot_opening_points(task)
                    plug_pose = task.prism.get_pose()
                    contour_world = contour_body @ plug_pose.R.T + plug_pose.p
                    np.save(directory / "opening_points_world_m.npy", points)
                    np.save(directory / "plug_contour_world_m.npy", contour_world)
                    cameras = {}
                    for name, cam in task._camera_manager.cameras.items():
                        R = t3d.quaternions.quat2mat(cam.data.quat_w_ros[0].cpu().numpy())
                        depth = cam.data.output["depth"][0,:,:,0].cpu().numpy()
                        K = cam.data.intrinsic_matrices[0].cpu().numpy()
                        position = cam.data.pos_w[0].cpu().numpy()
                        metadata = save_camera(directory, name, cam.data.output["rgb"][0].cpu().numpy(),
                            depth, K, position, R, points[:len(points)//2], task.slot.get_pose().R)
                        metadata.update(report[name])
                        metadata['plug_tip_contour'] = contour_visibility(contour_world, depth, K, position, R)
                        metadata['plug_tip_in_view'] = metadata['plug_tip_contour']['in_view'] > 0
                        metadata['plug_tip_visible'] = metadata['plug_tip_contour']['visible'] > 0
                        metadata['visibility_gate'] = metadata['visible_frac'] >= .5 and metadata['px_per_mm_min'] >= 5.
                        metadata['side_opening_gate'] = metadata['visible_frac'] >= .8
                        cameras[name] = metadata
                    row = dict(requested_height_mm=height, actual_height_mm=actual_height,
                        pose=pose, actual_tip_xy_hole_mm=actual_xy.tolist(),
                        min_path_fixture_clearance_mm=min_clearance[0]*1000,
                        geometry=skill_geometry(), visibility_report=report, cameras=cameras)
                    (directory / "visibility.json").write_text(json.dumps(row, indent=2))
                    audit['heights'].append(row)
                task._vis_clearance_guard = None
                (args.out / "visibility_audit.json").write_text(json.dumps(audit, indent=2))
                print('[S4_VIS_AUDIT_COMPLETE]', flush=True)
                return samples, "visibility_audit_complete"
            episode = run_skill_episode(valid)
            samples.append(episode)
            if 's3' in episode:
                (args.out / f"s3_episode_{k + 1}.json").write_text(json.dumps(
                    dict(schema='s3-episode-verdict-v1',seed=seed,outcome=episode['outcome'],
                         verdict=episode['verdict'],s3=episode['s3']),indent=2))
            # All skill conditions get an early checkpoint, including CPU-analysis grid runs.
            np.save(args.out / f"skill_recording_{k + 1}.npy", np.array([episode], dtype=object), allow_pickle=True)
            if args.video_every > 0:
                # Persist the completed episode before the separate withdrawal.
                rec.save_video(args.out / f"video_skill_{k + 1}.npy")
            if not args.skill_control_hold and getattr(args,'skill_readout_bundle',None) is None and not getattr(args,'skill_rim_probe_only',False):
                episode["withdraw"] = withdraw()
            print(f"[skill] {k + 1} {episode['outcome']} corrections={len(episode['corrections'])}", flush=True)
            if args.video_every > 0:
                rec.save_video(args.out / f"video_skill_{k + 1}_withdraw.npy")
            continue
        if args.g3:
            episode = run_g3_episode({"radius_mm": radius, "offset_mm": offset.tolist(), "direction_rad": float(phi),
                                      "tilt_deg": tilt, "tilt_direction_rad": float(tilt_phi),
                                      "achieved_offset_mm": achieved.tolist(), "achieved_tilt_deg": tilt_meas}, upright_R, upright_clear_z, valid)
            samples.append(episode)
            episode["withdraw"] = withdraw()
            print(f"[g3] {k + 1}/{args.g3_episodes} {args.g3_policy} {episode['outcome']} corrections={episode['corrections']}", flush=True)
            continue
        rec.start()
        outcome = shift([0, 0, -(CLEAR + 0.001)], "approach", stop_normal=4.0, cap=CAP)
        capped = []
        # Symmetric rocking on the plug's bottom edge, two slot-frame axes. Pivoting at the tip centre
        # (or at gc, 1-2 cm higher) drives the descending edge of the ~14 mm face into the fixed slot
        # top and the force runs into the cap; rocking on the descending edge lifts the other side,
        # as a hand does, so the preload stays roughly constant.
        if outcome != "cap" and not args.g2b_skip_rock:
            task._update_render()
            anchor = robot.get_gripper_center_pose()
            v = task.prism.vertices
            foot = v[v[:, 2] < v[:, 2].min() + 0.0005]
            for axis_index in (0, 1):
                for angle in (args.g2b_rock_deg, -args.g2b_rock_deg, 0):
                    Rd = t3d.axangles.axangle2mat(slot_R[:, axis_index], np.deg2rad(angle))
                    # candidate pivots: footprint vertices; keep the one that pushes no footprint vertex down
                    drop = [float(((foot - c) @ Rd.T + c)[:, 2].min() - foot[:, 2].min()) for c in foot]
                    pivot = foot[int(np.argmax(drop))]
                    p = pivot + Rd @ (np.asarray(anchor.p) - pivot)
                    goal = robot.gripper_center_to_ee(Pose(p, t3d.quaternions.mat2quat(Rd @ anchor.R)))
                    outcome = travel(goal, "rock", cap=CAP, hold=HOLD, v=speed / 2)
                    if outcome == "cap":
                        break
                if outcome == "cap":
                    break
            # Rocking accumulates 5-7 N of shear (plug tip pinned by friction or the slot wall) whatever
            # the normal load; a cap ends only that phase: unload back to the anchor pose, re-touch, go on.
            if outcome == "cap":
                capped.append("rock")
                outcome = recover(anchor)
        stalls = []
        if outcome != "cap" and not args.g2c:
            # Goals relative to the touch pose (not chained shifts), so a stalled move does not offset the rest.
            task._update_render()
            touch = robot.get_ee_pose()
            for axis_index in (0, 1):
                for distance in (0.0005, -0.0005, 0.0):
                    outcome = travel(touch.add_bias(slot_R[:, axis_index] * distance, coord="world"), "dither",
                                     cap=CAP, hold=HOLD, stall=STALL_DITHER)
                    if outcome == "stall":
                        stalls.append(["dither", axis_index, distance])
                    if outcome == "cap":
                        break
                if outcome == "cap":
                    break
            if outcome == "cap":
                capped.append("dither")
                task._update_render()
                outcome = recover(robot.get_gripper_center_pose())
        if outcome != "cap" and args.g2c:
            # Push to the floor and past it: bottom-out compresses the gel; resistance above the grip friction
            # slides the plug up in the hand; a tilted plug may jam on the way. Labels come from prism vs gc.
            outcome = shift([0, 0, -(hole_depth + args.g2c_overtravel_mm / 1000)], "push",
                            stop_normal=args.g2c_stop_n, cap=args.g2c_cap_n)
        elif outcome != "cap":
            outcome = shift([0, 0, -0.002], "push", stop_normal=12.0, cap=PUSH_CAP, stall=STALL_PUSH)
            if outcome == "stall":
                stalls.append(["push", None, None])
        rows = rec.stop()
        # First persistent crossing, with a previous above-threshold row; not bottoming out.
        event_step = None
        for i in range(1, len(rows) - 2):
            if (rows[i - 1]["plug_min_z"] >= top - 0.0003
                    and all(r["plug_min_z"] < top - 0.0003 for r in rows[i:i + 3])):
                event_step = rows[i]["step"]
                break
        maxima = {}
        for r in rows:
            f = float(np.linalg.norm(np.add(r["Fw_left"], r["Fw_right"])))
            maxima[r["phase"]] = max(maxima.get(r["phase"], 0), f)
        samples.append({"schema": "g2c-v1" if args.g2c else "g2b-v2", "state": state, "offset_mm": achieved.tolist(),
                        "offset_cmd_mm": offset.tolist(), "tilt_deg": tilt_meas,
                        "event_step": event_step, "max_force_by_phase_N": maxima, "valid_placement": valid,
                        "outcome": outcome, "capped_phases": capped, "stalls": stalls, "hole_depth_mm": None if hole_depth is None else hole_depth * 1000,
                        "floor_z": floor_z, "trace": rows, "dt": dt, "seed": seed,
                        "grasp_rot_cmd": grasp_rot, "grasp_dx_cmd": dx, "initial_inhand": initial_inhand,
                        "grasp_depth_mm": grip_depth, "grip": grip, "tactile_every": args.g2b_tactile_every,
                        "collection_complete": False, "planned_probes": len(configurations)})
        if args.g2c and args.g2c_align_tol_deg is not None:
            samples[-1]["align_iters"] = align_iters
        # Always withdraw before changing geometry, including after a safety stop.
        rec.active = True  # append withdrawal to this probe's trace; never a learning input
        wd = withdraw()
        rec.stop()
        samples[-1]["withdraw"] = wd
        _, low = tip()
        shift([0, 0, max(0.0, top + 0.006 - low)], "lift", v=FREE_SPEED)
        for r in rows:
            if r["phase"] in ("lift", "unjam", "lift_tail"):
                f = float(np.linalg.norm(np.add(r["Fw_left"], r["Fw_right"])))
                maxima[r["phase"]] = max(maxima.get(r["phase"], 0), f)
        samples[-1]["path_fixes"] = list(path_fixes)
        samples[-1]["placement_inhand_deg"] = inhand_trace  # before placement, after the free move, at the probe start
        print(f"[g2b] {len(samples)}/{len(configurations)} {state} valid={valid} event={event_step} outcome={outcome} capped={capped} stalls={len(stalls)} path_fixes={path_fixes} withdraw={wd} max={maxima}", flush=True)
        # A cap stop drops only this probe; a real overshoot past the gate ends the grasp.
        probing = max([maxima.get(k, 0.0) for k in ("approach", "rock", "dither")] + [0.0])
        push_limit = args.g2c_cap_n if args.g2c else 15.0
        if probing > 15.0 + 2.0 or maxima.get("push", 0.0) > push_limit + 2.0:
            return samples, "force_stop"
    for sample in samples:
        sample["collection_complete"] = True
    return samples, "ok"


def vision_gripper_center_base(robot, hand):
    # Same EE-to-center transform as get_gripper_center_pose(), with a fresh
    # PhysX pose because articulation-data timestamps advance on scene.update().
    raw = robot.robot.root_physx_view.get_root_transforms()[0].cpu().numpy()
    root = Pose(raw[:3], raw[[6, 3, 4, 5]])
    return robot.ee_to_gripper_center(hand.rebase(root)).p


def vision_tick_snapshot(task, *, is_replay, slip_markers=False):
    """Read post-step truth and raw pad samples without exposing them to control."""
    from uipc import view
    from uipc.core import ContactSystemFeature
    from uipc.geometry import Geometry
    from compliant_insert import wrench_at_tip
    from fh_diag_log import readout_sample, slip_marker_sample

    robot = task._robot_manager
    physx = robot.robot.root_physx_view
    feature = task.uipc_sim.world.features().find(ContactSystemFeature)
    gradients = Geometry()
    widths = {"PT": 4, "EE": 4, "PE": 3, "PP": 2}
    primitives = [(kind, widths[kind.split("+")[0]]) for kind in feature.contact_primitive_types()
                  if kind.split("+")[0] in widths] if feature is not None else []
    if primitives:
        plug_start, plug_count = _geo_range(task, task.prism.body.obj_id)
        slot_start, slot_count = _geo_range(task, task.slot.body.obj_id)
    dt2 = float(task.uipc_sim.cfg.dt) ** 2
    pads = [task._tactile_manager.tactiles[f"{side}_tactile"] for side in ("left", "right")]

    def socket_contact():
        if not primitives:
            return np.full(3, np.nan), np.nan
        total, peak = np.zeros(3), 0.
        for kind, width in primitives:
            feature.contact_gradient(kind, gradients)
            instances = gradients.instances()
            if not instances.size():
                continue
            ids = np.asarray(view(instances.find("i"))).reshape(-1, width)
            plug = (ids >= plug_start) & (ids < plug_start + plug_count)
            slot = (ids >= slot_start) & (ids < slot_start + slot_count)
            pairs = plug.any(axis=1) & slot.any(axis=1)
            if pairs.any():
                grads = np.asarray(view(instances.find("grad"))).reshape(-1, width, 3)[pairs]
                forces = -(grads * plug[pairs, :, None]).sum(axis=1) / dt2
                total += forces.sum(axis=0)
                peak = max(peak, float(np.linalg.norm(forces, axis=1).max()))
        return total, peak

    def snapshot(backend, q, sensed):
        hand, plug = task.vision_hand_world(), task.prism.get_pose()
        measured_q = physx.get_dof_positions()[0, robot._arm_ids].detach().cpu().numpy()
        force, moment = np.asarray([pad.get_attachment_wrench(tared=False) for pad in pads]).transpose(1, 0, 2)
        pad_force_tare, pad_moment_tare = np.asarray([pad._force_tare for pad in pads]).transpose(1, 0, 2)
        readout = readout_sample(measured_q, vision_gripper_center_base(robot, hand),
                                 force, moment, pad_force_tare, pad_moment_tare)
        if slip_markers:
            readout.update(slip_marker_sample(pads))
        origins = np.array([pad.get_attach_pose().p for pad in pads])
        control_tip = backend._tip_world()
        raw = wrench_at_tip(force - pad_force_tare, moment - pad_moment_tare, origins, control_tip, backend.H)
        tare = getattr(backend, "bias", np.full((2, 3), np.nan))
        if sensed is None:
            sensed = np.asarray(raw) - tare
        socket_force, socket_peak = socket_contact()
        phase = task.phase
        guard = backend.vision_guard
        free_air = guard is not None and phase.removeprefix("fh_") in guard.FREE_AIR_PHASES
        cap = np.nan if guard is None else guard.FREE_AIR_SANITY_N if free_air else backend.cap_n
        replay_checked = is_replay and phase not in ("fh_grasp_settle", "fh_zero")
        return dict(tick=int(task.step_count), phase=phase, joint_target_rad=q.detach().cpu().numpy().copy(),
                    hand_world_m_wxyz=np.r_[hand.p, hand.q],
                    plug_in_hand_m_wxyz=np.r_[hand.R.T @ (plug.p - hand.p),
                                              t3d.quaternions.mat2quat(hand.R.T @ plug.R)],
                    pad_wrench_hand_N_Nm=np.column_stack((force @ hand.R, moment @ hand.R)),
                    pad_tare_hand_N_Nm=np.column_stack((pad_force_tare @ hand.R, pad_moment_tare @ hand.R)),
                    pad_origin_hand_m=(origins - hand.p) @ hand.R,
                    wrench_frame_world_m_R=np.column_stack((backend.frame_pose.p, backend.H)),
                    control_tip_world_m=control_tip,
                    raw_wrench=np.ravel(raw), tare_wrench=np.ravel(tare), tared_wrench=np.ravel(sensed),
                    active_cap_N=cap, external_limit_N=0. if replay_checked else 2. if free_air else np.nan,
                    socket_force_world_N=socket_force, socket_primitive_peak_N=socket_peak, **readout)

    return snapshot


def capture_sim_state(task):
    """Isaac articulation, tactile tare/filter and task counters at a tick boundary.

    The PhysX arm drives the gel attachments one way (no uipc -> PhysX feedback), so joint state plus
    targets fully define the Isaac side. libuipc state is saved separately by World.dump().
    """
    import copy

    data = task._robot_manager.robot.data

    def array(tensor):
        return tensor.detach().cpu().numpy().copy()

    q_cmd = getattr(task, "_q_cmd", None)
    return dict(
        step_count=int(task.step_count), physics_step_count=int(task._physics_step_count),
        uipc_frame=int(task.uipc_sim.world.frame()), phase=task.phase,
        joint_pos=array(data.joint_pos), joint_vel=array(data.joint_vel),
        joint_pos_target=array(data.joint_pos_target), joint_vel_target=array(data.joint_vel_target),
        q_cmd=None if q_cmd is None else array(q_cmd), rng=task.rng.bit_generator.state,
        tactile={name: dict(force_tare=tuple(np.array(v, copy=True) for v in sensor._force_tare),
                            force_filter=copy.deepcopy(sensor._force_filter))
                 for name, sensor in task._tactile_manager.tactiles.items()},
    )


def restore_sim_state(task, state, frame):
    """Recover libuipc ``frame`` (files already staged in the workspace) and write the Isaac state."""
    import torch

    world = task.uipc_sim.world
    if not world.recover(frame) or not world.is_valid():
        raise RuntimeError(f"libuipc recover({frame}) failed")
    world.retrieve()
    if int(world.frame()) != state["uipc_frame"]:
        raise RuntimeError(f"libuipc frame {world.frame()} != saved {state['uipc_frame']}")
    robot = task._robot_manager.robot
    reference = robot.data.joint_pos

    def tensor(value):
        return torch.as_tensor(value, device=reference.device, dtype=reference.dtype)

    robot.write_joint_state_to_sim(tensor(state["joint_pos"]), tensor(state["joint_vel"]))
    robot.set_joint_position_target(tensor(state["joint_pos_target"]))
    robot.set_joint_velocity_target(tensor(state["joint_vel_target"]))
    robot.write_data_to_sim()
    forward = getattr(task.sim, "forward", None)
    if forward is not None:
        forward()  # refresh link transforms read by vision_hand_world before the first step
    task.step_count = state["step_count"]
    task._physics_step_count = state["physics_step_count"]
    task._last_render_physics_step = state["physics_step_count"] - 1
    task.phase = state["phase"]
    if state["q_cmd"] is not None:
        task._q_cmd = tensor(state["q_cmd"])
    task.rng.bit_generator.state = state["rng"]
    for name, sensor in task._tactile_manager.tactiles.items():
        saved = state["tactile"][name]
        sensor._force_tare = tuple(np.array(v, copy=True) for v in saved["force_tare"])
        sensor._force_filter = saved["force_filter"]
    task._update_render()


def run_vision_entry(task, rec, seed, bridge=None):
    """Vision-only insertion after picking the plug from the known stock fixture."""
    from dataclasses import replace
    from scipy.spatial.transform import Rotation
    from uipc import view
    from uipc.core import ContactSystemFeature
    from uipc.geometry import Geometry
    import fh_lab_backend as FLB
    import vision_entry_skill as VE
    import fh_motion_replay as MR
    import vision_rel_pose as VR

    if args.fh_agent != "off":
        from hdmi_gates import fh_lab_backend as FLB

    root = Path(__file__).resolve().parents[1] / "var/hdmi_gates/skill"
    directory = args.out / f"vision_entry_s{seed}"
    directory.mkdir(parents=True, exist_ok=True)
    geometry = VR.Geometry.load(root)
    pose_set = json.loads((root / "fh_f2b/geometry_summary_a3.json").read_text())["selected"]
    selected = pose_set[args.fh_vision_observation_pose - 1]
    if (selected["axis"] != "short" or not selected["robust"] or not selected["r2_side"]
            or np.sign(selected["signed_offset_mm"]) != args.fh_slide_approach_sign):
        raise ValueError("selected F2b pose must match the qualified R2 approach side")
    offset = np.array([selected["signed_offset_mm"], 0., selected["height_mm"]])

    class MotionCap(RuntimeError):
        pass

    class CaptureSettleTimeout(RuntimeError):
        pass

    task.reset(seed=seed)
    if not task.plan_success:
        raise RuntimeError("vision_entry: fixture grasp failed")
    robot = task._robot_manager
    mount_mm = task.vision_wrist_mount.copy()
    mount_mm[:3, 3] *= 1000.
    initial = VR.nominal_plug_in_camera(mount_mm)
    hand_from_plug = mount_mm @ initial
    hand_from_tip = hand_from_plug.copy()
    hand_from_tip[:3, 3] = VR.transform(hand_from_plug, geometry.tip_offset)
    frames, commands, calls, free_air = [], [], [], []
    replay = json.loads(args.fh_vision_replay_motion.read_text()) if args.fh_vision_replay_motion else None
    setup_delta, setup_turn = SP.start_vectors(args.skill_start_offset_mm, args.skill_start_offset_dir_deg,
                                               args.skill_start_tilt_deg, args.skill_start_tilt_dir_deg)
    setup = dict(offset_mm=setup_delta.tolist(), rotation_deg=setup_turn.tolist())
    import fh_checkpoint as FC

    resume = None
    if args.fh_resume_state is not None:
        manifest = FC.verify(args.fh_resume_state)
        FC.require_identity(manifest, args, seed, setup)
        changed = FC.code_changes(manifest, (__file__, VE.__file__, FLB.__file__))
        if changed:
            print(f"[vision_entry] WARNING checkpoint code differs: {changed} (pre-descent behaviour "
                  "must be unchanged for a valid resume)", flush=True)
        resume = FC.load_state(args.fh_resume_state)

    def images(label, names):
        task._update_render()
        pair = []
        for name in names:
            data = task._camera_manager.cameras[name].data
            xyz = camera_pose_world(task, name).to_transformation_matrix().copy()
            xyz[:3, 3] *= 1000.
            rgb = data.output["rgb"][0, ..., :3].cpu().numpy()
            depth = data.output["depth"][0, :, :, 0].cpu().numpy() * 1000.
            intrinsics = data.intrinsic_matrices[0].cpu().numpy()
            file = f"{label}_{name}.npz"
            xyz_m = xyz.copy()
            xyz_m[:3, 3] /= 1000.
            np.savez_compressed(directory / file, rgb=rgb, depth=depth / 1000.,
                                intrinsics=intrinsics, camera_to_world=xyz_m)
            pair.append(VR.Camera(rgb, depth, intrinsics, xyz))
        frames.append(dict(label=label, step=int(task.step_count),
                           images=[f"{label}_{name}.npz" for name in names]))
        if args.fh_vision_concave_mask:
            frames[-1]["fh_vision_concave_mask"] = True
        return pair

    if replay is not None:
        if (replay["seed"] != seed or replay["setup"] != setup
                or not math.isclose(replay["dt_s"], task.physics_dt)):
            raise ValueError("matched replay requires the same seed, condition and physics timestep")
        opening = np.asarray(replay["coarse_opening_mm"])
    elif resume is not None:
        # The arm is still at home here; reuse the saved coarse fit instead of a new head image.
        opening = np.asarray(resume["python"]["opening"])
    else:
        head, = images("coarse", ("head",))
        diagnostics = {}
        try:
            # The wrist estimate decides keyed orientation before the insertion approach.
            if not args.fh_vision_concave_mask:
                opening = VR.fit_opening(head, geometry, diagnostics=diagnostics, keyed="prior")
            else:
                opening = VR.fit_opening(head, geometry, diagnostics=diagnostics,
                                         keyed="prior", concave_mask=True)
        except (ValueError, np.linalg.LinAlgError) as error:
            frames[-1]["error"] = str(error)
            (directory / "vision.json").write_text(json.dumps(dict(frames=frames, calls=[])))
            return dict(seed=seed, program="vision_entry", outcome="coarse_fit_failed", artifact=str(directory))
        frames[-1].update(opening_mm=opening.tolist(), residuals=diagnostics)
        camera_side = (head.world_from_camera[:3, 3] - opening[:3, 3])[:2]
        path_side = (opening[:3, :3] @ np.r_[offset[:2], 0.])[:2]
        side_ok = path_side @ camera_side <= .25 * np.linalg.norm(path_side) * np.linalg.norm(camera_side)
        fit_ok = all(diagnostics[key] <= VE.FIT_LIMITS[f"head_{key}"]
                     for key in ("plane_p90_mm", "outer_p90_px"))
        frames[-1].update(r2_side=bool(side_ok), fit_ok=bool(fit_ok))
        if not (side_ok and fit_ok):
            (directory / "vision.json").write_text(json.dumps(dict(frames=frames, calls=[])))
            return dict(seed=seed, program="vision_entry", outcome="coarse_rejected", artifact=str(directory))

    def fk(q):
        return robot.planner.motion_gen.kinematics.get_state(q)

    def fk_pose(q):
        state = fk(q[None])
        position = state.ee_position[0].detach().cpu().numpy()
        quat = state.ee_quaternion[0].detach().cpu().numpy()
        return Pose(position, quat / np.linalg.norm(quat))

    def jacobian(q):
        epsilon = .0001
        batch = torch.cat([q[None], q + epsilon * torch.eye(q.numel(), device=q.device, dtype=q.dtype)])
        state = fk(batch)
        p = state.ee_position.detach().cpu().numpy().astype(float)
        r = Rotation.from_quat(state.ee_quaternion.detach().cpu().numpy(), scalar_first=True)
        angular = (r[1:] * r[0].inv()).as_rotvec()
        return np.column_stack((p[1:] - p[0], angular)).T / epsilon, p[0], r[0].as_matrix()

    def nominal_tip():
        return VR.transform(task.vision_hand_world().to_transformation_matrix(),
                            hand_from_tip[:3, 3] / 1000.), None

    diag = None
    if args.fh_diag_log or args.fh_cocked_seat_follow or args.fh_slip_diag_log:
        from fh_diag_log import DiagnosticLog

        diag = DiagnosticLog(vision_tick_snapshot(
            task, is_replay=replay is not None, slip_markers=args.fh_slip_diag_log))

    slip = marker_tick = None
    if args.fh_slip_detect:
        from hdmi_gates.fh_slip import SlipDetector
        from fh_diag_log import slip_marker_sample

        marker_pads = [task._tactile_manager.tactiles[f"{side}_tactile"] for side in ("left", "right")]
        slip = SlipDetector()

        def marker_tick(tick, phase):
            sample = slip_marker_sample(marker_pads)
            event = slip.update(tick, phase, sample["slip_marker_uv_px"], sample["slip_marker_valid"])
            if event is not None:
                print(f"[vision_entry] in-hand rotation suspect (est {event['estimate_deg']:.3f}°) "
                      f"step={tick} phase={phase}", flush=True)

    coarse_pose = Pose(opening[:3, 3] / 1000., t3d.quaternions.mat2quat(opening[:3, :3]))
    tare_settle_s = VE.SOFT_FAST_TARE_SETTLE_S if args.fh_soft_contact_fast else .5
    backend = FLB.LabBackend(
        task=task, robot=robot, dt=task.physics_dt, top=coarse_pose.p[2], normal=coarse_pose.R[:, 2],
        cap_n=VE.CAP_N, commanded_ee_pose=fk_pose, jacobian=jacobian, tip=nominal_tip,
        force=None, from_command=False, seated=lambda: False, frame_pose=coarse_pose,
        settle_steps=0 if resume is not None else round(tare_settle_s / task.physics_dt), diagnostics=diag,
        truth_free=True, marker_tick=marker_tick,  # F4 audit: no task.hole_pose fallback
    )
    initial_bias = backend.bias_info()
    contact_feature = task.uipc_sim.world.features().find(ContactSystemFeature)
    widths = {"PT": 4, "EE": 4, "PE": 3, "PP": 2, "PH": 1}
    primitive_types = [(kind, widths[kind.split("+")[0]])
                       for kind in contact_feature.contact_primitive_types()]
    if not primitive_types:
        raise RuntimeError("no UIPC contact gradient exporters")
    gradients = Geometry()
    dt2 = float(task.uipc_sim.cfg.dt) ** 2
    plug_start, plug_count = _geo_range(task, task.prism.body.obj_id)
    gel_ranges = [_geo_range(task, sensor.gelpad.obj_id)
                  for sensor in task._tactile_manager.tactiles.values()]

    def external_plug_load():
        # F2b contact-gradient guard, restricted to forces on the plug. SIM-ONLY safety stop (2026-11-25 decision):
        # privileged contact, abort-only; real hardware uses a wrist F/T guard instead (see VisionEntryGuard).
        contact_forces = []
        for kind, width in primitive_types:
            contact_feature.contact_gradient(kind, gradients)
            instances = gradients.instances()
            if not instances.size():
                continue
            ids = np.asarray(view(instances.find("i"))).reshape(-1, width)
            plug = (ids >= plug_start) & (ids < plug_start + plug_count)
            grasp = plug.copy()
            for start, count in gel_ranges:
                grasp |= (ids >= start) & (ids < start + count)
            # A half-plane primitive exports only the vertex participating in contact.
            external = plug.any(axis=1) & (~grasp.all(axis=1) | (width == 1))
            if external.any():
                rows = -np.asarray(view(instances.find("grad"))).reshape(-1, width, 3)[external] / dt2
                contact_forces.extend((rows * plug[external, :, None]).sum(axis=1))
        if not contact_forces:
            return 0.
        forces = np.asarray(contact_forces)
        return float(np.maximum(np.linalg.norm(forces, axis=1).max(),
                                np.linalg.norm(forces.sum(axis=0))))

    _, top_local = slot_opening_points(task)
    rim_pose = task.slot.get_pose().add_bias([0., 0., top_local])
    socket_normal = rim_pose.R[:, 2]
    diag_reference = None

    def diagnostic_reference():
        # Mainline uses the signed slot normal directly for measured GC travel
        # and rotates it into the robot base for commanded EE travel.
        outward = socket_normal if socket_normal[2] >= 0 else -socket_normal
        return dict(travel_reference_tick=int(task.step_count),
                    travel_gripper_start_base_m=vision_gripper_center_base(robot, task.vision_hand_world()),
                    travel_start_q_rad=backend.q.detach().cpu().numpy().copy(),
                    travel_proprio_axis=outward.copy(),
                    travel_command_axis_base=robot.root_pose.R.T @ outward)

    def save_diagnostics(motion_start):
        def command_poses(targets):
            poses, ee_base = [], []
            for start in range(0, len(targets), 128):
                q = torch.as_tensor(targets[start:start + 128], device=backend.q.device, dtype=backend.q.dtype)
                state = fk(q)
                p = state.ee_position.detach().cpu().numpy()
                ee_base.append(p.astype(float))
                wxyz = state.ee_quaternion.detach().cpu().numpy()
                world_rot = backend.Rb @ Rotation.from_quat(wxyz, scalar_first=True).as_matrix()
                poses.append(np.column_stack((p @ backend.Rb.T + backend.pb,
                                              Rotation.from_matrix(world_rot).as_quat(scalar_first=True))))
            return np.concatenate(poses), np.concatenate(ee_base)

        diag.save(directory / "diagnostic.npz", command_poses, travel_reference=diag_reference, dt_s=backend.dt,
                  motion_start_tick=motion_start, socket_world_m_wxyz=np.r_[rim_pose.p, rim_pose.q],
                  plug_tip_points_m=VR.flat(geometry.tip) / 1000.,
                  d_hat_mm=float(task.uipc_sim.cfg.contact.d_hat) * 1000.)

    def inhand_pose():
        hand = task.vision_hand_world()
        plug = task.prism.get_pose()
        return (Rotation.from_matrix(hand.R.T @ plug.R).as_rotvec(degrees=True),
                hand_from_plug[:3, :3].T @ hand.R.T @ (plug.p - hand.p) * 1000.)

    if replay is not None:
        if diag is not None:
            diag_reference = diagnostic_reference()
        rotations = []
        minimum_clearance, peak_external = math.inf, 0.
        max_target_error_mm = max_orientation_error_deg = 0.

        def sample():
            nonlocal minimum_clearance, peak_external
            clearance = float(((task.prism.vertices - rim_pose.p) @ socket_normal).min() * 1000.)
            external = external_plug_load()
            minimum_clearance = min(minimum_clearance, clearance)
            peak_external = max(peak_external, external)
            MR.check_clearance(clearance, external)
            return inhand_pose()[0]

        def advance(world_pose, ticks, phase):
            nonlocal max_target_error_mm, max_orientation_error_deg
            target = backend.Rb.T @ (world_pose[:3] - backend.pb)
            attitude = backend.Rb.T @ t3d.quaternions.quat2mat(world_pose[3:])
            hold = np.array_equal(target, backend.p) and np.array_equal(attitude, backend.R)
            goal = backend.q if hold else backend._ik(backend.q, target, attitude)
            q_start = backend.q
            qdot = torch.zeros_like(goal)
            task.phase = phase
            for tick in range(1, ticks + 1):
                if not task.plan_success:
                    raise ValueError("simulation stopped during matched replay")
                task._q_cmd = q_start + (goal - q_start) * (tick / ticks)
                robot.set_arm(task._q_cmd, qdot, force=False)
                task._step(False)
                if diag is not None:
                    diag.capture(backend, task._q_cmd)
                rotations.append(sample())
            backend.q, backend.p, backend.R = goal, target, attitude
            if not hold:
                actual = fk_pose(goal)
                max_target_error_mm = max(max_target_error_mm, float(np.linalg.norm(actual.p - target) * 1000.))
                angle = np.rad2deg(Rotation.from_matrix(actual.R.T @ attitude).magnitude())
                max_orientation_error_deg = max(max_orientation_error_deg, float(angle))
                if max_target_error_mm > .2 or max_orientation_error_deg > .2:
                    raise ValueError(f"replay command IK error {max_target_error_mm:.3f} mm, "
                                     f"{max_orientation_error_deg:.3f} deg")

        motion_start = -1
        try:
            initial = np.asarray(replay["commands"][0]["hand_start_m_wxyz"], dtype=float)
            initial[:3] += socket_normal * MR.LIFT_MM / 1000.
            sample()
            # The setup lift is outside the matched timing window, but is also checked.
            advance(initial, math.ceil(2. / backend.dt), "fh_control_lift")
            advance(initial, math.ceil(.5 / backend.dt), "fh_control_settle")
            rotations[:] = rotations[-1:]
            motion_start = int(task.step_count)
            if diag is not None:
                diag_reference = diagnostic_reference()
            ticks = MR.replay_commands(replay, socket_normal, advance)
        except ValueError as error:
            return dict(seed=seed, program="vision_entry_replay", outcome="invalid", reason=str(error),
                        min_clearance_mm=minimum_clearance, peak_external_contact_n=peak_external)
        finally:
            if diag is not None:
                save_diagnostics(motion_start)
        np.savez_compressed(directory / "rotation.npz", inhand_deg=rotations)
        return dict(seed=seed, program="vision_entry_replay", outcome="clear", ticks=ticks,
                    min_clearance_mm=minimum_clearance, peak_external_contact_n=peak_external,
                    max_command_ik_error_mm=max_target_error_mm, max_command_ik_error_deg=max_orientation_error_deg,
                    lift_mm=MR.LIFT_MM, artifact=str(directory))

    def log_free_air(stats):
        stats["step"] = int(task.step_count)
        free_air.append(stats)
        print(f"[vision_entry] free_air {json.dumps(stats, separators=(',', ':'))} "
              "order=p50,p95,max", flush=True)

    backend.vision_guard = FLB.VisionEntryGuard(external_plug_load, log_free_air)
    if args.fh_fast_free_air:
        backend.capture_settle_enabled = True

    def hand_command():
        return np.r_[backend.pb + backend.Rb @ backend.p,
                     t3d.quaternions.mat2quat(backend.Rb @ backend.R)].tolist()

    original_step = backend.step
    original_rezero = backend.rezero_bias
    rotations, contact_mask = [], []
    peak_entry_n = peak_in_hole_n = peak_withdraw_n = 0.
    save_motion = args.fh_slide_record_motion
    descent_load = []
    descent_windows = []
    descent_start = None
    window_steps = round(1. / backend.dt)

    def log_descent_load():
        nonlocal descent_start
        if descent_load:
            stats = dict(start_step=descent_start, ticks=len(descent_load),
                         duration_s=len(descent_load) * backend.dt,
                         net_load_n=np.percentile(descent_load, [50, 95, 100]).tolist())
            descent_windows.append(dict(stats, samples_n=descent_load.copy()))
            print(f"[vision_entry] descent_load {json.dumps(stats, separators=(',', ':'))} "
                  "order=p50,p95,max", flush=True)
        descent_load.clear()
        descent_start = None

    def add_command(start, ee):
        ticks = int(task.step_count) - start
        if save_motion and ticks:
            commands.append(dict(step=start, steps=ticks, phase=backend.phase,
                                 hand_start_m_wxyz=ee, hand_end_m_wxyz=hand_command()))

    def record_rezero(*positional, **kwargs):
        start, ee = int(task.step_count), hand_command()
        try:
            return original_rezero(*positional, **kwargs)
        finally:
            add_command(start, ee)

    def record_motion(delta, turn):
        nonlocal peak_entry_n, peak_in_hole_n, peak_withdraw_n
        start, ee = int(task.step_count), hand_command()
        try:
            sensed, flag = original_step(delta, turn)
        finally:
            add_command(start, ee)
        loads = [float(np.linalg.norm(force)) for force, _ in sensed]
        if backend.phase in ("fh_vertical_entry", "fh_insert", "fh_reseat"):
            if backend.cap_n == VE.IN_HOLE_CAP_N or (args.fh_agent in ("l1", "escalate_l1") and skill.in_hole):
                peak_in_hole_n = max(peak_in_hole_n, *loads)
            else:
                peak_entry_n = max(peak_entry_n, *loads)
        elif backend.phase == "fh_unload":
            peak_in_hole_n = max(peak_in_hole_n, *loads)
        elif backend.phase in ("fh_withdraw", "fh_withdraw_hold"):
            peak_withdraw_n = max(peak_withdraw_n, *loads)
        if save_motion and loads and backend.phase in ("fh_vertical_entry", "fh_insert", "fh_reseat", "fh_unload", "fh_withdraw"):
            contact_mask[-len(loads):] = [load >= .15 for load in loads]
        if descent_start is not None:
            if backend.phase in ("fh_vertical_entry", "fh_insert", "fh_reseat"):
                descent_load.extend(float(np.linalg.norm(force))
                                    for force, _ in sensed[:window_steps - len(descent_load)])
                if len(descent_load) == window_steps:
                    log_descent_load()
            else:
                log_descent_load()
        if flag in ("cap", "free_air_cap"):
            print(f"[vision_entry] {flag} phase={backend.phase} step={task.step_count} "
                  f"tared_force_n={np.linalg.norm(sensed[-1][0]):.3f}", flush=True)
        return sensed, flag

    backend.step = record_motion
    backend.rezero_bias = record_rezero
    latest = None
    latest_key = None
    # This registration state starts after task.reset's fixture setup and grasp.
    # Any new fixture pick starts a new run_vision_entry invocation.
    key_track = VR.OpeningKeyTrack() if args.fh_vision_key_track else None

    def capture(label, skill, attempt=None):
        nonlocal latest, latest_key
        if key_track is not None:
            key_track.begin_attempt(attempt)
        if args.fh_fast_free_air:
            start = backend.sim_time()
            outcome = skill.settle_capture()
            skill.report("capture_settle", outcome, start, frame=label)
            if outcome == "cap":
                raise MotionCap
            if outcome == "timeout":
                raise CaptureSettleTimeout
        else:
            for _ in range(4):
                if skill.step("observe_hold"):
                    raise MotionCap
        wrist, head = images(label, ("wrist", "head"))
        diagnostics = {}
        post_turn = key_track is not None and getattr(skill, "post_turn_capture", False)
        accepted_opening = key_track.accepted if post_turn else None
        try:
            if accepted_opening is None:
                latest = VR.estimate(wrist, head, geometry, initial, diagnostics=diagnostics,
                                     concave_mask=args.fh_vision_concave_mask)
            else:
                latest = VR.estimate(wrist, head, geometry, initial, diagnostics=diagnostics,
                                     accepted_opening=accepted_opening, concave_mask=args.fh_vision_concave_mask)
            obs = VE.Observation.from_estimate(latest, diagnostics)
        except (ValueError, np.linalg.LinAlgError) as error:
            frames[-1]["error"] = str(error)
            if post_turn:
                frames[-1]["residuals"] = {k: v if np.isfinite(v) else None for k, v in diagnostics.items()}
            print(f"[vision_entry] wrist label={label} step={task.step_count} fit=failed", flush=True)
            return None
        finally:
            if post_turn:
                frames[-1].update(
                    opening_orientation_tracked=diagnostics.get("opening_orientation_tracked", False),
                    opening_continuity_mm=diagnostics.get("opening_continuity_mm"),
                    opening_continuity_deg=diagnostics.get("opening_continuity_deg"),
                    opening_cache_source=accepted_opening.source if accepted_opening is not None else None)
        latest_key = diagnostics, label
        frames[-1].update(relative=obs.relative.tolist(), opening_mm=latest.opening.tolist(),
                          plug_tip_mm=latest.plug_tip.tolist(), head_opening_mm=latest.head_opening.tolist(),
                          head_delta_mm=obs.opening_delta_mm,
                          residuals={k: v if np.isfinite(v) else None for k, v in diagnostics.items()},
                          rejection=obs.rejection())
        print(f"[vision_entry] wrist label={label} step={task.step_count} "
              f"fit={frames[-1]['rejection'] or 'ok'}", flush=True)
        return obs

    def install():
        # Re-register the commanded tip pivot from the RGB-D estimate and live
        # hand encoders. Keep the accumulated world hand command continuous.
        hand = task.vision_hand_world()
        backend.tip_in_ee = hand.R.T @ (latest.plug_tip[:3, 3] / 1000. - hand.p)
        backend.plug_axis_in_ee = hand.R.T @ latest.plug_tip[:3, 2]
        new_h = latest.opening[:3, :3]
        backend.bias = tuple(new_h.T @ backend.H @ vector for vector in backend.bias)
        backend.H = new_h
        backend.frame_pose = Pose(latest.opening[:3, 3] / 1000., t3d.quaternions.mat2quat(new_h))
        skill.filter.y = None
        skill.force = VE.ZERO.copy()
        if key_track is not None:
            key_track.accept(latest, *latest_key)

    def to_observation(skill, *, initial_transfer=False):
        # Rise first, then cross at 36 mm, then descend at fixed XY. Heights
        # are command/CAD estimates relative to the head-derived rim.
        point = backend._tip_world() * 1000.
        axes = opening[:3, :3]
        start = axes.T @ (point - opening[:3, 3])
        perturbation = Rotation.from_rotvec(setup_turn, degrees=True).as_matrix()
        nominal_rotation = axes @ perturbation @ hand_from_plug[:3, :3].T
        current_rotation = backend.Rb @ backend.R
        turn = Rotation.from_matrix(backend.H.T @ nominal_rotation @ current_rotation.T
                                    @ backend.H).as_rotvec(degrees=True)
        z = max(start[2], 36.) if initial_transfer else max(start[2], offset[2])
        h_from_coarse = backend.H.T @ axes
        transfer_speed = VE.FAST_TRANSFER_MM_S if args.fh_fast_free_air else 20.
        lower_speed = VE.FAST_LOWER_MM_S if args.fh_fast_free_air else 5.
        return (skill.move("observation_rise", h_from_coarse @ [0., 0., z - start[2]])
                and skill.move("observation_transfer", h_from_coarse @
                               np.r_[offset[:2] + setup_delta[:2] - start[:2], 0.], turn, speed=transfer_speed)
                and skill.move("observation_lower", h_from_coarse @ [0., 0., offset[2] - z], speed=lower_speed))

    def read_grasp_normal():
        # Translational registration and the independent head view qualify the
        # geometric grasp model. The wrist plug's fitted normal is unused.
        axis = hand_from_plug[:3, 2]
        if (not np.isfinite(hand_from_tip).all() or not np.isfinite(backend.tip_in_ee).all()
                or np.linalg.norm(backend.tip_in_ee * 1000. - hand_from_tip[:3, 3]) > 1.):
            return None
        wrist_normal = latest.opening[:3, 2]
        head_normal = latest.head_opening[:3, 2]
        if (not np.isfinite(wrist_normal).all() or not np.isfinite(head_normal).all()
                or wrist_normal @ head_normal < math.cos(math.radians(.25))):
            return None
        return backend.H.T @ backend.Rb @ backend._measured_ee().R @ axis

    def slip_alignment_estimate():
        if slip.estimate is None:
            return None
        hand_to_opening = backend.H.T @ backend.Rb @ backend._measured_ee().R
        return -(hand_to_opening @ slip.estimate)

    def nominal_shallowest_corner():
        # Carry CAD offsets from the registered tip centroid through measured FK.
        # Without calibration this projection has no registration/compliance allowance.
        tip = backend.realized_tip_est_mm()
        rotation = backend.H.T @ backend.Rb @ backend._measured_ee().R @ hand_from_plug[:3, :3]
        offsets = VR.flat(geometry.tip) - geometry.tip_offset
        height = tip[2] + (offsets @ rotation[2]).max()
        return float(-height) if np.isfinite(height) else None

    def prepare(skill, obs, attempt):
        install()
        if not args.fh_vision_verify_closer:
            return obs
        delta = np.asarray(VE.CLOSER_MM) - obs.relative[[0, 1, 3]]
        if not skill.move("verification_approach", delta, speed=5.):
            raise MotionCap
        expected = obs.relative.copy()
        expected[[0, 1, 3]] += delta
        close = skill.observe(lambda _: capture(f"a{attempt}_close", skill, attempt),
                              reference=replace(obs, relative=expected))
        if close is not None:
            install()
        return close

    backend.return_to_observation = to_observation

    def log_call(report):
        nonlocal descent_start
        record = report.as_dict(False)
        calls.append(record)
        if slip is not None and slip.event is not None and report.name == "seat_check":
            record["params"].update(inhand_rotation_est_deg=slip.peak_deg,
                                    inhand_rotation_suspect=f"in-hand rotation suspect (est {slip.peak_deg:.3f}°)")
        if report.name == "slip_correction":
            record["params"]["decision_tick"] = int(task.step_count)
        if (args.fh_cocked_seat_follow or args.fh_seat_depth_calibration_diagnostic_only) and (
                report.name == "cocked_seat_guard"
                or report.name == "seat_check" and report.termination in ("seated", "rejected_shallow", "unconfirmed")):
            record["params"].update(decision_tick=int(task.step_count),
                                    realized_tip_depth_mm=float(-backend.realized_tip_est_mm()[2]),
                                    raw_axial_n=float(skill.raw_force[2]))
        if args.fh_cocked_seat_follow and report.name == "cocked_seat_attempt":
            turns = record["params"]
            turns.update(measured_hand_turn_deg=None, measured_hand_turn_toward_command_deg=None,
                         plug_in_hand_change_deg=None)
            ticks = round(report.duration_s / backend.dt)
            if len(diag.rows) > ticks:
                first, last = diag.rows[-ticks - 1], diag.rows[-1]
                if last["tick"] - first["tick"] == ticks:
                    h0, h1 = Rotation.from_quat([row["hand_world_m_wxyz"][3:] for row in (first, last)],
                                               scalar_first=True)
                    p0, p1 = Rotation.from_quat([row["plug_in_hand_m_wxyz"][3:] for row in (first, last)],
                                               scalar_first=True)
                    measured = backend.H.T @ (h1 * h0.inv()).as_rotvec(degrees=True)
                    commanded = np.asarray(report.params["commanded_turn_opening_deg"])
                    norm = np.linalg.norm(commanded)
                    turns.update(measured_hand_turn_deg=float(np.linalg.norm(measured)),
                                 measured_hand_turn_toward_command_deg=float(measured @ commanded / norm)
                                 if norm else 0.,
                                 plug_in_hand_change_deg=float(np.linalg.norm((p1 * p0.inv()).as_rotvec(degrees=True))))
        if report.name == "observe":
            backend.vision_guard.finish(backend.phase)
            print(f"[vision_entry] observation {report.termination} step={task.step_count} "
                  f"frames={report.params['frames']}", flush=True)
        if report.name == "free_air_retry":
            print(f"[vision_entry] free_air_retry {report.params}", flush=True)
        if report.name == "pre_descent_tare":
            backend.vision_guard.finish(backend.phase)
            descent_start = int(task.step_count)
            hand = task.vision_hand_world()
            measured_tip = hand.p + hand.R @ backend.tip_in_ee
            height = backend.H[:, 2] @ (measured_tip - backend.frame_pose.p) * 1000.
            print(f"[vision_entry] pre_descent_tare step={descent_start} {report.params} "
                  f"measured_height_mm={height:.3f}", flush=True)
        if report.termination == "entry" or report.name in ("descent", "seat_check"):
            print(f"[vision_entry] {report.name} {report.termination} step={task.step_count} "
                  f"{report.params}", flush=True)

    seat = None

    def on_seat():
        nonlocal seat
        seat = truth_verdict()

    skill = VE.VisionEntrySkill(backend, lambda attempt, index: capture(f"a{attempt}_f{index}", skill, attempt),
                                prepare=prepare, log=log_call, on_seat=on_seat)

    def truth_record():
        rotation, position = inhand_pose()
        return dict(truth_inhand_rotvec_deg=rotation.tolist(), truth_inhand_offset_mm=position.tolist())

    def sample_rotation():
        rotations.append(inhand_pose()[0])
        contact_mask.append(False)

    def truth_verdict():
        import cv2

        vertices = (task.slot.vertices - rim_pose.p) @ rim_pose.R
        inner_z = vertices[(np.abs(vertices[:, 0]) < .003) & (np.abs(vertices[:, 1]) < .006), 2]
        hole_depth_mm = -1000. * inner_z[inner_z > inner_z.min() + .001].min()
        d_hat_mm = 1000. * float(task.uipc_sim.cfg.contact.d_hat)
        bottom = VR.transform(task.prism.get_pose().to_transformation_matrix(), VR.flat(geometry.tip) / 1000.)
        local = (bottom - rim_pose.p) @ rim_pose.R * 1000.
        depths = -local[:, 2]
        outline = np.asarray(geometry.hole, dtype=np.float32)
        inside = all(cv2.pointPolygonTest(outline, (float(x), float(y)), False) >= 0 for x, y in local[:, :2])
        min_depth = float(depths.min())
        return bool(inside and SV.seated_min_tip(min_depth, hole_depth_mm, d_hat_mm)
                    and depths.max() <= 10.1), min_depth

    class CheckpointStop(Exception):
        pass

    episode_lists = dict(frames=frames, calls=calls, commands=commands, free_air=free_air,
                         descent_windows=descent_windows, rotations=rotations, contact_mask=contact_mask)

    def save_checkpoint(attempt):
        if args.fh_save_state_at != "pre_descent" or attempt != 0:
            return
        python = dict({name: list(values) for name, values in episode_lists.items()},
                      opening=opening, latest=latest, initial_bias=initial_bias, baseline=baseline,
                      motion_start=motion_start, descent_start=descent_start, peak_entry_n=peak_entry_n,
                      peak_in_hole_n=peak_in_hole_n, peak_withdraw_n=peak_withdraw_n,
                      skill=dict(calls=list(skill.calls), stage=skill.stage, peak_sensed_n=skill.peak_sensed_n,
                                 contact_cap_n=skill.contact_cap_n, in_hole=skill.in_hole),
                      diag_rows=None if diag is None else list(diag.rows),
                      diag_reference=diag_reference,
                      recorder_rows=None if save_motion else list(rec.rows))
        state = dict(sim=capture_sim_state(task), backend=backend.export_state(), python=python)
        manifest = FC.save(directory / "checkpoint_pre_descent", workspace=Path(task.uipc_sim.cfg.workspace),
                           frame=int(task.uipc_sim.world.frame()), dump=task.uipc_sim.world.dump, state=state,
                           meta=dict(seed=seed, setup=setup, identity=FC.identity(args), attempt=attempt,
                                     step=int(task.step_count), program="vision_entry",
                                     code=FC.code_hashes((__file__, VE.__file__, FLB.__file__))))
        print(f"[vision_entry] checkpoint pre_descent step={task.step_count} frame={manifest['frame']} "
              f"path={directory / 'checkpoint_pre_descent'}", flush=True)
        if args.fh_stop_after_save:
            raise CheckpointStop

    skill.checkpoint = save_checkpoint
    task.phase = "vision_entry_start"
    if resume is not None:
        restore_sim_state(task, resume["sim"],
                          FC.stage(args.fh_resume_state, Path(task.uipc_sim.cfg.workspace)))
        backend.restore_state(resume["backend"], lambda p, q: Pose(p, q))
        task.phase = backend.phase
        saved = resume["python"]
        for name, values in episode_lists.items():
            values[:] = saved[name]
        latest, initial_bias = saved["latest"], saved["initial_bias"]
        descent_start = saved["descent_start"]
        peak_entry_n, peak_in_hole_n, peak_withdraw_n = (saved["peak_entry_n"], saved["peak_in_hole_n"],
                                                         saved["peak_withdraw_n"])
        skill.calls[:] = saved["skill"]["calls"]
        skill.stage, skill.peak_sensed_n = saved["skill"]["stage"], saved["skill"]["peak_sensed_n"]
        skill.contact_cap_n, skill.in_hole = saved["skill"]["contact_cap_n"], saved["skill"]["in_hole"]
        if diag is not None:
            diag_reference = saved.get("diag_reference")
            if diag_reference is not None:
                diag.restore_rows(saved["diag_rows"] or [], slip_markers=args.fh_slip_diag_log)
            else:
                diag.rows.clear()
                print("[vision_entry] diagnostic travel referenced at resume: checkpoint lacks readout inputs",
                      flush=True)
        print(f"[vision_entry] resumed pre_descent step={task.step_count} "
              f"frame={task.uipc_sim.world.frame()} from={args.fh_resume_state}", flush=True)
    motion_start = int(task.step_count) if resume is None else resume["python"]["motion_start"]
    if diag is not None and diag_reference is None:
        diag_reference = diagnostic_reference()
    baseline = truth_record() if resume is None else resume["python"]["baseline"]
    if save_motion:
        task._fh_observe_step = sample_rotation
        if resume is None:
            sample_rotation()
    else:
        task._skill_truth = truth_record
        rec.start()
        if resume is None:
            rec.rows.append(rec.snapshot())
        else:
            rec.rows[:] = resume["python"]["recorder_rows"] or []
    residual = {}
    try:
        try:
            if args.fh_agent in ("l0", "l1"):
                from hdmi_gates.fh_l0_sequence import L0Sequence
                from hdmi_gates.fh_l1_sequence import L1Sequence

                sequence_type = L1Sequence if args.fh_agent == "l1" else L0Sequence
                l1_options = dict(align_tilt=True, install=install) if args.fh_l1_align_tilt else {}
                if args.fh_l1_relax_turn:
                    l1_options["relax_turn"] = True
                if args.fh_align_normal:
                    l1_options.update(align_normal=read_grasp_normal, install=install)
                if args.fh_slip_correct:
                    l1_options.update(slip_alignment_estimate=slip_alignment_estimate)
                if args.fh_cocked_seat_guard:
                    l1_options.update(cocked_seat_guard=True, seat_depth_calibration=args.fh_seat_depth_calibration,
                                      seat_corner_estimate=nominal_shallowest_corner,
                                      cocked_seat_follow=args.fh_cocked_seat_follow,
                                      seat_depth_diagnostic_only=args.fh_seat_depth_calibration_diagnostic_only)
                sequence = sequence_type(backend, lambda attempt, index: capture(f"a{attempt}_f{index}", skill, attempt),
                                         prepare=prepare, log=log_call, on_seat=on_seat, **l1_options)
                skill = sequence.controller
                if args.fh_soft_contact:
                    skill.soft_contact = True
                if args.fh_soft_contact_fast:
                    skill.soft_contact_fast = True
                outcome = sequence.run() if to_observation(skill, initial_transfer=True) else "cap"
            elif bridge is not None:
                from hdmi_gates.fh_agent_runner import EpisodeStop, run_episode

                def start_motion(controller):
                    nonlocal skill
                    skill = controller
                    return to_observation(skill, initial_transfer=True)

                def guarded_io(callback, *values):
                    try:
                        return callback(*values)
                    except MotionCap as error:
                        raise EpisodeStop("cap") from error
                    except CaptureSettleTimeout as error:
                        raise EpisodeStop("capture_settle_timeout") from error

                bridge.bind_clock(backend.sim_time)
                episode = run_episode(
                    backend, lambda c, a, i: guarded_io(capture, f"a{a}_f{i}", c, a), bridge,
                    bridge.directory / "calls.jsonl", start_motion=start_motion,
                    prepare=lambda *values: guarded_io(prepare, *values), log=log_call, on_seat=on_seat,
                    align_tilt=args.fh_l1_align_tilt, install=install,
                    relax_turn=args.fh_l1_relax_turn, **bridge.episode_options())
                outcome = episode.termination
            elif resume is not None:
                outcome = skill.run(resume_attempt=0)
            else:
                outcome = skill.run() if to_observation(skill, initial_transfer=True) else "cap"
        except MotionCap:
            outcome = "cap"
        except CaptureSettleTimeout:
            outcome = "capture_settle_timeout"
        except CheckpointStop:
            outcome = "checkpoint_saved"
        except FLB.VisionSafetyStop as error:
            print(f"[vision_entry] simulator_stop phase={task.phase} step={task.step_count} "
                  f"{error}", flush=True)
            outcome = "external_contact"
        verdict, depth_mm = seat if seat is not None else truth_verdict()
        if outcome == "seated":
            final = truth_record()
            final.update(step=task.step_count, truth_force_N=external_plug_load(),
                         truth_min_tip_depth_mm=float(-((task.prism.vertices - rim_pose.p)
                                                       @ socket_normal).min() * 1000.))
            hold_s = next(report.params["hold_s"] for report in reversed(skill.calls)
                          if report.name == "withdraw" and report.termination == "clear")
            residual = SV.withdraw_residual_metrics(baseline, final, hold_s)
    finally:
        log_descent_load()
        backend.vision_guard.finish(backend.phase)
        if save_motion:
            del task._fh_observe_step
            np.savez_compressed(directory / "rotation.npz", inhand_deg=rotations, contact=contact_mask)
            (directory / "motion.json").write_text(json.dumps(dict(
                dt_s=backend.dt, seed=seed, setup=setup, coarse_opening_mm=opening.tolist(),
                initial_bias=initial_bias, free_air=free_air, descent_windows=descent_windows,
                commands=commands), separators=(",", ":")))
        else:
            trace = rec.stop()
            del task._skill_truth
            np.save(directory / "recorder.npy", np.asarray(trace, dtype=object), allow_pickle=True)
        vision = dict(frames=frames, calls=calls)
        if slip is not None:
            vision.update(slip_event=slip.event, slip_peak_deg=slip.peak_deg)
        (directory / "vision.json").write_text(json.dumps(vision))
        if diag is not None:
            save_diagnostics(motion_start)
    raw_peak = None
    if any(contact_mask):
        _, raw_peak = MR.rotation_residuals(rotations, np.zeros_like(rotations), contact_mask)
    if args.fh_l1_align_tilt:
        residual["align_tilt"] = [dict(outcome=report.termination, **report.params)
                                  for report in skill.calls if report.name == "align_tilt"]
    return dict(seed=seed, program="vision_entry", outcome=outcome, truth_seated=verdict,
                truth_depth_mm=depth_mm, artifact=str(directory), setup=setup,
                peak_entry_n=peak_entry_n, peak_in_hole_n=peak_in_hole_n, peak_withdraw_n=peak_withdraw_n,
                loaded_peak_inhand_deg=raw_peak, **residual)


def run_agent_vision_entry(task, rec, seed, directory):
    from hdmi_gates.fh_agent_bridge import AgentBridge

    bridge = AgentBridge(directory, mode=args.fh_agent, timeout_s=args.fh_agent_timeout_s)
    outcome = "backend_error"
    try:
        result = run_vision_entry(task, rec, seed, bridge=bridge)
        outcome = result["outcome"]
        return result
    finally:
        bridge.finish(outcome)


def main():
    args.out.mkdir(parents=True, exist_ok=True)
    task = build_task()
    rec = Recorder(task)
    results = []
    t0 = time.time()
    rots = args.grasp_rot_deg if args.grasp_rot_deg else [None]
    try:
        if args.fh_program == "vision_entry":
            if args.fh_agent != "off":
                sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
            if args.fh_agent in ("full", "escalate", "escalate_l1"):
                agent_root = (CALLER_CWD / args.fh_agent_dir).resolve()
                results = [run_agent_vision_entry(
                    task, rec, seed, agent_root if len(args.seeds) == 1 else agent_root / f"vision_entry_s{seed}")
                    for seed in args.seeds]
            else:
                results = [run_vision_entry(task, rec, seed) for seed in args.seeds]
            (args.out / "results.json").write_text(json.dumps(results, indent=2))
            return
        if args.skill_init_only:
            task.lab = {'grasp_rot_deg': 0.}
            task.reset(seed=args.seeds[0])
            for _ in range(24):
                task._step(False)
            (args.out / 'init_complete.json').write_text(json.dumps(dict(steps=task.step_count,
                wall_s=time.time()-t0, d_hat_mm=task.uipc_sim.cfg.contact.d_hat*1000)))
            print('[S2_INIT_COMPLETE]', flush=True)
            return
        if args.exp == "probe":
            task.lab = {"grasp_rot_deg": 0.0}
            task.reset(seed=args.seeds[0])
            sv, pv = task.slot.vertices, task.prism.vertices
            sp, pp = task.slot.get_pose(), task.prism.get_pose()
            info = {
                "robot_root": task._robot_manager.robot.data.root_link_pose_w[0].cpu().tolist(),
                "slot_pose": sp.tolist(), "prism_pose": pp.tolist(),
                "slot_local_bbox": [((sv - sp.p) @ t3d.quaternions.quat2mat(sp.q)).min(0).tolist(),
                                    ((sv - sp.p) @ t3d.quaternions.quat2mat(sp.q)).max(0).tolist()],
                "prism_local_bbox": [((pv - pp.p) @ t3d.quaternions.quat2mat(pp.q)).min(0).tolist(),
                                     ((pv - pp.p) @ t3d.quaternions.quat2mat(pp.q)).max(0).tolist()],
                "inhand": task._robot_manager.get_inhand_pose(task.prism).tolist(),
                "gc": task._robot_manager.get_gripper_center_pose().tolist(),
                "ee": task._robot_manager.get_ee_pose().tolist(),
                "dt": float(task.uipc_sim.cfg.dt),
            }
            np.save(args.out / "slot_vertices_local.npy", (sv - sp.p) @ t3d.quaternions.quat2mat(sp.q))
            np.save(args.out / "prism_vertices_local.npy", (pv - pp.p) @ t3d.quaternions.quat2mat(pp.q))
            json.dump(info, open(args.out / "probe.json", "w"), indent=1)
            print(json.dumps(info, indent=1))
            return
        if args.exp == "blind" and not args.no_inhand_cal:
            cal = calibrate_inhand(task, args.seeds[0])
            json.dump(cal, open(args.out / "inhand_calibration.json", "w"), indent=1)
            print("[lab] inhand calibration: " + json.dumps(cal), flush=True)
        for depth in (args.grasp_depth_mm if args.exp in ("grasp", "g2b") else [None]):
            if depth is not None:
                task.cfg.adaptive_grasp_depth_threshold = depth
            for rot in rots:
                for dx in args.grasp_dx_mm:
                    for noise in (args.noise_mm if args.exp == "blind" else [None]):
                        for seed in args.seeds:
                            tag = (f"rot{rot}_dx{dx}_n{noise}_s{seed}" + (f"_d{depth}" if depth is not None else "")
                                   + (f"_q{args.g2c_squeeze_n:g}" if args.exp == "g2b" and args.g2c_squeeze_n is not None else "")
                                   + (f"_a{args.g2c_align_tol_deg:g}" if args.g2c_align_tol_deg is not None else "")
                                   + (f"_g3_{args.g3_policy}" if args.g3 else ""))
                            try:
                                if args.exp == "weight":
                                    r = run_weight(task, rec, seed)
                                elif args.exp == "ideal":
                                    r = run_ideal(task, rec, seed, rot, dx)
                                elif args.exp == "blind":
                                    r = run_blind(task, rec, seed, rot, dx, noise)
                                elif args.exp == "g2b":
                                    samples, status = run_g2b(task, rec, seed, rot, dx)
                                    if args.g3:
                                        samples = G3.fill_missing(samples, args.g3_episodes, args.g3_policy, seed, status)
                                    np.save(args.out / f"{'g3' if args.g3 else 'g2b'}_{tag}.npy", np.array(samples, dtype=object), allow_pickle=True)
                                    r = {"n_samples": len(samples), "status": status}
                                    if args.skill:
                                        r["episodes"] = [{k: e[k] for k in ("oracle", "outcome", "verdict")} for e in samples]
                                    if args.g3:
                                        r.update({"policy": args.g3_policy, "successes": sum(e["success"] for e in samples),
                                                  "planned_episodes": args.g3_episodes})
                                elif args.exp == "grasp":
                                    sample, r, tr = run_grasp(task, rec, seed, rot, dx)
                                    np.save(args.out / f"grasp_{tag}.npy", np.array([sample], dtype=object), allow_pickle=True)
                                    r["trace"] = tr
                                else:
                                    samples, status = run_press(task, rec, seed, rot, dx)
                                    np.save(args.out / f"press_{tag}.npy", np.array(samples, dtype=object), allow_pickle=True)
                                    r = {"n_samples": len(samples), "status": status}
                            except Exception:
                                if args.exp == "g2b" and args.g3:
                                    partial = G3.fill_missing(getattr(task, "_g2b_partial", []), args.g3_episodes,
                                                              args.g3_policy, seed, "runtime_error")
                                    np.save(args.out / f"g3_{tag}.npy", np.array(partial, dtype=object), allow_pickle=True)
                                elif args.exp == "g2b" and getattr(task, "_g2b_partial", None):
                                    np.save(args.out / f"g2b_{tag}.npy", np.array(task._g2b_partial, dtype=object), allow_pickle=True)
                                rec.active = False
                                traceback.print_exc()
                                r = {"error": traceback.format_exc()}
                            if args.skill:
                                r.update({"oracle": args.skill_oracle, "squeeze_target_N": args.g2c_squeeze_n,
                                          "skill_start": getattr(task, "_skill_start", None)})
                            r.update({"seed": seed, "grasp_rot": rot, "grasp_dx_mm": dx, "noise_mm": noise, "grasp_depth_mm": depth})
                            trace = r.pop("trace", None)
                            if trace is not None:
                                json.dump(trace, open(args.out / f"trace_{tag}.json", "w"))
                            results.append(r)
                            if args.video_every > 0:
                                rec.save_video(args.out / f"video_{tag}.npy")
                            print(f"\n[lab] {args.exp} {tag}: " + json.dumps({k: v for k, v in r.items() if k not in ("meta",)}, default=str)[:600], flush=True)
                            json.dump(results, open(args.out / "results.json", "w"), indent=1, default=str)
        print(f"[lab] done {len(results)} episodes in {time.time() - t0:.0f}s", flush=True)
    finally:
        task.close()
        simulation_app.close()


if __name__ == "__main__":
    main()
