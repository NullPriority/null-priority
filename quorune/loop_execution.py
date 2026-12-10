"""Dispatch the complete approved prefix through the existing rule owners."""


def execute_loop_prefix(owner, session, proposal, holds, *, prepared=None, compact_only=False):
    from .loop_shortcut import (
        _BlinkCycle,
        _BounceCycle,
        _CombatCycle,
        _CounterTokenCycle,
        _DeferredDamageCycle,
        _DrawCycle,
        _ExtraTurnCopyCycle,
        _KnownTopTurnCycle,
        _LifeCycle,
        _LinkedSpellCycle,
        _MIN_COMPILED_REPEATS,
        _ManaCycle,
        _MillCycle,
        _Pattern,
        _RecastCycle,
        _RechargeCycle,
        _SacrificeTokenCycle,
        _TokenCycle,
        _TokenSpellCopyCycle,
    )

    if compact_only and not isinstance(proposal.pattern, (_DeferredDamageCycle, _BlinkCycle, _CounterTokenCycle, _LifeCycle)):
        return

    if isinstance(proposal.pattern, _LinkedSpellCycle) and proposal.responses and min(proposal.responses.values()) >= 3:
        from .loop_linked_spell_record import execute_with_compact_linked_spell_record

        if execute_with_compact_linked_spell_record(session, proposal, holds):
            owner._complete_prefix(session, proposal, proposal.completed_repeats)
            return
    if isinstance(proposal.pattern, _SacrificeTokenCycle) and proposal.responses and min(proposal.responses.values()) >= 3:
        from .loop_sacrifice_token_record import execute_with_compact_sacrifice_record

        if execute_with_compact_sacrifice_record(session, proposal, holds):
            owner._complete_prefix(session, proposal, proposal.completed_repeats)
            return
    if isinstance(proposal.pattern, _DeferredDamageCycle) and proposal.responses and min(proposal.responses.values()) >= 3:
        from .loop_deferred_damage_record import execute_deferred_damage_record

        if execute_deferred_damage_record(session, proposal, holds):
            owner._complete_prefix(session, proposal, proposal.completed_repeats)
            return
    if isinstance(proposal.pattern, _RechargeCycle) and proposal.responses and min(proposal.responses.values()) >= 3:
        from .loop_recharge_record import execute_with_compact_recharge_record

        if execute_with_compact_recharge_record(session, proposal, holds):
            owner._complete_prefix(session, proposal, proposal.completed_repeats)
            return
    if isinstance(proposal.pattern, (_DrawCycle, _MillCycle, _KnownTopTurnCycle)) and proposal.library_interventions:
        owner._execute_deferred_library_holds(session, proposal, holds)
        return
    if isinstance(proposal.pattern, _KnownTopTurnCycle) and proposal.responses and min(proposal.responses.values()) >= 3:
        from .loop_known_top_turn_record import execute_with_compact_known_top_turn

        if execute_with_compact_known_top_turn(session, proposal, holds):
            owner._complete_prefix(session, proposal, proposal.completed_repeats)
            return
    if isinstance(proposal.pattern, _ManaCycle) and proposal.responses and min(proposal.responses.values()) >= 3:
        from .loop_mana_record import execute_with_compact_mana_record

        if execute_with_compact_mana_record(session, proposal, holds):
            owner._complete_prefix(session, proposal, proposal.completed_repeats)
            return
    if isinstance(proposal.pattern, _DrawCycle) and proposal.responses and (
        min(proposal.responses.values()) - proposal.completed_repeats >= 3
    ):
        from .loop_draw_record import execute_with_compact_draw_record

        if (execute_with_compact_draw_record(session, proposal, holds)
                and proposal.completed_repeats == min(proposal.responses.values())):
            owner._complete_prefix(session, proposal, proposal.completed_repeats)
            return
    if isinstance(proposal.pattern, _LifeCycle) and proposal.responses and min(proposal.responses.values()) >= 3:
        from .loop_life_record import execute_with_compact_life_record

        if execute_with_compact_life_record(session, proposal, holds):
            owner._complete_prefix(session, proposal, proposal.completed_repeats)
            return
    if (isinstance(proposal.pattern, _MillCycle) and proposal.responses
            and min(proposal.responses.values()) - proposal.completed_repeats >= 3):
        from .loop_mill_record import execute_with_compact_mill_record

        if (execute_with_compact_mill_record(session, proposal, holds)
                and proposal.completed_repeats == min(proposal.responses.values())):
            owner._complete_prefix(session, proposal, proposal.completed_repeats)
            return
    if isinstance(proposal.pattern, _TokenSpellCopyCycle) and proposal.responses and min(proposal.responses.values()) >= 3:
        from .loop_token_spell_copy_record import execute_with_compact_token_spell_copy_record

        if execute_with_compact_token_spell_copy_record(session, proposal, holds):
            owner._complete_prefix(session, proposal, proposal.completed_repeats)
            return
    if isinstance(proposal.pattern, _ExtraTurnCopyCycle) and proposal.responses and min(proposal.responses.values()) >= 3:
        from .loop_extra_turn_copy_record import execute_with_compact_extra_turn_copy_record

        if execute_with_compact_extra_turn_copy_record(session, proposal, holds):
            owner._complete_prefix(session, proposal, proposal.completed_repeats)
            return
    if isinstance(proposal.pattern, _BounceCycle) and proposal.responses and min(proposal.responses.values()) >= 3:
        from .loop_bounce_recast_record import execute_with_compact_bounce_recast_record

        if execute_with_compact_bounce_recast_record(session, proposal, holds):
            owner._complete_prefix(session, proposal, proposal.completed_repeats)
            return
    if isinstance(proposal.pattern, _CombatCycle) and proposal.responses and min(
        proposal.responses.values(),
    ) >= 3:
        from .loop_combat_record import execute_with_compact_combat_record

        if execute_with_compact_combat_record(session, proposal, holds):
            owner._complete_prefix(session, proposal, proposal.completed_repeats)
            return
    if isinstance(proposal.pattern, _CounterTokenCycle) and proposal.responses and min(
        proposal.responses.values(),
    ) >= _MIN_COMPILED_REPEATS:
        from .loop_counter_token_record import execute_with_compact_counter_token_record

        if execute_with_compact_counter_token_record(session, proposal, holds):
            owner._complete_prefix(session, proposal, proposal.completed_repeats)
            return
    if isinstance(proposal.pattern, _BlinkCycle) and proposal.responses and min(
        proposal.responses.values(),
    ) >= (3 if proposal.pattern.opposing_gain is not None else _MIN_COMPILED_REPEATS):
        from .loop_blink_record import execute_with_compact_blink_record

        if execute_with_compact_blink_record(session, proposal, holds):
            owner._complete_prefix(session, proposal, proposal.completed_repeats)
            return
    if isinstance(proposal.pattern, _RecastCycle) and proposal.responses and min(
        proposal.responses.values(),
    ) >= _MIN_COMPILED_REPEATS:
        from .loop_recast_record import execute_with_compact_recast_record

        if execute_with_compact_recast_record(session, proposal, holds):
            owner._complete_prefix(session, proposal, proposal.completed_repeats)
            return
    if isinstance(proposal.pattern, _TokenCycle) and proposal.responses and min(
        proposal.responses.values(),
    ) >= _MIN_COMPILED_REPEATS:
        from .loop_token_record import execute_with_compact_token_record

        if execute_with_compact_token_record(session, proposal, holds):
            owner._complete_prefix(session, proposal, proposal.completed_repeats)
            return
    if (isinstance(proposal.pattern, _Pattern) and prepared is None and proposal.responses
            and set(proposal.responses) == set(proposal.opponents)
            and min(proposal.responses.values()) >= _MIN_COMPILED_REPEATS):
        from .loop_replay_command import execute_with_compiled_loop_record

        if execute_with_compiled_loop_record(owner, session, proposal, holds):
            if proposal.hold_steps:
                owner._complete_prefix(session, proposal, proposal.completed_repeats)
            return
    if not compact_only:
        owner.execute(session, proposal, holds, prepared=prepared)
