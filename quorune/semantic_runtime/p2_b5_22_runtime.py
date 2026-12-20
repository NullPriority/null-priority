"""Stage B runtime handlers, intents, and stack binders for P2 Batch 5
``p2-sb-202`` (``p2-b5-22``).

Cards covered:
1. Marvel Boy, Noh-Varr (``7a315db3-e66c-4648-b7a0-5aef2ce9b580``)
   - ``Whenever another creature you control enters and whenever you activate
     a power-up ability, put a +1/+1 counter on Marvel Boy.``

2. Panther Pounce (``ead0820e-fc6b-4ab2-9110-048d6d53985d``)
   - ``Target player investigates. Target creature gets +1/+0 and gains flying
     until end of turn. Untap it.``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

MARVEL_BOY_ORACLE_ID = "7a315db3-e66c-4648-b7a0-5aef2ce9b580"
MARVEL_BOY_NAME = "Marvel Boy, Noh-Varr"
MARVEL_BOY_CAPABILITY = (
    "trigger.marvel_boy_noh_varr.creature_enters_or_power_up_counter"
)
MARVEL_BOY_TEMPLATE_ID = "p2-b5-22-marvel-boy-counter-v1"
MARVEL_BOY_OP = "p2_b5_22_marvel_boy_counter"
MARVEL_BOY_HANDLER_ID = "choice.p2_b5_22.marvel_boy_counter.v1"
MARVEL_BOY_EVENT = "p2.b5_22.marvel_boy.counter_placed"

PANTHER_POUNCE_ORACLE_ID = "ead0820e-fc6b-4ab2-9110-048d6d53985d"
PANTHER_POUNCE_NAME = "Panther Pounce"
PANTHER_POUNCE_CAPABILITY = (
    "spell.panther_pounce.investigate_pump_flying_untap"
)
PANTHER_POUNCE_TEMPLATE_ID = "p2-b5-22-panther-pounce-v1"
PANTHER_POUNCE_OP = "p2_b5_22_panther_pounce"
PANTHER_POUNCE_HANDLER_ID = "choice.p2_b5_22.panther_pounce.v1"
PANTHER_POUNCE_EVENT = "p2.b5_22.panther_pounce.resolved"
PANTHER_POUNCE_EFFECT_PREFIX = "p2_b5_22:panther_pounce:"

PLUS_ONE_COUNTER_KEY = "+1/+1"

P2_B5_22_ORACLE_IDS: dict[str, str] = {
    MARVEL_BOY_NAME: MARVEL_BOY_ORACLE_ID,
    PANTHER_POUNCE_NAME: PANTHER_POUNCE_ORACLE_ID,
}

P2_B5_22_OPS: frozenset[str] = frozenset(
    {
        MARVEL_BOY_OP,
        PANTHER_POUNCE_OP,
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


def _card_types(host_or_query: Any, card: Any) -> tuple[frozenset[str], frozenset[str], frozenset[str]]:
    type_line = ""
    card_db = getattr(host_or_query, "card_db", None)
    if card_db is not None:
        name = getattr(card, "printed_name", None) or ""
        if name:
            try:
                data = card_db.lookup(name)
                if isinstance(data, Mapping):
                    type_line = str(data.get("type_line") or "")
                elif data is not None:
                    type_line = str(getattr(data, "type_line", "") or "")
            except Exception:
                type_line = ""
    if not type_line:
        type_line = str(
            getattr(card, "type_line", None)
            or (getattr(card, "token_characteristics", None) or {}).get("type_line")
            or ""
        )
    types, subtypes, supertypes = type_parts(type_line)
    return frozenset(types), frozenset(subtypes), frozenset(supertypes)


def _is_battlefield_creature(host_or_query: Any, card: Any) -> bool:
    if card is None:
        return False
    if getattr(card, "zone", None) != "battlefield":
        return False
    if getattr(card, "phased_out", False):
        return False
    types, _, _ = _card_types(host_or_query, card)
    return "creature" in types


def _ensure_counters_dict(card: Any) -> dict[str, int]:
    counters = getattr(card, "counters", None)
    if isinstance(counters, dict):
        return counters
    counters = {}
    setattr(card, "counters", counters)
    return counters


def _append_event(
    state: Any,
    *,
    actor: str,
    code: str,
    summary: str,
    details: dict[str, Any],
) -> None:
    from ..model import Event

    events = getattr(state, "events", None)
    if not isinstance(events, list):
        return
    event_id = len(events) + 1
    revision = int(getattr(state, "revision", 0) or 0)
    turn_sequence = _current_turn_sequence(state)
    active_player = str(getattr(state, "active_player", None) or actor or "")
    phase = str(getattr(state, "phase", None) or "main")
    step = str(getattr(state, "step", None) or "")
    events.append(
        Event(
            event_id=event_id,
            revision=revision,
            turn_sequence=turn_sequence,
            active_player=active_player,
            phase=phase,
            step=step,
            actor=actor,
            code=code,
            summary=summary,
            details=dict(details),
        )
    )


def _next_timestamp(sink: Any) -> int:
    fn = getattr(sink, "_next_zone_timestamp", None)
    if callable(fn):
        return int(fn())
    state = _resolve_state(sink)
    existing = getattr(state, "continuous_effects", None) or ()
    return len(existing) + 1


# ---------------------------------------------------------------------------
# Legal target queries & trigger matcher
# ---------------------------------------------------------------------------

def legal_players_for_panther_pounce(host_or_query: Any) -> tuple[str, ...]:
    """Return sorted seats of all in-game players."""
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    seats = [
        str(seat)
        for seat, player in players.items()
        if getattr(player, "in_game", True)
    ]
    return tuple(sorted(seats))


def legal_creatures_for_panther_pounce(host_or_query: Any) -> tuple[str, ...]:
    """Return refs of all non-phased-out creatures on the battlefield."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs = [
        str(card.ref)
        for card in cards.values()
        if _is_battlefield_creature(host_or_query, card) and getattr(card, "ref", None)
    ]
    return tuple(sorted(refs))


