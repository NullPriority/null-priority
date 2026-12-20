"""Stage B runtime handlers, intents, and stack binders for P2 Batch 6
``p2-sb-292`` (``p2-b6-52``).

Cards covered:
1. Moonlight Hunt (Instant, ``{1}{G}``)
   - ``Choose target creature you don't control. Each creature you control
     that's a Wolf or a Werewolf deals damage equal to its power to that
     creature.``

2. Pirated Copy (Creature — Shapeshifter Pirate, ``{4}{U}``, 0/0)
   - ``You may have this creature enter as a copy of any creature on the
     battlefield, except it's a Pirate in addition to its other types and it
     has "Whenever this creature or another creature with the same name deals
     combat damage to a player, you draw a card."``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

MOONLIGHT_HUNT_NAME = "Moonlight Hunt"
MOONLIGHT_HUNT_TEMPLATE_ID = "p2-b6-52-moonlight-hunt-v1"
MOONLIGHT_HUNT_OP = "p2_b6_52_moonlight_hunt"
MOONLIGHT_HUNT_HANDLER_ID = "choice.p2_b6_52.moonlight_hunt.v1"
MOONLIGHT_HUNT_CAPABILITY = "spell.moonlight_hunt.wolves_werewolves_deal_power_damage_to_target"
MOONLIGHT_HUNT_EVENT = "p2.b6_52.moonlight_hunt.resolved"
MOONLIGHT_HUNT_STATS_KEY = "p2_b6_52_moonlight_hunt_records"

PIRATED_COPY_NAME = "Pirated Copy"
PIRATED_COPY_TEMPLATE_ID = "p2-b6-52-pirated-copy-clone-v1"
PIRATED_COPY_CLONE_OP = "p2_b6_52_pirated_copy_clone"
PIRATED_COPY_DRAW_OP = "p2_b6_52_pirated_copy_draw"
PIRATED_COPY_CLONE_HANDLER_ID = "choice.p2_b6_52.pirated_copy_clone.v1"
PIRATED_COPY_DRAW_HANDLER_ID = "choice.p2_b6_52.pirated_copy_draw.v1"
PIRATED_COPY_CAPABILITY = "replacement.pirated_copy.copy_as_pirate_with_same_name_draw_trigger"
PIRATED_COPY_CLONE_EVENT = "p2.b6_52.pirated_copy.cloned"
PIRATED_COPY_DRAW_EVENT = "p2.b6_52.pirated_copy.draw_resolved"
PIRATED_COPY_ANNOTATION_KEY = "p2_b6_52_pirated_copy"
PIRATED_COPY_STATS_KEY = "p2_b6_52_pirated_copy_riders"
PIRATED_COPY_TRIGGER_TEXT = (
    "Whenever this creature or another creature with the same name "
    "deals combat damage to a player, you draw a card."
)
PIRATED_COPY_DECLINE = "decline"

P2_B6_52_OPS: frozenset[str] = frozenset(
    {
        MOONLIGHT_HUNT_OP,
        PIRATED_COPY_CLONE_OP,
        PIRATED_COPY_DRAW_OP,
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
    name = getattr(card, "printed_name", None) or getattr(card, "name", None)
    if not name:
        return None
    try:
        return card_db.lookup(name)
    except Exception:
        return None


def _card_type_line(host_or_query: Any, card: Any) -> str:
    if card is None:
        return ""
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        copy_meta = ann.get(PIRATED_COPY_ANNOTATION_KEY)
        if isinstance(copy_meta, Mapping):
            copied_tl = copy_meta.get("type_line")
            if isinstance(copied_tl, str) and copied_tl:
                return copied_tl
        ann_tl = ann.get("type_line")
        if isinstance(ann_tl, str) and ann_tl:
            return ann_tl
    tl = getattr(card, "type_line", None)
    if isinstance(tl, str) and tl:
        return tl
    rec = _card_record_for(host_or_query, card)
    if rec is not None:
        rec_tl = getattr(rec, "type_line", None)
        if isinstance(rec_tl, str) and rec_tl:
            return rec_tl
    return ""


def _card_types_subtypes_supertypes(
    host_or_query: Any,
    card: Any,
) -> tuple[frozenset[str], frozenset[str], frozenset[str]]:
    tl = _card_type_line(host_or_query, card)
    if not tl:
        return frozenset(), frozenset(), frozenset()
    types, subtypes, supertypes = type_parts(tl)
    extra_subtypes: set[str] = set()
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        for key in ("added_subtypes", "subtypes"):
            vals = ann.get(key)
            if isinstance(vals, (list, tuple, set, frozenset)):
                extra_subtypes.update(str(v).strip().lower() for v in vals if str(v).strip())
        copy_meta = ann.get(PIRATED_COPY_ANNOTATION_KEY)
        if isinstance(copy_meta, Mapping):
            vals = copy_meta.get("added_subtypes")
            if isinstance(vals, (list, tuple, set, frozenset)):
                extra_subtypes.update(str(v).strip().lower() for v in vals if str(v).strip())
    if extra_subtypes:
        subtypes = frozenset(set(subtypes) | extra_subtypes)
    return frozenset(types), frozenset(subtypes), frozenset(supertypes)


def _is_battlefield_creature(host_or_query: Any, card: Any) -> bool:
    if card is None or getattr(card, "zone", None) != "battlefield":
        return False
    types, _, _ = _card_types_subtypes_supertypes(host_or_query, card)
    return "creature" in types


def _is_wolf_or_werewolf(host_or_query: Any, card: Any) -> bool:
    if not _is_battlefield_creature(host_or_query, card):
        return False
    _, subtypes, _ = _card_types_subtypes_supertypes(host_or_query, card)
    return "wolf" in subtypes or "werewolf" in subtypes


def _safe_int(value: Any, default: int = 0) -> int:
    if isinstance(value, bool):
        return default
    if isinstance(value, int):
        return value
    if isinstance(value, str):
        text = value.strip()
        if text.lstrip("+-").isdigit():
            return int(text)
    return default


def _effective_power(host_or_query: Any, card: Any) -> int:
    if card is None:
        return 0
    ann = getattr(card, "annotations", None)
    base_power: int | None = None
    bonus = 0
    if isinstance(ann, Mapping):
        copy_meta = ann.get(PIRATED_COPY_ANNOTATION_KEY)
        if isinstance(copy_meta, Mapping) and "power" in copy_meta:
            base_power = _safe_int(copy_meta["power"], 0)
        if "power" in ann and base_power is None:
            base_power = _safe_int(ann["power"], 0)
        if "power_bonus" in ann:
            bonus += _safe_int(ann["power_bonus"], 0)
    if base_power is None:
        rec = _card_record_for(host_or_query, card)
        if rec is not None:
            base_power = _safe_int(getattr(rec, "power", None), 0)
        else:
            base_power = 0
    counters = getattr(card, "counters", None)
    if isinstance(counters, Mapping):
        bonus += _safe_int(counters.get("+1/+1", 0), 0)
        bonus -= _safe_int(counters.get("-1/-1", 0), 0)
    return max(0, base_power + bonus)


def _card_power_toughness(host_or_query: Any, card: Any) -> tuple[str, str]:
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        copy_meta = ann.get(PIRATED_COPY_ANNOTATION_KEY)
        if isinstance(copy_meta, Mapping) and "power" in copy_meta and "toughness" in copy_meta:
            return str(copy_meta["power"]), str(copy_meta["toughness"])
        if "power" in ann and "toughness" in ann:
            return str(ann["power"]), str(ann["toughness"])
    rec = _card_record_for(host_or_query, card)
    if rec is not None:
        p = getattr(rec, "power", None)
        t = getattr(rec, "toughness", None)
        if p is not None and t is not None:
            return str(p), str(t)
    return "0", "0"


def _add_pirate_subtype(type_line: str) -> str:
    if not type_line:
        return "Creature — Pirate"
    if "—" in type_line:
        left, right = type_line.split("—", 1)
        existing = right.strip().split()
        if any(s.lower() == "pirate" for s in existing):
            return type_line
        existing.append("Pirate")
        return f"{left.strip()} — {' '.join(existing)}"
    return f"{type_line.strip()} — Pirate"


def _record_player_stat_entry(state: Any, seat: str, key: str, entry: Mapping[str, Any]) -> None:
    players = getattr(state, "players", None) or {}
    player = players.get(seat)
    if player is None:
        return
    stats = getattr(player, "stats", None)
    if not isinstance(stats, dict):
        stats = {}
        player.stats = stats
    existing = stats.get(key)
    if isinstance(existing, list):
        existing.append(dict(entry))
    else:
        stats[key] = [dict(entry)]


def _log_event(sink: Any, actor: str, code: str, summary: str, details: Mapping[str, Any]) -> None:
    logger = getattr(sink, "_log", None)
    if callable(logger):
        logger(actor, code, summary, dict(details))


def _effective_name(card: Any) -> str:
    if card is None:
        return ""
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        copy_meta = ann.get(PIRATED_COPY_ANNOTATION_KEY)
        if isinstance(copy_meta, Mapping):
            copied_name = copy_meta.get("copied_name")
            if isinstance(copied_name, str) and copied_name:
                return copied_name
    return str(getattr(card, "printed_name", None) or getattr(card, "name", None) or "")


# ---------------------------------------------------------------------------
# Query helpers (public)
# ---------------------------------------------------------------------------

def legal_moonlight_hunt_targets(host_or_query: Any, controller: str) -> tuple[str, ...]:
    """Return refs of battlefield creatures not controlled by ``controller``."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if not _is_battlefield_creature(host_or_query, card):
            continue
        if getattr(card, "controller", None) == controller:
            continue
        ref = getattr(card, "ref", None)
        if isinstance(ref, str) and ref:
            refs.append(ref)
    return tuple(sorted(set(refs)))


