from __future__ import annotations

"""Fixed named-counter payment from one controlled creature, compiled once."""

from dataclasses import replace
from . import regex_working_set as re
from .descriptor_template_common import descriptor_envelope

from ..abilities import CostChoice
from ..activated_ability_descriptor import SOURCE_COUNTER_PLACEMENT_COST, SOURCE_MINUS_ZERO_MINUS_ONE_COST
from ..rules.selected_counter_costs import (
    BLIGHT_ACTIVATION_COST_KIND,
    DISTRIBUTED_PLUS_COUNTER_COST_KIND,
    SELECTED_MINUS_COUNTER_COST_KIND,
    SELECTED_PLUS_COUNTER_COST_KIND,
    SELECTED_PERMANENT_COUNTER_COST_KIND,
    TIME_COUNTER_COST_KIND,
    blight_activation_cost_is_closed,
)
from ..rules.activation_counter_cost import SourceCounterRemovalCost


def storage_activation(ability):
    from ..rules.activation_counter_cost import ANNOUNCED_NAMED_COUNTER_COST_VERSION
    from ..rules.storage_mana import CHARGE_COST, PREFIX, charge_effect

    if len(ability.uncompiled_costs) != 1 or ability.source_counter_removal_cost is not None:
        return None
    cost_text = " ".join(ability.cost_text.split())
    effect_text = " ".join(ability.effect_text.split())
    if cost_text == CHARGE_COST:
        color = next((symbol for symbol in "WUBRG" if effect_text == charge_effect(symbol)), None)
        if color is None:
            return None
        return replace(ability, uncompiled_costs=(), dynamic_mana_output=PREFIX + color,
                       source_counter_removal_cost=SourceCounterRemovalCost(
                           "charge", 0, ANNOUNCED_NAMED_COUNTER_COST_VERSION))
    if cost_text == "{1}, Remove X storage counters from this land":
        match = re.fullmatch(
            r"Add X mana in any combination of \{([WUBRG])\} and/or \{([WUBRG])\}[.]?",
            effect_text,
        )
        if not match or match[1] == match[2]:
            return None
        return replace(ability, uncompiled_costs=(), dynamic_mana_output=PREFIX + "".join(match.groups()),
                       source_counter_removal_cost=SourceCounterRemovalCost(
                           "storage", 0, ANNOUNCED_NAMED_COUNTER_COST_VERSION))
    if (cost_text == "{T}, Remove X storage counters from this land"
            and ability.tap_source and not sum(ability.mana.values())):
        match = re.fullmatch(
            r"Add X mana in any combination of colors\.(?: (?P<tail>Spend this mana only to .+?\.?))?",
            effect_text,
        )
        if not match:
            return None
        restriction = ability.mana_spend_restriction
        if match["tail"] and not restriction:
            return None
        return replace(ability, uncompiled_costs=(), dynamic_mana_output=PREFIX + "WUBRG",
                       source_counter_removal_cost=SourceCounterRemovalCost(
                           "storage", 0, ANNOUNCED_NAMED_COUNTER_COST_VERSION))
    return None


def storage_node(ability, node_id, line, span, capability_registry, capability_profile, residuals):
    from ..rules.storage_mana import CAPABILITY, CHARGE_CAPABILITY, HANDLER, is_charge_output
    from .activated_costs import activated_ability_cost, activated_ability_cost_capabilities
    from .gated_node import build_gated_mana_node

    if not ability.mana_ability or not ability.uncompiled_costs:
        return None
    try:
        bound = storage_activation(ability)
    except ValueError:
        return None
    if bound is None:
        return None
    dependencies = (CAPABILITY, *activated_ability_cost_capabilities(bound))
    if is_charge_output(bound.dynamic_mana_output):
        dependencies += (CHARGE_CAPABILITY,)
    return bound, build_gated_mana_node(
        node_id=node_id,
        line=line,
        span=span,
        dependencies=dependencies,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        residuals=residuals,
        reason="Storage mana requires its announced counter payment and split",
        template_id="storage-split-mana-v1",
        cost=activated_ability_cost(bound),
        handlers=(descriptor_envelope(
            HANDLER,
            "activate",
            ability=bound.to_dict(),
        ),),
        exact_uses_blockers=True,
    )


