"""Precision parity with the Isaac-GR00T N1.7 baseline: fp32 master weights for the trainable
action head, bf16 frozen VLM backbone (review Task 12 C1).

FluxVLA's FSDPTrainRunner keeps modules returned by `vla.get_fsdp_ignored_modules()` in their
source dtype and out of FSDP; everything else is unified to fp32 when keep_params_fp32=True.
The overlay VLA exposes the frozen backbone through that hook. The real 3B model is too heavy
for CPU, so the hook is exercised on a GrootN17VLA-subclass instance with tiny submodules.

Run: PYTHONNOUSERSITE=1 CUDA_VISIBLE_DEVICES="" ~/miniforge3/envs/fluxvla/bin/python engines/vla/fluxvla_openarm/tests/test_bf16_frozen_backbone.py -v
"""
import os
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path
from types import SimpleNamespace

import torch
import torch.nn as nn

# fluxvla's radio_model.py probes the GPU compute capability at import time.
if not torch.cuda.is_available():
    torch.cuda.get_device_capability = lambda *args, **kwargs: (8, 9)

OVERLAY = Path(__file__).resolve().parents[1]
CFG = OVERLAY / "configs" / "gr00tn17_openarm_o6_pourwater.py"
SUBCLASS = "GrootN17VLABf16FrozenBackbone"


def _import_subclass():
    if str(OVERLAY) not in sys.path:
        sys.path.append(str(OVERLAY))
    from fluxvla_ext.bf16_frozen_backbone import GrootN17VLABf16FrozenBackbone
    return GrootN17VLABf16FrozenBackbone


def _tiny_vla(cls, freeze=True):
    """A real (sub)class instance whose lazy native modules are replaced by tiny ones."""
    vla = cls(model_path=None, load_metadata=False, load_pretrained_weights=False,
              vlm_backbone=dict(type="unused"), vla_head=dict(type="unused"),
              freeze_vlm_backbone=freeze)
    torch.manual_seed(0)
    vla.vlm_backbone = nn.Sequential(nn.Linear(4, 4), nn.Linear(4, 4)).to(torch.bfloat16)
    vla.vla_head = nn.Linear(4, 2)
    vla.freeze_backbones()
    return vla


class HookTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.Sub = _import_subclass()

    def test_registered_in_vla_registry_as_grootn17_subclass(self):
        from fluxvla.engines import VLAS
        from fluxvla.models.vlas.groot_n17_vla import GrootN17VLA
        self.assertIs(VLAS.get(SUBCLASS), self.Sub)
        self.assertTrue(issubclass(self.Sub, GrootN17VLA))
        self.assertEqual(self.Sub.__module__, "fluxvla_ext.bf16_frozen_backbone")  # picklable path

    def test_frozen_backbone_is_the_only_ignored_module(self):
        vla = _tiny_vla(self.Sub)
        ignored = vla.get_fsdp_ignored_modules()
        self.assertEqual(len(ignored), 1)
        self.assertIs(ignored[0], vla.vlm_backbone)

    def test_unfrozen_or_missing_backbone_is_not_ignored(self):
        self.assertEqual(_tiny_vla(self.Sub, freeze=False).get_fsdp_ignored_modules(), [])
        vla = _tiny_vla(self.Sub)
        vla.vlm_backbone = None
        self.assertEqual(vla.get_fsdp_ignored_modules(), [])

    def test_fluxvla_runner_accepts_the_hook(self):
        from fluxvla.engines.runners.fsdp_train_runner import FSDPTrainRunner
        vla = _tiny_vla(self.Sub)
        resolved = FSDPTrainRunner._resolve_fsdp_ignored_modules(SimpleNamespace(vla=vla))
        self.assertEqual([id(m) for m in resolved], [id(vla.vlm_backbone)])
        # ...and would reject a backbone that is not fully frozen (loud failure).
        vla.vlm_backbone[0].weight.requires_grad_(True)
        with self.assertRaises(ValueError):
            FSDPTrainRunner._resolve_fsdp_ignored_modules(SimpleNamespace(vla=vla))

    def test_state_dict_keys_unchanged_vs_grootn17(self):
        from fluxvla.models.vlas.groot_n17_vla import GrootN17VLA
        self.assertEqual(list(_tiny_vla(self.Sub).state_dict()),
                         list(_tiny_vla(GrootN17VLA).state_dict()))

    def test_fsdp_no_shard_keeps_bf16_backbone_fp32_head_and_strict_loadable_keys(self):
        """Mirror the runner's no-shard + keep_params_fp32=True path on CPU (gloo, 1 rank)."""
        import torch.distributed as dist
        from torch.distributed.fsdp import (FullStateDictConfig, FullyShardedDataParallel as FSDP,
                                            MixedPrecision, ShardingStrategy, StateDictType)
        vla = _tiny_vla(self.Sub)
        ref_keys = list(vla.state_dict())
        ignored = vla.get_fsdp_ignored_modules()
        ignored_ids = {id(p) for m in ignored for p in m.parameters()}
        for p in vla.parameters():                          # runner: target_dtype = fp32
            if id(p) not in ignored_ids:
                p.data = p.data.float()
        init_file = Path(tempfile.mkdtemp()) / "pg"
        dist.init_process_group("gloo", init_method=f"file://{init_file}", rank=0, world_size=1)
        self.addCleanup(dist.destroy_process_group)
        wrapped = FSDP(vla, sharding_strategy=ShardingStrategy.NO_SHARD, ignored_modules=ignored,
                       mixed_precision=MixedPrecision(param_dtype=None, reduce_dtype=torch.bfloat16,
                                                      buffer_dtype=torch.bfloat16),
                       device_id=torch.device("cpu"), use_orig_params=True)
        with FSDP.state_dict_type(wrapped, StateDictType.FULL_STATE_DICT,
                                  FullStateDictConfig(offload_to_cpu=True, rank0_only=True)):
            sd = wrapped.state_dict()
        self.assertEqual(list(sd), ref_keys)
        self.assertTrue(all(v.dtype == torch.bfloat16 for k, v in sd.items()
                            if k.startswith("vlm_backbone.")))
        self.assertTrue(all(v.dtype == torch.float32 for k, v in sd.items()
                            if k.startswith("vla_head.")))
        fresh = _tiny_vla(self.Sub)
        fresh.load_state_dict(sd, strict=True)              # serve.py uses strict=True


class ConfigTest(unittest.TestCase):
    def test_precision_recipe(self):
        from mmengine import Config
        c = Config.fromfile(str(CFG))
        self.assertIs(c.runner.keep_params_fp32, True)
        self.assertIs(c.model.vlm_backbone.load_bf16, True)
        self.assertTrue(c.model.freeze_vlm_backbone)
        self.assertEqual(c.model.type, SUBCLASS)
        self.assertEqual(c.inference_model.type, SUBCLASS)

    def test_config_parse_alone_registers_overlay_classes(self):
        """Fresh interpreter, no pre-import of fluxvla_ext, overlay not on sys.path."""
        script = textwrap.dedent(f"""
            import sys, torch
            if not torch.cuda.is_available():
                torch.cuda.get_device_capability = lambda *a, **k: (8, 9)
            overlay = {str(OVERLAY)!r}
            assert 'fluxvla_ext' not in sys.modules
            before = list(sys.path)
            from mmengine import Config
            Config.fromfile({str(CFG)!r})
            from fluxvla.engines import TRANSFORMS, VLAS
            assert VLAS.get('{SUBCLASS}') is not None, 'VLA not registered'
            assert TRANSFORMS.get('GrootN17ImageAugmentationNoLetterbox') is not None
            import os
            entries = [os.path.realpath(p) for p in sys.path]
            assert os.path.realpath(overlay) in entries, sys.path
            idx = entries.index(os.path.realpath(overlay))
            # appended, not inserted: every pre-existing entry still wins over the overlay root
            # (mmengine itself appends a temp dir after it while parsing)
            assert all(entries.index(os.path.realpath(p)) < idx for p in before), sys.path
            print('REGISTERED_OK')
        """)
        env = dict(os.environ, CUDA_VISIBLE_DEVICES="", PYTHONNOUSERSITE="1")
        env.pop("PYTHONPATH", None)
        proc = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True,
                              env=env, cwd=tempfile.mkdtemp())
        self.assertIn("REGISTERED_OK", proc.stdout, proc.stdout + proc.stderr[-3000:])


if __name__ == "__main__":
    unittest.main()
