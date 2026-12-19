from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Any, Mapping, TypeAlias

from .damage_prevention_scope import DamageModifierError, DamagePreventionScope, _exact_fields, _strings
from .damage_source import DamageError, DamageSourceSnapshot
from .replacement.immutable import FrozenMap, thaw_value
from .object_predicate import (
    ObjectQueryError,
    ObjectQuerySpec,
    validate_chosen_damage_source_predicate,
)
from .prevention_triggers import (
    PreventionTriggeredAbility,
    PreventionTriggerError,
)


SHIELD_COUNTER_DAMAGE_VERSION_FIELD = "shield_counter_damage_version"


def read_shield_counter_damage_version(data: Mapping[str, Any]) -> int | None:
    if SHIELD_COUNTER_DAMAGE_VERSION_FIELD not in data:
        return None
    version = data[SHIELD_COUNTER_DAMAGE_VERSION_FIELD]
    if type(version) is not int or version != 1:
        raise DamageModifierError("Unsupported shield counter damage version")
    return version


class PreventionMode(str, Enum):
    AMOUNT = "amount"
    NEXT_INSTANCE = "next_instance"
    ALL = "all"


class DamageModifierDuration(str, Enum):
    UNTIL_END_OF_TURN = "until_end_of_turn"
    UNTIL_CONTROLLER_NEXT_TURN = "until_controller_next_turn"
    UNTIL_USED = "until_used"


class PreventionDamageKind(str, Enum):
    ANY = "any"
    COMBAT = "combat"
    NONCOMBAT = "noncombat"


class PreventionRecipientKind(str, Enum):
    ANY = "any"
    PLAYER = "player"


@dataclass(frozen=True, slots=True)
class DamageSubject:
    ref: str
    kind: str
    controller: str
    object_id: str | None = None
    logical_object_id: str | None = None
    owner: str | None = None

    def __post_init__(self) -> None:
        ref = str(self.ref or "")
        kind = str(self.kind or "")
        controller = str(self.controller or "")
        object_id = str(self.object_id or "") or None
        logical_id = str(self.logical_object_id or "") or None
        owner = str(self.owner or "") or None
        if not ref or not controller or kind not in {
            "any",
            "player",
            "permanent",
        }:
            raise DamageModifierError(
                "A damage subject requires a player or permanent identity"
            )
        if kind in {"any", "player"}:
            if any(value is not None for value in (object_id, logical_id, owner)):
                raise DamageModifierError(
                    "A nonpermanent damage subject cannot carry object identity"
                )
        elif not all((object_id, logical_id, owner)):
            raise DamageModifierError(
                "A permanent damage subject requires complete object identity"
            )
        object.__setattr__(self, "ref", ref)
        object.__setattr__(self, "kind", kind)
        object.__setattr__(self, "controller", controller)
        object.__setattr__(self, "object_id", object_id)
        object.__setattr__(self, "logical_object_id", logical_id)
        object.__setattr__(self, "owner", owner)

    def event_conditions(self) -> dict[str, Any]:
        result: dict[str, Any] = {"amount": {"gt": 0}}
        if self.kind == "any":
            return result
        result["target"] = {"eq": self.ref}
        result["target_kind"] = {"eq": self.kind}
        if self.kind == "permanent":
            result["target_object_id"] = {"eq": self.object_id}
            result["target_logical_object_id"] = {
                "eq": self.logical_object_id
            }
        return result

    def to_dict(self) -> dict[str, Any]:
        return {
            "ref": self.ref,
            "kind": self.kind,
            "controller": self.controller,
            "object_id": self.object_id,
            "logical_object_id": self.logical_object_id,
            "owner": self.owner,
        }

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> "DamageSubject":
        _exact_fields(
            value,
            {
                "ref",
                "kind",
                "controller",
                "object_id",
                "logical_object_id",
                "owner",
            },
            label="Damage subject",
        )
        return cls(
            ref=str(value["ref"] or ""),
            kind=str(value["kind"] or ""),
            controller=str(value["controller"] or ""),
            object_id=(
                str(value["object_id"])
                if value["object_id"] is not None
                else None
            ),
            logical_object_id=(
                str(value["logical_object_id"])
                if value["logical_object_id"] is not None
                else None
            ),
            owner=(str(value["owner"]) if value["owner"] is not None else None),
        )

_CHOSEN_SOURCE_IDENTITY_FIELDS = (
    "logical_object_id",
    "oracle_id",
    "printed_name",
    "controller",
    "owner",
    "zone",
)
_PERMANENT_SPELL_TYPES = frozenset(
    {"artifact", "battle", "creature", "enchantment", "planeswalker"}
)


def _normalize_chosen_source(source: ChosenDamageSource) -> None:
    for field_name in ("colors",):
        object.__setattr__(
            source,
            field_name,
            tuple(
                sorted(
                    {
                        str(value).upper()
                        for value in getattr(source, field_name)
                        if str(value)
                    }
                )
            ),
        )
    for field_name in (
        "types",
        "subtypes",
        "supertypes",
        "keywords",
    ):
        object.__setattr__(
            source,
            field_name,
            tuple(
                sorted(
                    {
                        str(value).casefold()
                        for value in getattr(source, field_name)
                        if str(value)
                    }
                )
            ),
        )
    for field_name in _CHOSEN_SOURCE_IDENTITY_FIELDS:
        raw = getattr(source, field_name)
        value = str(raw) if raw is not None else None
        if value == "":
            raise DamageModifierError(
                "Chosen source snapshot strings cannot be empty"
            )
        object.__setattr__(source, field_name, value)
    object.__setattr__(
        source,
        "identity_keys",
        tuple(
            sorted(
                {str(value) for value in source.identity_keys if str(value)}
            )
        ),
    )


def chosen_permanent_successor(object_id: str, logical_id: str) -> str:
    """CR 400.7c carries only this spell's prevention to its immediate successor."""
    from .stack_resolution_authority_model import permanent_entry_counter
    oid, separator, raw = logical_id.rpartition("@")
    if (not separator or oid != object_id or not raw.isascii() or not raw.isdecimal()
            or raw != str(int(raw))):
        raise DamageModifierError("Invalid permanent spell identity")
    return f"{oid}@{permanent_entry_counter(int(raw), 1)}"


