"""Lower self-attack triggers exiling until a nonland with source-power free-cast limit and random-bottom remainder."""

from __future__ import annotations

import re

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..discover_model import (
    NONLAND_SCAN_MECHANIC, discover_payload_dependencies, source_power_nonland_scan_effect,
)
from ..rules.source_references import SourceReferenceSpec
from .dependency_gate import explicit_capabilities_gate
from .ir_model import OracleNode, append_residual


_CLAUSE = re.compile(
    r"whenever (?P<source>.+?) attacks, exile cards from the top of your library until you exile a nonland card\. "
    r"you may cast the exiled card without paying its mana cost if it's a spell with mana value less than or equal to "
    r"(?P<power_source>.+?)'s power\. "
    r"put the exiled cards not cast this way on the bottom of your library in a random order\.",
    re.IGNORECASE,
)
EVENT_CONDITION = {"field": "card", "op": "eq", "value": "$source.ref"}


def attack_exile_until_nonland_node(
    *, card_name, node_id, line, material_line, span, capability_registry, capability_profile, residuals,
):
    normalized = " ".join(material_line.replace("’", "'").split())
    match = _CLAUSE.fullmatch(normalized)
    if match is None:
        return None
    ref_spec = SourceReferenceSpec(card_name)
    if not ref_spec.matches(match.group("source")) or not ref_spec.matches(match.group("power_source")):
        return None
    effect = source_power_nonland_scan_effect()
    deps = discover_payload_dependencies(effect)
    gate = explicit_capabilities_gate(
        deps, capability_registry=capability_registry, capability_profile=capability_profile,
    )
    blocked = (append_residual(
        residuals, kind="dependency_contract", text=line, span=span,
        reason="Attack exile-until-nonland requires discover scan, shuffle, and self-attack capabilities",
        blockers=gate.blockers,
    ),) if gate.blockers else ()
    closure = gate.closure
    return OracleNode(
        node_id=node_id, kind="triggered_ability", text=line, span=span, active_zone="battlefield",
        event="creature.attacks", event_condition=EVENT_CONDITION, effects=(effect,),
        lowerable=True, exact=not blocked,
        template_id="attack-exile-until-nonland-source-power-bottom-random-v1",
        runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE,),
        mechanics=("cr-603-handling-triggered-abilities", NONLAND_SCAN_MECHANIC),
        residual_ids=blocked,
        capability_dependencies=gate.capabilities, capability_closure=closure.reachable if closure else (),
        capability_profile=closure.profile if closure else None,
        capability_fingerprint=closure.fingerprint if closure else None,
    )
