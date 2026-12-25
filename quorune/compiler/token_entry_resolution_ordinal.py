"""Lower the first three results of one token-entry ability."""

from ..rules.token_entry_resolution_ordinal import CONDITION, DEPENDENCIES, TEMPLATE, instruction
from .gated_node import build_gated_triggered_node


_CLAUSE = (
    "whenever a token you control enters, you gain 1 life if this is the first time this ability has resolved this turn. "
    "if it's the second time, draw a card. if it's the third time, put a +1/+1 counter on each creature you control."
)


def token_entry_ordinal_node(*, node_id, line, material_line, span, capability_registry, capability_profile, residuals):
    if " ".join(material_line.casefold().replace("’", "'").split()) != _CLAUSE:
        return None
    return build_gated_triggered_node(
        node_id=node_id, line=line, span=span, dependencies=DEPENDENCIES,
        capability_registry=capability_registry, capability_profile=capability_profile,
        residuals=residuals, event="permanent.enter",
        reason="Token entry requires its committed ability-resolution ordinal and three fixed results",
        template_id=TEMPLATE, effects=(instruction(),), event_condition=CONDITION,
        mechanics=("cr-603-handling-triggered-abilities",),
    )
