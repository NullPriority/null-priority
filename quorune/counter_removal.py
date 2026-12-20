from __future__ import annotations

from dataclasses import dataclass
from typing import Mapping, Protocol, Sequence

from .continuous_effect_model import ContinuousObjectIdentity
from .counter_state import (
    commit_counter_changes,
    CounterChange,
    CounterStateError,
    CounterStateHost,
    CounterStatePlan,
    CounterTransition,
    normalized_counter_name,
    plan_counter_changes,
    validate_counter_changes,
)


class CounterRemovalError(ValueError):
    """A mandatory counter-removal transaction is malformed or stale."""


@dataclass(frozen=True, slots=True)
class LoyaltyRemovalForImpulseIntent:
    actor: str
    selected: tuple[ContinuousObjectIdentity, ...]
    source_ref: str

    def __post_init__(self):
        if (type(self.actor) is not str or not self.actor or type(self.source_ref) is not str or not self.source_ref
                or not isinstance(self.selected, tuple) or not self.selected
                or any(not isinstance(identity, ContinuousObjectIdentity) for identity in self.selected)
                or len({identity.object_id for identity in self.selected}) != len(self.selected)):
            raise CounterRemovalError("Loyalty removal needs a nonempty set of distinct original permanents")


class CounterRemovalHost(CounterStateHost, Protocol):
    pass


ALL_PERMANENT_COUNTERS_THEN_TOKEN_EXILE_FIELD = "all_permanents_then_token_exile_version"


def all_permanent_counters_then_token_exile_effect(source="$source"):
    return {"op": "remove_all_counters", "source": source,
            ALL_PERMANENT_COUNTERS_THEN_TOKEN_EXILE_FIELD: 1}


def validate_all_permanent_counters_then_token_exile(effect, *, resolved=False):
    if not isinstance(effect, Mapping):
        raise CounterRemovalError("The global counter and token result requires its exact instruction")
    source = effect.get("source")
    if resolved and (type(source) is not str or not source or source.startswith("$")):
        raise CounterRemovalError("The global counter and token result requires its resolving source")
    expected = all_permanent_counters_then_token_exile_effect(source if resolved else "$source")
    if effect != expected or type(effect[ALL_PERMANENT_COUNTERS_THEN_TOKEN_EXILE_FIELD]) is not int:
        raise CounterRemovalError("The global result removes permanent counters before exiling tokens")
    return source


@dataclass(frozen=True, slots=True)
class FateCleanup:
    actor: str
    source_ref: str
    reason: str

    def __post_init__(self):
        if any(type(value) is not str or not value for value in (self.actor, self.source_ref, self.reason)):
            raise CounterRemovalError("Named cleanup requires actor and source")


@dataclass(frozen=True, slots=True)
class AllPermanentCountersThenTokenExileIntent:
    actor: str
    source_ref: str
    reason: str

    def __post_init__(self):
        if any(type(value) is not str or not value for value in (self.actor, self.source_ref, self.reason)):
            raise CounterRemovalError("The global counter and token result requires its actor and source")


ALL_OPPONENT_COUNTERS_FIELD = "opponents_lose_all_counters_version"
ALL_OPPONENT_COUNTERS_CAPABILITY = "counter.removal.opponents_all_kinds"


def all_opponent_counter_removal_effect(source="$source"):
    return {"op": "remove_all_counters", "source": source, ALL_OPPONENT_COUNTERS_FIELD: 1}


def validate_all_opponent_counter_removal(effect, *, resolved=False):
    if not isinstance(effect, Mapping):
        raise CounterRemovalError("Opponent counter removal requires its exact instruction")
    source = effect.get("source")
    if resolved and (type(source) is not str or not source or source.startswith("$")):
        raise CounterRemovalError("Opponent counter removal requires its resolving source")
    expected = all_opponent_counter_removal_effect(source if resolved else "$source")
    if effect != expected or type(effect[ALL_OPPONENT_COUNTERS_FIELD]) is not int:
        raise CounterRemovalError("Opponent counter removal has one closed simultaneous scope")
    return source


