"""Closed player experience results from ordinary turn and counter facts."""

from collections.abc import Mapping

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..object_predicate import ObjectQuerySpec
from ..replacement.immutable import FrozenMap
from ..turn_history import current_turn_history_events


EXPERIENCE_CAPABILITY = "counter.producer.discarding_player_experience_and_pump"
DISCARDERS_AMOUNT = "turn_discarding_player_count"
EXPERIENCE_AMOUNT = "controller_experience_counter_count"
EXPERIENCE_MECHANIC = "fixed-experience-discard-and-pump"
EXPERIENCE_ATTACK_TEMPLATE = "source-attack-optional-discard-and-discarder-experience-v1"
EXPERIENCE_PUMP_TEMPLATE = "source-controller-experience-power-toughness-menace-v1"
EXPERIENCE_DRAW_DAMAGE_CAPABILITY = "resolution.effect.controller_experience_draw_discard_damage"
EXPERIENCE_DRAW_DAMAGE_MECHANIC = "fixed-experience-draw-discard-damage"
EXPERIENCE_DRAW_DAMAGE_TEMPLATE = "controller-experience-draw-discard-opponent-damage-v1"
COMBAT_CAST_EXPERIENCE_CAPABILITY = "trigger.result.controller_combat_cast_experience"
COMBAT_CAST_EXPERIENCE_DEPENDENCIES = (
    COMBAT_CAST_EXPERIENCE_CAPABILITY, "trigger.event.normalized_spell_cast",
    "trigger.effect.fixed_event", "trigger.placement.apnap", "counter.producer.fixed_player_effect",
)
EXPERIENCE_GRAVEYARD_CAPABILITY = "zone.return.own_graveyard_experience_threshold"
EXPERIENCE_GRAVEYARD_FIELD = "own_graveyard_experience_threshold"
EXPERIENCE_GRAVEYARD_TEMPLATE = "end-step-own-creature-graveyard-experience-destination-v1"


def experience_graveyard_target_schema():
    from .graveyard_card_targets import GraveyardCardTargetKind, OwnGraveyardCardTargetSpec

    return OwnGraveyardCardTargetSpec(GraveyardCardTargetKind.CREATURE_CARD).to_target_schema()


def _experience_graveyard_battlefield_effect():
    return {"op": "reanimate", "card": "$target.0", "controller": "$controller", "tapped": False}


def _experience_graveyard_hand_effect():
    from .graveyard_card_targets import GRAVEYARD_RETURN_OPERATION

    return {"op": GRAVEYARD_RETURN_OPERATION, "card": "$target.0"}


def experience_graveyard_effect():
    return {**_experience_graveyard_battlefield_effect(),
            EXPERIENCE_GRAVEYARD_FIELD: experience_amount(EXPERIENCE_AMOUNT)}


def uses_experience_graveyard_return(effect):
    return isinstance(effect, Mapping) and EXPERIENCE_GRAVEYARD_FIELD in effect


def experience_graveyard_node_capabilities(effects, target_schema):
    from ..compiler.reanimation_templates import FIXED_TARGET_REANIMATION_MECHANIC
    from .reanimation_capability_shapes import fixed_target_reanimation_node_capabilities
    from .graveyard_card_targets import targeted_own_graveyard_return_node_capabilities

    if (
        len(effects) != 1 or FrozenMap(effects[0]) != FrozenMap(experience_graveyard_effect())
        or effects[0]["tapped"] is not False or type(effects[0][EXPERIENCE_GRAVEYARD_FIELD]["schema_version"]) is not int
        or not isinstance(target_schema, Mapping) or type(target_schema.get("count")) is not int
        or FrozenMap(target_schema) != FrozenMap(experience_graveyard_target_schema())
    ):
        return ()
    battlefield = fixed_target_reanimation_node_capabilities(
        effects=(_experience_graveyard_battlefield_effect(),), target_schema=target_schema,
        mechanic_ids=(FIXED_TARGET_REANIMATION_MECHANIC, "cr-115-targets"),
    )
    hand = targeted_own_graveyard_return_node_capabilities(
        effects=(_experience_graveyard_hand_effect(),), target_schema=target_schema,
        mechanic_ids=("return-to-owner-hand", "cr-115-targets"),
    )
    return tuple(sorted({
        EXPERIENCE_GRAVEYARD_CAPABILITY, "trigger.effect.fixed_event", "trigger.placement.apnap",
        "zone.change.destination_replacement", *battlefield, *hand,
    })) if battlefield and hand else ()


