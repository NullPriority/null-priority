"""Stage B runtime handlers, intents, and stack binders for P2 Batch 5
``p2-sb-195`` (``p2-b5-15``).

Cards covered:
1. Cruel Alliance (``6897f9e0-f654-4c0a-9fda-2ad4e264bf9a``)
   - ``Teamwork 2 (As an additional cost to cast this spell, you may tap any
     number of creatures you control with total power 2 or more.)``
   - ``Exile target creature with mana value 3 or less. If this spell was cast
     using teamwork, instead exile target creature and you gain 3 life.``

2. Doomfall (``ba2c2a65-256a-46db-bf2b-b02b7d114a42``)
   - ``Choose one —``
     - ``Target opponent exiles a creature they control.``
     - ``Target opponent reveals their hand. You choose a nonland card from it.
       Exile that card.``
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Mapping

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError

if TYPE_CHECKING:
    from ..rules.casting.additional_tap_costs import TeamworkDeclaration

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

CRUEL_ALLIANCE_ORACLE_ID = "6897f9e0-f654-4c0a-9fda-2ad4e264bf9a"
CRUEL_ALLIANCE_NAME = "Cruel Alliance"
CRUEL_ALLIANCE_TEAMWORK_CAPABILITY = "casting.teamwork.tap_creatures_total_power"
CRUEL_ALLIANCE_TEAMWORK_TEMPLATE_ID = "p2-b5-15-cruel-alliance-teamwork-v1"
CRUEL_ALLIANCE_TEAMWORK_OP = "p2_b5_15_cruel_alliance_teamwork"
CRUEL_ALLIANCE_TEAMWORK_HANDLER_ID = "choice.p2_b5_15.cruel_alliance_teamwork.v1"
CRUEL_ALLIANCE_TEAMWORK_EVENT = "p2.b5_15.cruel_alliance.teamwork_declared"
CRUEL_ALLIANCE_TEAMWORK_THRESHOLD = 2

CRUEL_ALLIANCE_CAPABILITY = "spell.cruel_alliance.exile_creature_teamwork_upgrade"
CRUEL_ALLIANCE_TEMPLATE_ID = "p2-b5-15-cruel-alliance-v1"
CRUEL_ALLIANCE_OP = "p2_b5_15_cruel_alliance"
CRUEL_ALLIANCE_HANDLER_ID = "choice.p2_b5_15.cruel_alliance.v1"
CRUEL_ALLIANCE_EVENT = "p2.b5_15.cruel_alliance.resolved"
CRUEL_ALLIANCE_MAX_MV_BASE = 3
CRUEL_ALLIANCE_LIFE_GAIN = 3

DOOMFALL_ORACLE_ID = "ba2c2a65-256a-46db-bf2b-b02b7d114a42"
DOOMFALL_NAME = "Doomfall"
DOOMFALL_CAPABILITY = "spell.doomfall.modal_exile_creature_or_hand_nonland"
DOOMFALL_TEMPLATE_ID = "p2-b5-15-doomfall-v1"
DOOMFALL_OP = "p2_b5_15_doomfall"
DOOMFALL_HANDLER_ID = "choice.p2_b5_15.doomfall.v1"
DOOMFALL_MODE_EVENT = "p2.b5_15.doomfall.mode_chosen"

DOOMFALL_MODE_EXILE_CREATURE = "exile_creature"
DOOMFALL_MODE_EXILE_HAND_NONLAND = "exile_hand_nonland"
DOOMFALL_MODES: tuple[str, ...] = (
    DOOMFALL_MODE_EXILE_CREATURE,
    DOOMFALL_MODE_EXILE_HAND_NONLAND,
)

DOOMFALL_EXILE_CREATURE_OP = "p2_b5_15_doomfall_exile_creature"
DOOMFALL_EXILE_CREATURE_HANDLER_ID = "choice.p2_b5_15.doomfall_exile_creature.v1"
DOOMFALL_EXILE_CREATURE_EVENT = "p2.b5_15.doomfall.creature_exiled"

DOOMFALL_EXILE_HAND_CARD_OP = "p2_b5_15_doomfall_exile_hand_card"
DOOMFALL_EXILE_HAND_CARD_HANDLER_ID = "choice.p2_b5_15.doomfall_exile_hand_card.v1"
DOOMFALL_EXILE_HAND_CARD_EVENT = "p2.b5_15.doomfall.hand_card_exiled"
DOOMFALL_REVEAL_EVENT = "p2.b5_15.doomfall.hand_revealed"

P2_B5_15_ORACLE_IDS: dict[str, str] = {
    CRUEL_ALLIANCE_NAME: CRUEL_ALLIANCE_ORACLE_ID,
    DOOMFALL_NAME: DOOMFALL_ORACLE_ID,
}

P2_B5_15_OPS: frozenset[str] = frozenset(
    {
        CRUEL_ALLIANCE_TEAMWORK_OP,
        CRUEL_ALLIANCE_OP,
        DOOMFALL_OP,
        DOOMFALL_EXILE_CREATURE_OP,
        DOOMFALL_EXILE_HAND_CARD_OP,
    }
)

_MANA_SYMBOL_RE = re.compile(r"\{([^}]+)\}")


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
    return str(getattr(card, "zone", "") or "").lower() == "battlefield"


def _in_hand(card: Any) -> bool:
    return str(getattr(card, "zone", "") or "").lower() == "hand"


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


def _mana_value_from_cost(mana_cost: str) -> int:
    total = 0
    for token in _MANA_SYMBOL_RE.findall(mana_cost or ""):
        sym = token.strip().upper()
        if not sym or sym == "X":
            continue
        if sym.isdigit():
            total += int(sym)
        elif "/" in sym:
            parts = sym.split("/")
            numeric = [int(p) for p in parts if p.isdigit()]
            total += max(numeric) if numeric else 1
        else:
            total += 1
    return total


def card_mana_value(host_or_query: Any, card: Any) -> int:
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping):
        for key in ("mana_value", "cmc"):
            val = annotations.get(key)
            if isinstance(val, (int, float)) and not isinstance(val, bool):
                return int(val)
        ann_cost = annotations.get("mana_cost")
        if isinstance(ann_cost, str) and ann_cost:
            return _mana_value_from_cost(ann_cost)
    rec = _lookup_card_record(host_or_query, card)
    if rec is not None:
        for attr in ("mana_value", "cmc"):
            val = getattr(rec, attr, None)
            if isinstance(val, (int, float)) and not isinstance(val, bool):
                return int(val)
        rec_cost = getattr(rec, "mana_cost", None)
        if isinstance(rec_cost, str) and rec_cost:
            return _mana_value_from_cost(rec_cost)
    return 0


def _card_power(host_or_query: Any, card: Any) -> int:
    if hasattr(host_or_query, "_numeric_stat"):
        try:
            return int(host_or_query._numeric_stat(card.object_id, "power"))
        except Exception:
            pass
    try:
        from ..characteristic_evaluation import effective_power

        val = effective_power(host_or_query, card, _maximum_layer=None)
        if isinstance(val, int) and not isinstance(val, bool):
            return val
    except Exception:
        pass
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping):
        val = annotations.get("power")
        if isinstance(val, int) and not isinstance(val, bool):
            return val
        if isinstance(val, str):
            try:
                return int(val)
            except ValueError:
                pass
    rec = _lookup_card_record(host_or_query, card)
    if rec is not None:
        raw_p = getattr(rec, "power", None)
        if isinstance(raw_p, int) and not isinstance(raw_p, bool):
            return raw_p
        if isinstance(raw_p, str):
            try:
                return int(raw_p)
            except ValueError:
                pass
    return 0


def _supports_full_teamwork_host(host: Any) -> bool:
    return (
        hasattr(host, "_numeric_stat")
        and hasattr(host, "_effective_card_data")
        and hasattr(host, "_type_parts")
    )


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
                phase=str(getattr(state, "phase", "") or ""),
                step=str(getattr(state, "step", "") or ""),
                actor=actor,
                code=code,
                summary=summary,
                details=dict(details),
            )
        )


def _exile_card(
    sink: Any,
    card: Any,
    *,
    exiling_controller: str,
) -> bool:
    """Move ``card`` to exile (lazily using ``ZoneTransitionOwner`` when available)."""
    state = _resolve_state(sink)
    object_id = str(getattr(card, "object_id", "") or "")
    if not object_id:
        return False
    card_owner = _card_owner(card)
    try:
        from ..zone_transitions import ZoneTransitionOwner

        owner = ZoneTransitionOwner(sink)
        owner.move_card(
            object_id,
            "exile",
            controller=card_owner,
            exiling_controller=exiling_controller,
        )
        return True
    except Exception:
        pass

    old_zone = str(getattr(card, "zone", "") or "").lower()
    old_ctrl = _card_controller(card)
    players = getattr(state, "players", None) or {}
    for seat in dict.fromkeys((old_ctrl, card_owner)):
        pstate = players.get(seat)
        if pstate is None:
            continue
        zones = getattr(pstate, "zones", None)
        if isinstance(zones, dict):
            src_list = zones.get(old_zone)
            if isinstance(src_list, list):
                src_list[:] = [
                    x for x in src_list if x != object_id and x != getattr(card, "ref", None)
                ]

    dst_pstate = players.get(card_owner)
    if dst_pstate is not None:
        zones = getattr(dst_pstate, "zones", None)
        if isinstance(zones, dict):
            exile_list = zones.setdefault("exile", [])
            if isinstance(exile_list, list) and object_id not in exile_list:
                exile_list.append(object_id)

    card.zone = "exile"
    card.controller = card_owner
    card.tapped = False
    return True


def _find_stack_item_by_source(state: Any, source_ref: str) -> Any | None:
    if not source_ref:
        return None
    stack = getattr(state, "stack", None)
    if not isinstance(stack, list):
        return None
    for item in reversed(stack):
        ctx = getattr(item, "context", None)
        if getattr(item, "ref", None) == source_ref:
            return item
        source_oid = str(getattr(item, "source_object_id", "") or "")
        if source_oid:
            card = _card_by_object_id_or_ref(state, source_oid)
            if card is not None and str(getattr(card, "ref", "") or "") == source_ref:
                return item
        if isinstance(ctx, Mapping) and str(ctx.get("source_ref") or "") == source_ref:
            return item
    return None


def _stack_item_teamwork_used(host_or_query: Any, source_ref: str) -> bool:
    state = _resolve_state(host_or_query)
    item = _find_stack_item_by_source(state, source_ref)
    if item is None:
        return False
    ctx = getattr(item, "context", None)
    return isinstance(ctx, Mapping) and bool(ctx.get("teamwork_used", False))


def _record_teamwork_on_stack(
    state: Any,
    source_ref: str,
    *,
    used: bool,
    tapped_refs: tuple[str, ...],
) -> None:
    item = _find_stack_item_by_source(state, source_ref)
    if item is None:
        return
    ctx = getattr(item, "context", None)
    if isinstance(ctx, dict):
        ctx["teamwork_used"] = used
        ctx["teamwork_tapped_refs"] = list(tapped_refs)


# ---------------------------------------------------------------------------
# Public query helpers
# ---------------------------------------------------------------------------

def legal_teamwork_creatures(host_or_query: Any, seat: str, source_ref: str = "") -> tuple[str, ...]:
    """Return refs of untapped creatures on the battlefield controlled by ``seat``."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if not _on_battlefield(card):
            continue
        if _card_controller(card) != seat:
            continue
        if getattr(card, "tapped", False):
            continue
        ref = str(getattr(card, "ref", "") or "")
        if source_ref and ref == source_ref:
            continue
        if _is_creature_card(host_or_query, card) and ref and ref not in refs:
            refs.append(ref)
    return tuple(sorted(refs))


