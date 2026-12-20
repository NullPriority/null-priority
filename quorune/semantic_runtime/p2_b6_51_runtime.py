"""Stage B runtime handlers, intents, and stack binders for P2 Batch 6
``p2-sb-291`` (``p2-b6-51``).

Cards covered:
1. Engulfing Slagwurm (``0340cfcb-fc96-40d2-8175-31a0093615bb``)
   - ``Whenever this creature blocks or becomes blocked by a creature, destroy
     that creature. You gain life equal to that creature's toughness.``

2. Frontier Mastodon (``ae81040b-572d-4906-bacc-e7bae16e1130``)
   - ``Ferocious — This creature enters with a +1/+1 counter on it if you
     control a creature with power 4 or greater.``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

SLAGWURM_ORACLE_ID = "0340cfcb-fc96-40d2-8175-31a0093615bb"
SLAGWURM_NAME = "Engulfing Slagwurm"
SLAGWURM_TEMPLATE_ID = "p2-b6-51-engulfing-slagwurm-v1"
SLAGWURM_OP = "p2_b6_51_engulfing_slagwurm"
SLAGWURM_HANDLER_ID = "choice.p2_b6_51.engulfing_slagwurm.v1"
SLAGWURM_CAPABILITY = (
    "trigger.engulfing_slagwurm.destroy_combat_creature_gain_toughness_life"
)
SLAGWURM_EVENT = "p2.b6_51.engulfing_slagwurm.resolved"

MASTODON_ORACLE_ID = "ae81040b-572d-4906-bacc-e7bae16e1130"
MASTODON_NAME = "Frontier Mastodon"
MASTODON_TEMPLATE_ID = "p2-b6-51-frontier-mastodon-v1"
MASTODON_OP = "p2_b6_51_frontier_mastodon"
MASTODON_HANDLER_ID = "choice.p2_b6_51.frontier_mastodon.v1"
MASTODON_CAPABILITY = (
    "replacement.frontier_mastodon.ferocious_enter_plus_one_counter"
)
MASTODON_EVENT = "p2.b6_51.frontier_mastodon.resolved"

MASTODON_ENTER_WITH_COUNTER = "enter_with_counter"
MASTODON_ENTER_WITHOUT_COUNTER = "enter_without_counter"

P2_B6_51_ORACLE_IDS: dict[str, str] = {
    SLAGWURM_NAME: SLAGWURM_ORACLE_ID,
    MASTODON_NAME: MASTODON_ORACLE_ID,
}

P2_B6_51_OPS: frozenset[str] = frozenset(
    {
        SLAGWURM_OP,
        MASTODON_OP,
    }
)


# ---------------------------------------------------------------------------
# Helpers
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
    oid = getattr(card, "oracle_id", None)
    if isinstance(oid, str) and oid and callable(getattr(card_db, "by_oracle_id", None)):
        try:
            rec = card_db.by_oracle_id(oid)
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
    tl = getattr(card, "type_line", None)
    if isinstance(tl, str) and tl:
        return tl
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        ann_tl = ann.get("type_line")
        if isinstance(ann_tl, str) and ann_tl:
            return ann_tl
    rec = _card_record_for(host_or_query, card)
    if rec is not None:
        rec_tl = getattr(rec, "type_line", None)
        if isinstance(rec_tl, str) and rec_tl:
            return rec_tl
    return ""


def _card_types(host_or_query: Any, card: Any) -> frozenset[str]:
    tl = _card_type_line(host_or_query, card)
    if not tl:
        return frozenset()
    types, _, _ = type_parts(tl)
    return frozenset(t.lower() for t in types)


def _is_battlefield_creature(host_or_query: Any, card: Any) -> bool:
    if card is None or getattr(card, "zone", None) != "battlefield":
        return False
    return "creature" in _card_types(host_or_query, card)


def _card_keywords_lower(host_or_query: Any, card: Any) -> set[str]:
    keywords: set[str] = set()
    raw = getattr(card, "keywords", None)
    if isinstance(raw, (list, tuple, set, frozenset)):
        keywords.update(str(k).lower() for k in raw)
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        ann_kw = ann.get("keywords")
        if isinstance(ann_kw, (list, tuple, set, frozenset)):
            keywords.update(str(k).lower() for k in ann_kw)
        if ann.get("indestructible"):
            keywords.add("indestructible")
    rec = _card_record_for(host_or_query, card)
    if rec is not None:
        rec_kw = getattr(rec, "keywords", None)
        if isinstance(rec_kw, (list, tuple, set, frozenset)):
            keywords.update(str(k).lower() for k in rec_kw)
        ot = str(getattr(rec, "oracle_text", None) or "").lower()
        if "indestructible" in ot:
            keywords.add("indestructible")
    state = _resolve_state(host_or_query)
    state_ann = getattr(state, "annotations", None)
    if isinstance(state_ann, list):
        cur_turn = _current_turn_sequence(host_or_query)
        target_ref = str(getattr(card, "ref", "") or "")
        for entry in state_ann:
            if not isinstance(entry, Mapping):
                continue
            if entry.get("target_ref") != target_ref:
                continue
            if entry.get("expires") == "end_of_turn" and entry.get("turn_sequence") != cur_turn:
                continue
            granted = entry.get("granted_keywords")
            if isinstance(granted, (list, tuple, set, frozenset)):
                keywords.update(str(k).lower() for k in granted)
    return keywords


def _effective_int_stat(host_or_query: Any, card: Any, stat: str) -> int:
    """Compute effective power/toughness including counters and Layer 7c deltas."""
    base: int | None = None
    eff_fn = getattr(host_or_query, f"effective_{stat}", None)
    oid = str(getattr(card, "object_id", "") or "")
    if callable(eff_fn) and oid:
        try:
            val = eff_fn(oid)
            if isinstance(val, int) and not isinstance(val, bool):
                return val
        except Exception:
            base = None
    if base is None:
        raw = getattr(card, stat, None)
        if isinstance(raw, int) and not isinstance(raw, bool):
            base = raw
        elif isinstance(raw, str) and raw.lstrip("-").isdigit():
            base = int(raw)
    if base is None:
        ann = getattr(card, "annotations", None)
        if isinstance(ann, Mapping):
            raw = ann.get(stat)
            if isinstance(raw, int) and not isinstance(raw, bool):
                base = raw
            elif isinstance(raw, str) and raw.lstrip("-").isdigit():
                base = int(raw)
    if base is None:
        rec = _card_record_for(host_or_query, card)
        if rec is not None:
            raw = getattr(rec, stat, None)
            if isinstance(raw, int) and not isinstance(raw, bool):
                base = raw
            elif isinstance(raw, str) and raw.lstrip("-").isdigit():
                base = int(raw)
    if base is None:
        base = 0
    counters = getattr(card, "counters", None) or {}
    plus = int(counters.get("+1/+1", 0) or 0)
    minus = int(counters.get("-1/-1", 0) or 0)
    delta = plus - minus
    state = _resolve_state(host_or_query)
    state_ann = getattr(state, "annotations", None)
    if isinstance(state_ann, list):
        cur_turn = _current_turn_sequence(host_or_query)
        target_ref = str(getattr(card, "ref", "") or "")
        delta_key = f"{stat}_delta"
        for entry in state_ann:
            if not isinstance(entry, Mapping):
                continue
            if entry.get("target_ref") != target_ref:
                continue
            if entry.get("expires") == "end_of_turn" and entry.get("turn_sequence") != cur_turn:
                continue
            d = entry.get(delta_key)
            if isinstance(d, int) and not isinstance(d, bool):
                delta += d
    return base + delta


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


def _move_card_to_graveyard(sink: Any, card: Any, actor: str) -> None:
    """Move ``card`` to its owner's graveyard using ZoneTransitionOwner when available."""
    state = _resolve_state(sink)
    oid = str(getattr(card, "object_id", ""))
    owner = str(getattr(card, "owner", None) or actor)
    old_zone = str(getattr(card, "zone", "") or "")
    old_controller = str(getattr(card, "controller", None) or owner)

    if callable(getattr(sink, "move_card", None)) and callable(
        getattr(sink, "active_seats", None)
    ):
        from ..zone_transitions import ZoneTransitionOwner

        ZoneTransitionOwner(sink).move_card(oid, "graveyard", controller=owner)
        return

    players = getattr(state, "players", {}) or {}
    if old_zone and old_controller in players:
        src_zone = players[old_controller].zones.get(old_zone, [])
        if oid in src_zone:
            src_zone.remove(oid)
    elif old_zone:
        for p in players.values():
            src_zone = p.zones.get(old_zone, [])
            if oid in src_zone:
                src_zone.remove(oid)
                break
    dest_player = players.get(owner)
    if dest_player is not None:
        dest_zone = dest_player.zones.setdefault("graveyard", [])
        if oid not in dest_zone:
            dest_zone.append(oid)
    card.zone = "graveyard"
    card.controller = owner
    card.tapped = False


