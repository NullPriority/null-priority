"""Lower enchanted-creature attack triggers guarded by maximum power granting unblockable."""

from __future__ import annotations

import re

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..continuous_conditions import FIXED_PUBLIC_STATE_INTERVENING_COVERAGE
from ..rules.attached_attack_power_unblockable import (
    CAPABILITIES, EVENT, TEMPLATE, event_condition, unblockable_effect,
)
from .gated_node import build_gated_triggered_node


_CLAUSE = re.compile(
    r"whenever enchanted creature attacks, if its power is (?P<max_power>[0-9]{1,2}) or less, "
    r"it can't be blocked this turn\.",
    re.IGNORECASE,
)


def attached_attack_power_unblockable_node(
    *, node_id, line, material_line, span, capability_registry, capability_profile, residuals,
):
    normalized = " ".join(material_line.replace("’", "'").split())
    match = _CLAUSE.fullmatch(normalized)
    if match is None:
        return None
    max_power = int(match.group("max_power"))
    return build_gated_triggered_node(
        node_id=node_id, line=line, span=span, dependencies=CAPABILITIES,
        capability_registry=capability_registry, capability_profile=capability_profile,
        residuals=residuals, event=EVENT,
        reason="Enchanted creature attack unblockable requires its intervening power check and declaration rule",
        template_id=TEMPLATE, effects=(unblockable_effect(),),
        event_condition=event_condition(max_power),
        mechanics=("cr-603-handling-triggered-abilities", "cr-611-continuous-effects", "cr-509-declare-blockers-step"),
        runtime_coverage=(
            CURRENT_ABILITY_FRAGMENT_COVERAGE,
            "intervening_condition",
            FIXED_PUBLIC_STATE_INTERVENING_COVERAGE,
        ),
    )
