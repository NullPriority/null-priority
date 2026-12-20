"""Stage B runtime handlers, intents, and stack binders for P2 Batch 4
``p2-sb-150`` (``p2-b4-30``).

Cards covered:
1. Tayam, Luminous Enigma (``84be8354-0bfa-4df1-868a-13197bd49191``, C20)
   - ``Each other creature you control enters with an additional vigilance
     counter on it.``
   - ``{3}, Remove three counters from among creatures you control: Mill three
     cards, then return a permanent card with mana value 3 or less from your
     graveyard to the battlefield.``

2. Zenith Flare (``ae005f00-3817-40ca-b8be-069a4085cfee``, IKO)
   - ``Zenith Flare deals X damage to any target and you gain X life, where X
     is the number of cards with a cycling ability in your graveyard.``
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Mapping, Sequence

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

TAYAM_ORACLE_ID = "84be8354-0bfa-4df1-868a-13197bd49191"
TAYAM_NAME = "Tayam, Luminous Enigma"

TAYAM_ETB_CAPABILITY = "replacement.etb.tayam_other_creature_vigilance_counter"
TAYAM_ETB_TEMPLATE_ID = "p2-b4-30-tayam-etb-vigilance-counter-v1"
TAYAM_ETB_OP = "p2_b4_30_tayam_etb_vigilance_counter"
TAYAM_ETB_HANDLER_ID = "choice.p2_b4_30.tayam_etb_vigilance_counter.v1"
TAYAM_ETB_EVENT = "p2.b4_30.tayam.etb_vigilance_counter"

TAYAM_ACTIVATE_CAPABILITY = "activated.tayam.remove_three_counters_mill_return_mv3"
TAYAM_ACTIVATE_TEMPLATE_ID = "p2-b4-30-tayam-mill-return-v1"
TAYAM_ACTIVATE_OP = "p2_b4_30_tayam_mill_return"
TAYAM_ACTIVATE_HANDLER_ID = "choice.p2_b4_30.tayam_mill_return.v1"
TAYAM_ACTIVATE_EVENT = "p2.b4_30.tayam.mill_return"
TAYAM_MILL_EVENT = "p2.b4_30.tayam.mill_three"
TAYAM_STATS_KEY = "p2_b4_30_tayam_events"

ZENITH_FLARE_ORACLE_ID = "ae005f00-3817-40ca-b8be-069a4085cfee"
ZENITH_FLARE_NAME = "Zenith Flare"
ZENITH_FLARE_CAPABILITY = "spell.zenith_flare.cycling_count_damage_and_lifegain"
ZENITH_FLARE_TEMPLATE_ID = "p2-b4-30-zenith-flare-v1"
ZENITH_FLARE_OP = "p2_b4_30_zenith_flare"
ZENITH_FLARE_HANDLER_ID = "choice.p2_b4_30.zenith_flare.v1"
ZENITH_FLARE_EVENT = "p2.b4_30.zenith_flare.resolved"
ZENITH_FLARE_FIZZLE_EVENT = "p2.b4_30.zenith_flare.fizzled"
ZENITH_FLARE_STATS_KEY = "p2_b4_30_zenith_flare_events"

P2_B4_30_ORACLE_IDS: dict[str, str] = {
    TAYAM_NAME: TAYAM_ORACLE_ID,
    ZENITH_FLARE_NAME: ZENITH_FLARE_ORACLE_ID,
}

P2_B4_30_OPS: frozenset[str] = frozenset(
    {
        TAYAM_ETB_OP,
        TAYAM_ACTIVATE_OP,
        ZENITH_FLARE_OP,
    }
)

PERMANENT_TYPES: frozenset[str] = frozenset(
    {
        "artifact",
        "battle",
        "creature",
        "enchantment",
        "land",
        "planeswalker",
    }
)

_REMINDER_TEXT_RE = re.compile(r"\([^)]*\)")
_CYCLING_WORD_RE = re.compile(r"\b(?:[a-z]+(?:land)?|basic\s+land)?cycling\b", re.IGNORECASE)
_MANA_TOKEN_RE = re.compile(r"\{([^}]+)\}")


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


def _effective_data(host_or_query: Any, card: Any) -> Mapping[str, Any]:
    eff = getattr(host_or_query, "_effective_card_data", None)
    if callable(eff):
        data = eff(card)
        if isinstance(data, Mapping):
            return data
    db = getattr(host_or_query, "db", None)
    if db is not None:
        oid = getattr(card, "oracle_id", None)
        if oid:
            getter = getattr(db, "by_oracle_id", None) or getattr(db, "get_by_oracle_id", None)
            if callable(getter):
                rec = getter(oid)
                if rec is not None:
                    return {
                        "type_line": getattr(rec, "type_line", "") or "",
                        "mana_cost": getattr(rec, "mana_cost", "") or "",
                        "mana_value": getattr(rec, "mana_value", None),
                        "oracle_text": getattr(rec, "oracle_text", "") or "",
                        "keywords": getattr(rec, "keywords", ()) or (),
                    }
    return {}


def _card_type_line(host_or_query: Any, card: Any) -> str:
    data = _effective_data(host_or_query, card)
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


def _card_oracle_text(host_or_query: Any, card: Any) -> str:
    data = _effective_data(host_or_query, card)
    ot = data.get("oracle_text")
    if isinstance(ot, str) and ot.strip():
        return ot
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        ot = ann.get("oracle_text")
        if isinstance(ot, str) and ot.strip():
            return ot
    ot = getattr(card, "oracle_text", None)
    if isinstance(ot, str) and ot.strip():
        return ot
    return ""


def _card_keywords(host_or_query: Any, card: Any) -> tuple[str, ...]:
    out: list[str] = []
    data = _effective_data(host_or_query, card)
    kws = data.get("keywords")
    if isinstance(kws, (list, tuple, set, frozenset)):
        out.extend(str(k) for k in kws if k)
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        ann_kws = ann.get("keywords")
        if isinstance(ann_kws, (list, tuple, set, frozenset)):
            out.extend(str(k) for k in ann_kws if k)
    return tuple(out)


def _card_mana_value(host_or_query: Any, card: Any) -> int:
    """Compute mana value of a card in the graveyard.

    CR 202.3e / Tayam ruling 41807: X in a mana cost is 0 everywhere except
    on the stack.
    """
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        if "mana_value" in ann and ann["mana_value"] is not None:
            try:
                return max(0, int(ann["mana_value"]))
            except (TypeError, ValueError):
                pass
        mc = ann.get("mana_cost")
        if isinstance(mc, str) and mc.strip():
            return _mana_value_from_cost(mc)

    data = _effective_data(host_or_query, card)
    mc = data.get("mana_cost")
    if isinstance(mc, str) and mc.strip():
        return _mana_value_from_cost(mc)
    mv = data.get("mana_value")
    if mv is not None:
        try:
            return max(0, int(mv))
        except (TypeError, ValueError):
            pass

    card_mc = getattr(card, "mana_cost", None)
    if isinstance(card_mc, str) and card_mc.strip():
        return _mana_value_from_cost(card_mc)
    return 0


def _mana_value_from_cost(mana_cost: str) -> int:
    total = 0
    for token in _MANA_TOKEN_RE.findall(mana_cost):
        t = token.strip().upper()
        if not t or t in ("X", "Y", "Z"):
            continue
        if t.isdigit():
            total += int(t)
        elif "/" in t:
            parts = [p.strip() for p in t.split("/")]
            numeric = [int(p) for p in parts if p.isdigit()]
            if numeric:
                total += max(numeric)
            else:
                total += 1
        else:
            total += 1
    return total


def _is_creature(host_or_query: Any, card: Any) -> bool:
    tl = _card_type_line(host_or_query, card)
    if not tl:
        return False
    types, _subtypes, _supertypes = type_parts(tl)
    return "creature" in types


def _is_permanent_card(host_or_query: Any, card: Any) -> bool:
    tl = _card_type_line(host_or_query, card)
    if not tl:
        return False
    types, _subtypes, _supertypes = type_parts(tl)
    return bool(PERMANENT_TYPES.intersection(types))


def _is_planeswalker(host_or_query: Any, card: Any) -> bool:
    tl = _card_type_line(host_or_query, card)
    if not tl:
        return False
    types, _subtypes, _supertypes = type_parts(tl)
    return "planeswalker" in types


def _is_battle(host_or_query: Any, card: Any) -> bool:
    tl = _card_type_line(host_or_query, card)
    if not tl:
        return False
    types, _subtypes, _supertypes = type_parts(tl)
    return "battle" in types


def _on_battlefield(card: Any) -> bool:
    return getattr(card, "zone", None) == "battlefield"


def _card_controller(card: Any) -> str:
    return str(getattr(card, "controller", None) or getattr(card, "owner", None) or "")


def _strip_reminder_text(text: str) -> str:
    return _REMINDER_TEXT_RE.sub(" ", text)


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


def _ensure_counters_dict(card: Any) -> dict[str, int]:
    counters = getattr(card, "counters", None)
    if not isinstance(counters, dict):
        counters = dict(counters or {})
        card.counters = counters
    return counters


def _move_card_to_zone(
    sink: Any,
    card: Any,
    destination: str,
    *,
    controller: str | None = None,
) -> None:
    move_fn = getattr(sink, "move_card", None)
    if callable(move_fn):
        if controller is not None:
            move_fn(card.object_id, destination, controller=controller)
        else:
            move_fn(card.object_id, destination)
        return
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    old_zone = getattr(card, "zone", None)
    old_ctrl = _card_controller(card)
    if old_zone and old_ctrl in players:
        src_list = (getattr(players[old_ctrl], "zones", None) or {}).get(old_zone)
        if isinstance(src_list, list) and card.object_id in src_list:
            src_list.remove(card.object_id)
    target_ctrl = controller if controller is not None else str(getattr(card, "owner", None) or old_ctrl)
    if target_ctrl in players:
        dst_zones = getattr(players[target_ctrl], "zones", None)
        if isinstance(dst_zones, dict):
            dst_list = dst_zones.setdefault(destination, [])
            if card.object_id not in dst_list:
                dst_list.append(card.object_id)
    card.zone = destination
    if destination == "battlefield" and controller is not None:
        card.controller = controller
    else:
        card.controller = getattr(card, "owner", target_ctrl)


# ---------------------------------------------------------------------------
# Tayam, Luminous Enigma — queries & helpers
# ---------------------------------------------------------------------------

def tayam_should_add_vigilance_counter(
    host_or_query: Any,
    source_ref: str,
    entering_ref: str,
) -> bool:
    """Return True if Tayam's static replacement applies to ``entering_ref``."""
    if not source_ref or not entering_ref or source_ref == entering_ref:
        return False
    source = _card_by_ref(host_or_query, source_ref)
    if source is None or not _on_battlefield(source):
        return False
    entering = _card_by_ref(host_or_query, entering_ref)
    if entering is None:
        return False
    if not _is_creature(host_or_query, entering):
        return False
    return _card_controller(source) == _card_controller(entering)


