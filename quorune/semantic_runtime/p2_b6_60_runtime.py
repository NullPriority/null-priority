"""Stage B runtime handlers, intents, and stack binders for P2 Batch 6
``p2-sb-300`` (``p2-b6-60``).

Cards covered:
1. Scrap Welder (Creature — Goblin Artificer)
   - ``{T}, Sacrifice an artifact with mana value X: Return target artifact card
     with mana value less than X from your graveyard to the battlefield. It gains
     haste until end of turn.``

2. Soul Transfer (Sorcery)
   - ``Choose one. If you control an artifact and an enchantment as you cast
     this spell, you may choose both instead.
     • Exile target creature or planeswalker.
     • Return target creature or planeswalker card from your graveyard to your
       hand.``
"""

from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

SCRAP_WELDER_NAME = "Scrap Welder"
SCRAP_WELDER_TEMPLATE_ID = "p2-b6-60-scrap-welder-v1"
SCRAP_WELDER_OP = "p2_b6_60_scrap_welder"
SCRAP_WELDER_TARGET_OP = "p2_b6_60_scrap_welder_target"
SCRAP_WELDER_HANDLER_ID = "choice.p2_b6_60.scrap_welder.v1"
SCRAP_WELDER_TARGET_HANDLER_ID = "choice.p2_b6_60.scrap_welder_target.v1"
SCRAP_WELDER_CAPABILITY = "activated.scrap_welder.sac_artifact_reanimate_lesser_haste"
SCRAP_WELDER_EVENT = "p2.b6_60.scrap_welder.resolved"
SCRAP_WELDER_HASTE_ANNOTATION = "p2_b6_60_scrap_welder_haste"
SCRAP_WELDER_STATS_KEY = "p2_b6_60_scrap_welder_records"

SOUL_TRANSFER_NAME = "Soul Transfer"
SOUL_TRANSFER_TEMPLATE_ID = "p2-b6-60-soul-transfer-v1"
SOUL_TRANSFER_OP = "p2_b6_60_soul_transfer"
SOUL_TRANSFER_EXILE_TARGET_OP = "p2_b6_60_soul_transfer_exile_target"
SOUL_TRANSFER_RETURN_TARGET_OP = "p2_b6_60_soul_transfer_return_target"
SOUL_TRANSFER_HANDLER_ID = "choice.p2_b6_60.soul_transfer.v1"
SOUL_TRANSFER_EXILE_TARGET_HANDLER_ID = "choice.p2_b6_60.soul_transfer_exile_target.v1"
SOUL_TRANSFER_RETURN_TARGET_HANDLER_ID = "choice.p2_b6_60.soul_transfer_return_target.v1"
SOUL_TRANSFER_CAPABILITY = (
    "spell.soul_transfer.modal_exile_or_regrow_both_if_artifact_enchantment"
)
SOUL_TRANSFER_EVENT = "p2.b6_60.soul_transfer.resolved"
SOUL_TRANSFER_STATS_KEY = "p2_b6_60_soul_transfer_records"

SOUL_TRANSFER_MODE_EXILE = "exile"
SOUL_TRANSFER_MODE_RETURN = "return"
SOUL_TRANSFER_MODE_BOTH = "both"

P2_B6_60_OPS: frozenset[str] = frozenset(
    {
        SCRAP_WELDER_OP,
        SCRAP_WELDER_TARGET_OP,
        SOUL_TRANSFER_OP,
        SOUL_TRANSFER_EXILE_TARGET_OP,
        SOUL_TRANSFER_RETURN_TARGET_OP,
    }
)

_MANA_SYMBOL_RE = re.compile(r"\{([^}]+)\}")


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


def _ensure_stats_list(pstate: Any, key: str) -> list[dict[str, Any]]:
    stats = getattr(pstate, "stats", None)
    if not isinstance(stats, dict):
        stats = {}
        pstate.stats = stats
    existing = stats.get(key)
    if not isinstance(existing, list):
        existing = []
        stats[key] = existing
    return existing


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


def _card_db(host_or_query: Any) -> Any | None:
    card_db = getattr(host_or_query, "card_db", None)
    if card_db is None:
        engine = getattr(host_or_query, "engine", None)
        card_db = getattr(engine, "card_db", None)
    return card_db


