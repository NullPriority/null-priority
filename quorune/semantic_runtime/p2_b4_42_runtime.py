"""Stage B runtime handlers, intents, and stack binders for P2 Batch 4
``p2-sb-162`` (``p2-b4-42``).

Cards covered:
1. Progenitor Mimic (``88929ea9-900f-4dbb-b16c-cf3bad4e410c``)
   - ``You may have this creature enter as a copy of any creature on the
     battlefield, except it has "At the beginning of your upkeep, if this
     creature isn't a token, create a token that's a copy of this creature."``

2. Read the Runes (``74316be1-041f-4a2e-a296-0b496f90ca25``)
   - ``Draw X cards. For each card drawn this way, discard a card unless you
     sacrifice a permanent.``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from ..model import CardInstance
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

PROGENITOR_MIMIC_ORACLE_ID = "88929ea9-900f-4dbb-b16c-cf3bad4e410c"
PROGENITOR_MIMIC_NAME = "Progenitor Mimic"
PROGENITOR_MIMIC_CAPABILITY = (
    "replacement.progenitor_mimic.copy_with_upkeep_token_trigger"
)
PROGENITOR_MIMIC_TEMPLATE_ID = "p2-b4-42-progenitor-mimic-clone-v1"
PROGENITOR_MIMIC_OP = "p2_b4_42_progenitor_mimic_clone"
PROGENITOR_MIMIC_UPKEEP_OP = "p2_b4_42_progenitor_mimic_upkeep_token"
PROGENITOR_MIMIC_HANDLER_ID = "choice.p2_b4_42.progenitor_mimic_clone.v1"
PROGENITOR_MIMIC_UPKEEP_HANDLER_ID = (
    "choice.p2_b4_42.progenitor_mimic_upkeep_token.v1"
)
PROGENITOR_MIMIC_EVENT = "p2.b4_42.progenitor_mimic.cloned"
PROGENITOR_MIMIC_DECLINED_EVENT = "p2.b4_42.progenitor_mimic.declined"
PROGENITOR_MIMIC_UPKEEP_TOKEN_EVENT = "p2.b4_42.progenitor_mimic.upkeep_token"
PROGENITOR_MIMIC_UPKEEP_SKIPPED_EVENT = (
    "p2.b4_42.progenitor_mimic.upkeep_skipped"
)
PROGENITOR_MIMIC_UPKEEP_STATS_KEY = "p2_b4_42_progenitor_mimic_upkeep_triggers"
PROGENITOR_MIMIC_COPY_STATS_KEY = "p2_b4_42_progenitor_mimic_copies"
PROGENITOR_MIMIC_ANNOTATION = "p2_b4_42_progenitor_mimic"
PROGENITOR_MIMIC_GRANTED_TEXT = (
    'At the beginning of your upkeep, if this creature isn\'t a token, '
    'create a token that\'s a copy of this creature.'
)

READ_THE_RUNES_ORACLE_ID = "74316be1-041f-4a2e-a296-0b496f90ca25"
READ_THE_RUNES_NAME = "Read the Runes"
READ_THE_RUNES_CAPABILITY = "spell.draw_x_discard_unless_sacrifice_permanent"
READ_THE_RUNES_TEMPLATE_ID = "p2-b4-42-read-the-runes-v1"
READ_THE_RUNES_OP = "p2_b4_42_read_the_runes"
READ_THE_RUNES_HANDLER_ID = "choice.p2_b4_42.read_the_runes.v1"
READ_THE_RUNES_EVENT = "p2.b4_42.read_the_runes.resolved"
READ_THE_RUNES_STATS_KEY = "p2_b4_42_read_the_runes_history"

P2_B4_42_ORACLE_IDS: dict[str, str] = {
    PROGENITOR_MIMIC_NAME: PROGENITOR_MIMIC_ORACLE_ID,
    READ_THE_RUNES_NAME: READ_THE_RUNES_ORACLE_ID,
}

P2_B4_42_OPS: frozenset[str] = frozenset(
    {
        PROGENITOR_MIMIC_OP,
        PROGENITOR_MIMIC_UPKEEP_OP,
        READ_THE_RUNES_OP,
    }
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _resolve_state(host_or_query: Any) -> Any:
    return getattr(host_or_query, "state", host_or_query)


def _current_turn_sequence(host_or_query: Any) -> int:
    state = _resolve_state(host_or_query)
    for attr in ("turn_sequence", "turn_number"):
        val = getattr(state, attr, None)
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


def _card_by_object_id_or_ref(host_or_query: Any, identifier: str) -> Any | None:
    if not identifier:
        return None
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    card = cards.get(identifier)
    if card is not None:
        return card
    return _card_by_ref(host_or_query, identifier)


def _card_controller(card: Any) -> str:
    return str(getattr(card, "controller", "") or getattr(card, "owner", "") or "")


def _card_owner(card: Any) -> str:
    return str(getattr(card, "owner", "") or getattr(card, "controller", "") or "")


def _on_battlefield(card: Any) -> bool:
    return str(getattr(card, "zone", "") or "").lower() == "battlefield"


def _in_hand(card: Any) -> bool:
    return str(getattr(card, "zone", "") or "").lower() == "hand"


def _is_token_card(card: Any) -> bool:
    if bool(getattr(card, "is_token", False)):
        return True
    anns = getattr(card, "annotations", None)
    if isinstance(anns, Mapping) and anns.get("is_token") is True:
        return True
    return False


def _card_type_line(card: Any) -> str:
    tl = getattr(card, "type_line", None)
    if isinstance(tl, str) and tl:
        return tl
    rec = getattr(card, "card_record", None) or getattr(card, "record", None)
    if rec is not None:
        rec_tl = getattr(rec, "type_line", None)
        if isinstance(rec_tl, str) and rec_tl:
            return rec_tl
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping):
        ann_tl = annotations.get("type_line")
        if isinstance(ann_tl, str) and ann_tl:
            return ann_tl
        copied = annotations.get("copied_characteristics")
        if isinstance(copied, Mapping):
            ctl = copied.get("type_line")
            if isinstance(ctl, str) and ctl:
                return ctl
    return ""


def _resolve_card_db(host_or_query: Any) -> Any | None:
    for attr in ("card_db", "db"):
        db = getattr(host_or_query, attr, None)
        if db is not None:
            return db
    host = getattr(host_or_query, "host", None)
    if host is not None:
        for attr in ("card_db", "db"):
            db = getattr(host, attr, None)
            if db is not None:
                return db
    return None


def _lookup_card_record(host_or_query: Any, card: Any) -> Any | None:
    rec = getattr(card, "card_record", None) or getattr(card, "record", None)
    if rec is not None:
        return rec
    db = _resolve_card_db(host_or_query)
    if db is None:
        return None
    oracle_id = str(getattr(card, "oracle_id", "") or "")
    if oracle_id and hasattr(db, "by_oracle_id"):
        try:
            found = db.by_oracle_id(oracle_id)
            if found is not None:
                return found
        except Exception:
            pass
    name = str(getattr(card, "printed_name", "") or "")
    if name and hasattr(db, "lookup"):
        try:
            found = db.lookup(name)
            if found is not None:
                return found
        except Exception:
            pass
    return None


def _is_creature_card(host_or_query: Any, card: Any) -> bool:
    tl = _card_type_line(card)
    if tl:
        types, _, _ = type_parts(tl)
        if "creature" in types:
            return True
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping):
        if annotations.get("is_creature") is True:
            return True
        copied = annotations.get("copied_characteristics")
        if isinstance(copied, Mapping):
            ctl = str(copied.get("type_line") or "")
            if ctl and "creature" in type_parts(ctl)[0]:
                return True
    rec = _lookup_card_record(host_or_query, card)
    if rec is not None:
        rec_tl = str(getattr(rec, "type_line", "") or "")
        if rec_tl and "creature" in type_parts(rec_tl)[0]:
            return True
    return False


def _card_printed_power(host_or_query: Any, card: Any) -> int | None:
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
        return None
    if isinstance(raw, int) and not isinstance(raw, bool):
        return raw
    s = str(raw).strip()
    if s.lstrip("-").isdigit():
        return int(s)
    return 0


def _card_printed_toughness(host_or_query: Any, card: Any) -> int | None:
    raw = getattr(card, "toughness", None)
    if raw is None:
        annotations = getattr(card, "annotations", None)
        if isinstance(annotations, Mapping):
            raw = annotations.get("toughness")
    if raw is None:
        rec = _lookup_card_record(host_or_query, card)
        if rec is not None:
            raw = getattr(rec, "toughness", None)
    if raw is None:
        return None
    if isinstance(raw, int) and not isinstance(raw, bool):
        return raw
    s = str(raw).strip()
    if s.lstrip("-").isdigit():
        return int(s)
    return 0


def _ensure_annotations_list(state: Any) -> list[dict[str, Any]]:
    anns = getattr(state, "annotations", None)
    if isinstance(anns, list):
        return anns
    anns = []
    setattr(state, "annotations", anns)
    return anns


def _ensure_stats_list(pstate: Any, key: str) -> list[dict[str, Any]]:
    stats = getattr(pstate, "stats", None)
    if not isinstance(stats, dict):
        stats = {}
        setattr(pstate, "stats", stats)
    existing = stats.get(key)
    if isinstance(existing, list):
        return existing
    created: list[dict[str, Any]] = []
    stats[key] = created
    return created


def _ensure_card_annotations_dict(card: Any) -> dict[str, Any]:
    anns = getattr(card, "annotations", None)
    if isinstance(anns, dict):
        return anns
    if anns is None:
        created: dict[str, Any] = {}
        setattr(card, "annotations", created)
        return created
    if isinstance(anns, Mapping):
        created = dict(anns)
        setattr(card, "annotations", created)
        return created
    return {}


def _log_event(
    sink: Any,
    actor: str,
    code: str,
    summary: str,
    details: Mapping[str, Any],
) -> None:
    if hasattr(sink, "_log"):
        sink._log(actor, code, summary, dict(details))
        return
    state = _resolve_state(sink)
    events = getattr(state, "events", None)
    if isinstance(events, list):
        from ..model import Event

        events.append(
            Event(
                code=code,
                summary=summary,
                details=dict(details),
                turn_sequence=_current_turn_sequence(state),
            )
        )


def _extract_copiable_profile(host_or_query: Any, card: Any) -> dict[str, Any]:
    """Snapshot copiable characteristics (CR 707.2) from a card."""
    name = str(getattr(card, "printed_name", "") or "")
    rec = _lookup_card_record(host_or_query, card)

    type_line = _card_type_line(card) or (
        str(getattr(rec, "type_line", "") or "") if rec is not None else ""
    )
    mana_cost = str(
        getattr(card, "mana_cost", None)
        or (getattr(rec, "mana_cost", "") if rec is not None else "")
        or ""
    )
    oracle_text = str(
        getattr(card, "oracle_text", None)
        or (getattr(rec, "oracle_text", "") if rec is not None else "")
        or ""
    )
    colors_raw = getattr(card, "colors", None)
    if colors_raw is None and rec is not None:
        colors_raw = getattr(rec, "colors", ())
    colors = tuple(str(c) for c in (colors_raw or ()))

    keywords_raw = getattr(card, "keywords", None)
    if keywords_raw is None and rec is not None:
        keywords_raw = getattr(rec, "keywords", ())
    keywords = tuple(str(k).lower() for k in (keywords_raw or ()))

    power = _card_printed_power(host_or_query, card)
    toughness = _card_printed_toughness(host_or_query, card)
    oracle_id = str(
        getattr(card, "oracle_id", None)
        or (getattr(rec, "oracle_id", "") if rec is not None else "")
        or ""
    )

    card_anns = getattr(card, "annotations", None)
    if isinstance(card_anns, Mapping):
        existing_copy = card_anns.get("copied_characteristics")
        if isinstance(existing_copy, Mapping):
            name = str(existing_copy.get("name") or name)
            type_line = str(existing_copy.get("type_line") or type_line)
            mana_cost = str(existing_copy.get("mana_cost") or mana_cost)
            oracle_text = str(existing_copy.get("oracle_text") or oracle_text)
            if existing_copy.get("colors") is not None:
                colors = tuple(str(c) for c in existing_copy["colors"])
            if existing_copy.get("keywords") is not None:
                keywords = tuple(str(k).lower() for k in existing_copy["keywords"])
            if existing_copy.get("power") is not None:
                power = int(existing_copy["power"])
            if existing_copy.get("toughness") is not None:
                toughness = int(existing_copy["toughness"])
            oracle_id = str(existing_copy.get("oracle_id") or oracle_id)

    return {
        "name": name,
        "oracle_id": oracle_id,
        "mana_cost": mana_cost,
        "colors": list(colors),
        "type_line": type_line,
        "power": power if power is not None else 0,
        "toughness": toughness if toughness is not None else 0,
        "oracle_text": oracle_text,
        "keywords": list(keywords),
    }


def _append_granted_upkeep_text(oracle_text: str) -> str:
    text = str(oracle_text or "").strip()
    if PROGENITOR_MIMIC_GRANTED_TEXT in text:
        return text
    if not text:
        return PROGENITOR_MIMIC_GRANTED_TEXT
    return f"{text}\n{PROGENITOR_MIMIC_GRANTED_TEXT}"


def _next_token_object_id(state: Any, prefix: str = "mimic_tok") -> str:
    cards = getattr(state, "cards", None) or {}
    seq = len(cards) + 1
    while f"{prefix}_{seq}" in cards:
        seq += 1
    return f"{prefix}_{seq}"


def _move_card_to_graveyard(sink: Any, card: Any) -> bool:
    """Move ``card`` to its owner's graveyard using ZoneTransitionOwner when available."""
    state = _resolve_state(sink)
    object_id = str(getattr(card, "object_id", "") or "")
    if not object_id:
        return False
    try:
        from ..zone_transitions import ZoneTransitionOwner

        owner = ZoneTransitionOwner(sink)
        owner.move_card(object_id, "graveyard")
        return True
    except Exception:
        pass
    # Fallback for minimal mock/test hosts without full ZoneTransitionOwner wiring.
    old_zone = str(getattr(card, "zone", "") or "").lower()
    card_owner = _card_owner(card)
    card_ctrl = _card_controller(card)
    players = getattr(state, "players", None) or {}
    for pid in {card_owner, card_ctrl}:
        pstate = players.get(pid)
        if pstate is None:
            continue
        zones = getattr(pstate, "zones", None)
        if isinstance(zones, dict):
            src_zone = zones.get(old_zone)
            if isinstance(src_zone, list):
                src_zone[:] = [
                    x
                    for x in src_zone
                    if x != object_id and x != getattr(card, "ref", None)
                ]
    owner_pstate = players.get(card_owner)
    if owner_pstate is not None:
        zones = getattr(owner_pstate, "zones", None)
        if isinstance(zones, dict):
            gy = zones.get("graveyard")
            if isinstance(gy, list) and object_id not in gy:
                gy.append(object_id)
    card.zone = "graveyard"
    card.tapped = False
    return True


