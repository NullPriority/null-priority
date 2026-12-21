from __future__ import annotations

import hashlib
from typing import Any, Iterable, Mapping

from ..util import stable_json_bytes
from .activated_abilities import (
    default_activated_ability_catalog_registry,
)
from .activation_restrictions import default_activation_restriction_registry
from .action_permissions import default_action_permission_registry
from .ability_fragments import default_ability_fragment_registry
from .block_restrictions import default_block_restriction_registry
from .night_shift_dice import default_night_shift_adjustment_registry
from .cast_permissions import default_cast_permission_registry
from .static_cast_rules import default_static_cast_rule_registry
from .casting_activation_metadata import (
    default_loyalty_cost_modifier_registry,
    default_self_zone_cast_permission_registry,
)
from .combat_metadata import default_goad_prohibition_registry
from .cast_costs import default_cast_cost_component_registry
from .context import SemanticNodeError
from ..devotion import default_devotion_modifier_registry
from .counter_replacements import (
    default_counter_placement_replacement_registry,
)
from .damage_replacements import default_damage_replacement_registry
from .damage_results import default_damage_result_replacement_registry
from .draw_replacements import default_draw_replacement_registry
from .explore_replacements import default_explore_replacement_registry
from .mill_replacements import default_mill_amount_replacement_registry
from .draw_reveals import default_draw_reveal_registry
from .draw_restrictions import default_draw_restriction_registry
from .retained_die_replacement import default_retained_die_replacement_registry
from .crew_abilities import default_ordinary_crew_ability_registry
from .station_abilities import default_ordinary_station_ability_registry
from .cycling_abilities import default_cycling_ability_registry
from .counter_keyword_abilities import (
    default_fixed_counter_keyword_ability_registry,
)
from .class_levels import default_class_level_activation_registry
from .life_replacements import default_life_replacement_registry
from .color_set_mana_abilities import (
    default_color_set_mana_ability_registry,
)
from .mana_abilities import default_fixed_mana_ability_registry
from .maximum_hand_size import default_no_maximum_hand_size_registry
from .step_mana_retention import step_mana_retention_registry
from .transform_opponent_designation import transform_opponent_designation_registry
from .morph import default_fixed_mana_morph_registry, default_variable_x_morph_registry
from .bestow import default_fixed_mana_bestow_registry
from .flashback import default_fixed_mana_flashback_registry
from .cast_lifecycles import default_fixed_cast_lifecycle_registry
from .public_alternative_costs import (
    default_fixed_public_alternative_cost_registry,
)
from .madness import default_madness_trigger_registry
from .kicker import default_fixed_mana_kicker_registry
from .unearth import default_ordinary_unearth_ability_registry
from .combat_entry_activations import (
    default_fixed_encore_ability_registry,
    default_fixed_ninjutsu_ability_registry,
)
from .self_zone_move import default_self_zone_move_ability_registry
from .continuous_components import (
    default_continuous_effect_component_registry,
)
from .token_replacements import (
    default_token_creation_replacement_registry,
)
from .untap_steps import default_untap_step_component_registry
from .zone_replacements import default_zone_change_replacement_registry
from .entry_admission import default_entry_admission_registry
from .face_up_admission import default_face_up_admission_registry
from .spell_copy_components import default_spell_copy_replacement_components


def runtime_component_registries() -> tuple[Any, ...]:
    from ..rules.evidence import _capability_validation_snapshot

    with _capability_validation_snapshot():
        return _runtime_component_registries()


