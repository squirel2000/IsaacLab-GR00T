"""Check the machine before a run: package versions, GPU memory, telemetry. Exit code 0 only when all pass."""
import argparse
import os
import subprocess
from importlib.metadata import PackageNotFoundError, version

PINS = {"newton": "1.9.0", "warp-lang": "1.20.1", "mujoco-warp": "4.1.0", "ovrtx": "0.7.0"}
TELEMETRY = "NVIDIA_OMNIVERSE_PRODUCT_TELEMETRY_DISABLED"


def gpu() -> tuple[int, str]:
    """Free memory in MiB and driver version of the first GPU."""
    q = ["nvidia-smi", "--query-gpu=memory.free,driver_version", "--format=csv,noheader,nounits"]
    free, driver = subprocess.run(q, capture_output=True, text=True, check=True).stdout.splitlines()[0].split(", ")
    return int(free), driver


def problems(min_free_mib: int, installed=version, gpu=gpu, env=os.environ) -> list[str]:
    found = []
    for name, want in PINS.items():
        try:
            got = installed(name)
        except PackageNotFoundError:
            got = "not installed"
        if not (got + ".").startswith((want + ".", want + "+")):
            found.append(f"{name}: {got}, need {want}")
    free, _ = gpu()
    if free < min_free_mib:
        found.append(f"GPU memory: {free} MiB free, need {min_free_mib}")
    if env.get(TELEMETRY) != "1":
        found.append(f"set {TELEMETRY}=1")
    return found


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--min_free_mib", type=int, default=2000)
    found = problems(p.parse_args().min_free_mib)
    free, driver = gpu()
    print(f"driver {driver}, {free} MiB free")
    print("\n".join(f"PROBLEM {f}" for f in found) or "OK")
    return 1 if found else 0


if __name__ == "__main__":
    raise SystemExit(main())
