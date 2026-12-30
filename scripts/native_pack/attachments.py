"""Lower exact Enchant and targeted Equipment attachment operands."""

from quorune.characteristic_evaluation import type_parts
from quorune.enchant_spec import AuraEnchantSubject, TypedEnchantSpec
from quorune.object_predicate import ObjectQuerySpec
from quorune.umbra_armor_model import UmbraArmorSpec

from . import targets
from .context import PackError, is_version_one
from .predicates import lower_object_predicate


_ENCHANT_HANDLER = "ability.static.enchant.v1"
_ENCHANT_CAPABILITY = "attachment.aura.simple_object"
_PLAYER_ENCHANT_HANDLER = "ability.static.enchant.typed.v2"
_PLAYER_ENCHANT_CAPABILITY = "attachment.aura.typed_restriction"
_ENCHANT_COVERAGE = {"generated_oracle_ir", "runtime_static_handler", "enchant"}
_ATTACH_TEMPLATE = "fixed-source-equipment-attach-trigger-v1"
_CONTROLLED_SET_TEMPLATE = "fixed-typed-effect-step-trigger-v1"
_CONTROLLED_SET_OPERATION = "choose_controlled_attachment_set"
_CONTROLLED_SET_EFFECT = {"op": _CONTROLLED_SET_OPERATION, "schema_version": 1, "target": "$target.0"}
_CONTROLLED_SET_CONDITION = {"all": [
    {"field": "player", "op": "eq", "value": "$source.controller"},
    {"field": "step", "op": "eq", "value": "beginning_combat"},
]}
_CONTROLLED_SET_CAPABILITIES = {
    "attachment.action.controlled_set_to_target", "attachment.action.fixed_source",
    "attachment.aura.typed_restriction", "target.revalidate_resolution",
    "trigger.effect.fixed_event", "trigger.placement.apnap",
}
_CONTROLLED_SET_COVERAGE = {
    "generated_oracle_ir", "triggered_ability", "current_ability_fragment_required",
    "cr-603-handling-triggered-abilities", "fixed-typed-event-effect-trigger", "controlled-attachment-set",
}
_ATTACH_AND_GRANT_TEMPLATE = "bound-effect-program-v1"
_ATTACH_EFFECT = {
    "op": "attach",
    "source": "$source.zone_object",
    "target": "$target.0",
    "attachment_kind": "equipment",
}
_FIRST_STRIKE_EFFECT = {
    "op": "grant_keyword_until_end_of_turn",
    "card": "$target.0",
    "keyword": "First Strike",
}
_ATTACH_CAPABILITIES = {
    "attachment.action.fixed_source",
    "target.revalidate_resolution",
    "trigger.event.normalized_zone_change",
    "trigger.placement.apnap",
}
_ATTACH_AND_GRANT_CAPABILITIES = _ATTACH_CAPABILITIES | {
    "combat.damage.participation.strike_steps",
    "continuous.resolution.fixed_characteristics_until_end_of_turn",
    "resolution.effect_program.bound_references",
    "resolution.effect_program.closed_components",
}
_ATTACH_AND_GRANT_COVERAGE = {
    "generated_oracle_ir", "triggered_ability", "current_ability_fragment_required",
    "cr-603-handling-triggered-abilities", "trigger-event-normalized-zone-change",
    "closed-effect-program", "bound-effect-program", "cr-701-3-attach",
    "cr-611-continuous-effects", "cr-115-targets", "first-strike",
}
_LEGENDARY_ATTACH_TEMPLATE = "fixed-source-equipment-restricted-attach-trigger-v1"
_LEGENDARY_ATTACH_TARGETS = {
    "categories": ["permanent"], "controller_relation": "you", "count": 1,
    "supertypes_any": ["legendary"], "types_any": ["creature"], "zones": ["battlefield"],
}
_LEGENDARY_ATTACH_CAPABILITIES = _ATTACH_CAPABILITIES | {"target.permanent.characteristic_predicate"}
_LEGENDARY_ATTACH_COVERAGE = {
    "generated_oracle_ir", "triggered_ability", "current_ability_fragment_required",
    "cr-603-handling-triggered-abilities", "trigger-event-normalized-zone-change", "cr-701-3-attach",
}
_TARGETED_ENTRY_EFFECT = {
    "attachment_kind": "equipment", "op": "attach",
    "source": "$target_group.target_0", "target": "$event.entry_object", "targeted_equipment_version": 1,
}
_TARGETED_ENTRY_TARGETS = {"groups": [{
    "categories": ["permanent"], "controller_relation": "you", "id": "target_0",
    "subtypes_any": ["equipment"], "up_to": 1, "zones": ["battlefield"],
}]}
_TARGETED_ENTRY_CONDITION = {"any": [
    {"field": "card", "op": "eq", "value": "$source.ref"},
    {"all": [
        {"field": "subtypes", "op": "contains_any", "value": ["cat"]},
        {"field": "controller", "op": "eq", "value": "$source.controller"},
        {"field": "card", "op": "ne", "value": "$source.ref"},
    ]},
]}
_TARGETED_ENTRY_CAPABILITIES = _ATTACH_CAPABILITIES | {
    "attachment.action.targeted_equipment", "trigger.effect.fixed_event", "trigger.event.qualified_zone_change",
}
_TARGETED_ENTRY_COVERAGE = {
    "generated_oracle_ir", "triggered_ability", "current_ability_fragment_required",
    "cr-603-handling-triggered-abilities", "fixed-typed-event-effect-trigger",
    "trigger-event-normalized-zone-change", "cr-701-3-attach", "cr-115-targets",
}
_ENCHANT_CONTROLLERS = {"any": "any", "you": "context_controller"}


