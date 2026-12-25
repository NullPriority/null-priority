"""Stage B runtime handlers, intents, and stack binders for P2 Batch 5
``p2-sb-207`` (``p2-b5-27``).

Cards covered:
1. Doomsday (``721eb5a2-d7cf-4db0-8013-ef3f596c52a5``)
   - ``Search your library and graveyard for five cards and exile the rest. Put
     the chosen cards on top of your library in any order. You lose half your
     life, rounded up.``

2. Doorman (``01ea2130-e212-4532-b68b-2f940d53ef6e``)
   - ``{T}: Until end of turn, target creature can't be blocked by creatures with
     power 2 or less and/or Walls.``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError
from ..target_predicates import battlefield_creature_refs_from_zone
from .card_type_queries import card_type_parts_resolved as shared_card_type_parts_resolved

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

DOOMSDAY_ORACLE_ID = "721eb5a2-d7cf-4db0-8013-ef3f596c52a5"
DOOMSDAY_NAME = "Doomsday"
DOOMSDAY_CHOOSE_COUNT = 5
DOOMSDAY_TEMPLATE_ID = "p2-b5-27-doomsday-v1"
DOOMSDAY_OP = "p2_b5_27_doomsday"
DOOMSDAY_HANDLER_ID = "choice.p2_b5_27.doomsday.v1"
DOOMSDAY_CAPABILITY = "spell.doomsday.search_library_graveyard_five_exile_rest_lose_half_life"
DOOMSDAY_EVENT = "p2.b5_27.doomsday.resolved"

DOORMAN_ORACLE_ID = "01ea2130-e212-4532-b68b-2f940d53ef6e"
DOORMAN_NAME = "Doorman"
DOORMAN_MAX_BLOCKER_POWER = 2
DOORMAN_FORBIDDEN_SUBTYPES: tuple[str, ...] = ("wall",)
DOORMAN_TEMPLATE_ID = "p2-b5-27-doorman-v1"
DOORMAN_OP = "p2_b5_27_doorman"
DOORMAN_HANDLER_ID = "choice.p2_b5_27.doorman.v1"
DOORMAN_CAPABILITY = "activated.doorman.tap_grant_unblockable_by_power_2_or_less_and_walls"
DOORMAN_ANNOTATION = "p2_b5_27_doorman_restriction"
DOORMAN_STATS_KEY = "p2_b5_27_doorman_riders"
DOORMAN_EVENT = "p2.b5_27.doorman.resolved"

P2_B5_27_ORACLE_IDS: dict[str, str] = {
    DOOMSDAY_NAME: DOOMSDAY_ORACLE_ID,
    DOORMAN_NAME: DOORMAN_ORACLE_ID,
}

P2_B5_27_OPS: frozenset[str] = frozenset(
    {
        DOOMSDAY_OP,
        DOORMAN_OP,
    }
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

from .semantic_runtime_helpers_01 import shared_resolve_state_87928090 as _resolve_state


from .semantic_runtime_helpers_02 import shared_current_turn_sequence_d6fcaa9f as _current_turn_sequence




from .semantic_runtime_helpers_03 import shared_card_by_object_id_or_ref_457fd0d8 as _card_by_object_id_or_ref


from .semantic_runtime_helpers_01 import shared_effective_card_data_0d486ff2 as _effective_card_data


def _card_type_parts(host_or_query: Any, card: Any) -> tuple[set[str], set[str], set[str]]:
    return shared_card_type_parts_resolved(host_or_query, card, steps=("type_line_fn",), type_parts_fn=type_parts, type_line_fn=lambda h, c: str(_effective_card_data(h, c).get("type_line") or getattr(c, "type_line", "") or ""), require_card=True, container="set", normalize="none")


def _card_is_creature(host_or_query: Any, card: Any) -> bool:
    if card is None:
        return False
    return "creature" in _card_type_parts(host_or_query, card)[0]


from .semantic_runtime_helpers_01 import shared_effective_card_data_0d486ff2 as _shared_effective_card_data_0d486ff2


def _numeric_power(host_or_query: Any, card: Any) -> int:
    stat_fn = getattr(host_or_query, "_numeric_stat", None)
    if callable(stat_fn):
        return int(stat_fn(card.object_id, "power"))
    data = _shared_effective_card_data_0d486ff2(host_or_query, card)
    raw = data.get("power")
    base = 0
    if isinstance(raw, (int, float)) and not isinstance(raw, bool):
        base = int(raw)
    elif isinstance(raw, str):
        stripped = raw.strip()
        if stripped.lstrip("-").isdigit():
            base = int(stripped)
    counters = getattr(card, "counters", None) or {}
    plus = int(counters.get("+1/+1", 0) or 0)
    minus = int(counters.get("-1/-1", 0) or 0)
    return base + plus - minus
from .semantic_runtime_helpers_02 import shared_resolve_item_controller_source_and_turn


from .semantic_runtime_helpers_01 import shared_ensure_stats_list_ab9b1f3a as _ensure_stats_list


from .semantic_runtime_helpers_01 import shared_ensure_annotations_list_290c0436 as _ensure_annotations_list


from .semantic_runtime_helpers_01 import shared_log_event_94dfe0c7 as _log_event


def _move_to_exile(sink: Any, owner_seat: str, card: Any, actor: str) -> None:
    """Move ``card`` to ``owner_seat``'s exile zone using ZoneTransitionOwner
    when available on a full engine host, or updating zone lists directly."""
    oid = str(card.object_id)
    state = _resolve_state(sink)
    if hasattr(sink, "move_card") and hasattr(sink, "zone_transition_owner"):
        from ..zone_transitions import ZoneTransitionOwner

        if isinstance(sink.zone_transition_owner, ZoneTransitionOwner):
            sink.zone_transition_owner.move_card(
                oid,
                "exile",
                exiling_controller=actor,
            )
            return
    player = getattr(state, "players", {}).get(owner_seat)
    if player is not None:
        exile_zone = player.zones.setdefault("exile", [])
        if oid not in exile_zone:
            exile_zone.append(oid)
    card.zone = "exile"


# ---------------------------------------------------------------------------
# Public query helpers
# ---------------------------------------------------------------------------

def legal_doomsday_pool(host_or_query: Any, seat: str) -> tuple[str, ...]:
    """Return ordered refs of all cards in ``seat``'s library and graveyard."""
    state = _resolve_state(host_or_query)
    player = getattr(state, "players", {}).get(seat)
    if player is None:
        return ()
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    seen: set[str] = set()
    for zone_name in ("library", "graveyard"):
        for oid in player.zones.get(zone_name, ()):
            card = cards.get(oid)
            if card is None:
                continue
            ref = str(getattr(card, "ref", oid))
            if ref not in seen:
                seen.add(ref)
                refs.append(ref)
    return tuple(refs)


