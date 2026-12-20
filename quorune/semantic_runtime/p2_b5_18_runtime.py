"""Stage B runtime handlers, intents, and stack binders for P2 Batch 5
``p2-sb-198`` (``p2-b5-18``).

Cards covered:
1. Unstable Experiment (``5b7bbc76-22cc-482e-8d65-34cff34c93c8``)
   - ``Target player draws a card, then up to one target creature you control
     connives.``
   - Reuses ``quorune.connive`` (``FixedConniveSpec``, ``ConnivingObject``,
     ``connive_effect``, ``CONNIVE_CAPABILITY``).

2. We Say Thee Nay! (``1abe8246-d2f9-407b-8c16-83da0a6b7de3``)
   - ``Teamwork 2``
   - ``Counter target spell unless its controller pays {2}. Counter that spell
     unless its controller pays {4} instead if this spell was cast using
     teamwork.``
   - Reuses ``quorune.rules.casting.additional_tap_costs.TeamworkDeclaration``
     and ``quorune.rules.activation_costs.FixedTapCostCandidate``.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from ..connive import (
    CONNIVE_CAPABILITY,
    ConnivingObject,
    FixedConniveSpec,
    connive_effect,
)
from ..rules.p2_common import apnap_order
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

UNSTABLE_EXPERIMENT_ORACLE_ID = "5b7bbc76-22cc-482e-8d65-34cff34c93c8"
UNSTABLE_EXPERIMENT_NAME = "Unstable Experiment"
UNSTABLE_EXPERIMENT_CAPABILITY = "spell.unstable_experiment.target_draw_optional_connive"
UNSTABLE_EXPERIMENT_TEMPLATE_ID = "p2-b5-18-unstable-experiment-v1"
UNSTABLE_EXPERIMENT_OP = "p2_b5_18_unstable_experiment"
UNSTABLE_EXPERIMENT_HANDLER_ID = "choice.p2_b5_18.unstable_experiment.v1"
UNSTABLE_EXPERIMENT_EVENT = "p2.b5_18.unstable_experiment.resolved"

WE_SAY_THEE_NAY_ORACLE_ID = "1abe8246-d2f9-407b-8c16-83da0a6b7de3"
WE_SAY_THEE_NAY_NAME = "We Say Thee Nay!"
WE_SAY_THEE_NAY_TEAMWORK_CAPABILITY = "cast.teamwork.tap_creatures_total_power_2"
WE_SAY_THEE_NAY_CAPABILITY = "spell.we_say_thee_nay.counter_unless_pay_2_or_4_teamwork"
WE_SAY_THEE_NAY_TEAMWORK_TEMPLATE_ID = "p2-b5-18-we-say-thee-nay-teamwork-v1"
WE_SAY_THEE_NAY_TEMPLATE_ID = "p2-b5-18-we-say-thee-nay-v1"
WE_SAY_THEE_NAY_OP = "p2_b5_18_we_say_thee_nay"
WE_SAY_THEE_NAY_TEAMWORK_OP = "p2_b5_18_we_say_thee_nay_teamwork"
WE_SAY_THEE_NAY_HANDLER_ID = "choice.p2_b5_18.we_say_thee_nay.v1"
WE_SAY_THEE_NAY_TEAMWORK_HANDLER_ID = "choice.p2_b5_18.we_say_thee_nay_teamwork.v1"
WE_SAY_THEE_NAY_TAX_OP = "p2_b5_18_we_say_thee_nay_tax"
WE_SAY_THEE_NAY_TAX_HANDLER_ID = "choice.p2_b5_18.we_say_thee_nay_tax.v1"
WE_SAY_THEE_NAY_EVENT = "p2.b5_18.we_say_thee_nay.resolved"

WE_SAY_THEE_NAY_TEAMWORK_THRESHOLD = 2
WE_SAY_THEE_NAY_BASE_TAX = 2
WE_SAY_THEE_NAY_TEAMWORK_TAX = 4

P2_B5_18_ORACLE_IDS: dict[str, str] = {
    UNSTABLE_EXPERIMENT_NAME: UNSTABLE_EXPERIMENT_ORACLE_ID,
    WE_SAY_THEE_NAY_NAME: WE_SAY_THEE_NAY_ORACLE_ID,
}

P2_B5_18_OPS: frozenset[str] = frozenset(
    {
        UNSTABLE_EXPERIMENT_OP,
        WE_SAY_THEE_NAY_OP,
        WE_SAY_THEE_NAY_TEAMWORK_OP,
        WE_SAY_THEE_NAY_TAX_OP,
    }
)

# Re-export so downstream code/tests can verify shared connive/teamwork reuse.
P2_B5_18_SHARED_CAPABILITIES: tuple[str, ...] = (CONNIVE_CAPABILITY,)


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
    return (
        str(getattr(card, "zone", "") or "").lower() == "battlefield"
        and not bool(getattr(card, "phased_out", False))
    )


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


def _card_type_line(host_or_query: Any, card: Any) -> str:
    tl = getattr(card, "type_line", None)
    if isinstance(tl, str) and tl:
        return tl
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
    rec = _lookup_card_record(host_or_query, card)
    if rec is not None:
        rec_tl = getattr(rec, "type_line", None)
        if isinstance(rec_tl, str) and rec_tl:
            return rec_tl
    return ""


def _is_creature_card(host_or_query: Any, card: Any) -> bool:
    tl = _card_type_line(host_or_query, card)
    if tl and "creature" in type_parts(tl)[0]:
        return True
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping) and annotations.get("is_creature") is True:
        return True
    return False


def _is_land_card(host_or_query: Any, card: Any) -> bool:
    tl = _card_type_line(host_or_query, card)
    if tl and "land" in type_parts(tl)[0]:
        return True
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping) and annotations.get("is_land") is True:
        return True
    return False


def _ensure_counters_dict(card: Any) -> dict[str, int]:
    counters = getattr(card, "counters", None)
    if isinstance(counters, dict):
        return counters
    new_counters: dict[str, int] = {}
    if isinstance(counters, Mapping):
        for k, v in counters.items():
            new_counters[str(k)] = int(v)
    setattr(card, "counters", new_counters)
    return new_counters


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
                event_id=len(events) + 1,
                revision=int(getattr(state, "revision", 0) or 0),
                turn_sequence=_current_turn_sequence(state),
                active_player=getattr(state, "active_player", None),
                phase=str(getattr(state, "phase", "") or "main"),
                step=str(getattr(state, "step", "") or "main"),
                actor=actor,
                code=code,
                summary=summary,
                details=dict(details),
            )
        )


def _remove_from_zone_list(zone_list: list[Any], card: Any) -> None:
    oid = str(getattr(card, "object_id", "") or "")
    ref = str(getattr(card, "ref", "") or "")
    zone_list[:] = [x for x in zone_list if x != oid and x != ref]


def _move_card_zone_fallback(
    state: Any,
    card: Any,
    destination: str,
    *,
    owner_seat: str | None = None,
) -> bool:
    oid = str(getattr(card, "object_id", "") or "")
    if not oid:
        return False
    players = getattr(state, "players", None) or {}
    old_zone = str(getattr(card, "zone", "") or "").lower()
    old_owner = _card_owner(card)
    old_ctrl = _card_controller(card)
    for seat_key in (old_owner, old_ctrl):
        pstate = players.get(seat_key)
        if pstate is None:
            continue
        zones = getattr(pstate, "zones", None)
        if isinstance(zones, dict) and old_zone in zones and isinstance(zones[old_zone], list):
            _remove_from_zone_list(zones[old_zone], card)

    dst_seat = owner_seat or old_owner
    dst_pstate = players.get(dst_seat) or players.get(old_owner)
    if dst_pstate is not None:
        zones = getattr(dst_pstate, "zones", None)
        if isinstance(zones, dict):
            dst_list = zones.get(destination)
            if isinstance(dst_list, list):
                _remove_from_zone_list(dst_list, card)
                dst_list.append(oid)
    card.zone = destination
    return True


def _move_card_to_zone(sink: Any, card: Any, destination: str) -> bool:
    state = _resolve_state(sink)
    oid = str(getattr(card, "object_id", "") or "")
    if not oid:
        return False
    try:
        from ..zone_transitions import ZoneTransitionOwner

        owner = ZoneTransitionOwner(sink)
        owner.move_card(oid, destination)
        return True
    except Exception:
        pass
    return _move_card_zone_fallback(state, card, destination, owner_seat=_card_owner(card))


def _draw_one_card(sink: Any, seat: str) -> tuple[str | None, bool]:
    """Draw a single card from ``seat``'s library into their hand.

    Returns ``(drawn_ref, empty_library)``.
    """
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    pstate = players.get(seat)
    if pstate is None:
        return None, True
    zones = getattr(pstate, "zones", None)
    if not isinstance(zones, dict):
        return None, True
    lib = zones.get("library")
    if not isinstance(lib, list) or not lib:
        return None, True
    top_id = str(lib[0])
    card = _card_by_object_id_or_ref(state, top_id)
    if card is None:
        lib.pop(0)
        hand = zones.get("hand")
        if isinstance(hand, list):
            hand.append(top_id)
        return top_id, False
    _move_card_to_zone(sink, card, "hand")
    return str(getattr(card, "ref", "") or top_id), False


def _discard_one_card(
    sink: Any,
    seat: str,
    discard_ref: str | None = None,
) -> tuple[Any | None, bool]:
    """Discard one card from ``seat``'s hand to their graveyard.

    Returns ``(card, is_nonland)``.
    """
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    pstate = players.get(seat)
    if pstate is None:
        return None, False
    zones = getattr(pstate, "zones", None)
    if not isinstance(zones, dict):
        return None, False
    hand = zones.get("hand")
    if not isinstance(hand, list) or not hand:
        return None, False

    chosen_card = None
    if discard_ref:
        candidate = _card_by_object_id_or_ref(state, discard_ref)
        if candidate is not None:
            cid = str(getattr(candidate, "object_id", "") or "")
            cref = str(getattr(candidate, "ref", "") or "")
            if cid in hand or cref in hand:
                chosen_card = candidate
    if chosen_card is None:
        first_id = str(hand[0])
        chosen_card = _card_by_object_id_or_ref(state, first_id)

    if chosen_card is None:
        return None, False

    is_nonland = not _is_land_card(sink, chosen_card)
    _move_card_to_zone(sink, chosen_card, "graveyard")
    return chosen_card, is_nonland


def _effective_creature_power(host_or_query: Any, card: Any) -> int:
    if hasattr(host_or_query, "_numeric_stat"):
        try:
            return int(host_or_query._numeric_stat(card.object_id, "power"))
        except Exception:
            pass
    for attr in ("power",):
        raw = getattr(card, attr, None)
        if isinstance(raw, (int, float)) and not isinstance(raw, bool):
            return int(raw)
        if isinstance(raw, str) and raw.strip().lstrip("-").isdigit():
            return int(raw.strip())
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping):
        raw = annotations.get("power")
        if isinstance(raw, (int, float)) and not isinstance(raw, bool):
            return int(raw)
        if isinstance(raw, str) and raw.strip().lstrip("-").isdigit():
            return int(raw.strip())
    rec = _lookup_card_record(host_or_query, card)
    if rec is not None:
        raw = getattr(rec, "power", None)
        if isinstance(raw, (int, float)) and not isinstance(raw, bool):
            return int(raw)
        if isinstance(raw, str) and raw.strip().lstrip("-").isdigit():
            return int(raw.strip())
    return 0


def _total_mana_available(pstate: Any) -> int:
    pool = getattr(pstate, "mana_pool", None)
    if isinstance(pool, Mapping):
        total = 0
        for v in pool.values():
            if isinstance(v, int) and not isinstance(v, bool) and v > 0:
                total += v
        return total
    return 0


def _spend_generic_mana(pstate: Any, amount: int) -> bool:
    if amount <= 0:
        return True
    pool = getattr(pstate, "mana_pool", None)
    if not isinstance(pool, dict):
        return False
    if _total_mana_available(pstate) < amount:
        return False
    remaining = amount
    # Spend colorless/generic first, then colored mana.
    order = ["C"] + [k for k in pool.keys() if k != "C"]
    for key in order:
        if remaining <= 0:
            break
        available = int(pool.get(key, 0) or 0)
        if available <= 0:
            continue
        take = min(available, remaining)
        pool[key] = available - take
        remaining -= take
    return remaining == 0


def build_teamwork_declaration(
    host_or_query: Any,
    seat: str,
    *,
    declared: bool,
    tap_refs: tuple[str, ...] = (),
    threshold: int = WE_SAY_THEE_NAY_TEAMWORK_THRESHOLD,
) -> Any:
    """Build a ``TeamworkDeclaration`` reusing the existing casting owner."""
    from ..rules.activation_costs import FixedTapCostCandidate
    from ..rules.casting.additional_tap_costs import TeamworkDeclaration

    if not declared:
        return TeamworkDeclaration(threshold=threshold, declared=False, identities=())
    identities: list[FixedTapCostCandidate] = []
    for ref in tap_refs:
        card = _card_by_object_id_or_ref(host_or_query, ref)
        if card is None:
            raise SemanticNodeError(f"Teamwork creature not found: {ref}")
        oid = str(getattr(card, "object_id", "") or "")
        cref = str(getattr(card, "ref", "") or ref)
        loid = str(getattr(card, "logical_object_id", "") or oid)
        identities.append(FixedTapCostCandidate(oid, cref, loid))
    return TeamworkDeclaration(
        threshold=threshold,
        declared=True,
        identities=tuple(identities),
    )


def _validate_and_tap_teamwork(
    sink: Any,
    seat: str,
    source_card: Any | None,
    declaration: Any,
) -> tuple[str, ...]:
    if not declaration.declared:
        return ()
    selected = None
    if source_card is not None and hasattr(sink, "_effective_card_data"):
        try:
            selected = declaration.payment(sink, seat, source_card)
        except Exception:
            selected = None
    if selected is None:
        # Fallback validation matching TeamworkDeclaration.payment invariants.
        state = _resolve_state(sink)
        resolved = []
        seen_oids: set[str] = set()
        for ident in declaration.identities:
            card = _card_by_object_id_or_ref(state, ident.object_id)
            if card is None or not _on_battlefield(card):
                raise SemanticNodeError(f"Teamwork creature unavailable: {ident.object_ref}")
            if _card_controller(card) != seat:
                raise SemanticNodeError(f"Teamwork creature not controlled by {seat}: {ident.object_ref}")
            if bool(getattr(card, "tapped", False)):
                raise SemanticNodeError(f"Teamwork creature already tapped: {ident.object_ref}")
            if ident.object_id in seen_oids:
                raise SemanticNodeError(f"Teamwork creature repeated: {ident.object_ref}")
            if not _is_creature_card(sink, card):
                raise SemanticNodeError(f"Teamwork permanent is not a creature: {ident.object_ref}")
            seen_oids.add(ident.object_id)
            resolved.append(card)
        total_power = sum(_effective_creature_power(sink, c) for c in resolved)
        if total_power < declaration.threshold:
            raise SemanticNodeError(
                f"Insufficient total power for teamwork ({total_power} < {declaration.threshold})"
            )
        selected = tuple(resolved)

    tapped_refs: list[str] = []
    for card in selected:
        card.tapped = True
        tapped_refs.append(str(getattr(card, "ref", "") or getattr(card, "object_id", "")))
    return tuple(tapped_refs)


# ---------------------------------------------------------------------------
# Public query helpers
# ---------------------------------------------------------------------------

def legal_players_for_unstable_experiment(
    host_or_query: Any,
    actor: str,
) -> tuple[str, ...]:
    """Return in-game player seats in APNAP order relative to ``actor``."""
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    turn_order = tuple(getattr(state, "turn_order", ()) or players.keys())
    ordered = apnap_order(turn_order, actor) if turn_order else tuple(players.keys())
    result: list[str] = []
    for seat in ordered:
        pstate = players.get(seat)
        if pstate is None:
            continue
        if getattr(pstate, "in_game", True):
            result.append(str(seat))
    return tuple(result)


def legal_creatures_for_unstable_experiment(
    host_or_query: Any,
    controller: str,
) -> tuple[str, ...]:
    """Return refs of phased-in creatures controlled by ``controller``."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if not _on_battlefield(card):
            continue
        if _card_controller(card) != controller:
            continue
        ref = str(getattr(card, "ref", "") or "")
        if not ref:
            continue
        if _is_creature_card(host_or_query, card):
            refs.append(ref)
    return tuple(refs)


