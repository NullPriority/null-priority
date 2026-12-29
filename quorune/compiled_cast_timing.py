from __future__ import annotations

from typing import Any, Protocol
from dataclasses import replace

from .card_program_faces import printed_face_id
from .cast_timing import (
    CAST_PERMISSION_ACTIVE_ZONE,
    CAST_PERMISSION_EVENT,
    COMMANDER_TARGET_FLASH_HANDLER,
    CastTimingPermission,
    AfterFirstThreeOwnTurns, CombatCastWindow, ControllerCombatCastWindow, OpponentUpkeepCastWindow,
    canonical_cast_timing_permissions,
)
from .semantic_runtime.cast_permissions import (
    default_cast_permission_registry,
)


class CompiledCastTimingHost(Protocol):
    semantics: Any
    state: Any

    def card_record(self, card: Any) -> Any: ...

    def semantic_program_is_current_trusted(self, program: Any) -> bool: ...

    def _fixed_public_state_condition_holds(self, source: Any, condition: Any,
        *, require_available: bool = False) -> bool: ...


def compiled_cast_timing_permissions(
    host: CompiledCastTimingHost,
    card: Any,
    *,
    face_name: str | None = None,
    actor: str | None = None,
    exclude_handler_ids: tuple[str,...] = (),
) -> tuple[CastTimingPermission, ...]:
    """Return trusted precompiled permissions for exactly one selected face."""

    record = host.card_record(card)
    if record is None:
        return ()
    expected_face = printed_face_id(record, face_name=face_name)
    registry = default_cast_permission_registry()
    result: list[CastTimingPermission] = []
    for program in host.semantics.runtime_handler_programs_for_oracle(
        record.oracle_id,
        active_zone=CAST_PERMISSION_ACTIVE_ZONE,
        event=CAST_PERMISSION_EVENT,
    ):
        if not host.semantic_program_is_current_trusted(program):
            continue
        if str(program.provenance.get("face_id") or "") != expected_face:
            continue
        for descriptor in program.handlers:
            if descriptor.get('handler_id') in exclude_handler_ids:continue
            if registry.describe(str(descriptor.get("handler_id") or "")):
                from .semantic_runtime.conditional_flash import (
                    CONDITIONAL_FLASH_PERMISSION_HANDLER, ConditionalFlashPermissionContext,
                )
                context = None
                if descriptor.get('handler_id') == CONDITIONAL_FLASH_PERMISSION_HANDLER:
                    if actor is None or actor not in host.state.players:
                        from .semantic_runtime.context import SemanticNodeError
                        raise SemanticNodeError('Conditional timing requires the authenticated caster')
                    from .continuous_conditions import FixedPublicStateConditionSpec
                    source = _prospective_flash_spell(card, actor, None)
                    condition = FixedPublicStateConditionSpec.from_dict(descriptor['source_condition'])
                    context = ConditionalFlashPermissionContext(host._fixed_public_state_condition_holds(
                        source,condition,require_available=True))
                result.extend(registry.lower(descriptor, context))
    return canonical_cast_timing_permissions(result)


def has_owned_off_battlefield_flash(host, card):
    """Read the grant and its recipient from the same live layer-six view."""
    from .continuous_effect_model import Layer
    from .semantic_runtime.continuous_registry import owned_off_battlefield_flash_effects

    if not owned_off_battlefield_flash_effects(host, card):
        return False
    actual = host._effective_card_data(card, maximum_layer=Layer.ABILITY)
    return ("creature" in host._type_parts(actual["type_line"])[0]
            and any(str(keyword).casefold() == "flash" for keyword in actual.get("keywords", ())))


def owned_off_battlefield_flash_permissions(host, card, caster, *, face_down_method=None):
    from .semantic_runtime.continuous_registry import owned_off_battlefield_flash_effects

    if not owned_off_battlefield_flash_effects(host, card):
        return ()
    view = _prospective_flash_spell(card, caster, face_down_method)
    return (CastTimingPermission(),) if has_owned_off_battlefield_flash(host, view) else ()