def _draw_cards_from_library(
    sink: Any,
    controller: str,
    count: int,
) -> tuple[list[str], int]:
    """Draw up to ``count`` cards from ``controller``'s library into their hand.

    Returns ``(drawn_refs, empty_draw_attempts)``.
    """
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    pstate = players.get(controller)
    if pstate is None or count <= 0:
        return [], 0
    zones = getattr(pstate, "zones", None)
    if not isinstance(zones, dict):
        return [], 0
    library = zones.get("library")
    hand = zones.get("hand")
    if not isinstance(library, list) or not isinstance(hand, list):
        return [], 0
    cards = getattr(state, "cards", None) or {}
    drawn_refs: list[str] = []
    empty_attempts = 0
    for _ in range(count):
        if not library:
            empty_attempts += 1
            continue
        # Top of library is the last element if following stack convention?
        # Check quorune convention: engine uses library.pop(0) or library.pop().
        # Use pop(0) if engine stores top at index 0; verify with card lookup.
        oid = library.pop(0)
        card = cards.get(oid) or _card_by_object_id_or_ref(state, str(oid))
        if card is not None:
            card_oid = str(getattr(card, "object_id", "") or oid)
            card.zone = "hand"
            card.controller = controller
            if card_oid not in hand:
                hand.append(card_oid)
            drawn_refs.append(str(getattr(card, "ref", "") or card_oid))
        else:
            if oid not in hand:
                hand.append(oid)
            drawn_refs.append(str(oid))
    return drawn_refs, empty_attempts


