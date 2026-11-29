from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from typing import Any, Mapping, Protocol, Sequence

from ..replacement import CreateAdditionalToken, MultiplyTokenCreation
from ..replacement.immutable import thaw_value
from ..replacement.operations import (
    MATCH_PENDING_ADDITIONAL_TOKEN_HANDLER_ID, MATCH_PENDING_TOKEN_QUANTITY,
    ReplaceCreatureTokenDefinition, ReplacePredefinedArtifactTokenSet,
)
from ..creature_token_definition_replacement import (
    CREATURE_TOKEN_DEFINITION_CAPABILITY, CREATURE_TOKEN_DEFINITION_HANDLER,
    CREATURE_TOKEN_TRIPLING_CAPABILITY, CREATURE_TOKEN_TRIPLING_HANDLER,
    PREDEFINED_TOKEN_SET_CAPABILITY, PREDEFINED_TOKEN_SET_HANDLER, PREDEFINED_TOKEN_SET_SUBTYPES,
)
from ..fixed_token_production import (
    TOKEN_LITERAL_NAME_VERSION_FIELD,
    FixedTokenProductionError,
    literal_token_name_version,
)
from ..replacement_effects import (
    ReplaceableEvent,
    ReplacementBatchChoice,
    ReplacementClass,
    ReplacementEffect,
    ReplacementEventBatch,
    ReplacementSelection,
    advance_replacement_batch,
)
from ..rules.capabilities import load_default_capability_registry
from .component_registry import (
    RuntimeComponentRegistry,
    exact_fields,
    nonempty_strings,
)
from .context import SemanticNodeError
from ..standard_token_abilities import (
    TOKEN_ABILITY_PROFILE_FIELD,
    standard_token_characteristics,
)


_ADDITIONAL_TOKEN_HANDLER_ID = "replacement.token.additional.v1"
_GENERIC_ADDITIONAL_TOKEN_HANDLER_ID = "replacement.token.additional.v2"
MATCH_PENDING_ADDITIONAL_TOKEN_CAPABILITY = "token.creation.additional_matching_pending_quantity"
_TOKEN_QUANTITY_HANDLER_ID = "replacement.token.quantity.v1"
GLOBAL_TOKEN_QUANTITY_HANDLER_ID = "replacement.token.global_quantity.v1"
GLOBAL_TOKEN_QUANTITY_CAPABILITY = "token.creation.global_quantity_replacement"