def total_counters_on_controlled_creatures(
    host_or_query: Any,
    controller: str,
) -> int:
    state = _resolve_state(host_or_query)
    total = 0
    for card in state.cards.values():
        if not _on_battlefield(card):
            continue
        if _card_controller(card) != controller:
            continue
        if not _is_creature(host_or_query, card):
            continue
        counters = getattr(card, "counters", None)
        if isinstance(counters, Mapping):
            total += sum(max(0, int(v)) for v in counters.values() if isinstance(v, (int, float)) and not isinstance(v, bool))
    return total


def normalize_counter_removals(
    raw: Any,
) -> tuple[tuple[str, str, int], ...]:
    """Normalize counter removal specifications to ``((card_ref, counter_type, count), ...)``."""
    out: list[tuple[str, str, int]] = []
    if raw is None:
        return ()
    if isinstance(raw, Mapping):
        for ref, cmap in raw.items():
            if isinstance(cmap, Mapping):
                for ctype, cnt in cmap.items():
                    n = int(cnt)
                    if n > 0:
                        out.append((str(ref), str(ctype), n))
    elif isinstance(raw, Sequence) and not isinstance(raw, (str, bytes)):
        for entry in raw:
            if isinstance(entry, Mapping):
                ref = str(entry.get("card_ref") or entry.get("ref") or "")
                ctype = str(entry.get("counter_type") or entry.get("type") or "")
                cnt = int(entry.get("count", 1))
                if ref and ctype and cnt > 0:
                    out.append((ref, ctype, cnt))
            elif isinstance(entry, (tuple, list)) and len(entry) == 3:
                ref, ctype, cnt = entry
                n = int(cnt)
                if ref and ctype and n > 0:
                    out.append((str(ref), str(ctype), n))
    return tuple(out)


