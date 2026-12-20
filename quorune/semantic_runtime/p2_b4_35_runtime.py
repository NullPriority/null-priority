"""Stage B runtime handlers, intents, and stack binders for P2 Batch 4
``p2-sb-155`` (``p2-b4-35``).

Cards covered:
1. Wall of Stolen Identity (``92c58354-e106-402f-8348-6c7cdb67c6df``)
   - ``You may have this creature enter as a copy of any creature on the
     battlefield, except it's a Wall in addition to its other types and has
     defender. When you do, tap the copied creature and it doesn't untap during
     its controller's untap step for as long as you control this creature.``

2. Gyrus, Waker of Corpses (``2deae472-3cfe-4d7b-b9cf-a045f07a002e``)
   - ``Gyrus enters with a number of +1/+1 counters on it equal to the amount
     of mana spent to cast it.``
   - ``Whenever Gyrus attacks, you may exile target creature card with lesser
     power from your graveyard. If you do, create a token that's a copy of that
     card and that's tapped and attacking. Exile the token at end of combat.``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterable, Mapping

from ..characteristic_evaluation import type_parts
from ..model import CardInstance
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

WALL_OF_STOLEN_IDENTITY_ORACLE_ID = "92c58354-e106-402f-8348-6c7cdb67c6df"
WALL_OF_STOLEN_IDENTITY_NAME = "Wall of Stolen Identity"
WALL_OF_STOLEN_IDENTITY_CAPABILITY = (
    "replacement.wall_of_stolen_identity.copy_wall_defender_lock"
)
WALL_OF_STOLEN_IDENTITY_TEMPLATE_ID = "p2-b4-35-wall-of-stolen-identity-clone-v1"
WALL_OF_STOLEN_IDENTITY_OP = "p2_b4_35_wall_of_stolen_identity_clone"
WALL_OF_STOLEN_IDENTITY_HANDLER_ID = (
    "choice.p2_b4_35.wall_of_stolen_identity_clone.v1"
)
WALL_OF_STOLEN_IDENTITY_EVENT = "p2.b4_35.wall_of_stolen_identity.cloned"
WALL_OF_STOLEN_IDENTITY_DECLINED_EVENT = "p2.b4_35.wall_of_stolen_identity.declined"
WALL_OF_STOLEN_IDENTITY_LOCK_STATS_KEY = "p2_b4_35_wall_of_stolen_identity_locks"
WALL_OF_STOLEN_IDENTITY_COPY_STATS_KEY = "p2_b4_35_wall_of_stolen_identity_copies"
WALL_OF_STOLEN_IDENTITY_ANNOTATION = "p2_b4_35_wall_of_stolen_identity"

GYRUS_ORACLE_ID = "2deae472-3cfe-4d7b-b9cf-a045f07a002e"
GYRUS_NAME = "Gyrus, Waker of Corpses"
GYRUS_ETB_CAPABILITY = "replacement.gyrus.etb_counters_mana_spent"
GYRUS_ETB_TEMPLATE_ID = "p2-b4-35-gyrus-etb-counters-v1"
GYRUS_ETB_OP = "p2_b4_35_gyrus_etb_counters"
GYRUS_ETB_HANDLER_ID = "choice.p2_b4_35.gyrus_etb_counters.v1"
GYRUS_ETB_EVENT = "p2.b4_35.gyrus.etb_counters"
GYRUS_ETB_STATS_KEY = "p2_b4_35_gyrus_etb_records"

GYRUS_ATTACK_CAPABILITY = "trigger.attacks.gyrus_exile_graveyard_copy_token"
GYRUS_ATTACK_TEMPLATE_ID = "p2-b4-35-gyrus-attack-reanimate-v1"
GYRUS_ATTACK_OP = "p2_b4_35_gyrus_attack_reanimate"
GYRUS_ATTACK_HANDLER_ID = "choice.p2_b4_35.gyrus_attack_reanimate.v1"
GYRUS_ATTACK_EVENT = "p2.b4_35.gyrus.attack_reanimate"
GYRUS_ATTACK_DECLINED_EVENT = "p2.b4_35.gyrus.attack_reanimate_declined"
GYRUS_END_OF_COMBAT_EXILE_EVENT = "p2.b4_35.gyrus.end_of_combat_exile"
GYRUS_DELAYED_EXILE_STATS_KEY = "p2_b4_35_gyrus_delayed_exiles"
GYRUS_TOKEN_ANNOTATION = "p2_b4_35_gyrus_copy_token"

P2_B4_35_ORACLE_IDS: dict[str, str] = {
    WALL_OF_STOLEN_IDENTITY_NAME: WALL_OF_STOLEN_IDENTITY_ORACLE_ID,
    GYRUS_NAME: GYRUS_ORACLE_ID,
}

P2_B4_35_OPS: frozenset[str] = frozenset(
    {
        WALL_OF_STOLEN_IDENTITY_OP,
        GYRUS_ETB_OP,
        GYRUS_ATTACK_OP,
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


def _in_graveyard(card: Any) -> bool:
    return str(getattr(card, "zone", "") or "").lower() == "graveyard"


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
    if isinstance(annotations, dict):
        ann_tl = annotations.get("type_line")
        if isinstance(ann_tl, str) and ann_tl:
            return ann_tl
    return ""


def _is_creature_card(host_or_query: Any, card: Any) -> bool:
    state = _resolve_state(host_or_query)
    tl = _card_type_line(card)
    if tl:
        types, _, _ = type_parts(tl)
        if "creature" in types:
            return True
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, dict):
        if annotations.get("is_creature") is True:
            return True
        copied = annotations.get("copied_characteristics")
        if isinstance(copied, Mapping):
            ctl = str(copied.get("type_line") or "")
            if ctl and "creature" in type_parts(ctl)[0]:
                return True
    rec = getattr(card, "card_record", None)
    if rec is not None:
        rec_tl = str(getattr(rec, "type_line", "") or "")
        if rec_tl and "creature" in type_parts(rec_tl)[0]:
            return True
    # Check printed type line via engine db if available.
    db = getattr(host_or_query, "db", None)
    if db is not None:
        name = str(getattr(card, "printed_name", "") or "")
        if name:
            try:
                found = db.lookup(name)
                if found is not None and "creature" in type_parts(found.type_line)[0]:
                    return True
            except Exception:
                pass
    _ = state
    return False


def _card_printed_power(host_or_query: Any, card: Any) -> int | None:
    """Parse a card's printed power (works in graveyard and other non-battlefield zones)."""
    raw = getattr(card, "power", None)
    if raw is None:
        annotations = getattr(card, "annotations", None)
        if isinstance(annotations, dict):
            raw = annotations.get("power")
    if raw is None:
        rec = getattr(card, "card_record", None) or getattr(card, "record", None)
        if rec is not None:
            raw = getattr(rec, "power", None)
    if raw is None:
        db = getattr(host_or_query, "db", None)
        name = str(getattr(card, "printed_name", "") or "")
        if db is not None and name:
            try:
                found = db.lookup(name)
                if found is not None:
                    raw = getattr(found, "power", None)
            except Exception:
                pass
    if raw is None:
        return None
    if isinstance(raw, int) and not isinstance(raw, bool):
        return raw
    s = str(raw).strip()
    if s.lstrip("-").isdigit():
        return int(s)
    return 0


