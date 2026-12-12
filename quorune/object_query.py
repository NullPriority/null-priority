from __future__ import annotations

from .battlefield_mana_value_query import permanent_mana_value_matches
from .qualified_hexproof import keyword_type_terms
from . import object_predicate as _state_query_owner

from dataclasses import dataclass, field, fields
from functools import lru_cache
from typing import Any, Iterable, Mapping

from .object_predicate import (
    ObjectQueryError,
    ObjectQuerySpec,
    CounterAbsenceSpec,
    PermanentStatePredicateSpec,
    permanent_state_predicate_matches,
    validate_chosen_damage_source_predicate,
)
from .replacement.immutable import FrozenMap
from .target_numeric import TargetNumericCharacteristic, TargetNumericCharacteristicSpec, TargetNumericComparison
from .native_rules import OBJECT_QUERY_PLAN_FIELDS, native as _quorune_rules_native, packed_object_query
from .characteristic_read_frames import read_native_object_table


@dataclass(frozen=True, slots=True)
class ObjectQueryResult:
    object_id: str
    ref: str
    printed_name: str
    owner: str
    controller: str
    zone: str
    types: tuple[str, ...] = ()
    subtypes: tuple[str, ...] = ()
    supertypes: tuple[str, ...] = ()
    colors: tuple[str, ...] = ()
    keywords: tuple[str, ...] = ()
    counters: FrozenMap = field(default_factory=FrozenMap)
    mana_value: float = 0.0
    effective_power: int | None = None
    effective_toughness: int | None = None
    token: bool = False
    tapped: bool = False
    phased_out: bool = False
    known_to_actor: bool = True
    attached_to_ref: str | None = None
    battle_protector: str | None = None
    logical_object_id: str = ""
    monstrous_value: int | None = None
    renowned: bool = False
    entered_this_turn: bool = False
    attacking: bool = False
    blocking: bool = False
    enchanted: bool = False
    equipped: bool = False
    modified: bool = False
    commander: bool = False
    face_down: bool = False
    physical_card: bool = True
    sacrifice_prohibited: bool = False
    public_rules_names: tuple[str, ...] = field(default=(), compare=False)
    double_faced_card: bool = False

    def __post_init__(self) -> None:
        if not isinstance(self.counters, FrozenMap):
            object.__setattr__(self, "counters", FrozenMap(self.counters))
        if self.battle_protector is not None and (
            type(self.battle_protector) is not str
            or not self.battle_protector
        ):
            raise ValueError(
                "Object query battle protector must be a nonempty seat"
            )
        if type(self.renowned) is not bool:
            raise ValueError("Object query renowned state must be a boolean")
        for field_name in (
            "entered_this_turn",
            "attacking",
            "blocking",
            "enchanted",
            "equipped",
            "modified",
            "commander",
            "face_down",
            "sacrifice_prohibited",
            "double_faced_card",
        ):
            if type(getattr(self, field_name)) is not bool:
                raise ValueError(
                    "Object query "
                    f"{field_name.replace('_', '-')} state must be a boolean"
                )


def exact_numeric_characteristic(
    card: Any,
    effective: Mapping[str, Any],
    stat: str,
) -> int | None:
    """Return one represented effective power/toughness without guessing."""

    if stat not in {"power", "toughness"}:
        raise ValueError("Exact numeric characteristics are power or toughness")
    if getattr(card,'zone',None)=='battlefield' and 'type_line' in effective:
        from .characteristic_evaluation import type_parts
        if 'creature' not in type_parts(str(effective['type_line']))[0]:
            return None

    def exact_integer(value: Any) -> int | None:
        if type(value) is int:
            return value
        if type(value) is not str or not value.strip():
            return None
        try:
            return int(value.strip())
        except ValueError:
            return None

    base = exact_integer(
        card.annotations.get(
            f"continuous_{stat}", effective.get(stat)
        )
    )
    if base is None:
        return None
    from .counter_names import power_toughness_counter_modifier
    counter_delta=power_toughness_counter_modifier(card.counters,stat)
    if counter_delta is None:
        return None
    duration = card.annotations.get("until_end_of_turn") or {}
    if not isinstance(duration, Mapping):
        return None
    delta = exact_integer(duration.get(stat, 0))
    if delta is None:
        return None
    return base + counter_delta + delta


