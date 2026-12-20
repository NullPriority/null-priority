"""Stage B runtime handlers, intents, and stack binders for P2 Batch 6
``p2-sb-246`` (``p2-b6-06``).

Cards covered:
1. Goma Fada Vanguard (``74027d31-6efb-471d-9499-cdb1cefc9eae``)
   - ``Whenever this creature attacks, target creature an opponent controls with
     power less than or equal to the number of Warriors you control can't block
     this turn.``

2. Grave Strength (``feb2f08e-79c7-4d51-bf55-e649f5ff5e07``)
   - ``Choose target creature. Mill three cards, then put a +1/+1 counter on
     that creature for each creature card in your graveyard.``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

GOMA_FADA_VANGUARD_ORACLE_ID = "74027d31-6efb-471d-9499-cdb1cefc9eae"
GOMA_FADA_VANGUARD_NAME = "Goma Fada Vanguard"
GOMA_FADA_VANGUARD_CAPABILITY = (
    "trigger.attacks.target_opponent_creature_power_le_warriors_cant_block"
)
GOMA_FADA_VANGUARD_TEMPLATE_ID = "p2-b6-06-goma-fada-vanguard-v1"
GOMA_FADA_VANGUARD_OP = "p2_b6_06_goma_fada_vanguard"
GOMA_FADA_VANGUARD_HANDLER_ID = "choice.p2_b6_06.goma_fada_vanguard.v1"
GOMA_FADA_VANGUARD_EVENT = "p2.b6_06.goma_fada_vanguard.cant_block"
GOMA_FADA_VANGUARD_CANT_BLOCK_KEY = "p2_b6_06_cant_block_this_turn"

GRAVE_STRENGTH_ORACLE_ID = "feb2f08e-79c7-4d51-bf55-e649f5ff5e07"
GRAVE_STRENGTH_NAME = "Grave Strength"
GRAVE_STRENGTH_CAPABILITY = (
    "spell.target_creature_mill_three_then_plus_one_per_gy_creature"
)
GRAVE_STRENGTH_TEMPLATE_ID = "p2-b6-06-grave-strength-v1"
GRAVE_STRENGTH_OP = "p2_b6_06_grave_strength"
GRAVE_STRENGTH_HANDLER_ID = "choice.p2_b6_06.grave_strength.v1"
GRAVE_STRENGTH_EVENT = "p2.b6_06.grave_strength.resolved"
GRAVE_STRENGTH_MILL_COUNT = 3

P2_B6_06_ORACLE_IDS: dict[str, str] = {
    GOMA_FADA_VANGUARD_NAME: GOMA_FADA_VANGUARD_ORACLE_ID,
    GRAVE_STRENGTH_NAME: GRAVE_STRENGTH_ORACLE_ID,
}

P2_B6_06_OPS: frozenset[str] = frozenset(
    {
        GOMA_FADA_VANGUARD_OP,
        GRAVE_STRENGTH_OP,
    }
)


# ---------------------------------------------------------------------------
# Helpers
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


def _card_by_object_id_or_ref(host_or_query: Any, identifier: str) -> Any | None:
    if not identifier:
        return None
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    card = cards.get(identifier)
    if card is not None:
        return card
    return next(
        (c for c in cards.values() if getattr(c, "ref", None) == identifier),
        None,
    )


def _card_type_line(host_or_query: Any, card: Any) -> str:
    if card is None:
        return ""
    tl = getattr(card, "type_line", None)
    if isinstance(tl, str) and tl:
        return tl
    card_db = getattr(host_or_query, "card_db", None)
    oracle_id = getattr(card, "oracle_id", None)
    if card_db is not None and oracle_id:
        face = getattr(card, "current_face", None)
        if face is None:
            info = card_db.by_oracle_id(oracle_id)
            if info is not None:
                return str(getattr(info, "type_line", "") or "")
        else:
            info = card_db.by_oracle_id(oracle_id)
            if info is not None:
                faces = getattr(info, "faces", None) or ()
                for f in faces:
                    if getattr(f, "name", None) == face:
                        return str(getattr(f, "type_line", "") or "")
                return str(getattr(info, "type_line", "") or "")
    annotations = getattr(card, "annotations", None) or {}
    if isinstance(annotations, Mapping):
        ann_tl = annotations.get("type_line")
        if isinstance(ann_tl, str) and ann_tl:
            return ann_tl
    return ""


def _card_types_subtypes(host_or_query: Any, card: Any) -> tuple[frozenset[str], frozenset[str]]:
    tl = _card_type_line(host_or_query, card)
    if not tl:
        return frozenset(), frozenset()
    types, subtypes, _supertypes = type_parts(tl)
    return frozenset(types), frozenset(subtypes)


def is_creature_card(host_or_query: Any, card: Any) -> bool:
    types, _subtypes = _card_types_subtypes(host_or_query, card)
    return "creature" in types


def is_warrior_permanent(host_or_query: Any, card: Any) -> bool:
    _types, subtypes = _card_types_subtypes(host_or_query, card)
    return "warrior" in subtypes


def _card_controller(card: Any) -> str:
    return str(getattr(card, "controller", None) or getattr(card, "owner", None) or "")


def _card_power(host_or_query: Any, card: Any) -> int:
    if hasattr(host_or_query, "_numeric_stat"):
        try:
            raw_num = host_or_query._numeric_stat(card.object_id, "power")
            if isinstance(raw_num, int) and not isinstance(raw_num, bool):
                return raw_num
        except Exception:
            pass
    if hasattr(host_or_query, "_effective_card_data"):
        try:
            effective = host_or_query._effective_card_data(card)
            raw_p = effective.get("power") if isinstance(effective, Mapping) else None
            if isinstance(raw_p, int) and not isinstance(raw_p, bool):
                return raw_p
            if isinstance(raw_p, str) and raw_p.strip().lstrip("-").isdigit():
                return int(raw_p.strip())
        except Exception:
            pass
    # Fallback when called with a minimal host or bare GameState
    raw = getattr(card, "power", None)
    if raw is None:
        card_db = getattr(host_or_query, "card_db", None)
        oracle_id = getattr(card, "oracle_id", None)
        if card_db is not None and oracle_id:
            info = card_db.by_oracle_id(oracle_id)
            raw = getattr(info, "power", None) if info is not None else None
    try:
        base = int(raw) if raw not in (None, "", "*") else 0
    except (TypeError, ValueError):
        base = 0
    counters = getattr(card, "counters", None) or {}
    plus = int(counters.get("+1/+1", 0) or 0)
    minus = int(counters.get("-1/-1", 0) or 0)
    return base + plus - minus


def count_warriors_controlled(host_or_query: Any, controller: str) -> int:
    """Return the number of Warrior permanents on the battlefield controlled by ``controller``."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    count = 0
    for card in cards.values():
        if getattr(card, "zone", None) != "battlefield":
            continue
        if _card_controller(card) != controller:
            continue
        if is_warrior_permanent(host_or_query, card):
            count += 1
    return count


