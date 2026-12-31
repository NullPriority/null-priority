from __future__ import annotations

"""Shared read-only ordinary and alternative activation mana prices."""

from ...activation_cost_modifiers import (
    ActivationManaReduction, activation_cost_prices, base_activation_requirements,
    ActivationCostModifierSource,
)
from ...activation_x import chosen_activation_x
from ...replacement.immutable import FrozenMap
from .cost_modifiers import current_activation_cost_modifiers, ability_local_mana_reductions
from .targeted_costs import activation_modifier_witnesses
from .model import ActivationProposalError


LOWEST_COST = 'Lowest legal cost'
MINIMUM_COST = 'Keep one mana if allowed'
_ORDER_CHOICES = {LOWEST_COST: 'minimum_first', MINIMUM_COST: 'unrestricted_first'}


def _ordinary_prices(host, seat, source, ability, modifiers, response=None):
    # Quote the same legal declaration as submission, including the minimum
    # for artifact surrender. Fixed prices still use zero for previews.
    if response is None:
        from ...activation_x import activation_x_minimum

        minimum = activation_x_minimum(ability)
        value = chosen_activation_x(ability, {"x": minimum}) or 0
    else:
        value = chosen_activation_x(ability, response)
    from ..activation_counter_cost import announced_named_counter_cost, named_counter_x

    if (counter_cost := announced_named_counter_cost(ability)) is not None:
        try:
            named_counter_x(source, counter_cost, value)
        except ValueError as exc:
            raise ActivationProposalError(str(exc), status="unpayable", reason="named_counter_x_unpayable") from exc
    if ability.announced_energy_reanimation and value > host.state.players[seat].energy:
        raise ActivationProposalError(
            "The activating player cannot pay the announced energy",
            status="unpayable", reason="energy_x_unpayable",
        )
    if ability.loyalty_x:
        from .cost_modifiers import loyalty_quote
        delta = loyalty_quote(host, seat, source, ability, announced_x=value).delta
        available = source.counters.get("loyalty", 0)
        if type(available) is not int or available < 0:
            raise ActivationProposalError("Invalid loyalty counters", reason="invalid_loyalty_counters")
        if delta > 0 and response is not None:
            from ...semantic_runtime.counter_permissions import allows_counter_placement_on_card
            if not allows_counter_placement_on_card(host, source, "loyalty", delta):
                raise ActivationProposalError("Cannot place loyalty", status="unpayable", reason="counter_placement_prohibited")
    if ability.loyalty_x and available + delta < 0:
        raise ActivationProposalError(
            "The source has fewer loyalty counters than the announced cost",
            status="unpayable",
            reason="loyalty_cost_unpayable",
        )
    base = base_activation_requirements(ability, announced_x=value or 0)
    if ability.linked_exile_mana_value:
        from ..imprint_tokens import current_price
        base["GENERIC"] = current_price(host, source, ability)
    from ...activation_mana_cost import legendary_activation_reduction
    reduction = legendary_activation_reduction(host, seat, ability)
    legendary = ()
    if reduction:
        legendary = (ActivationManaReduction(FrozenMap({'GENERIC': reduction})),)
    prices = activation_cost_prices(base, modifiers,
        own_reductions=(*legendary, *ability_local_mana_reductions(host, seat, source, ability)))
    from ..chosen_color_draw_price import priced_in_chosen_color

    return priced_in_chosen_color(host, source, ability, prices), value, modifiers


def ordinary_activation_prices(host, seat, source, ability, response=None, *, targets=None):
    modifiers = current_activation_cost_modifiers(host, seat, source, ability)
    variants = (_ordinary_prices(host, seat, source, ability, witness.modifiers, response)
        for witness in activation_modifier_witnesses(host, seat, source, ability, modifiers,
            targets=targets, response=response))
    return min(variants, key=lambda variant: min(price.requirements["GENERIC"] for price in variant[0]))


