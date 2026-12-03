"""Runtime validation of the current opponent-creature targeting permission."""

from dataclasses import dataclass
from functools import lru_cache

from ..rules.opponent_creature_target_permission import CAPABILITY, EVENT, HANDLER, validate
from .component_registry import RuntimeComponentRegistry
from .context import SemanticNodeError


@dataclass(frozen=True, slots=True)
class OpponentCreatureTargetPermissionHandler:
    handler_id: str = HANDLER
    schema_version: int = 1
    family: str = "rule.target.opponent_creature_permission"
    event: str = EVENT
    rule_references: tuple[str, ...] = ("611.3b", "702.11b", "702.21a")
    capability_dependencies: tuple[str, ...] = (CAPABILITY,)

    def validate(self, raw):
        try:
            return validate(raw)
        except (KeyError, TypeError, ValueError) as exc:
            raise SemanticNodeError(str(exc)) from exc

    def lower(self, raw, context):
        return (self.validate(raw),)


@lru_cache(maxsize=1)
def opponent_creature_target_permission_registry():
    from ..rules.capabilities import load_default_capability_registry

    return RuntimeComponentRegistry((OpponentCreatureTargetPermissionHandler(),)).freeze_with_capabilities(
        load_default_capability_registry()
    )