_UMBRA_HANDLER = "ability.static.umbra_armor.v1"
_UMBRA_CAPABILITIES = {"ability.umbra_armor.fragment", "permanent.destroy.umbra_armor"}
_UMBRA_COVERAGE = {"generated_oracle_ir", "runtime_static_handler", "umbra_armor_source_fragment", "umbra armor"}
_UMBRA_EVENT = "characteristics.evaluate"


def lower_umbra(context, ability):
    if not any(handler.get("handler_id") == _UMBRA_HANDLER for handler in ability.handlers):
        return None
    if context.schema_version != 6 or not _face_source_node(context, ability, "static"):
        raise PackError("Umbra armor requires its verified V6 front Aura source")
    types, subtypes, _ = type_parts(context.current_face.type_line)
    if (
        types != {"enchantment"} or "aura" not in subtypes
        or ability.provenance.get("template_id") != "umbra-armor-source-fragment-v1"
        or ability.event != _UMBRA_EVENT or ability.active_zone != "battlefield"
        or ability.requires_arbiter or ability.trust_level != "trusted"
        or ability.event_condition is not None or ability.trigger_limit is not None
        or ability.target_schema is not None or ability.cost_schema is not None
        or ability.destination is not None or ability.effects or len(ability.handlers) != 1
        or set(ability.capability_dependencies) != _UMBRA_CAPABILITIES
        or set(ability.coverage) != _UMBRA_COVERAGE
    ):
        raise PackError("Umbra armor source omits a required identity, type, or compiled qualifier")
    handler = ability.handlers[0]
    spec = (handler.get("fragment") or {}).get("value")
    try:
        exact = UmbraArmorSpec.from_dict(spec)
    except (TypeError, ValueError) as error:
        raise PackError("Umbra armor must retain an exact admitted effect fragment") from error
    if not _version_one(handler.get("schema_version")) or handler != {
        "handler_id": _UMBRA_HANDLER,
        "schema_version": 1,
        "event": _UMBRA_EVENT,
        "fragment": {"kind": "umbra_armor", "value": exact.to_dict()},
    }:
        raise PackError("Umbra armor handler contains an unrepresented field")
    return {"kind": "umbra_armor"}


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


_version_one = is_version_one


