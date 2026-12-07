"""JSON tool definitions and a compact ForceHarness Report view."""

import inspect

import numpy as np

from .fh_prims import Report
from .fh_vprims import PARAMETERS, VisionPrimitives


_DESCRIPTIONS = {
    "observe": "Localize the opening or verify tip-to-opening alignment before approach. "
               "Start with observe(stage=\"wrist\") (also the default) for consecutive RGB-D fits. "
               "After clear withdrawal without a supported seat, wrist returns to the original observation pose. "
               "Use observe(stage=\"close\") after an accepted wrist pose when the close hook is available. "
               "Coarse is optional and requires a coarse camera hook.",
    "align_above": "Center the tip from the latest accepted pose, settle above the rim and tare. "
                   "Omit yaw to apply the inverse of the observed yaw. An observed +0.60 deg takes a -0.60 deg correction.",
    "descend_entry": "Use the default r8e adaptive entry from the tared pose, or specify a custom force and speed. Stops on "
                     "supported drop, sustained free descent, block, jam, cap or timeout.",
    "insert": "Defaults use r8e adaptive feed and moment-following pivot (3 N cap, 5 N below 7 mm), "
              "with the floor target ramp from 1.5 to 2.5 N when needed. Stops on floor evidence, "
              "jam, cap or timeout. Resume an in-hole feed after unload, including unload tension or timeout, or after an unconfirmed seat check. "
              "With a custom speed, pivot on = when deep in the hole at 0.3-0.5 N axial, feed pauses and the tip pivots toward the "
              "measured lateral reaction (<= 0.9 deg per stroke); stall_only = the same, only after the feed has "
              "stalled; off = no pivot. Realized pivot is reported as pivot_travel.",
    "seat_check": "Confirm the r8e depth and support evidence from insert, including its floor target ramp "
                  "to 2.5 N on a stalled seat. Defaults add no motion. Without floor evidence, the default "
                  "returns unconfirmed. Custom thresholds or windows request a stationary support check.",
    "unload": "Release compression at fixed XY and hold below the axial threshold. The default r8e unload has "
              "a 5 N cap. Set lateral_check=true "
              "to require low lateral load too. Both residuals are reported. Retry after timeout or tension.",
    "withdraw": "Compliant (default) runs the r8e pull and clearance hold, using fixed r8e height and speeds. "
                "It intentionally pulls up to about 2.3 N of axial tension to extract a seated plug. "
                "It is available after an unload failure at any axial sign or magnitude. It runs the axial unload "
                "first if needed and stops there on tension or timeout. "
                "Fixed uses height_mm and speed_mm_s at fixed XY and requires a completed unload or an "
                "unload failure with axial magnitude at most 0.15 N. Fixed stops above 0.5 N axial tension. "
                "cap_n can lower the total-load cap during lift and hold from 3 N for compliant or 2 N for fixed. "
                "After a clear pull without a supported "
                "seat, observe(stage=\"wrist\") can start a fresh entry.",
    "relieve_in_hole": "Explore after confirmed entry with a 3 N raw stop and 2.55 N feed envelope. "
                      "Try comply first in a bind. A large XY tip moment with small net force can indicate two-wall "
                      "wedging. Comply unloads, then turns about the estimated tip in the direction of that moment "
                      "at up to 0.3 deg/s (2 deg per call, 3 deg per entry). It reports the commanded turn vector, "
                      "start/end XY moment and lateral force, and depth change. Set then_feed=true to feed slowly "
                      "after the moment relaxes. Probe pauses feed and samples +X, -X, +Y, -Y in that order, returning changes in "
                      "raw lateral N and filtered tip moment N mm per direction and the best XY unit vector. "
                      "Shift takes x_mm/y_mm and clips path to 0.10 mm per call and 0.20 mm per entry. "
                      "Turn takes pitch or roll and signed angle in degrees, with 0.05 deg maximum steps "
                      "and 0.3 deg/s maximum rate. Feed uses the stall window and mm travel budget. "
                      "Extract pulls along the estimated plug axis with a load-scheduled speed, holds at 1 mm "
                      "above the rim, then lifts vertically at least 2 mm before returning extracted. "
                      "Each report includes starting and ending positive-in depth, progress in mm, "
                      "final raw and filtered axial N, raw XY force N, filtered XYZ tip moment N mm "
                      "and peak raw resultant N. The per-mode time limits are 10, 2, 2, 5, 35 and 90 s in mode order. Optional feed gets a separate 35 s budget.",
    "ease_down": "After an interrupted lift, descend at fixed XY within its realized lift. "
                 "Stop on load or depth. Also available after unload timeout or tension when a lift origin "
                 "exists. If the interrupted lift had zero travel, ease_down returns no_travel. Unload before retrying withdraw.",
    "retreat": "Lift at fixed XY in the shallow recovery region or after clear withdrawal without a supported "
               "seat. Defaults use r8e recovery clearance and enable one fresh observation after the first shallow jam or rim block. "
               "A lift directly from the tared, aligned pose skips the tension check in free air.",
}


def tool_schemas():
    """Return fresh JSON-compatible function definitions."""
    tools = []
    for name, parameters in PARAMETERS.items():
        signature = inspect.signature(getattr(VisionPrimitives, name))
        properties = {}
        required = []
        for key, spec in parameters.items():
            kind = "boolean" if spec.boolean else "enum"
            prop = {"description": f"{spec.description} ({spec.unit or kind}, {spec.rule})."}
            if spec.boolean:
                prop["type"] = "boolean"
            elif spec.choices:
                prop.update(type="string", enum=list(spec.choices))
            else:
                prop.update(type="number", minimum=spec.minimum, maximum=spec.maximum)
            default = signature.parameters[key].default
            if default is inspect.Parameter.empty:
                required.append(key)
            elif default is not None:
                prop["default"] = default
            properties[key] = prop
        tools.append(dict(name=name, description=_DESCRIPTIONS[name],
                          parameters=dict(type="object", properties=properties,
                                          required=required, additionalProperties=False)))
    return tools


def call_tool(primitives, name, arguments):
    if primitives._l0:
        return Report("tool", {}, termination="invalid_profile")
    if not isinstance(name, str) or name not in PARAMETERS:
        return Report("unknown_tool", {}, termination="invalid_tool", allowed_next=primitives.allowed_next())
    if not isinstance(arguments, dict) or any(not isinstance(key, str) for key in arguments):
        return Report(name, {}, termination="invalid_parameters", flags=["expected_argument_object"],
                      allowed_next=primitives.allowed_next())
    return getattr(primitives, name)(**arguments)


def render_report(report, limit=600):
    """Fit physical quantities into a bounded single line without cutting a field."""
    status = f"{report.name}: {report.termination} after {report.duration_s:.3g} s"
    if report.flags:
        status += "; flags=" + ",".join(report.flags)
    for key, quantity in report.quantities.items():
        value = quantity.value
        if isinstance(value, (tuple, list, np.ndarray)):
            display = "(" + ",".join(f"{x:.3g}" for x in value) + ")"
        elif isinstance(value, (bool, np.bool_)):
            display = str(bool(value)).lower()
        elif isinstance(value, (int, float, np.number)):
            display = f"{value:.3g}"
        else:
            display = str(value)
        field = f"{key}={display}"
        if quantity.sigma is not None:
            field += f" ±{quantity.sigma:.2g}"
        if quantity.unit:
            field += f" {quantity.unit}"
        if quantity.window_s is not None:
            field += f" [{quantity.window_s:.3g}s]"
        if len(status) + 2 + len(field) <= limit:
            status += "; " + field
    return status[:limit].replace("\n", " ").replace("\r", " ")
