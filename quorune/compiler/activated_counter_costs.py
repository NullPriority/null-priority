from __future__ import annotations

"""Fixed named-counter payment from one controlled creature, compiled once."""

from dataclasses import replace
from . import regex_working_set as re

from ..abilities import CostChoice
from ..activated_ability_descriptor import SOURCE_COUNTER_PLACEMENT_COST
from ..rules.selected_counter_costs import (
    BLIGHT_ACTIVATION_COST_KIND,
    DISTRIBUTED_PLUS_COUNTER_COST_KIND,
    SELECTED_MINUS_COUNTER_COST_KIND,
    SELECTED_PLUS_COUNTER_COST_KIND,
    SELECTED_PERMANENT_COUNTER_COST_KIND,
    blight_activation_cost_is_closed,
    creature_permanent_counter_predicate,
    nonland_permanent_counter_predicate,
)
from ..rules.activation_counter_cost import SourceCounterRemovalCost


def fixed_source_counter_placement_activation(ability):
    clauses = tuple(" ".join(value.casefold().split()) for value in ability.uncompiled_costs)
    effect = " ".join(ability.effect_text.strip().casefold().removesuffix(".").split())
    if clauses != ("put a -1/-1 counter on this creature",) or effect != "untap this creature":
        return ability
    try:
        return replace(ability, source_counter_placement_cost=SOURCE_COUNTER_PLACEMENT_COST, uncompiled_costs=())
    except ValueError:
        return ability


def fixed_selected_counter_activation(ability):
    if (ability.zones != ('battlefield',) or ability.mana_ability or ability.complex_symbols
            or ability.untap_source or ability.discard_source or ability.sacrifice_source
            or ability.exile_source or ability.life_payment or ability.energy_payment
            or ability.random_discard_payment or ability.loyalty_delta is not None
            or ability.source_counter_removal_cost is not None or ability.choices
            or len(ability.uncompiled_costs) != 1):
        return ability
    clause = ' '.join(ability.uncompiled_costs[0].strip(' .').split())
    predicate = None
    if re.fullmatch(r'Remove (?:a|one|1) \+1/\+1 counter from a creature you control', clause, re.I):
        kind = SELECTED_PLUS_COUNTER_COST_KIND
    elif re.fullmatch(r'Remove (?:two|2) \+1/\+1 counters from among creatures you control', clause, re.I):
        kind = DISTRIBUTED_PLUS_COUNTER_COST_KIND
    elif (ability.tap_source and not any(ability.mana.values())
          and (match := re.fullmatch(
              r'Remove a counter from a (?P<subject>creature|(?:nonland )?permanent) you control', clause, re.I,
          ))):
        kind = SELECTED_PERMANENT_COUNTER_COST_KIND
        subject = match["subject"].casefold()
        if subject == "nonland permanent":
            predicate = nonland_permanent_counter_predicate()
        elif subject == "creature":
            predicate = creature_permanent_counter_predicate()
    else:
        return ability
    choice = CostChoice(kind=kind, count=1, zone='battlefield',
        card_type='permanent' if kind == SELECTED_PERMANENT_COUNTER_COST_KIND else 'creature',
        predicate=predicate)
    return replace(ability, choices=(choice,), uncompiled_costs=())


def fixed_hybrid_selected_counter_activation(ability):
    if (
        ability.zones != ("battlefield",) or ability.mana_ability or ability.choices
        or ability.complex_symbols != ("B/G",) or len(ability.uncompiled_costs) != 1
        or re.fullmatch(
            r"\{B/G\}, Remove a -1/-1 counter from a creature you control",
            " ".join(ability.cost_text.split()), re.IGNORECASE,
        ) is None
    ):
        return None
    choice = CostChoice(kind=SELECTED_MINUS_COUNTER_COST_KIND, card_type="creature")
    return replace(ability, choices=(choice,), uncompiled_costs=())


def fixed_blight_activation(ability):
    if ability.choices or len(ability.uncompiled_costs) != 1 or not blight_activation_cost_is_closed(ability):
        return ability
    clause = " ".join(ability.uncompiled_costs[0].strip(" .").split())
    match = re.fullmatch(r"Blight ([1-9][0-9]*)", clause, re.IGNORECASE)
    if match is None:
        return ability
    choice = CostChoice(
        kind=BLIGHT_ACTIVATION_COST_KIND, card_type="creature", counter_amount=int(match[1]),
    )
    return replace(ability, choices=(choice,), uncompiled_costs=())


def fixed_any_source_counter_activation(ability):
    if (ability.zones != ('battlefield',) or ability.mana_ability
            or ability.untap_source or ability.discard_source or ability.sacrifice_source
            or ability.exile_source or ability.life_payment or ability.energy_payment
            or ability.random_discard_payment or ability.loyalty_delta is not None
            or ability.source_counter_removal_cost is not None or ability.choices
            or len(ability.uncompiled_costs) != 1):
        return ability
    clause = ' '.join(ability.uncompiled_costs[0].strip(' .').split())
    match = re.fullmatch(r'Remove (?P<count>a|one|two|1|2) (?P<noun>counters?) from this creature', clause, re.I)
    if match is None:
        return ability
    amount = 2 if match['count'].casefold() in {'two', '2'} else 1
    if match['noun'].casefold() != ('counter' if amount == 1 else 'counters'):
        return ability
    return replace(ability, source_counter_removal_cost=SourceCounterRemovalCost(None, amount, 2), uncompiled_costs=())