def _auto_select_three_counters(
    host_or_query: Any,
    controller: str,
) -> tuple[tuple[str, str, int], ...]:
    """Deterministically pick 3 counters from among creatures ``controller`` controls."""
    state = _resolve_state(host_or_query)
    creatures = sorted(
        (
            c
            for c in state.cards.values()
            if _on_battlefield(c)
            and _card_controller(c) == controller
            and _is_creature(host_or_query, c)
        ),
        key=lambda c: str(getattr(c, "ref", "")),
    )
    remaining = 3
    picked: list[tuple[str, str, int]] = []
    for card in creatures:
        counters = getattr(card, "counters", None)
        if not isinstance(counters, Mapping):
            continue
        for ctype in sorted(counters.keys()):
            avail = max(0, int(counters.get(ctype, 0) or 0))
            if avail <= 0:
                continue
            take = min(avail, remaining)
            picked.append((str(card.ref), str(ctype), take))
            remaining -= take
            if remaining == 0:
                return tuple(picked)
    return tuple(picked)


def eligible_tayam_graveyard_cards(
    host_or_query: Any,
    controller: str,
) -> tuple[Any, ...]:
    """Return permanent cards with mana value <= 3 in ``controller``'s graveyard."""
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    pstate = players.get(controller)
    gy_ids: list[str] = []
    if pstate is not None:
        zones = getattr(pstate, "zones", None) or {}
        gy_list = zones.get("graveyard")
        if isinstance(gy_list, (list, tuple)):
            gy_ids = [str(cid) for cid in gy_list]

    eligible: list[Any] = []
    seen: set[str] = set()
    if gy_ids:
        for cid in gy_ids:
            card = _card_by_object_id_or_ref(host_or_query, cid)
            if card is None or card.ref in seen:
                continue
            if getattr(card, "zone", None) != "graveyard":
                continue
            if _is_permanent_card(host_or_query, card) and _card_mana_value(host_or_query, card) <= 3:
                seen.add(card.ref)
                eligible.append(card)
    else:
        for card in state.cards.values():
            if getattr(card, "zone", None) != "graveyard":
                continue
            if str(getattr(card, "owner", None) or _card_controller(card)) != controller:
                continue
            if _is_permanent_card(host_or_query, card) and _card_mana_value(host_or_query, card) <= 3:
                eligible.append(card)
    eligible.sort(key=lambda c: str(getattr(c, "ref", "")))
    return tuple(eligible)