@dataclass(frozen=True, slots=True)
class TokenDefinition:
    name: str
    type_line: str
    colors: tuple[str, ...] = ()
    power: str | None = None
    toughness: str | None = None
    keywords: tuple[str, ...] = ()
    display_text: str = ""
    ability_profile: str | None = None
    literal_name_version: int | None = None

    @classmethod
    def from_mapping(cls, value: Mapping[str, Any]) -> "TokenDefinition":
        allowed = {
            "name",
            "type_line",
            "colors",
            "power",
            "toughness",
            "keywords",
            "display_text",
            "ability_profile",
            TOKEN_LITERAL_NAME_VERSION_FIELD,
        }
        unknown = sorted(set(value) - allowed)
        if unknown:
            raise SemanticNodeError(
                "additional token has unknown fields: " + ", ".join(unknown)
            )
        try:
            name_version = literal_token_name_version(value)
        except FixedTokenProductionError as exc:
            raise SemanticNodeError(str(exc)) from exc
        name = str(value.get("name") or "").strip()
        type_line = str(value.get("type_line") or "").strip()
        if not name or not type_line:
            raise SemanticNodeError(
                "additional token requires nonempty name and type_line"
            )
        colors = nonempty_strings(
            value.get("colors", []), field="token.colors"
        )
        keywords = nonempty_strings(
            value.get("keywords", []), field="token.keywords"
        )
        power = value.get("power")
        toughness = value.get("toughness")
        display_text = value.get("display_text", "")
        if type(display_text) is not str:
            raise SemanticNodeError(
                "additional token display_text must be a string"
            )
        ability_profile = value.get("ability_profile")
        if ability_profile is not None and (
            type(ability_profile) is not str or not ability_profile
        ):
            raise SemanticNodeError(
                "additional token ability_profile must be null or nonempty"
            )
        if (power is None) != (toughness is None):
            raise SemanticNodeError(
                "additional token power and toughness must appear together"
            )
        return cls(
            name=name,
            type_line=type_line,
            colors=colors,
            power=None if power is None else str(power),
            toughness=None if toughness is None else str(toughness),
            keywords=keywords,
            display_text=display_text,
            ability_profile=ability_profile,
            literal_name_version=name_version,
        )

    def characteristics(self) -> dict[str, Any]:
        value: dict[str, Any] = {
            "type_line": self.type_line,
            "colors": list(self.colors),
            "keywords": list(self.keywords),
        }
        if self.power is not None:
            value["power"] = self.power
            value["toughness"] = self.toughness
        if self.display_text:
            value["display_text"] = self.display_text
        if self.ability_profile is not None:
            value[TOKEN_ABILITY_PROFILE_FIELD] = self.ability_profile
        if self.literal_name_version is not None:
            value[TOKEN_LITERAL_NAME_VERSION_FIELD] = self.literal_name_version
        try:
            return standard_token_characteristics(value)
        except ValueError as exc:
            raise SemanticNodeError(str(exc)) from exc


@dataclass(frozen=True, slots=True)
class AdditionalTokenReplacementNode:
    created_types_all: tuple[str, ...]
    created_subtypes_all: tuple[str, ...]
    event_controller: str
    quantity: int | str
    token: TokenDefinition


@dataclass(frozen=True, slots=True)
class TokenCreationReplacementContext:
    source_ref: str
    source_controller: str
    event_controller: str
    created_types: tuple[str, ...]
    created_subtypes: tuple[str, ...] = ()
    component_id: str = ""
    pending_quantity: int | None = None

    def __post_init__(self) -> None:
        if not self.source_ref:
            raise SemanticNodeError("A token replacement source ref is required")
        if not self.source_controller or not self.event_controller:
            raise SemanticNodeError(
                "Token replacement controllers must be nonempty"
            )
        if self.pending_quantity is not None and (type(self.pending_quantity) is not int or self.pending_quantity < 0):
            raise SemanticNodeError("Pending token quantity must be a nonnegative integer")
        for field_name in ("created_types", "created_subtypes"):
            supplied = getattr(self, field_name)
            if not isinstance(supplied, (list, tuple)) or any(
                type(value) is not str or not value.strip()
                for value in supplied
            ):
                raise SemanticNodeError(
                    f"Token replacement context {field_name} must be "
                    "nonempty strings"
                )
            normalized = tuple(
                sorted(value.casefold().strip() for value in supplied)
            )
            if len(normalized) != len(set(normalized)):
                raise SemanticNodeError(
                    f"Token replacement context {field_name} must be unique"
                )
            object.__setattr__(self, field_name, normalized)


def _token_characteristic_parts(
    type_line: str,
) -> tuple[tuple[str, ...], tuple[str, ...]]:
    left, separator, right = type_line.partition("—")
    card_types = tuple(
        sorted(
            {
                value
                for value in left.strip().casefold().split()
                if value and value != "token"
            }
        )
    )
    subtypes = tuple(
        sorted(set(right.strip().casefold().split()))
    ) if separator else ()
    return card_types, subtypes


@dataclass(frozen=True, slots=True)
class AdditionalTokenIntent:
    handler_id: str
    source_ref: str
    quantity: int
    token: TokenDefinition


