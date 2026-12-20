"""Semantic runtime handlers for Divine Deflection (prevent the next X damage
that would be dealt to you and/or permanents you control this turn; if damage
is prevented this way, Divine Deflection deals that much damage to any target)
and Gloom Surgeon (if combat damage would be dealt to this creature, prevent
that damage and exile that many cards from the top of your library).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Sequence

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError
from .semantic_runtime_helpers_01 import (
    shared_card_controller_0e92d43a as _card_controller,
    shared_card_record_for_1d70c5ca as _card_record_for,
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

DIVINE_DEFLECTION_NAME = "Divine Deflection"
DIVINE_DEFLECTION_ORACLE_ID = "fe4a9464-1581-40a3-a50f-fc4df8f91444"
DIVINE_DEFLECTION_TEMPLATE_ID = "divine-deflection-prevent-and-deal-v1"
DIVINE_DEFLECTION_OP = "divine_deflection_prevent_and_deal"
DIVINE_DEFLECTION_HANDLER_ID = (
    "choice.damage_redirect_shield.divine_deflection.v1"
)
DIVINE_DEFLECTION_CAPABILITY = (
    "spell.prevent_next_x_damage_deal_prevented_to_any_target"
)
DIVINE_DEFLECTION_EVENT = "damage_redirect_shield.divine_deflection.resolved"
DIVINE_DEFLECTION_PREVENT_EVENT = (
    "damage_redirect_shield.divine_deflection.prevented"
)
DIVINE_DEFLECTION_SHIELDS_KEY = "divine_deflection_shields"
DIVINE_DEFLECTION_DEALT_KEY = "divine_deflection_damage_dealt"

GLOOM_SURGEON_NAME = "Gloom Surgeon"
GLOOM_SURGEON_ORACLE_ID = "48b8ab2d-9f3f-42b2-9c5d-7497bceae43e"
GLOOM_SURGEON_TEMPLATE_ID = "gloom-surgeon-combat-damage-exile-v1"
GLOOM_SURGEON_OP = "gloom_surgeon_combat_damage_exile"
GLOOM_SURGEON_HANDLER_ID = (
    "choice.combat_damage_exile_mill.gloom_surgeon.v1"
)
GLOOM_SURGEON_CAPABILITY = (
    "replacement.combat_damage.prevent_and_exile_top_library"
)
GLOOM_SURGEON_EVENT = "combat_damage_exile_mill.gloom_surgeon.applied"
GLOOM_SURGEON_STATS_KEY = "gloom_surgeon_records"

DAMAGE_REDIRECT_SHIELD_AND_COMBAT_DAMAGE_EXILE_MILL_OPS: frozenset[str] = (
    frozenset(
        {
            DIVINE_DEFLECTION_OP,
            GLOOM_SURGEON_OP,
        }
    )
)


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class DivineDeflectionIntent:
    """Intent for Divine Deflection: register a turn-scoped shield preventing
    the next X damage that would be dealt to controller and/or permanents they
    control, with a locked-in damage target chosen at cast time.
    """

    controller: str
    source_ref: str
    x_value: int = 0
    target_ref: str = ""
    target_kind: str = ""
    turn_sequence: int | None = None
    had_target: bool = True
    target_illegal: bool = False


@dataclass(frozen=True)
class GloomSurgeonIntent:
    """Intent for Gloom Surgeon: combat damage replacement that prevents
    combat damage dealt to Gloom Surgeon (when preventable) and exiles that
    many cards from the top of its controller's library.
    """

    controller: str
    source_ref: str
    damage_amount: int = 0
    damage_source_ref: str = ""
    is_combat: bool = True
    damage_cant_be_prevented: bool = False


DAMAGE_REDIRECT_SHIELD_AND_COMBAT_DAMAGE_EXILE_MILL_INTENT_TYPES: tuple[
    type[Any], ...
] = (
    DivineDeflectionIntent,
    GloomSurgeonIntent,
)


# ---------------------------------------------------------------------------
# Shared state & classification helpers
# ---------------------------------------------------------------------------


def _player_state(state: Any, seat: str) -> Any | None:
    if state is None or not seat:
        return None
    players = getattr(state, "players", None)
    if isinstance(players, Mapping):
        return players.get(seat)
    return None


def _current_turn_sequence(state: Any) -> int | None:
    if state is None:
        return None
    for attr in ("turn_sequence", "turn_number", "turn"):
        val = getattr(state, attr, None)
        if isinstance(val, int) and not isinstance(val, bool):
            return val
    return None


def _iter_state_cards(host_or_query: Any) -> list[Any]:
    state = _resolve_state(host_or_query)
    if state is None:
        return []
    cards = getattr(state, "cards", None)
    if isinstance(cards, Mapping):
        return list(cards.values())
    if isinstance(cards, (list, tuple)):
        return list(cards)
    return []


def _card_type_parts(
    host_or_query: Any,
    card: Any,
) -> tuple[frozenset[str], frozenset[str], frozenset[str]]:
    if card is None:
        return frozenset(), frozenset(), frozenset()
    type_line = _card_type_line(host_or_query, card)
    if not type_line:
        rec = _card_record_for(host_or_query, card)
        type_line = (
            str(getattr(rec, "type_line", "") or "") if rec is not None else ""
        )
    if not type_line:
        ann = getattr(card, "annotations", None)
        if isinstance(ann, Mapping):
            type_line = str(ann.get("type_line") or "")
    if type_line:
        types, subtypes, supertypes = type_parts(type_line)
        return (
            frozenset(str(t).casefold() for t in types),
            frozenset(str(s).casefold() for s in subtypes),
            frozenset(str(s).casefold() for s in supertypes),
        )
    return frozenset(), frozenset(), frozenset()


def _card_ref(card: Any) -> str:
    return str(getattr(card, "ref", "") or getattr(card, "object_id", "") or "")


def _is_on_battlefield(card: Any) -> bool:
    if card is None:
        return False
    if bool(getattr(card, "phased_out", False)):
        return False
    zone = str(getattr(card, "zone", "") or "").casefold()
    return zone == "battlefield"


def _is_damageable_permanent(host_or_query: Any, card: Any) -> bool:
    if not _is_on_battlefield(card):
        return False
    types, _, _ = _card_type_parts(host_or_query, card)
    return "creature" in types or "planeswalker" in types or "battle" in types


def _is_player_in_game(state: Any, seat: str) -> bool:
    pstate = _player_state(state, seat)
    if pstate is None:
        return False
    if bool(getattr(pstate, "eliminated", False)):
        return False
    if bool(getattr(pstate, "has_lost", False)):
        return False
    return True


def _player_has_untargetable_restriction(pstate: Any) -> bool:
    """Only checked at cast/resolution time, NEVER after resolution."""
    if pstate is None:
        return False
    for attr in ("hexproof", "shroud"):
        if bool(getattr(pstate, attr, False)):
            return True
    return False


def _card_has_untargetable_keyword(card: Any) -> bool:
    """Only checked at cast/resolution time, NEVER after resolution."""
    if card is None:
        return False
    for attr in ("shroud", "hexproof"):
        if bool(getattr(card, attr, False)):
            return True
    keywords = getattr(card, "keywords", None) or ()
    lowered = {str(k).casefold() for k in keywords}
    return "shroud" in lowered or "hexproof" in lowered


def legal_any_target_refs(host_or_query: Any, controller: str = "") -> tuple[str, ...]:
    """Return legal targets for 'any target' (players still in game, and
    creatures/planeswalkers/battles on the battlefield without shroud, or
    opponents' hexproof). Used only at cast/resolution time.
    """
    state = _resolve_state(host_or_query)
    if state is None:
        return ()
    refs: list[str] = []
    players = getattr(state, "players", None)
    if isinstance(players, Mapping):
        for seat, pstate in players.items():
            if not _is_player_in_game(state, seat):
                continue
            if str(seat) != controller and _player_has_untargetable_restriction(pstate):
                continue
            refs.append(str(seat))
    for card in _iter_state_cards(host_or_query):
        if not _is_damageable_permanent(host_or_query, card):
            continue
        if _card_has_untargetable_keyword(card):
            ctrl = _card_controller(card)
            if str(ctrl) != controller:
                continue
            keywords = {str(k).casefold() for k in (getattr(card, "keywords", None) or ())}
            if bool(getattr(card, "shroud", False)) or "shroud" in keywords:
                continue
        ref = _card_ref(card)
        if ref:
            refs.append(ref)
    return tuple(refs)


def classify_target_kind(host_or_query: Any, target_ref: str) -> str:
    state = _resolve_state(host_or_query)
    if state is None or not target_ref:
        return ""
    if _player_state(state, target_ref) is not None:
        return "player"
    card = _card_by_ref(host_or_query, target_ref)
    if card is not None:
        return "permanent"
    return ""


def is_valid_damage_recipient(
    host_or_query: Any,
    target_ref: str,
    target_kind: str = "",
) -> bool:
    """Check whether the locked-in target can still be dealt damage.

    Per Scryfall ruling 2012-05-01 (id 80278 & 80280):
    - Shroud/hexproof/target legality is NOT re-checked after resolution.
    - A permanent must still be on the battlefield and be a creature,
      planeswalker, or battle.
    - A player must still be in the game.
    """
    state = _resolve_state(host_or_query)
    if state is None or not target_ref:
        return False
    kind = target_kind or classify_target_kind(host_or_query, target_ref)
    if kind == "player":
        return _is_player_in_game(state, target_ref)
    if kind == "permanent":
        card = _card_by_ref(host_or_query, target_ref)
        return _is_damageable_permanent(host_or_query, card)
    return False


# ---------------------------------------------------------------------------
# Divine Deflection shield execution & prevention application
# ---------------------------------------------------------------------------


def _next_shield_id(pstate: Any) -> str:
    shields = _ensure_stats_list(pstate, DIVINE_DEFLECTION_SHIELDS_KEY)
    return f"dd-shield-{len(shields) + 1}"


def active_divine_deflection_shields(
    host_or_query: Any,
    controller: str,
    *,
    turn_sequence: int | None = None,
) -> list[dict[str, Any]]:
    state = _resolve_state(host_or_query)
    pstate = _player_state(state, controller)
    if pstate is None:
        return []
    stats = getattr(pstate, "stats", None)
    if not isinstance(stats, Mapping):
        return []
    shields = stats.get(DIVINE_DEFLECTION_SHIELDS_KEY)
    if not isinstance(shields, list):
        return []
    eff_turn = turn_sequence if turn_sequence is not None else _current_turn_sequence(state)
    result: list[dict[str, Any]] = []
    for rec in shields:
        if not isinstance(rec, dict):
            continue
        if not rec.get("active", False):
            continue
        if int(rec.get("remaining", 0)) <= 0:
            continue
        rec_turn = rec.get("turn_sequence")
        if eff_turn is not None and rec_turn is not None and int(rec_turn) != int(eff_turn):
            continue
        result.append(rec)
    return result


def _execute_divine_deflection(sink: Any, intent: DivineDeflectionIntent) -> None:
    state = _resolve_state(sink)
    if state is None:
        raise SemanticNodeError("Divine Deflection requires a game state")
    pstate = _player_state(state, intent.controller)
    if pstate is None:
        raise SemanticNodeError(f"Unknown controller: {intent.controller}")

    # CR 608.2b / Ruling 80281: if the targeted permanent or player is illegal
    # when Divine Deflection resolves, the entire spell doesn't resolve and no
    # damage is prevented.
    if not intent.had_target or intent.target_illegal or not intent.target_ref:
        _log_event(
            sink,
            intent.controller,
            DIVINE_DEFLECTION_EVENT,
            f"{DIVINE_DEFLECTION_NAME} failed to resolve (illegal or missing target); no shield created.",
            {
                "card": DIVINE_DEFLECTION_NAME,
                "controller": intent.controller,
                "source_ref": intent.source_ref,
                "resolved": False,
                "target_ref": intent.target_ref,
                "reason": "illegal_target",
            },
        )
        return

    target_kind = intent.target_kind or classify_target_kind(sink, intent.target_ref)
    if not is_valid_damage_recipient(sink, intent.target_ref, target_kind):
        _log_event(
            sink,
            intent.controller,
            DIVINE_DEFLECTION_EVENT,
            f"{DIVINE_DEFLECTION_NAME} failed to resolve (target no longer legal); no shield created.",
            {
                "card": DIVINE_DEFLECTION_NAME,
                "controller": intent.controller,
                "source_ref": intent.source_ref,
                "resolved": False,
                "target_ref": intent.target_ref,
                "reason": "illegal_target",
            },
        )
        return

    amount = max(0, int(intent.x_value))
    turn_seq = (
        intent.turn_sequence
        if intent.turn_sequence is not None
        else _current_turn_sequence(state)
    )
    shields = _ensure_stats_list(pstate, DIVINE_DEFLECTION_SHIELDS_KEY)
    shield_id = _next_shield_id(pstate)
    shield_record: dict[str, Any] = {
        "shield_id": shield_id,
        "controller": intent.controller,
        "source_ref": intent.source_ref,
        "source_name": DIVINE_DEFLECTION_NAME,
        "turn_sequence": turn_seq,
        "initial_x": amount,
        "remaining": amount,
        "target_ref": intent.target_ref,
        "target_kind": target_kind,
        "active": amount > 0,
        "prevented_total": 0,
        "dealt_total": 0,
    }
    shields.append(shield_record)
    _log_event(
        sink,
        intent.controller,
        DIVINE_DEFLECTION_EVENT,
        f"{DIVINE_DEFLECTION_NAME} shields the next {amount} damage to {intent.controller} and/or permanents they control.",
        {
            "card": DIVINE_DEFLECTION_NAME,
            "controller": intent.controller,
            "source_ref": intent.source_ref,
            "shield_id": shield_id,
            "resolved": True,
            "x_value": amount,
            "target_ref": intent.target_ref,
            "target_kind": target_kind,
            "turn_sequence": turn_seq,
        },
    )


def _apply_divine_deflection_damage(
    sink: Any,
    shield: dict[str, Any],
    amount: int,
) -> dict[str, Any]:
    """Deal damage from Divine Deflection itself immediately before SBAs.

    Enforces rulings 80278 (no target re-check), 80279 (before SBAs),
    80280 (no damage if target left battlefield / ceased to be creature or
    planeswalker / player left game), and 80283 (not a redirection effect;
    Divine Deflection is the source; noncombat; no original source lifelink,
    deathtouch, or color).
    """
    state = _resolve_state(sink)
    controller = str(shield.get("controller") or "")
    target_ref = str(shield.get("target_ref") or "")
    target_kind = str(shield.get("target_kind") or "")
    pstate = _player_state(state, controller)

    dealt_amount = 0
    reason = "dealt"
    if amount <= 0:
        reason = "zero_prevented"
    elif not is_valid_damage_recipient(sink, target_ref, target_kind):
        # Ruling 80280: damage was still prevented, just none dealt.
        reason = "target_cannot_be_dealt_damage"
    else:
        dealt_amount = amount
        if target_kind == "player":
            tgt_player = _player_state(state, target_ref)
            if tgt_player is not None:
                tgt_player.life = int(getattr(tgt_player, "life", 20)) - dealt_amount
        elif target_kind == "permanent":
            tgt_card = _card_by_ref(sink, target_ref)
            if tgt_card is not None:
                tgt_card.marked_damage = (
                    int(getattr(tgt_card, "marked_damage", 0)) + dealt_amount
                )

    shield["dealt_total"] = int(shield.get("dealt_total", 0)) + dealt_amount
    damage_record: dict[str, Any] = {
        "shield_id": shield.get("shield_id", ""),
        "source_ref": shield.get("source_ref", ""),
        "source_name": DIVINE_DEFLECTION_NAME,
        "controller": controller,
        "target_ref": target_ref,
        "target_kind": target_kind,
        "amount": dealt_amount,
        "prevented_amount": amount,
        "is_combat": False,
        "is_redirection": False,
        "original_source_characteristics_inherited": False,
        "target_legality_rechecked": False,
        "before_state_based_actions": True,
        "reason": reason,
    }
    if pstate is not None:
        _ensure_stats_list(pstate, DIVINE_DEFLECTION_DEALT_KEY).append(damage_record)
    return damage_record


def apply_divine_deflection_prevention(
    sink: Any,
    controller: str,
    incoming_events: Sequence[Mapping[str, Any]],
    *,
    allocation: Mapping[int, int] | Sequence[int] | None = None,
    turn_sequence: int | None = None,
    shield_id: str | None = None,
) -> dict[str, Any]:
    """Apply an active Divine Deflection shield to one or more simultaneous
    damage events (combat or noncombat).

    Each item in ``incoming_events`` is a mapping supporting:
    - ``recipient_ref`` (str): player seat or permanent ref
    - ``recipient_kind`` (str): ``"player"`` | ``"creature"`` | ``"planeswalker"`` | ``"battle"`` | ``"permanent"``
    - ``recipient_controller`` (str): controller of recipient (defaults to ``recipient_ref`` for players)
    - ``source_ref`` (str): original source of damage
    - ``amount`` (int): raw damage amount
    - ``is_combat`` (bool): whether original damage was combat damage
    - ``can_be_prevented`` (bool): False if damage can't be prevented

    If ``shield.remaining`` is less than the total eligible damage and
    ``allocation`` is provided, validates that each entry is ``0 <= a <= amount``
    and ``sum(a) <= remaining`` (rulings 80282 & 80286).
    """
    state = _resolve_state(sink)
    if state is None:
        raise SemanticNodeError("Divine Deflection prevention requires a game state")
    shields = active_divine_deflection_shields(
        sink, controller, turn_sequence=turn_sequence
    )
    if shield_id:
        shields = [s for s in shields if s.get("shield_id") == shield_id]
    if not shields:
        return {
            "shield_id": "",
            "total_prevented": 0,
            "total_dealt": 0,
            "remaining_shield": 0,
            "event_results": [],
            "damage_dealt": None,
        }

    shield = shields[0]
    remaining = int(shield.get("remaining", 0))

    eligible_indices: list[int] = []
    normalized: list[dict[str, Any]] = []
    for idx, ev in enumerate(incoming_events):
        amt = max(0, int(ev.get("amount", 0)))
        rec_ref = str(ev.get("recipient_ref") or "")
        rec_kind = str(ev.get("recipient_kind") or "permanent").casefold()
        rec_ctrl = str(
            ev.get("recipient_controller")
            or (rec_ref if rec_kind == "player" else "")
        )
        can_prevent = bool(ev.get("can_be_prevented", True))
        if rec_kind == "player":
            protects = rec_ref == controller
        else:
            protects = rec_ctrl == controller
        eligible = protects and can_prevent and amt > 0
        if eligible:
            eligible_indices.append(idx)
        normalized.append(
            {
                "index": idx,
                "source_ref": str(ev.get("source_ref") or ""),
                "recipient_ref": rec_ref,
                "recipient_kind": rec_kind,
                "recipient_controller": rec_ctrl,
                "amount": amt,
                "is_combat": bool(ev.get("is_combat", False)),
                "can_be_prevented": can_prevent,
                "eligible": eligible,
            }
        )

    chosen_prevent: dict[int, int] = {i: 0 for i in range(len(normalized))}
    if allocation is not None:
        if isinstance(allocation, Mapping):
            alloc_map = {int(k): int(v) for k, v in allocation.items()}
        else:
            alloc_map = {i: int(v) for i, v in enumerate(allocation)}
        alloc_total = 0
        for idx, val in alloc_map.items():
            if idx < 0 or idx >= len(normalized):
                raise SemanticNodeError(f"Invalid damage event index: {idx}")
            if val < 0:
                raise SemanticNodeError("Prevented damage allocation must be non-negative")
            ev = normalized[idx]
            if not ev["eligible"] and val > 0:
                raise SemanticNodeError(
                    f"Event {idx} is not eligible for prevention by {DIVINE_DEFLECTION_NAME}"
                )
            if val > ev["amount"]:
                raise SemanticNodeError(
                    f"Cannot prevent {val} damage from event {idx} dealing {ev['amount']}"
                )
            chosen_prevent[idx] = val
            alloc_total += val
        if alloc_total > remaining:
            raise SemanticNodeError(
                f"Allocation {alloc_total} exceeds remaining shield {remaining}"
            )
    else:
        budget = remaining
        for idx in eligible_indices:
            if budget <= 0:
                break
            take = min(budget, normalized[idx]["amount"])
            chosen_prevent[idx] = take
            budget -= take

    total_prevented = 0
    event_results: list[dict[str, Any]] = []
    for ev in normalized:
        idx = ev["index"]
        prevented = chosen_prevent[idx]
        excess = ev["amount"] - prevented
        total_prevented += prevented
        event_results.append(
            {
                "index": idx,
                "source_ref": ev["source_ref"],
                "recipient_ref": ev["recipient_ref"],
                "recipient_kind": ev["recipient_kind"],
                "original_amount": ev["amount"],
                "prevented_amount": prevented,
                "excess_damage": excess,
                "is_combat": ev["is_combat"],
            }
        )

    shield["remaining"] = max(0, remaining - total_prevented)
    shield["prevented_total"] = int(shield.get("prevented_total", 0)) + total_prevented
    if shield["remaining"] <= 0:
        shield["active"] = False

    damage_record: dict[str, Any] | None = None
    if total_prevented > 0:
        damage_record = _apply_divine_deflection_damage(sink, shield, total_prevented)
        _log_event(
            sink,
            controller,
            DIVINE_DEFLECTION_PREVENT_EVENT,
            f"{DIVINE_DEFLECTION_NAME} prevented {total_prevented} damage and dealt {damage_record['amount']} noncombat damage to {shield['target_ref']}.",
            {
                "card": DIVINE_DEFLECTION_NAME,
                "controller": controller,
                "shield_id": shield["shield_id"],
                "total_prevented": total_prevented,
                "total_dealt": damage_record["amount"],
                "remaining_shield": shield["remaining"],
                "before_state_based_actions": True,
                "is_redirection": False,
                "is_combat": False,
                "target_ref": shield["target_ref"],
            },
        )

    return {
        "shield_id": shield["shield_id"],
        "total_prevented": total_prevented,
        "total_dealt": damage_record["amount"] if damage_record else 0,
        "remaining_shield": shield["remaining"],
        "event_results": event_results,
        "damage_dealt": damage_record,
    }


# ---------------------------------------------------------------------------
# Gloom Surgeon combat damage replacement
# ---------------------------------------------------------------------------


def _exile_from_top_of_library(
    state: Any,
    pstate: Any,
    count: int,
) -> tuple[str, ...]:
    """Exile up to ``count`` cards from the top of ``pstate.zones['library']``.

    Top of library is the end of ``zones['library']`` (``pop()``).
    Returns exiled card refs in top-to-bottom order.
    """
    if count <= 0 or pstate is None:
        return ()
    zones = getattr(pstate, "zones", None)
    if not isinstance(zones, dict):
        return ()
    library = zones.get("library")
    if not isinstance(library, list) or not library:
        return ()
    exile_zone = zones.setdefault("exile", [])
    exiled: list[str] = []
    for _ in range(min(count, len(library))):
        ref = str(library.pop())
        exile_zone.append(ref)
        if state is not None:
            cards = getattr(state, "cards", None)
            card = cards.get(ref) if isinstance(cards, Mapping) else None
            if card is not None:
                card.zone = "exile"
        exiled.append(ref)
    return tuple(exiled)


def _execute_gloom_surgeon(sink: Any, intent: GloomSurgeonIntent) -> dict[str, Any]:
    state = _resolve_state(sink)
    if state is None:
        raise SemanticNodeError("Gloom Surgeon requires a game state")
    pstate = _player_state(state, intent.controller)
    if pstate is None:
        raise SemanticNodeError(f"Unknown controller: {intent.controller}")

    amount = max(0, int(intent.damage_amount))
    if not intent.is_combat or amount <= 0:
        record: dict[str, Any] = {
            "card": GLOOM_SURGEON_NAME,
            "controller": intent.controller,
            "source_ref": intent.source_ref,
            "damage_source_ref": intent.damage_source_ref,
            "applies": False,
            "is_combat": bool(intent.is_combat),
            "original_amount": amount,
            "prevented_amount": 0,
            "damage_dealt": amount,
            "damage_cant_be_prevented": bool(intent.damage_cant_be_prevented),
            "exiled_refs": (),
            "exiled_count": 0,
            "shortfall": 0,
        }
        _ensure_stats_list(pstate, GLOOM_SURGEON_STATS_KEY).append(record)
        return record

    # Ruling 23076: If combat damage can't be prevented, damage is NOT prevented,
    # yet you STILL exile that many cards from the top of your library.
    # Ruling 23077: If preventable, combat damage IS completely prevented even
    # if you can't exile that many cards from the top of your library.
    if intent.damage_cant_be_prevented:
        prevented = 0
        damage_dealt = amount
    else:
        prevented = amount
        damage_dealt = 0

    exiled_refs = _exile_from_top_of_library(state, pstate, amount)
    shortfall = max(0, amount - len(exiled_refs))
    record = {
        "card": GLOOM_SURGEON_NAME,
        "controller": intent.controller,
        "source_ref": intent.source_ref,
        "damage_source_ref": intent.damage_source_ref,
        "applies": True,
        "is_combat": True,
        "original_amount": amount,
        "prevented_amount": prevented,
        "damage_dealt": damage_dealt,
        "damage_cant_be_prevented": bool(intent.damage_cant_be_prevented),
        "exiled_refs": exiled_refs,
        "exiled_count": len(exiled_refs),
        "shortfall": shortfall,
    }
    _ensure_stats_list(pstate, GLOOM_SURGEON_STATS_KEY).append(record)
    _log_event(
        sink,
        intent.controller,
        GLOOM_SURGEON_EVENT,
        f"{GLOOM_SURGEON_NAME} prevented {prevented}/{amount} combat damage and exiled {len(exiled_refs)} card(s) from the top of library.",
        {
            "card": GLOOM_SURGEON_NAME,
            "controller": intent.controller,
            "source_ref": intent.source_ref,
            "damage_source_ref": intent.damage_source_ref,
            "original_amount": amount,
            "prevented_amount": prevented,
            "damage_dealt": damage_dealt,
            "damage_cant_be_prevented": bool(intent.damage_cant_be_prevented),
            "exiled_count": len(exiled_refs),
            "shortfall": shortfall,
        },
    )
    return record


# ---------------------------------------------------------------------------
# Unified intent executor
# ---------------------------------------------------------------------------


def execute_damage_redirect_shield_and_combat_damage_exile_mill_intent(
    sink: Any,
    intent: Any,
) -> bool:
    """Execute intents for Divine Deflection and Gloom Surgeon."""
    if isinstance(intent, DivineDeflectionIntent):
        _execute_divine_deflection(sink, intent)
        return True
    if isinstance(intent, GloomSurgeonIntent):
        _execute_gloom_surgeon(sink, intent)
        return True
    return False


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------


def bind_damage_redirect_shield_and_combat_damage_exile_mill_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in DAMAGE_REDIRECT_SHIELD_AND_COMBAT_DAMAGE_EXILE_MILL_OPS:
        return None
    controller = str(
        raw_effect.get("controller") or getattr(item, "controller", "") or ""
    )
    if not controller:
        raise SemanticNodeError(f"Missing controller for {op}")
    source_ref = str(
        raw_effect.get("source_ref") or getattr(item, "ref", "") or ""
    )
    bound = dict(raw_effect)
    bound["controller"] = controller
    bound["source_ref"] = source_ref

    item_ctx = getattr(item, "context", None)
    if op == DIVINE_DEFLECTION_OP:
        if isinstance(item_ctx, Mapping):
            for key in (
                "x_value",
                "target_ref",
                "target_kind",
                "turn_sequence",
                "had_target",
                "target_illegal",
            ):
                if key not in bound and key in item_ctx:
                    bound[key] = item_ctx[key]
        if "target_ref" not in bound:
            item_targets = getattr(item, "targets", None) or ()
            if item_targets:
                bound["target_ref"] = str(item_targets[0])
    elif op == GLOOM_SURGEON_OP:
        if isinstance(item_ctx, Mapping):
            for key in (
                "damage_amount",
                "damage_source_ref",
                "is_combat",
                "damage_cant_be_prevented",
            ):
                if key not in bound and key in item_ctx:
                    bound[key] = item_ctx[key]
    return bound


__all__: Sequence[str] = (
    "DAMAGE_REDIRECT_SHIELD_AND_COMBAT_DAMAGE_EXILE_MILL_INTENT_TYPES",
    "DAMAGE_REDIRECT_SHIELD_AND_COMBAT_DAMAGE_EXILE_MILL_OPS",
    "DIVINE_DEFLECTION_CAPABILITY",
    "DIVINE_DEFLECTION_DEALT_KEY",
    "DIVINE_DEFLECTION_EVENT",
    "DIVINE_DEFLECTION_HANDLER_ID",
    "DIVINE_DEFLECTION_NAME",
    "DIVINE_DEFLECTION_OP",
    "DIVINE_DEFLECTION_ORACLE_ID",
    "DIVINE_DEFLECTION_PREVENT_EVENT",
    "DIVINE_DEFLECTION_SHIELDS_KEY",
    "DIVINE_DEFLECTION_TEMPLATE_ID",
    "DivineDeflectionIntent",
    "GLOOM_SURGEON_CAPABILITY",
    "GLOOM_SURGEON_EVENT",
    "GLOOM_SURGEON_HANDLER_ID",
    "GLOOM_SURGEON_NAME",
    "GLOOM_SURGEON_OP",
    "GLOOM_SURGEON_ORACLE_ID",
    "GLOOM_SURGEON_STATS_KEY",
    "GLOOM_SURGEON_TEMPLATE_ID",
    "GloomSurgeonIntent",
    "active_divine_deflection_shields",
    "apply_divine_deflection_prevention",
    "bind_damage_redirect_shield_and_combat_damage_exile_mill_effect",
    "classify_target_kind",
    "execute_damage_redirect_shield_and_combat_damage_exile_mill_intent",
    "is_valid_damage_recipient",
    "legal_any_target_refs",
)
