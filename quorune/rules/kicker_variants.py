"""Typed variable-mana Kicker and hybrid-mana Multikicker contracts (CR 702.33a/c).

Closes the 4 missing printed variable/hybrid Kicker cards in the pinned catalog:
- ``Kangee, Aerie Keeper``: ``Kicker {X}{2}``
- ``Verdeloth the Ancient``: ``Kicker {X}``
- ``Emblazoned Golem``: ``Kicker {X}`` + "Spend only colored mana on X. No more
  than one mana of each color may be spent this way."
- ``Zethi, Arcane Blademaster``: ``Multikicker {W/U}``

CR 702.33h (sticker Kicker, e.g. ``Wicker Picker``) remains explicitly excluded
and fail-closed outside this module.
"""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import re
from typing import Any, Mapping

from ..errors import GameRuleError
from ..replacement.immutable import FrozenMap, thaw_value
from ..util import mana_cost_to_vector, stable_json

VARIABLE_KICKER_HANDLER_ID = "casting.kicker.variable-mana.v1"
HYBRID_MULTIKICKER_HANDLER_ID = "casting.multikicker.hybrid-mana.v1"

VARIABLE_KICKER_TEMPLATE_ID = "variable-mana-kicker-v1"
COLORED_UNIQUE_X_TEMPLATE_ID = "kicker-colored-unique-x-restriction-v1"
HYBRID_MULTIKICKER_TEMPLATE_ID = "hybrid-mana-multikicker-v1"

_ORDINARY_FIXED_TAIL = r"(?:\{(?:0|[1-9]\d*|[WUBRGC])\})*"
_VARIABLE_KICKER_RE = re.compile(
    rf"^Kicker\s+(?P<cost>\{{X\}}{_ORDINARY_FIXED_TAIL})\.?$",
    re.IGNORECASE,
)
_HYBRID_MULTIKICKER_RE = re.compile(
    r"^Multikicker\s+(?P<symbol>\{(?P<first>[WUBRG])/(?P<second>[WUBRG])\})\.?$",
    re.IGNORECASE,
)
_COLORED_UNIQUE_X_RESTRICTION = (
    "Spend only colored mana on X. No more than one mana of each color may be spent this way."
)
_MANA_KEYS = ("GENERIC", "W", "U", "B", "R", "G", "C")
_COLORS = ("W", "U", "B", "R", "G")


def _kicker_ability_id(line_index: int) -> str:
    if type(line_index) is not int or line_index < 0:
        raise GameRuleError("Kicker line index must be a nonnegative integer")
    return f"ab{line_index + 1}"


def is_colored_unique_x_restriction_line(material_line: str) -> bool:
    """Return True for Emblazoned Golem's colored-unique X spending restriction."""
    normalized = " ".join(material_line.split())
    return normalized.casefold() == _COLORED_UNIQUE_X_RESTRICTION.casefold()


