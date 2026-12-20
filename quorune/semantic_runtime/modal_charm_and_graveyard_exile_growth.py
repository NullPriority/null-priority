"""Semantic runtime handlers for Mardu Charm (modal instant: 4 damage to target
creature, create two 1/1 white Warrior tokens with first strike until end of
turn, or target opponent reveals hand and discards a chosen noncreature,
nonland card) and Rakshasa Vizier (batched trigger when one or more cards are
put into exile from your graveyard).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Sequence

from ..characteristic_evaluation import type_parts
from ..entity_models import CardInstance
from .context import card_has_semantic_capability, SemanticNodeError
from .semantic_runtime_helpers_01 import (
    shared_card_controller_0e92d43a as _card_controller,
    shared_card_owner_b8fc6491 as _card_owner,
    shared_card_record_for_1d70c5ca as _card_record_for,
    shared_ensure_stats_list_789c30e6 as _ensure_stats_list,
    shared_log_event_94dfe0c7 as _log_event,
    shared_remove_from_all_zones_d4d1c28f as _remove_from_all_zones,
    shared_resolve_state_87928090 as _resolve_state,
)
from .semantic_runtime_helpers_02 import (
    shared_card_by_ref_fb1de3e9 as _card_by_ref,
    shared_card_type_line_e0a3a392 as _card_type_line,
)

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

MARDU_CHARM_NAME = "Mardu Charm"
MARDU_CHARM_ORACLE_ID = "147eabab-9d93-4cf4-811b-0efa3b84c5b5"
MARDU_CHARM_TEMPLATE_ID = "mardu-charm-modal-damage-warriors-discard-v1"
MARDU_CHARM_OP = "mardu_charm_choose_one"
MARDU_CHARM_HANDLER_ID = "choice.modal_charm.mardu_charm.v1"
MARDU_CHARM_CAPABILITY = (
    "spell.modal_charm_damage_warrior_tokens_or_discard_noncreature_nonland"
)
MARDU_CHARM_EVENT = "modal_charm.mardu_charm.resolved"
MARDU_CHARM_STATS_KEY = "mardu_charm_records"
MARDU_CHARM_TOKENS_KEY = "mardu_charm_warrior_token_refs"
MARDU_CHARM_DAMAGE_AMOUNT = 4
MARDU_CHARM_TOKEN_COUNT = 2
MARDU_CHARM_TOKEN_TYPE_LINE = "Creature — Warrior"
MARDU_CHARM_TOKEN_NAME = "Warrior Token"
MARDU_CHARM_TOKEN_COLORS: tuple[str, ...] = ("W",)
MARDU_CHARM_TOKEN_KEYWORD = "first strike"

MARDU_CHARM_MODE_DAMAGE = "damage_creature"
MARDU_CHARM_MODE_TOKENS = "warrior_tokens"
MARDU_CHARM_MODE_DISCARD = "discard_noncreature_nonland"
MARDU_CHARM_MODES: tuple[str, ...] = (
    MARDU_CHARM_MODE_DAMAGE,
    MARDU_CHARM_MODE_TOKENS,
    MARDU_CHARM_MODE_DISCARD,
)

RAKSHASA_VIZIER_NAME = "Rakshasa Vizier"
RAKSHASA_VIZIER_ORACLE_ID = "9bdef081-1408-4125-82c3-04296dee05d5"
RAKSHASA_VIZIER_TEMPLATE_ID = "rakshasa-vizier-graveyard-exile-growth-v1"
RAKSHASA_VIZIER_OP = "rakshasa_vizier_graveyard_exile_growth"
RAKSHASA_VIZIER_HANDLER_ID = "choice.graveyard_exile_growth.rakshasa_vizier.v1"
RAKSHASA_VIZIER_CAPABILITY = "trigger.graveyard_to_exile_batch_plus_one_counters"
RAKSHASA_VIZIER_EVENT = "graveyard_exile_growth.rakshasa_vizier.resolved"
RAKSHASA_VIZIER_STATS_KEY = "rakshasa_vizier_records"
RAKSHASA_VIZIER_COUNTER_NAME = "+1/+1"

MODAL_CHARM_AND_GRAVEYARD_EXILE_GROWTH_OPS: frozenset[str] = frozenset(
    {
        MARDU_CHARM_OP,
        RAKSHASA_VIZIER_OP,
    }
)


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class MarduCharmIntent:
    """Intent for Mardu Charm modal resolution.

    Exactly one mode executes:
      - ``damage_creature``: deal 4 damage to ``target_ref``.
      - ``warrior_tokens``: create two 1/1 white Warrior creature tokens with
        first strike until end of turn.
      - ``discard_noncreature_nonland``: ``target_player`` reveals their hand,
        controller chooses ``chosen_card_ref`` (noncreature, nonland), and
        ``target_player`` discards it.
    """

    controller: str
    source_ref: str
    mode: str
    target_ref: str = ""
    target_player: str = ""
    chosen_card_ref: str = ""
    had_target: bool = True
    target_illegal: bool = False
    turn_sequence: int | None = None


@dataclass(frozen=True)
class RakshasaVizierIntent:
    """Intent for Rakshasa Vizier's batched graveyard-to-exile trigger.

    Ruling 1 (2014-09-20): exiling multiple cards from your graveyard to pay a
    single delve cost is one action -> triggers once with ``exiled_count``
    +1/+1 counters.
    Ruling 2 (2014-09-20): if a card is exiled instead of being put into a
    graveyard (replacement effect), the ability does not trigger.
    """

    controller: str
    source_ref: str
    graveyard_owner: str = ""
    exiled_refs: tuple[str, ...] = ()
    origin_zone: str = "graveyard"
    is_replacement: bool = False
    cause: str = ""
    turn_sequence: int | None = None


MODAL_CHARM_AND_GRAVEYARD_EXILE_GROWTH_INTENT_TYPES: tuple[type[Any], ...] = (
    MarduCharmIntent,
    RakshasaVizierIntent,
)


# ---------------------------------------------------------------------------
# Shared classification, zone, and turn helpers
# ---------------------------------------------------------------------------


def _iter_state_cards(host_or_query: Any) -> list[Any]:
    state = _resolve_state(host_or_query)
    if state is None:
        return []
    cards = getattr(state, "cards", None)
    if isinstance(cards, Mapping):
        return list(cards.values())
    if isinstance(cards, (list, tuple)):
        return list(cards)
    return []


def _card_type_parts(
    host_or_query: Any,
    card: Any,
) -> tuple[frozenset[str], frozenset[str], frozenset[str]]:
    if card is None:
        return frozenset(), frozenset(), frozenset()
    type_line = _card_type_line(host_or_query, card)
    if not type_line:
        rec = _card_record_for(host_or_query, card)
        type_line = str(getattr(rec, "type_line", "") or "") if rec is not None else ""
    if not type_line:
        ann = getattr(card, "annotations", None)
        if isinstance(ann, Mapping):
            type_line = str(ann.get("type_line") or "")
    if type_line:
        types, subtypes, supertypes = type_parts(type_line)
        return (
            frozenset(str(t).casefold() for t in types),
            frozenset(str(s).casefold() for s in subtypes),
            frozenset(str(s).casefold() for s in supertypes),
        )
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        types = frozenset(str(t).casefold() for t in (ann.get("types") or ()) if t)
        subtypes = frozenset(str(s).casefold() for s in (ann.get("subtypes") or ()) if s)
        supertypes = frozenset(
            str(s).casefold() for s in (ann.get("supertypes") or ()) if s
        )
        return types, subtypes, supertypes
    return frozenset(), frozenset(), frozenset()


def is_creature_card(host_or_query: Any, card: Any) -> bool:
    types, _subtypes, _supertypes = _card_type_parts(host_or_query, card)
    return "creature" in types


def is_land_card(host_or_query: Any, card: Any) -> bool:
    types, _subtypes, _supertypes = _card_type_parts(host_or_query, card)
    return "land" in types


def is_noncreature_nonland_card(host_or_query: Any, card: Any) -> bool:
    """Return True iff ``card`` has neither the Creature nor Land card type."""
    if card is None:
        return False
    types, _subtypes, _supertypes = _card_type_parts(host_or_query, card)
    return "creature" not in types and "land" not in types


def is_creature_on_battlefield(host_or_query: Any, card: Any) -> bool:
    if card is None or str(getattr(card, "zone", "") or "") != "battlefield":
        return False
    return is_creature_card(host_or_query, card)


def is_targetable_permanent(
    host_or_query: Any,
    controller: str,
    card: Any,
) -> bool:
    if card is None or str(getattr(card, "zone", "") or "") != "battlefield":
        return False
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        if bool(ann.get("shroud")):
            return False
        if _card_controller(card) != controller and bool(ann.get("hexproof")):
            return False
    if bool(getattr(card, "shroud", False)):
        return False
    if _card_controller(card) != controller and bool(getattr(card, "hexproof", False)):
        return False
    return True


def legal_target_creature_refs(
    host_or_query: Any,
    controller: str,
) -> tuple[str, ...]:
    """Return sorted refs of targetable creatures currently on the battlefield."""
    refs: list[str] = []
    seen: set[str] = set()
    for card in _iter_state_cards(host_or_query):
        ref = str(getattr(card, "ref", "") or "")
        if not ref or ref in seen:
            continue
        if not is_creature_on_battlefield(host_or_query, card):
            continue
        if not is_targetable_permanent(host_or_query, controller, card):
            continue
        seen.add(ref)
        refs.append(ref)
    refs.sort()
    return tuple(refs)


def _current_turn_sequence(host_or_query: Any, explicit: int | None = None) -> int:
    if explicit is not None:
        return int(explicit)
    state = _resolve_state(host_or_query)
    if state is None:
        return 1
    for attr in ("turn_sequence", "turn_number", "turn"):
        val = getattr(state, attr, None)
        if isinstance(val, int) and not isinstance(val, bool) and val > 0:
            return val
    return 1


def _player_in_game(host_or_query: Any, seat: str) -> bool:
    state = _resolve_state(host_or_query)
    if state is None or not seat:
        return False
    pstate = (getattr(state, "players", None) or {}).get(seat)
    if pstate is None:
        return False
    if not bool(getattr(pstate, "in_game", True)):
        return False
    if bool(getattr(pstate, "eliminated", False)):
        return False
    active_seats = getattr(host_or_query, "active_seats", None)
    if active_seats is not None and seat not in {str(s) for s in active_seats}:
        return False
    return True


def _player_is_targetable_by(host_or_query: Any, controller: str, seat: str) -> bool:
    state = _resolve_state(host_or_query)
    if state is None:
        return False
    pstate = (getattr(state, "players", None) or {}).get(seat)
    if pstate is None:
        return False
    stats = getattr(pstate, "stats", None) or {}
    if bool(stats.get("shroud")) or bool(getattr(pstate, "shroud", False)):
        return False
    if seat != controller and (
        bool(stats.get("hexproof")) or bool(getattr(pstate, "hexproof", False))
    ):
        return False
    return True


def legal_opponent_seats(host_or_query: Any, controller: str) -> tuple[str, ...]:
    """Return in-game, targetable opponent seats in turn order."""
    state = _resolve_state(host_or_query)
    if state is None:
        return ()
    raw_order = tuple(str(s) for s in (getattr(state, "turn_order", None) or ()) if str(s))
    if not raw_order:
        players = getattr(state, "players", None) or {}
        raw_order = tuple(str(s) for s in players.keys() if str(s))
    if controller and controller in raw_order:
        idx = raw_order.index(controller)
        ordered = raw_order[idx:] + raw_order[:idx]
    else:
        ordered = raw_order
    out: list[str] = []
    for seat in ordered:
        if seat == controller:
            continue
        if not _player_in_game(host_or_query, seat):
            continue
        if not _player_is_targetable_by(host_or_query, controller, seat):
            continue
        out.append(seat)
    return tuple(out)


def is_legal_target_opponent(
    host_or_query: Any,
    controller: str,
    target_player: str,
) -> bool:
    if not target_player or target_player == controller:
        return False
    return _player_in_game(host_or_query, target_player) and _player_is_targetable_by(
        host_or_query, controller, target_player
    )


def all_hand_refs_for(host_or_query: Any, seat: str) -> tuple[str, ...]:
    """Return sorted refs of all cards currently in ``seat``'s hand."""
    refs: list[str] = []
    seen: set[str] = set()
    for card in _iter_state_cards(host_or_query):
        ref = str(getattr(card, "ref", "") or "")
        if not ref or ref in seen:
            continue
        if str(getattr(card, "zone", "") or "") == "hand" and _card_owner(card) == seat:
            seen.add(ref)
            refs.append(ref)
    refs.sort()
    return tuple(refs)