def legal_creatures_on_battlefield(host_or_query: Any) -> tuple[str, ...]:
    """Return sorted refs of all creatures currently on any battlefield."""
    return battlefield_creature_refs_from_zone(
        host_or_query, is_creature_fn=_card_is_creature,
    )


def half_life_rounded_up(life: int) -> int:
    """CR 107.1a / 119.4: half of ``life`` rounded up (0 if ``life <= 0``)."""
    if life <= 0:
        return 0
    return (life + 1) // 2


def can_block_with_doorman_restrictions(
    host_or_query: Any,
    attacker_ref_or_id: str,
    blocker_ref_or_id: str,
) -> bool:
    """Return ``False`` if an active Doorman restriction forbids
    ``blocker_ref_or_id`` from blocking ``attacker_ref_or_id``."""
    state = _resolve_state(host_or_query)
    attacker = _card_by_object_id_or_ref(host_or_query, attacker_ref_or_id)
    blocker = _card_by_object_id_or_ref(host_or_query, blocker_ref_or_id)
    if attacker is None or blocker is None:
        return True
    current_turn = _current_turn_sequence(host_or_query)
    attacker_oid = str(attacker.object_id)
    attacker_ref = str(attacker.ref)

    annotations = getattr(state, "annotations", None) or ()
    active_restrictions = [
        ann
        for ann in annotations
        if isinstance(ann, Mapping)
        and ann.get("kind") == DOORMAN_ANNOTATION
        and ann.get("expires") == "end_of_turn"
        and int(ann.get("turn_sequence", current_turn)) == current_turn
        and (
            str(ann.get("target_object_id", "")) == attacker_oid
            or str(ann.get("target_ref", "")) == attacker_ref
        )
    ]
    if not active_restrictions:
        return True

    blocker_power = _numeric_power(host_or_query, blocker)
    _types, blocker_subtypes, _supertypes = _card_type_parts(host_or_query, blocker)
    for rider in active_restrictions:
        max_power = int(rider.get("cant_be_blocked_by_max_power", DOORMAN_MAX_BLOCKER_POWER))
        if blocker_power <= max_power:
            return False
        forbidden = {
            str(s).lower()
            for s in (rider.get("cant_be_blocked_by_subtypes") or DOORMAN_FORBIDDEN_SUBTYPES)
        }
        if blocker_subtypes & forbidden:
            return False
    return True


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class DoomsdayIntent:
    source_ref: str
    controller: str
    chosen_refs: tuple[str, ...]
    turn_sequence: int = 0


