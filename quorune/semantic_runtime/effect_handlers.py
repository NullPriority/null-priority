from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from .. import concealed_linked_cast_model as concealed
from ..rules.controller_private_top_exile_model import (
    CONTROLLER_PRIVATE_TOP_EXILE_CAPABILITY, CONTROLLER_PRIVATE_TOP_EXILE_OPERATION,
    CONTROLLER_PRIVATE_TOP_EXILE_RULES, EACH_PRIVATE_TOP_DEPENDENCIES, EACH_PRIVATE_TOP_OPERATION, private_top_spec,
)
from ..effect_contracts import EffectFamilyContract, effect_operation_contracts
from ..opponent_library_exile_model import (
    EACH_OPPONENT_TOP_EXILE_CAPABILITY, EACH_OPPONENT_TOP_EXILE_OPERATION,
    OPPONENT_LIBRARY_EXILE_PLAY_CAPABILITY, OPPONENT_LIBRARY_EXILE_PLAY_OPERATION,
    validate_each_opponent_top_exile, validate_opponent_library_exile_play,
)
from ..reanimation_entry_counters import REANIMATION_ENTRY_COUNTER_VERSIONS
from ..replacement.immutable import FrozenMap
from ..source_tap_effect import RUNTIME_SOURCE_CONTINUITY_FIELD, SOURCE_TAP_EFFECT_FIELD
from ..source_control_phase_in_model import SOURCE_CONTROL_PHASE_OUT_SUBJECT, uses_source_control_phase_out
from ..linked_exile_return_model import LINKED_EXILE_RETURN_CAPABILITY, LINKED_EXILE_RETURN_OPERATION, LINKED_RETURN_OPERATION, validate_linked_instruction
from ..rules.linked_loyalty_exile_model import (
    LINKED_LOYALTY_EXILE_FIELD, linked_loyalty_entry_identity,
    validate_linked_loyalty_exile_instruction,
)
from .context import ReadOnlyHandlerContext, SemanticNodeError
from .intents import DomainEffectIntent, IntentPlan
from .triggered_capabilities import RESULT_REQUIREMENTS
from ..blocking_requirement_model import BLOCKING_REQUIREMENT_CAPABILITY,BLOCKING_REQUIREMENT_OPERATION
from ..rules.detain import (
    DETAIN_CAPABILITY, DETAIN_OPERATION, DETAIN_RULES, DIRECT_PROHIBITION_CAPABILITY,
    DIRECT_PROHIBITION_OPERATION, DIRECT_PROHIBITION_RULES, validate_detain_instruction,
    validate_direct_action_prohibition,
)
from ..saddle import SADDLE_CAPABILITY, SADDLE_OPERATION
from ..rules.player_life_exchange import (
    PLAYER_LIFE_EXCHANGE_CAPABILITY, PLAYER_LIFE_EXCHANGE_OPERATION, PLAYER_LIFE_EXCHANGE_RULES,
)
from ..rules.characteristic_life_exchange import (
    CHARACTERISTIC_LIFE_EXCHANGE_CAPABILITY, CHARACTERISTIC_LIFE_EXCHANGE_OPERATION,
    CHARACTERISTIC_LIFE_EXCHANGE_RULES,
)
from ..rules.cast_cascade_grants import CAST_CASCADE_CAPABILITY, CAST_CASCADE_OPERATION, CAST_CASCADE_RULES
from ..rules.next_spell_payment import NEXT_SPELL_PAYMENT_CAPABILITY, NEXT_SPELL_PAYMENT_OPERATION
from ..rules.loyalty_permission_programs import (
    ADDITIONAL_USE_CAPABILITY, ADDITIONAL_USE_OPERATION, validate_bound_additional_loyalty,
)
from ..next_creature_cast_entry_model import (
    CAPABILITY as CAST_ENTRY_COUNTER_CAPABILITY, OPERATION as CAST_ENTRY_COUNTER, RULES as CAST_ENTRY_COUNTER_RULES,
)
from ..phasing_model import (
    PHASE_OUT_CAPABILITY, PHASE_OUT_OPERATION, PHASE_OUT_RULES, PHASING_CAPABILITY,
    SOURCE_ENTRY_PHASE_OUT_VERSION, validate_phase_out_effect,
)


def _validate_linked_exile_return_instruction(effect: Mapping[str, Any], *, actor: str) -> None:
    from ..rules.relative_exile_protection import FIELD as RELATIVE_EXILE_FIELD, validate_relative_exile

    if RELATIVE_EXILE_FIELD in effect:
        validate_relative_exile(effect)
        return
    from ..rules.replacing_linked_exile import FIELD as REPLACING_EXILE, validate_bound_linked_target
    from ..rules.linked_power_toughness_exile import FIELD as LINKED_CHARACTERISTIC_EXILE, validate_bound_exile

    if LINKED_CHARACTERISTIC_EXILE in effect:
        validate_bound_exile(effect)
        return

    if REPLACING_EXILE in effect:
        validate_bound_linked_target(effect)
        return
    from ..rules.linked_creature_settlement import FIELD, resolved_instruction

    if FIELD in effect:
        resolved_instruction(effect)
        return
    from ..rules.linked_assimilation_chapters import FIELD as ASSIMILATION_FIELD, validate_bound_instruction

    if ASSIMILATION_FIELD in effect:
        validate_bound_instruction(effect)
        return
    from ..rules.linked_death_upkeep import FIELD as DEATH_UPKEEP_FIELD, resolved_instruction as death_upkeep_instruction

    if DEATH_UPKEEP_FIELD in effect:
        death_upkeep_instruction(effect)
        return
    if LINKED_LOYALTY_EXILE_FIELD not in effect:
        validate_linked_instruction(effect)
        return
    instruction = {key: value for key, value in effect.items() if key != "_replacement_selections"}
    if instruction[LINKED_LOYALTY_EXILE_FIELD] == "enter":
        linked_loyalty_entry_identity(instruction)
    else:
        validate_linked_loyalty_exile_instruction(instruction, actor=actor)


def _validate_library_exile_domain_effect(operation, effect, context):
    material = {key: value for key, value in effect.items() if key != "reason"}
    if operation == concealed.EXILE:
        validate = concealed.validate_exile
        message = "A private linked exile needs its resolving combat trigger"
    elif operation in (CONTROLLER_PRIVATE_TOP_EXILE_OPERATION, EACH_PRIVATE_TOP_OPERATION):
        validate = private_top_spec
        message = "Private controller-library exile requires a resolving spell"
    else:
        validate = (validate_each_opponent_top_exile if operation == EACH_OPPONENT_TOP_EXILE_OPERATION
                    else validate_opponent_library_exile_play)
        message = "Opponent-library exile instructions require a resolving stack object"
    try:
        validate(material, actor=context.actor)
    except (TypeError, ValueError) as exc:
        raise SemanticNodeError(str(exc)) from exc
    if context.source is None or not context.source.stack_ref:
        raise SemanticNodeError(message)


