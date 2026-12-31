from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Mapping, Protocol, Sequence

if TYPE_CHECKING:
    from .model import CardInstance, DecisionGroup, Event, StackItem


class PriorityScopeState(Protocol):
    """Read-only rules inputs used to bind consent to native priority."""

    @property
    def turn_reversal_count(self) -> int: ...
    @property
    def active_player(self) -> str | None: ...
    @property
    def priority_player(self) -> str | None: ...
    @property
    def game_over(self) -> bool: ...
    @property
    def turn_sequence(self) -> int: ...
    @property
    def priority_epoch(self) -> int: ...
    @property
    def event_sequence(self) -> int: ...
    @property
    def phase(self) -> str: ...
    @property
    def step(self) -> str: ...
    @property
    def stack(self) -> Sequence[StackItem]: ...
    @property
    def events(self) -> Sequence[Event]: ...
    @property
    def priority_passes(self) -> Sequence[str]: ...
    @property
    def cards(self) -> Mapping[str, CardInstance]: ...
    @property
    def pending_decision(self) -> DecisionGroup | None: ...

    def active_seats(self) -> Sequence[str]: ...


SHORTCUT_PRIORITY_FIELD = "shortcut_priority"
GRAVEYARD_SPELL = "graveyard-spell"
_OBSERVED_REPEAT_ROLLBACK: ContextVar[Any] = ContextVar("observed_repeat_rollback", default=None)


@contextmanager
def observed_repeat_rollback(host: Any):
    """Use the detached repeat boundary for rollback of one native action."""
    token = _OBSERVED_REPEAT_ROLLBACK.set(host)
    try:
        yield
    finally:
        _OBSERVED_REPEAT_ROLLBACK.reset(token)


def observed_repeat_owns_rollback(host: Any) -> bool:
    return _OBSERVED_REPEAT_ROLLBACK.get() is host


def observed_stack_targets(raw: Any) -> tuple[str, ...] | None:
    if raw is None:
        return ()
    if isinstance(raw, Mapping) and len(raw) == 1:
        raw = next(iter(raw.values()))
    if isinstance(raw, (tuple, list)) and all(type(ref) is str and ref for ref in raw):
        return tuple(raw)
    return None


def priority_order_from(state: PriorityScopeState, first_seat: str | None) -> tuple[str, ...]:
    from .turn_direction import directed_participants

    active = tuple(state.active_seats())
    if getattr(state, "turn_reversal_count", 0):
        _, active = directed_participants(state, active)
    if first_seat not in active:
        return ()
    offset = active.index(first_seat)
    return (*active[offset:], *active[:offset])


