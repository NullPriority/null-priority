from __future__ import annotations
from collections.abc import Mapping as MappingABC

from ..entry_designations import CHOSEN_COLOR_TARGET_PREDICATE, CHOSEN_CREATURE_TYPE_TARGET_PREDICATE
from .saga_chapter_grants import (
    SAGA_CHAPTER_GRANT_CAPABILITY, SAGA_CHAPTER_GRANT_MECHANIC, saga_chapter_grant_node_capabilities,
)


SAGA_CHAPTER_GRANT_MECHANIC_DEPENDENCIES = {SAGA_CHAPTER_GRANT_MECHANIC: (SAGA_CHAPTER_GRANT_CAPABILITY,)}


_LAZY_IMPORTS__TYPED_EFFECT_RESULT_CAPABILITIES = None
_LAZY_IMPORTS__INDEPENDENT_COHORT_RESULT_CAPABILITIES = None
_LAZY_IMPORTS__OWNED_SPECIAL_RESULT_CAPABILITIES = None
_LAZY_IMPORTS__EARLY_SOURCE_AND_CHOICE_CAPABILITIES = None
_LAZY_IMPORTS__SHARED_AND_SOURCE_RESULT_CAPABILITIES = None
_LAZY_IMPORTS_SPECIAL_NODE_CAPABILITIES = None
_LAZY_IMPORTS_SPECIAL_NODE_COVERED_MECHANICS = None


def combat_damage_hand_exile_linked_play_capabilities(*, effects, target_schema, mechanic_ids):
    from ..object_predicate import ObjectQuerySpec

    if target_schema is not None or len(effects) != 1 or not isinstance(effects[0], MappingABC):
        return ()
    expected = {
        "op": "choose_cards_apnap",
        "actor": "$controller",
        "players": ["$context.target"],
        "target": "$context.target",
        "zone": "hand",
        "predicate": ObjectQuerySpec(zones=("hand",)).to_dict(),
        "count": 1,
        "then": "exile",
        "hidden": True,
        "prompt": "Choose a card from your hand to exile.",
        "grant_linked_normal_play": True,
    }
    effect = effects[0]
    if (
        dict(effect) != expected
        or type(effect.get("count")) is not int
        or effect.get("hidden") is not True
        or effect.get("grant_linked_normal_play") is not True
    ):
        return ()
    return (
        "choice.affected_player.fixed_hand_exile",
        "zone.exile.latest_linked_normal_play",
        "trigger.event.normalized_damage",
        "trigger.effect.fixed_event",
        "trigger.placement.apnap",
        "zone.change.destination_replacement",
    )


def special_or_modal_node_capabilities(
    *, effects, target_schema, mechanics, mechanic_values, cost_schema, modal_mechanics, modal_resolver,
):
    """Dispatch complete owned shapes, including a closed rejection for an invalid Saga grant."""
    from .extra_turn_shapes import turn_reversal_dependencies
    from .activated_cant_be_regenerated import (
        MECHANIC as ACTIVATED_CANT_BE_REGEN_MECHANIC,
        activated_cant_be_regenerated_dependencies,
    )

    if ACTIVATED_CANT_BE_REGEN_MECHANIC in mechanics:
        if cost_schema is not None:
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

    reversal = turn_reversal_dependencies(effects, target_schema, mechanic_values, cost_schema)
    if reversal is not None:
        return reversal
    from .controller_damage_redirection import redirection_node_capabilities
    from .paid_sacrifice_copy import paid_sacrifice_copy_node_capabilities
    from .owner_departure_tokens import OWNER_DEPARTURE_TOKEN_FIELD, owner_departure_token_node_capabilities

    from .event_player_targets import ORIGINAL_CASTER_TARGET_FIELD, first_cast_other_player_damage_node_capabilities
    from .haunt import HAUNT_MOVE, haunt_node_capabilities

    from ..bounded_hand_cast_model import (
        BOUNDED_HAND_CAST_MECHANIC, HIDDEN_HAND_GUESS_MECHANIC, HIDDEN_HAND_GUESS_OPERATION,
        bounded_hand_cast_node_capabilities,
    )

    if HIDDEN_HAND_GUESS_MECHANIC in mechanics or any(
        effect.get("op") == HIDDEN_HAND_GUESS_OPERATION for effect in effects
    ):
        expected = {
            "cr-603-handling-triggered-abilities", "fixed-typed-event-effect-trigger",
            "trigger-event-normalized-damage", BOUNDED_HAND_CAST_MECHANIC, HIDDEN_HAND_GUESS_MECHANIC,
        }
        if (cost_schema is not None or mechanics != expected or len(mechanic_values) != len(expected)
                or len(effects) != 1 or effects[0].get("op") != HIDDEN_HAND_GUESS_OPERATION):
            return ()
        return bounded_hand_cast_node_capabilities(effects=effects, target_schema=target_schema)

    from ..stack_target_change_model import GREATEST_REVEAL_FIELD, GREATEST_REVEAL_OP

    if any(GREATEST_REVEAL_FIELD in effect or effect.get("op") == GREATEST_REVEAL_OP for effect in effects):
        from .stack_target_change_shapes import (
            GREATEST_REVEAL_MECHANICS, greatest_reveal_target_change_capabilities,
        )

        if (cost_schema is not None or mechanics != set(GREATEST_REVEAL_MECHANICS)
                or len(mechanic_values) != len(mechanics)):
            return ()
        return greatest_reveal_target_change_capabilities(
            effects=effects, target_schema=target_schema, mechanic_ids=mechanic_values,
        )

    if any(HAUNT_MOVE in effect for effect in effects):
        return haunt_node_capabilities(effects, target_schema) if cost_schema is None else ()
    if isinstance(target_schema, MappingABC) and ORIGINAL_CASTER_TARGET_FIELD in target_schema:
        required = first_cast_other_player_damage_node_capabilities(effects, target_schema, mechanic_values)
        return special_trigger_envelope_capabilities(required, mechanics)
    if any(OWNER_DEPARTURE_TOKEN_FIELD in effect for effect in effects):
        return special_trigger_envelope_capabilities(
            owner_departure_token_node_capabilities(effects, target_schema), mechanics,
        )
    redirection = redirection_node_capabilities(
        effects=effects, target_schema=target_schema, mechanics=mechanics, cost_schema=cost_schema,
    )
    if redirection is not None:
        return special_trigger_envelope_capabilities(redirection, mechanics)

    paid_copy = paid_sacrifice_copy_node_capabilities(
        effects=effects, target_schema=target_schema, mechanics=mechanics, cost_schema=cost_schema,
    )
    if paid_copy is not None:
        return paid_copy
    from .saga_chapter_grants import COHORT_OPERATION, saga_cohort_dependencies

    if any(effect.get("op") == COHORT_OPERATION for effect in effects):
        if (len(effects) != 1 or target_schema is not None or cost_schema is not None
                or "cr-611-continuous-effects" not in mechanics):
            return ()
        try:
            return saga_cohort_dependencies(effects[0])
        except (TypeError, ValueError, KeyError):
            return ()
    if SAGA_CHAPTER_GRANT_MECHANIC in mechanics:
        required = saga_chapter_grant_node_capabilities(
            effects=effects, target_schema=target_schema, mechanic_ids=mechanics, cost_schema=cost_schema,
        )
        return special_trigger_envelope_capabilities(required, mechanics)
    from .controlled_subtype_damage_batch import controlled_subtype_damage_node_capabilities

    grouped = controlled_subtype_damage_node_capabilities(
        effects=effects, target_schema=target_schema, mechanics=mechanics,
    )
    if grouped is not None:
        return grouped
    if mechanics.intersection(modal_mechanics):
        from .spree_capability_shapes import modal_cost_capabilities

        return modal_cost_capabilities(
            effects=effects, target_schema=target_schema, mechanics=mechanic_values,
            cost_schema=cost_schema, modal_resolver=modal_resolver,
        )
    if (mechanics.intersection({"time-travel", "reciprocal-hand-suspend", "temporary-block-subtype", "shared-creature-type-damage"})
            or any(e.get("op") in {"time_travel", "suspend_nonland_from_hand"} or "shared_creature_type_damage" in e
                   for e in effects)):
        from .time_travel import time_travel_node_capabilities
        return time_travel_node_capabilities(
            effects=effects, target_schema=target_schema, mechanic_ids=mechanics, cost_schema=cost_schema,
        )
    if any(
        isinstance(e, MappingABC) and e.get("op") == "choose_cards_apnap" and "grant_linked_normal_play" in e
        for e in effects
    ):
        return (
            special_trigger_envelope_capabilities(
                combat_damage_hand_exile_linked_play_capabilities(
                    effects=effects, target_schema=target_schema, mechanic_ids=mechanics,
                ),
                mechanics,
            )
            if cost_schema is None else ()
        )
    from .cast_spell_suspend import cast_spell_suspend_node_capabilities

    suspension = cast_spell_suspend_node_capabilities(
        effects=effects, target_schema=target_schema, mechanics=mechanics,
    )
    if suspension is not None:
        return suspension
    from .transform_capability_shapes import counter_end_step_flip_node_capabilities

    flip = counter_end_step_flip_node_capabilities(effects=effects, target_schema=target_schema, mechanics=mechanics)
    if flip is not None:
        return special_trigger_envelope_capabilities(flip, mechanics)
    from ..compiler.turned_face_up_effect_templates import source_turned_face_up_node_capabilities

    turned_up = source_turned_face_up_node_capabilities(
        effects=effects, target_schema=target_schema, mechanic_ids=mechanics, cost_schema=cost_schema,
    )
    if turned_up is not None:
        return special_trigger_envelope_capabilities(turned_up, mechanics)
    required = special_node_capabilities(
        effects=effects, target_schema=target_schema, mechanics=mechanics, cost_schema=cost_schema,
    )
    return None if required is None else special_trigger_envelope_capabilities(required, mechanics)


from .draw_step_drawing_settlement import (
    DRAW_STEP_SETTLEMENT_CAPABILITY, DRAW_STEP_SETTLEMENT_MECHANIC, draw_step_settlement_node_capabilities,
)


def special_trigger_envelope_capabilities(dependencies, mechanics):
    """Preserve ordinary event authority after a nonempty special-body proof."""
    if not dependencies:return dependencies
    from .capabilities import MECHANIC_CAPABILITY_DEPENDENCIES,_SHAPE_GATED_MECHANICS
    events={m for m in mechanics if m not in _SHAPE_GATED_MECHANICS
        and (m=='fixed-typed-event-effect-trigger' or m.startswith('trigger-event-'))}
    if 'third-current-player-life-loss' in mechanics and 'cr-603-handling-triggered-abilities' in mechanics:
        events.add('fixed-typed-event-effect-trigger')
    return tuple(sorted({*dependencies,
        *(cap for m in events for cap in MECHANIC_CAPABILITY_DEPENDENCIES.get(m,())),
        *(('trigger.placement.apnap',) if 'cr-603-handling-triggered-abilities' in mechanics else ())}))


def special_result_trigger_runtime_dependencies(program):
    """Bind executable Manifest/half-life results and their subscriptions."""
    from collections.abc import Mapping
    from .manifest_shapes import manifest_node_capabilities, validate_manifest_result_envelope
    from .target_recipient_results import target_recipient_result_runtime_dependencies, uses_target_recipient_manifest
    from ..fractional_quantity_model import HalfQuantitySpec,HALF_QUANTITY_KIND,HALF_LIFE_CAPABILITY
    validate_manifest_result_envelope(program)
    from .third_life_shapes import third_life_program_dependencies
    from .event_subscriptions import grouped_zone_event_dependencies
    from .cast_coin_transform import coin_runtime_dependencies
    from .haunt import haunt_program_dependencies

    third=third_life_program_dependencies(program)
    required=set(third);manifest=False;half=bool(third)
    required.update(haunt_program_dependencies(program))
    required.update(grouped_zone_event_dependencies(program))
    from .crew_capability_shapes import resolved_crew_runtime_dependencies, vehicle_animation_runtime_dependencies
    from .etb_or_attack_triggers import etb_or_attack_runtime_dependencies

    required.update(vehicle_animation_runtime_dependencies(program))
    required.update(resolved_crew_runtime_dependencies(program))
    required.update(coin_runtime_dependencies(program))
    required.update(etb_or_attack_runtime_dependencies(program))
    from .unpaid_creature_entry import graveyard_copy_program_dependencies

    required.update(graveyard_copy_program_dependencies(program))
    for effect in program.effects:
        if effect.get('op')=='manifest_card':
            if uses_target_recipient_manifest(effect):
                owned = target_recipient_result_runtime_dependencies(program)
            else:
                owned = manifest_node_capabilities(effects=(effect,), target_schema=None, mechanics={"manifest"})
            if not owned:
                raise ValueError("Manifest requires its exact player and result")
            required.update(owned);manifest=True
        amount=effect.get('amount')
        if effect.get('op')=='lose_life' and isinstance(amount,Mapping) and amount.get('kind')==HALF_QUANTITY_KIND:
            HalfQuantitySpec.from_dict(amount);required.add(HALF_LIFE_CAPABILITY);half=True
    if not required:return ()
    if program.event in {'resolve','activate','characteristics.evaluate','intrinsic_ability'}:return tuple(sorted(required))
    required.update({'trigger.effect.fixed_event','trigger.placement.apnap'})
    event=program.event
    if manifest and not half and event in {'permanent.enter.self','creature.dies.self','permanent.graveyard.self'}:
        # Direct source entry/death leaves predate the generic event-result
        # wrapper and retain their separately owned normalized subscription.
        required.discard('trigger.effect.fixed_event')
    if event=='creature.attacks':
        source={'field':'card','op':'eq','value':'$source.ref'}
        required.add('trigger.event.normalized_self_attack' if program.event_condition==source else 'trigger.event.normalized_public_action')
    elif event.startswith('damage.'):
        required.add('trigger.event.normalized_damage')
    elif event=='spell.cast':
        required.add('trigger.event.normalized_spell_cast')
    elif event.removesuffix('.self') in {'land.enter','permanent.enter','artifact.enter','creature.enter','enchantment.enter','creature.dies','permanent.graveyard','artifact.graveyard','permanent.leave'}:
        required.add('trigger.event.normalized_zone_change')
    def condition(value):
        if isinstance(value,Mapping):
            if value.get('field')=='fixed_public_state_condition':
                from ..continuous_conditions import FixedPublicStateConditionSpec,FixedPublicStateConditionKind
                spec=FixedPublicStateConditionSpec.from_dict(value.get('condition'))
                required.add('trigger.condition.fixed_public_state')
                if spec.kind is FixedPublicStateConditionKind.CONTROLLER_CREATURE_NUMERIC_EXISTS:required.add('condition.creature.fixed_numeric_exists')
                if getattr(spec.fact,'value',None)=='unique_player_maximum':required.add('condition.player.unique_maximum')
                if getattr(spec.fact,'value',None)=='opponent_has_greater_metric':required.add('condition.player.opponent_greater_metric')
            for child in value.values():condition(child)
        elif isinstance(value,(list,tuple)):
            for child in value:condition(child)
    condition(program.event_condition)
    return tuple(sorted(required))


