"""Explicit authority for a loop prefix and its first ordinary priority stop."""

from dataclasses import replace

from .loop_execution import execute_loop_prefix


def read_interval_ballot(payload):
    fields = set(payload) - {"id"}
    if "approve_interval" not in fields:
        return fields, False
    fields.remove("approve_interval")
    if payload["approve_interval"] is not True or not fields.intersection(
        {"repeat_count", "targets", "pass_repeats"},
    ):
        raise ValueError("An interval approval must accompany a loop offer or ballot.")
    return fields, True


def execute_loop_consent(owner, session, proposal, saved_holds, *, prepared=None, compact_prepared=None):
    """Apply only the complete repeats unanimously approved before the first stop."""
    if not proposal.interval_requested or proposal.interval_voters != set(proposal.opponents):
        execute_loop_prefix(owner, session, proposal, saved_holds, prepared=prepared)
        return

    count = min(proposal.responses.values(), default=0)
    expected = {proposal.pattern.proposer, *proposal.opponents}
    if (proposal.stage != "executing" or proposal.revision != session.state.revision
            or expected != set(session.state.active_seats())
            or set(proposal.responses) != set(proposal.opponents)):
        proposal.reason = "The table changed before the approved loop could begin."
        owner._finish(session, proposal, count)
        return

    if proposal.library_interventions:
        # Library decisions can change what is known and need to choose the
        # first actual intervention before committing any subsequent prefix.
        execute_loop_prefix(owner, session, proposal, {}, prepared=prepared)
        return

    if count == 0:
        owner._complete_prefix(session, proposal, count)
        return

    # The named stop belongs to the partial repeat after this prefix. The
    # latest permitted full repeat is still encoded in every recorded ballot.
    prefix = replace(proposal, hold_steps={}, wants_hold=set(proposal.wants_hold))
    if compact_prepared is None or not compact_prepared.install(session, prefix):
        execute_loop_prefix(owner, session, prefix, {})
    proposal.completed_repeats = prefix.completed_repeats
    proposal.reason = prefix.reason
    owner._complete_prefix(session, proposal, count)


def walk_bound_priority_window(session, pattern, holds, at_window):
    """Dispatch native tails whose individual rules owner can bind the cutoff."""
    from .loop_deferred_damage import walk_deferred_return_window
    from .loop_shortcut import (
        _DeferredDamageCycle, _LinkedSpellCycle, _SacrificeTokenCycle,
        current_sacrifice_token_witness, replay_linked_spell_cycle, replay_sacrifice_token_repeat,
    )
    if isinstance(pattern, _DeferredDamageCycle):
        return walk_deferred_return_window(session, pattern, at_window)
    if not isinstance(pattern, (_LinkedSpellCycle, _SacrificeTokenCycle)):
        return None

    reached = False

    def stop_at_window(seat, window):
        nonlocal reached
        reached = at_window(seat, window)
        return reached

    if isinstance(pattern, _LinkedSpellCycle):
        replay_linked_spell_cycle(session, pattern.plan, consented=frozenset(holds), at_window=stop_at_window)
    else:
        witness = current_sacrifice_token_witness(session, pattern.witness)
        if witness is not None:
            replay_sacrifice_token_repeat(session, witness, consented=frozenset(holds), at_window=stop_at_window)
    return reached
