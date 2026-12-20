"""Stage B runtime helpers, intents, and stack binders for P2 Batch 3
``p2-sb-61`` (``p2-b3-01``).

Cards covered:
1. The Rani (``ac9b0bdf-caf8-4dba-a900-e59de35e77d7``, WHO, ``{1}{U}{B}{R}``)
   - Node 0: Whenever The Rani enters or attacks, create a red Aura enchantment
     token named Mark of the Rani attached to another target creature. That
     token has enchant creature and "Enchanted creature gets +2/+2 and is goaded."
   - Node 1: Whenever a goaded creature deals combat damage to one of your
     opponents, investigate.
2. The Seventh Doctor (``43e1b053-2cb9-4b1d-9e38-100cfa7267b6``, WHO, ``{3}{W}{U}``)
   - Node 0: Whenever The Seventh Doctor attacks, choose a card in your hand.
     Defending player guesses whether that card's mana value is greater than
     the number of artifacts you control. If they guessed wrong, you may cast
     it without paying its mana cost. If you don't cast a spell this way,
     investigate.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from ..model import GoadDesignation
from ..replacement.immutable import FrozenMap
from ..rules.p2_common import apnap_order
from .context import SemanticNodeError
from .intents import RecordChoiceIntent

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

THE_RANI_ORACLE_ID = "ac9b0bdf-caf8-4dba-a900-e59de35e77d7"
THE_RANI_NAME = "The Rani"
THE_RANI_MARK_CAPABILITY = "trigger.the_rani.etb_or_attack_mark_aura_token"
THE_RANI_INVESTIGATE_CAPABILITY = "trigger.the_rani.goaded_combat_damage_investigate"
THE_RANI_MARK_TEMPLATE_ID = "p2-b3-01-the-rani-mark-token-v1"
THE_RANI_INVESTIGATE_TEMPLATE_ID = "p2-b3-01-the-rani-investigate-v1"
THE_RANI_MARK_OP = "p2_b3_01_the_rani_mark_token"
THE_RANI_INVESTIGATE_OP = "p2_b3_01_the_rani_investigate"
THE_RANI_MARK_HANDLER_ID = "choice.p2_b3_01.the_rani_mark_token.v1"
THE_RANI_INVESTIGATE_HANDLER_ID = "choice.p2_b3_01.the_rani_investigate.v1"
THE_RANI_MARK_EVENT = "p2.b3_01.the_rani.mark_created"
THE_RANI_INVESTIGATE_EVENT = "p2.b3_01.the_rani.investigated"
THE_RANI_MARK_EFFECT_PREFIX = "p2-b3-01:mark-of-the-rani:"
THE_RANI_MARK_TOKEN_NAME = "Mark of the Rani"
THE_RANI_MARK_DEPS: tuple[str, ...] = ("combat.goad.attached_creature",)
THE_RANI_INVESTIGATE_DEPS: tuple[str, ...] = ("keyword_action.investigate.fixed",)

THE_SEVENTH_DOCTOR_ORACLE_ID = "43e1b053-2cb9-4b1d-9e38-100cfa7267b6"
THE_SEVENTH_DOCTOR_NAME = "The Seventh Doctor"
THE_SEVENTH_DOCTOR_CAPABILITY = (
    "trigger.the_seventh_doctor.attack_guess_mv_free_cast_or_investigate"
)
THE_SEVENTH_DOCTOR_TEMPLATE_ID = "p2-b3-01-the-seventh-doctor-attack-v1"
THE_SEVENTH_DOCTOR_OP = "p2_b3_01_the_seventh_doctor_attack"
THE_SEVENTH_DOCTOR_HANDLER_ID = "choice.p2_b3_01.the_seventh_doctor_attack.v1"
THE_SEVENTH_DOCTOR_REVEAL_EVENT = "p2.b3_01.the_seventh_doctor.guess_revealed"
THE_SEVENTH_DOCTOR_INVESTIGATE_EVENT = "p2.b3_01.the_seventh_doctor.investigated"
THE_SEVENTH_DOCTOR_CAST_EVENT = "p2.b3_01.the_seventh_doctor.free_cast"
THE_SEVENTH_DOCTOR_GUESS_VALUES: tuple[str, ...] = ("greater", "not_greater")
THE_SEVENTH_DOCTOR_DEPS: tuple[str, ...] = ("keyword_action.investigate.fixed",)

P2_B3_01_ORACLE_IDS: dict[str, str] = {
    THE_RANI_NAME: THE_RANI_ORACLE_ID,
    THE_SEVENTH_DOCTOR_NAME: THE_SEVENTH_DOCTOR_ORACLE_ID,
}

P2_B3_01_OPS: frozenset[str] = frozenset(
    {
        THE_RANI_MARK_OP,
        THE_RANI_INVESTIGATE_OP,
        THE_SEVENTH_DOCTOR_OP,
    }
)


# ---------------------------------------------------------------------------
# Shared live-state helpers
# ---------------------------------------------------------------------------

def _card_types(host: Any, card: Any) -> tuple[set[str], set[str], set[str]]:
    data = host._effective_card_data(card)
    type_line = str(data.get("type_line") or "")
    types, subtypes, supertypes = type_parts(type_line)
    return (
        {str(t).casefold() for t in types},
        {str(s).casefold() for s in subtypes},
        {str(s).casefold() for s in supertypes},
    )


def is_battlefield_creature(host: Any, card: Any) -> bool:
    if card is None or card.zone != "battlefield" or getattr(card, "phased_out", False):
        return False
    types, _, _ = _card_types(host, card)
    return "creature" in types


def count_controlled_artifacts(host: Any, seat: str) -> int:
    """Count unphased battlefield artifacts controlled by ``seat``."""
    total = 0
    for card in host.state.cards.values():
        if (
            card.zone != "battlefield"
            or card.controller != seat
            or getattr(card, "phased_out", False)
        ):
            continue
        types, _, _ = _card_types(host, card)
        if "artifact" in types:
            total += 1
    return total


def card_mana_value(host: Any, card: Any) -> int:
    """Return the integer mana value (CMC) of ``card``."""
    from .p2_b2_13_runtime import _card_mana_value

    return int(_card_mana_value(host, card))


def is_creature_goaded(host: Any, card: Any) -> bool:
    """Return True iff ``card`` is goaded (designation or attached Mark of the Rani)."""
    if card is None:
        return False
    if getattr(card, "goaded_by", None):
        return True
    obj_id = card.object_id
    for other in host.state.cards.values():
        if (
            other.zone == "battlefield"
            and not getattr(other, "phased_out", False)
            and getattr(other, "attached_to", None) == obj_id
            and str(getattr(other, "printed_name", "") or "") == THE_RANI_MARK_TOKEN_NAME
        ):
            return True
    return False


def _active_opponent_order(host: Any, controller: str) -> tuple[str, ...]:
    seats = tuple(host.state.turn_order)
    if controller not in seats:
        raise SemanticNodeError(f"Controller {controller!r} is not in turn order")
    ordered = apnap_order(seats, controller)
    active = set(host.active_seats)
    return tuple(seat for seat in ordered if seat != controller and seat in active)


def _resolve_defending_player(host: Any, item: Any, controller: str) -> str | None:
    context = getattr(item, "context", None) or {}
    for key in ("defending_player", "defender", "attacking_player_target"):
        candidate = context.get(key)
        if isinstance(candidate, str) and candidate != controller and candidate in host.active_seats:
            return candidate
    source_obj_id = getattr(item, "source_object_id", None)
    combat = getattr(host.state, "combat", None)
    if combat is not None and source_obj_id:
        attackers = getattr(combat, "attackers", None) or {}
        if isinstance(attackers, Mapping):
            target = attackers.get(source_obj_id)
            if isinstance(target, str) and target != controller and target in host.active_seats:
                return target
    opponents = _active_opponent_order(host, controller)
    return opponents[0] if opponents else None


def _resolve_damage_dealer(host: Any, context: Mapping[str, Any]) -> Any | None:
    for key in ("source_object_id", "source_ref", "source", "card"):
        val = context.get(key)
        if not isinstance(val, str) or not val:
            continue
        card = host.state.cards.get(val)
        if card is not None:
            return card
        card = next((c for c in host.state.cards.values() if c.ref == val), None)
        if card is not None:
            return card
    return None


def _create_clue_token(sink: Any, actor: str, *, reason: str) -> tuple[str, ...]:
    from ..fixed_token_production import PREDEFINED_TOKENS, predefined_token_identity
    from ..token_creation import create_tokens

    if actor not in sink.active_seats:
        return ()
    token_def = PREDEFINED_TOKENS["clue token"]
    name, chars = predefined_token_identity(token_def.name, token_def.characteristics)
    return create_tokens(
        sink,
        actor,
        name=name,
        quantity=1,
        tapped=False,
        characteristics=chars,
        reason=reason,
    )


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class TheRaniMarkTokenIntent:
    actor: str
    stack_ref: str
    target_ref: str
    expected_logical_object_id: str
    reason: str = "The Rani — create Mark of the Rani Aura token"


@dataclass(frozen=True, slots=True)
class P2B301InvestigateIntent:
    actor: str
    stack_ref: str
    event_code: str
    reason: str = "Investigate"


@dataclass(frozen=True, slots=True)
class TheSeventhDoctorCastIntent:
    actor: str
    stack_ref: str
    card_ref: str
    expected_logical_object_id: str
    reason: str = "The Seventh Doctor — cast card without paying its mana cost"


P2_B3_01_INTENT_TYPES: tuple[type, ...] = (
    TheRaniMarkTokenIntent,
    P2B301InvestigateIntent,
    TheSeventhDoctorCastIntent,
)


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def execute_the_rani_mark_token_intent(
    sink: Any,
    intent: TheRaniMarkTokenIntent,
) -> tuple[str, dict[str, Any]]:
    from ..continuous_effects import (
        ContinuousEffect,
        ContinuousEffectDuration,
        ContinuousEffectOrigin,
        ContinuousObjectIdentity,
        ContinuousOperation,
        Layer,
    )
    from ..continuous_effect_state import commit_continuous_effect
    from ..object_predicate import ObjectQuerySpec
    from ..token_creation import create_tokens

    actor = intent.actor
    if actor not in sink.active_seats:
        return actor, {"created": False, "reason": "controller_inactive"}

    target = next((c for c in sink.state.cards.values() if c.ref == intent.target_ref), None)
    if (
        target is None
        or not is_battlefield_creature(sink, target)
        or (
            intent.expected_logical_object_id
            and target.logical_object_id != intent.expected_logical_object_id
        )
    ):
        return actor, {"created": False, "reason": "target_illegal"}

    # Note: create_tokens() rejects raw Aura type_line without a pre-compiled
    # Enchant descriptor on the synthetic token oracle_id. Create the token as
    # a red Enchantment through create_tokens() (preserving token replacement
    # effects), then attach it and grant the Aura subtype + +2/+2 via
    # ContinuousEffects bound UNTIL_UNATTACHED.
    aura_characteristics: dict[str, Any] = {
        "type_line": "Enchantment",
        "colors": ["R"],
        "oracle_text": 'Enchant creature\nEnchanted creature gets +2/+2 and is goaded.',
        "keywords": ["Enchant"],
    }

    with sink.transaction():
        refs = create_tokens(
            sink,
            actor,
            name=THE_RANI_MARK_TOKEN_NAME,
            quantity=1,
            tapped=False,
            characteristics=aura_characteristics,
            reason=intent.reason,
        )
        if not refs:
            return actor, {"created": False, "reason": "token_creation_suppressed"}

        token_ref = refs[0]
        token_card = next(
            (c for c in sink.state.cards.values() if c.ref == token_ref),
            None,
        )
        if token_card is None:
            return actor, {"created": False, "reason": "token_missing"}

        token_card.attached_to = target.object_id

        # Grant Aura subtype on the token itself while attached.
        type_effect = ContinuousEffect(
            effect_id=f"{THE_RANI_MARK_EFFECT_PREFIX}type:{token_card.object_id}",
            source_id=token_card.object_id,
            layer=Layer.TYPE,
            sublayer="4",
            timestamp=sink._next_zone_timestamp(),
            operations=(
                ContinuousOperation("add_types", ("Aura",), field="subtypes"),
            ),
            origin=ContinuousEffectOrigin.RESOLUTION,
            duration=ContinuousEffectDuration.ZONE_OBJECT,
            applies=ObjectQuerySpec(zones=("battlefield",)),
            locked_objects=(
                ContinuousObjectIdentity(token_card.object_id, token_card.logical_object_id),
            ),
        )
        commit_continuous_effect(sink.state, type_effect)

        # Commit +2/+2 continuous effect bound to the Aura attachment.
        effect_id = f"{THE_RANI_MARK_EFFECT_PREFIX}{token_card.object_id}"
        effect = ContinuousEffect(
            effect_id=effect_id,
            source_id=token_card.object_id,
            layer=Layer.POWER_TOUGHNESS,
            sublayer="7c",
            timestamp=sink._next_zone_timestamp(),
            operations=(
                ContinuousOperation("modify_power_toughness", (2, 2)),
            ),
            origin=ContinuousEffectOrigin.RESOLUTION,
            duration=ContinuousEffectDuration.ZONE_OBJECT,
            applies=ObjectQuerySpec(zones=("battlefield",)),
            locked_objects=(
                ContinuousObjectIdentity(target.object_id, target.logical_object_id),
            ),
        )
        commit_continuous_effect(sink.state, effect)

        # Apply goad designation owned by controller.
        actor_state = sink.state.players.get(actor)
        turns_begun = int(getattr(actor_state, "turns_begun", 0) or 0)
        expires_at = turns_begun + 1
        turn_seq = int(getattr(sink.state, "turn_sequence", 0) or 0)
        existing = list(getattr(target, "goaded_by", None) or ())
        if not any(
            getattr(d, "player", None) == actor
            and int(getattr(d, "expires_at_turns_begun", 0)) >= expires_at
            for d in existing
        ):
            existing.append(
                GoadDesignation(
                    player=actor,
                    expires_at_turns_begun=expires_at,
                    created_turn_sequence=turn_seq,
                )
            )
            target.goaded_by = existing

        sink.record_choice_intent(
            RecordChoiceIntent(
                actor=actor,
                event_code=THE_RANI_MARK_EVENT,
                message=(
                    f"{actor} creates a {THE_RANI_MARK_TOKEN_NAME} Aura token "
                    f"attached to {target.printed_name}."
                ),
                details=FrozenMap(
                    {
                        "controller": actor,
                        "token_ref": token_ref,
                        "target_ref": target.ref,
                        "target_name": target.printed_name,
                        "pt_bonus": "+2/+2",
                        "goaded": True,
                    }
                ),
                changed_object_refs=(token_ref, target.ref),
                changed_players=(actor,),
            )
        )

    return actor, {
        "created": True,
        "token_ref": token_ref,
        "target_ref": target.ref,
    }


def execute_p2_b3_01_investigate_intent(
    sink: Any,
    intent: P2B301InvestigateIntent,
) -> tuple[str, dict[str, Any]]:
    actor = intent.actor
    if actor not in sink.active_seats:
        return actor, {"clue_refs": ()}
    with sink.transaction():
        refs = _create_clue_token(sink, actor, reason=intent.reason)
        if refs:
            sink.record_choice_intent(
                RecordChoiceIntent(
                    actor=actor,
                    event_code=intent.event_code,
                    message=f"{actor} investigates (creates a Clue token).",
                    details=FrozenMap(
                        {
                            "player": actor,
                            "clue_refs": refs,
                        }
                    ),
                    changed_object_refs=refs,
                    changed_players=(actor,),
                )
            )
    return actor, {"clue_refs": refs}


def execute_the_seventh_doctor_cast_intent(
    sink: Any,
    intent: TheSeventhDoctorCastIntent,
) -> tuple[str, dict[str, Any]]:
    from .p2_b2_13_runtime import _commit_selected_free_cast

    actor = intent.actor
    if actor not in sink.active_seats:
        return actor, {"cast": False, "reason": "controller_inactive"}
    with sink.transaction():
        result = _commit_selected_free_cast(
            sink,
            actor=actor,
            stack_ref=intent.stack_ref,
            card_ref=intent.card_ref,
            expected_logical_object_id=intent.expected_logical_object_id,
            origin="hand",
            id_prefix="the-seventh-doctor-free",
            payment_tag="the-seventh-doctor",
        )
        if result.get("cast"):
            sink.record_choice_intent(
                RecordChoiceIntent(
                    actor=actor,
                    event_code=THE_SEVENTH_DOCTOR_CAST_EVENT,
                    message=(
                        f"{actor} casts {result.get('name', intent.card_ref)} "
                        f"without paying its mana cost via {THE_SEVENTH_DOCTOR_NAME}."
                    ),
                    details=FrozenMap(
                        {
                            "player": actor,
                            "card_ref": intent.card_ref,
                            "card_name": str(result.get("name") or ""),
                        }
                    ),
                    changed_object_refs=(intent.card_ref,),
                    changed_players=(actor,),
                )
            )
        else:
            # If the card could not be cast this way, investigate per oracle text.
            clue_refs = _create_clue_token(
                sink,
                actor,
                reason=f"{THE_SEVENTH_DOCTOR_NAME} — investigate (spell not cast)",
            )
            result = {**result, "clue_refs": clue_refs}
    return actor, result


def execute_p2_b3_01_intent(sink: Any, intent: Any) -> tuple[str, Any]:
    if isinstance(intent, TheRaniMarkTokenIntent):
        return execute_the_rani_mark_token_intent(sink, intent)
    if isinstance(intent, P2B301InvestigateIntent):
        return execute_p2_b3_01_investigate_intent(sink, intent)
    if isinstance(intent, TheSeventhDoctorCastIntent):
        return execute_the_seventh_doctor_cast_intent(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b3_01 intent type: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b3_01_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> Mapping[str, Any] | None:
    """Bind resolving stack item facts for The Rani and The Seventh Doctor."""
    op = raw_effect.get("op")
    if op not in P2_B3_01_OPS:
        return None
    if raw_effect.get("p2_b3_01_version") != 1:
        raise SemanticNodeError(f"{op} effect version must be 1")

    controller = item.controller
    if controller not in host.active_seats:
        return None

    if op == THE_RANI_MARK_OP:
        if "_stack_ref" in raw_effect and "_source_object_id" in raw_effect:
            return raw_effect
        return FrozenMap(
            {
                "op": THE_RANI_MARK_OP,
                "p2_b3_01_version": 1,
                "player": controller,
                "_stack_ref": item.ref,
                "_source_object_id": str(getattr(item, "source_object_id", None) or ""),
            }
        )

    if op == THE_RANI_INVESTIGATE_OP:
        if "_should_investigate" in raw_effect and "_stack_ref" in raw_effect:
            return raw_effect
        context = getattr(item, "context", None) or {}
        is_combat = context.get("combat") is True
        target_kind = context.get("target_kind")
        damaged_player = context.get("target") or context.get("player")
        is_opponent = (
            isinstance(damaged_player, str)
            and damaged_player != controller
            and damaged_player in host.active_seats
        )
        dealer_goaded = False
        if context.get("source_goaded") is True:
            dealer_goaded = True
        else:
            dealer = _resolve_damage_dealer(host, context)
            dealer_goaded = is_creature_goaded(host, dealer)
        should_investigate = bool(
            is_combat and target_kind == "player" and is_opponent and dealer_goaded
        )
        return FrozenMap(
            {
                "op": THE_RANI_INVESTIGATE_OP,
                "p2_b3_01_version": 1,
                "player": controller,
                "_stack_ref": item.ref,
                "_should_investigate": should_investigate,
            }
        )

    if op == THE_SEVENTH_DOCTOR_OP:
        # Short-circuit when continuation markers are already present (CR multi-step).
        if "_phase" in raw_effect:
            return raw_effect
        defender = _resolve_defending_player(host, item, controller)
        if defender is None:
            return None
        hand_mvs: dict[str, int] = {}
        hand_names: dict[str, str] = {}
        hand_is_land: dict[str, bool] = {}
        for card in host.state.cards.values():
            if card.owner == controller and card.zone == "hand":
                hand_mvs[card.ref] = card_mana_value(host, card)
                hand_names[card.ref] = str(card.printed_name or card.ref)
                types, _, _ = _card_types(host, card)
                hand_is_land[card.ref] = "land" in types
        return FrozenMap(
            {
                "op": THE_SEVENTH_DOCTOR_OP,
                "p2_b3_01_version": 1,
                "player": controller,
                "_controller": controller,
                "_defender": defender,
                "_stack_ref": item.ref,
                "_phase": "choose_card",
                "_hand_mana_values": FrozenMap(hand_mvs),
                "_hand_names": FrozenMap(hand_names),
                "_hand_is_land": FrozenMap(hand_is_land),
            }
        )

    return None


__all__ = [
    "P2B301InvestigateIntent",
    "P2_B3_01_INTENT_TYPES",
    "P2_B3_01_OPS",
    "P2_B3_01_ORACLE_IDS",
    "THE_RANI_INVESTIGATE_CAPABILITY",
    "THE_RANI_INVESTIGATE_DEPS",
    "THE_RANI_INVESTIGATE_EVENT",
    "THE_RANI_INVESTIGATE_HANDLER_ID",
    "THE_RANI_INVESTIGATE_OP",
    "THE_RANI_INVESTIGATE_TEMPLATE_ID",
    "THE_RANI_MARK_CAPABILITY",
    "THE_RANI_MARK_DEPS",
    "THE_RANI_MARK_EFFECT_PREFIX",
    "THE_RANI_MARK_EVENT",
    "THE_RANI_MARK_HANDLER_ID",
    "THE_RANI_MARK_OP",
    "THE_RANI_MARK_TEMPLATE_ID",
    "THE_RANI_MARK_TOKEN_NAME",
    "THE_RANI_NAME",
    "THE_RANI_ORACLE_ID",
    "THE_SEVENTH_DOCTOR_CAPABILITY",
    "THE_SEVENTH_DOCTOR_CAST_EVENT",
    "THE_SEVENTH_DOCTOR_DEPS",
    "THE_SEVENTH_DOCTOR_GUESS_VALUES",
    "THE_SEVENTH_DOCTOR_HANDLER_ID",
    "THE_SEVENTH_DOCTOR_INVESTIGATE_EVENT",
    "THE_SEVENTH_DOCTOR_NAME",
    "THE_SEVENTH_DOCTOR_OP",
    "THE_SEVENTH_DOCTOR_ORACLE_ID",
    "THE_SEVENTH_DOCTOR_REVEAL_EVENT",
    "THE_SEVENTH_DOCTOR_TEMPLATE_ID",
    "TheRaniMarkTokenIntent",
    "TheSeventhDoctorCastIntent",
    "bind_p2_b3_01_effect",
    "card_mana_value",
    "count_controlled_artifacts",
    "execute_p2_b3_01_intent",
    "execute_p2_b3_01_investigate_intent",
    "execute_the_rani_mark_token_intent",
    "execute_the_seventh_doctor_cast_intent",
    "is_battlefield_creature",
    "is_creature_goaded",
]
