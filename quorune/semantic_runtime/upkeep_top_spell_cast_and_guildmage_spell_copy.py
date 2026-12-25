"""Semantic runtime handlers for Galvanoth (upkeep look at top library card and
optionally cast instant/sorcery without paying its mana cost) and Izzet
Guildmage (copy target instant or sorcery spell you control with mana value 2 or
less, optionally choosing new targets).
"""
from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Any, Mapping, Sequence

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError
from .semantic_runtime_helpers_01 import (
    shared_card_record_for_1d70c5ca as _card_record_for,
    shared_ensure_stats_list_789c30e6 as _ensure_stats_list,
    shared_log_event_94dfe0c7 as _log_event,
    shared_resolve_state_87928090 as _resolve_state,
)
from .zone_move_intent import remove_from_all_player_zones as _remove_from_all_zones
from .semantic_runtime_helpers_02 import (
    shared_card_by_ref_fb1de3e9 as _card_by_ref,
    shared_card_type_line_e0a3a392 as _card_type_line,
)
from .semantic_runtime_helpers_03 import shared_bind_controller_source_fields as _bind_source_fields


def _get_player_state(state: Any, seat: str) -> Any | None:
    players = getattr(state, "players", None)
    if isinstance(players, Mapping):
        return players.get(seat)
    return None


def _top_library_refs(host_or_query: Any, controller: str, count: int) -> tuple[str, ...]:
    if count <= 0:
        return ()
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    pstate = players.get(controller)
    if pstate is None:
        return ()
    zones = getattr(pstate, "zones", None) or {}
    library = zones.get("library") or []
    cards = getattr(state, "cards", None) or {}
    take = min(count, len(library))
    if take <= 0:
        return ()
    top_oids = list(reversed(library[-take:]))
    refs: list[str] = []
    for oid in top_oids:
        card = cards.get(oid)
        if card is not None:
            refs.append(str(getattr(card, "ref", oid)))
    return tuple(refs)

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

GALVANOTH_NAME = "Galvanoth"
GALVANOTH_ORACLE_ID = "0b4fa1ba-9597-4db1-a77c-975ed839f57f"
GALVANOTH_TEMPLATE_ID = "galvanoth-upkeep-look-top-cast-instant-sorcery-v1"
GALVANOTH_OP = "galvanoth_upkeep_look_top_cast_instant_sorcery"
GALVANOTH_HANDLER_ID = "choice.upkeep_top_spell_cast.galvanoth.v1"
GALVANOTH_CAPABILITY = "trigger.upkeep.look_top_library_cast_instant_or_sorcery_free"
GALVANOTH_EVENT = "upkeep_top_spell_cast.galvanoth.resolved"
GALVANOTH_STATS_KEY = "galvanoth_upkeep_cast_records"

IZZET_GUILDMAGE_NAME = "Izzet Guildmage"
IZZET_GUILDMAGE_ORACLE_ID = "34778e85-cd02-40c8-855c-4f4529aa458b"
IZZET_GUILDMAGE_INSTANT_TEMPLATE_ID = "izzet-guildmage-copy-instant-mv-le-2-v1"
IZZET_GUILDMAGE_SORCERY_TEMPLATE_ID = "izzet-guildmage-copy-sorcery-mv-le-2-v1"
IZZET_GUILDMAGE_OP = "izzet_guildmage_copy_instant_or_sorcery"
IZZET_GUILDMAGE_HANDLER_ID = "choice.guildmage_spell_copy.izzet_guildmage.v1"
IZZET_GUILDMAGE_CAPABILITY = "activated.stack.copy_controlled_instant_or_sorcery_mv_le_2"
IZZET_GUILDMAGE_EVENT = "guildmage_spell_copy.izzet_guildmage.resolved"
IZZET_GUILDMAGE_STATS_KEY = "izzet_guildmage_copy_records"
IZZET_GUILDMAGE_MAX_MANA_VALUE = 2
IZZET_GUILDMAGE_ALLOWED_TYPES: frozenset[str] = frozenset({"instant", "sorcery"})

UPKEEP_TOP_SPELL_CAST_AND_GUILDMAGE_SPELL_COPY_OPS: frozenset[str] = frozenset(
    {
        GALVANOTH_OP,
        IZZET_GUILDMAGE_OP,
    }
)

