"""Runtime mechanics for damage-shield renown untap and revealed-hand conditional discard.

Cards covered:
1. **Enshrouding Mist** ({W}, Instant):
   "Target creature gets +1/+1 until end of turn. Prevent all damage that would
   be dealt to it this turn. If it's renowned, untap it."
   - Requires one legal target creature on the battlefield (CR 115.1a).
   - On resolution (CR 608.2b), if the target is no longer legal, the spell fizzles.
   - Applies +1/+1 until end of turn (CR 613.4c, CR 514.2), a full damage
     prevention shield for this turn (CR 615.1, CR 615.7), and untaps the
     creature only if it is renowned at resolution time (CR 702.112a/b).

2. **Nightsnare** ({3}{B}, Sorcery):
   "Target opponent reveals their hand. You may choose a nonland card from it.
   If you do, that player discards that card. If you don't, that player
   discards two cards."
   - Official ruling: "If you don't choose a nonland card for the player to
     discard, that player chooses which two cards they will discard."
   - Target opponent (CR 115.1a) reveals only their own hand (privacy-safe in
     multiplayer Commander).
   - Controller may choose 0 or 1 nonland card from the revealed hand.
     - If a nonland card is chosen, that opponent discards that card (CR 701.9a).
     - If declined (or no nonland cards exist), that opponent chooses and
       discards two cards (or all remaining cards if 2 or fewer, CR 701.9b).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError
from .semantic_runtime_helpers_01 import (
    shared_ensure_stats_list_789c30e6 as _ensure_stats_list,
    shared_remove_from_all_zones_d4d1c28f as _remove_from_all_zones,
    shared_resolve_state_87928090 as _resolve_state,
)
from .semantic_runtime_helpers_02 import (
    shared_card_by_ref_fb1de3e9 as _card_by_ref,
    shared_card_type_line_e0a3a392 as _card_type_line,
    shared_current_turn_sequence_3606e6e2 as _current_turn_sequence,
)
from .semantic_runtime_helpers_03 import shared_log_event_1bf4bccd as _log_event

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

ENSHROUDING_MIST_NAME = "Enshrouding Mist"
ENSHROUDING_MIST_ORACLE_ID = "e513c05c-14c0-4d2e-a5b3-e4f29cb4c1a2"
ENSHROUDING_MIST_TEMPLATE_ID = "damage-shield-renown-enshrouding-mist-v1"
ENSHROUDING_MIST_OP = "enshrouding_mist_pump_shield"
ENSHROUDING_MIST_HANDLER_ID = "choice.damage_shield_renown.enshrouding_mist.v1"
ENSHROUDING_MIST_CAPABILITY = "spell.enshrouding_mist.pump_prevent_damage_untap_if_renowned"
ENSHROUDING_MIST_EVENT = "damage_shield_renown.enshrouding_mist.resolved"
ENSHROUDING_MIST_STATS_KEY = "enshrouding_mist_records"
ENSHROUDING_MIST_POWER_BONUS = 1
ENSHROUDING_MIST_TOUGHNESS_BONUS = 1

NIGHTSNARE_NAME = "Nightsnare"
NIGHTSNARE_ORACLE_ID = "b9efd1bd-d82a-43ad-aba7-df172b9751ce"
NIGHTSNARE_TEMPLATE_ID = "hand-pick-discard-nightsnare-v1"
NIGHTSNARE_TARGET_OP = "nightsnare_target_opponent"
NIGHTSNARE_CHOOSE_NONLAND_OP = "nightsnare_choose_nonland"
NIGHTSNARE_OPPONENT_DISCARD_TWO_OP = "nightsnare_opponent_discard_two"
NIGHTSNARE_TARGET_HANDLER_ID = "choice.hand_pick_discard.nightsnare_target.v1"
NIGHTSNARE_CHOOSE_NONLAND_HANDLER_ID = "choice.hand_pick_discard.nightsnare_choose_nonland.v1"
NIGHTSNARE_OPPONENT_DISCARD_TWO_HANDLER_ID = "choice.hand_pick_discard.nightsnare_opponent_discard_two.v1"
NIGHTSNARE_CAPABILITY = "spell.nightsnare.reveal_hand_pick_nonland_or_opponent_discards_two"
NIGHTSNARE_EVENT = "hand_pick_discard.nightsnare.resolved"
NIGHTSNARE_STATS_KEY = "nightsnare_records"
NIGHTSNARE_FALLBACK_DISCARD_COUNT = 2

DAMAGE_SHIELD_RENOWN_AND_HAND_DISCARD_OPS: frozenset[str] = frozenset(
    {
        ENSHROUDING_MIST_OP,
        NIGHTSNARE_TARGET_OP,
        NIGHTSNARE_CHOOSE_NONLAND_OP,
        NIGHTSNARE_OPPONENT_DISCARD_TWO_OP,
    }
)


# ---------------------------------------------------------------------------
# Shared card / state helpers
# ---------------------------------------------------------------------------

def _card_primary_types(host_or_query: Any, card: Any) -> set[str]:
    if card is None:
        return set()
    tl = _card_type_line(host_or_query, card)
    if not tl:
        return set()
    types: set[str] = set()
    for line in str(tl).split("//"):
        left = line.partition("\u2014")[0].partition("--")[0]
        card_types, _subtypes, _supertypes = type_parts(left)
        types.update(card_types)
    return types


def _is_creature_card(host_or_query: Any, card: Any) -> bool:
    return "creature" in _card_primary_types(host_or_query, card)


def is_land_card(host_or_query: Any, card: Any) -> bool:
    return "land" in _card_primary_types(host_or_query, card)


def is_card_renowned(card: Any) -> bool:
    if card is None:
        return False
    if bool(getattr(card, "renowned", False)):
        return True
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping) and bool(ann.get("renowned", False)):
        return True
    return False


def _has_targeting_block(card: Any, controller: str) -> bool:
    ann = getattr(card, "annotations", None)
    if not isinstance(ann, Mapping):
        return False
    if ann.get("shroud") is True or ann.get("illegal_target") is True:
        return True
    if ann.get("hexproof") is True:
        card_ctrl = str(getattr(card, "controller", "") or "")
        if card_ctrl and controller and card_ctrl != controller:
            return True
    return False


def _iter_state_cards(host_or_query: Any) -> list[Any]:
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None)
    if isinstance(cards, Mapping):
        return list(cards.values())
    return []


def is_legal_creature_target(
    host_or_query: Any,
    card: Any,
    *,
    controller: str = "",
    source_ref: str = "",
) -> bool:
    if card is None:
        return False
    ref = str(getattr(card, "ref", "") or "")
    if not ref or (source_ref and ref == source_ref):
        return False
    if str(getattr(card, "zone", "") or "") != "battlefield":
        return False
    if not _is_creature_card(host_or_query, card):
        return False
    if _has_targeting_block(card, controller):
        return False
    return True


def legal_creature_target_refs(
    host_or_query: Any,
    *,
    controller: str = "",
    source_ref: str = "",
) -> tuple[str, ...]:
    refs: list[str] = []
    for card in _iter_state_cards(host_or_query):
        if is_legal_creature_target(
            host_or_query,
            card,
            controller=controller,
            source_ref=source_ref,
        ):
            refs.append(str(card.ref))
    return tuple(sorted(set(refs)))


def legal_opponent_seats(host_or_query: Any, controller: str) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None)
    if not isinstance(players, Mapping):
        return ()
    turn_order = list(getattr(state, "turn_order", None) or players.keys())
    seats: list[str] = []
    seen: set[str] = set()
    for seat in turn_order:
        if seat == controller or seat in seen or seat not in players:
            continue
        pstate = players[seat]
        if getattr(pstate, "in_game", True):
            seats.append(str(seat))
            seen.add(str(seat))
    for seat, pstate in sorted(players.items()):
        if seat != controller and seat not in seen and getattr(pstate, "in_game", True):
            seats.append(str(seat))
            seen.add(str(seat))
    return tuple(seats)


def _hand_cards(host_or_query: Any, seat: str) -> list[Any]:
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None)
    if not isinstance(players, Mapping):
        return []
    pstate = players.get(seat)
    if pstate is None:
        return []
    hand_ids = list((getattr(pstate, "zones", None) or {}).get("hand", ()))
    cards_map = getattr(state, "cards", None) or {}
    result: list[Any] = []
    for oid in hand_ids:
        card = cards_map.get(oid)
        if card is None:
            card = _card_by_ref(host_or_query, str(oid))
        if card is not None:
            result.append(card)
    return result


def hand_card_refs(host_or_query: Any, seat: str) -> tuple[str, ...]:
    refs: list[str] = []
    seen: set[str] = set()
    for card in _hand_cards(host_or_query, seat):
        ref = str(getattr(card, "ref", "") or "")
        if ref and ref not in seen:
            refs.append(ref)
            seen.add(ref)
    return tuple(refs)


def nonland_hand_card_refs(host_or_query: Any, seat: str) -> tuple[str, ...]:
    refs: list[str] = []
    seen: set[str] = set()
    for card in _hand_cards(host_or_query, seat):
        ref = str(getattr(card, "ref", "") or "")
        if ref and ref not in seen and not is_land_card(host_or_query, card):
            refs.append(ref)
            seen.add(ref)
    return tuple(refs)


def reveal_hand_snapshot(host_or_query: Any, seat: str) -> tuple[dict[str, Any], ...]:
    entries: list[dict[str, Any]] = []
    for card in _hand_cards(host_or_query, seat):
        ref = str(getattr(card, "ref", "") or "")
        if not ref:
            continue
        entries.append(
            {
                "ref": ref,
                "name": str(
                    getattr(card, "printed_name", "")
                    or getattr(card, "name", "")
                    or ref
                ),
                "is_land": is_land_card(host_or_query, card),
            }
        )
    return tuple(entries)


def _ensure_annotations(card: Any) -> dict[str, Any]:
    ann = getattr(card, "annotations", None)
    if not isinstance(ann, dict):
        ann = dict(ann) if isinstance(ann, Mapping) else {}
        card.annotations = ann
    return ann


def _discard_card_by_ref(state: Any, seat: str, card: Any) -> bool:
    if card is None:
        return False
    oid = str(getattr(card, "object_id", "") or "")
    if not oid:
        return False
    _remove_from_all_zones(state, oid)
    card.zone = "graveyard"
    owner = str(getattr(card, "owner", "") or seat)
    card.controller = owner
    if hasattr(card, "tapped"):
        card.tapped = False
    if hasattr(card, "marked_damage"):
        card.marked_damage = 0
    counters = getattr(card, "counters", None)
    if isinstance(counters, dict):
        counters.clear()
    target_player = state.players.get(owner)
    if target_player is not None:
        gy = target_player.zones.setdefault("graveyard", [])
        if oid not in gy:
            gy.append(oid)
    return True


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class EnshroudingMistIntent:
    """Give target creature +1/+1 EOT, prevent all damage to it this turn, untap if renowned."""

    controller: str
    source_ref: str
    target_ref: str = ""
    power_bonus: int = ENSHROUDING_MIST_POWER_BONUS
    toughness_bonus: int = ENSHROUDING_MIST_TOUGHNESS_BONUS
    capability: str = ENSHROUDING_MIST_CAPABILITY


@dataclass(frozen=True)
class NightsnareIntent:
    """Reveal target opponent's hand; discard 1 chosen nonland card or opponent discards 2."""

    controller: str
    source_ref: str
    target_opponent: str = ""
    chosen_nonland_ref: str = ""
    opponent_discard_refs: tuple[str, ...] = ()
    mode: str = "auto"
    capability: str = NIGHTSNARE_CAPABILITY

    def __post_init__(self) -> None:
        if len(set(self.opponent_discard_refs)) != len(self.opponent_discard_refs):
            raise SemanticNodeError(
                f"{NIGHTSNARE_NAME} discard selections must be distinct: {self.opponent_discard_refs!r}"
            )
        if len(self.opponent_discard_refs) > NIGHTSNARE_FALLBACK_DISCARD_COUNT:
            raise SemanticNodeError(
                f"{NIGHTSNARE_NAME} allows discarding at most {NIGHTSNARE_FALLBACK_DISCARD_COUNT} cards "
                f"on the fallback branch, got {len(self.opponent_discard_refs)}"
            )


