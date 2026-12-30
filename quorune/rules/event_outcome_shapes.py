"""Payload-derived requirements for exact cast and damage occurrence results."""
from collections.abc import Mapping
from importlib import import_module
from math import isfinite

from ..life_change import LIFE_LOSS_CAPABILITY, LIFE_LOSS_EVENT
from ..replacement.immutable import FrozenMap, thaw_value
from .effect_shape_walkers import nested_effects
from ..source_sacrifice_model import (
    SOURCE_SACRIFICE_FIELD, fixed_source_sacrifice_dependencies, fixed_source_sacrifice_effect,
)

CAST_EVENT_COUNTER_CAPABILITY = 'stack.counter.cast_event_spell'
PLAYER_LOSS_CAPABILITY = 'game.loss.effect'
SOURCE_DEPARTURE_LOSS_CAPABILITY = "resolution.effect.departing_source_controller_game_loss"
_SOURCE_DEPARTURE_LOSS = {"op": "lose_game", "player": "$controller"}
_SOURCE_DEPARTURE_LOSS_DEPENDENCIES = (PLAYER_LOSS_CAPABILITY, SOURCE_DEPARTURE_LOSS_CAPABILITY)
CAST_TRIGGER_SACRIFICE_COUNTER_CAPABILITY = "resolution.effect.cast_trigger_source_sacrifice_counter"
CAST_EVENT_COUNTER_BIRDS_CAPABILITY = "resolution.effect.cast_event_counter_mana_value_birds"
OPPONENT_LIFE_LOSS_MECHANIC = "opponent-life-loss-result"
CONTROLLER_LIFE_LOSS_DRAW_MECHANIC = "controller-life-loss-draw"
CONTROLLER_LIFE_LOSS_DRAW_VARIANT = "controller_life_loss_draw"
_COUNTER = {'op':'counter_stack_target','stack':'$context.stack'}
_LOSS = {'op':'lose_game','player':'$context.target'}
_TARGET_PLAYER_LOSS = {"op": "lose_game", "player": "$target.0"}
_TARGET_PLAYER_LOSS_DEPENDENCIES = (PLAYER_LOSS_CAPABILITY, "target.revalidate_resolution")


_ZERO_MANA_FIELD = "mana_spent_total"
_ZERO_MANA_DAMAGE = {"op": "damage", "source": "$source", "target": "$context.player", "amount": 5}
_OPPONENT_CAST = {"field": "controller", "op": "ne", "value": "$source.controller"}
CAST_REVEAL_MANA_VALUE_COUNTER = "cast_reveal_mana_value_counter"
CAST_REVEAL_COUNTER_CAPABILITIES = (
    CAST_EVENT_COUNTER_CAPABILITY, "stack.counter.effect", "trigger.event.normalized_spell_cast",
    "trigger.placement.apnap", "effect.choice.optional_fixed", "library.select.fixed_controller",
)


def target_player_loss_effect():
    return dict(_TARGET_PLAYER_LOSS)


def target_player_loss_schema():
    return {"zones": ["player"], "categories": ["player"], "player_relation": "any", "count": 1}


def _is_target_player_loss(effects, target_schema):
    return (
        tuple(effects) == (_TARGET_PLAYER_LOSS,)
        and isinstance(target_schema, Mapping)
        and type(target_schema.get("count")) is int
        and FrozenMap(target_schema) == FrozenMap(target_player_loss_schema())
    )


def cast_reveal_counter_effect(*, player="$controller", stack="$context.stack", mana_value="$context.mana_value"):
    return {
        "op": "offer_optional_effect", "player": player,
        "effects": [{
            "op": "counter_stack_target", "stack": stack,
            CAST_REVEAL_MANA_VALUE_COUNTER: {"schema_version": 1, "mana_value": mana_value},
        }],
    }


def uses_cast_reveal_counter(effect):
    if not isinstance(effect, Mapping) or effect.get("op") != "offer_optional_effect":
        return False
    children = effect.get("effects")
    return isinstance(children, (list, tuple)) and any(
        isinstance(child, Mapping) and CAST_REVEAL_MANA_VALUE_COUNTER in child for child in children
    )


def validate_cast_reveal_counter(effect, *, actor=None):
    if not uses_cast_reveal_counter(effect) or len(effect["effects"]) != 1:
        raise ValueError("The optional reveal must have exactly one original cast result")
    child = effect["effects"][0]
    marker = child[CAST_REVEAL_MANA_VALUE_COUNTER]
    if not isinstance(marker, Mapping) or type(marker.get("schema_version")) is not int:
        raise ValueError("The cast reveal comparison requires a closed versioned value")
    stack, mana_value = child.get("stack"), marker.get("mana_value")
    if actor is None:
        expected = cast_reveal_counter_effect()
    else:
        if (not isinstance(actor, str) or not actor or actor.startswith("$")
                or not isinstance(stack, str) or not stack or stack.startswith("$")
                or type(mana_value) not in (int, float) or mana_value < 0
                or type(mana_value) is float and not isfinite(mana_value)):
            raise ValueError("The reveal comparison requires a real actor and committed spell facts")
        expected = cast_reveal_counter_effect(player=actor, stack=stack, mana_value=mana_value)
    if thaw_value(effect) != expected:
        raise ValueError("The optional top reveal has a rebound stack or mana value")
    return stack, mana_value


def cast_reveal_counter_program_dependencies(program):
    if not any(CAST_REVEAL_MANA_VALUE_COUNTER in effect for effect in nested_effects((program.effects, program.handlers))):
        return ()
    if ((program.event, program.active_zone) != ("spell.cast", "battlefield") or program.target_schema is not None
            or program.cost_schema is not None or program.handlers or len(program.effects) != 1
            or FrozenMap(program.event_condition or {}) != FrozenMap(_OPPONENT_CAST)):
        raise ValueError("The reveal comparison requires its original untargeted opponent-cast trigger")
    validate_cast_reveal_counter(program.effects[0])
    return CAST_REVEAL_COUNTER_CAPABILITIES


def opponent_life_loss_condition():
    return {"field": "player", "op": "ne", "value": "$source.controller"}


def controller_life_loss_draw_condition():
    return {"field": "player", "op": "eq", "value": "$source.controller"}


def controller_life_loss_draw_effect():
    from ..scalar_effect_amount_model import ScalarAmountOrigin, ScalarEffectAmountSpec

    return {
        "op": "draw", "player": "$controller", "private": True,
        "count": ScalarEffectAmountSpec(ScalarAmountOrigin.EVENT_AMOUNT).to_dict(),
    }


def controller_life_loss_draw_node_capabilities(*, effects, target_schema):
    from ..scalar_effect_amount_model import SCALAR_AMOUNT_CAPABILITY

    if (target_schema is not None or len(effects) != 1 or not isinstance(effects[0], Mapping)
            or effects[0].get("op") != "draw" or not isinstance(effects[0].get("count"), Mapping)
            or FrozenMap(effects[0]) != FrozenMap(controller_life_loss_draw_effect())
            or effects[0].get("private") is not True):
        return ()
    return (LIFE_LOSS_CAPABILITY, SCALAR_AMOUNT_CAPABILITY, "trigger.effect.fixed_event",
            "trigger.placement.apnap", "zone.draw.library_to_hand")


def _controller_life_loss_draw_program_dependencies(program, required):
    if (not required or (program.event, program.active_zone) != (LIFE_LOSS_EVENT, "battlefield")
            or program.cost_schema is not None or program.handlers
            or "one_or_more_event_batch" in program.coverage
            or program.event_condition != controller_life_loss_draw_condition()):
        raise ValueError("Controller life loss requires its exact distinct occurrence and private committed-amount draw")
    return required


def opponent_life_loss_effect(*, mill):
    from ..scalar_effect_amount_model import ScalarAmountOrigin, ScalarEffectAmountSpec

    amount = ScalarEffectAmountSpec(ScalarAmountOrigin.EVENT_AMOUNT).to_dict()
    if mill:
        return {"op": "mill", "player": "$context.player", "count": amount}
    return {"op": "life", "player": "$controller", "delta": amount}


