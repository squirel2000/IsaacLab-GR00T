"""Pure, default-off contact-distance diagnostic helpers. No simulator imports."""
import math


def configure_contact(contact, override_mm):
    if override_mm is None:
        return
    if not math.isfinite(override_mm) or override_mm <= 0:
        raise ValueError('diagnostic d_hat must be finite and positive, in mm')
    contact.d_hat = override_mm / 1000


def grasp_alarm(slip_mm, pad_force_N):
    """Diagnostic aborts for gross grasp loss, never an insertion pass criterion."""
    if slip_mm > 10:
        return 'gross in-hand translation >10 mm'
    if slip_mm > 5 and max(pad_force_N) < 1:
        return 'in-hand translation >5 mm with both pads <1 N'
    return None
