from __future__ import annotations

"""Resolution and attached-source control through the canonical layer-two owner."""

from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import replace
from typing import Any, Mapping, Protocol, Sequence

from .continuous_effect_model import (
    ContinuousEffect, ContinuousEffectDuration, ContinuousEffectOrigin,
    ContinuousObjectIdentity, ContinuousOperation, Layer,
)
from .continuous_effect_state import (
    ResolutionEffectSource, active_resolution_effects, commit_continuous_effect,
)
from .continuous_effects import order_continuous_effects
from .object_predicate import ObjectQuerySpec
from .source_continuity import SourceContinuityHistory, SourceContinuitySnapshot
from .source_tap_effect import OPTIONAL_SOURCE_CONTROL_UNTAP_VERSION, SOURCE_CONTROL_UNTAP_FIELD, SOURCE_TAP_EFFECT_FIELD
from .source_untap_rule_model import ResolvedSourceUntapRestraint
from .stack_target_change_model import STACK_SPELL_CONTROL_CONTEXT, StackSpellControlHistory
from .model import CONTROL_HISTORY_VERSION
from . import control_history
from .errors import GameRuleError
from .attached_control import static_attachment_control_effects, layer_two_controller_map


class ControlEffectError(ValueError):
    pass


class ControlEffectHost(Protocol):
    state: Any

    @property
    def active_seats(self) -> Sequence[str]: ...
    def _next_ref(self, prefix: str) -> str: ...
    def _next_zone_timestamp(self) -> int: ...
    def _resolve_object(self, actor: str, ref: str, *, zones: set[str]) -> Any: ...
    def _require_seat(self, seat: str, *, in_game: bool) -> None: ...
    def _remove_object_from_combat(self, card: Any, *, reason: str) -> None: ...
    def _log(self, seat: str | None, kind: str, message: str, data: Mapping[str, Any], **kwargs: Any) -> None: ...
    def move_card(self, object_id: str, zone: str, *, reason: str, log: bool) -> Any: ...


_ORIGIN_PREFIX = "control-origin:"
_EFFECT_PREFIX = "control-effect:"
_DURATIONS = {
    ContinuousEffectDuration.UNTIL_END_OF_COMBAT,
    ContinuousEffectDuration.UNTIL_END_OF_TURN,
    ContinuousEffectDuration.UNTIL_END_OF_NEXT_TURN,
    ContinuousEffectDuration.ZONE_OBJECT,
    *(duration for duration in ContinuousEffectDuration if duration.source_bound),
}


def change_control(host: ControlEffectHost, object_id: str, controller: str, *, reason: str = "") -> None:
    """Route current custody through layer two; preserve historical execution."""
    if controller in host.state.eliminated_players:
        card = host.state.cards[object_id]
        if card.zone != "battlefield":
            raise GameRuleError("Only battlefield permanents have controllers")
        return
    if host.state.control_history_version == CONTROL_HISTORY_VERSION:
        card = host.state.cards[object_id]
        gain_control_of_refs(
            host, actor=controller, object_refs=(card.ref,), controller=controller,
            duration=ContinuousEffectDuration.ZONE_OBJECT,
            source=ResolutionEffectSource(stack_ref=f"direct:{card.ref}"),
            reason=reason or "direct control change",
        )
    else:
        before = _capture_control_observers(host)
        event = _commit_control_change(host, object_id, controller, reason=reason)
        _dispatch_control_changes(host, before, (event,))
    from .rules.city_blessing import synchronize_citys_blessing
    synchronize_citys_blessing(host,reason='direct control changed')


_CONTROL_EVENT = "permanent.control_lost"


def _capture_control_observers(host):
    from .trigger_processing import capture_prior_observers

    return capture_prior_observers(host, _CONTROL_EVENT)


def _dispatch_control_changes(host, before, events):
    from .trigger_processing import dispatch_prior_events, enqueue_trigger_batch

    if before is None:
        return
    triggers = []
    dispatch_prior_events(host, before, _CONTROL_EVENT, tuple(event for event in events if event is not None),
                          trigger_batch=triggers)
    enqueue_trigger_batch(host, triggers)


def _commit_control_change(
    host: ControlEffectHost, object_id: str, controller: str, *, reason: str,
) -> dict[str, Any] | None:
    host._require_seat(controller, in_game=True)
    card = host.state.cards[object_id]
    if card.zone != "battlefield":
        raise GameRuleError("Only battlefield permanents have controllers")
    previous = card.controller
    changed_objects = [object_id]
    if previous != controller:
        host._remove_object_from_combat(card, reason="control changed")
        host.state.players[previous].zones["battlefield"].remove(object_id)
        host.state.players[controller].zones["battlefield"].append(object_id)
        card.controller = controller
        from .hideaway_model import has_current_hideaway_source

        if has_current_hideaway_source(card):
            from .rules.hideaway_library import grant_hideaway_control_view

            changed_objects.extend(grant_hideaway_control_view(host, card, controller))
    control_history.record_control_change(
        host.state, card, host._next_zone_timestamp, previous_controller=previous,
    )
    record_source_transition(host, card, control_changed=previous != controller)
    host._log(
        None, "control.change", f"Control of {card.ref} changed {previous} → {controller}.",
        {"object": card.ref, "from": previous, "to": controller, "reason": reason},
        importance=2, changed_objects=changed_objects, changed_players=[previous, controller],
    )
    if previous == controller or card.phased_out:
        return None
    return {
        "schema_version": 1, "card": card.ref, "card_object_identity": card.logical_object_id,
        "controller": previous, "new_controller": controller,
    }


def _stack_control_history(item) -> StackSpellControlHistory:
    raw = item.context.get(STACK_SPELL_CONTROL_CONTEXT)
    history = StackSpellControlHistory(item.controller) if raw is None else StackSpellControlHistory.from_dict(raw)
    if history.controller != item.controller:
        raise ControlEffectError("Current controller and spell control history disagree")
    return history


