from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from typing import Any, Mapping

from ..card_programs.admission import REQUIRES_COMPLETE_CARD_PROGRAM_FIELD
from ..morph import (
    DISGUISE_CAST_METHOD,
    FACE_DOWN_CAST_METHODS,
    FACE_DOWN_METHOD_CAPABILITY_IDS,
    FACE_DOWN_METHOD_HANDLER_IDS,
    FACE_DOWN_METHOD_RUNTIME_EVENTS,
    FixedManaMorphSpec,
    MEGAMORPH_CAST_METHOD,
    MORPH_CAPABILITY_ID,
    MORPH_CAST_METHOD,
    MORPH_HANDLER_ID,
    MORPH_RUNTIME_EVENT,
    MorphError,
    VARIABLE_X_FACE_DOWN_METHOD_CAPABILITY_IDS,
    VARIABLE_X_FACE_DOWN_METHOD_HANDLER_IDS,
    VARIABLE_X_MORPH_CAPABILITY_ID,
    VARIABLE_X_MORPH_HANDLER_ID,
    VariableXFaceDownMethodSpec,
)
from ..rules.capabilities import load_default_capability_registry
from .component_registry import RuntimeComponentRegistry, exact_fields
from .context import SemanticNodeError
from .semantic_runtime_helpers_12 import shared_validate_descriptor_fields


@dataclass(frozen=True, slots=True)
class FixedManaMorphHandler:
    method: str = MORPH_CAST_METHOD
    handler_id: str = MORPH_HANDLER_ID
    schema_version: int = 1
    family: str = "casting.morph.fixed_mana"
    event: str = MORPH_RUNTIME_EVENT
    rule_references: tuple[str, ...] = (
        "116.2b",
        "702.37",
        "702.37a",
        "702.37c",
        "702.37e",
        "708.2",
        "708.4",
        "708.5",
        "708.8",
        "708.9",
    )
    capability_dependencies: tuple[str, ...] = (MORPH_CAPABILITY_ID,)

    def __post_init__(self) -> None:
        if self.method not in FACE_DOWN_CAST_METHODS:
            raise ValueError("Unsupported face-down runtime method")
        if self.handler_id != FACE_DOWN_METHOD_HANDLER_IDS[self.method]:
            raise ValueError("Face-down runtime handler ID mismatch")
        if self.event != FACE_DOWN_METHOD_RUNTIME_EVENTS[self.method]:
            raise ValueError("Face-down runtime event mismatch")
        if self.capability_dependencies != (
            FACE_DOWN_METHOD_CAPABILITY_IDS[self.method],
        ):
            raise ValueError("Face-down runtime capability mismatch")

    def validate(self, descriptor: Mapping[str, Any]) -> FixedManaMorphSpec:
        payload_field = (
            "morph"
            if self.method == MORPH_CAST_METHOD
            else "face_down_method"
        )
        exact_fields(
            descriptor,
            {
                "handler_id",
                "schema_version",
                "event",
                REQUIRES_COMPLETE_CARD_PROGRAM_FIELD,
                payload_field,
            },
            field="fixed-mana face-down method handler",
        )
        shared_validate_descriptor_fields(
            descriptor,
            handler_id=self.handler_id,
            handler_id_msg="Face-down method handler ID mismatch",
            schema_version=self.schema_version,
            schema_version_msg="Unsupported face-down method handler schema version",
            event=self.event,
            event_msg="Face-down method handler event mismatch",
            complete_card_field=REQUIRES_COMPLETE_CARD_PROGRAM_FIELD,
            complete_card_msg="Face-down method requires complete-card program admission",
        )
        value = descriptor[payload_field]
        if not isinstance(value, Mapping):
            raise SemanticNodeError(
                "Face-down method descriptor must be an object"
            )
        try:
            spec = FixedManaMorphSpec.from_dict(value)
        except MorphError as exc:
            raise SemanticNodeError(str(exc)) from exc
        if not isinstance(spec, FixedManaMorphSpec) or spec.method != self.method:
            raise SemanticNodeError("Face-down method descriptor mismatch")
        return spec

    def lower(
        self,
        descriptor: Mapping[str, Any],
        context: object,
    ) -> tuple[FixedManaMorphSpec, ...]:
        del context
        return (self.validate(descriptor),)


class FixedManaMorphRegistry(RuntimeComponentRegistry[object, FixedManaMorphSpec]):
    pass


@lru_cache(maxsize=1)
def default_fixed_mana_morph_registry() -> FixedManaMorphRegistry:
    from .nonmana_morph import FixedNonmanaMorphHandler
    handlers = [FixedManaMorphHandler()]
    for method, rule_references in (
        (
            MEGAMORPH_CAST_METHOD,
            ("116.2b", "702.37", "702.37c", "702.37e", "708"),
        ),
        (
            DISGUISE_CAST_METHOD,
            ("116.2b", "702.168", "702.168a", "702.168b", "708"),
        ),
    ):
        handlers.append(
            FixedManaMorphHandler(
                method=method,
                handler_id=FACE_DOWN_METHOD_HANDLER_IDS[method],
                family=FACE_DOWN_METHOD_CAPABILITY_IDS[method],
                event=FACE_DOWN_METHOD_RUNTIME_EVENTS[method],
                rule_references=rule_references,
                capability_dependencies=(
                    FACE_DOWN_METHOD_CAPABILITY_IDS[method],
                ),
            )
        )
    registry = FixedManaMorphRegistry((*handlers, FixedNonmanaMorphHandler()))
    return registry.freeze_with_capabilities(load_default_capability_registry())