_MANA_SYMBOL_RE = re.compile(r"\{([^}]+)\}")
_MANDATORY_ADDITIONAL_COST_RE = re.compile(
    r"as an additional cost to cast this spell,\s*([^.\n]+)",
    re.IGNORECASE,
)


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class GalvanothUpkeepTopSpellIntent:
    """Intent for Galvanoth's upkeep trigger: optionally look privately at the
    top card of the controller's library and optionally cast it without paying
    its mana cost if it is an instant or sorcery card.
    """

    controller: str
    source_ref: str
    looked: bool = False
    top_card_ref: str = ""
    cast_spell: bool = False
    targets: tuple[str, ...] = ()
    x_value: int = 0
    additional_costs_paid: tuple[str, ...] = ()


@dataclass(frozen=True)
class IzzetGuildmageCopySpellIntent:
    """Intent for Izzet Guildmage's activated abilities: copy target instant or
    sorcery spell you control with mana value 2 or less (counting X on the
    stack), optionally choosing new targets for the copy.
    """

    controller: str
    source_ref: str
    required_spell_type: str
    target_stack_ref: str = ""
    max_mana_value: int = IZZET_GUILDMAGE_MAX_MANA_VALUE
    new_targets: tuple[str, ...] | None = None
    had_target: bool = False


UPKEEP_TOP_SPELL_CAST_AND_GUILDMAGE_SPELL_COPY_INTENT_TYPES: tuple[type[Any], ...] = (
    GalvanothUpkeepTopSpellIntent,
    IzzetGuildmageCopySpellIntent,
)


# ---------------------------------------------------------------------------
# Shared classification, mana value, and zone helpers
# ---------------------------------------------------------------------------


def _card_name(host_or_query: Any, card: Any) -> str:
    if card is None:
        return ""
    val = getattr(card, "printed_name", None) or getattr(card, "name", None)
    if val:
        return str(val)
    rec = _card_record_for(host_or_query, card)
    if rec is not None:
        rec_name = getattr(rec, "name", None)
        if isinstance(rec_name, str) and rec_name.strip():
            return rec_name.strip()
    return str(getattr(card, "ref", "") or getattr(card, "object_id", "") or "")


def _card_mana_cost(host_or_query: Any, card: Any) -> str:
    if card is None:
        return ""
    mc = getattr(card, "mana_cost", None)
    if isinstance(mc, str) and mc:
        return mc
    rec = _card_record_for(host_or_query, card)
    mc = getattr(rec, "mana_cost", None) if rec is not None else None
    if isinstance(mc, str) and mc:
        return mc
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        mc = ann.get("mana_cost")
        if isinstance(mc, str) and mc:
            return mc
    return ""


def _card_oracle_text(host_or_query: Any, card: Any) -> str:
    if card is None:
        return ""
    direct = getattr(card, "oracle_text", None)
    if direct:
        return str(direct)
    rec = _card_record_for(host_or_query, card)
    if rec is not None and getattr(rec, "oracle_text", None):
        return str(rec.oracle_text)
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping) and ann.get("oracle_text"):
        return str(ann["oracle_text"])
    return ""


def _card_types_normalized(host_or_query: Any, card: Any) -> frozenset[str]:
    if card is None:
        return frozenset()
    tl = _card_type_line(host_or_query, card)
    if not tl:
        rec = _card_record_for(host_or_query, card)
        tl = str(getattr(rec, "type_line", "") or "") if rec is not None else ""
    if not tl:
        ann = getattr(card, "annotations", None)
        if isinstance(ann, Mapping):
            tl = str(ann.get("type_line") or "")
    if not tl:
        return frozenset()
    return frozenset(str(t).casefold() for t in type_parts(tl)[0] if str(t))


def is_instant_or_sorcery_card(host_or_query: Any, card: Any) -> bool:
    """Return True if ``card`` has type Instant or Sorcery."""
    types = _card_types_normalized(host_or_query, card)
    return bool(types & IZZET_GUILDMAGE_ALLOWED_TYPES)


def mana_cost_x_count(mana_cost: str) -> int:
    """Return the number of ``{X}`` symbols in ``mana_cost``."""
    if not mana_cost:
        return 0
    return sum(1 for sym in _MANA_SYMBOL_RE.findall(mana_cost) if sym.upper() == "X")


def card_has_x_in_mana_cost(host_or_query: Any, card: Any) -> bool:
    return mana_cost_x_count(_card_mana_cost(host_or_query, card)) > 0


