from __future__ import annotations

"""Closed source-attachment action grammar shared by compiler and runtime catalogs."""

from dataclasses import dataclass
import re
from typing import Any, Mapping

from ..creature_subtypes import canonical_creature_subtype
from ..event_counter_reference import EVENT_ENTRY_OBJECT


FIXED_SOURCE_ATTACHMENT_CAPABILITY = "attachment.action.fixed_source"
TARGETED_EQUIPMENT_CAPABILITY = "attachment.action.targeted_equipment"
TARGETED_EQUIPMENT_VERSION = "targeted_equipment_version"
EQUIPMENT_SET_VERSION = 3
EQUIPMENT_SET_CAPABILITY = "attachment.action.optional_equipment_set"


def equipment_set_effect():
    return {"op": "attach", "attachment_kind": "equipment", "source": "$targets",
            "target": "$source.zone_object", TARGETED_EQUIPMENT_VERSION: EQUIPMENT_SET_VERSION}



CONTROLLED_ATTACHMENT_PAIR_VERSION = 2
CONTROLLED_ATTACHMENT_PAIR_CAPABILITY = "attachment.action.controlled_aura_or_equipment"
TARGETED_EQUIPMENT_SOURCE = "$target_group.target_0"
TARGETED_EQUIPMENT_RECIPIENT = "$target_group.target_1"
_TARGETED_EQUIPMENT_RECIPIENTS = (TARGETED_EQUIPMENT_RECIPIENT, "$source.zone_object", EVENT_ENTRY_OBJECT)
ENTRY_ATTACHMENT_CAPABILITY = "attachment.action.entry_equipment"
ENTERING_EQUIPMENT_TARGET_CAPABILITY = "attachment.action.entering_equipment_to_target"
ENTRY_ATTACHMENT_VERSION = "entry_attachment_version"
ENTRY_AURA_REATTACHMENT_CAPABILITY = "attachment.action.optional_entry_aura_reattachment"
ENTRY_AURA_REATTACHMENT_TEMPLATE = "optional-source-aura-reattachment-on-creature-entry-v1"
ENTRY_AURA_REATTACHMENT_VARIANT = "any_creature_entry_source_aura_reattachment"
ENTRY_AURA_REATTACHMENT_VERSION = 3
ENTRY_ATTACHMENT_EVENTS = frozenset({"permanent.enter", "creature.enter"})
FIXED_RESTRICTED_EQUIP_CAPABILITY = "attachment.equip.fixed_restricted"
PLANESWALKER_EQUIP_CAPABILITY = "attachment.equip.planeswalker"
EQUIP_SEMANTIC_KEY = "builtin:equip"
PLANESWALKER_EQUIP_SEMANTIC_KEY = "builtin:equip-planeswalker"
PLANESWALKER_EQUIP_RESULT = "planeswalker_equip_version"
FIXED_NONMANA_EQUIP_CAPABILITY = "attachment.equip.fixed_nonmana"
LIVING_WEAPON_CAPABILITY = "trigger.keyword.living_weapon"
FOR_MIRRODIN_CAPABILITY = "trigger.keyword.for_mirrodin"
JOB_SELECT_CAPABILITY = "trigger.keyword.job_select"
CREATE_AND_ATTACH = "create_token_then_attach_source"
ATTACH_CREATED_TOKEN = "attach_source_to_created_token"
OPTIONAL_CREATED_TOKEN_ATTACHMENT_VERSION = 2
OPTIONAL_CREATED_TOKEN_ATTACHMENT_CAPABILITY = "attachment.action.optional_second_cast_created_token"
OPTIONAL_CREATED_TOKEN_ATTACHMENT_TEMPLATE = "second-cast-prowess-token-optional-attachment-v1"
OPTIONAL_CREATED_TOKEN_TEXT = "Create a 1/1 white Monk creature token with prowess."
CREATED_TOKEN_ATTACHMENT_DEPENDENCIES = (
    "token.creation.fixed_definition",
    FIXED_SOURCE_ATTACHMENT_CAPABILITY,
)


CREATE_AND_OFFER_ENTRY_AURA = "create_token_then_offer_entry_aura_attachment"
OFFER_ENTRY_AURA_ATTACHMENT = "offer_entry_aura_attachment_to_created_token"
CHOOSE_ENTRY_AURA_RECIPIENT = "choose_entry_aura_created_token"
CREATED_ENTRY_AURA_ATTACHMENT_DEPENDENCIES = (
    *CREATED_TOKEN_ATTACHMENT_DEPENDENCIES,
    "trigger.event.normalized_zone_change",
    "effect.choice.optional_fixed",
)


