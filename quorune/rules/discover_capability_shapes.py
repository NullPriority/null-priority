from __future__ import annotations

from collections.abc import Mapping

from ..discover_model import (DISCOVER_OPERATION, DISCOVER_TREASURE_DIFFERENCE_CAPABILITY,
    DISCOVER_TREASURE_DIFFERENCE_VERSION,
    NONLAND_SCAN_MECHANIC, NONLAND_SCAN_OPERATION,
    QUALIFIED_SCAN_MECHANIC, QUALIFIED_SCAN_OPERATION, QUALIFIED_SCAN_TARGET, discover_payload_dependencies)
from ..replacement.immutable import FrozenMap
from .elected_nonland_exile import (
    EACH_NONLAND_EXILE_CAST_SCOPE, ELECTED_NONLAND_EXILE_MECHANIC, ELECTED_NONLAND_EXILE_SCOPE,
    validate_each_nonland_exile_cast_program, validate_elected_nonland_exile_program,
)
from ..land_exile_source_return_model import LAND_EXILE_RETURN_MECHANIC, LAND_EXILE_RETURN_SCOPE
from ..mana_value_exile_model import TOTAL_MANA_EXILE_SCOPE, TOTAL_MANA_EXILE_MECHANIC
from ..fixed_top_exile import TYPE_GRANT_MECHANIC, TYPE_GRANT_SCOPE
from ..targeted_exile_land_entry import TARGETED_EXILE_LAND_ENTRY_MECHANIC, TARGETED_EXILE_LAND_ENTRY_SCOPE
from ..fixed_top_exile import (
    CHOSEN_IMPULSE_MECHANIC,
    CHOSEN_IMPULSE_SCOPE,
    FIXED_TOP_EXILE_CAPABILITY,
    FIXED_TOP_EXILE_MECHANIC,
    FIXED_TOP_EXILE_OPERATION,
    OWN_LIBRARY_EXILE_SCOPES,
    OPPONENT_CHOSEN_IMPULSE_SCOPE,
    RESOLVING_TOP_PLAY_MECHANIC,
    RESOLVING_TOP_PLAY_SCOPE,
    validate_fixed_top_exile,
    ANNOUNCED_OPPONENT_FREE_PLAY_MECHANIC,
    ANNOUNCED_OPPONENT_FREE_PLAY_SCOPE,
    DISTINCT_LANDS_CAPABILITY, DISTINCT_LANDS_DEPENDENCIES, DISTINCT_LANDS_MECHANIC, DISTINCT_LANDS_PREFIX,
)


CAST_CREATURE_DISCOVER_MECHANIC = "cast-creature-power-discover"
CAST_CREATURE_DISCOVER_CAPABILITY = "library.discover.cast_creature_spell_mana_value"


def cast_creature_discover_capabilities():
    from ..cast_event_amounts import CAST_MANA_VALUE_CAPABILITY
    from ..discover_model import DISCOVER_CAPABILITY
    from ..scalar_effect_amount_model import SCALAR_AMOUNT_CAPABILITY

    return (CAST_CREATURE_DISCOVER_CAPABILITY, "trigger.event.normalized_spell_cast", "trigger.placement.apnap",
            CAST_MANA_VALUE_CAPABILITY, SCALAR_AMOUNT_CAPABILITY, DISCOVER_CAPABILITY)


def cast_creature_discover_mechanics():
    from ..cast_event_amounts import CAST_MANA_VALUE_MECHANIC
    from ..scalar_effect_amount_model import SCALAR_AMOUNT_MECHANIC

    return ("discover", CAST_CREATURE_DISCOVER_MECHANIC, CAST_MANA_VALUE_MECHANIC, SCALAR_AMOUNT_MECHANIC)


def cast_creature_discover_condition(minimum):
    from .spell_cast_events import CONTROLLER_CREATURE_CAST_POWER_FIELD

    return {"field": CONTROLLER_CREATURE_CAST_POWER_FIELD, "op": "gte", "value": minimum}


def cast_creature_discover_minimum(condition):
    minimum = condition.get("value") if isinstance(condition, Mapping) else None
    if type(minimum) is not int or not 0 <= minimum <= 999 or condition != cast_creature_discover_condition(minimum):
        raise ValueError("A power-qualified Discover requires one printed creature cast power minimum")
    return minimum


def cast_creature_discover_effect():
    from ..mana_value_filter import cast_spell_mana_value_operand

    return {"op": DISCOVER_OPERATION, "schema_version": 1, "player": "$controller",
            "amount": cast_spell_mana_value_operand().to_dict()}