@dataclass(frozen=True, slots=True)
class VariableManaKickerSpec:
    """Optional additional Kicker cost containing one ``{X}`` plus optional fixed mana.

    Unlike ``positive_generic_kicker_x`` (where X can't be 0), this covers
    printed ``Kicker {X}`` and ``Kicker {X}{2}`` where ``X = 0`` is legal when
    electing to kick (CR 107.3a / 702.33a).
    """

    ability_id: str
    line_index: int
    oracle_line: str
    cost_text: str
    fixed_mana: FrozenMap
    x_symbols: int = 1
    allow_zero_x: bool = True
    colored_unique_x_only: bool = False
    schema_version: int = 1

    def __post_init__(self) -> None:
        if type(self.schema_version) is not int or self.schema_version != 1:
            raise GameRuleError("Unsupported variable Kicker schema version")
        if self.ability_id != _kicker_ability_id(self.line_index):
            raise GameRuleError("Variable Kicker ability_id must match line_index")
        if not isinstance(self.oracle_line, str) or not self.oracle_line.strip():
            raise GameRuleError("Variable Kicker oracle_line is required")
        if type(self.x_symbols) is not int or self.x_symbols != 1:
            raise GameRuleError("Variable Kicker supports exactly one {X} symbol")
        if type(self.allow_zero_x) is not bool or type(self.colored_unique_x_only) is not bool:
            raise GameRuleError("Variable Kicker flags must be booleans")
        if not isinstance(self.cost_text, str) or not self.cost_text.startswith("{X}"):
            raise GameRuleError("Variable Kicker cost_text must begin with {X}")
        tail = self.cost_text.removeprefix("{X}")
        expected_tail, complex_symbols = mana_cost_to_vector(tail or "{0}")
        if complex_symbols:
            raise GameRuleError("Variable Kicker tail must contain only ordinary fixed mana")
        frozen = (
            self.fixed_mana
            if isinstance(self.fixed_mana, FrozenMap)
            else FrozenMap(self.fixed_mana)
        )
        raw_fixed = thaw_value(frozen)
        if set(raw_fixed) != set(_MANA_KEYS) or any(
            type(v) is not int or v < 0 for v in raw_fixed.values()
        ):
            raise GameRuleError("Variable Kicker fixed_mana must have canonical nonnegative keys")
        if raw_fixed != expected_tail:
            raise GameRuleError("Variable Kicker fixed_mana does not match cost_text")
        object.__setattr__(self, "fixed_mana", frozen)

    @property
    def fingerprint(self) -> str:
        return hashlib.sha256(stable_json(self.to_dict()).encode("utf-8")).hexdigest()

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "ability_id": self.ability_id,
            "line_index": self.line_index,
            "oracle_line": self.oracle_line,
            "cost_text": self.cost_text,
            "fixed_mana": thaw_value(self.fixed_mana),
            "x_symbols": self.x_symbols,
            "allow_zero_x": self.allow_zero_x,
            "colored_unique_x_only": self.colored_unique_x_only,
        }

    def total_requirements(self, chosen_x: int) -> dict[str, int]:
        """Return total additional mana vector required when kicking with ``chosen_x``."""
        if type(chosen_x) is not int or chosen_x < 0:
            raise GameRuleError("chosen_x must be a nonnegative integer")
        if not self.allow_zero_x and chosen_x == 0:
            raise GameRuleError("X can't be 0 for this Kicker cost")
        if self.colored_unique_x_only and chosen_x > len(_COLORS):
            raise GameRuleError("At most one mana of each of the five colors may be spent on X")
        reqs = thaw_value(self.fixed_mana)
        if not self.colored_unique_x_only:
            reqs["GENERIC"] += chosen_x
        return reqs

    def validate_colored_unique_x_payment(
        self,
        chosen_x: int,
        mana_spent_on_x: Mapping[str, int],
    ) -> bool:
        """Validate Emblazoned Golem's colored-only, at-most-one-per-color X spending rule."""
        if type(chosen_x) is not int or chosen_x < 0:
            return False
        if not isinstance(mana_spent_on_x, Mapping):
            return False
        total = 0
        for key, amount in mana_spent_on_x.items():
            if type(amount) is not int or amount < 0:
                return False
            if amount == 0:
                continue
            if key not in _COLORS:
                return False
            if amount > 1:
                return False
            total += amount
        return total == chosen_x

    def payment_fact(
        self,
        *,
        chosen_x: int,
        mana_spent_on_x: Mapping[str, int] | None = None,
    ) -> dict[str, Any]:
        """Build a validated cast payment fact for a kicked variable-mana spell."""
        self.total_requirements(chosen_x)
        if self.colored_unique_x_only:
            spent = dict(mana_spent_on_x or {})
            if not self.validate_colored_unique_x_payment(chosen_x, spent):
                raise GameRuleError(
                    "Spend only colored mana on X, with no more than one mana of each color"
                )
        else:
            spent = None
        return validate_variable_kicker_cast_fact(
            {
                "schema_version": 1,
                "ability_id": self.ability_id,
                "kicker_fingerprint": self.fingerprint,
                "kicked": True,
                "chosen_x": chosen_x,
                "mana_spent_on_x": spent,
            }
        )