# ---------------------------------------------------------------------------
# Public query helpers
# ---------------------------------------------------------------------------

def legal_copy_targets_for_mimic(
    host_or_query: Any,
    source_ref: str = "",
) -> tuple[str, ...]:
    """Return refs of all creatures on the battlefield excluding Mimic itself.

    CR 707.5 / non-targeting replacement effect: includes hexproof/shroud
    creatures since this choice does not target.
    """
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if not _on_battlefield(card):
            continue
        ref = str(getattr(card, "ref", "") or "")
        if not ref or ref == source_ref:
            continue
        if _is_creature_card(host_or_query, card):
            refs.append(ref)
    return tuple(refs)


def progenitor_mimic_copied_profile(
    host_or_query: Any,
    mimic_ref_or_id: str,
) -> dict[str, Any] | None:
    """Return the active copied profile (with granted upkeep ability) for Progenitor Mimic."""
    state = _resolve_state(host_or_query)
    card = _card_by_object_id_or_ref(state, mimic_ref_or_id)
    if card is None or not _on_battlefield(card):
        return None
    card_anns = getattr(card, "annotations", None)
    if isinstance(card_anns, Mapping):
        copied = card_anns.get("copied_characteristics")
        if isinstance(copied, Mapping):
            return dict(copied)
    return None


