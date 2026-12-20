"""Consolidated P2 Stage B runtime module: tokens_counters_07_runtime.

Bundles: p2_b2_23_runtime, p2_b4_52_runtime
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Sequence
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap, thaw_value
from .context import ReadOnlyHandlerContext, SemanticNodeError
from .intents import IntentPlan
from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError
from .semantic_runtime_helpers_01 import shared_resolve_state_87928090 as _resolve_state
from .semantic_runtime_helpers_02 import shared_current_turn_sequence_d6fcaa9f as _current_turn_sequence
from .semantic_runtime_helpers_02 import shared_card_by_ref_fb1de3e9 as _card_by_ref
from .semantic_runtime_helpers_03 import shared_card_by_object_id_or_ref_457fd0d8 as _card_by_object_id_or_ref
from .semantic_runtime_helpers_01 import shared_card_controller_0e92d43a as _card_controller
from .semantic_runtime_helpers_01 import shared_card_owner_b8fc6491 as _card_owner
from .semantic_runtime_helpers_01 import shared_on_battlefield_b40dc9a3 as _on_battlefield
from .semantic_runtime_helpers_03 import shared_player_in_game_cf070c8a as _player_in_game
from .semantic_runtime_helpers_01 import shared_resolve_card_db_d6935d21 as _resolve_card_db
from .semantic_runtime_helpers_02 import shared_lookup_card_record_f7917812 as _lookup_card_record
from .semantic_runtime_helpers_03 import shared_card_type_line_53d94f30 as _card_type_line
from .semantic_runtime_helpers_03 import shared_is_creature_card_ae813483 as _is_creature_card
from .semantic_runtime_helpers_01 import shared_ensure_stats_list_e1f1ea9e as _ensure_stats_list
from .semantic_runtime_helpers_03 import shared_log_event_70ad093b as _log_event


# === p2_b2_23_runtime ===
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


# === p2_b4_52_runtime ===
# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

MARATH_ORACLE_ID = "fae87115-8749-4d25-a594-7139dd01a034"
MARATH_NAME = "Marath, Will of the Wild"

MARATH_ETB_CAPABILITY = "static.etb.marath_counters_equal_mana_spent"
MARATH_ETB_TEMPLATE_ID = "p2-b4-52-marath-etb-counters-v1"
MARATH_ETB_OP = "p2_b4_52_marath_etb_counters"
MARATH_ETB_HANDLER_ID = "choice.p2_b4_52.marath_etb_counters.v1"
MARATH_ETB_EVENT = "p2.b4_52.marath.etb_counters"
MARATH_ETB_STATS_KEY = "p2_b4_52_marath_etb_records"

MARATH_ACT_CAPABILITY = "activated.marath_remove_x_counters_modal"
MARATH_ACT_TEMPLATE_ID = "p2-b4-52-marath-activated-v1"
MARATH_ACT_OP = "p2_b4_52_marath_activated"
MARATH_ACT_HANDLER_ID = "choice.p2_b4_52.marath_activated.v1"
MARATH_ACT_EVENT = "p2.b4_52.marath.activated"
MARATH_ACT_STATS_KEY = "p2_b4_52_marath_activated_records"
MARATH_MODES: tuple[str, ...] = ("counters", "damage", "token")

MAYAEL_ORACLE_ID = "7f546d54-584d-4bec-8fbb-1ea2f8ab277e"
MAYAEL_NAME = "Mayael the Anima"
MAYAEL_CAPABILITY = "activated.mayael_top_five_creature_power5"
MAYAEL_TEMPLATE_ID = "p2-b4-52-mayael-activated-v1"
MAYAEL_OP = "p2_b4_52_mayael_activated"
MAYAEL_HANDLER_ID = "choice.p2_b4_52.mayael_activated.v1"
MAYAEL_EVENT = "p2.b4_52.mayael.activated"
MAYAEL_STATS_KEY = "p2_b4_52_mayael_records"

P2_B4_52_ORACLE_IDS: dict[str, str] = {
    MARATH_NAME: MARATH_ORACLE_ID,
    MAYAEL_NAME: MAYAEL_ORACLE_ID,
}

P2_B4_52_OPS: frozenset[str] = frozenset(
    {
        MARATH_ETB_OP,
        MARATH_ACT_OP,
        MAYAEL_OP,
    }
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

























def _is_planeswalker_or_battle(host_or_query: Any, card: Any) -> bool:
    tl = _card_type_line(host_or_query, card)
    if tl:
        types = type_parts(tl)[0]
        if "planeswalker" in types or "battle" in types:
            return True
    return False


def _card_power_value(host_or_query: Any, card: Any) -> int:
    """Return a card's printed power (or effective power if on battlefield)."""
    if _on_battlefield(card):
        query_fn = getattr(host_or_query, "_public_object_query_result", None)
        if callable(query_fn):
            try:
                row = query_fn(card, _maximum_layer=None)
                eff_p = getattr(row, "effective_power", None)
                if eff_p is not None:
                    return int(eff_p)
            except Exception:
                pass
    raw = getattr(card, "power", None)
    if raw is None:
        annotations = getattr(card, "annotations", None)
        if isinstance(annotations, Mapping):
            raw = annotations.get("power")
    if raw is None:
        rec = _lookup_card_record(host_or_query, card)
        if rec is not None:
            raw = getattr(rec, "power", None)
    if raw is None:
        return 0
    if isinstance(raw, int) and not isinstance(raw, bool):
        return raw
    s = str(raw).strip()
    if s.lstrip("-").isdigit():
        return int(s)
    return 0




