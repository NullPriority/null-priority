"""Consolidated persistent copy resolution handlers."""

from __future__ import annotations

from ..ability_fragments import GrantedTriggeredAbilitySpec, StaticComponentSpec, ability_fragment_to_dict
from ..continuous_effect_model import ContinuousObjectIdentity
from ..entry_copy import EntryCopySpec
from ..entry_results import record_persistent_copy
from ..errors import GameRuleError
from ..granted_activation_model import GrantedActivatedAbilitySpec, SORCERY_ANNOUNCED_X_GRANT_VERSION
from ..object_predicate import ObjectQuerySpec
from ..replacement.immutable import thaw_value
from ..rules.announced_artifact_copy import (
    announced_artifact_copy_target_schema, is_closed_announced_artifact_copy_program,
    validate_announced_artifact_copy_effect,
)
from ..rules.announced_graveyard_copy import (
    announced_graveyard_copy_target_schema, copy_adds_flying, is_closed_announced_graveyard_copy_program,
    prepare_announced_graveyard_copy_values, retained_announced_graveyard_ability,
    validate_announced_graveyard_copy_effect,
)
from ..rules.color_retaining_copy import (
    RETAINED_COLOR_COPY_VERSION, RETAINED_COLOR_UPKEEP_LABEL, is_closed_retained_color_upkeep_program,
)
from ..rules.graveyard_exile_copy import (
    GRAVEYARD_EXILE_COPY_PRICE, graveyard_exile_copy_values,
    is_closed_graveyard_exile_copy_program, validate_graveyard_exile_copy_effect,
)
from ..rules.land_self_copy import (
    LAND_SELF_COPY_COST_TEXT, LAND_SELF_COPY_MANA, is_closed_land_self_copy_program, validate_land_self_copy_effect,
)
from ..rules.linked_exile_copy import (
    capture_linked_exile_copy_target, current_announced_linked_copy_model,
    linked_exile_copy_runtime_dependencies, prepare_linked_exile_copy_values,
    uses_announced_linked_exile_copy, validate_linked_exile_copy_effect,
)
from ..rules.persistent_public_copy import persistent_public_copy_values
from ..rules.persistent_self_copy_trigger import (
    NAMED_DINOSAUR_SELF_COPY_VERSION, PERSISTENT_SELF_COPY_TRIGGER_FIELD,
    is_closed_persistent_self_copy_trigger, validate_self_copy_upkeep_instruction,
)
from ..semantic_runtime.activated_abilities import activated_abilities_from_descriptors
from ..semantic_runtime.entry_copy import retained_color_copy_values
from ..token_copy_recipes import TokenCopyExceptionSpec
from ..zone_transitions import ZoneTransitionOwner
from .persistent_copy import resolving_persistent_copy_item, resolving_persistent_copy_source
from .persistent_public_copy import original_copy_permanent


def apply_announced_artifact_copy(host, effect, *, actor, reason):
    """Resolve one authorized persistent copy at the activation's announced X."""
    try:
        validate_announced_artifact_copy_effect(effect, resolved=True)
        activation = resolving_persistent_copy_source(host, effect, actor=actor, kind="activated_ability")
        if activation is None:
            return None
        item, source = activation
        program = host.semantics.get(item.semantic_key)
        target_ref = effect["target"]
        if (item.context.get("currently_resolving") is not True or program is None
                or not host.semantic_program_is_current_trusted(program)
                or not is_closed_announced_artifact_copy_program(program)):
            raise GameRuleError("An artifact copy requires its trusted resolving activation")
        if (type(item.x_value) is not int or not item.context.get("targets_revalidated")
                or tuple(item.targets) != (target_ref,)
                or thaw_value(item.context.get("target_schema_override"))
                != announced_artifact_copy_target_schema(item.x_value)):
            raise GameRuleError("The artifact copy target was not revalidated at the announced X")
        model = original_copy_permanent(host, item, target_ref)
        if model.controller != actor or model.is_token:
            raise GameRuleError("An artifact copy requires the original controlled nontoken model")
        values = persistent_public_copy_values(host, model, recipient=source)
    except (TypeError, ValueError) as exc:
        raise GameRuleError(str(exc)) from exc

    record_persistent_copy(source, values, host=host)
    host._log(actor, "permanent.copy", f"{source.ref} became a copy of {model.ref}.",
              {"source": source.ref, "target": model.ref, "reason": reason},
              importance=2, changed_objects=[source.object_id])
    return source.ref


