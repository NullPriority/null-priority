from __future__ import annotations
from ..entry_copy import copiable_oracle_id
from ..rules import source_power_damage_floor

from dataclasses import dataclass, field, replace
from ..native_rules import native
native_source_counter_damage_amount = native.native_source_counter_damage_amount
from ..counter_names import normalized_counter_name
from ..continuous_effect_values import ContinuousObjectIdentity
from ..replacement.immutable import freeze_value, thaw_value
from functools import lru_cache
from typing import Any, Mapping, Protocol, Sequence

from ..replacement_effects import (
    PreventAmount,
    RedirectDamage,
    ReplacementClass,
    ReplacementEffect,
)
from ..replacement.operations import HALF_ROUNDED_UP_PREVENTION_VERSION, amount_modifier_operations
from ..damage_modifier_state import DamageModifierError, DamagePreventionScope
from ..entry_designations import (
    LINKED_PLAYER_DAMAGE_CAPABILITIES, LINKED_PLAYER_DAMAGE_HANDLER_ID, linked_player_damage_descriptor,
)
from ..rules.capabilities import load_default_capability_registry
from ..damage_prevention_permission import StaticUnpreventableDamageSpec
from ..received_damage_model import (
    FIXED_DAMAGE_REMAINDER_CAPABILITY, FIXED_DAMAGE_REMAINDER_HANDLER, FixedDamageRemainderScope,
)
from .component_registry import RuntimeComponentRegistry, exact_fields
from .context import SemanticNodeError
from .counter_prevention import FixedCounterPreventionHandler, COUNTER_PREVENTION_HANDLER


from ..rules.damage_capability_shapes import (
    HALF_DAMAGE_PREVENTION_CAPABILITY, HALF_DAMAGE_PREVENTION_HANDLER, half_damage_prevention_descriptor,
    NONCOMBAT_PREVENTION_LIFE_GAIN_CAPABILITY,
    NONCOMBAT_PREVENTION_LIFE_GAIN_HANDLER,
    noncombat_prevention_life_gain_descriptor,
)
from ..rules.static_prevention_trigger import (
    DEPENDENCIES as STATIC_PREVENTION_TRIGGER_DEPENDENCIES,
    HANDLER as STATIC_PREVENTION_TRIGGER_HANDLER,
    static_prevention_trigger_descriptor,
)
from ..rules.prevention_component_shapes import (
    OTHER_CREATURE_COUNTER_PREVENTION_DEPENDENCIES, OTHER_CREATURE_COUNTER_PREVENTION_HANDLER,
    other_creature_counter_prevention_descriptor,
)


_QUANTITY_HANDLER_ID = "replacement.damage.quantity.v1"
_QUANTITY_V2_HANDLER_ID = "replacement.damage.quantity.v2"
ATTACHED_COMBAT_DOUBLE_HANDLER = "replacement.damage.attached_creature_combat_double.v1"
ATTACHED_COMBAT_DOUBLE_CAPABILITY = "damage.replacement.enchanted_creature_combat_double"
ATTACHED_COMBAT_DOUBLE_DEPENDENCIES = (
    ATTACHED_COMBAT_DOUBLE_CAPABILITY, "damage.replacement.static_quantity",
    "attachment.reference.current_or_lki",
)
EQUIPPED_COMBAT_DOUBLE_CAPABILITY = "damage.replacement.equipped_creature_combat_double"
EQUIPPED_COMBAT_DOUBLE_DEPENDENCIES = (
    EQUIPPED_COMBAT_DOUBLE_CAPABILITY, "damage.replacement.static_quantity",
    "attachment.reference.current_or_lki",
)
EQUIPPED_COMBAT_DOUBLE_HANDLERS = {
    "dealt": "replacement.damage.equipped_combat_double_dealt.v1",
    "received": "replacement.damage.equipped_combat_double_received.v1",
}
_RED_OR_ARTIFACT_BONUS_HANDLER_ID = "replacement.damage.red-or-artifact-bonus.v1"
_FIXED_PREVENTION_HANDLER_ID = "prevention.damage.fixed.v1"
_UNTAPPED_PREVENTION_HANDLER_ID = "prevention.damage.fixed.untapped.v3"
EQUIPPED_PREVENTION_HANDLER = "prevention.damage.fixed.equipped.v4"
SELF_THRESHOLD_PREVENTION_HANDLER = "prevention.damage.fixed.self_threshold.v4"
EQUIPPED_PREVENTION_DEPENDENCIES = ("damage.prevention.static_fixed", "attachment.reference.current_or_lki")
_ALL_PREVENTION_HANDLER_ID = "prevention.damage.all.v1"
STATIC_INCARNATION_PREVENTION_HANDLER = "prevention.damage.static-source-incarnation-counter.v1"
STATIC_INCARNATION_PREVENTION_CAPABILITY = "damage.prevention.static_source_incarnation_counter"
_STATIC_REDIRECTION_HANDLER_ID = "replacement.damage.redirect-to-source.v1"
ATTACHED_CREATURE_REDIRECTION_HANDLER_ID = "replacement.damage.redirect-to-enchanted-creature.v1"
ATTACHED_CREATURE_REDIRECTION_CAPABILITY = "damage.redirection.static_to_enchanted_creature"
ATTACHED_CREATURE_REDIRECTION_DEPENDENCIES = (
    ATTACHED_CREATURE_REDIRECTION_CAPABILITY,
)
EQUIPPED_CREATURE_REDIRECTION_HANDLER_ID = "replacement.damage.redirect-to-equipped-creature.v1"
EQUIPPED_CREATURE_REDIRECTION_CAPABILITY = "damage.redirection.static_to_equipped_creature"
EQUIPPED_CREATURE_REDIRECTION_DEPENDENCIES = (EQUIPPED_CREATURE_REDIRECTION_CAPABILITY,)
_ATTACHED_REDIRECTION_DESTINATIONS = {
    ATTACHED_CREATURE_REDIRECTION_HANDLER_ID: "enchanted_creature",
    EQUIPPED_CREATURE_REDIRECTION_HANDLER_ID: "equipped_creature",
}
_RELATIONS = {"any", "source_controller", "opponent"}
_TARGET_KINDS = {"player", "permanent"}


class DamageReplacementHost(Protocol):
    semantics: Any
    state: Any
    active_seats: list[str]

    def _semantic_event_sources(
        self, *, zones: set[str] | None = None
    ) -> list[Any]: ...

    def semantic_program_is_current_trusted(self, program: Any) -> bool: ...

    def _effective_card_data(self, card: Any) -> Mapping[str, Any]: ...


@dataclass(frozen=True, slots=True)
class DamageReplacementCondition:
    source_controller_relation: str
    target_controller_relation: str
    target_kinds: tuple[str, ...]
    source_types_all: tuple[str, ...]
    target_types_all: tuple[str, ...]
    combat: bool | None
    source_types_any: tuple[str, ...] = ()
    source_colors_all: tuple[str, ...] = ()
    exclude_source_ref: bool = False


@dataclass(frozen=True, slots=True)
class DamageQuantityReplacementNode:
    condition: DamageReplacementCondition
    multiplier: int
    additional: int
    source_counter: str | None = field(default=None, kw_only=True)


@dataclass(frozen=True, slots=True)
class FixedDamagePreventionNode:
    condition: DamageReplacementCondition
    amount: int


@dataclass(frozen=True, slots=True)
class AllDamagePreventionScopeNode:
    damage_kind: str
    source_controller_turn_only: bool
    scope: DamagePreventionScope
    application_group: str | None = None


@dataclass(frozen=True, slots=True)
class AllDamagePreventionNode:
    scopes: tuple[AllDamagePreventionScopeNode, ...]
    counters_on_recipient: bool = field(default=False, kw_only=True)
    damage_remaining: int | None = None
    gain_for_controller: bool = False
    half_rounded_up: bool = False


@dataclass(frozen=True, slots=True)
class StaticDamageRedirectionNode:
    condition: DamageReplacementCondition
    requires_untapped_source: bool = False