def controlled_enchantment_entry(event, zone, condition) -> bool:
    from ..replacement.immutable import thaw_value

    return (event, zone) == ("permanent.enter", "battlefield") and thaw_value(condition) == {
        "all": [
            {"field": "controller", "op": "eq", "value": "$source.controller"},
            {"field": "types", "op": "contains_any", "value": ["enchantment"]},
        ],
    }


def validate_created_entry_aura_attachment(effect: Mapping[str, Any], *, resolved: bool = False) -> tuple[str, ...]:
    """Validate one creation with the original public entrant as the Aura."""
    from ..created_token_counter_model import validate_single_created_token

    if (
        set(effect) != {"op", "schema_version", "controller", "aura", "token", "token_mechanics"}
        or effect["op"] != CREATE_AND_OFFER_ENTRY_AURA
        or type(effect["schema_version"]) is not int or effect["schema_version"] != 1
    ):
        raise ValueError("Created-token Aura attachment has a closed schema")
    if resolved:
        actor, aura = effect["controller"], effect["aura"]
        if type(actor) is not str or not actor or (aura is not None and (type(aura) is not str or not aura or aura.startswith("$"))):
            raise ValueError("Created-token Aura attachment has unresolved actor or entrant")
    elif effect["controller"] != "$controller" or effect["aura"] != EVENT_ENTRY_OBJECT:
        raise ValueError("Created-token Aura attachment requires the original entrant")
    from ..characteristic_evaluation import type_parts

    characteristics = effect["token"].get("characteristics") if isinstance(effect["token"], Mapping) else None
    if (
        not isinstance(characteristics, Mapping)
        or "creature" not in type_parts(str(characteristics.get("type_line") or ""))[0]
        or not {"power", "toughness"} <= set(characteristics)
    ):
        raise ValueError("Created-token Aura attachment requires a fixed creature definition")
    return tuple(dict.fromkeys((
        *CREATED_ENTRY_AURA_ATTACHMENT_DEPENDENCIES, *validate_single_created_token(effect),
    )))


def optional_created_token_attachment_effect():
    from ..compiler.fixed_attachment_templates import created_token_attachment_effect

    effect = created_token_attachment_effect(OPTIONAL_CREATED_TOKEN_TEXT)
    if effect is None:
        return None
    return {**effect, "schema_version": OPTIONAL_CREATED_TOKEN_ATTACHMENT_VERSION}


def is_optional_created_token_attachment(effect):
    return (isinstance(effect, Mapping) and effect.get("op") == CREATE_AND_ATTACH
            and effect.get("schema_version") == OPTIONAL_CREATED_TOKEN_ATTACHMENT_VERSION)


def optional_created_token_attachment_runtime_dependencies(program):
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
    from ..replacement.immutable import FrozenMap
    from .cast_spell_suspend import second_controller_cast_condition

    if (len(program.effects) != 1 or not is_optional_created_token_attachment(program.effects[0])
            or (program.event, program.active_zone) != ("spell.cast", "battlefield")
            or FrozenMap(program.event_condition or {}) != FrozenMap(second_controller_cast_condition())
            or program.target_schema is not None or program.cost_schema is not None or program.handlers
            or program.trigger_limit is not None or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage):
        raise ValueError("Optional token attachment requires the original controller's second cast")
    return validate_created_token_attachment(program.effects[0])


def created_entry_aura_attachment_runtime_dependencies(program):
    from .effect_shape_walkers import nested_effects

    if (OPTIONAL_CREATED_TOKEN_ATTACHMENT_CAPABILITY in program.capability_dependencies
            or any(is_optional_created_token_attachment(effect) for effect in nested_effects(program.effects))):
        return optional_created_token_attachment_runtime_dependencies(program)
    if any(effect.get("op") == CREATE_AND_ATTACH and effect.get("schema_version") == 3
           for effect in nested_effects((program.effects, program.handlers))):
        from .control_capability_shapes import fixed_control_node_capabilities

        required = fixed_control_node_capabilities(
            effects=program.effects, target_schema=program.target_schema, mechanic_ids=program.coverage,
        )
        if (not required or (program.event, program.active_zone) != ("resolve", "stack")
                or program.handlers or len(program.effects) != 2
                or program.effects[1].get("op") != CREATE_AND_ATTACH):
            raise ValueError("Targeted token attachment requires the complete control spell")
        return required
    if not any(effect.get("op") == CREATE_AND_OFFER_ENTRY_AURA for effect in nested_effects(program.effects)):
        return ()
    if (
        not controlled_enchantment_entry(program.event, program.active_zone, program.event_condition)
        or len(program.effects) != 1 or program.target_schema is not None
        or "cr-701-3-attach" not in program.coverage
    ):
        raise ValueError("Created-token Aura attachment requires the untargeted controlled-enchantment entry")
    return validate_created_entry_aura_attachment(program.effects[0])


