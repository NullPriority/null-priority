from __future__ import annotations

"""Immutable Devour entry proposals; mutation belongs to canonical zone owners."""

from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum


class DevourError(ValueError):
    """A Devour specification or selected incarnation is malformed."""

DEVOUR_HANDLER='replacement.zone.devour-entry.v1'
DEVOUR_CAPABILITY='zone.entry.devour'


class DevourQuality(StrEnum):
    CREATURE='creature'
    ARTIFACT='artifact'
    FOOD='food'


@dataclass(frozen=True,slots=True)
class DevourSpec:
    quality: DevourQuality
    multiplier: int | str

    def __post_init__(self):
        if not isinstance(self.quality,DevourQuality):
            try:object.__setattr__(self,'quality',DevourQuality(self.quality))
            except (ValueError,TypeError) as exc:raise DevourError('Devour quality is outside the closed family') from exc
        if (not (type(self.multiplier) is int and self.multiplier>=0)
                and not (self.multiplier=='devoured_count' and self.quality is DevourQuality.CREATURE)):
            raise DevourError('Devour needs a nonnegative fixed multiplier or its represented creature-count X')

    def counter_amount(self,count):
        if type(count) is not int or count<0:raise DevourError('Devour count must be a nonnegative integer')
        return count*(count if self.multiplier=='devoured_count' else self.multiplier)

    def to_dict(self):return {'schema_version':1,'quality':self.quality.value,'multiplier':self.multiplier}

    @classmethod
    def from_dict(cls,value):
        if (not isinstance(value,Mapping) or set(value)!={'schema_version','quality','multiplier'}
                or type(value['schema_version']) is not int or value['schema_version']!=1):
            raise DevourError('Devour specification fields are closed')
        return cls(value['quality'],value['multiplier'])


@dataclass(frozen=True,slots=True)
class DevourObject:
    object_id: str
    logical_object_id: str
    ref: str

    def __post_init__(self):
        if any(type(v) is not str or not v for v in (self.object_id,self.logical_object_id,self.ref)):
            raise DevourError('Devour requires complete physical, logical and public reference identity')

    def to_dict(self):return {'object_id':self.object_id,'logical_object_id':self.logical_object_id,'ref':self.ref}

    @classmethod
    def from_dict(cls,value):
        if not isinstance(value,Mapping) or set(value)!={'object_id','logical_object_id','ref'}:raise DevourError('Devour object fields are closed')
        return cls(**value)


@dataclass(frozen=True,slots=True)
class DevourProposal:
    controller: str
    component_id: str
    spec: DevourSpec
    objects: tuple[DevourObject,...]

    def __post_init__(self):
        if (type(self.controller) is not str or not self.controller or type(self.component_id) is not str or not self.component_id
                or not isinstance(self.spec,DevourSpec) or type(self.objects) is not tuple
                or any(not isinstance(v,DevourObject) for v in self.objects)
                or any(len({getattr(v,key) for v in self.objects})!=len(self.objects) for key in ('object_id','logical_object_id','ref'))):
            raise DevourError('Devour proposal must retain distinct selected incarnations and its controller')

    @property
    def counter_amount(self):return self.spec.counter_amount(len(self.objects))

    def to_dict(self):return {'schema_version':1,'controller':self.controller,'component_id':self.component_id,
        'spec':self.spec.to_dict(),'objects':[o.to_dict() for o in self.objects]}

    @classmethod
    def from_dict(cls,value):
        if (not isinstance(value,Mapping) or set(value)!={'schema_version','controller','component_id','spec','objects'}
                or type(value['schema_version']) is not int or value['schema_version']!=1 or not isinstance(value['objects'],(list,tuple))):
            raise DevourError('Devour proposal fields are closed')
        return cls(value['controller'],value['component_id'],DevourSpec.from_dict(value['spec']),tuple(DevourObject.from_dict(o) for o in value['objects']))


DEVOUR_ENTRY_RESULT_CAPABILITY = "quantity_expression.devoured_entry_creatures"
DEVOUR_ENTRY_RECEIPT_FIELD = "devoured_entry_creatures"
DEVOUR_ENTRY_RESULT_KIND = "devoured_entry_creatures_amount"


