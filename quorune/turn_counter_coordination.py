from __future__ import annotations

"""Suspend and resume replacement-aware turn-based counter actions."""

from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING, Any, Mapping, Protocol, Sequence

from .counter_placement import validate_counter_event_subjects
from .errors import StateInvariantError
from .model import StackItem
from .rules.team_combat import TeamCombat
from .rules.main_phase_combat_model import later_main_phase_context
from .replacement_effects import (
    ReplacementChoiceRequired,
    ReplacementContinuation,
    ReplacementEffectError,
    replacement_choice_payload,
)
from .saga_progression import SagaProgressionHost, saga_step_batch
from .variant_setup import Kind, Profile, VariantSetup
from .trigger_processing import collect_trigger_items, enqueue_trigger_batch


if TYPE_CHECKING:
    from .semantic_choices.attraction import AttractionTable


_PILOT_ROLE = "pilot"
_SAGA_LORE_ACTION = "saga_lore"


_SCHEME_PROFILES = {
    profile.value: profile for profile in (Profile.ARCHENEMY, Profile.ARCHENEMY_COMMANDER)
}
_MAIN_MARKER = "turn.precombat_actions"


@dataclass(frozen=True, slots=True)
class MainActionSetup:
    """Private, trusted inputs. Rebind the same immutable setup on replay."""

    game_id: str
    variant: VariantSetup | None = field(default=None, repr=False)
    attractions: AttractionTable | None = field(default=None, repr=False)


