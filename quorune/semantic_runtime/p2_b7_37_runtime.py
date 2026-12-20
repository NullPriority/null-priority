"""Stage B runtime handlers, intents, and stack binders for P2 Batch 7
``p2-sb-337`` (``p2-b7-37``).

Cards covered:
1. Momir Vig, Simic Visionary (Legendary Creature — Elf Wizard, {3}{G}{U})
   - ``Whenever you cast a green creature spell, you may search your library
     for a creature card, reveal it, then shuffle and put that card on top.``
   - ``Whenever you cast a blue creature spell, reveal the top card of your
     library. If it's a creature card, put that card into your hand.``

2. Orzhov Pontiff (Creature — Human Cleric, {1}{W}{B})
   - ``Haunt`` (When this creature dies, exile it haunting target creature.)
   - ``When this creature enters or the creature it haunts dies, choose one —
     • Creatures you control get +1/+1 until end of turn.
     • Creatures you don't control get -1/-1 until end of turn.``
"""

from __future__ import annotations

from dataclasses import dataclass
import random
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

MOMIR_VIG_NAME = "Momir Vig, Simic Visionary"
MOMIR_VIG_GREEN_TEMPLATE_ID = "p2-b7-37-momir-vig-green-v1"
MOMIR_VIG_GREEN_OP = "p2_b7_37_momir_vig_green"
MOMIR_VIG_GREEN_HANDLER_ID = "choice.p2_b7_37.momir_vig_green.v1"
MOMIR_VIG_GREEN_CAPABILITY = "trigger.cast_spell.momir_vig_green_creature_tutor_top"
MOMIR_VIG_GREEN_EVENT = "p2.b7_37.momir_vig.green_resolved"
MOMIR_VIG_GREEN_STATS_KEY = "p2_b7_37_momir_vig_green_records"

MOMIR_VIG_BLUE_TEMPLATE_ID = "p2-b7-37-momir-vig-blue-v1"
MOMIR_VIG_BLUE_OP = "p2_b7_37_momir_vig_blue"
MOMIR_VIG_BLUE_HANDLER_ID = "choice.p2_b7_37.momir_vig_blue.v1"
MOMIR_VIG_BLUE_CAPABILITY = "trigger.cast_spell.momir_vig_blue_creature_reveal_draw"
MOMIR_VIG_BLUE_EVENT = "p2.b7_37.momir_vig.blue_resolved"
MOMIR_VIG_BLUE_STATS_KEY = "p2_b7_37_momir_vig_blue_records"

ORZHOV_PONTIFF_NAME = "Orzhov Pontiff"
ORZHOV_PONTIFF_HAUNT_TEMPLATE_ID = "p2-b7-37-orzhov-pontiff-haunt-v1"
ORZHOV_PONTIFF_HAUNT_OP = "p2_b7_37_orzhov_pontiff_haunt"
ORZHOV_PONTIFF_HAUNT_HANDLER_ID = "choice.p2_b7_37.orzhov_pontiff_haunt.v1"
ORZHOV_PONTIFF_HAUNT_CAPABILITY = "trigger.dies.orzhov_pontiff_haunt_exile"
ORZHOV_PONTIFF_HAUNT_EVENT = "p2.b7_37.orzhov_pontiff.haunt_resolved"
ORZHOV_PONTIFF_HAUNT_STATS_KEY = "p2_b7_37_orzhov_pontiff_haunt_links"

ORZHOV_PONTIFF_MODAL_TEMPLATE_ID = "p2-b7-37-orzhov-pontiff-modal-v1"
ORZHOV_PONTIFF_MODAL_OP = "p2_b7_37_orzhov_pontiff_modal"
ORZHOV_PONTIFF_MODAL_HANDLER_ID = "choice.p2_b7_37.orzhov_pontiff_modal.v1"
ORZHOV_PONTIFF_MODAL_CAPABILITY = (
    "trigger.etb_or_haunted_dies.orzhov_pontiff_modal_anthem_or_debuff"
)
ORZHOV_PONTIFF_MODAL_EVENT = "p2.b7_37.orzhov_pontiff.modal_resolved"
ORZHOV_PONTIFF_MODAL_STATS_KEY = "p2_b7_37_orzhov_pontiff_modal_records"
ORZHOV_PONTIFF_MODE_PUMP_OWN = "pump_own"
ORZHOV_PONTIFF_MODE_DEBUFF_OTHERS = "debuff_others"