def select_ordinary_activation_price(host, seat, source, ability, response=None, *, targets=None):
    prices, value, modifiers = ordinary_activation_prices(host, seat, source, ability, response, targets=targets)
    requested = (response or {}).get('cost_reduction_order', LOWEST_COST)
    if not modifiers:
        return prices[0], value, modifiers
    if type(requested) is not str or requested not in _ORDER_CHOICES:
        raise ValueError('Select a legal activation mana payment preference')
    order = _ORDER_CHOICES[requested]
    price = next((p for p in prices if p.order == order), prices[0])
    return price, value, modifiers


def activation_price_details(host, seat, source, ability, response, *, targets=None):
    price, _value, modifiers = select_ordinary_activation_price(host, seat, source, ability, response, targets=targets)
    if not modifiers:
        return {}
    return {'static_activation_price': {'order': response.get('cost_reduction_order', LOWEST_COST),
        'requirements': dict(price.requirements)}}


def activation_price_choice_schema(host, seat, source, ability):
    raw = current_activation_cost_modifiers(host, seat, source, ability)
    for witness in activation_modifier_witnesses(host, seat, source, ability, raw):
        prices, _value, modifiers = _ordinary_prices(host, seat, source, ability, witness.modifiers)
        has_minimum = any(spec.minimum_mana for spec in modifiers)
        has_unrestricted = any(spec.generic_adjustment < 0 and not spec.minimum_mana for spec in modifiers)
        has_unrestricted = has_unrestricted or bool(ability.generic_reduction_per_legendary_creature)
        if modifiers and (len(prices) > 1 or ability.announced_x_symbols and has_minimum and has_unrestricted):
            return {'cost_reduction_order': {'label': 'Mana payment',
                'legal_values': [LOWEST_COST, MINIMUM_COST], 'default': LOWEST_COST}}
    return {}


def payable_activation_mana_options(host, seat, source, ability, *, targets=None):
    from ...activation_mana_cost import payable_activation_mana_options as owned_options
    raw = current_activation_cost_modifiers(host, seat, source, ability)
    result = {}
    for witness in activation_modifier_witnesses(host, seat, source, ability, raw, targets=targets):
        for option in owned_options(host, seat, source, ability, modifiers=witness.modifiers):
            result.setdefault(option.option_id, option)
    return tuple(result.values())


def targetless_activation_prices(host, seat, source, ability):
    """Current alternatives before affordability, including typed modifiers."""
    from ...activation_mana_cost import current_activation_mana_options

    raw = current_activation_cost_modifiers(host, seat, source, ability)
    witness, = activation_modifier_witnesses(host, seat, source, ability, raw, targets=())
    return current_activation_mana_options(host, seat, ability, source, modifiers=witness.modifiers)


def select_activation_mana_option(host, seat, source, ability, requested_id, *, targets=None, announced_x=None):
    from ...activation_mana_cost import select_activation_mana_option as owned_option
    raw = current_activation_cost_modifiers(host, seat, source, ability)
    if targets is None and any(isinstance(value, ActivationCostModifierSource) for value in raw):
        raise ValueError('Select activation targets before a target-dependent mana price')
    witness, = activation_modifier_witnesses(host, seat, source, ability, raw, targets=targets or ())
    value = chosen_activation_x(ability, {"x": announced_x})
    return owned_option(host, seat, source, ability, requested_id, modifiers=witness.modifiers, announced_x=value or 0)


def _ordinary_witness_price_is_payable(host, seat, source, ability, requirements):
    if ability.waterbend is not None:
        from ..waterbend_payments import activation_waterbend_plan
        return activation_waterbend_plan(host, seat, source, ability, requirements, {}, hint=True) is not None
    from ...mana_restrictions import ability_mana_spend_context
    from ..chosen_color_draw_price import draw_spend_context

    context = ability_mana_spend_context(
        str(host._effective_card_data(source).get("type_line") or ""), source_zone=source.zone,
        activation_id=ability.ability_id, payer=seat,
    )
    from ..class_level_restricted_mana import class_level_context
    context=class_level_context(host,source,ability,context)
    return host._cost_is_affordable(seat, requirements,
        exclude_sources={source.object_id} if ability.tap_source else set(),
        spend_context=draw_spend_context(host, source, ability, context))