def validate_created_token_attachment(effect: Mapping[str, Any], *, resolved: bool = False) -> tuple[str, ...]:
    """Validate creation of one printed definition before the attachment instruction."""
    from ..created_token_counter_model import validate_single_created_token

    fields = {"op", "schema_version", "controller", "source", "token", "token_mechanics"}
    if (
        set(effect) != fields or effect.get("op") != CREATE_AND_ATTACH
        or type(effect.get("schema_version")) is not int
        or effect["schema_version"] not in {1, OPTIONAL_CREATED_TOKEN_ATTACHMENT_VERSION, 3}
    ):
        raise ValueError("Attached-token creation has a closed schema")
    controller, source = effect["controller"], effect["source"]
    if resolved:
        if type(controller) is not str or not controller or (
            source is not None and (type(source) is not str or not source)
        ):
            raise ValueError("Attached-token creation controller or source is malformed")
    elif controller != "$controller" or source != (
        "$target.0" if effect["schema_version"] == 3 else "$source.zone_object"
    ):
        raise ValueError("Attached-token creation must bind its controller and source")
    token = effect["token"]
    if not isinstance(token, Mapping):
        raise ValueError("Attached-token creation requires a fixed creature definition")
    characteristics = token.get("characteristics")
    if not isinstance(characteristics, Mapping) or not {"power", "toughness"} <= set(characteristics):
        raise ValueError("Attached-token creation requires a fixed creature definition")
    required = (*CREATED_TOKEN_ATTACHMENT_DEPENDENCIES, *validate_single_created_token(effect))
    if is_optional_created_token_attachment(effect):
        from ..replacement.immutable import FrozenMap

        expected = optional_created_token_attachment_effect()
        if resolved and expected is not None:
            expected = {**expected, "controller": controller, "source": source,
                        "token": {**expected["token"], "controller": controller}}
        if expected is None or FrozenMap(effect) != FrozenMap(expected):
            raise ValueError("Optional attachment requires exactly the original prowess token")
        required = (*required, OPTIONAL_CREATED_TOKEN_ATTACHMENT_CAPABILITY, "effect.choice.optional_fixed",
                    "trigger.event.normalized_spell_cast", "trigger.effect.fixed_event", "trigger.placement.apnap")
    return tuple(dict.fromkeys(required))


def created_token_attachment_payload_dependencies(value: Any) -> tuple[str, ...]:
    if not isinstance(value, Mapping):
        return ()
    operation = value.get("op")
    if operation in {ATTACH_CREATED_TOKEN, OFFER_ENTRY_AURA_ATTACHMENT, CHOOSE_ENTRY_AURA_RECIPIENT}:
        raise ValueError("Attachment recipients must come from committed token results")
    if operation == CREATE_AND_ATTACH:
        return validate_created_token_attachment(value)
    if operation == CREATE_AND_OFFER_ENTRY_AURA:
        return validate_created_entry_aura_attachment(value)
    return ()

def entry_equipment_attachment_effect():
    return {
        "op": "attach", "attachment_kind": "equipment", "source": "$source.zone_object",
        "target": EVENT_ENTRY_OBJECT, ENTRY_ATTACHMENT_VERSION: 1,
    }


def entry_aura_reattachment_effect():
    return {
        **entry_equipment_attachment_effect(), "attachment_kind": "aura",
        ENTRY_ATTACHMENT_VERSION: ENTRY_AURA_REATTACHMENT_VERSION,
    }


def entering_equipment_attachment_effect():
    return {
        "op": "attach", "attachment_kind": "equipment", "source": EVENT_ENTRY_OBJECT,
        "target": "$target.0", ENTRY_ATTACHMENT_VERSION: 2,
    }


def entering_equipment_target_schema():
    return {
        "zones": ["battlefield"], "categories": ["permanent"], "creature": True,
        "controller": "you", "count": 1,
    }


def controlled_equipment_entry(event, zone, condition):
    from ..replacement.immutable import thaw_value

    if (event, zone) != ("permanent.enter", "battlefield"):
        return False
    controller = {"field": "controller", "op": "eq", "value": "$source.controller"}
    equipment = {"field": "subtypes", "op": "contains_any", "value": ["equipment"]}
    source_or_equipment = {"any": [
        {"field": "card", "op": "eq", "value": "$source.ref"},
        equipment,
    ]}
    return thaw_value(condition) in ({"all": [controller, equipment]}, {"all": [controller, source_or_equipment]})


