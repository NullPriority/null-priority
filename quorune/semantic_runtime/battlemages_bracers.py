"""Semantic runtime for Battlemage's Bracers equipped nonmana activation copying.

Oracle text (C21, oracle_id=bd56225e-8c80-4328-9ca0-0fff4969573d):
    Equipped creature has haste.
    Whenever an ability of equipped creature is activated, if it isn't a mana
    ability, you may pay {1}. If you do, copy that ability. You may choose new
    targets for the copy.
    Equip {2}

Rules modeled (CR 113.8, 115.7d, 118.12, 301.5a, 602.2, 603.2, 603.4, 605.1a,
608.2d, 702.6a, 702.10a, 707.10, 707.10a, 707.10c):
- Sibling static ability ("Equipped creature has haste.") and Equip {2} remain
  exact native IR nodes.
- Only triggers when an activated ability of the *equipped creature* is put on
  the stack and that ability is NOT a mana ability (CR 605.1a).
- Unequipped Equipment, Equipment attached to a non-creature permanent, or an
  Equipment/creature sacrificed as part of activating the ability do not trigger
  (CR 603.2, CR 301.5a).
- Trigger controller is always the Equipment's controller (multiplayer safe).
- On resolution, the Equipment's controller may pay {1} generic mana (CR 118.12,
  CR 608.2d). Declining or being unable to pay leaves the mana pool and stack
  unchanged.
- Paying {1} spends {1} generic mana deterministically and puts one copy of the
  activated ability on the stack preserving source object, semantic key, modes,
  X value, and announced context, controlled by the Equipment's controller
  (CR 707.10a).
- If the copied ability has targets, the controller may choose new targets or
  retain the original targets (CR 707.10c). Untargeted abilities copy cleanly
  without a target prompt.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from ..characteristic_evaluation import type_parts
from ..entity_models import CardInstance, Event, StackItem
from .context import SemanticNodeError
from .semantic_runtime_helpers_01 import (
    shared_ensure_stats_list_789c30e6 as _ensure_stats_list,
    shared_log_event_94dfe0c7 as _log_event,
    shared_resolve_state_87928090 as _resolve_state,
)
from .semantic_runtime_helpers_02 import (
    shared_card_by_ref_fb1de3e9 as _card_by_ref,
    shared_card_type_line_e0a3a392 as _card_type_line,
)

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

BATTLEMAGES_BRACERS_NAME = "Battlemage's Bracers"
BATTLEMAGES_BRACERS_ORACLE_ID = "bd56225e-8c80-4328-9ca0-0fff4969573d"
BATTLEMAGES_BRACERS_TEMPLATE_ID = "battlemages-bracers-paid-equipped-activation-copy-v1"
BATTLEMAGES_BRACERS_OP = "battlemages_bracers_copy_equipped_activation"
BATTLEMAGES_BRACERS_PAYMENT_OP = "battlemages_bracers_pay_one_to_copy"
BATTLEMAGES_BRACERS_RETARGET_OP = "battlemages_bracers_choose_copy_targets"
BATTLEMAGES_BRACERS_HANDLER_ID = "choice.equipment_activation_copy.battlemages_bracers.v1"
BATTLEMAGES_BRACERS_PAYMENT_HANDLER_ID = (
    "choice.equipment_activation_copy.battlemages_bracers_payment.v1"
)
BATTLEMAGES_BRACERS_RETARGET_HANDLER_ID = (
    "choice.equipment_activation_copy.battlemages_bracers_retarget.v1"
)
BATTLEMAGES_BRACERS_CAPABILITY = "equipment.battlemages_bracers.paid_copy_nonmana_activation"
BATTLEMAGES_BRACERS_EVENT = "equipment_activation_copy.battlemages_bracers.resolved"
BATTLEMAGES_BRACERS_STATS_KEY = "battlemages_bracers_copy_records"
BATTLEMAGES_BRACERS_GENERIC_COST = 1
BATTLEMAGES_BRACERS_PAYMENT_COST: dict[str, int] = {
    "GENERIC": BATTLEMAGES_BRACERS_GENERIC_COST,
    "W": 0,
    "U": 0,
    "B": 0,
    "R": 0,
    "G": 0,
    "C": 0,
}
_MANA_SPEND_ORDER: tuple[str, ...] = ("C", "W", "U", "B", "R", "G")

BATTLEMAGES_BRACERS_OPS: frozenset[str] = frozenset(
    {
        BATTLEMAGES_BRACERS_OP,
        BATTLEMAGES_BRACERS_PAYMENT_OP,
        BATTLEMAGES_BRACERS_RETARGET_OP,
    }
)


# ---------------------------------------------------------------------------
# Intent
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class BattlemagesBracersCopyIntent:
    """Typed resolution intent for one Battlemage's Bracers trigger."""

    controller: str
    source_ref: str
    original_stack_ref: str
    paid: bool
    new_targets: tuple[str, ...] | None = None
    had_targets: bool = False
    original_controller: str = ""
    source_object_id: str = ""
    semantic_key: str = ""
    label: str = ""
    modes: tuple[str, ...] = ()
    x_value: int | None = None
    original_targets: tuple[str, ...] = ()
    original_context: tuple[tuple[str, Any], ...] = ()
    cost_amount: int = BATTLEMAGES_BRACERS_GENERIC_COST


