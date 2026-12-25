"""Consolidated P2 Stage B runtime module: reanimate_graveyard_02_runtime.

Bundles: p2_b3_35_runtime, p2_b4_21_runtime
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import card_type_parts as _card_type_parts, type_parts
from ..rules.p2_host_helpers import lookup_card_by_ref


def _find_card(host: Any, ref: str | None) -> Any | None:
    return lookup_card_by_ref(host, ref, unwrap_state=True, direct_lookup=True)
from .context import (
    SemanticNodeError,
    shared_bind_actor_source,
    shared_player_stats,
    shared_require_version_flag,
    shared_resolve_state_player,
)
from .semantic_runtime_helpers_01 import shared_resolve_state_87928090 as _resolve_state
from .semantic_runtime_helpers_02 import shared_card_by_ref_ed11a9b8 as _card_by_ref
def _card_type_line(host_or_query: Any, card: Any) -> str:
    eff = getattr(host_or_query, "_effective_card_data", None)
    if callable(eff):
        data = eff(card)
        if isinstance(data, Mapping):
            tl = data.get("type_line")
            if isinstance(tl, str) and tl.strip():
                return tl
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        tl = ann.get("type_line")
        if isinstance(tl, str) and tl.strip():
            return tl
    tl = getattr(card, "type_line", None)
    if isinstance(tl, str) and tl.strip():
        return tl
    return ""
from .semantic_runtime_helpers_01 import shared_log_event_4de3b2dd as _log_event
from .semantic_runtime_helpers_01 import shared_ensure_annotations_list_9b07a60a as _ensure_annotations_list
from .semantic_runtime_helpers_02 import shared_current_turn_sequence_fc903167 as _current_turn_sequence


# === p2_b3_35_runtime ===
# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

PERMANENT_TYPES: frozenset[str] = frozenset({
    "artifact",
    "battle",
    "creature",
    "enchantment",
    "land",
    "planeswalker",
})

NEYAM_SHAI_MURAD_ORACLE_ID = "9466cfc1-a8fe-44a0-abd2-5d2dfe7110e0"
NEYAM_SHAI_MURAD_NAME = "Neyam Shai Murad"
NEYAM_SHAI_MURAD_TEMPLATE_ID = "p2-b3-35-neyam-shai-murad-combat-damage-v1"
NEYAM_SHAI_MURAD_CAPABILITY = "trigger.combat_damage.neyam_shai_murad_trade"
NEYAM_SHAI_MURAD_HANDLER_ID = "p2-b3-35-neyam-shai-murad-choice-v1"
NEYAM_SHAI_MURAD_OP = "p2_b3_35_neyam_shai_murad_combat_damage"
NEYAM_SHAI_MURAD_MAY_CHOICES: tuple[str, ...] = ("yes", "no")

OUT_OF_THE_TOMBS_ORACLE_ID = "473a7998-669d-4181-83fe-f178a2e781f0"
OUT_OF_THE_TOMBS_NAME = "Out of the Tombs"
OUT_OF_THE_TOMBS_UPKEEP_TEMPLATE_ID = "p2-b3-35-out-of-the-tombs-upkeep-v1"
OUT_OF_THE_TOMBS_DRAW_TEMPLATE_ID = "p2-b3-35-out-of-the-tombs-draw-replacement-v1"
OUT_OF_THE_TOMBS_UPKEEP_CAPABILITY = "trigger.upkeep.out_of_the_tombs_eon_mill"
OUT_OF_THE_TOMBS_DRAW_CAPABILITY = "replacement.draw.out_of_the_tombs_reanimate_or_lose"
OUT_OF_THE_TOMBS_DRAW_HANDLER_ID = "p2-b3-35-out-of-the-tombs-draw-choice-v1"
OUT_OF_THE_TOMBS_UPKEEP_OP = "p2_b3_35_out_of_the_tombs_upkeep"
OUT_OF_THE_TOMBS_DRAW_OP = "p2_b3_35_out_of_the_tombs_draw_replacement"
OUT_OF_THE_TOMBS_COUNTER_KIND = "eon"
OUT_OF_THE_TOMBS_COUNTERS_ADDED = 2

P2_B3_35_OPS: frozenset[str] = frozenset({
    NEYAM_SHAI_MURAD_OP,
    OUT_OF_THE_TOMBS_UPKEEP_OP,
    OUT_OF_THE_TOMBS_DRAW_OP,
})

# ---------------------------------------------------------------------------
# Characteristic & lookup helpers
# ---------------------------------------------------------------------------




def _is_card_object(card: Any) -> bool:
    return getattr(card, "object_kind", "card") == "card" and not getattr(card, "is_token", False)


def is_permanent_card(host: Any, card: Any) -> bool:
    """Return True if ``card`` is a non-token card with a permanent card type."""
    if not _is_card_object(card):
        return False
    types, _, _ = _card_type_parts(host, card)
    return bool(types & PERMANENT_TYPES)


def is_creature_card(host: Any, card: Any) -> bool:
    """Return True if ``card`` is a non-token creature card."""
    if not _is_card_object(card):
        return False
    types, _, _ = _card_type_parts(host, card)
    return "creature" in types


def is_permanent_row(row: Any) -> bool:
    """Return True if a read-only ``query.objects`` row represents a permanent card."""
    if getattr(row, "is_token", False):
        return False
    if getattr(row, "object_kind", "card") != "card":
        return False
    tl = str(getattr(row, "type_line", "") or "")
    types: set[str] = set()
    if tl:
        parsed_types, _, _ = type_parts(tl)
        types |= {str(t).casefold() for t in parsed_types if t}
    raw_types = getattr(row, "types", None)
    if raw_types:
        types |= {str(t).casefold() for t in raw_types if t}
    return bool(types & PERMANENT_TYPES)


def is_creature_row(row: Any) -> bool:
    """Return True if a read-only ``query.objects`` row represents a creature card."""
    if getattr(row, "is_token", False):
        return False
    if getattr(row, "object_kind", "card") != "card":
        return False
    tl = str(getattr(row, "type_line", "") or "")
    types: set[str] = set()
    if tl:
        parsed_types, _, _ = type_parts(tl)
        types |= {str(t).casefold() for t in parsed_types if t}
    raw_types = getattr(row, "types", None)
    if raw_types:
        types |= {str(t).casefold() for t in raw_types if t}
    return "creature" in types




def _graveyard_cards(host: Any, owner: str) -> list[Any]:
    """Return cards in ``owner``'s graveyard in zone order (falling back to dict order)."""
    player = host.state.players.get(owner)
    if player is not None:
        zone_list = player.zones.get("graveyard")
        if zone_list is not None:
            result: list[Any] = []
            for oid in zone_list:
                card = host.state.cards.get(oid)
                if card is not None and card.zone == "graveyard" and card.owner == owner:
                    result.append(card)
            return result
    return [
        card
        for card in host.state.cards.values()
        if card.zone == "graveyard" and card.owner == owner
    ]


