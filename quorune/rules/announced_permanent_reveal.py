"""Closed announced-X public reveal and its library/zone transaction dependencies."""

from collections.abc import Mapping

from ..query_effect_amount_model import CastXAmountSpec, DECLARED_AMOUNT_CAPABILITY
from ..replacement.immutable import FrozenMap

OPERATION = "announced_revealed_permanents"
MECHANIC = "announced-revealed-permanent-set"
CAPABILITY = "library.reveal.announced_permanent_set"
SELF_CAST_VERSION = 2
SELF_CAST_NONLAND_VERSION = 3
SELF_CAST_CAPABILITY = "library.reveal.original_cast_x_single_entry_shuffle"
SELF_CAST_MECHANIC = "original-cast-x-library-entry-shuffle"
SELF_CAST_TEMPLATE = "original-cast-x-library-entry-shuffle-v2"
SELF_CAST_NONLAND_TEMPLATE = "original-cast-x-nonland-library-entry-shuffle-v3"
CAST_RECEIPT = "original_cast_x_library_reveal"
PERMANENT_TYPES = frozenset(("artifact", "battle", "creature", "enchantment", "land", "planeswalker"))
DEPENDENCIES = (
    CAPABILITY, DECLARED_AMOUNT_CAPABILITY, "library.select.fixed_controller",
    "zone.change.destination_replacement", "zone.graveyard.ordered_simultaneous_arrival",
    "attachment.aura.simple_object", "attachment.aura.typed_restriction",
)
SELF_CAST_DEPENDENCIES = (
    SELF_CAST_CAPABILITY, DECLARED_AMOUNT_CAPABILITY, "library.select.fixed_controller",
    "library.select.battlefield_controller", "library.shuffle.fixed_controller",
    "zone.change.destination_replacement", "attachment.aura.simple_object", "attachment.aura.typed_restriction",
    "trigger.event.normalized_spell_cast", "trigger.placement.apnap",
)


def announced_permanent_reveal_effect():
    return {"op": OPERATION, "schema_version": 1, "player": "$controller", "amount": CastXAmountSpec().to_dict()}


def self_cast_reveal_effect(quality):
    if type(quality) is not str or quality != "permanent" and quality not in PERMANENT_TYPES:
        raise ValueError("The reveal requires a represented permanent card type")
    return {**announced_permanent_reveal_effect(), "schema_version": SELF_CAST_VERSION, "quality": quality}


def self_cast_nonland_reveal_effect():
    from .library_selection_capability_shapes import NONLAND_PERMANENT_LIBRARY_QUERY

    return {**announced_permanent_reveal_effect(), "schema_version": SELF_CAST_NONLAND_VERSION,
            "quality": NONLAND_PERMANENT_LIBRARY_QUERY.to_dict()}


def uses_self_cast_reveal(effect):
    return (isinstance(effect, Mapping) and effect.get("op") == OPERATION
            and (effect.get("schema_version") in (SELF_CAST_VERSION, SELF_CAST_NONLAND_VERSION)
                 or "quality" in effect))


def validate_announced_permanent_reveal(effect, *, actor=None):
    if not isinstance(effect, Mapping):
        raise ValueError("An announced permanent reveal requires a closed instruction")
    if uses_self_cast_reveal(effect):
        expected = (self_cast_nonland_reveal_effect() if effect.get("schema_version") == SELF_CAST_NONLAND_VERSION
                    else self_cast_reveal_effect(effect.get("quality")))
        if actor is not None:
            amount = effect.get("amount")
            if type(amount) is not int or amount < 0:
                raise ValueError("A self-cast reveal requires its authenticated nonnegative X")
            expected.update(player=actor, amount=amount)
        if type(effect.get("schema_version")) is not int or FrozenMap(effect) != FrozenMap(expected):
            raise ValueError("A self-cast reveal requires its closed original instruction")
        return
    if actor is None:
        if FrozenMap(effect) != FrozenMap(announced_permanent_reveal_effect()):
            raise ValueError("An announced permanent reveal requires the original locked X")
        return
    if (set(effect) != {"op", "schema_version", "player", "amount"} or effect.get("op") != OPERATION
            or type(effect.get("schema_version")) is not int or effect["schema_version"] != 1
            or effect.get("player") != actor or type(effect.get("amount")) is not int or effect["amount"] < 0):
        raise ValueError("An announced permanent reveal requires its original player and resolved nonnegative X")


def announced_permanent_reveal_node_capabilities(*, effects, target_schema, mechanic_ids):
    if target_schema is not None or len(effects) != 1:
        return ()
    effect, = effects
    self_cast = uses_self_cast_reveal(effect)
    if (SELF_CAST_MECHANIC if self_cast else MECHANIC) not in mechanic_ids:
        return ()
    try:
        validate_announced_permanent_reveal(effect)
    except (TypeError, ValueError):
        return ()
    return SELF_CAST_DEPENDENCIES if self_cast else DEPENDENCIES


