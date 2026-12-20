"""Stage B real runtime handlers, bindings, intents, and exile time-counter trigger
discovery for P2 Batch 2 ``p2-sb-36`` (``p2-b2-23``).

Cards covered (``casting.lifecycle`` Suspend bundle):
1. Charnel Serenade (``54c3d8ba-ee7c-4f15-8ee3-e5daf860b428``, MKC)
   - Node 0: Surveil 3, then return a creature card from your graveyard to the
     battlefield with a finality counter on it. Exile Charnel Serenade with
     three time counters on it.
2. Watcher of Hours (``b2354092-7a4c-4e69-9c0a-0a2e146dc00c``, WHO)
   - Node 1: Whenever you remove a time counter from this card while it's exiled,
     surveil 1.
3. Dinosaurs on a Spaceship (``e3b4314b-e7a2-449a-af5a-817c8260adf1``, WHO)
   - Node 3: Whenever a time counter is removed from this card while it's exiled,
     create a 2/2 red and white Dinosaur creature token with flying and haste.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Sequence

from ..replacement.immutable import FrozenMap, thaw_value
from .context import ReadOnlyHandlerContext, SemanticNodeError
from .intents import IntentPlan

# ---------------------------------------------------------------------------
# Card, template, capability, and op constants
# ---------------------------------------------------------------------------

CHARNEL_NAME = "Charnel Serenade"
CHARNEL_ORACLE_ID = "54c3d8ba-ee7c-4f15-8ee3-e5daf860b428"
CHARNEL_TEMPLATE_ID = "p2-b2-23-charnel-serenade-resolve-v1"
CHARNEL_CAPABILITY = "spell.charnel_serenade_surveil_reanimate_finality_self_suspend"
CHARNEL_REANIMATE_OP = "p2_b2_23_charnel_serenade_reanimate"
CHARNEL_REANIMATE_HANDLER_ID = "choice.p2_b2_23.charnel_serenade_reanimate.v1"
CHARNEL_EXILE_SELF_OP = "p2_b2_23_charnel_serenade_exile_self"
CHARNEL_EXILE_SELF_HANDLER_ID = "p2.b2_23.charnel_serenade_exile_self.v1"
CHARNEL_RUNTIME_DEPS: tuple[str, ...] = (
    "library.surveil.fixed_controller",
    "counter.rule.finality",
    "stack.exile.resolving_spell_suspend",
    "counter.placement.quantity_replacement",
    "zone.change.destination_replacement",
)
CHARNEL_EXILE_SELF_DEPS: tuple[str, ...] = (
    "stack.exile.resolving_spell_suspend",
    "counter.placement.quantity_replacement",
    "zone.change.destination_replacement",
)

WATCHER_NAME = "Watcher of Hours"
WATCHER_ORACLE_ID = "b2354092-7a4c-4e69-9c0a-0a2e146dc00c"
WATCHER_TEMPLATE_ID = "p2-b2-23-watcher-of-hours-time-removed-surveil-v1"
WATCHER_CAPABILITY = "trigger.exile_time_removed_by_owner.surveil_1"
WATCHER_RUNTIME_DEPS: tuple[str, ...] = (
    "library.surveil.fixed_controller",
    "trigger.event.normalized_counter_removal",
    "trigger.placement.apnap",
)

DINOSAURS_NAME = "Dinosaurs on a Spaceship"
DINOSAURS_ORACLE_ID = "e3b4314b-e7a2-449a-af5a-817c8260adf1"
DINOSAURS_TEMPLATE_ID = "p2-b2-23-dinosaurs-time-removed-token-v1"
DINOSAURS_CAPABILITY = "trigger.exile_time_removed.create_dinosaur_token"
DINOSAURS_TOKEN_OP = "p2_b2_23_dinosaurs_token"
DINOSAURS_TOKEN_HANDLER_ID = "p2.b2_23.dinosaurs_time_removed_token.v1"
DINOSAURS_RUNTIME_DEPS: tuple[str, ...] = (
    "token.creation.fixed_definition",
    "trigger.event.normalized_counter_removal",
    "trigger.placement.apnap",
)

_DINOSAUR_TOKEN_CHARACTERISTICS = FrozenMap({
    "type_line": "Token Creature — Dinosaur",
    "colors": ("R", "W"),
    "power": "2",
    "toughness": "2",
    "keywords": ("Flying", "Haste"),
})

P2_B2_23_CAPABILITIES: tuple[str, ...] = (
    CHARNEL_CAPABILITY,
    WATCHER_CAPABILITY,
    DINOSAURS_CAPABILITY,
)

P2_B2_23_ORACLE_IDS: dict[str, str] = {
    CHARNEL_NAME: CHARNEL_ORACLE_ID,
    WATCHER_NAME: WATCHER_ORACLE_ID,
    DINOSAURS_NAME: DINOSAURS_ORACLE_ID,
}

P2_B2_23_OPS: frozenset[str] = frozenset({
    CHARNEL_REANIMATE_OP,
    CHARNEL_EXILE_SELF_OP,
    DINOSAURS_TOKEN_OP,
})

# ---------------------------------------------------------------------------
# 1. Charnel Serenade — reanimate with finality counter + exile self with 3 time
# ---------------------------------------------------------------------------


def bind_charnel_serenade_reanimate(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> dict[str, Any]:
    """Bind Charnel Serenade's mandatory graveyard reanimation step to its resolving spell."""
    del host
    if item.kind not in {"spell", "spell_copy"} or item.context.get("currently_resolving") is not True:
        raise ValueError("Charnel Serenade reanimate requires a resolving spell or spell copy")
    bound = dict(raw_effect)
    bound["player"] = item.controller
    bound["counter"] = str(raw_effect.get("counter") or "finality")
    return bound


