from __future__ import annotations

from dataclasses import dataclass, replace
from enum import Enum
from typing import Any, Mapping, Protocol, Sequence

from .ordered_incarnation_exclusion import OrderedIncarnationExclusion
from .counter_state import (
    CounterChange,
    CounterStateError,
    CounterStatePlan,
    apply_counter_changes,
    plan_counter_changes,
    validate_counter_changes,
)
from .regeneration import (
    apply_regeneration_replacement,
    RegenerationError,
    RegenerationSource,
    validate_regeneration_replacement,
)
from .replacement.immutable import (
    FrozenMap,
    freeze_value,
    ImmutableValueError,
    thaw_value,
)
from .zone_trigger_events import ZoneTransitionKind
from .semantic_runtime.zone_replacement_model import PreparedZoneChange


class DestructionError(ValueError):
    """A destruction proposal is malformed, unsupported, or stale."""


class DestructionCause(str, Enum):
    EFFECT = "effect"
    STATE_BASED_ACTION = "state_based_action"


class DestructionDisposition(str, Enum):
    DESTROY = "destroy"
    INDESTRUCTIBLE = "indestructible"
    REGENERATION = "regeneration"
    SHIELD_COUNTER = "shield_counter"
    UMBRA_ARMOR = "umbra_armor"


class DestructionHost(Protocol):
    state: Any

    def _resolve_object(
        self,
        actor: str,
        ref: str,
        *,
        zones: set[str] | None = None,
    ) -> Any: ...

    def _effective_card_data(self, card: Any) -> Mapping[str, Any]: ...

    def _remove_object_from_combat(
        self,
        card: Any,
        *,
        reason: str,
    ) -> bool: ...

    def move_card(
        self,
        object_id: str,
        destination: str,
        *,
        reason: str,
        log: bool,
        semantic_events: bool,
        replacement_selections: Sequence[str | Mapping[str, Any]],
    ) -> Any: ...

    def _move_cards_simultaneously(
        self,
        changes: Sequence[tuple[str, str]],
        *,
        reason: str,
        log: bool = False,
        replacement_selections: Sequence[
            str | None | Mapping[str, Any]
        ] = (),
        transition_kinds: Mapping[str, ZoneTransitionKind] | None = None,
    ) -> list[Any]: ...

    def _log(
        self,
        actor: str | None,
        code: str,
        summary: str,
        details: Mapping[str, Any] | None = None,
        *,
        importance: int = 1,
        changed_objects: Sequence[str] = (),
        changed_players: Sequence[str] = (),
    ) -> None: ...


@dataclass(frozen=True, slots=True)
class DestructionRequest:
    object_id: str
    logical_object_id: str

    def __post_init__(self) -> None:
        if not all(
            isinstance(value, str) and value
            for value in (self.object_id, self.logical_object_id)
        ):
            raise DestructionError(
                "Destruction requests require physical and logical identity"
            )


@dataclass(frozen=True, slots=True)
class DestructionEntry:
    object_id: str
    object_ref: str
    logical_object_id: str
    controller: str
    disposition: DestructionDisposition
    indestructible: bool
    shield_counters: int
    regeneration_shields: int
    static_source: RegenerationSource | None = None

    def __post_init__(self) -> None:
        if not all(
            isinstance(value, str) and value
            for value in (
                self.object_id,
                self.object_ref,
                self.logical_object_id,
                self.controller,
            )
        ):
            raise DestructionError(
                "Destruction entries require complete object identity"
            )
        if not isinstance(self.disposition, DestructionDisposition):
            raise DestructionError("Destruction disposition must be typed")
        if self.static_source is not None and (
            not isinstance(self.static_source, RegenerationSource)
            or self.static_source.prohibits
            or self.disposition is not DestructionDisposition.REGENERATION
            or self.static_source.recipient.object_id != self.object_id
            or self.static_source.recipient.logical_object_id != self.logical_object_id
        ):
            raise DestructionError("Invalid static regeneration snapshot")
        if type(self.indestructible) is not bool:
            raise DestructionError(
                "Destruction indestructible snapshot must be a boolean"
            )
        if type(self.shield_counters) is not int or self.shield_counters < 0:
            raise DestructionError(
                "Destruction shield snapshot must be a nonnegative integer"
            )
        if (
            type(self.regeneration_shields) is not int
            or self.regeneration_shields < 0
        ):
            raise DestructionError(
                "Regeneration shield snapshot must be a nonnegative integer"
            )