@dataclass(frozen=True, slots=True)
class DoormanIntent:
    source_ref: str
    controller: str
    target_ref: str
    max_blocker_power: int = DOORMAN_MAX_BLOCKER_POWER
    forbidden_blocker_subtypes: tuple[str, ...] = DOORMAN_FORBIDDEN_SUBTYPES
    turn_sequence: int = 0


P2_B5_27_INTENT_TYPES = (
    DoomsdayIntent,
    DoormanIntent,
)


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b5_27_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = str(raw_effect.get("op") or "")
    if op not in P2_B5_27_OPS:
        return None
    controller, _source_oid, _source_card, source_ref, turn_seq = shared_resolve_item_controller_source_and_turn(
        host, item, raw_effect, resolve_state_fn=_resolve_state, turn_seq_fn=_current_turn_sequence
    )

    bound: dict[str, Any] = {
        **dict(raw_effect),
        "op": op,
        "source_ref": source_ref,
        "controller": controller,
        "turn_sequence": turn_seq,
    }
    if op == DOOMSDAY_OP:
        bound["choose_count"] = int(raw_effect.get("choose_count", DOOMSDAY_CHOOSE_COUNT))
        bound["legal_pool_refs"] = list(legal_doomsday_pool(host, controller))
    elif op == DOORMAN_OP:
        bound["max_blocker_power"] = int(raw_effect.get("max_blocker_power", DOORMAN_MAX_BLOCKER_POWER))
        bound["forbidden_blocker_subtypes"] = list(
            raw_effect.get("forbidden_blocker_subtypes") or DOORMAN_FORBIDDEN_SUBTYPES
        )
        bound["legal_creature_refs"] = list(legal_creatures_on_battlefield(host))
    return bound


# ---------------------------------------------------------------------------
# Intent execution
# ---------------------------------------------------------------------------

def _is_legal_battlefield_creature(sink: Any, card: Any) -> bool:
    if card is None:
        return False
    if getattr(card, "zone", None) != "battlefield":
        return False
    return _card_is_creature(sink, card)


