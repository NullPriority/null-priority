"""Consolidated P2 Stage B runtime module: static_control_08_runtime.

Bundles: p2_b4_47_runtime, p2_b6_07_runtime
"""
from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Any, Iterable, Mapping
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from .context import card_has_semantic_capability, SemanticNodeError
from .semantic_runtime_helpers_01 import shared_resolve_state_87928090 as _resolve_state
from .semantic_runtime_helpers_02 import shared_current_turn_sequence_d6fcaa9f as _current_turn_sequence
from .semantic_runtime_helpers_02 import shared_card_by_ref_fb1de3e9 as _card_by_ref
from .semantic_runtime_helpers_01 import shared_card_record_for_371592cf as _card_record_for
from .semantic_runtime_helpers_01 import shared_log_event_01936d56 as _log_event


# === p2_b4_47_runtime ===
# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

KARMIC_JUSTICE_ORACLE_ID = "9ea58595-fcb9-455c-9558-b6a3fb2b83c5"
KARMIC_JUSTICE_NAME = "Karmic Justice"
KARMIC_JUSTICE_CAPABILITY = (
    "trigger.permanent_destroyed.karmic_justice_destroy_opponent_permanent"
)
KARMIC_JUSTICE_TEMPLATE_ID = "p2-b4-47-karmic-justice-trigger-v1"
KARMIC_JUSTICE_OP = "p2_b4_47_karmic_justice_trigger"
KARMIC_JUSTICE_HANDLER_ID = "choice.p2_b4_47.karmic_justice_trigger.v1"
KARMIC_JUSTICE_EVENT = "p2.b4_47.karmic_justice.destroyed"
KARMIC_JUSTICE_DECLINED_EVENT = "p2.b4_47.karmic_justice.declined"
KARMIC_JUSTICE_INDESTRUCTIBLE_EVENT = "p2.b4_47.karmic_justice.indestructible"
KARMIC_JUSTICE_STATS_KEY = "p2_b4_47_karmic_justice_records"

SEAL_OF_THE_GUILDPACT_ORACLE_ID = "9a2d60bc-3024-4a1b-ad74-81645fd227c4"
SEAL_OF_THE_GUILDPACT_NAME = "Seal of the Guildpact"

SEAL_CHOOSE_COLORS_CAPABILITY = "replacement.seal_of_the_guildpact.choose_two_colors"
SEAL_CHOOSE_COLORS_TEMPLATE_ID = "p2-b4-47-seal-of-the-guildpact-choose-colors-v1"
SEAL_CHOOSE_COLORS_OP = "p2_b4_47_seal_choose_colors"
SEAL_CHOOSE_COLORS_HANDLER_ID = "choice.p2_b4_47.seal_choose_colors.v1"
SEAL_CHOOSE_COLORS_EVENT = "p2.b4_47.seal_of_the_guildpact.colors_chosen"
SEAL_CHOICE_STATS_KEY = "p2_b4_47_seal_chosen_colors"
SEAL_CHOICE_ANNOTATION = "p2_b4_47_seal_chosen_colors"

SEAL_COST_REDUCTION_CAPABILITY = (
    "static.cost_reduction.seal_of_the_guildpact_chosen_colors"
)
SEAL_COST_REDUCTION_TEMPLATE_ID = "p2-b4-47-seal-of-the-guildpact-cost-reduction-v1"
SEAL_COST_REDUCTION_OP = "p2_b4_47_seal_cost_reduction"
SEAL_COST_REDUCTION_HANDLER_ID = "choice.p2_b4_47.seal_cost_reduction.v1"
SEAL_COST_REDUCTION_EVENT = "p2.b4_47.seal_of_the_guildpact.cost_reduced"

WUBRG_COLORS: tuple[str, ...] = ("W", "U", "B", "R", "G")
_COLOR_ALIASES: dict[str, str] = {
    "W": "W",
    "WHITE": "W",
    "U": "U",
    "BLUE": "U",
    "B": "B",
    "BLACK": "B",
    "R": "R",
    "RED": "R",
    "G": "G",
    "GREEN": "G",
}

_MANA_TOKEN_RE = re.compile(r"\{([^}]+)\}")

P2_B4_47_ORACLE_IDS: dict[str, str] = {
    KARMIC_JUSTICE_NAME: KARMIC_JUSTICE_ORACLE_ID,
    SEAL_OF_THE_GUILDPACT_NAME: SEAL_OF_THE_GUILDPACT_ORACLE_ID,
}

P2_B4_47_OPS: frozenset[str] = frozenset(
    {
        KARMIC_JUSTICE_OP,
        SEAL_CHOOSE_COLORS_OP,
        SEAL_COST_REDUCTION_OP,
    }
)


# ---------------------------------------------------------------------------
# Generic helpers
# ---------------------------------------------------------------------------







def _card_by_object_id_or_ref(host_or_query: Any, identifier: str) -> Any | None:
    if not identifier:
        return None
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    card = cards.get(identifier)
    if card is not None:
        return card
    return _card_by_ref(state, identifier)


def _player_stats(state: Any, seat: str) -> dict[str, Any]:
    players = getattr(state, "players", None) or {}
    player = players.get(seat)
    if player is None:
        raise SemanticNodeError(f"Unknown player seat: {seat!r}")
    stats = getattr(player, "stats", None)
    if stats is None:
        stats = {}
        player.stats = stats
    return stats


def _player_in_game(state: Any, seat: str) -> bool:
    players = getattr(state, "players", None) or {}
    player = players.get(seat)
    if player is None:
        return False
    return bool(getattr(player, "in_game", True))


