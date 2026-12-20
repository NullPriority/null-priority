"""Stage B runtime handlers, intents, and stack binders for P2 Batch 6
``p2-sb-251`` (``p2-b6-11``).

Cards covered:
1. Whirlwind Denial (``ba9e129d-a3cf-431c-93af-f2e4902d40a0``)
   - ``For each spell and ability your opponents control, counter it unless its
     controller pays {4}.``

2. Flame Spill (``de6ebf55-f1df-4c3c-bba5-8655b7daf488``)
   - ``Flame Spill deals 4 damage to target creature. Excess damage is dealt to
     that creature's controller instead.``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from ..rules.p2_common import apnap_order
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

WHIRLWIND_DENIAL_ORACLE_ID = "ba9e129d-a3cf-431c-93af-f2e4902d40a0"
WHIRLWIND_DENIAL_NAME = "Whirlwind Denial"
WHIRLWIND_DENIAL_TEMPLATE_ID = "p2-b6-11-whirlwind-denial-v1"
WHIRLWIND_DENIAL_OP = "p2_b6_11_whirlwind_denial"
WHIRLWIND_DENIAL_HANDLER_ID = "choice.p2_b6_11.whirlwind_denial.v1"
WHIRLWIND_DENIAL_CAPABILITY = "spell.whirlwind_denial.counter_each_opponent_stack_item_unless_pay_4"
WHIRLWIND_DENIAL_EVENT = "p2.b6_11.whirlwind_denial.item_resolved"
WHIRLWIND_DENIAL_TAX = 4
WHIRLWIND_OPTION_PAY = "pay"
WHIRLWIND_OPTION_DECLINE = "decline"

FLAME_SPILL_ORACLE_ID = "de6ebf55-f1df-4c3c-bba5-8655b7daf488"
FLAME_SPILL_NAME = "Flame Spill"
FLAME_SPILL_TEMPLATE_ID = "p2-b6-11-flame-spill-v1"
FLAME_SPILL_OP = "p2_b6_11_flame_spill"
FLAME_SPILL_HANDLER_ID = "choice.p2_b6_11.flame_spill.v1"
FLAME_SPILL_CAPABILITY = "spell.flame_spill.deal_4_damage_excess_to_controller"
FLAME_SPILL_EVENT = "p2.b6_11.flame_spill.resolved"
FLAME_SPILL_DAMAGE = 4

P2_B6_11_ORACLE_IDS: dict[str, str] = {
    WHIRLWIND_DENIAL_NAME: WHIRLWIND_DENIAL_ORACLE_ID,
    FLAME_SPILL_NAME: FLAME_SPILL_ORACLE_ID,
}

P2_B6_11_OPS: frozenset[str] = frozenset(
    {
        WHIRLWIND_DENIAL_OP,
        FLAME_SPILL_OP,
    }
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _resolve_state(host_or_query: Any) -> Any:
    return getattr(host_or_query, "state", host_or_query)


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


def _is_legal_battlefield_creature(host_or_query: Any, card: Any) -> bool:
    if card is None or getattr(card, "zone", None) != "battlefield":
        return False
    return "creature" in _card_types(host_or_query, card)


def legal_battlefield_creatures(host_or_query: Any) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs = [
        str(card.ref)
        for card in cards.values()
        if _is_legal_battlefield_creature(host_or_query, card) and getattr(card, "ref", None)
    ]
    return tuple(sorted(refs))


def _card_keywords_lower(host_or_query: Any, card: Any) -> set[str]:
    keywords: set[str] = set()
    if card is None:
        return keywords
    raw = getattr(card, "keywords", None)
    if isinstance(raw, (list, tuple, set, frozenset)):
        keywords.update(str(k).lower() for k in raw)
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        ann_kw = ann.get("keywords")
        if isinstance(ann_kw, (list, tuple, set, frozenset)):
            keywords.update(str(k).lower() for k in ann_kw)
        if ann.get("deathtouch"):
            keywords.add("deathtouch")
    rec = _card_record_for(host_or_query, card)
    if rec is not None:
        rec_kw = getattr(rec, "keywords", None)
        if isinstance(rec_kw, (list, tuple, set, frozenset)):
            keywords.update(str(k).lower() for k in rec_kw)
        ot = str(getattr(rec, "oracle_text", None) or "").lower()
        if "deathtouch" in ot:
            keywords.add("deathtouch")
    return keywords


def _effective_toughness(host_or_query: Any, card: Any) -> int:
    try:
        from ..characteristic_evaluation import effective_toughness as _eff_t

        val = _eff_t(host_or_query, card, _maximum_layer=None)
        if isinstance(val, int) and not isinstance(val, bool):
            return val
    except Exception:
        pass
    base: int | None = None
    raw = getattr(card, "toughness", None)
    if isinstance(raw, int) and not isinstance(raw, bool):
        base = raw
    elif isinstance(raw, str) and raw.lstrip("-").isdigit():
        base = int(raw)
    if base is None:
        ann = getattr(card, "annotations", None)
        if isinstance(ann, Mapping):
            raw = ann.get("toughness")
            if isinstance(raw, int) and not isinstance(raw, bool):
                base = raw
            elif isinstance(raw, str) and raw.lstrip("-").isdigit():
                base = int(raw)
    if base is None:
        rec = _card_record_for(host_or_query, card)
        if rec is not None:
            raw = getattr(rec, "toughness", None)
            if isinstance(raw, int) and not isinstance(raw, bool):
                base = raw
            elif isinstance(raw, str) and raw.lstrip("-").isdigit():
                base = int(raw)
    if base is None:
        base = 0
    counters = getattr(card, "counters", None) or {}
    plus = int(counters.get("+1/+1", 0) or 0)
    minus = int(counters.get("-1/-1", 0) or 0)
    return base + plus - minus


def _log_event(sink: Any, actor: str, code: str, summary: str, details: Mapping[str, Any]) -> None:
    log_fn = getattr(sink, "_log", None)
    if callable(log_fn):
        log_fn(actor, code, summary, dict(details))


def _active_seat(state: Any) -> str:
    current_turn = getattr(state, "current_turn", None)
    active = getattr(current_turn, "active_player", None) if current_turn is not None else None
    if isinstance(active, str) and active:
        return active
    turn_order = getattr(state, "turn_order", None) or ()
    return str(turn_order[0]) if turn_order else ""


def _stack_item_by_ref(host_or_query: Any, stack_ref: str) -> Any | None:
    if not stack_ref:
        return None
    state = _resolve_state(host_or_query)
    stack = getattr(state, "stack", None) or []
    for entry in stack:
        if getattr(entry, "ref", None) == stack_ref or getattr(entry, "stack_id", None) == stack_ref:
            return entry
    return None


def opponent_stack_item_refs(
    host_or_query: Any,
    controller: str,
    source_ref: str = "",
) -> tuple[str, ...]:
    """Return refs of opponent-controlled spells/abilities on the stack in APNAP order."""
    state = _resolve_state(host_or_query)
    stack = list(getattr(state, "stack", None) or [])
    if not stack:
        return ()
    turn_order = tuple(getattr(state, "turn_order", None) or ())
    active = _active_seat(state)
    ordered_seats = apnap_order(turn_order, active) if turn_order and active in turn_order else turn_order
    seat_rank = {seat: idx for idx, seat in enumerate(ordered_seats)}

    candidates: list[tuple[int, int, str]] = []
    # Top of stack first within each controller (reversed index).
    for idx, entry in enumerate(reversed(stack)):
        entry_ref = str(getattr(entry, "ref", None) or getattr(entry, "stack_id", "") or "")
        if not entry_ref or (source_ref and entry_ref == source_ref):
            continue
        entry_controller = str(getattr(entry, "controller", "") or "")
        if not entry_controller or entry_controller == controller:
            continue
        rank = seat_rank.get(entry_controller, len(seat_rank))
        candidates.append((rank, idx, entry_ref))
    candidates.sort(key=lambda t: (t[0], t[1]))
    return tuple(ref for _, _, ref in candidates)


def can_pay_generic_mana(host_or_query: Any, seat: str, amount: int) -> bool:
    """Return True if ``seat`` currently has at least ``amount`` spendable mana in pool."""
    if amount <= 0:
        return True
    state = _resolve_state(host_or_query)
    player = (getattr(state, "players", None) or {}).get(seat)
    if player is None:
        return False
    from ..util import normalize_mana_bundle, spendable_total

    pool = normalize_mana_bundle(getattr(player, "mana_pool", None) or {})
    return spendable_total(pool) >= amount


def _spend_generic_mana(sink: Any, seat: str, amount: int, *, context: str) -> bool:
    if amount <= 0:
        return True
    state = _resolve_state(sink)
    player = (getattr(state, "players", None) or {}).get(seat)
    if player is None:
        return False
    from ..mana_provenance import ManaProvenanceError, spend_mana
    from ..util import normalize_mana_bundle, pay_mana_from_pool, spendable_total

    pool = normalize_mana_bundle(getattr(player, "mana_pool", None) or {})
    if spendable_total(pool) < amount:
        return False
    remaining, spent = pay_mana_from_pool(pool, {"GENERIC": amount})
    try:
        spend_mana(
            player,
            spent,
            snow_payment=None,
            restriction_allows=lambda _origin, _ctx: True,
            spend_context=context,
        )
    except ManaProvenanceError:
        player.mana_pool = remaining
    return True


def _is_uncounterable(host_or_query: Any, item: Any) -> bool:
    ann = getattr(item, "annotations", None)
    if isinstance(ann, Mapping) and ann.get("cant_be_countered"):
        return True
    ctx = getattr(item, "context", None)
    if isinstance(ctx, Mapping) and ctx.get("cant_be_countered"):
        return True
    src_oid = getattr(item, "source_object_id", None)
    if src_oid:
        card = _card_by_object_id_or_ref(host_or_query, str(src_oid))
        if card is not None:
            card_ann = getattr(card, "annotations", None)
            if isinstance(card_ann, Mapping) and card_ann.get("cant_be_countered"):
                return True
    return False


def _counter_stack_entry(sink: Any, item: Any, *, countered_by: str, reason: str) -> bool:
    """Counter ``item`` on the stack using canonical engine helper when present."""
    stack_ref = str(getattr(item, "ref", None) or getattr(item, "stack_id", "") or "")
    counter_fn = getattr(sink, "_counter_stack_item", None)
    if callable(counter_fn):
        try:
            counter_fn(stack_ref, reason=reason, countered_by=countered_by)
            return True
        except TypeError:
            pass

    state = _resolve_state(sink)
    stack = getattr(state, "stack", None)
    if not isinstance(stack, list):
        return False
    removed_idx: int | None = None
    for idx, entry in enumerate(stack):
        if entry is item or (stack_ref and getattr(entry, "ref", None) == stack_ref):
            removed_idx = idx
            break
    if removed_idx is None:
        return False
    removed = stack.pop(removed_idx)

    kind = str(getattr(removed, "kind", "") or "").lower()
    if "ability" in kind or "copy" in kind:
        return True

    card_oid = getattr(removed, "card_object_id", None) or getattr(removed, "source_object_id", None)
    card = _card_by_object_id_or_ref(sink, str(card_oid)) if card_oid else None
    if card is not None and getattr(card, "zone", None) == "stack":
        owner = str(getattr(card, "owner", None) or getattr(removed, "controller", "") or "")
        if callable(getattr(sink, "move_card", None)):
            from ..zone_transitions import ZoneTransitionOwner

            ZoneTransitionOwner(sink).move_card(str(card.object_id), "graveyard", controller=owner)
        else:
            players = getattr(state, "players", None) or {}
            old_ctrl = str(getattr(card, "controller", None) or owner)
            if old_ctrl in players:
                src_zone = players[old_ctrl].zones.get("stack", [])
                if card.object_id in src_zone:
                    src_zone.remove(card.object_id)
            dest_player = players.get(owner)
            if dest_player is not None:
                gy = dest_player.zones.setdefault("graveyard", [])
                if card.object_id not in gy:
                    gy.append(card.object_id)
            card.zone = "graveyard"
            card.controller = owner
            card.tapped = False
    return True


def compute_flame_spill_split(
    host_or_query: Any,
    source_ref: str,
    target_card: Any,
    total_damage: int = FLAME_SPILL_DAMAGE,
) -> tuple[int, int]:
    """Return ``(damage_to_creature, excess_to_controller)`` for Flame Spill."""
    if total_damage <= 0:
        return 0, 0
    toughness = _effective_toughness(host_or_query, target_card)
    marked_before = int(getattr(target_card, "marked_damage", 0) or 0)
    dt_before = bool(getattr(target_card, "deathtouch_damage", False))
    source_card = _card_by_object_id_or_ref(host_or_query, source_ref)
    source_has_dt = "deathtouch" in _card_keywords_lower(host_or_query, source_card)

    from _quorune_rules_native import committed_lethal_excess

    raw_excess = committed_lethal_excess(
        total_damage,
        (toughness, marked_before, dt_before),
        None,
        None,
        source_has_dt,
    )
    excess = int(raw_excess) if isinstance(raw_excess, int) and raw_excess > 0 else 0
    excess = min(excess, total_damage)
    return total_damage - excess, excess


# ---------------------------------------------------------------------------
# Typed intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class WhirlwindDenialItemIntent:
    controller: str
    source_ref: str
    target_stack_ref: str
    target_controller: str
    paid: bool
    tax: int = WHIRLWIND_DENIAL_TAX


@dataclass(frozen=True)
class FlameSpillIntent:
    controller: str
    source_ref: str
    target_ref: str
    damage: int = FLAME_SPILL_DAMAGE


P2_B6_11_INTENT_TYPES: tuple[type[Any], ...] = (
    WhirlwindDenialItemIntent,
    FlameSpillIntent,
)


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def _execute_whirlwind_denial_item(
    sink: Any,
    intent: WhirlwindDenialItemIntent,
) -> tuple[str, dict[str, Any]]:
    actor = intent.controller
    item = _stack_item_by_ref(sink, intent.target_stack_ref)
    if item is None:
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "target_stack_ref": intent.target_stack_ref,
            "target_controller": intent.target_controller,
            "paid": False,
            "countered": False,
            "fizzled": True,
        }
        _log_event(
            sink,
            actor,
            WHIRLWIND_DENIAL_EVENT,
            f"{WHIRLWIND_DENIAL_NAME}: {intent.target_stack_ref} is no longer on the stack",
            details,
        )
        return actor, details

    paid = False
    if intent.paid:
        paid = _spend_generic_mana(
            sink,
            intent.target_controller,
            intent.tax,
            context="whirlwind_denial_tax",
        )

    if paid:
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "target_stack_ref": intent.target_stack_ref,
            "target_controller": intent.target_controller,
            "tax": intent.tax,
            "paid": True,
            "countered": False,
            "fizzled": False,
        }
        _log_event(
            sink,
            intent.target_controller,
            WHIRLWIND_DENIAL_EVENT,
            f"{WHIRLWIND_DENIAL_NAME}: {intent.target_controller} paid {{{intent.tax}}} for {intent.target_stack_ref}",
            details,
        )
        return intent.target_controller, details

    if _is_uncounterable(sink, item):
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "target_stack_ref": intent.target_stack_ref,
            "target_controller": intent.target_controller,
            "tax": intent.tax,
            "paid": False,
            "countered": False,
            "uncounterable": True,
            "fizzled": False,
        }
        _log_event(
            sink,
            actor,
            WHIRLWIND_DENIAL_EVENT,
            f"{WHIRLWIND_DENIAL_NAME}: {intent.target_stack_ref} can't be countered",
            details,
        )
        return actor, details

    countered = _counter_stack_entry(
        sink,
        item,
        countered_by=intent.source_ref,
        reason="whirlwind_denial",
    )
    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "target_stack_ref": intent.target_stack_ref,
        "target_controller": intent.target_controller,
        "tax": intent.tax,
        "paid": False,
        "countered": countered,
        "fizzled": False,
    }
    _log_event(
        sink,
        actor,
        WHIRLWIND_DENIAL_EVENT,
        f"{WHIRLWIND_DENIAL_NAME}: countered {intent.target_stack_ref}" if countered else f"{WHIRLWIND_DENIAL_NAME}: could not counter {intent.target_stack_ref}",
        details,
    )
    return actor, details


def _execute_flame_spill(
    sink: Any,
    intent: FlameSpillIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.controller
    target = _card_by_object_id_or_ref(sink, intent.target_ref)
    if not _is_legal_battlefield_creature(sink, target):
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "target_ref": intent.target_ref,
            "damage_to_creature": 0,
            "damage_to_controller": 0,
            "excess_damage": 0,
            "fizzled": True,
        }
        _log_event(
            sink,
            actor,
            FLAME_SPILL_EVENT,
            f"{FLAME_SPILL_NAME}: fizzled ({intent.target_ref} is no longer a legal creature)",
            details,
        )
        return actor, details

    damage_to_creature, excess_damage = compute_flame_spill_split(
        sink,
        intent.source_ref,
        target,
        intent.damage,
    )
    if damage_to_creature > 0:
        marked_before = int(getattr(target, "marked_damage", 0) or 0)
        target.marked_damage = marked_before + damage_to_creature
        source_card = _card_by_object_id_or_ref(sink, intent.source_ref)
        if "deathtouch" in _card_keywords_lower(sink, source_card):
            target.deathtouch_damage = True

    target_controller = str(getattr(target, "controller", "") or "")
    ctrl_player = (getattr(state, "players", None) or {}).get(target_controller)
    life_after: int | None = None
    if excess_damage > 0 and ctrl_player is not None:
        ctrl_player.life = int(getattr(ctrl_player, "life", 0)) - excess_damage
        life_after = ctrl_player.life
    elif ctrl_player is not None:
        life_after = int(getattr(ctrl_player, "life", 0))

    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "target_ref": str(target.ref),
        "target_controller": target_controller,
        "damage_to_creature": damage_to_creature,
        "damage_to_controller": excess_damage,
        "excess_damage": excess_damage,
        "controller_life_after": life_after,
        "fizzled": False,
    }
    _log_event(
        sink,
        actor,
        FLAME_SPILL_EVENT,
        f"{FLAME_SPILL_NAME}: dealt {damage_to_creature} to {target.ref} and {excess_damage} excess to {target_controller}",
        details,
    )
    return actor, details


def execute_p2_b6_11_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, WhirlwindDenialItemIntent):
        return _execute_whirlwind_denial_item(sink, intent)
    if isinstance(intent, FlameSpillIntent):
        return _execute_flame_spill(sink, intent)
    raise TypeError(f"Unsupported p2_b6_11 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b6_11_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B6_11_OPS:
        return None
    controller = str(raw_effect.get("controller") or getattr(item, "controller", "") or "")
    if not controller:
        raise SemanticNodeError(f"Missing controller for {op}")
    source_ref = str(raw_effect.get("source_ref") or getattr(item, "ref", "") or "")
    bound = dict(raw_effect)
    bound["controller"] = controller
    bound["source_ref"] = source_ref
    return bound
