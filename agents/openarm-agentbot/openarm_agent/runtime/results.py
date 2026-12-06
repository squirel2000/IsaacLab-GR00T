"""Dictionary-compatible results and metadata for documented API calls."""

from dataclasses import dataclass
from functools import wraps
import inspect

CATALOG = {}


@dataclass(frozen=True)
class CallSpec:
    owner: str
    name: str
    kind: str
    cost: str
    signature: inspect.Signature
    description: str


class CallResult(dict):
    def __init__(self, values=(), *, call, ok=True, warnings=()):
        super().__init__(values)
        self.call = call
        self.ok = bool(ok)
        self.warnings = list(warnings)

    __repr__ = dict.__repr__
    __str__ = dict.__repr__

    def summary(self):
        """One line, problems first: `WARN <w1>; <w2> | <call> key=value ...` (floats to 4 significant digits)."""
        prefix = "WARN " + "; ".join(self.warnings) + " | " if self.warnings else ""
        facts = " ".join(f"{key}={_fmt(value)}" for key, value in self.items())
        return f"{prefix}{self.call} {facts}".rstrip().replace("\r", r"\r").replace("\n", r"\n")


def _fmt(value):
    """Compact value text for summary(): numpy arrays and scalars become rounded Python values."""
    if hasattr(value, "tolist"):  # numpy array or numpy scalar
        value = value.tolist()
    if isinstance(value, float):
        return f"{value:.4g}"
    if isinstance(value, (list, tuple)):
        return "[" + ", ".join(_fmt(v) for v in value) + "]"
    if isinstance(value, dict):
        return "{" + ", ".join(f"{k}: {_fmt(v)}" for k, v in value.items()) + "}"
    return repr(value)


def call_result(name, result):
    if not isinstance(result, dict) or isinstance(result, CallResult):
        return result
    warnings = []
    missed = name in ("move_hand", "run_skill_to_approach") and result.get("reached") is False
    if missed:
        warnings.append(f"not reached: {result['pos_err_m'] * 1000:.0f} mm / {result['rot_err_deg']:.1f}° (tol 10 mm / 5°)")
    if name == "obj_pose" and result.get("source") == "ground_truth":
        warnings.append("ground truth pose (not deployable)")
    if name == "vla_act" and result.get("stopped") != "until":
        warnings.append(f"VLA stopped: {result.get('stopped')}")
    return CallResult(result, call=name, ok=not missed, warnings=warnings)


def api_call(kind, cost):
    """Register a method and wrap dictionary results, preserving scalar returns."""
    if kind not in ("motion", "perception", "state", "policy") or cost not in ("steps", "free"):
        raise ValueError(f"invalid API metadata: {kind}, {cost}")

    def decorate(method):
        name = method.__name__
        owner = method.__qualname__.split(".")[-2]
        signature = inspect.signature(method)
        signature = signature.replace(parameters=list(signature.parameters.values())[1:])
        paragraph = (inspect.getdoc(method) or "").split("\n\n", 1)[0]
        CATALOG[owner, name] = CallSpec(owner, name, kind, cost, signature, " ".join(paragraph.split()))

        @wraps(method)
        def wrapped(self, *args, **kwargs):
            return call_result(name, method(self, *args, **kwargs))

        return wrapped
    return decorate


def print_summary(*values, **kwargs):
    print(*(value.summary() if isinstance(value, CallResult) else value for value in values), **kwargs)