def opponent_life_loss_node_capabilities(*, effects, target_schema):
    from ..scalar_effect_amount_model import SCALAR_AMOUNT_CAPABILITY

    if target_schema is not None or len(effects) != 1 or not isinstance(effects[0], Mapping):
        return ()
    effect = FrozenMap(effects[0])
    if effect == FrozenMap(opponent_life_loss_effect(mill=False)):
        result = ("life.change.effect",)
    elif effect == FrozenMap(opponent_life_loss_effect(mill=True)):
        result = ("zone.mill.fixed", "zone.mill.event_recipient")
    else:
        return ()
    return (LIFE_LOSS_CAPABILITY, SCALAR_AMOUNT_CAPABILITY, "trigger.effect.fixed_event",
            "trigger.placement.apnap", *result)


def _opponent_life_loss_program_dependencies(program):
    required = opponent_life_loss_node_capabilities(effects=program.effects, target_schema=program.target_schema)
    if (not required or (program.event, program.active_zone) != (LIFE_LOSS_EVENT, "battlefield")
            or program.cost_schema is not None or program.handlers
            or "one_or_more_event_batch" in program.coverage
            or program.event_condition != opponent_life_loss_condition()):
        raise ValueError("Opponent loss requires its exact untargeted occurrence and one committed-amount result")
    return required


def noncreature_cast_condition():
    return {"not": {"field": "types", "op": "contains_any", "value": ["creature"]}}


def _cast_bird_amount():
    from ..scalar_effect_amount_model import ScalarAmountOrigin, ScalarEffectAmountSpec

    return ScalarEffectAmountSpec(ScalarAmountOrigin.CAST_SPELL_MANA_VALUE,
                                  characteristic="mana_value", schema_version=8)


def _cast_bird_effect(amount):
    return {
        "op": "create_token", "controller": "$context.player", "quantity": amount, "name": "Bird Token",
        "characteristics": {
            "type_line": "Token Creature \u2014 Bird", "literal_token_name_version": 1,
            "colors": ["W", "U"], "power": "1", "toughness": "1", "keywords": ["Flying"],
        },
    }


def cast_event_counter_birds_effects():
    return (dict(_COUNTER), _cast_bird_effect(_cast_bird_amount().to_dict()))


def _cast_event_counter_birds_dependencies(effects, *, projected=False):
    if len(effects) != 2 or effects[0] != _COUNTER:
        return ()
    from ..replacement.immutable import FrozenMap
    from ..scalar_effect_amount_model import ScalarEffectAmountSpec, SCALAR_AMOUNT_CAPABILITY
    from ..cast_event_amounts import CAST_MANA_VALUE_CAPABILITY
    from .token_creation_capability_shapes import _fixed_token_effect_closure

    tokens = effects[1]
    if not isinstance(tokens, Mapping):
        return ()
    amount = tokens.get("quantity")
    expected_amount = 2 if projected else _cast_bird_amount().to_dict()
    if FrozenMap(tokens) != FrozenMap(_cast_bird_effect(expected_amount)):
        return ()
    if not projected:
        try:
            if ScalarEffectAmountSpec.from_dict(amount) != _cast_bird_amount():
                return ()
        except (TypeError, ValueError):
            return ()
    probe = {**_cast_bird_effect(2), "controller": "$controller"}
    token_owner = _fixed_token_effect_closure(probe)
    if token_owner is None:
        return ()
    return (*token_owner[0], CAST_EVENT_COUNTER_CAPABILITY, "stack.counter.effect",
            CAST_EVENT_COUNTER_BIRDS_CAPABILITY, CAST_MANA_VALUE_CAPABILITY, SCALAR_AMOUNT_CAPABILITY)


def _requires_cast_event_counter_birds(program):
    if CAST_EVENT_COUNTER_BIRDS_CAPABILITY in getattr(program, "capability_dependencies", ()):
        return True
    from ..scalar_effect_amount_model import ScalarAmountOrigin, scalar_amount_specs

    return (
        any(effect == _COUNTER for effect in program.effects)
        and any(isinstance(effect, Mapping) and effect.get("op") == "create_token"
                and effect.get("controller") == "$context.player"
                and any(spec.origin is ScalarAmountOrigin.CAST_SPELL_MANA_VALUE for spec in scalar_amount_specs(effect))
                for effect in program.effects)
    )


def _cast_event_counter_birds_program_dependencies(program):
    required = _cast_event_counter_birds_dependencies(program.effects)
    if (
        not required or (program.event, program.active_zone) != ("spell.cast", "battlefield")
        or program.target_schema is not None or program.cost_schema is not None or program.handlers
        or thaw_value(program.event_condition) != noncreature_cast_condition()
        or "one_or_more_event_batch" in getattr(program, "coverage", ())
    ):
        raise ValueError("Cast counter and Bird tokens require the exact noncreature cast frame and original caster")
    return (*required, "trigger.event.normalized_spell_cast", "trigger.effect.fixed_event", "trigger.placement.apnap")


def cast_event_token_recipient_has_left_game(host, item, effect):
    if effect.get("op") != "create_token":
        return False
    semantic_key = getattr(item, "semantic_key", None)
    program = host.semantics.get(semantic_key) if semantic_key else None
    if program is None or CAST_EVENT_COUNTER_BIRDS_CAPABILITY not in program.capability_dependencies:
        return False
    from ..cast_event_amounts import committed_cast_mana_value_facts

    caster = committed_cast_mana_value_facts(item)["player"]
    if caster not in host.state.players:
        raise ValueError("Cast-event token creation has lost the original caster")
    return caster not in host.state.active_seats()


def zero_mana_spent_cast_condition():
    return {"field": _ZERO_MANA_FIELD, "op": "eq", "value": 0}


def uses_zero_mana_cast_condition(value):
    if isinstance(value, Mapping):
        return value.get("field") == _ZERO_MANA_FIELD or any(
            uses_zero_mana_cast_condition(value.get(key)) for key in ("all", "any", "not")
        )
    if isinstance(value, (list, tuple)):
        return any(uses_zero_mana_cast_condition(child) for child in value)
    return False


def _validate_zero_mana_cast_result(program):
    condition = thaw_value(program.event_condition)
    effects = tuple(program.effects)
    if effects == (_ZERO_MANA_DAMAGE,):
        if type(effects[0]["amount"]) is not int or condition != zero_mana_spent_cast_condition():
            raise ValueError("Zero-paid cast damage requires the exact any-player cast")
    elif effects != (_COUNTER,):
        raise ValueError("Zero mana spent requires its exact sealed cast result")
    if isinstance(condition, Mapping) and set(condition) == {"all"}:
        clauses = condition["all"]
        if not isinstance(clauses, list) or len(clauses) != 2 or clauses[0] != _OPPONENT_CAST:
            raise ValueError("Zero mana spent requires the exact opponent cast relation")
        condition = clauses[1]
    if (
        (program.event, program.active_zone) != ("spell.cast", "battlefield")
        or program.target_schema is not None or getattr(program, "cost_schema", None) is not None
        or getattr(program, "handlers", ()) or "intervening_condition" not in program.coverage
        or condition != zero_mana_spent_cast_condition() or type(condition["value"]) is not int
    ):
        raise ValueError("Zero mana spent requires the exact sealed cast trigger")


def zero_mana_cast_counter_recheck(program, context):
    if tuple(program.effects) != (_COUNTER,):
        raise ValueError("Zero mana spent counter requires the original spell counter result")
    return zero_mana_cast_result_recheck(program, context)


def zero_mana_cast_result_recheck(program, context):
    _validate_zero_mana_cast_result(program)
    spent = context.get(_ZERO_MANA_FIELD)
    stack = context.get("stack")
    return (
        context.get("event") == "spell.cast" and type(stack) is str and bool(stack)
        and type(spent) is int and spent == 0
    )


def _cast_trigger_sacrifice_counter_dependencies(effects):
    if len(effects) != 2:
        return ()
    sacrifice, counter = effects
    if sacrifice != fixed_source_sacrifice_effect() or counter != _COUNTER:
        return ()
    try:
        sacrifice_owners = fixed_source_sacrifice_dependencies(sacrifice)
    except (TypeError, ValueError):
        return ()
    return (*sacrifice_owners, CAST_EVENT_COUNTER_CAPABILITY,
            "stack.counter.effect", CAST_TRIGGER_SACRIFICE_COUNTER_CAPABILITY)


