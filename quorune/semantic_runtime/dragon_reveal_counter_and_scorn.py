"""Semantic runtime handlers for dragon-reveal permanent entry counters
(Scaleguard Sentinels) and dragon-reveal conditional hard-counter spells
(Silumgar's Scorn).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Sequence

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError
from .dragon_reveal_edict_and_attack_drain import (
    controls_dragon,
    is_dragon_card,
    is_dragon_card_in_hand,
    is_dragon_on_battlefield,
    legal_hand_dragon_refs,
    qualifies_for_dragon_bonus,
)
from .semantic_runtime_helpers_01 import (
    shared_card_controller_0e92d43a as _card_controller,
    shared_card_owner_b8fc6491 as _card_owner,
    shared_ensure_stats_list_789c30e6 as _ensure_stats_list,
    shared_remove_from_all_zones_d4d1c28f as _remove_from_all_zones,
    shared_resolve_state_87928090 as _resolve_state,
)
from .semantic_runtime_helpers_02 import (
    shared_card_by_ref_fb1de3e9 as _card_by_ref,
    shared_card_type_line_e0a3a392 as _card_type_line,
)
from .semantic_runtime_helpers_03 import (
    shared_log_event_1bf4bccd as _log_event,
)

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

SCALEGUARD_SENTINELS_NAME = "Scaleguard Sentinels"
SCALEGUARD_SENTINELS_ORACLE_ID = "5c0c01c1-c207-4348-aaec-fbefa77cfcd4"
SCALEGUARD_SENTINELS_REVEAL_TEMPLATE_ID = "scaleguard-sentinels-dragon-reveal-cost-v1"
SCALEGUARD_SENTINELS_TEMPLATE_ID = "scaleguard-sentinels-dragon-reveal-entry-counter-v1"
SCALEGUARD_SENTINELS_REVEAL_OP = "scaleguard_sentinels_dragon_reveal_cost"
SCALEGUARD_SENTINELS_OP = "scaleguard_sentinels_dragon_reveal_entry_counter"
SCALEGUARD_SENTINELS_REVEAL_HANDLER_ID = "choice.dragon_reveal_cost.scaleguard_sentinels.v1"
SCALEGUARD_SENTINELS_HANDLER_ID = "choice.dragon_reveal_entry.scaleguard_sentinels.v1"
SCALEGUARD_SENTINELS_CAPABILITY = "permanent.enters_with_counter.dragon_reveal_or_control"
SCALEGUARD_SENTINELS_EVENT = "dragon_reveal_entry.scaleguard_sentinels.resolved"
SCALEGUARD_SENTINELS_STATS_KEY = "scaleguard_sentinels_records"

SILUMGARS_SCORN_NAME = "Silumgar's Scorn"
SILUMGARS_SCORN_ORACLE_ID = "1fb3b5a3-ca4b-4cbf-ab58-71c960f3efd0"
SILUMGARS_SCORN_TEMPLATE_ID = "silumgars-scorn-dragon-reveal-counter-v1"
SILUMGARS_SCORN_OP = "silumgars_scorn_dragon_reveal_counter"
SILUMGARS_SCORN_HANDLER_ID = "choice.dragon_reveal_counter.silumgars_scorn.v1"
SILUMGARS_SCORN_CAPABILITY = "spell.counter.unless_pay_or_dragon_reveal_hard_counter"
SILUMGARS_SCORN_EVENT = "dragon_reveal_counter.silumgars_scorn.resolved"
SILUMGARS_SCORN_STATS_KEY = "silumgars_scorn_records"

SILUMGARS_SCORN_TAX_GENERIC = 1
_GENERIC_MANA_SPEND_ORDER: tuple[str, ...] = ("GENERIC", "C", "W", "U", "B", "R", "G")

DRAGON_REVEAL_COUNTER_AND_SCORN_OPS: frozenset[str] = frozenset(
    {
        SCALEGUARD_SENTINELS_REVEAL_OP,
        SCALEGUARD_SENTINELS_OP,
        SILUMGARS_SCORN_OP,
    }
)

# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ScaleguardSentinelsIntent:
    """Intent for Scaleguard Sentinels: enters with a +1/+1 counter if a Dragon
    card was revealed as an additional cost or (when not a copy) controller
    controlled a Dragon as they finished casting the spell.
    """

    controller: str
    source_ref: str
    permanent_ref: str = ""
    revealed_dragon: bool = False
    revealed_dragon_ref: str = ""
    controlled_dragon_on_cast: bool = False
    is_copy: bool = False


@dataclass(frozen=True)
class SilumgarsScornIntent:
    """Intent for Silumgar's Scorn: counter target spell unless its controller
    pays {1}; if a Dragon card was revealed as an additional cost or (when not
    a copy) controller controlled a Dragon as they finished casting the spell,
    counter that spell instead.
    """

    controller: str
    source_ref: str
    target_spell_ref: str
    revealed_dragon: bool = False
    revealed_dragon_ref: str = ""
    controlled_dragon_on_cast: bool = False
    is_copy: bool = False
    target_controller_paid: bool = False


DRAGON_REVEAL_COUNTER_AND_SCORN_INTENT_TYPES: tuple[type[Any], ...] = (
    ScaleguardSentinelsIntent,
    SilumgarsScornIntent,
)

# ---------------------------------------------------------------------------
# State & stack helpers
# ---------------------------------------------------------------------------


def _card_type_parts(
    host_or_query: Any,
    card: Any,
) -> tuple[frozenset[str], frozenset[str], frozenset[str]]:
    type_line = _card_type_line(host_or_query, card)
    if not type_line:
        return (frozenset(), frozenset(), frozenset())
    types, subtypes, supertypes = type_parts(type_line)
    return (frozenset(types), frozenset(subtypes), frozenset(supertypes))


def _is_spell_stack_item(stack_item: Any) -> bool:
    kind = str(getattr(stack_item, "kind", "") or "")
    return kind in {"spell", "spell_copy", "copy"}


def _stack_item_ref(stack_item: Any) -> str:
    for attr in ("ref", "stack_id", "card_object_id"):
        val = str(getattr(stack_item, attr, "") or "")
        if val:
            return val
    return ""


def _stack_item_matches(stack_item: Any, target_ref: str) -> bool:
    if not target_ref:
        return False
    for attr in ("ref", "stack_id", "card_object_id"):
        if str(getattr(stack_item, attr, "") or "") == target_ref:
            return True
    return False


def legal_stack_spell_refs(
    host_or_query: Any,
    *,
    exclude_ref: str = "",
) -> tuple[str, ...]:
    """Return sorted refs of spell items currently on the stack."""
    state = _resolve_state(host_or_query)
    if state is None:
        return ()
    stack = getattr(state, "stack", None) or ()
    refs: list[str] = []
    for stack_item in stack:
        if not _is_spell_stack_item(stack_item):
            continue
        if exclude_ref and _stack_item_matches(stack_item, exclude_ref):
            continue
        ref = _stack_item_ref(stack_item)
        if ref:
            refs.append(ref)
    return tuple(sorted(set(refs)))


def find_stack_spell(host_or_query: Any, target_ref: str) -> Any | None:
    """Find a spell item on the stack matching ``target_ref``."""
    state = _resolve_state(host_or_query)
    if state is None or not target_ref:
        return None
    stack = getattr(state, "stack", None) or ()
    for stack_item in stack:
        if _stack_item_matches(stack_item, target_ref):
            return stack_item
    return None


def _add_plus_one_counter(card: Any, amount: int = 1) -> int:
    if card is None or amount <= 0:
        return 0
    counters = getattr(card, "counters", None)
    if isinstance(counters, dict):
        before = int(counters.get("+1/+1", 0) or 0)
        counters["+1/+1"] = before + int(amount)
        return counters["+1/+1"]
    if hasattr(card, "counters"):
        existing = dict(counters) if isinstance(counters, Mapping) else {}
        existing["+1/+1"] = int(existing.get("+1/+1", 0) or 0) + int(amount)
        card.counters = existing
        return existing["+1/+1"]
    ann = getattr(card, "annotations", None)
    if isinstance(ann, dict):
        ann_counters = ann.setdefault("counters", {})
        if isinstance(ann_counters, dict):
            ann_counters["+1/+1"] = int(ann_counters.get("+1/+1", 0) or 0) + int(amount)
            return ann_counters["+1/+1"]
    return 0


def _try_pay_generic_mana(state: Any, seat: str, amount: int) -> bool:
    """Attempt to pay ``amount`` generic mana from ``seat``'s mana pool.

    Returns True if payment succeeded, False if insufficient mana.
    """
    if amount <= 0:
        return True
    players = getattr(state, "players", None) or {}
    player_state = players.get(seat)
    if player_state is None:
        return False
    mana_pool = getattr(player_state, "mana_pool", None)
    if not isinstance(mana_pool, dict):
        return False
    available = sum(max(0, int(mana_pool.get(symbol, 0) or 0)) for symbol in mana_pool)
    if available < amount:
        return False
    remaining = amount
    for symbol in _GENERIC_MANA_SPEND_ORDER:
        if remaining <= 0:
            break
        have = max(0, int(mana_pool.get(symbol, 0) or 0))
        if have <= 0:
            continue
        spend = min(have, remaining)
        mana_pool[symbol] = have - spend
        remaining -= spend
    for symbol in sorted(mana_pool.keys()):
        if remaining <= 0:
            break
        have = max(0, int(mana_pool.get(symbol, 0) or 0))
        if have <= 0:
            continue
        spend = min(have, remaining)
        mana_pool[symbol] = have - spend
        remaining -= spend
    return remaining == 0


def _move_countered_spell_to_graveyard(state: Any, stack_item: Any) -> str:
    """Remove ``stack_item`` from the stack and place its card in its owner's graveyard."""
    stack = getattr(state, "stack", None)
    if isinstance(stack, list):
        for idx, existing in enumerate(stack):
            if existing is stack_item or (
                _stack_item_ref(existing) and _stack_item_ref(existing) == _stack_item_ref(stack_item)
            ):
                stack.pop(idx)
                break

    kind = str(getattr(stack_item, "kind", "") or "")
    card_ref = str(
        getattr(stack_item, "card_object_id", "") or getattr(stack_item, "ref", "") or ""
    )
    if kind in {"spell_copy", "copy"}:
        # Copies cease to exist when countered (CR 707.10a).
        return card_ref

    cards = getattr(state, "cards", None)
    card = cards.get(card_ref) if isinstance(cards, Mapping) else None
    if card is None:
        return card_ref

    owner = _card_owner(card) or str(getattr(stack_item, "controller", "") or "")
    _remove_from_all_zones(state, card)
    card.zone = "graveyard"
    card.controller = owner
    players = getattr(state, "players", None) or {}
    owner_state = players.get(owner)
    if owner_state is not None:
        graveyard = getattr(owner_state, "graveyard", None)
        resolved_ref = str(getattr(card, "ref", card_ref) or card_ref)
        if isinstance(graveyard, list) and resolved_ref and resolved_ref not in graveyard:
            graveyard.append(resolved_ref)
    return str(getattr(card, "ref", card_ref) or card_ref)


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------


