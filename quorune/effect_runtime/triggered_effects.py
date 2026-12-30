"""Resolve choices and targets carried by the registered domain effect family.

Keep schema fields separate from the resolution inputs that the stack added.
The typed operation owners validate these arguments and commit all changes.
"""
from __future__ import annotations

from typing import Mapping

from ..errors import GameRuleError


def _strip_runtime_keys(effect, keys):
    if not any(key in effect for key in keys):
        return effect
    return {key: value for key, value in effect.items() if key not in keys}


def _resolve_card_arg(host, raw_card):
    if raw_card is None:
        raise GameRuleError('Granted death reward requires a dying card')
    if isinstance(raw_card, str):
        card = host.state.cards.get(raw_card) or next(
            (entry for entry in host.state.cards.values() if getattr(entry, 'ref', None) == raw_card),
            None,
        )
        if card is None:
            raise GameRuleError(f'Granted death reward card not found: {raw_card!r}')
        return card
    return raw_card


def _dispatch_variable_mv_gy_exile_token(host, effect, *, actor, operation, reason):
    from ..rules import variable_mv_gy_exile_token as mod
    stack_item = effect.get('stack_item')
    announced_x = effect.get('announced_x')
    if announced_x is None and 'x_value' in effect:
        announced_x = effect.get('x_value')
    if announced_x is None and stack_item is not None:
        announced_x = getattr(stack_item, 'x_value', None)
    clean = _strip_runtime_keys(
        effect,
        (
            'announced_x', 'x_value', 'target_ref', 'target_snapshot',
            'owner_relation', 'source_ref', 'stack_item',
            'exile_replacement_selections', 'token_replacement_selections',
            'counter_replacement_selections',
        ),
    )
    return mod.resolve_variable_mv_gy_exile_token(
        host, clean, actor=actor,
        announced_x=announced_x,
        target_ref=effect.get('target_ref'),
        target_snapshot=effect.get('target_snapshot'),
        owner_relation=effect.get('owner_relation', 'any'),
        source_ref=effect.get('source_ref'),
        stack_item=stack_item,
        reason=reason,
        exile_replacement_selections=effect.get('exile_replacement_selections', ()),
        token_replacement_selections=effect.get('token_replacement_selections', ()),
        counter_replacement_selections=effect.get('counter_replacement_selections', ()),
    )


def _dispatch_dual_opponent_step(host, effect, *, actor, operation, reason):
    from ..rules import dual_opponent_offering as mod
    step_effect = (
        effect['step_effect']
        if 'step_effect' in effect
        else _strip_runtime_keys(
            effect,
            (
                'opponent', 'stack_ref', 'stack_item',
                'sacrifice_choices', 'return_choices', 'replacement_selections',
            ),
        )
    )
    return mod.resolve_dual_opponent_step(
        host, step_effect, actor=actor,
        opponent=effect.get('opponent'),
        stack_ref=effect.get('stack_ref', 'dual_opponent_spell'),
        reason=reason,
        stack_item=effect.get('stack_item'),
        sacrifice_choices=effect.get('sacrifice_choices'),
        return_choices=effect.get('return_choices'),
        replacement_selections=effect.get('replacement_selections', ()),
    )


def _resolve_bounce_power_counters(host, effect, *, actor, operation, reason):
    from ..rules.bounce_power_counters import resolve_bounce_power_counters

    return resolve_bounce_power_counters(
        host, effect, actor=actor, selected_ref=effect.get('selected_ref'),
        source_object_id=effect.get('source_object_id'),
        source_logical_object_id=effect.get('source_logical_object_id'), reason=reason,
    )


def _resolve_exile_donate_source(host, effect, *, actor, operation, reason):
    from ..rules.exile_donate_source import resolve_exile_donate_source

    return resolve_exile_donate_source(
        host, effect, actor=actor, accept=effect.get('accept'),
        target_ref=effect.get('target_ref'), target_schema=effect.get('target_schema'),
        source_object_id=effect.get('source_object_id'),
        source_logical_object_id=effect.get('source_logical_object_id'), reason=reason,
    )


def _execute_free_hand_spell_attack(host, effect, *, actor, operation, reason):
    from ..rules.free_hand_spell_attack import execute_free_hand_spell_attack

    return execute_free_hand_spell_attack(host, effect, actor=actor, operation=operation, reason=reason)


def _resolve_equipped_subtype_deathtouch(host, effect, *, actor, operation, reason):
    from ..rules.equipped_combat_subtype_deathtouch import resolve_equipped_subtype_deathtouch

    return resolve_equipped_subtype_deathtouch(
        host, effect, actor=actor, equipped_ref=effect.get('card'), reason=reason,
    )


def _resolve_attack_copy_modified_creatures(host, effect, *, actor, operation, reason):
    from ..rules.backup_attack_triggers import resolve_attack_copy_modified_creatures

    return resolve_attack_copy_modified_creatures(host, effect, actor=actor, reason=reason)


def _resolve_attack_look_top_power(host, effect, *, actor, operation, reason):
    from ..rules.backup_attack_triggers import resolve_attack_look_top_power

    return resolve_attack_look_top_power(host, effect, actor=actor, reason=reason)


def _resolve_active_opponent_graveyard_entry(host, effect, *, actor, operation, reason):
    from ..rules.active_opponent_graveyard_entry import resolve_active_opponent_graveyard_entry

    return resolve_active_opponent_graveyard_entry(
        host, effect, actor=actor, reason=reason,
    )


def _resolve_each_player_reveal_mv_loss(host, effect, *, actor, operation, reason):
    from ..rules.each_player_reveal_mv_loss import resolve_each_player_reveal_mv_loss

    return resolve_each_player_reveal_mv_loss(
        host,
        _strip_runtime_keys(effect, ('source_card', 'source_ref', 'stack_item', 'life_replacement_selections', 'zone_replacement_selections')),
        actor=actor,
        source_card=effect.get('source_card'),
        source_ref=effect.get('source_ref'),
        stack_item=effect.get('stack_item'),
        life_replacement_selections=effect.get('life_replacement_selections'),
        zone_replacement_selections=effect.get('zone_replacement_selections'),
        reason=reason,
    )


def _resolve_opponent_gy_library_reanimate(host, effect, *, actor, operation, reason):
    from ..rules.opponent_gy_library_reanimate import resolve_opponent_gy_library_reanimate

    return resolve_opponent_gy_library_reanimate(
        host,
        actor=actor,
        target_ref=effect.get('target_ref', effect.get('card')),
        expected_logical_object_id=effect.get('expected_logical_object_id'),
        types_any=effect.get('types_any', ('artifact', 'creature')),
        owner_relation=effect.get('owner_relation', 'opponent'),
        tapped=effect.get('tapped', False),
        replacement_selections=effect.get('replacement_selections', ()),
        stack_item=effect.get('stack_item'),
        reason=reason,
    )


def _resolve_life_gained_pay_token(host, effect, *, actor, operation, reason):
    from ..rules.life_gained_pay_token import resolve_life_gained_pay_token

    return resolve_life_gained_pay_token(
        host,
        _strip_runtime_keys(effect, ('pay', 'source_card', 'source_object_id', 'source_ref', 'token_replacement_selections', 'stack_item')),
        actor=actor,
        pay=effect.get('pay'),
        source_card=effect.get('source_card'),
        source_object_id=effect.get('source_object_id'),
        source_ref=effect.get('source_ref'),
        token_replacement_selections=effect.get('token_replacement_selections', ()),
        stack_item=effect.get('stack_item'),
        reason=reason,
    )