def noncreature_nonland_hand_refs_for(
    host_or_query: Any,
    seat: str,
) -> tuple[str, ...]:
    """Return sorted refs of noncreature, nonland cards in ``seat``'s hand."""
    refs: list[str] = []
    seen: set[str] = set()
    for card in _iter_state_cards(host_or_query):
        ref = str(getattr(card, "ref", "") or "")
        if not ref or ref in seen:
            continue
        if str(getattr(card, "zone", "") or "") != "hand":
            continue
        if _card_owner(card) != seat:
            continue
        if not is_noncreature_nonland_card(host_or_query, card):
            continue
        seen.add(ref)
        refs.append(ref)
    refs.sort()
    return tuple(refs)


def _move_card_to_graveyard(state: Any, card: Any) -> None:
    oid = str(getattr(card, "object_id", "") or "")
    if oid:
        _remove_from_all_zones(state, oid)
    card.zone = "graveyard"
    owner = _card_owner(card)
    pstate = (getattr(state, "players", None) or {}).get(owner)
    gy_list = getattr(pstate, "graveyard", None) if pstate is not None else None
    if isinstance(gy_list, list) and oid and oid not in gy_list:
        gy_list.append(oid)
    global_gy = getattr(state, "graveyard", None)
    if isinstance(global_gy, list) and oid and oid not in global_gy:
        global_gy.append(oid)


