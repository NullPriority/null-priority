"""Lower exact Enchant and targeted Equipment attachment operands."""

from quorune.characteristic_evaluation import type_parts
from quorune.object_predicate import ObjectQuerySpec

from . import targets
from .context import PackError
from .predicates import lower_object_predicate


_ENCHANT_HANDLER = "ability.static.enchant.v1"
_ENCHANT_CAPABILITY = "attachment.aura.simple_object"
_ENCHANT_COVERAGE = {"generated_oracle_ir", "runtime_static_handler", "enchant"}
_ATTACH_TEMPLATE = "fixed-source-equipment-attach-trigger-v1"
_ATTACH_CAPABILITIES = {
    "attachment.action.fixed_source",
    "target.revalidate_resolution",
    "trigger.event.normalized_zone_change",
    "trigger.placement.apnap",
}
_ENCHANT_CONTROLLERS = {"any": "any", "you": "context_controller"}


def _face_source_node(context, ability, kind):
    if context.current_face is None or context.current_face.face_id != "front" or not context.is_current_face(ability):
        return False
    prefix = f"{context.record.oracle_id}:{kind}:front:n"
    key = ability.key
    number = key.removeprefix(prefix)
    return (
        key.startswith(prefix)
        and number.isascii()
        and number.isdecimal()
        and number[0] != "0"
        and len(number) <= 10
        and int(number) <= 2**32 - 1
        and ability.provenance.get("face_id") == "front"
    )


def _version_one(value):
    return type(value) is int and value == 1


def lower_enchant(context, ability):
    """Lower the sole supported Enchant restriction, including its original ability ID."""
    handlers = ability.handlers
    authored_enchant = any(handler.get("handler_id") == _ENCHANT_HANDLER for handler in handlers)
    if not authored_enchant and _ENCHANT_CAPABILITY not in ability.capability_dependencies:
        return None

    if not _face_source_node(context, ability, "static"):
        raise PackError("Aura requires one exact source-bound Enchant fragment")
    types, subtypes, _ = type_parts(context.current_face.type_line)
    if (
        context.schema_version not in {3, 4}
        or types != {"enchantment"}
        or "aura" not in subtypes
        or subtypes.intersection({"equipment", "fortification"})
        or ability.provenance.get("template_id") != "printed-keyword-list-v1"
        or ability.event != "continuous"
        or ability.active_zone != "battlefield"
        or ability.requires_arbiter
        or ability.trust_level != "trusted"
        or ability.event_condition is not None
        or ability.trigger_limit is not None
        or ability.cost_schema is not None
        or ability.destination is not None
        or ability.effects
        or len(handlers) != 1
        or set(ability.coverage) != _ENCHANT_COVERAGE
        or set(ability.capability_dependencies) != {_ENCHANT_CAPABILITY}
    ):
        raise PackError("Aura requires one exact source-bound Enchant fragment")

    handler = handlers[0]
    fragment = handler.get("fragment")
    value = fragment.get("value") if isinstance(fragment, dict) else None
    relation = value.get("controller_relation") if isinstance(value, dict) else None
    subject = value.get("object_kind") if isinstance(value, dict) else None
    if (
        not (subject == "creature" or subject == "land" and context.schema_version == 4)
        or type(relation) is not str
        or relation not in _ENCHANT_CONTROLLERS
        or not _version_one(handler.get("schema_version"))
        or not _version_one(value.get("schema_version"))
        or handler != {
            "handler_id": _ENCHANT_HANDLER,
            "schema_version": 1,
            "event": "continuous",
            "fragment": {
                "kind": "enchant",
                "value": {"schema_version": 1, "object_kind": subject, "controller_relation": relation},
            },
        }
    ):
        raise PackError("Enchant restriction is outside the admitted creature or land domain")

    target = ability.target_schema
    if (
        not isinstance(target, dict)
        or not _version_one(target.get("count"))
        or target.get("source_exclusion") is not True
        or target != {
            "count": 1,
            "source_exclusion": True,
            "controller": relation,
            "zones": ["battlefield"],
            "categories": ["permanent"],
            "types_all": [subject],
        }
    ):
        raise PackError("The Aura target does not match its compiled Enchant restriction")

    predicate = lower_object_predicate(
        ObjectQuerySpec(types_all=(subject,)).to_dict(),
        zones=["battlefield"],
        controller=_ENCHANT_CONTROLLERS[relation],
        exclude_source=True,
    )
    return {"ability": ability.key, "predicate": predicate}


def controlled_creature_equipment_payload(context):
    """Shared result after the activation or trigger owner proves its complete source shape."""
    return targets.lower(context, targets.EQUIP_CREATURE), [{"op": "attach_source", "target": 0}]


def lower_attachment_trigger(context, ability):
    """Supply a Maul-shaped targeted self-entry payload to the ordinary trigger lowerer."""
    if ability.provenance.get("template_id") != _ATTACH_TEMPLATE:
        return None
    if not _face_source_node(context, ability, "trigger"):
        raise PackError("Equipment entry attachment is outside the exact targeted self-entry profile")
    types, subtypes, _ = type_parts(context.current_face.type_line)
    target = ability.target_schema
    if (
        context.schema_version not in {3, 4}
        or types != {"artifact"}
        or "equipment" not in subtypes
        or subtypes.intersection({"aura", "fortification"})
        or ability.event != "permanent.enter.self"
        or ability.active_zone != "battlefield"
        or ability.requires_arbiter
        or ability.trust_level != "trusted"
        or ability.event_condition is not None
        or ability.trigger_limit is not None
        or ability.cost_schema is not None
        or ability.destination is not None
        or ability.handlers
        or "current_ability_fragment_required" not in ability.coverage
        or set(ability.capability_dependencies) != _ATTACH_CAPABILITIES
        or not isinstance(target, dict)
        or not _version_one(target.get("count"))
        or target.get("creature") is not True
        or target != targets.EQUIP_CREATURE
        or tuple(ability.effects) != ({
            "op": "attach",
            "source": "$source.zone_object",
            "target": "$target.0",
            "attachment_kind": "equipment",
        },)
    ):
        raise PackError("Equipment entry attachment is outside the exact targeted self-entry profile")
    return controlled_creature_equipment_payload(context)