def _resolve_sac_power_loss_or_penalty(host, effect, *, actor, operation, reason):
    from ..rules.sac_power_loss_or_penalty import resolve_sac_power_loss_or_penalty

    return resolve_sac_power_loss_or_penalty(
        host,
        _strip_runtime_keys(effect, ('selected_ref', 'source_card', 'source_object_id', 'source_logical_object_id', 'sacrifice_replacement_selections', 'life_replacement_selections', 'stack_item')),
        actor=actor,
        selected_ref=effect.get('selected_ref'),
        source_card=effect.get('source_card'),
        source_object_id=effect.get('source_object_id'),
        source_logical_object_id=effect.get('source_logical_object_id'),
        sacrifice_replacement_selections=effect.get('sacrifice_replacement_selections', ()),
        life_replacement_selections=effect.get('life_replacement_selections', ()),
        stack_item=effect.get('stack_item'),
        reason=reason,
    )


def _resolve_optional_pay_x_search(host, effect, *, actor, operation, reason):
    from ..rules.optional_pay_x_search import resolve_optional_pay_x_search

    return resolve_optional_pay_x_search(
        host,
        _strip_runtime_keys(effect, ('pay', 'x_value', 'selected_ref', 'source_card', 'source_ref', 'payment_response', 'replacement_selections', 'stack_item')),
        actor=actor,
        pay=effect.get('pay'),
        x_value=effect.get('x_value'),
        selected_ref=effect.get('selected_ref'),
        source_card=effect.get('source_card'),
        source_ref=effect.get('source_ref'),
        payment_response=effect.get('payment_response'),
        replacement_selections=effect.get('replacement_selections', ()),
        stack_item=effect.get('stack_item'),
        reason=reason,
    )


def _resolve_dynamic_punisher_sacrifice(host, effect, *, actor, operation, reason):
    from ..rules.dynamic_punisher_sacrifice import resolve_dynamic_punisher_sacrifice

    return resolve_dynamic_punisher_sacrifice(
        host,
        _strip_runtime_keys(effect, ('affected_player', 'selected_ref', 'source_card', 'source_ref', 'replacement_selections', 'stack_item')),
        actor=actor,
        affected_player=effect.get('affected_player'),
        selected_ref=effect.get('selected_ref'),
        source_card=effect.get('source_card'),
        source_ref=effect.get('source_ref'),
        replacement_selections=effect.get('replacement_selections', ()),
        stack_item=effect.get('stack_item'),
        reason=reason,
    )


def _resolve_turn_died_gy_batch_return(host, effect, *, actor, operation, reason):
    from ..rules.turn_died_gy_batch_return import resolve_turn_died_gy_batch_return

    return resolve_turn_died_gy_batch_return(
        host,
        _strip_runtime_keys(effect, ('accept', 'source_card', 'source_object_id', 'source_logical_object_id', 'replacement_selections', 'stack_item')),
        actor=actor,
        accept=effect.get('accept'),
        source_card=effect.get('source_card'),
        source_object_id=effect.get('source_object_id'),
        source_logical_object_id=effect.get('source_logical_object_id'),
        replacement_selections=effect.get('replacement_selections', ()),
        stack_item=effect.get('stack_item'),
        reason=reason,
    )


def _resolve_place_counter_grant_death_reward(host, effect, *, actor, operation, reason):
    from ..rules.bounty_counter_death_reward import resolve_place_counter_grant_death_reward

    return resolve_place_counter_grant_death_reward(
        host,
        _strip_runtime_keys(effect, ('target_ref', 'card', 'source_card', 'source_ref', 'replacement_selections', 'stack_item')),
        actor=actor,
        target_ref=effect.get('target_ref', effect.get('card')),
        source_card=effect.get('source_card'),
        source_ref=effect.get('source_ref'),
        replacement_selections=effect.get('replacement_selections', ()),
        stack_item=effect.get('stack_item'),
        reason=reason,
    )


def _resolve_granted_death_rewards(host, effect, *, actor, operation, reason):
    from ..rules.bounty_counter_death_reward import resolve_granted_death_rewards

    return resolve_granted_death_rewards(
        host,
        _resolve_card_arg(host, effect.get('card')),
        last_known_controller=effect.get('last_known_controller'),
        last_known_counters=effect.get('last_known_counters'),
        reason=reason,
    )


def _apply_protection_from_player_until_next_turn(host, effect, *, actor, operation, reason):
    from ..rules.extra_turn_player_protection import apply_protection_from_player_until_next_turn

    return apply_protection_from_player_until_next_turn(host, effect, actor=actor, operation=operation, reason=reason)


def _resolve_cycling_gy_batch_return(host, effect, *, actor, operation, reason):
    from ..rules.cycling_gy_batch_return import resolve_cycling_gy_batch_return

    return resolve_cycling_gy_batch_return(
        host,
        _strip_runtime_keys(effect, ('target_refs', 'source_card', 'source_object_id', 'source_logical_object_id', 'entry_cast_information', 'announcement_snapshot', 'allow_partial_fizzle', 'stack_item', 'replacement_selections')),
        actor=actor,
        target_refs=effect.get('target_refs', ()),
        source_card=effect.get('source_card'),
        source_object_id=effect.get('source_object_id'),
        source_logical_object_id=effect.get('source_logical_object_id'),
        entry_cast_information=effect.get('entry_cast_information'),
        announcement_snapshot=effect.get('announcement_snapshot'),
        allow_partial_fizzle=effect.get('allow_partial_fizzle', False),
        stack_item=effect.get('stack_item'),
        replacement_selections=effect.get('replacement_selections'),
        reason=reason,
    )


def _resolve_land_search_recipient(host, effect, *, actor, operation, reason):
    from ..rules.land_search_recipient import resolve_land_search_recipient

    return resolve_land_search_recipient(
        host,
        _strip_runtime_keys(effect, ('target_player', 'accept', 'selected_ref', 'source_card', 'source_ref', 'replacement_selections', 'stack_item')),
        actor=actor,
        target_player=effect.get('target_player'),
        accept=effect.get('accept', True),
        selected_ref=effect.get('selected_ref'),
        source_card=effect.get('source_card'),
        source_ref=effect.get('source_ref'),
        replacement_selections=effect.get('replacement_selections', ()),
        stack_item=effect.get('stack_item'),
        reason=reason,
    )


def _resolve_colored_hand_reveal_shrink(host, effect, *, actor, operation, reason):
    from ..rules.colored_hand_reveal_shrink import resolve_colored_hand_reveal_shrink

    return resolve_colored_hand_reveal_shrink(
        host,
        _strip_runtime_keys(effect, ('selected_refs', 'target_ref', 'target_object_id', 'target_logical_object_id', 'source_card', 'source_ref', 'stack_item')),
        actor=actor,
        selected_refs=effect.get('selected_refs', ()),
        target_ref=effect.get('target_ref'),
        target_object_id=effect.get('target_object_id'),
        target_logical_object_id=effect.get('target_logical_object_id'),
        source_card=effect.get('source_card'),
        source_ref=effect.get('source_ref'),
        stack_item=effect.get('stack_item'),
        reason=reason,
    )


def _resolve_subtype_sacrifice_reflexive(host, effect, *, actor, operation, reason):
    from ..rules.subtype_sacrifice_reflexive import resolve_subtype_sacrifice_reflexive

    return resolve_subtype_sacrifice_reflexive(
        host,
        _strip_runtime_keys(effect, ('selected_refs', 'source_card', 'source_object_id', 'source_logical_object_id', 'replacement_selections', 'stack_item', 'queue_reflexive')),
        actor=actor,
        selected_refs=effect.get('selected_refs', ()),
        source_card=effect.get('source_card'),
        source_object_id=effect.get('source_object_id'),
        source_logical_object_id=effect.get('source_logical_object_id'),
        replacement_selections=effect.get('replacement_selections', ()),
        stack_item=effect.get('stack_item'),
        queue_reflexive=effect.get('queue_reflexive', True),
        reason=reason,
    )


