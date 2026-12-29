from __future__ import annotations

from .team import TeamLedger
from dataclasses import dataclass
from typing import Any, Literal, Mapping, Protocol, Sequence

from .counter_names import CounterStateError, normalized_counter_name
from .model import PLAYER_COUNTERS_FIELD
from .keyword_counters import keyword_counter_abilities
from .model import keyword_counter_timestamp_version
from .state_planner import (
    apply_state_plan,
    commit_state_plan,
    plan_state_changes,
    validate_state_plan,
)


CounterSubjectKind = Literal["player", "permanent"]
_PLAYER_COUNTER_ATTRIBUTES = {
    "energy": "energy",
    "poison": "poison",
}


class CounterStateHost(Protocol):
    state: Any


def _player_counter_amount(value: object) -> int:
    if type(value) is not int or value < 0:
        raise CounterStateError("Player counters must be nonnegative integers")
    return value


def player_counter_snapshot(player: Any) -> dict[str, int]:
    """Return every positive public counter on one player canonically."""

    result = {}
    for name, attribute in _PLAYER_COUNTER_ATTRIBUTES.items():
        amount = _player_counter_amount(getattr(player, attribute))
        if amount:
            result[name] = amount
    generic = getattr(player, PLAYER_COUNTERS_FIELD, {})
    if not isinstance(generic, Mapping):
        raise CounterStateError("Player counter state must be a mapping")
    seen = set()
    for raw_name, raw_amount in generic.items():
        if type(raw_name) is not str:
            raise CounterStateError("Player counter names must be strings")
        name = normalized_counter_name(raw_name)
        if name in _PLAYER_COUNTER_ATTRIBUTES:
            raise CounterStateError(
                "Poison and energy cannot be duplicated in generic counters"
            )
        if name in seen:
            raise CounterStateError(
                "Player counter names must remain unique after normalization"
            )
        seen.add(name)
        amount = _player_counter_amount(raw_amount)
        if amount:
            result[name] = amount
    return dict(sorted(result.items()))


@dataclass(frozen=True, slots=True)
class CounterChange:
    subject_kind: CounterSubjectKind
    subject_id: str
    counter_name: str
    amount: int
    expected_zone: str | None = None
    expected_logical_object_id: str | None = None

    def __post_init__(self) -> None:
        if self.subject_kind not in {"player", "permanent"}:
            raise CounterStateError(
                "Counter subjects must be players or permanents"
            )
        if not self.subject_id:
            raise CounterStateError("Counter changes require a subject ID")
        object.__setattr__(
            self,
            "counter_name",
            normalized_counter_name(self.counter_name),
        )
        if type(self.amount) is not int:
            raise CounterStateError("Counter change amounts must be integers")
        if self.subject_kind == "player" and (
            self.expected_zone is not None
            or self.expected_logical_object_id is not None
        ):
            raise CounterStateError(
                "Player counters cannot carry permanent identity constraints"
            )


@dataclass(frozen=True, slots=True)
class CounterTransition:
    subject_kind: CounterSubjectKind
    subject_id: str
    counter_name: str
    requested_delta: int
    applied_delta: int
    before: int
    after: int
    expected_zone: str | None = None
    expected_logical_object_id: str | None = None


@dataclass(frozen=True, slots=True)
class CounterStatePlan:
    transitions: tuple[CounterTransition, ...]
    ledger: TeamLedger = TeamLedger()

    @property
    def changed_players(self) -> tuple[str, ...]:
        return tuple(
            sorted(
                {
                    seat
                    for transition in self.transitions
                    if transition.subject_kind == "player" and transition.applied_delta
                    for seat in (self.ledger.poison_members(transition.subject_id)
                                 if transition.counter_name == "poison" else (transition.subject_id,))
                }
            )
        )

    @property
    def changed_objects(self) -> tuple[str, ...]:
        return tuple(
            sorted(
                {
                    transition.subject_id
                    for transition in self.transitions
                    if transition.subject_kind == "permanent"
                    and transition.applied_delta
                }
            )
        )


