"""Stage B runtime handlers, intents, and stack binders for P2 Batch 4
``p2-sb-149`` (``p2-b4-29``).

Cards covered:
1. Netherborn Altar (``a127d62a-8709-46bb-9301-96f09e7924a1``)
   - ``{T}, Put a soul counter on this artifact: Put your commander into your
     hand from the command zone. Then you lose 3 life for each soul counter
     on this artifact.``

2. Selective Adaptation (``b68df6d7-d69e-446f-9b1b-7a6ca56efbec``)
   - ``Reveal the top seven cards of your library. Choose from among them a
     card with flying, a card with first strike, and so on for double strike,
     deathtouch, haste, hexproof, indestructible, lifelink, menace, reach,
     trample, and vigilance. Put one of the chosen cards onto the battlefield,
     the other chosen cards into your hand, and the rest into your graveyard.``
"""

from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Any, Mapping, Sequence

from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

NETHERBORN_ALTAR_ORACLE_ID = "a127d62a-8709-46bb-9301-96f09e7924a1"
NETHERBORN_ALTAR_NAME = "Netherborn Altar"
NETHERBORN_ALTAR_CAPABILITY = (
    "activated.netherborn_altar.commander_to_hand_soul_counter_life_loss"
)
NETHERBORN_ALTAR_TEMPLATE_ID = "p2-b4-29-netherborn-altar-v1"
NETHERBORN_ALTAR_OP = "p2_b4_29_netherborn_altar"
NETHERBORN_ALTAR_HANDLER_ID = "choice.p2_b4_29.netherborn_altar.v1"
NETHERBORN_ALTAR_EVENT = "p2.b4_29.netherborn_altar.resolved"
NETHERBORN_ALTAR_ACTIVATE_EVENT = "p2.b4_29.netherborn_altar.activated"
NETHERBORN_ALTAR_LKI_STATS_KEY = "p2_b4_29_netherborn_altar_lki"
NETHERBORN_ALTAR_AUDIT_STATS_KEY = "p2_b4_29_netherborn_altar_resolutions"
NETHERBORN_ALTAR_COUNTER = "soul"
NETHERBORN_ALTAR_LIFE_PER_COUNTER = 3

SELECTIVE_ADAPTATION_ORACLE_ID = "b68df6d7-d69e-446f-9b1b-7a6ca56efbec"
SELECTIVE_ADAPTATION_NAME = "Selective Adaptation"
SELECTIVE_ADAPTATION_CAPABILITY = (
    "spell.selective_adaptation.reveal_seven_keyword_select_split"
)
SELECTIVE_ADAPTATION_TEMPLATE_ID = "p2-b4-29-selective-adaptation-v1"
SELECTIVE_ADAPTATION_OP = "p2_b4_29_selective_adaptation"
SELECTIVE_ADAPTATION_HANDLER_ID = "choice.p2_b4_29.selective_adaptation.v1"
SELECTIVE_ADAPTATION_EVENT = "p2.b4_29.selective_adaptation.resolved"
SELECTIVE_ADAPTATION_STATS_KEY = "p2_b4_29_selective_adaptation_resolutions"
SELECTIVE_ADAPTATION_REVEAL_COUNT = 7

SELECTIVE_ADAPTATION_KEYWORDS: tuple[str, ...] = (
    "flying",
    "first strike",
    "double strike",
    "deathtouch",
    "haste",
    "hexproof",
    "indestructible",
    "lifelink",
    "menace",
    "reach",
    "trample",
    "vigilance",
)

P2_B4_29_ORACLE_IDS: dict[str, str] = {
    NETHERBORN_ALTAR_NAME: NETHERBORN_ALTAR_ORACLE_ID,
    SELECTIVE_ADAPTATION_NAME: SELECTIVE_ADAPTATION_ORACLE_ID,
}

P2_B4_29_OPS: frozenset[str] = frozenset(
    {
        NETHERBORN_ALTAR_OP,
        SELECTIVE_ADAPTATION_OP,
    }
)


# ---------------------------------------------------------------------------
# Generic helpers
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
    return next((card for card in cards.values() if card.ref == ref), None)