def _mill_cards(sink: Any, controller: str, count: int) -> tuple[str, ...]:
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    pstate = players.get(controller)
    if pstate is None or count <= 0:
        return ()
    zones = getattr(pstate, "zones", None) or {}
    library = zones.get("library")
    if not isinstance(library, list) or not library:
        return ()
    milled_refs: list[str] = []
    for _ in range(min(count, len(library))):
        cid = library[0]
        card = _card_by_object_id_or_ref(sink, str(cid))
        if card is None:
            library.pop(0)
            continue
        _move_card_to_zone(sink, card, "graveyard", controller=controller)
        milled_refs.append(str(card.ref))
    return tuple(milled_refs)


# ---------------------------------------------------------------------------
# Zenith Flare — queries & helpers
# ---------------------------------------------------------------------------

def card_has_cycling(host_or_query: Any, card: Any) -> bool:
    """Return True if ``card`` has a cycling ability (CR 702.29, incl. typecycling)."""
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping) and ann.get("has_cycling") is True:
        return True
    for kw in _card_keywords(host_or_query, card):
        if kw.strip().lower().endswith("cycling"):
            return True
    ot = _strip_reminder_text(_card_oracle_text(host_or_query, card))
    if ot and _CYCLING_WORD_RE.search(ot):
        return True
    return False