def _move_card_to_exile(state: Any, card: Any) -> None:
    oid = str(getattr(card, "object_id", "") or "")
    if oid:
        _remove_from_all_zones(state, oid)
    card.zone = "exile"
    exile_list = getattr(state, "exile", None)
    if isinstance(exile_list, list) and oid and oid not in exile_list:
        exile_list.append(oid)


def _next_token_ref(state: Any, controller: str, source_ref: str) -> str:
    existing_keys: set[str] = set()
    cards = getattr(state, "cards", None)
    if isinstance(cards, Mapping):
        existing_keys.update(str(k) for k in cards.keys())
        for card in cards.values():
            ref = str(getattr(card, "ref", "") or "")
            if ref:
                existing_keys.add(ref)
    prefix = f"tok-warrior-{source_ref or controller}"
    idx = 1
    while f"{prefix}-{idx}" in existing_keys:
        idx += 1
    return f"{prefix}-{idx}"


def has_mardu_charm_first_strike(
    host_or_query: Any,
    card: Any,
    turn_sequence: int | None = None,
) -> bool:
    """Return True iff ``card`` currently has the first strike granted by Mardu
    Charm on ``turn_sequence``.
    """
    if card is None or str(getattr(card, "zone", "") or "") != "battlefield":
        return False
    turn_seq = _current_turn_sequence(host_or_query, turn_sequence)
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        if ann.get("mardu_charm_first_strike_until_eot_turn") == turn_seq:
            return True
    return False


