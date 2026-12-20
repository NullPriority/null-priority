from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any, Mapping

from ..continuous_effect_model import (
    ContinuousEffect,
    ContinuousEffectOrigin,
    ContinuousEffectRelation,
    ContinuousOperation,
    ContinuousObjectIdentity,
    Layer,
)
from ..object_predicate import ObjectQuerySpec
from ..ability_fragments import (
    GRANTED_ATTACK_ATTACHMENT_PROVIDER_VERSION, GRANTED_TRIGGER_PROVIDER_VERSION, GrantedTriggeredAbilitySpec,
    ability_fragment_from_dict, ability_fragment_to_dict,
)
from ..granted_activation_model import GRANTING_ATTACHMENT_PAYMENT_FIELD, GrantedActivatedAbilitySpec
from ..characteristic_fragments import CharacteristicQuantityScope, CharacteristicQuantitySpec
from ..rules.source_references import GrantedSourceReference, SourceReferenceError
from .component_registry import exact_fields, validate_handler_envelope
from .context import SemanticNodeError
from .continuous_components import ContinuousEffectSourceContext


ATTACHED_FIXED_CHARACTERISTICS_HANDLER_ID = (
    "continuous.attached.fixed-characteristics.v1"
)
EQUIPPED_CONTROLLER_LIFE_BASE_QUANTITY = CharacteristicQuantitySpec(
    CharacteristicQuantityScope.DEFINING_LIFE_TOTAL, schema_version=11,
)
ATTACHED_NAME_SETTING_CAPABILITY = "continuous.attached.fixed_name_setting"
_TYPE_OPERATIONS = frozenset({"set_types", "add_types", "remove_types"})
_TYPE_FIELDS = frozenset({"supertypes", "card_types", "subtypes"})
_COLOR_OPERATIONS = frozenset(
    {"set_colors", "add_colors", "remove_colors", "remove_all_colors"}
)


@dataclass(frozen=True, slots=True)
class AttachedFixedCharacteristicsNode:
    subject_types_all: tuple[str, ...]
    type_operations: tuple[ContinuousOperation, ...]
    color_operations: tuple[ContinuousOperation, ...]
    add_abilities: tuple[str, ...]
    remove_abilities: tuple[str, ...]
    remove_all_abilities: bool
    add_rules_text: tuple[str, ...]
    add_ability_fragments: tuple[Mapping[str, Any], ...]
    power: int
    toughness: int
    base_power: int | None
    base_toughness: int | None
    quantity: CharacteristicQuantitySpec | None
    quantity_power: int
    quantity_toughness: int
    default_creature_stats: bool = False
    base_stats_from_quantity: bool = False
    set_name: str | None = None


def _ability_values(value: Any, *, field: str) -> tuple[str, ...]:
    if not isinstance(value, list) or any(
        type(item) is not str or not item.strip() for item in value
    ):
        raise SemanticNodeError(f"{field} must be a string array")
    result = tuple(item.strip().title() for item in value)
    if len({item.casefold() for item in result}) != len(result):
        raise SemanticNodeError(f"{field} values must be unique")
    return result


def _rules_text_values(value: Any) -> tuple[str, ...]:
    if not isinstance(value, list) or any(
        type(item) is not str or not item.strip() for item in value
    ):
        raise SemanticNodeError(
            "modifier.add_rules_text must be a string array"
        )
    result = tuple(item.strip() for item in value)
    if len(set(result)) != len(result):
        raise SemanticNodeError(
            "modifier.add_rules_text values must be unique"
        )
    return result


