"""Neutral compiler template composing source untap with chosen-color protection."""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from typing import Any

from . import regex_working_set as re
from .effect_template_result import CompiledEffectTemplate
from .source_protection_choices import (
    CAPABILITY as SOURCE_PROTECTION_CHOICE_CAPABILITY,
    MECHANIC as SOURCE_PROTECTION_CHOICE_MECHANIC,
    source_protection_choice_template,
)
from ..replacement.immutable import FrozenMap, thaw_value
from ..rules.source_references import SourceReferenceSpec

TEMPLATE = "untap-source-protection-choice-v1"
TRIGGER_TEMPLATE = "noncreature-cast-untap-source-protection-choice-v1"
UNTAP_CAPABILITY = "permanent.untap.effect"
PROTECTION_CAPABILITY = "protection.typed.debt"
CHARACTERISTICS_CAPABILITY = "continuous.resolution.fixed_characteristics_until_end_of_turn"
MECHANIC = SOURCE_PROTECTION_CHOICE_MECHANIC
CAPABILITY = SOURCE_PROTECTION_CHOICE_CAPABILITY

NONCREATURE_CAST_EVENT = "spell.cast"
NONCREATURE_CAST_VARIANT = "noncreature"
NONCREATURE_CAST_CONDITION: dict[str, Any] = {
    "all": [
        {"field": "controller", "op": "eq", "value": "$source.controller"},
        {"not": {"field": "types", "op": "contains_any", "value": ["creature"]}},
    ]
}

_SOURCE_UNTAP_EFFECT: dict[str, str] = {"op": "untap", "card": "$source.zone_object"}
_PROTECTION_CLAUSE = "this creature gains protection from the color of your choice until end of turn."
_BODY_MECHANICS: tuple[str, ...] = (
    "tap-and-untap",
    MECHANIC,
    "protection",
    "cr-611-continuous-effects",
)
_TRIGGER_MECHANICS: tuple[str, ...] = (
    "cr-603-handling-triggered-abilities",
    "fixed-typed-event-effect-trigger",
    "trigger-event-normalized-spell-cast",
    *_BODY_MECHANICS,
)
_EFFECT_CAPABILITIES: tuple[str, ...] = tuple(
    sorted((CHARACTERISTICS_CAPABILITY, CAPABILITY, UNTAP_CAPABILITY, PROTECTION_CAPABILITY))
)
_TRIGGER_CAPABILITIES: tuple[str, ...] = tuple(
    sorted(
        (
            *_EFFECT_CAPABILITIES,
            "trigger.effect.fixed_event",
            "trigger.event.normalized_spell_cast",
            "trigger.placement.apnap",
        )
    )
)


def _normalize(text: str) -> str:
    return " ".join(text.strip().replace("\u2019", "'").split())


def _subject_pattern(source_name: str) -> str:
    if source_name:
        return rf"(?:this creature|{SourceReferenceSpec(source_name).regex_pattern})"
    return r"this creature"


def _protection_choice_effect(source_name: str) -> Mapping[str, Any] | None:
    compiled = source_protection_choice_template(
        _PROTECTION_CLAUSE,
        source_is_permanent=True,
        source_card_types=("Creature",),
        source_name=source_name,
    )
    if compiled is None:
        return None
    _, protection_effects, schema, _ = compiled
    if schema is not None or len(protection_effects) != 1:
        return None
    return protection_effects[0]


def untap_source_protection_choice_template(
    text: str,
    *,
    source_is_permanent: bool | None = None,
    source_card_types: Sequence[str] = (),
    source_name: str = "",
) -> CompiledEffectTemplate | None:
    """Compile 'Untap this creature. It gains protection from the color of your choice until end of turn.'

    Composes the canonical source untap effect with ``source_protection_choice_template``
    without introducing any new capability IDs. Fails closed on non-creature or
    non-permanent sources, altered targets, optional wording, non-color qualities,
    altered durations, or trailing clauses.
    """
    if type(text) is not str:
        return None
    if source_is_permanent is not True or "creature" not in {
        str(value).casefold() for value in source_card_types
    }:
        return None
    material = _normalize(text)
    if not material:
        return None
    subject = _subject_pattern(source_name)
    match = re.fullmatch(
        rf"untap {subject}\. (?:it|{subject}) gains protection from the color of your choice until end of turn\.",
        material,
        re.IGNORECASE,
    )
    if match is None:
        return None
    choice = _protection_choice_effect(source_name)
    if choice is None:
        return None
    return TEMPLATE, (dict(_SOURCE_UNTAP_EFFECT), choice), None, _BODY_MECHANICS


def noncreature_cast_untap_protection_choice_template(
    text: str,
    *,
    source_is_permanent: bool | None = True,
    source_card_types: Sequence[str] = ("Creature",),
    source_name: str = "",
) -> CompiledEffectTemplate | None:
    """Compile 'Whenever you cast a noncreature spell, untap this creature.
    It gains protection from the color of your choice until end of turn.'"""
    if type(text) is not str:
        return None
    material = _normalize(text)
    if not material:
        return None
    match = re.fullmatch(
        r"whenever you cast a noncreature spell, (?P<body>.+)",
        material,
        re.IGNORECASE,
    )
    if match is None:
        return None
    body_compiled = untap_source_protection_choice_template(
        match.group("body"),
        source_is_permanent=source_is_permanent,
        source_card_types=source_card_types,
        source_name=source_name,
    )
    if body_compiled is None:
        return None
    _, effects, target_schema, _ = body_compiled
    return TRIGGER_TEMPLATE, effects, target_schema, _TRIGGER_MECHANICS


