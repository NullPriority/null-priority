from __future__ import annotations

from dataclasses import dataclass
from typing import Mapping, Protocol, Sequence
from .team import TeamLedger

from .life_payment_log_model import LIFE_PAYMENT_LOG_VERSION
from .state_planner import (
    apply_state_plan,
    commit_state_plan,
    plan_state_changes,
    validate_state_plan,
)


class LifeStateError(ValueError):
    """A typed life-total change cannot be planned or committed exactly."""


class LifePlayerState(Protocol):
    life: int


class LifeStateView(Protocol):
    players: Mapping[str, LifePlayerState]

    def active_seats(self) -> Sequence[str]: ...


class LifeStateHost(Protocol):
    state: LifeStateView


def _record_life_change(
    host: LifeStateHost,
    transitions: Sequence["LifeTransition"],
) -> None:
    from .rules.player_speed_state import queue_speed_loss_trigger
    queue_speed_loss_trigger(host,transitions)
    recorder = getattr(host, "_record_turn_history", None)
    if not callable(recorder):
        return
    for transition in transitions:
        lost = transition.before - transition.after
        gained = transition.after - transition.before
        if lost > 0:
            recorder(
                "player_lost_life",
                target=transition.player,
                target_kind="player",
                amount=lost,
            )
        elif gained > 0:
            recorder(
                "player_gained_life",
                target=transition.player,
                target_kind="player",
                amount=gained,
            )


@dataclass(frozen=True, slots=True)
class LifeChange:
    player: str
    amount: int

    def __post_init__(self) -> None:
        if not self.player:
            raise LifeStateError("Life changes require a player")
        if type(self.amount) is not int:
            raise LifeStateError("Life change amounts must be integers")


@dataclass(frozen=True, slots=True)
class LifeTransition:
    player: str
    requested_delta: int
    before: int
    after: int


@dataclass(frozen=True, slots=True)
class LifeStatePlan:
    transitions: tuple[LifeTransition, ...]
    ledger: TeamLedger = TeamLedger()

    @property
    def changed_players(self) -> tuple[str, ...]:
        return tuple(
            sorted(
                {
                    seat
                    for transition in self.transitions
                    if transition.before != transition.after
                    for seat in self.ledger.members(transition.player)
                }
            )
        )


@dataclass(frozen=True, slots=True)
class PreparedLifePayment:
    """A CR 119.4 price and its independently prepared life loss."""

    player: str
    amount: int
    plan: LifeStatePlan
    loss_multiplier_receipt: tuple[tuple[str, str], ...] = ()

    def __post_init__(self) -> None:
        if type(self.player) is not str or not self.player:
            raise LifeStateError("Life payments require a player")
        if type(self.amount) is not int or self.amount < 0:
            raise LifeStateError(
                "Life payment amounts must be nonnegative integers"
            )
        if not isinstance(self.plan, LifeStatePlan):
            raise LifeStateError("Life payments require a typed state plan")


def _current_life(host: LifeStateHost, player: str) -> int:
    state = host.state.players.get(player)
    if state is None or player not in host.state.active_seats():
        raise LifeStateError("Life-change player is not active")
    try:
        ledger = TeamLedger.read(host.state)
        return ledger.value(host.state, player, "life") if ledger.shared_life else int(state.life)
    except (KeyError, ValueError) as exc:
        raise LifeStateError("Invalid current life total") from exc


class _LifeAdapter:
    def __init__(self, host, plan=None):
        self.host = host
        self.ledger = TeamLedger.read(host.state)
        if plan is not None and plan.ledger != self.ledger:
            raise LifeStateError("Life plan is stale after a team change")

    @staticmethod
    def validate_change(change: LifeChange) -> None:
        if not isinstance(change, LifeChange):
            raise LifeStateError("Life plans require typed changes")

    def key(self, change: LifeChange) -> str:
        if self.ledger.shared_life and change.player not in self.host.state.active_seats():
            raise LifeStateError("Life-change player is not active")
        return self.ledger.owner(change.player)

    @staticmethod
    def current_value(host: LifeStateHost, change: LifeChange) -> int:
        return _current_life(host, change.player)

    @staticmethod
    def next_value(before: int, change: LifeChange) -> int:
        return before + change.amount

    @staticmethod
    def transition(
        change: LifeChange, *, before: int, after: int
    ) -> LifeTransition:
        return LifeTransition(change.player, change.amount, before, after)

    @staticmethod
    def change_from_transition(transition: LifeTransition) -> LifeChange:
        return LifeChange(transition.player, transition.requested_delta)

    @staticmethod
    def transition_before(transition: LifeTransition) -> int:
        return transition.before

    @staticmethod
    def transition_after(transition: LifeTransition) -> int:
        return transition.after

    @staticmethod
    def validate_transition(transition: LifeTransition) -> None:
        if not isinstance(transition, LifeTransition):
            raise LifeStateError("Life commits require typed transitions")
        if transition.after != transition.before + transition.requested_delta:
            raise LifeStateError("Life transition arithmetic is invalid")

    def apply_final(self, host: LifeStateHost, transition: LifeTransition) -> None:
        for seat in self.ledger.members(transition.player):
            host.state.players[seat].life = transition.after