@dataclass(frozen=True, slots=True)
class MainActionPlan:
    """CR 703.4e–g. Keep only the public progress cursor in GameState."""

    actor: str
    turn: int
    index: int
    setup: MainActionSetup = field(repr=False)

    def _table(self) -> AttractionTable:
        from .semantic_choices.attraction import AttractionTable

        table = self.setup.attractions
        if table is None:
            # An unregistered effective Attraction cannot silently skip a roll.
            return AttractionTable(self.setup.game_id, ())
        if type(table) is not AttractionTable or table.game_id != self.setup.game_id:
            raise ValueError("Invalid Attraction binding")
        return table

    def _cursor(self, stage: str, scheme: str | None) -> dict[str, Any]:
        return {
            "kind": _MAIN_MARKER, "version": 1, "turn": self.turn, "index": self.index,
            "actor": self.actor, "stage": stage, "scheme": scheme,
            "motion": scheme is not None,
        }

    def _scheme(self, host, *, resume: bool):
        """Reconstruct the remaining top-first deck from the private setup.

        Support only an intact deck with a face-up prefix. A returned or
        reordered scheme needs its own journal before it can be consumed.
        """
        variant = self.setup.variant
        state = host.state
        config = state.config
        profile = _SCHEME_PROFILES.get(config.format_name.strip().casefold())
        if profile is None:
            if config.archenemy_seat is not None:
                raise ValueError("Unexpected scheme setup")
            # bind_main_actions retains the ordinary variant alongside
            # its private Attraction table. It has no scheme action.
            if variant is not None and (
                type(variant) is not VariantSetup
                or variant.profile not in (Profile.CONSTRUCTED, Profile.LIMITED, Profile.COMMANDER)
                or config.format_name.strip().casefold() != (
                    "commander" if variant.profile is Profile.COMMANDER else "ordinary"
                )
                or set(variant.turn_order) != set(state.players)
                or variant.villains
                or any(zone.deck or zone.placed for zone in variant.command)
            ):
                raise ValueError("Unexpected scheme setup")
            return None
        if (type(variant) is not VariantSetup or variant.profile is not profile
                or variant.villains != (config.archenemy_seat,)
                or set(variant.turn_order) != set(state.players)):
            raise ValueError("Missing or incompatible Archenemy setup")
        if self.actor not in variant.villains:
            return None
        decks = [entry for entry in variant.command if entry.owner == self.actor]
        if len(decks) != 1:
            raise ValueError("Expected one private scheme binding")
        zone = decks[0]
        ids = tuple(source.uid for source in zone.deck)
        command = state.players[self.actor].zones["command"]
        registered = set(ids)
        if (zone.placed or len(registered) != len(ids)
                or any(oid in registered for seat, player in state.players.items()
                       if seat != self.actor for oid in player.zones["command"])
                or tuple(oid for oid in command if oid in registered) != ids[::-1]):
            raise ValueError("Changed scheme deck order or membership")
        count = 0
        for source in zone.deck:
            card = state.cards.get(source.uid)
            if (source.kind is not Kind.SCHEME or card is None
                    or (card.face_down and (card.known_to or card.revealed_to))
                    or card.object_id != source.uid or card.zone != "command"
                    or type(card.face_down) is not bool or card.is_commander
                    or card.owner != self.actor or card.controller != self.actor
                    or card.printed_name != source.english_name or not card.is_card_object
                    or card.zone_change_counter != 0):
                raise ValueError("Stale command-zone scheme")
            if not card.face_down:
                if (zone.deck[count] != source or set(card.revealed_to) != set(state.players)
                        or set(card.known_to) != set(state.players)):
                    raise ValueError("Noncontiguous scheme deck")
                count += 1
        if count == len(ids):
            # No top card remains. A suspended final reveal still has a
            # public scheme ref, unlike a later empty-deck boundary.
            if not resume or (self._progress(host) or {}).get("scheme_count_before") == count:
                return None
        if resume:
            if not count:
                raise ValueError("Missing scheme before lore resume")
            return state.cards[ids[count - 1]], None
        remaining = replace(zone, deck=zone.deck[count:], placed=zone.deck[:count])
        after, top = variant.with_zone(remaining).set_top_scheme_in_motion(self.actor)
        public = next(z.view() for z in after.command if z.owner == self.actor)
        return state.cards[top.uid], public

    def _progress(self, host):
        state = host.state
        if (self.setup.game_id != state.game_id or self.actor not in state.players
                or not state.players[self.actor].in_game
                or type(self.turn) is not int or self.turn < 1
                or type(self.index) is not int or self.index < 0):
            raise ValueError("Invalid precombat boundary")
        if (state.active_player, state.turn_sequence, state.phase_index, state.phase, state.step) != (
            self.actor, self.turn, self.index, "precombat_main", "main",
        ):
            raise ValueError("Stale precombat plan")
        markers = [m for m in state.annotations if m.get("kind") == _MAIN_MARKER]
        if len(markers) > 1:
            raise ValueError("Duplicate main action cursor")
        if not markers:
            return None
        marker = markers[0]
        if (type(marker.get("version")) is not int or marker["version"] != 1
                or type(marker.get("turn")) is not int or type(marker.get("index")) is not int
                or marker.get("motion") is not (marker.get("scheme") is not None)):
            raise ValueError("Malformed precombat progress")
        return marker

    def _rides(self, host):
        return [
            [member, [
                [card.ref, card.zone_change_counter, sorted(lights)]
                for card, lights in self._table().visit_subjects(host, member)
            ]]
            for member in TeamCombat.turn_members(host.state, self.actor)
        ]

    @staticmethod
    def _same_cursor(saved, expected):
        # Python equality aliases False with incarnation zero and True with
        # light one. Require the exact JSON shapes at both resume boundaries.
        if type(saved) is not type(expected):
            return False
        if type(expected) is list:
            return len(saved) == len(expected) and all(
                MainActionPlan._same_cursor(a, b) for a, b in zip(saved, expected)
            )
        if type(expected) is dict:
            return saved.keys() == expected.keys() and all(
                MainActionPlan._same_cursor(saved[key], value) for key, value in expected.items()
            )
        return saved == expected

    def _lore_cursor(self, host, scheme, *, resume):
        cursor = self._cursor("lore", scheme.ref if scheme else None)
        variant = self.setup.variant
        if variant is not None and self.actor in variant.villains:
            deck = next(entry.deck for entry in variant.command if entry.owner == self.actor)
            # Bind the public prefix before motion. A null scheme on an
            # exhausted deck cannot erase the final reveal during resume.
            count = sum(not host.state.cards[source.uid].face_down for source in deck)
            cursor["scheme_count_before"] = count - int(resume and scheme is not None)
        cursor["rides"] = self._rides(host)
        return cursor

    def begin(self, host, held, *, resume: bool):
        previous = self._progress(host)
        state = host.state
        motion = self._scheme(host, resume=resume)
        scheme, public = motion if motion is not None else (None, None)
        cursor = self._lore_cursor(host, scheme, resume=resume)
        if resume:
            if not self._same_cursor(previous, cursor):
                raise ValueError("Stale precombat lore cursor")
        elif previous is not None and (
            previous.get("stage") != "done"
            or previous["turn"] >= self.turn
        ):
            raise ValueError("Repeated or interrupted precombat boundary")
        waiting = list(held)
        if not resume:
            if previous is not None:
                state.annotations.remove(previous)
            state.annotations.append(cursor)
            if scheme is not None:
                from .characteristic_read_frames import invalidate_characteristic_reads

                scheme.face_down = False
                invalidate_characteristic_reads(host)
                scheme.known_to = list(state.players)
                scheme.revealed_to = list(state.players)
                context = {"player": self.actor, "source": scheme.ref}
                host._log(
                    None, "scheme.motion", "Set a scheme in motion.",
                    {**context, "name": public["placed"][-1], "remaining": public["deck_size"]},
                    changed_objects=[scheme.object_id], importance=2,
                )
                host._dispatch_semantic_event(
                    "scheme.motion", context, sources=(scheme,), trigger_batch=waiting,
                )
        return waiting

    def finish(self, host, waiting):
        marker = self._progress(host)
        if (marker is None or marker.get("actor") != self.actor
                or marker["turn"] != self.turn or marker["index"] != self.index
                or marker.get("stage") != "lore"):
            raise ValueError("Missing active lore boundary")
        # A lore replacement can suspend this boundary. Check the same
        # private deck and exact public cursor again before consuming RNG.
        motion = self._scheme(host, resume=True)
        expected = self._lore_cursor(host, motion[0] if motion else None, resume=True)
        if not self._same_cursor(marker, expected):
            raise ValueError("Stale precombat visit subjects")
        # An instruction identity for the existing die owner, never pushed.
        for member, _ in expected["rides"]:
            ref = f"precombat-visit:{self.turn}:{self.index}:{member}"
            item = StackItem(ref, ref, "ability", member, "Roll to visit")
            self._table().visit_precombat(host, item, trigger_batch=waiting)
        marker.pop("rides", None)
        marker["stage"] = "done"


