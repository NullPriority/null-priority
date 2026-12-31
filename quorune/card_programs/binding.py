from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from copy import deepcopy
from dataclasses import dataclass, field
import hashlib
import marshal
from typing import Any, Mapping

from ..semantic_runtime import (
    SemanticHandlerRegistry,
    default_semantic_handler_registry,
    runtime_component_inventory,
    runtime_component_registry_fingerprint,
)
from ..util import stable_json
from .runtime_requirements import (
    exact_choice_handler_type, needs_live_choice_binding, program_dynamic_runtime_requirements,
)
from ..rules.closed_effect_program_shapes import (
    needs_live_resolution_binding, validate_direct_resolution_handler,
)
from ..semantic_runtime.effect_handlers import effect_descriptor_capability_dependencies
from ..semantic_runtime.activated_abilities import (
    is_structural_activated_ability_catalog_program,
    activated_abilities_from_descriptors,
)


@dataclass(slots=True)
class _DeckComponentInventory:
    handlers: dict[str, dict[str, Any]] | None = None
    fingerprint: str | None = None
    semantic_handler_fingerprint: tuple[SemanticHandlerRegistry, str] | None = None
    execution_bindings: dict[tuple[bytes, str, str | None, str, SemanticHandlerRegistry], dict[str, Any]] = field(
        default_factory=dict,
    )


_DECK_COMPONENT_INVENTORY: ContextVar[_DeckComponentInventory | None] = ContextVar(
    "deck_component_inventory", default=None,
)


@contextmanager
def deck_component_binding_snapshot():
    """Reuse runtime inventory evidence within one synchronous validation scope."""

    token = _DECK_COMPONENT_INVENTORY.set(_DeckComponentInventory())
    try:
        yield
    finally:
        _DECK_COMPONENT_INVENTORY.reset(token)


def _binding_component_handlers(snapshot):
    if snapshot is not None and snapshot.handlers is not None:
        return snapshot.handlers
    handlers = {row["handler_id"]: row for row in runtime_component_inventory()}
    if snapshot is not None:
        snapshot.handlers = handlers
    return handlers


def _binding_component_fingerprint(snapshot, component_handlers):
    if snapshot is not None and snapshot.fingerprint is not None:
        return snapshot.fingerprint
    fingerprint = runtime_component_registry_fingerprint(inventory=component_handlers.values())
    if snapshot is not None:
        snapshot.fingerprint = fingerprint
    return fingerprint


def _binding_semantic_handler_fingerprint(snapshot, registry):
    if (
        snapshot is None
        or type(registry) is not SemanticHandlerRegistry
        or not registry._frozen
    ):
        return registry.fingerprint
    cached = snapshot.semantic_handler_fingerprint
    if cached is None or cached[0] is not registry:
        cached = (registry, registry.fingerprint)
        snapshot.semantic_handler_fingerprint = cached
    return cached[1]


def _hash(value: Any) -> str:
    return hashlib.sha256(stable_json(value).encode("utf-8")).hexdigest()


def _semantic_program_requirements(program):
    from ..rules.announced_mana_value_target import (
        DISTINCT_GRAVEYARD_MANA_VALUE_CAPABILITY, announced_mana_value_capability,
        has_announced_mana_value_limit, has_distinct_own_graveyard_mana_value_limit,
        has_energy_reanimation_target, project_announced_target_program, uses_distinct_graveyard_reanimation,
    )
    from ..rules.announced_graveyard_animation import (
        CAPABILITY as ANNOUNCED_ANIMATION, has_announced_graveyard_animation_target,
        uses_announced_graveyard_animation,
    )
    from ..rules.effect_shape_walkers import nested_effects

    if (not has_announced_graveyard_animation_target(program.target_schema)
            and (ANNOUNCED_ANIMATION in program.capability_dependencies
                 or any(uses_announced_graveyard_animation(effect)
                        for effect in nested_effects((program.effects, program.handlers))))):
        return {ANNOUNCED_ANIMATION}, {"runtime_announced_graveyard_animation:missing_exact_target_group"}

    if (
        any(uses_distinct_graveyard_reanimation(effect) for effect in nested_effects((program.effects, program.handlers, program.target_schema)))
        and not has_distinct_own_graveyard_mana_value_limit(program.target_schema or {})
    ):
        return {DISTINCT_GRAVEYARD_MANA_VALUE_CAPABILITY}, {"runtime_distinct_reanimation:missing_announced_target_group"}

    from ..rules.entry_x_graveyard_target import (
        ENTRY_X_GRAVEYARD_REQUIREMENTS, has_entry_x_target_limit, project_entry_x_graveyard_target_program,
    )

    from ..rules.kicked_artifact_entry import (
        KICKED_ARTIFACT_ENTRY_REQUIREMENTS, has_kicked_artifact_entry_limit, project_kicked_artifact_entry_program,
    )

    from ..rules.entry_x_support import (
        ENTRY_X_SUPPORT_REQUIREMENTS, has_entry_x_support, project_entry_x_support_program,
    )

    from ..rules.announced_energy_reanimation import CAPABILITY as ENERGY_REANIMATION_CAPABILITY, has_energy_reanimation_price

    if has_energy_reanimation_price(program.cost_schema) and not has_energy_reanimation_target(program.target_schema):
        return {ENERGY_REANIMATION_CAPABILITY}, {"runtime_announced_energy_reanimation:invalid:missing exact target"}
    if has_kicked_artifact_entry_limit(program.target_schema):
        try:
            projected, capabilities = project_kicked_artifact_entry_program(program)
        except (TypeError, ValueError, KeyError) as exc:
            return set(KICKED_ARTIFACT_ENTRY_REQUIREMENTS), {f"runtime_kicked_artifact_entry:invalid:{exc}"}
        required, blockers = program_dynamic_runtime_requirements(projected)
        return required.union(capabilities), blockers
    if has_entry_x_support(program.target_schema):
        capabilities = ENTRY_X_SUPPORT_REQUIREMENTS
        project = project_entry_x_support_program
        label = "entry_x_support_target"
    elif has_entry_x_target_limit(program.target_schema):
        capabilities = ENTRY_X_GRAVEYARD_REQUIREMENTS
        project = project_entry_x_graveyard_target_program
        label = "entry_x_mana_value_target"
    elif has_announced_mana_value_limit(program.target_schema):
        capabilities = (announced_mana_value_capability(program.target_schema),)
        project = project_announced_target_program
        label = "announced_mana_value_target"
    else:
        return program_dynamic_runtime_requirements(program)
    try:
        projected = project(program)
    except (TypeError, ValueError, KeyError) as exc:
        return set(capabilities), {f"runtime_{label}:invalid:{exc}"}
    required, blockers = program_dynamic_runtime_requirements(projected)
    required.update(capabilities)
    return required, blockers


