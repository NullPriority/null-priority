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
from .rdup_2_common import validate_trigger_program
from .rdup_4_common import validate_bound_trigger_program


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
    error = "Tap enchanted permanent and unattach Equipment requires its exact Aura entry trigger"
    if program.event_condition is not None:
        raise ValueError(error)
    deps = validate_trigger_program(
        program,
        event=EVENT,
        event_condition={},
        expected_effects=(instruction(),),
        dependencies=DEPENDENCIES,
        error=error,
    )
    if type(program.effects[0].get(FIELD)) is not int:
        raise ValueError(error)
    return deps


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
    error_message = "Tap enchanted permanent lost its original Aura entry trigger"
    validate_bound_trigger_program(
        host,
        item,
        effects,
        program_dependencies_fn=program_dependencies,
        expected_effects=(instruction(),),
        error_message=error_message,
    )
    try:
        if item.targets or item.context.get("event") not in {"permanent.enter", EVENT}:
            raise ValueError(error_message)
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
