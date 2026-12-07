"""Episode-seeded Gaussian read noise; private RNG, OFF returns input unchanged."""
import numpy as np

class Noise:
    def __init__(self, seed, config, enabled, stream=8001):
        self.rng = np.random.default_rng(np.random.SeedSequence([seed, stream]))
        self.config, self.enabled = config, enabled
        # Dedicated stream gives vision and recorder the same episode brightness.
        gain_rng = np.random.default_rng(np.random.SeedSequence([seed, 8000]))
        self.gain = float(gain_rng.uniform(*config['camera_brightness_gain'])) if enabled else 1.

    def gaussian(self, value, sigma):
        if not self.enabled or sigma == 0: return value
        value = np.asarray(value)
        return value + self.rng.normal(0., sigma, value.shape)

    def image(self, value, tactile=False, gain=None):
        if not self.enabled: return value
        sigma = self.config[('tactile' if tactile else 'camera')+'_rgb_sigma_dn']
        brightness = 1. if tactile else self.gain if gain is None else gain
        value = np.asarray(value)
        return np.clip(np.rint(self.gaussian(value.astype(float)*brightness, sigma)), 0, 255).astype(np.uint8)