def cast_creature_discover_dependencies(program, subscriptions):
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
    from ..replacement.immutable import immutable_fingerprint

    cast_creature_discover_minimum(program.event_condition)
    if (subscriptions is not None or (program.event, program.active_zone) != ("spell.cast", "battlefield")
            or program.cost_schema is not None or program.target_schema is not None or program.handlers
            or program.trigger_limit is not None or "intervening_condition" in program.coverage
            or not {CURRENT_ABILITY_FRAGMENT_COVERAGE, *cast_creature_discover_mechanics()} <= set(program.coverage)
            or immutable_fingerprint(program.effects) != immutable_fingerprint((cast_creature_discover_effect(),))):
        raise ValueError("Power-qualified Discover requires the original cast and its committed mana value")
    return cast_creature_discover_capabilities()


def _is_fixed_resolution_mana_prefix(effects) -> bool:
    return bool(effects) and all(
        isinstance(effect, Mapping)
        and set(effect) == {"op", "player", "color", "amount", "source"}
        and effect.get("op") == "mana"
        and effect.get("player") == "$controller"
        and effect.get("source") == "$source"
        and type(effect.get("color")) is str
        and effect["color"] in "WUBRGC"
        and type(effect.get("amount")) is int
        and 1 <= effect["amount"] <= 10
        for effect in effects
    )


def discover_node_capabilities(*,effects,target_schema,mechanic_ids):
    if (
        len(effects) >= 2
        and target_schema is None
        and {"fixed-resolution-mana", CHOSEN_IMPULSE_MECHANIC}.issubset(mechanic_ids)
        and isinstance(effects[-1], Mapping)
        and effects[-1].get("op") == FIXED_TOP_EXILE_OPERATION
        and effects[-1].get("scope") == CHOSEN_IMPULSE_SCOPE
        and _is_fixed_resolution_mana_prefix(effects[:-1])
    ):
        try:
            required = discover_payload_dependencies(effects[-1])
        except (TypeError, ValueError, KeyError):
            return ()
        return ("mana.production.fixed_resolution", *required)
    if len(effects) != 1 or not isinstance(effects[0], Mapping):
        return ()
    from . import opponent_nonland_permission as targeted_nonland

    if effects[0].get("scope") == targeted_nonland.SCOPE:
        return targeted_nonland.node_capabilities(effects, target_schema, mechanic_ids)
    operation = effects[0].get('op')
    if type(operation) is not str:
        return ()
    mechanic = {DISCOVER_OPERATION: 'discover', NONLAND_SCAN_OPERATION: NONLAND_SCAN_MECHANIC,
                QUALIFIED_SCAN_OPERATION: QUALIFIED_SCAN_MECHANIC,
                FIXED_TOP_EXILE_OPERATION: FIXED_TOP_EXILE_MECHANIC}.get(operation)
    if operation == FIXED_TOP_EXILE_OPERATION:
        mechanic = {TOTAL_MANA_EXILE_SCOPE: TOTAL_MANA_EXILE_MECHANIC, CHOSEN_IMPULSE_SCOPE: CHOSEN_IMPULSE_MECHANIC,
                    OPPONENT_CHOSEN_IMPULSE_SCOPE: CHOSEN_IMPULSE_MECHANIC,
                    RESOLVING_TOP_PLAY_SCOPE: RESOLVING_TOP_PLAY_MECHANIC,
                    ANNOUNCED_OPPONENT_FREE_PLAY_SCOPE: ANNOUNCED_OPPONENT_FREE_PLAY_MECHANIC,
                    DISTINCT_LANDS_PREFIX: DISTINCT_LANDS_MECHANIC,
                    LAND_EXILE_RETURN_SCOPE: LAND_EXILE_RETURN_MECHANIC,
                    ELECTED_NONLAND_EXILE_SCOPE: ELECTED_NONLAND_EXILE_MECHANIC,
                    TARGETED_EXILE_LAND_ENTRY_SCOPE: TARGETED_EXILE_LAND_ENTRY_MECHANIC,
                    TYPE_GRANT_SCOPE: TYPE_GRANT_MECHANIC,
                    }.get(effects[0].get("scope"), mechanic)
    if mechanic is None or mechanic not in mechanic_ids:
        return ()
    try:
        required = discover_payload_dependencies(effects[0])
        if operation == QUALIFIED_SCAN_OPERATION and effects[0]['supplier'] == '$target.0':
            if not isinstance(target_schema, Mapping) or FrozenMap(target_schema) != QUALIFIED_SCAN_TARGET:
                return ()
            return (*required, 'target.revalidate_resolution')
        if operation == FIXED_TOP_EXILE_OPERATION and effects[0].get("scope") in {
            LAND_EXILE_RETURN_SCOPE,
            TARGETED_EXILE_LAND_ENTRY_SCOPE,
            OPPONENT_CHOSEN_IMPULSE_SCOPE,
            ANNOUNCED_OPPONENT_FREE_PLAY_SCOPE,
            DISTINCT_LANDS_PREFIX,
        }:
            return required if _original_opponent_target(target_schema) else ()
        return required if target_schema is None else ()
    except (TypeError, ValueError, KeyError):
        return ()