@dataclass(frozen=True, slots=True)
class DestructionPlan:
    cause: DestructionCause
    actor: str | None
    reason: str
    entries: tuple[DestructionEntry, ...]
    shield_counter_plan: CounterStatePlan
    regeneration_prohibited: bool = False
    destruction_event_order: tuple[str, ...] = ()
    replacement_selections: tuple[str | FrozenMap, ...] = ()
    requested_object_ids: tuple[str, ...] = ()
    replacement_subjects: tuple[object, ...] = ()
    umbra_protections: tuple[object, ...] = ()
    destruction_replacement_selections: tuple[str | FrozenMap, ...] = ()
    damage_clear_object_ids: tuple[str, ...] = ()
    # An omitted order sorts all casualties together, including added Auras.
    # An explicit order gives the surviving original requests precedence.
    supplied_event_order: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.cause, DestructionCause):
            raise DestructionError("Destruction cause must be typed")
        if not isinstance(self.reason, str) or not self.reason:
            raise DestructionError("Destruction requires a nonempty reason")
        if type(self.regeneration_prohibited) is not bool:
            raise DestructionError(
                "Destruction regeneration prohibition must be boolean"
            )
        if self.cause is DestructionCause.EFFECT:
            if not isinstance(self.actor, str) or not self.actor:
                raise DestructionError("Effect destruction requires an actor")
        else:
            if self.actor is not None:
                raise DestructionError("State-based destruction has no actor")
            if self.regeneration_prohibited:
                raise DestructionError(
                    "State-based destruction cannot prohibit regeneration"
                )
        if not isinstance(self.entries, tuple) or any(
            not isinstance(entry, DestructionEntry) for entry in self.entries
        ):
            raise DestructionError("Destruction plans require typed entries")
        object_ids = tuple(entry.object_id for entry in self.entries)
        if object_ids != tuple(sorted(object_ids)):
            raise DestructionError(
                "Destruction plan entries must be canonically ordered"
            )
        if len(object_ids) != len(set(object_ids)):
            raise DestructionError(
                "A permanent may be destroyed only once per batch"
            )
        if not self.replacement_subjects and any(
            entry.static_source is not None
            or entry.disposition
            is not _destruction_disposition(
                cause=self.cause,
                indestructible=entry.indestructible,
                shield_counters=entry.shield_counters,
                regeneration_shields=entry.regeneration_shields,
                regeneration_prohibited=self.regeneration_prohibited,
            )
            for entry in self.entries
        ):
            raise DestructionError(
                "Destruction entry disposition contradicts its snapshot"
            )
        if not self.replacement_subjects and self.cause is DestructionCause.EFFECT and not self.regeneration_prohibited and any(
            not entry.indestructible
            and entry.shield_counters
            and entry.regeneration_shields
            for entry in self.entries
        ):
            raise DestructionError(
                "Competing shield-counter and regeneration replacements "
                "require an unsupported affected-player choice"
            )
        if not isinstance(self.shield_counter_plan, CounterStatePlan):
            raise DestructionError(
                "Destruction shield changes require a typed counter plan"
            )
        if not isinstance(self.supplied_event_order, tuple) or (
            self.supplied_event_order and self.supplied_event_order != self.requested_object_ids
        ):
            raise DestructionError("Supplied destruction order must match the original requests")
        if self.replacement_subjects:
            from .destruction_replacement_options import DestructionReplacementSubject
            from .umbra_armor_model import UmbraArmorProtection
            if (not isinstance(self.replacement_subjects, tuple)
                    or any(not isinstance(value, DestructionReplacementSubject) for value in self.replacement_subjects)
                    or len({value.object_id for value in self.replacement_subjects}) != len(self.replacement_subjects)
                    or not self.requested_object_ids
                    or not set(self.requested_object_ids).issubset({value.object_id for value in self.replacement_subjects})
                    or any(not isinstance(value, UmbraArmorProtection) for value in self.umbra_protections)
                    or not set(self.damage_clear_object_ids).issubset({entry.object_id for entry in self.entries})):
                raise DestructionError("Destruction replacement plan fields are malformed")
        expected_shields = {
            entry.object_id: entry
            for entry in self.entries
            if entry.disposition is DestructionDisposition.SHIELD_COUNTER
        }
        transitions = self.shield_counter_plan.transitions
        if len(transitions) != len(expected_shields):
            raise DestructionError(
                "Destruction shield plan does not match its entries"
            )
        for transition in transitions:
            entry = expected_shields.get(transition.subject_id)
            if (
                entry is None
                or transition.subject_kind != "permanent"
                or transition.counter_name != "shield"
                or transition.requested_delta != -1
                or transition.applied_delta != -1
                or transition.before != entry.shield_counters
                or transition.after != entry.shield_counters - 1
                or transition.expected_zone != "battlefield"
                or transition.expected_logical_object_id
                != entry.logical_object_id
            ):
                raise DestructionError(
                    "Destruction shield transition is malformed"
                )
        if not isinstance(self.replacement_selections, tuple):
            raise DestructionError(
                "Destruction replacement selections must be immutable"
            )
        order = tuple(self.destruction_event_order)
        if any(type(value) is not str or not value for value in order):
            raise DestructionError(
                "Destruction event order requires object identities"
            )
        destroyed = self.destroyed_object_ids
        if order and (
            len(order) != len(set(order)) or set(order) != set(destroyed)
        ):
            raise DestructionError(
                "Destruction event order must cover each destroyed object once"
            )
        selections = _canonical_selections(self.replacement_selections)
        # A previously offered static replacement must never fall through to
        # destination processing when its provider disappears. A single event
        # can return a bare effect ID without a destroy: event binding.
        if selections:
            from .destruction_replacement_options import REGENERATION_CHOICE_MARKER
            prefixes = tuple(entry.logical_object_id + REGENERATION_CHOICE_MARKER
                             for entry in self.entries)
            for selection in selections:
                effect = selection if isinstance(selection, str) else selection.get("effect_id")
                if isinstance(effect, str) and effect.startswith(prefixes):
                    raise DestructionError("Static regeneration selection is stale")
        object.__setattr__(self, "destruction_event_order", order)
        object.__setattr__(self, "replacement_selections", selections)

    @property
    def destroyed_object_ids(self) -> tuple[str, ...]:
        return tuple(
            entry.object_id
            for entry in self.entries
            if entry.disposition is DestructionDisposition.DESTROY
        )