def _ensure_card_annotations(card: Any) -> dict[str, Any]:
    ann = getattr(card, "annotations", None)
    if isinstance(ann, dict):
        return ann
    new_ann = dict(ann) if isinstance(ann, Mapping) else {}
    card.annotations = new_ann
    return new_ann


def _add_plus_one_counters(card: Any, amount: int) -> int:
    if card is None or amount <= 0:
        return 0
    counters = getattr(card, "counters", None)
    if isinstance(counters, dict):
        counters[RAKSHASA_VIZIER_COUNTER_NAME] = (
            int(counters.get(RAKSHASA_VIZIER_COUNTER_NAME, 0) or 0) + amount
        )
        return counters[RAKSHASA_VIZIER_COUNTER_NAME]
    new_counters = dict(counters) if isinstance(counters, Mapping) else {}
    new_counters[RAKSHASA_VIZIER_COUNTER_NAME] = (
        int(new_counters.get(RAKSHASA_VIZIER_COUNTER_NAME, 0) or 0) + amount
    )
    card.counters = new_counters
    return new_counters[RAKSHASA_VIZIER_COUNTER_NAME]


def plus_one_counter_count(card: Any) -> int:
    if card is None:
        return 0
    counters = getattr(card, "counters", None)
    if isinstance(counters, Mapping):
        return int(counters.get(RAKSHASA_VIZIER_COUNTER_NAME, 0) or 0)
    return 0