def _ensure_counters_dict(card: Any) -> dict[str, int]:
    counters = getattr(card, "counters", None)
    if isinstance(counters, dict):
        return counters
    created: dict[str, int] = {}
    setattr(card, "counters", created)
    return created




def _move_card_safe(
    sink: Any,
    card: Any,
    destination: str,
    *,
    controller: str | None = None,
) -> bool:
    """Move ``card`` to ``destination`` via ZoneTransitionOwner with fallback."""
    state = _resolve_state(sink)
    object_id = str(getattr(card, "object_id", "") or "")
    if not object_id:
        return False
    try:
        from ..zone_transitions import ZoneTransitionOwner

        owner = ZoneTransitionOwner(sink)
        if controller is not None and destination == "battlefield":
            owner.move_card(object_id, destination, controller=controller)
        else:
            owner.move_card(object_id, destination)
        return True
    except Exception:
        pass
    old_zone = str(getattr(card, "zone", "") or "").lower()
    card_owner = _card_owner(card)
    players = getattr(state, "players", None) or {}
    pstate = players.get(card_owner)
    if pstate is not None:
        zones = getattr(pstate, "zones", None)
        if isinstance(zones, dict):
            src_zone = zones.get(old_zone)
            if isinstance(src_zone, list):
                src_zone[:] = [
                    x for x in src_zone if x != object_id and x != getattr(card, "ref", None)
                ]
            dst_zone = zones.get(destination)
            if isinstance(dst_zone, list) and object_id not in dst_zone:
                dst_zone.append(object_id)
    card.zone = destination
    if controller is not None and destination == "battlefield":
        card.controller = controller
    if destination != "battlefield":
        card.tapped = False
    return True


def _next_token_ids(state: Any) -> tuple[str, str]:
    cards = getattr(state, "cards", None) or {}
    idx = len(cards) + 1
    while f"tok_marath_{idx}" in cards:
        idx += 1
    return f"tok_marath_{idx}", f"token_marath_elem_{idx}"