def _record_event(sink: Any, event_type: str, payload: dict[str, Any]) -> None:
    state = _resolve_state(sink)
    if hasattr(sink, "_record_event"):
        sink._record_event(event_type, payload)
        return
    if hasattr(state, "record_event"):
        state.record_event(event_type, payload)
        return
    events = getattr(state, "events", None)
    if isinstance(events, list):
        events.append({"kind": event_type, "payload": payload})


def _card_type_line(card: Any, db: Any = None) -> str:
    tl = getattr(card, "type_line", None)
    if isinstance(tl, str) and tl:
        return tl
    card_record = getattr(card, "card", None)
    if card_record is not None:
        rtl = getattr(card_record, "type_line", None)
        if isinstance(rtl, str) and rtl:
            return rtl
    if db is not None:
        oid = getattr(card, "oracle_id", None)
        name = getattr(card, "printed_name", None)
        try:
            rec = db.by_oracle_id(oid) if oid and hasattr(db, "by_oracle_id") else None
            if rec is None and name and hasattr(db, "lookup"):
                rec = db.lookup(name)
            if rec is not None and isinstance(getattr(rec, "type_line", None), str):
                return rec.type_line
        except Exception:
            pass
    anns = getattr(card, "annotations", None)
    if isinstance(anns, Mapping):
        atl = anns.get("type_line")
        if isinstance(atl, str) and atl:
            return atl
    return ""




def _card_has_indestructible(card: Any, db: Any = None) -> bool:
    anns = getattr(card, "annotations", None)
    if isinstance(anns, Mapping):
        if anns.get("indestructible") is True:
            return True
        kws = anns.get("keywords") or ()
        if isinstance(kws, (list, tuple, set, frozenset)):
            if any(str(k).strip().lower() == "indestructible" for k in kws):
                return True
    kws_attr = getattr(card, "keywords", None) or ()
    if isinstance(kws_attr, (list, tuple, set, frozenset)):
        if any(str(k).strip().lower() == "indestructible" for k in kws_attr):
            return True
    if db is not None:
        name = getattr(card, "printed_name", None)
        if name and hasattr(db, "lookup"):
            try:
                rec = db.lookup(name)
                if rec is not None:
                    rkws = getattr(rec, "keywords", ()) or ()
                    if any(str(k).strip().lower() == "indestructible" for k in rkws):
                        return True
            except Exception:
                pass
    return False


def _card_colors(card: Any, db: Any = None) -> tuple[str, ...]:
    """Return canonical distinct WUBRG colors of ``card`` in WUBRG order."""
    raw: list[str] = []
    anns = getattr(card, "annotations", None)
    if isinstance(anns, Mapping):
        ann_colors = anns.get("colors")
        if isinstance(ann_colors, (list, tuple, set, frozenset)):
            raw.extend(str(c) for c in ann_colors)
    colors_attr = getattr(card, "colors", None)
    if colors_attr:
        raw.extend(str(c) for c in colors_attr)
    if not raw and db is not None:
        name = getattr(card, "printed_name", None)
        if name and hasattr(db, "lookup"):
            try:
                rec = db.lookup(name)
                if rec is not None:
                    rc = getattr(rec, "colors", None)
                    if rc:
                        raw.extend(str(c) for c in rc)
            except Exception:
                pass
    if not raw:
        mana_cost = _card_mana_cost(card, db)
        if mana_cost:
            for token in _MANA_TOKEN_RE.findall(mana_cost):
                for ch in token.upper():
                    if ch in WUBRG_COLORS:
                        raw.append(ch)
    found: set[str] = set()
    for item in raw:
        norm = _COLOR_ALIASES.get(str(item).strip().upper())
        if norm is not None:
            found.add(norm)
    return tuple(c for c in WUBRG_COLORS if c in found)


def _card_mana_cost(card: Any, db: Any = None) -> str:
    mc = getattr(card, "mana_cost", None)
    if isinstance(mc, str) and mc:
        return mc
    anns = getattr(card, "annotations", None)
    if isinstance(anns, Mapping):
        amc = anns.get("mana_cost")
        if isinstance(amc, str) and amc:
            return amc
    if db is not None:
        name = getattr(card, "printed_name", None)
        if name and hasattr(db, "lookup"):
            try:
                rec = db.lookup(name)
                if rec is not None and isinstance(getattr(rec, "mana_cost", None), str):
                    return rec.mana_cost
            except Exception:
                pass
    return ""


def normalize_color(value: Any) -> str:
    """Normalize a single color string to one of ``W``, ``U``, ``B``, ``R``, ``G``."""
    if not isinstance(value, str):
        raise SemanticNodeError(f"Expected color string, got {type(value).__name__}")
    norm = _COLOR_ALIASES.get(value.strip().upper())
    if norm is None:
        raise SemanticNodeError(f"Invalid Magic color: {value!r}")
    return norm


def normalize_two_distinct_colors(values: Any) -> tuple[str, str]:
    """Validate and canonicalize exactly two distinct WUBRG colors."""
    if not isinstance(values, (list, tuple, set, frozenset)):
        raise SemanticNodeError(
            f"chosen_colors must be a sequence of two distinct colors, got {type(values).__name__}"
        )
    items = list(values)
    if len(items) != 2:
        raise SemanticNodeError(
            f"Seal of the Guildpact requires exactly 2 colors, got {len(items)}"
        )
    c1 = normalize_color(items[0])
    c2 = normalize_color(items[1])
    if c1 == c2:
        raise SemanticNodeError(
            f"Seal of the Guildpact requires two distinct colors, got duplicate {c1!r}"
        )
    return tuple(c for c in WUBRG_COLORS if c in (c1, c2))  # type: ignore[return-value]


