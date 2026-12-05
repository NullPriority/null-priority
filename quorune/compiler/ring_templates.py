"""Closed compiler grammar for one mandatory controller Ring temptation."""
from __future__ import annotations

from dataclasses import dataclass
from ..native_rules import native

from ..ring_model import RING_MECHANIC, RING_TEMPTATION_OPERATION


@dataclass(frozen=True, slots=True)
class FixedRingTemptationTemplate:
    template_id: str = 'ring-temptation-controller-v1'

    def compiled(self):
        return (self.template_id,
                ({'op': RING_TEMPTATION_OPERATION, 'player': '$controller'},),
                None, (RING_MECHANIC,))


def fixed_ring_temptation_template(text: str) -> FixedRingTemptationTemplate | None:
    if not native.matches_standalone_ring_temptation(text.strip().casefold()):
        return None
    return FixedRingTemptationTemplate()


def fixed_ring_legendary_color_search_template(text):
    from ..library_search_model import FIXED_COUNTED_LIBRARY_SEARCH_MECHANIC_ID
    from ..rules.ring_capability_shapes import RING_COLOR_SEARCH_MECHANIC, ring_legendary_color_search_effects

    if not native.parse_ring_legendary_color_search(" ".join(text.casefold().split())):
        return None
    return ("ring-then-legendary-creature-shared-color-search-v1", ring_legendary_color_search_effects(), None,
            (RING_MECHANIC, RING_COLOR_SEARCH_MECHANIC, FIXED_COUNTED_LIBRARY_SEARCH_MECHANIC_ID))