@dataclass(frozen=True, slots=True)
class VariableXMorphHandler:
    """Isolated runtime descriptor contract for variable-{X} face-down costs (CR 702.37f)."""

    method: str = MORPH_CAST_METHOD
    handler_id: str = VARIABLE_X_MORPH_HANDLER_ID
    schema_version: int = 1
    family: str = VARIABLE_X_MORPH_CAPABILITY_ID
    event: str = MORPH_RUNTIME_EVENT
    rule_references: tuple[str, ...] = (
        "107.3a",
        "107.3d",
        "116.2b",
        "702.37",
        "702.37a",
        "702.37c",
        "702.37e",
        "702.37f",
        "708.2",
        "708.4",
        "708.5",
        "708.8",
        "708.9",
    )
    capability_dependencies: tuple[str, ...] = (VARIABLE_X_MORPH_CAPABILITY_ID,)

    def __post_init__(self) -> None:
        if self.method not in FACE_DOWN_CAST_METHODS:
            raise ValueError("Unsupported variable-X face-down runtime method")
        if self.handler_id != VARIABLE_X_FACE_DOWN_METHOD_HANDLER_IDS[self.method]:
            raise ValueError("Variable-X face-down runtime handler ID mismatch")
        if self.event != FACE_DOWN_METHOD_RUNTIME_EVENTS[self.method]:
            raise ValueError("Variable-X face-down runtime event mismatch")
        if self.family != VARIABLE_X_FACE_DOWN_METHOD_CAPABILITY_IDS[self.method]:
            raise ValueError("Variable-X face-down runtime family mismatch")
        if self.capability_dependencies != (
            VARIABLE_X_FACE_DOWN_METHOD_CAPABILITY_IDS[self.method],
        ):
            raise ValueError("Variable-X face-down runtime capability mismatch")

    def validate(self, descriptor: Mapping[str, Any]) -> VariableXFaceDownMethodSpec:
        payload_field = (
            "morph"
            if self.method == MORPH_CAST_METHOD
            else "face_down_method"
        )
        exact_fields(
            descriptor,
            {
                "handler_id",
                "schema_version",
                "event",
                REQUIRES_COMPLETE_CARD_PROGRAM_FIELD,
                payload_field,
            },
            field="variable-X face-down method handler",
        )
        if descriptor["handler_id"] != self.handler_id:
            raise SemanticNodeError("Variable-X face-down method handler ID mismatch")
        if type(descriptor["schema_version"]) is not int or descriptor["schema_version"] != self.schema_version:
            raise SemanticNodeError(
                "Unsupported variable-X face-down method handler schema version"
            )
        if descriptor["event"] != self.event:
            raise SemanticNodeError("Variable-X face-down method handler event mismatch")
        if descriptor[REQUIRES_COMPLETE_CARD_PROGRAM_FIELD] is not True:
            raise SemanticNodeError(
                "Variable-X face-down method requires complete-card program admission"
            )
        value = descriptor[payload_field]
        if not isinstance(value, Mapping):
            raise SemanticNodeError(
                "Variable-X face-down method descriptor must be an object"
            )
        try:
            spec = VariableXFaceDownMethodSpec.from_dict(value)
        except MorphError as exc:
            raise SemanticNodeError(str(exc)) from exc
        if spec.method != self.method:
            raise SemanticNodeError("Variable-X face-down method descriptor mismatch")
        return spec

    def lower(
        self,
        descriptor: Mapping[str, Any],
        context: object,
    ) -> tuple[VariableXFaceDownMethodSpec, ...]:
        del context
        return (self.validate(descriptor),)


class VariableXMorphRegistry(RuntimeComponentRegistry[object, VariableXFaceDownMethodSpec]):
    pass


@lru_cache(maxsize=1)
def default_variable_x_morph_registry() -> VariableXMorphRegistry:
    """Isolated registry for variable-{X} face-down handlers pending capability registration."""
    handlers = [VariableXMorphHandler()]
    for method, rule_references in (
        (
            MEGAMORPH_CAST_METHOD,
            ("107.3a", "107.3d", "116.2b", "702.37", "702.37c", "702.37e", "702.37f", "708"),
        ),
        (
            DISGUISE_CAST_METHOD,
            ("107.3a", "107.3d", "116.2b", "702.37f", "702.168", "702.168a", "702.168b", "708"),
        ),
    ):
        handlers.append(
            VariableXMorphHandler(
                method=method,
                handler_id=VARIABLE_X_FACE_DOWN_METHOD_HANDLER_IDS[method],
                family=VARIABLE_X_FACE_DOWN_METHOD_CAPABILITY_IDS[method],
                event=FACE_DOWN_METHOD_RUNTIME_EVENTS[method],
                rule_references=rule_references,
                capability_dependencies=(
                    VARIABLE_X_FACE_DOWN_METHOD_CAPABILITY_IDS[method],
                ),
            )
        )
    return VariableXMorphRegistry(handlers).freeze()


__all__ = [
    "default_fixed_mana_morph_registry",
    "default_variable_x_morph_registry",
    "FixedManaMorphHandler",
    "FixedManaMorphRegistry",
    "VariableXMorphHandler",
    "VariableXMorphRegistry",
]
