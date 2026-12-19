from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import Any, Iterable, Mapping

from .counter_names import CounterStateError, normalized_counter_name
from .target_numeric import TargetNumericCharacteristicSpec
from .counter_snapshot import permanent_counter_total, ANY_COUNTER_QUERY_CAPABILITY, COUNTER_TOTAL_CAPABILITY
from quorune.native_rules import translated_wire as _generated_decode



class ObjectQueryError(ValueError):
    """A generic object predicate is malformed or noncanonical."""


_QUERY_FIELDS = frozenset({
    "zones",
    "owner",
    "controller",
    "types_all",
    "types_any",
    "excluded_types",
    "subtypes_all",
    "supertypes_all",
    "colors_all",
    "colors_any",
    "keywords_all",
    "token",
    "tapped",
    "include_phased_out",
    "known_to_actor",
    "exclude_ref",
})
_LEGACY_QUERY_FIELDS = _QUERY_FIELDS - {"types_any"}
_EXTENDED_QUERY_FIELDS = _QUERY_FIELDS | {
    "subtypes_any",
    "excluded_subtypes",
    "colorless",
    "state_predicate",
}
_RELATIONAL_QUERY_FIELDS = _EXTENDED_QUERY_FIELDS | {
    "excluded_controllers",
    "minimum_color_count",
}
_NEGATIVE_KEYWORD_QUERY_FIELDS = _RELATIONAL_QUERY_FIELDS | {
    "keywords_none",
}
_DESIGNATION_QUERY_FIELDS = _NEGATIVE_KEYWORD_QUERY_FIELDS | {"commander"}
_NUMERIC_QUERY_FIELDS = _DESIGNATION_QUERY_FIELDS | {"numeric_characteristic"}
_SUPERTYPE_EXCLUSION_QUERY_FIELDS = _NUMERIC_QUERY_FIELDS | {"excluded_supertypes"}
_COLOR_EXCLUSION_QUERY_FIELDS = _SUPERTYPE_EXCLUSION_QUERY_FIELDS | {"colors_none"}
_CARD_MANA_VALUE_QUERY_FIELDS = _COLOR_EXCLUSION_QUERY_FIELDS | {"mana_value_max"}
_PERMANENT_MANA_VALUE_QUERY_FIELDS = _COLOR_EXCLUSION_QUERY_FIELDS | {"permanent_mana_value_max"}
_RECEIVER_UNION_QUERY_FIELDS = _COLOR_EXCLUSION_QUERY_FIELDS | {"any_of"}
_NONOWNER_CONTROL_QUERY_FIELDS = _QUERY_FIELDS | {"controlled_by_nonowner"}

_QUERY_SCHEMA_VERSION = {
    _LEGACY_QUERY_FIELDS: 1,
    _QUERY_FIELDS: 2,
    _EXTENDED_QUERY_FIELDS: 3,
    _RELATIONAL_QUERY_FIELDS: 4,
    _NEGATIVE_KEYWORD_QUERY_FIELDS: 5,
    _DESIGNATION_QUERY_FIELDS: 6,
    _NUMERIC_QUERY_FIELDS: 7,
    _SUPERTYPE_EXCLUSION_QUERY_FIELDS: 8,
    _COLOR_EXCLUSION_QUERY_FIELDS: 9,
    _RECEIVER_UNION_QUERY_FIELDS: 9,
    _CARD_MANA_VALUE_QUERY_FIELDS: 10,
    _PERMANENT_MANA_VALUE_QUERY_FIELDS: 11,
    _NONOWNER_CONTROL_QUERY_FIELDS: 12,
}
_EMPTY_QUERY_TERMS: tuple[str, ...] = ()
_QUERY_TERM_FIELDS = (
    (("zones", "types_all", "types_any", "excluded_types", "subtypes_all",
      "subtypes_any", "excluded_subtypes", "supertypes_all", "excluded_supertypes",
      "keywords_all", "keywords_none"), False),
    (("colors_all", "colors_any", "colors_none"), True),
)
NONOWNER_CONTROL_QUERY_CAPABILITY = "state_query.permanent.controlled_by_nonowner"
NEGATIVE_COLOR_QUERY_CAPABILITY = "state_query.permanent.negative_color"
FACE_DOWN_CREATURE_QUERY_CAPABILITY = "state_query.permanent.face_down_creature"
COUNTER_ABSENCE_QUERY_CAPABILITY = "state_query.permanent.counter_absence"
_FACE_DOWN_STATE_FIELDS = frozenset({"face_down"})
_COUNTER_ABSENCE_STATE_FIELDS = frozenset({"counter_absence"})
_LEGACY_PERMANENT_STATE_FIELDS = frozenset(
    {
        "entered_this_turn",
        "tapped",
        "counter_name",
        "minimum_counter_count",
    }
)
_PERMANENT_STATE_FIELDS = _LEGACY_PERMANENT_STATE_FIELDS | {
    "attacking",
    "blocking",
    "enchanted",
    "equipped",
    "modified",
    "monstrous",
}

