"""Shared wire projections and reconstruction for immutable typed values.

Models retain their public methods, field declarations, defaults and domain
validation. This owner supplies the common ordered wire lifecycle; its small
conversion vocabulary contains no rule dispatch or executable schema callbacks.
"""
from __future__ import annotations

from dataclasses import fields
from functools import lru_cache
from typing import Any, Mapping

@lru_cache(maxsize=2048)
def _field_names(owner: type) -> tuple[str, ...]:
    return tuple(field.name for field in fields(owner))


def _convert_value(value: Any, conversion: Any) -> Any:
    if conversion == "identity":
        return value
    if conversion == "list":
        return list(value)
    if conversion == "tuple":
        return tuple(value)
    if conversion == "dict":
        return dict(value)
    if conversion == "str":
        return str(value)
    if conversion == "int":
        return int(value)
    if conversion == "bool":
        return bool(value)
    if conversion == "float":
        return float(value)
    if conversion == "frozen":
        from .replacement.immutable import FrozenMap

        return FrozenMap(value)
    if conversion == "thaw":
        from .replacement.immutable import thaw_value

        return thaw_value(value)
    if conversion == "enum_value":
        return value.value
    if conversion == "record":
        return value.to_dict()
    if conversion == "record_list":
        return [item.to_dict() for item in value]
    if conversion == "record_tuple":
        return tuple(item.to_dict() for item in value)
    if conversion == "pair_lists":
        return [list(item) for item in value]
    if isinstance(conversion, tuple) and len(conversion) == 2:
        kind, model = conversion
        if kind == "record":
            return model.from_dict(value)
        if kind == "optional_record":
            return None if value is None else model.from_dict(value)
        if kind == "record_tuple":
            return tuple(model.from_dict(item) for item in value)
        if kind == "record_list":
            return [model.from_dict(item) for item in value]
        if kind == "enum":
            return model(value)
    raise ValueError(f"Unsupported typed-value conversion: {conversion!r}")


def record_to_dict(
    value: Any,
    owner: type,
    *,
    convert: Mapping[str, Any] | None = None,
    constants: Mapping[str, Any] | None = None,
    order: tuple[str, ...] | None = None,
    rename: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    """Project the defining model's fields in its established wire order.

The explicit owner prevents subclass fields leaking into a base wire contract.
Identity fields remain the original objects; only named conversions copy them.
Optional record fields preserve the original test-then-read access sequence.
"""
    conversions = {} if convert is None else convert
    fixed = {} if constants is None else constants
    names = {} if rename is None else rename
    result: dict[str, Any] = {}
    for wire_name in _field_names(owner) if order is None else order:
        if wire_name in fixed:
            result[wire_name] = fixed[wire_name]
            continue
        field_name = names.get(wire_name, wire_name)
        conversion = conversions.get(wire_name, "identity")
        if conversion == "optional_record":
            result[wire_name] = (
                getattr(value, field_name).to_dict()
                if getattr(value, field_name) is not None else None
            )
        else:
            result[wire_name] = _convert_value(
                getattr(value, field_name), conversion
            )
    return result


def record_from_dict(
    cls: type,
    value: Any,
    owner: type,
    *,
    mapping_type: Any = None,
    mapping_exact: bool = False,
    shape_error: str | None = None,
    type_error: str | None = None,
    error_type: type[Exception] = ValueError,
    shape_keys: tuple[str, ...] | None = None,
    defaults: Mapping[str, Any] | None = None,
    convert: Mapping[str, Any] | None = None,
    fixed: Mapping[str, Any] | None = None,
    order: tuple[str, ...] | None = None,
    unpack: bool = False,
) -> Any:
    """Reconstruct a value while leaving domain validation with its constructor.

Mapping identity, shape checks and decoder defaults are explicit because those
policies differ between persisted models. Direct unpacking retains the mapping's
own keyword-expansion order. Other constructors use the caller's original field
order and get-versus-item-access policy.
"""
    if mapping_type is not None:
        valid = type(value) is mapping_type if mapping_exact else isinstance(value, mapping_type)
        if not valid:
            raise error_type(type_error if type_error is not None else shape_error)
    if shape_error is not None:
        expected = _field_names(owner) if shape_keys is None else shape_keys
        if set(value) != set(expected):
            raise error_type(shape_error)
    if unpack:
        return cls(**value)
    fallback = {} if defaults is None else defaults
    conversions = {} if convert is None else convert
    fixed_values = {} if fixed is None else fixed
    arguments: dict[str, Any] = {}
    for name in _field_names(owner) if order is None else order:
        if name in fixed_values:
            arguments[name] = fixed_values[name]
            continue
        raw = value.get(name, fallback[name]) if name in fallback else value[name]
        arguments[name] = _convert_value(raw, conversions.get(name, "identity"))
    return cls(**arguments)