def _create_warrior_token(
    state: Any,
    controller: str,
    source_ref: str,
    turn_seq: int,
) -> tuple[str, CardInstance]:
    ref = _next_token_ref(state, controller, source_ref)
    ann: dict[str, Any] = {
        "name": MARDU_CHARM_TOKEN_NAME,
        "type_line": MARDU_CHARM_TOKEN_TYPE_LINE,
        "types": ["creature"],
        "subtypes": ["warrior"],
        "power": 1,
        "toughness": 1,
        "colors": list(MARDU_CHARM_TOKEN_COLORS),
        "is_token": True,
        "created_by_ref": source_ref,
        "mardu_charm_first_strike_until_eot_turn": turn_seq,
        "granted_keywords_eot": {str(turn_seq): [MARDU_CHARM_TOKEN_KEYWORD]},
    }
    token = CardInstance(
        object_id=ref,
        ref=ref,
        oracle_id=f"token:{MARDU_CHARM_ORACLE_ID}:warrior",
        printed_name=MARDU_CHARM_TOKEN_NAME,
        is_token=True,
        marked_damage=0,
        owner=controller,
        controller=controller,
        zone="battlefield",
        annotations=ann,
    )
    cards = getattr(state, "cards", None)
    if isinstance(cards, dict):
        cards[ref] = token
    pstate = (getattr(state, "players", None) or {}).get(controller)
    bf = getattr(pstate, "battlefield", None) if pstate is not None else None
    if isinstance(bf, list) and ref not in bf:
        bf.append(ref)
    global_bf = getattr(state, "battlefield", None)
    if isinstance(global_bf, list) and ref not in global_bf:
        global_bf.append(ref)
    return ref, token


# ---------------------------------------------------------------------------
# Rakshasa Vizier trigger evaluation helper
# ---------------------------------------------------------------------------


def qualify_graveyard_exile_batch(
    host_or_query: Any,
    controller: str,
    exiled_refs: Sequence[str],
    *,
    graveyard_owner: str = "",
    origin_zone: str = "graveyard",
    is_replacement: bool = False,
) -> tuple[str, ...]:
    """Return the tuple of card refs from a single exile action that qualify
    for Rakshasa Vizier's trigger.

    Enforces:
      - Ruling 2 (2014-09-20): replacement effects (``is_replacement=True`` or
        ``origin_zone != "graveyard"``) return empty tuple.
      - Only cards exiled from ``controller``'s graveyard count.
      - Duplicate refs within the same batch are deduplicated.
      - Tokens are excluded (CR 111.7).
    """
    if is_replacement:
        return ()
    if str(origin_zone or "").casefold() != "graveyard":
        return ()
    if graveyard_owner and graveyard_owner != controller:
        return ()
    seen: set[str] = set()
    qualifying: list[str] = []
    for raw_ref in exiled_refs:
        ref = str(raw_ref or "")
        if not ref or ref in seen:
            continue
        card = _card_by_ref(host_or_query, ref)
        if card is not None:
            owner = _card_owner(card)
            if owner and owner != controller:
                continue
            ann = getattr(card, "annotations", None)
            if isinstance(ann, Mapping) and bool(ann.get("is_token")):
                continue
            if bool(getattr(card, "is_token", False)):
                continue
        elif graveyard_owner and graveyard_owner != controller:
            continue
        seen.add(ref)
        qualifying.append(ref)
    return tuple(qualifying)


def exile_cards_from_graveyard_batch(
    sink: Any,
    graveyard_owner: str,
    card_refs: Sequence[str],
    *,
    cause: str = "delve",
    is_replacement: bool = False,
    origin_zone: str = "graveyard",
    turn_sequence: int | None = None,
) -> list[tuple[str, dict[str, Any]]]:
    """Exile a batch of cards from ``graveyard_owner``'s graveyard as a single
    action (e.g., paying a delve cost) and resolve any Rakshasa Vizier
    triggers controlled by ``graveyard_owner`` exactly once per Vizier.
    """
    state = _resolve_state(sink)
    moved_refs: list[str] = []
    for raw_ref in card_refs:
        ref = str(raw_ref or "")
        if not ref:
            continue
        card = _card_by_ref(sink, ref)
        if card is None:
            continue
        if not is_replacement and str(getattr(card, "zone", "") or "") != origin_zone:
            continue
        if _card_owner(card) != graveyard_owner:
            continue
        if state is not None:
            _move_card_to_exile(state, card)
        moved_refs.append(ref)

    if not moved_refs:
        return []

    turn_seq = _current_turn_sequence(sink, turn_sequence)
    results: list[tuple[str, dict[str, Any]]] = []
    for card in _iter_state_cards(sink):
        if str(getattr(card, "zone", "") or "") != "battlefield":
            continue
        if _card_controller(card) != graveyard_owner:
            continue
        card_name = str(
            getattr(card, "printed_name", "") or getattr(card, "name", "") or ""
        )
        if not card_has_semantic_capability(card, RAKSHASA_VIZIER_CAPABILITY):
            continue
        vizier_ref = str(getattr(card, "ref", "") or "")
        intent = RakshasaVizierIntent(
            controller=graveyard_owner,
            source_ref=vizier_ref,
            graveyard_owner=graveyard_owner,
            exiled_refs=tuple(moved_refs),
            origin_zone=origin_zone,
            is_replacement=is_replacement,
            cause=cause,
            turn_sequence=turn_seq,
        )
        results.append(_execute_rakshasa_vizier(sink, intent))
    return results