def _card_effective_power(host_or_query: Any, card: Any) -> int:
    """Compute a creature's current effective power (including +1/+1 counters and Layer 7c)."""
    if _on_battlefield(card):
        query_fn = getattr(host_or_query, "_public_object_query_result", None)
        if callable(query_fn):
            try:
                row = query_fn(card, _maximum_layer=None)
                eff_p = getattr(row, "effective_power", None)
                if eff_p is not None:
                    return int(eff_p)
            except Exception:
                pass
    base = _card_printed_power(host_or_query, card)
    if base is None:
        base = 0
    counters = getattr(card, "counters", None)
    if isinstance(counters, Mapping):
        plus = int(counters.get("+1/+1", 0) or 0)
        minus = int(counters.get("-1/-1", 0) or 0)
        return base + plus - minus
    return base


def _card_printed_toughness(host_or_query: Any, card: Any) -> int | None:
    raw = getattr(card, "toughness", None)
    if raw is None:
        annotations = getattr(card, "annotations", None)
        if isinstance(annotations, dict):
            raw = annotations.get("toughness")
    if raw is None:
        rec = getattr(card, "card_record", None) or getattr(card, "record", None)
        if rec is not None:
            raw = getattr(rec, "toughness", None)
    if raw is None:
        db = getattr(host_or_query, "db", None)
        name = str(getattr(card, "printed_name", "") or "")
        if db is not None and name:
            try:
                found = db.lookup(name)
                if found is not None:
                    raw = getattr(found, "toughness", None)
            except Exception:
                pass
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
    db = getattr(host_or_query, "db", None)
    name = str(getattr(card, "printed_name", "") or "")
    rec = getattr(card, "card_record", None) or getattr(card, "record", None)
    if rec is None and db is not None and name:
        try:
            rec = db.lookup(name)
        except Exception:
            rec = None

    type_line = _card_type_line(card)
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

    # If the target itself is already copying something (CR 707.2/707.5), copy its copied profile.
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


