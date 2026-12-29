from __future__ import annotations

"""Independent branch-by-branch modal capability traversal."""

from typing import Any, Iterable, Mapping, Sequence

from ..query_effect_amount_model import cast_x_runtime_dependencies
from ..event_counter_reference import (
    attached_attack_counter_context_matches,
    uses_modal_event_counter_recipient,
)
from ..library_order_model import GRAVEYARD_LIBRARY_ORDER_OPERATION
from ..compiler.modal_templates import (
    FIXED_CHOOSE_ONE_MODAL_MECHANIC, FIXED_NONREPEATING_MODAL_MECHANIC,
    FIXED_CHOOSE_ONE_MODAL_CAPABILITY, FIXED_NONREPEATING_MODAL_CAPABILITY,
)
from .modal_capability_shapes import fixed_choose_one_modal_branches, fixed_nonrepeating_modal_branches
from .announced_x_modal import COMMANDER_CAST_X_DRAW_MILL_CAPABILITY, commander_cast_x_draw_mill_matches
from .modal_selection import (
    DISTINCT_TURN_TRIGGER_MODES_CAPABILITY,
    COMMANDER_CAST_BOTH_MODES_CAPABILITY,
    COMMANDER_CAST_MODE_LIMIT_FIELD,
    WIZARD_CAST_TWO_MODES_CAPABILITY,
    PLAYER_PAIR_CAPABILITY, PLAYER_PAIR_DEPENDENCIES, PLAYER_PAIR_FIELD, PLAYER_PAIR_TEMPLATE, distinct_player_pair_matches,
    OPTIONAL_CAST_TRIGGER_MODAL_CAPABILITY,
    OPTIONAL_COMBAT_TRIGGER_MODAL_CAPABILITY,
    distinct_turn_trigger_context_matches,
    has_distinct_turn_trigger_modes,
    uses_distinct_turn_graveyard_modes, uses_distinct_turn_pirate_attack_modes, valid_distinct_turn_trigger_modes,
    conditional_cast_mode_capability,
    optional_trigger_mode_capability,
    optional_trigger_mode_context_dependencies,
)


def modal_schema_runtime_dependencies(schema, *, allow_pawprint_draw=False):
    """Derive current mode/branch authority without a producer annotation."""
    if not isinstance(schema,Mapping) or not isinstance(schema.get('modes'),Mapping):return ()
    from .plunge_into_darkness import modal_dependencies as sacrifice_look_dependencies

    if required := sacrifice_look_dependencies(schema):
        return required
    definitions=tuple(schema['modes'].values())
    indexed=tuple(schema['modes'])==tuple(f'mode_{i}' for i in range(1,len(definitions)+1))
    current=('min_modes' in schema and indexed) or any(isinstance(d,Mapping) and 'mechanics' in d for d in definitions)
    if not current:return ()
    modal=FIXED_NONREPEATING_MODAL_MECHANIC if 'min_modes' in schema else FIXED_CHOOSE_ONE_MODAL_MECHANIC
    mechanics={modal}
    for definition in definitions:
        if not isinstance(definition,Mapping) or not isinstance(definition.get('mechanics'),(list,tuple)):
            raise ValueError('Current modal schema lacks its closed branch mechanics')
        mechanics.update(definition['mechanics'])
    required = fixed_modal_capability_dependencies(
        effects=(), target_schema=schema, mechanics=tuple(sorted(mechanics)),
        allow_pawprint_draw=allow_pawprint_draw,
    )
    if not required:raise ValueError('Current modal schema has an unowned branch or malformed cardinality')
    return required