def _experience_graveyard_program_dependencies(program):
    from .additional_end_step import controller_end_step_condition

    needed = experience_graveyard_node_capabilities(program.effects, program.target_schema)
    if (
        not needed or (program.event, program.active_zone) != ("step.begin", "battlefield")
        or FrozenMap(program.event_condition or {}) != FrozenMap(controller_end_step_condition())
        or program.cost_schema is not None or program.handlers or program.trigger_limit is not None
        or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage
    ):
        raise ValueError("Experience return requires its complete own end-step trigger and graveyard target")
    return needed


def experience_amount(kind):
    return {"kind": kind, "schema_version": 1}


def current_experience_counters(state, seat):
    player = state.players.get(seat)
    amount = player.counters.get("experience", 0) if player is not None else None
    if type(amount) is not int or amount < 0:
        raise ValueError("The controller has invalid experience counters")
    return amount


def experience_defined_token(subtype):
    from ..ability_fragments import ability_fragment_to_dict
    from ..characteristic_fragments import (
        CharacteristicQuantityScope, CharacteristicQuantitySpec, DEFINING_EXPERIENCE_COUNT_VERSION,
        QueryPowerToughnessDefinitionSpec,
    )
    from ..fixed_token_production import predefined_token_identity

    quantity = CharacteristicQuantitySpec(
        CharacteristicQuantityScope.DEFINING_EXPERIENCE_COUNT, schema_version=DEFINING_EXPERIENCE_COUNT_VERSION,
    )
    definition = ability_fragment_to_dict(QueryPowerToughnessDefinitionSpec(quantity, True, True))
    name, characteristics = predefined_token_identity(subtype, {
        "type_line": f"Token Creature Enchantment — {subtype}", "colors": ["W", "B"], "power": "*", "toughness": "*",
        "keywords": [], "ability_fragments": [definition],
    })
    return {"op": "create_token", "controller": "$controller", "name": name,
            "quantity": 1, "characteristics": characteristics}


def controller_experience_counter_effect():
    return {"op": "place_player_counters", "subjects": "controller", "counter": "experience",
            "amount": 1, "source": "$source"}


def combat_cast_experience_condition():
    return {"all": [
        {"field": "controller", "op": "eq", "value": "$source.controller"},
        {"field": "phase", "op": "eq", "value": "combat"},
    ]}


def _combat_cast_experience_dependencies(program):
    if ((program.event, program.active_zone) != ("spell.cast", "battlefield")
            or FrozenMap(program.event_condition or {}) != FrozenMap(combat_cast_experience_condition())
            or program.target_schema is not None or program.cost_schema is not None or program.handlers
            or program.trigger_limit is not None or "intervening_condition" in program.coverage
            or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage or len(program.effects) != 1
            or type(program.effects[0].get("amount")) is not int
            or FrozenMap(program.effects[0]) != FrozenMap(controller_experience_counter_effect())):
        raise ValueError("Combat experience requires the original controller's committed combat cast")
    return COMBAT_CAST_EXPERIENCE_DEPENDENCIES


def experience_attack_condition():
    return {"field": "card", "op": "eq", "value": "$source.ref"}


def _one_controller_discard():
    return {"op": "choose_cards_apnap", "actor": "$controller", "players": ["$controller"],
            "zone": "hand", "predicate": ObjectQuerySpec(zones=("hand",)).to_dict(),
            "count": 1, "then": "discard", "hidden": True, "prompt": "Choose the required card(s) to discard."}


def experience_attack_effects():
    return (
        {"op": "offer_optional_effect", "player": "$controller", "effects": [_one_controller_discard()]},
        {"op": "place_player_counters", "subjects": "controller", "source": "$source",
         "counter": "experience", "amount": experience_amount(DISCARDERS_AMOUNT), "zero_is_noop": True},
    )


def experience_attack_loot_effects():
    return ({"op": "offer_optional_effect", "player": "$controller", "effects": [
        {"op": "draw", "player": "$controller", "count": experience_amount(EXPERIENCE_AMOUNT), "private": True},
        _one_controller_discard(),
    ]},)


def experience_attack_loot_dependencies():
    return ("quantity_expression.controller_experience", "effect.choice.optional_fixed",
            "zone.draw.library_to_hand", "choice.affected_player.fixed_discard",
            "choice.affected_player.fixed_controller_discard", "trigger.event.normalized_self_attack",
            "trigger.effect.fixed_event", "trigger.placement.apnap")


def experience_draw_damage_effects(damage):
    return (
        {"op": "draw", "player": "$controller", "count": experience_amount(EXPERIENCE_AMOUNT), "private": True},
        _one_controller_discard(),
        {"op": "damage_each_opponent", "source": "$source", "amount": damage},
    )