def build_teamwork_declaration(
    host_or_query: Any,
    *,
    declared: bool,
    tap_refs: tuple[str, ...],
    threshold: int = CRUEL_ALLIANCE_TEAMWORK_THRESHOLD,
) -> Any:
    """Build a ``TeamworkDeclaration`` pinning live object identities."""
    from ..rules.activation_costs import FixedTapCostCandidate
    from ..rules.casting.additional_tap_costs import TeamworkDeclaration

    if not declared:
        return TeamworkDeclaration(threshold=threshold, declared=False, identities=())
    state = _resolve_state(host_or_query)
    identities: list[FixedTapCostCandidate] = []
    for ref in tap_refs:
        card = _card_by_object_id_or_ref(state, ref)
        if card is None:
            raise ValueError(f"Unknown creature for teamwork payment: {ref}")
        identities.append(
            FixedTapCostCandidate(
                object_id=str(card.object_id),
                object_ref=str(card.ref),
                logical_object_id=str(getattr(card, "logical_object_id", None) or card.object_id),
            )
        )
    return TeamworkDeclaration(
        threshold=threshold,
        declared=True,
        identities=tuple(identities),
    )


def legal_cruel_alliance_targets(
    host_or_query: Any,
    *,
    teamwork_used: bool,
) -> tuple[str, ...]:
    """Return legal creature target refs for Cruel Alliance."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if not _on_battlefield(card):
            continue
        if not _is_creature_card(host_or_query, card):
            continue
        if not teamwork_used and card_mana_value(host_or_query, card) > CRUEL_ALLIANCE_MAX_MV_BASE:
            continue
        ref = str(getattr(card, "ref", "") or "")
        if ref and ref not in refs:
            refs.append(ref)
    return tuple(sorted(refs))


def legal_doomfall_opponents(host_or_query: Any, actor: str) -> tuple[str, ...]:
    """Return in-game opponent seats for Doomfall."""
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    seats: list[str] = []
    for seat, pstate in players.items():
        seat_str = str(seat)
        if seat_str == actor:
            continue
        if getattr(pstate, "in_game", True) and seat_str not in seats:
            seats.append(seat_str)
    return tuple(seats)


def legal_creatures_controlled_by(host_or_query: Any, seat: str) -> tuple[str, ...]:
    """Return refs of creatures on the battlefield controlled by ``seat``."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if not _on_battlefield(card):
            continue
        if _card_controller(card) != seat:
            continue
        if _is_creature_card(host_or_query, card):
            ref = str(getattr(card, "ref", "") or "")
            if ref and ref not in refs:
                refs.append(ref)
    return tuple(sorted(refs))