def count_cycling_cards_in_graveyard(
    host_or_query: Any,
    controller: str,
) -> int:
    """Count cards with a cycling ability in ``controller``'s graveyard."""
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    pstate = players.get(controller)
    count = 0
    if pstate is not None:
        gy = (getattr(pstate, "zones", None) or {}).get("graveyard")
        if isinstance(gy, (list, tuple)):
            seen: set[str] = set()
            for cid in gy:
                card = _card_by_object_id_or_ref(host_or_query, str(cid))
                if card is None or card.ref in seen:
                    continue
                seen.add(card.ref)
                if getattr(card, "zone", None) == "graveyard" and card_has_cycling(host_or_query, card):
                    count += 1
            return count
    for card in state.cards.values():
        if getattr(card, "zone", None) != "graveyard":
            continue
        if str(getattr(card, "owner", None) or _card_controller(card)) != controller:
            continue
        if card_has_cycling(host_or_query, card):
            count += 1
    return count


def legal_zenith_flare_targets(host_or_query: Any) -> tuple[str, ...]:
    """Return legal targets for Zenith Flare ('any target': player in game,
    creature, planeswalker, or battle on the battlefield).
    """
    state = _resolve_state(host_or_query)
    targets: list[str] = []
    players = getattr(state, "players", None) or {}
    for seat in sorted(players.keys()):
        pstate = players[seat]
        if getattr(pstate, "in_game", True):
            targets.append(str(seat))
    card_refs: list[str] = []
    for card in state.cards.values():
        if not _on_battlefield(card):
            continue
        if (
            _is_creature(host_or_query, card)
            or _is_planeswalker(host_or_query, card)
            or _is_battle(host_or_query, card)
        ):
            card_refs.append(str(card.ref))
    card_refs.sort()
    targets.extend(card_refs)
    return tuple(targets)


def _is_legal_zenith_flare_target(host_or_query: Any, target_ref: str) -> bool:
    if not target_ref:
        return False
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    if target_ref in players:
        return bool(getattr(players[target_ref], "in_game", True))
    card = _card_by_ref(host_or_query, target_ref)
    if card is None or not _on_battlefield(card):
        return False
    return (
        _is_creature(host_or_query, card)
        or _is_planeswalker(host_or_query, card)
        or _is_battle(host_or_query, card)
    )


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class TayamEtbVigilanceCounterIntent:
    actor: str
    source_ref: str
    entering_ref: str


@dataclass(frozen=True, slots=True)
class TayamPayAndMillIntent:
    actor: str
    source_ref: str
    counter_removals: tuple[tuple[str, str, int], ...] = ()


