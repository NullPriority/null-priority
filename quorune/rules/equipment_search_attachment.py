"""A private Equipment search followed by attachment to a controlled creature."""

from collections.abc import Mapping

from ..library_order_model import SHUFFLE_CAPABILITY
from ..replacement.immutable import FrozenMap, thaw_value
from .attachment_actions import FIXED_SOURCE_ATTACHMENT_CAPABILITY, equipment_attachment_is_legal


CAPABILITY = "library.search.fixed_counted"
DEPENDENCIES = (
    CAPABILITY, "zone.change.destination_replacement", FIXED_SOURCE_ATTACHMENT_CAPABILITY, SHUFFLE_CAPABILITY,
)
MECHANIC = "equipment-search-attachment"
TEMPLATE = "equipment-search-attachment-v1"
OPERATION = "search_equipment_and_attach"
PRICE = "{1}{W}, {T}"
BODY = (
    "Search your library for an Equipment card, put it onto the battlefield, "
    "attach it to a creature you control, then shuffle."
)


def search_effect():
    return {"op": OPERATION, "schema_version": 1, "phase": "search"}


def is_equipment_search(effect):
    return effect.get("op") == OPERATION and effect.get("phase") == "search"


def template(ability):
    if (ability.cost_text != PRICE or " ".join(ability.effect_text.split()) != BODY
            or ability.zones != ("battlefield",) or ability.mana_ability or ability.sorcery_speed
            or ability.activation_conditions or ability.activation_limit is not None):
        return None
    return TEMPLATE, (search_effect(),), None, (MECHANIC,)


def node_capabilities(*, effects, target_schema, mechanic_ids):
    if (MECHANIC not in mechanic_ids or target_schema is not None or len(effects) != 1
            or type(effects[0].get("schema_version")) is not int
            or FrozenMap(effects[0]) != FrozenMap(search_effect())):
        return ()
    return DEPENDENCIES


def valid_shape(effects, schema, cost, zone):
    if zone != "battlefield" or not isinstance(cost, Mapping):
        return False
    return bool(
        node_capabilities(effects=effects, target_schema=schema, mechanic_ids=(MECHANIC,))
        and cost.get("text") == PRICE and cost.get("tap_source") is True
        and not cost.get("uncompiled_costs")
    )


def program_dependencies(program):
    if (MECHANIC not in program.coverage and program.provenance.get("template_id") != TEMPLATE
            and not any(effect.get("op") == OPERATION for effect in program.effects)):
        return ()
    from ..compiler.activated_costs import activated_ability_cost, parse_compiled_activation_line
    from ..semantic_runtime.activated_abilities import activated_abilities_from_descriptors

    abilities = activated_abilities_from_descriptors(program.handlers)
    if (program.event != "activate" or program.provenance.get("template_id") != TEMPLATE
            or program.event_condition is not None or program.trigger_limit is not None
            or len(abilities) != 1 or len(program.handlers) != 1
            or not valid_shape(program.effects, program.target_schema, program.cost_schema, program.active_zone)):
        raise ValueError("Equipment search requires its untargeted battlefield activation")
    ability, = abilities
    originals, _ = parse_compiled_activation_line(PRICE + ": " + BODY, card_name="Source", keywords=())
    original, = originals
    if (not ability.compiled_cost or ability.builtin_semantic_key != program.key
            or ability.target_schema is not None or template(ability) is None
            or activated_ability_cost(ability) != activated_ability_cost(original)
            or activated_ability_cost(ability) != thaw_value(program.cost_schema)):
        raise ValueError("Equipment search changed its cost, timing or controlled-recipient requirement")
    return DEPENDENCIES


def is_closed_equipment_search_attachment_program(program):
    from .rdup_4_common import is_closed_redirection_program

    return is_closed_redirection_program(program, program_dependencies)


def eligible_recipients(host, actor, effect):
    """Use the committed entry, never a same-ref permanent that left and returned."""
    equipment = host.state.cards.get(effect.get("object_id"))
    if (equipment is None or equipment.zone != "battlefield" or equipment.ref != effect.get("equipment")
            or equipment.logical_object_id != effect.get("incarnation")):
        return ()
    return tuple(sorted(
        card.ref for card in host.state.cards.values()
        if card.zone == "battlefield" and card.controller == actor
        and equipment_attachment_is_legal(host, equipment, card)
    ))