def _typed_effect_result_capabilities(effects, target_schema, mechanics):
    global _LAZY_IMPORTS__TYPED_EFFECT_RESULT_CAPABILITIES
    if _LAZY_IMPORTS__TYPED_EFFECT_RESULT_CAPABILITIES is None:
        from .ertai_entry_modes import FIELD as ERTAI, branch_capabilities as ertai_capabilities
        from .first_cast_reveal import OPERATION as FIRST_REVEAL, node_capabilities as first_reveal_capabilities
        from .florian_top_selection import OPERATION as FLORIAN, node_capabilities as florian_capabilities
        from .level_up_granted_attack import FIELD as LEVEL_UP, node_capabilities as level_up_capabilities
        from .mythos_keep_types import FIELD as MYTHOS, node_capabilities as mythos_capabilities
        from .narset_discard_reflexive import OPERATION as NARSET_DISCARD, node_capabilities as narset_discard_capabilities
        from .narset_loyalty_mana import FIELD as NARSET_MANA, node_capabilities as narset_mana_capabilities
        from .opponent_block_control import OPERATION as BLOCK_CONTROL, node_capabilities as block_control_capabilities
        from .token_attack_play import OPERATION as TOKEN_ATTACK_PLAY, node_capabilities as token_attack_capabilities
        from .ultimatum_search import OPERATION as ULTIMATUM, node_capabilities as ultimatum_capabilities
        _LAZY_IMPORTS__TYPED_EFFECT_RESULT_CAPABILITIES = (ERTAI, ertai_capabilities, FIRST_REVEAL, first_reveal_capabilities, FLORIAN, florian_capabilities, LEVEL_UP, level_up_capabilities, MYTHOS, mythos_capabilities, NARSET_DISCARD, narset_discard_capabilities, NARSET_MANA, narset_mana_capabilities, BLOCK_CONTROL, block_control_capabilities, TOKEN_ATTACK_PLAY, token_attack_capabilities, ULTIMATUM, ultimatum_capabilities)
    (ERTAI, ertai_capabilities, FIRST_REVEAL, first_reveal_capabilities, FLORIAN, florian_capabilities, LEVEL_UP, level_up_capabilities, MYTHOS, mythos_capabilities, NARSET_DISCARD, narset_discard_capabilities, NARSET_MANA, narset_mana_capabilities, BLOCK_CONTROL, block_control_capabilities, TOKEN_ATTACK_PLAY, token_attack_capabilities, ULTIMATUM, ultimatum_capabilities) = _LAZY_IMPORTS__TYPED_EFFECT_RESULT_CAPABILITIES

    operations = (
        (FIRST_REVEAL, first_reveal_capabilities), (FLORIAN, florian_capabilities),
        (NARSET_DISCARD, narset_discard_capabilities), (BLOCK_CONTROL, block_control_capabilities),
        (TOKEN_ATTACK_PLAY, token_attack_capabilities), (ULTIMATUM, ultimatum_capabilities),
    )
    fields = (
        (ERTAI, ertai_capabilities), (LEVEL_UP, level_up_capabilities),
        (MYTHOS, mythos_capabilities), (NARSET_MANA, narset_mana_capabilities),
    )
    for operation, resolver in operations:
        if any(effect.get("op") == operation for effect in effects):
            return resolver(effects, target_schema, mechanics)
    for field, resolver in fields:
        if any(field in effect for effect in effects):
            return resolver(effects, target_schema, mechanics)
    return None


def _independent_cohort_result_capabilities(effects, target_schema, mechanics, cost_schema):
    typed = _typed_effect_result_capabilities(effects, target_schema, mechanics)
    if typed is not None:
        return typed

    global _LAZY_IMPORTS__INDEPENDENT_COHORT_RESULT_CAPABILITIES
    if _LAZY_IMPORTS__INDEPENDENT_COHORT_RESULT_CAPABILITIES is None:
        from .combat_source_power_subtype import MECHANIC as COMBAT_SUBTYPE_MECHANIC
        from .combat_source_power_subtype import node_capabilities as combat_subtype_capabilities
        from .first_main_named_copy import FIELD as FIRST_MAIN_COPY_FIELD
        from .first_main_named_copy import node_capabilities as first_main_copy_capabilities
        from .opponent_total_free_cast import SCAN_SCOPES as OPPONENT_TOTAL_SCOPES
        from .opponent_total_free_cast import node_capabilities as opponent_total_capabilities
        from .sphinx_attack_mill_cast import FIELD as SPHINX_MILL_FIELD
        from .sphinx_attack_mill_cast import node_capabilities as sphinx_mill_capabilities
        _LAZY_IMPORTS__INDEPENDENT_COHORT_RESULT_CAPABILITIES = (COMBAT_SUBTYPE_MECHANIC, combat_subtype_capabilities, FIRST_MAIN_COPY_FIELD, first_main_copy_capabilities, OPPONENT_TOTAL_SCOPES, opponent_total_capabilities, SPHINX_MILL_FIELD, sphinx_mill_capabilities)
    (COMBAT_SUBTYPE_MECHANIC, combat_subtype_capabilities, FIRST_MAIN_COPY_FIELD, first_main_copy_capabilities, OPPONENT_TOTAL_SCOPES, opponent_total_capabilities, SPHINX_MILL_FIELD, sphinx_mill_capabilities) = _LAZY_IMPORTS__INDEPENDENT_COHORT_RESULT_CAPABILITIES

    from .animate_land_source_power import (
        FIELD as ANIMATE_LAND_FIELD,
        animate_land_source_power_node_capabilities,
    )
    if any(ANIMATE_LAND_FIELD in effect for effect in effects):
        return animate_land_source_power_node_capabilities(
            effects=effects, target_schema=target_schema, mechanic_ids=mechanics,
        )
    from .backup_attack_triggers import (
        COPY_MODIFIED_MECHANIC,
        LOOK_TOP_POWER_MECHANIC,
        REANIMATE_MECHANIC,
        attack_copy_modified_node_capabilities,
        attack_look_top_power_node_capabilities,
        attack_reanimate_nonland_node_capabilities,
    )
    if REANIMATE_MECHANIC in mechanics:
        return attack_reanimate_nonland_node_capabilities(effects, target_schema, mechanics)
    if COPY_MODIFIED_MECHANIC in mechanics:
        return attack_copy_modified_node_capabilities(effects, target_schema, mechanics)
    if LOOK_TOP_POWER_MECHANIC in mechanics:
        return attack_look_top_power_node_capabilities(effects, target_schema, mechanics)
    from .modal_command_leaves import (
        MILL_THEN_RETURN_TEMPLATE,
        mill_then_return_graveyard_card_capabilities,
        power_damage_then_sacrifice_capabilities,
    )
    if cost_schema is None and (
        cmd_power_sac := power_damage_then_sacrifice_capabilities(
            effects, target_schema, mechanics
        )
    ):
        return cmd_power_sac
    if cost_schema is None and (
        cmd_mill_ret := mill_then_return_graveyard_card_capabilities(
            effects, target_schema, mechanics
        )
    ):
        return cmd_mill_ret
    from .equipped_combat_subtype_deathtouch import (
        ATTACK_BLOCK_FIELD as EQUIPPED_SUBTYPE_DEATHTOUCH_FIELD,
        equipped_combat_damage_token_node_capabilities,
        equipped_subtype_deathtouch_node_capabilities,
    )
    if any(EQUIPPED_SUBTYPE_DEATHTOUCH_FIELD in effect for effect in effects):
        return equipped_subtype_deathtouch_node_capabilities(
            effects=effects, target_schema=target_schema, mechanic_ids=mechanics,
        )
    if (combat_tokens := equipped_combat_damage_token_node_capabilities(
        effects=effects, target_schema=target_schema, mechanic_ids=mechanics,
    )):
        return combat_tokens
    from .equipped_combat_damage_effects import (
        CONNIVE_X_FIELD as EQUIPPED_CONNIVE_X_FIELD,
        GY_CAST_FIELD as EQUIPPED_GY_CAST_FIELD,
        equipped_connive_x_node_capabilities,
        equipped_gy_cast_node_capabilities,
    )
    if any(isinstance(effect, dict) and EQUIPPED_CONNIVE_X_FIELD in effect for effect in effects):
        return equipped_connive_x_node_capabilities(
            effects=effects, target_schema=target_schema, mechanic_ids=mechanics,
        )
    if any(isinstance(effect, dict) and EQUIPPED_GY_CAST_FIELD in effect for effect in effects):
        return equipped_gy_cast_node_capabilities(
            effects=effects, target_schema=target_schema, mechanic_ids=mechanics,
        )
    if any(isinstance(effect.get("followup"), MappingABC) and SPHINX_MILL_FIELD in effect["followup"]
           for effect in effects):
        owner = sphinx_mill_capabilities
    elif COMBAT_SUBTYPE_MECHANIC in mechanics:
        owner = combat_subtype_capabilities
    elif any(FIRST_MAIN_COPY_FIELD in effect for effect in effects):
        owner = first_main_copy_capabilities
    elif any(effect.get("scope") in OPPONENT_TOTAL_SCOPES for effect in effects):
        owner = opponent_total_capabilities
    else:
        return None
    return owner(effects, target_schema, mechanics) if cost_schema is None else ()


def _owned_special_result_capabilities(**context):
    """Keep independently owned special results ahead of generic amount walking."""
    global _LAZY_IMPORTS__OWNED_SPECIAL_RESULT_CAPABILITIES
    if _LAZY_IMPORTS__OWNED_SPECIAL_RESULT_CAPABILITIES is None:
        from .attacker_cadet import ACTIVATION_MECHANIC as CADET_HASTE, activation_node_capabilities as cadet_haste
        from .death_or_exile import node_capabilities as death_or_exile
        from .monarch_combat_creatures import OPERATION as MONARCH_COMBAT, node_capabilities as monarch_combat
        from .attachment_reassignment import attachment_reassignment_node_capabilities
        from .combat_recipient_goad import combat_recipient_goad_node_capabilities
        from .countered_death_land import countered_death_land_node_capabilities
        from .current_base_power_counters import current_base_power_node_capabilities
        from .creature_stat_counter_set import other_creature_stat_counter_node_capabilities
        from ..counter_placement_sets import (
            SOURCE_POWER_COMBAT_TARGET_COUNTER_MECHANIC, source_power_combat_target_counter_node_capabilities,
        )
        from .optional_sacrifice_stats import optional_sacrifice_stat_node_capabilities
        from .shared_return_shapes import shared_return_dependencies
        from .current_combat_blocker_count import current_blocker_bonus_node_capabilities
        from .life_gain_counted_results import life_gain_counter_node_capabilities
        from .recover import recover_node_capabilities
        from .ripple import ripple_node_capabilities
        from .demonstrate import demonstrate_node_capabilities
        from .gravestorm import gravestorm_node_capabilities
        from .current_life_effect_amounts import current_life_node_capabilities
        from .turn_life_loss_recovery import turn_life_loss_node_capabilities
        from .per_player_query_life import per_player_query_life_node_capabilities
        from .per_player_query_damage import per_player_query_damage_node_capabilities
        from .per_player_life_damage import per_player_life_damage_node_capabilities
        from .post_exchange_token import post_exchange_token_node_capabilities
        from .target_player_query_amounts import target_player_query_node_capabilities
        from .attachment_source_return import attachment_source_return_node_capabilities
        from .targeted_discard_spell_copy import targeted_discard_copy_node_capabilities
        from .targeted_return_spell_copy import targeted_return_copy_node_capabilities
        from .graveyard_card_results import graveyard_card_counter_life_node_capabilities
        from .graveyard_exile_branches import graveyard_exile_branch_node_capabilities
        from .graveyard_exile_tokens import graveyard_exile_token_node_capabilities
        from .graveyard_exile_type_outcomes import graveyard_exile_type_outcome_node_capabilities
        from .fixed_counter_movement import fixed_counter_movement_node_capabilities
        from .departure_counter_transfer import departure_counter_transfer_node_capabilities
        from .counter_placement_blocking import counter_placement_blocking_node_capabilities
        from .chosen_counter_placement import chosen_counter_placement_node_capabilities
        from .controlled_attachment_batch import controlled_attachment_set_node_capabilities
        from .captured_draw_keyword_grant import captured_draw_keyword_grant_node_capabilities
        from .captured_counter_keyword_grant import captured_counter_keyword_node_capabilities
        from .source_upkeep_handoff import source_upkeep_handoff_node_capabilities
        from .subtype_damage_controller import subtype_damage_node_capabilities
        from .planar_vote import node_capabilities as planar_vote_node_capabilities
        from .fame_fortune_choices import fame_fortune_node_capabilities
        from .tempt_draw_token import offer_node_capabilities
        from .owned_commander_amount import owned_commander_amount_node_capabilities
        _LAZY_IMPORTS__OWNED_SPECIAL_RESULT_CAPABILITIES = (CADET_HASTE, cadet_haste, death_or_exile, MONARCH_COMBAT, monarch_combat, attachment_reassignment_node_capabilities, combat_recipient_goad_node_capabilities, countered_death_land_node_capabilities, current_base_power_node_capabilities, other_creature_stat_counter_node_capabilities, SOURCE_POWER_COMBAT_TARGET_COUNTER_MECHANIC, source_power_combat_target_counter_node_capabilities, optional_sacrifice_stat_node_capabilities, shared_return_dependencies, current_blocker_bonus_node_capabilities, life_gain_counter_node_capabilities, recover_node_capabilities, ripple_node_capabilities, demonstrate_node_capabilities, gravestorm_node_capabilities, current_life_node_capabilities, turn_life_loss_node_capabilities, per_player_query_life_node_capabilities, per_player_query_damage_node_capabilities, per_player_life_damage_node_capabilities, post_exchange_token_node_capabilities, target_player_query_node_capabilities, attachment_source_return_node_capabilities, targeted_discard_copy_node_capabilities, targeted_return_copy_node_capabilities, graveyard_card_counter_life_node_capabilities, graveyard_exile_branch_node_capabilities, graveyard_exile_token_node_capabilities, graveyard_exile_type_outcome_node_capabilities, fixed_counter_movement_node_capabilities, departure_counter_transfer_node_capabilities, counter_placement_blocking_node_capabilities, chosen_counter_placement_node_capabilities, controlled_attachment_set_node_capabilities, captured_draw_keyword_grant_node_capabilities, captured_counter_keyword_node_capabilities, source_upkeep_handoff_node_capabilities, subtype_damage_node_capabilities, planar_vote_node_capabilities, fame_fortune_node_capabilities, offer_node_capabilities, owned_commander_amount_node_capabilities)
    (CADET_HASTE, cadet_haste, death_or_exile, MONARCH_COMBAT, monarch_combat, attachment_reassignment_node_capabilities, combat_recipient_goad_node_capabilities, countered_death_land_node_capabilities, current_base_power_node_capabilities, other_creature_stat_counter_node_capabilities, SOURCE_POWER_COMBAT_TARGET_COUNTER_MECHANIC, source_power_combat_target_counter_node_capabilities, optional_sacrifice_stat_node_capabilities, shared_return_dependencies, current_blocker_bonus_node_capabilities, life_gain_counter_node_capabilities, recover_node_capabilities, ripple_node_capabilities, demonstrate_node_capabilities, gravestorm_node_capabilities, current_life_node_capabilities, turn_life_loss_node_capabilities, per_player_query_life_node_capabilities, per_player_query_damage_node_capabilities, per_player_life_damage_node_capabilities, post_exchange_token_node_capabilities, target_player_query_node_capabilities, attachment_source_return_node_capabilities, targeted_discard_copy_node_capabilities, targeted_return_copy_node_capabilities, graveyard_card_counter_life_node_capabilities, graveyard_exile_branch_node_capabilities, graveyard_exile_token_node_capabilities, graveyard_exile_type_outcome_node_capabilities, fixed_counter_movement_node_capabilities, departure_counter_transfer_node_capabilities, counter_placement_blocking_node_capabilities, chosen_counter_placement_node_capabilities, controlled_attachment_set_node_capabilities, captured_draw_keyword_grant_node_capabilities, captured_counter_keyword_node_capabilities, source_upkeep_handoff_node_capabilities, subtype_damage_node_capabilities, planar_vote_node_capabilities, fame_fortune_node_capabilities, offer_node_capabilities, owned_commander_amount_node_capabilities) = _LAZY_IMPORTS__OWNED_SPECIAL_RESULT_CAPABILITIES

    effects, targets, mechanics = context["effects"], context["target_schema"], context["mechanic_ids"]
    if any(effect.get("op") == MONARCH_COMBAT for effect in effects):
        return monarch_combat(effects, targets, mechanics)
    if {"other-creature-death-or-exile", "source-power-death-or-exile"}.intersection(mechanics):
        return death_or_exile(effects, targets, mechanics)
    if CADET_HASTE in mechanics:
        return cadet_haste(effects, targets, mechanics)
    independent = _independent_cohort_result_capabilities(
        context["effects"], context["target_schema"], context["mechanic_ids"], context["cost_schema"],
    )
    if independent is not None:
        return independent


    for resolve in (
        combat_recipient_goad_node_capabilities,
        countered_death_land_node_capabilities,
        current_base_power_node_capabilities,
        attachment_reassignment_node_capabilities,
        other_creature_stat_counter_node_capabilities,
    ):
        if owned := resolve(**context):
            return owned
    if SOURCE_POWER_COMBAT_TARGET_COUNTER_MECHANIC in context["mechanic_ids"]:
        return source_power_combat_target_counter_node_capabilities(context["effects"], context["target_schema"])
    from .defending_land_power_pump import defending_land_power_pump_node_capabilities
    from .source_power_self_counters import node_capabilities as source_power_self_counter_capabilities
    from ..semantic_runtime.counter_placement_handlers import target_each_kind_increment_node_capabilities
    for resolver in (
        shared_return_dependencies,
        current_blocker_bonus_node_capabilities,
        defending_land_power_pump_node_capabilities,
        source_power_self_counter_capabilities,
        target_each_kind_increment_node_capabilities,
        optional_sacrifice_stat_node_capabilities,
        life_gain_counter_node_capabilities,
        subtype_damage_node_capabilities,
        gravestorm_node_capabilities,
        demonstrate_node_capabilities,
        recover_node_capabilities,
        ripple_node_capabilities,
        current_life_node_capabilities,
        turn_life_loss_node_capabilities,
        per_player_query_life_node_capabilities,
        per_player_query_damage_node_capabilities,
        per_player_life_damage_node_capabilities,
        target_player_query_node_capabilities,
        attachment_source_return_node_capabilities,
        targeted_discard_copy_node_capabilities,
        targeted_return_copy_node_capabilities,
        graveyard_card_counter_life_node_capabilities,
        graveyard_exile_branch_node_capabilities,
        graveyard_exile_token_node_capabilities,
        post_exchange_token_node_capabilities,
        fixed_counter_movement_node_capabilities,
        departure_counter_transfer_node_capabilities,
        counter_placement_blocking_node_capabilities,
        chosen_counter_placement_node_capabilities,
        controlled_attachment_set_node_capabilities,
        captured_draw_keyword_grant_node_capabilities,
        captured_counter_keyword_node_capabilities,
        graveyard_exile_type_outcome_node_capabilities,
        source_upkeep_handoff_node_capabilities,
        planar_vote_node_capabilities,
        fame_fortune_node_capabilities,
        offer_node_capabilities,
        owned_commander_amount_node_capabilities,
    ):
        if required := resolver(**context):
            return required
    return ()


