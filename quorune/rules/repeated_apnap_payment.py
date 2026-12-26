"""Closed opponent payment rounds from a spell or a loyalty result."""

from collections.abc import Mapping

from ..replacement.immutable import FrozenMap, thaw_value
from .effect_shape_walkers import nested_effects
from .spell_closure_common import is_unconditional_direct_spell_program


FIELD = "repeated_apnap_payment"
MECHANIC = "announced-x-mixed-apnap-payment"
CAPABILITY = "choice.apnap.repeated_mixed_payment"
FIXED_DISCARD_VERSION = 2
FIXED_DISCARD_MECHANIC = "loyalty-fixed-discard-apnap-payment"
FIXED_DISCARD_CAPABILITY = "choice.apnap.repeated_loyalty_discard_payment"
TARGETED_MIXED_VERSION = 3
TARGETED_MIXED_MECHANIC = "targeted-mixed-payment-or-life"
TARGETED_MIXED_CAPABILITY = "choice.affected_player.targeted_mixed_payment_or_life"
TARGETED_MIXED_TARGET = {"zones": ["player"], "categories": ["player"], "count": 1, "player_relation": "any"}
TARGETED_MIXED_REQUIREMENTS = (
    TARGETED_MIXED_CAPABILITY, "choice.apnap.optional_object_payment_or_life_loss",
    "target.revalidate_resolution", "choice.affected_player.fixed_sacrifice",
    "choice.affected_player.fixed_discard", "life.change.effect", "zone.change.destination_replacement",
)
REQUIREMENTS = (
    CAPABILITY, "choice.apnap.optional_object_payment_or_life_loss",
    "life.change.effect", "zone.change.destination_replacement",
)
FIXED_DISCARD_REQUIREMENTS = (
    FIXED_DISCARD_CAPABILITY, "choice.apnap.optional_object_payment_or_life_loss",
    "life.change.effect", "zone.change.destination_replacement",
)


def is_plain_loyalty_removal(cost):
    if not isinstance(cost, Mapping):
        return False
    delta = cost.get("loyalty_delta")
    if type(delta) is not int or delta >= 0 or cost.get("text") not in (str(delta), f"−{-delta}"):
        return False
    flags = ("tap_source", "untap_source", "discard_source", "sacrifice_source", "exile_source")
    quantities = ("life_payment", "energy_payment")
    expected = {
        "text": cost["text"], "mana": dict.fromkeys(("GENERIC", *"WUBRGC"), 0),
        "complex_symbols": [], "loyalty_delta": delta,
        "source_counter_removal_cost": None, "choices": [], "uncompiled_costs": [],
        **dict.fromkeys(flags, False), **dict.fromkeys(quantities, 0),
    }
    return (FrozenMap(cost) == FrozenMap(expected) and all(cost[key] is False for key in flags)
            and all(type(cost[key]) is int for key in quantities)
            and all(type(amount) is int for amount in cost["mana"].values()))


def is_plain_loyalty_removal_program(program):
    from ..compiler.activated_costs import activated_ability_cost
    from ..semantic_runtime.activated_abilities import activated_abilities_from_descriptors

    if ((program.event, program.active_zone) != ("activate", "battlefield")
            or program.target_schema is not None or program.event_condition is not None
            or program.trigger_limit is not None or len(program.handlers) != 1
            or not is_plain_loyalty_removal(program.cost_schema)):
        return False
    abilities = activated_abilities_from_descriptors(program.handlers)
    if len(abilities) != 1:
        return False
    ability, = abilities
    return (program.ability_id == f"ability:{ability.ability_id}" and ability.builtin_semantic_key == program.key
            and ability.zones == ("battlefield",) and not ability.mana_ability and not ability.sorcery_speed
            and not ability.activation_conditions and ability.target_schema is None
            and activated_ability_cost(ability) == thaw_value(program.cost_schema))


def payment_round_effect(loss):
    if type(loss) is not int or loss <= 0:
        raise ValueError("An APNAP payment round requires positive life loss")
    return {"op": "choose_cards_apnap", FIELD: 1, "declined_life_loss": loss}


def fixed_discard_round_effect(loss, rounds):
    if type(rounds) is not int or not 2 <= rounds <= 20:
        raise ValueError("A fixed discard payment requires two to twenty rounds")
    return {**payment_round_effect(loss), FIELD: FIXED_DISCARD_VERSION, "fixed_rounds": rounds}


def targeted_mixed_payment_effect(loss):
    return {**payment_round_effect(loss), FIELD: TARGETED_MIXED_VERSION}


def _closed_tap_cost(cost):
    from .linked_loyalty_exile_shapes import _LOYALTY_COST_DEFAULTS

    expected = {**_LOYALTY_COST_DEFAULTS, "text": "{T}", "tap_source": True, "loyalty_delta": None}
    return (isinstance(cost, Mapping) and FrozenMap(cost) == FrozenMap(expected)
            and all(type(cost[key]) is type(expected[key]) for key in expected if type(expected[key]) in (bool, int))
            and all(type(value) is int for value in cost["mana"].values()))