def _add_program_specific_dependencies(program, required, blockers):
    from ..activation_x import announced_artifact_tap_dependencies, source_discard_activation_x_program_dependencies
    try:
        required.update(announced_artifact_tap_dependencies(program))
    except (ValueError, TypeError, KeyError) as exc:
        blockers.add(f"runtime_announced_artifact_tap:invalid:{exc}")
    from ..semantic_runtime.combat_triggers_06_runtime import attached_goad_trigger_dependencies
    try:
        required.update(attached_goad_trigger_dependencies(program))
    except (TypeError, ValueError, KeyError) as exc:
        blockers.add(f"runtime_attached_goad_trigger:invalid:{exc}")
    from ..rules.reanimation_counter_allocation import program_dependencies as counter_allocation_dependencies
    from ..rules.target_library_inspection import target_library_order_program_dependencies
    from ..rules.linked_vehicle_token import program_dependencies as linked_vehicle_token_dependencies

    from ..rules.vehicle_damage_land_play import program_dependencies as vehicle_damage_access_dependencies
    from ..rules.voyage_exile import program_dependencies as voyage_exile_dependencies

    from ..rules.creature_control_draw_wipe import program_dependencies as creature_draw_wipe_dependencies
    from ..rules.optional_whole_hand_redraw import table_damage_redraw_program_dependencies

    from ..rules.attack_token_count_damage import program_dependencies as attack_token_damage_dependencies

    from ..rules.upkeep_other_subtype import program_dependencies as upkeep_subtype_dependencies

    from ..rules.target_artifact_animation import program_dependencies as artifact_animation_dependencies

    from ..rules.vehicle_dwarf_equipment import program_dependencies as vehicle_dwarf_equipment_dependencies
    from ..rules.source_power_legendary_search import source_power_legendary_search_dependencies
    from ..rules.bounded_hand_cast import counter_artifact_hand_cast_runtime_dependencies
    from ..rules.departing_attacking_token import departing_attacking_token_dependencies
    from ..rules.first_combat_outcomes import first_combat_outcome_dependencies
    from ..rules.first_tap_untap import first_tap_untap_dependencies
    from ..rules.opposing_token_copy import opposing_token_copy_dependencies
    from ..rules.sacrifice_source_power import sacrifice_source_power_dependencies
    from ..semantic_runtime.battlefield_cascade_grants import first_controller_cast_cascade_dependencies
    from ..rules.attachment_reassignment import attachment_reassignment_runtime_dependencies
    from ..rules.combat_recipient_goad import combat_recipient_goad_runtime_dependencies
    from ..rules.countered_death_land import countered_death_land_runtime_dependencies
    from ..rules.current_base_power_counters import current_base_power_runtime_dependencies
    from ..rules.relative_exile_protection import relative_exile_protection_runtime_dependencies
    from ..rules.death_toughness_return import death_toughness_runtime_dependencies
    from ..rules.multikicker_entry_return import dependencies as entry_return_dependencies
    from ..rules.lesser_mana_value_death_return import runtime_dependencies as lesser_death_mana_dependencies
    from ..rules.exile_distributed_copy import runtime_dependencies as exile_distributed_copy_runtime_dependencies
    from ..rules.life_gained_target_reanimation import life_gained_reanimation_runtime_dependencies
    from ..rules.combat_departure import dependencies as combat_departure_dependencies
    from ..rules.depleted_pilot_tokens import program_dependencies as depleted_pilot_dependencies
    from ..rules.paid_vehicle_equipment_search import program_dependencies as paid_equipment_search_dependencies
    from ..rules.equipment_search_attachment import program_dependencies as equipment_search_attachment_dependencies
    from ..rules.replacing_linked_exile import program_dependencies as replacing_linked_exile_dependencies
    from ..rules.linked_power_toughness_exile import program_dependencies as linked_characteristic_exile_dependencies
    from ..rules.linked_entry_vehicle_copy import program_dependencies as linked_entry_vehicle_copy_dependencies

    from ..rules.communicator_attack import program_dependencies as communicator_attack_dependencies
    try:
        required.update(communicator_attack_dependencies(program))
    except (KeyError, TypeError, ValueError) as exc:
        blockers.add(f"runtime_communicator_attack:invalid:{exc}")

    for resolver in (vehicle_damage_access_dependencies, voyage_exile_dependencies, creature_draw_wipe_dependencies,
                     table_damage_redraw_program_dependencies,
                     attack_token_damage_dependencies, upkeep_subtype_dependencies, artifact_animation_dependencies,
                     vehicle_dwarf_equipment_dependencies, counter_artifact_hand_cast_runtime_dependencies,
                     source_power_legendary_search_dependencies,
                     entry_return_dependencies,
                     death_toughness_runtime_dependencies, lesser_death_mana_dependencies, exile_distributed_copy_runtime_dependencies,
                     departing_attacking_token_dependencies, first_combat_outcome_dependencies,
                     first_tap_untap_dependencies, opposing_token_copy_dependencies,
                     sacrifice_source_power_dependencies, first_controller_cast_cascade_dependencies,
                     attachment_reassignment_runtime_dependencies, combat_recipient_goad_runtime_dependencies,
                     countered_death_land_runtime_dependencies,
                     current_base_power_runtime_dependencies, relative_exile_protection_runtime_dependencies,
                     life_gained_reanimation_runtime_dependencies, depleted_pilot_dependencies,
                     combat_departure_dependencies,
                     paid_equipment_search_dependencies, replacing_linked_exile_dependencies,
                     equipment_search_attachment_dependencies,
                     linked_characteristic_exile_dependencies, linked_entry_vehicle_copy_dependencies):
        try:
            required.update(resolver(program))
        except (TypeError, ValueError) as exc:
            blockers.add(f"runtime_exile_occurrence:invalid:{exc}")
    try:
        required.update(linked_vehicle_token_dependencies(program))
    except (TypeError, ValueError) as exc:
        blockers.add(f"runtime_linked_vehicle_token:invalid:{exc}")

    try:
        required.update(target_library_order_program_dependencies(program))
    except (TypeError, ValueError, KeyError) as exc:
        blockers.add(f"runtime_target_library_order:invalid:{exc}")
    try:
        required.update(counter_allocation_dependencies(program))
    except (TypeError, ValueError) as exc:
        blockers.add(f"runtime_reanimation_counter_allocation:invalid:{exc}")
    try:required.update(source_discard_activation_x_program_dependencies(program))
    except (TypeError,ValueError) as exc:blockers.add(f'runtime_hand_activation_x:invalid:{exc}')
    from ..semantic_runtime.activated_abilities import hybrid_announced_x_program_dependencies

    try:
        required.update(hybrid_announced_x_program_dependencies(program))
    except (TypeError, ValueError, KeyError) as exc:
        blockers.add(f"runtime_hybrid_activation_x:invalid:{exc}")
    from ..colored_hand_reveal_model import variable_colored_reveal_program_dependencies
    try:
        required.update(variable_colored_reveal_program_dependencies(program))
    except (TypeError, ValueError) as exc:
        blockers.add(f"runtime_variable_colored_reveal:invalid:{exc}")
    from ..rules.cast_x_zone_searches import cast_x_zone_search_program_dependencies
    try:
        required.update(cast_x_zone_search_program_dependencies(program))
    except (TypeError, ValueError, KeyError) as exc:
        blockers.add(f"runtime_cast_x_zone_search:invalid:{exc}")
    if getattr(program, "trigger_limit", None) is not None:
        from ..rules.trigger_limits import validate_program_trigger_limit,trigger_limit_capabilities
        try:
            required.update(trigger_limit_capabilities(program.trigger_limit))
            validate_program_trigger_limit(program)
        except (TypeError, ValueError) as exc:
            blockers.add(f"runtime_trigger_limit:invalid:{exc}")


