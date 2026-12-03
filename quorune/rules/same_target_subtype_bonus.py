"""Close a fixed creature bonus sharing the spell's only announced target."""

from collections.abc import Mapping

from ..characteristic_fragments import CharacteristicQuantityScope, CharacteristicQuantitySpec
from ..continuous_conditions import FixedPublicStateConditionKind, FixedPublicStateConditionSpec
from ..creature_subtypes import canonical_creature_subtype
from ..object_predicate import ObjectQuerySpec
from ..replacement.immutable import FrozenMap
from ..resolution_conditions import (
    RESOLUTION_CONDITION_CAPABILITY, RESOLUTION_CONDITION_MECHANIC, RESOLUTION_CONDITION_OPERATION,
    validate_resolution_condition_instruction,
)


SAME_TARGET_SUBTYPE_BONUS_CAPABILITY = "resolution.effect.same_target_subtype_bonus_and_draw"
SAME_TARGET_SUBTYPE_BONUS_TEMPLATE = "same-target-subtype-bonus-and-draw-v1"
_PREFIX_MECHANICS = ("cr-611-continuous-effects", "cr-115-targets", "trample")
_BONUS_MECHANICS = ("cr-611-continuous-effects",)
_TARGET = FrozenMap({"zones": ["battlefield"], "categories": ["permanent"], "count": 1,
                     "types_any": ["creature"]})
_PREFIX = FrozenMap({"op": "grant_keyword_until_end_of_turn", "card": "$target.0", "keyword": "Trample"})
_DRAW = FrozenMap({"op": "draw", "player": "$controller", "count": 1, "private": True})
_MECHANICS = {RESOLUTION_CONDITION_MECHANIC, *_PREFIX_MECHANICS, "cr-121-drawing-a-card"}


def uses_same_target_subtype_bonus(effects):
    if len(effects) < 2:
        return False
    prefix, conditional = effects[:2]
    if not isinstance(prefix, Mapping) or not isinstance(conditional, Mapping):
        return False
    children = conditional.get("effects")
    return (
        FrozenMap(prefix) == _PREFIX and conditional.get("op") == RESOLUTION_CONDITION_OPERATION
        and isinstance(children, (list, tuple)) and len(children) == 1
        and isinstance(children[0], Mapping) and children[0].get("op") == "modify_stats_until_end_of_turn"
    )


def _has_exact_subtype_condition(condition):
    quantity = getattr(condition, "quantity", None)
    if quantity is None or quantity.query is None or len(quantity.query.subtypes_all) != 1:
        return False
    subtype, = quantity.query.subtypes_all
    if canonical_creature_subtype(subtype) != subtype:
        return False
    return condition == FixedPublicStateConditionSpec(
        FixedPublicStateConditionKind.QUERY_COUNT_AT_LEAST, amount=1, schema_version=2,
        quantity=CharacteristicQuantitySpec(
            CharacteristicQuantityScope.CONTROLLER_ZONE,
            query=ObjectQuerySpec(zones=("battlefield",), subtypes_all=(subtype,)),
        ),
    )


def same_target_subtype_bonus_capabilities(*, effects, target_schema, mechanic_ids, cost_schema=None):
    if (
        len(effects) != 3 or not uses_same_target_subtype_bonus(effects)
        or not isinstance(target_schema, Mapping) or FrozenMap(target_schema) != _TARGET
        or type(target_schema.get("count")) is not int
        or set(mechanic_ids) - {"generated_oracle_ir", "spell_resolution"} != _MECHANICS
        or cost_schema is not None
    ):
        return ()
    _, conditional, draw = effects
    if (
        FrozenMap(draw) != _DRAW or type(draw.get("count")) is not int or draw.get("private") is not True
        or conditional.get("player") != "$controller"
        or tuple(conditional.get("mechanic_ids", ())) != _BONUS_MECHANICS
        or tuple(conditional.get("prefix_mechanic_ids", ())) != _PREFIX_MECHANICS
    ):
        return ()
    try:
        condition, (bonus,) = validate_resolution_condition_instruction(conditional)
    except (TypeError, ValueError, KeyError):
        return ()
    power = bonus.get("power")
    if (
        not _has_exact_subtype_condition(condition)
        or type(power) is not int or power <= 0 or type(bonus.get("toughness")) is not int
        or FrozenMap(bonus) != FrozenMap({
            "op": "modify_stats_until_end_of_turn", "card": "$target.0", "power": power, "toughness": 0,
        })
    ):
        return ()
    return (
        SAME_TARGET_SUBTYPE_BONUS_CAPABILITY, RESOLUTION_CONDITION_CAPABILITY,
        "continuous.resolution.fixed_characteristics_until_end_of_turn", "target.revalidate_resolution",
        "combat.damage.assignment.trample", "zone.draw.library_to_hand",
    )


def same_target_subtype_bonus_program_dependencies(program):
    marked = (
        SAME_TARGET_SUBTYPE_BONUS_CAPABILITY in program.capability_dependencies
        or program.provenance.get("template_id") == SAME_TARGET_SUBTYPE_BONUS_TEMPLATE
    )
    if not marked and not uses_same_target_subtype_bonus(program.effects):
        return ()
    required = same_target_subtype_bonus_capabilities(
        effects=program.effects, target_schema=program.target_schema, mechanic_ids=program.coverage,
        cost_schema=program.cost_schema,
    )
    if (
        not required or (program.event, program.active_zone) != ("resolve", "stack")
        or program.provenance.get("template_id") != SAME_TARGET_SUBTYPE_BONUS_TEMPLATE
        or program.event_condition is not None or program.handlers
    ):
        raise ValueError("The subtype bonus requires its whole original ordered creature-target spell")
    return required