def _card_record(host_or_query: Any, card: Any) -> Any | None:
    db = _card_db(host_or_query)
    if db is None:
        return None
    oracle_id = getattr(card, "oracle_id", None)
    if oracle_id:
        lookup_oid = getattr(db, "by_oracle_id", None)
        if callable(lookup_oid):
            try:
                rec = lookup_oid(oracle_id)
                if rec is not None:
                    return rec
            except Exception:
                pass
    name = getattr(card, "printed_name", None) or getattr(card, "name", None)
    if name:
        lookup_name = getattr(db, "lookup", None)
        if callable(lookup_name):
            try:
                return lookup_name(name)
            except Exception:
                pass
    return None


def _card_type_line(host_or_query: Any, card: Any) -> str:
    rec = _card_record(host_or_query, card)
    if rec is not None:
        tl = getattr(rec, "type_line", None)
        if isinstance(tl, str) and tl:
            return tl
    tl = getattr(card, "type_line", None)
    if isinstance(tl, str) and tl:
        return tl
    return ""


def _card_types(host_or_query: Any, card: Any) -> tuple[set[str], set[str], set[str]]:
    types, subtypes, supertypes = type_parts(_card_type_line(host_or_query, card))
    return set(types), set(subtypes), set(supertypes)


def _is_artifact(host_or_query: Any, card: Any) -> bool:
    types, _, _ = _card_types(host_or_query, card)
    return "artifact" in types


def _is_enchantment(host_or_query: Any, card: Any) -> bool:
    types, _, _ = _card_types(host_or_query, card)
    return "enchantment" in types


def _is_creature_or_planeswalker(host_or_query: Any, card: Any) -> bool:
    types, _, _ = _card_types(host_or_query, card)
    return "creature" in types or "planeswalker" in types


def _mana_value_from_cost(mana_cost: str | None) -> int:
    if not mana_cost:
        return 0
    total = 0
    for symbol in _MANA_SYMBOL_RE.findall(mana_cost):
        sym = symbol.strip().upper()
        if not sym or sym in ("X", "Y", "Z"):
            continue
        if sym.isdigit():
            total += int(sym)
        elif "/" in sym:
            parts = sym.split("/")
            nums = [int(p) for p in parts if p.isdigit()]
            total += max(nums) if nums else 1
        else:
            total += 1
    return total


def _card_mana_value(host_or_query: Any, card: Any) -> int:
    """Compute a card's mana value (CR 202.3) using card DB or mana cost."""
    rec = _card_record(host_or_query, card)
    if rec is not None:
        mv = getattr(rec, "mana_value", None)
        if isinstance(mv, (int, float)) and not isinstance(mv, bool):
            return int(mv)
        cmc = getattr(rec, "cmc", None)
        if isinstance(cmc, (int, float)) and not isinstance(cmc, bool):
            return int(cmc)
        mc = getattr(rec, "mana_cost", None)
        if isinstance(mc, str):
            return _mana_value_from_cost(mc)
    mc = getattr(card, "mana_cost", None)
    if isinstance(mc, str):
        return _mana_value_from_cost(mc)
    return 0


def _card_by_ref(host_or_query: Any, ref: str) -> Any | None:
    if not ref:
        return None
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    for card in cards.values():
        if str(getattr(card, "ref", "")) == ref:
            return card
    return None


def _card_by_object_id(host_or_query: Any, object_id: str) -> Any | None:
    if not object_id:
        return None
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    return cards.get(object_id)


