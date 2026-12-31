"""Capture one granted attack's count for the draw and the subsequent hand choice."""

from collections.abc import Mapping

from ..attack_transition_model import AttackTransitionEvent
from ..attachments import attached_object_identity
from ..continuous_effect_model import ContinuousObjectIdentity
from ..private_hand_entry_model import (
    PRIVATE_HAND_COLLECTION_MECHANICS, PRIVATE_HAND_COLLECTION_OPERATION,
    PrivateHandCollectionSpec, private_hand_collection_query,
)
from ..replacement.immutable import FrozenMap
from .private_hand_entry_shapes import private_hand_collection_node_capabilities


CAPABILITY = "equipment.grant.attack_draw_and_lands_by_communicators"
TEMPLATE = "granted-attack-draw-and-tapped-lands-per-communicator-host-v1"
FIELD = "other_communicator_hosts"
_CAPTURE = "resolved_communicator_hosts"
MECHANICS = ("cr-121-drawing-a-card", *PRIVATE_HAND_COLLECTION_MECHANICS)
_CONDITION = {"field": "card", "op": "eq", "value": "$source.ref"}


def attack_effects():
    lands = PrivateHandCollectionSpec(private_hand_collection_query("land"), tapped=True)
    return (
        {"op": "draw", "player": "$controller", "count": 1, "private": True, FIELD: "capture"},
        {"op": PRIVATE_HAND_COLLECTION_OPERATION, "player": "$controller",
         "selection": lands.to_dict(), FIELD: "maximum"},
    )


def attack_dependencies():
    selection = {key: value for key, value in attack_effects()[1].items() if key != FIELD}
    hand = private_hand_collection_node_capabilities(
        effects=(selection,), target_schema=None, mechanic_ids=MECHANICS,
    )
    if not hand:
        raise ValueError("The attack requires the complete private tapped-land collection")
    return (CAPABILITY, "continuous.attached.fixed_characteristics", "trigger.placement.apnap",
            "zone.draw.library_to_hand", "zone.entry.tapped_state", *hand)


def _attack_child(program):
    if (program.provenance.get("granted_only") is not True
            or program.provenance.get("template_id") != TEMPLATE
            or program.event != "creature.attacks" or program.active_zone != "battlefield"
            or program.event_condition != _CONDITION or program.trigger_limit is not None
            or program.target_schema is not None or program.cost_schema is not None or program.handlers
            or len(program.effects) != 2 or type(program.effects[0].get("count")) is not int
            or program.effects[0].get("private") is not True
            or any(FrozenMap(actual) != FrozenMap(required)
                   for actual, required in zip(program.effects, attack_effects()))):
        raise ValueError("A granted self-attack must draw then offer the same number of tapped lands")
    selection = program.effects[1]["selection"]
    if type(selection["schema_version"]) is not int or selection["tapped"] is not True:
        raise ValueError("The attack requires its typed tapped-land selection")


def _granted_key(program):
    from ..ability_fragments import GrantedTriggeredAbilitySpec, ability_fragment_from_dict
    from ..semantic_runtime.attached_continuous import AttachedFixedCharacteristicsHandler

    if (program.event != "characteristics.evaluate" or program.active_zone != "battlefield"
            or program.effects or program.target_schema is not None or program.cost_schema is not None
            or program.event_condition is not None or program.trigger_limit is not None
            or len(program.handlers) != 1 or program.provenance.get("granted_only")):
        raise ValueError("The attack grant must be an unconditional attached modifier")
    handler = AttachedFixedCharacteristicsHandler()
    node = handler.validate(program.handlers[0])
    if node.subject_types_all != ("creature",) or len(node.add_ability_fragments) != 1:
        raise ValueError("The attached creature must receive one attack trigger")
    grant = ability_fragment_from_dict(node.add_ability_fragments[0])
    if (not isinstance(grant, GrantedTriggeredAbilitySpec) or grant.event != "creature.attacks"
            or grant.schema_version != 1 or grant.semantic_key != f"{program.oracle_id}:{grant.ability_id}"):
        raise ValueError("The equipped creature requires its own granted attack program")
    return grant.semantic_key


