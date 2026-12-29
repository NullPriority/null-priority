from __future__ import annotations

import copy
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Literal, Protocol, TYPE_CHECKING

from .ability_fragments import canonical_ability_fragments
from .delayed_triggers import (
    delayed_stack_source, materialize_delayed_trigger, turn_creature_cast_draw_matches, turn_creature_cast_draw_occurrence_context,
)
from .turn_creature_cast_draw_model import TURN_CREATURE_CAST_DRAW_FIELD
from .rules.next_creature_cast_entry import (
    FIELD as NEXT_CREATURE_CAST_ENTRY, bind_next_creature_cast_entry_occurrence,
    next_creature_cast_entry_matches,
)
from .errors import GameRuleError, StateInvariantError
from .model import CardInstance, DelayedTrigger, StackItem
from .trigger_occurrence_observations import trigger_occurrence_observations as trigger_occurrence_observations
from .trigger_participation import WardSpec
from .trigger_targeting import begin_pending_trigger_target_selection
from .trigger_batches import (
    PendingTriggerBatch,
    PendingTriggerItem,
    TriggerBatchError,
    trigger_target_selection_pending,
    begin_pending_trigger_placement,
    complete_pending_trigger_group,
    create_pending_trigger_batch,
    equivalent_untargeted_trigger_refs,
    merge_pending_trigger_batch,
)


if TYPE_CHECKING:
    from .zone_trigger_processing import DepartureTriggerSnapshot
    from .trigger_discovery import TriggerDiscoveryHost


class TriggerProcessingHost(Protocol):
    """Narrow authoritative services around the pure CR 603.3 owner."""

    state: Any
    active_seats: Sequence[str]
    seats: Sequence[str]
    permissions: Any

    def apnap_order(self) -> Sequence[str]: ...

    def _dispatch_semantic_event(
        self,
        event_kind: str,
        context: Mapping[str, Any],
        *,
        trigger_batch: list[StackItem],
    ) -> Any: ...

    def _semantic_pause_annotation(self) -> Any: ...

    def _next_ref(self, prefix: str) -> str: ...

    def _stable_runtime_id(self, kind: str, ref: str) -> str: ...

    def _grant_priority(self, seat: str | None) -> None: ...

    def _effective_card_data(
        self, card: str | CardInstance
    ) -> Mapping[str, Any]: ...

    def _resolve_object(
        self, actor: str, ref: str, *, zones: set[str]
    ) -> CardInstance: ...

    def display_name(self, object_id: str) -> str: ...

    def _log(self, *args: Any, **kwargs: Any) -> None: ...


@dataclass(frozen=True, slots=True)
class DelayedTriggerOrigin:
    """Source and controller at creation, independent of subsequent zone changes."""

    kind: Literal["spell", "ability", "replacement", "permission"]
    controller: str
    object_id: str
    logical_id: str
    announced_x: int | None = None

    def __post_init__(self) -> None:
        if self.kind not in ("spell", "ability", "replacement", "permission") or any(
            type(value) is not str or not value.strip()
            for value in (self.controller, self.object_id, self.logical_id)
        ):
            raise GameRuleError("Delayed trigger requires an exact creation source and controller")

    @classmethod
    def resolving(cls, item: StackItem, *, spell: CardInstance | None = None) -> DelayedTriggerOrigin:
        if item.context.get("currently_resolving") is not True:
            raise GameRuleError("Delayed trigger requires a resolving stack item")
        if item.kind in ("spell", "spell_copy"):
            if (spell is None or spell.object_id != item.card_object_id
                    or (item.kind == "spell_copy") != spell.is_spell_copy
                    or spell.zone != "stack" or spell.controller != item.controller):
                raise GameRuleError("Delayed trigger requires the original resolving spell")
            return cls("spell", item.controller, spell.object_id, spell.logical_object_id, item.x_value)
        if item.kind not in ("activated_ability", "triggered_ability", "triggered_ability_copy") or spell is not None:
            raise GameRuleError("Unsupported delayed trigger creator")
        if item.kind == "triggered_ability_copy":
            _require_copy_parent(item)
        source = item.source_object_id
        logical = item.context.get("source_logical_object_id")
        if not source or not logical:
            raise GameRuleError("Resolving ability lost its original source")
        # Activation commit stores announced cost X separately from effect
        # context. Triggered abilities may themselves have inherited X.
        chosen = item.x_value if item.kind == "activated_ability" else None
        return cls("ability", item.controller, source, logical, chosen)

    def bind_draws(self, template: dict[str, Any]) -> None:
        """Freeze only the closed draw-count expression, never arbitrary text."""
        context = template.get("context", {})
        effects = context.get("dynamic_effects")
        if not isinstance(effects, (list, tuple)):
            return
        bound = list(effects)
        for index, effect in enumerate(effects):
            if not isinstance(effect, Mapping) or effect.get("op") != "draw" or effect.get("count") != "$x":
                continue
            if (set(effect) - {"op", "player", "count", "private"}
                    or set(context) - {"dynamic_effects", "source_logical_object_id"}
                    or self.kind not in ("ability", "spell") or type(self.announced_x) is not int
                    or self.announced_x < 0):
                raise GameRuleError("Delayed draw requires an unambiguous announced cost")
            bound[index] = dict(effect, count=self.announced_x)
            template["context"] = dict(context, dynamic_effects=bound)

    @classmethod
    def from_effect(cls, host: TriggerProcessingHost, effect: Mapping[str, Any]) -> DelayedTriggerOrigin | None:
        return cls.resolve_parent(host, effect)[1]

    @classmethod
    def resolve_parent(cls, host: TriggerProcessingHost, effect: Mapping[str, Any], *,
                       require_runtime: bool = False) -> tuple[StackItem | None, DelayedTriggerOrigin | None]:
        """Program inspection and origin capture must use the very same stack entry."""
        from .continuous_effect_state import ResolutionEffectSource

        runtime = None
        if require_runtime or "_runtime_source" in effect:
            try:
                runtime = ResolutionEffectSource.from_effect(effect)
            except (ValueError, TypeError) as exc:
                raise GameRuleError(str(exc)) from exc
        stack = host.state.stack
        candidates = [item for item in stack if item.context.get("currently_resolving") is True
                      and (runtime is None or item.ref == runtime.stack_ref)]
        if not candidates and runtime is None:
            return None, None
        if len(candidates) != 1 or sum(row.ref == candidates[0].ref for row in stack) != 1:
            raise GameRuleError("Delayed trigger requires one matching resolving parent")
        item = candidates[0]
        if item.kind in ("spell", "spell_copy"):
            spell = host.state.cards.get(item.card_object_id)
            if _DEPARTED_SPELL in item.context:
                try:
                    pinned = ResolutionEffectSource.from_effect({"_runtime_source": item.context[_DEPARTED_SPELL]})
                except (ValueError, TypeError) as exc:
                    raise GameRuleError("Malformed departed spell identity") from exc
                if (pinned.stack_ref != item.ref or pinned.object_id != item.card_object_id
                        or pinned.logical_object_id != item.context.get("source_logical_object_id")
                        or not pinned.card_ref or spell is not None and (
                            spell.ref != pinned.card_ref or spell.logical_object_id == pinned.logical_object_id)):
                    raise GameRuleError("Departed spell conflicts with its resolving parent")
                origin = cls("spell", item.controller, pinned.object_id, pinned.logical_object_id, item.x_value)
                card_ref = pinned.card_ref
            else:
                origin = cls.resolving(item, spell=spell)
                card_ref = spell.ref
            if runtime is not None and runtime.card_ref is not None and runtime.card_ref != card_ref:
                raise GameRuleError("Delayed trigger conflicts with its resolving spell reference")
        elif item.kind in ("activated_ability", "triggered_ability", "triggered_ability_copy"):
            if item.kind == "triggered_ability_copy" or "copied_from_stack" in item.context:
                _require_copy_parent(item)
            if "delayed_trigger_ref" in item.context:
                validate_delayed_receipt(host.state, item)
            if not item.source_object_id or not item.context.get("source_logical_object_id"):
                # semantic_source_context can fall back to a live incarnation.
                # It cannot reconstruct missing historical source identity.
                return item, None
            origin = cls.resolving(item)
        else:
            return item, None
        if runtime is not None and runtime.object_id is not None and (
            runtime.object_id != origin.object_id or runtime.logical_object_id != origin.logical_id
        ):
            raise GameRuleError("Delayed trigger source conflicts with the resolving incarnation")
        return item, origin

    @classmethod
    def static(
        cls, source: CardInstance, *, kind: Literal["replacement", "permission"], committed: bool,
    ) -> DelayedTriggerOrigin | None:
        if kind not in ("replacement", "permission") or type(committed) is not bool:
            raise GameRuleError("Invalid static delayed trigger creation")
        if not committed:
            return None
        return cls(kind, source.controller, source.object_id, source.logical_object_id)


@dataclass(frozen=True, slots=True)
class DelayedEventWindow:
    """Registration cut at event occurrence, before dispatch can create more delays."""

    turn: int
    trigger_ids: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class PriorEventWindow:
    event: str
    ordinary: DepartureTriggerSnapshot | None
    delayed: DelayedEventWindow


def capture_prior_observers(host, event: str):
    """Seal eligible delays even when there is no ordinary subscription."""
    from .zone_trigger_processing import capture_departure_trigger_sources

    programs = getattr(getattr(host, "semantics", None), "programs_for_event", None)
    delayed = any(row.active and row.event_kind == event
                  for row in getattr(host.state, "delayed_triggers", ()))
    window = TriggerProcessingOwner(host).delayed_event_window() if delayed else None
    ordinary = None
    if programs is not None and programs(event):
        ordinary = capture_departure_trigger_sources(host, semantic_events=True, origin="battlefield")
    return ordinary if window is None else PriorEventWindow(event, ordinary, window)