def permanent_cards_in_graveyard(host: Any, owner: str) -> list[Any]:
    return [card for card in _graveyard_cards(host, owner) if is_permanent_card(host, card)]


def creature_cards_in_graveyard(host: Any, owner: str) -> list[Any]:
    return [card for card in _graveyard_cards(host, owner) if is_creature_card(host, card)]


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class NeyamShaiMuradTradeIntent:
    """Resolve Neyam Shai Murad's combat-damage trigger.

    When ``may_return`` is False, nothing happens.
    When ``may_return`` is True:
    1. Revalidate ``target_card_ref`` is a permanent card in ``damaged_player``'s
       graveyard (matching ``expected_target_logical_id`` when provided). If
       illegal, the ability does nothing (CR 608.2b / ruling 1) and no card is
       returned from ``actor``'s graveyard.
    2. Return that card from ``damaged_player``'s graveyard to ``damaged_player``'s hand.
    3. If ``chosen_card_ref`` is provided (or a permanent card exists in
       ``actor``'s graveyard), put that permanent card from ``actor``'s graveyard
       onto the battlefield under ``actor``'s control.
    """

    actor: str
    damaged_player: str
    target_card_ref: str | None = None
    expected_target_logical_id: str | None = None
    may_return: bool = True
    chosen_card_ref: str | None = None
    expected_chosen_logical_id: str | None = None
    reason: str = NEYAM_SHAI_MURAD_NAME


@dataclass(frozen=True, slots=True)
class OutOfTheTombsUpkeepIntent:
    """Resolve Out of the Tombs's upkeep triggered ability."""

    actor: str
    source_object_id: str | None = None
    last_known_eon_counters: int = 0
    counters_to_add: int = OUT_OF_THE_TOMBS_COUNTERS_ADDED
    reason: str = OUT_OF_THE_TOMBS_NAME


@dataclass(frozen=True, slots=True)
class OutOfTheTombsDrawReplacementIntent:
    """Resolve Out of the Tombs's draw replacement effect for one card draw."""

    actor: str
    chosen_creature_ref: str | None = None
    expected_creature_logical_id: str | None = None
    source_object_id: str | None = None
    reason: str = OUT_OF_THE_TOMBS_NAME


P2_B3_35_INTENT_TYPES = (
    NeyamShaiMuradTradeIntent,
    OutOfTheTombsUpkeepIntent,
    OutOfTheTombsDrawReplacementIntent,
)


# ---------------------------------------------------------------------------
# Helpers for Out of the Tombs
# ---------------------------------------------------------------------------


def mill_cards_from_library(
    sink: Any,
    player_id: str,
    count: int,
    *,
    reason: str = OUT_OF_THE_TOMBS_NAME,
) -> list[str]:
    """Mill up to ``count`` cards from the top of ``player_id``'s library."""
    if count <= 0:
        return []
    player = sink.state.players.get(player_id)
    if player is None:
        return []
    library = player.zones.get("library")
    if not library:
        return []
    to_mill = min(count, len(library))
    milled_refs: list[str] = []
    for _ in range(to_mill):
        if not library:
            break
        top_oid = library[-1]
        card = sink.state.cards.get(top_oid)
        if card is None:
            break
        sink.move_card(card.object_id, "graveyard", reason=reason)
        milled_refs.append(card.ref)
    return milled_refs


def resolve_out_of_the_tombs_upkeep(
    sink: Any,
    actor: str,
    source_card: Any | None,
    *,
    last_known_eon_counters: int = 0,
    counters_to_add: int = OUT_OF_THE_TOMBS_COUNTERS_ADDED,
    reason: str = OUT_OF_THE_TOMBS_NAME,
) -> dict[str, Any]:
    """Put two eon counters on Out of the Tombs (if still on battlefield), then mill equal to total."""
    counters_added = 0
    if (
        source_card is not None
        and source_card.zone == "battlefield"
        and not getattr(source_card, "phased_out", False)
    ):
        existing = int(source_card.counters.get(OUT_OF_THE_TOMBS_COUNTER_KIND, 0))
        if counters_to_add > 0:
            source_card.counters[OUT_OF_THE_TOMBS_COUNTER_KIND] = existing + counters_to_add
            counters_added = counters_to_add
        mill_count = int(source_card.counters.get(OUT_OF_THE_TOMBS_COUNTER_KIND, 0))
        log_fn = getattr(sink, "_log", None)
        if callable(log_fn) and counters_added > 0:
            log_fn(
                actor,
                "counter.add",
                f"{OUT_OF_THE_TOMBS_NAME} gained {counters_added} {OUT_OF_THE_TOMBS_COUNTER_KIND} counter(s) (total {mill_count}).",
                {
                    "object": source_card.ref,
                    "counter": OUT_OF_THE_TOMBS_COUNTER_KIND,
                    "amount": counters_added,
                    "total": mill_count,
                    "reason": reason,
                },
                importance=1,
                changed_objects=[source_card.object_id],
            )
    else:
        # CR 608.2h: source left battlefield; cannot add counters, mill last-known count.
        mill_count = max(0, int(last_known_eon_counters))

    milled_refs = mill_cards_from_library(sink, actor, mill_count, reason=reason)
    return {
        "counters_added": counters_added,
        "eon_counters_total": mill_count,
        "mill_requested": mill_count,
        "milled_count": len(milled_refs),
        "milled_refs": tuple(milled_refs),
    }


