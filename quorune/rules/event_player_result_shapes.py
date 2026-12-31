from __future__ import annotations

"""Capability closure for fixed untargeted event-addressed draw/life leaves."""

from ..compiler.event_player_results import (EVENT_PLAYER_RESULT_CAPABILITY,EVENT_PLAYER_RESULT_MECHANIC,
    EVENT_PLAYER_DAMAGE_CAPABILITY,EVENT_PLAYER_DAMAGE_MECHANIC)
from .mill_capability_shapes import fixed_mill_node_capabilities,mill_covered_mechanics
from .received_damage_events import is_creature_receiving_event
from ..event_player_result_values import (
    DAMAGED_PLAYER_ARTIFACT_TREASURE_CAPABILITY, DAMAGED_PLAYER_ARTIFACT_TREASURE_CONTEXT,
    DamagedPlayerArtifactObservation, damaged_player_artifact_treasure_effect, uses_damaged_player_artifact_treasures,
    EquippedCombatHandCountSpec, SPELL_CAST_COUNT_HISTORY, SpellCastCountLifeSpec,
    event_result_value_capabilities, uses_equipped_combat_hand_count, uses_spell_cast_count_life,
)
from ..public_history_query_model import public_history_query_value
from ..native_rules import native
from ..replacement.immutable import FrozenMap
from .condition_schema_common import (
    combat_player_damage_condition,
    opponent_instant_or_sorcery_condition,
)
from .effect_shape_walkers import nested_effects
from .death_controller_opponents import (
    death_opponent_node_capabilities, death_opponents_program_dependencies, uses_death_opponent_results,
)
from ..fractional_quantity_model import HALF_LIFE_CAPABILITY,HALF_LIFE_MECHANIC
from collections.abc import Mapping

from ..scalar_effect_amount_model import (
    SCALAR_AMOUNT_CAPABILITY,
    SCALAR_AMOUNT_KIND,
    ScalarAmountOrigin,
    ScalarEffectAmountSpec,
)
from ..received_damage_model import RECEIVED_DAMAGE_CAPABILITY, RECEIVED_DAMAGE_EVENT
from ..target_controller_information import (
    OCCURRENCE_CONTROLLER_ENTRY_EVENTS, OCCURRENCE_CONTROLLER_GRAVEYARD_EVENTS,
    TARGET_CONTROLLER_INFORMATION_CAPABILITY, is_occurrence_controller_reference, occurrence_controller_reference,
)


from ..unblocked_attacker_model import (
    UNBLOCKED_ATTACKER_CAPABILITY, UNBLOCKED_ATTACKER_EVENT, UNBLOCKED_DEFENDER_POISON_CAPABILITY,
    UNBLOCKED_DEFENDER_POISON_MECHANIC, UNBLOCKED_LIFE_ONE_NO_DAMAGE_CAPABILITIES,
    UNBLOCKED_LIFE_ONE_NO_DAMAGE_MECHANIC, intrinsic_unblocked_condition,
    intrinsic_unblocked_player_condition, unblocked_defender_life_one_no_damage_effects,
    unblocked_defender_poison_effect, UNBLOCKED_PLAYER_ATTACK_EVENT, UNBLOCKED_ATTACKER_PLAYER,
    unblocked_player_attack_condition, unblocked_source_control_effects,
)


OPPONENT_CREATURE_ENTRY_LOSS_CAPABILITY = "resolution.event_player.optional_opponent_creature_entry_loss"
OPPONENT_CREATURE_ENTRY_LOSS_VERSION = 11
OPPONENT_CREATURE_ENTRY_LOSS_TEMPLATE = "opponent-creature-entry-optional-loss-v1"
OPPONENT_CREATURE_ENTRY_CONDITION = {"field": "controller", "op": "ne", "value": "$source.controller"}


def _mapping_matches(actual, expected):
    return FrozenMap(actual or {}) == FrozenMap(expected)


def _has_plain_trigger_envelope(program, *, require_no_limit=False, require_no_target=False):
    return (
        program.cost_schema is None
        and not program.handlers
        and (not require_no_limit or program.trigger_limit is None)
        and (not require_no_target or program.target_schema is None)
    )


def _program_satisfies(program, required):
    return bool(required) and set(required) <= set(program.capability_dependencies)


def _program_dependencies_satisfied(program, resolver):
    try:
        return set(resolver(program)) <= set(program.capability_dependencies)
    except (TypeError, ValueError):
        return False


def _trusted_program(host, item):
    program = host.semantics.get(item.semantic_key) if item.semantic_key else None
    return program if program is not None and host.semantic_program_is_current_trusted(program) else None


def _require_in_game_effect(state, seat, effect, message):
    player = state.players.get(seat)
    if player is None:
        raise ValueError(message)
    return effect if player.in_game else None


def _matches_source_mana_tap_trigger(program, *, event, condition, require_no_limit=False):
    from ..replacement.immutable import thaw_value

    return (
        (program.event, program.active_zone) == (event, "battlefield")
        and _has_plain_trigger_envelope(program, require_no_limit=require_no_limit)
        and thaw_value(program.event_condition) == condition
        and len(program.effects) == 1
    )


def opponent_creature_entry_loss_effect(*, chooser="$controller", affected="$context.controller"):
    return {"op": "offer_optional_effect", "schema_version": OPPONENT_CREATURE_ENTRY_LOSS_VERSION,
            "player": chooser, "effects": [{"op": "lose_life", "player": affected, "amount": 1}]}


def uses_opponent_creature_entry_loss(effect):
    return (isinstance(effect, Mapping) and effect.get("op") == "offer_optional_effect"
            and effect.get("schema_version") == OPPONENT_CREATURE_ENTRY_LOSS_VERSION)


def opponent_creature_entry_loss_node_capabilities(effects, target_schema):
    if target_schema is not None or len(effects) != 1:
        return ()
    effect, = effects
    if (type(effect.get("schema_version")) is not int
            or FrozenMap(effect) != FrozenMap(opponent_creature_entry_loss_effect())
            or type(effect["effects"][0]["amount"]) is not int):
        return ()
    from ..compiler.optional_effect_templates import FIXED_OPTIONAL_EFFECT_CAPABILITY

    life = fixed_event_player_result_node_capabilities(
        effects=effect["effects"], target_schema=None, mechanic_ids=(EVENT_PLAYER_RESULT_MECHANIC,),
    )
    if not life:
        return ()
    return (OPPONENT_CREATURE_ENTRY_LOSS_CAPABILITY, FIXED_OPTIONAL_EFFECT_CAPABILITY,
            "trigger.effect.fixed_event", "trigger.event.normalized_zone_change", "trigger.placement.apnap", *life)


def opponent_creature_entry_loss_runtime_dependencies(program):
    marked = tuple(effect for effect in nested_effects((program.effects, program.handlers))
                   if uses_opponent_creature_entry_loss(effect))
    if not marked and OPPONENT_CREATURE_ENTRY_LOSS_CAPABILITY not in program.capability_dependencies:
        return ()
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE

    required = opponent_creature_entry_loss_node_capabilities(program.effects, program.target_schema)
    if (not required or marked != tuple(program.effects)
            or not _has_plain_trigger_envelope(program, require_no_limit=True)
            or not program.ability_id.startswith("trigger:")
            or (program.event, program.active_zone) != ("creature.enter", "battlefield")
            or not _mapping_matches(program.event_condition, OPPONENT_CREATURE_ENTRY_CONDITION)
            or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage
            or {"intervening_condition", "one_or_more_event_batch"}.intersection(program.coverage)):
        raise ValueError("Optional entry life loss requires its original singular opponent creature entry")
    return required


def require_opponent_creature_entry_loss_choice(host, item, actor, effect):
    if not uses_opponent_creature_entry_loss(effect):
        return
    from ..semantic_choices.model import SemanticChoiceError

    program = host.semantics.get(item.semantic_key) if item is not None else None
    context = item.context if item is not None else {}
    affected = context.get("controller")
    try:
        if (program is None or not host.semantic_program_is_current_trusted(program)
                or not opponent_creature_entry_loss_runtime_dependencies(program)
                or item.kind != "triggered_ability" or item.controller != actor or item.targets
                or context.get("currently_resolving") is not True
                or (context.get("event"), context.get("to")) != ("creature.enter", "battlefield")
                or "creature" not in context.get("types", ())
                or type(context.get("card_object_identity")) is not str or not context["card_object_identity"]
                or type(affected) is not str or affected not in host.state.players
                or type(effect.get("schema_version")) is not int
                or FrozenMap(effect) != FrozenMap(opponent_creature_entry_loss_effect(chooser=actor, affected=affected))):
            raise ValueError("Optional entry life loss lost its resolving controller or original affected player")
    except (KeyError, TypeError, ValueError) as exc:
        raise SemanticChoiceError(str(exc)) from exc


def damaged_player_poison(count):
    return {"op": "place_player_counters", "subjects": "target", "counter": "poison",
            "amount": count, "source": "$source", "target": "$context.target"}


def _damaged_player_poison_capabilities(effects, target_schema):
    if (target_schema is None and len(effects) == 1 and type(effects[0].get("amount")) is int
            and effects[0] in (damaged_player_poison(1), damaged_player_poison(2))):
        return (EVENT_PLAYER_RESULT_CAPABILITY, "counter.producer.fixed_player_effect",
                "trigger.event.normalized_damage", "trigger.placement.apnap")
    return ()


def _damaged_player_poison_dependencies(program):
    from ..compiler.fixed_public_event_trigger_bindings import source_damage_incarnation_condition

    expected = {"all": [
        {"field": "target_kind", "op": "eq", "value": "player"}, source_damage_incarnation_condition(),
    ]}
    if ((program.event, program.active_zone) != ("damage.dealt.self", "battlefield")
            or not _has_plain_trigger_envelope(program, require_no_limit=True)
            or not _mapping_matches(program.event_condition, expected)):
        return ()
    return _damaged_player_poison_capabilities(program.effects, program.target_schema)


def unblocked_defender_poison_node_capabilities(effects, target_schema):
    if (target_schema is not None or tuple(effects) != (unblocked_defender_poison_effect(),)
            or type(effects[0]["amount"]) is not int):
        return ()
    return (UNBLOCKED_DEFENDER_POISON_CAPABILITY, UNBLOCKED_ATTACKER_CAPABILITY,
            "counter.producer.fixed_player_effect")