def dispatch_prior_events(host, before, event, contexts, *, trigger_batch=None, choices=None):
    """Use one registration cut and one simultaneous group per transition."""
    from .trigger_discovery import dispatch_semantic_event

    contexts = tuple(contexts)
    if choices and (not isinstance(before, PriorEventWindow) or not contexts):
        raise GameRuleError("Stale delayed event selection")
    if before is None or not contexts:
        return
    delayed = isinstance(before, PriorEventWindow)
    if delayed and before.event != event:
        raise StateInvariantError("Prior observation belongs to another event")
    ordinary = before.ordinary if delayed else before
    pending = [] if delayed else trigger_batch
    sealed = tuple(copy.deepcopy(dict(context)) for context in contexts) if delayed else ()
    if delayed:
        owner = TriggerProcessingOwner(host)
        # Reject ambiguous groups before ordinary discovery spends limits or
        # allocates references. The actual bind still validates the live rows.
        if len(sealed) > 1 or choices is not None:
            owner._plan_simultaneous_delays(event, sealed, window=before.delayed, choices=choices)
    if ordinary is not None:
        for context in contexts:
            dispatch_semantic_event(
                host, event, context, sources=ordinary.sources,
                source_zones=ordinary.source_zones, source_characteristics=ordinary.source_characteristics,
                trigger_batch=pending,
            )
    if delayed:
        pending.extend(owner.bind_delayed_events(event, sealed, window=before.delayed, choices=choices))
        if trigger_batch is not None:
            trigger_batch.extend(pending)
        elif pending:
            enqueue_trigger_batch(host, pending)


def dispatch_prior_event(host, before, event: str, context: Mapping[str, Any], *, trigger_batch=None):
    dispatch_prior_events(host, before, event, (context,), trigger_batch=trigger_batch)


def _validate_delay_template(template, logical_id, physical_id):
    """Saved schedules have the same authority as new schedules, never live stack receipts."""
    context = template.get("context", {}) if isinstance(template, Mapping) else None
    if (not isinstance(context, Mapping)
            or {"copied_from_stack", "delayed_trigger_ref", "pending_resolution_ordinal",
                "currently_resolving", "targets_revalidated", _DEPARTED_SPELL} & context.keys()
            or ("rebound_exile_identity" in context and (
                not physical_id or type(logical_id) is not str or logical_id.rpartition("@")[0] != physical_id))
            or (logical_id is not None and context.get("source_logical_object_id", logical_id)
                != delayed_stack_source(template, logical_id))):
        raise GameRuleError("Delayed template conflicts with its origin")


def _validate_delay_clock(created, expires, current):
    if (type(current) is not int or type(created) is not int or not 0 <= created <= current
            or expires is not None and (type(expires) is not int or expires < created)):
        raise GameRuleError("Invalid delayed registration clock")