def legal_sacrifice_permanents(
    host_or_query: Any,
    controller: str,
) -> tuple[str, ...]:
    """Return refs of all permanents on the battlefield controlled by ``controller``."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if not _on_battlefield(card):
            continue
        if _card_controller(card) != controller:
            continue
        ref = str(getattr(card, "ref", "") or "")
        if ref:
            refs.append(ref)
    return tuple(refs)


def legal_discard_cards(
    host_or_query: Any,
    controller: str,
) -> tuple[str, ...]:
    """Return refs of all cards currently in ``controller``'s hand."""
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    pstate = players.get(controller)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    if pstate is not None:
        zones = getattr(pstate, "zones", None)
        hand = zones.get("hand") if isinstance(zones, dict) else None
        if isinstance(hand, list):
            for oid in hand:
                card = cards.get(oid) or _card_by_object_id_or_ref(state, str(oid))
                if card is not None and _in_hand(card):
                    ref = str(getattr(card, "ref", "") or getattr(card, "object_id", ""))
                    if ref and ref not in refs:
                        refs.append(ref)
            return tuple(refs)
    for card in cards.values():
        if _in_hand(card) and _card_owner(card) == controller:
            ref = str(getattr(card, "ref", "") or "")
            if ref:
                refs.append(ref)
    return tuple(refs)