def attached_creature_redirection_descriptor(handler_id=ATTACHED_CREATURE_REDIRECTION_HANDLER_ID):
    return {
        "handler_id": handler_id,
        "schema_version": 1,
        "event": "damage",
        "condition": {
            "source_controller_relation": "any",
            "target_controller_relation": "source_controller",
            "target_kinds": ["player"],
            "source_types_all": [],
            "target_types_all": [],
            "combat": None,
        },
        "modification": {"destination": _ATTACHED_REDIRECTION_DESTINATIONS[handler_id]},
    }


@dataclass(frozen=True, slots=True)
class DamageReplacementSourceContext:
    source_ref: str
    source_controller: str
    component_id: str = ""
    source_destination: RedirectDamage | None = None
    attached_ref: str | None = None
    active_player: str | None = None
    source_identity: tuple[str, str, int] | None = None
    source_tapped: bool | None = None
    linked_player: str | None = None
    qualified_damage_entry_ids: tuple[str, ...] = ()
    qualified_damage_counter_ids: tuple[str, ...] = field(default=(), kw_only=True)
    qualified_damage_chosen_subtype: str | None = None
    source_power: int | None = field(default=None, kw_only=True)
    source_counters: Mapping[str, int] | None = field(default=None, kw_only=True)
    attached_combat_logical_id: str | None = field(default=None, kw_only=True)
    prevention_recipient: ContinuousObjectIdentity | None = field(default=None, kw_only=True)

    def __post_init__(self) -> None:
        if not self.source_ref or not self.source_controller:
            raise SemanticNodeError(
                "Damage replacement sources require a ref and controller"
            )


def _normalized_strings(
    value: Any,
    *,
    field: str,
    allowed: set[str] | None = None,
) -> tuple[str, ...]:
    if not isinstance(value, list) or any(
        not isinstance(item, str) or not item.strip() for item in value
    ):
        raise SemanticNodeError(f"{field} must be a list of nonempty strings")
    result = tuple(" ".join(item.casefold().split()) for item in value)
    if len(result) != len(set(result)):
        raise SemanticNodeError(
            f"{field} must remain unique after normalization"
        )
    unknown = sorted(set(result) - allowed) if allowed is not None else []
    if unknown:
        raise SemanticNodeError(
            f"{field} contains unsupported values: {', '.join(unknown)}"
        )
    return result


def _condition(value: Any) -> DamageReplacementCondition:
    if not isinstance(value, Mapping):
        raise SemanticNodeError(
            "Damage replacement condition must be an object"
        )
    exact_fields(
        value,
        {
            "source_controller_relation",
            "target_controller_relation",
            "target_kinds",
            "source_types_all",
            "target_types_all",
            "combat",
        },
        field="damage replacement condition",
    )
    source_relation = str(value["source_controller_relation"])
    target_relation = str(value["target_controller_relation"])
    if source_relation not in _RELATIONS or target_relation not in _RELATIONS:
        raise SemanticNodeError(
            "Damage replacement relations must be any, source_controller, "
            "or opponent"
        )
    combat = value["combat"]
    if combat is not None and type(combat) is not bool:
        raise SemanticNodeError(
            "Damage replacement combat must be a boolean or null"
        )
    return DamageReplacementCondition(
        source_controller_relation=source_relation,
        target_controller_relation=target_relation,
        target_kinds=_normalized_strings(
            value["target_kinds"],
            field="condition.target_kinds",
            allowed=_TARGET_KINDS,
        ),
        source_types_all=_normalized_strings(
            value["source_types_all"],
            field="condition.source_types_all",
        ),
        target_types_all=_normalized_strings(
            value["target_types_all"],
            field="condition.target_types_all",
        ),
        combat=combat,
    )


def _condition_v2(value: Any) -> DamageReplacementCondition:
    if not isinstance(value, Mapping):
        raise SemanticNodeError(
            "Damage replacement condition must be an object"
        )
    exact_fields(
        value,
        {
            "source_controller_relation",
            "target_controller_relation",
            "target_kinds",
            "source_types_all",
            "source_types_any",
            "source_colors_all",
            "target_types_all",
            "combat",
            "exclude_source_ref",
        },
        field="damage replacement condition",
    )
    base = _condition(
        {
            field: value[field]
            for field in (
                "source_controller_relation",
                "target_controller_relation",
                "target_kinds",
                "source_types_all",
                "target_types_all",
                "combat",
            )
        }
    )
    source_types_any = _normalized_strings(
        value["source_types_any"], field="condition.source_types_any"
    )
    source_colors_all = tuple(
        color.upper()
        for color in _normalized_strings(
            value["source_colors_all"],
            field="condition.source_colors_all",
            allowed=set("wubrgc"),
        )
    )
    exclude_source_ref = value["exclude_source_ref"]
    if type(exclude_source_ref) is not bool:
        raise SemanticNodeError(
            "Damage replacement exclude_source_ref must be a boolean"
        )
    if base.source_types_all and source_types_any:
        raise SemanticNodeError(
            "Damage replacement cannot combine all and any source types"
        )
    return DamageReplacementCondition(
        source_controller_relation=base.source_controller_relation,
        target_controller_relation=base.target_controller_relation,
        target_kinds=base.target_kinds,
        source_types_all=base.source_types_all,
        target_types_all=base.target_types_all,
        combat=base.combat,
        source_types_any=source_types_any,
        source_colors_all=source_colors_all,
        exclude_source_ref=exclude_source_ref,
    )


def _event_conditions(
    condition: DamageReplacementCondition,
    context: DamageReplacementSourceContext,
) -> dict[str, Any]:
    # CR 120.8/614.7a: once prevention reduces the amount to zero, there is no
    # damage event left for another replacement or prevention effect to modify.
    # Unpreventable damage remains positive, so CR 615.12 still applies every
    # applicable prevention effect once without reducing the amount.
    result: dict[str, Any] = {"amount": {"not_in": [0]}}
    if condition.source_controller_relation != "any":
        result["source_controller"] = (
            {"eq": context.source_controller}
            if condition.source_controller_relation == "source_controller"
            else {"not_in": [context.source_controller, None]}
        )
    if condition.target_controller_relation != "any":
        result["target_controller"] = (
            {"eq": context.source_controller}
            if condition.target_controller_relation == "source_controller"
            else {"not_in": [context.source_controller, None]}
        )
    if condition.target_kinds:
        result["target_kind"] = {"in": list(condition.target_kinds)}
    if condition.source_types_all:
        result["source_characteristics"] = {
            "contains_all": list(condition.source_types_all)
        }
    if condition.source_types_any:
        result["source_characteristics"] = {
            "contains_any": list(condition.source_types_any)
        }
    if condition.source_colors_all:
        result["source_colors"] = {
            "contains_all": list(condition.source_colors_all)
        }
    if condition.exclude_source_ref:
        result["source"] = {"not_in": [context.source_ref]}
    if condition.target_types_all:
        result["target_characteristics"] = {
            "contains_all": list(condition.target_types_all)
        }
    if condition.combat is not None:
        result["combat"] = {"eq": condition.combat}
    return result


def _validate_envelope(
    descriptor: Mapping[str, Any],
    *,
    handler_id: str,
    schema_version: int = 1,
) -> None:
    exact_fields(
        descriptor,
        {
            "handler_id",
            "schema_version",
            "event",
            "condition",
            "modification",
        },
        field="runtime handler",
    )
    if descriptor["handler_id"] != handler_id:
        raise SemanticNodeError("Runtime handler ID does not match registry")
    if descriptor["schema_version"] != schema_version:
        raise SemanticNodeError(f"Unsupported {handler_id} schema version")
    if descriptor["event"] != "damage":
        raise SemanticNodeError(f"{handler_id} must handle damage")


