"""Validate the scope and capability dependencies of typed result amounts."""

from .descriptor_requirements import typed_result_amount_runtime_dependencies


def _validate_paid_sacrifice_mana_value_scope(program, values, amounts):
    from ..compiler.public_query_effect_amounts import public_query_amount_program_is_closed
    from ..scalar_effect_amount_model import (
        PAID_SACRIFICE_MANA_VALUE_CAPABILITY, PAID_SACRIFICE_MANA_VALUE_MECHANIC,
        SCALAR_AMOUNT_CAPABILITY, ScalarAmountOrigin, scalar_amount_specs,
    )

    paid_value = PAID_SACRIFICE_MANA_VALUE_CAPABILITY in amounts
    if paid_value != (PAID_SACRIFICE_MANA_VALUE_MECHANIC in program.coverage):
        raise ValueError('Paid sacrifice mana value requires its typed scalar and mechanic')
    if not paid_value:
        return
    specs = scalar_amount_specs(values)
    if program.event == "activate":
        from ..rules.activation.paid_characteristic_price import activation_enchantment_pump_is_exact

        if (program.active_zone != "battlefield" or not program.ability_id.startswith('ability:')
                or not activation_enchantment_pump_is_exact(
                    effects=program.effects, cost_schema=program.cost_schema, target_schema=program.target_schema,
                ) or not public_query_amount_program_is_closed(
                    program, required_dependencies=(SCALAR_AMOUNT_CAPABILITY, PAID_SACRIFICE_MANA_VALUE_CAPABILITY),
                )):
            raise ValueError("Paid activation mana value requires the exact enchantment cost and power result")
        return
    if (
        program.event != 'resolve' or not program.ability_id.startswith('spell:')
        or len(specs) != 1 or specs[0].origin is not ScalarAmountOrigin.PAID_SACRIFICE_MANA_VALUE
        or scalar_amount_specs(program.effects) != specs
        or not public_query_amount_program_is_closed(
            program, required_dependencies=(SCALAR_AMOUNT_CAPABILITY, PAID_SACRIFICE_MANA_VALUE_CAPABILITY),
        )
    ):
        raise ValueError('Paid sacrifice mana value requires one closed spell result and its fixed sacrifice')


def _validate_paid_activation_amount(program, amounts, required):
    from ..activation_paid_characteristic_model import (
        ACTIVATION_PAID_STAT_CAPABILITY, ACTIVATION_PAID_STAT_MECHANIC,
    )
    from ..rules.activation.paid_characteristic_results import (
        activation_paid_stat_program_is_closed, source_sacrifice_power_life_runtime_dependencies,
    )
    from ..rules.activation.paid_mana_value_damage import (
        PAID_DAMAGE_MANA_VALUE_MECHANIC, paid_damage_mana_value_runtime_dependencies,
    )
    from ..scalar_effect_amount_model import PAID_ACTIVATION_DAMAGE_MANA_VALUE_CAPABILITY

    required.update(source_sacrifice_power_life_runtime_dependencies(program))
    if (PAID_ACTIVATION_DAMAGE_MANA_VALUE_CAPABILITY in amounts
            or PAID_DAMAGE_MANA_VALUE_MECHANIC in program.coverage):
        required.update(paid_damage_mana_value_runtime_dependencies(program))
    paid_activation = ACTIVATION_PAID_STAT_CAPABILITY in amounts
    if (paid_activation != (ACTIVATION_PAID_STAT_MECHANIC in program.coverage)
            or paid_activation and not activation_paid_stat_program_is_closed(program)):
        raise ValueError('Paid activation stats require their closed activation price and result')