@dataclass(frozen=True, slots=True)
class DestructionResult:
    destroyed_object_ids: tuple[str, ...]
    shielded_object_ids: tuple[str, ...]
    regenerated_object_ids: tuple[str, ...]
    indestructible_object_ids: tuple[str, ...]
    died_object_ids: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        groups = (
            self.destroyed_object_ids,
            self.shielded_object_ids,
            self.regenerated_object_ids,
            self.indestructible_object_ids,
        )
        if any(
            not isinstance(group, tuple)
            or any(not isinstance(value, str) or not value for value in group)
            for group in groups
        ):
            raise DestructionError(
                "Destruction results require immutable object identities"
            )
        combined = tuple(value for group in groups for value in group)
        if len(combined) != len(set(combined)):
            raise DestructionError(
                "Destruction result dispositions must be disjoint"
            )
        if any(group != tuple(sorted(group)) for group in groups):
            raise DestructionError(
                "Destruction result identities must be canonically ordered"
            )
        if (not isinstance(self.died_object_ids, tuple)
                or any(type(value) is not str or not value for value in self.died_object_ids)
                or not set(self.died_object_ids).issubset(self.destroyed_object_ids)
                or self.died_object_ids != tuple(sorted(set(self.died_object_ids)))):
            raise DestructionError("Graveyard outcomes require distinct committed destruction identities")