@dataclass(frozen=True, slots=True)
class TokenCreationReplacementResolution:
    batch: ReplacementEventBatch
    event: ReplaceableEvent
    effects: tuple[ReplacementEffect, ...]
    journal: tuple[ReplacementSelection, ...]
    pending: ReplacementBatchChoice | None
    consumed_selections: int

    @property
    def tokens(self) -> tuple[Mapping[str, Any], ...]:
        return tuple(
            token
            for token in self.event.payload.get("tokens", ())
            if isinstance(token, Mapping)
        )


def token_creation_replacement_event(
    *,
    event_id: str,
    controller: str,
    tokens: Sequence[Mapping[str, Any]],
    created_types: Sequence[str],
    created_subtypes: Sequence[str],
) -> ReplaceableEvent:
    return ReplaceableEvent(
        event_id=event_id,
        kind="token.create",
        affected_player=controller,
        payload={
            "event_controller": controller,
            "created_types": sorted(set(created_types)),
            "created_subtypes": sorted(set(created_subtypes)),
            "tokens": [dict(token) for token in tokens],
        },
    )


def resolve_token_creation_replacements(
    *,
    event_id: str,
    controller: str,
    tokens: Sequence[Mapping[str, Any]],
    created_types: Sequence[str],
    created_subtypes: Sequence[str],
    effects: Sequence[ReplacementEffect],
    apnap_order: Sequence[str],
    selections: Sequence[str | None | Mapping[str, Any]] = (),
    require_all_selections: bool = True,
) -> TokenCreationReplacementResolution:
    event = token_creation_replacement_event(
        event_id=event_id, controller=controller, tokens=tokens,
        created_types=created_types, created_subtypes=created_subtypes,
    )
    progress = advance_replacement_batch(
        ReplacementEventBatch(
            batch_id=f"replacement:{event_id}",
            events=(event,),
            apnap_order=tuple(apnap_order),
        ),
        tuple(effects),
        selections=tuple(selections),
        require_all_selections=require_all_selections,
    )
    resolved_event = progress.batch.events[0]
    return TokenCreationReplacementResolution(
        batch=progress.batch,
        event=resolved_event,
        effects=tuple(effects),
        journal=progress.batch.journal,
        pending=progress.pending,
        consumed_selections=progress.consumed_selections,
    )


class TokenCreationReplacementHandler(Protocol):
    handler_id: str
    schema_version: int
    family: str
    event: str
    rule_references: tuple[str, ...]
    capability_dependencies: tuple[str, ...]

    def validate(
        self, descriptor: Mapping[str, Any]
    ) -> AdditionalTokenReplacementNode: ...

    def lower(
        self,
        descriptor: Mapping[str, Any],
        context: TokenCreationReplacementContext,
    ) -> tuple[AdditionalTokenIntent, ...]: ...

    def replacement_effect(
        self,
        descriptor: Mapping[str, Any],
        context: TokenCreationReplacementContext,
    ) -> ReplacementEffect: ...


