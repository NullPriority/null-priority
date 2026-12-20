"""Stage B runtime handlers, intents, and stack binders for P2 Batch 4
``p2-sb-153`` (``p2-b4-33``).

Cards covered:
1. Prismatic Strands (``8e414ad6-ba19-44a1-a291-2e420734a6dd``)
   - ``Prevent all damage that sources of the color of your choice would deal
     this turn.``
   - ``Flashback—Tap an untapped white creature you control.``

2. Rayami, First of the Fallen (``f196ae91-be5c-461b-a69f-aecb538923b4``)
   - ``If a nontoken creature would die, exile that card with a blood counter
     on it instead.``
   - ``As long as an exiled creature card with a blood counter on it has
     flying, Rayami has flying. The same is true for first strike, double
     strike, deathtouch, haste, hexproof, indestructible, lifelink, menace,
     protection, reach, trample, and vigilance.``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterable, Mapping

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

PRISMATIC_STRANDS_ORACLE_ID = "8e414ad6-ba19-44a1-a291-2e420734a6dd"
PRISMATIC_STRANDS_NAME = "Prismatic Strands"

PRISMATIC_STRANDS_PREVENT_CAPABILITY = (
    "spell.prismatic_strands.prevent_damage_by_chosen_color"
)
PRISMATIC_STRANDS_PREVENT_TEMPLATE_ID = (
    "p2-b4-33-prismatic-strands-prevent-color-v1"
)
PRISMATIC_STRANDS_PREVENT_OP = "p2_b4_33_prismatic_strands_prevent"
PRISMATIC_STRANDS_PREVENT_HANDLER_ID = (
    "choice.p2_b4_33.prismatic_strands_prevent.v1"
)
PRISMATIC_STRANDS_PREVENT_EVENT = "p2.b4_33.prismatic_strands.prevent_installed"
PRISMATIC_STRANDS_SHIELD_STATS_KEY = "p2_b4_33_prismatic_strands_shields"
PRISMATIC_STRANDS_ANNOTATION = "p2_b4_33_prismatic_strands"

PRISMATIC_STRANDS_FLASHBACK_CAPABILITY = (
    "keyword.prismatic_strands.flashback_tap_white_creature"
)
PRISMATIC_STRANDS_FLASHBACK_TEMPLATE_ID = (
    "p2-b4-33-prismatic-strands-flashback-v1"
)
PRISMATIC_STRANDS_FLASHBACK_OP = "p2_b4_33_prismatic_strands_flashback"
PRISMATIC_STRANDS_FLASHBACK_HANDLER_ID = (
    "choice.p2_b4_33.prismatic_strands_flashback.v1"
)
PRISMATIC_STRANDS_FLASHBACK_EVENT = "p2.b4_33.prismatic_strands.flashback_paid"
PRISMATIC_STRANDS_FLASHBACK_EXILE_EVENT = (
    "p2.b4_33.prismatic_strands.flashback_exiled"
)
PRISMATIC_STRANDS_FLASHBACK_STATS_KEY = "p2_b4_33_prismatic_strands_flashback"

LEGAL_COLORS: tuple[str, ...] = ("white", "blue", "black", "red", "green")
_COLOR_ALIASES: dict[str, str] = {
    "w": "white",
    "white": "white",
    "u": "blue",
    "blue": "blue",
    "b": "black",
    "black": "black",
    "r": "red",
    "red": "red",
    "g": "green",
    "green": "green",
}

RAYAMI_ORACLE_ID = "f196ae91-be5c-461b-a69f-aecb538923b4"
RAYAMI_NAME = "Rayami, First of the Fallen"

RAYAMI_REPLACE_CAPABILITY = (
    "replacement.rayami.nontoken_death_exile_blood_counter"
)
RAYAMI_REPLACE_TEMPLATE_ID = "p2-b4-33-rayami-death-replacement-v1"
RAYAMI_REPLACE_OP = "p2_b4_33_rayami_death_replacement"
RAYAMI_REPLACE_HANDLER_ID = "choice.p2_b4_33.rayami_death_replacement.v1"
RAYAMI_REPLACE_EVENT = "p2.b4_33.rayami.death_replaced"

RAYAMI_KEYWORD_CAPABILITY = "static.rayami.exiled_blood_counter_keywords"
RAYAMI_KEYWORD_TEMPLATE_ID = "p2-b4-33-rayami-keyword-share-v1"
RAYAMI_KEYWORD_OP = "p2_b4_33_rayami_keyword_share"
RAYAMI_KEYWORD_HANDLER_ID = "choice.p2_b4_33.rayami_keyword_share.v1"
RAYAMI_KEYWORD_EVENT = "p2.b4_33.rayami.keywords_evaluated"
RAYAMI_STATS_KEY = "p2_b4_33_rayami_state"
RAYAMI_BLOOD_COUNTER = "blood"

RAYAMI_TRACKED_KEYWORDS: tuple[str, ...] = (
    "flying",
    "first strike",
    "double strike",
    "deathtouch",
    "haste",
    "hexproof",
    "indestructible",
    "lifelink",
    "menace",
    "protection",
    "reach",
    "trample",
    "vigilance",
)

P2_B4_33_ORACLE_IDS: dict[str, str] = {
    PRISMATIC_STRANDS_NAME: PRISMATIC_STRANDS_ORACLE_ID,
    RAYAMI_NAME: RAYAMI_ORACLE_ID,
}

P2_B4_33_OPS: frozenset[str] = frozenset(
    {
        PRISMATIC_STRANDS_PREVENT_OP,
        PRISMATIC_STRANDS_FLASHBACK_OP,
        RAYAMI_REPLACE_OP,
        RAYAMI_KEYWORD_OP,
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
    return next(
        (card for card in state.cards.values() if card.ref == ref),
        None,
    )


def _card_by_object_id_or_ref(host_or_query: Any, identifier: str) -> Any | None:
    if not identifier:
        return None
    state = _resolve_state(host_or_query)
    card = state.cards.get(identifier)
    if card is not None:
        return card
    return _card_by_ref(host_or_query, identifier)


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


def _is_creature(host_or_query: Any, card: Any) -> bool:
    tl = _card_type_line(host_or_query, card)
    if not tl:
        return False
    types, _subtypes, _supertypes = type_parts(tl)
    return "creature" in types


def _on_battlefield(card: Any) -> bool:
    return getattr(card, "zone", None) == "battlefield"


def _in_exile(card: Any) -> bool:
    return getattr(card, "zone", None) == "exile"


def _in_graveyard(card: Any) -> bool:
    return getattr(card, "zone", None) == "graveyard"


def _card_controller(card: Any) -> str:
    return str(getattr(card, "controller", None) or getattr(card, "owner", None) or "")


def _is_token(card: Any) -> bool:
    if bool(getattr(card, "is_token", False)):
        return True
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping) and bool(ann.get("is_token")):
        return True
    return False


def _normalize_color(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    key = value.strip().lower()
    return _COLOR_ALIASES.get(key)


def _card_colors(host_or_query: Any, card: Any) -> frozenset[str]:
    raw: list[Any] = []
    eff = getattr(host_or_query, "_effective_card_data", None)
    if callable(eff):
        data = eff(card)
        if isinstance(data, Mapping):
            c = data.get("colors")
            if isinstance(c, (list, tuple, set, frozenset)):
                raw.extend(c)
    if not raw:
        c = getattr(card, "colors", None)
        if isinstance(c, (list, tuple, set, frozenset)):
            raw.extend(c)
    if not raw:
        ann = getattr(card, "annotations", None)
        if isinstance(ann, Mapping):
            c = ann.get("colors")
            if isinstance(c, (list, tuple, set, frozenset)):
                raw.extend(c)
    normalized = set()
    for item in raw:
        norm = _normalize_color(item)
        if norm is not None:
            normalized.add(norm)
    return frozenset(normalized)


def _card_is_white(host_or_query: Any, card: Any) -> bool:
    return "white" in _card_colors(host_or_query, card)


def _is_tapped(card: Any) -> bool:
    return bool(getattr(card, "tapped", False))


def _card_counters(card: Any) -> dict[str, int]:
    counters = getattr(card, "counters", None)
    if isinstance(counters, Mapping):
        return {str(k).lower(): int(v) for k, v in counters.items() if int(v) > 0}
    return {}


def _card_keywords(host_or_query: Any, card: Any) -> tuple[str, ...]:
    raw: list[str] = []
    eff = getattr(host_or_query, "_effective_card_data", None)
    if callable(eff):
        data = eff(card)
        if isinstance(data, Mapping):
            kw = data.get("keywords")
            if isinstance(kw, (list, tuple, set, frozenset)):
                raw.extend(str(k) for k in kw if k)
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        kw = ann.get("keywords")
        if isinstance(kw, (list, tuple, set, frozenset)):
            raw.extend(str(k) for k in kw if k)
    kw_attr = getattr(card, "keywords", None)
    if isinstance(kw_attr, (list, tuple, set, frozenset)):
        raw.extend(str(k) for k in kw_attr if k)
    oracle_text = ""
    if callable(eff):
        data = eff(card)
        if isinstance(data, Mapping):
            oracle_text = str(data.get("oracle_text") or "")
    if not oracle_text and isinstance(ann, Mapping):
        oracle_text = str(ann.get("oracle_text") or "")
    lower_text = oracle_text.lower()
    for tracked in RAYAMI_TRACKED_KEYWORDS:
        if tracked == "protection":
            if "protection from " in lower_text:
                raw.append("protection")
        elif tracked in lower_text:
            raw.append(tracked)
    seen: set[str] = set()
    result: list[str] = []
    for k in raw:
        norm = k.strip().lower()
        if norm and norm not in seen:
            seen.add(norm)
            result.append(norm)
    return tuple(result)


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
        return
    state = _resolve_state(sink)
    events = getattr(state, "events", None)
    if isinstance(events, list):
        from ..events import Event

        events.append(
            Event(
                code=code,
                summary=summary,
                details=dict(details),
                turn_sequence=_current_turn_sequence(state),
            )
        )


def _ensure_annotations_list(state: Any) -> list[dict[str, Any]]:
    annotations = getattr(state, "annotations", None)
    if not isinstance(annotations, list):
        annotations = list(annotations or ())
        state.annotations = annotations
    return annotations


def _ensure_stats_list(player_state: Any, key: str) -> list[dict[str, Any]]:
    stats = getattr(player_state, "stats", None)
    if not isinstance(stats, dict):
        stats = dict(stats or {})
        player_state.stats = stats
    entries = stats.get(key)
    if not isinstance(entries, list):
        entries = list(entries or ())
        stats[key] = entries
    return entries


# ---------------------------------------------------------------------------
# Prismatic Strands runtime queries & helpers
# ---------------------------------------------------------------------------

def active_prismatic_strands_colors(
    host_or_query: Any,
    *,
    turn_sequence: int | None = None,
) -> tuple[str, ...]:
    """Return distinct colors currently shielded by Prismatic Strands this turn."""
    state = _resolve_state(host_or_query)
    t_seq = _current_turn_sequence(state) if turn_sequence is None else turn_sequence
    colors: list[str] = []
    seen: set[str] = set()
    players = getattr(state, "players", None) or {}
    for pstate in players.values():
        stats = getattr(pstate, "stats", None)
        if not isinstance(stats, Mapping):
            continue
        entries = stats.get(PRISMATIC_STRANDS_SHIELD_STATS_KEY)
        if not isinstance(entries, list):
            continue
        for entry in entries:
            if not isinstance(entry, Mapping):
                continue
            if entry.get("turn_sequence") != t_seq:
                continue
            norm = _normalize_color(entry.get("color"))
            if norm is not None and norm not in seen:
                seen.add(norm)
                colors.append(norm)
    return tuple(colors)


def should_prevent_damage_from_source(
    host_or_query: Any,
    *,
    source_ref: str | None = None,
    source_colors: Iterable[str] = (),
    turn_sequence: int | None = None,
) -> bool:
    """CR 615.1 / 615.7: True if an active Prismatic Strands shield prevents
    damage from the given source this turn.
    """
    shielded = set(
        active_prismatic_strands_colors(host_or_query, turn_sequence=turn_sequence)
    )
    if not shielded:
        return False
    colors: set[str] = set()
    for c in source_colors:
        norm = _normalize_color(c)
        if norm is not None:
            colors.add(norm)
    if source_ref:
        card = _card_by_object_id_or_ref(host_or_query, source_ref)
        if card is not None:
            colors |= set(_card_colors(host_or_query, card))
    return bool(colors & shielded)


def prevent_damage_with_prismatic_strands(
    host_or_query: Any,
    *,
    source_ref: str | None = None,
    source_colors: Iterable[str] = (),
    damage_amount: int = 0,
    turn_sequence: int | None = None,
) -> int:
    """Return unprevented damage remaining after applying Prismatic Strands shields."""
    if damage_amount <= 0:
        return 0
    if should_prevent_damage_from_source(
        host_or_query,
        source_ref=source_ref,
        source_colors=source_colors,
        turn_sequence=turn_sequence,
    ):
        return 0
    return int(damage_amount)


def clear_expired_prismatic_strands_shields(
    state: Any,
    *,
    current_turn_sequence: int,
) -> int:
    """Remove Prismatic Strands shields from earlier turns."""
    removed = 0
    players = getattr(state, "players", None) or {}
    for pstate in players.values():
        stats = getattr(pstate, "stats", None)
        if not isinstance(stats, dict):
            continue
        entries = stats.get(PRISMATIC_STRANDS_SHIELD_STATS_KEY)
        if not isinstance(entries, list):
            continue
        kept = [
            e
            for e in entries
            if isinstance(e, Mapping)
            and e.get("turn_sequence") == current_turn_sequence
        ]
        removed += len(entries) - len(kept)
        stats[PRISMATIC_STRANDS_SHIELD_STATS_KEY] = kept
    return removed


def legal_flashback_white_creatures(
    host_or_query: Any,
    controller: str,
) -> tuple[Any, ...]:
    """Return untapped white creatures on the battlefield controlled by ``controller``."""
    state = _resolve_state(host_or_query)
    creatures = [
        card
        for card in state.cards.values()
        if _on_battlefield(card)
        and _card_controller(card) == controller
        and _is_creature(host_or_query, card)
        and _card_is_white(host_or_query, card)
        and not _is_tapped(card)
    ]
    creatures.sort(key=lambda c: str(getattr(c, "ref", "")))
    return tuple(creatures)


def can_cast_prismatic_strands_flashback(
    host_or_query: Any,
    card_ref: str,
    controller: str,
) -> bool:
    """CR 702.34a: True if ``card_ref`` is in ``controller``'s graveyard and
    they control an untapped white creature to pay flashback cost.
    """
    card = _card_by_ref(host_or_query, card_ref)
    if card is None or not _in_graveyard(card):
        return False
    owner = str(getattr(card, "owner", None) or "")
    if owner and owner != controller:
        return False
    return bool(legal_flashback_white_creatures(host_or_query, controller))


def exile_prismatic_strands_after_flashback(
    sink: Any,
    card_ref: str,
    controller: str,
) -> bool:
    """CR 702.34a: If ``card_ref`` was cast via flashback, exile it instead of
    putting it anywhere else as it leaves the stack.
    """
    state = _resolve_state(sink)
    card = _card_by_ref(sink, card_ref)
    if card is None:
        return False
    players = getattr(state, "players", None) or {}
    pstate = players.get(controller)
    if pstate is None:
        return False
    stats = getattr(pstate, "stats", None)
    if not isinstance(stats, dict):
        return False
    entries = stats.get(PRISMATIC_STRANDS_FLASHBACK_STATS_KEY)
    if not isinstance(entries, list):
        return False
    matched_idx = None
    for idx, entry in enumerate(entries):
        if (
            isinstance(entry, Mapping)
            and entry.get("source_ref") == card.ref
            and not entry.get("exiled")
        ):
            matched_idx = idx
            break
    if matched_idx is None:
        return False

    _exile_card_via_owner(sink, card, exiling_controller=controller)
    entries[matched_idx] = {**dict(entries[matched_idx]), "exiled": True}
    _log_event(
        sink,
        controller,
        PRISMATIC_STRANDS_FLASHBACK_EXILE_EVENT,
        f"{PRISMATIC_STRANDS_NAME}: exiled after flashback resolution (CR 702.34a)",
        {
            "source_ref": str(card.ref),
            "controller": controller,
        },
    )
    return True


def _exile_card_via_owner(
    sink: Any,
    card: Any,
    *,
    exiling_controller: str,
) -> None:
    try:
        from ..zone_transitions import ZoneTransitionOwner

        if isinstance(sink, ZoneTransitionOwner):
            sink.move_card(
                card.object_id,
                "exile",
                exiling_controller=exiling_controller,
            )
            return
        owner = getattr(sink, "zone_transitions", None)
        if owner is not None and hasattr(owner, "move_card"):
            owner.move_card(
                card.object_id,
                "exile",
                exiling_controller=exiling_controller,
            )
            return
    except Exception:
        pass

    move_fn = getattr(sink, "move_card", None)
    if callable(move_fn):
        move_fn(card.object_id, "exile", controller=exiling_controller)
        return

    state = _resolve_state(sink)
    old_zone = getattr(card, "zone", None)
    players = getattr(state, "players", None) or {}
    if old_zone and old_zone != "exile":
        for p in players.values():
            z = (getattr(p, "zones", None) or {}).get(old_zone)
            if isinstance(z, list) and card.object_id in z:
                z.remove(card.object_id)
    dest_player = players.get(str(getattr(card, "owner", None) or exiling_controller))
    if dest_player is not None:
        exile = (getattr(dest_player, "zones", None) or {}).setdefault("exile", [])
        if card.object_id not in exile:
            exile.append(card.object_id)
    card.zone = "exile"


# ---------------------------------------------------------------------------
# Rayami, First of the Fallen runtime queries & helpers
# ---------------------------------------------------------------------------

def rayami_should_replace_death(
    host_or_query: Any,
    rayami_ref: str,
    dying_card_ref: str,
) -> bool:
    """CR 614.1a: While Rayami is on the battlefield, if a nontoken creature
    would die, replace that death with exiling it with a blood counter.
    """
    rayami = _card_by_ref(host_or_query, rayami_ref)
    if rayami is None or not _on_battlefield(rayami):
        return False
    dying = _card_by_ref(host_or_query, dying_card_ref)
    if dying is None or not _on_battlefield(dying):
        return False
    if _is_token(dying):
        return False
    return _is_creature(host_or_query, dying)


def exiled_creature_cards_with_blood_counters(
    host_or_query: Any,
) -> tuple[Any, ...]:
    """Return all exiled creature cards across all players that have at least
    one blood counter on them.
    """
    state = _resolve_state(host_or_query)
    result = [
        card
        for card in state.cards.values()
        if _in_exile(card)
        and _card_counters(card).get(RAYAMI_BLOOD_COUNTER, 0) > 0
        and _is_creature(host_or_query, card)
    ]
    result.sort(key=lambda c: str(getattr(c, "ref", "")))
    return tuple(result)


def rayami_granted_keywords(
    host_or_query: Any,
    rayami_ref: str,
) -> tuple[str, ...]:
    """CR 604.2 / 613.1f: Return tracked keywords granted to Rayami by exiled
    creature cards with blood counters on them.
    """
    rayami = _card_by_ref(host_or_query, rayami_ref)
    if rayami is None or not _on_battlefield(rayami):
        return ()
    found: set[str] = set()
    for card in exiled_creature_cards_with_blood_counters(host_or_query):
        kws = _card_keywords(host_or_query, card)
        for kw in kws:
            if kw in RAYAMI_TRACKED_KEYWORDS:
                found.add(kw)
            elif kw.startswith("protection "):
                found.add("protection")
    return tuple(kw for kw in RAYAMI_TRACKED_KEYWORDS if kw in found)


def rayami_has_keyword(
    host_or_query: Any,
    rayami_ref: str,
    keyword: str,
) -> bool:
    """Return True if Rayami currently gains ``keyword`` from an exiled
    creature card with a blood counter on it.
    """
    norm = keyword.strip().lower()
    if norm.startswith("protection "):
        norm = "protection"
    return norm in rayami_granted_keywords(host_or_query, rayami_ref)


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class PrismaticStrandsPreventIntent:
    actor: str
    source_ref: str
    color: str
    turn_sequence: int


@dataclass(frozen=True, slots=True)
class PrismaticStrandsFlashbackIntent:
    actor: str
    source_ref: str
    creature_ref: str


@dataclass(frozen=True, slots=True)
class RayamiDeathReplacementIntent:
    actor: str
    source_ref: str
    dying_card_ref: str


@dataclass(frozen=True, slots=True)
class RayamiKeywordShareIntent:
    actor: str
    source_ref: str


P2_B4_33_INTENT_TYPES: tuple[type, ...] = (
    PrismaticStrandsPreventIntent,
    PrismaticStrandsFlashbackIntent,
    RayamiDeathReplacementIntent,
    RayamiKeywordShareIntent,
)


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b4_33_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B4_33_OPS:
        return None
    if raw_effect.get("p2_b4_33_version") != 1:
        raise SemanticNodeError(f"Unsupported p2_b4_33_version for {op}")

    actor = str(
        raw_effect.get("_actor")
        or getattr(item, "controller", None)
        or ""
    )
    source_ref = str(
        raw_effect.get("_source_ref")
        or getattr(item, "source_object_id", None)
        or getattr(item, "ref", None)
        or ""
    )
    bound = dict(raw_effect)
    bound["_actor"] = actor
    bound["_source_ref"] = source_ref

    ctx = getattr(item, "context", None) or {}
    if op == PRISMATIC_STRANDS_PREVENT_OP:
        if "color" not in bound and "color" in ctx:
            bound["color"] = str(ctx["color"])
    elif op == PRISMATIC_STRANDS_FLASHBACK_OP:
        if "creature_ref" not in bound and "creature_ref" in ctx:
            bound["creature_ref"] = str(ctx["creature_ref"])
    elif op == RAYAMI_REPLACE_OP:
        if "dying_card_ref" not in bound and "dying_card_ref" in ctx:
            bound["dying_card_ref"] = str(ctx["dying_card_ref"])
    return bound


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def _execute_prismatic_strands_prevent(
    sink: Any,
    intent: PrismaticStrandsPreventIntent,
) -> tuple[str, dict[str, Any]]:
    norm_color = _normalize_color(intent.color)
    if norm_color is None:
        raise SemanticNodeError(
            f"Invalid color for {PRISMATIC_STRANDS_NAME}: {intent.color!r}"
        )
    state = _resolve_state(sink)
    player = (getattr(state, "players", None) or {}).get(intent.actor)
    shield = {
        "source_ref": intent.source_ref,
        "controller": intent.actor,
        "color": norm_color,
        "turn_sequence": int(intent.turn_sequence),
    }
    if player is not None:
        entries = _ensure_stats_list(player, PRISMATIC_STRANDS_SHIELD_STATS_KEY)
        entries.append(shield)
    annotations = _ensure_annotations_list(state)
    annotations.append({"kind": PRISMATIC_STRANDS_ANNOTATION, **shield})

    details = {
        "source_ref": intent.source_ref,
        "color": norm_color,
        "turn_sequence": int(intent.turn_sequence),
    }
    _log_event(
        sink,
        intent.actor,
        PRISMATIC_STRANDS_PREVENT_EVENT,
        f"{PRISMATIC_STRANDS_NAME}: preventing all damage from {norm_color} sources this turn",
        details,
    )
    return intent.actor, details


def _execute_prismatic_strands_flashback(
    sink: Any,
    intent: PrismaticStrandsFlashbackIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    creature = _card_by_ref(sink, intent.creature_ref)
    if creature is None or not _on_battlefield(creature):
        raise SemanticNodeError(
            f"{PRISMATIC_STRANDS_NAME} flashback requires a battlefield white creature"
        )
    if _card_controller(creature) != intent.actor:
        raise SemanticNodeError(
            f"{PRISMATIC_STRANDS_NAME} flashback requires a creature you control"
        )
    if not _is_creature(sink, creature) or not _card_is_white(sink, creature):
        raise SemanticNodeError(
            f"{PRISMATIC_STRANDS_NAME} flashback requires a white creature"
        )
    if _is_tapped(creature):
        raise SemanticNodeError(
            f"{PRISMATIC_STRANDS_NAME} flashback requires an untapped white creature"
        )

    creature.tapped = True
    player = (getattr(state, "players", None) or {}).get(intent.actor)
    if player is not None:
        entries = _ensure_stats_list(player, PRISMATIC_STRANDS_FLASHBACK_STATS_KEY)
        entries.append(
            {
                "source_ref": intent.source_ref,
                "controller": intent.actor,
                "tapped_creature_ref": str(creature.ref),
                "exile_on_leave_stack": True,
                "exiled": False,
                "turn_sequence": _current_turn_sequence(state),
            }
        )

    details = {
        "source_ref": intent.source_ref,
        "tapped_creature_ref": str(creature.ref),
        "exile_on_leave_stack": True,
    }
    _log_event(
        sink,
        intent.actor,
        PRISMATIC_STRANDS_FLASHBACK_EVENT,
        f"{PRISMATIC_STRANDS_NAME}: flashback cost paid by tapping {creature.ref}",
        details,
    )
    return intent.actor, details


def _execute_rayami_death_replacement(
    sink: Any,
    intent: RayamiDeathReplacementIntent,
) -> tuple[str, dict[str, Any]]:
    replaced = rayami_should_replace_death(
        sink,
        intent.source_ref,
        intent.dying_card_ref,
    )
    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "dying_card_ref": intent.dying_card_ref,
        "replaced": replaced,
        "counter_type": RAYAMI_BLOOD_COUNTER if replaced else None,
        "blood_counter_count": 0,
    }
    if replaced:
        dying = _card_by_ref(sink, intent.dying_card_ref)
        assert dying is not None
        _exile_card_via_owner(sink, dying, exiling_controller=intent.actor)
        counters = getattr(dying, "counters", None)
        if not isinstance(counters, dict):
            counters = dict(counters or {})
            dying.counters = counters
        counters[RAYAMI_BLOOD_COUNTER] = int(counters.get(RAYAMI_BLOOD_COUNTER, 0)) + 1
        details["blood_counter_count"] = counters[RAYAMI_BLOOD_COUNTER]

        _log_event(
            sink,
            intent.actor,
            RAYAMI_REPLACE_EVENT,
            f"{RAYAMI_NAME}: exiled {intent.dying_card_ref} with a blood counter instead of dying",
            details,
        )
    return intent.actor, details


def _execute_rayami_keyword_share(
    sink: Any,
    intent: RayamiKeywordShareIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    granted = rayami_granted_keywords(sink, intent.source_ref)
    player = (getattr(state, "players", None) or {}).get(intent.actor)
    if player is not None:
        entries = _ensure_stats_list(player, RAYAMI_STATS_KEY)
        entries.append(
            {
                "ability": "keyword_share",
                "source_ref": intent.source_ref,
                "granted_keywords": list(granted),
                "turn_sequence": _current_turn_sequence(state),
            }
        )
    details = {
        "source_ref": intent.source_ref,
        "granted_keywords": granted,
    }
    _log_event(
        sink,
        intent.actor,
        RAYAMI_KEYWORD_EVENT,
        f"{RAYAMI_NAME}: granted keywords={granted}",
        details,
    )
    return intent.actor, details


def execute_p2_b4_33_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, PrismaticStrandsPreventIntent):
        return _execute_prismatic_strands_prevent(sink, intent)
    if isinstance(intent, PrismaticStrandsFlashbackIntent):
        return _execute_prismatic_strands_flashback(sink, intent)
    if isinstance(intent, RayamiDeathReplacementIntent):
        return _execute_rayami_death_replacement(sink, intent)
    if isinstance(intent, RayamiKeywordShareIntent):
        return _execute_rayami_keyword_share(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b4_33 intent: {type(intent).__name__}")