@dataclass(frozen=True, slots=True)
class CharnelSerenadeReanimateIntent:
    actor: str
    stack_ref: str
    card_ref: str
    expected_logical_object_id: str
    counter: str
    reason: str

    def __post_init__(self) -> None:
        if any(
            type(v) is not str or not v
            for v in (
                self.actor,
                self.stack_ref,
                self.card_ref,
                self.expected_logical_object_id,
                self.counter,
                self.reason,
            )
        ):
            raise SemanticNodeError("Charnel Serenade reanimate intent requires nonempty identities")
        if self.counter != "finality":
            raise SemanticNodeError("Charnel Serenade reanimate counter must be 'finality'")


def execute_charnel_serenade_reanimate_intent(
    sink: Any,
    intent: CharnelSerenadeReanimateIntent,
) -> str | None:
    """Return the chosen creature card from graveyard to battlefield with a finality counter."""
    from ..entry_counter_model import EffectEntryCounter
    from .intents import ZoneMoveIntent

    card = sink._resolve_object(intent.actor, intent.card_ref, zones={"graveyard"})
    if card is None or card.owner != intent.actor or card.logical_object_id != intent.expected_logical_object_id:
        return None
    zone_intent = ZoneMoveIntent(
        actor=intent.actor,
        object_ref=intent.card_ref,
        expected_zones=("graveyard",),
        destination="battlefield",
        reason=intent.reason,
        new_controller=intent.actor,
        tapped_policy="untapped",
        optional_if_missing=True,
        expected_zone_change_counter=card.zone_change_counter,
        effect_entry_counters=(
            EffectEntryCounter(intent.counter, 1, intent.actor, intent.stack_ref, "122.6a"),
        ),
    )
    sink.move_object_intent(zone_intent)
    return intent.card_ref


