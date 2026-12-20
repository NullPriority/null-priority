"""Stage B runtime handlers, intents, and stack binders for P2 Batch 5
``p2-sb-196`` (``p2-b5-16``).

Cards covered:
1. Helicarrier Strike (``ca3cda24-0ecd-4edf-b1b3-54311ad58a51``)
   - ``Teamwork 2`` (reuses ``TeamworkDeclaration`` from
     ``quorune.rules.casting.additional_tap_costs``)
   - ``Helicarrier Strike deals 2 damage to target attacking or blocking
     creature. If this spell was cast using teamwork, it deals 4 damage to
     that creature instead.``

2. Mister Hyde, Monster Within (``4a7c7ecc-df72-4da0-af35-dd0af58ec02c``)
   - ``At the beginning of your upkeep, choose one —
     • Put a +1/+1 counter on Mister Hyde.
     • Remove a counter from a creature you control. If you do, draw a card.``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Mapping

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError

if TYPE_CHECKING:
    from ..rules.casting.additional_tap_costs import TeamworkDeclaration

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

HELICARRIER_STRIKE_ORACLE_ID = "ca3cda24-0ecd-4edf-b1b3-54311ad58a51"
HELICARRIER_STRIKE_NAME = "Helicarrier Strike"
HELICARRIER_STRIKE_TEAMWORK_CAPABILITY = "keyword.teamwork.additional_tap_cost"
HELICARRIER_STRIKE_CAPABILITY = "spell.helicarrier_strike.teamwork_combat_damage"
HELICARRIER_STRIKE_TEAMWORK_TEMPLATE_ID = "p2-b5-16-helicarrier-strike-teamwork-v1"
HELICARRIER_STRIKE_TEMPLATE_ID = "p2-b5-16-helicarrier-strike-v1"
HELICARRIER_STRIKE_TEAMWORK_OP = "p2_b5_16_helicarrier_strike_teamwork"
HELICARRIER_STRIKE_OP = "p2_b5_16_helicarrier_strike"
HELICARRIER_STRIKE_HANDLER_ID = "choice.p2_b5_16.helicarrier_strike.v1"
HELICARRIER_STRIKE_DAMAGE_EVENT = "p2.b5_16.helicarrier_strike.damage"
HELICARRIER_STRIKE_TEAMWORK_EVENT = "p2.b5_16.helicarrier_strike.teamwork_paid"
HELICARRIER_STRIKE_THRESHOLD = 2
HELICARRIER_STRIKE_BASE_DAMAGE = 2
HELICARRIER_STRIKE_TEAMWORK_DAMAGE = 4

MISTER_HYDE_ORACLE_ID = "4a7c7ecc-df72-4da0-af35-dd0af58ec02c"
MISTER_HYDE_NAME = "Mister Hyde, Monster Within"
MISTER_HYDE_CAPABILITY = "trigger.upkeep.mister_hyde_modal_counter_or_draw"
MISTER_HYDE_TEMPLATE_ID = "p2-b5-16-mister-hyde-upkeep-v1"
MISTER_HYDE_UPKEEP_OP = "p2_b5_16_mister_hyde_upkeep"
MISTER_HYDE_REMOVE_OP = "p2_b5_16_mister_hyde_remove_counter"
MISTER_HYDE_UPKEEP_HANDLER_ID = "choice.p2_b5_16.mister_hyde_upkeep.v1"
MISTER_HYDE_REMOVE_HANDLER_ID = "choice.p2_b5_16.mister_hyde_remove_counter.v1"
MISTER_HYDE_ADD_COUNTER_EVENT = "p2.b5_16.mister_hyde.counter_added"
MISTER_HYDE_REMOVE_DRAW_EVENT = "p2.b5_16.mister_hyde.counter_removed_draw"

MISTER_HYDE_MODE_ADD = "add_counter"
MISTER_HYDE_MODE_REMOVE_DRAW = "remove_counter_draw"
MISTER_HYDE_MODES: tuple[str, str] = (
    MISTER_HYDE_MODE_ADD,
    MISTER_HYDE_MODE_REMOVE_DRAW,
)

PLUS_ONE_COUNTER = "+1/+1"

P2_B5_16_ORACLE_IDS: dict[str, str] = {
    HELICARRIER_STRIKE_NAME: HELICARRIER_STRIKE_ORACLE_ID,
    MISTER_HYDE_NAME: MISTER_HYDE_ORACLE_ID,
}

P2_B5_16_OPS: frozenset[str] = frozenset(
    {
        HELICARRIER_STRIKE_TEAMWORK_OP,
        HELICARRIER_STRIKE_OP,
        MISTER_HYDE_UPKEEP_OP,
        MISTER_HYDE_REMOVE_OP,
    }
)


# ---------------------------------------------------------------------------
# Shared helpers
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


def _effective_type_line(host_or_query: Any, card: Any) -> str:
    card_db = getattr(host_or_query, "card_db", None)
    if card_db is not None:
        try:
            rec = card_db.lookup(getattr(card, "printed_name", "") or "")
            if rec is not None and getattr(rec, "type_line", None):
                return str(rec.type_line)
        except Exception:
            pass
    tl = getattr(card, "type_line", None)
    if tl:
        return str(tl)
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping) and annotations.get("type_line"):
        return str(annotations["type_line"])
    return ""


def _is_creature(host_or_query: Any, card: Any) -> bool:
    tl = _effective_type_line(host_or_query, card)
    if tl:
        types, _subtypes, _supertypes = type_parts(tl)
        if "creature" in types:
            return True
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping) and annotations.get("is_creature"):
        return True
    return False


def _ensure_counters_dict(card: Any) -> dict[str, int]:
    counters = getattr(card, "counters", None)
    if counters is None or not isinstance(counters, dict):
        counters = {}
        try:
            card.counters = counters
        except Exception:
            pass
    return counters


def _positive_counter_types(card: Any) -> tuple[str, ...]:
    counters = getattr(card, "counters", None)
    if not isinstance(counters, Mapping):
        return ()
    return tuple(
        sorted(
            str(k)
            for k, v in counters.items()
            if isinstance(v, (int, float)) and not isinstance(v, bool) and v > 0
        )
    )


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
        return
    state = _resolve_state(sink)
    events = getattr(state, "events", None)
    if isinstance(events, list):
        from ..model import Event

        events.append(
            Event(
                event_id=len(events) + 1,
                revision=0,
                turn_sequence=_current_turn_sequence(state),
                active_player=str(getattr(state, "active_player", actor) or actor),
                phase=str(getattr(state, "phase", "") or ""),
                step=str(getattr(state, "step", "") or ""),
                actor=actor,
                code=code,
                summary=summary,
                details=dict(details),
            )
        )


def _combat_object_ids(state: Any) -> set[str]:
    """Collect object IDs currently attacking or blocking on ``state``."""
    ids: set[str] = set()
    combat = getattr(state, "combat", None)
    if combat is not None:
        if isinstance(combat, Mapping):
            attackers = combat.get("attackers") or ()
            blockers = combat.get("blockers") or ()
        else:
            attackers = getattr(combat, "attackers", None) or ()
            blockers = getattr(combat, "blockers", None) or ()
        if isinstance(attackers, Mapping):
            ids.update(str(k) for k in attackers.keys())
        else:
            for entry in attackers:
                oid = getattr(entry, "object_id", None) or entry
                if oid:
                    ids.add(str(oid))
        if isinstance(blockers, Mapping):
            for k, v in blockers.items():
                if isinstance(v, (list, tuple, set, frozenset)):
                    # attacker -> [blocker_ids] mapping
                    for b in v:
                        if b:
                            ids.add(str(b))
                elif k:
                    ids.add(str(k))
        else:
            for entry in blockers:
                oid = getattr(entry, "object_id", None) or entry
                if oid:
                    ids.add(str(oid))
    # Also respect per-card combat annotations used in unit tests / adapters.
    cards = getattr(state, "cards", None) or {}
    for oid, card in cards.items():
        if getattr(card, "zone", None) != "battlefield":
            continue
        ann = getattr(card, "annotations", None)
        if isinstance(ann, Mapping):
            if ann.get("attacking") or ann.get("blocking"):
                ids.add(str(oid))
        if getattr(card, "attacking", False) or getattr(card, "blocking", False):
            ids.add(str(oid))
    return ids


def legal_attacking_or_blocking_creatures(host_or_query: Any) -> tuple[Any, ...]:
    """Return attacking or blocking creatures currently on the battlefield."""
    state = _resolve_state(host_or_query)
    combat_ids = _combat_object_ids(state)
    cards = getattr(state, "cards", None) or {}
    found: list[Any] = []
    for oid, card in cards.items():
        if getattr(card, "zone", None) != "battlefield":
            continue
        if str(oid) not in combat_ids and str(getattr(card, "ref", "")) not in combat_ids:
            continue
        if not _is_creature(host_or_query, card):
            continue
        found.append(card)
    found.sort(key=lambda c: str(getattr(c, "ref", "") or getattr(c, "object_id", "")))
    return tuple(found)


def legal_creatures_with_counters(host_or_query: Any, controller: str) -> tuple[Any, ...]:
    """Return creatures on the battlefield controlled by ``controller`` that have >= 1 counter."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    found: list[Any] = []
    for card in cards.values():
        if getattr(card, "zone", None) != "battlefield":
            continue
        if str(getattr(card, "controller", "") or "") != controller:
            continue
        if not _is_creature(host_or_query, card):
            continue
        if not _positive_counter_types(card):
            continue
        found.append(card)
    found.sort(key=lambda c: str(getattr(c, "ref", "") or getattr(c, "object_id", "")))
    return tuple(found)