def _move_card(
    sink: Any,
    object_id: str,
    destination: str,
    *,
    controller: str | None = None,
    exiling_controller: str | None = None,
) -> None:
    """Move a card using ZoneTransitionOwner when available, else sink/state fallback."""
    if callable(getattr(sink, "active_seats", None)):
        from ..zone_transitions import ZoneTransitionOwner

        owner = ZoneTransitionOwner(sink)
        kwargs: dict[str, Any] = {}
        if controller is not None and destination == "battlefield":
            kwargs["controller"] = controller
        if exiling_controller is not None and destination == "exile":
            kwargs["exiling_controller"] = exiling_controller
        owner.move_card(object_id, destination, **kwargs)
        return

    move_fn = getattr(sink, "move_card", None)
    if callable(move_fn):
        kwargs = {}
        if controller is not None and destination == "battlefield":
            kwargs["controller"] = controller
        move_fn(object_id, destination, **kwargs)
        return

    state = _resolve_state(sink)
    card = state.cards.get(object_id)
    if card is None:
        raise SemanticNodeError(f"Card {object_id!r} not found in state")
    old_zone = card.zone
    old_owner = card.owner
    old_controller = card.controller
    # Remove from old zone list
    for seat in (old_controller, old_owner):
        pstate = state.players.get(seat)
        if pstate is not None and old_zone in pstate.zones:
            zlist = pstate.zones[old_zone]
            if object_id in zlist:
                zlist.remove(object_id)
                break
    # Place into destination zone
    target_seat = controller if (destination == "battlefield" and controller) else old_owner
    dest_pstate = state.players[target_seat]
    dest_list = dest_pstate.zones.setdefault(destination, [])
    if object_id not in dest_list:
        dest_list.append(object_id)
    card.zone = destination
    if destination == "battlefield":
        card.controller = target_seat
    elif destination in ("graveyard", "hand", "exile"):
        card.controller = old_owner


# ---------------------------------------------------------------------------
# Scrap Welder query helpers
# ---------------------------------------------------------------------------

def legal_scrap_welder_sacrifice_artifacts(
    host_or_query: Any,
    controller: str,
) -> list[Any]:
    """Return battlefield artifacts controlled by ``controller``."""
    state = _resolve_state(host_or_query)
    result: list[Any] = []
    for card in (getattr(state, "cards", None) or {}).values():
        if (
            getattr(card, "zone", None) == "battlefield"
            and getattr(card, "controller", None) == controller
            and _is_artifact(host_or_query, card)
        ):
            result.append(card)
    return result


def legal_scrap_welder_graveyard_targets(
    host_or_query: Any,
    controller: str,
    max_exclusive_mv: int,
) -> list[Any]:
    """Return artifact cards in ``controller``'s graveyard with MV < ``max_exclusive_mv``."""
    state = _resolve_state(host_or_query)
    result: list[Any] = []
    for card in (getattr(state, "cards", None) or {}).values():
        if (
            getattr(card, "zone", None) == "graveyard"
            and getattr(card, "owner", None) == controller
            and _is_artifact(host_or_query, card)
            and _card_mana_value(host_or_query, card) < max_exclusive_mv
        ):
            result.append(card)
    return result


def legal_scrap_welder_sacrifice_refs(
    host_or_query: Any,
    controller: str,
) -> tuple[str, ...]:
    """Return refs of artifacts controller can sacrifice that have a strictly lesser GY artifact."""
    refs: list[str] = []
    for card in legal_scrap_welder_sacrifice_artifacts(host_or_query, controller):
        mv = _card_mana_value(host_or_query, card)
        if legal_scrap_welder_graveyard_targets(host_or_query, controller, mv):
            refs.append(str(card.ref))
    return tuple(refs)


def legal_scrap_welder_target_refs(
    host_or_query: Any,
    controller: str,
    max_exclusive_mv: int,
) -> tuple[str, ...]:
    return tuple(
        str(card.ref)
        for card in legal_scrap_welder_graveyard_targets(
            host_or_query, controller, max_exclusive_mv
        )
    )


def has_scrap_welder_haste(state: Any, card: Any) -> bool:
    """Return True if Scrap Welder's haste grant is active on ``card`` this turn."""
    annotations = getattr(card, "annotations", None)
    if not isinstance(annotations, Mapping):
        return False
    grant = annotations.get(SCRAP_WELDER_HASTE_ANNOTATION)
    if not isinstance(grant, Mapping):
        return False
    return (
        grant.get("granted_keyword") == "haste"
        and grant.get("turn_sequence") == _current_turn_sequence(state)
    )


# ---------------------------------------------------------------------------
# Soul Transfer query helpers
# ---------------------------------------------------------------------------