def apply_retained_color_upkeep_copy(host, effect, *, actor, reason):
    """Resolve the target announced by one retained-color upkeep ability."""
    allowed = {"op", RETAINED_COLOR_COPY_VERSION, "source", "target"}
    if (set(effect) - {"_runtime_source", "reason"} != allowed
            or effect["op"] != "copy_until_end_of_turn"
            or type(effect[RETAINED_COLOR_COPY_VERSION]) is not int or effect[RETAINED_COLOR_COPY_VERSION] != 1
            or type(effect["target"]) is not str or not effect["target"]
            or (effect["source"] is not None and (type(effect["source"]) is not str or not effect["source"]))):
        raise GameRuleError("The retained-color upkeep copy requires its closed instruction")
    resolved = resolving_persistent_copy_source(host, effect, actor=actor, kind="triggered_ability")
    if resolved is None:
        return None
    item, source = resolved
    program = host.semantics.get(item.semantic_key)
    if (program is None or not host.semantic_program_is_current_trusted(program)
            or not is_closed_retained_color_upkeep_program(program)):
        raise GameRuleError("The retained-color copy requires its own trusted upkeep grant")
    if not item.context.get("targets_revalidated") or tuple(item.targets) != (effect["target"],):
        raise GameRuleError("The retained-color copy requires the revalidated announced target")
    target = host._resolve_object(actor, effect["target"], zones={"battlefield"})
    grant = ability_fragment_to_dict(GrantedTriggeredAbilitySpec(
        program.ability_id, program.key, program.event, RETAINED_COLOR_UPKEEP_LABEL,
    ))
    spec = EntryCopySpec(ObjectQuerySpec(zones=("battlefield",), types_all=("creature",)),
                         schema_version=14, exception=TokenCopyExceptionSpec(add_ability_fragments=(grant,)))
    values = retained_color_copy_values(host, target, spec, entering=source)
    record_persistent_copy(source, values, host=host)
    host._log(actor, "permanent.copy", f"{source.ref} became a copy of {target.ref}.",
              {"source": source.ref, "target": target.ref, "reason": reason},
              importance=2, changed_objects=[source.object_id])
    return source.ref


def apply_land_self_copy(host, effect, *, actor, reason):
    """Apply a persistent land self-copy through the existing layer-one owner."""
    try:
        validate_land_self_copy_effect(effect, resolved=True)
        resolved = resolving_persistent_copy_source(host, effect, actor=actor, kind="activated_ability")
        if resolved is None:
            return None
        item, source = resolved
        program = host.semantics.get(item.semantic_key)
        if (item.context.get("currently_resolving") is not True or program is None
                or not host.semantic_program_is_current_trusted(program)
                or not is_closed_land_self_copy_program(program)
                or item.context.get("targets_revalidated") is not True or tuple(item.targets) != (effect["target"],)):
            raise GameRuleError("A land copy requires its trusted resolving activation and original revalidated target")
        abilities = activated_abilities_from_descriptors(program.handlers)
        if len(abilities) != 1:
            raise GameRuleError("A land copy requires exactly one retained activation")
        ability, = abilities
        if (ability.cost_text != LAND_SELF_COPY_COST_TEXT or not ability.tap_source
                or {key: amount for key, amount in ability.mana.items() if amount} != dict(LAND_SELF_COPY_MANA)):
            raise GameRuleError("The retained land copy requires its ordinary two-mana and tap cost")
        model = original_copy_permanent(host, item, effect["target"])
        grant = GrantedActivatedAbilitySpec(
            f"{ability.ability_id}:land-self-copy", program.key, ability.cost_text, ability.effect_text,
            mana=LAND_SELF_COPY_MANA, tap_source=True,
        )
        exception = TokenCopyExceptionSpec(add_ability_fragments=(ability_fragment_to_dict(grant),))
        values = persistent_public_copy_values(host, model, recipient=source, exception=exception)
    except (TypeError, ValueError) as exc:
        raise GameRuleError(str(exc)) from exc

    record_persistent_copy(source, values, host=host)
    host._log(actor, "permanent.copy", f"{source.ref} became a copy of {model.ref}.",
              {"source": source.ref, "target": model.ref, "reason": reason},
              importance=2, changed_objects=[source.object_id])
    return source.ref