@dataclass(frozen=True, slots=True)
class RemoveAllOpponentCountersIntent:
    actor: str
    source_ref: str
    reason: str

    def __post_init__(self):
        if any(type(value) is not str or not value for value in (self.actor, self.source_ref, self.reason)):
            raise CounterRemovalError("Opponent counter removal requires its original actor and source")


def commit_all_opponent_counter_removals(host, actor):
    from .counter_state import player_counter_snapshot

    active_seats = host.state.active_seats()
    if actor not in active_seats:
        raise CounterRemovalError("Opponent counter removal requires its active controller")
    changes = tuple(CounterChange("player", seat, counter, -amount)
                    for seat in active_seats if seat != actor
                    for counter, amount in player_counter_snapshot(host.state.players[seat]).items())
    try:
        return commit_counter_changes(host, plan_counter_changes(host, changes))
    except CounterStateError as exc:
        raise CounterRemovalError(str(exc)) from exc


@dataclass(frozen=True, slots=True)
class RemoveAllCountersIntent:
    actor: str
    object_ref: str
    reason: str
    source_ref: str | None = None
    counter_name: str | None = None

    def __post_init__(self) -> None:
        if any(
            type(value) is not str or not value
            for value in (self.actor, self.object_ref, self.reason)
        ):
            raise ValueError(
                "All-counter removal intents require actor, object, and reason"
            )
        if self.source_ref is not None and (
            type(self.source_ref) is not str or not self.source_ref
        ):
            raise ValueError(
                "All-counter removal intent source must be a nonempty reference"
            )
        if self.counter_name is not None:
            from .counter_names import normalized_counter_name
            if type(self.counter_name) is not str or normalized_counter_name(self.counter_name) != self.counter_name:
                raise ValueError('Named-kind removal intent requires a canonical counter name')


@dataclass(frozen=True, slots=True)
class CounterRemoval:
    object_id: str
    counter_name: str
    amount: int
    expected_zone: str = "battlefield"
    expected_logical_object_id: str | None = None

    def __post_init__(self) -> None:
        if type(self.object_id) is not str or not self.object_id:
            raise CounterRemovalError(
                "Counter removal requires permanent identity"
            )
        if type(self.counter_name) is not str:
            raise CounterRemovalError(
                "Counter removal requires a counter name"
            )
        try:
            normalized_name = normalized_counter_name(self.counter_name)
        except CounterStateError as exc:
            raise CounterRemovalError(str(exc)) from exc
        object.__setattr__(self, "counter_name", normalized_name)
        if type(self.amount) is not int or self.amount <= 0:
            raise CounterRemovalError(
                "Counter removal amounts must be positive integers"
            )
        if type(self.expected_zone) is not str or not self.expected_zone:
            raise CounterRemovalError(
                "Counter removal requires an expected zone"
            )
        if self.expected_logical_object_id is not None and (
            type(self.expected_logical_object_id) is not str
            or not self.expected_logical_object_id
        ):
            raise CounterRemovalError(
                "Counter removal logical identity must be a nonempty string"
            )

    @property
    def key(self) -> tuple[str, str]:
        return self.object_id, self.counter_name


@dataclass(frozen=True, slots=True)
class CounterRemovalPlan:
    removals: tuple[CounterRemoval, ...]
    counter_plan: CounterStatePlan

    def __post_init__(self) -> None:
        if not isinstance(self.counter_plan, CounterStatePlan):
            raise CounterRemovalError(
                "Counter-removal plan requires a typed counter plan"
            )
        if (
            type(self.removals) is not tuple
            or type(self.counter_plan.transitions) is not tuple
            or len(self.removals) != len(self.counter_plan.transitions)
        ):
            raise CounterRemovalError(
                "Counter-removal plan shape is inconsistent"
            )
        if self.removals != _canonical_removals(self.removals):
            raise CounterRemovalError("Counter-removal plan order is inconsistent")
        for removal, transition in zip(
            self.removals, self.counter_plan.transitions, strict=True
        ):
            _validate_exact_removal(removal, transition)