P2_B7_37_OPS: frozenset[str] = frozenset(
    {
        MOMIR_VIG_GREEN_OP,
        MOMIR_VIG_BLUE_OP,
        ORZHOV_PONTIFF_HAUNT_OP,
        ORZHOV_PONTIFF_MODAL_OP,
    }
)


# ---------------------------------------------------------------------------
# Generic helpers
# ---------------------------------------------------------------------------

def _resolve_state(host_or_query: Any) -> Any:
    return getattr(host_or_query, "state", host_or_query)


def _current_turn_sequence(host_or_query: Any) -> int:
    state = _resolve_state(host_or_query)
    val = getattr(state, "turn_sequence", None)
    if isinstance(val, int) and not isinstance(val, bool):
        return val
    return 0


def _ensure_stats_list(pstate: Any, key: str) -> list[dict[str, Any]]:
    stats = getattr(pstate, "stats", None)
    if not isinstance(stats, dict):
        stats = {}
        pstate.stats = stats
    existing = stats.get(key)
    if not isinstance(existing, list):
        existing = []
        stats[key] = existing
    return existing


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


def _card_by_ref(host_or_query: Any, ref: str) -> Any | None:
    if not ref:
        return None
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    if ref in cards:
        return cards[ref]
    for card in cards.values():
        if str(getattr(card, "ref", "")) == ref:
            return card
    return None


def _card_by_oid(host_or_query: Any, oid: str) -> Any | None:
    if not oid:
        return None
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    return cards.get(oid)


def _card_db_entry(host_or_query: Any, card: Any) -> Any | None:
    if card is None:
        return None
    oracle_id = getattr(card, "oracle_id", None)
    card_db = getattr(host_or_query, "card_db", None)
    if oracle_id and card_db is not None:
        by_oid = getattr(card_db, "by_oracle_id", None)
        if callable(by_oid):
            try:
                return by_oid(oracle_id)
            except Exception:
                return None
    return None


def _card_type_line(host_or_query: Any, card: Any) -> str:
    if card is None:
        return ""
    annotations = getattr(card, "annotations", None) or {}
    if isinstance(annotations, Mapping):
        ann_tl = annotations.get("type_line")
        if isinstance(ann_tl, str) and ann_tl.strip():
            return ann_tl
    entry = _card_db_entry(host_or_query, card)
    tl = getattr(entry, "type_line", None)
    if isinstance(tl, str) and tl.strip():
        return tl
    return ""


def _card_colors(host_or_query: Any, card: Any) -> frozenset[str]:
    if card is None:
        return frozenset()
    colors: set[str] = set()
    annotations = getattr(card, "annotations", None) or {}
    if isinstance(annotations, Mapping):
        ann_colors = annotations.get("colors")
        if isinstance(ann_colors, (list, tuple, set, frozenset)):
            for c in ann_colors:
                if isinstance(c, str) and c.strip():
                    colors.add(c.strip().upper())
            if colors:
                return frozenset(colors)
    entry = _card_db_entry(host_or_query, card)
    if entry is not None:
        entry_colors = getattr(entry, "colors", None)
        if isinstance(entry_colors, (list, tuple, set, frozenset)):
            for c in entry_colors:
                if isinstance(c, str) and c.strip():
                    colors.add(c.strip().upper())
            if colors:
                return frozenset(colors)
        mana_cost = str(getattr(entry, "mana_cost", "") or "")
        for sym in ("W", "U", "B", "R", "G"):
            if f"{{{sym}" in mana_cost or f"/{sym}}}" in mana_cost:
                colors.add(sym)
    return frozenset(colors)


def _is_creature_card(host_or_query: Any, card: Any) -> bool:
    tl = _card_type_line(host_or_query, card)
    if not tl:
        return False
    types, _subtypes, _supertypes = type_parts(tl)
    return "creature" in types


def is_green_creature_spell(host_or_query: Any, card: Any) -> bool:
    return _is_creature_card(host_or_query, card) and "G" in _card_colors(host_or_query, card)