def unblocked_defender_poison_program_capabilities(program):
    required = unblocked_defender_poison_node_capabilities(program.effects, program.target_schema)
    if (required and program.event == UNBLOCKED_ATTACKER_EVENT and program.active_zone == "battlefield"
            and _mapping_matches(program.event_condition, intrinsic_unblocked_condition())):
        return required
    return ()


def attached_attack_defender_rad_node_capabilities(effects, target_schema):
    from ..rad_counter_model import RAD_CAPABILITY, is_defending_player_rad_effect

    if target_schema is not None or len(effects) != 1 or not is_defending_player_rad_effect(effects[0]):
        return ()
    return (
        EVENT_PLAYER_RESULT_CAPABILITY,
        "counter.producer.fixed_player_effect",
        RAD_CAPABILITY,
        "attachment.reference.current_or_lki",
        "trigger.event.normalized_public_action",
        "trigger.placement.apnap",
    )


def attached_attack_defender_rad_program_capabilities(program):
    required = attached_attack_defender_rad_node_capabilities(program.effects, program.target_schema)
    expected = {"field": "source_attachment_target_ref", "op": "eq", "value": "$context.card"}
    if (
        required
        and (program.event, program.active_zone) == ("creature.attacks", "battlefield")
        and _has_plain_trigger_envelope(program, require_no_limit=True)
        and _mapping_matches(program.event_condition, expected)
    ):
        return required
    return ()


def _spell_cast_count_life_capabilities():
    return tuple(sorted({
        EVENT_PLAYER_RESULT_CAPABILITY, *SPELL_CAST_COUNT_HISTORY.capability_dependencies,
        "life.change.effect", "trigger.event.normalized_spell_cast", "trigger.placement.apnap",
    }))


def spell_cast_count_life_runtime_dependencies(program):
    effects = (*program.effects, *getattr(program, "handlers", ()))
    if not any(uses_spell_cast_count_life(effect) for effect in nested_effects(effects)):
        return ()
    if (
        (program.event, program.active_zone) != ("spell.cast", "battlefield")
        or program.target_schema is not None or getattr(program, "cost_schema", None) is not None
        or len(program.effects) != 1 or getattr(program, "handlers", ())
    ):
        raise ValueError("Spell-count life requires the complete battlefield cast trigger")
    spec = SpellCastCountLifeSpec.from_effect(program.effects[0])
    if program.event_condition != spec.event_condition:
        raise ValueError("Spell-count life requires its matching caster relation")
    return _spell_cast_count_life_capabilities()


def bind_spell_cast_count_life_effect(state, item, effect):
    if not uses_spell_cast_count_life(effect):
        return effect
    spec = SpellCastCountLifeSpec.from_effect(effect)
    if item.context.get("event") != "spell.cast":
        raise ValueError("Spell-count life lost its sealed cast occurrence")
    seat = item.controller if spec.recipient == "controller" else item.context.get("player")
    if type(seat) is not str or seat not in state.players:
        raise ValueError("Spell-count life lost its represented recipient")
    if not state.players[seat].in_game:
        return None
    count = public_history_query_value(state, seat, SPELL_CAST_COUNT_HISTORY)
    if type(count) is not int or count < 0:
        raise ValueError("Current spell-cast history is unavailable")
    if count == 0:
        return None
    return {"op": effect["op"], "player": seat, spec.amount_field: count}


_DRAWING_PLAYER_ONE_DAMAGE = {"op": "damage", "source": "$source", "target": "$context.player", "amount": 1}


def _is_drawing_player_one_damage(effect):
    return isinstance(effect, Mapping) and effect == _DRAWING_PLAYER_ONE_DAMAGE and type(effect["amount"]) is int


def is_optional_drawing_player_damage(effect):
    if (not isinstance(effect, Mapping) or set(effect) != {"op", "player", "effects"}
            or effect.get("op") != "offer_optional_effect" or effect.get("player") != "$controller"):
        return False
    effects = effect["effects"]
    return isinstance(effects, (tuple, list)) and len(effects) == 1 and _is_drawing_player_one_damage(effects[0])


def _optional_drawing_player_damage_runtime_dependencies(program):
    from ..characteristic_fragments import CharacteristicQuantityScope, CharacteristicQuantitySpec
    from ..continuous_conditions import (
        FIXED_PUBLIC_STATE_INTERVENING_CONDITION_FIELD, FIXED_PUBLIC_STATE_INTERVENING_COVERAGE,
        FixedPublicStateConditionKind, FixedPublicStateConditionSpec,
    )
    from ..object_predicate import ObjectQuerySpec
    from ..replacement.immutable import thaw_value

    red_permanent = FixedPublicStateConditionSpec(
        FixedPublicStateConditionKind.QUERY_COUNT_AT_LEAST, amount=1, schema_version=2,
        quantity=CharacteristicQuantitySpec(
            scope=CharacteristicQuantityScope.CONTROLLER_ZONE,
            query=ObjectQuerySpec(zones=("battlefield",), colors_all=("R",)),
        ),
    )
    expected = {"all": [
        {"field": "player", "op": "ne", "value": "$source.controller"},
        {"field": FIXED_PUBLIC_STATE_INTERVENING_CONDITION_FIELD, "op": "truthy", "value": True,
         "condition": red_permanent.to_dict()},
    ]}
    condition = thaw_value(program.event_condition)
    if (program.event != "card.drawn" or program.active_zone != "battlefield"
            or len(program.effects) != 1 or not is_optional_drawing_player_damage(program.effects[0])
            or program.target_schema is not None or program.cost_schema is not None or program.handlers
            or condition != expected or condition["all"][1]["value"] is not True
            or not {"intervening_condition", FIXED_PUBLIC_STATE_INTERVENING_COVERAGE} <= set(program.coverage)):
        raise ValueError("Optional draw damage requires the exact opponent draw and intervening red permanent")
    from ..compiler.optional_effect_templates import FIXED_OPTIONAL_EFFECT_CAPABILITY

    return (FIXED_OPTIONAL_EFFECT_CAPABILITY, "trigger.event.normalized_card_draw",
            "trigger.condition.fixed_public_state")


def _closed_draw_damage_has_recipient(item, effect):
    if item.context.get("event") != "card.drawn":
        return False
    return (is_optional_drawing_player_damage(effect)
            or item.context.get("intervening_condition") == {} and _is_drawing_player_one_damage(effect))


def damaged_player_artifact_treasure_condition():
    from ..compiler.fixed_public_event_trigger_bindings import source_damage_incarnation_condition

    return combat_player_damage_condition(source_damage_incarnation_condition())


def _exact_artifact_treasure_effect(effect):
    from ..replacement.immutable import thaw_value

    return (uses_damaged_player_artifact_treasures(effect)
            and type(effect["quantity"].get("schema_version")) is int
            and thaw_value(effect) == damaged_player_artifact_treasure_effect())


def _damaged_player_artifact_treasure_capabilities(effects, schema):
    if schema is not None or len(effects) != 1 or not _exact_artifact_treasure_effect(effects[0]):
        return ()
    from .token_creation_capability_shapes import fixed_token_creation_node_capabilities
    from ..fixed_token_production import treasure_token_effect

    owned = fixed_token_creation_node_capabilities(
        effects=(treasure_token_effect(1),), target_schema=None,
        mechanic_ids={"cr-111-tokens"},
    )
    return (*owned, EVENT_PLAYER_RESULT_CAPABILITY, DAMAGED_PLAYER_ARTIFACT_TREASURE_CAPABILITY) if owned else ()


def damaged_player_artifact_treasure_runtime_dependencies(program):
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
    from ..replacement.immutable import thaw_value

    if (not any(uses_damaged_player_artifact_treasures(effect) for effect in nested_effects(program.effects))
            and DAMAGED_PLAYER_ARTIFACT_TREASURE_CAPABILITY not in program.capability_dependencies):
        return ()
    owned = _damaged_player_artifact_treasure_capabilities(program.effects, program.target_schema)
    if (not owned or (program.event, program.active_zone) != ("damage.dealt.self", "battlefield")
            or thaw_value(program.event_condition) != damaged_player_artifact_treasure_condition()
            or not _has_plain_trigger_envelope(program, require_no_limit=True)
            or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage):
        raise ValueError("Artifact Treasures require one exact self combat damage occurrence addressed to a player")
    return (*owned, "trigger.event.normalized_damage", "trigger.placement.apnap")


def _damaged_player_artifact_observation(event, context):
    player = context.get("target")
    if (event != "damage.dealt" or context.get("combat") is not True or context.get("target_kind") != "player"
            or context.get("player") != player or type(context.get("amount")) is not int or context["amount"] <= 0):
        raise ValueError("Artifact Treasures require actual positive combat damage to their original player")
    return DamagedPlayerArtifactObservation(player, context.get("event_id"))


def damaged_player_artifact_treasure_context(program, event, context):
    from .defending_artifact_damage import SACRIFICE_CAPABILITY, combat_artifact_dependencies

    if SACRIFICE_CAPABILITY in program.capability_dependencies:
        combat_artifact_dependencies(program)
        observed = _damaged_player_artifact_observation(event, context)
        return {"combat_sacrifice_observation": observed.to_dict()}
    if DAMAGED_PLAYER_ARTIFACT_TREASURE_CAPABILITY not in program.capability_dependencies:
        return {}
    damaged_player_artifact_treasure_runtime_dependencies(program)
    observation = _damaged_player_artifact_observation(event, context)
    return {DAMAGED_PLAYER_ARTIFACT_TREASURE_CONTEXT: observation.to_dict()}


def _read_damaged_player_artifact_observation(context):
    observed = DamagedPlayerArtifactObservation.from_dict(context.get(DAMAGED_PLAYER_ARTIFACT_TREASURE_CONTEXT))
    event = _damaged_player_artifact_observation(context.get("event"), context)
    if observed.event_id != event.event_id or observed.player != event.player:
        raise ValueError("Artifact Treasures lost their original damaged player")
    return observed


def current_artifact_count(host, player):
    from ..object_predicate import ObjectQuerySpec
    from ..object_query import object_matches_query

    query = ObjectQuerySpec(zones=("battlefield",), types_all=("artifact",), controller=player)
    return sum(
        object_matches_query(host._public_object_query_result(card), query)
        for card in host.state.cards.values()
        if card.zone == "battlefield" and card.controller == player and not card.phased_out
    )