@dataclass(frozen=True, slots=True)
class CounterRemovalResult:
    """The exact result of one fixed removal effect.

    Effects remove as many counters as possible up to the requested amount.
    Costs and rule requirements continue to use :class:`CounterRemovalPlan`,
    whose removal is exact and fails when the full amount is unavailable.
    """

    object_id: str
    counter_name: str
    requested: int
    removed: int
    before: int
    after: int

    def __post_init__(self) -> None:
        if type(self.object_id) is not str or not self.object_id:
            raise CounterRemovalError(
                "Counter-removal results require permanent identity"
            )
        try:
            normalized_name = normalized_counter_name(self.counter_name)
        except CounterStateError as exc:
            raise CounterRemovalError(str(exc)) from exc
        object.__setattr__(self, "counter_name", normalized_name)
        if (
            type(self.requested) is not int
            or self.requested <= 0
            or type(self.removed) is not int
            or not 0 <= self.removed <= self.requested
            or type(self.before) is not int
            or type(self.after) is not int
            or self.before < 0
            or self.after < 0
            or self.before - self.after != self.removed
        ):
            raise CounterRemovalError(
                "Counter-removal result arithmetic is invalid"
            )


@dataclass(frozen=True, slots=True)
class CounterRemovalEffectPlan:
    """One preflighted fixed removal with partial-effect semantics."""

    removal: CounterRemoval
    counter_plan: CounterStatePlan

    def __post_init__(self) -> None:
        if not isinstance(self.removal, CounterRemoval):
            raise CounterRemovalError(
                "Counter-removal effects require one typed removal"
            )
        if (
            not isinstance(self.counter_plan, CounterStatePlan)
            or type(self.counter_plan.transitions) is not tuple
            or len(self.counter_plan.transitions) != 1
        ):
            raise CounterRemovalError(
                "Counter-removal effects require one typed transition"
            )
        _validate_partial_removal(
            self.removal,
            self.counter_plan.transitions[0],
        )


@dataclass(frozen=True, slots=True)
class AllCounterRemovalEffectPlan:
    """One identity-pinned removal of all kinds or one selected kind."""

    object_id: str
    expected_zone: str
    expected_logical_object_id: str
    removal_plan: CounterRemovalPlan
    counter_name: str | None = None

    def __post_init__(self) -> None:
        if type(self.object_id) is not str or not self.object_id:
            raise CounterRemovalError(
                "All-counter removal requires permanent identity"
            )
        if type(self.expected_zone) is not str or not self.expected_zone:
            raise CounterRemovalError(
                "All-counter removal requires an expected zone"
            )
        if (
            type(self.expected_logical_object_id) is not str
            or not self.expected_logical_object_id
        ):
            raise CounterRemovalError(
                "All-counter removal requires logical identity"
            )
        if not isinstance(self.removal_plan, CounterRemovalPlan):
            raise CounterRemovalError(
                "All-counter removal requires one typed removal plan"
            )
        if self.counter_name is not None:
            if type(self.counter_name) is not str:
                raise CounterRemovalError('Named-kind removal requires a canonical counter name')
            try:
                normalized = normalized_counter_name(self.counter_name)
            except CounterStateError as exc:
                raise CounterRemovalError(str(exc)) from exc
            if normalized != self.counter_name:
                raise CounterRemovalError('Named-kind removal requires a canonical counter name')
        if any(
            removal.object_id != self.object_id
            or removal.expected_zone != self.expected_zone
            or removal.expected_logical_object_id
            != self.expected_logical_object_id
            or self.counter_name is not None and removal.counter_name != self.counter_name
            for removal in self.removal_plan.removals
        ):
            raise CounterRemovalError(
                "All-counter removal plan targets are inconsistent"
            )