def _resolve_opponent_creature_sacrifices(host, effect, *, actor, operation, reason):
    from ..rules.subtype_sacrifice_reflexive import resolve_opponent_creature_sacrifices

    return resolve_opponent_creature_sacrifices(
        host,
        actor=actor,
        count=effect.get('count'),
        choices_by_seat=effect.get('choices_by_seat'),
        opponent_types=effect.get('opponent_types', ('creature',)),
        replacement_selections=effect.get('replacement_selections', ()),
        reason=reason,
    )


def _resolve_gy_free_spell_cast_exile(host, effect, *, actor, operation, reason):
    from ..rules.gy_free_spell_cast_exile import resolve_gy_free_spell_cast_exile

    return resolve_gy_free_spell_cast_exile(
        host,
        _strip_runtime_keys(effect, ('selected_card_ref', 'response', 'bound_value', 'stack_item', 'source_ref', 'replacement_selections')),
        actor=actor,
        selected_card_ref=effect.get('selected_card_ref'),
        response=effect.get('response'),
        bound_value=effect.get('bound_value'),
        stack_item=effect.get('stack_item'),
        source_ref=effect.get('source_ref'),
        replacement_selections=effect.get('replacement_selections', ()),
        reason=reason,
    )


def _resolve_copy_single_target_all_others(host, effect, *, actor, operation, reason):
    from ..rules.copy_single_target_all_others import resolve_copy_single_target_all_others

    return resolve_copy_single_target_all_others(
        host,
        _strip_runtime_keys(effect, ('target_item', 'source_item', 'order', 'require_hand_cast')),
        actor=actor,
        target_item=effect.get('target_item'),
        source_item=effect.get('source_item'),
        order=effect.get('order'),
        require_hand_cast=effect.get('require_hand_cast'),
        reason=reason,
    )


def _apply_counter_opponent_abilities(host, effect, *, actor, operation, reason):
    from ..rules.opponent_ability_sweep import apply_counter_opponent_abilities

    return apply_counter_opponent_abilities(host, effect, actor=actor, operation=operation, reason=reason)


def _dispatch_corrupted_opponent_reanimate(host, effect, *, actor, reason):
    from ..rules.corrupted_opponent_check import (
        SNAPSHOT_FIELD,
        CorruptedCastSnapshot,
        CorruptedOpponentReanimateSpec,
        resolve_corrupted_opponent_reanimate,
    )

    stack_item = effect.get('stack_item')
    raw_spec = effect.get('corrupted_opponent_reanimate')
    spec = (
        raw_spec
        if isinstance(raw_spec, CorruptedOpponentReanimateSpec)
        else CorruptedOpponentReanimateSpec.from_dict(raw_spec)
    )
    raw_snapshot = effect.get('cast_snapshot')
    if raw_snapshot is None and stack_item is not None:
        item_ctx = getattr(stack_item, 'context', None) or {}
        override = item_ctx.get('target_schema_override') if isinstance(item_ctx, Mapping) else None
        if isinstance(override, Mapping):
            raw_snapshot = override.get(SNAPSHOT_FIELD)
    if raw_snapshot is None:
        raise GameRuleError('Corrupted opponent reanimate requires a cast-time poison snapshot')
    cast_snapshot = (
        raw_snapshot
        if isinstance(raw_snapshot, CorruptedCastSnapshot)
        else CorruptedCastSnapshot.from_dict(raw_snapshot)
    )
    target_groups = effect.get('target_groups')
    if target_groups is None and stack_item is not None:
        item_ctx = getattr(stack_item, 'context', None)
        if isinstance(item_ctx, Mapping):
            target_groups = item_ctx.get('target_groups')
    return resolve_corrupted_opponent_reanimate(
        host,
        actor=actor,
        spec=spec,
        cast_snapshot=cast_snapshot,
        target_groups={} if target_groups is None else target_groups,
        expected_logical_object_ids=effect.get('expected_logical_object_ids') or {},
        reason=reason,
        replacement_selections=effect.get('replacement_selections') or (),
        stack_item=stack_item,
    )


def _dispatch_graveyard_upkeep_die_roll_return(host, effect, *, actor, reason):
    from ..rules.graveyard_upkeep_die_roll import bind_graveyard_upkeep_die_roll
    from ..self_zone_move import SelfZoneMoveIntent, resolve_self_zone_move

    stack_item = effect.get('stack_item')
    if stack_item is None:
        runtime_src = effect.get('_runtime_source')
        stack_ref = runtime_src.get('stack_ref') if isinstance(runtime_src, Mapping) else None
        if stack_ref:
            stack_item = next((entry for entry in host.state.stack if entry.ref == stack_ref), None)
    if stack_item is None:
        raise GameRuleError('Graveyard upkeep die-roll return requires a resolving stack item')
    move_effect = bind_graveyard_upkeep_die_roll(
        host,
        stack_item,
        _strip_runtime_keys(effect, ('stack_item', 'instruction_pointer', 'replacement_selections', '_runtime_source')),
        instruction_pointer=0 if effect.get('instruction_pointer') is None else effect.get('instruction_pointer'),
    )
    if move_effect is None:
        return None
    card = host.state.cards.get(stack_item.source_object_id)
    if card is None:
        return None
    intent = SelfZoneMoveIntent(
        actor=actor,
        object_id=card.object_id,
        card_ref=card.ref,
        logical_object_id=card.logical_object_id,
        origin=move_effect['origin'],
        destination=move_effect['destination'],
        tapped=bool(move_effect.get('tapped', False)),
        source_form=move_effect.get('source_form', 'card'),
        stack_ref=getattr(stack_item, 'ref', None),
        replacement_selections=tuple(effect.get('replacement_selections') or ()),
    )
    return resolve_self_zone_move(host, intent)