def _move_permanent_to_graveyard(sink: Any, card: Any) -> None:
    """Destroy a permanent by moving it to its owner's graveyard (or removing token)."""
    state = _resolve_state(sink)
    oid = getattr(card, "object_id", None)
    if getattr(card, "is_token", False):
        if oid and hasattr(state, "cards") and oid in state.cards:
            card.zone = "exile"
            players = getattr(state, "players", None) or {}
            owner = players.get(getattr(card, "owner", ""))
            ctrl = players.get(getattr(card, "controller", ""))
            for pl in (owner, ctrl):
                if pl is not None and hasattr(pl, "zones"):
                    bf = pl.zones.get("battlefield")
                    if isinstance(bf, list) and oid in bf:
                        bf.remove(oid)
            state.cards.pop(oid, None)
            return
    if hasattr(sink, "move_card") and oid:
        sink.move_card(oid, "graveyard")
        return
    try:
        from ..zone_transitions import ZoneTransitionOwner

        if hasattr(state, "players") and oid:
            owner_helper = ZoneTransitionOwner(sink)
            owner_helper.move_card(oid, "graveyard")
            return
    except Exception:
        pass
    if oid:
        old_ctrl = getattr(card, "controller", None)
        owner = getattr(card, "owner", old_ctrl)
        players = getattr(state, "players", None) or {}
        for seat in (old_ctrl, owner):
            pl = players.get(seat)
            if pl is not None and hasattr(pl, "zones"):
                bf = pl.zones.get("battlefield")
                if isinstance(bf, list) and oid in bf:
                    bf.remove(oid)
        card.zone = "graveyard"
        card.controller = owner
        owner_pl = players.get(owner)
        if owner_pl is not None and hasattr(owner_pl, "zones"):
            gy = owner_pl.zones.setdefault("graveyard", [])
            if oid not in gy:
                gy.append(oid)


# ---------------------------------------------------------------------------
# 1. Karmic Justice
# ---------------------------------------------------------------------------

def should_trigger_karmic_justice(
    host_or_query: Any,
    *,
    karmic_controller: str,
    destroyed_permanent_controller: str,
    destroyed_permanent_type_line: str,
    destroy_source_controller: str | None,
    destroy_cause: str = "spell_or_ability",
) -> bool:
    """Return True iff Karmic Justice's trigger condition is met (CR 603.2, 603.10a).

    Requires:
    - destroyed permanent was controlled by Karmic Justice's controller;
    - destroyed permanent was a noncreature permanent (lowercase type check);
    - destruction was caused by a spell or ability (not SBA / combat / sacrifice);
    - controller of that spell or ability is an opponent (distinct seat in game).
    """
    if destroyed_permanent_controller != karmic_controller:
        return False
    if not destroy_source_controller or destroy_source_controller == karmic_controller:
        return False
    state = _resolve_state(host_or_query)
    if not _player_in_game(state, destroy_source_controller):
        return False
    normalized_cause = str(destroy_cause or "").strip().lower()
    if normalized_cause not in {"spell", "ability", "spell_or_ability", "effect"}:
        return False
    parts = type_parts(destroyed_permanent_type_line or "")
    if any("creature" in p for p in parts):
        return False
    return True


def legal_karmic_justice_targets(
    host_or_query: Any,
    *,
    opponent_seat: str,
) -> tuple[str, ...]:
    """Return sorted refs of all permanents on the battlefield controlled by ``opponent_seat``."""
    state = _resolve_state(host_or_query)
    if not opponent_seat or not _player_in_game(state, opponent_seat):
        return ()
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if getattr(card, "zone", None) != "battlefield":
            continue
        if getattr(card, "controller", None) != opponent_seat:
            continue
        ref = getattr(card, "ref", None)
        if isinstance(ref, str) and ref:
            refs.append(ref)
    return tuple(sorted(refs))


@dataclass(frozen=True, slots=True)
class KarmicJusticeDestroyIntent:
    """Resolved intent for Karmic Justice's triggered ability."""

    player: str
    source_ref: str
    source_object_id: str | None
    opponent_seat: str
    target_ref: str | None
    destroyed_ref: str | None = None
    turn_sequence: int = 0
    capability: str = KARMIC_JUSTICE_CAPABILITY