def _expected_chosen_source_identity_keys(
    source: ChosenDamageSource,
) -> set[str]:
    expected = {f"{source.logical_object_id}|{source.zone}"}
    if source.zone == "stack" and set(source.types).intersection(
        _PERMANENT_SPELL_TYPES
    ):
        arrival = (chosen_permanent_successor(source.object_id, source.logical_object_id)
                   if source.snapshot_version == 4 else source.logical_object_id)
        expected.add(f"{arrival}|battlefield")
    elif source.snapshot_version == 4:
        raise DamageModifierError("A successor binding requires a permanent spell")
    return expected


def _validate_chosen_source(source: ChosenDamageSource) -> None:
    version = source.snapshot_version
    if type(version) is not int or version not in {0, 1, 2, 3, 4}:
        raise DamageModifierError(
            "A chosen damage source has an unsupported snapshot version"
        )
    snapshot_values = (
        source.required_subtypes,
        source.required_supertypes,
        source.required_keywords,
        source.allowed_colors,
        source.types,
        source.subtypes,
        source.supertypes,
        source.colors,
        source.keywords,
    )
    if version == 0 and (
        any(
            getattr(source, field_name) is not None
            for field_name in _CHOSEN_SOURCE_IDENTITY_FIELDS
        )
        or any(snapshot_values)
    ):
        raise DamageModifierError(
            "Legacy chosen sources cannot carry versioned snapshot facts"
        )
    if version and not all(
        getattr(source, field_name)
        for field_name in _CHOSEN_SOURCE_IDENTITY_FIELDS
    ):
        raise DamageModifierError(
            "A versioned chosen source requires a complete identity snapshot"
        )
    if version in {2, 3, 4} and not source.identity_keys:
        raise DamageModifierError(
            "An incarnation-safe chosen source requires identity keys"
        )
    if version in {2, 3, 4} and set(source.identity_keys) != (
        _expected_chosen_source_identity_keys(source)
    ):
        raise DamageModifierError(
            "Chosen source identity keys do not match its snapshot"
        )
    if version not in {2, 3, 4} and source.identity_keys:
        raise DamageModifierError(
            "Only incarnation-safe chosen sources carry identity keys"
        )
    if version not in {2, 3, 4} and any(
        (
            source.predicate.subtypes_all,
            source.predicate.supertypes_all,
            source.predicate.keywords_all,
            source.predicate.colors_any,
        )
    ):
        raise DamageModifierError(
            "Only incarnation-safe chosen sources carry extended filters"
        )
    if version in {3, 4}:
        try:
            validate_chosen_damage_source_predicate(source.predicate)
        except ObjectQueryError as exc:
            raise DamageModifierError(str(exc)) from exc
    elif source.predicate.excluded_types or any(
        value is not None
        for value in (source.predicate.token, source.predicate.tapped)
    ):
        raise DamageModifierError(
            "Chosen source predicate uses unsupported changing characteristics"
        )