def ensure_card_counters_dict(card: Any) -> dict[str, int]:
    """Return ``card.counters`` as a mutable ``dict[str, int]``.

    Preserves ``dict`` instances in place. When ``card.counters`` is another
    ``Mapping``, copies it into a new ``dict[str, int]`` coercing keys to
    ``str`` and values with ``int(v)`` and stores it back on ``card.counters``.
    Otherwise assigns and returns a fresh empty ``dict``.
    """
    counters = getattr(card, "counters", None)
    if isinstance(counters, dict):
        return counters
    new_counters: dict[str, int] = {}
    if isinstance(counters, Mapping):
        for k, v in counters.items():
            new_counters[str(k)] = int(v)
    setattr(card, "counters", new_counters)
    return new_counters


def remove_planeswalker_loyalty_unprevented(target: Any, amount: int) -> int:
    """Remove ``amount`` loyalty from a planeswalker without prevention or events.

    Non-preventable loyalty-loss helper for legacy semantic runtime callers
    that intentionally bypass ``resolve_damage_batch`` (no prevention effects,
    replacement shields, or event emission). New damage effects should route
    through ``resolve_damage_batch`` instead.
    """
    if amount <= 0:
        return 0
    counters = getattr(target, "counters", None)
    if isinstance(counters, dict) and "loyalty" in counters:
        current = int(counters.get("loyalty", 0) or 0)
        new_val = max(0, current - amount)
        counters["loyalty"] = new_val
        return current - new_val
    loyalty = getattr(target, "loyalty", None)
    if isinstance(loyalty, int) and not isinstance(loyalty, bool):
        new_val = max(0, loyalty - amount)
        target.loyalty = new_val
        return loyalty - new_val
    if counters is None:
        counters = {}
        setattr(target, "counters", counters)
    counters["loyalty"] = 0
    return amount


def ticket_debit(seat: str, amount: int) -> CounterChange:
    """CR 107.17a. Include the payer's ticket cost in the caller's exact payment batch."""
    if type(amount) is not int or amount <= 0:
        raise CounterStateError("A ticket debit requires a positive integer")
    return CounterChange("player", seat, "ticket", -amount)


def _player_counter_value(host: CounterStateHost, seat: str, name: str) -> int:
    player = host.state.players.get(seat)
    if player is None:
        raise CounterStateError("Counter-change player does not exist")
    attribute = _PLAYER_COUNTER_ATTRIBUTES.get(name)
    if attribute is not None:
        value = getattr(player, attribute)
    else:
        if not isinstance(player.counters, Mapping):
            raise CounterStateError("Player counter state must be a mapping")
        value = player.counters.get(name, 0)
    return _player_counter_amount(value)


def _permanent_counter_value(
    host: CounterStateHost,
    change: CounterChange,
) -> int:
    card = host.state.cards.get(change.subject_id)
    if card is None:
        raise CounterStateError("Counter-change permanent does not exist")
    if change.expected_zone is not None and card.zone != change.expected_zone:
        raise CounterStateError(
            "Counter-change permanent changed zones before commit"
        )
    if (
        change.expected_logical_object_id is not None
        and card.logical_object_id != change.expected_logical_object_id
    ):
        raise CounterStateError(
            "Counter-change permanent changed object identity"
        )
    if not isinstance(card.counters, Mapping):
        raise CounterStateError("Permanent counter state must be a mapping")
    value = card.counters.get(change.counter_name, 0)
    if type(value) is not int or value < 0:
        raise CounterStateError(
            "Permanent counters must be nonnegative integers"
        )
    return value


def _current_value(host: CounterStateHost, change: CounterChange) -> int:
    if change.subject_kind == "player":
        return _player_counter_value(
            host, change.subject_id, change.counter_name
        )
    return _permanent_counter_value(host, change)


