"""Bind a single printed result to its source's distinct cast and attack events."""

from ..optional_target_result_model import OPTIONAL_TARGET_RESULT_MECHANIC
from .cycle_or_discard_bindings import cycle_and_death_trigger_nodes
from .optional_target_result_templates import OPTIONAL_NONLAND_POWERSTONE_ORACLE


_PREFIX = "When you cast this spell and whenever this creature attacks, "
_RESULT = OPTIONAL_NONLAND_POWERSTONE_ORACLE


def split_zone_trigger_nodes(
    *, node_id, line, material_line, span, source_name, printed_card_types, effect_template, trigger_node,
    trusted_mechanics, capability_registry, capability_profile,
):
    """Lower an exact source phrase that operates in more than one active zone."""
    text = " ".join(material_line.split())
    if "creature" not in printed_card_types or text.casefold() != (_PREFIX + _RESULT).casefold():
        return cycle_and_death_trigger_nodes(
            node_id=node_id, line=line, material_line=material_line, span=span, source_name=source_name,
            printed_card_types=printed_card_types, effect_template=effect_template, trigger_node=trigger_node,
            trusted_mechanics=trusted_mechanics, capability_registry=capability_registry, capability_profile=capability_profile,
        )

    from .fixed_counter_trigger_nodes import fixed_typed_event_effect_trigger_node

    nodes = []
    for suffix, phrase, event, zone in (
        ("cast", "When you cast this spell, ", "spell.cast", "stack"),
        ("attack", "Whenever this creature attacks, ", "creature.attacks", "battlefield"),
    ):
        node = fixed_typed_event_effect_trigger_node(
            node_id=f"{node_id}:cast-and-attack:{suffix}", line=line, material_line=phrase + _RESULT, span=span,
            card_name=source_name, trusted_mechanics=trusted_mechanics, capability_registry=capability_registry,
            capability_profile=capability_profile, residuals=[], effect_template=effect_template,
        )
        if (node is None or not node.exact or (node.event, node.active_zone) != (event, zone)
                or OPTIONAL_TARGET_RESULT_MECHANIC not in node.mechanics):
            return None
        nodes.append(node)
    cast, attack = nodes
    if (cast.effects, cast.target_schema) != (attack.effects, attack.target_schema):
        return None
    return cast, attack
