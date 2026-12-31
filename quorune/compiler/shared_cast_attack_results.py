"""Bind one printed result to a spell cast and a battlefield event."""

from dataclasses import replace

from ..optional_target_result_model import OPTIONAL_TARGET_RESULT_MECHANIC
from .cycle_or_discard_bindings import cycle_and_death_trigger_nodes
from .optional_target_result_templates import OPTIONAL_NONLAND_POWERSTONE_ORACLE


_PREFIX = "When you cast this spell and whenever this creature attacks, "
_RESULT = OPTIONAL_NONLAND_POWERSTONE_ORACLE
_CAST_AND_DEATH = "When you cast this spell and when this creature dies, "
_SPAWN = 'create a 0/1 colorless Eldrazi Spawn creature token with "Sacrifice this token: Add {C}."'


def cast_and_death_token_nodes(*, material_line, printed_card_types, **arguments):
    """Share a single printed token ability between two independent source events."""
    if "creature" not in printed_card_types or not material_line.startswith(_CAST_AND_DEATH):
        return None
    result = material_line.removeprefix(_CAST_AND_DEATH)
    if result != _SPAWN:
        return None
    from .typed_token_ability_nodes import typed_token_ability_nodes

    branches = []
    for prefix, event, zone in (
        ("When you cast this spell, ", "spell.cast", "stack"),
        ("When this creature dies, ", "creature.dies.self", "battlefield"),
    ):
        # Only the material text differs. Both subscriptions own the same
        # printed span, so the quoted ability must have one common identity.
        nodes = typed_token_ability_nodes(
            material_line=prefix + result, printed_card_types=printed_card_types, **arguments,
        )
        if nodes is None or len(nodes) != 2:
            return None
        parent, child = nodes
        if (not parent.exact or not child.exact or child.kind != "granted_mana_ability"
                or (parent.event, parent.active_zone) != (event, zone)
                or parent.target_schema is not None or len(parent.effects) != 1
                or parent.effects[0].get("op") != "create_token"):
            return None
        branches.append((parent, child))
    (cast, grant), (death, death_grant) = branches
    if grant != death_grant or cast.effects != death.effects:
        return None
    return cast, replace(death, node_id=f"{death.node_id}:active-zone:battlefield"), grant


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