@dataclass(frozen=True, slots=True)
class DamageQuantityReplacementHandler:
    handler_id: str = _QUANTITY_HANDLER_ID
    schema_version: int = 1
    family: str = "replacement.damage.quantity"
    event: str = "damage"
    rule_references: tuple[str, ...] = (
        "120.4b",
        "614.1",
        "614.5",
        "616.1",
        "616.1f",
    )
    capability_dependencies: tuple[str, ...] = (
        "damage.replacement.static_quantity",
    )

    def validate(self, descriptor: Mapping[str, Any]) -> DamageQuantityReplacementNode:
        _validate_envelope(descriptor, handler_id=self.handler_id, schema_version=self.schema_version)
        modification = descriptor["modification"]
        if not isinstance(modification, Mapping):
            raise SemanticNodeError("Damage quantity modification must be an object")
        exact_fields(modification, {"multiplier", "additional"}, field="damage quantity modification")
        condition = descriptor["condition"]
        try:
            multiplier, additional, counter = native.native_decode_damage_quantity(
                thaw_value(freeze_value(modification)), descriptor["schema_version"],
                thaw_value(freeze_value(condition)) if self.schema_version == 2 else None,
                self.handler_id, self.schema_version, normalized_counter_name,
            )
        except ValueError as exc:
            raise SemanticNodeError(str(exc)) from exc
        parse = _condition_v2 if self.schema_version == 2 else _condition
        return DamageQuantityReplacementNode(parse(condition), multiplier, additional, source_counter=counter)

    def _replacement_for_node(self, node, context) -> ReplacementEffect:
        component_id = context.component_id or (
            f"{node.multiplier}x+{node.additional}"
        )
        return ReplacementEffect(
            effect_id=(
                f"{self.handler_id}:{context.source_ref}:{component_id}"
            ),
            source_id=context.source_ref,
            event_kind=self.event,
            replacement_class=ReplacementClass.OTHER,
            conditions=_event_conditions(node.condition, context),
            operations=amount_modifier_operations(node.multiplier, node.additional),
            label=f"{context.source_ref}: change damage amount",
        )

    def replacement_effect(self, descriptor, context) -> ReplacementEffect:
        return self._replacement_for_node(self.validate(descriptor), context)

    def lower(
        self,
        descriptor: Mapping[str, Any],
        context: DamageReplacementSourceContext,
    ) -> tuple[ReplacementEffect, ...]:
        return (self.replacement_effect(descriptor, context),)


def attached_combat_double_descriptor(handler_id=ATTACHED_COMBAT_DOUBLE_HANDLER):
    received = handler_id == EQUIPPED_COMBAT_DOUBLE_HANDLERS["received"]
    return {
        "handler_id": handler_id,
        "schema_version": 1,
        "event": "damage",
        "condition": {
            "source_controller_relation": "any",
            "target_controller_relation": "any",
            "target_kinds": ["permanent"] if received else ["player", "permanent"],
            "source_types_all": ["creature"] if received else [],
            "target_types_all": [],
            "combat": True,
        },
        "modification": {"multiplier": 2, "additional": 0},
    }


@dataclass(frozen=True, slots=True)
class AttachedCombatDamageDoubleHandler(DamageQuantityReplacementHandler):
    handler_id: str = ATTACHED_COMBAT_DOUBLE_HANDLER
    capability_dependencies: tuple[str, ...] = ATTACHED_COMBAT_DOUBLE_DEPENDENCIES

    def validate(self, descriptor):
        if (thaw_value(freeze_value(descriptor)) != attached_combat_double_descriptor(self.handler_id)
                or type(descriptor["schema_version"]) is not int
                or descriptor["condition"]["combat"] is not True):
            raise SemanticNodeError("Attached creature damage doubling requires its closed combat scope")
        return DamageQuantityReplacementHandler.validate(self, descriptor)

    def lower(self, descriptor, context):
        if context.attached_combat_logical_id is None:
            return ()
        replacement = self.replacement_effect(descriptor, context)
        predicate = (native.SourceQualifiedDamageDouble.equipped_combat_received_predicate
                     if self.handler_id == EQUIPPED_COMBAT_DOUBLE_HANDLERS["received"]
                     else native.SourceQualifiedDamageDouble.attached_combat_predicate)
        predicates = predicate(context.attached_combat_logical_id)
        return (replace(replacement, conditions={**replacement.conditions, **predicates}),)


def red_or_artifact_damage_bonus_descriptor():
    return {
        "handler_id": _RED_OR_ARTIFACT_BONUS_HANDLER_ID,
        "schema_version": 1,
        "event": "damage",
        "condition": {
            "source_controller_relation": "source_controller",
            "target_controller_relation": "opponent",
            "target_kinds": ["player", "permanent"],
            "source_types_all": [],
            "target_types_all": [],
            "combat": None,
        },
        "modification": {"multiplier": 1, "additional": 1},
    }


@dataclass(frozen=True, slots=True)
class RedOrArtifactDamageBonusHandler(DamageQuantityReplacementHandler):
    handler_id: str = _RED_OR_ARTIFACT_BONUS_HANDLER_ID

    def validate(self, descriptor):
        from ..replacement.immutable import FrozenMap

        if (FrozenMap(descriptor) != FrozenMap(red_or_artifact_damage_bonus_descriptor())
                or type(descriptor["schema_version"]) is not int
                or type(descriptor["modification"]["multiplier"]) is not int
                or type(descriptor["modification"]["additional"]) is not int):
            raise SemanticNodeError("The red-or-artifact damage bonus requires its exact source and recipient scope")
        return DamageQuantityReplacementHandler.validate(self, descriptor)

    def replacement_effect(self, descriptor, context):
        from ..replacement.applicability import DAMAGE_SOURCE_RED_OR_ARTIFACT_FIELD

        effect = DamageQuantityReplacementHandler.replacement_effect(self, descriptor, context)
        return replace(effect, conditions={**effect.conditions, DAMAGE_SOURCE_RED_OR_ARTIFACT_FIELD: {"eq": True}})


@dataclass(frozen=True, slots=True)
class LinkedPlayerDamageQuantityHandler(DamageQuantityReplacementHandler):
    handler_id: str = LINKED_PLAYER_DAMAGE_HANDLER_ID
    schema_version: int = 3
    rule_references: tuple[str, ...] = ("120.4b", "607.2d", "614.1", "616.1")
    capability_dependencies: tuple[str, ...] = LINKED_PLAYER_DAMAGE_CAPABILITIES

    def validate(self, descriptor: Mapping[str, Any]) -> DamageQuantityReplacementNode:
        if (
            type(descriptor.get("schema_version")) is not int or dict(descriptor) != linked_player_damage_descriptor()
            or type(descriptor["modification"]["multiplier"]) is not int
            or type(descriptor["modification"]["additional"]) is not int
        ):
            raise SemanticNodeError("Linked player damage requires one exact chosen recipient scope and doubling")
        return DamageQuantityReplacementNode(DamageReplacementCondition(
            source_controller_relation="any", target_controller_relation="any", target_kinds=("player", "permanent"),
            source_types_all=(), target_types_all=(), combat=None,
        ), multiplier=2, additional=0)

    def replacement_effect(self, descriptor, context) -> ReplacementEffect:
        if type(context.linked_player) is not str or not context.linked_player:
            raise SemanticNodeError("Linked damage requires its original current chosen player")
        effect = DamageQuantityReplacementHandler.replacement_effect(self, descriptor, context)
        return replace(effect, conditions={
            **effect.conditions, "target_controller": {"eq": context.linked_player}, "amount": {"not_in": [0]},
        })


@dataclass(frozen=True, slots=True)
class DamageQuantityReplacementV2Handler(DamageQuantityReplacementHandler):
    """Typed additive damage with fixed and active-source counter amounts."""

    handler_id: str = _QUANTITY_V2_HANDLER_ID
    schema_version: int = 2

    def _bind_current_quantity(self, descriptor, context):
        node = self.validate(descriptor)
        if node.source_counter is None:
            return node
        try:
            count = native_source_counter_damage_amount(node.source_counter, context.source_counters)
        except ValueError as exc:
            raise SemanticNodeError(str(exc)) from exc
        return replace(node, additional=count) if count is not None else None

    def replacement_effect(self, descriptor, context) -> ReplacementEffect:
        node = self._bind_current_quantity(descriptor, context)
        if node is None:
            raise SemanticNodeError("A zero source counter bonus does not modify damage")
        return self._source_counter_effect(node, context)

    def _source_counter_effect(self, node, context):
        effect = self._replacement_for_node(node, context)
        return effect if node.source_counter is None else replace(
            effect, conditions={**effect.conditions, "amount": {"not_in": [0]}},
        )

    def lower(self, descriptor, context) -> tuple[ReplacementEffect, ...]:
        node = self._bind_current_quantity(descriptor, context)
        return (self._source_counter_effect(node, context),) if node is not None else ()


