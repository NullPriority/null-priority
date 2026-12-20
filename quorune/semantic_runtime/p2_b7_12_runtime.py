"""Stage B runtime handlers, intents, and stack binders for P2 Batch 7
``p2-sb-312`` (``p2-b7-12``).

Cards covered:
1. Graven Lore (Snow Instant)
   - ``Scry X, where X is the amount of {S} spent to cast this spell, then draw
     three cards.``

2. Karfell Harbinger (Creature — Zombie Wizard)
   - ``{T}: Add {U}. Spend this mana only to foretell a card from your hand or
     cast an instant or sorcery spell.``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

GRAVEN_LORE_NAME = "Graven Lore"
GRAVEN_LORE_TEMPLATE_ID = "p2-b7-12-graven-lore-v1"
GRAVEN_LORE_OP = "p2_b7_12_graven_lore"
GRAVEN_LORE_HANDLER_ID = "choice.p2_b7_12.graven_lore.v1"
GRAVEN_LORE_CAPABILITY = "spell.graven_lore.snow_spent_scry_then_draw_three"
GRAVEN_LORE_EVENT = "p2.b7_12.graven_lore.resolved"
GRAVEN_LORE_STATS_KEY = "p2_b7_12_graven_lore_records"
GRAVEN_LORE_DRAW_COUNT = 3

KARFELL_HARBINGER_NAME = "Karfell Harbinger"
KARFELL_HARBINGER_TEMPLATE_ID = "p2-b7-12-karfell-harbinger-v1"
KARFELL_HARBINGER_OP = "p2_b7_12_karfell_harbinger"
KARFELL_HARBINGER_HANDLER_ID = "choice.p2_b7_12.karfell_harbinger.v1"
KARFELL_HARBINGER_CAPABILITY = "activated.karfell_harbinger.tap_add_u_foretell_or_instant_sorcery"
KARFELL_HARBINGER_EVENT = "p2.b7_12.karfell_harbinger.activated"
KARFELL_HARBINGER_STATS_KEY = "p2_b7_12_karfell_harbinger_records"
KARFELL_HARBINGER_MANA_KEY = "p2_b7_12_karfell_harbinger_restricted_mana"
KARFELL_HARBINGER_RESTRICTION = "foretell_or_instant_sorcery"
KARFELL_HARBINGER_ALLOWED_USES: tuple[str, ...] = ("foretell", "cast_instant", "cast_sorcery")

P2_B7_12_OPS: frozenset[str] = frozenset({GRAVEN_LORE_OP, KARFELL_HARBINGER_OP})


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
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    for card in cards.values():
        if str(getattr(card, "ref", "")) == ref:
            return card
    return None


def _card_by_oid(host_or_query: Any, oid: str) -> Any | None:
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    return cards.get(oid)


def _card_type_line(host_or_query: Any, card: Any) -> str:
    if card is None:
        return ""
    annotations = getattr(card, "annotations", None) or {}
    if isinstance(annotations, Mapping):
        ann_tl = annotations.get("type_line")
        if isinstance(ann_tl, str) and ann_tl.strip():
            return ann_tl
    oracle_id = getattr(card, "oracle_id", None)
    card_db = getattr(host_or_query, "card_db", None)
    if oracle_id and card_db is not None:
        by_oid = getattr(card_db, "by_oracle_id", None)
        if callable(by_oid):
            try:
                entry = by_oid(oracle_id)
                tl = getattr(entry, "type_line", None)
                if isinstance(tl, str) and tl.strip():
                    return tl
            except Exception:
                pass
    return ""


def _resolve_snow_mana_spent(effect: Mapping[str, Any], item: Any) -> int:
    for key in ("snow_mana_spent", "mana_spent_snow", "snow_spent"):
        raw = effect.get(key)
        if isinstance(raw, int) and not isinstance(raw, bool):
            return max(0, raw)
    context = getattr(item, "context", None)
    if isinstance(context, Mapping):
        for key in ("snow_mana_spent", "mana_spent_snow", "snow_spent"):
            raw = context.get(key)
            if isinstance(raw, int) and not isinstance(raw, bool):
                return max(0, raw)
        mana_spent = context.get("mana_spent")
        if isinstance(mana_spent, Mapping):
            s_val = mana_spent.get("S")
            if isinstance(s_val, int) and not isinstance(s_val, bool):
                return max(0, s_val)
    return 0


def _top_library_refs(host_or_query: Any, controller: str, count: int) -> tuple[str, ...]:
    if count <= 0:
        return ()
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    pstate = players.get(controller)
    if pstate is None:
        return ()
    zones = getattr(pstate, "zones", None) or {}
    library = zones.get("library") or []
    cards = getattr(state, "cards", None) or {}
    take = min(count, len(library))
    if take <= 0:
        return ()
    top_oids = list(reversed(library[-take:]))
    refs: list[str] = []
    for oid in top_oids:
        card = cards.get(oid)
        if card is not None:
            refs.append(str(getattr(card, "ref", oid)))
    return tuple(refs)


def _has_summoning_sickness(host_or_query: Any, card: Any) -> bool:
    annotations = getattr(card, "annotations", None) or {}
    if isinstance(annotations, Mapping):
        keywords = annotations.get("keywords") or ()
        if any(str(kw).lower() == "haste" for kw in keywords):
            return False
        if annotations.get("has_haste") is True:
            return False
    turn_seq = _current_turn_sequence(host_or_query)
    entered_seq = getattr(card, "entered_battlefield_turn_sequence", None)
    if isinstance(entered_seq, int) and not isinstance(entered_seq, bool):
        if entered_seq == turn_seq and turn_seq > 0:
            acquired = getattr(card, "acquired_control_turn_count", None)
            if not (isinstance(acquired, int) and acquired >= 1):
                return True
    return False


def can_spend_karfell_harbinger_mana(
    purpose: str,
    card_or_type: Any = None,
    host_or_query: Any = None,
) -> bool:
    """CR 106.6 check for Karfell Harbinger's restricted blue mana."""
    norm = str(purpose or "").strip().lower()
    if norm == "foretell":
        return True
    if norm in ("cast_instant", "cast_sorcery"):
        return True
    if norm in ("cast", "cast_spell") and card_or_type is not None:
        if isinstance(card_or_type, str):
            tl = card_or_type
        else:
            tl = _card_type_line(host_or_query, card_or_type)
        if tl:
            types, _subtypes, _supertypes = type_parts(tl)
            return "instant" in types or "sorcery" in types
    return False


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class GravenLoreResolveIntent:
    controller: str
    source_ref: str
    scry_count: int
    top_refs: tuple[str, ...]
    bottom_refs: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class KarfellHarbingerManaIntent:
    controller: str
    source_ref: str
    source_object_id: str