def validate_variable_kicker_cast_fact(value: Mapping[str, Any]) -> dict[str, Any]:
    """Validate an immutable variable-mana Kicker cast fact."""
    expected = {
        "schema_version",
        "ability_id",
        "kicker_fingerprint",
        "kicked",
        "chosen_x",
        "mana_spent_on_x",
    }
    if not isinstance(value, Mapping) or set(value) != expected:
        raise GameRuleError("Variable Kicker cast fact has unexpected fields")
    if value["schema_version"] != 1 or type(value["schema_version"]) is not int:
        raise GameRuleError("Unsupported variable Kicker cast fact version")
    if not isinstance(value["ability_id"], str) or re.fullmatch(r"ab[1-9][0-9]*", value["ability_id"]) is None:
        raise GameRuleError("Variable Kicker ability_id is malformed")
    if not isinstance(value["kicker_fingerprint"], str) or re.fullmatch(r"[0-9a-f]{64}", value["kicker_fingerprint"]) is None:
        raise GameRuleError("Variable Kicker fingerprint is malformed")
    if value["kicked"] is not True:
        raise GameRuleError("Variable Kicker cast fact requires kicked=True")
    if type(value["chosen_x"]) is not int or value["chosen_x"] < 0:
        raise GameRuleError("Variable Kicker chosen_x must be a nonnegative integer")
    spent = value["mana_spent_on_x"]
    if spent is not None:
        if not isinstance(spent, Mapping):
            raise GameRuleError("mana_spent_on_x must be a mapping or None")
        for key, amount in spent.items():
            if key not in _COLORS or type(amount) is not int or amount not in (0, 1):
                raise GameRuleError("mana_spent_on_x must map colors to 0 or 1")
        if sum(spent.values()) != value["chosen_x"]:
            raise GameRuleError("mana_spent_on_x total must equal chosen_x")
    return {
        **value,
        "mana_spent_on_x": dict(spent) if spent is not None else None,
    }


def compile_variable_mana_kicker(
    *,
    material_line: str,
    oracle_line: str,
    line_index: int,
    colored_unique_x_only: bool = False,
) -> VariableManaKickerSpec | None:
    """Compile one printed ``Kicker {X}...`` line or return ``None``."""
    stripped = material_line.strip()
    if "sticker" in stripped.casefold():
        return None
    match = _VARIABLE_KICKER_RE.fullmatch(stripped)
    if match is None:
        return None
    cost_text = match.group("cost").upper()
    tail = cost_text.removeprefix("{X}")
    fixed_mana, complex_symbols = mana_cost_to_vector(tail or "{0}")
    if complex_symbols:
        return None
    return VariableManaKickerSpec(
        ability_id=_kicker_ability_id(line_index),
        line_index=line_index,
        oracle_line=oracle_line,
        cost_text=cost_text,
        fixed_mana=FrozenMap(fixed_mana),
        x_symbols=1,
        allow_zero_x=True,
        colored_unique_x_only=colored_unique_x_only,
    )


@dataclass(frozen=True, slots=True)
class HybridMultikickerSpec:
    """One printed two-color hybrid Multikicker cost (e.g., ``Multikicker {W/U}``)."""

    instance_id: str
    symbol: str
    first_color: str
    second_color: str
    schema_version: int = 1

    def __post_init__(self) -> None:
        if type(self.schema_version) is not int or self.schema_version != 1:
            raise GameRuleError("Unsupported hybrid Multikicker schema version")
        if (
            not isinstance(self.instance_id, str)
            or re.fullmatch(r"[A-Za-z0-9:_-]+", self.instance_id) is None
        ):
            raise GameRuleError("Hybrid Multikicker instance_id is malformed")
        if (
            self.first_color not in _COLORS
            or self.second_color not in _COLORS
            or self.first_color == self.second_color
            or self.symbol != f"{{{self.first_color}/{self.second_color}}}"
        ):
            raise GameRuleError("Hybrid Multikicker requires one distinct colored hybrid symbol")

    @property
    def fingerprint(self) -> str:
        return hashlib.sha256(stable_json(self.to_dict()).encode("utf-8")).hexdigest()

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "instance_id": self.instance_id,
            "symbol": self.symbol,
            "first_color": self.first_color,
            "second_color": self.second_color,
        }

    def payment_options(self, count: int) -> tuple[dict[str, int], ...]:
        """Return all canonical mana requirement vectors for kicking ``count`` times."""
        if type(count) is not int or count < 0:
            raise GameRuleError("Multikicker count must be a nonnegative integer")
        if count == 0:
            return ({key: 0 for key in _MANA_KEYS},)
        options: list[dict[str, int]] = []
        for first_paid in range(count, -1, -1):
            second_paid = count - first_paid
            vec = {key: 0 for key in _MANA_KEYS}
            vec[self.first_color] = first_paid
            vec[self.second_color] = second_paid
            options.append(vec)
        return tuple(options)

    def validate_payment(self, count: int, spent: Mapping[str, int]) -> bool:
        """Return True iff ``spent`` exactly pays ``symbol`` ``count`` times."""
        if type(count) is not int or count < 0 or not isinstance(spent, Mapping):
            return False
        allowed = {self.first_color, self.second_color}
        total = 0
        for key, amount in spent.items():
            if type(amount) is not int or amount < 0:
                return False
            if amount == 0:
                continue
            if key not in allowed:
                return False
            total += amount
        return total == count

    def payment_fact(self, count: int, spent: Mapping[str, int]) -> dict[str, Any]:
        """Build a validated cast payment fact for kicking ``count`` times."""
        if not self.validate_payment(count, spent):
            raise GameRuleError(
                f"Hybrid Multikicker {self.symbol} x{count} requires {count} mana of {self.first_color}/{self.second_color}"
            )
        normalized = {
            self.first_color: int(spent.get(self.first_color, 0)),
            self.second_color: int(spent.get(self.second_color, 0)),
        }
        return validate_hybrid_multikicker_cast_fact(
            {
                "schema_version": 1,
                "instance_id": self.instance_id,
                "cost_fingerprint": self.fingerprint,
                "count": count,
                "mana_paid": normalized,
            }
        )