@dataclass(frozen=True, slots=True)
class ShortcutPriorityScope:
    """The exact priority windows granted to one approved native iteration."""

    proposer: str
    seats: tuple[str, ...]
    turn: int
    phase: str
    step: str
    lower_stack: tuple[str, ...]
    ballista: str
    feeder: str
    mikaeus: str
    sacrifice_ability: str | None = None
    next_ballista_ability: str | None = None

    def _new_items(self, state: PriorityScopeState) -> Sequence[StackItem] | None:
        if (state.game_over or state.turn_sequence != self.turn or state.phase != self.phase
                or state.step != self.step or not set(state.active_seats()).issubset(self.seats)):
            return None
        length = len(self.lower_stack)
        if tuple(item.ref for item in state.stack[:length]) != self.lower_stack:
            return None
        return state.stack[length:]

    def permits_pass(self, state: PriorityScopeState, seat: str) -> bool:
        if self.sacrifice_ability is not None or seat not in self.seats:
            return False
        items = self._new_items(state)
        return items is not None and 0 < len(items) <= 3 and all(
            item.controller == self.proposer and (
                (item.kind == "activated_ability" and item.source_object_id in {self.ballista, self.feeder})
                or (item.kind == "triggered_ability" and item.source_object_id in {self.ballista, self.mikaeus})
            )
            for item in items
        )

    def _permits_sacrifice(self, state: PriorityScopeState, seat: str) -> bool:
        if self.sacrifice_ability is None or seat != self.proposer:
            return False
        items = self._new_items(state)
        return (items is not None and len(items) == 1 and items[0].kind == "activated_ability"
                and items[0].controller == self.proposer and items[0].source_object_id == self.ballista)

    def next_activation(self, state: PriorityScopeState, seat: str) -> tuple[str, str] | None:
        if self.sacrifice_ability is not None and self._permits_sacrifice(state, seat):
            return self.feeder, self.sacrifice_ability
        if (self.next_ballista_ability is not None and seat == self.proposer
                and self._new_items(state) == []):
            return self.ballista, self.next_ballista_ability
        return None

    def to_dict(self) -> dict[str, Any]:
        return {
            "v": 1, "proposer": self.proposer, "seats": list(self.seats), "turn": self.turn,
            "phase": self.phase, "step": self.step, "lower_stack": list(self.lower_stack),
            "ballista": self.ballista, "feeder": self.feeder, "mikaeus": self.mikaeus,
            "sacrifice_ability": self.sacrifice_ability,
            "next_ballista_ability": self.next_ballista_ability,
        }

    @classmethod
    def from_record(
        cls, value: Any, seats: Sequence[str],
    ) -> ShortcutPriorityScope | ObservedPriorityScope | WitnessedPassRound | WitnessedAnnouncementPass:
        if isinstance(value, Mapping) and type(value.get("v")) is int and value["v"] == 13:
            return WitnessedActivationContinuation.from_record(value, seats)
        if isinstance(value, Mapping) and type(value.get("v")) is int and value["v"] == 11:
            return WitnessedAnnouncementPass.from_record(value, seats)
        if isinstance(value, Mapping) and type(value.get("v")) is int and value["v"] == 10:
            return WitnessedPassRound.from_record(value, seats)
        if isinstance(value, Mapping) and type(value.get("v")) is int and value["v"] in {2, 3, 4, 5, 6, 7, 8, 9, 12}:
            return ObservedPriorityScope.from_record(value, seats)
        fields = {"v", "proposer", "seats", "turn", "phase", "step", "lower_stack",
                  "ballista", "feeder", "mikaeus", "sacrifice_ability", "next_ballista_ability"}
        if not isinstance(value, Mapping) or set(value) != fields or type(value["v"]) is not int or value["v"] != 1:
            raise ValueError("Malformed recorded shortcut priority")
        identities = (value["proposer"], value["phase"], value["step"], value["ballista"], value["feeder"], value["mikaeus"])
        participants = value["seats"]
        stack = value["lower_stack"]
        ability = value["sacrifice_ability"]
        next_ability = value["next_ballista_ability"]
        if (any(not isinstance(item, str) or not item for item in identities)
                or type(value["turn"]) is not int or value["turn"] < 0
                or not isinstance(participants, list)
                or any(not isinstance(seat, str) or seat not in seats for seat in participants)
                or len(participants) != len(set(participants)) or value["proposer"] not in participants
                or not isinstance(stack, list) or any(not isinstance(ref, str) or not ref for ref in stack)
                or len(stack) != len(set(stack))
                or (ability is not None and next_ability is not None)
                or any(option is not None and (not isinstance(option, str) or not option)
                       for option in (ability, next_ability))):
            raise ValueError("Recorded shortcut priority has invalid participants or boundaries")
        return cls(value["proposer"], tuple(participants), value["turn"], value["phase"], value["step"],
                   tuple(stack), value["ballista"], value["feeder"], value["mikaeus"], ability, next_ability)


@dataclass(frozen=True, slots=True)
class WitnessedPassRound:
    """Replay consented passes within one witnessed priority grant."""

    order: tuple[str, ...]
    clock: tuple[int, str, str]
    epoch: int
    stack: tuple[str, ...]

    def permits_pass(self, state: PriorityScopeState, seat: str) -> bool:
        passes = tuple(state.priority_passes)
        return (
            not state.game_over
            and state.priority_epoch == self.epoch
            and (state.turn_sequence, state.phase, state.step) == self.clock
            and bool(self.order) and self.order == priority_order_from(state, self.order[0])
            and self.order[:len(passes) + 1] == (*passes, seat)
            and tuple(item.ref for item in state.stack) == self.stack
        )

    def to_dict(self) -> dict[str, Any]:
        turn, phase, step = self.clock
        return {"v": 10, "pass_order": list(self.order), "turn": turn, "phase": phase, "step": step,
                "epoch": self.epoch, "stack": list(self.stack)}

    @classmethod
    def from_record(cls, value: Mapping[str, Any], seats: Sequence[str]) -> WitnessedPassRound:
        if (set(value) != {"v", "pass_order", "turn", "phase", "step", "epoch", "stack"}
                or any(type(value[key]) is not int or value[key] < 0 for key in ("turn", "epoch"))
                or any(type(value[key]) is not str or not value[key] for key in ("phase", "step"))):
            raise ValueError("Malformed recorded shortcut pass round")
        order, stack = value["pass_order"], value["stack"]
        if (not isinstance(order, list) or not order
                or any(type(seat) is not str or seat not in seats for seat in order)
                or len(order) != len(set(order))
                or not isinstance(stack, list)
                or any(type(ref) is not str or not ref for ref in stack)
                or len(stack) != len(set(stack))):
            raise ValueError("Invalid recorded shortcut pass round")
        return cls(tuple(order), (value["turn"], value["phase"], value["step"]), value["epoch"], tuple(stack))