def card_mandatory_additional_costs(host_or_query: Any, card: Any) -> tuple[str, ...]:
    """Return mandatory additional costs required to cast ``card``."""
    if card is None:
        return ()
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping) and ann.get("mandatory_additional_costs"):
        raw = ann["mandatory_additional_costs"]
        if isinstance(raw, (list, tuple)):
            return tuple(str(x) for x in raw if str(x))
        return (str(raw),)
    oracle = _card_oracle_text(host_or_query, card)
    if not oracle:
        return ()
    return tuple(m.group(1).strip() for m in _MANDATORY_ADDITIONAL_COST_RE.finditer(oracle))


def top_library_card(host_or_query: Any, controller: str) -> Any | None:
    """Return the top ``CardInstance`` of ``controller``'s library without moving it."""
    refs = _top_library_refs(host_or_query, controller, 1)
    if not refs:
        return None
    return _card_by_ref(host_or_query, refs[0])


def _card_for_stack_item(host_or_query: Any, item: Any) -> Any | None:
    state = _resolve_state(host_or_query)
    if state is None or item is None:
        return None
    cards = getattr(state, "cards", None) or {}
    coid = getattr(item, "card_object_id", None)
    if coid and isinstance(cards, Mapping) and coid in cards:
        return cards[coid]
    soid = getattr(item, "source_object_id", None)
    if soid and isinstance(cards, Mapping) and soid in cards:
        return cards[soid]
    if coid:
        return _card_by_ref(host_or_query, str(coid))
    return None


def _stack_item_mana_cost(host_or_query: Any, item: Any) -> str:
    ctx = getattr(item, "context", None)
    if isinstance(ctx, Mapping) and ctx.get("mana_cost"):
        return str(ctx["mana_cost"])
    card = _card_for_stack_item(host_or_query, item)
    return _card_mana_cost(host_or_query, card)


def _mana_value_from_cost_string(mana_cost: str) -> int:
    total = 0
    for sym in _MANA_SYMBOL_RE.findall(mana_cost or ""):
        token = sym.upper()
        if token == "X":
            continue
        if token.isdigit():
            total += int(token)
        elif "/" in token:
            parts = token.split("/")
            nums = [int(p) for p in parts if p.isdigit()]
            total += max(nums) if nums else 1
        else:
            total += 1
    return total


def _stack_item_x_value(item: Any) -> int:
    ctx = getattr(item, "context", None)
    if isinstance(ctx, Mapping):
        raw = ctx.get("x_value", ctx.get("chosen_x", 0))
        if isinstance(raw, int) and not isinstance(raw, bool) and raw >= 0:
            return raw
    return 0


def spell_mana_value(host_or_query: Any, item: Any) -> int:
    """Compute a spell's mana value while on the stack, including the chosen
    value for any ``{X}`` symbols in its mana cost (CR 202.3e).
    """
    if item is None:
        return 0
    ctx = getattr(item, "context", None)
    base_mv: int | None = None
    if isinstance(ctx, Mapping) and isinstance(ctx.get("mana_value"), int) and not isinstance(ctx.get("mana_value"), bool):
        base_mv = int(ctx["mana_value"])
    mana_cost = _stack_item_mana_cost(host_or_query, item)
    x_count = mana_cost_x_count(mana_cost)
    if base_mv is None:
        card = _card_for_stack_item(host_or_query, item)
        if card is not None:
            rec = _card_record_for(host_or_query, card)
            raw_mv = getattr(rec, "mana_value", None) if rec is not None else None
            if isinstance(raw_mv, (int, float)) and not isinstance(raw_mv, bool):
                base_mv = int(raw_mv)
    if base_mv is None:
        base_mv = _mana_value_from_cost_string(mana_cost)
    x_val = _stack_item_x_value(item)
    if x_count > 0:
        return base_mv + x_count * x_val
    # Support synthetic context specifying explicit x_value even without mana_cost
    if isinstance(ctx, Mapping) and ctx.get("has_x_in_cost") and x_val > 0:
        return base_mv + x_val
    return base_mv