class TurnCounterCoordinationHost(SagaProgressionHost, Protocol):
    permissions: Any

    def _grant_priority(self, seat: str | None) -> None: ...

    def _semantic_pause_annotation(self) -> Mapping[str, Any] | None: ...


def _turn_action_frame(host: TurnCounterCoordinationHost) -> dict[str, Any]:
    return {
        "active_player": host.state.active_player,
        "phase": host.state.phase,
        "step": host.state.step,
        "phase_index": host.state.phase_index,
        "turn_sequence": host.state.turn_sequence,
        "priority_player": host.state.priority_player,
        "stack_refs": [item.ref for item in host.state.stack],
    }


def _validate_turn_action_frame(
    host: TurnCounterCoordinationHost,
    frame: Mapping[str, Any],
) -> None:
    if not MainActionPlan._same_cursor(dict(frame), _turn_action_frame(host)):
        raise ReplacementEffectError(
            "Turn-counter continuation state changed before resume"
        )


def _canonical_selections(
    values: Sequence[str | None | Mapping[str, Any]],
) -> list[str | dict[str, Any]]:
    result: list[str | dict[str, Any]] = []
    for value in values:
        if type(value) is str and value:
            result.append(value)
            continue
        if isinstance(value, Mapping) and value:
            result.append(dict(value))
            continue
        raise ReplacementEffectError(
            "Turn-counter replacement selections must be canonical values"
        )
    return result


def issue_turn_counter_replacement_choice(
    host: TurnCounterCoordinationHost,
    *,
    controller: str,
    held_triggers: Sequence[StackItem],
    selections: Sequence[str | None | Mapping[str, Any]],
    required: ReplacementChoiceRequired,
) -> None:
    """Suspend one CR 714.3c batch before any lore counter is placed."""

    if host.state.phase != "precombat_main" or host.state.step != "main":
        raise ReplacementEffectError(
            "Saga lore replacement ordering requires precombat main"
        )
    if controller != host.state.active_player:
        raise ReplacementEffectError(
            "Saga lore replacement ordering requires the active player"
        )
    if any(not isinstance(item, StackItem) for item in held_triggers):
        raise ReplacementEffectError(
            "Turn-counter held triggers must be typed stack items"
        )
    pending = required.pending
    chooser = pending.choice.chooser
    host.permissions.issue(
        kind="replacement.order",
        role=_PILOT_ROLE,
        actors=[chooser],
        allowed_actions=["choose"],
        payload_by_actor={
            chooser: replacement_choice_payload(pending, required.effects)
        },
        continuation={
            "replacement_resume_kind": "turn_counter_action",
            "turn_action_kind": _SAGA_LORE_ACTION,
            "turn_action_actor": controller,
            "turn_action_frame": _turn_action_frame(host),
            "held_triggers": [item.to_dict() for item in held_triggers],
            "replacement_selections": _canonical_selections(selections),
            "replacement_batch": required.batch.to_dict(),
            "replacement_effects": [
                effect.to_dict() for effect in required.effects
            ],
        },
    )


def coordinate_turn_counter_step(
    host: TurnCounterCoordinationHost,
    controller: str,
    phase: str,
    step: str,
    held_triggers: Sequence[StackItem],
) -> tuple[StackItem, ...] | None:
    return _run_turn_counter_step(host, controller, phase, step, held_triggers)


