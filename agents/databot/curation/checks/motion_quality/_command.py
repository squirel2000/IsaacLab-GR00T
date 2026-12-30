"""What the three command checks share."""
from __future__ import annotations

from ..base import BaseCheck


class CommandCheck(BaseCheck):
    def needs(self, ep):
        return "state and action use different channels" if ep.state_names != ep.action_names else None

    def pairs(self, ep):
        """limb -> (its joint indices, state, action). An episode under 40 frames is too short to compare."""
        if len(ep.t) >= 40:
            for g, ix in self.limbs(ep, ("arm", "hand", "torso")).items():
                yield g, ix, ep.state[:, ix], ep.action[:, ix]