class TriggerProcessingOwner:
    """Authoritative owner for represented CR 603 trigger transitions."""

    def __init__(self, host: TriggerProcessingHost) -> None:
        self.host = host

    @property
    def state(self) -> Any:
        """Expose the authoritative state path to structural ownership guards."""

        return self.host.state

    def schedule_from_origin(
        self, origin: DelayedTriggerOrigin | None, **kwargs: Any,
    ) -> DelayedTrigger | None:
        """A declined replacement or skipped action has no creation point."""
        if origin is None:
            return None
        return self.schedule_delayed_trigger(origin=origin, **kwargs)

    def _active_delays(self):
        """Validate the complete registration cut before ordinary discovery or retirement."""
        active = []
        ids, refs = set(), set()
        for trigger in self.state.delayed_triggers:
            if type(trigger.active) is not bool or type(trigger.once) is not bool:
                raise GameRuleError("Invalid delayed trigger flags")
            if (type(trigger.trigger_id) is not str or not trigger.trigger_id
                    or type(trigger.ref) is not str or not trigger.ref
                    or trigger.trigger_id in ids or trigger.ref in refs):
                raise GameRuleError("Ambiguous delayed trigger identity")
            ids.add(trigger.trigger_id)
            refs.add(trigger.ref)
            if trigger.active:
                _validate_delay_clock(trigger.created_turn_sequence, trigger.expires_turn_sequence,
                                      self.state.turn_sequence)
                _validate_delay_template(trigger.stack_template, trigger.source_logical_object_id, trigger.source_object_id)
                active.append(trigger)
        return active

    def delayed_event_window(self) -> DelayedEventWindow:
        return DelayedEventWindow(
            self.state.turn_sequence,
            tuple(trigger.trigger_id for trigger in self._active_delays()),
        )

    def schedule_delayed_trigger(
        self,
        *,
        controller: str | None = None,
        origin: DelayedTriggerOrigin | None = None,
        resolving_spell: StackItem | None = None,
        label: str,
        event_kind: str,
        condition: Mapping[str, Any],
        stack_template: Mapping[str, Any],
        source_object_id: str | None = None,
        source_logical_object_id: str | None = None,
        referred_object_ids: Sequence[str] = (),
        once: bool = True,
        expires_turn_sequence: int | None = None,
    ) -> DelayedTrigger:
        if resolving_spell is not None:
            parent, captured = DelayedTriggerOrigin.resolve_parent(self.host, {})
            if origin is not None or parent is not resolving_spell or captured is None or captured.kind != "spell":
                raise GameRuleError("A delay requires its unique live resolving spell")
            origin = captured
        if origin is not None:
            if (not isinstance(origin, DelayedTriggerOrigin)
                    or controller is not None and controller != origin.controller
                    or source_object_id is not None and source_object_id != origin.object_id
                    or source_logical_object_id is not None and source_logical_object_id != origin.logical_id):
                raise GameRuleError("Delayed source or controller conflicts with its creation event")
            controller = origin.controller
            source_object_id = origin.object_id
            source_logical_object_id = origin.logical_id
        if type(controller) is not str or not controller:
            raise GameRuleError("Missing delayed trigger controller")
        if source_logical_object_id is not None and (
            type(source_logical_object_id) is not str or not source_logical_object_id
            or type(source_object_id) is not str or not source_object_id
        ):
            raise ValueError('Captured delayed source requires its exact physical and logical identity')
        if type(once) is not bool:
            raise GameRuleError("Invalid delayed trigger repetition flag")
        _validate_delay_clock(self.state.turn_sequence, expires_turn_sequence, self.state.turn_sequence)
        if source_logical_object_id is None and source_object_id is not None:
            source = self.state.cards.get(source_object_id)
            if source is not None:
                source_logical_object_id = source.logical_object_id
        _validate_delay_template(stack_template, source_logical_object_id, source_object_id)
        template = copy.deepcopy(dict(stack_template))
        if origin is not None:
            origin.bind_draws(template)
        frozen_condition = copy.deepcopy(dict(condition))
        ref = self.host._next_ref("DT")
        trigger = DelayedTrigger(
            trigger_id=self.host._stable_runtime_id("delayed-trigger", ref),
            ref=ref,
            controller=controller,
            label=label,
            source_object_id=source_object_id,
            source_logical_object_id=source_logical_object_id,
            event_kind=event_kind,
            condition=frozen_condition,
            stack_template=template,
            once=once,
            created_turn_sequence=self.state.turn_sequence,
            expires_turn_sequence=expires_turn_sequence,
            referred_object_ids=list(referred_object_ids),
        )
        self.state.delayed_triggers.append(trigger)
        from .rules.watched_combat_draw import WATCHED_COMBAT_DRAW_FIELD

        from .rules.delayed_counter_shapes import MONARCH_ATTACK_FIELD, WATCH_FIELD

        from .rules.monarch_transition import DEATH_MONARCH_FIELD

        public_condition = ({DEATH_MONARCH_FIELD: 1} if DEATH_MONARCH_FIELD in condition
                            else {MONARCH_ATTACK_FIELD: 1} if MONARCH_ATTACK_FIELD in condition
                            else {WATCH_FIELD: 1} if WATCH_FIELD in condition
                            else {WATCHED_COMBAT_DRAW_FIELD: 1} if WATCHED_COMBAT_DRAW_FIELD in condition
                            else copy.deepcopy(frozen_condition))
        self.host._log(
            controller,
            "trigger.delayed.created",
            f"Created delayed trigger {trigger.ref}: {label}.",
            {"trigger": trigger.ref, "condition": public_condition},
            importance=1,
        )
        return trigger

    def trigger_matches(
        self,
        trigger: DelayedTrigger,
        event_kind: str,
        context: Mapping[str, Any],
    ) -> bool:
        # Only committed damage or attack batches can deliver these events.
        if "declared_combat_counter" in trigger.condition or "watched_attack_on_monarch" in trigger.condition:
            return False
        if not trigger.active or trigger.event_kind != event_kind:
            return False
        if (
            trigger.expires_turn_sequence is not None
            and self.state.turn_sequence > trigger.expires_turn_sequence
        ):
            trigger.active = False
            return False
        from .rules.impulse_spawn_settlement import IF_ANY_FIELD, spawn_end_step_matches

        if IF_ANY_FIELD in trigger.condition:
            try:
                result = spawn_end_step_matches(self.host, trigger, context)
            except (TypeError, ValueError, KeyError) as exc:
                raise GameRuleError(str(exc)) from exc
            if result is False:
                trigger.active = False
            return result is True
        from .rules.random_hand_exile_cast import DELAYED_MARKER as HAND_EXILE_DUE, check_end_step

        if HAND_EXILE_DUE in trigger.condition:
            try:
                due = check_end_step(self.state, trigger, context)
            except (KeyError, TypeError, ValueError) as exc:
                raise GameRuleError(str(exc)) from exc
            if due is False:
                trigger.active = False
            return due is True

        from .rules.opponents_graveyards_exile_cast import DELAYED_MARKER, check_exile_pool_end_step

        if DELAYED_MARKER in trigger.condition:
            try:
                result = check_exile_pool_end_step(self.state, trigger, context)
            except ValueError as exc:
                raise GameRuleError(str(exc)) from exc
            if result is False:
                trigger.active = False
            return result is True

        from .rules.source_bound_delayed_return import SOURCE_BOUND_NEXT_END_STEP, source_bound_end_step_result

        if SOURCE_BOUND_NEXT_END_STEP in trigger.condition:
            try:
                result = source_bound_end_step_result(self.state, trigger, context)
            except ValueError as exc:
                raise GameRuleError(str(exc)) from exc
            if result is False:
                trigger.active = False
            return result is True
        from .chosen_attack_turn_model import DELAYED_FIELD as CHOSEN_ATTACK_END_STEP
        if CHOSEN_ATTACK_END_STEP in trigger.condition:
            from .rules.chosen_attack_turn import chosen_attack_end_step_matches

            try:
                result = chosen_attack_end_step_matches(self.state, trigger, context)
            except ValueError as exc:
                raise GameRuleError(str(exc)) from exc
            if result is False:
                trigger.active = False
            return result is True
        from .rules.extra_turn_shapes import SCHEDULED_EXTRA_TURN_END_STEP_LOSS, extra_turn_end_step_loss_trigger_turn

        if SCHEDULED_EXTRA_TURN_END_STEP_LOSS in trigger.condition:
            try:
                turn_id = extra_turn_end_step_loss_trigger_turn(trigger)
            except ValueError as exc:
                raise GameRuleError(str(exc)) from exc
            current = self.state.current_turn
            if current is None or current.turn_id != turn_id:
                if not any(entry.turn_id == turn_id for entry in self.state.extra_turns):
                    trigger.active = False
                return False
            return (current.extra and current.player == trigger.controller
                    and (context.get("phase"), context.get("step"), context.get("player"))
                    == ("ending", "end_step", trigger.controller))
        if event_kind == "life.gained":
            from .rules.same_turn_life_gain_loss import FIELD as LIFE_GAIN_LOSS_FIELD, life_gain_matches

            if LIFE_GAIN_LOSS_FIELD in trigger.condition:
                return life_gain_matches(trigger, context)
        if event_kind == "spell.cast":
            from .event_spell_copy_model import (
                NEXT_CAST_COPY_FIELD,
                SAME_TURN_CAST_COUNTER_FIELD,
                SAME_TURN_CAST_KEYWORD_FIELD,
            )
            from .rules.event_spell_copy import (
                next_cast_copy_matches,
                same_turn_cast_counter_matches,
                same_turn_cast_keyword_matches,
            )
            from .rules.next_cast_library_access import NEXT_CAST_LIBRARY_ACCESS, next_cast_library_matches

            if SAME_TURN_CAST_COUNTER_FIELD in trigger.condition:
                return same_turn_cast_counter_matches(trigger, context)
            if SAME_TURN_CAST_KEYWORD_FIELD in trigger.condition:
                return same_turn_cast_keyword_matches(trigger, context)
            if NEXT_CAST_LIBRARY_ACCESS in trigger.condition:
                return next_cast_library_matches(trigger, context)
            if TURN_CREATURE_CAST_DRAW_FIELD in trigger.condition:
                return turn_creature_cast_draw_matches(trigger, context)
            if NEXT_CREATURE_CAST_ENTRY in trigger.condition:
                return next_creature_cast_entry_matches(trigger, context)
            from .rules.summon_brynhildr import BRYNHILDR_HASTE_FIELD, next_creature_cast_haste_matches
            if BRYNHILDR_HASTE_FIELD in trigger.condition:
                return next_creature_cast_haste_matches(trigger, context)
            from .semantic_runtime.tokens_counters_09_runtime import NUKA_RAD_WATCH_FIELD, nuka_rad_watch_matches
            if NUKA_RAD_WATCH_FIELD in trigger.condition:
                return nuka_rad_watch_matches(trigger, context)
            return NEXT_CAST_COPY_FIELD in trigger.condition and next_cast_copy_matches(trigger, context)
        for key, original_expected in trigger.condition.items():
            expected = original_expected
            if key == "after_turn_sequence":
                if self.host.state.turn_sequence <= int(expected):
                    return False
                continue
            if key == "next_turn_after_sequence":
                expected_turn_sequence = int(expected) + 1
                if self.host.state.turn_sequence > expected_turn_sequence:
                    trigger.active = False
                    return False
                if self.host.state.turn_sequence != expected_turn_sequence:
                    return False
                continue
            if key == "player" and expected in {"controller", "$controller"}:
                expected = trigger.controller
            if isinstance(expected, (list, tuple, set)):
                if context.get(key) not in expected:
                    return False
            elif context.get(key) != expected:
                return False
        return True

    def matching_delayed_triggers(
        self,
        event_kind: str,
        context: Mapping[str, Any],
        *,
        window: DelayedEventWindow | None = None,
    ) -> list[DelayedTrigger]:
        return [
            trigger for trigger, _ in self.match_simultaneous_delays(
                event_kind, (context,), window=self.delayed_event_window() if window is None else window,
            )
        ]

    def match_simultaneous_delays(
        self,
        event_kind: str,
        contexts: Sequence[Mapping[str, Any]],
        *,
        window: DelayedEventWindow,
        choices: Mapping[str, tuple[str, int]] | None = None,
    ) -> list[tuple[DelayedTrigger, int]]:
        matches, retiring = self._plan_simultaneous_delays(event_kind, contexts, window=window, choices=choices)
        for trigger in retiring:
            trigger.active = False
        return matches

    def _plan_simultaneous_delays(
        self,
        event_kind: str,
        contexts: Sequence[Mapping[str, Any]],
        *,
        window: DelayedEventWindow,
        choices: Mapping[str, tuple[str, int]] | None = None,
    ) -> tuple[list[tuple[DelayedTrigger, int]], list[DelayedTrigger]]:
        """Plan only after each ambiguous one-shot has a legal controller selection.

        Indices refer to authoritative occurrences, not card references or public labels.
        No occurrence context is copied into a decision or the public log.
        """
        if (not isinstance(window, DelayedEventWindow) or type(window.turn) is not int
                or type(window.trigger_ids) is not tuple
                or any(type(key) is not str or not key.strip() for key in window.trigger_ids)
                or window.turn != self.state.turn_sequence or not contexts):
            raise GameRuleError("Missing or stale delayed event group")
        eligible = set(window.trigger_ids)
        if len(eligible) != len(window.trigger_ids):
            raise GameRuleError("Ambiguous delayed event window")
        if choices is not None and not isinstance(choices, Mapping):
            raise GameRuleError("Invalid delayed event choices")
        if (not isinstance(contexts, Sequence) or any(not isinstance(c, Mapping) for c in contexts)):
            raise GameRuleError("Invalid delayed event occurrences")
        selections = {} if choices is None else dict(choices)
        matches = []
        retiring = []
        active = self._active_delays()
        # Spent rows remain in registration order. A foreign ID or a
        # reordered replay is not a snapshot of this event.
        if tuple(row.trigger_id for row in self.state.delayed_triggers
                 if row.trigger_id in eligible) != window.trigger_ids:
            raise GameRuleError("Unknown or reordered delayed event window")
        for trigger in active:
            if trigger.trigger_id not in eligible or trigger.event_kind != event_kind:
                continue
            # Some predicates also retire a missed or expired clock. Probe on
            # a detached row so a later rejected choice cannot consume it.
            probe = copy.copy(trigger)
            indices = []
            for index, context in enumerate(contexts):
                probe.active = True
                if self.trigger_matches(probe, event_kind, context):
                    indices.append(index)
                elif not probe.active:
                    retiring.append(trigger)
            if not indices:
                continue
            if trigger.once:
                if len(indices) > 1:
                    selection = selections.pop(trigger.ref, None)
                    if (not isinstance(selection, tuple) or len(selection) != 2
                            or type(selection[0]) is not str or selection[0] != trigger.controller or type(selection[1]) is not int
                            or selection[1] not in indices):
                        raise GameRuleError("A simultaneous delayed event requires its controller's selection")
                    indices = [selection[1]]
                retiring.append(trigger)
            matches.extend((trigger, index) for index in indices)
        if selections:
            raise GameRuleError("Stale delayed event selection")
        return matches, retiring

    def bind_delayed_events(
        self, event_kind: str, contexts: Sequence[Mapping[str, Any]], *,
        window: DelayedEventWindow, choices: Mapping[str, tuple[str, int]] | None = None,
    ) -> list[StackItem]:
        """Bind only the selected occurrences. Restore missed clocks and one-shots together."""
        active = self._active_delays()
        counters = getattr(self.state, "ref_counters", None)
        previous = counters.get("S") if counters is not None else None
        try:
            matches = self.match_simultaneous_delays(event_kind, contexts, window=window, choices=choices)
            return [
                self.materialize_delayed_trigger(trigger, event_context=contexts[index])
                for trigger, index in matches
            ]
        except Exception:
            # Binding allocates stack references before running the occurrence
            # binders. A rejected group must replay with identical stable IDs.
            if counters is not None:
                if previous is None:
                    counters.pop("S", None)
                else:
                    counters["S"] = previous
            for trigger in active:
                trigger.active = True
            raise

    def materialize_delayed_trigger(
        self, trigger: DelayedTrigger, *, event_context: Mapping[str, Any] | None = None,
    ) -> StackItem:
        _validate_delay_template(trigger.stack_template, trigger.source_logical_object_id, trigger.source_object_id)
        ref = self.host._next_ref("S")
        item = materialize_delayed_trigger(
            trigger,
            ref=ref,
            stack_id=self.host._stable_runtime_id("stack", ref),
            visibility=self.host.seats,
        )
        from .linked_exile_return import owner_linked_return_occurrence

        item.context.update(owner_linked_return_occurrence(trigger, item, event_context))
        if TURN_CREATURE_CAST_DRAW_FIELD in trigger.condition:
            item.context.update(turn_creature_cast_draw_occurrence_context(self.state, trigger, event_context))
        elif trigger.event_kind == "spell.cast":
            from .event_spell_copy_model import SAME_TURN_CAST_COUNTER_FIELD, SAME_TURN_CAST_KEYWORD_FIELD
            from .rules.event_spell_copy import (
                bind_next_cast_copy_occurrence,
                bind_same_turn_cast_counter_occurrence,
                bind_same_turn_cast_keyword_occurrence,
            )
            from .rules.next_cast_library_access import NEXT_CAST_LIBRARY_ACCESS, bind_next_cast_library_occurrence

            if event_context is None:
                raise ValueError("Delayed cast result requires its committed spell occurrence")
            if SAME_TURN_CAST_COUNTER_FIELD in trigger.condition:
                binder = bind_same_turn_cast_counter_occurrence
            elif SAME_TURN_CAST_KEYWORD_FIELD in trigger.condition:
                binder = bind_same_turn_cast_keyword_occurrence
            elif NEXT_CAST_LIBRARY_ACCESS in trigger.condition:
                binder = bind_next_cast_library_occurrence
            elif NEXT_CREATURE_CAST_ENTRY in trigger.condition:
                binder = bind_next_creature_cast_entry_occurrence
            elif __import__("quorune.rules.summon_brynhildr", fromlist=("BRYNHILDR_HASTE_FIELD")).BRYNHILDR_HASTE_FIELD in trigger.condition:
                binder = __import__("quorune.rules.summon_brynhildr", fromlist=("bind_next_creature_cast_haste_occurrence")).bind_next_creature_cast_haste_occurrence
            elif __import__("quorune.semantic_runtime.tokens_counters_09_runtime", fromlist=("NUKA_RAD_WATCH_FIELD")).NUKA_RAD_WATCH_FIELD in trigger.condition:
                binder = __import__("quorune.semantic_runtime.tokens_counters_09_runtime", fromlist=("bind_nuka_rad_watch_occurrence")).bind_nuka_rad_watch_occurrence
            else:
                binder = bind_next_cast_copy_occurrence
            binder(self.host, trigger, item, event_context)
        from .rules.same_turn_life_gain_loss import FIELD as LIFE_GAIN_LOSS_FIELD, life_gain_loss_context

        if LIFE_GAIN_LOSS_FIELD in trigger.condition:
            item.context.update(life_gain_loss_context(self.state, trigger, event_context))
        from .rules.watched_combat_draw import WATCHED_COMBAT_DRAW_FIELD, watched_combat_draw_amount

        if WATCHED_COMBAT_DRAW_FIELD in trigger.condition:
            amount = watched_combat_draw_amount(event_context or {})
            if amount is None:
                raise ValueError("A watched damage trigger requires positive committed combat damage")
            item.context["dynamic_effects"] = [
                {"op": "draw", "player": trigger.controller, "count": amount, "private": True},
            ]
        from .received_damage_model import RECEIVED_DAMAGE_WATCH_FIELD

        if RECEIVED_DAMAGE_WATCH_FIELD in trigger.stack_template:
            from .rules.received_damage_watch import bind_watched_damage_occurrence

            bind_watched_damage_occurrence(self.host, trigger, item, event_context)
        from .rules.combat_damage_controller_reflection import (
            FIELD as REFLECTION_FIELD,
            bind_reflection_occurrence,
        )

        if REFLECTION_FIELD in trigger.condition:
            bind_reflection_occurrence(self.host, trigger, item, event_context)
        from .rules.eot_subtype_combat_damage import FIELD as EOT_SUBTYPE_FIELD, bind_eot_subtype_combat_damage_occurrence
        if EOT_SUBTYPE_FIELD in trigger.condition:
            bind_eot_subtype_combat_damage_occurrence(self.host, trigger, item, event_context)
        return item

    def issue_trigger_order(
        self,
        controller: str,
        options: Sequence[tuple[str, str]],
        continuation: Mapping[str, Any],
    ) -> None:
        self.host.permissions.issue(
            kind="trigger.order",
            role="pilot",
            actors=[controller],
            allowed_actions=["order"],
            payload_by_actor={
                controller: {
                    "triggers": [
                        {"id": ref, "label": label}
                        for ref, label in options
                    ],
                    "instruction": "Order bottom-to-top on the stack.",
                }
            },
            continuation=dict(continuation),
        )

    def complete_trigger_order_decision(self, decision: Any) -> None:
        controller = decision.actors[0]
        response = decision.responses[controller]
        values = list(response.get("triggers") or response.get("order") or [])
        complete_trigger_order(
            self.host,
            controller=controller,
            values=values,
            continuation=decision.continuation,
        )

    def collect_ward_occurrences(
        self, targeted_item: StackItem, *, target_refs: tuple[str, ...] | None = None,
    ) -> list[str]:
        """Collect current typed Ward abilities into the ordinary batch."""

        occurrences: list[StackItem] = []
        seen: set[str] = set()
        for target_ref in targeted_item.targets if target_refs is None else target_refs:
            normalized_target_ref = str(target_ref)
            # Ward observes targeted permanents. A player identity must not
            # fall through to the card-name resolver.
            if normalized_target_ref in self.state.players:
                continue
            if normalized_target_ref in seen:
                continue
            seen.add(normalized_target_ref)
            try:
                permanent = self.host._resolve_object(
                    targeted_item.controller,
                    normalized_target_ref,
                    zones={"battlefield"},
                )
            except GameRuleError:
                continue
            if permanent.controller == targeted_item.controller:
                continue
            from .rules.kw2_ward_grants import ward_abilities_suppressed

            if ward_abilities_suppressed(self.host, permanent):
                continue
            effective_data = self.host._effective_card_data(permanent)
            fragments = canonical_ability_fragments(
                effective_data.get("ability_fragments", ())
            )
            raw_power = effective_data.get("power")
            source_power: int | None = None
            if type(raw_power) is int:
                source_power = raw_power
            elif isinstance(raw_power, str) and raw_power.lstrip("-").isdigit():
                source_power = int(raw_power)
            for ward_spec in fragments:
                if not isinstance(ward_spec, WardSpec):
                    continue
                ref = self.host._next_ref("S")
                context: dict[str, Any] = {
                    "event": "object.became_target",
                    "source_logical_object_id": (
                        permanent.logical_object_id
                    ),
                    "source_zone": "battlefield",
                    "target_stack": targeted_item.ref,
                    "payer": targeted_item.controller,
                    "cost": (
                        {"GENERIC": ward_spec.generic_cost}
                        if ward_spec.generic_cost is not None
                        and not ward_spec.discard_cards
                        else {}
                    ),
                    "targeted_permanent": permanent.ref,
                    "ward_spec": ward_spec.to_dict(),
                }
                if ward_spec.source_power_life and source_power is not None:
                    context["source_power"] = source_power
                occurrences.append(
                    StackItem(
                        stack_id=self.host._stable_runtime_id("stack", ref),
                        ref=ref,
                        kind="triggered_ability",
                        controller=permanent.controller,
                        label=(
                            f"{self.host.display_name(permanent.object_id)} — Ward"
                        ),
                        source_object_id=permanent.object_id,
                        semantic_key="builtin:ward",
                        visibility=list(self.host.seats),
                        context=context,
                    )
                )
        enqueue_trigger_batch(self.host, occurrences)
        return [item.ref for item in occurrences]

    def begin_target_selection(self) -> bool:
        return begin_pending_trigger_target_selection(
            self.host,
            decision_role="pilot",
            log_reason_field="reason",
        )

    def clear_pending_batches(self) -> None:
        self.state.pending_trigger_batches.clear()


