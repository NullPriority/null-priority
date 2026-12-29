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
    if operation == "counter_opponent_abilities":
        return ("stack.counter.opponent_abilities",)
    if operation == "bounce_power_counters":
        return (
            "choice.controller.bounce_creature_lki_power_counters",
            "permanent.return.owner_hand",
            "counter.producer.fixed_effect",
            "counter.placement.quantity_replacement",
            "zone.change.destination_replacement",
        )
    if operation == "exile_donate_source":
        from ..rules.exile_donate_source import DEPENDENCIES as EXILE_DONATE_SOURCE_DEPS

        return EXILE_DONATE_SOURCE_DEPS
    if operation == "free_hand_spell_attack":
        return (
            "casting.resolution.fixed_bounded_hand",
            "trigger.effect.fixed_event",
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        )
    if operation == "grant_equipped_and_controlled_subtype_keyword_eot":
        return (
            "attachment.reference.current_or_lki",
            "combat.damage.assignment.deathtouch",
            "continuous.resolution.fixed_characteristics_until_end_of_turn",
            "damage.result.deathtouch",
            "resolution.event_object.fixed_result",
            "trigger.effect.fixed_event",
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
            "trigger.subscription.fixed_multi_event",
        )
    if operation == "attack_copy_attacking_modified_creatures":
        return (
            "token.creation.fixed_copy",
            "token.creation.fixed_definition_cleanup",
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        )
    if operation == "attack_look_top_power_permanent":
        return (
            "library.select.variable_controller",
            "library.select.fixed_controller",
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        )
    if operation == "active_opponent_graveyard_entry":
        return (
            "activation.tap_untap_cost.haste",
            "combat.attack.haste",
            "combat.goad.fixed_instruction",
            "continuous.resolution.fixed_keyword_zone_object",
            "permanent.exile.effect",
            "target.revalidate_resolution",
            "trigger.delayed.fixed_object_action",
            "trigger.placement.apnap",
            "zone.change.destination_replacement",
            "zone.reanimate.fixed_haste_and_departure",
            "zone.reanimate.fixed_target",
        )
    if operation == "each_player_reveal_mv_loss":
        return (
            "trigger.upkeep.each_player_reveal_top_mv_life_loss_to_hand",
            "life.change.effect",
            "zone.change.destination_replacement",
            "trigger.placement.apnap",
        )
    if operation == "opponent_gy_library_reanimate":
        return (
            "target.graveyard.opponent_current_turn_library_arrival",
            "zone.reanimate.fixed_target",
            "target.revalidate_resolution",
            "trigger.placement.apnap",
        )
    if operation == "life_gained_pay_token":
        return (
            "trigger.end_step.life_gained_pay_x_life_token",
            "trigger.condition.fixed_public_state",
            "trigger.effect.fixed_event",
            "trigger.placement.apnap",
            "condition.history.fixed_public_query",
            "effect.choice.optional_fixed",
            "token.creation.fixed_definition",
            "token.creation.quantity_replacement",
        )
    if operation == "sac_power_loss_or_penalty":
        return (
            "choice.controller.sacrifice_other_power_loss_or_penalty",
            "choice.affected_player.fixed_sacrifice",
            "zone.change.destination_replacement",
            "life.change.effect",
            "permanent.tap.effect",
        )
    if operation == "exile_mv_x_gy_creature_create_token_with_x_counters":
        return (
            "activated.sorcery.exile_mv_x_gy_creature_create_token_with_x_counters",
            "activation.mana_cost.announced_x",
            "card.exile.public_graveyard",
            "target.revalidate_resolution",
            "zone.change.destination_replacement",
            "variant.commander.zone_return",
            "token.creation.fixed_definition",
            "token.creation.quantity_replacement",
            "token.creation.post_creation_counter",
            "counter.producer.fixed_effect",
            "counter.placement.quantity_replacement",
        )
    if operation == "optional_pay_x_search":
        return (
            "trigger.etb.optional_pay_x_subtype_search",
            "effect.choice.optional_fixed_mana_payment",
            "library.search.fixed_counted",
            "library.order.fixed_controller",
            "zone.change.destination_replacement",
            "trigger.event.normalized_zone_change",
            "trigger.placement.apnap",
        )
    if operation == "dynamic_punisher_sacrifice":
        return (
            "trigger.combat_damage.player_dynamic_punisher_sacrifice",
            "choice.affected_player.fixed_sacrifice",
            "life.change.effect",
            "trigger.event.normalized_damage",
            "trigger.placement.apnap",
            "zone.change.destination_replacement",
        )
    if operation == "turn_died_gy_batch_return":
        return (
            "zone.return.own_graveyard_batch_died_this_turn",
            "card.return.own_graveyard_to_owner_hand",
            "zone.change.destination_replacement",
            "effect.choice.optional_fixed",
            "condition.history.fixed_public_query",
            "trigger.effect.fixed_event",
            "trigger.placement.apnap",
        )
    if operation in {"place_counter_grant_death_reward", "counter_bound_death_reward_resolve"}:
        return (
            "trigger.end_step.counter_bound_death_reward",
            "trigger.effect.fixed_event",
            "trigger.placement.apnap",
            "target.revalidate_resolution",
            "counter.producer.fixed_effect",
            "zone.draw.library_to_hand",
            "life.change.effect",
            "life.gain.fixed_public_scope",
        )
    if operation == "protection_from_player_until_next_turn":
        return (
            "protection.player_and_planeswalkers.opponent_with_extra_turn_until_next_turn",
            "turn.extra.fixed_after_current",
            "trigger.condition.source_entry_cast",
            "protection.typed.debt",
            "target.revalidate_resolution",
            "continuous.resolution.until_controller_next_turn",
        )
    if operation == "return_cycling_permanent_cards_from_graveyard":
        return (
            "target.graveyard.any_number_cycling_permanents_return_battlefield",
            "trigger.condition.source_entry_cast",
            "target.revalidate_resolution",
            "zone.change.destination_replacement",
        )
    if operation == "land_search_recipient":
        return (
            "library.search.land_subtype_to_target_player_tapped",
            "library.shuffle.fixed_controller",
            "continuous.control.fixed_resolution",
            "target.revalidate_resolution",
            "zone.change.destination_replacement",
            "effect.choice.optional_fixed",
        )
    if operation == "colored_hand_reveal_shrink":
        return (
            "hand.reveal.colored_count_trigger_shrink",
            "hand.reveal.colored_count_result",
            "continuous.resolution.fixed_characteristics_until_end_of_turn",
            "target.revalidate_resolution",
        )
    if operation in {"subtype_sacrifice_reflexive", "subtype_sacrifice_reflexive_opponents"}:
        return (
            "trigger.reflexive.optional_subtype_sacrifice_opponent_sacrifice",
            "trigger.reflexive.fixed_action_result",
            "choice.affected_player.fixed_sacrifice",
            "trigger.placement.apnap",
            "zone.change.destination_replacement",
        )
    if operation == "cast_gy_free_spell_exile":
        return (
            "casting.resolution.gy_free_spell_exile",
            "trigger.enter.gy_free_spell_exile_subtype_count",
            "casting.resolution.targeted_graveyard",
            "trigger.event.normalized_zone_change",
            "trigger.placement.apnap",
            "zone.change.destination_replacement",
        )
    if operation == "copy_single_target_all_others":
        return (
            "stack.copy.single_target_all_others",
            "target.revalidate_resolution",
            "trigger.event.normalized_target_announcement",
        )
    if operation == "resolve_dual_opponent_step":
        return (
            "choice.controller.dual_opponent_paired_effect",
        )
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
    if operation == "grant_owned_graveyard_turn_play":
        from ..rules.owned_graveyard_turn_play import CAPABILITY

        return (CAPABILITY,)
    if operation in {"exile_opponents_graveyards_for_turn_cast", "return_opponents_graveyard_exile_pool"}:
        from ..rules.opponents_graveyards_exile_cast import CAPABILITY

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
                         "reverse_turn_order"}
)