def request_for_card(card: Any) -> DestructionRequest:
    return DestructionRequest(
        object_id=getattr(card, "object_id", None),
        logical_object_id=getattr(card, "logical_object_id", None),
    )


def _destruction_disposition(
    *,
    cause: DestructionCause,
    indestructible: bool,
    shield_counters: int,
    regeneration_shields: int = 0,
    regeneration_prohibited: bool = False,
) -> DestructionDisposition:
    if not isinstance(cause, DestructionCause):
        raise DestructionError("Destruction cause must be typed")
    if type(indestructible) is not bool:
        raise DestructionError(
            "Destruction Indestructible state must be a boolean"
        )
    if type(shield_counters) is not int or shield_counters < 0:
        raise DestructionError(
            "Destruction shield count must be a nonnegative integer"
        )
    if type(regeneration_shields) is not int or regeneration_shields < 0:
        raise DestructionError(
            "Regeneration shield count must be a nonnegative integer"
        )
    if type(regeneration_prohibited) is not bool:
        raise DestructionError(
            "Destruction regeneration prohibition must be boolean"
        )
    if indestructible:
        return DestructionDisposition.INDESTRUCTIBLE
    if regeneration_shields and not regeneration_prohibited:
        return DestructionDisposition.REGENERATION
    if cause is DestructionCause.EFFECT and shield_counters:
        return DestructionDisposition.SHIELD_COUNTER
    return DestructionDisposition.DESTROY


def _canonical_selections(
    values: Sequence[str | Mapping[str, Any]],
) -> tuple[str | FrozenMap, ...]:
    result: list[str | FrozenMap] = []
    for value in values:
        if isinstance(value, str):
            if not value:
                raise DestructionError(
                    "Destruction replacement selections must be nonempty"
                )
            result.append(value)
            continue
        if not isinstance(value, Mapping):
            raise DestructionError(
                "Destruction replacement selections must be strings or objects"
            )
        try:
            frozen = freeze_value(value, field="replacement selection")
        except ImmutableValueError as exc:
            raise DestructionError(str(exc)) from exc
        if not isinstance(frozen, FrozenMap):
            raise DestructionError("Replacement selection did not freeze")
        result.append(frozen)
    return tuple(result)


def _uses_effect_replacement_stages(host: DestructionHost, cause: DestructionCause) -> bool:
    return (
        cause is DestructionCause.EFFECT
        and getattr(host.state, "effect_destruction_replacement_version", None) == 1
    )


def _bound_destruction_selection(selection):
    from .destruction_replacement_options import DESTRUCTION_EVENT_ID_PREFIX

    event_id = selection.get("event_id") if isinstance(selection, Mapping) else None
    return isinstance(event_id, str) and event_id.startswith(DESTRUCTION_EVENT_ID_PREFIX)


def _split_effect_replacement_selections(selections):
    if not isinstance(selections, (list, tuple)):
        raise DestructionError("Destruction replacement selections must be a list")
    pending_destruction = []
    destination = []
    for selection in _canonical_selections(selections):
        event_id = selection.get("event_id") if isinstance(selection, Mapping) else None
        bound_destruction = _bound_destruction_selection(selection)
        if destination and bound_destruction:
            raise DestructionError("Destruction selections must precede destination selections")
        if destination or (event_id is not None and not bound_destruction):
            destination.append(selection)
        else:
            pending_destruction.append(selection)
    return tuple(pending_destruction), tuple(destination)


