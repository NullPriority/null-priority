from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Protocol, Sequence

from ..team import TeamLedger

from ..characteristic_read_frames import read_characteristic_fields
from ..continuous_effect_model import ContinuousEffectDuration, ContinuousOperation, Layer
from ..continuous_effect_state import (
    ContinuousEffectStateError,
    ResolutionContinuousComponent,
    ResolutionEffectSource,
    create_resolution_continuous_effect_components,
)
from ..effect_contracts import effect_family_contract
from ..errors import GameRuleError
from ..fractional_quantity_model import HalfQuantitySpec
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
    _current_life, LifeStateError, PreparedLifePayment, prepare_life_payment, commit_life_payment,
    LifeChange,
)
from ..object_query import exact_numeric_characteristic
from ..player_result_events import dispatch_life_gain_records
from ..replacement import (
    ReplacementChoiceRequired,
    ReplacementEventBatch,
)
from ..replacement.immutable import thaw_value
from ..rules.characteristic_life_exchange import (
    CHARACTERISTIC_LIFE_EXCHANGE_OPERATION,
    CharacteristicLifeExchangeSpec,
    characteristic_life_exchange_program_dependencies,
    plan_characteristic_life_exchange,
)
from ..rules.player_life_exchange import (
    PLAYER_LIFE_EXCHANGE_OPERATION,
    PlayerLifeExchangeSpec,
    plan_life_redistribution,
    player_life_exchange_program_scope,
)
from ..target_cardinality import ordered_selected_players
from ..semantic_runtime.life_replacements import (
    collect_life_change_replacement_effects,
    LifeReplacementHost,
)
from ..semantic_runtime.life_prohibitions import collect_life_gain_permissions
from ..third_quantity_model import THIRD_QUANTITY_KIND, ThirdQuantitySpec
from .owned_dispatch import apply_owned_effect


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


@dataclass(frozen=True, slots=True)
class LifeTotalSnapshot:
    """Original shared totals used to price and revalidate one instruction."""

    ledger: TeamLedger
    revision: int
    sequence: int
    totals: tuple[tuple[str, int], ...]

    @classmethod
    def read(cls, host: LifeEffectHost, participants=None) -> LifeTotalSnapshot:
        state = host.state
        try:
            ledger = TeamLedger.read(state)
            totals = tuple(
                (seat, ledger.value(state, seat, "life"))
                for seat in host.active_seats
                if participants is None or seat in participants
            )
        except (KeyError, ValueError) as exc:
            raise GameRuleError("Invalid shared life snapshot") from exc
        return cls(ledger, state.revision, state.event_sequence, totals)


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
    from ..rad_counter_model import RAD_EFFECT_FIELD, RADIATION_CAUSE
    from ..rad_counters import RadiationOrigin

    origin = None
    if cause == RADIATION_CAUSE or RAD_EFFECT_FIELD in effect:
        origin = RadiationOrigin.bind(host, effect, actor)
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
            radiation_origin=origin,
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
    if isinstance(prepared, PreparedLifeChangeBatch) and prepared.plan.ledger.shared_life:
        if collect_life_gain_permissions(host) != prepared.gain_permissions:
            raise GameRuleError("Shared life permissions changed before commit")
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


def _reported_life(host: LifeEffectHost, seat: str) -> int:
    # Known departed recipients are skipped for non-cost effects; report their
    # stored life total instead of requiring them to still be active.
    if seat not in host.state.active_seats():
        return int(host.state.players[seat].life)
    return _current_life(host, seat)


def _apply_artifact_life_batch(host, effect, *, actor, reason):
    from ..rules.artifact_destruction_life import artifact_life_changes

    try:
        changes = artifact_life_changes(host, effect, actor=actor)
    except (TypeError, ValueError, KeyError) as exc:
        raise GameRuleError(str(exc)) from exc
    result = _result(_commit(host, changes, effect=effect, actor=actor, reason=reason))
    host._log(actor, "effect.life", "The affected artifact controllers gained life.",
              {"requested_deltas": {change.player: change.amount for change in changes}, **result.to_dict()},
              importance=2, changed_players=list(result.changed_players))
    return {change.player: _reported_life(host, change.player) for change in changes}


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
    return {player: _reported_life(host, player) for player in players}