def legal_target_spells_on_stack(
    host_or_query: Any,
    *,
    exclude_stack_id: str | None = None,
    exclude_source_ref: str | None = None,
) -> tuple[str, ...]:
    """Return refs (or stack_ids) of spells currently on the stack."""
    state = _resolve_state(host_or_query)
    stack = getattr(state, "stack", None) or ()
    refs: list[str] = []
    for item in stack:
        kind = str(getattr(item, "kind", "") or "spell").lower()
        if kind and kind != "spell":
            continue
        sid = str(getattr(item, "stack_id", "") or "")
        ref = str(getattr(item, "ref", "") or sid)
        if exclude_stack_id and sid == exclude_stack_id:
            continue
        if exclude_source_ref and ref == exclude_source_ref:
            continue
        if ref:
            refs.append(ref)
    return tuple(refs)


def find_stack_spell_by_ref_or_id(
    host_or_query: Any,
    identifier: str | None,
) -> Any | None:
    if not identifier:
        return None
    state = _resolve_state(host_or_query)
    stack = getattr(state, "stack", None) or ()
    for item in stack:
        sid = str(getattr(item, "stack_id", "") or "")
        ref = str(getattr(item, "ref", "") or "")
        if identifier == ref or identifier == sid:
            return item
    return None


def we_say_thee_nay_tax(used_teamwork: bool) -> int:
    """Return {4} if cast using teamwork, else {2}."""
    return WE_SAY_THEE_NAY_TEAMWORK_TAX if used_teamwork else WE_SAY_THEE_NAY_BASE_TAX


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class UnstableExperimentIntent:
    actor: str
    source_ref: str
    target_player: str | None
    target_creature_ref: str | None
    discard_ref: str | None
    turn_sequence: int


