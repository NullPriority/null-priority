from __future__ import annotations

"""Descriptor-owned activation usage and turn-fact capability minima."""

from ...boast import boast_runtime_dependencies
from ...activation_usage import (
    ACTIVATION_ONCE_PER_OBJECT_CAPABILITY, ACTIVATION_ONCE_PER_TURN_CAPABILITY,
    ACTIVATION_TWICE_PER_TURN_CAPABILITY, ActivationLimit,
)
from ...activation_condition_model import (
    ActivationConditionKind, SHARED_LAND_NAME_ACTIVATION_CAPABILITY,
    public_activation_capabilities, public_activation_program_timing,
)
from .turn_event_conditions import ACTIVATION_TURN_EVENT_CAPABILITY


def activation_restriction_runtime_dependencies(program):
    from ...semantic_runtime.activated_abilities import activated_abilities_from_descriptors,is_structural_activated_ability_catalog_program
    required=set(boast_runtime_dependencies(program))
    required.update(public_activation_capabilities(public_activation_program_timing(program)))
    if is_structural_activated_ability_catalog_program(program):return tuple(sorted(required))
    abilities = activated_abilities_from_descriptors(program.handlers)
    for ability in abilities:
        if ability.forecast:
            from ...forecast_model import FORECAST_CAPABILITY
            required.add(FORECAST_CAPABILITY)
        if any(choice.fixed_tap_cost() is not None and choice.fixed_tap_cost().schema_version == 2 for choice in ability.choices):
            from ..activation_costs import COLORED_TAP_ACTIVATION_CAPABILITY
            required.add(COLORED_TAP_ACTIVATION_CAPABILITY)
        if any(choice.tap_schema_version == 3 for choice in ability.choices):
            from ..activation_costs import LEGENDARY_TAP_ACTIVATION_CAPABILITY
            required.add(LEGENDARY_TAP_ACTIVATION_CAPABILITY)
        from ...keyword_sacrifice_cost_model import KEYWORD_SACRIFICE_CAPABILITY, KEYWORD_SACRIFICE_COST_VERSION
        from ..named_sacrifice_cost_model import NAMED_SACRIFICE_CAPABILITY, NAMED_SACRIFICE_COST_VERSION
        if any(choice.sacrifice_schema_version == KEYWORD_SACRIFICE_COST_VERSION for choice in ability.choices):
            required.add(KEYWORD_SACRIFICE_CAPABILITY)
        if any(choice.sacrifice_schema_version == NAMED_SACRIFICE_COST_VERSION for choice in ability.choices):
            required.add(NAMED_SACRIFICE_CAPABILITY)
        from ..chosen_type_sacrifice import CHOSEN_TYPE_CAPABILITY, CHOSEN_TYPE_PRICE
        if any(choice.sacrifice_schema_version == CHOSEN_TYPE_PRICE for choice in ability.choices):
            required.add(CHOSEN_TYPE_CAPABILITY)
        from ..land_subtype_sacrifice import LAND_SUBTYPE_PAIR_CAPABILITY, LAND_SUBTYPE_PAIR_VERSION
        if any(choice.sacrifice_schema_version == LAND_SUBTYPE_PAIR_VERSION for choice in ability.choices):
            if ability.mana_ability or len(ability.choices) != 1:
                raise ValueError("A land sacrifice pair requires an ordinary isolated object selection")
            required.add(LAND_SUBTYPE_PAIR_CAPABILITY)
        from .public_state_conditions import activation_public_state_dependencies
        required.update(activation_public_state_dependencies(ability.activation_conditions))
        if any(condition.kind is ActivationConditionKind.GRAVEYARD_DISTINCT_PERMANENT_TYPES
                for condition in ability.activation_conditions):
            from .conditions import GRAVEYARD_PERMANENT_TYPES_CAPABILITY
            required.add(GRAVEYARD_PERMANENT_TYPES_CAPABILITY)
        if ability.activation_limit is ActivationLimit.ONCE_PER_OBJECT:
            required.add(ACTIVATION_ONCE_PER_OBJECT_CAPABILITY)
        elif ability.activation_limit is ActivationLimit.ONCE_PER_TURN:
            required.add(ACTIVATION_ONCE_PER_TURN_CAPABILITY)
        elif ability.activation_limit is ActivationLimit.TWICE_PER_TURN:
            required.add(ACTIVATION_TWICE_PER_TURN_CAPABILITY)
        if any(condition.kind in {ActivationConditionKind.CONTROLLER_CAST_INSTANT_SORCERY_THIS_TURN,
                ActivationConditionKind.OPPONENT_LOST_LIFE_THIS_TURN} for condition in ability.activation_conditions):
            required.add(ACTIVATION_TURN_EVENT_CAPABILITY)
    from ...semantic_runtime.mana_abilities import fixed_mana_specs_from_descriptors
    fixed_mana = tuple(spec.to_activated_ability() for spec in fixed_mana_specs_from_descriptors(program.handlers))
    if any(
        condition.kind is ActivationConditionKind.CONTROLS_THREE_SAME_NAMED_LANDS
        for ability in (*abilities, *fixed_mana)
        for condition in ability.activation_conditions
    ):
        required.add(SHARED_LAND_NAME_ACTIVATION_CAPABILITY)
    if any(choice.tap_schema_version == 3
            for ability in fixed_mana for choice in ability.choices):
        from ..activation_costs import LEGENDARY_TAP_ACTIVATION_CAPABILITY
        required.add(LEGENDARY_TAP_ACTIVATION_CAPABILITY)
    return tuple(sorted(required))