def compiled_self_cast_restriction_reason(host, actor, card, *, face_name=None):
    """Check one proposed face against the actual caster before payment."""
    from .semantic_runtime.self_cast_restrictions import (
        SELF_CAST_RESTRICTION_EVENT, SELF_CAST_RESTRICTION_HANDLER,
    )
    from .semantic_runtime.context import SemanticNodeError
    from .declare_attack_cast_model import DECLARE_ATTACK_CAST_HANDLER
    from .semantic_runtime.declare_attack_cast import DeclareAttackCastRestrictionHandler

    record = host.card_record(card)
    if record is None:
        return None
    expected_face = printed_face_id(record, face_name=face_name)
    for program in host.semantics.runtime_handler_programs_for_oracle(record.oracle_id,
            active_zone=CAST_PERMISSION_ACTIVE_ZONE, event=SELF_CAST_RESTRICTION_EVENT):
        if (not host.semantic_program_is_current_trusted(program)
                or str(program.provenance.get('face_id') or '') != expected_face):
            continue
        for descriptor in program.handlers:
            if descriptor.get('handler_id') == DECLARE_ATTACK_CAST_HANDLER:
                if actor not in host.state.players:
                    raise SemanticNodeError('Combat cast restriction requires the authenticated caster')
                restriction = DeclareAttackCastRestrictionHandler().validate(descriptor)
                if not restriction.permits(host.state, actor):
                    return 'declare_attackers_cast_window'
                continue
            if descriptor.get('handler_id') != SELF_CAST_RESTRICTION_HANDLER:
                continue
            if actor not in host.state.players:
                raise SemanticNodeError('Intrinsic cast restriction requires the authenticated caster')
            condition, = default_cast_permission_registry().lower(descriptor, None)
            if isinstance(condition, (OpponentUpkeepCastWindow, ControllerCombatCastWindow, CombatCastWindow, AfterFirstThreeOwnTurns)):
                if not condition.permits(host.state, actor):
                    return "self_cast_condition"
                continue
            if not host._fixed_public_state_condition_holds(
                    _prospective_flash_spell(card, actor, None), condition, require_available=True):
                return 'self_cast_condition'
    return None


def conditional_flash_authorship(host,card, *, face_name=None):
    """Return conditional and unconditional declarations without reading prose."""
    from .card_program_faces import program_matches_face
    from .semantic_runtime.conditional_flash import CONDITIONAL_FLASH_PERMISSION_HANDLER
    from .semantic_runtime.cast_permissions import FLASH_CAST_PERMISSION_HANDLER_ID
    from .cast_timing import SURCHARGE_FLASH_HANDLER
    from .rules.tap_creatures_flash_cost import TAP_FLASH_HANDLER
    record=host.card_record(card)
    if record is None:return False,False
    conditional=printed=False
    for program in host.semantics.runtime_handler_programs_for_oracle(record.oracle_id,
            active_zone=CAST_PERMISSION_ACTIVE_ZONE,event=CAST_PERMISSION_EVENT):
        if not host.semantic_program_is_current_trusted(program) or not program_matches_face(
                record,program,card,prospective_name=face_name):continue
        ids={value.get('handler_id') for value in program.handlers}
        conditional |= bool({CONDITIONAL_FLASH_PERMISSION_HANDLER, SURCHARGE_FLASH_HANDLER, COMMANDER_TARGET_FLASH_HANDLER, TAP_FLASH_HANDLER} & ids)
        printed |= FLASH_CAST_PERMISSION_HANDLER_ID in ids
    return conditional,printed