_resolving_control = ContextVar("resolving_spell_control", default=None)


@contextmanager
def resolving_spell_control(state, item):
    """Bridge stack removal and physical entry without persisting a second history."""
    if STACK_SPELL_CONTROL_CONTEXT not in item.context:
        yield
        return
    history = _stack_control_history(item)
    card = state.cards[item.card_object_id]
    token = _resolving_control.set((state, card.logical_object_id, history))
    try:
        yield
    finally:
        _resolving_control.reset(token)


def commit_spell_control(host, card):
    """CR 110.2b. Retain each acquisition so multiplayer departure unwinds in order."""
    from .stack_resolution_authority_model import permanent_entry_counter

    pending = _resolving_control.get()
    if pending is None or pending[0] is not host.state:
        return
    expected_oid, sep, raw_counter = pending[1].rpartition("@")
    if not sep or not expected_oid or card.object_id != expected_oid:
        return
    expected_counter = permanent_entry_counter(
        int(raw_counter), getattr(host.state, "permanent_entry_identity_version", None),
    )
    if card.logical_object_id != pending[1] and card.zone_change_counter != expected_counter:
        return
    history = pending[2]
    if not history.acquired_controllers or card.controller != history.controller:
        return
    if has_control_origin(host.state, card):
        raise ControlEffectError("Resolving spell already has a battlefield control origin")
    identity = ContinuousObjectIdentity(card.object_id, card.logical_object_id)
    for index, seat in enumerate((history.default_controller, *history.acquired_controllers)):
        effect = _control_effect(
            effect_id=(_EFFECT_PREFIX + host._next_ref("CE") if index else _ORIGIN_PREFIX + card.logical_object_id),
            source_id=card.object_id, timestamp=host._next_zone_timestamp() if index else 0,
            identities=(identity,), controller=seat, duration=ContinuousEffectDuration.ZONE_OBJECT,
        )
        commit_continuous_effect(host.state, effect)


def _apply_stack_control_history(host, spell, history):
    card = host.state.cards.get(spell.card_object_id) if spell.card_object_id is not None else None
    if spell.card_object_id is not None and (card is None or card.zone != "stack"):
        raise ControlEffectError("The selected spell's physical card is unavailable")
    spell.context[STACK_SPELL_CONTROL_CONTEXT] = history.to_dict()
    if spell.controller != history.controller:
        from .cast_lifecycles import expire_granted_suspend_haste

        expire_granted_suspend_haste(spell)
        spell.controller = history.controller
        spell.context["targets_revalidated"] = False
        if card is not None:
            card.controller = history.controller
    return card


def gain_control_of_stack_spell(host: ControlEffectHost, *, stack_ref: str, actor: str,
                                source: ResolutionEffectSource, reason: str) -> str:
    """Transfer current spell control without reopening its cast receipt."""
    host._require_seat(actor, in_game=True)
    spell = next((item for item in host.state.stack if item.ref == stack_ref), None)
    if spell is None or spell.kind not in {"spell", "spell_copy"} or spell.ref == source.stack_ref:
        raise ControlEffectError("Spell control requires a different current stack spell")
    previous = spell.controller
    if previous == actor:
        return spell.ref
    history = _stack_control_history(spell)
    card = _apply_stack_control_history(host, spell, history.acquire(actor))
    host._log(
        actor, "stack.control.change", "Control of a spell changed.",
        {"stack": spell.ref, "from": previous, "to": actor, "source": source.stack_ref, "reason": reason},
        importance=2, changed_objects=[card.object_id] if card is not None else [],
        changed_players=[previous, actor],
    )
    return spell.ref


def settle_departing_control(host: ControlEffectHost, departing_seats: Sequence[str]) -> frozenset[str]:
    """End grants and purge noncards before any residual exile is observed."""
    from .compensated_turn_control import ACTIVE_GRANTS, PENDING_GRANTS, read_turn_control_grants
    from .turn_priority_model import NEXT_TURN_CONTROL_LIFETIME_VERSION_FIELD, TURN_CONTROL_LIFETIME_VERSION_FIELD

    departing = frozenset(departing_seats)
    for player in host.state.players.values():
        stats = player.stats
        for key, lifetime in (
            ("turn_controlled_by", TURN_CONTROL_LIFETIME_VERSION_FIELD),
            ("next_turn_controlled_by", NEXT_TURN_CONTROL_LIFETIME_VERSION_FIELD),
        ):
            if stats.get(key) in departing:
                stats.pop(key)
                stats.pop(lifetime, None)
        for field in (ACTIVE_GRANTS, PENDING_GRANTS):
            grants = read_turn_control_grants(stats, field)
            retained = [grant.to_dict() for grant in grants if grant.controller not in departing]
            if len(retained) != len(grants):
                if retained:
                    stats[field] = retained
                else:
                    stats.pop(field)
    for seat in departing_seats:
        end_player_control_effects(host.state, seat)
    return end_player_stack_control_effects(host, departing_seats, settle_permanents=True)


def end_player_stack_control_effects(host: ControlEffectHost, departing_seats: Sequence[str],
                                     *, settle_permanents: bool = False) -> frozenset[str]:
    """Resolve stack custody before publishing residual exiles."""
    departing = frozenset(departing_seats)
    removed = set()
    residual = []
    for spell in tuple(host.state.stack):
        if STACK_SPELL_CONTROL_CONTEXT not in spell.context:
            if spell.controller in departing:
                if spell.card_object_id is None:
                    removed.add(spell.ref)
                elif host.state.cards[spell.card_object_id].owner not in departing:
                    residual.append(spell.card_object_id)
            continue
        history = _stack_control_history(spell)
        if spell.card_object_id is not None:
            if host.state.cards[spell.card_object_id].owner in departing:
                continue
        elif spell.kind == "spell_copy" and history.default_controller in departing:
            removed.add(spell.ref)
            continue
        if history.controller not in departing and departing.isdisjoint(history.acquired_controllers):
            continue
        after = history.without(departing)
        if after.controller in host.active_seats and after.controller not in departing:
            _apply_stack_control_history(host, spell, after)
        elif spell.card_object_id is None:
            removed.add(spell.ref)
        else:
            residual.append(spell.card_object_id)
    if removed:
        from .rules.event_spell_copy import pin_event_spell_copy_departure

        for spell in host.state.stack:
            if spell.ref in removed:
                pin_event_spell_copy_departure(host, spell)
        # Pin last known information against the complete stack, then
        # remove all noncards before exile can cause further observations.
        host.state.stack[:] = [item for item in host.state.stack if item.ref not in removed]
    if settle_permanents:
        synchronize_control_effects(host, reason="control effect controller left game")
    for object_id in residual:
        if settle_permanents and host.state.cards[object_id].zone != "stack":
            continue
        host.move_card(object_id, "exile", reason="spell control returned to a departed player", log=False)
    return frozenset(removed)