def object_query_result(
    card: Any,
    effective: Mapping[str, Any],
    *,
    type_parts: tuple[Iterable[str], Iterable[str], Iterable[str]],
    known_to_actor: bool,
    attached_to_ref: str | None,
    entered_this_turn: bool = False,
    attacking: bool | None = None,
    blocking: bool | None = None,
    enchanted: bool = False,
    equipped: bool = False,
    modified: bool | None = None,
    sacrifice_prohibited: bool = False,
    public_rules_names: tuple[str, ...] = (),
) -> ObjectQueryResult:
    types, subtypes, supertypes = type_parts
    return ObjectQueryResult(
        object_id=str(card.object_id),
        logical_object_id=str(card.logical_object_id),
        ref=str(card.ref),
        printed_name=str(card.printed_name),
        owner=str(card.owner),
        controller=str(card.controller),
        zone=str(card.zone),
        types=tuple(sorted(str(value).casefold() for value in types)),
        subtypes=tuple(sorted(str(value).casefold() for value in subtypes)),
        supertypes=tuple(
            sorted(str(value).casefold() for value in supertypes)
        ),
        colors=tuple(
            str(value).upper() for value in effective.get("colors", ())
        ),
        keywords=tuple(
            str(value).casefold() for value in effective.get("keywords", ())
        ),
        counters=FrozenMap(card.counters),
        mana_value=float(effective.get("mana_value") or 0),
        effective_power=exact_numeric_characteristic(
            card, effective, "power"
        ),
        effective_toughness=exact_numeric_characteristic(
            card, effective, "toughness"
        ),
        token=bool(card.is_token),
        physical_card=not card.is_token and getattr(card, "object_kind", "card") == "card",
        commander=bool(getattr(card,'is_commander',False)),
        tapped=bool(card.tapped),
        phased_out=bool(card.phased_out),
        face_down=getattr(card, "face_down", False) is True,
        sacrifice_prohibited=sacrifice_prohibited,
        public_rules_names=public_rules_names,
        known_to_actor=known_to_actor,
        attached_to_ref=attached_to_ref,
        battle_protector=getattr(card, "battle_protector", None),
        monstrous_value=card.monstrous_value,
        renowned=card.renowned,
        entered_this_turn=entered_this_turn,
        attacking=(card.attacking is not None if attacking is None else attacking),
        blocking=(card.blocking is not None if blocking is None else blocking),
        enchanted=enchanted,
        equipped=equipped,
        modified=(
            any(
                type(amount) is int and amount > 0
                for amount in card.counters.values()
            )
            or equipped
            if modified is None
            else modified
        ),
    )


def object_matches_query(
    row: ObjectQueryResult,
    spec: ObjectQuerySpec,
) -> bool:
    types = frozenset(row.types)
    subtypes = frozenset(row.subtypes)
    colors = frozenset(row.colors)
    return bool(
        (not spec.zones or row.zone in spec.zones)
        and (spec.owner is None or row.owner == spec.owner)
        and (spec.controller is None or row.controller == spec.controller)
        and (not spec.controlled_by_nonowner or bool(row.owner and row.controller and row.owner != row.controller))
        and (spec.commander is None or row.commander is spec.commander)
        and row.controller not in spec.excluded_controllers
        and set(spec.types_all).issubset(types)
        and (not spec.types_any or not types.isdisjoint(spec.types_any))
        and types.isdisjoint(spec.excluded_types)
        and set(spec.subtypes_all).issubset(subtypes)
        and (not spec.subtypes_any or not subtypes.isdisjoint(spec.subtypes_any))
        and subtypes.isdisjoint(spec.excluded_subtypes)
        and set(spec.supertypes_all).issubset(row.supertypes)
        and set(spec.excluded_supertypes).isdisjoint(row.supertypes)
        and set(spec.colors_all).issubset(colors)
        and (not spec.colors_any or not set(spec.colors_any).isdisjoint(colors))
        and colors.isdisjoint(spec.colors_none)
        and (spec.colorless is None or (not colors) is spec.colorless)
        and (
            spec.minimum_color_count is None
            or len(colors) >= spec.minimum_color_count
        )
        and set(spec.keywords_all).issubset(keyword_type_terms(row.keywords))
        and set(spec.keywords_none).isdisjoint(keyword_type_terms(row.keywords))
        and (spec.token is None or row.token is spec.token)
        and (spec.tapped is None or row.tapped is spec.tapped)
        and (spec.include_phased_out or not row.phased_out)
        and (
            spec.known_to_actor is None
            or row.known_to_actor is spec.known_to_actor
        )
        and (spec.exclude_ref is None or row.ref != spec.exclude_ref)
        and (spec.mana_value_max is None or row.mana_value <= spec.mana_value_max)
        and permanent_mana_value_matches(row, spec)
        and (not spec.any_of or any(object_matches_query(row, part) for part in spec.any_of))
        and (spec.numeric_characteristic is None or spec.numeric_characteristic.permits(
            power=row.effective_power, toughness=row.effective_toughness))
        and (
            spec.state_predicate is None
            or permanent_state_predicate_matches(
                spec.state_predicate,
                counters=row.counters,
                entered_this_turn=row.entered_this_turn,
                tapped=row.tapped,
                attacking=row.attacking,
                blocking=row.blocking,
                enchanted=row.enchanted,
                equipped=row.equipped,
                modified=row.modified,
                monstrous=row.monstrous_value is not None,
                face_down=row.face_down,
            )
        )
    )