def _card_by_object_id_or_ref(host_or_query: Any, identifier: str) -> Any | None:
    if not identifier:
        return None
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    card = cards.get(identifier)
    if card is not None:
        return card
    return _card_by_ref(host_or_query, identifier)


def _ensure_stats_list(player: Any, key: str) -> list[dict[str, Any]]:
    stats = getattr(player, "stats", None)
    if stats is None:
        stats = {}
        setattr(player, "stats", stats)
    existing = stats.get(key)
    if not isinstance(existing, list):
        existing = []
        stats[key] = existing
    return existing


def _ensure_stats_dict(player: Any, key: str) -> dict[str, Any]:
    stats = getattr(player, "stats", None)
    if stats is None:
        stats = {}
        setattr(player, "stats", stats)
    existing = stats.get(key)
    if not isinstance(existing, dict):
        existing = {}
        stats[key] = existing
    return existing


def _log_event(
    sink: Any,
    actor: str,
    code: str,
    summary: str,
    details: Mapping[str, Any],
) -> None:
    log_fn = getattr(sink, "_log", None)
    if callable(log_fn):
        log_fn(actor, code, summary, dict(details))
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


def _lose_life(sink: Any, seat: str, amount: int, *, reason: str) -> int:
    if amount <= 0:
        return 0
    state = _resolve_state(sink)
    player = (getattr(state, "players", None) or {}).get(seat)
    if player is None:
        return 0
    before = int(player.life)
    lose_fn = getattr(sink, "lose_life", None)
    if callable(lose_fn):
        try:
            lose_fn(seat, amount, reason=reason)
            return before - int(player.life)
        except TypeError:
            lose_fn(seat, amount)
            return before - int(player.life)
    change_fn = getattr(sink, "change_life", None)
    if callable(change_fn):
        try:
            change_fn(seat, -amount, reason=reason)
            return before - int(player.life)
        except TypeError:
            change_fn(seat, -amount)
            return before - int(player.life)
    player.life = before - amount
    return amount


def _move_card_to_zone(
    sink: Any,
    card: Any,
    destination: str,
    *,
    controller: str | None = None,
    reason: str = "",
) -> Any:
    object_id = str(getattr(card, "object_id", "") or "")
    target_controller = controller if controller is not None else (getattr(card, "owner", None) or getattr(card, "controller", None))
    move_fn = getattr(sink, "move_card", None)
    if callable(move_fn):
        try:
            return move_fn(object_id, destination, controller=target_controller)
        except TypeError:
            return move_fn(object_id, destination)
        except Exception as exc:
            # Handle optional CR 903.9b commander hand/library redirect when explicitly
            # putting a commander into hand (e.g., Netherborn Altar).
            if destination == "hand" and type(exc).__name__ == "ReplacementChoiceRequired":
                pending = getattr(exc, "pending", None)
                members = getattr(pending, "members", ()) or ()
                selections: list[str] = []
                for member in members:
                    legal = getattr(member, "legal_selections", ()) or ()
                    decline = next(
                        (s for s in legal if isinstance(s, str) and s.startswith("decline:")),
                        None,
                    )
                    if decline is not None:
                        selections.append(decline)
                if not selections:
                    effects = getattr(exc, "effects", ()) or ()
                    for eff in effects:
                        eid = str(getattr(eff, "effect_id", "") or "")
                        src = str(getattr(eff, "source_id", "") or "")
                        if src.startswith("rule:903.9b:") and eid:
                            selections.append(f"decline:{eid}")
                if selections:
                    return move_fn(
                        object_id,
                        destination,
                        controller=target_controller,
                        replacement_selections=tuple(selections),
                    )
            raise

    state = _resolve_state(sink)
    old_zone = str(getattr(card, "zone", "") or "")
    old_owner = str(getattr(card, "owner", "") or "")
    old_controller = str(getattr(card, "controller", "") or old_owner)
    players = getattr(state, "players", None) or {}
    for pseat in {old_owner, old_controller}:
        pstate = players.get(pseat)
        if pstate is None:
            continue
        zlist = pstate.zones.get(old_zone)
        if isinstance(zlist, list) and object_id in zlist:
            zlist.remove(object_id)
    card.zone = destination
    if target_controller is not None:
        card.controller = target_controller
    dest_seat = str(target_controller or old_owner)
    dest_player = players.get(dest_seat)
    if dest_player is not None:
        zlist = dest_player.zones.setdefault(destination, [])
        if isinstance(zlist, list) and object_id not in zlist:
            zlist.append(object_id)
    return card