def _create_elemental_token(
    sink: Any,
    controller: str,
    power_toughness: int,
    source_ref: str,
) -> dict[str, Any]:
    """Create an X/X green Elemental creature token on the battlefield."""
    state = _resolve_state(sink)
    from ..model import CardInstance

    oid, ref = _next_token_ids(state)
    token = CardInstance(
        object_id=oid,
        ref=ref,
        oracle_id=MARATH_ORACLE_ID,
        printed_name="Elemental",
        marked_damage=0,
        annotations={
            "is_token": True,
            "is_creature": True,
            "type_line": "Token Creature — Elemental",
            "colors": ["G"],
            "subtypes": ["Elemental"],
            "power": power_toughness,
            "toughness": power_toughness,
            "created_by_ref": source_ref,
        },
        zone="battlefield",
        owner=controller,
        controller=controller,
    )
    state.cards[oid] = token
    players = getattr(state, "players", None) or {}
    pstate = players.get(controller)
    if pstate is not None:
        zones = getattr(pstate, "zones", None)
        if isinstance(zones, dict):
            bf = zones.setdefault("battlefield", [])
            if oid not in bf:
                bf.append(oid)
    return {
        "object_id": oid,
        "ref": ref,
        "name": "Elemental",
        "power": power_toughness,
        "toughness": power_toughness,
        "colors": ["G"],
        "type_line": "Token Creature — Elemental",
        "controller": controller,
    }


def can_pay_generic(host_or_query: Any, seat: str, amount: int) -> bool:
    """Return True if ``seat``'s mana pool has at least ``amount`` total mana."""
    if amount <= 0:
        return True
    state = _resolve_state(host_or_query)
    pstate = (getattr(state, "players", None) or {}).get(seat)
    if pstate is None:
        return False
    pool = getattr(pstate, "mana_pool", None)
    if not isinstance(pool, Mapping):
        return False
    total = sum(max(0, int(v or 0)) for v in pool.values())
    return total >= amount


def _pay_generic(host_or_query: Any, seat: str, amount: int) -> bool:
    if amount <= 0:
        return True
    if not can_pay_generic(host_or_query, seat, amount):
        return False
    state = _resolve_state(host_or_query)
    pool = getattr(state.players[seat], "mana_pool", None)
    if not isinstance(pool, dict):
        return False
    remaining = amount
    for color in ("C", "R", "G", "W", "U", "B"):
        avail = int(pool.get(color, 0) or 0)
        if avail <= 0:
            continue
        take = min(avail, remaining)
        pool[color] = avail - take
        remaining -= take
        if remaining == 0:
            return True
    for color in list(pool.keys()):
        avail = int(pool.get(color, 0) or 0)
        if avail <= 0:
            continue
        take = min(avail, remaining)
        pool[color] = avail - take
        remaining -= take
        if remaining == 0:
            return True
    return remaining == 0


def can_pay_3rgw(host_or_query: Any, seat: str) -> bool:
    """Return True if ``seat``'s mana pool can pay ``{3}{R}{G}{W}``."""
    state = _resolve_state(host_or_query)
    pstate = (getattr(state, "players", None) or {}).get(seat)
    if pstate is None:
        return False
    pool = getattr(pstate, "mana_pool", None)
    if not isinstance(pool, Mapping):
        return False
    if int(pool.get("R", 0) or 0) < 1:
        return False
    if int(pool.get("G", 0) or 0) < 1:
        return False
    if int(pool.get("W", 0) or 0) < 1:
        return False
    total = sum(max(0, int(v or 0)) for v in pool.values())
    return total >= 6


def _pay_3rgw(host_or_query: Any, seat: str) -> bool:
    if not can_pay_3rgw(host_or_query, seat):
        return False
    state = _resolve_state(host_or_query)
    pool = getattr(state.players[seat], "mana_pool", None)
    if not isinstance(pool, dict):
        return False
    pool["R"] = int(pool.get("R", 0) or 0) - 1
    pool["G"] = int(pool.get("G", 0) or 0) - 1
    pool["W"] = int(pool.get("W", 0) or 0) - 1
    return _pay_generic(host_or_query, seat, 3)


def _marath_plus_counters(card: Any) -> int:
    counters = getattr(card, "counters", None)
    if not isinstance(counters, Mapping):
        return 0
    return max(0, int(counters.get("+1/+1", 0) or 0))


# ---------------------------------------------------------------------------
# Public query helpers
# ---------------------------------------------------------------------------