class TriggerProcessingHostMixin:
    """Compatibility surface whose implementation authority remains the owner."""

    def schedule_delayed_trigger(self, **kwargs: Any) -> DelayedTrigger:
        return schedule_delayed_trigger(self, **kwargs)  # type: ignore[arg-type]

    def _matching_delayed_triggers(
        self,
        event_kind: str,
        context: Mapping[str, Any],
    ) -> list[DelayedTrigger]:
        """Retain the historical engine adapter for Game Record v3 callers."""

        return matching_delayed_triggers(
            self,  # type: ignore[arg-type]
            event_kind,
            context,
        )

    def _start_trigger_batch(
        self,
        triggers: Sequence[DelayedTrigger],
        *,
        after: str,
    ) -> None:
        """Retain the historical engine adapter for delayed-trigger batches."""

        start_delayed_trigger_batch(
            self,  # type: ignore[arg-type]
            triggers,
            after=after,
        )

    def _delayed_trigger_stack_item(
        self,
        trigger: DelayedTrigger,
    ) -> StackItem:
        """Retain the historical materialization adapter without ownership."""

        return TriggerProcessingOwner(
            self  # type: ignore[arg-type]
        ).materialize_delayed_trigger(trigger)

    def _begin_pending_trigger_target_selection(self) -> bool:
        """Retain the historical target-selection adapter for exact fixtures."""

        return begin_trigger_target_selection(
            self  # type: ignore[arg-type]
        )

    def _complete_trigger_order(self, decision: Any) -> None:
        """Retain the historical Game Record v3/private test adapter."""

        complete_trigger_order_decision(
            self, decision  # type: ignore[arg-type]
        )


def _shared_evoke_trigger_item(
    host: TriggerDiscoveryHost,
    source: CardInstance,
    event: str,
    context: Mapping[str, Any],
    *, characteristics: Mapping[str, Any],
) -> StackItem | None:
    """Materialize Evoke's universal sacrifice trigger from its cast marker."""

    from .evoke import evoke_ability_applies_on_entry, is_evoked_annotation
    from .model import evoke_resolution_fields

    if (
        event != "permanent.enter"
        or str(context.get("card") or "") != source.ref
        or source.zone != "battlefield"
        or not is_evoked_annotation(source.annotations.get("evoked"))
    ):
        return None
    evoked = source.annotations.pop("evoked", None)
    if not evoke_ability_applies_on_entry(evoked, characteristics):
        return None
    ref = host._next_ref("S")
    return StackItem(
        stack_id=host._stable_runtime_id("stack", ref),
        ref=ref,
        kind="triggered_ability",
        controller=source.controller,
        label=f"{source.printed_name} evoke sacrifice",
        source_object_id=source.object_id,
        semantic_key="builtin:sacrifice-source",
        visibility=list(host.seats),
        context={
            "event": event,
            "event_context": copy.deepcopy(dict(context)),
            "source_logical_object_id": source.logical_object_id,
            "evoke": True,
            **({"evoke_source_identity_version": evoke_resolution_fields(host.state).get(
                "evoke_resolution_version", 2
            )} if isinstance(evoked, Mapping) else {}),
        },
    )


def _shared_blitz_trigger_item(
    host: TriggerDiscoveryHost,
    source: CardInstance,
    event: str,
    context: Mapping[str, Any],
    *,
    characteristics: Mapping[str, Any],
) -> StackItem | None:
    """Materialize Blitz's incarnation-pinned graveyard trigger from LKI."""

    marker = source.annotations.get("fixed_blitz_designation")
    schema_version = (
        marker.get("schema_version", 1)
        if isinstance(marker, Mapping)
        else None
    )
    legacy = schema_version == 1
    if (
        event != ("creature.dies" if legacy else "permanent.graveyard")
        or str(context.get("card") or "") != source.ref
        or not isinstance(marker, Mapping)
        or marker.get("logical_object_id") != source.logical_object_id
        or type(marker.get("controller")) is not str
    ):
        return None
    if not legacy:
        from .rules.casting.blitz import blitz_draw_ability_is_current

        ability_key = marker.get("ability_semantic_key")
        if not blitz_draw_ability_is_current(host, source, schema_version, ability_key, characteristics):
            return None
    controller = str(context.get("previous_controller") or source.controller)
    if controller not in host.active_seats:
        return None
    ref = host._next_ref("S")
    return StackItem(
        stack_id=host._stable_runtime_id("stack", ref),
        ref=ref,
        kind="triggered_ability",
        controller=controller,
        label=f"{source.printed_name} Blitz draw",
        source_object_id=source.object_id,
        visibility=list(host.seats),
        context={
            "event": event,
            "event_context": copy.deepcopy(dict(context)),
            "source_logical_object_id": source.logical_object_id,
            "dynamic_effects": [
                {"op": "draw", "player": controller, "count": 1}
            ],
            "blitz": True,
        },
    )