def _spacecraft_anthem_requirements(program):
    """Infer the whole live Spacecraft query independently of declared coverage."""
    from ..object_predicate import ObjectQuerySpec
    from ..replacement.immutable import FrozenMap

    capability = "static.anthem.spacecraft_creatures_plus_three"
    matches = [
        handler for handler in program.handlers
        if handler.get("handler_id") == "continuous.anthem.fixed-query.v2"
        and "spacecraft" in handler["condition"]["predicate"].get("subtypes_all", ())
    ]
    if not matches and capability not in program.capability_dependencies:
        return ()
    expected = {
        "target_controller": "source_controller",
        "predicate": ObjectQuerySpec(zones=("battlefield",), types_all=("creature",),
                                     subtypes_all=("spacecraft",)).to_dict(),
        "exclude_source": False,
    }
    if (len(matches) != 1 or len(program.handlers) != 1 or program.active_zone != "battlefield"
            or program.effects or program.cost_schema is not None or program.target_schema is not None
            or FrozenMap(matches[0]["condition"]) != FrozenMap(expected)
            or matches[0]["modifier"] != {"power": 3, "toughness": 3}):
        raise ValueError("Spacecraft anthem requires its original active controller, query and modifier")
    return capability, "continuous.power_toughness.fixed_anthem"


def _attack_evasion_choice_descriptor():
    from ..semantic_choices.defaults import default_semantic_choice_registry
    from ..semantic_choices.payment_handlers import _build_optional_fixed_effect_handler
    from ..semantic_choices.payments import FixedEffectOptionalPaymentHandler

    from ..semantic_choices.registry import SemanticChoiceRegistry

    expected = _build_optional_fixed_effect_handler(FixedEffectOptionalPaymentHandler)

    choices = default_semantic_choice_registry()
    if type(choices) is not SemanticChoiceRegistry:
        raise ValueError("Expected the semantic choice registry")
    return choices.describe_exact_choice(expected)