def stack_item_types(host_or_query: Any, item: Any) -> frozenset[str]:
    if item is None:
        return frozenset()
    ctx = getattr(item, "context", None)
    if isinstance(ctx, Mapping):
        if ctx.get("card_types"):
            return frozenset(str(t).casefold() for t in ctx["card_types"] if t)
        if ctx.get("type_line"):
            types, _sub, _sup = type_parts(str(ctx["type_line"]))
            return frozenset(str(t).casefold() for t in types if t)
    card = _card_for_stack_item(host_or_query, item)
    return _card_types_normalized(host_or_query, card)


def find_stack_item_by_ref(host_or_query: Any, stack_ref: str) -> Any | None:
    if not stack_ref:
        return None
    state = _resolve_state(host_or_query)
    if state is None:
        return None
    for item in getattr(state, "stack", None) or ():
        if str(getattr(item, "ref", "") or "") == stack_ref or str(getattr(item, "stack_id", "") or "") == stack_ref:
            return item
    return None


def is_legal_copy_target_spell(
    host_or_query: Any,
    item: Any,
    controller: str,
    required_spell_type: str,
    max_mana_value: int = IZZET_GUILDMAGE_MAX_MANA_VALUE,
) -> bool:
    """Return True if ``item`` is an instant/sorcery spell on the stack
    controlled by ``controller`` matching ``required_spell_type`` with mana
    value <= ``max_mana_value`` (counting X).
    """
    if item is None:
        return False
    if str(getattr(item, "kind", "") or "") != "spell":
        return False
    if str(getattr(item, "controller", "") or "") != controller:
        return False
    req = str(required_spell_type or "").casefold()
    if req not in IZZET_GUILDMAGE_ALLOWED_TYPES:
        return False
    if req not in stack_item_types(host_or_query, item):
        return False
    return spell_mana_value(host_or_query, item) <= max_mana_value


def legal_copy_target_stack_refs(
    host_or_query: Any,
    controller: str,
    required_spell_type: str,
    max_mana_value: int = IZZET_GUILDMAGE_MAX_MANA_VALUE,
) -> tuple[str, ...]:
    """Return refs of all legal stack spell targets for Izzet Guildmage."""
    state = _resolve_state(host_or_query)
    if state is None:
        return ()
    refs: list[str] = []
    for item in getattr(state, "stack", None) or ():
        if is_legal_copy_target_spell(
            host_or_query, item, controller, required_spell_type, max_mana_value
        ):
            ref = str(getattr(item, "ref", "") or getattr(item, "stack_id", "") or "")
            if ref and ref not in refs:
                refs.append(ref)
    return tuple(refs)


def _next_stack_id(state: Any, prefix: str) -> str:
    seq = getattr(state, "next_stack_id", None)
    if isinstance(seq, int) and not isinstance(seq, bool):
        state.next_stack_id = seq + 1
        return f"{prefix}:{seq}"
    existing = len(getattr(state, "stack", None) or ()) + 1
    return f"{prefix}:{existing}"


def _make_stack_item(
    *,
    stack_id: str,
    ref: str,
    controller: str,
    label: str,
    card_object_id: str | None,
    source_object_id: str | None,
    targets: tuple[str, ...],
    context: Mapping[str, Any],
) -> Any:
    try:
        from ..entity_models import StackItem
    except Exception:
        StackItem = None
    if StackItem is not None:
        return StackItem(
            stack_id=stack_id,
            ref=ref,
            kind="spell",
            controller=controller,
            label=label,
            card_object_id=card_object_id,
            source_object_id=source_object_id,
            targets=targets,
            context=dict(context),
            mana_spent_counts=None,
        )
    @dataclass
    class _FallbackStackItem:
        stack_id: str
        ref: str
        kind: str
        controller: str
        label: str
        card_object_id: str | None
        source_object_id: str | None
        targets: tuple[str, ...]
        context: dict[str, Any]
        mana_spent_counts: Any = None
    return _FallbackStackItem(
        stack_id=stack_id,
        ref=ref,
        kind="spell",
        controller=controller,
        label=label,
        card_object_id=card_object_id,
        source_object_id=source_object_id,
        targets=targets,
        context=dict(context),
        mana_spent_counts=None,
    )


def _stack_list(state: Any) -> list[Any]:
    stack = getattr(state, "stack", None)
    if isinstance(stack, list):
        return stack
    if isinstance(stack, tuple):
        new_stack = list(stack)
        state.stack = new_stack
        return new_stack
    new_stack = []
    state.stack = new_stack
    return new_stack


# ---------------------------------------------------------------------------
# Intent execution
# ---------------------------------------------------------------------------


