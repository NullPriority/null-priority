"""Stage B runtime handlers, intents, and stack binders for P2 Batch 5
``p2-sb-187`` (``p2-b5-07``).

Cards covered:
1. Dominion Saboteur (``af03149b-9307-443c-aefa-69bda52607ba``)
   - ``You may have this creature enter as a copy of any artifact or creature on
     the battlefield, except it isn't legendary. If you do, it enters with
     additional counters on it equal to the same number and kinds of counters
     the copied permanent has on it.``

2. First Contact (``81229e0a-8413-40cf-8087-9d580cbb21c3``)
   - ``Mill four cards. You may put a permanent card from among them into your
     hand. If this spell is the first spell you've cast this game, you gain 2
     life.``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

DOMINION_SABOTEUR_ORACLE_ID = "af03149b-9307-443c-aefa-69bda52607ba"
DOMINION_SABOTEUR_NAME = "Dominion Saboteur"
DOMINION_SABOTEUR_CAPABILITY = (
    "replacement.etb.dominion_saboteur_copy_nonlegendary_with_counters"
)
DOMINION_SABOTEUR_TEMPLATE_ID = "p2-b5-07-dominion-saboteur-v1"
DOMINION_SABOTEUR_OP = "p2_b5_07_dominion_saboteur"
DOMINION_SABOTEUR_HANDLER_ID = "choice.p2_b5_07.dominion_saboteur.v1"
DOMINION_SABOTEUR_EVENT = "p2.b5_07.dominion_saboteur.resolved"
DOMINION_SABOTEUR_ANNOTATION = "p2_b5_07_dominion_saboteur"
DOMINION_SABOTEUR_STATS_KEY = "p2_b5_07_dominion_saboteur_copies"

FIRST_CONTACT_ORACLE_ID = "81229e0a-8413-40cf-8087-9d580cbb21c3"
FIRST_CONTACT_NAME = "First Contact"
FIRST_CONTACT_CAPABILITY = (
    "spell.first_contact.mill_four_return_permanent_first_spell_life"
)
FIRST_CONTACT_TEMPLATE_ID = "p2-b5-07-first-contact-v1"
FIRST_CONTACT_OP = "p2_b5_07_first_contact"
FIRST_CONTACT_HANDLER_ID = "choice.p2_b5_07.first_contact.v1"
FIRST_CONTACT_EVENT = "p2.b5_07.first_contact.resolved"
FIRST_CONTACT_ANNOTATION = "p2_b5_07_first_contact"
FIRST_CONTACT_STATS_KEY = "p2_b5_07_first_contact_resolutions"
FIRST_CONTACT_MILL_COUNT = 4
FIRST_CONTACT_LIFE_GAIN = 2

PERMANENT_CARD_TYPES: frozenset[str] = frozenset(
    {
        "artifact",
        "battle",
        "creature",
        "enchantment",
        "land",
        "planeswalker",
    }
)

P2_B5_07_ORACLE_IDS: dict[str, str] = {
    DOMINION_SABOTEUR_NAME: DOMINION_SABOTEUR_ORACLE_ID,
    FIRST_CONTACT_NAME: FIRST_CONTACT_ORACLE_ID,
}

P2_B5_07_OPS: frozenset[str] = frozenset(
    {
        DOMINION_SABOTEUR_OP,
        FIRST_CONTACT_OP,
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


def _on_battlefield(card: Any) -> bool:
    return str(getattr(card, "zone", "") or "").lower() == "battlefield"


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


def _ensure_card_annotations_dict(card: Any) -> dict[str, Any]:
    ann = getattr(card, "annotations", None)
    if isinstance(ann, dict):
        return ann
    if ann is None:
        new_ann: dict[str, Any] = {}
        card.annotations = new_ann
        return new_ann
    new_ann = dict(ann)
    card.annotations = new_ann
    return new_ann


def _ensure_annotations_list(state: Any) -> list[dict[str, Any]]:
    anns = getattr(state, "annotations", None)
    if isinstance(anns, list):
        return anns
    new_anns: list[dict[str, Any]] = []
    state.annotations = new_anns
    return new_anns


def _ensure_stats_list(pstate: Any, key: str) -> list[dict[str, Any]]:
    stats = getattr(pstate, "stats", None)
    if not isinstance(stats, dict):
        stats = {}
        pstate.stats = stats
    existing = stats.get(key)
    if isinstance(existing, list):
        return existing
    new_list: list[dict[str, Any]] = []
    stats[key] = new_list
    return new_list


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
                turn_sequence=_current_turn_sequence(sink),
            )
        )


def _move_card(
    sink: Any,
    object_id: str,
    destination: str,
    *,
    controller: str | None = None,
) -> Any:
    try:
        from ..zone_transitions import ZoneTransitionOwner

        if isinstance(sink, ZoneTransitionOwner):
            return sink.move_card(object_id, destination, controller=controller)
        zto = getattr(sink, "zone_transitions", None)
        if zto is not None and hasattr(zto, "move_card"):
            return zto.move_card(object_id, destination, controller=controller)
    except Exception:
        pass
    if hasattr(sink, "move_card"):
        kwargs: dict[str, Any] = {}
        if controller is not None:
            kwargs["controller"] = controller
        return sink.move_card(object_id, destination, **kwargs)
    state = _resolve_state(sink)
    cards = getattr(state, "cards", None) or {}
    card = cards.get(object_id)
    if card is None:
        raise SemanticNodeError(f"Card not found for move: {object_id}")
    old_zone = str(getattr(card, "zone", "") or "")
    owner = str(getattr(card, "owner", "") or getattr(card, "controller", "") or "")
    players = getattr(state, "players", None) or {}
    pstate = players.get(owner)
    if pstate is not None:
        zones = getattr(pstate, "zones", None) or {}
        if old_zone in zones and isinstance(zones[old_zone], list):
            if object_id in zones[old_zone]:
                zones[old_zone].remove(object_id)
        if destination in zones and isinstance(zones[destination], list):
            if object_id not in zones[destination]:
                zones[destination].append(object_id)
    card.zone = destination
    if controller is not None:
        card.controller = controller
    return card


def _card_type_line(host_or_query: Any, card: Any) -> str:
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        copy_overlay = ann.get("copy_overlay")
        if isinstance(copy_overlay, Mapping):
            ov_tl = copy_overlay.get("type_line")
            if isinstance(ov_tl, str) and ov_tl.strip():
                return ov_tl
        ann_tl = ann.get("type_line")
        if isinstance(ann_tl, str) and ann_tl.strip():
            return ann_tl
    tl = getattr(card, "type_line", None)
    if isinstance(tl, str) and tl.strip():
        return tl
    rec = _lookup_card_record(host_or_query, card)
    if rec is not None:
        rec_tl = getattr(rec, "type_line", None)
        if isinstance(rec_tl, str) and rec_tl.strip():
            return rec_tl
    return ""


def _strip_legendary(type_line: str) -> str:
    """Remove the 'Legendary' supertype from a type line string (CR 707.9b)."""
    if not type_line:
        return ""
    tokens = type_line.split()
    filtered = [tok for tok in tokens if tok.lower() != "legendary"]
    return " ".join(filtered)


def _is_artifact_or_creature(host_or_query: Any, card: Any) -> bool:
    tl = _card_type_line(host_or_query, card)
    if tl:
        types, _subtypes, _supertypes = type_parts(tl)
        if "artifact" in types or "creature" in types:
            return True
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        if ann.get("is_creature") is True or ann.get("is_artifact") is True:
            return True
        token_types = ann.get("token_types")
        if isinstance(token_types, (list, tuple, set, frozenset)):
            lowered = {str(t).strip().lower() for t in token_types}
            if lowered & {"artifact", "creature"}:
                return True
    return False


def _is_permanent_card(host_or_query: Any, card: Any) -> bool:
    tl = _card_type_line(host_or_query, card)
    if tl:
        types, _subtypes, _supertypes = type_parts(tl)
        if set(types) & PERMANENT_CARD_TYPES:
            return True
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        if ann.get("is_permanent") is True:
            return True
        for key in ("is_artifact", "is_battle", "is_creature", "is_enchantment", "is_land", "is_planeswalker"):
            if ann.get(key) is True:
                return True
    return False


def _snapshot_counters(card: Any) -> dict[str, int]:
    raw = getattr(card, "counters", None)
    if not isinstance(raw, Mapping):
        return {}
    result: dict[str, int] = {}
    for kind, count in raw.items():
        if isinstance(count, int) and not isinstance(count, bool) and count > 0:
            result[str(kind)] = count
    return result


def _snapshot_copiable_characteristics(
    host_or_query: Any,
    card: Any,
) -> dict[str, Any]:
    """Snapshot copiable characteristics per CR 707.2 & 2026-10-07 rulings.

    - If the permanent is itself copying something else, copy whatever that
      permanent copied (chained copy overlay).
    - Otherwise, copy printed characteristics (or original token characteristics
      if it is a token).
    - Always apply Dominion Saboteur's non-legendary exception (CR 707.9b).
    - Does not copy tapped/untapped state, attached permanents, or non-copy
      modifications.
    """
    ann = getattr(card, "annotations", None)
    existing_overlay = (
        ann.get("copy_overlay")
        if isinstance(ann, Mapping) and isinstance(ann.get("copy_overlay"), Mapping)
        else None
    )
    if existing_overlay is not None:
        base_tl = str(existing_overlay.get("type_line") or "")
        non_leg_tl = _strip_legendary(base_tl)
        types, subtypes, supertypes = type_parts(non_leg_tl) if non_leg_tl else ((), (), ())
        supertypes_filtered = tuple(s for s in supertypes if s != "legendary")
        return {
            "name": str(existing_overlay.get("name") or getattr(card, "printed_name", "") or ""),
            "mana_cost": str(existing_overlay.get("mana_cost") or ""),
            "type_line": non_leg_tl,
            "types": list(types),
            "subtypes": list(subtypes),
            "supertypes": list(supertypes_filtered),
            "is_legendary": False,
            "oracle_text": str(existing_overlay.get("oracle_text") or ""),
            "power": existing_overlay.get("power"),
            "toughness": existing_overlay.get("toughness"),
            "loyalty": existing_overlay.get("loyalty"),
            "defense": existing_overlay.get("defense"),
            "colors": list(existing_overlay.get("colors") or ()),
            "keywords": list(existing_overlay.get("keywords") or ()),
            "is_token_copy": bool(existing_overlay.get("is_token_copy", False)),
            "copied_from_object_id": str(getattr(card, "object_id", "") or ""),
            "copied_from_ref": str(getattr(card, "ref", "") or ""),
            "chained_copy": True,
        }

    is_token = bool(getattr(card, "is_token", False)) or (
        isinstance(ann, Mapping) and bool(ann.get("is_token", False))
    )
    if is_token and isinstance(ann, Mapping) and isinstance(ann.get("token_characteristics"), Mapping):
        tchar = ann["token_characteristics"]
        base_tl = str(tchar.get("type_line") or "")
        non_leg_tl = _strip_legendary(base_tl)
        types, subtypes, supertypes = type_parts(non_leg_tl) if non_leg_tl else ((), (), ())
        supertypes_filtered = tuple(s for s in supertypes if s != "legendary")
        return {
            "name": str(tchar.get("name") or getattr(card, "printed_name", "") or ""),
            "mana_cost": str(tchar.get("mana_cost") or ""),
            "type_line": non_leg_tl,
            "types": list(types),
            "subtypes": list(subtypes),
            "supertypes": list(supertypes_filtered),
            "is_legendary": False,
            "oracle_text": str(tchar.get("oracle_text") or ""),
            "power": tchar.get("power"),
            "toughness": tchar.get("toughness"),
            "loyalty": tchar.get("loyalty"),
            "defense": tchar.get("defense"),
            "colors": list(tchar.get("colors") or ()),
            "keywords": list(tchar.get("keywords") or ()),
            "is_token_copy": True,
            "copied_from_object_id": str(getattr(card, "object_id", "") or ""),
            "copied_from_ref": str(getattr(card, "ref", "") or ""),
            "chained_copy": False,
        }

    rec = _lookup_card_record(host_or_query, card)
    name = str(
        getattr(rec, "name", None)
        or getattr(card, "printed_name", None)
        or ""
    )
    mana_cost = str(
        getattr(rec, "mana_cost", None)
        or getattr(card, "mana_cost", None)
        or ""
    )
    raw_tl = str(
        getattr(rec, "type_line", None)
        or getattr(card, "type_line", None)
        or (ann.get("type_line") if isinstance(ann, Mapping) else None)
        or ""
    )
    non_leg_tl = _strip_legendary(raw_tl)
    types, subtypes, supertypes = type_parts(non_leg_tl) if non_leg_tl else ((), (), ())
    supertypes_filtered = tuple(s for s in supertypes if s != "legendary")
    oracle_text = str(
        getattr(rec, "oracle_text", None)
        or getattr(card, "oracle_text", None)
        or ""
    )
    power = (
        getattr(rec, "power", None)
        if rec is not None
        else getattr(card, "power", None)
    )
    toughness = (
        getattr(rec, "toughness", None)
        if rec is not None
        else getattr(card, "toughness", None)
    )
    loyalty = (
        getattr(rec, "loyalty", None)
        if rec is not None
        else getattr(card, "loyalty", None)
    )
    defense = (
        getattr(rec, "defense", None)
        if rec is not None
        else getattr(card, "defense", None)
    )
    raw_colors = (
        getattr(rec, "colors", None)
        if rec is not None
        else getattr(card, "colors", None)
    )
    raw_kws = (
        getattr(rec, "keywords", None)
        if rec is not None
        else getattr(card, "keywords", None)
    )
    return {
        "name": name,
        "mana_cost": mana_cost,
        "type_line": non_leg_tl,
        "types": list(types),
        "subtypes": list(subtypes),
        "supertypes": list(supertypes_filtered),
        "is_legendary": False,
        "oracle_text": oracle_text,
        "power": power,
        "toughness": toughness,
        "loyalty": loyalty,
        "defense": defense,
        "colors": list(raw_colors or ()),
        "keywords": list(raw_kws or ()),
        "is_token_copy": is_token,
        "copied_from_object_id": str(getattr(card, "object_id", "") or ""),
        "copied_from_ref": str(getattr(card, "ref", "") or ""),
        "chained_copy": False,
    }


def legal_dominion_saboteur_copy_targets(
    host_or_query: Any,
    source_ref: str = "",
) -> tuple[str, ...]:
    """Return refs of all artifacts and creatures on the battlefield.

    Note: Dominion Saboteur does NOT target (shroud/hexproof/protection do not
    restrict choosing a permanent to copy). Exclude the entering source itself.
    """
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if not _on_battlefield(card):
            continue
        ref = str(getattr(card, "ref", "") or "")
        if not ref or (source_ref and ref == source_ref):
            continue
        if _is_artifact_or_creature(host_or_query, card):
            refs.append(ref)
    return tuple(sorted(refs))


def _player_spells_cast_this_game(host_or_query: Any, actor: str) -> int:
    """Count spells cast by ``actor`` in this game across known engine trackers."""
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    pstate = players.get(actor)
    if pstate is not None:
        stats = getattr(pstate, "stats", None) or {}
        for key in ("spells_cast_game", "spells_cast_this_game", "total_spells_cast"):
            val = stats.get(key)
            if isinstance(val, int) and not isinstance(val, bool):
                return val
    # Fall back to scanning state.events for spell cast events by actor
    events = getattr(state, "events", None) or ()
    count = 0
    for ev in events:
        code = str(getattr(ev, "code", "") or "")
        if code in ("spell.cast", "cast_spell", "stack.cast"):
            details = getattr(ev, "details", None) or {}
            ev_actor = str(
                getattr(ev, "actor", "")
                or details.get("actor", "")
                or details.get("controller", "")
                or details.get("player", "")
                or ""
            )
            if ev_actor == actor:
                count += 1
    return count


def is_first_spell_cast_this_game(
    host_or_query: Any,
    actor: str,
    *,
    override: bool | None = None,
) -> bool:
    """Return True if the resolving spell is the first spell ``actor`` cast this game."""
    if override is not None:
        return bool(override)
    count = _player_spells_cast_this_game(host_or_query, actor)
    # If the cast tracker has already counted this spell as cast, count == 1 means
    # it is the first spell cast this game. If count == 0 (untracked unit setup),
    # it is also the first spell cast this game.
    return count <= 1


def top_library_refs(
    host_or_query: Any,
    actor: str,
    count: int = FIRST_CONTACT_MILL_COUNT,
) -> tuple[str, ...]:
    """Return the refs of the top ``count`` cards of ``actor``'s library."""
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    pstate = players.get(actor)
    if pstate is None:
        return ()
    zones = getattr(pstate, "zones", None) or {}
    library = zones.get("library") or ()
    if not library:
        return ()
    cards = getattr(state, "cards", None) or {}
    # Library top is the end of the list in quorune convention; handle empty cleanly.
    top_oids = list(library[-count:]) if count > 0 else []
    top_oids.reverse()
    refs: list[str] = []
    for oid in top_oids:
        card = cards.get(oid)
        if card is not None:
            ref = str(getattr(card, "ref", "") or "")
            if ref:
                refs.append(ref)
    return tuple(refs)