def _intrinsic_trigger_items(
    host: TriggerProcessingHost,
    event_kind: str,
    context: Mapping[str, Any],
) -> tuple[StackItem, ...]:
    if event_kind != "step.begin" or context.get("step") != "upkeep":
        return ()
    from .suspend import suspend_upkeep_trigger_items
    from .initiative_runtime import initiative_upkeep_triggers
    from .rules.dies_create_token_triggers import discover_token_upkeep_return_triggers

    player = str(context.get("player") or "")
    return (
        *suspend_upkeep_trigger_items(host, active_player=player),
        *initiative_upkeep_triggers(host, player),
        *discover_token_upkeep_return_triggers(host, active_player=player),
    )


def collect_trigger_items(
    host: TriggerProcessingHost,
    event_kind: str,
    context: Mapping[str, Any],
    *,
    held_triggers: Sequence[StackItem] = (),
    sources: Sequence[CardInstance] | None = None,
) -> list[StackItem]:
    """Discover represented abilities into one ordinary occurrence type."""

    owner = TriggerProcessingOwner(host)
    window = owner.delayed_event_window()
    occurrence = copy.deepcopy(dict(context)) if window.trigger_ids else context
    triggered = list(held_triggers)
    host._dispatch_semantic_event(
        event_kind,
        context,
        trigger_batch=triggered,
        **({"sources": sources} if sources is not None else {}),
    )
    if host._semantic_pause_annotation() is not None:
        return triggered
    triggered.extend(_intrinsic_trigger_items(host, event_kind, context))
    triggered.extend(owner.bind_delayed_events(event_kind, (occurrence,), window=window))
    return triggered


def _watched_combat_draw_triggers(host, events):
    from .continuous_effect_model import ContinuousObjectIdentity
    from .goad_instruction import WATCHED_COMBAT_DRAW_FIELD

    clocks = tuple(trigger for trigger in TriggerProcessingOwner(host)._active_delays()
                   if WATCHED_COMBAT_DRAW_FIELD in trigger.condition)
    if not clocks:
        return ()
    hits = tuple((event.source_object_id, event.source_logical_object_id) for event in events
                 if event.was_dealt and event.combat and event.target_kind == "player")
    if not hits:
        return ()
    owner = TriggerProcessingOwner(host)
    result = []
    expired = []
    for trigger in clocks:
        scope = trigger.condition[WATCHED_COMBAT_DRAW_FIELD]
        if (trigger.event_kind != "damage.dealt" or trigger.once is not False
                or set(trigger.condition) != {WATCHED_COMBAT_DRAW_FIELD} or not isinstance(scope, Mapping)
                or set(scope) != {"schema_version", "expires_at_turns_begun", "watched"}
                or type(scope["schema_version"]) is not int or scope["schema_version"] != 1
                or type(scope["expires_at_turns_begun"]) is not int or scope["expires_at_turns_begun"] < 1
                or not isinstance(scope["watched"], (tuple, list)) or not scope["watched"]
                or not trigger.source_object_id or not trigger.source_logical_object_id
                or trigger.expires_turn_sequence is not None or trigger.referred_object_ids
                or trigger.stack_template != {"context": {"dynamic_effects": [
                    {"op": "draw", "player": "$controller", "count": 1, "private": True},
                ]}}):
            raise GameRuleError("Watched combat draw lost its original typed scope")
        watched = tuple(ContinuousObjectIdentity.from_dict(value) for value in scope["watched"])
        watched_ids = {(identity.object_id, identity.logical_object_id) for identity in watched}
        if len(watched_ids) != len(watched):
            raise GameRuleError("Watched combat draw repeated an original incarnation")
        player = host.state.players.get(trigger.controller)
        if (player is None or trigger.controller not in host.active_seats
                or player.turns_begun >= scope["expires_at_turns_begun"]):
            expired.append(trigger)
            continue
        result.extend(owner.materialize_delayed_trigger(trigger) for hit in hits if hit in watched_ids)
    for trigger in expired:
        trigger.active = False
    return tuple(result)


def additional_damage_batch_triggers(host, events):
    from .initiative_runtime import initiative_combat_triggers
    from .semantic_runtime.combat_triggers_14_runtime import collect_breeches_damage_batch_triggers

    return (
        *initiative_combat_triggers(host, events),
        *_watched_combat_draw_triggers(host, events),
        *collect_breeches_damage_batch_triggers(host, events),
    )


def collect_received_damage_watch_items(host, context):
    """Materialize the repeating watches once per actual grouped recipient."""
    from .received_damage_model import RECEIVED_DAMAGE_EVENT, RECEIVED_DAMAGE_WATCH_FIELD

    owner = TriggerProcessingOwner(host)
    return [
        owner.materialize_delayed_trigger(trigger, event_context=context)
        for trigger in owner._active_delays()
        if RECEIVED_DAMAGE_WATCH_FIELD in trigger.stack_template
        and owner.trigger_matches(trigger, RECEIVED_DAMAGE_EVENT, context)
    ]


def replace_pending_trigger_batch(host, index: int, batch: PendingTriggerBatch) -> None:
    """Replace one validated immutable batch through its existing write owner."""
    if type(index) is not int or not isinstance(batch, PendingTriggerBatch):
        raise StateInvariantError('Pending trigger replacement requires a typed batch and index')
    host.state.pending_trigger_batches[index] = batch



def pin_same_turn_cast_keyword_source_departures(host, departures):
    from .event_spell_copy_model import SAME_TURN_CAST_COUNTER_FIELD, SAME_TURN_CAST_KEYWORD_FIELD
    from .target_source import TARGETING_SOURCE_CONTEXT, TargetingSourceBinding, capture_targeting_source

    updates = []
    for trigger in host.state.delayed_triggers:
        if not trigger.active or (
            SAME_TURN_CAST_KEYWORD_FIELD not in trigger.condition
            and SAME_TURN_CAST_COUNTER_FIELD not in trigger.condition
        ):
            continue
        source = departures.get((trigger.source_object_id, trigger.source_logical_object_id))
        if source is None:
            continue
        context = trigger.stack_template.get("context")
        if not isinstance(context, Mapping):
            raise ValueError("The delayed keyword trigger lost its targeting source")
        bound = TargetingSourceBinding.from_dict(context.get(TARGETING_SOURCE_CONTEXT))
        if (source.object_id, source.logical_object_id, source.zone) != (bound.object_id, bound.logical_object_id, bound.zone):
            raise ValueError("The delayed keyword trigger changed its source binding")
        current = capture_targeting_source(host, source, schema_version=bound.schema_version)
        updates.append((trigger, {**trigger.stack_template,
                                  "context": {**context, TARGETING_SOURCE_CONTEXT: current.to_dict()}}))
    for trigger, template in updates:
        trigger.stack_template = template


def pin_trigger_context_entry(host, field, capture):
    """Save one typed observation on committed and pending trigger occurrences."""
    stack_updates = []
    for item in host.state.stack:
        if field in item.context:
            value = capture(item.context)
            if value is not None:
                stack_updates.append((item, value))

    pending_updates = []
    for index, batch in enumerate(host.state.pending_trigger_batches):
        if not any(field in item.event_facts for item in batch.items):
            continue
        payload = batch.to_dict()
        changed = False
        for group in payload["groups"]:
            for item in group["items"]:
                context = item["context"]
                if field in context:
                    value = capture(context)
                    if value is not None:
                        context[field] = value
                        changed = True
        if changed:
            pending_updates.append((index, PendingTriggerBatch.from_dict(payload)))

    for item, value in stack_updates:
        item.context[field] = value
    for index, batch in pending_updates:
        replace_pending_trigger_batch(host, index, batch)


def pin_upkeep_hand_at_departure(host, departing: Sequence[str]) -> None:
    """Seal public hand counts on the affected upkeep occurrences before zone cleanup."""
    from .scheduled_player import UPKEEP_HAND_COUNT_CAPABILITY, upkeep_hand_departure_context

    state = host.state
    seat = state.active_player
    if state.step != 'upkeep' or seat not in departing:
        return

    def capture(semantic_key, context):
        if context.get('player') != seat:
            return None
        program = host.semantics.get(semantic_key)
        if program is None or UPKEEP_HAND_COUNT_CAPABILITY not in program.capability_dependencies:
            return None
        return upkeep_hand_departure_context(state, context)

    stack_updates = []
    for item in state.stack:
        context = capture(item.semantic_key, item.context)
        if context is not None:
            stack_updates.append((item, context))
    batch_updates = []
    for index, batch in enumerate(state.pending_trigger_batches):
        payload = batch.to_dict()
        changed = False
        for group in payload['groups']:
            for item in group['items']:
                context = capture(item.get('semantic_key'), item['context'])
                if context is not None:
                    item['context'] = context
                    changed = True
        if changed:
            batch_updates.append((index, PendingTriggerBatch.from_dict(payload)))
    for item, context in stack_updates:
        item.context = context
    for index, batch in batch_updates:
        replace_pending_trigger_batch(host, index, batch)



_DEPARTED_SPELL = "delayed_resolving_spell_departure"


def pin_resolving_spell_departure(host: TriggerProcessingHost, card: CardInstance) -> None:
    """CR 603.7d. An instruction can move its own spell before scheduling a delay."""
    from .continuous_effect_state import ResolutionEffectSource

    for item in host.state.stack:
        if (item.card_object_id != card.object_id or item.kind not in ("spell", "spell_copy")
                or item.context.get("currently_resolving") is not True or _DEPARTED_SPELL in item.context):
            continue
        origin = DelayedTriggerOrigin.resolving(item, spell=card)
        if item.context.get("source_logical_object_id", origin.logical_id) != origin.logical_id:
            raise GameRuleError("Resolving spell changed identity before departure")
        receipt = ResolutionEffectSource(item.ref, origin.object_id, origin.logical_id, card.ref)
        item.context.update({_DEPARTED_SPELL: receipt.to_dict(), "source_logical_object_id": origin.logical_id})


