from __future__ import annotations

from typing import Any, Mapping, Protocol, Sequence

from ..effect_contracts import effect_family_contract
from ..errors import GameRuleError
from ..life_change import (
    commit_life_change_batch,
    LifeBatchResult,
    LifeChangeError,
    LifeChangeHost,
    LifeChangeRequest,
    PreparedLifeChangeBatch,
    prepare_life_change_batch,
    summarize_life_change_batch,
)
from ..life_state import (
    LifeChange,
)
from ..player_result_events import dispatch_life_gain_records
from ..target_cardinality import ordered_selected_players
from ..replacement import (
    ReplacementChoiceRequired,
    ReplacementEventBatch,
)
from ..semantic_runtime.life_replacements import (
    collect_life_change_replacement_effects,
    LifeReplacementHost,
)
from ..semantic_runtime.life_prohibitions import collect_life_gain_permissions


OPERATIONS = effect_family_contract("life-effects.v2").operations
_LIFE_OPERATION = "".join(("li", "fe"))
_REASON_FIELD = "".join(("rea", "son"))


class LifeEffectObject(Protocol):
    ref: str


class LifeEffectCardRecord(Protocol):
    mana_value: int


class LifeEffectHost(LifeChangeHost, LifeReplacementHost, Protocol):
    active_seats: list[str]

    def apnap_order(self) -> list[str]: ...

    def _resolve_object(self, actor: str, ref: str) -> LifeEffectObject: ...

    def card_record(
        self, card: LifeEffectObject
    ) -> LifeEffectCardRecord | None: ...


def prepare_life_effect_changes(
    host: LifeEffectHost,
    changes: Sequence[LifeChange],
    *,
    effect: Mapping[str, Any],
    actor: str,
    reason: str,
    event_prefix: str | None = None,
) -> PreparedLifeChangeBatch:
    source = effect.get("source")
    source_ref = str(source) if source is not None else None
    cause = str(effect.get("cause") or reason or "effect")
    if effect.get('cause') != 'cost':
        # A departed player cannot be affected; independent instructions still resolve.
        # Unknown players remain in the batch so the canonical validator rejects them.
        changes = tuple(change for change in changes
            if change.player not in host.state.players or change.player in host.active_seats)
    selections = effect.get("_replacement_selections") or ()
    if not isinstance(selections, Sequence) or isinstance(
        selections, (str, bytes)
    ):
        raise GameRuleError(
            "Life-change replacement selections must be a sequence"
        )
    if event_prefix is None:
        event_prefix = f"life.effect:{host.state.revision}:{host.state.event_sequence + 1}"
    try:
        prepared = prepare_life_change_batch(
            host,
            tuple(
                LifeChangeRequest(
                    event_id=f"{event_prefix}:{index}",
                    player=change.player,
                    amount=change.amount,
                    source=source_ref,
                    source_controller=actor,
                    cause=cause,
                )
                for index, change in enumerate(changes)
            ),
            effects=collect_life_change_replacement_effects(host),
            gain_permissions=collect_life_gain_permissions(host),
            selections=selections,
            require_all_selections=False,
            batch_id=f"replacement:{event_prefix}",
        )
    except LifeChangeError as exc:
        raise GameRuleError(str(exc)) from exc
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
    return prepared


def commit_prepared_life_effect_changes(
    host: LifeEffectHost, prepared: PreparedLifeChangeBatch, *, radiation_counter_plan=None,
) -> PreparedLifeChangeBatch:
    try:
        if radiation_counter_plan is None:
            commit_life_change_batch(host, prepared)
        else:
            commit_life_change_batch(host, prepared, radiation_counter_plan=radiation_counter_plan)
    except LifeChangeError as exc:
        raise GameRuleError(str(exc)) from exc
    dispatch_life_gain_records(host, prepared.records)
    return prepared


def _commit(
    host: LifeEffectHost,
    changes: Sequence[LifeChange],
    *,
    effect: Mapping[str, Any],
    actor: str,
    reason: str,
    event_prefix: str | None = None,
    radiation_counter_plan=None,
) -> PreparedLifeChangeBatch:
    prepared = prepare_life_effect_changes(
        host, changes, effect=effect, actor=actor, reason=reason, event_prefix=event_prefix,
    )
    if radiation_counter_plan is None:
        return commit_prepared_life_effect_changes(host, prepared)
    return commit_prepared_life_effect_changes(host, prepared, radiation_counter_plan=radiation_counter_plan)