def _requires_cast_trigger_sacrifice_counter(program):
    if CAST_TRIGGER_SACRIFICE_COUNTER_CAPABILITY in getattr(program, "capability_dependencies", ()):
        return True
    return (
        any(isinstance(effect, Mapping) and SOURCE_SACRIFICE_FIELD in effect for effect in program.effects)
        and any(
            isinstance(effect, Mapping) and effect.get("op") == "counter_stack_target"
            and effect.get("stack") == "$context.stack" for effect in program.effects
        )
    )


def _cast_trigger_sacrifice_counter_program_dependencies(program):
    required = _cast_trigger_sacrifice_counter_dependencies(program.effects)
    if (
        not required or (program.event, program.active_zone) != ("spell.cast", "battlefield")
        or program.target_schema is not None or program.cost_schema is not None or program.handlers
        or thaw_value(program.event_condition) not in (None, _OPPONENT_CAST)
        or "one_or_more_event_batch" in getattr(program, "coverage", ())
    ):
        raise ValueError("Source sacrifice and cast counter require their exact untargeted cast-trigger sequence")
    return (*required, "trigger.event.normalized_spell_cast", "trigger.effect.fixed_event", "trigger.placement.apnap")


def bound_trigger_result_capabilities(effects, target_schema, mechanics, cost_schema):
    """Resolve an event body, retaining the distinction between no match and an invalid price."""
    from .bounty_counter_death_reward import (
        MECHANIC as BOUNTY_MECH,
        counter_bound_death_reward_node_capabilities,
    )
    from .colored_hand_reveal_shrink import (
        MECHANIC as COLORED_REVEAL_MECH,
        colored_hand_reveal_shrink_node_capabilities,
    )
    from .copy_single_target_all_others import (
        MECHANIC as COPY_SINGLE_MECH,
        node_capabilities as copy_single_node_capabilities,
    )
    from .cycling_gy_batch_return import (
        MECHANIC as CYCLING_BATCH_MECH,
        cycling_gy_batch_return_node_capabilities,
    )
    from .dynamic_punisher_sacrifice import (
        MECHANIC as PUNISHER_SAC_MECH,
        dynamic_punisher_sacrifice_node_capabilities,
    )
    from .each_player_reveal_mv_loss import (
        MECHANIC as REVEAL_MV_LOSS_MECH,
        each_player_reveal_mv_loss_node_capabilities,
    )
    from .extra_turn_player_protection import (
        MECHANIC as EXTRA_TURN_PROT_MECH,
        extra_turn_player_protection_node_capabilities,
    )
    from .gy_free_spell_cast_exile import (
        MECHANIC as GY_FREE_CAST_MECH,
        gy_free_spell_cast_exile_node_capabilities,
    )
    from .land_search_recipient import (
        MECHANIC as LAND_RECIPIENT_MECH,
        land_search_recipient_node_capabilities,
    )
    from .life_gained_pay_token import (
        MECHANIC as LIFE_GAIN_TOKEN_MECH,
        life_gained_pay_token_node_capabilities,
    )
    from .opponent_gy_library_reanimate import (
        MECHANIC as OPP_GY_LIB_MECH,
        node_dependencies as opp_gy_lib_node_capabilities,
    )
    from .optional_pay_x_search import (
        MECHANIC as PAY_X_SEARCH_MECH,
        optional_pay_x_search_node_capabilities,
    )
    from .sac_power_loss_or_penalty import (
        MECHANIC as SAC_POWER_MECH,
        sac_power_loss_or_penalty_node_capabilities,
    )
    from .subtype_sacrifice_reflexive import (
        MECHANIC as SUBTYPE_SAC_MECH,
        subtype_sacrifice_reflexive_node_capabilities,
    )
    from .turn_died_gy_batch_return import (
        MECHANIC as TURN_DIED_BATCH_MECH,
        turn_died_gy_batch_return_node_capabilities,
    )
    if EXTRA_TURN_PROT_MECH in mechanics:
        return extra_turn_player_protection_node_capabilities(effects=effects, target_schema=target_schema, mechanic_ids=mechanics)
    if GY_FREE_CAST_MECH in mechanics:
        return gy_free_spell_cast_exile_node_capabilities(effects=effects, target_schema=target_schema, mechanic_ids=mechanics)
    for mech, fn in (
        (REVEAL_MV_LOSS_MECH, each_player_reveal_mv_loss_node_capabilities),
        (OPP_GY_LIB_MECH, opp_gy_lib_node_capabilities),
        (LIFE_GAIN_TOKEN_MECH, life_gained_pay_token_node_capabilities),
        (SAC_POWER_MECH, sac_power_loss_or_penalty_node_capabilities),
        (PAY_X_SEARCH_MECH, optional_pay_x_search_node_capabilities),
        (PUNISHER_SAC_MECH, dynamic_punisher_sacrifice_node_capabilities),
        (TURN_DIED_BATCH_MECH, turn_died_gy_batch_return_node_capabilities),
        (BOUNTY_MECH, counter_bound_death_reward_node_capabilities),
        (CYCLING_BATCH_MECH, cycling_gy_batch_return_node_capabilities),
        (LAND_RECIPIENT_MECH, land_search_recipient_node_capabilities),
        (COLORED_REVEAL_MECH, colored_hand_reveal_shrink_node_capabilities),
        (SUBTYPE_SAC_MECH, subtype_sacrifice_reflexive_node_capabilities),
        (COPY_SINGLE_MECH, copy_single_node_capabilities),
    ):
        if mech in mechanics:
            return fn(effects, target_schema) if cost_schema is None else ()
    return None


def event_outcome_node_capabilities(*, effects, target_schema, mechanic_ids):
    from .combat_damage_controller_reflection import reflection_node_capabilities
    from .received_damage_watch import watched_damage_node_capabilities
    from .creature_power_damage_capability_shapes import entry_fight_draw_node_capabilities

    if required := entry_fight_draw_node_capabilities(effects, target_schema, mechanic_ids):
        return required
    if required := reflection_node_capabilities(effects, target_schema):
        return required
    if required := watched_damage_node_capabilities(effects, target_schema):
        return required
    del mechanic_ids

    if _is_target_player_loss(effects, target_schema):
        return _TARGET_PLAYER_LOSS_DEPENDENCIES
    if target_schema is not None: return ()
    from .source_subtype_progression import uses_ring_damage_outcome, ring_damage_outcome_dependencies
    if len(effects) == 1 and uses_ring_damage_outcome(effects[0]):
        try:
            return ring_damage_outcome_dependencies(effects[0])
        except ValueError:
            return ()
    from .event_counter_threshold import source_depletion_counter_node_capabilities
    from .combat_receiving_life import combat_receiving_life_node_capabilities

    from .opponent_draw_followup import distinct_draw_node_capabilities

    if required := distinct_draw_node_capabilities(effects, target_schema):
        return required
    if required := combat_receiving_life_node_capabilities(effects, target_schema):
        return required
    if required := source_depletion_counter_node_capabilities(effects, target_schema):
        return required
    if len(effects) == 1 and uses_cast_reveal_counter(effects[0]):
        try:
            validate_cast_reveal_counter(effects[0])
        except (TypeError, ValueError, KeyError):
            return ()
        return CAST_REVEAL_COUNTER_CAPABILITIES
    if required := _cast_event_counter_birds_dependencies(effects, projected=True):
        return required
    if required := _cast_trigger_sacrifice_counter_dependencies(effects):
        return required
    if tuple(effects) == (_COUNTER,): return (CAST_EVENT_COUNTER_CAPABILITY, 'stack.counter.effect')
    if tuple(effects) == (_LOSS,): return (PLAYER_LOSS_CAPABILITY,)
    if tuple(effects) == (_SOURCE_DEPARTURE_LOSS,): return _SOURCE_DEPARTURE_LOSS_DEPENDENCIES
    return ()