def _typed_amount_value_runtime_requirements(program, values, required, blockers):
    """Validate the program scopes that authorize its typed result amounts."""
    from ..rules.casting_additional_costs import fixed_creature_sacrifice_price
    from ..scalar_effect_amount_model import PAID_SACRIFICE_STAT_CAPABILITY, PAID_SACRIFICE_STAT_MECHANIC

    try:
        from ..rules.controller_private_top_exile_model import controller_private_top_exile_program_dependencies
        from ..rules.same_name_zone_moves import same_name_zone_move_runtime_dependencies

        from ..rules.nonhand_cast_entry_haste import entry_haste_program_dependencies
        from ..rules.resolved_graveyard_creature_cast import graveyard_creature_grant_dependencies
        from ..rules.linked_death_cast import dependencies as linked_death_cast_dependencies

        required.update(linked_death_cast_dependencies(program))
        required.update(entry_haste_program_dependencies(program))
        required.update(graveyard_creature_grant_dependencies(program))
        required.update(controller_private_top_exile_program_dependencies(program, values))

        required.update(same_name_zone_move_runtime_dependencies(program))
        from ..rules.activation.paid_characteristic_results import sacrificed_source_counter_token_program_dependencies

        required.update(sacrificed_source_counter_token_program_dependencies(program))
        from ..rules.granted_land_animation import granted_land_program_dependencies
        from ..rules.granted_match_protection import granted_match_protection_program_dependencies

        required.update(granted_land_program_dependencies(program))
        required.update(granted_match_protection_program_dependencies(program))
        amounts = typed_result_amount_runtime_dependencies(values, mechanics=tuple(program.coverage))
        from ..query_effect_amount_model import SOURCE_EQUIPMENT_COUNT_CAPABILITY
        from ..rules.source_equipment_quantity import source_equipment_token_program_is_closed

        if ((SOURCE_EQUIPMENT_COUNT_CAPABILITY in amounts
             or SOURCE_EQUIPMENT_COUNT_CAPABILITY in program.capability_dependencies)
                and not source_equipment_token_program_is_closed(program)):
            raise ValueError("Source Equipment quantity requires one controller-upkeep token instruction")
        _validate_paid_sacrifice_mana_value_scope(program, values, amounts)
        from ..rules.reflexive_payment_shapes import validate_reflexive_paid_power_scope
        validate_reflexive_paid_power_scope(program.effects, values, amounts)
        from ..announced_damage import VARIABLE_DAMAGE_ALLOCATION_CAPABILITY, variable_damage_allocation
        from ..fractional_quantity_model import HALF_MILL_CAPABILITY
        from ..target_cardinality import SELECTED_PLAYER_RESULT_CAPABILITY
        from ..rules.discover_capability_shapes import validate_exile_scan_program_scope
        if VARIABLE_DAMAGE_ALLOCATION_CAPABILITY in amounts or variable_damage_allocation(program.target_schema) is not None:
            from ..rules.damage_capability_shapes import variable_damage_allocation_program_requirements

            required.update(variable_damage_allocation_program_requirements(program))
        from ..resolution_characteristic_model import DERIVED_CHARACTERISTIC_CAPABILITY
        if DERIVED_CHARACTERISTIC_CAPABILITY in amounts:
            from ..rules.resolution_characteristic_shapes import validate_derived_characteristic_program

            required.update(validate_derived_characteristic_program(program))
        validate_exile_scan_program_scope(program, values, amounts)
        if SELECTED_PLAYER_RESULT_CAPABILITY in amounts:
            from ..rules.any_number_target_shapes import selected_player_result_node_capabilities
            from ..rules.monarch_selected_player_mill import monarch_selected_player_mill_runtime_dependencies

            selected = monarch_selected_player_mill_runtime_dependencies(program) or selected_player_result_node_capabilities(
                effects=program.effects, target_schema=program.target_schema, mechanic_ids=program.coverage,
            )
            if not selected:
                raise ValueError("Selected player results require their closed any-number target program")
            required.update(selected)
        if HALF_MILL_CAPABILITY in amounts:
            from ..rules.mill_capability_shapes import validate_half_mill_program_scope
            validate_half_mill_program_scope(program)
        from ..query_effect_amount_model import OPPONENT_HAND_MILL_CAPABILITY
        if OPPONENT_HAND_MILL_CAPABILITY in amounts and program.target_schema is not None:
            raise ValueError("Opponent hand-count Mill does not announce targets")
        paid = PAID_SACRIFICE_STAT_CAPABILITY in amounts
        _validate_paid_activation_amount(program, amounts, required)
        if paid != (PAID_SACRIFICE_STAT_MECHANIC in program.coverage) or (paid and (
            program.event != 'resolve' or not program.ability_id.startswith('spell:')
            or not fixed_creature_sacrifice_price(program.cost_schema)
        )):
            raise ValueError('Paid creature stats require their closed spell and fixed creature sacrifice price')
        required.update(amounts)
    except (ValueError, TypeError) as exc:
        blockers.add(f"runtime_typed_result_amount:invalid:{exc}")
