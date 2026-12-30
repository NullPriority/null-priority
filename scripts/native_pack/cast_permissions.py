"""Authenticated single-face cast timing and fixed graveyard-price authoring."""

from quorune.compiler.oracle_source_text import without_parenthetical_reminder
from quorune.compiler.counter_templates import is_intrinsically_uncounterable_spell
from quorune.compiler.casting_activation_metadata_templates import static_self_zone_cast_permission_handler
from quorune.flashback import FLASHBACK_HANDLER_ID, FixedManaFlashbackSpec
from quorune.overload_model import OVERLOAD_CAPABILITY, FixedManaOverloadSpec, overload_body_fingerprint
from quorune.semantic_runtime.cast_permissions import FLASH_CAST_PERMISSION_HANDLER_ID
from quorune.semantic_runtime.casting_activation_metadata import (
    SELF_PUBLIC_ZONE_CAST_PERMISSION_CAPABILITY,
    SELF_PUBLIC_ZONE_CAST_PERMISSION_HANDLER_ID,
    SELF_ZONE_CAST_PERMISSION_EVENT,
    SelfPublicZoneCastPermissionHandler,
)

from quorune.stack_resolution_authority_model import INTRINSIC_COUNTER_PROHIBITION_TEMPLATE

from .context import COLORS, PackError


FLASH_CAPABILITY = "timing.cast.printed_flash"
FLASHBACK_CAPABILITY = "casting.flashback.fixed_mana"
FLASH_DESCRIPTOR = {
    "event": "cast.permission",
    "handler_id": FLASH_CAST_PERMISSION_HANDLER_ID,
    "permission": {"schema_version": 1, "scope": "this_face", "timing": "instant"},
    "schema_version": 1,
}
CAST_PERMISSION_HANDLERS = {
    FLASH_CAST_PERMISSION_HANDLER_ID, FLASHBACK_HANDLER_ID, SELF_PUBLIC_ZONE_CAST_PERMISSION_HANDLER_ID,
}


def lower(context, ability):
    """Return one source-verified permission or defer unrelated components."""
    if context.schema_version < 5:
        return None
    if (context.schema_version >= 6
            and ability.provenance.get("template_id") == INTRINSIC_COUNTER_PROHIBITION_TEMPLATE):
        return _intrinsic_counter_prohibition(context, ability)
    rows = [row for row in ability.handlers if row.get("handler_id") in CAST_PERMISSION_HANDLERS]
    if not rows:
        return None

    if (len(rows) != 1 or len(ability.handlers) != 1
            or ability.trust_level != "trusted" or ability.requires_arbiter
            or context.current_face is None or context.current_face.face_id != "front"
            or ability.effects or ability.target_schema is not None
            or ability.cost_schema is not None or ability.event_condition is not None
            or ability.destination is not None or ability.trigger_limit is not None):
        raise PackError("Native cast permission requires a single closed face-local authority")
    descriptor, = rows
    if descriptor["handler_id"] == FLASH_CAST_PERMISSION_HANDLER_ID:
        return _printed_flash(context, ability, descriptor)
    if descriptor["handler_id"] == SELF_PUBLIC_ZONE_CAST_PERMISSION_HANDLER_ID:
        return _self_public_cast(context, ability, descriptor)
    return _fixed_flashback(context, ability, descriptor)


def _intrinsic_counter_prohibition(context, ability):
    face = context.current_face
    span = ability.provenance.get("source_span") or {}
    start, end, line = span.get("start"), span.get("end"), span.get("line")
    if (face is None or face.face_id != "front" or context.record.layout != "normal"
            or context.record.faces or not context.is_current_face(ability)
            or type(start) is not int or type(end) is not int or type(line) is not int
            or not 0 <= start < end <= len(face.oracle_text)
            or line != face.oracle_text.count("\n", 0, start) + 1
            or ability.ability_id != f"static:front:n{line}"
            or ability.key != f"{context.record.oracle_id}:{ability.ability_id}"
            or ability.event != "continuous" or ability.active_zone != "stack"
            or ability.trust_level != "trusted" or ability.requires_arbiter
            or ability.effects or ability.handlers or ability.target_schema is not None
            or ability.cost_schema is not None or ability.event_condition is not None
            or ability.destination is not None or ability.trigger_limit is not None
            or set(ability.capability_dependencies) != {"stack.counter.prohibition.intrinsic"}
            or set(ability.coverage) != {"generated_oracle_ir", "activated_ability", "counter"}):
        raise PackError("Intrinsic counter prohibition requires its exact face-local stack declaration")
    text = face.oracle_text
    line_start = text.rfind("\n", 0, start) + 1
    line_end = text.find("\n", start)
    line_end = len(text) if line_end < 0 else line_end
    if (start != line_start or end != line_end
            or not is_intrinsically_uncounterable_spell(without_parenthetical_reminder(text[start:end]))):
        raise PackError("Intrinsic counter prohibition does not match the complete printed line")
    return {"kind": "cast_permission", "permission": {"kind": "cannot_be_countered"}}


def _printed_flash(context, ability, descriptor):
    span = ability.provenance.get("source_span") or {}
    start, end = span.get("start"), span.get("end")
    text = context.current_face.oracle_text
    line = span.get("line")
    if (type(line) is not int or line <= 0 or type(start) is not int or type(end) is not int
            or not 0 <= start < end <= len(text)
            or without_parenthetical_reminder(text[start:end]).casefold() != "flash"
            or ability.ability_id != f"static:front:n{line}:flash"
            or ability.event != "cast.permission" or ability.active_zone != "playable"
            or ability.provenance.get("template_id") != "printed-flash-cast-permission-v1"
            or set(ability.capability_dependencies) != {FLASH_CAPABILITY}
            or descriptor != FLASH_DESCRIPTOR):
        raise PackError("Printed Flash timing does not match the stock single-face source row")
    return {"kind": "cast_permission", "permission": {"kind": "printed_flash"}}