def experience_draw_damage_dependencies(effects, target_schema):
    if target_schema is not None or len(effects) != 3:
        return ()
    draw, discard, damage = effects
    amount = damage.get("amount")
    if (type(amount) is not int or amount <= 0 or type(discard.get("count")) is not int
            or not isinstance(draw.get("count"), Mapping) or type(draw["count"].get("schema_version")) is not int
            or tuple(map(FrozenMap, effects)) != tuple(map(FrozenMap, experience_draw_damage_effects(amount)))):
        return ()
    return (
        EXPERIENCE_DRAW_DAMAGE_CAPABILITY, "zone.draw.library_to_hand",
        "choice.affected_player.fixed_discard", "choice.affected_player.fixed_controller_discard",
        "damage.amount.positive", "damage.result.player_life", "damage.source.stack_current_or_lki",
    )


def experience_draw_damage_activation_dependencies(effects, target_schema, active_zone, cost_schema):
    if (active_zone != "battlefield" or not isinstance(cost_schema, Mapping)
            or cost_schema.get("tap_source") is not True):
        return ()
    return experience_draw_damage_dependencies(effects, target_schema)


def experience_pump_effect():
    amount = experience_amount(EXPERIENCE_AMOUNT)
    return {
        "op": "apply_source_characteristics_until_end_of_turn", "card": "$source.zone_object",
        "set_card_types": None, "set_subtypes": None, "set_colors": None,
        "base_power": None, "base_toughness": None,
        "power": amount, "toughness": amount, "keywords": ["Menace"],
    }


def experience_attack_dependencies():
    return (
        EXPERIENCE_CAPABILITY, "effect.choice.optional_fixed", "choice.affected_player.fixed_discard",
        "choice.affected_player.fixed_controller_discard", "counter.producer.fixed_player_effect",
        "trigger.event.normalized_self_attack", "trigger.effect.fixed_event", "trigger.placement.apnap",
        "condition.history.fixed_public_query",
    )


def experience_pump_dependencies():
    return (EXPERIENCE_CAPABILITY, "continuous.resolution.fixed_source_characteristics_until_end_of_turn",
            "combat.block.menace")


def uses_experience_value(value):
    return isinstance(value, Mapping) and value.get("kind") in {DISCARDERS_AMOUNT, EXPERIENCE_AMOUNT}


def _contains_experience_value(value):
    if isinstance(value, Mapping):
        return uses_experience_value(value) or any(_contains_experience_value(child) for child in value.values())
    return isinstance(value, (tuple, list)) and any(_contains_experience_value(child) for child in value)