_TOTAL_COUNTER_STATE_FIELDS = _PERMANENT_STATE_FIELDS | {"minimum_total_counter_count"}
_COMBAT_UNION_STATE_FIELDS = _TOTAL_COUNTER_STATE_FIELDS | {"attacking_or_blocking"}

@dataclass(frozen=True, slots=True)
class CounterAbsenceSpec:
    """Require zero counters of every kind or of one named kind."""

    counter_name: str | None = None

    def __post_init__(self) -> None:
        if self.counter_name is None:
            return
        if type(self.counter_name) is not str:
            raise ObjectQueryError("Counter absence requires a counter name or null")
        try:
            name = normalized_counter_name(self.counter_name)
        except CounterStateError as exc:
            raise ObjectQueryError(str(exc)) from exc
        object.__setattr__(self, "counter_name", name)

    @classmethod
    def from_dict(cls, value: Any) -> "CounterAbsenceSpec":
        if cls is CounterAbsenceSpec:
            native = _generated_decode("decode_counter_absence_spec", value)
            if native is not None:
                return cls(**native)
        if not isinstance(value, Mapping) or set(value) != {"counter_name"}:
            raise ObjectQueryError("Counter absence requires its exact counter kind field")
        return cls(value["counter_name"])


@dataclass(frozen=True, slots=True)
class PermanentStatePredicateSpec:
    """One closed public-state predicate shared by targets and affected sets."""

    entered_this_turn: bool = False
    tapped: bool | None = None
    attacking: bool | None = None
    blocking: bool | None = None
    enchanted: bool | None = None
    equipped: bool | None = None
    modified: bool | None = None
    monstrous: bool | None = None
    counter_name: str | None = None
    minimum_counter_count: int | None = None
    minimum_total_counter_count: int | None = None
    _serialization_version: int = field(
        default=1,
        repr=False,
        compare=False,
        hash=False,
    )
    face_down: bool | None = None
    counter_absence: CounterAbsenceSpec | None = None
    attacking_or_blocking: bool | None = None

    def __post_init__(self) -> None:
        if self.counter_absence is not None:
            other_fields = (_TOTAL_COUNTER_STATE_FIELDS - {"entered_this_turn"}) | {"face_down", "attacking_or_blocking"}
            if (not isinstance(self.counter_absence, CounterAbsenceSpec)
                    or self.entered_this_turn is not False
                    or type(self._serialization_version) is not int
                    or self._serialization_version not in {1, 5}
                    or any(getattr(self, key) is not None for key in other_fields)):
                raise ObjectQueryError("Counter absence uses one closed public predicate")
            object.__setattr__(self, "_serialization_version", 5)
            return
        if self.face_down is not None:
            if (self.face_down is not True or self.entered_this_turn is not False
                    or type(self._serialization_version) is not int
                    or self._serialization_version not in {1, 4} or any(
                        getattr(self, name) is not None for name in (
                            "tapped", "attacking", "blocking", "attacking_or_blocking", "enchanted", "equipped", "modified",
                            "monstrous", "counter_name", "minimum_counter_count", "minimum_total_counter_count",
                        )
                    )):
                raise ObjectQueryError("Face-down status uses one closed public predicate")
            object.__setattr__(self, "_serialization_version", 4)
            return
        if type(self._serialization_version) is not int or self._serialization_version not in {1, 2, 3, 6}:
            raise ObjectQueryError('Permanent-state predicate serialization version is unsupported')
        if type(self.entered_this_turn) is not bool:
            raise ObjectQueryError(
                "Permanent-state entered-this-turn must be a boolean"
            )
        for field_name in (
            "tapped",
            "attacking",
            "blocking",
            "attacking_or_blocking",
            "enchanted",
            "equipped",
            "modified",
            "monstrous",
        ):
            value = getattr(self, field_name)
            if value is not None and type(value) is not bool:
                raise ObjectQueryError(
                    f"Permanent-state {field_name} value must be boolean or null"
                )
        total = self.minimum_total_counter_count
        if total is not None and (type(total) is not int or total <= 0 or self.counter_name is not None):
            raise ObjectQueryError('Any-counter minimum requires a positive integer and no named-counter selector')
        counter_name = self.counter_name
        minimum = self.minimum_counter_count
        if counter_name is None:
            if minimum is not None:
                raise ObjectQueryError(
                    "Permanent-state counter minimum requires a counter name"
                )
        else:
            if type(counter_name) is not str:
                raise ObjectQueryError(
                    "Permanent-state counter name must be a string"
                )
            try:
                counter_name = normalized_counter_name(counter_name)
            except CounterStateError as exc:
                raise ObjectQueryError(str(exc)) from exc
            if type(minimum) is not int or minimum <= 0:
                raise ObjectQueryError(
                    "Permanent-state counter minimum must be positive"
                )
            object.__setattr__(self, "counter_name", counter_name)
        if (
            not self.entered_this_turn
            and self.tapped is None
            and self.attacking is None
            and self.blocking is None
            and self.attacking_or_blocking is None
            and self.enchanted is None
            and self.equipped is None
            and self.modified is None
            and self.monstrous is None
            and counter_name is None
            and total is None
        ):
            raise ObjectQueryError(
                "Permanent-state predicate must constrain public state"
            )
        extended = any(
            getattr(self, field_name) is not None
            for field_name in (
                "attacking",
                "blocking",
                "enchanted",
                "equipped",
                "modified",
                "monstrous",
            )
        )
        if extended and self._serialization_version == 1:
            object.__setattr__(self, "_serialization_version", 2)
        if total is not None and self.attacking_or_blocking is None:
            object.__setattr__(self, "_serialization_version", 3)
        if self.attacking_or_blocking is not None:
            object.__setattr__(self, "_serialization_version", 6)
        if (
            type(self._serialization_version) is not int
            or self._serialization_version not in {1, 2, 3, 6}
        ):
            raise ObjectQueryError(
                "Permanent-state predicate serialization version is unsupported"
            )
        if extended and self._serialization_version not in {2, 3, 6}:
            raise ObjectQueryError(
                "Extended permanent-state predicates require serialization version 2"
            )

    def to_dict(self) -> dict[str, Any]:
        if self.counter_absence is not None:
            return {"counter_absence": {"counter_name": self.counter_absence.counter_name}}
        if self.face_down is True:
            return {"face_down": True}
        value = {
            "entered_this_turn": self.entered_this_turn,
            "tapped": self.tapped,
            "counter_name": self.counter_name,
            "minimum_counter_count": self.minimum_counter_count,
        }
        if self._serialization_version in {2, 3, 6}:
            value.update(
                {
                    "attacking": self.attacking,
                    "blocking": self.blocking,
                    "enchanted": self.enchanted,
                    "equipped": self.equipped,
                    "modified": self.modified,
                    "monstrous": self.monstrous,
                }
            )
        if self._serialization_version in {3, 6}:
            value['minimum_total_counter_count'] = self.minimum_total_counter_count
        if self._serialization_version == 6:
            value["attacking_or_blocking"] = self.attacking_or_blocking
        return value

    @classmethod
    def from_dict(
        cls,
        value: Mapping[str, Any],
    ) -> "PermanentStatePredicateSpec":
        if isinstance(value, Mapping) and frozenset(value) == _COUNTER_ABSENCE_STATE_FIELDS:
            return cls(counter_absence=CounterAbsenceSpec.from_dict(value["counter_absence"]))
        if isinstance(value, Mapping) and frozenset(value) == _FACE_DOWN_STATE_FIELDS:
            if value["face_down"] is not True:
                raise ObjectQueryError("A closed face-down predicate must require face-down status")
            return cls(face_down=True)
        if not isinstance(value, Mapping) or frozenset(value) not in {
            _LEGACY_PERMANENT_STATE_FIELDS,
            _PERMANENT_STATE_FIELDS,
            _TOTAL_COUNTER_STATE_FIELDS,
            _COMBAT_UNION_STATE_FIELDS,
        }:
            raise ObjectQueryError(
                "Permanent-state predicate fields are incomplete or unknown"
            )
        extended = frozenset(value) in {_PERMANENT_STATE_FIELDS, _TOTAL_COUNTER_STATE_FIELDS, _COMBAT_UNION_STATE_FIELDS}
        return cls(
            entered_this_turn=value["entered_this_turn"],
            tapped=value["tapped"],
            attacking=value.get("attacking"),
            blocking=value.get("blocking"),
            attacking_or_blocking=value.get("attacking_or_blocking"),
            enchanted=value.get("enchanted"),
            equipped=value.get("equipped"),
            modified=value.get("modified"),
            monstrous=value.get("monstrous"),
            counter_name=value["counter_name"],
            minimum_counter_count=value["minimum_counter_count"],
            minimum_total_counter_count=value.get("minimum_total_counter_count"),
            _serialization_version=(
                6 if frozenset(value) == _COMBAT_UNION_STATE_FIELDS
                else 3 if frozenset(value) == _TOTAL_COUNTER_STATE_FIELDS
                else 2 if extended else 1
            ),
        )