def _bind_program_effects(
    program: Any,
    semantic_handlers: Any,
    required: set[str],
    blockers: set[str],
) -> tuple[list[dict[str, Any]], set[str]]:
    from ..named_search_model import BASIC_OR_NAMED_CAPABILITY, BASIC_OR_NAMED_SELECTION_VERSION
    from ..rules.named_searches import basic_or_named_program_dependencies

    semantic_identities: list[dict[str, Any]] = []
    unregistered_operations: set[str] = set()
    try:
        required.update(_spacecraft_anthem_requirements(program))
    except (ValueError, TypeError, KeyError) as exc:
        blockers.add(f"runtime_spacecraft_anthem:invalid:{exc}")
    from ..rules.linked_exile_characteristics import modifier_requirements

    try:
        required.update(modifier_requirements(program))
    except (AttributeError, KeyError, TypeError, ValueError) as exc:
        blockers.add(f"runtime_linked_modifier:invalid:{exc}")
    from ..rules.node_capability_shapes import blocker_shrink_requirements
    try:
        required.update(blocker_shrink_requirements(program))
    except (ValueError, TypeError, KeyError) as exc:
        blockers.add(f"runtime_blocker_shrink:invalid:{exc}")
    if BASIC_OR_NAMED_CAPABILITY in program.capability_dependencies:
        try:
            required.update(basic_or_named_program_dependencies(program))
        except (ValueError, TypeError, KeyError) as exc:
            blockers.add(f"runtime_named_zone_search:invalid:{exc}")
    for effect in program.effects:
        operation = str(effect.get("op") or "")
        if operation == 'inspect_target_library':
            from ..rules.target_library_inspection import target_library_inspection_instruction_capabilities
            try:required.update(target_library_inspection_instruction_capabilities(effect))
            except (ValueError, TypeError, KeyError) as exc:blockers.add(f'runtime_target_library_inspection:invalid:{exc}')
        if operation == "search" and effect.get("schema_version") == BASIC_OR_NAMED_SELECTION_VERSION:
            blockers.add("runtime_named_zone_search:selection_requires_resolving_trigger")
        if operation == 'search_named_library_or_graveyard' or operation == 'search' and effect.get('schema_version') == 6:
            from ..rules.named_searches import named_zone_search_instruction_capabilities
            try:
                required.update(named_zone_search_instruction_capabilities(effect))
            except (ValueError, TypeError, KeyError) as exc:
                blockers.add(f'runtime_named_zone_search:invalid:{exc}')
        if operation == 'linked_exile_return' and effect.get('spec',{}).get('timing') == 'source_departure':
            from ..linked_exile_return_model import CONDITIONAL_EXILE_CAPABILITY
            required.add(CONDITIONAL_EXILE_CAPABILITY)
        descriptor = semantic_handlers.describe(operation)
        if choice_type := exact_choice_handler_type(effect, instructions=program.effects):
            from ..semantic_choices.defaults import default_semantic_choice_registry
            from ..semantic_choices.registry import SemanticChoiceRegistry

            try:
                choices = default_semantic_choice_registry()
                if descriptor is not None or type(choices) is not SemanticChoiceRegistry:
                    raise ValueError("Expected an unshadowed semantic choice")
                descriptor = choices.describe_exact_choice(choice_type())
            except (AttributeError, KeyError, TypeError, ValueError) as exc:
                blockers.add(f"runtime_choice_owner:{operation}:{exc}")
                continue
        elif operation == "offer_optional_mana_payment" and needs_live_choice_binding(effect):
            try:
                if descriptor is not None:
                    raise ValueError("Attack payment cannot bypass its choice owner")
                descriptor = _attack_evasion_choice_descriptor()
            except (AttributeError, KeyError, TypeError, ValueError) as exc:
                blockers.add(f"runtime_attack_evasion:choice:{exc}")
                continue
        if operation == "cast_paid_attack_graveyard_spell":
            from ..semantic_choices.defaults import default_semantic_choice_registry
            from ..semantic_choices.registry import describe_choice_passthrough
            from ..semantic_choices.targeted_graveyard_cast import PaidRelativeGraveyardCastChoiceHandler

            try:
                owner = default_semantic_choice_registry().handler_for_operation(operation)
                if (descriptor is not None or type(owner) is not PaidRelativeGraveyardCastChoiceHandler
                        or owner != PaidRelativeGraveyardCastChoiceHandler() or type(owner.schema_version) is not int
                        or not callable(owner.prepare) or not callable(owner.complete)):
                    raise ValueError("Expected the paid attack choice owner")
                descriptor = describe_choice_passthrough(owner)
            except (AttributeError, KeyError, TypeError, ValueError) as exc:
                blockers.add(f"runtime_paid_attack_cast:choice:{exc}")
        if descriptor is None and operation == "choose_linked_graveyard_exile":
            from ..rules.linked_graveyard_combat import registered_choice
            from ..semantic_choices.registry import describe_choice_passthrough

            try:
                descriptor = describe_choice_passthrough(registered_choice())
            except (AttributeError, KeyError, TypeError, ValueError) as exc:
                blockers.add(f"runtime_linked_graveyard_station:choice:{exc}")
        if needs_live_resolution_binding(operation):
            from ..semantic_choices.defaults import default_semantic_choice_registry

            try:
                validate_direct_resolution_handler(
                    operation, descriptor, choice_registry=default_semantic_choice_registry,
                )
            except (KeyError, TypeError, ValueError) as exc:
                blockers.add(f"runtime_direct_resolution:invalid:{exc}")
        if operation == "fixed_self_counter_keyword_action" and effect.get("action") in {"fading", "vanishing_upkeep", "vanishing_sacrifice"}:
            from ..rules.node_capability_shapes import fixed_self_counter_keyword_action_node_capabilities
            variant = fixed_self_counter_keyword_action_node_capabilities(
                effects=(effect,), target_schema=program.target_schema,
                mechanic_ids=program.coverage,
            )
            if not variant:
                blockers.add("runtime_effect:invalid_fading_action" if effect.get("action") == "fading" else "runtime_effect:invalid_vanishing_action")
            required.update(variant)
        if descriptor is None:
            unregistered_operations.add(operation)
            continue
        semantic_identities.append(descriptor)
        required.update(effect_descriptor_capability_dependencies(effect, descriptor))
    return semantic_identities, unregistered_operations