def resolve_out_of_the_tombs_draw_replacement(
    sink: Any,
    actor: str,
    *,
    chosen_creature_ref: str | None = None,
    expected_creature_logical_id: str | None = None,
    reason: str = OUT_OF_THE_TOMBS_NAME,
) -> dict[str, Any]:
    """Apply Out of the Tombs's replacement effect to a single card draw.

    - If ``actor``'s library is non-empty, the replacement does not apply.
    - If ``actor``'s library is empty and there is at least one creature card in
      ``actor``'s graveyard, return that creature card (``chosen_creature_ref`` if
      valid, otherwise the first available) to the battlefield under ``actor``'s
      control.
    - If ``actor``'s library is empty and there are no creature cards in
      ``actor``'s graveyard, ``actor`` loses the game.
    """
    player = sink.state.players.get(actor)
    if player is None or not player.in_game:
        return {"replaced": False, "returned_ref": None, "player_lost": False, "skipped": "player_not_in_game"}

    library = player.zones.get("library")
    if library is not None and len(library) > 0:
        return {"replaced": False, "returned_ref": None, "player_lost": False, "skipped": "library_not_empty"}

    candidates = creature_cards_in_graveyard(sink, actor)
    if not candidates:
        player.in_game = False
        log_fn = getattr(sink, "_log", None)
        if callable(log_fn):
            log_fn(
                actor,
                "player.lost",
                f"{actor} loses the game to {OUT_OF_THE_TOMBS_NAME} (empty library and no creature cards in graveyard).",
                {
                    "player": actor,
                    "reason": reason,
                },
                importance=2,
                changed_players=[actor],
            )
        return {"replaced": True, "returned_ref": None, "player_lost": True}

    chosen = None
    if chosen_creature_ref:
        candidate = _find_card(sink, chosen_creature_ref)
        if (
            candidate is not None
            and candidate.zone == "graveyard"
            and candidate.owner == actor
            and is_creature_card(sink, candidate)
            and (
                not expected_creature_logical_id
                or candidate.logical_object_id == expected_creature_logical_id
            )
        ):
            chosen = candidate
    if chosen is None:
        chosen = candidates[0]

    sink.move_card(chosen.object_id, "battlefield", controller=actor, reason=reason)
    log_fn = getattr(sink, "_log", None)
    if callable(log_fn):
        log_fn(
            actor,
            "replacement.draw.out_of_the_tombs",
            f"{OUT_OF_THE_TOMBS_NAME} replaced draw: returned {chosen.ref} from graveyard to battlefield.",
            {
                "player": actor,
                "returned": chosen.ref,
                "reason": reason,
            },
            importance=1,
            changed_objects=[chosen.object_id],
        )
    return {"replaced": True, "returned_ref": chosen.ref, "player_lost": False}


def resolve_out_of_the_tombs_multi_draw(
    sink: Any,
    actor: str,
    count: int,
    *,
    chosen_creature_refs: tuple[str, ...] = (),
    reason: str = OUT_OF_THE_TOMBS_NAME,
) -> dict[str, Any]:
    """Process ``count`` independent draws with Out of the Tombs's replacement effect.

    Gatherer ruling: each card in a multi-card draw is drawn independently, so
    Out of the Tombs applies to each draw attempted while the library is empty.
    """
    results: list[dict[str, Any]] = []
    choice_idx = 0
    for _ in range(max(0, int(count))):
        player = sink.state.players.get(actor)
        if player is None or not player.in_game:
            break
        library = player.zones.get("library")
        if library is not None and len(library) > 0:
            # Draw one card normally.
            top_oid = library[-1]
            card = sink.state.cards.get(top_oid)
            if card is not None:
                sink.move_card(card.object_id, "hand", reason="draw")
                results.append({"replaced": False, "drawn_ref": card.ref, "player_lost": False})
            continue
        chosen_ref = chosen_creature_refs[choice_idx] if choice_idx < len(chosen_creature_refs) else None
        choice_idx += 1
        outcome = resolve_out_of_the_tombs_draw_replacement(
            sink,
            actor,
            chosen_creature_ref=chosen_ref,
            reason=reason,
        )
        results.append(outcome)
        if outcome.get("player_lost"):
            break
    return {
        "draws_attempted": count,
        "outcomes": tuple(results),
        "returned_refs": tuple(r["returned_ref"] for r in results if r.get("returned_ref")),
        "player_lost": any(r.get("player_lost") for r in results),
    }


# ---------------------------------------------------------------------------
# Execution
# ---------------------------------------------------------------------------


def execute_neyam_shai_murad_trade_intent(
    sink: Any,
    intent: NeyamShaiMuradTradeIntent,
) -> dict[str, Any]:
    """Execute Neyam Shai Murad's combat-damage trigger resolution."""
    if not intent.may_return:
        log_fn = getattr(sink, "_log", None)
        if callable(log_fn):
            log_fn(
                intent.actor,
                "trigger.neyam_shai_murad.declined",
                f"{NEYAM_SHAI_MURAD_NAME}: {intent.actor} declined to return a card.",
                {
                    "actor": intent.actor,
                    "damaged_player": intent.damaged_player,
                    "reason": intent.reason,
                },
                importance=1,
            )
        return {
            "declined": True,
            "returned_to_opponent_hand": None,
            "put_onto_battlefield": None,
        }

    # Revalidate target permanent card in damaged player's graveyard (CR 608.2b / ruling 1).
    target_card = _find_card(sink, intent.target_card_ref)
    if (
        target_card is None
        or target_card.zone != "graveyard"
        or target_card.owner != intent.damaged_player
        or not is_permanent_card(sink, target_card)
        or (
            intent.expected_target_logical_id
            and target_card.logical_object_id != intent.expected_target_logical_id
        )
    ):
        return {
            "declined": False,
            "skipped": "target_illegal",
            "returned_to_opponent_hand": None,
            "put_onto_battlefield": None,
        }

    sink.move_card(target_card.object_id, "hand", reason=intent.reason)
    returned_ref = target_card.ref
    changed = [target_card.object_id]

    put_ref: str | None = None
    if intent.chosen_card_ref:
        chosen_card = _find_card(sink, intent.chosen_card_ref)
        if (
            chosen_card is not None
            and chosen_card.zone == "graveyard"
            and chosen_card.owner == intent.actor
            and is_permanent_card(sink, chosen_card)
            and (
                not intent.expected_chosen_logical_id
                or chosen_card.logical_object_id == intent.expected_chosen_logical_id
            )
        ):
            sink.move_card(
                chosen_card.object_id,
                "battlefield",
                controller=intent.actor,
                reason=intent.reason,
            )
            put_ref = chosen_card.ref
            changed.append(chosen_card.object_id)

    log_fn = getattr(sink, "_log", None)
    if callable(log_fn):
        log_fn(
            intent.actor,
            "trigger.neyam_shai_murad.resolved",
            (
                f"{NEYAM_SHAI_MURAD_NAME}: returned {returned_ref} to {intent.damaged_player}'s hand"
                + (f" and put {put_ref} onto the battlefield under {intent.actor}'s control." if put_ref else ".")
            ),
            {
                "actor": intent.actor,
                "damaged_player": intent.damaged_player,
                "returned_to_opponent_hand": returned_ref,
                "put_onto_battlefield": put_ref,
                "reason": intent.reason,
            },
            importance=1,
            changed_objects=changed,
        )

    return {
        "declined": False,
        "returned_to_opponent_hand": returned_ref,
        "put_onto_battlefield": put_ref,
    }