def _execute_galvanoth(sink: Any, intent: GalvanothUpkeepTopSpellIntent) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    if state is None:
        raise SemanticNodeError(f"{GALVANOTH_NAME}: missing game state")
    pstate = _get_player_state(state, intent.controller)
    if pstate is None:
        raise SemanticNodeError(f"{GALVANOTH_NAME}: unknown controller {intent.controller!r}")

    details: dict[str, Any] = {
        "controller": intent.controller,
        "source_ref": intent.source_ref,
        "looked": bool(intent.looked),
        "top_card_ref": intent.top_card_ref,
        "cast_spell": False,
        "revealed": False,
        "x_value": int(intent.x_value),
        "additional_costs_paid": list(intent.additional_costs_paid),
        "targets": list(intent.targets),
        "stack_ref": "",
    }

    if not intent.looked:
        details["reason"] = "declined_to_look"
    else:
        top_card = top_library_card(sink, intent.controller)
        if top_card is None:
            details["reason"] = "library_empty"
            details["top_card_ref"] = ""
        else:
            top_ref = str(getattr(top_card, "ref", "") or getattr(top_card, "object_id", "") or "")
            if intent.top_card_ref and intent.top_card_ref != top_ref:
                raise SemanticNodeError(
                    f"{GALVANOTH_NAME}: top card changed from {intent.top_card_ref!r} to {top_ref!r}"
                )
            details["top_card_ref"] = top_ref
            if not is_instant_or_sorcery_card(sink, top_card):
                # Ruling 2011-06-01: remains on top of library, not revealed.
                details["reason"] = "not_instant_or_sorcery"
                details["revealed"] = False
            elif not intent.cast_spell:
                # Controller looked and declined to cast; stays on top unrevealed.
                details["reason"] = "declined_to_cast"
                details["revealed"] = False
            else:
                # Ruling 2011-06-01: X in mana cost must be 0.
                if card_has_x_in_mana_cost(sink, top_card) and intent.x_value != 0:
                    raise SemanticNodeError(
                        f"{GALVANOTH_NAME}: X must be 0 when casting without paying mana cost"
                    )
                # Ruling 2011-06-01: mandatory additional costs must be paid.
                mandatory = card_mandatory_additional_costs(sink, top_card)
                paid_set = set(intent.additional_costs_paid)
                missing = [c for c in mandatory if c not in paid_set]
                if missing:
                    raise SemanticNodeError(
                        f"{GALVANOTH_NAME}: mandatory additional cost(s) not paid: {missing!r}"
                    )
                oid = str(getattr(top_card, "object_id", "") or top_ref)
                _remove_from_all_zones(state, oid)
                if hasattr(top_card, "zone"):
                    top_card.zone = "stack"
                stack_id = _next_stack_id(state, "galvanoth_spell")
                stack_ref = f"stack:{stack_id}"
                ctx: dict[str, Any] = {
                    "cast_without_paying_mana_cost": True,
                    "alternative_cost_paid": "without_paying_mana_cost",
                    "x_value": 0 if card_has_x_in_mana_cost(sink, top_card) else int(intent.x_value),
                    "additional_costs_paid": list(intent.additional_costs_paid),
                    "cast_from_zone": "library",
                    "source_ref": intent.source_ref,
                    "type_line": _card_type_line(sink, top_card),
                    "mana_cost": _card_mana_cost(sink, top_card),
                    "is_copy": False,
                    "was_cast": True,
                }
                item = _make_stack_item(
                    stack_id=stack_id,
                    ref=stack_ref,
                    controller=intent.controller,
                    label=_card_name(sink, top_card) or top_ref,
                    card_object_id=oid,
                    source_object_id=oid,
                    targets=tuple(intent.targets),
                    context=ctx,
                )
                _stack_list(state).append(item)
                details["cast_spell"] = True
                details["revealed"] = True
                details["stack_ref"] = stack_ref
                details["reason"] = "cast_without_paying_mana_cost"

    _ensure_stats_list(pstate, GALVANOTH_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        GALVANOTH_EVENT,
        f"{GALVANOTH_NAME}: {details['reason']}",
        details,
    )
    return intent.controller, details