@dataclass(frozen=True, slots=True)
class AllCounterRemovalResult:
    object_id: str
    removed: tuple[tuple[str, int], ...]

    def __post_init__(self) -> None:
        if type(self.object_id) is not str or not self.object_id:
            raise CounterRemovalError(
                "All-counter removal results require permanent identity"
            )
        if type(self.removed) is not tuple:
            raise CounterRemovalError(
                "All-counter removal results must be canonical"
            )
        names: list[str] = []
        for entry in self.removed:
            if type(entry) is not tuple or len(entry) != 2:
                raise CounterRemovalError(
                    "All-counter removal results must be canonical"
                )
            name, amount = entry
            if type(name) is not str or type(amount) is not int or amount <= 0:
                raise CounterRemovalError(
                    "All-counter removal results must be canonical"
                )
            try:
                normalized_name = normalized_counter_name(name)
            except CounterStateError as exc:
                raise CounterRemovalError(str(exc)) from exc
            if name != normalized_name:
                raise CounterRemovalError(
                    "All-counter removal results must be canonical"
                )
            names.append(name)
        if names != sorted(names) or len(names) != len(set(names)):
            raise CounterRemovalError(
                "All-counter removal results must be canonical"
            )

    @property
    def total_removed(self) -> int:
        return sum(amount for _, amount in self.removed)


def _counter_change(removal: CounterRemoval) -> CounterChange:
    return CounterChange(
        subject_kind="permanent",
        subject_id=removal.object_id,
        counter_name=removal.counter_name,
        amount=-removal.amount,
        expected_zone=removal.expected_zone,
        expected_logical_object_id=removal.expected_logical_object_id,
    )


def _validate_exact_removal(
    removal: CounterRemoval,
    transition: CounterTransition,
) -> None:
    _validate_partial_removal(removal, transition)
    if transition.applied_delta != -removal.amount:
        raise CounterRemovalError(
            "The permanent does not have enough counters to remove"
        )


def _validate_partial_removal(
    removal: CounterRemoval,
    transition: CounterTransition,
) -> None:
    # Both costs and effects must consume the planner's bound for this
    # exact object. A short effect (CR 609.3) must exhaust its supply.
    # Counter state owns the clamp. Verify its witness before mutation,
    # including integer identity (True and 1 compare equal in Python).
    if (
        not isinstance(removal, CounterRemoval)
        or not isinstance(transition, CounterTransition)
        or transition.subject_kind != "permanent"
        or transition.subject_id != removal.object_id
        or transition.counter_name != removal.counter_name
        or type(transition.requested_delta) is not int
        or type(transition.applied_delta) is not int
        or type(transition.before) is not int
        or type(transition.after) is not int
        or transition.requested_delta != -removal.amount
        or not transition.requested_delta <= transition.applied_delta <= 0
        or transition.after < 0
        or transition.after != transition.before + transition.applied_delta
        or (
            transition.applied_delta != transition.requested_delta
            and transition.after != 0
        )
        or transition.expected_zone != removal.expected_zone
        or transition.expected_logical_object_id
        != removal.expected_logical_object_id
    ):
        raise CounterRemovalError(
            "Counter-removal effect transition is inconsistent"
        )


def _partial_result(
    removal: CounterRemoval,
    transition: CounterTransition,
) -> CounterRemovalResult:
    _validate_partial_removal(removal, transition)
    return CounterRemovalResult(
        object_id=removal.object_id,
        counter_name=removal.counter_name,
        requested=removal.amount,
        removed=-transition.applied_delta,
        before=transition.before,
        after=transition.after,
    )


def _canonical_removals(
    removals: Sequence[CounterRemoval],
) -> tuple[CounterRemoval, ...]:
    supplied = tuple(removals)
    if any(not isinstance(removal, CounterRemoval) for removal in supplied):
        raise CounterRemovalError(
            "Counter-removal plans require typed removals"
        )
    canonical = tuple(sorted(supplied, key=lambda value: value.key))
    keys = tuple(removal.key for removal in canonical)
    if len(keys) != len(set(keys)):
        raise CounterRemovalError(
            "Counter-removal plans require one request per counter kind"
        )
    return canonical