def _validate_additional_loyalty_grant(effect: Mapping[str, Any], context: ReadOnlyHandlerContext) -> None:
    if context.source is None:
        raise SemanticNodeError("Additional loyalty requires a resolving activated ability")
    try:
        validate_bound_additional_loyalty(effect, context.actor)
        context.query.require_active_seat(context.actor)
    except (TypeError, ValueError) as exc:
        raise SemanticNodeError(str(exc)) from exc


@dataclass(frozen=True, slots=True)
class DomainEffectHandler:
    operation: str
    contract: EffectFamilyContract
    schema_version: int = 1
    capability_dependencies: tuple[str, ...] = ()

    @property
    def handler_id(self) -> str:
        return f"{self.contract.semantic_family}.{self.operation}.v1"

    @property
    def family(self) -> str:
        return self.contract.semantic_family

    @property
    def rule_references(self) -> tuple[str, ...]:
        if self.operation == concealed.EXILE:
            return ("400.7", "406.3", "603.2", "608.2c", "609.3")
        if self.operation == EACH_PRIVATE_TOP_OPERATION:
            return (*CONTROLLER_PRIVATE_TOP_EXILE_RULES, "118.9", "608.2h")
        if self.operation == CONTROLLER_PRIVATE_TOP_EXILE_OPERATION:
            return CONTROLLER_PRIVATE_TOP_EXILE_RULES
        if self.operation == EACH_OPPONENT_TOP_EXILE_OPERATION:
            return ("101.4", "400.7", "406.3", "608.2c", "609.3", "701.13a")
        if self.operation == OPPONENT_LIBRARY_EXILE_PLAY_OPERATION:
            return ("305.1", "400.7", "406.3", "406.3a", "603.3a", "609.4b", "611.2a", "514.2")
        if self.operation=='grant_next_spell_cost_reduction':
            from ..next_spell_cost_model import RULES
            return RULES
        if self.operation=='set_day_night':return ('731.1','731.1a','702.145')
        if self.operation == PLAYER_LIFE_EXCHANGE_OPERATION:
            return PLAYER_LIFE_EXCHANGE_RULES
        if self.operation == CHARACTERISTIC_LIFE_EXCHANGE_OPERATION:
            return CHARACTERISTIC_LIFE_EXCHANGE_RULES
        if self.operation == ADDITIONAL_USE_OPERATION:
            return ("602.2", "606.3", "611.2c")
        if self.operation == DETAIN_OPERATION:
            return DETAIN_RULES
        if self.operation == DIRECT_PROHIBITION_OPERATION:
            return DIRECT_PROHIBITION_RULES
        if self.operation == PHASE_OUT_OPERATION:
            return PHASE_OUT_RULES
        if self.operation=='turn_face_up':
            from ..face_up_effect_model import FACE_UP_EFFECT_RULES
            return FACE_UP_EFFECT_RULES
        if self.operation == SADDLE_OPERATION:
            return ("400.7", "514.2", "702.171b")
        if self.operation == CAST_CASCADE_OPERATION:
            return CAST_CASCADE_RULES
        if self.operation == CAST_ENTRY_COUNTER:
            return CAST_ENTRY_COUNTER_RULES
        if self.operation == NEXT_SPELL_PAYMENT_OPERATION:
            return ("514.2", "601.2i", "611.2a", "702.51a", "702.126a")
        return self.contract.rule_references

    def lower(
        self,
        effect: Mapping[str, Any],
        context: ReadOnlyHandlerContext,
    ) -> IntentPlan:
        operation = str(effect.get("op") or "").casefold()
        if operation != self.operation:
            raise SemanticNodeError(
                f"Handler {self.handler_id} cannot lower {operation!r}"
            )
        if operation == "end_turn":
            from ..rules.extra_turn_shapes import is_versioned_end_turn, validate_versioned_end_turn

            if is_versioned_end_turn(effect):
                try:
                    validate_versioned_end_turn(effect)
                except ValueError as exc:
                    raise SemanticNodeError(str(exc)) from exc
                if context.source is None or not context.source.stack_ref:
                    raise SemanticNodeError("Ending the turn requires the current resolving stack object")
        if operation == 'recover_source_result':
            from ..rules.recover import validate_recover_result
            try:validate_recover_result(effect,resolved=True)
            except (ValueError,TypeError,KeyError) as exc:raise SemanticNodeError(str(exc)) from exc
            if (effect['player'] != context.actor or context.source is None
                    or context.source.logical_object_id != effect['identity']):
                raise SemanticNodeError('Recover result changed its original source or controller')
        if operation == 'reanimate' and ('attachment_return' in effect or effect.get('schema_version') == 7):
            from ..attachment_source_return_model import validate_attachment_source_return
            try:validate_attachment_source_return(effect)
            except (TypeError, ValueError, KeyError) as exc:raise SemanticNodeError(str(exc)) from exc
        from ..event_card_return import EVENT_ENCHANTMENT_RETURN_VERSION
        if operation == 'reanimate' and effect.get('schema_version') in (2, EVENT_ENCHANTMENT_RETURN_VERSION):
            from ..event_card_return import event_battlefield_return_intent
            try:
                intent = event_battlefield_return_intent(effect, actor=context.actor, reason=context.default_reason)
                context.query.require_known_seat(intent.new_controller)
            except (ValueError, TypeError, KeyError) as exc:
                raise SemanticNodeError(str(exc)) from exc
            return IntentPlan(operation=operation, handler_id=self.handler_id, intents=(intent,))
        if operation == 'reanimate' and effect.get('schema_version') in REANIMATION_ENTRY_COUNTER_VERSIONS:
            from ..reanimation_entry_counters import reanimation_entry_counter_intent
            try:
                intent=reanimation_entry_counter_intent(effect,actor=context.actor,reason=context.default_reason)
                context.query.require_known_seat(intent.new_controller)
            except (ValueError,TypeError,KeyError) as exc:
                raise SemanticNodeError(str(exc)) from exc
            return IntentPlan(operation=operation,handler_id=self.handler_id,intents=(intent,))
        if operation == 'resolve_fixed_object_action' and effect.get('schema_version') == 3:
            from ..rules.reanimation_followup import linked_departure_intent

            if context.source is None:
                raise SemanticNodeError('Delayed departure requires its stack source')
            try:
                intent = linked_departure_intent(effect, actor=context.actor, reason=context.default_reason)
            except (ValueError, TypeError) as exc:
                raise SemanticNodeError(str(exc)) from exc
            return IntentPlan(operation=operation, handler_id=self.handler_id, intents=(intent,))
        reason = str(effect.get("reason") or context.default_reason)
        if not reason:
            raise SemanticNodeError("A domain effect requires a reason")
        if "_runtime_source" in effect or RUNTIME_SOURCE_CONTINUITY_FIELD in effect:
            raise SemanticNodeError(
                "Semantic programs cannot supply authoritative runtime source context"
            )
        if operation == ADDITIONAL_USE_OPERATION:
            _validate_additional_loyalty_grant(effect, context)
        if operation in {concealed.EXILE, CONTROLLER_PRIVATE_TOP_EXILE_OPERATION, EACH_PRIVATE_TOP_OPERATION,
                         EACH_OPPONENT_TOP_EXILE_OPERATION,
                         OPPONENT_LIBRARY_EXILE_PLAY_OPERATION}:
            _validate_library_exile_domain_effect(operation, effect, context)
        if operation == SADDLE_OPERATION:
            ref = effect.get("card")
            if set(effect) - {"op", "card", "reason"} or type(ref) is not str or not ref:
                raise SemanticNodeError("Saddle requires a closed bound source")
        if 'event_player_set_version' in effect:
            from ..rules.event_player_modifiers import validate_bound_event_player_modifier
            try:validate_bound_event_player_modifier(effect)
            except (TypeError,ValueError,KeyError) as exc:raise SemanticNodeError(str(exc)) from exc
        runtime_effect = dict(effect)
        if operation in {'schedule_fixed_object_action','resolve_fixed_object_action'}:
            from ..delayed_object_model import validate_delayed_object_instruction
            try:validate_delayed_object_instruction({k:v for k,v in effect.items() if k!='reason'})
            except (TypeError,ValueError,KeyError) as exc:raise SemanticNodeError(str(exc)) from exc
        if operation == PHASE_OUT_OPERATION:
            try:
                subject = validate_phase_out_effect(effect, runtime=True)
                if (context.source is None and (subject in {"source", SOURCE_CONTROL_PHASE_OUT_SUBJECT}
                        or effect["schema_version"] == SOURCE_ENTRY_PHASE_OUT_VERSION)):
                    raise ValueError("Source phase out requires its typed source frame")
            except ValueError as exc:
                raise SemanticNodeError(str(exc)) from exc
        if operation=='turn_face_up':
            from ..face_up_effect_model import (
                SOURCE_FACE_DOWN_SCHEMA_VERSION, validate_face_up_instruction, validate_source_face_down_instruction,
            )
            try:
                if effect.get("schema_version") == SOURCE_FACE_DOWN_SCHEMA_VERSION:
                    validate_source_face_down_instruction(effect)
                    if (effect["card"] is not None and context.source is not None
                            and context.source.card_ref != effect["card"]):
                        raise ValueError("Turning face down requires the resolving source")
                else:
                    validate_face_up_instruction(effect,allow_runtime_source=True)
            except ValueError as exc:
                raise SemanticNodeError(str(exc)) from exc
        if operation == 'goad' and 'schema_version' in effect:
            from ..goad_instruction import validate_fixed_goad
            try:validate_fixed_goad(effect)
            except (ValueError,TypeError,KeyError) as exc:raise SemanticNodeError(str(exc)) from exc
        if operation in {DETAIN_OPERATION, DIRECT_PROHIBITION_OPERATION}:
            validate = validate_detain_instruction if operation == DETAIN_OPERATION else validate_direct_action_prohibition
            try:
                validate(effect, resolved=True)
            except (TypeError, ValueError) as exc:
                raise SemanticNodeError(str(exc)) from exc
        if operation == LINKED_EXILE_RETURN_OPERATION:
            try:
                _validate_linked_exile_return_instruction(effect, actor=context.actor)
            except ValueError as exc:
                raise SemanticNodeError(str(exc)) from exc
        if operation == 'set_day_night':
            from ..day_night_model import validate_day_night_designation
            try:validate_day_night_designation(effect)
            except (TypeError,ValueError) as exc:raise SemanticNodeError(str(exc)) from exc
        if operation == 'grant_next_spell_cost_reduction':
            from ..next_spell_cost_model import validate_next_spell_cost_instruction
            try:validate_next_spell_cost_instruction(effect,resolved=True)
            except (TypeError,ValueError) as exc:raise SemanticNodeError(str(exc)) from exc
        if context.source is not None:
            runtime_effect["_runtime_source"] = context.source.to_dict()
            if SOURCE_TAP_EFFECT_FIELD in effect or uses_source_control_phase_out(effect):
                history = context.source.duration_history
                runtime_effect[RUNTIME_SOURCE_CONTINUITY_FIELD] = {
                    "history": history.to_dict() if history is not None else None,
                    "resolution_timestamp": context.source.duration_resolution_timestamp,
                }
        return IntentPlan(
            operation=self.operation,
            handler_id=self.handler_id,
            intents=(
                DomainEffectIntent(
                    actor=context.actor,
                    operation=self.operation,
                    effect=FrozenMap(runtime_effect),
                    reason=reason,
                ),
            ),
        )