BATTLEMAGES_BRACERS_INTENT_TYPES: tuple[type[Any], ...] = (
    BattlemagesBracersCopyIntent,
)


# ---------------------------------------------------------------------------
# Internal helpers (no quorune.model import, no card-identity dispatch)
# ---------------------------------------------------------------------------


def _stack_list(state: Any) -> list[Any]:
    stack = getattr(state, "stack", None)
    if isinstance(stack, list):
        return stack
    raise SemanticNodeError(f"{BATTLEMAGES_BRACERS_NAME}: game state has no mutable stack list")


def _cards_map(state: Any) -> Mapping[str, Any]:
    cards = getattr(state, "cards", None)
    return cards if isinstance(cards, Mapping) else {}


def _player_state(state: Any, seat: str) -> Any | None:
    players = getattr(state, "players", None)
    if isinstance(players, Mapping):
        return players.get(seat)
    return None


def _active_seats(host_or_query: Any, state: Any) -> tuple[str, ...]:
    direct = getattr(host_or_query, "active_seats", None)
    if direct is not None:
        return tuple(str(seat) for seat in direct)
    players = getattr(state, "players", None)
    if isinstance(players, Mapping):
        return tuple(
            str(seat)
            for seat, pstate in players.items()
            if bool(getattr(pstate, "in_game", True))
        )
    return ()


def _mana_pool(pstate: Any) -> dict[str, int]:
    pool = getattr(pstate, "mana_pool", None)
    if isinstance(pool, dict):
        return pool
    raise SemanticNodeError(f"{BATTLEMAGES_BRACERS_NAME}: player state has no mana_pool dict")


def _object_by_id_or_ref(state: Any, identifier: str) -> Any | None:
    if not identifier:
        return None
    cards = _cards_map(state)
    direct = cards.get(identifier)
    if direct is not None:
        return direct
    for card in cards.values():
        if getattr(card, "ref", None) == identifier or getattr(card, "object_id", None) == identifier:
            return card
    return None


def _effective_types_and_subtypes(host_or_query: Any, card: Any) -> tuple[set[str], set[str]]:
    if card is None:
        return set(), set()
    tl = _card_type_line(host_or_query, card)
    if not tl:
        return set(), set()
    card_types, subtypes, _supertypes = type_parts(tl)
    return set(card_types), set(subtypes)


def _announced_context(context: Mapping[str, Any] | None) -> dict[str, Any]:
    if not isinstance(context, Mapping):
        return {}
    copied: dict[str, Any] = {}
    for key, value in context.items():
        if str(key).startswith("_"):
            continue
        if isinstance(value, Mapping):
            copied[str(key)] = dict(value)
        elif isinstance(value, (list, tuple)):
            copied[str(key)] = list(value)
        else:
            copied[str(key)] = value
    return copied


def _next_copy_stack_id(state: Any, original_stack_id: str) -> tuple[str, str]:
    existing_ids = {str(getattr(item, "stack_id", "") or "") for item in _stack_list(state)}
    existing_refs = {str(getattr(item, "ref", "") or "") for item in _stack_list(state)}
    ordinal = 1
    while True:
        candidate_id = f"{original_stack_id}:copy:{ordinal}"
        candidate_ref = f"stack:{candidate_id}"
        if candidate_id not in existing_ids and candidate_ref not in existing_refs:
            return candidate_id, candidate_ref
        ordinal += 1