def plan_counter_removals(
    host: CounterRemovalHost,
    removals: Sequence[CounterRemoval],
) -> CounterRemovalPlan:
    """Canonicalize and preflight an exact permanent-counter removal batch."""

    canonical = _canonical_removals(removals)
    try:
        counter_plan = plan_counter_changes(
            host,
            tuple(_counter_change(removal) for removal in canonical),
        )
    except CounterStateError as exc:
        raise CounterRemovalError(str(exc)) from exc
    return CounterRemovalPlan(canonical, counter_plan)


def plan_counter_removal_effect(
    host: CounterRemovalHost,
    removal: CounterRemoval,
) -> CounterRemovalEffectPlan:
    """Preflight one fixed removal that does as much as possible."""

    if not isinstance(removal, CounterRemoval):
        raise CounterRemovalError(
            "Counter-removal effects require one typed removal"
        )
    try:
        counter_plan = plan_counter_changes(host, (_counter_change(removal),))
    except CounterStateError as exc:
        raise CounterRemovalError(str(exc)) from exc
    return CounterRemovalEffectPlan(removal, counter_plan)


def _permanent_counter_snapshot(
    host: CounterRemovalHost,
    *,
    object_id: str,
    expected_zone: str,
    expected_logical_object_id: str,
) -> tuple[tuple[str, int], ...]:
    card = host.state.cards.get(object_id)
    if card is None:
        raise CounterRemovalError(
            "Counter-removal permanent does not exist"
        )
    if (
        card.zone != expected_zone
        or card.logical_object_id != expected_logical_object_id
    ):
        raise CounterRemovalError(
            "Counter-removal permanent changed identity or zone"
        )
    raw_counters = card.counters
    if not isinstance(raw_counters, Mapping):
        raise CounterRemovalError(
            "Permanent counter state must be a mapping"
        )
    counters: dict[str, int] = {}
    for raw_name, raw_amount in raw_counters.items():
        try:
            name = normalized_counter_name(raw_name)
        except CounterStateError as exc:
            raise CounterRemovalError(str(exc)) from exc
        if name in counters:
            raise CounterRemovalError(
                "Permanent counter names must remain unique after normalization"
            )
        if type(raw_amount) is not int or raw_amount < 0:
            raise CounterRemovalError(
                "Permanent counter amounts must be nonnegative integers"
            )
        if raw_amount:
            from .semantic_runtime.counter_permissions import removal_prohibited
            if removal_prohibited(host, card, name):
                continue
            counters[name] = raw_amount
    return tuple(sorted(counters.items()))


def plan_all_counter_removal_effect(
    host: CounterRemovalHost,
    *,
    object_id: str,
    expected_zone: str = "battlefield",
    expected_logical_object_id: str,
    counter_name: str | None = None,
) -> AllCounterRemovalEffectPlan:
    """Snapshot and preflight every positive counter on one permanent."""

    counters = _permanent_counter_snapshot(
        host,
        object_id=object_id,
        expected_zone=expected_zone,
        expected_logical_object_id=expected_logical_object_id,
    )
    if counter_name is not None:
        if type(counter_name) is not str:
            raise CounterRemovalError('Named-kind removal requires a canonical counter name')
        try:
            normalized = normalized_counter_name(counter_name)
        except CounterStateError as exc:
            raise CounterRemovalError(str(exc)) from exc
        if normalized != counter_name:
            raise CounterRemovalError('Named-kind removal requires a canonical counter name')
        counters = tuple(row for row in counters if row[0] == counter_name)
    removal_plan = plan_counter_removals(
        host,
        tuple(
            CounterRemoval(
                object_id=object_id,
                counter_name=name,
                amount=amount,
                expected_zone=expected_zone,
                expected_logical_object_id=expected_logical_object_id,
            )
            for name, amount in counters
        ),
    )
    return AllCounterRemovalEffectPlan(
        object_id=object_id,
        expected_zone=expected_zone,
        expected_logical_object_id=expected_logical_object_id,
        removal_plan=removal_plan,
        counter_name=counter_name,
    )