def _result(prepared: PreparedLifeChangeBatch) -> LifeBatchResult:
    try:
        return summarize_life_change_batch(prepared)
    except LifeChangeError as exc:
        raise GameRuleError(str(exc)) from exc


def _loss_summary(result: LifeBatchResult, players: Sequence[str]) -> str:
    return "; ".join(
        f"{player} lost {result.for_player(player).resolved_loss} "
        f"{_LIFE_OPERATION}"
        for player in players
    )


def _creature_controller_loss_changes(host, effect, *, actor):
    from ..semantic_runtime.context import SemanticSourceContext
    from ..rules.destruction_result_model import (
        DESTROYED_CREATURE_CONTROLLER_LOSS_FIELD, creature_controller_loss_runtime_dependencies,
    )

    if (set(effect) - {"_runtime_source", "_replacement_selections"} !=
            {"op", DESTROYED_CREATURE_CONTROLLER_LOSS_FIELD, "controller", "source", "shares"}
            or effect.get("op") != "life" or effect["controller"] != actor
            or type(effect.get(DESTROYED_CREATURE_CONTROLLER_LOSS_FIELD)) is not int
            or effect[DESTROYED_CREATURE_CONTROLLER_LOSS_FIELD] != 1):
        raise ValueError("Creature controller life loss must follow its actual committed destruction")
    source = SemanticSourceContext(**effect["_runtime_source"])
    item = next((current for current in host.state.stack if current.ref == source.stack_ref), None)
    program = host.semantics.get(item.semantic_key) if item is not None else None
    if (item is None or item.controller != actor or item.context.get("currently_resolving") is not True
            or program is None or not host.semantic_program_is_current_trusted(program)
            or not creature_controller_loss_runtime_dependencies(program)):
        raise ValueError("Creature controller life loss lost its resolving source")
    shares = effect["shares"]
    if (not isinstance(shares, (list, tuple)) or not shares
            or any(not isinstance(row, Mapping) or set(row) != {"player", "amount"}
                   or type(row["player"]) is not str or row["player"] not in host.state.players
                   or type(row["amount"]) is not int or row["amount"] <= 0 for row in shares)):
        raise ValueError("Creature controller loss requires one positive destroyed count per player")
    counts = {row["player"]: row["amount"] for row in shares}
    if len(counts) != len(shares):
        raise ValueError("Creature controller loss cannot repeat one prior controller")
    return tuple(LifeChange(seat, -counts[seat]) for seat in host.apnap_order() if seat in counts)


def _apply_destruction_life_batch(host, effect, *, actor, reason):
    from ..rules.artifact_destruction_life import ARTIFACT_LIFE_RESULT_FIELD, artifact_life_changes

    artifact = ARTIFACT_LIFE_RESULT_FIELD in effect
    read_changes = artifact_life_changes if artifact else _creature_controller_loss_changes
    try:
        changes = read_changes(host, effect, actor=actor)
    except (TypeError, ValueError, KeyError) as exc:
        raise GameRuleError(str(exc)) from exc
    result = _result(_commit(host, changes, effect=effect, actor=actor, reason=reason))
    summary = "The affected artifact controllers gained life." if artifact else "The destroyed creatures' controllers lost life."
    host._log(actor, "effect.life", summary,
              {"requested_deltas": {change.player: change.amount for change in changes}, **result.to_dict()},
              importance=2, changed_players=list(result.changed_players))
    return {change.player: host.state.players[change.player].life for change in changes}


def _apply_selected_life(host, effect, *, actor, reason, field, source_ref=None):
    if set(effect) - {"op", "players", field, "reason", "_runtime_source", "_replacement_selections"}:
        raise GameRuleError("Selected life result has conflicting or unknown fields")
    amount = effect.get(field)
    if type(amount) is not int or amount <= 0:
        raise GameRuleError("Selected life result requires a positive fixed amount")
    try:
        players = ordered_selected_players(effect["players"], host.apnap_order())
    except (TypeError, ValueError) as exc:
        raise GameRuleError(str(exc)) from exc
    if not players:
        return {}
    delta = amount if field == "delta" else -amount
    prepared = _commit(host, tuple(LifeChange(player, delta) for player in players),
                       effect={**effect, 'source':source_ref} if source_ref is not None else effect,
                       actor=actor, reason=reason)
    result = _result(prepared)
    host._log(
        actor, "effect.life", "Life changed for the selected players.",
        {"players": list(players), "requested_delta": delta, **result.to_dict()},
        importance=1, changed_players=list(result.changed_players),
    )
    return {player: host.state.players[player].life for player in players}