@dataclass(frozen=True, slots=True)
class AdditionalTokenReplacementHandler:
    handler_id: str = _ADDITIONAL_TOKEN_HANDLER_ID
    schema_version: int = 2
    family: str = "replacement.fixed_additional_token"
    event: str = "token.create"
    rule_references: tuple[str, ...] = (
        "111.2",
        "614.1",
        "614.1a",
        "614.4",
        "614.5",
        "614.6",
        "614.16",
    )
    capability_dependencies: tuple[str, ...] = (
        "token.creation.additional_replacement",
    )

    def validate(
        self, descriptor: Mapping[str, Any]
    ) -> AdditionalTokenReplacementNode:
        exact_fields(
            descriptor,
            {
                "handler_id",
                "schema_version",
                "event",
                "condition",
                "quantity",
                "token",
            },
            field="runtime handler",
        )
        if descriptor["handler_id"] != self.handler_id:
            raise SemanticNodeError("Runtime handler ID does not match registry")
        if descriptor["schema_version"] != self.schema_version:
            raise SemanticNodeError(
                f"Unsupported {self.handler_id} schema version"
            )
        if descriptor["event"] != self.event:
            raise SemanticNodeError(
                f"{self.handler_id} must handle {self.event}"
            )
        condition = descriptor["condition"]
        if not isinstance(condition, Mapping):
            raise SemanticNodeError("runtime handler condition must be an object")
        exact_fields(
            condition,
            {"event_controller", "created_types_all"},
            field="runtime handler condition",
        )
        event_controller = str(condition["event_controller"])
        if event_controller != "source_controller":
            raise SemanticNodeError(
                "additional token replacement currently requires "
                "event_controller=source_controller"
            )
        created_types = tuple(
            value.casefold()
            for value in nonempty_strings(
                condition["created_types_all"],
                field="condition.created_types_all",
            )
        )
        if not created_types:
            raise SemanticNodeError(
                "additional token replacement requires a created token type"
            )
        quantity = descriptor["quantity"]
        if type(quantity) is not int or quantity < 1:
            raise SemanticNodeError(
                "additional token replacement quantity must be positive"
            )
        token = descriptor["token"]
        if not isinstance(token, Mapping):
            raise SemanticNodeError("runtime handler token must be an object")
        return AdditionalTokenReplacementNode(
            created_types_all=created_types,
            created_subtypes_all=(),
            event_controller=event_controller,
            quantity=quantity,
            token=TokenDefinition.from_mapping(token),
        )

    def lower(
        self,
        descriptor: Mapping[str, Any],
        context: TokenCreationReplacementContext,
    ) -> tuple[AdditionalTokenIntent, ...]:
        node = self.validate(descriptor)
        if context.event_controller != context.source_controller:
            return ()
        event_types = {value.casefold() for value in context.created_types}
        if not set(node.created_types_all).issubset(event_types):
            return ()
        return (
            AdditionalTokenIntent(
                handler_id=self.handler_id,
                source_ref=context.source_ref,
                quantity=node.quantity,
                token=node.token,
            ),
        )

    def replacement_effect(
        self,
        descriptor: Mapping[str, Any],
        context: TokenCreationReplacementContext,
    ) -> ReplacementEffect:
        """Compile one source descriptor into the shared CR 614/616 event form."""

        node = self.validate(descriptor)
        component_id = context.component_id or (
            f"{node.token.name.casefold()}:{node.quantity}"
        )
        token_types, token_subtypes = _token_characteristic_parts(
            node.token.type_line
        )
        return ReplacementEffect(
            effect_id=(
                f"{self.handler_id}:{context.source_ref}:{component_id}"
            ),
            source_id=context.source_ref,
            event_kind=self.event,
            replacement_class=ReplacementClass.OTHER,
            conditions={
                "event_controller": {"eq": context.source_controller},
                "created_types": {
                    "contains_all": list(node.created_types_all)
                },
            },
            operations=(CreateAdditionalToken(
                name=node.token.name,
                quantity=node.quantity,
                characteristics=node.token.characteristics(),
                card_types=token_types,
                subtypes=token_subtypes,
                handler_id=self.handler_id,
                source_ref=context.source_ref,
            ),),
            label=(
                f"{context.source_ref}: create {node.quantity} additional "
                f"{node.token.name} token"
                + ("s" if node.quantity != 1 else "")
            ),
        )


