"""Use native object-payment legality and movement for Ward sacrifices."""

from __future__ import annotations

from dataclasses import replace
from functools import partial

from ..fixed_effect_payment import FixedEffectPaymentSpec
from ..object_predicate import ObjectQuerySpec
from ..replacement.immutable import FrozenMap
from ..rules.repeated_object_payment import REPEATED_OBJECT_PAYMENT_VERSION
from ..rules.ward_sacrifice import ward_sacrifice_is_eligible
from ..trigger_participation import WardSacrificeScope
from .fixed_effect_payment import complete_fixed_payment_cost, prepare_fixed_payment_cost


_MULTI_COSTS = {
    WardSacrificeScope.TWO_PERMANENTS: (2, "two permanents"),
    WardSacrificeScope.THREE_PERMANENTS: (3, "three permanents"),
    WardSacrificeScope.THREE_NONLAND_PERMANENTS: (3, "three nonland permanents"),
}


def _cost(payer, scope):
    excluded = ("land",) if scope is WardSacrificeScope.THREE_NONLAND_PERMANENTS else ()
    predicate = ObjectQuerySpec(zones=("battlefield",), controller=payer, excluded_types=excluded)
    if scope in _MULTI_COSTS:
        amount, _label = _MULTI_COSTS[scope]
        return FixedEffectPaymentSpec(
            "sacrifice", amount=amount, predicate=predicate, schema_version=REPEATED_OBJECT_PAYMENT_VERSION,
        )
    return FixedEffectPaymentSpec("sacrifice", predicate=predicate)


def prepare_ward_sacrifice(effect, context, scope):
    requirement = partial(ward_sacrifice_is_eligible, scope, payer=context.actor)
    prepared = prepare_fixed_payment_cost(_cost(context.actor, scope), effect, context, object_filter=requirement)
    request = prepared.request
    if scope in _MULTI_COSTS:
        _amount, label = _MULTI_COSTS[scope]
    elif scope is WardSacrificeScope.LEGENDARY_ARTIFACT_OR_CREATURE:
        label = "one legendary artifact or legendary creature"
    elif scope is WardSacrificeScope.PERMANENT:
        label = "one permanent"
    else:
        label = "one eligible permanent"
    return replace(prepared, request=replace(
        request,
        prompt=f"Sacrifice {label} to pay Ward, or choose none to decline.",
        public_context=FrozenMap({**dict(request.public_context), "target_stack": effect["stack"]}),
    ))


def complete_ward_sacrifice(effect, response, query, scope, *, payer):
    requirement = partial(ward_sacrifice_is_eligible, scope, payer=payer)
    return complete_fixed_payment_cost(_cost(payer, scope), effect, response, query, object_filter=requirement)
