from __future__ import annotations

"""Host adapter for the fixed controller's scoped Recruit continuation."""

from functools import cache

from ..native_rules import native
from ..replacement.immutable import FrozenMap
from .effect_shape_walkers import nested_effects

OPERATION = "recruit"
MECHANIC = "fixed-recruit"
CAPABILITY = "hand.recruit.fixed_controller"
TEMPLATE = "fixed-controller-recruit-v1"
COMPILED_EFFECT = FrozenMap({"op": OPERATION, "player": "$controller", "version": 1})
STAGE_FIELD = "_recruit_stage"


@cache
def opposing_qualified_cast_conditions():
    from ..compiler.spell_cast_predicates import (
        FixedSpellCastController, FixedSpellCastQuality, FixedSpellCastSubject,
    )

    return tuple(
        FrozenMap(FixedSpellCastSubject(
            controller=FixedSpellCastController.OPPONENT,
            quality=FixedSpellCastQuality.NONCREATURE,
            qualified_spell_number=number,
        ).event_condition)
        for number in range(1, 5)
    )


def recruit_node_capabilities(*, effects, target_schema, mechanic_ids, **_):
    return tuple(native.recruit_node_dependencies(effects, target_schema, set(mechanic_ids)))


def is_closed_recruit_program(program):
    return native.recruit_program_is_closed(program, opposing_qualified_cast_conditions, FrozenMap)


def recruit_program_dependencies(program):
    return tuple(native.recruit_program_scope_dependencies(
        program, nested_effects((program.effects, program.handlers)), opposing_qualified_cast_conditions, FrozenMap,
    ))


def validate_recruit_stage(effect, actor):
    return native.validate_recruit_continuation(effect, actor)


def bind_recruit_instruction(item, effect, program):
    return native.bind_registered_recruit(item, effect, program, opposing_qualified_cast_conditions, FrozenMap)