# ---------------------------------------------------------------------------
# Intent execution
# ---------------------------------------------------------------------------


def _execute_mardu_charm(
    sink: Any,
    intent: MarduCharmIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    turn_seq = _current_turn_sequence(sink, intent.turn_sequence)
    mode = str(intent.mode or "")
    if mode not in MARDU_CHARM_MODES:
        raise SemanticNodeError(
            f"{MARDU_CHARM_NAME}: unsupported mode {mode!r} (expected one of {MARDU_CHARM_MODES})"
        )

    fizzled = False
    damage_dealt = 0
    created_token_refs: list[str] = []
    revealed_refs: list[str] = []
    discarded_ref = ""

    if mode == MARDU_CHARM_MODE_DAMAGE:
        target_ref = str(intent.target_ref or "")
        target_card = _card_by_ref(sink, target_ref) if target_ref else None
        legal = (
            not intent.target_illegal
            and bool(intent.had_target)
            and target_card is not None
            and is_creature_on_battlefield(sink, target_card)
            and is_targetable_permanent(sink, intent.controller, target_card)
        )
        if not legal:
            fizzled = True
        else:
            ann = _ensure_card_annotations(target_card)
            ann["damage_marked"] = int(ann.get("damage_marked", 0) or 0) + MARDU_CHARM_DAMAGE_AMOUNT
            if hasattr(target_card, "marked_damage"):
                target_card.marked_damage = (
                    int(getattr(target_card, "marked_damage", 0) or 0)
                    + MARDU_CHARM_DAMAGE_AMOUNT
                )
            damage_dealt = MARDU_CHARM_DAMAGE_AMOUNT

    elif mode == MARDU_CHARM_MODE_TOKENS:
        if state is not None:
            for _ in range(MARDU_CHARM_TOKEN_COUNT):
                tok_ref, _tok = _create_warrior_token(
                    state,
                    intent.controller,
                    intent.source_ref,
                    turn_seq,
                )
                created_token_refs.append(tok_ref)
        ctrl_state = players.get(intent.controller)
        if ctrl_state is not None and created_token_refs:
            _ensure_stats_list(ctrl_state, MARDU_CHARM_TOKENS_KEY).extend(created_token_refs)

    elif mode == MARDU_CHARM_MODE_DISCARD:
        target_player = str(intent.target_player or "")
        legal = (
            not intent.target_illegal
            and bool(intent.had_target)
            and is_legal_target_opponent(sink, intent.controller, target_player)
        )
        if not legal:
            fizzled = True
        else:
            revealed_refs = list(all_hand_refs_for(sink, target_player))
            chosen_ref = str(intent.chosen_card_ref or "")
            if chosen_ref:
                card = _card_by_ref(sink, chosen_ref)
                if (
                    card is not None
                    and str(getattr(card, "zone", "") or "") == "hand"
                    and _card_owner(card) == target_player
                    and is_noncreature_nonland_card(sink, card)
                ):
                    if state is not None:
                        _move_card_to_graveyard(state, card)
                    discarded_ref = chosen_ref

    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "controller": intent.controller,
        "mode": mode,
        "fizzled": fizzled,
        "target_ref": str(intent.target_ref or ""),
        "target_player": str(intent.target_player or ""),
        "damage_dealt": damage_dealt,
        "created_token_refs": created_token_refs,
        "granted_keyword": MARDU_CHARM_TOKEN_KEYWORD if created_token_refs else "",
        "revealed_hand_refs": revealed_refs,
        "discarded_ref": discarded_ref,
        "turn_sequence": turn_seq,
    }
    ctrl_state = players.get(intent.controller)
    if ctrl_state is not None:
        _ensure_stats_list(ctrl_state, MARDU_CHARM_STATS_KEY).append(dict(details))
    if fizzled:
        summary = f"{MARDU_CHARM_NAME} ({mode}): fizzled (illegal target)"
    elif mode == MARDU_CHARM_MODE_DAMAGE:
        summary = f"{MARDU_CHARM_NAME}: dealt {damage_dealt} damage to {intent.target_ref}"
    elif mode == MARDU_CHARM_MODE_TOKENS:
        summary = (
            f"{MARDU_CHARM_NAME}: created {len(created_token_refs)} 1/1 white "
            f"Warrior token(s) with first strike until end of turn"
        )
    else:
        summary = (
            f"{MARDU_CHARM_NAME}: {intent.target_player} revealed {len(revealed_refs)} "
            f"card(s), discarded {discarded_ref or 'none'}"
        )
    _log_event(sink, intent.controller, MARDU_CHARM_EVENT, summary, details)
    return intent.controller, details


