"""Observe another controlled historic entrant using its live battlefield characteristics."""

from ..object_query import object_matches_query
from ..object_query_union import historic_permanent_receiver_query


def matches_historic_entry(host, source, event, context):
    if event != "permanent.enter" or not context.get("card") or context["card"] == source.ref:
        return False
    card = host._resolve_object(source.controller, context["card"], zones={"battlefield"})
    if card.object_id == source.object_id or card.controller != source.controller or card.phased_out:
        return False
    row = host._public_object_query_result(card)
    return row.mana_value >= 3 and object_matches_query(row, historic_permanent_receiver_query())
