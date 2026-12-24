"""Consolidated P2 Stage B runtime module: bounce_exile_04_runtime.

Bundles: p2_b2_09_runtime, p2_b6_53_runtime
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from .context import ReadOnlyHandlerContext, SemanticNodeError
from .intents import IntentPlan
from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError
from .semantic_runtime_helpers_01 import shared_resolve_state_87928090 as _resolve_state
from .semantic_runtime_helpers_02 import shared_current_turn_sequence_3606e6e2 as _current_turn_sequence
from .semantic_runtime_helpers_02 import shared_card_by_ref_fb1de3e9 as _card_by_ref
from .semantic_runtime_helpers_01 import shared_card_record_for_1d70c5ca as _card_record_for
from .semantic_runtime_helpers_02 import shared_card_type_line_e0a3a392 as _card_type_line
from .semantic_runtime_helpers_03 import shared_card_types_f5a10b6c as _card_types
from .semantic_runtime_helpers_03 import shared_is_battlefield_creature_f433ba60 as _is_battlefield_creature
from .semantic_runtime_helpers_01 import shared_ensure_stats_list_789c30e6 as _ensure_stats_list
from .semantic_runtime_helpers_03 import shared_log_event_1bf4bccd as _log_event
from .semantic_runtime_helpers_03 import shared_bind_controller_source_fields as _bind_source_fields


# === p2_b2_09_runtime ===
# ---------------------------------------------------------------------------
# Card, template, capability, and op constants
# ---------------------------------------------------------------------------

HAKBAL_NAME = "Hakbal of the Surging Soul"
HAKBAL_ORACLE_ID = "687e772a-cdfe-41fd-a066-6cb3aee04193"

HAKBAL_COMBAT_EXPLORE_TEMPLATE_ID = "p2-b2-09-hakbal-combat-merfolk-explore-v1"
HAKBAL_COMBAT_EXPLORE_CAPABILITY = "trigger.beginning_combat.each_controlled_merfolk_explores"
HAKBAL_COMBAT_EXPLORE_OP = "p2_b2_09_hakbal_combat_merfolk_explore"
HAKBAL_COMBAT_EXPLORE_HANDLER_ID = "choice.p2_b2_09.hakbal-combat-merfolk-explore.v1"
HAKBAL_COMBAT_EXPLORE_DEPS: tuple[str, ...] = (
    "trigger.event.creature_explores",
    "trigger.placement.apnap",
)

HAKBAL_ATTACK_TEMPLATE_ID = "p2-b2-09-hakbal-attack-land-or-draw-v1"
HAKBAL_ATTACK_CAPABILITY = "trigger.attack.optional_hand_land_or_draw"
HAKBAL_ATTACK_OP = "p2_b2_09_hakbal_attack_land_or_draw"
HAKBAL_ATTACK_HANDLER_ID = "choice.p2_b2_09.hakbal-attack-land-or-draw.v1"
HAKBAL_ATTACK_DEPS: tuple[str, ...] = (
    "zone.draw.library_to_hand",
    "trigger.event.normalized_self_attack",
    "trigger.placement.apnap",
)

NARFI_NAME = "King Narfi's Betrayal"
NARFI_ORACLE_ID = "35c416c6-f522-4b4c-93db-75c4e01843d1"

NARFI_CH1_TEMPLATE_ID = "p2-b2-09-narfi-chapter-1-mill-exile-v1"
NARFI_CH1_CAPABILITY = "saga.chapter.each_player_mill_exile_creature_or_planeswalker"
NARFI_CH1_MILL_OP = "p2_b2_09_narfi_chapter_1_mill"
NARFI_CH1_MILL_HANDLER_ID = "p2.b2_09.narfi-chapter-1-mill.v1"
NARFI_CH1_EXILE_OP = "p2_b2_09_narfi_chapter_1_exile"
NARFI_CH1_EXILE_HANDLER_ID = "choice.p2_b2_09.narfi-chapter-1-exile.v1"
NARFI_CH1_DEPS: tuple[str, ...] = (
    "counter.producer.saga_lore",
    "state_based.saga_final_chapter",
    "trigger.placement.apnap",
)

NARFI_CH23_TEMPLATE_ID = "p2-b2-09-narfi-chapter-23-cast-exiled-any-color-v1"
NARFI_CH23_CAPABILITY = "saga.chapter.cast_linked_exiled_any_color_eot"
NARFI_CH23_OP = "p2_b2_09_narfi_chapter_23_grant_cast"
NARFI_CH23_HANDLER_ID = "p2.b2_09.narfi-chapter-23-grant-cast.v1"
NARFI_CH23_DEPS: tuple[str, ...] = (
    "counter.producer.saga_lore",
    "state_based.saga_final_chapter",
    "trigger.placement.apnap",
)

NARFI_EXILE_SOURCE_KEY = "p2_b2_09_narfi_exiled_by"

NICANZIL_NAME = "Nicanzil, Current Conductor"
NICANZIL_ORACLE_ID = "4cb86fb6-3e06-4c67-aee0-d5952178f664"

NICANZIL_LAND_TEMPLATE_ID = "p2-b2-09-nicanzil-explore-land-put-tapped-v1"
NICANZIL_LAND_CAPABILITY = "trigger.creature_explores_land.optional_hand_land_tapped"
NICANZIL_LAND_OP = "p2_b2_09_nicanzil_explore_land_put_tapped"
NICANZIL_LAND_HANDLER_ID = "choice.p2_b2_09.nicanzil-explore-land-put-tapped.v1"
NICANZIL_LAND_DEPS: tuple[str, ...] = (
    "trigger.event.creature_explores",
    "trigger.placement.apnap",
)

NICANZIL_NONLAND_TEMPLATE_ID = "p2-b2-09-nicanzil-explore-nonland-counter-v1"
NICANZIL_NONLAND_CAPABILITY = "trigger.creature_explores_nonland.self_plus_counter"
NICANZIL_NONLAND_OP = "p2_b2_09_nicanzil_explore_nonland_counter"
NICANZIL_NONLAND_HANDLER_ID = "p2.b2_09.nicanzil-explore-nonland-counter.v1"
NICANZIL_NONLAND_DEPS: tuple[str, ...] = (
    "trigger.event.creature_explores",
    "counter.producer.fixed_effect",
    "trigger.placement.apnap",
)

P2_B2_09_CAPABILITIES: tuple[str, ...] = (
    HAKBAL_COMBAT_EXPLORE_CAPABILITY,
    HAKBAL_ATTACK_CAPABILITY,
    NARFI_CH1_CAPABILITY,
    NARFI_CH23_CAPABILITY,
    NICANZIL_LAND_CAPABILITY,
    NICANZIL_NONLAND_CAPABILITY,
)

P2_B2_09_ORACLE_IDS: dict[str, str] = {
    HAKBAL_NAME: HAKBAL_ORACLE_ID,
    NARFI_NAME: NARFI_ORACLE_ID,
    NICANZIL_NAME: NICANZIL_ORACLE_ID,
}

# ---------------------------------------------------------------------------
# Saga chapter compiler hook (King Narfi's Betrayal)
# ---------------------------------------------------------------------------

_NARFI_CH1_BODY = (
    "each player mills four cards. "
    "then you may exile a creature or planeswalker card from each graveyard."
)
_NARFI_CH23_BODY = (
    "until end of turn, you may cast spells from among cards exiled with this saga, "
    "and you may spend mana as though it were mana of any color to cast those spells."
)


def narfi_chapter_template(chapters: tuple[int, ...], body: str):
    """Recognize King Narfi's Betrayal chapter text for ``saga_chapter_nodes``."""
    normalized = " ".join(str(body or "").split()).casefold()
    if chapters == (1,) and normalized == _NARFI_CH1_BODY:
        effects = (
            {"op": NARFI_CH1_MILL_OP, "p2_b2_09_version": 1, "count": 4},
            {"op": NARFI_CH1_EXILE_OP, "p2_b2_09_version": 1},
        )
        return (
            (
                NARFI_CH1_TEMPLATE_ID,
                effects,
                None,
                ("p2-b2-09", "cr-701-13-mill", "cr-714-sagas"),
            ),
            (),
            (NARFI_CH1_CAPABILITY, *NARFI_CH1_DEPS),
        )
    if chapters == (2, 3) and normalized == _NARFI_CH23_BODY:
        effects = (
            {"op": NARFI_CH23_OP, "p2_b2_09_version": 1},
        )
        return (
            (
                NARFI_CH23_TEMPLATE_ID,
                effects,
                None,
                ("p2-b2-09", "cr-607-2a-linked-abilities", "cr-714-sagas"),
            ),
            (),
            (NARFI_CH23_CAPABILITY, *NARFI_CH23_DEPS),
        )
    return None