@dataclass(frozen=True, slots=True)
class GenericAdditionalTokenReplacementHandler:
    """Closed fixed and pending-quantity additional-token replacement family."""

    handler_id: str = _GENERIC_ADDITIONAL_TOKEN_HANDLER_ID
    schema_version: int = 2
    family: str = "replacement.fixed_additional_token"
    event: str = "token.create"
    rule_references: tuple[str, ...] = (
        "111.2",
        "614.1",
        "614.1a",
        "614.4",
        "614.5",
        "614.6",
        "614.16",
    )
    capability_dependencies: tuple[str, ...] = (
        "token.creation.additional_replacement",
    )

    def validate(
        self, descriptor: Mapping[str, Any]
    ) -> AdditionalTokenReplacementNode:
        exact_fields(
            descriptor,
            {
                "handler_id",
                "schema_version",
                "event",
                "condition",
                "quantity",
                "token",
            },
            field="runtime handler",
        )
        if descriptor["handler_id"] != self.handler_id:
            raise SemanticNodeError("Runtime handler ID does not match registry")
        if type(descriptor["schema_version"]) is not int or descriptor["schema_version"] != self.schema_version:
            raise SemanticNodeError(
                f"Unsupported {self.handler_id} schema version"
            )
        if descriptor["event"] != self.event:
            raise SemanticNodeError(
                f"{self.handler_id} must handle {self.event}"
            )
        condition = descriptor["condition"]
        if not isinstance(condition, Mapping):
            raise SemanticNodeError("runtime handler condition must be an object")
        exact_fields(
            condition,
            {
                "event_controller",
                "created_types_all",
                "created_subtypes_all",
            },
            field="runtime handler condition",
        )
        event_controller = str(condition["event_controller"])
        if event_controller != "source_controller":
            raise SemanticNodeError(
                "additional token replacement requires "
                "event_controller=source_controller"
            )
        created_types = tuple(
            sorted(
                value.casefold()
                for value in nonempty_strings(
                    condition["created_types_all"],
                    field="condition.created_types_all",
                )
            )
        )
        created_subtypes = tuple(
            sorted(
                value.casefold()
                for value in nonempty_strings(
                    condition["created_subtypes_all"],
                    field="condition.created_subtypes_all",
                )
            )
        )
        if len(created_types) != len(set(created_types)):
            raise SemanticNodeError(
                "condition.created_types_all values must be unique"
            )
        if len(created_subtypes) != len(set(created_subtypes)):
            raise SemanticNodeError(
                "condition.created_subtypes_all values must be unique"
            )
        quantity = descriptor["quantity"]
        if self.schema_version == 3:
            if type(quantity) is not str or quantity != MATCH_PENDING_TOKEN_QUANTITY or created_types or created_subtypes:
                raise SemanticNodeError("Matching pending tokens requires the unfiltered current creation quantity")
        elif type(quantity) is not int or quantity < 1:
            raise SemanticNodeError("Additional token replacement quantity must be positive")
        token = descriptor["token"]
        if not isinstance(token, Mapping):
            raise SemanticNodeError("runtime handler token must be an object")
        return AdditionalTokenReplacementNode(
            created_types_all=created_types,
            created_subtypes_all=created_subtypes,
            event_controller=event_controller,
            quantity=quantity,
            token=TokenDefinition.from_mapping(token),
        )

    def lower(
        self,
        descriptor: Mapping[str, Any],
        context: TokenCreationReplacementContext,
    ) -> tuple[AdditionalTokenIntent, ...]:
        node = self.validate(descriptor)
        if context.event_controller != context.source_controller:
            return ()
        event_types = {value.casefold() for value in context.created_types}
        event_subtypes = {
            value.casefold() for value in context.created_subtypes
        }
        if not set(node.created_types_all).issubset(event_types):
            return ()
        if not set(node.created_subtypes_all).issubset(event_subtypes):
            return ()
        quantity = context.pending_quantity if node.quantity == MATCH_PENDING_TOKEN_QUANTITY else node.quantity
        if quantity is None:
            raise SemanticNodeError("Matching pending tokens needs the current creation quantity")
        if quantity == 0:
            return ()
        return (
            AdditionalTokenIntent(
                handler_id=self.handler_id,
                source_ref=context.source_ref,
                quantity=quantity,
                token=node.token,
            ),
        )

    def replacement_effect(
        self,
        descriptor: Mapping[str, Any],
        context: TokenCreationReplacementContext,
    ) -> ReplacementEffect:
        node = self.validate(descriptor)
        component_id = context.component_id or (
            f"{node.token.name.casefold()}:{node.quantity}"
        )
        token_types, token_subtypes = _token_characteristic_parts(
            node.token.type_line
        )
        conditions: dict[str, Any] = {
            "event_controller": {"eq": context.source_controller},
        }
        if node.created_types_all:
            conditions["created_types"] = {
                "contains_all": list(node.created_types_all)
            }
        if node.created_subtypes_all:
            conditions["created_subtypes"] = {
                "contains_all": list(node.created_subtypes_all)
            }
        return ReplacementEffect(
            effect_id=(
                f"{self.handler_id}:{context.source_ref}:{component_id}"
            ),
            source_id=context.source_ref,
            event_kind=self.event,
            replacement_class=ReplacementClass.OTHER,
            conditions=conditions,
            operations=(CreateAdditionalToken(
                name=node.token.name,
                quantity=node.quantity,
                characteristics=node.token.characteristics(),
                card_types=token_types,
                subtypes=token_subtypes,
                handler_id=self.handler_id,
                source_ref=context.source_ref,
            ),),
            label=(
                f"{context.source_ref}: create one additional {node.token.name} token for each pending token"
                if node.quantity == MATCH_PENDING_TOKEN_QUANTITY
                else f"{context.source_ref}: create {node.quantity} additional {node.token.name} token"
                + ("s" if node.quantity != 1 else "")
            ),
        )