def _build_copy_context(original_ctx: Mapping[str, Any], source_ref: str) -> dict[str, Any]:
    """Copy spell characteristics according to CR 707.10 and Izzet Guildmage rulings:
    - Preserve modes, damage divisions, counter distributions, X value, and paid
      additional/alternative costs.
    - Mark ``is_copy=True`` and ``was_cast=False`` (not cast; cast triggers do not fire).
    - Do not copy resolution-time choices; mark ``resolution_choices_pending=True``.
    """
    copied: dict[str, Any] = {}
    for key in (
        "card_types",
        "type_line",
        "mana_cost",
        "mana_value",
        "x_value",
        "chosen_x",
        "has_x_in_cost",
        "modes",
        "chosen_modes",
        "damage_division",
        "counter_distribution",
        "additional_costs_paid",
        "alternative_cost_paid",
        "kicker_paid",
    ):
        if key in original_ctx:
            val = original_ctx[key]
            copied[key] = list(val) if isinstance(val, list) else dict(val) if isinstance(val, dict) else val
    copied["is_copy"] = True
    copied["was_cast"] = False
    copied["copied_by_source_ref"] = source_ref
    copied["resolution_choices_pending"] = True
    return copied


def _execute_izzet_guildmage(
    sink: Any,
    intent: IzzetGuildmageCopySpellIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    if state is None:
        raise SemanticNodeError(f"{IZZET_GUILDMAGE_NAME}: missing game state")
    pstate = _get_player_state(state, intent.controller)
    if pstate is None:
        raise SemanticNodeError(f"{IZZET_GUILDMAGE_NAME}: unknown controller {intent.controller!r}")

    req_type = str(intent.required_spell_type or "").casefold()
    if req_type not in IZZET_GUILDMAGE_ALLOWED_TYPES:
        raise SemanticNodeError(
            f"{IZZET_GUILDMAGE_NAME}: invalid required_spell_type {intent.required_spell_type!r}"
        )

    details: dict[str, Any] = {
        "controller": intent.controller,
        "source_ref": intent.source_ref,
        "required_spell_type": req_type,
        "target_stack_ref": intent.target_stack_ref,
        "max_mana_value": int(intent.max_mana_value),
        "copied": False,
        "copy_stack_ref": "",
        "targets": [],
        "is_copy": True,
        "was_cast": False,
    }

    target_item = find_stack_item_by_ref(sink, intent.target_stack_ref)
    if not intent.target_stack_ref or target_item is None:
        details["reason"] = "fizzled_target_left_stack" if intent.had_target else "no_target"
    elif not is_legal_copy_target_spell(
        sink, target_item, intent.controller, req_type, int(intent.max_mana_value)
    ):
        details["reason"] = "fizzled_illegal_target"
    else:
        orig_targets = tuple(str(t) for t in (getattr(target_item, "targets", None) or ()))
        if intent.new_targets is not None:
            chosen_targets = tuple(str(t) for t in intent.new_targets)
            if len(chosen_targets) != len(orig_targets):
                raise SemanticNodeError(
                    f"{IZZET_GUILDMAGE_NAME}: expected {len(orig_targets)} targets for copy, got {len(chosen_targets)}"
                )
        else:
            chosen_targets = orig_targets
        orig_ctx = getattr(target_item, "context", None)
        copy_ctx = _build_copy_context(
            orig_ctx if isinstance(orig_ctx, Mapping) else {},
            intent.source_ref,
        )
        copy_ctx["copied_from_stack_ref"] = str(
            getattr(target_item, "ref", "") or getattr(target_item, "stack_id", "") or ""
        )
        stack_id = _next_stack_id(state, f"guildmage_copy_{req_type}")
        copy_ref = f"stack:{stack_id}"
        copy_item = _make_stack_item(
            stack_id=stack_id,
            ref=copy_ref,
            controller=intent.controller,
            label=f"Copy of {getattr(target_item, 'label', '') or intent.target_stack_ref}",
            card_object_id=getattr(target_item, "card_object_id", None),
            source_object_id=getattr(target_item, "source_object_id", None),
            targets=chosen_targets,
            context=copy_ctx,
        )
        # Push onto top of stack so the copy resolves before the original.
        _stack_list(state).append(copy_item)
        details["copied"] = True
        details["copy_stack_ref"] = copy_ref
        details["targets"] = list(chosen_targets)
        details["modes"] = list(copy_ctx.get("modes", copy_ctx.get("chosen_modes", ())))
        details["additional_costs_paid"] = list(copy_ctx.get("additional_costs_paid", ()))
        details["reason"] = "spell_copied"

    _ensure_stats_list(pstate, IZZET_GUILDMAGE_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        IZZET_GUILDMAGE_EVENT,
        f"{IZZET_GUILDMAGE_NAME}: {details['reason']}",
        details,
    )
    return intent.controller, details


def execute_upkeep_top_spell_cast_and_guildmage_spell_copy_intent(
    sink: Any,
    intent: Any,
) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, GalvanothUpkeepTopSpellIntent):
        return _execute_galvanoth(sink, intent)
    if isinstance(intent, IzzetGuildmageCopySpellIntent):
        return _execute_izzet_guildmage(sink, intent)
    raise TypeError(
        "Unsupported upkeep_top_spell_cast_and_guildmage_spell_copy intent: "
        f"{type(intent).__name__}"
    )


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------


