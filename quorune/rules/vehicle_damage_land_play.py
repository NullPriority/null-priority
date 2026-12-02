"""Retain only land-play permission from a Vehicle's actual damage exile."""

from collections.abc import Mapping

from ..continuous_effect_state import ResolutionEffectSource
from ..errors import GameRuleError
from ..replacement.immutable import FrozenMap, thaw_value
from ..zone_transitions import ZoneTransitionOwner


CAPABILITY = "zone.exile.vehicle_damage_land_play"
OPERATION = "exile_vehicle_damage_land_play"
EVENT = "damage.dealt"
TEMPLATE = "vehicle-combat-damage-exile-land-play-v1"
MECHANIC = "vehicle-combat-damage-land-play"
PERMISSION_FIELD = "vehicle_damage_exile_land_play"
DEPENDENCIES = (
    CAPABILITY, "trigger.event.normalized_damage", "trigger.effect.fixed_event",
    "trigger.placement.apnap", "zone.change.destination_replacement",
)


def damage_condition():
    return {"all": [
        {"field": "source_controller", "op": "eq", "value": "$source.controller"},
        {"field": "source_subtypes", "op": "contains_any", "value": ["vehicle"]},
        {"field": "target_kind", "op": "eq", "value": "player"},
        {"field": "combat", "op": "truthy", "value": True},
    ]}


def compiled_effect():
    return {"op": OPERATION, "schema_version": 1}


def program_dependencies(program):
    if (program.provenance.get("template_id") != TEMPLATE and CAPABILITY not in program.capability_dependencies
            and not any(effect.get("op") == OPERATION for effect in program.effects)):
        return ()
    if ((program.event, program.active_zone) != (EVENT, "battlefield") or program.handlers
            or program.target_schema is not None or program.cost_schema is not None
            or thaw_value(program.event_condition) != damage_condition()
            or len(program.effects) != 1 or type(program.effects[0].get("schema_version")) is not int
            or thaw_value(program.effects[0]) != compiled_effect()):
        raise ValueError("Vehicle damage access requires its exact committed occurrence and land-only result")
    return DEPENDENCIES


def resolve_vehicle_damage_land_play(host, effect, *, actor, reason, operation):
    del operation
    try:
        source = ResolutionEffectSource.from_effect(effect)
    except ValueError as exc:
        raise GameRuleError(str(exc)) from exc
    item = next((row for row in host.state.stack if row.ref == source.stack_ref), None)
    program = host.semantics.get(item.semantic_key) if item is not None else None
    required = program_dependencies(program) if program is not None else ()
    material = {key: value for key, value in effect.items() if key not in {"_runtime_source", "_replacement_selections", "reason"}}
    if (item is None or item.kind not in {"triggered_ability", "triggered_ability_copy"}
            or item.controller != actor or item.context.get("currently_resolving") is not True
            or not required or not set(required) <= set(program.capability_dependencies)
            or type(material.get("schema_version")) is not int or material != compiled_effect()
            or item.context.get("event") != EVENT):
        raise GameRuleError("Land-only exile access requires the actual resolving Vehicle damage ability")
    facts = item.context
    damaged = facts.get("target")
    amount = facts.get("amount")
    if (damaged not in host.state.players or type(amount) is not int or amount <= 0
            or facts.get("target_kind") != "player" or facts.get("combat") is not True
            or "vehicle" not in facts.get("source_subtypes", ())):
        raise GameRuleError("The committed Vehicle damage did not record its player and positive amount")
    if damaged not in host.active_seats:
        return ()
    ids = host.state.players[damaged].zones["library"]
    moved = ZoneTransitionOwner(host).move_cards_simultaneously(
        tuple((oid, "exile") for oid in reversed(ids[-amount:])),
        reason=reason, replacement_selections=tuple(effect.get("_replacement_selections", ())),
    )
    exposed = []
    for card in moved:
        if card.zone != "exile" or card.face_down or not card.is_card_object:
            continue
        original = card.annotations.get(PERMISSION_FIELD)
        grants = dict(original) if isinstance(original, Mapping) else {}
        grants[actor] = card.logical_object_id
        card.annotations[PERMISSION_FIELD] = grants
        exposed.append(card.ref)
    return tuple(exposed)


def current_vehicle_damage_land_permission(state, seat, card):
    grants = card.annotations.get(PERMISSION_FIELD)
    player = state.players.get(seat)
    if (not isinstance(grants, Mapping) or grants.get(seat) != card.logical_object_id
            or card.zone != "exile" or card.face_down or not card.is_card_object
            or player is None or not player.in_game):
        return None
    return {"player": seat, "zone": "exile", "without_mana_cost": False, "allow_land": True,
            "allow_spell": False, "duration": "while_exiled"}
