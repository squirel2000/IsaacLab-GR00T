"""Eval/train-only shim: ACT's detr/main.py does `import IPython; e = IPython.embed` (debug helper) and matplotlib
calls `IPython.get_ipython()` when pyplot is imported. The real package is not installed in env_b2d / the Pegasus
venv and is not needed for ACT training or inference; this stub keeps those calls working."""


def embed(*args, **kwargs):  # pragma: no cover
    raise RuntimeError("IPython.embed() is a debug helper and is not available in this shim")


def get_ipython():
    """Not running inside IPython."""
    return None


# matplotlib's FigureCanvasBase calls `IPython.version_info[:2] >= (8, 24)` (via _fix_ipython_backend2gui) whenever any
# figure is created, e.g. ACT's plot_history() after training; report a recent version so it returns immediately.
version_info = (8, 24, 0)