def source_continuity_snapshot(card: Any) -> SourceContinuitySnapshot:
    if card.source_continuity is None:
        card.source_continuity = SourceContinuityHistory()
    return card.source_continuity.snapshot()


def _contains_source_duration(value: Any) -> bool:
    if isinstance(value, Mapping):
        from .source_control_phase_in_model import uses_source_control_phase_out
        from .stack_counter import COUNTERED_ABILITY_SOURCE_LOSS_FIELD

        if uses_source_control_phase_out(value):
            return True
        if value.get("op") == "counter_stack_target" and value.get(COUNTERED_ABILITY_SOURCE_LOSS_FIELD) == 1:
            return True
        if value.get(SOURCE_TAP_EFFECT_FIELD) is True or (
            value.get("op") == "tap" and value.get(SOURCE_CONTROL_UNTAP_FIELD) in (1, OPTIONAL_SOURCE_CONTROL_UNTAP_VERSION)
        ):
            return True
        if value.get("op") == "gain_control":
            try:
                if ContinuousEffectDuration(value.get("duration")).source_bound:
                    return True
            except (TypeError, ValueError):
                pass
        return any(_contains_source_duration(child) for child in value.values())
    if isinstance(value, (list, tuple)):
        return any(_contains_source_duration(child) for child in value)
    return False


def capture_control_duration(host: Any, program: Any, source: Any, logical_id: str | None):
    if program is None or not (
        _contains_source_duration(program.effects) or _contains_source_duration(program.target_schema)
    ):
        return False, None
    current = source is not None and source.logical_object_id == logical_id
    return True, source_continuity_snapshot(source) if current else None


def pin_pending_control_duration(host: Any, item: Any, *, reset: bool = False) -> None:
    """Capture continuity when a represented ability first exists, before priority."""
    if "control_duration_snapshot" in item.context and not reset:
        return
    program = host.semantics.get(item.semantic_key)
    source = host.state.cards.get(item.source_object_id)
    logical_id = item.context.get("source_logical_object_id")
    tracked, snapshot = capture_control_duration(host, program, source, logical_id)
    if not tracked:
        return
    item.context["control_duration_snapshot"] = (
        snapshot.to_dict() if snapshot is not None else None
    )
    item.context.pop("control_duration_resolution_timestamp", None)


def begin_control_duration_resolution(host: Any, item: Any) -> None:
    if "control_duration_snapshot" in item.context:
        if "control_duration_resolution_timestamp" not in item.context:
            item.context["control_duration_resolution_timestamp"] = host._next_zone_timestamp()


def record_source_transition(
    host: ControlEffectHost, card: Any, *, control_changed: bool = False,
    previous_tapped: bool | None = None, previous_phased_out: bool | None = None,
) -> None:
    """Observe real transitions only for sources whose new abilities track them."""
    history = card.source_continuity
    if history is None:
        return
    updates = {}
    if control_changed:
        updates.update(control_epoch=history.control_epoch + 1,
                       last_control_timestamp=host._next_zone_timestamp())
    if previous_tapped is not None and previous_tapped != card.tapped:
        if previous_tapped:
            updates["untap_epoch"] = history.untap_epoch + 1
        else:
            updates["last_tap_timestamp"] = host._next_zone_timestamp()
    if previous_phased_out is not None and previous_phased_out != card.phased_out:
        if card.phased_out:
            updates["phase_epoch"] = history.phase_epoch + 1
        else:
            updates["last_phase_in_timestamp"] = host._next_zone_timestamp()
    if updates:
        card.source_continuity = replace(history, **updates)
    if control_changed or (previous_phased_out is False and card.phased_out):
        from .soulbond_state import end_pairs_containing
        end_pairs_containing(host, (card.object_id,), reason='paired object changed control or phased out')


def _current_duration_source(
    state: Any, source: ResolutionEffectSource | ContinuousObjectIdentity, *, include_phased: bool = False,
) -> Any | None:
    card = state.cards.get(source.object_id)
    if (card is None or card.logical_object_id != source.logical_object_id
            or card.zone != "battlefield" or (card.phased_out and not include_phased)):
        return None
    return card


def _duration_condition(
    card: Any, duration: ContinuousEffectDuration, controller: str,
    snapshot: SourceContinuitySnapshot, *, resolution_timestamp: int | None = None,
    projected_controller: str | None = None,
) -> bool:
    if duration.requires_source_controller and (projected_controller or card.controller) != controller:
        return False
    if duration.requires_tapped_source and not card.tapped:
        return False
    history = card.source_continuity
    if history is None:
        raise ControlEffectError("Duration source continuity is unavailable")
    continuous = (history.phase_epoch == snapshot.phase_epoch
                  and (not duration.requires_source_controller or history.control_epoch == snapshot.control_epoch)
                  and (not duration.requires_tapped_source or history.untap_epoch == snapshot.untap_epoch))
    if continuous:
        return True
    # CR 611.2b permits a duration to begin again during this resolution,
    # before the control instruction first applies. Already committed effects
    # pass no resolution timestamp and therefore never restart.
    beginnings = [history.last_phase_in_timestamp]
    if duration.requires_source_controller:
        beginnings.append(history.last_control_timestamp)
    if duration.requires_tapped_source:
        beginnings.append(history.last_tap_timestamp)
    return resolution_timestamp is not None and max(beginnings) > resolution_timestamp


