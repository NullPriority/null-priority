"""Resolve a non-target opponent choice against current public land counts."""
from ..continuous_effect_model import Layer
from ..errors import GameRuleError
from ..player_maximum import current_player_metric_values
from ..player_maximum_model import PlayerMaximumSpec


def land_surpluses(host, controller):
    counts = dict(current_player_metric_values(
        host.state, PlayerMaximumSpec("land_count"),
        public_object_resolver=lambda card: host._public_object_query_result(card, _maximum_layer=Layer.COLOR),
    ))
    if controller not in counts:
        raise GameRuleError("Land comparison requires an active controller")
    own = counts[controller]
    return {seat: count - own for seat, count in counts.items() if count > own}


def plains_search_destinations(host, controller, opponent, selected, options):
    differences = land_surpluses(host, controller)
    if not differences and opponent is None:
        limit = 0
    elif type(opponent) is str and opponent in differences:
        limit = differences[opponent]
    else:
        raise GameRuleError("Choose a current opponent controlling more lands")
    refs = tuple(card.ref for card in selected)
    if len(refs) > limit or len(set(refs)) != len(refs) or not set(refs) <= options:
        raise GameRuleError("Invalid Plains search allocation")
    from ..characteristic_evaluation import type_parts
    for card in selected:
        data = host._effective_card_data(card)
        _, subtypes, _ = type_parts(str(data.get("type_line") or ""))
        if card.zone != "library" or card.owner != controller or "plains" not in subtypes:
            raise GameRuleError("Expected a current Plains card in your library")
    return tuple("hand" if index else "battlefield" for index in range(len(refs)))