def pin_damaged_player_artifact_treasure_departures(host, departing):
    from dataclasses import replace
    from ..trigger_processing import pin_trigger_context_entry

    counts = {}
    def capture(context):
        observation = _read_damaged_player_artifact_observation(context)
        player = observation.player
        if player not in departing:
            return None
        if player not in counts:
            counts[player] = current_artifact_count(host, player)
        return replace(observation, last_known_count=counts[player]).to_dict()

    pin_trigger_context_entry(host, DAMAGED_PLAYER_ARTIFACT_TREASURE_CONTEXT, capture)


def bind_damaged_player_artifact_treasures(host, item, effect):
    if not uses_damaged_player_artifact_treasures(effect):
        return effect
    if not _exact_artifact_treasure_effect(effect) or item.kind != "triggered_ability":
        raise ValueError("Damaged-player artifact counting requires its closed Treasure trigger")
    observation = _read_damaged_player_artifact_observation(item.context)
    player = host.state.players.get(observation.player)
    if player is None:
        raise ValueError("Artifact Treasures lost their original player")
    count = (current_artifact_count(host, observation.player) if player.in_game else observation.last_known_count)
    if count is None:
        raise ValueError("Artifact Treasures lost their departure count")
    if count == 0:
        return None
    from ..fixed_token_production import treasure_token_effect

    return treasure_token_effect(count)


SACRIFICED_NONCREATURE_TOKEN_POISON_CAPABILITY = "counter.producer.opponent_noncreature_token_sacrifice_poison"
SACRIFICED_NONCREATURE_TOKEN_POISON_CONDITION = {"all": [
    {"field": "previous_controller", "op": "ne", "value": "$source.controller"},
    {"field": "token", "op": "truthy", "value": True},
    {"not": {"field": "types", "op": "contains_any", "value": ["creature"]}},
]}
_SACRIFICE_POISON_TARGET = "$context.previous_controller"


def sacrificed_noncreature_token_poison_effect():
    return {"op": "place_player_counters", "subjects": "target", "target": _SACRIFICE_POISON_TARGET,
            "counter": "poison", "amount": 2, "source": "$source"}


def uses_sacrificed_noncreature_token_poison(effect):
    return (effect.get("op") == "place_player_counters" and effect.get("counter") == "poison"
            and effect.get("target") == _SACRIFICE_POISON_TARGET)


def sacrificed_noncreature_token_poison_capabilities(effects, target_schema):
    if (len(effects) != 1 or target_schema is not None or type(effects[0].get("amount")) is not int
            or FrozenMap(effects[0]) != FrozenMap(sacrificed_noncreature_token_poison_effect())):
        return ()
    return (SACRIFICED_NONCREATURE_TOKEN_POISON_CAPABILITY, "counter.producer.fixed_player_effect",
            "counter.producer.fixed_event_trigger", "trigger.event.normalized_zone_change", "trigger.placement.apnap")


def _sacrificed_noncreature_token_poison_dependencies(program):
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE

    required = sacrificed_noncreature_token_poison_capabilities(program.effects, program.target_schema)
    if (not required or (program.event, program.active_zone) != ("permanent.sacrificed", "battlefield")
            or not _mapping_matches(program.event_condition, SACRIFICED_NONCREATURE_TOKEN_POISON_CONDITION)
            or not _has_plain_trigger_envelope(program, require_no_limit=True)
            or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage
            or {"intervening_condition", "one_or_more_event_batch"}.intersection(program.coverage)):
        raise ValueError("Sacrifice poison requires the original opposing noncreature-token sacrifice")
    return required


def _bind_sacrificed_noncreature_token_poison(state, item, effect):
    context = item.context
    recipient = context.get("previous_controller")
    player = state.players.get(recipient) if type(recipient) is str else None
    copied_from = context.get("copied_from_stack")
    if (player is None or item.kind not in {"triggered_ability", "triggered_ability_copy"}
            or context.get("event") != "permanent.sacrificed" or context.get("currently_resolving") is not True
            or (item.kind == "triggered_ability" and recipient == item.controller)
            or (item.kind == "triggered_ability_copy" and (
                type(copied_from) is not str or not copied_from or copied_from == item.ref))
            or item.targets or context.get("token") is not True
            or "creature" in context.get("types", ())
            or type(context.get("card_object_identity")) is not str or not context["card_object_identity"]
            or not sacrificed_noncreature_token_poison_capabilities((effect,), None)):
        raise ValueError("Sacrifice poison lost its original sacrificial player and noncreature token")
    return effect if player.in_game else None


def bind_event_player_count_effect(state, item, effect):
    if effect.get("op") == "memory_vampire_reflexive_cast":
        from ..semantic_choices.memory_evidence import bind_memory_damage
        return bind_memory_damage(item, effect)
    from ..fixed_token_production import SEQUENTIAL_INVESTIGATE_OPERATION, larger_hand_investigate_amount

    if effect.get("op") == SEQUENTIAL_INVESTIGATE_OPERATION and larger_hand_investigate_amount(effect.get("count")):
        from .opponent_hand_investigation import bind_upkeep_investigation
        return bind_upkeep_investigation(state, item, effect)
    if uses_sacrificed_noncreature_token_poison(effect):
        return _bind_sacrificed_noncreature_token_poison(state, item, effect)
    from .artifact_mana_tap_control import bind_artifact_mana_tap_control, uses_artifact_mana_tap_control

    if uses_artifact_mana_tap_control(effect):
        return bind_artifact_mana_tap_control(state, item, effect)
    from .opposing_owner_entry_life import bind_opposing_owner_entry_life, uses_opposing_owner_entry_life

    if uses_opposing_owner_entry_life(effect):
        return bind_opposing_owner_entry_life(state, item, effect)
    if uses_combat_damage_poison(effect):
        return bind_combat_damage_poison(state, item, effect)
    if (item.context.get("event") == UNBLOCKED_PLAYER_ATTACK_EVENT
            and effect.get("op") == "draw" and effect.get("player") == UNBLOCKED_ATTACKER_PLAYER):
        attacker = item.context.get("attacking_player")
        defender = item.context.get("defender")
        count = effect.get("count")
        player = state.players.get(attacker) if type(attacker) is str else None
        if (player is None or defender != item.controller or attacker == defender
                or type(count) is not int or count <= 0 or effect != unblocked_source_control_effects(count)[0]):
            raise ValueError("Unblocked attack draw lost its committed attacking player")
        return effect if player.in_game else None
    if _closed_draw_damage_has_recipient(item, effect):
        return _require_in_game_effect(
            state, item.context.get("player"), effect, "Draw damage is missing its committed drawing player",
        )
    from ..land_entry_condition_model import OTHER_LAND_ARRIVAL_EVENT, other_land_arrival_damage_effect

    if (item.context.get("event") == OTHER_LAND_ARRIVAL_EVENT and effect == other_land_arrival_damage_effect()
            and item.context.get("intervening_condition") is not None):
        from ..land_entry_condition_model import uses_other_land_arrival_condition

        if uses_other_land_arrival_condition(item.context["intervening_condition"]):
            return _require_in_game_effect(
                state, item.context.get("controller"), effect, "Land entry history damage lost its entering player",
            )
    from ..triggered_mana_model import LAND_MANA_TAP_EVENT, land_mana_tap_damage_effect

    if item.context.get("event") == LAND_MANA_TAP_EVENT and effect == land_mana_tap_damage_effect():
        player = state.players.get(item.context.get("player"))
        if player is None or type(item.context.get("land_basic")) is not bool:
            raise ValueError("Land mana tap damage lost its recorded producer")
        return effect if player.in_game else None
    from . import noncreature_cast_damage

    if noncreature_cast_damage.uses_count(effect.get("amount")):
        return noncreature_cast_damage.bind_count(state, item, effect)
    if not uses_equipped_combat_hand_count(effect):
        return bind_spell_cast_count_life_effect(state, item, effect)
    spec = EquippedCombatHandCountSpec.from_effect(effect)
    if (item.context.get("event") != "damage.dealt" or item.context.get("combat") is not True
            or item.context.get("target_kind") != "player"):
        raise ValueError("Hand-size results require the sealed combat player damage occurrence")
    seat = item.context.get("target") if spec.role == "damaged_player" else item.controller
    if type(seat) is not str or seat not in state.players:
        raise ValueError("Hand size lost its original player")
    player = state.players[seat]
    if not player.in_game:
        return None
    hand = player.zones.get("hand")
    if not isinstance(hand, list):
        raise ValueError("The role player has no hand-size information")
    if not hand:
        return None
    return {**effect, spec.amount_field: len(hand)}


def _unblocked_source_control_capabilities(effects, target_schema, mechanics):
    from ..recipient_control_model import RECIPIENT_CONTROL_CAPABILITY, RECIPIENT_CONTROL_MECHANIC

    expected_mechanics = {
        EVENT_PLAYER_RESULT_MECHANIC, RECIPIENT_CONTROL_MECHANIC,
        "cr-611-continuous-effects", "cr-121-drawing-a-card", "tap-and-untap",
    }
    if target_schema is not None or len(effects) != 3 or not expected_mechanics <= set(mechanics):
        return ()
    count = effects[0].get("count")
    if type(count) is not int or count <= 0 or tuple(effects) != unblocked_source_control_effects(count):
        return ()
    return (
        UNBLOCKED_ATTACKER_CAPABILITY, EVENT_PLAYER_RESULT_CAPABILITY,
        RECIPIENT_CONTROL_CAPABILITY, "continuous.control.fixed_resolution",
        "zone.draw.library_to_hand", "permanent.untap.effect", "trigger.placement.apnap",
    )


def unblocked_source_control_program_capabilities(program):
    if ((program.event, program.active_zone) != (UNBLOCKED_PLAYER_ATTACK_EVENT, "battlefield")
            or program.event_condition != unblocked_player_attack_condition()
            or program.cost_schema is not None or program.handlers
            or {"one_or_more_event_batch", "intervening_condition"} & set(program.coverage)):
        return ()
    return _unblocked_source_control_capabilities(program.effects, program.target_schema, program.coverage)