def prepare_tapped_source_duration(
    state: Any, source: ResolutionEffectSource | ContinuousObjectIdentity, snapshot: SourceContinuitySnapshot | None,
    resolution_timestamp: int,
) -> SourceContinuitySnapshot | None:
    card = _current_duration_source(state, source)
    if card is None:
        return None
    if snapshot is None:
        raise ControlEffectError("Tapped-source duration requires its retained continuity")
    if not _duration_condition(
        card, ContinuousEffectDuration.UNTIL_SOURCE_LEAVES_OR_UNTAPS, card.controller,
        snapshot, resolution_timestamp=resolution_timestamp,
    ):
        return None
    return card.source_continuity.snapshot()


def prepare_source_presence_duration(state, source):
    card = _current_duration_source(state, source)
    return source_continuity_snapshot(card) if card is not None else None


def prepare_tracked_source_presence_duration(
    state: Any, source: ResolutionEffectSource, snapshot: SourceContinuitySnapshot | None,
    resolution_timestamp: int | None,
) -> SourceContinuitySnapshot | None:
    card = _current_duration_source(state, source)
    if card is None:
        return None
    if not isinstance(snapshot, SourceContinuitySnapshot) or type(resolution_timestamp) is not int:
        raise ControlEffectError("Tracked source-presence duration requires its original continuity")
    if not _duration_condition(
        card, ContinuousEffectDuration.UNTIL_SOURCE_LEAVES, card.controller,
        snapshot, resolution_timestamp=resolution_timestamp,
    ):
        return None
    return card.source_continuity.snapshot()


def prepare_controlled_source_untap_duration(
    state: Any, source: ContinuousObjectIdentity, snapshot: SourceContinuitySnapshot | None,
    resolution_timestamp: int, controller: str,
) -> SourceContinuitySnapshot | None:
    card = _current_duration_source(state, source)
    if card is None:
        return None
    if not isinstance(snapshot, SourceContinuitySnapshot):
        raise ControlEffectError("Controlled-source untap duration requires its original continuity")
    if not _duration_condition(
        card, ContinuousEffectDuration.UNTIL_SOURCE_CONTROL_CHANGES, controller,
        snapshot, resolution_timestamp=resolution_timestamp,
    ):
        return None
    return card.source_continuity.snapshot()


def source_battlefield_exit_pending(state: Any, source: ContinuousObjectIdentity) -> bool:
    return _current_duration_source(state, source, include_phased=True) is not None


def characteristic_source_duration_is_current(state, source, snapshot, duration):
    if duration is ContinuousEffectDuration.UNTIL_SOURCE_BATTLEFIELD_EXIT:
        return source_battlefield_exit_pending(state, source)
    card = _current_duration_source(state, source)
    return card is not None and _duration_condition(card, duration, card.controller, snapshot)


def tapped_source_duration_is_current(
    state: Any, source: ContinuousObjectIdentity, snapshot: SourceContinuitySnapshot,
) -> bool:
    return characteristic_source_duration_is_current(
        state, source, snapshot, ContinuousEffectDuration.UNTIL_SOURCE_LEAVES_OR_UNTAPS,
    )


def controlled_source_duration_is_current(state, source, snapshot, controller):
    card = _current_duration_source(state, source)
    return card is not None and _duration_condition(
        card, ContinuousEffectDuration.UNTIL_SOURCE_CONTROL_CHANGES, controller, snapshot,
    )


def controlled_declaration_source_is_current(state, binding):
    return binding is None or controlled_source_duration_is_current(
        state, binding.identity, binding.history, binding.controller,
    )


def source_untap_restraint_is_current(state: Any, effect: ResolvedSourceUntapRestraint) -> bool:
    if effect.duration_controller is None:
        return tapped_source_duration_is_current(state, effect.duration_source, effect.duration_history)
    return controlled_source_duration_is_current(
        state, effect.duration_source, effect.duration_history, effect.duration_controller,
    )


def has_control_origin(state: Any, card: Any) -> bool:
    """Whether this incarnation has a journaled initial controller."""
    key = _ORIGIN_PREFIX + card.logical_object_id
    return any(effect.effect_id == key for effect in state.continuous_effects or ())


def _control_effect(
    *, effect_id: str, source_id: str, timestamp: int,
    identities: tuple[ContinuousObjectIdentity, ...], controller: str,
    duration: ContinuousEffectDuration,
    duration_source: ContinuousObjectIdentity | None = None,
    duration_controller: str | None = None,
    duration_history: SourceContinuitySnapshot | None = None,
    controller_cleanup_turn: int | None = None,
) -> ContinuousEffect:
    return ContinuousEffect(
        effect_id=effect_id, source_id=source_id, layer=Layer.CONTROL,
        sublayer="2", timestamp=timestamp,
        operations=(ContinuousOperation("set_controller", controller),),
        origin=ContinuousEffectOrigin.RESOLUTION, duration=duration,
        applies=ObjectQuerySpec(zones=("battlefield",)), locked_objects=identities,
        duration_source=duration_source, duration_controller=duration_controller,
        duration_history=duration_history,
        controller_cleanup_turn=controller_cleanup_turn,
    )


def gain_control_of_refs(
    host: ControlEffectHost, *, actor: str, object_refs: Sequence[str],
    controller: str, duration: ContinuousEffectDuration,
    source: ResolutionEffectSource, reason: str,
    history_snapshot: SourceContinuitySnapshot | None = None,
    resolution_timestamp: int | None = None,
) -> tuple[str, ...]:
    """Retain the one-recipient public contract over the shared batch owner."""
    if controller not in host.active_seats:
        # Resolution may outlive its chosen recipient. Unknown references
        # and stale principals still fail validation.
        if actor in host.active_seats and controller in host.state.eliminated_players:
            return ()
        raise ControlEffectError('Resolution control requires active principals')
    return gain_control_of_assignments(host,actor=actor,
        assignments=tuple((ref,controller) for ref in object_refs),duration=duration,source=source,reason=reason,
        history_snapshot=history_snapshot,resolution_timestamp=resolution_timestamp)