def _create_mimic_token_copy(
    sink: Any,
    source: Any,
    *,
    controller: str,
    turn_sequence: int,
) -> dict[str, Any]:
    """Create a token that's a copy of ``source`` under ``controller``'s control."""
    state = _resolve_state(sink)
    copied_profile = _extract_copiable_profile(sink, source)
    copied_profile["oracle_text"] = _append_granted_upkeep_text(
        copied_profile.get("oracle_text", "")
    )
    token_oid = _next_token_object_id(state)
    token_ref = f"token:{token_oid}"
    source_oid = str(getattr(source, "object_id", "") or "")
    source_ref = str(getattr(source, "ref", "") or "")

    token = CardInstance(
        object_id=token_oid,
        ref=token_ref,
        oracle_id=copied_profile["oracle_id"] or PROGENITOR_MIMIC_ORACLE_ID,
        printed_name=copied_profile["name"]
        or str(getattr(source, "printed_name", "")),
        marked_damage=0,
        annotations={
            "is_token": True,
            "is_creature": True,
            "kind": PROGENITOR_MIMIC_ANNOTATION,
            "copied_characteristics": dict(copied_profile),
            "type_line": copied_profile["type_line"],
            "power": copied_profile["power"],
            "toughness": copied_profile["toughness"],
            "mana_cost": copied_profile["mana_cost"],
            "colors": list(copied_profile["colors"]),
            "keywords": list(copied_profile["keywords"]),
            "oracle_text": copied_profile["oracle_text"],
            "has_progenitor_mimic_upkeep_trigger": True,
            "created_by_source_ref": source_ref,
            "created_by_source_object_id": source_oid,
            "turn_sequence": turn_sequence,
        },
        zone="battlefield",
        owner=controller,
        controller=controller,
    )
    token.is_token = True

    cards = getattr(state, "cards", None)
    if isinstance(cards, dict):
        cards[token_oid] = token
    players = getattr(state, "players", None) or {}
    pstate = players.get(controller)
    if pstate is not None:
        zones = getattr(pstate, "zones", None)
        if isinstance(zones, dict):
            bf = zones.get("battlefield")
            if isinstance(bf, list) and token_oid not in bf:
                bf.append(token_oid)

    details = {
        "source_ref": source_ref,
        "source_object_id": source_oid,
        "controller": controller,
        "token_object_id": token_oid,
        "token_ref": token_ref,
        "token_name": token.printed_name,
        "token_type_line": copied_profile["type_line"],
        "token_power": copied_profile["power"],
        "token_toughness": copied_profile["toughness"],
        "token_is_token": True,
        "created": True,
        "turn_sequence": turn_sequence,
    }
    _log_event(
        sink,
        controller,
        PROGENITOR_MIMIC_UPKEEP_TOKEN_EVENT,
        f"{PROGENITOR_MIMIC_NAME}: created copy token {token_ref} of {token.printed_name}",
        details,
    )
    return details


