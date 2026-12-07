"""Check a running SAM3 server against recorded live-perception calls (var/runs/**/debug_perception).

Each recorded call has left.png, the SAM3 result (score, box) and the mask it produced. The check re-runs
every (image, prompt) through the server and compares found / score / box / mask IoU. Use it after
rebuilding the SAM3 environment, before any simulation.

    python tools/sam3_parity.py [--sam3_url http://127.0.0.1:8114] [--runs var/runs] [--out report.json]
"""
import argparse
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from openarm_agent.perception.pose import Sam3Http  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sam3_url", default="http://127.0.0.1:8114")
    ap.add_argument("--runs", default=str(ROOT / "var" / "runs"))
    ap.add_argument("--out", default=None)
    ap.add_argument("--min_iou", type=float, default=0.9, help="pass gate: median mask IoU")
    args = ap.parse_args()
    client = Sam3Http(args.sam3_url)
    rows = []
    for det in sorted(Path(args.runs).rglob("debug_perception/*/call_*/details.json")):
        call = det.parent
        rgb = np.asarray(Image.open(call / "left.png").convert("RGB"))
        for obj in json.loads(det.read_text()).get("objects", []):
            ref = obj.get("sam3") or {}
            if "prompt" not in obj or "found" not in ref:
                continue
            mask, info = client.segment(rgb, obj["prompt"])
            row = {"call": str(call.relative_to(args.runs)), "object": obj["object"], "prompt": obj["prompt"],
                   "ref_found": ref["found"], "new_found": mask is not None,
                   "ref_score": ref.get("score"), "new_score": info.get("score")}
            if ref.get("box") and info.get("box"):
                row["box_err_px"] = float(np.abs(np.subtract(ref["box"], info["box"])).max())
            ref_mask = call / f"{obj['object']}_mask.png"
            if mask is not None and ref_mask.exists():
                r = np.asarray(Image.open(ref_mask))
                r = (r[..., 0] if r.ndim == 3 else r) > 0
                row["iou"] = float((r & mask).sum() / max(1, (r | mask).sum()))
            rows.append(row)
    agree = [r["ref_found"] == r["new_found"] for r in rows]
    ious = [r["iou"] for r in rows if "iou" in r]
    dscore = [abs(r["new_score"] - r["ref_score"]) for r in rows if r["ref_score"] is not None and r["new_score"] is not None]
    boxes = [r["box_err_px"] for r in rows if "box_err_px" in r]
    summary = {"n": len(rows), "found_agree": int(sum(agree)),
               "iou_median": float(np.median(ious)) if ious else None, "iou_min": float(min(ious)) if ious else None,
               "score_absdiff_max": float(max(dscore)) if dscore else None,
               "box_err_px_median": float(np.median(boxes)) if boxes else None}
    summary["pass"] = bool(rows) and all(agree) and summary["iou_median"] is not None and summary["iou_median"] >= args.min_iou
    worst = sorted((r for r in rows if "iou" in r), key=lambda r: r["iou"])[:5]
    print(json.dumps({"summary": summary, "worst": worst, "found_mismatch": [r for r in rows if r["ref_found"] != r["new_found"]]}, indent=1))
    if args.out:
        Path(args.out).write_text(json.dumps({"summary": summary, "rows": rows}, indent=1))
    sys.exit(0 if summary["pass"] else 1)


if __name__ == "__main__":
    main()