def _opponents(host: LifeEffectHost, actor: str, seats: Sequence[str]) -> tuple[str, ...]:
    ledger = TeamLedger.read(host.state)
    return tuple(seat for seat in seats if ledger.are_opponents(actor, seat))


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

    from ..rules import sacrifice_power_emblem

    if sacrifice_power_emblem.uses_effect(effect):
        return sacrifice_power_emblem.apply(host, effect, actor=actor, operation=operation, reason=reason)
    from ..rules.artifact_destruction_life import ARTIFACT_LIFE_RESULT_FIELD

    if ARTIFACT_LIFE_RESULT_FIELD in effect:
        return _apply_artifact_life_batch(host, effect, actor=actor, reason=reason)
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
        players = host.apnap_order()
        if effect["scope"] == "controller_opponents":
            players = list(_opponents(host, actor, players))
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
    return _reported_life(host, seat)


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
    return _reported_life(host, seat)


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
    opponents = _opponents(host, actor, host.active_seats)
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
    return _reported_life(host, seat)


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
    if target not in _opponents(host, actor, host.active_seats):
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
    opponents = _opponents(host, actor, host.active_seats)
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


# --- Current half-life loss through the canonical simultaneous life owner. ---


def apply_fractional_life_loss(host, effect, *, actor, operation, reason):
    from ..rules.half_life_kicked_gain import FIELD as KICKED_HALF_FIELD, apply_half_life_kicked_gain

    if KICKED_HALF_FIELD in effect:
        return apply_half_life_kicked_gain(host, effect, actor=actor, reason=reason)

    from ..rules.fractional_player_result_shapes import HALF_LIFE_DRAIN_FIELD, apply_half_life_drain

    if HALF_LIFE_DRAIN_FIELD in effect:
        return apply_half_life_drain(host, effect, actor=actor, reason=reason)

    try:
        amount=effect['amount']
        from collections.abc import Mapping
        third=isinstance(amount,Mapping) and amount.get('kind')==THIRD_QUANTITY_KIND
        fraction=ThirdQuantitySpec.from_dict(amount) if third else HalfQuantitySpec.from_dict(amount)
        if third and (fraction.rounding!='up' or effect.get('scope')!='all_active_players' or 'player' in effect):
            raise ValueError('Third-life loss requires the complete all-player rounded-up result')
    except (TypeError, ValueError, KeyError) as exc:
        raise GameRuleError(str(exc)) from exc
    if 'scope' in effect:
        if 'player' in effect or effect['scope'] not in {'all_active_players', 'opponents'}:
            raise GameRuleError('Fractional life player domain is contradictory')
        players = tuple(seat for seat in host.active_seats if effect['scope'] == 'all_active_players' or seat != actor)
    else:
        player = effect.get('player')
        if type(player) is not str or player not in host.active_seats:
            raise GameRuleError('Fractional life requires an active represented player')
        players = (player,)
    changes = tuple(LifeChange(seat, -fraction.amount(host.state.players[seat].life)) for seat in players)
    prepared = _commit(host, changes, effect=effect, actor=actor, reason=reason)
    result = _result(prepared)
    host._log(actor, 'effect.life', 'Fractional life loss resolved.',
        {'players': list(players), 'deltas': {seat: result.for_player(seat).delta for seat in players},
         'fraction': fraction.to_dict(), **result.to_dict()}, importance=2, changed_players=list(result.changed_players))
    return sum(result.for_player(seat).resolved_loss for seat in players)


def prepare_linked_entry_payment(host, player: str, amount: int) -> PreparedLifePayment:
    """Validate the prospective controller's price without changing the entrant or player."""
    try:
        return prepare_life_payment(host, player, amount)
    except LifeStateError as exc:
        raise GameRuleError(str(exc)) from exc


def commit_linked_entry_payment(host, payment: PreparedLifePayment, *, source_ref: str) -> int:
    """Return the price paid, even when the resulting life loss was replaced."""
    try:
        commit_life_payment(host, payment, source_ref=source_ref)
    except LifeStateError as exc:
        raise GameRuleError(str(exc)) from exc
    return payment.amount


def apply_life_loss(host, effect, *, actor, operation, reason):
    from collections.abc import Mapping
    from ..rules.entry_pay_life_counters import (
        FIELD as ENTRY_PAY_LIFE_FIELD, apply_entry_pay_life_counters,
    )

    if ENTRY_PAY_LIFE_FIELD in effect:
        return apply_entry_pay_life_counters(
            host, effect, actor=actor, operation=operation, reason=reason,
        )

    if isinstance(effect.get('amount'),Mapping) and effect['amount'].get('kind')=='bound_per_player_public_query_life_loss_amount':
        return _apply_lose_life(host,effect,actor=actor,operation=operation,reason=reason)
    if isinstance(effect.get('amount'), Mapping):
        return apply_fractional_life_loss(host, effect, actor=actor, operation=operation, reason=reason)
    return _apply_lose_life(host, effect, actor=actor, operation=operation, reason=reason)