def targeted_equipment_attachment_effect(recipient: str) -> dict[str, Any]:
    return {
        "op": "attach", "attachment_kind": "equipment", "source": TARGETED_EQUIPMENT_SOURCE,
        "target": recipient, TARGETED_EQUIPMENT_VERSION: 1,
    }


def controlled_attachment_pair_effect() -> dict[str, Any]:
    return {
        **targeted_equipment_attachment_effect(TARGETED_EQUIPMENT_RECIPIENT),
        "attachment_kind": "aura_or_equipment",
        TARGETED_EQUIPMENT_VERSION: CONTROLLED_ATTACHMENT_PAIR_VERSION,
    }


def uses_controlled_attachment_pair(effect: Mapping[str, Any]) -> bool:
    return effect.get(TARGETED_EQUIPMENT_VERSION) == CONTROLLED_ATTACHMENT_PAIR_VERSION


def is_targeted_equipment_attachment(effect: Mapping[str, Any]) -> bool:
    if TARGETED_EQUIPMENT_VERSION in effect:
        return True
    if effect.get("op") != "attach":
        return False
    source, target = effect.get("source"), effect.get("target")
    return (
        isinstance(source, str) and (
            source in {"$target", "$targets"} or source.startswith(("$target.", "$target[", "$target_group."))
        )
    ) or isinstance(target, str) and target.startswith("$target_group.")


def _resolved_attachment_role(value: Any) -> str | None:
    if isinstance(value, (list, tuple)):
        if len(value) > 1:
            raise ValueError("An attachment role has at most one resolved target")
        value = value[0] if value else None
    if value is not None and (type(value) is not str or not value or value.startswith("$")):
        raise ValueError("An attachment role requires a resolved public object reference")
    return value


def validate_targeted_equipment_attachment(
    effect: Mapping[str, Any], *, resolved: bool = False,
) -> tuple[str | None, str | None] | None:
    fields = set(effect) - ({"_runtime_source"} if resolved else set())
    if effect.get(TARGETED_EQUIPMENT_VERSION) == EQUIPMENT_SET_VERSION:
        expected = equipment_set_effect()
        if type(effect[TARGETED_EQUIPMENT_VERSION]) is not int or fields != set(expected):
            raise ValueError("Malformed Equipment set")
        if resolved:
            refs = effect["source"]
            if not isinstance(refs, (tuple, list)) or any(
                type(ref) is not str or not ref or ref.startswith("$") for ref in refs
            ) or len(set(refs)) != len(refs):
                raise ValueError("Expected distinct Equipment references")
            expected.update(source=refs, target=_resolved_attachment_role(effect["target"]))
        if any(effect[key] != value for key, value in expected.items()):
            raise ValueError("Unexpected Equipment set role")
        return (tuple(refs), expected["target"]) if resolved else None
    paired = uses_controlled_attachment_pair(effect)
    expected_kind = "aura_or_equipment" if paired else "equipment"
    version = CONTROLLED_ATTACHMENT_PAIR_VERSION if paired else 1
    if (fields != {"op", "attachment_kind", "source", "target", TARGETED_EQUIPMENT_VERSION}
        or effect.get("op") != "attach" or effect.get("attachment_kind") != expected_kind
        or type(effect.get(TARGETED_EQUIPMENT_VERSION)) is not int or effect[TARGETED_EQUIPMENT_VERSION] != version):
        raise ValueError("Targeted Equipment attachment requires its closed versioned instruction")
    source, target = effect["source"], effect["target"]
    if resolved:
        if not isinstance(source, (list, tuple)) or paired and not isinstance(target, (list, tuple)):
            raise ValueError("Targeted attachments require their resolved target groups")
        return _resolved_attachment_role(source), _resolved_attachment_role(target)
    recipients = (TARGETED_EQUIPMENT_RECIPIENT,) if paired else _TARGETED_EQUIPMENT_RECIPIENTS
    if source != TARGETED_EQUIPMENT_SOURCE or target not in recipients:
        raise ValueError("Targeted Equipment requires the exact attachment and recipient roles")
    return None


def resolve_targeted_equipment_attachment(host, effect, *, actor):
    from .kicked_artifact_entry import KICKED_ARTIFACT_ATTACH, checked_kicked_artifact_attachment

    if KICKED_ARTIFACT_ATTACH in effect:
        return checked_kicked_artifact_attachment(host, effect, actor=actor)
    return validate_targeted_equipment_attachment(effect, resolved=True)