def controlled_wolves_and_werewolves(host_or_query: Any, controller: str) -> tuple[Any, ...]:
    """Return battlefield Wolf/Werewolf creatures controlled by ``controller``."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    matches: list[Any] = []
    for card in cards.values():
        if getattr(card, "controller", None) != controller:
            continue
        if _is_wolf_or_werewolf(host_or_query, card):
            matches.append(card)
    return tuple(sorted(matches, key=lambda c: str(getattr(c, "ref", getattr(c, "object_id", "")))))


def legal_pirated_copy_targets(
    host_or_query: Any,
    exclude_ref: str = "",
) -> tuple[str, ...]:
    """Return refs of all other creatures on the battlefield."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if not _is_battlefield_creature(host_or_query, card):
            continue
        ref = getattr(card, "ref", None)
        if not isinstance(ref, str) or not ref:
            continue
        if exclude_ref and ref == exclude_ref:
            continue
        refs.append(ref)
    return tuple(sorted(set(refs)))


def pirated_copy_matches_damage_dealer(
    host_or_query: Any,
    pirated_card: Any,
    dealer_card: Any,
) -> bool:
    """Return True if ``dealer_card`` triggers ``pirated_card``'s draw ability."""
    if pirated_card is None or dealer_card is None:
        return False
    if getattr(pirated_card, "zone", None) != "battlefield":
        return False
    p_ref = getattr(pirated_card, "ref", None)
    d_ref = getattr(dealer_card, "ref", None)
    if p_ref and d_ref and p_ref == d_ref:
        return True
    p_name = _effective_name(pirated_card)
    d_name = _effective_name(dealer_card)
    if not p_name or not d_name:
        return False
    return p_name.strip().lower() == d_name.strip().lower()


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class MoonlightHuntIntent:
    controller: str
    source_ref: str
    target_ref: str
    turn_sequence: int = 0


