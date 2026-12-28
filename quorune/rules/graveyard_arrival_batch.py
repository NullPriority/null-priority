"""Reject any noncanonical arrival descriptor before selection."""

from ..object_predicate import ObjectQuerySpec


def valid_arrival_batch(spec) -> bool:
    if (spec.origin.value != "graveyard" or spec.target_refs is not None
            or spec.battlefield_tapped or spec.relation_axis.value != "owner"):
        return False
    if spec.destination.value == "hand":
        return (spec.seat_relation.value == "actor" and spec.battlefield_controller is None
                and spec.query in (
                    ObjectQuerySpec(zones=("graveyard",), token=False),
                    ObjectQuerySpec(zones=("graveyard",), types_any=("creature",), token=False),
                ))
    if spec.seat_relation.value == "actor":
        return (spec.destination.value == "battlefield" and spec.battlefield_controller is not None
                and spec.battlefield_controller.value == "actor" and spec.query == _owned_query())
    return (spec.destination.value == "battlefield" and spec.seat_relation.value == "any"
            and spec.battlefield_controller.value == "actor"
            and spec.query == ObjectQuerySpec(zones=("graveyard",), types_any=("creature",), token=False))


def _owned_query():
    return ObjectQuerySpec(zones=("graveyard",), types_any=("artifact", "creature"), token=False)


def owned_permanent_arrivals():
    from ..public_zone_moves import (
        ARRIVAL_BATCH_VERSION, PublicBattlefieldController, PublicZoneDestination,
        PublicZoneMoveSetSpec, PublicZoneOrigin, PublicZoneRelationAxis, PublicZoneSeatRelation,
    )

    return PublicZoneMoveSetSpec(
        query=_owned_query(), origin=PublicZoneOrigin.GRAVEYARD,
        destination=PublicZoneDestination.BATTLEFIELD, relation_axis=PublicZoneRelationAxis.OWNER,
        seat_relation=PublicZoneSeatRelation.ACTOR, battlefield_controller=PublicBattlefieldController.ACTOR,
        schema_version=ARRIVAL_BATCH_VERSION,
    )