class _CounterAdapter:
    def __init__(self, host, plan=None):
        self.host = host
        self.ledger = TeamLedger.read(host.state)
        if plan is not None and plan.ledger != self.ledger:
            raise CounterStateError("Counter plan is stale after a team change")

        # The planner writes only the last transition per key. A partial
        # removal later in the batch must not hide an earlier placement.
        self.placements = {}
        self.reserved = False
        self.version = keyword_counter_timestamp_version(
            getattr(host.state, "keyword_counter_timestamp_version", None)
        ) if plan is not None else None
        if self.version:
            touched = {}
            for step in plan.transitions:
                self.validate_transition(step)
                if self.version == 1 and (step.subject_kind != "permanent"
                        or step.counter_name == "trample over planeswalkers"
                        or not keyword_counter_abilities({step.counter_name: 1})):
                    continue
                key = self.key(step)
                touched[key] = None
                if not step.after:
                    self.placements.pop(key, None)
                elif step.applied_delta > 0:
                    self.placements.pop(key, None)
                    self.placements[key] = None
            if touched:
                clock = getattr(host.state, "timestamp_sequence", None)
                if type(clock) is not int or clock < 0:
                    raise CounterStateError("Counters require a valid timestamp clock")
                for kind, subject, name in touched:
                    for stamps in self._stamp_maps(host, kind, subject, name):
                        if not isinstance(stamps, dict) or any(
                            type(stamp) is not int or stamp <= 0 or stamp > clock
                            for stamp in stamps.values()
                        ):
                            raise CounterStateError("Counter timestamp exceeds the current clock")

    def _stamp_maps(self, host, kind, subject, name):
        if kind == "permanent":
            card = host.state.cards.get(subject)
            if card is not None:
                yield card.keyword_counter_timestamps
        elif self.version == 2:
            seats = self.ledger.poison_members(subject) if name == "poison" else (subject,)
            for seat in seats:
                player = host.state.players.get(seat)
                if player is not None:
                    yield player.counter_timestamps

    def _stamp_final(self, host, transition):
        if not self.version:
            return
        key = self.key(transition)
        if transition.after and key not in self.placements:
            return
        if transition.after and not self.reserved:
            from .zone_transitions import ZoneTransitionOwner

            owner = ZoneTransitionOwner(host)
            for placement in self.placements:
                self.placements[placement] = owner.next_timestamp()
            self.reserved = True
        for stamps in self._stamp_maps(host, *key):
            if transition.after:
                stamps[transition.counter_name] = self.placements[key]
            else:
                stamps.pop(transition.counter_name, None)

    @staticmethod
    def validate_change(change: CounterChange) -> None:
        if not isinstance(change, CounterChange):
            raise CounterStateError("Counter plans require typed changes")

    def key(self, change: CounterChange | CounterTransition) -> tuple[str, str, str]:
        subject = change.subject_id
        if change.subject_kind == "player" and change.counter_name == "poison":
            subject = self.ledger.poison_members(subject)[0]
        return change.subject_kind, subject, change.counter_name

    def current_value(self, host: CounterStateHost, change: CounterChange) -> int:
        if self.ledger.pairs and change.subject_kind == "player" and change.counter_name == "poison":
            self.ledger.value(host.state, change.subject_id, "poison")
        return _current_value(host, change)

    def next_value(self, before: int, change: CounterChange) -> int:
        if before and change.amount < 0 and change.subject_kind == 'permanent' and change.counter_name == 'stun':
            from .semantic_runtime.counter_permissions import removal_prohibited
            if removal_prohibited(self.host, self.host.state.cards.get(change.subject_id), change.counter_name):
                return before
        return max(0, before + change.amount)

    @staticmethod
    def transition(
        change: CounterChange, *, before: int, after: int
    ) -> CounterTransition:
        return CounterTransition(
            subject_kind=change.subject_kind,
            subject_id=change.subject_id,
            counter_name=change.counter_name,
            requested_delta=change.amount,
            applied_delta=after - before,
            before=before,
            after=after,
            expected_zone=change.expected_zone,
            expected_logical_object_id=change.expected_logical_object_id,
        )

    @staticmethod
    def change_from_transition(transition: CounterTransition) -> CounterChange:
        return _transition_as_change(transition)

    @staticmethod
    def transition_before(transition: CounterTransition) -> int:
        return transition.before

    @staticmethod
    def transition_after(transition: CounterTransition) -> int:
        return transition.after

    def validate_transition(self, transition: CounterTransition) -> None:
        if not isinstance(transition, CounterTransition):
            raise CounterStateError("Counter commits require typed transitions")
        if (any(type(value) is not int for value in (
                transition.before, transition.after, transition.requested_delta, transition.applied_delta))
                or transition.before < 0 or type(transition.counter_name) is not str
                or normalized_counter_name(transition.counter_name) != transition.counter_name):
            raise CounterStateError("Counter transitions require exact amounts and canonical names")
        expected_after = self.next_value(transition.before, _transition_as_change(transition))
        if transition.after != expected_after:
            raise CounterStateError("Counter transition arithmetic is invalid")
        if transition.applied_delta != transition.after - transition.before:
            raise CounterStateError("Counter applied delta is invalid")

    def apply_final(
        self, host: CounterStateHost, transition: CounterTransition
    ) -> None:
        self._stamp_final(host, transition)
        if transition.subject_kind == "player":
            if transition.counter_name == "poison":
                for seat in self.ledger.poison_members(transition.subject_id):
                    host.state.players[seat].poison = transition.after
                return
            player = host.state.players[transition.subject_id]
            attribute = _PLAYER_COUNTER_ATTRIBUTES.get(
                transition.counter_name
            )
            if attribute is not None:
                setattr(player, attribute, transition.after)
            elif transition.after:
                player.counters[transition.counter_name] = transition.after
            else:
                player.counters.pop(transition.counter_name, None)
            return
        card = host.state.cards[transition.subject_id]
        if transition.after:
            card.counters[transition.counter_name] = transition.after
            if (
                transition.counter_name == "lore"
                and transition.after > transition.before
                and card.annotations.get("tracks_lore_turn") is True
            ):
                card.annotations["last_lore_turn"] = host.state.turn_sequence
        else:
            card.counters.pop(transition.counter_name, None)
            if transition.before:
                from .continuous_effect_state import expire_counter_bound_attack_restrictions
                from .rules.bounty_counter_death_reward import expire_card_death_reward_grants

                expire_counter_bound_attack_restrictions(host.state, card, transition.counter_name)
                expire_card_death_reward_grants(card, transition.counter_name)