def execute_out_of_the_tombs_upkeep_intent(
    sink: Any,
    intent: OutOfTheTombsUpkeepIntent,
) -> dict[str, Any]:
    source_card = _find_card(sink, intent.source_object_id)
    return resolve_out_of_the_tombs_upkeep(
        sink,
        intent.actor,
        source_card,
        last_known_eon_counters=intent.last_known_eon_counters,
        counters_to_add=intent.counters_to_add,
        reason=intent.reason,
    )


def execute_out_of_the_tombs_draw_replacement_intent(
    sink: Any,
    intent: OutOfTheTombsDrawReplacementIntent,
) -> dict[str, Any]:
    return resolve_out_of_the_tombs_draw_replacement(
        sink,
        intent.actor,
        chosen_creature_ref=intent.chosen_creature_ref,
        expected_creature_logical_id=intent.expected_creature_logical_id,
        reason=intent.reason,
    )


def execute_p2_b3_35_intent(sink: Any, intent: Any) -> dict[str, Any]:
    if isinstance(intent, NeyamShaiMuradTradeIntent):
        return execute_neyam_shai_murad_trade_intent(sink, intent)
    if isinstance(intent, OutOfTheTombsUpkeepIntent):
        return execute_out_of_the_tombs_upkeep_intent(sink, intent)
    if isinstance(intent, OutOfTheTombsDrawReplacementIntent):
        return execute_out_of_the_tombs_draw_replacement_intent(sink, intent)
    raise TypeError(f"Unsupported p2-b3-35 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------


def _extract_first_target_ref(item: Any) -> str | None:
    targets = tuple(getattr(item, "targets", ()) or ())
    if not targets:
        return None
    raw = targets[0]
    if isinstance(raw, Mapping):
        ref = str(raw.get("ref") or raw.get("id") or raw.get("object") or "").strip()
    else:
        ref = str(raw).strip()
    return ref or None


def bind_p2_b3_35_effect(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> Any | None:
    """Bind ``p2_b3_35_*`` raw effects from a resolving StackItem to intents."""
    op = raw_effect.get("op")
    if op == NEYAM_SHAI_MURAD_OP:
        actor = str(raw_effect.get("actor") or item.controller)
        damaged_player = str(raw_effect.get("damaged_player") or raw_effect.get("target_player") or "")
        if not damaged_player:
            raise ValueError(f"{NEYAM_SHAI_MURAD_NAME} requires damaged_player")
        target_ref = raw_effect.get("target_card_ref") or _extract_first_target_ref(item)
        expected_target_lid = raw_effect.get("expected_target_logical_id")
        if target_ref and not expected_target_lid:
            tcard = _find_card(host, str(target_ref))
            if tcard is not None:
                expected_target_lid = str(getattr(tcard, "logical_object_id", "") or "") or None
        chosen_ref = raw_effect.get("chosen_card_ref")
        expected_chosen_lid = raw_effect.get("expected_chosen_logical_id")
        if chosen_ref and not expected_chosen_lid:
            ccard = _find_card(host, str(chosen_ref))
            if ccard is not None:
                expected_chosen_lid = str(getattr(ccard, "logical_object_id", "") or "") or None
        may_return = bool(raw_effect.get("may_return", True))
        return NeyamShaiMuradTradeIntent(
            actor=actor,
            damaged_player=damaged_player,
            target_card_ref=str(target_ref) if target_ref else None,
            expected_target_logical_id=str(expected_target_lid) if expected_target_lid else None,
            may_return=may_return,
            chosen_card_ref=str(chosen_ref) if chosen_ref else None,
            expected_chosen_logical_id=str(expected_chosen_lid) if expected_chosen_lid else None,
            reason=NEYAM_SHAI_MURAD_NAME,
        )
    if op == OUT_OF_THE_TOMBS_UPKEEP_OP:
        src_oid = (
            raw_effect.get("source_object_id")
            or getattr(item, "source_object_id", None)
            or getattr(item, "card_object_id", None)
            or getattr(item, "source_ref", None)
            or None
        )
        last_known = int(raw_effect.get("last_known_eon_counters", 0))
        return OutOfTheTombsUpkeepIntent(
            actor=str(raw_effect.get("actor") or item.controller),
            source_object_id=str(src_oid) if src_oid else None,
            last_known_eon_counters=last_known,
            counters_to_add=int(raw_effect.get("counters_to_add", OUT_OF_THE_TOMBS_COUNTERS_ADDED)),
            reason=OUT_OF_THE_TOMBS_NAME,
        )
    if op == OUT_OF_THE_TOMBS_DRAW_OP:
        src_oid = (
            raw_effect.get("source_object_id")
            or getattr(item, "source_object_id", None)
            or getattr(item, "card_object_id", None)
            or None
        )
        chosen_ref = raw_effect.get("chosen_creature_ref")
        expected_lid = raw_effect.get("expected_creature_logical_id")
        if chosen_ref and not expected_lid:
            ccard = _find_card(host, str(chosen_ref))
            if ccard is not None:
                expected_lid = str(getattr(ccard, "logical_object_id", "") or "") or None
        return OutOfTheTombsDrawReplacementIntent(
            actor=str(raw_effect.get("actor") or item.controller),
            chosen_creature_ref=str(chosen_ref) if chosen_ref else None,
            expected_creature_logical_id=str(expected_lid) if expected_lid else None,
            source_object_id=str(src_oid) if src_oid else None,
            reason=OUT_OF_THE_TOMBS_NAME,
        )
    return None


P2_B3_35_HANDLERS: tuple[Any, ...] = ()


# === p2_b4_21_runtime ===
# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

PYROMANCERS_GOGGLES_ORACLE_ID = "f76bcbfe-483f-4e63-8425-76feca1abf3e"
PYROMANCERS_GOGGLES_NAME = "Pyromancer's Goggles"
PYROMANCERS_GOGGLES_CAPABILITY = (
    "activated.pyromancers_goggles.add_r_delayed_copy_red_instant_or_sorcery"
)
PYROMANCERS_GOGGLES_TEMPLATE_ID = "p2-b4-21-pyromancers-goggles-v1"
PYROMANCERS_GOGGLES_MANA_OP = "p2_b4_21_pyromancers_goggles_mana"
PYROMANCERS_GOGGLES_COPY_OP = "p2_b4_21_pyromancers_goggles_copy"
PYROMANCERS_GOGGLES_MANA_HANDLER_ID = "choice.p2_b4_21.pyromancers_goggles_mana.v1"
PYROMANCERS_GOGGLES_COPY_HANDLER_ID = "choice.p2_b4_21.pyromancers_goggles_copy.v1"
PYROMANCERS_GOGGLES_MANA_ADDED_EVENT = "p2.b4_21.pyromancers_goggles.mana_added"
PYROMANCERS_GOGGLES_MANA_SPENT_EVENT = "p2.b4_21.pyromancers_goggles.mana_spent"
PYROMANCERS_GOGGLES_COPY_EVENT = "p2.b4_21.pyromancers_goggles.copy_resolved"
PYROMANCERS_GOGGLES_STATS_KEY = "p2_b4_21_pyromancers_goggles_mana"

RECONSTRUCT_HISTORY_ORACLE_ID = "97fad58a-8ee4-4f01-a47a-5ddc9ed845af"
RECONSTRUCT_HISTORY_NAME = "Reconstruct History"
RECONSTRUCT_HISTORY_CAPABILITY = (
    "spell.reconstruct_history.return_typed_graveyard_cards_exile_self"
)
RECONSTRUCT_HISTORY_TEMPLATE_ID = "p2-b4-21-reconstruct-history-v1"
RECONSTRUCT_HISTORY_OP = "p2_b4_21_reconstruct_history"
RECONSTRUCT_HISTORY_HANDLER_ID = "choice.p2_b4_21.reconstruct_history.v1"
RECONSTRUCT_HISTORY_EVENT = "p2.b4_21.reconstruct_history.resolved"

RECONSTRUCT_HISTORY_SLOTS: tuple[str, ...] = (
    "artifact",
    "enchantment",
    "instant",
    "sorcery",
    "planeswalker",
)

P2_B4_21_ORACLE_IDS: dict[str, str] = {
    PYROMANCERS_GOGGLES_NAME: PYROMANCERS_GOGGLES_ORACLE_ID,
    RECONSTRUCT_HISTORY_NAME: RECONSTRUCT_HISTORY_ORACLE_ID,
}

P2_B4_21_OPS: frozenset[str] = frozenset(
    {
        PYROMANCERS_GOGGLES_MANA_OP,
        PYROMANCERS_GOGGLES_COPY_OP,
        RECONSTRUCT_HISTORY_OP,
    }
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------







def _card_types(host_or_query: Any, card: Any) -> frozenset[str]:
    tl = _card_type_line(host_or_query, card)
    if not tl:
        return frozenset()
    types, _, _ = type_parts(tl)
    return frozenset(t.lower() for t in types)








def _player_stats(state: Any, seat: str) -> dict[str, Any]:
    player_state = state.players.get(seat)
    if player_state is None:
        raise SemanticNodeError(f"Unknown player seat: {seat}")
    stats = getattr(player_state, "stats", None)
    if not isinstance(stats, dict):
        stats = dict(stats or {})
        player_state.stats = stats
    return stats




def _normalize_color_set(colors: Any) -> frozenset[str]:
    if not colors:
        return frozenset()
    if isinstance(colors, str):
        return frozenset({colors.strip().upper()})
    return frozenset(str(c).strip().upper() for c in colors if c is not None and str(c).strip())


def is_red_instant_or_sorcery(spell_colors: Any, spell_type_line: str) -> bool:
    """Return True iff the spell is red and is an instant or sorcery."""
    color_set = _normalize_color_set(spell_colors)
    if not (color_set & {"R", "RED"}):
        return False
    if not spell_type_line or not isinstance(spell_type_line, str):
        return False
    types, _subtypes, _supertypes = type_parts(spell_type_line)
    return bool(set(types) & {"instant", "sorcery"})


def pyromancers_goggles_mana_riders(
    state_or_host: Any,
    actor: str,
    *,
    only_unconsumed: bool = False,
) -> tuple[dict[str, Any], ...]:
    """Return recorded Pyromancer's Goggles mana riders for ``actor``."""
    state, player_state = shared_resolve_state_player(state_or_host, actor, _resolve_state)
    stats = shared_player_stats(player_state)
    if stats is None:
        return ()
    entries = stats.get(PYROMANCERS_GOGGLES_STATS_KEY, ())
    if not isinstance(entries, (list, tuple)):
        return ()
    out: list[dict[str, Any]] = []
    for entry in entries:
        if not isinstance(entry, Mapping):
            continue
        if only_unconsumed and entry.get("consumed") is True:
            continue
        out.append(dict(entry))
    return tuple(out)


def clear_pyromancers_goggles_mana(
    state_or_host: Any,
    actor: str | None = None,
) -> int:
    """Mark/remove unspent Pyromancer's Goggles mana riders (CR 500.4 step end)."""
    state = _resolve_state(state_or_host)
    seats = (actor,) if actor is not None else tuple(state.players.keys())
    cleared = 0
    for seat in seats:
        player_state = state.players.get(seat)
        if player_state is None:
            continue
        stats = getattr(player_state, "stats", None)
        if not isinstance(stats, dict):
            continue
        entries = stats.get(PYROMANCERS_GOGGLES_STATS_KEY)
        if not isinstance(entries, list):
            continue
        kept: list[dict[str, Any]] = []
        for entry in entries:
            if isinstance(entry, Mapping) and entry.get("consumed") is not True:
                cleared += 1
            else:
                kept.append(dict(entry))
        stats[PYROMANCERS_GOGGLES_STATS_KEY] = kept
    return cleared


def _next_stack_id(state: Any, prefix: str = "stack") -> str:
    existing = {str(getattr(item, "stack_id", "")) for item in getattr(state, "stack", ())}
    idx = len(existing) + 1
    while f"{prefix}:{idx}" in existing:
        idx += 1
    return f"{prefix}:{idx}"


def _stack_item_by_ref(state: Any, ref: str) -> Any | None:
    if not ref:
        return None
    return next(
        (item for item in getattr(state, "stack", ()) if getattr(item, "ref", None) == ref),
        None,
    )


def legal_reconstruct_history_candidates(
    host_or_query: Any,
    actor: str,
) -> dict[str, tuple[str, ...]]:
    """Return mapping from each of the 5 card type slots to sorted card refs in
    ``actor``'s graveyard that have that card type."""
    state = _resolve_state(host_or_query)
    player_state = state.players.get(actor)
    result: dict[str, list[str]] = {slot: [] for slot in RECONSTRUCT_HISTORY_SLOTS}
    if player_state is None:
        return {slot: () for slot in RECONSTRUCT_HISTORY_SLOTS}
    graveyard = tuple(player_state.zones.get("graveyard", ()))
    for oid in graveyard:
        card = state.cards.get(oid)
        if card is None:
            continue
        types = _card_types(host_or_query, card)
        for slot in RECONSTRUCT_HISTORY_SLOTS:
            if slot in types:
                result[slot].append(card.ref)
    return {slot: tuple(sorted(refs)) for slot, refs in result.items()}


def spend_pyromancers_goggles_mana(
    sink: Any,
    actor: str,
    *,
    spell_ref: str,
    spell_colors: Any,
    spell_type_line: str,
    original_targets: tuple[str, ...] = (),
) -> dict[str, Any]:
    """Consume one unspent Pyromancer's Goggles ``{R}`` mana rider for ``actor``
    when casting a spell. If the spell is a red instant or sorcery, queues a
    delayed copy trigger on ``sink.state.stack``."""
    state = sink.state
    player_state = state.players.get(actor)
    if player_state is None:
        raise SemanticNodeError(f"Unknown player seat: {actor}")

    stats = _player_stats(state, actor)
    entries = list(stats.get(PYROMANCERS_GOGGLES_STATS_KEY, ()))
    rider_index: int | None = None
    for idx, entry in enumerate(entries):
        if isinstance(entry, Mapping) and entry.get("consumed") is not True:
            rider_index = idx
            break

    if rider_index is None:
        return {
            "outcome": "no_goggles_mana_available",
            "trigger_copy": False,
            "spell_ref": spell_ref,
        }

    rider = dict(entries[rider_index])
    rider["consumed"] = True
    rider["spent_on_spell_ref"] = spell_ref
    entries[rider_index] = rider
    stats[PYROMANCERS_GOGGLES_STATS_KEY] = entries

    mana_pool = getattr(player_state, "mana_pool", None)
    if isinstance(mana_pool, dict) and mana_pool.get("R", 0) > 0:
        mana_pool["R"] = int(mana_pool["R"]) - 1

    should_copy = is_red_instant_or_sorcery(spell_colors, spell_type_line)
    trigger_ref: str | None = None
    if should_copy:
        from ..entity_models import StackItem

        stack = getattr(state, "stack", None)
        if isinstance(stack, list):
            trigger_seq = len(stack) + 1
            trigger_ref = f"p2_b4_21:goggles_copy_trigger:{rider.get('source_ref', '')}:{spell_ref}:{trigger_seq}"
            trigger_item = StackItem(
                ref=trigger_ref,
                stack_id=_next_stack_id(state, "p2_b4_21_goggles_trigger"),
                label=f"{PYROMANCERS_GOGGLES_NAME} delayed copy trigger",
                kind="triggered_ability",
                controller=actor,
                source_object_id=rider.get("source_object_id"),
                card_object_id=None,
                context={
                    "effects": [
                        {
                            "op": PYROMANCERS_GOGGLES_COPY_OP,
                            "p2_b4_21_version": 1,
                            "player": actor,
                            "_actor": actor,
                            "_source_ref": str(rider.get("source_ref") or ""),
                            "spell_ref": spell_ref,
                            "original_targets": list(original_targets),
                        }
                    ]
                },
            )
            stack.append(trigger_item)

    details = {
        "outcome": "copy_trigger_queued" if should_copy else "spent_no_copy",
        "trigger_copy": should_copy,
        "source_ref": rider.get("source_ref"),
        "spell_ref": spell_ref,
        "spell_type_line": spell_type_line,
        "spell_colors": sorted(_normalize_color_set(spell_colors)),
        "trigger_ref": trigger_ref,
    }
    _log_event(
        sink,
        actor,
        PYROMANCERS_GOGGLES_MANA_SPENT_EVENT,
        (
            f"{PYROMANCERS_GOGGLES_NAME}: mana spent on red instant/sorcery {spell_ref}; queued copy trigger"
            if should_copy
            else f"{PYROMANCERS_GOGGLES_NAME}: mana spent on {spell_ref} (no copy trigger)"
        ),
        details,
    )
    return details


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class PyromancersGogglesManaIntent:
    """Tap Pyromancer's Goggles, add {R}, and register a delayed copy trigger rider."""

    actor: str
    source_ref: str

    def __post_init__(self) -> None:
        if type(self.actor) is not str or not self.actor:
            raise SemanticNodeError("PyromancersGogglesManaIntent requires a valid actor")
        if type(self.source_ref) is not str or not self.source_ref:
            raise SemanticNodeError("PyromancersGogglesManaIntent requires a valid source_ref")


@dataclass(frozen=True, slots=True)
class PyromancersGogglesCopyIntent:
    """Copy a red instant or sorcery spell paid with Pyromancer's Goggles mana."""

    actor: str
    source_ref: str
    spell_ref: str
    new_targets: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if type(self.actor) is not str or not self.actor:
            raise SemanticNodeError("PyromancersGogglesCopyIntent requires a valid actor")
        if type(self.source_ref) is not str or not self.source_ref:
            raise SemanticNodeError("PyromancersGogglesCopyIntent requires a valid source_ref")
        if type(self.spell_ref) is not str or not self.spell_ref:
            raise SemanticNodeError("PyromancersGogglesCopyIntent requires a valid spell_ref")
        if not isinstance(self.new_targets, tuple) or not all(
            type(t) is str and t for t in self.new_targets
        ):
            raise SemanticNodeError(
                "PyromancersGogglesCopyIntent new_targets must be tuple[str, ...]"
            )


@dataclass(frozen=True, slots=True)
class ReconstructHistoryIntent:
    """Return up to one card of each of the five types from graveyard to hand,
    then exile Reconstruct History."""

    actor: str
    source_ref: str
    artifact_ref: str | None = None
    enchantment_ref: str | None = None
    instant_ref: str | None = None
    sorcery_ref: str | None = None
    planeswalker_ref: str | None = None

    def __post_init__(self) -> None:
        if type(self.actor) is not str or not self.actor:
            raise SemanticNodeError("ReconstructHistoryIntent requires a valid actor")
        if type(self.source_ref) is not str or not self.source_ref:
            raise SemanticNodeError("ReconstructHistoryIntent requires a valid source_ref")
        for slot in RECONSTRUCT_HISTORY_SLOTS:
            val = getattr(self, f"{slot}_ref")
            if val is not None and (type(val) is not str or not val):
                raise SemanticNodeError(
                    f"ReconstructHistoryIntent {slot}_ref must be a non-empty str or None"
                )

    def slot_targets(self) -> tuple[tuple[str, str], ...]:
        out: list[tuple[str, str]] = []
        for slot in RECONSTRUCT_HISTORY_SLOTS:
            val = getattr(self, f"{slot}_ref")
            if val is not None:
                out.append((slot, val))
        return tuple(out)


P2_B4_21_INTENT_TYPES: tuple[type, ...] = (
    PyromancersGogglesManaIntent,
    PyromancersGogglesCopyIntent,
    ReconstructHistoryIntent,
)


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------

def bind_p2_b4_21_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B4_21_OPS:
        return None
    shared_require_version_flag(raw_effect, "p2_b4_21_version", op)

    actor = str(item.controller)
    source_ref = ""
    card_oid = getattr(item, "card_object_id", None)
    if card_oid:
        source_card = host.state.cards.get(card_oid)
        if source_card is not None:
            source_ref = source_card.ref
    if not source_ref:
        source_ref = str(
            raw_effect.get("_source_ref")
            or getattr(item, "source_ref", None)
            or getattr(item, "ref", "")
            or ""
        )

    bound = shared_bind_actor_source(raw_effect, actor, source_ref)
    return bound


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def _execute_pyromancers_goggles_mana(
    sink: Any,
    intent: PyromancersGogglesManaIntent,
) -> tuple[str, dict[str, Any]]:
    state = sink.state
    source = _card_by_ref(sink, intent.source_ref)
    if source is not None:
        if getattr(source, "zone", None) != "battlefield" or getattr(source, "phased_out", False):
            details = {
                "outcome": "fizzled",
                "reason": "source_not_on_battlefield",
                "source_ref": intent.source_ref,
            }
            _log_event(
                sink,
                intent.actor,
                PYROMANCERS_GOGGLES_MANA_ADDED_EVENT,
                f"{PYROMANCERS_GOGGLES_NAME}: activation failed (not on battlefield)",
                details,
            )
            return intent.actor, details
        if getattr(source, "tapped", False):
            details = {
                "outcome": "fizzled",
                "reason": "source_already_tapped",
                "source_ref": intent.source_ref,
            }
            _log_event(
                sink,
                intent.actor,
                PYROMANCERS_GOGGLES_MANA_ADDED_EVENT,
                f"{PYROMANCERS_GOGGLES_NAME}: activation failed (already tapped)",
                details,
            )
            return intent.actor, details
        source.tapped = True

    player_state = state.players.get(intent.actor)
    if player_state is None:
        raise SemanticNodeError(f"Unknown player seat: {intent.actor}")
    mana_pool = getattr(player_state, "mana_pool", None)
    if isinstance(mana_pool, dict):
        mana_pool["R"] = int(mana_pool.get("R", 0)) + 1

    rider: dict[str, Any] = {
        "kind": PYROMANCERS_GOGGLES_STATS_KEY,
        "source_ref": intent.source_ref,
        "source_object_id": getattr(source, "object_id", None) if source is not None else None,
        "actor": intent.actor,
        "mana_color": "R",
        "amount": 1,
        "consumed": False,
        "turn_sequence": _current_turn_sequence(state),
    }
    stats = _player_stats(state, intent.actor)
    entries = list(stats.get(PYROMANCERS_GOGGLES_STATS_KEY, ()))
    entries.append(rider)
    stats[PYROMANCERS_GOGGLES_STATS_KEY] = entries
    _ensure_annotations_list(state).append(dict(rider))

    details = {
        "outcome": "mana_added",
        "source_ref": intent.source_ref,
        "mana_color": "R",
        "amount": 1,
        "rider_count": sum(1 for e in entries if isinstance(e, Mapping) and e.get("consumed") is not True),
    }
    _log_event(
        sink,
        intent.actor,
        PYROMANCERS_GOGGLES_MANA_ADDED_EVENT,
        f"{PYROMANCERS_GOGGLES_NAME}: tapped to add {{R}} with delayed copy trigger",
        details,
    )
    return intent.actor, details


def _execute_pyromancers_goggles_copy(
    sink: Any,
    intent: PyromancersGogglesCopyIntent,
) -> tuple[str, dict[str, Any]]:
    state = sink.state
    original = _stack_item_by_ref(state, intent.spell_ref)
    if original is None:
        details = {
            "outcome": "fizzled",
            "reason": "spell_no_longer_on_stack",
            "source_ref": intent.source_ref,
            "spell_ref": intent.spell_ref,
        }
        _log_event(
            sink,
            intent.actor,
            PYROMANCERS_GOGGLES_COPY_EVENT,
            f"{PYROMANCERS_GOGGLES_NAME}: copy fizzled (original spell no longer on stack)",
            details,
        )
        return intent.actor, details

    from ..entity_models import StackItem

    orig_context = dict(getattr(original, "context", None) or {})
    chosen_targets = list(intent.new_targets) if intent.new_targets else list(orig_context.get("targets", ()))
    copy_context = dict(orig_context)
    copy_context["is_copy"] = True
    copy_context["copy_of_ref"] = original.ref
    copy_context["copied_by"] = PYROMANCERS_GOGGLES_NAME
    if chosen_targets:
        copy_context["targets"] = chosen_targets

    copy_ref = f"copy:{original.ref}:{len(state.stack) + 1}"
    copy_item = StackItem(
        ref=copy_ref,
        stack_id=_next_stack_id(state, "p2_b4_21_copy"),
        label=f"{original.label} (copy)",
        kind="spell_copy",
        controller=intent.actor,
        source_object_id=getattr(original, "source_object_id", None),
        card_object_id=None,
        context=copy_context,
    )
    state.stack.append(copy_item)

    details = {
        "outcome": "copied",
        "source_ref": intent.source_ref,
        "spell_ref": intent.spell_ref,
        "copy_ref": copy_ref,
        "copy_label": copy_item.label,
        "chosen_targets": chosen_targets,
        "chose_new_targets": bool(intent.new_targets),
    }
    _ensure_annotations_list(state).append(dict(details))
    _log_event(
        sink,
        intent.actor,
        PYROMANCERS_GOGGLES_COPY_EVENT,
        f"{PYROMANCERS_GOGGLES_NAME}: copied {original.label} as {copy_ref}",
        details,
    )
    return intent.actor, details


def _execute_reconstruct_history(
    sink: Any,
    intent: ReconstructHistoryIntent,
) -> tuple[str, dict[str, Any]]:
    state = sink.state
    player_state = state.players.get(intent.actor)
    if player_state is None:
        raise SemanticNodeError(f"Unknown player seat: {intent.actor}")

    graveyard_set = set(player_state.zones.get("graveyard", ()))
    returned_refs: list[str] = []
    returned_by_slot: dict[str, str] = {}
    skipped_refs: list[str] = []
    seen_oids: set[str] = set()
    to_move: list[tuple[str, str, str]] = []

    for slot, ref in intent.slot_targets():
        card = _card_by_ref(sink, ref)
        if (
            card is None
            or card.object_id not in graveyard_set
            or card.object_id in seen_oids
            or slot not in _card_types(sink, card)
        ):
            skipped_refs.append(ref)
            continue
        seen_oids.add(card.object_id)
        to_move.append((slot, card.object_id, card.ref))

    if to_move:
        from ..zone_transitions import ZoneTransitionOwner

        owner = ZoneTransitionOwner(sink)
        oids = tuple(oid for _slot, oid, _ref in to_move)
        dest_controllers = {oid: intent.actor for oid in oids}
        move_sim = getattr(owner, "move_cards_simultaneously", None)
        if callable(move_sim):
            changes = tuple((oid, "hand") for oid in oids)
            move_sim(
                changes,
                destination_controllers=dest_controllers,
                reason=RECONSTRUCT_HISTORY_NAME,
            )
        else:
            for _slot, oid, _ref in to_move:
                owner.move_card(
                    oid,
                    "hand",
                    controller=intent.actor,
                    reason=RECONSTRUCT_HISTORY_NAME,
                )
        for slot, _oid, ref in to_move:
            returned_refs.append(ref)
            returned_by_slot[slot] = ref

    # Always exile Reconstruct History on resolution.
    exiled_self = False
    exiled_self_ref: str | None = None
    self_card = _card_by_ref(sink, intent.source_ref)
    if self_card is not None and self_card.zone != "exile":
        from ..zone_transitions import ZoneTransitionOwner

        moved = ZoneTransitionOwner(sink).move_card(
            self_card.object_id,
            "exile",
            controller=self_card.owner,
            exiling_controller=intent.actor,
            reason=RECONSTRUCT_HISTORY_NAME,
        )
        exiled_self = True
        exiled_self_ref = getattr(moved, "ref", self_card.ref)

    details = {
        "outcome": "resolved",
        "source_ref": intent.source_ref,
        "returned_refs": returned_refs,
        "returned_by_slot": returned_by_slot,
        "skipped_refs": skipped_refs,
        "exiled_self": exiled_self,
        "exiled_self_ref": exiled_self_ref,
    }
    _log_event(
        sink,
        intent.actor,
        RECONSTRUCT_HISTORY_EVENT,
        f"{RECONSTRUCT_HISTORY_NAME}: returned {len(returned_refs)} card(s) to hand"
        + (" and exiled itself" if exiled_self else ""),
        details,
    )
    return intent.actor, details


def execute_p2_b4_21_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, PyromancersGogglesManaIntent):
        return _execute_pyromancers_goggles_mana(sink, intent)
    if isinstance(intent, PyromancersGogglesCopyIntent):
        return _execute_pyromancers_goggles_copy(sink, intent)
    if isinstance(intent, ReconstructHistoryIntent):
        return _execute_reconstruct_history(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b4_21 intent: {type(intent).__name__}")


__all__ = [
    "NEYAM_SHAI_MURAD_CAPABILITY",
    "NEYAM_SHAI_MURAD_HANDLER_ID",
    "NEYAM_SHAI_MURAD_MAY_CHOICES",
    "NEYAM_SHAI_MURAD_NAME",
    "NEYAM_SHAI_MURAD_OP",
    "NEYAM_SHAI_MURAD_ORACLE_ID",
    "NEYAM_SHAI_MURAD_TEMPLATE_ID",
    "NeyamShaiMuradTradeIntent",
    "OUT_OF_THE_TOMBS_COUNTERS_ADDED",
    "OUT_OF_THE_TOMBS_COUNTER_KIND",
    "OUT_OF_THE_TOMBS_DRAW_CAPABILITY",
    "OUT_OF_THE_TOMBS_DRAW_HANDLER_ID",
    "OUT_OF_THE_TOMBS_DRAW_OP",
    "OUT_OF_THE_TOMBS_DRAW_TEMPLATE_ID",
    "OUT_OF_THE_TOMBS_NAME",
    "OUT_OF_THE_TOMBS_ORACLE_ID",
    "OUT_OF_THE_TOMBS_UPKEEP_CAPABILITY",
    "OUT_OF_THE_TOMBS_UPKEEP_OP",
    "OUT_OF_THE_TOMBS_UPKEEP_TEMPLATE_ID",
    "OutOfTheTombsDrawReplacementIntent",
    "OutOfTheTombsUpkeepIntent",
    "P2_B3_35_HANDLERS",
    "P2_B3_35_INTENT_TYPES",
    "P2_B3_35_OPS",
    "PERMANENT_TYPES",
    "bind_p2_b3_35_effect",
    "creature_cards_in_graveyard",
    "execute_neyam_shai_murad_trade_intent",
    "execute_out_of_the_tombs_draw_replacement_intent",
    "execute_out_of_the_tombs_upkeep_intent",
    "execute_p2_b3_35_intent",
    "is_creature_card",
    "is_creature_row",
    "is_permanent_card",
    "is_permanent_row",
    "mill_cards_from_library",
    "permanent_cards_in_graveyard",
    "resolve_out_of_the_tombs_draw_replacement",
    "resolve_out_of_the_tombs_multi_draw",
    "resolve_out_of_the_tombs_upkeep",
]