@dataclass(frozen=True, slots=True)
class TayamReturnPermanentIntent:
    actor: str
    source_ref: str
    return_ref: str = ""


@dataclass(frozen=True, slots=True)
class TayamMillReturnIntent:
    actor: str
    source_ref: str
    counter_removals: tuple[tuple[str, str, int], ...] = ()
    return_ref: str = ""


@dataclass(frozen=True, slots=True)
class ZenithFlareIntent:
    actor: str
    source_ref: str
    target_ref: str


P2_B4_30_INTENT_TYPES: tuple[type, ...] = (
    TayamEtbVigilanceCounterIntent,
    TayamPayAndMillIntent,
    TayamReturnPermanentIntent,
    TayamMillReturnIntent,
    ZenithFlareIntent,
)


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b4_30_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B4_30_OPS:
        return None
    if raw_effect.get("p2_b4_30_version") != 1:
        raise SemanticNodeError(f"Unsupported p2_b4_30_version for {op}")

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

    if op == TAYAM_ETB_OP:
        if "entering_ref" not in bound and "entering_ref" in ctx:
            bound["entering_ref"] = str(ctx["entering_ref"])
    elif op == TAYAM_ACTIVATE_OP:
        if "counter_removals" not in bound and "counter_removals" in ctx:
            bound["counter_removals"] = ctx["counter_removals"]
        if "return_ref" not in bound and "return_ref" in ctx:
            bound["return_ref"] = str(ctx["return_ref"])
        if "phase" not in bound and "phase" in ctx:
            bound["phase"] = str(ctx["phase"])
    elif op == ZENITH_FLARE_OP:
        if "target_ref" not in bound and "target_ref" in ctx:
            bound["target_ref"] = str(ctx["target_ref"])
    return bound


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def _apply_counter_removals(
    sink: Any,
    controller: str,
    requested: tuple[tuple[str, str, int], ...],
) -> tuple[bool, list[dict[str, Any]], str]:
    removals = requested if requested else _auto_select_three_counters(sink, controller)
    total = sum(cnt for _ref, _ctype, cnt in removals)
    if total != 3:
        return False, [], f"must remove exactly 3 counters (got {total})"

    resolved_cards: list[tuple[Any, str, int]] = []
    pending_usage: dict[tuple[str, str], int] = {}
    for ref, ctype, cnt in removals:
        card = _card_by_ref(sink, ref)
        if card is None or not _on_battlefield(card):
            return False, [], f"card {ref} is not on the battlefield"
        if _card_controller(card) != controller:
            return False, [], f"card {ref} is not controlled by {controller}"
        if not _is_creature(sink, card):
            return False, [], f"card {ref} is not a creature"
        counters = getattr(card, "counters", None) or {}
        avail = max(0, int(counters.get(ctype, 0) or 0))
        key = (card.ref, ctype)
        used = pending_usage.get(key, 0) + cnt
        if used > avail:
            return False, [], f"insufficient {ctype} counters on {ref} (have {avail}, need {used})"
        pending_usage[key] = used
        resolved_cards.append((card, ctype, cnt))

    applied: list[dict[str, Any]] = []
    for card, ctype, cnt in resolved_cards:
        counters = _ensure_counters_dict(card)
        new_val = max(0, int(counters.get(ctype, 0) or 0) - cnt)
        if new_val == 0:
            counters.pop(ctype, None)
        else:
            counters[ctype] = new_val
        applied.append({"card_ref": str(card.ref), "counter_type": ctype, "removed": cnt})
    return True, applied, ""


