"""One sealed simultaneous move of the already revealed original library prefixes."""

from collections.abc import Mapping
from dataclasses import dataclass

from ..graveyard_arrival_order_model import GraveyardArrivalOrders
from ..replacement.immutable import FrozenMap
from ..rules.library_selection import LibrarySelectionObjectIdentity
from .zone_move_intent import MoveObjectsSimultaneouslyIntent


INTENT_KIND = "opponent_land_prefix_move"


def prefix_identities(rows):
    if not isinstance(rows, (list, tuple)):
        raise ValueError("The public opponent prefixes must be an ordered collection")
    owners = set()
    result = []
    for row in rows:
        if (not isinstance(row, Mapping) or set(row) != {"owner", "rows"}
                or type(row["owner"]) is not str or not row["owner"] or row["owner"] in owners
                or not isinstance(row["rows"], (list, tuple))):
            raise ValueError("A public opponent prefix lost its unique owner and identities")
        owners.add(row["owner"])
        result.append((row["owner"], tuple(LibrarySelectionObjectIdentity.from_dict(card) for card in row["rows"])))
    return tuple(result)


@dataclass(frozen=True, slots=True)
class OpponentLandPrefixMoveIntent(MoveObjectsSimultaneouslyIntent):
    source_stack_ref: str = ""
    prefixes: tuple[FrozenMap, ...] = ()
    graveyard_orders: GraveyardArrivalOrders | None = None

    def __post_init__(self):
        MoveObjectsSimultaneouslyIntent.__post_init__(self)
        groups = prefix_identities(self.prefixes)
        rows = tuple(identity for _, group in groups for identity in group)
        if (type(self.source_stack_ref) is not str or not self.source_stack_ref or not groups or not rows
                or tuple(row.ref for row in rows) != self.object_refs
                or len({row.object_id for row in rows}) != len(rows)
                or self.actor in {owner for owner, _ in groups}
                or self.expected_zones != ("library",) or self.destination != "graveyard"
                or self.owned_only or self.controlled_only or self.transition_kind.value != "ordinary"
                or self.graveyard_orders is not None and (not isinstance(self.graveyard_orders, GraveyardArrivalOrders)
                    or self.graveyard_orders.current_group is not None)):
            raise ValueError("Opponent prefix movement changed its exact original public batch")
        object.__setattr__(self, "prefixes", tuple(FrozenMap(row) for row in self.prefixes))

    def identity(self):
        return {
            "actor": self.actor, "source_stack_ref": self.source_stack_ref, "reason": self.reason,
            "prefixes": [{"owner": owner, "rows": [row.to_dict() for row in rows]}
                         for owner, rows in prefix_identities(self.prefixes)],
            "orders": self.graveyard_orders.to_dict() if self.graveyard_orders is not None else None,
        }

    @classmethod
    def from_identity(cls, value, *, replacement_selections=()):
        if not isinstance(value, Mapping) or set(value) != {"actor", "source_stack_ref", "reason", "prefixes", "orders"}:
            raise ValueError("Opponent prefix movement needs its exact persisted identity")
        orders = GraveyardArrivalOrders.from_dict(value["orders"]) if value["orders"] is not None else None
        identities = prefix_identities(value["prefixes"])
        return cls(
            actor=value["actor"], object_refs=tuple(row.ref for _, rows in identities for row in rows),
            expected_zones=("library",), destination="graveyard", reason=value["reason"],
            replacement_selections=replacement_selections, source_stack_ref=value["source_stack_ref"],
            prefixes=tuple(FrozenMap(row) for row in value["prefixes"]), graveyard_orders=orders,
        )