def _bind_program_handlers(
    program: Any,
    component_handlers: Mapping[str, dict[str, Any]],
    capability_registry: Any,
    snapshot: _DeckComponentInventory | None,
    required: set[str],
    blockers: set[str],
) -> list[dict[str, Any]]:
    component_identities: list[dict[str, Any]] = []
    for descriptor in program.handlers:
        handler_id = str(descriptor.get("handler_id") or "")
        registered = component_handlers.get(handler_id)
        if registered is None and capability_registry is not None:
            from ..bestow import VARIABLE_BESTOW_CAPABILITY_ID, VARIABLE_BESTOW_HANDLER_ID
            if handler_id == VARIABLE_BESTOW_HANDLER_ID and capability_registry.capability(VARIABLE_BESTOW_CAPABILITY_ID) is not None:
                from ..semantic_runtime.bestow import bestow_registry_for_capabilities
                registered = bestow_registry_for_capabilities(capability_registry).describe(handler_id)
            from ..rules.cast_activation_life_prohibition import (
                CAST_ACTIVATE_LIFE_PROHIBITION_CAPABILITY,
                CAST_ACTIVATE_LIFE_PROHIBITION_HANDLER,
                CastActivateLifeProhibitionHandler,
            )
            if (
                registered is None
                and handler_id == CAST_ACTIVATE_LIFE_PROHIBITION_HANDLER
                and capability_registry.capability(CAST_ACTIVATE_LIFE_PROHIBITION_CAPABILITY) is not None
            ):
                registered = CastActivateLifeProhibitionHandler().describe()
        if registered is None:
            # SemanticProgram construction already rejects this. Retain the
            # fail-closed blocker for callers binding untrusted objects.
            blockers.add(f"runtime_handler:unregistered:{handler_id}")
            continue
        component_identities.append(deepcopy(registered) if snapshot is not None else registered)
        from ..rules.keyword_runtime_requirements import registered_component_capabilities
        try:required.update(registered_component_capabilities(descriptor,registered))
        except (ValueError,TypeError) as exc:blockers.add(f'runtime_handler:invalid:{handler_id}:{exc}')
        if handler_id == 'activation.catalog.pinned.v1' and not is_structural_activated_ability_catalog_program(program) and descriptor.get('ability',{}).get('power_up') is not None:
            from ..power_up_model import POWER_UP_CAPABILITY
            required.add(POWER_UP_CAPABILITY)
        if handler_id == 'activation.catalog.pinned.v1' and not is_structural_activated_ability_catalog_program(program) and descriptor.get('ability',{}).get('announced_x_symbols') is not None:
            from ..activation_x import (
                CONTROLLED_LAND_RETURN_X_COST, DESERT_COPY_COST, activation_x_capabilities, announced_artifact_tap_dependencies,
            )
            from ..rules.cycling_activation_x import variable_cycling_payment_program_dependencies
            from ..rules.announced_artifact_copy import paid_graveyard_copy_program_dependencies
            from ..rules import paid_x_combination_mana

            ability = descriptor["ability"]
            if ability.get("dynamic_mana_output") == paid_x_combination_mana.OUTPUT:
                required.add(paid_x_combination_mana.CAPABILITY)
            try:
                scoped = (announced_artifact_tap_dependencies(program)
                          or variable_cycling_payment_program_dependencies(program)
                          or paid_graveyard_copy_program_dependencies(program))
            except (ValueError, TypeError, KeyError) as exc:
                blockers.add(f"runtime_variable_cycling:invalid:{exc}")
                scoped = ()
            required.update(scoped or activation_x_capabilities(
                symbols=ability["announced_x_symbols"],
                sacrifice_source=ability.get("sacrifice_source", False),
                discard_cards=bool(ability.get("choices")) and not ability.get("mana_cost_options")
                and ability.get("cost_text") not in (CONTROLLED_LAND_RETURN_X_COST, DESERT_COPY_COST),
                discard_source=ability.get("discard_source", False),
            ))
        if descriptor.get("schema_version") != registered["schema_version"]:
            blockers.add(f"runtime_handler:schema_mismatch:{handler_id}")
        if descriptor.get("event") != registered["event"]:
            blockers.add(f"runtime_handler:event_mismatch:{handler_id}")
    return component_identities