def effect_descriptor_capability_dependencies(effect, registered):
    """Apply an exact immediate-object variant's narrower registered authority."""
    from ..rad_counter_model import RAD_CAPABILITY, versioned_rad_player_counter_effect

    if versioned_rad_player_counter_effect(effect):
        return (*registered["capability_dependencies"], RAD_CAPABILITY)
    if registered["operation"] == "remove_counters":
        from ..rules.suspended_time_triggers import direct_removal_dependencies

        if suspended := direct_removal_dependencies(effect):
            return suspended
    if registered["operation"] == "exile_public_graveyard_card_result":
        from ..rules.graveyard_card_results import graveyard_card_counter_life_payload_dependencies

        return graveyard_card_counter_life_payload_dependencies(effect)
    if registered["operation"] == concealed.EXILE:
        concealed.validate_exile(effect)
        return concealed.REQUIRED
    if registered["operation"] in (CONTROLLER_PRIVATE_TOP_EXILE_OPERATION, EACH_PRIVATE_TOP_OPERATION):
        if registered["operation"] != effect.get("op"):
            raise ValueError("Private library effect changed its registered operation")
        return private_top_spec(effect).dependencies
    if registered["operation"] == EACH_OPPONENT_TOP_EXILE_OPERATION:
        from ..opponent_library_exile_model import DAMAGED_PLAYER_PRIVATE_TOP_CAPABILITY, DAMAGED_PLAYER_PRIVATE_TOP_VERSION

        from ..opponent_library_exile_model import SELF_DAMAGE_PRIVATE_TOP_VERSION, SELF_DAMAGE_PRIVATE_TOP_DEPENDENCIES

        validate_each_opponent_top_exile(effect)
        if effect["schema_version"] == SELF_DAMAGE_PRIVATE_TOP_VERSION:
            return SELF_DAMAGE_PRIVATE_TOP_DEPENDENCIES
        if effect["schema_version"] == DAMAGED_PLAYER_PRIVATE_TOP_VERSION:
            return (*registered["capability_dependencies"], DAMAGED_PLAYER_PRIVATE_TOP_CAPABILITY)
    if registered["operation"] == OPPONENT_LIBRARY_EXILE_PLAY_OPERATION:
        validate_opponent_library_exile_play(effect)
    if registered["operation"] == "grant_owned_graveyard_turn_play":
        from ..rules.owned_graveyard_turn_play import LEGENDARY_INCARNATIONS_VERSION, validate_graveyard_turn_instruction

        if validate_graveyard_turn_instruction(effect) == LEGENDARY_INCARNATIONS_VERSION:
            from ..rules.legendary_graveyard_turn_play import CAPABILITY as LEGENDARY_PLAY_CAPABILITY

            return (LEGENDARY_PLAY_CAPABILITY,)
    if registered["operation"] in {"exile_opponents_graveyards_for_turn_cast", "return_opponents_graveyard_exile_pool"}:
        from ..rules.opponents_graveyards_exile_cast import (
            EXILE_OPERATION, validate_exile_pool_instruction, validate_graveyard_exile_pool_return,
        )
        if registered["operation"] == EXILE_OPERATION and effect.get("schema_version") == 2:
            from ..rules.opponents_graveyards_exile_cast import TARGET_INSTRUCTION, TARGET_REQUIREMENTS
            if (dict(effect) != dict(TARGET_INSTRUCTION) or type(effect["schema_version"]) is not int
                    or effect["exile_on_graveyard"] is not True):
                raise ValueError("Targeted exile cast changed its single spell or replacement")
            return TARGET_REQUIREMENTS
        validator = validate_exile_pool_instruction if registered["operation"] == EXILE_OPERATION else validate_graveyard_exile_pool_return
        validator(effect)
    if registered["operation"] == "grant_target_graveyard_escape":
        from ..rules.target_graveyard_escape import validate_target_graveyard_escape_effect

        validate_target_graveyard_escape_effect(effect)
    if registered["operation"] == "grant_graveyard_spell_set_flashback":
        from ..rules.target_graveyard_flashback import validate_graveyard_flashback_set_effect

        validate_graveyard_flashback_set_effect(effect)
    if registered["operation"] == "grant_target_graveyard_flashback":
        from ..rules.target_graveyard_flashback import validate_target_graveyard_flashback_effect

        validate_target_graveyard_flashback_effect(effect)

    if registered["operation"] == "protection_from_everything_until_next_turn":
        from ..rules.next_personal_turn_protection import next_personal_turn_protection_dependencies

        required = next_personal_turn_protection_dependencies(effect)
        if required:
            return (*registered["capability_dependencies"], *required)
    if registered["operation"] == PHASE_OUT_OPERATION and (
        effect.get("schema_version") == 5 or effect.get("subject") == "controlled_permanent_set"
    ):
        from ..phasing_model import CONTROLLED_PERMANENT_PHASE_OUT_CAPABILITY

        validate_phase_out_effect(effect)
        return (*registered["capability_dependencies"], CONTROLLED_PERMANENT_PHASE_OUT_CAPABILITY)
    if registered["operation"] == "control_next_turn":
        from ..rules.extra_turn_shapes import is_versioned_next_turn_control, validate_versioned_next_turn_control

        if is_versioned_next_turn_control(effect):
            return (*registered["capability_dependencies"], *validate_versioned_next_turn_control(effect))
    if registered["operation"] == "end_turn":
        from ..rules.extra_turn_shapes import is_versioned_end_turn, validate_versioned_end_turn

        if is_versioned_end_turn(effect):
            return (*registered["capability_dependencies"], *validate_versioned_end_turn(effect))
    if registered["operation"] == "resolve_fixed_object_action":
        from ..delayed_object_model import FORCED_BLOCK_STATUS_CAPABILITIES, is_forced_block_status_effect

        if is_forced_block_status_effect(effect):
            return FORCED_BLOCK_STATUS_CAPABILITIES
    if registered["operation"] in {"schedule_fixed_object_action", "resolve_fixed_object_action"}:
        from ..delayed_object_model import (
            TARGET_DEATH_BATTLEFIELD_CAPABILITY, TARGET_DEATH_RETURN_CAPABILITY,
            is_target_death_battlefield_return, is_target_death_return_effect,
        )

        if is_target_death_return_effect(effect):
            capability = TARGET_DEATH_BATTLEFIELD_CAPABILITY if is_target_death_battlefield_return(effect) else TARGET_DEATH_RETURN_CAPABILITY
            return (*registered["capability_dependencies"], capability)
    if registered["operation"] == "copy_until_end_of_turn":
        from ..rules.color_retaining_copy import RETAINED_COLOR_COPY_CAPABILITY, is_retained_color_upkeep_copy
        from ..rules.persistent_self_copy_trigger import (
            PERSISTENT_SELF_COPY_TRIGGER_LEAF, is_persistent_self_copy_trigger, validate_self_copy_upkeep_instruction,
        )

        if is_persistent_self_copy_trigger(effect):
            validate_self_copy_upkeep_instruction(effect)
            return PERSISTENT_SELF_COPY_TRIGGER_LEAF
        from ..rules.temp_self_copy_exception import (
            LEAF_DEPENDENCIES as TEMP_SELF_COPY_EXCEPTION_LEAF,
            is_temp_self_copy_exception_effect,
            validate_temp_self_copy_exception_instruction,
        )

        if is_temp_self_copy_exception_effect(effect):
            validate_temp_self_copy_exception_instruction(effect)
            return TEMP_SELF_COPY_EXCEPTION_LEAF
        if is_retained_color_upkeep_copy(effect):
            return (RETAINED_COLOR_COPY_CAPABILITY, "target.revalidate_resolution")
        from ..rules.linked_exile_copy import (
            ANNOUNCED_LINKED_COPY_DEPENDENCIES, LINKED_EXILE_COPY_DEPENDENCIES,
            is_linked_exile_copy_effect, uses_announced_linked_exile_copy,
        )

        if is_linked_exile_copy_effect(effect):
            return ANNOUNCED_LINKED_COPY_DEPENDENCIES if uses_announced_linked_exile_copy(effect) else LINKED_EXILE_COPY_DEPENDENCIES
        from ..rules.linked_entry_vehicle_copy import DEPENDENCIES as LINKED_VEHICLE_COPY_DEPENDENCIES, uses_instruction

        if uses_instruction(effect):
            return LINKED_VEHICLE_COPY_DEPENDENCIES
        from ..rules.announced_artifact_copy import (
            ANNOUNCED_ARTIFACT_COPY_DEPENDENCIES, is_announced_artifact_copy_effect,
        )
        from ..rules.announced_graveyard_copy import (
            announced_graveyard_copy_effect_dependencies, is_announced_graveyard_copy_effect,
        )

        if is_announced_artifact_copy_effect(effect):
            return ANNOUNCED_ARTIFACT_COPY_DEPENDENCIES

        if is_announced_graveyard_copy_effect(effect):
            return announced_graveyard_copy_effect_dependencies(effect)
        from ..rules.graveyard_exile_copy import (
            GRAVEYARD_EXILE_COPY_DEPENDENCIES, is_graveyard_exile_copy_effect,
        )

        if is_graveyard_exile_copy_effect(effect):
            return GRAVEYARD_EXILE_COPY_DEPENDENCIES
        from ..rules.land_self_copy import LAND_SELF_COPY_DEPENDENCIES, is_land_self_copy_effect, validate_land_self_copy_effect

        if is_land_self_copy_effect(effect):
            validate_land_self_copy_effect(effect)
            return LAND_SELF_COPY_DEPENDENCIES
        from ..rules.persistent_public_copy import (
            CONTROLLED_ARTIFACT_COPY_DEPENDENCIES, PERSISTENT_PUBLIC_COPY_DEPENDENCIES,
            is_controlled_artifact_copy_effect, is_persistent_public_copy_effect,
        )

        if is_controlled_artifact_copy_effect(effect):
            return CONTROLLED_ARTIFACT_COPY_DEPENDENCIES
        if is_persistent_public_copy_effect(effect):
            return PERSISTENT_PUBLIC_COPY_DEPENDENCIES
    if registered["operation"] == "set_life_total":
        from ..life_total_setting_model import (
            CONTROLLED_TOUGHNESS_LIFE_CAPABILITY, CONTROLLED_TOUGHNESS_LIFE_KIND,
        )

        value = effect.get("value")
        if isinstance(value, Mapping) and value.get("kind") == CONTROLLED_TOUGHNESS_LIFE_KIND:
            return ("life.change.set_total", CONTROLLED_TOUGHNESS_LIFE_CAPABILITY)
    return registered["capability_dependencies"]


