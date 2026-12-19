"""Additive record marker for independent intrinsic Ninjutsu disclosures."""

from collections.abc import Mapping

FIELD = "ninjutsu_reveal_version"


def reveal_version(value: int | None) -> int | None:
    if value is not None and (type(value) is not int or value != 1):
        raise ValueError("Unsupported Ninjutsu reveal version")
    return value


def read_reveal_version(data: Mapping) -> int | None:
    if FIELD in data and data[FIELD] is None:
        raise ValueError("Null Ninjutsu reveal version")
    return reveal_version(data.get(FIELD))


def reveal_fields(state) -> dict[str, int]:
    version = reveal_version(getattr(state, FIELD, None))
    return {} if version is None else {FIELD: version}
