import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))                                        # `dexsuite_taxel` importable
sys.path.insert(0, str(HERE.parents[2] / "engines/sim/b2d/Bench2Dex"))      # official collector.* (read-only)