def legal_goma_fada_vanguard_targets(
    host_or_query: Any,
    controller: str,
) -> tuple[tuple[str, ...], int]:
    """Return ``(legal_target_refs, warrior_count)`` for Goma Fada Vanguard."""
    warrior_count = count_warriors_controlled(host_or_query, controller)
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in sorted(cards.values(), key=lambda c: str(getattr(c, "object_id", ""))):
        if getattr(card, "zone", None) != "battlefield":
            continue
        card_ctrl = _card_controller(card)
        if not card_ctrl or card_ctrl == controller:
            continue
        if not is_creature_card(host_or_query, card):
            continue
        if _card_power(host_or_query, card) <= warrior_count:
            ref = getattr(card, "ref", None)
            if ref:
                refs.append(str(ref))
    return tuple(refs), warrior_count


def legal_grave_strength_targets(host_or_query: Any) -> tuple[str, ...]:
    """Return all creature refs on the battlefield (legal targets for Grave Strength)."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in sorted(cards.values(), key=lambda c: str(getattr(c, "object_id", ""))):
        if getattr(card, "zone", None) != "battlefield":
            continue
        if not is_creature_card(host_or_query, card):
            continue
        ref = getattr(card, "ref", None)
        if ref:
            refs.append(str(ref))
    return tuple(refs)


def count_creature_cards_in_graveyard(host_or_query: Any, seat: str) -> int:
    """Count creature cards currently in ``seat``'s graveyard."""
    state = _resolve_state(host_or_query)
    player = (getattr(state, "players", None) or {}).get(seat)
    if player is None:
        return 0
    gy_ids = list((getattr(player, "zones", None) or {}).get("graveyard") or ())
    cards = getattr(state, "cards", None) or {}
    count = 0
    for oid in gy_ids:
        card = cards.get(oid)
        if card is not None and is_creature_card(host_or_query, card):
            count += 1
    return count


def cant_block_refs_this_turn(
    host_or_query: Any,
    seat: str,
    turn_sequence: int | None = None,
) -> frozenset[str]:
    """Return card refs controlled by ``seat`` barred from blocking this turn by Goma Fada Vanguard."""
    state = _resolve_state(host_or_query)
    player = (getattr(state, "players", None) or {}).get(seat)
    if player is None:
        return frozenset()
    turn_key = str(_current_turn_sequence(host_or_query) if turn_sequence is None else turn_sequence)
    stats = getattr(player, "stats", None) or {}
    by_turn = stats.get(GOMA_FADA_VANGUARD_CANT_BLOCK_KEY)
    if not isinstance(by_turn, Mapping):
        return frozenset()
    refs = by_turn.get(turn_key)
    if not isinstance(refs, (list, tuple, set, frozenset)):
        return frozenset()
    return frozenset(str(r) for r in refs if r)


