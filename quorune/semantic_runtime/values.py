"""Public facade and entry point for semantic runtime value resolution.

Cohesive implementations live in sibling modules:
- ``value_game_info`` (CR 608.2h one-time game-info queries & LKI)
- ``value_untargeted_handles`` (CR 608.2k untargeted logical-object handles)
- ``value_effect_handlers`` (per-effect binding helpers)
- ``value_effect_mapping`` (effect-mapping / subject / wrapped-effect dispatch)
- ``value_references`` (string, target-group, attachment, typed, and target-info refs)

Patched module attributes (``resolve_semantic_value``, ``resolve_scalar_effect_amount``,
``resolve_cast_x_amount``, ``resolve_public_query_amount``, ``was_cast_from_origin``,
``_resolve_granting_attachment_sacrifice``, and ``bound_mutation_target_overrides``)
remain bound here and are looked up through this module by sibling helpers so
``unittest.mock.patch`` continues to intercept them.
"""

from __future__ import annotations

from typing import Any, Mapping, Protocol

from ..cast_origin_replacement import was_cast_from_origin
from ..paid_sacrifice_conditions import PAID_SACRIFICE_CONDITION_VALUE
from ..query_effect_amount_model import CAST_X_AMOUNT_KIND, PUBLIC_QUERY_AMOUNT_KIND
from ..scalar_effect_amount_model import SCALAR_AMOUNT_KIND
from ..scalar_effect_amounts import resolve_paid_sacrifice_condition, resolve_scalar_effect_amount
from ..spell_mana_conditions import ACTUAL_CAST_MANA_TOTAL_KIND, CAST_MANA_UNITS_KIND
from .context import SemanticNodeError
from .direct_target_fields import bound_mutation_target_overrides
from .query_effect_amounts import resolve_cast_x_amount, resolve_public_query_amount
from .value_effect_handlers import _bind_conditional_exile_token
from .value_effect_mapping import _resolve_wrapped_effect
from .value_game_info import (
    GameInfoQuerySpec,
    InformationSourceKind,
    ObjectActionActor,
    OneTimeGameInfoCache,
    OneTimeGameInfoResult,
    capture_object_lki,
    resolve_object_action_actor,
    resolve_one_time_game_info,
)
from .value_references import (
    _empty_scalar_target_is_optional,
    _resolve_attachment_reference,
    _resolve_string_reference,
    _resolve_target_information_value,
    _resolve_typed_semantic_value,
)
from .value_untargeted_handles import (
    UntargetedLogicalObjectHandle,
    UntargetedObjectOrigin,
    bind_untargeted_logical_object,
    resolve_untargeted_handle_from_item,
    resolve_untargeted_logical_object,
    store_untargeted_handle_in_context,
)


class SemanticValueHost(Protocol):
    state: Any
    semantics: Any

    def _stack_target_schema(self, item: Any, program: Any) -> Mapping[str, Any] | None: ...

    def _stack_source_ref(self, item: Any) -> str | None: ...

    def _target_snapshot(self, target_ref: str) -> dict[str, Any]: ...

    def _type_parts(
        self, type_line: str
    ) -> tuple[set[str], set[str], set[str]]: ...