def entry_mode_result_dependencies(program, capability):
    """Resolve a branch's authority from its local targets inside a mandatory entry choice."""
    schema = program.target_schema
    if (program.effects or not isinstance(schema, Mapping)
            or set(schema) != {"mode_count", "min_modes", "max_modes", "modes"}
            or (program.event, program.active_zone) != ("permanent.enter.self", "battlefield")
            or program.handlers or program.cost_schema is not None or program.event_condition is not None
            or program.trigger_limit is not None or not program.ability_id.startswith("trigger:")):
        return ()
    required = modal_schema_runtime_dependencies(schema)
    if FIXED_NONREPEATING_MODAL_CAPABILITY not in required or capability not in required:
        return ()
    return required


def _temporary_land_mana_mode_dependencies(program, schema):
    from .temporary_ability_grant import OPERATION, TEMPORARY_LAND_MANA_GRANT_CAPABILITY

    modes = schema["modes"].values()
    uses_land_grant = any(
        isinstance(mode, Mapping)
        and any(isinstance(group, Mapping) and "land" in group.get("types_any", ())
                for group in mode.get("groups", ()))
        and any(isinstance(effect, Mapping) and effect.get("op") == OPERATION
                for effect in mode.get("effects", ()))
        for mode in modes
    )
    if not uses_land_grant and TEMPORARY_LAND_MANA_GRANT_CAPABILITY not in program.capability_dependencies:
        return ()
    if any(not isinstance(mode, Mapping) or not isinstance(mode.get("mechanics"), (list, tuple))
           for mode in modes):
        raise ValueError("A modal land mana grant requires closed mode branches")
    mechanics = tuple(dict.fromkeys((
        FIXED_NONREPEATING_MODAL_MECHANIC, *(mechanic for mode in modes for mechanic in mode["mechanics"]),
    )))
    required = fixed_modal_capability_dependencies(effects=program.effects, target_schema=schema, mechanics=mechanics)
    if TEMPORARY_LAND_MANA_GRANT_CAPABILITY not in required:
        raise ValueError("A modal land mana grant requires its exact targeted fixed-output branch")
    return required


def attached_attack_modal_counter_dependencies(program):
    """Require attacher authority for a modal branch that names its event object."""
    if not uses_modal_event_counter_recipient(program.target_schema):
        return ()
    if not attached_attack_counter_context_matches(
        event=program.event, active_zone=program.active_zone,
        event_condition=program.event_condition,
    ):
        raise ValueError("A modal attack counter requires the original attached-attacker occurrence")
    return (
        "attachment.reference.current_or_lki",
        "trigger.effect.fixed_event",
        "trigger.event.normalized_public_action",
        "trigger.placement.apnap",
    )


def _optional_trigger_mode_dependencies(program, schema):
    capability = optional_trigger_mode_capability(schema)
    from .effect_shape_walkers import contains_nested_key

    if (capability == PLAYER_PAIR_CAPABILITY or program.provenance.get("template_id") == PLAYER_PAIR_TEMPLATE
            or contains_nested_key((schema, program.effects, program.handlers), PLAYER_PAIR_FIELD)):
        from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE

        if (capability != PLAYER_PAIR_CAPABILITY or not program.ability_id.startswith("trigger:")
                or program.trigger_limit is not None or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage
                or FIXED_NONREPEATING_MODAL_MECHANIC not in program.coverage):
            raise ValueError("Combat player modes require the entire original battlefield trigger")
    declared = {PLAYER_PAIR_CAPABILITY, OPTIONAL_CAST_TRIGGER_MODAL_CAPABILITY, OPTIONAL_COMBAT_TRIGGER_MODAL_CAPABILITY,
                'choice.modal.optional_entry_target'}.intersection(
        program.capability_dependencies,
    )
    if declared - {capability}:
        raise ValueError("Optional trigger mode authority requires its matching modal bounds")
    if capability is None:
        return ()
    required = optional_trigger_mode_context_dependencies(
        schema, event=program.event, active_zone=program.active_zone, event_condition=program.event_condition,
    )
    if not required or program.effects or program.handlers or program.cost_schema is not None:
        raise ValueError("Optional modes require their exact modal trigger context")
    return required