def bind_semantic_program_runtime(
    program: Any,
    *,
    capability_registry: Any,
    profile: str,
) -> dict[str, Any]:
    """Bind one ability to exact registered handlers and capability closure."""

    semantic_handlers = default_semantic_handler_registry()
    snapshot = _DECK_COMPONENT_INVENTORY.get()
    component_handlers = _binding_component_handlers(snapshot)
    required, blockers = _semantic_program_requirements(program)
    from ..day_night_model import day_night_toggle_profile_blocker
    from ..rules.temporary_cast_timing import validate_chosen_type_activation

    try:
        validate_chosen_type_activation(program)
    except (AttributeError, KeyError, TypeError, ValueError) as exc:
        blockers.add(f"runtime_chosen_type_timing:invalid:{exc}")

    # Use the independent shape-derived minimum, never the caller's declarations.
    if blocker := day_night_toggle_profile_blocker(program.event, required, profile):
        blockers.add(blocker)
    if profile != "commander_review":
        from ..rules.target_player_sequences import comparison_profile_blocker

        template = (getattr(program, "provenance", None) or {}).get("template_id")
        if blocker := comparison_profile_blocker(program.target_schema, profile, template=template):
            blockers.add(blocker)
        from ..rules.reflexive_payment_shapes import attack_count_evasion_profile_blocker
        from ..rules.temporary_cast_timing import chosen_type_timing_profile_blocker
        from ..targeted_graveyard_cast_model import paid_relative_cast_profile_blocker

        # Recompute from the instruction even if declarations or provenance were stripped.
        for check in (chosen_type_timing_profile_blocker, paid_relative_cast_profile_blocker,
                      attack_count_evasion_profile_blocker):
            if blocker := check(program.effects, profile):
                blockers.add(blocker)
    _add_program_specific_dependencies(program, required, blockers)
    from ..rules.recruit import recruit_program_dependencies
    try:
        required.update(recruit_program_dependencies(program))
    except ValueError as exc:
        blockers.add(f"runtime_recruit:invalid:{exc}")
    semantic_identities, unregistered_operations = _bind_program_effects(
        program, semantic_handlers, required, blockers,
    )
    component_identities = _bind_program_handlers(
        program, component_handlers, capability_registry, snapshot, required, blockers,
    )
    declared = set(program.capability_dependencies)
    from ..rules.linked_graveyard_combat import legacy_owners
    for owner in legacy_owners(capability_registry, required | declared):
        blockers.add(f"runtime_linked_graveyard_station:legacy:{owner}")
    for dependency in sorted(required - declared):
        blockers.add(f"capability:undeclared_runtime_dependency:{dependency}")
    structural_catalog = is_structural_activated_ability_catalog_program(program)
    if structural_catalog:
        try:
            activated_abilities_from_descriptors(program.handlers)
        except (TypeError, ValueError) as exc:
            blockers.add(f"runtime_handler:invalid_catalog:{exc}")
    closure = program.capability_closure
    current_closure: Mapping[str, Any] | None = None
    if declared:
        current_closure = capability_registry.closure(
            declared, profile=profile
        ).to_dict()
        if closure != current_closure:
            blockers.add("capability:closure_binding_mismatch")
        if current_closure.get("trusted") is not True:
            blockers.add("capability:closure_untrusted")
    elif closure is not None:
        blockers.add("capability:unexpected_closure")
    compatibility = (
        closure is None
        and not declared
        and program.trust_level in {"trusted", "intentionally_ignored"}
        and program.provenance.get("review_status") == "reviewed"
        and bool(program.tests)
    )
    if required and compatibility:
        blockers.add("capability:legacy_runtime_dependencies_unbound")
    result = {
        "ability_id": program.ability_id,
        "semantic_key": program.key,
        "profile": profile,
        "capability_registry_fingerprint": capability_registry.fingerprint,
        "capability_evidence_fingerprint": (
            capability_registry.evidence_fingerprint
        ),
        "semantic_handler_registry_fingerprint": _binding_semantic_handler_fingerprint(
            snapshot, semantic_handlers,
        ),
        "runtime_component_registry_fingerprint": (
            _binding_component_fingerprint(snapshot, component_handlers)
        ),
        "declared_capabilities": sorted(declared),
        "required_registered_capabilities": sorted(required),
        "semantic_handlers": sorted(
            semantic_identities, key=lambda row: row["handler_id"]
        ),
        "runtime_components": sorted(
            component_identities, key=lambda row: row["handler_id"]
        ),
        "unregistered_legacy_operations": sorted(
            value for value in unregistered_operations if value
        ),
        "capability_closure": (
            dict(current_closure) if current_closure is not None else None
        ),
        "compatibility_path": compatibility,
        "blockers": sorted(blockers),
        "strict": not blockers and (closure is not None or structural_catalog),
    }
    result["fingerprint"] = _hash(result)
    return result