def _prepare_destruction_replacement_stages(host, requests, *, replacement_selections, **options):
    from .destruction_replacement_adapter import prepare_destruction_replacement_if_needed
    from .replacement.ordering import ReplacementChoiceRequired

    if not _uses_effect_replacement_stages(host, options["cause"]):
        return (
            prepare_destruction_replacement_if_needed(
                host, requests, replacement_selections=replacement_selections, **options
            ),
            replacement_selections,
        )
    destruction, destination = _split_effect_replacement_selections(replacement_selections)
    try:
        replaced = prepare_destruction_replacement_if_needed(
            host, requests, replacement_selections=destruction, require_all_selections=False, **options
        )
    except ReplacementChoiceRequired as exc:
        if destination:
            raise DestructionError("Destruction choices changed before destination resume") from exc
        raise
    # Unbound IDs can serve either stage. The destruction planner consumes
    # only selections for its actual pending choices.
    remaining = destruction if replaced is None else replaced.replacement_selections
    if any(_bound_destruction_selection(selection) for selection in remaining):
        raise DestructionError("Destruction selections no longer have applicable replacements")
    destination = (*remaining, *destination)
    return (replace(replaced, replacement_selections=destination) if replaced is not None else None), destination


def prepare_destructions(
    host: DestructionHost,
    requests: Sequence[DestructionRequest],
    *,
    cause: DestructionCause,
    actor: str | None,
    reason: str,
    regeneration_prohibited: bool = False,
    event_order: Sequence[str] = (),
    replacement_selections: Sequence[str | Mapping[str, Any]] = (),
) -> DestructionPlan:
    """Snapshot one simultaneous destruction family before any mutation."""

    if not isinstance(cause, DestructionCause):
        raise DestructionError("Destruction cause must be typed")
    if not isinstance(reason, str) or not reason:
        raise DestructionError("Destruction requires a nonempty reason")
    if type(regeneration_prohibited) is not bool:
        raise DestructionError(
            "Destruction regeneration prohibition must be boolean"
        )
    if cause is DestructionCause.EFFECT and (
        not isinstance(actor, str) or not actor
    ):
        raise DestructionError("Effect destruction requires an actor")
    if cause is DestructionCause.STATE_BASED_ACTION and actor is not None:
        raise DestructionError("State-based destruction has no actor")
    if cause is DestructionCause.STATE_BASED_ACTION and regeneration_prohibited:
        raise DestructionError("State-based destruction cannot prohibit regeneration")

    supplied_requests = tuple(requests)
    if any(
        not isinstance(request, DestructionRequest)
        for request in supplied_requests
    ):
        raise DestructionError("Destruction plans require typed requests")
    canonical_requests = tuple(
        sorted(supplied_requests, key=lambda request: request.object_id)
    )
    object_ids = tuple(request.object_id for request in canonical_requests)
    if len(object_ids) != len(set(object_ids)):
        raise DestructionError("A permanent may be destroyed only once per batch")

    # Reuse each effective snapshot for branch selection and plan construction.
    subject_cache = {}
    replaced, destination_selections = _prepare_destruction_replacement_stages(
        host, canonical_requests, cause=cause, actor=actor, reason=reason,
        regeneration_prohibited=regeneration_prohibited, event_order=event_order,
        subject_cache=subject_cache,
        replacement_selections=replacement_selections,
    )
    if replaced is not None:
        return replaced

    entries: list[DestructionEntry] = []
    shield_changes: list[CounterChange] = []
    from .destruction_replacement_adapter import legacy_destruction_entry
    for request in canonical_requests:
        entry = legacy_destruction_entry(
            host, request, cause=cause, regeneration_prohibited=regeneration_prohibited,
            subject=subject_cache[request.object_id],
        )
        if entry.disposition is DestructionDisposition.SHIELD_COUNTER:
            shield_changes.append(CounterChange("permanent", entry.object_id, "shield", -1,
                                                "battlefield", entry.logical_object_id))
        entries.append(entry)

    if not isinstance(destination_selections, (list, tuple)):
        raise DestructionError(
            "Destruction replacement selections must be a list"
        )
    selections = _canonical_selections(destination_selections)
    supplied_order = tuple(event_order)
    if any(type(value) is not str or not value for value in supplied_order):
        raise DestructionError(
            "Destruction event order requires object identities"
        )
    if supplied_order and (
        len(supplied_order) != len(set(supplied_order))
        or set(supplied_order) != set(object_ids)
    ):
        raise DestructionError(
            "Destruction event order must cover each requested object once"
        )
    destroyed_set = {
        entry.object_id
        for entry in entries
        if entry.disposition is DestructionDisposition.DESTROY
    }
    destruction_order = tuple(
        value for value in supplied_order if value in destroyed_set
    )
    try:
        shield_plan = plan_counter_changes(host, shield_changes)
    except CounterStateError as exc:
        raise DestructionError(str(exc)) from exc
    return DestructionPlan(
        cause=cause,
        actor=actor,
        reason=reason,
        entries=tuple(entries),
        shield_counter_plan=shield_plan,
        regeneration_prohibited=regeneration_prohibited,
        destruction_event_order=destruction_order,
        replacement_selections=selections,
    )