# ---------------------------------------------------------------------------
# Teamwork helpers (reusing TeamworkDeclaration)
# ---------------------------------------------------------------------------

def build_teamwork_declaration(
    tap_cards: tuple[Any, ...] | list[Any] = (),
    *,
    threshold: int = HELICARRIER_STRIKE_THRESHOLD,
) -> "TeamworkDeclaration":
    """Build an immutable ``TeamworkDeclaration`` from selected permanent cards."""
    from ..rules.activation_costs import FixedTapCostCandidate
    from ..rules.casting.additional_tap_costs import TeamworkDeclaration

    cards = tuple(tap_cards)
    if not cards:
        return TeamworkDeclaration(threshold=threshold, declared=False, identities=())
    identities = tuple(
        FixedTapCostCandidate(
            object_id=str(getattr(c, "object_id", "")),
            object_ref=str(getattr(c, "ref", "")),
            logical_object_id=str(
                getattr(c, "logical_object_id", "") or getattr(c, "object_id", "")
            ),
        )
        for c in cards
    )
    return TeamworkDeclaration(
        threshold=threshold,
        declared=True,
        identities=identities,
    )


def pay_teamwork_cost(
    host: Any,
    seat: str,
    source: Any,
    declaration: "TeamworkDeclaration",
) -> tuple[Any, ...]:
    """Validate and pay a ``TeamworkDeclaration`` using live power at cast time.

    Delegates identity & power validation to ``TeamworkDeclaration.payment``,
    taps each selected creature, and logs the payment event.
    """
    from ..rules.casting.additional_tap_costs import TeamworkDeclaration

    if not isinstance(declaration, TeamworkDeclaration):
        raise SemanticNodeError("Teamwork cost requires a TeamworkDeclaration")
    selected = declaration.payment(host, seat, source)
    for card in selected:
        try:
            card.tapped = True
        except Exception:
            pass
    if selected:
        _log_event(
            host,
            seat,
            HELICARRIER_STRIKE_TEAMWORK_EVENT,
            f"{HELICARRIER_STRIKE_NAME}: paid Teamwork {declaration.threshold} by tapping {len(selected)} creature(s)",
            {
                "source_ref": str(getattr(source, "ref", "") or ""),
                "threshold": declaration.threshold,
                "tapped_refs": [str(getattr(c, "ref", "")) for c in selected],
            },
        )
    return selected


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class HelicarrierStrikeIntent:
    actor: str
    source_ref: str
    source_object_id: str | None
    target_ref: str
    used_teamwork: bool
    teamwork_threshold: int = HELICARRIER_STRIKE_THRESHOLD
    tapped_refs: tuple[str, ...] = ()
    turn_sequence: int = 0