_EVENT_OUTCOME_PRE_YANGCHEN_RESOLVERS = (
    ("first_multicolored_cast_draw", "first_multicolored_draw_runtime_dependencies"),
    ("cast_spell_all_colors_bonus", "cast_spell_all_colors_bonus_runtime_dependencies"),
    ("combat_point_counters", "attack_win_runtime_dependencies"),
    ("controlled_creature_main_combat", "attacking_keywords_combat_runtime_dependencies"),
    ("controlled_creature_main_combat", "controlled_main_combat_runtime_dependencies"),
    ("paid_attacking_extra_combat", "paid_attacking_extra_combat_runtime_dependencies"),
    ("apnap_library_reveals", "library_reveal_round_program_dependencies"),
    ("airbend", "airbend_creature_set_program_dependencies"),
    ("airbend_target_announcement", "target_announcement_airbend_program_dependencies"),
    ("legend_of_yangchen", "airbend_other_nonland_program_dependencies"),
    ("legend_of_yangchen", "yangchen_ch2_program_dependencies"),
)
_EVENT_OUTCOME_PRE_SUBTYPE_RESOLVERS = (
    ("summon_brynhildr", "summon_brynhildr_program_dependencies"),
    ("liliana_heretical_healer", "liliana_front_program_dependencies"),
    ("liliana_heretical_healer", "liliana_minus_x_program_dependencies"),
    ("liliana_heretical_healer", "liliana_emblem_program_dependencies"),
    ("attack_trigger_copy", "program_dependencies"),
    ("cast_or_attack_source_exile", "cast_or_attack_source_exile_runtime_dependencies"),
    ("blocked_damage_cast", "program_dependencies"),
    ("meld_pair_shapes", "meld_pair_runtime_dependencies"),
    ("redoubled_stormsinger", "redoubled_stormsinger_runtime_dependencies"),
    ("main_phase_combats", "main_phase_combat_program_dependencies"),
    ("tap_attack_result", "tap_attack_program_dependencies"),
    ("library_creature_arrival", "arrival_program_dependencies"),
    ("combat_damage_controller_reflection", "reflection_runtime_dependencies"),
    ("received_damage_watch", "watched_damage_runtime_dependencies"),
    ("creature_power_damage_capability_shapes", "entry_fight_draw_program_dependencies"),
    ("combat_receiving_life", "combat_receiving_life_runtime_dependencies"),
    ("source_subtype_progression", "ring_damage_outcome_program_dependencies"),
    ("paid_creature_library_search", "paid_creature_search_program_dependencies"),
    ("paid_artifact_library_search", "paid_artifact_search_runtime_dependencies"),
    ("faction_trigger_shapes", "faction_trigger_runtime_dependencies"),
    ("opponent_draw_followup", "distinct_draw_runtime_dependencies"),
)
_EVENT_OUTCOME_POST_SUBTYPE_RESOLVERS = (
    ("fixed_opponent_land_search", "opponent_land_search_program_dependencies"),
    ("created_token_fights", "created_token_fight_program_dependencies"),
    ("repeated_apnap_payment", "payment_round_program_dependencies"),
    ("private_search_play", "private_search_play_program_dependencies"),
    ("bargain_search", "bargain_search_program_dependencies"),
    ("library_search_capability_shapes", "target_player_basic_land_search_runtime_dependencies"),
    ("library_search_capability_shapes", "creature_subset_mana_value_search_runtime_dependencies"),
    ("library_search_capability_shapes", "creature_stat_library_search_runtime_dependencies"),
    ("exiled_target_search_shapes", "exiled_target_search_runtime_dependencies"),
    ("library_search_capability_shapes", "recruiting_library_search_runtime_dependencies"),
    ("library_search_capability_shapes", "literal_name_any_number_runtime_dependencies"),
    ("library_search_capability_shapes", "target_name_library_search_runtime_dependencies"),
    ("search_source_counter", "runtime_dependencies"),
    ("dragon_graveyard_search_copy", "dragon_graveyard_copy_search_runtime_dependencies"),
    ("extra_turn_shapes", "opponent_color_extra_turn_runtime_dependencies"),
    ("extra_turn_shapes", "fixed_extra_turn_end_step_loss_runtime_dependencies"),
)
_EVENT_OUTCOME_TAIL_RESOLVERS = (
    ("private_hand_entry_shapes", "draw_then_land_entry_runtime_dependencies"),
    ("shared_type_library", "mandatory_shared_type_cast_program_dependencies"),
    ("event_counter_threshold", "source_depletion_counter_program_dependencies"),
    ("paid_noncreature_counter_transform", "paid_cast_transform_runtime_dependencies"),
)


def _first_runtime_dependency(program, resolvers):
    for module_name, attr_name in resolvers:
        resolver = getattr(import_module(f"{__package__}.{module_name}"), attr_name)
        if dependencies := resolver(program):
            return dependencies
    return ()


def event_outcome_runtime_dependencies(program):
    if dependencies := _first_runtime_dependency(program, _EVENT_OUTCOME_PRE_YANGCHEN_RESOLVERS):
        return dependencies
    from .legend_of_yangchen import YANGCHEN_CH1_OPERATION, yangchen_ch1_dependencies
    if any(effect.get("op") == YANGCHEN_CH1_OPERATION for effect in getattr(program, "effects", ())):
        required = yangchen_ch1_dependencies(program.effects, program.target_schema)
        if not required:
            raise ValueError("Yangchen chapter I requires its exact APNAP exile choice")
        return required
    if dependencies := _first_runtime_dependency(program, _EVENT_OUTCOME_PRE_SUBTYPE_RESOLVERS):
        return dependencies
    from .controlled_subtype_damage_batch import controlled_subtype_damage_runtime_dependencies
    if (grouped := controlled_subtype_damage_runtime_dependencies(program)) is not None:
        return grouped
    if dependencies := _first_runtime_dependency(program, _EVENT_OUTCOME_POST_SUBTYPE_RESOLVERS):
        return dependencies
    controller_draw = controller_life_loss_draw_node_capabilities(
        effects=program.effects, target_schema=program.target_schema,
    )
    if (CONTROLLER_LIFE_LOSS_DRAW_MECHANIC in program.coverage
            or (program.event == LIFE_LOSS_EVENT and controller_draw)):
        return _controller_life_loss_draw_program_dependencies(program, controller_draw)
    if (program.event == LIFE_LOSS_EVENT or LIFE_LOSS_CAPABILITY in program.capability_dependencies
            or OPPONENT_LIFE_LOSS_MECHANIC in program.coverage):
        return _opponent_life_loss_program_dependencies(program)
    if _requires_cast_trigger_sacrifice_counter(program):
        return _cast_trigger_sacrifice_counter_program_dependencies(program)
    if _requires_cast_event_counter_birds(program):
        return _cast_event_counter_birds_program_dependencies(program)
    if required := cast_reveal_counter_program_dependencies(program):
        return required
    if required := _first_runtime_dependency(program, _EVENT_OUTCOME_TAIL_RESOLVERS):
        return required
    return _conditional_event_outcome_dependencies(program)


def _conditional_event_outcome_dependencies(program):
    if uses_zero_mana_cast_condition(program.event_condition):
        _validate_zero_mana_cast_result(program)
    required = set()
    for effect in program.effects:
        if not isinstance(effect, Mapping): continue
        if effect.get('op') == 'offer_optional_mana_payment' and effect.get('schema_version') == 6:
            from ..cast_source_sacrifice_payment import cast_source_sacrifice_runtime_dependencies
            required.update(cast_source_sacrifice_runtime_dependencies(program,effect))
        if effect.get('op') == 'counter_stack_target' and effect.get('stack') == '$context.stack':
            if (dict(effect) == _COUNTER and program.target_schema is None
                    and program.event == 'object.became_target' and program.active_zone == 'battlefield'
                    and program.event_condition == {'field': 'card', 'op': 'eq', 'value': '$source.ref'}):
                from .target_announcements import TARGET_ANNOUNCEMENT_CAPABILITY
                from .trigger_limits import TRIGGER_ONCE_PER_TURN_CAPABILITY
                required.update((TARGET_ANNOUNCEMENT_CAPABILITY, TRIGGER_ONCE_PER_TURN_CAPABILITY,
                                 'stack.counter.effect'))
            elif (dict(effect) != _COUNTER or program.target_schema is not None or program.event != 'spell.cast'
                    or program.active_zone not in {'battlefield','command'}):
                raise ValueError('Cast-event counter requires the sealed cast spell and nontargeted trigger')
            else:
                required.update((CAST_EVENT_COUNTER_CAPABILITY, 'stack.counter.effect', 'trigger.event.normalized_spell_cast'))
        if effect.get('op') == 'lose_game':
            if effect.get("player") == "$target.0":
                if (not _is_target_player_loss(program.effects, program.target_schema)
                        or (program.event, program.active_zone) not in {("activate", "battlefield"), ("resolve", "stack")}
                        or program.event_condition is not None):
                    raise ValueError("Targeted game loss requires one announced active player and one exact effect")
                required.update(_TARGET_PLAYER_LOSS_DEPENDENCIES)
                continue
            if effect.get("player") == "$controller":
                if (tuple(program.effects) != (_SOURCE_DEPARTURE_LOSS,)
                        or (program.event, program.active_zone) != ("permanent.leave.self", "battlefield")
                        or program.target_schema is not None or program.event_condition is not None):
                    raise ValueError("Controller game loss requires the original battlefield departure trigger")
                required.update(_SOURCE_DEPARTURE_LOSS_DEPENDENCIES)
                continue
            from .event_player_result_shapes import _event_player_reference_is_closed
            if (dict(effect) != _LOSS or program.target_schema is not None
                    or program.active_zone not in {'battlefield','command'}
                    or not _event_player_reference_is_closed(program, '$context.target')):
                raise ValueError('Player game loss requires its sealed damaged-player occurrence')
            required.add(PLAYER_LOSS_CAPABILITY)
    return tuple(sorted(required))