_STANDARD_QUERY_OWNERS = (object_matches_query, keyword_type_terms, permanent_mana_value_matches)
_STANDARD_NUMERIC_OWNER = TargetNumericCharacteristicSpec.permits
_STANDARD_STATE_OWNER = permanent_state_predicate_matches
_STANDARD_TOTAL_COUNTER_OWNER = _state_query_owner.permanent_counter_total
_STANDARD_NAMED_COUNTER_OWNER = _state_query_owner._counter_kind_amount
_STATE_QUERY_FLAGS = (
    "entered_this_turn", "tapped", "attacking", "blocking", "enchanted", "equipped", "modified", "monstrous", "face_down",
)
_NATIVE_NUMERIC_KINDS = {
    TargetNumericCharacteristic.POWER: 0,
    TargetNumericCharacteristic.TOUGHNESS: 1,
    TargetNumericCharacteristic.POWER_OR_TOUGHNESS: 2,
    TargetNumericCharacteristic.TOTAL_POWER_AND_TOUGHNESS: 3,
    TargetNumericCharacteristic.POWER_AND_TOUGHNESS: 4,
}
_PACKED_QUERY_OPTIONS = (
    "owner", "controller", "excluded_controllers", "commander", "token", "tapped", "known_to_actor",
    "exclude_ref", "mana_value_max", "minimum_color_count", "keywords_all", "keywords_none",
)
_BATTLEFIELD_PLAN_FIELDS = {name for group in OBJECT_QUERY_PLAN_FIELDS for name in (
    (group,) if type(group) is str else group
)}
_PACKED_SPEC_FIELDS = set(_BATTLEFIELD_PLAN_FIELDS)
_PACKED_SPEC_FIELDS.update((*_PACKED_QUERY_OPTIONS, "controlled_by_nonowner", "numeric_characteristic", "state_predicate",
                            "any_of", "permanent_mana_value_max", "_serialization_version"))
_OTHER_SPEC_FIELDS = tuple((field.name, field.default) for field in fields(ObjectQuerySpec) if field.name not in _PACKED_SPEC_FIELDS)
_OTHER_CHARACTERISTIC_FIELDS = tuple(
    (field.name, field.default) for field in fields(ObjectQuerySpec)
    if field.name not in _BATTLEFIELD_PLAN_FIELDS | {"token", "_serialization_version"}
)


@lru_cache(maxsize=512)
def _native_query_plan(spec):
    packed = {field: getattr(spec, field) for field in _PACKED_QUERY_OPTIONS}
    packed["plan"] = packed_object_query(spec)
    packed["nonowner_control"] = spec.controlled_by_nonowner
    if spec.permanent_mana_value_max is not None:
        packed["mana_value_max"] = spec.permanent_mana_value_max
    numeric = spec.numeric_characteristic
    packed["numeric"] = _numeric_plan(numeric) if numeric is not None else None
    state = spec.state_predicate
    packed["state"] = _native_state_plan(state) if state is not None else None
    packed["counters"] = _native_counter_plan(state) if state is not None else None
    packed["receiver_union"] = [(packed_object_query(part), part.exclude_ref) for part in spec.any_of]
    return _quorune_rules_native.ObjectQueryPlan(packed)


def _native_state_plan(state):
    required = 0
    excluded = 0
    for position, name in enumerate(_STATE_QUERY_FLAGS):
        value = getattr(state, name)
        if value is True:
            required |= 1 << position
        elif value is False and name != "entered_this_turn":
            excluded |= 1 << position
    return required, excluded