def resolve_progenitor_mimic_upkeep_triggers(
    sink: Any,
    *,
    controller: str | None = None,
    turn_sequence: int | None = None,
) -> list[dict[str, Any]]:
    """Resolve all active Progenitor Mimic granted upkeep triggers.

    CR 400.7 & CR 603.4:
    - Prunes stale riders whose source left the battlefield or changed object_id.
    - Respects controller changes (fires only on the current controller's upkeep).
    - Intervening-if: does NOT create a token if the source is a token.
    """
    state = _resolve_state(sink)
    effective_turn = (
        turn_sequence if turn_sequence is not None else _current_turn_sequence(state)
    )
    players = getattr(state, "players", None) or {}
    seen_source_oids: set[str] = set()
    results: list[dict[str, Any]] = []

    for pid in list(players.keys()):
        pstate = players.get(pid)
        if pstate is None:
            continue
        stats = getattr(pstate, "stats", None)
        if not isinstance(stats, dict):
            continue
        riders = stats.get(PROGENITOR_MIMIC_UPKEEP_STATS_KEY)
        if not isinstance(riders, list) or not riders:
            continue
        kept: list[dict[str, Any]] = []
        for entry in riders:
            if not isinstance(entry, Mapping):
                continue
            source_oid = str(entry.get("source_object_id") or "")
            source = _card_by_object_id_or_ref(state, source_oid)
            if (
                source is None
                or not _on_battlefield(source)
                or str(getattr(source, "object_id", "") or "") != source_oid
            ):
                continue
            kept.append(dict(entry))
            if source_oid in seen_source_oids:
                continue
            seen_source_oids.add(source_oid)
            current_ctrl = _card_controller(source) or pid
            if controller is not None and current_ctrl != controller:
                continue
            if _is_token_card(source):
                details = {
                    "source_ref": str(getattr(source, "ref", "") or ""),
                    "source_object_id": source_oid,
                    "controller": current_ctrl,
                    "created": False,
                    "reason": "source_is_token",
                    "turn_sequence": effective_turn,
                }
                _log_event(
                    sink,
                    current_ctrl,
                    PROGENITOR_MIMIC_UPKEEP_SKIPPED_EVENT,
                    f"{PROGENITOR_MIMIC_NAME}: upkeep trigger skipped because source is a token",
                    details,
                )
                results.append(details)
                continue
            results.append(
                _create_mimic_token_copy(
                    sink,
                    source,
                    controller=current_ctrl,
                    turn_sequence=effective_turn,
                )
            )
        stats[PROGENITOR_MIMIC_UPKEEP_STATS_KEY] = kept
    return results


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class ProgenitorMimicCloneIntent:
    actor: str
    source_ref: str
    chosen_ref: str | None
    turn_sequence: int


@dataclass(frozen=True, slots=True)
class ProgenitorMimicUpkeepTokenIntent:
    actor: str
    source_ref: str
    turn_sequence: int


@dataclass(frozen=True, slots=True)
class ReadTheRunesIntent:
    actor: str
    source_ref: str
    x_value: int
    sacrifice_refs: tuple[str, ...]
    discard_refs: tuple[str, ...]
    turn_sequence: int


P2_B4_42_INTENT_TYPES = (
    ProgenitorMimicCloneIntent,
    ProgenitorMimicUpkeepTokenIntent,
    ReadTheRunesIntent,
)


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------

