"""Versioned face-down characteristics and departure reveals."""


FACE_DOWN_DEPARTURE_REVEAL_VERSION = 1


def face_down_characteristics_version(value):
    if value is None:return None
    if type(value) is not int or value!=1:
        raise ValueError('Unsupported face-down characteristic version')
    return value


def face_down_characteristics_mode(host):
    return face_down_characteristics_version(getattr(getattr(host,'state',None),'face_down_characteristics_version',None))


def face_down_departure_reveal_version(value):
    if value is not None and (type(value) is not int or value != FACE_DOWN_DEPARTURE_REVEAL_VERSION):
        raise ValueError("Unsupported face-down departure reveal version")
    return value


def reveals_face_down_departure(state, card, destination):
    """Bind the moving card's identity before the zone transition clears its status."""
    version = face_down_departure_reveal_version(getattr(state, "face_down_departure_reveal_version", None))
    if (version and card.zone in ("battlefield", "stack") and card.is_card_object
            and type(card.face_down) is not bool):
        raise ValueError("Malformed departure status")
    required = (
        card.zone in ("battlefield", "stack") and destination not in (card.zone, "battlefield")
        and card.face_down and card.is_card_object
        and version == FACE_DOWN_DEPARTURE_REVEAL_VERSION
    )
    if required:
        from .morph import validate_retained_face_down_status

        if type(destination) is not str or not destination.strip():
            raise ValueError("A departure reveal requires a destination")
        validate_retained_face_down_status(card)
    return bool(required)


def reveal_face_down_results(host, *, departing):
    """CR 708.9. Collect and validate every identity before publishing any."""
    state = host.state
    if not face_down_departure_reveal_version(getattr(state, "face_down_departure_reveal_version", None)):
        return
    if departing is None and state.game_over is not True:
        raise ValueError("Global disclosure requires a terminal outcome")
    from collections.abc import Mapping

    if isinstance(departing, (str, bytes, bytearray, Mapping)):
        raise ValueError("Departure must identify a collection of seats")
    seats = None if departing is None else tuple(departing)
    if seats is not None and any(type(seat) is not str or not seat.strip() for seat in seats):
        raise ValueError("Invalid departing seat")
    owners = None if seats is None else frozenset(seats)
    if owners is not None and len(owners) != len(seats):
        raise ValueError("Duplicate departing seat")
    roster = getattr(state, "players", None)
    if owners is not None and roster is not None and not owners.issubset(roster):
        raise ValueError("Unknown departing seat")
    reveals = {}
    references = set()

    def collect(card):
        if (owners is None or card.owner in owners) and reveals_face_down_departure(state, card, "outside"):
            if any(type(value) is not str or not value.strip()
                   for value in (card.object_id, card.ref, card.owner, card.printed_name)):
                raise ValueError("Invalid face-down departure identity")
            if roster is not None and card.owner not in roster:
                raise ValueError("Unknown face-down owner")
            if card.object_id in reveals or card.ref in references:
                raise ValueError("Duplicate face-down departure identity")
            references.add(card.ref)
            reveals[card.object_id] = card

    for object_id, card in state.cards.items():
        if card.zone not in ("battlefield", "stack"):
            continue
        if object_id != card.object_id:
            raise ValueError("Duplicate or Detached departure identity")
        storage = getattr(card, "permanent_composition", None)
        if storage is not None:
            from .composition_departure_commit import _physical_cards

            storage.validate_carrier(card)
            physical = _physical_cards(card, storage)
            if len(physical) != len(storage.parts) or len(physical) != len(storage.topology.components):
                raise ValueError("Incomplete or duplicate departure components")
            for part in physical.values():
                collect(part)
        else:
            # A composed carrier may be synthetic or retain a different part's
            # identity. Only the physical snapshots above represent its cards.
            collect(card)

    for card in sorted(reveals.values(), key=lambda c: (c.owner, c.ref, c.object_id)):
        host._log(
            card.owner, "card.reveal", f"{card.owner} revealed {card.printed_name}.",
            {"player": card.owner, "object": card.ref, "card": card.printed_name,
             "reason": "face_down_game_end" if owners is None else "face_down_owner_left"},
            changed_objects=[card.object_id], changed_players=[card.owner],
        )