def validate_destruction_plan(
    host: DestructionHost,
    plan: DestructionPlan,
) -> None:
    if not isinstance(plan, DestructionPlan):
        raise DestructionError("Destruction commits require a typed plan")
    if plan.replacement_subjects:
        selections = plan.destruction_replacement_selections
        if _uses_effect_replacement_stages(host, plan.cause):
            selections = (*selections, *plan.replacement_selections)
        from .replacement.ordering import ReplacementChoiceRequired

        # A commit can only validate a completed decision. Loss of a ban or
        # arrival of a provider can introduce a new choice at reconstruction.
        # Never suspend a partially committed action on that new choice.
        try:
            current = prepare_destructions(
                host, tuple(DestructionRequest(object_id, next(subject.logical_object_id
                            for subject in plan.replacement_subjects if subject.object_id == object_id))
                            for object_id in plan.requested_object_ids),
                cause=plan.cause, actor=plan.actor, reason=plan.reason,
                regeneration_prohibited=plan.regeneration_prohibited,
                event_order=plan.supplied_event_order,
                replacement_selections=selections,
            )
        except (ReplacementChoiceRequired, DestructionError) as exc:
            raise DestructionError(f"Destruction replacement plan is stale: {exc}") from exc
        if current != plan:
            raise DestructionError("Destruction replacement plan is stale")
        return
    from .destruction_replacement_adapter import legacy_destruction_entry
    for entry in plan.entries:
        card = host.state.cards.get(entry.object_id)
        if (
            card is None
            or card.zone != "battlefield"
            or bool(card.phased_out)
            or card.logical_object_id != entry.logical_object_id
        ):
            raise DestructionError("Destruction plan is stale")
        try:
            current_entry = legacy_destruction_entry(
                host, request_for_card(card), cause=plan.cause,
                regeneration_prohibited=plan.regeneration_prohibited,
            )
        except DestructionError as exc:
            raise DestructionError(f"Destruction plan is stale: {exc}") from exc
        if current_entry != entry:
            raise DestructionError("Destruction plan is stale")
    try:
        validate_counter_changes(host, plan.shield_counter_plan)
    except CounterStateError as exc:
        raise DestructionError(str(exc)) from exc


def _canonical_companion_changes(
    plan: DestructionPlan,
    changes: Sequence[tuple[str, str]],
) -> tuple[tuple[str, str], ...]:
    result: list[tuple[str, str]] = []
    seen: dict[str, str] = {}
    for change in changes:
        if (
            not isinstance(change, tuple)
            or len(change) != 2
            or not all(isinstance(value, str) and value for value in change)
        ):
            raise DestructionError(
                "Companion zone changes require object and destination"
            )
        object_id, destination = change
        previous = seen.get(object_id)
        if previous is not None:
            if previous != destination:
                raise DestructionError(
                    "Companion zone changes conflict for one object"
                )
            continue
        seen[object_id] = destination
        result.append(change)
    destroyed = set(plan.destroyed_object_ids)
    if destroyed.intersection(seen):
        raise DestructionError(
            "A destruction move cannot also be a companion zone change"
        )
    return tuple(result)