def is_closed_discover_program(program):
    from .zoyowas_justice import CAPABILITY as OWNER_DISCOVER, owner_discover_program

    if OWNER_DISCOVER in program.capability_dependencies:
        return owner_discover_program(program)
    required=discover_node_capabilities(effects=program.effects,target_schema=program.target_schema,
        mechanic_ids=program.coverage)
    return bool(required) and set(required)<=set(program.capability_dependencies)


def validate_exile_scan_program_scope(program, values, dependencies):
    if DISTINCT_LANDS_CAPABILITY in program.capability_dependencies and DISTINCT_LANDS_CAPABILITY not in dependencies:
        raise ValueError("The fixed opponent prefix lost its original instruction")
    from .zoyowas_justice import CAPABILITY as OWNER_DISCOVER, MARKER_FIELD, owner_discover_program

    if (OWNER_DISCOVER in program.capability_dependencies or any(MARKER_FIELD in e for e in program.effects)):
        if not owner_discover_program(program):
            raise ValueError("Owner Discover requires the exact shuffle target and resolution")
    if FIXED_TOP_EXILE_CAPABILITY in dependencies:
        validate_fixed_top_exile_program_scope(program, values)
    if DISCOVER_TREASURE_DIFFERENCE_CAPABILITY in dependencies:
        validate_discover_treasure_program(program)
    from ..discover_model import SHUFFLED_NONLAND_REVEAL_CAPABILITY, SHUFFLED_NONLAND_REVEAL_VERSION

    if SHUFFLED_NONLAND_REVEAL_CAPABILITY in dependencies:
        if ((program.event, program.active_zone) != ("resolve", "stack") or program.handlers
                or program.cost_schema is not None or program.target_schema is not None or len(program.effects) != 1
                or program.effects[0].get("op") != NONLAND_SCAN_OPERATION
                or program.effects[0].get("schema_version") != SHUFFLED_NONLAND_REVEAL_VERSION):
            raise ValueError("The shuffled nonland reveal requires one complete untargeted resolving spell")
    from ..discover_model import uses_capped_nonland_scan, uses_source_power_nonland_scan
    from .effect_shape_walkers import nested_effects

    if any(uses_capped_nonland_scan(effect) for effect in nested_effects(values)):
        validate_capped_nonland_entry_program(program)
    if any(uses_source_power_nonland_scan(effect) for effect in nested_effects(values)):
        validate_source_power_nonland_attack_program(program)


def validate_source_power_nonland_attack_program(program):
    from ..discover_model import uses_source_power_nonland_scan, validate_nonland_scan_effect

    if (
        (program.event, program.active_zone) != ("creature.attacks", "battlefield")
        or FrozenMap(program.event_condition or {}) != FrozenMap({"field": "card", "op": "eq", "value": "$source.ref"})
        or program.handlers or program.target_schema is not None
        or program.cost_schema is not None or program.trigger_limit is not None
        or len(program.effects) != 1 or not uses_source_power_nonland_scan(program.effects[0])
    ):
        raise ValueError("The source-power first-nonland scan requires its original self-attack trigger")
    validate_nonland_scan_effect(program.effects[0])


def validate_capped_nonland_entry_program(program):
    from ..discover_model import uses_capped_nonland_scan, validate_nonland_scan_effect

    if ((program.event, program.active_zone) != ("permanent.enter.self", "battlefield")
            or program.handlers or program.target_schema is not None or program.event_condition is not None
            or program.cost_schema is not None or program.trigger_limit is not None
            or len(program.effects) != 1 or not uses_capped_nonland_scan(program.effects[0])):
        raise ValueError("The capped first-nonland scan requires its original self-entry trigger")
    effect, = program.effects
    validate_nonland_scan_effect(effect)
    return effect["nonland_cast_limit"]


