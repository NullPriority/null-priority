"""Resolution-time source power and controller experience for Firebending attack triggers."""

from collections.abc import Mapping

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..replacement.immutable import FrozenMap
from ..scalar_effect_amount_model import SCALAR_AMOUNT_CAPABILITY, ScalarAmountOrigin, ScalarEffectAmountSpec


CAPABILITY = "trigger.keyword.firebending.source_power"
MECHANIC = "firebending-source-power"
EXPERIENCE_FIREBENDING_MECHANIC = "firebending-controller-experience"
EXPERIENCE_FIREBENDING_CAPABILITY = "trigger.keyword.firebending.controller_experience"
EXPERIENCE_FIREBENDING_DEPENDENCIES = (
    EXPERIENCE_FIREBENDING_CAPABILITY, "trigger.keyword.firebending.fixed",
    "trigger.event.normalized_self_attack", "trigger.placement.apnap",
)
ATTACK_CONDITION = FrozenMap({"field": "card", "op": "eq", "value": "$source.ref"})
AMOUNT = ScalarEffectAmountSpec(ScalarAmountOrigin.SOURCE, "power")
DEPENDENCIES = (
    CAPABILITY, SCALAR_AMOUNT_CAPABILITY, "trigger.keyword.firebending.fixed",
    "trigger.event.normalized_self_attack", "trigger.placement.apnap",
)


def source_power_firebending_effect():
    return {"op": "mana", "player": "$controller", "color": "R",
            "amount": AMOUNT.to_dict(), "retain_until": "end_of_combat", "source": "$source"}


def experience_firebending_effect():
    from .experience_results import EXPERIENCE_AMOUNT, experience_amount

    return {**source_power_firebending_effect(), "amount": experience_amount(EXPERIENCE_AMOUNT)}


def is_experience_firebending_effect(effect):
    return isinstance(effect, Mapping) and FrozenMap(effect) == FrozenMap(experience_firebending_effect())


def uses_source_power_firebending(effect):
    return (isinstance(effect, Mapping) and effect.get("op") == "mana"
            and effect.get("retain_until") == "end_of_combat" and isinstance(effect.get("amount"), Mapping))


def source_power_firebending_dependencies(program):
    from .effect_shape_walkers import nested_effects

    marked = tuple(effect for effect in nested_effects((program.effects, program.handlers))
                   if uses_source_power_firebending(effect))
    if not marked and not {CAPABILITY, EXPERIENCE_FIREBENDING_CAPABILITY}.intersection(program.capability_dependencies):
        return ()
    experience = len(marked) == 1 and is_experience_firebending_effect(marked[0])
    mechanic = EXPERIENCE_FIREBENDING_MECHANIC if experience else MECHANIC
    if (len(marked) != 1 or tuple(program.effects) != marked or program.handlers
            or type(marked[0]["amount"].get("schema_version")) is not int
            or not experience and (FrozenMap(marked[0]) != FrozenMap(source_power_firebending_effect())
                                   or ScalarEffectAmountSpec.from_dict(marked[0]["amount"]) != AMOUNT)
            or (program.event, program.active_zone) != ("creature.attacks", "battlefield")
            or FrozenMap(program.event_condition or {}) != ATTACK_CONDITION
            or program.target_schema is not None or program.cost_schema is not None or program.trigger_limit is not None
            or not {CURRENT_ABILITY_FRAGMENT_COVERAGE, mechanic}.issubset(program.coverage)):
        raise ValueError("Variable Firebending requires its original self-attack and exact retained red mana")
    return EXPERIENCE_FIREBENDING_DEPENDENCIES if experience else DEPENDENCIES


def bind_source_power_firebending(host, item, effect):
    if not uses_source_power_firebending(effect):
        return effect
    if item.kind != "triggered_ability" or item.context.get("event") != "creature.attacks":
        raise ValueError("Variable Firebending lost its original attack instruction")
    if is_experience_firebending_effect(effect):
        from .experience_results import resolve_experience_amount

        program = host.semantics.get(item.semantic_key) if item.semantic_key else None
        if (program is None or not host.semantic_program_is_current_trusted(program)
                or EXPERIENCE_FIREBENDING_CAPABILITY not in program.capability_dependencies
                or source_power_firebending_dependencies(program) != EXPERIENCE_FIREBENDING_DEPENDENCIES):
            raise ValueError("Experience Firebending requires the original trusted attack trigger")
        amount = resolve_experience_amount(host, effect["amount"], item)
        return {**effect, "amount": amount} if amount else None
    if FrozenMap(effect) != FrozenMap(source_power_firebending_effect()):
        raise ValueError("Variable Firebending lost its original power instruction")
    from ..scalar_effect_amounts import resolve_scalar_effect_amount

    amount = resolve_scalar_effect_amount(host, effect["amount"], item, use_phased_source_lki=True)
    return {**effect, "amount": amount} if amount else None
