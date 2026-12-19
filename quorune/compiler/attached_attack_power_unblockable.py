"""Lower enchanted-creature attack triggers guarded by maximum power granting unblockable."""

from __future__ import annotations

import re

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..continuous_conditions import FIXED_PUBLIC_STATE_INTERVENING_COVERAGE
from ..rules.attached_attack_power_unblockable import (
    CAPABILITIES, EVENT, TEMPLATE, event_condition, unblockable_effect,
)
from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleNode, append_residual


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
    gate = explicit_capabilities_gate(
        CAPABILITIES, capability_registry=capability_registry, capability_profile=capability_profile,
    )
    blocked = (append_residual(
        residuals, kind="dependency_contract", text=line, span=span,
        reason="Enchanted creature attack unblockable requires its intervening power check and declaration rule",
        blockers=gate.blockers,
    ),) if gate.blockers else ()
    closure = gate.closure
    return OracleNode(
        node_id=node_id, kind="triggered_ability", text=line, span=span, active_zone="battlefield",
        event=EVENT, event_condition=event_condition(max_power), effects=(unblockable_effect(),),
        lowerable=True, exact=not blocked, template_id=TEMPLATE,
        runtime_coverage=(
            CURRENT_ABILITY_FRAGMENT_COVERAGE,
            "intervening_condition",
            FIXED_PUBLIC_STATE_INTERVENING_COVERAGE,
        ),
        mechanics=("cr-603-handling-triggered-abilities", "cr-611-continuous-effects", "cr-509-declare-blockers-step"),
        residual_ids=blocked,
        capability_dependencies=gate.capabilities, capability_closure=closure.reachable if closure else (),
        capability_profile=closure.profile if closure else None,
        capability_fingerprint=closure.fingerprint if closure else None,
    )