def event_outcome_program_is_closed(program):
    from .private_hand_entry_shapes import DRAW_THEN_LAND_ENTRY_CAPABILITY
    from ..meld_model import MELD_CAPABILITY
    from .combat_receiving_life import uses_combat_receiving_life
    from .faction_trigger_model import FACTION_DRAW_CAPABILITY
    from .opponent_draw_followup import DISTINCT_DRAW_CAPABILITY
    from .event_counter_threshold import SOURCE_DEPLETION_THRESHOLD_CAPABILITY
    from .paid_noncreature_counter_transform import CAPABILITY as PAID_CAST_TRANSFORM_CAPABILITY

    try: required = event_outcome_runtime_dependencies(program)
    except (TypeError,ValueError): return False
    return (
        bool(required)
        and (len(program.effects) == 1 or MELD_CAPABILITY in required or uses_combat_receiving_life(program.effects)
             or CAST_TRIGGER_SACRIFICE_COUNTER_CAPABILITY in required
             or CAST_EVENT_COUNTER_BIRDS_CAPABILITY in required
             or DRAW_THEN_LAND_ENTRY_CAPABILITY in required
             or SOURCE_DEPLETION_THRESHOLD_CAPABILITY in required
             or PAID_CAST_TRANSFORM_CAPABILITY in required
             or FACTION_DRAW_CAPABILITY in required
             or DISTINCT_DRAW_CAPABILITY in required)
        and set(required).issubset(program.capability_dependencies)
    )


def activation_and_trigger_capabilities(effects, target_schema, mechanics, cost_schema):
    from .activated_cant_be_regenerated import (
        MECHANIC as ACTIVATED_CANT_BE_REGEN_MECHANIC,
        OPERATION as TEMPORARY_KEYWORD_GRANT,
        activated_cant_be_regenerated_dependencies,
    )

    # An unregenerable destruction is a different operation from granting
    # a prohibition through the end of the turn. Let its own owner validate it.
    if ACTIVATED_CANT_BE_REGEN_MECHANIC in mechanics and any(
        isinstance(effect, Mapping) and effect.get("op") == TEMPORARY_KEYWORD_GRANT for effect in effects
    ):
        if cost_schema is not None or target_schema is None:
            return ()
        try:
            return activated_cant_be_regenerated_dependencies(
                effects, target_schema=target_schema,
            )
        except ValueError:
            return ()
    from .exile_self_and_nonflying_attacker import (
        MECHANIC as EXILE_NONFLYING_TOP_MECH,
        exile_self_and_nonflying_attacker_node_capabilities as _exile_nonflying_top_caps,
    )

    if EXILE_NONFLYING_TOP_MECH in mechanics:
        return _exile_nonflying_top_caps(
            effects=effects, target_schema=target_schema, mechanic_ids=mechanics, cost_schema=cost_schema
        )

    from .etb_mill_return_type_or_counter import (
        MECHANIC as ETB_MILL_RETURN_MECH,
        etb_mill_return_type_or_counter_node_capabilities,
    )

    if ETB_MILL_RETURN_MECH in mechanics:
        if cost_schema is not None:
            return ()
        return etb_mill_return_type_or_counter_node_capabilities(effects, target_schema)

    from .verse_counter_upkeep_enchantment import (
        MODE_MECHANICS as VERSE_SAC_MECHANICS,
        UPKEEP_MECHANIC as VERSE_UPKEEP_MECHANIC,
        verse_counter_sacrifice_node_capabilities,
        verse_counter_upkeep_node_capabilities,
    )

    if VERSE_UPKEEP_MECHANIC in mechanics:
        return verse_counter_upkeep_node_capabilities(effects, target_schema) if cost_schema is None else ()
    if any(m in mechanics for m in VERSE_SAC_MECHANICS.values()):
        return verse_counter_sacrifice_node_capabilities(effects)

    from .etb_each_opponent_effect import (
        OPPONENT_TOKEN_MECHANIC as ETB_OPP_TOKEN_MECH,
        PARTY_DRAIN_MECHANIC as ETB_PARTY_DRAIN_MECH,
        etb_each_opponent_effect_node_capabilities,
    )

    if ETB_OPP_TOKEN_MECH in mechanics or ETB_PARTY_DRAIN_MECH in mechanics:
        if cost_schema is not None:
            return ()
        return etb_each_opponent_effect_node_capabilities(effects, target_schema)

    from .next_loyalty_ability_copy import (
        MECHANIC as NEXT_LOYALTY_COPY_MECH,
        next_loyalty_ability_copy_node_capabilities,
    )

    if NEXT_LOYALTY_COPY_MECH in mechanics:
        return next_loyalty_ability_copy_node_capabilities(
            effects=effects, target_schema=target_schema, cost_schema=cost_schema,
        )

    from .attack_return_linked_exile import (
        MECHANIC as ATTACK_RETURN_LINKED_EXILE_MECH,
        attack_return_linked_exile_node_capabilities,
    )

    if ATTACK_RETURN_LINKED_EXILE_MECH in mechanics:
        return attack_return_linked_exile_node_capabilities(
            effects=effects, target_schema=target_schema, cost_schema=cost_schema,
        )

    from .etb_or_attack_triggers import (
        MECHANIC as ETB_OR_ATTACK_MECH,
        etb_or_attack_node_capabilities,
    )

    if ETB_OR_ATTACK_MECH in mechanics:
        return etb_or_attack_node_capabilities(
            effects=effects, target_schema=target_schema, mechanic_ids=mechanics, cost_schema=cost_schema
        )
    return None