def _life_planner_error(error: ValueError) -> LifeStateError:
    if str(error) == "State plan is stale":
        return LifeStateError("Life plan is stale")
    if str(error) == "State plan changed before commit":
        return LifeStateError("Life plan changed before commit")
    return LifeStateError(str(error))


def plan_life_changes(
    host: LifeStateHost,
    changes: Sequence[LifeChange],
) -> LifeStatePlan:
    """Validate and aggregate a simultaneous life-change batch."""

    adapter = _LifeAdapter(host)
    return LifeStatePlan(plan_state_changes(host, changes, adapter), adapter.ledger)


def validate_life_changes(host: LifeStateHost, plan: LifeStatePlan) -> None:
    """Fail before mutation if any planned life total is stale."""

    if not isinstance(plan, LifeStatePlan):
        raise LifeStateError("Life commits require a typed plan")
    try:
        validate_state_plan(host, plan.transitions, _LifeAdapter(host, plan))
    except ValueError as exc:
        if isinstance(exc, LifeStateError):
            raise
        raise _life_planner_error(exc) from exc


def apply_life_changes(
    host: LifeStateHost,
    plan: LifeStatePlan,
) -> tuple[LifeTransition, ...]:
    """Apply a life plan after the caller completed precommit validation."""

    transitions = apply_state_plan(host, plan.transitions, _LifeAdapter(host, plan))
    _record_life_change(host, transitions)
    return transitions


def commit_life_changes(
    host: LifeStateHost,
    plan: LifeStatePlan,
) -> tuple[LifeTransition, ...]:
    """Validate and commit one typed life-total batch."""

    if not isinstance(plan, LifeStatePlan):
        raise LifeStateError("Life commits require a typed plan")
    try:
        transitions = commit_state_plan(host, plan.transitions, _LifeAdapter(host, plan))
        _record_life_change(host, transitions)
        return transitions
    except ValueError as exc:
        if isinstance(exc, LifeStateError):
            raise
        raise _life_planner_error(exc) from exc


def pay_life_cost(
    host: LifeStateHost,
    player: str,
    amount: int,
    *,
    source_ref: str | None = None,
    recorded_by_caller: bool = False,
) -> LifeTransition:
    """Pay a life cost through the canonical state owner."""

    payment, = pay_life_costs(
        host, ((player, amount),), source_ref=source_ref, recorded_by_caller=recorded_by_caller,
    )
    return payment


def pay_life_costs(
    host: LifeStateHost,
    requests: Sequence[tuple[str, int]],
    *,
    source_ref: str | None = None,
    recorded_by_caller: bool = False,
) -> tuple[LifeTransition, ...]:
    """Resolve locked prices in instruction order without publishing tentative choices."""
    # Lock the instruction before pricing. A lazy input must never interleave
    # price collection with replacement discovery.
    requests = tuple((seat, price) for seat, price in requests)
    if len(requests) > 1:
        ledger = TeamLedger.read(host.state)
        prices = {}
        for seat, price in requests:
            _validate_price(price)
            before = _current_life(host, seat)
            _reserve_price(prices, ledger.owner(seat), price, before)
    payments = tuple(prepare_life_payment(host, seat, price) for seat, price in requests)
    if len(payments) == 1:
        return (commit_life_payment(
            host, payments[0], source_ref=source_ref, recorded_by_caller=recorded_by_caller,
        ),)
    return commit_life_payments(
        host, payments, source_ref=source_ref, recorded_by_caller=recorded_by_caller,
    )


def _payment_prohibited(host, player):
    from .semantic_runtime.life_prohibitions import life_payment_prohibited

    # Collection expands each prohibition to the whole life pool once.
    return life_payment_prohibited(host, player)



def available_life_for_payment(host: LifeStateHost, player: str) -> int:
    """Read the current maximum affordable life price."""

    current = _current_life(host, player)
    return 0 if current <= 0 or _payment_prohibited(host, player) else current


def _reserve_price(prices, owner, amount, before):
    prices[owner] = prices.get(owner, 0) + amount
    if prices[owner] > 0 and prices[owner] > before:
        raise LifeStateError("Combined life payments exceed the available total")


def _validate_price(amount):
    if type(amount) is not int or amount < 0:
        raise LifeStateError("Life payment amounts must be nonnegative integers")