def _run_turn_counter_step(
    host: TurnCounterCoordinationHost,
    controller: str,
    phase: str,
    step: str,
    held_triggers: Sequence[StackItem],
    *,
    replacement_selections: Sequence[
        str | None | Mapping[str, Any]
    ] = (),
    replacement_event_ids: Sequence[str] | None = None,
) -> tuple[StackItem, ...] | None:
    """Run represented turn-counter actions or pin their CR 616 choice."""

    plan = None
    if (phase, step) == ("precombat_main", "main"):
        state = host.state
        if (state.active_player, state.phase, state.step) != (controller, phase, step):
            raise ReplacementEffectError("Stale precombat callback")
        setup = getattr(host, "main_action_setup", None)
        if setup is None:
            if (state.config.format_name.strip().casefold() in _SCHEME_PROFILES
                    or state.config.archenemy_seat is not None
                    or any(m.get("kind") == _MAIN_MARKER for m in state.annotations)):
                from .schemes import SchemeEngine, SchemeState, _in_scheme_step
                if not (
                    isinstance(host, SchemeEngine)
                    and _in_scheme_step(host)
                    and type(getattr(host, "schemes", None)) is SchemeState
                    and not any(m.get("kind") == _MAIN_MARKER for m in state.annotations)
                ):
                    raise ValueError("Missing private main action setup")
        else:
            if type(setup) is not MainActionSetup:
                raise ValueError("Invalid private main action setup")
            plan = MainActionPlan(controller, state.turn_sequence, state.phase_index, setup)
            held_triggers = plan.begin(
                host, held_triggers, resume=replacement_event_ids is not None,
            )
    try:
        waiting = saga_step_batch(
            host,
            controller,
            phase,
            step,
            held_triggers,
            replacement_selections=replacement_selections,
            replacement_event_ids=replacement_event_ids,
        )
    except ReplacementChoiceRequired as required:
        issue_turn_counter_replacement_choice(
            host,
            controller=controller,
            held_triggers=held_triggers,
            selections=replacement_selections,
            required=required,
        )
        return None
    if plan is not None:
        plan.finish(host, waiting)
    return tuple(waiting)


def complete_ordinary_priority_step_entry(
    host: TurnCounterCoordinationHost,
    held_triggers: Sequence[StackItem],
    *,
    grant_priority: bool = True,
) -> bool:
    """Finish an ordinary step entry after its turn-based actions."""

    active = host.state.active_player
    if active is None:
        raise StateInvariantError("A turn has no active player")
    phase_context = later_main_phase_context(
        phase=host.state.phase, step=host.state.step,
        schedule=host.state.main_phase_combat_schedule,
        inserted_count=host.state.inserted_main_phase_count,
        legacy=host.state.main_phase_extra_combats,
    )
    context = {
        "phase": host.state.phase,
        "step": host.state.step,
        "player": active,
        **phase_context,
    }
    waiting = collect_trigger_items(
        host,
        "step.begin",
        context,
        held_triggers=held_triggers,
    )
    if host._semantic_pause_annotation() is not None:
        return False
    enqueue_trigger_batch(host, waiting)
    if grant_priority:
        host._grant_priority(active)
    return True


def resume_turn_counter_replacement(
    host: TurnCounterCoordinationHost,
    restored: ReplacementContinuation,
    selection: str | Mapping[str, Any],
    *,
    error_type: type[Exception],
) -> None:
    """Resume an immutable turn-counter batch and enter priority once."""

    try:
        if restored.turn_action_kind != _SAGA_LORE_ACTION:
            raise ReplacementEffectError(
                "Turn-counter continuation action is unsupported"
            )
        _validate_turn_action_frame(host, restored.thaw_turn_action_frame())
        validate_counter_event_subjects(host, restored.batch.events)
        held_triggers = tuple(
            StackItem.from_dict(value.to_dict())
            for value in restored.held_triggers
        )
        waiting = _run_turn_counter_step(
            host,
            restored.turn_action_actor,
            host.state.phase,
            host.state.step,
            held_triggers,
            replacement_selections=(
                *restored.replacement_selections,
                selection,
            ),
            replacement_event_ids=tuple(
                event.event_id for event in restored.batch.events
            ),
        )
    except (ReplacementEffectError, ValueError) as exc:
        raise error_type(str(exc)) from exc
    if waiting is not None:
        complete_ordinary_priority_step_entry(
            host,
            waiting,
        )


__all__ = [
    "MainActionPlan",
    "MainActionSetup",
    "complete_ordinary_priority_step_entry",
    "coordinate_turn_counter_step",
    "issue_turn_counter_replacement_choice",
    "resume_turn_counter_replacement",
]