def marvel_boy_trigger_matches(
    host_or_query: Any,
    source_card: Any,
    *,
    entering_card: Any | None = None,
    power_up_actor: str | None = None,
    is_power_up: bool = False,
) -> bool:
    """Return True if Marvel Boy's trigger fires for the given event.

    Triggers when:
    1. Another creature you control enters the battlefield (not self-entry), OR
    2. You activate a power-up ability (CR 702.193).
    """
    if source_card is None or getattr(source_card, "zone", None) != "battlefield":
        return False
    if getattr(source_card, "phased_out", False):
        return False
    controller = str(getattr(source_card, "controller", "") or "")
    if not controller:
        return False

    if is_power_up:
        return str(power_up_actor or "") == controller

    if entering_card is None:
        return False
    if getattr(entering_card, "object_id", None) == getattr(source_card, "object_id", None):
        return False
    if str(getattr(entering_card, "controller", "") or "") != controller:
        return False
    return _is_battlefield_creature(host_or_query, entering_card)


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class MarvelBoyCounterIntent:
    actor: str
    source_ref: str
    expected_logical_object_id: str | None = None
    trigger_kind: str = "creature_enters"
    trigger_ref: str | None = None
    turn_sequence: int = 0
    reason: str = "Marvel Boy, Noh-Varr: put a +1/+1 counter on Marvel Boy"


@dataclass(frozen=True, slots=True)
class PantherPounceIntent:
    actor: str
    source_ref: str
    target_player: str | None = None
    target_creature_ref: str | None = None
    expected_creature_logical_object_id: str | None = None
    turn_sequence: int = 0
    reason: str = "Panther Pounce"


P2_B5_22_INTENT_TYPES: tuple[type[Any], ...] = (
    MarvelBoyCounterIntent,
    PantherPounceIntent,
)


# ---------------------------------------------------------------------------
# Execution
# ---------------------------------------------------------------------------