RESOLUTION_HANDLERS = {
    "bounce_power_counters": _resolve_bounce_power_counters,
    "exile_donate_source": _resolve_exile_donate_source,
    "free_hand_spell_attack": _execute_free_hand_spell_attack,
    "grant_equipped_and_controlled_subtype_keyword_eot": _resolve_equipped_subtype_deathtouch,
    "attack_copy_attacking_modified_creatures": _resolve_attack_copy_modified_creatures,
    "attack_look_top_power_permanent": _resolve_attack_look_top_power,
    "active_opponent_graveyard_entry": _resolve_active_opponent_graveyard_entry,
    "each_player_reveal_mv_loss": _resolve_each_player_reveal_mv_loss,
    "opponent_gy_library_reanimate": _resolve_opponent_gy_library_reanimate,
    "life_gained_pay_token": _resolve_life_gained_pay_token,
    "sac_power_loss_or_penalty": _resolve_sac_power_loss_or_penalty,
    "exile_mv_x_gy_creature_create_token_with_x_counters": _dispatch_variable_mv_gy_exile_token,
    "optional_pay_x_search": _resolve_optional_pay_x_search,
    "dynamic_punisher_sacrifice": _resolve_dynamic_punisher_sacrifice,
    "turn_died_gy_batch_return": _resolve_turn_died_gy_batch_return,
    "place_counter_grant_death_reward": _resolve_place_counter_grant_death_reward,
    "counter_bound_death_reward_resolve": _resolve_granted_death_rewards,
    "protection_from_player_until_next_turn": _apply_protection_from_player_until_next_turn,
    "return_cycling_permanent_cards_from_graveyard": _resolve_cycling_gy_batch_return,
    "land_search_recipient": _resolve_land_search_recipient,
    "colored_hand_reveal_shrink": _resolve_colored_hand_reveal_shrink,
    "subtype_sacrifice_reflexive": _resolve_subtype_sacrifice_reflexive,
    "subtype_sacrifice_reflexive_opponents": _resolve_opponent_creature_sacrifices,
    "cast_gy_free_spell_exile": _resolve_gy_free_spell_cast_exile,
    "copy_single_target_all_others": _resolve_copy_single_target_all_others,
    "resolve_dual_opponent_step": _dispatch_dual_opponent_step,
    "counter_opponent_abilities": _apply_counter_opponent_abilities,
    'enchanted_death_lesser_mv_hand_put': lambda host, effect, *, actor, operation, reason: __import__(
        'quorune.rules.enchanted_death_lesser_mv_hand', fromlist=('execute_enchanted_death_lesser_mv_hand',),
    ).execute_enchanted_death_lesser_mv_hand(host, effect, actor=actor, operation=operation, reason=reason),
    'enchanted_death_lesser_mv_reattach_aura': lambda host, effect, *, actor, operation, reason: __import__(
        'quorune.rules.enchanted_death_lesser_mv_hand', fromlist=('execute_delayed_reattach_aura',),
    ).execute_delayed_reattach_aura(host, effect, actor=actor, operation=operation, reason=reason),
    'unplayed_opponent_land_entry': lambda host, effect, *, actor, operation, reason: __import__(
        'quorune.rules.unplayed_opponent_land_entry', fromlist=('resolve_unplayed_opponent_land_entry',),
    ).resolve_unplayed_opponent_land_entry(
        host,
        _strip_runtime_keys(
            effect,
            (
                'source_logical_object_id',
                'program_key',
                'accept',
                'selected_ref',
                'source_ref',
                'replacement_selections',
                'stack_item',
            ),
        ),
        actor=actor,
        source_logical_object_id=effect['source_logical_object_id'],
        program_key=effect['program_key'],
        accept=True if effect.get('accept') is None else effect.get('accept'),
        selected_ref=effect.get('selected_ref'),
        source_ref=effect.get('source_ref'),
        replacement_selections=(
            ()
            if effect.get('replacement_selections') is None
            else effect.get('replacement_selections')
        ),
        stack_item=effect.get('stack_item'),
        reason=reason,
    ),
    'reveal_top_split_hand_graveyard': lambda host, effect, *, actor, operation, reason: __import__(
        'quorune.rules.reveal_top_split_hand_graveyard', fromlist=('resolve_reveal_top_split_hand_graveyard',),
    ).resolve_reveal_top_split_hand_graveyard(
        host,
        _strip_runtime_keys(
            effect,
            (
                'selected_hand_ref',
                'source_card',
                'source_ref',
                'stack_item',
                'zone_replacement_selections',
                'life_replacement_selections',
            ),
        ),
        actor=actor,
        selected_hand_ref=effect.get('selected_hand_ref'),
        source_card=effect.get('source_card'),
        source_ref=effect.get('source_ref'),
        reason=reason,
        stack_item=effect.get('stack_item'),
        zone_replacement_selections=effect.get('zone_replacement_selections') or (),
        life_replacement_selections=effect.get('life_replacement_selections') or (),
    ),
    'etb_look_top_keep_one_mill_rest': lambda host, effect, *, actor, operation, reason: __import__(
        'quorune.rules.etb_look_top_keep_one_mill_rest', fromlist=('resolve_etb_look_top_keep_one_mill_rest',),
    ).resolve_etb_look_top_keep_one_mill_rest(
        host,
        _strip_runtime_keys(effect, ('kept_ref', 'stack_item', 'zone_replacement_selections', '_runtime_source')),
        actor=actor,
        kept_ref=effect.get('kept_ref'),
        reason=reason,
        stack_item=effect.get('stack_item'),
        zone_replacement_selections=effect.get('zone_replacement_selections'),
    ),
    'etb_mill_return_type_or_counter': lambda host, effect, *, actor, operation, reason: __import__(
        'quorune.rules.etb_mill_return_type_or_counter', fromlist=('resolve_etb_mill_return_type_or_counter',),
    ).resolve_etb_mill_return_type_or_counter(
        host,
        _strip_runtime_keys(effect, ('source_ref', 'selected_ref', 'stack_item', 'mill_replacement_selections', 'hand_replacement_selections', 'counter_replacement_selections', '_runtime_source')),
        actor=actor,
        source_ref=effect.get('source_ref') or (effect.get('_runtime_source') or {}).get('card_ref'),
        selected_ref=effect.get('selected_ref'),
        reason=reason,
        stack_item=effect.get('stack_item'),
        mill_replacement_selections=effect.get('mill_replacement_selections') or (),
        hand_replacement_selections=effect.get('hand_replacement_selections') or (),
        counter_replacement_selections=effect.get('counter_replacement_selections') or (),
    ),
    'verse_counter_upkeep_may_put': lambda host, effect, *, actor, operation, reason: __import__(
        'quorune.rules.verse_counter_upkeep_enchantment', fromlist=('execute_verse_counter_upkeep',),
    ).execute_verse_counter_upkeep(host, effect, actor=actor, operation=operation, reason=reason),
    'verse_counter_sacrifice_resolve': lambda host, effect, *, actor, operation, reason: __import__(
        'quorune.rules.verse_counter_upkeep_enchantment', fromlist=('execute_verse_counter_sacrifice',),
    ).execute_verse_counter_sacrifice(host, effect, actor=actor, operation=operation, reason=reason),
    'etb_or_attack_distinct_powers_double_strike': lambda host, effect, *, actor, operation, reason: __import__(
        'quorune.rules.etb_or_attack_triggers', fromlist=('apply_etb_or_attack_distinct_powers_double_strike',),
    ).apply_etb_or_attack_distinct_powers_double_strike(
        host,
        _strip_runtime_keys(effect, ('chosen_refs', 'stack_item', '_runtime_source')),
        actor=actor,
        chosen_refs=effect.get('chosen_refs') or (),
        reason=reason,
    ),
    'etb_or_attack_draw_exile_foretell': lambda host, effect, *, actor, operation, reason: __import__(
        'quorune.rules.etb_or_attack_triggers', fromlist=('apply_etb_or_attack_draw_exile_foretell',),
    ).apply_etb_or_attack_draw_exile_foretell(
        host,
        _strip_runtime_keys(effect, ('exile_ref', 'skip_draw', 'stack_item', '_runtime_source')),
        actor=actor,
        exile_ref=effect.get('exile_ref'),
        skip_draw=bool(effect.get('skip_draw')),
        reason=reason,
    ),
    'etb_opponent_sacrifice_unless_pay': lambda host, effect, *, actor, operation, reason: __import__(
        'quorune.rules.etb_opponent_sacrifice_unless_pay', fromlist=('resolve_etb_opponent_sacrifice_unless_pay',),
    ).resolve_etb_opponent_sacrifice_unless_pay(
        host,
        _strip_runtime_keys(effect, ('decisions', 'affected_player', 'source_card', 'source_ref', 'stack_item')),
        actor=actor,
        decisions=effect.get('decisions'),
        affected_player=effect.get('affected_player'),
        source_card=effect.get('source_card'),
        source_ref=effect.get('source_ref'),
        stack_item=effect.get('stack_item'),
        reason=reason,
    ),
    'etb_hand_exile_until_ltb': lambda host, effect, *, actor, operation, reason: __import__(
        'quorune.rules.etb_hand_exile_until_ltb', fromlist=('resolve_etb_hand_exile',),
    ).resolve_etb_hand_exile(
        host,
        _strip_runtime_keys(effect, ('target_player', 'selected_ref', 'source_object_id', 'source_logical_object_id', 'stack_ref', 'replacement_selections')),
        actor=actor,
        target_player=effect['target_player'],
        source_identity=__import__('quorune.continuous_effect_model', fromlist=('ContinuousObjectIdentity',)).ContinuousObjectIdentity(
            effect['source_object_id'], effect['source_logical_object_id'],
        ),
        selected_ref=effect.get('selected_ref'),
        stack_ref=effect.get('stack_ref'),
        reason=reason,
        replacement_selections=effect.get('replacement_selections') or (),
    ),
    'etb_hand_exile_until_ltb_return': lambda host, effect, *, actor, operation, reason: __import__(
        'quorune.rules.etb_hand_exile_until_ltb', fromlist=('resolve_ltb_linked_hand_return',),
    ).resolve_ltb_linked_hand_return(
        host,
        _strip_runtime_keys(effect, ('source_object_id', 'source_logical_object_id', 'replacement_selections', '_runtime_source')),
        actor=actor,
        source_identity=__import__('quorune.continuous_effect_model', fromlist=('ContinuousObjectIdentity',)).ContinuousObjectIdentity(
            effect.get('source_object_id') or (effect.get('_runtime_source') or {})['object_id'],
            effect.get('source_logical_object_id') or (effect.get('_runtime_source') or {})['logical_object_id'],
        ),
        reason=reason,
        replacement_selections=effect.get('replacement_selections') or (),
    ),
    'adjust_each_counter_kind_on_target': lambda host, effect, *, actor, operation, reason: __import__(
        'quorune.rules.etb_each_kind_counter_adjust', fromlist=('resolve_etb_each_kind_counter_adjust',),
    ).resolve_etb_each_kind_counter_adjust(
        host,
        actor=actor,
        target=effect['target'],
        source_ref=effect.get('source'),
        reason=reason,
        choices=effect.get('counter_kind_choices'),
        replacement_selections=effect.get('_replacement_selections') or effect.get('replacement_selections') or (),
    ),
    'etb_sacrifice_unless_random_discard': lambda host, effect, *, actor, operation, reason: __import__(
        'quorune.rules.etb_sacrifice_unless_random_discard', fromlist=('resolve_etb_sacrifice_unless_random_discard',),
    ).resolve_etb_sacrifice_unless_random_discard(
        host,
        _strip_runtime_keys(
            effect,
            (
                'choose_discard', 'source_card', 'source_object_id', 'source_logical_object_id',
                'randomization_key', 'replacement_selections', '_replacement_selections', 'stack_item', 'reason', '_runtime_source',
            ),
        ),
        actor=actor,
        choose_discard=effect['choose_discard'],
        source_card=effect.get('source_card'),
        source_object_id=effect.get('source_object_id'),
        source_logical_object_id=effect.get('source_logical_object_id'),
        randomization_key=effect.get('randomization_key'),
        reason=reason,
        replacement_selections=effect.get('_replacement_selections') or effect.get('replacement_selections') or (),
        stack_item=effect.get('stack_item'),
    ),
    'reveal_hand_draw_per_match': lambda host, effect, *, actor, operation, reason: __import__(
        'quorune.rules.reveal_hand_draw_per_match', fromlist=('resolve_reveal_hand_draw_per_match',),
    ).resolve_reveal_hand_draw_per_match(
        host,
        _strip_runtime_keys(effect, ('target_player', 'source_card', 'source_ref', 'stack_item', 'reason', '_runtime_source')),
        actor=actor,
        target_player=effect.get('target_player'),
        source_card=effect.get('source_card'),
        source_ref=effect.get('source_ref'),
        reason=reason,
        stack_item=effect.get('stack_item'),
    ),
    'remove_ability_fragment': lambda host, effect, *, actor, operation, reason: __import__(
        'quorune.rules.prevent_all_damage_loses_ability', fromlist=('apply_remove_self_prevention_until_end_of_turn',),
    ).apply_remove_self_prevention_until_end_of_turn(
        host,
        _strip_runtime_keys(effect, ('reason', '_runtime_source')),
        actor=actor,
        operation=operation,
        reason=reason,
    ),
    'mana_activation_limit_eot_sacrifice': lambda host, effect, *, actor, operation, reason: __import__(
        'quorune.rules.mana_activation_limit_eot_sacrifice', fromlist=('resolve_mana_activation_limit_eot_sacrifice',),
    ).resolve_mana_activation_limit_eot_sacrifice(
        host,
        source_object_id=effect.get('source_object_id') or (effect.get('_runtime_source') or {})['object_id'],
        source_logical_object_id=effect.get('source_logical_object_id') or (effect.get('_runtime_source') or {})['logical_object_id'],
        reason=reason,
    ),
    'each_player_draw_up_to_or_gain_life': lambda host, effect, *, actor, operation, reason: __import__(
        'quorune.rules.each_player_draw_up_to_or_gain_life', fromlist=('resolve_each_player_draw_up_to_or_gain_life',),
    ).resolve_each_player_draw_up_to_or_gain_life(
        host,
        _strip_runtime_keys(effect, ('draw_counts_by_player', 'source_card', 'source_ref', 'stack_item', 'life_replacement_selections', 'reason', '_runtime_source')),
        actor=actor,
        draw_counts_by_player=effect.get('draw_counts_by_player'),
        source_card=effect.get('source_card'),
        source_ref=effect.get('source_ref'),
        reason=reason,
        stack_item=effect.get('stack_item'),
        life_replacement_selections=effect.get('life_replacement_selections'),
    ),
    'tap_any_number_creatures_gain_life': lambda host, effect, *, actor, operation, reason: __import__(
        'quorune.rules.tap_any_number_creatures_gain_life', fromlist=('resolve_tap_any_number_creatures_gain_life',),
    ).resolve_tap_any_number_creatures_gain_life(
        host,
        _strip_runtime_keys(effect, ('selected_refs', 'source_card', 'source_ref', 'stack_item', 'life_replacement_selections', 'reason', '_runtime_source')),
        actor=actor,
        selected_refs=effect.get('selected_refs'),
        source_card=effect.get('source_card'),
        source_ref=effect.get('source_ref'),
        reason=reason,
        stack_item=effect.get('stack_item'),
        life_replacement_selections=effect.get('life_replacement_selections') or (),
    ),
    'modify_pt_per_blocker_beyond_first_eot': lambda host, effect, *, actor, operation, reason: __import__(
        'quorune.rules.blocked_shrink_beyond_first', fromlist=('BlockedShrinkSpec', 'resolve_blocked_shrink_beyond_first'),
    ).resolve_blocked_shrink_beyond_first(
        host,
        controller=actor,
        source=effect.get('source') or __import__('quorune.continuous_effect_state', fromlist=('ResolutionEffectSource',)).ResolutionEffectSource(
            stack_ref=effect['_runtime_source']['stack_ref'],
            object_id=effect['_runtime_source'].get('object_id'),
            logical_object_id=effect['_runtime_source'].get('logical_object_id'),
            card_ref=effect['_runtime_source'].get('card_ref'),
        ),
        spec=__import__('quorune.rules.blocked_shrink_beyond_first', fromlist=('BlockedShrinkSpec',)).BlockedShrinkSpec.from_dict(
            effect['blocked_shrink_beyond_first']
        ),
        reason=reason,
    ),
    'etb_any_player_sac_land_top_library': lambda host, effect, *, actor, operation, reason: __import__(
        'quorune.rules.etb_any_player_sac_land_top_library', fromlist=('resolve_etb_any_player_sac_land_top_library',),
    ).resolve_etb_any_player_sac_land_top_library(
        host,
        _strip_runtime_keys(effect, ('decisions', 'source_card', 'source_object_id', 'source_logical_object_id', 'source_replacement_selections', 'stack_item', '_runtime_source')),
        actor=actor,
        decisions=effect.get('decisions'),
        source_card=effect.get('source_card'),
        source_object_id=effect.get('source_object_id') or (effect.get('_runtime_source') or {}).get('object_id'),
        source_logical_object_id=effect.get('source_logical_object_id') or (effect.get('_runtime_source') or {}).get('logical_object_id'),
        source_replacement_selections=effect.get('source_replacement_selections') or (),
        reason=reason,
        stack_item=effect.get('stack_item'),
    ),
    'etb_each_may_discard_search_basic': lambda host, effect, *, actor, operation, reason: __import__(
        'quorune.rules.etb_each_may_discard_search_basic', fromlist=('resolve_etb_each_may_discard_search_basic',),
    ).resolve_etb_each_may_discard_search_basic(
        host,
        effect,
        actor=actor,
        reason=reason,
        replacement_selections=effect.get('_replacement_selections') or effect.get('replacement_selections') or (),
    ),
    'etb_if_madness_paid_return_gy': lambda host, effect, *, actor, operation, reason: __import__(
        'quorune.rules.etb_if_madness_paid_return_gy', fromlist=('resolve_etb_if_madness_paid_return_gy',),
    ).resolve_etb_if_madness_paid_return_gy(
        host,
        effect,
        actor=actor,
        reason=reason,
        replacement_selections=effect.get('_replacement_selections') or effect.get('replacement_selections') or (),
    ),
    'upkeep_destroy_least_power_self_sac': lambda host, effect, *, actor, operation, reason: __import__(
        'quorune.rules.upkeep_destroy_least_power_self_sac', fromlist=('resolve_upkeep_destroy_least_power',),
    ).resolve_upkeep_destroy_least_power(
        host,
        controller=actor,
        chosen_ref=effect.get('chosen_ref'),
        reason=reason,
        replacement_selections=effect.get('replacement_selections') or (),
    ),
    'upkeep_counter_set_pt_keyword': lambda host, effect, *, actor, operation, reason: __import__(
        'quorune.rules.upkeep_counter_and_mill_copy',
        fromlist=('UpkeepCounterSetPtKeywordSpec', 'resolve_upkeep_counter_set_pt_keyword'),
    ).resolve_upkeep_counter_set_pt_keyword(
        host,
        source_id=effect.get('source_id') or (effect.get('_runtime_source') or {}).get('object_id') or '',
        target_ref=effect.get('target_ref') or effect.get('target') or '',
        actor=actor,
        accept=bool(effect.get('accept', True)),
        reason=reason,
        spec=(
            __import__('quorune.rules.upkeep_counter_and_mill_copy', fromlist=('UpkeepCounterSetPtKeywordSpec',)).UpkeepCounterSetPtKeywordSpec.from_dict(effect['upkeep_counter_set_pt_keyword_spec'])
            if 'upkeep_counter_set_pt_keyword_spec' in effect
            else __import__('quorune.rules.upkeep_counter_and_mill_copy', fromlist=('UpkeepCounterSetPtKeywordSpec',)).UpkeepCounterSetPtKeywordSpec()
        ),
        counter_selections=effect.get('counter_selections') or (),
    ),
    'upkeep_each_mill_exile_copy': lambda host, effect, *, actor, operation, reason: __import__(
        'quorune.rules.upkeep_counter_and_mill_copy',
        fromlist=('UpkeepEachMillExileCopySpec', 'resolve_upkeep_each_mill_exile_copy'),
    ).resolve_upkeep_each_mill_exile_copy(
        host,
        source_id=effect.get('source_id') or (effect.get('_runtime_source') or {}).get('object_id') or '',
        source_logical_object_id=effect.get('source_logical_object_id') or (effect.get('_runtime_source') or {}).get('logical_object_id') or '',
        actor=actor,
        semantic_key=effect.get('semantic_key') or (effect.get('_runtime_source') or {}).get('semantic_key') or operation,
        chosen_ref=effect.get('chosen_ref'),
        reason=reason,
        spec=(
            __import__('quorune.rules.upkeep_counter_and_mill_copy', fromlist=('UpkeepEachMillExileCopySpec',)).UpkeepEachMillExileCopySpec.from_dict(effect['upkeep_each_mill_exile_copy_spec'])
            if 'upkeep_each_mill_exile_copy_spec' in effect
            else __import__('quorune.rules.upkeep_counter_and_mill_copy', fromlist=('UpkeepEachMillExileCopySpec',)).UpkeepEachMillExileCopySpec()
        ),
        replacement_selections=effect.get('replacement_selections') or (),
        graveyard_orders=effect.get('graveyard_orders'),
        stage=effect.get('_stage'),
        eligible_cards=effect.get('_eligible_cards'),
    ),
    'exile_self_and_nonflying_attacker': lambda host, effect, *, actor, operation, reason: __import__(
        'quorune.rules.exile_self_and_nonflying_attacker', fromlist=('resolve_exile_self_and_nonflying_attacker',),
    ).resolve_exile_self_and_nonflying_attacker(
        host,
        {
            **_strip_runtime_keys(effect, ('target_ref', 'target', 'source_object_id', 'source_ref', 'source_zcc', 'replacement_selections', '_runtime_source')),
            'exile_self_and_nonflying_attacker': {'source': '$source.zone_object', 'target': '$target.0'},
        },
        actor=actor,
        target_ref=effect.get('target_ref') or effect.get('target') or (effect.get('exile_self_and_nonflying_attacker') or {}).get('target'),
        source_object_id=effect.get('source_object_id') or (effect.get('_runtime_source') or {}).get('object_id'),
        source_ref=effect.get('source_ref') or (effect.get('_runtime_source') or {}).get('card_ref') or (effect.get('exile_self_and_nonflying_attacker') or {}).get('source'),
        source_zcc=effect.get('source_zcc'),
        reason=reason,
        replacement_selections=effect.get('replacement_selections') or (),
    ),
    'put_self_counter_if_damaged_opponent_this_turn': lambda host, effect, *, actor, operation, reason: __import__(
        'quorune.rules.end_step_damaged_opponent_counter', fromlist=('EndStepDamagedOpponentCounterSpec', 'resolve_end_step_damaged_opponent_counter'),
    ).resolve_end_step_damaged_opponent_counter(
        host,
        source=host.state.cards.get(effect.get('source_object_id') or (effect.get('_runtime_source') or {}).get('object_id')),
        controller=actor,
        spec=__import__('quorune.rules.end_step_damaged_opponent_counter', fromlist=('EndStepDamagedOpponentCounterSpec',)).EndStepDamagedOpponentCounterSpec.from_mapping(
            effect['end_step_damaged_opponent_counter']
        ),
        reason=reason,
    ),
    'each_opponent_damaged_this_game_by_name_loses_life_gained_this_turn': lambda host, effect, *, actor, operation, reason: __import__(
        'quorune.rules.end_step_combat_name_life_loss', fromlist=('EndStepCombatNameLifeLossSpec', 'resolve_end_step_combat_name_life_loss'),
    ).resolve_end_step_combat_name_life_loss(
        host,
        controller=actor,
        spec=__import__('quorune.rules.end_step_combat_name_life_loss', fromlist=('EndStepCombatNameLifeLossSpec',)).EndStepCombatNameLifeLossSpec.from_mapping(
            effect['end_step_combat_name_life_loss']
        ),
        reason=reason,
    ),
    'search_opp_lib_onto_bf': lambda host, effect, *, actor, operation, reason: __import__(
        'quorune.rules.search_opp_lib_onto_bf', fromlist=('apply_search_opp_lib_onto_bf_host',),
    ).apply_search_opp_lib_onto_bf_host(
        host,
        effect,
        actor=actor,
        target_opponent=effect.get('target_opponent'),
        selected_ref=effect.get('selected_ref'),
        reason=reason,
        replacement_selections=effect.get('replacement_selections') or (),
    ),
    'search_lib_any_number_exile': lambda host, effect, *, actor, operation, reason: __import__(
        'quorune.rules.search_lib_any_number_exile', fromlist=('resolve_search_lib_any_number_exile',),
    ).resolve_search_lib_any_number_exile(
        host,
        _strip_runtime_keys(effect, ('selected_refs', 'source_ref', '_runtime_source')),
        actor=actor,
        selected_refs=effect.get('selected_refs'),
        source_ref=effect.get('source_ref') or (effect.get('_runtime_source') or {}).get('card_ref'),
        reason=reason,
    ),
    'exile_dead_creature_and_investigate': lambda host, effect, *, actor, operation, reason: __import__(
        'quorune.rules.alone_combat_death_exile', fromlist=('resolve_alone_combat_death_exile',),
    ).resolve_alone_combat_death_exile(
        host,
        _strip_runtime_keys(effect, ('context', 'replacement_selections')),
        actor=actor,
        context=effect.get('context'),
        reason=reason,
        replacement_selections=effect.get('replacement_selections') or (),
    ),
    'move_planeswalker_entry_loyalty_counter': lambda host, effect, *, actor, operation, reason: __import__(
        'quorune.rules.planeswalker_entry_loyalty_counter', fromlist=('apply_planeswalker_entry_loyalty_move',),
    ).apply_planeswalker_entry_loyalty_move(
        host,
        actor=actor,
        source_ref=effect['source_ref'],
        source_identity=effect['source_identity'],
        recipient_ref=effect['recipient_ref'],
        recipient_identity=effect['recipient_identity'],
        choice=effect['choice'],
        stack_ref=effect.get('stack_ref'),
        replacement_selections=effect.get('replacement_selections') or (),
    ),
    'corrupted_opponent_reanimate': lambda host, effect, *, actor, operation, reason: (
        _dispatch_corrupted_opponent_reanimate(host, effect, actor=actor, reason=reason)
    ),
    'graveyard_upkeep_die_roll_return': lambda host, effect, *, actor, operation, reason: (
        _dispatch_graveyard_upkeep_die_roll_return(host, effect, actor=actor, reason=reason)
    ),
    'schedule_self_death_next_upkeep_return': lambda host, effect, *, actor, operation, reason: __import__(
        'quorune.rules.soulbond_death_return', fromlist=('execute_schedule_self_death_next_upkeep_return',),
    ).execute_schedule_self_death_next_upkeep_return(
        host,
        effect,
        actor=actor,
        operation=operation,
        reason=reason,
    ),
    'resolve_self_death_next_upkeep_return': lambda host, effect, *, actor, operation, reason: __import__(
        'quorune.rules.soulbond_death_return', fromlist=('execute_delayed_self_death_next_upkeep_return',),
    ).execute_delayed_self_death_next_upkeep_return(
        host,
        effect,
        actor=actor,
        operation=operation,
        reason=reason,
    ),
    'etb_each_opponent_declaration_token': lambda host, effect, *, actor, operation, reason: __import__(
        'quorune.rules.etb_each_opponent_effect', fromlist=('resolve_etb_opponent_declaration_token',),
    ).resolve_etb_opponent_declaration_token(
        host,
        _strip_runtime_keys(
            effect,
            ('stack_ref', 'stack_item', 'replacement_selections', '_replacement_selections', 'reason', '_runtime_source'),
        ),
        actor=actor,
        stack_ref=(
            effect.get('stack_ref')
            or getattr(effect.get('stack_item'), 'ref', None)
            or (effect.get('_runtime_source') or {}).get('stack_ref')
        ),
        reason=reason,
        replacement_selections=effect.get('_replacement_selections') or effect.get('replacement_selections') or (),
    ),
    'etb_each_opponent_party_drain': lambda host, effect, *, actor, operation, reason: __import__(
        'quorune.rules.etb_each_opponent_effect', fromlist=('resolve_etb_party_drain',),
    ).resolve_etb_party_drain(
        host,
        _strip_runtime_keys(effect, ('stack_item', 'reason', '_runtime_source')),
        actor=actor,
        stack_item=effect.get('stack_item'),
        reason=reason,
    ),
    'etb_damage_and_tap_matching_permanents': lambda host, effect, *, actor, operation, reason: __import__(
        'quorune.rules.etb_damage_and_tap_matching', fromlist=('execute_etb_damage_and_tap_matching_effect',),
    ).execute_etb_damage_and_tap_matching_effect(
        host,
        effect,
        actor=actor,
        operation=operation,
        reason=reason,
    ),
    'schedule_next_loyalty_ability_copy': lambda host, effect, *, actor, operation, reason: __import__(
        'quorune.rules.next_loyalty_ability_copy', fromlist=('schedule_next_loyalty_ability_copy',),
    ).schedule_next_loyalty_ability_copy(host, effect, actor=actor, operation=operation, reason=reason),
    'resolve_next_loyalty_ability_copy': lambda host, effect, *, actor, operation, reason: __import__(
        'quorune.rules.next_loyalty_ability_copy', fromlist=('resolve_next_loyalty_ability_copy',),
    ).resolve_next_loyalty_ability_copy(host, effect, actor=actor, operation=operation, reason=reason),
    'return_linked_exile_to_owner_hand': lambda host, effect, *, actor, operation, reason: __import__(
        'quorune.rules.attack_return_linked_exile', fromlist=('resolve_return_linked_exile_to_owner_hand',),
    ).resolve_return_linked_exile_to_owner_hand(host, effect, actor=actor, operation=operation, reason=reason),
    'put_counters_on_convoke_payers': lambda host, effect, *, actor, operation, reason: __import__(
        'quorune.rules.etb_counter_on_convoke_payers', fromlist=('execute_etb_counter_on_convoke_payers_effect',),
    ).execute_etb_counter_on_convoke_payers_effect(host, effect, actor=actor, operation=operation, reason=reason),
    'dies_create_tokens_optional_aura_attach': lambda host, effect, *, actor, operation, reason: __import__(
        'quorune.rules.dies_create_token_triggers', fromlist=('execute_dies_multi_token_aura_attach',),
    ).execute_dies_multi_token_aura_attach(host, effect, actor=actor, operation=operation, reason=reason),
    'dies_create_token_with_upkeep_return_named': lambda host, effect, *, actor, operation, reason: __import__(
        'quorune.rules.dies_create_token_triggers', fromlist=('execute_dies_token_upkeep_return_named',),
    ).execute_dies_token_upkeep_return_named(host, effect, actor=actor, operation=operation, reason=reason),
    'upkeep_sacrifice_self_return_named_haste': lambda host, effect, *, actor, operation, reason: __import__(
        'quorune.rules.dies_create_token_triggers', fromlist=('execute_upkeep_sacrifice_return_named_haste',),
    ).execute_upkeep_sacrifice_return_named_haste(host, effect, actor=actor, operation=operation, reason=reason),
    'variable_kicker_etb_counters': lambda host, effect, *, actor, operation, reason: __import__(
        'quorune.rules.variable_kicker_effects', fromlist=('resolve_variable_kicker_etb_counters',),
    ).resolve_variable_kicker_etb_counters(
        host, effect, actor=actor, reason=reason,
        replacement_selections=effect.get('_replacement_selections') or effect.get('replacement_selections') or (),
    ),
    'variable_kicker_etb_tokens': lambda host, effect, *, actor, operation, reason: __import__(
        'quorune.rules.variable_kicker_effects', fromlist=('resolve_variable_kicker_etb_tokens',),
    ).resolve_variable_kicker_etb_tokens(
        host, effect, actor=actor, reason=reason,
        replacement_selections=effect.get('_replacement_selections') or effect.get('replacement_selections') or (),
    ),
    'variable_kicker_entry_counters': lambda host, effect, *, actor, operation, reason: (_ for _ in ()).throw(
        __import__('quorune.errors', fromlist=('GameRuleError',)).GameRuleError(
            'variable_kicker_entry_counters applies as a self-replacement during zone entry'
        )
    ),
    'put_counters_on_grouped_targets': lambda host, effect, *, actor, operation, reason: __import__(
        'quorune.rules.etb_grouped_target_counters', fromlist=('execute_etb_grouped_target_counters_effect',),
    ).execute_etb_grouped_target_counters_effect(host, effect, actor=actor, operation=operation, reason=reason),
    'adjust_time_counter_choice': lambda host, effect, *, actor, operation, reason: __import__(
        'quorune.rules.adjust_time_counter_choice', fromlist=('resolve_adjust_time_counter_choice',),
    ).resolve_adjust_time_counter_choice(
        host,
        actor=actor,
        target=effect['target'],
        source_ref=effect.get('source'),
        target_scope=effect['target_scope'],
        counter_kind=effect.get('counter_kind'),
        optional=effect['optional'],
        counter_kind_choice=effect.get('counter_kind_choice'),
        counter_action=effect.get('counter_action'),
        reason=reason,
        replacement_selections=effect.get('_replacement_selections') or effect.get('replacement_selections') or (),
    ),
    'etb_divided_damage_per_controller_power': lambda host, effect, *, actor, operation, reason: __import__(
        'quorune.rules.etb_divided_damage_per_controller_power',
        fromlist=('execute_etb_divided_damage_per_controller_power_effect',),
    ).execute_etb_divided_damage_per_controller_power_effect(host, effect, actor=actor, operation=operation, reason=reason),
    'counter_opponent_spells': lambda host, effect, *, actor, operation, reason: __import__(
        'quorune.stack_counter',
        fromlist=('apply_counter_opponent_spells',),
    ).apply_counter_opponent_spells(host, effect, actor=actor, operation=operation, reason=reason),
    'adjust_time_counters': lambda host, effect, *, actor, operation, reason: __import__(
        'quorune.rules.adjust_time_counters', fromlist=('resolve_adjust_time_counters',),
    ).resolve_adjust_time_counters(
        host,
        actor=actor,
        direction=effect['direction'],
        scope=effect['scope'],
        amount=effect['amount'],
        card=effect.get('card'),
        source_ref=effect.get('source'),
        reason=reason,
        replacement_selections=effect.get('_replacement_selections') or effect.get('replacement_selections') or (),
    ),
    'equipped_combat_damage_connive_x': lambda host, effect, *, actor, operation, reason: None,
    'choose_per_power_destroy_rest': lambda host, effect, *, actor, operation, reason: None,
    'cast_hand_spell_for_suspend_cost': lambda host, effect, *, actor, operation, reason: None,
    'reanimate_each_player_decayed_zombie': lambda host, effect, *, actor, operation, reason: None,
    'will_of_the_council_reanimate_or_destroy': lambda host, effect, *, actor, operation, reason: None,
    'will_of_the_council_graveyard_vote_return': lambda host, effect, *, actor, operation, reason: None,
    'dynamic_scavenge_place_counters': lambda host, effect, *, actor, operation, reason: None,
    'cast_coin_bounce_or_copy': lambda host, effect, *, actor, operation, reason: __import__(
        'quorune.rules.cast_coin_bounce_or_copy',
        fromlist=('execute_cast_coin_bounce_or_copy_effect',),
    ).execute_cast_coin_bounce_or_copy_effect(host, effect, actor=actor, operation=operation, reason=reason),
    'grant_spell_rebound': lambda host, effect, *, actor, operation, reason: __import__(
        'quorune.rules.cast_from_hand_attacked_rebound',
        fromlist=('execute_grant_spell_rebound_effect',),
    ).execute_grant_spell_rebound_effect(host, effect, actor=actor, operation=operation, reason=reason),
    'scheduled_upkeep_counter_toggle_reflexive_damage': lambda host, effect, *, actor, operation, reason: __import__(
        'quorune.rules.scheduled_upkeep_counter_toggle_reflexive',
        fromlist=('resolve_upkeep_counter_toggle',),
    ).resolve_upkeep_counter_toggle(
        host, effect,
        controller=effect.get('_controller', actor),
        parent_stack_ref=effect.get('_stack_ref', ''),
    ),
    'scheduled_upkeep_counter_toggle_reflexive_damage_trigger': lambda host, effect, *, actor, operation, reason: __import__(
        'quorune.rules.scheduled_upkeep_counter_toggle_reflexive',
        fromlist=('resolve_reflexive_damage_trigger',),
    ).resolve_reflexive_damage_trigger(host, effect, controller=actor),
    'scheduled_end_step_other_life_loss_may_draw': lambda host, effect, *, actor, operation, reason: __import__(
        'quorune.rules.scheduled_end_step_life_loss_draw',
        fromlist=('resolve_end_step_life_loss_draw',),
    ).resolve_end_step_life_loss_draw(
        host, effect,
        controller=effect.get('_controller', actor),
    ),
    'external_suspend_grant': lambda host, effect, *, actor, operation, reason: __import__(
        'quorune.rules.external_suspend_grant',
        fromlist=('execute_external_suspend_grant_effect',),
    ).execute_external_suspend_grant_effect(host, effect, actor=actor, operation=operation, reason=reason),
    'optional_become_red_dragon_4_4_eot': lambda host, effect, *, actor, operation, reason: __import__(
        'quorune.rules.flying_attack_dragon_transform',
        fromlist=('apply_flying_attack_dragon_transform_on_host',),
    ).apply_flying_attack_dragon_transform_on_host(host, effect, actor=actor, reason=reason),
    'schedule_countered_death_return_under_controller': lambda host, effect, *, actor, operation, reason: __import__(
        'quorune.rules.countered_creature_dies_delayed_return',
        fromlist=('schedule_countered_death_return_on_host',),
    ).schedule_countered_death_return_on_host(host, effect, actor=actor, reason=reason),
    'resolve_countered_death_return_next_end_step': lambda host, effect, *, actor, operation, reason: __import__(
        'quorune.rules.countered_creature_dies_delayed_return',
        fromlist=('apply_countered_death_return_on_host',),
    ).apply_countered_death_return_on_host(host, effect, actor=actor, reason=reason),
    'monarch_combat_hand_tax': lambda host, effect, *, actor, operation, reason: __import__(
        'quorune.rules.monarch_combat_hand_tax',
        fromlist=('apply_monarch_combat_hand_tax_on_host',),
    ).apply_monarch_combat_hand_tax_on_host(host, effect, actor=actor, reason=reason),
    'opponent_turn_spell_suspend': lambda host, effect, *, actor, operation, reason: __import__(
        'quorune.rules.opponent_turn_spell_suspend',
        fromlist=('mark_resolving_spell_from_effect',),
    ).mark_resolving_spell_from_effect(host, effect, actor=actor),
    'grant_damaged_player_graveyard_creature_cast': lambda host, effect, *, actor, operation, reason: __import__(
        'quorune.rules.equipped_combat_damage_effects',
        fromlist=('grant_damaged_player_graveyard_creature_cast',),
    ).grant_damaged_player_graveyard_creature_cast(
        host, effect, actor=actor,
        damaged_player=effect['target_player'],
        source_ref=effect.get('source', ''),
    ),
    'return_nonland_or_suspended': lambda host, effect, *, actor, operation, reason: __import__(
        'quorune.rules.return_nonland_or_suspended',
        fromlist=('resolve_return_nonland_or_suspended',),
    ).resolve_return_nonland_or_suspended(
        host,
        actor=actor,
        target=effect.get('target'),
        source_ref=effect.get('source'),
        reason=reason,
        replacement_selections=effect.get('_replacement_selections') or effect.get('replacement_selections') or (),
    ),
    'combat_damage_remove_time_counters': lambda host, effect, *, actor, operation, reason: __import__(
        'quorune.rules.combat_damage_remove_time_counters',
        fromlist=('resolve_combat_damage_remove_time_counters',),
    ).resolve_combat_damage_remove_time_counters(
        host,
        actor=actor,
        source_ref=effect.get('source'),
        amount=effect['amount'],
        chosen_suspended_card=effect.get('chosen_suspended_card'),
        reason=reason,
    ),
    'reveal_until_match_to_hand_rest_bottom_random': lambda host, effect, *, actor, operation, reason: __import__(
        'quorune.rules.partner_reference_triggers',
        fromlist=('execute_saga_reveal_partner_effect',),
    ).execute_saga_reveal_partner_effect(host, effect, actor=actor, operation=operation, reason=reason),
}