def _lower_player_enchant(context, ability):
    if context.schema_version < 6 or not _face_source_node(context, ability, "static"):
        raise PackError("Enchant player requires a verified current typed Aura source")
    types, subtypes, _ = type_parts(context.current_face.type_line)
    expected = TypedEnchantSpec(AuraEnchantSubject.PLAYER)
    handler, = ability.handlers if len(ability.handlers) == 1 else ({},)
    if (
        types != {"enchantment"} or "aura" not in subtypes or subtypes.intersection({"equipment", "fortification"})
        or ability.provenance.get("template_id") != "printed-keyword-list-v1"
        or ability.event != "continuous" or ability.active_zone != "battlefield"
        or ability.requires_arbiter or ability.trust_level != "trusted"
        or ability.event_condition is not None or ability.trigger_limit is not None
        or ability.cost_schema is not None or ability.destination is not None or ability.effects
        or set(ability.coverage) != _ENCHANT_COVERAGE
        or set(ability.capability_dependencies) != {_PLAYER_ENCHANT_CAPABILITY}
        or not _version_one(handler.get("schema_version"))
        or handler != {
            "handler_id": _PLAYER_ENCHANT_HANDLER, "schema_version": 1, "event": "continuous",
            "fragment": {"kind": "enchant_typed", "value": expected.to_dict()},
        }
        or ability.target_schema != expected.target_schema()
        or not _version_one((ability.target_schema or {}).get("count"))
    ):
        raise PackError("Enchant player requires its exact printed restriction and target domain")
    return {"ability": ability.key, "player": "any"}