def _domain_capabilities(operation):
    # Handler registration alone cannot authorize these descriptors.
    if operation in RESULT_REQUIREMENTS:
        return RESULT_REQUIREMENTS[operation]
    if operation == "return_uncast_random_hand_exile":
        from ..rules.random_hand_exile_cast import DEPENDENCIES

        return DEPENDENCIES
    if operation in {"heal", "time_travel"}:
        return (f"keyword_action.{operation}",)
    if operation == "end_combat":
        return ("turn.end_combat",)
    if operation == "suppress_source_combat_damage":
        return ("combat.damage.participation.strike_steps",)
    if operation == "grant_combat_controller_override_this_turn":
        from ..rules.master_warcraft import DEPENDENCIES
        return DEPENDENCIES
    if operation == 'grant_opponent_block_control_this_turn':
        from ..rules.opponent_block_control import CAPABILITY
        return (CAPABILITY,)
    if operation == "exile_for_linked_loyalty_emblem":
        from ..rules.linked_loyalty_emblem import CAPABILITY

        return (CAPABILITY, "zone.change.destination_replacement")
    if operation == ADDITIONAL_USE_OPERATION:
        return (ADDITIONAL_USE_CAPABILITY,)
    if operation == concealed.EXILE:
        return concealed.REQUIRED
    if operation == EACH_PRIVATE_TOP_OPERATION:
        return EACH_PRIVATE_TOP_DEPENDENCIES
    if operation == CONTROLLER_PRIVATE_TOP_EXILE_OPERATION:
        return (CONTROLLER_PRIVATE_TOP_EXILE_CAPABILITY,)
    if operation == EACH_OPPONENT_TOP_EXILE_OPERATION:
        return (EACH_OPPONENT_TOP_EXILE_CAPABILITY,)
    if operation == OPPONENT_LIBRARY_EXILE_PLAY_OPERATION:
        return (OPPONENT_LIBRARY_EXILE_PLAY_CAPABILITY,)
    from ..target_source import TURN_SPELL_SOURCE_COLOR_PROTECTION_CAPABILITY, TURN_SPELL_SOURCE_COLOR_PROTECTION_OPERATION

    if operation == TURN_SPELL_SOURCE_COLOR_PROTECTION_OPERATION:
        return (TURN_SPELL_SOURCE_COLOR_PROTECTION_CAPABILITY,)
    if operation=='recover_source_result':
        from ..recover_model import RECOVER_RESULT_CAPABILITY
        return (RECOVER_RESULT_CAPABILITY,)
    if operation in {"exile_opponents_graveyards_for_turn_cast", "return_opponents_graveyard_exile_pool"}:
        from ..rules.opponents_graveyards_exile_cast import CAPABILITY

        return (CAPABILITY,)
    if operation == "grant_owned_graveyard_turn_play":
        from ..rules.owned_graveyard_turn_play import CAPABILITY

        return (CAPABILITY,)
    if operation == "grant_target_graveyard_escape":
        from ..temporary_graveyard_escape import TEMPORARY_ESCAPE_CAPABILITY

        return (TEMPORARY_ESCAPE_CAPABILITY,)
    if operation == "grant_graveyard_spell_set_flashback":
        from ..rules.target_graveyard_flashback import GRAVEYARD_FLASHBACK_SET_CAPABILITY

        return (GRAVEYARD_FLASHBACK_SET_CAPABILITY,)
    if operation == "grant_target_graveyard_flashback":
        from ..rules.target_graveyard_flashback import GRAVEYARD_FLASHBACK_CAPABILITY

        return (GRAVEYARD_FLASHBACK_CAPABILITY,)
    if operation=='grant_next_spell_cost_reduction':
        from ..next_spell_cost_model import CAPABILITY
        return (CAPABILITY,)
    if operation=='set_day_night':
        from ..day_night_model import DAY_NIGHT_DESIGNATION_CAPABILITY
        return (DAY_NIGHT_DESIGNATION_CAPABILITY,)
    if operation == DETAIN_OPERATION:
        return (DETAIN_CAPABILITY,)
    if operation == DIRECT_PROHIBITION_OPERATION:
        return (DIRECT_PROHIBITION_CAPABILITY,)
    if operation in {'schedule_fixed_object_action','resolve_fixed_object_action'}:
        from ..delayed_object_model import DELAYED_OBJECT_CAPABILITY
        return (DELAYED_OBJECT_CAPABILITY,)
    if operation=='set_life_total':return ('life.change.set_total',)
    if operation == PLAYER_LIFE_EXCHANGE_OPERATION:
        return (PLAYER_LIFE_EXCHANGE_CAPABILITY,)
    if operation == CHARACTERISTIC_LIFE_EXCHANGE_OPERATION:
        return (CHARACTERISTIC_LIFE_EXCHANGE_CAPABILITY,)
    if operation == PHASE_OUT_OPERATION:
        return PHASE_OUT_CAPABILITY, PHASING_CAPABILITY
    if operation=='turn_face_up':
        from ..face_up_effect_model import FACE_UP_EFFECT_CAPABILITY
        return (FACE_UP_EFFECT_CAPABILITY,)
    if operation==BLOCKING_REQUIREMENT_OPERATION:return (BLOCKING_REQUIREMENT_CAPABILITY,)
    if operation == SADDLE_OPERATION: return (SADDLE_CAPABILITY,)
    if operation == NEXT_SPELL_PAYMENT_OPERATION: return (NEXT_SPELL_PAYMENT_CAPABILITY,)
    if operation == CAST_ENTRY_COUNTER: return (CAST_ENTRY_COUNTER_CAPABILITY,)
    if operation == CAST_CASCADE_OPERATION:
        return (CAST_CASCADE_CAPABILITY, "trigger.keyword.cascade")
    if operation in {"enchanted_death_lesser_mv_hand_put", "enchanted_death_lesser_mv_reattach_aura"}:
        return (
            "zone.put.enchanted_death_lesser_mv_hand_or_command_reattach",
            "attachment.aura.simple_object",
            "attachment.reference.current_or_lki",
            "trigger.delayed.fixed_object_action",
            "trigger.effect.fixed_event",
            "trigger.event.normalized_zone_change",
            "trigger.placement.apnap",
            "zone.change.destination_replacement",
        )
    if operation == "unplayed_opponent_land_entry":
        return (
            "trigger.land_entry.unplayed_opponent_optional_subtype_search_once",
            "trigger.event.normalized_zone_change",
            "trigger.placement.apnap",
            "trigger.usage.once_per_turn_optional_result",
            "library.search.fixed_counted",
            "library.shuffle.fixed_controller",
            "effect.choice.optional_fixed",
            "zone.change.destination_replacement",
        )
    if operation == "move_planeswalker_entry_loyalty_counter":
        from ..rules.planeswalker_entry_loyalty_counter import DEPENDENCIES

        return DEPENDENCIES
    if operation == "reveal_top_split_hand_graveyard":
        from ..rules.reveal_top_split_hand_graveyard import DEPENDENCIES

        return DEPENDENCIES
    if operation == "etb_look_top_keep_one_mill_rest":
        from ..rules.etb_look_top_keep_one_mill_rest import DEPENDENCIES

        return DEPENDENCIES
    if operation == "etb_mill_return_type_or_counter":
        from ..rules.etb_mill_return_type_or_counter import DEPENDENCIES

        return DEPENDENCIES
    if operation == "verse_counter_upkeep_may_put":
        return (
            "counter.producer.fixed_effect",
            "trigger.effect.fixed_event",
            "trigger.placement.apnap",
        )
    if operation == "verse_counter_sacrifice_resolve":
        # Exact per-mode dependencies are enforced by verse_counter_sacrifice_program_dependencies.
        return ("cost.sacrifice.fixed_source_resolution",)
    if operation == "etb_or_attack_distinct_powers_double_strike":
        return (
            "trigger.effect.fixed_event",
            "trigger.event.normalized_zone_change",
            "trigger.event.normalized_self_attack",
            "trigger.placement.apnap",
            "combat.damage.participation.strike_steps",
            "continuous.resolution.fixed_characteristics_until_end_of_turn",
        )
    if operation == "etb_or_attack_draw_exile_foretell":
        return (
            "trigger.effect.fixed_event",
            "trigger.event.normalized_zone_change",
            "trigger.event.normalized_self_attack",
            "trigger.placement.apnap",
            "zone.draw.library_to_hand",
            "zone.change.destination_replacement",
            "casting.lifecycle.fixed_zone_cast",
            "zone.move.fixed_private_hand_choice",
        )
    if operation == "etb_each_opponent_declaration_token":
        return (
            "token.creation.fixed_distributed",
            "token.creation.fixed_definition",
            "combat.declaration.typed_components",
        )
    if operation == "etb_each_opponent_party_drain":
        return (
            "life.change.effect",
        )
    if operation in {"schedule_next_loyalty_ability_copy", "resolve_next_loyalty_ability_copy"}:
        from ..rules.next_loyalty_ability_copy import DEPENDENCIES

        return DEPENDENCIES
    if operation == "etb_opponent_sacrifice_unless_pay":
        return (
            "choice.affected_player.fixed_sacrifice",
            "effect.choice.optional_fixed_mana_payment",
            "trigger.event.normalized_zone_change",
            "trigger.placement.apnap",
            "zone.change.destination_replacement",
        )
    if operation in {"etb_hand_exile_until_ltb", "etb_hand_exile_until_ltb_return"}:
        return (
            "choice.target_hand.fixed_inspection_move",
            "zone.exile.linked_ability_pair",
            "zone.exile_until_source_departure.fixed",
            "target.revalidate_resolution",
            "trigger.effect.fixed_event",
            "trigger.placement.apnap",
            "trigger.event.normalized_zone_change",
            "zone.change.destination_replacement",
        )
    if operation == "adjust_each_counter_kind_on_target":
        from ..rules.etb_each_kind_counter_adjust import DEPENDENCIES

        return DEPENDENCIES
    if operation == "etb_sacrifice_unless_random_discard":
        from ..rules.etb_sacrifice_unless_random_discard import DEPENDENCIES

        return DEPENDENCIES
    if operation == "reveal_hand_draw_per_match":
        return (
            "choice.target_hand.fixed_inspection_move",
            "zone.draw.library_to_hand",
            "target.revalidate_resolution",
        )
    if operation == "remove_ability_fragment":
        return (
            "damage.prevention.static_fixed",
            "continuous.resolution.fixed_characteristics_until_end_of_turn",
        )
    if operation == "mana_activation_limit_eot_sacrifice":
        return (
            "mana.activated.fixed_output",
            "trigger.delayed.fixed_object_action",
            "permanent.sacrifice.fixed_source",
        )
    if operation == "each_player_draw_up_to_or_gain_life":
        return (
            "zone.draw.library_to_hand",
            "life.change.effect",
        )
    if operation == "tap_any_number_creatures_gain_life":
        return (
            "permanent.tap.effect",
            "life.change.effect",
        )
    if operation == "modify_pt_per_blocker_beyond_first_eot":
        return (
            "continuous.resolution.fixed_characteristics_until_end_of_turn",
            "trigger.effect.fixed_event",
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        )
    if operation == "etb_any_player_sac_land_top_library":
        return (
            "choice.affected_player.fixed_sacrifice",
            "trigger.event.normalized_zone_change",
            "trigger.placement.apnap",
            "zone.change.destination_replacement",
        )
    if operation == "upkeep_destroy_least_power_self_sac":
        return (
            "permanent.destroy.effect",
            "permanent.destroy.fixed_set",
            "permanent.destroy.regeneration_prohibition",
            "trigger.effect.fixed_event",
            "trigger.placement.apnap",
            "zone.change.destination_replacement",
        )
    if operation == "upkeep_counter_set_pt_keyword":
        return (
            "counter.producer.fixed_effect",
            "target.revalidate_resolution",
            "trigger.effect.fixed_event",
            "trigger.placement.apnap",
        )
    if operation == "upkeep_each_mill_exile_copy":
        return (
            "continuous.resolution.graveyard_exile_self_copy",
            "trigger.effect.fixed_event",
            "trigger.placement.apnap",
            "zone.change.destination_replacement",
        )
    if operation == "exile_self_and_nonflying_attacker":
        return (
            "permanent.exile.effect",
            "target.revalidate_resolution",
            "zone.change.destination_replacement",
        )
    if operation == "put_self_counter_if_damaged_opponent_this_turn":
        return (
            "trigger.condition.fixed_public_state",
            "trigger.effect.fixed_event",
            "trigger.placement.apnap",
            "counter.producer.fixed_effect",
        )
    if operation == "each_opponent_damaged_this_game_by_name_loses_life_gained_this_turn":
        return (
            "trigger.effect.fixed_event",
            "trigger.placement.apnap",
            "life.change.effect",
        )
    if operation == "dies_create_tokens_optional_aura_attach":
        return (
            "token.creation.fixed_definition",
            "trigger.event.normalized_zone_change",
            "trigger.effect.fixed_event",
            "trigger.placement.apnap",
            "zone.change.destination_replacement",
            "zone.composition.destination_result",
            "attachment.action.controlled_aura_or_equipment",
            "attachment.aura.simple_object",
        )
    if operation in {
        "dies_create_token_with_upkeep_return_named",
        "upkeep_sacrifice_self_return_named_haste",
    }:
        return (
            "token.creation.fixed_definition",
            "token.creation.typed_ability_definition",
            "trigger.event.normalized_zone_change",
            "trigger.effect.fixed_event",
            "trigger.placement.apnap",
            "zone.change.destination_replacement",
            "zone.composition.destination_result",
            "combat.attack.haste",
            "target.revalidate_resolution",
        )
    if operation == "etb_damage_and_tap_matching_permanents":
        return (
            "damage.amount.positive",
            "permanent.tap.effect",
            "trigger.effect.fixed_event",
            "trigger.event.normalized_zone_change",
            "trigger.placement.apnap",
        )
    if operation == "return_linked_exile_to_owner_hand":
        return (
            "casting.payment.delve",
            "effect.choice.optional_fixed",
            "trigger.effect.fixed_event",
            "trigger.placement.apnap",
            "zone.change.destination_replacement",
            "zone.exile.linked_ability_pair",
        )
    if operation == "counter_opponent_spells":
        return ("stack.counter.effect",)
    if operation == "adjust_time_counter_choice":
        return (
            "counter.placement.quantity_replacement",
            "counter.producer.fixed_effect",
            "counter.removal.fixed_effect",
            "target.revalidate_resolution",
            "trigger.placement.apnap",
            "zone.change.destination_replacement",
            "zone.move.fixed_public_set",
        )
    if operation == "adjust_time_counters":
        return (
            "counter.placement.quantity_replacement",
            "counter.producer.fixed_effect",
            "counter.removal.fixed_effect",
            "trigger.placement.apnap",
            "zone.change.destination_replacement",
            "zone.move.fixed_public_set",
        )
    if operation == "combat_damage_remove_time_counters":
        return (
            "counter.removal.fixed_effect",
            "trigger.event.normalized_damage",
            "trigger.placement.apnap",
            "zone.change.destination_replacement",
            "zone.move.fixed_public_set",
        )
    if operation == "opponent_turn_spell_suspend":
        return (
            "casting.lifecycle.fixed_zone_cast",
            "casting.permission.one_shot_exile_without_mana",
            "counter.placement.quantity_replacement",
            "counter.producer.fixed_effect",
            "trigger.effect.fixed_event",
            "trigger.event.normalized_spell_cast",
            "trigger.placement.apnap",
            "zone.change.destination_replacement",
            "zone.exile.resolving_spell",
            "zone.move.fixed_public_set",
        )
    if operation == "choose_per_power_destroy_rest":
        return ("permanent.destroy.effect",)
    if operation == "reanimate_each_player_decayed_zombie":
        return ("combat.trigger.decayed", "zone.change.destination_replacement")
    if operation == "return_nonland_or_suspended":
        return (
            "permanent.return.owner_hand",
            "target.revalidate_resolution",
            "zone.change.destination_replacement",
            "zone.move.fixed_public_set",
        )
    if operation == "equipped_combat_damage_connive_x":
        return (
            "attachment.reference.current_or_lki",
            "hand.connive.fixed_count",
            "quantity_expression.scalar_effect_amount",
            "trigger.effect.fixed_event",
            "trigger.event.normalized_damage",
            "trigger.placement.apnap",
        )
    if operation == "grant_damaged_player_graveyard_creature_cast":
        return (
            "attachment.reference.current_or_lki",
            "mana.spending.any_color_all_players",
            "trigger.effect.fixed_event",
            "trigger.event.normalized_damage",
            "trigger.placement.apnap",
        )
    if operation == "etb_divided_damage_per_controller_power":
        return (
            "damage.batch.announced_allocation",
            "damage.creature_power.fixed_interaction",
            "target.revalidate_resolution",
            "trigger.effect.fixed_event",
            "trigger.event.normalized_zone_change",
            "trigger.placement.apnap",
        )
    if operation == "put_counters_on_grouped_targets":
        return (
            "counter.producer.fixed_effect",
            "target.cardinality.any_number",
            "target.revalidate_resolution",
            "trigger.effect.fixed_event",
            "trigger.event.normalized_zone_change",
            "trigger.placement.apnap",
        )
    if operation == "put_counters_on_convoke_payers":
        return (
            "casting.payment.convoke",
            "counter.producer.fixed_effect",
            "trigger.effect.fixed_event",
            "trigger.event.normalized_zone_change",
            "trigger.placement.apnap",
        )
    if operation == "opponent_choose_lone_blocker":
        return (
            "continuous.resolution.declaration_rules_until_end_of_turn",
            "combat.declaration.typed_components",
            "target.revalidate_resolution",
        )
    if operation == "search_opp_lib_onto_bf":
        return (
            "library.search.fixed_to_battlefield",
            "library.search.opponent_control_and_exile",
            "library.shuffle.fixed_controller",
            "target.revalidate_resolution",
            "zone.change.destination_replacement",
        )
    if operation == "search_lib_any_number_exile":
        return (
            "library.search.fixed_counted",
            "library.search.restriction.static",
            "library.shuffle.fixed_controller",
            "zone.change.destination_replacement",
        )
    if operation == "variable_kicker_etb_counters":
        return (
            "casting.kicker.fixed_mana",
            "casting.kicker.positive_generic_x",
            "counter.placement.quantity_replacement",
            "counter.producer.dynamic_self_entry",
            "quantity_expression.source_entry_x",
            "trigger.condition.source_entry_cast",
            "trigger.entry.fixed_kicked_result",
            "trigger.event.normalized_zone_change",
            "trigger.placement.apnap",
            "zone.change.destination_replacement",
        )
    if operation == "variable_kicker_etb_tokens":
        return (
            "casting.kicker.fixed_mana",
            "casting.kicker.positive_generic_x",
            "quantity_expression.source_entry_x",
            "token.creation.fixed_definition",
            "token.creation.quantity_replacement",
            "trigger.condition.source_entry_cast",
            "trigger.entry.fixed_kicked_result",
            "trigger.event.normalized_zone_change",
            "trigger.placement.apnap",
            "zone.change.destination_replacement",
        )
    if operation == "variable_kicker_entry_counters":
        return (
            "casting.kicker.fixed_mana",
            "casting.kicker.positive_generic_x",
            "counter.placement.quantity_replacement",
            "counter.producer.dynamic_self_entry",
            "replacement.kicker.fixed_entry",
            "zone.change.destination_replacement",
        )
    if operation == "etb_if_madness_paid_return_gy":
        return (
            "card.return.own_graveyard_to_owner_hand",
            "card.return.public_graveyard_to_owner_hand",
            "casting.madness.fixed_mana",
            "effect.choice.optional_fixed",
            "target.revalidate_resolution",
            "trigger.condition.source_entry_cast",
            "trigger.event.normalized_zone_change",
            "trigger.placement.apnap",
            "zone.change.destination_replacement",
            "zone.discard.typed_cause",
        )
    if operation == "etb_each_may_discard_search_basic":
        return (
            "choice.affected_player.fixed_discard",
            "library.search.fixed_type_to_hand",
            "library.search.restriction.static",
            "library.shuffle.fixed_controller",
            "trigger.event.normalized_zone_change",
            "trigger.placement.apnap",
            "zone.change.destination_replacement",
        )
    if operation == "graveyard_upkeep_die_roll_return":
        from ..rules.graveyard_upkeep_die_roll import BATTLEFIELD_DEPENDENCIES

        return BATTLEFIELD_DEPENDENCIES
    if operation == "corrupted_opponent_reanimate":
        return (
            "target.graveyard.corrupted_opponent_reanimate",
            "target.set.one_per_player",
            "target.revalidate_resolution",
            "zone.reanimate.fixed_target",
            "zone.change.destination_replacement",
        )
    if operation == "exile_dead_creature_and_investigate":
        from ..rules.alone_combat_death_exile import DEPENDENCIES

        return DEPENDENCIES
    if operation in {"schedule_self_death_next_upkeep_return", "resolve_self_death_next_upkeep_return"}:
        from ..rules.soulbond_death_return import DEPENDENCIES

        return DEPENDENCIES
    if operation in {LINKED_EXILE_RETURN_OPERATION,LINKED_RETURN_OPERATION}:return (LINKED_EXILE_RETURN_CAPABILITY,)
    return ()


