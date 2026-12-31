from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import AbstractSet, Any, Mapping

from .external_entry_state_model import PERMANENT_CARD_TYPES
from .target_numeric import TargetNumericCharacteristic, TargetNumericCharacteristicSpec, TargetNumericComparison
from .type_subtype_vocabulary import CARD_TYPES

EVENT_PLAYER_TARGET_REFERENCES = frozenset({
    '$context.stack_controller',
    '$context.defending_player', '$context.target', '$context.player', '$context.defender',
})


def _values(value: Any, *, field_name: str) -> tuple[str, ...]:
    if not isinstance(value, (list, tuple)) or any(
        type(item) is not str or not item.strip() for item in value
    ):
        raise ValueError(
            f"Target characteristic form {field_name} must be an array of "
            "nonempty strings"
        )
    normalized = tuple(sorted(item.strip().casefold() for item in value))
    if len(normalized) != len(set(normalized)):
        raise ValueError(
            f"Target characteristic form {field_name} must be unique"
        )
    return normalized


@dataclass(frozen=True, slots=True)
class TargetCharacteristicForm:
    """One closed characteristic alternative in a target query."""

    types_all: tuple[str, ...] = ()
    subtypes_any: tuple[str, ...] = ()
    supertypes_any: tuple[str, ...] = ()
    supertypes_none: tuple[str, ...] = ()
    keywords_all: tuple[str, ...] = ()
    subtypes_none: tuple[str, ...] = ()
    numeric_characteristic: TargetNumericCharacteristicSpec | None = None
    black: bool | None = None

    def __post_init__(self) -> None:
        for field_name in ("types_all", "subtypes_any", "supertypes_any", "supertypes_none", "keywords_all", "subtypes_none"):
            object.__setattr__(
                self,
                field_name,
                _values(getattr(self, field_name), field_name=field_name),
            )
        if any(kind not in CARD_TYPES for kind in self.types_all):
            raise ValueError("A target alternative requires a recognized card type")
        numeric = self.numeric_characteristic
        if self.black is not None and (
            type(self.black) is not bool or self.types_all != ("creature",) or numeric is not None
            or self.subtypes_any or self.subtypes_none or self.supertypes_any or self.supertypes_none or self.keywords_all
        ):
            raise ValueError("A black or nonblack alternative requires a creature and an explicit boolean")
        if numeric is not None and (
            not isinstance(numeric, TargetNumericCharacteristicSpec)
            or numeric.characteristic is not TargetNumericCharacteristic.POWER
            or numeric.comparison is not TargetNumericComparison.AT_LEAST
            or self.types_all != ("creature",)
            or self.subtypes_any or self.subtypes_none or self.supertypes_any or self.supertypes_none or self.keywords_all
        ):
            raise ValueError("A numeric alternative requires a minimum power on a creature")
        if self.supertypes_none and (
            self.supertypes_none != ("basic",) or self.types_all != ("land",)
            or self.subtypes_any or self.supertypes_any
        ):
            raise ValueError("The excluded-supertype alternative must be a nonbasic land")
        if self.keywords_all and (
            self.keywords_all != ("flying",) or self.types_all != ("creature",)
            or self.subtypes_any or self.supertypes_any or self.supertypes_none
        ):
            raise ValueError("A keyword-qualified target alternative requires a creature with Flying")
        if self.subtypes_none and (
            self.subtypes_none != ("aura",) or self.types_all != ("enchantment",)
            or self.subtypes_any or self.supertypes_any or self.supertypes_none or self.keywords_all
        ):
            raise ValueError("An excluded-subtype target form must be a non-Aura enchantment")
        if not (self.types_all or self.subtypes_any or self.supertypes_any):
            raise ValueError(
                "Target characteristic forms must constrain a subject"
            )

    def matches(
        self,
        *,
        types: set[str],
        subtypes: set[str],
        supertypes: set[str],
        keywords: AbstractSet[str] = frozenset(),
        power: int | None = None,
        colors: AbstractSet[str] | None = None,
    ) -> bool:
        return bool(
            set(self.types_all).issubset(types)
            and (self.black is None or colors is not None and ("B" in colors) == self.black)
            and (
                not self.subtypes_any
                or set(self.subtypes_any).intersection(subtypes)
            )
            and (
                not self.supertypes_any
                or set(self.supertypes_any).intersection(supertypes)
            )
            and not set(self.supertypes_none).intersection(supertypes)
            and not set(self.subtypes_none).intersection(subtypes)
            and all(keyword in keywords for keyword in self.keywords_all)
            and (self.numeric_characteristic is None
                 or self.numeric_characteristic.permits(power=power, toughness=None))
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "types_all": list(self.types_all),
            "subtypes_any": list(self.subtypes_any),
            "supertypes_any": list(self.supertypes_any),
            **({"supertypes_none": list(self.supertypes_none)} if self.supertypes_none else {}),
            **({"keywords_all": list(self.keywords_all)} if self.keywords_all else {}),
            **({"subtypes_none": list(self.subtypes_none)} if self.subtypes_none else {}),
            **({"numeric_characteristic": self.numeric_characteristic.to_dict()} if self.numeric_characteristic else {}),
            **({"black": self.black} if self.black is not None else {}),
        }

    @classmethod
    def from_mapping(
        cls,
        value: Mapping[str, Any],
    ) -> "TargetCharacteristicForm":
        expected = {"types_all", "subtypes_any", "supertypes_any"}
        if not isinstance(value, Mapping) or not expected <= value.keys() or (
            value.keys() - expected - {"supertypes_none", "keywords_all", "subtypes_none", "numeric_characteristic", "black"}
        ):
            raise ValueError(
                "Target characteristic forms require exact typed fields"
            )
        if "black" in value and type(value["black"]) is not bool:
            raise ValueError("A color alternative must specify its polarity")
        excluded = _values(value.get("supertypes_none", ()), field_name="supertypes_none")
        keywords = _values(value.get("keywords_all", ()), field_name="keywords_all")
        excluded_subtypes = _values(value.get("subtypes_none", ()), field_name="subtypes_none")
        if "subtypes_none" in value and not excluded_subtypes:
            raise ValueError("An excluded-subtype alternate form must name its exclusion")
        if "supertypes_none" in value and not excluded:
            raise ValueError("An excluded-supertype alternative must name the excluded supertype")
        if "keywords_all" in value and not keywords:
            raise ValueError("A keyword-qualified alternative must name its required keyword")
        return cls(
            types_all=_values(value["types_all"], field_name="types_all"),
            subtypes_any=_values(
                value["subtypes_any"], field_name="subtypes_any"
            ),
            supertypes_any=_values(
                value["supertypes_any"], field_name="supertypes_any"
            ),
            supertypes_none=excluded,
            keywords_all=keywords,
            subtypes_none=excluded_subtypes,
            black=value.get("black"),
            numeric_characteristic=(TargetNumericCharacteristicSpec.from_mapping(value["numeric_characteristic"])
                                    if "numeric_characteristic" in value else None),
        )