def enchanted_damage_controller_loss():
    """Use the committed receipt and read that creature's controller at resolution."""
    return {"op": "lose_life", "player": occurrence_controller_reference(),
            "amount": ScalarEffectAmountSpec(ScalarAmountOrigin.EVENT_AMOUNT).to_dict()}


def _is_enchanted_damage_loss(effects):
    if len(effects) != 1 or not isinstance(effects[0], Mapping):
        return False
    effect, = effects
    if (effect.get("op") != "lose_life" or set(effect) != {"op", "player", "amount"}
            or not is_occurrence_controller_reference(effect["player"])
            or not isinstance(effect["amount"], Mapping) or effect["amount"].get("kind") != SCALAR_AMOUNT_KIND):
        return False
    try:
        return ScalarEffectAmountSpec.from_dict(effect["amount"]) == ScalarEffectAmountSpec(ScalarAmountOrigin.EVENT_AMOUNT)
    except (TypeError, ValueError):
        return False


def enchanted_damage_loss_condition():
    return {"all": [
        {"field": "source_attachment_target_ref", "op": "eq", "value": "$context.card"},
        {"field": "target_kind", "op": "eq", "value": "permanent"},
        {"field": "target_types", "op": "contains_any", "value": ["creature"]},
    ]}


_ENCHANTED_DAMAGE_LOSS_DEPENDENCIES = (
    EVENT_PLAYER_RESULT_CAPABILITY, TARGET_CONTROLLER_INFORMATION_CAPABILITY, SCALAR_AMOUNT_CAPABILITY,
    "life.change.effect", "attachment.reference.current_or_lki", "trigger.event.normalized_damage",
    "trigger.effect.fixed_event", "trigger.placement.apnap", RECEIVED_DAMAGE_CAPABILITY,
)


def enchanted_damage_loss_runtime_dependencies(program):
    if not _is_enchanted_damage_loss(program.effects):
        if (len(program.effects) == 1 and isinstance(program.effects[0], Mapping)
                and program.effects[0].get("op") == "lose_life" and program.event == RECEIVED_DAMAGE_EVENT
                and EVENT_PLAYER_RESULT_MECHANIC in program.coverage
                and _mapping_matches(program.event_condition, enchanted_damage_loss_condition())):
            raise ValueError("Enchanted damage loss lost its committed amount or controller reference")
        return ()
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE

    if ((program.event, program.active_zone) != (RECEIVED_DAMAGE_EVENT, "battlefield")
            or not _has_plain_trigger_envelope(program, require_no_limit=True, require_no_target=True)
            or not _mapping_matches(program.event_condition, enchanted_damage_loss_condition())
            or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage
            or {"one_or_more_event_batch", "intervening_condition"} & set(program.coverage)):
        raise ValueError("Enchanted damage loss requires the exact attached creature damage receipt")
    return _ENCHANTED_DAMAGE_LOSS_DEPENDENCIES


def fixed_event_player_result_node_capabilities(*,effects,target_schema,mechanic_ids):
    from .combat_return_search import dependencies
    if required := dependencies(effects, target_schema):
        return required
    if EVENT_PLAYER_RESULT_MECHANIC in mechanic_ids and "cr-122-counters" in mechanic_ids:
        if poison := _damaged_player_poison_capabilities(effects, target_schema):
            return poison
        if rad := attached_attack_defender_rad_node_capabilities(effects, target_schema):
            return rad
    unblocked_control = _unblocked_source_control_capabilities(effects, target_schema, mechanic_ids)
    if unblocked_control:
        return unblocked_control
    if UNBLOCKED_DEFENDER_POISON_MECHANIC in mechanic_ids:
        return unblocked_defender_poison_node_capabilities(effects, target_schema)
    if UNBLOCKED_LIFE_ONE_NO_DAMAGE_MECHANIC in mechanic_ids:
        if target_schema is None and tuple(effects) == unblocked_defender_life_one_no_damage_effects():
            return UNBLOCKED_LIFE_ONE_NO_DAMAGE_CAPABILITIES
        return ()
    if any(uses_damaged_player_artifact_treasures(effect) for effect in effects):
        return _damaged_player_artifact_treasure_capabilities(effects, target_schema)
    from .combat_damaged_player_metrics import FIELD, node_dependencies

    if any(FIELD in effect for effect in effects):
        required = node_dependencies(effects, target_schema)
        return (*required, EVENT_PLAYER_RESULT_CAPABILITY) if required else ()
    if EVENT_PLAYER_DAMAGE_MECHANIC in set(mechanic_ids):
        return fixed_event_player_damage_node_capabilities(effects=effects,target_schema=target_schema,mechanic_ids=mechanic_ids)
    if EVENT_PLAYER_RESULT_MECHANIC not in set(mechanic_ids) or target_schema is not None or not 1<=len(effects)<=2:return ()
    if _is_enchanted_damage_loss(effects):
        return _ENCHANTED_DAMAGE_LOSS_DEPENDENCIES
    if native.native_has_opponent_land_counter_effects(effects):
        return (EVENT_PLAYER_RESULT_CAPABILITY, "life.change.effect", "counter.producer.fixed_effect",
                "trigger.event.normalized_zone_change", "trigger.placement.apnap")
    if uses_death_opponent_results(effects):
        required = death_opponent_node_capabilities(effects, target_schema)
        return (*required, EVENT_PLAYER_RESULT_CAPABILITY) if required else ()
    if len(effects) == 1 and uses_spell_cast_count_life(effects[0]):
        try:
            SpellCastCountLifeSpec.from_effect(effects[0])
        except (TypeError, ValueError, KeyError):
            return ()
        return _spell_cast_count_life_capabilities()
    if not any(effect.get('player')!='$controller' for effect in effects):return ()
    layouts={'draw':('count',{'op','player','count','private'},'zone.draw.library_to_hand'),
        'life':('delta',{'op','player','delta'},'life.change.effect'),
        'lose_life':('amount',{'op','player','amount'},'life.change.effect')}
    capabilities={EVENT_PLAYER_RESULT_CAPABILITY}
    for index, effect in enumerate(effects):
        if effect.get('op') not in layouts:return ()
        field,fields,capability=layouts[effect['op']]
        extra=event_result_value_capabilities(effect['op'],field,effect.get(field))
        player = effect.get('player')
        occurrence = is_occurrence_controller_reference(player)
        if occurrence:
            single_gain = len(effects) == 1 and effect['op'] == 'life' and effect.get(field) == 1
            single_draw = len(effects) == 1 and effect['op'] == 'draw' and effect.get(field) == 1
            if index != 0 or (effect['op'] != 'lose_life' and not single_gain and not single_draw) or type(effect.get(field)) is not int:
                return ()
            if len(effects) == 2:
                gain = effects[1]
                if (gain.get('op') != 'life' or gain.get('player') != '$controller'
                        or type(gain.get('delta')) is not int or gain['delta'] <= 0):
                    return ()
        if (set(effect)!=fields or not occurrence and player not in ('$controller','$context.player','$context.target','$context.defending_player','$context.previous_controller','$context.controller','$context.owner')
                or extra is None or HALF_LIFE_CAPABILITY in extra and HALF_LIFE_MECHANIC not in set(mechanic_ids)
                or effect['op']=='draw' and effect['private'] is not True):return ()
        capabilities.update((capability,*extra))
        if occurrence:
            capabilities.add(TARGET_CONTROLLER_INFORMATION_CAPABILITY)
    return tuple(sorted(capabilities))


def fixed_event_player_result_covered_mechanics(supplied):
    from .entry_player_counter_payment import (
        ENTRY_PLAYER_COUNTER_PAYMENT_CAPABILITY, ENTRY_PLAYER_COUNTER_PAYMENT_MECHANIC,
    )

    payment = {ENTRY_PLAYER_COUNTER_PAYMENT_MECHANIC} if ENTRY_PLAYER_COUNTER_PAYMENT_CAPABILITY in supplied else set()
    poison = {UNBLOCKED_DEFENDER_POISON_MECHANIC} if UNBLOCKED_DEFENDER_POISON_CAPABILITY in supplied else set()
    life_one = (
        {UNBLOCKED_LIFE_ONE_NO_DAMAGE_MECHANIC, "cr-119-life", "combat-damage-steps"}
        if set(UNBLOCKED_LIFE_ONE_NO_DAMAGE_CAPABILITIES) <= set(supplied)
        else set()
    )
    return payment | poison | life_one | ({EVENT_PLAYER_RESULT_MECHANIC} if EVENT_PLAYER_RESULT_CAPABILITY in supplied else set()) | mill_covered_mechanics(supplied) | (
        {EVENT_PLAYER_DAMAGE_MECHANIC} if EVENT_PLAYER_DAMAGE_CAPABILITY in supplied else set())


def is_closed_fixed_event_player_result_program(program):
    from .combat_return_search import FIELD as SEARCH_FIELD, program_dependencies as search_dependencies
    if any(SEARCH_FIELD in effect for effect in program.effects):
        return _program_dependencies_satisfied(program, search_dependencies)
    if _damaged_player_poison_capabilities(program.effects, program.target_schema):
        return _program_satisfies(program, _damaged_player_poison_dependencies(program))
    if attached_attack_defender_rad_node_capabilities(program.effects, program.target_schema):
        return _program_satisfies(program, attached_attack_defender_rad_program_capabilities(program))
    if program.event == UNBLOCKED_PLAYER_ATTACK_EVENT:
        return _program_satisfies(program, unblocked_source_control_program_capabilities(program))
    if UNBLOCKED_DEFENDER_POISON_MECHANIC in program.coverage:
        return _program_satisfies(program, unblocked_defender_poison_program_capabilities(program))
    if UNBLOCKED_LIFE_ONE_NO_DAMAGE_MECHANIC in program.coverage:
        return (
            program.event == UNBLOCKED_ATTACKER_EVENT
            and program.active_zone == "battlefield"
            and _mapping_matches(program.event_condition, intrinsic_unblocked_player_condition())
            and program.target_schema is None
            and tuple(program.effects) == unblocked_defender_life_one_no_damage_effects()
            and set(UNBLOCKED_LIFE_ONE_NO_DAMAGE_CAPABILITIES) <= set(program.capability_dependencies)
        )
    required=fixed_event_player_result_node_capabilities(effects=program.effects,
        target_schema=program.target_schema,mechanic_ids=program.coverage)
    if not _program_satisfies(program, required):return False
    if _is_enchanted_damage_loss(program.effects):
        return _program_dependencies_satisfied(program, enchanted_damage_loss_runtime_dependencies)
    if native.native_has_opponent_land_counter_effects(program.effects):
        return (_has_plain_trigger_envelope(program)
                and not {"one_or_more_event_batch", "intervening_condition"} & set(program.coverage)
                and native.native_opponent_land_counter_scope(
                    program.event, program.active_zone, program.event_condition,
                ))
    from .combat_damaged_player_metrics import CAPABILITY as METRIC_CAPABILITY, LAND_COUNTER_CAPABILITY, program_dependencies

    if METRIC_CAPABILITY in required or LAND_COUNTER_CAPABILITY in required:
        return _program_dependencies_satisfied(program, program_dependencies)
    if DAMAGED_PLAYER_ARTIFACT_TREASURE_CAPABILITY in required:
        return _program_dependencies_satisfied(program, damaged_player_artifact_treasure_runtime_dependencies)
    if uses_death_opponent_results(program.effects):
        return _program_dependencies_satisfied(program, death_opponents_program_dependencies)
    return all(_event_player_reference_is_closed(program,
        effect['target'] if effect.get('op') == 'damage' else effect['player'], amount=effect.get('amount'))
        for effect in program.effects)