def _entry_and_combat_capabilities(effects, target_schema, mechanics, cost_schema):
    from .dual_opponent_offering import (
        MECHANIC as DUAL_OFFERING_MECH,
        dual_opponent_node_capabilities,
    )
    from .variable_mv_gy_exile_token import (
        MECHANIC as VAR_MV_EXILE_MECH,
        variable_mv_gy_exile_token_node_capabilities,
    )
    from .opponent_attack_treasure_trigger import (
        MECHANIC as OPP_ATTACK_TREASURE_MECH,
        opponent_attack_treasure_node_capabilities,
    )
    from .unplayed_opponent_land_entry import (
        MECHANIC as UNPLAYED_OPP_LAND_MECH,
        unplayed_opponent_land_entry_node_capabilities,
    )
    from .planeswalker_entry_loyalty_counter import (
        MECHANIC as PW_ENTRY_LOYALTY_MECH,
        planeswalker_entry_loyalty_node_capabilities,
    )
    from .graveyard_upkeep_die_roll import (
        MECHANIC as GY_DIE_ROLL_MECH,
        graveyard_upkeep_die_roll_node_capabilities,
    )
    from .alone_combat_death_exile import (
        MECHANIC as ALONE_DEATH_EXILE_MECH,
        alone_combat_death_exile_node_capabilities,
    )
    from .soulbond_death_return import (
        MECHANIC as SELF_DEATH_UPKEEP_MECH,
        self_death_next_upkeep_return_node_capabilities,
    )
    from .opponent_exile_greatest_mv import (
        MECHANIC as OPP_EXILE_MV_MECH,
        node_capabilities as opp_exile_mv_node_capabilities,
    )
    from .etb_each_kind_counter_adjust import (
        MECHANIC as ETB_EACH_KIND_ADJUST_MECH,
        etb_each_kind_counter_adjust_node_capabilities,
    )
    from .etb_sacrifice_unless_random_discard import (
        MECHANIC as ETB_SAC_RAND_DISCARD_MECH,
        etb_sacrifice_unless_random_discard_node_capabilities,
    )
    from .reveal_hand_draw_per_match import (
        MECHANIC as REVEAL_HAND_DRAW_MECH,
        reveal_hand_draw_per_match_node_capabilities,
    )
    from .prevent_all_damage_loses_ability import (
        MECHANIC as PREVENT_LOSES_MECH,
        prevent_all_damage_loses_ability_dependencies,
    )
    from .mana_activation_limit_eot_sacrifice import (
        MECHANIC as MANA_LIMIT_SAC_MECH,
        mana_activation_limit_eot_sacrifice_dependencies,
    )
    from .each_player_draw_up_to_or_gain_life import (
        MECHANIC as EACH_DRAW_LIFE_MECH,
        each_player_draw_up_to_or_gain_life_node_capabilities,
    )
    from .tap_any_number_creatures_gain_life import (
        MECHANIC as TAP_ANY_LIFE_MECH,
        tap_any_number_creatures_gain_life_node_capabilities,
    )
    from .blocked_shrink_beyond_first import (
        MECHANIC as BLOCKED_SHRINK_MECH,
        blocked_shrink_beyond_first_node_capabilities,
    )
    from .etb_any_player_sac_land_top_library import (
        MECHANIC as ETB_ANY_SAC_LAND_MECH,
        etb_any_player_sac_land_top_library_node_capabilities,
    )
    from .etb_each_may_discard_search_basic import (
        MECHANIC as ETB_DISCARD_SEARCH_BASIC_MECH,
        etb_each_may_discard_search_basic_node_capabilities,
    )

    if DUAL_OFFERING_MECH in mechanics:
        return dual_opponent_node_capabilities(effects, target_schema, cost_schema)
    if VAR_MV_EXILE_MECH in mechanics:
        return variable_mv_gy_exile_token_node_capabilities(effects=effects, target_schema=target_schema)
    if OPP_ATTACK_TREASURE_MECH in mechanics:
        return opponent_attack_treasure_node_capabilities(
            effects=effects, target_schema=target_schema, mechanic_ids=mechanics, cost_schema=cost_schema
        )
    if UNPLAYED_OPP_LAND_MECH in mechanics:
        return unplayed_opponent_land_entry_node_capabilities(
            effects, target_schema, cost_schema=cost_schema, mechanic_ids=mechanics
        )
    if PW_ENTRY_LOYALTY_MECH in mechanics:
        return planeswalker_entry_loyalty_node_capabilities(
            effects=effects, target_schema=target_schema, mechanic_ids=mechanics, cost_schema=cost_schema
        )
    if GY_DIE_ROLL_MECH in mechanics:
        return graveyard_upkeep_die_roll_node_capabilities(
            effects=effects, target_schema=target_schema, mechanic_ids=mechanics, cost_schema=cost_schema
        )
    if ALONE_DEATH_EXILE_MECH in mechanics:
        return alone_combat_death_exile_node_capabilities(
            effects=effects, target_schema=target_schema, mechanic_ids=mechanics, cost_schema=cost_schema
        )
    if SELF_DEATH_UPKEEP_MECH in mechanics:
        return self_death_next_upkeep_return_node_capabilities(effects, target_schema, mechanics) if cost_schema is None else ()
    if OPP_EXILE_MV_MECH in mechanics:
        return (
            opp_exile_mv_node_capabilities(
                effects=effects, target_schema=target_schema, mechanic_ids=mechanics,
            )
            if cost_schema is None else ()
        )
    if ETB_EACH_KIND_ADJUST_MECH in mechanics:
        return etb_each_kind_counter_adjust_node_capabilities(
            effects=effects, target_schema=target_schema, mechanic_ids=mechanics, cost_schema=cost_schema
        )
    if ETB_SAC_RAND_DISCARD_MECH in mechanics:
        return etb_sacrifice_unless_random_discard_node_capabilities(effects, target_schema) if cost_schema is None else ()
    if REVEAL_HAND_DRAW_MECH in mechanics:
        return reveal_hand_draw_per_match_node_capabilities(effects, target_schema) if cost_schema is None else ()
    if PREVENT_LOSES_MECH in mechanics:
        return prevent_all_damage_loses_ability_dependencies(effects) if target_schema is None else ()
    if MANA_LIMIT_SAC_MECH in mechanics:
        return mana_activation_limit_eot_sacrifice_dependencies(effects) if target_schema is None else ()
    if EACH_DRAW_LIFE_MECH in mechanics:
        return each_player_draw_up_to_or_gain_life_node_capabilities(effects, target_schema) if cost_schema is None else ()
    if TAP_ANY_LIFE_MECH in mechanics:
        return tap_any_number_creatures_gain_life_node_capabilities(effects, target_schema) if cost_schema is None else ()
    if BLOCKED_SHRINK_MECH in mechanics:
        return blocked_shrink_beyond_first_node_capabilities(
            effects=effects, target_schema=target_schema, mechanic_ids=mechanics, cost_schema=cost_schema
        )
    if ETB_ANY_SAC_LAND_MECH in mechanics:
        return etb_any_player_sac_land_top_library_node_capabilities(effects, target_schema) if cost_schema is None else ()
    if ETB_DISCARD_SEARCH_BASIC_MECH in mechanics:
        return etb_each_may_discard_search_basic_node_capabilities(effects, target_schema, cost_schema)
    return None


def _upkeep_and_damage_capabilities(effects, target_schema, mechanics, cost_schema):
    from .upkeep_destroy_least_power_self_sac import (
        MECHANIC as UPKEEP_LEAST_POWER_MECH,
        upkeep_destroy_least_power_node_capabilities,
    )
    from .upkeep_counter_and_mill_copy import (
        AVEN_MECHANIC as UPKEEP_COUNTER_PT_KW_MECH,
        SHADOW_KIN_MECHANIC as UPKEEP_MILL_COPY_MECH,
        upkeep_counter_set_pt_keyword_node_capabilities,
        upkeep_each_mill_exile_copy_node_capabilities,
    )
    from .exile_self_and_nonflying_attacker import (
        MECHANIC as EXILE_NONFLYING_MECH,
        exile_self_and_nonflying_attacker_node_capabilities,
    )
    from .end_step_damaged_opponent_counter import (
        DEPENDENCIES as END_STEP_DMG_CTR_DEPS,
        MECHANIC as END_STEP_DMG_CTR_MECH,
        validate_effect_dict as validate_end_step_dmg_ctr_effect,
    )
    from .end_step_combat_name_life_loss import (
        DEPENDENCIES as END_STEP_COMBAT_NAME_LIFE_LOSS_DEPS,
        MECHANIC as END_STEP_COMBAT_NAME_LIFE_LOSS_MECH,
        validate_effect_dict as validate_end_step_combat_name_life_loss_effect,
    )
    from .etb_damage_and_tap_matching import (
        DEPENDENCIES as ETB_DMG_TAP_MATCHING_DEPS,
        MECHANIC as ETB_DMG_TAP_MATCHING_MECH,
        validate_effect_dict as validate_etb_dmg_tap_matching_effect,
    )
    from .dies_distribute_source_counters import (
        MECHANIC as DIES_DIST_CTR_MECH,
        dies_distribute_source_counters_node_capabilities,
    )

    if UPKEEP_LEAST_POWER_MECH in mechanics:
        return upkeep_destroy_least_power_node_capabilities(effects, target_schema) if cost_schema is None else ()
    if UPKEEP_COUNTER_PT_KW_MECH in mechanics:
        return (
            upkeep_counter_set_pt_keyword_node_capabilities(
                effects=effects, target_schema=target_schema, mechanic_ids=mechanics
            )
            if cost_schema is None
            else ()
        )
    if UPKEEP_MILL_COPY_MECH in mechanics:
        return (
            upkeep_each_mill_exile_copy_node_capabilities(
                effects=effects, target_schema=target_schema, mechanic_ids=mechanics
            )
            if cost_schema is None
            else ()
        )
    if EXILE_NONFLYING_MECH in mechanics:
        return exile_self_and_nonflying_attacker_node_capabilities(
            effects=effects, target_schema=target_schema, mechanic_ids=mechanics, cost_schema=cost_schema
        )
    if END_STEP_DMG_CTR_MECH in mechanics:
        if cost_schema is not None or target_schema is not None or len(effects) != 1:
            return ()
        try:
            validate_end_step_dmg_ctr_effect(effects[0])
            return END_STEP_DMG_CTR_DEPS
        except (TypeError, ValueError, KeyError):
            return ()
    if END_STEP_COMBAT_NAME_LIFE_LOSS_MECH in mechanics:
        if cost_schema is not None or target_schema is not None or len(effects) != 1:
            return ()
        try:
            validate_end_step_combat_name_life_loss_effect(effects[0])
            return END_STEP_COMBAT_NAME_LIFE_LOSS_DEPS
        except (TypeError, ValueError, KeyError):
            return ()
    if ETB_DMG_TAP_MATCHING_MECH in mechanics:
        if cost_schema is not None or target_schema is not None or len(effects) != 1:
            return ()
        try:
            validate_etb_dmg_tap_matching_effect(effects[0])
            return ETB_DMG_TAP_MATCHING_DEPS
        except (TypeError, ValueError, KeyError):
            return ()
    if DIES_DIST_CTR_MECH in mechanics:
        return dies_distribute_source_counters_node_capabilities(
            effects=effects, target_schema=target_schema, mechanics=mechanics, cost_schema=cost_schema
        )
    return None


