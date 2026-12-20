"""Closed branches for an entering controlled creature result and a typed death return."""

from collections.abc import Mapping

from ..event_card_return import event_battlefield_return_effect
from ..replacement.immutable import FrozenMap
from .effect_shape_walkers import contains_nested_key


CREATURE_ENTRY_PUMP_CAPABILITY = "resolution.event_object.other_controlled_creature_pump"
CREATURE_ENTRY_PUMP_MECHANIC = "other-controlled-creature-entry-pump"
DEATH_ENCHANTMENT_RETURN_CAPABILITY = "zone.return.death_as_enchantment"
DEATH_ENCHANTMENT_RETURN_MECHANIC = "death-return-as-enchantment"
DEATH_ENCHANTMENT_RETURN_FIELD = "death_enchantment_return_version"
CREATURE_ENTRY_PUMP_VARIANT = "other_controlled_creature_entry_pump"

NONHAND_ENTRY_PUMP_VARIANT = "source_or_controlled_creature_cast_from_nonhand_entry"
NONHAND_ENTRY_PUMP_CAPABILITY = "trigger.condition.cast_from_nonhand_entry"
NONHAND_ENTRY_PUMP_CONDITION = "entrant_cast_by_controller_from_nonhand"
NONHAND_ENTRY_PUMP_COVERAGE = "cast_from_nonhand_entry_intervening"
DEATH_ENCHANTMENT_RETURN_VARIANT = "source_creature_death_enchantment_return"


def creature_entry_pump_condition():
    return {"all": [
        {"field": "controller", "op": "eq", "value": "$source.controller"},
        {"field": "card", "op": "ne", "value": "$source.ref"},
    ]}


def creature_entry_pump_self_or_other_condition():
    return {"any": [
        {"field": "card", "op": "eq", "value": "$source.ref"},
        {"all": [
            {"field": "types", "op": "contains_any", "value": ["creature"]},
            {"field": "controller", "op": "eq", "value": "$source.controller"},
            {"field": "card", "op": "ne", "value": "$source.ref"},
        ]},
    ]}


def creature_entry_pump_controlled_condition():
    return {"field": "controller", "op": "eq", "value": "$source.controller"}


def nonhand_entry_pump_condition():
    return {"all": [
        {"any": [
            {"field": "card", "op": "eq", "value": "$source.ref"},
            {"all": [
                {"field": "types", "op": "contains_any", "value": ["creature"]},
                {"field": "controller", "op": "eq", "value": "$source.controller"},
            ]},
        ]},
        {"field": NONHAND_ENTRY_PUMP_CONDITION, "op": "eq", "value": True},
    ]}


def creature_entry_pump_effect(power, *, toughness: int = 0, haste: bool = True):
    if (type(power) is not int or type(toughness) is not int or type(haste) is not bool
            or power < 0 or toughness < 0 or (power == 0 and toughness == 0)):
        raise ValueError("An entered creature needs a fixed nonnegative stat bonus")
    return {"op": "apply_source_characteristics_until_end_of_turn",
            "card": "$event.entry_object", "power": power, "toughness": toughness,
            "keywords": ["Haste"] if haste else [], "set_card_types": None, "set_subtypes": None,
            "set_colors": None, "base_power": None, "base_toughness": None}


def death_enchantment_return_effect():
    return {**event_battlefield_return_effect(tapped=False), DEATH_ENCHANTMENT_RETURN_FIELD: 1}


def death_enchantment_return_capabilities(effects, target_schema):
    if target_schema is not None or len(effects) != 1:
        return ()
    effect, = effects
    if (type(effect.get(DEATH_ENCHANTMENT_RETURN_FIELD)) is not int
            or FrozenMap({key: value for key, value in effect.items() if key != "_replacement_selections"})
        != FrozenMap(death_enchantment_return_effect())):
        return ()
    return (DEATH_ENCHANTMENT_RETURN_CAPABILITY, "zone.return.fixed_event_battlefield",
            "trigger.event.normalized_zone_change", "trigger.effect.fixed_event",
            "trigger.placement.apnap", "zone.change.destination_replacement")