@dataclass(frozen=True, slots=True)
class TokenQuantityReplacementHandler:
    """Closed mandatory token quantity multiplier."""

    handler_id: str = _TOKEN_QUANTITY_HANDLER_ID
    schema_version: int = 1
    family: str = "replacement.token_quantity"
    event: str = "token.create"
    rule_references: tuple[str, ...] = (
        "111.2",
        "614.1",
        "614.1a",
        "614.4",
        "614.5",
        "614.6",
        "614.16",
        "616.1",
    )
    capability_dependencies: tuple[str, ...] = (
        "token.creation.quantity_replacement",
    )

    creature_only: bool = False
    controller_scoped: bool = True

    def validate(self, descriptor: Mapping[str, Any]) -> int:
        exact_fields(
            descriptor,
            {
                "handler_id",
                "schema_version",
                "event",
                "condition",
                "multiplier",
            },
            field="runtime handler",
        )
        if descriptor["handler_id"] != self.handler_id:
            raise SemanticNodeError("Runtime handler ID does not match registry")
        if type(descriptor["schema_version"]) is not int or descriptor["schema_version"] != self.schema_version:
            raise SemanticNodeError(
                f"Unsupported {self.handler_id} schema version"
            )
        if descriptor["event"] != self.event:
            raise SemanticNodeError(f"{self.handler_id} must handle {self.event}")
        condition = descriptor["condition"]
        if not isinstance(condition, Mapping):
            raise SemanticNodeError("runtime handler condition must be an object")
        expected = {"event_controller": "source_controller"} if self.controller_scoped else {}
        if self.creature_only:
            expected["created_types"] = ["creature"]
        if thaw_value(condition) != expected:
            raise SemanticNodeError("Token multiplication requires its closed controller and member scope")
        multiplier = descriptor["multiplier"]
        if type(multiplier) is not int or multiplier != (3 if self.creature_only else 2):
            raise SemanticNodeError("Token multiplication requires its fixed positive factor")
        return multiplier

    def lower(
        self,
        descriptor: Mapping[str, Any],
        context: TokenCreationReplacementContext,
    ) -> tuple[AdditionalTokenIntent, ...]:
        self.validate(descriptor)
        return ()

    def replacement_effect(
        self,
        descriptor: Mapping[str, Any],
        context: TokenCreationReplacementContext,
    ) -> ReplacementEffect:
        multiplier = self.validate(descriptor)
        conditions = (
            {"event_controller": {"eq": context.source_controller}}
            if self.controller_scoped else {"tokens": {"not_in": [[], None]}}
        )
        if self.creature_only:
            conditions["created_types"] = {"contains_all": ["creature"]}
        return ReplacementEffect(
            effect_id=(
                f"{self.handler_id}:{context.source_ref}:"
                f"{context.component_id or 'quantity'}"
            ),
            source_id=context.source_ref,
            event_kind=self.event,
            replacement_class=ReplacementClass.OTHER,
            conditions=conditions,
            operations=(
                MultiplyTokenCreation(
                    creature_only=self.creature_only,
                    factor=multiplier,
                    handler_id=self.handler_id,
                    source_ref=context.source_ref,
                ),
            ),
            label=(f"{context.source_ref}: create three times that many creature tokens" if self.creature_only
                   else f"{context.source_ref}: create twice that many tokens"),
        )


