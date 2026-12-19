from __future__ import annotations

"""Printed face values for current and prospective card characteristics."""

from collections.abc import Mapping

from ..printed_mana_cost_model import phyrexian_mana_choices
from ..util import parse_mana_symbols
from .symbol_mana_value import mana_value_of_cost, valid_mana_value


def printed_face_mana_value(face: Mapping[str, object]) -> float:
    for field in ("cmc", "mana_value"):
        if face.get(field) is not None:
            raw = face[field]
            if isinstance(raw, bool):
                raise ValueError("Boolean printed mana value")
            value = float(raw)
            if not valid_mana_value(value):
                raise ValueError("Invalid printed mana value")
            return value
    cost = face.get("mana_cost")
    return mana_value_of_cost("" if cost is None else cost)


def current_face_mana_value(record, face):
    """CR 202.3b: an original transforming back face uses its front cost."""
    if (record.layout == 'transform' and len(record.faces) == 2
            and face.get('name') == record.faces[1].get('name')):
        return printed_face_mana_value(record.faces[0])
    return printed_face_mana_value(face)


_PRINTED_COLORS = tuple("WUBRG")


def _color_array(value: object) -> tuple[str, ...]:
    if value is None:
        return ()
    if (not isinstance(value, (tuple, list))
            or any(color not in _PRINTED_COLORS for color in value)
            or len(set(value)) != len(value)):
        raise ValueError("Expected distinct printed colors")
    return tuple(value)


def _symbol_colors(symbol: str) -> tuple[str, ...]:
    """Project complete components only. This never authorizes a payment."""
    if symbol in _PRINTED_COLORS:
        return (symbol,)
    # Preserve the existing half-mana spelling used by mana_value_of_cost.
    if symbol.startswith("H") and symbol[1:] in _PRINTED_COLORS:
        return (symbol[1:],)
    if "/" not in symbol:
        return ()
    if symbol.endswith("/P"):
        return tuple(str(value) for kind, value in phyrexian_mana_choices(symbol)
                     if kind == "mana")
    left, _, right = symbol.partition("/")
    if right in _PRINTED_COLORS:
        if left in ("2", "C"):
            return (right,)
        if left in _PRINTED_COLORS and left != right:
            return left, right
    return ()


def printed_face_colors(face: Mapping[str, object], *, fixed_spell: bool = False) -> list[str]:
    """CR 105.2, 107.13, 202.2, 204.2. Resolve only the selected face.

    Legacy compact records use [] for unavailable colors. Fresh explicit
    empties carry a presence flag. Devoid disambiguates older data.
    Compiled characteristic definitions
    remain the evaluator's responsibility, never inferred from Oracle prose.
    Fixed Fuse bodies cannot carry an additional defining ability.
    """
    cached = _color_array(face.get("colors"))
    indicator = _color_array(face.get("color_indicator"))
    explicit = face.get("colors_explicit", False)
    if type(explicit) is not bool or (explicit and (cached or face.get("colors") is None)):
        raise ValueError("Expected an explicit empty printed color array")
    if not fixed_spell:
        if explicit and not indicator:
            return []
        keywords = face.get("keywords")
        if (not cached
                and isinstance(keywords, (tuple, list, set, frozenset))
                and any(isinstance(keyword, str) and keyword.casefold() == "devoid" for keyword in keywords)):
            return []
        if cached and face.get("color_indicator") is None:
            # Preserve supplied order for stored faces, including CDA metadata.
            return list(cached)

    colors = set(indicator)
    for symbol in parse_mana_symbols(str(face.get("mana_cost") or "")):
        colors.update(_symbol_colors(symbol))
    if cached or explicit:
        if set(cached) != colors:
            raise ValueError("Printed face colors disagree with indicator or fixed spell cost")
        return list(cached)
    return [color for color in _PRINTED_COLORS if color in colors]
