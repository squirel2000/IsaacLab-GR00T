from pathlib import Path

PKG = Path(__file__).resolve().parent
REPO_ROOT = PKG.parents[2]
B2D_BENCH = REPO_ROOT / "engines/sim/b2d/Bench2Dex"
ISAACLAB_SRC = REPO_ROOT / "engines/sim/b2d/IsaacLab/source"
ASSETS = PKG / "assets"
VAR = PKG / "var"
CONFIG = PKG / "configs/taxel.yaml"