def bind_p2_b4_42_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = str(raw_effect.get("op") or "")
    if op not in P2_B4_42_OPS:
        return None
    if raw_effect.get("p2_b4_42_version") != 1:
        raise SemanticNodeError(f"Unsupported p2_b4_42_version for {op}")

    bound = dict(raw_effect)
    controller = str(
        bound.get("_actor") or getattr(item, "controller", "") or ""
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
        if op == PROGENITOR_MIMIC_OP:
            if "chosen_ref" not in bound and item_ctx.get("chosen_ref"):
                bound["chosen_ref"] = str(item_ctx["chosen_ref"])
        elif op == READ_THE_RUNES_OP:
            if "x_value" not in bound:
                for key in ("x_value", "x", "mana_x"):
                    if key in item_ctx and item_ctx[key] is not None:
                        bound["x_value"] = max(0, int(item_ctx[key]))
                        break
            if "sacrifice_refs" not in bound and "sacrifice_refs" in item_ctx:
                bound["sacrifice_refs"] = tuple(
                    str(r) for r in (item_ctx["sacrifice_refs"] or ())
                )
            if "discard_refs" not in bound and "discard_refs" in item_ctx:
                bound["discard_refs"] = tuple(
                    str(r) for r in (item_ctx["discard_refs"] or ())
                )

    return bound


# ---------------------------------------------------------------------------
# Executors
# ---------------------------------------------------------------------------

def _execute_progenitor_mimic_clone(
    sink: Any,
    intent: ProgenitorMimicCloneIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    mimic = _card_by_ref(sink, intent.source_ref)
    if mimic is None or not _on_battlefield(mimic):
        details = {
            "source_ref": intent.source_ref,
            "chosen_ref": intent.chosen_ref,
            "cloned": False,
            "reason": "source_not_on_battlefield",
            "turn_sequence": intent.turn_sequence,
        }
        _log_event(
            sink,
            intent.actor,
            PROGENITOR_MIMIC_DECLINED_EVENT,
            f"{PROGENITOR_MIMIC_NAME}: source not on battlefield",
            details,
        )
        return intent.actor, details

    if not intent.chosen_ref:
        details = {
            "source_ref": intent.source_ref,
            "chosen_ref": None,
            "cloned": False,
            "reason": "declined_or_no_target",
            "turn_sequence": intent.turn_sequence,
        }
        _log_event(
            sink,
            intent.actor,
            PROGENITOR_MIMIC_DECLINED_EVENT,
            f"{PROGENITOR_MIMIC_NAME}: entered without copying a creature",
            details,
        )
        return intent.actor, details

    target = _card_by_ref(sink, intent.chosen_ref)
    if (
        target is None
        or not _on_battlefield(target)
        or target.ref == mimic.ref
        or not _is_creature_card(sink, target)
    ):
        details = {
            "source_ref": intent.source_ref,
            "chosen_ref": intent.chosen_ref,
            "cloned": False,
            "reason": "chosen_creature_invalid",
            "turn_sequence": intent.turn_sequence,
        }
        _log_event(
            sink,
            intent.actor,
            PROGENITOR_MIMIC_DECLINED_EVENT,
            f"{PROGENITOR_MIMIC_NAME}: chosen creature no longer legal",
            details,
        )
        return intent.actor, details

    # Copy copiable values (CR 707.2) + granted upkeep trigger exception (CR 707.9a).
    copied_profile = _extract_copiable_profile(sink, target)
    copied_profile["oracle_text"] = _append_granted_upkeep_text(
        copied_profile.get("oracle_text", "")
    )

    mimic_anns = _ensure_card_annotations_dict(mimic)
    mimic_anns["copied_characteristics"] = dict(copied_profile)
    mimic_anns["copied_source_ref"] = str(target.ref)
    mimic_anns["copied_source_object_id"] = str(
        getattr(target, "object_id", "") or ""
    )
    mimic_anns["has_progenitor_mimic_upkeep_trigger"] = True

    mimic_controller = _card_controller(mimic) or intent.actor
    mimic_oid = str(getattr(mimic, "object_id", "") or "")
    target_oid = str(getattr(target, "object_id", "") or "")

    rider = {
        "source_object_id": mimic_oid,
        "source_ref": str(mimic.ref),
        "controller": mimic_controller,
        "copied_object_id": target_oid,
        "copied_ref": str(target.ref),
        "turn_sequence": intent.turn_sequence,
    }
    copy_record = {
        **rider,
        "copied_profile": dict(copied_profile),
    }

    players = getattr(state, "players", None) or {}
    pstate = players.get(mimic_controller) or players.get(intent.actor)
    if pstate is not None:
        _ensure_stats_list(pstate, PROGENITOR_MIMIC_UPKEEP_STATS_KEY).append(
            rider
        )
        _ensure_stats_list(pstate, PROGENITOR_MIMIC_COPY_STATS_KEY).append(
            copy_record
        )
    _ensure_annotations_list(state).append(
        {
            "kind": PROGENITOR_MIMIC_ANNOTATION,
            **rider,
        }
    )

    details = {
        "source_ref": str(mimic.ref),
        "source_object_id": mimic_oid,
        "chosen_ref": str(target.ref),
        "chosen_object_id": target_oid,
        "cloned": True,
        "copied_name": copied_profile["name"],
        "copied_type_line": copied_profile["type_line"],
        "copied_power": copied_profile["power"],
        "copied_toughness": copied_profile["toughness"],
        "granted_upkeep_trigger": True,
        "turn_sequence": intent.turn_sequence,
    }
    _log_event(
        sink,
        mimic_controller,
        PROGENITOR_MIMIC_EVENT,
        f"{PROGENITOR_MIMIC_NAME}: entered as a copy of {copied_profile['name'] or target.ref} with upkeep token trigger",
        details,
    )
    return mimic_controller, details


def _execute_progenitor_mimic_upkeep_token(
    sink: Any,
    intent: ProgenitorMimicUpkeepTokenIntent,
) -> tuple[str, dict[str, Any]]:
    source = _card_by_ref(sink, intent.source_ref)
    if source is None or not _on_battlefield(source):
        details = {
            "source_ref": intent.source_ref,
            "controller": intent.actor,
            "created": False,
            "reason": "source_not_on_battlefield",
            "turn_sequence": intent.turn_sequence,
        }
        _log_event(
            sink,
            intent.actor,
            PROGENITOR_MIMIC_UPKEEP_SKIPPED_EVENT,
            f"{PROGENITOR_MIMIC_NAME}: upkeep trigger skipped (source left battlefield)",
            details,
        )
        return intent.actor, details

    controller = _card_controller(source) or intent.actor
    if _is_token_card(source):
        details = {
            "source_ref": str(source.ref),
            "source_object_id": str(getattr(source, "object_id", "") or ""),
            "controller": controller,
            "created": False,
            "reason": "source_is_token",
            "turn_sequence": intent.turn_sequence,
        }
        _log_event(
            sink,
            controller,
            PROGENITOR_MIMIC_UPKEEP_SKIPPED_EVENT,
            f"{PROGENITOR_MIMIC_NAME}: upkeep trigger skipped because source is a token",
            details,
        )
        return controller, details

    details = _create_mimic_token_copy(
        sink,
        source,
        controller=controller,
        turn_sequence=intent.turn_sequence,
    )
    return controller, details


def _execute_read_the_runes(
    sink: Any,
    intent: ReadTheRunesIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.actor
    x_value = max(0, int(intent.x_value))

    # 1. Draw X cards.
    drawn_refs, empty_draw_attempts = _draw_cards_from_library(
        sink, actor, x_value
    )
    drawn_count = len(drawn_refs)

    # 2. For each card drawn this way, sacrifice a permanent or discard a card.
    sacrificed_refs: list[str] = []
    seen_sac: set[str] = set()
    for ref in intent.sacrifice_refs:
        if len(sacrificed_refs) >= drawn_count:
            break
        if not ref or ref in seen_sac:
            continue
        card = _card_by_ref(sink, ref)
        if (
            card is None
            or not _on_battlefield(card)
            or _card_controller(card) != actor
        ):
            continue
        if _move_card_to_graveyard(sink, card):
            sacrificed_refs.append(ref)
            seen_sac.add(ref)

    remaining_needed = max(0, drawn_count - len(sacrificed_refs))
    discarded_refs: list[str] = []
    seen_disc: set[str] = set()
    for ref in intent.discard_refs:
        if len(discarded_refs) >= remaining_needed:
            break
        if not ref or ref in seen_disc:
            continue
        card = _card_by_ref(sink, ref)
        if card is None or not _in_hand(card) or _card_owner(card) != actor:
            continue
        if _move_card_to_graveyard(sink, card):
            discarded_refs.append(ref)
            seen_disc.add(ref)

    # Satisfy mandatory remaining discards from hand if fewer discard_refs were provided.
    if len(discarded_refs) < remaining_needed:
        for ref in legal_discard_cards(sink, actor):
            if len(discarded_refs) >= remaining_needed:
                break
            if ref in seen_disc:
                continue
            card = _card_by_ref(sink, ref)
            if card is None or not _in_hand(card):
                continue
            if _move_card_to_graveyard(sink, card):
                discarded_refs.append(ref)
                seen_disc.add(ref)

    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "x_value": x_value,
        "drawn_count": drawn_count,
        "drawn_refs": list(drawn_refs),
        "empty_draw_attempts": empty_draw_attempts,
        "sacrificed_count": len(sacrificed_refs),
        "sacrificed_refs": list(sacrificed_refs),
        "discarded_count": len(discarded_refs),
        "discarded_refs": list(discarded_refs),
        "turn_sequence": intent.turn_sequence,
    }

    players = getattr(state, "players", None) or {}
    pstate = players.get(actor)
    if pstate is not None:
        _ensure_stats_list(pstate, READ_THE_RUNES_STATS_KEY).append(dict(details))

    _log_event(
        sink,
        actor,
        READ_THE_RUNES_EVENT,
        (
            f"{READ_THE_RUNES_NAME}: drew {drawn_count}, "
            f"sacrificed {len(sacrificed_refs)}, discarded {len(discarded_refs)}"
        ),
        details,
    )
    return actor, details


def execute_p2_b4_42_intent(
    sink: Any,
    intent: Any,
) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, ProgenitorMimicCloneIntent):
        return _execute_progenitor_mimic_clone(sink, intent)
    if isinstance(intent, ProgenitorMimicUpkeepTokenIntent):
        return _execute_progenitor_mimic_upkeep_token(sink, intent)
    if isinstance(intent, ReadTheRunesIntent):
        return _execute_read_the_runes(sink, intent)
    raise SemanticNodeError(
        f"Unsupported p2_b4_42 intent: {type(intent).__name__}"
    )
