from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from typing import Any, Mapping

from ..cast_timing import (
    CAST_PERMISSION_EVENT,
    CastTimingPermission,
    CastTimingPermissionError,
    CLASSIC_FLASH_CAPABILITY, CLASSIC_FLASH_HANDLER,
    COMMANDER_TARGET_FLASH_CAPABILITY, COMMANDER_TARGET_FLASH_HANDLER, COMMANDER_TARGET_FLASH_SCOPE,
)
from ..rules.capabilities import load_default_capability_registry
from ..continuous_conditions import FixedPublicStateConditionSpec
from ..declare_attack_cast_model import DeclareAttackCastSpec
from .component_registry import RuntimeComponentRegistry, exact_fields
from .context import SemanticNodeError


FLASH_CAST_PERMISSION_HANDLER_ID = "ability.static.flash.v1"


@dataclass(frozen=True, slots=True)
class FlashCastPermissionHandler:
    handler_id: str = FLASH_CAST_PERMISSION_HANDLER_ID
    schema_version: int = 1
    family: str = "ability.static.flash"
    event: str = CAST_PERMISSION_EVENT
    rule_references: tuple[str, ...] = (
        "117.1a",
        "304.5",
        "307.5",
        "702.8",
        "702.8a",
        "702.8b",
    )
    capability_dependencies: tuple[str, ...] = (
        "timing.cast.printed_flash",
    )
    permission_scope: str = "this_face"

    def validate(
        self, descriptor: Mapping[str, Any]
    ) -> CastTimingPermission:
        exact_fields(
            descriptor,
            {"handler_id", "schema_version", "event", "permission"},
            field="Flash cast-permission handler",
        )
        if descriptor["handler_id"] != self.handler_id:
            raise SemanticNodeError("Flash cast-permission handler ID mismatch")
        if (
            type(descriptor["schema_version"]) is not int
            or descriptor["schema_version"] != self.schema_version
        ):
            raise SemanticNodeError(
                "Unsupported Flash cast-permission handler schema version"
            )
        if descriptor["event"] != self.event:
            raise SemanticNodeError(
                f"Flash cast-permission handler must use {self.event}"
            )
        permission = descriptor["permission"]
        if not isinstance(permission, Mapping):
            raise SemanticNodeError(
                "Flash cast-permission value must be an object"
            )
        try:
            timing = CastTimingPermission.from_dict(permission)
        except CastTimingPermissionError as exc:
            raise SemanticNodeError(str(exc)) from exc
        if timing.scope != self.permission_scope:
            raise SemanticNodeError("Cast permission uses an unexpected scope")
        return timing

    def lower(
        self,
        descriptor: Mapping[str, Any],
        context: object,
    ) -> tuple[CastTimingPermission, ...]:
        del context
        return (self.validate(descriptor),)


@dataclass(frozen=True,slots=True)
class ClassicFlashPermissionHandler(FlashCastPermissionHandler):
    handler_id: str=CLASSIC_FLASH_HANDLER
    family: str='permission.cast.classic_flash_cleanup'
    rule_references: tuple[str,...]=('117.1a','601.2','603.7g','514.3a','609.4')
    capability_dependencies: tuple[str,...]=(CLASSIC_FLASH_CAPABILITY,)


@dataclass(frozen=True, slots=True)
class CommanderTargetFlashPermissionHandler(FlashCastPermissionHandler):
    handler_id: str = COMMANDER_TARGET_FLASH_HANDLER
    family: str = COMMANDER_TARGET_FLASH_CAPABILITY
    rule_references: tuple[str, ...] = ("601.2c", "601.2e", "609.4", "702.8a", "903.3")
    capability_dependencies: tuple[str, ...] = (COMMANDER_TARGET_FLASH_CAPABILITY,)
    permission_scope: str = COMMANDER_TARGET_FLASH_SCOPE


class CastPermissionRegistry(
    RuntimeComponentRegistry[object, CastTimingPermission | FixedPublicStateConditionSpec | DeclareAttackCastSpec]
):
    pass


@lru_cache(maxsize=1)
def default_cast_permission_registry() -> CastPermissionRegistry:
    from .conditional_flash import ConditionalFlashPermissionHandler
    from .self_cast_restrictions import SelfCastRestrictionHandler
    from .declare_attack_cast import DeclareAttackCastRestrictionHandler
    from .surcharge_flash import ManaSurchargeFlashPermissionHandler
    registry = CastPermissionRegistry((FlashCastPermissionHandler(),ConditionalFlashPermissionHandler(),
        SelfCastRestrictionHandler(), DeclareAttackCastRestrictionHandler(), ClassicFlashPermissionHandler(),
        ManaSurchargeFlashPermissionHandler(), CommanderTargetFlashPermissionHandler()))
    capabilities = load_default_capability_registry()
    from ..rules.tap_creatures_flash_cost import TAP_FLASH_CAPABILITY, TapPermanentsFlashPermissionHandler
    if capabilities.capability(TAP_FLASH_CAPABILITY) is not None:
        registry.register(TapPermanentsFlashPermissionHandler())
    return registry.freeze_with_capabilities(capabilities)


__all__ = [
    "FLASH_CAST_PERMISSION_HANDLER_ID",
    "CastPermissionRegistry",
    "FlashCastPermissionHandler",
    "default_cast_permission_registry",
]
