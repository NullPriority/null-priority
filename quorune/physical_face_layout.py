"""Card reference annotations for CR 712.2a–c and 712.3a–c.

Describe the permitted marks, not an observation of the artwork. Never
feed this projection back into characteristics, compilation or match views.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import TYPE_CHECKING

from .carddb import PhysicalLayout
from .characteristic_evaluation import type_parts
from .rules.composition_faces import _PhysicalSides

if TYPE_CHECKING:
    from .carddb import CardRecord


@dataclass(frozen=True, slots=True)
class _Symbols:
    front: str
    back: str


_SUN = _Symbols("sun", "crescent_moon")
_SPARK = _Symbols("modified_planeswalker", "full_planeswalker")
_COMPASS = _Symbols("compass_rose", "land")
_MOON = _Symbols("full_moon", "stylized_emrakul")
_MODERN = _Symbols("one_white_triangle_up_in_black_circle", "one_white_triangle_down_in_black_circle")
_MODAL = _Symbols("one_black_triangle_in_sideways_teardrop", "two_white_triangles_in_sideways_teardrop")
_LEGACY = {
    "ori": _SPARK, "m19": _SPARK,
    "isd": _SUN, "dka": _SUN, "avr": _SUN, "soi": _SUN, "mid": _SUN,
    "xln": _COMPASS, "rix": _COMPASS,
    "neo": _Symbols("closed_fan", "open_fan"),
}
_ULRICH = ("Ulrich of the Krallenhorde", "Ulrich, Uncontested Alpha")
_BRO_RELEASE = date(2022, 11, 18)


def _symbols(card: CardRecord, sides: _PhysicalSides) -> _Symbols | None:
    if PhysicalLayout.read(card.layout) is PhysicalLayout.MODAL:
        return _MODAL
    # Older compact databases omit raw.set. Do not infer a legacy set from
    # the Oracle name, which can be shared with a later reprint.
    if card.raw.get("layout", card.layout) != card.layout:
        return None
    if card.raw.get("oracle_id", card.oracle_id) != card.oracle_id:
        return None
    if card.raw.get("released_at", card.released_at) != card.released_at:
        return None
    code = card.raw.get("set", "")
    if not isinstance(code, str):
        return None
    code = code.casefold()
    released = None
    if not isinstance(card.released_at, str):
        return None
    if card.released_at:
        try:
            released = date.fromisoformat(card.released_at)
        except (TypeError, ValueError):
            return None
        if released.isoformat() != card.released_at:
            return None
    if code in _LEGACY or code == "emn":
        if released and released >= _BRO_RELEASE:
            return None
        if code != "emn":
            return _LEGACY[code]
        names = sides.front[0], sides.back[0]
        if names == _ULRICH:
            return _SUN
        if any(name in _ULRICH for name in names):
            return None
        return _MOON
    if released is not None:
        # A contradictory release cannot establish either side of this printing.
        if code == "bro" and released != _BRO_RELEASE:
            return None
        return _MODERN if released >= _BRO_RELEASE else None
    return _MODERN if code == "bro" else None


def reference_faces(card: CardRecord) -> list[dict]:
    """Build detached viewer fields using the same full sides as transform."""
    views = [card.presentation_face(index) for index in range(len(card.faces) or 1)]
    try:
        sides = _PhysicalSides.read(card)
    except ValueError:
        # Preserve the original catalog display without claiming a valid pair.
        return views
    if sides is None:
        return views
    symbols = _symbols(card, sides)
    modal = PhysicalLayout.read(card.layout) is PhysicalLayout.MODAL
    for index, view in enumerate(views):
        positions = ["upper_left"]
        if index and not modal:
            positions.append("upper_right")
        view["face_mark"] = {
            "symbol": (symbols.back if index else symbols.front) if symbols else None,
            "allowed_positions": positions,
        }
    if modal:
        for index, other in enumerate((sides.back, sides.front)):
            views[index]["hint_bar"] = {
                "position": "lower_left",
                "opposite_face": other[0],
                "opposite_type_line": other[1],
            }
    elif "creature" in type_parts(sides.back[1])[0]:
        power, toughness = views[1]["power"], views[1]["toughness"]
        if all(isinstance(value, str) and value.strip() for value in (power, toughness)):
            views[0]["back_stats_reminder"] = {
                "position": "above_power_toughness_box",
                "color": "gray",
                "power": power,
                "toughness": toughness,
            }
    return views
