from __future__ import annotations

from . import regex_working_set as re
from dataclasses import dataclass
from typing import Any, Mapping

from .direct_target import (
    DirectPermanentTargetSpec,
    DirectTargetEffectTemplate,
    direct_permanent_target_spec,
    direct_target_effect,
)
from ..attachment_references import AttachmentReferenceKind, AttachmentReferenceSpec
from ..rules.public_zone_move_capability_shapes import (
    TRIGGERED_SOURCE_EXILE_MECHANIC, triggered_source_exile_result,
)

_EXILE_MECHANIC = "exile"


def stack_spell_exile_template(text, *, source_is_permanent):
    from ..public_zone_moves import StackSpellExileScope, StackSpellExileSpec

    normalized = text.strip().casefold().removesuffix(".")
    if source_is_permanent and normalized == "exile target spell. it becomes plotted":
        spec = StackSpellExileSpec(StackSpellExileScope.TARGET_PLOT, schema_version=2)
        return "stack-spell-exile-target-plot-v2", (spec.effect(),), spec.target_schema, ("cr-115-targets",)
    if source_is_permanent is not False:
        return None
    scope = {
        "exile any number of target spells": StackSpellExileScope.SELECTED,
        "exile all other spells and counter all abilities": StackSpellExileScope.OTHER_SPELLS_AND_ABILITIES,
    }.get(text.strip().casefold().removesuffix("."))
    if scope is None:
        return None
    spec = StackSpellExileSpec(scope)
    mechanics = ("cr-115-targets",) if spec.target_schema is not None else ("counter",)
    return f"stack-spell-exile-{scope.value}-v1", (spec.effect(),), spec.target_schema, mechanics


def triggered_source_exile_template(binding, body):
    from ..rules.stack_controller_payment_shapes import source_opponent_target_announcement_condition_is_closed

    targeted = (binding.variant == "source_target_announcement" and binding.active_zone == "battlefield"
                and source_opponent_target_announcement_condition_is_closed(binding.public_condition))
    if (binding.variant != "creature_graveyard_owner" and not targeted) or body != binding.body:
        return None
    subject = {"battlefield": "this creature", "graveyard": "this card"}.get(binding.active_zone)
    if subject is None or re.fullmatch(rf"exile {subject}\.?", body, re.IGNORECASE) is None:
        return None
    return ("triggered-source-exile-v1", (triggered_source_exile_result(binding.active_zone),),
            None, (TRIGGERED_SOURCE_EXILE_MECHANIC,))


@dataclass(frozen=True, slots=True)
class AttachedExileEffectTemplate:
    """One non-targeted exile using current or actual-departure information."""

    reference: AttachmentReferenceSpec

    def __post_init__(self):
        expected = AttachmentReferenceSpec(AttachmentReferenceKind.ENCHANTED, 'permanent', schema_version=2)
        if self.reference != expected:
            raise ValueError('Attached exile requires versioned enchanted-creature information')

    def compiled(self):
        return ('exile-source-attachment-v1',
            ({'op': 'exile_permanent', 'card': self.reference.to_dict()},), None, (_EXILE_MECHANIC,))


def attached_exile_effect_template(text, *, source_attachment_relation):
    if (source_attachment_relation is not AttachmentReferenceKind.ENCHANTED
            or re.fullmatch(r'Exile enchanted creature\.', ' '.join(text.split()), re.I) is None):
        return None
    return AttachedExileEffectTemplate(AttachmentReferenceSpec(
        AttachmentReferenceKind.ENCHANTED, 'permanent', schema_version=2))


@dataclass(frozen=True, slots=True)
class TargetedExileEffectTemplate(DirectTargetEffectTemplate):
    """Closed lowering for one mandatory direct battlefield exile."""

    target_spec: DirectPermanentTargetSpec

    def __post_init__(self) -> None:
        if not isinstance(self.target_spec, DirectPermanentTargetSpec):
            raise ValueError("Exile target predicate is unsupported")

    @property
    def template_id(self) -> str:
        return f"exile-target-{self.target_spec.slug}-v2"

    @property
    def effects(self) -> tuple[Mapping[str, Any], ...]:
        return direct_target_effect("exile_permanent", reference_field="card")

    @property
    def target_schema(self) -> Mapping[str, Any]:
        return self.target_spec.to_target_schema()

    @property
    def mechanics(self) -> tuple[str, ...]:
        return (_EXILE_MECHANIC, "cr-115-targets")


def targeted_exile_effect_template(
    text: str,
) -> TargetedExileEffectTemplate | None:
    match = re.fullmatch(
        r"exile (?P<subject>(?:another )?target .+?)\.?",
        text.strip(),
        re.IGNORECASE,
    )
    if match is None:
        return None
    target_spec = direct_permanent_target_spec(match.group("subject"))
    return (
        TargetedExileEffectTemplate(target_spec)
        if target_spec is not None
        else None
    )


__all__ = [
    "AttachedExileEffectTemplate",
    "attached_exile_effect_template",
    "TargetedExileEffectTemplate",
    "targeted_exile_effect_template",
]
