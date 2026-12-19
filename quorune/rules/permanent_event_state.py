"""Capture public state and completed battlefield statistics for occurrences."""
from ..characteristic_read_frames import characteristic_read_method
from ..object_query import exact_numeric_characteristic
from ..permanent_event_state_model import (
    PermanentEventState, PERMANENT_EVENT_STATE_KEY, ZONE_EVENT_NUMERICS_KEY,
    ZONE_EVENT_NUMERICS_VERSION, permanent_event_state_version,
)


def captured_permanent_event_state(host,card,characteristics=None):
    if (permanent_event_state_version(getattr(host.state,'permanent_event_state_version',None)) is None
            or card.zone!='battlefield' and not characteristics):return None
    if characteristics is not None and PERMANENT_EVENT_STATE_KEY in characteristics:
        return PermanentEventState.from_dict(characteristics[PERMANENT_EVENT_STATE_KEY])
    if card.zone!='battlefield':return None
    row=host._public_object_query_result(card)
    return PermanentEventState(row.tapped,row.attacking,row.blocking,row.enchanted,row.equipped,
        row.modified,row.monstrous_value is not None)


def permanent_event_characteristics(host,card,characteristics):
    facts=captured_permanent_event_state(host,card,characteristics)
    if facts is None:return characteristics
    return {**characteristics, PERMANENT_EVENT_STATE_KEY: facts.to_dict()}


def with_zone_event_numerics(host, card, characteristics):
    """Seal the subject's final statistics separately from its layer view."""
    if (card.zone != 'battlefield'
            or getattr(host.state, 'permanent_event_state_version', None) != ZONE_EVENT_NUMERICS_VERSION):
        return characteristics
    return {**characteristics, ZONE_EVENT_NUMERICS_KEY: {
        field: exact_numeric_characteristic(card, characteristics, field)
        for field in ('power', 'toughness')
    }}


@characteristic_read_method
def current_zone_event_characteristics(host,card):
    data = host._effective_card_data(card)
    if isinstance(data, dict) and "regeneration_sources" in data:
        data = {k: v for k, v in data.items() if k != "regeneration_sources"}
    captured = permanent_event_characteristics(host, card, data)
    return with_zone_event_numerics(host, card, captured)