def execute_marvel_boy_counter_intent(
    sink: Any,
    intent: MarvelBoyCounterIntent,
) -> dict[str, Any]:
    """Put a +1/+1 counter on Marvel Boy if it is still the same battlefield object."""
    state = _resolve_state(sink)
    source = _card_by_object_id_or_ref(sink, intent.source_ref)
    if (
        source is None
        or getattr(source, "zone", None) != "battlefield"
        or getattr(source, "phased_out", False)
    ):
        return {"counter_placed": False, "reason": "source_left_battlefield"}

    if intent.expected_logical_object_id is not None:
        current_logical = getattr(source, "logical_object_id", None)
        if current_logical != intent.expected_logical_object_id:
            return {"counter_placed": False, "reason": "logical_object_mismatch"}

    counters = _ensure_counters_dict(source)
    before = int(counters.get(PLUS_ONE_COUNTER_KEY, 0) or 0)
    counters[PLUS_ONE_COUNTER_KEY] = before + 1
    after = counters[PLUS_ONE_COUNTER_KEY]

    _append_event(
        state,
        actor=intent.actor,
        code=MARVEL_BOY_EVENT,
        summary=f"{MARVEL_BOY_NAME} gains a +1/+1 counter ({before} -> {after})",
        details={
            "source_ref": getattr(source, "ref", intent.source_ref),
            "source_object_id": getattr(source, "object_id", None),
            "trigger_kind": intent.trigger_kind,
            "trigger_ref": intent.trigger_ref,
            "counters_before": before,
            "counters_after": after,
            "turn_sequence": intent.turn_sequence,
        },
    )
    return {
        "counter_placed": True,
        "source_ref": getattr(source, "ref", intent.source_ref),
        "trigger_kind": intent.trigger_kind,
        "counters_before": before,
        "counters_after": after,
    }