def bind_card_program_runtime(
    card_program: Any,
    *,
    capability_registry: Any,
    profile: str,
) -> dict[str, Any]:
    from ..rules.temporary_ability_grant import (
        validate_life_loss_self_death_grant_child, validate_temporary_combat_draw_unblockable_child,
        validate_power_bounded_combat_draw_child, validate_indestructible_damage_counter_child,
    )
    from ..rules.equipped_planeswalker import validate_equipped_planeswalker_child
    from ..rules.token_creation_reflexive import validate_empower_jace_children
    from ..rules.untap_tap_damage_grant import validate_untap_tap_damage_child
    from ..rules.granted_death_treasure import validate_granted_death_treasure_child
    from ..rules.grantor_damage_redirection import validate_grantor_redirect_grant_child
    from ..rules.target_graveyard_flashback import validate_attached_flashback_trigger

    ability_bindings = [
        bind_semantic_program_runtime(
            ability,
            capability_registry=capability_registry,
            profile=profile,
        )
        for ability in card_program.abilities
    ]
    blockers = {
        f"ability:{binding['ability_id']}:{blocker}"
        for binding in ability_bindings
        for blocker in binding["blockers"]
    }
    from ..rules.communicator_attack import pair_blockers as communicator_pair_blockers
    blockers.update(communicator_pair_blockers(card_program.abilities))
    from ..rules.eminence_event_sources import pair_blockers as eminence_pair_blockers
    blockers.update(eminence_pair_blockers(card_program.abilities))
    from ..rules.nonhuman_undying_anthem import nonhuman_undying_anthem_linkage_blockers
    blockers.update(nonhuman_undying_anthem_linkage_blockers(card_program.abilities))
    from ..rules.linked_death_upkeep import linked_graveyard_combat_pair_blockers
    from ..rules.linked_death_cast import pair_blockers as linked_death_cast_blockers

    blockers.update(linked_death_cast_blockers(card_program.abilities))
    blockers.update(linked_graveyard_combat_pair_blockers(card_program.abilities))
    from ..rules.linked_exile_characteristics import validate_modifier_pair

    try:
        validate_modifier_pair(card_program.abilities)
    except (AttributeError, KeyError, TypeError, ValueError) as exc:
        blockers.add(f"runtime_linked_modifier:invalid:{exc}")
    from ..rules.linked_graveyard_combat import pair_blockers as station_graveyard_blockers
    blockers.update(station_graveyard_blockers(card_program.abilities))
    from ..rules.linked_entry_vehicle_copy import pair_blockers as linked_vehicle_copy_pair_blockers
    from ..rules.temporary_cast_timing import chosen_type_pair_blockers

    blockers.update(linked_vehicle_copy_pair_blockers(card_program.abilities))
    blockers.update(chosen_type_pair_blockers(card_program.abilities))
    from ..rules.temporary_land_forms import validate_child as validate_land_form_child
    from ..rules.node_capability_shapes import validate_blocker_shrink_child
    from ..rules.p2_sa_04 import validate_entry_control_child

    abilities_by_key = {ability.key: ability for ability in card_program.abilities}
    for ability in card_program.abilities:
        for validator, label in (
            (validate_empower_jace_children, "empower_jace_children"),
            (validate_attached_flashback_trigger, "attached_flashback_trigger"),
            (validate_land_form_child, "land_form_child"),
            (validate_blocker_shrink_child, "blocker_shrink_child"),
            (validate_entry_control_child, "entry_control_child"),
            (validate_indestructible_damage_counter_child, "indestructible_damage_counter_child"),
        ):
            try:
                validator(ability, abilities_by_key.get)
            except (TypeError, ValueError, KeyError) as exc:
                blockers.add(f"ability:{ability.ability_id}:runtime_{label}:invalid:{exc}")
        try:
            validate_grantor_redirect_grant_child(ability, abilities_by_key.get)
        except (TypeError, ValueError, KeyError) as exc:
            blockers.add(f"ability:{ability.ability_id}:runtime_grantor_redirect_child:invalid:{exc}")
        try:
            validate_temporary_combat_draw_unblockable_child(ability, abilities_by_key.get)
        except (TypeError, ValueError, KeyError) as exc:
            blockers.add(f"ability:{ability.ability_id}:runtime_temporary_combat_draw_child:invalid:{exc}")
        try:
            validate_power_bounded_combat_draw_child(ability, abilities_by_key.get)
        except (TypeError, ValueError, KeyError) as exc:
            blockers.add(f"ability:{ability.ability_id}:runtime_power_bounded_combat_draw_child:invalid:{exc}")
        from ..rules.crew_capability_shapes import validate_first_crew_draw_child

        try:
            validate_first_crew_draw_child(ability, abilities_by_key.get)
        except (TypeError, ValueError, KeyError) as exc:
            blockers.add(f"ability:{ability.ability_id}:runtime_first_crew_draw_child:invalid:{exc}")
        try:
            validate_untap_tap_damage_child(ability, abilities_by_key.get)
        except (TypeError, ValueError, KeyError) as exc:
            blockers.add(f"ability:{ability.ability_id}:runtime_untap_tap_damage_child:invalid:{exc}")
        try:
            validate_life_loss_self_death_grant_child(ability, abilities_by_key.get)
        except (TypeError, ValueError, KeyError) as exc:
            blockers.add(f"ability:{ability.ability_id}:runtime_temporary_self_death_child:invalid:{exc}")
        try:
            validate_granted_death_treasure_child(ability, abilities_by_key.get)
        except (TypeError, ValueError, KeyError) as exc:
            blockers.add(f"ability:{ability.ability_id}:runtime_granted_death_treasure_child:invalid:{exc}")
        try:
            validate_equipped_planeswalker_child(ability, abilities_by_key.get)
        except (TypeError, ValueError, KeyError) as exc:
            blockers.add(f"ability:{ability.ability_id}:runtime_equipped_planeswalker_child:invalid:{exc}")
    from ..rules.linked_color_cast_exile import validate_linked_color_cast_card_group
    from ..rules.hideaway_play import validate_hideaway_card_pair

    try:
        validate_hideaway_card_pair(card_program.abilities)
    except (TypeError, ValueError, KeyError) as exc:
        blockers.add(f"runtime_hideaway_card_pair:invalid:{exc}")

    try:
        validate_linked_color_cast_card_group(card_program.abilities)
    except (TypeError, ValueError, KeyError) as exc:
        blockers.add(f"runtime_linked_color_cast_group:invalid:{exc}")
    from ..rules.linked_hand_copy_cast import validate_linked_hand_copy_group
    from ..rules.linked_hand_mana import validate_linked_hand_mana_group

    try:
        validate_linked_hand_copy_group(card_program.abilities)
    except (TypeError, ValueError, KeyError) as exc:
        blockers.add(f"runtime_linked_hand_copy_group:invalid:{exc}")

    try:
        validate_linked_hand_mana_group(card_program.abilities)
    except (TypeError, ValueError, KeyError) as exc:
        blockers.add(f"runtime_linked_hand_mana_group:invalid:{exc}")
    from ..rules.linked_assimilation_chapters import validate_chapter_group

    try:
        validate_chapter_group(card_program.abilities)
    except (TypeError, ValueError, KeyError) as exc:
        blockers.add(f"runtime_linked_assimilation_group:invalid:{exc}")
    from ..rules.linked_graveyard_mana import validate_linked_graveyard_mana_group

    try:
        validate_linked_graveyard_mana_group(card_program.abilities)
    except (TypeError, ValueError, KeyError) as exc:
        blockers.add(f"runtime_linked_graveyard_mana_group:invalid:{exc}")
    from ..rules.behold_additional_cost import validate_linked_behold_card_group

    try:
        validate_linked_behold_card_group(card_program.abilities)
    except (TypeError, ValueError, KeyError) as exc:
        blockers.add(f"runtime_linked_behold_group:invalid:{exc}")
    basis = str(card_program.trust_closure.get("trust_basis") or "unresolved")
    if basis in {"provisional", "unresolved"}:
        blockers.add(f"trust_basis:{basis}")
    compatibility = card_program.trust_closure.get(
        "compatibility_provenance", []
    )
    if basis in {"legacy_reviewed", "mixed"} and not compatibility:
        blockers.add("compatibility_provenance:missing")
    return _runtime_binding_report(ability_bindings, basis, blockers, card_program, compatibility, profile)