def pin_zone_departure_trigger_facts(host, cards: Sequence[CardInstance], *, error_type=StateInvariantError):
    """Retain the observed public trigger facts before their subjects leave."""
    from .rules.increment_condition import pin_paid_cast_power_source_departures
    from .rules.entrant_name_absence import pin_entrant_names_before_departure
    from .rules.entrant_power_branch import pin_entrant_power_departures
    from .rules.entry_type_return import pin_entry_type_return_departures
    from .rules.entry_creature_type_mana import pin_entry_creature_type_departures
    from .rules.entry_control_exchange import pin_entry_exchange_departures
    from .rules.event_counter_threshold import pin_event_counter_threshold_departures
    from .rules.evolve_entrant import pin_evolve_entrant_departures
    from .rules.opposing_owner_entry_life import pin_graveyard_quest_source_departures
    from .rules.linked_exile_return_shapes import pin_counter_end_step_blink_departures
    from .rules.trigger_source_information import pin_untapped_damage_source_departures
    from .rules.attack_recipient_continuity import pin_attack_recipient_departures

    pin_attack_recipient_departures(host, cards, error_type=error_type)
    pin_event_counter_threshold_departures(host, cards, error_type=error_type)
    pin_graveyard_quest_source_departures(host, cards, error_type=error_type)
    pin_counter_end_step_blink_departures(host, cards, error_type=error_type)
    pin_entry_type_return_departures(host, cards, error_type=error_type)
    pin_entry_creature_type_departures(host, cards, error_type=error_type)
    pin_entrant_power_departures(host, cards, error_type=error_type)
    pin_entrant_names_before_departure(host, cards, error_type=error_type)
    pin_entry_exchange_departures(host, cards, error_type=error_type)
    pin_evolve_entrant_departures(host, cards, error_type=error_type)
    pin_untapped_damage_source_departures(host, cards, error_type=error_type)
    pin_paid_cast_power_source_departures(host, cards, error_type=error_type)


def pin_player_departure_trigger_facts(host, departing: Sequence[str]) -> None:
    from .rules.increment_condition import pin_paid_cast_power_source_departures
    from .rules.entrant_name_absence import pin_entrant_names_before_departure
    from .rules.entrant_power_branch import pin_entrant_power_departures
    from .rules.entry_type_return import pin_entry_type_return_departures
    from .rules.entry_creature_type_mana import pin_entry_creature_type_departures
    from .rules.entrant_endure import pin_entrant_endure_departures
    from .rules.entry_control_exchange import pin_entry_exchange_departures
    from .rules.event_counter_threshold import pin_event_counter_threshold_departures
    from .rules.opposing_owner_entry_life import pin_graveyard_quest_source_departures
    from .rules.linked_exile_return_shapes import pin_counter_end_step_blink_departures

    from .rules.trigger_source_information import pin_untapped_damage_source_departures
    from .rules.attack_recipient_continuity import pin_attack_recipient_departures

    pin_upkeep_hand_at_departure(host, departing)
    departing_cards = tuple(card for card in host.state.cards.values() if card.owner in departing)
    pin_attack_recipient_departures(host, departing_cards, error_type=StateInvariantError)
    pin_graveyard_quest_source_departures(host, departing_cards, error_type=StateInvariantError)
    pin_counter_end_step_blink_departures(host, departing_cards, error_type=StateInvariantError)
    pin_entry_type_return_departures(host, departing_cards, error_type=StateInvariantError)
    pin_entry_creature_type_departures(host, departing_cards, error_type=StateInvariantError)
    pin_entrant_power_departures(host, departing_cards, error_type=StateInvariantError)
    pin_entrant_names_before_departure(host, departing_cards, error_type=StateInvariantError)
    pin_entrant_endure_departures(host, departing_cards, error_type=StateInvariantError)
    pin_entry_exchange_departures(host, departing_cards, error_type=StateInvariantError)
    pin_untapped_damage_source_departures(host, (
        card for card in host.state.cards.values() if card.owner in departing
    ), error_type=StateInvariantError)
    pin_event_counter_threshold_departures(host, (
        card for card in host.state.cards.values()
        if card.owner in departing and card.zone == "battlefield" and card.face_down
    ), error_type=StateInvariantError)
    pin_paid_cast_power_source_departures(host, departing_cards, error_type=StateInvariantError)
    from .rules.event_player_result_shapes import pin_damaged_player_artifact_treasure_departures
    from .rules.combat_damaged_player_metrics import pin_departing_players as pin_damage_metric_departures

    pin_damaged_player_artifact_treasure_departures(host, departing)
    pin_damage_metric_departures(host, departing)


def _pin_trigger_binding(item: StackItem) -> None:
    """Recover the triggering recipient from sealed facts, never today's host card."""
    from .target_source import TARGETING_SOURCE_CONTEXT, TargetingSourceBinding, _ability_source_identity

    if (TARGETING_SOURCE_CONTEXT not in item.context
            or "delayed_trigger_ref" in item.context or "copied_from_stack" in item.context):
        return
    try:
        binding = TargetingSourceBinding.from_dict(item.context[TARGETING_SOURCE_CONTEXT])
    except (ValueError, TypeError, KeyError) as exc:
        raise GameRuleError("Invalid trigger source receipt") from exc
    identity = _ability_source_identity(item, binding)
    item.context["source_logical_object_id"] = identity.logical_object_id


def enqueue_trigger_batch(
    host: TriggerProcessingHost,
    items: Sequence[StackItem],
) -> None:
    """Merge already-detected occurrences until CR 603.3 placement starts."""

    if not items:
        return
    from .target_source import ensure_trigger_targeting_source
    for item in items:
        ensure_trigger_targeting_source(host, item)
        if item.kind == "triggered_ability" and item.controller in host.active_seats:
            _pin_trigger_binding(item)
    pending_items = [
        PendingTriggerItem.from_dict(item.to_dict())
        for item in items
        if item.controller in host.active_seats
    ]
    if not pending_items:
        return
    if host.state.pending_trigger_batches:
        pending = host.state.pending_trigger_batches[-1]
        try:
            merged = merge_pending_trigger_batch(
                pending,
                pending_items,
                apnap_order=host.apnap_order(),
                priority_epoch=host.state.priority_epoch,
            )
        except TriggerBatchError as exc:
            raise StateInvariantError(str(exc)) from exc
        if merged is not None:
            replace_pending_trigger_batch(host, -1, merged)
            return
    batch_ref = host._next_ref("TB")
    try:
        batch = create_pending_trigger_batch(
            batch_id=host._stable_runtime_id("trigger-batch", batch_ref),
            ref=batch_ref,
            items=pending_items,
            apnap_order=host.apnap_order(),
            turn_sequence=host.state.turn_sequence,
            priority_epoch=host.state.priority_epoch,
        )
    except TriggerBatchError as exc:
        raise StateInvariantError(str(exc)) from exc
    host.state.pending_trigger_batches.append(batch)


def _require_copy_parent(item: StackItem) -> None:
    parent = item.context.get("copied_from_stack")
    if type(parent) is not str or not parent.strip() or parent == item.ref:
        raise GameRuleError("An ability copy requires its original stack reference")


def validate_delayed_receipt(state: Any, item: StackItem) -> None:
    """Check the original occurrence against retained rows, including spent one-shots."""
    if "delayed_trigger_ref" not in item.context:
        return
    ref = item.context["delayed_trigger_ref"]
    rows = [row for row in state.delayed_triggers if row.ref == ref]
    if type(ref) is not str or not ref.strip() or len(rows) != 1:
        raise GameRuleError("Missing or ambiguous delayed trigger receipt")
    row = rows[0]
    _validate_delay_template(row.stack_template, row.source_logical_object_id, row.source_object_id)
    # Engine copies keep the original kind. Only the copy's controller may
    # differ from the creation row. Neither the parent nor the source needs
    # to remain live. Pending placements cannot supply this marker.
    copied = "copied_from_stack" in item.context
    if copied:
        _require_copy_parent(item)
    if "watched_attack_on_monarch" in row.condition:
        from .rules.delayed_counter_shapes import validate_monarch_attack_item

        try:
            validate_monarch_attack_item(row, item)
        except (KeyError, TypeError, ValueError) as exc:
            raise GameRuleError(str(exc)) from exc
    if "declared_combat_counter" in row.condition:
        from .rules.delayed_counter_shapes import validate_combat_counter_item

        try:
            validate_combat_counter_item(row, item)
        except (KeyError, TypeError, ValueError) as exc:
            raise GameRuleError(str(exc)) from exc
    expected_key = row.stack_template.get("semantic_key")
    if expected_key is None and row.event_kind == "spell.cast":
        from .event_spell_copy_model import (
            NEXT_CAST_COMMANDER_COPY_CONTEXT, NEXT_CAST_COPY_FIELD, next_cast_copy_trigger_spec,
        )
        from .semantic_runtime.commander_cast_copies import COMMANDER_CAST_COPY_KEY

        if set(row.condition) == {NEXT_CAST_COPY_FIELD}:
            try:
                spec = next_cast_copy_trigger_spec(row)
            except (TypeError, ValueError):
                spec = None
            if (spec is not None and spec.uses_commander_count
                    and item.context.get(NEXT_CAST_COMMANDER_COPY_CONTEXT) == 1):
                expected_key = COMMANDER_CAST_COPY_KEY
    if (item.kind not in {"triggered_ability", "triggered_ability_copy"}
            or item.kind == "triggered_ability_copy" and not copied
            or type(item.controller) is not str or not item.controller.strip()
            or not copied and item.controller != row.controller
            or item.semantic_key != expected_key
            or item.source_object_id != row.source_object_id
            or item.context.get("source_logical_object_id") != delayed_stack_source(
                row.stack_template, row.source_logical_object_id)
            or item.context.get("rebound_exile_identity") != row.stack_template.get("context", {}).get("rebound_exile_identity")
            or item.context.get("event") != row.event_kind):
        raise GameRuleError("Delayed trigger conflicts with its creation receipt")


