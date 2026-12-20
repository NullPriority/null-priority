"""Stage B runtime handlers, intents, and stack binders for P2 Batch 3
``p2-sb-110`` (``p2-b3-50``).

Cards covered:
1. Protection Racket (``4b51edb1-37cc-4993-a8a5-2eb5f79fa191``, NCC)
   - ``At the beginning of your upkeep, repeat the following process for each
     opponent in turn order. Reveal the top card of your library. That player
     may pay life equal to that card's mana value. If they do, exile that card.
     Otherwise, put it into your hand.``

2. Sizzling Soloist (``f8975d81-d373-49b1-be00-9513b92877d9``, SNC)
   - ``Alliance — Whenever another creature you control enters, target
     creature an opponent controls can't block this turn. If this is the second
     time this ability has resolved this turn, that creature attacks during its
     controller's next combat phase if able.``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from ..continuous_effect_model import ContinuousEffectDuration
from ..continuous_effect_state import (
    ResolutionEffectSource,
    create_resolution_declaration_rule_effect,
)
from ..declaration_fragments import DeclarationRequirementTemplate
from ..life_state import pay_life_cost
from ..rules.p2_common import apnap_order
from ..rules.temporary_declaration_restrictions import temporary_declaration_restriction
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

PROTECTION_RACKET_ORACLE_ID = "4b51edb1-37cc-4993-a8a5-2eb5f79fa191"
PROTECTION_RACKET_NAME = "Protection Racket"
PROTECTION_RACKET_CAPABILITY = "trigger.protection_racket.upkeep_reveal_pay_life"
PROTECTION_RACKET_TEMPLATE_ID = "p2-b3-50-protection-racket-v1"
PROTECTION_RACKET_OP = "p2_b3_50_protection_racket"
PROTECTION_RACKET_HANDLER_ID = "choice.p2_b3_50.protection_racket.v1"
PROTECTION_RACKET_EVENT = "p2.b3_50.protection_racket.resolved"
PROTECTION_RACKET_REVEAL_EVENT = "p2.b3_50.protection_racket.revealed"

SIZZLING_SOLOIST_ORACLE_ID = "f8975d81-d373-49b1-be00-9513b92877d9"
SIZZLING_SOLOIST_NAME = "Sizzling Soloist"
SIZZLING_SOLOIST_CAPABILITY = "trigger.sizzling_soloist.alliance_cant_block_and_goad_second"
SIZZLING_SOLOIST_TEMPLATE_ID = "p2-b3-50-sizzling-soloist-v1"
SIZZLING_SOLOIST_OP = "p2_b3_50_sizzling_soloist"
SIZZLING_SOLOIST_HANDLER_ID = "choice.p2_b3_50.sizzling_soloist.v1"
SIZZLING_SOLOIST_EVENT = "p2.b3_50.sizzling_soloist.resolved"
SIZZLING_SOLOIST_RESOLUTION_ANNOTATION = "p2_b3_50_sizzling_soloist_resolution"
SIZZLING_SOLOIST_MUST_ATTACK_ANNOTATION = "p2_b3_50_must_attack_next_combat"

P2_B3_50_ORACLE_IDS: dict[str, str] = {
    PROTECTION_RACKET_NAME: PROTECTION_RACKET_ORACLE_ID,
    SIZZLING_SOLOIST_NAME: SIZZLING_SOLOIST_ORACLE_ID,
}

P2_B3_50_OPS: frozenset[str] = frozenset(
    {
        PROTECTION_RACKET_OP,
        SIZZLING_SOLOIST_OP,
    }
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _resolve_state(host_or_query: Any) -> Any:
    return getattr(host_or_query, "state", host_or_query)


def _card_by_ref(host_or_query: Any, ref: str) -> Any | None:
    if not ref:
        return None
    state = _resolve_state(host_or_query)
    return next(
        (card for card in state.cards.values() if card.ref == ref),
        None,
    )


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
    printed_tl = getattr(card, "type_line", None)
    if isinstance(printed_tl, str) and printed_tl.strip():
        return printed_tl
    db = getattr(host_or_query, "db", None)
    if db is not None and getattr(card, "oracle_id", None):
        try:
            rec = db.by_oracle_id(card.oracle_id)
            if rec is not None and getattr(rec, "type_line", None):
                return str(rec.type_line)
        except Exception:
            pass
    return ""


def _is_creature(host_or_query: Any, card: Any) -> bool:
    tl = _card_type_line(host_or_query, card)
    if not tl:
        return False
    types, _, _ = type_parts(tl)
    return "creature" in {t.lower() for t in types}


def card_mana_value(host_or_query: Any, card: Any) -> int:
    """Return the nonnegative integer mana value of ``card``."""
    eff = getattr(host_or_query, "_effective_card_data", None)
    if callable(eff):
        data = eff(card)
        if isinstance(data, Mapping) and data.get("mana_value") is not None:
            return max(0, int(data["mana_value"]))
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping) and ann.get("mana_value") is not None:
        return max(0, int(ann["mana_value"]))
    direct = getattr(card, "mana_value", None)
    if direct is not None:
        return max(0, int(direct))
    db = getattr(host_or_query, "db", None)
    if db is not None and getattr(card, "oracle_id", None):
        try:
            rec = db.by_oracle_id(card.oracle_id)
            if rec is not None and getattr(rec, "mana_value", None) is not None:
                return max(0, int(rec.mana_value))
        except Exception:
            pass
    return 0


def protection_racket_opponents_in_turn_order(
    host_or_query: Any,
    controller: str,
) -> tuple[str, ...]:
    """Return active opponents of ``controller`` in turn order starting after ``controller``."""
    state = _resolve_state(host_or_query)
    active_seats_fn = getattr(state, "active_seats", None)
    if callable(active_seats_fn):
        seats = tuple(active_seats_fn())
    else:
        seats = tuple(getattr(state, "turn_order", None) or state.players.keys())
    if not seats or controller not in seats:
        return tuple(seat for seat in seats if seat != controller)
    ordered = apnap_order(seats, controller)
    return tuple(seat for seat in ordered if seat != controller)


def top_library_card(host_or_query: Any, player: str) -> Any | None:
    """Return the top card of ``player``'s library (``library[-1]``), or ``None``."""
    state = _resolve_state(host_or_query)
    player_state = state.players.get(player)
    if player_state is None:
        return None
    library = player_state.zones.get("library", ())
    if not library:
        return None
    return state.cards.get(library[-1])