@dataclass(frozen=True, slots=True, init=False)
class ChosenDamageSource:
    ref: str
    object_id: str
    predicate: ObjectQuerySpec
    # Version zero is the additive Game Record v3 compatibility shape used by
    # historical checkpoints. Version one is the first complete LKI snapshot;
    # version two adds exact incarnation/permanent-spell continuity keys.
    # Version three stores one canonical ObjectQuerySpec instead of parallel
    # characteristic-filter fields.
    snapshot_version: int = 0
    logical_object_id: str | None = None
    oracle_id: str | None = None
    printed_name: str | None = None
    controller: str | None = None
    owner: str | None = None
    zone: str | None = None
    types: tuple[str, ...] = ()
    subtypes: tuple[str, ...] = ()
    supertypes: tuple[str, ...] = ()
    colors: tuple[str, ...] = ()
    keywords: tuple[str, ...] = ()
    identity_keys: tuple[str, ...] = ()

    def __init__(
        self,
        ref: str,
        object_id: str,
        required_colors: tuple[str, ...] = (),
        allowed_colors: tuple[str, ...] = (),
        required_types: tuple[str, ...] = (),
        required_subtypes: tuple[str, ...] = (),
        required_supertypes: tuple[str, ...] = (),
        required_keywords: tuple[str, ...] = (),
        snapshot_version: int = 0,
        logical_object_id: str | None = None,
        oracle_id: str | None = None,
        printed_name: str | None = None,
        controller: str | None = None,
        owner: str | None = None,
        zone: str | None = None,
        types: tuple[str, ...] = (),
        subtypes: tuple[str, ...] = (),
        supertypes: tuple[str, ...] = (),
        colors: tuple[str, ...] = (),
        keywords: tuple[str, ...] = (),
        identity_keys: tuple[str, ...] = (),
        *,
        predicate: ObjectQuerySpec | None = None,
    ) -> None:
        legacy_filters = (
            required_colors,
            allowed_colors,
            required_types,
            required_subtypes,
            required_supertypes,
            required_keywords,
        )
        if predicate is not None and any(legacy_filters):
            raise DamageModifierError(
                "Chosen sources cannot mix canonical and legacy predicates"
            )
        try:
            canonical = predicate or ObjectQuerySpec(
                colors_all=required_colors,
                colors_any=allowed_colors,
                types_all=required_types,
                subtypes_all=required_subtypes,
                supertypes_all=required_supertypes,
                keywords_all=required_keywords,
            )
        except ObjectQueryError as exc:
            raise DamageModifierError(str(exc)) from exc
        for field_name, value in (
            ("ref", ref),
            ("object_id", object_id),
            ("predicate", canonical),
            ("snapshot_version", snapshot_version),
            ("logical_object_id", logical_object_id),
            ("oracle_id", oracle_id),
            ("printed_name", printed_name),
            ("controller", controller),
            ("owner", owner),
            ("zone", zone),
            ("types", tuple(types)),
            ("subtypes", tuple(subtypes)),
            ("supertypes", tuple(supertypes)),
            ("colors", tuple(colors)),
            ("keywords", tuple(keywords)),
            ("identity_keys", tuple(identity_keys)),
        ):
            object.__setattr__(self, field_name, value)
        self.__post_init__()

    def __post_init__(self) -> None:
        ref = str(self.ref or "")
        object_id = str(self.object_id or "")
        if not ref or not object_id:
            raise DamageModifierError(
                "A chosen damage source requires stable physical identity"
            )
        object.__setattr__(self, "ref", ref)
        object.__setattr__(self, "object_id", object_id)
        if not isinstance(self.predicate, ObjectQuerySpec):
            raise DamageModifierError(
                "A chosen damage source requires a typed predicate"
            )
        _normalize_chosen_source(self)
        _validate_chosen_source(self)

    @property
    def required_colors(self) -> tuple[str, ...]:
        return self.predicate.colors_all

    @property
    def allowed_colors(self) -> tuple[str, ...]:
        return self.predicate.colors_any

    @property
    def required_types(self) -> tuple[str, ...]:
        return self.predicate.types_all

    @property
    def required_subtypes(self) -> tuple[str, ...]:
        return self.predicate.subtypes_all

    @property
    def required_supertypes(self) -> tuple[str, ...]:
        return self.predicate.supertypes_all

    @property
    def required_keywords(self) -> tuple[str, ...]:
        return self.predicate.keywords_all

    def event_conditions(self) -> dict[str, Any]:
        result: dict[str, Any] = (
            {"source_identity_key": {"in": list(self.identity_keys)}}
            if self.snapshot_version in {2, 3, 4}
            else {"source_object_id": {"eq": self.object_id}}
        )
        color_conditions: dict[str, Any] = {}
        if self.required_colors:
            color_conditions["contains_all"] = list(self.required_colors)
        if self.allowed_colors:
            color_conditions["contains_any"] = list(self.allowed_colors)
        if color_conditions:
            result["source_colors"] = color_conditions
        if self.required_types:
            result["source_types"] = {
                "contains_all": list(self.required_types)
            }
        if self.required_subtypes:
            result["source_subtypes"] = {
                "contains_all": list(self.required_subtypes)
            }
        if self.required_supertypes:
            result["source_supertypes"] = {
                "contains_all": list(self.required_supertypes)
            }
        if self.required_keywords:
            result["source_keywords"] = {
                "contains_all": list(self.required_keywords)
            }
        if self.predicate.controller is not None:
            result["source_controller"] = {
                "eq": self.predicate.controller
            }
        if self.predicate.owner is not None:
            result["source_owner"] = {"eq": self.predicate.owner}
        return result

    def to_dict(self) -> dict[str, Any]:
        if self.snapshot_version in {3, 4}:
            return {
                "ref": self.ref,
                "object_id": self.object_id,
                "predicate": self.predicate.to_dict(),
                "snapshot_version": self.snapshot_version,
                "logical_object_id": self.logical_object_id,
                "oracle_id": self.oracle_id,
                "printed_name": self.printed_name,
                "controller": self.controller,
                "owner": self.owner,
                "zone": self.zone,
                "types": list(self.types),
                "subtypes": list(self.subtypes),
                "supertypes": list(self.supertypes),
                "colors": list(self.colors),
                "keywords": list(self.keywords),
                "identity_keys": list(self.identity_keys),
            }
        result = {
            "ref": self.ref,
            "object_id": self.object_id,
            "required_colors": list(self.required_colors),
            "required_types": list(self.required_types),
        }
        if self.snapshot_version == 2:
            result.update(
                {
                    "required_subtypes": list(self.required_subtypes),
                    "required_supertypes": list(self.required_supertypes),
                    "required_keywords": list(self.required_keywords),
                    "allowed_colors": list(self.allowed_colors),
                }
            )
        if self.snapshot_version:
            result.update(
                {
                    "snapshot_version": self.snapshot_version,
                    "logical_object_id": self.logical_object_id,
                    "oracle_id": self.oracle_id,
                    "printed_name": self.printed_name,
                    "controller": self.controller,
                    "owner": self.owner,
                    "zone": self.zone,
                    "types": list(self.types),
                    "subtypes": list(self.subtypes),
                    "supertypes": list(self.supertypes),
                    "colors": list(self.colors),
                    "keywords": list(self.keywords),
                    **(
                        {"identity_keys": list(self.identity_keys)}
                        if self.snapshot_version == 2
                        else {}
                    ),
                }
            )
        return result

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> "ChosenDamageSource":
        legacy = {"ref", "object_id", "required_colors", "required_types"}
        versioned = legacy | {
            "snapshot_version",
            "logical_object_id",
            "oracle_id",
            "printed_name",
            "controller",
            "owner",
            "zone",
            "types",
            "subtypes",
            "supertypes",
            "colors",
            "keywords",
        }
        incarnation_safe = versioned | {
            "required_subtypes",
            "required_supertypes",
            "required_keywords",
            "allowed_colors",
            "identity_keys",
        }
        canonical = {
            "ref",
            "object_id",
            "predicate",
            "snapshot_version",
            "logical_object_id",
            "oracle_id",
            "printed_name",
            "controller",
            "owner",
            "zone",
            "types",
            "subtypes",
            "supertypes",
            "colors",
            "keywords",
            "identity_keys",
        }
        raw_snapshot_version = value.get("snapshot_version", 0)
        if type(raw_snapshot_version) is not int:
            raise DamageModifierError(
                "Chosen source snapshot versions must be integers"
            )
        snapshot_version = raw_snapshot_version
        _exact_fields(
            value,
            (
                canonical
                if snapshot_version in {3, 4}
                else incarnation_safe
                if snapshot_version == 2
                else (versioned if "snapshot_version" in value else legacy)
            ),
            label="Chosen damage source",
        )
        if snapshot_version in {3, 4}:
            raw_predicate = value["predicate"]
            try:
                predicate = ObjectQuerySpec.from_dict(raw_predicate)
            except ObjectQueryError as exc:
                raise DamageModifierError(str(exc)) from exc
            return cls(
                ref=str(value["ref"] or ""),
                object_id=str(value["object_id"] or ""),
                predicate=predicate,
                snapshot_version=snapshot_version,
                logical_object_id=value.get("logical_object_id"),
                oracle_id=value.get("oracle_id"),
                printed_name=value.get("printed_name"),
                controller=value.get("controller"),
                owner=value.get("owner"),
                zone=value.get("zone"),
                types=_strings(value.get("types", ()), label="Source snapshot types"),
                subtypes=_strings(value.get("subtypes", ()), label="Source snapshot subtypes"),
                supertypes=_strings(
                    value.get("supertypes", ()),
                    label="Source snapshot supertypes",
                ),
                colors=_strings(value.get("colors", ()), label="Source snapshot colors"),
                keywords=_strings(value.get("keywords", ()), label="Source snapshot keywords"),
                identity_keys=_strings(
                    value.get("identity_keys", ()),
                    label="Source identity keys",
                ),
            )
        return cls(
            ref=str(value["ref"] or ""),
            object_id=str(value["object_id"] or ""),
            required_colors=_strings(
                value["required_colors"], label="Required source colors"
            ),
            allowed_colors=_strings(
                value.get("allowed_colors", ()), label="Allowed source colors"
            ),
            required_types=_strings(
                value["required_types"], label="Required source types"
            ),
            required_subtypes=_strings(
                value.get("required_subtypes", ()),
                label="Required source subtypes",
            ),
            required_supertypes=_strings(
                value.get("required_supertypes", ()),
                label="Required source supertypes",
            ),
            required_keywords=_strings(
                value.get("required_keywords", ()),
                label="Required source keywords",
            ),
            snapshot_version=snapshot_version,
            logical_object_id=value.get("logical_object_id"),
            oracle_id=value.get("oracle_id"),
            printed_name=value.get("printed_name"),
            controller=value.get("controller"),
            owner=value.get("owner"),
            zone=value.get("zone"),
            types=_strings(value.get("types", ()), label="Source snapshot types"),
            subtypes=_strings(
                value.get("subtypes", ()), label="Source snapshot subtypes"
            ),
            supertypes=_strings(
                value.get("supertypes", ()), label="Source snapshot supertypes"
            ),
            colors=_strings(value.get("colors", ()), label="Source snapshot colors"),
            keywords=_strings(
                value.get("keywords", ()), label="Source snapshot keywords"
            ),
            identity_keys=_strings(
                value.get("identity_keys", ()), label="Source identity keys"
            ),
        )


