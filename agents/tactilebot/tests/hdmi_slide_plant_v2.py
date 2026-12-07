"""F2-only offline plant with a calibrated gel rotation response."""
import math

import numpy as np

from hdmi_rot_calib import ELASTIC_TAU_S
from hdmi_slide_plant import InHandRotation
from offline_vision_entry_check import EntryPlant


class GelShearRotation:
    PAD_LEVER_MM = InHandRotation.PAD_LEVER_MM
    CONTACT_PHASES = {"vertical_entry", "insert", "unload", "withdraw", "withdraw_hold"}

    def __init__(self, plant, coefficients):
        self.plant = plant
        self.coefficients = coefficients
        self.elastic = self.dose = self.extract_dose = 0.
        self.last_z = plant.cmd[2]
        self.relaxation = -math.expm1(-plant.dt / ELASTIC_TAU_S)

    def update(self, lift_mm, tilt_deg, axial, tangent, moment, dt, *, sliding=False):
        plant = self.plant
        z = plant.cmd[2]
        pull = min(max((z - self.last_z) / dt, 0.), 1.)
        self.last_z = z
        loaded = plant._phase in self.CONTACT_PHASES and math.hypot(axial, tangent) >= .15
        _, tip_moment = plant.contact_wrench
        # The archive only exposed these channels where the controller could
        # issue an active, non-saturated correction. Mirror that observation
        # window across all arms, including the arm with pivot disabled.
        depth = -z
        lateral = tangent if plant._phase == "insert" and depth >= 2. and tangent > .05 else 0.
        tip = math.hypot(tip_moment[0], tip_moment[1])
        tip = tip if plant._phase == "insert" and depth >= 7. and axial >= .30 and tip > 3. else 0.
        shear = (1. + .5 * min(lateral / .10, 3.) + .25 * min(tip / 3., 3.)) if loaded else 0.
        self.elastic += self.relaxation * (shear - self.elastic)
        self.dose += shear * dt
        if loaded and plant._phase == "withdraw":
            self.extract_dose += pull * dt
        if not self.dose:
            return np.zeros(3)
        features = np.array([self.elastic, self.dose, self.extract_dose, -math.expm1(-self.dose)])
        return plant.rotation.inv().apply(features @ self.coefficients)


class CalibratedEntryPlant(EntryPlant):
    coefficients = None

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.inhand = GelShearRotation(self, self.coefficients)

    def _contact(self, *args, **kwargs):
        force, moment, gap, rim = super()._contact(*args, **kwargs)
        self.contact_wrench = force, moment
        return force, moment, gap, rim