def _runtime_component_registries() -> tuple[Any, ...]:
    return (
        default_activated_ability_catalog_registry(),
        default_activation_restriction_registry(),
        default_action_permission_registry(),
        default_ability_fragment_registry(),
        default_block_restriction_registry(),
        default_night_shift_adjustment_registry(),
        default_cast_permission_registry(),
        default_static_cast_rule_registry(),
        default_entry_admission_registry(),
        default_face_up_admission_registry(),
        default_goad_prohibition_registry(),
        default_loyalty_cost_modifier_registry(),
        default_self_zone_cast_permission_registry(),
        default_cast_cost_component_registry(),
        default_continuous_effect_component_registry(),
        default_devotion_modifier_registry(),
        default_counter_placement_replacement_registry(),
        default_damage_replacement_registry(),
        default_damage_result_replacement_registry(),
        default_draw_replacement_registry(),
        default_explore_replacement_registry(),
        default_mill_amount_replacement_registry(),
        default_draw_reveal_registry(),
        default_draw_restriction_registry(),
        default_retained_die_replacement_registry(),
        default_life_replacement_registry(),
        default_ordinary_crew_ability_registry(),
        default_ordinary_station_ability_registry(),
        default_cycling_ability_registry(),
        default_fixed_counter_keyword_ability_registry(),
        default_class_level_activation_registry(),
        default_color_set_mana_ability_registry(),
        default_fixed_mana_ability_registry(),
        default_no_maximum_hand_size_registry(),
        step_mana_retention_registry(),
        transform_opponent_designation_registry(),
        default_fixed_mana_morph_registry(),
        default_variable_x_morph_registry(),
        default_fixed_mana_bestow_registry(),
        default_fixed_mana_flashback_registry(),
        default_fixed_cast_lifecycle_registry(),
        default_fixed_public_alternative_cost_registry(),
        default_madness_trigger_registry(),
        default_fixed_mana_kicker_registry(),
        default_ordinary_unearth_ability_registry(),
        default_fixed_ninjutsu_ability_registry(),
        default_fixed_encore_ability_registry(),
        default_self_zone_move_ability_registry(),
        default_token_creation_replacement_registry(),
        default_spell_copy_replacement_components(),
        default_untap_step_component_registry(),
        default_zone_change_replacement_registry(),
    )


def runtime_component_inventory() -> list[dict[str, Any]]:
    inventory = [
        descriptor
        for registry in runtime_component_registries()
        for descriptor in registry.inventory()
    ]
    identifiers = [str(value["handler_id"]) for value in inventory]
    if len(identifiers) != len(set(identifiers)):
        raise SemanticNodeError(
            "Runtime handler IDs must be globally unique"
        )
    return sorted(inventory, key=lambda value: value["handler_id"])


def describe_runtime_handler(handler_id: str) -> dict[str, Any] | None:
    return next(
        (
            descriptor
            for descriptor in runtime_component_inventory()
            if descriptor["handler_id"] == handler_id
        ),
        None,
    )


def validate_runtime_handler_descriptors(
    descriptors: Iterable[Mapping[str, Any]],
) -> None:
    registries = runtime_component_registries()
    for descriptor in descriptors:
        handler_id = str(descriptor.get("handler_id") or "")
        registry = next(
            (
                value
                for value in registries
                if value.describe(handler_id) is not None
            ),
            None,
        )
        if registry is None:
            from ..bestow import VARIABLE_BESTOW_HANDLER_ID
            if handler_id == VARIABLE_BESTOW_HANDLER_ID:
                from .bestow import VariableManaBestowHandler
                VariableManaBestowHandler().validate(descriptor)
                continue
            from ..rules.cast_activation_life_prohibition import (
                CAST_ACTIVATE_LIFE_PROHIBITION_HANDLER,
                CastActivateLifeProhibitionHandler,
            )
            if handler_id == CAST_ACTIVATE_LIFE_PROHIBITION_HANDLER:
                CastActivateLifeProhibitionHandler().validate(descriptor)
                continue
            from ..morph import VARIABLE_X_FACE_DOWN_METHOD_HANDLER_IDS
            if handler_id in VARIABLE_X_FACE_DOWN_METHOD_HANDLER_IDS.values():
                from .morph import default_variable_x_morph_registry
                default_variable_x_morph_registry().validate(descriptor)
                continue
            from ..rules.casting.beam_me_up import (
                BEAM_ME_UP_TEMPLATE_ID,
                CANT_BE_BEAMED_UP_TEMPLATE_ID,
                SCOTTY_GRANT_TEMPLATE_ID,
            )
            if handler_id in (
                BEAM_ME_UP_TEMPLATE_ID,
                CANT_BE_BEAMED_UP_TEMPLATE_ID,
                SCOTTY_GRANT_TEMPLATE_ID,
            ):
                if descriptor.get("schema_version") != 1:
                    raise SemanticNodeError(
                        f"Unsupported schema_version for runtime handler {handler_id!r}"
                    )
                continue
            raise SemanticNodeError(
                f"Unknown runtime handler ID {handler_id!r}"
            )
        registry.validate(descriptor)


def runtime_component_registry_fingerprint(*, inventory: Iterable[Mapping[str, Any]] | None = None) -> str:
    """Fingerprint the ordered inventory already read by a binding when available."""
    payload = {
        "schema_version": 1,
        "handlers": runtime_component_inventory() if inventory is None else list(inventory),
    }
    return hashlib.sha256(stable_json_bytes(payload)).hexdigest()
