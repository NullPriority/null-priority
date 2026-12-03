"""Exact public activation occurrence and optional paid copy result."""

from . import regex_working_set as re
from .fixed_public_event_trigger_bindings import _spec
from ..rules.nonmana_activation_copy_model import ABILITY_ACTIVATION_COPY_CAPABILITY, ABILITY_ACTIVATION_COPY_EVENT
from ..fixed_effect_payment import FIXED_EFFECT_PAYMENT_MECHANIC
from ..rules.nonmana_activation_copy import (
    ATTACHED_ACTIVATION_COPY_CAPABILITY, ATTACHED_ACTIVATION_COPY_MECHANIC,
    attached_activation_condition, attached_activation_copy_effect,
    nonmana_activation_condition, nonmana_activation_copy_payment,
    QUALIFIED_NONMANA_ACTIVATION_CAPABILITY, QUALIFIED_NONMANA_TEMPLATE,
    qualified_nonmana_activation_condition, qualified_nonmana_activation_pump,
    OPPONENT_NONMANA_DAMAGE_CAPABILITY, OPPONENT_NONMANA_DAMAGE_TEMPLATE, OPPONENT_NONMANA_DAMAGE_VARIANT,
    opponent_nonmana_damage_condition, opponent_nonmana_damage_effect,
)

VARIANT = "controller_pays_to_copy_nonmana_activation"
BODY = "you may pay {2}. If you do, copy that ability. You may choose new targets for the copy."
TEMPLATE = "fixed-paid-nonmana-activation-copy-v1"
ATTACHED_VARIANT = "equipped_creature_nonmana_activation"
ATTACHED_BODY = "copy that ability. You may choose new targets for the copy."
ATTACHED_TEMPLATE = "fixed-equipped-creature-nonmana-activation-copy-v1"
QUALIFIED_VARIANT = "controller_activates_artifact_or_creature_nonmana_ability"
QUALIFIED_BODY = "this creature gets +1/+1 until end of turn."
QUALIFIED_TRIGGER = re.compile(
    r"Whenever you activate an ability of an artifact or creature that isn't a mana ability, " + re.escape(QUALIFIED_BODY),
    re.IGNORECASE,
)
_OPPONENT_NONMANA_DAMAGE_BODY = re.compile(
    r"(?:this creature|it) deals (?P<amount>[1-9]) damage to that player\.", re.I,
)
_OPPONENT_NONMANA_DAMAGE_TRIGGER = re.compile(
    r"Whenever an opponent activates (?:an ability of an artifact, creature, or land "
    r"on the battlefield, if it isn't a mana ability|a nonmana ability of an artifact, creature, "
    r"or land on the battlefield), (?P<body>[^.]+\.)",
    re.I,
)


def nonmana_activation_copy_binding(text):
    damage = _OPPONENT_NONMANA_DAMAGE_TRIGGER.fullmatch(text.replace("’", "'"))
    if damage is not None and _OPPONENT_NONMANA_DAMAGE_BODY.fullmatch(damage["body"]):
        return _spec(ABILITY_ACTIVATION_COPY_EVENT, OPPONENT_NONMANA_DAMAGE_VARIANT, damage["body"],
                     OPPONENT_NONMANA_DAMAGE_TEMPLATE, "trigger-event-normalized-public-action",
                     condition=opponent_nonmana_damage_condition(), capabilities=(OPPONENT_NONMANA_DAMAGE_CAPABILITY,))
    attached_prefix = "Whenever an ability of equipped creature is activated, if it isn't a mana ability, "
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
    if binding.variant == OPPONENT_NONMANA_DAMAGE_VARIANT and body == binding.body:
        from .event_player_results import EVENT_PLAYER_DAMAGE_MECHANIC, EVENT_PLAYER_RESULT_MECHANIC

        damage = _OPPONENT_NONMANA_DAMAGE_BODY.fullmatch(body)
        if damage is not None:
            return OPPONENT_NONMANA_DAMAGE_TEMPLATE, (opponent_nonmana_damage_effect(int(damage["amount"])),), None, (
                "cr-120-damage", EVENT_PLAYER_RESULT_MECHANIC, EVENT_PLAYER_DAMAGE_MECHANIC,
            )
    if binding.variant == ATTACHED_VARIANT and body == ATTACHED_BODY:
        return ATTACHED_TEMPLATE, (attached_activation_copy_effect(),), None, (ATTACHED_ACTIVATION_COPY_MECHANIC,)
    if binding.variant == QUALIFIED_VARIANT and body == QUALIFIED_BODY:
        return QUALIFIED_NONMANA_TEMPLATE, (qualified_nonmana_activation_pump(),), None, ("cr-611-continuous-effects",)
    if binding.variant == VARIANT and body == BODY:
        return TEMPLATE, (nonmana_activation_copy_payment(),), None, (FIXED_EFFECT_PAYMENT_MECHANIC,)
    return None, (), None, ()