def _native_state_facts(row):
    if type(row.counters) is not FrozenMap:
        return None
    flags = 0
    for position, name in enumerate(_STATE_QUERY_FLAGS):
        value = row.monstrous_value is not None if name == "monstrous" else getattr(row, name)
        if type(value) is not bool:
            return None
        flags |= int(value) << position
    return flags


def _native_counter_plan(state):
    if state.counter_absence is not None:
        return True, state.counter_absence.counter_name, 0
    if state.counter_name is not None:
        return False, state.counter_name, state.minimum_counter_count
    if state.minimum_total_counter_count is not None:
        return False, None, state.minimum_total_counter_count
    return None


def _native_counter_facts(row):
    facts = []
    total = 0
    for name, count in row.counters.items():
        if (type(name) is not str or not name or name != " ".join(name.casefold().split())
                or type(count) is not int or not 0 <= count < 2**64):
            return None
        facts.append((name, count))
        total += count
    return facts, total


def _native_object_table(rows, need_keywords, need_state, need_counters):
    facts = []
    for row in rows:
        if (type(row) is not ObjectQueryResult
                or not all(type(getattr(row, name)) is str for name in ("owner", "controller", "ref", "zone"))
                or not all(type(term) is str for values in (
                    row.types, row.subtypes, row.supertypes, row.colors,
                ) for term in values)
                or not all(type(getattr(row, name)) is bool for name in (
                    "commander", "token", "tapped", "known_to_actor", "phased_out",
                ))
                or type(row.mana_value) not in (int, float)
                or type(row.mana_value) is int and abs(row.mana_value) >= 2**53
                or any(value is not None and type(value) is not int
                       for value in (row.effective_power, row.effective_toughness))):
            return None
        state = _native_state_facts(row) if need_state else None
        if need_state and state is None:
            return None
        counters = total = None
        if need_counters:
            numeric_counters = _native_counter_facts(row)
            if numeric_counters is None:
                return None
            counters, total = numeric_counters
        facts.append({
            "row": (row.zone, row.types, row.subtypes, row.supertypes, row.colors, row.phased_out),
            "owner": row.owner, "controller": row.controller, "reference": row.ref,
            "commander": row.commander, "token": row.token, "tapped": row.tapped,
            "known_to_actor": row.known_to_actor, "mana_value": row.mana_value,
            "keyword_types": tuple(keyword_type_terms(row.keywords)) if need_keywords else (),
            "power": row.effective_power, "toughness": row.effective_toughness,
            "state_flags": state,
            "counters": counters, "counter_total": total,
        })
    return _quorune_rules_native.ObjectTable(facts)


def _query_objects_native(rows, spec):
    if type(spec) is not ObjectQuerySpec or any(getattr(spec, name) != default for name, default in _OTHER_SPEC_FIELDS):
        return None
    if type(spec.mana_value_max) is int and abs(spec.mana_value_max) >= 2**53:
        return None
    if spec.permanent_mana_value_max is not None and (
        spec.mana_value_max is not None or type(spec.permanent_mana_value_max) is not int
        or not 0 <= spec.permanent_mana_value_max <= 20
    ):
        return None
    if spec.any_of and any(type(part) is not ObjectQuerySpec for part in spec.any_of):
        return None
    numeric = spec.numeric_characteristic
    if numeric is not None and not _supports_native_numeric(numeric):
        return None
    state = spec.state_predicate
    if state is not None and (
        type(state) is not PermanentStatePredicateSpec or permanent_state_predicate_matches is not _STANDARD_STATE_OWNER
        or type(state.entered_this_turn) is not bool
        or state.face_down is not None and state.face_down is not True
        or any(value is not None and type(value) is not bool
               for value in (getattr(state, name) for name in _STATE_QUERY_FLAGS))
        or state.counter_absence is not None and type(state.counter_absence) is not CounterAbsenceSpec
    ):
        return None
    counters = state is not None and _native_counter_plan(state) is not None
    if counters and (_state_query_owner.permanent_counter_total is not _STANDARD_TOTAL_COUNTER_OWNER
                     or _state_query_owner._counter_kind_amount is not _STANDARD_NAMED_COUNTER_OWNER):
        return None
    need_keywords = bool(spec.keywords_all or spec.keywords_none)
    try:
        table = read_native_object_table(rows, need_keywords, state is not None, counters,
                                         lambda keywords, flags, counts: _native_object_table(rows, keywords, flags, counts))
        if table is None:
            return None
        indices = table.select(_native_query_plan(spec))
    except (TypeError, ValueError, UnicodeError, OverflowError):
        return None
    return tuple(rows[index] for index in indices)