def fixed_source_counter_placement_activation(ability):
    clauses = tuple(" ".join(value.casefold().split()) for value in ability.uncompiled_costs)
    effect = " ".join(ability.effect_text.strip().casefold().removesuffix(".").split())
    if clauses == ("put a page counter on this artifact",):
        from ..rules.page_counter_cost import PAGE_PRICE, page_result

        from .oracle_source_text import without_parenthetical_reminder

        expected = {"scry": "scry 1.", "draw": "draw a card."}
        if without_parenthetical_reminder(ability.effect_text).strip().casefold() != expected.get(page_result(ability)):
            return ability
        return replace(ability, source_counter_placement_cost=PAGE_PRICE, uncompiled_costs=())
    if clauses == ("put a -0/-1 counter on this creature",) and effect == "add {g}. activate only once each turn":
        from ..abilities import ActivationLimit
        try:
            return replace(
                ability,
                source_counter_placement_cost=SOURCE_MINUS_ZERO_MINUS_ONE_COST,
                activation_limit=ActivationLimit.ONCE_PER_TURN,
                mana_ability=True,
                uncompiled_costs=(),
            )
        except ValueError:
            return ability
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
    from ..native_rules import native
    ActivationPriceCompiler = native.ActivationPriceCompiler

    clause = ' '.join(ability.uncompiled_costs[0].strip(' .').split())
    card_type = "creature"
    if re.fullmatch(r'Remove (?:a|one|1) \+1/\+1 counter from a creature you control', clause, re.I):
        kind = SELECTED_PLUS_COUNTER_COST_KIND
    elif distributed := ActivationPriceCompiler.distributed_plus_counter_payer(clause):
        kind = DISTRIBUTED_PLUS_COUNTER_COST_KIND
        card_type = distributed
    elif re.fullmatch(
        r'Remove (?:a|one|1) time counter from a permanent you control or suspended card you own',
        clause, re.I,
    ):
        kind = TIME_COUNTER_COST_KIND
        card_type = "permanent"
    elif ((permanent := ActivationPriceCompiler.selected_any_counter_payer(clause))
          and (permanent in ("other creature", "permanent:+1/+1|charge", "permanent:quest")
               or (ability.tap_source and not any(ability.mana.values())))):
        kind = SELECTED_PERMANENT_COUNTER_COST_KIND
        card_type = permanent
    else:
        return ability
    choice = CostChoice(kind=kind, count=1, zone='battlefield', card_type=card_type)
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


def fixed_any_source_counter_activation(ability, *, source_name=None):
    if (ability.zones != ('battlefield',) or ability.mana_ability
            or ability.untap_source or ability.discard_source or ability.sacrifice_source
            or ability.exile_source or ability.life_payment or ability.energy_payment
            or ability.random_discard_payment or ability.loyalty_delta is not None
            or ability.source_counter_removal_cost is not None or ability.choices
            or len(ability.uncompiled_costs) != 1):
        return ability
    clause = ' '.join(ability.uncompiled_costs[0].strip(' .').split())
    match = re.fullmatch(r'Remove (?P<count>a|one|two|1|2) (?P<noun>counters?) from (?P<source>.+)', clause, re.I)
    if match is None:
        return ability
    if match["source"].casefold() != "this creature":
        from ..rules.source_references import SourceReferenceSpec

        if not source_name or not SourceReferenceSpec(source_name).matches(match["source"]):
            return ability
    amount = 2 if match['count'].casefold() in {'two', '2'} else 1
    if match['noun'].casefold() != ('counter' if amount == 1 else 'counters'):
        return ability
    return replace(ability, source_counter_removal_cost=SourceCounterRemovalCost(None, amount, 2), uncompiled_costs=())