def _equipped_combat_hand_count_capabilities(effects, target_schema, mechanics):
    if (target_schema is not None or len(effects) != 2
            or not {EVENT_PLAYER_RESULT_MECHANIC, EVENT_PLAYER_DAMAGE_MECHANIC} <= set(mechanics)):
        return ()
    damage = effects[0]
    try:
        roles = tuple(EquippedCombatHandCountSpec.from_effect(row).role for row in effects)
    except (TypeError, ValueError):
        return ()
    if roles != ("damaged_player", "trigger_controller"):
        return ()
    projected_damage = fixed_event_player_damage_node_capabilities(
        effects=({**damage, "amount": 1},), target_schema=None, mechanic_ids=mechanics,
    )
    if not projected_damage:
        return ()
    return tuple(sorted({*projected_damage, SCALAR_AMOUNT_CAPABILITY, "life.change.effect",
                         "attachment.reference.current_or_lki", "trigger.event.normalized_damage",
                         "trigger.placement.apnap"}))


def fixed_event_player_damage_node_capabilities(*,effects,target_schema,mechanic_ids):
    from .creature_power_damage_capability_shapes import opponent_cast_power_damage_node_capabilities

    if required := opponent_cast_power_damage_node_capabilities(effects, target_schema, mechanic_ids):
        return required
    if any(uses_equipped_combat_hand_count(effect) for effect in effects):
        return _equipped_combat_hand_count_capabilities(effects, target_schema, mechanic_ids)
    if not {EVENT_PLAYER_RESULT_MECHANIC,EVENT_PLAYER_DAMAGE_MECHANIC}<=set(mechanic_ids) or target_schema is not None or len(effects)!=1:return ()
    effect=effects[0]
    target = effect.get('target')
    occurrence = is_occurrence_controller_reference(target)
    from . import noncreature_cast_damage

    extra = event_result_value_capabilities('damage', 'amount', effect.get('amount'),
        committed_damage=occurrence and type(effect.get('amount')) is not int)
    if noncreature_cast_damage.uses_count(effect.get("amount")) and noncreature_cast_damage.valid_effect(effect):
        extra = noncreature_cast_damage.HISTORY.capability_dependencies
    if (set(effect)!={'op','source','target','amount'} or effect.get('op')!='damage' or effect.get('source')!='$source'
            or not occurrence and target not in ('$context.player','$context.target','$context.defending_player',
                                                  '$context.previous_controller','$context.controller')
            or extra is None):return ()
    from .damage_capability_shapes import fixed_damage_node_capabilities
    amount=effect['amount'] if type(effect['amount']) is int else 2
    damage=fixed_damage_node_capabilities(effects=({**effect,'target':'$controller','amount':amount},),target_schema=None,mechanic_ids={'cr-120-damage'})
    information = (TARGET_CONTROLLER_INFORMATION_CAPABILITY,) if occurrence else ()
    return tuple(sorted({EVENT_PLAYER_RESULT_CAPABILITY,EVENT_PLAYER_DAMAGE_CAPABILITY,*damage,*extra,*information})) if damage else ()


def _blocking_controller_event_is_closed(program):
    return (program.event == 'creature.blocks' and program.active_zone == 'battlefield'
            and program.event_condition is None and program.target_schema is None
            and 'one_or_more_event_batch' not in program.coverage)


def _attached_combat_controller_event_is_closed(program):
    if (program.event != 'creature.attacks' or program.active_zone != 'battlefield'
            or program.target_schema is not None or 'one_or_more_event_batch' in program.coverage):
        return False
    from .event_subscriptions import FixedEventSubscriptionSet

    attachment = {'field': 'source_attachment_target_ref', 'op': 'eq', 'value': '$context.card'}
    subscriptions = FixedEventSubscriptionSet.from_condition(program.event_condition)
    if subscriptions is None:
        from ..attached_defender import condition

        return program.event_condition in (attachment, condition())
    return tuple((row.event, row.condition) for row in subscriptions.subscriptions) == (
        ('creature.attacks', attachment), ('creature.blocks', attachment),
    )


def attached_combat_controller_runtime_dependencies(program):
    if (not _attached_combat_controller_event_is_closed(program) or not program.effects
            or not is_occurrence_controller_reference(program.effects[0].get('player'))):
        return ()
    required = fixed_event_player_result_node_capabilities(
        effects=program.effects, target_schema=None, mechanic_ids={EVENT_PLAYER_RESULT_MECHANIC},
    )
    if not required:
        return ()
    subscription = ('trigger.subscription.fixed_multi_event',) if 'event_subscriptions' in program.event_condition else ()
    return (*required, 'trigger.event.normalized_public_action', 'attachment.reference.current_or_lki', *subscription)


def attack_occurrence_controller_runtime_dependencies(program):
    attached = attached_combat_controller_runtime_dependencies(program)
    if attached:
        return attached

    from .qualified_attacks import declared_defender_scope_is_closed, qualified_player_defense_is_closed
    from ..qualified_attack_model import QUALIFIED_ATTACK_CAPABILITY

    condition = program.event_condition
    if (program.event != 'creature.attacks' or program.active_zone != 'battlefield' or program.target_schema is not None
            or not (qualified_player_defense_is_closed(condition) or declared_defender_scope_is_closed(condition))
            or not program.effects
            or 'one_or_more_event_batch' in program.coverage
            or not is_occurrence_controller_reference(program.effects[0].get('player'))):
        return ()
    required = fixed_event_player_result_node_capabilities(
        effects=program.effects, target_schema=None, mechanic_ids=program.coverage,
    )
    return (*required, QUALIFIED_ATTACK_CAPABILITY, 'trigger.event.normalized_public_action') if required else ()


def _blocking_counterpart_event_is_closed(program):
    return (program.event == 'creature.becomes_blocked_by' and program.active_zone == 'battlefield'
            and program.target_schema is None and 'one_or_more_event_batch' not in program.coverage)


def blocking_controller_runtime_dependencies(program):
    from ..block_characteristic_model import BLOCK_CHARACTERISTIC_CAPABILITY

    counterpart = _blocking_counterpart_event_is_closed(program)
    if not counterpart and (not _blocking_controller_event_is_closed(program) or len(program.effects) != 1):
        return ()
    if counterpart and len(program.effects) not in (1, 2):
        return ()
    effect = program.effects[0]
    damage = effect.get('op') == 'damage'
    if (not is_occurrence_controller_reference(effect.get('target' if damage else 'player'))
        or damage and (len(program.effects) != 1 or type(effect.get('amount')) is not int)):
        return ()
    mechanics = {EVENT_PLAYER_RESULT_MECHANIC, EVENT_PLAYER_DAMAGE_MECHANIC} if damage else {EVENT_PLAYER_RESULT_MECHANIC}
    required = fixed_event_player_result_node_capabilities(effects=program.effects, target_schema=None, mechanic_ids=mechanics)
    if not required:
        return ()
    extra = (BLOCK_CHARACTERISTIC_CAPABILITY, 'trigger.event.block_pair_counterpart') if counterpart else ()
    return (*required, 'trigger.event.normalized_public_action', *extra)


def _equipped_combat_hand_count_runtime_dependencies(program):
    expected = {"all": [
        {"field": "source_attachment_target_ref", "op": "eq", "value": "$context.source"},
        {"field": "target_kind", "op": "eq", "value": "player"},
        {"field": "combat", "op": "truthy", "value": True},
    ]}
    required = _equipped_combat_hand_count_capabilities(program.effects, program.target_schema, program.coverage)
    if (not required or (program.event, program.active_zone) != ("damage.dealt", "battlefield")
            or not _mapping_matches(program.event_condition, expected)
            or not _has_plain_trigger_envelope(program)):
        raise ValueError("The ordered hand counts require the original equipped combat player damage")
    return required


NONTOKEN_OWNER_LOSS_TEMPLATE = "fixed-nontoken-graveyard-owner-loss-v1"


def nontoken_graveyard_condition():
    return {"field": "token", "op": "eq", "value": False}


def nontoken_owner_loss_effect():
    return {"op": "lose_life", "player": "$context.owner", "amount": 1}


def _uses_nontoken_owner_loss(program):
    return (getattr(program, "provenance", {}).get("template_id") == NONTOKEN_OWNER_LOSS_TEMPLATE
            or (program.event == "permanent.graveyard" and program.event_condition == nontoken_graveyard_condition()
                and any(effect.get("player") == "$context.owner" for effect in program.effects)))


def _nontoken_owner_loss_dependencies(program):
    # CR 400.3 and 603.10a. The graveyard identifies the owner, even for a stolen permanent.
    if ({EVENT_PLAYER_DAMAGE_MECHANIC, "one_or_more_event_batch", "fixed_multi_event_subscription",
         "intervening_condition"} & set(program.coverage)
            or not native.native_closed_turn_result(
                program, ("trigger:", "permanent.graveyard", "battlefield"),
                ((nontoken_owner_loss_effect(),), None, nontoken_graveyard_condition()),
                (EVENT_PLAYER_RESULT_MECHANIC, "cr-119-life", "trigger-event-normalized-zone-change"),
                NONTOKEN_OWNER_LOSS_TEMPLATE,
            )):
        return ()
    return (EVENT_PLAYER_RESULT_CAPABILITY, "life.change.effect", "trigger.event.normalized_zone_change",
            "trigger.placement.apnap")