def _payable_witness_prices(host, seat, source, ability, witness):
    if ability.mana_cost_options:
        from ...activation_mana_cost import payable_activation_mana_options as owned_options
        return tuple({'requirements': dict(option.requirements), 'cost_option': option.option_id,
            'life_payment': option.life_payment, 'snow_payment': option.snow_payment}
            for option in owned_options(host, seat, source, ability, modifiers=witness.modifiers))
    prices, _value, _modifiers = _ordinary_prices(host, seat, source, ability, witness.modifiers)
    return tuple({'requirements': dict(price.requirements), 'order': price.order}
        for price in prices if _ordinary_witness_price_is_payable(host, seat, source, ability, price.requirements))


def activation_target_price_preview(host, seat, source, ability, public_schema):
    if public_schema is None:
        return None
    raw = current_activation_cost_modifiers(host, seat, source, ability)
    if not any(isinstance(value, ActivationCostModifierSource) for value in raw):
        return None
    from ...replacement.immutable import thaw_value
    from ...selection.target_validation import public_target_schema_for_witnesses
    from ...util import stable_json
    witnesses = {}; prices = {}
    for witness in activation_modifier_witnesses(host, seat, source, ability, raw, include_required=True):
        payable = _payable_witness_prices(host, seat, source, ability, witness)
        if not payable:
            continue
        public = {'targets': thaw_value(witness.groups), 'modes': list(witness.modes)}
        witnesses.setdefault(stable_json(public), public)
        for price in payable:
            requirements = price['requirements']
            mana = (f"{{{requirements['GENERIC']}}}" if requirements.get('GENERIC') else '')
            mana += ''.join(('{'+key+'}') * requirements.get(key, 0) for key in 'WUBRGC')
            mana += "{S}" * price.get("snow_payment", 0)
            life = price.get("life_payment", 0)
            parts = [mana] if mana else []
            if life:
                parts.append(f"{life} life")
            value = {**public, **price, 'label': 'Pay ' + (' and '.join(parts) or '{0}')}
            prices.setdefault(stable_json(value), value)
    if not witnesses:
        raise ValueError('No payable target assignment for this activation')
    return {'target_schema': public_target_schema_for_witnesses(public_schema, tuple(witnesses.values())),
        'target_costs': {'kind': 'generic_adjustment_once_per_source', 'clauses': [], 'prices': list(prices.values())},
        'requirements': min(prices.values(), key=lambda value: sum(value['requirements'].values()))['requirements']}


def activation_priced_offer_payload(host, seat, source, ability, hint, public_schema, *, program=None):
    from .offer_payload import activation_offer_payload
    from .graveyard_copy import has_exact_announced_activation_target
    from .equip_permissions import ZeroEquipPrice
    from ..cycling_alt_cost import ZeroCyclingPrice

    if has_exact_announced_activation_target(program):
        return activation_offer_payload(source, ability, hint), public_schema
    projection = activation_target_price_preview(host, seat, source, ability, public_schema)
    if projection is None:
        if not ability.mana_cost_options and (isinstance(ability, (ZeroEquipPrice, ZeroCyclingPrice))
                or hint.get("chosen_payment_color") is not None
                or getattr(ability, 'ability_local_mana_reduction', None) is not None
                or any(getattr(value, 'schema_version', None) == 3
                       for value in current_activation_cost_modifiers(host, seat, source, ability))):
            price, _value, _modifiers = select_ordinary_activation_price(host, seat, source, ability)
            hint = {**hint, 'm': {key: value for key, value in price.requirements.items() if value}}
        return activation_offer_payload(source, ability, hint), public_schema
    priced_hint = {**hint, 'm': {key: value for key, value in projection['requirements'].items() if value}}
    payload = activation_offer_payload(source, ability, priced_hint)
    payload['target_costs'] = projection['target_costs']
    return payload, projection['target_schema']