def _ability_fragment_values(
    value: Any,
) -> tuple[Mapping[str, Any], ...]:
    if not isinstance(value, list):
        raise SemanticNodeError(
            "modifier.add_ability_fragments must be an array"
        )
    result: list[Mapping[str, Any]] = []
    for index, candidate in enumerate(value):
        if not isinstance(candidate, Mapping):
            raise SemanticNodeError(
                "modifier.add_ability_fragments entries must be objects"
            )
        try:
            fragment = ability_fragment_from_dict(candidate)
            if (isinstance(fragment, (GrantedActivatedAbilitySpec, GrantedTriggeredAbilitySpec))
                    and fragment.granting_attachment_payment is not None
                    and fragment.granting_attachment_payment.granting_object is not None):
                raise ValueError('Attached ability definition cannot preselect its granting Equipment')
            if (isinstance(fragment, GrantedTriggeredAbilitySpec)
                    and fragment.schema_version in {GRANTED_ATTACK_ATTACHMENT_PROVIDER_VERSION, GRANTED_TRIGGER_PROVIDER_VERSION}
                    and fragment.granting_source is not None):
                raise ValueError("An attached trigger grant cannot preselect its granting permanent")
        except ValueError as exc:
            raise SemanticNodeError(str(exc)) from exc
        result.append(dict(candidate))
    return tuple(result)


GRANTED_SOURCE_REFERENCES_ANNOTATION = "granted_source_references"
_GRANTED_SOURCE_REF_REQUIRED_FIELDS = frozenset({
    "granting_source_object_id",
    "printed_name",
    "current_object_id",
})
_GRANTED_SOURCE_REF_ALLOWED_FIELDS = _GRANTED_SOURCE_REF_REQUIRED_FIELDS | frozenset({
    "granted_to_object_id",
    "schema_version",
})


def _coerce_granted_source_reference(
    reference: GrantedSourceReference | Mapping[str, Any],
) -> GrantedSourceReference:
    if isinstance(reference, GrantedSourceReference):
        return reference
    if not isinstance(reference, Mapping):
        raise SemanticNodeError(
            "granted_source_references entry must be a mapping or GrantedSourceReference"
        )
    keys = set(reference)
    if not _GRANTED_SOURCE_REF_REQUIRED_FIELDS <= keys or not keys <= _GRANTED_SOURCE_REF_ALLOWED_FIELDS:
        raise SemanticNodeError(
            "granted_source_references entry has missing or unknown fields"
        )
    try:
        return GrantedSourceReference(
            granting_source_object_id=reference["granting_source_object_id"],
            printed_name=reference["printed_name"],
            current_object_id=reference["current_object_id"],
            granted_to_object_id=reference.get("granted_to_object_id"),
            schema_version=reference.get("schema_version", 1),
        )
    except SourceReferenceError as exc:
        raise SemanticNodeError(str(exc)) from exc


def rebind_granted_source_reference(
    reference: GrantedSourceReference | Mapping[str, Any],
    *,
    new_object_id: str,
    to_zone: str,
    moved_by_granted_ability: bool,
) -> GrantedSourceReference:
    """CR 201.5a: rebind a granting-source reference only after a public-zone move by that ability."""
    bound = _coerce_granted_source_reference(reference)
    try:
        return bound.rebind_after_public_zone_move(
            new_object_id,
            to_zone=to_zone,
            moved_by_granted_ability=moved_by_granted_ability,
        )
    except SourceReferenceError as exc:
        raise SemanticNodeError(str(exc)) from exc


def rebind_granted_source_references_for_card(
    card: Any,
    *,
    ability_key: str,
    old_source_object_id: str,
    new_source_object_id: str,
    to_zone: str,
    moved_by_granted_ability: bool,
) -> GrantedSourceReference | None:
    """CR 201.5a: update a card's bound source reference if its granting source moves to a public zone."""
    if type(ability_key) is not str or not ability_key.strip():
        raise SemanticNodeError("ability_key must be a nonempty string")
    if type(old_source_object_id) is not str or not old_source_object_id.strip():
        raise SemanticNodeError("old_source_object_id must be a nonempty string")
    raw_refs = card.annotations.get(GRANTED_SOURCE_REFERENCES_ANNOTATION)
    if raw_refs is None:
        return None
    if not isinstance(raw_refs, Mapping):
        raise SemanticNodeError("granted_source_references must be a mapping")
    entry = raw_refs.get(ability_key)
    if entry is None:
        return None
    bound = _coerce_granted_source_reference(entry)
    # Strictly ignore same-name impostors and stale incarnations.
    if not bound.matches_object(old_source_object_id):
        return bound
    rebound = rebind_granted_source_reference(
        bound,
        new_object_id=new_source_object_id,
        to_zone=to_zone,
        moved_by_granted_ability=moved_by_granted_ability,
    )
    if rebound != bound:
        updated = dict(raw_refs)
        updated[ability_key] = {
            "granting_source_object_id": rebound.granting_source_object_id,
            "printed_name": rebound.printed_name,
            "current_object_id": rebound.current_object_id,
            "granted_to_object_id": rebound.granted_to_object_id,
            "schema_version": rebound.schema_version,
        }
        card.annotations[GRANTED_SOURCE_REFERENCES_ANNOTATION] = updated
    return rebound


