"""Descriptor validation for the prospective transform-opponent rule."""

from dataclasses import dataclass
from functools import lru_cache

from ..rules.transform_opponent_designation import CAPABILITY, EVENT, HANDLER, validate_descriptor
from .component_registry import RuntimeComponentRegistry
from .context import SemanticNodeError


@dataclass(frozen=True, slots=True)
class TransformOpponentDesignationHandler:
    handler_id: str = HANDLER
    schema_version: int = 1
    family: str = CAPABILITY
    event: str = EVENT
    rule_references: tuple[str, ...] = ("101.4", "613.7m", "614.1", "701.27a", "701.27f")
    capability_dependencies: tuple[str, ...] = (CAPABILITY,)

    def validate(self, descriptor):
        try:
            return validate_descriptor(descriptor)
        except (TypeError, ValueError, KeyError) as exc:
            raise SemanticNodeError(str(exc)) from exc

    def lower(self, descriptor, context):
        return (self.validate(descriptor),)


@lru_cache(maxsize=1)
def transform_opponent_designation_registry():
    from ..rules.capabilities import load_default_capability_registry

    registry = RuntimeComponentRegistry((TransformOpponentDesignationHandler(),))
    registry.require_registered_capabilities(load_default_capability_registry())
    return registry.freeze()