def controls_artifact_and_enchantment(host_or_query: Any, controller: str) -> bool:
    """Return True if ``controller`` controls both an artifact and an enchantment."""
    state = _resolve_state(host_or_query)
    has_artifact = False
    has_enchantment = False
    for card in (getattr(state, "cards", None) or {}).values():
        if (
            getattr(card, "zone", None) == "battlefield"
            and getattr(card, "controller", None) == controller
        ):
            if _is_artifact(host_or_query, card):
                has_artifact = True
            if _is_enchantment(host_or_query, card):
                has_enchantment = True
            if has_artifact and has_enchantment:
                return True
    return False


def legal_soul_transfer_exile_refs(host_or_query: Any) -> tuple[str, ...]:
    """Return refs of creatures or planeswalkers on the battlefield."""
    state = _resolve_state(host_or_query)
    refs: list[str] = []
    for card in (getattr(state, "cards", None) or {}).values():
        if getattr(card, "zone", None) == "battlefield" and _is_creature_or_planeswalker(
            host_or_query, card
        ):
            refs.append(str(card.ref))
    return tuple(refs)


def legal_soul_transfer_return_refs(
    host_or_query: Any,
    controller: str,
) -> tuple[str, ...]:
    """Return refs of creature or planeswalker cards in ``controller``'s graveyard."""
    state = _resolve_state(host_or_query)
    refs: list[str] = []
    for card in (getattr(state, "cards", None) or {}).values():
        if (
            getattr(card, "zone", None) == "graveyard"
            and getattr(card, "owner", None) == controller
            and _is_creature_or_planeswalker(host_or_query, card)
        ):
            refs.append(str(card.ref))
    return tuple(refs)


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class ScrapWelderSacrificeAndReturnIntent:
    actor: str
    source_ref: str
    source_object_id: str
    sacrifice_object_id: str
    sacrifice_ref: str
    sacrificed_mana_value: int
    target_object_id: str
    target_ref: str
    stack_ref: str = ""


@dataclass(frozen=True)
class SoulTransferIntent:
    actor: str
    source_ref: str
    source_object_id: str
    modes: tuple[str, ...]
    exile_target_object_id: str = ""
    exile_target_ref: str = ""
    return_target_object_id: str = ""
    return_target_ref: str = ""
    unlocked_both: bool = False
    stack_ref: str = ""


P2_B6_60_INTENT_TYPES: tuple[type, ...] = (
    ScrapWelderSacrificeAndReturnIntent,
    SoulTransferIntent,
)


# ---------------------------------------------------------------------------
# Intent execution
# ---------------------------------------------------------------------------

