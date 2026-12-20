"""Stage B runtime handlers, intents, and stack binders for P2 Batch 4
``p2-sb-145`` (``p2-b4-25``).

Cards covered:
1. Tromokratis (``9aa2f27b-4c00-44c1-8bc4-014350f05b6d``, BNG/CMR/etc.)
   - ``Tromokratis has hexproof unless it's attacking or blocking.``
   - ``Tromokratis can't be blocked unless all creatures defending player
     controls block it.``

2. Open into Wonder (``d9688f6e-7163-408b-b32b-b9645aed1f8c``, AKH/etc.)
   - ``X target creatures can't be blocked this turn. Until end of turn, those
     creatures gain "Whenever this creature deals combat damage to a player,
     draw a card."``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterable, Mapping

from ..characteristic_evaluation import type_parts
from ..continuous_effect_model import (
    ContinuousEffectDuration,
    ContinuousOperation,
    Layer,
)
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

TROMOKRATIS_ORACLE_ID = "9aa2f27b-4c00-44c1-8bc4-014350f05b6d"
TROMOKRATIS_NAME = "Tromokratis"
TROMOKRATIS_HEXPROOF_CAPABILITY = (
    "static.tromokratis.hexproof_unless_attacking_or_blocking"
)
TROMOKRATIS_HEXPROOF_TEMPLATE_ID = "p2-b4-25-tromokratis-conditional-hexproof-v1"
TROMOKRATIS_HEXPROOF_OP = "p2_b4_25_tromokratis_conditional_hexproof"
TROMOKRATIS_HEXPROOF_HANDLER_ID = "choice.p2_b4_25.tromokratis_conditional_hexproof.v1"
TROMOKRATIS_HEXPROOF_EVENT = "p2.b4_25.tromokratis.conditional_hexproof"

TROMOKRATIS_ALL_BLOCK_CAPABILITY = (
    "static.tromokratis.cant_be_blocked_unless_all_block"
)
TROMOKRATIS_ALL_BLOCK_TEMPLATE_ID = "p2-b4-25-tromokratis-all-block-restriction-v1"
TROMOKRATIS_ALL_BLOCK_OP = "p2_b4_25_tromokratis_all_block_restriction"
TROMOKRATIS_ALL_BLOCK_HANDLER_ID = "choice.p2_b4_25.tromokratis_all_block_restriction.v1"
TROMOKRATIS_ALL_BLOCK_EVENT = "p2.b4_25.tromokratis.all_block_restriction"
TROMOKRATIS_STATE_STATS_KEY = "p2_b4_25_tromokratis_static_states"

OPEN_INTO_WONDER_ORACLE_ID = "d9688f6e-7163-408b-b32b-b9645aed1f8c"
OPEN_INTO_WONDER_NAME = "Open into Wonder"
OPEN_INTO_WONDER_CAPABILITY = (
    "spell.open_into_wonder.x_targets_unblockable_combat_draw"
)
OPEN_INTO_WONDER_TEMPLATE_ID = "p2-b4-25-open-into-wonder-v1"
OPEN_INTO_WONDER_OP = "p2_b4_25_open_into_wonder"
OPEN_INTO_WONDER_HANDLER_ID = "choice.p2_b4_25.open_into_wonder.v1"
OPEN_INTO_WONDER_EVENT = "p2.b4_25.open_into_wonder.resolved"
OPEN_INTO_WONDER_DRAW_EVENT = "p2.b4_25.open_into_wonder.combat_damage_draw"
OPEN_INTO_WONDER_STATS_KEY = "p2_b4_25_open_into_wonder_riders"
OPEN_INTO_WONDER_ANNOTATION = "p2_b4_25_open_into_wonder"
OPEN_INTO_WONDER_GRANTED_ABILITY = (
    'Whenever this creature deals combat damage to a player, draw a card.'
)

P2_B4_25_ORACLE_IDS: dict[str, str] = {
    TROMOKRATIS_NAME: TROMOKRATIS_ORACLE_ID,
    OPEN_INTO_WONDER_NAME: OPEN_INTO_WONDER_ORACLE_ID,
}

P2_B4_25_OPS: frozenset[str] = frozenset(
    {
        TROMOKRATIS_HEXPROOF_OP,
        TROMOKRATIS_ALL_BLOCK_OP,
        OPEN_INTO_WONDER_OP,
    }
)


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
    return next(
        (card for card in state.cards.values() if card.ref == ref),
        None,
    )


def _card_by_object_id_or_ref(host_or_query: Any, identifier: str) -> Any | None:
    if not identifier:
        return None
    state = _resolve_state(host_or_query)
    card = state.cards.get(identifier)
    if card is not None:
        return card
    return _card_by_ref(host_or_query, identifier)


def _card_type_line(host_or_query: Any, card: Any) -> str:
    eff = getattr(host_or_query, "_effective_card_data", None)
    if callable(eff):
        data = eff(card)
        if isinstance(data, Mapping):
            tl = data.get("type_line")
            if isinstance(tl, str) and tl.strip():
                return tl
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        tl = ann.get("type_line")
        if isinstance(tl, str) and tl.strip():
            return tl
    tl = getattr(card, "type_line", None)
    if isinstance(tl, str) and tl.strip():
        return tl
    return ""


def _is_creature(host_or_query: Any, card: Any) -> bool:
    tl = _card_type_line(host_or_query, card)
    if not tl:
        return False
    types, _subtypes, _supertypes = type_parts(tl)
    return "creature" in types


def _on_battlefield(card: Any) -> bool:
    return getattr(card, "zone", None) == "battlefield"


def _card_controller(card: Any) -> str:
    return str(getattr(card, "controller", None) or getattr(card, "owner", None) or "")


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
        return
    state = _resolve_state(sink)
    events = getattr(state, "events", None)
    if isinstance(events, list):
        from ..events import Event

        events.append(
            Event(
                code=code,
                summary=summary,
                details=dict(details),
                turn_sequence=_current_turn_sequence(state),
            )
        )


def _ensure_annotations_list(state: Any) -> list[dict[str, Any]]:
    annotations = getattr(state, "annotations", None)
    if not isinstance(annotations, list):
        annotations = list(annotations or ())
        state.annotations = annotations
    return annotations


def _ensure_stats_list(player_state: Any, key: str) -> list[dict[str, Any]]:
    stats = getattr(player_state, "stats", None)
    if not isinstance(stats, dict):
        stats = dict(stats or {})
        player_state.stats = stats
    entries = stats.get(key)
    if not isinstance(entries, list):
        entries = list(entries or ())
        stats[key] = entries
    return entries


def _combat_member_identifiers(container: Any) -> set[str]:
    ids: set[str] = set()
    if container is None:
        return ids
    if isinstance(container, Mapping):
        for k, v in container.items():
            if k:
                ids.add(str(k))
            if isinstance(v, (list, tuple, set, frozenset)):
                for item in v:
                    if item:
                        ids.add(str(item))
            elif isinstance(v, str) and v:
                ids.add(v)
        return ids
    if isinstance(container, (list, tuple, set, frozenset)):
        for item in container:
            if item:
                ids.add(str(item))
    return ids


# ---------------------------------------------------------------------------
# Battlefield & Combat Queries
# ---------------------------------------------------------------------------

def legal_battlefield_creatures(host_or_query: Any) -> tuple[Any, ...]:
    """Return all creature permanents currently on the battlefield."""
    state = _resolve_state(host_or_query)
    creatures = [
        card
        for card in state.cards.values()
        if _on_battlefield(card) and _is_creature(host_or_query, card)
    ]
    creatures.sort(key=lambda c: str(getattr(c, "ref", "")))
    return tuple(creatures)


def defending_player_creatures(
    host_or_query: Any,
    defending_player: str,
) -> tuple[Any, ...]:
    """Return all creature permanents on the battlefield controlled by
    ``defending_player``.
    """
    return tuple(
        card
        for card in legal_battlefield_creatures(host_or_query)
        if _card_controller(card) == defending_player
    )


def is_card_attacking_or_blocking(host_or_query: Any, card_ref: str) -> bool:
    """Return True if the card identified by ``card_ref`` is currently
    declared as an attacker or blocker in combat.
    """
    card = _card_by_ref(host_or_query, card_ref)
    if card is None or not _on_battlefield(card):
        return False
    keys = {str(card.ref), str(getattr(card, "object_id", "") or "")}
    keys.discard("")

    state = _resolve_state(host_or_query)
    combat = getattr(state, "combat", None)
    if combat is not None:
        if keys & _combat_member_identifiers(getattr(combat, "attackers", None)):
            return True
        if keys & _combat_member_identifiers(getattr(combat, "blockers", None)):
            return True
        if isinstance(combat, Mapping):
            if keys & _combat_member_identifiers(combat.get("attackers")):
                return True
            if keys & _combat_member_identifiers(combat.get("blockers")):
                return True

    if keys & _combat_member_identifiers(getattr(state, "attackers", None)):
        return True
    if keys & _combat_member_identifiers(getattr(state, "blockers", None)):
        return True

    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        if bool(ann.get("attacking")) or bool(ann.get("blocking")):
            return True
    return False


def tromokratis_has_hexproof(host_or_query: Any, card_ref: str) -> bool:
    """Tromokratis has hexproof unless it's attacking or blocking."""
    card = _card_by_ref(host_or_query, card_ref)
    if card is None or not _on_battlefield(card):
        return False
    return not is_card_attacking_or_blocking(host_or_query, card_ref)


