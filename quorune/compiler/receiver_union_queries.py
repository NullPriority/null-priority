"""Materialize native receiver grammar with the incumbent Python query types."""

from __future__ import annotations

from dataclasses import replace

from ..creature_subtypes import canonical_creature_subtype_surface
from ..native_rules import native
from ..object_predicate import ObjectQuerySpec
from ..object_query_union import historic_creature_receiver_query
from ..type_subtype_vocabulary import MOUNT_VEHICLE_SUBTYPES


def fixed_receiver_union_subject(subject: str) -> tuple[str, ObjectQuerySpec, bool] | None:
    return native.compile_fixed_receiver_union(
        " ".join(subject.casefold().split()),
        MOUNT_VEHICLE_SUBTYPES,
        canonical_creature_subtype_surface,
        ObjectQuerySpec,
        historic_creature_receiver_query,
    )


def characteristic_quantity_union(text: str, *, zone: str) -> ObjectQuerySpec | None:
    return native.compile_characteristic_receiver_union(
        text, zone, canonical_creature_subtype_surface, ObjectQuerySpec,
    )


def relative_characteristic_quantity_query(text: str, *, compile_descriptor):
    return native.compile_relative_characteristic_receiver(text, compile_descriptor, replace)