def gain_control_of_assignments(
    host: ControlEffectHost, *, actor: str, assignments: Sequence[tuple[str,str]],
    duration: ContinuousEffectDuration, source: ResolutionEffectSource, reason: str,
    history_snapshot: SourceContinuitySnapshot | None = None,
    resolution_timestamp: int | None = None,
) -> tuple[str, ...]:
    """Lock the whole original set before any control acquisition commits."""
    if duration not in _DURATIONS or not isinstance(duration, ContinuousEffectDuration):
        raise ControlEffectError("Resolution control duration is unsupported")
    if actor not in host.active_seats:
        raise ControlEffectError("Resolution control requires active principals")
    if not isinstance(source, ResolutionEffectSource):
        raise ControlEffectError("Resolution control requires typed source identity")
    if type(reason) is not str or not reason:
        raise ControlEffectError("Resolution control requires a reason")
    if resolution_timestamp is not None and (type(resolution_timestamp) is not int or resolution_timestamp < 0):
        raise ControlEffectError("Resolution control timestamp is malformed")
    journal = host.state.continuous_effects
    if journal is None:
        raise ControlEffectError("Resolution control journal is unavailable")
    if host.state.control_history_version != CONTROL_HISTORY_VERSION:
        raise ControlEffectError("Resolution control requires current retained custody history")
    assignments=tuple(assignments)
    if any(not isinstance(entry,(tuple,list)) or len(entry)!=2
            or type(entry[1]) is not str or entry[1] not in host.active_seats for entry in assignments):
        raise ControlEffectError('Resolution control assignments require active acquiring players')
    refs = tuple(ref for ref,_controller in assignments)
    if any(type(ref) is not str or not ref for ref in refs) or len(set(refs)) != len(refs):
        raise ControlEffectError("Resolution control subjects must be unique references")
    cards = tuple(host._resolve_object(actor, ref, zones={"battlefield"}) for ref in refs)
    if any(card.phased_out for card in cards):
        raise ControlEffectError("Resolution control cannot select phased-out objects")
    identities = tuple(ContinuousObjectIdentity(card.object_id, card.logical_object_id)
                       for card in cards)
    if len(set(identities)) != len(identities):
        raise ControlEffectError("Resolution control subjects must be unique incarnations")
    if not identities:
        return ()
    source_card = None
    if duration.source_bound:
        source_card = _current_duration_source(host.state, source)
        if source_card is None:
            return ()
        if not isinstance(history_snapshot, SourceContinuitySnapshot):
            raise ControlEffectError("Source-bound control requires its retained original continuity")
        if not _duration_condition(source_card, duration, actor, history_snapshot,
                                   resolution_timestamp=resolution_timestamp):
            return ()

    # Initial custody is a zero-timestamp layer-two input, independent of a
    # card's owner. It survives effect expiration and never gives a departing
    # player control as an effect (CR 800.4a).
    origins = tuple(
        _control_effect(
            effect_id=_ORIGIN_PREFIX + card.logical_object_id,
            source_id=card.object_id, timestamp=0, identities=(identity,),
            controller=card.controller,
            duration=ContinuousEffectDuration.ZONE_OBJECT,
        )
        for card, identity in zip(cards, identities, strict=True)
        if not has_control_origin(host.state, card)
    )
    grouped={}
    for identity,(_ref,controller) in zip(identities,assignments,strict=True):
        grouped.setdefault(controller,[]).append(identity)
    prototypes=tuple(_control_effect(
        effect_id='control-prototype',source_id=source.object_id or source.stack_ref,
        timestamp=0,identities=tuple(affected),controller=controller,duration=duration,
        duration_source=(ContinuousObjectIdentity(source_card.object_id,source_card.logical_object_id) if source_card is not None else None),
        duration_controller=actor if duration.requires_source_controller else None,
        duration_history=source_card.source_continuity.snapshot() if source_card is not None else None,
        controller_cleanup_turn=(host.state.players[controller].turns_begun + 1
                                 if duration is ContinuousEffectDuration.UNTIL_END_OF_NEXT_TURN else None),
    ) for controller,affected in grouped.items())
    effect_ids=tuple(_EFFECT_PREFIX+host._next_ref('CE') for _prototype in prototypes)
    timestamp=host._next_zone_timestamp()
    effects=tuple(replace(prototype,effect_id=effect_id,timestamp=timestamp)
        for prototype,effect_id in zip(prototypes,effect_ids,strict=True))
    additions = (*origins,*effects)
    ids = tuple(value.effect_id for value in additions)
    if len(set(ids)) != len(ids) or set(ids).intersection(value.effect_id for value in journal):
        raise ControlEffectError("Resolution control journal identity is already committed")
    for value in additions:
        commit_continuous_effect(host.state, value)
    for card in cards:
        temporary = card.annotations.get("until_end_of_turn")
        if isinstance(temporary, dict):
            temporary.pop("control_previous", None)
    synchronize_control_effects(host, reason=reason)
    return tuple(card.ref for card in cards)


def execute_permanent_control_exchange(host: ControlEffectHost, intent: Any):
    """Lock both current controllers before committing the two layer-two grants."""
    from .rules.committed_quantity_followups import CommittedQuantityFollowup
    from .rules.creature_exchange_payment import energy_exchange_followup

    empty = CommittedQuantityFollowup(()) if intent.energy_followup else ()
    try:
        left, right = (
            host._resolve_object(intent.actor, ref, zones={"battlefield"}) for ref in intent.references
        )
    except GameRuleError:
        return empty
    if (left.phased_out or right.phased_out or left.controller == right.controller
            or left.controller not in host.active_seats or right.controller not in host.active_seats):
        return empty
    committed = gain_control_of_assignments(
        host, actor=intent.actor, assignments=((left.ref, right.controller), (right.ref, left.controller)),
        duration=ContinuousEffectDuration.ZONE_OBJECT, source=intent.source, reason=intent.reason,
    )
    if intent.energy_followup:
        return energy_exchange_followup(intent, right, committed=committed)
    return committed