@dataclass(frozen=True, slots=True)
class GainLifePreventionAftermath:
    player: str
    per_prevented: int = 0
    fixed_amount: int = 0
    schema_version: int = 1

    def __post_init__(self) -> None:
        if not str(self.player or ""):
            raise DamageModifierError("Prevention life gain requires a player")
        if self.schema_version != 1:
            raise DamageModifierError(
                "Unsupported prevention aftermath schema version"
            )
        if (
            type(self.per_prevented) is not int
            or self.per_prevented < 0
            or type(self.fixed_amount) is not int
            or self.fixed_amount < 0
            or not (self.per_prevented or self.fixed_amount)
        ):
            raise DamageModifierError(
                "Prevention life gain requires a positive fixed or scaled amount"
            )

    def amount(self, prevented: int) -> int:
        return self.fixed_amount + self.per_prevented * prevented

    def to_dict(self) -> dict[str, Any]:
        return {
            "kind": "gain_life",
            "schema_version": self.schema_version,
            "player": self.player,
            "per_prevented": self.per_prevented,
            "fixed_amount": self.fixed_amount,
        }


@dataclass(frozen=True, slots=True)
class PlaceCountersPreventionAftermath:
    subject: DamageSubject
    counter_name: str
    placing_player: str
    per_prevented: int = 0
    fixed_amount: int = 0
    schema_version: int = 1

    def __post_init__(self) -> None:
        if (
            not isinstance(self.subject, DamageSubject)
            or self.subject.kind != "permanent"
        ):
            raise DamageModifierError(
                "Prevention counter aftermath requires a permanent"
            )
        counter = " ".join(str(self.counter_name).casefold().split())
        if not counter or not str(self.placing_player or ""):
            raise DamageModifierError(
                "Prevention counter aftermath requires counter and player"
            )
        object.__setattr__(self, "counter_name", counter)
        if self.counts_unpreventable:
            if (type(self.schema_version) is not int or counter != "+1/+1" or type(self.per_prevented) is not int
                    or self.per_prevented != 1 or type(self.fixed_amount) is not int or self.fixed_amount != 0):
                raise DamageModifierError("Unpreventable damage aftermath requires one +1/+1 counter per damage")
            return
        if self.schema_version != 1:
            raise DamageModifierError(
                "Unsupported prevention aftermath schema version"
            )
        if (
            type(self.per_prevented) is not int
            or self.per_prevented < 0
            or type(self.fixed_amount) is not int
            or self.fixed_amount < 0
            or not (self.per_prevented or self.fixed_amount)
        ):
            raise DamageModifierError(
                "Prevention counter aftermath requires a positive fixed or scaled amount"
            )

    def amount(self, prevented: int) -> int:
        return self.fixed_amount + self.per_prevented * prevented

    @property
    def counts_unpreventable(self) -> bool:
        return self.schema_version == 2

    def to_dict(self) -> dict[str, Any]:
        return {
            "kind": "place_counters",
            "schema_version": self.schema_version,
            "subject": self.subject.to_dict(),
            "counter_name": self.counter_name,
            "placing_player": self.placing_player,
            "per_prevented": self.per_prevented,
            "fixed_amount": self.fixed_amount,
        }


PREVENTED_SOURCE_REFLECTION = "prevented_source_creature_or_controller"


@dataclass(frozen=True, slots=True)
class DamageAftermathRecipient:
    """Closed recipient vocabulary for a CR 615.5 damage result."""

    kind: str
    subject: DamageSubject | None = None

    def __post_init__(self) -> None:
        if self.kind == "fixed":
            if not isinstance(self.subject, DamageSubject) or self.subject.kind == "any":
                raise DamageModifierError(
                    "A fixed prevention-damage recipient requires a player or permanent"
                )
            return
        if self.kind in {"prevented_source_controller", PREVENTED_SOURCE_REFLECTION} and self.subject is None:
            return
        raise DamageModifierError(
            "Prevention-damage recipient kind is unsupported or malformed"
        )

    def to_dict(self) -> dict[str, Any]:
        result: dict[str, Any] = {"kind": self.kind}
        if self.subject is not None:
            result["subject"] = self.subject.to_dict()
        return result

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> "DamageAftermathRecipient":
        if not isinstance(value, Mapping):
            raise DamageModifierError(
                "Prevention-damage recipient must be an object"
            )
        kind = value.get("kind")
        expected = {"kind", "subject"} if kind == "fixed" else {"kind"}
        _exact_fields(value, expected, label="Prevention-damage recipient")
        raw_subject = value.get("subject")
        if raw_subject is not None and not isinstance(raw_subject, Mapping):
            raise DamageModifierError(
                "Prevention-damage recipient subject must be an object"
            )
        return cls(
            kind=str(kind or ""),
            subject=(
                DamageSubject.from_dict(raw_subject)
                if isinstance(raw_subject, Mapping)
                else None
            ),
        )