def compiled_mana_surcharge_flash_spec(host,card):
    """Read one current selected face's typed permission, never its Oracle text."""
    from .card_program_faces import program_matches_face
    from .cast_timing import SURCHARGE_FLASH_HANDLER
    from .semantic_runtime.surcharge_flash import ManaSurchargeFlashPermissionHandler
    if card.face_down:return None
    record=host.card_record(card)
    if record is None:return None
    found=[];handler=ManaSurchargeFlashPermissionHandler()
    for program in host.semantics.runtime_handler_programs_for_oracle(record.oracle_id,
            active_zone=CAST_PERMISSION_ACTIVE_ZONE,event=CAST_PERMISSION_EVENT):
        descriptors=[row for row in program.handlers if row.get('handler_id')==SURCHARGE_FLASH_HANDLER]
        if (not descriptors or not host.semantic_program_is_current_trusted(program)
                or not program_matches_face(record,program,card)):continue
        found.extend(handler.validate(row) for row in descriptors)
    if not found:return None
    if len(set(found))!=1:raise ValueError('A face has conflicting mana-surcharge timing permissions')
    return found[0]


def compiled_conditional_flash_stack_effects(host,card):
    """CR 113.6e: the real self-granted keyword functions on the stack."""
    if card.zone!='stack' or card.face_down:return ()
    from .card_program_faces import program_matches_face
    from .card_programs.runtime import _FixedPublicStateSnapshotResolver
    from .dynamic_characteristics import query_characteristic_count
    from .semantic_runtime.conditional_flash import ConditionalFlashKeywordHandler
    from .semantic_runtime.continuous_components import ContinuousEffectSourceContext
    handler=ConditionalFlashKeywordHandler();record=host.card_record(card)
    if record is None:return ()
    resolver=_FixedPublicStateSnapshotResolver(state=host.state,
        public_object_resolver=host._public_object_query_result,
        quantity_resolver=lambda source,quantity:query_characteristic_count(host,source,quantity))
    effects=[]
    for program in host.semantics.runtime_handler_programs_for_oracle(record.oracle_id,
            active_zone='stack',event='characteristics.evaluate'):
        if not host.semantic_program_is_current_trusted(program) or not program_matches_face(record,program,card):continue
        for index,descriptor in enumerate(program.handlers):
            if descriptor.get('handler_id')!=handler.handler_id:continue
            condition=handler.validate(descriptor)
            effects.extend(handler.lower(descriptor,ContinuousEffectSourceContext(
                source_object_id=card.object_id,source_ref=card.ref,source_controller=card.controller,
                source_timestamp=card.zone_timestamp,component_id=f'{program.key}:{index}',
                source_logical_object_id=card.logical_object_id,public_state=resolver.snapshot(card,condition))))
    return tuple(effects)


def _prospective_flash_spell(card, caster, face_down_method):
    view = replace(card, zone="stack", controller=caster)
    if face_down_method is not None:
        from .morph import MORPH_FACE_DOWN_ANNOTATION, face_down_characteristics

        view = replace(view, face_down=True, annotations={
            **view.annotations, MORPH_FACE_DOWN_ANNOTATION: face_down_characteristics(face_down_method),
        })
    return view


class ProspectiveMaskFace(dict):
    """Effective stack characteristics, already evaluated with the cast mask."""


def prospective_mask_face(host, card, caster, face_down_method):
    from .morph import FACE_DOWN_CAST_METHODS, MorphError

    if face_down_method not in FACE_DOWN_CAST_METHODS:
        raise MorphError("Missing face-down casting method")
    view = _prospective_flash_spell(card, caster, face_down_method)
    return ProspectiveMaskFace(host._effective_card_data(view))


def prospective_conditional_flash_spell_data(host,card,caster, *, face_down_method=None):
    """Read only a detached proposed stack view for conditional-Flash costs."""
    if face_down_method is not None:
        return prospective_mask_face(host, card, caster, face_down_method)
    conditional,_=conditional_flash_authorship(host,card)
    if not conditional:return host._effective_card_data(card)
    return host._effective_card_data(_prospective_flash_spell(card, caster, face_down_method))


__all__ = [
    "CompiledCastTimingHost",
    "compiled_cast_timing_permissions",
]
