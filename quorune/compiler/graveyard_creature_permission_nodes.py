"""Close the retained graveyard permission and the original-entry haste trigger."""

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..rules import nonhand_cast_entry_haste as haste, resolved_graveyard_creature_cast as graveyard
from .gated_node import build_gated_triggered_node


def once_discard_graveyard_creature_template(ability, text):
    body = " ".join(text.casefold().split()).removesuffix(" activate only once each turn.")
    if (body != "you may cast a creature spell from your graveyard this turn."
            or not graveyard.exact_discard_activation(ability)):
        return None
    return graveyard.TEMPLATE, (graveyard.one_creature_cast_effect(),), None, (graveyard.MECHANIC,)


def nonhand_cast_entry_haste_node(*, node_id, line, material_line, span, capability_registry,
                                  capability_profile, residuals):
    normalized = " ".join(material_line.casefold().replace("’", "'").split())
    if normalized != ("whenever a nontoken creature you control enters, "
                       "if you didn't cast it from your hand, it gains haste until your next turn."):
        return None
    return build_gated_triggered_node(
        node_id=node_id, line=line, span=span, dependencies=haste.DEPS,
        capability_registry=capability_registry, capability_profile=capability_profile,
        residuals=residuals, event="permanent.enter",
        reason="The entry haste needs the committed cast receipt and ordinary continuous owner",
        template_id=haste.TEMPLATE, event_condition=haste.entry_haste_condition(),
        effects=(haste.entry_haste_effect(),),
        runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE, "intervening_condition", haste.COVERAGE),
        mechanics=("cr-603-handling-triggered-abilities", "cr-611-continuous-effects", "haste"),
    )
