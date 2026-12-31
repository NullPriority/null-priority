"""Neutral compiler template for cast-entry cycling graveyard batch return."""

from __future__ import annotations

from ..replacement.immutable import thaw_value
from ..rules.cycling_gy_batch_return import (
    MECHANIC,
    TEMPLATE,
    cycling_gy_batch_return_effect,
    cycling_gy_batch_return_target_schema,
)
from ..source_entry_cast_information import (
    SOURCE_ENTRY_CAST_MECHANIC,
    source_entry_cast_condition,
    validate_source_entry_cast_condition,
)
from . import regex_working_set as re
from .effect_template_result import CompiledEffectTemplate


_REMINDER_TEXT_RE = re.compile(r"\([^)]*\)")
_CYCLING_COST_TAIL = r"(?:\s*(?:\u2014|-)\s*\S|\s+\{)"
_CYCLING_LINE_RE = re.compile(
    rf"^(?:(?:[a-z]+\s+)*[a-z]+)?cycling(?:{_CYCLING_COST_TAIL}|$)",
    re.IGNORECASE,
)
_CYCLING_LIST_ITEM_RE = re.compile(
    rf"^(?:(?:[a-z]+\s+)*[a-z]+)?cycling{_CYCLING_COST_TAIL}",
    re.IGNORECASE,
)


def oracle_text_has_cycling_ability(oracle_text: str) -> bool:
    """Return True iff ``oracle_text`` grants a cycling/typecycling keyword ability.

    Compiler-time helper that avoids false positives from cards whose rules text merely
    mentions cycling (e.g., cost reductions, triggers on cycling, or graveyard-return clauses).
    """
    if not isinstance(oracle_text, str) or not oracle_text:
        return False
    cleaned = _REMINDER_TEXT_RE.sub(" ", oracle_text)
    for line in cleaned.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        if _CYCLING_LINE_RE.match(stripped):
            return True
        if "," in stripped:
            for part in stripped.split(","):
                if _CYCLING_LIST_ITEM_RE.match(part.strip()):
                    return True
    return False


_BODY_TEXT = (
    r"return any number of target permanent cards with cycling abilities "
    r"from your graveyard to the battlefield\.?"
)
_BODY_PATTERN = re.compile(_BODY_TEXT, re.IGNORECASE)
_GUARDED_PATTERN = re.compile(rf"if you cast it, {_BODY_TEXT}", re.IGNORECASE)
_FULL_PATTERN = re.compile(
    rf"when this creature enters, if you cast it, {_BODY_TEXT}",
    re.IGNORECASE,
)


def _normalize(text: str) -> str:
    return " ".join(text.strip().replace("\u2019", "'").split())


def _is_plain_source_entry_cast_condition(condition) -> bool:
    if condition is None:
        return False
    try:
        validate_source_entry_cast_condition(condition)
    except (TypeError, ValueError):
        return False
    return thaw_value(condition) == source_entry_cast_condition()


def _compiled() -> CompiledEffectTemplate:
    return (
        TEMPLATE,
        (cycling_gy_batch_return_effect(controller="$controller", require_cast=True),),
        cycling_gy_batch_return_target_schema(),
        (
            "cr-115-targets",
            "cr-400-zones",
            "cr-603-handling-triggered-abilities",
            "cr-608-resolving-spells-and-abilities",
            "cr-702-29-cycling",
            SOURCE_ENTRY_CAST_MECHANIC,
            MECHANIC,
        ),
    )


def cycling_gy_batch_return_body_template(
    text: str,
    *,
    condition=None,
    source_is_permanent: bool | None = None,
) -> CompiledEffectTemplate | None:
    """Compile the post-guard body when paired with the exact plain ``if you cast it`` condition.

    Also accepts the body with the inline ``if you cast it, `` prefix when ``condition`` is None.
    Strictly fails closed on non-permanent or unknown sources, restricted cast origins/colors,
    non-cycling/non-permanent/opponent/hand wordings, bounded target counts, or extra clauses.
    """
    if type(text) is not str or source_is_permanent is not True:
        return None
    normalized = _normalize(text)
    if not normalized:
        return None
    if condition is None:
        if _GUARDED_PATTERN.fullmatch(normalized) is None:
            return None
        return _compiled()
    if not _is_plain_source_entry_cast_condition(condition):
        return None
    if _BODY_PATTERN.fullmatch(normalized) is None:
        return None
    return _compiled()


def cycling_gy_batch_return_template(
    text: str,
    *,
    source_is_permanent: bool | None = None,
) -> CompiledEffectTemplate | None:
    """Compile 'When this creature enters, if you cast it, return any number of target
    permanent cards with cycling abilities from your graveyard to the battlefield.'

    Strictly fails closed on non-permanent or unknown sources and any altered wording.
    """
    if type(text) is not str or source_is_permanent is not True:
        return None
    normalized = _normalize(text)
    if not normalized or _FULL_PATTERN.fullmatch(normalized) is None:
        return None
    return _compiled()


def cycling_gy_batch_return_trigger_template(
    binding,
    body: str,
) -> CompiledEffectTemplate | None:
    """Compile a battlefield self-entry cast trigger whose body matches this closed template."""
    if (binding.event.value, binding.active_zone) != ("permanent.enter.self", "battlefield"):
        return None
    condition = getattr(binding, "event_condition", None)
    return cycling_gy_batch_return_body_template(
        body,
        condition=condition,
        source_is_permanent=True,
    )


__all__ = [
    "cycling_gy_batch_return_body_template",
    "cycling_gy_batch_return_template",
    "cycling_gy_batch_return_trigger_template",
    "oracle_text_has_cycling_ability",
]