def tromokratis_block_assignment_is_legal(
    host_or_query: Any,
    attacker_ref: str,
    defending_player: str,
    blocker_refs: Iterable[str],
) -> bool:
    """CR 509.1b: Tromokratis can't be blocked unless all creatures defending
    player controls block it.

    Declaring zero blockers is always legal; declaring one or more blockers is
    legal only when every creature controlled by ``defending_player`` on the
    battlefield is assigned to block ``attacker_ref``.
    """
    attacker = _card_by_ref(host_or_query, attacker_ref)
    if attacker is None or not _on_battlefield(attacker):
        return True

    declared: set[str] = set()
    for b in blocker_refs:
        if not b:
            continue
        bcard = _card_by_object_id_or_ref(host_or_query, str(b))
        if bcard is not None:
            declared.add(str(bcard.ref))
        else:
            declared.add(str(b))

    if not declared:
        return True

    required = {
        str(card.ref)
        for card in defending_player_creatures(host_or_query, defending_player)
    }
    return required.issubset(declared)


# ---------------------------------------------------------------------------
# Open into Wonder CR 400.7-aware rider queries
# ---------------------------------------------------------------------------

def open_into_wonder_riders_for_creature(
    host_or_query: Any,
    card_ref: str,
    *,
    turn_sequence: int | None = None,
) -> tuple[dict[str, Any], ...]:
    """Return active Open into Wonder riders for the exact object instance
    matching ``card_ref`` (CR 400.7: matches both ``ref`` and ``object_id``)
    for the given (or current) turn sequence.
    """
    card = _card_by_ref(host_or_query, card_ref)
    if card is None or not _on_battlefield(card):
        return ()
    obj_id = str(getattr(card, "object_id", "") or "")
    state = _resolve_state(host_or_query)
    t_seq = _current_turn_sequence(state) if turn_sequence is None else turn_sequence

    active: list[dict[str, Any]] = []
    players = getattr(state, "players", None) or {}
    for pstate in players.values():
        stats = getattr(pstate, "stats", None)
        if not isinstance(stats, Mapping):
            continue
        entries = stats.get(OPEN_INTO_WONDER_STATS_KEY)
        if not isinstance(entries, list):
            continue
        for entry in entries:
            if not isinstance(entry, Mapping):
                continue
            if entry.get("card_ref") != card.ref:
                continue
            if entry.get("object_id") != obj_id:
                continue
            if entry.get("turn_sequence") != t_seq:
                continue
            active.append(dict(entry))
    return tuple(active)