@dataclass(frozen=True, slots=True)
class DealDamagePreventionAftermath:
    """Typed CR 615.5 damage instruction pinned at shield creation."""

    source: DamageSourceSnapshot
    recipient: DamageAftermathRecipient
    per_prevented: int = 0
    fixed_amount: int = 0
    schema_version: int = 1

    def __post_init__(self) -> None:
        if not isinstance(self.source, DamageSourceSnapshot) or not isinstance(
            self.recipient, DamageAftermathRecipient
        ):
            raise DamageModifierError(
                "Prevention damage aftermath requires typed source and recipient"
            )
        reflected = self.recipient.kind == PREVENTED_SOURCE_REFLECTION
        expected_version = 2 if reflected else 1
        if type(self.schema_version) is not int or self.schema_version != expected_version:
            raise DamageModifierError("Unsupported prevention aftermath schema version")
        if (
            type(self.per_prevented) is not int
            or self.per_prevented < 0
            or type(self.fixed_amount) is not int
            or self.fixed_amount < 0
            or not (self.per_prevented or self.fixed_amount)
            or reflected and (self.per_prevented != 1 or self.fixed_amount != 0)
        ):
            raise DamageModifierError(
                "Prevention damage requires a valid fixed or actual-prevented amount"
            )

    def amount(self, prevented: int) -> int:
        return self.fixed_amount + self.per_prevented * prevented

    def to_dict(self) -> dict[str, Any]:
        return {
            "kind": "deal_damage",
            "schema_version": self.schema_version,
            "source": self.source.to_dict(),
            "recipient": self.recipient.to_dict(),
            "per_prevented": self.per_prevented,
            "fixed_amount": self.fixed_amount,
        }


@dataclass(frozen=True, slots=True)
class CreateTokensPreventionAftermath:
    """A fixed ordinary creature recipe, once for each actually prevented point."""

    name: str
    characteristics: FrozenMap

    def __post_init__(self):
        if type(self.name) is not str or not self.name or not isinstance(self.characteristics, Mapping):
            raise DamageModifierError("Token aftermath requires a fixed creature definition")
        type_line = self.characteristics.get("type_line")
        if type(type_line) is not str or not type_line.startswith("Token Creature"):
            raise DamageModifierError("Token aftermath accepts only ordinary creature tokens")
        object.__setattr__(self, "characteristics", FrozenMap(self.characteristics))

    def to_dict(self):
        return {"kind": "create_tokens", "schema_version": 1, "name": self.name,
                "characteristics": thaw_value(self.characteristics)}

    @classmethod
    def from_dict(cls, value):
        if (not isinstance(value, Mapping) or set(value) != {"kind", "schema_version", "name", "characteristics"}
                or value["kind"] != "create_tokens" or type(value["schema_version"]) is not int
                or value["schema_version"] != 1):
            raise DamageModifierError("Token aftermath has a closed versioned recipe")
        return cls(value["name"], value["characteristics"])


PreventionAftermath: TypeAlias = (
    GainLifePreventionAftermath
    | PlaceCountersPreventionAftermath
    | DealDamagePreventionAftermath
    | CreateTokensPreventionAftermath
)


def prevention_aftermath_from_dict(
    value: Mapping[str, Any],
) -> PreventionAftermath:
    if not isinstance(value, Mapping):
        raise DamageModifierError("Prevention aftermath must be an object")
    kind = value.get("kind")
    if kind == "create_tokens":
        return CreateTokensPreventionAftermath.from_dict(value)
    if kind == "gain_life":
        _exact_fields(
            value,
            {
                "kind",
                "schema_version",
                "player",
                "per_prevented",
                "fixed_amount",
            },
            label="Prevention life aftermath",
        )
        return GainLifePreventionAftermath(
            player=str(value["player"] or ""),
            per_prevented=value["per_prevented"],
            fixed_amount=value["fixed_amount"],
            schema_version=value["schema_version"],
        )
    if kind == "place_counters":
        _exact_fields(
            value,
            {
                "kind",
                "schema_version",
                "subject",
                "counter_name",
                "placing_player",
                "per_prevented",
                "fixed_amount",
            },
            label="Prevention counter aftermath",
        )
        subject = value["subject"]
        if not isinstance(subject, Mapping):
            raise DamageModifierError(
                "Prevention counter aftermath subject must be an object"
            )
        return PlaceCountersPreventionAftermath(
            subject=DamageSubject.from_dict(subject),
            counter_name=str(value["counter_name"] or ""),
            placing_player=str(value["placing_player"] or ""),
            per_prevented=value["per_prevented"],
            fixed_amount=value["fixed_amount"],
            schema_version=value["schema_version"],
        )
    if kind == "deal_damage":
        _exact_fields(
            value,
            {
                "kind",
                "schema_version",
                "source",
                "recipient",
                "per_prevented",
                "fixed_amount",
            },
            label="Prevention damage aftermath",
        )
        source = value["source"]
        recipient = value["recipient"]
        if not isinstance(source, Mapping) or not isinstance(recipient, Mapping):
            raise DamageModifierError(
                "Prevention damage aftermath source or recipient is malformed"
            )
        try:
            source_snapshot = DamageSourceSnapshot.from_dict(dict(source))
        except DamageError as exc:
            raise DamageModifierError(str(exc)) from exc
        return DealDamagePreventionAftermath(
            source=source_snapshot,
            recipient=DamageAftermathRecipient.from_dict(recipient),
            per_prevented=value["per_prevented"],
            fixed_amount=value["fixed_amount"],
            schema_version=value["schema_version"],
        )
    raise DamageModifierError("Unknown prevention aftermath kind")


SOURCE_NEXT_INSTANCE_BATCH_FIELD = "source_next_instance_batch_version"
SOURCE_NEXT_INSTANCE_WITHOUT_AFTERMATH_VERSION = 2


def validate_source_next_instance_batch_version(value):
    if type(value) is not int or value not in (1, SOURCE_NEXT_INSTANCE_WITHOUT_AFTERMATH_VERSION):
        raise DamageModifierError("Unsupported source next-instance batch version")
    return value


