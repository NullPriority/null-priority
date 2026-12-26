"""Source-spanned lowering for a hit by this creature or another of its kind."""

from __future__ import annotations

import re

from .gated_node import build_gated_triggered_node
from .oracle_source_text import without_ability_word_label
from .token_templates import fixed_token_creation_effect_template
from ..rules.tribal_combat_hit_triggers import (
    DEPENDENCIES, TEMPLATE, combat_hit_condition, fixed_result,
)
from ..util import stable_json


_HIT = re.compile(
    r"Whenever this creature or another Tyranid you control deals combat damage to a player, "
    r"(?P<result>create a 1/1 blue Tyranid Gargoyle creature token with flying\.)",
    re.IGNORECASE,
)


def trigger_node(*, node_id, line, material_line, span, capability_registry, capability_profile, residuals):
    """One trigger per dealer and player, never one per point or batch."""
    body = without_ability_word_label(" ".join(material_line.split()))
    match = _HIT.fullmatch(body or "")
    if not match:
        return None
    token = fixed_token_creation_effect_template(match["result"])
    if token is None or stable_json(token.effect) != stable_json(fixed_result()):
        return None
    return build_gated_triggered_node(
        node_id=node_id, line=line, span=span, residuals=residuals,
        capability_registry=capability_registry, capability_profile=capability_profile,
        dependencies=DEPENDENCIES, template_id=TEMPLATE, event="damage.dealt",
        event_condition=combat_hit_condition(), effects=(token.effect,),
        mechanics=("cr-603-handling-triggered-abilities", "cr-120-damage", *token.mechanics),
        reason="Individual combat hits require their current source, dealer subtype and exact flying token",
    )