def resolve_semantic_value(host: SemanticValueHost, value: Any, item: Any) -> Any:
    """Resolve transport-safe runtime placeholders against one stack item."""

    if isinstance(value, list):
        return [resolve_semantic_value(host, child, item) for child in value]
    from ..paid_activation_card_types import REFERENCE_KIND as PAID_CARD_TYPES_REFERENCE, resolve_paid_type_condition
    if isinstance(value, Mapping) and value.get("kind") == PAID_CARD_TYPES_REFERENCE:
        try:
            return resolve_paid_type_condition(value, item)
        except (TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc
    if isinstance(value, Mapping) and value.get("kind") == PAID_SACRIFICE_CONDITION_VALUE:
        try:
            return resolve_paid_sacrifice_condition(value, item)
        except (TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc
    if isinstance(value, Mapping) and value.get('kind') in {CAST_MANA_UNITS_KIND, ACTUAL_CAST_MANA_TOTAL_KIND}:
        from ..rules.paid_mana_resolution import resolve_cast_mana_units
        try:return resolve_cast_mana_units(host,value,item)
        except (TypeError,ValueError) as exc:raise SemanticNodeError(str(exc)) from exc
    if isinstance(value, Mapping) and value.get('kind') in {
            'target_controller_information','target_owner_information','occurrence_controller_information',
            'damage_dealer_controller_information','opponent_damage_source_sacrifice_player_set'}:
        return _resolve_target_information_value(host,value,item)
    from ..stack_target_change_model import STACK_TARGET_SPELL_MANA_VALUE_LOSS_KIND
    if isinstance(value, Mapping) and value.get("kind") == STACK_TARGET_SPELL_MANA_VALUE_LOSS_KIND:
        from ..rules.stack_target_change_shapes import resolve_stack_target_mana_value_loss

        try:
            return resolve_stack_target_mana_value_loss(host, value, item)
        except (TypeError, ValueError, KeyError) as exc:
            raise SemanticNodeError(str(exc)) from exc
    if isinstance(value, Mapping) and value.get("kind") == "first_main_source_counter_mana_amount":
        from ..rules.public_quantity_mana_shapes import resolve_source_counter_mana

        try:
            return resolve_source_counter_mana(host, value, item)
        except (TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc
    if isinstance(value, Mapping) and value.get("kind") == "source_charge_life_total":
        from ..rules.source_charge_life_totals import resolve_source_charge_life_value

        try:
            return resolve_source_charge_life_value(host, value, item)
        except (TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc
    if isinstance(value, Mapping) and value.get('kind') == 'reflexive_trigger_program':
        from ..reflexive_trigger_model import ReflexiveTriggerProgram
        try:
            return ReflexiveTriggerProgram.from_dict(value).to_dict()
        except (TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc
    if isinstance(value, Mapping) and value.get("kind") == "source_attachment":
        return _resolve_attachment_reference(host, value, item)
    from ..rules.equipped_death_counters import AMOUNT_KIND, resolve_equipped_death_counter_amount

    if isinstance(value, Mapping) and value.get("kind") == AMOUNT_KIND:
        try:
            return resolve_equipped_death_counter_amount(host, value, lambda operand: resolve_semantic_value(host, operand, item))
        except (TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc
    if isinstance(value, Mapping) and value.get('kind')=='source_attachment_controller_information':
        from ..rules.attachment_controller_information import resolve_attachment_controller
        try:return resolve_attachment_controller(host,value,item)
        except (TypeError,ValueError,KeyError) as exc:raise SemanticNodeError(str(exc)) from exc
    from ..rules.experience_results import resolve_experience_amount, uses_experience_value

    if uses_experience_value(value):
        try:
            return resolve_experience_amount(host, value, item)
        except (KeyError, TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc
    from ..rules import source_counter_token_threshold

    if source_counter_token_threshold.uses(value):
        try:
            return source_counter_token_threshold.resolve(host, value, item)
        except (TypeError, ValueError, KeyError) as exc:
            raise SemanticNodeError(str(exc)) from exc
    from ..rules import opponent_hand_threshold_draw, opponent_power_treasure

    if opponent_hand_threshold_draw.uses(value):
        try:
            return opponent_hand_threshold_draw.resolve(host, value, item)
        except (TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc
    if opponent_power_treasure.uses(value):
        try:
            return opponent_power_treasure.resolve(host, value, item)
        except (TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc
    from ..rules import cast_history_token_copy

    if cast_history_token_copy.uses(value):
        try:
            return cast_history_token_copy.resolve(host, value, item)
        except (TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc
    from ..rules.squirrel_token_copy import uses as uses_squirrel_copy, resolve as resolve_squirrel_copy
    if uses_squirrel_copy(value):
        try:return resolve_squirrel_copy(host,value,item)
        except (TypeError, ValueError) as exc:raise SemanticNodeError(str(exc)) from exc
    from ..rules.selected_opponent_creature_tokens import (
        resolve_opponent_creature_token_count, uses_opponent_creature_token_count,
    )

    if uses_opponent_creature_token_count(value):
        try:
            return resolve_opponent_creature_token_count(host, value, item)
        except (TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc
    from ..rules.activation.paid_characteristic_results import PAID_TOUGHNESS_FOOD_AMOUNT_KIND, resolve_paid_toughness_food_quantity

    if isinstance(value, Mapping) and value.get("kind") == PAID_TOUGHNESS_FOOD_AMOUNT_KIND:
        try:
            return resolve_paid_toughness_food_quantity(host, value, item)
        except (TypeError, ValueError, KeyError) as exc:
            raise SemanticNodeError(str(exc)) from exc
    if isinstance(value, Mapping) and value.get("kind") == "one_time_game_info":
        spec = GameInfoQuerySpec.from_dict(value)
        return resolve_one_time_game_info(host, spec, item=item).value
    if isinstance(value, Mapping) and value.get("kind") == "untargeted_logical_object":
        card = resolve_untargeted_logical_object(host, value)
        return card.ref if card is not None else None
    if isinstance(value, Mapping) and value.get('kind') in (PUBLIC_QUERY_AMOUNT_KIND, CAST_X_AMOUNT_KIND, SCALAR_AMOUNT_KIND, 'source_entry_x_amount','devoured_entry_creatures_amount','selected_target_count', 'source_entry_designation_predicate','source_entry_designation_scope','source_entry_designation_library_filter','unique_player_maximum','target_player_public_query_amount','per_player_public_query_damage_amount','bound_per_player_public_query_damage_amount','per_player_current_life_damage_amount','bound_per_player_current_life_damage_amount','per_player_public_query_life_loss_amount','bound_per_player_public_query_life_loss_amount','all_player_turn_life_loss_amount','current_controller_life_effect_amount','target_player_greatest_creature_power',
            'postcombat_opponent_life_loss_mana_amount', 'post_redraw_each_opponent_draw_history_damage'):
        return _resolve_typed_semantic_value(host, value, item)
    if isinstance(value, dict):
        return _resolve_wrapped_effect(host, value, item)
    if not isinstance(value, str) or not value.startswith("$"):
        return value
    return _resolve_string_reference(host, value, item)



# Top-level assignments preserve static AST exports for capability resolution.
from .value_effect_handlers import (
    _bind_ring_damage_outcome as _cap_export_bind_ring_damage_outcome,
    _resolve_granting_attachment_sacrifice as _cap_export_resolve_granting_attachment_sacrifice,
    _resolve_kicked_entry_destruction as _cap_export_resolve_kicked_entry_destruction,
)
_bind_ring_damage_outcome = _cap_export_bind_ring_damage_outcome
_resolve_granting_attachment_sacrifice = _cap_export_resolve_granting_attachment_sacrifice
_resolve_kicked_entry_destruction = _cap_export_resolve_kicked_entry_destruction

__all__ = [
    "GameInfoQuerySpec",
    "InformationSourceKind",
    "ObjectActionActor",
    "OneTimeGameInfoCache",
    "OneTimeGameInfoResult",
    "SemanticValueHost",
    "UntargetedLogicalObjectHandle",
    "UntargetedObjectOrigin",
    "bind_untargeted_logical_object",
    "capture_object_lki",
    "resolve_object_action_actor",
    "resolve_one_time_game_info",
    "resolve_semantic_value",
    "resolve_untargeted_handle_from_item",
    "resolve_untargeted_logical_object",
    "store_untargeted_handle_in_context",
]

