from pathlib import Path

PKG = Path(__file__).resolve().parent
REPO_ROOT = PKG.parents[2]
B2D_ROOT = REPO_ROOT / "engines/sim/b2d/Bench2Dex"
O6_URDF_DIR = REPO_ROOT / "engines/sim/IsaacLab/local_models/linkerhand_o6_urdf"
ASSETS_DIR = PKG / "assets"
CONFIG = PKG / "configs/o6_sensors.yaml"
