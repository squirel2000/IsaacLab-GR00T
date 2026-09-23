"""Self-registering OpenDM dataset entry.

This file does NOT sit inside opendm/dataset/ (unlike opendm/dataset/libero.py,
which is auto-imported just by living there), so opendm/dataset/register.py's
own directory scan will never find it. The only other place register.py looks
is the single extra directory named by the OPENDM_DATA_PATH environment
variable, imported the same way (module-scope register_dataset() call, run
once). run_eval.py's server_workdir_activate() exports OPENDM_DATA_PATH as
this file's directory before launching the dm05 server, which is what makes
this registration actually run. Without that export "openarm_o6_pourwater" is
never registered.

All 26 dims are tagged JOINT: RobotStateDesc offers only JOINT / EEF / GRIPPER,
and a 6-DoF LinkerHand is none of those. GRIPPER would be wrong — it means a
single 1-D open/close, and in relative action mode GRIPPER dims are kept
absolute while JOINT dims are not."""
from opendm.constants.robot import RobotStateDesc
from opendm.dataset.register import register_dataset

OPENARM_O6_STATE_DESC = [RobotStateDesc.JOINT] * 26      # left_arm 7, right_arm 7, left_hand 6, right_hand 6

register_dataset(
    {
        "openarm_o6_pourwater": {
            # Paths are relative to the OpenDM repo root. Training overrides them with
            # --data-config.jsonl-dir / --data-config.image-dir, because the data lives
            # outside the repo on both machines (locally under datasets/, on Pegasus under
            # /data/VLA/tingying/datasets/pourwater). These defaults exist so the entry is
            # self-describing, not because anything is expected at them.
            "jsonl_dir": "./data/openarm_o6_pourwater/jsonl/",
            "image_dir": "./data/openarm_o6_pourwater/",
            "image_keys": ["images_1", "images_2", "images_3"],
            "image_prompts": ["Head", "Left wrist", "Right wrist"],
            "state_desc": OPENARM_O6_STATE_DESC,
        },
    }
)