def validate_discover_treasure_program(program):
    if (program.event != 'resolve' or program.active_zone != 'stack'
            or not program.ability_id.startswith('spell:') or program.handlers
            or program.target_schema is not None or len(program.effects) != 1):
        raise ValueError('The Treasure difference requires one untargeted Discover spell')
    effect = program.effects[0]
    if (effect.get('op') != DISCOVER_OPERATION
            or effect.get('schema_version') != DISCOVER_TREASURE_DIFFERENCE_VERSION):
        raise ValueError('The Treasure difference requires its original Discover instruction')
    discover_payload_dependencies(effect)
    return effect['amount']


def _legacy_fixed_top_instructions(value):
    if isinstance(value, Mapping):
        if value.get("op") == FIXED_TOP_EXILE_OPERATION and validate_fixed_top_exile(value) not in OWN_LIBRARY_EXILE_SCOPES:
            yield value
        for child in value.values():
            yield from _legacy_fixed_top_instructions(child)
    elif isinstance(value, (list, tuple)):
        for child in value:
            yield from _legacy_fixed_top_instructions(child)


def _original_opponent_target(target_schema):
    return (isinstance(target_schema, Mapping) and type(target_schema.get("count")) is int
            and FrozenMap(target_schema) == QUALIFIED_SCAN_TARGET)


def _four_and_tap(cost):
    from ..compiler.activated_costs import plain_tap_activation_price_is_closed

    if not isinstance(cost, Mapping) or cost.get("text") != "{4}, {T}":
        return False
    mana = cost.get("mana")
    return (isinstance(mana, Mapping) and type(mana.get("GENERIC")) is int and mana["GENERIC"] == 4
            and plain_tap_activation_price_is_closed({**cost, "text": "{T}", "mana": {**mana, "GENERIC": 0}}))


def distinct_land_activation_price(ability):
    from ..compiler.activated_costs import activated_ability_cost

    return (ability.zones == ("battlefield",) and not ability.mana_ability and not ability.sorcery_speed
            and not ability.activation_conditions and ability.activation_limit is None
            and _four_and_tap(activated_ability_cost(ability)))


def distinct_land_activation_dependencies(effects, target_schema, mechanics, active_zone, cost_schema):
    if (active_zone != "battlefield" or DISTINCT_LANDS_MECHANIC not in mechanics or not _four_and_tap(cost_schema)
            or not _original_opponent_target(target_schema) or len(effects) != 1):
        return ()
    try:
        if validate_fixed_top_exile(effects[0]) == DISTINCT_LANDS_PREFIX:
            return DISTINCT_LANDS_DEPENDENCIES
    except (TypeError, ValueError, KeyError):
        pass
    return ()


def validate_distinct_land_activation(program):
    from ..semantic_runtime.activated_abilities import ActivatedAbilityCatalogHandler

    required = distinct_land_activation_dependencies(
        program.effects, program.target_schema, program.coverage, program.active_zone, program.cost_schema,
    )
    if (not required or not set(required) <= set(program.capability_dependencies)
            or program.event != "activate" or program.event_condition is not None
            or program.trigger_limit is not None or len(program.handlers) != 1):
        raise ValueError("The fixed opponent prefix requires one original targeted four-mana tap activation")
    ability = ActivatedAbilityCatalogHandler().validate(program.handlers[0])
    if (ability.builtin_semantic_key != program.key or program.ability_id != f"ability:{ability.ability_id}"
            or not _original_opponent_target(ability.target_schema) or not distinct_land_activation_price(ability)):
        raise ValueError("The fixed opponent prefix lost its original activation catalog price or target")


def original_source_cast_condition():
    from ..compiler.spell_cast_predicates import FixedSpellCastController, FixedSpellCastQuality, FixedSpellCastSubject

    return FrozenMap(FixedSpellCastSubject(
        FixedSpellCastController.SOURCE, FixedSpellCastQuality.ANY, source_spell=True,
    ).event_condition)


def _validate_targeted_exile_land_entry_program(program):
    if ((program.event, program.active_zone) != ("spell.cast", "stack")
            or program.handlers or program.cost_schema is not None
            or not _original_opponent_target(program.target_schema)
            or FrozenMap(program.event_condition or {}) != original_source_cast_condition()):
        raise ValueError("Opponent exile and land entry requires the original self-cast and opponent target")


def _validate_land_exile_return_program(program):
    from ..semantic_runtime.activated_abilities import (
        ACTIVATED_ABILITY_CATALOG_HANDLER_ID, activated_abilities_from_descriptors,
    )

    if ((program.event, program.active_zone) != ("activate", "battlefield")
            or not _original_opponent_target(program.target_schema) or len(program.handlers) != 1
            or program.handlers[0].get("handler_id") != ACTIVATED_ABILITY_CATALOG_HANDLER_ID):
        raise ValueError("The public land result requires its original targeted battlefield activation")
    abilities = activated_abilities_from_descriptors(program.handlers)
    if len(abilities) != 1 or program.ability_id != f"ability:{abilities[0].ability_id}":
        raise ValueError("The public land result lost its original activation identity")