def _apply_life(
    host: LifeEffectHost,
    effect: Mapping[str, Any],
    *,
    actor: str,
    operation: str,
    reason: str,
    event_prefix: str | None = None,
) -> int | dict[str, int] | str:
    from ..life_gain_permission import TEMPORARY_LIFE_GAIN_PROHIBITION_FIELD
    from ..rules.public_life_gain_scopes import (
        PUBLIC_LIFE_GAIN_FIELD, SELECTED_PUBLIC_LIFE_GAIN_VERSION, validate_public_life_gain,
        validate_selected_public_life_gain,
    )

    from ..rad_counter_model import RAD_EFFECT_FIELD
    from ..rad_counters import plan_rad_removal

    from ..rules.artifact_destruction_life import ARTIFACT_LIFE_RESULT_FIELD

    from ..rules.destruction_result_model import DESTROYED_CREATURE_CONTROLLER_LOSS_FIELD

    if ARTIFACT_LIFE_RESULT_FIELD in effect or DESTROYED_CREATURE_CONTROLLER_LOSS_FIELD in effect:
        return _apply_destruction_life_batch(host, effect, actor=actor, reason=reason)
    rad_plan = plan_rad_removal(host, effect, actor=actor) if RAD_EFFECT_FIELD in effect else None

    if TEMPORARY_LIFE_GAIN_PROHIBITION_FIELD in effect:
        from ..semantic_runtime.life_prohibitions import apply_temporary_life_gain_prohibition

        return apply_temporary_life_gain_prohibition(host, actor, effect)
    if effect.get(PUBLIC_LIFE_GAIN_FIELD) == SELECTED_PUBLIC_LIFE_GAIN_VERSION:
        from ..semantic_runtime.context import SemanticSourceContext

        try:
            validate_selected_public_life_gain(effect)
            source_ref = SemanticSourceContext(**effect['_runtime_source']).card_ref
        except (TypeError, ValueError) as exc:
            raise GameRuleError(str(exc)) from exc
        selected = {key: value for key, value in effect.items() if key != PUBLIC_LIFE_GAIN_FIELD}
        return _apply_selected_life(host, selected, actor=actor, reason=reason, field='delta', source_ref=source_ref)
    if PUBLIC_LIFE_GAIN_FIELD in effect or "scope" in effect:
        try:validate_public_life_gain(effect,runtime=True)
        except (ValueError,TypeError) as exc:raise GameRuleError(str(exc)) from exc
        players=[seat for seat in host.apnap_order() if effect['scope']=='all_active_players' or seat!=actor]
        selected={key:value for key,value in effect.items() if key not in {PUBLIC_LIFE_GAIN_FIELD,'scope'}}
        selected['players']=players
        # One public instruction enters the existing simultaneous batch. No
        # player changes life while affected-player replacements remain pending.
        from ..semantic_runtime.context import SemanticSourceContext
        raw_source=effect.get('_runtime_source')
        source_ref=SemanticSourceContext(**raw_source).card_ref if raw_source is not None else None
        return _apply_selected_life(host,selected,actor=actor,reason=reason,field="delta",source_ref=source_ref)
    if "players" in effect:
        return _apply_selected_life(host, effect, actor=actor, reason=reason, field="delta")
    seat = str(effect.get("player") or actor)
    delta = int(effect.get("delta", 0))
    prepared = _commit(
        host,
        (LifeChange(seat, delta),),
        effect=effect,
        actor=actor,
        reason=reason,
        event_prefix=event_prefix,
        radiation_counter_plan=rad_plan,
    )
    result = _result(prepared)
    player_result = result.for_player(seat)
    host._log(
        actor,
        "effect.life",
        f"{seat}'s life changed by {player_result.delta}.",
        {
            "player": seat,
            "requested_delta": delta,
            "delta": player_result.delta,
            "source": effect.get("source"),
            "cause": effect.get("cause") or reason,
            **result.to_dict(),
        },
        importance=1,
        changed_players=list(result.changed_players),
    )
    return host.state.players[seat].life


