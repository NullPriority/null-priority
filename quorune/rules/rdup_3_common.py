"""Shared parameterized helpers for R-dup-3 rules clusters."""

from __future__ import annotations

from ..attack_transition_model import AttackTransitionEvent
from ..event_player_modifier_model import DEFENDING_PLAYER_REFERENCE
from ..replacement.immutable import thaw_value
from .effect_shape_walkers import nested_effects

SOURCE_ATTACK = {"field": "card", "op": "eq", "value": "$source.ref"}


def defending_player_damage_effect(field: str) -> dict:
    return {"op": "damage", "source": "$source", "target": DEFENDING_PLAYER_REFERENCE, field: 1}


def defending_player_damage_capabilities(
    value, target_schema, *, field: str, capability: str
) -> tuple[str, ...]:
    if (
        target_schema is not None
        or type(value.get(field)) is not int
        or thaw_value(value) != defending_player_damage_effect(field)
    ):
        return ()
    from .damage_capability_shapes import fixed_damage_node_capabilities

    ordinary = fixed_damage_node_capabilities(
        effects=({"op": "damage", "source": "$source", "target": "$controller", "amount": 1},),
        target_schema=None,
        mechanic_ids=("cr-120-damage",),
    )
    return (*ordinary, capability, "state_query.permanent.public_state_predicate") if ordinary else ()


def defending_player_damage_runtime_dependencies(
    program, *, field: str, capability: str, label: str
) -> tuple[str, ...]:
    if capability not in program.capability_dependencies and not any(
        field in row for row in nested_effects((program.effects, program.handlers))
    ):
        return ()
    if (
        (program.event, program.active_zone) != ("creature.attacks", "battlefield")
        or thaw_value(program.event_condition) != SOURCE_ATTACK
        or program.cost_schema is not None
        or len(program.effects) != 1
        or program.handlers
        or "cr-120-damage" not in program.coverage
    ):
        raise ValueError(f"{label} requires one exact source attack")
    required = defending_player_damage_capabilities(
        program.effects[0], program.target_schema, field=field, capability=capability
    )
    if not required:
        raise ValueError(f"{label} requires the closed non-targeted defender result")
    return (*required, "trigger.event.normalized_self_attack", "trigger.placement.apnap")


def bind_defending_player_damage(
    host, item, raw, *, field: str, capability: str, label: str, count_for_defender
):
    if field not in raw:
        return raw
    program = host.semantics.get(item.semantic_key)
    if (
        item.kind != "triggered_ability"
        or item.context.get("event") != "creature.attacks"
        or item.context.get("currently_resolving") is not True
        or program is None
        or not host.semantic_program_is_current_trusted(program)
        or not defending_player_damage_capabilities(
            raw, program.target_schema, field=field, capability=capability
        )
        or thaw_value(program.effects[0]) != raw
    ):
        raise ValueError(f"{label} requires its admitted attack trigger")
    _, defender = resolving_attack_defender(host, item, label)
    if defender not in host.active_seats:
        return None
    count = count_for_defender(host, item, defender)
    return {"op": "damage", "source": "$source", "target": defender, "amount": count} if count else None


def resolving_attack_defender(host, item, label):
    """Validate the occurrence and follow the original attacker if combat was redirected."""
    transition = AttackTransitionEvent.from_dict(item.context.get("attack_transition"))
    attacker = next((row for row in transition.participants if row.object_id == item.source_object_id), None)
    assignment = next(
        (row for row in transition.assignments if row.attacker_object_id == item.source_object_id), None
    )
    if (
        attacker is None
        or assignment is None
        or transition.transition_id != item.context.get("event_id")
        or attacker.reference != item.context.get("card")
        or attacker.controller != item.context.get("controller")
        or assignment.recipient.reference != item.context.get("defender")
        or assignment.recipient.defending_player != item.context.get("defending_player")
    ):
        raise ValueError(f"{label} lost its original defending player")
    from ..combat_relationship_state import AttackDeclarationAssignment

    state = host.state
    if state.phase != "combat" or state.turn_sequence != transition.turn_sequence:
        raise ValueError(f"{label} lost its combat")
    oid = attacker.object_id
    source = state.cards.get(oid)
    target = state.combat.attackers.get(oid)
    if (
        target is not None
        and source is not None
        and source.zone == "battlefield"
        and not source.phased_out
        and source.logical_object_id == attacker.logical_object_id
    ):
        defender = host._defending_player_for_attacker(oid, target)
        if defender is None:
            raise ValueError(f"{label} lost its current defending player")
        return attacker, defender

    # CR 508.5. Removal ends the live edge. A blink also replaces the card's
    # identity, so validate history against the attack event, never the new card.
    last = state.combat.last_attacks.get(oid)
    if not isinstance(last, dict) or last.get("attacker") != attacker.logical_object_id:
        raise ValueError(f"{label} lost its last attack")
    previous = AttackDeclarationAssignment(
        oid, last.get("target"), last.get("kind"), last.get("defending_player"),
        last.get("logical_object_id"),
    )
    if (last != {"attacker": attacker.logical_object_id, **previous.target_context}
            or previous.defending_player not in state.players):
        raise ValueError(f"{label} lost its last defending player")
    return attacker, previous.defending_player


def validate_single_effect_branch(
    program,
    *,
    events,
    active_zone: str,
    expected_effect,
    expected_target=None,
    dependencies: tuple[str, ...],
    error_message: str,
) -> tuple[str, ...]:
    target_ok = (
        program.target_schema is None
        if expected_target is None
        else thaw_value(program.target_schema) == expected_target
    )
    if (
        program.event not in events
        or program.active_zone != active_zone
        or not target_ok
        or program.cost_schema is not None
        or program.handlers
        or len(program.effects) != 1
        or thaw_value(program.effects[0]) != expected_effect
    ):
        raise ValueError(error_message)
    return dependencies


def attached_player_attack_program_dependencies(
    program,
    *,
    capability: str,
    field: str,
    expected_effects,
    first_effect_check,
    dependencies: tuple[str, ...],
    error_message: str,
) -> tuple[str, ...]:
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
    from ..attack_batch_model import (
        ATTACHED_PLAYER_ATTACK_VARIANT,
        DIRECT_PLAYER_ATTACK_EVENT,
        direct_player_attack_condition,
    )
    from .effect_shape_walkers import contains_nested_key

    if capability not in program.capability_dependencies and not contains_nested_key(
        (program.effects, program.handlers), field
    ):
        return ()
    if (
        (program.event, program.active_zone) != (DIRECT_PLAYER_ATTACK_EVENT, "battlefield")
        or thaw_value(program.event_condition) != direct_player_attack_condition(ATTACHED_PLAYER_ATTACK_VARIANT)
        or program.target_schema is not None
        or program.cost_schema is not None
        or program.handlers
        or program.trigger_limit is not None
        or "intervening_condition" in program.coverage
        or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage
        or tuple(thaw_value(effect) for effect in program.effects) != expected_effects
        or not first_effect_check(program.effects[0])
        or type(program.effects[1][field]) is not int
    ):
        raise ValueError(error_message)
    return dependencies
