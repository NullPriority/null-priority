"""Bind one live land count to its ordinary targeted counter and keyword pair."""

from ..characteristic_fragments import CharacteristicQuantityScope, CharacteristicQuantitySpec
from ..object_predicate import ObjectQuerySpec
from ..query_effect_amount_model import PublicQueryAmountSpec
from ..replacement.immutable import FrozenMap


_COUNTS = CharacteristicQuantitySpec(
    CharacteristicQuantityScope.CONTROLLER_ZONE,
    query=ObjectQuerySpec(zones=("battlefield",), types_all=("land",)),
)
_COUNTER = {"op": "place_counters", "card": "$target.0", "counter": "+1/+1", "source": "$source"}
_TRAMPLE = {"op": "grant_keyword_until_end_of_turn", "card": "$target.0", "keyword": "Trample"}


def _typed_counter():
    return {**_COUNTER, "amount": PublicQueryAmountSpec(_COUNTS).to_dict()}


def is_target_land_count_counter_grant(effects):
    return tuple(map(FrozenMap, effects)) == (FrozenMap(_typed_counter()), FrozenMap(_TRAMPLE))


def target_land_count_counter_grant_template(text, *, compile_effect):
    if "lands you control" not in text.casefold():
        return None
    from ..native_rules import native
    native_target_land_count_counter_grant = native.native_target_land_count_counter_grant
    from .public_query_effect_amounts import PUBLIC_QUERY_EFFECT_AMOUNT_MECHANIC

    if not native_target_land_count_counter_grant(text):
        return None
    template, fixed, schema, mechanics = compile_effect(
        "Put a +1/+1 counter on target creature. It gains trample until end of turn."
    )
    if template is None or schema is None or tuple(fixed) != ({**_COUNTER, "amount": 1}, _TRAMPLE):
        return None
    return "target-land-count-counter-then-trample-v1", (_typed_counter(), _TRAMPLE), schema, (
        *mechanics, PUBLIC_QUERY_EFFECT_AMOUNT_MECHANIC,
    )
