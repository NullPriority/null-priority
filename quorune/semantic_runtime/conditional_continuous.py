from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..conditional_recipient_model import (
    ATTACHED_CREATURE_CONDITION_SUBJECT,
    attached_creature_another_creature_condition,
    attached_creature_no_other_creatures_condition,
)
from ..continuous_conditions import (
    FIXED_PUBLIC_STATE_CHARACTERISTICS_HANDLER_ID,
    FIXED_PUBLIC_STATE_GRANTED_ABILITY_HANDLER_ID,
    FIXED_PUBLIC_STATE_GRANTED_ABILITY_CAPABILITY_ID,
    FixedPublicStateConditionError,
    FixedPublicStateConditionSpec,
)
from ..continuous_effect_model import (
    ContinuousEffect,
    ContinuousEffectOrigin,
    ContinuousEffectRelation,
    ContinuousObjectIdentity,
    ContinuousOperation,
    Layer,
)
from ..keyword_abilities import FIXED_CHARACTERISTIC_KEYWORDS
from ..ability_fragments import (
    GrantedActivatedAbilitySpec, GrantedTriggeredAbilitySpec, StaticComponentSpec, ability_fragment_from_dict,
)
from ..defender_permission import DefenderAttackPermission, DEFENDER_PERMISSION_CAPABILITY, CONDITIONAL_DEFENDER_PERMISSION_HANDLER
from ..as_unblocked import AsUnblockedAssignmentPermission, AS_UNBLOCKED_CAPABILITY, CONDITIONAL_AS_UNBLOCKED_HANDLER
from ..block_capacity_model import BlockCapacitySpec, BLOCK_CAPACITY_CAPABILITY
from ..declaration_fragments import (
    DECLARATION_COMPONENT_CAPABILITY_ID,
    DeclarationRequirementTemplate,
    DeclarationRestrictionTemplate,
)
from ..object_predicate import ObjectQueryError, ObjectQuerySpec
from .component_registry import exact_fields, nonempty_strings, validate_handler_envelope
from .context import SemanticNodeError
from .continuous_components import (
    ContinuousEffectSourceContext,
    _fixed_query_effect_predicate,
    FixedQueryKeywordGrantHandler, FixedQueryProtectionGrantHandler,
)


@dataclass(frozen=True, slots=True)
class FixedPublicStateCharacteristicsNode:
    source_condition: FixedPublicStateConditionSpec
    target_kind: str
    target_controller: str | None
    predicate: ObjectQuerySpec | None
    exclude_source: bool
    subject_types_all: tuple[str, ...]
    abilities: tuple[str, ...]
    power: int
    toughness: int
    fragments: tuple[Mapping[str, Any], ...] = ()


def _validate_target(
    value: Any,
    *, allow_permanent: bool = False,
) -> tuple[
    str,
    str | None,
    ObjectQuerySpec | None,
    bool,
    tuple[str, ...],
]:
    if not isinstance(value, Mapping):
        raise SemanticNodeError("runtime handler target must be an object")
    exact_fields(
        value,
        {
            "kind",
            "target_controller",
            "predicate",
            "exclude_source",
            "types_all",
        },
        field="runtime handler target",
    )
    target_kind = value["kind"]
    if target_kind not in {"attached", "fixed_query", "source"}:
        raise SemanticNodeError(
            "fixed public-state characteristics require a closed target kind"
        )
    if type(value["exclude_source"]) is not bool:
        raise SemanticNodeError(
            "fixed public-state source exclusion must be boolean"
        )
    raw_types = value["types_all"]
    if not isinstance(raw_types, list) or any(
        type(item) is not str or not item.strip() for item in raw_types
    ):
        raise SemanticNodeError(
            "fixed public-state target types must be strings"
        )
    subject_types_all = tuple(sorted(item.casefold() for item in raw_types))
    if len(set(subject_types_all)) != len(subject_types_all):
        raise SemanticNodeError(
            "fixed public-state target types must be unique"
        )

    predicate = None
    target_controller = value["target_controller"]
    if target_kind == "fixed_query":
        if target_controller not in {
            "any",
            "source_controller",
            "source_opponents",
        }:
            raise SemanticNodeError(
                "fixed queries require a closed controller relation"
            )
        if subject_types_all:
            raise SemanticNodeError(
                "fixed queries cannot carry attached subject types"
            )
        try:
            predicate = ObjectQuerySpec.from_dict(value["predicate"])
            from ..object_query_union import validate_receiver_union_template
            validate_receiver_union_template(predicate)
        except (ObjectQueryError, TypeError) as exc:
            raise SemanticNodeError(str(exc)) from exc
        if (
            predicate.owner is not None
            or predicate.controller is not None
            or predicate.excluded_controllers
            or predicate.exclude_ref is not None
            or predicate.known_to_actor is not None
        ):
            raise SemanticNodeError(
                "fixed public-state queries reserve owner, controller, "
                "visibility, and source exclusion"
            )
        if predicate.zones not in {(), ("battlefield",)}:
            raise SemanticNodeError(
                "fixed public-state queries are battlefield-only"
            )
    elif target_kind == "attached":
        if (
            target_controller is not None
            or value["predicate"] is not None
            or value["exclude_source"]
            or not subject_types_all and not allow_permanent
            or set(subject_types_all) - {"creature", "land"}
        ):
            raise SemanticNodeError(
                "attached public-state targets require only creature or land types"
            )
    elif (
        target_controller is not None
        or value["predicate"] is not None
        or value["exclude_source"]
        or subject_types_all
    ):
        raise SemanticNodeError(
            "source public-state targets cannot carry query fields"
        )
    return (
        target_kind,
        target_controller,
        predicate,
        value["exclude_source"],
        subject_types_all,
    )


