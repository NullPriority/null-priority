"""Sycorax Commander (CR 701.55): ETB each opponent faces a villainous choice."""

from __future__ import annotations

from collections.abc import Mapping
import re

from ..errors import GameRuleError
from ..zone_trigger_events import ZoneTransitionKind
from .effect_shape_walkers import nested_effects
from .rdup_2_common import (
    clean_effect,
    normalize_clause,
    validate_resolving_trigger,
    validate_trigger_program,
)


OPERATION = "sycorax_villainous_choice"
APPLY_FIELD = "sycorax_apply_villainous_branch"
TEMPLATE = "etb-villainous-choice-wheel-or-hand-damage-v1"
EVENT = "permanent.enter"
EVENT_CONDITION = {"field": "card", "op": "eq", "value": "$source.ref"}
OPTION_A = "Discard your hand, then draw that many cards minus one"
OPTION_B = "This creature deals damage to you equal to the number of cards in your hand"
DEPENDENCIES = (
    "damage.amount.positive",
    "damage.result.player_life",
    "effect.choice.optional_fixed",
    "trigger.effect.fixed_event",
    "trigger.event.normalized_zone_change",
    "trigger.placement.apnap",
    "zone.change.destination_replacement",
    "zone.draw.library_to_hand",
)


def instruction(player: str = "$controller") -> dict:
    return {"op": OPERATION, "schema_version": 1, "player": player}


def matches_clause(text: str) -> bool:
    normalized = normalize_clause(text, strip_prefix=True)
    return re.fullmatch(
        r"when this creature enters, each opponent faces a villainous choice [—-] "
        r"that opponent discards all the cards in their hand, then draws that many cards minus one, "
        r"or this creature deals damage to that player equal to the number of cards in their hand\.",
        normalized,
        re.IGNORECASE,
    ) is not None


def program_dependencies(program) -> tuple[str, ...]:
    if not any(
        effect.get("op") == OPERATION or APPLY_FIELD in effect
        for effect in nested_effects((program.effects, program.handlers))
    ):
        return ()
    return validate_trigger_program(
        program,
        event=EVENT,
        event_condition=EVENT_CONDITION,
        expected_effects=(instruction(),),
        dependencies=DEPENDENCIES,
        error="Sycorax Commander requires its exact ETB villainous choice trigger",
        check_schema_version_index=0,
    )


def apply_branch(host, effect: Mapping, *, actor: str, operation: str, reason: str):
    from ..zone_transitions import ZoneTransitionOwner

    del operation
    clean = clean_effect(effect)
    if (
        set(clean) != {"op", APPLY_FIELD, "branch", "opponent"}
        or clean.get("op") != "move"
        or type(clean.get(APPLY_FIELD)) is not int
        or clean.get("branch") not in {"wheel", "damage"}
        or type(clean.get("opponent")) is not str
        or not clean["opponent"]
    ):
        raise GameRuleError("Sycorax Commander branch instruction is malformed")
    try:
        item = validate_resolving_trigger(
            host,
            effect,
            actor=actor,
            event=EVENT,
            program_dependencies=program_dependencies,
            dependencies=DEPENDENCIES,
            error="Sycorax Commander lost its trusted resolving ETB trigger",
        )
    except (TypeError, ValueError, KeyError) as exc:
        raise GameRuleError(str(exc)) from exc

    opponent = clean["opponent"]
    if opponent not in host.active_seats or opponent == actor:
        return None
    hand = host.state.players[opponent].zones["hand"]
    if clean["branch"] == "wheel":
        owner_transitions = ZoneTransitionOwner(host)
        to_discard = list(hand)
        discarded = 0
        for oid in to_discard:
            card = host.state.cards.get(oid)
            if card is None or card.zone != "hand":
                continue
            prior_id = card.logical_object_id
            owner_transitions.move_card(
                oid,
                "graveyard",
                reason=reason or "Sycorax Commander discard",
                semantic_events=True,
                transition_kind=ZoneTransitionKind.DISCARD,
            )
            after = host.state.cards.get(oid)
            if after is None or after.zone != "hand" or after.logical_object_id != prior_id:
                discarded += 1
        draw_count = discarded - 1
        if draw_count > 0:
            host.apply_effect(
                {"op": "draw", "player": opponent, "count": draw_count, "private": True},
                actor=actor,
            )
        return discarded

    damage_amount = len(hand)
    if damage_amount > 0:
        source_card = host.state.cards.get(item.source_object_id) if item.source_object_id else None
        source_ref = source_card.ref if source_card is not None else item.source_ref
        host.apply_effect(
            {"op": "damage", "source": source_ref, "target": opponent, "amount": damage_amount},
            actor=actor,
        )
    return damage_amount