@dataclass(frozen=True, slots=True)
class WeSayTheeNayTeamworkIntent:
    actor: str
    source_ref: str
    declared: bool
    tap_refs: tuple[str, ...]
    turn_sequence: int


@dataclass(frozen=True, slots=True)
class WeSayTheeNayIntent:
    actor: str
    source_ref: str
    target_spell_ref: str | None
    used_teamwork: bool
    tax_paid: bool | None
    turn_sequence: int


@dataclass(frozen=True, slots=True)
class WeSayTheeNayTaxIntent:
    actor: str
    source_ref: str
    target_spell_ref: str | None
    used_teamwork: bool
    tax_paid: bool
    turn_sequence: int


P2_B5_18_INTENT_TYPES = (
    UnstableExperimentIntent,
    WeSayTheeNayTeamworkIntent,
    WeSayTheeNayIntent,
    WeSayTheeNayTaxIntent,
)


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------

def bind_p2_b5_18_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = str(raw_effect.get("op") or "")
    if op not in P2_B5_18_OPS:
        return None
    if raw_effect.get("p2_b5_18_version") != 1:
        raise SemanticNodeError(f"Unsupported p2_b5_18_version for {op}")

    bound = dict(raw_effect)
    controller = str(
        bound.get("_actor")
        or getattr(item, "controller", "")
        or ""
    )
    bound["_actor"] = controller

    source_oid = str(
        bound.get("_source_object_id")
        or getattr(item, "source_object_id", "")
        or getattr(item, "card_object_id", "")
        or ""
    )
    source_ref = str(bound.get("_source_ref") or "")
    if source_oid and not source_ref:
        card = _card_by_object_id_or_ref(host, source_oid)
        if card is not None:
            source_ref = str(getattr(card, "ref", "") or "")
    if source_ref:
        bound["_source_ref"] = source_ref
    if source_oid:
        bound["_source_object_id"] = source_oid

    item_ctx = getattr(item, "context", None)
    if isinstance(item_ctx, Mapping):
        if op == UNSTABLE_EXPERIMENT_OP:
            for key in ("target_player", "target_creature_ref", "discard_ref"):
                if key not in bound and key in item_ctx:
                    bound[key] = item_ctx[key]
        elif op == WE_SAY_THEE_NAY_TEAMWORK_OP:
            for key in ("declared", "tap_refs"):
                if key not in bound and key in item_ctx:
                    bound[key] = item_ctx[key]
        elif op in (WE_SAY_THEE_NAY_OP, WE_SAY_THEE_NAY_TAX_OP):
            for key in ("target_spell_ref", "used_teamwork", "tax_paid"):
                if key not in bound and key in item_ctx:
                    bound[key] = item_ctx[key]

    targets = getattr(item, "targets", None)
    if targets:
        first_target = targets[0]
        if op == UNSTABLE_EXPERIMENT_OP and "target_player" not in bound and isinstance(first_target, str):
            bound["target_player"] = first_target
        if op in (WE_SAY_THEE_NAY_OP, WE_SAY_THEE_NAY_TAX_OP) and "target_spell_ref" not in bound and isinstance(first_target, str):
            bound["target_spell_ref"] = first_target

    return bound


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def _execute_unstable_experiment(
    sink: Any,
    intent: UnstableExperimentIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.actor
    drawn_ref: str | None = None
    draw_empty = False

    if intent.target_player:
        drawn_ref, draw_empty = _draw_one_card(sink, intent.target_player)

    connived = False
    connive_drawn_ref: str | None = None
    connive_empty_draw = False
    discarded_ref: str | None = None
    discarded_nonland = False
    counter_added = False
    connive_reason: str | None = None
    connive_instruction: dict[str, Any] | None = None

    if not intent.target_creature_ref:
        connive_reason = "no_creature_targeted"
    else:
        creature = _card_by_ref(sink, intent.target_creature_ref)
        if (
            creature is None
            or not _on_battlefield(creature)
            or not _is_creature_card(sink, creature)
            or _card_controller(creature) != actor
        ):
            connive_reason = "illegal_or_missing_creature"
        else:
            spec = FixedConniveSpec(count=1)
            loid = str(getattr(creature, "logical_object_id", "") or getattr(creature, "object_id", ""))
            conniver = ConnivingObject(
                object_id=str(getattr(creature, "object_id", "")),
                logical_object_id=loid,
                ref=str(getattr(creature, "ref", "")),
                controller=actor,
            )
            connive_instruction = connive_effect(
                spec,
                card=conniver.ref,
                player=conniver.controller,
            )
            connived = True
            connive_drawn_ref, connive_empty_draw = _draw_one_card(sink, conniver.controller)
            discarded_card, is_nonland = _discard_one_card(
                sink,
                conniver.controller,
                discard_ref=intent.discard_ref,
            )
            if discarded_card is not None:
                discarded_ref = str(getattr(discarded_card, "ref", "") or "")
                discarded_nonland = is_nonland
                if is_nonland:
                    counters = _ensure_counters_dict(creature)
                    counters["+1/+1"] = int(counters.get("+1/+1", 0) or 0) + 1
                    counter_added = True

    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "target_player": intent.target_player,
        "drawn_ref": drawn_ref,
        "draw_empty_library": draw_empty,
        "target_creature_ref": intent.target_creature_ref,
        "connived": connived,
        "connive_drawn_ref": connive_drawn_ref,
        "connive_empty_draw": connive_empty_draw,
        "discarded_ref": discarded_ref,
        "discarded_nonland": discarded_nonland,
        "counter_added": counter_added,
        "turn_sequence": intent.turn_sequence,
    }
    if connive_reason is not None:
        details["connive_reason"] = connive_reason
    if connive_instruction is not None:
        details["connive_instruction"] = connive_instruction

    _log_event(
        sink,
        actor,
        UNSTABLE_EXPERIMENT_EVENT,
        (
            f"{UNSTABLE_EXPERIMENT_NAME}: {intent.target_player} drew "
            f"{drawn_ref or 'nothing'}; connived={connived}, counter_added={counter_added}"
        ),
        details,
    )
    return actor, details


