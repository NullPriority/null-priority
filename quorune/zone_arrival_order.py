"""Apply final library and graveyard order after simultaneous moves."""

from .library_order_model import BattlefieldBottomOrder, LibraryArrivalOrder
from .rules.graveyard_arrival_order import place_ordered_graveyard_arrivals


def commit_zone_arrival_order(state, snapshots, library_order, library_owner, graveyard_orders, *, commit_library):
    if isinstance(library_order, BattlefieldBottomOrder):
        arrivals = {}
        for card, _ in snapshots:
            if card.zone == "library":
                arrivals.setdefault(card.owner, []).append(card)
        for owner, cards in arrivals.items():
            commit_library(
                state.players[owner].zones["library"],
                LibraryArrivalOrder(owner, "bottom", library_order.members), cards,
            )
    elif library_order is not None:
        commit_library(
            state.players[library_owner].zones["library"], library_order,
            (card for card, _ in snapshots),
        )
    if graveyard_orders is not None:
        for group, refs in zip(graveyard_orders.groups, graveyard_orders.choices, strict=True):
            graveyard = state.players[group.owner].zones["graveyard"]
            graveyard[:] = place_ordered_graveyard_arrivals(graveyard, group, refs)