@dataclass(frozen=True, slots=True)
class GlobalTokenQuantityReplacementHandler(TokenQuantityReplacementHandler):
    handler_id: str = GLOBAL_TOKEN_QUANTITY_HANDLER_ID
    capability_dependencies: tuple[str, ...] = (GLOBAL_TOKEN_QUANTITY_CAPABILITY,)
    controller_scoped: bool = False


@dataclass(frozen=True, slots=True)
class CreatureTokenQuantityReplacementHandler(TokenQuantityReplacementHandler):
    handler_id: str = CREATURE_TOKEN_TRIPLING_HANDLER
    capability_dependencies: tuple[str, ...] = (CREATURE_TOKEN_TRIPLING_CAPABILITY,)
    creature_only: bool = True


@dataclass(frozen=True, slots=True)
class CreatureTokenDefinitionReplacementHandler:
    """Controller-scoped substitution over current creature creation members."""

    handler_id: str = CREATURE_TOKEN_DEFINITION_HANDLER
    schema_version: int = 1
    family: str = "replacement.token.creature_definition"
    event: str = "token.create"
    rule_references: tuple[str, ...] = ("111.3", "614.5", "614.6", "614.16", "616.1")
    capability_dependencies: tuple[str, ...] = (CREATURE_TOKEN_DEFINITION_CAPABILITY,)

    def validate(self, descriptor: Mapping[str, Any]) -> TokenDefinition:
        exact_fields(
            descriptor, {"handler_id", "schema_version", "event", "condition", "definition"},
            field="creature token definition replacement",
        )
        if (
            descriptor["handler_id"] != self.handler_id or descriptor["event"] != self.event
            or type(descriptor["schema_version"]) is not int or descriptor["schema_version"] != self.schema_version
            or thaw_value(descriptor["condition"]) != {
                "event_controller": "source_controller", "created_types": ["creature"],
            }
        ):
            raise SemanticNodeError("Creature token definition replacement requires its fixed controller scope")
        if not isinstance(descriptor["definition"], Mapping):
            raise SemanticNodeError("Creature token definition data must be an object")
        definition = TokenDefinition.from_mapping(descriptor["definition"])
        if "creature" not in _token_characteristic_parts(definition.type_line)[0]:
            raise SemanticNodeError("Creature token definition replacement must produce a creature")
        definition.characteristics()
        return definition

    def lower(self, descriptor, context) -> tuple[AdditionalTokenIntent, ...]:
        self.validate(descriptor)
        return ()

    def replacement_effect(self, descriptor, context):
        definition = self.validate(descriptor)
        return ReplacementEffect(
            effect_id=f"{self.handler_id}:{context.source_ref}:{context.component_id}",
            source_id=context.source_ref,
            event_kind=self.event,
            replacement_class=ReplacementClass.OTHER,
            conditions={
                "event_controller": {"eq": context.source_controller},
                "created_types": {"contains_all": ["creature"]},
            },
            operations=(ReplaceCreatureTokenDefinition(
                name=definition.name, characteristics=definition.characteristics(),
                handler_id=self.handler_id, source_ref=context.source_ref,
            ),),
            label=f"{context.source_ref}: replace the creature token definitions",
        )