def lower_enchant(context, ability):
    """Lower the sole supported Enchant restriction, including its original ability ID."""
    handlers = ability.handlers
    if any(handler.get("handler_id") == _PLAYER_ENCHANT_HANDLER for handler in handlers):
        if isinstance(ability.target_schema, dict) and ability.target_schema.get("subtypes_any") == ["forest"]:
            from .entry_extensions import lower_enchant_forest
            return lower_enchant_forest(context, ability)
        return _lower_player_enchant(context, ability)
    authored_enchant = any(handler.get("handler_id") == _ENCHANT_HANDLER for handler in handlers)
    if not authored_enchant and _ENCHANT_CAPABILITY not in ability.capability_dependencies:
        return None

    if not _face_source_node(context, ability, "static"):
        raise PackError("Aura requires one exact source-bound Enchant fragment")
    types, subtypes, _ = type_parts(context.current_face.type_line)
    if (
        context.schema_version not in {3, 4, 5, 6}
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
        not (subject == "creature" or subject == "land" and context.schema_version >= 4)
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
    """Lower verified triggered attachment choices and source-bound self-entry attachment."""
    template = ability.provenance.get("template_id")
    if ability.effects and ability.effects[0].get("op") == _CONTROLLED_SET_OPERATION:
        if (
            context.schema_version < 6 or template != _CONTROLLED_SET_TEMPLATE
            or not _face_source_node(context, ability, "trigger")
            or ability.event != "step.begin" or ability.active_zone != "battlefield"
            or ability.event_condition != _CONTROLLED_SET_CONDITION
            or ability.target_schema != targets.PERMANENT_OR_PLAYER
            or not _version_one(ability.target_schema.get("count"))
            or ability.requires_arbiter or ability.trust_level != "trusted"
            or ability.trigger_limit is not None or ability.cost_schema is not None
            or ability.destination is not None or ability.handlers
            or len(ability.effects) != 1 or ability.effects[0] != _CONTROLLED_SET_EFFECT
            or not _version_one(ability.effects[0].get("schema_version"))
            or set(ability.capability_dependencies) != _CONTROLLED_SET_CAPABILITIES
            or set(ability.coverage) != _CONTROLLED_SET_COVERAGE
        ):
            raise PackError("Controlled attachment set lacks its exact beginning-of-combat source and target")
        return targets.lower(context, ability.target_schema), [{"op": "controlled_attachment_set", "target": 0}]
    attach_and_grant = (
        context.schema_version >= 5 and template == _ATTACH_AND_GRANT_TEMPLATE
        and bool(ability.effects) and ability.effects[0].get("op") == "attach"
    )
    restricted = context.schema_version == 6 and template == _LEGENDARY_ATTACH_TEMPLATE
    if template != _ATTACH_TEMPLATE and not (attach_and_grant or restricted):
        return None
    if not _face_source_node(context, ability, "trigger"):
        raise PackError("Equipment entry attachment is outside the exact targeted self-entry profile")
    types, subtypes, _ = type_parts(context.current_face.type_line)
    target = ability.target_schema
    if (
        context.schema_version not in {3, 4, 5, 6}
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
        or not isinstance(target, dict)
        or not _version_one(target.get("count"))
        or target != (_LEGENDARY_ATTACH_TARGETS if restricted else targets.EQUIP_CREATURE)
        or (not restricted and target.get("creature") is not True)
    ):
        raise PackError("Equipment entry attachment is outside the exact targeted self-entry profile")

    if restricted:
        if (set(ability.capability_dependencies) != _LEGENDARY_ATTACH_CAPABILITIES
                or set(ability.coverage) != _LEGENDARY_ATTACH_COVERAGE
                or tuple(ability.effects) != (_ATTACH_EFFECT,)):
            raise PackError("Legendary entry attachment lacks its exact complete source")
        predicate = lower_object_predicate(
            ObjectQuerySpec(zones=("battlefield",), types_all=("creature",), supertypes_all=("legendary",)).to_dict(),
            controller="context_controller",
        )
        return [{"object": {"predicate": predicate}}], [{"op": "attach_source", "target": 0}]

    target_requirements, operations = controlled_creature_equipment_payload(context)
    if not attach_and_grant:
        if (set(ability.capability_dependencies) != _ATTACH_CAPABILITIES
                or tuple(ability.effects) != (_ATTACH_EFFECT,)):
            raise PackError("Equipment entry attachment is outside the exact targeted self-entry profile")
        return target_requirements, operations

    if (set(ability.capability_dependencies) != _ATTACH_AND_GRANT_CAPABILITIES
            or set(ability.coverage) != _ATTACH_AND_GRANT_COVERAGE
            or tuple(ability.effects) != (_ATTACH_EFFECT, _FIRST_STRIKE_EFFECT)):
        raise PackError("Equipment entry attachment must retain its complete ordered first strike grant")
    from .instructions import lower as lower_instruction

    grant = lower_instruction(context.for_instruction(1), ability.effects[1], target_requirements)
    if grant is None:
        raise PackError("Equipment entry attachment lacks its verified temporary first strike instruction")
    return target_requirements, [*operations, grant]


def lower_targeted_entry_attachment(context, node, requirements):
    """Convert one optional announced Equipment and an independently sealed Cat arrival."""
    if node.get("op") != "attach" or "targeted_equipment_version" not in node:
        return None
    ability = context.current_ability
    predicate = lower_object_predicate(
        ObjectQuerySpec(zones=("battlefield",), subtypes_any=("equipment",)).to_dict(),
        controller="context_controller",
    )
    if (
        context.schema_version != 6 or not _face_source_node(context, ability, "trigger")
        or ability.event != "permanent.enter" or ability.active_zone != "battlefield"
        or ability.provenance.get("template_id") != "fixed-typed-effect-public-zone-trigger-v1"
        or ability.event_condition != _TARGETED_ENTRY_CONDITION
        or ability.target_schema != _TARGETED_ENTRY_TARGETS
        or ability.requires_arbiter or ability.trust_level != "trusted"
        or ability.trigger_limit is not None or ability.cost_schema is not None or ability.destination is not None
        or ability.handlers or tuple(ability.effects) != (_TARGETED_ENTRY_EFFECT,)
        or not _version_one(node.get("targeted_equipment_version")) or node != _TARGETED_ENTRY_EFFECT
        or set(ability.capability_dependencies) != _TARGETED_ENTRY_CAPABILITIES
        or set(ability.coverage) != _TARGETED_ENTRY_COVERAGE
        or requirements != [{"object": {"predicate": predicate}}]
    ):
        raise PackError("Entry attachment needs its exact optional Equipment and sealed Cat entry")
    return {"op": "attach_target_to_entry", "equipment": 0}