@dataclass(frozen=True, slots=True)
class DevourEntryReceipt:
    object_id: str
    logical_object_id: str
    count: int
    subtype_counts: tuple[tuple[str, int], ...] = ()

    def __post_init__(self):
        if any(type(value) is not str or not value for value in (self.object_id, self.logical_object_id)):
            raise ValueError("A Devour entry receipt requires one exact entrant incarnation")
        if type(self.count) is not int or self.count < 0:
            raise ValueError("A Devour entry receipt requires an exact nonnegative creature count")
        normalized: list[tuple[str, int]] = []
        seen: set[str] = set()
        for entry in self.subtype_counts:
            if not isinstance(entry, tuple) or len(entry) != 2:
                raise ValueError("A Devour subtype count entry must be a (subtype, count) pair")
            subtype, value = entry
            if type(subtype) is not str or not subtype or subtype != subtype.casefold() or subtype in seen:
                raise ValueError("A Devour subtype count requires unique lowercase subtype names")
            if type(value) is not int or value < 0 or value > self.count:
                raise ValueError("A Devour subtype count must be an exact integer within the devoured count")
            seen.add(subtype)
            normalized.append((subtype, value))
        object.__setattr__(self, "subtype_counts", tuple(sorted(normalized)))

    def count_for_subtype(self, subtype: str) -> int:
        key = subtype.casefold()
        for name, value in self.subtype_counts:
            if name == key:
                return value
        return 0

    def to_dict(self):
        result = {
            "schema_version": 1, "object_id": self.object_id,
            "logical_object_id": self.logical_object_id, "count": self.count,
        }
        if self.subtype_counts:
            result["subtype_counts"] = {name: value for name, value in self.subtype_counts}
        return result

    @classmethod
    def from_dict(cls, value):
        if not isinstance(value, Mapping):
            raise ValueError("A Devour entry receipt has closed fields")
        allowed = {"schema_version", "object_id", "logical_object_id", "count"}
        if set(value) not in (allowed, allowed | {"subtype_counts"}):
            raise ValueError("A Devour entry receipt has closed fields")
        if type(value["schema_version"]) is not int or value["schema_version"] != 1:
            raise ValueError("Unsupported Devour entry receipt version")
        raw_subtypes = value.get("subtype_counts")
        subtype_counts: tuple[tuple[str, int], ...] = ()
        if raw_subtypes is not None:
            if not isinstance(raw_subtypes, Mapping):
                raise ValueError("Devour subtype counts must be a mapping")
            subtype_counts = tuple(sorted((name, count) for name, count in raw_subtypes.items()))
        return cls(value["object_id"], value["logical_object_id"], value["count"], subtype_counts)


def devour_entry_context(card, logical_object_id):
    value = card.annotations.get(DEVOUR_ENTRY_RECEIPT_FIELD)
    if value is None:
        return {}
    receipt = DevourEntryReceipt.from_dict(value)
    if receipt.object_id != card.object_id or receipt.logical_object_id != logical_object_id:
        return {}
    return {DEVOUR_ENTRY_RECEIPT_FIELD: receipt.to_dict()}


@dataclass(frozen=True, slots=True)
class DevourEntryAmount:
    coefficient: int = 1
    subtype: str | None = None

    def __post_init__(self):
        if type(self.coefficient) is not int or self.coefficient not in (1, 2, 3):
            raise ValueError("A Devour entry amount requires a supported positive coefficient")
        if self.subtype is not None:
            from .creature_subtypes import canonical_creature_subtype

            canonical = canonical_creature_subtype(self.subtype) if type(self.subtype) is str else None
            if canonical is None or canonical != self.subtype:
                raise ValueError("A Devour entry amount subtype must be one canonical lowercase creature subtype")

    def to_dict(self):
        result = {"kind": DEVOUR_ENTRY_RESULT_KIND, "schema_version": 1, "coefficient": self.coefficient}
        if self.subtype is not None:
            result["subtype"] = self.subtype
        return result

    @classmethod
    def from_dict(cls, value):
        if not isinstance(value, Mapping):
            raise ValueError("A Devour entry amount has closed fields")
        allowed = {"kind", "schema_version", "coefficient"}
        if set(value) not in (allowed, allowed | {"subtype"}):
            raise ValueError("A Devour entry amount has closed fields")
        if (value["kind"] != DEVOUR_ENTRY_RESULT_KIND
                or type(value["schema_version"]) is not int or value["schema_version"] != 1):
            raise ValueError("Unsupported Devour entry amount identity")
        return cls(value["coefficient"], value.get("subtype"))


def resolve_devour_entry_amount(value, item):
    spec = DevourEntryAmount.from_dict(value)
    context = item.context
    receipt = DevourEntryReceipt.from_dict(context.get(DEVOUR_ENTRY_RECEIPT_FIELD))
    if (item.kind != "triggered_ability" or context.get("event") != "permanent.enter"
            or receipt.object_id != item.source_object_id
            or receipt.logical_object_id != context.get("card_object_identity")):
        raise ValueError("A Devour result must read its original committed entrant")
    count = receipt.count if spec.subtype is None else receipt.count_for_subtype(spec.subtype)
    return spec.coefficient * count
