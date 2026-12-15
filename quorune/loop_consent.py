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
    if (not proposal.responses or type(proposal.repeat_count) is not int or proposal.repeat_count < 1
            or any(type(n) is not int or not 0 <= n <= proposal.repeat_count for n in proposal.responses.values())):
        raise ValueError("The loop has no valid approved prefix.")
    count = min(proposal.responses.values())
    opponents = set(proposal.opponents)
    interval = proposal.interval_requested and proposal.interval_voters == opponents
    # Refusal before the first action can close an incomplete ballot. A named
    # window after zero repeats still needs every vote to start that action.
    refused = any(n == 0 and seat not in proposal.hold_steps for seat, n in proposal.responses.items())
    current = session.state.pending_decision
    boundary = session.state.event_sequence, current.decision_id if current else None
    expected = {proposal.pattern.proposer, *proposal.opponents}
    # The ordinary library owner can re-enter here after retaining a draw or
    # mill and checking a deferred intervention on that same private session.
    resuming = False
    if proposal.completed_repeats and not interval:
        from .loop_shortcut import _DrawCycle, _KnownTopTurnCycle, _MillCycle

        resuming = isinstance(proposal.pattern, (_DrawCycle, _KnownTopTurnCycle, _MillCycle))
    if (proposal.stage != "executing" or session.record_status not in {"created", "in_progress"}
            or expected != set(session.state.active_seats())
            or not proposal.responses.keys() <= opponents
            or (not refused and set(proposal.responses) != opponents)
            or (not resuming and (proposal.completed_repeats or proposal.revision != session.state.revision
                                  or proposal.boundary != boundary))):
        proposal.reason = "The table changed before the approved loop could begin."
        proposal.wants_hold.clear()
        owner._finish(session, proposal, count)
        return

    if not interval:
        execute_loop_prefix(owner, session, proposal, saved_holds, prepared=prepared)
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
