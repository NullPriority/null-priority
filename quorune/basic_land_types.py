from __future__ import annotations

"""Shared land subtype vocabulary and the all-nonbasic definition."""

from collections.abc import Mapping
from dataclasses import dataclass

from quorune.native_rules import translated_wire as _generated_wire
from quorune.native_rules import translated_wire as _generated_decode


BASIC_LAND_MANA=dict(zip('plains island swamp mountain forest'.split(),'WUBRG',strict=True))
LAND_SUBTYPES=frozenset({
    'cave','desert','forest','gate','island','lair','locus','mine','mountain',
    'plains','planet','power-plant','sphere','swamp','tower','town',"urza's",
})


NONBASIC_LAND_SUBTYPES = LAND_SUBTYPES.difference(BASIC_LAND_MANA)
ALL_NONBASIC_LAND_TYPES_CAPABILITY = "continuous.characteristics.all_nonbasic_land_types"
ALL_NONBASIC_LAND_TYPES_HANDLER = "ability.static.all-nonbasic-land-types-definition.v1"


@dataclass(frozen=True, slots=True)
class AllNonbasicLandTypesDefinitionSpec:
    schema_version: int = 1

    def __post_init__(self):
        if type(self.schema_version) is not int or self.schema_version != 1:
            raise ValueError("The all-nonbasic-land-types definition requires schema version one")

    def to_dict(self):
        if type(self) is AllNonbasicLandTypesDefinitionSpec:
            native = _generated_wire("wire_all_nonbasic_land_types_definition_spec", self)
            if native is not None:
                return native
        return {"schema_version": self.schema_version}

    @classmethod
    def from_dict(cls, value):
        if cls is AllNonbasicLandTypesDefinitionSpec:
            native = _generated_decode("decode_all_nonbasic_land_types_definition_spec", value)
            if native is not None:
                return cls(**native)
        if not isinstance(value, Mapping) or set(value) != {"schema_version"}:
            raise ValueError("The all-nonbasic-land-types definition has a closed schema")
        return cls(value["schema_version"])
