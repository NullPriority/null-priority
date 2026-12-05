from __future__ import annotations

"""Python resolver signatures for native temporary-interaction admission."""

from ..native_rules import native


_shapes = native.TemporaryInteractionShapes


def chosen_color_target_grants_runtime_dependencies(program):
    return _shapes.marked_result_runtime_dependencies(program, False)


def chosen_card_type_protection_runtime_dependencies(program):
    return _shapes.chosen_card_type_protection_runtime_dependencies(program)


def land_count_sign_runtime_dependencies(program):
    return _shapes.marked_result_runtime_dependencies(program, True)


def temporary_target_interaction_node_capabilities(*, effects, target_schema, mechanic_ids):
    return _shapes.temporary_target_interaction_node_capabilities(effects, target_schema, mechanic_ids)


__all__ = ["temporary_target_interaction_node_capabilities"]
