"""Lower closed cast-copy or own-resolution suspension results."""

from ..event_spell_copy_model import EVENT_SPELL_COPY_MECHANIC
from ..rules.cast_spell_suspend import MECHANIC, TEMPLATE, cast_copy_then_suspend_effects, second_controller_cast_condition
from .oracle_source_text import without_parenthetical_reminder


_BODY = (
    "copy it, then exile the spell you cast with four time counters on it. "
    "if it doesn't have suspend, it gains suspend."
)


def draw_then_self_suspend_template(text, *, source_name):
    from ..native_rules import native
    from ..rules.cast_spell_suspend import SELF_SUSPEND_MECHANIC, SELF_SUSPEND_TEMPLATE, draw_then_self_suspend_effects
    from ..rules.source_references import SourceReferenceSpec

    source = native.ZoneTransitionModel.draw_then_suspend_source(text)
    if source is None or not SourceReferenceSpec(source_name).matches(source):
        return None
    return SELF_SUSPEND_TEMPLATE, draw_then_self_suspend_effects(), None, (
        SELF_SUSPEND_MECHANIC, "cr-121-drawing-a-card",
    )


def cast_spell_suspend_template(binding, text):
    material = " ".join(without_parenthetical_reminder(text).split()).casefold().replace("’", "'")
    if (binding.event.value != "spell.cast" or binding.event_condition != second_controller_cast_condition()
            or material != _BODY):
        return None
    return (TEMPLATE, cast_copy_then_suspend_effects(), None, (EVENT_SPELL_COPY_MECHANIC, MECHANIC)), False