def _find_stack_item(state: Any, stack_ref: str) -> StackItem | None:
    if not stack_ref:
        return None
    for item in _stack_list(state):
        if getattr(item, "ref", None) == stack_ref or getattr(item, "stack_id", None) == stack_ref:
            return item
    return None


def _public_snapshot(item: StackItem) -> dict[str, Any]:
    ctx = _announced_context(getattr(item, "context", None))
    return {
        "ref": str(getattr(item, "ref", "") or ""),
        "stack_id": str(getattr(item, "stack_id", "") or ""),
        "controller": str(getattr(item, "controller", "") or ""),
        "source_object_id": str(getattr(item, "source_object_id", "") or ""),
        "semantic_key": str(getattr(item, "semantic_key", "") or ""),
        "label": str(getattr(item, "label", "") or ""),
        "modes": [str(m) for m in (getattr(item, "modes", ()) or ())],
        "x_value": getattr(item, "x_value", None),
        "targets": [str(t) for t in (getattr(item, "targets", ()) or ())],
        "context": ctx,
    }


def snapshot_stack_item(item: StackItem) -> dict[str, Any]:
    """Return a JSON-safe public snapshot of an activated ability on the stack."""
    return _public_snapshot(item)


# ---------------------------------------------------------------------------
# Public rules predicates & mana helpers
# ---------------------------------------------------------------------------


def total_generic_mana_available(host_or_query: Any, seat: str) -> int:
    """Return total mana available to ``seat`` to pay a generic cost."""
    state = _resolve_state(host_or_query)
    if state is None:
        return 0
    pstate = _player_state(state, seat)
    if pstate is None:
        return 0
    pool = getattr(pstate, "mana_pool", None)
    if not isinstance(pool, Mapping):
        return 0
    return sum(max(0, int(amount)) for amount in pool.values() if isinstance(amount, int) and not isinstance(amount, bool))


def is_generic_mana_payable(
    host_or_query: Any,
    seat: str,
    amount: int = BATTLEMAGES_BRACERS_GENERIC_COST,
) -> bool:
    """Return ``True`` when ``seat`` can pay ``amount`` generic mana."""
    if type(amount) is not int or amount < 0:
        return False
    return total_generic_mana_available(host_or_query, seat) >= amount


def spend_generic_mana(
    pstate: Any,
    amount: int = BATTLEMAGES_BRACERS_GENERIC_COST,
) -> dict[str, int]:
    """Deterministically spend ``amount`` generic mana from ``pstate.mana_pool``.

    Spends colorless mana first, then W, U, B, R, G (plus any other positive
    key in sorted order). Raises ``SemanticNodeError`` if insufficient mana.
    """
    if type(amount) is not int or amount < 0:
        raise SemanticNodeError(f"{BATTLEMAGES_BRACERS_NAME}: generic mana cost must be a nonnegative int")
    pool = _mana_pool(pstate)
    available = sum(
        v for v in pool.values() if type(v) is int and v > 0
    )
    if available < amount:
        raise SemanticNodeError(
            f"{BATTLEMAGES_BRACERS_NAME}: insufficient mana to pay {{{amount}}} (have {available})"
        )
    remaining = amount
    spent: dict[str, int] = {}
    ordered_keys = list(_MANA_SPEND_ORDER) + sorted(k for k in pool if k not in _MANA_SPEND_ORDER)
    for key in ordered_keys:
        if remaining <= 0:
            break
        have = pool.get(key, 0)
        if type(have) is not int or have <= 0:
            continue
        take = min(have, remaining)
        pool[key] = have - take
        spent[key] = take
        remaining -= take
    if remaining != 0:
        raise SemanticNodeError(f"{BATTLEMAGES_BRACERS_NAME}: failed to settle generic mana cost {{{amount}}}")
    return spent