def legal_first_contact_return_refs(
    host_or_query: Any,
    actor: str,
    milled_refs: tuple[str, ...],
) -> tuple[str, ...]:
    """Filter ``milled_refs`` to permanent cards eligible to be returned to hand."""
    eligible: list[str] = []
    for ref in milled_refs:
        card = _card_by_ref(host_or_query, ref)
        if card is None:
            continue
        if _is_permanent_card(host_or_query, card):
            eligible.append(ref)
    return tuple(eligible)


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class DominionSaboteurIntent:
    actor: str
    source_ref: str
    copy_ref: str
    turn_sequence: int = 0


@dataclass(frozen=True, slots=True)
class FirstContactIntent:
    actor: str
    source_ref: str
    return_ref: str
    milled_refs: tuple[str, ...] = ()
    is_first_spell_this_game: bool | None = None
    turn_sequence: int = 0


P2_B5_07_INTENT_TYPES: tuple[type[Any], ...] = (
    DominionSaboteurIntent,
    FirstContactIntent,
)


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b5_07_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = str(raw_effect.get("op") or "")
    if op not in P2_B5_07_OPS:
        return None
    actor = str(
        raw_effect.get("_actor")
        or getattr(item, "controller", "")
        or getattr(host, "active_player", "")
        or ""
    )
    source_ref = str(raw_effect.get("_source_ref") or "")
    if not source_ref:
        src_oid = str(getattr(item, "source_object_id", "") or "")
        if src_oid:
            card = _card_by_object_id_or_ref(host, src_oid)
            if card is not None:
                source_ref = str(getattr(card, "ref", "") or "")
    bound = dict(raw_effect)
    bound["_actor"] = actor
    bound["_source_ref"] = source_ref
    return bound


