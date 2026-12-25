"""Recognize a complete graveyard Aura return bound to a creature's entry."""

from . import regex_working_set as re
from ..rules.graveyard_aura_entry import (
    GRAVEYARD_AURA_ENTRY_CAPABILITIES, GRAVEYARD_AURA_ENTRY_TEMPLATE,
    graveyard_aura_entry_condition, optional_graveyard_aura_entry,
)
from .gated_node import build_gated_triggered_node


_AURA_ENTRY = re.compile(
    r"When(?:ever)? a creature with mana value (?P<minimum>[1-9][0-9]*) or greater enters, "
    r"you may return this card from your graveyard to the battlefield attached to that creature\.?$",
    re.I,
)


def graveyard_aura_entry_node(*, node_id, line, material_line, span, type_line,
                             capability_registry, capability_profile, residuals):
    match = _AURA_ENTRY.fullmatch(material_line)
    if match is None or re.fullmatch(r"(?:Legendary )?Enchantment — Aura", type_line, re.I) is None:
        return None
    return build_gated_triggered_node(
        node_id=node_id, line=line, span=span, dependencies=GRAVEYARD_AURA_ENTRY_CAPABILITIES,
        capability_registry=capability_registry, capability_profile=capability_profile, residuals=residuals,
        event='permanent.enter',
        reason='Event-bound Aura entry requires the closed optional source movement and attachment owners',
        template_id=GRAVEYARD_AURA_ENTRY_TEMPLATE, effects=(optional_graveyard_aura_entry(),),
        active_zone='graveyard', event_condition=graveyard_aura_entry_condition(int(match['minimum'])),
        runtime_coverage=(), closure_is_not_none=True,
    )
