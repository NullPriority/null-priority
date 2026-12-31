"""Lower as-entry life payments and optional power-based entry triggers."""

from __future__ import annotations

from ..rules.entry_pay_life_counters import (
    LINKED_DEPENDENCIES, linked_entry_handler, linked_token_effect,
    DEPENDENCIES, EVENT, EVENT_CONDITION, TEMPLATE, instruction, matches_clause,
)
from .gated_node import build_gated_activated_node, build_gated_static_node, build_gated_triggered_node


_ENTRY = "As this artifact enters, pay any amount of life."
_ACTIVATION = (
    "{4}, {T}: Create an X/X black Phyrexian Minion creature token, "
    "where X is the life paid as this artifact entered."
)
_ENTRY_TEMPLATE = "entry-linked-life-payment-v1"
_TOKEN_TEMPLATE = "activated-linked-life-token-v1"


def linked_life_nodes(*, node_id, line, material_line, span, capability_registry, capability_profile, residuals):
    if material_line not in (_ENTRY, _ACTIVATION) or line != material_line:
        return None
    source = dict(
        node_id=node_id, line=line, span=span, dependencies=LINKED_DEPENDENCIES,
        capability_registry=capability_registry, capability_profile=capability_profile,
        residuals=residuals, reason="Linked entry payment and token sizing require their complete capability closure",
    )
    if material_line == _ENTRY:
        return build_gated_static_node(
            **source, template_id=_ENTRY_TEMPLATE, active_zone="all", event="zone.change",
            handlers=(linked_entry_handler(),),
            mechanics=("cr-614-replacement-effects", "cr-119-life", "cr-607-linked-abilities"),
        )
    from ..abilities import parse_activated_abilities
    from .activated_costs import activated_ability_cost

    ability, = parse_activated_abilities(card_name="this artifact", oracle_text=material_line)
    return build_gated_activated_node(
        **source, template_id=_TOKEN_TEMPLATE, cost=activated_ability_cost(ability),
        effects=(linked_token_effect(),),
        mechanics=("cr-602-activating-activated-abilities", "cr-607-linked-abilities", "cr-111-tokens"),
    )


def linked_life_face_nodes(face):
    """Keep both linked clauses on one face, in source order, or withhold both."""
    from .entry_designation_templates import _scope_linked_entry_pair

    choices = [node for node in face.nodes if node.template_id == _ENTRY_TEMPLATE]
    readers = [node for node in face.nodes if node.template_id == _TOKEN_TEMPLATE]
    return _scope_linked_entry_pair(
        face, choices, readers,
        complete=(len(readers) == 1 and face.oracle_text == _ENTRY + "\n" + _ACTIVATION
                  and list(face.nodes) == choices + readers),
        reason="Linked life payment requires the exact same-face token activation",
        blocker="incomplete linked entry payment",
    )


def entry_pay_life_counters_node(
    *, node_id, line, material_line, span, capability_registry, capability_profile, residuals,
):
    if material_line in (_ENTRY, _ACTIVATION):
        return linked_life_nodes(
            node_id=node_id, line=line, material_line=material_line, span=span,
            capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals,
        )
    if not matches_clause(material_line):
        return None
    return build_gated_triggered_node(
        node_id=node_id, line=line, span=span, dependencies=DEPENDENCIES,
        capability_registry=capability_registry, capability_profile=capability_profile,
        residuals=residuals, event=EVENT, event_condition=EVENT_CONDITION,
        reason="Entry pay-life-equal-power counters requires optional choice, life payment, and counter placement",
        template_id=TEMPLATE, effects=(instruction(),),
        mechanics=(
            "cr-603-handling-triggered-abilities",
            "fixed-optional-effect-choice",
            "cr-119-life",
            "cr-122-counters",
        ),
    )
