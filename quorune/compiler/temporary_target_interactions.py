from __future__ import annotations

"""Stable host bindings for the native temporary target compiler."""

from dataclasses import dataclass
from typing import Any, Mapping

from ..carddb import CardRecord
from ..native_rules import native
from ..rules.temporary_target_interactions import TEMPORARY_TARGET_INTERACTION_CAPABILITY
from .ir_model import OracleNode, OracleResidual


TEMPORARY_TARGET_INTERACTION_MECHANIC = "temporary-target-interaction"
_compiler = native.TemporaryInteractionCompiler


@dataclass(frozen=True, slots=True)
class TemporaryTargetInteractionTemplate:
    _effects: tuple[Mapping[str, Any], ...]
    _target_schema: Mapping[str, Any]
    _mechanics: tuple[str, ...]

    def __post_init__(self) -> None:
        _compiler.template_post_init(self)

    def compiled(self) -> tuple[str, tuple[Mapping[str, Any], ...], Mapping[str, Any], tuple[str, ...]]:
        return _compiler.template_compiled(self)


def linked_creature_subtype_stats_template(text: str):
    return _compiler.linked_creature_subtype_stats_template(text)


def _fixed_protection_template(text: str) -> TemporaryTargetInteractionTemplate | None:
    return _compiler.fixed_protection_template(text)


def _chosen_color_target_grants_template(text: str) -> TemporaryTargetInteractionTemplate | None:
    return _compiler.chosen_color_target_grants_template(text)


def temporary_target_interaction_effect_template(text: str) -> TemporaryTargetInteractionTemplate | None:
    return _compiler.temporary_target_interaction_effect_template(text)


def restrict_temporary_interaction_context(
    record: CardRecord, face_id: str, nodes: list[OracleNode], residuals: list[OracleResidual],
) -> list[OracleNode]:
    return _compiler.restrict_context(record, face_id, nodes, residuals)


__all__ = [
    "TEMPORARY_TARGET_INTERACTION_CAPABILITY",
    "TEMPORARY_TARGET_INTERACTION_MECHANIC",
    "TemporaryTargetInteractionTemplate",
    "restrict_temporary_interaction_context",
    "temporary_target_interaction_effect_template",
]