def execute_owner_control_restoration(host: Any,intent: Any) -> tuple[str,...]:
    """Freeze all owners and incarnations before one layer-two synchronization."""
    from .continuous_effect_state import matching_battlefield_objects
    from .owner_control_model import OwnerControlSpec
    if not isinstance(intent.spec,OwnerControlSpec):raise ControlEffectError('Owner control requires its typed scope')
    cards=matching_battlefield_objects(host,intent.spec.predicate())
    assignments=tuple((card.ref,card.owner) for card in cards if card.owner in host.active_seats)
    return gain_control_of_assignments(host,actor=intent.actor,assignments=assignments,
        duration=ContinuousEffectDuration.ZONE_OBJECT,source=intent.source,reason=intent.reason)


def execute_recipient_control_set(host: Any,intent: Any) -> tuple[str,...]:
    """Capture the resolving actor's current set, excluding the original source."""
    from .continuous_effect_state import matching_battlefield_objects
    query=ObjectQuerySpec(zones=('battlefield',),controller=intent.actor,exclude_ref=intent.exclude_source_ref)
    cards=matching_battlefield_objects(host,query)
    return gain_control_of_refs(host,actor=intent.actor,object_refs=tuple(card.ref for card in cards),
        controller=intent.controller,duration=ContinuousEffectDuration.ZONE_OBJECT,source=intent.source,reason=intent.reason)


def _controller_map(host: ControlEffectHost, journal: Sequence[ContinuousEffect], static: Sequence[ContinuousEffect]) -> dict[str, str]:
    controllers=layer_two_controller_map(host,journal,static)
    if any(type(controller) is not str or controller not in host.state.players for controller in controllers.values()):
        raise ControlEffectError("Layer-two control has an unavailable principal")
    return controllers


def _establish_static_control_origins(host: ControlEffectHost, static: Sequence[ContinuousEffect]) -> None:
    """Retain initial custody before a live static attachment changes it."""
    for effect in static:
        identity=effect.related_object
        if identity is None:continue
        card=host.state.cards.get(identity.object_id)
        if card is None or card.logical_object_id!=identity.logical_object_id or has_control_origin(host.state,card):continue
        commit_continuous_effect(host.state,_control_effect(effect_id=_ORIGIN_PREFIX+identity.logical_object_id,
            source_id=card.object_id,timestamp=0,identities=(identity,),controller=card.controller,
            duration=ContinuousEffectDuration.ZONE_OBJECT))


def _expired_source_duration(
    host: ControlEffectHost, effect: ContinuousEffect, controllers: dict[str, str],
) -> bool:
    source = host.state.cards.get(effect.duration_source.object_id)
    if (source is None or source.zone != "battlefield" or source.phased_out
            or source.logical_object_id != effect.duration_source.logical_object_id):
        return True
    projected = controllers.get(source.object_id, source.controller)
    if projected not in host.active_seats:
        return True
    return not _duration_condition(
        source, effect.duration, effect.duration_controller or projected,
        effect.duration_history, projected_controller=projected,
    )


def _next_source_expiration(host: ControlEffectHost, ending: Sequence[ContinuousEffect]) -> ContinuousEffect:
    """Settle a changing source before a duration depending on that source."""
    candidates = []
    for effect in ending:
        source = host.state.cards.get(effect.duration_source.object_id)
        source_is_current = (source is not None and source.zone == "battlefield"
                             and not source.phased_out
                             and source.logical_object_id == effect.duration_source.logical_object_id)
        prerequisites = tuple(
            other.effect_id for other in ending
            if source_is_current and other.effect_id != effect.effect_id
            and effect.duration_source in other.locked_objects
        )
        candidates.append(replace(effect, depends_on=prerequisites))
    ordered, _cycles = order_continuous_effects(
        candidates, dependency_order_version=getattr(host.state, "continuous_dependency_order_version", None),
    )
    return next(effect for effect in ending if effect.effect_id == ordered[0].effect_id)


def _expired_characteristic_source_duration(state, effect) -> bool:
    from .declaration_rule_effects import ResolutionDeclarationRuleEffect

    if isinstance(effect, ResolutionDeclarationRuleEffect):
        return not controlled_declaration_source_is_current(state, effect.controlled_source)
    if isinstance(effect, ResolvedSourceUntapRestraint):
        return not source_untap_restraint_is_current(state, effect)
    return (isinstance(effect, ContinuousEffect) and effect.layer is not Layer.CONTROL
            and effect.duration_source is not None
            and not characteristic_source_duration_is_current(
                state, effect.duration_source, effect.duration_history, effect.duration,
            ))