def is_blue_creature_spell(host_or_query: Any, card: Any) -> bool:
    return _is_creature_card(host_or_query, card) and "U" in _card_colors(host_or_query, card)


def _library_creature_refs(host_or_query: Any, controller: str) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    pstate = (getattr(state, "players", None) or {}).get(controller)
    if pstate is None:
        return ()
    library = (getattr(pstate, "zones", None) or {}).get("library") or []
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for oid in library:
        card = cards.get(oid)
        if card is not None and _is_creature_card(host_or_query, card):
            refs.append(str(getattr(card, "ref", oid)))
    return tuple(refs)


def _battlefield_creature_cards(host_or_query: Any) -> list[Any]:
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    result: list[Any] = []
    for card in cards.values():
        if str(getattr(card, "zone", "") or "") != "battlefield":
            continue
        if _is_creature_card(host_or_query, card):
            result.append(card)
    return result


def _battlefield_creature_refs(host_or_query: Any) -> tuple[str, ...]:
    return tuple(
        str(getattr(card, "ref", card.object_id))
        for card in _battlefield_creature_cards(host_or_query)
    )


def _resolve_target_ref(effect: Mapping[str, Any], item: Any) -> str:
    for key in ("target_ref", "haunted_ref", "target"):
        raw = effect.get(key)
        if isinstance(raw, str) and raw.strip():
            return raw.strip()
    targets = effect.get("targets")
    if isinstance(targets, (list, tuple)) and targets:
        first = targets[0]
        if isinstance(first, str) and first.strip():
            return first.strip()
        if isinstance(first, Mapping):
            for key in ("ref", "target_ref", "object_id"):
                val = first.get(key)
                if isinstance(val, str) and val.strip():
                    return val.strip()
    context = getattr(item, "context", None)
    if isinstance(context, Mapping):
        for key in ("target_ref", "haunted_ref", "target"):
            raw = context.get(key)
            if isinstance(raw, str) and raw.strip():
                return raw.strip()
        ctx_targets = context.get("targets")
        if isinstance(ctx_targets, (list, tuple)) and ctx_targets:
            first = ctx_targets[0]
            if isinstance(first, str) and first.strip():
                return first.strip()
    return ""


def _resolve_spell_ref(effect: Mapping[str, Any], item: Any) -> str:
    for key in ("spell_ref", "cast_spell_ref", "triggering_spell_ref"):
        raw = effect.get(key)
        if isinstance(raw, str) and raw.strip():
            return raw.strip()
    context = getattr(item, "context", None)
    if isinstance(context, Mapping):
        for key in ("spell_ref", "cast_spell_ref", "triggering_spell_ref"):
            raw = context.get(key)
            if isinstance(raw, str) and raw.strip():
                return raw.strip()
    return ""


def _resolve_pontiff_mode(effect: Mapping[str, Any], item: Any) -> str | None:
    sources: list[Any] = [effect]
    context = getattr(item, "context", None)
    if isinstance(context, Mapping):
        sources.append(context)
    for src in sources:
        raw = src.get("mode")
        if isinstance(raw, str):
            norm = raw.strip().lower()
            if norm in (ORZHOV_PONTIFF_MODE_PUMP_OWN, "pump", "plus", "0", "mode_0"):
                return ORZHOV_PONTIFF_MODE_PUMP_OWN
            if norm in (ORZHOV_PONTIFF_MODE_DEBUFF_OTHERS, "debuff", "minus", "1", "mode_1"):
                return ORZHOV_PONTIFF_MODE_DEBUFF_OTHERS
        if isinstance(raw, int) and not isinstance(raw, bool):
            if raw == 0:
                return ORZHOV_PONTIFF_MODE_PUMP_OWN
            if raw == 1:
                return ORZHOV_PONTIFF_MODE_DEBUFF_OTHERS
    return None