DAMAGE_SHIELD_RENOWN_AND_HAND_DISCARD_INTENT_TYPES = (
    EnshroudingMistIntent,
    NightsnareIntent,
)


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def _execute_enshrouding_mist(sink: Any, intent: EnshroudingMistIntent) -> None:
    state = _resolve_state(sink)
    turn_seq = _current_turn_sequence(sink)
    target_ref = str(intent.target_ref or "")
    card = _card_by_ref(sink, target_ref) if target_ref else None
    legal = is_legal_creature_target(
        sink,
        card,
        controller=intent.controller,
        source_ref=intent.source_ref,
    )

    if not legal or card is None:
        record = {
            "source_ref": intent.source_ref,
            "controller": intent.controller,
            "turn": turn_seq,
            "target_ref": target_ref,
            "fizzled": True,
            "power_bonus": 0,
            "toughness_bonus": 0,
            "damage_prevented_this_turn": False,
            "renowned": False,
            "untapped": False,
        }
        pstate = state.players.get(intent.controller)
        if pstate is not None:
            _ensure_stats_list(pstate, ENSHROUDING_MIST_STATS_KEY).append(record)
        _log_event(
            sink,
            intent.controller,
            ENSHROUDING_MIST_EVENT,
            f"{ENSHROUDING_MIST_NAME} fizzled (target creature no longer legal).",
            record,
        )
        return

    ann = _ensure_annotations(card)
    p_bonus = int(intent.power_bonus)
    t_bonus = int(intent.toughness_bonus)

    ann["power_mod"] = int(ann.get("power_mod", 0) or 0) + p_bonus
    ann["toughness_mod"] = int(ann.get("toughness_mod", 0) or 0) + t_bonus
    ann["temp_power_bonus"] = int(ann.get("temp_power_bonus", 0) or 0) + p_bonus
    ann["temp_toughness_bonus"] = int(ann.get("temp_toughness_bonus", 0) or 0) + t_bonus
    temp_mods = list(ann.get("temporary_pt_modifiers") or ())
    temp_mods.append(
        {
            "source_ref": intent.source_ref,
            "power": p_bonus,
            "toughness": t_bonus,
            "duration": "end_of_turn",
            "turn": turn_seq,
        }
    )
    ann["temporary_pt_modifiers"] = temp_mods

    ann["prevent_all_damage"] = True
    shields = list(ann.get("damage_prevention_shields") or ())
    shields.append(
        {
            "source_ref": intent.source_ref,
            "kind": "all_damage",
            "duration": "end_of_turn",
            "turn": turn_seq,
        }
    )
    ann["damage_prevention_shields"] = shields

    was_renowned = is_card_renowned(card)
    untapped = False
    if was_renowned and getattr(card, "tapped", False):
        card.tapped = False
        untapped = True

    record = {
        "source_ref": intent.source_ref,
        "controller": intent.controller,
        "turn": turn_seq,
        "target_ref": target_ref,
        "fizzled": False,
        "power_bonus": p_bonus,
        "toughness_bonus": t_bonus,
        "damage_prevented_this_turn": True,
        "renowned": was_renowned,
        "untapped": untapped,
    }
    pstate = state.players.get(intent.controller)
    if pstate is not None:
        _ensure_stats_list(pstate, ENSHROUDING_MIST_STATS_KEY).append(record)
    untap_note = " and untapped it" if untapped else ""
    _log_event(
        sink,
        intent.controller,
        ENSHROUDING_MIST_EVENT,
        (
            f"{ENSHROUDING_MIST_NAME} gave {target_ref} +{p_bonus}/+{t_bonus}, "
            f"prevented all damage to it this turn{untap_note}."
        ),
        record,
    )