def creature_entry_pump_node_capabilities(*, effects, target_schema, mechanic_ids):
    if target_schema is not None or len(effects) != 1 or CREATURE_ENTRY_PUMP_MECHANIC not in mechanic_ids:
        return ()
    effect, = effects
    keywords = effect.get("keywords")
    if keywords in (["Haste"], ("Haste",)):
        haste = True
    elif keywords in ([], ()):
        haste = False
    else:
        return ()
    try:
        expected = creature_entry_pump_effect(effect.get("power"), toughness=effect.get("toughness"), haste=haste)
    except ValueError:
        return ()
    if FrozenMap(effect) != FrozenMap(expected):
        return ()
    base = (
        CREATURE_ENTRY_PUMP_CAPABILITY, "resolution.event_object.fixed_result",
        "continuous.resolution.fixed_characteristics_until_end_of_turn",
        "trigger.event.normalized_zone_change", "trigger.placement.apnap",
    )
    return (*base, "combat.attack.haste", "activation.tap_untap_cost.haste") if haste else base


def creature_entry_pump_runtime_dependencies(program):
    from .nonhand_cast_entry_haste import CAPABILITY as ENTRY_HASTE_CAPABILITY

    if CREATURE_ENTRY_PUMP_CAPABILITY not in program.capability_dependencies and (
        ENTRY_HASTE_CAPABILITY in program.capability_dependencies
        or program.event not in {"creature.enter", "permanent.enter"} or not any(
            effect.get("op") == "apply_source_characteristics_until_end_of_turn"
            and effect.get("card") == "$event.entry_object"
            and "original_nonhand_entry_haste" not in effect
            for effect in program.effects
        )
    ):
        return ()
    dependencies = creature_entry_pump_node_capabilities(
        effects=program.effects, target_schema=program.target_schema, mechanic_ids=program.coverage,
    )
    nonhand = (NONHAND_ENTRY_PUMP_CAPABILITY in program.capability_dependencies
               or NONHAND_ENTRY_PUMP_COVERAGE in program.coverage)
    if nonhand:
        allowed_pairs = {("permanent.enter", FrozenMap(nonhand_entry_pump_condition()))}
    else:
        allowed_pairs = {
            ("creature.enter", FrozenMap(creature_entry_pump_condition())),
            ("creature.enter", FrozenMap(creature_entry_pump_controlled_condition())),
            ("permanent.enter", FrozenMap(creature_entry_pump_self_or_other_condition())),
        }
    if (not dependencies or program.active_zone != "battlefield"
            or (program.event, FrozenMap(program.event_condition or {})) not in allowed_pairs
            or program.handlers or program.cost_schema is not None):
        raise ValueError("The entering-creature pump requires its exact occurrence and condition")
    if nonhand:
        if not {"intervening_condition", NONHAND_ENTRY_PUMP_COVERAGE} <= set(program.coverage):
            raise ValueError("A nonhand cast entry must recheck the original cast on resolution")
        return (*dependencies, NONHAND_ENTRY_PUMP_CAPABILITY, "trigger.condition.source_entry_cast")
    return dependencies


def death_enchantment_return_runtime_dependencies(program):
    if (DEATH_ENCHANTMENT_RETURN_CAPABILITY not in program.capability_dependencies
            and not contains_nested_key((program.effects, program.handlers), DEATH_ENCHANTMENT_RETURN_FIELD)):
        return ()
    required = death_enchantment_return_capabilities(program.effects, program.target_schema)
    if (not required or (program.event, program.active_zone) != ("creature.dies.self", "battlefield")
            or program.handlers or program.cost_schema is not None or program.event_condition is not None):
        raise ValueError("The return must bind to its original actual creature death")
    return required

def verify_enchantment_return_origin(host, item, effect):
    from ..errors import GameRuleError

    program = host.semantics.get(item.semantic_key) if item.semantic_key else None
    context = item.context.get("event_context", item.context)
    expected = death_enchantment_return_effect()
    actual = FrozenMap({key: value for key, value in effect.items() if key != "_replacement_selections"})
    selections = effect.get("_replacement_selections")
    if isinstance(selections, (list, tuple)) and selections:
        expected = host._semantic_value(expected, item)
    if (
        actual != FrozenMap(expected)
        or item.kind != "triggered_ability" or item.context.get("currently_resolving") is not True
        or program is None or not host.semantic_program_is_current_trusted(program)
        or not death_enchantment_return_runtime_dependencies(program)
        or "creature" not in context.get("types", ()) or context.get("to") != "graveyard"
    ):
        raise GameRuleError("Enchantment-only return requires its committed creature death")