def _move_card_to_zone(
    sink: Any,
    card: Any,
    dest_zone: str,
    *,
    owner_seat: str,
    exiling_controller: str | None = None,
) -> None:
    oid = str(getattr(card, "object_id", "") or "")
    if callable(getattr(sink, "active_seats", None)) and callable(getattr(sink, "move_card", None)):
        from ..zone_transitions import ZoneTransitionOwner

        if dest_zone == "exile" and exiling_controller is not None:
            ZoneTransitionOwner(sink).move_card(
                oid,
                dest_zone,
                controller=owner_seat,
                exiling_controller=exiling_controller,
            )
        else:
            ZoneTransitionOwner(sink).move_card(oid, dest_zone, controller=owner_seat)
        return
    if callable(getattr(sink, "move_card", None)):
        sink.move_card(oid, dest_zone, controller=owner_seat)
        return
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    old_zone = str(getattr(card, "zone", "") or "")
    old_owner = str(getattr(card, "owner", "") or owner_seat)
    old_pstate = players.get(old_owner)
    if old_pstate is not None and old_zone:
        old_list = (getattr(old_pstate, "zones", None) or {}).get(old_zone)
        if isinstance(old_list, list) and oid in old_list:
            old_list.remove(oid)
    dest_pstate = players.get(owner_seat)
    if dest_pstate is not None:
        dest_zones = getattr(dest_pstate, "zones", None)
        if isinstance(dest_zones, dict):
            dest_list = dest_zones.setdefault(dest_zone, [])
            if oid not in dest_list:
                dest_list.append(oid)
    card.zone = dest_zone


def _shuffle_library(sink: Any, library: list[str], *, seed_tag: str) -> None:
    if len(library) <= 1:
        return
    rng = getattr(sink, "rng", None)
    if isinstance(rng, random.Random):
        rng.shuffle(library)
        return
    random.Random(seed_tag).shuffle(library)


def _apply_eot_pt_mod(
    card: Any,
    *,
    power_delta: int,
    toughness_delta: int,
    source_ref: str,
    source_tag: str,
    turn_sequence: int,
) -> None:
    anns = getattr(card, "annotations", None)
    if not isinstance(anns, dict):
        anns = dict(anns) if isinstance(anns, Mapping) else {}
        card.annotations = anns
    anns["power_mod"] = int(anns.get("power_mod", 0) or 0) + power_delta
    anns["toughness_mod"] = int(anns.get("toughness_mod", 0) or 0) + toughness_delta
    temp_mods = anns.get("temporary_modifiers")
    if not isinstance(temp_mods, list):
        temp_mods = []
        anns["temporary_modifiers"] = temp_mods
    temp_mods.append(
        {
            "source_ref": source_ref,
            "power_delta": power_delta,
            "toughness_delta": toughness_delta,
            "duration": "until_end_of_turn",
            "source_tag": source_tag,
            "turn_sequence": turn_sequence,
        }
    )


def get_haunted_creature_ref(host_or_query: Any, controller: str, pontiff_ref: str) -> str | None:
    """Return the creature ref currently haunted by ``pontiff_ref``, if any."""
    state = _resolve_state(host_or_query)
    pstate = (getattr(state, "players", None) or {}).get(controller)
    if pstate is None:
        return None
    stats = getattr(pstate, "stats", None) or {}
    links = stats.get(ORZHOV_PONTIFF_HAUNT_STATS_KEY) or []
    for rec in reversed(links):
        if isinstance(rec, Mapping) and rec.get("source_ref") == pontiff_ref:
            ref = rec.get("haunted_ref")
            if isinstance(ref, str) and ref:
                return ref
    return None


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class MomirVigGreenTutorIntent:
    controller: str
    source_ref: str
    source_object_id: str
    spell_ref: str
    searched: bool
    selected_ref: str = ""


@dataclass(frozen=True, slots=True)
class MomirVigBlueRevealIntent:
    controller: str
    source_ref: str
    source_object_id: str
    spell_ref: str


@dataclass(frozen=True, slots=True)
class OrzhovPontiffHauntIntent:
    controller: str
    source_ref: str
    source_object_id: str
    target_ref: str


@dataclass(frozen=True, slots=True)
class OrzhovPontiffModalIntent:
    controller: str
    source_ref: str
    source_object_id: str
    mode: str
    trigger_reason: str = ""