def _execute_tayam_etb_vigilance(
    sink: Any,
    intent: TayamEtbVigilanceCounterIntent,
) -> tuple[str, dict[str, Any]]:
    applies = tayam_should_add_vigilance_counter(sink, intent.source_ref, intent.entering_ref)
    added = False
    new_count = 0
    if applies:
        entering = _card_by_ref(sink, intent.entering_ref)
        if entering is not None:
            counters = _ensure_counters_dict(entering)
            new_count = int(counters.get("vigilance", 0) or 0) + 1
            counters["vigilance"] = new_count
            added = True

    details = {
        "source_ref": intent.source_ref,
        "entering_ref": intent.entering_ref,
        "applied": added,
        "vigilance_counters": new_count,
    }
    _log_event(
        sink,
        intent.actor,
        TAYAM_ETB_EVENT,
        f"{TAYAM_NAME}: added vigilance counter to {intent.entering_ref}" if added else f"{TAYAM_NAME}: ETB replacement did not apply to {intent.entering_ref}",
        details,
    )
    return intent.actor, details


def _execute_tayam_pay_and_mill(
    sink: Any,
    intent: TayamPayAndMillIntent,
) -> tuple[str, dict[str, Any]]:
    ok, applied, err = _apply_counter_removals(sink, intent.actor, intent.counter_removals)
    if not ok:
        details = {
            "source_ref": intent.source_ref,
            "paid": False,
            "error": err,
            "milled_refs": (),
        }
        _log_event(sink, intent.actor, TAYAM_MILL_EVENT, f"{TAYAM_NAME}: failed to pay cost ({err})", details)
        return intent.actor, details

    milled_refs = _mill_cards(sink, intent.actor, 3)
    details = {
        "source_ref": intent.source_ref,
        "paid": True,
        "counters_removed": tuple(applied),
        "milled_refs": milled_refs,
    }
    _log_event(
        sink,
        intent.actor,
        TAYAM_MILL_EVENT,
        f"{TAYAM_NAME}: removed 3 counters and milled {len(milled_refs)} card(s)",
        details,
    )
    return intent.actor, details