def prepare_life_payment(
    host: LifeStateHost,
    player: str,
    amount: int,
) -> PreparedLifePayment:
    """Pin the payable CR 119.4 price and its result before mutation."""

    _validate_price(amount)
    # CR 119.4b permits zero life even when loss is prohibited.
    current = _current_life(host, player)
    if amount > 0:
        if current < amount:
            raise LifeStateError("Cannot pay more life than the player has")
        if _payment_prohibited(host, player):
            raise LifeStateError("This player cannot pay a positive amount of life")
    from .semantic_runtime.life_replacements import loss_multiplier_payment

    loss, receipt = loss_multiplier_payment(host, player, amount)
    plan = plan_life_changes(host, (LifeChange(player, -loss),))
    return PreparedLifePayment(player=player, amount=amount, plan=plan, loss_multiplier_receipt=receipt)


def validate_life_payment(
    host: LifeStateHost,
    prepared: PreparedLifePayment,
) -> None:
    """Reject malformed, unaffordable, or stale prepared payments."""

    if not isinstance(prepared, PreparedLifePayment):
        raise LifeStateError("Life payment commits require a typed plan")
    validate_life_changes(host, prepared.plan)
    transitions = prepared.plan.transitions
    if len(transitions) != 1:
        raise LifeStateError("Life payment plans require one transition")
    transition = transitions[0]
    from .semantic_runtime.life_replacements import loss_multiplier_payment

    loss, receipt = loss_multiplier_payment(host, prepared.player, prepared.amount)
    if (
        transition.player != prepared.player
        or transition.requested_delta != -loss
        or receipt != prepared.loss_multiplier_receipt
        or (prepared.amount > 0 and transition.before < prepared.amount)
    ):
        raise LifeStateError("Life payment plan does not match its request")
    if prepared.amount > 0:
        if _payment_prohibited(host, prepared.player):
            raise LifeStateError("Life payment is no longer permitted")


def dispatch_life_payment_loss(host: LifeStateHost, payment: LifeTransition, *, first_loss_player: str | None = None) -> None:
    _dispatch_payment_losses(host, (payment,), first_loss_player)


def _dispatch_payment_losses(host, payments, first_loss_player):
    from .player_result_events import LifeLossEvent, dispatch_life_loss_events

    events = []
    for payment in payments:
        amount = payment.before - payment.after
        if amount <= 0:
            continue
        first = payment.player == first_loss_player
        events.append(LifeLossEvent(payment.player, amount, first_own_turn_loss=first))
        if first:
            first_loss_player = None
    if events:
        dispatch_life_loss_events(host, tuple(events))


def commit_life_payment(
    host: LifeStateHost,
    prepared: PreparedLifePayment,
    *,
    source_ref: str | None = None,
    recorded_by_caller: bool = False,
) -> LifeTransition:
    payment, = commit_life_payments(host, (prepared,), source_ref=source_ref,
                                    recorded_by_caller=recorded_by_caller)
    return payment


def commit_life_payments(
    host: LifeStateHost,
    payments: Sequence[PreparedLifePayment],
    *,
    source_ref: str | None = None,
    recorded_by_caller: bool = False,
) -> tuple[LifeTransition, ...]:
    """Reserve simultaneous prices at the initial total before applying replaced losses."""
    from .rules.first_own_turn_life_loss import first_own_turn_loss_player_before_commit

    payments = tuple(payments)
    if not payments:
        return ()
    ledger = TeamLedger.read(host.state)
    prices: dict[str, int] = {}
    changes = []
    for prepared in payments:
        validate_life_payment(host, prepared)
        owner = ledger.owner(prepared.player)
        transition, = prepared.plan.transitions
        _reserve_price(prices, owner, prepared.amount, transition.before)
        changes.append(LifeChange(prepared.player, transition.requested_delta))
    plan = payments[0].plan if len(payments) == 1 else plan_life_changes(host, changes)
    first_loss_player = first_own_turn_loss_player_before_commit(host)
    transitions = commit_life_changes(host, plan)
    # Collect all simultaneous triggers before publishing the first one.
    if len(transitions) == 1:
        dispatch_life_payment_loss(host, transitions[0], first_loss_player=first_loss_player)
    else:
        _dispatch_payment_losses(host, transitions, first_loss_player)
    for prepared, payment in zip(payments, transitions, strict=True):
        _log_payment(host, prepared, payment, source_ref, recorded_by_caller)
    return transitions


def _log_payment(host, prepared, payment, source_ref, recorded_by_caller):
    log = getattr(host, "_log", None)
    if (not recorded_by_caller or prepared.loss_multiplier_receipt) and payment.before > payment.after and callable(log):
        if getattr(host.state, "life_payment_log_version", None) == LIFE_PAYMENT_LOG_VERSION:
            lost = payment.before - payment.after
            details = {"player": payment.player, "amount": prepared.amount, "before": payment.before, "after": payment.after,
                       **({"source": source_ref} if source_ref else {})}
            if prepared.loss_multiplier_receipt:
                details.update(life_lost=lost, replacements=[{"id": identity, "source": source}
                                                            for identity, source in prepared.loss_multiplier_receipt])
            log(payment.player, "life.pay", f"{payment.player} paid {prepared.amount} life.", details,
                importance=1, changed_players=list(prepared.plan.ledger.members(payment.player)))
