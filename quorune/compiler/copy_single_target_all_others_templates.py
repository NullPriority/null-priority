"""Neutral compiler template for copying a single-target stack item for all other legal targets."""

from __future__ import annotations

from ..rules.copy_single_target_all_others import (
    MECHANIC,
    TEMPLATE,
    effect_spec,
    target_schema,
)
from . import regex_working_set as re
from .effect_template_result import CompiledEffectTemplate


_BODY_PATTERN = re.compile(
    r"choose target spell or ability that targets only a single permanent or player\. "
    r"copy that spell or ability for each other permanent or player the spell or ability could target\. "
    r"each copy targets a different one of those permanents and players\.?",
    re.IGNORECASE,
)


def _normalize(text: str) -> str:
    return " ".join(text.strip().replace("\u2019", "'").split())


def copy_single_target_all_others_template(
    text: str,
    *,
    source_is_permanent: bool | None = None,
) -> CompiledEffectTemplate | None:
    """Compile the closed copy-single-target-all-others effect body.

    Matches:
      "choose target spell or ability that targets only a single permanent or player.
       Copy that spell or ability for each other permanent or player the spell or ability could target.
       Each copy targets a different one of those permanents and players."

    Fails closed when ``source_is_permanent`` is not True or on any altered wording
    (missing "or ability", creature instead of permanent, optional "you may", missing
    "other", extra trailing clauses, etc.).
    """
    if type(text) is not str:
        return None
    if source_is_permanent is not True:
        return None
    normalized = _normalize(text)
    if not normalized or _BODY_PATTERN.fullmatch(normalized) is None:
        return None
    return (
        TEMPLATE,
        (effect_spec(stack_ref="$target.0", controller="$controller"),),
        target_schema(),
        (
            "cr-115-targets",
            "cr-707-copying-objects",
            MECHANIC,
        ),
    )


def copy_single_target_all_others_entry_template(
    text: str,
    *,
    source_is_permanent: bool | None = None,
):
    """Compile the full hand-cast self-entry trigger body, returning ``(*compiled, condition)`` or None.

    Expects ``text`` to be the body after ``When this creature enters, `` (starting
    with ``if you cast it from your hand, ``).
    """
    from ..source_entry_cast_information import (
        SOURCE_ENTRY_CAST_HAND_MECHANIC,
        SOURCE_ENTRY_CAST_MECHANIC,
        source_entry_cast_condition,
    )

    if type(text) is not str or source_is_permanent is not True:
        return None
    normalized = _normalize(text)
    prefix = "if you cast it from your hand, "
    if not normalized.casefold().startswith(prefix):
        return None
    body = normalized[len(prefix):]
    compiled = copy_single_target_all_others_template(body, source_is_permanent=True)
    if compiled is None:
        return None
    template_id, effects, schema, mechanics = compiled
    condition = source_entry_cast_condition(origin="hand")
    return (
        template_id,
        effects,
        schema,
        (*mechanics, SOURCE_ENTRY_CAST_MECHANIC, SOURCE_ENTRY_CAST_HAND_MECHANIC),
        condition,
    )


__all__ = [
    "copy_single_target_all_others_entry_template",
    "copy_single_target_all_others_template",
]
