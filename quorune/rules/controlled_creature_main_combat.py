"""An untargeted sorcery activation untaps current creatures before an added combat and main."""

from collections.abc import Mapping

from ..extra_combat_model import (
    ATTACKING_KEYWORDS_COMBAT_MECHANIC, CONTROLLED_UNTAP_COMBAT_CAPABILITY, EXTRA_COMBAT_CAPABILITY, ExtraCombatUntap,
    extra_combat_effect, uses_controlled_main_combat,
)
from ..replacement.immutable import FrozenMap
from .effect_shape_walkers import nested_effects


CONTROLLED_COMBAT_DEPENDENCIES = (
    CONTROLLED_UNTAP_COMBAT_CAPABILITY, "permanent.tap_state.fixed_set", EXTRA_COMBAT_CAPABILITY,
)


def ordinary_sorcery_combat_activation(ability):
    return (
        ability.zones == ("battlefield",) and ability.sorcery_speed is True
        and ability.compiled_cost and not ability.mana_ability and ability.target_schema is None
    )


def controlled_main_combat_node_capabilities(effects, target_schema, cost_schema):
    if (target_schema is not None or not isinstance(cost_schema, Mapping) or not cost_schema or len(effects) != 1):
        return ()
    effect = effects[0]
    try:
        expected = extra_combat_effect(ExtraCombatUntap.CONTROLLED_CREATURES_MAIN_PAIR)
        from ..extra_combat_model import decode_extra_combat_effect
        return (CONTROLLED_COMBAT_DEPENDENCIES if FrozenMap(effect) == FrozenMap(expected)
                and decode_extra_combat_effect(effect) is ExtraCombatUntap.CONTROLLED_CREATURES_MAIN_PAIR else ())
    except (TypeError, ValueError):
        return ()


def controlled_main_combat_runtime_dependencies(program):
    from ..semantic_runtime.activated_abilities import ActivatedAbilityCatalogHandler

    if not any(map(uses_controlled_main_combat, nested_effects((program.effects, program.handlers)))):
        return ()
    required = controlled_main_combat_node_capabilities(program.effects, program.target_schema, program.cost_schema)
    if (not required or (program.event, program.active_zone) != ("activate", "battlefield")
            or program.event_condition is not None or len(program.handlers) != 1):
        raise ValueError("Controlled creature untap and combat require their complete sorcery-timed activation")
    ability = ActivatedAbilityCatalogHandler().validate(program.handlers[0])
    if (not ordinary_sorcery_combat_activation(ability) or ability.builtin_semantic_key != program.key
            or program.cost_schema.get("mana") != ability.mana):
        raise ValueError("Controlled creature untap and combat require their original ordinary activated price and timing")
    return required


def keywords_combat_activation_is_closed(ability):
    from ..activation_condition_model import activation_restriction_spec
    from ..util import ORDINARY_FIXED_MANA_PATTERN
    import re

    return (ability.zones == ("battlefield",) and not ability.mana_ability and not ability.sorcery_speed
            and not ability.activation_limit and not ability.uncompiled_costs
            and ability.activation_conditions == activation_restriction_spec("during combat").conditions
            and re.fullmatch(ORDINARY_FIXED_MANA_PATTERN, ability.cost_text) is not None)


def controlled_keywords_combat_program_is_closed(program):
    from ..semantic_runtime.activated_abilities import activated_abilities_from_descriptors

    if (
        (program.event, program.active_zone) != ("activate", "battlefield") or program.event_condition is not None
        or program.target_schema is not None or ATTACKING_KEYWORDS_COMBAT_MECHANIC not in program.coverage
        or tuple(program.effects) != (extra_combat_effect(ExtraCombatUntap.ATTACKING_CREATURES_WITH_KEYWORDS),)
    ):
        return False
    abilities = activated_abilities_from_descriptors(program.handlers)
    return len(abilities) == 1 and keywords_combat_activation_is_closed(abilities[0])


def attacking_keywords_combat_runtime_dependencies(program):
    from ..extra_combat_model import extra_combat_node_capabilities

    if ATTACKING_KEYWORDS_COMBAT_MECHANIC not in program.coverage:
        return ()
    if not controlled_keywords_combat_program_is_closed(program):
        raise ValueError("Attacking creature grants require their exact combat-only activation")
    return extra_combat_node_capabilities(
        effects=program.effects, target_schema=program.target_schema, mechanic_ids=program.coverage,
    )


def is_closed_attacking_keywords_combat_program(program):
    try:
        required = attacking_keywords_combat_runtime_dependencies(program)
    except (TypeError, ValueError, KeyError):
        return False
    return bool(required) and set(required) <= set(program.capability_dependencies)
