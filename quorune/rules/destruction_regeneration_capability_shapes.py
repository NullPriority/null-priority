from __future__ import annotations

"""Published capability resolver signatures for native destruction shapes."""

from ..native_rules import native


OWNED_TARGET_DESTRUCTION_CAPABILITY = "permanent.destroy.owned_target"
_shapes = native.DestructionShapes


def regeneration_covered_mechanics(supplied: set[str]) -> set[str]:
    return _shapes.regeneration_covered_mechanics(supplied)


def owned_target_destruction_runtime_dependencies(program):
    return _shapes.owned_target_destruction_runtime_dependencies(program)


def kicked_entry_destruction_runtime_dependencies(program) -> tuple[str, ...]:
    return _shapes.kicked_entry_destruction_runtime_dependencies(program)


def targeted_destruction_node_capabilities(*, effects, target_schema, mechanic_ids) -> tuple[str, ...]:
    return _shapes.node(effects, target_schema, mechanic_ids, "target")


def self_regeneration_node_capabilities(*, effects, target_schema, mechanic_ids) -> tuple[str, ...]:
    return _shapes.node(effects, target_schema, mechanic_ids, "regenerate")


def mass_destruction_node_capabilities(*, effects, target_schema, mechanic_ids) -> tuple[str, ...]:
    return _shapes.node(effects, target_schema, mechanic_ids, "mass")


__all__ = [
    "mass_destruction_node_capabilities",
    "self_regeneration_node_capabilities",
    "targeted_destruction_node_capabilities",
]