def _early_source_and_choice_capabilities(effects, target_schema, mechanics, cost_schema):
    global _LAZY_IMPORTS__EARLY_SOURCE_AND_CHOICE_CAPABILITIES
    if _LAZY_IMPORTS__EARLY_SOURCE_AND_CHOICE_CAPABILITIES is None:
        from .cast_x_reveal_creatures import OPERATION as CAST_X_REVEAL, node_capabilities as cast_x_reveal_capabilities
        from .damage_discard_sacrifice import MECHANIC as DAMAGE_DISCARD_SACRIFICE, node_capabilities as damage_discard_sacrifice_capabilities
        from .next_turn_attack_restrictions import directional_attack_node_capabilities
        from .cast_x_nonland import OPERATION as CAST_X_NONLAND
        from .source_counter_attacking_tokens import source_counter_attacking_tokens_node_capabilities
        from .other_attacker_token_modes import other_attacker_token_node_capabilities
        from .created_token_fights import created_token_fight_node_capabilities
        from .apnap_library_reveals import library_reveal_round_node_capabilities
        from .announced_x_damage_hand_cast import announced_x_damage_hand_cast_node_capabilities
        from .upkeep_game_win import artifact_copy_upkeep_win_node_capabilities
        from .bounded_hand_cast import equipped_damage_hand_cast_node_capabilities
        from .artifact_mana_tap_control import artifact_mana_tap_control_node_capabilities
        from .main_phase_combats import main_phase_combat_node_capabilities
        from .temporary_attack_requirements import goad_chapter_node_capabilities
        from .tap_attack_result import tap_attack_node_capabilities
        from .opponent_library_exile_triggers import library_exile_trigger_node_capabilities
        from .temporary_declaration_restrictions import source_controlled_block_node_capabilities
        from .fixed_opponent_land_search import opponent_land_search_node_capabilities
        from .repeated_apnap_payment import payment_round_node_capabilities
        from .private_search_play import private_search_play_node_capabilities
        from .opposing_owner_entry_life import opposing_owner_entry_node_capabilities
        from .linked_library_imprint import linked_library_imprint_shape_capabilities
        from .permanent_resolution_choices import permanent_resolution_choice_capabilities
        _LAZY_IMPORTS__EARLY_SOURCE_AND_CHOICE_CAPABILITIES = (CAST_X_REVEAL, cast_x_reveal_capabilities, DAMAGE_DISCARD_SACRIFICE, damage_discard_sacrifice_capabilities, directional_attack_node_capabilities, CAST_X_NONLAND, source_counter_attacking_tokens_node_capabilities, other_attacker_token_node_capabilities, created_token_fight_node_capabilities, library_reveal_round_node_capabilities, announced_x_damage_hand_cast_node_capabilities, artifact_copy_upkeep_win_node_capabilities, equipped_damage_hand_cast_node_capabilities, artifact_mana_tap_control_node_capabilities, main_phase_combat_node_capabilities, goad_chapter_node_capabilities, tap_attack_node_capabilities, library_exile_trigger_node_capabilities, source_controlled_block_node_capabilities, opponent_land_search_node_capabilities, payment_round_node_capabilities, private_search_play_node_capabilities, opposing_owner_entry_node_capabilities, linked_library_imprint_shape_capabilities, permanent_resolution_choice_capabilities)
    (CAST_X_REVEAL, cast_x_reveal_capabilities, DAMAGE_DISCARD_SACRIFICE, damage_discard_sacrifice_capabilities, directional_attack_node_capabilities, CAST_X_NONLAND, source_counter_attacking_tokens_node_capabilities, other_attacker_token_node_capabilities, created_token_fight_node_capabilities, library_reveal_round_node_capabilities, announced_x_damage_hand_cast_node_capabilities, artifact_copy_upkeep_win_node_capabilities, equipped_damage_hand_cast_node_capabilities, artifact_mana_tap_control_node_capabilities, main_phase_combat_node_capabilities, goad_chapter_node_capabilities, tap_attack_node_capabilities, library_exile_trigger_node_capabilities, source_controlled_block_node_capabilities, opponent_land_search_node_capabilities, payment_round_node_capabilities, private_search_play_node_capabilities, opposing_owner_entry_node_capabilities, linked_library_imprint_shape_capabilities, permanent_resolution_choice_capabilities) = _LAZY_IMPORTS__EARLY_SOURCE_AND_CHOICE_CAPABILITIES
    from .library_creature_arrival import arrival_node_capabilities

    if effects and effects[0].get("op") in (CAST_X_REVEAL, CAST_X_NONLAND):
        return cast_x_reveal_capabilities(effects, target_schema, mechanics)
    if DAMAGE_DISCARD_SACRIFICE in mechanics:
        return damage_discard_sacrifice_capabilities(effects, target_schema, mechanics, cost_schema)
    if directional_attack := directional_attack_node_capabilities(effects, target_schema, mechanics):
        return directional_attack


    if (tokens := source_counter_attacking_tokens_node_capabilities(effects, target_schema)) is not None:
        return tokens if cost_schema is None else ()
    for call in (
        lambda: other_attacker_token_node_capabilities(effects, target_schema, mechanics, cost_schema),
        lambda: created_token_fight_node_capabilities(effects, target_schema, cost_schema),
        lambda: library_reveal_round_node_capabilities(effects, target_schema, cost_schema),
        lambda: equipped_damage_hand_cast_node_capabilities(effects, target_schema, cost_schema),
        lambda: artifact_copy_upkeep_win_node_capabilities(effects, target_schema, cost_schema),
        lambda: announced_x_damage_hand_cast_node_capabilities(effects, target_schema, cost_schema),
        lambda: artifact_mana_tap_control_node_capabilities(effects, target_schema, cost_schema),
        lambda: main_phase_combat_node_capabilities(effects, target_schema, cost_schema),
        lambda: goad_chapter_node_capabilities(effects, target_schema),
        lambda: tap_attack_node_capabilities(effects, target_schema, mechanics, cost_schema),
        lambda: arrival_node_capabilities(effects, target_schema, mechanics, cost_schema),
        lambda: source_controlled_block_node_capabilities(effects, target_schema),
        lambda: library_exile_trigger_node_capabilities(
            effects=effects, target_schema=target_schema, mechanic_ids=mechanics, cost_schema=cost_schema,
        ),
        lambda: opponent_land_search_node_capabilities(effects, target_schema, cost_schema, mechanics),
        lambda: payment_round_node_capabilities(effects, target_schema, cost_schema, mechanics),
        lambda: private_search_play_node_capabilities(effects, target_schema, mechanics, cost_schema),
        lambda: opposing_owner_entry_node_capabilities(effects, target_schema, cost_schema, mechanics),
        lambda: permanent_resolution_choice_capabilities(
            effects=effects, target_schema=target_schema, mechanics=mechanics, cost_schema=cost_schema,
        ),
        lambda: linked_library_imprint_shape_capabilities(effects, target_schema, mechanics),
    ):
        if (result := call()) is not None:
            return result


def _load_shared_and_source_result_imports():
    global _LAZY_IMPORTS__SHARED_AND_SOURCE_RESULT_CAPABILITIES
    if _LAZY_IMPORTS__SHARED_AND_SOURCE_RESULT_CAPABILITIES is None:
        from .graveyard_threshold_transform import FIELD as SURVEIL_TRANSFORM_FIELD, node_dependencies as surveil_transform_node
        from .departure_counter_copy import (
            DEPARTURE_MUTAGEN_FIELD, departure_counter_copy_node_capabilities,
            departure_counter_mutagen_node_capabilities, uses_departure_counter_copy,
        )
        from .cast_trigger_life_payment import CAST_TRIGGER_LIFE_PAYMENT_FIELD, cast_trigger_life_payment_node_capabilities
        from ..conditional_target_preparation_model import RESOLUTION_TARGET_COLOR_FIELD, RESOLUTION_TARGET_COLOR_MECHANIC
        from .hand_graveyard_land_entry import MECHANIC as HAND_GRAVEYARD_LAND_MECHANIC, node_dependencies as hand_graveyard_land_node
        from .opponent_power_treasure import MECHANIC as OPPONENT_POWER_TREASURE, node_dependencies as opponent_power_treasure
        from .opponent_hand_threshold_draw import node_dependencies as hand_threshold_draw, uses as uses_hand_threshold_draw
        from .squirrel_token_copy import MECHANIC as SQUIRREL_COPY, node_dependencies as squirrel_copy
        from .cast_history_token_copy import MECHANIC as CAST_HISTORY_COPY, node_dependencies as cast_history_copy
        from .yojimbo_target import MECHANIC as MIXED_TAPPED_EXILE, node_dependencies as mixed_tapped_exile
        from .announced_damage_draw import MECHANIC as ANNOUNCED_DAMAGE_DRAW, node_dependencies as announced_damage_draw_node
        from .mixed_owner_library_choice import MECHANIC as MIXED_OWNER_LIBRARY, node_dependencies as mixed_owner_library_node
        from ..protected_attack_payment_model import MECHANIC as PROTECTED_ATTACK_PAYMENT_MECHANIC
        from .optional_source_damage import OPTIONAL_SOURCE_DAMAGE_FIELD, optional_source_damage_node_capabilities
        from .collective_source_damage import COLLECTIVE_SOURCE_DAMAGE_FIELD, collective_source_damage_node_capabilities
        from .discarded_card_exile import (
            DISCARD_EXILE_MECHANIC, discarded_card_exile_node_capabilities, uses_discarded_card_exile,
        )
        from .attack_counter_unblockable import (
            ATTACK_COUNTER_UNBLOCKABLE_MECHANIC, attack_counter_unblockable_node_capabilities,
        )
        from .target_creature_power_results import target_creature_power_node_capabilities
        from .target_recipient_results import target_characteristic_token_node_capabilities
        from .prevention_component_shapes import targeted_prevention_result_node_capabilities
        from .optional_draw_discard import is_source_shared_type_draw_discard, source_shared_type_draw_discard_dependencies
        from .kicked_artifact_entry import has_kicked_artifact_entry_limit, kicked_artifact_entry_node_capabilities
        from .entry_x_support import entry_x_support_node_capabilities, has_entry_x_support
        from .entry_x_graveyard_target import entry_x_graveyard_target_node_capabilities, has_entry_x_target_limit
        from .opponents_graveyards_exile_cast import graveyard_pool_cast_node_capabilities
        from .owned_graveyard_turn_play import OPERATION as GRAVEYARD_TURN_PLAY_OPERATION
        from .opponents_graveyards_exile_cast import EXILE_OPERATION as GRAVEYARD_POOL_CAST_OPERATION
        from .announced_mana_value_target import announced_mana_value_node_capabilities, has_announced_mana_value_limit
        _LAZY_IMPORTS__SHARED_AND_SOURCE_RESULT_CAPABILITIES = (SURVEIL_TRANSFORM_FIELD, surveil_transform_node, DEPARTURE_MUTAGEN_FIELD, departure_counter_copy_node_capabilities, departure_counter_mutagen_node_capabilities, uses_departure_counter_copy, CAST_TRIGGER_LIFE_PAYMENT_FIELD, cast_trigger_life_payment_node_capabilities, RESOLUTION_TARGET_COLOR_FIELD, RESOLUTION_TARGET_COLOR_MECHANIC, HAND_GRAVEYARD_LAND_MECHANIC, hand_graveyard_land_node, OPPONENT_POWER_TREASURE, opponent_power_treasure, hand_threshold_draw, uses_hand_threshold_draw, SQUIRREL_COPY, squirrel_copy, CAST_HISTORY_COPY, cast_history_copy, MIXED_TAPPED_EXILE, mixed_tapped_exile, ANNOUNCED_DAMAGE_DRAW, announced_damage_draw_node, MIXED_OWNER_LIBRARY, mixed_owner_library_node, PROTECTED_ATTACK_PAYMENT_MECHANIC, OPTIONAL_SOURCE_DAMAGE_FIELD, optional_source_damage_node_capabilities, COLLECTIVE_SOURCE_DAMAGE_FIELD, collective_source_damage_node_capabilities, DISCARD_EXILE_MECHANIC, discarded_card_exile_node_capabilities, uses_discarded_card_exile, ATTACK_COUNTER_UNBLOCKABLE_MECHANIC, attack_counter_unblockable_node_capabilities, target_creature_power_node_capabilities, target_characteristic_token_node_capabilities, targeted_prevention_result_node_capabilities, is_source_shared_type_draw_discard, source_shared_type_draw_discard_dependencies, has_kicked_artifact_entry_limit, kicked_artifact_entry_node_capabilities, entry_x_support_node_capabilities, has_entry_x_support, entry_x_graveyard_target_node_capabilities, has_entry_x_target_limit, graveyard_pool_cast_node_capabilities, GRAVEYARD_TURN_PLAY_OPERATION, GRAVEYARD_POOL_CAST_OPERATION, announced_mana_value_node_capabilities, has_announced_mana_value_limit)
    return _LAZY_IMPORTS__SHARED_AND_SOURCE_RESULT_CAPABILITIES


