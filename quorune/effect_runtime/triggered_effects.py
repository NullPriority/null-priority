"""Resolve choices and targets carried by the registered domain effect family.

Keep schema fields separate from the resolution inputs that the stack added.
The typed operation owners validate these arguments and commit all changes.
"""
from __future__ import annotations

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
}
