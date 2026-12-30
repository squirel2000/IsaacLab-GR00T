"""facebook/dinov2-small (Apache-2.0) as one ONNX file for curation/objects.py. Needed once; needs torch and transformers.

    python offline/export_model.py <folder of the downloaded model, or facebook/dinov2-small> curation/models/dinov2_small.onnx
"""
import sys
from pathlib import Path

import torch
from transformers import AutoModel


class Features(torch.nn.Module):
    def __init__(self, source: str):
        super().__init__()
        self.m = AutoModel.from_pretrained(source, attn_implementation="eager")

    def forward(self, x):
        h = self.m(x).last_hidden_state
        return torch.cat([h[:, 0], h[:, 1:].mean(1)], 1)                 # the whole picture, and the mean of its patches


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    if Path(sys.argv[2]).exists():
        sys.exit(f"{sys.argv[2]}: already exists")
    torch.onnx.export(Features(sys.argv[1]).eval(), torch.randn(2, 3, 224, 224), sys.argv[2], input_names=["pixels"],
                      output_names=["features"], dynamic_axes={"pixels": {0: "n"}, "features": {0: "n"}}, opset_version=17, dynamo=False)