def program_dependencies(program):
    if (CAPABILITY not in program.capability_dependencies
            and program.provenance.get("template_id") != TEMPLATE
            and not any(FIELD in effect for effect in program.effects)):
        return ()
    if program.event == "characteristics.evaluate":
        _granted_key(program)
    else:
        _attack_child(program)
    return attack_dependencies()


def pair_blockers(abilities):
    providers = set()
    children = set()
    for program in abilities:
        if CAPABILITY not in program.capability_dependencies:
            continue
        try:
            if program.event == "characteristics.evaluate":
                providers.add(_granted_key(program))
            else:
                _attack_child(program)
                children.add(program.key)
        except (TypeError, ValueError, KeyError):
            return {"invalid_communicator_attack_grant"}
    return {"incomplete_communicator_attack_grant"} if providers != children else set()


def _attack_identity(item):
    transition = AttackTransitionEvent.from_dict(item.context.get("attack_transition"))
    source = next((member for member in transition.participants
                   if member.object_id == item.source_object_id), None)
    if (source is None or source.reference != item.context.get("card")
            or transition.transition_id != item.context.get("event_id")
            or not any(row.attacker_object_id == source.object_id for row in transition.assignments)):
        raise ValueError("The attack lost its original declared attacker")
    return ContinuousObjectIdentity(source.object_id, source.logical_object_id)


def _count_other_hosts(host, controller, attacker):
    cards = host.state.cards
    count = 0
    for creature in cards.values():
        if (creature.zone != "battlefield" or creature.phased_out or creature.controller != controller
                or not creature.attachments):
            continue
        identity = ContinuousObjectIdentity(creature.object_id, creature.logical_object_id)
        if identity == attacker or "creature" not in host._effective_type_parts(creature)[0]:
            continue
        if any((attachment := cards.get(key)) is not None
               and attached_object_identity(cards, attachment) == identity
               and "communicator" in host._effective_type_parts(attachment)[1]
               for key in creature.attachments):
            count += 1
    return count


def validate_attack_selection(item, actor, selection):
    """Recheck the sealed amount, never the live battlefield, on each choice and resume."""
    spec = PrivateHandCollectionSpec.from_dict(selection)
    if item is None or item.controller != actor or spec.resolving_attack != (actor, item.ref, item.semantic_key):
        raise ValueError("The hand choice belongs to a different attack")
    captured = item.context.get(_CAPTURE)
    if (not isinstance(captured, Mapping) or type(captured.get("count")) is not int
            or captured["count"] != spec.maximum or captured.get("stack") != item.stack_id):
        raise ValueError("The hand choice lost its original draw count")
    return spec


def bind_attack_instruction(host, item, effect, *, instruction_pointer):
    program = host.semantics.get(item.semantic_key) if item.semantic_key else None
    if (program is None or not host.semantic_program_is_current_trusted(program)
            or CAPABILITY not in program.capability_dependencies
            or item.kind != "triggered_ability" or item.context.get("event") != "creature.attacks"
            or item.context.get("currently_resolving") is not True or item.targets
            or instruction_pointer not in (0, 1)):
        raise ValueError("The count requires a resolving granted attack")
    _attack_child(program)
    if FrozenMap(effect) != FrozenMap(program.effects[instruction_pointer]):
        raise ValueError("The attack instructions changed order")
    attacker = _attack_identity(item)
    frame = (item.controller, item.ref, program.key)
    origin = {"stack": item.stack_id, "controller": item.controller, "program": program.key,
              "attacker": attacker.to_dict(), "event": item.context["event_id"]}
    if instruction_pointer == 0:
        if _CAPTURE in item.context:
            raise ValueError("The attack already captured its draw count")
        count = _count_other_hosts(host, item.controller, attacker)
        item.context[_CAPTURE] = {**origin, "count": count}
        return {"op": "draw", "player": item.controller, "count": count, "private": True} if count else None

    captured = item.context.get(_CAPTURE)
    count = captured.get("count") if isinstance(captured, Mapping) else None
    if type(count) is not int or count < 0 or captured != {**origin, "count": count}:
        raise ValueError("The land choice lost the count from this attack")
    if not count:
        return None
    selection = PrivateHandCollectionSpec(
        private_hand_collection_query("land"), maximum=count, tapped=True, resolving_attack=frame,
    )
    return {"op": PRIVATE_HAND_COLLECTION_OPERATION, "player": item.controller,
            "selection": selection.to_dict()}