def _apply_per_player_query_loss(host,effect,*,actor,reason):
    from ..rules.per_player_query_life import per_player_query_life_spec
    from ..semantic_runtime.context import SemanticSourceContext
    try:bound=per_player_query_life_spec(effect,runtime=True)
    except (ValueError,TypeError) as exc:raise GameRuleError(str(exc)) from exc
    if (bound.controller!=actor or actor not in host.active_seats
            or any(change.player not in host.active_seats for change in bound.changes)):
        raise GameRuleError('Per-player loss requires its locked controller and active recipients')
    if not bound.changes:return 0
    raw_source=effect.get('_runtime_source')
    source_ref=SemanticSourceContext(**raw_source).card_ref if raw_source is not None else effect.get('source')
    prepared=_commit(host,bound.changes,effect={**effect,'source':source_ref},actor=actor,reason=reason)
    result=_result(prepared)
    host._log(actor,'effect.life','Per-player simultaneous life loss resolved.',
        {'players':[c.player for c in bound.changes],'requested_deltas':{c.player:c.amount for c in bound.changes},
         **result.to_dict()},importance=2,changed_players=list(result.changed_players))
    return sum(record.amount for record in prepared.records if record.direction=='loss')


def _apply_lose_life(
    host: LifeEffectHost,
    effect: Mapping[str, Any],
    *,
    actor: str,
    operation: str,
    reason: str,
) -> int | dict[str, int]:
    if isinstance(effect.get('amount'),Mapping) and effect['amount'].get('kind')=='bound_per_player_public_query_life_loss_amount':
        return _apply_per_player_query_loss(host,effect,actor=actor,reason=reason)
    if "players" in effect:
        return _apply_selected_life(host, effect, actor=actor, reason=reason, field="amount")
    seat = str(effect.get("player") or actor)
    all_players = "scope" in effect
    if all_players and (
        effect.get("scope") != "all_active_players"
        or "player" in effect
        or type(effect.get("amount")) is not int
        or effect["amount"] < 0
    ):
        raise GameRuleError("Life-loss player scope is unsupported or contradictory")
    players = tuple(host.active_seats) if all_players else (seat,)
    amount = max(0, int(effect.get("amount", 0)))
    prepared = _commit(
        host,
        tuple(LifeChange(player, -amount) for player in players),
        effect=effect,
        actor=actor,
        reason=reason,
    )
    result = _result(prepared)
    if all_players:
        host._log(
            actor,
            "effect.life",
            _loss_summary(result, players) + ".",
            {
                "players": list(players),
                "requested_amount": amount,
                "deltas": {player: result.for_player(player).delta for player in players},
                _REASON_FIELD: reason,
                **result.to_dict(),
            },
            importance=2,
            changed_players=list(result.changed_players),
        )
        return amount
    player_result = result.for_player(seat)
    host._log(
        actor,
        "effect.life",
        f"{seat} lost {player_result.resolved_loss} life.",
        {
            "player": seat,
            "requested_delta": -amount,
            "delta": player_result.delta,
            **result.to_dict(),
        },
        importance=1,
        changed_players=list(result.changed_players),
    )
    return host.state.players[seat].life


def _apply_lose_life_each_opponent(
    host: LifeEffectHost,
    effect: Mapping[str, Any],
    *,
    actor: str,
    operation: str,
    reason: str,
) -> int:
    if isinstance(effect.get('amount'),Mapping) and effect['amount'].get('kind')=='bound_per_player_public_query_life_loss_amount':
        return _apply_per_player_query_loss(host,effect,actor=actor,reason=reason)
    amount = max(0, int(effect.get("amount", 0)))
    opponents = tuple(seat for seat in host.active_seats if seat != actor)
    prepared = _commit(
        host,
        tuple(LifeChange(opponent, -amount) for opponent in opponents),
        effect=effect,
        actor=actor,
        reason=reason,
    )
    result = _result(prepared)
    host._log(
        actor,
        "effect.life",
        _loss_summary(result, opponents) + ".",
        {
            "opponents": list(opponents),
            "requested_amount": amount,
            "deltas": {
                opponent: result.for_player(opponent).delta
                for opponent in opponents
            },
            _REASON_FIELD: reason,
            **result.to_dict(),
        },
        importance=2,
        changed_players=list(result.changed_players),
    )
    return amount