def synchronize_control_effects(host: ControlEffectHost, *, reason: str) -> bool:
    """Compute monotonic source expiration before committing resulting custody."""
    if host.state.control_history_version != CONTROL_HISTORY_VERSION:
        return False
    static=static_attachment_control_effects(host)
    _establish_static_control_origins(host,static)
    journal = host.state.continuous_effects
    if not journal:
        return _exile_phased_permanents_without_live_custody(host, (), static)
    retained = [effect for effect in journal if not _expired_characteristic_source_duration(host.state, effect)]
    expired_characteristic_durations = len(retained) != len(journal)
    expired = []
    # Each changing pass removes at least one source-bound effect. Expired
    # durations never reappear, so source cycles terminate without guessing.
    for _ in range(len(journal) + 1):
        controllers = _controller_map(host, retained, static)
        ending = [effect for effect in retained if isinstance(effect, ContinuousEffect) and effect.layer is Layer.CONTROL
                  and effect.duration.source_bound
                  and _expired_source_duration(host, effect, controllers)]
        if not ending:
            break
        # Removing every currently false duration can expose a transient
        # controller that never commits. Reevaluate after the prerequisite,
        # using the existing dependency/timestamp owner (CR 613.8b-c).
        next_ending = _next_source_expiration(host, ending)
        expired.append(next_ending)
        retained = [effect for effect in retained if effect.effect_id != next_ending.effect_id]
    else:
        raise ControlEffectError("Source-bound control did not converge")
    changes = {object_id: (controller if controller in host.active_seats else None)
               for object_id, controller in controllers.items()
               if controller != host.state.cards[object_id].controller or controller not in host.active_seats}
    dependencies = {object_id: set() for object_id in changes}
    for effect in expired:
        source_id = effect.duration_source.object_id
        if source_id in changes:
            for target in effect.locked_objects:
                if target.object_id in changes and target.object_id != source_id:
                    dependencies[target.object_id].add(source_id)
    order = []
    pending = set(changes)
    while pending:
        ready = [object_id for object_id in pending if not dependencies[object_id].intersection(pending)]
        if not ready:
            ready = list(pending)
        ready.sort(key=lambda object_id: (host.state.cards[object_id].ref, object_id))
        order.extend(ready)
        pending.difference_update(ready)
    before = _capture_control_observers(host) if changes else None
    control_events = []
    journal[:] = retained
    # Restore all surviving grants before the first exile observes custody.
    for object_id in sorted(order, key=lambda oid: changes[oid] is None):
        card = host.state.cards[object_id]
        if card.zone != "battlefield":
            continue
        controller = changes[object_id]
        if controller is None:
            host.move_card(object_id, "exile", reason="control returned to a player who left", log=True)
        else:
            control_events.append(_commit_control_change(host, object_id, controller, reason=reason))
    _dispatch_control_changes(host, before, control_events)
    phased_exiled = _exile_phased_permanents_without_live_custody(host, journal, static)
    from .rules.city_blessing import synchronize_citys_blessing
    city_changed=synchronize_citys_blessing(host,reason='control changes committed')
    return bool(changes or expired or expired_characteristic_durations or phased_exiled or city_changed)


def _exile_phased_permanents_without_live_custody(host, journal, static):
    """Resolve CR 800.4a/c even when an object is absent from ordinary layer reads."""
    if not host.state.eliminated_players:
        return False
    phased = {card.object_id: card for card in host.state.cards.values() if card.phasing_record is not None}
    if not phased:
        return False
    controllers = layer_two_controller_map(host, journal, static, phased_targets=phased)
    departed_custody = [
        card for oid, card in phased.items()
        if controllers.get(oid, card.controller) not in host.active_seats
    ]
    from .zone_transitions import ZoneTransitionOwner

    owner = ZoneTransitionOwner(host)
    for card in sorted(departed_custody, key=lambda value: (value.ref, value.object_id)):
        owner.move_card(card.object_id, "exile", reason="control returned to a player who left",
                        log=False, defer_control_sync=True)
    return bool(departed_custody)


def end_player_control_effects(state: Any, seat: str) -> int:
    """End control granted to a departing player, preserving initial custody."""
    journal = state.continuous_effects
    if journal is None or state.control_history_version != CONTROL_HISTORY_VERSION:
        return 0
    retained = [
        effect for effect in journal
        if not (isinstance(effect, ContinuousEffect) and effect.layer is Layer.CONTROL
                and effect.effect_id.startswith(_EFFECT_PREFIX)
                and any(operation.op == "set_controller" and operation.value == seat
                        for operation in effect.operations))
    ]
    ended = len(journal) - len(retained)
    state.continuous_effects = retained
    return ended


def control_set_query_is_closed(query: ObjectQuerySpec, *, actor: str) -> bool:
    from .rules.resolution_characteristic_shapes import fixed_resolution_characteristic_set_is_closed
    if query.owner is not None:
        return query == ObjectQuerySpec(zones=("battlefield",), owner=actor)
    if query.controller not in {None, actor} or query.excluded_controllers not in {(), (actor,)}:
        return False
    return fixed_resolution_characteristic_set_is_closed(query)


def _execute_two_controller_creature_transfer(host, intent):
    from .continuous_effect_state import (
        matching_battlefield_objects, ResolutionContinuousComponent,
        create_resolution_continuous_effect_components,
    )
    from .tap_state import untap_permanent, dispatch_tap_state_group

    if intent.actor not in host.active_seats or intent.opponent not in host.active_seats:
        raise ControlEffectError("Two-controller creature transfer requires both legal participants")
    counterpart = {intent.actor: intent.opponent, intent.opponent: intent.actor}

    def current_groups():
        return tuple(card for card in matching_battlefield_objects(host, intent.predicate)
                     if card.controller in counterpart)

    changed = tuple(card for card in current_groups()
                    if untap_permanent(host, card, actor=intent.actor, reason=intent.reason))
    dispatch_tap_state_group(host, changed, tapped=False, reason=intent.reason)
    # Untapping a source can end a control effect. The next instruction reads
    # the newly current controllers before either participant gains control.
    cards = current_groups()
    if not cards:
        return ()
    assignments = tuple((card.ref, counterpart[card.controller]) for card in cards)
    refs = gain_control_of_assignments(
        host, actor=intent.actor, assignments=assignments, duration=intent.duration,
        source=intent.source, reason=intent.reason,
    )
    create_resolution_continuous_effect_components(
        host, source=intent.source, targets=cards,
        components=(ResolutionContinuousComponent(
            Layer.ABILITY, "6", (ContinuousOperation("add_ability", "Haste"),),
        ),), duration=intent.duration,
    )
    return refs


