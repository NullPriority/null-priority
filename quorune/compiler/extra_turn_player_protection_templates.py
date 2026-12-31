"""Neutral compiler template for cast-entry extra turn + protection from that opponent.

Compiles the closed trigger body:
"target opponent takes an extra turn after this one. Until your next turn, you
and planeswalkers you control gain protection from that player."

Reuses ``source_entry_cast_condition()`` for the ``if you cast it,`` guard and
``FIXED_EXTRA_TURN_MECHANIC`` for the existing extra-turn scheduling owner.
"""

from __future__ import annotations

from ..rules.extra_turn_player_protection import (
    MECHANIC,
    TEMPLATE,
    extra_turn_player_protection_effects,
    opponent_target_schema,
)
from ..source_entry_cast_information import (
    SOURCE_ENTRY_CAST_MECHANIC,
    source_entry_cast_condition,
)
from . import regex_working_set as re
from .effect_template_result import CompiledEffectTemplate
from .extra_turn_templates import FIXED_EXTRA_TURN_MECHANIC
from .oracle_source_text import without_parenthetical_reminder


_BODY_PATTERN = re.compile(
    r"target opponent takes an extra turn after this one\. "
    r"until your next turn, you and planeswalkers you control gain protection from that player\.",
    re.IGNORECASE,
)


def extra_turn_player_protection_effect_template(
    body: str,
) -> CompiledEffectTemplate | None:
    """Compile the exact opponent extra-turn and protection-from-that-player body.

    Strips parenthetical reminder text before matching. Fails closed on any
    altered target relation, duration, affected permanent set, extra clauses,
    or omitted trailing period.
    """
    if type(body) is not str:
        return None
    normalized = " ".join(without_parenthetical_reminder(body).replace("\u2019", "'").split())
    if not _BODY_PATTERN.fullmatch(normalized):
        return None
    return (
        TEMPLATE,
        extra_turn_player_protection_effects(),
        opponent_target_schema(),
        (
            SOURCE_ENTRY_CAST_MECHANIC,
            FIXED_EXTRA_TURN_MECHANIC,
            MECHANIC,
            "cr-115-targets",
        ),
    )


def cast_entry_extra_turn_player_protection_template(
    body: str,
    *,
    origin: str | None = None,
):
    """Hook helper for ``source_self_effect_templates._entry_cast_guard``.

    Only matches the unrestricted ``if you cast it,`` cast guard (``origin is None``).
    Returns ``(template_id, effects, target_schema, mechanics, condition)`` or ``None``.
    """
    if origin is not None:
        return None
    compiled = extra_turn_player_protection_effect_template(body)
    if compiled is None:
        return None
    template_id, effects, target_schema, mechanics = compiled
    return (template_id, effects, target_schema, mechanics, source_entry_cast_condition())


def extra_turn_player_protection_trigger_template(
    binding: object,
    body: str,
) -> CompiledEffectTemplate | None:
    """Compile a self-entry cast-conditioned battlefield trigger matching this template."""
    event = getattr(binding, "event", None)
    active_zone = getattr(binding, "active_zone", None)
    condition = getattr(binding, "event_condition", None)
    if (
        getattr(event, "value", None) != "permanent.enter.self"
        or active_zone != "battlefield"
        or condition != source_entry_cast_condition()
    ):
        return None
    return extra_turn_player_protection_effect_template(body)


__all__ = [
    "cast_entry_extra_turn_player_protection_template",
    "extra_turn_player_protection_effect_template",
    "extra_turn_player_protection_trigger_template",
]