def _fixed_flashback(context, ability, descriptor):
    if (ability.event != "cast.cost" or ability.active_zone != "all"
            or ability.provenance.get("template_id") != "ordinary-fixed-mana-flashback-v1"
            or set(ability.capability_dependencies) != {FLASHBACK_CAPABILITY}
            or set(descriptor) != {"event", "handler_id", "schema_version", "flashback",
                                   "requires_complete_card_program"}
            or descriptor["event"] != "cast.cost" or type(descriptor["schema_version"]) is not int
            or descriptor["schema_version"] != 1
            or descriptor["requires_complete_card_program"] is not True):
        raise PackError("Flashback requires the trusted fixed-mana cast-cost carrier")
    try:
        proof = FixedManaFlashbackSpec.from_dict(descriptor["flashback"])
    except ValueError as error:
        raise PackError(str(error)) from error

    line = proof.line_index + 1
    oracle_lines = context.current_face.oracle_text.splitlines()
    price = proof.to_dict()["mana_cost"]
    if (proof.to_dict() != descriptor["flashback"] or proof.life_payment is not None
            or proof.owned_commander_reduction or any(value > 65535 for value in price.values())
            or line > len(oracle_lines) or oracle_lines[line - 1] != proof.oracle_line
            or (ability.provenance.get("source_span") or {}).get("line") != line
            or ability.ability_id != f"static:front:n{line}"):
        raise PackError("Flashback is outside the bound fixed-mana-only source line")
    return {
        "kind": "cast_permission",
        "permission": {
            "kind": "flashback",
            "mana": {"generic": price["GENERIC"], "colored": [price[color] for color in COLORS]},
        },
    }


def _self_public_cast(context, ability, descriptor):
    span = ability.provenance.get("source_span") or {}
    start, end, line = span.get("start"), span.get("end"), span.get("line")
    text = context.current_face.oracle_text
    if (type(line) is not int or line <= 0 or type(start) is not int or type(end) is not int
            or not 0 <= start < end <= len(text) or ability.ability_id != f"static:front:n{line}"
            or ability.event != SELF_ZONE_CAST_PERMISSION_EVENT or ability.active_zone != "all"
            or ability.provenance.get("template_id") != "self-public-zone-cast-v1"
            or set(ability.capability_dependencies) != {SELF_PUBLIC_ZONE_CAST_PERMISSION_CAPABILITY}):
        raise PackError("Public-zone cast permission must bind its exact source and face")
    try:
        SelfPublicZoneCastPermissionHandler().validate(descriptor)
    except ValueError as error:
        raise PackError(str(error)) from error
    verified = static_self_zone_cast_permission_handler(without_parenthetical_reminder(text[start:end]))
    if verified != ("self-public-zone-cast-v1", descriptor, SELF_PUBLIC_ZONE_CAST_PERMISSION_CAPABILITY):
        raise PackError("Public-zone cast permission does not match its source line")
    return {"kind": "cast_permission", "permission": {
        "kind": "printed_public_zones", "zones": descriptor["source_zones"],
    }}


def overload_price(context, ability):
    """Verify the shared stock price and both actual authored spell bodies."""
    raw = ability.cost_schema
    if context.schema_version < 5 or not isinstance(raw, dict) or "overload" not in raw:
        return None
    face = context.current_face
    if (set(raw) != {"overload"} or face is None or face.face_id != "front"
            or context.record.layout != "normal" or context.record.faces):
        raise PackError("Overload needs its exact fixed single-face price envelope")
    try:
        proof = FixedManaOverloadSpec.from_dict(raw["overload"])
    except ValueError as error:
        raise PackError(str(error)) from error
    normal_id = f"spell:{face.face_id}"
    alternate_id = f"{normal_id}:overload"
    matching = {candidate.ability_id: candidate for candidate in context.program.abilities
                if context.is_current_face(candidate) and candidate.ability_id in {normal_id, alternate_id}}
    if set(matching) != {normal_id, alternate_id} or ability.ability_id not in matching:
        raise PackError("Overload lost its exact normal or alternate spell source slot")
    normal, alternate = matching[normal_id], matching[alternate_id]
    for candidate in (normal, alternate):
        if (candidate.key != f"{context.record.oracle_id}:{candidate.ability_id}"
                or candidate.cost_schema != raw or candidate.event != "resolve" or candidate.active_zone != "stack"
                or candidate.destination != "graveyard" or candidate.handlers or not candidate.effects
                or candidate.trust_level != "trusted" or candidate.requires_arbiter
                or OVERLOAD_CAPABILITY not in candidate.capability_dependencies):
            raise PackError("Overload source slots have different authored price or scope")
    if (not isinstance(normal.target_schema, dict) or "modes" in normal.target_schema
            or alternate.target_schema is not None
            or overload_body_fingerprint(normal.effects, normal.target_schema) != proof.normal_fingerprint
            or overload_body_fingerprint(alternate.effects, alternate.target_schema) != proof.overloaded_fingerprint
            or any(amount > 65535 for amount in proof.requirements.values())):
        raise PackError("Overload requires exact targeted and untargeted native bodies")
    return {"generic": proof.requirements["GENERIC"],
            "colored": [proof.requirements[color] for color in COLORS]}


def overload_mana(context, ability):
    if not ability.ability_id.endswith(":overload"):
        return None
    return overload_price(context, ability)