# ---------------------------------------------------------------------------
# Pure helper predicates
# ---------------------------------------------------------------------------


def _source_identity(host: Any, item: Any) -> tuple[str, str]:
    """Return ``(source_object_id, source_logical_object_id)`` for a trigger item."""
    source_oid = str(item.source_object_id or "")
    source_logical = str(item.context.get("source_logical_object_id") or "")
    if source_oid and not source_logical:
        card = host.state.cards.get(source_oid)
        if card is not None:
            source_logical = str(card.logical_object_id)
    return source_oid, source_logical


def _merfolk_subjects_for_controller(host: Any, controller: str) -> list[dict[str, Any]]:
    """Snapshot all controlled battlefield Merfolk creatures for simultaneous explore."""
    subjects: list[dict[str, Any]] = []
    for card in host.state.cards.values():
        if card.zone != "battlefield" or card.phased_out or card.controller != controller:
            continue
        data = host._effective_card_data(card)
        types, subtypes, _supertypes = host._type_parts(str(data.get("type_line") or ""))
        norm_types = tuple(sorted({str(t).casefold() for t in types if t}))
        norm_subtypes = {str(s).casefold() for s in subtypes if s}
        if "creature" in norm_types and "merfolk" in norm_subtypes:
            subjects.append(
                {
                    "ref": card.ref,
                    "object_id": card.object_id,
                    "logical_object_id": card.logical_object_id,
                    "controller": card.controller,
                    "types": list(norm_types),
                }
            )
    subjects.sort(key=lambda row: row["ref"])
    return subjects


def is_card_exiled_by_narfi(card: Any, source_logical_object_id: str) -> bool:
    """True iff ``card`` is still the exact exiled incarnation linked to ``source_logical_object_id``."""
    if (
        card is None
        or card.zone != "exile"
        or card.face_down
        or not card.is_card_object
        or not source_logical_object_id
    ):
        return False
    marker = card.annotations.get(NARFI_EXILE_SOURCE_KEY)
    if not isinstance(marker, Mapping):
        return False
    return (
        marker.get("schema_version") == 1
        and marker.get("source_logical_object_id") == source_logical_object_id
        and marker.get("exiled_logical_object_id") == card.logical_object_id
    )


# ---------------------------------------------------------------------------
# Occurrence binders (called from stack_effect_binding._bind_original_occurrence_result)
# ---------------------------------------------------------------------------