def _counter_kind_amount(counters: Mapping[str, Any], name: str) -> int:
    count = counters.get(name, 0)
    if type(count) is not int or count < 0:
        raise ObjectQueryError("Permanent-state counter amounts must be nonnegative integers")
    return count


def permanent_state_predicate_matches(
    spec: PermanentStatePredicateSpec,
    *,
    counters: Mapping[str, Any],
    entered_this_turn: bool,
    tapped: bool,
    attacking: bool = False,
    blocking: bool = False,
    enchanted: bool = False,
    equipped: bool = False,
    modified: bool = False,
    monstrous: bool = False,
    face_down: bool = False,
) -> bool:
    """Evaluate one typed predicate over current public permanent state."""

    if not isinstance(spec, PermanentStatePredicateSpec):
        raise ObjectQueryError(
            "Permanent-state matching requires a typed predicate"
        )
    if spec.face_down is True:
        return face_down is True
    if not isinstance(counters, Mapping):
        raise ObjectQueryError("Permanent-state counters must be a mapping")
    if spec.counter_absence is not None:
        name = spec.counter_absence.counter_name
        if name is not None:
            return _counter_kind_amount(counters, name) == 0
        try:
            return permanent_counter_total(counters) == 0
        except ValueError as exc:
            raise ObjectQueryError(str(exc)) from exc
    if type(entered_this_turn) is not bool:
        raise ObjectQueryError(
            "Permanent-state turn history must be a boolean"
        )
    for field_name, value in (
        ("tapped", tapped),
        ("attacking", attacking),
        ("blocking", blocking),
        ("enchanted", enchanted),
        ("equipped", equipped),
        ("modified", modified),
        ("monstrous", monstrous),
    ):
        if type(value) is not bool:
            raise ObjectQueryError(
                f"Permanent-state {field_name} state must be a boolean"
            )
    if spec.entered_this_turn and not entered_this_turn:
        return False
    if spec.tapped is not None and tapped is not spec.tapped:
        return False
    for field_name, value in (
        ("attacking", attacking),
        ("blocking", blocking),
        ("attacking_or_blocking", attacking or blocking),
        ("enchanted", enchanted),
        ("equipped", equipped),
        ("modified", modified),
        ("monstrous", monstrous),
    ):
        expected = getattr(spec, field_name)
        if expected is not None and value is not expected:
            return False
    if spec.minimum_total_counter_count is not None:
        try:
            total = permanent_counter_total(counters)
        except ValueError as exc:
            raise ObjectQueryError(str(exc)) from exc
        if total < spec.minimum_total_counter_count:
            return False
    if spec.counter_name is not None:
        assert spec.minimum_counter_count is not None
        if _counter_kind_amount(counters, spec.counter_name) < spec.minimum_counter_count:
            return False
    return True