def _supports_native_numeric(numeric) -> bool:
    return (type(numeric) is TargetNumericCharacteristicSpec
            and type(numeric.characteristic) is TargetNumericCharacteristic
            and type(numeric.comparison) is TargetNumericComparison
            and type(numeric.value) is int and 0 <= numeric.value < 2**63
            and TargetNumericCharacteristicSpec.permits is _STANDARD_NUMERIC_OWNER)


def _numeric_plan(numeric: TargetNumericCharacteristicSpec):
    return (_NATIVE_NUMERIC_KINDS[numeric.characteristic],
            numeric.comparison is TargetNumericComparison.AT_LEAST, numeric.value)


@lru_cache(maxsize=512)
def _is_direct_numeric_creature_query(spec: ObjectQuerySpec) -> bool:
    return spec == ObjectQuerySpec(
        zones=("battlefield",), types_all=("creature",), controller=spec.controller,
        numeric_characteristic=spec.numeric_characteristic,
    )


def _query_numeric_creatures_native(rows, spec):
    if (type(rows) is not tuple or type(spec) is not ObjectQuerySpec
            or not _supports_native_numeric(spec.numeric_characteristic)
            or not (spec.controller is None or type(spec.controller) is str)):
        return None
    try:
        if not _is_direct_numeric_creature_query(spec):
            return None
        indices = _quorune_rules_native.numeric_creature_positions(
            rows, ObjectQueryResult, spec.controller, _numeric_plan(spec.numeric_characteristic),
        )
    except (TypeError, ValueError, UnicodeError, OverflowError):
        return None
    return None if indices is None else tuple(rows[index] for index in indices)


def query_objects(
    rows: Iterable[ObjectQueryResult],
    spec: ObjectQuerySpec,
) -> tuple[ObjectQueryResult, ...]:
    """Filter immutable rules facts without applying target legality."""

    if (_quorune_rules_native is not None and type(rows) in (list, tuple) and len(rows) >= 8
            and standard_object_matchers_active()):
        result = _query_objects_native(rows, spec)
        if result is None:
            result = _query_numeric_creatures_native(rows, spec)
        if result is not None:
            return result
    return tuple(row for row in rows if object_matches_query(row, spec))


def standard_object_matchers_active() -> bool:
    return all(hook is owner for hook, owner in zip(
        (object_matches_query, keyword_type_terms, permanent_mana_value_matches), _STANDARD_QUERY_OWNERS,
    ))


@lru_cache(maxsize=128)
def _characteristic_count_plans(specs: tuple[ObjectQuerySpec, ...]):
    if any(type(spec) is not ObjectQuerySpec or any(getattr(spec, field) != default
           for field, default in _OTHER_CHARACTERISTIC_FIELDS) for spec in specs):
        return None
    return [(packed_object_query(spec), spec.token) for spec in specs]


def count_characteristic_matches(
    rows: Iterable[ObjectQueryResult], specs: tuple[ObjectQuerySpec, ...],
) -> int:
    """Count each row once if any closed characteristic query admits it."""
    if _quorune_rules_native is not None and standard_object_matchers_active():
        try:
            plans = _characteristic_count_plans(specs)
        except TypeError:
            plans = None
        if plans is not None:
            rows = tuple(rows)
            if len(rows) >= 8 and all(
                type(row) is ObjectQueryResult and type(row.zone) is str
                and type(row.token) is type(row.phased_out) is bool
                and all(type(values) is tuple and all(type(term) is str for term in values)
                        for values in (row.types, row.subtypes, row.supertypes, row.colors, row.keywords))
                for row in rows
            ):
                try:
                    return _quorune_rules_native.count_characteristic_matches([
                        ((row.zone, row.types, row.subtypes, row.supertypes, row.colors, row.phased_out), row.token)
                        for row in rows
                    ], plans)
                except (TypeError, ValueError, UnicodeError, OverflowError):
                    pass
    return sum(any(object_matches_query(row, spec) for spec in specs) for row in rows)


__all__ = [
    "ObjectQueryError",
    "ObjectQueryResult",
    "ObjectQuerySpec",
    "exact_numeric_characteristic",
    "object_matches_query",
    "object_query_result",
    "query_objects",
    "validate_chosen_damage_source_predicate",
]