def execute_source_upkeep_handoff(host, intent) -> tuple[str, ...]:
    from .sacrifice_prohibition_model import ResolvedSacrificeProhibition, sacrifice_is_prohibited
    from .tap_state import dispatch_tap_state_group, untap_permanent

    stack = next((item for item in host.state.stack if item.ref == intent.source.stack_ref), None)
    if (stack is None or stack.controller != intent.actor or stack.kind != "triggered_ability"
            or stack.context.get("currently_resolving") is not True
            or stack.context.get("event") != "step.begin" or stack.context.get("step") != "upkeep"
            or stack.context.get("player") != intent.controller
            or stack.source_object_id != intent.source.object_id
            or stack.context.get("source_logical_object_id") != intent.source.logical_object_id):
        raise ControlEffectError("The handoff must use its original resolving upkeep trigger")
    card = _current_duration_source(host.state, intent.source)
    if card is None or card.ref != intent.object_ref:
        return ()
    # CR 800.4b suppresses only the transfer. The shared recipient check
    # distinguishes a departure from an unknown seat before the other steps.
    gain_control_of_refs(
        host, actor=intent.actor, object_refs=(card.ref,), controller=intent.controller,
        duration=intent.duration, source=intent.source, reason=intent.reason,
    )
    if untap_permanent(host, card, actor=intent.actor, reason=intent.reason):
        dispatch_tap_state_group(host, (card,), tapped=False, reason=intent.reason)
    types, _, _ = host._type_parts(str(host._effective_card_data(card).get("type_line") or ""))
    if "creature" in types:
        host.apply_effect({"op": "goad", "card": card.ref, "reason": intent.reason}, actor=intent.actor)
    if not sacrifice_is_prohibited(host.state, card):
        commit_continuous_effect(host.state, ResolvedSacrificeProhibition(
            effect_id=f"cannot-sacrifice:{intent.source.stack_ref}", timestamp=host._next_zone_timestamp(),
            subject=ContinuousObjectIdentity(card.object_id, card.logical_object_id),
        ))
    return (card.ref,)


def execute_single_control_intent(host: Any, intent: Any):
    """Apply one retained control intent through its rules owner."""
    from .semantic_runtime.control_intents import (
        GainSpellControlIntent, ReflexiveSourceControlIntent, UpkeepSourceHandoffIntent,
    )

    if isinstance(intent, ReflexiveSourceControlIntent):
        from .rules.source_control_reflexive import commit_source_control_reflexive

        return commit_source_control_reflexive(host, intent)
    if isinstance(intent, UpkeepSourceHandoffIntent):
        return execute_source_upkeep_handoff(host, intent)
    if isinstance(intent, GainSpellControlIntent):
        # A retained transfer can outlive its recipient. The direct command
        # still requires a live actor and the resolution produces no receipt.
        if intent.actor in host.state.eliminated_players:
            return ()
        return gain_control_of_stack_spell(
            host, stack_ref=intent.object_ref, actor=intent.actor, source=intent.source, reason=intent.reason,
        )
    identity = getattr(intent, "recipient_identity", None)
    if identity is not None:
        card = host.state.cards.get(identity.object_id)
        if (card is None or card.ref != intent.object_ref or card.zone != "battlefield" or card.phased_out
                or card.logical_object_id != identity.logical_object_id):
            return ()
    return gain_control_of_refs(
        host, actor=intent.actor, object_refs=(intent.object_ref,),
        controller=intent.controller, duration=intent.duration,
        source=intent.source, reason=intent.reason,
        history_snapshot=intent.history_snapshot,
        resolution_timestamp=intent.resolution_timestamp,
    )


def execute_control_set(host: Any, intent: Any) -> tuple[str, ...]:
    """Retain this instruction's complete set across its printed substeps."""
    from .continuous_effect_state import (
        matching_battlefield_objects, ResolutionContinuousComponent,
        create_resolution_continuous_effect_components,
    )
    from .tap_state import untap_permanent, dispatch_tap_state_group
    from .semantic_runtime.control_intents import GainControlSetIntent
    if not isinstance(intent, GainControlSetIntent):
        raise ControlEffectError("Control-set execution requires a typed retained intent")
    if intent.opponent is not None:
        return _execute_two_controller_creature_transfer(host, intent)
    if intent.damaged_player is not None:
        if intent.damaged_player not in host.active_seats:
            return ()
    elif intent.target_refs is None and not control_set_query_is_closed(intent.predicate, actor=intent.actor):
        raise ControlEffectError("Control-set query is outside the public closed family")
    cards = matching_battlefield_objects(host, intent.predicate)
    if intent.target_refs is not None:
        by_ref = {card.ref: card for card in cards}
        if any(ref not in by_ref for ref in intent.target_refs):
            raise ControlEffectError("A revalidated creature target is no longer present")
        cards = tuple(by_ref[ref] for ref in intent.target_refs)
    identities = tuple(ContinuousObjectIdentity(card.object_id, card.logical_object_id) for card in cards)
    for step in intent.steps:
        current = tuple(
            host.state.cards[identity.object_id] for identity in identities
            if identity.object_id in host.state.cards
            and host.state.cards[identity.object_id].logical_object_id == identity.logical_object_id
            and host.state.cards[identity.object_id].zone == "battlefield"
            and not host.state.cards[identity.object_id].phased_out
        )
        if step == "gain_control":
            gain_control_of_refs(
                host, actor=intent.actor, object_refs=tuple(card.ref for card in current),
                controller=intent.controller, duration=intent.duration,
                source=intent.source, reason=intent.reason,
            )
        elif step == "untap":
            changed = tuple(card for card in current if untap_permanent(
                host, card, actor=intent.actor, reason=intent.reason,
            ))
            dispatch_tap_state_group(host, changed, tapped=False, reason=intent.reason)
        elif step == "haste":
            create_resolution_continuous_effect_components(
                host, source=intent.source, targets=current,
                components=(ResolutionContinuousComponent(
                    Layer.ABILITY, "6", (ContinuousOperation("add_ability", "Haste"),),
                ),),
            )
        else:
            raise ControlEffectError("Control-set instruction step is unsupported")
    return tuple(card.ref for card in cards)