def _normalized_terms(
    values: Iterable[str], *, field_name: str, upper: bool = False
) -> tuple[str, ...]:
    t = type(values)
    if t is not tuple and t is not list:
        raise ObjectQueryError(f"Object query {field_name} must be an array")
    n = len(values)
    if n == 0:
        return _EMPTY_QUERY_TERMS
    if n == 1:
        value = values[0]
        if type(value) is not str or not value:
            raise ObjectQueryError(
                f"Object query {field_name} requires nonempty strings"
            )
        return (value.upper() if upper else value.casefold(),)
    normalize = str.upper if upper else str.casefold
    normalized: list[str] = []
    for value in values:
        if type(value) is not str or not value:
            raise ObjectQueryError(
                f"Object query {field_name} requires nonempty strings"
            )
        normalized.append(normalize(value))
    result = tuple(sorted(normalized))
    if len(set(result)) != len(result):
        raise ObjectQueryError(
            f"Object query {field_name} requires unique normalized strings"
        )
    return result


def _validate_card_mana_value_query(query: Any) -> None:
    if (type(query.mana_value_max) is not int or not 0 <= query.mana_value_max <= 20
            or query.zones not in (("graveyard",), ("hand",)) or query.token is not False
            or query.any_of or query.state_predicate is not None or query.numeric_characteristic is not None):
        raise ObjectQueryError("Fixed card mana-value queries require physical graveyard or hand cards and a bound from zero through twenty")


def _normalized_excluded_controllers(values: Any) -> tuple[str, ...]:
    """Validate controller identities without changing their spelling."""
    if not isinstance(values, (list, tuple)):
        raise ObjectQueryError("Object query excluded_controllers must be an array")
    if any(type(value) is not str or not value for value in values):
        raise ObjectQueryError("Object query excluded_controllers requires nonempty strings")
    if len(set(values)) != len(values):
        raise ObjectQueryError("Object query excluded_controllers requires unique strings")
    return tuple(sorted(values))