def bind_hakbal_combat_explore(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> dict[str, Any]:
    if item.kind != "triggered_ability" or item.context.get("currently_resolving") is not True:
        raise ValueError("Hakbal combat explore trigger requires a resolving triggered ability")
    if item.context.get("event") != "step.begin":
        raise ValueError("Hakbal combat explore trigger requires a step.begin occurrence")
    if "_remaining_subjects" in raw_effect:
        return dict(raw_effect)
    subjects = _merfolk_subjects_for_controller(host, item.controller)
    return {
        "op": HAKBAL_COMBAT_EXPLORE_OP,
        "p2_b2_09_version": 1,
        "player": item.controller,
        "_remaining_subjects": subjects,
    }


def bind_hakbal_attack_land_or_draw(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> dict[str, Any]:
    del host
    if item.kind != "triggered_ability" or item.context.get("currently_resolving") is not True:
        raise ValueError("Hakbal attack trigger requires a resolving triggered ability")
    if item.context.get("event") != "creature.attacks":
        raise ValueError("Hakbal attack trigger requires a creature.attacks occurrence")
    return {
        "op": HAKBAL_ATTACK_OP,
        "p2_b2_09_version": 1,
        "player": item.controller,
    }


def bind_narfi_chapter_1_mill(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> dict[str, Any]:
    del host
    if item.kind != "triggered_ability" or item.context.get("currently_resolving") is not True:
        raise ValueError("King Narfi chapter I mill requires a resolving triggered ability")
    if item.context.get("event") != "saga.chapter.1":
        raise ValueError("King Narfi chapter I mill requires a saga.chapter.1 occurrence")
    count = raw_effect.get("count", 4)
    if type(count) is not int or count < 1:
        raise ValueError("King Narfi chapter I mill count must be a positive integer")
    return {
        "op": NARFI_CH1_MILL_OP,
        "p2_b2_09_version": 1,
        "player": item.controller,
        "count": count,
    }


def bind_narfi_chapter_1_exile(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> dict[str, Any]:
    if item.kind != "triggered_ability" or item.context.get("currently_resolving") is not True:
        raise ValueError("King Narfi chapter I exile requires a resolving triggered ability")
    if item.context.get("event") != "saga.chapter.1":
        raise ValueError("King Narfi chapter I exile requires a saga.chapter.1 occurrence")
    if "_remaining_owners" in raw_effect:
        return dict(raw_effect)
    source_oid, source_logical = _source_identity(host, item)
    if not source_logical:
        raise ValueError("King Narfi chapter I exile requires source logical identity")
    return {
        "op": NARFI_CH1_EXILE_OP,
        "p2_b2_09_version": 1,
        "player": item.controller,
        "_source_object_id": source_oid,
        "_source_logical_object_id": source_logical,
    }


def bind_narfi_chapter_23_grant_cast(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> dict[str, Any]:
    del raw_effect
    if item.kind != "triggered_ability" or item.context.get("currently_resolving") is not True:
        raise ValueError("King Narfi chapter II/III requires a resolving triggered ability")
    if item.context.get("event") not in {"saga.chapter.2", "saga.chapter.3"}:
        raise ValueError("King Narfi chapter II/III requires a saga.chapter.2 or saga.chapter.3 occurrence")
    source_oid, source_logical = _source_identity(host, item)
    if not source_logical:
        raise ValueError("King Narfi chapter II/III requires source logical identity")
    return {
        "op": NARFI_CH23_OP,
        "p2_b2_09_version": 1,
        "player": item.controller,
        "_source_object_id": source_oid,
        "_source_logical_object_id": source_logical,
    }


def _bind_narfi_occurrence(
    host: Any, item: Any, raw_effect: Mapping[str, Any],
) -> tuple[Any, dict[str, Any] | None] | None:
    """Bind a Narfi chapter occurrence. A bare ``None`` leaves it unclaimed."""
    if raw_effect.get("op") == NARFI_CH1_MILL_OP:
        return item, bind_narfi_chapter_1_mill(host, item, raw_effect)
    if raw_effect.get("op") == NARFI_CH1_EXILE_OP:
        return item, bind_narfi_chapter_1_exile(host, item, raw_effect)
    if raw_effect.get("op") == NARFI_CH23_OP:
        return item, bind_narfi_chapter_23_grant_cast(host, item, raw_effect)
    return None


def bind_nicanzil_explore_land(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> dict[str, Any]:
    del host, raw_effect
    if item.kind != "triggered_ability" or item.context.get("currently_resolving") is not True:
        raise ValueError("Nicanzil land trigger requires a resolving triggered ability")
    if item.context.get("event") != "creature.explores":
        raise ValueError("Nicanzil land trigger requires a creature.explores occurrence")
    return {
        "op": NICANZIL_LAND_OP,
        "p2_b2_09_version": 1,
        "player": item.controller,
    }


def bind_nicanzil_explore_nonland(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> dict[str, Any]:
    if item.kind != "triggered_ability" or item.context.get("currently_resolving") is not True:
        raise ValueError("Nicanzil nonland trigger requires a resolving triggered ability")
    if item.context.get("event") != "creature.explores":
        raise ValueError("Nicanzil nonland trigger requires a creature.explores occurrence")
    source_oid, source_logical = _source_identity(host, item)
    return {
        "op": NICANZIL_NONLAND_OP,
        "p2_b2_09_version": 1,
        "player": item.controller,
        "_source_object_id": source_oid,
        "_source_logical_object_id": source_logical,
        "counter": str(raw_effect.get("counter") or "+1/+1"),
        "amount": int(raw_effect.get("amount", 1)),
    }


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class HakbalDrawFallbackIntent:
    actor: str
    count: int
    reason: str

    def __post_init__(self) -> None:
        if any(type(v) is not str or not v for v in (self.actor, self.reason)):
            raise SemanticNodeError("Hakbal draw fallback requires nonempty actor and reason")
        if type(self.count) is not int or self.count < 1:
            raise SemanticNodeError("Hakbal draw fallback count must be a positive integer")


@dataclass(frozen=True, slots=True)
class NarfiMillAllIntent:
    actor: str
    stack_ref: str
    count: int
    reason: str

    def __post_init__(self) -> None:
        if any(type(v) is not str or not v for v in (self.actor, self.stack_ref, self.reason)):
            raise SemanticNodeError("King Narfi mill intent requires nonempty identities")
        if type(self.count) is not int or self.count < 1:
            raise SemanticNodeError("King Narfi mill count must be a positive integer")


@dataclass(frozen=True, slots=True)
class NarfiExileLinkedIntent:
    actor: str
    stack_ref: str
    source_object_id: str
    source_logical_object_id: str
    chosen_entries: tuple[tuple[str, str], ...]
    reason: str

    def __post_init__(self) -> None:
        if any(
            type(v) is not str or not v
            for v in (self.actor, self.stack_ref, self.source_logical_object_id, self.reason)
        ):
            raise SemanticNodeError("King Narfi exile intent requires nonempty identities")


@dataclass(frozen=True, slots=True)
class NarfiGrantCastIntent:
    actor: str
    stack_ref: str
    source_object_id: str
    source_logical_object_id: str
    reason: str

    def __post_init__(self) -> None:
        if any(
            type(v) is not str or not v
            for v in (self.actor, self.stack_ref, self.source_logical_object_id, self.reason)
        ):
            raise SemanticNodeError("King Narfi grant-cast intent requires nonempty identities")


@dataclass(frozen=True, slots=True)
class NicanzilNonlandCounterIntent:
    actor: str
    stack_ref: str
    source_object_id: str
    source_logical_object_id: str
    counter: str
    amount: int
    reason: str

    def __post_init__(self) -> None:
        if any(type(v) is not str or not v for v in (self.actor, self.stack_ref, self.counter, self.reason)):
            raise SemanticNodeError("Nicanzil counter intent requires nonempty identities")
        if type(self.amount) is not int or self.amount < 1:
            raise SemanticNodeError("Nicanzil counter amount must be a positive integer")


# ---------------------------------------------------------------------------
# Semantic handlers (non-choice ops)
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class NarfiMillAllHandler:
    operation: str = NARFI_CH1_MILL_OP
    handler_id: str = NARFI_CH1_MILL_HANDLER_ID
    schema_version: int = 1
    family: str = "library.mill"
    rule_references: tuple[str, ...] = ("701.13", "714.2", "714.3")
    capability_dependencies: tuple[str, ...] = NARFI_CH1_DEPS

    def lower(self, effect: Mapping[str, Any], context: ReadOnlyHandlerContext) -> IntentPlan:
        if context.source is None or not context.source.stack_ref:
            raise SemanticNodeError("King Narfi chapter I mill requires a resolving stack trigger")
        actor = context.query.require_active_seat(context.actor)
        count = effect.get("count", 4)
        if type(count) is not int or count < 1:
            raise SemanticNodeError("King Narfi mill count must be a positive integer")
        intent = NarfiMillAllIntent(
            actor=actor,
            stack_ref=context.source.stack_ref,
            count=count,
            reason=context.default_reason,
        )
        return IntentPlan(self.operation, self.handler_id, (intent,))


@dataclass(frozen=True, slots=True)
class NarfiGrantCastHandler:
    operation: str = NARFI_CH23_OP
    handler_id: str = NARFI_CH23_HANDLER_ID
    schema_version: int = 1
    family: str = "permission.exile_cast"
    rule_references: tuple[str, ...] = ("400.7", "607.2a", "714.3")
    capability_dependencies: tuple[str, ...] = NARFI_CH23_DEPS

    def lower(self, effect: Mapping[str, Any], context: ReadOnlyHandlerContext) -> IntentPlan:
        if context.source is None or not context.source.stack_ref:
            raise SemanticNodeError("King Narfi chapter II/III requires a resolving stack trigger")
        actor = context.query.require_active_seat(context.actor)
        source_oid = str(effect.get("_source_object_id") or "")
        source_logical = str(effect.get("_source_logical_object_id") or "")
        if not source_logical:
            raise SemanticNodeError("King Narfi chapter II/III requires source logical identity")
        intent = NarfiGrantCastIntent(
            actor=actor,
            stack_ref=context.source.stack_ref,
            source_object_id=source_oid,
            source_logical_object_id=source_logical,
            reason=context.default_reason,
        )
        return IntentPlan(self.operation, self.handler_id, (intent,))


@dataclass(frozen=True, slots=True)
class NicanzilExploreNonlandCounterHandler:
    operation: str = NICANZIL_NONLAND_OP
    handler_id: str = NICANZIL_NONLAND_HANDLER_ID
    schema_version: int = 1
    family: str = "counter.placement"
    rule_references: tuple[str, ...] = ("122.1a", "603.2", "701.44")
    capability_dependencies: tuple[str, ...] = NICANZIL_NONLAND_DEPS

    def lower(self, effect: Mapping[str, Any], context: ReadOnlyHandlerContext) -> IntentPlan:
        if context.source is None or not context.source.stack_ref:
            raise SemanticNodeError("Nicanzil nonland trigger requires a resolving stack trigger")
        actor = context.query.require_active_seat(context.actor)
        source_oid = str(effect.get("_source_object_id") or "")
        source_logical = str(effect.get("_source_logical_object_id") or "")
        counter = str(effect.get("counter") or "+1/+1")
        amount = effect.get("amount", 1)
        if type(amount) is not int or amount < 1:
            raise SemanticNodeError("Nicanzil counter amount must be a positive integer")
        intent = NicanzilNonlandCounterIntent(
            actor=actor,
            stack_ref=context.source.stack_ref,
            source_object_id=source_oid,
            source_logical_object_id=source_logical,
            counter=counter,
            amount=amount,
            reason=context.default_reason,
        )
        return IntentPlan(self.operation, self.handler_id, (intent,))


# ---------------------------------------------------------------------------
# Intent executors (routed via creation_execution.execute_creation_intent)
# ---------------------------------------------------------------------------


def execute_hakbal_draw_fallback_intent(sink: Any, intent: HakbalDrawFallbackIntent) -> int:
    if intent.actor not in sink.state.players or not sink.state.players[intent.actor].in_game:
        return 0
    sink.apply_effect(
        {
            "op": "draw",
            "player": intent.actor,
            "count": intent.count,
            "private": True,
            "reason": intent.reason,
        },
        actor=intent.actor,
    )
    return intent.count


def execute_narfi_mill_all_intent(sink: Any, intent: NarfiMillAllIntent) -> dict[str, int]:
    from ..milling import MillRequest, mill_cards

    milled: dict[str, int] = {}
    for seat in sink.apnap_order():
        player = sink.state.players.get(seat)
        if player is None or not player.in_game:
            continue
        result = mill_cards(
            sink,
            MillRequest(
                actor=intent.actor,
                player=seat,
                count=intent.count,
                reason=intent.reason,
            ),
        )
        milled[seat] = len(result.cards)
    return milled


def execute_narfi_exile_linked_intent(sink: Any, intent: NarfiExileLinkedIntent) -> tuple[str, ...]:
    """Simultaneously exile chosen graveyard cards linked to this exact Saga incarnation."""
    from ..zone_transitions import ZoneTransitionOwner
    from ..zone_trigger_events import ZoneTransitionKind

    if not intent.chosen_entries:
        return ()

    to_exile: list[Any] = []
    for ref, expected_logical in intent.chosen_entries:
        card = sink._resolve_object(intent.actor, ref, zones={"graveyard"})
        if card is None or card.zone != "graveyard" or card.logical_object_id != expected_logical:
            continue
        data = sink._effective_card_data(card)
        types, _subtypes, _supertypes = sink._type_parts(str(data.get("type_line") or ""))
        norm_types = {str(t).casefold() for t in types if t}
        if "creature" not in norm_types and "planeswalker" not in norm_types:
            continue
        to_exile.append(card)

    if not to_exile:
        return ()

    owner = ZoneTransitionOwner(sink)
    owner.move_cards_simultaneously(
        [(card.object_id, "exile") for card in to_exile],
        reason=intent.reason,
        transition_kinds={card.object_id: ZoneTransitionKind.ORDINARY for card in to_exile},
        exiling_controllers={card.object_id: intent.actor for card in to_exile},
    )

    exiled_refs: list[str] = []
    for card in to_exile:
        current = sink.state.cards.get(card.object_id)
        if current is not None and current.zone == "exile" and current.is_card_object and not current.face_down:
            current.annotations[NARFI_EXILE_SOURCE_KEY] = {
                "schema_version": 1,
                "source_object_id": intent.source_object_id,
                "source_logical_object_id": intent.source_logical_object_id,
                "exiled_logical_object_id": current.logical_object_id,
            }
            exiled_refs.append(current.ref)
    return tuple(exiled_refs)


def execute_narfi_grant_cast_intent(sink: Any, intent: NarfiGrantCastIntent) -> tuple[str, ...]:
    """Grant until-end-of-turn any-color cast permission to cards exiled by this exact Saga."""
    from ..combat_damage_library_exile import COMBAT_DAMAGE_COLOR_CAST_INCARNATION_FIELD
    from ..impulse_access_model import ImpulseAccessDuration

    if intent.actor not in sink.state.players or not sink.state.players[intent.actor].in_game:
        return ()

    granted: list[str] = []
    changed_object_ids: list[str] = []
    for card in sink.state.cards.values():
        if not is_card_exiled_by_narfi(card, intent.source_logical_object_id):
            continue
        card.annotations["temporary_play_permission"] = {
            "player": intent.actor,
            "zone": "exile",
            "turn_sequence": sink.state.turn_sequence,
            "without_mana_cost": False,
            "allow_land": False,
            "allow_spell": True,
            "duration": ImpulseAccessDuration.END_OF_TURN.value,
            COMBAT_DAMAGE_COLOR_CAST_INCARNATION_FIELD: card.logical_object_id,
            "source": f"p2_b2_09:narfi:{intent.source_logical_object_id}",
        }
        granted.append(card.ref)
        changed_object_ids.append(card.object_id)

    if granted:
        sink._log(
            intent.actor,
            "permission.play",
            f"{intent.actor} may cast {len(granted)} card(s) exiled with {NARFI_NAME} this turn.",
            {
                "player": intent.actor,
                "objects": list(granted),
                "zone": "exile",
                "turn_sequence": sink.state.turn_sequence,
                "allow_land": False,
                "allow_spell": True,
                "without_mana_cost": False,
                "spend_as_any_color": True,
                "reason": intent.reason,
            },
            importance=2,
            changed_objects=changed_object_ids,
            changed_players=[intent.actor],
        )
    return tuple(sorted(granted))


def execute_nicanzil_nonland_counter_intent(sink: Any, intent: NicanzilNonlandCounterIntent) -> int:
    from .intents import PlaceCountersIntent

    source = sink.state.cards.get(intent.source_object_id)
    if (
        source is None
        or source.zone != "battlefield"
        or source.phased_out
        or (intent.source_logical_object_id and source.logical_object_id != intent.source_logical_object_id)
    ):
        return 0
    sink.place_counters_intent(
        PlaceCountersIntent(
            actor=intent.actor,
            object_refs=(source.ref,),
            counter_name=intent.counter,
            amount=intent.amount,
            reason=intent.reason,
            source_ref=source.ref,
        )
    )
    return intent.amount


P2_B2_09_HANDLERS = (
    NarfiMillAllHandler(),
    NarfiGrantCastHandler(),
    NicanzilExploreNonlandCounterHandler(),
)

P2_B2_09_INTENT_TYPES = (
    HakbalDrawFallbackIntent,
    NarfiMillAllIntent,
    NarfiExileLinkedIntent,
    NarfiGrantCastIntent,
    NicanzilNonlandCounterIntent,
)


def execute_p2_b2_09_intent(sink: Any, intent: Any) -> tuple[str, Any]:
    if isinstance(intent, HakbalDrawFallbackIntent):
        return intent.actor, execute_hakbal_draw_fallback_intent(sink, intent)
    if isinstance(intent, NarfiMillAllIntent):
        return intent.actor, execute_narfi_mill_all_intent(sink, intent)
    if isinstance(intent, NarfiExileLinkedIntent):
        return intent.actor, execute_narfi_exile_linked_intent(sink, intent)
    if isinstance(intent, NarfiGrantCastIntent):
        return intent.actor, execute_narfi_grant_cast_intent(sink, intent)
    if isinstance(intent, NicanzilNonlandCounterIntent):
        return intent.actor, execute_nicanzil_nonland_counter_intent(sink, intent)
    raise TypeError(f"Unsupported p2_b2_09 intent {type(intent).__name__}")


# === p2_b6_53_runtime ===
# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

SPARK_NAME = "Spark of Creativity"
SPARK_TEMPLATE_ID = "p2-b6-53-spark-of-creativity-v1"
SPARK_OP = "p2_b6_53_spark_of_creativity"
SPARK_DECISION_OP = "p2_b6_53_spark_of_creativity_choice"
SPARK_HANDLER_ID = "choice.p2_b6_53.spark_of_creativity.v1"
SPARK_DECISION_HANDLER_ID = "choice.p2_b6_53.spark_of_creativity_choice.v1"
SPARK_CAPABILITY = "spell.spark_of_creativity.exile_top_damage_or_play"
SPARK_EXILE_EVENT = "p2.b6_53.spark_of_creativity.exiled"
SPARK_RESOLVE_EVENT = "p2.b6_53.spark_of_creativity.resolved"
SPARK_EXILE_STATS_KEY = "p2_b6_53_spark_of_creativity_exiles"
SPARK_RESOLVE_STATS_KEY = "p2_b6_53_spark_of_creativity_records"
SPARK_PLAY_PERMISSIONS_KEY = "p2_b6_53_spark_play_until_eot"
SPARK_MODE_DEAL_DAMAGE = "deal_damage"
SPARK_MODE_PLAY_UNTIL_EOT = "play_until_eot"

TRAGIC_NAME = "Tragic Lesson"
TRAGIC_TEMPLATE_ID = "p2-b6-53-tragic-lesson-v1"
TRAGIC_DRAW_OP = "p2_b6_53_tragic_lesson_draw"
TRAGIC_CHOOSE_OP = "p2_b6_53_tragic_lesson_choose"
TRAGIC_RETURN_LAND_OP = "p2_b6_53_tragic_lesson_return_land"
TRAGIC_DISCARD_OP = "p2_b6_53_tragic_lesson_discard"
TRAGIC_DRAW_HANDLER_ID = "choice.p2_b6_53.tragic_lesson_draw.v1"
TRAGIC_CHOOSE_HANDLER_ID = "choice.p2_b6_53.tragic_lesson_choose.v1"
TRAGIC_RETURN_LAND_HANDLER_ID = "choice.p2_b6_53.tragic_lesson_return_land.v1"
TRAGIC_DISCARD_HANDLER_ID = "choice.p2_b6_53.tragic_lesson_discard.v1"
TRAGIC_CAPABILITY = "spell.tragic_lesson.draw_two_bounce_land_or_discard"
TRAGIC_DRAW_EVENT = "p2.b6_53.tragic_lesson.drew"
TRAGIC_RETURN_LAND_EVENT = "p2.b6_53.tragic_lesson.returned_land"
TRAGIC_DISCARD_EVENT = "p2.b6_53.tragic_lesson.discarded"
TRAGIC_STATS_KEY = "p2_b6_53_tragic_lesson_records"
TRAGIC_ACTION_RETURN_LAND = "return_land"
TRAGIC_ACTION_DISCARD = "discard"

P2_B6_53_OPS: frozenset[str] = frozenset(
    {
        SPARK_OP,
        SPARK_DECISION_OP,
        TRAGIC_DRAW_OP,
        TRAGIC_CHOOSE_OP,
        TRAGIC_RETURN_LAND_OP,
        TRAGIC_DISCARD_OP,
    }
)


# ---------------------------------------------------------------------------
# Generic helpers
# ---------------------------------------------------------------------------















def _is_battlefield_land(host_or_query: Any, card: Any) -> bool:
    return (
        card is not None
        and getattr(card, "zone", None) == "battlefield"
        and "land" in _card_types(host_or_query, card)
    )


def _card_mana_value(host_or_query: Any, card: Any) -> int:
    raw = getattr(card, "mana_value", None)
    if raw is None:
        ann = getattr(card, "annotations", None)
        if isinstance(ann, Mapping):
            raw = ann.get("mana_value")
    if raw is None:
        rec = _card_record_for(host_or_query, card)
        if rec is not None:
            raw = getattr(rec, "mana_value", None)
    if isinstance(raw, (int, float)) and not isinstance(raw, bool):
        return max(0, int(raw))
    if isinstance(raw, str):
        try:
            return max(0, int(float(raw.strip())))
        except ValueError:
            return 0
    return 0






def _move_card_zone(
    sink: Any,
    card: Any,
    destination: str,
    *,
    controller: str,
    exiling_controller: str | None = None,
) -> None:
    oid = str(getattr(card, "object_id", ""))
    owner = str(getattr(card, "owner", None) or controller)
    if callable(getattr(sink, "move_card", None)) and callable(
        getattr(sink, "active_seats", None)
    ):
        from ..zone_transitions import ZoneTransitionOwner

        kwargs: dict[str, Any] = {"controller": controller}
        if destination == "exile" and exiling_controller is not None:
            kwargs["exiling_controller"] = exiling_controller
        ZoneTransitionOwner(sink).move_card(oid, destination, **kwargs)
        return
    state = _resolve_state(sink)
    old_zone = str(getattr(card, "zone", "") or "")
    old_controller = str(getattr(card, "controller", "") or owner)
    players = getattr(state, "players", None) or {}
    for pseat in dict.fromkeys((old_controller, owner, controller)):
        ps = players.get(pseat)
        if ps is not None and old_zone in ps.zones:
            while oid in ps.zones[old_zone]:
                ps.zones[old_zone].remove(oid)
    card.zone = destination
    card.controller = controller
    if destination != "battlefield":
        card.tapped = False
    dest_ps = players.get(controller)
    if dest_ps is not None:
        dest_zone = dest_ps.zones.setdefault(destination, [])
        if oid not in dest_zone:
            dest_zone.append(oid)


def _draw_cards(sink: Any, seat: str, count: int) -> list[str]:
    if count <= 0:
        return []
    state = _resolve_state(sink)
    pstate = (getattr(state, "players", None) or {}).get(seat)
    if pstate is None:
        return []
    if callable(getattr(sink, "draw_cards", None)):
        try:
            before = list(pstate.zones.get("hand", []))
            sink.draw_cards(seat, count)
            after = list(pstate.zones.get("hand", []))
            return [str(oid) for oid in after if oid not in before]
        except Exception:
            pass
    drawn: list[str] = []
    library = pstate.zones.get("library")
    if not isinstance(library, list):
        return drawn
    hand = pstate.zones.setdefault("hand", [])
    cards = getattr(state, "cards", None) or {}
    for _ in range(count):
        if not library:
            break
        oid = library.pop(0)
        hand.append(oid)
        card = cards.get(oid)
        if card is not None:
            card.zone = "hand"
            card.controller = seat
        drawn.append(str(oid))
    return drawn


# ---------------------------------------------------------------------------
# Public legality & lookup helpers
# ---------------------------------------------------------------------------

def legal_battlefield_creatures(host_or_query: Any) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs = [
        str(card.ref)
        for card in cards.values()
        if getattr(card, "ref", None) and _is_battlefield_creature(host_or_query, card)
    ]
    return tuple(sorted(set(refs)))


def legal_controlled_lands(host_or_query: Any, controller: str) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs = [
        str(card.ref)
        for card in cards.values()
        if getattr(card, "ref", None)
        and _is_battlefield_land(host_or_query, card)
        and str(getattr(card, "controller", "") or "") == controller
    ]
    return tuple(sorted(set(refs)))


def legal_hand_cards(host_or_query: Any, controller: str) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    pstate = (getattr(state, "players", None) or {}).get(controller)
    if pstate is None:
        return ()
    hand = pstate.zones.get("hand") or []
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for oid in hand:
        card = cards.get(oid)
        if card is not None and getattr(card, "ref", None):
            refs.append(str(card.ref))
    return tuple(sorted(set(refs)))


def latest_spark_exile_record(
    host_or_query: Any,
    controller: str,
    source_ref: str,
    target_ref: str,
) -> Mapping[str, Any] | None:
    state = _resolve_state(host_or_query)
    pstate = (getattr(state, "players", None) or {}).get(controller)
    if pstate is None:
        return None
    stats = getattr(pstate, "stats", None) or {}
    entries = stats.get(SPARK_EXILE_STATS_KEY)
    if not isinstance(entries, list):
        return None
    for entry in reversed(entries):
        if (
            isinstance(entry, Mapping)
            and entry.get("source_ref") == source_ref
            and entry.get("target_ref") == target_ref
        ):
            return entry
    return None


def spark_play_permissions_for(host_or_query: Any, controller: str) -> tuple[Mapping[str, Any], ...]:
    """Return active end-of-turn play permissions granted by Spark of Creativity."""
    state = _resolve_state(host_or_query)
    pstate = (getattr(state, "players", None) or {}).get(controller)
    if pstate is None:
        return ()
    cur_turn = _current_turn_sequence(state)
    stats = getattr(pstate, "stats", None) or {}
    entries = stats.get(SPARK_PLAY_PERMISSIONS_KEY)
    if not isinstance(entries, list):
        return ()
    return tuple(
        entry
        for entry in entries
        if isinstance(entry, Mapping)
        and entry.get("expires") == "end_of_turn"
        and entry.get("turn_sequence") == cur_turn
    )


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class SparkOfCreativityExileIntent:
    controller: str
    source_ref: str
    target_ref: str
    capability: str = SPARK_CAPABILITY


@dataclass(frozen=True)
class SparkOfCreativityResolveIntent:
    controller: str
    source_ref: str
    target_ref: str
    exiled_ref: str
    mana_value: int
    mode: str
    turn_sequence: int
    capability: str = SPARK_CAPABILITY


@dataclass(frozen=True)
class TragicLessonDrawIntent:
    controller: str
    source_ref: str
    count: int = 2
    capability: str = TRAGIC_CAPABILITY


@dataclass(frozen=True)
class TragicLessonReturnLandIntent:
    controller: str
    source_ref: str
    land_ref: str
    capability: str = TRAGIC_CAPABILITY


@dataclass(frozen=True)
class TragicLessonDiscardIntent:
    controller: str
    source_ref: str
    card_ref: str
    capability: str = TRAGIC_CAPABILITY


P2_B6_53_INTENT_TYPES = (
    SparkOfCreativityExileIntent,
    SparkOfCreativityResolveIntent,
    TragicLessonDrawIntent,
    TragicLessonReturnLandIntent,
    TragicLessonDiscardIntent,
)


# ---------------------------------------------------------------------------
# Intent execution
# ---------------------------------------------------------------------------

def _execute_spark_exile(
    sink: Any,
    intent: SparkOfCreativityExileIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.controller
    turn_seq = _current_turn_sequence(state)
    target = _card_by_ref(sink, intent.target_ref)
    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "target_ref": intent.target_ref,
        "exiled_object_id": None,
        "exiled_ref": "",
        "exiled_name": "",
        "mana_value": 0,
        "fizzled": False,
        "library_empty": False,
        "turn_sequence": turn_seq,
    }
    if not _is_battlefield_creature(sink, target):
        details["fizzled"] = True
    else:
        pstate = (getattr(state, "players", None) or {}).get(actor)
        library = pstate.zones.get("library") if pstate is not None else None
        if not isinstance(library, list) or not library:
            details["library_empty"] = True
        else:
            top_oid = library[0]
            top_card = (getattr(state, "cards", None) or {}).get(top_oid)
            if top_card is None:
                details["library_empty"] = True
            else:
                owner = str(getattr(top_card, "owner", None) or actor)
                _move_card_zone(
                    sink,
                    top_card,
                    "exile",
                    controller=owner,
                    exiling_controller=actor,
                )
                details["exiled_object_id"] = str(getattr(top_card, "object_id", ""))
                details["exiled_ref"] = str(getattr(top_card, "ref", "") or "")
                details["exiled_name"] = str(getattr(top_card, "printed_name", "") or "")
                details["mana_value"] = _card_mana_value(sink, top_card)

    pstate = (getattr(state, "players", None) or {}).get(actor)
    if pstate is not None:
        _ensure_stats_list(pstate, SPARK_EXILE_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        actor,
        SPARK_EXILE_EVENT,
        f"{SPARK_NAME}: exiled={details['exiled_ref'] or 'none'} mv={details['mana_value']} fizzled={details['fizzled']}",
        details,
    )
    return actor, details


def _execute_spark_resolve(
    sink: Any,
    intent: SparkOfCreativityResolveIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.controller
    turn_seq = intent.turn_sequence
    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "target_ref": intent.target_ref,
        "exiled_ref": intent.exiled_ref,
        "mana_value": max(0, int(intent.mana_value)),
        "mode": intent.mode,
        "damage_dealt": 0,
        "play_permission_granted": False,
        "turn_sequence": turn_seq,
    }
    if intent.mode == SPARK_MODE_DEAL_DAMAGE:
        target = _card_by_ref(sink, intent.target_ref)
        damage = max(0, int(intent.mana_value))
        if _is_battlefield_creature(sink, target) and damage > 0:
            target.marked_damage = int(getattr(target, "marked_damage", 0) or 0) + damage
            details["damage_dealt"] = damage
    elif intent.mode == SPARK_MODE_PLAY_UNTIL_EOT:
        exiled_card = _card_by_ref(sink, intent.exiled_ref)
        exiled_oid = str(getattr(exiled_card, "object_id", "")) if exiled_card is not None else ""
        if exiled_card is not None and getattr(exiled_card, "zone", None) == "exile":
            permission = {
                "kind": SPARK_PLAY_PERMISSIONS_KEY,
                "source_ref": intent.source_ref,
                "controller": actor,
                "object_id": exiled_oid,
                "ref": intent.exiled_ref,
                "expires": "end_of_turn",
                "turn_sequence": turn_seq,
            }
            pstate = (getattr(state, "players", None) or {}).get(actor)
            if pstate is not None:
                _ensure_stats_list(pstate, SPARK_PLAY_PERMISSIONS_KEY).append(permission)
            ann = getattr(exiled_card, "annotations", None)
            if not isinstance(ann, dict):
                ann = dict(ann) if isinstance(ann, Mapping) else {}
                exiled_card.annotations = ann
            ann["playable_until_eot"] = True
            ann["playable_until_eot_turn_sequence"] = turn_seq
            playable_by = ann.get("playable_by")
            if not isinstance(playable_by, list):
                playable_by = []
                ann["playable_by"] = playable_by
            if actor not in playable_by:
                playable_by.append(actor)
            details["play_permission_granted"] = True

    pstate = (getattr(state, "players", None) or {}).get(actor)
    if pstate is not None:
        _ensure_stats_list(pstate, SPARK_RESOLVE_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        actor,
        SPARK_RESOLVE_EVENT,
        f"{SPARK_NAME}: mode={intent.mode} damage={details['damage_dealt']} play_eot={details['play_permission_granted']}",
        details,
    )
    return actor, details


def _execute_tragic_draw(
    sink: Any,
    intent: TragicLessonDrawIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.controller
    drawn_oids = _draw_cards(sink, actor, max(0, int(intent.count)))
    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "requested_count": max(0, int(intent.count)),
        "drawn_count": len(drawn_oids),
        "drawn_object_ids": drawn_oids,
    }
    pstate = (getattr(state, "players", None) or {}).get(actor)
    if pstate is not None:
        _ensure_stats_list(pstate, TRAGIC_STATS_KEY).append(
            {"step": "draw", **details}
        )
    _log_event(
        sink,
        actor,
        TRAGIC_DRAW_EVENT,
        f"{TRAGIC_NAME}: drew {len(drawn_oids)} card(s)",
        details,
    )
    return actor, details


def _execute_tragic_return_land(
    sink: Any,
    intent: TragicLessonReturnLandIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.controller
    land = _card_by_ref(sink, intent.land_ref)
    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "land_ref": intent.land_ref,
        "owner": None,
        "returned": False,
    }
    if (
        land is not None
        and _is_battlefield_land(sink, land)
        and str(getattr(land, "controller", "") or "") == actor
    ):
        owner = str(getattr(land, "owner", None) or actor)
        _move_card_zone(sink, land, "hand", controller=owner)
        details["owner"] = owner
        details["returned"] = True

    pstate = (getattr(state, "players", None) or {}).get(actor)
    if pstate is not None:
        _ensure_stats_list(pstate, TRAGIC_STATS_KEY).append(
            {"step": "return_land", **details}
        )
    _log_event(
        sink,
        actor,
        TRAGIC_RETURN_LAND_EVENT,
        f"{TRAGIC_NAME}: returned_land={details['returned']} ({intent.land_ref})",
        details,
    )
    return actor, details


def _execute_tragic_discard(
    sink: Any,
    intent: TragicLessonDiscardIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.controller
    card = _card_by_ref(sink, intent.card_ref)
    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "card_ref": intent.card_ref,
        "owner": None,
        "discarded": False,
    }
    if (
        card is not None
        and getattr(card, "zone", None) == "hand"
        and str(getattr(card, "controller", "") or getattr(card, "owner", "") or "") == actor
    ):
        owner = str(getattr(card, "owner", None) or actor)
        _move_card_zone(sink, card, "graveyard", controller=owner)
        details["owner"] = owner
        details["discarded"] = True

    pstate = (getattr(state, "players", None) or {}).get(actor)
    if pstate is not None:
        _ensure_stats_list(pstate, TRAGIC_STATS_KEY).append(
            {"step": "discard", **details}
        )
    _log_event(
        sink,
        actor,
        TRAGIC_DISCARD_EVENT,
        f"{TRAGIC_NAME}: discarded={details['discarded']} ({intent.card_ref})",
        details,
    )
    return actor, details


def execute_p2_b6_53_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, SparkOfCreativityExileIntent):
        return _execute_spark_exile(sink, intent)
    if isinstance(intent, SparkOfCreativityResolveIntent):
        return _execute_spark_resolve(sink, intent)
    if isinstance(intent, TragicLessonDrawIntent):
        return _execute_tragic_draw(sink, intent)
    if isinstance(intent, TragicLessonReturnLandIntent):
        return _execute_tragic_return_land(sink, intent)
    if isinstance(intent, TragicLessonDiscardIntent):
        return _execute_tragic_discard(sink, intent)
    raise TypeError(f"Unsupported p2_b6_53 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b6_53_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B6_53_OPS:
        return None
    controller, source_ref, bound = _bind_source_fields(item, raw_effect, op)
    return bound


__all__ = [
    "HAKBAL_ATTACK_CAPABILITY",
    "HAKBAL_ATTACK_DEPS",
    "HAKBAL_ATTACK_HANDLER_ID",
    "HAKBAL_ATTACK_OP",
    "HAKBAL_ATTACK_TEMPLATE_ID",
    "HAKBAL_COMBAT_EXPLORE_CAPABILITY",
    "HAKBAL_COMBAT_EXPLORE_DEPS",
    "HAKBAL_COMBAT_EXPLORE_HANDLER_ID",
    "HAKBAL_COMBAT_EXPLORE_OP",
    "HAKBAL_COMBAT_EXPLORE_TEMPLATE_ID",
    "HAKBAL_NAME",
    "HAKBAL_ORACLE_ID",
    "HakbalDrawFallbackIntent",
    "NARFI_CH1_CAPABILITY",
    "NARFI_CH1_DEPS",
    "NARFI_CH1_EXILE_HANDLER_ID",
    "NARFI_CH1_EXILE_OP",
    "NARFI_CH1_MILL_HANDLER_ID",
    "NARFI_CH1_MILL_OP",
    "NARFI_CH1_TEMPLATE_ID",
    "NARFI_CH23_CAPABILITY",
    "NARFI_CH23_DEPS",
    "NARFI_CH23_HANDLER_ID",
    "NARFI_CH23_OP",
    "NARFI_CH23_TEMPLATE_ID",
    "NARFI_EXILE_SOURCE_KEY",
    "NARFI_NAME",
    "NARFI_ORACLE_ID",
    "NICANZIL_LAND_CAPABILITY",
    "NICANZIL_LAND_DEPS",
    "NICANZIL_LAND_HANDLER_ID",
    "NICANZIL_LAND_OP",
    "NICANZIL_LAND_TEMPLATE_ID",
    "NICANZIL_NAME",
    "NICANZIL_NONLAND_CAPABILITY",
    "NICANZIL_NONLAND_DEPS",
    "NICANZIL_NONLAND_HANDLER_ID",
    "NICANZIL_NONLAND_OP",
    "NICANZIL_NONLAND_TEMPLATE_ID",
    "NICANZIL_ORACLE_ID",
    "NarfiExileLinkedIntent",
    "NarfiGrantCastHandler",
    "NarfiGrantCastIntent",
    "NarfiMillAllHandler",
    "NarfiMillAllIntent",
    "NicanzilExploreNonlandCounterHandler",
    "NicanzilNonlandCounterIntent",
    "P2_B2_09_CAPABILITIES",
    "P2_B2_09_HANDLERS",
    "P2_B2_09_INTENT_TYPES",
    "P2_B2_09_ORACLE_IDS",
    "bind_hakbal_attack_land_or_draw",
    "bind_hakbal_combat_explore",
    "bind_narfi_chapter_1_exile",
    "bind_narfi_chapter_1_mill",
    "bind_narfi_chapter_23_grant_cast",
    "bind_nicanzil_explore_land",
    "bind_nicanzil_explore_nonland",
    "execute_hakbal_draw_fallback_intent",
    "execute_narfi_exile_linked_intent",
    "execute_narfi_grant_cast_intent",
    "execute_narfi_mill_all_intent",
    "execute_nicanzil_nonland_counter_intent",
    "execute_p2_b2_09_intent",
    "is_card_exiled_by_narfi",
    "narfi_chapter_template",
]