def execute_panther_pounce_intent(
    sink: Any,
    intent: PantherPounceIntent,
) -> dict[str, Any]:
    """Resolve Panther Pounce:

    1. Target player investigates (via ``FixedInvestigateSpec(1)``).
    2. Target creature gets +1/+0 (Layer 7c) and gains flying (Layer 6)
       until end of turn.
    3. Untap that creature.
    """
    from ..continuous_effect_state import commit_continuous_effect
    from ..continuous_effects import (
        ContinuousEffect,
        ContinuousEffectDuration,
        ContinuousEffectOrigin,
        ContinuousObjectIdentity,
        ContinuousOperation,
        Layer,
    )
    from ..effect_runtime.objects_stack_and_tokens import _record_and_dispatch_investigate
    from ..fixed_token_production import FixedInvestigateSpec
    from ..object_predicate import ObjectQuerySpec
    from ..token_creation import create_tokens

    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}

    player_obj = players.get(intent.target_player) if intent.target_player else None
    player_legal = player_obj is not None and getattr(player_obj, "in_game", True)

    target_creature = (
        _card_by_object_id_or_ref(sink, intent.target_creature_ref)
        if intent.target_creature_ref
        else None
    )
    creature_legal = _is_battlefield_creature(sink, target_creature)
    if creature_legal and intent.expected_creature_logical_object_id is not None:
        if getattr(target_creature, "logical_object_id", None) != intent.expected_creature_logical_object_id:
            creature_legal = False

    if not player_legal and not creature_legal:
        _append_event(
            state,
            actor=intent.actor,
            code=PANTHER_POUNCE_EVENT,
            summary=f"{PANTHER_POUNCE_NAME} fizzled (no legal targets)",
            details={
                "source_ref": intent.source_ref,
                "fizzled": True,
                "clues_created": [],
                "target_creature_ref": intent.target_creature_ref,
            },
        )
        return {
            "fizzled": True,
            "investigated": False,
            "clues_created": (),
            "target_player": intent.target_player,
            "target_creature_ref": intent.target_creature_ref,
            "pumped": False,
            "granted_flying": False,
            "untapped": False,
        }

    clues_created: tuple[str, ...] = ()
    investigated = False
    if player_legal and intent.target_player is not None:
        clue_spec = FixedInvestigateSpec(1).effect()
        clues_created = tuple(
            create_tokens(
                sink,
                intent.target_player,
                name=str(clue_spec["name"]),
                quantity=1,
                tapped=False,
                characteristics=dict(clue_spec["characteristics"]),
                reason=f"{intent.reason} (investigate)",
            )
        )
        _record_and_dispatch_investigate(
            sink,
            controller=intent.target_player,
            count=1,
            reason=f"{intent.reason} (investigate)",
        )
        investigated = True

    pumped = False
    granted_flying = False
    untapped = False
    if creature_legal and target_creature is not None:
        identity = ContinuousObjectIdentity(
            target_creature.object_id,
            getattr(target_creature, "logical_object_id", target_creature.object_id),
        )
        ts = _next_timestamp(sink)
        pt_effect = ContinuousEffect(
            effect_id=f"{PANTHER_POUNCE_EFFECT_PREFIX}pt:{target_creature.object_id}:{ts}",
            source_id=intent.source_ref or target_creature.object_id,
            layer=Layer.POWER_TOUGHNESS,
            sublayer="7c",
            timestamp=ts,
            operations=(ContinuousOperation("modify_power_toughness", (1, 0)),),
            origin=ContinuousEffectOrigin.RESOLUTION,
            duration=ContinuousEffectDuration.UNTIL_END_OF_TURN,
            applies=ObjectQuerySpec(zones=("battlefield",)),
            locked_objects=(identity,),
        )
        flying_effect = ContinuousEffect(
            effect_id=f"{PANTHER_POUNCE_EFFECT_PREFIX}flying:{target_creature.object_id}:{ts + 1}",
            source_id=intent.source_ref or target_creature.object_id,
            layer=Layer.ABILITY,
            sublayer="6",
            timestamp=ts + 1,
            operations=(ContinuousOperation("add_ability", "Flying"),),
            origin=ContinuousEffectOrigin.RESOLUTION,
            duration=ContinuousEffectDuration.UNTIL_END_OF_TURN,
            applies=ObjectQuerySpec(zones=("battlefield",)),
            locked_objects=(identity,),
        )
        commit_continuous_effect(state, pt_effect)
        commit_continuous_effect(state, flying_effect)
        pumped = True
        granted_flying = True

        was_tapped = bool(getattr(target_creature, "tapped", False))
        if was_tapped:
            target_creature.tapped = False
            untapped = True

    _append_event(
        state,
        actor=intent.actor,
        code=PANTHER_POUNCE_EVENT,
        summary=f"{PANTHER_POUNCE_NAME} resolved",
        details={
            "source_ref": intent.source_ref,
            "fizzled": False,
            "investigated": investigated,
            "target_player": intent.target_player if player_legal else None,
            "clues_created": list(clues_created),
            "target_creature_ref": (
                getattr(target_creature, "ref", intent.target_creature_ref)
                if creature_legal
                else None
            ),
            "pumped": pumped,
            "granted_flying": granted_flying,
            "untapped": untapped,
            "turn_sequence": intent.turn_sequence,
        },
    )
    return {
        "fizzled": False,
        "investigated": investigated,
        "target_player": intent.target_player if player_legal else None,
        "clues_created": clues_created,
        "target_creature_ref": (
            getattr(target_creature, "ref", intent.target_creature_ref)
            if creature_legal
            else None
        ),
        "pumped": pumped,
        "granted_flying": granted_flying,
        "untapped": untapped,
    }


def execute_p2_b5_22_intent(sink: Any, intent: Any) -> dict[str, Any]:
    if isinstance(intent, MarvelBoyCounterIntent):
        return execute_marvel_boy_counter_intent(sink, intent)
    if isinstance(intent, PantherPounceIntent):
        return execute_panther_pounce_intent(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b5_22 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------

def bind_p2_b5_22_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B5_22_OPS:
        return None
    if raw_effect.get("p2_b5_22_version") != 1:
        raise SemanticNodeError(f"Unsupported p2_b5_22_version for {op}")

    actor = str(raw_effect.get("_actor") or getattr(item, "controller", "") or "")
    source_oid = getattr(item, "source_object_id", None) or getattr(item, "card_object_id", None)
    state = _resolve_state(host)
    source_card = (getattr(state, "cards", None) or {}).get(source_oid) if source_oid else None
    source_ref = str(
        raw_effect.get("_source_ref")
        or (getattr(source_card, "ref", None) if source_card is not None else None)
        or ""
    )

    bound = dict(raw_effect)
    bound["_actor"] = actor
    bound["_source_ref"] = source_ref
    if op == MARVEL_BOY_OP and source_card is not None:
        bound.setdefault(
            "expected_logical_object_id",
            getattr(source_card, "logical_object_id", None),
        )
    return bound