def event_player_damage_runtime_dependencies(program):
    from . import noncreature_cast_damage
    from .land_mana_tap_triggers import runtime_dependencies as qualified_land_tap_dependencies

    if _uses_nontoken_owner_loss(program):
        required = _nontoken_owner_loss_dependencies(program)
        if not required:
            raise ValueError("Owner life loss requires one nontoken battlefield departure to its graveyard")
        return required
    if required := enchanted_damage_loss_runtime_dependencies(program):
        return required
    if required := qualified_land_tap_dependencies(program):
        return required

    if any(noncreature_cast_damage.uses_count(effect.get("amount"))
           for effect in nested_effects((program.effects, program.handlers))):
        noncreature_cast_damage.validate_scope(program)
        required = fixed_event_player_damage_node_capabilities(
            effects=program.effects, target_schema=program.target_schema, mechanic_ids=program.coverage)
        if not required:
            raise ValueError("Noncreature spell damage lost its event-player authority")
        return (*required, "trigger.event.normalized_spell_cast", "trigger.placement.apnap")

    from .etb_discard_draw_nonland_tokens import dependencies as pyro_etb_dependencies
    if required := pyro_etb_dependencies(program):
        return required
    from .minus_counter_death import runtime_dependencies as minus_counter_death_dependencies
    if required := minus_counter_death_dependencies(program):
        return required
    from .source_death_power_rad import runtime_dependencies as source_death_power_rad_dependencies

    if required := source_death_power_rad_dependencies(program):
        return required
    from .source_death_token_quantity import runtime_dependencies as death_token_dependencies
    if required := death_token_dependencies(program):
        return required
    if (SACRIFICED_NONCREATURE_TOKEN_POISON_CAPABILITY in program.capability_dependencies
            or any(uses_sacrificed_noncreature_token_poison(effect)
                   for effect in nested_effects((program.effects, program.handlers)))):
        return _sacrificed_noncreature_token_poison_dependencies(program)
    if required := deathtouch_combat_poison_program_dependencies(program):
        return required
    # Amounts derived from combat damage have their own event and amount
    # validator in combat_damage_energy_runtime_dependencies.
    if any(e.get("op") == "place_player_counters" and e.get("target") == "$context.target"
           and e.get("counter") == "poison" and not uses_combat_damage_poison(e)
           for e in nested_effects((program.effects, program.handlers))):
        required = _damaged_player_poison_dependencies(program)
        if not required:
            raise ValueError("Poison on a damaged player requires the original sealed damage trigger")
        return required
    from .artifact_mana_tap_control import artifact_mana_tap_control_program_dependencies
    from ..land_entry_condition_model import OTHER_LAND_ARRIVAL_COVERAGE, uses_other_land_arrival_condition
    from ..triggered_mana_model import (
        LAND_MANA_TAP_EVENT,
        SOURCE_MANA_TAP_DAMAGE_MECHANIC,
        SOURCE_MANA_TAP_EVENT,
        SOURCE_MANA_TAP_TOKEN_CAPABILITY,
        SOURCE_MANA_TAP_TARGET_TOKEN_CAPABILITY,
        SOURCE_MANA_TAP_TARGET_TOKEN_TEMPLATE,
    )
    from ..creature_power_damage_model import CREATURE_POWER_DAMAGE_OPERATION
    from .creature_power_damage_capability_shapes import (
        opponent_cast_power_damage_node_capabilities,
        opponent_noncreature_cast_condition,
    )

    if any(
        effect.get("op") == CREATURE_POWER_DAMAGE_OPERATION and (
            effect.get("target") == "$context.player" or EVENT_PLAYER_DAMAGE_MECHANIC in program.coverage
        )
        for effect in nested_effects((program.effects, program.handlers))
    ):
        required = opponent_cast_power_damage_node_capabilities(
            program.effects, program.target_schema, program.coverage,
        )
        if (not required or (program.event, program.active_zone) != ("spell.cast", "battlefield")
                or not _mapping_matches(program.event_condition, opponent_noncreature_cast_condition())
                or not _has_plain_trigger_envelope(program)):
            raise ValueError("Caster power damage needs the original opponent noncreature cast and source")
        return required
    if artifact_control := artifact_mana_tap_control_program_dependencies(program):
        return artifact_control
    if (program.provenance.get("template_id") == SOURCE_MANA_TAP_TARGET_TOKEN_TEMPLATE
            or SOURCE_MANA_TAP_TARGET_TOKEN_CAPABILITY in program.capability_dependencies):
        return _source_mana_tap_target_token_dependencies(program)
    if SOURCE_MANA_TAP_TOKEN_CAPABILITY in program.capability_dependencies or (
        program.event == SOURCE_MANA_TAP_EVENT
        and any(effect.get("op") == "create_token" for effect in program.effects)
    ):
        return _source_mana_tap_token_dependencies(program)
    if program.event == SOURCE_MANA_TAP_EVENT or SOURCE_MANA_TAP_DAMAGE_MECHANIC in program.coverage:
        return _source_mana_tap_damage_dependencies(program)
    if OTHER_LAND_ARRIVAL_COVERAGE in program.coverage or uses_other_land_arrival_condition(program.event_condition):
        return _opponent_other_land_arrival_dependencies(program)
    if program.event == LAND_MANA_TAP_EVENT:
        from .opponent_mana_tap_lands import opponent_mana_tap_lands_runtime_dependencies
        from .tap_state_capability_shapes import mana_tapped_land_untap_runtime_dependencies
        from ..triggered_mana_model import land_mana_tap_return_runtime_dependencies

        return (mana_tapped_land_untap_runtime_dependencies(program)
                or opponent_mana_tap_lands_runtime_dependencies(program)
                or land_mana_tap_return_runtime_dependencies(program)
                or _land_mana_tap_damage_dependencies(program))
    if any(uses_equipped_combat_hand_count(effect) for effect in nested_effects((program.effects, program.handlers))):
        return _equipped_combat_hand_count_runtime_dependencies(program)
    required=set();has_marker=EVENT_PLAYER_DAMAGE_MECHANIC in program.coverage
    energy=False
    def visit(node):
        nonlocal energy
        if isinstance(node,Mapping):
            if _is_scalar_player_counter(node):
                energy=True
            if (node.get('op') == 'damage' and node.get('source') == '$source' and node.get('target') != '$controller'
                    and _event_player_reference_is_closed(program, node.get('target'), amount=node.get('amount'))
                    and event_result_value_capabilities('damage', 'amount', node.get('amount'), committed_damage=(
                        is_occurrence_controller_reference(node.get('target')) and type(node.get('amount')) is not int)) is not None):
                caps=fixed_event_player_damage_node_capabilities(effects=(node,),target_schema=None,
                    mechanic_ids={EVENT_PLAYER_RESULT_MECHANIC,EVENT_PLAYER_DAMAGE_MECHANIC})
                if not caps:raise ValueError('Malformed fixed event-player damage instruction')
                required.update(caps)
            for child in node.values():visit(child)
        elif isinstance(node,(list,tuple)):
            for child in node:visit(child)
    visit(program.effects)
    if any(is_optional_drawing_player_damage(effect) for effect in nested_effects(program.effects)):
        required.update(_optional_drawing_player_damage_runtime_dependencies(program))
    if has_marker and not required:raise ValueError('Fixed event-player damage marker lacks a closed bound instruction')
    if energy or COMBAT_DAMAGE_POISON_CAPABILITY in program.capability_dependencies:
        required.update(combat_damage_energy_runtime_dependencies(program))
    return tuple(sorted(required))


def _opponent_other_land_arrival_dependencies(program):
    from ..land_entry_condition_model import (
        OTHER_LAND_ARRIVAL_COVERAGE, OTHER_LAND_ARRIVAL_EVENT, opponent_other_land_arrival_condition,
        other_land_arrival_damage_effect, other_land_arrival_leaf_is_closed,
        other_land_arrival_return_effect_is_closed,
    )
    from ..public_history_query_model import PUBLIC_HISTORY_QUERY_CAPABILITY
    from ..replacement.immutable import thaw_value

    condition = thaw_value(program.event_condition)
    if (program.event != OTHER_LAND_ARRIVAL_EVENT or program.active_zone != "battlefield"
            or not {OTHER_LAND_ARRIVAL_COVERAGE, "intervening_condition"} <= set(program.coverage)
            or condition != opponent_other_land_arrival_condition()
            or not other_land_arrival_leaf_is_closed(condition["all"][1])
            or len(program.effects) != 1
            or not _has_plain_trigger_envelope(program, require_no_target=True)):
        raise ValueError("Opponent land entry history requires the original committed other arrival and fixed result")
    raw_effect = thaw_value(program.effects[0])
    if raw_effect == other_land_arrival_damage_effect() and type(raw_effect.get("amount")) is int:
        damage = fixed_event_player_damage_node_capabilities(
            effects=program.effects, target_schema=None,
            mechanic_ids={EVENT_PLAYER_RESULT_MECHANIC, EVENT_PLAYER_DAMAGE_MECHANIC},
        )
        return (*damage, PUBLIC_HISTORY_QUERY_CAPABILITY, "trigger.condition.fixed_public_state",
                "trigger.event.normalized_zone_change")
    if other_land_arrival_return_effect_is_closed(raw_effect):
        from ..compiler.fixed_entry_return_requirements import FIXED_ENTRY_RETURN_MECHANIC
        from .entry_return_capability_shapes import fixed_entry_return_node_capabilities

        base = fixed_entry_return_node_capabilities(
            effects=({**raw_effect, "players": ["$controller"]},),
            target_schema=None, mechanic_ids=(FIXED_ENTRY_RETURN_MECHANIC,),
        )
        if not base:
            raise ValueError("Opponent land entry return requires the closed land return capability")
        return (*base, PUBLIC_HISTORY_QUERY_CAPABILITY, "trigger.condition.fixed_public_state",
                "trigger.event.normalized_zone_change", "trigger.placement.apnap",
                "zone.change.destination_replacement")
    raise ValueError("Opponent land entry history requires the original committed other arrival and fixed result")