def targeted_mixed_payment_node_capabilities(effects, target_schema, active_zone, cost_schema):
    if (len(effects) != 1 or not is_payment_round(effects[0])
            or effects[0].get(FIELD) != TARGETED_MIXED_VERSION
            or thaw_value(target_schema) != TARGETED_MIXED_TARGET or type(target_schema.get("count")) is not int
            or active_zone != "battlefield" or not _closed_tap_cost(cost_schema)):
        return ()
    try:
        payment_round_descriptor(effects[0])
    except ValueError:
        return ()
    return TARGETED_MIXED_REQUIREMENTS


def targeted_mixed_payment_program_dependencies(program):
    from ..compiler.activated_costs import activated_ability_cost
    from ..semantic_runtime.activated_abilities import activated_abilities_from_descriptors

    required = targeted_mixed_payment_node_capabilities(
        program.effects, program.target_schema, program.active_zone, program.cost_schema,
    )
    if (not required or program.event != "activate" or program.event_condition is not None
            or program.trigger_limit is not None or len(program.handlers) != 1):
        raise ValueError("The targeted unless payment requires its original tap activation")
    abilities = activated_abilities_from_descriptors(program.handlers)
    if len(abilities) != 1:
        raise ValueError("The targeted unless payment lost its native action")
    ability, = abilities
    if (program.ability_id != f"ability:{ability.ability_id}" or ability.builtin_semantic_key != program.key
            or ability.zones != ("battlefield",) or ability.mana_ability or ability.activation_conditions
            or thaw_value(ability.target_schema) != TARGETED_MIXED_TARGET
            or activated_ability_cost(ability) != thaw_value(program.cost_schema)):
        raise ValueError("The targeted unless payment changed its original cost or target")
    return required


def is_payment_round(effect):
    return isinstance(effect, Mapping) and effect.get("op") == "choose_cards_apnap" and FIELD in effect


def payment_round_descriptor(effect):
    version = effect.get(FIELD)
    if type(version) is int and version == 1:
        canonical = payment_round_effect(effect.get("declined_life_loss"))
    elif type(version) is int and version == FIXED_DISCARD_VERSION:
        canonical = fixed_discard_round_effect(effect.get("declined_life_loss"), effect.get("fixed_rounds"))
    elif type(version) is int and version == TARGETED_MIXED_VERSION:
        canonical = targeted_mixed_payment_effect(effect.get("declined_life_loss"))
    else:
        raise ValueError("Repeated payment has an unknown descriptor version")
    if FrozenMap(effect) != FrozenMap(canonical):
        raise ValueError("Repeated payment must preserve its closed descriptor")
    return canonical


def payment_round_payload_dependencies(effect):
    version = payment_round_descriptor(effect)[FIELD]
    return {FIXED_DISCARD_VERSION: FIXED_DISCARD_REQUIREMENTS,
            TARGETED_MIXED_VERSION: TARGETED_MIXED_REQUIREMENTS}.get(version, REQUIREMENTS)


def payment_round_node_capabilities(effects, target_schema, cost_schema, mechanics):
    known_mechanic = MECHANIC in mechanics or FIXED_DISCARD_MECHANIC in mechanics
    if not known_mechanic and not any(is_payment_round(effect) for effect in effects):
        return None
    if target_schema is not None or len(effects) != 1:
        return ()
    try:
        version = payment_round_descriptor(effects[0])[FIELD]
    except ValueError:
        return ()
    if version == FIXED_DISCARD_VERSION:
        return FIXED_DISCARD_REQUIREMENTS if FIXED_DISCARD_MECHANIC in mechanics and is_plain_loyalty_removal(cost_schema) else ()
    if MECHANIC in mechanics and cost_schema is None:
        return REQUIREMENTS
    return ()


def payment_round_program_dependencies(program):
    if (TARGETED_MIXED_CAPABILITY in getattr(program, "capability_dependencies", ())
            or any(effect.get(FIELD) == TARGETED_MIXED_VERSION for effect in nested_effects((program.effects, program.handlers)))):
        return targeted_mixed_payment_program_dependencies(program)
    uses = any(is_payment_round(effect) for effect in nested_effects((program.effects, program.handlers)))
    if not uses and MECHANIC not in program.coverage and FIXED_DISCARD_MECHANIC not in program.coverage:
        return ()
    owned = payment_round_node_capabilities(program.effects, program.target_schema, program.cost_schema, program.coverage)
    if not owned or program.event_condition is not None:
        raise ValueError("Repeated payment requires one complete untargeted instruction")
    event_zone = (program.event, program.active_zone)
    if program.effects[0][FIELD] == FIXED_DISCARD_VERSION:
        if not is_plain_loyalty_removal_program(program):
            raise ValueError("Fixed discard rounds require their original battlefield loyalty ability")
    elif not is_unconditional_direct_spell_program(program, check_cost_schema=False, check_event_condition=False):
        raise ValueError("Announced payment rounds require their original spell resolution")
    return owned