HISTORIC_TARGET_FORMS = (
    TargetCharacteristicForm(types_all=("artifact",)),
    TargetCharacteristicForm(supertypes_any=("legendary",)),
    TargetCharacteristicForm(subtypes_any=("saga",)),
)


__all__ = ["HISTORIC_TARGET_FORMS", "TargetCharacteristicForm"]


SHARED_PERMANENT_TYPE_PAIR_FIELD = "shared_permanent_type_pair"
SHARED_PERMANENT_TYPE_PAIR_CAPABILITY = "target.relation.shared_permanent_card_type"


class SharedPermanentTypeScope(StrEnum):
    PERMANENT = "permanent"
    ARTIFACT_OR_CREATURE = "artifact_or_creature"

    @property
    def types(self) -> frozenset[str]:
        if self is self.ARTIFACT_OR_CREATURE:
            return frozenset(("artifact", "creature"))
        return PERMANENT_CARD_TYPES


@dataclass(frozen=True, slots=True)
class SharedPermanentTypePair:
    left: str
    right: str
    scope: SharedPermanentTypeScope

    def __post_init__(self):
        if (type(self.left) is not str or not self.left or type(self.right) is not str
                or not self.right or self.left == self.right):
            raise ValueError("A shared permanent type pair requires two distinct target groups")
        if not isinstance(self.scope, SharedPermanentTypeScope):
            raise ValueError("A shared permanent type pair requires a represented card-type scope")

    def to_dict(self):
        return {"schema_version": 1, "left": self.left, "right": self.right, "scope": self.scope.value}

    @classmethod
    def from_mapping(cls, value):
        if (not isinstance(value, Mapping) or set(value) != {"schema_version", "left", "right", "scope"}
                or type(value["schema_version"]) is not int or value["schema_version"] != 1):
            raise ValueError("Shared permanent type pairs require their exact versioned fields")
        return cls(value["left"], value["right"], SharedPermanentTypeScope(value["scope"]))
