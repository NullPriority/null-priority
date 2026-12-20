from __future__ import annotations

"""Public template models and native destruction compiler adapters."""

from dataclasses import dataclass
from typing import Any, Mapping

from ..affected_permanents import AffectedPermanentSetSpec
from ..native_rules import native
from ..rules.aura_attachment_targets import AuraAttachmentTargetSpec
from ..rules.destruction_result_model import ChosenCreatureTypeDestruction
from ..rules.qualified_destruction import RelativePowerDestructionSetSpec
from .attached_destruction_sets import AttachedDestructionEffectTemplate
from .direct_target import DirectPermanentTargetSpec, DirectTargetEffectTemplate
from .effect_template_result import EffectTemplate


_compiler = native.DestructionCompiler


@dataclass(frozen=True, slots=True)
class TargetedDestructionEffectTemplate(DirectTargetEffectTemplate):
    """Closed lowering for one mandatory direct-target destruction."""

    target_spec: DirectPermanentTargetSpec | AuraAttachmentTargetSpec
    regeneration_prohibited: bool = False
    controller_owns_target: bool = False

    def __post_init__(self) -> None:
        _compiler.validate_template(self, False)

    @property
    def template_id(self) -> str:
        return _compiler.template_field(self, "id", False)

    @property
    def effects(self) -> tuple[Mapping[str, Any], ...]:
        return _compiler.template_field(self, "effects", False)

    @property
    def target_schema(self) -> Mapping[str, Any]:
        return _compiler.template_field(self, "target", False)

    @property
    def mechanics(self) -> tuple[str, ...]:
        return _compiler.template_field(self, "mechanics", False)


@dataclass(frozen=True, slots=True)
class MassDestructionEffectTemplate(EffectTemplate[Mapping[str, Any] | None]):
    """Closed lowering for one simultaneous fixed battlefield set."""

    spec: AffectedPermanentSetSpec
    target_schema: Mapping[str, Any] | None = None
    regeneration_prohibited: bool = False

    def __post_init__(self) -> None:
        _compiler.validate_template(self, True)

    @property
    def template_id(self) -> str:
        return _compiler.template_field(self, "id", True)

    @property
    def effects(self) -> tuple[Mapping[str, Any], ...]:
        return _compiler.template_field(self, "effects", True)

    @property
    def mechanics(self) -> tuple[str, ...]:
        return _compiler.template_field(self, "mechanics", True)


@dataclass(frozen=True, slots=True)
class ChosenCreatureTypeDestructionTemplate:
    scope: ChosenCreatureTypeDestruction

    def compiled(self):
        return _compiler.folded_template(self, "choose")


@dataclass(frozen=True, slots=True)
class RelativePowerDestructionEffectTemplate:
    spec: RelativePowerDestructionSetSpec

    def compiled(self):
        return _compiler.folded_template(self, "relative")


@dataclass(frozen=True, slots=True)
class SameNameAnchoredDestructionEffectTemplate:
    permanent_type: str | None = None

    def compiled(self):
        return _compiler.folded_template(self, "same_name")


def fixed_affected_permanent_query(subject: str, *, singular: bool = False):
    return _compiler.fixed_query(subject, singular)


def _split_regeneration_prohibition(text: str) -> tuple[str, str | None]:
    return _compiler.split_regeneration_prohibition(text)


def _singular_set_subject(subject: str) -> str | None:
    return _compiler.singular_set_subject(subject)


def mass_destruction_effect_template(text: str) -> MassDestructionEffectTemplate | AttachedDestructionEffectTemplate | None:
    return _compiler.mass_template(text)


def targeted_destruction_effect_template(text: str) -> TargetedDestructionEffectTemplate | None:
    return _compiler.targeted_template(text)


def destruction_effect_template(text: str, *, source_name: str | None = None):
    if " ".join(text.casefold().split()) == "choose a creature at random, then destroy the rest.":
        from ..rules.random_survivor import random_set
        return MassDestructionEffectTemplate(random_set())
    if source_name:
        import re
        from ..object_predicate import ObjectQuerySpec
        from ..rules.source_references import SourceReferenceSpec

        normalized = " ".join(text.split())
        matched = re.fullmatch(
            r"Destroy all creatures except for (?P<source>.+?)\.(?P<noregen> Those creatures can['’]t be regenerated\.)?",
            normalized,
            re.IGNORECASE,
        )
        if matched is not None and SourceReferenceSpec(source_name).matches(matched["source"]):
            return MassDestructionEffectTemplate(
                AffectedPermanentSetSpec(
                    query=ObjectQuerySpec(zones=("battlefield",), types_all=("creature",)),
                    exclude_source=True,
                ),
                regeneration_prohibited=matched["noregen"] is not None,
            )
    return _compiler.template(text)


__all__ = [
    "fixed_affected_permanent_query",
    "MassDestructionEffectTemplate",
    "TargetedDestructionEffectTemplate",
    "mass_destruction_effect_template",
    "targeted_destruction_effect_template",
]