def hand_card_refs(host_or_query: Any, seat: str) -> tuple[str, ...]:
    """Return all card refs currently in ``seat``'s hand."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if not _in_hand(card):
            continue
        if _card_owner(card) != seat:
            continue
        ref = str(getattr(card, "ref", "") or "")
        if ref and ref not in refs:
            refs.append(ref)
    return tuple(sorted(refs))


def legal_nonland_hand_cards(host_or_query: Any, seat: str) -> tuple[str, ...]:
    """Return refs of nonland cards currently in ``seat``'s hand."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if not _in_hand(card):
            continue
        if _card_owner(card) != seat:
            continue
        if _is_land_card(host_or_query, card):
            continue
        ref = str(getattr(card, "ref", "") or "")
        if ref and ref not in refs:
            refs.append(ref)
    return tuple(sorted(refs))


def resolve_teamwork_payment(
    host: Any,
    seat: str,
    source_card: Any,
    declaration: TeamworkDeclaration,
) -> tuple[Any, ...]:
    """Validate and resolve a ``TeamworkDeclaration`` on full or lightweight hosts."""
    if not declaration.declared:
        return ()
    if _supports_full_teamwork_host(host) and source_card is not None:
        return declaration.payment(host, seat, source_card)

    state = _resolve_state(host)
    for field in ("object_id", "object_ref", "logical_object_id"):
        if len({getattr(row, field) for row in declaration.identities}) != len(declaration.identities):
            raise ValueError("Fixed tap payment repeats an object")

    source_oid = str(getattr(source_card, "object_id", "") or "") if source_card is not None else ""
    cards = getattr(state, "cards", None) or {}
    selected: list[Any] = []
    total_power = 0
    for identity in declaration.identities:
        card = cards.get(identity.object_id)
        if card is None:
            raise ValueError("Fixed tap cost source changed since its proposal")
        logical_id = str(getattr(card, "logical_object_id", None) or card.object_id)
        if (
            (source_oid and card.object_id == source_oid)
            or card.ref != identity.object_ref
            or logical_id != identity.logical_object_id
        ):
            raise ValueError("Fixed tap cost source changed since its proposal")
        if not _on_battlefield(card) or _card_controller(card) != seat:
            raise ValueError("Teamwork creature is not controlled by caster on the battlefield")
        if getattr(card, "tapped", False):
            raise ValueError("Teamwork creature is already tapped")
        if not _is_creature_card(host, card):
            raise ValueError("Teamwork payment must tap creatures")
        selected.append(card)
        total_power += _card_power(host, card)

    if total_power < declaration.threshold:
        raise ValueError("Insufficient total power for teamwork")
    return tuple(selected)


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class CruelAllianceTeamworkIntent:
    actor: str
    source_ref: str
    declaration: TeamworkDeclaration
    turn_sequence: int