def _execute_nightsnare(sink: Any, intent: NightsnareIntent) -> None:
    state = _resolve_state(sink)
    turn_seq = _current_turn_sequence(sink)
    players = getattr(state, "players", None) or {}
    target = str(intent.target_opponent or "")

    legal_target = (
        bool(target)
        and target != intent.controller
        and target in players
        and getattr(players[target], "in_game", True)
    )
    if not legal_target:
        record = {
            "source_ref": intent.source_ref,
            "controller": intent.controller,
            "turn": turn_seq,
            "target_opponent": target,
            "fizzled": True,
            "branch": "fizzled",
            "revealed_refs": [],
            "discarded_refs": [],
        }
        pstate = players.get(intent.controller)
        if pstate is not None:
            _ensure_stats_list(pstate, NIGHTSNARE_STATS_KEY).append(record)
        _log_event(
            sink,
            intent.controller,
            NIGHTSNARE_EVENT,
            f"{NIGHTSNARE_NAME} fizzled (target opponent no longer legal).",
            record,
        )
        return

    revealed = reveal_hand_snapshot(sink, target)
    revealed_refs = [entry["ref"] for entry in revealed]
    current_hand = list(_hand_cards(sink, target))
    hand_by_ref = {str(getattr(c, "ref", "") or ""): c for c in current_hand}

    discarded_refs: list[str] = []
    branch = "opponent_discard_two"

    if intent.chosen_nonland_ref:
        ref = str(intent.chosen_nonland_ref)
        card = hand_by_ref.get(ref)
        if card is not None and not is_land_card(sink, card):
            if _discard_card_by_ref(state, target, card):
                discarded_refs.append(ref)
            branch = "controller_picked_nonland"
        else:
            raise SemanticNodeError(
                f"{NIGHTSNARE_NAME} cannot discard non-hand or land card {ref!r} on controller pick branch"
            )
    else:
        chosen_refs = list(intent.opponent_discard_refs)
        if not chosen_refs and len(current_hand) <= NIGHTSNARE_FALLBACK_DISCARD_COUNT:
            chosen_refs = [str(getattr(c, "ref", "") or "") for c in current_hand if getattr(c, "ref", None)]
        for ref in chosen_refs[:NIGHTSNARE_FALLBACK_DISCARD_COUNT]:
            card = hand_by_ref.get(ref)
            if card is not None and _discard_card_by_ref(state, target, card):
                discarded_refs.append(ref)

    record = {
        "source_ref": intent.source_ref,
        "controller": intent.controller,
        "turn": turn_seq,
        "target_opponent": target,
        "fizzled": False,
        "branch": branch,
        "revealed_refs": revealed_refs,
        "discarded_refs": discarded_refs,
    }
    pstate = players.get(intent.controller)
    if pstate is not None:
        _ensure_stats_list(pstate, NIGHTSNARE_STATS_KEY).append(record)
    _log_event(
        sink,
        intent.controller,
        NIGHTSNARE_EVENT,
        f"{NIGHTSNARE_NAME} ({branch}) caused {target} to discard {len(discarded_refs)} card(s).",
        record,
    )