P2_B7_37_INTENT_TYPES = (
    MomirVigGreenTutorIntent,
    MomirVigBlueRevealIntent,
    OrzhovPontiffHauntIntent,
    OrzhovPontiffModalIntent,
)


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def _execute_momir_vig_green_tutor(
    sink: Any,
    intent: MomirVigGreenTutorIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    pstate = (getattr(state, "players", None) or {}).get(intent.controller)
    if pstate is None:
        raise SemanticNodeError(f"Unknown controller seat '{intent.controller}'")

    zones = getattr(pstate, "zones", None)
    if not isinstance(zones, dict):
        zones = {}
        pstate.zones = zones
    library = zones.setdefault("library", [])

    found_ref = ""
    revealed_refs: list[str] = []
    shuffled = False
    placed_on_top = False

    if intent.searched:
        chosen_card = None
        if intent.selected_ref:
            candidate = _card_by_ref(sink, intent.selected_ref) or _card_by_oid(sink, intent.selected_ref)
            if (
                candidate is not None
                and str(candidate.object_id) in library
                and _is_creature_card(sink, candidate)
            ):
                chosen_card = candidate
        if chosen_card is not None:
            chosen_oid = str(chosen_card.object_id)
            found_ref = str(getattr(chosen_card, "ref", chosen_oid))
            revealed_refs.append(found_ref)
            library.remove(chosen_oid)
        _shuffle_library(
            sink,
            library,
            seed_tag=f"p2_b7_37:momir_green:{intent.controller}:{intent.source_ref}:{len(library)}:{_current_turn_sequence(sink)}",
        )
        shuffled = True
        if chosen_card is not None:
            # Top of library is index -1.
            library.append(str(chosen_card.object_id))
            chosen_card.zone = "library"
            placed_on_top = True

    details: dict[str, Any] = {
        "card_name": MOMIR_VIG_NAME,
        "controller": intent.controller,
        "source_ref": intent.source_ref,
        "source_object_id": intent.source_object_id,
        "spell_ref": intent.spell_ref,
        "searched": intent.searched,
        "found_ref": found_ref,
        "revealed_refs": revealed_refs,
        "shuffled": shuffled,
        "placed_on_top": placed_on_top,
    }
    _ensure_stats_list(pstate, MOMIR_VIG_GREEN_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        MOMIR_VIG_GREEN_EVENT,
        f"{MOMIR_VIG_NAME} (green): searched={intent.searched}, found={found_ref or 'none'}, shuffled={shuffled}",
        details,
    )
    return intent.controller, details


def _execute_momir_vig_blue_reveal(
    sink: Any,
    intent: MomirVigBlueRevealIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    pstate = (getattr(state, "players", None) or {}).get(intent.controller)
    if pstate is None:
        raise SemanticNodeError(f"Unknown controller seat '{intent.controller}'")

    zones = getattr(pstate, "zones", None)
    if not isinstance(zones, dict):
        zones = {}
        pstate.zones = zones
    library = zones.setdefault("library", [])
    hand = zones.setdefault("hand", [])

    if not library:
        details: dict[str, Any] = {
            "card_name": MOMIR_VIG_NAME,
            "controller": intent.controller,
            "source_ref": intent.source_ref,
            "source_object_id": intent.source_object_id,
            "spell_ref": intent.spell_ref,
            "empty_library": True,
            "revealed_ref": "",
            "is_creature": False,
            "moved_to_hand": False,
        }
        _ensure_stats_list(pstate, MOMIR_VIG_BLUE_STATS_KEY).append(dict(details))
        _log_event(
            sink,
            intent.controller,
            MOMIR_VIG_BLUE_EVENT,
            f"{MOMIR_VIG_NAME} (blue): library is empty",
            details,
        )
        return intent.controller, details

    top_oid = str(library[-1])
    top_card = _card_by_oid(sink, top_oid)
    revealed_ref = str(getattr(top_card, "ref", top_oid)) if top_card is not None else top_oid
    is_creature = top_card is not None and _is_creature_card(sink, top_card)
    moved_to_hand = False

    if is_creature and top_card is not None:
        _move_card_to_zone(sink, top_card, "hand", owner_seat=intent.controller)
        if top_oid in library:
            library.remove(top_oid)
        if top_oid not in hand:
            hand.append(top_oid)
        top_card.zone = "hand"
        moved_to_hand = True

    details = {
        "card_name": MOMIR_VIG_NAME,
        "controller": intent.controller,
        "source_ref": intent.source_ref,
        "source_object_id": intent.source_object_id,
        "spell_ref": intent.spell_ref,
        "empty_library": False,
        "revealed_ref": revealed_ref,
        "is_creature": is_creature,
        "moved_to_hand": moved_to_hand,
    }
    _ensure_stats_list(pstate, MOMIR_VIG_BLUE_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        MOMIR_VIG_BLUE_EVENT,
        f"{MOMIR_VIG_NAME} (blue): revealed {revealed_ref}, is_creature={is_creature}, moved_to_hand={moved_to_hand}",
        details,
    )
    return intent.controller, details


def _execute_orzhov_pontiff_haunt(
    sink: Any,
    intent: OrzhovPontiffHauntIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    pstate = (getattr(state, "players", None) or {}).get(intent.controller)
    if pstate is None:
        raise SemanticNodeError(f"Unknown controller seat '{intent.controller}'")

    target = _card_by_ref(sink, intent.target_ref) or _card_by_oid(sink, intent.target_ref)
    if (
        target is None
        or str(getattr(target, "zone", "") or "") != "battlefield"
        or not _is_creature_card(sink, target)
    ):
        details: dict[str, Any] = {
            "card_name": ORZHOV_PONTIFF_NAME,
            "controller": intent.controller,
            "source_ref": intent.source_ref,
            "source_object_id": intent.source_object_id,
            "haunted_ref": intent.target_ref,
            "fizzled": True,
            "exiled": False,
        }
        _ensure_stats_list(pstate, ORZHOV_PONTIFF_HAUNT_STATS_KEY).append(dict(details))
        _log_event(
            sink,
            intent.controller,
            ORZHOV_PONTIFF_HAUNT_EVENT,
            f"{ORZHOV_PONTIFF_NAME}: haunt target '{intent.target_ref}' illegal on resolution (fizzled)",
            details,
        )
        return intent.controller, details

    source_card = _card_by_oid(sink, intent.source_object_id) or _card_by_ref(sink, intent.source_ref)
    exiled = False
    if source_card is not None:
        owner = str(getattr(source_card, "owner", None) or intent.controller)
        _move_card_to_zone(
            sink,
            source_card,
            "exile",
            owner_seat=owner,
            exiling_controller=intent.controller,
        )
        src_anns = getattr(source_card, "annotations", None)
        if not isinstance(src_anns, dict):
            src_anns = dict(src_anns) if isinstance(src_anns, Mapping) else {}
            source_card.annotations = src_anns
        src_anns["haunting_ref"] = str(getattr(target, "ref", target.object_id))
        src_anns["haunting_object_id"] = str(target.object_id)
        exiled = True

    tgt_anns = getattr(target, "annotations", None)
    if not isinstance(tgt_anns, dict):
        tgt_anns = dict(tgt_anns) if isinstance(tgt_anns, Mapping) else {}
        target.annotations = tgt_anns
    haunted_by = tgt_anns.get("haunted_by_refs")
    if not isinstance(haunted_by, list):
        haunted_by = []
        tgt_anns["haunted_by_refs"] = haunted_by
    if intent.source_ref not in haunted_by:
        haunted_by.append(intent.source_ref)

    details = {
        "card_name": ORZHOV_PONTIFF_NAME,
        "controller": intent.controller,
        "source_ref": intent.source_ref,
        "source_object_id": intent.source_object_id,
        "haunted_ref": str(getattr(target, "ref", target.object_id)),
        "haunted_object_id": str(target.object_id),
        "fizzled": False,
        "exiled": exiled,
    }
    _ensure_stats_list(pstate, ORZHOV_PONTIFF_HAUNT_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        ORZHOV_PONTIFF_HAUNT_EVENT,
        f"{ORZHOV_PONTIFF_NAME}: exiled haunting {details['haunted_ref']}",
        details,
    )
    return intent.controller, details


def _execute_orzhov_pontiff_modal(
    sink: Any,
    intent: OrzhovPontiffModalIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    pstate = (getattr(state, "players", None) or {}).get(intent.controller)
    if pstate is None:
        raise SemanticNodeError(f"Unknown controller seat '{intent.controller}'")

    if intent.mode not in (ORZHOV_PONTIFF_MODE_PUMP_OWN, ORZHOV_PONTIFF_MODE_DEBUFF_OTHERS):
        raise SemanticNodeError(f"Invalid Orzhov Pontiff mode '{intent.mode}'")

    turn_seq = _current_turn_sequence(sink)
    affected_refs: list[str] = []
    if intent.mode == ORZHOV_PONTIFF_MODE_PUMP_OWN:
        delta = 1
        for creature in _battlefield_creature_cards(sink):
            if str(getattr(creature, "controller", "") or "") == intent.controller:
                _apply_eot_pt_mod(
                    creature,
                    power_delta=1,
                    toughness_delta=1,
                    source_ref=intent.source_ref,
                    source_tag=ORZHOV_PONTIFF_MODAL_TEMPLATE_ID,
                    turn_sequence=turn_seq,
                )
                affected_refs.append(str(getattr(creature, "ref", creature.object_id)))
    else:
        delta = -1
        for creature in _battlefield_creature_cards(sink):
            if str(getattr(creature, "controller", "") or "") != intent.controller:
                _apply_eot_pt_mod(
                    creature,
                    power_delta=-1,
                    toughness_delta=-1,
                    source_ref=intent.source_ref,
                    source_tag=ORZHOV_PONTIFF_MODAL_TEMPLATE_ID,
                    turn_sequence=turn_seq,
                )
                affected_refs.append(str(getattr(creature, "ref", creature.object_id)))

    details: dict[str, Any] = {
        "card_name": ORZHOV_PONTIFF_NAME,
        "controller": intent.controller,
        "source_ref": intent.source_ref,
        "source_object_id": intent.source_object_id,
        "mode": intent.mode,
        "trigger_reason": intent.trigger_reason,
        "power_delta": delta,
        "toughness_delta": delta,
        "affected_refs": affected_refs,
        "turn_sequence": turn_seq,
    }
    _ensure_stats_list(pstate, ORZHOV_PONTIFF_MODAL_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        ORZHOV_PONTIFF_MODAL_EVENT,
        f"{ORZHOV_PONTIFF_NAME}: mode={intent.mode}, {delta:+d}/{delta:+d} to {len(affected_refs)} creature(s)",
        details,
    )
    return intent.controller, details


def execute_p2_b7_37_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, MomirVigGreenTutorIntent):
        return _execute_momir_vig_green_tutor(sink, intent)
    if isinstance(intent, MomirVigBlueRevealIntent):
        return _execute_momir_vig_blue_reveal(sink, intent)
    if isinstance(intent, OrzhovPontiffHauntIntent):
        return _execute_orzhov_pontiff_haunt(sink, intent)
    if isinstance(intent, OrzhovPontiffModalIntent):
        return _execute_orzhov_pontiff_modal(sink, intent)
    raise TypeError(f"Unsupported p2_b7_37 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b7_37_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B7_37_OPS:
        return None
    controller = str(raw_effect.get("controller") or getattr(item, "controller", "") or "")
    if not controller:
        raise SemanticNodeError(f"Missing controller for {op}")
    source_ref = str(raw_effect.get("source_ref") or getattr(item, "ref", "") or "")
    source_object_id = str(
        raw_effect.get("source_object_id")
        or getattr(item, "source_object_id", "")
        or ""
    )
    bound = dict(raw_effect)
    bound["controller"] = controller
    bound["source_ref"] = source_ref
    if source_object_id:
        bound["source_object_id"] = source_object_id

    if op in (MOMIR_VIG_GREEN_OP, MOMIR_VIG_BLUE_OP):
        spell_ref = _resolve_spell_ref(raw_effect, item)
        if spell_ref:
            bound["spell_ref"] = spell_ref
    elif op == ORZHOV_PONTIFF_HAUNT_OP:
        target_ref = _resolve_target_ref(raw_effect, item)
        if target_ref:
            bound["target_ref"] = target_ref
    elif op == ORZHOV_PONTIFF_MODAL_OP:
        mode = _resolve_pontiff_mode(raw_effect, item)
        if mode is not None:
            bound["mode"] = mode
    return bound
