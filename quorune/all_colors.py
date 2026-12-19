from __future__ import annotations

"""One fixed all-zone color definition and its layer-five effect."""

from collections.abc import Mapping
from dataclasses import dataclass

import _quorune_rules_native as _native_codecs


ALL_COLORS=('W','U','B','R','G')
ALL_COLORS_CAPABILITY='continuous.characteristics.all_colors_definition'
ALL_COLORS_HANDLER='ability.static.all-colors-characteristic-definition.v1'


@dataclass(frozen=True,slots=True)
class AllColorsCharacteristicDefinitionSpec:
    schema_version:int=1

    def __post_init__(self):
        if type(self.schema_version) is not int or self.schema_version!=1:
            raise ValueError('All-colors definitions use schema one')

    def to_dict(self):
        return _native_codecs.wire_all_colors_characteristic_definition_spec(self)

    @classmethod
    def from_dict(cls,value):
        fields = _native_codecs.decode_all_colors_characteristic_definition_spec(value)
        if fields is None:
            raise ValueError('All-colors definitions have a closed schema')
        return cls(**fields)