def _commit_removal_counter_plan(
    host: CounterRemovalHost, plan: CounterStatePlan, *, actor: str | None = None,
) -> tuple[CounterTransition, ...]:
    from .counter_removal_events import capture_counter_removal_events, dispatch_counter_removal_events
    try:
        transitions = commit_counter_changes(host, plan)
    except CounterStateError as exc:
        raise CounterRemovalError(str(exc)) from exc
    events = capture_counter_removal_events(host, transitions)
    dispatch_counter_removal_events(host, events)
    has_last_time = any(value.counter_name == "time" and value.before > 0 and value.after == 0 for value in transitions)
    has_exile_time = any(
        value.subject_kind == "permanent"
        and value.counter_name == "time"
        and value.applied_delta < 0
        and value.expected_zone == "exile"
        for value in transitions
    )
    if has_last_time or has_exile_time:
        from .trigger_processing import enqueue_trigger_batch
        extra_triggers = []
        if has_last_time:
            from .suspend import suspend_last_counter_trigger_items
            extra_triggers.extend(suspend_last_counter_trigger_items(host, transitions))
        if has_exile_time:
            from .semantic_runtime.p2_tokens_counters_07_runtime import exile_time_counter_removed_trigger_items
            extra_triggers.extend(
                exile_time_counter_removed_trigger_items(host, transitions, removing_player=actor)
            )
        if extra_triggers:
            enqueue_trigger_batch(host, tuple(extra_triggers))
    return transitions


def commit_counter_removals(
    host: CounterRemovalHost,
    plan: CounterRemovalPlan,
) -> tuple[CounterTransition, ...]:
    """Commit an exact preflighted removal batch through counter state."""

    validate_counter_removal_plan(host, plan)
    return _commit_removal_counter_plan(host, plan.counter_plan)


def entry_counter_objects(host, placing_player: str) -> frozenset[str]:
    """Intersect the entry ability and the spell or ability causing entry."""
    from .rules.influence_snapshot import EffectCause, in_scope, influence_snapshot

    snapshot = influence_snapshot(host.state)
    if snapshot is None:
        local = cause_scope = None
    else:
        local = snapshot.scope(placing_player)
        cause = EffectCause.read(host.state, placing_player, None, (), None, host=host)
        cause_scope = snapshot.scope(cause.controller, cause.origin)
    return frozenset(
        card.object_id for card in host.state.cards.values()
        if card.zone == "battlefield" and not card.phased_out
        and in_scope(card, local) and in_scope(card, cause_scope)
    )


def snapshot_all_permanent_counter_removals(host: CounterRemovalHost, *, objects=None) -> tuple[CounterRemoval, ...]:
    return tuple(
        CounterRemoval(card.object_id, name, count, expected_logical_object_id=card.logical_object_id)
        for card in host.state.cards.values() if card.zone == "battlefield" and not card.phased_out
        if objects is None or card.object_id in objects
        for name, count in _permanent_counter_snapshot(
            host, object_id=card.object_id, expected_zone="battlefield", expected_logical_object_id=card.logical_object_id,
        )
    )
def commit_all_permanent_counter_removals(
    host: CounterRemovalHost, *, captured: tuple[CounterRemoval, ...] | None = None, objects=None,
    counter_name: str | None = None,
) -> tuple[AllCounterRemovalResult, ...]:
    removals = snapshot_all_permanent_counter_removals(host, objects=objects)
    if counter_name is not None:
        removals = tuple(row for row in removals if row.counter_name == counter_name)
    if captured is not None and tuple(sorted(removals, key=lambda row: row.key)) != captured:
        raise CounterRemovalError("The captured entry counter inventory changed before commit")
    if not removals:
        return ()
    return _all_counter_removal_results(commit_counter_removals(host, plan_counter_removals(host, removals)))


def _all_counter_removal_results(transitions):
    by_permanent: dict[str, list[tuple[str, int]]] = {}
    for transition in transitions:
        if transition.applied_delta:
            by_permanent.setdefault(transition.subject_id, []).append(
                (transition.counter_name, -transition.applied_delta),
            )
    return tuple(AllCounterRemovalResult(object_id, tuple(removed))
                 for object_id, removed in by_permanent.items())