def _execute_karmic_justice(
    sink: Any,
    intent: KarmicJusticeDestroyIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    db = getattr(sink, "db", None)
    turn_seq = intent.turn_sequence or _current_turn_sequence(state)

    if not intent.target_ref:
        payload = {
            "controller": intent.player,
            "source_ref": intent.source_ref,
            "source_object_id": intent.source_object_id,
            "opponent_seat": intent.opponent_seat,
            "destroyed_ref": intent.destroyed_ref,
            "target_ref": None,
            "declined": True,
            "turn_sequence": turn_seq,
        }
        _record_event(sink, KARMIC_JUSTICE_DECLINED_EVENT, payload)
        return (KARMIC_JUSTICE_DECLINED_EVENT, payload)

    target = _card_by_ref(state, intent.target_ref)
    if target is None or getattr(target, "zone", None) != "battlefield":
        raise SemanticNodeError(
            f"Karmic Justice target {intent.target_ref!r} is not on the battlefield"
        )
    if getattr(target, "controller", None) != intent.opponent_seat:
        raise SemanticNodeError(
            f"Karmic Justice target {intent.target_ref!r} is not controlled by opponent {intent.opponent_seat!r}"
        )

    indestructible = _card_has_indestructible(target, db)
    if not indestructible:
        _move_permanent_to_graveyard(sink, target)

    record = {
        "controller": intent.player,
        "source_ref": intent.source_ref,
        "source_object_id": intent.source_object_id,
        "opponent_seat": intent.opponent_seat,
        "destroyed_ref": intent.destroyed_ref,
        "target_ref": intent.target_ref,
        "target_object_id": getattr(target, "object_id", None),
        "indestructible": indestructible,
        "destroyed": not indestructible,
        "turn_sequence": turn_seq,
    }
    stats = _player_stats(state, intent.player)
    records = list(stats.get(KARMIC_JUSTICE_STATS_KEY) or [])
    records.append(record)
    stats[KARMIC_JUSTICE_STATS_KEY] = records

    event_name = (
        KARMIC_JUSTICE_INDESTRUCTIBLE_EVENT if indestructible else KARMIC_JUSTICE_EVENT
    )
    _record_event(sink, event_name, record)
    return (event_name, record)


# ---------------------------------------------------------------------------
# 2. Seal of the Guildpact
# ---------------------------------------------------------------------------

def _seal_record_key(source_ref: str, source_object_id: str | None) -> str:
    return f"{source_ref}::{source_object_id or ''}"


def get_seal_chosen_colors(
    host_or_query: Any,
    *,
    source_ref: str,
    source_object_id: str | None = None,
) -> tuple[str, ...] | None:
    """Return the CR 400.7-verified two chosen colors for a Seal of the Guildpact on the battlefield."""
    state = _resolve_state(host_or_query)
    card = (
        _card_by_object_id_or_ref(state, source_object_id)
        if source_object_id
        else _card_by_ref(state, source_ref)
    )
    if card is None or getattr(card, "zone", None) != "battlefield":
        return None
    card_oid = getattr(card, "object_id", None)
    card_ref = getattr(card, "ref", source_ref)
    if source_object_id is not None and card_oid != source_object_id:
        return None
    controller = getattr(card, "controller", None)
    if not controller:
        return None
    players = getattr(state, "players", None) or {}
    player = players.get(controller)
    if player is None:
        return None
    stats = getattr(player, "stats", None) or {}
    riders = stats.get(SEAL_CHOICE_STATS_KEY) or {}
    key = _seal_record_key(card_ref, card_oid)
    entry = riders.get(key)
    if isinstance(entry, Mapping):
        if entry.get("source_object_id") != card_oid:
            return None
        colors = entry.get("chosen_colors")
        if isinstance(colors, (list, tuple)) and len(colors) == 2:
            return tuple(str(c) for c in colors)
    anns = getattr(card, "annotations", None)
    if isinstance(anns, Mapping):
        ann = anns.get(SEAL_CHOICE_ANNOTATION)
        if isinstance(ann, Mapping) and ann.get("source_object_id") == card_oid:
            colors = ann.get("chosen_colors")
            if isinstance(colors, (list, tuple)) and len(colors) == 2:
                return tuple(str(c) for c in colors)
    return None


def compute_seal_cost_reduction(
    host_or_query: Any,
    *,
    caster_seat: str,
    spell_colors: Iterable[str],
    db: Any = None,
) -> int:
    """Compute total generic mana cost reduction from all Seals of the Guildpact
    controlled by ``caster_seat`` on the battlefield (CR 601.2f, CR 400.7).

    Each Seal reduces the spell's generic cost by {1} for each of its chosen
    colors that the spell is (0, 1, or 2 per Seal; multiple Seals stack).
    """
    state = _resolve_state(host_or_query)
    if not caster_seat or not _player_in_game(state, caster_seat):
        return 0
    normalized_spell_colors: set[str] = set()
    for c in spell_colors:
        norm = _COLOR_ALIASES.get(str(c).strip().upper())
        if norm is not None:
            normalized_spell_colors.add(norm)
    if not normalized_spell_colors:
        return 0

    cards = getattr(state, "cards", None) or {}
    total_reduction = 0
    for card in cards.values():
        if getattr(card, "zone", None) != "battlefield":
            continue
        if getattr(card, "controller", None) != caster_seat:
            continue
        oid = getattr(card, "oracle_id", None)
        if not card_has_semantic_capability(card, (SEAL_CHOOSE_COLORS_CAPABILITY, SEAL_COST_REDUCTION_CAPABILITY)):
            continue
        chosen = get_seal_chosen_colors(
            state,
            source_ref=getattr(card, "ref", ""),
            source_object_id=getattr(card, "object_id", None),
        )
        if not chosen:
            continue
        total_reduction += sum(1 for c in chosen if c in normalized_spell_colors)
    return total_reduction


def apply_generic_cost_reduction(mana_cost: str, reduction: int) -> str:
    """Apply a nonnegative generic mana cost reduction to a mana cost string (CR 601.2f).

    Never reduces colored mana symbols and never reduces generic below 0.
    """
    if reduction <= 0 or not mana_cost:
        return mana_cost
    tokens = _MANA_TOKEN_RE.findall(mana_cost)
    if not tokens:
        return mana_cost
    remaining = reduction
    new_tokens: list[str] = []
    for tok in tokens:
        if tok.isdigit() and remaining > 0:
            val = int(tok)
            if val > remaining:
                new_tokens.append(str(val - remaining))
                remaining = 0
            else:
                remaining -= val
        else:
            new_tokens.append(tok)
    if not new_tokens:
        return "{0}"
    return "".join(f"{{{t}}}" for t in new_tokens)


def cleanup_seal_chosen_colors(host_or_query: Any, *, owner_seat: str | None = None) -> int:
    """Prune stale CR 400.7 riders for Seals no longer on the battlefield with matching object_id."""
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    seats = [owner_seat] if owner_seat else list(players.keys())
    removed = 0
    for seat in seats:
        player = players.get(seat)
        if player is None:
            continue
        stats = getattr(player, "stats", None)
        if not isinstance(stats, dict):
            continue
        riders = stats.get(SEAL_CHOICE_STATS_KEY)
        if not isinstance(riders, dict):
            continue
        kept: dict[str, Any] = {}
        for key, entry in riders.items():
            if not isinstance(entry, Mapping):
                removed += 1
                continue
            ref = str(entry.get("source_ref") or "")
            oid = entry.get("source_object_id")
            card = _card_by_object_id_or_ref(state, oid) if oid else _card_by_ref(state, ref)
            if (
                card is not None
                and getattr(card, "zone", None) == "battlefield"
                and getattr(card, "object_id", None) == oid
                and getattr(card, "controller", None) == seat
            ):
                kept[key] = entry
            else:
                removed += 1
        stats[SEAL_CHOICE_STATS_KEY] = kept
    return removed


@dataclass(frozen=True, slots=True)
class SealOfTheGuildpactChooseColorsIntent:
    """Resolved intent for Seal of the Guildpact's enters-the-battlefield color choice."""

    player: str
    source_ref: str
    source_object_id: str | None
    chosen_colors: tuple[str, str]
    turn_sequence: int = 0
    capability: str = SEAL_CHOOSE_COLORS_CAPABILITY


@dataclass(frozen=True, slots=True)
class SealOfTheGuildpactCostReductionIntent:
    """Resolved intent for Seal of the Guildpact's static spell cost reduction."""

    player: str
    source_ref: str
    source_object_id: str | None
    spell_ref: str | None = None
    spell_colors: tuple[str, ...] = ()
    reduction: int = 0
    mana_cost_before: str = ""
    mana_cost_after: str = ""
    turn_sequence: int = 0
    capability: str = SEAL_COST_REDUCTION_CAPABILITY


def _execute_seal_choose_colors(
    sink: Any,
    intent: SealOfTheGuildpactChooseColorsIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    colors = normalize_two_distinct_colors(intent.chosen_colors)
    turn_seq = intent.turn_sequence or _current_turn_sequence(state)

    card = (
        _card_by_object_id_or_ref(state, intent.source_object_id)
        if intent.source_object_id
        else _card_by_ref(state, intent.source_ref)
    )
    if card is None:
        raise SemanticNodeError(
            f"Seal of the Guildpact source {intent.source_ref!r} not found"
        )
    actual_oid = getattr(card, "object_id", intent.source_object_id)
    actual_ref = getattr(card, "ref", intent.source_ref)

    record = {
        "controller": intent.player,
        "source_ref": actual_ref,
        "source_object_id": actual_oid,
        "chosen_colors": list(colors),
        "turn_sequence": turn_seq,
    }
    stats = _player_stats(state, intent.player)
    riders = dict(stats.get(SEAL_CHOICE_STATS_KEY) or {})
    riders[_seal_record_key(actual_ref, actual_oid)] = record
    stats[SEAL_CHOICE_STATS_KEY] = riders

    anns = getattr(card, "annotations", None)
    if isinstance(anns, dict):
        anns[SEAL_CHOICE_ANNOTATION] = dict(record)
    else:
        new_anns = dict(anns or {})
        new_anns[SEAL_CHOICE_ANNOTATION] = dict(record)
        card.annotations = new_anns

    _record_event(sink, SEAL_CHOOSE_COLORS_EVENT, record)
    return (SEAL_CHOOSE_COLORS_EVENT, record)


def _execute_seal_cost_reduction(
    sink: Any,
    intent: SealOfTheGuildpactCostReductionIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    db = getattr(sink, "db", None)
    turn_seq = intent.turn_sequence or _current_turn_sequence(state)

    spell_colors = intent.spell_colors
    mana_cost_before = intent.mana_cost_before
    if intent.spell_ref:
        spell_card = _card_by_ref(state, intent.spell_ref)
        if spell_card is not None:
            if not spell_colors:
                spell_colors = _card_colors(spell_card, db)
            if not mana_cost_before:
                mana_cost_before = _card_mana_cost(spell_card, db)

    reduction = compute_seal_cost_reduction(
        state,
        caster_seat=intent.player,
        spell_colors=spell_colors,
        db=db,
    )
    mana_cost_after = apply_generic_cost_reduction(mana_cost_before, reduction)
    payload = {
        "controller": intent.player,
        "source_ref": intent.source_ref,
        "source_object_id": intent.source_object_id,
        "spell_ref": intent.spell_ref,
        "spell_colors": list(spell_colors),
        "reduction": reduction,
        "mana_cost_before": mana_cost_before,
        "mana_cost_after": mana_cost_after,
        "turn_sequence": turn_seq,
    }
    _record_event(sink, SEAL_COST_REDUCTION_EVENT, payload)
    return (SEAL_COST_REDUCTION_EVENT, payload)


# ---------------------------------------------------------------------------
# Registration tuples, binder, and intent dispatcher
# ---------------------------------------------------------------------------

P2_B4_47_INTENT_TYPES = (
    KarmicJusticeDestroyIntent,
    SealOfTheGuildpactChooseColorsIntent,
    SealOfTheGuildpactCostReductionIntent,
)


def bind_p2_b4_47_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    """Bind raw stack effects for ``p2-b4-47`` ops onto canonical fields."""
    op = raw_effect.get("op")
    if op not in P2_B4_47_OPS:
        return None
    state = _resolve_state(host)
    bound = dict(raw_effect)
    source_oid = getattr(item, "source_object_id", None) or getattr(
        item, "card_object_id", None
    )
    if source_oid and not bound.get("_source_object_id"):
        bound["_source_object_id"] = source_oid
    if source_oid and not bound.get("_source_ref"):
        card = (getattr(state, "cards", None) or {}).get(source_oid)
        if card is not None and getattr(card, "ref", None):
            bound["_source_ref"] = card.ref
    controller = getattr(item, "controller", None)
    if controller and not bound.get("player"):
        bound["player"] = controller
    if "_turn_sequence" not in bound:
        bound["_turn_sequence"] = _current_turn_sequence(state)

    if op == KARMIC_JUSTICE_OP:
        ctx = getattr(item, "context", None) or {}
        if isinstance(ctx, Mapping):
            for key in ("opponent_seat", "destroyed_ref", "target_ref"):
                if key in ctx and key not in bound:
                    bound[key] = ctx[key]
    elif op == SEAL_CHOOSE_COLORS_OP:
        ctx = getattr(item, "context", None) or {}
        if isinstance(ctx, Mapping) and "chosen_colors" in ctx and "chosen_colors" not in bound:
            bound["chosen_colors"] = ctx["chosen_colors"]
    elif op == SEAL_COST_REDUCTION_OP:
        ctx = getattr(item, "context", None) or {}
        if isinstance(ctx, Mapping):
            for key in ("spell_ref", "spell_colors", "mana_cost_before"):
                if key in ctx and key not in bound:
                    bound[key] = ctx[key]
    return bound


def execute_p2_b4_47_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, KarmicJusticeDestroyIntent):
        return _execute_karmic_justice(sink, intent)
    if isinstance(intent, SealOfTheGuildpactChooseColorsIntent):
        return _execute_seal_choose_colors(sink, intent)
    if isinstance(intent, SealOfTheGuildpactCostReductionIntent):
        return _execute_seal_cost_reduction(sink, intent)
    raise SemanticNodeError(f"Unsupported p2-b4-47 intent: {type(intent).__name__}")


# === p2_b6_07_runtime ===
# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

PYROPHOBIA_ORACLE_ID = "fa70903d-3c8b-49f7-8817-f708b5ba250f"
PYROPHOBIA_NAME = "Pyrophobia"
PYROPHOBIA_TEMPLATE_ID = "p2-b6-07-pyrophobia-v1"
PYROPHOBIA_OP = "p2_b6_07_pyrophobia"
PYROPHOBIA_HANDLER_ID = "choice.p2_b6_07.pyrophobia.v1"
PYROPHOBIA_CAPABILITY = "spell.pyrophobia.deal_3_damage_cowards_cant_block"
PYROPHOBIA_EVENT = "p2.b6_07.pyrophobia.resolved"
PYROPHOBIA_DAMAGE_AMOUNT = 3
PYROPHOBIA_STATS_KEY = "p2_b6_07_cowards_cant_block"

TRUEHEART_TWINS_ORACLE_ID = "5d3be0d2-0940-4904-9f12-de592c990bdb"
TRUEHEART_TWINS_NAME = "Trueheart Twins"
TRUEHEART_TWINS_EXERT_TEMPLATE_ID = "p2-b6-07-trueheart-twins-exert-v1"
TRUEHEART_TWINS_PUMP_TEMPLATE_ID = "p2-b6-07-trueheart-twins-pump-v1"
TRUEHEART_TWINS_EXERT_OP = "p2_b6_07_trueheart_twins_exert"
TRUEHEART_TWINS_PUMP_OP = "p2_b6_07_trueheart_twins_pump"
TRUEHEART_TWINS_EXERT_HANDLER_ID = "choice.p2_b6_07.trueheart_twins_exert.v1"
TRUEHEART_TWINS_PUMP_HANDLER_ID = "choice.p2_b6_07.trueheart_twins_pump.v1"
TRUEHEART_TWINS_EXERT_CAPABILITY = "static.trueheart_twins.optional_attack_exert"
TRUEHEART_TWINS_PUMP_CAPABILITY = "trigger.trueheart_twins.exert_creature_team_pump"
TRUEHEART_TWINS_EXERT_EVENT = "p2.b6_07.trueheart_twins.exerted"
TRUEHEART_TWINS_PUMP_EVENT = "p2.b6_07.trueheart_twins.pumped"
TRUEHEART_TWINS_PUMP_ANNOTATION = "p2_b6_07_trueheart_twins_pump"
TRUEHEART_TWINS_STATS_KEY = "p2_b6_07_trueheart_twins_riders"
TRUEHEART_OPTION_EXERT = "exert"
TRUEHEART_OPTION_DECLINE = "decline"

P2_B6_07_ORACLE_IDS: dict[str, str] = {
    PYROPHOBIA_NAME: PYROPHOBIA_ORACLE_ID,
    TRUEHEART_TWINS_NAME: TRUEHEART_TWINS_ORACLE_ID,
}

P2_B6_07_OPS: frozenset[str] = frozenset(
    {
        PYROPHOBIA_OP,
        TRUEHEART_TWINS_EXERT_OP,
        TRUEHEART_TWINS_PUMP_OP,
    }
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------









def _card_type_parts(host_or_query: Any, card: Any) -> tuple[set[str], set[str], set[str]]:
    type_line = ""
    rec = _card_record_for(host_or_query, card)
    if rec is not None:
        type_line = str(getattr(rec, "type_line", "") or "")
    if not type_line:
        annotations = getattr(card, "annotations", None) or {}
        if isinstance(annotations, Mapping):
            type_line = str(annotations.get("type_line", "") or "")
    if not type_line:
        type_line = str(getattr(card, "type_line", "") or "")
    types, subtypes, supertypes = type_parts(type_line)
    return set(types), set(subtypes), set(supertypes)


def _is_creature_on_battlefield(host_or_query: Any, card: Any) -> bool:
    if getattr(card, "zone", None) != "battlefield":
        return False
    if getattr(card, "phased_out", False):
        return False
    types, _, _ = _card_type_parts(host_or_query, card)
    return "creature" in types


def _is_coward(host_or_query: Any, card: Any) -> bool:
    _, subtypes, _ = _card_type_parts(host_or_query, card)
    return "coward" in subtypes


def legal_battlefield_creatures(host_or_query: Any) -> tuple[str, ...]:
    """Return sorted refs of all creatures currently on the battlefield."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs = [
        str(card.ref)
        for card in cards.values()
        if getattr(card, "ref", None) and _is_creature_on_battlefield(host_or_query, card)
    ]
    return tuple(sorted(refs))




def cowards_cant_block_active(
    host_or_query: Any,
    *,
    turn_sequence: int | None = None,
) -> bool:
    """Return True if a Pyrophobia 'Cowards can't block this turn' rider is active."""
    state = _resolve_state(host_or_query)
    cur_turn = _current_turn_sequence(host_or_query) if turn_sequence is None else turn_sequence
    players = getattr(state, "players", None) or {}
    for pstate in players.values():
        stats = getattr(pstate, "stats", None)
        if not isinstance(stats, Mapping):
            continue
        riders = stats.get(PYROPHOBIA_STATS_KEY)
        if not isinstance(riders, list):
            continue
        for rider in riders:
            if isinstance(rider, Mapping) and rider.get("turn_sequence") == cur_turn:
                return True
    return False


def cowards_can_block(
    host_or_query: Any,
    card: Any,
    *,
    turn_sequence: int | None = None,
) -> bool:
    """Return False if ``card`` is a Coward while Pyrophobia's restriction is active."""
    if not _is_coward(host_or_query, card):
        return True
    return not cowards_cant_block_active(host_or_query, turn_sequence=turn_sequence)


def trueheart_twins_pump_bonus(
    host_or_query: Any,
    card: Any,
    *,
    turn_sequence: int | None = None,
) -> tuple[int, int]:
    """Return total ``(power_delta, toughness_delta)`` from Trueheart Twins for this turn."""
    cur_turn = _current_turn_sequence(host_or_query) if turn_sequence is None else turn_sequence
    annotations = getattr(card, "annotations", None)
    if not isinstance(annotations, Mapping):
        return (0, 0)
    entries = annotations.get(TRUEHEART_TWINS_PUMP_ANNOTATION)
    if not isinstance(entries, list):
        return (0, 0)
    power_total = 0
    toughness_total = 0
    for entry in entries:
        if not isinstance(entry, Mapping):
            continue
        if entry.get("turn_sequence") != cur_turn:
            continue
        power_total += int(entry.get("power_delta", 0) or 0)
        toughness_total += int(entry.get("toughness_delta", 0) or 0)
    return (power_total, toughness_total)


def _apply_damage_to_creature(sink: Any, actor: str, target: Any, amount: int) -> int:
    if amount <= 0:
        return 0
    current = int(getattr(target, "marked_damage", 0) or 0)
    target.marked_damage = current + amount
    return amount


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class PyrophobiaIntent:
    controller: str
    source_ref: str
    target_ref: str = ""
    turn_sequence: int | None = None


@dataclass(frozen=True, slots=True)
class TrueheartTwinsExertIntent:
    controller: str
    source_ref: str
    turn_sequence: int | None = None


@dataclass(frozen=True, slots=True)
class TrueheartTwinsPumpIntent:
    controller: str
    source_ref: str
    exerted_ref: str = ""
    turn_sequence: int | None = None


P2_B6_07_INTENT_TYPES = (
    PyrophobiaIntent,
    TrueheartTwinsExertIntent,
    TrueheartTwinsPumpIntent,
)


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def _execute_pyrophobia(sink: Any, intent: PyrophobiaIntent) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.controller
    cur_turn = _current_turn_sequence(sink) if intent.turn_sequence is None else intent.turn_sequence
    target = _card_by_ref(sink, intent.target_ref) if intent.target_ref else None
    target_legal = target is not None and _is_creature_on_battlefield(sink, target)

    if not target_legal:
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "target_ref": intent.target_ref,
            "damage_dealt": 0,
            "cowards_cant_block": False,
            "fizzled": True,
            "turn_sequence": cur_turn,
        }
        _log_event(
            sink,
            actor,
            PYROPHOBIA_EVENT,
            f"{PYROPHOBIA_NAME}: target creature missing or illegal (fizzled)",
            details,
        )
        return actor, details

    damage_dealt = _apply_damage_to_creature(sink, actor, target, PYROPHOBIA_DAMAGE_AMOUNT)

    # Record CR 400.7-durable turn-scoped blocking restriction on PlayerState.stats
    players = getattr(state, "players", None) or {}
    pstate = players.get(actor)
    if pstate is not None:
        stats = getattr(pstate, "stats", None)
        if not isinstance(stats, dict):
            stats = {}
            pstate.stats = stats
        riders = stats.get(PYROPHOBIA_STATS_KEY)
        if not isinstance(riders, list):
            riders = []
            stats[PYROPHOBIA_STATS_KEY] = riders
        riders.append(
            {
                "turn_sequence": cur_turn,
                "source_ref": intent.source_ref,
                "controller": actor,
                "target_ref": intent.target_ref,
            }
        )

    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "target_ref": str(getattr(target, "ref", intent.target_ref)),
        "target_object_id": str(getattr(target, "object_id", "")),
        "damage_dealt": damage_dealt,
        "marked_damage_after": int(getattr(target, "marked_damage", 0) or 0),
        "cowards_cant_block": True,
        "fizzled": False,
        "turn_sequence": cur_turn,
    }
    _log_event(
        sink,
        actor,
        PYROPHOBIA_EVENT,
        f"{PYROPHOBIA_NAME}: dealt {damage_dealt} damage to {details['target_ref']}; Cowards can't block this turn",
        details,
    )
    return actor, details


def _execute_trueheart_twins_exert(
    sink: Any,
    intent: TrueheartTwinsExertIntent,
) -> tuple[str, dict[str, Any]]:
    from ..exert_model import EXERT_PLAYER_ANNOTATION
    from ..tap_state import exert_permanent

    actor = intent.controller
    cur_turn = _current_turn_sequence(sink) if intent.turn_sequence is None else intent.turn_sequence
    source = _card_by_ref(sink, intent.source_ref) if intent.source_ref else None
    if source is None or not _is_creature_on_battlefield(sink, source):
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "exerted": False,
            "reason": "source_not_battlefield_creature",
            "turn_sequence": cur_turn,
        }
        _log_event(
            sink,
            actor,
            TRUEHEART_TWINS_EXERT_EVENT,
            f"{TRUEHEART_TWINS_NAME}: exert skipped (source not a battlefield creature)",
            details,
        )
        return actor, details

    if getattr(source, "controller", None) != actor:
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "exerted": False,
            "reason": "source_not_controlled_by_actor",
            "turn_sequence": cur_turn,
        }
        _log_event(
            sink,
            actor,
            TRUEHEART_TWINS_EXERT_EVENT,
            f"{TRUEHEART_TWINS_NAME}: exert skipped (source not controlled by actor)",
            details,
        )
        return actor, details

    used_engine_exert = False
    if hasattr(sink, "active_seats") and hasattr(sink, "_dispatch_semantic_event"):
        exert_permanent(
            sink,
            source,
            actor=actor,
            linked_program=None,
            trigger_batch=None,
            activation_price=False,
        )
        used_engine_exert = True
    else:
        annotations = getattr(source, "annotations", None)
        if not isinstance(annotations, dict):
            annotations = {}
            source.annotations = annotations
        existing = annotations.get(EXERT_PLAYER_ANNOTATION, [])
        if not isinstance(existing, list):
            existing = []
        annotations[EXERT_PLAYER_ANNOTATION] = sorted({*existing, actor})

    details = {
        "source_ref": str(getattr(source, "ref", intent.source_ref)),
        "source_object_id": str(getattr(source, "object_id", "")),
        "controller": actor,
        "exerted": True,
        "used_engine_exert": used_engine_exert,
        "turn_sequence": cur_turn,
    }
    _log_event(
        sink,
        actor,
        TRUEHEART_TWINS_EXERT_EVENT,
        f"{TRUEHEART_TWINS_NAME}: exerted {details['source_ref']} as it attacks",
        details,
    )
    return actor, details