def _execute_scaleguard_sentinels(
    sink: Any,
    intent: ScaleguardSentinelsIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    if state is None:
        raise SemanticNodeError(f"{SCALEGUARD_SENTINELS_NAME}: missing game state")

    target_ref = intent.permanent_ref or intent.source_ref
    card = _card_by_ref(sink, target_ref)
    bonus = qualifies_for_dragon_bonus(
        revealed_dragon=intent.revealed_dragon,
        controlled_dragon_on_cast=intent.controlled_dragon_on_cast,
        is_copy=intent.is_copy,
    )
    counters_added = 1 if bonus else 0
    counters_after = 0
    if card is not None:
        if counters_added:
            counters_after = _add_plus_one_counter(card, counters_added)
        else:
            existing = getattr(card, "counters", None)
            counters_after = int(existing.get("+1/+1", 0) or 0) if isinstance(existing, Mapping) else 0

    details: dict[str, Any] = {
        "controller": intent.controller,
        "source_ref": intent.source_ref,
        "permanent_ref": target_ref,
        "revealed_dragon": bool(intent.revealed_dragon),
        "revealed_dragon_ref": intent.revealed_dragon_ref,
        "controlled_dragon_on_cast": bool(intent.controlled_dragon_on_cast),
        "is_copy": bool(intent.is_copy),
        "dragon_bonus": bonus,
        "counters_added": counters_added,
        "plus_one_counters_after": counters_after,
    }
    players = getattr(state, "players", None) or {}
    controller_state = players.get(intent.controller)
    if controller_state is not None:
        _ensure_stats_list(controller_state, SCALEGUARD_SENTINELS_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        SCALEGUARD_SENTINELS_EVENT,
        f"{SCALEGUARD_SENTINELS_NAME}: ref={target_ref} dragon_bonus={bonus} counters_added={counters_added}",
        details,
    )
    return intent.controller, details


def _execute_silumgars_scorn(
    sink: Any,
    intent: SilumgarsScornIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    if state is None:
        raise SemanticNodeError(f"{SILUMGARS_SCORN_NAME}: missing game state")

    bonus = qualifies_for_dragon_bonus(
        revealed_dragon=intent.revealed_dragon,
        controlled_dragon_on_cast=intent.controlled_dragon_on_cast,
        is_copy=intent.is_copy,
    )
    stack_item = find_stack_spell(sink, intent.target_spell_ref)
    target_controller = str(getattr(stack_item, "controller", "") or "") if stack_item is not None else ""

    countered = False
    paid = False
    reason = "target_not_on_stack"
    moved_ref = ""

    if stack_item is not None:
        if bonus:
            moved_ref = _move_countered_spell_to_graveyard(state, stack_item)
            countered = True
            reason = "dragon_bonus_hard_counter"
        elif intent.target_controller_paid and _try_pay_generic_mana(
            state, target_controller, SILUMGARS_SCORN_TAX_GENERIC
        ):
            paid = True
            countered = False
            reason = "tax_paid"
        else:
            moved_ref = _move_countered_spell_to_graveyard(state, stack_item)
            countered = True
            reason = "tax_unpaid" if intent.target_controller_paid else "tax_declined"

    details: dict[str, Any] = {
        "controller": intent.controller,
        "source_ref": intent.source_ref,
        "target_spell_ref": intent.target_spell_ref,
        "target_controller": target_controller,
        "revealed_dragon": bool(intent.revealed_dragon),
        "revealed_dragon_ref": intent.revealed_dragon_ref,
        "controlled_dragon_on_cast": bool(intent.controlled_dragon_on_cast),
        "is_copy": bool(intent.is_copy),
        "dragon_bonus": bonus,
        "target_controller_paid": paid,
        "countered": countered,
        "moved_ref": moved_ref,
        "reason": reason,
    }
    players = getattr(state, "players", None) or {}
    controller_state = players.get(intent.controller)
    if controller_state is not None:
        _ensure_stats_list(controller_state, SILUMGARS_SCORN_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        SILUMGARS_SCORN_EVENT,
        f"{SILUMGARS_SCORN_NAME}: target={intent.target_spell_ref} countered={countered} reason={reason}",
        details,
    )
    return intent.controller, details


def execute_dragon_reveal_counter_and_scorn_intent(
    sink: Any,
    intent: Any,
) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, ScaleguardSentinelsIntent):
        return _execute_scaleguard_sentinels(sink, intent)
    if isinstance(intent, SilumgarsScornIntent):
        return _execute_silumgars_scorn(sink, intent)
    raise TypeError(
        f"Unsupported dragon_reveal_counter_and_scorn intent: {type(intent).__name__}"
    )


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------


def bind_dragon_reveal_counter_and_scorn_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in DRAGON_REVEAL_COUNTER_AND_SCORN_OPS:
        return None
    controller = str(raw_effect.get("controller") or getattr(item, "controller", "") or "")
    if not controller:
        raise SemanticNodeError(f"Missing controller for {op}")
    source_ref = str(raw_effect.get("source_ref") or getattr(item, "ref", "") or "")
    bound = dict(raw_effect)
    bound["controller"] = controller
    bound["source_ref"] = source_ref

    item_ctx = getattr(item, "context", None)
    item_targets = getattr(item, "targets", None) or ()

    if isinstance(item_ctx, Mapping):
        for key in (
            "revealed_dragon",
            "revealed_dragon_ref",
            "controlled_dragon_on_cast",
            "is_copy",
        ):
            if key not in bound and key in item_ctx:
                bound[key] = item_ctx[key]

    if "is_copy" not in bound:
        bound["is_copy"] = bool(getattr(item, "kind", "") in {"spell_copy", "copy"})
    if "controlled_dragon_on_cast" not in bound:
        bound["controlled_dragon_on_cast"] = (
            False if bool(bound["is_copy"]) else controls_dragon(host, controller)
        )

    if op in {SCALEGUARD_SENTINELS_REVEAL_OP, SCALEGUARD_SENTINELS_OP}:
        if "permanent_ref" not in bound:
            if isinstance(item_ctx, Mapping) and item_ctx.get("permanent_ref"):
                bound["permanent_ref"] = str(item_ctx["permanent_ref"])
            else:
                bound["permanent_ref"] = str(getattr(item, "card_object_id", "") or source_ref)
    elif op == SILUMGARS_SCORN_OP:
        if "target_spell_ref" not in bound:
            if isinstance(item_ctx, Mapping) and item_ctx.get("target_spell_ref"):
                bound["target_spell_ref"] = str(item_ctx["target_spell_ref"])
            elif item_targets:
                bound["target_spell_ref"] = str(item_targets[0])
        if isinstance(item_ctx, Mapping) and "target_controller_paid" not in bound and "target_controller_paid" in item_ctx:
            bound["target_controller_paid"] = bool(item_ctx["target_controller_paid"])

    return bound


__all__: Sequence[str] = (
    "DRAGON_REVEAL_COUNTER_AND_SCORN_INTENT_TYPES",
    "DRAGON_REVEAL_COUNTER_AND_SCORN_OPS",
    "SCALEGUARD_SENTINELS_CAPABILITY",
    "SCALEGUARD_SENTINELS_EVENT",
    "SCALEGUARD_SENTINELS_HANDLER_ID",
    "SCALEGUARD_SENTINELS_NAME",
    "SCALEGUARD_SENTINELS_OP",
    "SCALEGUARD_SENTINELS_ORACLE_ID",
    "SCALEGUARD_SENTINELS_REVEAL_HANDLER_ID",
    "SCALEGUARD_SENTINELS_REVEAL_OP",
    "SCALEGUARD_SENTINELS_REVEAL_TEMPLATE_ID",
    "SCALEGUARD_SENTINELS_STATS_KEY",
    "SCALEGUARD_SENTINELS_TEMPLATE_ID",
    "SILUMGARS_SCORN_CAPABILITY",
    "SILUMGARS_SCORN_EVENT",
    "SILUMGARS_SCORN_HANDLER_ID",
    "SILUMGARS_SCORN_NAME",
    "SILUMGARS_SCORN_OP",
    "SILUMGARS_SCORN_ORACLE_ID",
    "SILUMGARS_SCORN_STATS_KEY",
    "SILUMGARS_SCORN_TAX_GENERIC",
    "SILUMGARS_SCORN_TEMPLATE_ID",
    "ScaleguardSentinelsIntent",
    "SilumgarsScornIntent",
    "bind_dragon_reveal_counter_and_scorn_effect",
    "controls_dragon",
    "execute_dragon_reveal_counter_and_scorn_intent",
    "find_stack_spell",
    "is_dragon_card",
    "is_dragon_card_in_hand",
    "is_dragon_on_battlefield",
    "legal_hand_dragon_refs",
    "legal_stack_spell_refs",
    "qualifies_for_dragon_bonus",
)
