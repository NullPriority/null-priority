"""Hostile Negotiations: exile top 3+3 into face-down piles, reveal one, opponent picks, lose life."""

from __future__ import annotations

from ..rules.influence import opponents_for


CAPABILITY = "library.exile_two_face_down_piles_opponent_choice"
OPERATION = "hostile_negotiations_piles"
MECHANIC = "exile-two-face-down-piles-opponent-choice"
HANDLER_ID = "choice.library.hostile-negotiations-piles.v1"
DEPENDENCIES = (
    CAPABILITY,
    "permanent.exile.effect",
    "life.change.effect",
    "zone.change.destination_replacement",
)


def effect_spec(*, pile_size: int = 3, life_loss: int = 3) -> dict[str, object]:
    return {
        "op": OPERATION,
        "schema_version": 1,
        "player": "$controller",
        "controller": "$controller",
        "pile_size": pile_size,
        "life_loss": life_loss,
        "stage": "start",
    }


def opponents_list(query, controller: str) -> tuple[str, ...]:
    team_groups = getattr(query, "team_groups", None)
    if team_groups:
        return opponents_for(query.active_seats, controller, tuple(tuple(g) for g in team_groups))
    return tuple(seat for seat in query.active_seats if seat != controller)


def resolve_hostile_negotiations_exile(host, *, controller: str, pile_size: int):
    """Exile top pile_size cards into pile_1 and next pile_size into pile_2 face-down (private to controller)."""
    library = host.state.players[controller].zones["library"]
    pile_1_ids = list(reversed(library[-pile_size:])) if pile_size > 0 and library else []
    remaining_len = len(library) - len(pile_1_ids)
    pile_2_ids = (
        list(reversed(library[max(0, remaining_len - pile_size):remaining_len]))
        if pile_size > 0 and remaining_len > 0
        else []
    )
    all_ids = pile_1_ids + pile_2_ids
    if not all_ids:
        return (), ()
    from ..zone_transitions import ZoneTransitionOwner

    ZoneTransitionOwner(host).move_cards_simultaneously(
        [(oid, "exile") for oid in all_ids],
        reason="Hostile Negotiations",
    )
    pile_1_refs: list[str] = []
    pile_2_refs: list[str] = []
    for oid in pile_1_ids:
        c = host.state.cards.get(oid)
        if c is not None and c.zone == "exile":
            c.face_down = True
            c.known_to = [controller]
            c.revealed_to = [controller]
            pile_1_refs.append(c.ref)
    for oid in pile_2_ids:
        c = host.state.cards.get(oid)
        if c is not None and c.zone == "exile":
            c.face_down = True
            c.known_to = [controller]
            c.revealed_to = [controller]
            pile_2_refs.append(c.ref)
    return tuple(pile_1_refs), tuple(pile_2_refs)
