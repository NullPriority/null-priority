"""Lower two untargeted arrival clauses into closed public move sets."""

from ..native_rules import native
from ..object_predicate import ObjectQuerySpec
from ..public_zone_moves import (
    ARRIVAL_BATCH_VERSION, PublicBattlefieldController, PublicZoneDestination,
    PublicZoneMoveSetSpec, PublicZoneOrigin, PublicZoneRelationAxis, PublicZoneSeatRelation,
)


def arrival_batch_spec(normalized: str) -> PublicZoneMoveSetSpec | None:
    profile = native.graveyard_arrival_batch(normalized)
    if profile is None:
        return None
    relation, destination, controller, types = profile
    return PublicZoneMoveSetSpec(
        query=ObjectQuerySpec(zones=("graveyard",), types_any=tuple(types), token=False),
        origin=PublicZoneOrigin.GRAVEYARD,
        destination=PublicZoneDestination(destination),
        relation_axis=PublicZoneRelationAxis.OWNER,
        seat_relation=PublicZoneSeatRelation(relation),
        battlefield_controller=PublicBattlefieldController(controller) if controller else None,
        schema_version=ARRIVAL_BATCH_VERSION,
    )