def can_trigger_battlemages_bracers(
    host_or_query: Any,
    equipment: CardInstance | str,
    activation_item: StackItem,
    *,
    is_mana_ability: bool = False,
) -> bool:
    """Return ``True`` iff ``equipment`` triggers on ``activation_item``.

    Enforces:
    - ``activation_item.kind == "activated_ability"``
    - ``is_mana_ability`` is ``False`` (CR 605.1a) and item context does not mark it as a mana ability
    - ``equipment`` is on the battlefield, not phased out, and has subtype ``equipment``
    - ``equipment.attached_to`` equals ``activation_item.source_object_id`` (and matches
      ``source_logical_object_id`` when recorded on the activation context)
    - the equipped object is currently on the battlefield, not phased out, and has type ``creature``
    """
    if is_mana_ability:
        return False
    if getattr(activation_item, "kind", None) != "activated_ability":
        return False
    item_ctx = getattr(activation_item, "context", None)
    if isinstance(item_ctx, Mapping) and bool(item_ctx.get("is_mana_ability", False)):
        return False

    state = _resolve_state(host_or_query)
    if state is None:
        return False
    equip_card = (
        _card_by_ref(host_or_query, equipment) or _object_by_id_or_ref(state, equipment)
        if isinstance(equipment, str)
        else equipment
    )
    if equip_card is None:
        return False
    if str(getattr(equip_card, "zone", "") or "") != "battlefield":
        return False
    if bool(getattr(equip_card, "phased_out", False)):
        return False

    _eq_types, eq_subtypes = _effective_types_and_subtypes(host_or_query, equip_card)
    if "equipment" not in eq_subtypes:
        return False

    attached_to = getattr(equip_card, "attached_to", None)
    source_object_id = str(getattr(activation_item, "source_object_id", "") or "")
    if not attached_to or not source_object_id or str(attached_to) != source_object_id:
        return False

    creature = _object_by_id_or_ref(state, source_object_id)
    if creature is None:
        return False
    if str(getattr(creature, "zone", "") or "") != "battlefield":
        return False
    if bool(getattr(creature, "phased_out", False)):
        return False

    if isinstance(item_ctx, Mapping) and item_ctx.get("source_logical_object_id"):
        expected_logical = str(item_ctx["source_logical_object_id"])
        actual_logical = str(getattr(creature, "logical_object_id", "") or "")
        if actual_logical and actual_logical != expected_logical:
            return False

    cr_types, _cr_subtypes = _effective_types_and_subtypes(host_or_query, creature)
    if "creature" not in cr_types:
        return False
    return True


def trigger_controller_for_equipment(host_or_query: Any, equipment: CardInstance | str) -> str:
    """Return the controller seat of the Equipment (CR 603.3a)."""
    state = _resolve_state(host_or_query)
    if state is None:
        return ""
    equip_card = (
        _card_by_ref(host_or_query, equipment) or _object_by_id_or_ref(state, equipment)
        if isinstance(equipment, str)
        else equipment
    )
    if equip_card is None:
        return ""
    return str(getattr(equip_card, "controller", "") or getattr(equip_card, "owner", "") or "")


def copy_activated_ability_item(
    state: Any,
    *,
    original: StackItem | None,
    controller: str,
    source_ref: str,
    new_targets: Sequence[str] | None,
    fallback_snapshot: Mapping[str, Any] | None = None,
) -> StackItem:
    """Construct the copied ``StackItem`` per CR 707.10 / 707.10a / 707.10c."""
    if original is not None:
        base_ref = str(original.ref)
        base_id = str(original.stack_id)
        source_object_id = str(original.source_object_id)
        semantic_key = str(original.semantic_key)
        label = str(original.label)
        modes = [str(m) for m in (original.modes or ())]
        x_value = original.x_value
        original_targets = [str(t) for t in (original.targets or ())]
        ctx = _announced_context(original.context)
    elif fallback_snapshot is not None:
        base_ref = str(fallback_snapshot.get("ref") or "")
        base_id = str(fallback_snapshot.get("stack_id") or base_ref.replace("stack:", ""))
        source_object_id = str(fallback_snapshot.get("source_object_id") or "")
        semantic_key = str(fallback_snapshot.get("semantic_key") or "")
        label = str(fallback_snapshot.get("label") or "")
        modes = [str(m) for m in (fallback_snapshot.get("modes") or ())]
        x_value = fallback_snapshot.get("x_value")
        original_targets = [str(t) for t in (fallback_snapshot.get("targets") or ())]
        ctx = _announced_context(fallback_snapshot.get("context"))
    else:
        raise SemanticNodeError(f"{BATTLEMAGES_BRACERS_NAME}: original activation snapshot is missing")

    if not base_id or not source_object_id or not semantic_key:
        raise SemanticNodeError(f"{BATTLEMAGES_BRACERS_NAME}: original activation is missing required identity fields")

    if new_targets is None:
        chosen_targets = list(original_targets)
    else:
        chosen_targets = [str(t) for t in new_targets]

    copy_id, copy_ref = _next_copy_stack_id(state, base_id)
    ctx["is_copy"] = True
    ctx["was_cast"] = False
    ctx["copied_from_stack"] = base_ref
    ctx["copied_by_source_ref"] = source_ref
    ctx["retargeted"] = chosen_targets != original_targets

    return StackItem(
        stack_id=copy_id,
        ref=copy_ref,
        kind="activated_ability",
        controller=controller,
        label=f"Copy of {label}" if label else f"Copy of {base_ref}",
        card_object_id=None,
        source_object_id=source_object_id,
        semantic_key=semantic_key,
        targets=chosen_targets,
        modes=modes,
        x_value=x_value,
        context=ctx,
    )