def _add_wall_subtype_to_type_line(type_line: str) -> str:
    """Append 'Wall' subtype in addition to existing types (CR 707.9b)."""
    tl = str(type_line or "").strip()
    if not tl:
        return "Creature — Wall"
    types, subtypes, _ = type_parts(tl)
    if "wall" in subtypes:
        return tl
    sep = " — " if " — " in tl else (" - " if " - " in tl else None)
    if sep is not None:
        return f"{tl} Wall"
    if "creature" not in types:
        return f"{tl} — Wall"
    return f"{tl} — Wall"


def _add_defender_keyword(keywords: Iterable[str]) -> list[str]:
    result = [str(k).lower() for k in keywords if str(k).strip()]
    if "defender" not in result:
        result.append("defender")
    return result


# ---------------------------------------------------------------------------
# Public query helpers
# ---------------------------------------------------------------------------

def legal_copy_targets_for_wall(
    host_or_query: Any,
    source_ref: str = "",
) -> tuple[str, ...]:
    """Return refs of all creatures on the battlefield excluding Wall itself.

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


def legal_gyrus_graveyard_targets(
    host_or_query: Any,
    controller: str,
    gyrus_ref: str,
) -> tuple[str, ...]:
    """Return refs of creature cards in ``controller``'s graveyard with power
    strictly less than Gyrus's current effective power.
    """
    gyrus = _card_by_ref(host_or_query, gyrus_ref)
    if gyrus is None:
        return ()
    gyrus_power = _card_effective_power(host_or_query, gyrus)
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if not _in_graveyard(card):
            continue
        owner = _card_owner(card)
        if owner != controller:
            continue
        if not _is_creature_card(host_or_query, card):
            continue
        p = _card_printed_power(host_or_query, card)
        if p is None:
            continue
        if p < gyrus_power:
            ref = str(getattr(card, "ref", "") or "")
            if ref:
                refs.append(ref)
    return tuple(refs)


def wall_of_stolen_identity_copied_profile(
    host_or_query: Any,
    wall_ref_or_id: str,
) -> dict[str, Any] | None:
    """Return the active copied profile (with Wall + defender) for a Wall of Stolen Identity."""
    state = _resolve_state(host_or_query)
    card = _card_by_object_id_or_ref(state, wall_ref_or_id)
    if card is None or not _on_battlefield(card):
        return None
    card_anns = getattr(card, "annotations", None)
    if isinstance(card_anns, Mapping):
        copied = card_anns.get("copied_characteristics")
        if isinstance(copied, Mapping):
            return dict(copied)
    return None


def cleanup_wall_of_stolen_identity_locks(host_or_query: Any) -> int:
    """Remove stale untap-prevention locks whose source Wall left the
    battlefield or changed controller, or whose copied creature left the
    battlefield or changed object_id (CR 400.7).
    """
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    removed = 0
    for pstate in players.values():
        stats = getattr(pstate, "stats", None)
        if not isinstance(stats, dict):
            continue
        locks = stats.get(WALL_OF_STOLEN_IDENTITY_LOCK_STATS_KEY)
        if not isinstance(locks, list):
            continue
        kept: list[dict[str, Any]] = []
        for entry in locks:
            if not isinstance(entry, Mapping):
                removed += 1
                continue
            source_id = str(entry.get("source_object_id") or "")
            source_controller = str(entry.get("controller") or "")
            copied_id = str(entry.get("copied_object_id") or "")
            source = _card_by_object_id_or_ref(state, source_id)
            copied = _card_by_object_id_or_ref(state, copied_id)
            source_valid = (
                source is not None
                and _on_battlefield(source)
                and str(getattr(source, "object_id", "") or "") == source_id
                and _card_controller(source) == source_controller
            )
            copied_valid = (
                copied is not None
                and _on_battlefield(copied)
                and str(getattr(copied, "object_id", "") or "") == copied_id
            )
            if source_valid and copied_valid:
                kept.append(dict(entry))
            else:
                removed += 1
        stats[WALL_OF_STOLEN_IDENTITY_LOCK_STATS_KEY] = kept
    return removed


def card_prevented_from_untapping(
    host_or_query: Any,
    card_or_ref: Any,
) -> bool:
    """Return True if an active Wall of Stolen Identity untap lock prevents
    ``card_or_ref`` from untapping during its controller's untap step.
    """
    state = _resolve_state(host_or_query)
    if isinstance(card_or_ref, str):
        card = _card_by_object_id_or_ref(state, card_or_ref)
    else:
        card = card_or_ref
    if card is None or not _on_battlefield(card):
        return False
    target_id = str(getattr(card, "object_id", "") or "")
    target_ref = str(getattr(card, "ref", "") or "")
    players = getattr(state, "players", None) or {}
    for pstate in players.values():
        stats = getattr(pstate, "stats", None)
        if not isinstance(stats, dict):
            continue
        locks = stats.get(WALL_OF_STOLEN_IDENTITY_LOCK_STATS_KEY)
        if not isinstance(locks, list):
            continue
        for entry in locks:
            if not isinstance(entry, Mapping):
                continue
            copied_id = str(entry.get("copied_object_id") or "")
            copied_ref = str(entry.get("copied_ref") or "")
            if copied_id != target_id and (not target_ref or copied_ref != target_ref):
                continue
            if copied_id and target_id and copied_id != target_id:
                continue
            source_id = str(entry.get("source_object_id") or "")
            source_controller = str(entry.get("controller") or "")
            source = _card_by_object_id_or_ref(state, source_id)
            if (
                source is not None
                and _on_battlefield(source)
                and str(getattr(source, "object_id", "") or "") == source_id
                and _card_controller(source) == source_controller
            ):
                return True
    return False


def _exile_card_safe(
    sink: Any,
    card: Any,
    *,
    exiling_controller: str,
) -> bool:
    """Move ``card`` to exile using ZoneTransitionOwner.move_card with exiling_controller."""
    state = _resolve_state(sink)
    object_id = str(getattr(card, "object_id", "") or "")
    if not object_id:
        return False
    try:
        from ..zone_transitions import ZoneTransitionOwner

        owner = ZoneTransitionOwner(sink)
        owner.move_card(
            object_id,
            "exile",
            exiling_controller=exiling_controller,
        )
        return True
    except Exception:
        pass
    # Fallback for minimal mock/test hosts without full ZoneTransitionOwner wiring.
    old_zone = str(getattr(card, "zone", "") or "").lower()
    card_owner = _card_owner(card)
    players = getattr(state, "players", None) or {}
    pstate = players.get(card_owner)
    if pstate is not None:
        zones = getattr(pstate, "zones", None)
        if isinstance(zones, dict):
            src_zone = zones.get(old_zone)
            if isinstance(src_zone, list):
                src_zone[:] = [x for x in src_zone if x != object_id and x != getattr(card, "ref", None)]
            exile_zone = zones.get("exile")
            if isinstance(exile_zone, list) and object_id not in exile_zone:
                exile_zone.append(object_id)
    card.zone = "exile"
    card.tapped = False
    anns = _ensure_card_annotations_dict(card)
    anns["exiled_by"] = exiling_controller
    return True


def _next_token_object_id(state: Any, prefix: str = "gyrus_tok") -> str:
    cards = getattr(state, "cards", None) or {}
    seq = len(cards) + 1
    while f"{prefix}_{seq}" in cards:
        seq += 1
    return f"{prefix}_{seq}"


def resolve_gyrus_end_of_combat_exile(
    sink: Any,
    *,
    controller: str | None = None,
    turn_sequence: int | None = None,
) -> list[str]:
    """Resolve all active Gyrus delayed end-of-combat exile triggers.

    CR 400.7: only exiles a token if it is still on the battlefield with the
    exact ``object_id`` recorded when the token was created.
    Returns the list of exiled token refs.
    """
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    exiled_refs: list[str] = []
    target_players = (
        [controller] if controller and controller in players else list(players.keys())
    )
    for pid in target_players:
        pstate = players.get(pid)
        if pstate is None:
            continue
        stats = getattr(pstate, "stats", None)
        if not isinstance(stats, dict):
            continue
        riders = stats.get(GYRUS_DELAYED_EXILE_STATS_KEY)
        if not isinstance(riders, list) or not riders:
            continue
        remaining: list[dict[str, Any]] = []
        for entry in riders:
            if not isinstance(entry, Mapping):
                continue
            entry_turn = entry.get("turn_sequence")
            if turn_sequence is not None and entry_turn != turn_sequence:
                remaining.append(dict(entry))
                continue
            token_id = str(entry.get("token_object_id") or "")
            token_ref = str(entry.get("token_ref") or "")
            exiler = str(entry.get("controller") or pid)
            token = _card_by_object_id_or_ref(state, token_id)
            if (
                token is not None
                and _on_battlefield(token)
                and str(getattr(token, "object_id", "") or "") == token_id
            ):
                if _exile_card_safe(sink, token, exiling_controller=exiler):
                    exiled_refs.append(token_ref or token_id)
                    _log_event(
                        sink,
                        exiler,
                        GYRUS_END_OF_COMBAT_EXILE_EVENT,
                        f"{GYRUS_NAME}: exiled copy token {token_ref or token_id} at end of combat",
                        {
                            "token_object_id": token_id,
                            "token_ref": token_ref,
                            "source_object_id": str(entry.get("source_object_id") or ""),
                            "source_ref": str(entry.get("source_ref") or ""),
                            "controller": exiler,
                            "turn_sequence": entry_turn,
                        },
                    )
        stats[GYRUS_DELAYED_EXILE_STATS_KEY] = remaining
    return exiled_refs


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class WallOfStolenIdentityCloneIntent:
    actor: str
    source_ref: str
    chosen_ref: str | None
    turn_sequence: int


@dataclass(frozen=True, slots=True)
class GyrusEtbCountersIntent:
    actor: str
    source_ref: str
    mana_spent: int
    turn_sequence: int


@dataclass(frozen=True, slots=True)
class GyrusAttackReanimateIntent:
    actor: str
    source_ref: str
    target_ref: str | None
    defending_player: str | None
    turn_sequence: int


P2_B4_35_INTENT_TYPES = (
    WallOfStolenIdentityCloneIntent,
    GyrusEtbCountersIntent,
    GyrusAttackReanimateIntent,
)


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------

def bind_p2_b4_35_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = str(raw_effect.get("op") or "")
    if op not in P2_B4_35_OPS:
        return None
    if raw_effect.get("p2_b4_35_version") != 1:
        raise SemanticNodeError(f"Unsupported p2_b4_35_version for {op}")

    bound = dict(raw_effect)
    controller = str(
        bound.get("_actor")
        or getattr(item, "controller", "")
        or ""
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
        if op == GYRUS_ETB_OP and "mana_spent" not in bound:
            for key in ("mana_spent_to_cast", "mana_spent", "total_mana_spent"):
                if key in item_ctx and item_ctx[key] is not None:
                    bound["mana_spent"] = int(item_ctx[key])
                    break
            else:
                if "x_value" in item_ctx and item_ctx["x_value"] is not None:
                    bound["mana_spent"] = max(0, 3 + int(item_ctx["x_value"]))
        if op == GYRUS_ATTACK_OP:
            if "defending_player" not in bound and item_ctx.get("defending_player"):
                bound["defending_player"] = str(item_ctx["defending_player"])
            if "target_ref" not in bound and item_ctx.get("target_ref"):
                bound["target_ref"] = str(item_ctx["target_ref"])
        if op == WALL_OF_STOLEN_IDENTITY_OP:
            if "chosen_ref" not in bound and item_ctx.get("chosen_ref"):
                bound["chosen_ref"] = str(item_ctx["chosen_ref"])

    return bound


# ---------------------------------------------------------------------------
# Executors
# ---------------------------------------------------------------------------

def _execute_wall_of_stolen_identity(
    sink: Any,
    intent: WallOfStolenIdentityCloneIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    wall = _card_by_ref(sink, intent.source_ref)
    if wall is None or not _on_battlefield(wall):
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
            WALL_OF_STOLEN_IDENTITY_DECLINED_EVENT,
            f"{WALL_OF_STOLEN_IDENTITY_NAME}: source not on battlefield",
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
            WALL_OF_STOLEN_IDENTITY_DECLINED_EVENT,
            f"{WALL_OF_STOLEN_IDENTITY_NAME}: entered without copying a creature",
            details,
        )
        return intent.actor, details

    target = _card_by_ref(sink, intent.chosen_ref)
    if (
        target is None
        or not _on_battlefield(target)
        or target.ref == wall.ref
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
            WALL_OF_STOLEN_IDENTITY_DECLINED_EVENT,
            f"{WALL_OF_STOLEN_IDENTITY_NAME}: chosen creature no longer legal",
            details,
        )
        return intent.actor, details

    # 1. Copy copiable values (CR 707.2) + Wall subtype + defender (CR 707.9b).
    copied_profile = _extract_copiable_profile(sink, target)
    copied_profile["type_line"] = _add_wall_subtype_to_type_line(
        copied_profile.get("type_line", "")
    )
    copied_profile["keywords"] = _add_defender_keyword(
        copied_profile.get("keywords", ())
    )

    wall_anns = _ensure_card_annotations_dict(wall)
    wall_anns["copied_characteristics"] = dict(copied_profile)
    wall_anns["copied_source_ref"] = str(target.ref)
    wall_anns["copied_source_object_id"] = str(getattr(target, "object_id", "") or "")

    # 2. Reflexive trigger (CR 603.12): tap copied creature & lock untap step.
    target.tapped = True
    wall_controller = _card_controller(wall) or intent.actor
    copied_controller = _card_controller(target)
    wall_oid = str(getattr(wall, "object_id", "") or "")
    target_oid = str(getattr(target, "object_id", "") or "")

    lock_rider = {
        "source_object_id": wall_oid,
        "source_ref": str(wall.ref),
        "controller": wall_controller,
        "copied_object_id": target_oid,
        "copied_ref": str(target.ref),
        "copied_controller": copied_controller,
        "turn_sequence": intent.turn_sequence,
        "does_not_untap": True,
    }
    copy_record = {
        "source_object_id": wall_oid,
        "source_ref": str(wall.ref),
        "controller": wall_controller,
        "copied_object_id": target_oid,
        "copied_ref": str(target.ref),
        "copied_profile": dict(copied_profile),
        "turn_sequence": intent.turn_sequence,
    }

    players = getattr(state, "players", None) or {}
    pstate = players.get(wall_controller) or players.get(intent.actor)
    if pstate is not None:
        _ensure_stats_list(pstate, WALL_OF_STOLEN_IDENTITY_LOCK_STATS_KEY).append(
            lock_rider
        )
        _ensure_stats_list(pstate, WALL_OF_STOLEN_IDENTITY_COPY_STATS_KEY).append(
            copy_record
        )
    _ensure_annotations_list(state).append(
        {
            "kind": WALL_OF_STOLEN_IDENTITY_ANNOTATION,
            **lock_rider,
        }
    )

    details = {
        "source_ref": str(wall.ref),
        "source_object_id": wall_oid,
        "chosen_ref": str(target.ref),
        "chosen_object_id": target_oid,
        "cloned": True,
        "tapped_copied_creature": bool(target.tapped),
        "copied_name": copied_profile["name"],
        "copied_type_line": copied_profile["type_line"],
        "copied_keywords": list(copied_profile["keywords"]),
        "copied_power": copied_profile["power"],
        "copied_toughness": copied_profile["toughness"],
        "turn_sequence": intent.turn_sequence,
    }
    _log_event(
        sink,
        wall_controller,
        WALL_OF_STOLEN_IDENTITY_EVENT,
        f"{WALL_OF_STOLEN_IDENTITY_NAME}: entered as a copy of {copied_profile['name'] or target.ref}, tapped it, and locked its untap step",
        details,
    )
    return wall_controller, details


def _execute_gyrus_etb_counters(
    sink: Any,
    intent: GyrusEtbCountersIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    gyrus = _card_by_ref(sink, intent.source_ref)
    if gyrus is None:
        raise SemanticNodeError(f"Gyrus source not found: {intent.source_ref}")

    amount = max(0, int(intent.mana_spent))
    counters = getattr(gyrus, "counters", None)
    if not isinstance(counters, dict):
        counters = dict(counters) if isinstance(counters, Mapping) else {}
        setattr(gyrus, "counters", counters)
    if amount > 0:
        counters["+1/+1"] = int(counters.get("+1/+1", 0) or 0) + amount

    controller = _card_controller(gyrus) or intent.actor
    gyrus_oid = str(getattr(gyrus, "object_id", "") or "")
    players = getattr(state, "players", None) or {}
    pstate = players.get(controller) or players.get(intent.actor)
    record = {
        "source_object_id": gyrus_oid,
        "source_ref": str(gyrus.ref),
        "controller": controller,
        "mana_spent": amount,
        "counters_added": amount,
        "total_plus_one_counters": int(counters.get("+1/+1", 0) or 0),
        "turn_sequence": intent.turn_sequence,
    }
    if pstate is not None:
        _ensure_stats_list(pstate, GYRUS_ETB_STATS_KEY).append(record)

    _log_event(
        sink,
        controller,
        GYRUS_ETB_EVENT,
        f"{GYRUS_NAME}: entered with {amount} +1/+1 counter(s)",
        record,
    )
    return controller, record


def _execute_gyrus_attack_reanimate(
    sink: Any,
    intent: GyrusAttackReanimateIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    gyrus = _card_by_ref(sink, intent.source_ref)
    if gyrus is None or not _on_battlefield(gyrus):
        details = {
            "source_ref": intent.source_ref,
            "target_ref": intent.target_ref,
            "reanimated": False,
            "reason": "source_not_on_battlefield",
            "turn_sequence": intent.turn_sequence,
        }
        _log_event(
            sink,
            intent.actor,
            GYRUS_ATTACK_DECLINED_EVENT,
            f"{GYRUS_NAME}: attack trigger resolved with no source on battlefield",
            details,
        )
        return intent.actor, details

    controller = _card_controller(gyrus) or intent.actor
    if not intent.target_ref:
        details = {
            "source_ref": str(gyrus.ref),
            "target_ref": None,
            "reanimated": False,
            "reason": "declined_or_no_legal_target",
            "turn_sequence": intent.turn_sequence,
        }
        _log_event(
            sink,
            controller,
            GYRUS_ATTACK_DECLINED_EVENT,
            f"{GYRUS_NAME}: player declined or had no legal graveyard creature to exile",
            details,
        )
        return controller, details

    target = _card_by_ref(sink, intent.target_ref)
    gyrus_power = _card_effective_power(sink, gyrus)
    target_power = _card_printed_power(sink, target) if target is not None else None
    if (
        target is None
        or not _in_graveyard(target)
        or _card_owner(target) != controller
        or not _is_creature_card(sink, target)
        or target_power is None
        or target_power >= gyrus_power
    ):
        details = {
            "source_ref": str(gyrus.ref),
            "target_ref": intent.target_ref,
            "gyrus_power": gyrus_power,
            "target_power": target_power,
            "reanimated": False,
            "reason": "target_no_longer_legal",
            "turn_sequence": intent.turn_sequence,
        }
        _log_event(
            sink,
            controller,
            GYRUS_ATTACK_DECLINED_EVENT,
            f"{GYRUS_NAME}: target creature card in graveyard is no longer legal",
            details,
        )
        return controller, details

    # Snapshot copiable profile before exiling.
    copied_profile = _extract_copiable_profile(sink, target)

    # Exile the target creature card via ZoneTransitionOwner.move_card.
    exiled_ok = _exile_card_safe(sink, target, exiling_controller=controller)
    if not exiled_ok:
        details = {
            "source_ref": str(gyrus.ref),
            "target_ref": str(target.ref),
            "reanimated": False,
            "reason": "exile_failed",
            "turn_sequence": intent.turn_sequence,
        }
        _log_event(
            sink,
            controller,
            GYRUS_ATTACK_DECLINED_EVENT,
            f"{GYRUS_NAME}: failed to exile target creature card",
            details,
        )
        return controller, details

    # Create a token that's a copy of that card, tapped and attacking.
    token_oid = _next_token_object_id(state)
    token_ref = f"token:{token_oid}"
    defending_player = intent.defending_player
    if not defending_player:
        gyrus_anns = getattr(gyrus, "annotations", None)
        if isinstance(gyrus_anns, Mapping):
            dp = gyrus_anns.get("defending_player")
            if dp:
                defending_player = str(dp)

    token = CardInstance(
        object_id=token_oid,
        ref=token_ref,
        oracle_id=copied_profile["oracle_id"] or GYRUS_ORACLE_ID,
        printed_name=copied_profile["name"] or str(getattr(target, "printed_name", "")),
        marked_damage=0,
        annotations={
            "is_token": True,
            "is_creature": True,
            "kind": GYRUS_TOKEN_ANNOTATION,
            "copied_characteristics": dict(copied_profile),
            "type_line": copied_profile["type_line"],
            "power": copied_profile["power"],
            "toughness": copied_profile["toughness"],
            "mana_cost": copied_profile["mana_cost"],
            "colors": list(copied_profile["colors"]),
            "keywords": list(copied_profile["keywords"]),
            "oracle_text": copied_profile["oracle_text"],
            "attacking": True,
            "defending_player": defending_player,
            "created_by_source_ref": str(gyrus.ref),
            "created_by_source_object_id": str(getattr(gyrus, "object_id", "") or ""),
            "copied_from_ref": str(target.ref),
        },
        zone="battlefield",
        owner=controller,
        controller=controller,
    )
    token.tapped = True
    token.is_token = True

    cards = getattr(state, "cards", None)
    if isinstance(cards, dict):
        cards[token_oid] = token
    players = getattr(state, "players", None) or {}
    pstate = players.get(controller) or players.get(intent.actor)
    if pstate is not None:
        zones = getattr(pstate, "zones", None)
        if isinstance(zones, dict):
            bf = zones.get("battlefield")
            if isinstance(bf, list) and token_oid not in bf:
                bf.append(token_oid)

    # Register CR 400.7-aware delayed trigger to exile the token at end of combat.
    delayed_rider = {
        "source_object_id": str(getattr(gyrus, "object_id", "") or ""),
        "source_ref": str(gyrus.ref),
        "token_object_id": token_oid,
        "token_ref": token_ref,
        "controller": controller,
        "turn_sequence": intent.turn_sequence,
        "exile_at": "end_of_combat",
    }
    if pstate is not None:
        _ensure_stats_list(pstate, GYRUS_DELAYED_EXILE_STATS_KEY).append(delayed_rider)
    _ensure_annotations_list(state).append(
        {
            "kind": GYRUS_TOKEN_ANNOTATION,
            **delayed_rider,
        }
    )

    details = {
        "source_ref": str(gyrus.ref),
        "source_object_id": str(getattr(gyrus, "object_id", "") or ""),
        "exiled_target_ref": str(target.ref),
        "exiled_target_object_id": str(getattr(target, "object_id", "") or ""),
        "gyrus_power": gyrus_power,
        "target_power": target_power,
        "token_object_id": token_oid,
        "token_ref": token_ref,
        "token_name": token.printed_name,
        "token_tapped": bool(token.tapped),
        "token_attacking": True,
        "defending_player": defending_player,
        "reanimated": True,
        "turn_sequence": intent.turn_sequence,
    }
    _log_event(
        sink,
        controller,
        GYRUS_ATTACK_EVENT,
        f"{GYRUS_NAME}: exiled {target.ref} and created tapped attacking copy token {token_ref}",
        details,
    )
    return controller, details


def execute_p2_b4_35_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, WallOfStolenIdentityCloneIntent):
        return _execute_wall_of_stolen_identity(sink, intent)
    if isinstance(intent, GyrusEtbCountersIntent):
        return _execute_gyrus_etb_counters(sink, intent)
    if isinstance(intent, GyrusAttackReanimateIntent):
        return _execute_gyrus_attack_reanimate(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b4_35 intent: {type(intent).__name__}")