def modal_event_runtime_dependencies(program):
    """Retain primitive event authority when current modal coverage is removed."""
    from .balor import distinct_opponent_program_dependencies
    from .conditional_target_preparation import resolution_target_color_program_dependencies

    from ..spree_model import tiered_runtime_dependencies

    from .plunge_into_darkness import program_dependencies as sacrifice_look_program_dependencies

    if distinct_opponents := distinct_opponent_program_dependencies(program):
        return distinct_opponents
    if sacrifice_look := sacrifice_look_program_dependencies(program):
        return sacrifice_look
    required = set(resolution_target_color_program_dependencies(program))
    from .entry_permanent_results import tapped_land_entry_modal_runtime_dependencies

    required.update(tapped_land_entry_modal_runtime_dependencies(program))
    from .captured_counter_keyword_grant import captured_counter_keyword_modal_dependencies
    required.update(captured_counter_keyword_modal_dependencies(program))
    required.update(tiered_runtime_dependencies(program))
    from .kicked_modal_capabilities import kicked_modal_runtime_dependencies
    required.update(kicked_modal_runtime_dependencies(program))
    from .escalate_tap_capabilities import escalate_mana_runtime_dependencies, escalate_tap_runtime_dependencies
    required.update(escalate_tap_runtime_dependencies(program))
    required.update(escalate_mana_runtime_dependencies(program))
    from .pawprint_capabilities import pawprint_runtime_dependencies
    required.update(pawprint_runtime_dependencies(program))
    required.update(attached_attack_modal_counter_dependencies(program))
    from .other_attacker_token_modes import other_attacker_modal_dependencies

    required.update(other_attacker_modal_dependencies(program))
    schema=program.target_schema
    if (COMMANDER_CAST_X_DRAW_MILL_CAPABILITY in program.capability_dependencies
            and not commander_cast_x_draw_mill_matches(schema)):
        raise ValueError("Commander X modes require their original draw and mill targets")
    if has_distinct_turn_trigger_modes(schema):
        if (program.effects or program.handlers or program.cost_schema is not None
                or not valid_distinct_turn_trigger_modes(schema)
                or not distinct_turn_trigger_context_matches(
                    event=program.event, active_zone=program.active_zone, event_condition=program.event_condition,
                    schema=schema,
                )):
            raise ValueError("Distinct turn modes require their closed versioned trigger context")
        if uses_distinct_turn_graveyard_modes(schema):
            from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE

            if not {CURRENT_ABILITY_FRAGMENT_COVERAGE, "one_or_more_event_batch"} <= set(program.coverage):
                raise ValueError("Graveyard departure modes require a current source and one committed batch")
        occurrence = "trigger.event.normalized_zone_change"
        from .p2_b39 import dragon_mode_dependencies, uses_dragon_combat_modes

        if uses_dragon_combat_modes(schema):
            required.update(dragon_mode_dependencies(program))
            occurrence = "trigger.event.normalized_damage"
        if uses_distinct_turn_pirate_attack_modes(schema):
            from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
            from ..qualified_attack_model import QUALIFIED_ATTACK_CAPABILITY

            if (CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage
                    or "one_or_more_event_batch" in program.coverage or program.trigger_limit is not None):
                raise ValueError("Pirate attack modes require one original attack and its current source")
            required.add(QUALIFIED_ATTACK_CAPABILITY)
            occurrence = "trigger.event.normalized_public_action"
        required.update((DISTINCT_TURN_TRIGGER_MODES_CAPABILITY, "trigger.effect.fixed_event",
                         occurrence, "trigger.placement.apnap"))
    elif DISTINCT_TURN_TRIGGER_MODES_CAPABILITY in program.capability_dependencies:
        raise ValueError("Distinct turn mode authority requires the versioned mode schema")
    conditional = isinstance(schema, Mapping) and COMMANDER_CAST_MODE_LIMIT_FIELD in schema
    if conditional:
        capability = conditional_cast_mode_capability(schema)
        if (
            capability is None
            or (program.event, program.active_zone) != ("resolve", "stack")
            or program.effects or program.handlers or program.cost_schema is not None
        ):
            raise ValueError("Cast-conditioned modes require their whole resolving spell")
        required.add(capability)
    elif {COMMANDER_CAST_BOTH_MODES_CAPABILITY, WIZARD_CAST_TWO_MODES_CAPABILITY}.intersection(program.capability_dependencies):
        raise ValueError("Cast-conditioned mode authority requires a cast mode condition")
    required.update(_optional_trigger_mode_dependencies(program, schema))
    if not isinstance(schema,Mapping) or not isinstance(schema.get('modes'),Mapping):return tuple(sorted(required))
    required.update(_temporary_land_mana_mode_dependencies(program, schema))
    if 'min_modes' not in schema and not any(isinstance(d,Mapping) and 'mechanics' in d for d in schema['modes'].values()):return tuple(sorted(required))
    from .fixed_resolution_characteristic_shapes import is_equipped_stat_mode_effect

    if ((program.event, program.active_zone) != ("activate", "battlefield")
            and any(is_equipped_stat_mode_effect(effect)
                    for definition in schema["modes"].values() if isinstance(definition, Mapping)
                    for effect in definition.get("effects", ()) if isinstance(effect, Mapping))):
        raise ValueError("A modal Equipment stat modifier requires a battlefield activation")
    from .event_subscriptions import FixedEventSubscriptionSet
    subscribed=FixedEventSubscriptionSet.from_condition(program.event_condition)
    events={s.event for s in subscribed.subscriptions} if subscribed else {program.event}
    if 'spell.cast' in events:required.add('trigger.event.normalized_spell_cast')
    if events.intersection({'permanent.tap','permanent.untap','creature.blocks','creature.becomes_blocked'}):
        required.add('trigger.event.normalized_public_action')
    return tuple(sorted(required))


