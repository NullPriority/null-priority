from __future__ import annotations

"""Route the existing completed decisions to their authoritative owners."""

from .errors import GameRuleError
from .aura import complete_aura_entry_choice
from .replacement_decisions import complete_replacement_order_choice
from .trigger_processing import complete_trigger_order_decision
from .trigger_targeting import record_linked_loop_decision


def dispatch_completed_decision(host,decision):
    record_linked_loop_decision(host.state, decision)
    kind=decision.kind
    if kind=='mulligan.declare':host._complete_mulligan_declaration(decision)
    elif kind=='mulligan.bottom':host._complete_mulligan_bottom(decision)
    elif kind=='opening.hand':
        from .opening_hand import complete_opening_hand_action
        complete_opening_hand_action(host,decision)
    elif kind=='priority':host._complete_priority(decision)
    elif kind=='draw.team_order':host.turn_steps.complete_team_draw_order(decision)
    elif kind=='cast.assist':
        from .rules.casting.assist_payment import complete_assist_choice
        complete_assist_choice(host,decision)
    elif kind=='combat.attackers':host._complete_attackers(decision)
    elif kind=='untap.optional_source':
        from .optional_untap import complete_optional_untap_choice
        complete_optional_untap_choice(host,decision)
    elif kind=='combat.blockers':host._complete_blockers(decision)
    elif kind=='combat.block_entry':
        from .block_transition_engine_adapter import complete_blocking_entry
        complete_blocking_entry(host, decision)
    elif kind=='combat.block_payment':
        from .rules.opponent_block_control import complete_block_payment
        complete_block_payment(host,decision)
    elif kind=='combat.choose_lone_blocker':
        from .rules.opponent_choose_lone_blocker import complete_opponent_choose_lone_blocker
        complete_opponent_choose_lone_blocker(host,decision)
    elif kind=='combat.damage':host._complete_combat_damage(decision)
    elif kind=='cleanup.discard':host._complete_cleanup_discard(decision)
    elif kind=='state.legend':host._complete_legend_choice(decision)
    elif kind=='state.sector':
        from .rules.sectors import complete_sector
        complete_sector(host, decision)
    elif kind=='state.commander_zone':host._complete_commander_zone_choice(decision)
    elif kind=='state.battle_protector':host._complete_battle_protector_choice(decision)
    elif kind=='battle.enter_protector':host._complete_battle_entry_protector_choice(decision)
    elif kind=='battle.siege_defeated':host._complete_siege_defeated_choice(decision)
    elif kind=='selection.exile_cast':host._complete_one_shot_exile_cast_choice(decision)
    elif kind=='selection.cascade_action':
        from .cascade import complete_cascade_action
        complete_cascade_action(host,decision)
    elif kind=='selection.splice_cast':
        from .selection.splice_cast import complete_splice_cast
        complete_splice_cast(host,decision)
    elif kind=='choice.apnap':host._complete_apnap_choice(decision)
    elif kind=='replacement.order':complete_replacement_order_choice(host,decision,error_type=GameRuleError)
    elif kind=='aura.entry':complete_aura_entry_choice(host,decision,error_type=GameRuleError)
    elif kind=='trigger.order':complete_trigger_order_decision(host,decision)
    elif kind in {'permanent.timestamp_order', 'permanent.transform_opponent'}:
        from .transform_timestamp_order import complete_transform_timestamp_order
        complete_transform_timestamp_order(host,decision)
    elif kind=='permanent.composition_order':
        from .composition_state_based_order import complete_state_based_composition_order
        from .semantic_choices.apnap_composition import APNAP_PHYSICAL_ORDER_FIELD, complete_apnap_composition_order
        from .selection.repeated_payment_physical_order import FIELD, complete_payment_physical_order
        from .rules.sacrifice_battlefield_return import PAID_ORDER_FIELD, complete_paid_order
        if PAID_ORDER_FIELD in decision.continuation:
            complete_paid_order(host, decision)
        elif FIELD in decision.continuation:
            complete_payment_physical_order(host, decision)
        elif APNAP_PHYSICAL_ORDER_FIELD in decision.continuation:
            complete_apnap_composition_order(host, decision)
        else:
            complete_state_based_composition_order(host, decision)
    elif kind=='arbiter.resolve':host._complete_arbiter_resolution(decision)
    elif kind=='search.fetch':host._complete_fetch_choice(decision)
    elif kind=='search.exile_replacement':
        from .selection.controlled_search import complete_controlled_search_election
        complete_controlled_search_election(host, decision)
    elif kind=='semantic.target':host._complete_semantic_target(decision)
    elif kind=='semantic.choice':host._complete_semantic_choice(decision)
    elif kind=='semantic.search':host._complete_semantic_search(decision)
    elif kind=='semantic.storm':host._complete_storm_choice(decision)
    elif kind in {'draw.replacement','draw.reveal','draw.miracle_reveal','draw.discard',
                  'draw.library_kind','draw.library_bottom'}:host._complete_draw_replacement(decision)
    else:raise GameRuleError(f'Unsupported completed decision {kind}')
