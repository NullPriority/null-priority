"""Exact public activation occurrence and optional paid copy result."""

from . import regex_working_set as re
from ..native_rules import native
from .fixed_public_event_trigger_bindings import _spec
from ..rules.nonmana_activation_copy_model import ABILITY_ACTIVATION_COPY_CAPABILITY, ABILITY_ACTIVATION_COPY_EVENT
from ..fixed_effect_payment import FIXED_EFFECT_PAYMENT_MECHANIC
from ..rules.nonmana_activation_copy import (
    ATTACHED_ACTIVATION_COPY_CAPABILITY, ATTACHED_ACTIVATION_COPY_MECHANIC,
    PAID_EQUIPPED_CAPABILITY, PAID_EQUIPPED_TEMPLATE, paid_equipped_copy_payment,
    attached_activation_condition, attached_activation_copy_effect,
    nonmana_activation_condition, nonmana_activation_copy_payment,
    QUALIFIED_NONMANA_ACTIVATION_CAPABILITY, QUALIFIED_NONMANA_TEMPLATE,
    qualified_nonmana_activation_condition, qualified_nonmana_activation_pump,
    OPPOSING_NONMANA_DRAW_CAPABILITY, OPPOSING_NONMANA_DRAW_TEMPLATE, OPPOSING_NONMANA_DRAW_VARIANT,
    opposing_nonmana_draw_condition, opposing_nonmana_draw_effect,
    OPPOSING_NONMANA_DAMAGE_CAPABILITY, OPPOSING_NONMANA_DAMAGE_TEMPLATE, OPPOSING_NONMANA_DAMAGE_VARIANT,
    OPPOSING_NONMANA_DAMAGE_DEPENDENCIES, opposing_nonmana_damage_condition, opposing_nonmana_damage_effect,
)

VARIANT = "controller_pays_to_copy_nonmana_activation"
BODY = "you may pay {2}. If you do, copy that ability. You may choose new targets for the copy."
TEMPLATE = "fixed-paid-nonmana-activation-copy-v1"
ATTACHED_VARIANT = "equipped_creature_nonmana_activation"
ATTACHED_BODY = "copy that ability. You may choose new targets for the copy."
ATTACHED_TEMPLATE = "fixed-equipped-creature-nonmana-activation-copy-v1"
PAID_EQUIPPED_VARIANT = "equipped_creature_paid_nonmana_activation"
PAID_EQUIPPED_BODY = "you may pay {1}. If you do, copy that ability. You may choose new targets for the copy."
QUALIFIED_VARIANT = "controller_activates_artifact_or_creature_nonmana_ability"
QUALIFIED_BODY = "this creature gets +1/+1 until end of turn."
OPPOSING_DRAW_BODY = "you may draw a card."
OPPOSING_DAMAGE_BODY = "this creature deals 2 damage to that player."
OPPOSING_DAMAGE_1_BODY = "this creature deals 1 damage to that player."
_OPPOSING_NONMANA_DAMAGE_1_TRIGGER = re.compile(
    r"Whenever an opponent activates an ability of an artifact, creature, or land "
    r"that isn't a mana ability, " + re.escape(OPPOSING_DAMAGE_1_BODY),
    re.IGNORECASE,
)
QUALIFIED_TRIGGER = re.compile(
    r"Whenever you activate an ability of an artifact or creature that isn't a mana ability, " + re.escape(QUALIFIED_BODY),
    re.IGNORECASE,
)


