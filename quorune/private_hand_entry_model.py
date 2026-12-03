from __future__ import annotations

"""Closed, versioned selection of a simultaneous private hand-entry group."""

from dataclasses import dataclass
from typing import Any, Mapping

from .hand_entry_queries import PERMANENT_TYPES
from .object_predicate import ObjectQuerySpec


PRIVATE_HAND_COLLECTION_CAPABILITY = "zone.move.private_hand_collection"
PRIVATE_HAND_TYPE_SLOTS_CAPABILITY = "zone.move.private_hand_type_slots"
PRIVATE_HAND_SEVEN_PERMANENTS_VERSION = 3
PRIVATE_HAND_COLLECTION_OPERATION = "put_cards_from_hand"
SELECTED_HAND_ENTRY_OPERATION = "move_selected_hand_cards"
PRIVATE_HAND_COLLECTION_MECHANICS = ("fixed-private-hand-entry", "fixed-public-zone-move")
ANNOUNCED_LAND_ENTRY_VERSION = 4
ANNOUNCED_LAND_ENTRY_CAPABILITY = "zone.move.announced_land_collection"
ANNOUNCED_LAND_ENTRY_ZONES = ("hand", "graveyard")
ANNOUNCED_LAND_ENTRY_QUERY = ObjectQuerySpec(zones=ANNOUNCED_LAND_ENTRY_ZONES, types_all=("land",))


def private_hand_collection_query(subject: str) -> ObjectQuerySpec | None:
    subject = " ".join(subject.casefold().split())
    if subject in {"creature", "land"}:
        return ObjectQuerySpec(zones=("hand",), types_all=(subject,))
    if subject == "creature or land":
        return ObjectQuerySpec(zones=("hand",), types_any=("creature", "land"))
    if subject in {"permanent", "non-saga permanent"}:
        return ObjectQuerySpec(zones=("hand",), types_any=PERMANENT_TYPES,
                               excluded_subtypes=("saga",) if subject.startswith("non-") else ())
    return None


@dataclass(frozen=True, slots=True)
class PrivateHandCollectionSpec:
    query: ObjectQuerySpec
    maximum: int | None = None
    tapped: bool = False
    one_of_each: bool = False

    def __post_init__(self):
        if type(self.one_of_each) is not bool:
            raise ValueError("Private hand collection type policy must be boolean")
        subjects = ("creature or land",) if self.one_of_each else (
            "creature", "land", "permanent", "non-saga permanent",
        )
        if not isinstance(self.query, ObjectQuerySpec) or self.query not in tuple(
            private_hand_collection_query(subject) for subject in subjects
        ):
            raise ValueError("Private hand collection requires a closed hand predicate")
        if self.one_of_each and (self.maximum != 2 or self.tapped):
            raise ValueError("Separate creature and land slots require up to two untapped entries")
        if self.maximum is not None and (type(self.maximum) is not int or self.maximum not in (2, 7)):
            raise ValueError("Private hand collection requires a closed printed maximum")
        if self.maximum == 7 and (self.query != private_hand_collection_query("permanent") or self.tapped):
            raise ValueError("Up to seven hand entries require the untapped permanent-card selection")
        if type(self.tapped) is not bool:
            raise ValueError("Private hand collection tapped policy must be boolean")

    def card_type_limits(self, rows) -> tuple[dict[str, Any], ...]:
        if not self.one_of_each:
            return ()
        types = frozenset(self.query.types_any)
        return tuple(
            {"refs": [row.ref for row in rows if types.intersection(row.types) == {kind}], "maximum": 1}
            for kind in self.query.types_any
        )

    def to_dict(self) -> dict[str, Any]:
        version = PRIVATE_HAND_SEVEN_PERMANENTS_VERSION if self.maximum == 7 else 2 if self.one_of_each else 1
        return {"schema_version": version, "query": self.query.canonical_dict(),
                "maximum": self.maximum, "tapped": self.tapped}

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> PrivateHandCollectionSpec:
        if (not isinstance(value, Mapping)
                or set(value) != {"schema_version", "query", "maximum", "tapped"}
                or type(value["schema_version"]) is not int
                or value["schema_version"] not in (1, 2, PRIVATE_HAND_SEVEN_PERMANENTS_VERSION)
                or (value["schema_version"] == PRIVATE_HAND_SEVEN_PERMANENTS_VERSION) != (value["maximum"] == 7)):
            raise ValueError("Private hand collection requires its complete versioned selection")
        return cls(ObjectQuerySpec.from_dict(value["query"]), value["maximum"], value["tapped"],
                   one_of_each=value["schema_version"] == 2)