@dataclass(frozen=True, slots=True)
class MisterHydeUpkeepIntent:
    actor: str
    source_ref: str
    source_object_id: str | None
    mode: str
    creature_ref: str | None = None
    counter_type: str | None = None
    turn_sequence: int = 0


P2_B5_16_INTENT_TYPES = (
    HelicarrierStrikeIntent,
    MisterHydeUpkeepIntent,
)


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------

def bind_p2_b5_16_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B5_16_OPS:
        return None
    if raw_effect.get("p2_b5_16_version") != 1:
        raise SemanticNodeError(f"Unsupported p2_b5_16_version for op {op!r}")

    actor = str(
        getattr(item, "controller", None)
        or raw_effect.get("_actor")
        or ""
    )
    source_oid = getattr(item, "source_object_id", None)
    source_ref = str(raw_effect.get("_source_ref") or "")
    if not source_ref and source_oid:
        state = _resolve_state(host)
        src_card = (getattr(state, "cards", None) or {}).get(source_oid)
        if src_card is not None:
            source_ref = str(getattr(src_card, "ref", "") or "")
    if not source_ref:
        source_ref = str(getattr(item, "ref", "") or "")

    bound: dict[str, Any] = dict(raw_effect)
    bound["_actor"] = actor
    bound["_source_ref"] = source_ref
    bound["_source_object_id"] = str(source_oid) if source_oid else None

    ctx = getattr(item, "context", None) or {}
    if isinstance(ctx, Mapping):
        if op == HELICARRIER_STRIKE_OP:
            from ..rules.casting.additional_tap_costs import TeamworkDeclaration

            # Propagate immutable TeamworkDeclaration from stack item context if present.
            decl = ctx.get("teamwork_declaration")
            if isinstance(decl, TeamworkDeclaration):
                bound["_used_teamwork"] = decl.declared
                bound["_teamwork_threshold"] = decl.threshold
                bound["_tapped_refs"] = tuple(r.object_ref for r in decl.identities)
            elif "used_teamwork" in ctx:
                bound["_used_teamwork"] = bool(ctx["used_teamwork"])
            if "target_ref" in ctx and "target_ref" not in bound:
                bound["target_ref"] = str(ctx["target_ref"])
        elif op in (MISTER_HYDE_UPKEEP_OP, MISTER_HYDE_REMOVE_OP):
            if "mode" in ctx and "mode" not in bound:
                bound["mode"] = str(ctx["mode"])
            if "creature_ref" in ctx and "creature_ref" not in bound:
                bound["creature_ref"] = str(ctx["creature_ref"])
            if "counter_type" in ctx and "counter_type" not in bound:
                bound["counter_type"] = str(ctx["counter_type"])

    return bound


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def _deal_damage_to_creature(sink: Any, target: Any, amount: int) -> None:
    deal_fn = getattr(sink, "deal_damage", None)
    if callable(deal_fn):
        try:
            deal_fn(target.object_id, amount)
            return
        except TypeError:
            pass
    current = int(getattr(target, "marked_damage", 0) or 0)
    target.marked_damage = current + amount


