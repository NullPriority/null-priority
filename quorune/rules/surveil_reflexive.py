"""Bound entry surveil followed by an independently targeted optional return."""

from ..errors import GameRuleError
from ..reflexive_trigger_model import BOUND_REFLEXIVE_PROGRAM_VERSION, ReflexiveTriggerProgram
from ..replacement.immutable import FrozenMap
from .gift_fish_spells import gift_bounce_effect, gift_fish_target_schema


FIELD = "surveil_return_version"
TEMPLATE = "entry-surveil-reflexive-optional-return-v1"
REQUIRED = (
    "library.surveil.fixed_controller", "trigger.reflexive.fixed_action_result",
    "trigger.placement.apnap", "effect.choice.optional_fixed", "permanent.return.owner_hand",
    "target.permanent.characteristic_predicate", "target.revalidate_resolution",
    "zone.change.destination_replacement", "target.protection.hexproof_permanent",
)


def compiled():
    return (TEMPLATE, ({"op": "surveil", "player": "$controller", "count": 4, FIELD: 1},),
            None, ("surveil", "fixed-action-reflexive-trigger"))


def matches(effect, player):
    return (type(effect.get(FIELD)) is int and type(effect.get("count")) is int
            and FrozenMap(effect) == FrozenMap({**compiled()[1][0], "player": player}))


def dependencies(effects, schema, mechanics):
    if (schema is None and len(effects) == 1 and matches(effects[0], "$controller")
            and set(compiled()[3]) <= set(mechanics)):
        return REQUIRED
    return ()


def runtime_dependencies(program):
    from .effect_shape_walkers import contains_nested_key

    if not contains_nested_key(program.effects, FIELD):
        return ()
    if (program.event != "permanent.enter.self" or program.active_zone != "battlefield"
            or program.event_condition is not None or program.cost_schema is not None
            or program.handlers or program.trigger_limit is not None
            or not dependencies(program.effects, program.target_schema, program.coverage)):
        raise ValueError("Reflexive surveil requires one unmodified self-entry instruction")
    return REQUIRED


def consequence():
    return ReflexiveTriggerProgram(
        effects=({"op": "surveil_optional_return"},),
        target_schema=gift_fish_target_schema(True),
        mechanic_ids=("fixed-optional-effect-choice", "return-to-owner-hand", "cr-115-targets"),
        schema_version=BOUND_REFLEXIVE_PROGRAM_VERSION,
    )


def optional_effect(child):
    if child != consequence() or type(child.target_schema["count"]) is not int:
        raise GameRuleError("The reflexive return lost its opposing nonland target")
    return {"op": "offer_optional_effect", "player": "$controller", "effects": [gift_bounce_effect()]}


def resolving_parent(host, intent):
    from .reflexive_triggers import resolving_reflexive_source

    for parent in reversed(host.state.stack):
        if parent.context.get("currently_resolving") is not True:
            continue
        program = host.semantics.get(parent.semantic_key) if parent.semantic_key else None
        if program is None or not any(FIELD in effect for effect in program.effects):
            return None
        if (parent.kind not in {"triggered_ability", "triggered_ability_copy"}
                or intent.actor != parent.controller or intent.player != parent.controller
                or intent.requested_count != 4 or not host.semantic_program_is_current_trusted(program)
                or not set(runtime_dependencies(program)) <= set(program.capability_dependencies)):
            raise GameRuleError("Surveil requires its admitted resolving trigger and controller")
        child = consequence()
        resolving_reflexive_source(host, parent, child)
        return parent, child
    return None