def legal_opponent_creatures(host_or_query: Any, actor: str) -> tuple[str, ...]:
    """Return sorted refs of battlefield, non-phased-out creatures controlled by opponents."""
    state = _resolve_state(host_or_query)
    opponents = set(protection_racket_opponents_in_turn_order(host_or_query, actor))
    refs: list[str] = []
    for card in state.cards.values():
        if card.zone != "battlefield":
            continue
        if getattr(card, "phased_out", False):
            continue
        if card.controller not in opponents:
            continue
        if _is_creature(host_or_query, card):
            refs.append(card.ref)
    return tuple(sorted(refs))


def sizzling_soloist_resolution_count_this_turn(
    state: Any,
    source_ref: str,
    turn_sequence: int,
) -> int:
    """Count recorded resolutions of this Sizzling Soloist ability this turn."""
    annotations = getattr(state, "annotations", ())
    if not isinstance(annotations, (list, tuple)):
        return 0
    return sum(
        1
        for entry in annotations
        if isinstance(entry, Mapping)
        and entry.get("kind") == SIZZLING_SOLOIST_RESOLUTION_ANNOTATION
        and entry.get("source_ref") == source_ref
        and entry.get("turn_sequence") == turn_sequence
    )


def _log_event(sink: Any, actor: str, code: str, summary: str, details: dict[str, Any]) -> None:
    logger = getattr(sink, "_log", None)
    if callable(logger):
        logger(actor, code, summary, details)


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class ProtectionRacketIntent:
    """One opponent step of Protection Racket's upkeep trigger."""

    actor: str
    source_ref: str
    opponent: str
    pay_life: bool
    revealed_card_ref: str
    mana_value: int

    def __post_init__(self) -> None:
        if type(self.actor) is not str or not self.actor:
            raise SemanticNodeError("ProtectionRacketIntent requires a valid actor")
        if type(self.source_ref) is not str or not self.source_ref:
            raise SemanticNodeError("ProtectionRacketIntent requires a valid source_ref")
        if type(self.opponent) is not str or not self.opponent:
            raise SemanticNodeError("ProtectionRacketIntent requires a valid opponent")
        if type(self.pay_life) is not bool:
            raise SemanticNodeError("ProtectionRacketIntent pay_life must be a bool")
        if type(self.revealed_card_ref) is not str or not self.revealed_card_ref:
            raise SemanticNodeError("ProtectionRacketIntent requires a revealed_card_ref")
        if type(self.mana_value) is not int or self.mana_value < 0:
            raise SemanticNodeError("ProtectionRacketIntent mana_value must be a nonnegative int")


