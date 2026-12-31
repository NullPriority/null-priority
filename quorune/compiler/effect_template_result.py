from __future__ import annotations

"""The common result of a closed compiler production."""

from dataclasses import dataclass
from typing import Any, Generic, Mapping, TypeVar


CompiledEffectTemplate = tuple[
    str | None,
    tuple[Mapping[str, Any], ...],
    Mapping[str, Any] | None,
    tuple[str, ...],
]

TargetSchema = TypeVar("TargetSchema", bound=Mapping[str, Any] | None)


class EffectTemplate(Generic[TargetSchema]):
    """Assemble the result supplied by a leaf production."""

    __slots__ = ()

    template_id: str
    effects: tuple[Mapping[str, Any], ...]
    target_schema: TargetSchema
    mechanics: tuple[str, ...]

    def compiled(self) -> tuple[
        str,
        tuple[Mapping[str, Any], ...],
        TargetSchema,
        tuple[str, ...],
    ]:
        return self.template_id, self.effects, self.target_schema, self.mechanics


@dataclass(frozen=True, slots=True)
class SingleEffectTemplate(EffectTemplate[Mapping[str, Any] | None]):
    """Frozen single-effect template delegating compiled() to EffectTemplate."""

    template_id: str
    effect: Mapping[str, Any]
    target_schema: Mapping[str, Any] | None = None
    mechanic_ids: tuple[str, ...] = ()

    @property
    def effects(self) -> tuple[Mapping[str, Any], ...]:
        return (self.effect,)

    @property
    def mechanics(self) -> tuple[str, ...]:
        return self.mechanic_ids
