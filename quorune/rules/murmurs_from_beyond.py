"""Murmurs from Beyond: reveal top 3, opponent picks 1 -> graveyard, rest -> hand."""

from __future__ import annotations

from ..rules.influence import opponents_for


CAPABILITY = "library.reveal_top_opponent_chooses_one_graveyard"
OPERATION = "murmurs_from_beyond_split"
MECHANIC = "reveal-top-opponent-chooses-one-graveyard"
HANDLER_ID = "choice.library.murmurs-from-beyond-split.v1"
DEPENDENCIES = (
    CAPABILITY,
    "zone.change.destination_replacement",
)


def effect_spec(*, count: int = 3) -> dict[str, object]:
    return {
        "op": OPERATION,
        "schema_version": 1,
        "player": "$controller",
        "controller": "$controller",
        "count": count,
        "stage": "start",
    }


def is_closed_opponent_reveal_split_program(program) -> bool:
    if (len(program.effects) != 1 or program.effects[0].get("op") != OPERATION
            or (program.event, program.active_zone) != ("resolve", "stack")
            or not program.ability_id.startswith("spell:") or program.handlers
            or program.target_schema is not None or program.event_condition is not None
            or program.cost_schema is not None or MECHANIC not in program.coverage
            or not set(DEPENDENCIES).issubset(program.capability_dependencies)):
        return False
    effect = program.effects[0]
    if type(effect.get("schema_version")) is not int:
        return False
    return type(effect.get("count")) is int and effect == effect_spec()


def opponents_list(query, controller: str) -> tuple[str, ...]:
    team_groups = getattr(query, "team_groups", None)
    if team_groups:
        return opponents_for(query.active_seats, controller, tuple(tuple(g) for g in team_groups))
    return tuple(seat for seat in query.active_seats if seat != controller)


def reveal_top_cards(host, *, controller: str, count: int) -> tuple[str, ...]:
    """Reveal up to the top count cards of controller's library publicly and return their refs."""
    library = host.state.players[controller].zones["library"]
    top_ids = list(reversed(library[-count:])) if count > 0 and library else []
    refs: list[str] = []
    for oid in top_ids:
        card = host.state.cards.get(oid)
        if card is not None and card.zone == "library":
            card.known_to = list(host.active_seats)
            card.revealed_to = list(host.active_seats)
            refs.append(card.ref)
    return tuple(refs)