@dataclass(frozen=True, slots=True)
class FixedDamagePreventionHandler:
    handler_id: str = _FIXED_PREVENTION_HANDLER_ID
    schema_version: int = 1
    family: str = "prevention.damage.fixed"
    event: str = "damage"
    rule_references: tuple[str, ...] = (
        "120.4b",
        "615.1",
        "615.6",
        "615.10",
        "615.12",
        "615.12a",
        "616.1",
        "616.1f",
    )
    capability_dependencies: tuple[str, ...] = (
        "damage.prevention.static_fixed",
    )

    def validate(
        self, descriptor: Mapping[str, Any]
    ) -> FixedDamagePreventionNode:
        _validate_envelope(descriptor, handler_id=self.handler_id, schema_version=self.schema_version)
        modification = descriptor["modification"]
        if not isinstance(modification, Mapping):
            raise SemanticNodeError(
                "Fixed prevention modification must be an object"
            )
        exact_fields(
            modification,
            {"amount"},
            field="fixed prevention modification",
        )
        amount = modification["amount"]
        if type(amount) is not int or amount < 1:
            raise SemanticNodeError(
                "Fixed prevention amount must be a positive integer"
            )
        return FixedDamagePreventionNode(
            condition=_condition(descriptor["condition"]),
            amount=amount,
        )

    def replacement_effect(
        self,
        descriptor: Mapping[str, Any],
        context: DamageReplacementSourceContext,
    ) -> ReplacementEffect:
        node = self.validate(descriptor)
        component_id = context.component_id or str(node.amount)
        return ReplacementEffect(
            effect_id=(
                f"{self.handler_id}:{context.source_ref}:{component_id}"
            ),
            source_id=context.source_ref,
            event_kind=self.event,
            replacement_class=ReplacementClass.OTHER,
            conditions=_event_conditions(node.condition, context),
            operations=({"op": "prevent", "amount": node.amount},),
            label=f"{context.source_ref}: prevent {node.amount} damage",
        )

    def lower(
        self,
        descriptor: Mapping[str, Any],
        context: DamageReplacementSourceContext,
    ) -> tuple[ReplacementEffect, ...]:
        return (self.replacement_effect(descriptor, context),)


@dataclass(frozen=True,slots=True)
class FixedDamagePreventionV2Handler(FixedDamagePreventionHandler):
    """Fixed per-event prevention over the existing extended source predicate."""
    handler_id: str='prevention.damage.fixed.v2'
    schema_version: int=2

    def validate(self,descriptor:Mapping[str,Any])->FixedDamagePreventionNode:
        _validate_envelope(descriptor,handler_id=self.handler_id,schema_version=self.schema_version)
        modification=descriptor['modification']
        if not isinstance(modification,Mapping):raise SemanticNodeError('Fixed prevention modification must be an object')
        exact_fields(modification,{'amount'},field='fixed prevention modification')
        amount=modification['amount']
        if type(amount) is not int or amount<1:raise SemanticNodeError('Fixed prevention amount must be a positive integer')
        return FixedDamagePreventionNode(condition=_condition_v2(descriptor['condition']),amount=amount)


@dataclass(frozen=True, slots=True)
class FixedUntappedDamagePreventionHandler(FixedDamagePreventionHandler):
    """Apply fixed combat prevention only while its current source is untapped."""

    handler_id: str = _UNTAPPED_PREVENTION_HANDLER_ID
    schema_version: int = 3

    def validate(self, descriptor: Mapping[str, Any]) -> FixedDamagePreventionNode:
        node = FixedDamagePreventionHandler.validate(self, descriptor)
        if node.condition != DamageReplacementCondition(
            source_controller_relation="any",
            target_controller_relation="source_controller",
            target_kinds=("player",),
            source_types_all=("creature",),
            target_types_all=(),
            combat=True,
        ):
            raise SemanticNodeError("Untapped prevention requires creature combat damage to its controller")
        return node

    def replacement_effect(self, descriptor, context) -> ReplacementEffect:
        if context.source_tapped is not False:
            raise SemanticNodeError("Fixed untapped prevention needs an untapped current source")
        return FixedDamagePreventionHandler.replacement_effect(self, descriptor, context)

    def lower(self, descriptor, context) -> tuple[ReplacementEffect, ...]:
        if context.source_tapped is True:
            self.validate(descriptor)
            return ()
        return (self.replacement_effect(descriptor, context),)


def fixed_recipient_prevention_descriptor(handler_id, amount):
    """One fixed prevention per event on the source or its equipped creature."""
    if handler_id not in (EQUIPPED_PREVENTION_HANDLER, SELF_THRESHOLD_PREVENTION_HANDLER):
        raise SemanticNodeError("Unknown fixed prevention recipient")
    if type(amount) is not int or amount < 1:
        raise SemanticNodeError("Fixed recipient prevention requires a positive integer")
    return {
        "handler_id": handler_id, "schema_version": 4, "event": "damage",
        "condition": {
            "source_controller_relation": "any", "target_controller_relation": "any",
            "target_kinds": ["permanent"], "source_types_all": [], "combat": None,
            "target_types_all": ["creature"] if handler_id == EQUIPPED_PREVENTION_HANDLER else [],
        },
        "modification": {"amount": amount},
    }


@dataclass(frozen=True, slots=True)
class FixedRecipientPreventionHandler(FixedDamagePreventionHandler):
    """Bind a live recipient, leaving amount comparisons to replacement ordering."""

    handler_id: str = SELF_THRESHOLD_PREVENTION_HANDLER
    schema_version: int = 4

    def validate(self, descriptor):
        node = FixedDamagePreventionHandler.validate(self, descriptor)
        expected = fixed_recipient_prevention_descriptor(self.handler_id, node.amount)
        if type(descriptor["schema_version"]) is not int or thaw_value(freeze_value(descriptor)) != expected:
            raise SemanticNodeError("Fixed recipient prevention requires its original damage scope")
        return node

    def replacement_effect(self, descriptor, context):
        effect = FixedDamagePreventionHandler.replacement_effect(self, descriptor, context)
        recipient = context.prevention_recipient
        if not isinstance(recipient, ContinuousObjectIdentity):
            raise SemanticNodeError("Fixed prevention requires a current recipient incarnation")
        conditions = {
            **effect.conditions, "target_object_id": {"eq": recipient.object_id},
            "target_logical_object_id": {"eq": recipient.logical_object_id},
        }
        if self.handler_id == SELF_THRESHOLD_PREVENTION_HANDLER:
            # CR 616.1f. Earlier effects can bring this event into or out of range.
            maximum = effect.operations[0].amount
            conditions["amount"] = {"gt": 0, "lte": maximum}
            return replace(effect, conditions=conditions,
                           label=f"{context.source_ref}: prevent damage of {maximum} or less")
        return replace(effect, conditions=conditions)