@dataclass(frozen=True, slots=True)
class CruelAllianceIntent:
    actor: str
    source_ref: str
    target_ref: str | None
    teamwork_used: bool
    turn_sequence: int


@dataclass(frozen=True, slots=True)
class DoomfallIntent:
    actor: str
    source_ref: str
    mode: str
    target_opponent: str | None
    turn_sequence: int


@dataclass(frozen=True, slots=True)
class DoomfallExileCreatureIntent:
    actor: str
    controller: str
    source_ref: str
    creature_ref: str | None
    turn_sequence: int


@dataclass(frozen=True, slots=True)
class DoomfallExileHandCardIntent:
    actor: str
    source_ref: str
    target_opponent: str
    revealed_refs: tuple[str, ...]
    chosen_ref: str | None
    turn_sequence: int


P2_B5_15_INTENT_TYPES = (
    CruelAllianceTeamworkIntent,
    CruelAllianceIntent,
    DoomfallIntent,
    DoomfallExileCreatureIntent,
    DoomfallExileHandCardIntent,
)


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------

def bind_p2_b5_15_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = str(raw_effect.get("op") or "")
    if op not in P2_B5_15_OPS:
        return None
    if raw_effect.get("p2_b5_15_version") != 1:
        raise SemanticNodeError(f"Unsupported p2_b5_15_version for {op}")

    bound = dict(raw_effect)
    controller = str(bound.get("_actor") or getattr(item, "controller", "") or "")
    bound["_actor"] = controller

    source_ref = str(bound.get("_source_ref") or "")
    if not source_ref:
        source_oid = str(
            getattr(item, "source_object_id", "")
            or getattr(item, "card_object_id", "")
            or ""
        )
        if source_oid:
            card = _card_by_object_id_or_ref(host, source_oid)
            if card is not None:
                source_ref = str(getattr(card, "ref", "") or "")
    bound["_source_ref"] = source_ref

    item_ctx = getattr(item, "context", None)
    if isinstance(item_ctx, Mapping):
        if op == CRUEL_ALLIANCE_TEAMWORK_OP:
            if "declared" not in bound and "declared" in item_ctx:
                bound["declared"] = bool(item_ctx["declared"])
            if "tap_refs" not in bound and "tap_refs" in item_ctx:
                bound["tap_refs"] = list(item_ctx["tap_refs"] or ())
        elif op == CRUEL_ALLIANCE_OP:
            if "teamwork_used" not in bound and "teamwork_used" in item_ctx:
                bound["teamwork_used"] = bool(item_ctx["teamwork_used"])
            if "target_ref" not in bound and item_ctx.get("target_ref"):
                bound["target_ref"] = str(item_ctx["target_ref"])
        elif op == DOOMFALL_OP:
            if "mode" not in bound and item_ctx.get("mode"):
                bound["mode"] = str(item_ctx["mode"])
            if "target_opponent" not in bound and item_ctx.get("target_opponent"):
                bound["target_opponent"] = str(item_ctx["target_opponent"])
        elif op == DOOMFALL_EXILE_CREATURE_OP:
            if "_controller" not in bound and item_ctx.get("_controller"):
                bound["_controller"] = str(item_ctx["_controller"])
            if "creature_ref" not in bound and item_ctx.get("creature_ref"):
                bound["creature_ref"] = str(item_ctx["creature_ref"])
        elif op == DOOMFALL_EXILE_HAND_CARD_OP:
            if "target_opponent" not in bound and item_ctx.get("target_opponent"):
                bound["target_opponent"] = str(item_ctx["target_opponent"])
            if "chosen_ref" not in bound and "chosen_ref" in item_ctx:
                raw_c = item_ctx.get("chosen_ref")
                bound["chosen_ref"] = str(raw_c) if raw_c else None

    targets = getattr(item, "targets", None)
    if targets:
        first_target = targets[0]
        if op == CRUEL_ALLIANCE_OP and "target_ref" not in bound and isinstance(first_target, str):
            bound["target_ref"] = first_target
        elif op == DOOMFALL_OP and "target_opponent" not in bound and isinstance(first_target, str):
            bound["target_opponent"] = first_target

    return bound


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def _execute_cruel_alliance_teamwork(
    sink: Any,
    intent: CruelAllianceTeamworkIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.actor
    declaration = intent.declaration
    source_card = _card_by_object_id_or_ref(state, intent.source_ref) if intent.source_ref else None

    if not declaration.declared:
        _record_teamwork_on_stack(state, intent.source_ref, used=False, tapped_refs=())
        details = {
            "source_ref": intent.source_ref,
            "teamwork_used": False,
            "threshold": declaration.threshold,
            "tapped_refs": [],
            "turn_sequence": intent.turn_sequence,
        }
        _log_event(
            sink,
            actor,
            CRUEL_ALLIANCE_TEAMWORK_EVENT,
            f"{CRUEL_ALLIANCE_NAME}: cast without teamwork",
            details,
        )
        return actor, details

    selected = resolve_teamwork_payment(sink, actor, source_card, declaration)
    tapped_refs: list[str] = []
    for card in selected:
        card.tapped = True
        tapped_refs.append(str(card.ref))

    _record_teamwork_on_stack(
        state,
        intent.source_ref,
        used=True,
        tapped_refs=tuple(tapped_refs),
    )
    details = {
        "source_ref": intent.source_ref,
        "teamwork_used": True,
        "threshold": declaration.threshold,
        "tapped_refs": tapped_refs,
        "turn_sequence": intent.turn_sequence,
    }
    _log_event(
        sink,
        actor,
        CRUEL_ALLIANCE_TEAMWORK_EVENT,
        f"{CRUEL_ALLIANCE_NAME}: cast using teamwork (tapped {', '.join(tapped_refs)})",
        details,
    )
    return actor, details


def _execute_cruel_alliance(
    sink: Any,
    intent: CruelAllianceIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.actor
    teamwork_used = intent.teamwork_used or _stack_item_teamwork_used(sink, intent.source_ref)
    target_ref = intent.target_ref

    if not target_ref:
        details = {
            "source_ref": intent.source_ref,
            "target_ref": None,
            "exiled": False,
            "teamwork_used": teamwork_used,
            "life_gained": 0,
            "reason": "no_legal_target",
            "turn_sequence": intent.turn_sequence,
        }
        _log_event(
            sink,
            actor,
            CRUEL_ALLIANCE_EVENT,
            f"{CRUEL_ALLIANCE_NAME}: no legal creature target",
            details,
        )
        return actor, details

    target = _card_by_object_id_or_ref(state, target_ref)
    if target is None or not _on_battlefield(target) or not _is_creature_card(sink, target):
        details = {
            "source_ref": intent.source_ref,
            "target_ref": target_ref,
            "exiled": False,
            "teamwork_used": teamwork_used,
            "life_gained": 0,
            "reason": "illegal_or_missing_target",
            "turn_sequence": intent.turn_sequence,
        }
        return actor, details

    mv = card_mana_value(sink, target)
    if not teamwork_used and mv > CRUEL_ALLIANCE_MAX_MV_BASE:
        details = {
            "source_ref": intent.source_ref,
            "target_ref": str(target.ref),
            "mana_value": mv,
            "exiled": False,
            "teamwork_used": False,
            "life_gained": 0,
            "reason": "mana_value_exceeds_3_without_teamwork",
            "turn_sequence": intent.turn_sequence,
        }
        return actor, details

    exiled = _exile_card(sink, target, exiling_controller=actor)
    life_gained = 0
    old_life: int | None = None
    new_life: int | None = None
    if teamwork_used:
        players = getattr(state, "players", None) or {}
        pstate = players.get(actor)
        if pstate is not None:
            old_life = int(getattr(pstate, "life", 0) or 0)
            pstate.life = old_life + CRUEL_ALLIANCE_LIFE_GAIN
            new_life = pstate.life
            life_gained = CRUEL_ALLIANCE_LIFE_GAIN

    details = {
        "source_ref": intent.source_ref,
        "target_ref": str(target.ref),
        "mana_value": mv,
        "exiled": exiled,
        "teamwork_used": teamwork_used,
        "life_gained": life_gained,
        "old_life": old_life,
        "new_life": new_life,
        "turn_sequence": intent.turn_sequence,
    }
    summary = (
        f"{CRUEL_ALLIANCE_NAME}: exiled {target.ref} (teamwork; gained {life_gained} life)"
        if teamwork_used
        else f"{CRUEL_ALLIANCE_NAME}: exiled {target.ref} (MV {mv})"
    )
    _log_event(sink, actor, CRUEL_ALLIANCE_EVENT, summary, details)
    return actor, details


def _execute_doomfall(
    sink: Any,
    intent: DoomfallIntent,
) -> tuple[str, dict[str, Any]]:
    details = {
        "source_ref": intent.source_ref,
        "mode": intent.mode,
        "target_opponent": intent.target_opponent,
        "turn_sequence": intent.turn_sequence,
    }
    _log_event(
        sink,
        intent.actor,
        DOOMFALL_MODE_EVENT,
        f"{DOOMFALL_NAME}: chose mode '{intent.mode}' targeting {intent.target_opponent or 'none'}",
        details,
    )
    return intent.actor, details


def _execute_doomfall_exile_creature(
    sink: Any,
    intent: DoomfallExileCreatureIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.actor
    if not intent.creature_ref:
        details = {
            "source_ref": intent.source_ref,
            "target_opponent": actor,
            "controller": intent.controller,
            "creature_ref": None,
            "exiled": False,
            "reason": "no_creatures_to_exile",
            "turn_sequence": intent.turn_sequence,
        }
        _log_event(
            sink,
            actor,
            DOOMFALL_EXILE_CREATURE_EVENT,
            f"{DOOMFALL_NAME}: {actor} controlled no creatures to exile",
            details,
        )
        return actor, details

    creature = _card_by_object_id_or_ref(state, intent.creature_ref)
    if (
        creature is None
        or not _on_battlefield(creature)
        or _card_controller(creature) != actor
        or not _is_creature_card(sink, creature)
    ):
        details = {
            "source_ref": intent.source_ref,
            "target_opponent": actor,
            "controller": intent.controller,
            "creature_ref": intent.creature_ref,
            "exiled": False,
            "reason": "illegal_or_missing_creature",
            "turn_sequence": intent.turn_sequence,
        }
        return actor, details

    exiled = _exile_card(sink, creature, exiling_controller=intent.controller)
    details = {
        "source_ref": intent.source_ref,
        "target_opponent": actor,
        "controller": intent.controller,
        "creature_ref": str(creature.ref),
        "exiled": exiled,
        "turn_sequence": intent.turn_sequence,
    }
    _log_event(
        sink,
        actor,
        DOOMFALL_EXILE_CREATURE_EVENT,
        f"{DOOMFALL_NAME}: {actor} exiled creature {creature.ref}",
        details,
    )
    return actor, details


def _execute_doomfall_exile_hand_card(
    sink: Any,
    intent: DoomfallExileHandCardIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.actor
    reveal_details = {
        "source_ref": intent.source_ref,
        "target_opponent": intent.target_opponent,
        "revealed_refs": list(intent.revealed_refs),
        "turn_sequence": intent.turn_sequence,
    }
    _log_event(
        sink,
        actor,
        DOOMFALL_REVEAL_EVENT,
        f"{DOOMFALL_NAME}: {intent.target_opponent} revealed hand ({len(intent.revealed_refs)} card(s))",
        reveal_details,
    )

    if not intent.chosen_ref:
        details = {
            "source_ref": intent.source_ref,
            "target_opponent": intent.target_opponent,
            "revealed_refs": list(intent.revealed_refs),
            "chosen_ref": None,
            "exiled": False,
            "reason": "no_nonland_cards_in_hand",
            "turn_sequence": intent.turn_sequence,
        }
        _log_event(
            sink,
            actor,
            DOOMFALL_EXILE_HAND_CARD_EVENT,
            f"{DOOMFALL_NAME}: no nonland card to exile from {intent.target_opponent}'s hand",
            details,
        )
        return actor, details

    card = _card_by_object_id_or_ref(state, intent.chosen_ref)
    if (
        card is None
        or not _in_hand(card)
        or _card_owner(card) != intent.target_opponent
        or _is_land_card(sink, card)
    ):
        details = {
            "source_ref": intent.source_ref,
            "target_opponent": intent.target_opponent,
            "revealed_refs": list(intent.revealed_refs),
            "chosen_ref": intent.chosen_ref,
            "exiled": False,
            "reason": "illegal_or_missing_hand_card",
            "turn_sequence": intent.turn_sequence,
        }
        return actor, details

    exiled = _exile_card(sink, card, exiling_controller=actor)
    details = {
        "source_ref": intent.source_ref,
        "target_opponent": intent.target_opponent,
        "revealed_refs": list(intent.revealed_refs),
        "chosen_ref": str(card.ref),
        "exiled": exiled,
        "turn_sequence": intent.turn_sequence,
    }
    _log_event(
        sink,
        actor,
        DOOMFALL_EXILE_HAND_CARD_EVENT,
        f"{DOOMFALL_NAME}: exiled {card.ref} from {intent.target_opponent}'s hand",
        details,
    )
    return actor, details


def execute_p2_b5_15_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, CruelAllianceTeamworkIntent):
        return _execute_cruel_alliance_teamwork(sink, intent)
    if isinstance(intent, CruelAllianceIntent):
        return _execute_cruel_alliance(sink, intent)
    if isinstance(intent, DoomfallIntent):
        return _execute_doomfall(sink, intent)
    if isinstance(intent, DoomfallExileCreatureIntent):
        return _execute_doomfall_exile_creature(sink, intent)
    if isinstance(intent, DoomfallExileHandCardIntent):
        return _execute_doomfall_exile_hand_card(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b5_15 intent: {type(intent).__name__}")