def _specialized_modal_dependencies(effects, target_schema, mechanic_values) -> tuple[str, ...] | None:
    """Return None only when the ordinary modal branch checks must run."""
    from .announced_x_modal import announced_x_modal_dependencies, uses_announced_x_modal
    from .announced_x_ordered_modes import uses_ordered_x_modal
    from .modal_command_leaves import uses_shared_x_command_modal
    from ..semantic_choices.controlled_counter_action import dependencies
    try:
        from .commander_mode_pairs import dependencies as paired, marked
        pair = paired(target_schema)
        if pair or marked(target_schema):
            expected = {FIXED_NONREPEATING_MODAL_MECHANIC}
            for mode in target_schema["modes"].values():
                expected.update(mode["mechanics"])
            if effects or set(mechanic_values) != expected:
                return ()
            if not pair:
                return announced_x_modal_dependencies(target_schema)
            return (FIXED_NONREPEATING_MODAL_CAPABILITY, *pair)
        counters = dependencies(target_schema)
    except (KeyError, TypeError, ValueError):
        return ()
    if counters:
        expected = {FIXED_NONREPEATING_MODAL_MECHANIC, "cr-122-counters", "cr-115-targets"}
        return (FIXED_NONREPEATING_MODAL_CAPABILITY, *counters) if not effects and set(mechanic_values) == expected else ()

    if uses_announced_x_modal(target_schema):
        expected_mechanic = (
            FIXED_NONREPEATING_MODAL_MECHANIC
            if uses_ordered_x_modal(target_schema) or uses_shared_x_command_modal(target_schema)
            else FIXED_CHOOSE_ONE_MODAL_MECHANIC
        )
        if effects or expected_mechanic not in mechanic_values:
            return ()
        try:
            return announced_x_modal_dependencies(target_schema)
        except (TypeError, ValueError, KeyError):
            return ()
    return None