def bind_charnel_serenade_exile_self(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> dict[str, Any]:
    """Bind Charnel Serenade's self-exile-with-time-counters step to its resolving spell."""
    del host
    if item.kind not in {"spell", "spell_copy"} or item.context.get("currently_resolving") is not True:
        raise ValueError("Charnel Serenade self-exile requires a resolving spell or spell copy")
    time_counters = raw_effect.get("time_counters", 3)
    if type(time_counters) is not int or time_counters < 1:
        raise ValueError("Charnel Serenade time_counters must be a positive integer")
    bound = dict(raw_effect)
    bound["time_counters"] = time_counters
    bound["_stack_ref"] = item.ref
    bound["_is_copy"] = item.kind == "spell_copy"
    bound["_card_object_id"] = item.card_object_id
    return bound


@dataclass(frozen=True, slots=True)
class CharnelSerenadeExileSelfIntent:
    actor: str
    stack_ref: str
    card_object_id: str | None
    is_copy: bool
    time_counters: int
    reason: str

    def __post_init__(self) -> None:
        if any(type(v) is not str or not v for v in (self.actor, self.stack_ref, self.reason)):
            raise SemanticNodeError("Charnel Serenade self-exile intent requires nonempty identities")
        if type(self.is_copy) is not bool:
            raise SemanticNodeError("Charnel Serenade is_copy must be a boolean")
        if type(self.time_counters) is not int or self.time_counters < 1:
            raise SemanticNodeError("Charnel Serenade time_counters must be a positive integer")
        if not self.is_copy and (type(self.card_object_id) is not str or not self.card_object_id):
            raise SemanticNodeError("Charnel Serenade self-exile requires a physical card object_id")


@dataclass(frozen=True, slots=True)
class CharnelSerenadeExileSelfHandler:
    operation: str = CHARNEL_EXILE_SELF_OP
    handler_id: str = CHARNEL_EXILE_SELF_HANDLER_ID
    schema_version: int = 1
    family: str = "zone.exile_self_suspend"
    rule_references: tuple[str, ...] = ("400.7", "608.2c", "702.62a", "707.10a")
    capability_dependencies: tuple[str, ...] = CHARNEL_EXILE_SELF_DEPS

    def lower(
        self,
        effect: Mapping[str, Any],
        context: ReadOnlyHandlerContext,
    ) -> IntentPlan:
        if context.source is None or not context.source.stack_ref:
            raise SemanticNodeError("Charnel Serenade self-exile requires a resolving stack spell")
        actor = context.query.require_active_seat(context.actor)
        time_counters = effect.get("time_counters", 3)
        if type(time_counters) is not int or time_counters < 1:
            raise SemanticNodeError("Charnel Serenade time_counters must be a positive integer")
        is_copy = bool(effect.get("_is_copy", False))
        card_object_id = effect.get("_card_object_id")
        if not is_copy and (type(card_object_id) is not str or not card_object_id):
            raise SemanticNodeError("Charnel Serenade self-exile requires its physical stack card")
        intent = CharnelSerenadeExileSelfIntent(
            actor=actor,
            stack_ref=str(effect.get("_stack_ref") or context.source.stack_ref),
            card_object_id=card_object_id if isinstance(card_object_id, str) else None,
            is_copy=is_copy,
            time_counters=time_counters,
            reason=context.default_reason,
        )
        return IntentPlan(self.operation, self.handler_id, (intent,))


def execute_charnel_serenade_exile_self_intent(
    sink: Any,
    intent: CharnelSerenadeExileSelfIntent,
) -> str | None:
    """Exile the physical resolving Charnel Serenade with three time counters on it."""
    from ..counter_placement import (
        CounterPlacementError,
        CounterPlacementRequest,
        commit_prepared_counter_placements,
        prepare_counter_placements,
    )
    from ..effect_runtime.linked_zone_movement import commit_resolved_zone_movement
    from ..errors import GameRuleError
    from ..zone_trigger_events import ZoneTransitionKind

    # CR 707.10a: a spell copy cannot be exiled as a card with time counters.
    if intent.is_copy:
        return None
    item = sink.state.stack[-1] if sink.state.stack else None
    if (
        item is None
        or item.ref != intent.stack_ref
        or item.controller != intent.actor
        or item.context.get("currently_resolving") is not True
    ):
        raise SemanticNodeError("Charnel Serenade self-exile requires its current resolving stack spell")
    card = sink.state.cards.get(intent.card_object_id or "")
    if card is None or card.zone != "stack" or card.object_kind != "card":
        return None
    with sink.transaction():
        commit_resolved_zone_movement(
            sink,
            card,
            {"_replacement_selections": ()},
            destination="exile",
            reason=intent.reason,
            transition_kind=ZoneTransitionKind.ORDINARY,
        )
        if card.zone == "exile":
            event_id = f"counter.place:{item.ref}:{card.ref}:self-suspend"
            try:
                prepared = prepare_counter_placements(
                    sink,
                    (
                        CounterPlacementRequest(
                            subject_kind="permanent",
                            subject_id=card.object_id,
                            counter_name="time",
                            amount=intent.time_counters,
                            placing_player=intent.actor,
                            source_ref=card.ref,
                            effect_generated=True,
                        ),
                    ),
                    selections=(),
                    event_ids=(event_id,),
                )
                commit_prepared_counter_placements(sink, prepared, reason=intent.reason)
            except CounterPlacementError as exc:
                raise GameRuleError(str(exc)) from exc
    return card.ref


# ---------------------------------------------------------------------------
# 2. Dinosaurs on a Spaceship — 2/2 R/W Dinosaur token with flying and haste
# ---------------------------------------------------------------------------


def bind_dinosaurs_token(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> dict[str, Any]:
    """Bind Dinosaurs on a Spaceship's exile time-counter trigger."""
    del host
    if item.kind != "triggered_ability" or item.context.get("currently_resolving") is not True:
        raise ValueError("Dinosaurs on a Spaceship trigger requires a resolving triggered ability")
    if item.context.get("event") != "counter.removed" or item.context.get("counter") != "time":
        raise ValueError("Dinosaurs on a Spaceship trigger requires a time counter.removed occurrence")
    bound = dict(raw_effect)
    bound["_controller"] = item.controller
    return bound


@dataclass(frozen=True, slots=True)
class DinosaursTokenIntent:
    actor: str
    stack_ref: str
    quantity: int
    name: str
    characteristics: FrozenMap
    reason: str

    def __post_init__(self) -> None:
        if any(type(v) is not str or not v for v in (self.actor, self.stack_ref, self.name, self.reason)):
            raise SemanticNodeError("Dinosaurs token intent requires nonempty identities")
        if type(self.quantity) is not int or self.quantity < 1:
            raise SemanticNodeError("Dinosaurs token quantity must be a positive integer")


@dataclass(frozen=True, slots=True)
class DinosaursTokenHandler:
    operation: str = DINOSAURS_TOKEN_OP
    handler_id: str = DINOSAURS_TOKEN_HANDLER_ID
    schema_version: int = 1
    family: str = "token.creation"
    rule_references: tuple[str, ...] = ("111.1", "603.2", "702.62")
    capability_dependencies: tuple[str, ...] = DINOSAURS_RUNTIME_DEPS

    def lower(
        self,
        effect: Mapping[str, Any],
        context: ReadOnlyHandlerContext,
    ) -> IntentPlan:
        if context.source is None or not context.source.stack_ref:
            raise SemanticNodeError("Dinosaurs token requires a resolving stack trigger")
        actor = context.query.require_active_seat(context.actor)
        quantity = effect.get("quantity", 1)
        if type(quantity) is not int or quantity < 1:
            raise SemanticNodeError("Dinosaurs token quantity must be a positive integer")
        name = str(effect.get("name") or "Dinosaur Token")
        chars = effect.get("characteristics")
        frozen_chars = FrozenMap(thaw_value(chars)) if isinstance(chars, Mapping) else _DINOSAUR_TOKEN_CHARACTERISTICS
        intent = DinosaursTokenIntent(
            actor=actor,
            stack_ref=context.source.stack_ref,
            quantity=quantity,
            name=name,
            characteristics=frozen_chars,
            reason=context.default_reason,
        )
        return IntentPlan(self.operation, self.handler_id, (intent,))


def execute_dinosaurs_token_intent(sink: Any, intent: DinosaursTokenIntent) -> tuple[str, ...]:
    """Create a 2/2 red and white Dinosaur creature token with flying and haste."""
    from ..token_creation import create_tokens

    item = sink.state.stack[-1] if sink.state.stack else None
    if (
        item is None
        or item.ref != intent.stack_ref
        or item.controller != intent.actor
        or item.context.get("currently_resolving") is not True
    ):
        raise SemanticNodeError("Dinosaurs token requires its current resolving stack trigger")
    created_refs = create_tokens(
        sink,
        intent.actor,
        name=intent.name,
        quantity=intent.quantity,
        tapped=False,
        characteristics=thaw_value(intent.characteristics),
        reason=intent.reason,
    )
    return tuple(created_refs)


# ---------------------------------------------------------------------------
# Exile time-counter removal trigger emitter (CR 603.2c / 702.62)
# ---------------------------------------------------------------------------


def _find_exile_time_trigger_program(host: Any, card: Any) -> tuple[Any, bool] | None:
    """Return ``(program, owner_only)`` for an exiled card's trusted time-removed trigger."""
    if not hasattr(host, "semantics") or not hasattr(host.semantics, "programs_for_oracle"):
        return None
    for program in host.semantics.programs_for_oracle(card.oracle_id):
        if getattr(program, "active_zone", None) != "exile":
            continue
        if getattr(program, "event", None) != "counter.removed":
            continue
        if not host.semantic_program_is_current_trusted(program):
            continue
        if card.oracle_id == WATCHER_ORACLE_ID and WATCHER_CAPABILITY in (program.capability_dependencies or ()):
            return program, True
        if card.oracle_id == DINOSAURS_ORACLE_ID and DINOSAURS_CAPABILITY in (program.capability_dependencies or ()):
            return program, False
    return None


def exile_time_counter_removed_trigger_items(
    host: Any,
    transitions: Sequence[Any],
    *,
    removing_player: str | None = None,
) -> tuple[Any, ...]:
    """Emit one trigger per time counter removed from a face-up exiled card.

    - ``Watcher of Hours``: triggers only when ``removing_player == card.owner``
      ("Whenever you remove a time counter from this card while it's exiled").
    - ``Dinosaurs on a Spaceship``: triggers regardless of who removed the counter
      ("Whenever a time counter is removed from this card while it's exiled").
    """
    from ..model import StackItem

    result: list[StackItem] = []
    for transition in transitions:
        if (
            transition.subject_kind != "permanent"
            or transition.counter_name != "time"
            or transition.applied_delta >= 0
        ):
            continue
        card = host.state.cards.get(transition.subject_id)
        if (
            card is None
            or card.zone != "exile"
            or card.object_kind != "card"
            or card.face_down
            or transition.expected_zone not in (None, "exile")
            or transition.expected_logical_object_id not in (None, card.logical_object_id)
        ):
            continue
        found = _find_exile_time_trigger_program(host, card)
        if found is None:
            continue
        program, owner_only = found
        if owner_only and removing_player != card.owner:
            continue
        removed_count = -int(transition.applied_delta)
        for _ in range(removed_count):
            ref = host._next_ref("S")
            result.append(
                StackItem(
                    stack_id=host._stable_runtime_id("stack", ref),
                    ref=ref,
                    kind="triggered_ability",
                    controller=card.owner,
                    label=program.label or f"{card.printed_name} — time counter removed",
                    source_object_id=card.object_id,
                    semantic_key=program.key,
                    visibility=list(host.seats),
                    context={
                        "event": "counter.removed",
                        "counter": "time",
                        "zone": "exile",
                        "card": card.ref,
                        "removing_player": removing_player,
                        "source_logical_object_id": card.logical_object_id,
                    },
                )
            )
    return tuple(result)


# ---------------------------------------------------------------------------
# Intent registry & dispatcher
# ---------------------------------------------------------------------------

P2_B2_23_HANDLERS: tuple[Any, ...] = (
    CharnelSerenadeExileSelfHandler(),
    DinosaursTokenHandler(),
)

P2_B2_23_INTENT_TYPES = (
    CharnelSerenadeReanimateIntent,
    CharnelSerenadeExileSelfIntent,
    DinosaursTokenIntent,
)


def execute_p2_b2_23_intent(sink: Any, intent: Any) -> tuple[str, Any]:
    if isinstance(intent, CharnelSerenadeReanimateIntent):
        return intent.actor, execute_charnel_serenade_reanimate_intent(sink, intent)
    if isinstance(intent, CharnelSerenadeExileSelfIntent):
        return intent.actor, execute_charnel_serenade_exile_self_intent(sink, intent)
    if isinstance(intent, DinosaursTokenIntent):
        return intent.actor, execute_dinosaurs_token_intent(sink, intent)
    raise TypeError(f"Unsupported p2_b2_23 intent {type(intent).__name__}")


def bind_p2_b2_23_effect(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op == CHARNEL_REANIMATE_OP:
        return bind_charnel_serenade_reanimate(host, item, raw_effect)
    if op == CHARNEL_EXILE_SELF_OP:
        return bind_charnel_serenade_exile_self(host, item, raw_effect)
    if op == DINOSAURS_TOKEN_OP:
        return bind_dinosaurs_token(host, item, raw_effect)
    return None


__all__ = [
    "CHARNEL_CAPABILITY",
    "CHARNEL_EXILE_SELF_DEPS",
    "CHARNEL_EXILE_SELF_HANDLER_ID",
    "CHARNEL_EXILE_SELF_OP",
    "CHARNEL_NAME",
    "CHARNEL_ORACLE_ID",
    "CHARNEL_REANIMATE_HANDLER_ID",
    "CHARNEL_REANIMATE_OP",
    "CHARNEL_RUNTIME_DEPS",
    "CHARNEL_TEMPLATE_ID",
    "CharnelSerenadeExileSelfHandler",
    "CharnelSerenadeExileSelfIntent",
    "CharnelSerenadeReanimateIntent",
    "DINOSAURS_CAPABILITY",
    "DINOSAURS_NAME",
    "DINOSAURS_ORACLE_ID",
    "DINOSAURS_RUNTIME_DEPS",
    "DINOSAURS_TEMPLATE_ID",
    "DINOSAURS_TOKEN_HANDLER_ID",
    "DINOSAURS_TOKEN_OP",
    "DinosaursTokenHandler",
    "DinosaursTokenIntent",
    "P2_B2_23_CAPABILITIES",
    "P2_B2_23_HANDLERS",
    "P2_B2_23_INTENT_TYPES",
    "P2_B2_23_OPS",
    "P2_B2_23_ORACLE_IDS",
    "WATCHER_CAPABILITY",
    "WATCHER_NAME",
    "WATCHER_ORACLE_ID",
    "WATCHER_RUNTIME_DEPS",
    "WATCHER_TEMPLATE_ID",
    "bind_charnel_serenade_exile_self",
    "bind_charnel_serenade_reanimate",
    "bind_dinosaurs_token",
    "bind_p2_b2_23_effect",
    "exile_time_counter_removed_trigger_items",
    "execute_charnel_serenade_exile_self_intent",
    "execute_charnel_serenade_reanimate_intent",
    "execute_dinosaurs_token_intent",
    "execute_p2_b2_23_intent",
]