@dataclass(frozen=True)
class PiratedCopyCloneIntent:
    controller: str
    source_ref: str
    target_ref: str  # "" or PIRATED_COPY_DECLINE means decline copying
    turn_sequence: int = 0


@dataclass(frozen=True)
class PiratedCopyDrawIntent:
    controller: str
    source_ref: str
    dealer_ref: str
    damaged_player: str
    turn_sequence: int = 0


P2_B6_52_INTENT_TYPES = (
    MoonlightHuntIntent,
    PiratedCopyCloneIntent,
    PiratedCopyDrawIntent,
)


# ---------------------------------------------------------------------------
# Executors
# ---------------------------------------------------------------------------

def _execute_moonlight_hunt(
    sink: Any,
    intent: MoonlightHuntIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    target = _card_by_ref(sink, intent.target_ref)
    turn_seq = intent.turn_sequence or _current_turn_sequence(sink)
    if (
        target is None
        or not _is_battlefield_creature(sink, target)
        or getattr(target, "controller", None) == intent.controller
    ):
        result = {
            "event": MOONLIGHT_HUNT_EVENT,
            "controller": intent.controller,
            "source_ref": intent.source_ref,
            "target_ref": intent.target_ref,
            "total_damage": 0,
            "sources": [],
            "skipped": True,
            "reason": "illegal_target",
            "turn_sequence": turn_seq,
        }
        _log_event(
            sink,
            intent.controller,
            MOONLIGHT_HUNT_EVENT,
            f"{MOONLIGHT_HUNT_NAME} fizzled: target is no longer a legal creature you don't control.",
            result,
        )
        return intent.controller, result

    pack = controlled_wolves_and_werewolves(sink, intent.controller)
    sources: list[dict[str, Any]] = []
    total_damage = 0
    for creature in pack:
        power = _effective_power(sink, creature)
        if power <= 0:
            continue
        c_ref = str(getattr(creature, "ref", ""))
        sources.append({"ref": c_ref, "name": _effective_name(creature), "damage": power})
        total_damage += power

    if total_damage > 0:
        current_marked = _safe_int(getattr(target, "marked_damage", 0), 0)
        target.marked_damage = current_marked + total_damage

    result = {
        "event": MOONLIGHT_HUNT_EVENT,
        "controller": intent.controller,
        "source_ref": intent.source_ref,
        "target_ref": intent.target_ref,
        "total_damage": total_damage,
        "sources": sources,
        "skipped": False,
        "turn_sequence": turn_seq,
    }
    _record_player_stat_entry(state, intent.controller, MOONLIGHT_HUNT_STATS_KEY, result)
    _log_event(
        sink,
        intent.controller,
        MOONLIGHT_HUNT_EVENT,
        f"{MOONLIGHT_HUNT_NAME}: {len(sources)} Wolf/Werewolf creature(s) dealt {total_damage} damage to {intent.target_ref}.",
        result,
    )
    return intent.controller, result


def _execute_pirated_copy_clone(
    sink: Any,
    intent: PiratedCopyCloneIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    turn_seq = intent.turn_sequence or _current_turn_sequence(sink)
    source = _card_by_object_id_or_ref(sink, intent.source_ref)
    if source is None:
        raise SemanticNodeError(f"{PIRATED_COPY_NAME} source not found: {intent.source_ref!r}")

    if not intent.target_ref or intent.target_ref == PIRATED_COPY_DECLINE:
        result = {
            "event": PIRATED_COPY_CLONE_EVENT,
            "controller": intent.controller,
            "source_ref": intent.source_ref,
            "copied": False,
            "target_ref": "",
            "turn_sequence": turn_seq,
        }
        _log_event(
            sink,
            intent.controller,
            PIRATED_COPY_CLONE_EVENT,
            f"{PIRATED_COPY_NAME} declined to copy a creature.",
            result,
        )
        return intent.controller, result

    target = _card_by_ref(sink, intent.target_ref)
    if target is None or not _is_battlefield_creature(sink, target):
        result = {
            "event": PIRATED_COPY_CLONE_EVENT,
            "controller": intent.controller,
            "source_ref": intent.source_ref,
            "copied": False,
            "target_ref": intent.target_ref,
            "reason": "target_unavailable",
            "turn_sequence": turn_seq,
        }
        _log_event(
            sink,
            intent.controller,
            PIRATED_COPY_CLONE_EVENT,
            f"{PIRATED_COPY_NAME} could not copy {intent.target_ref}.",
            result,
        )
        return intent.controller, result

    copied_name = _effective_name(target)
    copied_tl = _add_pirate_subtype(_card_type_line(sink, target))
    copied_p, copied_t = _card_power_toughness(sink, target)
    copied_oracle_id = str(getattr(target, "oracle_id", "") or "")

    copy_meta: dict[str, Any] = {
        "copied_ref": str(getattr(target, "ref", intent.target_ref)),
        "copied_name": copied_name,
        "copied_oracle_id": copied_oracle_id,
        "type_line": copied_tl,
        "power": copied_p,
        "toughness": copied_t,
        "added_subtypes": ["pirate"],
        "granted_trigger": PIRATED_COPY_TRIGGER_TEXT,
        "controller": intent.controller,
        "source_ref": intent.source_ref,
        "turn_sequence": turn_seq,
    }

    annotations = getattr(source, "annotations", None)
    if not isinstance(annotations, dict):
        annotations = dict(annotations) if isinstance(annotations, Mapping) else {}
        source.annotations = annotations
    annotations[PIRATED_COPY_ANNOTATION_KEY] = copy_meta
    annotations["type_line"] = copied_tl
    annotations["power"] = copied_p
    annotations["toughness"] = copied_t
    source.printed_name = copied_name

    result = {
        "event": PIRATED_COPY_CLONE_EVENT,
        "controller": intent.controller,
        "source_ref": intent.source_ref,
        "copied": True,
        "target_ref": intent.target_ref,
        "copied_name": copied_name,
        "type_line": copied_tl,
        "power": copied_p,
        "toughness": copied_t,
        "granted_trigger": PIRATED_COPY_TRIGGER_TEXT,
        "turn_sequence": turn_seq,
    }
    _record_player_stat_entry(state, intent.controller, PIRATED_COPY_STATS_KEY, copy_meta)
    _log_event(
        sink,
        intent.controller,
        PIRATED_COPY_CLONE_EVENT,
        f"{PIRATED_COPY_NAME} entered as a copy of {copied_name} (Pirate, with same-name draw trigger).",
        result,
    )
    return intent.controller, result


def _draw_one_card(sink: Any, seat: str) -> str | None:
    draw_fn = getattr(sink, "draw_cards", None)
    if callable(draw_fn):
        draw_fn(seat, 1)
        return "draw_cards"
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    player = players.get(seat)
    if player is None:
        return None
    zones = getattr(player, "zones", None)
    if not isinstance(zones, Mapping):
        return None
    library = zones.get("library")
    hand = zones.get("hand")
    if not isinstance(library, list) or not isinstance(hand, list) or not library:
        return None
    top_oid = library.pop(0)
    hand.append(top_oid)
    cards = getattr(state, "cards", None) or {}
    top_card = cards.get(top_oid)
    if top_card is not None:
        top_card.zone = "hand"
    return str(top_oid)


def _execute_pirated_copy_draw(
    sink: Any,
    intent: PiratedCopyDrawIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    turn_seq = intent.turn_sequence or _current_turn_sequence(sink)
    pirated = _card_by_object_id_or_ref(sink, intent.source_ref)
    dealer = _card_by_object_id_or_ref(sink, intent.dealer_ref)
    if pirated is None or dealer is None or not pirated_copy_matches_damage_dealer(sink, pirated, dealer):
        result = {
            "event": PIRATED_COPY_DRAW_EVENT,
            "controller": intent.controller,
            "source_ref": intent.source_ref,
            "dealer_ref": intent.dealer_ref,
            "damaged_player": intent.damaged_player,
            "drew": False,
            "reason": "dealer_does_not_match",
            "turn_sequence": turn_seq,
        }
        return intent.controller, result

    drawn = _draw_one_card(sink, intent.controller)
    result = {
        "event": PIRATED_COPY_DRAW_EVENT,
        "controller": intent.controller,
        "source_ref": intent.source_ref,
        "dealer_ref": intent.dealer_ref,
        "damaged_player": intent.damaged_player,
        "drew": drawn is not None,
        "drawn": drawn,
        "turn_sequence": turn_seq,
    }
    _record_player_stat_entry(state, intent.controller, PIRATED_COPY_STATS_KEY, result)
    _log_event(
        sink,
        intent.controller,
        PIRATED_COPY_DRAW_EVENT,
        f"{PIRATED_COPY_NAME} trigger: {intent.controller} drew a card from {intent.dealer_ref} combat damage.",
        result,
    )
    return intent.controller, result


def execute_p2_b6_52_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, MoonlightHuntIntent):
        return _execute_moonlight_hunt(sink, intent)
    if isinstance(intent, PiratedCopyCloneIntent):
        return _execute_pirated_copy_clone(sink, intent)
    if isinstance(intent, PiratedCopyDrawIntent):
        return _execute_pirated_copy_draw(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b6_52 intent: {type(intent).__name__}")


def bind_p2_b6_52_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B6_52_OPS:
        return None
    controller = str(getattr(item, "controller", "") or raw_effect.get("controller") or "")
    source_ref = str(
        raw_effect.get("source_ref")
        or getattr(item, "source_object_id", None)
        or getattr(item, "ref", "")
        or ""
    )
    bound = dict(raw_effect)
    bound["controller"] = controller
    bound["source_ref"] = source_ref
    return bound
