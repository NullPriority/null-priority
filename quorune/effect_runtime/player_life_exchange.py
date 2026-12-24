from __future__ import annotations

"""Resolve both requested life changes through the canonical life transaction."""

from ..continuous_effect_state import ResolutionEffectSource
from ..errors import GameRuleError
from ..rules.player_life_exchange import (
    PLAYER_LIFE_EXCHANGE_OPERATION, PlayerLifeExchangeSpec, plan_life_redistribution,
    player_life_exchange_program_scope,
)
from ..semantic_runtime.life_prohibitions import collect_life_gain_permissions


def apply_player_life_exchange(host, effect, *, actor, operation, reason):
    fields = {"op", "exchange", "players"}
    if (
        set(effect) - {"reason", "_runtime_source", "_replacement_selections"} != fields
        or effect["op"] != PLAYER_LIFE_EXCHANGE_OPERATION
    ):
        raise GameRuleError("The life exchange requires its complete bound instruction")
    try:
        source = ResolutionEffectSource.from_effect(effect)
        spec = PlayerLifeExchangeSpec.from_mapping(effect["exchange"])
    except (ValueError, TypeError) as exc:
        raise GameRuleError(str(exc)) from exc
    item = next((row for row in host.state.stack if row.ref == source.stack_ref), None)
    events = {"activated_ability": "activate", "triggered_ability": "step.begin", "spell": "resolve", "spell_copy": "resolve"}
    if (
        item is None or item.controller != actor or item.kind not in events
        or item.context.get("currently_resolving") is not True or item.context.get("targets_revalidated") is not True
    ):
        raise GameRuleError("The life exchange requires its resolving activation and revalidated targets")
    program = host.semantics.get(item.semantic_key)
    if program is None or program.event != events[item.kind] or not host.semantic_program_is_current_trusted(program):
        raise GameRuleError("The life exchange requires its exact trusted program")
    expected, optional = player_life_exchange_program_scope(program)
    if expected != spec or optional != (item.kind == "triggered_ability"):
        raise GameRuleError("The life exchange must retain its complete printed scope")
    selected = tuple(item.targets)
    players = selected if spec.scope == "two_targets" else (actor, *selected)
    if len(players) != 2 or not isinstance(effect["players"], (tuple, list)) or players != tuple(effect["players"]):
        raise GameRuleError("The life exchange cannot change its revalidated participants")
    return _resolve_pair(host, players, effect={**effect, "source": source.card_ref}, actor=actor, reason=reason)


def _resolve_pair(host, players: tuple[str, str], *, effect, actor: str, reason: str):
    """Prepare and commit one revalidated pair through the standard life batch."""
    first, second = players
    return resolve_life_redistribution(
        host, ((first, second), (second, first)), effect=effect, actor=actor, reason=reason,
    )


def resolve_life_redistribution(host, assignments: tuple[tuple[str, str], ...], *, effect, actor, reason):
    """Commit a bound permutation as one batch, retaining unchanged seats for revalidation."""
    from ..life_change import LifeChangeError, summarize_life_change_batch
    from .life_effects import (
        LifeTotalSnapshot, commit_prepared_life_effect_changes, prepare_life_effect_changes,
    )

    if type(assignments) is not tuple or any(
        type(pair) is not tuple or len(pair) != 2 for pair in assignments
    ):
        return None
    players = tuple(pair[0] for pair in assignments)
    snapshot = LifeTotalSnapshot.read(host, players)
    ledger = snapshot.ledger
    permissions = ledger.life_permissions(collect_life_gain_permissions(host))
    changes = plan_life_redistribution(assignments, dict(snapshot.totals), permissions, ledger=ledger)
    if not changes:
        return None
    prepared = prepare_life_effect_changes(
        host, changes, effect=effect, actor=actor, reason=reason,
    )
    # Ordinary effects can drop departed seats or suppress individual events.
    # Retain all nonzero original instructions, even if replacements
    # subsequently change their amounts (CR 701.12a and 701.12c).
    try:
        summary = summarize_life_change_batch(prepared)
    except LifeChangeError as exc:
        raise GameRuleError(str(exc)) from exc
    requested = tuple((row.player, row.requested_delta) for row in summary.players)
    if (
        prepared.gain_permissions != permissions
        or len(prepared.requested_events) != len(changes)
        or requested != tuple((change.player, change.amount) for change in changes)
        or snapshot != LifeTotalSnapshot.read(host, players)
    ):
        raise GameRuleError("Life exchange instructions, participants or permissions changed during preparation")
    commit_prepared_life_effect_changes(host, prepared)
    return {seat: host.state.players[seat].life for seat in players}