def _gain_life(sink: Any, seat: str, amount: int) -> int:
    if amount <= 0:
        return 0
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    pstate = players.get(seat)
    if pstate is None or not bool(getattr(pstate, "in_game", True)):
        return 0
    current = int(getattr(pstate, "life", 0) or 0)
    pstate.life = current + amount
    return amount


# ---------------------------------------------------------------------------
# Public legality & query helpers
# ---------------------------------------------------------------------------

def legal_slagwurm_combat_creatures(
    host_or_query: Any,
    source_ref: str = "",
) -> tuple[str, ...]:
    """Return sorted refs of battlefield creatures (excluding ``source_ref``)."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs = [
        str(card.ref)
        for card in cards.values()
        if getattr(card, "ref", None)
        and str(card.ref) != source_ref
        and str(getattr(card, "object_id", "")) != source_ref
        and _is_battlefield_creature(host_or_query, card)
    ]
    return tuple(sorted(set(refs)))


def qualifying_ferocious_creatures(
    host_or_query: Any,
    controller: str,
    exclude_ref: str = "",
) -> tuple[str, ...]:
    """Return sorted refs of battlefield creatures ``controller`` controls with
    effective power 4 or greater (excluding ``exclude_ref`` per CR 614.12).
    """
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if getattr(card, "controller", None) != controller:
            continue
        ref = str(getattr(card, "ref", "") or "")
        oid = str(getattr(card, "object_id", "") or "")
        if not ref:
            continue
        if exclude_ref and (ref == exclude_ref or oid == exclude_ref):
            continue
        if not _is_battlefield_creature(host_or_query, card):
            continue
        if _effective_int_stat(host_or_query, card, "power") >= 4:
            refs.append(ref)
    return tuple(sorted(set(refs)))


def controller_has_ferocious(
    host_or_query: Any,
    controller: str,
    exclude_ref: str = "",
) -> bool:
    """Return True if ``controller`` controls a creature with power 4 or greater."""
    return bool(qualifying_ferocious_creatures(host_or_query, controller, exclude_ref))


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class EngulfingSlagwurmIntent:
    controller: str
    source_ref: str
    combat_creature_ref: str
    lki_toughness: int | None = None
    capability: str = SLAGWURM_CAPABILITY


@dataclass(frozen=True)
class FrontierMastodonIntent:
    controller: str
    source_ref: str
    ferocious_met: bool
    capability: str = MASTODON_CAPABILITY


P2_B6_51_INTENT_TYPES = (
    EngulfingSlagwurmIntent,
    FrontierMastodonIntent,
)


# ---------------------------------------------------------------------------
# Intent execution
# ---------------------------------------------------------------------------

def _execute_engulfing_slagwurm(
    sink: Any,
    intent: EngulfingSlagwurmIntent,
) -> tuple[str, dict[str, Any]]:
    actor = intent.controller
    target = _card_by_object_id_or_ref(sink, intent.combat_creature_ref)

    destroyed = False
    indestructible = False
    left_battlefield = False
    toughness = 0

    if _is_battlefield_creature(sink, target):
        toughness = _effective_int_stat(sink, target, "toughness")
        if "indestructible" in _card_keywords_lower(sink, target):
            indestructible = True
        else:
            _move_card_to_graveyard(sink, target, actor)
            destroyed = True
    else:
        left_battlefield = True
        if isinstance(intent.lki_toughness, int) and not isinstance(
            intent.lki_toughness, bool
        ):
            toughness = intent.lki_toughness
        elif target is not None:
            toughness = _effective_int_stat(sink, target, "toughness")

    life_gain = _gain_life(sink, actor, max(0, toughness))
    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "combat_creature_ref": intent.combat_creature_ref,
        "destroyed": destroyed,
        "indestructible": indestructible,
        "left_battlefield": left_battlefield,
        "toughness": toughness,
        "life_gained": life_gain,
    }
    _log_event(
        sink,
        actor,
        SLAGWURM_EVENT,
        f"{SLAGWURM_NAME}: destroyed={destroyed}, indestructible={indestructible}, life_gained={life_gain}",
        details,
    )
    return actor, details


def _execute_frontier_mastodon(
    sink: Any,
    intent: FrontierMastodonIntent,
) -> tuple[str, dict[str, Any]]:
    actor = intent.controller
    card = _card_by_object_id_or_ref(sink, intent.source_ref)
    qualifying = qualifying_ferocious_creatures(
        sink, actor, exclude_ref=intent.source_ref
    )
    ferocious_met = bool(qualifying) if card is not None else bool(intent.ferocious_met)
    counters_added = 0

    if card is not None and ferocious_met:
        counters = getattr(card, "counters", None)
        if counters is None:
            counters = {}
            setattr(card, "counters", counters)
        counters["+1/+1"] = int(counters.get("+1/+1", 0) or 0) + 1
        counters_added = 1

    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "ferocious_met": ferocious_met,
        "counters_added": counters_added,
        "qualifying_creatures": list(qualifying),
    }
    _log_event(
        sink,
        actor,
        MASTODON_EVENT,
        f"{MASTODON_NAME}: ferocious={ferocious_met}, counters_added={counters_added}",
        details,
    )
    return actor, details


def execute_p2_b6_51_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, EngulfingSlagwurmIntent):
        return _execute_engulfing_slagwurm(sink, intent)
    if isinstance(intent, FrontierMastodonIntent):
        return _execute_frontier_mastodon(sink, intent)
    raise SemanticNodeError(f"Unsupported p2-b6-51 intent: {intent!r}")


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b6_51_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B6_51_OPS:
        return None
    controller = str(getattr(item, "controller", "") or "")
    if not controller:
        raw_player = raw_effect.get("player")
        if isinstance(raw_player, str) and not raw_player.startswith("$"):
            controller = raw_player
    source_ref = str(
        getattr(item, "source_object_id", None)
        or getattr(item, "ref", "")
        or ""
    )
    bound: dict[str, Any] = {
        "op": op,
        "p2_b6_51_version": 1,
        "controller": controller,
        "source_ref": source_ref,
    }
    context = getattr(item, "context", None)
    if op == SLAGWURM_OP:
        for key in ("combat_creature_ref", "that_creature_ref", "blocked_creature_ref", "blocking_creature_ref"):
            val = raw_effect.get(key)
            if isinstance(val, str) and val:
                bound["combat_creature_ref"] = val
                break
            if isinstance(context, Mapping):
                cval = context.get(key)
                if isinstance(cval, str) and cval:
                    bound["combat_creature_ref"] = cval
                    break
        lki = raw_effect.get("lki_toughness")
        if not isinstance(lki, int) and isinstance(context, Mapping):
            lki = context.get("lki_toughness")
        if isinstance(lki, int) and not isinstance(lki, bool):
            bound["lki_toughness"] = lki
    return bound