def validate_entry_attachment(effect: Mapping[str, Any], *, resolved: bool = False) -> tuple[str, ...]:
    version = effect.get(ENTRY_ATTACHMENT_VERSION)
    constructors = {1: entry_equipment_attachment_effect, 2: entering_equipment_attachment_effect,
                    ENTRY_AURA_REATTACHMENT_VERSION: entry_aura_reattachment_effect}
    if type(version) is not int or version not in constructors:
        raise ValueError("Entry attachment requires a supported version")
    expected = constructors[version]()
    fields = set(effect) - ({"_runtime_source"} if resolved else set())
    if fields != set(expected) or any(effect.get(key) != expected[key] for key in ("op", "attachment_kind")):
        raise ValueError("Entry attachment has a closed schema")
    for field in ("source", "target"):
        value = effect[field]
        if resolved:
            if value is not None and (type(value) is not str or not value or value.startswith("$")):
                raise ValueError("Entry attachment requires resolved battlefield references")
        elif value != expected[field]:
            raise ValueError("Entry attachment requires its original source and entrant")
    if version == 2:
        return (ENTERING_EQUIPMENT_TARGET_CAPABILITY, FIXED_SOURCE_ATTACHMENT_CAPABILITY,
                "target.revalidate_resolution")
    if version == ENTRY_AURA_REATTACHMENT_VERSION:
        return (ENTRY_AURA_REATTACHMENT_CAPABILITY, FIXED_SOURCE_ATTACHMENT_CAPABILITY,
                "trigger.event.normalized_zone_change", "trigger.effect.fixed_event", "trigger.placement.apnap")
    return (ENTRY_ATTACHMENT_CAPABILITY, FIXED_SOURCE_ATTACHMENT_CAPABILITY)


def entry_attachment_capabilities(effect, target_schema):
    from ..replacement.immutable import thaw_value

    required = validate_entry_attachment(effect)
    if effect[ENTRY_ATTACHMENT_VERSION] in (1, ENTRY_AURA_REATTACHMENT_VERSION):
        if target_schema is not None:
            raise ValueError("Attaching the source to an entrant is untargeted")
    elif (not isinstance(target_schema, Mapping) or type(target_schema.get("count")) is not int
            or thaw_value(target_schema) != entering_equipment_target_schema()):
        raise ValueError("Attaching entering Equipment requires its single controlled creature target")
    return required


def entry_attachment_runtime_dependencies(program):
    def uses_entry_attachment(value):
        if isinstance(value, Mapping):
            return (ENTRY_ATTACHMENT_VERSION in value
                    or (value.get("op") == "attach" and EVENT_ENTRY_OBJECT in (value.get("source"), value.get("target"))
                        and not is_targeted_equipment_attachment(value))
                    or any(uses_entry_attachment(child) for child in value.values()))
        return isinstance(value, (list, tuple)) and any(uses_entry_attachment(child) for child in value)

    declares_entering_equipment = ENTERING_EQUIPMENT_TARGET_CAPABILITY in program.capability_dependencies
    declares_entry_aura = ENTRY_AURA_REATTACHMENT_CAPABILITY in program.capability_dependencies
    if not (declares_entering_equipment or declares_entry_aura or uses_entry_attachment(program.effects)):
        return ()
    if (program.event not in ENTRY_ATTACHMENT_EVENTS or program.active_zone != "battlefield"
            or len(program.effects) != 1 or "cr-701-3-attach" not in program.coverage):
        raise ValueError("Entry attachment requires one closed battlefield entry result")
    effect, = program.effects
    if effect.get("op") != "offer_optional_effect":
        required = entry_attachment_capabilities(effect, program.target_schema)
        if (declares_entering_equipment or declares_entry_aura
                or {ENTERING_EQUIPMENT_TARGET_CAPABILITY, ENTRY_AURA_REATTACHMENT_CAPABILITY}.intersection(required)):
            raise ValueError("The entry result must preserve its optional attachment")
        return required
    children = effect.get("effects")
    if (set(effect) != {"op", "player", "effects"} or effect.get("player") != "$controller"
            or not isinstance(children, (list, tuple)) or len(children) != 1
            or not isinstance(children[0], Mapping)):
        raise ValueError("Optional entry attachment requires one controller choice")
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE

    required = entry_attachment_capabilities(children[0], program.target_schema)
    if declares_entering_equipment and ENTERING_EQUIPMENT_TARGET_CAPABILITY not in required:
        raise ValueError("The declared entering Equipment capability requires its versioned attachment payload")
    if ENTERING_EQUIPMENT_TARGET_CAPABILITY in required and (
        not controlled_equipment_entry(program.event, program.active_zone, program.event_condition)
        or program.cost_schema is not None or program.handlers or program.trigger_limit is not None
        or "one_or_more_event_batch" in program.coverage
        or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage
    ):
        raise ValueError("The optional attachment requires each original controlled Equipment entry")
    if declares_entry_aura and ENTRY_AURA_REATTACHMENT_CAPABILITY not in required:
        raise ValueError("The declared entry Aura must keep its versioned attachment payload")
    if ENTRY_AURA_REATTACHMENT_CAPABILITY in required and (
        program.event != "creature.enter" or program.event_condition is not None
        or not program.ability_id.startswith("trigger:") or program.cost_schema is not None
        or program.handlers or program.trigger_limit is not None or "one_or_more_event_batch" in program.coverage
        or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage
    ):
        raise ValueError("The optional Aura attachment requires each committed creature entry")
    return (*required, "effect.choice.optional_fixed")