def _apply_lose_life_equal_mana_value(
    host: LifeEffectHost,
    effect: Mapping[str, Any],
    *,
    actor: str,
    operation: str,
    reason: str,
) -> int:
    seat = str(effect.get("player") or actor)
    card = host._resolve_object(actor, str(effect["card"]))
    record = host.card_record(card)
    amount = int(record.mana_value if record else 0)
    prepared = _commit(
        host,
        (LifeChange(seat, -amount),),
        effect=effect,
        actor=actor,
        reason=reason,
    )
    result = _result(prepared)
    player_result = result.for_player(seat)
    host._log(
        actor,
        "effect.life",
        f"{seat} lost {player_result.resolved_loss} life.",
        {
            "player": seat,
            "requested_delta": -amount,
            "delta": player_result.delta,
            "card": card.ref,
            **result.to_dict(),
        },
        importance=1,
        changed_players=list(result.changed_players),
    )
    return host.state.players[seat].life


def _apply_drain_opponent(
    host: LifeEffectHost,
    effect: Mapping[str, Any],
    *,
    actor: str,
    operation: str,
    reason: str,
) -> int:
    target = str(effect["target"])
    amount = int(effect.get("amount", 1))
    if target not in host.active_seats or target == actor:
        raise GameRuleError("Drain effect requires an active opponent")
    prepared = _commit(
        host,
        (LifeChange(target, -amount), LifeChange(actor, amount)),
        effect=effect,
        actor=actor,
        reason=reason,
    )
    result = _result(prepared)
    target_result = result.for_player(target)
    actor_result = result.for_player(actor)
    host._log(
        actor,
        "effect.life",
        f"{target} lost {target_result.resolved_loss} life and {actor} "
        f"gained {actor_result.resolved_gain} life.",
        {
            "player": target,
            "requested_amount": amount,
            "delta": target_result.delta,
            "gained_by": actor,
            "gained_amount": actor_result.resolved_gain,
            **result.to_dict(),
        },
        importance=2,
        changed_players=list(result.changed_players),
    )
    return amount


def _apply_drain_each_opponent(
    host: LifeEffectHost,
    effect: Mapping[str, Any],
    *,
    actor: str,
    operation: str,
    reason: str,
) -> int:
    amount = int(effect.get("amount", 1))
    opponents = tuple(seat for seat in host.active_seats if seat != actor)
    prepared = _commit(
        host,
        (
            *(LifeChange(opponent, -amount) for opponent in opponents),
            LifeChange(actor, amount),
        ),
        effect=effect,
        actor=actor,
        reason=reason,
    )
    result = _result(prepared)
    actor_result = result.for_player(actor)
    losses = _loss_summary(result, opponents)
    host._log(
        actor,
        "effect.life",
        f"{losses}; {actor} gained {actor_result.resolved_gain} life.",
        {
            "opponents": list(opponents),
            "requested_amount": amount,
            "gained_by": actor,
            "gained_amount": actor_result.resolved_gain,
            "deltas": {
                player.player: player.delta for player in result.players
            },
            **result.to_dict(),
        },
        importance=2,
        changed_players=list(result.changed_players),
    )
    return amount


from .characteristic_life_exchange import CHARACTERISTIC_LIFE_EXCHANGE_OPERATION, apply_characteristic_life_exchange
from .fractional_life import apply_life_loss
from .life_total_setting import apply_set_life_total
from .player_life_exchange import PLAYER_LIFE_EXCHANGE_OPERATION, apply_player_life_exchange


HANDLERS = {
    'set_life_total': apply_set_life_total,
    CHARACTERISTIC_LIFE_EXCHANGE_OPERATION: apply_characteristic_life_exchange,
    PLAYER_LIFE_EXCHANGE_OPERATION: apply_player_life_exchange,
    "drain_each_opponent": _apply_drain_each_opponent,
    "drain_opponent": _apply_drain_opponent,
    _LIFE_OPERATION: _apply_life,
    "lose_life": apply_life_loss,
    "lose_life_each_opponent": _apply_lose_life_each_opponent,
    "lose_life_equal_mana_value": _apply_lose_life_equal_mana_value,
}


def apply_effect(
    host: LifeEffectHost,
    effect: Mapping[str, Any],
    *,
    actor: str,
    operation: str,
    reason: str,
) -> Any:
    handler = HANDLERS.get(operation)
    if handler is None:
        raise GameRuleError(f"Unsupported owned effect {operation!r}")
    return handler(
        host,
        effect,
        actor=actor,
        operation=operation,
        reason=reason,
    )


__all__ = ["apply_effect", "HANDLERS", "OPERATIONS"]