def _match_shared_target_and_pool_capabilities(
    *, effects, target_schema, mechanics, cost_schema, resolvers,
):
    (
        target_creature_power_node_capabilities,
        target_characteristic_token_node_capabilities,
        targeted_prevention_result_node_capabilities,
        is_source_shared_type_draw_discard,
        source_shared_type_draw_discard_dependencies,
        has_kicked_artifact_entry_limit,
        kicked_artifact_entry_node_capabilities,
        entry_x_support_node_capabilities,
        has_entry_x_support,
        entry_x_graveyard_target_node_capabilities,
        has_entry_x_target_limit,
        graveyard_pool_cast_node_capabilities,
        GRAVEYARD_TURN_PLAY_OPERATION,
        GRAVEYARD_POOL_CAST_OPERATION,
        announced_mana_value_node_capabilities,
        has_announced_mana_value_limit,
    ) = resolvers

    if prevention := targeted_prevention_result_node_capabilities(
        effects=effects, target_schema=target_schema, cost_schema=cost_schema,
    ):
        return prevention
    if tokens := target_characteristic_token_node_capabilities(effects=effects, target_schema=target_schema, cost_schema=cost_schema):
        return tokens

    if power := target_creature_power_node_capabilities(
        effects=effects, target_schema=target_schema, cost_schema=cost_schema,
    ):
        return power
    from .target_hand_count_shapes import target_hand_count_draw_node_capabilities
    if hand_draw := target_hand_count_draw_node_capabilities(
        effects=effects, target_schema=target_schema, cost_schema=cost_schema,
    ):
        return hand_draw
    predicate = target_schema.get("predicate") if isinstance(target_schema, MappingABC) else None
    if predicate in (CHOSEN_CREATURE_TYPE_TARGET_PREDICATE, CHOSEN_COLOR_TARGET_PREDICATE):
        from .chosen_color_target_shapes import chosen_color_target_node_capabilities
        from .chosen_type_target_shapes import chosen_creature_type_target_node_capabilities

        judge = (chosen_color_target_node_capabilities if predicate == CHOSEN_COLOR_TARGET_PREDICATE
                 else chosen_creature_type_target_node_capabilities)
        return judge(
            effects=effects, target_schema=target_schema, mechanics=mechanics, cost_schema=cost_schema,
        )
    if any(is_source_shared_type_draw_discard(effect) for effect in effects):
        if len(effects) != 1 or target_schema is not None:
            return ()
        try:
            return source_shared_type_draw_discard_dependencies(effects[0])
        except (TypeError, ValueError):
            return ()
    if has_kicked_artifact_entry_limit(target_schema):
        return kicked_artifact_entry_node_capabilities(
            effects=effects, target_schema=target_schema, mechanics=mechanics, cost_schema=cost_schema,
        )
    if has_entry_x_support(target_schema):
        return entry_x_support_node_capabilities(
            effects=effects, target_schema=target_schema, mechanics=mechanics, cost_schema=cost_schema,
        )
    if has_entry_x_target_limit(target_schema):
        return entry_x_graveyard_target_node_capabilities(
            effects=effects, target_schema=target_schema, mechanics=mechanics, cost_schema=cost_schema,
        )
    graveyard_pool = graveyard_pool_cast_node_capabilities(
        effects=effects, target_schema=target_schema, mechanics=mechanics, cost_schema=cost_schema,
    )
    if graveyard_pool is not None:
        return graveyard_pool

    if any(effect.get("op") == GRAVEYARD_TURN_PLAY_OPERATION for effect in effects):
        from .owned_graveyard_turn_play import graveyard_turn_play_node_capabilities

        return graveyard_turn_play_node_capabilities(effects, target_schema, mechanics)

    if any(effect.get("op") == GRAVEYARD_POOL_CAST_OPERATION for effect in effects):
        from .opponents_graveyards_exile_cast import exile_pool_node_capabilities
        from .spell_self_exile import SELF_EXILE, terminal_spell_move_node_capabilities

        if SELF_EXILE.mechanic in mechanics:
            return terminal_spell_move_node_capabilities(
                effects=effects, target_schema=target_schema, mechanics=mechanics, cost_schema=cost_schema,
            )
        return exile_pool_node_capabilities(effects, target_schema, mechanics)

    if has_announced_mana_value_limit(target_schema):
        return announced_mana_value_node_capabilities(
            effects=effects, target_schema=target_schema, mechanics=mechanics, cost_schema=cost_schema,
        )
    return _source_and_public_object_result_capabilities(
        effects=effects, target_schema=target_schema, mechanics=mechanics, cost_schema=cost_schema,
    )


def _shared_and_source_result_capabilities(*,effects,target_schema,mechanics,cost_schema=None):
    """Resolve exact source, target, library, and entry shapes before leaf composition."""
    if (exile_result := _early_source_and_choice_capabilities(effects, target_schema, mechanics, cost_schema)) is not None:
        return exile_result
    (SURVEIL_TRANSFORM_FIELD, surveil_transform_node, DEPARTURE_MUTAGEN_FIELD, departure_counter_copy_node_capabilities, departure_counter_mutagen_node_capabilities, uses_departure_counter_copy, CAST_TRIGGER_LIFE_PAYMENT_FIELD, cast_trigger_life_payment_node_capabilities, RESOLUTION_TARGET_COLOR_FIELD, RESOLUTION_TARGET_COLOR_MECHANIC, HAND_GRAVEYARD_LAND_MECHANIC, hand_graveyard_land_node, OPPONENT_POWER_TREASURE, opponent_power_treasure, hand_threshold_draw, uses_hand_threshold_draw, SQUIRREL_COPY, squirrel_copy, CAST_HISTORY_COPY, cast_history_copy, MIXED_TAPPED_EXILE, mixed_tapped_exile, ANNOUNCED_DAMAGE_DRAW, announced_damage_draw_node, MIXED_OWNER_LIBRARY, mixed_owner_library_node, PROTECTED_ATTACK_PAYMENT_MECHANIC, OPTIONAL_SOURCE_DAMAGE_FIELD, optional_source_damage_node_capabilities, COLLECTIVE_SOURCE_DAMAGE_FIELD, collective_source_damage_node_capabilities, DISCARD_EXILE_MECHANIC, discarded_card_exile_node_capabilities, uses_discarded_card_exile, ATTACK_COUNTER_UNBLOCKABLE_MECHANIC, attack_counter_unblockable_node_capabilities, *trailing_resolvers) = _load_shared_and_source_result_imports()

    if any(SURVEIL_TRANSFORM_FIELD in effect for effect in effects):
        return surveil_transform_node(effects, target_schema, cost_schema)

    if any(DEPARTURE_MUTAGEN_FIELD in effect for effect in effects):
        return departure_counter_mutagen_node_capabilities(effects, target_schema, cost_schema)
    if any(uses_departure_counter_copy(effect) for effect in effects):
        return departure_counter_copy_node_capabilities(
            effects=effects, target_schema=target_schema, mechanics=mechanics, cost_schema=cost_schema,
        )

    if any(CAST_TRIGGER_LIFE_PAYMENT_FIELD in effect for effect in effects):
        return cast_trigger_life_payment_node_capabilities(effects, target_schema)
    if RESOLUTION_TARGET_COLOR_MECHANIC in mechanics or any(RESOLUTION_TARGET_COLOR_FIELD in effect for effect in effects):
        from .conditional_target_preparation import resolution_target_color_node_capabilities
        return resolution_target_color_node_capabilities(effects=effects, target_schema=target_schema, mechanic_ids=mechanics)
    if HAND_GRAVEYARD_LAND_MECHANIC in mechanics:
        return hand_graveyard_land_node(effects,target_schema,mechanics)

    if any(uses_hand_threshold_draw(effect.get("count")) for effect in effects):
        return hand_threshold_draw(effects, target_schema) if cost_schema is None else ()

    for mechanic, resolver in (
        (SQUIRREL_COPY, squirrel_copy), (MIXED_TAPPED_EXILE, mixed_tapped_exile),
        (CAST_HISTORY_COPY, cast_history_copy),
        (OPPONENT_POWER_TREASURE, opponent_power_treasure), (ANNOUNCED_DAMAGE_DRAW, announced_damage_draw_node),
        (MIXED_OWNER_LIBRARY, mixed_owner_library_node),
    ):
        if mechanic in mechanics:
            return resolver(effects, target_schema, mechanics)
    if PROTECTED_ATTACK_PAYMENT_MECHANIC in mechanics:
        from .protected_attack_payments import protected_attack_payment_node_capabilities
        return protected_attack_payment_node_capabilities(effects=effects, target_schema=target_schema, mechanic_ids=mechanics)
    if any(isinstance(effect, MappingABC) and COLLECTIVE_SOURCE_DAMAGE_FIELD in effect for effect in effects):
        return collective_source_damage_node_capabilities(
            effects=effects, target_schema=target_schema, mechanic_ids=mechanics,
        )
    from .discarded_card_exile import (
        DISCARD_EXILE_MECHANIC, discarded_card_exile_node_capabilities,
        graveyard_arrival_exile_node_capabilities, is_graveyard_arrival_exile, uses_discarded_card_exile,
    )
    if any(is_graveyard_arrival_exile(effect) for effect in effects):
        return graveyard_arrival_exile_node_capabilities(
            effects=effects, target_schema=target_schema, cost_schema=cost_schema,
        )
    if DISCARD_EXILE_MECHANIC in mechanics or any(uses_discarded_card_exile(effect) for effect in effects):
        return discarded_card_exile_node_capabilities(
            effects=effects, target_schema=target_schema, mechanics=mechanics, cost_schema=cost_schema,
        )
    if any(isinstance(effect, MappingABC) and OPTIONAL_SOURCE_DAMAGE_FIELD in effect for effect in effects):
        return optional_source_damage_node_capabilities(
            effects=effects, target_schema=target_schema, mechanic_ids=mechanics,
        )

    if ATTACK_COUNTER_UNBLOCKABLE_MECHANIC in mechanics:
        if cost_schema is not None:
            return ()
        return attack_counter_unblockable_node_capabilities(
            effects=effects, target_schema=target_schema, mechanic_ids=mechanics,
        )

    return _match_shared_target_and_pool_capabilities(
        effects=effects, target_schema=target_schema, mechanics=mechanics,
        cost_schema=cost_schema, resolvers=trailing_resolvers,
    )


def _source_and_public_object_result_capabilities(*, effects, target_schema, mechanics, cost_schema):
    from .stack_controller_life_loss import (
        node_capabilities as stack_controller_life_loss_capabilities,
        uses_stack_controller_life_loss,
    )
    if len(effects) == 1 and uses_stack_controller_life_loss(effects[0]):
        return stack_controller_life_loss_capabilities(effects, target_schema, mechanics)
    if len(effects) == 1:
        from .destroy_nonbasic_land_damage import (
            destroy_nonbasic_land_damage_dependencies, uses_destroy_nonbasic_land_damage,
        )
        from .destroy_other_died_draw import (
            destroy_other_died_draw_dependencies, uses_destroy_other_died_draw,
        )
        from .destroy_subtype_toughness_life import (
            destroy_subtype_toughness_dependencies, uses_destroy_subtype_toughness_life,
        )
        from .destruction_result_model import (
            conditional_subtype_exile_dependencies, uses_conditional_subtype_exile,
        )
        for matcher, resolver in (
            (uses_destroy_nonbasic_land_damage, destroy_nonbasic_land_damage_dependencies),
            (uses_destroy_other_died_draw, destroy_other_died_draw_dependencies),
            (uses_destroy_subtype_toughness_life, destroy_subtype_toughness_dependencies),
            (uses_conditional_subtype_exile, conditional_subtype_exile_dependencies),
        ):
            if matcher(effects[0]):
                try:
                    return resolver(effects[0], target_schema)
                except (TypeError, ValueError):
                    return ()
    from ..attachment_destruction_model import (
        ATTACHED_DESTRUCTION_CAPABILITY, AttachedDestructionScope, AttachmentDestructionSetSpec,
    )
    if (len(effects) == 2 and target_schema is not None
            and effects[0].get("op") == "damage"
            and effects[0].get("source") == "$source"
            and effects[0].get("target") == "$target.0"
            and type(effects[0].get("amount")) is int and effects[0]["amount"] >= 1
            and effects[1].get("op") == "destroy_all"
            and effects[1].get("source") == "$source"
            and isinstance(effects[1].get("set"), MappingABC)
            and effects[1]["set"].get("selection_kind") == "attached_permanent_destruction"):
        try:
            spec = AttachmentDestructionSetSpec.from_dict(effects[1]["set"])
        except (TypeError, ValueError):
            return ()
        if spec.scope is AttachedDestructionScope.EQUIPMENT_ON_CREATURE and spec.target_ref == "$target.0":
            return (
                "damage.amount.positive",
                "damage.result.multitype_permanent",
                "damage.source.stack_current_or_lki",
                "target.revalidate_resolution",
                ATTACHED_DESTRUCTION_CAPABILITY,
                "permanent.destroy.fixed_set",
            )
    from .destruction_result_model import (
        NEXT_END_STEP_DESTRUCTION_DEPENDENCIES, NEXT_END_STEP_DESTRUCTION_FIELD,
        validate_next_end_step_destruction,
    )
    if any(NEXT_END_STEP_DESTRUCTION_FIELD in effect for effect in effects):
        if target_schema is not None or len(effects) != 1:
            return ()
        try:
            validate_next_end_step_destruction(effects[0])
        except (TypeError, ValueError):
            return ()
        return NEXT_END_STEP_DESTRUCTION_DEPENDENCIES
    from ..event_card_return import (
        DEATH_LAND_EXILE_MECHANIC, death_exile_then_return_node_capabilities,
        death_land_exile_node_capabilities, has_death_source_exile,
    )
    if DEATH_LAND_EXILE_MECHANIC in mechanics:
        return death_land_exile_node_capabilities(effects, target_schema)
    if effects and has_death_source_exile(effects[0]):
        from ..event_card_return import standalone_death_source_exile_node_capabilities
        from .opponent_death_exile_counters import node_capabilities as opponent_death_exile_counters

        return (opponent_death_exile_counters(effects, target_schema)
                or death_exile_then_return_node_capabilities(effects, target_schema)
                or standalone_death_source_exile_node_capabilities(effects, target_schema))
    if any(e.get("op") == "look_top_shared_type_reveal" for e in effects):
        from .shared_type_library import shared_type_library_node_capabilities
        return shared_type_library_node_capabilities(
            effects=effects, target_schema=target_schema, mechanic_ids=mechanics)
    from .opponent_greatest_power_destruction import (
        GREATEST_POWER_DESTRUCTION_FIELD, greatest_power_destruction_node_capabilities,
    )
    if any(GREATEST_POWER_DESTRUCTION_FIELD in effect for effect in effects):
        return greatest_power_destruction_node_capabilities(
            effects=effects, target_schema=target_schema, mechanic_ids=mechanics,
        )
    from .opponent_greatest_power_exile import GREATEST_POWER_EXILE_FIELD, greatest_power_exile_node_capabilities
    if any(GREATEST_POWER_EXILE_FIELD in effect for effect in effects):
        return greatest_power_exile_node_capabilities(
            effects=effects, target_schema=target_schema, mechanic_ids=mechanics,
        )
    from ..relative_power_target import GREATEST_CREATURE_POWER_PREDICATE
    if isinstance(target_schema, MappingABC) and target_schema.get("predicate") == GREATEST_CREATURE_POWER_PREDICATE:
        from .greatest_power_target_shapes import greatest_power_target_node_capabilities
        return greatest_power_target_node_capabilities(
            effects=effects, target_schema=target_schema, mechanics=mechanics, cost_schema=cost_schema,
        )
    query_result=_owned_special_result_capabilities(
        effects=effects,target_schema=target_schema,mechanic_ids=mechanics,cost_schema=cost_schema)
    if query_result:return query_result
    if any('self_entry_counter' in effect for effect in effects):
        from .source_self_entry_counters import source_self_entry_counter_node_capabilities
        return source_self_entry_counter_node_capabilities(effects=effects, target_schema=target_schema, mechanic_ids=mechanics)
    if any('self_entry_followup' in effect for effect in effects):
        from .self_zone_move_followups import self_entry_followup_node_capabilities
        return self_entry_followup_node_capabilities(effects=effects, target_schema=target_schema, mechanic_ids=mechanics)
    return None