def _draw_one_card(sink: Any, state: Any, seat: str) -> str | None:
    draw_fn = getattr(sink, "draw_cards", None)
    if callable(draw_fn):
        try:
            result = draw_fn(seat, 1)
            if isinstance(result, (list, tuple)) and result:
                return str(result[0])
            return None
        except Exception:
            pass
    players = getattr(state, "players", None) or {}
    player = players.get(seat)
    if player is None:
        return None
    zones = getattr(player, "zones", None) or {}
    lib = zones.get("library")
    hand = zones.get("hand")
    if not isinstance(lib, list) or not isinstance(hand, list) or not lib:
        return None
    oid = lib.pop(0)
    hand.append(oid)
    card = (getattr(state, "cards", None) or {}).get(oid)
    if card is not None:
        try:
            card.zone = "hand"
        except Exception:
            pass
        return str(getattr(card, "ref", oid))
    return str(oid)


def _execute_helicarrier_strike(
    sink: Any,
    intent: HelicarrierStrikeIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.actor
    target = _card_by_ref(state, intent.target_ref)
    legal_refs = {
        str(getattr(c, "ref", "")) for c in legal_attacking_or_blocking_creatures(sink)
    }
    if (
        target is None
        or getattr(target, "zone", None) != "battlefield"
        or str(getattr(target, "ref", "")) not in legal_refs
    ):
        details = {
            "source_ref": intent.source_ref,
            "target_ref": intent.target_ref,
            "used_teamwork": intent.used_teamwork,
            "damage": 0,
            "fizzled": True,
            "reason": "target_no_longer_attacking_or_blocking",
            "turn_sequence": intent.turn_sequence,
        }
        return actor, details

    amount = (
        HELICARRIER_STRIKE_TEAMWORK_DAMAGE
        if intent.used_teamwork
        else HELICARRIER_STRIKE_BASE_DAMAGE
    )
    _deal_damage_to_creature(sink, target, amount)
    details = {
        "source_ref": intent.source_ref,
        "target_ref": str(getattr(target, "ref", "") or intent.target_ref),
        "target_object_id": str(getattr(target, "object_id", "") or ""),
        "used_teamwork": intent.used_teamwork,
        "teamwork_threshold": intent.teamwork_threshold,
        "tapped_refs": list(intent.tapped_refs),
        "damage": amount,
        "marked_damage_after": int(getattr(target, "marked_damage", 0) or 0),
        "fizzled": False,
        "turn_sequence": intent.turn_sequence,
    }
    _log_event(
        sink,
        actor,
        HELICARRIER_STRIKE_DAMAGE_EVENT,
        f"{HELICARRIER_STRIKE_NAME}: dealt {amount} damage to {getattr(target, 'printed_name', target.ref)}"
        + (" (teamwork)" if intent.used_teamwork else ""),
        details,
    )
    return actor, details


def _execute_mister_hyde_upkeep(
    sink: Any,
    intent: MisterHydeUpkeepIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.actor

    if intent.mode == MISTER_HYDE_MODE_ADD:
        source = _card_by_object_id_or_ref(
            state, intent.source_object_id or intent.source_ref
        )
        if source is None or getattr(source, "zone", None) != "battlefield":
            details = {
                "source_ref": intent.source_ref,
                "mode": MISTER_HYDE_MODE_ADD,
                "counter_added": False,
                "reason": "source_left_battlefield",
                "turn_sequence": intent.turn_sequence,
            }
            return actor, details
        counters = _ensure_counters_dict(source)
        before = int(counters.get(PLUS_ONE_COUNTER, 0) or 0)
        after = before + 1
        counters[PLUS_ONE_COUNTER] = after
        details = {
            "source_ref": str(getattr(source, "ref", "") or intent.source_ref),
            "object_id": str(getattr(source, "object_id", "") or ""),
            "mode": MISTER_HYDE_MODE_ADD,
            "counter_type": PLUS_ONE_COUNTER,
            "counters_before": before,
            "counters_after": after,
            "counter_added": True,
            "turn_sequence": intent.turn_sequence,
        }
        _log_event(
            sink,
            actor,
            MISTER_HYDE_ADD_COUNTER_EVENT,
            f"{MISTER_HYDE_NAME}: put a +1/+1 counter on itself ({before} -> {after})",
            details,
        )
        return actor, details

    if intent.mode == MISTER_HYDE_MODE_REMOVE_DRAW:
        if not intent.creature_ref:
            details = {
                "source_ref": intent.source_ref,
                "mode": MISTER_HYDE_MODE_REMOVE_DRAW,
                "counter_removed": False,
                "card_drawn": False,
                "reason": "no_creature_with_counters",
                "turn_sequence": intent.turn_sequence,
            }
            return actor, details

        creature = _card_by_ref(state, intent.creature_ref)
        if (
            creature is None
            or getattr(creature, "zone", None) != "battlefield"
            or str(getattr(creature, "controller", "") or "") != actor
        ):
            details = {
                "source_ref": intent.source_ref,
                "creature_ref": intent.creature_ref,
                "mode": MISTER_HYDE_MODE_REMOVE_DRAW,
                "counter_removed": False,
                "card_drawn": False,
                "reason": "creature_no_longer_legal",
                "turn_sequence": intent.turn_sequence,
            }
            return actor, details

        pos_types = _positive_counter_types(creature)
        if not pos_types:
            details = {
                "source_ref": intent.source_ref,
                "creature_ref": intent.creature_ref,
                "mode": MISTER_HYDE_MODE_REMOVE_DRAW,
                "counter_removed": False,
                "card_drawn": False,
                "reason": "no_counters_remaining",
                "turn_sequence": intent.turn_sequence,
            }
            return actor, details

        chosen_type = (
            intent.counter_type
            if intent.counter_type and intent.counter_type in pos_types
            else pos_types[0]
        )
        counters = _ensure_counters_dict(creature)
        before = int(counters.get(chosen_type, 0) or 0)
        if before < 1:
            details = {
                "source_ref": intent.source_ref,
                "creature_ref": intent.creature_ref,
                "mode": MISTER_HYDE_MODE_REMOVE_DRAW,
                "counter_removed": False,
                "card_drawn": False,
                "reason": "no_counters_remaining",
                "turn_sequence": intent.turn_sequence,
            }
            return actor, details

        after = before - 1
        if after > 0:
            counters[chosen_type] = after
        else:
            counters.pop(chosen_type, None)

        drawn_ref = _draw_one_card(sink, state, actor)
        details = {
            "source_ref": intent.source_ref,
            "creature_ref": str(getattr(creature, "ref", "") or intent.creature_ref),
            "mode": MISTER_HYDE_MODE_REMOVE_DRAW,
            "counter_type": chosen_type,
            "counters_before": before,
            "counters_after": after,
            "counter_removed": True,
            "card_drawn": True,
            "drawn_ref": drawn_ref,
            "turn_sequence": intent.turn_sequence,
        }
        _log_event(
            sink,
            actor,
            MISTER_HYDE_REMOVE_DRAW_EVENT,
            f"{MISTER_HYDE_NAME}: removed a {chosen_type} counter from {getattr(creature, 'printed_name', creature.ref)} and drew a card",
            details,
        )
        return actor, details

    raise SemanticNodeError(f"Unsupported Mister Hyde mode: {intent.mode!r}")


def execute_p2_b5_16_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, HelicarrierStrikeIntent):
        return _execute_helicarrier_strike(sink, intent)
    if isinstance(intent, MisterHydeUpkeepIntent):
        return _execute_mister_hyde_upkeep(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b5_16 intent: {type(intent).__name__}")