def card_cant_be_blocked_this_turn(
    host_or_query: Any,
    card_ref: str,
    *,
    turn_sequence: int | None = None,
) -> bool:
    """Return True if an active Open into Wonder rider makes ``card_ref``
    unblockable this turn.
    """
    riders = open_into_wonder_riders_for_creature(
        host_or_query,
        card_ref,
        turn_sequence=turn_sequence,
    )
    return any(bool(r.get("cant_be_blocked")) for r in riders)


def plan_open_into_wonder_combat_damage_triggers(
    host_or_query: Any,
    *,
    source_ref: str,
    damaged_player: str,
    combat_damage_amount: int,
    turn_sequence: int | None = None,
) -> tuple[dict[str, Any], ...]:
    """Plan triggered abilities granted by Open into Wonder when a creature
    deals combat damage to a player (CR 603.2).
    """
    if combat_damage_amount <= 0 or not damaged_player:
        return ()
    card = _card_by_ref(host_or_query, source_ref)
    if card is None or not _on_battlefield(card):
        return ()
    riders = open_into_wonder_riders_for_creature(
        host_or_query,
        source_ref,
        turn_sequence=turn_sequence,
    )
    controller = _card_controller(card)
    triggers: list[dict[str, Any]] = []
    for idx, rider in enumerate(riders):
        if not rider.get("draw_on_combat_damage_to_player"):
            continue
        triggers.append(
            {
                "kind": "open_into_wonder_combat_damage_draw",
                "trigger_index": idx,
                "source_ref": card.ref,
                "object_id": str(getattr(card, "object_id", "") or ""),
                "controller": controller,
                "damaged_player": damaged_player,
                "combat_damage_amount": int(combat_damage_amount),
                "granted_by": rider.get("source_ref", ""),
                "turn_sequence": rider.get("turn_sequence"),
            }
        )
    return tuple(triggers)