def _runtime_binding_report(ability_bindings, basis, blockers, card_program, compatibility, profile):
    result = {
        "card_program_fingerprint": card_program.fingerprint,
        "oracle_id": card_program.oracle_id,
        "profile": profile,
        "trust_basis": basis,
        "ability_bindings": ability_bindings,
        "compatibility_provenance": compatibility,
        "blockers": sorted(blockers),
        "strict_capability_ready": (
            not blockers
            and basis == "capability_closed"
            and all(binding["strict"] for binding in ability_bindings)
        ),
        "compatible_ready": (
            basis
            in {
                "capability_closed",
                "legacy_reviewed",
                "mixed",
                "non_rules_governed",
            }
            and not any(
                blocker.startswith("trust_basis:")
                or blocker.startswith("runtime_linked_color_cast_group:")
                or blocker.startswith(("runtime_linked_hand_mana_group:", "runtime_linked_hand_copy_group:"))
                or blocker.startswith("runtime_linked_modifier:")
                or blocker.startswith("runtime_linked_graveyard_station:")
                or blocker.startswith("runtime_linked_graveyard_mana_group:")
                or blocker == "compatibility_provenance:missing"
                for blocker in blockers
            )
        ),
    }
    result["fingerprint"] = _hash(result)
    return result


def _execution_runtime_binding(program, capability_registry, profile):
    from ..rules.capabilities import CapabilityRegistry
    from ..semantics import SemanticProgram

    snapshot = _DECK_COMPONENT_INVENTORY.get()
    cache_key = None
    if (snapshot is not None and type(program) is SemanticProgram
            and type(capability_registry) is CapabilityRegistry
            and not any(needs_live_resolution_binding(str(effect.get("op") or ""))
                        or needs_live_choice_binding(effect, instructions=program.effects) for effect in program.effects)):
        handlers = default_semantic_handler_registry()
        if type(handlers) is SemanticHandlerRegistry and handlers._frozen:
            try:
                # Preserve nested types and ordering. A caller can edit a
                # program in place without replacing the registry entry.
                inputs = marshal.dumps(program.to_dict(), 2)
            except ValueError:
                pass
            else:
                cache_key = (inputs, capability_registry.fingerprint, capability_registry.evidence_fingerprint,
                             profile, handlers)
                cached = snapshot.execution_bindings.get(cache_key)
                if cached is not None:
                    return cached
    binding = bind_semantic_program_runtime(program, capability_registry=capability_registry, profile=profile)
    if cache_key is not None:
        snapshot.execution_bindings[cache_key] = binding
    return binding


def semantic_program_execution_provenance(
    program: Any,
    card_program: Any | None,
    *,
    capability_registry: Any,
    profile: str,
) -> dict[str, Any]:
    """Return the compact, replay-verifiable runtime binding for one ability."""

    binding = _execution_runtime_binding(program, capability_registry, profile)
    closure = binding.get("capability_closure")
    return {
        "card_program_fingerprint": (
            card_program.fingerprint if card_program is not None else None
        ),
        "card_program_trust_basis": (
            card_program.trust_closure["trust_basis"]
            if card_program is not None
            else None
        ),
        "card_program_trust_closure_fingerprint": (
            card_program.trust_closure["fingerprint"]
            if card_program is not None
            else None
        ),
        "legacy_compatibility": (
            card_program is not None
            and card_program.trust_closure["trust_basis"]
            in {"legacy_reviewed", "mixed"}
        ),
        "runtime_binding_fingerprint": binding["fingerprint"],
        "semantic_handler_ids": sorted(
            row["handler_id"] for row in binding["semantic_handlers"]
        ),
        "runtime_component_ids": sorted(
            row["handler_id"] for row in binding["runtime_components"]
        ),
        "runtime_capability_closure_fingerprint": (
            closure.get("fingerprint")
            if isinstance(closure, Mapping)
            else None
        ),
    }