def _allowed_modal_target_controller_effect(
    effect: Mapping[str, Any],
    *,
    branch,
    preceding_targeted: bool,
    allow_pawprint_draw: bool,
) -> bool:
    """Permit only explicitly audited modal target-controller/owner shapes."""
    from ..compiler.target_recipient_results import TARGET_RECIPIENT_RESULT_MECHANIC
    from ..target_controller_reference import (
        TARGET_CONTROLLER_INFORMATION_KIND,
        controller_reference_index,
    )
    from .bound_effect_program_shapes import (
        has_target_controller_recipient,
        has_target_controller_search_role,
    )

    if has_target_controller_search_role(effect):
        if preceding_targeted or effect.get("op") != "offer_optional_effect":
            return False
        nested = effect.get("effects")
        return (
            isinstance(nested, (list, tuple))
            and len(nested) == 1
            and isinstance(nested[0], Mapping)
            and nested[0].get("op") == "search"
        )
    if not has_target_controller_recipient(effect):
        return True
    if allow_pawprint_draw and effect.get("op") == "draw":
        return True
    if effect.get("op") == "choose_owner_library_position":
        return True
    if (
        not preceding_targeted
        and effect.get("op") == "create_token"
        and TARGET_RECIPIENT_RESULT_MECHANIC in branch.mechanics
        and isinstance(effect.get("controller"), Mapping)
        and effect["controller"].get("kind") == TARGET_CONTROLLER_INFORMATION_KIND
    ):
        try:
            return controller_reference_index(effect["controller"]) == 0
        except ValueError:
            return False
    return False


