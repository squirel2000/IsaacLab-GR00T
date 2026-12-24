"""SAM3 text-prompt segmentation server for live perception (client: perception.pose.Sam3Http).

Runs in its own venv (official `sam3` package, Python 3.12), not in the Isaac Lab env, so it imports
nothing from openarm_agent. Started and stopped by tools/chain_local.sh around each chain.

Protocol: POST /call with {"method": "sam3.segment", "args": [], "kwargs": {"image_base64": <PNG>,
"text_prompt": str, "min_score": float}} -> {"ok": true, "result": {"found", "score", "box" (xyxy px),
"n_candidates", "mask_shape", "mask_png_base64"}}. The highest-scoring instance is returned when its
score is >= min_score. "health" returns {"ok": true, "result": {"ready": true}}.
"sam3.segment_all" (Packing M3b: several similar bags on the table) returns every instance with score >= min_score,
best first, at most max_instances: {"found", "n_candidates", "mask_shape", "instances": [{"score", "box",
"mask_png_base64"}]}; the client picks one by geometry.

    <venv-sam3>/bin/python openarm_agent/perception/sam3_server.py --port 8114 [--checkpoint sam3.pt] [--prompts ...]
"""
import argparse
import base64
import glob
import io
import json
import os
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import numpy as np
import torch
from PIL import Image

DEFAULT_CKPT = os.path.expanduser("~/.cache/huggingface/hub/models--facebook--sam3/snapshots/*/sam3.pt")
# perception.pose.SAM3_PROMPTS + the live mug fallback ("black cup")
DEFAULT_PROMPTS = ("black mug", "brown octagon", "cylinder", "black cup")


