from __future__ import annotations

from dataclasses import dataclass
from typing import Mapping
from quorune.native_rules import translated_wire as _generated_wire

from .basic_land_types import BASIC_LAND_MANA

BASIC_TYPE_SETTING_HANDLER='continuous.basic_land_type.fixed-setting.v1'
BASIC_TYPE_SETTING_CAPABILITY='continuous.basic_land_type.fixed_setting'


@dataclass(frozen=True,slots=True)
class BasicTypeSettingSpec:
    scope:str
    basic_types:tuple[str,...]

    def __post_init__(self):
        if type(self.scope) is not str or self.scope not in {'nonbasic_lands','controller_lands','attached_land','attached_colorless_forest_permanent',
                'all_plains','all_islands','all_swamps','all_mountains','all_forests'}:
            raise ValueError('Basic type setting requires a fixed land scope')
        if (not isinstance(self.basic_types,tuple) or not self.basic_types
            or any(type(t) is not str or t not in BASIC_LAND_MANA for t in self.basic_types)
            or self.basic_types!=tuple(sorted(set(self.basic_types)))):
            raise ValueError('Basic type setting requires canonical distinct basic types')
        if self.scope=='attached_colorless_forest_permanent' and self.basic_types!=('forest',):
            raise ValueError('The bounded colorless permanent conversion requires Forest')

    def to_dict(self):
        if type(self) is BasicTypeSettingSpec:
            native = _generated_wire("wire_basic_type_setting_spec", self)
            if native is not None:
                return native
        return {'scope':self.scope,'basic_types':list(self.basic_types)}

    @classmethod
    def from_dict(cls,value:Mapping):
        if not isinstance(value,Mapping) or set(value)!={'scope','basic_types'} or not isinstance(value['basic_types'],list):
            raise ValueError('Basic type setting has a closed schema')
        return cls(value['scope'],tuple(value['basic_types']))