def fixed_modal_capability_dependencies(
    *,
    effects: Sequence[Mapping[str, Any]],
    target_schema: Mapping[str, Any] | None,
    mechanics: Iterable[str],
    allow_pawprint_draw: bool = False,
) -> tuple[str, ...]:
    from .p2_b39 import DRAGON_MODES_DEPENDENCIES, uses_dragon_combat_modes

    if uses_dragon_combat_modes(target_schema):
        if effects or not valid_distinct_turn_trigger_modes(target_schema):
            return ()
        return DRAGON_MODES_DEPENDENCIES
    from .capabilities import capability_dependencies_for_node, capability_covered_mechanics, MECHANIC_CAPABILITY_DEPENDENCIES

    mechanic_values = tuple(str(value).casefold() for value in mechanics)
    specialized = _specialized_modal_dependencies(effects, target_schema, mechanic_values)
    if specialized is not None:
        return specialized
    nonrepeating = FIXED_NONREPEATING_MODAL_MECHANIC in mechanic_values
    branches = (
        fixed_nonrepeating_modal_branches(
            effects=effects,
            target_schema=target_schema,
            mechanic_ids=mechanic_values,
        )
        if nonrepeating
        else fixed_choose_one_modal_branches(
            effects=effects,
            target_schema=target_schema,
            mechanic_ids=mechanic_values,
        )
    )
    # The Pawprint cast path binds the draw recipient to each selected target slot.
    # Unrebased target-controller search/token branches are only allowed when no
    # earlier nonrepeating branch declared targets (so target_offset is guaranteed 0).
    if branches is None or any(
        not _allowed_modal_target_controller_effect(
            effect,
            branch=branch,
            preceding_targeted=nonrepeating and any(prev.target_schema is not None for prev in branches[:idx]),
            allow_pawprint_draw=allow_pawprint_draw,
        )
        for idx, branch in enumerate(branches) for effect in branch.effects
    ):
        return ()
    if nonrepeating and target_schema.get("globally_distinct") is True:
        if distinct_player_pair_matches(target_schema):
            return PLAYER_PAIR_DEPENDENCIES
        # The branch extractor checked the complete closed shape, including
        # all four instructions and their mode-local targets.
        from .balor import DEPENDENCIES as distinct_opponent_dependencies

        return distinct_opponent_dependencies
    if target_schema.get("max_modes", 1) > 1:
        if any(
            effect.get("op") == GRAVEYARD_LIBRARY_ORDER_OPERATION
            for branch in branches for effect in branch.effects
        ):
            return ()
        # The hand-count scalar reads the sole selected player. A sibling with
        # its own targets requires a separately scoped amount descriptor.
        from ..scalar_effect_amount_model import TARGET_HAND_COUNT_MECHANIC

        if sum(branch.target_schema is not None for branch in branches) > 1 and any(
            TARGET_HAND_COUNT_MECHANIC in branch.mechanics
            and "public-quantity-mana" in branch.mechanics
            for branch in branches
        ):
            return ()
    modal_mechanic = (
        FIXED_NONREPEATING_MODAL_MECHANIC
        if nonrepeating
        else FIXED_CHOOSE_ONE_MODAL_MECHANIC
    )
    dependencies = {
        (
            FIXED_NONREPEATING_MODAL_CAPABILITY
            if nonrepeating
            else FIXED_CHOOSE_ONE_MODAL_CAPABILITY
        )
    }
    if nonrepeating:
        try:
            has_cast_x = any(cast_x_runtime_dependencies(branch.effects) for branch in branches)
        except (TypeError, ValueError):
            return ()
        if has_cast_x:
            if not commander_cast_x_draw_mill_matches(target_schema):
                return ()
            dependencies.add(COMMANDER_CAST_X_DRAW_MILL_CAPABILITY)
    if capability := optional_trigger_mode_capability(target_schema):
        dependencies.add(capability)
    if has_distinct_turn_trigger_modes(target_schema):
        dependencies.add(DISTINCT_TURN_TRIGGER_MODES_CAPABILITY)

    from .fixed_resolution_characteristic_shapes import (
        fixed_attached_stat_node_capabilities, is_equipped_stat_mode_effect,
    )

    from .greatest_power_life import greatest_power_life_node_capabilities, uses_greatest_power_life_effect

    if capability := conditional_cast_mode_capability(target_schema):
        dependencies.add(capability)
    represented_mechanics = {modal_mechanic}
    for branch in branches:
        resolver = capability_dependencies_for_node
        from .modal_zone_choices import uses_modal_zone_choice, modal_zone_dependencies
        if any("empower_jace" in effect for effect in branch.effects):
            from .token_creation_reflexive import draw_empower_jace_capabilities

            if (not nonrepeating or len(branches) != 3 or branch is not branches[0]
                    or (target_schema["min_modes"], target_schema["max_modes"]) != (1, 1)):
                return ()
            resolver = draw_empower_jace_capabilities
        elif uses_modal_zone_choice(branch.effects):
            resolver = modal_zone_dependencies
        elif any(is_equipped_stat_mode_effect(effect) for effect in branch.effects):
            if target_schema.get("max_modes", 1) != 1:
                return ()
            resolver = fixed_attached_stat_node_capabilities
        elif any(uses_greatest_power_life_effect(effect) for effect in branch.effects):
            resolver = greatest_power_life_node_capabilities
        branch_dependencies = resolver(
            effects=branch.effects,
            target_schema=branch.target_schema,
            mechanic_ids=branch.mechanics,
        )
        if not branch_dependencies or (
            set(branch.mechanics)
            - set(capability_covered_mechanics(branch_dependencies))
        ):
            return ()
        dependencies.update(branch_dependencies)
        represented_mechanics.update(branch.mechanics)
    outer_mechanics = set(mechanic_values) - represented_mechanics
    for mechanic in outer_mechanics:
        if mechanic == "cr-603-handling-triggered-abilities":
            dependencies.add("trigger.placement.apnap")
            continue
        required = MECHANIC_CAPABILITY_DEPENDENCIES.get(mechanic)
        if not required:
            return ()
        dependencies.update(required)
    return tuple(sorted(dependencies))