def _validate_modifier(
    value: Any, *, allow_granted_ability: bool = False, allow_defender_permission: bool = False, allow_as_unblocked: bool = False, allow_block_capacity: bool = False, allow_declaration: bool = False, allow_typed_keywords: bool = False,
) -> tuple[tuple[str, ...], int, int, tuple[Mapping[str, Any], ...]]:
    if not isinstance(value, Mapping):
        raise SemanticNodeError("runtime handler modifier must be an object")
    fields = {"add_abilities", "power", "toughness"}
    if allow_granted_ability or allow_defender_permission or allow_as_unblocked or allow_block_capacity or allow_declaration or allow_typed_keywords:
        fields.add("add_ability_fragments")
    exact_fields(
        value,
        fields,
        field="runtime handler modifier",
    )
    if allow_typed_keywords:
        return _validate_typed_keyword_modifier(value)
    abilities = nonempty_strings(
        value["add_abilities"],
        field="modifier.add_abilities",
    )
    if any(
        ability not in FIXED_CHARACTERISTIC_KEYWORDS
        for ability in abilities
    ):
        raise SemanticNodeError(
            "fixed public-state grants require supported keywords"
        )
    power = value["power"]
    toughness = value["toughness"]
    if type(power) is not int or type(toughness) is not int:
        raise SemanticNodeError(
            "fixed public-state power/toughness modifiers must be integers"
        )
    raw_fragments = value.get("add_ability_fragments", [])
    if not isinstance(raw_fragments, list) or (
        (allow_granted_ability or allow_defender_permission or allow_as_unblocked or allow_block_capacity or allow_declaration) and len(raw_fragments) != 1
    ):
        raise SemanticNodeError("Conditional grants require exactly one fragment")
    fragments = []
    for raw in raw_fragments:
        try:
            parsed = ability_fragment_from_dict(raw) if isinstance(raw, Mapping) else None
        except (TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc
        expected = (DeclarationRequirementTemplate, DeclarationRestrictionTemplate) if allow_declaration else (BlockCapacitySpec,) if allow_block_capacity else (AsUnblockedAssignmentPermission,) if allow_as_unblocked else (DefenderAttackPermission,) if allow_defender_permission else (GrantedActivatedAbilitySpec, GrantedTriggeredAbilitySpec, StaticComponentSpec)
        if not isinstance(parsed, expected):
            raise SemanticNodeError("Conditional grants require independently compiled typed abilities")
        if isinstance(parsed, StaticComponentSpec) and parsed.schema_version not in {2, 3}:
            raise SemanticNodeError('Conditional static grants require a versioned cost reference')
        if isinstance(parsed, StaticComponentSpec) and parsed.schema_version == 3 and parsed.grant_timestamp is not None:
            raise SemanticNodeError('A conditional characteristic grant cannot prebind its effect timestamp')
        if allow_declaration and isinstance(parsed, DeclarationRestrictionTemplate) and parsed.scope not in {'self', 'source_option'}:
            raise SemanticNodeError('Conditional declaration grants require recipient-relative self scope')
        fragments.append(dict(raw))
    if not abilities and not fragments and power == 0 and toughness == 0:
        raise SemanticNodeError(
            "fixed public-state characteristics require a modifier"
        )
    return abilities, power, toughness, tuple(fragments)


def _validate_typed_keyword_modifier(value):
    """Use the same canonical label/fragment validator as ordinary query grants."""
    handler = (FixedQueryProtectionGrantHandler() if value['add_abilities'] == ['Protection']
        else FixedQueryKeywordGrantHandler())
    node = handler.validate({
        'handler_id':handler.handler_id, 'schema_version':handler.schema_version,
        'event':handler.event,
        'condition':{'target_controller':'any',
            'predicate':ObjectQuerySpec(zones=('battlefield',)).to_dict(), 'exclude_source':False},
        'modifier':{'add_abilities':value['add_abilities'],
            'add_ability_fragments':value['add_ability_fragments']},
    })
    if not node.fragments:
        raise SemanticNodeError('Conditional typed keywords require complete keyword fragments')
    if type(value['power']) is not int or type(value['toughness']) is not int:
        raise SemanticNodeError('Conditional keyword modifiers must be integers')
    return node.abilities, value['power'], value['toughness'], tuple(dict(raw) for raw in value['add_ability_fragments'])


def validate_static_public_state_condition(value: Any) -> FixedPublicStateConditionSpec:
    """Use one cycle-safe condition boundary for layer-6/7 static grants."""
    try:
        condition = FixedPublicStateConditionSpec.from_dict(value)
        if any(leaf.kind.value == 'controller_creature_numeric_exists'
               or leaf.predicate is not None and leaf.predicate.numeric_characteristic is not None
               for leaf in condition.leaf_conditions()):
            raise FixedPublicStateConditionError('Static numeric conditions require a separate layer timing owner')
    except (FixedPublicStateConditionError, TypeError) as exc:
        raise SemanticNodeError(str(exc)) from exc
    return condition


@dataclass(frozen=True, slots=True)
class FixedPublicStateCharacteristicsHandler:
    """Apply fixed layer-6/7c results behind one public-state condition."""

    handler_id: str = FIXED_PUBLIC_STATE_CHARACTERISTICS_HANDLER_ID
    schema_version: int = 1
    family: str = "continuous.characteristics.fixed_public_state"
    event: str = "characteristics.evaluate"
    rule_references: tuple[str, ...] = (
        "604.1",
        "611.3a",
        "611.3b",
        "611.3c",
        "613.1f",
        "613.1g",
        "613.4c",
        "613.6",
    )
    capability_dependencies: tuple[str, ...] = (
        "continuous.characteristics.fixed_public_state",
    )

    def may_affect_static_components(self, descriptor: Mapping[str, Any]) -> bool:
        """Keep fragment-producing variants in the live component-presence scan."""
        if self.schema_version != 1:
            return True
        if type(self).lower is not FixedPublicStateCharacteristicsHandler.lower:
            return True
        return bool(self.validate(descriptor).fragments)

    def validate(
        self, descriptor: Mapping[str, Any]
    ) -> FixedPublicStateCharacteristicsNode:
        if 'recipient' in descriptor:
            from ..conditional_recipient_model import validate_conditional_recipient_descriptor
            validate_conditional_recipient_descriptor(descriptor)
        validate_handler_envelope(
            self, descriptor,
            {
                'source_condition',
                'target',
                'modifier',
                *({'recipient'} if 'recipient' in descriptor else ()),
                *({'condition_subject'} if 'condition_subject' in descriptor else ()),
            },
            require_integer_version=True,
        )
        source_condition = validate_static_public_state_condition(descriptor['source_condition'])

        abilities, power, toughness, fragments = _validate_modifier(
            descriptor["modifier"], allow_granted_ability=self.schema_version == 2,
            allow_defender_permission=self.schema_version == 3,
            allow_as_unblocked=self.schema_version == 4,
            allow_block_capacity=self.schema_version == 5,
            allow_declaration=self.schema_version == 6,
            allow_typed_keywords=self.schema_version == 7,
        )
        allow_permanent = self.schema_version == 2 and any(
            isinstance(fragment := ability_fragment_from_dict(value), StaticComponentSpec)
            and fragment.schema_version == 3 for value in fragments)
        (
            target_kind,
            target_controller,
            predicate,
            exclude_source,
            subject_types_all,
        ) = _validate_target(descriptor["target"], allow_permanent=allow_permanent)
        if "condition_subject" in descriptor and (
            self.handler_id != FIXED_PUBLIC_STATE_CHARACTERISTICS_HANDLER_ID
            or descriptor["condition_subject"] != ATTACHED_CREATURE_CONDITION_SUBJECT
            or "recipient" in descriptor
            or target_kind != "attached" or subject_types_all != ("creature",)
            or target_controller is not None or predicate is not None or exclude_source
            or (source_condition, abilities) not in {
                (attached_creature_no_other_creatures_condition(), ("Intimidate",)),
                (attached_creature_another_creature_condition(), ("Shroud",)),
            }
            or power or toughness or fragments
        ):
            raise SemanticNodeError("An attached-creature condition requires its exact keyword result")
        return FixedPublicStateCharacteristicsNode(
            source_condition=source_condition,
            target_kind=target_kind,
            target_controller=target_controller,
            predicate=predicate,
            exclude_source=exclude_source,
            subject_types_all=subject_types_all,
            abilities=abilities,
            power=power,
            toughness=toughness,
            fragments=fragments,
        )

    def lower(
        self,
        descriptor: Mapping[str, Any],
        context: ContinuousEffectSourceContext,
    ) -> tuple[ContinuousEffect, ...]:
        node = self.validate(descriptor)
        snapshot = context.public_state
        if snapshot is None:
            raise SemanticNodeError(
                "fixed public-state characteristics require a state snapshot"
            )
        if not node.source_condition.matches(snapshot):
            return ()

        relation = ContinuousEffectRelation.NONE
        related_object = None
        if node.target_kind == "source":
            if not context.source_logical_object_id:
                raise SemanticNodeError(
                    "source characteristics require logical object identity"
                )
            relation = ContinuousEffectRelation.SOURCE_OBJECT
            related_object = ContinuousObjectIdentity(
                object_id=context.source_object_id,
                logical_object_id=context.source_logical_object_id,
            )
            predicate = ObjectQuerySpec(zones=("battlefield",))
        elif node.target_kind == "attached":
            if context.attached_object is None:
                return ()
            relation = ContinuousEffectRelation.SOURCE_ATTACHED_TO_OBJECT
            related_object = context.attached_object
            predicate = ObjectQuerySpec(
                zones=("battlefield",),
                types_all=node.subject_types_all,
            )
        else:
            assert node.predicate is not None
            predicate = _fixed_query_effect_predicate(
                node.predicate,
                target_controller=str(node.target_controller),
                exclude_source=node.exclude_source,
                context=context,
            )

        common = {
            "source_id": context.source_object_id,
            "timestamp": context.source_timestamp,
            "origin": ContinuousEffectOrigin.STATIC_ABILITY,
            "applies": predicate,
            "relation": relation,
            "related_object": related_object,
        }
        effects: list[ContinuousEffect] = []
        if node.abilities or node.fragments:
            effects.append(
                ContinuousEffect(
                    effect_id=(
                        f"{context.source_object_id}:{context.component_id}:6"
                    ),
                    layer=Layer.ABILITY,
                    sublayer="6",
                    operations=tuple(
                        ContinuousOperation("add_ability", ability)
                        for ability in node.abilities
                    ) + tuple(ContinuousOperation("add_ability_fragment", fragment) for fragment in node.fragments),
                    **common,
                )
            )
        if node.power or node.toughness:
            effects.append(
                ContinuousEffect(
                    effect_id=(
                        f"{context.source_object_id}:{context.component_id}:7c"
                    ),
                    layer=Layer.POWER_TOUGHNESS,
                    sublayer="7c",
                    operations=(
                        ContinuousOperation(
                            "modify_power_toughness",
                            [node.power, node.toughness],
                        ),
                    ),
                    **common,
                )
            )
        return tuple(effects)


@dataclass(frozen=True, slots=True)
class FixedPublicStateGrantedAbilityHandler(FixedPublicStateCharacteristicsHandler):
    """Apply one independently compiled grant through the conditional owner."""

    handler_id: str = FIXED_PUBLIC_STATE_GRANTED_ABILITY_HANDLER_ID
    schema_version: int = 2
    family: str = "continuous.ability.fixed_public_state_grant"
    capability_dependencies: tuple[str, ...] = (
        FIXED_PUBLIC_STATE_GRANTED_ABILITY_CAPABILITY_ID,
        "continuous.characteristics.fixed_public_state",
    )


@dataclass(frozen=True, slots=True)
class ConditionalTypedKeywordHandler(FixedPublicStateCharacteristicsHandler):
    """Keep typed keyword meaning behind the existing live state predicate."""
    handler_id: str = 'continuous.characteristics.public-state-keywords.v1'
    schema_version: int = 7
    capability_dependencies: tuple[str, ...] = (
        'continuous.characteristics.fixed_public_state', 'continuous.ability.fixed_query_keyword_grant',
    )


@dataclass(frozen=True, slots=True)
class ConditionalDeclarationGrantHandler(FixedPublicStateCharacteristicsHandler):
    """Grant one recipient-relative declaration rule and fixed modifiers."""

    handler_id: str = 'continuous.declaration.public-state.v1'
    schema_version: int = 6
    family: str = 'continuous.declaration.public_state'
    capability_dependencies: tuple[str, ...] = (
        DECLARATION_COMPONENT_CAPABILITY_ID,
        'continuous.characteristics.fixed_public_state',
    )


@dataclass(frozen=True, slots=True)
class ConditionalDefenderPermissionHandler(FixedPublicStateCharacteristicsHandler):
    handler_id: str = CONDITIONAL_DEFENDER_PERMISSION_HANDLER
    schema_version: int = 3
    family: str = 'continuous.defender_permission.public_state'
    rule_references: tuple[str, ...] = ('609.4', '702.3b', '613.1f', '508.1c')
    capability_dependencies: tuple[str, ...] = (DEFENDER_PERMISSION_CAPABILITY, 'continuous.characteristics.fixed_public_state')


@dataclass(frozen=True, slots=True)
class ConditionalBlockCapacityHandler(FixedPublicStateCharacteristicsHandler):
    handler_id: str = 'continuous.block-capacity.public-state.v1'
    schema_version: int = 5
    family: str = 'continuous.block_capacity.public_state'
    rule_references: tuple[str,...] = ('509.1a','611.3a','613.1f')
    capability_dependencies: tuple[str,...] = (BLOCK_CAPACITY_CAPABILITY,'continuous.characteristics.fixed_public_state')


@dataclass(frozen=True, slots=True)
class ConditionalAsUnblockedAssignmentHandler(FixedPublicStateCharacteristicsHandler):
    handler_id: str = CONDITIONAL_AS_UNBLOCKED_HANDLER
    schema_version: int = 4
    family: str = 'continuous.as_unblocked_assignment.public_state'
    rule_references: tuple[str,...] = ('609.4','510.1c','613.1f')
    capability_dependencies: tuple[str,...] = (AS_UNBLOCKED_CAPABILITY,'continuous.characteristics.fixed_public_state')


@dataclass(frozen=True, slots=True)
class GraveyardStaticCharacteristicsHandler(FixedPublicStateCharacteristicsHandler):
    handler_id: str = 'continuous.characteristics.graveyard-public-state.v1'
    family: str = 'continuous.characteristics.graveyard_public_state'
    rule_references: tuple[str, ...] = ('109.5', '113.6b', '611.3a', '611.3b', '613.1f', '613.7')
    capability_dependencies: tuple[str, ...] = (
        'continuous.ability.graveyard_static_grant', 'continuous.characteristics.fixed_public_state',
    )

    def validate(self, descriptor):
        node = super(GraveyardStaticCharacteristicsHandler, self).validate(descriptor)
        if node.target_kind != 'fixed_query' or node.power or node.toughness or node.fragments:
            raise SemanticNodeError('Graveyard grants require independently closed battlefield recipients')
        return node


__all__ = [
    "FIXED_PUBLIC_STATE_CHARACTERISTICS_HANDLER_ID",
    "FixedPublicStateCharacteristicsHandler",
    "FixedPublicStateCharacteristicsNode",
    "FixedPublicStateGrantedAbilityHandler",
]