@dataclass(frozen=True, slots=True)
class AnnouncedLandEntryCollection:
    maximum: int

    def __post_init__(self) -> None:
        if type(self.maximum) is not int or self.maximum < 0:
            raise ValueError("Announced land entry requires its locked nonnegative maximum")

    @property
    def query(self) -> ObjectQuerySpec:
        return ANNOUNCED_LAND_ENTRY_QUERY

    @property
    def tapped(self) -> bool:
        return True

    def card_type_limits(self, rows):
        return ()

    def to_dict(self) -> dict[str, Any]:
        return {**announced_land_entry_selection(), "maximum": self.maximum}

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> AnnouncedLandEntryCollection:
        if not isinstance(value, Mapping):
            raise ValueError("Announced land entry requires its complete owned land selection")
        spec = cls(value.get("maximum"))
        validate_announced_land_entry_selection(value, maximum=spec.maximum)
        return spec


def announced_land_entry_selection() -> dict[str, Any]:
    from .query_effect_amount_model import CastXAmountSpec

    return {"schema_version": ANNOUNCED_LAND_ENTRY_VERSION, "query": ANNOUNCED_LAND_ENTRY_QUERY.canonical_dict(),
            "maximum": CastXAmountSpec().to_dict(), "tapped": True}


def validate_announced_land_entry_selection(value, *, maximum):
    from .replacement.immutable import FrozenMap

    expected = {**announced_land_entry_selection(), "maximum": maximum}
    if (not isinstance(value, Mapping) or type(value.get("schema_version")) is not int
            or value.get("tapped") is not True or FrozenMap(value) != FrozenMap(expected)
            or ObjectQuerySpec.from_dict(value["query"]) != ANNOUNCED_LAND_ENTRY_QUERY):
        raise ValueError("Announced land entry requires its complete owned land selection")


def uses_announced_land_entry_collection(effect) -> bool:
    if not isinstance(effect, Mapping) or effect.get("op") not in (
        PRIVATE_HAND_COLLECTION_OPERATION, SELECTED_HAND_ENTRY_OPERATION,
    ):
        return False
    selection = effect.get("selection")
    return isinstance(selection, Mapping) and selection.get("schema_version") == ANNOUNCED_LAND_ENTRY_VERSION


def collection_selection_from_dict(value):
    if isinstance(value, Mapping) and value.get("schema_version") == ANNOUNCED_LAND_ENTRY_VERSION:
        return AnnouncedLandEntryCollection.from_dict(value)
    return PrivateHandCollectionSpec.from_dict(value)


def entry_collection_matches(row, spec):
    from .object_query import object_matches_query

    return (not isinstance(spec, AnnouncedLandEntryCollection) or row.physical_card) and object_matches_query(row, spec.query)


def decode_private_hand_collection(effect: Mapping[str, Any], *, actor: str = "$controller", allow_announced=False):
    if (not isinstance(effect, Mapping) or set(effect) != {"op", "player", "selection"}
            or effect["op"] != PRIVATE_HAND_COLLECTION_OPERATION or effect["player"] != actor):
        raise ValueError("Private hand collection effect is malformed")
    if allow_announced:
        return collection_selection_from_dict(effect["selection"])
    return PrivateHandCollectionSpec.from_dict(effect["selection"])