@dataclass(frozen=True, slots=True)
class AllDamagePreventionHandler:
    """Lower current static all-damage prevention through the shared scope."""

    handler_id: str = _ALL_PREVENTION_HANDLER_ID
    schema_version: int = 1
    family: str = "prevention.damage.all"
    event: str = "damage"
    rule_references: tuple[str, ...] = (
        "120.4b",
        "615.1",
        "615.6",
        "615.10",
        "615.12",
        "615.12a",
        "616.1",
        "616.1f",
    )
    capability_dependencies: tuple[str, ...] = (
        "damage.prevention.persistent_amount",
    )

    def validate(
        self, descriptor: Mapping[str, Any]
    ) -> AllDamagePreventionNode:
        _validate_envelope(descriptor, handler_id=self.handler_id)
        modification = descriptor["modification"]
        if not isinstance(modification, Mapping):
            raise SemanticNodeError(
                "All-damage prevention modification must be an object"
            )
        exact_fields(
            modification,
            {"amount"},
            field="all-damage prevention modification",
        )
        if modification["amount"] != "all":
            raise SemanticNodeError(
                "All-damage prevention must prevent the complete event"
            )
        condition = descriptor["condition"]
        if not isinstance(condition, Mapping):
            raise SemanticNodeError(
                "All-damage prevention condition must be an object"
            )
        exact_fields(
            condition,
            {"scopes"},
            field="all-damage prevention condition",
        )
        raw_scopes = condition["scopes"]
        if not isinstance(raw_scopes, list) or not raw_scopes:
            raise SemanticNodeError(
                "All-damage prevention scopes must be a nonempty list"
            )
        scopes: list[AllDamagePreventionScopeNode] = []
        for raw in raw_scopes:
            if not isinstance(raw, Mapping):
                raise SemanticNodeError(
                    "All-damage prevention scope entry must be an object"
                )
            expected_fields = {
                "damage_kind",
                "source_controller_turn_only",
                "scope",
            }
            if "application_group" in raw:
                expected_fields.add("application_group")
            exact_fields(
                raw,
                expected_fields,
                field="all-damage prevention scope entry",
            )
            damage_kind = str(raw["damage_kind"])
            turn_only = raw["source_controller_turn_only"]
            if damage_kind not in {"any", "combat", "noncombat"}:
                raise SemanticNodeError(
                    "All-damage prevention kind is unsupported"
                )
            if type(turn_only) is not bool:
                raise SemanticNodeError(
                    "All-damage prevention turn scope must be boolean"
                )
            application_group = raw.get("application_group")
            if application_group is not None and (
                type(application_group) is not str
                or not application_group
            ):
                raise SemanticNodeError(
                    "All-damage prevention application group must be nonempty or null"
                )
            raw_scope = raw["scope"]
            if not isinstance(raw_scope, Mapping):
                raise SemanticNodeError(
                    "All-damage prevention applicability scope is malformed"
                )
            try:
                scope = DamagePreventionScope.from_dict(raw_scope)
            except DamageModifierError as exc:
                raise SemanticNodeError(str(exc)) from exc
            if scope.source_power_max is not None or scope.excluded_source_logical_object_id is not None:
                raise SemanticNodeError("This source restriction requires a temporary combat shield")
            scopes.append(
                AllDamagePreventionScopeNode(
                    damage_kind=damage_kind,
                    source_controller_turn_only=turn_only,
                    scope=scope,
                    application_group=application_group,
                )
            )
        return AllDamagePreventionNode(scopes=tuple(scopes))

    @staticmethod
    def _resolved_ref(
        value: str | None,
        context: DamageReplacementSourceContext,
    ) -> str | None:
        if value is None:
            return None
        if value == "$source":
            return context.source_ref
        if value == "$attached":
            return context.attached_ref
        if value.startswith("$"):
            raise SemanticNodeError(
                "Static all-damage prevention has an unresolved reference"
            )
        return value

    def _resolved_scope(
        self,
        scope: DamagePreventionScope,
        context: DamageReplacementSourceContext,
    ) -> DamagePreventionScope | None:
        values = scope.to_dict()
        for field in (
            "source_ref",
            "target_ref",
            "excluded_source_ref",
            "excluded_target_ref",
        ):
            raw = values[field]
            resolved = self._resolved_ref(
                str(raw) if raw is not None else None,
                context,
            )
            if raw == "$attached" and resolved is None:
                return None
            values[field] = resolved
        try:
            return DamagePreventionScope.from_dict(values)
        except DamageModifierError as exc:
            raise SemanticNodeError(str(exc)) from exc

    def lower(
        self,
        descriptor: Mapping[str, Any],
        context: DamageReplacementSourceContext,
    ) -> tuple[ReplacementEffect, ...]:
        node = self.validate(descriptor)
        operation = PreventAmount()
        if node.counters_on_recipient:
            from ..replacement.operations import COUNTER_AFTERMATH_PREVENTION_VERSION

            operation = PreventAmount(
                schema_version=COUNTER_AFTERMATH_PREVENTION_VERSION, counter_placing_player=context.source_controller,
            )
        if node.damage_remaining is not None:
            operation = PreventAmount(schema_version=2, damage_remaining=node.damage_remaining)
        if node.gain_for_controller:
            operation = PreventAmount(schema_version=3, life_gain_player=context.source_controller)
        result = "prevent all but one damage" if node.damage_remaining is not None else "prevent all damage"
        if node.half_rounded_up:
            operation = PreventAmount(schema_version=HALF_ROUNDED_UP_PREVENTION_VERSION)
            result = "prevent half the damage, rounded up"
        effects: list[ReplacementEffect] = []
        for index, entry in enumerate(node.scopes):
            if (
                entry.source_controller_turn_only
                and context.active_player != context.source_controller
            ):
                continue
            scope = self._resolved_scope(entry.scope, context)
            if scope is None:
                continue
            conditions = scope.event_conditions(
                controller=context.source_controller
            )
            conditions["amount"] = {"not_in": [0]}
            if entry.damage_kind != "any":
                conditions["combat"] = {
                    "eq": entry.damage_kind == "combat"
                }
            component_id = context.component_id or "all"
            application_group_id = (
                f"{self.handler_id}:{context.source_ref}:{component_id}:"
                f"{entry.application_group}"
                if entry.application_group is not None
                else None
            )
            effects.append(
                ReplacementEffect(
                    effect_id=(
                        f"{self.handler_id}:{context.source_ref}:"
                        f"{component_id}:{index}"
                    ),
                    source_id=context.source_ref,
                    event_kind=self.event,
                    replacement_class=ReplacementClass.OTHER,
                    conditions=conditions,
                    operations=(operation,),
                    label=f"{context.source_ref}: {result}",
                    application_group_id=application_group_id,
                )
            )
        return tuple(effects)


MILL_PREVENTION_HANDLER = "prevention.damage.controller-twice-mill.v1"
OPPONENTS_MILL_PREVENTION_HANDLER = "prevention.damage.source-controller-opponents-mill.v1"
MILL_PREVENTION_DEPENDENCIES = (
    "damage.prevention.persistent_amount", "zone.mill.fixed", "zone.change.destination_replacement",
)


def mill_prevention_descriptor():
    return _controller_prevention_descriptor(MILL_PREVENTION_HANDLER)


def opponents_mill_prevention_descriptor():
    return {
        "handler_id": OPPONENTS_MILL_PREVENTION_HANDLER,
        "schema_version": 1, "event": "damage",
        "condition": {"scopes": [{
            "damage_kind": "any", "source_controller_turn_only": False,
            "scope": DamagePreventionScope(
                source_controller_relation="source_controller",
                target_controller_relation="opponent",
                target_kinds=("player",),
            ).to_dict(),
        }]},
        "modification": {"amount": "all"},
    }


@dataclass(frozen=True, slots=True)
class MillPreventionHandler(AllDamagePreventionHandler):
    handler_id: str = MILL_PREVENTION_HANDLER
    family: str = "prevention.damage.controller-twice-mill"
    rule_references: tuple[str, ...] = ("120.4b", "615.5", "615.12", "615.12a", "701.17")
    capability_dependencies: tuple[str, ...] = MILL_PREVENTION_DEPENDENCIES

    def validate(self, descriptor):
        if dict(descriptor) != mill_prevention_descriptor():
            raise SemanticNodeError("Mill prevention requires its exact controller-player scope")
        return AllDamagePreventionHandler.validate(self, descriptor)

    def lower(self, descriptor, context):
        from dataclasses import replace
        from ..replacement.operations import TWICE_DAMAGE_MILL_VERSION

        operation = PreventAmount(schema_version=TWICE_DAMAGE_MILL_VERSION, mill_player=context.source_controller)
        return tuple(replace(effect, operations=(operation,))
                     for effect in AllDamagePreventionHandler.lower(self, descriptor, context))