def commit_entry_counter_transfer(host, prepared_entries):
    from .errors import GameRuleError
    from .replacement.counted_entry_counters import (
        ENTRY_COUNTER_TRANSFER_RESULT, ChosenTransferEntryCounters, entry_counter_transfer_receipt,
    )

    selected = [(plan, plan.event.payload[ENTRY_COUNTER_TRANSFER_RESULT]) for plan in prepared_entries
                if ENTRY_COUNTER_TRANSFER_RESULT in plan.event.payload]
    if not selected:
        return
    try:
        receipts = tuple((plan, entry_counter_transfer_receipt(data)) for plan, data in selected)
        chosen = any(isinstance(receipt, ChosenTransferEntryCounters) for _, receipt in receipts)
        if not chosen and len(receipts) != 1:
            raise CounterRemovalError("A simultaneous entry can consume its shared counter inventory only once")
        for plan, receipt in receipts:
            _validate_entry_counter_transfer_authority(plan, receipt, chosen=chosen)
        if chosen:
            results, sources = _commit_chosen_counter_transfers(host, tuple(receipt for _, receipt in receipts))
        else:
            _, operation = receipts[0]
            results = commit_all_permanent_counter_removals(
                host, captured=operation.removals, objects=entry_counter_objects(host, operation.placing_player),
            )
            sources = {result.object_id: operation for result in results}
    except ValueError as exc:
        raise GameRuleError(str(exc)) from exc
    for result in results:
        operation = sources[result.object_id]
        host._record_all_removed_counters(
            result, host.state.cards[result.object_id],
            actor=operation.placing_player, source_ref=operation.source_ref,
        )


def _validate_entry_counter_transfer_authority(plan, receipt, *, chosen):
    from .replacement.counted_entry_counters import ChosenTransferEntryCounters

    matching = []
    for effect in plan.effects:
        if effect.effect_id not in plan.event.applied_effects or len(effect.operations) != 1:
            continue
        original = effect.operations[0]
        if not chosen:
            if original == receipt:
                matching.append(effect)
            continue
        if (type(original) is type(receipt) and original.source_ref == receipt.source_ref
                and original.placing_player == receipt.placing_player and set(receipt.removals) <= set(original.removals)
                and (not isinstance(receipt, ChosenTransferEntryCounters)
                     or set(receipt.candidates) <= set(original.candidates))):
            matching.append(effect)
    if (len(matching) != 1 or plan.event.affected_object is None
            or plan.event.affected_object.object_id != plan.object_id
            or receipt.source_ref != plan.event.payload.get("object_ref")
            or receipt.placing_player != plan.destination_controller):
        raise CounterRemovalError("Entry counter transfer lost its original replacement authority")


def _commit_chosen_counter_transfers(host, receipts):
    from .replacement.counted_entry_counters import ChosenTransferEntryCounters

    sources = {}
    removals = []
    selected_objects = set()
    for receipt in receipts:
        objects = {row.object_id for row in receipt.removals}
        if objects.intersection(sources):
            raise CounterRemovalError("One permanent's counters cannot be removed twice in a batch")
        sources.update({object_id: receipt for object_id in objects})
        removals.extend(receipt.removals)
        reachable = entry_counter_objects(host, receipt.placing_player)
        if isinstance(receipt, ChosenTransferEntryCounters):
            selected = {object_id for _, object_id in receipt.candidates}
            if not selected <= reachable:
                raise CounterRemovalError("Entry counter selection left influence range")
            selected_objects.update(selected)
        else:
            selected_objects.update(reachable)
        if not objects <= reachable:
            raise CounterRemovalError("Entry counter inventory left influence range")
    captured = tuple(sorted(removals, key=lambda row: row.key))
    current = tuple(sorted(
        snapshot_all_permanent_counter_removals(host, objects=selected_objects),
        key=lambda row: row.key,
    ))
    if current != captured:
        raise CounterRemovalError("The selected entry counter inventory changed before commit")
    results = _all_counter_removal_results(commit_counter_removals(host, plan_counter_removals(host, captured)))
    return results, sources


