"""Stage B runtime handlers, intents, and stack binders for P2 Batch 6
``p2-sb-271`` (``p2-b6-31``).

Cards covered:
1. Ent's Fury (Sorcery)
   - ``Put a +1/+1 counter on target creature you control if its power is 4 or
     greater. Then that creature gets +1/+1 until end of turn and fights target
     creature you don't control.``

2. Gollum, Scheming Guide (Legendary Creature — Halfling Horror)
   - ``Whenever Gollum attacks, look at the top two cards of your library, put
     them back in any order, then choose land or nonland. An opponent guesses
     whether the top card of your library is the chosen kind. Reveal that card.
     If they guessed right, remove Gollum from combat. Otherwise, you draw a
     card and Gollum can't be blocked this turn.``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from ..rules.p2_common import apnap_order
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

ENTS_FURY_NAME = "Ent's Fury"
ENTS_FURY_TEMPLATE_ID = "p2-b6-31-ents-fury-v1"
ENTS_FURY_OP = "p2_b6_31_ents_fury"
ENTS_FURY_OPPONENT_OP = "p2_b6_31_ents_fury_opponent"
ENTS_FURY_HANDLER_ID = "choice.p2_b6_31.ents_fury.v1"
ENTS_FURY_OPPONENT_HANDLER_ID = "choice.p2_b6_31.ents_fury_opponent.v1"
ENTS_FURY_CAPABILITY = "spell.ents_fury.conditional_counter_pump_fight"
ENTS_FURY_EVENT = "p2.b6_31.ents_fury.resolved"
ENTS_FURY_STATS_KEY = "p2_b6_31_ents_fury_records"
ENTS_FURY_EOT_KEY = "p2_b6_31_ents_fury_eot"

GOLLUM_NAME = "Gollum, Scheming Guide"
GOLLUM_TEMPLATE_ID = "p2-b6-31-gollum-scheming-guide-v1"
GOLLUM_OP = "p2_b6_31_gollum_scheming_guide"
GOLLUM_CHOOSE_KIND_OP = "p2_b6_31_gollum_choose_kind"
GOLLUM_OPPONENT_GUESS_OP = "p2_b6_31_gollum_opponent_guess"
GOLLUM_HANDLER_ID = "choice.p2_b6_31.gollum_scheming_guide.v1"
GOLLUM_CHOOSE_KIND_HANDLER_ID = "choice.p2_b6_31.gollum_choose_kind.v1"
GOLLUM_OPPONENT_GUESS_HANDLER_ID = "choice.p2_b6_31.gollum_opponent_guess.v1"
GOLLUM_CAPABILITY = "trigger.attacks.gollum_scheming_guide_reorder_guess"
GOLLUM_REORDER_EVENT = "p2.b6_31.gollum_scheming_guide.reordered"
GOLLUM_EVENT = "p2.b6_31.gollum_scheming_guide.resolved"
GOLLUM_STATS_KEY = "p2_b6_31_gollum_scheming_guide_records"
GOLLUM_UNBLOCKABLE_KEY = "p2_b6_31_cant_be_blocked_turn"

P2_B6_31_OPS: frozenset[str] = frozenset(
    {
        ENTS_FURY_OP,
        ENTS_FURY_OPPONENT_OP,
        GOLLUM_OP,
        GOLLUM_CHOOSE_KIND_OP,
        GOLLUM_OPPONENT_GUESS_OP,
    }
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _resolve_state(host_or_query: Any) -> Any:
    return getattr(host_or_query, "state", host_or_query)


def _current_turn_sequence(host_or_query: Any) -> int:
    state = _resolve_state(host_or_query)
    val = getattr(state, "turn_sequence", None)
    if isinstance(val, int) and not isinstance(val, bool):
        return val
    turn_history = getattr(state, "turn_history", None)
    seq = getattr(turn_history, "turn_sequence", None)
    if isinstance(seq, int) and not isinstance(seq, bool):
        return seq
    return 0


def _card_by_ref(host_or_query: Any, ref: str) -> Any | None:
    if not ref:
        return None
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    return next(
        (card for card in cards.values() if getattr(card, "ref", None) == ref),
        None,
    )


def _card_by_object_id_or_ref(host_or_query: Any, ident: str) -> Any | None:
    if not ident:
        return None
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    if ident in cards:
        return cards[ident]
    return _card_by_ref(host_or_query, ident)


def _card_record_for(host_or_query: Any, card: Any) -> Any | None:
    card_db = getattr(host_or_query, "card_db", None)
    if card_db is None:
        return None
    oracle_id = getattr(card, "oracle_id", None)
    if oracle_id and hasattr(card_db, "by_oracle_id"):
        try:
            rec = card_db.by_oracle_id(oracle_id)
            if rec is not None:
                return rec
        except Exception:
            pass
    return None


def _card_type_line(host_or_query: Any, card: Any) -> str:
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping):
        override = annotations.get("type_line")
        if isinstance(override, str) and override:
            return override
    rec = _card_record_for(host_or_query, card)
    if rec is not None:
        tl = getattr(rec, "type_line", None)
        if isinstance(tl, str) and tl:
            return tl
    return ""


def _is_battlefield_creature(host_or_query: Any, card: Any) -> bool:
    if getattr(card, "zone", None) != "battlefield":
        return False
    tl = _card_type_line(host_or_query, card)
    if not tl:
        return False
    types, _, _ = type_parts(tl)
    return "creature" in types


def _is_land_card(host_or_query: Any, card: Any) -> bool:
    tl = _card_type_line(host_or_query, card)
    if not tl:
        return False
    types, _, _ = type_parts(tl)
    return "land" in types


def _parse_stat_int(raw: Any) -> int:
    if isinstance(raw, int) and not isinstance(raw, bool):
        return raw
    if isinstance(raw, float):
        return int(raw)
    if isinstance(raw, str):
        text = raw.strip()
        if text.lstrip("+-").isdigit():
            return int(text)
    return 0


def _creature_power(host_or_query: Any, card: Any, turn_sequence: int) -> int:
    base_power = 0
    rec = _card_record_for(host_or_query, card)
    if rec is not None:
        base_power = _parse_stat_int(getattr(rec, "power", 0))
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping):
        if "power_override" in annotations:
            base_power = _parse_stat_int(annotations["power_override"])
        elif "base_power" in annotations:
            base_power = _parse_stat_int(annotations["base_power"])
        elif "power" in annotations:
            base_power = _parse_stat_int(annotations["power"])
        eot_mods = annotations.get(ENTS_FURY_EOT_KEY)
        if isinstance(eot_mods, list):
            for entry in eot_mods:
                if (
                    isinstance(entry, Mapping)
                    and int(entry.get("turn_sequence", -1)) == turn_sequence
                ):
                    base_power += _parse_stat_int(entry.get("power_bonus", 0))
        elif isinstance(eot_mods, Mapping):
            if int(eot_mods.get("turn_sequence", -1)) == turn_sequence:
                base_power += _parse_stat_int(eot_mods.get("power_bonus", 0))
    counters = getattr(card, "counters", None)
    if isinstance(counters, Mapping):
        base_power += _parse_stat_int(counters.get("+1/+1", 0))
        base_power -= _parse_stat_int(counters.get("-1/-1", 0))
    return base_power


def _ensure_stats_list(pstate: Any, key: str) -> list[dict[str, Any]]:
    stats = getattr(pstate, "stats", None)
    if not isinstance(stats, dict):
        stats = {}
        pstate.stats = stats
    bucket = stats.get(key)
    if not isinstance(bucket, list):
        bucket = []
        stats[key] = bucket
    return bucket


def _log_event(
    sink: Any,
    actor: str,
    code: str,
    summary: str,
    details: Mapping[str, Any],
) -> None:
    logger = getattr(sink, "_log", None)
    if callable(logger):
        logger(actor, code, summary, dict(details))


def _move_card_to_zone(sink: Any, card: Any, zone: str, controller: str) -> None:
    mover = getattr(sink, "move_card", None)
    if callable(mover):
        mover(card.object_id, zone, controller=controller)
        return
    state = _resolve_state(sink)
    players = getattr(state, "players", {}) or {}
    old_zone = getattr(card, "zone", None)
    old_owner = getattr(card, "owner", None)
    if old_zone and old_owner in players:
        old_list = players[old_owner].zones.get(old_zone)
        if isinstance(old_list, list) and card.object_id in old_list:
            old_list.remove(card.object_id)
    if controller in players:
        dst_list = players[controller].zones.setdefault(zone, [])
        if card.object_id not in dst_list:
            dst_list.append(card.object_id)
    card.zone = zone
    card.controller = controller


def _remove_card_from_combat(sink: Any, card: Any, reason: str) -> bool:
    remover = getattr(sink, "_remove_object_from_combat", None)
    oid = str(getattr(card, "object_id", ""))
    state = _resolve_state(sink)
    combat = getattr(state, "combat", None)
    was_in_combat = False
    if combat is not None:
        attackers = getattr(combat, "attackers", None)
        blockers = getattr(combat, "blockers", None)
        if isinstance(attackers, dict) and oid in attackers:
            was_in_combat = True
        if isinstance(blockers, dict) and oid in blockers:
            was_in_combat = True
    if callable(remover):
        remover(card, reason=reason)
        return was_in_combat
    if combat is None:
        return False
    removed = False
    attackers = getattr(combat, "attackers", None)
    if isinstance(attackers, dict) and oid in attackers:
        attackers.pop(oid, None)
        removed = True
    blockers = getattr(combat, "blockers", None)
    if isinstance(blockers, dict):
        if oid in blockers:
            blockers.pop(oid, None)
            removed = True
        for attacker_id, blk_list in list(blockers.items()):
            if isinstance(blk_list, list) and oid in blk_list:
                blk_list.remove(oid)
                removed = True
    blocked = getattr(combat, "blocked_attackers", None)
    if isinstance(blocked, set) and oid in blocked:
        blocked.discard(oid)
        removed = True
    return removed


def legal_controlled_creatures(host_or_query: Any, controller: str) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs = [
        str(card.ref)
        for card in cards.values()
        if getattr(card, "controller", None) == controller
        and _is_battlefield_creature(host_or_query, card)
        and getattr(card, "ref", None)
    ]
    return tuple(sorted(set(refs)))


def legal_opponent_creatures(host_or_query: Any, controller: str) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs = [
        str(card.ref)
        for card in cards.values()
        if getattr(card, "controller", None) != controller
        and _is_battlefield_creature(host_or_query, card)
        and getattr(card, "ref", None)
    ]
    return tuple(sorted(set(refs)))


def top_two_library_refs(host_or_query: Any, controller: str) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", {}) or {}
    pstate = players.get(controller)
    if pstate is None:
        return ()
    library = pstate.zones.get("library") or []
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for oid in reversed(library[-2:]):
        card = cards.get(oid)
        if card is not None and getattr(card, "ref", None):
            refs.append(str(card.ref))
    return tuple(refs)


def choose_opponent_seat(
    host_or_query: Any,
    controller: str,
    explicit_seat: str | None = None,
) -> str:
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", {}) or {}
    if explicit_seat and explicit_seat in players and explicit_seat != controller:
        return explicit_seat
    turn_order = tuple(getattr(state, "turn_order", ()) or players.keys())
    for seat in apnap_order(turn_order, controller):
        if seat == controller:
            continue
        pstate = players.get(seat)
        if pstate is not None and getattr(pstate, "in_game", True):
            return seat
    return ""


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class EntsFuryIntent:
    controller: str
    source_ref: str
    target_own_ref: str
    target_opp_ref: str
    turn_sequence: int = 0


@dataclass(frozen=True)
class GollumReorderIntent:
    controller: str
    source_ref: str
    order: str  # "keep" or "swap"
    turn_sequence: int = 0


@dataclass(frozen=True)
class GollumGuessResolveIntent:
    controller: str
    opponent_seat: str
    source_ref: str
    chosen_kind: str  # "land" or "nonland"
    guess: str  # "yes" or "no"
    turn_sequence: int = 0


P2_B6_31_INTENT_TYPES = (
    EntsFuryIntent,
    GollumReorderIntent,
    GollumGuessResolveIntent,
)


# ---------------------------------------------------------------------------
# Executors
# ---------------------------------------------------------------------------

def _execute_ents_fury(
    sink: Any,
    intent: EntsFuryIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = str(intent.controller)
    turn_seq = int(intent.turn_sequence or _current_turn_sequence(sink))

    own_card = _card_by_object_id_or_ref(sink, intent.target_own_ref)
    opp_card = _card_by_object_id_or_ref(sink, intent.target_opp_ref)

    own_legal = (
        own_card is not None
        and getattr(own_card, "controller", None) == actor
        and _is_battlefield_creature(sink, own_card)
    )
    opp_legal = (
        opp_card is not None
        and getattr(opp_card, "controller", None) != actor
        and _is_battlefield_creature(sink, opp_card)
    )

    counter_added = False
    pumped = False
    fought = False
    own_power_before = 0
    own_power_after = 0
    opp_power = 0
    damage_to_opp = 0
    damage_to_own = 0

    if own_legal and own_card is not None:
        own_power_before = _creature_power(sink, own_card, turn_seq)
        if own_power_before >= 4:
            counters = getattr(own_card, "counters", None)
            if not isinstance(counters, dict):
                counters = {}
                own_card.counters = counters
            counters["+1/+1"] = int(counters.get("+1/+1", 0) or 0) + 1
            counter_added = True

        annotations = getattr(own_card, "annotations", None)
        if not isinstance(annotations, dict):
            annotations = {}
            own_card.annotations = annotations
        eot_list = annotations.get(ENTS_FURY_EOT_KEY)
        if not isinstance(eot_list, list):
            eot_list = []
            annotations[ENTS_FURY_EOT_KEY] = eot_list
        eot_list.append(
            {
                "turn_sequence": turn_seq,
                "power_bonus": 1,
                "toughness_bonus": 1,
                "source_ref": intent.source_ref,
            }
        )
        pumped = True

        if opp_legal and opp_card is not None:
            own_power_after = _creature_power(sink, own_card, turn_seq)
            opp_power = _creature_power(sink, opp_card, turn_seq)
            damage_to_opp = max(0, own_power_after)
            damage_to_own = max(0, opp_power)
            if damage_to_opp > 0:
                opp_card.marked_damage = (
                    int(getattr(opp_card, "marked_damage", 0) or 0) + damage_to_opp
                )
            if damage_to_own > 0:
                own_card.marked_damage = (
                    int(getattr(own_card, "marked_damage", 0) or 0) + damage_to_own
                )
            fought = True
    else:
        own_power_after = 0

    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "target_own_ref": intent.target_own_ref,
        "target_opp_ref": intent.target_opp_ref,
        "own_legal": own_legal,
        "opp_legal": opp_legal,
        "fizzled": (not own_legal and not opp_legal),
        "own_power_before": own_power_before,
        "counter_added": counter_added,
        "pumped_until_eot": pumped,
        "fought": fought,
        "own_power_at_fight": own_power_after,
        "opp_power_at_fight": opp_power,
        "damage_to_opp": damage_to_opp,
        "damage_to_own": damage_to_own,
        "turn_sequence": turn_seq,
    }
    pstate = getattr(state, "players", {}).get(actor)
    if pstate is not None:
        _ensure_stats_list(pstate, ENTS_FURY_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        actor,
        ENTS_FURY_EVENT,
        (
            f"{ENTS_FURY_NAME}: counter_added={counter_added}, "
            f"pumped={pumped}, fought={fought}"
        ),
        details,
    )
    return actor, details


def _execute_gollum_reorder(
    sink: Any,
    intent: GollumReorderIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = str(intent.controller)
    order = str(intent.order).lower()
    if order not in ("keep", "swap"):
        raise SemanticNodeError(f"Invalid reorder option for {GOLLUM_NAME}: {order}")

    pstate = getattr(state, "players", {}).get(actor)
    swapped = False
    top_refs: list[str] = []
    if pstate is not None:
        library = pstate.zones.setdefault("library", [])
        if order == "swap" and len(library) >= 2:
            library[-1], library[-2] = library[-2], library[-1]
            swapped = True
        cards = getattr(state, "cards", None) or {}
        for oid in reversed(library[-2:]):
            card = cards.get(oid)
            if card is not None and getattr(card, "ref", None):
                top_refs.append(str(card.ref))

    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "order": order,
        "swapped": swapped,
        "top_two_refs_after": top_refs,
        "turn_sequence": int(intent.turn_sequence or _current_turn_sequence(sink)),
    }
    _log_event(
        sink,
        actor,
        GOLLUM_REORDER_EVENT,
        f"{GOLLUM_NAME}: top two library cards order={order}, swapped={swapped}",
        details,
    )
    return actor, details


def _execute_gollum_guess_resolve(
    sink: Any,
    intent: GollumGuessResolveIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = str(intent.controller)
    opponent = str(intent.opponent_seat)
    chosen_kind = str(intent.chosen_kind).lower()
    guess = str(intent.guess).lower()
    turn_seq = int(intent.turn_sequence or _current_turn_sequence(sink))

    if chosen_kind not in ("land", "nonland"):
        raise SemanticNodeError(
            f"Invalid chosen_kind for {GOLLUM_NAME}: {chosen_kind}"
        )
    if guess not in ("yes", "no"):
        raise SemanticNodeError(f"Invalid guess for {GOLLUM_NAME}: {guess}")

    players = getattr(state, "players", {}) or {}
    pstate = players.get(actor)
    cards = getattr(state, "cards", None) or {}

    revealed_ref: str | None = None
    revealed_is_land: bool | None = None
    matches_chosen_kind = False
    guessed_right = False

    top_card = None
    if pstate is not None:
        library = pstate.zones.get("library") or []
        if library:
            top_card = cards.get(library[-1])

    if top_card is not None:
        revealed_ref = str(getattr(top_card, "ref", "") or "")
        revealed_is_land = _is_land_card(sink, top_card)
        matches_chosen_kind = (
            revealed_is_land if chosen_kind == "land" else (not revealed_is_land)
        )
        predicted_match = guess == "yes"
        guessed_right = predicted_match == matches_chosen_kind
    else:
        # Empty library: no card to reveal; a card cannot be the chosen kind.
        matches_chosen_kind = False
        predicted_match = guess == "yes"
        guessed_right = not predicted_match

    gollum_card = _card_by_object_id_or_ref(sink, intent.source_ref)
    removed_from_combat = False
    drew_card = False
    drawn_ref: str | None = None
    made_unblockable = False

    if guessed_right:
        if gollum_card is not None and getattr(gollum_card, "zone", None) == "battlefield":
            removed_from_combat = _remove_card_from_combat(
                sink, gollum_card, reason="gollum_scheming_guide"
            )
    else:
        if pstate is not None:
            library = pstate.zones.setdefault("library", [])
            if library:
                draw_oid = library[-1]
                draw_card = cards.get(draw_oid)
                if draw_card is not None:
                    _move_card_to_zone(sink, draw_card, "hand", actor)
                    drew_card = True
                    drawn_ref = str(getattr(draw_card, "ref", "") or "")
        if gollum_card is not None and getattr(gollum_card, "zone", None) == "battlefield":
            annotations = getattr(gollum_card, "annotations", None)
            if not isinstance(annotations, dict):
                annotations = {}
                gollum_card.annotations = annotations
            annotations[GOLLUM_UNBLOCKABLE_KEY] = turn_seq
            made_unblockable = True

    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "opponent_seat": opponent,
        "chosen_kind": chosen_kind,
        "guess": guess,
        "revealed_ref": revealed_ref,
        "revealed_is_land": revealed_is_land,
        "matches_chosen_kind": matches_chosen_kind,
        "guessed_right": guessed_right,
        "removed_from_combat": removed_from_combat,
        "drew_card": drew_card,
        "drawn_ref": drawn_ref,
        "made_unblockable": made_unblockable,
        "turn_sequence": turn_seq,
    }
    if pstate is not None:
        _ensure_stats_list(pstate, GOLLUM_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        actor,
        GOLLUM_EVENT,
        (
            f"{GOLLUM_NAME}: chosen={chosen_kind}, guess={guess}, "
            f"guessed_right={guessed_right}, removed={removed_from_combat}, "
            f"drew={drew_card}, unblockable={made_unblockable}"
        ),
        details,
    )
    return actor, details


def execute_p2_b6_31_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, EntsFuryIntent):
        return _execute_ents_fury(sink, intent)
    if isinstance(intent, GollumReorderIntent):
        return _execute_gollum_reorder(sink, intent)
    if isinstance(intent, GollumGuessResolveIntent):
        return _execute_gollum_guess_resolve(sink, intent)
    raise TypeError(f"Unsupported p2_b6_31 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b6_31_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B6_31_OPS:
        return None
    controller = str(raw_effect.get("controller") or getattr(item, "controller", "") or "")
    if not controller:
        raise SemanticNodeError(f"Missing controller for {op}")
    source_ref = str(
        raw_effect.get("source_ref")
        or getattr(item, "source_object_id", "")
        or getattr(item, "ref", "")
        or ""
    )
    bound = dict(raw_effect)
    bound["controller"] = controller
    bound["source_ref"] = source_ref
    return bound
