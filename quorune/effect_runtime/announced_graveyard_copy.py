"""Resolve a persistent copy using the activation's announced target."""

from __future__ import annotations

from ..entry_results import record_persistent_copy
from ..errors import GameRuleError
from ..granted_activation_model import GrantedActivatedAbilitySpec, SORCERY_ANNOUNCED_X_GRANT_VERSION
from ..replacement.immutable import thaw_value
from ..rules.announced_graveyard_copy import (
    announced_graveyard_copy_target_schema, copy_adds_flying, is_closed_announced_graveyard_copy_program,
    prepare_announced_graveyard_copy_values, retained_announced_graveyard_ability, validate_announced_graveyard_copy_effect,
)
from .persistent_copy import resolving_persistent_copy_source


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
