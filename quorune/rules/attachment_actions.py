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
CONTROLLED_ATTACHMENT_PAIR_VERSION = 2
CONTROLLED_ATTACHMENT_PAIR_CAPABILITY = "attachment.action.controlled_aura_or_equipment"
TARGETED_EQUIPMENT_SOURCE = "$target_group.target_0"
TARGETED_EQUIPMENT_RECIPIENT = "$target_group.target_1"
_TARGETED_EQUIPMENT_RECIPIENTS = (TARGETED_EQUIPMENT_RECIPIENT, "$source.zone_object", EVENT_ENTRY_OBJECT)
ENTRY_ATTACHMENT_CAPABILITY = "attachment.action.entry_equipment"
ENTERING_EQUIPMENT_TARGET_CAPABILITY = "attachment.action.entering_equipment_to_target"
ENTRY_ATTACHMENT_VERSION = "entry_attachment_version"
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


def created_entry_aura_attachment_runtime_dependencies(program):
    from .effect_shape_walkers import nested_effects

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
        or type(effect.get("schema_version")) is not int or effect["schema_version"] != 1
    ):
        raise ValueError("Attached-token creation has a closed schema")
    controller, source = effect["controller"], effect["source"]
    if resolved:
        if type(controller) is not str or not controller or (
            source is not None and (type(source) is not str or not source)
        ):
            raise ValueError("Attached-token creation controller or source is malformed")
    elif controller != "$controller" or source != "$source.zone_object":
        raise ValueError("Attached-token creation must bind its controller and source")
    token = effect["token"]
    if not isinstance(token, Mapping):
        raise ValueError("Attached-token creation requires a fixed creature definition")
    characteristics = token.get("characteristics")
    if not isinstance(characteristics, Mapping) or not {"power", "toughness"} <= set(characteristics):
        raise ValueError("Attached-token creation requires a fixed creature definition")
    return tuple(dict.fromkeys((*CREATED_TOKEN_ATTACHMENT_DEPENDENCIES, *validate_single_created_token(effect))))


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


def validate_entry_equipment_attachment(effect: Mapping[str, Any], *, resolved: bool = False) -> tuple[str, ...]:
    version = effect.get(ENTRY_ATTACHMENT_VERSION)
    if type(version) is not int or version not in (1, 2):
        raise ValueError("Entry Equipment attachment requires a supported version")
    expected = entering_equipment_attachment_effect() if version == 2 else entry_equipment_attachment_effect()
    fields = set(effect) - ({"_runtime_source"} if resolved else set())
    if fields != set(expected) or any(effect.get(key) != expected[key] for key in ("op", "attachment_kind")):
        raise ValueError("Entry equipment attachment has a closed schema")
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
    return (ENTRY_ATTACHMENT_CAPABILITY, FIXED_SOURCE_ATTACHMENT_CAPABILITY)


def entry_equipment_attachment_capabilities(effect, target_schema):
    from ..replacement.immutable import thaw_value

    required = validate_entry_equipment_attachment(effect)
    if effect[ENTRY_ATTACHMENT_VERSION] == 1:
        if target_schema is not None:
            raise ValueError("Attaching the source Equipment to an entrant is untargeted")
    elif (not isinstance(target_schema, Mapping) or type(target_schema.get("count")) is not int
            or thaw_value(target_schema) != entering_equipment_target_schema()):
        raise ValueError("Attaching entering Equipment requires its single controlled creature target")
    return required


def entry_equipment_attachment_runtime_dependencies(program):
    from .entry_aura_attachment import entry_aura_attachment_runtime_dependencies

    if aura := entry_aura_attachment_runtime_dependencies(program):
        return aura

    def uses_entry_attachment(value):
        if isinstance(value, Mapping):
            return (ENTRY_ATTACHMENT_VERSION in value
                    or (value.get("op") == "attach" and EVENT_ENTRY_OBJECT in (value.get("source"), value.get("target"))
                        and not is_targeted_equipment_attachment(value))
                    or any(uses_entry_attachment(child) for child in value.values()))
        return isinstance(value, (list, tuple)) and any(uses_entry_attachment(child) for child in value)

    declares_entering_equipment = ENTERING_EQUIPMENT_TARGET_CAPABILITY in program.capability_dependencies
    if not declares_entering_equipment and not uses_entry_attachment(program.effects):
        return ()
    if (program.event not in ENTRY_ATTACHMENT_EVENTS or program.active_zone != "battlefield"
            or len(program.effects) != 1 or "cr-701-3-attach" not in program.coverage):
        raise ValueError("Entry attachment requires one closed battlefield entry result")
    effect, = program.effects
    if effect.get("op") != "offer_optional_effect":
        required = entry_equipment_attachment_capabilities(effect, program.target_schema)
        if declares_entering_equipment or ENTERING_EQUIPMENT_TARGET_CAPABILITY in required:
            raise ValueError("The entering Equipment result must preserve its optional attachment")
        return required
    children = effect.get("effects")
    if (set(effect) != {"op", "player", "effects"} or effect.get("player") != "$controller"
            or not isinstance(children, (list, tuple)) or len(children) != 1
            or not isinstance(children[0], Mapping)):
        raise ValueError("Optional entry attachment requires one controller choice")
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE

    required = entry_equipment_attachment_capabilities(children[0], program.target_schema)
    if declares_entering_equipment and ENTERING_EQUIPMENT_TARGET_CAPABILITY not in required:
        raise ValueError("The declared entering Equipment capability requires its versioned attachment payload")
    if ENTERING_EQUIPMENT_TARGET_CAPABILITY in required and (
        not controlled_equipment_entry(program.event, program.active_zone, program.event_condition)
        or program.cost_schema is not None or program.handlers or program.trigger_limit is not None
        or "one_or_more_event_batch" in program.coverage
        or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage
    ):
        raise ValueError("The optional attachment requires each original controlled Equipment entry")
    return (*required, "effect.choice.optional_fixed")