def experience_program_dependencies(program):
    from .effect_shape_walkers import contains_nested_key
    from .experience_target_death import program_dependencies as watched_death_dependencies, uses_experience_death_schedule
    from .experience_casts import experience_cast_program_dependencies
    from .experience_team_attack import experience_team_attack_program_dependencies
    from .experience_attack_death import subtype_attack_death_experience_program_dependencies
    from .experience_scheduled_results import experience_scheduled_program_dependencies

    if any(uses_experience_death_schedule(effect) for effect in program.effects):
        return watched_death_dependencies(program)
    if cast := experience_cast_program_dependencies(program):
        return cast
    if team := experience_team_attack_program_dependencies(program):
        return team

    if attack_death := subtype_attack_death_experience_program_dependencies(program):
        return attack_death
    if scheduled := experience_scheduled_program_dependencies(program):
        return scheduled
    combat_cast_scope = (program.event == "spell.cast"
                         and FrozenMap(program.event_condition or {}) == FrozenMap(combat_cast_experience_condition())
                         and any(FrozenMap(effect) == FrozenMap(controller_experience_counter_effect())
                                 for effect in program.effects))
    if combat_cast_scope or COMBAT_CAST_EXPERIENCE_CAPABILITY in program.capability_dependencies:
        return _combat_cast_experience_dependencies(program)
    if EXPERIENCE_GRAVEYARD_CAPABILITY in program.capability_dependencies or contains_nested_key(
        (program.effects, program.handlers, program.target_schema), EXPERIENCE_GRAVEYARD_FIELD,
    ):
        return _experience_graveyard_program_dependencies(program)
    draw_damage = experience_draw_damage_activation_dependencies(
        program.effects, program.target_schema, program.active_zone, program.cost_schema,
    )
    if draw_damage or EXPERIENCE_DRAW_DAMAGE_CAPABILITY in program.capability_dependencies:
        from ..semantic_runtime.activated_abilities import ACTIVATED_ABILITY_CATALOG_HANDLER_ID

        if (not draw_damage or program.event != "activate" or program.event_condition is not None
                or tuple(handler.get("handler_id") for handler in program.handlers) != (ACTIVATED_ABILITY_CATALOG_HANDLER_ID,)
                or program.trigger_limit is not None):
            raise ValueError("Experience draw and damage require the original untargeted tap activation")
        return draw_damage
    from .source_counter_attacking_tokens import (
        source_counter_attacking_tokens_program_dependencies, uses_experience_attacking_tokens,
    )

    if any(uses_experience_attacking_tokens(effect) for effect in program.effects):
        return source_counter_attacking_tokens_program_dependencies(program)
    if not _contains_experience_value(program.effects):
        return ()
    from .source_power_firebending import is_experience_firebending_effect, source_power_firebending_dependencies

    if len(program.effects) == 1 and is_experience_firebending_effect(program.effects[0]):
        return source_power_firebending_dependencies(program)
    carrier = (program.event, program.active_zone)
    if program.target_schema is not None:
        raise ValueError("Experience quantities have no target binding")
    if (carrier == ("creature.attacks", "battlefield") and not program.handlers
            and program.cost_schema is None
            and FrozenMap(program.event_condition or {}) == FrozenMap(experience_attack_condition())):
        if tuple(map(FrozenMap, program.effects)) == tuple(map(FrozenMap, experience_attack_effects())):
            return experience_attack_dependencies()
        if (program.trigger_limit is None and "intervening_condition" not in program.coverage
                and tuple(map(FrozenMap, program.effects)) == tuple(map(FrozenMap, experience_attack_loot_effects()))):
            return experience_attack_loot_dependencies()
    if (carrier == ("activate", "battlefield") and program.event_condition is None
            and program.cost_schema is not None
            and tuple(map(FrozenMap, program.effects)) == (FrozenMap(experience_pump_effect()),)):
        return experience_pump_dependencies()
    raise ValueError("Experience quantities require their original attack or activated result")


def is_closed_experience_program(program):
    try:
        need = experience_program_dependencies(program)
    except (TypeError, ValueError, KeyError):
        return False
    return bool(need) and set(need) <= set(program.capability_dependencies)


def resolve_experience_amount(host, value, item):
    if type(value.get("schema_version")) is not int or value != experience_amount(value.get("kind")):
        raise ValueError("Experience amount requires its closed original descriptor")
    if value["kind"] == EXPERIENCE_AMOUNT:
        amount = host.state.players[item.controller].counters.get("experience", 0)
        if type(amount) is not int or amount < 0:
            raise ValueError("The resolving controller has invalid experience counters")
        return amount
    history = host.state.turn_history
    turn = host.state.turn_sequence
    if history is None or history.schema_version != 1 or history.turn_sequence != turn:
        raise ValueError("Experience requires the original current-turn discard journal")
    events = current_turn_history_events(history, turn_sequence=turn, kind="card_discarded")
    return len({row.actor for row in events if row.actor in host.active_seats})



def bind_experience_graveyard_return(host, item, effect):
    if not uses_experience_graveyard_return(effect):
        return effect
    program = host.semantics.get(item.semantic_key) if item.semantic_key else None
    if (
        program is None or program.trust_level != "trusted" or not is_closed_experience_program(program)
        or FrozenMap(effect) != FrozenMap(experience_graveyard_effect())
        or item.kind != "triggered_ability" or item.context.get("event") != "step.begin"
        or item.context.get("step") != "end_step" or item.context.get("currently_resolving") is not True
        or item.context.get("targets_revalidated") is not True
        or len(item.targets) != 1 or type(item.targets[0]) is not str
    ):
        raise ValueError("Experience return requires its original resolving and revalidated end-step trigger")
    target = host._target_snapshot(item.targets[0])
    announced = item.context.get("target_snapshots", {}).get(item.targets[0], {})
    if (target.get("zone") != "graveyard" or target.get("owner") != item.controller
            or not target.get("object_id") or target["object_id"] != announced.get("object_id")
            or target.get("zone_change_counter") != announced.get("zone_change_counter")):
        raise ValueError("Experience return lost its original creature card in the controller's graveyard")
    mana_value = target.get("mana_value")
    if type(mana_value) not in {int, float} or mana_value < 0:
        raise ValueError("Experience return requires the graveyard card's current mana value")
    experience = resolve_experience_amount(host, effect[EXPERIENCE_GRAVEYARD_FIELD], item)
    if mana_value <= experience:
        return _experience_graveyard_battlefield_effect()
    return _experience_graveyard_hand_effect()