def legal_creatures_for_marath(host_or_query: Any) -> tuple[str, ...]:
    """Return refs of all creatures on the battlefield."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if not _on_battlefield(card):
            continue
        if not _is_creature_card(host_or_query, card):
            continue
        ref = str(getattr(card, "ref", "") or "")
        if ref:
            refs.append(ref)
    return tuple(refs)


def legal_any_targets_for_marath(host_or_query: Any) -> tuple[str, ...]:
    """Return refs of creatures, planeswalkers, battles, and in-game player seats."""
    state = _resolve_state(host_or_query)
    targets: list[str] = []
    cards = getattr(state, "cards", None) or {}
    for card in cards.values():
        if not _on_battlefield(card):
            continue
        if _is_creature_card(host_or_query, card) or _is_planeswalker_or_battle(host_or_query, card):
            ref = str(getattr(card, "ref", "") or "")
            if ref:
                targets.append(ref)
    players = getattr(state, "players", None) or {}
    for seat, pstate in players.items():
        if bool(getattr(pstate, "in_game", True)):
            targets.append(str(seat))
    return tuple(targets)


def mayael_top_five_and_eligible(
    host_or_query: Any,
    actor: str,
) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """Return ``(top_five_refs, eligible_creature_power5_refs)`` from top of
    ``actor``'s library (top card is ``library[-1]``, ordered top-to-bottom).
    """
    state = _resolve_state(host_or_query)
    pstate = (getattr(state, "players", None) or {}).get(actor)
    if pstate is None:
        return ((), ())
    zones = getattr(pstate, "zones", None) or {}
    library = zones.get("library")
    if not isinstance(library, list) or not library:
        return ((), ())
    top_ids = list(reversed(library[-5:]))
    top_refs: list[str] = []
    eligible_refs: list[str] = []
    for oid in top_ids:
        card = _card_by_object_id_or_ref(state, str(oid))
        if card is None:
            continue
        ref = str(getattr(card, "ref", "") or oid)
        top_refs.append(ref)
        if _is_creature_card(host_or_query, card) and _card_power_value(host_or_query, card) >= 5:
            eligible_refs.append(ref)
    return (tuple(top_refs), tuple(eligible_refs))


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class MarathEtbCountersIntent:
    actor: str
    source_ref: str
    mana_spent: int
    turn_sequence: int


@dataclass(frozen=True, slots=True)
class MarathActivatedIntent:
    actor: str
    source_ref: str
    mode: str
    x_value: int
    target_ref: str | None
    cost_already_paid: bool
    pay_mana_from_pool: bool
    turn_sequence: int


@dataclass(frozen=True, slots=True)
class MayaelActivatedIntent:
    actor: str
    source_ref: str
    chosen_ref: str | None
    bottom_order: tuple[str, ...]
    cost_already_paid: bool
    pay_mana_from_pool: bool
    turn_sequence: int


P2_B4_52_INTENT_TYPES = (
    MarathEtbCountersIntent,
    MarathActivatedIntent,
    MayaelActivatedIntent,
)


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------

def bind_p2_b4_52_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = str(raw_effect.get("op") or "")
    if op not in P2_B4_52_OPS:
        return None
    if raw_effect.get("p2_b4_52_version") != 1:
        raise SemanticNodeError(f"Unsupported p2_b4_52_version for {op}")

    bound = dict(raw_effect)
    controller = str(
        bound.get("_actor")
        or getattr(item, "controller", "")
        or ""
    )
    bound["_actor"] = controller

    source_ref = str(bound.get("_source_ref") or "")
    if not source_ref:
        source_oid = str(
            getattr(item, "source_object_id", "")
            or getattr(item, "card_object_id", "")
            or ""
        )
        if source_oid:
            card = _card_by_object_id_or_ref(host, source_oid)
            if card is not None:
                source_ref = str(getattr(card, "ref", "") or "")
    bound["_source_ref"] = source_ref

    item_ctx = getattr(item, "context", None)
    if isinstance(item_ctx, Mapping):
        if op == MARATH_ETB_OP:
            if "mana_spent" not in bound and "mana_spent" in item_ctx:
                bound["mana_spent"] = int(item_ctx["mana_spent"])
        elif op == MARATH_ACT_OP:
            for key in ("mode", "x_value", "target_ref", "cost_already_paid", "pay_mana_from_pool"):
                if key not in bound and key in item_ctx:
                    bound[key] = item_ctx[key]
        elif op == MAYAEL_OP:
            for key in ("chosen_ref", "bottom_order", "cost_already_paid", "pay_mana_from_pool"):
                if key not in bound and key in item_ctx:
                    bound[key] = item_ctx[key]

    targets = getattr(item, "targets", None)
    if targets and op == MARATH_ACT_OP and "target_ref" not in bound:
        first_target = targets[0]
        if isinstance(first_target, str):
            bound["target_ref"] = first_target

    return bound


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def _execute_marath_etb_counters(
    sink: Any,
    intent: MarathEtbCountersIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.actor
    mana_spent = max(0, int(intent.mana_spent))
    card = _card_by_ref(state, intent.source_ref)
    if card is None:
        details = {
            "source_ref": intent.source_ref,
            "mana_spent": mana_spent,
            "counters_added": 0,
            "applied": False,
            "reason": "source_not_found",
            "turn_sequence": intent.turn_sequence,
        }
        return actor, details

    counters = _ensure_counters_dict(card)
    if mana_spent > 0:
        counters["+1/+1"] = int(counters.get("+1/+1", 0) or 0) + mana_spent
    total_plus = int(counters.get("+1/+1", 0) or 0)

    details = {
        "source_ref": intent.source_ref,
        "source_object_id": str(getattr(card, "object_id", "") or ""),
        "mana_spent": mana_spent,
        "counters_added": mana_spent,
        "total_plus_one_counters": total_plus,
        "applied": True,
        "turn_sequence": intent.turn_sequence,
    }
    pstate = (getattr(state, "players", None) or {}).get(actor)
    if pstate is not None:
        _ensure_stats_list(pstate, MARATH_ETB_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        actor,
        MARATH_ETB_EVENT,
        f"{MARATH_NAME}: enters with {mana_spent} +1/+1 counter(s) (total {total_plus})",
        details,
    )
    return actor, details


def _execute_marath_activated(
    sink: Any,
    intent: MarathActivatedIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.actor
    mode = str(intent.mode or "").strip().lower()
    x_value = int(intent.x_value)

    if mode not in MARATH_MODES:
        raise SemanticNodeError(f"Unsupported {MARATH_NAME} mode: {mode!r}")
    if x_value < 1:
        raise SemanticNodeError(f"{MARATH_NAME}: X can't be 0 (got {x_value})")

    marath = _card_by_ref(state, intent.source_ref)
    if not intent.cost_already_paid:
        if marath is None or not _on_battlefield(marath):
            details = {
                "source_ref": intent.source_ref,
                "mode": mode,
                "x_value": x_value,
                "resolved": False,
                "reason": "source_not_on_battlefield",
                "turn_sequence": intent.turn_sequence,
            }
            return actor, details
        if _marath_plus_counters(marath) < x_value:
            details = {
                "source_ref": intent.source_ref,
                "mode": mode,
                "x_value": x_value,
                "resolved": False,
                "reason": "insufficient_counters",
                "turn_sequence": intent.turn_sequence,
            }
            return actor, details
        if intent.pay_mana_from_pool and not _pay_generic(state, actor, x_value):
            details = {
                "source_ref": intent.source_ref,
                "mode": mode,
                "x_value": x_value,
                "resolved": False,
                "reason": "insufficient_mana",
                "turn_sequence": intent.turn_sequence,
            }
            return actor, details
        counters = _ensure_counters_dict(marath)
        counters["+1/+1"] = int(counters.get("+1/+1", 0) or 0) - x_value

    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "mode": mode,
        "x_value": x_value,
        "target_ref": intent.target_ref,
        "resolved": True,
        "turn_sequence": intent.turn_sequence,
    }

    if mode == "counters":
        target = _card_by_ref(state, str(intent.target_ref or ""))
        if target is None or not _on_battlefield(target) or not _is_creature_card(sink, target):
            details["resolved"] = False
            details["reason"] = "illegal_or_missing_creature_target"
        else:
            tcounters = _ensure_counters_dict(target)
            tcounters["+1/+1"] = int(tcounters.get("+1/+1", 0) or 0) + x_value
            details["target_total_plus_one_counters"] = tcounters["+1/+1"]
            summary = f"{MARATH_NAME}: put {x_value} +1/+1 counter(s) on {target.ref}"
            _log_event(sink, actor, MARATH_ACT_EVENT, summary, details)
            pstate = (getattr(state, "players", None) or {}).get(actor)
            if pstate is not None:
                _ensure_stats_list(pstate, MARATH_ACT_STATS_KEY).append(dict(details))
            return actor, details

    elif mode == "damage":
        tref = str(intent.target_ref or "")
        players = getattr(state, "players", None) or {}
        if tref in players and _player_in_game(state, tref):
            p_target = players[tref]
            p_target.life = int(getattr(p_target, "life", 0)) - x_value
            details["target_kind"] = "player"
            details["damage_dealt"] = x_value
            details["target_life_after"] = p_target.life
            summary = f"{MARATH_NAME}: dealt {x_value} damage to {tref} (life {p_target.life})"
            _log_event(sink, actor, MARATH_ACT_EVENT, summary, details)
            pstate = players.get(actor)
            if pstate is not None:
                _ensure_stats_list(pstate, MARATH_ACT_STATS_KEY).append(dict(details))
            return actor, details

        target = _card_by_ref(state, tref)
        if target is None or not _on_battlefield(target) or not (
            _is_creature_card(sink, target) or _is_planeswalker_or_battle(sink, target)
        ):
            details["resolved"] = False
            details["reason"] = "illegal_or_missing_damage_target"
        else:
            if _is_creature_card(sink, target):
                target.marked_damage = int(getattr(target, "marked_damage", 0) or 0) + x_value
                details["target_kind"] = "creature"
                details["target_marked_damage"] = target.marked_damage
            else:
                tcounters = _ensure_counters_dict(target)
                key = "loyalty" if "planeswalker" in type_parts(_card_type_line(sink, target))[0] else "defense"
                cur = int(tcounters.get(key, 0) or 0)
                tcounters[key] = max(0, cur - x_value)
                details["target_kind"] = "planeswalker_or_battle"
                details[f"target_{key}_after"] = tcounters[key]
            details["damage_dealt"] = x_value
            summary = f"{MARATH_NAME}: dealt {x_value} damage to {target.ref}"
            _log_event(sink, actor, MARATH_ACT_EVENT, summary, details)
            pstate = players.get(actor)
            if pstate is not None:
                _ensure_stats_list(pstate, MARATH_ACT_STATS_KEY).append(dict(details))
            return actor, details

    elif mode == "token":
        tok_info = _create_elemental_token(sink, actor, x_value, intent.source_ref)
        details["token"] = tok_info
        details["token_ref"] = tok_info["ref"]
        summary = f"{MARATH_NAME}: created {x_value}/{x_value} green Elemental token ({tok_info['ref']})"
        _log_event(sink, actor, MARATH_ACT_EVENT, summary, details)
        pstate = (getattr(state, "players", None) or {}).get(actor)
        if pstate is not None:
            _ensure_stats_list(pstate, MARATH_ACT_STATS_KEY).append(dict(details))
        return actor, details

    _log_event(sink, actor, MARATH_ACT_EVENT, f"{MARATH_NAME}: {details.get('reason')}", details)
    return actor, details


def _execute_mayael_activated(
    sink: Any,
    intent: MayaelActivatedIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.actor
    mayael = _card_by_ref(state, intent.source_ref)

    if not intent.cost_already_paid:
        if mayael is None or not _on_battlefield(mayael):
            return actor, {
                "source_ref": intent.source_ref,
                "resolved": False,
                "reason": "source_not_on_battlefield",
                "turn_sequence": intent.turn_sequence,
            }
        if bool(getattr(mayael, "tapped", False)):
            return actor, {
                "source_ref": intent.source_ref,
                "resolved": False,
                "reason": "source_already_tapped",
                "turn_sequence": intent.turn_sequence,
            }
        if intent.pay_mana_from_pool and not _pay_3rgw(state, actor):
            return actor, {
                "source_ref": intent.source_ref,
                "resolved": False,
                "reason": "insufficient_mana",
                "turn_sequence": intent.turn_sequence,
            }
        mayael.tapped = True

    top_refs, eligible_refs = mayael_top_five_and_eligible(sink, actor)
    pstate = (getattr(state, "players", None) or {}).get(actor)
    if pstate is None:
        return actor, {
            "source_ref": intent.source_ref,
            "resolved": False,
            "reason": "actor_not_found",
            "turn_sequence": intent.turn_sequence,
        }
    library = (getattr(pstate, "zones", None) or {}).get("library")
    if not isinstance(library, list) or not top_refs:
        details = {
            "source_ref": intent.source_ref,
            "looked_refs": [],
            "eligible_refs": [],
            "chosen_ref": None,
            "bottom_refs": [],
            "resolved": True,
            "turn_sequence": intent.turn_sequence,
        }
        _ensure_stats_list(pstate, MAYAEL_STATS_KEY).append(dict(details))
        _log_event(sink, actor, MAYAEL_EVENT, f"{MAYAEL_NAME}: library empty", details)
        return actor, details

    chosen_ref: str | None = intent.chosen_ref
    if chosen_ref is not None and chosen_ref not in eligible_refs:
        raise SemanticNodeError(
            f"Illegal card chosen for {MAYAEL_NAME}: {chosen_ref!r}"
        )

    # Remove the looked-at cards from the top of the library first so we can
    # cleanly place the chosen card on the battlefield and the rest on bottom.
    top_cards: dict[str, Any] = {}
    top_oids: set[str] = set()
    for ref in top_refs:
        card = _card_by_ref(state, ref)
        if card is not None:
            top_cards[ref] = card
            top_oids.add(str(getattr(card, "object_id", "")))

    remaining_refs = [ref for ref in top_refs if ref != chosen_ref]

    # Put chosen creature onto battlefield if selected.
    put_onto_battlefield: str | None = None
    if chosen_ref is not None and chosen_ref in top_cards:
        chosen_card = top_cards[chosen_ref]
        _move_card_safe(sink, chosen_card, "battlefield", controller=actor)
        put_onto_battlefield = chosen_ref

    # Reorder the remaining looked-at cards for the bottom of library.
    ordered_bottom: list[str] = []
    seen: set[str] = set()
    for ref in intent.bottom_order:
        if ref in remaining_refs and ref not in seen:
            ordered_bottom.append(ref)
            seen.add(ref)
    for ref in remaining_refs:
        if ref not in seen:
            ordered_bottom.append(ref)
            seen.add(ref)

    # Strip remaining looked-at card IDs from library and prepend at index 0
    # (so ordered_bottom[0] is on top of the bottom batch, ordered_bottom[-1]
    # is the very bottom card of the library).
    bottom_oids = [
        str(getattr(top_cards[r], "object_id", ""))
        for r in ordered_bottom
        if r in top_cards
    ]
    bottom_oid_set = set(bottom_oids)
    library[:] = [oid for oid in library if str(oid) not in bottom_oid_set and str(oid) not in top_oids]
    library[0:0] = list(reversed(bottom_oids))

    details = {
        "source_ref": intent.source_ref,
        "looked_refs": list(top_refs),
        "eligible_refs": list(eligible_refs),
        "chosen_ref": put_onto_battlefield,
        "bottom_refs": ordered_bottom,
        "resolved": True,
        "turn_sequence": intent.turn_sequence,
    }
    _ensure_stats_list(pstate, MAYAEL_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        actor,
        MAYAEL_EVENT,
        (
            f"{MAYAEL_NAME}: looked at {len(top_refs)} card(s), "
            f"put {put_onto_battlefield or 'none'} onto battlefield, "
            f"{len(ordered_bottom)} on bottom"
        ),
        details,
    )
    return actor, details


def execute_p2_b4_52_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, MarathEtbCountersIntent):
        return _execute_marath_etb_counters(sink, intent)
    if isinstance(intent, MarathActivatedIntent):
        return _execute_marath_activated(sink, intent)
    if isinstance(intent, MayaelActivatedIntent):
        return _execute_mayael_activated(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b4_52 intent: {type(intent).__name__}")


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
