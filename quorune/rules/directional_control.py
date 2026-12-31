from __future__ import annotations
from .rdup_5_common import is_closed_native_program

"""One untargeted directional control batch over the live seated players."""

from ..continuous_effect_model import ContinuousEffectDuration
from ..object_predicate import ObjectQuerySpec
from ..replacement.immutable import FrozenMap
from .effect_shape_walkers import contains_nested_key, nested_effect_operations


CAPABILITY = "continuous.control.directional_nonland_rotation"
MECHANIC = "directional-nonland-control"
TEMPLATE = "directional-nonland-control-v1"
FIELD = "directional_control_version"
DIRECTIONS = ("left", "right")
REQUIREMENTS = (CAPABILITY, "continuous.control.fixed_resolution")


DONATION_CAPABILITY = "trigger.attack_three_flyers.directional_nonland_control_rotation"
DONATION_MECHANIC = "directional-nonland-donations"
DONATION_OPERATION = "choose_directional_donations"
DONATION_FIELD = "directional_donation_version"


def flying_declaration_condition():
    from ..attack_batch_model import ATTACK_BATCH_CONDITION, QualifiedAttackBatchSpec

    query = ObjectQuerySpec(zones=("battlefield",), types_all=("creature",), keywords_all=("flying",))
    batch = QualifiedAttackBatchSpec(query, minimum=3)
    return {"all": [
        {"field": "controller", "op": "eq", "value": "$source.controller"},
        {"field": ATTACK_BATCH_CONDITION, "op": "gte", "value": 3, "attack_batch": batch.to_dict()},
    ]}


def donation_choice(controller="$controller"):
    return {"op": DONATION_OPERATION, DONATION_FIELD: 1, "player": controller, "direction": "right"}


def donation_node_capabilities(*, effects, target_schema, mechanic_ids):
    from ..attack_batch_model import QUALIFIED_ATTACK_BATCH_CAPABILITY

    if (DONATION_MECHANIC not in mechanic_ids or target_schema is not None or len(effects) != 1
            or type(effects[0].get(DONATION_FIELD)) is not int
            or FrozenMap(effects[0]) != FrozenMap(donation_choice())):
        return ()
    return DONATION_CAPABILITY, QUALIFIED_ATTACK_BATCH_CAPABILITY, "continuous.control.fixed_resolution"


def donation_runtime_dependencies(program):
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
    from ..attack_batch_model import attack_batch_conditions

    required = donation_node_capabilities(
        effects=program.effects, target_schema=program.target_schema, mechanic_ids=program.coverage,
    )
    if (not required or program.event != "creature.attacks" or program.active_zone != "battlefield"
            or program.cost_schema is not None or program.handlers or program.trigger_limit is not None
            or not {"one_or_more_event_batch", CURRENT_ABILITY_FRAGMENT_COVERAGE} <= set(program.coverage)
            or not attack_batch_conditions(program.event_condition)
            or FrozenMap(program.event_condition) != FrozenMap(flying_declaration_condition())):
        raise ValueError("Directional donations require the original qualified flying declaration")
    return required


def directional_control_result(direction):
    return {"op": "gain_control_set", FIELD: 1, "direction": direction}


def directional_control_choice():
    return {
        "op": "choose_option", "player": "$controller", "prompt": "Choose left or right.",
        "options": [{"id": direction, "label": direction.title()} for direction in DIRECTIONS],
        "then_by_choice": {direction: [directional_control_result(direction)] for direction in DIRECTIONS},
    }


def validate_directional_control_result(effect):
    direction = effect.get("direction")
    if (type(effect.get(FIELD)) is not int or type(direction) is not str or direction not in DIRECTIONS
            or FrozenMap(effect) != FrozenMap(directional_control_result(direction))):
        raise ValueError("Directional control requires one chosen direction")
    return direction


def directional_control_node_capabilities(*, effects, target_schema, mechanic_ids):
    if (MECHANIC not in mechanic_ids or target_schema is not None or len(effects) != 1
            or FrozenMap(effects[0]) != FrozenMap(directional_control_choice())):
        return ()
    for branch in effects[0]["then_by_choice"].values():
        validate_directional_control_result(branch[0])
    return REQUIREMENTS


def directional_control_runtime_dependencies(program):
    if (DONATION_MECHANIC in getattr(program, "coverage", ())
            or DONATION_CAPABILITY in getattr(program, "capability_dependencies", ())
            or contains_nested_key(program.effects, DONATION_FIELD)
            or DONATION_OPERATION in nested_effect_operations(program.effects)):
        return donation_runtime_dependencies(program)
    if (MECHANIC not in getattr(program, "coverage", ()) and CAPABILITY not in getattr(program, "capability_dependencies", ())
            and not contains_nested_key(program.effects, FIELD)):
        return ()
    from ..compiler.activated_costs import activated_ability_cost
    from ..semantic_runtime.activated_abilities import ActivatedAbilityCatalogHandler

    required = directional_control_node_capabilities(
        effects=program.effects, target_schema=program.target_schema, mechanic_ids=program.coverage,
    )
    if (not required or program.event != "activate" or program.active_zone != "battlefield"
            or program.event_condition is not None or program.trigger_limit is not None
            or program.cost_schema is None or len(program.handlers) != 1):
        raise ValueError("Directional control requires its complete printed loyalty activation")
    ability = ActivatedAbilityCatalogHandler().validate(program.handlers[0])
    if (ability.builtin_semantic_key != program.key or ability.loyalty_delta != -6
            or ability.mana_ability or ability.target_schema is not None
            or FrozenMap(activated_ability_cost(ability)) != FrozenMap(program.cost_schema)):
        raise ValueError("Directional control lost its original six-loyalty price")
    return required