@dataclass(frozen=True, slots=True)
class OpponentsMillPreventionHandler(AllDamagePreventionHandler):
    handler_id: str = OPPONENTS_MILL_PREVENTION_HANDLER
    family: str = "prevention.damage.source-controller-opponents-mill"
    rule_references: tuple[str, ...] = ("120.4b", "615.5", "615.12", "615.12a", "701.17")
    capability_dependencies: tuple[str, ...] = MILL_PREVENTION_DEPENDENCIES

    def validate(self, descriptor):
        if dict(descriptor) != opponents_mill_prevention_descriptor():
            raise SemanticNodeError("Opponents mill prevention requires controlled sources damaging opponents")
        return AllDamagePreventionHandler.validate(self, descriptor)

    def lower(self, descriptor, context):
        from dataclasses import replace
        from ..replacement.operations import OPPONENTS_DAMAGE_MILL_VERSION

        operation = PreventAmount(
            schema_version=OPPONENTS_DAMAGE_MILL_VERSION,
            mill_opponents_of=context.source_controller,
        )
        return tuple(replace(effect, operations=(operation,))
                     for effect in AllDamagePreventionHandler.lower(self, descriptor, context))


def static_incarnation_prevention_descriptor():
    return _controller_prevention_descriptor(STATIC_INCARNATION_PREVENTION_HANDLER)


def _controller_prevention_descriptor(handler):
    return {
        "handler_id": handler,
        "schema_version": 1, "event": "damage",
        "condition": {"scopes": [{
            "damage_kind": "any", "source_controller_turn_only": False,
            "scope": DamagePreventionScope(
                target_controller_relation="source_controller", target_kinds=("player",),
            ).to_dict(),
        }]},
        "modification": {"amount": "all"},
    }


@dataclass(frozen=True, slots=True)
class StaticIncarnationPreventionHandler(AllDamagePreventionHandler):
    handler_id: str = STATIC_INCARNATION_PREVENTION_HANDLER
    family: str = "prevention.damage.static-source-incarnation-counter"
    rule_references: tuple[str, ...] = ("120.4b", "122.6", "615.5", "615.12", "615.12a", "616.1")
    capability_dependencies: tuple[str, ...] = (STATIC_INCARNATION_PREVENTION_CAPABILITY,)

    def validate(self, descriptor):
        if (type(descriptor.get("schema_version")) is not int
                or dict(descriptor) != static_incarnation_prevention_descriptor()):
            raise SemanticNodeError("Static incarnation prevention requires its exact controller-player scope")
        return AllDamagePreventionHandler.validate(self, descriptor)

    def lower(self, descriptor, context):
        from dataclasses import replace
        from ..replacement.operations import SOURCE_INCARNATION_COUNTER_PREVENTION_VERSION, StaticPreventionCounterSource

        if context.source_identity is None:
            raise SemanticNodeError("Static incarnation prevention requires its original battlefield source")
        object_id, logical_object_id, _ = context.source_identity
        counter_source = StaticPreventionCounterSource(
            context.source_ref, object_id, logical_object_id, context.source_controller,
        )
        operation = PreventAmount(schema_version=SOURCE_INCARNATION_COUNTER_PREVENTION_VERSION,
                                  source_incarnation_counter=counter_source)
        return tuple(replace(effect, operations=(operation,))
                     for effect in AllDamagePreventionHandler.lower(self, descriptor, context))


@dataclass(frozen=True, slots=True)
class OtherCreatureCounterPreventionHandler(AllDamagePreventionHandler):
    handler_id: str = OTHER_CREATURE_COUNTER_PREVENTION_HANDLER
    family: str = "prevention.damage.other-controlled-creature-counters"
    rule_references: tuple[str, ...] = ("120.4b", "120.4c", "122.6", "615.5", "615.12", "616.1")
    capability_dependencies: tuple[str, ...] = OTHER_CREATURE_COUNTER_PREVENTION_DEPENDENCIES

    def validate(self, descriptor):
        if (type(descriptor.get("schema_version")) is not int
                or dict(descriptor) != other_creature_counter_prevention_descriptor()):
            raise SemanticNodeError("Other-controlled-creature prevention requires its closed counter result")
        from ..damage_prevention_scope import other_controlled_creature_prevention_scope

        return AllDamagePreventionNode(
            scopes=(AllDamagePreventionScopeNode("any", False, other_controlled_creature_prevention_scope()),),
            counters_on_recipient=True,
        )


@dataclass(frozen=True, slots=True)
class StaticSelfPreventionTriggerHandler(AllDamagePreventionHandler):
    handler_id: str = STATIC_PREVENTION_TRIGGER_HANDLER
    family: str = "prevention.damage.static-self-triggered-reflection"
    rule_references: tuple[str, ...] = ("120.4b", "603.3b", "603.3d", "615.13", "616.1")
    capability_dependencies: tuple[str, ...] = STATIC_PREVENTION_TRIGGER_DEPENDENCIES

    def validate(self, descriptor):
        if (type(descriptor.get("schema_version")) is not int
                or dict(descriptor) != static_prevention_trigger_descriptor()):
            raise SemanticNodeError("Static reflexive prevention requires its closed self scope")
        return AllDamagePreventionHandler.validate(self, descriptor)


@dataclass(frozen=True, slots=True)
class NoncombatPreventionLifeGainHandler(AllDamagePreventionHandler):
    handler_id: str = NONCOMBAT_PREVENTION_LIFE_GAIN_HANDLER
    rule_references: tuple[str, ...] = ("109.5", "120.4c", "615.5", "615.12", "616.1")
    capability_dependencies: tuple[str, ...] = (NONCOMBAT_PREVENTION_LIFE_GAIN_CAPABILITY,)

    def validate(self, descriptor: Mapping[str, Any]) -> AllDamagePreventionNode:
        if (
            type(descriptor.get("schema_version")) is not int
            or dict(descriptor) != noncombat_prevention_life_gain_descriptor()
        ):
            raise SemanticNodeError("Intrinsic prevention life gain requires its complete noncombat controller scope")
        scope = DamagePreventionScope(
            target_controller_relation="source_controller",
            target_kinds=("player",),
        )
        return AllDamagePreventionNode(
            scopes=(AllDamagePreventionScopeNode("noncombat", False, scope),),
            gain_for_controller=True,
        )