def _strip_reminder_text(text: str) -> str:
    return re.sub(r"\([^)]*\)", "", text or "")


# ---------------------------------------------------------------------------
# Card 1: Netherborn Altar helpers
# ---------------------------------------------------------------------------

def _card_counters(card: Any) -> dict[str, int]:
    counters = getattr(card, "counters", None)
    if isinstance(counters, Mapping):
        return {str(k): int(v) for k, v in counters.items()}
    return {}


def get_soul_counters(card: Any) -> int:
    counters = getattr(card, "counters", None)
    if isinstance(counters, Mapping):
        val = counters.get(NETHERBORN_ALTAR_COUNTER, 0)
        return max(0, int(val))
    return 0


def add_soul_counter(card: Any, count: int = 1) -> int:
    counters = getattr(card, "counters", None)
    if counters is None or not isinstance(counters, dict):
        counters = dict(counters) if isinstance(counters, Mapping) else {}
        setattr(card, "counters", counters)
    current = max(0, int(counters.get(NETHERBORN_ALTAR_COUNTER, 0)))
    updated = max(0, current + int(count))
    counters[NETHERBORN_ALTAR_COUNTER] = updated
    return updated


def record_netherborn_altar_lki(
    host: Any,
    actor: str,
    source_ref: str,
    soul_counters: int,
) -> None:
    """Record last-known soul counter count for Netherborn Altar (CR 608.2h)."""
    state = _resolve_state(host)
    player = (getattr(state, "players", None) or {}).get(actor)
    if player is None or not source_ref:
        return
    lki_map = _ensure_stats_dict(player, NETHERBORN_ALTAR_LKI_STATS_KEY)
    lki_map[source_ref] = max(0, int(soul_counters))


def resolve_soul_counter_count(
    host: Any,
    actor: str,
    source_ref: str,
    *,
    last_known_soul_counters: int | None = None,
) -> int:
    """Return the soul counter count to use when Netherborn Altar resolves.

    If the source artifact is still on the battlefield, use its live soul
    counter count (ruling 2020-04-17: players may add/remove counters while
    the ability is on the stack). If it has left the battlefield, use the
    last-known count (explicit LKI argument, then PlayerState.stats LKI).
    """
    card = _card_by_object_id_or_ref(host, source_ref)
    if card is not None and str(getattr(card, "zone", "") or "") == "battlefield":
        return get_soul_counters(card)
    if last_known_soul_counters is not None:
        return max(0, int(last_known_soul_counters))
    state = _resolve_state(host)
    player = (getattr(state, "players", None) or {}).get(actor)
    if player is not None and source_ref:
        lki_map = (getattr(player, "stats", None) or {}).get(NETHERBORN_ALTAR_LKI_STATS_KEY)
        if isinstance(lki_map, Mapping) and source_ref in lki_map:
            return max(0, int(lki_map[source_ref]))
    if card is not None:
        return get_soul_counters(card)
    return 0


def commanders_in_command_zone(host: Any, actor: str) -> tuple[Any, ...]:
    """Return ``actor``'s commander card instances currently in the command zone."""
    state = _resolve_state(host)
    players = getattr(state, "players", None) or {}
    player = players.get(actor)
    if player is None:
        return ()

    cards = getattr(state, "cards", None) or {}
    command_zone_ids = list((getattr(player, "zones", None) or {}).get("command", ()) or ())
    commander_ids: set[str] = set()
    for attr in ("commanders", "commander_object_ids", "commander_ids", "commander_refs"):
        raw = getattr(player, attr, None)
        if isinstance(raw, (list, tuple, set, frozenset)):
            for entry in raw:
                if entry is not None:
                    commander_ids.add(str(entry))

    found: list[Any] = []
    seen: set[str] = set()

    for oid in command_zone_ids:
        card = cards.get(str(oid))
        if card is None or str(getattr(card, "zone", "") or "") != "command":
            continue
        owner = str(getattr(card, "owner", "") or "")
        if owner and owner != actor:
            continue
        is_cmd = (
            bool(getattr(card, "is_commander", False))
            or str(card.object_id) in commander_ids
            or str(card.ref) in commander_ids
        )
        if is_cmd and str(card.ref) not in seen:
            seen.add(str(card.ref))
            found.append(card)

    if not found:
        for card in cards.values():
            if str(getattr(card, "zone", "") or "") != "command":
                continue
            owner = str(getattr(card, "owner", "") or "")
            if owner != actor:
                continue
            is_cmd = (
                bool(getattr(card, "is_commander", False))
                or str(card.object_id) in commander_ids
                or str(card.ref) in commander_ids
            )
            if is_cmd and str(card.ref) not in seen:
                seen.add(str(card.ref))
                found.append(card)

    return tuple(found)