def apply_persistent_self_copy_trigger(host, effect, *, actor, reason):
    """Apply a persistent self-copy with the resolving trigger as a copiable grant."""
    try:
        validate_self_copy_upkeep_instruction(effect, resolved=True)
    except ValueError as exc:
        raise GameRuleError(str(exc)) from exc
    named = effect[PERSISTENT_SELF_COPY_TRIGGER_FIELD] == NAMED_DINOSAUR_SELF_COPY_VERSION
    resolved = resolving_persistent_copy_source(host, effect, actor=actor, kind="triggered_ability", allow_copy=named)
    if resolved is None:
        return None
    item, source = resolved
    program = host.semantics.get(item.semantic_key)
    if (
        program is None or not host.semantic_program_is_current_trusted(program)
        or not is_closed_persistent_self_copy_trigger(program)
        or item.context.get("targets_revalidated") is not True or tuple(item.targets) != (effect["target"],)
    ):
        raise GameRuleError("Self-copy requires its trusted resolving trigger and revalidated target")
    model = original_copy_permanent(host, item, effect["target"])
    if model.logical_object_id == source.logical_object_id:
        raise GameRuleError("The copy model must be another creature")
    grant = GrantedTriggeredAbilitySpec(program.ability_id, program.key, program.event, item.label)
    current_ability = StaticComponentSpec(program.key)
    exception = TokenCopyExceptionSpec(add_ability_fragments=(
        ability_fragment_to_dict(grant), ability_fragment_to_dict(current_ability),
    ))
    values = persistent_public_copy_values(host, model, recipient=source, exception=exception)
    if named:
        original, = program.effects[0]["effects"]
        if original.get("name") != effect["name"]:
            raise GameRuleError("Self-copy lost its printed name exception")
        values["name"] = effect["name"]
    record_persistent_copy(source, values, host=host)
    host._log(actor, "permanent.copy", f"{source.ref} became a copy of {model.ref}.",
              {"source": source.ref, "target": model.ref, "reason": reason},
              importance=2, changed_objects=[source.object_id])
    return source.ref


def _retained_ability(host, item, effect):
    program = host.semantics.get(item.semantic_key)
    if (program is None or not host.semantic_program_is_current_trusted(program)
            or not is_closed_announced_graveyard_copy_program(program)):
        raise GameRuleError("A graveyard copy requires its trusted activation")
    instruction = program.effects[0]
    sorcery_only = copy_adds_flying(instruction)
    if (sorcery_only != copy_adds_flying(effect)
            or instruction.get("retained_name") != effect.get("retained_name")):
        raise GameRuleError("A graveyard copy cannot change its retained values")
    ability = retained_announced_graveyard_ability(program, sorcery_only=sorcery_only)
    return GrantedActivatedAbilitySpec(
        f"{ability.ability_id}:announced-graveyard-copy", program.key, ability.cost_text, ability.effect_text,
        announced_x_symbols=1, sorcery_speed=sorcery_only,
        schema_version=SORCERY_ANNOUNCED_X_GRANT_VERSION if sorcery_only else 7,
    )


