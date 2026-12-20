"""Stage B semantic runtime for P2 Bundle ``p2-b3-35`` (``p2-sb-95``).

Cards wired:
1. Neyam Shai Murad (``9466cfc1-a8fe-44a0-abd2-5d2dfe7110e0``)
   - ``{2}{W}{B}`` Legendary Creature — Human Rogue (3/3)
   - Trigger (combat damage to a player):
     ``Rogue Trader — Whenever Neyam Shai Murad deals combat damage to a player,
     you may have that player return target permanent card from their graveyard
     to their hand. If you do, that player chooses a permanent card in your
     graveyard, then you put it onto the battlefield under your control.``
   - Gatherer rulings:
     * If the targeted card in the opponent's graveyard isn't a legal target as
       the ability tries to resolve, it is removed from the stack and the
       opponent won't get to choose a permanent card from your graveyard.
     * You choose the target card in the opponent's graveyard as you put the
       triggered ability on the stack. That opponent chooses the card in your
       graveyard as the ability resolves.

2. Out of the Tombs (``473a7998-669d-4181-83fe-f178a2e781f0``)
   - ``{2}{B}`` Enchantment
   - Trigger (upkeep):
     ``At the beginning of your upkeep, put two eon counters on this enchantment,
     then mill cards equal to the number of eon counters on it.``
   - Replacement (draw while library empty):
     ``If you would draw a card while your library has no cards in it, instead
     return a creature card from your graveyard to the battlefield. If you can't,
     you lose the game.``
   - Gatherer ruling:
     * If an effect instructs a player to draw multiple cards, each of those
       cards is drawn independently, and Out of the Tombs's second ability will
       apply to each one if appropriate.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts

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


def _card_type_parts(host: Any, card: Any) -> tuple[set[str], set[str], set[str]]:
    """Return casefolded ``(types, subtypes, supertypes)`` for ``card``."""
    eff_fn = getattr(host, "_effective_card_data", None)
    if callable(eff_fn):
        try:
            eff = eff_fn(card)
            if isinstance(eff, Mapping):
                raw_tl = str(eff.get("type_line") or "")
                types, subtypes, supertypes = type_parts(raw_tl)
                t_set = {str(t).casefold() for t in types if t}
                s_set = {str(s).casefold() for s in subtypes if s}
                sup_set = {str(p).casefold() for p in supertypes if p}
                if eff.get("types"):
                    t_set |= {str(t).casefold() for t in eff["types"] if t}
                if eff.get("subtypes"):
                    s_set |= {str(s).casefold() for s in eff["subtypes"] if s}
                if eff.get("supertypes"):
                    sup_set |= {str(p).casefold() for p in eff["supertypes"] if p}
                if t_set or s_set:
                    return t_set, s_set, sup_set
        except Exception:
            pass

    chars = getattr(card, "characteristics", None)
    if isinstance(chars, Mapping):
        t_set = {str(t).casefold() for t in (chars.get("types") or ()) if t}
        s_set = {str(s).casefold() for s in (chars.get("subtypes") or ()) if s}
        sup_set = {str(p).casefold() for p in (chars.get("supertypes") or ()) if p}
        tl = str(chars.get("type_line") or "")
        if tl:
            types, subtypes, supertypes = type_parts(tl)
            t_set |= {str(t).casefold() for t in types if t}
            s_set |= {str(s).casefold() for s in subtypes if s}
            sup_set |= {str(p).casefold() for p in supertypes if p}
        if t_set or s_set:
            return t_set, s_set, sup_set

    card_db = getattr(host, "card_db", None)
    if card_db is not None and not getattr(card, "is_token", False):
        name = getattr(card, "printed_name", None) or getattr(card, "name", None)
        if name and hasattr(card_db, "lookup"):
            try:
                rec = card_db.lookup(str(name))
                if rec is not None:
                    tl = str(getattr(rec, "type_line", "") or "")
                    if tl:
                        types, subtypes, supertypes = type_parts(tl)
                        return (
                            {str(t).casefold() for t in types if t},
                            {str(s).casefold() for s in subtypes if s},
                            {str(p).casefold() for p in supertypes if p},
                        )
            except Exception:
                pass
    return set(), set(), set()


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


def _find_card(host: Any, ref: str | None) -> Any | None:
    if not ref:
        return None
    card = host.state.cards.get(ref)
    if card is not None:
        return card
    for candidate in host.state.cards.values():
        if candidate.ref == ref:
            return candidate
    return None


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
