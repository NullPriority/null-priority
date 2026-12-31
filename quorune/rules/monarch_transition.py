"""A committed change of monarch can trigger a controller-owned player choice."""

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..errors import GameRuleError
from ..replacement.immutable import FrozenMap


MONARCH_BECAME_EVENT = "monarch.became"
MONARCH_BECAME_CAPABILITY = "trigger.event.normalized_monarch_change"
MONARCH_BECAME_TEMPLATE = "controller-became-monarch-player-sacrifice-v1"
MONARCH_BECAME_VARIANT = "controller_became_monarch"
MONARCH_CONTROLLER_CONDITION = FrozenMap({"field": "player", "op": "eq", "value": "$source.controller"})


def retain_monarch_exile(host, actor, objects):
    from ..linked_exile_return_model import ExiledObjectIdentity

    if not objects:
        return
    if len(objects) != 1 or actor not in host.active_seats:
        raise GameRuleError("Monarch exile requires one creature and a resolving controller")
    identity = ExiledObjectIdentity.from_dict(objects[0])
    if identity.matches_exiled_card(host.state.cards.get(identity.object_id)):
        host.state.monarch_exiles.append({"actor": actor, "identity": identity.to_dict()})


def _release_monarch_exiles(host, player):
    from ..linked_exile_return import ZoneTransitionOwner, _eligible_exiled

    pending = host.state.monarch_exiles
    if any(set(row) != {"actor", "identity"} or row["actor"] not in host.state.players for row in pending):
        raise GameRuleError("Invalid monarch exile binding")
    due = [row for row in pending if row["actor"] != player]
    due = [row for row in due if _eligible_exiled(host, [row["identity"]])]
    cards = _eligible_exiled(host, [row["identity"] for row in due])
    pending[:] = [row for row in pending if row["actor"] == player]
    if cards:
        actors = {row["identity"]["object_id"]: row["actor"] for row in due}
        ZoneTransitionOwner(host).move_cards_simultaneously(
            tuple((card.object_id, "battlefield") for card in cards),
            reason="An opponent became the monarch",
            destination_controllers={card.object_id: card.owner for card in cards},
            putting_players={card.object_id: actors[card.object_id] for card in cards},
        )



def dispatch_committed_monarch_transition(host, player, previous):
    listening = host.semantics.programs_for_event(MONARCH_BECAME_EVENT)
    if not listening and not host.state.monarch_exiles:
        return
    if player == previous or host.state.monarch != player or player not in host.active_seats:
        raise GameRuleError("A monarch transition requires its newly committed active player")
    if previous is not None and previous not in host.state.players:
        raise GameRuleError("A monarch transition has an unknown previous player")
    if listening:
        host._dispatch_semantic_event(MONARCH_BECAME_EVENT, {"player": player, "previous": previous})
    if host.state.monarch_exiles:
        _release_monarch_exiles(host, player)


def monarch_became_runtime_dependencies(program):
    if program.event != MONARCH_BECAME_EVENT and MONARCH_BECAME_CAPABILITY not in program.capability_dependencies:
        return ()
    from ..compiler.affected_player_sacrifice_templates import (
        FIXED_AFFECTED_PLAYER_SACRIFICE_CAPABILITY, fixed_affected_player_sacrifice_effect_template,
    )

    template = fixed_affected_player_sacrifice_effect_template("Target player sacrifices a creature of their choice.")
    if ((program.event, program.active_zone) != (MONARCH_BECAME_EVENT, "battlefield")
            or not program.ability_id.startswith("trigger:") or program.cost_schema is not None
            or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage or program.handlers or FrozenMap(program.event_condition or {}) != MONARCH_CONTROLLER_CONDITION
            or program.target_schema is None or FrozenMap(program.target_schema) != FrozenMap(template.target_schema)
            or type(program.target_schema["count"]) is not int
            or len(program.effects) != 1 or FrozenMap(program.effects[0]) != FrozenMap(template.effects[0])
            or type(program.effects[0]["count"]) is not int):
        raise ValueError("A monarch-triggered sacrifice requires the committed controller and one ordinary player target")
    return (MONARCH_BECAME_CAPABILITY, FIXED_AFFECTED_PLAYER_SACRIFICE_CAPABILITY,
            "trigger.placement.apnap", "target.revalidate_resolution", "zone.change.destination_replacement")

FIGHT_MONARCH_TEMPLATE = "prepared-fight-target-death-monarch-v1"
DEATH_MONARCH_FIELD = "opposing_creature_death_monarch"
DEATH_MONARCH_EVENT = "creature.dies.watched-monarch.v1"


def watch_opposing_creature(controller="$controller"):
    return {"op": "delayed_trigger", "controller": controller, DEATH_MONARCH_FIELD: 1}


