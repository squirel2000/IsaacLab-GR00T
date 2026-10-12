"""LeRobot v2 -> OpenDM JSONL, referencing the existing MP4s rather than
decoding them. Extracting frames would multiply the 6.7 GB dataset by roughly
the codec's inter-frame ratio for no gain: OpenDM accepts
{"type": "video", "url": ..., "frame_idx": N} per image field.

pyarrow rather than pandas on purpose -- the system Python has pyarrow but not
pandas, and parquet is pyarrow's native format.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import pyarrow.parquet as pq

# LeRobot video key -> OpenDM images_N, in the order of the service's image prompts
# ("Head", "Left wrist", "Right wrist"). The order is load-bearing: OpenDM maps
# images_1..3 positionally onto those prompts.
CAMERAS = ("head", "wrist_L", "wrist_R")


def _prompt_for(meta_dir: Path, task_index: int) -> str:
    for line in (meta_dir / "tasks.jsonl").read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        rec = json.loads(line)
        if rec["task_index"] == task_index:
            return rec["task"]
    raise KeyError(f"task_index {task_index} not found in {meta_dir / 'tasks.jsonl'}")


def convert(src: Path | str, dst: Path | str) -> int:
    """Write one .jsonl per episode into dst. Returns the total frames written."""
    src, dst = Path(src), Path(dst)
    dst.mkdir(parents=True, exist_ok=True)
    written = 0

    for parquet in sorted(src.glob("data/*/episode_*.parquet")):
        table = pq.read_table(parquet)
        cols = {name: table.column(name).to_pylist() for name in table.column_names}
        n = table.num_rows
        stem, chunk = parquet.stem, parquet.parent.name
        prompt = _prompt_for(src / "meta", cols["task_index"][0])

        with (dst / f"{stem}.jsonl").open("w", encoding="utf-8") as out:
            for i in range(n):
                frame = {
                    f"images_{k + 1}": {
                        "type": "video",
                        "url": f"../videos/{chunk}/observation.images.{cam}/{stem}.mp4",
                        "frame_idx": i,
                    }
                    for k, cam in enumerate(CAMERAS)
                }
                # Rounded to 6 decimal places: these are joint angles in radians, so 1e-6
                # rad (~6e-5 degrees) is far below encoder resolution, and OpenDM normalises
                # with quantiles downstream -- nothing measurable is lost. Full float64
                # precision (15-17 sig figs from json.dumps) was pushing the converted tree
                # to 1.4 GB against the spec's <1 GB budget for no benefit.
                frame["state"] = [round(float(x), 6) for x in cols["observation.state"][i]]
                frame["action"] = [round(float(x), 6) for x in cols["action"][i]]
                frame["prompt"] = prompt
                out.write(json.dumps(frame, ensure_ascii=False) + "\n")
                written += 1

    return written


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--src", type=Path, required=True)
    ap.add_argument("--dst", type=Path, required=True)
    args = ap.parse_args()
    print(f"{convert(args.src, args.dst)} frames written to {args.dst}")


if __name__ == "__main__":
    main()
