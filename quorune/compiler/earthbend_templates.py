from __future__ import annotations

"""Closed Earthbend instructions over the shared land-target and quantity grammar."""

from . import regex_working_set as re

from ..earthbend_model import EARTHBEND_MECHANIC, EARTHBEND_OPERATION
from ..query_effect_amount_model import PublicQueryAmountSpec
from .direct_target import direct_permanent_target_spec
from .fixed_numbers import FIXED_COUNT_PATTERN, fixed_number
from .live_battlefield_quantities import resolution_quantity


_FIXED = re.compile(r"(?:you )?earthbend (?P<amount>0|[1-9][0-9]*)\.?", re.I)
_QUERY = re.compile(
    r"(?:you )?earthbend X, where X is (?P<twice>twice )?the number of (?P<subject>.+?)\.?",
    re.I,
)
_REPEATED = re.compile(
    rf"(?:you )?earthbend (?P<first>0|[1-9][0-9]*), then earthbend (?P<second>0|[1-9][0-9]*)"
    rf"(?:\. You gain (?P<life>{FIXED_COUNT_PATTERN}) life)?\.?",
    re.I,
)
_LINKED_BASIC_TYPE = re.compile(
    r"(?P<action>(?:You )?Earthbend (?:0|[1-9][0-9]*|X, where X is the number of cards in your hand))\. "
    r"That land becomes (?P<type>a (?:Plains|Swamp|Mountain|Forest)|an Island) "
    r"in addition to its other types\.", re.I,
)
_LINKED_UNTAP = re.compile(r"(?P<action>.+), then untap that land\.?", re.I)
_TAPPED_BASIC_SEARCH = "Search your library for a basic land card, put it onto the battlefield tapped, then shuffle."
_LINKED_BASIC_SEARCH = re.compile(
    r"(?P<action>Earthbend (?:0|[1-9][0-9]*))\. Then " + re.escape(_TAPPED_BASIC_SEARCH), re.I,
)
EARTHBEND_GROUP_TARGETS = ("$target_group.target_0.0", "$target_group.target_1.0")


def earthbend_target_schema() -> dict:
    return direct_permanent_target_spec("target land you control").to_target_schema()


def repeated_earthbend_target_schema() -> dict:
    return {"groups": [{"id": f"target_{index}", **earthbend_target_schema()} for index in range(2)]}


def earthbend_tapped_basic_search():
    from .library_search_templates import fixed_library_search_effect_template

    search = fixed_library_search_effect_template(_TAPPED_BASIC_SEARCH)
    return search.compiled() if search is not None else None


def _repeated_earthbend(match):
    effects = tuple(
        {"op": EARTHBEND_OPERATION, "target": target, "amount": int(match[role])}
        for target, role in zip(EARTHBEND_GROUP_TARGETS, ("first", "second"), strict=True)
    )
    mechanics = (EARTHBEND_MECHANIC, "cr-115-targets")
    if match["life"] is not None:
        life = fixed_number(match["life"])
        if type(life) is not int or life < 1:
            return None
        effects += ({"op": "life", "player": "$controller", "delta": life},)
        mechanics += ("cr-119-life",)
    return "repeated-earthbend-v1", effects, repeated_earthbend_target_schema(), mechanics


def controller_counter_earthbend_result(binding, body):
    from ..rules.controller_public_counter_amount import (
        ControllerPublicCounterCount, controller_public_counter_count_attack_condition,
    )

    if ((binding.event.value, binding.variant, binding.active_zone) != ("creature.attacks", "controller_attack_batch", "battlefield")
            or binding.event_condition != controller_public_counter_count_attack_condition() or body != binding.body):
        return None
    query = _QUERY.fullmatch(" ".join(body.split()))
    count = re.fullmatch(r"(?P<counter>[a-z]+) counters you have", query["subject"], re.I) if query else None
    if count is None:
        return None
    try:
        amount = ControllerPublicCounterCount(count["counter"].casefold(), coefficient=2 if query["twice"] else 1)
    except ValueError:
        return None
    effect = {"op": EARTHBEND_OPERATION, "target": "$target.0", "amount": amount.to_dict()}
    return "earthbend-controller-public-counter-count-v1", (effect,), earthbend_target_schema(), (
        EARTHBEND_MECHANIC, "cr-115-targets",
    )


def earthbend_effect_template(text: str, *, source_name: str):
    normalized = " ".join(text.split())
    if repeated := _REPEATED.fullmatch(normalized):
        return _repeated_earthbend(repeated)
    basic_type = _LINKED_BASIC_TYPE.fullmatch(normalized)
    if basic_type is not None:
        normalized = basic_type["action"]
    untap = _LINKED_UNTAP.fullmatch(normalized)
    if untap is not None:
        normalized = untap["action"]
    search_link = _LINKED_BASIC_SEARCH.fullmatch(normalized)
    if search_link is not None:
        normalized = search_link["action"]
    if fixed := _FIXED.fullmatch(normalized):
        amount = int(fixed["amount"])
    elif query := _QUERY.fullmatch(normalized):
        quantity = resolution_quantity(query["subject"], source_name=source_name)
        if quantity is None:
            return None
        try:
            amount = PublicQueryAmountSpec(quantity, coefficient=2 if query["twice"] else 1).to_dict()
        except ValueError:
            return None
    else:
        return None
    effects = ({"op": EARTHBEND_OPERATION, "target": "$target.0", "amount": amount},)
    mechanics = (EARTHBEND_MECHANIC, "cr-115-targets")
    if untap is not None:
        effects += ({"op": "untap", "card": "$target.0"},)
        mechanics += ("tap-and-untap",)
    if basic_type is not None:
        from .target_land_type_templates import fixed_target_land_type_template

        additive = fixed_target_land_type_template(
            f"Target land you control becomes {basic_type['type']} in addition to its other types."
        )
        if additive is None or additive[2] != earthbend_target_schema():
            return None
        return (
            "earthbend-then-add-basic-land-type-v1", (*effects, *additive[1]),
            earthbend_target_schema(), tuple(dict.fromkeys((*mechanics, *additive[3]))),
        )
    if search_link is not None:
        compiled_search = earthbend_tapped_basic_search()
        if compiled_search is None:
            return None
        _, search_effects, _, search_mechanics = compiled_search
        return "earthbend-then-basic-land-search-v1", (*effects, *search_effects), earthbend_target_schema(), (
            *mechanics, *search_mechanics,
        )
    return (
        "targeted-earthbend-v1",
        effects,
        earthbend_target_schema(),
        mechanics,
    )