def _draw_one_card(sink: Any, controller: str) -> str | None:
    draw_fn = getattr(sink, "draw_card", None)
    if callable(draw_fn):
        drawn = draw_fn(controller)
        return str(getattr(drawn, "ref", drawn)) if drawn is not None else None
    state = _resolve_state(sink)
    player = (getattr(state, "players", None) or {}).get(controller)
    if player is None:
        return None
    zones = getattr(player, "zones", None) or {}
    library = zones.get("library")
    if not library:
        return None
    card_id = library[0]
    card = state.cards.get(card_id) or _card_by_ref(state, card_id)
    if card is None:
        return None
    move_fn = getattr(sink, "move_card", None)
    if callable(move_fn):
        move_fn(card.object_id, "hand", controller=controller)
    else:
        library.pop(0)
        hand = zones.setdefault("hand", [])
        hand.append(card.object_id)
        card.zone = "hand"
    return str(card.ref)


def resolve_open_into_wonder_combat_damage_draw(
    sink: Any,
    *,
    source_ref: str,
    damaged_player: str,
    combat_damage_amount: int = 1,
    turn_sequence: int | None = None,
) -> dict[str, Any]:
    """Resolve all active Open into Wonder combat-damage-to-player draw
    triggers on ``source_ref``.
    """
    triggers = plan_open_into_wonder_combat_damage_triggers(
        sink,
        source_ref=source_ref,
        damaged_player=damaged_player,
        combat_damage_amount=combat_damage_amount,
        turn_sequence=turn_sequence,
    )
    drawn_refs: list[str] = []
    controller = triggers[0]["controller"] if triggers else ""
    for trig in triggers:
        drawn_ref = _draw_one_card(sink, trig["controller"])
        if drawn_ref is not None:
            drawn_refs.append(drawn_ref)
    details = {
        "source_ref": source_ref,
        "damaged_player": damaged_player,
        "controller": controller,
        "combat_damage_amount": int(combat_damage_amount),
        "trigger_count": len(triggers),
        "drawn_refs": tuple(drawn_refs),
    }
    if triggers:
        _log_event(
            sink,
            controller,
            OPEN_INTO_WONDER_DRAW_EVENT,
            f"{OPEN_INTO_WONDER_NAME}: drew {len(drawn_refs)} card(s) from combat damage trigger on {source_ref}",
            details,
        )
    return details