def _validate_opponent_chosen_impulse_program(program, instruction):
    from .modal_capability_shapes import FIXED_CHOOSE_ONE_MODAL_MECHANIC, fixed_choose_one_modal_branches

    if ((program.event, program.active_zone) != ("resolve", "stack") or program.handlers
            or program.event_condition is not None or program.cost_schema is not None):
        raise ValueError("Opponent impulse access requires its original resolving spell")
    if tuple(program.effects) == (instruction,) and _original_opponent_target(program.target_schema):
        return
    schema = program.target_schema
    modes = schema.get("modes") if isinstance(schema, Mapping) else None
    if not isinstance(modes, Mapping) or FIXED_CHOOSE_ONE_MODAL_MECHANIC not in program.coverage:
        raise ValueError("Opponent impulse access requires the printed choose-one modal owner")
    mechanics = dict.fromkeys((FIXED_CHOOSE_ONE_MODAL_MECHANIC, *(
        entry for mode in modes.values() if isinstance(mode, Mapping)
        for entry in mode.get("mechanics", ()) if isinstance(entry, str)
    )))
    branches = fixed_choose_one_modal_branches(
        effects=program.effects, target_schema=schema, mechanic_ids=mechanics,
    )
    if (not program.effects and branches is not None and sum(
            branch.effects == (instruction,) and _original_opponent_target(branch.target_schema)
            for branch in branches) == 1):
        return
    raise ValueError("Opponent impulse access lost its original mode and opponent target")


def validate_fixed_top_exile_program_scope(program, values):
    legacy = tuple(_legacy_fixed_top_instructions(values))
    if not legacy:
        return
    if len(legacy) == 1 and validate_fixed_top_exile(legacy[0]) == OPPONENT_CHOSEN_IMPULSE_SCOPE:
        _validate_opponent_chosen_impulse_program(program, legacy[0])
        return
    if len(legacy) != 1 or len(program.effects) != 1 or legacy[0] != program.effects[0]:
        raise ValueError("Fixed top exile requires a single closed instruction")
    scope = validate_fixed_top_exile(legacy[0])
    if scope == DISTINCT_LANDS_PREFIX:
        validate_distinct_land_activation(program)
        return
    from .wand_of_wonder import CAST_SCOPE, validate_activation

    if scope == CAST_SCOPE:
        validate_activation(program)
        return
    from . import opponent_nonland_permission as targeted_nonland
    from ..fixed_top_exile import ANNOUNCED_SUBSET

    if scope == ANNOUNCED_SUBSET:
        if ((program.event, program.active_zone) != ("resolve", "stack") or program.handlers
                or program.target_schema is not None or program.event_condition is not None or program.cost_schema is not None):
            raise ValueError("Announced exile requires one untargeted resolving spell")
        return

    if scope == targeted_nonland.SCOPE:
        targeted_nonland.runtime_dependencies(program)
        return
    if scope == ELECTED_NONLAND_EXILE_SCOPE:
        validate_elected_nonland_exile_program(program)
        return
    if scope == EACH_NONLAND_EXILE_CAST_SCOPE:
        validate_each_nonland_exile_cast_program(program)
        return
    if scope == LAND_EXILE_RETURN_SCOPE:
        _validate_land_exile_return_program(program)
        return
    if scope == TYPE_GRANT_SCOPE:
        if ((program.event, program.active_zone) != ("resolve", "stack")
                or not program.ability_id.startswith("spell:") or program.handlers
                or program.target_schema is not None or program.event_condition is not None
                or program.cost_schema is not None or TYPE_GRANT_MECHANIC not in program.coverage):
            raise ValueError("Type-limited exile requires its original untargeted resolving spell")
        return
    if scope == TARGETED_EXILE_LAND_ENTRY_SCOPE:
        _validate_targeted_exile_land_entry_program(program)
        return
    if scope == ANNOUNCED_OPPONENT_FREE_PLAY_SCOPE:
        from .announced_hand_discard import announced_hand_discard_activation_dependencies

        if not announced_hand_discard_activation_dependencies(program):
            raise ValueError("Announced opponent exile requires its original paid activation")
        return
    if program.target_schema is not None:
        raise ValueError("Fixed top resolving casts require one closed untargeted instruction")
    if scope == "cast_event_library" and program.event != "spell.cast":
        raise ValueError("The supplying caster must come from the normalized spell cast event")