def equipment_attachment_is_legal(host, equipment, creature, *, recipient_type="creature") -> bool:
    from .reconfigure import source_has_reconfigure
    from ..protection import ProtectionVerdict
    from ..target_protection_engine_adapter import protection_verdict_for_ref

    types, subtypes, _ = host._type_parts(str(host._effective_card_data(equipment).get("type_line") or ""))
    recipient = host._effective_card_data(creature)
    recipient_types, _, _ = host._type_parts(str(recipient.get("type_line") or ""))
    return (recipient_type in recipient_types and "artifact" in types and "equipment" in subtypes
            and equipment.object_id != creature.object_id
            and ("creature" not in types or source_has_reconfigure(host, equipment))
            and protection_verdict_for_ref(host, recipient, equipment.ref) is ProtectionVerdict.ALLOWED)


def unavailable_optional_equipment_attachment(host, raw_effect, effect) -> bool:
    children = raw_effect.get("effects")
    if (not isinstance(children, (list, tuple)) or len(children) != 1
            or not isinstance(children[0], Mapping)):
        return False
    child, = children
    targeted = is_targeted_equipment_attachment(child)
    if not targeted and ENTRY_ATTACHMENT_VERSION not in child:
        return False
    resolved, = effect["effects"]
    if targeted:
        validate_targeted_equipment_attachment(child)
        equipment_ref, creature_ref = validate_targeted_equipment_attachment(resolved, resolved=True)
    else:
        validate_entry_equipment_attachment(child)
        validate_entry_equipment_attachment(resolved, resolved=True)
        equipment_ref, creature_ref = resolved["source"], resolved["target"]
    cards = {card.ref: card for card in host.state.cards.values() if card.zone == "battlefield" and not card.phased_out}
    equipment, creature = cards.get(equipment_ref), cards.get(creature_ref)
    return equipment is None or creature is None or not equipment_attachment_is_legal(host, equipment, creature)


_FIXED_MANA = r"(?:\{(?:\d+|[WUBRGC](?:/[WUBRG]|/P)?|[WUBRG]/[WUBRG]/P|2/[WUBRG])\})+"
_EQUIP_SUBTYPE = r"[A-Z][A-Za-z'-]*"
_EQUIP = re.compile(
    rf"^Equip(?: (?P<restriction>creature token|commander|legendary creature|planeswalker|"
    rf"{_EQUIP_SUBTYPE}(?:(?:, {_EQUIP_SUBTYPE})?,? or {_EQUIP_SUBTYPE})?))? "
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
        return None
    restriction = None if nonmana else match.group("restriction")
    planeswalker = restriction == "planeswalker"
    if planeswalker and (local_cost_text or not re.fullmatch(r"(?:\{(?:\d+|[WUBRGC])\})+", match.group("cost"))):
        return None
    schema: dict[str, Any] = {
        "zones": ["battlefield"],
        "categories": ["permanent"],
        "controller": "you",
        "creature": True,
        "count": 1,
    }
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
            subtypes = tuple(canonical_creature_subtype(value) for value in re.split(r',? or |, ', restriction))
            if any(value is None for value in subtypes) or len(set(subtypes)) != len(subtypes):
                return None
            schema["subtypes_any"] = list(subtypes)
    return FixedEquipAbilitySpec(
        cost_text=match.group("cost"),
        target_schema=schema,
        restricted=restriction is not None,
        once_per_turn=match.group("once") is not None,
        nonmana=nonmana is not None,
        local_cost_text=local_cost_text,
        planeswalker=planeswalker,
    )


__all__ = [
    "FOR_MIRRODIN_CAPABILITY",
    "FIXED_RESTRICTED_EQUIP_CAPABILITY",
    "FIXED_SOURCE_ATTACHMENT_CAPABILITY",
    "FixedEquipAbilitySpec",
    "LIVING_WEAPON_CAPABILITY",
    "JOB_SELECT_CAPABILITY",
    "fixed_equip_ability_spec",
]
