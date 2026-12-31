"""Neutral compiler template for controlled-planeswalker entry loyalty movement."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from ..replacement.immutable import thaw_value
from ..rules.planeswalker_entry_loyalty_counter import (
    ACTIVE_ZONE,
    CORE_MECHANICS,
    EVENT,
    TEMPLATE,
    VARIANT,
    planeswalker_entry_loyalty_condition,
    planeswalker_entry_loyalty_effect,
)
from ..rules.source_references import SourceReferenceSpec, source_self_permanent_type
from . import regex_working_set as re
from .effect_template_result import CompiledEffectTemplate


_SUBJECT_PATTERN = (
    r"this (?:artifact|creature|enchantment|land|permanent)|"
    r"[A-Z][A-Za-z0-9', -]{0,80}"
)

_FULL_PATTERN = re.compile(
    r"^Whenever a planeswalker you control enters, "
    rf"if (?P<cond_source>{_SUBJECT_PATTERN}) has loyalty counters on it, "
    rf"(?P<body>you may move a loyalty counter from (?P<donor_source>{_SUBJECT_PATTERN}) "
    r"onto that planeswalker\.)$",
    re.IGNORECASE,
)

_BODY_PATTERN = re.compile(
    rf"^you may move a loyalty counter from (?P<donor_source>{_SUBJECT_PATTERN}) "
    r"onto that planeswalker\.$",
    re.IGNORECASE,
)


def _normalize(text: str) -> str:
    return " ".join(text.strip().replace("\u2019", "'").split())


def _is_matching_source_subject(
    subject: str,
    *,
    source_name: str | None = None,
) -> tuple[str, str] | None:
    """Return a canonical identity key for a self-reference subject, or None."""
    cleaned = _normalize(subject)
    if not cleaned:
        return None
    self_type = source_self_permanent_type(cleaned)
    if self_type is not None:
        return ("self_type", self_type.casefold())
    if source_name and SourceReferenceSpec(source_name).matches(cleaned):
        return ("source_name", _normalize(source_name).casefold())
    return None


def _compiled() -> CompiledEffectTemplate:
    return (
        TEMPLATE,
        (planeswalker_entry_loyalty_effect(),),
        None,
        CORE_MECHANICS,
    )


def planeswalker_entry_loyalty_body(
    body: str,
    *,
    source_name: str | None = None,
) -> CompiledEffectTemplate | None:
    """Compile the trigger body iff it optionally moves one loyalty counter onto that planeswalker."""
    if type(body) is not str:
        return None
    normalized = _normalize(body)
    if not normalized or "(" in normalized or ")" in normalized:
        return None
    match = _BODY_PATTERN.fullmatch(normalized)
    if match is None:
        return None
    if _is_matching_source_subject(match["donor_source"], source_name=source_name) is None:
        return None
    return _compiled()


def planeswalker_entry_loyalty_template(
    text: str,
    *,
    source_name: str | None = None,
    source_is_permanent: bool | None = None,
) -> CompiledEffectTemplate | None:
    """Compile the full controlled-planeswalker entry loyalty counter trigger.

    Strictly fails closed on non-permanent sources, 'another' qualifiers,
    non-planeswalker types, non-loyalty counters, missing intervening-if
    clauses, mandatory wording, counts other than one, targeted wording,
    mismatched source subjects, parentheticals, or trailing clauses.
    """
    if type(text) is not str or source_is_permanent is False:
        return None
    normalized = _normalize(text)
    if not normalized or "(" in normalized or ")" in normalized:
        return None
    match = _FULL_PATTERN.fullmatch(normalized)
    if match is None:
        return None
    cond_key = _is_matching_source_subject(match["cond_source"], source_name=source_name)
    donor_key = _is_matching_source_subject(match["donor_source"], source_name=source_name)
    if cond_key is None or donor_key is None or cond_key != donor_key:
        return None
    return _compiled()


def planeswalker_entry_loyalty_binding(
    text: str,
    *,
    source_name: str | None = None,
    source_is_permanent: bool | None = None,
    binding_type: Any,
    event_type: Any,
) -> Any | None:
    """Return a ``FixedPublicEventBindingSpec``-compatible binding for this trigger."""
    if type(text) is not str or source_is_permanent is False:
        return None
    normalized = _normalize(text)
    if not normalized or "(" in normalized or ")" in normalized:
        return None
    match = _FULL_PATTERN.fullmatch(normalized)
    if match is None:
        return None
    cond_key = _is_matching_source_subject(match["cond_source"], source_name=source_name)
    donor_key = _is_matching_source_subject(match["donor_source"], source_name=source_name)
    if cond_key is None or donor_key is None or cond_key != donor_key:
        return None
    return binding_type(
        event=event_type(EVENT),
        variant=VARIANT,
        body=match["body"],
        public_condition=planeswalker_entry_loyalty_condition(),
        public_mechanic=CORE_MECHANICS[2],
        public_template_id=TEMPLATE,
    )


def planeswalker_entry_loyalty_result(
    binding: Any,
    body: str,
    *,
    source_name: str | None = None,
) -> tuple[CompiledEffectTemplate, bool] | None:
    """Adapter matching ``trigger_result_templates.py``'s ``(compiled, requires_current)`` contract."""
    if binding is None or type(body) is not str:
        return None
    event = getattr(binding, "event", None)
    event_value = getattr(event, "value", None)
    if (
        (event_value, getattr(binding, "active_zone", None), getattr(binding, "variant", None))
        != (EVENT, ACTIVE_ZONE, VARIANT)
        or getattr(binding, "body", None) != body
    ):
        return None
    condition = getattr(binding, "event_condition", None)
    if not isinstance(condition, Mapping):
        return None
    try:
        if thaw_value(condition) != planeswalker_entry_loyalty_condition():
            return None
    except (TypeError, ValueError):
        return None
    compiled = planeswalker_entry_loyalty_body(body, source_name=source_name)
    if compiled is None:
        return None
    return compiled, True


__all__ = [
    "planeswalker_entry_loyalty_binding",
    "planeswalker_entry_loyalty_body",
    "planeswalker_entry_loyalty_result",
    "planeswalker_entry_loyalty_template",
]
