"""Offer the original upkeep source transform after its Surveil commits."""

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..native_rules import native
from ..replacement.immutable import FrozenMap
from ..spell_history_transform_model import SPELL_HISTORY_TRANSFORM_COVERAGE
from .cumulative_object_upkeep import CONTROLLER_UPKEEP
from .effect_shape_walkers import contains_nested_key
from .source_references import SourceReferenceSpec


FIELD = "surveil_graveyard_threshold_optional_transform_version"
CAPABILITY = "resolution.effect.surveil_graveyard_threshold_optional_transform"
TEMPLATE = "upkeep-surveil-graveyard-threshold-transform-v1"
DEPENDENCIES = (
    CAPABILITY, "effect.choice.optional_fixed", "library.surveil.fixed_controller",
    "permanent.transform.face_change",
    "trigger.effect.fixed_event", "trigger.placement.apnap",
)


def effects():
    from ..compiler.self_transform_templates import _source_transform_effect
    from .transform_capability_shapes import OPTIONAL_SOURCE_TRANSFORM_VERSION

    return (
        {"op": "surveil", "player": "$controller", "count": 1},
        {"op": "offer_optional_effect", "player": "$controller", "schema_version": OPTIONAL_SOURCE_TRANSFORM_VERSION,
         "effects": [_source_transform_effect()], FIELD: 1},
    )


def compile_result(binding, body, card_name):
    if ((binding.event.value, binding.variant, binding.active_zone) != ("step.begin", "your upkeep", "battlefield")
            or binding.event_condition != CONTROLLER_UPKEEP or binding.body != body):
        return None
    subject = native.native_surveil_graveyard_transform_subject(body)
    if subject is None or not SourceReferenceSpec(card_name).matches(subject):
        return None
    from .transform_capability_shapes import TRIGGERED_SOURCE_TRANSFORM_MECHANIC

    return (TEMPLATE, effects(), None, ("surveil", TRIGGERED_SOURCE_TRANSFORM_MECHANIC,
                                       "fixed-optional-effect-choice", "cr-701-transform"))


def node_dependencies(rows, target_schema, cost_schema):
    if (target_schema is not None or cost_schema is not None or len(rows) != 2
            or tuple(map(FrozenMap, rows)) != tuple(map(FrozenMap, effects()))
            or type(rows[0].get("count")) is not int or type(rows[1].get(FIELD)) is not int
            or type(rows[1].get("schema_version")) is not int):
        return ()
    return DEPENDENCIES


def program_dependencies(program):
    if (CAPABILITY not in getattr(program, "capability_dependencies", ())
            and not contains_nested_key((program.effects, getattr(program, "handlers", ())), FIELD)):
        return ()
    required = node_dependencies(program.effects, program.target_schema, program.cost_schema)
    if (not required or (program.event, program.active_zone) != ("step.begin", "battlefield")
            or FrozenMap(program.event_condition or {}) != FrozenMap(CONTROLLER_UPKEEP)
            or program.handlers or program.trigger_limit is not None or "intervening_condition" in program.coverage
            or not {CURRENT_ABILITY_FRAGMENT_COVERAGE, SPELL_HISTORY_TRANSFORM_COVERAGE} <= set(program.coverage)):
        raise ValueError("Surveil transformation requires the original upkeep and original source snapshot")
    return required


def bind_optional_transform_gate(host, item, raw_effect, effect):
    if FIELD not in raw_effect:
        return raw_effect, effect
    program = host.semantics.get(item.semantic_key) if item.semantic_key else None
    required = program_dependencies(program) if program is not None else ()
    if (not required or not host.semantic_program_is_current_trusted(program)
            or not set(required) <= set(program.capability_dependencies)
            or item.kind not in {"triggered_ability", "triggered_ability_copy"}
            or item.context.get("currently_resolving") is not True or item.context.get("event") != "step.begin"
            or type(raw_effect.get(FIELD)) is not int or FrozenMap(raw_effect) != FrozenMap(effects()[1])):
        raise ValueError("Graveyard transform lost its original resolving upkeep ability")
    graveyard = host.state.players[item.controller].zones["graveyard"]
    if not native.native_surveil_graveyard_transform_ready(len(graveyard)):
        return raw_effect, None
    return tuple({key: value for key, value in step.items() if key != FIELD} for step in (raw_effect, effect))
