from __future__ import annotations

"""Closed Oracle lowering for fixed controller Surveil instructions."""

from dataclasses import dataclass
from . import regex_working_set as re
from typing import Any, Mapping

from .fixed_numbers import FIXED_COUNT_PATTERN, fixed_number


SURVEIL_MECHANIC_ID = "surveil"
SURVEIL_CAPABILITY_ID = "library.surveil.fixed_controller"


@dataclass(frozen=True, slots=True)
class FixedSurveilEffectTemplate:
    count: int

    def compiled(
        self,
    ) -> tuple[
        str,
        tuple[Mapping[str, Any], ...],
        None,
        tuple[str, ...],
    ]:
        return (
            "surveil-fixed-controller-v1",
            (
                {
                    "op": "surveil",
                    "player": "$controller",
                    "count": self.count,
                },
            ),
            None,
            (SURVEIL_MECHANIC_ID,),
        )


def fixed_surveil_effect_template(
    text: str,
) -> FixedSurveilEffectTemplate | None:
    """Lower one mandatory positive fixed-count controller Surveil."""

    match = re.fullmatch(
        rf"surveil (?P<count>{FIXED_COUNT_PATTERN})\.?",
        " ".join(text.strip().split()),
        re.IGNORECASE,
    )
    if match is None:
        return None
    count = fixed_number(match.group("count"))
    return FixedSurveilEffectTemplate(count=count) if count > 0 else None


@dataclass(frozen=True, slots=True)
class SurveilVariantEffectTemplate:
    """Isolated template for optional or targeted fixed-count Surveil variants."""

    template_id: str
    effect: Mapping[str, Any]
    target_schema: Mapping[str, Any] | None = None
    mechanic_ids: tuple[str, ...] = (SURVEIL_MECHANIC_ID,)

    def compiled(
        self,
    ) -> tuple[
        str,
        tuple[Mapping[str, Any], ...],
        Mapping[str, Any] | None,
        tuple[str, ...],
    ]:
        return (self.template_id, (self.effect,), self.target_schema, self.mechanic_ids)


def optional_surveil_effect_template(
    text: str,
) -> SurveilVariantEffectTemplate | None:
    """Lower 'You may surveil N.' as an isolated optional controller Surveil variant."""
    match = re.fullmatch(
        rf"you may surveil (?P<count>{FIXED_COUNT_PATTERN})\.?",
        " ".join(text.strip().split()),
        re.IGNORECASE,
    )
    if match is None:
        return None
    count = fixed_number(match.group("count"))
    if count <= 0:
        return None
    return SurveilVariantEffectTemplate(
        template_id="surveil-optional-fixed-controller-v1",
        effect={"op": "surveil", "player": "$controller", "count": count, "optional": True},
        target_schema=None,
        mechanic_ids=(SURVEIL_MECHANIC_ID,),
    )


def targeted_surveil_effect_template(
    text: str,
) -> SurveilVariantEffectTemplate | None:
    """Lower 'Target player/opponent surveils N.' as an isolated targeted Surveil variant."""
    match = re.fullmatch(
        rf"target (?P<relation>player|opponent) surveils (?P<count>{FIXED_COUNT_PATTERN})\.?",
        " ".join(text.strip().split()),
        re.IGNORECASE,
    )
    if match is None:
        return None
    count = fixed_number(match.group("count"))
    if count <= 0:
        return None
    relation = match.group("relation").casefold()
    schema: dict[str, Any] = {
        "zones": ["player"],
        "categories": ["player"],
        "count": 1,
    }
    if relation == "opponent":
        schema["player_relation"] = "opponent"
    return SurveilVariantEffectTemplate(
        template_id=f"surveil-fixed-target-{relation}-v1",
        effect={"op": "surveil", "player": "$target.0", "count": count},
        target_schema=schema,
        mechanic_ids=(SURVEIL_MECHANIC_ID, "cr-115-targets"),
    )


__all__ = [
    "fixed_surveil_effect_template",
    "FixedSurveilEffectTemplate",
    "optional_surveil_effect_template",
    "SURVEIL_CAPABILITY_ID",
    "SURVEIL_MECHANIC_ID",
    "SurveilVariantEffectTemplate",
    "targeted_surveil_effect_template",
]