def _source_mana_tap_token_dependencies(program):
    from ..fixed_token_production import fixed_token_player_target_schema
    from ..replacement.immutable import thaw_value
    from ..triggered_mana_model import (
        SOURCE_MANA_TAP_EVENT, SOURCE_MANA_TAP_TOKEN_CAPABILITY, source_mana_tap_condition,
    )
    from .token_creation_capability_shapes import fixed_token_creation_node_capabilities

    target = thaw_value(program.target_schema)
    effect = thaw_value(program.effects[0]) if len(program.effects) == 1 else {}
    expected = {
        "op": "create_token", "name": "Spirit Token", "quantity": 1, "target": "$target.0",
        "characteristics": {
            "type_line": "Token Creature — Spirit", "literal_token_name_version": 1,
            "colors": [], "power": "1", "toughness": "1",
        },
    }
    if (not _matches_source_mana_tap_trigger(program, event=SOURCE_MANA_TAP_EVENT, condition=source_mana_tap_condition())
            or target != fixed_token_player_target_schema("opponent") or effect != expected
            or type(effect["quantity"]) is not int):
        raise ValueError("Source mana tap token requires the exact source, opponent and fixed token result")
    token = fixed_token_creation_node_capabilities(
        effects=(effect,), target_schema=target, mechanic_ids={"cr-111-tokens", "cr-115-targets"},
    )
    if not token:
        raise ValueError("Source mana tap token requires the standard targeted token owner")
    return (SOURCE_MANA_TAP_TOKEN_CAPABILITY, "trigger.event.normalized_public_action", *token)


def _source_mana_tap_damage_dependencies(program):
    from ..replacement.immutable import thaw_value
    from ..triggered_mana_model import (
        SOURCE_MANA_TAP_CAPABILITY, SOURCE_MANA_TAP_DAMAGE_MECHANIC, SOURCE_MANA_TAP_EVENT,
        source_mana_tap_condition, source_mana_tap_damage_effect,
    )
    from .damage_capability_shapes import fixed_damage_node_capabilities

    if (not _matches_source_mana_tap_trigger(program, event=SOURCE_MANA_TAP_EVENT, condition=source_mana_tap_condition())
            or SOURCE_MANA_TAP_DAMAGE_MECHANIC not in program.coverage
            or program.target_schema is not None
            or thaw_value(program.effects[0]) != source_mana_tap_damage_effect()
            or type(program.effects[0].get("amount")) is not int):
        raise ValueError("Source mana tap damage requires the exact activating source and fixed opponent damage")
    damage = fixed_damage_node_capabilities(effects=program.effects, target_schema=None,
                                            mechanic_ids={"cr-120-damage"})
    return (SOURCE_MANA_TAP_CAPABILITY, "trigger.event.normalized_public_action", *damage)


def _source_mana_tap_target_token_dependencies(program):
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
    from ..fixed_token_production import fixed_token_player_target_schema
    from ..replacement.immutable import thaw_value
    from ..triggered_mana_model import (
        SOURCE_MANA_TAP_EVENT, SOURCE_MANA_TAP_TARGET_TOKEN_CAPABILITY,
        SOURCE_MANA_TAP_TARGET_TOKEN_TEMPLATE, source_mana_tap_condition, source_mana_tap_spirit_effect,
    )
    from .token_creation_capability_shapes import fixed_token_creation_node_capabilities

    token_mechanics = {"cr-111-tokens", "cr-115-targets"}
    if (program.provenance.get("template_id") != SOURCE_MANA_TAP_TARGET_TOKEN_TEMPLATE
            or not _matches_source_mana_tap_trigger(
                program, event=SOURCE_MANA_TAP_EVENT, condition=source_mana_tap_condition(), require_no_limit=True,
            )
            or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage
            or not token_mechanics.issubset(program.coverage)
            or thaw_value(program.target_schema) != fixed_token_player_target_schema("opponent")
            or thaw_value(program.effects[0]) != source_mana_tap_spirit_effect()):
        raise ValueError("Source mana tap token creation requires its original source and one opponent target")
    token = fixed_token_creation_node_capabilities(
        effects=program.effects, target_schema=program.target_schema, mechanic_ids=token_mechanics,
    )
    if not token:
        raise ValueError("Source mana tap token creation requires the fixed token owner")
    return (SOURCE_MANA_TAP_TARGET_TOKEN_CAPABILITY, "trigger.event.normalized_public_action", *token)


def _land_mana_tap_damage_dependencies(program):
    from ..replacement.immutable import thaw_value
    from ..triggered_mana_model import land_mana_tap_condition, land_mana_tap_damage_effect

    if (program.active_zone != "battlefield" or program.target_schema is not None
            or program.cost_schema is not None or program.handlers
            or len(program.effects) != 1 or thaw_value(program.effects[0]) != land_mana_tap_damage_effect()
            or type(program.effects[0].get("amount")) is not int
            or thaw_value(program.event_condition) not in (None, land_mana_tap_condition(nonbasic=True))
            or program.event_condition is not None and program.event_condition.get("value") is not False):
        raise ValueError("Land mana tap damage requires the exact activating player and optional nonbasic filter")
    required = fixed_event_player_damage_node_capabilities(
        effects=program.effects, target_schema=None,
        mechanic_ids={EVENT_PLAYER_RESULT_MECHANIC, EVENT_PLAYER_DAMAGE_MECHANIC},
    )
    return (*required, "trigger.event.normalized_public_action")


def _event_player_reference_is_closed(program,player,*,amount=None):
    if _uses_nontoken_owner_loss(program):
        return player == "$context.owner" and _program_satisfies(program, _nontoken_owner_loss_dependencies(program))
    if player == "$context.stack_controller" and program.target_schema is not None:
        from .target_announcements import announcing_controller_destroy_program_dependencies

        return amount is None and bool(announcing_controller_destroy_program_dependencies(program))
    if player == "$context.controller" and program.event == "spell.cast_or_copy":
        return (type(amount) is int and amount == 1 and native.native_closed_turn_result(
            program, ("trigger:", "spell.cast_or_copy", "battlefield"),
            (({"op": "lose_life", "player": player, "amount": 1},), None, opponent_spell_action_condition()),
            (), "fixed-typed-effect-magecraft-spell-action-trigger-v1",
        ))
    if player=='$controller':return True
    if program.event in {'creature.blocks', 'creature.becomes_blocked_by'} and is_occurrence_controller_reference(player):
        return (
            (_blocking_controller_event_is_closed(program) if program.event == 'creature.blocks' else _blocking_counterpart_event_is_closed(program))
            and (amount is None or type(amount) is int)
        )
    from .event_subscriptions import FixedEventSubscriptionSet
    try:
        subscriptions=FixedEventSubscriptionSet.from_condition(program.event_condition)
    except (TypeError,ValueError):return False
    if is_occurrence_controller_reference(player):
        if program.event == 'creature.attacks':
            return bool(attack_occurrence_controller_runtime_dependencies(program))
        return (subscriptions is None and program.active_zone == 'battlefield' and program.target_schema is None
                and 'one_or_more_event_batch' not in program.coverage
                and (program.event in OCCURRENCE_CONTROLLER_ENTRY_EVENTS if type(amount) is int
                     else is_creature_receiving_event(program.event, program.event_condition)))
    occurrences=((program.event,program.event_condition),) if subscriptions is None else tuple(
        (entry.event,entry.condition) for entry in subscriptions.subscriptions)
    if program.event not in {event for event,_condition in occurrences}:return False
    return all(_occurrence_player_reference_is_closed(event,condition,program.coverage,player)
        for event,condition in occurrences)


def _source_combat_player_scope(condition):
    if not isinstance(condition,Mapping):return False
    if condition=={'field':'card','op':'eq','value':'$source.ref'}:return True
    if set(condition)=={'all'} and isinstance(condition['all'],(list,tuple)):return any(_source_combat_player_scope(child) for child in condition['all'])
    if set(condition)=={'any'} and isinstance(condition['any'],(list,tuple)) and condition['any']:return all(_source_combat_player_scope(child) for child in condition['any'])
    return False


def opponent_spell_action_condition():
    return opponent_instant_or_sorcery_condition()


def _occurrence_player_reference_is_closed(event,condition,coverage,player):
    from .event_subscriptions import LAND_PLAY_EVENT
    if player == "$context.player":
        from .opponent_library_search import LIBRARY_SEARCHED_EVENT, OPPONENT_OWN_LIBRARY_SEARCH_CONDITION

        if event == LIBRARY_SEARCHED_EVENT:
            return condition == OPPONENT_OWN_LIBRARY_SEARCH_CONDITION
        return event in {LAND_PLAY_EVENT, "spell.cast", "card.drawn", "card.second_draw", "player.scried", "player.surveilled"}
    if player=='$context.previous_controller':return event in OCCURRENCE_CONTROLLER_GRAVEYARD_EVENTS | {
        'card.discarded', 'creature.dies.self', 'permanent.sacrificed',
    }
    if player=='$context.controller':return event in {'land.enter','creature.enter','permanent.enter','artifact.enter','enchantment.enter'}
    if player=='$context.owner':
        return event=='permanent.graveyard' and condition=={'field':'owner','op':'ne','value':'$source.controller'}
    if player == '$context.target':
        return native.DamageEventBindings.player_recipient(event, condition) == player
    if player=='$context.defending_player' and event in {'creature.becomes_blocked','creature.unblocked'}:
        return _source_combat_player_scope(condition) and 'one_or_more_event_batch'not in coverage
    return (player=='$context.defending_player' and event=='creature.attacks'
        and bool({'trigger-event-normalized-public-action','trigger-event-normalized-self-attack'} & set(coverage))
        and 'one_or_more_event_batch' not in coverage)


def combat_damage_energy_effect():
    """Use the committed scalar on the existing controller counter operation."""
    return {
        "op": "place_player_counters",
        "subjects": "controller",
        "counter": "energy",
        "amount": ScalarEffectAmountSpec(ScalarAmountOrigin.EVENT_AMOUNT).to_dict(),
        "source": "$source",
    }