@dataclass(frozen=True, slots=True)
class ObjectQuerySpec:
    zones: tuple[str, ...] = ()
    owner: str | None = None
    controller: str | None = None
    excluded_controllers: tuple[str, ...] = ()
    types_all: tuple[str, ...] = ()
    types_any: tuple[str, ...] = ()
    excluded_types: tuple[str, ...] = ()
    subtypes_all: tuple[str, ...] = ()
    subtypes_any: tuple[str, ...] = ()
    excluded_subtypes: tuple[str, ...] = ()
    supertypes_all: tuple[str, ...] = ()
    colors_all: tuple[str, ...] = ()
    colors_any: tuple[str, ...] = ()
    colorless: bool | None = None
    minimum_color_count: int | None = None
    keywords_all: tuple[str, ...] = ()
    keywords_none: tuple[str, ...] = ()
    commander: bool | None = None
    token: bool | None = None
    tapped: bool | None = None
    include_phased_out: bool = False
    known_to_actor: bool | None = None
    exclude_ref: str | None = None
    state_predicate: PermanentStatePredicateSpec | None = None
    numeric_characteristic: TargetNumericCharacteristicSpec | None = None
    excluded_supertypes: tuple[str, ...] = ()
    colors_none: tuple[str, ...] = ()
    any_of: tuple[ObjectQuerySpec, ...] = ()
    mana_value_max: int | None = None
    permanent_mana_value_max: int | None = None
    _serialization_version: int = field(
        default=2,
        repr=False,
        compare=False,
        hash=False,
    )
    controlled_by_nonowner: bool = False

    def __post_init__(self) -> None:
        if type(self.controlled_by_nonowner) is not bool or (
            self._serialization_version == 12 and not self.controlled_by_nonowner
        ):
            raise ObjectQueryError("A nonowner-control query requires the explicit true predicate")
        if type(self._serialization_version) is not int or self._serialization_version not in {1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12}:
            raise ObjectQueryError('Object query serialization version is unsupported')
        card_mana_bound = self.mana_value_max is not None or self._serialization_version == 10
        for names, upper in _QUERY_TERM_FIELDS:
            for field_name in names:
                value = getattr(self, field_name)
                if value is _EMPTY_QUERY_TERMS:
                    continue
                normalized = (
                    _EMPTY_QUERY_TERMS if type(value) is list and not value
                    else _normalized_terms(value, field_name=field_name, upper=upper)
                )
                object.__setattr__(self, field_name, normalized)
        if self.colors_none and (
            self.zones != ('battlefield',)
            or any(color not in {'W', 'U', 'B', 'R', 'G'} for color in self.colors_none)
            or set(self.colors_none).intersection(self.colors_all)
        ):
            raise ObjectQueryError('Negative colors require a nonconflicting five-color battlefield query')
        for field_name in ("owner", "controller", "exclude_ref"):
            value = getattr(self, field_name)
            if value is not None:
                if type(value) is not str or not value:
                    raise ObjectQueryError(
                        f"Object query {field_name} must be a nonempty string or null"
                    )
        if self.excluded_controllers is not _EMPTY_QUERY_TERMS:
            object.__setattr__(self, "excluded_controllers", _normalized_excluded_controllers(self.excluded_controllers))
        for field_name in (
            "token",
            "tapped",
            "known_to_actor",
            "colorless",
            "commander",
        ):
            value = getattr(self, field_name)
            if value is not None and type(value) is not bool:
                raise ObjectQueryError(
                    f"Object query {field_name} must be boolean or null"
                )
        if type(self.include_phased_out) is not bool:
            raise ObjectQueryError(
                "Object query include_phased_out must be boolean"
            )
        if self.minimum_color_count is not None and (
            type(self.minimum_color_count) is not int
            or self.minimum_color_count <= 0
            or self.minimum_color_count > 5
        ):
            raise ObjectQueryError(
                "Object query minimum_color_count must be an integer from 1 through 5 or null"
            )
        if self.state_predicate is not None and not isinstance(
            self.state_predicate, PermanentStatePredicateSpec
        ):
            raise ObjectQueryError(
                "Object query state predicate must be typed or null"
            )
        if self.state_predicate is not None and self.state_predicate.face_down is True and (
            self.zones != ("battlefield",) or self.types_all != ("creature",) or self.include_phased_out
        ):
            raise ObjectQueryError("Face-down status requires current public battlefield creatures")
        relational = bool(
            self.excluded_controllers
            or self.minimum_color_count is not None
        )
        extended = bool(
            self.subtypes_any
            or self.excluded_subtypes
            or self.colorless is not None
            or self.state_predicate is not None
        )
        if self.numeric_characteristic is not None:
            if not isinstance(self.numeric_characteristic, TargetNumericCharacteristicSpec):
                raise ObjectQueryError("Numeric characteristic predicates must be typed")
            if self.zones != ("battlefield",) or "creature" not in self.types_all:
                raise ObjectQueryError("Numeric characteristic queries require battlefield creatures")
            if self._serialization_version not in {8, 9}:
                object.__setattr__(self, "_serialization_version", 7)
        elif self.commander is not None:
            if self._serialization_version not in {8, 9}:
                object.__setattr__(self, "_serialization_version", 6)
        elif self.keywords_none and self._serialization_version in {1, 2, 3, 4}:
            object.__setattr__(self, "_serialization_version", 5)
        elif relational and self._serialization_version in {1, 2, 3}:
            object.__setattr__(self, "_serialization_version", 4)
        elif extended and self._serialization_version == 2:
            object.__setattr__(self, "_serialization_version", 3)
        if self.excluded_supertypes and self._serialization_version != 9:
            object.__setattr__(self, "_serialization_version", 8)
        if self.colors_none:
            object.__setattr__(self, "_serialization_version", 9)
        if type(self._serialization_version) is not int or self._serialization_version not in {1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12}:
            raise ObjectQueryError(
                "Object query serialization version is unsupported"
            )
        if extended and self._serialization_version not in {3, 4, 5, 6, 7, 8, 9, 10, 11}:
            raise ObjectQueryError(
                "Extended object predicates require serialization version 3"
            )
        if self.any_of:
            from .object_query_union import validate_receiver_union
            object.__setattr__(self, 'any_of', validate_receiver_union(self))
            object.__setattr__(self, '_serialization_version', 9)
        elif not isinstance(self.any_of, tuple):
            raise ObjectQueryError('Empty receiver union branches must be a tuple')
        if card_mana_bound:
            _validate_card_mana_value_query(self)
            object.__setattr__(self, "_serialization_version", 10)
        if self.permanent_mana_value_max is not None or self._serialization_version == 11:
            from .battlefield_mana_value_query import validate_permanent_mana_value_query
            validate_permanent_mana_value_query(self)
            object.__setattr__(self, '_serialization_version', 11)
        if self.controlled_by_nonowner:
            _validate_nonowner_control_query(self)
            object.__setattr__(self, "_serialization_version", 12)

    def canonical_dict(self) -> dict[str, Any]:
        """Return the complete current semantic descriptor."""

        value = {
            "zones": list(self.zones),
            "owner": self.owner,
            "controller": self.controller,
            "types_all": list(self.types_all),
            "types_any": list(self.types_any),
            "excluded_types": list(self.excluded_types),
            "subtypes_all": list(self.subtypes_all),
            "supertypes_all": list(self.supertypes_all),
            "colors_all": list(self.colors_all),
            "colors_any": list(self.colors_any),
            "keywords_all": list(self.keywords_all),
            "token": self.token,
            "tapped": self.tapped,
            "include_phased_out": self.include_phased_out,
            "known_to_actor": self.known_to_actor,
            "exclude_ref": self.exclude_ref,
        }
        version = self._serialization_version
        if 3 <= version <= 11:
            value.update(
                subtypes_any=list(self.subtypes_any),
                excluded_subtypes=list(self.excluded_subtypes),
                colorless=self.colorless,
                state_predicate=self.state_predicate.to_dict() if self.state_predicate is not None else None,
            )
            if version >= 4:
                value["excluded_controllers"] = list(self.excluded_controllers)
                value["minimum_color_count"] = self.minimum_color_count
            if version >= 5:
                value["keywords_none"] = list(self.keywords_none)
            if version >= 6:
                value["commander"] = self.commander
            if version >= 7:
                value["numeric_characteristic"] = (
                    self.numeric_characteristic.to_dict() if self.numeric_characteristic is not None else None
                )
            if version >= 8:
                value["excluded_supertypes"] = list(self.excluded_supertypes)
            if version >= 9:
                value["colors_none"] = list(self.colors_none)
            if version == 10:
                value["mana_value_max"] = self.mana_value_max
            if version == 11:
                value["permanent_mana_value_max"] = self.permanent_mana_value_max
        if self.controlled_by_nonowner:
            value["controlled_by_nonowner"] = True
        if self.any_of:
            value['any_of'] = [part.to_dict() for part in self.any_of]
        return value

    def to_dict(self) -> dict[str, Any]:
        value = self.canonical_dict()
        if self._serialization_version == 1:
            # Historical Game Record v3 payloads predate the additive
            # types-any predicate.  Preserve their exact serialized shape.
            value.pop("types_any")
        return value

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> "ObjectQuerySpec":
        if not isinstance(value, Mapping):
            raise ObjectQueryError("Object query must be an object")
        if 'any_of' in value and (
            not isinstance(value['any_of'], (list, tuple))
            or not 2 <= len(value['any_of']) <= 4
        ):
            raise ObjectQueryError('Receiver unions require two through four flat branches')
        if 'any_of' in value:
            from .object_query_union import validate_receiver_union_wire
            validate_receiver_union_wire(value)
        actual = frozenset(value)
        schema_version = _QUERY_SCHEMA_VERSION.get(actual)
        if schema_version is None:
            expected = (
                _DESIGNATION_QUERY_FIELDS
                if 'commander' in actual
                else _NEGATIVE_KEYWORD_QUERY_FIELDS
                if actual.intersection(
                    _NEGATIVE_KEYWORD_QUERY_FIELDS
                    - _RELATIONAL_QUERY_FIELDS
                )
                else _RELATIONAL_QUERY_FIELDS
                if actual.intersection(
                    _RELATIONAL_QUERY_FIELDS - _EXTENDED_QUERY_FIELDS
                )
                else _EXTENDED_QUERY_FIELDS
                if actual.intersection(_EXTENDED_QUERY_FIELDS - _QUERY_FIELDS)
                else _QUERY_FIELDS
            )
            missing = sorted(expected - actual)
            unknown = sorted(actual - _NEGATIVE_KEYWORD_QUERY_FIELDS)
            details = []
            if missing:
                details.append("missing " + ", ".join(missing))
            if unknown:
                details.append("unknown " + ", ".join(unknown))
            raise ObjectQueryError(
                "Object query fields: " + "; ".join(details)
            )
        raw_numeric = value.get("numeric_characteristic")
        try:
            numeric = TargetNumericCharacteristicSpec.from_mapping(raw_numeric) if raw_numeric is not None else None
        except (TypeError, ValueError) as error:
            raise ObjectQueryError(str(error)) from error
        raw_state = value.get("state_predicate")
        state_predicate = (
            PermanentStatePredicateSpec.from_dict(raw_state)
            if raw_state is not None
            else None
        )
        return cls(
            zones=value["zones"],
            owner=value["owner"],
            controller=value["controller"],
            excluded_controllers=value.get("excluded_controllers", ()),
            types_all=value["types_all"],
            types_any=value.get("types_any", ()),
            excluded_types=value["excluded_types"],
            subtypes_all=value["subtypes_all"],
            subtypes_any=value.get("subtypes_any", ()),
            excluded_subtypes=value.get("excluded_subtypes", ()),
            supertypes_all=value["supertypes_all"],
            excluded_supertypes=value.get('excluded_supertypes',()),
            colors_all=value["colors_all"],
            colors_any=value["colors_any"],
            colors_none=value.get("colors_none", ()),
            colorless=value.get("colorless"),
            minimum_color_count=value.get("minimum_color_count"),
            keywords_all=value["keywords_all"],
            keywords_none=value.get("keywords_none", ()),
            commander=value.get("commander"),
            token=value["token"],
            tapped=value["tapped"],
            include_phased_out=value["include_phased_out"],
            known_to_actor=value["known_to_actor"],
            exclude_ref=value["exclude_ref"],
            state_predicate=state_predicate,
            numeric_characteristic=numeric,
            mana_value_max=value.get("mana_value_max"),
            permanent_mana_value_max=value.get('permanent_mana_value_max'),
            any_of=tuple(cls.from_dict(part) for part in value['any_of']) if 'any_of' in value else (),
            controlled_by_nonowner=value.get("controlled_by_nonowner", False),
            _serialization_version=(
                schema_version if schema_version >= 3
                else (2 if "types_any" in value else 1)
            ),
        )