def _counter_planner_error(error: ValueError) -> CounterStateError:
    if str(error) == "State plan is stale":
        return CounterStateError("Counter plan is stale")
    if str(error) == "State plan changed before commit":
        return CounterStateError("Counter plan changed before commit")
    return CounterStateError(str(error))


def plan_counter_changes(
    host: CounterStateHost,
    changes: Sequence[CounterChange],
) -> CounterStatePlan:
    """Validate a batch and compute every transition without mutation."""

    adapter = _CounterAdapter(host)
    return CounterStatePlan(plan_state_changes(host, changes, adapter), adapter.ledger)


def _transition_as_change(transition: CounterTransition) -> CounterChange:
    return CounterChange(
        subject_kind=transition.subject_kind,
        subject_id=transition.subject_id,
        counter_name=transition.counter_name,
        amount=transition.requested_delta,
        expected_zone=transition.expected_zone,
        expected_logical_object_id=transition.expected_logical_object_id,
    )


def validate_counter_changes(
    host: CounterStateHost,
    plan: CounterStatePlan,
) -> None:
    """Fail before mutation if any transition or identity is stale."""

    if not isinstance(plan, CounterStatePlan):
        raise CounterStateError("Counter commits require a typed plan")
    try:
        validate_state_plan(host, plan.transitions, _CounterAdapter(host, plan))
    except ValueError as exc:
        if isinstance(exc, CounterStateError):
            raise
        raise _counter_planner_error(exc) from exc


def apply_counter_changes(
    host: CounterStateHost,
    plan: CounterStatePlan,
) -> tuple[CounterTransition, ...]:
    """Apply a counter plan after the caller completed precommit validation."""

    return apply_state_plan(host, plan.transitions, _CounterAdapter(host, plan))


def commit_counter_changes(
    host: CounterStateHost,
    plan: CounterStatePlan,
) -> tuple[CounterTransition, ...]:
    """Validate and commit one typed counter batch."""

    if not isinstance(plan, CounterStatePlan):
        raise CounterStateError("Counter commits require a typed plan")
    try:
        return commit_state_plan(host, plan.transitions, _CounterAdapter(host, plan))
    except ValueError as exc:
        if isinstance(exc, CounterStateError):
            raise
        raise _counter_planner_error(exc) from exc