def can_creature_block(
    host_or_query: Any,
    card_ref: str,
    turn_sequence: int | None = None,
) -> bool:
    """Return False if ``card_ref`` is prevented from blocking this turn by Goma Fada Vanguard."""
    card = _card_by_object_id_or_ref(host_or_query, card_ref)
    if card is None:
        return True
    seat = _card_controller(card)
    if not seat:
        return True
    return str(getattr(card, "ref", "")) not in cant_block_refs_this_turn(
        host_or_query, seat, turn_sequence=turn_sequence
    )


def _record_cant_block(state: Any, seat: str, turn_sequence: int, card_ref: str) -> None:
    player = state.players[seat]
    by_turn = dict(player.stats.get(GOMA_FADA_VANGUARD_CANT_BLOCK_KEY) or {})
    turn_key = str(turn_sequence)
    existing = list(by_turn.get(turn_key) or ())
    if card_ref not in existing:
        existing.append(card_ref)
    by_turn[turn_key] = existing
    player.stats[GOMA_FADA_VANGUARD_CANT_BLOCK_KEY] = by_turn


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class GomaFadaVanguardIntent:
    actor: str
    source_ref: str
    target_ref: str
    warrior_count: int
    turn_sequence: int
    stack_ref: str = ""
    instruction_pointer: int = 0
    reason: str = GOMA_FADA_VANGUARD_EVENT


@dataclass(frozen=True, slots=True)
class GraveStrengthIntent:
    actor: str
    source_ref: str
    target_ref: str
    mill_count: int = GRAVE_STRENGTH_MILL_COUNT
    stack_ref: str = ""
    instruction_pointer: int = 0
    reason: str = GRAVE_STRENGTH_EVENT


P2_B6_06_INTENT_TYPES = (
    GomaFadaVanguardIntent,
    GraveStrengthIntent,
)


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------

def bind_p2_b6_06_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    """Bind stack-resolution metadata for ``p2_b6_06`` effects."""
    op = raw_effect.get("op")
    if op not in P2_B6_06_OPS:
        return None
    if raw_effect.get("p2_b6_06_version") != 1:
        raise SemanticNodeError(f"Unsupported p2_b6_06_version for {op}")

    actor = str(getattr(item, "controller", None) or raw_effect.get("player") or "")
    source_oid = getattr(item, "source_object_id", None)
    source_card = _card_by_object_id_or_ref(host, str(source_oid)) if source_oid else None
    source_ref = str(getattr(source_card, "ref", None) or source_oid or "")

    bound = dict(raw_effect)
    bound["_actor"] = actor
    bound["_source_ref"] = source_ref
    bound["_stack_ref"] = str(getattr(item, "ref", "") or "")
    bound["_turn_sequence"] = _current_turn_sequence(host)

    targets = getattr(item, "targets", None) or ()
    if targets and not bound.get("target_ref") and not bound.get("_target_ref"):
        first = targets[0]
        target_val = first.get("ref") if isinstance(first, Mapping) else str(first)
        if target_val:
            bound["_target_ref"] = str(target_val)

    return bound


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def _execute_goma_fada_vanguard(
    sink: Any,
    intent: GomaFadaVanguardIntent,
) -> tuple[str, dict[str, Any]]:
    state = sink.state
    turn_seq = intent.turn_sequence or _current_turn_sequence(sink)

    if not intent.target_ref:
        return intent.actor, {
            "applied": False,
            "reason": "no_legal_target",
            "target_ref": "",
            "warrior_count": count_warriors_controlled(sink, intent.actor),
            "turn_sequence": turn_seq,
        }

    target = _card_by_object_id_or_ref(sink, intent.target_ref)
    if target is None or getattr(target, "zone", None) != "battlefield":
        return intent.actor, {
            "applied": False,
            "reason": "target_not_on_battlefield",
            "target_ref": intent.target_ref,
            "warrior_count": count_warriors_controlled(sink, intent.actor),
            "turn_sequence": turn_seq,
        }

    target_ctrl = _card_controller(target)
    if not target_ctrl or target_ctrl == intent.actor:
        return intent.actor, {
            "applied": False,
            "reason": "target_not_opponent_creature",
            "target_ref": str(target.ref),
            "warrior_count": count_warriors_controlled(sink, intent.actor),
            "turn_sequence": turn_seq,
        }

    if not is_creature_card(sink, target):
        return intent.actor, {
            "applied": False,
            "reason": "target_not_creature",
            "target_ref": str(target.ref),
            "warrior_count": count_warriors_controlled(sink, intent.actor),
            "turn_sequence": turn_seq,
        }

    # CR 608.2b: re-check legality against current Warrior count and power on resolution
    current_warriors = count_warriors_controlled(sink, intent.actor)
    target_power = _card_power(sink, target)
    if target_power > current_warriors:
        return intent.actor, {
            "applied": False,
            "reason": "target_power_exceeds_warriors",
            "target_ref": str(target.ref),
            "target_power": target_power,
            "warrior_count": current_warriors,
            "turn_sequence": turn_seq,
        }

    target_ref = str(target.ref)
    _record_cant_block(state, target_ctrl, turn_seq, target_ref)
    payload = {
        "applied": True,
        "source_ref": intent.source_ref,
        "target_ref": target_ref,
        "target_controller": target_ctrl,
        "target_power": target_power,
        "warrior_count": current_warriors,
        "turn_sequence": turn_seq,
    }
    sink._log(
        intent.actor,
        GOMA_FADA_VANGUARD_EVENT,
        f"{GOMA_FADA_VANGUARD_NAME} prevents {target_ref} from blocking this turn.",
        payload,
    )
    return intent.actor, payload