def _graveyard_copy_target(host, item, ref):
    expected = announced_graveyard_copy_target_schema(item.x_value)
    if (thaw_value(item.context.get("target_schema_override")) != expected
            or not item.context.get("targets_revalidated") or tuple(item.targets) != (ref,)):
        raise GameRuleError("The copy target was not revalidated at the announced X")
    target = host._resolve_object(item.controller, ref, zones={"graveyard"})
    if target.owner != item.controller or not target.is_card_object or target.face_down:
        raise GameRuleError("The copy target left the acting player's public graveyard")
    return target


def apply_announced_graveyard_copy(host, effect, *, actor, reason):
    """Resolve a persistent copy using the activation's announced target."""
    try:
        validate_announced_graveyard_copy_effect(effect, resolved=True)
        activation = resolving_persistent_copy_source(host, effect, actor=actor, kind="activated_ability")
        if activation is None:
            return None
        item, source = activation
        target = _graveyard_copy_target(host, item, effect["target"])
        retained = _retained_ability(host, item, effect)
        values = prepare_announced_graveyard_copy_values(host, target, effect=effect, retained_ability=retained)
    except (TypeError, ValueError) as exc:
        raise GameRuleError(str(exc)) from exc
    record_persistent_copy(source, values, host=host)
    host._log(actor, "permanent.copy", f"{source.ref} became a copy of {target.ref}.",
              {"source": source.ref, "target": target.ref, "reason": reason},
              importance=2, changed_objects=[source.object_id])
    return source.ref


def _retained_graveyard_exile_activation(host, item):
    program = host.semantics.get(item.semantic_key)
    if (program is None or not host.semantic_program_is_current_trusted(program)
            or not is_closed_graveyard_exile_copy_program(program)):
        raise GameRuleError("A graveyard exile copy requires its trusted activation")
    abilities = activated_abilities_from_descriptors(program.handlers)
    if len(abilities) != 1:
        raise GameRuleError("A graveyard exile copy requires one retained activation")
    ability, = abilities
    if (ability.cost_text != "{1}{U}{B}" or ability.zones != ("battlefield",)
            or ability.sorcery_speed or ability.activation_conditions or ability.activation_limit is not None
            or {key: count for key, count in ability.mana.items() if count} != dict(GRAVEYARD_EXILE_COPY_PRICE)):
        raise GameRuleError("A graveyard exile copy requires its ordinary paid activation")
    return GrantedActivatedAbilitySpec(
        f"{ability.ability_id}:graveyard-exile-copy", program.key, ability.cost_text, ability.effect_text,
        mana=GRAVEYARD_EXILE_COPY_PRICE,
    )


def apply_graveyard_exile_copy(host, effect, *, actor, reason):
    """Resolve the announced graveyard exile and then the persistent copy."""
    try:
        validate_graveyard_exile_copy_effect(effect, resolved=True)
    except ValueError as exc:
        raise GameRuleError(str(exc)) from exc
    kind = "activated_ability"
    item = resolving_persistent_copy_item(host, effect, actor=actor, kinds=(kind,))
    if (item.context.get("currently_resolving") is not True
            or item.context.get("targets_revalidated") is not True
            or tuple(item.targets) != (effect["target"],)):
        raise GameRuleError("A graveyard exile copy requires its revalidated announced card")
    retained = _retained_graveyard_exile_activation(host, item)
    target = host._resolve_object(actor, effect["target"], zones={"graveyard"})
    if not target.is_card_object or target.face_down:
        raise GameRuleError("A graveyard exile copy requires a public physical card")
    source = resolving_persistent_copy_source(host, effect, actor=actor, kind=kind)
    values = (graveyard_exile_copy_values(host, target, receiver=source[1], retained_ability=retained)
              if source is not None else None)
    with host.transaction():
        moved = ZoneTransitionOwner(host).move_card(
            target.object_id, "exile", reason=reason, semantic_events=True,
            replacement_selections=tuple(effect.get("_replacement_selections") or ()),
        )
        current = resolving_persistent_copy_source(host, effect, actor=actor, kind=kind)
        if values is None or current is None:
            return None
        _, recipient = current
        if moved.zone == "exile" and not moved.face_down:
            values = graveyard_exile_copy_values(host, moved, receiver=recipient, retained_ability=retained)
        record_persistent_copy(recipient, values, host=host)
        host._log(actor, "permanent.copy", f"{recipient.ref} became a copy of {target.ref}.",
                  {"source": recipient.ref, "target": target.ref, "reason": reason},
                  importance=2, changed_objects=[recipient.object_id])
        return recipient.ref