def is_closed_directional_control_program(program):
    return is_closed_native_program(directional_control_runtime_dependencies, program)


def execute_directional_control(host, intent):
    from ..continuous_effect_state import matching_battlefield_objects
    from ..control_effects import ControlEffectError, gain_control_of_assignments

    item = next((item for item in host.state.stack if item.ref == intent.source.stack_ref), None)
    program = host.semantics.get(item.semantic_key) if item is not None else None
    if intent.donations is not None:
        return _execute_donations(host, item, program, intent)
    if (item is None or item.kind != "activated_ability" or item.controller != intent.actor
            or item.context.get("currently_resolving") is not True
            or item.source_object_id != intent.source.object_id
            or item.context.get("source_logical_object_id") != intent.source.logical_object_id
            or program is None or not host.semantic_program_is_current_trusted(program)
            or not is_closed_directional_control_program(program)):
        raise ControlEffectError("Directional control requires the original resolving activation and source")
    seats = tuple(host.active_seats)
    if len(seats) < 2:
        return ()
    offset = 1 if intent.direction == "left" else -1
    receiving_from = {seat: seats[(index + offset) % len(seats)] for index, seat in enumerate(seats)}
    cards = matching_battlefield_objects(host, ObjectQuerySpec(zones=("battlefield",), excluded_types=("land",)))
    groups = {seat: [] for seat in seats}
    for card in cards:
        if (card.controller in groups
                and (card.object_id, card.logical_object_id) != (intent.source.object_id, intent.source.logical_object_id)):
            groups[card.controller].append(card.ref)
    assignments = tuple((ref, recipient) for recipient in host.apnap_order()
                        for ref in groups[receiving_from[recipient]])
    return gain_control_of_assignments(
        host, actor=intent.actor, assignments=assignments, duration=ContinuousEffectDuration.ZONE_OBJECT,
        source=intent.source, reason=intent.reason,
    )


def _physical_ring(state):
    """Use the setup order, never the schedule or the APNAP traversal."""
    from ..team import TeamLedger

    spec = state.config.multiplayer
    pairs = TeamLedger.read(state).pairs
    if spec is not None:
        ring = spec.seats
    elif pairs:
        ring = tuple(member for pair in pairs for member in pair)
    else:
        # Legacy Commander games register players in the initial seating order.
        ring = tuple(state.players)
    if len(ring) != len(state.players) or set(ring) != set(state.players):
        raise ValueError("Incomplete physical seating for directional control")
    return tuple(seat for seat in ring if state.players[seat].in_game)


def _execute_donations(host, item, program, intent):
    from types import SimpleNamespace
    from ..continuous_effect_state import matching_battlefield_objects
    from ..control_effects import ControlEffectError, gain_control_of_assignments
    from .attack_batches import qualified_attack_incarnations

    if (item is None or item.kind not in {"triggered_ability", "triggered_ability_copy"}
            or item.controller != intent.actor or item.context.get("currently_resolving") is not True
            or item.source_object_id != intent.source.object_id
            or item.context.get("source_logical_object_id") != intent.source.logical_object_id
            or item.context.get("event") != "creature.attacks" or item.targets
            or program is None or not host.semantic_program_is_current_trusted(program)
            or not is_closed_native_program(donation_runtime_dependencies, program)):
        raise ControlEffectError("Directional donations require the resolving declaration trigger")

    # A copy may have a different chooser. Qualify only the original declaration
    # facts; never count the current combatants or reread the source's abilities.
    attacker = item.context.get("controller")
    condition = flying_declaration_condition()["all"][1]
    if (attacker not in host.seats or len(qualified_attack_incarnations(
            SimpleNamespace(controller=attacker), condition, item.context)) < condition["value"]):
        raise ControlEffectError("Directional control lost its qualifying declaration")

    seats = _physical_ring(host.state)
    candidates = matching_battlefield_objects(
        host, ObjectQuerySpec(zones=("battlefield",), excluded_types=("land",)),
    )
    legal = {(card.controller, card.ref, card.logical_object_id) for card in candidates if card.controller in seats}
    chosen = {row.donor: row.reference for row in intent.donations}
    if (len(seats) < 2 or set(chosen) != {row[0] for row in legal}
            or any((row.donor, row.reference, row.logical_object_id) not in legal for row in intent.donations)):
        raise ControlEffectError("Directional control requires one current nonland from every eligible donor")
    # Empty seats still occupy their position. Iterate recipients in APNAP order
    # only after fixing the right-hand neighbour on the physical ring.
    right = {recipient: seats[index - 1] for index, recipient in enumerate(seats)}
    assignments = tuple((chosen[right[seat]], seat) for seat in host.apnap_order() if right[seat] in chosen)
    return gain_control_of_assignments(
        host, actor=intent.actor, assignments=assignments, duration=ContinuousEffectDuration.ZONE_OBJECT,
        source=intent.source, reason=intent.reason,
    )
