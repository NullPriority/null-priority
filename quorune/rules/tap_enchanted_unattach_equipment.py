"""Tap an Aura's enchanted permanent on entry and unattach it if it's an Equipment."""

from __future__ import annotations

from collections.abc import Mapping

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..attachment_references import (
    ATTACHMENT_INFORMATION_CAPABILITY, AttachmentReferenceKind, AttachmentReferenceSpec,
    resolve_source_attachment,
)
from ..attachments import attached_object_identity
from ..errors import GameRuleError
from ..replacement.immutable import FrozenMap, thaw_value
from .effect_shape_walkers import nested_effects


FIELD = "tap_enchanted_unattach_equipment"
TEMPLATE = "tap-enchanted-permanent-unattach-equipment-v1"
EVENT = "permanent.enter.self"
_ATTACHMENT = AttachmentReferenceSpec(AttachmentReferenceKind.ENCHANTED, "permanent", schema_version=1)
DEPENDENCIES = (
    ATTACHMENT_INFORMATION_CAPABILITY,
    "permanent.tap.effect",
    "trigger.event.normalized_zone_change",
    "trigger.effect.fixed_event",
    "trigger.placement.apnap",
)


def instruction() -> dict:
    return {
        "op": "tap",
        "card": _ATTACHMENT.to_dict(),
        FIELD: 1,
    }


def program_dependencies(program) -> tuple[str, ...]:
    if not any(FIELD in effect for effect in nested_effects((program.effects, program.handlers))):
        return ()
    if (
        (program.event, program.active_zone) != (EVENT, "battlefield")
        or program.event_condition is not None
        or program.target_schema is not None
        or program.cost_schema is not None
        or program.handlers
        or program.trigger_limit is not None
        or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage
        or len(program.effects) != 1
        or type(program.effects[0].get(FIELD)) is not int
        or thaw_value(FrozenMap(program.effects[0])) != instruction()
    ):
        raise ValueError("Tap enchanted permanent and unattach Equipment requires its exact Aura entry trigger")
    return DEPENDENCIES


def _resolve_target(host, source, context: Mapping, *, source_object_id: str | None = None):
    expected_logical_id = context.get("source_logical_object_id") if isinstance(context, Mapping) else None
    if source is not None:
        live = host.state.cards.get(source.object_id)
        if (
            live is not None
            and live.zone == "battlefield"
            and expected_logical_id is not None
            and live.logical_object_id == expected_logical_id
        ):
            identity = attached_object_identity(host.state.cards, live, players=getattr(host.state, "players", None))
            if identity is not None:
                return host.state.cards.get(identity.object_id)
    snapshot = context.get("source_attachment_snapshot") if isinstance(context, Mapping) else None
    if snapshot is not None:
        return resolve_source_attachment(
            host.state.cards, snapshot, _ATTACHMENT,
            players=getattr(host.state, "players", None),
            source_object_id=source_object_id or (source.object_id if source is not None else None),
            source_logical_object_id=expected_logical_id,
        )
    return None


def bind_tap_enchanted_unattach_equipment(host, item, effects):
    if not any(FIELD in effect for effect in nested_effects(effects)):
        return None
    program = host.semantics.get(item.semantic_key) if item.semantic_key else None
    try:
        required = program_dependencies(program) if program is not None else ()
        if (
            not required
            or not set(required).issubset(program.capability_dependencies)
            or not host.semantic_program_is_current_trusted(program)
            or item.kind not in {"triggered_ability", "triggered_ability_copy"}
            or item.targets
            or item.context.get("event") not in {"permanent.enter", EVENT}
            or tuple(thaw_value(FrozenMap(eff)) for eff in effects) != (instruction(),)
        ):
            raise ValueError("Tap enchanted permanent lost its original Aura entry trigger")
    except (TypeError, ValueError, KeyError) as exc:
        raise GameRuleError(str(exc)) from exc
    source = host.state.cards.get(item.source_object_id) if item.source_object_id else None
    target = _resolve_target(host, source, item.context, source_object_id=item.source_object_id)
    if target is None or target.zone != "battlefield" or target.phased_out:
        return []
    result = [{"op": "tap", "card": target.ref}]
    row = host._public_object_query_result(target, _maximum_layer=None)
    if "equipment" in row.subtypes:
        result.append({"op": "unattach", "source": target.ref})
    return result