@dataclass(frozen=True, slots=True)
class SizzlingSoloistIntent:
    """One resolution of Sizzling Soloist's Alliance trigger."""

    actor: str
    source_ref: str
    target_ref: str

    def __post_init__(self) -> None:
        if type(self.actor) is not str or not self.actor:
            raise SemanticNodeError("SizzlingSoloistIntent requires a valid actor")
        if type(self.source_ref) is not str or not self.source_ref:
            raise SemanticNodeError("SizzlingSoloistIntent requires a valid source_ref")
        if type(self.target_ref) is not str or not self.target_ref:
            raise SemanticNodeError("SizzlingSoloistIntent requires a valid target_ref")


P2_B3_50_INTENT_TYPES = (
    ProtectionRacketIntent,
    SizzlingSoloistIntent,
)


# ---------------------------------------------------------------------------
# Stack binders
# ---------------------------------------------------------------------------

def bind_p2_b3_50_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B3_50_OPS:
        return None
    if raw_effect.get("p2_b3_50_version") != 1:
        raise SemanticNodeError(f"Unsupported p2_b3_50_version for op={op!r}")
    controller = getattr(item, "controller", None) or raw_effect.get("_actor")
    if type(controller) is not str or not controller:
        raise SemanticNodeError(f"Missing controller when binding op={op!r}")
    source_ref = getattr(item, "source_ref", None) or getattr(item, "ref", None)
    bound = dict(raw_effect)
    bound["_actor"] = controller
    if source_ref:
        bound.setdefault("_source_ref", source_ref)
    stack_ref = getattr(item, "ref", None)
    if stack_ref:
        bound.setdefault("_stack_ref", stack_ref)
    return bound


# ---------------------------------------------------------------------------
# Executors
# ---------------------------------------------------------------------------

def _execute_protection_racket(
    sink: Any,
    intent: ProtectionRacketIntent,
) -> tuple[str, dict[str, Any]]:
    state = sink.state
    actor_state = state.players.get(intent.actor)
    opponent_state = state.players.get(intent.opponent)
    if actor_state is None or opponent_state is None:
        return intent.actor, {"outcome": "invalid_player"}

    card = _card_by_ref(sink, intent.revealed_card_ref)
    if card is None or card.zone != "library" or card.owner != intent.actor:
        return intent.actor, {"outcome": "no_card", "opponent": intent.opponent}

    mv = card_mana_value(sink, card)
    _log_event(
        sink,
        intent.actor,
        PROTECTION_RACKET_REVEAL_EVENT,
        f"{PROTECTION_RACKET_NAME}: {intent.actor} reveals {card.printed_name} (MV {mv}) to {intent.opponent}",
        {
            "card_ref": card.ref,
            "card_name": card.printed_name,
            "mana_value": mv,
            "opponent": intent.opponent,
            "controller": intent.actor,
            "source_ref": intent.source_ref,
        },
    )

    can_pay = mv == 0 or opponent_state.life >= mv
    if intent.pay_life and can_pay:
        if mv > 0:
            pay_life_cost(
                sink,
                intent.opponent,
                mv,
                source_ref=intent.source_ref,
            )
        sink.move_card(card.object_id, "exile", exiling_controller=intent.actor)
        details = {
            "outcome": "exiled",
            "card_ref": card.ref,
            "card_name": card.printed_name,
            "mana_value": mv,
            "opponent": intent.opponent,
            "life_paid": mv,
            "source_ref": intent.source_ref,
        }
        _log_event(
            sink,
            intent.opponent,
            PROTECTION_RACKET_EVENT,
            f"{PROTECTION_RACKET_NAME}: {intent.opponent} pays {mv} life and exiles {card.printed_name}",
            details,
        )
        return intent.actor, details

    sink.move_card(card.object_id, "hand", controller=intent.actor)
    details = {
        "outcome": "hand",
        "card_ref": card.ref,
        "card_name": card.printed_name,
        "mana_value": mv,
        "opponent": intent.opponent,
        "life_paid": 0,
        "source_ref": intent.source_ref,
    }
    _log_event(
        sink,
        intent.actor,
        PROTECTION_RACKET_EVENT,
        f"{PROTECTION_RACKET_NAME}: {card.printed_name} put into {intent.actor}'s hand",
        details,
    )
    return intent.actor, details