def _bind_granting_attachment(fragments, context):
    bound = []
    for descriptor in fragments:
        value = descriptor.get('value')
        if (descriptor.get('kind') in {'granted_activated', 'granted_triggered'}
                and isinstance(value, Mapping) and GRANTING_ATTACHMENT_PAYMENT_FIELD in value):
            fragment = ability_fragment_from_dict(descriptor)
            try:
                payment = fragment.granting_attachment_payment.bind(
                    context.source_object_id, context.source_logical_object_id,
                )
            except ValueError as exc:
                raise SemanticNodeError(str(exc)) from exc
            descriptor = ability_fragment_to_dict(replace(fragment, granting_attachment_payment=payment))
        elif (descriptor.get('kind') == 'granted_triggered' and isinstance(value, Mapping)
                and value.get('schema_version') in {
                    GRANTED_ATTACK_ATTACHMENT_PROVIDER_VERSION, GRANTED_TRIGGER_PROVIDER_VERSION,
                }):
            fragment = ability_fragment_from_dict(descriptor)
            descriptor = ability_fragment_to_dict(replace(fragment, granting_source=ContinuousObjectIdentity(
                context.source_object_id, context.source_logical_object_id,
            )))
        bound.append(descriptor)
    return tuple(bound)


def _type_operations(value: Any) -> tuple[ContinuousOperation, ...]:
    if not isinstance(value, list):
        raise SemanticNodeError("modifier.type_operations must be an array")
    result: list[ContinuousOperation] = []
    for index, candidate in enumerate(value):
        if not isinstance(candidate, Mapping):
            raise SemanticNodeError(
                f"modifier.type_operations[{index}] must be an object"
            )
        if candidate.get("op") == "remove_planeswalker_card_type":
            exact_fields(candidate, {"op"}, field=f"modifier.type_operations[{index}]")
            result.append(ContinuousOperation("remove_planeswalker_card_type"))
            continue
        exact_fields(
            candidate,
            {"op", "field", "values"},
            field=f"modifier.type_operations[{index}]",
        )
        if candidate["op"] not in _TYPE_OPERATIONS:
            raise SemanticNodeError("Unsupported attached type operation")
        if candidate["field"] not in _TYPE_FIELDS:
            raise SemanticNodeError("Unsupported attached type field")
        try:
            result.append(
                ContinuousOperation(
                    op=str(candidate["op"]),
                    field=str(candidate["field"]),
                    value=candidate["values"],
                )
            )
        except ValueError as exc:
            raise SemanticNodeError(str(exc)) from exc
    return tuple(result)


def _color_operations(value: Any) -> tuple[ContinuousOperation, ...]:
    if not isinstance(value, list):
        raise SemanticNodeError("modifier.color_operations must be an array")
    result: list[ContinuousOperation] = []
    for index, candidate in enumerate(value):
        if not isinstance(candidate, Mapping):
            raise SemanticNodeError(
                f"modifier.color_operations[{index}] must be an object"
            )
        operation = candidate.get("op")
        expected = {"op"} if operation == "remove_all_colors" else {
            "op",
            "values",
        }
        exact_fields(
            candidate,
            expected,
            field=f"modifier.color_operations[{index}]",
        )
        if operation not in _COLOR_OPERATIONS:
            raise SemanticNodeError("Unsupported attached color operation")
        try:
            result.append(
                ContinuousOperation(
                    op=str(operation),
                    value=(
                        None
                        if operation == "remove_all_colors"
                        else candidate["values"]
                    ),
                )
            )
        except ValueError as exc:
            raise SemanticNodeError(str(exc)) from exc
    return tuple(result)