@dataclass(frozen=True, slots=True)
class WitnessedAnnouncementPass:
    """Consent to the explicit pass prefix of an announced stack item."""

    order: tuple[str, ...]
    action: str
    source: str
    ability: str | None
    clock: tuple[int, str, str]
    epoch: int
    event_start: int
    lower_stack: tuple[str, ...]
    targets: tuple[str, ...]

    def matches_announcement(self, state: PriorityScopeState, seat: str, action: str, payload: Mapping[str, Any]) -> bool:
        return (
            seat == self.order[0] == state.priority_player
            and state.pending_decision is not None and state.pending_decision.kind == "priority"
            and action == self.action
            and (state.turn_sequence, state.phase, state.step) == self.clock
            and state.priority_epoch == self.epoch and state.event_sequence == self.event_start
            and tuple(item.ref for item in state.stack) == self.lower_stack
            and payload.get("card" if action == "cast" else "source") == self.source
            and observed_stack_targets(payload.get("targets")) == self.targets
            and self.order == priority_order_from(state, seat)[:len(self.order)]
            and (action == "cast" or payload.get("ability") == self.ability)
        )

    def permits_pass(self, state: PriorityScopeState, seat: str) -> bool:
        passes = tuple(state.priority_passes)
        if (
            state.game_over or self.order[:len(passes) + 1] != (*passes, seat)
            or state.priority_epoch != self.epoch
            or (state.turn_sequence, state.phase, state.step) != self.clock
            or len(state.stack) != len(self.lower_stack) + 1
            or tuple(item.ref for item in state.stack[:-1]) != self.lower_stack
        ):
            return False
        top = state.stack[-1]
        if (top.controller != self.order[0] or top.kind != ("spell" if self.action == "cast" else "activated_ability")
                or tuple(top.targets) != self.targets):
            return False
        for event in reversed(state.events):
            if event.event_id <= self.event_start:
                break
            if event.code == f"stack.{self.action}" and event.details.get("stack") == top.ref:
                return (
                    event.actor == self.order[0] and "spectator" in event.visibility
                    and event.details.get("object" if self.action == "cast" else "source") == self.source
                    and (self.action == "cast" or event.details.get("ability") == self.ability)
                )
        return False

    def to_dict(self) -> dict[str, Any]:
        turn, phase, step = self.clock
        return {
            "v": 11, "pass_order": list(self.order), "action": self.action, "source": self.source, "ability": self.ability,
            "turn": turn, "phase": phase, "step": step, "epoch": self.epoch,
            "event_start": self.event_start, "lower_stack": list(self.lower_stack), "targets": list(self.targets),
        }

    @classmethod
    def from_record(cls, value: Mapping[str, Any], seats: Sequence[str]) -> WitnessedAnnouncementPass:
        if (
            set(value) != {"v", "pass_order", "action", "source", "ability", "turn", "phase", "step", "epoch",
                           "event_start", "lower_stack", "targets"}
            or any(type(value[key]) is not str or not value[key] for key in ("source", "phase", "step"))
            or any(type(value[key]) is not int or value[key] < 0 for key in ("turn", "epoch", "event_start"))
            or value["action"] not in ("cast", "activate")
            or (value["ability"] is not None if value["action"] == "cast"
                else type(value["ability"]) is not str or not value["ability"])
        ):
            raise ValueError("Malformed recorded announcement pass")
        order, stack, targets = value["pass_order"], value["lower_stack"], value["targets"]
        if (not isinstance(order, list) or not order or any(type(seat) is not str or seat not in seats for seat in order)
                or len(order) != len(set(order))
                or not isinstance(stack, list) or any(type(ref) is not str or not ref for ref in stack)
                or len(stack) != len(set(stack)) or not isinstance(targets, list)
                or any(type(ref) is not str or not ref for ref in targets)):
            raise ValueError("Invalid recorded announcement seats, stack or targets")
        return cls(
            tuple(order), value["action"], value["source"], value["ability"],
            (value["turn"], value["phase"], value["step"]), value["epoch"], value["event_start"],
            tuple(stack), tuple(targets),
        )