def aura_attachment_is_legal(host, attachment, creature) -> bool:
    from ..aura import legal_aura_target_refs
    from ..characteristic_read_frames import read_characteristic_field

    if (attachment.zone != "battlefield" or attachment.phased_out
            or host.state.cards.get(attachment.object_id) is not attachment
            or host.state.cards.get(creature.object_id) is not creature):
        return False
    attachment_types, attachment_subtypes, _ = host._type_parts(
        str(read_characteristic_field(host, attachment, "type_line") or "")
    )
    creature_types, _, _ = host._type_parts(
        str(read_characteristic_field(host, creature, "type_line") or "")
    )
    if "creature" not in creature_types:
        return False
    # A dual-role Aura must pass the same protection and artifact checks
    # as the actual attachment instruction before offering the choice.
    if "aura" in attachment_subtypes and "enchantment" in attachment_types:
        if "equipment" in attachment_subtypes:
            return equipment_attachment_is_legal(host, attachment, creature)
        if "fortification" in attachment_subtypes:
            return artifact_attachment_is_legal(
                host, attachment, creature, kind="fortification", recipient_type="land",
            )
    enchant_spec = host._compiled_enchant_spec(attachment)
    return bool(
        "enchantment" in attachment_types
        and "aura" in attachment_subtypes
        and enchant_spec is not None
        and creature.ref in legal_aura_target_refs(
            host, attachment, enchant_spec, controller=attachment.controller, as_target=False,
        )
    )


def equipment_attachment_is_legal(host, equipment, creature, *, recipient_type="creature") -> bool:
    if recipient_type not in ("creature", "planeswalker"):
        return False
    return artifact_attachment_is_legal(host, equipment, creature, kind="equipment",
                                        recipient_type=recipient_type,
                                        allow_graveyard_source=True)


def artifact_attachment_is_legal(host, equipment, creature, *, kind: str, recipient_type: str,
                                 retaining: bool = False, allow_graveyard_source: bool = False) -> bool:
    """Validate the live relation independently of equip/fortify activation restrictions."""
    from ..attachments import artifact_recipient_types, attachment_source_allowed, current_protection_attachment
    from .reconfigure import source_has_reconfigure
    from ..protection import ProtectionVerdict
    from ..target_protection_engine_adapter import protection_verdict_for_ref

    source_zones = ("battlefield", "graveyard") if allow_graveyard_source and not retaining else ("battlefield",)
    if ((kind, recipient_type) not in {("equipment", "creature"), ("equipment", "planeswalker"),
                                       ("fortification", "land")}
            or equipment.object_id == creature.object_id
            or creature.zone != "battlefield" or creature.phased_out
            or host.state.cards.get(creature.object_id) is not creature
            or equipment.zone not in source_zones or equipment.phased_out
            or host.state.cards.get(equipment.object_id) is not equipment):
        return False
    types, subtypes, _ = host._type_parts(str(host._effective_card_data(equipment).get("type_line") or ""))
    recipient = host._effective_card_data(creature)
    recipient_types, _, _ = host._type_parts(str(recipient.get("type_line") or ""))
    # Direct callers, including optional Equipment effects, may only ask
    # about one kind. The other artifact subtype still restricts attachment.
    required = artifact_recipient_types(
        subtypes, equipment_type=recipient_type if kind == "equipment" else "creature",
    )
    if not (attachment_source_allowed(types, subtypes) and required.issubset(recipient_types)
            and "artifact" in types and kind in subtypes):
        return False
    # Optional and direct artifact instructions can bypass the generic
    # multiple-kind dispatch. Enchant still restricts a dual-role source.
    if "aura" in subtypes:
        from ..aura import legal_aura_target_refs

        spec = host._compiled_enchant_spec(equipment)
        if spec is None or creature.ref not in legal_aura_target_refs(
            host, equipment, spec, controller=equipment.controller, as_target=False,
        ):
            return False
    # Only an existing reciprocal relation may retain an Equipment exception.
    relation = current_protection_attachment(
        host.state.cards, equipment, creature, players=getattr(host.state, "players", None),
    ) if retaining else None
    if retaining and relation is None:
        return False
    retention = relation if "equipment" in subtypes else None
    return (("creature" not in types or (kind == "equipment" and source_has_reconfigure(host, equipment)))
            and protection_verdict_for_ref(
                host, recipient, equipment.ref, retaining_attachment=retention,
            ) is ProtectionVerdict.ALLOWED)