def activate_netherborn_altar(
    host: Any,
    actor: str,
    source_ref: str,
) -> dict[str, Any]:
    """Pay Netherborn Altar's activation cost: tap it and put a soul counter on it.

    Returns a JSON-safe context dictionary suitable for the resulting stack item.
    """
    card = _card_by_object_id_or_ref(host, source_ref)
    if card is None:
        raise SemanticNodeError(f"Netherborn Altar source not found: {source_ref}")
    if str(getattr(card, "zone", "") or "") != "battlefield":
        raise SemanticNodeError("Netherborn Altar must be on the battlefield to activate")
    if bool(getattr(card, "tapped", False)):
        raise SemanticNodeError("Netherborn Altar is already tapped")

    card.tapped = True
    soul_count = add_soul_counter(card, 1)
    record_netherborn_altar_lki(host, actor, str(card.ref), soul_count)
    details = {
        "source_ref": str(card.ref),
        "actor": actor,
        "soul_counters": soul_count,
        "last_known_soul_counters": soul_count,
    }
    _log_event(
        host,
        actor,
        NETHERBORN_ALTAR_ACTIVATE_EVENT,
        f"{NETHERBORN_ALTAR_NAME}: tapped and added soul counter (now {soul_count})",
        details,
    )
    return details


# ---------------------------------------------------------------------------
# Card 2: Selective Adaptation helpers
# ---------------------------------------------------------------------------

def _card_record_for(host: Any, card: Any) -> Any | None:
    db = getattr(host, "card_db", None) or getattr(host, "db", None)
    if db is None:
        return None
    name = getattr(card, "printed_name", None) or getattr(card, "name", None)
    oid = getattr(card, "oracle_id", None)
    for fn_name, arg in (
        ("by_oracle_id", oid),
        ("lookup", name),
        ("get_by_oracle_id", oid),
        ("get_by_name", name),
        ("get", name),
    ):
        if not arg:
            continue
        fn = getattr(db, fn_name, None)
        if callable(fn):
            try:
                rec = fn(arg)
                if rec is not None:
                    return rec
            except Exception:
                continue
    return None


def card_selective_adaptation_keywords(host: Any, card: Any) -> tuple[str, ...]:
    """Return the subset of the 12 Selective Adaptation keywords present on ``card``."""
    found: set[str] = set()

    raw_keywords = getattr(card, "keywords", None)
    if isinstance(raw_keywords, (list, tuple, set, frozenset)):
        for kw in raw_keywords:
            if kw is not None:
                found.add(str(kw).strip().lower())

    text_sources: list[str] = []
    oracle_text = getattr(card, "oracle_text", None)
    if isinstance(oracle_text, str) and oracle_text:
        text_sources.append(oracle_text)

    rec = _card_record_for(host, card)
    if rec is not None:
        rec_kw = getattr(rec, "keywords", None)
        if isinstance(rec_kw, (list, tuple, set, frozenset)):
            for kw in rec_kw:
                if kw is not None:
                    found.add(str(kw).strip().lower())
        rec_text = getattr(rec, "oracle_text", None)
        if isinstance(rec_text, str) and rec_text:
            text_sources.append(rec_text)
        rec_faces = getattr(rec, "faces", None) or getattr(rec, "card_faces", None)
        if isinstance(rec_faces, (list, tuple)):
            for face in rec_faces:
                ftext = getattr(face, "oracle_text", None)
                if isinstance(ftext, str) and ftext:
                    text_sources.append(ftext)

    for raw_text in text_sources:
        cleaned = _strip_reminder_text(raw_text).lower()
        for kw in SELECTIVE_ADAPTATION_KEYWORDS:
            if kw in found:
                continue
            pattern = rf"(?<![a-z]){re.escape(kw)}(?![a-z])"
            if re.search(pattern, cleaned):
                found.add(kw)

    return tuple(kw for kw in SELECTIVE_ADAPTATION_KEYWORDS if kw in found)


