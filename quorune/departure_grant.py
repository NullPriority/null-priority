from collections.abc import Mapping
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class ExileOnDeparture:
    """Noncopiable grant tracked by the current layer-six snapshot."""

    def to_dict(self):
        return {"schema_version": 1}

    @classmethod
    def from_dict(cls, value):
        if (not isinstance(value, Mapping) or set(value) != {"schema_version"}
                or type(value["schema_version"]) is not int or value["schema_version"] != 1):
            raise ValueError("Invalid granted departure replacement")
        return cls()
