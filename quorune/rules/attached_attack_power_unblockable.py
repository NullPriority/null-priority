"""Intervening power check and unblockable grant for an Aura's attacking creature."""

from __future__ import annotations

from collections.abc import Mapping

from ..attachment_references import (
    ATTACHMENT_INFORMATION_CAPABILITY, AttachmentReferenceKind, AttachmentReferenceSpec,
    resolve_source_attachment,
)
from ..attachments import attached_object_identity
from ..continuous_conditions import (
    FIXED_PUBLIC_STATE_INTERVENING_CONDITION_FIELD, FIXED_PUBLIC_STATE_INTERVENING_COVERAGE,
)
from ..errors import GameRuleError
from ..replacement.immutable import FrozenMap, thaw_value
from .effect_shape_walkers import nested_effects


CONDITION_KIND = "attached_creature_power_at_most"
TEMPLATE = "enchanted-creature-attack-power-unblockable-v1"
EVENT = "creature.attacks"
_ATTACKER_REF = "$event.permanent_object"
_ATTACHMENT = AttachmentReferenceSpec(AttachmentReferenceKind.ENCHANTED, "creature", schema_version=2)
CAPABILITIES = (
    "trigger.condition.fixed_public_state",
    ATTACHMENT_INFORMATION_CAPABILITY,
    "resolution.event_object.fixed_result",
    "combat.declaration.typed_components",
    "continuous.resolution.declaration_rules_until_end_of_turn",
    "trigger.event.normalized_public_action",
    "trigger.effect.fixed_event",
    "trigger.placement.apnap",
)


def condition_spec(max_power: int) -> dict:
    if type(max_power) is not int or max_power < 0:
        raise ValueError("Attached creature power limit must be a non-negative integer")
    return {
        "schema_version": 1,
        "kind": CONDITION_KIND,
        "attachment": _ATTACHMENT.to_dict(),
        "max_power": max_power,
    }


def event_condition(max_power: int) -> dict:
    return {"all": [
        {"field": "source_attachment_target_ref", "op": "eq", "value": "$context.card"},
        {
            "field": FIXED_PUBLIC_STATE_INTERVENING_CONDITION_FIELD,
            "op": "truthy",
            "value": True,
            "condition": condition_spec(max_power),
        },
    ]}


def unblockable_effect() -> dict:
    return {
        "op": "grant_declaration_restriction_until_end_of_turn",
        "card": _ATTACKER_REF,
        "restriction": "unblockable",
    }


def is_attached_power_at_most(value) -> bool:
    return isinstance(value, Mapping) and value.get("kind") == CONDITION_KIND


def validate_condition_spec(value) -> int:
    if not is_attached_power_at_most(value) or type(value.get("schema_version")) is not int:
        raise ValueError("Expected an attached creature power threshold condition")
    max_power = value.get("max_power")
    if thaw_value(FrozenMap(value)) != condition_spec(max_power):
        raise ValueError("Attached creature power threshold condition is malformed")
    return max_power


def attached_power_at_most_event_condition(cond) -> int | None:
    if not isinstance(cond, Mapping):
        return None
    values = cond.get("all", (cond,))
    if not isinstance(values, (list, tuple)):
        return None
    found = [item for item in values if isinstance(item, Mapping) and is_attached_power_at_most(item.get("condition"))]
    if not found:
        return None
    if len(found) != 1:
        raise ValueError("One fixed trigger may carry only one attached power threshold")
    atom = found[0]
    if (set(atom) != {"field", "op", "value", "condition"}
            or atom["field"] != FIXED_PUBLIC_STATE_INTERVENING_CONDITION_FIELD
            or atom["op"] != "truthy" or atom["value"] is not True):
        raise ValueError("The attached power threshold requires the ordinary intervening predicate")
    return validate_condition_spec(atom["condition"])