def top_library_cards(host: Any, actor: str, count: int = SELECTIVE_ADAPTATION_REVEAL_COUNT) -> tuple[Any, ...]:
    """Return up to the top ``count`` cards of ``actor``'s library in top-first order."""
    state = _resolve_state(host)
    player = (getattr(state, "players", None) or {}).get(actor)
    if player is None:
        return ()
    lib_ids = list((getattr(player, "zones", None) or {}).get("library", ()) or ())
    if not lib_ids:
        return ()
    cards = getattr(state, "cards", None) or {}
    top_ids = lib_ids[-count:]
    top_ids.reverse()
    out: list[Any] = []
    for oid in top_ids:
        card = cards.get(str(oid))
        if card is not None:
            out.append(card)
    return tuple(out)


def validate_selective_adaptation_assignments(
    host: Any,
    revealed_cards: Sequence[Any],
    assignments: Mapping[str, str],
) -> tuple[tuple[str, str], ...]:
    """Validate explicit ``keyword -> card_ref`` choices for Selective Adaptation.

    Ruling (2020-04-17): If a card has multiple listed keywords, the player
    picks which single keyword they are choosing it for. Each keyword may map
    to at most one card, and each card may be chosen for at most one keyword.
    """
    by_ref = {str(c.ref): c for c in revealed_cards}
    used_refs: set[str] = set()
    validated: list[tuple[str, str]] = []

    for raw_kw, raw_ref in assignments.items():
        kw = str(raw_kw).strip().lower()
        ref = str(raw_ref or "")
        if kw not in SELECTIVE_ADAPTATION_KEYWORDS:
            raise SemanticNodeError(f"Unsupported Selective Adaptation keyword: {raw_kw}")
        if not ref:
            continue
        card = by_ref.get(ref)
        if card is None:
            raise SemanticNodeError(f"Card {ref} is not among the revealed cards")
        if ref in used_refs:
            raise SemanticNodeError(f"Card {ref} cannot be chosen for multiple keywords")
        card_kws = card_selective_adaptation_keywords(host, card)
        if kw not in card_kws:
            raise SemanticNodeError(f"Card {ref} does not have keyword '{kw}'")
        used_refs.add(ref)
        validated.append((kw, ref))

    # Canonical order by SELECTIVE_ADAPTATION_KEYWORDS
    kw_order = {kw: idx for idx, kw in enumerate(SELECTIVE_ADAPTATION_KEYWORDS)}
    validated.sort(key=lambda pair: kw_order[pair[0]])
    return tuple(validated)


def default_selective_adaptation_assignments(
    host: Any,
    revealed_cards: Sequence[Any],
) -> tuple[tuple[str, str], ...]:
    """Deterministically compute a maximum matching of keywords to revealed cards."""
    card_kws: dict[str, tuple[str, ...]] = {
        str(c.ref): card_selective_adaptation_keywords(host, c)
        for c in revealed_cards
    }
    kw_to_card: dict[str, str] = {}
    used_cards: set[str] = set()

    def _augment(kw: str, visited: set[str]) -> bool:
        for card in revealed_cards:
            ref = str(card.ref)
            if kw not in card_kws.get(ref, ()):
                continue
            if ref in visited:
                continue
            visited.add(ref)
            # Find if ref is already matched to some keyword
            matched_kw = next((k for k, r in kw_to_card.items() if r == ref), None)
            if matched_kw is None or _augment(matched_kw, visited):
                kw_to_card[kw] = ref
                used_cards.add(ref)
                return True
        return False

    for kw in SELECTIVE_ADAPTATION_KEYWORDS:
        _augment(kw, set())

    return tuple((kw, kw_to_card[kw]) for kw in SELECTIVE_ADAPTATION_KEYWORDS if kw in kw_to_card)


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class NetherbornAltarIntent:
    actor: str
    source_ref: str
    commander_ref: str = ""
    last_known_soul_counters: int | None = None
    turn_sequence: int = 0