@dataclass(frozen=True, slots=True)
class WitnessedActivationContinuation(WitnessedAnnouncementPass):
    """Quote a witnessed activation only while the public announcement still matches."""

    next_source: str
    next_ability: str

    def permits_pass(self, state: PriorityScopeState, seat: str) -> bool:
        return False

    def next_activation(self, state: PriorityScopeState, seat: str) -> tuple[str, str] | None:
        # The announcement must leave exactly one new stack object. An
        # intervening trigger, phase change, or another seat falls through.
        if seat != self.order[0] or not WitnessedAnnouncementPass.permits_pass(self, state, seat):
            return None
        return self.next_source, self.next_ability

    def to_dict(self) -> dict[str, Any]:
        return {
            **WitnessedAnnouncementPass.to_dict(self), "v": 13,
            "next_source": self.next_source, "next_ability": self.next_ability,
        }

    @classmethod
    def from_record(cls, value: Mapping[str, Any], seats: Sequence[str]) -> WitnessedActivationContinuation:
        if (type(value.get("v")) is not int or value["v"] != 13
                or any(type(value.get(key)) is not str or not value[key] for key in ("next_source", "next_ability"))
                or not isinstance(value.get("pass_order"), list) or len(value["pass_order"]) != 1):
            raise ValueError("Malformed recorded activation continuation")
        base = WitnessedAnnouncementPass.from_record({
            **{key: item for key, item in value.items() if key not in {"next_source", "next_ability"}},
            "v": 11,
        }, seats)
        return cls(
            base.order, base.action, base.source, base.ability, base.clock, base.epoch,
            base.event_start, base.lower_stack, base.targets, value["next_source"], value["next_ability"],
        )


