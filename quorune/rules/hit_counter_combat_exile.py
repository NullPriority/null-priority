"""Combat damage exile with hit counter, 3-exiled-hit-card loss check, and owner shuffle (Etrata)."""

from __future__ import annotations

from collections.abc import Mapping
import re

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..errors import GameRuleError
from ..replacement.immutable import FrozenMap, thaw_value
from .effect_shape_walkers import nested_effects
from .event_outcome_shapes import PLAYER_LOSS_CAPABILITY
from .source_references import SourceReferenceSpec


OPERATION = "exile"
FIELD = "combat_damage_exile_hit_counter_loss_shuffle"
TEMPLATE = "combat-damage-exile-hit-counter-three-loss-shuffle-self-v1"
EVENT = "damage.dealt.self"
TARGET_SCHEMA = {
    "zones": ["battlefield"],
    "categories": ["permanent"],
    "types_any": ["creature"],
    "controller_seat": "$context.target",
    "count": 1,
}
DEPENDENCIES = (
    "permanent.exile.effect",
    "zone.change.destination_replacement",
    "counter.producer.fixed_effect",
    PLAYER_LOSS_CAPABILITY,
    "library.shuffle.fixed_controller",
    "trigger.event.normalized_damage",
    "trigger.placement.apnap",
    "target.revalidate_resolution",
)


def event_condition() -> dict:
    from ..compiler.fixed_public_event_trigger_bindings import source_damage_incarnation_condition

    return {
        "all": [
            {"field": "target_kind", "op": "eq", "value": "player"},
            {"field": "combat", "op": "truthy", "value": True},
            source_damage_incarnation_condition(),
        ],
    }


def instruction() -> dict:
    return {
        "op": OPERATION,
        "card": "$target.0",
        "schema_version": 1,
        FIELD: 1,
    }


def validate_instruction(effect: Mapping, *, resolved_card_ref: str | None = None) -> None:
    if (
        not isinstance(effect, Mapping)
        or set(effect) != {"op", "card", "schema_version", FIELD}
        or effect.get("op") != OPERATION
        or type(effect.get("schema_version")) is not int
        or effect["schema_version"] != 1
        or type(effect.get(FIELD)) is not int
        or effect[FIELD] != 1
    ):
        raise ValueError("Combat-damage hit-counter exile instruction is malformed")
    expected_card = "$target.0" if resolved_card_ref is None else resolved_card_ref
    if type(effect.get("card")) is not str or effect["card"] != expected_card:
        raise ValueError("Combat-damage hit-counter exile lost its target binding")


def matches_clause(text: str, *, card_name: str) -> bool:
    normalized = " ".join(text.replace("’", "'").split())
    match = re.fullmatch(
        r"whenever (?P<s1>.+?) deals combat damage to a player, exile target creature that player controls "
        r"and put a hit counter on that card\. that player loses the game if they own three or more exiled "
        r"cards with hit counters on them\. (?P<s2>.+?)'s owner shuffles (?P<s3>.+?) into their library\.",
        normalized,
        re.IGNORECASE,
    )
    if match is None:
        return False
    ref = SourceReferenceSpec(card_name)
    return (
        ref.matches(match.group("s1"))
        and ref.matches(match.group("s2"))
        and (ref.matches(match.group("s3")) or match.group("s3").casefold() == "it")
    )


def program_dependencies(program) -> tuple[str, ...]:
    if not any(FIELD in effect for effect in nested_effects((program.effects, program.handlers))):
        return ()
    if (
        (program.event, program.active_zone) != (EVENT, "battlefield")
        or FrozenMap(program.event_condition or {}) != FrozenMap(event_condition())
        or not isinstance(program.target_schema, Mapping)
        or type(program.target_schema.get("count")) is not int
        or thaw_value(FrozenMap(program.target_schema)) != TARGET_SCHEMA
        or program.cost_schema is not None
        or program.handlers
        or program.trigger_limit is not None
        or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage
        or len(program.effects) != 1
    ):
        raise ValueError("Combat-damage hit-counter exile requires its exact combat trigger and target")
    validate_instruction(program.effects[0])
    return DEPENDENCIES


