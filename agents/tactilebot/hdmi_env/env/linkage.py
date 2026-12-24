"""Slider-crank of the OpenArm v1.0 gripper: one motor moves both fingers. m, rad.

Dimensions from the gripper STEP and the measured motor stroke, as published in the supplied robot folder.
"""
import numpy as np

CRANK, LINK = np.hypot(27.82, 28.74) * 1e-3, np.hypot(9.22, 33.76) * 1e-3
OFFSET, CLOSED = 18.6e-3, (62.5 - 44.3) * 1e-3  # pin offset; pin distance when the gels touch
_ANGLE = np.linspace(-0.45, 1.2, 40001)
_PIN = CRANK * np.sin(_ANGLE) + np.sqrt(LINK**2 - (OFFSET - CRANK * np.cos(_ANGLE)) ** 2)


def _crank(opening):
    return np.interp(CLOSED + np.asarray(opening), _PIN, _ANGLE)


def _link(a):
    pin = np.interp(a, _ANGLE, _PIN)
    return np.arctan2(CRANK * np.sin(a) - pin, OFFSET - CRANK * np.cos(a))


def motor(opening):
    """Motor angle for the opening of one finger, 0 at gel contact, negative = open."""
    return _crank(0.0) - _crank(opening)


def joints(side: str, opening: float) -> dict:
    link = float(_link(_crank(opening)) - _link(_crank(0.0)))
    values = dict(finger_joint1=opening, finger_joint2=opening, motor_joint=float(motor(opening)), link_joint1=link, link_joint2=link)
    return {f"{side}_gripper_{k}": v for k, v in values.items()}
