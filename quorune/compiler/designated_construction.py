"""Compile one exact pregame permission from the designated record."""
from __future__ import annotations

import hashlib

from ..ability_fragments import ability_fragment_to_dict
from ..carddb import CardRecord
from ..deck_copy_limits import DECK_COPY_LIMIT_EVENT
from ..designated_construction import (
    CAPABILITY, HANDLER, TEMPLATE, ConstructionGrant, DesignatedConstructionSpec,
)
from .deck_copy_limits import exact_construction_node
from .descriptor_template_common import descriptor_envelope
from .oracle_source_text import material_source_lines
from .static_runtime_nodes import runtime_handler_node

PREFIX = "Rulebreaker — "
_INCLUDE = "A deck with this commander can have "
_FILTERS = {
    "Angel": ConstructionGrant.ANGEL,
    "Phyrexian": ConstructionGrant.PHYREXIAN,
    "Aura": ConstructionGrant.AURA,
    "artifact creature and Equipment": ConstructionGrant.ARTIFACT_CREATURE_OR_EQUIPMENT,
    "creature cards with mana value 7 or greater of any color identity": ConstructionGrant.LARGE_CREATURE,
}


def _grant(record: CardRecord, line: str) -> ConstructionGrant | None:
    if not line.startswith(PREFIX):
        return None
    declaration = line.removeprefix(PREFIX)
    if declaration == "A deck with this commander has no maximum deck size.":
        return ConstructionGrant.UNBOUNDED_MAXIMUM
    if declaration == _INCLUDE + "any land cards.":
        return ConstructionGrant.LAND
    if declaration == (
        f"If {record.name} is your commander, the color identity of instant and sorcery cards in your deck "
        "can include one color of your choice not in your commander's color identity, "
        "and your deck can have any basic land cards."
    ):
        return ConstructionGrant.SHARED_SPELL_COLOR
    for subject, grant in _FILTERS.items():
        tail = "" if grant == ConstructionGrant.LARGE_CREATURE else " cards of any color identity"
        if declaration == _INCLUDE + subject + tail + " and any basic land cards.":
            return grant
    return None


def _declaration(record):
    if record.faces:
        return None
    rows = [(raw, span) for raw, _, span in material_source_lines(record.oracle_text)
            if raw.casefold().startswith("rulebreaker")]
    return rows[0] if len(rows) == 1 else None


def designated_construction_node(*, record, node_id, line, span, capability_registry,
                                 capability_profile, residuals):
    grant = _grant(record, line)
    if grant is None or _declaration(record) != (line, span):
        return None
    descriptor = descriptor_envelope(
        HANDLER,
        DECK_COPY_LIMIT_EVENT,
        fragment=ability_fragment_to_dict(DesignatedConstructionSpec(grant)),
    )
    return runtime_handler_node(
        node_id=node_id, line=line, span=span, compiled=(TEMPLATE, descriptor, CAPABILITY),
        kind="static_ability", event=DECK_COPY_LIMIT_EVENT, active_zone="deck",
        dependency_reason="The designated construction permission requires pregame authority",
        capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals,
    )


def compiled_designated_construction(card: CardRecord) -> DesignatedConstructionSpec | None:
    from ..oracle_ir import compile_oracle_card
    from ..rules.capabilities import load_default_capability_registry
    from ..semantic_runtime.deck_copy_limits import DesignatedConstructionHandler

    if PREFIX not in card.oracle_text:
        return None
    registry = load_default_capability_registry()
    ir = compile_oracle_card(card, capability_registry=registry, capability_profile="commander_review")
    node = exact_construction_node(ir, TEMPLATE)
    if (node is None or ir.oracle_id != card.oracle_id or ir.card_name != card.name
            or ir.oracle_hash != hashlib.sha256(card.oracle_text.encode("utf-8")).hexdigest()
            or _declaration(card) != (node.text, node.span)
            or node.capability_dependencies != (CAPABILITY,)
            or not registry.closure(node.capability_dependencies, profile="commander_review").trusted):
        return None
    from ..commander_pairing import (
        COMMANDER_PAIRING_EVENT, PRINTED_COMMANDER_ELIGIBILITY_CAPABILITY,
        PRINTED_COMMANDER_ELIGIBILITY_TEMPLATE, intrinsic_commander_eligibility,
    )
    from ..characteristic_evaluation import type_parts

    types, subtypes, supertypes = type_parts(card.type_line)
    if not intrinsic_commander_eligibility(types, subtypes, supertypes, card.power, card.toughness):
        eligible = [item for face in ir.faces for item in face.nodes
                    if item.event == COMMANDER_PAIRING_EVENT and item.template_id == PRINTED_COMMANDER_ELIGIBILITY_TEMPLATE]
        if ("planeswalker" not in types or len(eligible) != 1 or not eligible[0].exact
                or eligible[0].capability_dependencies != (PRINTED_COMMANDER_ELIGIBILITY_CAPABILITY,)
                or not registry.closure(eligible[0].capability_dependencies, profile="commander_review").trusted):
            return None
    spec = DesignatedConstructionHandler().validate(node.handlers[0])
    return spec if _grant(card, node.text) == spec.grant else None