def validate_chosen_damage_source_predicate(
    spec: ObjectQuerySpec,
) -> ObjectQuerySpec:
    """Validate the closed public CR 609.7 chosen-source predicate family."""

    if not isinstance(spec, ObjectQuerySpec):
        raise ObjectQueryError(
            "Chosen damage sources require a typed object predicate"
        )
    # Import lazily because damage-source behavior consumes typed ability
    # fragments, while characteristic fragments embed this shared predicate.
    # The runtime dependency is needed only for this specialized validator.
    from .damage_source import REPRESENTED_DAMAGE_SOURCE_ZONES

    if not spec.zones or not set(spec.zones).issubset(
        REPRESENTED_DAMAGE_SOURCE_ZONES
    ):
        raise ObjectQueryError(
            "Chosen damage sources require nonempty represented public zones"
        )
    if spec.known_to_actor is not True:
        raise ObjectQueryError(
            "Chosen damage sources must be legally known to the chooser"
        )
    if spec.include_phased_out:
        raise ObjectQueryError(
            "Chosen damage sources cannot include phased-out objects"
        )
    if spec.excluded_types or spec.excluded_subtypes:
        raise ObjectQueryError(
            "Chosen damage sources do not support excluded types or subtypes"
        )
    if (
        spec.subtypes_any
        or spec.types_any
        or spec.excluded_controllers
        or spec.minimum_color_count is not None
        or spec.commander is not None
        or spec.numeric_characteristic is not None
        or spec.mana_value_max is not None
        or spec.permanent_mana_value_max is not None
        or spec.controlled_by_nonowner
        or spec.colorless is not None
        or spec.state_predicate is not None
        or spec.keywords_none
        or spec.excluded_supertypes
        or spec.colors_none
        or spec.any_of
    ):
        raise ObjectQueryError(
            "Chosen damage sources do not support extended public predicates"
        )
    if spec.token is not None or spec.tapped is not None:
        raise ObjectQueryError(
            "Chosen damage sources do not support token or tapped predicates"
        )
    if spec.exclude_ref is not None:
        raise ObjectQueryError(
            "Chosen damage sources do not support unrelated exclusions"
        )
    return spec