@dataclass(frozen=True, slots=True)
class PredefinedArtifactTokenSetReplacementHandler:
    """Current controller-scoped substitution on the token creation batch."""

    handler_id: str = PREDEFINED_TOKEN_SET_HANDLER
    schema_version: int = 1
    family: str = "replacement.token.predefined_artifact_set"
    event: str = "token.create"
    rule_references: tuple[str, ...] = (
        "111.10a", "111.10b", "111.10f", "614.5", "614.6", "616.1", "616.2", "701.7b",
    )
    capability_dependencies: tuple[str, ...] = (PREDEFINED_TOKEN_SET_CAPABILITY,)

    def validate(self, descriptor: Mapping[str, Any]) -> None:
        exact_fields(
            descriptor, {"handler_id", "schema_version", "event", "event_controller"},
            field="predefined artifact token set replacement",
        )
        if (descriptor["handler_id"] != self.handler_id or descriptor["event"] != self.event
                or type(descriptor["schema_version"]) is not int or descriptor["schema_version"] != self.schema_version
                or descriptor["event_controller"] != "source_controller"):
            raise SemanticNodeError("Predefined artifact token substitution requires its fixed controller scope")

    def lower(self, descriptor, context) -> tuple[AdditionalTokenIntent, ...]:
        self.validate(descriptor)
        return ()

    def replacement_effect(self, descriptor, context):
        self.validate(descriptor)
        return ReplacementEffect(
            effect_id=f"{self.handler_id}:{context.source_ref}:{context.component_id}",
            source_id=context.source_ref,
            event_kind=self.event,
            replacement_class=ReplacementClass.OTHER,
            conditions={
                "event_controller": {"eq": context.source_controller},
                "created_subtypes": {"contains_any": PREDEFINED_TOKEN_SET_SUBTYPES},
            },
            operations=(ReplacePredefinedArtifactTokenSet(self.handler_id, context.source_ref),),
            label=f"{context.source_ref}: create a Clue, a Food, and a Treasure for each matching token",
        )


class TokenCreationReplacementRegistry(
    RuntimeComponentRegistry[
        TokenCreationReplacementContext,
        AdditionalTokenIntent,
    ]
):
    def replacement_effect(
        self,
        descriptor: Mapping[str, Any],
        context: TokenCreationReplacementContext,
    ) -> ReplacementEffect:
        handler = self._handler(descriptor)
        compiler = getattr(handler, "replacement_effect", None)
        if compiler is None:
            raise SemanticNodeError(
                f"Runtime handler {handler.handler_id} cannot compile a "
                "replacement effect"
            )
        return compiler(descriptor, context)


@lru_cache(maxsize=1)
def default_token_creation_replacement_registry(
) -> TokenCreationReplacementRegistry:
    registry = TokenCreationReplacementRegistry(
        (
            AdditionalTokenReplacementHandler(),
            GenericAdditionalTokenReplacementHandler(),
            GenericAdditionalTokenReplacementHandler(
                handler_id=MATCH_PENDING_ADDITIONAL_TOKEN_HANDLER_ID, schema_version=3,
                capability_dependencies=(MATCH_PENDING_ADDITIONAL_TOKEN_CAPABILITY,),
            ),
            TokenQuantityReplacementHandler(),
            GlobalTokenQuantityReplacementHandler(),
            CreatureTokenQuantityReplacementHandler(),
            CreatureTokenDefinitionReplacementHandler(),
            PredefinedArtifactTokenSetReplacementHandler(),
        )
    )
    registry.require_registered_capabilities(
        load_default_capability_registry()
    )
    return registry.freeze()