def execute_damage_shield_renown_and_hand_discard_intent(sink: Any, intent: Any) -> bool:
    if isinstance(intent, EnshroudingMistIntent):
        _execute_enshrouding_mist(sink, intent)
        return True
    if isinstance(intent, NightsnareIntent):
        _execute_nightsnare(sink, intent)
        return True
    return False


__all__ = [
    "DAMAGE_SHIELD_RENOWN_AND_HAND_DISCARD_INTENT_TYPES",
    "DAMAGE_SHIELD_RENOWN_AND_HAND_DISCARD_OPS",
    "ENSHROUDING_MIST_CAPABILITY",
    "ENSHROUDING_MIST_EVENT",
    "ENSHROUDING_MIST_HANDLER_ID",
    "ENSHROUDING_MIST_NAME",
    "ENSHROUDING_MIST_OP",
    "ENSHROUDING_MIST_ORACLE_ID",
    "ENSHROUDING_MIST_POWER_BONUS",
    "ENSHROUDING_MIST_STATS_KEY",
    "ENSHROUDING_MIST_TEMPLATE_ID",
    "ENSHROUDING_MIST_TOUGHNESS_BONUS",
    "NIGHTSNARE_CAPABILITY",
    "NIGHTSNARE_CHOOSE_NONLAND_HANDLER_ID",
    "NIGHTSNARE_CHOOSE_NONLAND_OP",
    "NIGHTSNARE_EVENT",
    "NIGHTSNARE_FALLBACK_DISCARD_COUNT",
    "NIGHTSNARE_NAME",
    "NIGHTSNARE_OPPONENT_DISCARD_TWO_HANDLER_ID",
    "NIGHTSNARE_OPPONENT_DISCARD_TWO_OP",
    "NIGHTSNARE_ORACLE_ID",
    "NIGHTSNARE_STATS_KEY",
    "NIGHTSNARE_TARGET_HANDLER_ID",
    "NIGHTSNARE_TARGET_OP",
    "NIGHTSNARE_TEMPLATE_ID",
    "EnshroudingMistIntent",
    "NightsnareIntent",
    "execute_damage_shield_renown_and_hand_discard_intent",
    "hand_card_refs",
    "is_card_renowned",
    "is_land_card",
    "is_legal_creature_target",
    "legal_creature_target_refs",
    "legal_opponent_seats",
    "nonland_hand_card_refs",
    "reveal_hand_snapshot",
]
