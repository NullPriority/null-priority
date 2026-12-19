"""Sycorax Commander (CR 701.55): ETB each opponent faces a villainous choice."""

from __future__ import annotations

from collections.abc import Mapping
import re

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..errors import GameRuleError
from ..replacement.immutable import FrozenMap, thaw_value
from ..zone_trigger_events import ZoneTransitionKind
from .effect_shape_walkers import nested_effects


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
    normalized = " ".join(text.replace("’", "'").split())
    normalized = re.sub(r"^[A-Z][A-Za-z' ]{0,40} [—-] ", "", normalized)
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
    if (
        (program.event, program.active_zone) != (EVENT, "battlefield")
        or FrozenMap(program.event_condition or {}) != FrozenMap(EVENT_CONDITION)
        or program.target_schema is not None
        or program.cost_schema is not None
        or program.handlers
        or program.trigger_limit is not None
        or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage
        or len(program.effects) != 1
        or type(program.effects[0].get("schema_version")) is not int
        or thaw_value(FrozenMap(program.effects[0])) != instruction()
    ):
        raise ValueError("Sycorax Commander requires its exact ETB villainous choice trigger")
    return DEPENDENCIES


def _validate_resolving_trigger(host, effect: Mapping, *, actor: str):
    from ..continuous_effect_state import ResolutionEffectSource

    source_meta = ResolutionEffectSource.from_effect(effect)
    item = next((entry for entry in host.state.stack if entry.ref == source_meta.stack_ref), None)
    program = host.semantics.get(item.semantic_key) if item is not None else None
    if (
        item is None
        or item.kind not in {"triggered_ability", "triggered_ability_copy"}
        or item.controller != actor
        or actor not in host.active_seats
        or item.context.get("currently_resolving") is not True
        or item.context.get("event") != EVENT
        or program is None
        or not host.semantic_program_is_current_trusted(program)
        or not program_dependencies(program)
        or not set(DEPENDENCIES).issubset(program.capability_dependencies)
    ):
        raise ValueError("Sycorax Commander lost its trusted resolving ETB trigger")
    return item


def apply_branch(host, effect: Mapping, *, actor: str, operation: str, reason: str):
    from ..zone_transitions import ZoneTransitionOwner

    del operation
    clean = {k: v for k, v in effect.items() if k not in ("_runtime_source", "reason", "_replacement_selections")}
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
        item = _validate_resolving_trigger(host, effect, actor=actor)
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
            host._apply_effect(
                {"op": "draw", "player": opponent, "count": draw_count, "private": True},
                actor=actor,
            )
        return discarded

    damage_amount = len(hand)
    if damage_amount > 0:
        source_card = host.state.cards.get(item.source_object_id) if item.source_object_id else None
        source_ref = source_card.ref if source_card is not None else item.source_ref
        host._apply_effect(
            {"op": "damage", "source": source_ref, "target": opponent, "amount": damage_amount},
            actor=actor,
        )
    return damage_amount