def _execute_scrap_welder_intent(
    sink: Any,
    intent: ScrapWelderSacrificeAndReturnIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    turn_seq = _current_turn_sequence(state)

    sac_card = _card_by_object_id(sink, intent.sacrifice_object_id)
    if sac_card is None:
        raise SemanticNodeError(
            f"Scrap Welder sacrifice artifact {intent.sacrifice_object_id!r} not found"
        )
    if sac_card.zone != "battlefield" or sac_card.controller != intent.actor:
        raise SemanticNodeError(
            f"Scrap Welder sacrifice artifact {intent.sacrifice_ref!r} is not on the battlefield under {intent.actor!r}"
        )
    if not _is_artifact(sink, sac_card):
        raise SemanticNodeError(
            f"Scrap Welder sacrifice {intent.sacrifice_ref!r} is not an artifact"
        )
    sacrificed_mv = _card_mana_value(sink, sac_card)
    _move_card(sink, sac_card.object_id, "graveyard")

    returned_oid = ""
    returned_ref = ""
    returned_mv = 0
    if intent.target_object_id:
        tgt_card = _card_by_object_id(sink, intent.target_object_id)
        if (
            tgt_card is not None
            and tgt_card.zone == "graveyard"
            and tgt_card.owner == intent.actor
            and _is_artifact(sink, tgt_card)
            and _card_mana_value(sink, tgt_card) < sacrificed_mv
        ):
            returned_mv = _card_mana_value(sink, tgt_card)
            _move_card(sink, tgt_card.object_id, "battlefield", controller=intent.actor)
            annotations = getattr(tgt_card, "annotations", None)
            if not isinstance(annotations, dict):
                annotations = {}
                tgt_card.annotations = annotations
            annotations[SCRAP_WELDER_HASTE_ANNOTATION] = {
                "granted_keyword": "haste",
                "expires": "end_of_turn",
                "turn_sequence": turn_seq,
                "source_object_id": intent.source_object_id,
            }
            returned_oid = tgt_card.object_id
            returned_ref = str(tgt_card.ref)

    record = {
        "turn_sequence": turn_seq,
        "source_object_id": intent.source_object_id,
        "source_ref": intent.source_ref,
        "sacrificed_object_id": intent.sacrifice_object_id,
        "sacrificed_ref": intent.sacrifice_ref,
        "sacrificed_mana_value": sacrificed_mv,
        "returned_object_id": returned_oid,
        "returned_ref": returned_ref,
        "returned_mana_value": returned_mv,
        "haste_until_eot": bool(returned_oid),
    }
    pstate = state.players.get(intent.actor)
    if pstate is not None:
        _ensure_stats_list(pstate, SCRAP_WELDER_STATS_KEY).append(record)

    _log_event(
        sink,
        intent.actor,
        SCRAP_WELDER_EVENT,
        f"Scrap Welder sacrificed artifact (MV {sacrificed_mv}) and returned {returned_ref or 'nothing'} with haste.",
        record,
    )
    return intent.actor, record


def _execute_soul_transfer_intent(
    sink: Any,
    intent: SoulTransferIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    turn_seq = _current_turn_sequence(state)

    exiled_oid = ""
    exiled_ref = ""
    if SOUL_TRANSFER_MODE_EXILE in intent.modes and intent.exile_target_object_id:
        ex_card = _card_by_object_id(sink, intent.exile_target_object_id)
        if (
            ex_card is not None
            and ex_card.zone == "battlefield"
            and _is_creature_or_planeswalker(sink, ex_card)
        ):
            _move_card(
                sink,
                ex_card.object_id,
                "exile",
                exiling_controller=intent.actor,
            )
            exiled_oid = ex_card.object_id
            exiled_ref = str(ex_card.ref)

    returned_oid = ""
    returned_ref = ""
    if SOUL_TRANSFER_MODE_RETURN in intent.modes and intent.return_target_object_id:
        ret_card = _card_by_object_id(sink, intent.return_target_object_id)
        if (
            ret_card is not None
            and ret_card.zone == "graveyard"
            and ret_card.owner == intent.actor
            and _is_creature_or_planeswalker(sink, ret_card)
        ):
            _move_card(sink, ret_card.object_id, "hand")
            returned_oid = ret_card.object_id
            returned_ref = str(ret_card.ref)

    record = {
        "turn_sequence": turn_seq,
        "source_object_id": intent.source_object_id,
        "source_ref": intent.source_ref,
        "modes": list(intent.modes),
        "unlocked_both": intent.unlocked_both,
        "exiled_object_id": exiled_oid,
        "exiled_ref": exiled_ref,
        "returned_object_id": returned_oid,
        "returned_ref": returned_ref,
    }
    pstate = state.players.get(intent.actor)
    if pstate is not None:
        _ensure_stats_list(pstate, SOUL_TRANSFER_STATS_KEY).append(record)

    _log_event(
        sink,
        intent.actor,
        SOUL_TRANSFER_EVENT,
        f"Soul Transfer resolved modes={list(intent.modes)}.",
        record,
    )
    return intent.actor, record


def execute_p2_b6_60_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, ScrapWelderSacrificeAndReturnIntent):
        return _execute_scrap_welder_intent(sink, intent)
    if isinstance(intent, SoulTransferIntent):
        return _execute_soul_transfer_intent(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b6_60 intent type: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------

def bind_p2_b6_60_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B6_60_OPS:
        return None
    controller = str(
        raw_effect.get("controller") or getattr(item, "controller", "") or ""
    )
    source_ref = str(
        raw_effect.get("source_ref") or getattr(item, "ref", "") or ""
    )
    source_object_id = str(
        raw_effect.get("source_object_id")
        or getattr(item, "source_object_id", "")
        or ""
    )
    bound = dict(raw_effect)
    bound["controller"] = controller
    bound["source_ref"] = source_ref
    bound["source_object_id"] = source_object_id
    return bound