_LEGACY_MODIFIER_FIELDS = {
    "type_operations",
    "add_abilities",
    "remove_abilities",
    "add_rules_text",
    "add_ability_fragments",
    "power",
    "toughness",
}
_EXTENDED_MODIFIER_FIELDS = {
    *_LEGACY_MODIFIER_FIELDS,
    "color_operations",
    "remove_all_abilities",
    "base_power",
    "base_toughness",
    "quantity",
    "quantity_power",
    "quantity_toughness",
}


def _subject_types(condition: Any) -> tuple[str, ...]:
    if not isinstance(condition, Mapping):
        raise SemanticNodeError("runtime handler condition must be an object")
    if set(condition) not in ({"relation"}, {"relation", "types_all"}):
        raise SemanticNodeError(
            "runtime handler condition has missing or unknown fields"
        )
    if condition["relation"] != "source_attached_object":
        raise SemanticNodeError(
            "attached characteristics require source_attached_object"
        )
    raw = condition.get("types_all", [])
    if not isinstance(raw, list) or any(
        type(value) is not str
        or value.casefold() not in {"artifact", "battle", "creature", "enchantment", "land", "planeswalker"}
        for value in raw
    ):
        raise SemanticNodeError(
            "attached characteristic subject types must be represented permanent card types"
        )
    result = tuple(sorted(value.casefold() for value in raw))
    if len(result) != len(set(result)):
        raise SemanticNodeError(
            "attached characteristic subject types must be unique"
        )
    return result


def _quantity_values(
    modifier: Mapping[str, Any],
    *,
    base_stats_from_quantity: bool,
) -> tuple[CharacteristicQuantitySpec | None, int, int]:
    raw_quantity = modifier.get("quantity")
    try:
        quantity = (
            CharacteristicQuantitySpec.from_dict(raw_quantity)
            if isinstance(raw_quantity, Mapping)
            else None
        )
    except ValueError as exc:
        raise SemanticNodeError(str(exc)) from exc
    if raw_quantity is not None and quantity is None:
        raise SemanticNodeError(
            "attached quantity must be a typed characteristic quantity"
        )
    power = modifier.get("quantity_power", 0)
    toughness = modifier.get("quantity_toughness", 0)
    if type(power) is not int or type(toughness) is not int:
        raise SemanticNodeError(
            "attached quantity multipliers must be integers"
        )
    if base_stats_from_quantity:
        if quantity != EQUIPPED_CONTROLLER_LIFE_BASE_QUANTITY or power or toughness:
            raise SemanticNodeError("Equipped base stats require the unscaled signed source-controller life total")
    elif (quantity is None) != (power == 0 and toughness == 0):
        raise SemanticNodeError(
            "attached dynamic modifiers require one nonzero typed quantity"
        )
    return quantity, power, toughness