def turn_reversal_domain_handler():
    """Bind the typed instruction before crossing the existing immutable domain port."""
    from .turn_direction import ReverseTurnOrderHandler

    class RoutedTurnReversal(ReverseTurnOrderHandler):
        __slots__ = ()

        def lower(self, effect, context):
            typed = super().lower(effect, context)
            intent, = typed.intents
            request = DomainEffectIntent(
                actor=intent.actor, operation=self.operation, reason=context.default_reason,
                effect=FrozenMap({
                    "op": self.operation, "version": self.schema_version,
                    "stack_ref": intent.stack_ref, "source_id": intent.source_id,
                    "source_logical_id": intent.source_logical_id,
                }),
            )
            return IntentPlan(operation=self.operation, handler_id=self.handler_id, intents=(request,))

    return RoutedTurnReversal()


DOMAIN_EFFECT_HANDLERS = tuple(
    DomainEffectHandler(operation=operation, contract=contract, capability_dependencies=_domain_capabilities(operation))
    for operation, contract in effect_operation_contracts()
    # These bespoke handlers send only their bound commits through the domain sink.
    if operation not in {"bounce", "destroy", "mill", "create_compiled_emblem", "exchange_text_boxes_duration",
                         "reverse_turn_order",
                         "etb_look_top_keep_one_mill_rest",
                         "etb_mill_return_type_or_counter",
                         "etb_or_attack_distinct_powers_double_strike",
                         "etb_or_attack_draw_exile_foretell",
                         "etb_opponent_sacrifice_unless_pay",
                         "etb_hand_exile_until_ltb",
                         "adjust_each_counter_kind_on_target",
                         "adjust_time_counter_choice",
                         "combat_damage_remove_time_counters",
                         "choose_per_power_destroy_rest",
                         "reanimate_each_player_decayed_zombie",
                         "etb_sacrifice_unless_random_discard",
                         "each_player_draw_up_to_or_gain_life",
                         "tap_any_number_creatures_gain_life",
                         "etb_any_player_sac_land_top_library",
                         "upkeep_destroy_least_power_self_sac",
                         "upkeep_counter_set_pt_keyword",
                         "upkeep_each_mill_exile_copy",
                         "opponent_choose_lone_blocker",
                         "search_opp_lib_onto_bf",
                         "search_lib_any_number_exile",
                         "etb_each_may_discard_search_basic",
                         "resolve_next_loyalty_ability_copy",
                         "return_linked_exile_to_owner_hand",
                         "verse_counter_sacrifice_resolve",
                         "dies_create_tokens_optional_aura_attach",
                         "etb_if_madness_paid_return_gy"}
)