def _cast_and_counter_capabilities(effects, target_schema, mechanics, cost_schema):
    from .variable_kicker_effects import (
        ALL_MECHANICS as VK_ALL_MECHS,
        variable_kicker_node_capabilities,
    )
    from .etb_if_madness_paid_return_gy import (
        MECHANIC as ETB_MADNESS_GY_MECH,
        etb_if_madness_paid_return_gy_node_capabilities,
    )
    from .etb_grouped_target_counters import (
        MECHANIC as ETB_GROUPED_COUNTERS_MECH,
        etb_grouped_target_counters_node_capabilities,
    )
    from .etb_divided_damage_per_controller_power import (
        MECHANIC as ETB_DIVIDED_DAMAGE_MECH,
        etb_divided_damage_node_capabilities,
    )
    from .adjust_time_counter_choice import (
        MECHANIC as ADJUST_TIME_COUNTER_MECH,
        adjust_time_counter_choice_node_capabilities,
    )
    from .adjust_time_counters import (
        MECHANIC as ADJUST_TIME_COUNTERS_MECH,
        adjust_time_counters_node_capabilities,
    )
    from .return_nonland_or_suspended import (
        MECHANIC as RETURN_NONLAND_SUSP_MECH,
        return_nonland_or_suspended_node_capabilities,
    )
    from .combat_damage_remove_time_counters import (
        MECHANIC as CDRTC_MECH,
        combat_damage_remove_time_counters_node_capabilities,
    )
    from .vehicle_crew_attack_tokens import (
        VEHICLE_ATTACK_CREW_TREASURE_MECHANIC as VACT_MECH,
        vehicle_attack_crew_treasure_node_capabilities,
    )
    from .partner_reference_triggers import (
        PARTNER_CAST_DRAW_MECHANIC as PCD_MECH,
        SAGA_REVEAL_PARTNER_MECHANIC as SRP_MECH,
        partner_cast_draw_node_capabilities,
        saga_reveal_partner_node_capabilities,
    )
    from .suspend_cost_hand_cast import (
        MECHANIC as SCHC_MECH,
        suspend_cost_hand_cast_node_capabilities,
    )
    from .opponent_turn_spell_suspend import (
        MECHANIC as OTSS_MECH,
        opponent_turn_spell_suspend_node_capabilities,
    )
    from .external_suspend_grant import (
        MECHANIC as ESG_MECH,
        external_suspend_grant_node_capabilities,
    )
    from .commander_return_choice import (
        COMMANDER_RETURN_MECHANIC as CMD_RET_MECH,
        commander_return_node_capabilities,
    )

    if any(m in mechanics for m in VK_ALL_MECHS):
        return variable_kicker_node_capabilities(effects, target_schema, cost_schema)
    if ETB_MADNESS_GY_MECH in mechanics:
        return etb_if_madness_paid_return_gy_node_capabilities(effects, target_schema, cost_schema)
    if ETB_GROUPED_COUNTERS_MECH in mechanics:
        return etb_grouped_target_counters_node_capabilities(
            effects=effects,
            target_schema=target_schema,
            cost_schema=cost_schema,
        )
    if ETB_DIVIDED_DAMAGE_MECH in mechanics:
        return etb_divided_damage_node_capabilities(
            effects=effects,
            target_schema=target_schema,
            cost_schema=cost_schema,
        )
    if ADJUST_TIME_COUNTER_MECH in mechanics:
        return adjust_time_counter_choice_node_capabilities(
            effects=effects, target_schema=target_schema, mechanic_ids=mechanics, cost_schema=cost_schema
        )
    if ADJUST_TIME_COUNTERS_MECH in mechanics:
        return adjust_time_counters_node_capabilities(
            effects=effects, target_schema=target_schema, mechanic_ids=mechanics, cost_schema=cost_schema
        )
    if RETURN_NONLAND_SUSP_MECH in mechanics:
        return return_nonland_or_suspended_node_capabilities(
            effects=effects, target_schema=target_schema, mechanic_ids=mechanics, cost_schema=cost_schema
        )
    if CDRTC_MECH in mechanics:
        return combat_damage_remove_time_counters_node_capabilities(
            effects=effects, target_schema=target_schema, mechanic_ids=mechanics, cost_schema=cost_schema
        )
    if VACT_MECH in mechanics:
        return vehicle_attack_crew_treasure_node_capabilities(
            effects=effects, target_schema=target_schema, mechanic_ids=mechanics,
        )
    if PCD_MECH in mechanics:
        return partner_cast_draw_node_capabilities(
            effects=effects, target_schema=target_schema, mechanic_ids=mechanics,
        )
    if SRP_MECH in mechanics:
        return saga_reveal_partner_node_capabilities(
            effects=effects, target_schema=target_schema, mechanic_ids=mechanics,
        )
    if SCHC_MECH in mechanics:
        return suspend_cost_hand_cast_node_capabilities(
            effects=effects, target_schema=target_schema, mechanic_ids=mechanics, cost_schema=cost_schema,
        )
    if OTSS_MECH in mechanics:
        return opponent_turn_spell_suspend_node_capabilities(
            effects=effects, target_schema=target_schema, mechanic_ids=mechanics, cost_schema=cost_schema,
        )
    if ESG_MECH in mechanics:
        return external_suspend_grant_node_capabilities(
            effects=effects, target_schema=target_schema, mechanic_ids=mechanics, cost_schema=cost_schema,
        )
    if CMD_RET_MECH in mechanics:
        return commander_return_node_capabilities(
            effects=effects, target_schema=target_schema, mechanic_ids=mechanics,
        )
    return None


def controller_choice_spell_capabilities(effects, target_schema, mechanics, cost_schema):
    """Match the untargeted choice specified by a spell before any choices are supplied."""
    from . import choose_per_power_destroy_rest, reanimate_each_player_decayed_zombie

    owners = [
        owner for owner in (choose_per_power_destroy_rest, reanimate_each_player_decayed_zombie)
        if owner.MECHANIC in mechanics
    ]
    if not owners:
        return None
    if len(owners) != 1 or target_schema is not None or cost_schema is not None or len(effects) != 1:
        return ()
    owner, = owners
    effect = effects[0]
    if (
        not isinstance(effect, Mapping) or set(effect) != {"op", "version", "player"}
        or effect["op"] != owner.OPERATION
        or type(effect["version"]) is not int or effect["version"] != owner.SCHEMA_VERSION
        or effect["player"] != "$controller"
    ):
        return ()
    return owner.DEPENDENCIES