def _attached_characteristics_node(
    subject_types_all: tuple[str, ...],
    modifier: Any,
) -> AttachedFixedCharacteristicsNode:
    if not isinstance(modifier, Mapping):
        raise SemanticNodeError("runtime handler modifier must be an object")
    if set(modifier) not in (
        _LEGACY_MODIFIER_FIELDS,
        _EXTENDED_MODIFIER_FIELDS,
        _EXTENDED_MODIFIER_FIELDS | {"default_creature_stats"},
        _EXTENDED_MODIFIER_FIELDS | {"base_stats_from_quantity"},
        _EXTENDED_MODIFIER_FIELDS | {"set_name"},
    ):
        raise SemanticNodeError(
            "runtime handler modifier has missing or unknown fields"
        )
    power = modifier["power"]
    toughness = modifier["toughness"]
    if type(power) is not int or type(toughness) is not int:
        raise SemanticNodeError(
            "attached power/toughness modifiers must be integers"
        )
    base_power = modifier.get("base_power")
    base_toughness = modifier.get("base_toughness")
    if (base_power is None) != (base_toughness is None) or any(
        value is not None and type(value) is not int
        for value in (base_power, base_toughness)
    ):
        raise SemanticNodeError(
            "attached base power/toughness must be one integer pair"
        )
    base_stats_from_quantity = "base_stats_from_quantity" in modifier
    if base_stats_from_quantity and modifier["base_stats_from_quantity"] is not True:
        raise SemanticNodeError("A quantity base setting requires its explicit marker")
    quantity, quantity_power, quantity_toughness = _quantity_values(
        modifier, base_stats_from_quantity=base_stats_from_quantity,
    )
    remove_all = modifier.get("remove_all_abilities", False)
    if type(remove_all) is not bool:
        raise SemanticNodeError(
            "modifier.remove_all_abilities must be boolean"
        )
    type_operations = _type_operations(modifier["type_operations"])
    default_creature_stats = "default_creature_stats" in modifier
    if default_creature_stats and (
        modifier["default_creature_stats"] is not True or base_power is not None
        or ContinuousOperation("add_types", ["Creature"], field="card_types") not in type_operations
    ):
        raise SemanticNodeError("Default creature stats require an added creature type without a fixed base")
    set_name = modifier.get("set_name")
    if "set_name" in modifier:
        try:
            ContinuousOperation("set_name", set_name)
        except ValueError as exc:
            raise SemanticNodeError(str(exc)) from exc
    return AttachedFixedCharacteristicsNode(
        subject_types_all=subject_types_all,
        type_operations=type_operations,
        color_operations=_color_operations(modifier.get("color_operations", [])),
        add_abilities=_ability_values(
            modifier["add_abilities"], field="modifier.add_abilities"
        ),
        remove_abilities=_ability_values(
            modifier["remove_abilities"], field="modifier.remove_abilities"
        ),
        remove_all_abilities=remove_all,
        add_rules_text=_rules_text_values(modifier["add_rules_text"]),
        add_ability_fragments=_ability_fragment_values(
            modifier["add_ability_fragments"]
        ),
        power=power,
        toughness=toughness,
        base_power=base_power,
        base_toughness=base_toughness,
        quantity=quantity,
        quantity_power=quantity_power,
        quantity_toughness=quantity_toughness,
        default_creature_stats=default_creature_stats,
        base_stats_from_quantity=base_stats_from_quantity,
        set_name=set_name,
    )


def _has_characteristic_modifier(
    node: AttachedFixedCharacteristicsNode,
) -> bool:
    return bool(
        node.type_operations
        or node.color_operations
        or node.add_abilities
        or node.remove_abilities
        or node.remove_all_abilities
        or node.add_rules_text
        or node.add_ability_fragments
        or node.power
        or node.toughness
        or node.base_power is not None
        or node.quantity is not None
        or node.set_name is not None
    )


def _validate_named_creature_transformation(node):
    from ..creature_subtypes import canonical_creature_subtype

    if (node.subject_types_all != ("creature",) or len(node.type_operations) != 2
            or node.type_operations[0] != ContinuousOperation("set_types", ["Creature"], field="card_types")
            or node.type_operations[1].op != "set_types" or node.type_operations[1].field != "subtypes"
            or not node.type_operations[1].value
            or any(canonical_creature_subtype(kind) is None for kind in node.type_operations[1].value)
            or len(node.color_operations) != 1
            or node.color_operations[0].op not in {"set_colors", "remove_all_colors"}
            or not node.remove_all_abilities or node.base_power is None
            or any((node.add_abilities, node.remove_abilities, node.add_rules_text, node.add_ability_fragments,
                    node.power, node.toughness, node.quantity))):
        raise SemanticNodeError("An attached name setting requires one closed creature transformation")