def validate_counter_removal_plan(
    host: CounterRemovalHost,
    plan: CounterRemovalPlan,
) -> None:
    """Fail before mutation when an exact removal plan became stale."""

    if not isinstance(plan, CounterRemovalPlan):
        raise CounterRemovalError(
            "Counter-removal validation requires a typed plan"
        )
    for removal, transition in zip(
        plan.removals,
        plan.counter_plan.transitions,
        strict=True,
    ):
        _validate_exact_removal(removal, transition)
    try:
        validate_counter_changes(host, plan.counter_plan)
    except CounterStateError as exc:
        raise CounterRemovalError(str(exc)) from exc


def validate_counter_removal_effect_plan(
    host: CounterRemovalHost,
    plan: CounterRemovalEffectPlan,
) -> None:
    """Fail before mutation when a fixed removal effect became stale."""

    if not isinstance(plan, CounterRemovalEffectPlan):
        raise CounterRemovalError(
            "Counter-removal effect validation requires a typed plan"
        )
    _validate_partial_removal(plan.removal, plan.counter_plan.transitions[0])
    try:
        validate_counter_changes(host, plan.counter_plan)
    except CounterStateError as exc:
        raise CounterRemovalError(str(exc)) from exc


def commit_counter_removal_effect(
    host: CounterRemovalHost,
    plan: CounterRemovalEffectPlan,
    *,
    actor: str | None = None,
) -> CounterRemovalResult:
    """Commit one preflighted fixed removal through counter state."""

    validate_counter_removal_effect_plan(host, plan)
    transitions = _commit_removal_counter_plan(host, plan.counter_plan, actor=actor)
    if len(transitions) != 1:
        raise CounterRemovalError(
            "Counter-removal effect committed an invalid transition shape"
        )
    return _partial_result(plan.removal, transitions[0])


def validate_all_counter_removal_effect_plan(
    host: CounterRemovalHost,
    plan: AllCounterRemovalEffectPlan,
) -> None:
    if not isinstance(plan, AllCounterRemovalEffectPlan):
        raise CounterRemovalError(
            "All-counter removal validation requires a typed plan"
        )
    current = _permanent_counter_snapshot(
        host,
        object_id=plan.object_id,
        expected_zone=plan.expected_zone,
        expected_logical_object_id=plan.expected_logical_object_id,
    )
    if plan.counter_name is not None:
        current = tuple(row for row in current if row[0] == plan.counter_name)
    planned = tuple(
        (removal.counter_name, removal.amount)
        for removal in plan.removal_plan.removals
    )
    if current != planned:
        raise CounterRemovalError(
            "All-counter removal plan became stale"
        )
    validate_counter_removal_plan(host, plan.removal_plan)


def commit_all_counter_removal_effect(
    host: CounterRemovalHost,
    plan: AllCounterRemovalEffectPlan,
) -> AllCounterRemovalResult:
    validate_all_counter_removal_effect_plan(host, plan)
    transitions = commit_counter_removals(host, plan.removal_plan)
    return AllCounterRemovalResult(
        object_id=plan.object_id,
        removed=tuple(
            (transition.counter_name, -transition.applied_delta)
            for transition in transitions
            if transition.applied_delta
        ),
    )


__all__ = [
    "RemoveAllCountersIntent",
    "AllCounterRemovalEffectPlan",
    "AllCounterRemovalResult",
    "commit_all_counter_removal_effect",
    "commit_counter_removal_effect",
    "commit_counter_removals",
    "CounterRemoval",
    "CounterRemovalEffectPlan",
    "CounterRemovalError",
    "CounterRemovalHost",
    "CounterRemovalPlan",
    "CounterRemovalResult",
    "plan_all_counter_removal_effect",
    "plan_counter_removal_effect",
    "plan_counter_removals",
    "validate_all_counter_removal_effect_plan",
    "validate_counter_removal_effect_plan",
    "validate_counter_removal_plan",
]