def _retained_linked_exile_activation(host, item):
    program = host.semantics.get(item.semantic_key)
    if program is None or not host.semantic_program_is_current_trusted(program):
        raise GameRuleError("Linked exile copy requires its current trusted ability")
    required = linked_exile_copy_runtime_dependencies(program)
    if not required or not set(required).issubset(program.capability_dependencies):
        raise GameRuleError("Linked exile copy lost its capability closure")
    matches = activated_abilities_from_descriptors(program.handlers)
    if len(matches) != 1:
        raise GameRuleError("Linked exile copy requires one source-pinned activation")
    ability, = matches
    if (ability.cost_text != "{2}" or ability.zones != ("battlefield",) or ability.sorcery_speed
            or ability.activation_conditions or ability.activation_limit is not None
            or {key: value for key, value in ability.mana.items() if value} != {"GENERIC": 2}):
        raise GameRuleError("Linked exile copy requires its ordinary two-mana activation")
    return GrantedActivatedAbilitySpec(
        f"{ability.ability_id}:linked-exile-copy", program.key, ability.cost_text, ability.effect_text,
        mana=(("GENERIC", 2),),
    )


def apply_linked_exile_copy(host, effect, *, actor, reason):
    """Commit one source-pinned activated copy of a linked creature card."""
    if uses_announced_linked_exile_copy(effect):
        return _apply_announced_linked_copy(host, effect, actor=actor, reason=reason)
    try:
        validate_linked_exile_copy_effect(effect, resolved=True)
    except ValueError as exc:
        raise GameRuleError(str(exc)) from exc
    activation = resolving_persistent_copy_source(host, effect, actor=actor, kind="activated_ability")
    if activation is None:
        return None
    item, source = activation
    captured = capture_linked_exile_copy_target(
        host, source=ContinuousObjectIdentity(source.object_id, source.logical_object_id),
        ability_pair=effect["ability_pair"], target_ref=effect["target"],
    )
    retained = _retained_linked_exile_activation(host, item)
    values = prepare_linked_exile_copy_values(host, captured, retained_ability=retained)
    if values is None:
        return None
    record_persistent_copy(source, values, host=host)
    host._log(actor, "permanent.copy", f"{source.ref} became a copy of {captured.exiled.ref}.",
              {"source": source.ref, "target": captured.exiled.ref, "reason": reason},
              importance=2, changed_objects=[source.object_id])
    return source.ref


def _apply_announced_linked_copy(host, effect, *, actor, reason):
    activation = resolving_persistent_copy_source(host, effect, actor=actor, kind="activated_ability")
    if activation is None:
        return None
    item, source = activation
    try:
        model = current_announced_linked_copy_model(host, item, effect)
    except (TypeError, ValueError, KeyError) as exc:
        raise GameRuleError(str(exc)) from exc
    if model is None:
        return None
    values = persistent_public_copy_values(host, model, recipient=source)
    record_persistent_copy(source, values, host=host)
    host._log(actor, "permanent.copy", f"{source.ref} became a copy of {model.ref}.",
              {"source": source.ref, "target": model.ref, "reason": reason},
              importance=2, changed_objects=[source.object_id])
    return source.ref