def attached_attack_power_runtime_dependencies(program) -> tuple[str, ...]:
    max_power = attached_power_at_most_event_condition(program.event_condition)
    if max_power is None:
        return ()
    if (program.event != EVENT or program.active_zone != "battlefield"
            or program.target_schema is not None or program.cost_schema is not None
            or program.handlers or program.trigger_limit is not None
            or not {"intervening_condition", FIXED_PUBLIC_STATE_INTERVENING_COVERAGE} <= set(program.coverage)
            or thaw_value(FrozenMap(program.event_condition)) != event_condition(max_power)
            or tuple(thaw_value(FrozenMap(eff)) for eff in program.effects) != (unblockable_effect(),)):
        raise ValueError("Attached attack power unblockable requires its exact enchanted attack trigger")
    return CAPABILITIES


def _attached_power_ok(host, target, max_power: int) -> bool:
    if target is None or target.zone != "battlefield" or target.phased_out:
        return False
    row = host._public_object_query_result(target, _maximum_layer=None)
    power = row.effective_power
    return type(power) is int and power <= max_power


def _resolve_target(host, source, context: Mapping, *, source_object_id: str | None = None):
    if source is not None:
        live = host.state.cards.get(source.object_id)
        if live is not None and live.zone == "battlefield" and live.logical_object_id == source.logical_object_id:
            identity = attached_object_identity(host.state.cards, live, players=getattr(host.state, "players", None))
            if identity is not None:
                return host.state.cards.get(identity.object_id)
    snapshot = context.get("source_attachment_snapshot") if isinstance(context, Mapping) else None
    if snapshot is not None:
        return resolve_source_attachment(
            host.state.cards, snapshot, _ATTACHMENT,
            players=getattr(host.state, "players", None),
            source_object_id=source_object_id or (source.object_id if source is not None else None),
            source_logical_object_id=context.get("source_logical_object_id"),
        )
    return None


def current_attached_power_at_most_holds(host, source, raw_condition, context: Mapping) -> bool:
    max_power = validate_condition_spec(raw_condition)
    target = _resolve_target(host, source, context)
    if target is None:
        return False
    event_ref = context.get("card") if isinstance(context, Mapping) else None
    if isinstance(event_ref, str) and event_ref and target.ref != event_ref:
        return False
    return _attached_power_ok(host, target, max_power)


def bind_attached_attack_power_unblockable(host, item, effects):
    if not any(
        isinstance(eff, Mapping)
        and eff.get("op") == "grant_declaration_restriction_until_end_of_turn"
        and eff.get("card") == _ATTACKER_REF
        and eff.get("restriction") == "unblockable"
        for eff in nested_effects(effects)
    ):
        return None
    program = host.semantics.get(item.semantic_key) if item.semantic_key else None
    try:
        required = attached_attack_power_runtime_dependencies(program) if program is not None else ()
        if (not required or not set(required).issubset(program.capability_dependencies)
                or not host.semantic_program_is_current_trusted(program)
                or item.kind not in {"triggered_ability", "triggered_ability_copy"} or item.targets
                or item.context.get("event") != EVENT
                or tuple(thaw_value(FrozenMap(eff)) for eff in effects) != (unblockable_effect(),)):
            raise ValueError("Attached attack unblockable lost its original ability or committed attack event")
        max_power = attached_power_at_most_event_condition(program.event_condition)
    except (TypeError, ValueError, KeyError) as exc:
        raise GameRuleError(str(exc)) from exc
    source = host.state.cards.get(item.source_object_id) if item.source_object_id else None
    target = _resolve_target(host, source, item.context, source_object_id=item.source_object_id)
    if target is None:
        return []
    event_ref = item.context.get("card")
    if isinstance(event_ref, str) and event_ref and target.ref != event_ref:
        return []
    if not _attached_power_ok(host, target, max_power):
        return []
    return [{
        "op": "grant_declaration_restriction_until_end_of_turn",
        "card": target.ref,
        "restriction": "unblockable",
    }]