@dataclass(frozen=True, slots=True)
class FixedDamageRemainderHandler(AllDamagePreventionHandler):
    """Compile live recipient filters and one event-local prevention operation."""

    handler_id: str = FIXED_DAMAGE_REMAINDER_HANDLER
    family: str = "prevention.damage.fixed"
    capability_dependencies: tuple[str, ...] = (FIXED_DAMAGE_REMAINDER_CAPABILITY,)

    def validate(self, descriptor):
        try:
            scope = FixedDamageRemainderScope.from_descriptor(descriptor)
        except (TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc
        other = scope.kind == "other_controlled_subtype"
        permanent = DamagePreventionScope(
            target_controller_relation="source_controller", target_kinds=("permanent",),
            target_characteristics_all=(scope.subtype or "planeswalker",),
            excluded_target_ref="$source" if other else None,
        )
        player = DamagePreventionScope(target_controller_relation="source_controller", target_kinds=("player",))
        targets = (permanent,) if other else (player, permanent)
        return AllDamagePreventionNode(
            tuple(AllDamagePreventionScopeNode("any", False, target) for target in targets),
            damage_remaining=1,
        )


@dataclass(frozen=True, slots=True)
class HalfDamagePreventionHandler(AllDamagePreventionHandler):
    handler_id: str = HALF_DAMAGE_PREVENTION_HANDLER
    family: str = "prevention.damage.fixed"
    capability_dependencies: tuple[str, ...] = (HALF_DAMAGE_PREVENTION_CAPABILITY,)

    def validate(self, descriptor: Mapping[str, Any]) -> AllDamagePreventionNode:
        if (type(descriptor.get("schema_version")) is not int
                or dict(descriptor) != half_damage_prevention_descriptor()):
            raise SemanticNodeError("Half prevention requires the current controller and controlled permanent scope")
        scope = DamagePreventionScope(target_controller_relation="source_controller", target_kinds=("permanent", "player"))
        return AllDamagePreventionNode((AllDamagePreventionScopeNode("any", False, scope),), half_rounded_up=True)


@dataclass(frozen=True, slots=True)
class StaticDamageRedirectionHandler:
    """Redirect matching damage to the current battlefield source.

    This is a static replacement component, so it has no durable resource to
    consume. It is collected only while the source is still a current,
    damageable battlefield object.
    """

    handler_id: str = _STATIC_REDIRECTION_HANDLER_ID
    schema_version: int = 1
    family: str = "replacement.damage.redirection.static"
    event: str = "damage"
    rule_references: tuple[str, ...] = (
        "614.1",
        "614.9",
        "616.1",
        "616.1f",
    )
    capability_dependencies: tuple[str, ...] = (
        "damage.redirection.static_to_source",
    )

    def validate(
        self, descriptor: Mapping[str, Any]
    ) -> StaticDamageRedirectionNode:
        _validate_envelope(descriptor, handler_id=self.handler_id)
        if self.handler_id in _ATTACHED_REDIRECTION_DESTINATIONS:
            if (type(descriptor["schema_version"]) is not int
                    or thaw_value(descriptor) != attached_creature_redirection_descriptor(self.handler_id)):
                raise SemanticNodeError("Attached-creature redirection requires all damage to the attachment controller")
            return StaticDamageRedirectionNode(condition=_condition(descriptor["condition"]))
        modification = descriptor["modification"]
        if not isinstance(modification, Mapping):
            raise SemanticNodeError(
                "Static damage redirection modification must be an object"
            )
        exact_fields(
            modification,
            {"destination"},
            field="static damage redirection modification",
        )
        if modification["destination"] != "source":
            raise SemanticNodeError(
                "Static damage redirection only supports its source"
            )
        raw = descriptor["condition"]
        if isinstance(raw, Mapping) and "redirector_untapped" in raw:
            fields = dict(raw)
            if fields.pop("redirector_untapped") is not True or type(descriptor["schema_version"]) is not int:
                raise SemanticNodeError("Untapped redirection requires its explicit current-source condition")
            condition = _condition(fields)
            if (condition.source_types_all not in {("artifact",), ("creature", "unblocked")}
                    or condition != DamageReplacementCondition(
                        "any", "source_controller", ("player",), condition.source_types_all, (), None,
                    )):
                raise SemanticNodeError("Untapped redirection requires qualified damage to the controller")
            return StaticDamageRedirectionNode(condition, requires_untapped_source=True)
        condition = _condition(raw)
        # Both historical self-redirections match every damage source. A
        # qualified scope without its tap condition is an incomplete program.
        if condition.source_types_all:
            raise SemanticNodeError("Qualified damage redirection requires the untapped-source condition")
        return StaticDamageRedirectionNode(condition=condition)

    def replacement_effect(
        self,
        descriptor: Mapping[str, Any],
        context: DamageReplacementSourceContext,
    ) -> ReplacementEffect:
        node = self.validate(descriptor)
        if node.requires_untapped_source and context.source_tapped is not False:
            raise SemanticNodeError("Static redirection requires a currently untapped source")
        if context.source_destination is None:
            raise SemanticNodeError(
                "Static damage redirection requires a current damageable "
                "source snapshot"
            )
        component_id = context.component_id or "source"
        conditions = _event_conditions(node.condition, context)
        attachment_destination = _ATTACHED_REDIRECTION_DESTINATIONS.get(self.handler_id)
        if attachment_destination is None:
            # The source can cover other permanents its controller controls.
            conditions["target"] = {"not_in": [context.source_ref]}
        return ReplacementEffect(
            effect_id=(
                f"{self.handler_id}:{context.source_ref}:{component_id}"
            ),
            source_id=context.source_ref,
            event_kind=self.event,
            replacement_class=ReplacementClass.OTHER,
            conditions=conditions,
            operations=(context.source_destination,),
            label=f"{context.source_ref}: redirect damage to "
                  + (f"the {attachment_destination.replace('_', ' ')}" if attachment_destination else "this source"),
        )

    def lower(
        self,
        descriptor: Mapping[str, Any],
        context: DamageReplacementSourceContext,
    ) -> tuple[ReplacementEffect, ...]:
        if context.source_tapped is True and self.validate(descriptor).requires_untapped_source:
            return ()
        return (self.replacement_effect(descriptor, context),)


class DamageReplacementRegistry(
    RuntimeComponentRegistry[
        DamageReplacementSourceContext,
        ReplacementEffect | StaticUnpreventableDamageSpec,
    ]
):
    def replacement_effect(
        self,
        descriptor: Mapping[str, Any],
        context: DamageReplacementSourceContext,
    ) -> ReplacementEffect:
        return self._compile_replacement_effect(descriptor, context)


@lru_cache(maxsize=1)
def default_damage_replacement_registry() -> DamageReplacementRegistry:
    from .damage_permissions import StaticUnpreventableDamageHandler
    from ..rules.combat_damage_counters_mill import (
        COMBAT_DAMAGE_COUNTERS_MILL_CAPABILITY,
        CombatDamageCountersMillHandler,
    )
    from ..rules.source_qualified_damage_double import SourceQualifiedDamageDoubleHandler
    capabilities = load_default_capability_registry()
    registry = DamageReplacementRegistry(
        (
            DamageQuantityReplacementHandler(),
            DamageQuantityReplacementV2Handler(),
            AttachedCombatDamageDoubleHandler(),
            *(AttachedCombatDamageDoubleHandler(handler_id=handler, capability_dependencies=EQUIPPED_COMBAT_DOUBLE_DEPENDENCIES)
              for handler in EQUIPPED_COMBAT_DOUBLE_HANDLERS.values()),
            RedOrArtifactDamageBonusHandler(),
            SourceQualifiedDamageDoubleHandler(),
            source_power_damage_floor.PowerFloorHandler(),
            LinkedPlayerDamageQuantityHandler(),
            FixedDamagePreventionHandler(),
            FixedDamagePreventionV2Handler(),
            FixedUntappedDamagePreventionHandler(),
            FixedRecipientPreventionHandler(),
            FixedRecipientPreventionHandler(handler_id=EQUIPPED_PREVENTION_HANDLER,
                                             capability_dependencies=EQUIPPED_PREVENTION_DEPENDENCIES),
            AllDamagePreventionHandler(),
            OtherCreatureCounterPreventionHandler(),
            StaticSelfPreventionTriggerHandler(),
            StaticIncarnationPreventionHandler(),
            MillPreventionHandler(),
            OpponentsMillPreventionHandler(),
            NoncombatPreventionLifeGainHandler(),
            FixedDamageRemainderHandler(),
            HalfDamagePreventionHandler(),
            StaticDamageRedirectionHandler(),
            StaticDamageRedirectionHandler(
                handler_id=ATTACHED_CREATURE_REDIRECTION_HANDLER_ID,
                capability_dependencies=ATTACHED_CREATURE_REDIRECTION_DEPENDENCIES,
            ),
            StaticDamageRedirectionHandler(
                handler_id=EQUIPPED_CREATURE_REDIRECTION_HANDLER_ID,
                capability_dependencies=EQUIPPED_CREATURE_REDIRECTION_DEPENDENCIES,
            ),
            FixedCounterPreventionHandler(),
            StaticUnpreventableDamageHandler(),
            *(
                (CombatDamageCountersMillHandler(),)
                if capabilities.capability(COMBAT_DAMAGE_COUNTERS_MILL_CAPABILITY) is not None
                else ()
            ),
        )
    )
    return registry.freeze_with_capabilities(capabilities)


def _damage_replacement_programs_for_current_source(host, source, zone):
    if zone == "battlefield":
        return host.semantics.runtime_handler_programs_for_oracle(
            copiable_oracle_id(source), active_zone=zone, event="damage",
        )
    if zone != "command" or source.object_kind != "emblem":
        return ()
    from ..emblem_programs import command_emblem_programs

    return tuple(program for program in command_emblem_programs(
        host.semantics, source, program_is_trusted=host.semantic_program_is_current_trusted,
    ) if program.event == "damage")


def collect_damage_replacement_effects(
    host: DamageReplacementHost,
    *,
    sources: Sequence[Any] | None = None,
    source_zones: Mapping[str, str] | None = None,
) -> tuple[ReplacementEffect, ...]:
    """Compile active source-pinned damage components once per batch."""

    candidates = (
        list(sources)
        if sources is not None
        else host._semantic_event_sources(zones={"battlefield", "command"})
    )
    registry = default_damage_replacement_registry()
    effects: list[ReplacementEffect] = []
    qualified_entry_ids = None
    qualified_counter_ids_by_controller: dict[tuple[str, str | None], tuple[str, ...]] = {}
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
    from ..rules.source_qualified_damage_double import (
        HANDLER as QUALIFIED_DAMAGE_HANDLER, current_committed_entry_incarnations,
        current_counter_source_ids, current_replacement_chosen_subtype,
        required_counter_type, requires_chosen_subtype,
        requires_committed_entry_incarnations, requires_counter_source_ids,
    )
    from .current_ability_components import program_has_current_ability_fragments

    for source in candidates:
        active_zone = (
            source_zones.get(source.object_id, source.zone)
            if source_zones is not None
            else source.zone
        )
        if (
            active_zone not in {"battlefield", "command"}
            or source.phased_out
            or source.controller not in host.active_seats
        ):
            continue
        programs = _damage_replacement_programs_for_current_source(host, source, active_zone)
        for program in programs:
            if not host.semantic_program_is_current_trusted(program):
                continue
            requires_current_ability = (
                CURRENT_ABILITY_FRAGMENT_COVERAGE in program.coverage
                or any(handler.get("handler_id") in {
                    _UNTAPPED_PREVENTION_HANDLER_ID, _ALL_PREVENTION_HANDLER_ID, *_ATTACHED_REDIRECTION_DESTINATIONS,
                    EQUIPPED_PREVENTION_HANDLER, SELF_THRESHOLD_PREVENTION_HANDLER,
                } for handler in program.handlers)
            )
            if active_zone == "battlefield" and requires_current_ability and not program_has_current_ability_fragments(
                program, host._effective_card_data(source),
            ):
                continue
            for descriptor_index, descriptor in enumerate(program.handlers):
                handler_id = descriptor.get("handler_id")
                source_entries, source_counter_ids, chosen_source_subtype = (), (), None
                if descriptor.get("handler_id") == QUALIFIED_DAMAGE_HANDLER:
                    if requires_committed_entry_incarnations(descriptor):
                        if qualified_entry_ids is None:
                            qualified_entry_ids = current_committed_entry_incarnations(host.state)
                        source_entries = qualified_entry_ids
                    elif requires_counter_source_ids(descriptor):
                        counter_type = required_counter_type(descriptor)
                        cache_key = (source.controller, counter_type)
                        if cache_key not in qualified_counter_ids_by_controller:
                            qualified_counter_ids_by_controller[cache_key] = current_counter_source_ids(
                                host.state, source.controller, counter_type,
                            )
                        source_counter_ids = qualified_counter_ids_by_controller[cache_key]
                    elif requires_chosen_subtype(descriptor):
                        chosen_source_subtype = current_replacement_chosen_subtype(source)
                linked_player = None
                if descriptor.get("handler_id") == LINKED_PLAYER_DAMAGE_HANDLER_ID:
                    from ..rules.linked_entry_opponent import current_linked_entry_player

                    linked_player = current_linked_entry_player(host, source)
                    if linked_player is None:
                        continue
                source_destination = None
                redirects_to_attachment = handler_id in _ATTACHED_REDIRECTION_DESTINATIONS
                if handler_id == _STATIC_REDIRECTION_HANDLER_ID or redirects_to_attachment:
                    source_destination = _current_redirect_destination(
                        host, source, handler_id, redirects_to_attachment,
                    )
                    if source_destination is None:
                        continue
                attached = host.state.cards.get(
                    getattr(source, "attached_to", None) or ""
                )
                attached_combat_logical_id = None
                prevention_recipient = None
                if handler_id == SELF_THRESHOLD_PREVENTION_HANDLER:
                    prevention_recipient = ContinuousObjectIdentity(source.object_id, source.logical_object_id)
                equipped = handler_id in EQUIPPED_COMBAT_DOUBLE_HANDLERS.values() or handler_id == EQUIPPED_PREVENTION_HANDLER
                if handler_id == ATTACHED_COMBAT_DOUBLE_HANDLER or equipped:
                    from ..attachments import attached_object_identity
                    from ..characteristic_evaluation import type_parts

                    identity = attached_object_identity(host.state.cards, source)
                    if identity is None or attached is None:
                        continue
                    _, source_subtypes, _ = type_parts(str(host._effective_card_data(source).get("type_line") or ""))
                    attached_types, _, _ = type_parts(str(host._effective_card_data(attached).get("type_line") or ""))
                    required_subtype = "equipment" if equipped else "aura"
                    if required_subtype not in source_subtypes or "creature" not in attached_types:
                        continue
                    if handler_id == EQUIPPED_PREVENTION_HANDLER:
                        prevention_recipient = identity
                    else:
                        attached_combat_logical_id = identity.logical_object_id
                effects.extend(
                    registry.lower(
                        descriptor,
                        DamageReplacementSourceContext(
                            source_ref=source.ref,
                            source_controller=source.controller,
                            component_id=f"{program.key}:{descriptor_index}",
                            source_destination=source_destination,
                            attached_ref=(
                                attached.ref
                                if attached is not None
                                and attached.zone == "battlefield"
                                and not attached.phased_out
                                else None
                            ),
                            attached_combat_logical_id=attached_combat_logical_id,
                            prevention_recipient=prevention_recipient,
                            active_player=host.state.active_player,
                            source_tapped=getattr(source, "tapped", None),
                            linked_player=linked_player,
                            qualified_damage_entry_ids=source_entries,
                            qualified_damage_counter_ids=source_counter_ids,
                            qualified_damage_chosen_subtype=chosen_source_subtype,
                            source_power=(source_power_damage_floor.current_power(host, source)
                                          if handler_id == source_power_damage_floor.HANDLER else None),
                            source_counters=(source.counters
                                if active_zone == "battlefield" and descriptor.get("handler_id") == _QUANTITY_V2_HANDLER_ID else None),
                            source_identity=(source.object_id, source.logical_object_id,
                                source.counters.get('+1/+1', 0))
                                if descriptor.get('handler_id') in {COUNTER_PREVENTION_HANDLER, STATIC_INCARNATION_PREVENTION_HANDLER} else None,
                        ),
                    )
                )
    return tuple(effects)


def _current_redirect_destination(host, source, handler_id, redirects_to_attachment):
    from ..damage import DamageError, recipient_snapshot

    destination_card = source
    if redirects_to_attachment:
        from ..attachments import attached_object_identity
        from ..characteristic_evaluation import type_parts

        if handler_id == EQUIPPED_CREATURE_REDIRECTION_HANDLER_ID:
            values = host._effective_card_data(source)
            if "equipment" not in type_parts(str(values.get("type_line") or ""))[1]:
                return None
        identity = attached_object_identity(host.state.cards, source)
        if identity is None:
            return None
        destination_card = host.state.cards[identity.object_id]
    try:
        destination = recipient_snapshot(
            host,
            destination_card.ref,
            actor=source.controller,
        )
    except DamageError as exc:
        if redirects_to_attachment:
            return None
        raise SemanticNodeError(
            "A static damage-redirection source is not "
            "currently damageable"
        ) from exc
    if redirects_to_attachment and "creature" not in destination.types:
        return None
    return RedirectDamage(
        target=destination.ref,
        target_kind=destination.kind,
        target_controller=destination.controller,
        target_object_id=destination.object_id,
        target_logical_object_id=(
            destination.logical_object_id
        ),
        target_owner=destination.owner,
        target_types=destination.types,
        target_subtypes=destination.subtypes,
        target_scope_facts=destination.scope_facts,
        target_combat_partners=destination.combat_partners,
        target_colors=destination.colors,
        target_supertypes=destination.supertypes,
    )