@dataclass(frozen=True, slots=True)
class DamagePreventionShield:
    shield_id: str
    source_id: str
    controller: str
    subject: DamageSubject
    mode: PreventionMode
    remaining: int | None
    duration: DamageModifierDuration
    created_turn_sequence: int
    damage_kind: PreventionDamageKind = PreventionDamageKind.ANY
    recipient_kind: PreventionRecipientKind = PreventionRecipientKind.ANY
    scope: DamagePreventionScope = DamagePreventionScope()
    chosen_source: ChosenDamageSource | None = None
    label: str = ""
    application_group_id: str | None = None
    aftermath: tuple[PreventionAftermath, ...] = ()
    triggered_ability: PreventionTriggeredAbility | None = None
    source_next_instance_batch_version: int | None = None
    planar_origin: bool = False

    def __post_init__(self) -> None:
        if type(self.planar_origin) is not bool:
            raise DamageModifierError("A prevention origin requires a boolean")
        if not all((self.shield_id, self.source_id, self.controller)):
            raise DamageModifierError(
                "A prevention shield requires stable identity and controller"
            )
        if not isinstance(self.subject, DamageSubject):
            raise DamageModifierError("A prevention shield requires a subject")
        if not isinstance(self.mode, PreventionMode) or not isinstance(
            self.duration, DamageModifierDuration
        ):
            raise DamageModifierError(
                "A prevention shield requires typed mode and duration"
            )
        if not isinstance(self.damage_kind, PreventionDamageKind) or not isinstance(
            self.recipient_kind, PreventionRecipientKind
        ):
            raise DamageModifierError(
                "A prevention shield requires typed damage and recipient scope"
            )
        if not isinstance(self.scope, DamagePreventionScope):
            raise DamageModifierError(
                "A prevention shield scope must be typed"
            )
        if (self.scope.source_power_max is not None or self.scope.excluded_source_logical_object_id is not None) and (
            self.subject.kind != "any" or self.mode != PreventionMode.ALL
            or self.duration != DamageModifierDuration.UNTIL_END_OF_TURN
            or self.damage_kind != PreventionDamageKind.COMBAT or self.recipient_kind != PreventionRecipientKind.ANY
            or self.chosen_source is not None or self.application_group_id is not None
            or self.aftermath or self.triggered_ability is not None
        ):
            raise DamageModifierError("The source restriction requires a temporary global combat shield")
        if self.mode == PreventionMode.AMOUNT:
            if type(self.remaining) is not int or self.remaining < 1:
                raise DamageModifierError(
                    "An amount shield requires a positive remaining amount"
                )
        elif self.remaining is not None:
            raise DamageModifierError(
                "Only an amount shield may carry a remaining amount"
            )
        if (
            type(self.created_turn_sequence) is not int
            or self.created_turn_sequence < 0
        ):
            raise DamageModifierError(
                "A prevention shield requires a nonnegative creation turn"
            )
        if self.chosen_source is not None and not isinstance(
            self.chosen_source, ChosenDamageSource
        ):
            raise DamageModifierError(
                "A prevention shield chosen source must be typed"
            )
        if self.source_next_instance_batch_version is not None:
            batch_version = validate_source_next_instance_batch_version(
                self.source_next_instance_batch_version
            )
            expected_aftermath = (
                () if batch_version == SOURCE_NEXT_INSTANCE_WITHOUT_AFTERMATH_VERSION
                else (GainLifePreventionAftermath(player=self.controller, per_prevented=1),)
            )
            if (
                self.mode != PreventionMode.NEXT_INSTANCE
                or self.subject != DamageSubject("*", "any", self.controller)
                or self.duration != DamageModifierDuration.UNTIL_END_OF_TURN
                or self.damage_kind != PreventionDamageKind.ANY or self.recipient_kind != PreventionRecipientKind.ANY
                or self.scope != DamagePreventionScope() or self.application_group_id is not None
                or self.triggered_ability is not None or self.chosen_source is None
                or self.chosen_source.zone != "battlefield" or not self.chosen_source.logical_object_id
                or "creature" not in self.chosen_source.types
                or tuple(self.aftermath) != expected_aftermath
            ):
                raise DamageModifierError("Source next-instance batch requires its pinned creature and versioned aftermath")
        if self.application_group_id is not None and (
            type(self.application_group_id) is not str
            or not self.application_group_id
        ):
            raise DamageModifierError(
                "A prevention application-group identity must be nonempty or null"
            )
        aftermath = tuple(self.aftermath)
        if any(
            not isinstance(
                value,
                (
                    GainLifePreventionAftermath,
                    PlaceCountersPreventionAftermath,
                    DealDamagePreventionAftermath,
                    CreateTokensPreventionAftermath,
                ),
            )
            for value in aftermath
        ):
            raise DamageModifierError(
                "A prevention shield aftermath must use typed values"
            )
        if any(isinstance(value, CreateTokensPreventionAftermath) for value in aftermath) and (
            len(aftermath) != 1 or self.subject.kind != "player" or self.subject.ref != self.controller
            or self.mode is not PreventionMode.ALL or self.duration is not DamageModifierDuration.UNTIL_END_OF_TURN
            or self.damage_kind is not PreventionDamageKind.COMBAT or self.recipient_kind is not PreventionRecipientKind.ANY
            or self.scope != DamagePreventionScope() or self.chosen_source is not None
            or self.application_group_id is not None or self.triggered_ability is not None
        ):
            raise DamageModifierError("Token aftermath requires the original combat-player shield")
        object.__setattr__(self, "aftermath", aftermath)
        if any(isinstance(value, DealDamagePreventionAftermath) and value.schema_version == 2 for value in aftermath):
            if (len(aftermath) != 1 or self.application_group_id is None or self.mode != PreventionMode.ALL
                    or self.triggered_ability is not None or self.scope.source_controller_relation != "opponent"
                    or aftermath[0].source.controller != self.controller):
                raise DamageModifierError("Source reflection requires its grouped all-damage shield")
        if self.tracks_unpreventable_amount and (
            len(aftermath) != 1 or self.mode != PreventionMode.ALL
            or self.duration != DamageModifierDuration.UNTIL_END_OF_TURN
            or aftermath[0].subject != self.subject or aftermath[0].placing_player != self.controller
            or self.damage_kind != PreventionDamageKind.ANY or self.recipient_kind != PreventionRecipientKind.ANY
            or self.scope != DamagePreventionScope() or self.chosen_source is not None
            or self.triggered_ability is not None
        ):
            raise DamageModifierError("Unpreventable damage aftermath requires its exact full-turn recipient shield")
        if self.triggered_ability is not None and not isinstance(
            self.triggered_ability, PreventionTriggeredAbility
        ):
            raise DamageModifierError(
                "A prevention shield triggered ability must be typed"
            )

    @property
    def tracks_unpreventable_amount(self) -> bool:
        return any(isinstance(result, PlaceCountersPreventionAftermath) and result.counts_unpreventable
                   for result in self.aftermath)

    @property
    def effect_id(self) -> str:
        return f"prevention.shield:{self.shield_id}"

    def to_dict(self) -> dict[str, Any]:
        result = {
            "shield_id": self.shield_id,
            "source_id": self.source_id,
            "controller": self.controller,
            "subject": self.subject.to_dict(),
            "mode": self.mode.value,
            "remaining": self.remaining,
            "duration": self.duration.value,
            "created_turn_sequence": self.created_turn_sequence,
            "chosen_source": (
                self.chosen_source.to_dict()
                if self.chosen_source is not None
                else None
            ),
            "label": self.label,
        }
        if self.damage_kind != PreventionDamageKind.ANY:
            result["damage_kind"] = self.damage_kind.value
        if self.recipient_kind != PreventionRecipientKind.ANY:
            result["recipient_kind"] = self.recipient_kind.value
        if self.scope != DamagePreventionScope():
            result["scope"] = self.scope.to_dict()
        if self.application_group_id is not None:
            result["application_group_id"] = self.application_group_id
        if self.aftermath:
            result["aftermath"] = [value.to_dict() for value in self.aftermath]
        if self.triggered_ability is not None:
            result["triggered_ability"] = self.triggered_ability.to_dict()
        if self.source_next_instance_batch_version is not None:
            result[SOURCE_NEXT_INSTANCE_BATCH_FIELD] = self.source_next_instance_batch_version
        if self.planar_origin:
            result["planar_origin"] = True
        return result

    @classmethod
    def from_dict(
        cls, value: Mapping[str, Any]
    ) -> "DamagePreventionShield":
        expected = {
            "shield_id",
            "source_id",
            "controller",
            "subject",
            "mode",
            "remaining",
            "duration",
            "created_turn_sequence",
            "chosen_source",
            "label",
        }
        optional = {
            field
            for field in (
                "aftermath",
                "application_group_id",
                "damage_kind",
                "recipient_kind",
                "triggered_ability",
                "scope",
                SOURCE_NEXT_INSTANCE_BATCH_FIELD,
                "planar_origin",
            )
            if field in value
        }
        _exact_fields(value, expected | optional, label="Prevention shield")
        subject = value["subject"]
        chosen = value["chosen_source"]
        if not isinstance(subject, Mapping) or (
            chosen is not None and not isinstance(chosen, Mapping)
        ):
            raise DamageModifierError(
                "Prevention shield nested values are malformed"
            )
        try:
            mode = PreventionMode(str(value["mode"]))
            duration = DamageModifierDuration(str(value["duration"]))
            damage_kind = PreventionDamageKind(
                str(value.get("damage_kind") or "any")
            )
            recipient_kind = PreventionRecipientKind(
                str(value.get("recipient_kind") or "any")
            )
        except ValueError as exc:
            raise DamageModifierError(
                "Prevention shield mode, duration, or scope is unsupported"
            ) from exc
        raw_trigger = value.get("triggered_ability")
        if raw_trigger is not None and not isinstance(raw_trigger, Mapping):
            raise DamageModifierError(
                "Prevention shield triggered ability is malformed"
            )
        raw_scope = value.get("scope")
        if raw_scope is not None and not isinstance(raw_scope, Mapping):
            raise DamageModifierError(
                "Prevention shield applicability scope is malformed"
            )
        try:
            triggered_ability = (
                PreventionTriggeredAbility.from_dict(raw_trigger)
                if isinstance(raw_trigger, Mapping)
                else None
            )
        except PreventionTriggerError as exc:
            raise DamageModifierError(str(exc)) from exc
        return cls(
            shield_id=str(value["shield_id"] or ""),
            source_id=str(value["source_id"] or ""),
            controller=str(value["controller"] or ""),
            subject=DamageSubject.from_dict(subject),
            mode=mode,
            remaining=value["remaining"],
            duration=duration,
            created_turn_sequence=value["created_turn_sequence"],
            damage_kind=damage_kind,
            recipient_kind=recipient_kind,
            scope=(
                DamagePreventionScope.from_dict(raw_scope)
                if isinstance(raw_scope, Mapping)
                else DamagePreventionScope()
            ),
            chosen_source=(
                ChosenDamageSource.from_dict(chosen)
                if isinstance(chosen, Mapping)
                else None
            ),
            label=str(value["label"] or ""),
            application_group_id=(
                str(value["application_group_id"])
                if value.get("application_group_id") is not None
                else None
            ),
            aftermath=tuple(
                prevention_aftermath_from_dict(item)
                for item in value.get("aftermath", ())
            ),
            triggered_ability=triggered_ability,
            planar_origin=value.get('planar_origin', False),
            source_next_instance_batch_version=(
                validate_source_next_instance_batch_version(value[SOURCE_NEXT_INSTANCE_BATCH_FIELD])
                if SOURCE_NEXT_INSTANCE_BATCH_FIELD in value else None
            ),
        )