def _validate_nonowner_control_query(query: ObjectQuerySpec) -> None:
    """Keep this relationship limited to ordinary public battlefield recipients."""
    unqualified = replace(query, controlled_by_nonowner=False, _serialization_version=2)
    if query.types_all not in ((), ("creature",), ("land",)) or unqualified != ObjectQuerySpec(
        zones=("battlefield",), controller=query.controller, types_all=query.types_all,
    ):
        raise ObjectQueryError("Nonowner control requires a plain public battlefield query")


def object_query_capabilities(value: Any) -> tuple[str, ...]:
    """Derive authority only from complete typed public-query descriptors."""
    if isinstance(value, PermanentStatePredicateSpec):
        if value.counter_absence is not None:
            return (COUNTER_ABSENCE_QUERY_CAPABILITY,)
        if value.face_down is True:
            return (FACE_DOWN_CREATURE_QUERY_CAPABILITY,)
        return (ANY_COUNTER_QUERY_CAPABILITY,) if value.minimum_total_counter_count is not None else ()
    if isinstance(value, ObjectQuerySpec):
        from .object_query_union import RECEIVER_UNION_CAPABILITY
        from .battlefield_mana_value_query import PERMANENT_MANA_VALUE_QUERY_CAPABILITY
        return tuple(sorted({*((NEGATIVE_COLOR_QUERY_CAPABILITY,) if value.colors_none else ()),
            *((RECEIVER_UNION_CAPABILITY,) if value.any_of else ()),
            *((PERMANENT_MANA_VALUE_QUERY_CAPABILITY,) if value.permanent_mana_value_max is not None else ()),
            *((NONOWNER_CONTROL_QUERY_CAPABILITY,) if value.controlled_by_nonowner else ()),
            *object_query_capabilities(value.state_predicate)}))
    if isinstance(value, Mapping):
        own = (COUNTER_TOTAL_CAPABILITY,) if value.get('reduction') == 'total_counters' else ()
        if frozenset(value) in {_FACE_DOWN_STATE_FIELDS, _COUNTER_ABSENCE_STATE_FIELDS}:
            return object_query_capabilities(PermanentStatePredicateSpec.from_dict(value))
        if frozenset(value) == _TOTAL_COUNTER_STATE_FIELDS:
            state = PermanentStatePredicateSpec.from_dict(value)
            own = (ANY_COUNTER_QUERY_CAPABILITY,) if state.minimum_total_counter_count is not None else ()
        if frozenset(value) == _COLOR_EXCLUSION_QUERY_FIELDS:
            query = ObjectQuerySpec.from_dict(value)
            own = (NEGATIVE_COLOR_QUERY_CAPABILITY,) if query.colors_none else ()
        if frozenset(value) == _CARD_MANA_VALUE_QUERY_FIELDS:
            ObjectQuerySpec.from_dict(value)
        if "controlled_by_nonowner" in value:
            ObjectQuerySpec.from_dict(value)
            own = (NONOWNER_CONTROL_QUERY_CAPABILITY,)
        if frozenset(value) == _PERMANENT_MANA_VALUE_QUERY_FIELDS:
            from .battlefield_mana_value_query import PERMANENT_MANA_VALUE_QUERY_CAPABILITY
            ObjectQuerySpec.from_dict(value)
            own = (PERMANENT_MANA_VALUE_QUERY_CAPABILITY,)
        if frozenset(value) == _RECEIVER_UNION_QUERY_FIELDS:
            from .object_query_union import RECEIVER_UNION_CAPABILITY
            query = ObjectQuerySpec.from_dict(value)
            own = (RECEIVER_UNION_CAPABILITY,) if query.any_of else ()
        return tuple(sorted({*own, *(cap for child in value.values()
            for cap in object_query_capabilities(child))}))
    if isinstance(value, (tuple, list)):
        return tuple(sorted({cap for child in value for cap in object_query_capabilities(child)}))
    return ()
