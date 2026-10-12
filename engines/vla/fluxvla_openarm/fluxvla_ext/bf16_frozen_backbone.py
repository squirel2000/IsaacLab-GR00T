"""GR00T N1.7 VLA whose frozen VLM backbone stays out of FSDP (kept bf16, never upcast).

Baseline parity (Isaac-GR00T N1.7 checkpoint N1_7_pourwater_bimanual_sim0519_lr5e5_0921):
action_head 1074 tensors all F32 (fp32 master weights, trained under bf16 autocast) and
backbone 986 tensors all BF16 (frozen). FluxVLA's FSDPTrainRunner gets there only with
`keep_params_fp32=True` (FSDP-managed params unified to fp32, so AdamW updates the head in
fp32) PLUS the backbone listed as an FSDP ignored module, which the runner leaves in its
source dtype and just moves to the device (fsdp_train_runner.py:225-243 resolves
`vla.get_fsdp_ignored_modules()`, :476-498 skips those params when unifying dtypes and
moves them to CUDA, :534 passes them as `FSDP(ignored_modules=...)`; FluxVLA's own
DiT4DiTVLA uses the same hook). Without the hook `keep_params_fp32=True` upcasts the 2B
frozen backbone to fp32 (the 80 GB / 2.25 s/step H100 run of 2026-09-25); with
`keep_params_fp32=False` the trainable head is bf16 too and most AdamW updates round to 0.

No parameters, buffers or submodules are added, so state-dict keys are identical to
GrootN17VLA's and serve.py's `load_state_dict(strict=True)` keeps working.
"""
from __future__ import annotations

import torch.nn as nn

from fluxvla.engines import VLAS
from fluxvla.models.vlas.groot_n17_vla import GrootN17VLA


@VLAS.register_module()
class GrootN17VLABf16FrozenBackbone(GrootN17VLA):
    """GrootN17VLA that reports its frozen VLM backbone as an FSDP ignored module."""

    def get_fsdp_ignored_modules(self) -> list[nn.Module]:
        # The runner calls this after freeze_backbones() and rejects any ignored module with
        # a trainable parameter, so a partly-unfrozen backbone fails loudly instead of
        # silently dropping out of the optimizer.
        if not self.freeze_vlm_backbone or self.vlm_backbone is None:
            return []
        return [self.vlm_backbone]