def _execute_we_say_thee_nay_teamwork(
    sink: Any,
    intent: WeSayTheeNayTeamworkIntent,
) -> tuple[str, dict[str, Any]]:
    actor = intent.actor
    source_card = _card_by_ref(sink, intent.source_ref) if intent.source_ref else None
    declaration = build_teamwork_declaration(
        sink,
        actor,
        declared=intent.declared,
        tap_refs=intent.tap_refs,
        threshold=WE_SAY_THEE_NAY_TEAMWORK_THRESHOLD,
    )
    tapped_refs = _validate_and_tap_teamwork(sink, actor, source_card, declaration)
    details = {
        "source_ref": intent.source_ref,
        "declared": declaration.declared,
        "threshold": declaration.threshold,
        "tapped_refs": list(tapped_refs),
        "turn_sequence": intent.turn_sequence,
    }
    _log_event(
        sink,
        actor,
        WE_SAY_THEE_NAY_EVENT,
        f"{WE_SAY_THEE_NAY_NAME}: teamwork declared={declaration.declared}, tapped={list(tapped_refs)}",
        details,
    )
    return actor, details


def _resolve_counter_unless_pay(
    sink: Any,
    *,
    actor: str,
    source_ref: str,
    target_spell_ref: str | None,
    used_teamwork: bool,
    tax_paid: bool | None,
    turn_sequence: int,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    tax = we_say_thee_nay_tax(used_teamwork)
    target_item = find_stack_spell_by_ref_or_id(state, target_spell_ref)

    if target_item is None:
        details = {
            "source_ref": source_ref,
            "target_spell_ref": target_spell_ref,
            "used_teamwork": used_teamwork,
            "tax": tax,
            "tax_paid": False,
            "countered": False,
            "reason": "illegal_or_missing_spell_target",
            "turn_sequence": turn_sequence,
        }
        _log_event(
            sink,
            actor,
            WE_SAY_THEE_NAY_EVENT,
            f"{WE_SAY_THEE_NAY_NAME}: target spell {target_spell_ref} no longer on stack",
            details,
        )
        return actor, details

    spell_controller = str(getattr(target_item, "controller", "") or "")
    players = getattr(state, "players", None) or {}
    ctrl_pstate = players.get(spell_controller)

    paid = False
    if tax_paid is True:
        if ctrl_pstate is not None and isinstance(getattr(ctrl_pstate, "mana_pool", None), dict):
            paid = _spend_generic_mana(ctrl_pstate, tax)
        else:
            paid = True
    elif tax_paid is False:
        paid = False
    else:
        paid = False

    countered = False
    if not paid:
        stack = getattr(state, "stack", None)
        if isinstance(stack, list):
            try:
                stack.remove(target_item)
            except ValueError:
                target_sid = str(getattr(target_item, "stack_id", "") or "")
                stack[:] = [
                    entry for entry in stack
                    if str(getattr(entry, "stack_id", "") or "") != target_sid
                ]
        card_oid = getattr(target_item, "card_object_id", None) or getattr(target_item, "source_object_id", None)
        if card_oid:
            card = _card_by_object_id_or_ref(state, str(card_oid))
            if card is not None and not bool(getattr(target_item, "is_copy", False)):
                _move_card_to_zone(sink, card, "graveyard")
        countered = True

    details = {
        "source_ref": source_ref,
        "target_spell_ref": target_spell_ref,
        "spell_controller": spell_controller,
        "used_teamwork": used_teamwork,
        "tax": tax,
        "tax_paid": paid,
        "countered": countered,
        "turn_sequence": turn_sequence,
    }
    _log_event(
        sink,
        actor,
        WE_SAY_THEE_NAY_EVENT,
        (
            f"{WE_SAY_THEE_NAY_NAME}: target {target_spell_ref} tax={{{tax}}} "
            f"(teamwork={used_teamwork}), paid={paid}, countered={countered}"
        ),
        details,
    )
    return actor, details


def _execute_we_say_thee_nay(
    sink: Any,
    intent: WeSayTheeNayIntent,
) -> tuple[str, dict[str, Any]]:
    return _resolve_counter_unless_pay(
        sink,
        actor=intent.actor,
        source_ref=intent.source_ref,
        target_spell_ref=intent.target_spell_ref,
        used_teamwork=intent.used_teamwork,
        tax_paid=intent.tax_paid,
        turn_sequence=intent.turn_sequence,
    )


def _execute_we_say_thee_nay_tax(
    sink: Any,
    intent: WeSayTheeNayTaxIntent,
) -> tuple[str, dict[str, Any]]:
    return _resolve_counter_unless_pay(
        sink,
        actor=intent.actor,
        source_ref=intent.source_ref,
        target_spell_ref=intent.target_spell_ref,
        used_teamwork=intent.used_teamwork,
        tax_paid=intent.tax_paid,
        turn_sequence=intent.turn_sequence,
    )


def execute_p2_b5_18_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, UnstableExperimentIntent):
        return _execute_unstable_experiment(sink, intent)
    if isinstance(intent, WeSayTheeNayTeamworkIntent):
        return _execute_we_say_thee_nay_teamwork(sink, intent)
    if isinstance(intent, WeSayTheeNayIntent):
        return _execute_we_say_thee_nay(sink, intent)
    if isinstance(intent, WeSayTheeNayTaxIntent):
        return _execute_we_say_thee_nay_tax(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b5_18 intent: {type(intent).__name__}")
