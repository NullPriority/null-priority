from __future__ import annotations

"""Closed, versioned selection of a simultaneous private hand-entry group."""

from dataclasses import dataclass
from typing import Any, Mapping

from .hand_entry_queries import PERMANENT_TYPES
from .object_predicate import ObjectQuerySpec


PRIVATE_HAND_COLLECTION_CAPABILITY = "zone.move.private_hand_collection"
PRIVATE_HAND_TYPE_SLOTS_CAPABILITY = "zone.move.private_hand_type_slots"
PRIVATE_HAND_SEVEN_PERMANENTS_VERSION = 3
PRIVATE_HAND_THREE_TAPPED_LANDS_VERSION = 4
PRIVATE_HAND_ATTACK_LIMIT_VERSION = 5
PRIVATE_HAND_COLLECTION_OPERATION = "put_cards_from_hand"
SELECTED_HAND_ENTRY_OPERATION = "move_selected_hand_cards"
PRIVATE_HAND_COLLECTION_MECHANICS = ("fixed-private-hand-entry", "fixed-public-zone-move")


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
    resolving_attack: tuple[str, str, str] | None = None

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
        if self.resolving_attack is not None:
            if (type(self.resolving_attack) is not tuple or len(self.resolving_attack) != 3
                    or any(type(value) is not str or not value for value in self.resolving_attack)
                    or self.one_of_each or self.tapped is not True
                    or self.query != private_hand_collection_query("land")
                    or type(self.maximum) is not int or self.maximum < 1):
                raise ValueError("An attack limit requires a resolving controller, stack, program and tapped lands")
            return
        if self.one_of_each and (self.maximum != 2 or self.tapped):
            raise ValueError("Separate creature and land slots require up to two untapped entries")
        if self.maximum is not None and (type(self.maximum) is not int or self.maximum not in (2, 3, 7)):
            raise ValueError("Private hand collection requires a closed printed maximum")
        if self.maximum == 3 and (self.query != private_hand_collection_query("land") or not self.tapped):
            raise ValueError("Up to three hand entries require the tapped land-card selection")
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
        if self.resolving_attack is not None:
            return {"schema_version": PRIVATE_HAND_ATTACK_LIMIT_VERSION, "query": self.query.canonical_dict(),
                    "maximum": self.maximum, "tapped": self.tapped,
                    "resolving_attack": list(self.resolving_attack)}
        version = {3: PRIVATE_HAND_THREE_TAPPED_LANDS_VERSION, 7: PRIVATE_HAND_SEVEN_PERMANENTS_VERSION}.get(
            self.maximum, 2 if self.one_of_each else 1,
        )
        return {"schema_version": version, "query": self.query.canonical_dict(),
                "maximum": self.maximum, "tapped": self.tapped}

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> PrivateHandCollectionSpec:
        if (isinstance(value, Mapping) and type(value.get("schema_version")) is int
                and value["schema_version"] == PRIVATE_HAND_ATTACK_LIMIT_VERSION):
            if (set(value) != {"schema_version", "query", "maximum", "tapped", "resolving_attack"}
                    or not isinstance(value["resolving_attack"], (list, tuple))):
                raise ValueError("The land choice requires its complete resolving attack")
            return cls(ObjectQuerySpec.from_dict(value["query"]), value["maximum"], value["tapped"],
                       resolving_attack=tuple(value["resolving_attack"]))
        if (not isinstance(value, Mapping)
                or set(value) != {"schema_version", "query", "maximum", "tapped"}
                or type(value["schema_version"]) is not int
                or value["schema_version"] not in (
                    1, 2, PRIVATE_HAND_SEVEN_PERMANENTS_VERSION, PRIVATE_HAND_THREE_TAPPED_LANDS_VERSION,
                )
                or (value["schema_version"] == PRIVATE_HAND_THREE_TAPPED_LANDS_VERSION) != (value["maximum"] == 3)
                or (value["schema_version"] == PRIVATE_HAND_SEVEN_PERMANENTS_VERSION) != (value["maximum"] == 7)):
            raise ValueError("Private hand collection requires its complete versioned selection")
        return cls(ObjectQuerySpec.from_dict(value["query"]), value["maximum"], value["tapped"],
                   one_of_each=value["schema_version"] == 2)


def decode_private_hand_collection(effect: Mapping[str, Any], *, actor: str = "$controller"):
    if (not isinstance(effect, Mapping) or set(effect) != {"op", "player", "selection"}
            or effect["op"] != PRIVATE_HAND_COLLECTION_OPERATION or effect["player"] != actor):
        raise ValueError("Private hand collection effect is malformed")
    spec = PrivateHandCollectionSpec.from_dict(effect["selection"])
    if spec.resolving_attack is not None and (actor == "$controller" or spec.resolving_attack[0] != actor):
        raise ValueError("Only a resolved attack may supply a dynamic land limit")
    return spec