@dataclass(frozen=True, slots=True)
class ObservedPriorityScope:
    """Consent to the observed pass round of one exact public stack object."""

    proposer: str
    pass_order: tuple[str, ...]
    turn: int
    phase: str
    step: str
    lower_stack: tuple[str, ...]
    source: str
    ability: str
    prior_event: int
    next_ability: str | None = None
    targets: tuple[str, ...] = ()
    trigger_ref: str | None = None
    graveyard_spell: bool = False
    recast_card: str | None = None
    next_source: str | None = None
    leading_trigger_pass: bool = False
    mana_followup: bool = False
    ordered_trigger_pass: bool = False
    untap_trigger_pass: bool = False
    trigger_pass_prefix: bool = False

    def matches_trigger_choice(
        self, state: PriorityScopeState, seat: str, action: str, payload: Mapping[str, Any],
    ) -> bool:
        decision = state.pending_decision
        item = state.stack[-1] if state.stack else None
        return (
            action == "choose" and seat == self.proposer and decision is not None
            and decision.kind == "semantic.target"
            and decision.payload_by_actor.get(seat, {}).get("stack") == self.trigger_ref
            and item is not None and item.ref == self.trigger_ref and item.kind == "triggered_ability"
            and item.controller == seat and item.source_object_id == self.source and item.semantic_key == self.ability
            and item.context.get("trigger_target_selection_pending") is True
            and set(state.active_seats()).issubset(item.visibility)
            and (state.turn_sequence, state.phase, state.step) == (self.turn, self.phase, self.step)
            and state.event_sequence == self.prior_event
            and tuple(entry.ref for entry in state.stack[:-1]) == self.lower_stack
            and observed_stack_targets(payload.get("targets")) == self.targets
            and self.source in state.cards
            and self.pass_order == priority_order_from(state, state.active_player)[:len(self.pass_order)]
        )

    def permits_pass(self, state: PriorityScopeState, seat: str) -> bool:
        if self.recast_card is not None or self.mana_followup:
            return False
        passes = tuple(state.priority_passes)
        lower_count = len(self.lower_stack)
        active = set(state.active_seats())
        order = set(self.pass_order)
        if (state.game_over or (state.turn_sequence, state.phase, state.step) != (self.turn, self.phase, self.step)
                or (not order.issubset(active) if self.trigger_pass_prefix else active != order)
                or not self.pass_order
                or self.pass_order != priority_order_from(state, self.pass_order[0])[:len(self.pass_order)]
                or self.pass_order[:len(passes) + 1] != (*passes, seat)
                or len(state.stack) != lower_count + 1
                or tuple(item.ref for item in state.stack[:lower_count]) != self.lower_stack):
            return False
        item = state.stack[-1]
        source_id = item.card_object_id if self.graveyard_spell else item.source_object_id
        if item.controller != self.proposer or source_id != self.source or tuple(item.targets) != self.targets:
            return False
        if self.graveyard_spell:
            return item.kind == "spell" and any(
                event.code == "stack.cast" and event.actor == self.proposer
                and event.details.get("stack") == item.ref and event.details.get("from") == "graveyard"
                for event in reversed(state.events) if event.event_id > self.prior_event
            )
        if self.trigger_ref is not None:
            return (item.ref == self.trigger_ref and item.kind == "triggered_ability" and item.semantic_key == self.ability
                    and not item.context.get("trigger_target_selection_pending")
                    and (not self.trigger_pass_prefix or (
                        item.context.get("targets_chosen_at_creation") is True and active.issubset(item.visibility)
                    )))
        if item.kind != "activated_ability":
            return False
        for event in reversed(state.events):
            if event.event_id <= self.prior_event:
                break
            if event.code == "stack.activate" and event.details.get("stack") == item.ref:
                return event.actor == self.proposer and event.details.get("ability") == self.ability
        return False

    def next_recast(self, state: PriorityScopeState, seat: str) -> str | None:
        if (self.recast_card is None or seat != self.proposer or state.game_over or state.priority_passes
                or set(state.active_seats()) != set(self.pass_order)
                or (state.turn_sequence, state.phase, state.step) != (self.turn, self.phase, self.step)
                or tuple(item.ref for item in state.stack) != self.lower_stack):
            return None
        source = state.cards.get(self.source)
        card = state.cards.get(self.recast_card)
        if (source is None or source.zone != "battlefield" or source.controller != seat
                or card is None or card.zone != "graveyard" or card.owner != seat or card.face_down):
            return None
        events = []
        for event in reversed(state.events):
            if event.event_id <= self.prior_event:
                break
            if event.code != "decision.response":
                events.append(event)
        if len(events) != 2:
            return None
        payment, move = events
        if (
            payment.code == "mana.ability" and payment.actor == seat
            and payment.details.get("source") == source.ref and payment.details.get("ability") == self.ability
            and payment.details.get("cost_objects") == [card.ref]
            and move.code == "zone.move" and move.details.get("object") == card.ref
            and move.details.get("from") == "battlefield" and move.details.get("to") == "graveyard"
            and move.details.get("reason") == "activated ability cost"
        ):
            return card.object_id
        return None

    def next_activation(self, state: PriorityScopeState, seat: str) -> tuple[str, str] | None:
        if (self.next_ability is None or seat != self.proposer or state.game_over
                or set(state.active_seats()) != set(self.pass_order) or state.priority_passes
                or (state.turn_sequence, state.phase, state.step) != (self.turn, self.phase, self.step)
                or tuple(item.ref for item in state.stack) != self.lower_stack):
            return None
        if self.mana_followup:
            source = state.cards.get(self.source)
            if self.next_source is None or source is None or source.zone != "battlefield" or source.controller != seat:
                return None
            new_events = []
            for event in reversed(state.events):
                if event.event_id <= self.prior_event:
                    break
                if event.code != "decision.response":
                    new_events.append(event)
            if len(new_events) != 1:
                return None
            event = new_events[0]
            if (event.code == "mana.ability" and event.actor == seat and event.details.get("source") == source.ref
                    and event.details.get("ability") == self.ability and not event.details.get("cost_objects")):
                return self.next_source, self.next_ability
            return None
        resolved = None
        for event in reversed(state.events):
            if event.event_id <= self.prior_event:
                break
            if event.code == "stack.resolve":
                if resolved is not None:
                    return None
                if self.graveyard_spell and event.details.get("destination") != "battlefield":
                    return None
                resolved = event.details.get("stack")
            if self.graveyard_spell and event.code == "stack.cast" and resolved is not None:
                card = state.cards.get(self.source)
                if (self.next_source is not None and card is not None and card.zone == "battlefield"
                        and card.owner == seat and card.controller == seat and not card.face_down
                        and not card.phased_out and event.actor == seat and event.details.get("stack") == resolved
                        and event.details.get("object") == card.ref and event.details.get("from") == "graveyard"):
                    return self.next_source, self.next_ability
                return None
            if not self.graveyard_spell and event.code == "stack.activate" and resolved is not None:
                if (event.actor == seat and event.details.get("stack") == resolved
                        and event.details.get("ability") == self.ability):
                    return self.source, self.next_ability
                return None
        return None

    def to_dict(self) -> dict[str, Any]:
        if self.trigger_pass_prefix:
            version = 12
        elif self.untap_trigger_pass:
            version = 9
        elif self.ordered_trigger_pass:
            version = 8
        elif self.mana_followup:
            version = 7
        elif self.leading_trigger_pass:
            version = 6
        else:
            version = 5 if self.next_source is not None else 4 if self.recast_card is not None else 3 if self.graveyard_spell else 2
        return {
            "v": version, "proposer": self.proposer, "pass_order": list(self.pass_order),
            "turn": self.turn, "phase": self.phase, "step": self.step, "lower_stack": list(self.lower_stack),
            "source": self.source, "ability": self.ability, "prior_event": self.prior_event,
            **({"next_ability": self.next_ability} if self.next_ability is not None else {}),
            **({"targets": list(self.targets)} if self.targets else {}),
            **({"trigger_ref": self.trigger_ref} if self.trigger_ref is not None else {}),
            **({"recast_card": self.recast_card} if self.recast_card is not None else {}),
            **({"next_source": self.next_source} if self.next_source is not None else {}),
        }

    @classmethod
    def from_record(cls, value: Mapping[str, Any], seats: Sequence[str]) -> ObservedPriorityScope:
        string_fields = ("proposer", "phase", "step", "source", "ability")
        int_fields = ("turn", "prior_event")
        targets = value.get("targets", [])
        graveyard_spell = value.get("v") in {3, 5}
        next_recast = value.get("v") == 5
        leading_trigger_pass = value.get("v") == 6
        mana_followup = value.get("v") == 7
        ordered_trigger_pass = value.get("v") == 8
        untap_trigger_pass = value.get("v") == 9
        trigger_pass_prefix = value.get("v") == 12
        next_source = value.get("next_source")
        recast = value.get("v") == 4
        recast_card = value.get("recast_card")
        if (set(value) - {"next_ability", "targets", "trigger_ref", "recast_card", "next_source"} != {"v", "pass_order", "lower_stack", *string_fields, *int_fields}
                or ("next_ability" in value and (type(value["next_ability"]) is not str or not value["next_ability"]))
                or ("trigger_ref" in value and (type(value["trigger_ref"]) is not str or not value["trigger_ref"]
                                                or "next_ability" in value))
                or ((leading_trigger_pass or ordered_trigger_pass or untap_trigger_pass or trigger_pass_prefix)
                    and "trigger_ref" not in value)
                or ((ordered_trigger_pass or untap_trigger_pass) and "targets" in value)
                or (next_recast or mana_followup) != ("next_source" in value)
                or ((next_recast or mana_followup) and (
                    type(next_source) is not str or not next_source or "next_ability" not in value
                ))
                or (mana_followup and ({"targets", "trigger_ref"} & value.keys() or value["lower_stack"] != []))
                or recast != ("recast_card" in value)
                or (recast and (type(recast_card) is not str or not recast_card
                                or {"targets", "trigger_ref", "next_ability"} & value.keys()))
                or (graveyard_spell and (value["ability"] != GRAVEYARD_SPELL
                                        or {"targets", "trigger_ref"} & value.keys()
                                        or ("next_ability" in value) != next_recast))
                or not isinstance(targets, list) or any(type(ref) is not str or not ref for ref in targets)
                or any(type(value[key]) is not str or not value[key] for key in string_fields)
                or any(type(value[key]) is not int or value[key] < 0 for key in int_fields)):
            raise ValueError("Malformed recorded observed shortcut priority")
        order, stack = value["pass_order"], value["lower_stack"]
        if (not isinstance(order, list) or not order or any(type(seat) is not str or seat not in seats for seat in order)
                or (not trigger_pass_prefix and order[0] != value["proposer"]) or len(set(order)) != len(order)
                or not isinstance(stack, list) or any(type(ref) is not str or not ref for ref in stack)
                or len(set(stack)) != len(stack)):
            raise ValueError("Invalid observed shortcut pass order or boundary")
        return cls(value["proposer"], tuple(order), value["turn"], value["phase"], value["step"],
                   tuple(stack), value["source"], value["ability"], value["prior_event"], value.get("next_ability"),
                   tuple(targets), value.get("trigger_ref"), graveyard_spell, recast_card, next_source,
                   leading_trigger_pass, mana_followup, ordered_trigger_pass, untap_trigger_pass, trigger_pass_prefix)
