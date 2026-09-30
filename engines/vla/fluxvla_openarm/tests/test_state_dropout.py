"""StateDropout overlay transform (DiT4DiT v2 recipe): with probability `prob` it zeroes the WHOLE
state vector of a sample (after SinCosKeys), otherwise it leaves the sample untouched.

CPU only. Run: PYTHONNOUSERSITE=1 CUDA_VISIBLE_DEVICES="" ~/miniforge3/envs/fluxvla/bin/python engines/vla/fluxvla_openarm/tests/test_state_dropout.py -v
"""
import sys
import unittest
from pathlib import Path

import numpy as np
import torch

# Same CPU-only shim as tools/smoke_dataloader.py: fluxvla's radio_model.py probes the GPU
# compute capability at import time.
if not torch.cuda.is_available():
    torch.cuda.get_device_capability = lambda *args, **kwargs: (8, 9)

OVERLAY = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(OVERLAY))

from fluxvla.engines import build_transform_from_cfg  # noqa: E402
from fluxvla_ext.state_dropout import StateDropout  # noqa: E402


def _states(dtype=np.float32):
    # (1, 64) like SinCosKeys' output: 26 joints -> 52 sin/cos, padded to 64.
    return (np.arange(64, dtype=np.float32).reshape(1, 64) * 0.01 + 0.5).astype(dtype)


class StateDropoutTest(unittest.TestCase):
    def setUp(self):
        np.random.seed(0)

    def test_registered_in_fluxvla_transforms(self):
        t = build_transform_from_cfg(dict(type="StateDropout", keys=("states",), prob=0.2))
        self.assertIsInstance(t, StateDropout)
        self.assertEqual(tuple(t.keys), ("states",))
        self.assertEqual(t.prob, 0.2)

    def test_defaults_match_the_v2_recipe(self):
        t = StateDropout()
        self.assertEqual(tuple(t.keys), ("states",))
        self.assertEqual(t.prob, 0.2)

    def test_prob_zero_is_identity_numpy_and_torch(self):
        t = StateDropout(prob=0.0)
        for _ in range(200):
            s = _states()
            out = t({"states": s.copy()})["states"]
            np.testing.assert_array_equal(out, s)
            ts = torch.from_numpy(_states())
            out_t = t({"states": ts.clone()})["states"]
            self.assertTrue(torch.equal(out_t, ts))

    def test_prob_one_zeroes_everything_numpy_and_torch(self):
        t = StateDropout(prob=1.0)
        for _ in range(50):
            out = t({"states": _states()})["states"]
            self.assertTrue(np.all(out == 0))
            out_t = t({"states": torch.from_numpy(_states())})["states"]
            self.assertTrue(torch.all(out_t == 0))

    def test_dtype_and_shape_preserved(self):
        t = StateDropout(prob=1.0)
        for dtype in (np.float32, np.float16, np.float64):
            s = _states(dtype)
            out = t({"states": s})["states"]
            self.assertIsInstance(out, np.ndarray)
            self.assertEqual((out.shape, out.dtype), (s.shape, s.dtype))
        for dtype in (torch.float32, torch.bfloat16, torch.float16):
            s = torch.from_numpy(_states()).to(dtype)
            out = t({"states": s})["states"]
            self.assertIsInstance(out, torch.Tensor)
            self.assertEqual((tuple(out.shape), out.dtype), (tuple(s.shape), s.dtype))
        # prob 0 too: never casts
        s = _states(np.float16)
        out = StateDropout(prob=0.0)({"states": s})["states"]
        self.assertEqual((out.shape, out.dtype), (s.shape, s.dtype))

    def test_rate_is_about_prob_and_whole_vector_or_nothing(self):
        t = StateDropout(prob=0.2)
        n, dropped = 5000, 0
        for _ in range(n):
            s = _states()
            out = t({"states": s.copy()})["states"]
            if np.all(out == 0):
                dropped += 1
            else:
                np.testing.assert_array_equal(out, s)   # never a partial zeroing
        rate = dropped / n
        # Binomial(5000, 0.2): std = 0.0057; +-0.025 is > 4 sigma.
        self.assertGreater(rate, 0.175, rate)
        self.assertLess(rate, 0.225, rate)

    def test_uses_numpy_global_rng_reseeded_by_dataloader_workers(self):
        # FluxVLA's worker_init_function (engines/utils/torch_utils.py) reseeds np.random per
        # worker, the same RNG AugVideo draws from: the same seed gives the same drop pattern,
        # a different seed a different one.
        def pattern(seed):
            np.random.seed(seed)
            t = StateDropout(prob=0.5)
            return [bool(np.all(t({"states": _states()})["states"] == 0)) for _ in range(64)]
        self.assertEqual(pattern(1), pattern(1))
        self.assertNotEqual(pattern(1), pattern(2))

    def test_other_keys_untouched(self):
        t = StateDropout(prob=1.0)
        actions = np.ones((16, 32), dtype=np.float32)
        out = t({"states": _states(), "actions": actions})
        np.testing.assert_array_equal(out["actions"], np.ones((16, 32), dtype=np.float32))

    def test_multiple_keys_share_one_draw(self):
        t = StateDropout(keys=("states", "proprio"), prob=0.5)
        for _ in range(100):
            out = t({"states": _states(), "proprio": _states()})
            self.assertEqual(bool(np.all(out["states"] == 0)), bool(np.all(out["proprio"] == 0)))

    def test_invalid_prob_raises(self):
        for bad in (-0.1, 1.5):
            with self.assertRaises(ValueError):
                StateDropout(prob=bad)

    def test_missing_key_raises(self):
        with self.assertRaises(KeyError):
            StateDropout(prob=1.0)({"actions": np.zeros(3)})

    def test_unsupported_type_raises(self):
        with self.assertRaises(TypeError):
            StateDropout(prob=1.0)({"states": [0.1, 0.2]})


if __name__ == "__main__":
    unittest.main()