def noncreature_cast_untap_protection_choice_result(
    binding: Any,
    body: str,
    *,
    source_name: str = "",
) -> tuple[CompiledEffectTemplate, bool] | None:
    """Adapter matching ``bound_trigger_result_templates``'s ``(compiled, requires_fragment)`` contract."""
    if binding is None or type(body) is not str:
        return None
    event = getattr(binding, "event", None)
    event_value = getattr(event, "value", None)
    if (
        (event_value, getattr(binding, "active_zone", None), getattr(binding, "variant", None))
        != (NONCREATURE_CAST_EVENT, "battlefield", NONCREATURE_CAST_VARIANT)
        or getattr(binding, "body", None) != body
        or not isinstance(getattr(binding, "event_condition", None), Mapping)
        or FrozenMap(binding.event_condition) != FrozenMap(NONCREATURE_CAST_CONDITION)
    ):
        return None
    compiled = untap_source_protection_choice_template(
        body,
        source_is_permanent=True,
        source_card_types=("Creature",),
        source_name=source_name,
    )
    if compiled is None:
        return None
    return compiled, False


def untap_source_protection_choice_capabilities(
    *,
    effects: Sequence[Mapping[str, Any]],
    target_schema: Mapping[str, Any] | None,
    mechanic_ids: Iterable[str],
) -> tuple[str, ...]:
    """Validate the composed 2-effect (untap + source protection choice) shape.

    Reuses ``source_protection_choice_capabilities`` on the second effect and
    adds only ``permanent.untap.effect`` (0 new capability IDs).
    """
    from ..rules.source_protection_choice_shapes import source_protection_choice_capabilities

    mechanics = set(mechanic_ids)
    if (
        target_schema is not None
        or len(effects) != 2
        or "tap-and-untap" not in mechanics
        or not isinstance(effects[0], Mapping)
        or thaw_value(effects[0]) != _SOURCE_UNTAP_EFFECT
    ):
        return ()
    protection_deps = source_protection_choice_capabilities(
        effects=(effects[1],),
        target_schema=None,
        mechanic_ids=mechanics,
    )
    if not protection_deps:
        return ()
    return tuple(sorted({*protection_deps, UNTAP_CAPABILITY}))


def is_untap_source_protection_choice_effects(
    effects: Sequence[Mapping[str, Any]],
    *,
    target_schema: Mapping[str, Any] | None = None,
    mechanic_ids: Iterable[str] = _BODY_MECHANICS,
) -> bool:
    """Return True iff ``effects`` is the exact closed 2-effect untap + protection choice shape."""
    return bool(
        untap_source_protection_choice_capabilities(
            effects=effects,
            target_schema=target_schema,
            mechanic_ids=mechanic_ids,
        )
    )


def noncreature_cast_untap_protection_choice_node(
    *,
    node_id: str,
    line: str,
    material_line: str,
    span: Any,
    capability_registry: Any,
    capability_profile: str,
    residuals: list[Any],
    source_is_permanent: bool | None = True,
    source_card_types: Sequence[str] = ("Creature",),
    source_name: str = "",
):
    """Lower a noncreature-cast untap + chosen-color protection trigger node."""
    from .gated_node import build_gated_triggered_node

    compiled = noncreature_cast_untap_protection_choice_template(
        material_line,
        source_is_permanent=source_is_permanent,
        source_card_types=source_card_types,
        source_name=source_name,
    )
    if compiled is None:
        return None
    template_id, effects, _, mechanics = compiled
    return build_gated_triggered_node(
        node_id=node_id,
        line=line,
        span=span,
        dependencies=_TRIGGER_CAPABILITIES,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        residuals=residuals,
        event=NONCREATURE_CAST_EVENT,
        reason=(
            "Noncreature-cast untap with chosen-color protection requires "
            "normalized spell cast trigger, source untap, and source protection choice"
        ),
        template_id=template_id,
        event_condition=dict(NONCREATURE_CAST_CONDITION),
        effects=effects,
        mechanics=mechanics,
    )


__all__ = [
    "CAPABILITY",
    "CHARACTERISTICS_CAPABILITY",
    "MECHANIC",
    "NONCREATURE_CAST_CONDITION",
    "NONCREATURE_CAST_EVENT",
    "NONCREATURE_CAST_VARIANT",
    "PROTECTION_CAPABILITY",
    "TEMPLATE",
    "TRIGGER_TEMPLATE",
    "UNTAP_CAPABILITY",
    "is_untap_source_protection_choice_effects",
    "noncreature_cast_untap_protection_choice_node",
    "noncreature_cast_untap_protection_choice_result",
    "noncreature_cast_untap_protection_choice_template",
    "untap_source_protection_choice_capabilities",
    "untap_source_protection_choice_template",
]
