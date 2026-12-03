"""Closed public controller counter quantities for a sealed targeted attack result."""

from collections.abc import Mapping
from dataclasses import dataclass

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..attack_transition_model import AttackTransitionEvent
from ..counter_state import player_counter_snapshot
from ..earthbend_model import EARTHBEND_CAPABILITY, EARTHBEND_OPERATION
from ..replacement.immutable import FrozenMap, thaw_value
from .effect_shape_walkers import contains_aftermath_kind

CONTROLLER_PUBLIC_COUNTER_COUNT_KIND = "controller_public_counter_count"
CONTROLLER_PUBLIC_COUNTER_COUNT_CAPABILITY = "quantity_expression.controller_public_counter_count"
PUBLIC_PLAYER_COUNTERS = frozenset({"energy", "experience", "poison", "rad"})
_REQUIREMENTS = (
    CONTROLLER_PUBLIC_COUNTER_COUNT_CAPABILITY, EARTHBEND_CAPABILITY,
    "target.revalidate_resolution", "trigger.effect.fixed_event",
    "trigger.event.normalized_public_action", "trigger.placement.apnap",
)


@dataclass(frozen=True, slots=True)
class ControllerPublicCounterCount:
    """A resolution-time named count, read for the validated trigger controller."""

    counter: str
    coefficient: int = 1
    schema_version: int = 1

    def __post_init__(self):
        if type(self.counter) is not str or self.counter not in PUBLIC_PLAYER_COUNTERS:
            raise ValueError("The controller amount requires a supported public player counter kind")
        if type(self.coefficient) is not int or self.coefficient not in (1, 2):
            raise ValueError("The controller counter amount coefficient must be one or two")
        if type(self.schema_version) is not int or self.schema_version != 1:
            raise ValueError("Unsupported controller public counter amount version")

    def to_dict(self):
        return {"kind": CONTROLLER_PUBLIC_COUNTER_COUNT_KIND, "schema_version": self.schema_version,
                "counter": self.counter, "coefficient": self.coefficient}

    @classmethod
    def from_dict(cls, value):
        if (not isinstance(value, Mapping) or set(value) != {"kind", "schema_version", "counter", "coefficient"}
                or value["kind"] != CONTROLLER_PUBLIC_COUNTER_COUNT_KIND):
            raise ValueError("Malformed controller public counter amount")
        return cls(counter=value["counter"], coefficient=value["coefficient"], schema_version=value["schema_version"])


def uses_controller_public_counter_count(value):
    return isinstance(value, Mapping) and value.get("kind") == CONTROLLER_PUBLIC_COUNTER_COUNT_KIND


def controller_public_counter_count_attack_condition():
    return {"field": "controller", "op": "eq", "value": "$source.controller"}


def controller_public_counter_count_program_dependencies(program):
    payload = (program.effects, program.handlers, program.target_schema, program.event_condition, program.cost_schema)
    if (CONTROLLER_PUBLIC_COUNTER_COUNT_CAPABILITY not in program.capability_dependencies
            and not contains_aftermath_kind(payload, CONTROLLER_PUBLIC_COUNTER_COUNT_KIND)):
        return ()
    from ..compiler.earthbend_templates import earthbend_target_schema

    if ((program.event, program.active_zone) != ("creature.attacks", "battlefield")
            or FrozenMap(program.event_condition or {}) != FrozenMap(controller_public_counter_count_attack_condition())
            or not {"one_or_more_event_batch", CURRENT_ABILITY_FRAGMENT_COVERAGE} <= set(program.coverage)
            or "intervening_condition" in program.coverage or program.trigger_limit is not None
            or program.handlers or program.cost_schema is not None or len(program.effects) != 1
            or not isinstance(program.target_schema, Mapping) or type(program.target_schema.get("count")) is not int
            or thaw_value(program.target_schema) != earthbend_target_schema()):
        raise ValueError("The public controller counter amount requires its closed targeted attack carrier")
    effect, = program.effects
    if (set(effect) != {"op", "target", "amount"} or effect["op"] != EARTHBEND_OPERATION
            or effect["target"] != "$target.0"):
        raise ValueError("The public controller counter amount requires one ordinary Earthbend instruction")
    ControllerPublicCounterCount.from_dict(effect["amount"])
    return _REQUIREMENTS


def bind_controller_public_counter_count(host, item, effect):
    program = host.semantics.get(item.semantic_key) if item.semantic_key else None
    context = item.context
    if (program is None or not host.semantic_program_is_current_trusted(program)
            or item.kind != "triggered_ability" or context.get("event") != "creature.attacks"
            or context.get("currently_resolving") is not True or context.get("targets_revalidated") is not True
            or len(item.targets) != 1 or not isinstance(item.targets[0], str)):
        raise ValueError("The controller counter amount lost its original resolving targeted trigger")
    required = controller_public_counter_count_program_dependencies(program)
    if not required or not set(required) <= set(program.capability_dependencies) or effect != program.effects[0]:
        raise ValueError("The controller counter amount differs from its registered attack result")
    transition = AttackTransitionEvent.from_dict(context.get("attack_transition"))
    controller = item.controller
    if (transition.transition_id != context.get("event_id") or transition.active_player != controller
            or context.get("controller") != controller or transition.turn_sequence != host.state.turn_sequence
            or controller not in host.active_seats or type(context.get("attacker_count")) is not int
            or context["attacker_count"] != len(transition.assignments)):
        raise ValueError("The controller counter amount requires its sealed declaration and current actor")
    declared = {assignment.attacker_object_id for assignment in transition.assignments}
    if not any(participant.object_id in declared and participant.reference == context.get("card")
               for participant in transition.participants):
        raise ValueError("The controller counter amount lost its original attack occurrence")
    spec = ControllerPublicCounterCount.from_dict(effect["amount"])
    amount = player_counter_snapshot(host.state.players[controller]).get(spec.counter, 0)
    return {**effect, "target": item.targets[0], "amount": amount * spec.coefficient}