def place_trigger_items(
    host: TriggerProcessingHost,
    values: Sequence[PendingTriggerItem | Mapping[str, Any]],
) -> None:
    """Append validated ordinary triggered abilities to the public stack."""

    # Decode the complete ordered group before publishing any member.
    items = []
    refs = set()
    for value in values:
        payload = (
            value.to_dict()
            if isinstance(value, PendingTriggerItem)
            else copy.deepcopy(dict(value))
        )
        trigger_target_selection_pending(payload.get("context", {}), targets=payload.get("targets", ()),
                                         error_type=GameRuleError)
        item = StackItem.from_dict(payload)
        if item.kind != "triggered_ability" or item.ref in refs or item.card_object_id is not None:
            raise GameRuleError("Invalid or repeated trigger in placement group")
        if "delayed_trigger_ref" in item.context and "copied_from_stack" in item.context:
            raise GameRuleError("A waiting delayed trigger cannot be a stack copy")
        refs.add(item.ref)
        # CR 800.4d also applies to legacy ordering and direct placement.
        player = getattr(host.state, "players", {}).get(item.controller)
        if player is not None and getattr(player, "in_game", None) is False:
            continue
        validate_delayed_receipt(host.state, item)
        _pin_trigger_binding(item)
        # Reflexive and dynamic targets may have no registered program.
        # Route their unchosen schemas through the same live placement pass
        # even if an older serialized batch omitted the pending flag.
        if ("target_schema_override" in item.context and not item.targets
                and item.context.get("targets_chosen_at_creation") is not True):
            item.context["trigger_target_selection_pending"] = True
        if item.context.get("trigger_target_selection_pending") is True and not item.targets:
            semantics = getattr(host, "semantics", None)
            program = semantics.get(item.semantic_key) if semantics is not None and item.semantic_key else None
            schema = item.context.get("target_schema_override") or (
                program.target_schema if program is not None else None
            )
            if isinstance(schema, Mapping) and schema.get("random_target") is True:
                from .rules.random_selection import sample_identity_rows
                from .target_source import stack_targeting_source

                public_schema = host._public_target_schema(
                    item.controller,
                    schema,
                    acting_source=stack_targeting_source(host, item),
                    source_ref=host._stack_source_ref(item),
                )
                legal_refs = list(public_schema.get("legal_refs") or ()) if public_schema else []
                if not legal_refs:
                    # Ruling 73500: with no legal opponents, remove the trigger.
                    host._log(
                        item.controller,
                        "stack.trigger.removed",
                        f"Removed {item.ref}: {item.label}; no legal targets.",
                        {"stack": item.ref, "reason": "no_legal_targets"},
                        importance=2,
                    )
                    continue
                chosen = sample_identity_rows(
                    [{"object_id": f"player:{seat}", "ref": seat} for seat in legal_refs],
                    1,
                    seed=host.state.config.seed,
                    instruction_key=f"{host.state.revision}|{item.ref}|random_target",
                    namespace="random-trigger-target",
                    seat=item.controller,
                )
                item.targets = [chosen[0]["ref"]]
                item.context.pop("trigger_target_selection_pending", None)
        items.append(item)
    from .rules.general_actions import committed_trigger_modes
    for item in items:
        host.state.stack.append(item)
        source = (
            host.state.cards.get(item.source_object_id)
            if item.source_object_id
            else None
        )
        # Never attribute a departed source to the card's new incarnation.
        identity = item.context.get("source_logical_object_id")
        if source is not None and identity is not None and source.logical_object_id != identity:
            source = None
        host._log(
            item.controller,
            "stack.trigger",
            f"Queued {item.ref}: {item.label}.",
            {
                "stack": item.ref,
                "source": source.ref if source else None,
                "semantic_program": item.semantic_key,
                "event": item.context.get("event"),
                "trigger": item.context.get("delayed_trigger_ref"),
                **committed_trigger_modes(item),
            },
            importance=2,
            changed_objects=(
                [source.object_id] if source is not None else []
            ),
        )


def begin_pending_trigger_batch(host: TriggerProcessingHost) -> bool:
    """Place waiting groups or issue one same-controller order decision."""

    while host.state.pending_trigger_batches:
        batch = host.state.pending_trigger_batches[0]
        try:
            started = begin_pending_trigger_placement(
                batch,
                apnap_order=host.apnap_order(),
            )
        except TriggerBatchError as exc:
            raise StateInvariantError(str(exc)) from exc
        if started is None:
            host.state.pending_trigger_batches.pop(0)
            continue
        if started is not batch:
            replace_pending_trigger_batch(host, 0, started)
        batch = started
        group = batch.groups[0]
        refs = [group.items[0].ref]
        if len(group.items) > 1:
            automatic_refs = None
            order_version = getattr(getattr(host.state, "config", None), "identical_trigger_order_version", None)
            if order_version in (1, 2):
                from .rules.opponent_event_mana_payment import ignores_draw_ordinals

                program = host.semantics.get(group.items[0].source_ability_id)
                automatic_refs = equivalent_untargeted_trigger_refs(
                    group.items, program, ignore_draw_ordinals=order_version == 2 and ignores_draw_ordinals(program),
                )
            if automatic_refs is None:
                TriggerProcessingOwner(host).issue_trigger_order(
                    group.controller,
                    [(item.ref, item.label) for item in group.items],
                    {
                        "trigger_batch_id": batch.batch_id,
                        "trigger_refs": [item.ref for item in group.items],
                    },
                )
                return True
            refs = automatic_refs
        try:
            ordered, remaining = complete_pending_trigger_group(
                batch,
                controller=group.controller,
                refs=refs,
            )
        except TriggerBatchError as exc:
            raise StateInvariantError(str(exc)) from exc
        place_trigger_items(host, ordered)
        if remaining is None:
            host.state.pending_trigger_batches.pop(0)
        else:
            replace_pending_trigger_batch(host, 0, remaining)
    return False


def replace_waiting_delayed_trigger(host, index, trigger):
    if host.state.delayed_triggers[index].trigger_id != trigger.trigger_id:
        raise ValueError("A waiting delayed trigger must retain its identity")
    host.state.delayed_triggers[index] = trigger


def restore_waiting_trigger_rows(
    host: TriggerProcessingHost,
    batches: Sequence[PendingTriggerBatch],
    delayed: Sequence[DelayedTrigger],
) -> None:
    """Restore the existing queue rows after an interrupted snapshot capture."""
    for index, batch in enumerate(batches):
        replace_pending_trigger_batch(host, index, batch)
    for index, trigger in enumerate(delayed):
        replace_waiting_delayed_trigger(host, index, trigger)


def start_delayed_trigger_batch(
    host: TriggerProcessingHost,
    triggers: Sequence[DelayedTrigger],
    *,
    after: str,
) -> None:
    """Compatibility entry point for callers holding delayed records."""

    if after != "grant_priority":
        raise GameRuleError(
            "The generic trigger batch supports only priority placement"
        )
    enqueue_trigger_batch(
        host,
        [
            TriggerProcessingOwner(host).materialize_delayed_trigger(trigger)
            for trigger in triggers
        ],
    )
    if begin_pending_trigger_batch(host):
        return
    host._grant_priority(host.state.active_player)


def complete_trigger_order(
    host: TriggerProcessingHost,
    *,
    controller: str,
    values: Sequence[Any],
    continuation: Mapping[str, Any],
) -> None:
    """Complete a current or explicitly compatible historical order frame."""

    batch_id = continuation.get("trigger_batch_id") or continuation.get(
        "semantic_trigger_batch_id"
    )
    if batch_id is None and "trigger_ids" in continuation:
        _complete_legacy_delayed_trigger_order(
            host,
            controller=controller,
            values=values,
            continuation=continuation,
        )
        return
    if type(batch_id) is not str or not batch_id:
        raise GameRuleError("Trigger-order continuation is malformed")
    batch_key = (
        "trigger_batch_id"
        if "trigger_batch_id" in continuation
        else "semantic_trigger_batch_id"
    )
    if set(continuation) != {batch_key, "trigger_refs"}:
        raise GameRuleError("Trigger-order continuation is malformed")
    continuation_refs = continuation.get("trigger_refs")
    if (
        not isinstance(continuation_refs, list)
        or not continuation_refs
        or any(
            type(value) is not str or not value
            for value in continuation_refs
        )
        or len(set(continuation_refs)) != len(continuation_refs)
    ):
        raise GameRuleError("Trigger-order continuation is malformed")
    batch_index = next(
        (
            index
            for index, batch in enumerate(host.state.pending_trigger_batches)
            if batch.batch_id == batch_id
        ),
        None,
    )
    if batch_index != 0:
        raise GameRuleError("Trigger batch is no longer first in placement order")
    batch = host.state.pending_trigger_batches[batch_index]
    if (
        not batch.groups
        or sorted(continuation_refs)
        != sorted(item.ref for item in batch.groups[0].items)
    ):
        raise GameRuleError("Trigger-order continuation is stale")
    try:
        ordered, remaining = complete_pending_trigger_group(
            batch,
            controller=controller,
            refs=values,
        )
    except TriggerBatchError as exc:
        raise GameRuleError(str(exc)) from exc
    place_trigger_items(host, ordered)
    if remaining is None:
        host.state.pending_trigger_batches.pop(batch_index)
    else:
        replace_pending_trigger_batch(host, batch_index, remaining)
    if begin_pending_trigger_batch(host):
        return
    host._grant_priority(host.state.active_player)


def _historical_delay_group(host, ids, controller):
    """One-shot registrations may already be inactive. Never rebind to a live source."""
    records = {}
    aliases = {}
    for trigger in host.state.delayed_triggers:
        key = trigger.trigger_id
        if key not in ids:
            continue
        if key in records or type(trigger.ref) is not str or not trigger.ref.strip():
            raise GameRuleError("Ambiguous historical delayed trigger")
        if trigger.controller != controller:
            raise GameRuleError("Only the trigger controller may order this group")
        records[key] = trigger
        for name in (key, trigger.ref):
            if aliases.setdefault(name, key) != key:
                raise GameRuleError("Ambiguous historical delayed trigger reference")
    if len(records) != len(ids):
        raise GameRuleError("Historical delayed trigger is no longer available")
    return records, aliases


def _complete_legacy_delayed_trigger_order(
    host: TriggerProcessingHost,
    *,
    controller: str,
    values: Sequence[Any],
    continuation: Mapping[str, Any],
) -> None:
    if set(continuation) != {"groups", "after", "trigger_ids"} or (
        continuation.get("after") != "grant_priority"
    ):
        raise GameRuleError(
            "Historical delayed-trigger continuation is malformed"
        )
    raw_ids = continuation.get("trigger_ids")
    if not isinstance(raw_ids, list):
        raise GameRuleError(
            "Historical delayed-trigger continuation is malformed"
        )
    ids = list(raw_ids)
    if (
        not ids
        or any(type(value) is not str or not value for value in ids)
        or len(set(ids)) != len(ids)
        or isinstance(values, (str, bytes))
        or not isinstance(values, Sequence)
        or any(type(value) is not str for value in values)
    ):
        raise GameRuleError("Historical delayed-trigger continuation is malformed")
    available, aliases = _historical_delay_group(host, ids, controller)
    resolved = [aliases.get(value, value) for value in values]
    if sorted(resolved) != sorted(ids) or len(available) != len(ids):
        raise GameRuleError(
            "Trigger order must contain every listed trigger exactly once"
        )
    groups = continuation.get("groups", [])
    if not isinstance(groups, list):
        raise GameRuleError("Historical delayed-trigger groups are malformed")
    _validate_legacy_delayed_trigger_groups(
        host,
        groups,
        already_seen=ids,
    )
    place_trigger_items(
        host,
        [
            PendingTriggerItem.from_dict(
                TriggerProcessingOwner(host)
                .materialize_delayed_trigger(available[trigger_id])
                .to_dict()
            )
            for trigger_id in resolved
        ],
    )
    _resume_legacy_delayed_trigger_groups(host, groups)


