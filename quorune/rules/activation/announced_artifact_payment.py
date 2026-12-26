"""Shared public offer and selected-payment validation for announced artifact costs."""

from itertools import combinations

from ...errors import GameRuleError
from ...mana_restrictions import ability_mana_spend_context
from ...target_source import ability_targeting_source
from ..activation_costs import activation_choice_candidates, prepare_selected_zone_change_cost
from ..announced_artifact_sacrifice_return import announced_power_return_schema
from .x_costs import activation_requirements


def _spend_context(host, seat, source, ability):
    return ability_mana_spend_context(
        str(host._effective_card_data(source).get("type_line") or ""), source_zone=source.zone,
        activation_id=ability.ability_id, payer=seat,
    )


def _maximum_payable_count(host, seat, viable_sources, artifact_ids, requirements, spend_context):
    choice_sources = tuple(source.object_id for source in viable_sources if source.object_id in artifact_ids)
    # Only artifacts that could produce mana need to be left out of the sacrifice.
    for required_sources in range(len(choice_sources) + 1):
        for retained in combinations(choice_sources, required_sources):
            if host._cost_is_affordable(
                seat, requirements, exclude_sources=artifact_ids.difference(retained), spend_context=spend_context,
            ):
                return len(artifact_ids) - required_sources
    return 0


def artifact_sacrifice_x_offer(host, seat, source, ability):
    choice, = ability.choices
    artifact_refs = activation_choice_candidates(host, seat, source, choice, ability=ability)
    if not artifact_refs:
        return None
    artifact_ids = {host._target_snapshot(ref)["object_id"] for ref in artifact_refs}
    spend_context = _spend_context(host, seat, source, ability)
    mana_sources = tuple(host.available_mana_sources(seat, spend_context=spend_context))
    acting = ability_targeting_source(host, source)
    views = {}

    def target_view(maximum):
        if maximum not in views:
            views[maximum] = host._public_target_schema(
                seat, announced_power_return_schema(maximum), acting_source=acting,
                source_ref=source.ref, announcing_targets=True,
            )
        return views[maximum] or {}

    public = target_view(len(artifact_ids))
    bounds = {}
    max_by_requirements = {}
    for ref in public.get("legal_refs", ()):
        requirements, _ = activation_requirements(host, seat, source, ability, targets=(ref,))
        vector = tuple(sorted(requirements.items()))
        if vector not in max_by_requirements:
            max_by_requirements[vector] = _maximum_payable_count(
                host, seat, mana_sources, artifact_ids, requirements, spend_context,
            )
        maximum = max_by_requirements[vector]
        if not maximum or ref not in target_view(maximum).get("legal_refs", ()):
            continue
        lower, upper = 1, maximum
        while lower < upper:
            middle = (lower + upper) // 2
            if ref in target_view(middle).get("legal_refs", ()):
                upper = middle
            else:
                lower = middle + 1
        bounds[ref] = {"minimum": lower, "maximum": maximum}
    if not bounds:
        return None
    group, = public["groups"]
    refs = list(bounds)
    return {**public, "legal_refs": refs, "groups": [{**group, "legal_refs": refs}],
            "x_bound_group": group["id"], "x_bounds_by_ref": bounds}


def _artifact_tap_context(host, seat, source, ability):
    from ...mana_restrictions import ability_has_x_if_relevant, ability_source_colors_if_relevant

    return ability_mana_spend_context(
        str(host._effective_card_data(source).get("type_line") or ""), source_zone=source.zone,
        activation_id=ability.ability_id, payer=seat, has_x=ability_has_x_if_relevant(host, seat, ability),
        source_colors=ability_source_colors_if_relevant(host, seat, source),
    )


def _generic_tap_capacities(host, seat, context, source_id, candidate_ids):
    """Exact generic capacities only for independent, unpriced modes."""
    from ...semantic_runtime.mana_spending import current_mana_spending_policy

    if current_mana_spending_policy(host, seat, context) is not None:
        return None
    total = sum(host._spendable_mana_pool(seat, context).values())
    amounts = dict.fromkeys(candidate_ids, 0)
    seen = set()
    for producer in host.available_mana_sources(seat, spend_context=context):
        if producer.object_id == source_id:
            continue
        if producer.object_id in seen:
            return None
        seen.add(producer.object_id)
        capacity = 0
        for mode in producer.modes:
            if (mode.price is not None or mode.triggered_mana or mode.tap_mana_multipliers
                    or mode.land_mana_replacement_providers or mode.double_unspent
                    or mode.devotion_color is not None or mode.artifact_hand_mana is not None
                    or mode.intermediate_only or mode.restriction or mode.conditional or mode.requires_choice
                    or not mode.base_fundable
                    or any(effect.get("op") != "sacrifice_source" for effect in mode.side_effects)):
                return None
            # Several colors or modes are alternatives on one physical payer.
            capacity = max(capacity, mode.total)
        total += capacity
        if producer.object_id in amounts:
            amounts[producer.object_id] = capacity
    return total, amounts