def _execute_rakshasa_vizier(
    sink: Any,
    intent: RakshasaVizierIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    turn_seq = _current_turn_sequence(sink, intent.turn_sequence)

    qualifying_refs = qualify_graveyard_exile_batch(
        sink,
        intent.controller,
        intent.exiled_refs,
        graveyard_owner=intent.graveyard_owner,
        origin_zone=intent.origin_zone,
        is_replacement=intent.is_replacement,
    )
    source_card = _card_by_ref(sink, intent.source_ref) if intent.source_ref else None
    source_on_battlefield = (
        source_card is not None
        and str(getattr(source_card, "zone", "") or "") == "battlefield"
    )

    triggered = bool(qualifying_refs)
    counters_added = 0
    total_counters = plus_one_counter_count(source_card) if source_card is not None else 0
    source_left_battlefield = False

    if triggered:
        if source_on_battlefield:
            counters_added = len(qualifying_refs)
            total_counters = _add_plus_one_counters(source_card, counters_added)
        else:
            source_left_battlefield = True

    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "controller": intent.controller,
        "graveyard_owner": str(intent.graveyard_owner or intent.controller),
        "origin_zone": str(intent.origin_zone or ""),
        "is_replacement": bool(intent.is_replacement),
        "cause": str(intent.cause or ""),
        "qualifying_exiled_refs": list(qualifying_refs),
        "triggered": triggered,
        "trigger_count": 1 if triggered else 0,
        "counters_added": counters_added,
        "total_plus_one_counters": total_counters,
        "source_left_battlefield": source_left_battlefield,
        "turn_sequence": turn_seq,
    }
    ctrl_state = players.get(intent.controller)
    if ctrl_state is not None:
        _ensure_stats_list(ctrl_state, RAKSHASA_VIZIER_STATS_KEY).append(dict(details))
    if not triggered:
        reason = (
            "replacement effect (never put into graveyard)"
            if intent.is_replacement
            else "no qualifying cards from controller's graveyard"
        )
        summary = f"{RAKSHASA_VIZIER_NAME}: did not trigger ({reason})"
    elif source_left_battlefield:
        summary = (
            f"{RAKSHASA_VIZIER_NAME}: triggered once for {len(qualifying_refs)} card(s), "
            f"but source left the battlefield"
        )
    else:
        summary = (
            f"{RAKSHASA_VIZIER_NAME}: triggered once, put {counters_added} "
            f"+1/+1 counter(s) on {intent.source_ref} (total {total_counters})"
        )
    _log_event(sink, intent.controller, RAKSHASA_VIZIER_EVENT, summary, details)
    return intent.controller, details


def execute_modal_charm_and_graveyard_exile_growth_intent(
    sink: Any,
    intent: Any,
) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, MarduCharmIntent):
        return _execute_mardu_charm(sink, intent)
    if isinstance(intent, RakshasaVizierIntent):
        return _execute_rakshasa_vizier(sink, intent)
    raise TypeError(
        "Unsupported modal_charm_and_graveyard_exile_growth intent: "
        f"{type(intent).__name__}"
    )


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------


