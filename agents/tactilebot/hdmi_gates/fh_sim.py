"""Neutral process entry point for an owned ForceHarness simulation."""
from pathlib import Path
from runpy import run_path
import sys


if __name__ == "__main__":
    scripts = Path(__file__).resolve().parent
    sys.path.insert(0, str(scripts))
    run_path(str(scripts / "hdmi_lab.py"), run_name="__main__")