def nonmana_activation_copy_binding(text):
    if native.native_opponent_battlefield_nonmana_activation_damage(text):
        return _spec(ABILITY_ACTIVATION_COPY_EVENT, OPPOSING_NONMANA_DAMAGE_VARIANT, OPPOSING_DAMAGE_BODY,
                     OPPOSING_NONMANA_DAMAGE_TEMPLATE, "trigger-event-normalized-public-action",
                     condition=opposing_nonmana_damage_condition(),
                     capabilities=(OPPOSING_NONMANA_DAMAGE_CAPABILITY, *OPPOSING_NONMANA_DAMAGE_DEPENDENCIES))
    if _OPPOSING_NONMANA_DAMAGE_1_TRIGGER.fullmatch(text.replace("’", "'")):
        return _spec(ABILITY_ACTIVATION_COPY_EVENT, OPPOSING_NONMANA_DAMAGE_VARIANT, OPPOSING_DAMAGE_1_BODY,
                     OPPOSING_NONMANA_DAMAGE_TEMPLATE, "trigger-event-normalized-public-action",
                     condition=opposing_nonmana_damage_condition(),
                     capabilities=(OPPOSING_NONMANA_DAMAGE_CAPABILITY, *OPPOSING_NONMANA_DAMAGE_DEPENDENCIES))
    if native.native_opponent_creature_or_land_nonmana_draw(text):
        return _spec(ABILITY_ACTIVATION_COPY_EVENT, OPPOSING_NONMANA_DRAW_VARIANT, OPPOSING_DRAW_BODY,
                     OPPOSING_NONMANA_DRAW_TEMPLATE, "trigger-event-normalized-public-action",
                     condition=opposing_nonmana_draw_condition(), capabilities=(OPPOSING_NONMANA_DRAW_CAPABILITY,))
    attached_prefix = "Whenever an ability of equipped creature is activated, if it isn't a mana ability, "
    if re.fullmatch(re.escape(attached_prefix + PAID_EQUIPPED_BODY), text.replace("’", "'"), re.IGNORECASE):
        return _spec(ABILITY_ACTIVATION_COPY_EVENT, PAID_EQUIPPED_VARIANT, PAID_EQUIPPED_BODY,
                     PAID_EQUIPPED_TEMPLATE, "trigger-event-normalized-public-action",
                     condition=attached_activation_condition(),
                     capabilities=(ATTACHED_ACTIVATION_COPY_CAPABILITY, PAID_EQUIPPED_CAPABILITY))
    if re.fullmatch(re.escape(attached_prefix + ATTACHED_BODY), text.replace("’", "'"), re.IGNORECASE):
        return _spec(ABILITY_ACTIVATION_COPY_EVENT, ATTACHED_VARIANT, ATTACHED_BODY, ATTACHED_TEMPLATE,
                     "trigger-event-normalized-public-action", condition=attached_activation_condition(),
                     capabilities=(ATTACHED_ACTIVATION_COPY_CAPABILITY,))
    if QUALIFIED_TRIGGER.fullmatch(text.replace("’", "'")):
        return _spec(ABILITY_ACTIVATION_COPY_EVENT, QUALIFIED_VARIANT, QUALIFIED_BODY, QUALIFIED_NONMANA_TEMPLATE,
                     "trigger-event-normalized-public-action", condition=qualified_nonmana_activation_condition(),
                     capabilities=(QUALIFIED_NONMANA_ACTIVATION_CAPABILITY,))
    prefix = "Whenever you activate an ability, if it isn't a mana ability, "
    if re.fullmatch(re.escape(prefix + BODY), text, re.IGNORECASE):
        return _spec(ABILITY_ACTIVATION_COPY_EVENT, VARIANT, BODY, TEMPLATE,
                     "trigger-event-normalized-public-action", condition=nonmana_activation_condition(),
                     capabilities=(ABILITY_ACTIVATION_COPY_CAPABILITY,))
    return None


def nonmana_activation_copy_result(binding, body):
    if binding.variant == OPPOSING_NONMANA_DAMAGE_VARIANT and body == OPPOSING_DAMAGE_BODY:
        return OPPOSING_NONMANA_DAMAGE_TEMPLATE, (opposing_nonmana_damage_effect(),), None, ("cr-120-damage",)
    if binding.variant == OPPOSING_NONMANA_DAMAGE_VARIANT and body == OPPOSING_DAMAGE_1_BODY:
        return OPPOSING_NONMANA_DAMAGE_TEMPLATE, (opposing_nonmana_damage_effect(1),), None, ("cr-120-damage",)
    if binding.variant == OPPOSING_NONMANA_DRAW_VARIANT and body == OPPOSING_DRAW_BODY:
        return (OPPOSING_NONMANA_DRAW_TEMPLATE, (opposing_nonmana_draw_effect(),), None,
                ("fixed-optional-effect-choice", "cr-121-drawing-a-card"))
    if binding.variant == PAID_EQUIPPED_VARIANT and body == PAID_EQUIPPED_BODY:
        return (PAID_EQUIPPED_TEMPLATE, (paid_equipped_copy_payment(),), None,
                (ATTACHED_ACTIVATION_COPY_MECHANIC, FIXED_EFFECT_PAYMENT_MECHANIC))
    if binding.variant == ATTACHED_VARIANT and body == ATTACHED_BODY:
        return ATTACHED_TEMPLATE, (attached_activation_copy_effect(),), None, (ATTACHED_ACTIVATION_COPY_MECHANIC,)
    if binding.variant == QUALIFIED_VARIANT and body == QUALIFIED_BODY:
        return QUALIFIED_NONMANA_TEMPLATE, (qualified_nonmana_activation_pump(),), None, ("cr-611-continuous-effects",)
    if binding.variant == VARIANT and body == BODY:
        return TEMPLATE, (nonmana_activation_copy_payment(),), None, (FIXED_EFFECT_PAYMENT_MECHANIC,)
    return None, (), None, ()