def apply_hit_counter_combat_exile(host, effect: Mapping, *, actor: str, operation: str, reason: str):
    from ..continuous_effect_state import ResolutionEffectSource
    from ..counter_placement import (
        CounterPlacementError, CounterPlacementRequest,
        commit_prepared_counter_placements, prepare_counter_placements,
    )
    from ..zone_transitions import ZoneTransitionOwner

    del operation
    clean = {k: v for k, v in effect.items() if k not in ("_runtime_source", "reason", "_replacement_selections")}
    try:
        source_meta = ResolutionEffectSource.from_effect(effect)
        item = next((entry for entry in host.state.stack if entry.ref == source_meta.stack_ref), None)
        program = host.semantics.get(item.semantic_key) if item is not None else None
        if (
            item is None
            or item.kind not in {"triggered_ability", "triggered_ability_copy"}
            or item.controller != actor
            or actor not in host.active_seats
            or item.context.get("currently_resolving") is not True
            or len(item.targets) != 1
            or program is None
            or not host.semantic_program_is_current_trusted(program)
            or not program_dependencies(program)
            or not set(DEPENDENCIES).issubset(program.capability_dependencies)
        ):
            raise ValueError("Combat-damage hit-counter exile lost its trusted resolving trigger")
        target_ref = item.targets[0]
        validate_instruction(clean, resolved_card_ref=target_ref)
    except (TypeError, ValueError, KeyError) as exc:
        raise GameRuleError(str(exc)) from exc

    damaged_seat = item.context.get("target")
    if type(damaged_seat) is not str or damaged_seat not in host.state.players:
        raise GameRuleError("Combat-damage hit-counter exile lost its damaged player")

    target_card = next((c for c in host.state.cards.values() if c.ref == target_ref), None)
    if target_card is not None and target_card.zone == "battlefield":
        ZoneTransitionOwner(host).move_card(
            target_card.object_id,
            "exile",
            reason=reason or "Exile with hit counter",
            semantic_events=True,
            replacement_selections=effect.get("_replacement_selections", ()),
        )
        exiled = host.state.cards.get(target_card.object_id)
        if exiled is not None and exiled.zone == "exile":
            try:
                prepared = prepare_counter_placements(
                    host,
                    (CounterPlacementRequest(
                        subject_kind="permanent",
                        subject_id=exiled.object_id,
                        counter_name="hit",
                        amount=1,
                        placing_player=actor,
                        source_ref=item.ref,
                        effect_generated=True,
                    ),),
                )
                commit_prepared_counter_placements(host, prepared, reason=reason or "Put hit counter on exiled card")
            except CounterPlacementError as exc:
                raise GameRuleError(str(exc)) from exc

    hit_exiled_count = sum(
        1
        for card in host.state.cards.values()
        if card.zone == "exile" and card.owner == damaged_seat and card.counters.get("hit", 0) > 0
    )
    if hit_exiled_count >= 3 and damaged_seat in host.active_seats:
        host._eliminate_players(
            (damaged_seat,),
            reason=reason or "Three or more exiled cards with hit counters",
        )

    source_card = host.state.cards.get(item.source_object_id) if item.source_object_id else None
    owner = source_card.owner if source_card is not None else item.context.get("owner")
    expected_identity = item.context.get("source_logical_object_id")
    if (
        source_card is not None
        and source_card.zone == "battlefield"
        and (not expected_identity or source_card.logical_object_id == expected_identity)
    ):
        owner = source_card.owner
        ZoneTransitionOwner(host).move_card(
            source_card.object_id,
            "library",
            reason=reason or "Shuffle source into owner's library",
            semantic_events=True,
        )
    if type(owner) is str and owner in host.active_seats:
        host.shuffle_library(owner, reason=reason or "Shuffle source into owner's library")
    return hit_exiled_count