def _execute_trueheart_twins_pump(
    sink: Any,
    intent: TrueheartTwinsPumpIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.controller
    cur_turn = _current_turn_sequence(sink) if intent.turn_sequence is None else intent.turn_sequence
    cards = getattr(state, "cards", None) or {}
    pumped_refs: list[str] = []

    for card in sorted(cards.values(), key=lambda c: str(getattr(c, "ref", "") or "")):
        if getattr(card, "controller", None) != actor:
            continue
        if not _is_creature_on_battlefield(sink, card):
            continue
        annotations = getattr(card, "annotations", None)
        if not isinstance(annotations, dict):
            annotations = {}
            card.annotations = annotations
        entries = annotations.get(TRUEHEART_TWINS_PUMP_ANNOTATION)
        if not isinstance(entries, list):
            entries = []
            annotations[TRUEHEART_TWINS_PUMP_ANNOTATION] = entries
        entries.append(
            {
                "turn_sequence": cur_turn,
                "power_delta": 1,
                "toughness_delta": 0,
                "source_ref": intent.source_ref,
                "exerted_ref": intent.exerted_ref,
            }
        )
        pumped_refs.append(str(getattr(card, "ref", "")))

    players = getattr(state, "players", None) or {}
    pstate = players.get(actor)
    if pstate is not None:
        stats = getattr(pstate, "stats", None)
        if not isinstance(stats, dict):
            stats = {}
            pstate.stats = stats
        riders = stats.get(TRUEHEART_TWINS_STATS_KEY)
        if not isinstance(riders, list):
            riders = []
            stats[TRUEHEART_TWINS_STATS_KEY] = riders
        riders.append(
            {
                "turn_sequence": cur_turn,
                "source_ref": intent.source_ref,
                "exerted_ref": intent.exerted_ref,
                "pumped_refs": pumped_refs,
                "power_delta": 1,
                "toughness_delta": 0,
            }
        )

    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "exerted_ref": intent.exerted_ref,
        "pumped_refs": pumped_refs,
        "power_delta": 1,
        "toughness_delta": 0,
        "turn_sequence": cur_turn,
    }
    _log_event(
        sink,
        actor,
        TRUEHEART_TWINS_PUMP_EVENT,
        f"{TRUEHEART_TWINS_NAME}: {len(pumped_refs)} creature(s) got +1/+0 until end of turn",
        details,
    )
    return actor, details


def execute_p2_b6_07_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, PyrophobiaIntent):
        return _execute_pyrophobia(sink, intent)
    if isinstance(intent, TrueheartTwinsExertIntent):
        return _execute_trueheart_twins_exert(sink, intent)
    if isinstance(intent, TrueheartTwinsPumpIntent):
        return _execute_trueheart_twins_pump(sink, intent)
    raise TypeError(f"Unsupported p2_b6_07 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b6_07_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B6_07_OPS:
        return None
    controller = str(raw_effect.get("controller") or getattr(item, "controller", "") or "")
    if not controller:
        raise SemanticNodeError(f"Missing controller for {op}")
    source_ref = str(raw_effect.get("source_ref") or getattr(item, "ref", "") or "")
    bound = dict(raw_effect)
    bound["controller"] = controller
    bound["source_ref"] = source_ref
    return bound