def _validate_legacy_delayed_trigger_groups(
    host: TriggerProcessingHost,
    groups: Sequence[Any],
    *,
    already_seen: Sequence[str],
) -> None:
    seen = set(already_seen)
    for raw_group in groups:
        if not isinstance(raw_group, Mapping) or set(raw_group) != {
            "controller",
            "trigger_ids",
        }:
            raise GameRuleError("Historical delayed-trigger group is malformed")
        controller = raw_group["controller"]
        ids = raw_group["trigger_ids"]
        if (
            type(controller) is not str
            or not controller
            or not isinstance(ids, list)
            or not ids
            or any(type(value) is not str or not value for value in ids)
            or len(set(ids)) != len(ids)
            or seen.intersection(ids)
        ):
            raise GameRuleError("Historical delayed-trigger group is malformed")
        _historical_delay_group(host, ids, controller)
        seen.update(ids)


def _resume_legacy_delayed_trigger_groups(
    host: TriggerProcessingHost,
    groups: Sequence[Any],
) -> None:
    remaining = list(groups)
    while remaining:
        raw_group = remaining.pop(0)
        controller = raw_group["controller"]
        ids = raw_group["trigger_ids"]
        records, _ = _historical_delay_group(host, ids, controller)
        triggers = [records[key] for key in ids]
        if len(triggers) > 1:
            TriggerProcessingOwner(host).issue_trigger_order(
                controller,
                [(trigger.ref, trigger.label) for trigger in triggers],
                {
                    "groups": remaining,
                    "after": "grant_priority",
                    "trigger_ids": ids,
                },
            )
            return
        place_trigger_items(
            host,
            [
                PendingTriggerItem.from_dict(
                    TriggerProcessingOwner(host)
                    .materialize_delayed_trigger(triggers[0])
                    .to_dict()
                )
            ],
        )
    host._grant_priority(host.state.active_player)


def schedule_delayed_trigger(
    host: TriggerProcessingHost,
    **kwargs: Any,
) -> DelayedTrigger:
    return TriggerProcessingOwner(host).schedule_delayed_trigger(**kwargs)


def matching_delayed_triggers(
    host: TriggerProcessingHost,
    event_kind: str,
    context: Mapping[str, Any],
) -> list[DelayedTrigger]:
    return TriggerProcessingOwner(host).matching_delayed_triggers(
        event_kind, context
    )


def collect_watched_combat_draw_triggers(host, context, trigger_batch):
    from .rules.watched_combat_draw import WATCHED_COMBAT_DRAW_FIELD, watched_combat_draw_amount

    if watched_combat_draw_amount(context) is None:
        return
    owner = TriggerProcessingOwner(host)
    marked = {**context, WATCHED_COMBAT_DRAW_FIELD: 1}
    trigger_batch.extend(
        owner.materialize_delayed_trigger(trigger, event_context=context)
        for trigger in owner._active_delays()
        if WATCHED_COMBAT_DRAW_FIELD in trigger.condition and owner.trigger_matches(trigger, "damage.dealt", marked)
    )


def _delay_expired(expires_turn_sequence: int | None, turn_sequence: int, *, include_current_turn: bool) -> bool:
    if expires_turn_sequence is None:
        return False
    return expires_turn_sequence <= turn_sequence if include_current_turn else expires_turn_sequence < turn_sequence


def expire_watched_combat_draw_triggers(host: TriggerProcessingHost, *, include_current_turn: bool = False) -> None:
    from .rules.combat_damage_controller_reflection import FIELD as REFLECTION_FIELD
    from .rules.eot_subtype_combat_damage import FIELD as EOT_SUBTYPE_FIELD
    from .rules.watched_combat_draw import WATCHED_COMBAT_DRAW_FIELD

    for trigger in host.state.delayed_triggers:
        if (trigger.active
                and (WATCHED_COMBAT_DRAW_FIELD in trigger.condition or REFLECTION_FIELD in trigger.condition
                     or EOT_SUBTYPE_FIELD in trigger.condition
                     or "watched_attack_on_monarch" in trigger.condition)
                and _delay_expired(trigger.expires_turn_sequence, host.state.turn_sequence,
                                   include_current_turn=include_current_turn)):
            trigger.active = False


def collect_eot_subtype_combat_damage_triggers(host, context, trigger_batch):
    from .rules.eot_subtype_combat_damage import collect_eot_subtype_combat_damage_triggers as _collect

    _collect(host, context, trigger_batch)


def collect_combat_damage_controller_reflection_triggers(host, context, trigger_batch):
    from .rules.combat_damage_controller_reflection import (
        FIELD as REFLECTION_FIELD,
        reflection_occurrence,
    )

    owner = TriggerProcessingOwner(host)
    for trigger in owner._active_delays():
        if REFLECTION_FIELD not in trigger.condition:
            continue
        if trigger.expires_turn_sequence is not None and trigger.expires_turn_sequence < host.state.turn_sequence:
            continue
        if reflection_occurrence(host, context, trigger.controller, version=trigger.condition[REFLECTION_FIELD]) is not None:
            trigger_batch.append(owner.materialize_delayed_trigger(trigger, event_context=context))


def collect_controlled_combat_token_triggers(host, events, trigger_batch):
    from .rules.controlled_combat_monarch import collect_controlled_combat_monarch_triggers
    from .rules.controlled_combat_tokens import COMBAT_TOKEN_FIELD

    collect_controlled_combat_monarch_triggers(host, events, trigger_batch)

    owner = TriggerProcessingOwner(host)
    watches = tuple(trigger for trigger in owner._active_delays()
                    if COMBAT_TOKEN_FIELD in trigger.condition)
    if not watches:
        return
    for event in events:
        if (not event.was_dealt or not event.combat or event.target_kind != "player"
                or "creature" not in event.source_types or event.source_controller not in host.active_seats):
            continue
        context = {**event.semantic_context(), COMBAT_TOKEN_FIELD: 1}
        trigger_batch.extend(
            owner.materialize_delayed_trigger(trigger)
            for trigger in watches
            if owner.trigger_matches(trigger, "damage.dealt", context)
        )


def expire_controlled_combat_token_triggers(host: TriggerProcessingHost, *, include_current_turn: bool = False) -> None:
    from .rules.controlled_combat_monarch import CONTROLLED_COMBAT_MONARCH_FIELD
    from .rules.controlled_combat_tokens import COMBAT_TOKEN_FIELD

    for trigger in host.state.delayed_triggers:
        if (trigger.active and {COMBAT_TOKEN_FIELD, CONTROLLED_COMBAT_MONARCH_FIELD}.intersection(trigger.condition)
                and _delay_expired(trigger.expires_turn_sequence, host.state.turn_sequence,
                                   include_current_turn=include_current_turn)):
            trigger.active = False


def expire_same_turn_spell_cast_triggers(host: TriggerProcessingHost, *, include_current_turn: bool = False) -> None:
    from .event_spell_copy_model import NEXT_CAST_COPY_FIELD
    from .rules.next_cast_library_access import NEXT_CAST_LIBRARY_ACCESS
    from .rules.same_turn_life_gain_loss import FIELD as LIFE_GAIN_LOSS_FIELD

    fields = {NEXT_CAST_COPY_FIELD, NEXT_CAST_LIBRARY_ACCESS, TURN_CREATURE_CAST_DRAW_FIELD,
              NEXT_CREATURE_CAST_ENTRY, LIFE_GAIN_LOSS_FIELD}
    for trigger in host.state.delayed_triggers:
        if (trigger.active and fields.intersection(trigger.condition)
                and _delay_expired(trigger.expires_turn_sequence, host.state.turn_sequence,
                                   include_current_turn=include_current_turn)):
            trigger.active = False


expire_next_cast_copy_triggers = expire_same_turn_spell_cast_triggers


def expire_target_death_return_triggers(host: TriggerProcessingHost, *, include_current_turn: bool = False) -> None:
    from .delayed_object_model import TARGET_DEATH_RETURN_EVENT
    from .rules.experience_target_death import EVENT as TARGET_DEATH_EXPERIENCE_EVENT
    from .rules.watched_death_counter_draw import EVENT as WATCHED_DEATH_COUNTER_DRAW_EVENT, FIGHT_EVENT

    from .rules.monarch_transition import DEATH_MONARCH_EVENT

    events = {TARGET_DEATH_RETURN_EVENT, TARGET_DEATH_EXPERIENCE_EVENT, WATCHED_DEATH_COUNTER_DRAW_EVENT,
              FIGHT_EVENT, DEATH_MONARCH_EVENT}
    for trigger in host.state.delayed_triggers:
        if (trigger.active and trigger.event_kind in events
                and _delay_expired(trigger.expires_turn_sequence, host.state.turn_sequence,
                                   include_current_turn=include_current_turn)):
            trigger.active = False


def expire_turn_attacker_untap_triggers(host: TriggerProcessingHost) -> None:
    from .rules.main_phase_combat_runtime import expires_attack_untap_in_cleanup

    for trigger in host.state.delayed_triggers:
        if trigger.active and expires_attack_untap_in_cleanup(trigger, host.state.turn_sequence):
            trigger.active = False


def collect_ward_occurrences(
    host: TriggerProcessingHost,
    targeted_item: StackItem,
    *,
    target_refs: tuple[str, ...] | None = None,
) -> list[str]:
    return TriggerProcessingOwner(host).collect_ward_occurrences(targeted_item, target_refs=target_refs)


def complete_trigger_order_decision(
    host: TriggerProcessingHost,
    decision: Any,
) -> None:
    TriggerProcessingOwner(host).complete_trigger_order_decision(decision)


def begin_trigger_target_selection(host: TriggerProcessingHost) -> bool:
    return TriggerProcessingOwner(host).begin_target_selection()


def clear_pending_trigger_batches(host: TriggerProcessingHost) -> None:
    TriggerProcessingOwner(host).clear_pending_batches()


__all__ = [
    "TriggerProcessingOwner",
    "TriggerProcessingHostMixin",
    "TriggerProcessingHost",
    "begin_pending_trigger_batch",
    "begin_trigger_target_selection",
    "clear_pending_trigger_batches",
    "collect_ward_occurrences",
    "collect_trigger_items",
    "complete_trigger_order",
    "complete_trigger_order_decision",
    "enqueue_trigger_batch",
    "validate_delayed_receipt",
    "matching_delayed_triggers",
    "place_trigger_items",
    "schedule_delayed_trigger",
    "start_delayed_trigger_batch",
]
