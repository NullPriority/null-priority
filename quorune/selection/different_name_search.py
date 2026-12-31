from __future__ import annotations

"""Validate rules names before a private search result can move or reveal."""

from ..carddb_characteristics import different_rules_names, library_card_rules_names
from ..errors import GameRuleError
from ..library_search_model import (
    DIFFERENT_NAME_SEARCH_FIELD, DISTINCT_AURA_SEARCH_SELECTOR, DISTINCT_DRAGON_EXCLUDED_NAME_FIELD,
)
from ..replacement.immutable import FrozenMap


def validate_search_different_names(host, effect, cards):
    if effect.get(DIFFERENT_NAME_SEARCH_FIELD) is True:
        if effect.get("destination") == "battlefield":
            description = "basic land or Town cards"
        elif DISTINCT_DRAGON_EXCLUDED_NAME_FIELD in effect.get("selector", {}):
            description = "Dragon cards"
        elif FrozenMap(effect.get("selector", {})) == DISTINCT_AURA_SEARCH_SELECTOR:
            description = "Aura cards"
        else:
            description = "creature cards"
        require_distinct_search_card_names(host, cards, description=description)


def require_distinct_search_card_names(host, cards, *, description="cards"):
    groups = []
    for card in cards:
        record = host.card_record(card)
        if card.zone != "library" or record is None:
            raise GameRuleError("Different-name search requires the original library cards")
        groups.append(library_card_rules_names(record))
    if not different_rules_names(*groups):
        raise GameRuleError(f"Choose {description} with different names")