def unavailable_optional_attachment(host, raw_effect, effect) -> bool:
    children = raw_effect.get("effects")
    if (not isinstance(children, (list, tuple)) or len(children) != 1
            or not isinstance(children[0], Mapping)):
        return False
    child, = children
    if child.get("op") == "attach" and child.get("target") == "$context.player":
        from .defended_attack_draw import attacker_aura_attachment
        from ..aura import legal_aura_target_refs

        if child != attacker_aura_attachment():
            raise ValueError("An attacking player attachment requires the original Aura")
        resolved, = effect["effects"]
        target = resolved.get("target")
        aura = next((card for card in host.state.cards.values() if card.ref == resolved.get("source")
                     and card.zone == "battlefield" and not card.phased_out), None)
        if aura is None or target not in host.active_seats:
            return True
        spec = host._compiled_enchant_spec(aura)
        return spec is None or target not in legal_aura_target_refs(
            host, aura, spec, controller=aura.controller, as_target=False,
        )
    targeted = is_targeted_equipment_attachment(child)
    if not targeted and ENTRY_ATTACHMENT_VERSION not in child:
        return False
    resolved, = effect["effects"]
    if targeted:
        validate_targeted_equipment_attachment(child)
        equipment_ref, creature_ref = validate_targeted_equipment_attachment(resolved, resolved=True)
    else:
        validate_entry_attachment(child)
        validate_entry_attachment(resolved, resolved=True)
        equipment_ref, creature_ref = resolved["source"], resolved["target"]
    # Versions select both the kind and which role the entrant occupies.
    # Independent schema validity does not prove the same instruction survived.
    version_field = TARGETED_EQUIPMENT_VERSION if targeted else ENTRY_ATTACHMENT_VERSION
    if child[version_field] != resolved[version_field]:
        raise ValueError("Optional attachment changed instruction during resolution")
    cards = {card.ref: card for card in host.state.cards.values() if card.zone == "battlefield" and not card.phased_out}
    if isinstance(equipment_ref, tuple):
        creature = cards.get(creature_ref)
        return creature is None or not any(
            ref in cards and equipment_attachment_is_legal(host, cards[ref], creature)
            for ref in equipment_ref
        )
    attachment, creature = cards.get(equipment_ref), cards.get(creature_ref)
    if attachment is None or creature is None:
        return True
    if child.get(ENTRY_ATTACHMENT_VERSION) == ENTRY_AURA_REATTACHMENT_VERSION:
        return not aura_attachment_is_legal(host, attachment, creature)
    return not equipment_attachment_is_legal(host, attachment, creature)


_FIXED_MANA = r"(?:\{(?:\d+|[WUBRGC](?:/[WUBRG]|/P)?|[WUBRG]/[WUBRG]/P|2/[WUBRG])\})+"
_EQUIP_SUBTYPE = r"[A-Z][A-Za-z'-]*"
_EQUIP = re.compile(
    rf"^Equip(?: (?P<restriction>creature token|commander|legendary creature|planeswalker|"
    rf"{_EQUIP_SUBTYPE}(?:(?:, {_EQUIP_SUBTYPE})?,? or {_EQUIP_SUBTYPE})?(?: creature)?))? "
    rf"(?P<cost>{_FIXED_MANA}(?: or {_FIXED_MANA})?)"
    r"(?P<once>\. Activate only once each turn\.)?\.?$",
)
_NONMANA_EQUIP = re.compile(
    r"^Equip[—-](?P<cost>Discard a card|Sacrifice a creature|"
    r"Sacrifice an artifact|Sacrifice another nonland permanent|"
    r"Pay [1-9][0-9]* life|Pay (?:\{E\})+|"
    r"Remove a charge counter from this Equipment)"
    r"(?P<once>\. Activate only once each turn)?\.?$", re.IGNORECASE,
)


@dataclass(frozen=True, slots=True)
class FixedEquipAbilitySpec:
    cost_text: str
    target_schema: Mapping[str, Any]
    restricted: bool
    once_per_turn: bool
    nonmana: bool = False
    local_cost_text: str = ''
    planeswalker: bool = False

    @property
    def semantic_key(self) -> str:
        return PLANESWALKER_EQUIP_SEMANTIC_KEY if self.planeswalker else EQUIP_SEMANTIC_KEY

    @property
    def requires_catalog(self) -> bool:
        return self.nonmana or bool(self.local_cost_text) or '/' in self.cost_text or ' or ' in self.cost_text

    @property
    def capability_id(self) -> str:
        if self.planeswalker:
            return PLANESWALKER_EQUIP_CAPABILITY
        if self.nonmana:
            return FIXED_NONMANA_EQUIP_CAPABILITY
        return (
            FIXED_RESTRICTED_EQUIP_CAPABILITY
            if self.restricted or self.once_per_turn
            else "attachment.equip.fixed_mana"
        )