def artifact_tap_x_offer(host, seat, source, ability, refs, targets):
    """Quote feasible individual refs and the largest jointly funded tap count."""
    from ...cost_payments import cost_affordability_quote

    if not refs or not targets:
        return [], 0
    context = _artifact_tap_context(host, seat, source, ability)
    affordable = cost_affordability_quote(host, seat, spend_context=context)
    ids = {ref: host._target_snapshot(ref)["object_id"] for ref in refs}
    candidates = frozenset(ids.values())
    capacity = _generic_tap_capacities(host, seat, context, source.object_id, candidates)
    if capacity is not None:
        from itertools import accumulate

        total, amounts = capacity
        # Reserving the cheapest X payers leaves the largest possible pool.
        prefix = tuple(accumulate(sorted(amounts.values()), initial=0))

    def prices(x):
        result = []
        for target in targets:
            try:
                price, announced = activation_requirements(host, seat, source, ability, {"x": x}, targets=(target,))
            except ValueError:
                continue
            if announced == x and price not in result:
                result.append(price)
        return result

    def payable(options, count, specific=None):
        for price in options:
            if capacity is not None and not any(n for color, n in price.items() if color != "GENERIC"):
                reserved = prefix[count] if specific is None else amounts[specific]
                if total - reserved >= price.get("GENERIC", 0):
                    return True
            elif specific is not None:
                if affordable(price, exclude_sources={source.object_id, specific},
                              source_budget=(candidates, len(candidates) - 1)):
                    return True
            elif affordable(price, exclude_sources={source.object_id},
                            source_budget=(candidates, len(candidates) - count)):
                return True
        return False

    one = prices(1)
    legal = [ref for ref in refs if payable(one, 1, ids[ref])]
    # A funding plan consuming at most |A| - X candidate sources leaves
    # X distinct untapped artifacts. Exact submitted refs are checked again.
    low, high = min(1, len(legal)), len(legal)
    while low < high:
        x = (low + high + 1) // 2
        if payable(prices(x), x):
            low = x
        else:
            high = x - 1
    return legal, low


def quote_announced_artifact_taps(host, seat, source, ability, response, requirements, value):
    """Reserve the symbol and selected objects before checking available mana."""
    from ..activation_costs import prepare_announced_artifact_tap

    if any(key in response for key in ("pay_mana", "check_summoning_sickness", "artifact_ids", "x_value")):
        raise ValueError("Use only the issued activation price and object choices")
    plan = prepare_announced_artifact_tap(host, seat, source, response, value)
    reserved = {source.object_id}
    if plan is not None:
        reserved.update(card.object_id for card in plan.selected)
    context = _artifact_tap_context(host, seat, source, ability)
    from ...cost_payments import cost_affordability_quote

    if sum(requirements.values()) and not cost_affordability_quote(host, seat, spend_context=context)(
        requirements, exclude_sources=reserved, source_budget=(frozenset(), 0),
    ):
        raise ValueError("The source and selected tap costs cannot also pay the activation mana")
    return plan


def revalidate_announced_artifact_taps(host, proposal, source, ability, response):
    """Require exactly the reserved source and selected artifact incarnations."""
    from ..action_proposals import thaw_json
    from .model import ActivationProposalError

    try:
        current = quote_announced_artifact_taps(
            host, proposal.seat, source, ability, response, thaw_json(proposal.requirements),
            thaw_json(proposal.details).get("announced_x"),
        )
        if current != proposal.artifact_taps:
            raise ValueError("A selected artifact changed after announcement")
    except ValueError as exc:
        raise ActivationProposalError(str(exc), reason="tap_cost_unpayable") from exc


def commit_announced_artifact_taps(host, proposal):
    """The symbol alone is paid separately when zero artifacts were chosen."""
    from ..activation_costs import FixedTapActivationCostError, commit_fixed_tap_cost
    from .model import ActivationProposalError

    if proposal.artifact_taps is None:
        return []
    try:
        return commit_fixed_tap_cost(host, proposal.artifact_taps, tap_source=True)
    except FixedTapActivationCostError as exc:
        raise ActivationProposalError(str(exc), reason="tap_cost_unpayable") from exc


def validate_announced_artifact_payment(host, seat, source, ability, response, requirements, value):
    choice, = ability.choices
    refs = response.get("cost_cards") or response.get("cost_objects") or ()
    cards = prepare_selected_zone_change_cost(
        host, actor=seat, cost=choice.fixed_zone_change_cost(), refs=refs, required_count=value,
    )
    if not host._cost_is_affordable(
        seat, requirements, exclude_sources={card.object_id for card in cards},
        spend_context=_spend_context(host, seat, source, ability),
    ):
        raise GameRuleError("The selected artifacts cannot also pay mana for the activation")