DEATHTOUCH_COMBAT_POISON_FIELD = "controlled_deathtouch_combat_poison_version"
DEATHTOUCH_COMBAT_POISON_CAPABILITY = "counter.producer.controlled_deathtouch_combat_poison"
DEATHTOUCH_COMBAT_POISON_TEMPLATE = "controlled-deathtouch-combat-poison-v1"
DEATHTOUCH_COMBAT_POISON_DEPENDENCIES = (
    DEATHTOUCH_COMBAT_POISON_CAPABILITY, "counter.producer.fixed_player_effect",
    "trigger.event.normalized_damage", "trigger.effect.fixed_event", "trigger.placement.apnap",
)


def deathtouch_combat_poison_condition():
    return {"all": [
        {"field": "source_controller", "op": "eq", "value": "$source.controller"},
        {"field": "source_types", "op": "contains_any", "value": ["creature"]},
        {"field": "source_keywords", "op": "contains_any", "value": ["deathtouch"]},
        {"field": "source_zone", "op": "eq", "value": "battlefield"},
        {"field": "combat", "op": "eq", "value": True},
        {"field": "target_kind", "op": "eq", "value": "player"},
    ]}


def deathtouch_combat_poison_effect():
    return {"op": "place_player_counters", "subjects": "target", "counter": "poison", "amount": 2,
            "target": "$context.target", "source": "$source", DEATHTOUCH_COMBAT_POISON_FIELD: 1}


def deathtouch_combat_poison_program_dependencies(program):
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
    from .effect_shape_walkers import contains_nested_key

    if (DEATHTOUCH_COMBAT_POISON_CAPABILITY not in program.capability_dependencies
            and not contains_nested_key((program.effects, program.handlers), DEATHTOUCH_COMBAT_POISON_FIELD)):
        return ()
    if ((program.event, program.active_zone) != ("damage.dealt", "battlefield")
            or not _mapping_matches(program.event_condition, deathtouch_combat_poison_condition())
            or tuple(FrozenMap(effect) for effect in program.effects) != (FrozenMap(deathtouch_combat_poison_effect()),)
            or not _has_plain_trigger_envelope(program, require_no_limit=True, require_no_target=True)
            or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage):
        raise ValueError("Deathtouch poison requires one original positive combat damage to a player")
    return DEATHTOUCH_COMBAT_POISON_DEPENDENCIES


def bind_deathtouch_combat_poison(host, item, effect):
    context = item.context
    player = host.state.players.get(context.get("target"))
    program = _trusted_program(host, item)
    if (program is None
            or not set(deathtouch_combat_poison_program_dependencies(program)) <= set(program.capability_dependencies)
            or FrozenMap(effect) != FrozenMap(deathtouch_combat_poison_effect())
            or context.get("currently_resolving") is not True or context.get("event") != "damage.dealt"
            or context.get("target_kind") != "player" or context.get("combat") is not True or player is None
            or context.get("source_zone") != "battlefield" or "creature" not in context.get("source_types", ())
            or "deathtouch" not in context.get("source_keywords", ())
            or type(context.get("amount")) is not int or context["amount"] <= 0
            or item.kind not in {"triggered_ability", "triggered_ability_copy"}
            or (item.kind == "triggered_ability" and context.get("source_controller") != item.controller)):
        raise ValueError("Deathtouch poison lost its original committed dealer or player")
    if not player.in_game:
        return None
    return {**{key: value for key, value in effect.items() if key != DEATHTOUCH_COMBAT_POISON_FIELD},
            "target": context["target"], "source": host._stack_source_ref(item)}


COMBAT_DAMAGE_POISON_CAPABILITY = "counter.producer.combat_damage_recipient_poison"


def combat_damage_poison_effect():
    return {
        **combat_damage_energy_effect(), "subjects": "target", "counter": "poison", "target": "$context.target",
    }


def uses_combat_damage_poison(effect):
    return _is_scalar_player_counter(effect) and effect.get("counter") == "poison"


def combat_damage_poison_node_capabilities(effects, target_schema):
    if target_schema is not None or tuple(effects) != (combat_damage_poison_effect(),):
        return ()
    try:
        if ScalarEffectAmountSpec.from_dict(effects[0]["amount"]) != ScalarEffectAmountSpec(ScalarAmountOrigin.EVENT_AMOUNT):
            return ()
    except (TypeError, ValueError):
        return ()
    return (COMBAT_DAMAGE_POISON_CAPABILITY, SCALAR_AMOUNT_CAPABILITY, "counter.producer.fixed_player_effect",
            "counter.producer.fixed_event_trigger", "trigger.event.normalized_damage", "trigger.placement.apnap")


def bind_combat_damage_poison(state, item, effect):
    context = item.context
    player_id = context.get("target")
    player = state.players.get(player_id) if type(player_id) is str else None
    amount = context.get("amount")
    source = context.get("source_logical_object_id")
    if (not combat_damage_poison_node_capabilities((effect,), None)
            or item.kind not in {"triggered_ability", "triggered_ability_copy"} or context.get("event") != "damage.dealt"
            or context.get("combat") is not True or context.get("target_kind") != "player"
            or player is None or type(amount) is not int or amount <= 0
            or type(source) is not str or source.rpartition("@")[0] != item.source_object_id):
        raise ValueError("Combat poison requires the original normalized player damage occurrence")
    return effect if player.in_game else None


def _is_scalar_player_counter(effect):
    amount = effect.get("amount")
    return (effect.get("op") == "place_player_counters" and isinstance(amount, Mapping)
            and amount.get("kind") == SCALAR_AMOUNT_KIND)


def _has_scalar_player_counter(value):
    if isinstance(value, Mapping):
        return _is_scalar_player_counter(value) or any(
            _has_scalar_player_counter(child) for child in value.values()
        )
    return isinstance(value, (list, tuple)) and any(_has_scalar_player_counter(child) for child in value)


def combat_damage_energy_fixed_projection(effect):
    """Prove that the scalar varies only the amount of controller energy."""
    if not _is_scalar_player_counter(effect):
        return None
    expected = combat_damage_energy_effect()
    if effect != expected or ScalarEffectAmountSpec.from_dict(effect["amount"]) != ScalarEffectAmountSpec(ScalarAmountOrigin.EVENT_AMOUNT):
        raise ValueError("Combat damage energy requires one unscaled committed amount and the ability controller")
    return {**expected, "amount": 2}


def combat_damage_energy_runtime_dependencies(program):
    """Independently require the source incarnation and actual player damage event."""
    poison = (COMBAT_DAMAGE_POISON_CAPABILITY in program.capability_dependencies
              or any(uses_combat_damage_poison(effect) for effect in nested_effects(program.effects)))
    if not poison and not _has_scalar_player_counter(program.effects):
        return ()
    if poison:
        required = combat_damage_poison_node_capabilities(program.effects, program.target_schema)
    else:
        required = (SCALAR_AMOUNT_CAPABILITY, "counter.producer.fixed_player_effect",
                    "trigger.event.normalized_damage", "trigger.placement.apnap") if (
            len(program.effects) == 1 and combat_damage_energy_fixed_projection(program.effects[0])
        ) else ()
    if not required:
        raise ValueError("Combat damage counters require the complete triggered result")
    condition = program.event_condition
    expected = (
        {"field": "target_kind", "op": "eq", "value": "player"},
        {"field": "combat", "op": "truthy", "value": True},
        {"field": "source_logical_object_id", "op": "eq", "value": "$source.logical_object_id"},
    )
    predicates = condition.get("all") if isinstance(condition, Mapping) and set(condition) == {"all"} else None
    if (program.event != "damage.dealt.self" or program.active_zone != "battlefield"
            or program.target_schema is not None or program.cost_schema is not None
            or not isinstance(predicates, (list, tuple)) or tuple(predicates) != expected
            or predicates[1]["value"] is not True):
        raise ValueError("Combat damage counters require the original creature's combat damage to a player")
    return required


NONCOMBAT_OPPONENT_DRAW_CAPABILITY = "trigger.result.controlled_noncombat_damage_private_draw"
NONCOMBAT_OPPONENT_DRAW_FIELD = "committed_noncombat_opponent_draw_version"
NONCOMBAT_OPPONENT_DRAW_DEPENDENCIES = (
    NONCOMBAT_OPPONENT_DRAW_CAPABILITY, "trigger.event.normalized_damage", "trigger.effect.fixed_event",
    "trigger.placement.apnap", "zone.draw.library_to_hand", "quantity_expression.scalar_effect_amount",
)


def noncombat_opponent_draw_condition():
    return {"all": [
        {"field": "source_controller", "op": "eq", "value": "$source.controller"},
        {"field": "target_kind", "op": "eq", "value": "player"},
        {"field": "target", "op": "ne", "value": "$source.controller"},
        {"field": "combat", "op": "eq", "value": False},
    ]}


def noncombat_opponent_draw_effect():
    return {"op": "draw", "player": "$controller", "private": True, NONCOMBAT_OPPONENT_DRAW_FIELD: 1,
            "count": ScalarEffectAmountSpec(ScalarAmountOrigin.EVENT_AMOUNT).to_dict()}


def noncombat_opponent_draw_dependencies(program):
    from .effect_shape_walkers import contains_nested_key

    if (NONCOMBAT_OPPONENT_DRAW_CAPABILITY not in program.capability_dependencies
            and not contains_nested_key((program.effects, program.handlers), NONCOMBAT_OPPONENT_DRAW_FIELD)):
        return ()
    if (not native.noncombat_opponent_damage_draw_scope(program)
            or not _mapping_matches(program.event_condition, noncombat_opponent_draw_condition())
            or not native.noncombat_opponent_damage_draw_declared_version(program.effects[0], NONCOMBAT_OPPONENT_DRAW_FIELD)
            or FrozenMap(program.effects[0]) != FrozenMap(noncombat_opponent_draw_effect())):
        raise ValueError("Noncombat damage draw needs its complete opponent damage and private controller result")
    return NONCOMBAT_OPPONENT_DRAW_DEPENDENCIES


def bind_noncombat_opponent_damage_draw(host, item, effect):
    program = _trusted_program(host, item)
    if (program is None
            or NONCOMBAT_OPPONENT_DRAW_CAPABILITY not in program.capability_dependencies
            or not noncombat_opponent_draw_dependencies(program)
            or FrozenMap(effect) != FrozenMap(program.effects[0])):
        raise ValueError("The committed noncombat draw lost its original registered program")
    amount = native.committed_noncombat_opponent_damage_amount(item)
    return {"op": "draw", "player": item.controller, "count": amount, "private": True}
