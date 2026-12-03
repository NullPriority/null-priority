from __future__ import annotations

from collections.abc import Mapping
from hashlib import sha256
from ..errors import GameRuleError
from ..life_change import prepare_life_change_batch,commit_life_change_batch,LifeChangeRequest,LifeChangeError
from ..replacement import ReplacementChoiceRequired,ReplacementEventBatch
from ..semantic_runtime.life_replacements import collect_life_change_replacement_effects
from ..semantic_runtime.life_prohibitions import collect_life_gain_permissions
from ..semantic_runtime.intents import LifeChangeIntent
from ..semantic_runtime.life_batch_intent import LifeLossBatchIntent
from ..player_result_events import dispatch_life_gain_records

def resolve_counted_decline_amount(host, intent):
    from ..apnap_object_payment import (
        counted_decline_quantity, validate_counted_decline_loss,
        validate_counted_decline_sacrifice_effect,
    )
    from ..query_effect_amount_model import PublicQueryAmountSpec
    from ..rules.affected_player_sacrifice_capability_shapes import require_counted_decline_program
    from ..semantic_runtime.query_effect_amounts import resolve_public_query_amount

    try:
        bound = validate_counted_decline_loss(intent.amount, bound=True)
        item = next((row for row in host.state.stack if row.ref == bound["stack_ref"]), None)
        program = require_counted_decline_program(host, item)
        expected = validate_counted_decline_sacrifice_effect(program.effects[0])
        if expected["coefficient"] != bound["coefficient"] or item.controller != intent.actor:
            raise ValueError("Counted decline loss changed its resolving controller or amount")
        tag = sha256(f"apnap-counted-decline:{item.ref}:{intent.actor}".encode("utf-8")).hexdigest()[:24]
        spec = PublicQueryAmountSpec(counted_decline_quantity(), schema_version=2, binding_id=f"x:{tag}")
        return bound["coefficient"] * resolve_public_query_amount(host, spec.to_dict(), item)
    except (TypeError, ValueError) as exc:
        raise GameRuleError(str(exc)) from exc


def apply_life_loss_batch_intent(host, intent: LifeLossBatchIntent) -> int:
    from ..effect_runtime.life_effects import _commit
    from ..life_state import LifeChange
    players = intent.players
    amount = intent.amount
    if isinstance(amount, Mapping):
        players = tuple(player for player in players if player in host.active_seats)
        if not players:
            return 0
        amount = resolve_counted_decline_amount(host, intent)
        if amount == 0:
            return 0
    elif any(player not in host.active_seats for player in players):
        raise GameRuleError('Life loss batch requires active players')
    prepared=_commit(host,tuple(LifeChange(player,-amount) for player in players),
        effect={'source':intent.source_ref,'_replacement_selections':intent.replacement_selections},actor=intent.actor,reason=intent.reason)
    host._log(intent.actor,'effect.life','Simultaneous life loss resolved.',
        {'players':list(players),'resolved_losses':{r.player:r.amount for r in prepared.records if r.direction=='loss'}},
        importance=1,changed_players=list(players))
    return sum(record.amount for record in prepared.records if record.direction=='loss')


def apply_life_change_intent(host, intent: LifeChangeIntent) -> int:
    player = host.state.players.get(intent.player)
    if player is not None and intent.player not in host.active_seats:
        # This effect does nothing to an absent recipient; payments use separate owners.
        return int(player.life)
    try:
        prepared = prepare_life_change_batch(
            host,
            (
                LifeChangeRequest(
                    event_id=(
                        f"semantic.life:{host.state.revision}:"
                        f"{host.state.event_sequence + 1}"
                    ),
                    player=intent.player,
                    amount=intent.amount,
                    source=intent.source_ref,
                    source_controller=intent.actor,
                    cause=intent.reason,
                ),
            ),
            effects=collect_life_change_replacement_effects(host),
            gain_permissions=collect_life_gain_permissions(host),
            selections=intent.replacement_selections,
            require_all_selections=False,
            batch_id=(
                f"replacement:semantic.life:{host.state.revision}:"
                f"{host.state.event_sequence + 1}"
            ),
        )
        if prepared.pending is not None:
            raise ReplacementChoiceRequired(
                batch=ReplacementEventBatch(
                    batch_id=prepared.batch_id,
                    events=prepared.events,
                    apnap_order=tuple(host.apnap_order()),
                    journal=prepared.journal,
                ),
                effects=prepared.effects,
                pending=prepared.pending,
            )
        committed = commit_life_change_batch(host, prepared)
    except LifeChangeError as exc:
        raise GameRuleError(str(exc)) from exc
    record = committed.records[0]
    host._log(
        intent.actor,
        "effect.life",
        f"{intent.player}'s life changed by {record.delta}.",
        {
            "player": intent.player,
            "requested_delta": intent.amount,
            "delta": record.delta,
            "reason": intent.reason,
            "source": intent.source_ref,
        },
        importance=1,
        changed_players=[intent.player],
    )
    dispatch_life_gain_records(host, committed.records)
    return host.state.players[intent.player].life


def apply_life_gain_cost_batch_intent(host,intent):
    from ..effect_runtime.life_effects import _commit
    from ..life_state import LifeChange
    permissions=collect_life_gain_permissions(host)
    if intent.actor not in host.active_seats or any(p not in host.active_seats or p==intent.actor or not permissions.allows_gain(p) for p in intent.players):
        raise GameRuleError('Life-gain cost has an inactive, own or prohibited recipient')
    prepared=_commit(host,tuple(LifeChange(p,intent.amount) for p in intent.players),
        effect={'source':intent.source_ref,'cause':'cost','_replacement_selections':intent.replacement_selections},actor=intent.actor,reason=intent.reason)
    host._log(intent.actor,'cost.opponent_life_gain','The complete opponent life-gain cost was paid.',
        {'players':list(intent.players),'unit_amount':intent.amount,'source':intent.source_ref},importance=1,changed_players=list(dict.fromkeys(intent.players)))
    return sum(record.amount for record in prepared.records if record.direction=='gain')