def announced_permanent_reveal_payload_dependencies(effect):
    if effect.get("op") != OPERATION:
        return ()
    validate_announced_permanent_reveal(effect)
    return SELF_CAST_DEPENDENCIES if uses_self_cast_reveal(effect) else DEPENDENCIES


def self_cast_reveal_runtime_dependencies(program):
    from .discover_capability_shapes import original_source_cast_condition
    from .effect_shape_walkers import nested_effects

    scopes = (program.effects, program.handlers, program.target_schema, program.cost_schema)
    if not any(uses_self_cast_reveal(effect) for effect in nested_effects(scopes)):
        return ()
    if ((program.event, program.active_zone) != ("spell.cast", "stack")
            or not program.ability_id.startswith("trigger:")
            or FrozenMap(program.event_condition or {}) != original_source_cast_condition()
            or program.handlers or program.cost_schema is not None or program.target_schema is not None
            or program.destination is not None or program.trigger_limit is not None
            or len(program.effects) != 1 or not uses_self_cast_reveal(program.effects[0])
            or SELF_CAST_MECHANIC not in program.coverage):
        raise ValueError("A self-cast reveal requires its original single untargeted trigger")
    validate_announced_permanent_reveal(program.effects[0])
    return SELF_CAST_DEPENDENCIES


def capture_self_cast_reveal(host, source, program, event, context):
    from .cast_x_half_life_draw import original_self_cast_stack_item
    from .spell_cast_events import SpellCastEvent

    if SELF_CAST_CAPABILITY not in program.capability_dependencies:
        return None
    if not self_cast_reveal_runtime_dependencies(program):
        raise ValueError("Self-cast reveal authority requires its exact owned result")
    cast = SpellCastEvent.from_context(context)
    item = original_self_cast_stack_item(host, source, event, context)
    if (type(item.x_value) is not int or item.x_value < 0 or cast.has_x_cost is not True
            or not source.is_card_object or cast.physical_card is False):
        raise ValueError("The original spell has no authenticated X for this reveal")
    return {"cast": cast.to_context(), "amount": item.x_value}


def require_self_cast_reveal_choice(host, item, actor, effect):
    from .spell_cast_events import SpellCastEvent

    self_cast = uses_self_cast_reveal(effect)
    item_receipt = item is not None and CAST_RECEIPT in item.context
    other_announced_reveal = item is not None and effect.get("op") == OPERATION
    if not self_cast and not item_receipt and not other_announced_reveal:
        return
    program = host.semantics.get(item.semantic_key) if item is not None and item.semantic_key else None
    if (not self_cast and not item_receipt
            and (program is None or not self_cast_reveal_runtime_dependencies(program))):
        return
    if (not self_cast or item is None or program is None or item.kind != "triggered_ability" or item.controller != actor
            or item.context.get("event") != "spell.cast" or item.context.get("currently_resolving") is not True
            or SELF_CAST_CAPABILITY not in program.capability_dependencies
            or not host.semantic_program_is_current_trusted(program)
            or not self_cast_reveal_runtime_dependencies(program)):
        raise ValueError("Self-cast reveal requires its owned resolving trigger")
    raw = item.context.get(CAST_RECEIPT)
    if not isinstance(raw, Mapping) or set(raw) != {"cast", "amount"}:
        raise ValueError("Self-cast reveal has no original cast receipt")
    cast = SpellCastEvent.from_context(raw["cast"])
    amount = raw["amount"]
    original = program.effects[0]
    if (cast.has_x_cost is not True or cast.physical_card is False or cast.controller != actor
            or cast.object_id != item.source_object_id
            or cast.logical_object_id != item.context.get("source_logical_object_id")
            or (cast.stack_ref, cast.card_ref, cast.logical_object_id) != (
                item.context.get("stack"), item.context.get("card"), item.context.get("logical_object_id"))
            or type(amount) is not int or amount < 0 or type(item.x_value) is not int or amount != item.x_value
            or type(effect.get("amount")) is not int or effect["amount"] != amount
            or type(effect.get("schema_version")) is not int or effect["schema_version"] != original["schema_version"]
            or FrozenMap({"quality": effect.get("quality")}) != FrozenMap({"quality": original["quality"]})):
        raise ValueError("Self-cast reveal lost its authenticated amount or its original source")


def is_closed_announced_permanent_reveal_program(program):
    required = announced_permanent_reveal_node_capabilities(
        effects=program.effects, target_schema=program.target_schema, mechanic_ids=program.coverage,
    )
    return ((program.event, program.active_zone) == ("resolve", "stack")
            and not any(uses_self_cast_reveal(effect) for effect in program.effects)
            and bool(required) and set(required).issubset(program.capability_dependencies))