def _record_event_and_stats(
    sink: Any,
    pstate: Any,
    controller: str,
    summary: str,
    details: dict[str, Any],
) -> None:
    _ensure_stats_list(pstate, BATTLEMAGES_BRACERS_STATS_KEY).append(dict(details))
    _log_event(sink, controller, BATTLEMAGES_BRACERS_EVENT, summary, details)


def execute_battlemages_bracers_intent(
    sink: Any,
    intent: BattlemagesBracersCopyIntent,
) -> tuple[str, dict[str, Any]]:
    """Apply a ``BattlemagesBracersCopyIntent`` deterministically and privacy-safely."""
    state = _resolve_state(sink)
    if state is None:
        raise SemanticNodeError(f"{BATTLEMAGES_BRACERS_NAME}: missing game state")
    active = _active_seats(sink, state)
    if intent.controller not in active:
        raise SemanticNodeError(
            f"{BATTLEMAGES_BRACERS_NAME}: controller {intent.controller!r} is not an active seat"
        )
    pstate = _player_state(state, intent.controller)
    if pstate is None:
        raise SemanticNodeError(f"{BATTLEMAGES_BRACERS_NAME}: unknown controller {intent.controller!r}")

    if not intent.paid:
        details: dict[str, Any] = {
            "controller": intent.controller,
            "source_ref": intent.source_ref,
            "original_stack_ref": intent.original_stack_ref,
            "paid": False,
            "copied": False,
            "copy_stack_ref": "",
            "mana_spent": {},
            "targets": [],
            "retargeted": False,
            "reason": "payment_declined",
        }
        _record_event_and_stats(
            sink,
            pstate,
            intent.controller,
            f"{intent.controller} declined to pay {{{intent.cost_amount}}} for {BATTLEMAGES_BRACERS_NAME}.",
            details,
        )
        return intent.controller, details

    original = _find_stack_item(state, intent.original_stack_ref)
    fallback = None
    if original is None:
        if not intent.source_object_id or not intent.semantic_key:
            raise SemanticNodeError(
                f"{BATTLEMAGES_BRACERS_NAME}: original stack item {intent.original_stack_ref!r} not found"
            )
        fallback = {
            "ref": intent.original_stack_ref,
            "stack_id": intent.original_stack_ref.removeprefix("stack:"),
            "controller": intent.original_controller,
            "source_object_id": intent.source_object_id,
            "semantic_key": intent.semantic_key,
            "label": intent.label,
            "modes": list(intent.modes),
            "x_value": intent.x_value,
            "targets": list(intent.original_targets),
            "context": dict(intent.original_context),
        }

    # Check affordability before committing mana or mutating the stack.
    if not is_generic_mana_payable(sink, intent.controller, intent.cost_amount):
        raise SemanticNodeError(
            f"{BATTLEMAGES_BRACERS_NAME}: controller {intent.controller!r} cannot pay {{{intent.cost_amount}}}"
        )

    base_targets = tuple(original.targets) if original is not None else intent.original_targets
    if intent.had_targets and intent.new_targets is not None:
        if len(intent.new_targets) != len(base_targets):
            raise SemanticNodeError(
                f"{BATTLEMAGES_BRACERS_NAME}: copy requires {len(base_targets)} target(s), got {len(intent.new_targets)}"
            )
    elif not intent.had_targets and intent.new_targets:
        raise SemanticNodeError(
            f"{BATTLEMAGES_BRACERS_NAME}: cannot assign targets to an untargeted ability copy"
        )

    mana_spent = spend_generic_mana(pstate, intent.cost_amount)
    copy_item = copy_activated_ability_item(
        state,
        original=original,
        controller=intent.controller,
        source_ref=intent.source_ref,
        new_targets=intent.new_targets if intent.had_targets else None,
        fallback_snapshot=fallback,
    )
    _stack_list(state).append(copy_item)

    chosen_targets = list(copy_item.targets)
    details = {
        "controller": intent.controller,
        "source_ref": intent.source_ref,
        "original_stack_ref": intent.original_stack_ref,
        "paid": True,
        "copied": True,
        "copy_stack_ref": copy_item.ref,
        "mana_spent": mana_spent,
        "targets": chosen_targets,
        "retargeted": bool(copy_item.context.get("retargeted", False)),
        "modes": list(copy_item.modes),
        "x_value": copy_item.x_value,
        "reason": "paid_and_copied",
    }
    # Public event details omit any private zone info (hands/libraries).
    _record_event_and_stats(
        sink,
        pstate,
        intent.controller,
        f"{intent.controller} paid {{{intent.cost_amount}}} and copied {intent.original_stack_ref} as {copy_item.ref}.",
        details,
    )
    return intent.controller, details