def _face_down_library_capabilities(*, effects, target_schema, mechanics):
    from .cloak_shapes import CLOAK_MECHANIC, cloak_node_capabilities
    if CLOAK_MECHANIC in mechanics:
        return cloak_node_capabilities(effects=effects, target_schema=target_schema, mechanics=mechanics)
    if 'manifest' in mechanics and all(effect.get('op') == 'manifest_card' for effect in effects):
        from .manifest_shapes import manifest_node_capabilities
        return manifest_node_capabilities(effects=effects, target_schema=target_schema, mechanics=mechanics)
    return None


def _protection_or_phase_out_capabilities(effects, target_schema, mechanics, cost_schema):
    from ..phasing_model import PHASE_OUT_OPERATION
    from .next_personal_turn_protection import (
        CAST_ENTRY_PROTECTION_MECHANIC, NEXT_PERSONAL_TURN_PROTECTION_MECHANIC,
        cast_entry_protection_node_capabilities, next_personal_turn_protection_node_capabilities,
    )
    from ..semantic_runtime.mass_sacrifice_reanimate_prior import (
        MASS_SAC_REANIMATE_PRIOR_MECHANIC, mass_sac_reanimate_prior_node_capabilities,
    )
    from ..semantic_runtime.graveyard_adventure import (
        GRAVEYARD_ADVENTURE_MECHANIC, graveyard_adventure_node_capabilities,
    )
    from .occurrence_object_results import phase_out_node_capabilities
    from .targeted_opponent_protection import MECHANIC as OPPONENT_MECHANIC, node_capabilities as opponent_capabilities

    for mechanic, resolver in (
        (GRAVEYARD_ADVENTURE_MECHANIC, graveyard_adventure_node_capabilities),
        (MASS_SAC_REANIMATE_PRIOR_MECHANIC, mass_sac_reanimate_prior_node_capabilities),
        (CAST_ENTRY_PROTECTION_MECHANIC, cast_entry_protection_node_capabilities),
    ):
        if mechanic in mechanics:
            return resolver(
                effects=effects, target_schema=target_schema, mechanic_ids=mechanics,
            ) if cost_schema is None else ()
    if {NEXT_PERSONAL_TURN_PROTECTION_MECHANIC, OPPONENT_MECHANIC}.intersection(mechanics):
        from .spell_self_exile import TERMINAL_SPELL_MOVE_MECHANICS, terminal_spell_move_node_capabilities

        if TERMINAL_SPELL_MOVE_MECHANICS.intersection(mechanics):
            return terminal_spell_move_node_capabilities(
                effects=effects, target_schema=target_schema, mechanics=mechanics, cost_schema=cost_schema,
            )
        if OPPONENT_MECHANIC in mechanics:
            return opponent_capabilities(effects=effects, target_schema=target_schema, mechanics=mechanics) if cost_schema is None else ()
        return next_personal_turn_protection_node_capabilities(
            effects=effects, target_schema=target_schema, mechanic_ids=mechanics,
        )
    if any(effect.get("op") == PHASE_OUT_OPERATION for effect in effects):
        return phase_out_node_capabilities(effects, target_schema, cost_schema=cost_schema)
    return None


def _event_draw_shape_capabilities(effects, target_schema, mechanics):
    """Route event-bound life and draw results through their shape owners."""
    if {'opponent-life-loss-result', 'controller-life-loss-draw'}.intersection(mechanics):
        from .event_outcome_shapes import controller_life_loss_draw_node_capabilities, opponent_life_loss_node_capabilities
        return (controller_life_loss_draw_node_capabilities if 'controller-life-loss-draw' in mechanics
                else opponent_life_loss_node_capabilities)(effects=effects, target_schema=target_schema)
    if any('event_optional_draw_version' in effect for effect in effects):
        from .event_optional_draw_shapes import event_optional_draw_node_capabilities
        return event_optional_draw_node_capabilities(effects=effects,target_schema=target_schema,mechanic_ids=mechanics)
    return None


def _multi_zone_search_shape_capabilities(effects, target_schema, mechanics):
    from ..cast_x_search_model import CAST_X_ZONE_SEARCH_MECHANIC, CAST_X_ZONE_SEARCH_OPERATION, ENTRY_X_ZONE_SEARCH_MECHANIC
    from ..named_search_model import NAMED_ZONE_SEARCH_OPERATION

    if {CAST_X_ZONE_SEARCH_MECHANIC, ENTRY_X_ZONE_SEARCH_MECHANIC}.intersection(mechanics) or any(
        effect.get("op") == CAST_X_ZONE_SEARCH_OPERATION for effect in effects
    ):
        from .cast_x_zone_searches import cast_x_zone_search_node_capabilities

        return cast_x_zone_search_node_capabilities(effects=effects, target_schema=target_schema, mechanic_ids=mechanics)
    if any(effect.get("op") == NAMED_ZONE_SEARCH_OPERATION for effect in effects):
        from .named_searches import named_zone_search_node_capabilities

        return named_zone_search_node_capabilities(effects=effects, target_schema=target_schema, mechanic_ids=mechanics)
    return None


def _special_node_bindings():
    global _LAZY_IMPORTS_SPECIAL_NODE_CAPABILITIES
    if _LAZY_IMPORTS_SPECIAL_NODE_CAPABILITIES is None:
        from .variable_private_draw import FIELD as VARIABLE_DRAW_FIELD, VERSION, dependencies
        from .well_rested_untap import MECHANIC as GRANTED_UNTAP_MECHANIC, node_dependencies as granted_untap_node
        from .nonmana_activation_copy import (
            ATTACHED_ACTIVATION_COPY_MECHANIC, attached_activation_copy_node_dependencies,
            uses_attached_activation_copy,
        )
        from .qualified_library_cast import OPERATION, qualified_library_cast_node_capabilities
        from .event_player_result_shapes import (
            combat_damage_poison_node_capabilities, sacrificed_noncreature_token_poison_capabilities,
            uses_combat_damage_poison, uses_sacrificed_noncreature_token_poison,
        )
        from .apnap_counter_attack_truce import COMMIT, FIELD as TRUCE_FIELD, GOAD_MODE as TRUCE_GOAD_MODE, MECHANIC, counter_attack_truce_node_capabilities
        from .fight_excess_mana import (
            FIGHT_EXCESS_CAPABILITY, FIGHT_EXCESS_MANA_FIELD, RETAIN_ALL_RED_FIELD,
            fight_excess_red_capabilities, is_retained_red,
        )
        from .entry_permanent_results import UNTAPPED_ENTRY_TAP_FIELD, untapped_entry_tap_node_capabilities
        from ..replacement.immutable import FrozenMap
        from .experience_results import (
            EXPERIENCE_DRAW_DAMAGE_MECHANIC, EXPERIENCE_MECHANIC,
            experience_draw_damage_dependencies, experience_pump_dependencies, experience_pump_effect,
        )
        from .experience_scheduled_results import COUNTER_MECHANIC, TOKEN_MECHANIC, experience_scheduled_node_dependencies
        from .cast_coin_transform import random_result_node_capabilities
        from .source_death_legendary_counters import (
            MECHANIC as DEATH_COUNTER_SET_MECHANIC, source_death_legendary_counter_node_dependencies,
        )
        from .source_sacrifice_shapes import fixed_source_sacrifice_node_capabilities, uses_fixed_source_sacrifice_sequence
        from .event_counter_threshold import EVENT_COUNTER_THRESHOLD_MECHANIC, event_counter_threshold_node_capabilities
        from .source_counter_token_release import (
            MECHANIC as TOKEN_RELEASE_MECHANIC, source_counter_token_release_node_dependencies,
            uses_source_counter_token_release,
        )
        from .controlled_return import CONTROLLED_RETURN_FIELD, controlled_return_node_capabilities
        from .distinct_sacrifices import DISTINCT_SACRIFICE_FIELD, distinct_sacrifice_node_capabilities
        from ..drawing.captured_hand import CAPTURED_DRAW_CAST_FIELD, captured_draw_cast_node_capabilities
        from ..bounded_hand_cast_model import BOUNDED_HAND_CAST_FIELD, bounded_hand_cast_node_capabilities
        from ..alternative_discard_model import ALTERNATIVE_DISCARD_MECHANIC
        _LAZY_IMPORTS_SPECIAL_NODE_CAPABILITIES = (VARIABLE_DRAW_FIELD, VERSION, dependencies, GRANTED_UNTAP_MECHANIC, granted_untap_node, ATTACHED_ACTIVATION_COPY_MECHANIC, attached_activation_copy_node_dependencies, uses_attached_activation_copy, OPERATION, qualified_library_cast_node_capabilities, combat_damage_poison_node_capabilities, sacrificed_noncreature_token_poison_capabilities, uses_sacrificed_noncreature_token_poison, COMMIT, TRUCE_FIELD, TRUCE_GOAD_MODE, MECHANIC, counter_attack_truce_node_capabilities, FIGHT_EXCESS_CAPABILITY, FIGHT_EXCESS_MANA_FIELD, RETAIN_ALL_RED_FIELD, fight_excess_red_capabilities, is_retained_red, UNTAPPED_ENTRY_TAP_FIELD, untapped_entry_tap_node_capabilities, FrozenMap, EXPERIENCE_DRAW_DAMAGE_MECHANIC, EXPERIENCE_MECHANIC, experience_draw_damage_dependencies, experience_pump_dependencies, experience_pump_effect, COUNTER_MECHANIC, TOKEN_MECHANIC, experience_scheduled_node_dependencies, random_result_node_capabilities, DEATH_COUNTER_SET_MECHANIC, source_death_legendary_counter_node_dependencies, fixed_source_sacrifice_node_capabilities, uses_fixed_source_sacrifice_sequence, EVENT_COUNTER_THRESHOLD_MECHANIC, event_counter_threshold_node_capabilities, TOKEN_RELEASE_MECHANIC, source_counter_token_release_node_dependencies, uses_source_counter_token_release, CONTROLLED_RETURN_FIELD, controlled_return_node_capabilities, DISTINCT_SACRIFICE_FIELD, distinct_sacrifice_node_capabilities, CAPTURED_DRAW_CAST_FIELD, captured_draw_cast_node_capabilities, BOUNDED_HAND_CAST_FIELD, bounded_hand_cast_node_capabilities, ALTERNATIVE_DISCARD_MECHANIC)
    return _LAZY_IMPORTS_SPECIAL_NODE_CAPABILITIES