def validate_hybrid_multikicker_cast_fact(value: Mapping[str, Any]) -> dict[str, Any]:
    """Validate an immutable hybrid Multikicker cast fact."""
    expected = {
        "schema_version",
        "instance_id",
        "cost_fingerprint",
        "count",
        "mana_paid",
    }
    if not isinstance(value, Mapping) or set(value) != expected:
        raise GameRuleError("Hybrid Multikicker cast fact has unexpected fields")
    if value["schema_version"] != 1 or type(value["schema_version"]) is not int:
        raise GameRuleError("Unsupported hybrid Multikicker cast fact version")
    if not isinstance(value["instance_id"], str) or re.fullmatch(r"[A-Za-z0-9:_-]+", value["instance_id"]) is None:
        raise GameRuleError("Hybrid Multikicker instance_id is malformed")
    if not isinstance(value["cost_fingerprint"], str) or re.fullmatch(r"[0-9a-f]{64}", value["cost_fingerprint"]) is None:
        raise GameRuleError("Hybrid Multikicker cost_fingerprint is malformed")
    if type(value["count"]) is not int or value["count"] < 0:
        raise GameRuleError("Hybrid Multikicker count must be a nonnegative integer")
    mana_paid = value["mana_paid"]
    if not isinstance(mana_paid, Mapping) or len(mana_paid) != 2:
        raise GameRuleError("Hybrid Multikicker mana_paid must map exactly two colors")
    for key, amount in mana_paid.items():
        if key not in _COLORS or type(amount) is not int or amount < 0:
            raise GameRuleError("Hybrid Multikicker mana_paid entries must be nonnegative color counts")
    if sum(mana_paid.values()) != value["count"]:
        raise GameRuleError("Hybrid Multikicker mana_paid sum must equal count")
    return {**value, "mana_paid": dict(mana_paid)}


def compile_hybrid_multikicker(
    *,
    material_line: str,
    oracle_line: str,
    line_index: int,
) -> HybridMultikickerSpec | None:
    """Compile one printed two-color hybrid ``Multikicker {A/B}`` line or return ``None``."""
    del oracle_line
    match = _HYBRID_MULTIKICKER_RE.fullmatch(material_line.strip())
    if match is None:
        return None
    first = match.group("first").upper()
    second = match.group("second").upper()
    if first == second:
        return None
    return HybridMultikickerSpec(
        instance_id=f"front:multikicker:line:{line_index + 1}",
        symbol=f"{{{first}/{second}}}",
        first_color=first,
        second_color=second,
    )


__all__ = [
    "COLORED_UNIQUE_X_TEMPLATE_ID",
    "HYBRID_MULTIKICKER_HANDLER_ID",
    "HYBRID_MULTIKICKER_TEMPLATE_ID",
    "HybridMultikickerSpec",
    "VARIABLE_KICKER_HANDLER_ID",
    "VARIABLE_KICKER_TEMPLATE_ID",
    "VariableManaKickerSpec",
    "compile_hybrid_multikicker",
    "compile_variable_mana_kicker",
    "is_colored_unique_x_restriction_line",
    "validate_hybrid_multikicker_cast_fact",
    "validate_variable_kicker_cast_fact",
]