def clear_expired_open_into_wonder_riders(
    state: Any,
    *,
    current_turn_sequence: int,
) -> int:
    """Remove Open into Wonder riders from earlier turns across all players."""
    removed = 0
    players = getattr(state, "players", None) or {}
    for pstate in players.values():
        stats = getattr(pstate, "stats", None)
        if not isinstance(stats, dict):
            continue
        entries = stats.get(OPEN_INTO_WONDER_STATS_KEY)
        if not isinstance(entries, list):
            continue
        kept = [
            e
            for e in entries
            if isinstance(e, Mapping)
            and e.get("turn_sequence") == current_turn_sequence
        ]
        removed += len(entries) - len(kept)
        stats[OPEN_INTO_WONDER_STATS_KEY] = kept
    return removed


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class TromokratisConditionalHexproofIntent:
    actor: str
    source_ref: str


@dataclass(frozen=True, slots=True)
class TromokratisAllBlockRestrictionIntent:
    actor: str
    source_ref: str
    defending_player: str = ""
    assigned_blocker_refs: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class OpenIntoWonderIntent:
    actor: str
    source_ref: str
    x_value: int
    target_refs: tuple[str, ...]
    turn_sequence: int


P2_B4_25_INTENT_TYPES: tuple[type, ...] = (
    TromokratisConditionalHexproofIntent,
    TromokratisAllBlockRestrictionIntent,
    OpenIntoWonderIntent,
)


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b4_25_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B4_25_OPS:
        return None
    if raw_effect.get("p2_b4_25_version") != 1:
        raise SemanticNodeError(f"Unsupported p2_b4_25_version for {op}")

    actor = str(
        raw_effect.get("_actor")
        or getattr(item, "controller", None)
        or ""
    )
    source_ref = str(
        raw_effect.get("_source_ref")
        or getattr(item, "source_object_id", None)
        or getattr(item, "ref", None)
        or ""
    )
    bound = dict(raw_effect)
    bound["_actor"] = actor
    bound["_source_ref"] = source_ref

    if op == OPEN_INTO_WONDER_OP:
        ctx = getattr(item, "context", None) or {}
        if "x_value" not in bound and "x_value" in ctx:
            bound["x_value"] = int(ctx["x_value"])
        if "target_refs" not in bound and "target_refs" in ctx:
            bound["target_refs"] = tuple(str(r) for r in ctx["target_refs"])
    elif op == TROMOKRATIS_ALL_BLOCK_OP:
        ctx = getattr(item, "context", None) or {}
        if "defending_player" not in bound and "defending_player" in ctx:
            bound["defending_player"] = str(ctx["defending_player"])
        if "assigned_blocker_refs" not in bound and "assigned_blocker_refs" in ctx:
            bound["assigned_blocker_refs"] = tuple(
                str(r) for r in ctx["assigned_blocker_refs"]
            )
    return bound


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def _execute_tromokratis_hexproof(
    sink: Any,
    intent: TromokratisConditionalHexproofIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    attacking_or_blocking = is_card_attacking_or_blocking(sink, intent.source_ref)
    has_hexproof = tromokratis_has_hexproof(sink, intent.source_ref)

    player = (getattr(state, "players", None) or {}).get(intent.actor)
    if player is not None:
        entries = _ensure_stats_list(player, TROMOKRATIS_STATE_STATS_KEY)
        entries.append(
            {
                "ability": "conditional_hexproof",
                "source_ref": intent.source_ref,
                "is_attacking_or_blocking": attacking_or_blocking,
                "has_hexproof": has_hexproof,
                "turn_sequence": _current_turn_sequence(state),
            }
        )

    details = {
        "source_ref": intent.source_ref,
        "is_attacking_or_blocking": attacking_or_blocking,
        "has_hexproof": has_hexproof,
    }
    _log_event(
        sink,
        intent.actor,
        TROMOKRATIS_HEXPROOF_EVENT,
        f"{TROMOKRATIS_NAME}: hexproof={has_hexproof} (attacking_or_blocking={attacking_or_blocking})",
        details,
    )
    return intent.actor, details


def _execute_tromokratis_all_block(
    sink: Any,
    intent: TromokratisAllBlockRestrictionIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    required_refs = (
        tuple(
            str(c.ref)
            for c in defending_player_creatures(sink, intent.defending_player)
        )
        if intent.defending_player
        else ()
    )
    is_legal = (
        tromokratis_block_assignment_is_legal(
            sink,
            intent.source_ref,
            intent.defending_player,
            intent.assigned_blocker_refs,
        )
        if intent.defending_player
        else True
    )

    player = (getattr(state, "players", None) or {}).get(intent.actor)
    if player is not None:
        entries = _ensure_stats_list(player, TROMOKRATIS_STATE_STATS_KEY)
        entries.append(
            {
                "ability": "all_block_restriction",
                "source_ref": intent.source_ref,
                "defending_player": intent.defending_player,
                "required_blocker_refs": list(required_refs),
                "assigned_blocker_refs": list(intent.assigned_blocker_refs),
                "is_legal_block": is_legal,
                "turn_sequence": _current_turn_sequence(state),
            }
        )

    details = {
        "source_ref": intent.source_ref,
        "defending_player": intent.defending_player,
        "required_blocker_refs": required_refs,
        "assigned_blocker_refs": intent.assigned_blocker_refs,
        "is_legal_block": is_legal,
    }
    _log_event(
        sink,
        intent.actor,
        TROMOKRATIS_ALL_BLOCK_EVENT,
        f"{TROMOKRATIS_NAME}: block assignment legal={is_legal}",
        details,
    )
    return intent.actor, details


def _execute_open_into_wonder(
    sink: Any,
    intent: OpenIntoWonderIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    affected_cards: list[Any] = []
    seen_refs: set[str] = set()
    for ref in intent.target_refs:
        if not ref or ref in seen_refs:
            continue
        card = _card_by_ref(sink, ref)
        if card is None or not _on_battlefield(card) or not _is_creature(sink, card):
            continue
        seen_refs.add(ref)
        affected_cards.append(card)

    affected_refs = tuple(str(c.ref) for c in affected_cards)

    # Apply Layer 6 ability grant until end of turn if continuous-effect host is available.
    source_card = _card_by_ref(sink, intent.source_ref)
    if affected_cards and source_card is not None:
        try:
            from ..continuous_effect_state import create_resolution_continuous_effect

            create_resolution_continuous_effect(
                sink,
                source=source_card,
                targets=affected_cards,
                layer=Layer.ABILITY,
                sublayer="6",
                operations=(
                    ContinuousOperation(
                        op="add_ability",
                        value=OPEN_INTO_WONDER_GRANTED_ABILITY,
                    ),
                ),
                duration=ContinuousEffectDuration.UNTIL_END_OF_TURN,
            )
        except Exception:
            # Rider storage below remains the authoritative CR 400.7-aware record
            # even when invoked against minimal hosts without full continuous-effect tables.
            pass

    annotations = _ensure_annotations_list(state)
    players = getattr(state, "players", None) or {}
    for card in affected_cards:
        controller = _card_controller(card) or intent.actor
        rider = {
            "source_ref": intent.source_ref,
            "card_ref": str(card.ref),
            "object_id": str(getattr(card, "object_id", "") or ""),
            "controller": controller,
            "granted_by": intent.actor,
            "turn_sequence": intent.turn_sequence,
            "cant_be_blocked": True,
            "draw_on_combat_damage_to_player": True,
        }
        pstate = players.get(controller) or players.get(intent.actor)
        if pstate is not None:
            entries = _ensure_stats_list(pstate, OPEN_INTO_WONDER_STATS_KEY)
            entries.append(rider)
        annotations.append(
            {
                "kind": OPEN_INTO_WONDER_ANNOTATION,
                **rider,
            }
        )

    details = {
        "source_ref": intent.source_ref,
        "x_value": int(intent.x_value),
        "target_refs": intent.target_refs,
        "affected_refs": affected_refs,
        "turn_sequence": intent.turn_sequence,
    }
    _log_event(
        sink,
        intent.actor,
        OPEN_INTO_WONDER_EVENT,
        f"{OPEN_INTO_WONDER_NAME}: affected {len(affected_refs)} creature(s) until end of turn",
        details,
    )
    return intent.actor, details


def execute_p2_b4_25_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, TromokratisConditionalHexproofIntent):
        return _execute_tromokratis_hexproof(sink, intent)
    if isinstance(intent, TromokratisAllBlockRestrictionIntent):
        return _execute_tromokratis_all_block(sink, intent)
    if isinstance(intent, OpenIntoWonderIntent):
        return _execute_open_into_wonder(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b4_25 intent: {type(intent).__name__}")