FORTIFY_SEMANTIC_KEY = "builtin:fortify"
FORTIFY_RESULT = "fortify_version"


@dataclass(frozen=True, slots=True)
class FixedFortifyAbilitySpec:
    cost_text: str
    semantic_key = FORTIFY_SEMANTIC_KEY

    @property
    def target_schema(self) -> dict[str, Any]:
        return _controlled_attachment_target(types_all=["land"])


def fixed_fortify_ability_spec(text: str) -> FixedFortifyAbilitySpec | None:
    match = re.fullmatch(r"Fortify\s+((?:\{(?:0|[1-9][0-9]*|[WUBRGC])\})+)\.?", text.strip(), re.I | re.ASCII)
    return FixedFortifyAbilitySpec(match[1].upper()) if match else None


def ordinary_equip_target_schema() -> dict[str, Any]:
    return _controlled_attachment_target(creature=True)


def _controlled_attachment_target(**criteria) -> dict[str, Any]:
    return {
        "zones": ["battlefield"],
        "categories": ["permanent"],
        "controller": "you",
        **criteria,
        "count": 1,
    }


def fixed_equip_ability_spec(text: str) -> FixedEquipAbilitySpec | None:
    """Parse fixed Equip prices and preserve an ability-local cost clause."""

    normalized = " ".join(text.strip().split())
    flavor = re.fullmatch(r"[A-Za-z][A-Za-z0-9 '’!?-]+\s+[—-]\s+(Equip(?: |[—-]).+)", normalized)
    if flavor is not None:
        normalized = flavor.group(1)
    local_cost_text = ''
    local = re.fullmatch(r'(.+?)\. (This ability costs [^.]+)\.?', normalized)
    if local is not None:
        normalized, local_cost_text = local.groups()
        local_cost_text += '.'
    nonmana = _NONMANA_EQUIP.fullmatch(normalized)
    match = nonmana or _EQUIP.fullmatch(normalized)
    if match is None:
        if not normalized.casefold().startswith(("equip—", "equip-")):
            return None
        from ..native_rules import native

        cost = native.AttachmentReassignment.fixed_mixed_mana_life_equip_price(normalized)
        if cost is None:
            return None
        restriction, once, has_nonmana_cost = None, False, True
    else:
        cost = match.group("cost")
        restriction = None if nonmana else match.group("restriction")
        once, has_nonmana_cost = match.group("once") is not None, nonmana is not None
    planeswalker = restriction == "planeswalker"
    if planeswalker and (local_cost_text or not re.fullmatch(r"(?:\{(?:\d+|[WUBRGC])\})+", cost)):
        return None
    schema = ordinary_equip_target_schema()
    if restriction is not None:
        normalized = restriction.casefold()
        if planeswalker:
            del schema["creature"]
            schema["types_all"] = ["planeswalker"]
        elif normalized == "creature token":
            schema["token"] = True
        elif normalized == "commander":
            schema["commander"] = True
        elif normalized == "legendary creature":
            schema["supertypes_any"] = ["legendary"]
        else:
            restriction = restriction.removesuffix(" creature")
            subtypes = tuple(canonical_creature_subtype(value) for value in re.split(r',? or |, ', restriction))
            if any(value is None for value in subtypes) or len(set(subtypes)) != len(subtypes):
                return None
            schema["subtypes_any"] = list(subtypes)
    return FixedEquipAbilitySpec(
        cost_text=cost,
        target_schema=schema,
        restricted=restriction is not None,
        once_per_turn=once,
        nonmana=has_nonmana_cost,
        local_cost_text=local_cost_text,
        planeswalker=planeswalker,
    )


__all__ = [
    "FOR_MIRRODIN_CAPABILITY",
    "FIXED_RESTRICTED_EQUIP_CAPABILITY",
    "FIXED_SOURCE_ATTACHMENT_CAPABILITY",
    "FixedEquipAbilitySpec",
    "FixedFortifyAbilitySpec",
    "fixed_fortify_ability_spec",
    "FORTIFY_RESULT",
    "FORTIFY_SEMANTIC_KEY",
    "LIVING_WEAPON_CAPABILITY",
    "JOB_SELECT_CAPABILITY",
    "fixed_equip_ability_spec",
]
