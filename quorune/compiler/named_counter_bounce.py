"""Lower a variable named-counter cost and its required bounded return."""

from dataclasses import replace
from . import regex_working_set as re

from ..rules.activation_counter_cost import ANNOUNCED_NAMED_COUNTER_COST_VERSION, SourceCounterRemovalCost
from ..rules.named_counter_bounce import exact_named_counter_bounce_price


_PRICE = re.compile(r"\{1\}, \{T\}, Remove X (?P<kind>[a-z]+(?: [a-z]+)*) counters from this creature")
_RESULT = re.compile(
    r"Return target creature with mana value X or less to its owner['’]s hand[.]?", re.IGNORECASE,
)
_OPTIONAL_SOURCE_COUNTER = re.compile(
    r"put (?:a|an) (?P<kind>[a-z]+(?: [a-z]+)*) counter on this creature\.", re.IGNORECASE,
)


def optional_creature_or_arcane_source_counter(binding, body):
    from .spell_cast_predicates import (
        FixedSpellCastCharacteristicKind, FixedSpellCastCharacteristicQuery, FixedSpellCastCharacteristicTerm,
        FixedSpellCastController, FixedSpellCastSubject,
    )

    if (binding.event.value != "spell.cast" or not binding.body.casefold().startswith("you may ")
            or binding.spell_subject != FixedSpellCastSubject(
                controller=FixedSpellCastController.SOURCE,
                characteristic_query=FixedSpellCastCharacteristicQuery(tuple(
                    FixedSpellCastCharacteristicTerm(FixedSpellCastCharacteristicKind.SUBTYPE, kind)
                    for kind in ("arcane", "spirit")
                )),
            )):
        return None
    match = _OPTIONAL_SOURCE_COUNTER.fullmatch(" ".join(body.split()))
    if match is None:
        return None
    from .counter_placement_templates import fixed_counter_placement_effect_template

    leaf = fixed_counter_placement_effect_template(body, card_name="")
    if leaf is None:
        return None
    _, effects, schema, mechanics = leaf.compiled()
    if schema is not None or len(effects) != 1:
        return None
    child = {**effects[0], "card": "$source.zone_object"}
    return ("optional-qualified-cast-source-counter-child-v1", (child,), None, mechanics)


def specialize_named_counter_bounce(ability):
    if len(ability.uncompiled_costs) != 1 or _RESULT.fullmatch(" ".join(ability.effect_text.split())) is None:
        return None
    match = _PRICE.fullmatch(" ".join(ability.cost_text.split()))
    if match is None:
        return None
    try:
        return replace(ability, uncompiled_costs=(), source_counter_removal_cost=SourceCounterRemovalCost(
            match["kind"], 0, ANNOUNCED_NAMED_COUNTER_COST_VERSION,
        ))
    except ValueError:
        return None


def named_counter_bounce_template(ability, text):
    from ..rules.announced_mana_value_target import named_counter_creature_bounce_schema
    from .activated_costs import activated_ability_cost
    from .return_to_hand_templates import ReturnToHandTarget, TargetedReturnToHandEffectTemplate

    if _RESULT.fullmatch(" ".join(text.split())) is None or not exact_named_counter_bounce_price(activated_ability_cost(ability)):
        return None
    template = TargetedReturnToHandEffectTemplate(ReturnToHandTarget.CREATURE)
    name, effects, _target, mechanics = template.compiled()
    return name, effects, named_counter_creature_bounce_schema(), mechanics