@dataclass(frozen=True, slots=True)
class SelectiveAdaptationIntent:
    actor: str
    source_ref: str
    revealed_refs: tuple[str, ...] = ()
    keyword_assignments: tuple[tuple[str, str], ...] = ()
    battlefield_ref: str = ""
    turn_sequence: int = 0


P2_B4_29_INTENT_TYPES: tuple[type, ...] = (
    NetherbornAltarIntent,
    SelectiveAdaptationIntent,
)


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b4_29_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B4_29_OPS:
        return None
    if raw_effect.get("p2_b4_29_version") != 1:
        raise SemanticNodeError(f"Unsupported p2_b4_29_version for {op}")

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
    if op == NETHERBORN_ALTAR_OP:
        if "commander_ref" not in bound and "commander_ref" in ctx:
            bound["commander_ref"] = str(ctx["commander_ref"] or "")
        if "last_known_soul_counters" not in bound and "last_known_soul_counters" in ctx:
            val = ctx["last_known_soul_counters"]
            if val is not None:
                bound["last_known_soul_counters"] = int(val)
    elif op == SELECTIVE_ADAPTATION_OP:
        for key in ("revealed_refs", "chosen_refs"):
            if key not in bound and key in ctx:
                bound[key] = tuple(str(r) for r in ctx[key] if r)
        if "keyword_assignments" not in bound and "keyword_assignments" in ctx:
            raw_ka = ctx["keyword_assignments"]
            if isinstance(raw_ka, Mapping):
                bound["keyword_assignments"] = tuple(
                    (str(k).strip().lower(), str(v))
                    for k, v in raw_ka.items()
                )
            elif isinstance(raw_ka, (list, tuple)):
                bound["keyword_assignments"] = tuple(
                    (str(k).strip().lower(), str(v)) for k, v in raw_ka
                )
        if "battlefield_ref" not in bound and "battlefield_ref" in ctx:
            bound["battlefield_ref"] = str(ctx["battlefield_ref"] or "")
    return bound


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def _execute_netherborn_altar(
    sink: Any,
    intent: NetherbornAltarIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    player = (getattr(state, "players", None) or {}).get(intent.actor)

    legal_commanders = commanders_in_command_zone(sink, intent.actor)
    chosen_commander: Any | None = None
    if intent.commander_ref:
        chosen_commander = next(
            (c for c in legal_commanders if str(c.ref) == intent.commander_ref),
            None,
        )
    elif len(legal_commanders) == 1:
        chosen_commander = legal_commanders[0]
    elif len(legal_commanders) > 1:
        raise SemanticNodeError(
            "Multiple commanders in command zone require an explicit commander_ref choice"
        )

    moved_commander_ref = ""
    if chosen_commander is not None:
        _move_card_to_zone(
            sink,
            chosen_commander,
            "hand",
            controller=intent.actor,
            reason=NETHERBORN_ALTAR_NAME,
        )
        moved_commander_ref = str(chosen_commander.ref)

    soul_count = resolve_soul_counter_count(
        sink,
        intent.actor,
        intent.source_ref,
        last_known_soul_counters=intent.last_known_soul_counters,
    )
    life_loss = soul_count * NETHERBORN_ALTAR_LIFE_PER_COUNTER
    actual_loss = _lose_life(
        sink,
        intent.actor,
        life_loss,
        reason=NETHERBORN_ALTAR_NAME,
    )

    if player is not None:
        audit = _ensure_stats_list(player, NETHERBORN_ALTAR_AUDIT_STATS_KEY)
        audit.append(
            {
                "source_ref": intent.source_ref,
                "moved_commander_ref": moved_commander_ref,
                "soul_counters": soul_count,
                "life_lost": actual_loss,
                "turn_sequence": intent.turn_sequence or _current_turn_sequence(state),
            }
        )

    details = {
        "source_ref": intent.source_ref,
        "moved_commander_ref": moved_commander_ref,
        "soul_counters": soul_count,
        "life_lost": actual_loss,
        "turn_sequence": intent.turn_sequence or _current_turn_sequence(state),
    }
    _log_event(
        sink,
        intent.actor,
        NETHERBORN_ALTAR_EVENT,
        f"{NETHERBORN_ALTAR_NAME}: moved={moved_commander_ref or 'none'}, soul_counters={soul_count}, life_lost={actual_loss}",
        details,
    )
    return intent.actor, details


def _execute_selective_adaptation(
    sink: Any,
    intent: SelectiveAdaptationIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    player = (getattr(state, "players", None) or {}).get(intent.actor)

    if intent.revealed_refs:
        revealed_cards: list[Any] = []
        for ref in intent.revealed_refs:
            card = _card_by_object_id_or_ref(sink, ref)
            if card is not None:
                revealed_cards.append(card)
    else:
        revealed_cards = list(top_library_cards(sink, intent.actor, SELECTIVE_ADAPTATION_REVEAL_COUNT))

    revealed_refs = tuple(str(c.ref) for c in revealed_cards)

    if intent.keyword_assignments:
        assignment_map = {kw: ref for kw, ref in intent.keyword_assignments}
        validated_pairs = validate_selective_adaptation_assignments(
            sink,
            revealed_cards,
            assignment_map,
        )
    else:
        validated_pairs = default_selective_adaptation_assignments(sink, revealed_cards)

    chosen_refs = tuple(ref for _kw, ref in validated_pairs)
    chosen_set = set(chosen_refs)

    battlefield_ref = ""
    if chosen_refs:
        if intent.battlefield_ref:
            if intent.battlefield_ref not in chosen_set:
                raise SemanticNodeError(
                    f"battlefield_ref {intent.battlefield_ref} must be one of the chosen cards"
                )
            battlefield_ref = intent.battlefield_ref
        else:
            battlefield_ref = chosen_refs[0]

    hand_refs: list[str] = []
    graveyard_refs: list[str] = []
    for card in revealed_cards:
        ref = str(card.ref)
        owner = str(getattr(card, "owner", "") or intent.actor)
        if ref == battlefield_ref:
            _move_card_to_zone(
                sink,
                card,
                "battlefield",
                controller=intent.actor,
                reason=SELECTIVE_ADAPTATION_NAME,
            )
        elif ref in chosen_set:
            _move_card_to_zone(
                sink,
                card,
                "hand",
                controller=intent.actor,
                reason=SELECTIVE_ADAPTATION_NAME,
            )
            hand_refs.append(ref)
        else:
            _move_card_to_zone(
                sink,
                card,
                "graveyard",
                controller=owner,
                reason=SELECTIVE_ADAPTATION_NAME,
            )
            graveyard_refs.append(ref)

    if player is not None:
        audit = _ensure_stats_list(player, SELECTIVE_ADAPTATION_STATS_KEY)
        audit.append(
            {
                "source_ref": intent.source_ref,
                "revealed_refs": list(revealed_refs),
                "keyword_assignments": [[kw, ref] for kw, ref in validated_pairs],
                "battlefield_ref": battlefield_ref,
                "hand_refs": hand_refs,
                "graveyard_refs": graveyard_refs,
                "turn_sequence": intent.turn_sequence or _current_turn_sequence(state),
            }
        )

    details = {
        "source_ref": intent.source_ref,
        "revealed_refs": revealed_refs,
        "keyword_assignments": validated_pairs,
        "battlefield_ref": battlefield_ref,
        "hand_refs": tuple(hand_refs),
        "graveyard_refs": tuple(graveyard_refs),
        "turn_sequence": intent.turn_sequence or _current_turn_sequence(state),
    }
    _log_event(
        sink,
        intent.actor,
        SELECTIVE_ADAPTATION_EVENT,
        f"{SELECTIVE_ADAPTATION_NAME}: revealed={len(revealed_refs)}, bf={battlefield_ref or 'none'}, hand={len(hand_refs)}, gy={len(graveyard_refs)}",
        details,
    )
    return intent.actor, details


def execute_p2_b4_29_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, NetherbornAltarIntent):
        return _execute_netherborn_altar(sink, intent)
    if isinstance(intent, SelectiveAdaptationIntent):
        return _execute_selective_adaptation(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b4_29 intent: {type(intent).__name__}")