def _commit_destruction_moves(host, plan, changes, transition_kinds, prepared_replacements, ordered_arrivals):
    from .damage_results import clear_damage_for_permanents

    staged = _uses_effect_replacement_stages(host, plan.cause)
    if staged and not changes and plan.replacement_selections:
        raise DestructionError("Destination selections no longer have a destruction move")
    damage_clears = tuple(
        (entry.object_id, entry.logical_object_id)
        for entry in plan.entries if entry.object_id in plan.damage_clear_object_ids
    )
    if (not staged and ordered_arrivals is None) or not changes:
        clear_damage_for_permanents(host, damage_clears)
        damage_clears = ()
    if not changes:
        return ()
    selections = tuple(thaw_value(value) for value in plan.replacement_selections)
    if prepared_replacements is not None or damage_clears or ordered_arrivals is not None:
        from .zone_transitions import ZoneTransitionOwner

        return ZoneTransitionOwner(host).move_cards_simultaneously(
            changes, reason=plan.reason, log=False, transition_kinds=transition_kinds,
            prepared_replacements=prepared_replacements, damage_clears=damage_clears,
            require_graveyard_order=ordered_arrivals is not None,
            graveyard_orders=ordered_arrivals.orders if ordered_arrivals is not None else None,
            replacement_selections=selections if prepared_replacements is None else (),
        )
    return host._move_cards_simultaneously(
        changes, reason=plan.reason, log=False, transition_kinds=transition_kinds,
        replacement_selections=selections,
    )


def _committed_graveyard_deaths(plan, moved):
    origins = {entry.object_id: entry.logical_object_id for entry in plan.entries
               if entry.disposition is DestructionDisposition.DESTROY}
    return tuple(sorted(card.object_id for card in moved if card.zone == "graveyard"
                        and card.object_id in origins and card.logical_object_id != origins[card.object_id]))


def _regeneration_step(host, plan, entry, operation):
    try:
        operation(
            host, entry.object_id, actor=plan.actor, reason=plan.reason,
            logical_object_id=entry.logical_object_id,
            expected_shields=entry.regeneration_shields,
            static_source=entry.static_source,
        )
    except RegenerationError as exc:
        raise DestructionError(str(exc)) from exc


