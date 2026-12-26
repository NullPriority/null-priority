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
    from ..rules.cast_spell_suspend import (
        DESTROY_SELF_SUSPEND_TEMPLATE, SELF_SUSPEND_MECHANIC, SELF_SUSPEND_TEMPLATE,
        destroy_then_self_suspend_shape, draw_then_self_suspend_effects,
    )
    from ..rules.source_references import SourceReferenceSpec

    result = native.ZoneTransitionModel.self_suspend_source(text)
    if result is None:
        return None
    kind, source = result
    if not SourceReferenceSpec(source_name).matches(source):
        return None
    if kind == "opponent_hand_red":
        from ..rules.cast_spell_suspend import hand_mana_suspend_shape

        return "opponent-hand-mana-self-suspend-v1", *hand_mana_suspend_shape()
    if kind == "destroy_opponent_creature":
        effects, target_schema, mechanics = destroy_then_self_suspend_shape()
        return DESTROY_SELF_SUSPEND_TEMPLATE, effects, target_schema, mechanics
    if kind != "draw_two":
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


def external_suspension_template(binding, body):
    """Keep the exile timing and linked grant together on the original trigger."""
    from ..rules.cast_spell_suspend import (
        ATTACK_EXILE_VERSION, CONTROLLER_LIBRARY_EXILE_VERSION, LIBRARY_EXILE_VERSION,
        suspension_result, suspension_trigger,
    )

    if body != binding.body or binding.active_zone != "battlefield":
        return None
    material = " ".join(without_parenthetical_reminder(body).split()).casefold().replace("’", "'")
    controller_scan = (
        "exile cards from the top of your library until you exile a nonland card. "
        "put three time counters on it. if it doesn't have suspend, it gains suspend."
    )
    if binding.variant == "controller_attack_batch" and material == controller_scan:
        version, expected, template = (
            CONTROLLER_LIBRARY_EXILE_VERSION, controller_scan, "attack-exile-then-three-time-suspend-v1",
        )
    elif binding.variant == "controller_attack_batch":
        version, expected, template = (
            ATTACK_EXILE_VERSION,
            "exile target nonland card from your graveyard with two time counters on it. "
            "if it doesn't have suspend, it gains suspend.",
            "attack-exile-with-time-suspend-v1",
        )
    elif binding.variant == "source_enters_or_attacks":
        version, expected, template = (
            LIBRARY_EXILE_VERSION,
            "exile cards from the top of your library until you exile a nonland card. "
            "put two time counters on that card. if it doesn't have suspend, it gains suspend.",
            "enter-or-attack-exile-then-time-suspend-v1",
        )
    else:
        return None
    if material != expected or (binding.event.value, binding.event_condition) != suspension_trigger(version):
        return None
    effect, target = suspension_result(version)
    return (template, (effect,), target, ()), True