CHOSEN_REDIRECTION_DESTINATION = "chosen_creature_or_planeswalker"
ENCHANTED_REDIRECTION_DESTINATION = "enchanted_creature"
TARGETED_CREATURE_REDIRECTION_DESTINATION = "targeted_creature"
CONTROLLED_CREATURES_REDIRECTION_SCOPE = "controlled_creatures"
CONTROLLER_REDIRECTION_DESTINATION_TYPES = {
    CHOSEN_REDIRECTION_DESTINATION: frozenset({"creature", "planeswalker"}),
    ENCHANTED_REDIRECTION_DESTINATION: frozenset({"creature"}),
    TARGETED_CREATURE_REDIRECTION_DESTINATION: frozenset({"battle", "creature", "planeswalker"}),
    CONTROLLED_CREATURES_REDIRECTION_SCOPE: frozenset({"creature"}),
}


@dataclass(frozen=True, slots=True)
class DamageRedirectionEffect:
    redirection_id: str
    source_id: str
    controller: str
    subject: DamageSubject
    destination: DamageSubject
    duration: DamageModifierDuration
    created_turn_sequence: int
    chosen_source: ChosenDamageSource | None = None
    consume_on_application: bool = True
    label: str = ""
    maximum_damage: int | None = None
    controller_scope: str | None = None
    creature_destination_only: bool = False
    chosen_source_scope_version: int | None = None

    def __post_init__(self) -> None:
        if not all((self.redirection_id, self.source_id, self.controller)):
            raise DamageModifierError(
                "A redirection effect requires stable identity and controller"
            )
        if not isinstance(self.subject, DamageSubject) or not isinstance(
            self.destination, DamageSubject
        ):
            raise DamageModifierError(
                "A redirection effect requires typed subjects"
            )
        if self.destination.kind == "any":
            raise DamageModifierError(
                "A damage redirection requires a concrete destination"
            )
        if not isinstance(self.duration, DamageModifierDuration):
            raise DamageModifierError(
                "A redirection effect requires a typed duration"
            )
        if type(self.consume_on_application) is not bool:
            raise DamageModifierError(
                "Redirection consumption policy must be a boolean"
            )
        if type(self.creature_destination_only) is not bool or (
            self.creature_destination_only and self.maximum_damage is None
        ):
            raise DamageModifierError("A creature-only destination requires finite redirection")
        allowed_subjects = {"permanent", "player"} if self.creature_destination_only else {"permanent"}
        if self.maximum_damage is not None and (
            type(self.maximum_damage) is not int or self.maximum_damage != 1
            or not self.consume_on_application or self.duration is not DamageModifierDuration.UNTIL_END_OF_TURN
            or self.chosen_source is not None or self.subject.kind not in allowed_subjects
            or self.destination.kind != "permanent"
        ):
            raise DamageModifierError("One-point redirection requires a valid original recipient and permanent destination")
        if self.controller_scope is not None:
            if (
                type(self.controller_scope) is not str
                or self.controller_scope not in CONTROLLER_REDIRECTION_DESTINATION_TYPES
                or self.subject != DamageSubject(self.controller, "any", self.controller)
                or self.destination.kind != "permanent" or self.maximum_damage is not None
                or self.consume_on_application
                or (
                    self.duration is not DamageModifierDuration.UNTIL_CONTROLLER_NEXT_TURN
                    if self.controller_scope == CONTROLLED_CREATURES_REDIRECTION_SCOPE
                    else self.duration is not DamageModifierDuration.UNTIL_END_OF_TURN
                )
                or self.chosen_source is not None
            ):
                raise DamageModifierError("Controller-scope redirection requires one permanent and cleanup expiry")
        if self.chosen_source_scope_version is not None and (
            type(self.chosen_source_scope_version) is not int or self.chosen_source_scope_version not in {1, 2}
            or not isinstance(self.chosen_source, ChosenDamageSource) or self.chosen_source.snapshot_version not in {3, 4}
            or self.maximum_damage is not None or not self.consume_on_application
            or self.duration is not DamageModifierDuration.UNTIL_END_OF_TURN
            or self.destination.kind != "permanent"
            or (
                self.subject.kind != "permanent"
                if self.chosen_source_scope_version == 1
                else self.subject != DamageSubject(self.controller, "player", self.controller)
            )
        ):
            raise DamageModifierError("A scoped chosen-source redirection requires one whole event and valid roles")
        if (
            type(self.created_turn_sequence) is not int
            or self.created_turn_sequence < 0
        ):
            raise DamageModifierError(
                "A redirection effect requires a nonnegative creation turn"
            )

    @property
    def effect_id(self) -> str:
        return f"damage.redirection:{self.redirection_id}"

    def to_dict(self) -> dict[str, Any]:
        return {
            "redirection_id": self.redirection_id,
            "source_id": self.source_id,
            "controller": self.controller,
            "subject": self.subject.to_dict(),
            "destination": self.destination.to_dict(),
            "duration": self.duration.value,
            "created_turn_sequence": self.created_turn_sequence,
            "chosen_source": (
                self.chosen_source.to_dict()
                if self.chosen_source is not None
                else None
            ),
            "consume_on_application": self.consume_on_application,
            "label": self.label,
            **({"maximum_damage": self.maximum_damage} if self.maximum_damage is not None else {}),
            **({"controller_scope": self.controller_scope} if self.controller_scope is not None else {}),
            **({"creature_destination_only": True} if self.creature_destination_only else {}),
            **({"chosen_source_scope_version": self.chosen_source_scope_version}
               if self.chosen_source_scope_version is not None else {}),
        }

    @classmethod
    def from_dict(
        cls, value: Mapping[str, Any]
    ) -> "DamageRedirectionEffect":
        if "maximum_damage" in value and type(value["maximum_damage"]) is not int:
            raise DamageModifierError("A persisted redirection limit must be an integer")
        if "controller_scope" in value and type(value["controller_scope"]) is not str:
            raise DamageModifierError("A persisted redirection scope must be a string")
        if "creature_destination_only" in value and value["creature_destination_only"] is not True:
            raise DamageModifierError("A persisted creature-only destination marker must be true")
        if "chosen_source_scope_version" in value and type(value["chosen_source_scope_version"]) is not int:
            raise DamageModifierError("A persisted chosen-source scope version must be an integer")
        _exact_fields(
            value,
            {
                "redirection_id",
                "source_id",
                "controller",
                "subject",
                "destination",
                "duration",
                "created_turn_sequence",
                "chosen_source",
                "consume_on_application",
                "label",
            } | ({"maximum_damage", "controller_scope", "creature_destination_only", "chosen_source_scope_version"}
                 & value.keys()),
            label="Damage redirection",
        )
        subject = value["subject"]
        destination = value["destination"]
        chosen = value["chosen_source"]
        if (
            not isinstance(subject, Mapping)
            or not isinstance(destination, Mapping)
            or (chosen is not None and not isinstance(chosen, Mapping))
        ):
            raise DamageModifierError(
                "Damage redirection nested values are malformed"
            )
        try:
            duration = DamageModifierDuration(str(value["duration"]))
        except ValueError as exc:
            raise DamageModifierError(
                "Damage redirection duration is unsupported"
            ) from exc
        return cls(
            redirection_id=str(value["redirection_id"] or ""),
            source_id=str(value["source_id"] or ""),
            controller=str(value["controller"] or ""),
            subject=DamageSubject.from_dict(subject),
            destination=DamageSubject.from_dict(destination),
            duration=duration,
            created_turn_sequence=value["created_turn_sequence"],
            chosen_source=(
                ChosenDamageSource.from_dict(chosen)
                if isinstance(chosen, Mapping)
                else None
            ),
            consume_on_application=value["consume_on_application"],
            label=str(value["label"] or ""),
            maximum_damage=value.get("maximum_damage"),
            controller_scope=value.get("controller_scope"),
            creature_destination_only=value.get("creature_destination_only", False),
            chosen_source_scope_version=value.get("chosen_source_scope_version"),
        )
