import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))          # makes `o6_tacmap` importable
sys.path.insert(0, str(HERE.parents[2] / "engines/sim/b2d/Bench2Dex"))   # official collector/, policy/, tools/