def _execute_tayam_return(
    sink: Any,
    intent: TayamReturnPermanentIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    returned_ref = ""
    if intent.return_ref:
        eligible = {c.ref: c for c in eligible_tayam_graveyard_cards(sink, intent.actor)}
        card = eligible.get(intent.return_ref)
        if card is not None:
            _move_card_to_zone(sink, card, "battlefield", controller=intent.actor)
            returned_ref = str(card.ref)

    player = (getattr(state, "players", None) or {}).get(intent.actor)
    if player is not None:
        _ensure_stats_list(player, TAYAM_STATS_KEY).append(
            {
                "source_ref": intent.source_ref,
                "returned_ref": returned_ref,
                "turn_sequence": _current_turn_sequence(state),
            }
        )

    details = {
        "source_ref": intent.source_ref,
        "returned_ref": returned_ref,
    }
    _log_event(
        sink,
        intent.actor,
        TAYAM_ACTIVATE_EVENT,
        f"{TAYAM_NAME}: returned {returned_ref or 'nothing'} from graveyard to battlefield",
        details,
    )
    return intent.actor, details


def _execute_tayam_mill_return(
    sink: Any,
    intent: TayamMillReturnIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    ok, applied, err = _apply_counter_removals(sink, intent.actor, intent.counter_removals)
    if not ok:
        details = {
            "source_ref": intent.source_ref,
            "paid": False,
            "error": err,
            "milled_refs": (),
            "returned_ref": "",
        }
        _log_event(sink, intent.actor, TAYAM_ACTIVATE_EVENT, f"{TAYAM_NAME}: failed to pay cost ({err})", details)
        return intent.actor, details

    milled_refs = _mill_cards(sink, intent.actor, 3)
    returned_ref = ""
    eligible = {c.ref: c for c in eligible_tayam_graveyard_cards(sink, intent.actor)}
    if intent.return_ref and intent.return_ref in eligible:
        card = eligible[intent.return_ref]
        _move_card_to_zone(sink, card, "battlefield", controller=intent.actor)
        returned_ref = str(card.ref)

    player = (getattr(state, "players", None) or {}).get(intent.actor)
    if player is not None:
        _ensure_stats_list(player, TAYAM_STATS_KEY).append(
            {
                "source_ref": intent.source_ref,
                "counters_removed": applied,
                "milled_refs": list(milled_refs),
                "returned_ref": returned_ref,
                "turn_sequence": _current_turn_sequence(state),
            }
        )

    details = {
        "source_ref": intent.source_ref,
        "paid": True,
        "counters_removed": tuple(applied),
        "milled_refs": milled_refs,
        "returned_ref": returned_ref,
    }
    _log_event(
        sink,
        intent.actor,
        TAYAM_ACTIVATE_EVENT,
        f"{TAYAM_NAME}: milled {len(milled_refs)} card(s), returned {returned_ref or 'nothing'}",
        details,
    )
    return intent.actor, details


def _execute_zenith_flare(
    sink: Any,
    intent: ZenithFlareIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    if not _is_legal_zenith_flare_target(sink, intent.target_ref):
        details = {
            "source_ref": intent.source_ref,
            "target_ref": intent.target_ref,
            "fizzled": True,
            "damage": 0,
            "life_gained": 0,
        }
        _log_event(
            sink,
            intent.actor,
            ZENITH_FLARE_FIZZLE_EVENT,
            f"{ZENITH_FLARE_NAME}: target {intent.target_ref} is illegal; spell fizzled",
            details,
        )
        return intent.actor, details

    x_value = count_cycling_cards_in_graveyard(sink, intent.actor)
    target_kind = "player" if intent.target_ref in players else "permanent"

    if target_kind == "player":
        target_player = players[intent.target_ref]
        target_player.life = int(getattr(target_player, "life", 0)) - x_value
    else:
        card = _card_by_ref(sink, intent.target_ref)
        if card is not None:
            if _is_creature(sink, card):
                card.marked_damage = int(getattr(card, "marked_damage", 0) or 0) + x_value
            elif _is_planeswalker(sink, card):
                counters = _ensure_counters_dict(card)
                counters["loyalty"] = max(0, int(counters.get("loyalty", 0) or 0) - x_value)
            elif _is_battle(sink, card):
                counters = _ensure_counters_dict(card)
                counters["defense"] = max(0, int(counters.get("defense", 0) or 0) - x_value)

    controller_player = players.get(intent.actor)
    if controller_player is not None:
        controller_player.life = int(getattr(controller_player, "life", 0)) + x_value
        _ensure_stats_list(controller_player, ZENITH_FLARE_STATS_KEY).append(
            {
                "source_ref": intent.source_ref,
                "target_ref": intent.target_ref,
                "target_kind": target_kind,
                "x_value": x_value,
                "turn_sequence": _current_turn_sequence(state),
            }
        )

    details = {
        "source_ref": intent.source_ref,
        "target_ref": intent.target_ref,
        "target_kind": target_kind,
        "fizzled": False,
        "damage": x_value,
        "life_gained": x_value,
    }
    _log_event(
        sink,
        intent.actor,
        ZENITH_FLARE_EVENT,
        f"{ZENITH_FLARE_NAME}: dealt {x_value} damage to {intent.target_ref} and gained {x_value} life",
        details,
    )
    return intent.actor, details


def execute_p2_b4_30_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, TayamEtbVigilanceCounterIntent):
        return _execute_tayam_etb_vigilance(sink, intent)
    if isinstance(intent, TayamPayAndMillIntent):
        return _execute_tayam_pay_and_mill(sink, intent)
    if isinstance(intent, TayamReturnPermanentIntent):
        return _execute_tayam_return(sink, intent)
    if isinstance(intent, TayamMillReturnIntent):
        return _execute_tayam_mill_return(sink, intent)
    if isinstance(intent, ZenithFlareIntent):
        return _execute_zenith_flare(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b4_30 intent: {type(intent).__name__}")