@dataclass(frozen=True, slots=True)
class AttachedFixedCharacteristicsHandler:
    """CR 611.3 live characteristic effect over the attached object."""

    handler_id: str = ATTACHED_FIXED_CHARACTERISTICS_HANDLER_ID
    schema_version: int = 1
    family: str = "continuous.attached.fixed_characteristics"
    event: str = "characteristics.evaluate"
    rule_references: tuple[str, ...] = (
        "301.5",
        "303.4",
        "604.1",
        "611.3a",
        "611.3b",
        "613.1d",
        "613.1f",
        "613.1g",
        "613.6",
        "701.3c",
    )
    capability_dependencies: tuple[str, ...] = (
        "continuous.attached.fixed_characteristics",
    )

    def validate(
        self, descriptor: Mapping[str, Any]
    ) -> AttachedFixedCharacteristicsNode:
        validate_handler_envelope(
            self, descriptor, {"condition", "modifier"}, require_integer_version=True,
        )
        node = _attached_characteristics_node(
            _subject_types(descriptor["condition"]),
            descriptor["modifier"],
        )
        if not _has_characteristic_modifier(node):
            raise SemanticNodeError(
                "attached characteristics require at least one modifier"
            )
        if node.base_stats_from_quantity and (
            node.subject_types_all != ("creature",) or node.base_power is not None
            or node.power or node.toughness or node.type_operations or node.color_operations
            or node.add_abilities or node.remove_abilities or node.remove_all_abilities
            or node.add_rules_text or node.add_ability_fragments
        ):
            raise SemanticNodeError("An equipped life-total setting supplies only one creature's base stat pair")
        if node.set_name is not None:
            _validate_named_creature_transformation(node)
        return node

    def lower(
        self,
        descriptor: Mapping[str, Any],
        context: ContinuousEffectSourceContext,
    ) -> tuple[ContinuousEffect, ...]:
        node = self.validate(descriptor)
        if context.attached_object is None:
            return ()
        if node.base_stats_from_quantity:
            quantity = context.resolved_base_stat_quantity
            if quantity is None:
                return ()
            node = replace(node, base_power=quantity, base_toughness=quantity, quantity=None)
        from ..protection_attachment_exceptions import bind_attached_protection_exceptions
        node = bind_attached_protection_exceptions(
            node, context.source_logical_object_id, context.attached_object.logical_object_id,
        )
        node = replace(node, add_ability_fragments=_bind_granting_attachment(node.add_ability_fragments, context))
        common = {
            "source_id": context.source_object_id,
            "timestamp": context.source_timestamp,
            "origin": ContinuousEffectOrigin.STATIC_ABILITY,
            "relation": ContinuousEffectRelation.SOURCE_ATTACHED_TO_OBJECT,
            "related_object": context.attached_object,
            "applies": ObjectQuerySpec(
                zones=("battlefield",),
                # The name layer precedes type changes. The Aura's legal attachment
                # already supplies the creature shared by every layer of this effect.
                types_all=() if node.set_name is not None else node.subject_types_all,
            ),
        }
        from .fixed_characteristic_effects import fixed_characteristic_effects
        effects = fixed_characteristic_effects(node, context, common=common)
        if node.set_name is not None:
            return (ContinuousEffect(
                effect_id=f"{context.source_object_id}:{context.component_id}:3",
                layer=Layer.TEXT, sublayer="3",
                operations=(ContinuousOperation("set_name", node.set_name),),
                **common,
            ), *effects)
        if not node.default_creature_stats:
            return effects
        return (*effects, ContinuousEffect(
            effect_id=f"{context.source_object_id}:{context.component_id}:7a-default",
            layer=Layer.POWER_TOUGHNESS,
            sublayer="7a",
            operations=(ContinuousOperation("default_creature_stats"),),
            **common,
        ))


__all__ = [
    "ATTACHED_FIXED_CHARACTERISTICS_HANDLER_ID",
    "AttachedFixedCharacteristicsHandler",
    "AttachedFixedCharacteristicsNode",
    "GRANTED_SOURCE_REFERENCES_ANNOTATION",
    "rebind_granted_source_reference",
    "rebind_granted_source_references_for_card",
]