# ---------------------------------------------------------------------------
# Execution
# ---------------------------------------------------------------------------

def _execute_dominion_saboteur(
    sink: Any,
    intent: DominionSaboteurIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    source = _card_by_ref(sink, intent.source_ref) if intent.source_ref else None
    source_oid = str(getattr(source, "object_id", "") or "") if source is not None else ""
    turn_seq = intent.turn_sequence or _current_turn_sequence(sink)

    if not intent.copy_ref:
        details = {
            "source_ref": intent.source_ref,
            "source_object_id": source_oid,
            "controller": intent.actor,
            "declined": True,
            "copied_ref": "",
            "copied_object_id": "",
            "is_legendary": False,
            "copied_counters": {},
            "turn_sequence": turn_seq,
        }
        _log_event(
            sink,
            intent.actor,
            DOMINION_SABOTEUR_EVENT,
            f"{DOMINION_SABOTEUR_NAME} declined copy replacement; enters as itself",
            details,
        )
        return DOMINION_SABOTEUR_EVENT, details

    target = _card_by_ref(sink, intent.copy_ref)
    if target is None or not _on_battlefield(target):
        raise SemanticNodeError(
            f"Copy target for {DOMINION_SABOTEUR_NAME} is not on the battlefield: {intent.copy_ref}"
        )
    if not _is_artifact_or_creature(sink, target):
        raise SemanticNodeError(
            f"Copy target for {DOMINION_SABOTEUR_NAME} is not an artifact or creature: {intent.copy_ref}"
        )

    snapshot = _snapshot_copiable_characteristics(sink, target)
    copied_counters = _snapshot_counters(target)

    if source is not None:
        src_anns = _ensure_card_annotations_dict(source)
        src_anns["copy_overlay"] = dict(snapshot)
        src_anns["copied_from_object_id"] = snapshot["copied_from_object_id"]
        src_anns["copied_from_ref"] = snapshot["copied_from_ref"]
        src_anns["is_legendary"] = False
        src_anns["type_line"] = snapshot["type_line"]
        if copied_counters:
            counters = getattr(source, "counters", None)
            if not isinstance(counters, dict):
                counters = {}
                source.counters = counters
            for kind, count in copied_counters.items():
                counters[kind] = int(counters.get(kind, 0)) + count

    players = getattr(state, "players", None) or {}
    actor_pstate = players.get(intent.actor)
    record = {
        "source_object_id": source_oid,
        "source_ref": intent.source_ref,
        "controller": intent.actor,
        "copied_object_id": snapshot["copied_from_object_id"],
        "copied_ref": snapshot["copied_from_ref"],
        "copied_name": snapshot["name"],
        "type_line": snapshot["type_line"],
        "is_legendary": False,
        "chained_copy": snapshot["chained_copy"],
        "is_token_copy": snapshot["is_token_copy"],
        "copied_counters": dict(copied_counters),
        "turn_sequence": turn_seq,
    }
    if actor_pstate is not None:
        _ensure_stats_list(actor_pstate, DOMINION_SABOTEUR_STATS_KEY).append(record)
    _ensure_annotations_list(state).append(
        {"kind": DOMINION_SABOTEUR_ANNOTATION, **record}
    )

    details = {
        "source_ref": intent.source_ref,
        "source_object_id": source_oid,
        "controller": intent.actor,
        "declined": False,
        "copied_ref": intent.copy_ref,
        "copied_object_id": snapshot["copied_from_object_id"],
        "copied_name": snapshot["name"],
        "type_line": snapshot["type_line"],
        "is_legendary": False,
        "chained_copy": snapshot["chained_copy"],
        "is_token_copy": snapshot["is_token_copy"],
        "copied_counters": dict(copied_counters),
        "turn_sequence": turn_seq,
    }
    _log_event(
        sink,
        intent.actor,
        DOMINION_SABOTEUR_EVENT,
        f"{DOMINION_SABOTEUR_NAME} enters as a non-legendary copy of {snapshot['name']} with {sum(copied_counters.values())} additional counter(s)",
        details,
    )
    return DOMINION_SABOTEUR_EVENT, details


def _execute_first_contact(
    sink: Any,
    intent: FirstContactIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    turn_seq = intent.turn_sequence or _current_turn_sequence(sink)
    source = _card_by_ref(sink, intent.source_ref) if intent.source_ref else None
    source_oid = str(getattr(source, "object_id", "") or "") if source is not None else ""

    # 1. Mill four cards from controller's library into graveyard (CR 701.13a).
    if intent.milled_refs:
        to_mill_refs = list(intent.milled_refs[:FIRST_CONTACT_MILL_COUNT])
    else:
        to_mill_refs = list(top_library_refs(sink, intent.actor, FIRST_CONTACT_MILL_COUNT))

    milled_oids: list[str] = []
    milled_refs_actual: list[str] = []
    for ref in to_mill_refs:
        card = _card_by_ref(sink, ref)
        if card is None:
            continue
        oid = str(getattr(card, "object_id", "") or "")
        if not oid:
            continue
        if str(getattr(card, "zone", "") or "").lower() != "graveyard":
            _move_card(sink, oid, "graveyard")
        milled_oids.append(oid)
        milled_refs_actual.append(ref)

    # 2. Optionally put a permanent card from among the milled cards into hand.
    returned_ref = ""
    returned_oid = ""
    if intent.return_ref:
        if intent.return_ref not in milled_refs_actual:
            raise SemanticNodeError(
                f"Return card for {FIRST_CONTACT_NAME} was not among milled cards: {intent.return_ref}"
            )
        ret_card = _card_by_ref(sink, intent.return_ref)
        if ret_card is None or not _is_permanent_card(sink, ret_card):
            raise SemanticNodeError(
                f"Return card for {FIRST_CONTACT_NAME} is not a permanent card: {intent.return_ref}"
            )
        if str(getattr(ret_card, "zone", "") or "").lower() == "graveyard":
            ret_oid = str(getattr(ret_card, "object_id", "") or "")
            _move_card(sink, ret_oid, "hand")
            returned_ref = intent.return_ref
            returned_oid = ret_oid

    # 3. Gain 2 life if this spell is the first spell controller cast this game.
    first_spell = is_first_spell_cast_this_game(
        sink,
        intent.actor,
        override=intent.is_first_spell_this_game,
    )
    life_gained = 0
    players = getattr(state, "players", None) or {}
    actor_pstate = players.get(intent.actor)
    if first_spell and actor_pstate is not None:
        actor_pstate.life = int(getattr(actor_pstate, "life", 0)) + FIRST_CONTACT_LIFE_GAIN
        life_gained = FIRST_CONTACT_LIFE_GAIN

    record = {
        "source_object_id": source_oid,
        "source_ref": intent.source_ref,
        "controller": intent.actor,
        "milled_refs": list(milled_refs_actual),
        "milled_object_ids": list(milled_oids),
        "returned_ref": returned_ref,
        "returned_object_id": returned_oid,
        "first_spell_this_game": first_spell,
        "life_gained": life_gained,
        "turn_sequence": turn_seq,
    }
    if actor_pstate is not None:
        _ensure_stats_list(actor_pstate, FIRST_CONTACT_STATS_KEY).append(record)
    _ensure_annotations_list(state).append(
        {"kind": FIRST_CONTACT_ANNOTATION, **record}
    )

    details = dict(record)
    _log_event(
        sink,
        intent.actor,
        FIRST_CONTACT_EVENT,
        f"{FIRST_CONTACT_NAME} milled {len(milled_refs_actual)} card(s), returned {returned_ref or 'none'}, gained {life_gained} life",
        details,
    )
    return FIRST_CONTACT_EVENT, details


def execute_p2_b5_07_intent(
    sink: Any,
    intent: Any,
) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, DominionSaboteurIntent):
        return _execute_dominion_saboteur(sink, intent)
    if isinstance(intent, FirstContactIntent):
        return _execute_first_contact(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b5_07 intent: {type(intent).__name__}")