def bind_modal_charm_and_graveyard_exile_growth_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in MODAL_CHARM_AND_GRAVEYARD_EXILE_GROWTH_OPS:
        return None
    controller = str(raw_effect.get("controller") or getattr(item, "controller", "") or "")
    if not controller:
        raise SemanticNodeError(f"Missing controller for {op}")
    source_ref = str(raw_effect.get("source_ref") or getattr(item, "ref", "") or "")
    bound = dict(raw_effect)
    bound["controller"] = controller
    bound["source_ref"] = source_ref

    item_ctx = getattr(item, "context", None)
    if op == MARDU_CHARM_OP:
        if isinstance(item_ctx, Mapping):
            for key in (
                "mode",
                "target_ref",
                "target_player",
                "chosen_card_ref",
                "discard_explicit",
                "had_target",
                "target_illegal",
                "turn_sequence",
            ):
                if key not in bound and key in item_ctx:
                    bound[key] = item_ctx[key]
        if "target_ref" not in bound and bound.get("mode") == MARDU_CHARM_MODE_DAMAGE:
            item_targets = getattr(item, "targets", None) or ()
            if item_targets:
                bound["target_ref"] = str(item_targets[0])
        if "target_player" not in bound and bound.get("mode") == MARDU_CHARM_MODE_DISCARD:
            item_targets = getattr(item, "targets", None) or ()
            if item_targets:
                bound["target_player"] = str(item_targets[0])
    elif op == RAKSHASA_VIZIER_OP:
        if isinstance(item_ctx, Mapping):
            for key in (
                "graveyard_owner",
                "exiled_refs",
                "origin_zone",
                "is_replacement",
                "cause",
                "turn_sequence",
            ):
                if key not in bound and key in item_ctx:
                    bound[key] = item_ctx[key]
    return bound


__all__: Sequence[str] = (
    "MARDU_CHARM_CAPABILITY",
    "MARDU_CHARM_DAMAGE_AMOUNT",
    "MARDU_CHARM_EVENT",
    "MARDU_CHARM_HANDLER_ID",
    "MARDU_CHARM_MODES",
    "MARDU_CHARM_MODE_DAMAGE",
    "MARDU_CHARM_MODE_DISCARD",
    "MARDU_CHARM_MODE_TOKENS",
    "MARDU_CHARM_NAME",
    "MARDU_CHARM_OP",
    "MARDU_CHARM_ORACLE_ID",
    "MARDU_CHARM_STATS_KEY",
    "MARDU_CHARM_TEMPLATE_ID",
    "MARDU_CHARM_TOKENS_KEY",
    "MARDU_CHARM_TOKEN_COLORS",
    "MARDU_CHARM_TOKEN_COUNT",
    "MARDU_CHARM_TOKEN_KEYWORD",
    "MARDU_CHARM_TOKEN_NAME",
    "MARDU_CHARM_TOKEN_TYPE_LINE",
    "MODAL_CHARM_AND_GRAVEYARD_EXILE_GROWTH_INTENT_TYPES",
    "MODAL_CHARM_AND_GRAVEYARD_EXILE_GROWTH_OPS",
    "MarduCharmIntent",
    "RAKSHASA_VIZIER_CAPABILITY",
    "RAKSHASA_VIZIER_COUNTER_NAME",
    "RAKSHASA_VIZIER_EVENT",
    "RAKSHASA_VIZIER_HANDLER_ID",
    "RAKSHASA_VIZIER_NAME",
    "RAKSHASA_VIZIER_OP",
    "RAKSHASA_VIZIER_ORACLE_ID",
    "RAKSHASA_VIZIER_STATS_KEY",
    "RAKSHASA_VIZIER_TEMPLATE_ID",
    "RakshasaVizierIntent",
    "all_hand_refs_for",
    "bind_modal_charm_and_graveyard_exile_growth_effect",
    "exile_cards_from_graveyard_batch",
    "execute_modal_charm_and_graveyard_exile_growth_intent",
    "has_mardu_charm_first_strike",
    "is_creature_card",
    "is_creature_on_battlefield",
    "is_land_card",
    "is_legal_target_opponent",
    "is_noncreature_nonland_card",
    "is_targetable_permanent",
    "legal_opponent_seats",
    "legal_target_creature_refs",
    "noncreature_nonland_hand_refs_for",
    "plus_one_counter_count",
    "qualify_graveyard_exile_batch",
)