def commit_destruction_plan(
    host: DestructionHost,
    plan: DestructionPlan,
    *,
    companion_changes: Sequence[tuple[str, str]] = (),
    companion_transition_kinds: Mapping[str, ZoneTransitionKind] | None = None,
    prepared_zone_replacements: Mapping[str, PreparedZoneChange] | None = None,
    record_graveyard_outcomes: bool = False,
    ordered_arrivals: OrderedIncarnationExclusion | None = None,
) -> DestructionResult:
    """Commit one preflighted destruction family through canonical owners."""

    validate_destruction_plan(host, plan)
    for entry in plan.entries:
        if entry.disposition is DestructionDisposition.REGENERATION:
            _regeneration_step(host, plan, entry, validate_regeneration_replacement)
    destroyed = plan.destroyed_object_ids
    event_order = plan.destruction_event_order or destroyed
    companions = _canonical_companion_changes(plan, companion_changes)
    transition_kinds = dict(companion_transition_kinds or {})
    if (
        not set(transition_kinds).issubset(
            {object_id for object_id, _destination in companions}
        )
        or any(
            not isinstance(value, ZoneTransitionKind)
            for value in transition_kinds.values()
        )
    ):
        raise DestructionError(
            "Companion transition kinds must be typed and name companion objects"
        )
    changes = (
        tuple((object_id, "graveyard") for object_id in event_order)
        + companions
    )
    if prepared_zone_replacements is None and plan.replacement_selections and companions:
        raise DestructionError(
            "Replacement selections do not support a compound move batch"
        )
    if prepared_zone_replacements is not None and set(prepared_zone_replacements) != {object_id for object_id,_ in changes}:
        raise DestructionError('Prepared destruction zone plans do not cover the complete batch')
    moved = _commit_destruction_moves(
        host, plan, changes, transition_kinds, prepared_zone_replacements, ordered_arrivals,
    )
    died = _committed_graveyard_deaths(plan, moved) if record_graveyard_outcomes else ()
    apply_counter_changes(host, plan.shield_counter_plan)

    shielded: list[str] = []
    regenerated: list[str] = []
    indestructible: list[str] = []
    for entry in plan.entries:
        if entry.disposition is DestructionDisposition.DESTROY:
            card = host.state.cards[entry.object_id]
            host._log(
                plan.actor,
                "permanent.destroyed",
                f"{entry.object_ref} was destroyed.",
                {
                    "object": entry.object_ref,
                    "cause": plan.cause.value,
                    "destination": card.zone,
                    "reason": plan.reason,
                },
                importance=2,
                changed_objects=[entry.object_id],
                changed_players=[entry.controller],
            )
        elif entry.disposition is DestructionDisposition.SHIELD_COUNTER:
            shielded.append(entry.object_id)
            host._log(
                plan.actor,
                "permanent.destroy.replaced",
                f"A shield counter replaced destruction of {entry.object_ref}.",
                {
                    "object": entry.object_ref,
                    "replacement": "shield_counter",
                    "reason": plan.reason,
                },
                importance=2,
                changed_objects=[entry.object_id],
                changed_players=[entry.controller],
            )
        elif entry.disposition is DestructionDisposition.REGENERATION:
            regenerated.append(entry.object_id)
            _regeneration_step(host, plan, entry, apply_regeneration_replacement)
            host._log(
                plan.actor,
                "permanent.destroy.regenerated",
                (f"A static ability replaced destruction of {entry.object_ref}."
                 if entry.static_source is not None else
                 f"A regeneration shield replaced destruction of {entry.object_ref}."),
                {
                    "object": entry.object_ref,
                    "replacement": "regeneration",
                    "reason": plan.reason,
                },
                importance=2,
                changed_objects=[entry.object_id],
                changed_players=[entry.controller],
            )
        elif entry.disposition is DestructionDisposition.UMBRA_ARMOR:
            host._log(plan.actor, "permanent.destroy.umbra", f"Umbra armor protected {entry.object_ref}.",
                      {"object": entry.object_ref, "reason": plan.reason}, importance=2,
                      changed_objects=[entry.object_id], changed_players=[entry.controller])
        else:
            indestructible.append(entry.object_id)
            host._log(
                plan.actor,
                "permanent.destroy.prohibited",
                f"{entry.object_ref} could not be destroyed.",
                {
                    "object": entry.object_ref,
                    "prohibition": "indestructible",
                    "reason": plan.reason,
                },
                importance=1,
                changed_objects=[entry.object_id],
                changed_players=[entry.controller],
            )
    return DestructionResult(
        destroyed_object_ids=destroyed,
        shielded_object_ids=tuple(shielded),
        regenerated_object_ids=tuple(regenerated),
        indestructible_object_ids=tuple(indestructible),
        died_object_ids=died,
    )


def destroy_permanent_refs(
    host: DestructionHost,
    object_refs: Sequence[str],
    *,
    actor: str,
    reason: str,
    regeneration_prohibited: bool = False,
    replacement_selections: Sequence[str | Mapping[str, Any]] = (),
    record_graveyard_outcomes: bool = False,
) -> DestructionResult:
    cards = tuple(
        host._resolve_object(actor, ref, zones={"battlefield"})
        for ref in object_refs
    )
    return commit_destruction_plan(
        host,
        prepare_destructions(
            host,
            tuple(request_for_card(card) for card in cards),
            cause=DestructionCause.EFFECT,
            actor=actor,
            reason=reason,
            regeneration_prohibited=regeneration_prohibited,
            replacement_selections=replacement_selections,
        ),
        record_graveyard_outcomes=record_graveyard_outcomes,
    )


__all__ = [
    "DestructionCause",
    "DestructionDisposition",
    "DestructionEntry",
    "DestructionError",
    "DestructionPlan",
    "DestructionRequest",
    "DestructionResult",
    "commit_destruction_plan",
    "destroy_permanent_refs",
    "prepare_destructions",
    "request_for_card",
    "validate_destruction_plan",
]