def bind_upkeep_top_spell_cast_and_guildmage_spell_copy_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in UPKEEP_TOP_SPELL_CAST_AND_GUILDMAGE_SPELL_COPY_OPS:
        return None
    controller, source_ref, bound = _bind_source_fields(item, raw_effect, op)

    item_ctx = getattr(item, "context", None)
    if op == GALVANOTH_OP:
        if isinstance(item_ctx, Mapping):
            for key in (
                "looked",
                "cast_spell",
                "targets",
                "x_value",
                "additional_costs_paid",
            ):
                if key not in bound and key in item_ctx:
                    bound[key] = item_ctx[key]
    elif op == IZZET_GUILDMAGE_OP:
        if isinstance(item_ctx, Mapping):
            for key in (
                "required_spell_type",
                "max_mana_value",
                "target_stack_ref",
                "new_targets",
                "legal_new_targets",
                "had_target",
            ):
                if key not in bound and key in item_ctx:
                    bound[key] = item_ctx[key]
        if "target_stack_ref" not in bound:
            item_targets = getattr(item, "targets", None) or ()
            if item_targets:
                bound["target_stack_ref"] = str(item_targets[0])
                bound.setdefault("had_target", True)
        if "required_spell_type" not in bound:
            bound["required_spell_type"] = "instant"
        if "max_mana_value" not in bound:
            bound["max_mana_value"] = IZZET_GUILDMAGE_MAX_MANA_VALUE
    return bound


__all__: Sequence[str] = (
    "GALVANOTH_CAPABILITY",
    "GALVANOTH_EVENT",
    "GALVANOTH_HANDLER_ID",
    "GALVANOTH_NAME",
    "GALVANOTH_OP",
    "GALVANOTH_ORACLE_ID",
    "GALVANOTH_STATS_KEY",
    "GALVANOTH_TEMPLATE_ID",
    "GalvanothUpkeepTopSpellIntent",
    "IZZET_GUILDMAGE_ALLOWED_TYPES",
    "IZZET_GUILDMAGE_CAPABILITY",
    "IZZET_GUILDMAGE_EVENT",
    "IZZET_GUILDMAGE_HANDLER_ID",
    "IZZET_GUILDMAGE_INSTANT_TEMPLATE_ID",
    "IZZET_GUILDMAGE_MAX_MANA_VALUE",
    "IZZET_GUILDMAGE_NAME",
    "IZZET_GUILDMAGE_OP",
    "IZZET_GUILDMAGE_ORACLE_ID",
    "IZZET_GUILDMAGE_SORCERY_TEMPLATE_ID",
    "IZZET_GUILDMAGE_STATS_KEY",
    "IzzetGuildmageCopySpellIntent",
    "UPKEEP_TOP_SPELL_CAST_AND_GUILDMAGE_SPELL_COPY_INTENT_TYPES",
    "UPKEEP_TOP_SPELL_CAST_AND_GUILDMAGE_SPELL_COPY_OPS",
    "bind_upkeep_top_spell_cast_and_guildmage_spell_copy_effect",
    "card_has_x_in_mana_cost",
    "card_mandatory_additional_costs",
    "execute_upkeep_top_spell_cast_and_guildmage_spell_copy_intent",
    "find_stack_item_by_ref",
    "is_instant_or_sorcery_card",
    "is_legal_copy_target_spell",
    "legal_copy_target_stack_refs",
    "mana_cost_x_count",
    "spell_mana_value",
    "stack_item_types",
    "top_library_card",
)