def execute_battlemages_bracers_op(
    sink: Any,
    item: StackItem,
    effect: Mapping[str, Any],
) -> tuple[str, dict[str, Any]]:
    """Direct execution entry point for a resolved effect mapping."""
    controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
    if controller == "$controller":
        controller = str(getattr(item, "controller", "") or "")
    source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
    original_ref = str(effect.get("original_stack_ref") or "")
    paid = bool(effect.get("paid", False))
    raw_targets = effect.get("new_targets")
    new_targets = None if raw_targets is None else tuple(str(t) for t in raw_targets)
    snap = effect.get("original_snapshot")
    snap_map = snap if isinstance(snap, Mapping) else {}
    orig_targets = tuple(str(t) for t in (snap_map.get("targets") or ()))
    intent = BattlemagesBracersCopyIntent(
        controller=controller,
        source_ref=source_ref,
        original_stack_ref=original_ref or str(snap_map.get("ref") or ""),
        paid=paid,
        new_targets=new_targets,
        had_targets=bool(orig_targets or effect.get("had_targets", False)),
        original_controller=str(snap_map.get("controller") or ""),
        source_object_id=str(snap_map.get("source_object_id") or ""),
        semantic_key=str(snap_map.get("semantic_key") or ""),
        label=str(snap_map.get("label") or ""),
        modes=tuple(str(m) for m in (snap_map.get("modes") or ())),
        x_value=snap_map.get("x_value"),
        original_targets=orig_targets,
        original_context=tuple(_announced_context(snap_map.get("context")).items()),
        cost_amount=int(effect.get("cost_amount", BATTLEMAGES_BRACERS_GENERIC_COST)),
    )
    return execute_battlemages_bracers_intent(sink, intent)


__all__ = [
    "BATTLEMAGES_BRACERS_CAPABILITY",
    "BATTLEMAGES_BRACERS_EVENT",
    "BATTLEMAGES_BRACERS_GENERIC_COST",
    "BATTLEMAGES_BRACERS_HANDLER_ID",
    "BATTLEMAGES_BRACERS_INTENT_TYPES",
    "BATTLEMAGES_BRACERS_NAME",
    "BATTLEMAGES_BRACERS_OP",
    "BATTLEMAGES_BRACERS_OPS",
    "BATTLEMAGES_BRACERS_ORACLE_ID",
    "BATTLEMAGES_BRACERS_PAYMENT_COST",
    "BATTLEMAGES_BRACERS_PAYMENT_HANDLER_ID",
    "BATTLEMAGES_BRACERS_PAYMENT_OP",
    "BATTLEMAGES_BRACERS_RETARGET_HANDLER_ID",
    "BATTLEMAGES_BRACERS_RETARGET_OP",
    "BATTLEMAGES_BRACERS_STATS_KEY",
    "BATTLEMAGES_BRACERS_TEMPLATE_ID",
    "BattlemagesBracersCopyIntent",
    "can_trigger_battlemages_bracers",
    "copy_activated_ability_item",
    "execute_battlemages_bracers_intent",
    "execute_battlemages_bracers_op",
    "is_generic_mana_payable",
    "snapshot_stack_item",
    "spend_generic_mana",
    "total_generic_mana_available",
    "trigger_controller_for_equipment",
]
