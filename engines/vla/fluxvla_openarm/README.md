# fluxvla_openarm — our overlay on FluxVLA

FluxVLA (`engines/vla/FluxVLA`, pinned upstream, never edited) is trained and served with
the configs and tools in this directory. Pass configs by path; each config's `_base_`
points into the gitlink.

- `configs/` — mmengine configs for our embodiment (OpenArm + LinkerHand O6).
- `tools/` — dataset view builder and helpers.
- `tests/` — `python -m unittest discover -s engines/vla/fluxvla_openarm/tests`
  (the dataset/config tests need the `fluxvla` conda env).

Env: `conda activate fluxvla`, then `pip install --no-deps -e engines/vla/FluxVLA`
from the checkout you are working in.
Spec: `docs/superpowers/specs/2026-09-24-fluxvla-pourwater-model-comparison-design.md`.

## Setup in a fresh checkout

The `engines/vla/FluxVLA` gitlink is not populated automatically; a fresh clone or
worktree needs it initialized before any of the above works:

```
git submodule update --init engines/vla/FluxVLA
git -C engines/vla/FluxVLA rev-parse --short HEAD   # expect 3fe5d10
conda activate fluxvla && PYTHONNOUSERSITE=1 pip install --no-deps --no-build-isolation -e engines/vla/FluxVLA
```