def _execute_sizzling_soloist(
    sink: Any,
    intent: SizzlingSoloistIntent,
) -> tuple[str, dict[str, Any]]:
    state = sink.state
    target = _card_by_ref(sink, intent.target_ref)
    if target is None or target.zone != "battlefield" or getattr(target, "phased_out", False):
        return intent.actor, {"outcome": "fizzled", "reason": "target_missing", "target_ref": intent.target_ref}

    opponents = set(protection_racket_opponents_in_turn_order(sink, intent.actor))
    if target.controller not in opponents or not _is_creature(sink, target):
        return intent.actor, {"outcome": "fizzled", "reason": "target_illegal", "target_ref": intent.target_ref}

    turn_seq = int(getattr(state, "turn_sequence", 0))
    if not isinstance(getattr(state, "annotations", None), list):
        state.annotations = list(getattr(state, "annotations", ()))

    state.annotations.append(
        {
            "kind": SIZZLING_SOLOIST_RESOLUTION_ANNOTATION,
            "source_ref": intent.source_ref,
            "turn_sequence": turn_seq,
            "target_ref": target.ref,
        }
    )
    resolution_count = sizzling_soloist_resolution_count_this_turn(state, intent.source_ref, turn_seq)

    source_card = _card_by_ref(sink, intent.source_ref)
    if source_card is not None:
        effect_source = ResolutionEffectSource(
            stack_ref=intent.source_ref,
            object_id=source_card.object_id,
            logical_object_id=source_card.logical_object_id,
            card_ref=source_card.ref,
        )
    else:
        effect_source = ResolutionEffectSource(stack_ref=intent.source_ref)

    cant_block_rule = create_resolution_declaration_rule_effect(
        sink,
        source=effect_source,
        targets=(target,),
        restriction=temporary_declaration_restriction("cant_block"),
        duration=ContinuousEffectDuration.UNTIL_END_OF_TURN,
    )

    must_attack_rule = None
    is_second = resolution_count == 2
    if is_second:
        must_attack_req = DeclarationRequirementTemplate(
            "intrinsic-attack-each-combat-if-able-v1",
            "attack",
            "attack_each_combat",
        )
        must_attack_rule = create_resolution_declaration_rule_effect(
            sink,
            source=effect_source,
            targets=(target,),
            restriction=must_attack_req,
            duration=ContinuousEffectDuration.UNTIL_END_OF_TURN,
            expires_on_next_turn_of=target.controller,
        )
        state.annotations.append(
            {
                "kind": SIZZLING_SOLOIST_MUST_ATTACK_ANNOTATION,
                "source_ref": intent.source_ref,
                "target_ref": target.ref,
                "controller": target.controller,
                "turn_sequence": turn_seq,
            }
        )

    details = {
        "outcome": "applied",
        "source_ref": intent.source_ref,
        "target_ref": target.ref,
        "target_name": target.printed_name,
        "resolution_count": resolution_count,
        "cant_block_effect_id": cant_block_rule.effect_id if cant_block_rule is not None else None,
        "must_attack_next_combat": is_second,
        "must_attack_effect_id": must_attack_rule.effect_id if must_attack_rule is not None else None,
    }
    _log_event(
        sink,
        intent.actor,
        SIZZLING_SOLOIST_EVENT,
        f"{SIZZLING_SOLOIST_NAME}: {target.printed_name} can't block this turn"
        + (" and must attack during its controller's next combat phase if able" if is_second else ""),
        details,
    )
    return intent.actor, details


def execute_p2_b3_50_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, ProtectionRacketIntent):
        return _execute_protection_racket(sink, intent)
    if isinstance(intent, SizzlingSoloistIntent):
        return _execute_sizzling_soloist(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b3_50 intent: {type(intent).__name__}")