def _to(obj, device):
    if torch.is_tensor(obj):
        return obj.to(device)
    if isinstance(obj, dict):
        return {k: _to(v, device) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return type(obj)(_to(v, device) for v in obj)
    return obj


class Segmenter:
    """fp32 weights + bf16 autocast, as the verifier thresholds were calibrated (bf16 weights break dtype checks).

    VRAM: Isaac + FluxVLA + SAM3 share one GPU (about 21 GB together). The text encoder (354 M params, 1.4 GB) runs once per
    preloaded prompt on the GPU at start (same numerics as per call), then moves to the CPU; other prompts are
    encoded on the CPU (bf16 autocast) and cached.
    """

    def __init__(self, checkpoint, prompts=DEFAULT_PROMPTS):
        from sam3.model.sam3_image_processor import Sam3Processor
        from sam3.model_builder import build_sam3_image_model

        torch.backends.cuda.matmul.allow_tf32 = True
        torch.backends.cudnn.allow_tf32 = True
        model = build_sam3_image_model(checkpoint_path=checkpoint, load_from_HF=False, device="cuda")
        self.processor = Sam3Processor(model, device="cuda", confidence_threshold=0.0)
        self.lock = threading.Lock()
        backbone = model.backbone
        encode = backbone.forward_text
        self.text_cache = {}
        with torch.inference_mode(), torch.autocast("cuda", dtype=torch.bfloat16):
            for p in prompts:
                self.text_cache[p] = encode([p], device="cuda")
        backbone.language_backbone.to("cpu")
        torch.cuda.empty_cache()

        def cached_forward_text(captions, input_boxes=None, additional_text=None, device="cuda"):
            assert len(captions) == 1 and input_boxes is None and additional_text is None, "single text prompt only"
            key = captions[0]
            if key not in self.text_cache:
                with torch.autocast("cpu", dtype=torch.bfloat16):
                    self.text_cache[key] = _to(encode([key], device="cpu"), "cuda")
            return dict(self.text_cache[key])

        backbone.forward_text = cached_forward_text

    def _infer(self, image_base64, text_prompt):
        rgb = Image.open(io.BytesIO(base64.b64decode(image_base64))).convert("RGB")
        with self.lock, torch.inference_mode(), torch.autocast("cuda", dtype=torch.bfloat16):
            state = self.processor.set_image(rgb)
            state = self.processor.set_text_prompt(text_prompt, state)
            scores = state["scores"].float().cpu().numpy()
            masks = state["masks"].cpu()
            boxes = state["boxes"].float().cpu().numpy()
            del state
        torch.cuda.empty_cache()
        return rgb, scores, masks, boxes

    @staticmethod
    def _png(mask, h, w):
        buf = io.BytesIO()
        Image.fromarray(mask.reshape(h, w).numpy().astype(np.uint8) * 255, mode="L").save(buf, format="PNG")
        return base64.b64encode(buf.getvalue()).decode("ascii")

    def segment_all(self, image_base64, text_prompt, min_score=0.1, max_instances=8):
        rgb, scores, masks, boxes = self._infer(image_base64, text_prompt)
        h, w = rgb.height, rgb.width
        order = [int(i) for i in np.argsort(-scores) if scores[i] >= float(min_score)][: int(max_instances)]
        inst = [{"score": float(scores[i]), "box": [float(v) for v in boxes[i]], "mask_png_base64": self._png(masks[i], h, w)}
                for i in order]
        return {"found": bool(inst), "n_candidates": int(len(scores)), "mask_shape": [h, w], "instances": inst}

    def segment(self, image_base64, text_prompt, min_score=0.2):
        rgb = Image.open(io.BytesIO(base64.b64decode(image_base64))).convert("RGB")
        with self.lock, torch.inference_mode(), torch.autocast("cuda", dtype=torch.bfloat16):
            state = self.processor.set_image(rgb)
            state = self.processor.set_text_prompt(text_prompt, state)
            scores = state["scores"].float().cpu().numpy()
            masks = state["masks"]
            boxes = state["boxes"].float().cpu().numpy()
            masks = masks.cpu()
            del state
        torch.cuda.empty_cache()  # hand activation memory back to the simulator between calls
        h, w = rgb.height, rgb.width
        out = {"found": False, "n_candidates": int(len(scores)), "mask_shape": [h, w]}
        if len(scores) == 0:
            return out
        i = int(np.argmax(scores))
        out.update(score=float(scores[i]), box=[float(v) for v in boxes[i]])
        if scores[i] < float(min_score):
            return out
        mask = masks[i].reshape(h, w).numpy().astype(np.uint8) * 255
        buf = io.BytesIO()
        Image.fromarray(mask, mode="L").save(buf, format="PNG")
        out.update(found=True, mask_png_base64=base64.b64encode(buf.getvalue()).decode("ascii"))
        return out


def make_handler(seg):
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            if self.path != "/call":
                self.send_error(404)
                return
            try:
                req = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
                method = req.get("method")
                if method == "sam3.segment":
                    body = {"ok": True, "result": seg.segment(*req.get("args", []), **req.get("kwargs", {}))}
                elif method == "sam3.segment_all":
                    body = {"ok": True, "result": seg.segment_all(*req.get("args", []), **req.get("kwargs", {}))}
                elif method in (None, "health"):
                    body = {"ok": True, "result": {"ready": True}}
                else:
                    body = {"ok": False, "error": f"unknown method {method!r}"}
            except Exception as exc:  # reported to the client, which raises
                body = {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
            data = json.dumps(body).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, fmt, *args):
            pass

    return Handler


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8114)
    parser.add_argument("--checkpoint", default=os.environ.get("SAM3_CHECKPOINT_PATH"))
    parser.add_argument("--prompts", nargs="+", default=list(DEFAULT_PROMPTS), help="text prompts encoded on the GPU at start")
    args = parser.parse_args()
    ckpt = args.checkpoint or next(iter(sorted(glob.glob(DEFAULT_CKPT))), None)
    if not ckpt or not os.path.isfile(ckpt):
        raise SystemExit(f"SAM3 checkpoint not found ({args.checkpoint or DEFAULT_CKPT})")
    seg = Segmenter(ckpt, args.prompts)
    print(f"sam3 ready on {args.host}:{args.port} ckpt={ckpt}", flush=True)
    ThreadingHTTPServer((args.host, args.port), make_handler(seg)).serve_forever()


if __name__ == "__main__":
    main()
