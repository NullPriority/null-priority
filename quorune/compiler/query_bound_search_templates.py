from __future__ import annotations

"""Exact basic-land searches whose maximum comes from an existing public quantity."""

from . import regex_working_set as re
from .live_battlefield_quantities import resolution_quantity
from ..query_effect_amount_model import (
    PublicQueryAmountSpec, controlled_creature_power_search_amount, controller_speed_search_amount,
)
from ..library_search_model import QueryBoundLibrarySearchSpec


def query_bound_library_search_template(text):
    normalized=' '.join(text.strip().split())
    if normalized.casefold() == (
        "search your library for up to x plains cards, where x is the number of players who control "
        "more lands than you. reveal those cards, put them into your hand, then shuffle."
    ):
        from ..live_battlefield_quantity_model import MORE_LANDS_QUANTITY

        return QueryBoundLibrarySearchSpec(PublicQueryAmountSpec(MORE_LANDS_QUANTITY), "hand", True, False)
    from ..native_rules import native
    native_controlled_land_mana_value_search = native.native_controlled_land_mana_value_search

    if native_controlled_land_mana_value_search(normalized):
        from ..rules.controlled_land_mana_value_search import ControlledLandManaValueSearch

        return ControlledLandManaValueSearch()
    match=re.fullmatch(r'Search your library for up to X basic land cards, where X is '
        r'(?P<quantity>.+?)(?:,|\.) (?P<placement>.+)',normalized,re.I)
    if match is None:return None
    placement=match['placement']
    if re.fullmatch(r'put (?:them|those cards) onto the battlefield tapped, then shuffle\.',placement,re.I):
        destination,reveal,tapped='battlefield',False,True
    elif re.fullmatch(r'Reveal those cards, put them into your hand, then shuffle\.',placement,re.I):
        destination,reveal,tapped='hand',True,False
    else:return None
    if match['quantity'].casefold() == 'the greatest power among creatures you control':
        amount = controlled_creature_power_search_amount()
    elif match['quantity'].casefold() == 'the number of different powers among creatures you control':
        amount = controlled_creature_power_search_amount("distinct_count")
    elif match['quantity'].casefold() == 'your speed':
        amount = controller_speed_search_amount()
    else:
        quantity = resolution_quantity(match['quantity'], source_name='Source', complete_value=True)
        if quantity is None:
            return None
        amount = PublicQueryAmountSpec(quantity)
    try:return QueryBoundLibrarySearchSpec(amount,destination,reveal,tapped)
    except ValueError:return None