def fight_monarch_dependencies(effects, schema):
    from ..creature_power_damage_model import CREATURE_POWER_DAMAGE_MECHANIC
    from ..replacement.immutable import thaw_value
    from ..targets import OPPOSING_CONTROLLER_RELATION
    from .creature_power_damage_capability_shapes import fixed_creature_power_damage_node_capabilities

    if (len(effects) != 3 or schema is None or type(effects[-1].get(DEATH_MONARCH_FIELD)) is not int
            or FrozenMap(effects[-1]) != FrozenMap(watch_opposing_creature())
            or effects[0].get("op") != "place_counters" or effects[0].get("amount") != 1
            or effects[1].get("kind") != "fight" or schema.get("globally_distinct") is not True):
        return ()
    from collections.abc import Mapping

    groups = schema.get("groups", ())
    if not isinstance(groups, (list, tuple)) or len(groups) != 2 or any(
        not isinstance(group, Mapping) or type(group.get("count")) is not int or FrozenMap(group) != FrozenMap({
            "id": role, "zones": ["battlefield"], "categories": ["permanent"],
            "controller_relation": relation, "types_any": ["creature"], "count": 1,
        }) for group, (role, relation) in zip(groups, (("fighter", "you"), ("opponent", OPPOSING_CONTROLLER_RELATION)))
    ):
        return ()
    required = fixed_creature_power_damage_node_capabilities(
        effects=effects[:2], target_schema=thaw_value(schema),
        mechanic_ids=(CREATURE_POWER_DAMAGE_MECHANIC, "fight", "cr-115-targets", "cr-120-damage", "cr-122-counters"),
    )
    if not required:
        return ()
    return (*required, "trigger.delayed.fixed_object_action", "trigger.event.normalized_zone_change",
            "trigger.placement.apnap", "trigger.condition.fixed_public_state", "state_query.commander.designation",
            "variant.monarch.designate")


def fight_monarch_program_dependencies(program):
    from .effect_shape_walkers import contains_nested_key
    from .spell_closure_common import is_unconditional_direct_spell_program

    if ((getattr(program, "provenance", None) or {}).get("template_id") != FIGHT_MONARCH_TEMPLATE
            and not contains_nested_key(program.effects, DEATH_MONARCH_FIELD)):
        return ()
    required = fight_monarch_dependencies(program.effects, program.target_schema)
    if not required or not is_unconditional_direct_spell_program(program) or program.trigger_limit is not None:
        raise ValueError("The death watch requires the ordered counter and fight with both original target roles")
    return required


def schedule_death_monarch(host, effect, *, actor):
    from ..continuous_effect_model import ContinuousObjectIdentity
    from ..trigger_processing import DelayedTriggerOrigin, schedule_delayed_trigger

    item, origin = DelayedTriggerOrigin.resolve_parent(host, effect, require_runtime=True)
    program = host.semantics.get(item.semantic_key) if item and item.semantic_key else None
    if (origin is None or origin.kind != "spell" or origin.controller != actor or program is None
            or not host.semantic_program_is_current_trusted(program)
            or item.context.get("targets_revalidated") is not True
            or type(effect.get(DEATH_MONARCH_FIELD)) is not int
            or FrozenMap({k: v for k, v in effect.items() if k not in {"_runtime_source", "reason"}})
            != FrozenMap(watch_opposing_creature(actor))):
        raise GameRuleError("A death watch requires its original resolving spell")
    required = fight_monarch_program_dependencies(program)
    if not required or not set(required).issubset(program.capability_dependencies):
        raise GameRuleError("Undeclared death watch")
    # The second legal target remains watched even if the first could not fight.
    target = host._semantic_value("$target.1", item)
    if target is None:
        return None
    snapshot = item.context.get("target_snapshots", {}).get(target)
    if not snapshot or not host._target_identity_matches_snapshot(target, snapshot):
        raise GameRuleError("The watched creature lost its revalidated target identity")
    card = host.state.cards.get(snapshot.get("object_id"))
    if card is None or card.zone != "battlefield":
        return None
    identity = ContinuousObjectIdentity(card.object_id, card.logical_object_id)
    return schedule_delayed_trigger(
        host, origin=origin, event_kind=DEATH_MONARCH_EVENT, label="Become the monarch if you control your commander",
        condition={DEATH_MONARCH_FIELD: identity.to_dict()}, stack_template={},
        referred_object_ids=(card.object_id,), once=True, expires_turn_sequence=host.state.turn_sequence,
    ).ref


def _controls_own_commander(state, player):
    from ..commander import current_commander_objects

    return any(current_commander_objects(state, player, controller=player))


def _monarch_reward():
    return [{"op": "become_monarch", "player": "$controller"}]


def collect_death_monarch(host, occurrence, pending):
    """Use the old object for dies and the resulting battlefield for the intervening condition."""
    if (occurrence.origin, occurrence.destination) != ("battlefield", "graveyard"):
        return
    from ..continuous_effect_model import ContinuousObjectIdentity
    from ..trigger_processing import TriggerProcessingOwner
    from ..zone_trigger_events import sealed_public_characteristic_facts

    identity = ContinuousObjectIdentity(occurrence.object_id, occurrence.previous_logical_object_id)
    condition = {DEATH_MONARCH_FIELD: identity.to_dict()}
    owner = TriggerProcessingOwner(host)
    for trigger in owner.matching_delayed_triggers(DEATH_MONARCH_EVENT, condition):
        if (trigger.condition != condition or trigger.once is not True or trigger.stack_template
                or trigger.expires_turn_sequence != trigger.created_turn_sequence
                or trigger.referred_object_ids != [identity.object_id]
                or not trigger.source_object_id or not trigger.source_logical_object_id):
            raise GameRuleError("Watched death lost its original same-turn binding")
        if (trigger.controller in host.active_seats
                and "creature" in sealed_public_characteristic_facts(occurrence.previous_characteristics)["types"]
                and _controls_own_commander(host.state, trigger.controller)):
            item = owner.materialize_delayed_trigger(trigger)
            item.context["dynamic_effects"] = _monarch_reward()
            pending.append(item)


def death_monarch_condition(state, item):
    from ..trigger_processing import validate_delayed_receipt

    if (not item.context.get("delayed_trigger_ref") or item.context.get("dynamic_effects") != _monarch_reward()
            or item.context.get("event") != DEATH_MONARCH_EVENT):
        raise GameRuleError("A monarch death reward requires its committed occurrence")
    validate_delayed_receipt(state, item)
    return _controls_own_commander(state, item.controller)