def _execute_doomsday(sink: Any, intent: DoomsdayIntent) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.controller
    player = getattr(state, "players", {}).get(actor)
    if player is None:
        raise SemanticNodeError(f"{DOOMSDAY_NAME}: unknown controller {actor!r}")

    cards = getattr(state, "cards", None) or {}
    library_ids = list(player.zones.get("library", ()))
    graveyard_ids = list(player.zones.get("graveyard", ()))
    pool_ids = library_ids + graveyard_ids
    pool_id_set = set(pool_ids)

    expected_count = min(DOOMSDAY_CHOOSE_COUNT, len(pool_ids))
    chosen_cards: list[Any] = []
    chosen_ids: list[str] = []
    seen_ids: set[str] = set()
    for ref in intent.chosen_refs:
        card = _card_by_object_id_or_ref(sink, ref)
        if card is None:
            raise SemanticNodeError(f"{DOOMSDAY_NAME}: unknown chosen card {ref!r}")
        oid = str(card.object_id)
        if oid not in pool_id_set:
            raise SemanticNodeError(f"{DOOMSDAY_NAME}: card {ref!r} is not in library or graveyard")
        if oid in seen_ids:
            raise SemanticNodeError(f"{DOOMSDAY_NAME}: duplicate chosen card {ref!r}")
        seen_ids.add(oid)
        chosen_ids.append(oid)
        chosen_cards.append(card)

    if len(chosen_ids) != expected_count:
        raise SemanticNodeError(
            f"{DOOMSDAY_NAME}: expected {expected_count} chosen cards, got {len(chosen_ids)}"
        )

    # Clear library and graveyard before placing chosen cards and exiling the rest.
    player.zones["library"] = []
    player.zones["graveyard"] = []

    exiled_refs: list[str] = []
    for oid in pool_ids:
        if oid in seen_ids:
            continue
        card = cards.get(oid)
        if card is not None:
            _move_to_exile(sink, actor, card, actor)
            exiled_refs.append(str(getattr(card, "ref", oid)))

    # Put chosen cards on top of library in the exact order chosen (index 0 = top).
    player.zones["library"] = list(chosen_ids)
    chosen_refs_out: list[str] = []
    for card in chosen_cards:
        card.zone = "library"
        card.controller = actor
        chosen_refs_out.append(str(getattr(card, "ref", card.object_id)))

    # Lose half your life, rounded up.
    life_before = int(player.life)
    life_lost = half_life_rounded_up(life_before)
    player.life = life_before - life_lost

    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "chosen_refs": chosen_refs_out,
        "exiled_refs": exiled_refs,
        "library_count_after": len(player.zones["library"]),
        "graveyard_count_after": len(player.zones["graveyard"]),
        "life_before": life_before,
        "life_lost": life_lost,
        "life_after": int(player.life),
        "turn_sequence": intent.turn_sequence,
    }
    _log_event(
        sink,
        actor,
        DOOMSDAY_EVENT,
        f"{DOOMSDAY_NAME}: stacked {len(chosen_refs_out)} cards on library, "
        f"exiled {len(exiled_refs)}, lost {life_lost} life ({life_before} -> {player.life})",
        details,
    )
    return actor, details


def _execute_doorman(sink: Any, intent: DoormanIntent) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.controller
    target = _card_by_object_id_or_ref(sink, intent.target_ref)
    if not _is_legal_battlefield_creature(sink, target):
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "target_ref": intent.target_ref,
            "fizzled": True,
            "turn_sequence": intent.turn_sequence,
        }
        _log_event(
            sink,
            actor,
            DOORMAN_EVENT,
            f"{DOORMAN_NAME}: fizzled (target {intent.target_ref!r} is not a legal creature)",
            details,
        )
        return actor, details

    rider = {
        "kind": DOORMAN_ANNOTATION,
        "source_ref": intent.source_ref,
        "controller": actor,
        "target_object_id": str(getattr(target, "object_id", "") or ""),
        "target_ref": str(target.ref),
        "cant_be_blocked_by_max_power": int(intent.max_blocker_power),
        "cant_be_blocked_by_subtypes": list(intent.forbidden_blocker_subtypes),
        "expires": "end_of_turn",
        "turn_sequence": intent.turn_sequence,
    }
    pstate = getattr(state, "players", {}).get(actor)
    if pstate is not None:
        _ensure_stats_list(pstate, DOORMAN_STATS_KEY).append(rider)
    _ensure_annotations_list(state).append(dict(rider))

    details = {
        **rider,
        "fizzled": False,
    }
    _log_event(
        sink,
        actor,
        DOORMAN_EVENT,
        f"{DOORMAN_NAME}: {target.ref} can't be blocked by creatures with power "
        f"{intent.max_blocker_power} or less and/or Walls until end of turn",
        details,
    )
    return actor, details


def execute_p2_b5_27_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, DoomsdayIntent):
        return _execute_doomsday(sink, intent)
    if isinstance(intent, DoormanIntent):
        return _execute_doorman(sink, intent)
    raise TypeError(f"Unsupported p2_b5_27 intent: {type(intent).__name__}")