def _mill_top_cards_fallback(sink: Any, seat: str, count: int) -> list[str]:
    """Move up to ``count`` cards from the top of ``seat``'s library to graveyard."""
    state = sink.state
    player = state.players[seat]
    lib = player.zones["library"]
    moved: list[str] = []

    for _ in range(max(0, count)):
        if not lib:
            break
        # Library top in Quorune is index -1 (matches quorune.milling._mandatory_top)
        oid = lib[-1]
        card = state.cards.get(oid)
        if card is None:
            break
        sink.move_card(oid, "graveyard", controller=seat)
        moved.append(str(card.ref))
    return moved


def _execute_grave_strength(
    sink: Any,
    intent: GraveStrengthIntent,
) -> tuple[str, dict[str, Any]]:
    # CR 608.2b: if the sole target is missing or no longer a creature on the battlefield, fizzle
    if not intent.target_ref:
        return intent.actor, {
            "applied": False,
            "reason": "no_legal_target",
            "target_ref": "",
            "milled_refs": [],
            "creature_cards_in_graveyard": 0,
            "counters_added": 0,
        }

    target = _card_by_object_id_or_ref(sink, intent.target_ref)
    if target is None or getattr(target, "zone", None) != "battlefield":
        return intent.actor, {
            "applied": False,
            "reason": "target_not_on_battlefield",
            "target_ref": intent.target_ref,
            "milled_refs": [],
            "creature_cards_in_graveyard": 0,
            "counters_added": 0,
        }

    if not is_creature_card(sink, target):
        return intent.actor, {
            "applied": False,
            "reason": "target_not_creature",
            "target_ref": str(target.ref),
            "milled_refs": [],
            "creature_cards_in_graveyard": 0,
            "counters_added": 0,
        }

    # Step 1: Mill three cards
    milled_refs: list[str]
    try:
        from ..milling import MillRequest, mill_cards

        mill_result = mill_cards(
            sink,
            MillRequest(
                actor=intent.actor,
                player=intent.actor,
                count=max(0, int(intent.mill_count)),
                reason=GRAVE_STRENGTH_EVENT,
            ),
        )
        milled_refs = [str(r) for r in mill_result.refs]
    except (AttributeError, TypeError):
        milled_refs = _mill_top_cards_fallback(
            sink, intent.actor, max(0, int(intent.mill_count))
        )

    # Step 2: Count creature cards in controller's graveyard AFTER milling
    creature_count = count_creature_cards_in_graveyard(sink, intent.actor)

    # Step 3: Put a +1/+1 counter on that creature for each creature card in graveyard
    target_ref = str(target.ref)
    if creature_count > 0:
        counters = dict(getattr(target, "counters", None) or {})
        counters["+1/+1"] = int(counters.get("+1/+1", 0) or 0) + creature_count
        target.counters = counters

    payload = {
        "applied": True,
        "source_ref": intent.source_ref,
        "target_ref": target_ref,
        "milled_refs": milled_refs,
        "creature_cards_in_graveyard": creature_count,
        "counters_added": creature_count,
    }
    sink._log(
        intent.actor,
        GRAVE_STRENGTH_EVENT,
        f"{GRAVE_STRENGTH_NAME} milled {len(milled_refs)} card(s) and put {creature_count} +1/+1 counter(s) on {target_ref}.",
        payload,
    )
    return intent.actor, payload


def execute_p2_b6_06_intent(
    sink: Any,
    intent: Any,
) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, GomaFadaVanguardIntent):
        return _execute_goma_fada_vanguard(sink, intent)
    if isinstance(intent, GraveStrengthIntent):
        return _execute_grave_strength(sink, intent)
    raise TypeError(f"Unsupported p2_b6_06 intent type: {type(intent).__name__}")