def _target_and_zone_capabilities(effects, target_schema, mechanics, cost_schema):
    from .corrupted_opponent_check import (
        MECHANIC as CORRUPTED_REANIMATE_MECH,
        node_dependencies as corrupted_reanimate_node_capabilities,
    )
    from .enchanted_death_lesser_mv_hand import (
        MECHANIC as ENCHANTED_DEATH_MECH,
        enchanted_death_lesser_mv_node_capabilities,
    )
    from .reveal_top_split_hand_graveyard import (
        MECHANIC as REVEAL_SPLIT_MECH,
        reveal_top_split_hand_graveyard_node_capabilities,
    )
    from .etb_look_top_keep_one_mill_rest import (
        MECHANIC as ETB_LOOK_KEEP_MILL_MECH,
        etb_look_top_keep_one_mill_rest_node_capabilities,
    )
    from .etb_opponent_sacrifice_unless_pay import (
        MECHANIC as ETB_OPP_SAC_PAY_MECH,
        etb_opponent_sacrifice_unless_pay_node_capabilities,
    )
    from .etb_hand_exile_until_ltb import (
        MECHANIC as ETB_HAND_EXILE_MECH,
        etb_hand_exile_node_capabilities,
        ltb_hand_return_node_capabilities,
    )
    from .scheduled_upkeep_counter_toggle_reflexive import upkeep_counter_toggle_node_capabilities
    from .scheduled_end_step_life_loss_draw import end_step_life_loss_draw_node_capabilities
    from .flying_attack_dragon_transform import flying_attack_dragon_node_capabilities
    from .countered_creature_dies_delayed_return import countered_death_return_node_capabilities
    from .monarch_combat_hand_tax import monarch_combat_hand_tax_node_capabilities
    from .will_of_the_council_etb import will_of_the_council_etb_node_capabilities
    from .cast_coin_bounce_or_copy import MECHANIC as CCBC_MECH, cast_coin_bounce_or_copy_node_capabilities
    from .cast_from_hand_attacked_rebound import MECHANIC as CFHAR_MECH, grant_spell_rebound_node_capabilities
    from .mutate_exile_until_permanent import MECHANIC as MEUP_MECH, mutate_exile_until_permanent_node_capabilities
    from .dynamic_scavenge import MECHANIC as DYN_SCAV_MECH, dynamic_scavenge_node_capabilities
    from .kicker_sac_land_prevention import (
        FIELD as KSLP_FIELD,
        kicked_divided_prevention_node_capabilities,
    )
    from .etb_counter_on_convoke_payers import (
        MECHANIC as ETB_CONVOKE_PAYERS_MECH,
        etb_counter_on_convoke_payers_node_capabilities,
    )
    from .dies_create_token_triggers import (
        MULTI_TOKEN_AURA_MECHANIC as DCT_MULTI_MECH,
        TOKEN_UPKEEP_RETURN_NAMED_MECHANIC as DCT_UPKEEP_MECH,
        dies_create_token_node_capabilities,
    )
    from .opponent_choose_lone_blocker import (
        MECHANIC as OCLB_MECH,
        opponent_choose_lone_blocker_node_capabilities,
    )
    from .search_opp_lib_onto_bf import (
        MECHANIC as SEARCH_OPP_LIB_MECH,
        search_opp_lib_onto_bf_node_capabilities,
    )
    from .search_lib_any_number_exile import (
        MECHANIC as SEARCH_LIB_EXILE_MECH,
        search_lib_any_number_exile_node_capabilities,
    )

    choice = controller_choice_spell_capabilities(effects, target_schema, mechanics, cost_schema)
    if choice is not None:
        return choice
    if caps := upkeep_counter_toggle_node_capabilities(effects, target_schema, mechanics):
        return caps
    if caps := end_step_life_loss_draw_node_capabilities(effects, target_schema, mechanics):
        return caps
    if caps := flying_attack_dragon_node_capabilities(effects=effects, target_schema=target_schema, mechanic_ids=mechanics):
        return caps if cost_schema is None else ()
    if caps := countered_death_return_node_capabilities(effects=effects, target_schema=target_schema, mechanic_ids=mechanics):
        return caps if cost_schema is None else ()
    if caps := monarch_combat_hand_tax_node_capabilities(effects=effects, target_schema=target_schema, mechanic_ids=mechanics):
        return caps if cost_schema is None else ()
    if caps := will_of_the_council_etb_node_capabilities(effects=effects, target_schema=target_schema, mechanic_ids=mechanics):
        return caps if cost_schema is None else ()
    if CCBC_MECH in mechanics:
        return cast_coin_bounce_or_copy_node_capabilities(effects=effects, target_schema=target_schema, mechanic_ids=mechanics, cost_schema=cost_schema)
    if CFHAR_MECH in mechanics:
        return grant_spell_rebound_node_capabilities(effects=effects, target_schema=target_schema, mechanic_ids=mechanics, cost_schema=cost_schema)
    if MEUP_MECH in mechanics:
        return mutate_exile_until_permanent_node_capabilities(effects=effects, target_schema=target_schema, mechanic_ids=mechanics, cost_schema=cost_schema)
    if DYN_SCAV_MECH in mechanics:
        return dynamic_scavenge_node_capabilities(effects=effects, target_schema=target_schema, mechanic_ids=mechanics, cost_schema=cost_schema)
    if any(isinstance(e, dict) and KSLP_FIELD in e for e in effects):
        return kicked_divided_prevention_node_capabilities(
            effects=effects, target_schema=target_schema, mechanic_ids=mechanics,
        )
    if ETB_CONVOKE_PAYERS_MECH in mechanics:
        return etb_counter_on_convoke_payers_node_capabilities(
            effects=effects, target_schema=target_schema, cost_schema=cost_schema,
        )
    if DCT_MULTI_MECH in mechanics or DCT_UPKEEP_MECH in mechanics:
        return dies_create_token_node_capabilities(
            effects=effects, target_schema=target_schema, mechanic_ids=mechanics, cost_schema=cost_schema
        )
    if OCLB_MECH in mechanics:
        return opponent_choose_lone_blocker_node_capabilities(
            effects=effects, target_schema=target_schema, mechanic_ids=mechanics, cost_schema=cost_schema
        )
    if SEARCH_OPP_LIB_MECH in mechanics:
        return search_opp_lib_onto_bf_node_capabilities(
            effects, target_schema=target_schema, cost_schema=cost_schema, mechanics=mechanics
        )
    if SEARCH_LIB_EXILE_MECH in mechanics:
        return (
            search_lib_any_number_exile_node_capabilities(effects, target_schema)
            if cost_schema is None else ()
        )
    for mech, fn in (
        (CORRUPTED_REANIMATE_MECH, corrupted_reanimate_node_capabilities),
        (ENCHANTED_DEATH_MECH, enchanted_death_lesser_mv_node_capabilities),
        (REVEAL_SPLIT_MECH, reveal_top_split_hand_graveyard_node_capabilities),
        (ETB_LOOK_KEEP_MILL_MECH, etb_look_top_keep_one_mill_rest_node_capabilities),
        (ETB_OPP_SAC_PAY_MECH, etb_opponent_sacrifice_unless_pay_node_capabilities),
        (ETB_HAND_EXILE_MECH, lambda e, ts: etb_hand_exile_node_capabilities(e, ts) or ltb_hand_return_node_capabilities(e, ts)),
    ):
        if mech in mechanics:
            return fn(effects, target_schema) if cost_schema is None else ()
    return None


def extended_event_capabilities(effects, target_schema, mechanics, cost_schema):
    """A closed rejection is definitive. Continue only for an unrecognized mechanic."""
    for resolve in (
        _entry_and_combat_capabilities,
        _upkeep_and_damage_capabilities,
        _cast_and_counter_capabilities,
        _target_and_zone_capabilities,
    ):
        result = resolve(effects, target_schema, mechanics, cost_schema)
        if result is not None:
            return result
    return bound_trigger_result_capabilities(effects, target_schema, mechanics, cost_schema)