def _extended_node_capabilities(effects, target_schema, mechanics, cost_schema):
    from .corrupted_opponent_check import (
        MECHANIC as CORRUPTED_REANIMATE_MECH,
        node_dependencies as corrupted_reanimate_node_capabilities,
    )
    from .dual_opponent_offering import (
        MECHANIC as DUAL_OFFERING_MECH,
        dual_opponent_node_capabilities,
    )
    from .variable_mv_gy_exile_token import (
        MECHANIC as VAR_MV_EXILE_MECH,
        variable_mv_gy_exile_token_node_capabilities,
    )
    from .enchanted_death_lesser_mv_hand import (
        MECHANIC as ENCHANTED_DEATH_MECH,
        enchanted_death_lesser_mv_node_capabilities,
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
    from .reveal_top_split_hand_graveyard import (
        MECHANIC as REVEAL_SPLIT_MECH,
        reveal_top_split_hand_graveyard_node_capabilities,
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
    from .etb_look_top_keep_one_mill_rest import (
        MECHANIC as ETB_LOOK_KEEP_MILL_MECH,
        etb_look_top_keep_one_mill_rest_node_capabilities,
    )
    from .opponent_exile_greatest_mv import (
        MECHANIC as OPP_EXILE_MV_MECH,
        node_capabilities as opp_exile_mv_node_capabilities,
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
    from .opponent_turn_spell_suspend import (
        MECHANIC as OTSS_MECH,
        opponent_turn_spell_suspend_node_capabilities,
    )
    from .commander_return_choice import (
        COMMANDER_RETURN_MECHANIC as CMD_RET_MECH,
        commander_return_node_capabilities,
    )
    from .choose_per_power_destroy_rest import (
        DEPENDENCIES as CPPDR_DEPS,
        MECHANIC as CPPDR_MECH,
        OPERATION as CPPDR_OP,
    )
    from .reanimate_each_player_decayed_zombie import (
        DEPENDENCIES as REPDZ_DEPS,
        MECHANIC as REPDZ_MECH,
        OPERATION as REPDZ_OP,
    )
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
    if OTSS_MECH in mechanics:
        return opponent_turn_spell_suspend_node_capabilities(
            effects=effects, target_schema=target_schema, mechanic_ids=mechanics, cost_schema=cost_schema,
        )
    if CMD_RET_MECH in mechanics:
        return commander_return_node_capabilities(
            effects=effects, target_schema=target_schema, mechanic_ids=mechanics,
        )
    if (
        CPPDR_MECH in mechanics
        and target_schema is None
        and len(effects) == 1
        and effects[0].get("op") == CPPDR_OP
    ):
        return CPPDR_DEPS
    if (
        REPDZ_MECH in mechanics
        and target_schema is None
        and len(effects) == 1
        and effects[0].get("op") == REPDZ_OP
    ):
        return REPDZ_DEPS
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
    from .event_outcome_shapes import bound_trigger_result_capabilities

    return bound_trigger_result_capabilities(effects, target_schema, mechanics, cost_schema)


def special_node_capabilities(*,effects,target_schema,mechanics,cost_schema=None):
    (VARIABLE_DRAW_FIELD, VERSION, dependencies, GRANTED_UNTAP_MECHANIC, granted_untap_node, ATTACHED_ACTIVATION_COPY_MECHANIC, attached_activation_copy_node_dependencies, uses_attached_activation_copy, OPERATION, qualified_library_cast_node_capabilities, combat_damage_poison_node_capabilities, sacrificed_noncreature_token_poison_capabilities, uses_sacrificed_noncreature_token_poison, COMMIT, TRUCE_FIELD, TRUCE_GOAD_MODE, MECHANIC, counter_attack_truce_node_capabilities, FIGHT_EXCESS_CAPABILITY, FIGHT_EXCESS_MANA_FIELD, RETAIN_ALL_RED_FIELD, fight_excess_red_capabilities, is_retained_red, UNTAPPED_ENTRY_TAP_FIELD, untapped_entry_tap_node_capabilities, FrozenMap, EXPERIENCE_DRAW_DAMAGE_MECHANIC, EXPERIENCE_MECHANIC, experience_draw_damage_dependencies, experience_pump_dependencies, experience_pump_effect, COUNTER_MECHANIC, TOKEN_MECHANIC, experience_scheduled_node_dependencies, random_result_node_capabilities, DEATH_COUNTER_SET_MECHANIC, source_death_legendary_counter_node_dependencies, fixed_source_sacrifice_node_capabilities, uses_fixed_source_sacrifice_sequence, EVENT_COUNTER_THRESHOLD_MECHANIC, event_counter_threshold_node_capabilities, TOKEN_RELEASE_MECHANIC, source_counter_token_release_node_dependencies, uses_source_counter_token_release, CONTROLLED_RETURN_FIELD, controlled_return_node_capabilities, DISTINCT_SACRIFICE_FIELD, distinct_sacrifice_node_capabilities, CAPTURED_DRAW_CAST_FIELD, captured_draw_cast_node_capabilities, BOUNDED_HAND_CAST_FIELD, bounded_hand_cast_node_capabilities, ALTERNATIVE_DISCARD_MECHANIC) = _special_node_bindings()
    from .event_player_result_shapes import uses_combat_damage_poison
    if any(VARIABLE_DRAW_FIELD in e or (e.get("op") == "offer_optional_effect" and e.get("schema_version") == VERSION)
           for e in effects):
        if target_schema is not None or cost_schema is not None:
            return ()
        try:
            return dependencies(effects)
        except (TypeError, ValueError, KeyError, AttributeError):
            return ()

    if GRANTED_UNTAP_MECHANIC in mechanics:
        return granted_untap_node(effects, target_schema, cost_schema)
    from .active_opponent_graveyard_entry import (
        active_opponent_graveyard_entry_node_capabilities,
        is_active_opponent_graveyard_entry_effect,
    )
    if any(is_active_opponent_graveyard_entry_effect(e) for e in effects):
        return active_opponent_graveyard_entry_node_capabilities(effects, target_schema)
    if (ext := _extended_node_capabilities(effects, target_schema, mechanics, cost_schema)) is not None:
        return ext
    independent = _independent_cohort_result_capabilities(effects, target_schema, mechanics, cost_schema)
    if independent is not None:
        return independent


    if ATTACHED_ACTIVATION_COPY_MECHANIC in mechanics or any(uses_attached_activation_copy(effect) for effect in effects):
        return (attached_activation_copy_node_dependencies(effects, target_schema, mechanics)
                if cost_schema is None else ())
    if any(effect.get("op") == OPERATION for effect in effects):
        return qualified_library_cast_node_capabilities(effects, target_schema)

    if any(uses_sacrificed_noncreature_token_poison(effect) for effect in effects):
        return sacrificed_noncreature_token_poison_capabilities(effects, target_schema) if cost_schema is None else ()

    if any(uses_combat_damage_poison(effect) for effect in effects):
        return combat_damage_poison_node_capabilities(effects, target_schema) if cost_schema is None else ()
    """Route independently owned special shapes before ordinary leaf composition."""
    if MECHANIC in mechanics or TRUCE_GOAD_MODE in mechanics or any(TRUCE_FIELD in effect or effect.get("op") == COMMIT for effect in effects):
        if cost_schema is not None:
            return ()
        return counter_attack_truce_node_capabilities(
            effects=effects, target_schema=target_schema, mechanic_ids=mechanics,
        )

    if any(FIGHT_EXCESS_MANA_FIELD in effect for effect in effects):
        return fight_excess_red_capabilities(effects, target_schema)
    if any(RETAIN_ALL_RED_FIELD in effect for effect in effects):
        return (FIGHT_EXCESS_CAPABILITY,) if (
            len(effects) == 1 and target_schema is None and is_retained_red(effects[0])
        ) else ()

    if any(UNTAPPED_ENTRY_TAP_FIELD in effect for effect in effects):
        return untapped_entry_tap_node_capabilities(effects, target_schema, cost_schema, mechanics)

    if {COUNTER_MECHANIC, TOKEN_MECHANIC, "controller-combat-experience-target-counters"}.intersection(mechanics):
        return experience_scheduled_node_dependencies(effects, target_schema)
    if EXPERIENCE_DRAW_DAMAGE_MECHANIC in mechanics:
        return experience_draw_damage_dependencies(effects, target_schema)
    if EXPERIENCE_MECHANIC in mechanics:
        return experience_pump_dependencies() if (
            target_schema is None and len(effects) == 1 and FrozenMap(effects[0]) == FrozenMap(experience_pump_effect())
        ) else ()
    if (random_result := random_result_node_capabilities(effects, target_schema, mechanics, cost_schema)) is not None:
        return random_result

    from . import nontoken_entry_copy, source_death_named_counters

    for owner in (nontoken_entry_copy, source_death_named_counters):
        if owner.MECHANIC in mechanics or any(owner.FIELD in effect for effect in effects):
            if cost_schema is not None or target_schema is not None:
                return ()
            return owner.node_dependencies(effects, target_schema, mechanics)
    if DEATH_COUNTER_SET_MECHANIC in mechanics:
        return (source_death_legendary_counter_node_dependencies(effects, target_schema, mechanics)
                if cost_schema is None else ())
    owned=_shared_and_source_result_capabilities(
        effects=effects,target_schema=target_schema,mechanics=mechanics,cost_schema=cost_schema)
    if owned is not None:return owned
    event_result = _event_draw_shape_capabilities(effects, target_schema, mechanics)
    if event_result is not None:
        return event_result
    if uses_fixed_source_sacrifice_sequence(effects):
        return fixed_source_sacrifice_node_capabilities(effects=effects,target_schema=target_schema,mechanic_ids=mechanics)
    if any(effect.get('op') == 'remove_chosen_counter' for effect in effects):
        from .chosen_counter_removal import chosen_counter_removal_node_capabilities
        return chosen_counter_removal_node_capabilities(effects=effects,target_schema=target_schema,mechanic_ids=mechanics)
    if any('optional_target_result' in effect for effect in effects):
        from .optional_target_results import optional_target_result_node_capabilities
        return optional_target_result_node_capabilities(effects=effects,target_schema=target_schema,mechanic_ids=mechanics)
    if len(effects) == 1 and effects[0].get('op') == 'choose_target_basic_land_type':
        from .target_land_type import target_land_type_node_capabilities
        return target_land_type_node_capabilities(effects=effects,target_schema=target_schema,mechanic_ids=mechanics)
    if len(effects) == 1 and effects[0].get('op') == 'recycle_graveyards_into_libraries':
        from .graveyard_recycling import graveyard_recycling_node_capabilities
        return graveyard_recycling_node_capabilities(effects=effects,target_schema=target_schema,mechanic_ids=mechanics)
    if any(effect.get("op") in {"inspect_target_library", "order_target_library_then_offer_shuffle"} for effect in effects):
        from .target_library_inspection import target_library_inspection_node_capabilities
        return target_library_inspection_node_capabilities(effects=effects, target_schema=target_schema, mechanic_ids=mechanics)
    if (zone_search := _multi_zone_search_shape_capabilities(effects, target_schema, mechanics)) is not None:
        return zone_search
    if 'conditional-target-power-preparation' in mechanics or any(e.get('op') == 'apply_if_public_condition' and e.get('schema_version') == 16 for e in effects):
        from .conditional_target_preparation import conditional_prepared_power_capabilities
        return conditional_prepared_power_capabilities(effects=effects, target_schema=target_schema, mechanic_ids=mechanics)
    if 'fixed-awaken-paid-body' in mechanics or isinstance(cost_schema,MappingABC) and 'awaken' in cost_schema:
        from .awaken_shapes import awaken_node_capabilities
        awaken=awaken_node_capabilities(effects=effects,target_schema=target_schema,mechanics=mechanics,cost_schema=cost_schema)
        if awaken is not None:return awaken
    if EVENT_COUNTER_THRESHOLD_MECHANIC in mechanics:
        return event_counter_threshold_node_capabilities(effects, target_schema)

    if TOKEN_RELEASE_MECHANIC in mechanics or any(uses_source_counter_token_release(effect) for effect in effects):
        return (source_counter_token_release_node_dependencies(effects, target_schema, mechanics)
                if cost_schema is None else ())
    if len(effects) == 1 and BOUNDED_HAND_CAST_FIELD in effects[0]:
        return bounded_hand_cast_node_capabilities(effects=effects, target_schema=target_schema)
    if len(effects) == 1 and CAPTURED_DRAW_CAST_FIELD in effects[0]:
        return captured_draw_cast_node_capabilities(effects=effects, target_schema=target_schema)
    if len(effects) == 1 and DISTINCT_SACRIFICE_FIELD in effects[0]:
        return distinct_sacrifice_node_capabilities(effects=effects, target_schema=target_schema)
    if len(effects) == 1 and CONTROLLED_RETURN_FIELD in effects[0]:
        return controlled_return_node_capabilities(
            effects=effects, target_schema=target_schema, mechanic_ids=mechanics,
        )
    if ALTERNATIVE_DISCARD_MECHANIC in mechanics:
        from .alternative_discard_shapes import alternative_discard_node_capabilities
        return alternative_discard_node_capabilities(effects=effects,target_schema=target_schema,mechanic_ids=mechanics)
    return _zone_transition_and_target_capabilities(effects, target_schema, mechanics, cost_schema)


def _zone_transition_and_target_capabilities(effects, target_schema, mechanics, cost_schema):
    from .landfall_plains_return import (
        LANDFALL_DAMAGE_MANA_MECHANIC, MECHANIC as PLAINS_RETURN_MECHANIC,
        landfall_return_capabilities, uses_landfall_damage_mana, uses_landfall_return,
    )

    if {PLAINS_RETURN_MECHANIC, LANDFALL_DAMAGE_MANA_MECHANIC} & mechanics or any(
        uses_landfall_return(effect) or uses_landfall_damage_mana(effect) for effect in effects
    ):
        return landfall_return_capabilities(
            effects=effects, target_schema=target_schema, mechanics=mechanics, cost_schema=cost_schema,
        )
    from .graveyard_card_targets import OPPOSING_GRAVEYARD_RETURN_MECHANIC, opposing_graveyard_return_sequence_capabilities
    if OPPOSING_GRAVEYARD_RETURN_MECHANIC in mechanics:
        return opposing_graveyard_return_sequence_capabilities(effects=effects, target_schema=target_schema)
    from .phase_occurrence_model import PHASE_IN_MECHANIC
    if PHASE_IN_MECHANIC in mechanics:
        from .phase_occurrence_shapes import phase_in_token_node_capabilities

        return phase_in_token_node_capabilities(effects=effects, target_schema=target_schema, mechanic_ids=mechanics)
    from .target_graveyard_flashback import (
        GRAVEYARD_FLASHBACK_MECHANIC, GRAVEYARD_FLASHBACK_SET_MECHANIC,
        graveyard_flashback_set_node_capabilities, target_graveyard_flashback_node_capabilities,
    )
    if GRAVEYARD_FLASHBACK_SET_MECHANIC in mechanics:
        return graveyard_flashback_set_node_capabilities(
            effects=effects, target_schema=target_schema, mechanic_ids=mechanics,
        )
    if GRAVEYARD_FLASHBACK_MECHANIC in mechanics:
        return target_graveyard_flashback_node_capabilities(effects=effects, target_schema=target_schema, mechanic_ids=mechanics)

    from .discarded_card_cast import DISCARDED_CARD_CAST_MECHANIC, discarded_card_cast_node_capabilities
    if DISCARDED_CARD_CAST_MECHANIC in mechanics:
        return discarded_card_cast_node_capabilities(effects, target_schema)
    from ..targeted_graveyard_cast_model import GRAVEYARD_CAST_MECHANIC
    if GRAVEYARD_CAST_MECHANIC in mechanics:
        from .graveyard_card_targets import targeted_graveyard_cast_node_capabilities
        return targeted_graveyard_cast_node_capabilities(effects=effects, target_schema=target_schema, mechanic_ids=mechanics)
    from ..compiler.target_set_result_sequences import TARGET_SET_SEQUENCE_MECHANIC
    if TARGET_SET_SEQUENCE_MECHANIC in mechanics:
        from .target_set_result_sequences import target_set_result_sequence_capabilities
        return target_set_result_sequence_capabilities(effects=effects,target_schema=target_schema,mechanic_ids=mechanics)
    from ..compiler.per_player_target_sets import PER_PLAYER_TARGET_MECHANIC
    if (PER_PLAYER_TARGET_MECHANIC in mechanics or isinstance(target_schema,MappingABC)
            and {'distinct_controllers','retain_controller'}.intersection(target_schema)):
        from .per_player_target_sets import per_player_target_node_capabilities
        return per_player_target_node_capabilities(effects=effects,target_schema=target_schema,mechanic_ids=mechanics)
    if DRAW_STEP_SETTLEMENT_MECHANIC in mechanics:
        return draw_step_settlement_node_capabilities(effects=effects, target_schema=target_schema, cost_schema=cost_schema)
    protection_or_phasing = _protection_or_phase_out_capabilities(effects, target_schema, mechanics, cost_schema)
    if protection_or_phasing is not None:
        return protection_or_phasing
    from ..face_up_effect_model import FACE_UP_EFFECT_MECHANIC,FACE_UP_EFFECT_OPERATION,face_up_node_capabilities
    if FACE_UP_EFFECT_MECHANIC in mechanics or any(effect.get('op')==FACE_UP_EFFECT_OPERATION for effect in effects):
        return face_up_node_capabilities(effects=effects,target_schema=target_schema,mechanics=mechanics)
    if 'all-kind-counter-doubling' in mechanics and 'any-number-target-set' not in mechanics:
        from .all_kind_counter_shapes import all_kind_counter_node_capabilities
        return all_kind_counter_node_capabilities(effects=effects,target_schema=target_schema,mechanic_ids=mechanics)
    if 'any-number-target-set' in mechanics:
        if any(effect.get('op') == 'apply_if_public_condition' and effect.get('schema_version') == 11
               for effect in effects):
            from .kicked_target_replacement_shapes import kicked_target_replacement_capabilities

            return kicked_target_replacement_capabilities(
                effects=effects, target_schema=target_schema, mechanic_ids=mechanics, cost_schema=cost_schema,
            )
        from .any_number_target_shapes import any_number_target_node_capabilities
        deps = any_number_target_node_capabilities(effects=effects, target_schema=target_schema, mechanic_ids=mechanics)
        if not deps or cost_schema is None:
            return deps
        from .casting_additional_cost_groups import fixed_additional_cost_node_capabilities
        cost_deps = fixed_additional_cost_node_capabilities(cost_schema=cost_schema)
        return tuple(sorted({*deps, *cost_deps})) if cost_deps else deps
    if 'quantified-counter-target-set' in mechanics:
        from .counter_target_set_shapes import quantified_counter_target_capabilities
        return quantified_counter_target_capabilities(effects=effects,target_schema=target_schema,mechanic_ids=mechanics)
    return _zone_and_keyword_shape_capabilities(
        effects=effects, target_schema=target_schema, mechanics=mechanics, cost_schema=cost_schema,
    )


def _zone_and_keyword_shape_capabilities(*, effects, target_schema, mechanics, cost_schema):
    from .spell_self_exile import TERMINAL_SPELL_MOVE_MECHANICS, terminal_spell_move_node_capabilities
    if TERMINAL_SPELL_MOVE_MECHANICS.intersection(mechanics):
        return terminal_spell_move_node_capabilities(effects=effects,target_schema=target_schema,
            mechanics=mechanics,cost_schema=cost_schema)
    from .airbend import airbend_node_capabilities

    airbend = airbend_node_capabilities(effects, target_schema, cost_schema)
    if airbend is not None:
        return airbend
    from ..compiler.reanimation_templates import RELATIVE_TARGET_REANIMATION_MECHANIC
    if RELATIVE_TARGET_REANIMATION_MECHANIC in mechanics:
        from .keyword_counter_choice import (
            REANIMATION_KEYWORD_COUNTER_CHOICE_MECHANIC,
            reanimation_keyword_counter_choice_node_capabilities,
        )
        if REANIMATION_KEYWORD_COUNTER_CHOICE_MECHANIC in mechanics:
            return reanimation_keyword_counter_choice_node_capabilities(
                effects=effects, target_schema=target_schema, mechanic_ids=mechanics,
            )
        from ..reanimation_entry_counters import REANIMATION_ENTRY_COUNTER_MECHANIC
        if REANIMATION_ENTRY_COUNTER_MECHANIC in mechanics:
            from .reanimation_entry_counters import reanimation_entry_counter_node_capabilities
            return reanimation_entry_counter_node_capabilities(effects=effects, target_schema=target_schema, mechanic_ids=mechanics)
        from .reanimation_capability_shapes import relative_target_reanimation_node_capabilities
        return relative_target_reanimation_node_capabilities(effects=effects, target_schema=target_schema, mechanics=mechanics)
    from .graveyard_copy_cast_model import GRAVEYARD_COPY_MECHANIC
    if GRAVEYARD_COPY_MECHANIC in mechanics:
        from .graveyard_card_targets import graveyard_copy_cast_node_capabilities
        return graveyard_copy_cast_node_capabilities(effects=effects, target_schema=target_schema, mechanic_ids=mechanics)
    face_down = _face_down_library_capabilities(effects=effects, target_schema=target_schema, mechanics=mechanics)
    if face_down is not None:
        return face_down
    if 'predefined-role-token' in mechanics:
        from .role_token_shapes import role_token_node_capabilities
        return role_token_node_capabilities(effects=effects, target_schema=target_schema, mechanics=mechanics)
    if 'transmute' in mechanics:
        from ..transmute import transmute_node_capabilities
        return transmute_node_capabilities(effects=effects, target_schema=target_schema,
            mechanic_ids=mechanics, cost_schema=cost_schema)
    from .temporary_ability_grant import TEMPORARY_QUOTED_GRANT_MECHANIC, temporary_quoted_grant_node_capabilities
    if TEMPORARY_QUOTED_GRANT_MECHANIC in mechanics:
        return temporary_quoted_grant_node_capabilities(effects=effects, target_schema=target_schema, mechanic_ids=mechanics, cost_schema=cost_schema)
    if 'backup' in mechanics:
        from .temporary_ability_grant import backup_node_capabilities
        return backup_node_capabilities(effects=effects,target_schema=target_schema,mechanic_ids=mechanics,cost_schema=cost_schema)
    if 'extort' in mechanics:
        from .extort import extort_node_capabilities
        return extort_node_capabilities(effects=effects,target_schema=target_schema,mechanic_ids=mechanics,cost_schema=cost_schema)
    if 'public-quantity-mana' in mechanics:
        from .public_quantity_mana_shapes import public_quantity_mana_node_capabilities
        return public_quantity_mana_node_capabilities(effects=effects,target_schema=target_schema,mechanic_ids=mechanics)
    from ..resolution_conditions import RESOLUTION_CONDITION_MECHANIC,RESOLUTION_CONDITION_OPERATION
    from .effect_shape_walkers import nested_effect_operations
    if 'sequential-public-conditions' not in mechanics and (RESOLUTION_CONDITION_MECHANIC in mechanics or RESOLUTION_CONDITION_OPERATION in nested_effect_operations(effects)):
        from .resolution_condition_shapes import resolution_condition_node_capabilities
        return resolution_condition_node_capabilities(effects=effects,target_schema=target_schema,mechanic_ids=mechanics,cost_schema=cost_schema)
    from .fractional_player_result_shapes import standalone_fractional_result_capabilities
    from .nonhand_cast_draw import nonhand_cast_draw_capabilities

    return (
        nonhand_cast_draw_capabilities(effects=effects, target_schema=target_schema, mechanic_ids=mechanics)
        or standalone_fractional_result_capabilities(effects=effects, target_schema=target_schema, mechanics=mechanics)
    )


def _rolled_result_mechanics():
    from .die_roll_draw import CAPABILITY as DIE_DRAW_CAPABILITY, MECHANIC as DIE_DRAW_HAND_SIZE_MECHANIC
    from .die_roll_token_count import CAPABILITY as DIE_TOKEN_COUNT_CAPABILITY, MECHANIC as DIE_TOKEN_COUNT_MECHANIC
    from .rolled_graveyard_reanimation import (
        CAPABILITY as DIE_GRAVEYARD_REANIMATION_CAPABILITY, MECHANIC as DIE_GRAVEYARD_REANIMATION_MECHANIC,
    )
    return {
        DIE_DRAW_CAPABILITY: DIE_DRAW_HAND_SIZE_MECHANIC,
        DIE_TOKEN_COUNT_CAPABILITY: DIE_TOKEN_COUNT_MECHANIC,
        DIE_GRAVEYARD_REANIMATION_CAPABILITY: DIE_GRAVEYARD_REANIMATION_MECHANIC,
    }


_SPECIAL_NODE_COVERED_MECHANICS_LITERALS = {
    "continuous.resolution.target_basic_land_type_choice": "target-basic-land-type-choice",
    "resolution.effect.controller_experience_draw_discard_damage": "fixed-experience-draw-discard-damage",
    "token.creation.controller_upkeep_experience": "controller-upkeep-experience-token-quantity",
    "counter.producer.end_step_controller_experience": "controller-end-step-experience-target-counters",
    "continuous.resolution.controlled_basic_land_type_choice": "controlled-basic-land-type-choice",
    "resolution.effect_program.optional_target_result": "fixed-optional-target-characteristic-result",
    "resolution.effect_program.optional_nonbasic_land_controller_search": "fixed-optional-target-characteristic-result",
    "permanent.flip.original_source": "optional-counter-end-step-source-flip",
    "zone.reanimate.returned_creature_counters": "returned-creature-counters",
    "counter.removal.chosen_kind": "chosen-counter-removal",
    "resolution.event_player.optional_draw": "fixed-event-player-optional-draw",
    'library.top.revealed_distinct_land_cast_put_or_draw': 'public-revealed-top-distinct-land-cast',
    'library.top.shared_type_optional_reveal': 'private-top-shared-type-reveal',
    'library.top.revealed_shared_type.resolving_play': 'private-top-shared-type-play',
    'stack.copy.targeted_fixed_discard_resolution': 'targeted-discard-resolving-copy',
    'choice.public.planar_vote': 'public-planar-vote',
    'choice.opponents.public_fame_or_fortune': 'public-fame-or-fortune',
    'resolution.damage_dealer.subtype_controller_result': 'committed-subtype-damage-controller-result',
    'resolution.choice.optional_source_damage': 'optional-source-damage-alternate',
    'resolution.choice.collective_optional_source_damage': 'collective-optional-source-damage',
    'combat.attack.payment.temporary_protected_defender': 'next-turn-protected-attack-payment',
    'choice.affected_player.graveyard_exile': 'target-player-graveyard-exile-choice',
    'quantity_expression.resolution_paid_creature_stat': 'optional-sacrifice-creature-stat-result',
    'zone.move.owner_bottom_batch': 'private-owner-bottom-order',
    'counter.producer.time_travel': 'time-travel',
    'zone.exile.optional_nonland_mana_value_suspend': 'reciprocal-hand-suspend',
    'damage.batch.target_shared_creature_type': 'shared-creature-type-damage',
    'zone.reanimate.shared_type_sacrifice_departure': 'shared-type-sacrifice-return',
    'life.loss.third_current_player': 'third-current-player-life-loss',
    'keyword.recover.fixed_mana': 'recover-fixed-mana',
    'keyword.recover.half_current_life': 'recover-half-current-life',
    'quantity_expression.current_controller_life': 'current-controller-life-effect-amount',
    'quantity_expression.all_player_turn_life_loss': 'all-player-turn-life-loss-amount',
    'life.loss.per_player_public_quantity': 'per-player-public-query-life-loss',
    'damage.batch.per_player_public_quantity': 'per-player-public-query-damage',
    'damage.batch.per_player_current_life_fraction': 'per-player-current-life-fraction-damage',
    'quantity_expression.target_player_public_query': 'target-player-public-query-amount',
    'casting.resolution.targeted_graveyard': 'targeted-resolving-graveyard-cast',
    'casting.permission.opponents_graveyard_exile_pool': 'opponents-graveyard-exile-pool-cast',
    'casting.permission.targeted_opposing_graveyard_spell': 'opponents-graveyard-exile-pool-cast',
    'casting.permission.owned_graveyard_until_cleanup_with_exile': 'owned-graveyard-play-exile-turn',
    "casting.flashback.target_printed_mana_until_cleanup": "target-graveyard-printed-flashback",
    "library.exile.each_opponent_top_free_one_turn_play": "each-opponent-top-exile-free-one-turn-play",
    "trigger.etb.discard_two_draw_two_nonland_elementals": "etb-discard-two-draw-two-nonland-elementals",
    "casting.flashback.graveyard_spell_set_until_cleanup": "graveyard-spell-set-flashback-until-cleanup",
    'casting.resolution.random_own_graveyard_exile': 'random-own-graveyard-exile-cast',
    'casting.resolution.graveyard_copies': 'resolving-graveyard-copy-cast',
    'casting.resolution.fixed_bounded_hand': 'fixed-bounded-hand-free-cast',
    "zone.mill.optional_land_from_current_owned_graveyard": "scoped-committed-controller-mill",
}


def _load_special_node_covered_mechanics_cache():
    global _LAZY_IMPORTS_SPECIAL_NODE_COVERED_MECHANICS
    from .well_rested_untap import CAPABILITY as GRANTED_UNTAP_RESULTS, MECHANIC as GRANTED_UNTAP_MECHANIC
    from .attachment_reassignment import CAPABILITY as REASSIGN_CAPABILITY, MECHANIC as REASSIGN_MECHANIC
    from .controlled_attachment_batch import CAPABILITY as ATTACHMENT_SET_CAPABILITY, MECHANIC as ATTACHMENT_SET_MECHANIC
    from .creature_stat_counter_set import CAPABILITY as STAT_COUNTER_SET_CAPABILITY, MECHANIC as STAT_COUNTER_SET_MECHANIC
    from .nonmana_activation_copy import ATTACHED_ACTIVATION_COPY_CAPABILITY, ATTACHED_ACTIVATION_COPY_MECHANIC
    from .landfall_plains_return import CAPABILITY as PLAINS_RETURN_CAPABILITY, MECHANIC as PLAINS_RETURN_MECHANIC
    from .artifact_mana_tap_control import EVENT_CAPABILITY as ARTIFACT_TAP_CAPABILITY, MECHANIC as ARTIFACT_TAP_MECHANIC
    from .controller_damage_redirection import (
        CAPABILITY as CONTROLLER_REDIRECTION_CAPABILITY, MECHANIC as CONTROLLER_REDIRECTION_MECHANIC,
    )
    from .combat_prevention_draw import CAPABILITY as COMBAT_PREVENTION_DRAW_CAPABILITY
    from ..counter_placement_sets import (
        SOURCE_POWER_COMBAT_TARGET_COUNTER_CAPABILITY, SOURCE_POWER_COMBAT_TARGET_COUNTER_MECHANIC,
    )
    from .controlled_counter_monstrosity import (
        CONTROLLED_COUNTER_MONSTROSITY_CAPABILITY, CONTROLLED_COUNTER_MONSTROSITY_MECHANIC,
    )
    from .temporary_ability_grant import (
        TEMPORARY_QUOTED_GRANT_MECHANIC, TEMPORARY_COMBAT_DRAW_UNBLOCKABLE_CAPABILITY,
        TEMPORARY_COMBAT_DRAW_UNBLOCKABLE_MECHANIC,
        TEMPORARY_LAND_MANA_GRANT_CAPABILITY, POWER_BOUNDED_COMBAT_DRAW_CAPABILITY, POWER_BOUNDED_COMBAT_DRAW_MECHANIC,
    )
    from .attack_counter_unblockable import (
        ATTACK_COUNTER_UNBLOCKABLE_CAPABILITY, ATTACK_COUNTER_UNBLOCKABLE_MECHANIC,
    )
    from ..phasing_model import PHASE_OUT_CAPABILITY, PHASE_OUT_MECHANIC
    from .source_counter_token_release import CAPABILITY as TOKEN_RELEASE_CAPABILITY, MECHANIC as TOKEN_RELEASE_MECHANIC
    from ..conditional_target_preparation_model import RESOLUTION_TARGET_COLOR_CAPABILITY, RESOLUTION_TARGET_COLOR_MECHANIC
    from .destruction_result_model import DESTRUCTION_CONTROLLER_TOKEN_CAPABILITY, DESTRUCTION_RESULT_MECHANIC
    from .targeted_exile_token_results import TARGET_EXILE_TOKEN_CAPABILITY, TARGET_EXILE_TOKEN_MECHANIC
    from ..creature_power_damage_model import CREATURE_POWER_DAMAGE_MECHANIC, CREATURE_SELF_DAMAGE_SET_CAPABILITY
    from ..library_bottom_result_model import LIBRARY_BOTTOM_RESULT_CAPABILITY, LIBRARY_BOTTOM_RESULT_MECHANIC
    from .temporary_copy_subject import REVEALED_TOP_COPY_CAPABILITY, REVEALED_TOP_COPY_MECHANIC
    from .temporary_occurrence_copy import TEMPORARY_OCCURRENCE_COPY_CAPABILITY, TEMPORARY_OCCURRENCE_COPY_MECHANIC
    from ..linked_library_imprint_model import (
        LIBRARY_IMPRINT_CAPABILITY, LIBRARY_IMPRINT_MECHANIC, LINKED_SAGA_LIBRARY_CAPABILITY, LINKED_SAGA_LIBRARY_MECHANIC,
    )
    from ..source_entry_cast_information import PAID_WHITE_ENTRY_TARGET_CAPABILITY, PAID_WHITE_ENTRY_TARGET_MECHANIC
    from .discarded_card_exile import DISCARD_EXILE_CAPABILITY, DISCARD_EXILE_MECHANIC
    from .discarded_card_cast import DISCARDED_CARD_CAST_CAPABILITY, DISCARDED_CARD_CAST_MECHANIC
    from .next_personal_turn_protection import CAST_ENTRY_PROTECTION_CAPABILITY, CAST_ENTRY_PROTECTION_MECHANIC
    from ..goad_instruction import (
        HAND_COUNT_UNBLOCKABLE_CAPABILITY, HAND_COUNT_UNBLOCKABLE_MECHANIC,
        WATCHED_COMBAT_DRAW_CAPABILITY, WATCHED_COMBAT_DRAW_MECHANIC,
    )
    from .paid_sacrifice_copy import CAPABILITY as PAID_SACRIFICE_COPY_CAPABILITY, MECHANIC as PAID_SACRIFICE_COPY_MECHANIC
    from .cast_coin_transform import CAPABILITY as CAST_COIN_CAPABILITY, MECHANIC as CAST_COIN_MECHANIC
    from .opposing_owner_entry_life import OPPOSING_OWNER_ENTRY_LIFE_CAPABILITY, OPPOSING_OWNER_ENTRY_LIFE_MECHANIC
    from .owned_commander_amount import OWNED_COMMANDER_AMOUNT_CAPABILITY, OWNED_COMMANDER_AMOUNT_MECHANIC
    from .departure_counter_copy import DEPARTURE_COUNTER_COPY_CAPABILITY, DEPARTURE_COUNTER_COPY_MECHANIC
    from . import nontoken_entry_copy, source_death_named_counters
    from .source_death_legendary_counters import CAPABILITY as DEATH_COUNTER_SET_CAPABILITY, MECHANIC as DEATH_COUNTER_SET_MECHANIC
    from .temporary_declaration_restrictions import SOURCE_CONTROLLED_BLOCK_CAPABILITY, SOURCE_CONTROLLED_BLOCK_MECHANIC
    from .untap_tap_damage_grant import CAPABILITY as UNTAP_TAP_DAMAGE_CAPABILITY, MECHANIC as UNTAP_TAP_DAMAGE_MECHANIC
    from .other_attacker_token_modes import CAPABILITY as OTHER_ATTACKERS_CAPABILITY, MECHANIC as OTHER_ATTACKERS_MECHANIC
    from ..semantic_runtime.mass_sacrifice_reanimate_prior import (
        MASS_SAC_REANIMATE_PRIOR_CAPABILITY, MASS_SAC_REANIMATE_PRIOR_MECHANIC,
    )
    from ..semantic_runtime.graveyard_adventure import (
        GRAVEYARD_ADVENTURE_CAPABILITY, GRAVEYARD_ADVENTURE_MECHANIC,
    )
    from ..bounded_hand_cast_model import HIDDEN_HAND_GUESS_CAPABILITY, HIDDEN_HAND_GUESS_MECHANIC
    mapping = {
        HIDDEN_HAND_GUESS_CAPABILITY: HIDDEN_HAND_GUESS_MECHANIC,
        GRANTED_UNTAP_RESULTS: GRANTED_UNTAP_MECHANIC,
        OTHER_ATTACKERS_CAPABILITY: OTHER_ATTACKERS_MECHANIC,
        UNTAP_TAP_DAMAGE_CAPABILITY: UNTAP_TAP_DAMAGE_MECHANIC,
        SAGA_CHAPTER_GRANT_CAPABILITY: SAGA_CHAPTER_GRANT_MECHANIC,
        ATTACHED_ACTIVATION_COPY_CAPABILITY: ATTACHED_ACTIVATION_COPY_MECHANIC,
        CONTROLLER_REDIRECTION_CAPABILITY: CONTROLLER_REDIRECTION_MECHANIC,
        PAID_SACRIFICE_COPY_CAPABILITY: PAID_SACRIFICE_COPY_MECHANIC,
        SOURCE_CONTROLLED_BLOCK_CAPABILITY: SOURCE_CONTROLLED_BLOCK_MECHANIC,
        PAID_WHITE_ENTRY_TARGET_CAPABILITY: PAID_WHITE_ENTRY_TARGET_MECHANIC,
        CAST_ENTRY_PROTECTION_CAPABILITY: CAST_ENTRY_PROTECTION_MECHANIC,
        MASS_SAC_REANIMATE_PRIOR_CAPABILITY: MASS_SAC_REANIMATE_PRIOR_MECHANIC,
        GRAVEYARD_ADVENTURE_CAPABILITY: GRAVEYARD_ADVENTURE_MECHANIC,
        OPPOSING_OWNER_ENTRY_LIFE_CAPABILITY: OPPOSING_OWNER_ENTRY_LIFE_MECHANIC,
        OWNED_COMMANDER_AMOUNT_CAPABILITY: OWNED_COMMANDER_AMOUNT_MECHANIC,
        DRAW_STEP_SETTLEMENT_CAPABILITY: DRAW_STEP_SETTLEMENT_MECHANIC,
        **_rolled_result_mechanics(),
        CAST_COIN_CAPABILITY: CAST_COIN_MECHANIC,
        DEPARTURE_COUNTER_COPY_CAPABILITY: DEPARTURE_COUNTER_COPY_MECHANIC,
        nontoken_entry_copy.CAPABILITY: nontoken_entry_copy.MECHANIC,
        source_death_named_counters.CAPABILITY: source_death_named_counters.MECHANIC,
        DEATH_COUNTER_SET_CAPABILITY: DEATH_COUNTER_SET_MECHANIC,
        COMBAT_PREVENTION_DRAW_CAPABILITY: TEMPORARY_QUOTED_GRANT_MECHANIC,
        "continuous.ability.temporary_each_color_protection": TEMPORARY_QUOTED_GRANT_MECHANIC,
        "continuous.ability.temporary_commander_lifelink": TEMPORARY_QUOTED_GRANT_MECHANIC,
        SOURCE_POWER_COMBAT_TARGET_COUNTER_CAPABILITY: SOURCE_POWER_COMBAT_TARGET_COUNTER_MECHANIC,
        CONTROLLED_COUNTER_MONSTROSITY_CAPABILITY: CONTROLLED_COUNTER_MONSTROSITY_MECHANIC,
        TEMPORARY_COMBAT_DRAW_UNBLOCKABLE_CAPABILITY: TEMPORARY_COMBAT_DRAW_UNBLOCKABLE_MECHANIC,
        POWER_BOUNDED_COMBAT_DRAW_CAPABILITY: POWER_BOUNDED_COMBAT_DRAW_MECHANIC,
        LIBRARY_IMPRINT_CAPABILITY: LIBRARY_IMPRINT_MECHANIC,
        LINKED_SAGA_LIBRARY_CAPABILITY: LINKED_SAGA_LIBRARY_MECHANIC,
        DISCARD_EXILE_CAPABILITY: DISCARD_EXILE_MECHANIC,
        DISCARDED_CARD_CAST_CAPABILITY: DISCARDED_CARD_CAST_MECHANIC,
        ATTACK_COUNTER_UNBLOCKABLE_CAPABILITY: ATTACK_COUNTER_UNBLOCKABLE_MECHANIC,
        LIBRARY_BOTTOM_RESULT_CAPABILITY: LIBRARY_BOTTOM_RESULT_MECHANIC,
        REVEALED_TOP_COPY_CAPABILITY: REVEALED_TOP_COPY_MECHANIC,
        TEMPORARY_OCCURRENCE_COPY_CAPABILITY: TEMPORARY_OCCURRENCE_COPY_MECHANIC,
        PLAINS_RETURN_CAPABILITY: PLAINS_RETURN_MECHANIC,
        PHASE_OUT_CAPABILITY: PHASE_OUT_MECHANIC,
        TOKEN_RELEASE_CAPABILITY: TOKEN_RELEASE_MECHANIC,
        RESOLUTION_TARGET_COLOR_CAPABILITY: RESOLUTION_TARGET_COLOR_MECHANIC,
        DESTRUCTION_CONTROLLER_TOKEN_CAPABILITY: DESTRUCTION_RESULT_MECHANIC,
        TARGET_EXILE_TOKEN_CAPABILITY: TARGET_EXILE_TOKEN_MECHANIC,
        CREATURE_SELF_DAMAGE_SET_CAPABILITY: CREATURE_POWER_DAMAGE_MECHANIC,
        **_SPECIAL_NODE_COVERED_MECHANICS_LITERALS,
        HAND_COUNT_UNBLOCKABLE_CAPABILITY: HAND_COUNT_UNBLOCKABLE_MECHANIC,
        WATCHED_COMBAT_DRAW_CAPABILITY: WATCHED_COMBAT_DRAW_MECHANIC,
        ATTACHMENT_SET_CAPABILITY: ATTACHMENT_SET_MECHANIC,
        STAT_COUNTER_SET_CAPABILITY: STAT_COUNTER_SET_MECHANIC,
        REASSIGN_CAPABILITY: REASSIGN_MECHANIC,
        ARTIFACT_TAP_CAPABILITY: ARTIFACT_TAP_MECHANIC,
    }
    _LAZY_IMPORTS_SPECIAL_NODE_COVERED_MECHANICS = (
        PAID_SACRIFICE_COPY_CAPABILITY,
        TEMPORARY_LAND_MANA_GRANT_CAPABILITY,
        TEMPORARY_QUOTED_GRANT_MECHANIC,
        mapping,
    )
    return _LAZY_IMPORTS_SPECIAL_NODE_COVERED_MECHANICS


def special_node_covered_mechanics(supplied):
    """Keep special capability coverage with its typed shape routing."""
    if _LAZY_IMPORTS_SPECIAL_NODE_COVERED_MECHANICS is None:
        _load_special_node_covered_mechanics_cache()
    PAID_SACRIFICE_COPY_CAPABILITY, TEMPORARY_LAND_MANA_GRANT_CAPABILITY, TEMPORARY_QUOTED_GRANT_MECHANIC, mapping = (
        _LAZY_IMPORTS_SPECIAL_NODE_COVERED_MECHANICS
    )
    return _special_case_covered_mechanics(
        PAID_SACRIFICE_COPY_CAPABILITY, TEMPORARY_LAND_MANA_GRANT_CAPABILITY, TEMPORARY_QUOTED_GRANT_MECHANIC, mapping, supplied,
    )


def _special_case_covered_mechanics(PAID_SACRIFICE_COPY_CAPABILITY, TEMPORARY_LAND_MANA_GRANT_CAPABILITY, TEMPORARY_QUOTED_GRANT_MECHANIC, mapping, supplied):
    covered = {mechanic for capability, mechanic in mapping.items() if capability in supplied}
    from .saga_chapter_grants import COHORT_CAPABILITY

    if COHORT_CAPABILITY in supplied:
        covered.add("cr-611-continuous-effects")
    if {"state.sector.space_sculptor", "planeswalker.space_sculptor.sector_abilities"} <= set(supplied):
        covered.add("space sculptor")
    if {"continuous.resolution.fixed_characteristics_until_end_of_turn",
        "continuous.resolution.declaration_rules_until_end_of_turn", "target.revalidate_resolution"} <= set(supplied):
        covered.add("temporary-block-subtype")

    from .rolled_combat_counters import DEPENDENCIES as ROLLED_COUNTER_DEPENDENCIES, MECHANIC as ROLLED_COUNTER_MECHANIC

    if {"quantity_expression.controller_experience", "counter.producer.fixed_event_trigger"} <= set(supplied):
        covered.add("controller-combat-experience-target-counters")
    if {"zone.draw.library_to_hand", "condition.history.spell_origin"} <= set(supplied):
        from .nonhand_cast_draw import NONHAND_CAST_DRAW_MECHANIC

        covered.add(NONHAND_CAST_DRAW_MECHANIC)
    if set(ROLLED_COUNTER_DEPENDENCIES).issubset(supplied):
        covered.add(ROLLED_COUNTER_MECHANIC)
    if PAID_SACRIFICE_COPY_CAPABILITY in supplied:
        covered.add("cr-601-casting-spells")
    if TEMPORARY_LAND_MANA_GRANT_CAPABILITY in supplied:
        covered.update({TEMPORARY_QUOTED_GRANT_MECHANIC, "cr-611-continuous-effects"})
    covered.update(_additional_special_node_mechanics(supplied))
    return covered


def _additional_special_node_mechanics(supplied):
    from ..source_block_defender_model import SOURCE_BLOCK_DEFENDER_CAPABILITY, SOURCE_BLOCK_DEFENDER_MECHANIC

    from .combat_source_power_subtype import CAPABILITY as COMBAT_SUBTYPE, MECHANIC as COMBAT_SUBTYPE_MECHANIC
    from .first_main_named_copy import CAPABILITY as FIRST_MAIN_COPY, MECHANIC as FIRST_MAIN_COPY_MECHANIC
    from .opponent_total_free_cast import CAPABILITY as OPPONENT_TOTAL_FREE_CAST, MECHANIC as OPPONENT_TOTAL_FREE_CAST_MECHANIC
    from .opponent_total_free_cast import EXILE_CAPABILITY as OPPONENT_TOTAL_EXILE, EXILE_MECHANIC as OPPONENT_TOTAL_EXILE_MECHANIC

    covered = {
        mechanic for capability, mechanic in (
            (COMBAT_SUBTYPE, COMBAT_SUBTYPE_MECHANIC),
            (FIRST_MAIN_COPY, FIRST_MAIN_COPY_MECHANIC),
            (OPPONENT_TOTAL_FREE_CAST, OPPONENT_TOTAL_FREE_CAST_MECHANIC),
            (OPPONENT_TOTAL_EXILE, OPPONENT_TOTAL_EXILE_MECHANIC),
            ("combat.block.opponent_requirement_controller_choice", "opponent-block-requirement-and-choice"),
            ("trigger.reflexive.optional_nonland_discard_mana_damage", "loyalty-nonland-discard-reflexive-damage"),
            ("mana.production.narset_noncreature_loyalty_choice", "narset-life-restricted-three-color-mana"),
            ("trigger.entry.optional_counter_or_destroy_controller_draw", "entry-counter-or-destroy-controller-draw"),
            ("library.search.distinct_monocolor_opponent_exclusion_free_cast", "distinct-monocolor-opponent-choice-free-casts"),
        ) if capability in supplied
    }
    from ..targeted_graveyard_cast_model import GRAVEYARD_CAST_MECHANIC, PAID_RELATIVE_CAST_CAPABILITY

    if PAID_RELATIVE_CAST_CAPABILITY in supplied:
        from .graveyard_card_targets import paid_relative_cast_capabilities

        if set(paid_relative_cast_capabilities()) <= supplied:
            covered.add(GRAVEYARD_CAST_MECHANIC)
    if SOURCE_BLOCK_DEFENDER_CAPABILITY in supplied:
        covered.update({SOURCE_BLOCK_DEFENDER_MECHANIC, "cr-611-continuous-effects"})
    from .counter_placement_blocking import COUNTER_PLACEMENT_BLOCKING_CAPABILITY
    if COUNTER_PLACEMENT_BLOCKING_CAPABILITY in supplied:
        covered.add("cr-611-continuous-effects")
    if {"cost.counter.source_fixed_resolution", "effect.choice.optional_fixed_mana_payment"} <= supplied:
        from ..fixed_effect_payment import MANDATORY_SOURCE_COUNTER_FOLLOWUP_MECHANIC
        covered.add(MANDATORY_SOURCE_COUNTER_FOLLOWUP_MECHANIC)
    if "trigger.event.normalized_life_loss" in supplied:
        covered.update({"trigger-event-normalized-life-loss", "opponent-life-loss-result", "controller-life-loss-draw"})
    return covered