P2_B7_12_INTENT_TYPES: tuple[type, ...] = (
    GravenLoreResolveIntent,
    KarfellHarbingerManaIntent,
)


# ---------------------------------------------------------------------------
# Execution
# ---------------------------------------------------------------------------

def _execute_graven_lore_resolve(
    sink: Any,
    intent: GravenLoreResolveIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    pstate = players.get(intent.controller)
    if pstate is None:
        raise SemanticNodeError(f"Unknown controller for {GRAVEN_LORE_NAME}: {intent.controller!r}")
    zones = getattr(pstate, "zones", None)
    if not isinstance(zones, dict):
        raise SemanticNodeError(f"Player {intent.controller!r} has no zones mapping")
    library = zones.setdefault("library", [])
    hand = zones.setdefault("hand", [])
    cards = getattr(state, "cards", None) or {}

    scry_set_refs = list(intent.top_refs) + list(intent.bottom_refs)
    scry_oids_by_ref: dict[str, str] = {}
    for oid in list(library):
        card = cards.get(oid)
        if card is not None:
            ref = str(getattr(card, "ref", oid))
            if ref in scry_set_refs:
                scry_oids_by_ref[ref] = oid

    for ref in intent.bottom_refs:
        oid = scry_oids_by_ref.get(ref)
        if oid is not None and oid in library:
            library.remove(oid)
            library.insert(0, oid)

    for ref in reversed(intent.top_refs):
        oid = scry_oids_by_ref.get(ref)
        if oid is not None and oid in library:
            library.remove(oid)
            library.append(oid)

    drawn_refs: list[str] = []
    drawn_oids: list[str] = []
    for _ in range(GRAVEN_LORE_DRAW_COUNT):
        if not library:
            break
        drawn_oid = library.pop()
        drawn_card = cards.get(drawn_oid)
        if drawn_card is not None:
            drawn_card.zone = "hand"
            drawn_refs.append(str(getattr(drawn_card, "ref", drawn_oid)))
        else:
            drawn_refs.append(drawn_oid)
        hand.append(drawn_oid)
        drawn_oids.append(drawn_oid)

    details: dict[str, Any] = {
        "card_name": GRAVEN_LORE_NAME,
        "controller": intent.controller,
        "source_ref": intent.source_ref,
        "scry_count": intent.scry_count,
        "top_refs": list(intent.top_refs),
        "bottom_refs": list(intent.bottom_refs),
        "drawn_count": len(drawn_oids),
        "drawn_refs": drawn_refs,
    }
    _ensure_stats_list(pstate, GRAVEN_LORE_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        GRAVEN_LORE_EVENT,
        f"{GRAVEN_LORE_NAME}: scried {intent.scry_count} "
        f"(top={len(intent.top_refs)}, bottom={len(intent.bottom_refs)}), "
        f"drew {len(drawn_oids)} card(s)",
        details,
    )
    return intent.controller, details


def _execute_karfell_harbinger_mana(
    sink: Any,
    intent: KarfellHarbingerManaIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    pstate = players.get(intent.controller)
    if pstate is None:
        raise SemanticNodeError(
            f"Unknown controller for {KARFELL_HARBINGER_NAME}: {intent.controller!r}"
        )

    source_card = None
    if intent.source_object_id:
        source_card = _card_by_oid(sink, intent.source_object_id)
    if source_card is None and intent.source_ref:
        source_card = _card_by_ref(sink, intent.source_ref)

    if source_card is not None:
        if getattr(source_card, "zone", None) != "battlefield":
            raise SemanticNodeError(
                f"{KARFELL_HARBINGER_NAME} must be on the battlefield to activate"
            )
        if getattr(source_card, "controller", None) != intent.controller:
            raise SemanticNodeError(
                f"{KARFELL_HARBINGER_NAME} is not controlled by {intent.controller!r}"
            )
        if getattr(source_card, "tapped", False) is True:
            raise SemanticNodeError(f"{KARFELL_HARBINGER_NAME} is already tapped")
        if _has_summoning_sickness(sink, source_card):
            raise SemanticNodeError(
                f"{KARFELL_HARBINGER_NAME} has summoning sickness and cannot tap"
            )
        source_card.tapped = True

    mana_pool = getattr(pstate, "mana_pool", None)
    if not isinstance(mana_pool, dict):
        mana_pool = {}
        pstate.mana_pool = mana_pool
    mana_pool["U"] = int(mana_pool.get("U", 0) or 0) + 1

    mana_record: dict[str, Any] = {
        "color": "U",
        "amount": 1,
        "restriction": KARFELL_HARBINGER_RESTRICTION,
        "allowed_uses": list(KARFELL_HARBINGER_ALLOWED_USES),
        "source_ref": intent.source_ref,
        "source_object_id": intent.source_object_id,
    }
    _ensure_stats_list(pstate, KARFELL_HARBINGER_MANA_KEY).append(dict(mana_record))

    details: dict[str, Any] = {
        "card_name": KARFELL_HARBINGER_NAME,
        "controller": intent.controller,
        "source_ref": intent.source_ref,
        "source_object_id": intent.source_object_id,
        "added_mana": {"U": 1},
        "restriction": KARFELL_HARBINGER_RESTRICTION,
        "allowed_uses": list(KARFELL_HARBINGER_ALLOWED_USES),
    }
    _ensure_stats_list(pstate, KARFELL_HARBINGER_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        KARFELL_HARBINGER_EVENT,
        f"{KARFELL_HARBINGER_NAME}: added {{U}} (restricted to foretell or instant/sorcery)",
        details,
    )
    return intent.controller, details


def execute_p2_b7_12_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, GravenLoreResolveIntent):
        return _execute_graven_lore_resolve(sink, intent)
    if isinstance(intent, KarfellHarbingerManaIntent):
        return _execute_karfell_harbinger_mana(sink, intent)
    raise TypeError(f"Unsupported p2_b7_12 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b7_12_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B7_12_OPS:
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
    if op == GRAVEN_LORE_OP:
        bound["snow_mana_spent"] = _resolve_snow_mana_spent(raw_effect, item)
    return bound
