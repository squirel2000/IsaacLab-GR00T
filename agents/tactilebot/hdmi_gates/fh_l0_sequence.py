"""Fixed vision-entry policy (live VisionEntrySkill, r8e), expressed as calls to ForceHarness primitives."""

from . import vision_entry_skill as ve
from .fh_vprims import VisionPrimitives


class L0Sequence(VisionPrimitives):
    """Command-for-command replay of VisionEntrySkill.run with its current module constants.

    r8e: low-load entry, capture and in-hole feed, the unload relief law and the compliant withdrawal
    (compliant_pull plus the residual-load clearance hold). Patching the r7 constants back into
    vision_entry_skill (COMPLIANT_WITHDRAW=False, ...) reproduces the r7 profile the same way."""

    def __init__(self, backend, capture, *, prepare=None, log=None, on_seat=None):
        super().__init__(backend, capture, prepare=prepare, log=log, on_seat=on_seat, _l0=True)

    def run(self, *, on_failure=None):
        outcome = self._run()
        if on_failure is not None and outcome != "seated":
            return on_failure(outcome)
        return outcome

    def _run(self):
        c = self.controller
        for attempt in range(2):
            if self.observe("wrist").termination != "accepted":
                return "vision_rejected"
            if c.prepare is not None and self.observe("close").termination != "accepted":
                return "verification_failed"
            yaw = (self.observation.relative[2] + 180.) % 360. - 180.
            alignment = self.align_above(1., -yaw).termination
            if alignment != "tared":
                return "vision_rejected" if alignment == "vision_rejected" else "cap"
            result = self.descend_entry(ve.FORCE_N, .25).termination
            if result in ("r6", "free_descent"):
                result = self.insert(ve.INSERT_TARGET_N, ve.IN_HOLE_SPEED_MM_S, "on").termination
                result = self._after_insert(result)
            if result in ("unseated", "unconfirmed"):
                return result
            if result == "floor_evidence":
                self.seat_check(ve.FLOOR_STALL_S, ve.SEAT_FORCE_N)
                if c.on_seat is not None:
                    c.on_seat()
                exit_result = self.unload_withdraw()
                return "seated" if exit_result == "clear" else exit_result
            if result == "cap":
                return result
            height = max(2., 2. - self.b.tip_est_mm()[2])
            if c.in_hole:
                if hasattr(self.b, "cap_n"):
                    self.b.cap_n = ve.CAP_N
                return f"{result}_in_hole"
            if attempt == 0 and result in ("rim_block", "jam"):
                relief = self._retry_lift(2.).termination
                if relief == "clear" and height > 2.:
                    relief = self._retry_clearance(height - 2.).termination
                if relief != "clear":
                    return "cap" if relief == "cap" else "retry_lift_failed"
                if self._return_to_view().termination != "reobserve":
                    return "return_failed"
                continue
            relief = self.retreat(height).termination
            return "cap" if relief == "cap" else result
        raise AssertionError("retry loop did not terminate")

    def _after_insert(self, result):
        return result

    def use_public_profile(self):
        """Keep the observation, filter, attempt and stroke across the handoff."""
        self._l0 = False
        self.controller._feed_progressing = None
        self.controller.b.enforce_contact_cap = True
        self._cap(ve.CAP_N)

    def unload_withdraw(self):
        """VisionEntrySkill.unload_withdraw(0.) as unload + withdraw calls: "clear" or "<call>_<termination>"."""
        unload = self.unload(ve.UNLOAD_AXIAL_N, .5).termination
        if unload != "unloaded":
            return f"unload_{unload}"
        exit_result = self.withdraw(ve.WITHDRAW_HEIGHT_MM, ve.WITHDRAW_SPEED_MM_S, ve.CAP_N).termination
        return exit_result if exit_result == "clear" else f"withdraw_{exit_result}"