# --- Player life exchange: resolve both requested life changes through the canonical life transaction. ---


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


# --- Characteristic life exchange: resolve both numeric requests through the existing life and characteristic owners. ---


def _resolve_exchange(host, effect, *, actor):
    allowed = {"op", "exchange", "source", "player"}
    if (
        set(effect) - {"_runtime_source", "_replacement_selections", "reason"} != allowed
        or effect["op"] != CHARACTERISTIC_LIFE_EXCHANGE_OPERATION
    ):
        raise GameRuleError("The exchange requires its complete bound instruction")
    try:
        spec = CharacteristicLifeExchangeSpec.from_mapping(effect["exchange"])
        source = ResolutionEffectSource.from_effect(effect)
    except (ValueError, TypeError) as exc:
        raise GameRuleError(str(exc)) from exc
    item = next((row for row in host.state.stack if row.ref == source.stack_ref), None)
    if (
        item is None or item.kind != "activated_ability" or item.controller != actor
        or item.context.get("currently_resolving") is not True or item.source_object_id != source.object_id
        or item.context.get("source_logical_object_id") != source.logical_object_id
    ):
        raise GameRuleError("The exchange needs its own resolving activation and source")
    program = host.semantics.get(item.semantic_key)
    if (
        program is None or not host.semantic_program_is_current_trusted(program)
        or thaw_value(program.effects) != [spec.to_instruction()]
        or not characteristic_life_exchange_program_dependencies(program)
    ):
        raise GameRuleError("The exchange needs its complete trusted activation")
    if spec.recipient == "controller":
        player = actor
    elif item.context.get("targets_revalidated") is True and len(item.targets) == 1:
        player = item.targets[0]
    else:
        raise GameRuleError("The exchange needs its revalidated opponent")
    if player != effect["player"]:
        raise GameRuleError("The exchange recipient contradicts its resolving activation")
    card = host.state.cards.get(source.object_id)
    if (
        card is None or card.zone != "battlefield" or card.phased_out
        or card.logical_object_id != source.logical_object_id or player not in host.active_seats
    ):
        return None
    if card.ref != effect["source"] or card.ref != source.card_ref:
        raise GameRuleError("The exchange source changed")
    # Check the type and number in one current view. An unrepresented
    # creature stat must never become a request for zero life.
    data = read_characteristic_fields(host, card, ("type_line", spec.characteristic))
    types, _, _ = host._type_parts(str(data.get("type_line") or ""))
    if "creature" not in types:
        return None
    value = exact_numeric_characteristic(card, data, spec.characteristic)
    if value is None:
        raise GameRuleError(f"The exchange requires an exact {spec.characteristic}")
    return source, card, player, spec, value


def apply_characteristic_life_exchange(host, effect, *, actor, operation, reason):
    resolved = _resolve_exchange(host, effect, actor=actor)
    if resolved is None:
        return None
    source, card, player, spec, value = resolved
    permissions = collect_life_gain_permissions(host)
    plan = plan_characteristic_life_exchange(
        player=player, life_total=host.state.players[player].life,
        effective_characteristic=value, permissions=permissions,
    )
    if plan is None:
        return None
    prepared = prepare_life_effect_changes(
        host, (LifeChange(player, plan.life_delta),),
        effect=effect, actor=actor, reason=reason,
    )
    # A life batch may suppress a denied change. Never install a 7b effect
    # if preparation and exchange planning saw different permissions.
    if prepared.gain_permissions != permissions:
        raise GameRuleError("Life permissions changed during exchange preparation")
    component = ResolutionContinuousComponent(
        Layer.POWER_TOUGHNESS, "7b",
        (ContinuousOperation("set_" + spec.characteristic, plan.new_base_characteristic),),
    )
    try:
        create_resolution_continuous_effect_components(
            host, source=source, targets=(card,), components=(component,),
            duration=ContinuousEffectDuration.ZONE_OBJECT,
        )
    except ContinuousEffectStateError as exc:
        raise GameRuleError(str(exc)) from exc
    commit_prepared_life_effect_changes(host, prepared)
    host._log(actor, "permanent.stats", f"{card.ref} exchanged {spec.characteristic} with {player}'s life total.",
              {"object": card.ref, "player": player, "characteristic": spec.characteristic, "reason": reason},
              importance=2, changed_objects=[card.object_id], changed_players=[player])
    return card.ref


from .life_total_setting import apply_set_life_total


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
    return apply_owned_effect(HANDLERS, host, effect, actor=actor, operation=operation, reason=reason)


__all__ = ["apply_effect", "HANDLERS", "OPERATIONS"]
