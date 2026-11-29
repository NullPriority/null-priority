"""Place the land-return trigger from a committed controller Mill."""

from collections.abc import Mapping
from dataclasses import dataclass

from ..errors import GameRuleError
from .committed_quantity_followups import CommittedQuantityFollowup
from ..reflexive_trigger_model import (
    BOUND_REFLEXIVE_PROGRAM_VERSION, MILL_LAND_REFLEXIVE_KIND, REFLEXIVE_PAYMENT_CAPABILITY,
    REFLEXIVE_PAYMENT_MECHANIC, ReflexiveTriggerProgram,
)
from ..replacement.immutable import thaw_value
from .reflexive_payment_shapes import reflexive_program_capabilities


MILL_LAND_REFLEXIVE_CAPABILITY = "trigger.reflexive.mill_then_land_return"
MILL_LAND_REFLEXIVE_TEMPLATE = "self-entry-mill-then-reflexive-land-return-v1"


def land_return_child() -> ReflexiveTriggerProgram:
    return ReflexiveTriggerProgram(
        ({"op": "reanimate", "card": "$target.0", "controller": "$controller", "tapped": True},),
        {"zones": ["graveyard"], "categories": ["card"], "owner_relation": "you",
         "types_any": ["land"], "count": 1},
        ("fixed-target-reanimation", "cr-115-targets"),
        schema_version=BOUND_REFLEXIVE_PROGRAM_VERSION,
    )


def mill_land_reflexive_effect(count: int) -> dict:
    return {"op": "mill", "player": "$controller", "count": count, "followup": {
        "kind": MILL_LAND_REFLEXIVE_KIND, "schema_version": 1,
        "reflexive_program": land_return_child().to_dict(),
    }}


def uses_mill_land_reflexive(effect) -> bool:
    followed = effect.get("followup")
    return (effect.get("op") == "mill" and isinstance(followed, Mapping)
            and followed.get("kind") == MILL_LAND_REFLEXIVE_KIND)


def validate_mill_land_reflexive(effect):
    count = effect.get("count")
    if (type(count) is not int or not 1 <= count <= 20
            or type(effect.get("followup", {}).get("schema_version")) is not int
            or thaw_value(effect) != mill_land_reflexive_effect(count)):
        raise ValueError("The entry Mill requires its exact reflexive land return")
    return count


def mill_land_reflexive_node_capabilities(*, effects, target_schema, mechanic_ids):
    if target_schema is not None or len(effects) != 1 or REFLEXIVE_PAYMENT_MECHANIC not in mechanic_ids:
        return ()
    try:
        validate_mill_land_reflexive(effects[0])
    except (AttributeError, TypeError, ValueError):
        return ()
    from .mill_capability_shapes import MILL_CAPABILITY_ID

    child = reflexive_program_capabilities(land_return_child())
    return (MILL_LAND_REFLEXIVE_CAPABILITY, MILL_CAPABILITY_ID, REFLEXIVE_PAYMENT_CAPABILITY,
            "trigger.placement.apnap", *child) if child else ()


def mill_land_reflexive_program_dependencies(program):
    if not any(uses_mill_land_reflexive(effect) for effect in program.effects):
        return ()
    required = mill_land_reflexive_node_capabilities(
        effects=program.effects, target_schema=program.target_schema, mechanic_ids=program.coverage,
    )
    if (not required or (program.event, program.active_zone) != ("permanent.enter.self", "battlefield")
            or program.handlers or program.cost_schema is not None or program.trigger_limit is not None):
        raise ValueError("Reflexive land return requires an original untargeted entry trigger")
    return required


@dataclass(frozen=True, slots=True)
class MillLandReturnReflexive:
    stack_ref: str
    count: int

    def __post_init__(self):
        if type(self.stack_ref) is not str or not self.stack_ref or type(self.count) is not int:
            raise ValueError("Reflexive land return requires the original Mill frame and count")

    def from_committed_result(self, host, result):
        from ..milling import MillResult
        from .reflexive_triggers import enqueue_resolving_reflexive

        parent = next((item for item in host.state.stack if item.ref == self.stack_ref), None)
        if (not isinstance(result, MillResult) or result.requested_count != self.count or parent is None
                or parent.controller != result.player or parent.kind != "triggered_ability"
                or parent.context.get("currently_resolving") is not True):
            raise GameRuleError("Reflexive land return lost its original committed Mill")
        program = host.semantics.get(parent.semantic_key)
        required = mill_land_reflexive_program_dependencies(program) if program is not None else ()
        if (not required or not set(required) <= set(program.capability_dependencies)
                or not host.semantic_program_is_current_trusted(program)
                or validate_mill_land_reflexive(program.effects[0]) != self.count):
            raise GameRuleError("Reflexive land return is outside the admitted entry program")
        if result.actual_count:
            enqueue_resolving_reflexive(host, parent, land_return_child())
        return CommittedQuantityFollowup(())
